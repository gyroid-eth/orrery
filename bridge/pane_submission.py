"""Cockpit pane submission policies and tmux protocol.

The sibling core is vendored from ORRERY Telemetry. Update it with
scripts/sync_pane_submission_core.py and keep Cockpit-specific decisions here.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import re
import stat
import sys
import time
import uuid
from dataclasses import dataclass, replace
from unicodedata import category, east_asian_width


def _load_core():
    # runpy does not add this directory to sys.path. Key the module by its
    # physical path so an installed copy and a checkout cannot shadow each other.
    path = Path(__file__).resolve().with_name('pane_submission_core.py').resolve()
    if not path.is_file():
        raise ImportError(f'Missing pane submission core at {path}')
    name = '_orrery_pane_submission_core_' + hashlib.sha256(os.fsencode(path)).hexdigest()
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f'Cannot load pane submission core from {path}')
    module = importlib.util.module_from_spec(spec)
    # Dataclasses resolve postponed annotations through the defining module.
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException as exc:
        sys.modules.pop(name, None)
        if isinstance(exc, FileNotFoundError) and not path.is_file():
            raise ImportError(f'Missing pane submission core at {path}') from exc
        raise
    return module


_core = _load_core()
_DEFAULT = object()


def __getattr__(name):
    # Preserve access for callers patching subprocess.run without importing
    # its optional POSIX dependencies just to parse a capture.
    if name == 'subprocess':
        import subprocess
        return subprocess
    raise AttributeError(name)


# Preserve the names used by Cockpit callers and standalone runpy loads.
MCP_PREPARING = _core.MCP_PREPARING
AGY_STEER_STATE = '@orrery-agy-steer-state'
MCP_PREPARATION_WAIT = _core.MCP_PREPARATION_WAIT
KEY_STATE = ('#{pane_output_generation}:#{pid}:#{pane_id}:#{session_id}:#{window_id}:#{pane_pid}:#{cursor_y}:#{cursor_x}'
             ':#{pane_width}:#{pane_height}:#{pane_in_mode}:#{pane_dead}:#{alternate_on}')
KEY_STATE_VALUE = re.compile(r'[0-9]*:[0-9]+:%[0-9]+:\$[0-9]+:@[0-9]+(?::[0-9]+){6}:[01]:[01]')
KEY_REFUSED = _core.KEY_REFUSED
METADATA = ('#{socket_path}\t#{pid}\t#{pane_id}\t#{pane_pid}\t#{cursor_y}\t#{pane_in_mode}'
            '\t#{cursor_x}\t#{bracket_paste_flag}\t#{pane_current_command}'
            '\t#{' + MCP_PREPARING + '}\t' + KEY_STATE)
POLL = _core.POLL
TIMEOUT = _core.TIMEOUT
REDRAW_GRACE = _core.REDRAW_GRACE
SLASH_MENU_WAIT = _core.SLASH_MENU_WAIT
SLASH_MAX_STEPS = _core.SLASH_MAX_STEPS
SUBMISSION_CLEAR_GRACE = _core.SUBMISSION_CLEAR_GRACE
SHELLS = _core.SHELLS
CONTROL_BYTES = _core.CONTROL_BYTES
MULTILINE_CONTROLS = _core.MULTILINE_CONTROLS
EDITOR_EXECUTABLES = _core.EDITOR_EXECUTABLES
PROMPT = re.compile(r'^(\s*(?:(?:[⌸│☤]|[\w.-]+)\s+)?)([❯›»>⌘☤!])(?:[ \u00a0]+|$)(.*)')
BORDER = _core.BORDER
CLAUDE_NAMED_BORDER = _core.CLAUDE_NAMED_BORDER
CLAUDE_SCROLLED_BORDER = _core.CLAUDE_SCROLLED_BORDER
SGR = _core.SGR
OSC8 = _core.OSC8
DIM = _core.DIM
CLAUDE_QUEUE_HINT = _core.CLAUDE_QUEUE_HINT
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
CLAUDE_SUGGESTION = _core.CLAUDE_SUGGESTION
CLAUDE_CURSOR_HINT = re.compile(
    r'[ \u00a0]*\x1b\[7m[^\s\x1b]\x1b\[0;2m[^\x1b]+'
    r'(?:\x1b\[0m +\x1b\[2m[^\x1b]+)*(?:\x1b\[0m)?[ \t]*')
CLAUDE_ARGUMENT_HINT = _core.CLAUDE_ARGUMENT_HINT
COLLAPSED = _core.COLLAPSED
HERMES_PASTE = _core.HERMES_PASTE
HERMES_HINT = _core.HERMES_HINT
HERMES_STATUS = _core.HERMES_STATUS
HERMES_FLAT_STATUS = _core.HERMES_FLAT_STATUS
HERMES_MENU_TOP = _core.HERMES_MENU_TOP
HERMES_MENU_BOTTOM = _core.HERMES_MENU_BOTTOM
HERMES_BOX_ROW = _core.HERMES_BOX_ROW
HERMES_EDITOR_ROWS = _core.HERMES_EDITOR_ROWS
ITALIC_CHANGE = _core.ITALIC_CHANGE
HERMES_TOOL_PROGRESS = _core.HERMES_TOOL_PROGRESS
HERMES_GHOST = re.compile(r'\x1b\[38;5;241m[^\x1b]+(?:\x1b\[39m)?[ \t]*$')
HERMES_MENU_STYLING = _core.HERMES_MENU_STYLING
PASTING = _core.PASTING
AGY_MODE = _core.AGY_MODE
AGY_MODE_ONLY = _core.AGY_MODE_ONLY
AGY_MODEL_FOOTER = _core.AGY_MODEL_FOOTER
AGY_SCROLL_MARKER = re.compile(
    rf'(?:{SGR.pattern}|[ \t])*\x1b\[90m↑ ([1-9]\d*) more lines?(?:{SGR.pattern})*[ \t]*')
AGY_PASTE = _core.AGY_PASTE
AGY_PLACEHOLDER = _core.AGY_PLACEHOLDER
DSH_PLACEHOLDER = _core.DSH_PLACEHOLDER
DSH_COMPACT_WELCOME_PROMPT = _core.DSH_COMPACT_WELCOME_PROMPT
DSH_PASTE = re.compile(r'▸ (\d+) lines?・(\d+) chars?・(.+?)・hover to peek')
DSH_PASTE_COUNTS = re.compile(r'▸ ([1-9][0-9]{0,8}) lines?・([1-9][0-9]{0,8}) chars?・hover to peek')
DSH_PASTE_STYLE = _core.DSH_PASTE_STYLE
SLASH_NAME = _core.SLASH_NAME
CODEX_SKILL_NAME = _core.CODEX_SKILL_NAME
CODEX_SKILL_TOKEN = _core.CODEX_SKILL_TOKEN
CODEX_SKILL_ROW = _core.CODEX_SKILL_ROW
CODEX_INSERT_HINTS = _core.CODEX_INSERT_HINTS
SENSITIVE_SLASH_COMMANDS = _core.SENSITIVE_SLASH_COMMANDS
SLASH_OPTION = _core.SLASH_OPTION
CLAUDE_SLASH_SELECTION = _core.CLAUDE_SLASH_SELECTION
CODEX_SLASH_SELECTION = _core.CODEX_SLASH_SELECTION
SLASH_CONTINUATION = _core.SLASH_CONTINUATION
REVERSE_VIDEO = _core.REVERSE_VIDEO
CODEX_PICKER_BACKGROUND = _core.CODEX_PICKER_BACKGROUND
DSH_COMMAND_MENU = _core.DSH_COMMAND_MENU
DSH_COMMAND_ROW = _core.DSH_COMMAND_ROW
HERMES_BOX_COMMAND = _core.HERMES_BOX_COMMAND
AGY_COMMAND_ROW = _core.AGY_COMMAND_ROW
AGY_COMMAND_HELP = _core.AGY_COMMAND_HELP
AGY_COMMAND_MORE = _core.AGY_COMMAND_MORE
AGY_ARGUMENT_HINT = _core.AGY_ARGUMENT_HINT
AGY_WORKING = _core.AGY_WORKING
# The spinner row names the current step: a fixed label, the running tool, or
# the model's thought title cut at the pane width. After the first second of a
# step, agy appends the elapsed time.
AGY_SPINNER = _core.AGY_SPINNER
# Normalization requires agy's actual column-0 layout (1-2 spaces after the
# braille glyph) so indented transcript or arbitrary braille lines stay literal.
AGY_SPINNER_ROW = _core.AGY_SPINNER_ROW
AGY_SPINNER_NORMALIZED = _core.AGY_SPINNER_NORMALIZED
AGY_TOOL_RUNNING = _core.AGY_TOOL_RUNNING
CODEX_WORK_LABEL = r'[^\s()\n·•][^()\n·•]{0,159}'
CODEX_WORK_CLOCK = r'\((?:\d{1,16}h )?(?:[0-5]?\dm )?[0-5]?\ds • esc to interrupt\)'
CODEX_PASTE = _core.CODEX_PASTE
CODEX_PASTE_STYLE = _core.CODEX_PASTE_STYLE
CODEX_QUEUE_HINT = _core.CODEX_QUEUE_HINT
CODEX_INTERRUPT_FOOTER = re.compile(
    r'(?:← for agents|tab to queue message) · esc to interrupt'
    r'(?: +⚠ [1-9]\d*(?: warnings? · f2 to view| · f2))?')
CODEX_WORKING = re.compile(
    r'^[•◦] (?P<label>' + CODEX_WORK_LABEL + ') ' + CODEX_WORK_CLOCK
    + r'(?: · [1-9]\d* background terminals? running'
    r'(?: · /ps to(?:…| (?:view(?: · /stop to close)?|(?:v(?:i(?:e(?:w)?)?)?)?…)))?)?$')
# Any label, wherever the row is above the editor: "Working", a reasoning heading,
# "Reconnecting... 3/5", an MCP server list.
CODEX_STATUS_ROW = _core.CODEX_STATUS_ROW
CODEX_DIM_CLOCK = _core.CODEX_DIM_CLOCK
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
CODEX_CONTEXT_FOOTER = _core.CODEX_CONTEXT_FOOTER
CODEX_EFFORT_FOOTER = _core.CODEX_EFFORT_FOOTER
# Codex marks the viewport edge with a dim arrow, even flush against the text.
CODEX_SCROLL_ARROW = _core.CODEX_SCROLL_ARROW
NOTICE_TRAILER = re.compile(
    r'\s*(?:\.{3}\s+)?(?:'
    r'(?:Fetch inbox|Call the ORRERY Mail fetch_inbox tool) to read the rest\.'
    r'|Please call (?:fetch_inbox|the ORRERY Mail fetch_inbox tool) to read it\.)$')
NOTICE_HEADER = re.compile(r'\AORRERY Mail notification: message (?:#[0-9]+ )?from ')


_row_width = _core._row_width
_slash_view = _core._slash_view
_hermes_compact_hint = _core._hermes_compact_hint
bare_slash = _core.bare_slash
_bare_codex_skill = _core._bare_codex_skill
_sensitive_slash_prefix = _core._sensitive_slash_prefix
accepted_after_enter = _core.accepted_after_enter
completion_problem = _core.completion_problem
mismatched_command = _core.mismatched_command
visible_cells = _core.visible_cells
try_lock = _core.try_lock
screen_command = _core.screen_command


@dataclass(frozen=True)
class SlashMenu:
    present: bool
    selected_command: str | None = None
    candidates: tuple[str, ...] = ()
    selected_index: int | None = None
    screen: tuple[str, ...] = ()
    inserts_skill: bool = False


def _cockpit_menu(menu):
    # The extra completeness proof belongs to Telemetry's exit policy.
    return SlashMenu(menu.present, menu.selected_command, menu.candidates, menu.selected_index,
                     menu.screen, menu.inserts_skill)


def _candidate_menu(candidates, selected, screen, *, inserts_skill=False):
    return _cockpit_menu(_core._candidate_menu(candidates, selected, screen, inserts_skill=inserts_skill))


@dataclass(frozen=True)
class Frame(_core.FrameProperties):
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
    # Narrow dsh cards show only counts. DraftReceipt also accepts cards
    # with a preview from other adapters.
    dsh_paste_preview: str | None = None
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
    queue_rows: tuple[str, ...] = ()
    turn_marker: str = ""
    turn_seconds: int | None = None
    steer_wrap_rows: tuple[str, ...] = ()
    # Rows of a scrolled Antigravity draft: those hidden above and those shown.
    draft_rows: int | None = None
    agy_queued_spinner: bool = False
    # On older tmux only the live control connection can attest to a stable read.
    steer_revision: tuple[int, int] | None = None

    @property
    def steer_observed(self):
        return self.has_output_generation or self.steer_revision is not None


def plain_steer_text(text):
    return (isinstance(text, str) and bool(text) and text == text.strip()
            and not text.startswith(('/', '!', '$', '>'))
            and not any(category(char) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for char in text)
            and len(text.encode('utf-8')) <= 4096)


def composed_steer_text(text):
    """The final wire prompt, never a shell command or a sequence of keys."""
    return (isinstance(text, str) and bool(text.strip())
            and not text.lstrip().startswith(('/', '!', '$', '>'))
            and not any(ch != '\n' and category(ch) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for ch in text)
            and len(text.encode('utf-8')) <= 4096)


def _codex_queued_prompt(above, *, group=False):
    header = '• Queued follow-up inputs'
    item = '  ↳ '
    hints = ('    ⇧← edit last queued message', '    shift+← edit last queued message')
    rows = [row.rstrip(' ') for row in above]
    while rows and (not rows[-1] or BORDER.fullmatch(rows[-1])):
        rows.pop()
    # After Enter, Codex can show the promoted item in a second group
    # below the remaining queue. Never count it as another queued input.
    delivered = '• Messages to be submitted after next tool call (press esc to interrupt and send immediately)'
    if group and delivered in rows:
        split = rows.index(delivered)
        if split + 1 < len(rows) and all(r.startswith(item) for r in rows[split+1:]):
            rows = rows[:split]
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
    if group:
        result = []
        for row in entries:
            if row.startswith(item):
                result.append(row[len(item):])
            else:
                result[-1] += '\n' + row[4:]
        return tuple(result)
    last = entries[-1]
    text = last[len(item):]
    if entries.count(last) == 1 and not text.endswith(('…', '...')):
        return text
    return None


def queued_prompt(editor, above, tail, *, group=False):
    """Return a fully visible native queue tail with an unambiguous key."""
    if editor == 'codex':
        return _codex_queued_prompt(above, group=group)
    rows = [row.strip() for row in above if row.strip()]
    if editor == 'agy':
        hint = ' (alt+m to send immediately)'
        framed = rows and BORDER.fullmatch(rows[-1])
        if framed:
            rows.pop()
        # 1.6.4 shows the Alt+M hint on the item but only the mode below.
        mode_footer = (framed and len(tail) >= 2 and BORDER.fullmatch(tail[0]) and AGY_MODE.match(tail[1]))
        if len(rows) > 2 and rows[-2].startswith('└ Tip: '):
            rows.pop(-2)
        if (len(rows) > 1 and AGY_SPINNER.fullmatch(rows[-2])
                and rows[-1].startswith('▸ ') and rows[-1][-len(hint):].casefold() == hint
                and (mode_footer or any(row.casefold().startswith(CLAUDE_QUEUE_HINT.casefold()) for row in tail[1:]))):
            text = rows[-1][2:-len(hint)].rstrip()
            if group:
                return (text,)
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
    items = []
    for index in range(start + 1, len(rows)):
        if rows[index].startswith('↳ '):
            items.append(rows[index])
            continue
        if rows[index] == hint or ' '.join(rows[index:index + 2]) == hint:
            if len(items) == 1:
                text = items[-1][2:]
                if group:
                    return (text,)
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
    image = _image_for_match(view.process, root['executable'])
    executable = Path(image).name.lower()
    if root['group'] == root['foreground'] and (
            _steer_agy_process(root, allow_unlinked_agy=allow_unlinked) if native_agy else
            _editor_process(view.editor, view.process, executable, image)):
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
    import subprocess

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
    if '\r' in text:
        return False
    return '\n'.join(view.steer_wrap_rows) == text


def codex_draft_footer(lines):
    footer = next((_core.SGR.sub('', line).strip() for line in reversed(lines) if line.strip()), '')
    return footer.startswith(CODEX_QUEUE_HINT) and CODEX_INTERRUPT_FOOTER.fullmatch(footer) is not None


def rendered_steer(view, text, lines, *, voice=False):
    """Check application-painted rows against one acknowledged single-line paste."""
    if (view is None or not view.steer_editor
            or not (view.editor in ('claude', 'hermes', 'codex', 'agy') or voice and view.editor == 'dsh')
            or not view.steer_observed or not text or '\n' in text or '\r' in text):
        return view
    rows = view.steer_wrap_rows
    if len(rows) < 2 or not all(rows):
        return view
    if view.editor == 'codex' and not codex_draft_footer(lines):
        return view
    # TUI line breaks can leave several unused cells before a wide glyph.
    # Match every character, allowing only one dropped separator at a break.
    offset = 0
    for i, row in enumerate(rows):
        if i and text.startswith(' ' + row, offset):
            offset += 1
        if not text.startswith(row, offset):
            return view
        offset += len(row)
    if offset != len(text):
        return view
    return replace(view, steer_wrap_rows=(text,), steer_draft_visible=True)


def verified_wrap(view, lines, joined, cursor):
    """Only tmux's joined capture can attest to a physical soft wrap."""
    rows = view.steer_wrap_rows
    start = cursor + 1 - len(rows)
    if not view.has_output_generation or start < 0 or len(rows) < 2:
        return view
    width = int(view.key_state.split(':')[8])
    screen = [_core.SGR.sub('', line) for line in lines]
    # Do not guess missing separators, indentation or omitted cells.
    if any(_row_width(line) != width for line in screen[start:cursor]):
        return view
    combined = ''.join(screen[start:cursor + 1])
    if not rows[0] or not screen[start].endswith(rows[0]):
        return view
    if [line.rstrip(' ') for line in joined] != screen[:start] + [combined] + screen[cursor+1:]:
        return view
    wire = rows[0] + ''.join(screen[start + 1:cursor + 1])
    return replace(view, steer_wrap_rows=(wire,), steer_draft_visible=True)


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
    return columns > 0 and sum(max(1, (_row_width(line) + columns - 1) // columns)
                               for line in text.split('\n')) <= visible_rows


def steer_unavailable(view, process, draft):
    """Name the one condition that blocks a safe current-turn key, if any."""
    if view is None:
        return 'pane-missing'
    if view.editor is None:
        return 'editor-hidden'
    if view.editor == 'agy' and AGY_STEER_UNSUPPORTED.fullmatch(view.agy_steer_state):
        return 'agy-version'
    if view.editor == 'agy' and view.agy_steer_state == 'v1:reopen':
        return 'agy-reopen'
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
    if view.bracketed is False or '\n' in draft and view.bracketed is not True:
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


_process_columns = _core.process_columns
_process_argv = _core.process_argv
_image_for_match = _core.image_for_match
_editor_has_terminal_input = _core.editor_has_terminal_input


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


def _darwin_foreground_children(root, observer, *, allow_unlinked_agy=False, strict=False):
    pending = [root['pid']]
    visited = set(pending)
    matches = []
    process_kwargs = {'allow_unlinked_agy': True} if allow_unlinked_agy else {}
    try:
        while pending:
            parent = pending.pop()
            for pid in _darwin_child_pids(parent):
                if pid in visited:
                    continue
                visited.add(pid)
                child = observer.process(pid, terminal=True, **process_kwargs)
                if not child or child['ppid'] != parent or child['uid'] != root['uid']:
                    if strict:
                        return ()
                    continue
                pending.append(pid)
                if child['tty'] != root['tty'] or child['group'] != root['foreground'] or child['foreground'] != root['foreground']:
                    continue
                matches.append(child)
    except OSError:
        return ()
    return matches


def _darwin_foreground_editors(root, editor, observer, *, allow_unlinked_agy=False):
    for child in _darwin_foreground_children(root, observer, allow_unlinked_agy=allow_unlinked_agy and editor == 'agy'):
        path = child['executable']
        if (_steer_agy_process(child, allow_unlinked_agy=allow_unlinked_agy) if editor == 'agy' else
                _editor_process(editor, child['pid'], Path(path).name.lower(), path)):
            yield child['pid']


def _native_agy(path, comm=''):
    name = Path(path).name.lower()
    return (name in {'agy', 'agy.exe'}
            or (comm == 'agy' and re.fullmatch(r'agy\.[0-9]+\.old', name) is not None))


def _steer_agy_process(entry, *, allow_unlinked_agy=False):
    if _native_agy(_image_for_match(entry['pid'], entry['executable']), entry.get('comm')):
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
    def claude_version_match(target_pid, version):
        # A version-named binary is Claude only when the kernel path proves it
        # came from Claude's own versions directory. argv[0] is not proof:
        # this result decides whether keys go to the pane.
        image = executable_path or _core.image_for_match(target_pid, _process_executable(target_pid))
        return _claude_version_path(image, version)
    return _core.editor_process(editor, pid, executable, claude_version_match=claude_version_match)


def _foreground_editors(pane_pid, editor, *, terminal=None, native_agy=False):
    for pid, tty, executable in _core.foreground_group_candidates(pane_pid, terminal=terminal):
        # Steer requires native Antigravity. Classify each candidate using
        # proc_pidpath on macOS or /proc/<pid>/exe on Linux and WSL.
        is_editor = (_native_agy(_core.image_for_match(pid, _process_executable(pid)), executable) if native_agy else
                     _editor_process(editor, pid, executable))
        if is_editor and _core.editor_has_terminal_input(pid, tty):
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


def _approval_image(harness, child):
    """Match the kernel image and the interpreter entry point."""
    name = Path(child['executable']).name
    if harness == 'codex':
        return re.fullmatch(r'codex(?:-(?:aarch64|x86_64)-[\w-]+)?', name) is not None
    if name == harness:
        return True
    if harness == 'dsh':
        if name != 'node':
            return False
    elif not re.fullmatch(r'[Pp]ython(?:[0-9]+(?:\.[0-9]+)*)?', name):
        return False
    if sys.platform == 'darwin':
        from backend_lifecycle import _darwin_argv
        try:
            argv = _darwin_argv(child['pid'])
        except OSError:
            return None
    else:
        argv = _process_argv(child['pid'])
    if not argv:
        return None
    if harness == 'dsh':
        # Bind the exact Node entry point, not just the executable.
        return argv[1] if len(argv) > 1 and argv[1].endswith('/node_modules/@deepseek-ai/dsh/lib/bin.js') else False
    return (argv[1:3] in (['-m', 'hermes_cli'], ['-m', 'hermes_cli.main'])
            or len(argv) > 1 and (argv[1] == 'hermes' or argv[1].endswith(('/hermes', '/hermes_cli/main.py'))))


def wrapped_approval_identity(harness, pane_pid, pane_tty):
    """Bind the unique foreground editor to its shell and terminal."""
    if harness == 'claude':
        return wrapped_claude_identity(pane_pid, pane_tty)
    if harness not in ('hermes', 'codex', 'dsh'):
        return None
    if not pane_tty.startswith('/dev/') or sys.platform not in ('linux', 'darwin'):
        return None
    observer = _process_observer()
    shell = observer.process(pane_pid, terminal=True)
    if not shell or shell['comm'] not in SHELLS or shell['uid'] != os.getuid() or shell['foreground'] <= 0:
        return None
    if sys.platform == 'darwin':
        candidates = _darwin_foreground_children(shell, observer, strict=True)
    else:
        pids = _core.foreground_group_candidates(pane_pid, terminal=pane_tty.removeprefix('/dev/'))
        candidates = (observer.process(pid, terminal=True) for pid, _, _ in pids)
    matches = []
    for entry in candidates:
        if not entry or not entry['executable']:
            return None
        match = _approval_image(harness, entry)
        if match is None:
            return None
        if match:
            matches.append((entry, match))
    if len(matches) != 1:
        return None
    child, image = matches[0]
    identity = (pane_pid, pane_tty, shell['birth'], child['pid'], child['birth'])
    proof = _wrapped_foreground(identity)
    if proof and proof[0] == shell and proof[1] == child:
        bound = (*identity, child['executable'], child['group'], tuple(proof[2]))
        return (*bound, image) if harness == 'dsh' else bound
    return None


def wrapped_dsh_foreground(identity):
    """Verify the pinned editor at the first byte without a process-table scan."""
    proof = _wrapped_foreground(identity[:5])
    if not proof:
        return False
    _, child, ancestors = proof
    return (child['executable'], child['group'], tuple(ancestors), _approval_image('dsh', child)) == identity[5:]


def wrapped_claude_foreground(identity):
    return _wrapped_foreground(identity)


def _wrapped_foreground(identity):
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
            or not _core.editor_has_terminal_input(child_pid, pane_tty.removeprefix('/dev/'))):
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


_agy_running = _core.agy_running


def _agy_queued_spinner(plain, start):
    """Recognize only spinner, optional Tip, contiguous queue, upper rule."""
    i = start - 2
    while i >= 0 and plain[i].lstrip().startswith('▸ '):
        i -= 1
    if i == start - 2:
        return None
    if i >= 0 and plain[i].lstrip().startswith('└ Tip: '):
        i -= 1
    if i >= 0 and _core.spinner_index(plain, i + 1) == i:
        return i
    return None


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


def _wrapped_steer_rows(editor, shown, body, column, prompt_width, pane_width):
    # Continuation indentation belongs to the editor, not the draft. Hermes
    # instead uses the full row after the first line of the prompt.
    indent = ' ' * (prompt_width if editor == 'dsh' else 0 if editor == 'hermes' else 2)
    if any(row and not row.startswith(indent) for row in body[1:]):
        return ()
    rows = [shown, *(row[len(indent):] for row in body[1:])]
    padding = column - len(indent) - _row_width(rows[-1])
    if padding < 0 or padding > pane_width:
        return ()
    # capture-pane strips trailing spaces. Only the cursor row has
    # independent evidence for their exact width.
    rows[-1] += ' ' * padding
    return tuple(rows)


def _make_frame(*args, command_menu=None, **kwargs):
    if command_menu is not None:
        command_menu = _cockpit_menu(command_menu)
    return Frame(*args, command_menu=command_menu, **kwargs)


class _CockpitParser(_core.ScreenParser):
    prompt = PROMPT
    hermes_ghost = HERMES_GHOST
    agy_scroll_marker = AGY_SCROLL_MARKER

    def __init__(self, *, steer, pane_width, agy_completion, steer_question_blocked):
        super().__init__(_make_frame, normalize_agy_spinner=True, steer=steer, agy_completion=agy_completion)
        self.pane_width = pane_width
        self.steer_question_blocked = steer_question_blocked

    def claude_hint(self, styled, draft, at_prompt):
        # Claude can truncate the queue hint or style its first cell as the caret.
        body = styled.partition('❯')[2]
        queue_hint = (draft == CLAUDE_QUEUE_HINT or
                      len(draft) > 1 and draft.endswith('…') and CLAUDE_QUEUE_HINT.startswith(draft[:-1]))
        return ('\x1b[3m' in styled or (queue_hint and DIM.search(styled))
                or CLAUDE_SUGGESTION.match(body) or (at_prompt and CLAUDE_CURSOR_HINT.fullmatch(body)))

    def dsh_paste_card(self, lines, plain, start, cursor, column, prefix, draft):
        # In narrow dsh the styled counts occupy the row above the empty caret.
        if cursor == start + 2 and not plain[cursor].strip() and DSH_PASTE_STYLE.search(lines[start + 1]):
            return DSH_PASTE_COUNTS.fullmatch(draft)
        return None

    def frame_fields(self, composer):
        lines, plain, start = composer.lines, composer.plain, composer.start
        editor, draft, tail = composer.editor, composer.draft, composer.tail
        above, body, match = composer.above, composer.body, composer.prompt
        steer, pane_width = self.steer, self.pane_width
        prefix, glyph, first = match.groups()
        cursor, column = composer.cursor, composer.column
        activity = plain[max(0, start - 16):start]
        running = (
            (composer.flat_busy and not steer)
            or (composer.hermes_busy and self._hermes_running(lines, plain, start, steer=steer))
            or (editor == 'claude' and _claude_running(
                lines, plain, start, tail, pasted_draft=bool(steer and composer.framed and draft), pane_width=pane_width))
            or (editor == 'codex' and _codex_running(activity, lines[max(0, start - 16):start], steer=steer))
            or (steer and editor == 'codex' and composer.framed and bool(tail)
                and tail[-1].startswith(CODEX_QUEUE_HINT if draft else '← for agents')
                and CODEX_INTERRUPT_FOOTER.fullmatch(tail[-1]) is not None)
            or (editor == 'dsh' and 'esc to interrupt' in tail[1:])
            or (editor == 'agy' and _agy_running(above, tail, menu=composer.menu))
        )
        steer_editor = steer_draft_visible = native_queue_ready = False
        steer_wrap_rows = ()
        pending_prompt = None
        pending_rows = ()
        if steer and editor:
            chrome = '\n'.join([*above, *tail])
            blocked = (self.steer_question_blocked is None or self.steer_question_blocked(chrome) is not False
                       or STEER_OVERLAY.search(chrome)
                       or (editor == 'dsh' and any(DSH_COMMAND_MENU.fullmatch(_core._box_edge(row)) for row in above)))
            if editor == 'codex':
                blocked = blocked or any(re.search(r'\b(?:plan mode|plan generation)\b', row, re.I)
                                         for row in [*activity, *tail])
            queue_frame = composer.framed or (editor == 'codex' and composer.footer)
            native_queue_ready = editor in QUEUE_PROMOTE_KEYS and not blocked and queue_frame
            if native_queue_ready:
                pending_prompt = queued_prompt(editor, activity, tail)
                pending_rows = queued_prompt(editor, activity, tail, group=True) or ()
            if editor == 'codex':
                blocked = blocked or any('queued follow-up inputs' in row.lower() for row in [*activity, *tail])
            if editor == 'agy':
                blocked = blocked or any(re.search(r'\bqueued\b', row, re.I) for row in [*above, *tail])
            # Verify the complete draft ending at the live caret. Steer does
            # not accept a paste summary or clipped text.
            shown = body[0] if editor == 'dsh' else first
            prompt_width = _row_width(prefix + glyph) + 1
            # The ordinary parser strips draft whitespace and consumes the
            # prompt separator greedily. Keep indentation on the wire path.
            if draft:
                shown = ' ' * max(0, match.start(3) - match.end(2) - 1) + shown
            expected_caret = prompt_width + (_row_width(shown) if draft else 0)
            if draft and cursor == start and expected_caret < column <= pane_width:
                shown += ' ' * (column - expected_caret)
                expected_caret = column
            steer_draft_visible = cursor == start and column == expected_caret
            if steer_draft_visible and draft and shown != draft:
                steer_wrap_rows = (shown,)
            steer_editor = not blocked and (queue_frame or composer.compact_hermes)
            if start < cursor and (steer_editor or native_queue_ready) and not (composer.scrolled or composer.more_below or composer.dsh_clipped):
                steer_wrap_rows = _wrapped_steer_rows(editor, shown, body, column, prompt_width, pane_width)
                # Only a short row with room for the next word proves a
                # hard break. At the margin a TUI can paint either layout.
                steer_draft_visible = bool(steer_wrap_rows) and all(
                    not left or
                    _row_width(plain[start + i]) + 1 + _row_width(right.split(' ', 1)[0]) < pane_width
                    for i, (left, right) in enumerate(zip(steer_wrap_rows, steer_wrap_rows[1:])))
        # The visible Codex turn clock also catches a restart with the same prompt.
        elapsed = None
        if steer and running and editor == 'codex':
            clock = next((r for r in reversed(activity) if CODEX_WORKING.fullmatch(r.rstrip())), '')
            if clock:
                elapsed = sum(int(n) * {'h':3600, 'm':60, 's':1}[unit]
                              for n, unit in re.findall(r'(\d+)([hms])', clock.rsplit('(', 1)[1]))
        # agy counts hidden rows separately from the visible rows through the caret.
        draft_rows = int(composer.scroll_marker[1]) + len(body) if composer.scroll_marker else None
        return dict(running=running, bash_mode=glyph == '!', steer_editor=bool(steer_editor),
                    agy_queued_spinner=editor == 'agy' and _agy_queued_spinner(plain, start) is not None,
                    steer_draft_visible=steer_draft_visible, native_queue_ready=bool(native_queue_ready),
                    queue_rows=pending_rows, turn_seconds=elapsed, turn_marker=next((r for r in reversed(plain[:start])
                        if r.startswith(('› ', '❯ ', '> '))), ''),
                    queued_prompt=pending_prompt, steer_wrap_rows=steer_wrap_rows, draft_rows=draft_rows)


def _menu_picker(picker):
    def pick(*args, **kwargs):
        return _cockpit_menu(picker(*args, **kwargs))
    return pick


# These public picker functions do not need a live editor or question check.
_parser = _CockpitParser(steer=False, pane_width=0, agy_completion=False, steer_question_blocked=None)
SLASH_PICKERS = {name: _menu_picker(pick) for name, pick in _parser.slash_pickers.items()}
_claude_slash_menu = SLASH_PICKERS['claude']
_codex_slash_menu = SLASH_PICKERS['codex']
_dsh_slash_menu = SLASH_PICKERS['dsh']
_hermes_slash_menu = SLASH_PICKERS['hermes']
_agy_slash_menu = SLASH_PICKERS['agy']
_slash_selection = _menu_picker(_core._slash_selection)
_codex_skill_menu = _menu_picker(_core._codex_skill_menu)
_hermes_top_menu = _menu_picker(_core._hermes_top_menu)
_hermes_status_before_rule = _parser._hermes_status_before_rule
_hermes_scrolled_draft = _parser._hermes_scrolled_draft
_hermes_running = _parser._hermes_running


def frame(metadata, lines, pane, *, steer=False, steer_question_blocked=_DEFAULT):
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
           steer_question_blocked=_DEFAULT):
    if steer_question_blocked is _DEFAULT:
        steer_question_blocked = _steer_question_blocked
    parser = _CockpitParser(steer=steer, pane_width=pane_width, agy_completion=agy_completion,
                            steer_question_blocked=steer_question_blocked)
    # Restore only a right-clipped, italic compact Hermes placeholder.
    # The parser still checks the caret, busy glyph and status bar.
    hint = '☤ msg=interrupt · /queue · /bg · /steer · Ctrl+C cancel'
    if (steer and 18 <= pane_width < len(hint) and lines
            and lines[-1] == '\x1b[3m\x1b[38;5;136m' + hint[:pane_width]):
        lines = [*lines[:-1], lines[-1] + hint[pane_width:]]
    return parser.parse(fields, lines, pane)


_codex_status = _core.codex_status


def _codex_running(rows, lines, *, steer=False):
    # Native queues and a wrapped error can separate the status row from the
    # editor. Steer keeps its stricter, adjacent proof below.
    if not steer:
        return _core.codex_status_running(rows, lines)
    # A proved queue separates the clock from the editor. Direct Steer
    # remains blocked by the queue header in frame_fields.
    if _codex_queued_prompt(rows, group=True):
        start = max(i for i, row in enumerate(rows) if row.rstrip(' ') == '• Queued follow-up inputs')
        rows, lines = rows[:start], lines[:start]
    rows = [(row.rstrip(), line) for row, line in zip(rows, lines)
            if row.strip() and not CODEX_USAGE_WARNING.fullmatch(row.rstrip())]
    if rows and BORDER.fullmatch(rows[-1][0]):
        rows.pop()
    # Enter during automatic compaction steers. Manual /compact automatically
    # submits the first message as a new turn when compaction finishes.
    if rows and rows[-1][0].startswith('  ↳ '):
        while rows and rows[-1][0].startswith('  ↳ '):
            rows.pop()
        if not rows or rows.pop()[0] != (
                '• Messages to be submitted after next tool call '
                '(press esc to interrupt and send immediately)'):
            return False
    if rows and rows[-1][0] == '  └ Making room to continue.':
        rows.pop()
        match = _codex_status(CODEX_WORKING, *rows[-1]) if rows else None
        return bool(match and match['label'] == 'Compacting context')
    if rows and rows[-1][0].startswith('  └ Tip: '):
        rows.pop()
    match = _codex_status(CODEX_WORKING, *rows[-1]) if rows else None
    return bool(match and not re.match(r'Compacting context\b', match['label']))


# Cockpit callers can override SUBMISSION_CLEAR_GRACE independently of the core.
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


def _navigation_menu(view):
    return _core._navigation_menu(view, allow_running_agy_nav=False)


def slash_navigation_key(view, text, *, operator=False, navigating=False):
    return _core.slash_navigation_key(view, text, operator=operator, navigating=navigating,
                                      allow_running_agy_nav=True)


def slash_navigation_matches(before, after, key=None):
    return _core.slash_navigation_matches(before, after, key, allow_running_agy_nav=True)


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


def _legacy_picker_key(view, text, *, operator):
    if (_agy_guarded_completion(view) and bare_slash(text) == view.draft and _agy_selected_slash(view)
            and view.allows_paste(text, operator=operator)):
        return 'Tab'
    return None


def picker_key(view, text, *, operator=False, navigating=False):
    return _core.picker_key(view, text, operator=operator, navigating=navigating,
                            legacy_picker_key=_legacy_picker_key, allow_running_agy_nav=True)


def picker_effect_matches(before, after, key=None):
    return _core.picker_effect_matches(before, after, key, agy_guarded=_agy_guarded_completion,
                                       agy_completed=_agy_completed_slash, allow_running_agy_nav=True)


def _picker_free_draft(observed, text, *, operator):
    return _core._picker_free_draft(observed, text, operator=operator, require_mcp_picker=False)


class SlashMenuWait(_core.SlashMenuWait):
    def __init__(self, text, *, operator=False):
        super().__init__(text, operator=operator, clock=lambda: time.monotonic())

    def ready(self, observed, *, picker_verified=False):
        return super().ready(observed, check_ready=ready, require_mcp_picker=False,
                             unverified=_agy_completed_slash(observed) and not picker_verified)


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
    return _core._matches_paste_summary(view, text, dsh_preview_check=False)


def _legacy_ready(observed, text, command, *, operator):
    if command is not None and _agy_guarded_completion(observed):
        return _agy_completed_slash(observed) and observed.draft == command
    return None


def _clipped_matches(observed, text, shown, expected, *, operator):
    return same_notice(observed, text) or (
        operator and observed.editor == 'agy' and _agy_scrolled_prompt(observed, shown, expected, text))


def ready(observed, text, *, operator=False):
    return _core.ready(observed, text, operator=operator, legacy_ready=_legacy_ready,
                       clipped_matches=_clipped_matches, dsh_preview_check=False,
                       dsh_paste=DSH_PASTE, wrapped_capsule=True)


def metadata_command(pane, *, steer=False):
    fields = METADATA + '\t#{' + AGY_STEER_STATE + '}' if steer else METADATA
    return _core.metadata_command(pane, fields)


def _legacy_key_allowed(view, key):
    if not (view.selected and key in ('C-m', 'Tab') or key in ('Up', 'Down')):
        return True
    # Old tmux cannot guard a highlight-only redraw. In agy, arrows and
    # Tab do not execute a command. Verify their effect before Enter.
    return _agy_guarded_completion(view) and (
        key in ('Up', 'Down') and _navigation_menu(view) is not None
        or key == 'Tab' and _agy_selected_slash(view))


def observed_key_command(pane, view, key, *, repeat=None):
    return _core.observed_key_command(pane, view, key, key_state=KEY_STATE, legacy_allowed=_legacy_key_allowed,
                                      repeat=repeat, repeat_flag=True)


def agy_spinner_screen(lines, aligned, cursor, *, text=None, has_question_screen=_DEFAULT):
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
    # Past turns also have a rule and ">". Only join indented wraps of the
    # entire literal input. A multiline paste can mimic another prompt.
    if len(starts) > 1 and text and cursor < len(plain):
        rows = plain[starts[-1]:cursor + 1]
        if all(row.startswith('  ') and row.strip() for row in rows[1:]):
            parts = [rows[0], *(row[2:] for row in rows[1:])]
            # Only a wrap boundary can consume a space, independently on each row.
            if re.fullmatch(' ?'.join(map(re.escape, parts)), '> ' + text.rstrip()):
                starts = starts[-1:]
    if len(starts) != 1 or starts[0] == 0:
        return None
    start = starts[0]
    lower = next((row.strip() for row in plain[cursor + 1:] if row.strip()), None)
    if (lower != plain[start - 1].strip()
            or any(BORDER.fullmatch(row.strip()) for row in plain[start:cursor + 1])):
        return None
    # Keep every queued line in the comparison, including its exact spaces.
    # A long queue must not push an approval above the question check.
    spinner = _agy_queued_spinner(plain, start)
    top = start if spinner is None else spinner
    chrome = '\n'.join([*plain[max(0, top - 7):start], *plain[cursor + 1:]])
    if has_question_screen is _DEFAULT:
        has_question_screen = _has_question_screen
    if has_question_screen is None or has_question_screen(chrome) is not False:
        return None
    if spinner is None:
        spinner = _core.spinner_index(plain, start)
    if spinner is None:
        return lines
    # Streaming retries ignore output above the spinner. Check it separately
    # so approval controls are still at the end of the candidate screen.
    if spinner and has_question_screen('\n'.join(plain[:spinner])) is not False:
        return None
    ordinal = sum(working(row) for row in aligned[:spinner])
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
    import subprocess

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

