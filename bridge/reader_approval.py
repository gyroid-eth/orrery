"""Approval menus, including a folded Claude Bash dialog, on the bridge."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
import unicodedata
from pathlib import Path

from pane_submission import HERMES_TOOL_PROGRESS, SHELLS, _row_width
from question_screen import (AGY_APPROVAL_CONTROLS, AGY_APPROVAL_PROMPT, AGY_MENU_STATUS, RULE, SGR,
                             agy_approval_candidate, agy_status,
                             claude_written_answer, command_matches,
                             dsh_approval_candidate, dsh_current_screen, hermes_approval_locale,
                             join_wrapped_hint, panel_candidate,
                             parse_agy_limit, parse_ask_user_question, parse_cancel_only, parse_codex_reminder,
                             parse_numbered_choice, parse_question, question_candidate,
                             same_question, startup_candidate, valid_choice)

MAX_BYTES = 65536
# An Antigravity MCP menu names only the tool, so the next call can look exactly
# like the answered one. After this long, a menu on screen is offered again.
AGY_MCP_REPEAT_SECONDS = 10
HEADINGS = ('Allow the ', 'Would you like to run the following command?', 'Read outside the working directories')
MCP_CHOICES = ['Allow', 'Allow for this session', 'Always allow', 'Cancel']
READ_CHOICES = ['Yes, and keep allowing any reads outside the working directories',
                'No, and block reads outside the working directories from now on',
                'No, and ask again next time', 'Yes, but ask again next time']
COMMAND_CHOICES = ['Yes, proceed (y)', None, 'No, and tell Codex what to do differently (esc)']
OPTION = re.compile(r'^ {0,4}([›❯] )?([1-4])\. (.+)$')
READ_RULE = re.compile(r'^[─╌]{3,}$')
READ_LINE = re.compile(r'^Read\((?:~/|/)[^\r\n]+\)$')
PERMISSION_HEADER = 'Bash command'
PERMISSION_OPTION = re.compile(r'^( {0,6})([›❯])? ?([1-9])\. (\S.*)$')
PERMISSION_FOLD = re.compile(r'^ {0,6}[↑↓] ([0-9]+) more lines?$')
PERMISSION_RULE = re.compile(r'^[─╌\-—_]{3,}$')
PERMISSION_HINTS = {'esc to cancel', 'tab to amend', 'ctrl+x r to report unwanted prompt'}


def _is_permission_footer(footer):
    parts = footer.casefold().split(' · ')
    return 'esc to cancel' in parts and len(parts) == len(set(parts)) and PERMISSION_HINTS.issuperset(parts)


AUTO_MODE_RULE = re.compile(r'^Rule .+ overrides auto mode\.$')
AUTO_MODE_HINT = '/permissions to let auto mode decide'
READING_CAUTION = ("Claude Code can't be sure it read this command the way the shell will, so it can't rule out "
                   "a dangerous removal. Read the command, and don't go ahead if you can't tell what it does.")
BLOCK_COUNTDOWN = re.compile(r'(⚠ Claude Code will automatically block this request) in [0-9]:[0-5][0-9]'
                             r'(, to avoid holding up an unattended session)')
HOOK_HEADER = re.compile(r'^\s*[|│]?\s*Hook PreToolUse:([\w.-]+) requires confirmation for this command:\s*$')
HOOK_TAG = re.compile(r'^\s*\[[^\]]+\]')
HOOK_TAG_END = re.compile(r'\s*\[[^\]]+\]\s*$')
COMMAND_PREFIX = re.compile(r'^\s*(?:[|│]\s?)?')


STARTUP_HEADER = re.compile(
    r'^\s*(?:[▐▝▛▜]|Claude Code v\d|Codex(?: CLI)? v?\d|\S+ \d+(?:\.\d+)? · )'
    r'|^[~/].*$')


def _strip_startup_header(lines):
    index = 0
    while index < len(lines) and STARTUP_HEADER.match(lines[index]):
        index += 1
    return lines[index:]


PERMISSION_HEADING = re.compile(
    r'(?i)^\s*(?:Bash command|Bash|Edit file|Edit|Write file|Write|Read file|Read'
    r'|Create file|Create|MCP tool|MCP|WebFetch|Fetch|Network request.*'
    r'|Plan approval|Plan|Do you trust the files in this folder\?)\s*$')


OPTION_START = re.compile(r'^\s*(?:[›❯>] )?[1-9]\. \S')
HERMES_APPROVAL_BOX = re.compile(r'^╭─{8,}╮$')
HERMES_APPROVAL_HEADING = re.compile(r'^⚠\ufe0f? +(.+)$')
HERMES_APPROVAL_ROW = re.compile(r'^(❯ |  )([1-4])\. (.+)$')
# The title and native labels must agree with the locale of the footer.
HERMES_APPROVAL_TEXT = {
    'en': ('Dangerous Command', ('Allow once', 'Allow for this session', 'Add to permanent allowlist', 'Deny')),
    'ja': ('危険なコマンド', ('今回のみ許可', 'このセッション中は許可', '永続的な許可リストに追加', '拒否')),
}
AGY_MCP_PROMPT = 'Allow calling this tool?'
AGY_MCP_CONTROLS = '↑/↓ Navigate · tab Amend'
AGY_MENU_OPTION = re.compile(r'^(> |  )([1-9])\. (.+)$')
AGY_MCP_LABELS = (
    'Yes, allow tool call',
    "Yes, and always allow tool '{}' in this conversation",
    "Yes, and always allow tool '{}' (Persist to settings.json)",
    'No, deny tool call',
    "No, and always deny tool '{}' in this conversation",
    "No, and always deny tool '{}' (Persist to settings.json)",
)


def _tool_permission(text, harness):
    """A Claude permission heading sits just above the first numbered row."""
    if harness != 'claude':
        return False
    lines = SGR.sub('', text).splitlines()
    first = next((i for i, line in enumerate(lines) if OPTION_START.match(line)), None)
    if first is None:
        return False
    window = [line.strip() for line in lines[max(0, first - 12):first] if line.strip()]
    return any(PERMISSION_HEADING.match(line) for line in window)


def _cut_text(value):
    parts = [value.get('body', '') or '', value.get('context') or '']
    parts += [str(choice.get('label', '')) for choice in value.get('choices', [])]
    return any('…' in part or '...' in part for part in parts)


def _parse_read_menu(lines, text):
    """The Claude read menu, including its ruled, explained and wrapped form."""
    opt = next((i for i, line in enumerate(lines) if OPTION.fullmatch(line)), None)
    if opt is None:
        return None
    blocks = []
    for row in lines[opt:]:
        if not row:
            continue
        if match := OPTION.fullmatch(row):
            if int(match[2]) != len(blocks) + 1:
                return None
            blocks.append(dict(match=match, label=match[3].strip()))
        elif blocks and len(row) - len(row.lstrip(' ')) >= blocks[-1]['match'].start(3):
            blocks[-1]['label'] += ' ' + row.strip()
        else:
            return None
    if not 3 <= len(blocks) <= 4:
        return None
    selected = [int(block['match'][2]) for block in blocks if block['match'][1]]
    if len(selected) != 1:
        return None
    labels = [block['label'] for block in blocks]
    if labels != READ_CHOICES:
        return None
    body = [line.strip() for line in lines[:opt] if line.strip()]
    if not body or body[0] != HEADINGS[2]:
        return None
    reads = [line for line in body if READ_LINE.fullmatch(line)]
    if len(reads) != 1 or body[-1] != 'Allow this read outside the working directories?':
        return None
    context = [line for line in body[1:-1] if line != reads[0] and not READ_RULE.fullmatch(line)]
    if any(not line or '│' in line or len(line) > 500 for line in context):
        return None
    heading, read, question = HEADINGS[2], reads[0], body[-1]
    return dict(kind='read', text=text.strip(), body='\n'.join([heading, read, question]),
                selected=selected[0], default=4, summary=read,
                context='\n'.join(context) or None,
                choices=[dict(id=i + 1, label=label) for i, label in enumerate(labels)])


def _rows(text):
    return [line.rstrip() for line in re.sub(r'\x1b\[[0-9;:]*m', '', text).splitlines()]


def _folded_claude_menu(text, command):
    """Recognize the current menu below a folded edit, even without its body."""
    rows = _rows(text.rstrip())
    join_wrapped_hint(rows)
    if len(rows) < 3 or not PERMISSION_FOLD.fullmatch(rows[-2]):
        return False
    if not _is_permission_footer(rows[-1].strip()):
        return False
    # Check the focused choice and prompt without the fold count between the
    # choices and footer. The result is only evidence for the roster.
    return parse_cancel_only('\n'.join(rows[:-2] + rows[-1:]), 'claude', command) is not None


def _visible(row):
    value = COMMAND_PREFIX.sub('', row).strip()
    return '' if value in ('…', '...') else value


def _without_auto_mode_notice(rows):
    """Drop each two-line auto mode note that a rule introduces.

    The note explains why auto mode asked; it belongs to neither the command
    nor a hook reason, and it may sit before or after the hook block. Only
    this exact shape is removed, so an unknown note keeps the fail-closed path.
    """
    result, after_rule, index = [], False, 0
    while index < len(rows):
        row = rows[index]
        if not row.strip():
            result.append(row)
            index += 1
            continue
        if (after_rule and AUTO_MODE_RULE.fullmatch(row.strip())
                and index + 1 < len(rows) and rows[index + 1].strip() == AUTO_MODE_HINT):
            index += 2
            continue
        result.append(row)
        after_rule = bool(PERMISSION_RULE.fullmatch(row.strip()))
        index += 1
    return result


def _command_note(rows):
    """Split off what Claude Code itself prints below the command's last rule.

    It can say there that it is unsure how the shell reads the command, and
    that it will block the request by itself. The person needs both to answer,
    so they are shown with the command. Any other text stays with the command
    and keeps the fail-closed path.
    """
    last = max((index for index, row in enumerate(rows) if PERMISSION_RULE.fullmatch(row.strip())), default=None)
    if last is None:
        return rows, None
    # Keep a lone '…' here: a cut note is not one of the known two.
    text = ' '.join(line for line in (COMMAND_PREFIX.sub('', row).strip() for row in rows[last + 1:]) if line)
    caution = READING_CAUTION if text.startswith(READING_CAUTION) else ''
    rest = text[len(caution):].strip()
    countdown = BLOCK_COUNTDOWN.fullmatch(rest)
    if not text or rest and not countdown:
        return rows, None
    # The time left changes on every redraw; the request stays the same.
    return rows[:last + 1], '\n'.join(part for part in (caution, countdown and ''.join(countdown.groups())) if part)


def parse_permission_screen(text, harness, command):
    """Read a Claude Bash dialog. Only a folded dialog needs the record.

    Codex elides arguments and has no call phase; dsh and Hermes have records
    but different dialog shapes without a parser yet; Antigravity publishes
    no pending call.
    """
    if harness is None and command in ('claude', 'codex'):
        harness = command
    if (harness != 'claude' or not command_matches(command, harness)
            or not isinstance(text, str) or len(text.encode('utf-8')) > MAX_BYTES
            or '\x00' in text or '\ufffd' in text):
        return None
    rows = _rows(text)
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows or not _is_permission_footer(rows[-1].strip()):
        return None
    end = len(rows) - 1
    while end and (not rows[end - 1].strip() or PERMISSION_FOLD.fullmatch(rows[end - 1])):
        end -= 1
    options, index = [], end - 1
    while index >= 0 and (match := PERMISSION_OPTION.fullmatch(rows[index])):
        options.insert(0, match);index -= 1
    selected = [int(m[3]) for m in options if m[2]]
    if (not 2 <= len(options) <= 4 or [int(m[3]) for m in options] != list(range(1, len(options) + 1))
            or len(selected) != 1):
        return None
    prompt = index
    while prompt >= 0 and not rows[prompt].strip():
        prompt -= 1
    if prompt < 0 or rows[prompt].strip() != 'Do you want to proceed?':
        return None
    header = next((row for row in range(prompt - 1, -1, -1) if rows[row].strip() == PERMISSION_HEADER), None)
    if header is not None and header and rows[header - 1].strip() and not PERMISSION_RULE.fullmatch(rows[header - 1].strip()):
        return None
    block = rows[(header + 1 if header is not None else 0):prompt]
    block = _without_auto_mode_notice(block)
    hook_at, hook_match, after_rule = None, None, False
    for index, row in enumerate(block):
        if PERMISSION_RULE.fullmatch(row.strip()):
            after_rule = True
        elif after_rule and (match := HOOK_HEADER.match(row)):
            hook_at, hook_match = index, match;break
        elif row.strip():
            after_rule = False
    command_rows = block if hook_at is None else block[:hook_at]
    hook_rows = [] if hook_at is None else block[hook_at + 1:]
    note = None
    if header is not None:
        command_rows, note = _command_note(command_rows)
    command = [_visible(row) for row in command_rows if not PERMISSION_RULE.fullmatch(row.strip())]
    hook = '\n'.join(line for line in (HOOK_TAG_END.sub('', _visible(row)).strip() for row in hook_rows
                                       if not HOOK_TAG.match(row.strip()) and not PERMISSION_RULE.fullmatch(row.strip()))
                      if line) or None
    hook = '\n'.join(part for part in (note, hook) if part) or None
    command = [line for line in command if line]
    if not command or header is None and (hook_match is None or hook_match[1] != 'Bash'):
        return None
    split = {}
    if header is not None:
        # A Bash dialog prints the description above the first rule and the
        # command below it. Keep both halves only when each one is visible.
        rule = next((index for index, row in enumerate(command_rows)
                     if PERMISSION_RULE.fullmatch(row.strip())), None)
        if rule is not None:
            description_lines = [line for line in (_visible(row) for row in command_rows[:rule]) if line]
            command_lines = [line for line in (_visible(row) for row in command_rows[rule + 1:]
                                               if not PERMISSION_RULE.fullmatch(row.strip())) if line]
            if description_lines and command_lines:
                split = dict(description_lines=description_lines, command_lines=command_lines)
    labels = [match[4].strip() for match in options]
    fold = next((int(match[1]) for row in rows if (match := PERMISSION_FOLD.fullmatch(row))), None)
    return dict(kind='permission', harness='claude', tool='Bash', title=PERMISSION_HEADER,
                header=header is not None, fold=fold,
                prompt='Do you want to proceed?', selected=selected[0], default=1,
                folded=fold is not None,
                hook=hook, visible=command, body='\n'.join(command),
                summary='Bash · ' + command[0],
                choices=[dict(id=index + 1, label=label,
                              **({'tell': True} if 'tell Claude' in label else {}))
                         for index, label in enumerate(labels)],
                **split)


def _grow(record, lines, start, step):
    limit = len(lines) - start if step > 0 else start
    for count in range(1, min(8, limit) + 1):
        part = lines[start:start + count] if step > 0 else lines[start - count:start]
        if record in (''.join(part), ' '.join(part)):
            return count
    return 0


def _complete(recorded, visible):
    ri = vi = 0
    while vi < len(visible) and ri < len(recorded):
        count = _grow(recorded[ri], visible, vi, 1)
        if not count:
            return False
        vi += count;ri += 1
    return vi == len(visible) and ri == len(recorded)


def _pinned(partial, recorded, visible):
    """Compare the recorded lines with the visible ones at a fixed end."""
    if not recorded or not visible:
        return False
    if not partial.get('header'):
        # The hidden rows are above the screen: visible is a suffix. The
        # fold count also bounds the hidden command lines (header/rules = 4).
        hidden = len(recorded) - len(visible)
        if hidden != (partial.get('fold') or 0) - 4 or hidden < 0:
            return False
        return any(_complete(recorded[start:], visible) for start in range(len(recorded)))
    ri = vi = 0
    while vi < len(visible) and ri < len(recorded):
        count = _grow(recorded[ri], visible, vi, 1)
        if not count:
            break
        vi += count;ri += 1
    if vi == len(visible):
        return ri == len(recorded)
    rj, vj = len(recorded) - 1, len(visible)
    while vj > 0 and rj >= 0:
        count = _grow(recorded[rj], visible, vj, -1)
        if not count:
            break
        vj -= count;rj -= 1
    return vj == vi and ri >= 1 and rj < len(recorded) - 1 and rj + 1 >= ri


def permission_matches(partial, record):
    """A visible dialog must pin the recorded command at a fixed end."""
    if not isinstance(record, dict):
        return False
    body = record.get('body')
    if record.get('name') != partial['tool'] or not isinstance(body, str):
        return False
    recorded = [line.strip() for line in body.splitlines() if line.strip()]
    visible = [line.strip() for line in partial['visible'] if line.strip()]
    if _pinned(partial, recorded, visible):
        return True
    # The screen prints the Bash description above the first rule while the
    # record keeps it apart from the command. Split the frame only when the
    # record carries a description, and pin both halves.
    description = record.get('description')
    description_lines = [line.strip() for line in partial.get('description_lines') or [] if line.strip()]
    command_lines = [line.strip() for line in partial.get('command_lines') or [] if line.strip()]
    if (not isinstance(description, str) or not description.strip()
            or not description_lines or not command_lines):
        return False
    if not _complete([description.strip()], description_lines):
        return False
    return _pinned(partial, recorded, command_lines)


class ApprovalCaptureRevisionChanged(RuntimeError):
    """Only screen output raced every verified capture."""


class ApprovalCaptureTargetChanged(RuntimeError):
    """The pane, layout or foreground could not be held across capture."""


class ApprovalNotSent(RuntimeError):
    """Admission failed before the first possible key byte."""

    @property
    def reason(self):
        code = str(self)
        if code in {'target_unavailable', 'admission_refused', 'foreground_metadata_unavailable',
                    'foreground_changed', 'screen_revision_changed', 'dsh_approval_changed'}:
            return code
        return None


def parse_hermes_approval(text, harness, command):
    """Return the complete classic box with the native once and deny row IDs."""
    if (harness != 'hermes' or not isinstance(text, str) or len(text.encode('utf-8')) > MAX_BYTES
            or not command_matches(command, harness)):
        return None
    rows = [row for row in _rows(text) if row.strip()]
    locale = hermes_approval_locale(rows)
    if locale is None or rows[-5].endswith('(0s)'):
        return None
    title, menu = HERMES_APPROVAL_TEXT[locale]
    # The box immediately precedes the native footer, optionally with one
    # running-tool status row between them.
    bottom = len(rows) - 6
    if bottom >= 0 and HERMES_TOOL_PROGRESS.fullmatch(rows[bottom]):
        bottom -= 1
    top = bottom - 1
    while top >= 0 and rows[top].startswith('│'):
        top -= 1
    if (top < 0 or not HERMES_APPROVAL_BOX.fullmatch(rows[top])
            or rows[bottom] != '╰' + rows[top][1:-1] + '╯'):
        return None
    box = rows[top + 1:bottom]
    # tmux 3.4 can capture one extra cell after the warning emoji.
    if box and len(box[0]) == len(rows[top]) + 1 and box[0].startswith(f'│ ⚠️   {title}'):
        box[0] = box[0].replace('⚠️   ', '⚠️  ', 1)
    # Hermes classic pads panel lines with str.ljust, including wide characters.
    if not all(row.startswith('│ ') and row.endswith(' │') and len(row) == len(rows[top]) for row in box):
        return None
    # Wrapped, omitted and folded content cannot establish the full command
    # or reason. Read the full or compact layout without joining panel rows.
    parts = [row[2:-2].rstrip(' ') for row in box]
    if len(parts) >= 7 and parts[1] == parts[3] == parts[-2] == '':
        parts = [parts[0], parts[2], *parts[4:-2], parts[-1]]
    heading = HERMES_APPROVAL_HEADING.fullmatch(parts[0]) if parts else None
    if len(parts) < 5 or not heading or heading[1] != title:
        return None
    body, reason = parts[1], parts[-1]
    if (not body.strip() or not reason.strip() or body.endswith('\\')
            or any(not value.isprintable() or '…' in value or '...' in value for value in (body, reason))):
        return None
    options = [HERMES_APPROVAL_ROW.fullmatch(row) for row in parts[2:-1]]
    if not all(options) or [int(row[2]) for row in options] != list(range(1, len(options) + 1)):
        return None
    labels = tuple(row[3] for row in options)
    selected = [int(row[2]) for row in options if row[1] == '❯ ']
    if labels not in (menu, menu[:2] + menu[-1:], menu[:1] + menu[-1:]) or len(selected) != 1:
        return None
    digest = hashlib.sha256(json.dumps([body, reason, labels]).encode()).hexdigest()
    return dict(kind='permission', harness='hermes', title=title, tool='Command',
                body=body, reason=reason, summary=body, selected=selected[0], default=1,
                record_digest=digest, choices=[dict(id=1, label=labels[0]),
                                               dict(id=len(labels), label=labels[-1])])


def _agy_options(rows):
    options = []
    for row in rows:
        if match := AGY_MENU_OPTION.fullmatch(row):
            options.append([match[1] == '> ', int(match[2]), match[3]])
        elif options and not row.startswith(' '):
            options[-1][2] += ' ' + row
        else:
            return []
    return options


def parse_agy_command_approval(text, harness, command):
    """Only a complete single-line request can be reviewed outside Terminal."""
    if (harness != 'agy' or not command_matches(command, 'agy') or not isinstance(text, str)
            or AGY_APPROVAL_PROMPT not in text or len(text.encode('utf-8')) > MAX_BYTES):
        return None
    rows = [row.rstrip(' ') for row in text.split('\n') if row.strip(' ')]
    if len(rows) < 11 or not AGY_MENU_STATUS.fullmatch(agy_status(rows.pop().strip())):
        return None
    hint = rows.pop().strip()
    if (hint.casefold() != AGY_APPROVAL_CONTROLS.casefold()
            and (rows.pop().strip() + ' ' + hint).casefold() != AGY_APPROVAL_CONTROLS.casefold()):
        return None
    prompt = next((i for i in range(len(rows) - 5, 3, -1) if rows[i] == AGY_APPROVAL_PROMPT), None)
    if prompt is None:
        return None
    heading, rule, request, line = rows[prompt - 4:prompt]
    if heading != 'Command' or not RULE.fullmatch(rule) or request != 'Requesting permission for:':
        return None
    if (not re.fullmatch(r'   \S.*', line) or not line.isprintable() or '\ufffd' in line
            or '…' in line or '...' in line or 'ctrl+g' in line.lower() or _row_width(line) >= len(rule)):
        return None
    body = line[3:]
    # Labels may wrap at spaces. Never infer missing command text from them.
    options = _agy_options(rows[prompt + 1:])
    if [number for _, number, _ in options] != [1, 2, 3, 4]:
        return None
    prefix = re.fullmatch(r"Yes, and always allow in this conversation for commands that start with '([^']+)'",
                          options[1][2])
    if not prefix or not (body == prefix[1] or body.startswith(prefix[1] + ' ')):
        return None
    persist = f"Yes, and always allow for commands that start with '{prefix[1]}' (Persist to settings.json)"
    selected = [number for focused, number, _ in options if focused]
    if (len(selected) != 1 or options[0][2] != 'Yes, run command'
            or options[2][2] != persist or options[3][2] != 'No, cancel'):
        return None
    return dict(kind='command', harness='agy', title=AGY_APPROVAL_PROMPT, body=body, summary=body,
                selected=selected[0], default=1,
                choices=[dict(id=n, label=label) for _, n, label in options if n in (1, 4)])


def parse_agy_mcp_approval(text, harness, command):
    """Antigravity's current MCP menu, offering only the answers for this call.

    All six native rows must agree with the tool named above them, but rows
    2, 3, 5 and 6 change later calls or settings.json and stay in Terminal.
    """
    if (harness != 'agy' or not command_matches(command, harness) or not isinstance(text, str)
            or len(text.encode('utf-8')) > MAX_BYTES or '\x00' in text or '�' in text):
        return None
    rows = [row for row in _rows(text) if row.strip()]
    # Only the menu at the bottom edge is current; a quoted one has Antigravity's
    # own editor and footer below it.
    if (len(rows) < 12 or rows[-2].strip().casefold() != AGY_MCP_CONTROLS.casefold()
            or not AGY_MENU_STATUS.fullmatch(agy_status(rows[-1].strip()))):
        return None
    prompt = next((i for i in range(len(rows) - 9, 2, -1) if rows[i] == AGY_MCP_PROMPT), None)
    if prompt is None:
        return None
    rule = next((i for i in range(prompt - 1, max(0, prompt - 6), -1) if RULE.fullmatch(rows[i])), None)
    if rule is None or rows[rule - 1] != 'MCP':
        return None
    # A narrow pane wraps long names and labels, also inside a word.
    tool = ''.join(row.strip() for row in rows[rule + 1:prompt])
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', tool):
        return None
    options = _agy_options(rows[prompt + 1:-2])
    labels = [label.format(tool) for label in AGY_MCP_LABELS]
    if ([(number, ''.join(label.split())) for _, number, label in options]
            != [(number, ''.join(label.split())) for number, label in enumerate(labels, 1)]):
        return None
    selected = [number for focused, number, _ in options if focused]
    if len(selected) != 1:
        return None
    return dict(kind='mcp', harness='agy', title=AGY_MCP_PROMPT, body=tool, summary=tool,
                selected=selected[0], default=1,
                choices=[dict(id=number, label=labels[number - 1]) for number in (1, 4)])


def _cancel_only(text, harness, command):
    value = parse_cancel_only(text, harness, command)
    if value:
        value['default'] = 0
    return value


def parse_dsh_approval(text, harness, command):
    """Only the complete, one-shot dsh menu below the last composer."""
    if harness != 'dsh' or command != 'dsh':
        return None
    raw = dsh_current_screen(text).split('\n')
    indices = [i for i, line in enumerate(raw) if line.strip(' ')]
    rows = [raw[i].strip(' ') for i in indices]
    if rows and rows[-1] == 'esc to interrupt':
        rows.pop()
    status = r'([^\s·]+) · .+ · cache .+ +ctx [\d.]+% \([\d.]+[kKmM]?/[\d.]+[kKmM]?\)'
    if rows and (model := re.fullmatch(status, rows[-1])):
        if any(unicodedata.category(c).startswith('C') for c in model[1]):
            return None
        rows.pop()
    if rows and re.fullmatch(r'[\d.kKmM]+/[\d.kKmM]+ [\d.]+%', rows[-1]):
        rows.pop()
    if len(rows) < 7:
        return None
    title, first, second, hint = rows[-4:]
    if title == 'Allow this operation?':
        heading, labels = 'Awaiting approval', ('Yes, allow once', 'No')
        controls = '↑/↓ select · Enter confirm · Esc reject'
    elif title == '要允许这次操作吗？':
        heading, labels = '⏳ 等待审批', ('允许（仅本次）', '拒绝')
        controls = '↑/↓ 选择 · Enter 确认 · Esc 拒绝'
    else:
        return None
    # Keep physical rows for wrap detection. Only the reason may span lines.
    question = len(rows) - 4
    max_reason_lines = 16
    earliest = max(0, question - max_reason_lines - 2)
    start = next((i for i in reversed(range(earliest, question)) if rows[i].startswith('───')), None)
    if (start is None or question - start < 3 or hint != controls
            or not re.fullmatch(r'─{3,} ' + heading + r' · bash ─{3,}', rows[start])):
        return None
    if any('…' in row or '...' in row or any(unicodedata.category(c).startswith('C') for c in row)
           for row in rows[start:]):
        return None
    command_row = raw[indices[start + 1]]
    reasons = rows[start + 2:-4]
    reason = '\n'.join(reasons)
    body = rows[start + 1]
    prefix = r'(?:Allow this operation with [\w-]+ permissions: |[\u3400-\u9fff][^:：]+： *)'
    if (_row_width(command_row) >= _row_width(raw[indices[start]])
            or len(body) > 8192 or len(reason) > 4096
            or indices[question] - indices[start + 1] != len(reasons) + 1
            or not re.fullmatch(prefix + r'\S.*', reasons[0])
            or any(re.match(prefix + r'|❯|[0-9]+\. |Allow this operation\?|要允许这次操作吗？|↑/↓', line)
                   for line in reasons[1:])):
        return None
    options = (first, second)
    selected = [i for i, row in enumerate(options, 1) if row.startswith('❯')]
    if len(selected) != 1 or any(row.removeprefix('❯') != f'{i}. {label}'
                                 for i, (row, label) in enumerate(zip(options, labels), 1)):
        return None
    # Bind the complete request, excluding the live token counter and timer.
    digest = hashlib.sha256(json.dumps(rows[start:-3]).encode()).hexdigest()
    return dict(kind='permission', harness='dsh', tool='bash', title=title, record_digest=digest,
                body=body, reason=reason, summary=body, selected=selected[0], default=1,
                choices=[dict(id=i, label=label) for i, label in enumerate(labels, 1)])


def wrapped_approval_screen(text, harness):
    if harness == 'dsh':
        return bool(parse_dsh_approval(text, harness, harness))
    if harness == 'claude':
        return bool(parse_permission_screen(text, 'claude', 'claude'))
    if harness == 'hermes':
        return bool(parse_hermes_approval(text, 'hermes', 'hermes'))
    if harness == 'codex':
        card = parse_screen(text, 'codex', 'codex')
        return bool(card and card['kind'] in ('command', 'mcp'))
    return False


def parse_screen(text, command, harness=None):
    """Return only complete known menus. Never fill missing text from a template."""
    harness = harness or (command if command in ('codex', 'claude') else None)
    # Checked first: unwrapped MCP rows also look like the command menu below.
    if approval := parse_agy_mcp_approval(text, harness, command):
        return approval
    if approval := parse_agy_command_approval(text, harness, command):
        return approval
    if reminder := parse_codex_reminder(text, harness, command):
        return reminder
    if limit := parse_agy_limit(text, harness, command):
        return limit
    # Antigravity's history records completed steps, not the pending
    # execution request. Never interpret this screen as a numbered question.
    if harness == 'agy' and isinstance(text, str) and agy_approval_candidate(text):
        return None
    if approval := parse_hermes_approval(text, harness, command):
        return approval
    # Treating its numbered approval rows as an ordinary question could send keys.
    if harness == 'dsh' and isinstance(text, str):
        text = dsh_current_screen(text)
        if dsh_approval_candidate(text):
            return parse_dsh_approval(text, harness, command)
    question = parse_question(text, harness)
    if question:
        question.update(default=question['selected'], summary=question['body'])
        return question
    if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_BYTES:
        return None
    # A plain numbered menu is a complete request only when its prompt and one
    # focused row are both visible. The known menus below stay stricter.
    if harness in ('claude', 'codex') and startup_candidate(text):
        return None
    numbered = parse_ask_user_question(text, harness)
    if numbered:
        numbered.update(default=numbered['selected'], summary=numbered['body'])
        return numbered
    numbered = parse_numbered_choice(text, harness)
    if numbered:
        if _tool_permission(text, harness) or _cut_text(numbered):
            return _cancel_only(text, harness, command)
        numbered.update(default=numbered['selected'], summary=numbered['body'])
        return numbered
    lines = [line.rstrip() for line in text.splitlines()]
    if len(lines) > 256 or any(c in text for c in ('\ufffd', '\x00')):
        return None
    starts = [i for i, line in enumerate(lines) if len(line)-len(line.lstrip(' '))<=2 and line.lstrip(' ').startswith(HEADINGS)]
    if len(starts) != 1:
        return _cancel_only(text, harness, command)
    history = [line for line in lines[:starts[0]] if line]
    # A pane may start mid-example. Even a bare fence could open or close it,
    # and stripping startup paths would discard a tilde fence.
    if harness == 'codex' and lines[starts[0]].lstrip().startswith(HEADINGS[1]):
        if any('```' in line or '~~~' in line for line in history):
            return None
    prefix = _strip_startup_header([line.strip() for line in history])
    lines = lines[starts[0]:]
    while lines and not lines[-1]:
        lines.pop()
    if not lines:
        return None
    # The startup header above the heading may shorten a path with "...";
    # anything cut inside the menu itself cannot be reviewed safely.
    if any(c in line for line in lines for c in ('…', '...')):
        return None
    join_wrapped_hint(lines)
    footer = lines.pop().strip()
    if harness not in ('codex', 'claude') or not command_matches(command, harness):
        return None
    rules = []
    for line in reversed(prefix):
        if not READ_RULE.fullmatch(line):
            break
        rules.append(line)
    if (harness == 'claude' and rules
            and _is_permission_footer(footer) and lines[0].strip() == HEADINGS[2]):
        read = _parse_read_menu(lines, text)
        if read:
            return read
    options = [(i, OPTION.fullmatch(line)) for i, line in enumerate(lines)]
    options = [(i, m) for i, m in options if m]
    if len(options) not in (3, 4):
        return _cancel_only(text, harness, command)
    if [int(m[2]) for _, m in options] != list(range(1, len(options) + 1)):
        return _cancel_only(text, harness, command)
    # Unknown text between or after options may be a hidden item or a new prompt.
    allowed = {i for i, _ in options}
    if any(line and i not in allowed for i, line in enumerate(lines) if i >= options[0][0]):
        return _cancel_only(text, harness, command)
    selected = [int(m[2]) for _, m in options if m[1]]
    if len(selected) != 1:
        return _cancel_only(text, harness, command)
    labels = [m[3] for _, m in options]
    if any(c in label for label in labels for c in ('…', '...')):
        return None
    body = [line.lstrip(' ') for line in lines[:options[0][0]] if line]
    if not body:
        return _cancel_only(text, harness, command)
    kind = None
    if (harness == 'codex' and prefix == ['Field 1/1'] and footer == 'enter to submit | esc to cancel'
            and re.fullmatch(r'Allow the [\w.-]+ MCP server to run tool "[\w.-]+"\?', body[0])):
        # Initially accept explicit scalar argument rows; folded/nested displays
        # cannot establish that the argument payload is complete.
        if labels == MCP_CHOICES and len(body) > 1:
            try:
                for line in body[1:]:
                    field, value = line.split(': ', 1)
                    if not re.fullmatch(r'[\w.-]+', field) or isinstance(json.loads(value), (dict, list)):
                        return None
                kind = 'mcp'
            except (ValueError, TypeError):
                return None
    elif (harness == 'codex' and footer == 'Press enter to confirm or esc to cancel'
            and body[0] == HEADINGS[1]):
        if prefix:
            running = re.fullmatch(r'• Running (.+)', history[-1])
            if not running or len(body) != 4 or body[3] != '$ ' + running[1]:
                return None
        if (len(body) == 4 and body[1] == 'Environment: local' and body[2].startswith('Reason: ')
                and len(body[2]) > 8 and body[3].startswith('$ ') and len(body[3]) > 2
                and len(labels) == 3 and labels[0] == COMMAND_CHOICES[0] and labels[2] == COMMAND_CHOICES[2]
                and re.fullmatch(r"Yes, and don't ask again for commands that start with `[^`]+` \(p\)", labels[1])):
            kind = 'command'
    elif (harness == 'claude' and len(prefix) == 1 and re.fullmatch(r'─{3,}', prefix[0])
            and _is_permission_footer(footer) and body[0] == HEADINGS[2]):
        if (len(body) == 3 and re.fullmatch(r'Read\((?:~/|/)[^\r\n]+\)', body[1])
                and body[2] == 'Allow this read outside the working directories?' and labels == READ_CHOICES):
            kind = 'read'
    if kind is None:
        return _cancel_only(text, harness, command)
    return dict(kind=kind, text=text.strip(), body='\n'.join(body), selected=selected[0], default=4 if kind == 'read' else 1,
                summary=body[1] if kind == 'read' else body[3][2:] if kind == 'command' else re.search(r'tool "([^"]+)"', body[0])[1]+'('+', '.join(body[1:])+')',
                choices=[dict(id=i + 1, label=label) for i, label in enumerate(labels)])


class ApprovalCoordinator:
    """Tokens and receipts belong to one bridge incarnation, across its tabs."""
    def __init__(self, bridge, *, harness_resolver=None, record_resolver=None):
        self.bridge = bridge
        self.harness_resolver = harness_resolver
        self.record_resolver = record_resolver
        self.screens = {}
        self.tokens = {}
        self.receipts = {}
        self.answered = {}
        self.hermes_terminal_review = set()

    def _valid(self, pane):
        b = self.bridge
        return pane in b.panes and not b._closed and b.master_fd is not None

    def _digest(self, snapshot, parsed=None):
        b = self.bridge
        fields = snapshot
        parsed = parsed if parsed is not None else self._parse(snapshot)
        if parsed and parsed['kind'] == 'question':
            # The countdown and unrelated history can redraw without changing
            # the current question. The identity, options and draft still bind it.
            fields = [snapshot['identity'], parsed]
        elif parsed and parsed['kind'] == 'permission':
            # The folded screen may not change while another pending call
            # becomes the one a fresh inspect would use. The reason is part of
            # what the person read: a note that comes or goes needs a new look.
            fields = [snapshot['identity'], parsed['body'], parsed.get('record_digest'), parsed.get('reason'),
                      parsed['selected'], tuple(c['label'] for c in parsed['choices'])]
        return hashlib.sha256(json.dumps([b._incarnation, b.config.session_created, fields], sort_keys=True).encode()).hexdigest()

    async def _capture(self, pane):
        harness = (await self.harness_resolver(pane) or 'unknown') if self.harness_resolver else None
        if harness == 'hermes':
            snapshot = await self.bridge.approval_capture_locked(pane, styled=True)
        else:
            snapshot = await self.bridge.approval_capture_locked(pane)
            if (harness in ('codex', 'dsh', 'claude') and panel_candidate(snapshot['text'])
                    or harness == 'claude' and claude_written_answer(snapshot['text'])):
                snapshot = await self.bridge.approval_capture_locked(pane, styled=True)
        if snapshot['command'] in SHELLS and wrapped_approval_screen(snapshot['text'], harness):
            # The screen selects the proof to request, not the identity to trust.
            snapshot = await self.bridge.approval_capture_locked(
                pane, wrapped_harness=harness, styled=harness == 'hermes')
        return dict(snapshot, harness=harness)

    @staticmethod
    def _parse(snapshot):
        if parse_permission_screen(snapshot['text'], snapshot.get('harness'), snapshot['command']):
            return None
        return parse_screen(snapshot['text'], snapshot['command'], snapshot.get('harness'))

    @staticmethod
    def _content(parsed):
        return (parsed['kind'], parsed['body'], tuple(c['label'] for c in parsed['choices']),
                parsed.get('position'), parsed.get('record_digest'))

    @staticmethod
    def _ready(token, parsed):
        result = dict(state='ready', token=token, **{k: v for k, v in parsed.items()
                                                   if k not in {'draft', '_record_current', '_submit'}})
        if parsed['kind'] == 'question':
            result['draft_empty'] = not parsed['draft']
        return result

    @staticmethod
    def _hermes_terminal(message):
        return dict(kind='permission', harness='hermes', state='terminal', title=HERMES_APPROVAL_TEXT['en'][0],
                    body='', choices=[], message='Approval needs terminal review — ' + message)

    def _hermes_changed(self, pane):
        self.hermes_terminal_review.add(pane)
        return self._hermes_terminal('the approval changed')

    async def _permission(self, pane, snapshot):
        """A complete dialog needs no record; a folded one needs its head/tail."""
        partial = parse_permission_screen(snapshot['text'], snapshot.get('harness'), snapshot.get('command'))
        if partial is None:
            return None, None
        record = None
        if self.record_resolver is not None:
            try:
                record = await self.record_resolver(pane, partial)
            except (Exception, asyncio.CancelledError):
                record = None
        state = record.get('state') if isinstance(record, dict) else None
        if state == 'ready':
            if permission_matches(partial, record):
                return dict(partial, body=record['body'], reason=partial['hook'],
                            record_digest=record.get('digest'),
                            _record_current=record.get('still_current'),
                            summary=record.get('summary') or partial['summary']), None
            message = 'the recorded command does not match this screen'
        else:
            message = {'multiple': 'more than one tool call is waiting',
                       'none': 'no pending tool call is recorded'}.get(state, 'the recorded command is unavailable')
        return None, dict(partial, state='terminal', menu=True, reason=partial['hook'], body='',
                         message='Approval needs terminal review — ' + message, choices=[])

    async def _view(self, pane, owner, snapshot):
        previous = self.answered.get(pane)
        if previous and time.monotonic() >= previous[1].get('repeat_after', float('inf')):
            del self.answered[pane]
            if self.screens.get(pane) is previous[1]:
                del self.screens[pane]
        row = self.screens.get(pane)
        parsed = self._parse(snapshot)
        failed = None
        hermes = (snapshot.get('harness') == 'hermes'
                  and hermes_approval_locale(_rows(snapshot['text'])) is not None)
        if not hermes:
            self.hermes_terminal_review.discard(pane)
        if hermes and pane in self.hermes_terminal_review:
            return dict(self._hermes_terminal('the approval changed'), menu=True)
        if parsed is None:
            parsed, failed = await self._permission(pane, snapshot)
        digest = self._digest(snapshot, parsed)
        shown = row
        if row is None or row['digest'] != digest:
            row = dict(digest=digest, snapshot=snapshot, used=False, result=None)
            self.screens[pane] = row
        if parsed is None:
            if failed is not None:
                return failed
            if snapshot.get('harness') == 'agy' and agy_approval_candidate(snapshot['text']):
                return dict(kind='permission', harness='agy', state='terminal', menu=True, title=AGY_APPROVAL_PROMPT,
                            body='', choices=[], message='Approval needs terminal review — check the current Antigravity request')
            if hermes:
                return dict(self._hermes_terminal('the full command and choices are unavailable'), menu=True)
            text = snapshot['text']
            if snapshot.get('harness') == 'dsh':
                text = dsh_current_screen(text)
                if dsh_approval_candidate(text):
                    return dict(state='terminal', menu=True, kind='permission', harness='dsh', title='dsh approval',
                                body='', choices=[], message='Approval needs terminal review')
            candidate = re.search(r'Allow the |Would you like to run|Read outside|Allow this read outside|Do you want to proceed\?|Allow for this session|Yes, proceed|Yes, but ask again|keep allowing any reads', text)
            candidate = candidate or question_candidate(text)
            if candidate:
                # A half-drawn screen neither closes nor replaces the question.
                # Its token stays; every answer reads the live screen again.
                if shown and not shown['used'] and shown.get('parsed', {}).get('kind') == 'question':
                    self.screens[pane] = shown
                command = snapshot['command']
                harness = snapshot.get('harness') or command
                return dict(state='terminal', message='Approval needs terminal review',
                            menu=harness == 'claude' and _folded_claude_menu(text, command))
            self.answered.pop(pane, None)
            return dict(state='none', message='Prompt closed')
        # Geometry and the selection marker can change while an answered menu
        # remains on screen. Neither change makes it a new approval.
        content = self._content(parsed)
        previous = self.answered.get(pane)
        if previous and previous[0] == content:
            return dict(previous[1]['result'] or dict(state='unknown', message='Outcome unknown — check terminal'))
        if row['used']:
            return dict(row['result'] or dict(state='unknown', message='Outcome unknown — check terminal'))
        row['parsed'] = parsed
        # Re-inspecting a stable screen must not invalidate another tab's token.
        for token, item in self.tokens.items():
            if item['row'] is row and item['owner'] is owner:
                return self._ready(token, parsed)
        if len(self.tokens) >= 256:
            self.tokens.pop(next(iter(self.tokens)))
        token = secrets.token_urlsafe(24)
        self.tokens[token] = dict(row=row, owner=owner, pane=pane, incarnation=self.bridge._incarnation)
        return self._ready(token, parsed)

    async def inspect(self, pane, owner):
        try:
            async with asyncio.timeout(5):
                async with self.bridge._write_lock:
                    if not self._valid(pane):
                        return dict(state='unavailable', message='Pane unavailable')
                    snapshot = await self._capture(pane)
                    return await self._view(pane, owner, snapshot)
        except (Exception, asyncio.CancelledError):
            return dict(state='unavailable', message='Pane unavailable')

    def _log(self, pane, operation, choice, keys, state, record_digest=None, *, refusal_reason=None, startup=None):
        try:
            folder = self.bridge.config.history_dir
            if folder is None:
                from control_server import history_directory
                folder = history_directory()
            folder = Path(folder);folder.mkdir(parents=True, exist_ok=True)
            row = dict(ts=time.time(), pane=pane, incarnation=self.bridge._incarnation,
                       operation=operation, choice=choice, keys=keys, state=state)
            if startup:
                row['startup_question'] = startup
            if record_digest:
                row['record_digest'] = record_digest
            if refusal_reason:
                row['refusal_reason'] = refusal_reason
            with (folder / 'approval-actions.jsonl').open('a', encoding='utf-8') as out:
                out.write(json.dumps(row) + '\n')
            return False
        except OSError:
            return True

    @staticmethod
    def _move(selected, target):
        delta = target - selected
        return ['Down' if delta > 0 else 'Up'] * abs(delta)

    @classmethod
    def _answer_plan(cls, question, choice, raw):
        if question['mode'] == 'other':
            return []
        if question['harness'] == 'hermes':
            if question['multiple']:
                wanted = set(choice)
                return [str(option['id']) for option in question['choices']
                        if option['checked'] != (option['id'] in wanted)]
            return [str(choice)]
        if question['harness'] in ('dsh', 'agy') or question['harness'] == 'claude' and question['multiple']:
            if question['multiple']:
                keys = []
                focus = question['selected']
                for option in question['choices']:
                    option_id = option['id']
                    if not option.get('other') and option['checked'] != (option_id in choice):
                        keys.extend(cls._move(focus, option_id) + ['Space'])
                        focus = option_id
                # Enter on a Claude option toggles it. Move to Next/Submit
                # and verify the cursor there before committing below.
                if question['harness'] == 'claude':
                    keys.extend(cls._move(focus, len(question['choices']) + (raw is None)))
                return keys
            if raw is not None and question['harness'] == 'dsh':
                return ['Tab']
            return cls._move(question['selected'], choice) + ['Enter']
        keys = cls._move(question['selected'], choice)
        if question['harness'] == 'claude' and raw is not None:
            return keys
        return keys + (['Tab'] if raw is not None else ['Enter'])

    async def _question_keys(self, pane, snapshot, question, choice, keys, raw, valid, *, check=None):
        """Validate the active question again after entering an answer editor."""
        async def observe():
            nonlocal screen
            if valid is not None and not valid():
                raise RuntimeError('question answer expired')
            # Read soft-wrapped startup warnings as joined lines, as at issue
            # time. Styled rows can split a word and change the parsed body.
            current = await self.bridge.approval_capture_locked(pane, styled=not question.get('startup'))
            if current['identity'] != snapshot['identity']:
                raise RuntimeError('question pane changed')
            screen = current['text']
            return parse_screen(screen, current['command'], question['harness'])

        screen, reverify = '', False

        async def wait_for(test):
            nonlocal reverify
            while True:
                view = await observe()
                if view is not None:
                    if not same_question(question, view):
                        raise RuntimeError('question changed during input')
                    if test(view):
                        reverify = True
                        return view
                await asyncio.sleep(.06)

        async def write(batch):
            nonlocal wrote
            if check is not None and (wrote or reverify) and not await check():
                raise RuntimeError('question target changed')
            await self.bridge.approval_keys_locked(pane, batch)
            wrote = True

        wrote = False
        try:
            if question.get('_submit'):
                # Move first, then verify the entire summary and focused row
                # before committing either Submit answers or Cancel.
                if keys[:-1]:
                    await write(keys[:-1])
                    await wait_for(lambda view: view['selected'] == choice)
                    if check is not None and not await check():
                        raise RuntimeError('question target changed')
                if await observe() != dict(question, selected=choice, default=choice):
                    raise RuntimeError('answers changed before confirmation')
                await self.bridge.approval_keys_locked(pane, ['Enter'])
                return
            if keys:
                await write(keys)
            if question['harness'] == 'claude' and raw is not None:
                marks = [option['id'] for option in question['choices'] if not option.get('other')
                         and (option.get('checked') if question['mode'] == 'other' else
                              question['multiple'] and option['id'] in choice)]
                answered, wanted = None, ''.join(raw.decode('utf-8').split())

                async def written(editing):
                    """Wait until the panel shows this answer; one taller than the screen shows its end."""
                    nonlocal answered
                    while True:
                        view, before = await observe(), answered
                        answered = claude_written_answer(screen)
                        if view is not None and (not same_question(question, view) or marks != [
                                option['id'] for option in view['choices']
                                if option.get('checked') and not option.get('other')]):
                            raise RuntimeError('question changed during input')
                        if answered and answered == before and answered['editing'] == editing:
                            draft = ''.join(answered['draft'].split())
                            if (view is not None or answered['cut']) and (draft == wanted or not answered['whole']
                                                                          and draft and wanted.endswith(draft)):
                                return
                        await asyncio.sleep(.06)

                current = await wait_for(lambda view: view['mode'] == 'other')
                if current['draft'] or marks != [option['id'] for option in current['choices'] if option.get('checked')]:
                    raise RuntimeError('answer editor changed or is occupied')
                await write(['-H', *(f'{byte:02x}' for byte in b'\x1b[200~' + raw + b'\x1b[201~')])
                await written(True)
                if question['multiple']:
                    await write(['Down'])
                    await written(False)
                await write(['Enter'])
                return
            if question['multiple'] and question['mode'] == 'choice':
                wanted = {option['id'] for option in question['choices']
                          if option['id'] in choice and (question['harness'] == 'hermes' or not option.get('other'))}
                def ticked(view):
                    return (view['mode'] == 'choice' and view['multiple'] and
                            (view['harness'] != 'claude' or view['selected'] == len(view['choices']) + 1) and
                            {option['id'] for option in view['choices'] if option['checked']} == wanted)
                current = await wait_for(ticked)
                commit = ['Enter']
                if question['harness'] == 'agy':
                    # Enter submits on a choice, but opens the editor on the write-in row.
                    # Like Claude's, the cursor is verified there before committing.
                    other = next(option['id'] for option in question['choices'] if option.get('other'))
                    target = min(current['selected'], other - 1) if raw is None else other
                    if target != current['selected']:
                        await write(self._move(current['selected'], target))
                        await wait_for(lambda view: ticked(view) and view['selected'] == target)
                elif raw is not None and question['harness'] == 'dsh':
                    commit = ['Tab']
                await write(commit)
            if raw is None:
                return
            if question['mode'] == 'choice':
                current = await wait_for(lambda view: view['mode'] == 'other')
                if current['draft'] or (question['harness'] == 'codex' and current['selected'] != choice):
                    raise RuntimeError('Other editor changed or is occupied')
            batch = b'\x1b[200~' + raw + b'\x1b[201~'
            await write(['-H', *(f'{byte:02x}' for byte in batch)])
            wanted = raw.decode('utf-8').strip()
            previous = None
            def settled(view):
                nonlocal previous
                if view['mode'] != 'other':
                    raise RuntimeError('answer editor closed')
                draft = view['draft']
                stable = draft == previous and draft.replace('\n', '') == wanted
                previous = draft
                return stable
            await asyncio.sleep(.06)
            await wait_for(settled)
            await write(['Enter'])
        except ApprovalNotSent:
            if not wrote:
                raise
            raise RuntimeError('question input already started') from None

    async def _retry_dsh_permission(self, pane, keys, snapshot, parsed, row, layout, *, check, current):
        # The first send was refused before its first byte. A timer tick can
        # race the next capture too. Never retry an uncertain write.
        for attempt in range(2):
            if not current() or (check is not None and not await check()):
                raise ApprovalNotSent('admission_refused')
            if (self.bridge._approval_generation(pane)[1] != layout
                    or not self.harness_resolver or await self.harness_resolver(pane) != 'dsh'):
                raise ApprovalNotSent('dsh_approval_changed')
            try:
                fresh = await self.bridge.approval_capture_locked(pane, wrapped_harness='dsh')
            except ApprovalCaptureRevisionChanged:
                if attempt == 1:
                    raise ApprovalNotSent('screen_revision_changed') from None
                continue
            except ApprovalCaptureTargetChanged:
                raise ApprovalNotSent('dsh_approval_changed') from None
            except RuntimeError:
                raise ApprovalNotSent('target_unavailable') from None
            verified = parse_dsh_approval(fresh['text'], 'dsh', fresh['command'])
            if (fresh['identity'] != snapshot['identity'] or self.bridge._approval_generation(pane)[1] != layout
                    or verified != parsed or self._digest(fresh, verified) != row['digest']):
                raise ApprovalNotSent('dsh_approval_changed')
            if not current():
                raise ApprovalNotSent('admission_refused')

            def screen_matches(text):
                menu = parse_dsh_approval(text, 'dsh', 'dsh')
                return menu == parsed and self._digest(snapshot, menu) == row['digest']

            try:
                await self.bridge.approval_keys_locked(
                    pane, keys, authorize=current, dsh_retry=(snapshot['identity'], layout, screen_matches))
                return
            except ApprovalNotSent as exc:
                if attempt == 1 or exc.reason != 'screen_revision_changed':
                    raise

    async def _redrawn_permission_keys(self, pane, keys, snapshot, row, *, check, current):
        if self.harness_resolver and await self.harness_resolver(pane) != snapshot['harness']:
            raise ApprovalNotSent('admission_refused')
        if check is not None and not await check():
            raise ApprovalNotSent('admission_refused')
        refreshed, _ = await self._permission(pane, snapshot)
        if (not refreshed or not refreshed['record_digest'] or not callable(refreshed['_record_current'])
                or self._digest(snapshot, refreshed) != row['digest']):
            raise ApprovalNotSent('screen_revision_changed')
        expected = parse_permission_screen(snapshot['text'], snapshot['harness'], snapshot['command'])

        def screen_matches(text):
            return parse_permission_screen(text, snapshot['harness'], snapshot['command']) == expected

        def still_current():
            return current() and refreshed['_record_current']()

        await self.bridge.approval_keys_locked(
            pane, keys, redraw=(snapshot['identity'], screen_matches, still_current))

    async def answer(self, pane, owner, token, choice, operation, *, text=None,
                     check=None, claim=None, valid=None):
        if (not isinstance(operation, str) or not re.fullmatch(r'[\w-]{1,96}', operation)
                or not isinstance(token, str) or not valid_choice(choice)):
            return dict(state='refused', message='Response not sent — invalid request')
        receipt_key = (owner, operation)
        started = False;row = None;keys = [];record_digest = None
        refusal_reason = None
        hermes = False
        dsh_question = False
        try:
            async with asyncio.timeout(5):
                async with self.bridge._write_lock:
                    if receipt_key in self.receipts:
                        return self.receipts[receipt_key]
                    item = self.tokens.get(token)
                    if (not item or item['owner'] is not owner or item['pane'] != pane
                            or item['incarnation'] != self.bridge._incarnation):
                        return dict(state='refused', message='Response not sent — approval expired')
                    row = item['row']
                    original = row['parsed']
                    hermes = original['kind'] == 'permission' and original.get('harness') == 'hermes'
                    dsh_question = original['kind'] == 'question' and original.get('harness') == 'dsh'
                    if row['used']:
                        return dict(state='refused', message='Response not sent — already answered or changed')
                    if self.screens.get(pane) is not row or (hermes and pane in self.hermes_terminal_review):
                        if hermes:
                            return self._hermes_changed(pane)
                        return dict(state='refused', message='Response not sent — already answered or changed')
                    if not self._valid(pane):
                        return dict(state='unavailable', message='Pane unavailable')
                    snapshot = await self._capture(pane)
                    parsed = self._parse(snapshot)
                    wrapped_dsh = (parsed and parsed['kind'] == 'permission' and parsed.get('harness') == 'dsh'
                                   and isinstance(snapshot['identity'][-1], tuple))
                    if wrapped_dsh:
                        layout = self.bridge._approval_generation(pane)[1]
                    if parsed is None and original['kind'] == 'question':
                        await asyncio.sleep(.1)  # Perhaps half drawn: read once more.
                        snapshot = await self._capture(pane)
                        parsed = self._parse(snapshot)
                    if parsed is None:
                        parsed, _ = await self._permission(pane, snapshot)
                    if self._digest(snapshot, parsed) != row['digest']:
                        if hermes:
                            return self._hermes_changed(pane)
                        await self._view(pane, owner, snapshot)
                        return dict(state='changed', message='Approval changed — review again')
                    if not parsed:
                        return dict(state='refused', message='Response not sent — panel changed')
                    record_digest = parsed.get('record_digest')
                    is_question = parsed['kind'] == 'question'
                    freeform = is_question and parsed['mode'] == 'other'
                    multiple = is_question and parsed['multiple'] and not freeform
                    requested = choice if isinstance(choice, list) else [choice]
                    options = [option for option in parsed['choices'] if option['id'] in requested]
                    if (multiple != isinstance(choice, list) or
                            (choice != 0 if freeform else len(options) != len(requested))):
                        return dict(state='refused', message='Response not sent — invalid choice')
                    if any(option.get('input') for option in options):
                        return dict(state='refused', message='This choice needs text — answer in Terminal')
                    raw = None
                    if is_question:
                        if parsed['draft']:
                            return dict(state='refused', message='The answer editor already contains a draft')
                        if freeform or any(option.get('other') for option in options):
                            from mobile_input import InputRefused, validate_text
                            try:
                                raw = validate_text(text, allow_newline=parsed['harness'] == 'claude')
                            except InputRefused:
                                return dict(state='refused', message='Enter an answer for Other', retryable=True)
                        elif text is not None:
                            return dict(state='refused', message='Choose Other to enter a written answer')
                        keys = self._answer_plan(parsed, choice, raw)
                    elif text is not None:
                        return dict(state='refused', message='This approval only accepts a choice')
                    elif parsed['kind'] == 'command' and parsed.get('harness') != 'agy':
                        keys = [['y'], ['p'], ['Escape']][choice - 1]
                    elif parsed['kind'] == 'cancel':
                        keys = ['Escape']
                    else:
                        keys = self._move(parsed['selected'], choice) + ['Enter']
                    # Consume across tabs before the first possible key write.
                    if check is not None and not await check():
                        if hermes:
                            return self._hermes_changed(pane)
                        return dict(state='refused', message='Pane changed — review again')
                    if claim is not None and not claim():
                        return dict(state='refused', message='Response not sent — input expired')
                    row['used'] = True
                    warning = self._log(pane, operation, choice, keys, 'dispatching', record_digest,
                                        startup=parsed.get('startup'))
                    started = True
                    if is_question:
                        await self._question_keys(pane, snapshot, parsed, choice, keys, raw, valid, check=check)
                    else:
                        def current():
                            return (self._valid(pane) and self.screens.get(pane) is row
                                    and self.tokens.get(token) is item and row['used']
                                    and self.bridge._incarnation == item['incarnation']
                                    and (valid is None or valid()))

                        record_current = parsed.get('_record_current')
                        guard = {}
                        if callable(record_current):
                            guard['authorize'] = lambda: current() and record_current()
                        elif (hermes or parsed['kind'] in ('command', 'mcp')
                              or parsed['kind'] == 'permission' and parsed.get('harness') == 'dsh'):
                            guard['authorize'] = current
                        try:
                            await self.bridge.approval_keys_locked(pane, keys, **guard)
                        except ApprovalNotSent as exc:
                            if wrapped_dsh and exc.reason == 'screen_revision_changed':
                                await self._retry_dsh_permission(
                                    pane, keys, snapshot, parsed, row, layout, check=check, current=current)
                            elif (parsed.get('harness') == 'claude' and exc.reason == 'screen_revision_changed'
                                  and parsed['kind'] == 'permission' and isinstance(snapshot['identity'][-1], tuple)):
                                await self._redrawn_permission_keys(
                                    pane, keys, snapshot, row, check=check, current=current)
                            else:
                                raise
                    result = dict(state='sent', message='Response sent · Waiting for terminal', logWarning=warning)
        except ApprovalNotSent as exc:
            # Admission/revision checks failed before any possible key byte.
            # A fresh inspect may offer this unchanged approval again.
            if row is not None:
                row['used'] = False
            refusal_reason = exc.reason
            message = 'Response not sent — terminal changed or input refused'
            if dsh_question and refusal_reason == 'screen_revision_changed':
                message = 'Response not sent — terminal redrew before input. Review the question and try again.'
            result = (self._hermes_changed(pane) if hermes else
                      dict(state='refused', message=message, retryable=True))
            if refusal_reason == 'dsh_approval_changed':
                self.tokens.pop(token, None)
                if self.screens.get(pane) is row:
                    del self.screens[pane]
                result = dict(state='changed', message='Approval changed — review again')
        except (Exception, asyncio.CancelledError):
            message = ('Response not sent — could not verify the current question. Please try again.'
                       if dsh_question else 'Response not sent')
            result = dict(state='unknown' if started else 'refused',
                          message='Outcome unknown — check terminal' if started else message, retryable=not started)
        if row is not None and started:
            log_warning = self._log(pane, operation, choice, keys, result['state'], record_digest,
                                    refusal_reason=refusal_reason, startup=original.get('startup'))
            result['logWarning'] = log_warning or result.get('logWarning', False)
        if row is not None and row['used']:
            row['result'] = result
            parsed = row.get('parsed')
            if (result['state'] == 'sent' and parsed.get('harness') == 'agy'
                    and (parsed['kind'] == 'mcp' or parsed.get('menu') == 'usage-limit')):
                row['repeat_after'] = time.monotonic() + AGY_MCP_REPEAT_SECONDS
            content = self._content(parsed)
            self.answered[pane] = (content, row)
        if len(self.receipts) >= 512:
            self.receipts.pop(next(iter(self.receipts)))
        self.receipts[receipt_key] = result
        return result
