import asyncio
import contextlib
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import control_server as control
import orrery_backend as backend
import pane_submission as submission


NATIVE_PROMPTS = json.loads(
    (Path(__file__).parent / 'fixtures/pane_slash_harnesses.json').read_text(encoding='utf-8'))


def native_meta(snapshot, *, generation=None):
    fields = ['/tmp/fixture.sock', '100', '%1', '200', *snapshot['meta']]
    if generation is not None:
        y, mode, x, *_ = snapshot['meta']
        fields.extend(('0', f'{generation}:100:%1:$1:@1:200:{y}:{x}:80:24:{mode}:0:0'))
    return '\t'.join(fields)


def native_frame(snapshot):
    return submission.frame(native_meta(snapshot), snapshot['lines'], '%1')


def watcher_capture(args, meta, lines, current=None):
    trailer = [current if current is not None else meta] if args.count(';') == 2 else []
    return '\n'.join([meta, *lines, *trailer, ''])


def fixture_key(args):
    return shlex.split(args[5])[-1] if args[0] == 'if-shell' else args[-1]


def composer_reply(bridge, args, rows, *, revision=None, ok=True):
    for response in ([[], rows] if args[0] == 'if-shell' else [rows]):
        pending = bridge._pending_blocks.popleft()
        bridge._bounded_blocks.pop(pending)
        pending.set_result(control.CommandResult(ok=ok if response is rows else True, lines=response, revision=revision))


@pytest.mark.asyncio
@pytest.mark.parametrize('capture,harness', [
    ('claude', 'claude'), ('codex', 'codex'), ('codex-mac', 'codex'),
    ('dsh', 'dsh'), ('hermes', 'hermes'), ('agy', 'agy'),
])
async def test_real_url_drafts_survive_control_mode_capture(capture, harness):
    # Native capture-pane output before Enter. Codex was captured on Mac and WSL,
    # Claude and agy on WSL, and dsh and Hermes in isolated Mac terminals.
    path = Path(__file__).parent / 'fixtures/pane_url_harnesses.json'
    snapshot = json.loads(path.read_text(encoding='utf-8'))[capture]
    text = 'https://example.com'
    assert submission.ready(native_frame(snapshot), text, operator=True)

    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux'))
    reply = asyncio.get_running_loop().create_future()
    bridge._pending_blocks.append(reply)
    bridge._bounded_blocks[reply] = 262144
    bridge._handle_line(b'\x1bP1000p%begin 1710000000 1 0')
    for line in snapshot['lines']:
        bridge._handle_line(line.encode('utf-8'))
    bridge._handle_line(b'%end 1710000000 1 0')
    output = await reply
    assert output.ok and not output.overflow
    view = submission.frame(native_meta(snapshot), output.lines, '%1')
    assert view.editor == harness
    assert submission.ready(view, text, operator=True)


NATIVE_CASES = [pytest.param(harness, case, id=f'{harness}-{case["case"]}')
                for harness, fixture in NATIVE_PROMPTS.items() for case in fixture['cases']]


SKILL_PROMPTS = json.loads(
    (Path(__file__).parent / 'fixtures/pane_skill_invocations.json').read_text(encoding='utf-8'))


def skill_move(snapshot, harness, selected):
    """Repaint the selected row of a measured menu for the synthetic key receiver."""
    meta, rows = list(snapshot['meta']), list(snapshot['lines'])
    caret = int(meta[0])
    if harness == 'hermes':
        for index in range(caret - 1):
            row = rows[index].replace('\x1b[48;5;60m', '').replace('\x1b[49m', '')
            if submission.SGR.sub('', row).lstrip().startswith('║  ' + selected + ' '):
                row = row.replace(selected, '\x1b[48;5;60m' + selected, 1)
            rows[index] = row
        # Prompt Toolkit previews the completion. The exact skill adds a space.
        preview = selected + (' ' if selected == '/log' else '')
        rows[caret] = ' ❯ ' + preview
        meta[2] = str(3 + len(preview))
    else:
        for index in range(caret - 2):
            row = submission.SGR.sub('', rows[index])
            if match := submission.DSH_COMMAND_ROW.match(row):
                marker = '❯ ' if '/' + match[2] == selected else '  '
                rows[index] = row[:match.start(2) - 2] + marker + row[match.start(2):]
    return {'meta': meta, 'lines': rows}


def skill_cases():
    for harness, fixture in SKILL_PROMPTS.items():
        by_name = {case['case']: case for case in fixture['cases']}
        for name, original in by_name.items():
            case = {**original, 'before': original.get('before', fixture['before'])}
            if case.get('keys') == ['C-m']:
                case['moves'] = [by_name[name + '-chooser']['view']]
            elif case.get('keys'):
                candidates = (('/debug', '/suggestions', '/log') if harness == 'hermes' else ('/logout', '/log'))
                case['moves'] = [skill_move(case['view'], harness, candidate) for candidate in candidates]
            yield pytest.param(harness, case, id=f'{harness}-skill-{name}')


SKILL_CASES = list(skill_cases())

HERMES_REDRAW = {
    'meta': ['0', '0', '2', '1', 'zsh'],
    'lines': ['\x1b[38;5;230m❯ \x1b[3m\x1b[38;5;136mWhat changed in this repo recently?\x1b[0m', ''],
}
HERMES_NOTICE = next(case for case in NATIVE_PROMPTS['hermes']['cases'] if case['case'] == 'notice-short')


def hermes_wrapped_placeholder(hint, rule_tail=31):
    return {
        'meta': ['3', '0', '2', '1', 'python3.14'],
        'lines': [' ☤ fixture-model │ ctx -- │ ⏲ 0s', '─' * (110-rule_tail), '─' * rule_tail,
                  '\x1b[38;5;230m❯ \x1b[3m\x1b[38;5;136m' + hint + '\x1b[0m'],
    }


HERMES_WRAPPED_PROMPT = hermes_wrapped_placeholder('Ask anything, or type / for commands…')
HERMES_UNFRAMED_ECHO = {
    'text': 'Fixture prompt',
    'before': HERMES_WRAPPED_PROMPT,
    'view': {'meta': ['1', '0', '16', '1', 'python3.14'], 'lines': ['Welcome to Hermes Agent!', '❯ Fixture prompt']},
    'after': HERMES_WRAPPED_PROMPT,
    'ready': True,
}
SUBMISSION_CASES = [
    *NATIVE_CASES, *SKILL_CASES,
    pytest.param('hermes', dict(HERMES_NOTICE, redraw=HERMES_REDRAW), id='hermes-after-width-change'),
]
SUBMISSION_CASES.extend(
    pytest.param(harness, dict(case, before=case.get('before', SKILL_PROMPTS[harness]['before']),
                              generation=generation, accepted=False,
                              reason='completion-generation-unavailable'),
                 id=f'{harness}-delegate-generation-{label}')
    for harness in ('claude', 'dsh')
    for case in SKILL_PROMPTS[harness]['cases'] if case['case'] == 'delegate'
    for label, generation in (('empty', ''), ('missing', None))
)


def skill_failure_cases():
    cropped_rows = {'codex': {'hint': 2}, 'dsh': {'header': 0, 'footer': 4}, 'hermes': {'footer': 10}}
    for harness in ('hermes', 'dsh', 'codex'):
        fixture = SKILL_PROMPTS[harness]
        log = next(case for case in fixture['cases'] if case['case'] == 'log')
        view = log['view']
        case = {**log, 'before': fixture['before'], 'accepted': False, 'keys': []}
        yield pytest.param(harness, {**case, 'generation': '', 'reason': 'completion-generation-unavailable'},
                           id=f'{harness}-skill-without-generation')
        for name, index in cropped_rows[harness].items():
            meta, rows = list(view['meta']), list(view['lines'])
            del rows[index]
            meta[0] = str(int(meta[0]) - 1)
            yield pytest.param(harness, {**case, 'view': {'meta': meta, 'lines': rows}, 'selected': None},
                               id=f'{harness}-skill-missing-{name}')
        if harness == 'codex':
            other = dict(view, lines=[view['lines'][0].replace('› log ', '› login '), *view['lines'][1:]])
            yield pytest.param(harness, {**case, 'view': other, 'selected': '$login'}, id='codex-skill-no-exact')
            yield pytest.param(harness, {**case, 'keys': ['C-m'], 'moves': [view]}, id='codex-skill-insert-stalled')
            continue
        yield pytest.param(harness, {**case, 'keys': ['Down'], 'moves': [view]}, id=f'{harness}-skill-stalled')

        rows, meta = [submission.SGR.sub('', row) for row in view['lines']], list(view['meta'])
        exact_index = 6 if harness == 'hermes' else 3
        no_exact = list(rows)
        no_exact[exact_index] = no_exact[exact_index].replace('log ', 'log-extra ', 1)
        # Hermes reads the background style of the selected /login row.
        no_exact[1] = view['lines'][1]
        yield pytest.param(harness, {**case, 'view': {'meta': list(meta), 'lines': no_exact}},
                           id=f'{harness}-skill-no-exact')

        if harness == 'hermes':
            rows[1] = view['lines'][1]
            rows[exact_index], rows[exact_index + 1] = rows[exact_index + 1], rows[exact_index]
        else:
            rows[0] = rows[0].replace('3 items', '5 items')
            rows[exact_index:exact_index] = [rows[2].replace('logout', name, 1) for name in ('clear', 'quit')]
            meta[0] = str(int(meta[0]) + 2)
        yield pytest.param(harness, {**case, 'view': {'meta': meta, 'lines': rows}}, id=f'{harness}-skill-step-limit')


SUBMISSION_CASES.extend(skill_failure_cases())


def agy_navigation_snapshot(candidates, selected, *, draft='/log'):
    border = '─' * 60
    return {
        'meta': ['1', '0', str(2 + len(draft)), '1', 'agy'],
        'lines': [border, '> ' + draft, border,
                  *(f'{">" if index == selected else " "} {command}  Fixture command'
                    for index, command in enumerate(candidates)),
                  '  ↑/↓ Navigate · enter Select · tab Complete', 'esc to cancel  plan'],
    }


@pytest.mark.parametrize('lower', [False, True])
def test_agy_mcp_picker_hint_case(lower):
    snapshot = agy_navigation_snapshot(['/mcp'], 0, draft='/mcp')
    if lower:
        snapshot['lines'][-2] = snapshot['lines'][-2].lower()
    assert native_frame(snapshot).selected_command == '/mcp'
    snapshot['lines'][-2] = snapshot['lines'][-2].replace(' · ', ' ')
    assert not native_frame(snapshot).selected_command


@pytest.mark.parametrize('title,keys,command', [
    ('Antigravity CLI general commands shortcuts', '←/→ Switch View esc Close', '/help'),
    ('Switch Model', '←/→ Effort enter Select esc Go Back', '/model'),
    ('MCP Servers', 'enter Actions esc Exit', '/mcp'),
])
def test_agy_view_hint_case(title, keys, command):
    hint = 'Keyboard: ↑/↓ Navigate ' + keys
    for controls in (hint, hint.lower()):
        assert submission._core._slash_view([title, controls, 'plan']) == ('agy', command)
        assert submission._core._slash_view([title, controls.replace(':', ''), 'plan']) is None


AGY_OPTIONS = ('/logout', '/catalog', '/changelog', '/log')
AGY_START = agy_navigation_snapshot(AGY_OPTIONS, 0)
AGY_SECOND = agy_navigation_snapshot(AGY_OPTIONS, 1)
AGY_EXACT = agy_navigation_snapshot(AGY_OPTIONS, 3)
AGY_NAVIGATION_CASES = [
    ('three-steps', AGY_START, ['Down'] * 3,
     [AGY_SECOND, agy_navigation_snapshot(AGY_OPTIONS, 2), AGY_EXACT], True),
    ('up', agy_navigation_snapshot(('/log', '/logout'), 1), ['Up'],
     [agy_navigation_snapshot(('/log', '/logout'), 0)], True),
    ('stalled', AGY_START, ['Down'], [AGY_START], False),
    ('jumped-to-exact', AGY_START, ['Down'], [AGY_EXACT], False),
    ('menu-changed', AGY_START, ['Down'], [agy_navigation_snapshot(('/logout', '/log'), 1)], False),
    ('editor-changed', AGY_START, ['Down'], [NATIVE_PROMPTS['claude']['before']], False),
    ('limit', agy_navigation_snapshot(('/logout', '/login', *AGY_OPTIONS[1:]), 0), [], [], False),
    ('duplicate', agy_navigation_snapshot(('/logout', '/log', '/log'), 0), [], [], False),
    ('duplicate-selected', agy_navigation_snapshot(('/logout', '/log', '/log'), 1), [], [], False),
]

SUBMISSION_CASES.extend(
    pytest.param('agy', dict(text='/log', view=view, ready=False, accepted=accepted, keys=keys, moves=moves,
                             selected=native_frame(view).selected_command), id=f'agy-navigation-{name}')
    for name, view, keys, moves, accepted in AGY_NAVIGATION_CASES
)


SUBMISSION_CASES.extend(
    pytest.param('agy', dict(text='/log', view=view, ready=False, reason='completion-generation-unavailable',
                             generation=None, selected=native_frame(view).selected_command),
                 id=f'agy-generation-missing-{key}')
    for key, view in (('Down', AGY_START), ('Up', agy_navigation_snapshot(('/log', '/logout'), 1)),
                      ('Enter', AGY_EXACT))
)


def agy_completed_snapshot(draft, *, hint='', separator=True):
    snapshot = agy_navigation_snapshot((), None, draft=draft)
    snapshot['lines'][1] += (' ' if separator else '') + hint
    snapshot['lines'].pop(-2)
    snapshot['lines'][-1] = 'plan'
    snapshot['meta'][2] = str(2 + len(draft) + int(separator))
    return snapshot


AGY_LOG_CANDIDATES = ('/logout', '/log', '/changelog')
AGY_LOG_FIRST = agy_navigation_snapshot(AGY_LOG_CANDIDATES, 0)
AGY_LOG_TARGET = agy_navigation_snapshot(AGY_LOG_CANDIDATES, 1)
for snapshot in (AGY_LOG_FIRST, AGY_LOG_TARGET):
    snapshot['lines'].insert(5, '         最近の操作履歴を表示します。')

AGY_TAB_CASES = [
    ('down', '/log', AGY_LOG_FIRST, ['Down', 'Tab'],
     [AGY_LOG_TARGET, agy_completed_snapshot('/log')], True),
    ('single-model', '/model', agy_navigation_snapshot(('/model',), 0, draft='/model'),
     ['Tab'], [agy_completed_snapshot('/model', hint='\x1b[90m[model]\x1b[39m')], True),
    ('wrong-selection', '/log', AGY_LOG_FIRST, ['Down', 'Tab'],
     [AGY_LOG_TARGET, agy_completed_snapshot('/logout')], False),
    ('no-separator', '/log', AGY_LOG_TARGET, ['Tab'],
     [agy_completed_snapshot('/log', separator=False)], False),
    ('changed-after-tab', '/log', AGY_LOG_TARGET, ['Tab'],
     [dict(agy_completed_snapshot('/log'), next_capture=agy_completed_snapshot('/logout'))], False),
]
SUBMISSION_CASES.extend(
    pytest.param('agy', dict(text=text, view=view, ready=False, accepted=accepted, keys=keys,
                             moves=moves, generation='', selected=native_frame(view).selected_command,
                             **({} if accepted else {'problem': 'completion-mismatch'})),
                 id=f'agy-tab-{name}')
    for name, text, view, keys, moves, accepted in AGY_TAB_CASES
)


def test_antigravity_spinner_above_long_queue_only_masks_the_live_row():
    rule = '─' * 60
    queue = [f'▸ Waiting {n}' for n in range(12)]
    rows = ['Older text', '⠁ Working…', '└ Tip: See /settings', *queue, rule, '> draft', rule, 'plan']

    def screen(lines):
        return submission.agy_spinner_screen(lines, lines, len(lines) - 3, text='draft')

    expected = screen(rows)
    assert expected == [rows[0], submission.AGY_SPINNER_NORMALIZED, *rows[2:]]
    assert screen(['Approval needs your input', *rows[1:]]) is None
    for index in (0, 2, 3, -4, -3):
        changed = rows.copy()
        changed[index] += ' edited'
        assert screen(changed) != expected
    for extra in ('Reply text', '⠂ Working…', '  ⠁ Working…'):
        ambiguous = [*rows[:2], extra, *rows[2:]]
        assert screen(ambiguous) == ambiguous


@pytest.mark.parametrize('above', [
    *(pytest.param(case['active'].splitlines(), id=case['id']) for case in json.loads(
        (Path(__file__).parent / 'fixtures/agy_approval_captures.json').read_text())['cases']),
    *[pytest.param(['↑/↓ Navigate · enter Select · esc Skip', *([''] * gap)], id=f'question-gap-{gap}')
      for gap in (0, 7)],
])
def test_agy_spinner_retry_blocks_permission_or_question_above_output(above):
    rule = '─' * 60
    rows = [*above, '⠁ Working…', rule, '> draft', rule, 'plan']
    assert submission.agy_spinner_screen(rows, rows, len(rows) - 3, text='draft') is None


def test_agy_spinner_retry_rejects_a_prompt_inside_a_paste():
    border = '─' * 80
    text = f'Note\n⡿ Loading...\n{border}\n> /mod'
    rows = [border, '> Note', '⡿ Loading...', border, '> /mod', border, 'plan']
    assert submission.agy_spinner_screen(rows, rows, 4, text=text) is None


def test_agy_spinner_retry_matches_the_entire_wrapped_draft_after_history():
    border = '─' * 80
    text = 'Reply ok only. ' + ('Sample text for the wrap test. ' * 6).rstrip()
    rows = ['─' * 60, '> ok', '⣽ Generating...', border,
            '> Reply ok only. Sample text for the wrap test. Sample text for the wrap test.',
            '  Sample text for the wrap test. Sample text for the wrap test. Sample text',
            '  for the wrap test. Sample text for the wrap test.', border, 'accept-edits']
    before = submission.agy_spinner_screen(rows, rows, 6, text=text)
    rows[2] = '⣷ Generating...'
    assert before is not None and before == submission.agy_spinner_screen(rows, rows, 6, text=text)
    assert submission.agy_spinner_screen(rows, rows, 6, text=text + ' ') == before
    assert submission.agy_spinner_screen(rows, rows, 6, text=text + '!') is None
    assert submission.agy_spinner_screen(rows, rows, 6, text=text.replace(' Sample', '\nSample')) is None


def test_agy_spinner_retry_preserves_spaces_inside_mixed_language_rows():
    border = '─' * 80
    text = '道具は使わず、ok とだけ答えてください。 Test ' + 'これは長い文章の折り返しを確かめるための無害な入力です。' * 2
    head, body = text.rsplit(' ', 1)
    rows = ['─' * 60, '> ok', '⣽ Generating...', border, '> ' + head,
            '  ' + body[:39], '  ' + body[39:], border, 'accept-edits']
    assert submission.agy_spinner_screen(rows, rows, 6, text=text) is not None
    assert submission.agy_spinner_screen(rows, rows, 6, text=text.replace('ok ', 'ok')) is None


def test_agy_old_tmux_requires_verified_tab_before_enter():
    view = submission.frame(native_meta(AGY_LOG_TARGET, generation=''), AGY_LOG_TARGET['lines'], '%1')
    assert submission.picker_key(view, '/log') == 'Tab'
    assert not submission.ready(view, '/log')
    assert submission.observed_key_command('%1', view, 'C-m') is None
    finished = agy_completed_snapshot('/log')
    completed = submission.frame(native_meta(finished, generation=''), finished['lines'], '%1')
    assert submission.ready(completed, '/log')
    assert submission.picker_effect_matches(view, completed, 'Tab')
    wait = submission.SlashMenuWait('/log')
    assert not wait.ready(view)
    assert not wait.ready(completed)
    assert wait.ready(completed, picker_verified=True)


@pytest.mark.parametrize('hint', ['[model]', '\x1b[90m[model]\x1b[39m'])
def test_agy_argument_hint_does_not_hide_typed_arguments(hint):
    snapshot = agy_completed_snapshot('/model', hint=hint)
    # The caret is after the argument, so it is part of the draft.
    snapshot['meta'][2] = '16'
    view = submission.frame(native_meta(snapshot, generation=''), snapshot['lines'], '%1')
    assert view.draft == '/model [model]'
    assert not submission.ready(view, '/model')


AGY_NO_GENERATION = dict(AGY_LOG_FIRST, generation='')
SUBMISSION_CASES.extend([
    pytest.param('agy', dict(
        text='/log', before=dict(NATIVE_PROMPTS['agy']['before'], generation=''),
        view=dict(AGY_LOG_FIRST, next_capture=dict(AGY_LOG_FIRST, next_capture=AGY_NO_GENERATION)),
        ready=False, selected='/logout', reason='completion-generation-unavailable',
    ), id='agy-generation-lost-on-first-arrow-recapture'),
    pytest.param('agy', dict(
        text='/log', view=AGY_NO_GENERATION, ready=False, selected='/logout',
        reason='completion-generation-unavailable',
    ), id='agy-generation-lost-after-initial-frame'),
])

SUBMISSION_CASES.append(pytest.param('agy', dict(
    text='/log', view=agy_navigation_snapshot(('/logout', '/log'), 0), ready=False,
    reason='completion-generation-unavailable', selected='/logout', keys=['Down'],
    moves=[dict(agy_navigation_snapshot(('/logout', '/log'), 1), generation='')],
), id='agy-generation-lost-after-navigation'))

AGY_AFTER_SINGLE_MOVE = agy_navigation_snapshot(('/logout', '/log'), 1)
SUBMISSION_CASES.extend(
    pytest.param('agy', dict(
        text='/log', view=agy_navigation_snapshot(('/logout', '/log'), 0), ready=False,
        reason='completion-generation-unavailable', selected='/logout', keys=['Down'],
        moves=[dict(AGY_AFTER_SINGLE_MOVE, generation=generation, next_capture=AGY_AFTER_SINGLE_MOVE)],
        stop_after_move=True,
    ), id=f'agy-generation-recovers-after-first-navigation-capture-{label}')
    for label, generation in (('missing', None), ('empty', ''))
)


def test_agy_navigation_ignores_wrapped_descriptions_and_scroll_markers():
    snapshot = agy_navigation_snapshot(('/logout', '/changelog'), 0)
    snapshot['lines'][3:3] = ['  ↑ 1 more']
    snapshot['lines'][5:5] = ['            /log is mentioned in the wrapped description']
    snapshot['lines'].insert(-2, '  ↓ 2 more')
    view = native_frame(snapshot)

    assert view.command_menu.candidates == ('/logout', '/changelog')
    assert view.command_menu.selected_index == 0
    assert submission.slash_navigation_key(view, '/log') is None
    assert submission.completion_problem(view, '/log') == 'completion-mismatch'


def test_agy_cropped_picker_never_authorizes_a_literal_slash_or_an_arrow(monkeypatch):
    snapshot = agy_navigation_snapshot(('/logout', '/log'), 0)
    del snapshot['lines'][-2]
    view = native_frame(snapshot)
    assert view.selected and view.selected_command is None
    wait = submission.SlashMenuWait('/log')
    assert not wait.ready(view)
    monkeypatch.setattr(submission, 'time', SimpleNamespace(monotonic=lambda: 5))
    assert not wait.ready(view)
    assert submission.completion_problem(view, '/log') == 'completion-unverified'
    assert submission.slash_navigation_key(view, '/log') is None


def test_watcher_rejects_output_generation_changed_during_final_capture():
    meta = native_meta(AGY_START) + '\t\t10:100:%1:$1:@1:200:1:6:60:24:0:0:0'
    changed = meta.replace('\t10:', '\t11:')

    def tmux(*args):
        return subprocess.CompletedProcess(args, 0, watcher_capture(args, meta, AGY_START['lines'], changed), '')

    assert submission.capture(tmux, '%1') is not None
    assert submission.capture(tmux, '%1', verify=True) is None


def assert_navigation_observations(events, *, stop_after_move=False):
    for index, event in enumerate(events):
        if event in ('Up', 'Down', 'Tab'):
            assert events[index - 2:index] == ['admit', 'capture']
            assert events[index + 1:index + 3] == ['admit', 'capture']
    if 'C-m' in events and any(key in events for key in ('Up', 'Down', 'Tab')):
        last_move = max(index for index, event in enumerate(events) if event in ('Up', 'Down', 'Tab'))
        assert events[last_move + 1:events.index('C-m')].count('capture') >= 2
    if events.count('C-m') == 2:
        first, last = (index for index, event in enumerate(events) if event == 'C-m')
        assert events[first + 1:first + 3] == ['admit', 'capture']
        assert events[first + 1:last].count('capture') >= 2
    if stop_after_move:
        assert events[-3:] == ['Down', 'admit', 'capture']


def test_hermes_redraw_needs_another_capture_before_using_the_editor():
    view = native_frame(HERMES_REDRAW)
    assert view.redrawing
    assert not view.empty


@pytest.mark.parametrize('hint,rule_tail', [
    ('Ask anything, or type / for commands…', 31),
    ('Set a reminder or schedule a recurring task', 5),
])
def test_hermes_placeholder_after_the_upper_rule_wraps(hint, rule_tail):
    # A Cockpit attach can resize tmux before Hermes redraws the old rule.
    view = native_frame(hermes_wrapped_placeholder(hint, rule_tail))
    assert view.editor == 'hermes' and view.empty


@pytest.mark.asyncio
@pytest.mark.parametrize('typed,column', [
    ('Ask anything, or type / for commands…', 2),
    ('Ask\x1b[38;5;241m anything, or type / for commands…\x1b[39m', 5),
])
async def test_cockpit_refuses_hermes_draft_after_the_upper_rule_wraps(monkeypatch, tmp_path, typed, column):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    snapshot = {
        'meta': ['3', '0', str(column), '1', 'python3.14'],
        'lines': [' ☤ fixture-model │ ctx -- │ ⏲ 0s', '─' * 79, '─' * 31,
                  '\x1b[38;5;230m❯ \x1b[39m' + typed],
    }
    view = native_frame(snapshot)
    assert view.editor == 'hermes' and not view.empty

    async def write(data):
        args = shlex.split(data.decode())
        assert args[0] in ('display-message', 'capture-pane')
        rows = [native_meta(snapshot)] if args[0] == 'display-message' else snapshot['lines']
        composer_reply(bridge, args, rows)

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    assert await bridge.submit_prompt('%1', 'Fixture prompt', diagnostics=diagnostics) == 'refused'
    assert diagnostics['reason'] == 'editor-not-empty'


@pytest.mark.parametrize('candidates,selected', [
    (['/exit'], '/exit'),
    (['/exit-other'], '/exit-other'),
    (['/exit', '/exit-other'], None),
])
def test_compact_hermes_slash_menu_does_not_need_a_lower_rule(candidates, selected):
    view = native_frame({
        'meta': ['2', '0', '7', '1', 'bash'],
        'lines': [' ☤ fixture-model · 42s', '─' * 46, '❯ /exit',
                  *(f'\x1b[48;5;234m {candidate}  description…\x1b[0m' for candidate in candidates), ''],
    })
    assert view.editor == 'hermes' and view.selected and not view.draft_continues
    assert view.command_ends_at_cursor and view.selected_command == selected
    assert submission.ready(view, '/exit') is (selected == '/exit')


def test_each_native_slash_picker_has_notice_and_slash_fixtures():
    assert set(NATIVE_PROMPTS) == set(submission.SLASH_PICKERS)
    for fixture in NATIVE_PROMPTS.values():
        cases = {case['case'] for case in fixture['cases']}
        assert {'slash-exact', 'slash-prefix', 'slash-idle', 'slash-busy', 'notice-short'} <= cases
        assert any(case.startswith('notice-long') for case in cases)


@pytest.mark.parametrize('prompt_row,bottom,column,empty', [
    ('    │ ❯ \x1b[38;5;145mSay something, or type / for commands', '    ╰' + '─' * 44, 8, True),
    ('    │ ❯\x1b[38;5;145mSay something, or t…  │', '    ╰' + '─' * 24 + '╯', 7, True),
    ('    │ ❯ Say something, or type / for commands', '    ╰' + '─' * 44, 8, False),
    ('    │ ❯ \x1b[38;5;145mSay something different', '    ╰' + '─' * 44, 8, False),
])
def test_dsh_welcome_editor_recognizes_truncated_placeholder(prompt_row, bottom, column, empty):
    observed = submission.frame(
        native_meta({'meta': ['1', '0', str(column), '1', 'node']}),
        ['    ╭' + bottom[5:], prompt_row, bottom],
        '%1',
    )

    assert observed.editor == 'dsh'
    assert observed.empty is empty


def test_dsh_welcome_editor_confirms_the_visible_end_of_a_composer_paste():
    bottom = '    ╰' + '─' * 48 + '╯'
    observed = submission.frame(
        native_meta({'meta': ['1', '0', '51', '1', 'node']}),
        ['    ╭' + bottom[5:], '    │ ❯ mazonと楽天どちらで買ったらいいか議論して。  │', bottom],
        '%1',
    )
    text = 'お互い相談してamazonと楽天どちらで買ったらいいか議論して。'

    assert submission.ready(observed, text, operator=True)
    assert not submission.ready(observed, text + '続き', operator=True)
    assert not submission.ready(observed, text)


@pytest.mark.parametrize('harness,case', NATIVE_CASES)
def test_native_prompt_fixture(harness, case):
    assert native_frame(case.get('before', NATIVE_PROMPTS[harness]['before'])).empty
    observed = native_frame(case['view'])
    assert observed.selected_command == case['selected']
    assert submission.ready(observed, case['text']) is case['ready']
    if case.get('keys'):
        assert submission.slash_navigation_key(observed, case['text']) == case['keys'][0]
    if after := case.get('after'):
        assert native_frame(after).empty is case.get('accepted', case['ready'])
    if observed.dsh_clipped:
        # A different text ending cannot justify Enter with a clipped draft.
        assert not submission.ready(observed, case['text'] + ' another sentence')


@pytest.mark.parametrize('harness,case', SKILL_CASES)
def test_native_skill_picker_frame(harness, case):
    assert native_frame(case['before']).empty
    view = native_frame(case['view'])
    assert view.editor == harness == case['editor']
    assert view.draft == case['text'].rstrip()
    assert view.selected is case['picker'] and view.selected_command == case['selected']
    assert submission.ready(view, case['text'], operator=True) is case['ready']
    if case.get('keys'):
        assert submission.picker_key(view, case['text'], operator=True) == case['keys'][0]


def test_flat_hermes_busy_preserves_watcher_gate():
    before = SKILL_PROMPTS['hermes']['before']
    snapshot = dict(before, lines=[before['lines'][0].replace('ready', 'working'), *before['lines'][1:]])
    view = native_frame(snapshot)
    assert view.editor == 'hermes' and view.empty and view.running
    assert not view.allows_paste('Fixture notice')
    assert view.allows_paste('Fixture notice', operator=True)


@pytest.mark.parametrize('harness,case', SUBMISSION_CASES)
def test_watcher_enters_only_the_verified_native_draft(monkeypatch, tmp_path, harness, case):
    before = case.get('before', NATIVE_PROMPTS[harness]['before'])
    accepted = case.get('accepted', case['ready'])
    should_enter = case.get('enter', accepted)
    redraw = case.get('redraw')
    stage = redraw or before
    moves = iter(case.get('moves', []))
    generation = case.get('generation', '10')
    keys = []
    events = []
    reasons = []
    elapsed = 0.0

    def admit():
        events.append('admit')
        return True

    def tick(seconds):
        nonlocal elapsed
        elapsed += seconds

    def tmux(*args, input=None):
        nonlocal stage
        output = ''
        if args[0] == 'display-message':
            events.append('capture')
            output = watcher_capture(args, native_meta(stage, generation=stage.get('generation', generation)),
                                     stage['lines'])
            if stage is redraw and elapsed >= submission.POLL:
                stage = before
            else:
                stage = stage.get('next_capture', stage)
        elif args[0] == 'load-buffer':
            assert input == case['text']
        elif args[0] == 'paste-buffer':
            stage = case['view']
        elif args[0] in ('send-keys', 'if-shell'):
            key = fixture_key(args)
            keys.append(key)
            events.append(key)
            stage = next(moves, None) or case.get('after', before)
        else:
            assert args[0] == 'delete-buffer'
        return subprocess.CompletedProcess(args, 0, output, '')

    monkeypatch.setattr(submission, 'time', SimpleNamespace(monotonic=lambda: elapsed, sleep=tick))
    monkeypatch.setattr(submission, 'try_lock',
                        lambda _: os.open(tmp_path / 'pane.lock', os.O_CREAT | os.O_RDWR, 0o600))
    result = submission.submit(tmux, admit, '%1', case['text'], on_wait=reasons.append)
    assert keys == [*case.get('keys', []), *(['C-m'] if should_enter else [])]
    assert_navigation_observations(events, stop_after_move=case.get('stop_after_move', False))
    assert result == ('accepted' if accepted else 'unknown')
    if accepted:
        assert not reasons
    elif should_enter:
        assert reasons == ['enter_not_confirmed']
    else:
        problem = case.get('problem', 'completion-mismatch' if case['selected'] else 'completion-unverified')
        assert reasons == [case.get('reason', problem).replace('-', '_')]


@pytest.mark.parametrize('scope', ['user', 'repo'])
def test_codex_skill_agents_dirs(tmp_path, monkeypatch, scope):
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('CODEX_HOME', str(tmp_path / 'child.codex-home'))
    bridge = backend.SessionTmuxBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux', history_dir=tmp_path))
    repo = tmp_path / 'sample repo'
    cwd = repo / 'src'
    cwd.mkdir(parents=True)
    (repo / '.git').touch()
    root = Path.home() if scope == 'user' else repo
    skill = root / '.agents/skills/example'
    skill.mkdir(parents=True)
    (skill / 'SKILL.md').touch()
    assert bridge.codex_skill_prompt('/example arg') == ('$example arg' if scope == 'user' else '/example arg')
    if scope == 'repo':
        assert bridge.codex_skill_prompt('/example arg', str(cwd)) == '$example arg'
        (cwd / '.git').mkdir()
        assert bridge.codex_skill_prompt('/example arg', str(cwd)) == '/example arg'


def test_codex_skill_prefix_preserves_arguments_and_builtins(tmp_path, monkeypatch):
    monkeypatch.setenv('CODEX_HOME', str(tmp_path))
    bridge = backend.SessionTmuxBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux', history_dir=tmp_path))
    for name in ('log', 'compact', 'logout', 'new', 'quit'):
        skill = tmp_path / 'skills' / name
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').touch()
    assert bridge.codex_skill_prompt('  /log 記録 /path\n続き') == '  $log 記録 /path\n続き'
    for text in ('/logbook', '/log/test', '/log.txt', '/log!', '/logout', '/new', '/quit', '/compact',
                 'explain /log', '$log', '/tmp/example', '/unknown'):
        assert bridge.codex_skill_prompt(text) == text


@pytest.mark.asyncio
@pytest.mark.parametrize('harness,case', [
    *SUBMISSION_CASES,
    pytest.param('codex', dict(text='/log', ready=False, problem='refused'), id='codex-slash-missing'),
    *(pytest.param(s.values[0], dict(s.values[1], typed='/log'), id=s.id+'-mobile')
      for s in SUBMISSION_CASES if s.id.endswith('-skill-log') or s.id=='agy-navigation-three-steps'),
    pytest.param('hermes', HERMES_UNFRAMED_ECHO, id='hermes-unframed-echo-after-resize'),
])
async def test_cockpit_enters_only_the_verified_native_draft(monkeypatch, tmp_path, harness, case):
    bridge = backend.SessionTmuxBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    events = []
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: events.append('admit'))
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'TIMEOUT', 1)
    before = case.get('before', NATIVE_PROMPTS[harness]['before'])
    accepted = case.get('accepted', case['ready'])
    should_enter = case.get('enter', accepted)
    redraw = case.get('redraw')
    if redraw:
        # Synthetic pane PIDs have no real tty foreground job.
        monkeypatch.setattr(submission, 'foreground_job', lambda view, editor: (view.process, 'fixture-birth'))
    stage = redraw or before
    next_stage = None
    metadata_reads = 0
    moves = iter(case.get('moves', []))
    generation = case.get('generation', '10')
    keys = []

    async def write(data, *, before_first=None):
        nonlocal stage, next_stage, metadata_reads
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        rows = []
        if args[0] == 'display-message' and args[-1] == '#{pane_current_path}':
            rows = [str(tmp_path)]
        elif args[0] == 'display-message':
            rows = [native_meta(stage, generation=stage.get('generation', generation))]
            metadata_reads += 1
            if next_stage is not None:
                stage, next_stage = next_stage, None
            elif stage is redraw and metadata_reads == 6:
                stage = before
        elif args[0] == 'capture-pane':
            events.append('capture')
            rows = stage['lines']
            next_stage = stage.get('next_capture')
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == case['text']
        elif args[0] == 'paste-buffer':
            stage = case['view']
        else:
            assert args[0] in ('send-keys', 'if-shell')
            key = fixture_key(args)
            keys.append(key)
            events.append(key)
            stage = next(moves, None) or case.get('after', before)
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    monkeypatch.setenv('CODEX_HOME', str(tmp_path))
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    if 'typed' in case:
        skill = tmp_path / '.agents/skills/log'
        skill.mkdir(parents=True)
        (skill / 'SKILL.md').touch()
        @contextlib.contextmanager
        def admission(deadline):
            events.append('admit')
            yield dict(session='Fixture', pane_id='%1', incarnation=bridge._incarnation)
        result = await bridge.send_confirmed_input('%1', case['typed'], admission=admission,
            valid=lambda: True, claim=lambda: True, diagnostics=diagnostics)
    else:
        result = await bridge.submit_prompt('%1', case['text'], diagnostics=diagnostics)
    assert keys == [*case.get('keys', []), *(['C-m'] if should_enter else [])]
    assert_navigation_observations(events, stop_after_move=case.get('stop_after_move', False))
    if accepted:
        assert result == 'accepted'
    elif case.get('problem') == 'refused':
        assert result == 'refused' and diagnostics['reason'] == 'unsafe-slash-prefix'
    elif 'typed' in case:
        assert result == 'unknown' and diagnostics['reason'] == 'completion-mismatch'
    elif 'reason' in case:
        assert result == 'unknown' and diagnostics == {'reason': case['reason']}
    elif should_enter:
        assert result == 'unknown'
    else:
        assert result == case.get('problem', 'completion-mismatch' if case['selected'] else 'completion-unverified')


@pytest.mark.asyncio
@pytest.mark.parametrize('case,load,draw,clear', [
    ('desktop', 2, 3.5, .5), ('desktop', 0, 3, 3), ('refused', 0, 0, 0), ('deadline-given', 0, 3, 3),
], ids=['slow-to-draw-the-paste', 'slow-to-take-enter', 'enter-always-refused', 'deadline-given'])
async def test_a_slow_antigravity_has_time_to_show_the_paste_and_take_enter(
        monkeypatch, tmp_path, case, load, draw, clear):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    clock = 100.0
    monkeypatch.setattr(control, 'time', SimpleNamespace(monotonic=lambda: clock))
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'foreground_job', lambda view, editor: (view.process, 'fixture-birth'))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', 0)
    text = '\n'.join(f'Fixture line {line}' for line in range(1, 22))
    border = '─' * 80

    def screen(draft):
        return {'meta': ['1', '0', str(len('> ' + draft)), '1', 'agy'],
                'lines': [border, '> ' + draft, border, 'auto · Fixture · high']}

    empty, pasted = screen(''), screen('[Pasted text #1 +21 lines]')
    shown = upcoming = empty
    due = 0
    sent = []

    async def write(data, *, before_first=None):
        nonlocal clock, shown, upcoming, due
        if before_first is not None:
            before_first()
        clock += .05
        assert clock < 130, 'the send never ended'
        if clock >= due:
            shown = upcoming
        args = shlex.split(data.decode())
        rows = []
        if args[0] == 'display-message':
            rows = [native_meta(shown, generation='10')]
        elif args[0] == 'capture-pane':
            rows = shown['lines']
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
            clock += load
        elif args[0] == 'paste-buffer':
            sent.append('paste')
            upcoming, due = pasted, clock + draw
        else:
            assert args[0] == 'if-shell'
            sent.append(fixture_key(args))
            if case == 'refused':
                rows = [submission.KEY_REFUSED]
            else:
                upcoming, due = empty, clock + clear
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    if case == 'deadline-given':
        assert await bridge._composer_effect('%1', text, deadline=105, diagnostics=diagnostics) == 'unknown'
        assert clock < 105.5
        return
    result = await bridge.submit_prompt('%1', text, diagnostics=diagnostics)
    if case == 'refused':
        assert result == 'unknown' and diagnostics == {'reason': 'screen-changed-before-key'}
        assert sent[0] == 'paste' and set(sent[1:]) == {'C-m'}
    else:
        assert (result, sent) == ('accepted', ['paste', 'C-m']) and not diagnostics


@pytest.mark.asyncio
@pytest.mark.parametrize('representation,change', [
    ('literal', None), ('collapsed', None), ('wrapped', None), ('queue-stream', None),
    ('queue-stream', 'continued'), ('queue-stream', 'edited'), ('queue-stream', 'question'),
    ('collapsed', 'draft'), ('wrapped', 'trailing-space'),
    ('collapsed', 'pane'), ('collapsed', 'generation'), ('collapsed', 'approval'),
    ('collapsed', 'draft-spinner'), ('collapsed', 'clipped-draft-spinner'),
    ('literal', 'queue-edited'), ('literal', 'queue-approval'),
])
async def test_antigravity_retries_enter_after_a_spinner_only_change(monkeypatch, tmp_path, representation, change):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', .003)

    streaming = representation == 'queue-stream'
    text = 'Message reference' if representation == 'literal' or streaming else 'Message reference\n> Follow-up'
    draft_rows = {
        'literal': ['> ' + text],
        'queue-stream': ['> ' + text],
        'collapsed': ['> [Pasted text #1 +2 lines]'],
        'wrapped': ['> Message', '  reference', '> Follow-up'],
    }[representation]
    border = '─' * 60
    draft_spinner_changed = change in ('draft-spinner', 'clipped-draft-spinner')
    clipped_rows = 2 if change == 'clipped-draft-spinner' else 0
    if draft_spinner_changed:
        if not clipped_rows:
            text = '\n'.join(('Message reference', '⠃ Working…', border, '> Follow-up'))
        draft_rows = ['> Message reference', '⠃ Working…', border,
                      f'> [Pasted text #1 +{len(text.splitlines())} lines]']

    def snapshot(rows, *, clipped=0):
        queue = ['▸ Earlier', '▸ Pending'] if change in ('queue-edited', 'queue-approval') else []
        return {
            'meta': [str(len(queue) + len(rows) + 1 - clipped), '0', str(len(rows[-1])), '1', 'agy'],
            'lines': ['⠁ Working…', *queue, border, *rows, border, 'esc to cancel  plan · Fixture'][clipped:],
        }

    empty = snapshot(['> '])
    draft = snapshot(draft_rows, clipped=clipped_rows)
    if streaming:
        for frame in (empty, draft):
            frame['lines'].insert(0, '  Starting')
            frame['meta'][0] = '3'
    if change == 'approval':
        from question_screen import AGY_APPROVAL_CONTROLS
        draft['lines'].append(AGY_APPROVAL_CONTROLS)
    stage = empty
    generation = '10'
    attempts = []
    paste_count = 0

    async def write(data, *, before_first=None):
        nonlocal stage, generation, paste_count
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        rows = []
        if args[0] == 'display-message':
            metadata = native_meta(stage, generation=generation)
            if streaming:
                metadata += '\t'
            if change == 'pane' and attempts:
                fields = metadata.split('\t')
                fields[3] = '201'
                fields[-1] = fields[-1].replace(':200:', ':201:', 1)
                metadata = '\t'.join(fields)
            rows = [metadata]
        elif args[0] == 'capture-pane':
            rows = stage['lines']
            if change == 'trailing-space' and attempts and '-J' in args and stage is draft:
                rows = [*rows[:4], rows[4] + ' ', *rows[5:]]
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
        elif args[0] == 'paste-buffer':
            paste_count += 1
            stage = draft
        elif args[0] == 'if-shell':
            assert fixture_key(args) == 'C-m'
            attempts.append(args[4])
            if change == 'continued' or len(attempts) == 1:
                generation = '' if change == 'generation' else '11'
                bridge._approval_revisions['%1'] = 1
                if streaming:
                    draft['lines'][0] = '  More output'
                    if change == 'edited':
                        draft['lines'][3] = '> Other input'
                    if change == 'question':
                        from question_screen import AGY_APPROVAL_CONTROLS
                        draft['lines'].append(AGY_APPROVAL_CONTROLS)
                elif draft_spinner_changed:
                    draft['lines'][3 - clipped_rows] = '⠄ Working…'
                else:
                    draft['lines'][0] = '⠂ Working…'
                if change == 'draft':
                    draft['lines'][2] = '> [Pasted text #2 +2 lines]'
                if change == 'queue-edited':
                    draft['lines'][1] = '▸ Changed'
                if change == 'queue-approval':
                    from question_screen import AGY_APPROVAL_CONTROLS
                    draft['lines'].append(AGY_APPROVAL_CONTROLS)
                rows = [submission.KEY_REFUSED]
            else:
                stage = empty
        else:
            pytest.fail(f'unexpected tmux command: {args}')
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    result = await bridge.submit_prompt('%1', text, mode='queue' if streaming else None, diagnostics=diagnostics)
    assert paste_count == 1
    assert len(attempts) == (5 if change == 'continued' else 1 if change else 2)
    assert ',10:' in attempts[0]
    if change:
        assert result == 'unknown' and diagnostics == {'reason': 'screen-changed-before-key'}
    else:
        assert result == 'accepted' and not diagnostics
        assert ',11:' in attempts[1]


@pytest.mark.asyncio
async def test_claude_still_sends_a_paste_that_folds_after_enter_was_refused(monkeypatch, tmp_path):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', .003)
    text, border = 'First line\nSecond line\nThird line', '─' * 60

    def snapshot(*rows):
        return {'meta': [str(len(rows)), '0', str(len(rows[-1])), '1', 'claude'],
                'lines': [border, *rows, border, '  ? for shortcuts']}

    empty = stage = snapshot('❯ ')
    generation, keys, pastes = '10', [], []

    async def write(data, *, before_first=None):
        nonlocal stage, generation
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        rows = []
        if args[0] == 'display-message':
            rows = [native_meta(stage, generation=generation)]
        elif args[0] == 'capture-pane':
            rows = stage['lines']
        elif args[0] == 'paste-buffer':
            pastes.append(args)
            stage = snapshot('❯ First line', '  Second line', '  Third line')
        elif args[0] == 'if-shell':
            keys.append(fixture_key(args))
            if len(keys) == 1:
                stage, generation, rows = snapshot('❯ [Pasted text #1 +2 lines]'), '11', [submission.KEY_REFUSED]
            else:
                stage = empty
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    assert await bridge.submit_prompt('%1', text, diagnostics=diagnostics) == 'accepted', diagnostics
    assert keys == ['C-m', 'C-m'] and len(pastes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('key', ['Down', 'C-m'])
@pytest.mark.parametrize('race,reason', [
    ('output', 'screen-changed-before-key'), ('layout', 'screen-changed-before-key'),
    ('partial-output', 'screen-changed-before-key'),
    ('blocked', 'key-write-blocked'), ('partial', 'terminal-unavailable'),
])
async def test_cockpit_never_replays_a_key_after_its_screen_proof_is_lost(monkeypatch, tmp_path, key, race, reason):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    case = next(case for case in NATIVE_PROMPTS['agy']['cases'] if case['case'] == 'slash-select-exact-candidate')
    stage = NATIVE_PROMPTS['agy']['before']
    diagnostics = {}
    attempted, dispatched, writes, aborted = [], [], [], []
    actual_write = bridge._write_master
    real_write = os.write

    def drain():
        if attempted[-1] == key:
            if race == 'output':
                bridge._handle_line(b'%output %1 redraw')
            elif race == 'layout':
                bridge._handle_line('%pane-mode-changed %1')
            elif race == 'partial-output':
                bridge._buffer = b'%output %1 partial redraw'

    def os_write(fd, data):
        if fd != 100:
            return real_write(fd, data)
        writes.append(bytes(data))
        if race == 'blocked':
            raise BlockingIOError
        assert race == 'partial'
        return len(data) - 1

    def abort():
        aborted.append(True)
        bridge.master_fd = None
        bridge._pending_blocks.clear()
        bridge._bounded_blocks.clear()

    async def write(payload, *, before_first=None):
        nonlocal stage
        args = shlex.split(payload.decode())
        rows = []
        if args[0] == 'display-message':
            rows = [native_meta(stage, generation='10')]
        elif args[0] == 'capture-pane':
            rows = stage['lines']
        elif args[0] == 'paste-buffer':
            stage = case['view']
        elif args[0] == 'if-shell':
            attempted.append(fixture_key(args))
            assert before_first is not None
            if attempted[-1] == key:
                await actual_write(payload, before_first=before_first)
                pytest.fail('stale key write succeeded')
            before_first()
            dispatched.append(attempted[-1])
            stage = case['moves'][0]
        else:
            assert args[0] == 'load-buffer'
        composer_reply(bridge, args, rows)

    monkeypatch.setattr(bridge, '_read_ready', drain)
    monkeypatch.setattr(bridge, '_write_master', write)
    monkeypatch.setattr(bridge, '_abort_mobile_stream', abort)
    monkeypatch.setattr(os, 'write', os_write)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    assert await bridge.submit_prompt('%1', '/log', diagnostics=diagnostics) == 'unknown'
    # A partial write leaves the reason ambiguous; the detail says whether Enter went out.
    detail = {'detail': 'enter-attempted' if key == 'C-m' else 'enter-not-sent'} if race == 'partial' else {}
    assert diagnostics == {'reason': reason, **detail}
    assert attempted == (['Down', 'C-m'] if key == 'C-m' else ['Down'])
    assert dispatched == (['Down'] if key == 'C-m' else [])
    assert len(writes) == (1 if race in ('blocked', 'partial') else 0)
    assert aborted == ([True] if race == 'partial' else [])
    assert not bridge._pending_blocks and not bridge._bounded_blocks


def test_slash_grace_does_not_treat_an_unreadable_picker_as_absent(monkeypatch):
    now = 0
    monkeypatch.setattr(submission, 'time', SimpleNamespace(monotonic=lambda: now))
    wait = submission.SlashMenuWait('/log')
    border = '─' * 32
    metadata = native_meta({'meta': ['1', '0', '6', '1', 'claude']}, generation='10')
    literal = submission.frame(metadata, [border, '❯ /log', border], '%1')
    unreadable = submission.frame(metadata.replace('\t1\t0\t6', '\t2\t0\t6'),
                                  ['    /login  Switch accounts', border, '❯ /log', border], '%1')
    assert unreadable.selected and unreadable.selected_command is None
    assert not wait.ready(literal)
    now = submission.SLASH_MENU_WAIT
    assert wait.ready(literal)
    assert not wait.ready(unreadable)
    now *= 3
    assert not wait.ready(literal)


@pytest.mark.parametrize('harness', NATIVE_PROMPTS)
@pytest.mark.parametrize('command', ['/login', '/logout', '/clear', '/exit', '/quit'])
def test_a_sensitive_selection_cannot_complete_a_prefix(harness, command):
    draft = command[:-1]
    base = native_frame(NATIVE_PROMPTS[harness]['before'])
    view = replace(base, draft=draft, selected=True, selected_command=command, command_ends_at_cursor=True)
    assert submission.completion_problem(view, draft, operator=True) == 'completion-mismatch'
    assert submission.picker_key(view, draft, operator=True) is None
    assert not submission.ready(view, draft, operator=True)


@pytest.mark.asyncio
@pytest.mark.parametrize('successful', [True, False])
async def test_confirmed_input_uses_the_result_of_each_chunk(monkeypatch, tmp_path, successful):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    chunks = []

    async def write(data):
        chunks.append(data)
        pending = bridge._pending_blocks.popleft()
        asyncio.get_running_loop().call_soon(pending.set_result, control.CommandResult(
            ok=successful or len(chunks) == 1, lines=[]))

    monkeypatch.setattr(bridge, '_write_master', write)
    assert await bridge.send_input('%9', 'x' * 66, acknowledge=True) == ('accepted' if successful else 'unknown')
    assert len(chunks) == 2


@pytest.mark.asyncio
async def test_receipt_is_bound_to_pane_session_and_bridge_incarnation(tmp_path, capsys):
    sent = []

    async def record(*args, **kwargs):
        if 'valid' in kwargs:
            assert kwargs.pop('valid')()
        sent.append((args, kwargs))
        return 'accepted'

    replies = []

    async def reply(value):
        replies.append(value)

    peer = SimpleNamespace(send_json=reply)
    bridge = SimpleNamespace(panes={'%1': object()}, send_input=record, submit_prompt=record,
                             _closed=False, clients=(peer,), _incarnation='a' * 32,
                             config=SimpleNamespace(session='Fixture', tmux_bin='tmux'))
    manager = backend.SessionBridgeManager('tmux', history_dir=tmp_path)
    manager.states['Fixture'] = SimpleNamespace(bridge=bridge)
    packet = dict(type='input', session='Fixture', paneId='%1', incarnation='a' * 32, inputAck='1:1', data='\r')
    await manager.handle_message(peer, {'Fixture'}, dict(packet, incarnation='b' * 32))
    await manager.handle_message(peer, set(), packet)
    await manager.handle_message(peer, {'Fixture'}, packet)
    await manager.handle_message(peer, {'Fixture'}, dict(packet,type='submit-prompt',data='First\nSecond'))
    await manager.handle_message(peer, set(), dict(packet,type='submit-prompt',data='Never logged'))
    assert [entry['status'] for entry in replies] == ['refused', 'refused', 'accepted', 'accepted', 'refused']
    assert sent == [(('%1', '\r'), {'acknowledge': True}), (('%1','First\nSecond'), {'diagnostics': {}})]
    log = [json.loads(line.removeprefix('[orrery action] ')) for line in capsys.readouterr().err.splitlines()]
    for record in log:
        record.pop('timestamp')
    assert log == [
        dict(operation='submit-prompt', recipient='Fixture', status='accepted', confirmed=True, reason=None),
        dict(operation='submit-prompt', recipient='Fixture', status='refused', confirmed=False, reason='pane-not-attached'),
    ]



@pytest.mark.asyncio
async def test_refusal_reason_travels_with_the_receipt(tmp_path):
    """The cockpit cannot name a refusal the backend does not send."""
    replies = []

    async def reply(value):
        replies.append(value)

    async def refuse(pane, text, *, diagnostics=None, valid=None):
        assert valid()
        diagnostics['reason'] = 'input-not-found'
        return 'refused'

    async def accept(pane, text, *, diagnostics=None, valid=None):
        assert valid()
        return 'accepted'

    manager = backend.SessionBridgeManager('tmux', history_dir=tmp_path)
    peer = SimpleNamespace(send_json=reply)
    packet = dict(type='submit-prompt', session='Fixture', paneId='%1',
                  incarnation='a' * 32, inputAck='1:5', data='fixture text')
    for write in (refuse, accept):
        manager.states['Fixture'] = SimpleNamespace(bridge=SimpleNamespace(
            panes={'%1': object()}, submit_prompt=write, _closed=False, clients=(peer,), _incarnation='a' * 32,
            config=SimpleNamespace(session='Fixture', tmux_bin='tmux')))
        await manager.handle_message(peer, {'Fixture'}, packet)
    assert replies == [
        dict(type='input-ack', id='1:5', paneId='%1', status='refused', reason='input-not-found'),
        dict(type='input-ack', id='1:5', paneId='%1', status='accepted'),
    ]


@pytest.mark.asyncio
async def test_routing_report_separates_unconfirmed_delivery_from_refusal(capsys):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    app = web.Application()
    app.router.add_post('/telemetry/prompt-routing-failure', backend.log_unrouted_prompt)
    async with TestClient(TestServer(app)) as client:
        for reason in ('delivery-unconfirmed', 'delivered-not-cleared', 'dispatch-failed'):
            reply = await client.post('/telemetry/prompt-routing-failure',
                                      json={'recipient': 'Fixture', 'reason': reason})
            assert reply.status == 204
        reply = await client.post('/telemetry/prompt-routing-failure',
                                  json={'recipient': 'Fixture', 'reason': 'invented'})
        assert reply.status == 400
    log = [json.loads(line.removeprefix('[orrery action] ')) for line in capsys.readouterr().err.splitlines()]
    for record in log:
        record.pop('timestamp')
    assert log == [
        dict(operation='submit-prompt', recipient='Fixture', status='unknown',
             confirmed=False, reason='delivery-unconfirmed'),
        dict(operation='submit-prompt', recipient='Fixture', status='unknown',
             confirmed=False, reason='delivered-not-cleared'),
        dict(operation='submit-prompt', recipient='Fixture', status='refused',
             confirmed=False, reason='dispatch-failed'),
    ]


def test_input_readiness_uses_the_editor_and_rejects_selected_completions():
    def observe(lines, cursor, column):
        return submission.frame(f'/tmp/fixture.sock\t100\t%1\t200\t{cursor}\t0\t{column}\t1\tclaude',
                                lines, '%1')

    assert observe(['› \x1b[2mAsk Codex to do anything\x1b[0m'], 0, 2).empty
    assert not observe(['› \x1b[2mAsk Codex to do anything\x1b[0m'], 0, 27).empty
    assert not observe(['❯ ', '  unsent continuation'], 0, 2).empty
    assert not observe(['❯ human draft'], 0, 13).empty
    assert observe(['────────', '❯ \x1b[3mTry something\x1b[0m', '────────'], 1, 2).empty
    assert not observe(['────────', '❯ Try something', '────────'], 1, 2).empty
    assert observe(['────────', 'deepseek ❯', '────────'], 1, 11).empty
    assert not observe(['>', ''], 0, 2).empty
    assert not submission.frame('/tmp/fixture.sock\t100\t%1\t200\t0\t0\t2\t0\tclaude',
                                ['❯ '], '%1').empty
    assert observe(['────────', '> Auto mode: edits & safe commands auto-approved (shift+tab to cycle)',
                    '────────', 'auto · Gemini 4 Neon · low'], 1, 2).empty
    assert submission.ready(observe(['────────', '> first', '  second', '────────', 'auto · Gemini'], 2, 8),
                            'first\nsecond')
    assert not submission.ready(observe(['❯ ', 'fixture text'], 0, 2), 'fixture text')
    assert not submission.ready(observe(['Pasting…', '❯ fixture text'], 1, 14), 'fixture text')
    assert submission.ready(observe(['❯ first', 'Pasting…'], 1, 8), 'first\nPasting…')
    assert not submission.ready(observe(['enter/tab insert · esc close', '', '› @fixture.png'],
                                        2, 14), '@fixture.png')
    assert not submission.ready(observe(['enter insert · esc close', '', '› $fixture-skill'],
                                        2, 16), '$fixture-skill')
    assert not submission.ready(observe(['  ❯ picture.png', '────────', '❯ @picture.png'], 2, 14), '@picture.png')
    assert submission.ready(observe(['❯ check', '  @picture.png'], 1, 14), 'check\n\n@picture.png ')
    assert submission.ready(observe(['❯ [Pasted text #1 +3 lines]'], 0, 26), 'four\nposted\nfixture\nlines')


def test_named_claude_editor_distinguishes_queue_hint_from_an_unsent_draft():
    notice = '        ✔ Update installed · Restart to update'
    name = '──────────────────────── Fixture Agent ─'
    lower = '─────────────────────────────────────────'
    hint = 'Press up to edit queued messages'
    styled = '❯\xa0\x1b[7mP\x1b[0;2mress up to edit queued messages\x1b[0m'

    def observe(editor, column=2, upper=name):
        return submission.frame(
            f'/tmp/fixture.sock\t100\t%1\t200\t3\t0\t{column}\t1\t2.1.331',
            ['✻ Enchanting…', notice, upper, editor, lower, 'Context 35% used'], '%1',
        )

    assert observe(styled).empty
    assert not observe(styled, column=3).empty
    assert not observe(styled, upper='unframed output').empty
    assert observe(f'❯ {hint}').draft == hint
    assert submission.ready(observe(f'❯ {hint}'), hint)


@pytest.mark.parametrize('width', [110, 46, 34, 30, 26])
def test_claude_queue_and_interrupt_hints_can_be_clipped(width):
    def fit(line):
        return line if len(line) <= width else line[:width - 1] + '…'

    border = '─' * width
    hint = fit('❯ Press up to edit queued messages')[2:]
    footer = fit('  ⏵⏵ auto mode on · esc to interrupt')
    styled = f'\x1b[38;5;246m❯\xa0\x1b[7m\x1b[39m{hint[0]}\x1b[0;2m{hint[1:]}\x1b[0m'

    def observe(editor, column=2):
        return submission.frame(f'/tmp/fixture.sock\t100\t%1\t200\t2\t0\t{column}\t1\t2.1.340',
                                ['✻ Computing…', border, editor, border, footer], '%1')

    view = observe(styled)
    assert view.empty and view.running
    assert not observe(f'❯ {hint}').empty
    recalled = '❯ ORRERY Mail notice A'
    assert observe(recalled, len(recalled)).draft == recalled[2:]


def test_claude_paste_capsule_can_wrap_in_a_narrow_editor():
    border = '─' * 26
    frame = submission.frame('/tmp/fixture.sock\t100\t%1\t200\t3\t0\t8\t1\t2.1.340',
                             ['· Grooving…', border, '❯ [Pasted text #1 +5',
                              '  lines]', border, '  paste again to expand'], '%1')
    assert submission.ready(frame, 'Reference: Probe\n\n> Check the timeout.\n\nReply here.\nPlease.')


CLAUDE_BASH_RULE = '─' * 40


def claude_bash_screen(draft='echo test', *, framed=True, command='2.1.332'):
    prompt = '\x1b[38;5;203m!\x1b[39m ' + draft
    return submission.frame(
        f'/tmp/fixture.sock\t100\t%1\t200\t3\t0\t{2 + len(draft)}\t1\t{command}',
        ['', '\x1b[38;5;244m  ⏵⏵ auto mode on\x1b[39m',
         CLAUDE_BASH_RULE if framed else '', prompt,
         CLAUDE_BASH_RULE if framed else '', '  ? for shortcuts', ''], '%1')


def test_claude_shell_mode_marker_is_not_part_of_the_editor_draft():
    observed = claude_bash_screen()
    assert observed.editor == 'claude'
    assert observed.bash_mode
    assert observed.draft == 'echo test'
    assert submission.ready(observed, '! echo test')
    assert not submission.ready(observed, '! echo other')
    assert not submission.ready(observed, 'echo test')
    assert not submission.ready(observed, '!')


def test_claude_shell_mode_accepts_a_named_upper_border():
    name = '──────────────────────── Fixture Agent ─'
    observed = submission.frame(
        '/tmp/fixture.sock\t100\t%1\t200\t2\t0\t11\t1\tclaude',
        ['', name, '! echo test', CLAUDE_BASH_RULE, '  ? for shortcuts'], '%1')
    assert observed.editor == 'claude'
    assert observed.bash_mode
    assert observed.draft == 'echo test'
    assert submission.ready(observed, '! echo test')


def test_claude_shell_mode_is_not_inferred_from_an_unframed_line_or_a_plain_prompt():
    unframed = claude_bash_screen(framed=False, command='claude')
    assert not unframed.bash_mode
    assert not submission.ready(unframed, '! echo test')

    normal = submission.frame(
        '/tmp/fixture.sock\t100\t%1\t200\t1\t0\t11\t1\tclaude',
        [CLAUDE_BASH_RULE, '❯ echo test', CLAUDE_BASH_RULE], '%1')
    assert normal.editor == 'claude'
    assert not normal.bash_mode
    assert not submission.ready(normal, '! echo test')
    assert submission.ready(normal, 'echo test')


@pytest.mark.parametrize('draft,text,enters', [
    ('echo test', '! echo test', True),
    ('echo other', '! echo test', False),
    ('echo test', 'echo test', False),
])
def test_watcher_enters_only_a_verified_claude_shell_command(monkeypatch, tmp_path, draft, text, enters):
    empty = {'meta': ['1', '0', '2', '1', '2.1.332'],
             'lines': [CLAUDE_BASH_RULE, '❯ ', CLAUDE_BASH_RULE, '  ? for shortcuts']}
    shell = {'meta': ['3', '0', str(2 + len(draft)), '1', '2.1.332'],
             'lines': ['', '\x1b[38;5;244m  ⏵⏵ auto mode on\x1b[39m', CLAUDE_BASH_RULE,
                       '\x1b[38;5;203m!\x1b[39m ' + draft, CLAUDE_BASH_RULE,
                       '  ? for shortcuts']}
    stage = empty
    entered = []
    elapsed = 0.0

    def tmux(*args, input=None):
        nonlocal stage
        if args[0] == 'display-message':
            output = watcher_capture(args, native_meta(stage), stage['lines'])
        elif args[0] == 'load-buffer':
            assert input == text
            output = ''
        elif args[0] == 'paste-buffer':
            stage = shell
            output = ''
        elif args[0] == 'send-keys':
            entered.append(args[-1])
            stage = empty
            output = ''
        else:
            assert args[0] == 'delete-buffer'
            output = ''
        return subprocess.CompletedProcess(args, 0, output, '')

    def tick(seconds):
        nonlocal elapsed
        elapsed += seconds

    monkeypatch.setattr(submission, 'time', SimpleNamespace(monotonic=lambda: elapsed, sleep=tick))
    monkeypatch.setattr(submission, 'try_lock',
                        lambda _: os.open(tmp_path / 'pane.lock', os.O_CREAT | os.O_RDWR, 0o600))
    assert submission.submit(tmux, lambda: True, '%1', text) == ('accepted' if enters else 'unknown')
    assert entered == (['C-m'] if enters else [])


@pytest.mark.parametrize('command,lines', [
    ('codex', ['', '› ', CLAUDE_BASH_RULE, '! echo test', CLAUDE_BASH_RULE, '  ? for shortcuts']),
    ('node', ['  ╭' + '─' * 20 + '╮', '  │ ❯ ', '  ╰' + '─' * 20 + '╯',
              CLAUDE_BASH_RULE, '! echo test', CLAUDE_BASH_RULE]),
    ('python', ['', '❯ ', CLAUDE_BASH_RULE, '! echo test', CLAUDE_BASH_RULE]),
    ('agy', ['', '> ', CLAUDE_BASH_RULE, '! echo test', CLAUDE_BASH_RULE]),
])
def test_shell_marker_is_only_read_in_a_confirmed_claude_editor(command, lines):
    cursor = lines.index('! echo test')
    observed = submission.frame(
        f'/tmp/fixture.sock\t100\t%1\t200\t{cursor}\t0\t11\t1\t{command}', lines, '%1')
    assert not observed.bash_mode
    assert observed.draft != 'echo test'


@pytest.mark.parametrize('text', [
    'echo test',
    '! echo test',
    'ORRERY Mail notification: message from Fixture',
])
def test_watcher_refuses_a_shell_editor_before_loading_any_buffer(monkeypatch, text):
    screen = '\n'.join(['/tmp/fixture.sock\t100\t%1\t200\t1\t0\t2\t1\tclaude',
                        CLAUDE_BASH_RULE, '! ', CLAUDE_BASH_RULE, '  ? for shortcuts', ''])
    calls = []
    reasons = []

    def tmux(*args, input=None):
        calls.append(args[0])
        return subprocess.CompletedProcess(args, 0, screen, '')

    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    assert submission.submit(tmux, lambda: True, '%1', text, on_wait=reasons.append) == 'refused'
    assert reasons == ['editor_shell_mode']
    assert [name for name in calls if name in ('load-buffer', 'paste-buffer', 'send-keys')] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('text', [
    'echo test',
    '! echo test',
    'ORRERY Mail notification: message from Fixture',
])
async def test_cockpit_refuses_a_shell_editor_before_loading_any_buffer(monkeypatch, tmp_path, text):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    lines = [CLAUDE_BASH_RULE, '! ', CLAUDE_BASH_RULE, '  ? for shortcuts']
    metadata = '/tmp/fixture.sock\t100\t%1\t200\t1\t0\t2\t1\tclaude'
    calls = []

    async def write(data):
        args = shlex.split(data.decode())
        calls.append(args[0])
        rows = [metadata] if args[0] == 'display-message' else lines if args[0] == 'capture-pane' else []
        pending = bridge._pending_blocks.popleft()
        pending.set_result(control.CommandResult(ok=True, lines=rows))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    assert await bridge.submit_prompt('%1', text, diagnostics=diagnostics) == 'refused'
    assert diagnostics['reason'] == 'editor-shell-mode'
    assert [name for name in calls if name in ('load-buffer', 'paste-buffer', 'send-keys')] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('draft,enters,result', [
    ('echo test', True, 'accepted'),
    ('echo other', False, 'unknown'),
])
async def test_cockpit_enters_a_verified_claude_shell_command(monkeypatch, tmp_path, draft, enters, result):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'TIMEOUT', 1)
    text = '! echo test'
    empty = {'meta': ['1', '0', '2', '1', '2.1.332'],
             'lines': [CLAUDE_BASH_RULE, '❯ ', CLAUDE_BASH_RULE, '  ? for shortcuts']}
    shell = {'meta': ['3', '0', str(2 + len(draft)), '1', '2.1.332'],
             'lines': ['', '\x1b[38;5;244m  ⏵⏵ auto mode on\x1b[39m', CLAUDE_BASH_RULE,
                       '\x1b[38;5;203m!\x1b[39m ' + draft, CLAUDE_BASH_RULE,
                       '  ? for shortcuts']}
    stage = empty
    entered = []

    async def write(data, *, before_first=None):
        nonlocal stage
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        rows = []
        if args[0] == 'display-message':
            rows = [native_meta(stage)]
        elif args[0] == 'capture-pane':
            rows = stage['lines']
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
        elif args[0] == 'paste-buffer':
            stage = shell
        elif args[0] == 'send-keys':
            entered.append(args[-1])
            stage = empty
        else:
            assert args[0] == 'delete-buffer'
        pending = bridge._pending_blocks.popleft()
        pending.set_result(control.CommandResult(ok=True, lines=rows))

    monkeypatch.setattr(bridge, '_write_master', write)
    assert await bridge.submit_prompt('%1', text) == result
    assert entered == (['C-m'] if enters else [])


WRAPPED_SHELL_PID = 4100


def wrapped_shell_meta(snapshot):
    return '\t'.join(['/tmp/fixture.sock', '100', '%1', str(WRAPPED_SHELL_PID), *snapshot['meta']])


def wrapped_shell_rule(width):
    return '─' * width


def wrapped_shell_screen(text, *, command='bash', width=44):
    body = text[1:]
    rows = ['! ' + body[:width - 2]]
    rest = body[width - 2:]
    while rest:
        rows.append(rest[:width])
        rest = rest[width:]
    rule = wrapped_shell_rule(width)
    return {'meta': [str(len(rows)), '0', str(len(rows[-1])), '1', command],
            'lines': [rule, *rows, rule, '  ? for shortcuts']}


def wrapped_empty_normal(command='bash', width=44):
    rule = wrapped_shell_rule(width)
    return {'meta': ['1', '0', '2', '1', command],
            'lines': [rule, '❯ ', rule, '  ? for shortcuts']}


def wrapped_empty_shell(command='bash', width=44):
    rule = wrapped_shell_rule(width)
    return {'meta': ['1', '0', '2', '1', command],
            'lines': [rule, '! ', rule, '  ? for shortcuts']}


def wrapped_process_table(comm, shell='bash'):
    return (f'{WRAPPED_SHELL_PID} 1 {WRAPPED_SHELL_PID} {WRAPPED_SHELL_PID} pts/9 Ss {shell}\n'
            f'{WRAPPED_SHELL_PID + 1} {WRAPPED_SHELL_PID} {WRAPPED_SHELL_PID} '
            f'{WRAPPED_SHELL_PID} pts/9 S+ {comm}\n')


def install_wrapped_process(monkeypatch, *, confirmed, shell='bash'):
    table = wrapped_process_table('claude' if confirmed else 'sleep', shell)
    monkeypatch.setattr(submission._core, 'process_columns', lambda *args: table)
    monkeypatch.setattr(submission._core, 'editor_has_terminal_input', lambda pid, tty: True)


def test_wrapped_shell_shell_mode_needs_a_confirmed_foreground_editor():
    text = '! echo ' + 'x' * 100
    screen = wrapped_shell_screen(text)
    observed = submission.frame(wrapped_shell_meta(screen), screen['lines'], '%1')
    assert observed.bash_mode and observed.editor == 'claude'
    assert not observed.wrapped_editor
    assert not submission.ready(observed, text)
    assert submission.ready(replace(observed, wrapped_editor=True), text)
    assert not submission.ready(replace(observed, wrapped_editor=True), '! echo other')


def run_wrapped_watcher(monkeypatch, tmp_path, *, text, shell='bash', width=44,
                        confirmed=True, initial=None):
    stage = initial or wrapped_empty_normal(shell, width)
    shell_screen = wrapped_shell_screen(text, command=shell, width=width)
    entered, reasons, calls = [], [], []

    def tmux(*args, input=None):
        nonlocal stage
        calls.append(args[0])
        if args[0] == 'display-message':
            output = watcher_capture(args, wrapped_shell_meta(stage), stage['lines'])
        elif args[0] == 'load-buffer':
            assert input == text
            output = ''
        elif args[0] == 'paste-buffer':
            stage = shell_screen
            output = ''
        elif args[0] == 'send-keys':
            entered.append(args[-1])
            stage = wrapped_empty_normal(shell, width)
            output = ''
        else:
            assert args[0] == 'delete-buffer'
            output = ''
        return subprocess.CompletedProcess(args, 0, output, '')

    install_wrapped_process(monkeypatch, confirmed=confirmed, shell=shell)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    result = submission.submit(tmux, lambda: True, '%1', text, on_wait=reasons.append)
    return result, entered, reasons, calls


async def run_wrapped_cockpit(monkeypatch, tmp_path, *, text, shell='bash', width=44,
                              confirmed=True, initial=None):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'TIMEOUT', 1)
    stage = initial or wrapped_empty_normal(shell, width)
    shell_screen = wrapped_shell_screen(text, command=shell, width=width)
    entered, calls = [], []

    async def write(data, *, before_first=None):
        nonlocal stage
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        calls.append(args[0])
        rows = []
        if args[0] == 'display-message':
            rows = [wrapped_shell_meta(stage)]
        elif args[0] == 'capture-pane':
            rows = stage['lines']
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
        elif args[0] == 'paste-buffer':
            stage = shell_screen
        elif args[0] == 'send-keys':
            entered.append(args[-1])
            stage = wrapped_empty_normal(shell, width)
        else:
            assert args[0] == 'delete-buffer'
        pending = bridge._pending_blocks.popleft()
        pending.set_result(control.CommandResult(ok=True, lines=rows))

    install_wrapped_process(monkeypatch, confirmed=confirmed, shell=shell)
    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    result = await bridge.submit_prompt('%1', text, diagnostics=diagnostics)
    return result, entered, calls, diagnostics


@pytest.mark.parametrize('command', ['bash', 'zsh'])
@pytest.mark.parametrize('width', [44, 100])
def test_wrapped_shell_shell_mode_watcher_enters_once(monkeypatch, tmp_path, command, width):
    text = '! echo ' + 'x' * 100
    result, entered, _, _ = run_wrapped_watcher(
        monkeypatch, tmp_path, text=text, shell=command, width=width, confirmed=True)
    assert result == 'accepted'
    assert entered == ['C-m']


@pytest.mark.asyncio
@pytest.mark.parametrize('command', ['bash', 'zsh'])
@pytest.mark.parametrize('width', [44, 100])
async def test_wrapped_shell_shell_mode_cockpit_enters_once(monkeypatch, tmp_path, command, width):
    text = '! echo ' + 'x' * 100
    result, entered, _, _ = await run_wrapped_cockpit(
        monkeypatch, tmp_path, text=text, shell=command, width=width, confirmed=True)
    assert result == 'accepted'
    assert entered == ['C-m']


def test_wrapped_shell_shell_mode_without_claude_sends_no_enter(monkeypatch, tmp_path):
    text = '! echo ' + 'x' * 100
    result, entered, _, _ = run_wrapped_watcher(
        monkeypatch, tmp_path, text=text, confirmed=False)
    assert result == 'unknown'
    assert entered == []


@pytest.mark.asyncio
async def test_wrapped_shell_shell_mode_without_claude_cockpit_sends_no_enter(monkeypatch, tmp_path):
    text = '! echo ' + 'x' * 100
    result, entered, _, _ = await run_wrapped_cockpit(
        monkeypatch, tmp_path, text=text, confirmed=False)
    assert result == 'unknown'
    assert entered == []


def test_wrapped_shell_shell_mode_refuses_text_before_paste(monkeypatch, tmp_path):
    result, _, reasons, calls = run_wrapped_watcher(
        monkeypatch, tmp_path, text='echo test', confirmed=True,
        initial=wrapped_empty_shell())
    assert result == 'refused'
    assert reasons == ['editor_shell_mode']
    assert not {'load-buffer', 'paste-buffer', 'send-keys'} & set(calls)


@pytest.mark.asyncio
async def test_wrapped_shell_shell_mode_cockpit_refuses_text_before_paste(monkeypatch, tmp_path):
    result, _, calls, diagnostics = await run_wrapped_cockpit(
        monkeypatch, tmp_path, text='echo test', confirmed=True,
        initial=wrapped_empty_shell())
    assert result == 'refused'
    assert diagnostics['reason'] == 'editor-shell-mode'
    assert not {'load-buffer', 'paste-buffer', 'send-keys'} & set(calls)


@pytest.mark.parametrize('flag,command,text,allowed', [
    ('', 'claude', 'first\nsecond', True),
    ('', 'codex', 'first\nsecond', True),
    ('', 'bash', 'one line', True),
    ('', 'bash', 'first\nsecond', False),
    ('', '/bin/-zsh', 'first\rsecond', False),
    ('', 'fish', 'first\tsecond', False),
    ('', 'sh', 'a\x1b[A', False),
    ('', '', 'first line', False),
    ('0', 'claude', 'one line', False),
    ('1', 'claude', 'first\nsecond', True),
])
def test_paste_mode_uses_tmux_flag_when_available(flag, command, text, allowed):
    metadata = f'/tmp/fixture.sock\t100\t%1\t200\t0\t0\t2\t{flag}\t{command}'
    empty = submission.frame(metadata, ['❯ '], '%1')
    assert (empty.empty and empty.allows_paste(text)) == allowed
    pasted = submission.frame(metadata, ['❯ [Pasted text #1 +1 line]'], '%1')
    assert submission.ready(pasted, text) == allowed


@pytest.mark.parametrize('initial,expected', [('❯ ', 'unknown'), ('❯ Human draft', 'refused')])
def test_watcher_never_sends_enter_without_visible_paste(monkeypatch, initial, expected):
    commands=[]
    def command(*args,input=None):
        commands.append(args[0])
        screen='/tmp/fixture.sock\t100\t%1\t200\t0\t0\t2\t1\tclaude\n'+initial+'\n'
        return subprocess.CompletedProcess(args,0,screen,'')
    monkeypatch.setattr(submission,'try_lock',lambda _:os.open(os.devnull,os.O_RDONLY))
    assert submission.submit(command,lambda:True,'%1','Hidden fixture',deadline=time.monotonic()+.15)==expected
    assert ('paste-buffer' in commands)==(expected=='unknown')
    assert 'send-keys' not in commands


def test_watcher_refuses_multiline_in_a_legacy_shell_before_loading_buffer(monkeypatch):
    def command(*args, input=None):
        assert args[0] == 'display-message', args
        screen = '/tmp/fixture.sock\t100\t%1\t200\t0\t0\t2\t\tbash\n❯ \n'
        return subprocess.CompletedProcess(args, 0, screen, '')

    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    assert submission.submit(command, lambda: True, '%1', 'first\nsecond') == 'refused'


@pytest.mark.asyncio
@pytest.mark.parametrize('path', ['cockpit', 'watcher'])
@pytest.mark.parametrize('editor,draft,selected,accepted', [
    ('claude', '/log', '/log', True),
    ('claude', '/log', '/login', False),
    ('claude-queue', 'A second prompt', '', True),
    ('claude-wrapped', '/compact', '/compact', True),
    ('claude-wrapped', '/compact', '/compact-later', False),
    ('codex', '/compact', '/compact', True),
    ('codex', '/comp', '/compact', False),
    ('codex-skill', '$log', '$log', True),
    ('codex-skill', '$log', '$login', False),
])
async def test_real_tmux_submission_observes_the_native_editor(
        tmp_path, monkeypatch, path, editor, draft, selected, accepted):
    tmux = shutil.which('tmux')
    if tmux is None:
        pytest.skip('tmux unavailable')
    recorder = tmp_path / 'record.py'
    entered = tmp_path / 'entered'
    recorder.write_text(r"""
import os, sys, tty
from pathlib import Path

tty.setraw(0)
editor, selected, record = sys.argv[1:]
border = '─' * 24
prompt = '›' if editor.startswith('codex') else '❯'

def show(draft='', menu=False, queued=False):
    if editor == 'claude-queue':
        if queued:
            draft = '\x1b[7mP\x1b[0;2mress up to edit queued messages\x1b[0m'
        rows = ['✻ Enchanting…', '        ✔ Update installed · Restart to update',
                f'{border} FixtureAgent ─', f'{prompt} {draft}', border,
                '  fixture-model | Sonnet | ctx: 35% used']
        caret = 4
    elif editor in ('claude', 'claude-wrapped'):
        rows = ([f'  ❯ {selected}  description'] if menu else [])
        if menu and editor == 'claude-wrapped':
            # A narrow pane wraps long descriptions under their option.
            rows += ['              that continues on the next row',
                     '    /fixture-skill  another long description',
                     '                    that wraps as well']
        rows += [border, f'{prompt} {draft}', border]
        caret = len(rows) - 1
    else:
        rows = []
        if menu and editor == 'codex-skill':
            rows = [f'\x1b[1;7m› {selected[1:]}  [Skill] fixture skill\x1b[0m', '',
                    '  enter insert · esc close', '']
        elif menu:
            rows = [f'\x1b[1;7m› {selected}  description\x1b[0m', '']
        rows += [f'{prompt} {draft}', '', '  gpt-fixture default · Context 100% left']
        caret = len(rows) - 2
    column = 3 if queued else len(draft) + 3
    frame = '\x1b[2J\x1b[H' + '\r\n'.join(rows) + f'\x1b[{caret};{column}H'
    os.write(1, frame.encode())

os.write(1, b'\x1b[?2004h')
show()
raw = bytearray()
while not raw.endswith(b'\x1b[201~'):
    raw.extend(os.read(0, 4096))
assert raw.startswith(b'\x1b[200~')
draft = raw[6:-6].decode()
show(draft, menu=True)
assert os.read(0, 1) == b'\r'
if editor == 'codex-skill':
    if selected != draft:
        Path(record).touch()
        raise AssertionError('wrong skill received Enter')
    show(draft + ' ')
    assert os.read(0, 1) == b'\r'
Path(record).touch()
show(queued=editor == 'claude-queue')
while os.read(0, 1):
    pass
""")
    monkeypatch.setattr(submission, 'TIMEOUT', 2)
    env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'LC_ALL')}
    env['LC_CTYPE'] = 'C.UTF-8'
    with tempfile.TemporaryDirectory(prefix='orrery-sl-', dir='/tmp') as temp:
        argv = [tmux, '-S', str(Path(temp).resolve() / 'tmux.sock'), '-f', '/dev/null']
        wrapper = tmp_path / 'tmux'
        wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(
            ['env', 'LC_CTYPE=C.UTF-8', *argv]) + ' "$@"\n')
        wrapper.chmod(0o700)

        def call(*args, input=None):
            return subprocess.run([*argv, *args], env=env, timeout=5, input=input,
                                  capture_output=True, text=True)

        cmd = shlex.join([sys.executable, str(recorder), editor, selected, str(entered)])
        assert call('new-session', '-d', '-s', 'Fixture', cmd).returncode == 0
        bridge = control.TmuxControlBridge(control.ControlConfig(
            '127.0.0.1', 0, 'Fixture', str(wrapper), history_dir=tmp_path / 'history'))
        try:
            await bridge.start()
            pane = next(iter(bridge.panes))

            async def wait_for_editor():
                while True:
                    view = await asyncio.to_thread(submission.capture, call, pane)
                    if view and view.empty:
                        return view
                    await asyncio.sleep(.025)

            before = await asyncio.wait_for(wait_for_editor(), timeout=6)
            if path == 'cockpit':
                result = await bridge.submit_prompt(pane, draft)
            else:
                result = await asyncio.to_thread(submission.submit, call, lambda: True, pane, draft)
            rejected = 'completion-mismatch' if path == 'cockpit' else 'unknown'
            if accepted and selected and not before.has_output_generation:
                assert result == 'unknown' and not entered.exists()
            else:
                assert result == ('accepted' if accepted else rejected)
                assert entered.exists() == accepted
        finally:
            await bridge.stop()
            call('kill-server')


@pytest.mark.asyncio
@pytest.mark.parametrize('composer_first', [True, False])
async def test_real_tmux_prompt_keeps_the_entire_paste_with_its_enter(tmp_path, monkeypatch, composer_first):
    tmux=shutil.which('tmux')
    if tmux is None:
        pytest.skip('tmux unavailable')
    log=tmp_path/'typed'
    release=tmp_path/'release-first-paste'
    recorder=tmp_path/'record.py'
    recorder.write_text(r"""
import json,os,select,sys,tty
from pathlib import Path

tty.setraw(0)
os.write(1,b'\x1b[?2004h'+ '❯ '.encode())
start,end=b'\x1b[200~',b'\x1b[201~'
release=Path(sys.argv[2])
first=True
with open(sys.argv[1], 'w', buffering=1) as out:
    while True:
        raw=bytearray()
        while end not in raw:
            chunk=os.read(0,4096)
            if not chunk:
                sys.exit(0)
            raw.extend(chunk)
        framed,_,early=raw.partition(end)
        assert framed.startswith(start) and not early, 'Input arrived before the editor rendered the paste'
        text=framed[len(start):].decode()
        os.write(1,'\r\x1b[2KPasting…'.encode())
        if first:
            # Keep the first draft unrendered until the competing sender has
            # reached the actual pane lock. Any key in this phase is premature.
            while not release.exists():
                readable,_,_=select.select([0],[],[],.02)
                assert not readable, 'Input arrived while the editor was still pasting'
            first=False
        view='[Pasted text #1 +3 lines]' if '\n' in text else text
        os.write(1,('\r\x1b[2K❯ '+view).encode())
        assert os.read(0,1)==b'\r'
        print(json.dumps(text),file=out)
        os.write(1,'\r\x1b[2K❯ '.encode())
""")
    # This deliberately stalls the editor for the test coordinator. The live
    # submission timeout is exercised separately, without a competing writer.
    fixture_timeout=20
    monkeypatch.setattr(submission,'TIMEOUT',fixture_timeout)
    loop=asyncio.get_running_loop()
    lock_contended=asyncio.Event()
    try_lock=submission.try_lock

    def observe_lock(frame):
        lock=try_lock(frame)
        if lock is None:
            loop.call_soon_threadsafe(lock_contended.set)
        return lock

    monkeypatch.setattr(submission,'try_lock',observe_lock)
    env={k:v for k,v in os.environ.items() if k not in ('TMUX','TMUX_PANE')}
    env['LC_CTYPE']='C.UTF-8'
    env.pop('LC_ALL',None)
    with tempfile.TemporaryDirectory(prefix='orrery-ct-', dir='/tmp') as temp:
        wrapper=tmp_path/'tmux'
        env['TMUX_TMPDIR']=str(Path(temp).resolve())
        argv=[tmux,'-L','orrery-compose-test','-f','/dev/null']
        wrapper.write_text('#!/bin/sh\nexec '+shlex.join(
            ['env','TMUX_TMPDIR='+env['TMUX_TMPDIR'],*argv])+' "$@"\n')
        wrapper.chmod(0o700)

        def call(*args, input=None):
            return subprocess.run([*argv,*args],env=env,capture_output=True,text=True,timeout=5,input=input)

        editor=shlex.join([sys.executable,str(recorder),str(log),str(release)])
        assert call('new-session','-d','-s','Fixture',editor).returncode==0
        bridge=control.TmuxControlBridge(control.ControlConfig('127.0.0.1',0,'Fixture',str(wrapper),history_dir=tmp_path/'history'))
        writers=[]
        try:
            await bridge.start()
            pane=next(iter(bridge.panes))
            text='Aだね\n'+'second line '*2500
            note='Synthetic Mail notice'

            async def wait_for_view(value, writer=None):
                screen=''

                async def observe():
                    nonlocal screen
                    while True:
                        result=await asyncio.to_thread(call,'capture-pane','-p','-t',pane)
                        assert result.returncode==0,result.stderr
                        screen=result.stdout
                        if value in screen:
                            return
                        if writer is not None and writer.done():
                            pytest.fail(f'Writer returned {writer.result()!r} before {value!r}: {screen!r}')
                        await asyncio.sleep(.02)

                try:
                    await asyncio.wait_for(observe(),timeout=fixture_timeout/2)
                except asyncio.TimeoutError:
                    pytest.fail(f'Terminal did not show {value!r}. Last capture: {screen!r}')

            async def wake():
                return await asyncio.to_thread(submission.submit,call,lambda:True,pane,note)

            await wait_for_view('❯')
            if composer_first:
                user=asyncio.create_task(bridge.submit_prompt(pane,text))
                writers.append(user)
                await wait_for_view('Pasting…', user)
                assert await wake()=='refused'
                await asyncio.wait_for(lock_contended.wait(),timeout=fixture_timeout/2)
                release.touch()
                assert await user=='accepted'
                assert await wake()=='accepted'
                expected=[text,note]
            else:
                mail=asyncio.create_task(wake())
                writers.append(mail)
                await wait_for_view('Pasting…', mail)
                user=asyncio.create_task(bridge.submit_prompt(pane,text))
                writers.append(user)
                await asyncio.wait_for(lock_contended.wait(),timeout=fixture_timeout/2)
                release.touch()
                assert await mail=='accepted'
                assert await user=='accepted'
                expected=[note,text]
            assert [json.loads(line) for line in log.read_text().splitlines()]==expected
        finally:
            release.touch(exist_ok=True)
            await asyncio.gather(*writers,return_exceptions=True)
            await bridge.stop()
            call('kill-server')


@pytest.mark.parametrize('styled,column,empty', [
    ('\x1b[39m❯\xa0\x1b[38;5;240mrun tests\x1b[39m', 2, True),
    ('\x1b[39m❯\xa0\x1b[38;5;240mrun tests\x1b[39m', 3, False),
    ('\x1b[39m❯\xa0\x1b[38;5;240m/rename\x1b[39m', 2, False),
    ('\x1b[39m❯\xa0run \x1b[38;5;240mtests\x1b[39m', 2, False),
    ('\x1b[39m❯\xa0\x1b[38;5;240mrun\x1b[39m tests', 2, False),
    ('\x1b[39m❯\xa0\x1b[38;5;63m/rename\x1b[39m \x1b[7m \x1b[0m\x1b[38;5;240m[name]\x1b[39m', 2, False),
    # Claude suggests a next prompt after a turn: dim text at the caret.
    ('\x1b[39m❯\xa0\x1b[2mrun the focused tests again\x1b[0m', 2, True),
    # A typed draft is never dim, wherever the caret is.
    ('\x1b[39m❯\xa0run the focused tests again', 2, False),
    ('\x1b[39m❯\xa0run the focused tests again', 29, False),
    # Typed text followed by a dim completion is still a draft.
    ('\x1b[39m❯\xa0run\x1b[2m the focused tests again\x1b[0m', 2, False),
])
def test_claude_prompt_suggestion_is_an_empty_editor(styled, column, empty):
    border = '─' * 24
    lines = [border, styled, border, '  fixture | Opus | ctx: 22% used']
    metadata = f'/tmp/fixture.sock\t100\t%1\t200\t1\t0\t{column}\t1\tclaude'
    assert submission.frame(metadata, lines, '%1').empty is empty


@pytest.mark.parametrize('version', ['2.1.337', '2.1.339'])
def test_claude_native_placeholder_and_same_text_draft(version):
    # tmux capture-pane -ep on WSL, cropped to the composer and its footer.
    path = Path(__file__).parent / 'fixtures/pane_claude_placeholder.json'
    captures = json.loads(path.read_text(encoding='utf-8'))[version]
    for case in ('startup', 'cleared'):
        view = native_frame(captures[case])
        assert view.editor == 'claude' and view.empty, case

    draft = captures['draft-home']
    view = native_frame(draft)
    typed = submission.SGR.sub('', draft['lines'][1]).partition('❯')[2].strip()
    assert typed and view.draft == typed and not view.empty


@pytest.mark.parametrize('suffix,column,draft', [
    ('  \x1b[38;5;246m<テーマ名> [プロジェクト]\x1b[39m', 7, '/log'),
    ('  \x1b[2m[optional arguments]\x1b[22m', 7, '/log'),
    ('  \x1b[38;5;246m<テーマ名> [プロジェクト]\x1b[39m', 22, '/log  <テーマ名> [プロジェクト]'),
    ('  <テーマ名> [プロジェクト]', 7, '/log  <テーマ名> [プロジェクト]'),
    ('  \x1b[38;5;2mcolored input\x1b[39m', 7, '/log  colored input'),
    (' project \x1b[38;5;246m[another argument]\x1b[39m', 15, '/log project [another argument]'),
])
def test_claude_slash_argument_hint_is_outside_the_draft(suffix, column, draft):
    border = '─' * 110
    styled = '\x1b[38;5;246m❯\xa0\x1b[38;5;153m/log\x1b[39m' + suffix
    rows = [border, styled, border, '  Fixture status | Opus | ctx: 22% used',
            '  ⏵⏵ auto mode on (shift+tab to cycle)']
    metadata = f'/tmp/fixture.sock\t100\t%1\t200\t1\t0\t{column}\t1\tclaude'
    assert submission.frame(metadata, rows, '%1').draft == draft


def test_claude_scrolled_draft_shows_only_its_end():
    # A tall draft scrolls inside Claude's frame and hides the prompt glyph.
    rows = ['\x1b[38;5;244m───\x1b[39m \x1b[2m↑ 3 more\x1b[0m \x1b[38;5;244m' + '─' * 20,
            '\x1b[39m  the middle of a long notification that wraps',
            '  and ends here. Fetch inbox to read the rest.',
            '\x1b[38;5;244m' + '─' * 24,
            '  fixture | Opus | ctx: 22% used']
    metadata = '/tmp/fixture.sock\t100\t%1\t200\t2\t0\t48\t1\tclaude'
    view = submission.frame(metadata, rows, '%1')
    assert view.scrolled and not view.empty
    text = ('ORRERY Mail notification: the start is hidden above, then '
            'the middle of a long notification that wraps and ends here. '
            'Fetch inbox to read the rest.')
    assert submission.ready(view, text)
    assert not submission.ready(view, 'A different prompt that ends elsewhere.')


def test_claude_scrolled_draft_with_a_named_border():
    # A named session draws its name at the right of the scrolled border.
    rows = ['─── ↑ 1 more ' + '─' * 20 + ' FixtureAgent ─',
            '  the middle of a long notification that wraps',
            '  and ends here. Fetch inbox to read the rest.',
            '─' * 40,
            '  fixture | Opus | ctx: 22% used']
    metadata = '/tmp/fixture.sock\t100\t%1\t200\t2\t0\t48\t1\tclaude'
    view = submission.frame(metadata, rows, '%1')
    assert view.scrolled and not view.empty
    assert submission.ready(view, 'ORRERY Mail notification: hidden start, then the middle of '
                            'a long notification that wraps and ends here. Fetch inbox to read the rest.')


@pytest.mark.parametrize('trailer', [
    ' ... Fetch inbox to read the rest.',
    ' Fetch inbox to read the rest.',
    ' Please call fetch_inbox to read it.',
    ' ... Call the ORRERY Mail fetch_inbox tool to read the rest.',
    ' Call the ORRERY Mail fetch_inbox tool to read the rest.',
    ' Please call the ORRERY Mail fetch_inbox tool to read it.',
])
def test_scrolled_notice_requires_visible_text_before_the_trailer(trailer):
    visible = 'Unique recorded notice text from the visible part.'
    prefix = 'ORRERY Mail notification: message from FixturePeer [normal]: '
    text = prefix + visible + trailer
    view = submission.Frame(Path('/tmp/fixture.sock'), 100, '%1', 200,
                            draft=trailer.strip(), waiting=False, scrolled=True, editor='claude')
    assert not submission.same_notice(view, text)
    assert submission.same_notice(replace(view, draft=visible + trailer), text)


def steer_screen(editor, draft='', *, active=True, overlay=''):
    boundary = '─' * 64
    prompt = {'agy': '> ', 'codex': '› ', 'dsh': '  ⌸ ❯ ',
              'hermes': '☤ ❯ ', 'claude': '❯ '}[editor]
    if editor == 'codex':
        rows = ['◦ Working (2s • esc to interrupt)' if active else '', overlay,
                prompt + draft, 'Model high · Context 98% left']
        cursor = 2
    else:
        status = {
            'agy': 'esc to cancel  auto · Fixture · high' if active else 'auto · Fixture · high',
            'claude': '  ⏵⏵ auto mode on' + (' · esc to interrupt' if active else ''),
            'dsh': '  esc to interrupt' if active else '',
            'hermes': '',
        }[editor]
        if editor == 'hermes':
            if not active:
                prompt = '❯ '
            overlay = ' ☤ Fixture │ ctx -- │ 52s │ ⏲ 0s' if not overlay else overlay
        rows = [overlay, boundary, prompt + draft, boundary, 'Model high', status]
        cursor = 2
    width = len(prompt + draft)
    return {'meta': [str(cursor), '0', str(width), '1', editor, ''], 'lines': rows}


# Spinner rows captured from a managed agy 1.5.28 turn: the thought title,
# with and without the elapsed time and cut at the pane width, a tool label, and
# a command before its first second.
AGY_1528_SPINNERS = [
    '⣟  The specified command duration exceeds the synchronous timeout threshold, forcing execution into the background... 1s',
    '⣷  The specified command duration exceeds the synchronous timeout threshold, forcing execution into the background. R...',
    '⣯  Running command...',
    '⡿  Running command... 1m 4s',
    '⣻  Managing tasks...',
    '⣷  Generating...',
    '⣟  Working...',
    '⣷  Loading...',
]


@pytest.mark.parametrize('editor,activity,tail', [
    ('codex', '• Working (2m 17s • esc to interrupt) · 1 background terminal running · /ps to …', []),
    ('agy', '⣯  Running command... 8s', []),
    ('agy', '', ['  ● [12:05:07] sleep 60 running', '─' * 64]),
    *[('agy', spinner, []) for spinner in AGY_1528_SPINNERS],
])
def test_steer_recognizes_working_chrome_from_managed_terminals(editor, activity, tail):
    screen = steer_screen(editor, active=False, overlay=activity)
    if editor == 'codex':
        screen['lines'][0:2] = [activity, '']
    else:
        screen['lines'][4:] = [*tail, 'accept-edits · Gemini 4 Neon (Low) · low']
    screen['meta'].extend(['0:100:%1:$1:@1:200:2:2:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    assert view.editor == editor and view.running


def codex_status(row):
    """Style one status row as Codex draws it: the elapsed time is dim."""
    return re.sub(r'\(([^()•]+ • )esc( to interrupt\).*)', '\x1b[2m(\\1\x1b[0;1mesc\x1b[0;2m\\2\x1b[0m', row)


# Codex 0.177.4 status layout, with anonymized work labels and derived suffix variants.
CODEX_QUOTED_SPINNERS = [
    '• Reviewing changes (17s • esc to interrupt)',
    '◦ Refining delegation naming filter (22m 53s • esc to interrupt) · 1 background terminal running · /ps to v…',
    '• Reviewing changes (17s • esc to interrupt) · 1 background terminal running · /ps to…',
    '• Checking the current changes (1m 12s • esc to interrupt) · 2 background terminals running · /ps to view · /stop to close',
]
CODEX_DYNAMIC_SPINNERS = [codex_status(row) for row in CODEX_QUOTED_SPINNERS]


@pytest.mark.parametrize('activity', CODEX_DYNAMIC_SPINNERS)
@pytest.mark.parametrize('tip', ['', '  └ Tip: Use /archive to archive the current session.'])
def test_codex_dynamic_status_is_work_for_normal_and_steer_capture(activity, tip):
    screen = steer_screen('codex', active=False)
    screen['lines'][0:2] = [activity, tip]
    assert submission.frame(native_meta(screen), screen['lines'], '%1').running
    screen['meta'].extend(['0:100:%1:$1:@1:200:2:2:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    assert view.running and view.steer_editor and view.steer_draft_visible


@pytest.mark.parametrize('activity,after', [
    ('  ' + CODEX_QUOTED_SPINNERS[0], ''),
    (CODEX_QUOTED_SPINNERS[0], '• Finished.'),
    (CODEX_QUOTED_SPINNERS[0], '  The completed command returned successfully.'),
    (CODEX_QUOTED_SPINNERS[0].replace('(17s', '(999s'), ''),
    (CODEX_QUOTED_SPINNERS[0].replace(' • esc to interrupt', ''), ''),
    (CODEX_QUOTED_SPINNERS[0].replace('interrupt)', 'interrupt your task)'), ''),
    (CODEX_QUOTED_SPINNERS[1].replace('/ps to v…', '/ps to invented…'), ''),
    ('• Compacting context (12s • esc to interrupt)', ''),
])
def test_codex_dynamic_work_does_not_authorize_steer_from_history_or_compaction(activity, after):
    screen = steer_screen('codex', active=False)
    screen['lines'][0:2] = [activity, after]
    normal = submission.frame(native_meta(screen), screen['lines'], '%1')
    assert normal.running == activity.startswith('• Compacting context ')
    screen['meta'].extend(['0:100:%1:$1:@1:200:2:2:80:24:0:0:0', ''])
    for row in (activity, codex_status(activity)):
        screen['lines'][0] = row
        assert not submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running


@pytest.mark.parametrize('status', [
    '• Reconnecting... 3/5 (1s • esc to interrupt)', '◦ Reconnecting to server… (25h 02m 03s • esc to interrupt)',
    '• Starting MCP servers (1/3): alpha, beta (2s • esc to interrupt)', '• Working (3s • esc to interrupt)'])
@pytest.mark.parametrize('details', [
    [], ['  └ Unexpected status 503: url: ws://127.0.0.1/v1/', '    responses, request id: sample']])
def test_codex_status_row_is_work_but_a_quote_of_it_is_not(status, details):
    def running(row):
        screen = steer_screen('codex', active=False)
        rows = [row, *details, '']
        screen['lines'][:1] = rows
        screen['meta'][0] = str(len(rows) + 1)
        return submission.frame(native_meta(screen), screen['lines'], '%1').running

    assert running(codex_status(status))
    # An answer: Codex dims only its bullet. Its later lines are indented.
    assert not running('\x1b[2m• \x1b[0m' + status[2:])
    assert not running('  ' + status)
    assert not running('  ' + codex_status(status))
    assert not running(re.sub(r'\([\dhms ]+ •', '(ctrl c •', codex_status(status)))
    assert not running('\x1b[2m• \x1b[0mThe screen showed ' + status[2:])


CODEX_PENDING = ('• Messages to be submitted after next tool call '
                 '(press esc to interrupt and send immediately)')


@pytest.mark.parametrize('editor', ['claude', 'codex', 'dsh', 'hermes', 'agy'])
@pytest.mark.parametrize('suffix', [
    [], ['• Messages to be submitted at end of turn', '  ↳ First'],
    [CODEX_PENDING], ['• Finished.', CODEX_PENDING, '  ↳ First'], [CODEX_PENDING, '  ↳ First'],
])
def test_compaction_steer_requires_complete_codex_chrome(editor, suffix):
    screen = steer_screen(editor, active=False)
    rows = ['◦ Compacting context (3s • esc to interrupt)', '  └ Making room to continue.', *suffix]
    screen['lines'][:1] = rows
    screen['meta'][0] = str(len(rows) + 1)
    y, _, x = screen['meta'][:3]
    screen['meta'].extend([f'0:100:%1:$1:@1:200:{y}:{x}:120:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    assert view.running == (editor == 'codex' and suffix in ([], [CODEX_PENDING, '  ↳ First']))


@pytest.mark.asyncio
@pytest.mark.parametrize('activity', [
    *CODEX_DYNAMIC_SPINNERS,
    '◦ Compacting context (3s • esc to interrupt)\n  └ Making room to continue.',
    '• Compacting context (51s • esc to interrupt) · 2 background terminals running · /ps to view · /stop to close'
    '\n  └ Making room to continue.\n' + CODEX_PENDING + '\n  ↳ First\n  ↳ Second',
    CODEX_DYNAMIC_SPINNERS[0] + '\n' + CODEX_PENDING + '\n  ↳ First',
])
async def test_codex_dynamic_status_dispatches_one_current_turn_key(monkeypatch, tmp_path, activity):
    original = steer_screen

    def captured_screen(editor, draft='', *, active=True, overlay=''):
        screen = original(editor, draft, active=active, overlay=overlay)
        if editor == 'codex' and active:
            screen['lines'][:1] = activity.splitlines()
            screen['meta'][0] = str(len(screen['lines']) - 2)
        return screen

    monkeypatch.setattr(sys.modules[__name__], 'steer_screen', captured_screen)
    result, diagnostics, writes, pasted = await run_steer_fixture(monkeypatch, tmp_path, 'codex', '')
    assert result == 'accepted', diagnostics
    assert writes == ['paste-buffer', 'C-m']
    assert pasted == 'Check timeout first'


@pytest.mark.parametrize('activity', [
    '  Noted (queued note one). Still waiting for sleep 40 to finish...',
    '○ Thought for 6.4s (The specified command duration exceeds the synchronous timeout threshold, forcing execution int...)',
    '⣷  The specified command duration exceeds the synchronous timeout threshold',
    '⣷',
])
def test_agy_steer_does_not_read_transcript_rows_as_a_spinner(activity):
    screen = steer_screen('agy', active=False, overlay=activity)
    screen['lines'][4:] = ['accept-edits · Gemini 4 Neon (Low) · low']
    screen['meta'].extend(['0:100:%1:$1:@1:200:2:2:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    assert view.editor == 'agy' and not view.running


def test_claude_steer_recognizes_the_spinner_when_a_draft_hides_the_interrupt_hint():
    busy = '\x1b[38;5;174m✻\x1b[39m Cascading… (22s · ↓ 2.3k tokens)'
    screen = steer_screen('claude', draft='Check timeout first', active=False, overlay=busy)
    cursor, mode, column, *_ = screen['meta']
    screen['meta'].extend([f'0:100:%1:$1:@1:200:{cursor}:{column}:80:24:{mode}:0:0', ''])
    assert submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running
    screen['lines'][0] = submission.SGR.sub('', busy)
    assert not submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running


@pytest.mark.parametrize('glyph', ['*', '·'])
def test_claude_steer_requires_styled_timed_spinner_for_list_markers(glyph):
    marker = f'\x1b[38;5;174m{glyph}\x1b[39m'
    label = ' Roosting… (11s · ↓ 104 tokens)'
    screen = steer_screen('claude', draft='Check timeout first', active=False, overlay=marker + label)
    cursor, mode, column, *_ = screen['meta']
    screen['meta'].extend([f'0:100:%1:$1:@1:200:{cursor}:{column}:80:24:{mode}:0:0', ''])
    assert submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running
    for row in (glyph + label, marker + ' Roosting…', marker + ' Cooked for 11s'):
        screen['lines'][0] = row
        assert not submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running


@pytest.mark.parametrize('marker, suffix, following, running', [
    ('\x1b[0m*', '', [], False),
    ('\x1b[1m·', ' · Done', [], False),
    ('\x1b[38;5;174m·\x1b[39m', ' · Done', [], False),
    ('\x1b[38;5;174m*', '', [], False),
    ('\x1b[38;5;174m\x1b[49m*\x1b[39m', '', [], True),
    ('\x1b[38;5;174m\x1b[49m·\x1b[39m', '', [], True),
    *[('\x1b[38;5;174m*\x1b[39m', '', ['  ⎿  Tip: Try this', '     ' + text], False)
      for text in ('Hooks need review', 'Press up to edit queued messages', 'unrelated output')],
    ('\x1b[38;5;174m*\x1b[39m', '', ['  ⎿  Tip: ' + 'x' * 70, '', '     continued'], False),
    *[('\x1b[38;5;174m*\x1b[39m', '', ['  ⎿  Tip: ' + 'x' * 70, '     ' + text], ok)
      for text, ok in [('Hooks need review', False), ('Press up to edit queued messages', False),
                       ('continued', True)]],
])
def test_claude_steer_list_marker_evidence(marker, suffix, following, running):
    draft = 'Check timeout first'
    label = ' Roosting' if following else ' Summary'
    screen = steer_screen('claude', draft=draft, active=False,
                          overlay=marker + label + '… (11s · ↓ 104 tokens' + suffix + ')')
    screen['lines'][1:1] = following
    cursor = screen['meta'][0] = str(2 + len(following))
    column = screen['meta'][2]
    screen['meta'].extend([f'0:100:%1:$1:@1:200:{cursor}:{column}:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    assert (view.running, submission.steer_key(view, (200, 'claude'), draft)) == (
        running, 'C-m' if running else None)


@pytest.mark.parametrize('notice', ['/restart to apply', 'Restart to update', 'Restart to u…'])
def test_claude_steer_update_notice_after_paste(notice):
    update = ' ' * 41 + '✔ Update installed · ' + notice
    label = ' Pouncing… (3m 52s · ↓ 12.2k tokens · thought for 1s)'
    marker = '\x1b[38;5;174m✶\x1b[39m'

    def capture(spinner, following, draft='Check timeout first', active=False):
        screen = steer_screen('claude', draft=draft, active=active, overlay=spinner)
        screen['lines'][1:1] = following
        cursor = str(2 + len(following))
        screen['meta'][0] = cursor
        column = screen['meta'][2]
        screen['meta'].extend([f'0:100:%1:$1:@1:200:{cursor}:{column}:80:24:0:0:0', ''])
        return submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)

    busy = marker + label
    assert capture(busy, [update], draft='', active=True).running
    assert not capture(busy, [update], draft='').running
    assert not capture(busy, [update], draft='held', active=True).empty
    for extra in ('Hooks need review', 'Press up to edit queued messages', '  ⎿  Running…', '● Done'):
        assert not capture(busy, [extra, update]).running
        assert not capture(busy, [extra]).running
    assert not capture(busy, [update + ' now']).running
    for row in ('✶' + label, marker + ' Pouncing…', marker + ' Worked for 2s',
                marker.replace('✶', '*') + ' Summary…'):
        assert not capture(row, [update]).running
    for glyph in ('✶', '*', '·'):
        assert capture(busy.replace('✶', glyph), [update]).running


def test_claude_steer_recognizes_a_spinner_above_a_wrapped_tip():
    spinner = '\x1b[38;5;174m✢\x1b[39m Forging… (10s · ↓ 132 tokens)'
    screen = steer_screen('claude', draft='Check timeout first', active=False, overlay=spinner)
    screen['lines'][1:1] = ['  ⎿  Tip: Use /config to change your default permission mode (including Plan',
                            '     Mode)']
    screen['meta'][0] = '4'
    column = screen['meta'][2]
    screen['meta'].extend([f'0:100:%1:$1:@1:200:4:{column}:80:24:0:0:0', ''])
    assert submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running
    screen['lines'][1] = 'Another response above the editor.'
    assert not submission.frame(native_meta(screen), screen['lines'], '%1', steer=True).running


@pytest.mark.parametrize('editor', ['agy', 'claude', 'codex', 'dsh', 'hermes'])
def test_steer_short_rows_require_real_newline(editor):
    first = 'STEER-CHECK Please write this line followed by STEER'
    if editor == 'hermes':
        first = '/steer ' + first + 'REC'
    last = 'EIVED.' if editor == 'hermes' else 'RECEIVED.'
    indent = '      ' if editor == 'dsh' else '' if editor == 'hermes' else '  '
    screen = steer_screen(editor, draft=first)
    screen['lines'].insert(3, indent + last)
    column = len(indent + last)
    screen['meta'][0:3] = ['3', '0', str(column)]
    screen['meta'].extend([f'0:100:%1:$1:@1:200:3:{column}:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    text = first + ('' if editor == 'hermes' else ' ') + last
    assert not submission.steer_draft_matches(view, text)
    assert submission.steer_draft_matches(view, first + '\n' + last)
    assert not submission.steer_draft_matches(view, first + '\n\n' + last)
    assert not submission.steer_draft_matches(view, text + ' changed')


@pytest.mark.parametrize('used_columns', [78, 79, 80])
@pytest.mark.parametrize('last', ['continue', 'x'])
def test_hermes_steer_margin_needs_independent_wrap_proof(used_columns, last):
    prompt = '☤ ❯ '
    first = '/steer ' + 'a' * (used_columns - len(prompt) - len('/steer '))
    screen = steer_screen('hermes', draft=first)
    screen['lines'].insert(3, last)
    column = len(last)
    screen['meta'][0:3] = ['3', '0', str(column)]
    screen['meta'].extend([f'0:100:%1:$1:@1:200:3:{column}:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    text = first + ' ' * (80 - used_columns) + last
    assert not submission.steer_draft_matches(view, text)
    assert not submission.steer_draft_matches(view, first + last)
    assert not submission.steer_draft_matches(view, first + '\n' + last)
    lines = screen['lines']
    joined = lines[:2] + [lines[2] + lines[3]] + lines[4:]
    view = submission.verified_wrap(view, lines, joined, 3)
    assert submission.steer_draft_matches(view, text) == (used_columns == 80)
    assert not submission.steer_draft_matches(view, first + '\n' + last)


def test_hermes_steer_ignores_a_wrapped_history_suggestion_after_the_caret():
    text = '/steer STEER-CHECK BronzeEuler long line: please copy this whole line exactly, then write STEER RECEIVED.'
    first, last = text[:76], text[76:]
    screen = steer_screen('hermes', draft=first)
    screen['lines'].insert(3, last + '\x1b[38;5;241m Add one more sentence from history')
    column = len(last)
    screen['meta'][0:3] = ['3', '0', str(column)]
    screen['meta'].extend([f'0:100:%1:$1:@1:200:3:{column}:80:24:0:0:0', ''])
    view = submission.frame(native_meta(screen), screen['lines'], '%1', steer=True)
    assert not submission.steer_draft_matches(view, text)
    assert not submission.steer_draft_matches(view, text + ' Add one more sentence from history')


@pytest.mark.parametrize('editor,rows,tail', [
    ('codex', ['• Queued follow-up inputs', '  ↳ Earlier', '  ↳ Check this', '    ⇧← edit last queued message'], []),
    pytest.param('codex', ['• Queued follow-up inputs', '  ↳ Earlier', '  ↳ Check this',
                          '    shift+← edit last queued message'], [], id='codex-ascii'),
    ('dsh', ['⏳ Queued · delivered after the turn', '↳ Earlier', '↳ Check this',
             'Alt+↑ Retract · Esc interrupts and holds the queue'], []),
    ('dsh', ['⏳ Queued · delivered after the turn', '↳ Earlier', '↳ Check this',
             'Alt+↑ Retract · Esc interrupts and', 'holds the queue'], []),
    ('agy', ['⣟  Generating...', '▸ Check this (alt+m to send immediately)', '─' * 64],
     ['─' * 64, 'Press up to edit queued messages          Gemini 3.1 Pro · low']),
])
def test_native_queue_proves_only_the_visible_tail(editor, rows, tail):
    if editor == 'dsh':
        assert submission.queued_prompt(editor, rows, tail) is None
        rows = [r for r in rows if 'Earlier' not in r]
    assert submission.queued_prompt(editor, rows, tail) == 'Check this'
    changed = [row.replace('Check this', 'Check…') for row in rows]
    assert submission.queued_prompt(editor, changed, tail) is None
    if editor == 'codex':
        assert submission.queued_prompt(editor, [row.replace('Earlier', 'Check this') for row in rows], tail) is None
    elif editor == 'agy':
        assert submission.queued_prompt(editor, [rows[0], '▸ Earlier', *rows[1:]], tail) is None
        assert submission.queued_prompt(editor, rows, []) is None
    if editor == 'dsh':
        assert submission.queued_prompt(editor, ['⚡ Steer · delivered next', '↳ Another', *rows], tail) is None


@pytest.mark.parametrize('spinner', AGY_1528_SPINNERS)
def test_agy_native_queue_follows_every_spinner_label(spinner):
    rows = [spinner, '▸ Check this (alt+m to send immediately)', '─' * 64]
    tail = ['─' * 64, 'Press up to edit queued messages          Gemini 3.1 Pro · low']
    assert submission.queued_prompt('agy', rows, tail) == 'Check this'
    assert submission.queued_prompt('agy', ['Noted (an earlier reply)...', *rows[1:]], tail) is None
    assert submission.queued_prompt('agy', ['  ' + spinner, *rows[1:]], tail) == 'Check this'


@pytest.mark.parametrize('continuation', [
    '    ↳ Next line',
    '    shift+← edit last queued message',
], ids=['item-arrow', 'edit-hint'])
def test_codex_queue_continuation_cannot_prove_the_last_item(continuation):
    rows = ['• Queued follow-up inputs', '  ↳ Earlier', '  ↳ First line',
            continuation, '    shift+← edit last queued message']
    assert submission.queued_prompt('codex', rows, []) is None


@pytest.mark.parametrize('width', [120, 200])
def test_codex_0172_multiline_capture_cannot_prove_the_last_item(width):
    capture = Path(__file__).with_name('fixtures') / f'codex-0.172-queue-{width}.txt'
    rows = capture.read_text(encoding='utf-8').splitlines()
    composer = rows.index('› Ask Codex to do anything')
    assert submission.queued_prompt('codex', rows[max(0, composer - 16):composer], []) is None


def test_codex_queue_with_upper_rule_keeps_working_proof():
    rows = ['• Working (2s • esc to interrupt)', '• Queued follow-up inputs',
            '  ↳ First', '  ↳ Second', '    shift+← edit last queued message', '─' * 64]
    assert submission.queued_prompt('codex', rows, []) == 'Second'
    assert submission._codex_running(rows, rows, steer=True)
    assert not submission._codex_running(rows[1:], rows[1:], steer=True)


@pytest.mark.parametrize('tip', [[], ['└ Tip: Shortcut']])
def test_agy_queue_with_mode_footer(tip):
    rule = '─' * 64
    tail = [rule, 'auto · Test · high']
    rows = ['⣯ Working...', *tip, '▸ Check this (alt+m to send immediately)', rule]
    assert submission.queued_prompt('agy', rows, tail) == 'Check this'
    assert submission.queued_prompt('agy', [row.replace('this', 'this ') for row in rows], tail) == 'Check this'
    assert submission.queued_prompt('agy', rows[:-1], tail) is None
    assert submission.queued_prompt('agy', [*rows[:-2], '▸ First', *rows[-2:]], tail) is None
    assert submission.queued_prompt('agy', rows, [rule, 'Unrelated']) is None


@pytest.mark.parametrize('rows,below,hint,running', [
    (['⣯  Running command... 3s', '└ Tip: Fixture', '▸ Check this (alt+m to send immediately)'], [],
     'Press up to edit queued messages', True),
    (['● Done'], ['  ● [12:05:07] sleep 60 running', '─' * 64], '? for shortcuts', False),
], ids=['waiting-message', 'background-command'])
def test_agy_hint_below_the_editor_tells_whether_the_turn_goes_on(rows, below, hint, running):
    rule = '─' * 64
    lines = [*rows, rule, '> ', rule, *below, f'{hint}      auto · Fixture · high']
    view = native_frame({'meta': [str(len(rows) + 1), '0', '2', '1', 'agy'], 'lines': lines})
    assert view.editor == 'agy' and view.running is running
    assert (submission.steer_unavailable(view, None, '') == 'turn-ended') is not running


def test_codex_queue_can_prove_single_line_after_multiline_item():
    rows = ['• Queued follow-up inputs', '  ↳ First line', '    Second line',
            '  ↳ Check this', '    shift+← edit last queued message', '']
    assert submission.queued_prompt('codex', rows, []) == 'Check this'


@pytest.mark.parametrize('hint', [
    ['  shift+← edit last queued message'],
    ['    shift+← edit last queued', 'message'],
], ids=['wrong-indent', 'incomplete'])
def test_codex_queue_requires_complete_indented_hint(hint):
    rows = ['• Queued follow-up inputs', '  ↳ Check this', *hint]
    assert submission.queued_prompt('codex', rows, []) is None


@pytest.mark.asyncio
@pytest.mark.parametrize('editor,mode,key', [
    ('agy', 'queue', 'M-m'), ('agy', 'send-immediately', 'C-m'),
    ('codex', '', 'C-m'), ('dsh', '', 'C-m'),
    ('hermes', '', 'C-m'), ('claude', '', 'C-m'),
])
async def test_host_steer_dispatches_one_non_interrupting_key(monkeypatch, tmp_path, editor, mode, key):
    result, diagnostics, writes, pasted = await run_steer_fixture(monkeypatch, tmp_path, editor, mode)
    assert result == 'accepted', diagnostics
    assert writes == ['paste-buffer', key]
    assert pasted == ('/steer ' if editor == 'hermes' else '') + 'Check timeout first'


@pytest.mark.asyncio
@pytest.mark.parametrize('editor,mode,failure,pastes', [
    ('agy', '', 'unknown-mode', False),
    ('agy', 'queue', 'queued', False),
    ('agy', 'queue', 'custom-binding', False),
    ('agy', 'queue', 'stale-proof', False),
    ('agy', 'queue', 'mode-reversed', True),
    ('agy', 'queue', 'proof-expired-before-paste-byte', False),
    ('agy', 'queue', 'proof-expired-before-key-byte', True),
    ('agy', 'queue', 'proof-reversed-before-paste-byte', False),
    ('agy', 'queue', 'proof-reversed-before-key-byte', True),
    ('agy', 'queue', 'proof-reversed-during-paste-foreground', False),
    ('agy', 'queue', 'proof-reversed-during-key-foreground', True),
    ('agy', 'queue', 'proof-reversed-at-server-paste', False),
    ('agy', 'queue', 'proof-reversed-at-server-key', True),
    ('agy', 'queue', 'partial-output-before-paste-byte', False),
    ('agy', 'queue', 'partial-output-before-key-byte', True),
    ('codex', '', 'plan-mode', False),
    ('codex', '', 'restart-before-paste', False),
    ('codex', '', 'turn-ended-after-paste', True),
    ('codex', '', 'turn-ended-before-key', True),
    ('codex', '', 'process-replaced-before-paste-byte', False),
    ('codex', '', 'process-replaced-before-key-byte', True),
    ('codex', '', 'partial-write-at-paste', False),
    ('codex', '', 'partial-write-at-key', True),
    ('dsh', '', 'modal-at-key', True),
    ('dsh', '', 'paste-summary', True),
    ('hermes', '', 'completion', True),
    ('hermes', '', 'question', False),
    ('claude', '', 'draft-changed', True),
    ('claude', '', 'pre-existing-spaces', False),
    ('claude', '', 'process-replaced', True),
    ('claude', '', 'incarnation-changed', True),
    ('claude', '', 'output-race-at-key', True),
    ('claude', '', 'output-race-before-first-byte', True),
])
async def test_host_steer_refuses_changed_or_unverified_state(monkeypatch, tmp_path, editor, mode, failure, pastes):
    result, diagnostics, writes, _ = await run_steer_fixture(monkeypatch, tmp_path, editor, mode, failure)
    if failure in ('restart-before-paste', 'proof-reversed-at-server-paste'):
        assert diagnostics == {'reason': 'steer-unavailable', 'detail': 'screen-busy'}
    if pastes:
        assert diagnostics['reason'] != 'steer-unavailable'
    assert result in ({'refused', 'unknown'} if pastes else {'refused'})
    assert writes in ([['paste-buffer'], ['paste-buffer', 'BSpace']] if pastes else [[]])


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['turn-ended-after-paste','clock-reset','prompt-changed','late-reset'])
async def test_host_steer_never_clears_a_different_turn(monkeypatch, tmp_path, failure):
    result, diagnostics, writes, _ = await run_steer_fixture(
        monkeypatch, tmp_path, 'codex', '', failure)
    assert result == 'unknown', diagnostics
    assert writes == ['paste-buffer']


@pytest.mark.asyncio
async def test_host_steer_preserves_an_edited_draft(monkeypatch, tmp_path):
    result, diagnostics, writes, _ = await run_steer_fixture(monkeypatch, tmp_path, 'claude', '', 'draft-changed')
    assert result == 'unknown', diagnostics
    assert writes == ['paste-buffer']


@pytest.mark.asyncio
@pytest.mark.parametrize('editor,mode,key', [('codex', '', 'C-m'), ('agy', 'queue', 'M-m')])
async def test_host_steer_waits_for_control_ack_and_does_not_emit_a_second_key(monkeypatch, tmp_path, editor, mode, key):
    result, _, writes, _ = await run_steer_fixture(monkeypatch, tmp_path, editor, mode, 'delay-ack')
    assert result == 'accepted'
    assert writes == ['paste-buffer', key]


@pytest.mark.asyncio
async def test_host_steer_records_which_condition_refused(monkeypatch, tmp_path):
    result, diagnostics, writes, _ = await run_steer_fixture(
        monkeypatch, tmp_path, 'claude', '', 'pre-existing-spaces')
    assert result == 'refused'
    assert writes == []
    assert diagnostics == {'reason': 'steer-unavailable', 'detail': 'draft-hidden'}


@pytest.mark.asyncio
async def test_host_steer_refuses_a_draft_wider_than_the_dsh_viewport(monkeypatch, tmp_path):
    result, diagnostics, writes, _ = await run_steer_fixture(
        monkeypatch, tmp_path, 'dsh', '', text='a' * 321)
    assert result == 'refused'
    assert diagnostics == {'reason': 'steer-unavailable', 'detail': 'draft-hidden'}
    assert writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('failure', ['verified-redraw-before-paste', 'verified-redraw-before-key'])
async def test_host_steer_rechecks_verified_redraw_before_writing(monkeypatch, tmp_path, failure, legacy):
    result, diagnostics, writes, _ = await run_steer_fixture(
        monkeypatch, tmp_path, 'codex', '', failure, legacy=legacy)
    assert result == 'accepted', diagnostics
    assert writes == ['paste-buffer', 'C-m']


@pytest.mark.asyncio
@pytest.mark.parametrize('editor', ['codex', 'dsh'])
@pytest.mark.parametrize('redraw', ['wrapped-caret-settling', 'wrapped-row-moved'])
async def test_host_steer_never_confirms_an_unproved_word_wrap(monkeypatch, tmp_path, editor, redraw):
    text = 'STEER-CHECK BronzeEuler long line: please copy this whole line exactly, then write STEER RECEIVED.'
    result, diagnostics, writes, _ = await run_steer_fixture(monkeypatch, tmp_path, editor, '', redraw, text=text)
    assert result == 'unknown', diagnostics
    assert writes == ['paste-buffer']


@pytest.mark.asyncio
@pytest.mark.parametrize('redraw', ['wsl-codex-capture', 'wsl-codex-repeated-redraw'])
async def test_host_steer_rejects_ambiguous_wsl_word_wrap(monkeypatch, tmp_path, redraw):
    text = 'STEER-CHECK NobleRamanujan long line: please copy this whole line exactly, then write STEER RECEIVED.'
    assert len(text) == 101
    result, diagnostics, writes, _ = await run_steer_fixture(monkeypatch, tmp_path, 'codex', '', redraw, text=text)
    assert result == 'unknown', (diagnostics, writes)
    assert writes == ['paste-buffer']


@pytest.mark.asyncio
async def test_host_steer_rechecks_a_wsl_codex_draft_before_clearing_it(monkeypatch, tmp_path):
    text = 'STEER-CHECK NobleRamanujan long line: please copy this whole line exactly, then write STEER RECEIVED.'
    result, diagnostics, writes, _ = await run_steer_fixture(
        monkeypatch, tmp_path, 'codex', '', 'wsl-codex-cleanup-redraw', text=text)
    assert result == 'unknown', diagnostics
    assert writes == ['paste-buffer']


@pytest.mark.parametrize('change,detail', [
    ({'editor': None, 'running': False}, 'editor-hidden'),
    ({'running': False}, 'turn-ended'),
    ({'steer_editor': False}, 'editor-hidden'),
    ({}, 'editor-missing'),
    ({'agy_steer_state': 'v1:reopen'}, 'agy-reopen'),
    ({'agy_steer_state': 'v1:unsupported-version:1.5.29'}, 'agy-version'),
    ({'agy_steer_state': 'v1:unsupported-version:1.5.29', 'running': False}, 'agy-version'),
    ({'agy_steer_state': 'v1:unsupported-version:1.5.29', 'editor': None}, 'editor-hidden'),
    ({'agy_steer_state': 'v1:unsupported-version:', 'running': False}, 'turn-ended'),
    ({'agy_steer_state': 'v1:unsupported-version:1.5.29 ', 'running': False}, 'turn-ended'),
])
def test_host_steer_distinguishes_screen_refusals_from_missing_process(change, detail):
    view = submission.Frame(Path('/tmp/fixture.sock'), 100, '%1', 200, '', False,
                            editor='agy', running=True, steer_editor=True, steer_draft_visible=True)
    assert submission.steer_unavailable(replace(view, **change), None, '') == detail


def test_every_steer_refusal_detail_has_cockpit_wording():
    import inspect

    codes = set(re.findall(r"return '([a-z-]+)'", inspect.getsource(submission.steer_unavailable)))
    cockpit = (Path(__file__).parents[1] / 'cockpit.html').read_text(encoding='utf-8')
    wording = cockpit[cockpit.index('const STEER_DETAIL_WORDING={'):]
    wording = wording[:wording.index('};')]
    assert 'agy-version' in codes
    assert [code for code in sorted(codes) if f"'{code}':" not in wording] == []


@pytest.mark.parametrize('platform', ['darwin', 'linux'])
def test_wrapped_agy_steer_counts_only_the_native_editor(monkeypatch, platform):
    import mobile_input

    root, editor, helper = 200, 201, 202
    paths = {root: '/usr/bin/python3', editor: '/opt/bin/agy', helper: '/usr/bin/python3'}
    processes = '\n'.join([
        '200 1 200 200 pts/7 Ss python3',
        '201 200 200 200 pts/7 R+ renamed',
        '202 201 200 200 pts/7 S+ agy',
    ])

    def process(_, pid, *, terminal=False):
        return dict(pid=pid, ppid={root: 1, editor: root, helper: editor}[pid],
                    uid=os.getuid(), tty=7, group=root, foreground=root,
                    executable=paths[pid], birth=f'birth-{pid}')

    monkeypatch.setattr(submission.sys, 'platform', platform)
    monkeypatch.setattr(submission._core, 'process_columns', lambda *_: processes)
    monkeypatch.setattr(submission, '_darwin_child_pids',
                        lambda pid: {root: [editor], editor: [helper], helper: []}[pid])
    monkeypatch.setattr(submission._core, 'editor_has_terminal_input', lambda *_: True)
    monkeypatch.setattr(mobile_input.OSObserver, 'process', process)
    if platform == 'linux':
        monkeypatch.setattr(submission.os, 'readlink', lambda path: paths[int(path.split('/')[2])])

    view = submission.Frame(Path('/tmp/fixture.sock'), 100, '%1', root, '', False, editor='agy')
    assert submission.steer_process(view) == (editor, 'birth-201', 'birth-200', paths[editor])
    paths[helper] = '/another/bin/agy'
    assert submission.steer_process(view) is None


def _inject_darwin_proc_boundary(monkeypatch, procs, children):
    import ctypes as c
    import errno
    import mobile_input

    boot = b'12345678-1234-1234-1234-123456789abc'

    class Function:
        def __init__(self, fn):
            self.fn = fn
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            return self.fn(*args)

    def sysctlbyname(name, buffer, size, old, new):
        assert name == b'kern.bootsessionuuid'
        c.memmove(buffer, boot + b'\0', len(boot) + 1)
        size._obj.value = 37
        return 0

    def proc_pidinfo(pid, flavor, arg, buffer, size):
        entry = procs.get(pid)
        if entry is None:
            return 0
        info = buffer._obj
        info.pid = pid
        info.ppid = entry['ppid']
        info.uid = entry['uid']
        info.status = 2
        info.comm = entry['comm'].encode()
        info.name = entry.get('name', entry['comm']).encode()
        info.pgid = entry['group']
        info.tdev = entry['tty']
        info.tpgid = entry['foreground']
        info.sec = 100 + pid
        info.usec = 456
        return size

    def proc_pidpath(pid, buffer, size):
        entry = procs.get(pid)
        if entry is None:
            c.set_errno(errno.ESRCH)
            return 0
        if 'pidpath_errno' in entry:
            c.set_errno(entry['pidpath_errno'])
            return 0
        raw = entry['exec_path'].encode() + b'\0'
        c.memmove(buffer, raw, len(raw))
        return len(raw) - 1

    system = SimpleNamespace(sysctlbyname=Function(sysctlbyname))
    library = SimpleNamespace(proc_pidinfo=Function(proc_pidinfo), proc_pidpath=Function(proc_pidpath))

    def load(path, **kwargs):
        assert kwargs == {'use_errno': True}
        return system if path == '/usr/lib/libSystem.B.dylib' else library

    monkeypatch.setattr(c, 'CDLL', load)
    monkeypatch.setattr(mobile_input.sys, 'platform', 'darwin')
    monkeypatch.setattr(submission.sys, 'platform', 'darwin')
    monkeypatch.setattr(submission, '_darwin_child_pids', lambda pid: children.get(pid, []))
    monkeypatch.setattr(submission._core, 'process_argv', lambda pid: procs[pid].get('argv', []))
    return boot.decode()


@pytest.mark.parametrize('scenario', [
    'direct_unlinked_agy',
    'wrapped_unlinked_agy',
])
def test_darwin_unlinked_agy_steer_process_succeeds(monkeypatch, scenario):
    import errno

    uid = os.getuid()
    now_ms = 1_800_000_000_000
    monkeypatch.setattr(submission.time, 'time_ns', lambda: now_ms * 1_000_000)

    if scenario == 'direct_unlinked_agy':
        root, target = 200, 200
        procs = {
            200: dict(ppid=1, uid=uid, comm='agy', exec_path='',
                      group=200, tty=7, foreground=200, pidpath_errno=errno.ENOENT),
        }
        children = {200: []}
    else:
        root, target = 200, 201
        procs = {
            200: dict(ppid=1, uid=uid, comm='bash', exec_path='/bin/bash',
                      group=200, tty=7, foreground=200),
            201: dict(ppid=200, uid=uid, comm='agy', exec_path='',
                      group=200, tty=7, foreground=200, pidpath_errno=errno.ENOENT),
        }
        children = {200: [201], 201: []}

    boot = _inject_darwin_proc_boundary(monkeypatch, procs, children)
    proof = f'v1:{target}:queue:defaults:0:{now_ms + 4000}'
    view = submission.Frame(
        Path('/tmp/fixture.sock'), 100, '%1', root, '', False,
        editor='agy', running=True, steer_editor=True, bracketed=True,
        steer_draft_visible=True, agy_steer_state=proof)

    process = submission.steer_process(view)
    assert process is None
    process = submission.steer_process(view, allow_unlinked_agy=True)
    assert process == (
        target,
        f'darwin:{boot}:{100 + target}:456',
        f'darwin:{boot}:{100 + root}:456',
        '',
    )
    assert submission.steer_unavailable(view, process, '') is None
    assert submission.steer_key(view, process, '') == 'M-m'


@pytest.mark.parametrize('failure', [
    'eperm',
    'esrch',
    'no_errno',
    'uid_mismatch',
    'tty_mismatch',
    'pgid_mismatch',
    'unrelated_comm_vim',
    'unrelated_comm_bash',
    'prefix_comm_agy2',
    'pbi_name_mismatch',
    'linked_wrong_path_with_agy_comm',
    'unlinked_claude',
    'unlinked_codex',
    'unlinked_dsh',
    'unlinked_hermes',
    'unlinked_node',
    'multiple_agy',
    'agy_proof_wrong_pid',
    'agy_proof_expired',
])
def test_darwin_unlinked_steer_fails_closed_on_boundary_violations(monkeypatch, failure):
    import errno

    uid = os.getuid()
    now_ms = 1_800_000_000_000
    monkeypatch.setattr(submission.time, 'time_ns', lambda: now_ms * 1_000_000)
    editor = {
        'unlinked_claude': 'claude',
        'unlinked_codex': 'codex',
        'unlinked_dsh': 'dsh',
        'unlinked_hermes': 'hermes',
        'unlinked_node': 'codex',
    }.get(failure, 'agy')
    procs = {
        200: dict(ppid=1, uid=uid, comm='bash', exec_path='/bin/bash',
                  group=200, tty=7, foreground=200),
        201: dict(ppid=200, uid=uid, comm='agy', exec_path='',
                  group=200, tty=7, foreground=200, pidpath_errno=errno.ENOENT),
    }
    children = {200: [201], 201: []}

    if failure == 'eperm':
        procs[201]['pidpath_errno'] = errno.EPERM
    elif failure == 'esrch':
        procs[201]['pidpath_errno'] = errno.ESRCH
    elif failure == 'no_errno':
        procs[201]['pidpath_errno'] = 0
    elif failure == 'uid_mismatch':
        procs[201]['uid'] = uid + 1
    elif failure == 'tty_mismatch':
        procs[201]['tty'] = 8
    elif failure == 'pgid_mismatch':
        procs[201]['group'] = 201
    elif failure == 'unrelated_comm_vim':
        procs[201]['comm'] = 'vim'
    elif failure == 'unrelated_comm_bash':
        procs[201]['comm'] = 'bash'
    elif failure == 'prefix_comm_agy2':
        procs[201]['comm'] = 'agy2'
    elif failure == 'pbi_name_mismatch':
        procs[201].update(comm='agy', name='vim')
    elif failure == 'linked_wrong_path_with_agy_comm':
        procs[201].pop('pidpath_errno')
        procs[201]['exec_path'] = '/usr/bin/vim'
    elif failure == 'unlinked_claude':
        procs[201]['comm'] = 'claude'
    elif failure == 'unlinked_codex':
        procs[201]['comm'] = 'codex'
    elif failure == 'unlinked_dsh':
        procs[201]['comm'] = 'dsh'
    elif failure == 'unlinked_hermes':
        procs[201]['comm'] = 'hermes'
    elif failure == 'unlinked_node':
        procs[201].update(comm='node', argv=['node', '/opt/homebrew/bin/codex'])
    elif failure == 'multiple_agy':
        procs[202] = dict(ppid=200, uid=uid, comm='agy', exec_path='',
                          group=200, tty=7, foreground=200, pidpath_errno=errno.ENOENT)
        children[200] = [201, 202]
        children[202] = []

    _inject_darwin_proc_boundary(monkeypatch, procs, children)
    proof_pid = 999 if failure == 'agy_proof_wrong_pid' else 201
    proof_expiry = now_ms - 1 if failure == 'agy_proof_expired' else now_ms + 4000
    proof = f'v1:{proof_pid}:queue:defaults:0:{proof_expiry}'
    view = submission.Frame(
        Path('/tmp/fixture.sock'), 100, '%1', 200, '', False,
        editor=editor, running=True, steer_editor=True, bracketed=True,
        steer_draft_visible=True, agy_steer_state=proof)

    process = submission.steer_process(view, allow_unlinked_agy=True)
    if failure in {'agy_proof_wrong_pid', 'agy_proof_expired'}:
        assert process is not None and process[0] == 201
        assert submission.steer_unavailable(view, process, '') == 'agy-proof'
    else:
        assert process is None
        assert submission.steer_unavailable(view, process, '') == 'editor-missing'
    assert submission.steer_key(view, process, '') is None


@pytest.mark.parametrize('mode', ['direct_leader', 'wrapped_in_shell_group', 'child_leader'])
def test_darwin_foreground_job_rejects_unlinked_agy(monkeypatch, mode):
    import errno

    uid = os.getuid()
    if mode == 'direct_leader':
        procs = {
            200: dict(ppid=1, uid=uid, comm='agy', exec_path='',
                      group=200, tty=7, foreground=200, pidpath_errno=errno.ENOENT),
        }
        children = {200: []}
    elif mode == 'wrapped_in_shell_group':
        procs = {
            200: dict(ppid=1, uid=uid, comm='bash', exec_path='/bin/bash',
                      group=200, tty=7, foreground=200),
            201: dict(ppid=200, uid=uid, comm='agy', exec_path='',
                      group=200, tty=7, foreground=200, pidpath_errno=errno.ENOENT),
        }
        children = {200: [201], 201: []}
    else:
        procs = {
            200: dict(ppid=1, uid=uid, comm='bash', exec_path='/bin/bash',
                      group=200, tty=7, foreground=201),
            201: dict(ppid=200, uid=uid, comm='agy', exec_path='',
                      group=201, tty=7, foreground=201, pidpath_errno=errno.ENOENT),
        }
        children = {200: [201], 201: []}

    _inject_darwin_proc_boundary(monkeypatch, procs, children)
    view = submission.Frame(Path('/tmp/fixture.sock'), 100, '%1', 200, '', False, editor='agy')
    assert submission.foreground_job(view, 'agy') is None


@pytest.mark.parametrize('enoent_target', ['none', 'shell', 'child'])
def test_darwin_wrapped_claude_foreground_rejects_enoent_on_shell_or_child(monkeypatch, enoent_target):
    import errno
    import stat

    uid = os.getuid()
    procs = {
        200: dict(ppid=1, uid=uid, comm='zsh', exec_path='/bin/zsh',
                  group=200, tty=7, foreground=201),
        201: dict(ppid=200, uid=uid, comm='2.1.337', exec_path='/fixture/claude/versions/2.1.337',
                  group=201, tty=7, foreground=201),
    }
    if enoent_target == 'shell':
        procs[200]['pidpath_errno'] = errno.ENOENT
    elif enoent_target == 'child':
        procs[201]['pidpath_errno'] = errno.ENOENT

    boot = _inject_darwin_proc_boundary(monkeypatch, procs, {200: [201], 201: []})
    real_stat = os.stat
    monkeypatch.setattr(
        submission.os, 'stat',
        lambda path, *args, **kwargs: (
            SimpleNamespace(st_mode=stat.S_IFCHR, st_rdev=7)
            if path == '/dev/ttys001' else real_stat(path, *args, **kwargs)))
    identity = (
        200,
        '/dev/ttys001',
        f'darwin:{boot}:300:456',
        201,
        f'darwin:{boot}:301:456',
    )
    result = submission.wrapped_claude_foreground(identity)
    if enoent_target == 'none':
        assert result is not None and result[0]['pid'] == 200 and result[1]['pid'] == 201
    else:
        assert result is None


@pytest.mark.parametrize('editor,comm,path', [
    ('codex', 'codex', '/opt/homebrew/bin/codex'),
    ('claude', '2.1.337', '/fixture/claude/versions/2.1.337'),
])
@pytest.mark.parametrize('allow_unlinked_agy', [False, True])
def test_darwin_non_agy_child_enoent_on_final_refetch_is_refused(monkeypatch, editor, comm, path, allow_unlinked_agy):
    import errno
    import mobile_input

    uid = os.getuid()
    procs = {
        200: dict(ppid=1, uid=uid, comm='bash', exec_path='/bin/bash',
                  group=200, tty=7, foreground=200),
        201: dict(ppid=200, uid=uid, comm=comm, exec_path=path,
                  group=200, tty=7, foreground=200),
    }
    _inject_darwin_proc_boundary(monkeypatch, procs, {200: [201], 201: []})

    real_darwin = mobile_input.OSObserver._darwin
    child_calls = 0

    def toctou_darwin(pid, *, terminal=False, allow_unlinked_agy=False):
        nonlocal child_calls
        if pid == 201 and terminal:
            child_calls += 1
            if child_calls >= 2:
                procs[201]['pidpath_errno'] = errno.ENOENT
        return real_darwin(pid, terminal=terminal, allow_unlinked_agy=allow_unlinked_agy)

    monkeypatch.setattr(mobile_input.OSObserver, '_darwin', staticmethod(toctou_darwin))
    view = submission.Frame(
        Path('/tmp/fixture.sock'), 100, '%1', 200, '', False,
        editor=editor, running=True, steer_editor=True, bracketed=True, steer_draft_visible=True)
    assert submission.steer_process(view, allow_unlinked_agy=allow_unlinked_agy) is None
    assert child_calls == 2


@pytest.mark.parametrize('text', [
    '/status', '!pwd', '$skill', '> quote', 'two\nlines', ' a', 'a ', 'a\x1bb', 'a\u202eb', '',
])
def test_steer_requires_single_line_plain_text(text):
    assert not submission.plain_steer_text(text)


@pytest.fixture
def agy_steer_tmux():
    tmux = shutil.which('tmux')
    if tmux is None:
        pytest.skip('tmux unavailable')

    with tempfile.TemporaryDirectory(prefix='orrery-agy-', dir='/tmp') as directory:
        socket_path = Path(directory).resolve() / 'fixture.sock'
        env = {'PATH': os.defpath, 'SHELL': '/bin/sh', 'LC_CTYPE': 'C.UTF-8'}

        argv = [tmux, '-S', str(socket_path), '-f', '/dev/null']

        def command(*args, input=None):
            return subprocess.run([*argv, *args],
                                  timeout=3, input=input, capture_output=True, text=True, check=True, env=env)

        with subprocess.Popen([*argv, '-D'], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as server:
            try:
                deadline = time.monotonic() + 3
                while not socket_path.is_socket():
                    assert server.poll() is None and time.monotonic() < deadline
                    time.sleep(.01)
                command('new-session', '-d', '-s', 'Fixture', 'sleep 15')
                yield argv, env, command, server
            finally:
                try:
                    command('kill-server')
                    server.wait(timeout=3)
                finally:
                    if server.poll() is None:
                        server.kill()


def test_agy_steer_proof_is_pane_local_at_the_host_and_server(agy_steer_tmux):
    argv, _, command, _ = agy_steer_tmux
    tmux, _, socket_path, *_ = argv
    pane = command('list-panes', '-t', '=Fixture', '-F', '#{pane_id}').stdout.strip()
    view = submission.capture(command, pane)
    assert view is not None and view.socket == Path(socket_path)
    command('set-option', '-gw', submission.AGY_STEER_STATE, 'inherited')
    assert submission.read_agy_steer_state(view, binary=tmux, timeout=1) is None
    command('set-option', '-p', '-t', pane, submission.AGY_STEER_STATE, 'pane state')
    assert submission.read_agy_steer_state(view, binary=tmux, timeout=1) == 'pane state'
    assert submission.read_agy_steer_state(replace(view, process=view.process + 1),
                                           binary=tmux, timeout=1) is None

    expiry = time.time_ns() // 1_000_000 + 5000
    proof = f'v1:{view.process}:queue:defaults:0:{expiry}'
    buffer = 'steer-fixture'
    guarded = control.guard_agy_steer_command(replace(view, agy_steer_state=proof),
        ['paste-buffer', '-d', '-b', buffer, '-t', pane])

    def dispatch(branch_response):
        script = '\n'.join([control.make_tmux_command(guarded),
                             'display-message -p receipt-aligned', 'detach-client', ''])
        result = command('-C', 'attach', '-t', '=Fixture', input=script)
        blocks = re.findall(r'^%begin ([^\n]+ 1)\n(.*?)^%end \1$', result.stdout, re.M | re.S)
        assert [body.splitlines() for _, body in blocks[:3]] == [[], branch_response, ['receipt-aligned']]

    command('set-buffer', '-b', buffer, 'fixture input')
    command('set-option', '-p', '-t', pane, submission.AGY_STEER_STATE,
            proof.replace(':queue:', ':send-immediately:'))
    dispatch([control.AGY_STEER_REFUSED])
    assert buffer in command('list-buffers', '-F', '#{buffer_name}').stdout.splitlines()

    command('set-option', '-gw', submission.AGY_STEER_STATE, proof)
    command('set-option', '-pu', '-t', pane, submission.AGY_STEER_STATE)
    dispatch([control.AGY_STEER_REFUSED])
    assert buffer in command('list-buffers', '-F', '#{buffer_name}').stdout.splitlines()

    command('set-option', '-p', '-t', pane, submission.AGY_STEER_STATE, proof)
    pane_options = command('display-message', '-p', '-t', pane, '#{O/p:#{option_name}}').stdout
    if submission.AGY_STEER_STATE in pane_options:
        dispatch([])
        assert buffer not in command('list-buffers', '-F', '#{buffer_name}').stdout.splitlines()
    else:
        dispatch([control.AGY_STEER_REFUSED])
        assert buffer in command('list-buffers', '-F', '#{buffer_name}').stdout.splitlines()

    command('kill-session', '-t', '=Fixture')
    assert submission.read_agy_steer_state(view, binary=tmux, timeout=1) is None


def test_agy_steer_expiry_format_uses_the_server_clock_and_fails_closed(agy_steer_tmux):
    _, _, command, _ = agy_steer_tmux

    def evaluate(condition):
        return command('if-shell', '-F', '-t', '=Fixture', condition,
                       'display-message -p fresh', 'display-message -p refused').stdout.strip()

    now = time.time_ns() // 1_000_000
    fresh = control._agy_steer_expiry_format(now + 5000)
    assert evaluate(fresh) == 'fresh'
    assert evaluate(control._agy_steer_expiry_format(now - 2000)) == 'refused'
    for invalid in ('', '0', '-1', 'unavailable'):
        assert evaluate(fresh.replace('#{l;T:%s}', '#{l:' + invalid + '}')) == 'refused'


def test_agy_steer_refuses_a_command_read_after_proof_expiry(agy_steer_tmux):
    argv, env, command, server = agy_steer_tmux
    pane = command('list-panes', '-t', '=Fixture', '-F', '#{pane_id}').stdout.strip()
    process = int(command('display-message', '-p', '-t', pane, '#{pane_pid}').stdout)
    buffer = 'steer-fixture'
    command('set-buffer', '-b', buffer, 'fixture input')
    with subprocess.Popen([*argv, '-C', 'attach-session', '-t', '=Fixture'], env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as client:
        try:
            handshake = b''
            deadline = time.monotonic() + 3
            while b'%session-changed ' not in handshake:
                assert select.select([client.stdout], [], [], max(0, deadline - time.monotonic()))[0]
                chunk = os.read(client.stdout.fileno(), 4096)
                assert chunk, handshake
                handshake += chunk

            expiry = time.time_ns() // 1_000_000 + 1600
            proof = f'v1:{process}:queue:defaults:0:{expiry}'
            command('set-option', '-p', '-t', pane, submission.AGY_STEER_STATE, proof)
            guarded = control.guard_agy_steer_command(SimpleNamespace(agy_steer_state=proof,
                pane=pane, process=process), ['paste-buffer', '-d', '-b', buffer, '-t', pane])
            payload = f'{control.make_tmux_command(guarded)}\ndetach-client\n'.encode()
            # The server reads the control stream directly, so pause that reader.
            os.kill(server.pid, signal.SIGSTOP)
            try:
                assert os.WIFSTOPPED(os.waitpid(server.pid, os.WUNTRACED)[1])
                assert os.write(client.stdin.fileno(), payload) == len(payload)
                assert time.time_ns() // 1_000_000 < expiry // 1000 * 1000
                time.sleep(max(0, expiry / 1000 - time.time()) + .05)
                assert time.time_ns() // 1_000_000 >= expiry
            finally:
                os.kill(server.pid, signal.SIGCONT)
            output, error = client.communicate(timeout=3)
            assert client.returncode == 0, error
            assert control.AGY_STEER_REFUSED.encode() in output.splitlines(), output
            assert buffer in command('list-buffers', '-F', '#{buffer_name}').stdout.splitlines()
        finally:
            if client.poll() is None:
                client.kill()


async def run_steer_fixture(monkeypatch, tmp_path, editor, mode, failure=None, *, text='Check timeout first', legacy=False):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    real_writer = bridge._write_master
    partial_command = []
    partial_stream = failure in {'partial-write-at-paste', 'partial-write-at-key'}
    if partial_stream:
        read_fd, write_fd = os.pipe()
        bridge.master_fd = write_fd
        real_write = os.write

        def short_write(fd, data):
            if fd == write_fd:
                partial_command.append(bytes(data))
                if len(partial_command) == 1:
                    return real_write(fd, data[:-1])
            return real_write(fd, data)

        monkeypatch.setattr(os, 'write', short_write)
        monkeypatch.setattr(bridge, '_schedule_closed', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', .003)
    monkeypatch.setattr(submission, 'TIMEOUT', .12 if failure == 'paste-summary' else 1)
    stage = 'empty'
    pasted_text = ''
    writes = []
    captures_after_paste = 0
    diagnostics = {}
    now_ms = 1_800_000_000_000
    expiry = now_ms + (2000 if failure != 'stale-proof' else -1000)
    foreground_replaced = False
    proof_reversed = False
    writer_boundary = None
    output_generation = 0
    wsl_screen = None
    if (failure or '').startswith('wsl-codex-'):
        path = Path(__file__).with_name('fixtures') / 'codex-0.172-steer-101-wsl.ansi'
        wsl_screen = path.read_text().splitlines()
    monkeypatch.setattr(submission.time, 'time_ns', lambda: now_ms * 1_000_000)

    def process(_view, **_kwargs):
        nonlocal proof_reversed
        if writer_boundary is not None and failure == f'proof-reversed-during-{writer_boundary}-foreground':
            proof_reversed = True
        if foreground_replaced:
            return (203, 'new foreground', 'root', editor)
        changed = failure == 'process-replaced' and stage == 'draft'
        return (202, 'changed' if changed else 'fixture', 'root', editor)

    monkeypatch.setattr(submission, 'steer_process', process)

    def snapshot():
        active = True
        alternate = mode
        proof = ''
        overlay = {
            'plan-mode': 'Plan mode', 'question': 'The agent needs your input',
            'completion': 'Enter insert · Esc close', 'modal-at-key': 'Select model',
        }.get(failure, '')
        if failure in {'completion', 'modal-at-key'} and (stage != 'draft' or (
                failure == 'modal-at-key' and captures_after_paste < 3)):
            overlay = ''
        if stage == 'draft':
            active = not (failure == 'turn-ended-after-paste' or (
                failure == 'turn-ended-before-key' and captures_after_paste >= 3))
            if failure == 'mode-reversed':
                alternate = 'send-immediately'
        if alternate:
            bindings = 'custom' if failure == 'custom-binding' else 'defaults'
            queue = 1 if failure == 'queued' else 0
            proof = f'v1:202:{alternate}:{bindings}:{queue}:{expiry}'
        draft = pasted_text if stage == 'draft' else ''
        if stage == 'empty' and failure == 'pre-existing-spaces':
            draft = '   '
        if draft and failure == 'draft-changed':
            draft += ' changed'
        if draft and failure == 'paste-summary':
            draft = '▸ 1 line・19 chars・hover to peek'
        screen = steer_screen(editor, draft, active=active, overlay=overlay)
        cursor, in_mode, column, *_ = screen['meta']
        if failure == 'restart-before-paste' and pasted_text:
            screen['lines'][0] = screen['lines'][0].replace('(2s', '(0s')
        if draft and (failure == 'clock-reset' or failure == 'late-reset' and captures_after_paste >= 3):
            screen['lines'][0] = screen['lines'][0].replace('(2s', '(0s')
        if draft and failure == 'prompt-changed':
            screen['lines'].insert(0, '› Different turn')
            screen['meta'][0] = str(int(cursor) + 1)
            cursor = screen['meta'][0]
        if draft and '\n' in draft:
            first, *rest = draft.split('\n')
            screen = steer_screen(editor, first, active=active)
            screen['lines'][3:3] = ['  ' + line for line in rest]
            cursor, column = 2 + len(rest), 2 + submission._row_width(rest[-1])
            screen['meta'][0], screen['meta'][2] = str(cursor), str(column)
        if draft and failure in {'wrapped-caret-settling', 'wrapped-row-moved'}:
            offset = 6 if editor == 'dsh' else 2
            first, *continuations = textwrap.wrap(draft, 80 - offset)
            screen = steer_screen(editor, first, active=active)
            screen['lines'][3:3] = [' ' * offset + row for row in continuations]
            cursor = 2 + len(continuations)
            column = len(continuations[-1]) + offset
            if failure == 'wrapped-caret-settling' and captures_after_paste <= 1:
                column -= 1
            elif failure == 'wrapped-row-moved' and output_generation:
                screen['lines'].insert(0, '')
                cursor += 1
            screen['meta'][0], screen['meta'][2] = str(cursor), str(column)
        if wsl_screen is not None:
            screen['meta'][4] = 'bash'
            if draft:
                screen['lines'] = wsl_screen.copy()
                if failure == 'wsl-codex-cleanup-redraw':
                    screen['lines'][15] = ''
                cursor, column = 20, 28
                screen['meta'][0], screen['meta'][2] = str(cursor), str(column)
        alternate_screen = int(wsl_screen is not None)
        generation = '' if legacy else output_generation
        screen['meta'].extend([
            f'{generation}:100:%1:$1:@1:200:{cursor}:{column}:80:24:{in_mode}:0:{alternate_screen}', proof])
        return screen

    current = snapshot()

    def pane_proof():
        proof = current['meta'][-1]
        return proof.replace(':queue:', ':send-immediately:') if proof_reversed else proof

    def live_proof(view, **kwargs):
        assert view.pane == '%1'
        return pane_proof()

    monkeypatch.setattr(submission, 'read_agy_steer_state', live_proof, raising=False)

    async def write(data, *, before_first=None):
        nonlocal stage, pasted_text, captures_after_paste, current, now_ms, foreground_replaced
        nonlocal proof_reversed, writer_boundary, output_generation
        args = shlex.split(data.decode())
        conditional = args if args[0] == 'if-shell' else None
        if conditional is not None:
            args = shlex.split(conditional[5])
        rows = []
        if before_first is not None:
            if not output_generation and (
                    (failure in {'verified-redraw-before-key', 'wrapped-row-moved'} and args[0] == 'send-keys')
                    or (legacy and failure == 'verified-redraw-before-paste' and args[0] == 'paste-buffer')):
                output_generation = bridge._approval_revisions['%1'] = 1
                current = snapshot()
            if failure == 'output-race-before-first-byte' and args[0] == 'send-keys':
                bridge._approval_revisions['%1'] = 1
            boundary = 'paste' if args[0] == 'paste-buffer' else 'clear' if args[-1] == 'BSpace' else 'key'
            if failure == 'wsl-codex-repeated-redraw' and boundary != 'paste' and output_generation < 4:
                output_generation += 1
                bridge._approval_revisions['%1'] = output_generation
                current = snapshot()
            if failure == 'wsl-codex-cleanup-redraw' and boundary == 'clear' and not output_generation:
                output_generation = bridge._approval_revisions['%1'] = 1
                current = snapshot()
            if failure == f'partial-write-at-{boundary}':
                return await real_writer(data, before_first=before_first)
            if failure == f'proof-expired-before-{boundary}-byte':
                now_ms = expiry
            if failure == f'process-replaced-before-{boundary}-byte':
                foreground_replaced = True
            if failure == f'proof-reversed-before-{boundary}-byte':
                proof_reversed = True
            if failure == f'partial-output-before-{boundary}-byte':
                bridge._buffer = b'%output %1 unprocessed'
            writer_boundary = boundary
            try:
                before_first()
            finally:
                writer_boundary = None
            if conditional is not None:
                if failure == f'proof-reversed-at-server-{boundary}':
                    proof_reversed = True
                wrapper_ack = bridge._pending_blocks.popleft()
                bridge._bounded_blocks.pop(wrapper_ack)
                wrapper_ack.set_result(control.CommandResult(ok=True, lines=[]))
                expected = '#{==:#{option_value},' + pane_proof() + '}'
                if legacy:
                    expected = '#{==:' + submission.KEY_STATE + ',' + current['meta'][-2] + '}'
                if boundary != 'clear' and expected not in conditional[4]:
                    args = shlex.split(conditional[6])
        if args[0] == 'display-message':
            rows = [control.AGY_STEER_REFUSED if args[-1] == control.AGY_STEER_REFUSED else native_meta(current)]
            if (not legacy and failure == 'verified-redraw-before-paste' and stage == 'empty' and pasted_text
                    and not output_generation and bridge._pending_blocks[0] in bridge._approval_observations):
                output_generation = bridge._approval_revisions['%1'] = 1
                current = snapshot()
        elif args[0] == 'capture-pane':
            if stage == 'draft':
                captures_after_paste += 1
                if captures_after_paste == 3 and failure == 'output-race-at-key':
                    bridge._approval_revisions['%1'] = 1
            current = snapshot()
            rows = current['lines']
        elif args[0] == 'load-buffer':
            pasted_text = Path(args[-1]).read_text()
            current = snapshot()
        elif args[0] == 'delete-buffer':
            assert bridge._pending_blocks.popleft() is None
            return
        elif args[0] == 'paste-buffer':
            assert bridge._write_lock.locked()
            writes.append('paste-buffer')
            stage = 'draft'
            current = snapshot()
            if failure == 'incarnation-changed':
                bridge._incarnation = 'changed'
        else:
            assert args[:3] == ['send-keys', '-t', '%1']
            assert bridge._write_lock.locked()
            if args[-1] == 'BSpace':
                assert args[3:5] == ['-N', str(len(pasted_text))]
            else:
                assert len(args) == 4
            writes.append(args[-1])
            stage = 'sent'
            current = snapshot()
        pending = bridge._pending_blocks.popleft()
        bridge._bounded_blocks.pop(pending)
        revision = bridge._approval_generation('%1') if legacy and pending in bridge._approval_observations else None
        reply = control.CommandResult(ok=True, lines=rows, revision=revision)
        if failure == 'delay-ack' and args[0] in {'paste-buffer', 'send-keys'}:
            before_ack = writes.copy()
            def acknowledge():
                assert writes == before_ack
                pending.set_result(reply)
            asyncio.get_running_loop().call_later(.02, acknowledge)
        else:
            pending.set_result(reply)

    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(bridge, '_write_master', write)
    try:
        result = await bridge.submit_prompt('%1', text, mode='steer', diagnostics=diagnostics)
        if partial_stream:
            assert bridge.master_fd is None
            assert len(partial_command) == 1 and partial_command[0].endswith(b'\n')
            assert os.read(read_fd, 4096) == partial_command[0][:-1]
    finally:
        if partial_stream:
            os.close(read_fd)
            if bridge.master_fd is not None:
                os.close(write_fd)
    assert not bridge._pending_blocks and not bridge._bounded_blocks
    return result, diagnostics, writes, pasted_text


@pytest.mark.asyncio
async def test_multiline_steer_pastes_once(monkeypatch, tmp_path):
    text = '  Read\n\n  資料'
    result, diagnostics, writes, pasted = await run_steer_fixture(monkeypatch, tmp_path, 'codex', None, text=text)
    assert result == 'accepted', diagnostics
    assert writes == ['paste-buffer', 'C-m']
    assert pasted == text


@pytest.mark.parametrize('editor,ellipsis', [('codex','…'), ('agy','...'), ('dsh','…'), ('agy',''), ('dsh',''), ('codex','')])
def test_clipped_queue_requires_observed_append_and_unchanged_generation(tmp_path, editor, ellipsis):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux', history_dir=tmp_path))
    pane, process, wire = '%1', (202, 'born', 'shell', editor), 'Review attachment @fixture'
    before = submission.Frame(tmp_path/'socket', 100, pane, 200, '', False,
                              editor=editor, running=True, native_queue_ready=True, key_state='10:fixture')
    view = replace(before, queue_rows=('Review'+ellipsis if ellipsis else wire,), key_state='11:fixture')
    info = {}
    bridge._remember_tail(pane, before, view, process, wire, info)
    assert bridge._proven_tail(pane, view, process, wire, info)
    assert not bridge._proven_tail(pane, view, process, wire, {})
    assert not bridge._proven_tail(pane, view, process, wire+'!', info)
    for change in [dict(key_state='12:fixture'), dict(process=201), dict(turn_marker='new'),
                   dict(queue_rows=('Manual', *view.queue_rows))]:
        assert not bridge._proven_tail(pane, replace(view, **change), process, wire, info)
    clash = replace(before, queue_rows=view.queue_rows)
    refused = {}
    bridge._remember_tail(pane, clash, replace(view, queue_rows=view.queue_rows*2), process, wire, refused)
    assert not refused


async def run_codex_promote(monkeypatch, tmp_path, text, *, redraw_every=0, end_turn=False, fixture='codex-0.180-promote.json',
                            look_only=False, earlier=False):
    """Promote a queued prompt in frames captured from Codex 0.180 (or dsh), one per state."""
    frames = json.loads((Path(__file__).with_name('fixtures') / fixture).read_text(encoding='utf-8'))
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux', history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'TIMEOUT', .3)
    state, keys, checks = 'queued', [], 0

    def redraw():
        bridge._approval_revisions['%1'] = bridge._approval_revisions.get('%1', 0) + 1

    def process(_view, **_kwargs):
        nonlocal checks
        checks += 1
        if redraw_every and checks % redraw_every == 0:
            redraw()
        return (202, 'fixture', 'root', fixture.split('-')[0])

    monkeypatch.setattr(submission, 'steer_process', process)

    def screen():
        frame = frames[state]
        lines = [row.replace('Check this', text) for row in frame['lines']]
        y, mode, x, *rest = frame['meta']
        if earlier:
            if state == 'queued':
                lines.insert(3, '  ↳ Previous')
                y = str(int(y)+1)
            else:
                lines[1:1] = ['', '• Queued follow-up inputs', '  ↳ Previous', '    shift+← edit last queued message']
                y = str(int(y)+4)
        if state == 'recalled':
            x = str(2 + submission._row_width(text))
            if end_turn == 'restart':
                lines = [row.replace('(7s', '(0s') for row in lines]
            elif end_turn:
                lines = ['' if 'Working' in row else row for row in lines]
        generation = bridge._approval_revisions.get('%1', 0)
        meta = [y, mode, x, *rest, f'{generation}:100:%1:$1:@1:200:{y}:{x}:110:40:{mode}:0:0', '']
        return dict(meta=meta, lines=lines)

    async def write(data, *, before_first=None):
        nonlocal state
        args = shlex.split(data.decode())
        if before_first is not None:
            before_first()
        if args[0] == 'if-shell':
            args = shlex.split(args[5])
            wrapper = bridge._pending_blocks.popleft()
            bridge._bounded_blocks.pop(wrapper)
            wrapper.set_result(control.CommandResult(ok=True, lines=[]))
        rows, revision = [], bridge._approval_generation('%1')
        if args[0] == 'display-message':
            rows = [native_meta(screen())]
        elif args[0] == 'capture-pane':
            rows = screen()['lines']
        else:
            assert args[0] == 'send-keys'
            keys.append(args[-1])
            state = {'S-Left': 'recalled', 'C-m': 'sent'}[args[-1]]
            redraw()
        pending = bridge._pending_blocks.popleft()
        bridge._bounded_blocks.pop(pending)
        pending.set_result(control.CommandResult(ok=True, lines=rows, revision=revision))

    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(bridge, '_write_master', write)
    snapshot = screen()
    view = submission.frame(native_meta(snapshot), snapshot['lines'], '%1', steer=True)
    diagnostics = {}
    wire = text + ' ' if set('@$:\\') & set(text.split()[-1]) else text
    bridge._remember_tail('%1', replace(view, queue_rows=view.queue_rows[:-1]), view, process(view), wire, diagnostics)
    shown = await bridge.submit_prompt('%1', text, mode='queue-status', diagnostics=diagnostics)
    assert not keys
    if look_only:
        return shown, None, keys
    return shown, await bridge.submit_prompt('%1', text, mode='promote', diagnostics=diagnostics), keys


@pytest.mark.asyncio
async def test_no_enter_after_clock_reset(monkeypatch, tmp_path):
    assert await run_codex_promote(monkeypatch, tmp_path, 'Check this', end_turn='restart') == (
        'accepted', 'unknown', ['S-Left'])


@pytest.mark.asyncio
async def test_codex_two_items_recalls_only_latest(monkeypatch, tmp_path):
    assert await run_codex_promote(monkeypatch, tmp_path, 'Check this', earlier=True) == (
        'accepted', 'accepted', ['S-Left', 'C-m'])


@pytest.mark.asyncio
@pytest.mark.parametrize('redraw_every', [0, 1])
async def test_codex_promotes_a_queued_prompt_while_it_redraws(monkeypatch, tmp_path, redraw_every):
    expected = ('refused','refused',[]) if redraw_every else ('accepted','accepted',['S-Left','C-m'])
    assert await run_codex_promote(monkeypatch, tmp_path, 'Check this', redraw_every=redraw_every) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['Ask @MemberB', 'Write to @', 'Pay in $', 'Use $skill'])
async def test_codex_does_not_recall_a_prompt_that_opens_a_completion(monkeypatch, tmp_path, text):
    assert await run_codex_promote(monkeypatch, tmp_path, text) == ('refused', 'refused', [])


@pytest.mark.asyncio
@pytest.mark.parametrize('text,shown', [('Check this', 'accepted'), ('Pay in $', 'accepted'), ('Ask @MemberB', 'refused')])
async def test_dsh_offers_to_promote_only_a_prompt_without_a_completion(monkeypatch, tmp_path, text, shown):
    result = await run_codex_promote(monkeypatch, tmp_path, text, fixture='dsh-promote.json', look_only=True)
    assert result == (shown, None, [])


@pytest.mark.asyncio
async def test_codex_never_sends_a_recalled_prompt_after_the_turn_ends(monkeypatch, tmp_path):
    assert await run_codex_promote(monkeypatch, tmp_path, 'Check this', end_turn=True) == (
        'accepted', 'unknown', ['S-Left'])


@pytest.mark.asyncio
async def test_relay_steer_mode_is_plain_and_one_dispatch_per_receipt(tmp_path):
    calls = []
    allow_ack = asyncio.Event()
    entered = asyncio.Event()
    replies = []

    async def send(pane, text, *, mode, valid, diagnostics):
        assert valid()
        calls.append((pane, text, mode))
        entered.set()
        await allow_ack.wait()
        return 'accepted'

    async def reply(value):
        replies.append(value)

    manager = backend.SessionBridgeManager('tmux', history_dir=tmp_path)
    peer = SimpleNamespace(send_json=reply)
    bridge = SimpleNamespace(panes={'%1': object()}, submit_prompt=send, _incarnation='a' * 32,
                             _closed=False, clients=(peer,),
                             config=SimpleNamespace(session='Fixture', tmux_bin='tmux'))
    manager.states['Fixture'] = SimpleNamespace(bridge=bridge)
    packet = dict(type='steer-prompt', session='Fixture', paneId='%1', incarnation='a' * 32,
                  inputAck='1:8', data='Check timeout first')
    allow_ack.set()
    for invalid in (dict(keys=['Escape']), dict(attachments=['notes.txt']),
                    dict(data=' Check timeout first '), dict(data='two\nlines'),
                    dict(data='Reference: Fixture\n\nCheck timeout first')):
        await manager.handle_message(peer, {'Fixture'}, dict(packet, **invalid))
        assert replies[-1]['status'] == 'refused'
        assert replies[-1]['reason'] == 'invalid-steer-input'
    assert not calls
    replies.clear()
    allow_ack.clear()
    task = asyncio.create_task(manager.handle_message(peer, {'Fixture'}, packet))
    await entered.wait()
    await manager.handle_message(peer, {'Fixture'}, packet)
    assert replies[-1]['status'] == 'unknown'
    allow_ack.set()
    await task
    await manager.handle_message(peer, {'Fixture'}, packet)
    await manager.handle_message(peer, {'Fixture'}, dict(packet, data='different text'))
    assert replies[-1]['reason'] == 'steer-receipt-reused'
    bridge._closed = True
    await manager.handle_message(peer, {'Fixture'}, packet)
    assert replies[-1]['reason'] == 'pane-not-attached'
    assert [entry['status'] for entry in replies] == ['unknown', 'accepted', 'accepted', 'refused', 'refused']
    assert calls == [('%1', 'Check timeout first', 'steer')]


@pytest.mark.asyncio
@pytest.mark.parametrize('case', [
    'slash-running-elapsed',
    'slash-shimmer-to-command',
    'slash-with-tip-line',
    'slash-navigate-and-enter',
    'history-slash-navigate-and-enter',
    'history-slash-navigate-refused-once',
    'history-slash-navigate-selection-changed',
    'slash-navigate-refused-once',
    'slash-navigate-refused-twice',
    'slash-navigate-selection-changed',
    'slash-direct-menu-changed',
    'slash-local-race-before-key',
    'slash-refused-twice',
    'plain-running-command',
    'plain-refused-then-unknown',
    'plain-refused-then-edited',
    'plain-always-refused',
    'history-plain-streaming',
    'history-plain-approval',
    'history-plain-question',
    'history-plain-picker',
    'history-plain-draft',
])
async def test_antigravity_working_submits_slash_and_plain_across_spinner_updates(monkeypatch, tmp_path, case):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', .003)

    history = case.startswith('history-')
    case = case.removeprefix('history-')
    border = '─' * (80 if history else 60)
    is_plain = case.startswith('plain-')
    text = 'Check status' if is_plain else ('/mod' if history else '/log')
    needs_nav = case in (
        'slash-navigate-and-enter', 'slash-navigate-refused-once',
        'slash-navigate-refused-twice', 'slash-navigate-selection-changed',
    )
    with_tip = case == 'slash-with-tip-line'
    local_race = case == 'slash-local-race-before-key'

    initial_spinner = {
        'slash-shimmer-to-command': '⣷  \x1b[90mGene\x1b[94mratin\x1b[90mg...\x1b[39m',
        'slash-with-tip-line': '⣾  Generating...',
        'slash-local-race-before-key': '⣷  Generating...',
    }.get(case, '⣯  Running command... 3s')
    next_spinner = {
        'slash-running-elapsed': '⡿  Running command... 4s',
        'slash-shimmer-to-command': '⣯  Running command... 1s',
        'slash-with-tip-line': '⡿  Running command... 2s',
        'slash-local-race-before-key': '⣯  Running command... 2s',
        'plain-running-command': '⣷  Generating...',
    }.get(case, '⡿  Running command... 4s')

    def snapshot(spinner, draft, *, selected=None):
        if history:
            # agy 1.6.2: a previous turn sits above the spinner during Down → Enter.
            menu = [] if selected is None else [
                f'{">" if selected == 0 else " "} /model  Set a model, or run a single prompt on another model',
                f'{">" if selected == 1 else " "} /mod    Test skill. Reply with the single word ok and do nothing else.',
                '', '  ↑/↓ Navigate · enter Select · tab Complete',
            ]
            return {
                'meta': ['6', '0', str(2 + len(draft)), '1', 'python3'],
                'lines': ['  ok', '', '─' * 60, '> /mod', spinner, border, '> ' + draft, border,
                          *menu, 'accept-edits · Gemini Helium (Low) · low'],
            }
        prefix = [spinner, *(['└ Tip: To disable tips, toggle Show Tips in /settings.'] if with_tip else [])]
        menu = []
        if selected is not None:
            menu = [
                f'{">" if selected == 0 else " "} /logout  Log out',
                f'{">" if selected == 1 else " "} /log     Record a session',
                '',
                '  ↑/↓ Navigate · enter Select · tab Complete',
            ]
        cursor = len(prefix) + 1
        return {
            'meta': [str(cursor), '0', str(2 + len(draft)), '1', 'agy'],
            'lines': [*prefix, border, '> ' + draft, border, *menu, 'esc to cancel  plan · Fixture'],
        }

    empty = snapshot(initial_spinner, '')
    draft_selected = 1 if (not is_plain and not needs_nav) else (0 if needs_nav else None)
    stage = empty
    spinner_index = 0
    spinners = [initial_spinner, next_spinner, '⣟  Loading...']
    if history:
        spinners = ['⣟ Loading...', '⡿ Loading...', '⢿ Loading...']
    generation = 10
    keys = []
    local_raced = False
    paste_count = 0

    def advance_spinner():
        nonlocal spinner_index, generation
        spinner_index = min(spinner_index + 1, len(spinners) - 1)
        generation += 1
        stage['lines'][4 if history else 0] = spinners[spinner_index]

    def drain():
        nonlocal local_raced
        if local_race and not local_raced and stage_has_draft():
            local_raced = True
            advance_spinner()
            bridge._handle_line(b'%output %1 redraw')

    def stage_has_draft():
        return pending_if_shell

    pending_if_shell = False
    monkeypatch.setattr(bridge, '_read_ready', drain)

    async def write(data, *, before_first=None):
        nonlocal stage, generation, paste_count, pending_if_shell
        args = shlex.split(data.decode())
        pending_if_shell = args[0] == 'if-shell'
        if before_first is not None:
            before_first()
        pending_if_shell = False
        rows = []
        if args[0] == 'display-message':
            rows = [native_meta(stage, generation=str(generation))]
        elif args[0] == 'capture-pane':
            rows = list(stage['lines'])
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
        elif args[0] == 'paste-buffer':
            paste_count += 1
            stage = snapshot(spinners[spinner_index], text, selected=draft_selected)
        elif args[0] == 'if-shell':
            key = fixture_key(args)
            keys.append(key)
            if case == 'slash-navigate-refused-once' and key == 'Down' and keys.count('Down') == 1:
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                rows = [submission.KEY_REFUSED]
            elif case == 'slash-navigate-refused-twice' and key == 'Down':
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                rows = [submission.KEY_REFUSED]
            elif case == 'slash-navigate-and-enter' and key == 'Down':
                advance_spinner()
                stage = snapshot(spinners[spinner_index], text, selected=1)
            elif case == 'slash-navigate-selection-changed' and key == 'Down':
                advance_spinner()
                stage = snapshot(spinners[spinner_index], text, selected=1)
            elif case == 'slash-navigate-selection-changed' and key == 'C-m':
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                stage = snapshot(spinners[spinner_index], text, selected=0)
                rows = [submission.KEY_REFUSED]
            elif case == 'slash-direct-menu-changed' and key == 'C-m':
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                stage = snapshot(spinners[spinner_index], text, selected=0)
                rows = [submission.KEY_REFUSED]
            elif case == 'slash-refused-twice' and key == 'C-m':
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                rows = [submission.KEY_REFUSED]
            elif history and is_plain:
                if len(keys) <= 6:
                    advance_spinner()
                    stage['lines'][0] += ' output'
                    if case == 'plain-approval':
                        from question_screen import AGY_APPROVAL_CONTROLS
                        stage['lines'].append(AGY_APPROVAL_CONTROLS)
                    elif case == 'plain-question':
                        stage['lines'][0] = '> 1. Continue?'
                    elif case == 'plain-picker':
                        stage = snapshot(spinners[spinner_index], text, selected=0)
                    elif case == 'plain-draft':
                        stage['lines'][6] = '> Changed text'
                    bridge._approval_revisions['%1'] = generation
                    rows = [submission.KEY_REFUSED]
                else:
                    stage = snapshot(spinners[spinner_index], '')
            elif is_plain and case != 'plain-running-command':
                if len(keys) == 3 and case == 'plain-refused-then-unknown':
                    # Enter could have reached the editor. Never issue another.
                    return composer_reply(bridge, args, [], ok=False)
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                if len(keys) == 2 and case == 'plain-refused-then-edited':
                    stage['lines'][2] = '> New draft'
                rows = [submission.KEY_REFUSED]
            elif key == 'Down':
                stage = snapshot(spinners[spinner_index], text, selected=1)
            elif key == 'C-m' and not local_race and keys.count('C-m') == 1:
                advance_spinner()
                bridge._approval_revisions['%1'] = generation
                rows = [submission.KEY_REFUSED]
            else:
                stage = snapshot(spinners[spinner_index], '')
        else:
            pytest.fail(f'unexpected tmux command: {args}')
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    result = await bridge.submit_prompt('%1', text, diagnostics=diagnostics)
    assert paste_count == 1
    if case == 'plain-streaming':
        assert (result, diagnostics, keys) == ('accepted', {}, ['C-m'] * 7)
    elif history and is_plain:
        assert (result, diagnostics, keys) == ('unknown', {'reason': 'screen-changed-before-key'}, ['C-m'])
    elif is_plain and case != 'plain-running-command':
        attempts = {'plain-refused-then-unknown': 3, 'plain-refused-then-edited': 2, 'plain-always-refused': 5}
        assert result == 'unknown' and keys == ['C-m'] * attempts[case]
    elif case in ('slash-navigate-selection-changed', 'slash-direct-menu-changed'):
        assert result == 'unknown' and diagnostics == {'reason': 'screen-changed-before-key'}
        assert keys.count('C-m') == 1
    elif case == 'slash-refused-twice':
        assert result == 'unknown' and diagnostics == {'reason': 'screen-changed-before-key'}
        assert keys == ['C-m', 'C-m']
    elif case == 'slash-navigate-refused-twice':
        assert result == 'unknown' and diagnostics == {'reason': 'screen-changed-before-key'}
        assert keys == ['Down', 'Down']
    elif case == 'slash-navigate-and-enter':
        assert result == 'accepted' and not diagnostics
        assert keys == ['Down', 'C-m', 'C-m']
    elif case == 'slash-navigate-refused-once':
        assert result == 'accepted' and not diagnostics
        assert keys == ['Down', 'Down', 'C-m', 'C-m']
    elif local_race:
        assert result == 'accepted' and not diagnostics
        assert local_raced and keys == ['C-m']
    else:
        assert result == 'accepted' and not diagnostics
        assert keys == ['C-m', 'C-m']


@pytest.mark.parametrize('provider', ['dsh', 'hermes', 'agy-no-generation'])
def test_other_providers_still_block_slash_menu_navigation_while_running(provider):
    if provider == 'dsh':
        snapshot = json.loads(json.dumps(next(
            c['view'] for c in SKILL_PROMPTS['dsh']['cases'] if c['case'] == 'log')))
        snapshot['lines'].append('esc to interrupt')
        view = submission.frame(native_meta(snapshot, generation='10'), snapshot['lines'], '%1')
    elif provider == 'hermes':
        snapshot = next(c['view'] for c in SKILL_PROMPTS['hermes']['cases'] if c['case'] == 'log')
        view = replace(submission.frame(native_meta(snapshot, generation='10'), snapshot['lines'], '%1'),
                       running=True)
    else:
        border = '─' * 60
        snapshot = {
            'meta': ['2', '0', '6', '1', 'agy'],
            'lines': ['⣯  Running command... 3s', border, '> /log', border,
                      '> /logout  Log out', '  /log     Record a session',
                      '  ↑/↓ Navigate · enter Select · tab Complete', 'esc to cancel  plan · Fixture'],
        }
        view = submission.frame(native_meta(snapshot, generation=''), snapshot['lines'], '%1')
    assert view.running is True
    assert view.selected is True
    assert view.command_menu is not None and view.command_menu.selected_index == 0
    assert submission.slash_navigation_key(view, '/log') is None


@pytest.mark.asyncio
@pytest.mark.parametrize('text,case', [
    (text, case) for text in ('/mod', 'Check status', 'scrolled')
    for case in ('success', 'reregistered', 'expired', 'unknown', 'twice')
] + [('scrolled', 'local'), ('scrolled', 'local-reregistered'), ('scrolled', 'changed'),
     ('Check status', 'local'), ('Check status', 'local-reregistered'), ('Check status', 'streaming'),
     *[('Check status', 'padding-' + change) for change in
       ('only', 'queue', 'draft', 'leading', 'cursor', 'style', 'rows')]])
async def test_agy_strict_mobile_rechecks_target_before_retry(monkeypatch, tmp_path, text, case):
    from contextlib import nullcontext
    from mobile_input import InputCoordinator

    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', .003)

    scrolled = text == 'scrolled'
    if scrolled:
        from test_agy_scrolled_draft import DRAFT, EMPTY, HEAD, TEXT
        text = TEXT
    border = '─' * 60
    is_slash = text.startswith('/')

    def snapshot(spinner, draft, moved=False):
        if scrolled:
            frame = DRAFT if draft else EMPTY
            lines = frame['lines'].copy()
            lines[len(HEAD) - 1] = spinner
            return {'meta': frame['meta'].split('\t')[4:9], 'lines': lines}
        menu = ([(' ' if moved else '>') + ' /model  Set model',
                 ('>' if moved else ' ') + ' /mod    Test skill', '', '  ↑/↓ Navigate · enter Select · tab Complete']
                if (is_slash and draft) else [])
        if case.startswith('padding-'):
            return {
                'meta': ['6', '0', str(2 + len(draft)), '1', 'agy'],
                'lines': ['output', spinner, '└ Tip: Help', '▸ First'.ljust(80), '▸ Second', border,
                          '> ' + draft, border, 'Press up to edit queued messages    auto · Fixture · high'],
            }
        if case == 'streaming':
            return {
                'meta': ['5', '0', str(2 + len(draft)), '1', 'agy'],
                'lines': [f'output {len(keys)}', spinner, '▸ First', '▸ Second', border, '> ' + draft,
                          border, 'Press up to edit queued messages    auto · Fixture · high'],
            }
        return {
            'meta': ['2', '0', str(2 + len(draft)), '1', 'agy'],
            'lines': [spinner, border, '> ' + draft, border, *menu, 'esc to cancel  plan · Fixture'],
        }

    keys = []
    stage = snapshot('⣯  Running command... 3s', '')
    generation = 10
    paste_count = 0

    bridge.panes['%1'] = SimpleNamespace(height=24)
    descriptor = dict(name='Fixture', ref=17, bridge=bridge, session='Fixture',
                      pane_id='%1', incarnation=bridge._incarnation)
    registry = {'Fixture': 17}
    checks, delivered = [], []

    async def verify(name, ref):
        checks.append(registry[name])
        return registry[name] == ref

    def valid():
        return not (keys and case == 'expired')

    resolver = SimpleNamespace(admission=lambda row, deadline: nullcontext(row))
    coordinator = InputCoordinator(resolver, None, verify_instance_target=verify)

    async def write(data, *, before_first=None):
        nonlocal stage, generation, paste_count
        if case.startswith('local') and data.startswith(b'if-shell') and generation == 10:
            generation += 1
            bridge._approval_revisions['%1'] = generation
            stage = snapshot('⡿  Running command... 4s', text)
            if case == 'local-reregistered':
                registry['Fixture'] = 18
            before_first()
            pytest.fail('a stale Enter reached tmux')
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        rows = []
        if args[0] == 'display-message':
            rows = [native_meta(stage, generation=str(generation))]
        elif args[0] == 'capture-pane':
            rows = list(stage['lines'])
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
        elif args[0] == 'paste-buffer':
            paste_count += 1
            stage = snapshot('⣯  Running command... 3s', text)
        elif args[0] == 'if-shell':
            keys.append(fixture_key(args))
            generation += 1
            bridge._approval_revisions['%1'] = generation
            if (len(keys) == 1 and case != 'local') or case == 'twice' or (case == 'streaming' and len(keys) == 2):
                stage = snapshot('⡿  Running command... 4s', text)
                if case.startswith('padding-'):
                    stage['lines'][2:5] = ['└ Tip: Help'.ljust(80), '▸ First'.ljust(41), '▸ Second'.ljust(80)]
                    stage['lines'][6] = stage['lines'][6].ljust(80)
                    if case == 'padding-queue':
                        stage['lines'][3] = '▸ F1rst'.ljust(41)
                    elif case == 'padding-draft':
                        stage['lines'][6] = '> Check  status'
                    elif case == 'padding-leading':
                        stage['lines'][3] = ' ▸ First'
                    elif case == 'padding-cursor':
                        stage['meta'][2] = str(3 + len(text))
                    elif case == 'padding-style':
                        stage['lines'][4] = '\x1b[41m' + stage['lines'][4]
                    elif case == 'padding-rows':
                        stage['lines'].append('')
                if case == 'changed':
                    stage['lines'][1] = 'Different output'
                if case == 'reregistered':
                    registry['Fixture'] = 18  # Same name, pane and bridge, different recipient.
                if case == 'unknown':
                    return composer_reply(bridge, args, [], ok=False)
                rows = [submission.KEY_REFUSED]
            else:
                delivered.append(keys[-1])
                stage = snapshot('⡿  Running command... 4s', text if keys[-1] == 'Down' else '', moved=True)
        else:
            pytest.fail(f'unexpected tmux command: {args}')
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    result = await bridge.send_confirmed_input(
        '%1', text, admission=coordinator._admission(descriptor, valid), valid=valid,
        claim=lambda: True, diagnostics=diagnostics)
    assert paste_count == 1
    first = 'Down' if is_slash else 'C-m'
    if case == 'local':
        assert result == 'accepted' and keys == delivered == ['C-m']
    elif case == 'local-reregistered':
        assert result == 'unknown' and not keys
        assert checks[-1] == 18 and diagnostics['reason'] == 'input_target_changed'
    elif case == 'streaming':
        assert result == 'accepted' and keys == ['C-m'] * 3 and delivered == ['C-m']
    elif case in ('success', 'padding-only'):
        assert result == 'accepted'
        assert delivered == (['Down', 'C-m'] if is_slash else ['C-m'])
        assert keys == [first, *delivered]
    else:
        assert delivered == []
        assert keys == [first] * (2 if case == 'twice' else 1)
        if case == 'reregistered':
            assert checks[-1] == 18 and diagnostics['reason'] == 'input_target_changed'
        if case == 'twice':
            assert diagnostics['reason'] == 'screen-changed-before-key'
        assert result == ('drafted' if case == 'twice' and not is_slash else 'unknown')


@pytest.mark.asyncio
@pytest.mark.parametrize('variant', ['default', 'working', 'profile', 'tall', 'clipped'])
async def test_cockpit_refuses_send_while_hermes_model_picker_is_open(monkeypatch, tmp_path, variant):
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, 'Fixture', 'tmux',
                                                            history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'foreground_job', lambda view, editor: (view.process, 'fixture-birth'))
    monkeypatch.setattr(submission, 'POLL', .001)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', 0)

    if variant == 'tall':
        items = [f'│ {"❯ " if i == 0 else "  "}/cmd-{i:02d}  —  Description {i:<39} │' for i in range(44)]
        panel = [
            '╭─ ⚙ Command Palette ────────────────────────────────────────────────╮',
            '│                                                                    │',
            '│ 100 commands · ↑↓ navigate · Enter select · Esc cancel             │',
            '│                                                                    │',
            *items,
            '│                                                                    │',
            '╰────────────────────────────────────────────────────────────────────╯',
            '', '',
        ]
    elif variant == 'clipped':
        panel = [
            '╭─ ⚙ Command Palette ────────────────────────────────────────────────╮',
            '│                                                                    │',
            '│ 100 commands · ↑↓ navigate · Enter select · Esc cancel             │',
            '│                                                                    │',
            '│ ❯ /model  —  Switch model                                          │',
            '│     wrapped description line clipped before bottom border          │',
        ]
    else:
        panel = [
            '╭─ ⚙ Model Picker — Select Provider ─────────────────────────────────╮',
            '│                                                                    │',
            '│ Current: deepseek-flash on Custom endpoint                         │',
            '│                                                                    │',
            '│ ❯ custom-provider (2 models)  ← current                            │',
            '│   Other provider (4 models)                                        │',
            '│   Cancel                                                           │',
            '│                                                                    │',
            '╰────────────────────────────────────────────────────────────────────╯',
            '', '',
        ]
    prompt_line = {
        'working': '☤ ❯ \x1b[3mmsg=queue · /queue · /bg · /steer · Ctrl+C cancel\x1b[0m',
        'profile': 'coder ❯ \x1b[3mTurn these notes into a to-do list\x1b[0m',
    }.get(variant, '❯ \x1b[3mTurn these notes into a to-do list\x1b[0m')
    cursor_col = {'working': '4', 'profile': '8'}.get(variant, '2')
    picker_lines = [*panel, '─' * 80, prompt_line, '─' * 80]
    cursor_row = str(len(picker_lines) - 2)
    stage = {'meta': [cursor_row, '0', cursor_col, '1', 'python3.14'], 'lines': picker_lines}
    writes = []

    async def write(data, *, before_first=None):
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        if args[0] == 'display-message':
            rows = [native_meta(stage, generation='10')]
        elif args[0] == 'capture-pane':
            rows = list(stage['lines'])
        else:
            writes.append(args[0])
            rows = []
        composer_reply(bridge, args, rows, revision=bridge._approval_generation('%1'))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    result = await bridge.submit_prompt('%1', 'do not confirm picker', diagnostics=diagnostics)
    assert result == 'refused'
    assert diagnostics['reason'] == 'editor-not-ready'
    assert writes == []


@pytest.mark.asyncio
async def test_hermes_steer_works_when_80_col_title_clips_timer(monkeypatch, tmp_path):
    status = ' ☤ deepseek-flash │ 0/1M │ [░░░░░░░░░░] 0% │ 1m │ .. ─ Synthetic task...'
    rule = '─' * 80
    hint = '☤ ❯ \x1b[3mmsg=interrupt · /queue · /bg · /steer · Ctrl+C cancel\x1b[0m'
    working_lines = [status, rule, hint, rule]
    working = {'meta': ['2', '0', '4', '1', 'python3.14', ''], 'lines': working_lines}
    working['meta'].extend(['0:100:%1:$1:@1:200:2:4:80:24:0:0:0', ''])
    view = submission.frame(native_meta(working), working['lines'], '%1', steer=True)
    assert view is not None and view.editor == 'hermes' and view.hermes_busy and view.running

    # Idle prompt with the same clipped status line must stay non-running.
    idle = {'meta': ['2', '0', '2', '1', 'python3.14', ''],
            'lines': [status, rule, '❯ \x1b[3mTurn these notes into a to-do list\x1b[0m', rule]}
    idle['meta'].extend(['0:100:%1:$1:@1:200:2:2:80:24:0:0:0', ''])
    idle_view = submission.frame(native_meta(idle), idle['lines'], '%1', steer=True)
    assert idle_view is not None and idle_view.editor == 'hermes' and not idle_view.running

    # Prose quoting a status bar above an idle composer must not read as working.
    prose = {'meta': ['3', '0', '2', '1', 'python3.14', ''],
             'lines': [' ☤ deepseek-flash │ 0/1M │ ⏱ 4s', status, rule, '❯ ', rule]}
    prose['meta'].extend(['0:100:%1:$1:@1:200:3:2:80:24:0:0:0', ''])
    prose_view = submission.frame(native_meta(prose), prose['lines'], '%1', steer=True)
    assert prose_view is not None and not prose_view.running

