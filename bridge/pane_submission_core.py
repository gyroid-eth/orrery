"""Shared pane capture, draft matching and guarded tmux key primitives.

Standard library only. Clients decode their own metadata, provide a ScreenParser
subclass for their Frame and editor policies, and own all submission side effects.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from dataclasses import dataclass, replace
from functools import partial
from unicodedata import category, east_asian_width


MCP_PREPARING = '@orrery-agy-mcp-preparing'
MCP_PREPARATION_WAIT = 24.0
KEY_REFUSED = 'orrery-pane-key-state-changed'
POLL = .06
TIMEOUT = 5.0
REDRAW_GRACE = 1.0
SLASH_MENU_WAIT = .30
SLASH_MAX_STEPS = 3
SUBMISSION_CLEAR_GRACE = .25
SHELLS = frozenset({
    'ash', 'bash', 'busybox', 'cmd', 'csh', 'dash', 'elvish', 'fish', 'hush',
    'ksh', 'ksh93', 'mksh', 'nu', 'nushell', 'pdksh', 'powershell', 'pwsh',
    'sh', 'tcsh', 'xonsh', 'yash', 'zsh',
})
CONTROL_BYTES = re.compile(r'[\x00-\x1f\x7f-\x9f]')
MULTILINE_CONTROLS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]')
EDITOR_EXECUTABLES = {
    'agy': {'agy', 'gemini'},
    'claude': {'claude'},
    'codex': {'codex'},
    'dsh': {'dsh'},
    'hermes': {'hermes'},
}
# Codex puts free text here: "Working", a reasoning heading, "Reconnecting... 3/5",
# an MCP server list. Only the elapsed time and the interrupt hint are fixed.
CODEX_STATUS_ROW = re.compile(
    r'^[•◦] (?P<label>\S.{0,159}?) \((?:\d+h )?(?:\d+m )?\d+s • esc to interrupt(?:\)(?: · .*)?)?…?$')
CODEX_DIM_CLOCK = re.compile(r'\x1b\[(?:\d+;)*2m\((?:\d+h )?(?:\d+m )?\d+s • ')
PROMPT = re.compile(r'^(\s*(?:(?:[⌸│☤]|[\w.-]+)\s+)?)([❯›»>⌘☤])(?:[ \u00a0]+|$)(.*)')
BORDER = re.compile(r'^[╭╰]?[─━]{8,}[╮╯]?$')
CLAUDE_NAMED_BORDER = re.compile(r'^[─━]{8,}[ \t]+\S(?:.*\S)?[ \t]+[─━]+$')
CLAUDE_SCROLLED_BORDER = re.compile(
    r'^[─━]{2,}[ \t]+[↑↓][ \t]+\d+[ \t]+more(?:[ \t]+[─━]+(?:[ \t]+\S(?:.*\S)?[ \t]+[─━]+)?)?$')
SGR = re.compile(r'\x1b\[[0-9;:]*m')
OSC8 = re.compile(r'\x1b\]8;[^;\x1b\x07]*;[^\x1b\x07]*(?:\x1b\\|\x07)')
DIM = re.compile(r'\x1b\[(?:[0-9]+;)*2(?:;[0-9]+)*m')
CLAUDE_QUEUE_HINT = 'Press up to edit queued messages'
# Claude light uses the muted foreground instead of dim. Command names
# also use foreground colors, so require a single complete non-command run.
CLAUDE_LIGHT_SUGGESTION = re.compile(r'[  ]\x1b\[38;5;240m[^\s/!\x1b][^\x1b]*\x1b\[39m')
CLAUDE_SUGGESTION = re.compile(r'^[  ]*\x1b\[(?:[0-9]+;)*2(?:;[0-9]+)*m[^\x1b]+(?:\x1b\[(?:0|22)?m[  ]*)?$')
CLAUDE_ARGUMENT_HINT = re.compile(r'\x1b\[(?:38;5;246|(?:0;)?2)m[^\x1b]+'
                                  r'(?:\x1b\[(?:0|22|39)?m)?[ \t]*$')
COLLAPSED = re.compile(r'\[Pasted text #\d+(?: \+(\d+) lines?)?\]')
HERMES_PASTE = re.compile(r'\[Pastedtext#(\d+):(\d+)lines→/.+/pastes/paste_\1_\d{6}\.txt\]')
HERMES_HINT = re.compile(r'^(?:msg=[\w-]+ · /queue · /bg · /steer · Ctrl\+C cancel|cli\.tui\.placeholder_busy)$')
HERMES_STATUS = re.compile(r'^(?:[^│]+ │ )?☤ (?!❯(?:\s|$))\S')
HERMES_FLAT_STATUS = re.compile(r'^─ (ready|working|busy) │ [^│]+ │ [^│]+ │ voice (?:on|off)(?: │ .*?)?\s+─ \S')
HERMES_MENU_TOP = re.compile(r'^ *╔═{8,}╗┃?$')
HERMES_MENU_BOTTOM = re.compile(r'^ *╚═{8,}╝┃?$')
HERMES_BOX_ROW = re.compile(r'^ *║(.*)║┃?$')
HERMES_PICKER_PROMPT = re.compile(r'(?:☤(?: ❯)?|(?:[\w.-]+ )?❯)(?: |$)')
HERMES_EDITOR_ROWS = 8
ITALIC_CHANGE = re.compile(r'\x1b\[(0|3|23)m')
HERMES_TOOL_PROGRESS = re.compile(
    r'^  [^ \t┊│].* {2}\(\s*(?:\d+\.\ds|\d+m[0-5]\ds|cli\.shared\.duration_(?:s|ms_compact))'
    r'(?: · ↓ \d+(?:\.\d+)?[kM]? tok)?\)$')
HERMES_GHOST = re.compile(r'\x1b\[38;5;241m[^\x1b]+\x1b\[39m[ \t]*$')
HERMES_MENU_STYLING = re.compile(r'\x1b\[(?:[0-9]+;)*48;[25];[0-9;]+m')
PASTING = re.compile(r'^\s*(?:Pasting(?:…|\.\.\.)|Waiting for startup\b)', re.I)
# While messages wait for the turn to end, the queue hint takes the place of "esc to cancel".
AGY_MODE = re.compile(
    rf'^(?:(?:\? for shortcuts|esc to cancel|{CLAUDE_QUEUE_HINT})\s{{2,}})?(?:auto|plan|accept[- ]edits)\s+·\s+', re.I)
AGY_MODE_ONLY = re.compile(r'^(?:(?:\? for shortcuts|esc to cancel)\s{2,})?(?:auto|plan|accept[- ]edits)$', re.I)
AGY_MODEL_FOOTER = re.compile(
    r'^(?:(?:\? for shortcuts|esc to cancel)\s{2,})?[^·\n]+\s+·\s+(?:low|medium|high|xhigh|max)$',
    re.I)
AGY_SCROLL_TEXT = r'↑ [1-9]\d* more lines?'
AGY_SCROLL_MARKER = re.compile(
    rf'(?:{SGR.pattern}|[ \t])*\x1b\[90m{AGY_SCROLL_TEXT}(?:{SGR.pattern})*[ \t]*')
AGY_PASTE = re.compile(r'\[Pasted\s+text\s+#[1-9]\d*\s+([1-9][0-9]{0,8})\s+chars\]')
AGY_PLACEHOLDER = {
    'Auto mode: edits & safe commands auto-approved (shift+tab to cycle)',
    'Accept-edits mode: file edits auto-approved (shift+tab to cycle)',
    'Plan mode: research & plan only (shift+tab to cycle)',
    'Best-of-N mode: parallel arms, /model to pick models (shift+tab to cycle)',
}
DSH_PLACEHOLDER = 'Say something, or type / for commands…'
DSH_COMPACT_WELCOME_PROMPT = re.compile(r'^(\s*│ )(❯)(\S.*)$')
DSH_PASTE = re.compile(
    r'▸ ([1-9][0-9]{0,8}) lines?・([1-9][0-9]{0,8})'
    r'(?: chars?・(?:(?P<preview>.+?)・)?hover to peek| *・hover to\n +chars? +peek)')
DSH_PASTE_STYLE = re.compile(r'\x1b\[38;5;145m(?=▸ )')
SLASH_NAME = re.compile(r'/[\w.:-]+')
CODEX_SKILL_NAME = r'[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)*'
CODEX_SKILL_TOKEN = re.compile(r'\$' + CODEX_SKILL_NAME)
CODEX_SKILL_ROW = re.compile(r'^(?:([›»]) | {2})(' + CODEX_SKILL_NAME + r')[ \t]{2,}\[Skill\](?:[ \t]|$)')
CODEX_MENTION_ROW = re.compile(r'^  \S.*?  (?P<tag>\[[^\[\]]+\])(?:[ \t]|$)')
CODEX_INSERT_HINTS = ('enter/tab insert · esc close', 'enter insert · esc close')
SENSITIVE_SLASH_COMMANDS = ('/login', '/logout', '/clear', '/exit', '/quit', '/new')
SLASH_OPTION = re.compile(r'^[ \t]{2,}' + SLASH_NAME.pattern + r'(?=[ \t]|$)')
CLAUDE_SLASH_SELECTION = re.compile(r'^[ \t]+❯[ \t]+(' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
CODEX_SLASH_SELECTION = re.compile(r'^[›»][ \t]+(' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
SLASH_CONTINUATION = re.compile(r'^[ \t]{8,}[^ \t/❯]')
REVERSE_VIDEO = re.compile(r'\x1b\[(?:[0-9]+;)*7(?:;[0-9]+)*m')
CODEX_PICKER_BACKGROUND = re.compile(r'\x1b\[48;2;(?:[0-9]{1,3};){2}[0-9]{1,3}m\Z')
DSH_COMMAND_MENU = re.compile(r'^\s*╭─ commands · (\d+) items? ─+╮$')
DSH_COMMAND_ROW = re.compile(r'^ *│ (?:(❯) | {2})([\w.:-]+)(?=[ \t]|│|$)')
HERMES_BOX_COMMAND = re.compile(r'^ {2}(' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
AGY_COMMAND_ROW = re.compile(r'^([> ]) (' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
AGY_COMMAND_HELP = '↑/↓ Navigate · enter Select · tab Complete'
AGY_COMMAND_MORE = re.compile(r'[↑↓] [1-9]\d* more')
AGY_WORKING = re.compile(r'^[\u2800-\u28ff]\s+Working(?:…|\.\.\.)$')
AGY_SPINNER = re.compile(r'^[\u2800-\u28ff]\s+\S.*(?:…|\.\.\.)(?: (?:\d+h )?(?:\d+m )?\d+s)?$')
AGY_TOOL_RUNNING = re.compile(r'^● \[\d{2}:\d{2}:\d{2}\] \S.* running$')
# Same clock as _AGY_TASK in dashboard/screen_activity.py.
AGY_TIMER = re.compile(
    r'● \[(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d\] \d+[hms](?: \d+[ms]){0,2} timer running')
CODEX_PASTE = re.compile(r'\[PastedContent([1-9][0-9]{0,8})chars\]')
CODEX_PASTE_STYLE = re.compile(r'\x1b\[(?:36|38;5;6)m(?=\[Pasted)')
CODEX_QUEUE_HINT = 'tab to queue message'
CODEX_STARS = ' ⠁⠂⠄⠈⠐⠠⡀⢀'
CODEX_STAR_PROMPT = re.compile(rf'[›»][{CODEX_STARS}]Ask Codex to do anything[{CODEX_STARS}]*')
CODEX_DIM_HINT = re.compile(r'\x1b\[2m(?:\x1b\[38;2;\d+;\d+;\d+m)?Ask Codex to do anything\x1b\[(?:0|22)m')
CODEX_CONTEXT_FOOTER = re.compile(r'(?:Context (?:100|[1-9]?\d)% (?:left|used)|(?:100|[1-9]?\d)% context left)')
CODEX_EFFORT_FOOTER = re.compile(
    r'[^·\n]+\s+(?:default|none|minimal|low|medium|high|xhigh|max|ultra|persistent)(?:\s+·(?:\s+.*)?)?', re.I)
# Codex marks the viewport edge with a dim arrow, even flush against the text.
CODEX_SCROLL_ARROW = re.compile(rf'{DIM.pattern}([↑↓])(?:{SGR.pattern})*[ \t]*$')
AGY_ARGUMENT_HINT = re.compile(r'\x1b\[90m\[[A-Za-z0-9_-]+\](?:\x1b\[(?:39|0)m)? *$')
# Normalization requires agy's actual column-0 layout (1-2 spaces after the
# braille glyph) so indented transcript or arbitrary braille lines stay literal.
AGY_SPINNER_ROW = re.compile(r'^[\u2800-\u28ff] {1,2}\S.*(?:…|\.\.\.)(?: (?:\d+h )?(?:\d+m )?\d+s)?$')
AGY_SPINNER_NORMALIZED = '\x00agy-spinner\x00'


@dataclass(frozen=True)
class SlashMenu:
    present: bool
    selected_command: str | None = None
    candidates: tuple[str, ...] = ()
    selected_index: int | None = None
    screen: tuple[str, ...] = ()
    inserts_skill: bool = False
    complete: bool = False


def _candidate_menu(candidates, selected, screen, *, inserts_skill=False, complete=False):
    index = selected[0] if len(selected) == 1 else None
    return SlashMenu(True, candidates[index] if index is not None else None,
                     tuple(candidates), index, tuple(screen), inserts_skill, bool(screen) and complete)


class FrameProperties:
    """Shared behavior of the clients' differently shaped frame dataclasses."""

    @property
    def identity(self):
        return self.socket, self.server, self.pane, self.process

    @property
    def has_output_generation(self):
        return bool(self.key_state and not self.key_state.startswith(':'))

    @property
    def empty(self):
        return self.draft == '' and not self.waiting and not self.selected

    def allows_paste(self, text, *, operator=False):
        if self.hermes_busy and not operator and not SLASH_NAME.fullmatch(text):
            # Hermes dispatches slash commands locally. Other input can
            # interrupt a running turn, depending on its busy input mode.
            return False
        if self.bracketed is not None:
            return self.bracketed
        # Before tmux 3.7, paste-buffer -p can see the mode but formats
        # cannot. Preserve TUI paste on those releases. In a shell, LF and
        # other control characters may be acted on before the draft is visible.
        return bool(self.foreground_command) and (
            self.foreground_command not in SHELLS
            or not CONTROL_BYTES.search(text)
            or self.wrapped_editor and not MULTILINE_CONTROLS.search(text))


def _slash_selection(lines, plain, start, *, codex):
    """Read the picker directly above the editor and identify its active row."""
    selection = CODEX_SLASH_SELECTION if codex else CLAUDE_SLASH_SELECTION
    # Codex separates the inline picker from the editor with a blank row.
    # Claude uses the top border and can show options below the selected row.
    # In a narrow pane Claude wraps a long description onto indented rows
    # that carry no command name; they belong to the option above them.
    present = False
    for index in range(start - 2, max(-1, start - 24), -1):
        row = plain[index]
        match = selection.match(row)
        if match:
            highlight = lines[index][:lines[index].index(match[0][0])]
            # Codex can draw the active row with an RGB background instead
            # of reverse video. In both cases the style precedes its marker.
            if not codex or REVERSE_VIDEO.search(highlight) or CODEX_PICKER_BACKGROUND.search(highlight):
                return SlashMenu(True, match[1])
            return SlashMenu(True)
        if SLASH_OPTION.match(row):
            present = True
        elif codex or not SLASH_CONTINUATION.match(row):
            break
    return SlashMenu(present)


def _codex_slash_menu(lines, plain, start, cursor):
    if start < 2 or plain[start - 1].strip():
        return SlashMenu(False)
    return _slash_selection(lines, plain, start, codex=True)


def _codex_skill_menu(lines, plain, start):
    floor = max(0, start - 24)
    hint = next((i for i in range(start - 1, floor - 1, -1) if plain[i].strip()), None)
    if hint is None:
        return SlashMenu(False)
    if plain[hint].strip().lower() not in CODEX_INSERT_HINTS:
        return SlashMenu(True, inserts_skill=True) if CODEX_SKILL_ROW.match(plain[hint]) else SlashMenu(False)
    candidates, selected = [], []
    title_column = None
    for index in range(hint - 1, floor - 1, -1):
        if not plain[index].strip():
            if candidates or title_column is not None:
                break
            continue
        match = CODEX_SKILL_ROW.match(plain[index])
        # Codex mixes skills, apps and plugins, including provider-specific tags.
        # Cross unselected titles only in the same column as the selected [Skill].
        # Include the bracket because _row_width strips trailing padding.
        if not match or title_column is not None:
            if match:
                tag = plain[index].index('[Skill]')
            elif title := CODEX_MENTION_ROW.match(plain[index]):
                tag = title.start('tag')
            else:
                break
            column = _row_width(plain[index][:tag + 1])
            if title_column is not None and column != title_column:
                return SlashMenu(True, inserts_skill=True)
            title_column = column
            if not match:
                continue
        if match[1]:
            highlight = lines[index].split(match[1], 1)[0]
            if not (REVERSE_VIDEO.search(highlight) or CODEX_PICKER_BACKGROUND.search(highlight)):
                return SlashMenu(True, inserts_skill=True)
            selected.append(len(candidates))
        candidates.append('$' + match[2])
    return _candidate_menu(candidates, selected, (), inserts_skill=True)


def _hermes_top_menu(lines, plain, start, draft_start):
    if not start:
        return SlashMenu(False)
    previous = plain[start - 1].rstrip()
    if not HERMES_MENU_BOTTOM.fullmatch(previous):
        option = HERMES_BOX_ROW.fullmatch(previous)
        return SlashMenu(bool(option and HERMES_BOX_COMMAND.match(option[1])))
    for header in range(start - 2, max(-1, start - 24), -1):
        if HERMES_MENU_TOP.fullmatch(plain[header].rstrip()):
            break
        if not HERMES_BOX_ROW.fullmatch(plain[header].rstrip()):
            return SlashMenu(True)
    else:
        return SlashMenu(True)
    candidates, selected = [], []
    screen = [row.rstrip().removesuffix('┃') for row in plain]
    # Prompt Toolkit previews the selected completion in the buffer as the
    # highlight moves. The caller verifies that change separately.
    screen[start] = plain[start][:draft_start]
    for index in range(header + 1, start - 1):
        body = HERMES_BOX_ROW.fullmatch(plain[index].rstrip())[1]
        if match := HERMES_BOX_COMMAND.match(body):
            highlight = lines[index].split(match[1], 1)[0]
            if HERMES_MENU_STYLING.search(highlight):
                selected.append(len(candidates))
            candidates.append(match[1])
        elif not body.startswith('    '):
            return SlashMenu(True)
    return _candidate_menu(candidates, selected, screen)


def spinner_index(plain, start):
    """Return the only spinner index in the three plain rows above the prompt, or None."""
    candidates = [index for index in range(max(0, start - 3), start)
                  if AGY_SPINNER_ROW.fullmatch(plain[index].rstrip())]
    return candidates[0] if len(candidates) == 1 else None


def normalize_spinner_row(screen, start):
    """Mask one column-zero spinner in the three plain rows above the prompt."""
    index = spinner_index(screen, start)
    if index is not None:
        screen[index] = AGY_SPINNER_NORMALIZED


def _agy_slash_menu(lines, plain, start, cursor, *, normalize_agy_spinner):
    first = cursor + 2  # The menu starts below the editor's lower rule.
    if first >= len(plain) or not BORDER.fullmatch(plain[first - 1].strip()):
        return SlashMenu(False)
    screen = [row.rstrip() for row in plain]
    if normalize_agy_spinner:
        normalize_spinner_row(screen, start)
    stop = min(len(plain), cursor + 20)
    footer = next((index for index in range(first, stop)
                   if screen[index].strip().casefold() == AGY_COMMAND_HELP.casefold()), None)
    if footer is None:
        # A cropped picker can still block literal input. Its rows cannot
        # authorize navigation without the native controls below them.
        return SlashMenu(any(AGY_COMMAND_ROW.match(row) for row in screen[first:stop]))
    if [row.strip() for row in screen[first:footer] if row.strip()] == ['No matches']:
        return SlashMenu(False)
    candidates = []
    selected = []
    complete = True
    for index in range(first, footer):
        row = screen[index]
        label = row.strip()
        if label == 'No matches':
            return SlashMenu(True)
        if match := AGY_COMMAND_ROW.match(row):
            if match[1] == '>':
                selected.append(len(candidates))
            candidates.append(match[2])
            # Highlighting may change the marker's styling and the row padding.
            screen[index] = ' '.join((match[2], row[match.end():].strip())).rstrip()
        elif AGY_COMMAND_MORE.fullmatch(label):
            complete = False
        elif label and not row.startswith('    '):
            # Options start at column two. Descriptions wrap farther right.
            return SlashMenu(True)
    return _candidate_menu(candidates, selected, screen if candidates else (), complete=complete)


def _hermes_picker_view(rows):
    """Identify Hermes's scroll-list overlays (/model and Ctrl+P Command Palette).

    Both hide the ☤ status bar and sit directly above the bottom composer.
    Normal Hermes prose keeps the ☤ status bar between text and the composer
    rule; Claude renders its mode/status footer below the lower rule.
    """
    if len(rows) < 6:
        return None
    if BORDER.fullmatch(rows[-1]) and rows[-3] == rows[-1] and HERMES_PICKER_PROMPT.match(rows[-2]):
        bottom = len(rows) - 4
    elif BORDER.fullmatch(rows[-2]) and HERMES_PICKER_PROMPT.match(rows[-1]):
        bottom = len(rows) - 3
    else:
        return None
    if bottom < 2:
        return None
    closed = re.fullmatch(r'╰─{8,}╯', rows[bottom]) is not None
    if not closed and not (rows[bottom].startswith('│') and rows[bottom].endswith('│')):
        return None
    for top in range(bottom - 1, -1, -1):
        row = rows[top]
        if row.startswith('│') and row.endswith('│'):
            continue
        match = re.fullmatch(r'╭─ (.+?) ─*╮', row)
        if not match:
            return None
        title = match[1]
        if not (title.startswith('⚙ ')
                or title.startswith('cli.tui.picker_title_')
                or title == 'cli.tui.palette_title'):
            return None
        body = rows[top + 1:bottom] if closed else rows[top + 1:bottom + 1]
        selected = sum(item.startswith('│ ❯ ') for item in body)
        if selected != 1 if closed else not (len(body) >= 2 and selected <= 1):
            return None
        if title == 'cli.tui.palette_title' or (title.startswith('⚙ ') and ' — ' not in title):
            return 'hermes', 'palette'
        return 'hermes', '/model'
    return None


def _slash_view(lines):
    """Identify a command's native view by its title and controls together."""
    rows = [row.strip() for row in lines if row.strip()]
    if not rows:
        return None
    if hermes_view := _hermes_picker_view(rows):
        return hermes_view
    footer = rows[-1]
    if footer == '←/→ to switch · Esc to close' and any(
            re.fullmatch(r'Help\s+General\s+Commands\s+Custom commands', row) for row in rows):
        return 'claude', '/help'
    if footer.endswith('Enter to save · Esc to cancel') and 'Select model' in rows:
        return 'claude', '/model'
    if footer == '↓ to navigate · ↑ to switch tabs · Esc to go back' and any(
            row.startswith('│ ⌕ Search settings…') for row in rows):
        return 'claude', '/config'
    if footer == 'enter select · esc back' and 'Select Model and Effort' in rows:
        return 'codex', '/model'
    if AGY_MODE.match(footer) or AGY_MODEL_FOOTER.fullmatch(footer) or AGY_MODE_ONLY.fullmatch(footer):
        controls = ' '.join(' '.join(rows[-3:-1]).split()).casefold()
        if controls.endswith('keyboard: ↑/↓ navigate ←/→ switch view esc close') and any(
                re.fullmatch(r'Antigravity CLI\s+general\s+commands\s+shortcuts', row) for row in rows):
            return 'agy', '/help'
        if controls.endswith('keyboard: ↑/↓ navigate ←/→ effort enter select esc go back') and 'Switch Model' in rows:
            return 'agy', '/model'
        if controls.endswith('keyboard: ↑/↓ navigate enter actions esc exit') and 'MCP Servers' in rows:
            return 'agy', '/mcp'
    for index, title in enumerate(rows):
        if title == 'Model' and index + 1 < len(rows) and rows[index+1].startswith(
                'Tab / Shift+Tab providers · ↑/↓ model · Enter select · Esc cancel'):
            return 'dsh', '/model'
        if title.startswith('╭─ cli.tui.picker_title_provider ─') and any(
                row.startswith('│ cli.tui.picker_current_hint') for row in rows[index+1:index+4]):
            return 'hermes', '/model'
    return None


def _box_edge(row):
    """A box border through its closing corner.

    tmux can leave one character of the previous frame beyond the right edge
    of a redrawn box. That character is outside the box, so it is not box
    content; the row inside the borders is still checked unchanged.
    """
    row = row.strip()
    corner = min((index for index in (row.find('╮'), row.find('╯')) if index >= 0),
                 default=-1)
    return row[:corner + 1] if corner >= 0 else row


def agy_running(above, tail, *, menu):
    if any(AGY_SPINNER.fullmatch(row.strip()) for row in above[-3:]):
        return True
    if menu:
        return False
    footers = [row for row in tail[1:] if AGY_MODE.match(row) or AGY_MODE_ONLY.fullmatch(row)]
    if any(row.casefold().startswith(('esc to cancel', CLAUDE_QUEUE_HINT.casefold())) for row in footers):
        return True
    # The turn is over. A command listed below the editor goes on in the background.
    if any(row.casefold().startswith('? for shortcuts') for row in footers):
        return False
    # While a tool is running, Antigravity can show its activity between
    # two rules below the editor instead of the spinner or cancel hint.
    # Scheduled timers may surround a tool. Require a closing rule and footer.
    running = False
    for row in tail[1:-1]:
        if BORDER.fullmatch(row):
            return running
        if AGY_TOOL_RUNNING.fullmatch(row) and not AGY_TIMER.fullmatch(row):
            running = True
    return False


def _hermes_compact_hint(styled, draft):
    # The busy prompt itself may be italic. Check the style at the first
    # character of the placeholder, after any reset between glyph and text.
    if not draft:
        return False
    prefix, found, _ = styled.partition(draft)
    changes = ITALIC_CHANGE.findall(prefix)
    return bool(found and changes and changes[-1] == '3')


def _row_width(row):
    return sum(2 if east_asian_width(c) in ('F', 'W') else 1
               for c in row.rstrip() if category(c) not in ('Mn', 'Me', 'Cf'))


@dataclass(frozen=True)
class Composer:
    """Observed screen facts for client activity, viewport and queue checks."""

    lines: list[str]
    plain: list[str]
    start: int
    cursor: int
    column: int
    prompt: re.Match
    body: list[str]
    draft: str
    editor: str | None
    above: list[str]
    tail: list[str]
    framed: bool
    footer: bool
    menu: bool
    flat_busy: bool
    hermes_busy: bool
    compact_hermes: bool
    scrolled: bool
    more_below: bool
    dsh_clipped: bool
    dsh_paste: re.Match | None
    scroll_marker: re.Match | None
    colorless_queue_hint: bool


class ScreenParser:
    """Parse the nine common tmux fields and the aligned, styled screen.

    Each client supplies its frame type and frame_fields() including running
    detection. Additional checks such as question panels belong in that hook,
    so the parser never imports a client's process or screen adapters.
    """

    prompt = PROMPT
    hermes_ghost = HERMES_GHOST
    box_edge = staticmethod(_box_edge)
    dsh_header = staticmethod(_box_edge)
    dsh_command_menu = DSH_COMMAND_MENU
    agy_scroll_marker = AGY_SCROLL_MARKER
    colorless_scroll = False

    def __init__(self, frame_type, *, normalize_agy_spinner, steer=False, agy_completion=False):
        self.frame_type = frame_type
        self.steer = steer
        self.agy_completion = agy_completion
        self.normalize_agy_spinner = normalize_agy_spinner

    @property
    def slash_pickers(self):
        return {
            'claude': self._claude_slash_menu,
            'codex': _codex_slash_menu,
            'dsh': self._dsh_slash_menu,
            'hermes': self._hermes_slash_menu,
            'agy': partial(_agy_slash_menu, normalize_agy_spinner=self.normalize_agy_spinner),
        }

    def frame_fields(self, composer):
        raise NotImplementedError

    def redrawing_frame(self, unavailable):
        return replace(unavailable, redrawing=True)

    def clipped_frame(self, unavailable, lines, plain, cursor, slash_view):
        return None

    def scrolled_claude_fields(self, plain, start, tail, cursor, column):
        return dict(draft_continues='↓' in tail[0])

    def claude_hint(self, styled, draft, at_prompt):
        return ('\x1b[3m' in styled or (draft == CLAUDE_QUEUE_HINT and DIM.search(styled))
                or CLAUDE_SUGGESTION.match(styled.partition('❯')[2]))

    def dsh_paste_card(self, lines, plain, start, cursor, column, prefix, draft):
        return None

    def _claude_slash_menu(self, lines, plain, start, cursor):
        border = self.box_edge(plain[start - 1]) if start else ''
        if start < 2 or not (BORDER.fullmatch(border) or CLAUDE_NAMED_BORDER.fullmatch(border)):
            return SlashMenu(False)
        return _slash_selection(lines, plain, start, codex=False)

    def _dsh_slash_menu(self, lines, plain, start, cursor):
        # The command box ends immediately above the editor's top border.
        if start < 3 or not BORDER.fullmatch(self.box_edge(plain[start - 2])):
            return SlashMenu(start >= 2 and bool(DSH_COMMAND_ROW.match(plain[start - 2])))
        floor = max(0, start - 24)
        saw_option = False
        for header in range(start - 3, floor - 1, -1):
            row = plain[header]
            if match := self.dsh_command_menu.fullmatch(self.dsh_header(row)):
                break
            if not row.strip().startswith('│'):
                return SlashMenu(saw_option)
            saw_option = saw_option or bool(DSH_COMMAND_ROW.match(row))
        else:
            return SlashMenu(saw_option)
        candidates, selected = [], []
        screen = [row.rstrip() for row in plain]
        for index in range(header + 1, start - 2):
            option = DSH_COMMAND_ROW.match(plain[index])
            if option is None:
                return SlashMenu(True)
            if option[1]:
                selected.append(len(candidates))
            candidates.append('/' + option[2])
            screen[index] = option[2] + ' ' + plain[index][option.end():].strip()
        # A clipped list still proves its highlighted row, but moving within it
        # would require tracking the viewport and positions that are off screen.
        # Scroll indicators sit outside the border matched by the header policy.
        header_suffix = plain[header].partition('╮')[2]
        return _candidate_menu(candidates, selected, screen if len(candidates) == int(match[1]) else (),
                               complete=not any(marker in header_suffix for marker in '▴▾'))

    def _hermes_status_before_rule(self, plain, start):
        # tmux can wrap the old full-width rule when a Cockpit client resizes
        # the pane. Its last fragment can be shorter than a complete rule.
        status = start - 1
        while status >= 0:
            row = self.box_edge(plain[status])
            if not (BORDER.fullmatch(row) or row and not row.strip('─')):
                break
            status -= 1
        if (0 <= status < start - 1 and BORDER.fullmatch(self.box_edge(plain[status+1]))
                and HERMES_STATUS.match(plain[status].strip())):
            return status
        return None

    def _hermes_slash_menu(self, lines, plain, start, cursor):
        """The compact menu sits directly below the composer without a rule."""
        first = cursor + 1
        lower_rule = first < len(plain) and BORDER.fullmatch(plain[first].strip())
        if lower_rule:
            first += 1
        elif self._hermes_status_before_rule(plain, start) is None:
            return SlashMenu(False)
        if first >= len(lines) or not HERMES_MENU_STYLING.search(lines[first]):
            return SlashMenu(False)
        matches = []
        for row, styled in zip(plain[first:first + 12], lines[first:first + 12]):
            if not row.strip() or not HERMES_MENU_STYLING.search(styled):
                break
            matches.append(re.match(SLASH_NAME.pattern + r'(?=[ \t]|$)', row.strip()))
        if not lower_rule and (not matches or not matches[0]):
            return SlashMenu(False)
        # Keep the lower list distinct from the boxed picker above the input.
        # A styled continuation or overlay is not proof of a command list.
        if len(matches) > 1 and all(matches):
            return SlashMenu(True, candidates=tuple(match[0] for match in matches))
        return SlashMenu(True, matches[0][0] if len(matches) == 1 and matches[0] else None)

    def _hermes_running(self, lines, plain, start, *, steer=False):
        status_index = self._hermes_status_before_rule(plain, start)
        index = status_index if status_index is not None else start - 2
        if index < 0:
            return False
        if HERMES_STATUS.match(plain[index].strip()):
            # Hermes hides ⏱/⏲ below 76 columns, when display.status_bar.fields
            # omits prompt_elapsed, or when a right-aligned session title trims
            # the bar at 80 columns. For steer, the live ☤ prompt plus its
            # adjacent status bar (without the finished-turn ✓ marker) proves work.
            if (re.search(r'[│·] ⏱ ', plain[index])
                    or steer and status_index is not None
                    and not re.search(r'[│·] ✓ ', plain[index])):
                return True
            index -= 1
        # Hermes puts the live hint directly above its status bar and optional spacer.
        if index >= 0 and not plain[index].strip():
            index -= 1
        return (index >= 0 and '\x1b[3m' in lines[index]
                and HERMES_TOOL_PROGRESS.fullmatch(plain[index].rstrip()) is not None)

    def _hermes_scrolled_draft(self, lines, plain, cursor, column):
        # Hermes keeps eight composer rows after scrolling the prompt out. The
        # compact layout omits the lower rule, leaving the status and upper rule.
        top = cursor - HERMES_EDITOR_ROWS
        if top < 1 or (status := self._hermes_status_before_rule(plain, top+1)) is None:
            return None
        below = [row.strip() for row in plain[cursor+1:] if row.strip()]
        if (below and (len(below) != 1 or not BORDER.fullmatch(below[0]))
                or self.prompt.match(plain[top+1].rstrip())):
            return None
        if not plain[cursor].strip():
            # Prompt Toolkit can leave the caret on a new visual row when the
            # draft ends exactly at the right edge of the preceding row.
            if column or _row_width(plain[cursor-1]) != len(self.box_edge(plain[status+1])):
                return None
        draft = '\n'.join(row.strip() for row in plain[top+1:cursor+1]).strip()
        if draft:
            return draft, self._hermes_running(lines, plain, top+1)
        return None

    def parse(self, fields, lines, pane):
        Frame = self.frame_type
        if (len(fields)!=9 or fields[2]!=pane or not re.fullmatch(r'%[0-9]+',pane)
                or not all(fields[i].isdigit() for i in (1,3,4,5,6))
                or fields[7] not in ('', '0', '1')):
            return None
        path=Path(fields[0])
        if not path.is_absolute():
            return None
        server,process,cursor,mode,column=map(int,(fields[1],*fields[3:7]))
        if not server or not process:
            return None
        base=(path,server,pane,process)
        bracketed = fields[7] == '1' if fields[7] else None
        command = fields[8].rsplit('/', 1)[-1].lower().lstrip('-').removesuffix('.exe')
        unavailable = Frame(*base, None, False, bracketed=bracketed, foreground_command=command)
        if mode or cursor>=len(lines):
            return unavailable
        # tmux adds a link target to the styled capture, separate from its visible text.
        lines=[OSC8.sub('',line) for line in lines]
        plain=[SGR.sub('',line) for line in lines]
        # Codex Astra decorates the empty composer for 15 seconds. Only the
        # native dim placeholder at the initial caret proves these are stars.
        if (column == 2 and 0 < cursor < len(plain) - 1
                and CODEX_STAR_PROMPT.fullmatch(plain[cursor]) and CODEX_DIM_HINT.search(lines[cursor])
                and not plain[cursor-1].strip(CODEX_STARS) and not plain[cursor+1].strip(CODEX_STARS)
                and (status := next((row.strip() for row in plain[cursor+2:] if row.strip()), ''))
                and (CODEX_EFFORT_FOOTER.fullmatch(status) or status.startswith(('← for agents', '? for shortcuts')))):
            plain[cursor] = plain[cursor][0] + ' Ask Codex to do anything'
            plain[cursor+1] = ''
        colorless = lines == plain
        slash_view = _slash_view(plain)
        if bracketed is False:
            return replace(unavailable, slash_view=slash_view)
        if (cursor==0 and column==2 and plain[0].startswith('❯ ')
                and not any(row.strip() for row in plain[1:])
                and _hermes_compact_hint(lines[0], plain[0][2:].strip())):
            # During a Hermes resize the status and rules can disappear for a redraw.
            # Treat this as a reason to read again, without admitting input.
            return self.redrawing_frame(unavailable)
        if scrolled_hermes := self._hermes_scrolled_draft(lines, plain, cursor, column):
            draft, busy = scrolled_hermes
            return Frame(*base, draft, False, hermes=True, bracketed=bracketed,
                         foreground_command=command, scrolled=True, editor='hermes',
                         hermes_busy=busy, running=busy,
                         draft_continues=column < _row_width(plain[cursor]),
                         slash_view=slash_view)
        clipped = self.clipped_frame(unavailable, lines, plain, cursor, slash_view)
        if clipped is not None:
            return clipped
        for start in range(cursor,-1,-1):
            line=plain[start].rstrip()
            if BORDER.fullmatch(line.strip()):
                break
            if CLAUDE_SCROLLED_BORDER.fullmatch(line.strip()):
                # A tall Claude draft scrolls inside its frame: the prompt glyph
                # and the first rows are hidden above this marker.
                tail=[row.strip() for row in plain[cursor+1:] if row.strip()]
                if start==cursor or '↑' not in line or not tail or not (
                        BORDER.fullmatch(tail[0]) or CLAUDE_SCROLLED_BORDER.fullmatch(tail[0])):
                    break
                draft='\n'.join(row.strip() for row in plain[start+1:cursor+1]).strip()
                return Frame(*base, draft, False, bracketed=bracketed,
                             foreground_command=command, editor='claude', scrolled=True, slash_view=slash_view,
                             **self.scrolled_claude_fields(plain, start, tail, cursor, column))
            match=self.prompt.match(line)
            if not match and '\x1b[38;5;145m' in lines[start].partition('❯')[2]:
                # The narrow dsh welcome screen can draw its hint flush against the glyph.
                match=DSH_COMPACT_WELCOME_PROMPT.match(line)
            if not match:
                continue
            prefix,glyph,first=match.groups()
            left=prefix.strip()
            dsh_prompt = glyph in ('❯', '⌘') and left in ('⌸', '│')
            top=plain[start-1].strip() if start>0 else ''
            hermes_menu = (_hermes_top_menu(lines, plain, start, match.start(3))
                           if glyph == '❯' and prefix == ' ' and cursor == start else SlashMenu(False))
            flat_status = HERMES_FLAT_STATUS.match(top) if glyph == '❯' and prefix == ' ' else None
            flat_hermes = hermes_menu.present or flat_status is not None
            flat_busy = flat_status is not None and flat_status[1] != 'ready'
            tail=[row.strip() for row in plain[cursor+1:] if row.strip()]
            bottom = tail[0] if tail else ''
            if dsh_prompt:
                top = self.box_edge(top)
                bottom = self.box_edge(bottom)
            hermes_top = ((glyph == '❯' and left not in ('⌸', '│') or glyph == '☤' and not left)
                          and self._hermes_status_before_rule(plain, start) is not None)
            upper=bool(hermes_top or BORDER.fullmatch(top) or
                       (glyph in ('❯', '!') and not left and CLAUDE_NAMED_BORDER.fullmatch(top)))
            lower=bool(BORDER.fullmatch(bottom))
            framed=upper and lower
            # Claude Code draws shell mode as a colored "!" prompt glyph and
            # stores only the command after it, so the draft lacks the marker.
            # The launcher is either "claude", its version-named binary, or a
            # shell when the launcher wraps it. Other harnesses can draw a similar
            # line, so do not infer shell mode there; a shell-wrapped frame is
            # confirmed against its foreground process before Enter.
            bash_mode = glyph == '!' and (
                command == 'claude' or command in SHELLS
                or re.fullmatch(r'\d+\.\d+\.\d+', command) is not None)
            if glyph == '!' and not bash_mode:
                continue
            if bash_mode and not (framed and not left and not prefix):
                continue
            # Narrow Hermes hides the lower rule. Its status bar still sits
            # directly above the top rule, and its busy glyph stands alone.
            compact_hermes = (not lower and hermes_top
                              and (not tail or self._hermes_slash_menu(lines, plain, start, cursor).present))
            if glyph == '☤' and not compact_hermes:
                continue
            # The picker can be between the border and the status line. Offline
            # Antigravity can show the mode alone before it has loaded its model.
            agy = glyph == '>' and framed and any(
                AGY_MODE.match(row) or AGY_MODEL_FOOTER.fullmatch(row) or AGY_MODE_ONLY.fullmatch(row)
                for row in tail[1:20])
            boxed=dsh_prompt and upper and (glyph!='⌘' or framed)
            if glyph=='⌘' and not boxed:
                continue
            if (glyph=='>' and not agy) or (left and not boxed and not compact_hermes and (glyph!='❯' or not framed)):
                continue
            if prefix and not left and glyph=='❯' and not flat_hermes:
                # Claude indents its selected completion row above the editor.
                continue
            body=[first,*plain[start+1:cursor+1]]
            scrolled = False
            more_below = False
            scroll_marker = None
            if agy and not left and start < cursor:
                scroll_marker = self.agy_scroll_marker.fullmatch(lines[start].partition('>')[2])
                if scroll_marker or (self.colorless_scroll and colorless and re.fullmatch(AGY_SCROLL_TEXT, first)):
                    # Antigravity replaces the first row with a scroll indicator.
                    body.pop(0)
                    scrolled = True
                    more_below = column < _row_width(plain[cursor])
            if glyph in ('›', '»'):
                top_arrow = CODEX_SCROLL_ARROW.search(lines[start])
                last_arrow = CODEX_SCROLL_ARROW.search(lines[cursor])
                if top_arrow:
                    body[0] = body[0].removesuffix(top_arrow[1]).rstrip()
                    scrolled = top_arrow[1] == '↑'
                    more_below = top_arrow[1] == '↓'
                if last_arrow and last_arrow[1] == '↓':
                    body[-1] = body[-1].rstrip().removesuffix('↓').rstrip()
                    more_below = True
            if boxed:
                body=[part.rstrip().removesuffix('⛶').removesuffix('│').rstrip() for part in body]
            draft='\n'.join(body).strip()
            if agy and scrolled and not draft:
                return replace(unavailable, slash_view=slash_view)
            if boxed and start==cursor and column<=len(prefix)+2:
                placeholder=draft.removesuffix('…')
                if (placeholder and DSH_PLACEHOLDER.startswith(placeholder)
                        and '\x1b[38;5;145m' in lines[start].partition('❯')[2]):
                    draft=''
            above=plain[max(0,start-7):start]
            around=[*above,*plain[cursor+1:cursor+9]]
            hermes = flat_hermes or compact_hermes or (glyph=='❯' and framed and not boxed and (
                hermes_top or bool(left) or any('☤' in row for row in around)))
            hermes_busy = flat_busy or hermes and (left=='☤' or glyph=='☤')
            if self.steer and hermes and start < cursor and draft.startswith('/steer '):
                if suggestion := self.hermes_ghost.search(lines[cursor]):
                    typed = SGR.sub('', lines[cursor][:suggestion.start()])
                    if _row_width(typed) == column:
                        body[-1] = typed
                        draft = '\n'.join(body).strip()
            waiting=any(PASTING.match(row) for row in around)
            if glyph=='❯' and framed and not boxed and not hermes and cursor==start and draft.startswith('/'):
                # Claude renders an argument hint one cell after the caret when
                # a space follows the command. Only strip that styled suffix.
                if hint := CLAUDE_ARGUMENT_HINT.search(lines[start]):
                    visible = SGR.sub('', lines[start][:hint.start()])
                    if len(visible) == column + 1 and visible.endswith('  '):
                        typed = self.prompt.fullmatch(visible.rstrip())
                        if typed and SLASH_NAME.fullmatch(typed[3]):
                            draft = typed[3]
            if self.agy_completion and agy and cursor == start and draft.startswith('/'):
                # Tab can leave a gray argument hint immediately after the caret.
                # Keep literal arguments and hints that overlap the typed text.
                if hint := AGY_ARGUMENT_HINT.search(lines[start]):
                    typed = SGR.sub('', lines[start][:hint.start()])
                    if typed.endswith(' ') and _row_width(typed) + 1 == column:
                        prompt = self.prompt.fullmatch(typed[:-1])
                        if prompt and SLASH_NAME.fullmatch(prompt[3]):
                            draft = prompt[3]
            # Recognize native hints only at the starting caret. Style matters for
            # rotating Hermes suggestions and distinguishes Codex hints from drafts.
            claude_colorless_queue_hint = False
            if cursor==start and column<=len(prefix)+2:
                styled=lines[start]
                # A queued turn leaves an empty Claude editor that draws this
                # dim hint, with the caret possibly styling its first letter.
                # After a turn Claude can also suggest a next prompt, drawn
                # entirely dim or in the light theme's muted foreground.
                claude_editor = glyph == '❯' and framed and not boxed and not hermes
                at_prompt = column == len(prefix) + 2
                claude_hint = claude_editor and (
                    self.claude_hint(styled, draft, at_prompt)
                    or (at_prompt and CLAUDE_LIGHT_SUGGESTION.fullmatch(styled.partition('❯')[2])))
                claude_colorless_queue_hint = (claude_editor and colorless and draft == CLAUDE_QUEUE_HINT
                                               and column == match.start(3))
                hermes_hint = hermes and (not hermes_busy or HERMES_HINT.fullmatch(draft)) and (
                    _hermes_compact_hint(styled, draft) if compact_hermes else '\x1b[3m' in styled)
                flat_hermes_hint = (flat_hermes and column == 0 and re.fullmatch(r'Try "[^\n]*"', draft)
                                    and HERMES_MENU_STYLING.search(styled.partition('❯')[2]))
                if (glyph in ('›', '»') and draft=='Ask Codex to do anything' and '\x1b[2m' in styled
                        or claude_hint or hermes_hint or flat_hermes_hint
                        or agy and draft in AGY_PLACEHOLDER):
                    draft=''
            # A caret at the beginning of a multiline draft isn't an empty editor.
            # Check the lower edge or a recognized footer before accepting it.
            queue_footer = tail[:2] if self.steer else tail[:1]
            codex_queue_hint = glyph in ('›', '»') and any(row.startswith(CODEX_QUEUE_HINT) for row in queue_footer)
            footer=tail and (codex_queue_hint or tail[0].startswith(('? for shortcuts','← for agents','⏵','⏸')))
            if glyph in ('›', '»') and tail and not footer:
                footer = (any(CODEX_CONTEXT_FOOTER.fullmatch(part.strip()) for part in tail[0].split('·'))
                          or tail[0].startswith('% context left')
                          or (len(tail) > 1 and tail[1].startswith(('← for agents', '? for shortcuts'))))
                if not footer and CODEX_EFFORT_FOOTER.fullmatch(tail[0]):
                    # With Context hidden the native status row is indented and
                    # separated from the composer by an empty row.
                    status = next(row for row in plain[cursor+1:] if row.strip())
                    footer = command == 'codex' or (not plain[cursor+1].strip() and status.startswith('  '))
            if not draft and tail and not (lower or footer or waiting):
                return replace(unavailable, slash_view=slash_view)
            menu=(start>=2 and upper and bool(re.match(r'^[ \t]+❯[ \t]+\S',plain[start-2])))
            if glyph in ('›', '»'):
                previous_row=next((row.strip().lower() for row in reversed(above) if row.strip()), '')
                menu=previous_row.startswith(CODEX_INSERT_HINTS)
            editor = ('dsh' if boxed else 'hermes' if hermes else 'agy' if agy else
                      'codex' if glyph in ('›', '»') else 'claude' if upper or command=='claude' else None)
            sized_paste = None
            dsh_paste = None
            if editor == 'codex' and CODEX_PASTE_STYLE.search(lines[start]):
                sized_paste = CODEX_PASTE.fullmatch(''.join(draft.split()))
            elif editor == 'agy':
                sized_paste = AGY_PASTE.fullmatch(draft)
            elif editor == 'dsh' and framed and left == '⌸' and glyph == '❯' and first.strip() in ('', '⛶'):
                dsh_paste = self.dsh_paste_card(lines, plain, start, cursor, column, prefix, draft)
            paste_chars = int(sized_paste[1]) if sized_paste else None
            paste_lines = None
            if dsh_paste:
                paste_lines, paste_chars = map(int, dsh_paste.group(1, 2))
            command_menu = None
            if editor == 'codex' and draft.startswith('$'):
                command_menu = _codex_skill_menu(lines, plain, start)
            elif hermes_menu.present:
                command_menu = hermes_menu
            elif editor is not None and not bash_mode and (draft.startswith('/') or hermes):
                command_menu = self.slash_pickers[editor](lines, plain, start, cursor)
            selected_command = command_menu.selected_command if command_menu else None
            if command_menu and command_menu.present:
                menu = True
                footer = footer or compact_hermes
            if hermes and draft.startswith('/') and start == cursor:
                clean = SGR.sub('', self.hermes_ghost.sub('', lines[start]))
                if len(clean) == column and (typed := self.prompt.match(clean)):
                    draft = typed[3].strip()
            # The welcome editor shows a single horizontal slice, and the main
            # editor shows at most five rows. Both can hide the start of a paste.
            dsh_clipped = boxed and framed and glyph=='❯' and (
                (left=='│' and start==cursor and line.endswith('  │')) or
                (left=='⌸' and cursor-start==4))
            command_end = None
            if (not bash_mode and cursor == start
                    and (SLASH_NAME.fullmatch(draft) or editor == 'codex' and CODEX_SKILL_TOKEN.fullmatch(draft))):
                command_end = _row_width(line[:match.start(3)] + draft)
            composer = Composer(
                lines=lines, plain=plain, start=start, cursor=cursor, column=column, prompt=match,
                body=body, draft=draft, editor=editor, above=above, tail=tail, framed=framed,
                footer=bool(footer), menu=menu, flat_busy=flat_busy, hermes_busy=hermes_busy,
                compact_hermes=compact_hermes, scrolled=scrolled, more_below=more_below,
                dsh_clipped=dsh_clipped, dsh_paste=dsh_paste, scroll_marker=scroll_marker,
                colorless_queue_hint=claude_colorless_queue_hint)
            return Frame(*base, draft, waiting, menu or selected_command is not None,
                         bool(hermes), boxed, bracketed, command,
                         slash_picker=editor is not None, selected_command=selected_command,
                         dsh_clipped=dsh_clipped, hermes_busy=hermes_busy, editor=editor,
                         slash_view=slash_view, scrolled=scrolled,
                         draft_continues=more_below or bool(tail and not (lower or footer)),
                         paste_chars=paste_chars, codex_queue_hint=codex_queue_hint, paste_lines=paste_lines,
                         command_menu=command_menu,
                         command_ends_at_cursor=column == command_end,
                         command_after_separator=command_end is not None and column == command_end + 1,
                         **self.frame_fields(composer))
        return replace(unavailable, slash_view=slash_view)


def bare_slash(text):
    value = text.strip()
    return value if value == '/' or SLASH_NAME.fullmatch(value) else None


def _bare_codex_skill(text):
    value = text.strip(' \t')
    return value if CODEX_SKILL_TOKEN.fullmatch(value) else None


def _sensitive_slash_prefix(command):
    return command is not None and any(value.startswith(command.casefold()) for value in SENSITIVE_SLASH_COMMANDS)


def accepted_after_enter(before, after, text):
    if after.identity != before.identity:
        return False
    if after.slash_view is None or after.slash_view == before.slash_view:
        return (after.empty and after.editor == before.editor
                and not (after.redrawing or after.scrolled or after.draft_continues))
    # Arguments can open the same picker. Never infer a command from a multiline paste.
    command = text.split(maxsplit=1)[0] if text.strip() and len(text.splitlines()) == 1 else ""
    return after.slash_view == (before.editor, bare_slash(command))


class SubmissionConfirmation:
    """Wait for the same editor to stay empty after Enter or Tab."""

    def __init__(self, before, text, *, clock=None):
        self.clock = clock or time.monotonic
        self.before = before
        self.text = text
        self.clear_since = None

    def accepted(self, after):
        if not accepted_after_enter(self.before, after, self.text):
            self.clear_since = None
            return False
        if after.slash_view is not None and after.slash_view != self.before.slash_view:
            return True
        now = self.clock()
        if self.clear_since is None:
            self.clear_since = now
        # Some TUIs briefly clear the composer during a redraw and then
        # repaint the same unsent draft.
        return now - self.clear_since >= SUBMISSION_CLEAR_GRACE


def completion_problem(observed, text, *, operator=False):
    command = bare_slash(text)
    menu = observed.command_menu if observed is not None else None
    if menu and menu.inserts_skill:
        command = _bare_codex_skill(text)
    if (command is None or observed is None or observed.waiting
            or not observed.allows_paste(text, operator=operator) or observed.draft != command):
        return None
    if menu and menu.candidates and menu.candidates.count(command) != 1:
        return 'completion-mismatch'
    if observed.selected_command is None:
        # Hermes Enter submits the current buffer. Tab applies the highlight.
        # Require a known, unambiguous command, never infer a longer completion.
        if (observed.editor == 'hermes' and menu and menu.candidates and not menu.screen
                and command == text and command.casefold() not in SENSITIVE_SLASH_COMMANDS
                and observed.command_ends_at_cursor and not (observed.scrolled or observed.draft_continues)):
            return None
        return 'completion-unverified'
    if command != observed.selected_command:
        return 'completion-mismatch'
    return None


def mismatched_command(observed, text, *, operator=False):
    return completion_problem(observed, text, operator=operator) == 'completion-mismatch'


def _navigation_menu(view, *, allow_running_agy_nav):
    if (view is not None and (view.command_ends_at_cursor or view.editor == 'hermes' and view.command_after_separator)
            and not (view.waiting or view.scrolled or view.draft_continues or view.mcp_preparing)
            and (not view.running or allow_running_agy_nav and view.editor == 'agy' and view.has_output_generation)
            and view.command_menu and view.command_menu.screen and view.command_menu.selected_index is not None):
        return view.command_menu
    return None


def slash_navigation_key(view, text, *, allow_running_agy_nav, operator=False, navigating=False):
    """Return one arrow toward a unique visible candidate in a verified menu."""
    menu = _navigation_menu(view, allow_running_agy_nav=allow_running_agy_nav)
    command = bare_slash(text)
    if (command is None or menu is None or not view.allows_paste(text, operator=operator)
            or menu.candidates.count(command) != 1):
        return None
    if command != view.draft and not (navigating and view.editor == 'hermes' and view.draft == view.selected_command):
        return None
    distance = menu.candidates.index(command) - menu.selected_index
    # Every verified move crosses one row toward the same target in the same
    # ordered list. The starting distance caps the total number of arrows.
    if 0 < abs(distance) <= SLASH_MAX_STEPS:
        return 'Down' if distance > 0 else 'Up'
    return None


def slash_navigation_matches(before, after, key=None, *, allow_running_agy_nav):
    """Check the same screen and the exact selection change an arrow should make."""
    previous = _navigation_menu(before, allow_running_agy_nav=allow_running_agy_nav)
    current = _navigation_menu(after, allow_running_agy_nav=allow_running_agy_nav)
    return (previous is not None and current is not None
            and before.identity == after.identity and before.editor == after.editor
            and (before.draft == after.draft
                 or key is not None and after.editor == 'hermes' and after.draft == after.selected_command)
            and before.foreground_command == after.foreground_command
            and before.bracketed == after.bracketed
            and previous.screen == current.screen and previous.candidates == current.candidates
            and current.selected_index == previous.selected_index + {None: 0, 'Up': -1, 'Down': 1}[key])


def picker_key(view, text, *, legacy_picker_key, allow_running_agy_nav, operator=False, navigating=False):
    """Select or move within a picker. The submit key is decided separately."""
    if view is not None and view.command_menu and view.command_menu.inserts_skill:
        command = _bare_codex_skill(text)
        if (command is not None and command == view.draft == view.selected_command
                and (view.command_ends_at_cursor or view.command_after_separator)
                and completion_problem(view, text, operator=operator) is None
                and not (view.waiting or view.scrolled or view.draft_continues)
                and view.allows_paste(text, operator=operator)):
            return 'C-m'
        return None
    return (legacy_picker_key(view, text, operator=operator)
            or slash_navigation_key(view, text, operator=operator, navigating=navigating,
                                    allow_running_agy_nav=allow_running_agy_nav))


def picker_effect_matches(before, after, key=None, *, agy_guarded, agy_completed, allow_running_agy_nav):
    if agy_guarded(before) and (key == 'Tab' or key is None and agy_completed(before)):
        return (after is not None and agy_completed(after)
                and before.identity == after.identity and before.draft == after.draft
                and before.foreground_command == after.foreground_command and before.bracketed == after.bracketed)
    if before.editor == 'codex':
        return (after is not None and before.identity == after.identity and after.editor == 'codex'
                and before.foreground_command == after.foreground_command and before.bracketed == after.bracketed
                and before.draft == after.draft and after.command_after_separator
                and not (after.selected or after.waiting or after.scrolled or after.draft_continues))
    return slash_navigation_matches(before, after, key, allow_running_agy_nav=allow_running_agy_nav)


def _picker_free_draft(observed, text, *, operator, require_mcp_picker=True):
    return (observed is not None and observed.slash_picker and not observed.selected
            and not observed.waiting and not observed.scrolled and not observed.dsh_clipped
            and observed.allows_paste(text, operator=operator) and observed.draft == text
            and (SLASH_NAME.fullmatch(text) is not None or
                 observed.editor == 'codex' and CODEX_SKILL_TOKEN.fullmatch(text) is not None)
            and (observed.has_output_generation
                 or ((not require_mcp_picker or text != '/mcp') and not _sensitive_slash_prefix(bare_slash(text)))))


class SlashMenuWait:
    """Give the picker time to appear after the editor echoes a slash command."""

    def __init__(self, text, *, operator=False, clock=None):
        self.clock = clock or time.monotonic
        self.text = text
        self.operator = operator
        self.missing_since = None
        self.seen_picker = False

    def ready(self, observed, *, check_ready, unverified=False, require_mcp_picker=True):
        if observed is not None and observed.selected and (
                bare_slash(self.text) is not None or observed.editor == 'codex' and _bare_codex_skill(self.text)):
            self.seen_picker = True
        if unverified:
            self.missing_since = None
            return False
        if self.seen_picker or not _picker_free_draft(
                observed, self.text, operator=self.operator, require_mcp_picker=require_mcp_picker):
            self.missing_since = None
        else:
            now = self.clock()
            if self.missing_since is None:
                self.missing_since = now
            if now - self.missing_since >= SLASH_MENU_WAIT:
                return True
        return check_ready(observed, self.text, operator=self.operator)


def visible_cells(text):
    return sum(2 if east_asian_width(char) in ('F', 'W') else 1 for char in text if not char.isspace())


def _dsh_preview_matches(preview, text):
    preview = ' '.join(preview.split()).removesuffix('…').removesuffix('...').rstrip()
    return bool(preview) and ' '.join(text.split()).startswith(preview)


def _matches_paste_summary(view, text, *, dsh_preview_check):
    if view.draft_continues:
        return False
    if view.paste_chars is not None:
        if view.editor == 'dsh':
            return (view.paste_lines == text.count('\n') + 1
                    and view.paste_chars == len(text.encode('utf-16-le')) // 2
                    and (not dsh_preview_check or view.dsh_paste_preview is None
                         or _dsh_preview_matches(view.dsh_paste_preview, text)))
        return view.paste_chars == len(text)
    if view.editor == 'agy' and view.draft:
        # Antigravity reports lines for a paste containing newlines and
        # Unicode code points for a long single-line paste.
        marker = COLLAPSED.fullmatch(' '.join(view.draft.split()))
        lines = text.count('\n') + (not text.endswith('\n'))
        return bool(marker and marker[1] and int(marker[1]) == lines)
    return False


def ready(observed, text, *, legacy_ready, clipped_matches, dsh_preview_check,
          operator=False, dsh_paste=DSH_PASTE, wrapped_capsule=False):
    """Match input to the visible draft. legacy_ready returns None for ordinary input."""
    if (observed is None or observed.draft is None or observed.waiting
            or not observed.allows_paste(text, operator=operator)):
        return False
    command = bare_slash(text)
    legacy = legacy_ready(observed, text, command, operator=operator)
    if legacy is not None:
        return legacy
    if observed.editor == 'codex' and (skill := _bare_codex_skill(text)):
        return (not observed.selected and observed.draft == skill and observed.command_after_separator
                and not (observed.scrolled or observed.draft_continues))
    if command is not None or observed.selected:
        return (command is not None and command != '/' and command == observed.draft
                and completion_problem(observed, text, operator=operator) is None)
    if getattr(observed, 'bash_mode', False):
        # The shell-mode marker is not part of Claude's editor draft.
        if not text.startswith('!') or not text[1:].strip():
            return False
        if observed.foreground_command in SHELLS and not observed.wrapped_editor:
            # A shell can show a framed "!" line without Claude in front.
            return False
        text = text[1:]
    shown = ''.join(observed.draft.split())
    expected = ''.join(text.split())
    bottom_clipped = getattr(observed, 'bottom_clipped', False)
    if observed.scrolled or bottom_clipped:
        if observed.hermes or observed.editor == 'agy' or bottom_clipped:
            return clipped_matches(observed, text, shown, expected, operator=operator)
        # Only the end of a tall draft is visible, so it must end the text.
        return not observed.draft_continues and len(shown)>=16 and expected.endswith(shown)
    if shown == expected:
        return True
    if _matches_paste_summary(observed, text, dsh_preview_check=dsh_preview_check):
        return True
    if observed.dsh_clipped and (operator or text.startswith('ORRERY Mail notification: ')):
        # Fullwidth and wide characters occupy two cells of the visible suffix.
        return visible_cells(shown) >= 24 and expected.endswith(shown)
    # Claude represents a pasted multiline or long prompt as this native
    # capsule. The caller required an empty editor before sending the paste.
    capsule = observed.draft
    if wrapped_capsule and observed.editor == 'claude' and '\n' in capsule:
        capsule = ' '.join(line.strip() for line in capsule.splitlines())
    if observed.editor != 'agy' and COLLAPSED.fullmatch(capsule):
        return True
    if observed.hermes:
        # A narrow pane can wrap anywhere in the native paste card's path.
        marker=HERMES_PASTE.fullmatch(shown)
        return bool(marker and int(marker[2])==text.count('\n')+1)
    if observed.dsh:
        marker = dsh_paste.fullmatch(' '.join(observed.draft.split()))
        if marker and marker[3] is not None:
            return (_dsh_preview_matches(marker[3], text)
                    and int(marker[1])==text.count('\n')+1
                    and int(marker[2])==len(text.encode('utf-16-le'))//2)
    return False


def try_lock(observed):
    import fcntl
    path=observed.socket.resolve(strict=True)
    socket=path.lstat()
    directory=path.parent.lstat()
    if (not stat.S_ISSOCK(socket.st_mode) or socket.st_uid!=os.getuid()
            or not stat.S_ISDIR(directory.st_mode) or directory.st_uid!=os.getuid()
            or directory.st_mode&0o077):
        raise OSError('unsafe tmux input lock location')
    key=hashlib.sha256(f'{socket.st_dev}:{socket.st_ino}:{observed.server}:{observed.pane}'.encode()).hexdigest()
    lock=path.parent/('.orrery-input-'+key)
    fd=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or
                info.st_nlink!=1 or info.st_mode&0o077):
            raise OSError('unsafe tmux input lock')
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return None
        return fd
    except BaseException:
        os.close(fd)
        raise


def metadata_command(pane, fields):
    return ['display-message', '-p', '-t', pane, fields]


def screen_command(pane):
    return ['capture-pane', '-e', '-p', '-t', pane]


def observed_key_command(pane, view, key, *, key_state, legacy_allowed, repeat=1, repeat_flag=False):
    """Ask the client for its legacy proof before constructing a guarded key."""
    if not view.has_output_generation and not legacy_allowed(view, key):
        return None
    if repeat_flag:
        args = ['send-keys', '-t', pane, *(['-N', str(repeat)] if repeat is not None else []), key]
    else:
        args = ['send-keys', '-t', pane, *([key] * repeat)]
    if view.key_state is None:
        return args
    # Format-mode if-shell checks the captured state inside the tmux server.
    # Literal input can still check the other fields on older tmux versions.
    return ['if-shell', '-F', '-t', pane, f'#{{==:{key_state},{view.key_state}}}',
            ' '.join(args), f'display-message -p {KEY_REFUSED}']


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _complete(view):
    return (view and view.draft and not (view.waiting or view.scrolled or view.draft_continues
            or view.dsh_clipped or view.redrawing or view.mcp_preparing
            or getattr(view, 'bottom_clipped', False) or getattr(view, 'compacting', False)
            or getattr(view, 'bash_mode', False) or getattr(view, 'recovery_shell', False)))


def _surface(view):
    # Wrap indentation and line boundaries change when the terminal resizes.
    return _digest(''.join(view.draft.split()))


class DraftReceipt:
    """One private, atomic receipt per pane. All writers hold try_lock."""
    def __init__(self, path, data):
        self.path, self.data = path, data

    @classmethod
    def start(cls, view, target, text, *, registration=None, notice=None):
        if not target or not view.editor or not text:
            return None
        try:
            root = Path(os.environ.get('AGENTSTACK_RUNTIME_DIR') or Path.home()/'.agentstack/runtime')
            directory = root/'draft-recovery-v1'
            directory.mkdir(mode=0o700, exist_ok=True)
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                return None
            path = directory/(_digest(f'{view.server}:{view.pane}')+'.json')
            receipt = cls(path, dict(target=target, editor=view.editor, registration=registration,
                          command=view.foreground_command, notice=notice, since=time.time(), tries=1))
            receipt.save()
            return receipt
        except (OSError, RuntimeError, ValueError):
            return None  # Optional on older installations without a runtime.

    def save(self):
        import tempfile
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False, mode='w') as f:
            json.dump(self.data, f)
        try:
            os.replace(f.name, self.path)
        finally:
            Path(f.name).unlink(missing_ok=True)

    def discard(self, expected):
        if self.path.read_bytes() == expected:
            self.path.unlink()

    def observe(self, view, text):
        # A matching last read matters after an unconfirmed Enter. An empty
        # editor followed by history recall isn't evidence of a failed key.
        self.last = view
        if ('shown' in self.data or not _complete(view) or text.lstrip().startswith(('/', '!', '$'))
                or view.editor != self.data['editor'] or view.foreground_command != self.data['command']):
            return
        if ready(view, text, operator=not self.data['notice'], legacy_ready=lambda *a, **k: None,
                 clipped_matches=lambda *a, **k: False, dsh_preview_check=True, wrapped_capsule=True):
            self.data.update(shown=_digest(view.draft), surface=_surface(view))

    def finish(self, attempted, accepted=False):
        try:
            if accepted:
                self.path.unlink(missing_ok=True)
            else:
                last = getattr(self, 'last', None)
                if attempted and not (_complete(last) and _surface(last) == self.data.get('surface')):
                    self.data.pop('shown', None)
                self.data.update(tries=int(attempted), due=time.time()+10)
                self.save()
        except OSError:
            pass

    def matches(self, view):
        d = self.data
        return bool(_complete(view) and view.has_output_generation and view.editor == d['editor']
                    and view.foreground_command == d['command'] and isinstance(d.get('shown'), str)
                    and re.fullmatch('[0-9a-f]{64}', d['shown'])
                    and _surface(view) == d.get('surface') and not view.selected
                    and not (view.command_menu and view.command_menu.present)
                    and not view.draft.lstrip().startswith(('/', '!', '$'))
                    and not (d['notice'] and view.codex_queue_hint)
                    and view.allows_paste(view.draft, operator=not d['notice']))


def codex_status(pattern, row, line):
    """Codex draws the elapsed time dim. An answer that quotes such a row does not."""
    match = pattern.fullmatch(row)
    return match if match and (CODEX_DIM_CLOCK.search(line)
                               or '\x1b' not in line and match['label'] in ('Working', 'Compacting context')) else None


def codex_status_running(rows, lines):
    return any(codex_status(CODEX_STATUS_ROW, row.rstrip(), line) for row, line in zip(rows, lines))


def process_columns(*args):
    import subprocess

    try:
        result = subprocess.run(['ps', *args], capture_output=True, text=True, errors='replace',
                                timeout=.5, check=True)
    except (OSError, subprocess.SubprocessError):
        return ''
    return result.stdout


def process_argv(pid):
    import shlex

    try:
        if sys.platform == 'linux':
            with open(f'/proc/{pid}/cmdline', 'rb') as source:
                data = source.read(16384)
            return [os.fsdecode(part) for part in data[:-1].split(b'\0')] if data.endswith(b'\0') else []
        lexer = shlex.shlex(process_columns('-ww', '-p', str(pid), '-o', 'args='), posix=True)
    except OSError:
        return []
    lexer.whitespace_split = True
    lexer.commenters = ''
    # Only the launcher and its entry point identify the pane editor. ps
    # does not quote arbitrary prompt text at the end of the original argv.
    prefix = []
    try:
        for _ in range(3):
            value = next(lexer, None)
            if value is None:
                break
            prefix.append(value)
    except ValueError:
        pass
    return prefix


def image_for_match(pid, path):
    # Linux appends this marker to /proc/PID/exe. Don't trust a literal
    # filename ending in it, or change the raw path used for revalidation.
    if sys.platform == 'linux' and path.endswith(' (deleted)'):
        try:
            if os.stat(f'/proc/{pid}/exe').st_nlink == 0:
                return path.removesuffix(' (deleted)')
        except OSError:
            pass
    return path


def editor_process(editor, pid, executable, *, claude_version_match):
    if executable in EDITOR_EXECUTABLES[editor]:
        return True
    if editor == 'codex' and re.fullmatch(r'codex-(?:aarch64|x86_64)-[\w-]+', executable):
        return True
    if editor == 'agy' and sys.platform == 'linux':
        try:
            if image_for_match(pid, os.readlink(f'/proc/{pid}/exe')).endswith('/agy'):
                return True
        except OSError:
            pass
    node = executable in {'node', 'nodejs', 'mainthread', 'node-mainthread'}
    python = re.fullmatch(r'python(?:\d+(?:\.\d+)*)?', executable)
    claude_version = editor == 'claude' and re.fullmatch(r'\d+\.\d+\.\d+', executable)
    if not (node or claude_version or editor == 'agy' or editor == 'hermes' and python):
        return False
    if claude_version:
        return bool(claude_version_match(pid, executable))
    argv = process_argv(pid)
    if editor == 'agy':
        if argv and argv[0].endswith('/agy'):
            return True
        if not node:
            return False
    if len(argv) < 2:
        return False
    script = argv[1]
    if python:
        return (argv[1:3] == ['-m', 'hermes_cli.main']
                or script.endswith(('/bin/hermes', '/hermes_cli/main.py')))
    return script.endswith({
        'agy': ('/node_modules/@google/gemini-cli/dist/index.js', '/bin/gemini'),
        'claude': ('/node_modules/@anthropic-ai/claude-code/cli.js', '/bin/claude'),
        'codex': ('/node_modules/@openai/codex/bin/codex.js', '/bin/codex'),
        'dsh': ('/node_modules/@deepseek-ai/dsh/lib/bin.js', '/bin/dsh'),
        'hermes': (),
    }[editor])


def editor_has_terminal_input(pid, terminal):
    if sys.platform != 'linux':
        return True
    # A background child of a noninteractive shell can share its group, but
    # Bash normally redirects that child's stdin away from the pane.
    try:
        stdin = os.stat(f'/proc/{pid}/fd/0')
        tty = os.stat('/dev/' + terminal)
    except OSError:
        return False
    return stat.S_ISCHR(stdin.st_mode) and stdin.st_rdev == tty.st_rdev


def foreground_group_candidates(pane_pid, *, terminal=None):
    # WSL can report the shell as the foreground group leader even while its
    # agent is reading. Require that editor in this pane's live foreground group.
    processes = {}
    children = {}
    for line in process_columns('-axo', 'pid=,ppid=,pgid=,tpgid=,tty=,stat=,comm=').splitlines():
        parts = line.split(None, 6)
        if len(parts) != 7:
            continue
        try:
            pid, parent, group, foreground = map(int, parts[:4])
        except ValueError:
            continue
        tty, state, command = parts[4:]
        processes[pid] = (group, foreground, tty, state, Path(command).name.lower())
        children.setdefault(parent, []).append(pid)
    if pane_pid not in processes:
        return
    _, foreground, tty, _, _ = processes[pane_pid]
    if foreground <= 0 or tty == '?' or (terminal is not None and tty != terminal):
        return
    pending = children.get(pane_pid, [])[:]
    seen = {pane_pid}
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        pending.extend(children.get(pid, ()))
        group, active, child_tty, state, executable = processes[pid]
        if group != foreground or active != foreground or child_tty != tty or state[0] in 'TtXZ':
            continue
        yield pid, tty, executable
