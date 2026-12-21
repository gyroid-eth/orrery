"""Pane input protocol shared with ORRERY Telemetry's pane_submission.py.

Use the live tmux socket's inode and pane ID, independently of the client,
working directory, or provider. The lock can retain a digest of our pending
notice when the editor shows only its length, without storing its text.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, replace
from unicodedata import category, east_asian_width


MCP_PREPARING = '@orrery-agy-mcp-preparing'
AGY_STEER_STATE = '@orrery-agy-steer-state'
MCP_PREPARATION_WAIT = 24.0
KEY_STATE = ('#{pane_output_generation}:#{pid}:#{pane_id}:#{session_id}:#{window_id}:#{pane_pid}:#{cursor_y}:#{cursor_x}'
             ':#{pane_width}:#{pane_height}:#{pane_in_mode}:#{pane_dead}:#{alternate_on}')
KEY_STATE_VALUE = re.compile(r'[0-9]*:[0-9]+:%[0-9]+:\$[0-9]+:@[0-9]+(?::[0-9]+){6}:[01]:[01]')
KEY_REFUSED = 'orrery-pane-key-state-changed'
METADATA = ('#{socket_path}\t#{pid}\t#{pane_id}\t#{pane_pid}\t#{cursor_y}\t#{pane_in_mode}'
            '\t#{cursor_x}\t#{bracket_paste_flag}\t#{pane_current_command}'
            '\t#{' + MCP_PREPARING + '}\t' + KEY_STATE)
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
PROMPT = re.compile(r'^(\s*(?:(?:[⌸│☤]|[\w.-]+)\s+)?)([❯›»>⌘☤!])(?:[ \u00a0]+|$)(.*)')
BORDER = re.compile(r'^[╭╰]?[─━]{8,}[╮╯]?$')
CLAUDE_NAMED_BORDER = re.compile(r'^[─━]{8,}[ \t]+\S(?:.*\S)?[ \t]+[─━]+$')
CLAUDE_SCROLLED_BORDER = re.compile(
    r'^[─━]{2,}[ \t]+[↑↓][ \t]+\d+[ \t]+more(?:[ \t]+[─━]+(?:[ \t]+\S(?:.*\S)?[ \t]+[─━]+)?)?$')
SGR = re.compile(r'\x1b\[[0-9;:]*m')
OSC8 = re.compile(r'\x1b\]8;[^;\x1b\x07]*;[^\x1b\x07]*(?:\x1b\\|\x07)')
DIM = re.compile(r'\x1b\[(?:[0-9]+;)*2(?:;[0-9]+)*m')
CLAUDE_QUEUE_HINT = 'Press up to edit queued messages'
CLAUDE_INTERRUPT_HINT = ' · esc to interrupt'
CLAUDE_ACTIVE_SPINNER = re.compile(r'^[✢✳✶✻✽] [A-Z][\w -]*…(?: \([^)]*\))?$')
CLAUDE_SPINNER_STYLE = re.compile(rf'^(?:{SGR.pattern})+[✢✳✶✻✽]')
# Claude also cycles through ordinary list markers. Require live counters
# on these frames so styled bullets in a completed reply don't enable Enter.
CLAUDE_DURATION = r'(?:\d+h )?(?:\d+m )?\d+s'
CLAUDE_COUNTERS = rf' [A-Z][\w -]*… \({CLAUDE_DURATION} · [↓↑] \d+(?:\.\d+)?k? tokens?'
CLAUDE_TIMED_LABEL = CLAUDE_COUNTERS + r'(?: · [^)]*)?\)'
CLAUDE_TIMED_SPINNER = re.compile(r'[*·]' + CLAUDE_COUNTERS + rf'(?: · thought for {CLAUDE_DURATION})?\)')
CLAUDE_UPDATE_NOTICE = re.compile(r' *✔ Update installed · (?:/restart to apply|Restart to update|Restart to u…)')
# tmux may reset the previous row's background before painting the glyph.
CLAUDE_TIMED_STYLE = re.compile(r'^\x1b\[38;5;174m(?:\x1b\[49m)?[*·]\x1b\[39m ')
CLAUDE_SPINNER_TIP = re.compile(r'^\s+[⎿└]\s+Tip:\s+\S')
CLAUDE_SUGGESTION = re.compile(r'^[  ]*\x1b\[(?:[0-9]+;)*2(?:;[0-9]+)*m[^\x1b]+(?:\x1b\[(?:0|22)?m[  ]*)?$')
CLAUDE_CURSOR_HINT = re.compile(
    r'[ \u00a0]*\x1b\[7m[^\s\x1b]\x1b\[0;2m[^\x1b]+'
    r'(?:\x1b\[0m +\x1b\[2m[^\x1b]+)*(?:\x1b\[0m)?[ \t]*')
CLAUDE_ARGUMENT_HINT = re.compile(r'\x1b\[(?:38;5;246|(?:0;)?2)m[^\x1b]+'
                                  r'(?:\x1b\[(?:0|22|39)?m)?[ \t]*$')
COLLAPSED = re.compile(r'\[Pasted text #\d+(?: \+(\d+) lines?)?\]')
HERMES_PASTE = re.compile(r'\[Pastedtext#(\d+):(\d+)lines→/.+/pastes/paste_\1_\d{6}\.txt\]')
HERMES_HINT = re.compile(r'^(?:msg=[\w-]+ · /queue · /bg · /steer · Ctrl\+C cancel|cli\.tui\.placeholder_busy)$')
HERMES_STATUS = re.compile(r'^(?:[^│]+ │ )?☤ \S')
HERMES_FLAT_STATUS = re.compile(r'^─ (ready|working|busy) │ [^│]+ │ [^│]+ │ voice (?:on|off)(?: │ .*?)?\s+─ \S')
HERMES_MENU_TOP = re.compile(r'^ *╔═{8,}╗┃?$')
HERMES_MENU_BOTTOM = re.compile(r'^ *╚═{8,}╝┃?$')
HERMES_BOX_ROW = re.compile(r'^ *║(.*)║┃?$')
HERMES_EDITOR_ROWS = 8
ITALIC_CHANGE = re.compile(r'\x1b\[(0|3|23)m')
HERMES_TOOL_PROGRESS = re.compile(
    r'^  [^ \t┊│].* {2}\(\s*(?:\d+\.\ds|\d+m[0-5]\ds|cli\.shared\.duration_(?:s|ms_compact))'
    r'(?: · ↓ \d+(?:\.\d+)?[kM]? tok)?\)$')
HERMES_GHOST = re.compile(r'\x1b\[38;5;241m[^\x1b]+(?:\x1b\[39m)?[ \t]*$')
HERMES_MENU_STYLING = re.compile(r'\x1b\[(?:[0-9]+;)*48;[25];[0-9;]+m')
PASTING = re.compile(r'^\s*(?:Pasting(?:…|\.\.\.)|Waiting for startup\b)', re.I)
AGY_MODE = re.compile(
    r'^(?:(?:\? for shortcuts|esc to cancel)\s{2,})?(?:auto|plan|accept[- ]edits)\s+·\s+', re.I)
AGY_MODE_ONLY = re.compile(r'^(?:(?:\? for shortcuts|esc to cancel)\s{2,})?(?:auto|plan|accept[- ]edits)$', re.I)
AGY_MODEL_FOOTER = re.compile(
    r'^(?:(?:\? for shortcuts|esc to cancel)\s{2,})?[^·\n]+\s+·\s+(?:low|medium|high|xhigh|max)$',
    re.I)
AGY_SCROLL_MARKER = re.compile(
    rf'(?:{SGR.pattern}|[ \t])*\x1b\[90m↑ ([1-9]\d*) more lines?(?:{SGR.pattern})*[ \t]*')
AGY_PASTE = re.compile(r'\[Pasted\s+text\s+#[1-9]\d*\s+([1-9][0-9]{0,8})\s+chars\]')
AGY_PLACEHOLDER = {
    'Auto mode: edits & safe commands auto-approved (shift+tab to cycle)',
    'Accept-edits mode: file edits auto-approved (shift+tab to cycle)',
    'Plan mode: research & plan only (shift+tab to cycle)',
    'Best-of-N mode: parallel arms, /model to pick models (shift+tab to cycle)',
}
DSH_PLACEHOLDER = 'Say something, or type / for commands…'
DSH_COMPACT_WELCOME_PROMPT = re.compile(r'^(\s*│ )(❯)(\S.*)$')
DSH_PASTE = re.compile(r'▸ (\d+) lines?・(\d+) chars?・(.+?)・hover to peek')
DSH_PASTE_COUNTS = re.compile(r'▸ ([1-9][0-9]{0,8}) lines?・([1-9][0-9]{0,8}) chars?・hover to peek')
DSH_PASTE_STYLE = re.compile(r'\x1b\[38;5;145m(?=▸ )')
SLASH_NAME = re.compile(r'/[\w.:-]+')
CODEX_SKILL_NAME = r'[A-Za-z0-9_-]+(?::[A-Za-z0-9_-]+)*'
CODEX_SKILL_TOKEN = re.compile(r'\$' + CODEX_SKILL_NAME)
CODEX_SKILL_ROW = re.compile(r'^(?:([›»]) | {2})(' + CODEX_SKILL_NAME + r')[ \t]{2,}\[Skill\](?:[ \t]|$)')
CODEX_INSERT_HINTS = ('enter/tab insert · esc close', 'enter insert · esc close')
SENSITIVE_SLASH_COMMANDS = ('/login', '/logout', '/clear', '/exit', '/quit', '/new')
SLASH_OPTION = re.compile(r'^[ \t]{2,}' + SLASH_NAME.pattern + r'(?=[ \t]|$)')
CLAUDE_SLASH_SELECTION = re.compile(r'^[ \t]+❯[ \t]+(' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
CODEX_SLASH_SELECTION = re.compile(r'^[›»][ \t]+(' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
SLASH_CONTINUATION = re.compile(r'^[ \t]{8,}[^ \t/❯]')
REVERSE_VIDEO = re.compile(r'\x1b\[(?:[0-9]+;)*7(?:;[0-9]+)*m')
CODEX_PICKER_BACKGROUND = re.compile(r'\x1b\[48;2;(?:[0-9]{1,3};){2}[0-9]{1,3}m\Z')
DSH_COMMAND_MENU = re.compile(r'^\s*╭─ commands · (\d+) items? ─+╮(?: +[▴▾])?$')
DSH_COMMAND_ROW = re.compile(r'^ *│ (?:(❯) | {2})([\w.:-]+)(?=[ \t]|│|$)')
HERMES_BOX_COMMAND = re.compile(r'^ {2}(' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
AGY_COMMAND_ROW = re.compile(r'^([> ]) (' + SLASH_NAME.pattern + r')(?=[ \t]|$)')
AGY_COMMAND_HELP = '↑/↓ Navigate · enter Select · tab Complete'
AGY_COMMAND_MORE = re.compile(r'[↑↓] [1-9]\d* more')
AGY_ARGUMENT_HINT = re.compile(r'\x1b\[90m\[[A-Za-z0-9_-]+\](?:\x1b\[(?:39|0)m)? *$')
AGY_WORKING = re.compile(r'^[\u2800-\u28ff]\s+Working(?:…|\.\.\.)$')
# The spinner row names the current step: a fixed label, the running tool, or
# the model's thought title cut at the pane width. After the first second of a
# step, agy appends the elapsed time.
AGY_SPINNER = re.compile(r'^[\u2800-\u28ff]\s+\S.*(?:…|\.\.\.)(?: (?:\d+h )?(?:\d+m )?\d+s)?$')
# Normalization requires agy's actual column-0 layout (1-2 spaces after the
# braille glyph) so indented transcript or arbitrary braille lines stay literal.
AGY_SPINNER_ROW = re.compile(r'^[\u2800-\u28ff] {1,2}\S.*(?:…|\.\.\.)(?: (?:\d+h )?(?:\d+m )?\d+s)?$')
AGY_SPINNER_NORMALIZED = '\x00agy-spinner\x00'
AGY_TOOL_RUNNING = re.compile(r'^● \[\d{2}:\d{2}:\d{2}\] \S.* running$')
CODEX_WORK_LABEL = r'[^\s()\n·•][^()\n·•]{0,159}'
CODEX_WORK_CLOCK = r'\((?:\d{1,16}h )?(?:[0-5]?\dm )?[0-5]?\ds • esc to interrupt\)'
CODEX_PASTE = re.compile(r'\[PastedContent([1-9][0-9]{0,8})chars\]')
CODEX_PASTE_STYLE = re.compile(r'\x1b\[(?:36|38;5;6)m(?=\[Pasted)')
CODEX_QUEUE_HINT = 'tab to queue message'
CODEX_FIXED_WORKING = re.compile(r'^• (?:Working|Compacting context) \(.*\besc to interrupt\b')
CODEX_WORKING = re.compile(
    r'^[•◦] (?P<label>' + CODEX_WORK_LABEL + ') ' + CODEX_WORK_CLOCK
    + r'(?: · [1-9]\d* background terminals? running'
    r'(?: · /ps to(?:…| (?:view(?: · /stop to close)?|(?:v(?:i(?:e(?:w)?)?)?)?…)))?)?$')
CODEX_USAGE_WARNING = re.compile(
    r' *⚠ (?:5h|daily|weekly|monthly|annual|(?:secondary )?usage)'
    r'(?: limit: (?:only )?| )(?:100|[1-9]?\d|<1)% left(?: · /status)?')
QUEUE_MODES = frozenset({'queue', 'queue-status', 'promote'})
QUEUE_PROMOTE_KEYS = {'codex': 'S-Left', 'dsh': 'M-Up', 'agy': 'M-m'}
STEER_OVERLAY = re.compile(
    r'\b(?:select (?:a )?model|enter (?:to )?(?:save|select|confirm)|esc (?:to )?close|'
    r'esc to cancel · tab to amend|do you want to proceed|would you like to run|'
    r'awaiting approval)\b|↑/↓ (?:navigate|select)', re.I)
AGY_STEER_PROOF = re.compile(r'v1:(\d{1,10}):(queue|send-immediately):defaults:0:(\d{13})')
# The launcher reports an agy version whose steer contract it has not checked.
# It only explains a refusal and never authorizes a key.
AGY_STEER_UNSUPPORTED = re.compile(r'v1:unsupported-version:\d{1,4}(?:\.\d{1,6}){1,3}')
CODEX_CONTEXT_FOOTER = re.compile(r'(?:Context (?:100|[1-9]?\d)% (?:left|used)|(?:100|[1-9]?\d)% context left)')
CODEX_EFFORT_FOOTER = re.compile(
    r'[^·\n]+\s+(?:default|none|minimal|low|medium|high|xhigh|max|ultra)(?:\s+·(?:\s+.*)?)?', re.I)
# Codex marks the viewport edge with a dim arrow, even flush against the text.
CODEX_SCROLL_ARROW = re.compile(rf'{DIM.pattern}([↑↓])(?:{SGR.pattern})*[ \t]*$')
NOTICE_TRAILER = re.compile(
    r'\s*(?:\.{3}\s+)?(?:'
    r'(?:Fetch inbox|Call the ORRERY Mail fetch_inbox tool) to read the rest\.'
    r'|Please call (?:fetch_inbox|the ORRERY Mail fetch_inbox tool) to read it\.)$')
NOTICE_HEADER = re.compile(r'\AORRERY Mail notification: message (?:#[0-9]+ )?from ')


@dataclass(frozen=True)
class SlashMenu:
    present: bool
    selected_command: str | None = None
    candidates: tuple[str, ...] = ()
    selected_index: int | None = None
    screen: tuple[str, ...] = ()
    inserts_skill: bool = False


def _candidate_menu(candidates, selected, screen, *, inserts_skill=False):
    index = selected[0] if len(selected) == 1 else None
    return SlashMenu(True, candidates[index] if index is not None else None,
                     tuple(candidates), index, tuple(screen), inserts_skill)


@dataclass(frozen=True)
class Frame:
    socket: Path
    server: int
    pane: str
    process: int
    draft: str | None
    waiting: bool
    selected: bool = False
    hermes: bool = False
    dsh: bool = False
    bracketed: bool | None = None
    foreground_command: str = ''
    slash_picker: bool = False
    selected_command: str | None = None
    scrolled: bool = False
    dsh_clipped: bool = False
    hermes_busy: bool = False
    editor: str | None = None
    running: bool = False
    slash_view: tuple[str, str] | None = None
    redrawing: bool = False
    draft_continues: bool = False
    wrapped_editor: bool = False
    paste_chars: int | None = None
    codex_queue_hint: bool = False
    paste_lines: int | None = None
    command_ends_at_cursor: bool = False
    mcp_preparing: bool = False
    bash_mode: bool = False
    command_menu: SlashMenu | None = None
    key_state: str | None = None
    command_after_separator: bool = False
    steer_editor: bool = False
    steer_draft_visible: bool = False
    agy_steer_state: str = ''
    native_queue_ready: bool = False
    queued_prompt: str | None = None
    steer_wrap_rows: tuple[str, ...] = ()
    # Rows of a scrolled Antigravity draft: those hidden above and those shown.
    draft_rows: int | None = None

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


def plain_steer_text(text):
    return (isinstance(text, str) and bool(text) and text == text.strip()
            and not text.startswith(('/', '!', '$', '>'))
            and not any(category(char) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for char in text)
            and len(text.encode('utf-8')) <= 4096)


def _codex_queued_prompt(above):
    header = '• Queued follow-up inputs'
    item = '  ↳ '
    hints = ('    ⇧← edit last queued message', '    shift+← edit last queued message')
    rows = [row.rstrip(' ') for row in above]
    while rows and not rows[-1]:
        rows.pop()
    if not rows or rows[-1] not in hints or header not in rows:
        return None
    start = len(rows) - 1 - rows[::-1].index(header)
    entries = rows[start + 1:-1]
    # Continuations share the hint's indentation. Only the last nonblank
    # row can be the hint, and promotion requires one complete input line.
    if not entries or not entries[0].startswith(item) or not entries[-1].startswith(item):
        return None
    if any(not row.startswith((item, '    ')) for row in entries):
        return None
    last = entries[-1]
    text = last[len(item):]
    if entries.count(last) == 1 and not text.endswith(('…', '...')):
        return text
    return None


def queued_prompt(editor, above, tail):
    """Return a fully visible native queue tail with an unambiguous key."""
    if editor == 'codex':
        return _codex_queued_prompt(above)
    rows = [row.strip() for row in above if row.strip()]
    if editor == 'agy':
        hint = ' (alt+m to send immediately)'
        if rows and BORDER.fullmatch(rows[-1]):
            rows.pop()
        if (len(rows) > 1 and AGY_SPINNER.fullmatch(rows[-2])
                and rows[-1].startswith('▸ ') and rows[-1].endswith(hint)
                and any(row.startswith(CLAUDE_QUEUE_HINT) for row in tail[1:])):
            text = rows[-1][2:-len(hint)]
            if not text.endswith(('…', '...')):
                return text
        return None
    # Alt+Up also retracts steer items, displayed in another group.
    if editor != 'dsh' or '⚡ Steer · delivered next' in rows:
        return None
    header = '⏳ Queued · delivered after the turn'
    hint = 'Alt+↑ Retract · Esc interrupts and holds the queue'
    if header not in rows:
        return None
    start = len(rows) - 1 - rows[::-1].index(header)
    group = []
    for index in range(start + 1, len(rows)):
        if rows[index].startswith('↳ '):
            group.append(rows[index])
            continue
        if rows[index] == hint or ' '.join(rows[index:index + 2]) == hint:
            if group and group.count(group[-1]) == 1:
                text = group[-1][2:]
                if not text.endswith(('…', '...')):
                    return text
        break
    return None


# Cockpit adapters stay lazy: mobile_input also calls into this module.
def _process_observer():
    from mobile_input import OSObserver

    return OSObserver()


def _has_question_screen(chrome):
    from question_screen import question_candidate

    return question_candidate(chrome)


def _steer_question_blocked(chrome):
    from question_screen import KNOWN_MENU

    return _has_question_screen(chrome) is not False or KNOWN_MENU.search(chrome) is not None


def foreground_job(view, editor):
    """Identify the tty's foreground process group across a pre-paste redraw."""
    observer = _process_observer()
    pane = observer.process(view.process, terminal=True)
    if not pane or pane['uid'] != os.getuid() or not pane['tty'] or pane['foreground'] <= 0:
        return None
    leader = pane if view.process == pane['foreground'] else observer.process(pane['foreground'], terminal=True)
    if (not leader or leader['uid'] != pane['uid'] or leader['tty'] != pane['tty']
            or leader['group'] != pane['foreground'] or leader['foreground'] != pane['foreground']):
        return None
    if Path(leader['executable']).name.lower() in SHELLS:
        # A wrapper shell can survive a change of editor in the same process group.
        return steer_process(replace(view, editor=editor), allow_unlinked_agy=False) if editor else None
    return leader['pid'], leader['birth'], pane['birth'], leader['executable']


def steer_process(view, *, allow_unlinked_agy=False):
    """Resolve the foreground editor and its kernel birth in the pane's tty."""
    if view.editor not in EDITOR_EXECUTABLES:
        return None
    observer = _process_observer()
    native_agy = view.editor == 'agy'
    allow_unlinked = allow_unlinked_agy and native_agy
    process_kwargs = {'allow_unlinked_agy': True} if allow_unlinked else {}
    root = observer.process(view.process, terminal=True, **process_kwargs)
    if not root or root['uid'] != os.getuid() or not root['tty'] or root['foreground'] <= 0:
        return None
    executable = Path(root['executable']).name.lower()
    if root['group'] == root['foreground'] and (
            _steer_agy_process(root, allow_unlinked_agy=allow_unlinked) if native_agy else
            _editor_process(view.editor, view.process, executable, root['executable'])):
        child = root
    else:
        # macOS ps can take longer than the editor's redraw interval. Linux
        # and WSL keep the existing tty and /proc stdin checks.
        if sys.platform == 'darwin':
            pids = list(_darwin_foreground_editors(
                root, view.editor, observer, allow_unlinked_agy=allow_unlinked))
        else:
            pids = list(_foreground_editors(view.process, view.editor, native_agy=native_agy))
        if len(pids) != 1:
            return None
        child = observer.process(pids[0], terminal=True, **process_kwargs)
        if (not child or child['uid'] != root['uid'] or child['tty'] != root['tty']
                or child['group'] != root['foreground'] or child['foreground'] != root['foreground']):
            return None
    if native_agy:
        if not _steer_agy_process(child, allow_unlinked_agy=allow_unlinked):
            return None
    elif not child['executable']:
        return None
    return child['pid'], child['birth'], root['birth'], child['executable']


def read_agy_steer_state(view, *, binary, timeout, env=None):
    """Read the option set on this pane, without inheriting a wider setting."""
    fields = '#{socket_path}\t#{pid}\t#{pane_id}\t#{pane_pid}'
    args = [binary, '-N', '-S', str(view.socket),
            'display-message', '-p', '-t', view.pane, fields, ';',
            'show-options', '-pqv', '-t', view.pane, AGY_STEER_STATE]
    env = {k: v for k, v in (os.environ if env is None else env).items()
           if k not in {'TMUX', 'TMUX_PANE', 'LC_ALL'}}
    env['LC_CTYPE'] = 'C.UTF-8'
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors='replace', timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = result.stdout.splitlines()
    identity = '\t'.join(str(value) for value in view.identity)
    if result.returncode or len(lines) != 2 or lines[0] != identity:
        return None
    return lines[1]


def steer_draft_matches(view, text):
    """Match the complete paste at the caret, including visible soft wraps."""
    if not view.steer_draft_visible:
        return False
    if not view.steer_wrap_rows:
        return view.draft == text
    if '\n' in text or '\r' in text:
        return False
    remainder = text
    for index, row in enumerate(view.steer_wrap_rows):
        if not remainder.startswith(row):
            # Word-wrapping editors can omit the separating space. Hermes
            # wraps by terminal cell, and its rows retain that space below.
            if not index or view.editor == 'hermes' or not remainder.startswith(' ' + row):
                return False
            remainder = remainder[1:]
        remainder = remainder[len(row):]
    return not remainder


def steer_draft_fits(view, text):
    """Reject drafts known to exceed the rendered editor before typing them."""
    if view.editor == 'dsh' and len(text.encode('utf-16-le')) // 2 >= 600:
        # The native editor can replace large pasted text with a fold badge.
        return False
    if view.key_state is None:
        return True
    columns, height = map(int, view.key_state.split(':')[8:10])
    visible_rows = height - 2
    if view.editor == 'dsh':
        visible_rows = min(visible_rows, 4)
    if view.editor == 'hermes':
        visible_rows = min(visible_rows, HERMES_EDITOR_ROWS)
    return _row_width(text) <= columns * visible_rows


def steer_unavailable(view, process, draft):
    """Name the one condition that blocks a safe current-turn key, if any."""
    if view is None:
        return 'pane-missing'
    if view.editor is None:
        return 'editor-hidden'
    if view.editor == 'agy' and AGY_STEER_UNSUPPORTED.fullmatch(view.agy_steer_state):
        return 'agy-version'
    if not view.running:
        return 'turn-ended'
    if (view.waiting or view.selected or view.redrawing or view.scrolled
            or view.draft_continues or view.dsh_clipped or view.paste_chars is not None):
        return 'screen-busy'
    if not view.steer_editor:
        return 'editor-hidden'
    if view.bash_mode:
        return 'shell-mode'
    if view.mcp_preparing:
        return 'mcp-preparing'
    if view.bracketed is False:
        return 'paste-mode'
    if not view.steer_draft_visible:
        return 'draft-present' if view.draft != draft else 'draft-hidden'
    if not steer_draft_matches(view, draft):
        return 'draft-present'
    if process is None:
        return 'editor-missing'
    if view.editor == 'agy':
        proof = AGY_STEER_PROOF.fullmatch(view.agy_steer_state)
        if (not proof or int(proof[1]) != process[0]
                or not 0 < int(proof[3]) - time.time_ns() // 1_000_000 <= 5000):
            return 'agy-proof'
    elif view.editor not in {'codex', 'dsh', 'hermes', 'claude'}:
        return 'editor-unsupported'
    return None


def steer_key(view, process, draft):
    """Choose a non-interrupting key only for a complete live editor."""
    if steer_unavailable(view, process, draft) is not None:
        return None
    if view.editor == 'agy':
        proof = AGY_STEER_PROOF.fullmatch(view.agy_steer_state)
        if (not proof or int(proof[1]) != process[0]
                or not 0 < int(proof[3]) - time.time_ns() // 1_000_000 <= 5000):
            return None
        return 'M-m' if proof[2] == 'queue' else 'C-m'
    return 'C-m'


def needs_wrapped_editor(view, text):
    if text is None or view is None:
        return False
    # The launcher wraps Claude in a non-interactive shell, and a wrapped
    # shell-mode draft must be checked against the live foreground editor.
    if view.bash_mode and view.foreground_command in SHELLS:
        return True
    return (view.bracketed is None and view.foreground_command in SHELLS
            and view.editor in EDITOR_EXECUTABLES
            and CONTROL_BYTES.search(text) is not None and not MULTILINE_CONTROLS.search(text))


def _process_columns(*args):
    try:
        result = subprocess.run(['ps', *args], capture_output=True, text=True, errors='replace',
                                timeout=.5, check=True)
    except (OSError, subprocess.SubprocessError):
        return ''
    return result.stdout


def _process_argv(pid):
    try:
        if sys.platform == 'linux':
            with open(f'/proc/{pid}/cmdline', 'rb') as source:
                data = source.read(16384)
            return [os.fsdecode(part) for part in data[:-1].split(b'\0')] if data.endswith(b'\0') else []
        lexer = shlex.shlex(_process_columns('-ww', '-p', str(pid), '-o', 'args='), posix=True)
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


def _process_executable(pid):
    """The kernel's executable path, not argv[0] or a mutable symlink name."""
    if sys.platform == 'linux':
        try:
            return os.readlink(f'/proc/{pid}/exe')
        except OSError:
            return ''
    try:
        info = _process_observer().process(pid, terminal=True)
    except (KeyError, TypeError):
        return ''
    return info.get('executable', '') if info else ''


def _darwin_child_pids(pid):
    import ctypes

    library = ctypes.CDLL('/usr/lib/libproc.dylib')
    read = library.proc_listchildpids
    read.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    read.restype = ctypes.c_int
    children = (ctypes.c_int * 1024)()
    count = read(pid, children, ctypes.sizeof(children))
    if not 0 <= count < len(children):
        raise OSError('incomplete Darwin child process list')
    return children[:count]


def _darwin_foreground_editors(root, editor, observer, *, allow_unlinked_agy=False):
    pending = [root['pid']]
    visited = set(pending)
    matches = []
    process_kwargs = {'allow_unlinked_agy': True} if allow_unlinked_agy and editor == 'agy' else {}
    try:
        while pending:
            parent = pending.pop()
            for pid in _darwin_child_pids(parent):
                if pid in visited:
                    continue
                visited.add(pid)
                child = observer.process(pid, terminal=True, **process_kwargs)
                if not child or child['ppid'] != parent or child['uid'] != root['uid']:
                    continue
                pending.append(pid)
                if child['tty'] != root['tty'] or child['group'] != root['foreground'] or child['foreground'] != root['foreground']:
                    continue
                path = child['executable']
                if (_steer_agy_process(child, allow_unlinked_agy=allow_unlinked_agy) if editor == 'agy' else
                        _editor_process(editor, pid, Path(path).name.lower(), path)):
                    matches.append(pid)
    except OSError:
        return ()
    return matches


def _native_agy(path):
    return Path(path).name.lower() in {'agy', 'agy.exe'}


def _steer_agy_process(entry, *, allow_unlinked_agy=False):
    if _native_agy(entry['executable']):
        return True
    # After an in-place macOS binary update, proc_pidpath returns ENOENT
    # (executable == ''). Allow steer only when explicitly opted in for Darwin
    # agy steer and kernel comm matches 'agy'; AGY_STEER_PROOF guards key dispatch.
    return (allow_unlinked_agy and sys.platform == 'darwin'
            and entry.get('executable') == '' and entry.get('comm') == 'agy')


def _claude_version_path(path, executable):
    if not path:
        return False
    parts = Path(path).parts
    return parts[-3:-1] == ('claude', 'versions') and parts[-1] == executable


def _editor_process(editor, pid, executable, executable_path=''):
    if executable in EDITOR_EXECUTABLES[editor]:
        return True
    if editor == 'codex' and re.fullmatch(r'codex-(?:aarch64|x86_64)-[\w-]+', executable):
        return True
    if editor == 'agy' and sys.platform == 'linux':
        try:
            if os.readlink(f'/proc/{pid}/exe').endswith('/agy'):
                return True
        except OSError:
            pass
    node = executable in {'node', 'nodejs', 'mainthread'}
    python = re.fullmatch(r'python(?:\d+(?:\.\d+)*)?', executable)
    claude_version = editor == 'claude' and re.fullmatch(r'\d+\.\d+\.\d+', executable)
    if not (node or claude_version or editor == 'agy' or editor == 'hermes' and python):
        return False
    if claude_version:
        # A version-named binary is Claude only when the kernel path proves it
        # came from Claude's own versions directory. argv[0] is not proof:
        # this result decides whether keys go to the pane.
        return _claude_version_path(executable_path or _process_executable(pid), executable)
    argv = _process_argv(pid)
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


def _editor_has_terminal_input(pid, terminal):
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


def _foreground_editors(pane_pid, editor, *, terminal=None, native_agy=False):
    # WSL can report the shell as the foreground group leader even while its
    # agent is reading. Require that editor in this pane's live foreground group.
    processes = {}
    children = {}
    for line in _process_columns('-axo', 'pid=,ppid=,pgid=,tpgid=,tty=,stat=,comm=').splitlines():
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
        # Steer requires native Antigravity. Classify each candidate using
        # proc_pidpath on macOS or /proc/<pid>/exe on Linux and WSL.
        is_editor = (_native_agy(_process_executable(pid)) if native_agy else
                     _editor_process(editor, pid, executable))
        if is_editor and _editor_has_terminal_input(pid, tty):
            yield pid


def confirm_wrapped_editor(view):
    if next(_foreground_editors(view.process, view.editor), None) is not None:
        return replace(view, wrapped_editor=True)
    return view


def wrapped_claude_identity(pane_pid, pane_tty):
    """Bind an unambiguous foreground Claude to the tmux pane and its shell."""
    if not pane_tty.startswith('/dev/') or len(pane_tty) <= len('/dev/'):
        return None
    observer = _process_observer()
    shell = observer.process(pane_pid)
    if not shell or shell['uid'] != os.getuid() or shell['comm'] not in SHELLS:
        return None
    matches = list(_foreground_editors(pane_pid, 'claude', terminal=pane_tty.removeprefix('/dev/')))
    if len(matches) != 1:
        return None
    child = observer.process(matches[0])
    if not child or child['uid'] != shell['uid']:
        return None
    return (pane_pid, pane_tty, shell['birth'], child['pid'], child['birth'])


def wrapped_claude_foreground(identity):
    """Recheck a previously identified editor without scanning the process table."""
    pane_pid, pane_tty, shell_birth, child_pid, child_birth = identity
    observer = _process_observer()
    shell = observer.process(pane_pid, terminal=True)
    child = observer.process(child_pid, terminal=True)
    if (not shell or not child or shell['birth'] != shell_birth or child['birth'] != child_birth
            or shell['uid'] != os.getuid() or child['uid'] != shell['uid'] or shell['comm'] not in SHELLS
            or not 0 < shell['foreground'] < 2**31
            or shell['foreground'] != child['group'] or child['group'] != child['foreground']):
        return None
    try:
        tty = os.stat(pane_tty)
    except OSError:
        return None
    if (not stat.S_ISCHR(tty.st_mode) or shell['tty'] != child['tty']
            or shell['tty'] != (tty.st_rdev & 0xffffffff)
            or not _editor_has_terminal_input(child_pid, pane_tty.removeprefix('/dev/'))):
        return None

    parent = child['ppid']
    ancestors = []
    for _ in range(16):
        if parent == pane_pid:
            return shell, child, ancestors
        ancestor = observer.process(parent)
        if not ancestor or ancestor['uid'] != shell['uid'] or parent in (0, 1):
            return None
        ancestors.append((parent, ancestor['birth']))
        parent = ancestor['ppid']
    return None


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


def _claude_slash_menu(lines, plain, start, cursor):
    border = plain[start - 1].strip() if start else ''
    if start < 2 or not (BORDER.fullmatch(border) or CLAUDE_NAMED_BORDER.fullmatch(border)):
        return SlashMenu(False)
    return _slash_selection(lines, plain, start, codex=False)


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
    for index in range(hint - 1, floor - 1, -1):
        if not plain[index].strip():
            if candidates:
                break
            continue
        match = CODEX_SKILL_ROW.match(plain[index])
        if not match:
            break
        if match[1]:
            highlight = lines[index].split(match[1], 1)[0]
            if not (REVERSE_VIDEO.search(highlight) or CODEX_PICKER_BACKGROUND.search(highlight)):
                return SlashMenu(True, inserts_skill=True)
            selected.append(len(candidates))
        candidates.append('$' + match[2])
    return _candidate_menu(candidates, selected, (), inserts_skill=True)


def _dsh_slash_menu(lines, plain, start, cursor):
    # The command box ends immediately above the editor's top border.
    if start < 3 or not BORDER.fullmatch(plain[start - 2].strip()):
        return SlashMenu(start >= 2 and bool(DSH_COMMAND_ROW.match(plain[start - 2])))
    floor = max(0, start - 24)
    saw_option = False
    for header in range(start - 3, floor - 1, -1):
        row = plain[header]
        if match := DSH_COMMAND_MENU.fullmatch(row.rstrip()):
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
    return _candidate_menu(candidates, selected, screen if len(candidates) == int(match[1]) else ())


def _hermes_status_before_rule(plain, start):
    # tmux can wrap the old full-width rule when a Cockpit client resizes
    # the pane. Its last fragment can be shorter than a complete rule.
    status = start - 1
    while status >= 0:
        row = plain[status].strip()
        if not (BORDER.fullmatch(row) or row and not row.strip('─')):
            break
        status -= 1
    if (0 <= status < start - 1 and BORDER.fullmatch(plain[status+1].strip())
            and HERMES_STATUS.match(plain[status].strip())):
        return status
    return None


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


def _hermes_slash_menu(lines, plain, start, cursor):
    """The compact menu sits directly below the composer without a rule."""
    first = cursor + 1
    lower_rule = first < len(plain) and BORDER.fullmatch(plain[first].strip())
    if lower_rule:
        first += 1
    elif _hermes_status_before_rule(plain, start) is None:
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
    # Native themes vary the highlight colors. A multi-row picker is
    # ambiguous without a proven highlight, so leave it in the terminal.
    return SlashMenu(True, matches[0][0] if len(matches) == 1 and matches[0] else None)


def _agy_slash_menu(lines, plain, start, cursor):
    first = cursor + 2  # The menu starts below the editor's lower rule.
    if first >= len(plain) or not BORDER.fullmatch(plain[first - 1].strip()):
        return SlashMenu(False)
    screen = [row.rstrip() for row in plain]
    spinners = [index for index in range(max(0, start - 3), start)
                if AGY_SPINNER_ROW.fullmatch(plain[index].rstrip())]
    if len(spinners) == 1:
        screen[spinners[0]] = AGY_SPINNER_NORMALIZED
    stop = min(len(plain), cursor + 20)
    footer = next((index for index in range(first, stop)
                   if screen[index].strip() == AGY_COMMAND_HELP), None)
    if footer is None:
        # A cropped picker can still block literal input. Its rows cannot
        # authorize navigation without the native controls below them.
        return SlashMenu(any(AGY_COMMAND_ROW.match(row) for row in screen[first:stop]))
    if [row.strip() for row in screen[first:footer] if row.strip()] == ['No matches']:
        return SlashMenu(False)
    candidates = []
    selected = []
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
        elif label and not row.startswith('    ') and not AGY_COMMAND_MORE.fullmatch(label):
            # Options start at column two. Descriptions wrap farther right.
            return SlashMenu(True)
    return _candidate_menu(candidates, selected, screen if candidates else ())


SLASH_PICKERS = {
    'claude': _claude_slash_menu,
    'codex': _codex_slash_menu,
    'dsh': _dsh_slash_menu,
    'hermes': _hermes_slash_menu,
    'agy': _agy_slash_menu,
}

def _slash_view(lines):
    """Identify a command's native view by its title and controls together."""
    rows = [row.strip() for row in lines if row.strip()]
    if not rows:
        return None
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
        controls = ' '.join(' '.join(rows[-3:-1]).split())
        if controls.endswith('Keyboard: ↑/↓ Navigate ←/→ Switch View esc Close') and any(
                re.fullmatch(r'Antigravity CLI\s+general\s+commands\s+shortcuts', row) for row in rows):
            return 'agy', '/help'
        if controls.endswith('Keyboard: ↑/↓ Navigate ←/→ Effort enter Select esc Go Back') and 'Switch Model' in rows:
            return 'agy', '/model'
        if controls.endswith('Keyboard: ↑/↓ Navigate enter Actions esc Exit') and 'MCP Servers' in rows:
            return 'agy', '/mcp'
    for index, title in enumerate(rows):
        if title == 'Model' and index + 1 < len(rows) and rows[index+1].startswith(
                'Tab / Shift+Tab providers · ↑/↓ model · Enter select · Esc cancel'):
            return 'dsh', '/model'
        if title.startswith('╭─ cli.tui.picker_title_provider ─') and any(
                row.startswith('│ cli.tui.picker_current_hint') for row in rows[index+1:index+4]):
            return 'hermes', '/model'
    return None


def _hermes_compact_hint(styled, draft):
    # The busy prompt itself may be italic. Check the style at the first
    # character of the placeholder, after any reset between glyph and text.
    if not draft:
        return False
    prefix, found, _ = styled.partition(draft)
    changes = ITALIC_CHANGE.findall(prefix)
    return bool(found and changes and changes[-1] == '3')


def _hermes_running(lines, plain, start, *, steer=False):
    index = _hermes_status_before_rule(plain, start)
    if index is None:
        index = start - 2
    if index < 0:
        return False
    if HERMES_STATUS.match(plain[index].strip()):
        if (re.search(r'[│·] ⏱ ', plain[index])
                or steer and re.search(r'[│·] ⏲ (?:\d+m)?\d+s(?:\s|$)', plain[index])):
            return True
        index -= 1
    # Hermes puts the live hint directly above its status bar and optional spacer.
    if index >= 0 and not plain[index].strip():
        index -= 1
    return (index >= 0 and '\x1b[3m' in lines[index]
            and HERMES_TOOL_PROGRESS.fullmatch(plain[index].rstrip()) is not None)


def _agy_running(above, tail, *, menu):
    if any(AGY_SPINNER.fullmatch(row.strip()) for row in above[-3:]):
        return True
    if menu:
        return False
    if any(row.startswith('esc to cancel') and
           (AGY_MODE.match(row) or AGY_MODE_ONLY.fullmatch(row)) for row in tail[1:]):
        return True
    # While a tool is running, Antigravity can show its activity between
    # two rules below the editor instead of the spinner or cancel hint.
    return (len(tail) >= 4 and BORDER.fullmatch(tail[2]) is not None
            and AGY_TOOL_RUNNING.fullmatch(tail[1]) is not None)


def _claude_running(lines, plain, start, tail, *, pasted_draft, pane_width):
    if any(CLAUDE_INTERRUPT_HINT in row
           or (row.endswith('…') and (hint_start := row.rfind(' · esc')) >= 0
               and CLAUDE_INTERRUPT_HINT.startswith(row[hint_start:-1]))
           for row in tail[1:]):
        return True
    if not pasted_draft:
        return False
    # A typed draft hides the cancel hint in Claude Code 2.1.341. A tip
    # between the spinner and editor can occupy two rows in a narrow pane.
    for index in range(start - 2, max(-1, start - 6), -1):
        row = plain[index].strip()
        list_marker = row.startswith(('*', '·'))
        if list_marker:
            if not (CLAUDE_TIMED_SPINNER.fullmatch(row) and CLAUDE_TIMED_STYLE.match(lines[index])):
                continue
        elif not (CLAUDE_ACTIVE_SPINNER.fullmatch(row) and CLAUDE_SPINNER_STYLE.match(lines[index])):
            continue
        following = [row for row in plain[index + 1:start - 1] if row.strip()]
        if list_marker and len(following) == 2:
            if following[1].lstrip().startswith(('Hooks', CLAUDE_QUEUE_HINT)):
                return False
            if _row_width(following[0]) != pane_width or plain[index + 1:index + 3] != following:
                return False
        # Match the dashboard's update notices, but require counters even
        # on decorative frames before authorizing Enter without a cancel hint.
        if len(following) == 1 and CLAUDE_UPDATE_NOTICE.fullmatch(following[0].rstrip()):
            return re.fullmatch(CLAUDE_TIMED_LABEL, row[1:]) is not None
        return not following or (len(following) <= 2 and CLAUDE_SPINNER_TIP.match(following[0]) is not None
                                 and (len(following) == 1 or following[1].startswith('     ')))
    return False


def _row_width(row):
    return sum(2 if east_asian_width(c) in ('F', 'W') else 1
               for c in row.rstrip() if category(c) not in ('Mn', 'Me', 'Cf'))


def _wrapped_steer_rows(editor, shown, body, column, prompt_width, pane_width):
    if not shown or column != _row_width(body[-1]):
        return ()
    # Continuation indentation belongs to the editor, not the draft. Hermes
    # instead uses the full row after the first line of the prompt.
    indent = ' ' * (prompt_width if editor == 'dsh' else 0 if editor == 'hermes' else 2)
    if any(not row.startswith(indent) or not row[len(indent):].strip() for row in body[1:]):
        return ()
    rows = [shown, *(row[len(indent):].rstrip() for row in body[1:])]
    if editor == 'hermes':
        # tmux strips right-edge spaces. If the first character on the
        # next Hermes row could have fit here, spaces filled those cells.
        for index, next_row in enumerate(rows[1:]):
            gap = pane_width - _row_width(rows[index]) - (0 if index else prompt_width)
            next_width = 1 if next_row.startswith(' ') else _row_width(next_row[0])
            if 0 < next_width <= gap:
                rows[index] += ' ' * gap
    return tuple(rows)


def _hermes_scrolled_draft(lines, plain, cursor, column):
    # Hermes keeps eight composer rows after scrolling the prompt out. The
    # compact layout omits the lower rule, leaving the status and upper rule.
    top = cursor - HERMES_EDITOR_ROWS
    if top < 1 or (status := _hermes_status_before_rule(plain, top+1)) is None:
        return None
    below = [row.strip() for row in plain[cursor+1:] if row.strip()]
    if (below and (len(below) != 1 or not BORDER.fullmatch(below[0]))
            or PROMPT.match(plain[top+1].rstrip())):
        return None
    if not plain[cursor].strip():
        # Prompt Toolkit can leave the caret on a new visual row when the
        # draft ends exactly at the right edge of the preceding row.
        if column or _row_width(plain[cursor-1]) != len(plain[status+1].strip()):
            return None
    draft = '\n'.join(row.strip() for row in plain[top+1:cursor+1]).strip()
    if draft:
        return draft, _hermes_running(lines, plain, top+1)
    return None


def frame(metadata, lines, pane, *, steer=False, steer_question_blocked=_steer_question_blocked):
    """Parse a capture. Only an explicit False from the question check permits Steer."""
    fields = metadata.split('\t')
    if steer and len(fields) != 12:
        return None
    agy_steer_state = fields.pop() if steer else ''
    state = fields.pop() if len(fields) == 11 else None
    if state is not None and not KEY_STATE_VALUE.fullmatch(state):
        return None
    preparing = len(fields) == 10 and fields.pop() == '1'
    pane_width = int(state.split(':')[8]) if steer else 0
    view = _frame(fields, lines, pane, steer=steer, pane_width=pane_width,
                  agy_completion=bool(state and state.startswith(':')), steer_question_blocked=steer_question_blocked)
    if view is None or not (preparing or state is not None):
        return view
    return replace(view, mcp_preparing=preparing, key_state=state, agy_steer_state=agy_steer_state)


def _frame(fields, lines, pane, *, steer=False, pane_width=0, agy_completion=False,
           steer_question_blocked=_steer_question_blocked):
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
    slash_view = _slash_view(plain)
    if bracketed is False:
        return replace(unavailable, slash_view=slash_view)
    if (cursor==0 and column==2 and plain[0].startswith('❯ ')
            and not any(row.strip() for row in plain[1:])
            and _hermes_compact_hint(lines[0], plain[0][2:].strip())):
        # During a Hermes resize the status and rules can disappear for a redraw.
        # Treat this as a reason to read again, without admitting input.
        return replace(unavailable, redrawing=True)
    if scrolled_hermes := _hermes_scrolled_draft(lines, plain, cursor, column):
        draft, busy = scrolled_hermes
        return Frame(*base, draft, False, hermes=True, bracketed=bracketed,
                     foreground_command=command, scrolled=True, editor='hermes',
                     hermes_busy=busy, running=busy,
                     draft_continues=column < _row_width(plain[cursor]),
                     slash_view=slash_view)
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
                         draft_continues='↓' in tail[0])
        match=PROMPT.match(line)
        if not match and '\x1b[38;5;145m' in lines[start].partition('❯')[2]:
            # The narrow dsh welcome screen can draw its hint flush against the glyph.
            match=DSH_COMPACT_WELCOME_PROMPT.match(line)
        if not match:
            continue
        prefix,glyph,first=match.groups()
        left=prefix.strip()
        top=plain[start-1].strip() if start>0 else ''
        hermes_menu = (_hermes_top_menu(lines, plain, start, match.start(3))
                       if glyph == '❯' and prefix == ' ' and cursor == start else SlashMenu(False))
        flat_status = HERMES_FLAT_STATUS.match(top) if glyph == '❯' and prefix == ' ' else None
        flat_hermes = hermes_menu.present or flat_status is not None
        flat_busy = flat_status is not None and flat_status[1] != 'ready'
        hermes_top = ((glyph == '❯' and left not in ('⌸', '│') or glyph == '☤' and not left)
                      and _hermes_status_before_rule(plain, start) is not None)
        upper=bool(hermes_top or BORDER.fullmatch(top) or
                   (glyph in ('❯','!') and not left and CLAUDE_NAMED_BORDER.fullmatch(top)))
        tail=[row.strip() for row in plain[cursor+1:] if row.strip()]
        lower=bool(tail and BORDER.fullmatch(tail[0]))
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
                          and (not tail or _hermes_slash_menu(lines, plain, start, cursor).present))
        if glyph == '☤' and not compact_hermes:
            continue
        # The picker can be between the border and the status line. Offline
        # Antigravity can show the mode alone before it has loaded its model.
        agy = glyph == '>' and framed and any(
            AGY_MODE.match(row) or AGY_MODEL_FOOTER.fullmatch(row) or AGY_MODE_ONLY.fullmatch(row)
            for row in tail[1:20])
        boxed=glyph in ('❯','⌘') and left in ('⌸','│') and upper and (glyph!='⌘' or framed)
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
        draft_rows = None
        if agy and not left and start < cursor and (
                marker := AGY_SCROLL_MARKER.fullmatch(lines[start].partition('>')[2])):
            # Antigravity draws the scroll indicator in place of the first row.
            body.pop(0)
            scrolled = True
            more_below = column < _row_width(plain[cursor])
            # It counts the rows hidden above; the rest are shown down to the caret.
            draft_rows = int(marker[1]) + len(body)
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
        if steer and hermes and start < cursor and draft.startswith('/steer '):
            if suggestion := HERMES_GHOST.search(lines[cursor]):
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
                    typed = PROMPT.fullmatch(visible.rstrip())
                    if typed and SLASH_NAME.fullmatch(typed[3]):
                        draft = typed[3]
        if agy_completion and agy and cursor == start and draft.startswith('/'):
            # Tab can leave a gray argument hint immediately after the caret.
            # Keep literal arguments and hints that overlap the typed text.
            if hint := AGY_ARGUMENT_HINT.search(lines[start]):
                typed = SGR.sub('', lines[start][:hint.start()])
                if typed.endswith(' ') and _row_width(typed) + 1 == column:
                    prompt = PROMPT.fullmatch(typed[:-1])
                    if prompt and SLASH_NAME.fullmatch(prompt[3]):
                        draft = prompt[3]
        # Recognize native hints only at the starting caret. Style matters for
        # rotating Hermes suggestions and distinguishes Codex hints from drafts.
        if cursor==start and column<=len(prefix)+2:
            styled=lines[start]
            # A queued turn leaves an empty Claude editor that draws this
            # dim hint, with the caret possibly styling its first letter.
            # After a turn Claude can also suggest a next prompt, drawn
            # entirely dim; a typed draft is never dim.
            # Claude's startup hint inverts the caret cell and dims the
            # remaining text. tmux may reset the dim style between words.
            styled_body = styled.partition('❯')[2]
            queue_hint = (draft == CLAUDE_QUEUE_HINT or
                          len(draft) > 1 and draft.endswith('…') and CLAUDE_QUEUE_HINT.startswith(draft[:-1]))
            claude_hint=(glyph=='❯' and framed and not boxed and not hermes and
                         ('\x1b[3m' in styled or (queue_hint and DIM.search(styled))
                          or CLAUDE_SUGGESTION.match(styled_body)
                          or (column == len(prefix)+2 and CLAUDE_CURSOR_HINT.fullmatch(styled_body))))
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
        # Only queue-aware captures look below the status line for the hint.
        queue_footer = tail[:2] if steer else tail[:1]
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
            # Narrow dsh omits the preview but keeps the native styled pill
            # on its own row, directly above the otherwise empty caret row.
            if (cursor == start+2 and not plain[cursor].strip()
                    and DSH_PASTE_STYLE.search(lines[start+1])):
                dsh_paste = DSH_PASTE_COUNTS.fullmatch(draft)
        paste_chars = int(sized_paste[1]) if sized_paste else None
        paste_lines = None
        if dsh_paste:
            paste_lines, paste_chars = map(int, dsh_paste.groups())
        command_menu = None
        if editor == 'codex' and draft.startswith('$'):
            command_menu = _codex_skill_menu(lines, plain, start)
        elif hermes_menu.present:
            command_menu = hermes_menu
        elif editor is not None and not bash_mode and (draft.startswith('/') or hermes):
            command_menu = SLASH_PICKERS[editor](lines, plain, start, cursor)
        selected_command = command_menu.selected_command if command_menu else None
        if command_menu and command_menu.present:
            menu = True
            footer = footer or compact_hermes
        if hermes and draft.startswith('/') and start == cursor:
            clean = SGR.sub('', HERMES_GHOST.sub('', lines[start]))
            if len(clean) == column and (typed := PROMPT.match(clean)):
                draft = typed[3].strip()
        # The welcome editor shows a single horizontal slice, and the main
        # editor shows at most five rows. Both can hide the start of a paste.
        dsh_clipped = boxed and framed and glyph=='❯' and (
            (left=='│' and start==cursor and line.endswith('  │')) or
            (left=='⌸' and cursor-start==4))
        running = (
            (flat_busy and not steer)
            or (hermes_busy and _hermes_running(lines, plain, start, steer=steer))
            or (editor == 'claude' and _claude_running(
                lines, plain, start, tail, pasted_draft=bool(steer and framed and draft), pane_width=pane_width))
            or (editor == 'codex' and _codex_running(plain[max(0,start-16):start], steer=steer))
            or (editor == 'dsh' and 'esc to interrupt' in tail[1:])
            or (editor == 'agy' and _agy_running(above, tail, menu=menu))
        )
        command_end = None
        if (not bash_mode and cursor == start
                and (SLASH_NAME.fullmatch(draft) or editor == 'codex' and CODEX_SKILL_TOKEN.fullmatch(draft))):
            command_end = _row_width(line[:match.start(3)] + draft)
        steer_editor = steer_draft_visible = native_queue_ready = False
        steer_wrap_rows = ()
        pending_prompt = None
        if steer and editor:
            chrome = '\n'.join([*above, *tail])
            blocked = (steer_question_blocked(chrome) is not False or STEER_OVERLAY.search(chrome)
                       or (editor == 'dsh' and any(DSH_COMMAND_MENU.fullmatch(row) for row in above)))
            if editor == 'codex':
                codex_activity = plain[max(0,start-16):start]
                blocked = blocked or any(re.search(r'\b(?:plan mode|plan generation)\b', row, re.I)
                                         for row in [*codex_activity, *tail])
            native_queue_ready = (editor in QUEUE_PROMOTE_KEYS and not blocked
                                  and (framed or (editor == 'codex' and footer)))
            if native_queue_ready:
                pending_prompt = queued_prompt(editor, plain[max(0,start-16):start], tail)
            if editor == 'codex':
                blocked = blocked or any('queued follow-up inputs' in row.lower() for row in [*codex_activity, *tail])
            if editor == 'agy':
                blocked = blocked or any(re.search(r'\bqueued\b', row, re.I) for row in [*above, *tail])
            # Verify the complete draft ending at the live caret. Steer does
            # not accept a paste summary or clipped text.
            shown = body[0] if boxed else first
            prompt_width = _row_width(prefix + glyph) + 1
            expected_caret = (_row_width(line[:match.start(3)] + draft) if draft
                              else prompt_width)
            steer_draft_visible = cursor == start and column == expected_caret and (not draft or shown == draft)
            steer_editor = not blocked and (framed or compact_hermes or (editor == 'codex' and footer))
            if start < cursor and steer_editor and not (scrolled or more_below or dsh_clipped):
                steer_wrap_rows = _wrapped_steer_rows(editor, shown, body, column, prompt_width, pane_width)
                steer_draft_visible = bool(steer_wrap_rows)
        return Frame(*base, draft, waiting, menu or selected_command is not None,
                     bool(hermes), boxed, bracketed, command,
                     slash_picker=editor is not None, selected_command=selected_command,
                     dsh_clipped=dsh_clipped, hermes_busy=hermes_busy, editor=editor,
                     running=running, slash_view=slash_view, scrolled=scrolled,
                     draft_continues=more_below or bool(tail and not (lower or footer)),
                     paste_chars=paste_chars, codex_queue_hint=codex_queue_hint, paste_lines=paste_lines,
                     bash_mode=bash_mode, command_menu=command_menu,
                     steer_editor=bool(steer_editor), steer_draft_visible=steer_draft_visible,
                     native_queue_ready=bool(native_queue_ready), queued_prompt=pending_prompt,
                     steer_wrap_rows=steer_wrap_rows, draft_rows=draft_rows,
                     command_ends_at_cursor=column == command_end,
                     command_after_separator=command_end is not None and column == command_end + 1)
    return replace(unavailable, slash_view=slash_view)


def _codex_running(rows, *, steer=False):
    # Native queues can separate fixed status lines from the editor.
    # Keep the existing interrupt check, but never extend it to Steer or arbitrary labels.
    if not steer and any(CODEX_FIXED_WORKING.match(row.strip()) for row in rows):
        return True
    rows = [row.rstrip() for row in rows if row.strip() and not CODEX_USAGE_WARNING.fullmatch(row.rstrip())]
    if rows and BORDER.fullmatch(rows[-1]):
        rows.pop()
    # Enter during automatic compaction steers. Manual /compact automatically
    # submits the first message as a new turn when compaction finishes.
    if steer and rows and rows[-1].startswith('  ↳ '):
        while rows and rows[-1].startswith('  ↳ '):
            rows.pop()
        if not rows or rows.pop() != (
                '• Messages to be submitted after next tool call '
                '(press esc to interrupt and send immediately)'):
            return False
    if steer and rows and rows[-1] == '  └ Making room to continue.':
        rows.pop()
        match = CODEX_WORKING.fullmatch(rows[-1]) if rows else None
        return bool(match and match['label'] == 'Compacting context')
    if rows and rows[-1].startswith('  └ Tip: '):
        rows.pop()
    match = CODEX_WORKING.fullmatch(rows[-1]) if rows else None
    return bool(match and not (steer and re.match(r'Compacting context\b', match['label'])))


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
    return after.slash_view == (before.editor, bare_slash(text))


class SubmissionConfirmation:
    """Wait for the same editor to stay empty after Enter or Tab."""

    def __init__(self, before, text):
        self.before = before
        self.text = text
        self.clear_since = None

    def accepted(self, after):
        if not accepted_after_enter(self.before, after, self.text):
            self.clear_since = None
            return False
        if after.slash_view is not None and after.slash_view != self.before.slash_view:
            return True
        now = time.monotonic()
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
        return 'completion-unverified'
    if command != observed.selected_command:
        return 'completion-mismatch'
    return None


def mismatched_command(observed, text, *, operator=False):
    return completion_problem(observed, text, operator=operator) == 'completion-mismatch'


def _navigation_menu(view):
    if (view is not None and (view.command_ends_at_cursor or view.editor == 'hermes' and view.command_after_separator)
            and not (view.waiting or (view.running and not (view.editor == 'agy' and view.has_output_generation))
                     or view.scrolled or view.draft_continues or view.mcp_preparing)
            and view.command_menu and view.command_menu.screen and view.command_menu.selected_index is not None):
        return view.command_menu
    return None


def slash_navigation_key(view, text, *, operator=False, navigating=False):
    """Return one arrow toward a unique visible candidate in a verified menu."""
    menu = _navigation_menu(view)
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


def slash_navigation_matches(before, after, key=None):
    """Check the same screen and the exact selection change an arrow should make."""
    previous = _navigation_menu(before)
    current = _navigation_menu(after)
    return (previous is not None and current is not None
            and before.identity == after.identity and before.editor == after.editor
            and (before.draft == after.draft
                 or key is not None and after.editor == 'hermes' and after.draft == after.selected_command)
            and before.foreground_command == after.foreground_command
            and before.bracketed == after.bracketed
            and previous.screen == current.screen and previous.candidates == current.candidates
            and current.selected_index == previous.selected_index + {None: 0, 'Up': -1, 'Down': 1}[key])


def _agy_guarded_completion(view):
    return (view is not None and view.editor == 'agy'
            and not view.has_output_generation and view.key_state is not None)


def picker_generation_available(before, after):
    # Never switch to the older tmux protocol after losing a generation.
    return after.has_output_generation or (_agy_guarded_completion(before) and _agy_guarded_completion(after))


def _agy_selected_slash(view):
    menu = _navigation_menu(view)
    return (menu is not None and view.draft == view.selected_command
            and menu.candidates.count(view.draft) == 1)


def _agy_completed_slash(view):
    return (_agy_guarded_completion(view) and view.command_after_separator
            and SLASH_NAME.fullmatch(view.draft or '') is not None
            and not (view.selected or view.waiting or view.scrolled or view.draft_continues
                     or view.running or view.mcp_preparing or view.redrawing or view.slash_view))


def picker_key(view, text, *, operator=False, navigating=False):
    """Select or move within a picker; the submit key is decided separately."""
    if view is not None and view.command_menu and view.command_menu.inserts_skill:
        command = _bare_codex_skill(text)
        if (command is not None and command == view.draft == view.selected_command
                and (view.command_ends_at_cursor or view.command_after_separator)
                and completion_problem(view, text, operator=operator) is None
                and not (view.waiting or view.scrolled or view.draft_continues)
                and view.allows_paste(text, operator=operator)):
            return 'C-m'
        return None
    if (_agy_guarded_completion(view) and bare_slash(text) == view.draft and _agy_selected_slash(view)
            and view.allows_paste(text, operator=operator)):
        return 'Tab'
    return slash_navigation_key(view, text, operator=operator, navigating=navigating)


def picker_effect_matches(before, after, key=None):
    if _agy_guarded_completion(before) and (key == 'Tab' or key is None and _agy_completed_slash(before)):
        return (_agy_completed_slash(after) and before.identity == after.identity
                and before.foreground_command == after.foreground_command and before.bracketed == after.bracketed
                and before.draft == after.draft)
    if before.editor == 'codex':
        return (after is not None and before.identity == after.identity and after.editor == 'codex'
                and before.foreground_command == after.foreground_command and before.bracketed == after.bracketed
                and before.draft == after.draft and after.command_after_separator
                and not (after.selected or after.waiting or after.scrolled or after.draft_continues))
    return slash_navigation_matches(before, after, key)


def _picker_free_draft(observed, text, *, operator):
    return (observed is not None and observed.slash_picker and not observed.selected
            and not observed.waiting and not observed.scrolled and not observed.dsh_clipped
            and observed.allows_paste(text, operator=operator) and observed.draft == text
            and (SLASH_NAME.fullmatch(text) is not None or
                 observed.editor == 'codex' and CODEX_SKILL_TOKEN.fullmatch(text) is not None)
            and (observed.has_output_generation or not _sensitive_slash_prefix(bare_slash(text))))


class SlashMenuWait:
    """Give the picker time to appear after the editor echoes a slash command."""

    def __init__(self, text, *, operator=False):
        self.text = text
        self.operator = operator
        self.missing_since = None
        self.seen_picker = False

    def ready(self, observed, *, picker_verified=False):
        if observed is not None and observed.selected and (
                bare_slash(self.text) is not None or observed.editor == 'codex' and _bare_codex_skill(self.text)):
            self.seen_picker = True
        if _agy_completed_slash(observed) and not picker_verified:
            self.missing_since = None
            return False
        if self.seen_picker or not _picker_free_draft(observed, self.text, operator=self.operator):
            self.missing_since = None
        else:
            now = time.monotonic()
            if self.missing_since is None:
                self.missing_since = now
            if now - self.missing_since >= SLASH_MENU_WAIT:
                return True
        return ready(observed, self.text, operator=self.operator)


def visible_cells(text):
    return sum(2 if east_asian_width(char) in ('F', 'W') else 1 for char in text if not char.isspace())


def agy_draft_rows(text, width):
    """Count the rows Antigravity wraps a draft to, or None if unknown.

    Measured on Antigravity 1.5.28: a row holds `width` cells. When a
    character would overflow, the row ends at its last space and the next
    row starts after it; a row without a space breaks at the cell. A blank
    line takes a row, and a tab is drawn as four spaces.
    """
    if width < 2 or '\r' in text or MULTILINE_CONTROLS.search(text):
        return None
    rows = 0
    for line in text.replace('\t', '    ').split('\n'):
        cells = [0 if category(char) in ('Mn', 'Me', 'Cf') else 2 if east_asian_width(char) in ('F', 'W') else 1
                 for char in line]
        start = 0
        while True:
            used, space, end = 0, None, start
            while end < len(line) and used + cells[end] <= width:
                used += cells[end]
                if line[end] == ' ':
                    space = end
                end += 1
            rows += 1
            if end == len(line):
                break
            start = space + 1 if space is not None and space > start else max(end, start + 1)
    return rows


def _agy_scrolled_prompt(observed, shown, expected, text):
    """Check a pasted prompt whose first rows Antigravity scrolled out.

    The caller saw the editor empty before its paste, or recorded that paste
    (see operator_paste_digest). The rows shown must end the text, and the
    rows hidden above must be the rows the rest of the text wraps to.
    """
    if observed.draft_continues or observed.draft_rows is None or not observed.key_state:
        return False
    # The "> " prompt takes two cells and Antigravity leaves the last column.
    width = int(observed.key_state.split(':')[8]) - 3
    return (visible_cells(shown) >= 24 and expected.endswith(shown)
            and observed.draft_rows == agy_draft_rows(text, width))


def _matches_paste_summary(view, text):
    if view.draft_continues:
        return False
    if view.paste_chars is not None:
        if view.editor == 'dsh':
            return (view.paste_lines == text.count('\n') + 1
                    and view.paste_chars == len(text.encode('utf-16-le')) // 2)
        return view.paste_chars == len(text)
    if view.editor == 'agy' and view.draft:
        # Antigravity reports lines for a paste containing newlines and
        # Unicode code points for a long single-line paste.
        marker = COLLAPSED.fullmatch(' '.join(view.draft.split()))
        # A final LF terminates the last logical line; it does not add a phantom line.
        lines = text.count('\n') + (not text.endswith('\n'))
        return bool(marker and marker[1] and int(marker[1]) == lines)
    return False


def ready(observed, text, *, operator=False):
    if (observed is None or observed.draft is None or observed.waiting
            or not observed.allows_paste(text, operator=operator)):
        return False
    command = bare_slash(text)
    if command is not None and _agy_guarded_completion(observed):
        return _agy_completed_slash(observed) and observed.draft == command
    if observed.editor == 'codex' and (skill := _bare_codex_skill(text)):
        return (not observed.selected and observed.draft == skill and observed.command_after_separator
                and not (observed.scrolled or observed.draft_continues))
    if command is not None or observed.selected:
        return (command is not None and command != '/' and command == observed.draft == observed.selected_command
                and not mismatched_command(observed, text, operator=operator))
    if observed.bash_mode:
        # The shell-mode marker is not part of Claude's editor draft.
        if not text.startswith('!') or not text[1:].strip():
            return False
        if observed.foreground_command in SHELLS and not observed.wrapped_editor:
            # A shell can show a framed "!" line without Claude in front.
            return False
        text = text[1:]
    shown = ''.join(observed.draft.split())
    expected = ''.join(text.split())
    if observed.scrolled:
        if observed.hermes or observed.editor == 'agy':
            return same_notice(observed, text) or (
                operator and observed.editor == 'agy' and _agy_scrolled_prompt(observed, shown, expected, text))
        # Only the end of a tall draft is visible, so it must end the text.
        return not observed.draft_continues and len(shown)>=16 and expected.endswith(shown)
    if shown == expected:
        return True
    if _matches_paste_summary(observed, text):
        return True
    if observed.dsh_clipped and (operator or text.startswith('ORRERY Mail notification: ')):
        # Fullwidth and wide characters occupy two cells of the visible suffix.
        return visible_cells(shown) >= 24 and expected.endswith(shown)
    # Claude's multiline paste capsule can wrap in a narrow pane. The caller
    # required an empty editor before sending the paste.
    capsule = observed.draft
    if observed.editor == 'claude' and '\n' in capsule:
        capsule = ' '.join(line.strip() for line in capsule.splitlines())
    if observed.editor != 'agy' and COLLAPSED.fullmatch(capsule):
        return True
    if observed.hermes:
        # A narrow pane can wrap anywhere in the native paste card's path.
        marker=HERMES_PASTE.fullmatch(shown)
        return bool(marker and int(marker[2])==text.count('\n')+1)
    if observed.dsh:
        marker=DSH_PASTE.fullmatch(' '.join(observed.draft.split()))
        if marker:
            preview=marker[3].removesuffix('…').removesuffix('...').rstrip()
            return (bool(preview) and ' '.join(text.split()).startswith(preview)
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


def metadata_command(pane, *, steer=False):
    fields = METADATA + '\t#{' + AGY_STEER_STATE + '}' if steer else METADATA
    return ['display-message','-p','-t',pane,fields]


def screen_command(pane):
    return ['capture-pane', '-e', '-p', '-t', pane]


def observed_key_command(pane, view, key, *, repeat=None):
    """Build a key command only when tmux can guard the observed effect."""
    confirms_picker = view.selected and key in ('C-m', 'Tab')
    if (confirms_picker or key in ('Up', 'Down')) and not view.has_output_generation:
        # Older tmux cannot guard a highlight-only redraw. In agy, arrows
        # and Tab do not execute a command; verify their effect before Enter.
        if not (_agy_guarded_completion(view) and (
                key in ('Up', 'Down') and _navigation_menu(view) is not None
                or key == 'Tab' and _agy_selected_slash(view))):
            return None
    args = ['send-keys', '-t', pane, *(['-N', str(repeat)] if repeat is not None else []), key]
    if view.key_state is None:
        return args
    # Format-mode if-shell checks the captured state inside the tmux server.
    # Literal input can still check the other fields on older tmux versions.
    return ['if-shell', '-F', '-t', pane, f'#{{==:{KEY_STATE},{view.key_state}}}',
            ' '.join(args), f'display-message -p {KEY_REFUSED}']


def agy_spinner_screen(lines, aligned, cursor, *, has_question_screen=_has_question_screen):
    """Normalize only the spinner immediately above the active composer.

    The aligned capture locates the composer; -J capture preserves real trailing
    spaces. Map the spinner by its ordinal among AGY_SPINNER lines in both
    captures and replace it with AGY_SPINNER_NORMALIZED. Leave other rows
    unchanged. Return no retry screen for approval chrome or an ambiguous
    composer frame. The question check must explicitly return False to retry.
    """
    def working(row):
        return bool(AGY_SPINNER_ROW.fullmatch(SGR.sub('', row).rstrip()))

    plain = [SGR.sub('', row).rstrip() for row in aligned]
    starts = [i for i in range(min(cursor + 1, len(plain)))
              if (i == 0 or BORDER.fullmatch(plain[i - 1].strip()))
              and (prompt := PROMPT.match(plain[i])) and prompt[2] == '>']
    # A pasted rule and prompt can look like a second composer. Neither its
    # apparent start nor a clipped prompt without its upper rule is reliable.
    if len(starts) != 1 or starts[0] == 0:
        return None
    start = starts[0]
    lower = next((row.strip() for row in plain[cursor + 1:] if row.strip()), None)
    if (lower != plain[start - 1].strip()
            or any(BORDER.fullmatch(row.strip()) for row in plain[start:cursor + 1])):
        return None
    chrome = '\n'.join([*plain[max(0, start - 7):start], *plain[cursor + 1:]])
    if has_question_screen(chrome) is not False:
        return None
    candidates = [i for i in range(max(0, start - 3), start) if working(aligned[i])]
    if len(candidates) != 1:
        return lines
    ordinal = sum(working(row) for row in aligned[:candidates[0]])
    exact = [i for i, row in enumerate(lines) if working(row)]
    if len(exact) != sum(working(row) for row in aligned) or ordinal >= len(exact):
        return lines
    result = list(lines)
    result[exact[ordinal]] = AGY_SPINNER_NORMALIZED
    return result


def capture(command,pane,*,verify=False):
    meta = metadata_command(pane)
    trailer = [';', *meta] if verify else []
    result=command(*meta,';',*screen_command(pane),*trailer)
    if result.returncode:
        return None
    metadata,separator,screen=result.stdout.partition('\n')
    if verify:
        screen, trailing_newline, current = screen.removesuffix('\n').rpartition('\n')
        if not trailing_newline or current != metadata:
            return None
        screen += trailing_newline
    return frame(metadata,screen.splitlines(),pane) if separator else None


def _notice_paste_digest(view, text):
    if view.editor in ('agy', 'codex', 'dsh') and NOTICE_HEADER.match(text):
        # Keep existing Codex and Antigravity receipts distinct from dsh.
        provider = '' if view.editor == 'codex' else f'{view.editor}\0'
        return hashlib.sha256(f'{provider}{view.process}\0{text}'.encode()).digest()
    return b''


def operator_paste_digest(view, text):
    """Name a cockpit paste in the pane lock without keeping its text."""
    return hashlib.sha256(f'operator\0{view.editor}\0{view.process}\0{text}'.encode()).digest()


def same_notice(view,text):
    """Compare an entire notice or a visible tail in a known, clipped editor."""
    if (view.editor not in ('claude','codex','dsh','hermes','agy')
            or view.waiting or view.selected or not view.draft
            or view.draft_continues
            or not NOTICE_HEADER.match(text)):
        return False
    if view.scrolled or view.dsh_clipped:
        remaining=text.rstrip()
        for line in reversed(view.draft.splitlines()):
            line=line.strip()
            if not remaining.endswith(line):
                return False
            remaining=remaining.removesuffix(line).rstrip()
        # The generic inbox hint is shared by many unrelated notifications.
        content_end=len(NOTICE_TRAILER.sub('',text.rstrip()))
        return bool(remaining and visible_cells(text[len(remaining):content_end])>=24)
    remaining=text
    for line in view.draft.splitlines():
        line=line.strip()
        if not remaining.startswith(line):
            return False
        remaining=remaining[len(line):].lstrip()
    return not remaining


def _discard_unsubmitted_slash(command, admit, pane, before, text):
    """Remove an owned slash draft whose full text and caret are still visible."""
    if not SLASH_NAME.fullmatch(text) or not admit():
        return
    view = capture(command, pane)
    if (view is None or view.identity != before.identity or view.editor != before.editor
            or view.draft != text or not view.command_ends_at_cursor or view.waiting
            or view.redrawing or view.running or view.scrolled or view.draft_continues
            or not view.allows_paste(text) or not admit()):
        return
    if command('send-keys', '-t', pane, *('BSpace',) * len(text)).returncode:
        return
    deadline = time.monotonic() + SUBMISSION_CLEAR_GRACE
    while time.monotonic() < deadline:
        view = capture(command, pane)
        if view is None or view.identity != before.identity or view.empty:
            return
        time.sleep(POLL)


def submit(command,admit,pane,text,*,deadline=None,on_wait=None,claim_handoff=None,discard_unsubmitted=False,
           prepare_mcp=False):
    """Watcher path. Refused means a prompt was never pasted."""
    end=time.monotonic()+TIMEOUT if deadline is None else deadline
    fd=None
    pasted=False

    def defer(status, reason):
        if on_wait is not None:
            on_wait(reason)
        return status

    def capture_input(*, verify=False):
        view = capture(command, pane, verify=verify)
        return confirm_wrapped_editor(view) if needs_wrapped_editor(view, text) else view

    def capture_draft(identity):
        view = capture_input()
        if view is None or view.identity != identity or not view.redrawing:
            return view
        redraw_deadline = min(end, time.monotonic() + REDRAW_GRACE)
        while time.monotonic() < redraw_deadline:
            time.sleep(POLL)
            view = capture_input()
            if view is not None and view.identity != identity:
                return view
            if view is not None and not view.redrawing:
                return capture_input() if admit() else None
        return view

    try:
        current=capture(command,pane)
        if current is None:
            return defer('refused', 'input_not_found')
        fd=try_lock(current)
        if fd is None:
            return defer('refused', 'pane_locked')
        if not admit():
            return defer('refused', 'pane_changed')
        before=capture_draft(current.identity)
        if not before or before.identity!=current.identity:
            return defer('refused', 'pane_changed')
        if before.mcp_preparing and not (prepare_mcp and text == '/mcp'):
            return defer('refused', 'antigravity_mcp_preparing')
        if before.draft is None:
            return defer('refused', 'input_not_found')
        if before.waiting:
            return defer('refused', 'editor_waiting')
        if before.bash_mode:
            # An empty shell editor accepts a paste, but the next terminal
            # Enter would run it as a command. Refuse before loading a buffer.
            return defer('refused', 'editor_shell_mode')
        resuming=not before.empty
        digest = _notice_paste_digest(before, text)

        def same_draft(view):
            if same_notice(view,text):
                return True
            # The capsule exposes only a count. A retry also needs the
            # digest saved under this pane's lock before our own paste.
            return (bool(digest) and view.editor == before.editor and _matches_paste_summary(view, text)
                    and os.pread(fd, len(digest)+1, 0) == digest)

        if resuming and not same_draft(before):
            return defer('refused', 'editor_not_empty')
        if not before.allows_paste(text):
            return defer('refused', 'paste_unavailable')
        if resuming and claim_handoff is not None and not claim_handoff(resuming=True):
            return defer('refused', 'pane_changed')
        name=None if resuming else 'orrery-submit-'+uuid.uuid4().hex
        pasted=resuming
        submit_key_attempted=False
        try:
            if name is not None:
                if command('load-buffer','-b',name,'-',input=text).returncode:
                    return defer('refused', 'load_buffer_failed')
                if time.monotonic()>=end:
                    return defer('refused', 'submission_deadline')
                if not admit():
                    return defer('refused', 'pane_changed')
                current=capture_draft(before.identity)
                if not current or current.identity!=before.identity:
                    return defer('refused', 'pane_changed')
                if current.mcp_preparing and not (prepare_mcp and text == '/mcp'):
                    return defer('refused', 'antigravity_mcp_preparing')
                if not current.empty or not current.allows_paste(text):
                    return defer('refused', 'editor_changed')
                if claim_handoff is not None and not claim_handoff(resuming=False):
                    return defer('unknown', 'prior_delivery_unconfirmed')
                if digest:
                    os.ftruncate(fd, 0)
                    os.pwrite(fd, digest, 0)
                pasted=True  # A timeout after the command starts cannot prove absence.
                if command('paste-buffer','-r','-p','-d','-b',name,'-t',pane).returncode:
                    return defer('unknown', 'paste_failed')
            previous=None
            problem=None
            navigated = None
            menu_wait = SlashMenuWait(text)
            def confirmed_draft(view):
                return (not resuming or same_draft(view)) and menu_wait.ready(view, picker_verified=navigated is not None)
            while time.monotonic()<end:
                view=capture_input()
                if not view or view.identity!=before.identity:return defer('unknown', 'pane_changed')
                if navigated is not None:
                    if not picker_generation_available(navigated, view):
                        return defer('unknown', 'completion_generation_unavailable')
                    if not picker_effect_matches(navigated, view):
                        return defer('unknown', 'completion_mismatch')
                problem=completion_problem(view,text)
                selection_key = picker_key(view, text, navigating=navigated is not None)
                choice = ((view.editor, view.draft, view.selected_command)
                          if confirmed_draft(view) or problem == 'completion-mismatch' or selection_key else None)
                if choice is not None and choice==previous:
                    if not admit():
                        return defer('unknown', 'pane_changed')
                    if time.monotonic()>=end:
                        return defer('unknown', 'submission_deadline')
                    prior_view = view
                    view=capture_input(verify=True)
                    if not view or view.identity!=before.identity:
                        return defer('unknown', 'pane_changed')
                    if navigated is not None:
                        if not picker_generation_available(navigated, view):
                            return defer('unknown', 'completion_generation_unavailable')
                        if not picker_effect_matches(navigated, view):
                            return defer('unknown', 'completion_mismatch')
                    confirmed = confirmed_draft(view)
                    if (view.editor, view.draft, view.selected_command) == choice:
                        if (view.selected and not view.has_output_generation
                                and (before.has_output_generation or prior_view.has_output_generation)):
                            return defer('unknown', 'completion_generation_unavailable')
                        if selection_key or mismatched_command(view, text):
                            key = picker_key(view, text, navigating=navigated is not None)
                            if (key is None or key != selection_key or view.editor != before.editor
                                    or key != 'C-m' and not slash_navigation_matches(prior_view, view)):
                                return defer('unknown', 'completion_mismatch')
                            if time.monotonic() >= end:
                                return defer('unknown', 'submission_deadline')
                            args = observed_key_command(pane, view, key)
                            if args is None:
                                return defer('unknown', 'completion_generation_unavailable')
                            result = command(*args)
                            if result.returncode:
                                return defer('unknown', 'completion_navigation_failed')
                            if result.stdout.strip() == KEY_REFUSED:
                                return defer('unknown', 'screen_changed_before_key')
                            time.sleep(POLL)
                            if time.monotonic() >= end:
                                return defer('unknown', 'submission_deadline')
                            if not admit():
                                return defer('unknown', 'pane_changed')
                            navigated = capture_input(verify=True)
                            if navigated is None or navigated.identity != before.identity:
                                return defer('unknown', 'pane_changed')
                            if not picker_generation_available(view, navigated):
                                return defer('unknown', 'completion_generation_unavailable')
                            if not picker_effect_matches(view, navigated, key):
                                return defer('unknown', 'completion_mismatch')
                            previous = None
                            continue
                        if confirmed and time.monotonic()<end:
                            key = 'Tab' if view.codex_queue_hint else 'C-m'
                            args = observed_key_command(pane, view, key)
                            if args is None:
                                return defer('unknown', 'completion_generation_unavailable')
                            submit_key_attempted=True
                            result = command(*args)
                            if result.returncode:
                                return defer('unknown', 'enter_failed')
                            if result.stdout.strip() == KEY_REFUSED:
                                return defer('unknown', 'screen_changed_before_key')
                            entered_from = view
                            break
                previous=choice
                time.sleep(POLL)
            else:
                reason = 'completion_unverified' if problem=='completion-unverified' else 'draft_not_confirmed'
                return defer('unknown', reason)
            confirmation = SubmissionConfirmation(entered_from, text)
            while time.monotonic()<end:
                view=capture(command,pane)
                if not view or view.identity!=before.identity:return defer('unknown', 'pane_changed')
                if confirmation.accepted(view):
                    if digest:
                        os.ftruncate(fd, 0)
                    return 'accepted'
                time.sleep(POLL)
            return defer('unknown', 'enter_not_confirmed')
        finally:
            if name is not None:
                if discard_unsubmitted and pasted and not submit_key_attempted:
                    try:
                        _discard_unsubmitted_slash(command, admit, pane, before, text)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired):
                        pass
                try:command('delete-buffer','-b',name)
                except (OSError,RuntimeError,subprocess.TimeoutExpired):pass
    except (OSError,RuntimeError,subprocess.TimeoutExpired):
        return defer('unknown' if pasted else 'refused', 'terminal_unavailable')
    finally:
        if fd is not None:os.close(fd)

