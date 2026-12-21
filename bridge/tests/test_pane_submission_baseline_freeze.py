"""Freeze Cockpit decisions across the PR 2 dependency split and PR 4 core switch."""
import importlib
import json
import os
import socket
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import pane_submission as submission


RULE = '─' * 80
PANE = '%1'
SOCKET = '/tmp/fixture.sock'
PROOF = 'v1:200:queue:defaults:0:1800000001000'
HINT = '\x1b[90m[topic]\x1b[39m'
SPINNER = '⣯  Running command... 1m 2s'
CAPTURES = json.loads((Path(__file__).parent / 'fixtures/pane_slash_harnesses.json').read_text(encoding='utf-8'))


def metadata(command, y, x, *, generation='17', steer_state=None, preparing='0', path=SOCKET):
    fields = [str(path), '100', PANE, '200', str(y), '0', str(x), '1', command]
    if generation is not None:
        fields.extend([preparing, f'{generation}:100:%1:$7:@8:200:{y}:{x}:80:24:0:0:0'])
    if steer_state is not None:
        fields.append(steer_state)
    return '\t'.join(fields)


@pytest.mark.parametrize('steer', [False, True])
def test_metadata_wire_format_and_key_guard(steer):
    state_format = ('#{pane_output_generation}:#{pid}:#{pane_id}:#{session_id}:#{window_id}:#{pane_pid}:'
                    '#{cursor_y}:#{cursor_x}:#{pane_width}:#{pane_height}:#{pane_in_mode}:#{pane_dead}:#{alternate_on}')
    fields = ['#{socket_path}', '#{pid}', '#{pane_id}', '#{pane_pid}', '#{cursor_y}', '#{pane_in_mode}',
              '#{cursor_x}', '#{bracket_paste_flag}', '#{pane_current_command}', '#{@orrery-agy-mcp-preparing}',
              state_format]
    if steer:
        fields.append('#{@orrery-agy-steer-state}')
    assert submission.metadata_command(PANE, steer=steer) == ['display-message', '-p', '-t', PANE, '\t'.join(fields)]

    meta = metadata('agy', 1, 2, preparing='1', steer_state=PROOF if steer else None)
    rows = [RULE, '> ', RULE, 'plan']
    view = submission.frame(meta, rows, PANE, steer=steer)
    assert view.identity == (Path(SOCKET), 100, PANE, 200)
    assert view.empty and view.mcp_preparing and view.has_output_generation
    assert view.key_state == '17:100:%1:$7:@8:200:1:2:80:24:0:0:0'
    assert view.agy_steer_state == (PROOF if steer else '')
    assert submission.observed_key_command(PANE, view, 'C-m') == [
        'if-shell', '-F', '-t', PANE, f'#{{==:{state_format},{view.key_state}}}',
        'send-keys -t %1 C-m', 'display-message -p orrery-pane-key-state-changed']
    assert submission.frame(meta, rows, PANE, steer=not steer) is None


@pytest.mark.parametrize('bad_state', ['', '17:100:%1:200:1:2:80:24:0:0:0'])
def test_malformed_key_proof_rejects_the_frame(bad_state):
    fields = metadata('agy', 1, 2).split('\t')
    fields[10] = bad_state
    assert submission.frame('\t'.join(fields), [RULE, '> ', RULE, 'plan'], PANE) is None


def test_dsh_exit_with_a_leftover_character_outside_the_box():
    # Telemetry dsh-exit-leftover-80, rows 14–19 with SGR removed. Core's
    # _box_edge ignores stray characters left beyond the closing corner.
    rows = [''] * 14 + [
        '  ╭─ commands · 1 items ─────────────────────────────────────────────────────╮e',
        '  │ ❯ exit     Exit xxxxxxx                                                  │',
        '  ╰──────────────────────────────────────────────────────────────────────────╯',
        '  ╭──────────────────────────────────────────────────────────────────────────╮',
        '  ⌸ ❯ /exit                                                                  ⛶',
        '  ╰──────────────────────────────────────────────────────────────────────────╯',
    ] + [''] * 4
    meta = metadata('dsh', 18, 11)
    view = submission.frame(meta, rows, PANE)
    assert view.dsh and view.selected and view.draft == '/exit'
    assert view.selected_command == '/exit' and view.command_menu.candidates == ('/exit',)
    assert submission.ready(view, '/exit') is True
    rows[14] = rows[14].removesuffix('e')
    assert submission.ready(submission.frame(meta, rows, PANE), '/exit') is True


@pytest.mark.parametrize('editor,steer,running', [
    ('hermes', False, False), ('hermes', True, True),  # ⏲ counts only for Steer.
    ('agy', False, True),  # Generating... above a tip.
])
def test_busy_help_replays_distinguish_paste_policy_from_activity(editor, steer, running):
    case = next(c['view'] for c in CAPTURES[editor]['cases'] if c['case'] == 'slash-busy')
    y, _, x, _, command = case['meta']
    meta = metadata(command, y, x, steer_state='' if steer else None)
    view = submission.frame(meta, case['lines'], PANE, steer=steer)
    assert view.editor == editor and view.running is running
    assert view.selected_command == '/help' and submission.ready(view, '/help')
    if editor == 'hermes':
        assert view.hermes_busy and not view.allows_paste('notice') and view.allows_paste('notice', operator=True)


def agy_menu(*, generation='17', selected=0, above=()):
    rows = [*above, RULE, '> /log', RULE,
            ('> ' if selected == 0 else '  ') + '/logout  Log out',
            ('> ' if selected == 1 else '  ') + '/log     Record a session',
            '  ↑/↓ Navigate · enter Select · tab Complete', 'plan']
    meta = metadata('agy', len(above) + 1, 6, generation=generation)
    return submission.frame(meta, rows, PANE)


def test_working_agy_navigation_needs_generation_and_only_ignores_spinner_changes():
    # Regression #799 allows an arrow across a timed spinner repaint.
    before = agy_menu(above=(SPINNER, '└ Tip: fixture'))
    after = agy_menu(generation='18', selected=1, above=('⣷  \x1b[90mGenerating...\x1b[39m', '└ Tip: fixture'))
    changed = agy_menu(generation='18', selected=1, above=(SPINNER, '└ Tip: changed'))
    assert before.running and after.running
    assert submission.picker_key(before, '/log') == 'Down'
    assert submission.picker_effect_matches(before, after, 'Down')
    assert not submission.picker_effect_matches(before, changed, 'Down')
    for generation in ('', None):
        legacy = agy_menu(generation=generation, above=(SPINNER,))
        assert legacy.running and legacy.selected
        assert submission.picker_key(legacy, '/log') is None


def test_spinner_retry_maps_the_live_row_across_joined_wraps():
    def retry(spinner, draft='> draft  '):
        editor = [spinner, RULE, draft, RULE, 'plan']
        aligned = ['⣷ Generating…', 'a wrapped', 'line', '', *editor]
        exact = [aligned[0], 'a wrapped line', '', *editor]
        return submission.agy_spinner_screen(exact, aligned, 6)

    before = retry(SPINNER)
    assert before is not None and before == retry('⣷ Generating…')
    assert before != retry(SPINNER, '> draft')


@pytest.mark.parametrize('above', [(' ' + SPINNER,), ('⣯   Running command... 2s',), (SPINNER, '⣷ Generating…')])
def test_indented_or_ambiguous_spinners_stay_literal(above):
    rows = [*above, RULE, '> draft', RULE, 'plan']
    assert submission.agy_spinner_screen(rows, rows, len(above) + 1) == rows


def test_wrapped_claude_capsule_requires_a_complete_marker():
    meta = metadata('claude', 2, 8)
    rows = [RULE, '❯ [Pasted text #1 +5', '  lines]', RULE]
    text = 'one\ntwo\nthree\nfour\nfive\nsix'
    assert submission.ready(submission.frame(meta, rows, PANE), text)
    rows[2] = '  lines'
    assert not submission.ready(submission.frame(meta, rows, PANE), text)


@pytest.mark.parametrize('summary,ready', [
    ('3 lines・9 chars・Hi🙂…', True), ('3 lines・8 chars', False), ('2 lines・9 chars', False),
])
def test_dsh_preview_and_narrow_pill_count_utf16_and_final_empty_row(summary, ready):
    rows = [RULE, '  ⌸ ❯   ⛶', f'      \x1b[38;5;145m▸ {summary}・hover to peek\x1b[39m', '', RULE]
    view = submission.frame(metadata('dsh', 3, 6), rows, PANE)
    assert view.dsh and submission.ready(view, 'Hi🙂\nbye\n') is ready


@pytest.mark.parametrize('lines,ready', [(2, True), (3, False)])
def test_agy_final_lf_terminates_a_line(lines, ready):
    draft = f'> [Pasted text #2 +{lines} lines]'
    view = submission.frame(metadata('agy', 1, len(draft)), [RULE, draft, RULE, 'auto'], PANE)
    assert submission.ready(view, 'one\ntwo\n') is ready


def agy_completed(hint=HINT, *, x=7, generation=''):
    rows = [RULE, '> /log ' + hint, RULE, 'plan']
    return submission.frame(metadata('agy', 1, x, generation=generation), rows, PANE)


def test_only_a_legacy_gray_argument_hint_at_the_caret_is_stripped():
    assert agy_completed().draft == '/log'
    assert agy_completed('[topic]').draft == '/log [topic]'
    assert agy_completed(x=14).draft == '/log [topic]'
    assert agy_completed(generation='17').draft == '/log [topic]'
    assert agy_completed(generation=None).draft == '/log [topic]'


def test_legacy_agy_requires_a_verified_tab_and_stable_completion(clock):
    selected = agy_menu(generation='', selected=1)
    assert submission.picker_key(selected, '/log') == 'Tab'
    assert submission.observed_key_command(PANE, selected, 'C-m') is None
    completed = agy_completed()
    assert submission.picker_generation_available(selected, completed)
    assert submission.picker_effect_matches(selected, completed, 'Tab')
    assert submission.ready(completed, '/log')
    wait = submission.SlashMenuWait('/log')
    assert not wait.ready(selected)
    clock(2 * submission.SLASH_MENU_WAIT)
    assert not wait.ready(completed)
    assert wait.ready(completed, picker_verified=True)
    for changed in (agy_completed('', x=6), replace(completed, draft='/logout'),
                    replace(completed, process=201), replace(completed, running=True)):
        assert not submission.picker_effect_matches(selected, changed, 'Tab')
        assert not submission.picker_effect_matches(completed, changed)


def test_generation_loss_never_downgrades_to_legacy_navigation():
    current = agy_menu()
    legacy = agy_menu(generation='')
    missing = agy_menu(generation=None)
    assert not submission.picker_generation_available(current, legacy)
    assert not submission.picker_generation_available(current, missing)
    assert not submission.picker_generation_available(legacy, missing)
    assert submission.observed_key_command(PANE, legacy, 'Down')[5] == 'send-keys -t %1 Down'
    assert submission.observed_key_command(PANE, missing, 'Down') is None


@pytest.fixture
def clock(monkeypatch):
    now = 0.0

    def advance(seconds):
        nonlocal now
        now += seconds

    monkeypatch.setattr(submission.time, 'monotonic', lambda: now)
    monkeypatch.setattr(submission.time, 'sleep', advance)
    return advance


def test_bridge_dependencies_are_lazy_and_cannot_be_silently_skipped(monkeypatch):
    monkeypatch.setitem(sys.modules, 'mobile_input', None)
    monkeypatch.setitem(sys.modules, 'question_screen', None)
    monkeypatch.delitem(sys.modules, 'pane_submission')
    isolated = importlib.import_module('pane_submission')
    rows = [SPINNER, RULE, '> ', RULE, 'plan']
    view = isolated.frame(metadata('agy', 2, 2), rows, PANE)
    assert view.empty
    with pytest.raises(ImportError):
        isolated.foreground_job(view, 'agy')
    with pytest.raises(ImportError):
        isolated.frame(metadata('agy', 2, 2, steer_state=''), rows, PANE, steer=True)
    with pytest.raises(ImportError):
        isolated.agy_spinner_screen(rows, rows, 2)


def test_question_panel_blocks_steer_and_spinner_retry():
    rows = ['Fixture needs your input', SPINNER, RULE, '> draft', RULE, 'plan']
    view = submission.frame(metadata('agy', 3, 7, steer_state=PROOF), rows, PANE, steer=True)
    assert view.running and not view.steer_editor and not view.native_queue_ready
    assert submission.agy_spinner_screen(rows, rows, 3) is None


def test_submit_resumes_only_the_recorded_paste_after_lock_contention(monkeypatch, tmp_path, clock):
    # Bind a short relative name for try_lock even under long pytest paths.
    monkeypatch.chdir(tmp_path)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind('pane.sock')
    notice = 'ORRERY Mail notification: message #1 from Fixture: first'
    draft = ''
    writes = []
    reasons = []

    def command(*args, **kwargs):
        nonlocal draft
        output = ''
        if args[0] == 'display-message':
            meta = metadata('agy', 1, 2 + len(draft), path=tmp_path / 'pane.sock')
            trailer = [meta] if args.count(';') == 2 else []
            output = '\n'.join([meta, RULE, '> ' + draft, RULE, 'plan', *trailer, ''])
        elif args[0] == 'if-shell':
            writes.append(args[5])
            if writes.count(args[5]) == 1:
                output = 'orrery-pane-key-state-changed\n'
            else:
                draft = ''
        elif args[0] == 'paste-buffer':
            writes.append('paste')
            draft = f'[Pasted text #1 {len(notice)} chars]'
        else:
            assert args[0] in ('load-buffer', 'delete-buffer')
        return SimpleNamespace(returncode=0, stdout=output)

    def submit(text):
        return submission.submit(command, lambda: True, PANE, text, on_wait=reasons.append)

    held = submission.try_lock(submission.capture(command, PANE))
    assert held is not None
    try:
        assert submit(notice) == 'refused' and reasons == ['pane_locked']
        assert writes == []
    finally:
        os.close(held)

    enter = 'send-keys -t %1 C-m'
    assert submit(notice) == 'unknown' and writes == ['paste', enter]
    assert submit(notice.replace('#1', '#2')) == 'refused'  # Same visible count, different receipt.
    assert submit(notice) == 'accepted' and writes == ['paste', enter, enter]
    assert reasons == ['pane_locked', 'screen_changed_before_key', 'editor_not_empty']


def test_agy_tool_running_only_counts_in_tail_between_rules():
    tool = '● [12:34:56] Bash running'
    stale = submission.frame(metadata('agy', 2, 2), [tool, RULE, '> ', RULE, 'plan'], PANE)
    active = submission.frame(metadata('agy', 1, 2), [RULE, '> ', RULE, tool, RULE, 'plan'], PANE)
    assert stale.running is False
    assert active.running is True
    assert submission._agy_running([tool], [RULE, 'plan'], menu=False) is False
    assert submission._agy_running([], [RULE, tool, RULE, 'plan'], menu=False) is True


def test_hermes_prompt_row_is_not_classified_as_status():
    assert submission.HERMES_STATUS.match('☤ ❯ /help') is None
    assert submission.HERMES_STATUS.match('☤ working') is not None
    assert submission.HERMES_STATUS.match('left │ ☤ ❯') is None
