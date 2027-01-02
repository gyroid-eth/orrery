"""Run the cockpit WebSocket and watcher against terminal editors in isolated tmux."""

import asyncio
import contextlib
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from unicodedata import east_asian_width

from aiohttp import ClientSession
from aiohttp.test_utils import TestServer
import pytest

import mobile_access
import mobile_input
import orrery_backend as backend
import pane_submission as submission


COMMANDS = {
    'claude': ('/log', '/compact', '/help', '/model', '/config'),
    'codex': ('/status', '/model'),
    'dsh': ('/help', '/model'),
    'hermes': ('/help', '/model'),
    'agy': ('/help', '/model'),
}
PLAIN = 'ORRERY Mail notification: synthetic check.'
LINK = 'https://example.com'
BUSY_STATES = {'busy', 'tool', 'starting', 'spinner', 'working'}
SPINNER_LINE_CHANGES = {
    'static': ('⠁ Working…', '⠂ Working…'),
    'trailing': ('static text', 'static text '),
    'leading': ('static text', ' static text'),
    'internal': ('static text', 'static  text'),
}
SLASH_VIEWS = {
    ('claude', '/help'): ['Help  General   Commands   Custom commands', '←/→ to switch · Esc to close'],
    ('claude', '/model'): ['Select model', 's to use this session only · Enter to save · Esc to cancel'],
    ('claude', '/config'): ['│ ⌕ Search settings… │', '↓ to navigate · ↑ to switch tabs · Esc to go back'],
    ('codex', '/model'): ['Select Model and Effort', '› 1. GPT-6.1-Sol', 'enter select · esc back'],
    ('dsh', '/model'): ['Model', 'Tab / Shift+Tab providers · ↑/↓ model · Enter select · Esc cancel'],
    ('hermes', '/model'): ['╭─ cli.tui.picker_title_provider ─╮', '│ │', '│ cli.tui.picker_current_hint │'],
    ('agy', '/help'): ['Antigravity CLI   general    commands    shortcuts',
                       'Keyboard: ↑/↓ Navigate  ←/→ Switch View  esc Close', 'auto · Gemini 3.8 Flash (Low) · low'],
    ('agy', '/model'): ['Switch Model', 'Keyboard: ↑/↓ Navigate  ←/→ Effort  enter Select',
                        'esc Go Back', 'auto · Gemini 3.8 Flash (Low) · low'],
}


def notice_text(size):
    body = ('第3ターン「みかん」は「み」で始まっているので、しりとりとしては成立しています。 ⏎ '
            'ただし「ん」で終わるため、通常ルールでは負けになります。 ⏎ ')
    return ('ORRERY Mail notification: message from Tester [normal]: しりとり. '
            'Body (complete; no inbox fetch needed): ' + body * 30)[:size]


def wrap_notice(prompt, text, width):
    rows = ['']
    column = 0
    for char in prompt + text:
        cells = 2 if east_asian_width(char) in ('F', 'W') else 1
        if column + cells > width:
            rows.append('')
            column = 0
        rows[-1] += char
        column += cells
    if column == width:
        rows.append('')
        column = 0
    return rows, column


def notice_rows(harness, prompt, text, width):
    if harness == 'dsh' and len(text) >= 900:
        chars = len(text.encode('utf-16-le')) // 2
        pill = f'\x1b[38;5;145m▸ 1 lines・{chars} chars・hover to peek\x1b[39m'
        return [prompt + ' ' * (width - len(prompt) - 1) + '⛶', '    ' + pill, ''], len(prompt)
    if len(text) >= 900:
        summary = {
            'claude': '[Pasted text #1]',
            'codex': f'[Pasted Content {len(text)} chars]',
            'agy': f'[Pasted text #1 {len(text)} chars]',
        }.get(harness)
        if summary is not None:
            styled = f'\x1b[38;5;6m{summary}\x1b[39m' if harness == 'codex' else summary
            return [prompt + styled], len(prompt) + len(summary)
    if harness == 'dsh':
        rows, column = wrap_notice('', text, width - len(prompt))
        return [prompt + rows[0], *rows[1:]], column if len(rows) > 1 else column + len(prompt)
    rows, column = wrap_notice(prompt, text, width)
    return rows[-8:] if harness == 'hermes' else rows, column


def run_remote_keys(entered):
    """Record what the terminal received while stepping through an approval."""
    def draw(*lines):
        os.write(1, ('\x1b[2J\x1b[H' + '\r\n'.join(lines)).encode())

    def receive(expected, result):
        received = b''.join(os.read(0, 1) for _ in expected)
        with entered.open('a') as output:
            output.write(json.dumps([result, received.hex()]) + '\n')
        assert received == expected

    draw('Remote fixture ready', '❯ ')
    receive("a;-'日\t\x7f\r".encode(), 'typed')
    draw('Allow the fixture action?', '› 1. Allow once', '  2. Deny', 'Use ↑/↓, or type 1 or 2. Enter to confirm.')
    receive(b'\x1b[B\x1b[A2\r', 'approval denied')
    draw('Response received: denied', 'Press Esc to close.')
    receive(b'\x1b', 'escape')
    draw('Dialog closed', 'Running fixture turn. Ctrl-C to stop.')
    receive(b'\x03', 'interrupt')
    draw('Fixture turn interrupted')


def run_editor(harness, state, width, entered):
    """Draw each native prompt and picker with a raw bracketed-paste receiver."""
    import tty

    tty.setraw(0)
    border = '─' * width
    busy = state in BUSY_STATES or state.startswith('voice-')
    agy_candidates = (('/log', '/logout', '/changelog') if state == 'slash-candidate-up'
                      else ('/logout', '/log', '/changelog'))
    queued = []
    static_line = None

    def show(text='', *, agy_log_selected=False):
        selected = text if text in COMMANDS[harness] else None
        if harness == 'claude' and text == '/lo':
            selected = '/login'
        if harness == 'claude' and busy and text == '/compact':
            selected = None
        before = ['', '']
        hint = ''
        if harness == 'claude':
            if state == 'voice-stream':
                before.append('❯ Earlier request…' if text else '❯ Earlier request with details')
            if selected:
                before += [f'  ❯ {selected}  Fixture command']
                if selected == '/log':
                    before += ['    /login  Sign in', '    /logout  Sign out']
            if text == '/log ':
                hint = ' \x1b[38;5;246m<テーマ名> [プロジェクト]\x1b[39m'
            before += [border]
            prompt = '❯\xa0'
            after = [border, '  Fixture status | Opus | ctx: 22% used', '  ⏵⏵ auto mode on']
            if busy and not (state == 'voice-stream' and text):
                after[-1] += ' · esc to interrupt'
        elif harness == 'codex':
            if busy:
                before = ['• Working (1s • esc to interrupt)', '']
            if selected:
                before += [f'\x1b[1;7m› {selected}  Fixture command\x1b[0m', '']
            prompt = '› '
            after = ['', '  gpt-fixture default · Context 100% left']
            if state in ('voice-footer', 'voice-mixed'):
                before = (['› Earlier request…'] if text else
                          ['› Earlier request with details', '  continued on another line'])
                before += ['', border]
                after = [border, '  Fixture status', '  continued',
                         '  tab to queue message · esc to interrupt' if text else
                         '  ← for agents · esc to interrupt     ⚠ 2 warnings · f2 to view']
        elif harness == 'dsh':
            if state == 'voice-scroll' and busy and not text:
                before[0] = '❯ Earlier prompt'
            if state == 'voice-tool':
                before[:2] = ['❯ Earlier prompt', 'Tool complete' if text else 'Running tool']
            if selected:
                before += ['╭─ commands · 1 item ─╮', f'│ ❯ {selected[1:]}  Fixture │', '╰' + '─' * 22 + '╯']
            before += [border]
            prompt = '⌸ ❯ '
            after = [border, '  dsh · Fixture']
            if busy:
                after += ['   esc to interrupt']
        elif harness == 'hermes':
            if busy and state in ('tool', 'starting'):
                before += ['\x1b[3m\x1b[38;5;136m  💻 sleep 90 + 1 command  ( 23.1s)\x1b[0m', '']
                if state == 'starting':
                    before += ['Initializing agent…']
                before += [' ☤ model │ 0/128K │ ◷ 2.0s', border]
            else:
                before += ['  ☤ model │ 0/128K │ ⏱ 3s' if busy else '  ☤ Hermes', border]
            prompt = '☤ ❯ ' if busy else '❯ '
            after = [border]
            if selected:
                after += [f'\x1b[48;5;237m{selected}  Fixture command\x1b[0m']
        else:
            if state == 'spinner':
                before = ['⠁ Working…']
                # Exercise one and two pending messages, then a tip with one.
                if len(queued) == 3:
                    before.append('└ Tip: To disable tips, toggle Show Tips in /settings.')
                visible = queued[-1:] if len(queued) == 3 else queued[-2:]
                before.extend(f'▸ {item} (alt+m to send immediately)' for item in visible)
            before += [border]
            prompt = '> '
            after = [border]
            if state.startswith('slash-candidate') and text == '/log':
                selected = '/log' if agy_log_selected or state == 'slash-candidate-selected' else '/logout'
                for command in agy_candidates:
                    after.append(f'{">" if command == selected else " "} {command}  Fixture command')
                    if command == '/log':
                        after.append('        最近の操作履歴を表示します。')
                after += ['↑/↓ Navigate · enter Select · tab Complete']
            elif state == 'slash-literal' and text == '/fixture-unknown':
                after += ['   No matches', '↑/↓ Navigate · enter Select · tab Complete']
            elif selected:
                after += [f'> {selected}  Fixture command', '↑/↓ Navigate · enter Select · tab Complete']
            if state == 'slash-candidate-model' and text == '/model ':
                hint = '\x1b[90m[model]\x1b[39m'
            if queued:
                after += ['Press up to edit queued messages          Fixture · low']
            else:
                after += ['esc to cancel  plan · Fixture' if busy else '  plan · Fixture']
        if state == 'narrow-mail':
            draft, column = notice_rows(harness, prompt, text, width)
            if harness == 'hermes' and width < 60:
                after = []
        else:
            draft = (prompt + text + hint).split('\n')
            if state == 'voice-long' and text:
                parts, column = wrap_notice('', text, width - len(prompt))
                draft = [prompt + parts[0], *(' ' * len(prompt) + row for row in parts[1:])]
                column += len(prompt)
            elif state in ('voice-wrap', 'voice-mixed', 'voice-footer') and text:
                import textwrap
                if harness in ('claude', 'codex'):
                    draft = textwrap.wrap(prompt + text, width, subsequent_indent='  ')
                else:
                    draft = [draft[0][i:i+width] for i in range(0, len(draft[0]), width)]
            if state == 'slow-paste':
                draft = [draft[0], *('  ' + row for row in draft[1:])]
            if state != 'voice-long' or not text:
                column = len(draft[-1]) - len(hint)
            if state == 'links':
                linked = f'\x1b]8;;{LINK}\x1b\\{LINK}\x1b]8;;\x1b\\'
                draft = [row.replace(LINK, linked) for row in draft]
        rows = [*before, *draft, *after]
        cursor = f'\x1b[{len(before) + len(draft)};{column + 1}H'
        os.write(1, ('\x1b[2J\x1b[H' + '\r\n'.join(rows) + cursor).encode())
        if static_line is not None:
            os.write(1, ('\x1b7\x1b[8;1H\x1b[2K' + static_line + '\x1b8').encode())

    if state == 'slash-candidate':
        signal.signal(signal.SIGUSR1, lambda *_: show('/log'))
    if state == 'spinner':
        def change_screen(*_):
            nonlocal static_line
            change = entered.with_suffix('.change').read_text()
            event, _, phase = change.rpartition('-')
            if event in SPINNER_LINE_CHANGES and phase in ('before', 'after'):
                before, after = SPINNER_LINE_CHANGES[event]
                value = before if phase == 'before' else after
                static_line = value
                os.write(1, ('\x1b7\x1b[8;1H\x1b[2K' + value + '\x1b8').encode())
            elif change == 'modal':
                os.write(1, b'\x1b7\x1b[2;1HAllow action? Enter to accept / Esc to cancel\x1b8')
            else:
                show(change)
        signal.signal(signal.SIGUSR1, change_screen)
    if state == 'hermes-retry':
        def redraw(*_):
            nonlocal draft
            draft = entered.with_suffix('.redraw').read_text()
            show(draft)
        signal.signal(signal.SIGUSR1, redraw)
    draft = ''
    os.write(1, b'\x1b[?2004h')
    if state == 'remote-terminal':
        run_remote_keys(entered)
    show()
    start, end = b'\x1b[200~', b'\x1b[201~'
    next_tick = time.monotonic() + .05
    tick = 0

    def read_input():
        nonlocal next_tick, tick
        if state == 'repaint':
            # An idle Antigravity draws the same screen again and again.
            while not select.select([0], [], [], .02)[0]:
                os.write(1, b'\x1b7\x1b[H\x1b8')
        if state in ('spinner', 'working'):
            # A working turn redraws its status line without pause.
            period = .05 if state == 'spinner' else .02
            while not select.select([0], [], [], max(0, next_tick - time.monotonic()))[0]:
                tick += 1
                os.write(1, f'\x1b7\x1b[H{chr(0x2801 + tick % 10)} Working…\x1b8'.encode())
                next_tick = max(next_tick + period, time.monotonic())
        return os.read(0, 1)

    while True:
        first = read_input()
        if not first:
            return
        if first == b'\x03' or (first == b'\x1b' and not select.select([0], [], [], .05)[0]):
            expected_key = b'\x03' if harness == 'hermes' else b'\x1b'
            assert first == expected_key and (busy or harness != 'hermes')
            with entered.open('a') as output:
                output.write(json.dumps('interrupt:' + first.hex()) + '\n')
            busy = False
            show()
            continue
        assert first + bytes(os.read(0, 1)[0] for _ in start[1:]) == start
        raw = bytearray()
        while not raw.endswith(end):
            char = os.read(0, 1)
            if not char:
                return
            raw.extend(char)
        draft = raw[:-len(end)].decode()
        if state == 'slow-paste':
            time.sleep(5.25)
        if state == 'mobile' and harness == 'hermes':
            # Hermes may still be processing the paste when Enter is already
            # readable. Hold back its redraw and consume an early Enter.
            if select.select([0], [], [], .15)[0]:
                assert os.read(0, 1) == b'\r'
        if busy and state in ('voice-ended', 'voice-scroll', 'voice-edited'):
            busy = state == 'voice-scroll'
            show(draft + ('!' if state == 'voice-edited' else ''))
            for _ in draft:
                assert read_input() == b'\x7f'
            busy = False
            show()
            continue
        # A local replacement can leave both the row count and caret unchanged.
        show(draft[:-1] + '!' if state == 'voice-mixed' else draft)
        if state in ('slash-candidate', 'slash-candidate-up', 'slash-candidate-tab-race') and draft == '/log':
            arrow = b'\x1b[A' if state == 'slash-candidate-up' else b'\x1b[B'
            assert b''.join(os.read(0, 1) for _ in range(3)) == arrow
            show(draft, agy_log_selected=True)
        submit_key = read_input()
        if harness == 'agy' and state.startswith('slash-candidate') and submit_key == b'\t':
            # A redraw can move the highlight without changing tmux's cursor
            # metadata. Tab must only update the draft, even in that case.
            if state == 'slash-candidate-tab-race':
                draft = '/logout'
            show(draft + ' ')
            submit_key = read_input()
        assert submit_key == (b'\t' if busy and harness in ('codex', 'dsh') and entered.with_suffix('.queue').exists() else b'\r')
        if re.search(r'(?:^|\s)(?:@|\$|:)\S*$', draft):
            # An open file, skill or emoji list takes Enter and replaces the word.
            draft = draft.rsplit(None, 1)[0] + ' picked '
            show(draft)
            assert read_input() == submit_key
        # Real CLIs drop the spaces after a prompt.
        draft = draft.rstrip(' ')
        with entered.open('a') as output:
            output.write(json.dumps(draft) + '\n')
        if state == 'spinner':
            queued.append(draft)
        modal_command = '/model' if state == 'wrong-modal' else draft
        if modal := SLASH_VIEWS.get((harness, modal_command)):
            os.write(1, ('\x1b[?2004l\x1b[2J\x1b[H' + '\r\n'.join(modal)).encode())
            assert os.read(0, 1) == b'\x1b'
            os.write(1, b'\x1b[?2004h')
        show()


async def receive(ws, kind):
    while True:
        message = await ws.receive_json(timeout=9)
        assert message['type'] != 'error', message
        if message['type'] == kind:
            return message


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', COMMANDS)
@pytest.mark.parametrize('state', ['idle', 'busy'])
@pytest.mark.parametrize('width', [80, 110])
async def test_prompt_submission_routes(monkeypatch, harness, state, width):
    await check_routes(monkeypatch, harness, state, width)


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', COMMANDS)
@pytest.mark.parametrize('state', ['idle', 'busy'])
async def test_a_completion_at_the_end_of_a_prompt_does_not_take_enter(monkeypatch, harness, state):
    await check_routes(monkeypatch, harness, state, 110, prompts=(
        'Ask @MemberB', 'Write to @', 'Pay in $', 'Thanks :smile', 'First line.\nAsk @MemberB'))


@pytest.mark.asyncio
@pytest.mark.parametrize('text,status,draft', [
    ('/lo', 'completion-mismatch', '/lo'),
    ('/log ', 'completion-unverified', '/log'),
])
async def test_claude_control_mode_does_not_enter_unverified_slash(monkeypatch, text, status, draft):
    await check_routes(monkeypatch, 'claude', 'busy', 110, rejected=(text, status, draft))


@pytest.mark.asyncio
async def test_unrelated_slash_view_does_not_confirm_submission(monkeypatch):
    await check_routes(monkeypatch, 'claude', 'wrong-modal', 110)


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['tool', 'starting'])
async def test_hermes_interrupt_requires_current_activity(monkeypatch, state):
    await check_routes(monkeypatch, 'hermes', state, 110)


@pytest.mark.asyncio
@pytest.mark.parametrize('legacy', ['wrapper', 'shell'])
async def test_multiline_submission_without_tmux_paste_flag(monkeypatch, legacy):
    await check_routes(monkeypatch, 'hermes', 'idle', 110, legacy=legacy)


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [
    'same-draft', 'changed-draft', 'missing-draft', 'leading-whitespace', 'trailing-whitespace',
    'different-pane', 'twice', 'initial-snapshot-error', 'retry-snapshot-error',
])
async def test_hermes_rechecks_before_retrying_an_unsent_key(monkeypatch, change):
    await check_routes(monkeypatch, 'hermes', 'hermes-retry', 110, hermes_retry=change)


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', COMMANDS)
async def test_mobile_input_and_shared_multiline_composer_in_private_tmux(monkeypatch, harness):
    await check_routes(monkeypatch, harness, 'mobile', 80, mobile=True)


@pytest.mark.asyncio
async def test_mobile_submits_once_when_the_editor_draws_the_paste_after_five_seconds(monkeypatch, capsys):
    await check_routes(monkeypatch, 'claude', 'slow-paste', 100, mobile=True)
    records = [
        json.loads(line.removeprefix('[orrery action] '))
        for line in capsys.readouterr().err.splitlines()
        if line.startswith('[orrery action] ')
    ]
    record, = records
    assert datetime.fromisoformat(record.pop('timestamp')).tzinfo == timezone.utc
    assert record == dict(operation='submit-prompt', recipient='Fixture', status='accepted',
                          confirmed=True, reason=None)


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', ['claude', 'codex'])
@pytest.mark.parametrize('counter', [True, False], ids=['output-counter', 'no-counter'])
async def test_sends_to_a_pane_that_never_stops_redrawing(monkeypatch, harness, counter):
    if not counter:
        hide_tmux_output_generation(monkeypatch)  # tmux 3.6 has no such format
    await check_routes(monkeypatch, harness, 'working', 100, mobile=True)


@pytest.mark.asyncio
@pytest.mark.parametrize('text', [PLAIN, '/help'], ids=['text', 'slash'])
async def test_sends_to_an_idle_antigravity_that_repaints_before_enter(monkeypatch, text):
    await check_routes(monkeypatch, 'agy', 'repaint', 110, repaint_text=text)


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', COMMANDS)
@pytest.mark.parametrize('width', [40, 46, 90])
async def test_narrow_mail_submission(monkeypatch, harness, width):
    await check_routes(monkeypatch, harness, 'narrow-mail', width, notices=(150, 300, 900))


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', COMMANDS)
async def test_link_uses_real_tmux_control_capture_to_confirm_submit(monkeypatch, harness):
    await check_routes(monkeypatch, harness, 'links', 81)


@pytest.mark.asyncio
async def test_antigravity_composer_waits_for_resumed_mcp_manager(monkeypatch):
    await check_routes(monkeypatch, 'agy', 'idle', 81, preparing=True)


@pytest.mark.asyncio
async def test_antigravity_selects_exact_slash_candidate_in_private_tmux(monkeypatch):
    await check_routes(monkeypatch, 'agy', 'slash-candidate', 80)


@pytest.mark.asyncio
@pytest.mark.parametrize('key_race', ['client', 'server'])
async def test_antigravity_submits_while_the_terminal_spinner_keeps_running(monkeypatch, key_race):
    await check_routes(monkeypatch, 'agy', 'spinner', 80, spinner_event=key_race)


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['modal', 'draft', 'replace', 'move', 'existing', *SPINNER_LINE_CHANGES, 'membership'])
async def test_antigravity_retry_preserves_input_guards(monkeypatch, change):
    await check_routes(monkeypatch, 'agy', 'spinner', 80, spinner_event=change)


@pytest.mark.asyncio
@pytest.mark.parametrize('command', ['capture-pane', 'display-message', 'resize-window'])
async def test_spinner_keeps_the_terminal_connected_when_a_control_reply_is_delayed(monkeypatch, command):
    await check_routes(monkeypatch, 'agy', 'spinner', 80, delayed_command=command)


@pytest.mark.asyncio
@pytest.mark.parametrize('timing', ['early', 'grace'])
@pytest.mark.parametrize('deliver_ack', [False, True])
async def test_cancelled_grace_keeps_deadline_and_fifo(monkeypatch, deliver_ack, timing):
    await check_routes(monkeypatch, 'agy', 'spinner', 80,
                       delayed_command=f'cancel-{timing}-' + ('ack' if deliver_ack else 'expire'))


def hide_tmux_output_generation(monkeypatch):
    for name in ('METADATA', 'KEY_STATE'):
        monkeypatch.setattr(submission, name, getattr(submission, name).replace(
            '#{pane_output_generation}', '#{orrery_test_unavailable_generation}'))


@pytest.mark.asyncio
async def test_antigravity_still_sends_literal_input_without_tmux_output_generation(monkeypatch):
    hide_tmux_output_generation(monkeypatch)
    await check_routes(monkeypatch, 'agy', 'slash-literal', 80)


@pytest.mark.asyncio
@pytest.mark.parametrize('state', [
    pytest.param('slash-candidate', id='Down'),
    pytest.param('slash-candidate-up', id='Up'),
    pytest.param('slash-candidate-selected', id='selected'),
    pytest.param('slash-candidate-model', id='model-argument-hint'),
    pytest.param('slash-candidate-tab-race', id='wrong-completion'),
])
@pytest.mark.parametrize('route', ['cockpit', 'watcher'])
async def test_antigravity_confirms_tab_before_enter_without_tmux_output_generation(monkeypatch, state, route):
    hide_tmux_output_generation(monkeypatch)
    await check_routes(monkeypatch, 'agy', state, 80, picker_without_generation=route)


@pytest.mark.asyncio
@pytest.mark.parametrize('key', ['Down', 'C-m'])
@pytest.mark.parametrize('route', ['cockpit', 'watcher'])
async def test_antigravity_withholds_a_key_after_late_tmux_output(monkeypatch, key, route):
    await check_routes(monkeypatch, 'agy', 'slash-candidate', 80, race=(route, key))


class FixturePaneResolver:
    def __init__(self, tmux):
        self.tmux = tmux

    def read(self, bridge, pane_id, deadline):
        view = submission.capture(self.tmux, pane_id)
        assert view is not None and view.pane == pane_id
        return dict(session=bridge.config.session, pane_id=pane_id, incarnation=bridge._incarnation,
                    identity=[str(view.socket), view.server, view.pane, view.process],
                    height=bridge.panes[pane_id].height, width=bridge.panes[pane_id].width)

    @contextlib.contextmanager
    def admission(self, row, deadline):
        proof = self.read(row['bridge'], row['pane_id'], deadline)
        if proof != row['proof']:
            raise mobile_input.InputRefused('input_target_changed')
        yield proof


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['voice-ended', 'voice-scroll', 'voice-edited', 'voice-tool', 'voice-long'])
async def test_voice_steer_recovery(monkeypatch, state):
    await check_routes(monkeypatch, 'dsh', state, 80)


@pytest.mark.asyncio
@pytest.mark.parametrize('harness,state', [
    ('codex', 'voice-footer'), ('codex', 'voice-mixed'),
    ('claude', 'voice-stream'), ('claude', 'voice-wrap'), ('hermes', 'voice-wrap'),
    ('claude', 'voice-mixed'), ('hermes', 'voice-mixed')])
async def test_rendered_steer(monkeypatch, harness, state):
    await check_routes(monkeypatch, harness, state, 80)


def steer_capture(editor, width, rows, y, x):
    state = f'1:100:%1:$1:@1:200:{y}:{x}:{width}:30:0:0:0'
    meta = '\t'.join([str(Path.cwd()), '100', '%1', '200', str(y), '0', str(x), '1', editor, '', state, ''])
    return submission.frame(meta, rows, '%1', steer=True)


@pytest.mark.parametrize('width', [47, 60, 80, 81])
@pytest.mark.parametrize('sample', ['画面の表示を確認してください。', 'Please check the screen. '])
@pytest.mark.parametrize('editor', ['claude', 'agy'])
def test_narrow_steer_wrap(width, sample, editor):
    text = sample * 6 + 'OK'
    parts, column = wrap_notice('', text, width - 4)
    if not parts[-1]:
        parts.pop()
        column = width - 4
    border = '─' * width
    rows = [border, '❯ ' + parts[0].rstrip(), *('  ' + row.rstrip() for row in parts[1:]), border]
    if editor == 'agy':
        rows[1] = '> ' + parts[0].rstrip()
        rows.insert(0, '⣯ Running command... 4s')
        rows.append('accept-edits · Fixture · low')
    view = steer_capture(editor, width, rows, len(parts) + (editor == 'agy'), column + 2)
    assert submission.steer_draft_matches(submission.rendered_steer(view, text, rows), text)
    changed = text.replace(sample, 'edited', 1)
    assert not submission.steer_draft_matches(submission.rendered_steer(view, changed, rows), changed)


def test_narrow_steer_hints():
    rule = '─' * 47
    codex = [rule, '› ', rule, '  Status', '  ← for agents · esc to interrupt     ⚠ 2 · f2']
    assert steer_capture('codex', 47, codex, 1, 2).running


@pytest.mark.parametrize('style,empty', [('\x1b[3m\x1b[38;5;136m', True), ('', False)])
def test_narrow_steer_placeholder(style, empty):
    rows = [' ☤ Fixture · 1m', '─' * 47, style + '☤ msg=interrupt · /queue · /bg · /steer · Ctrl+']
    view = steer_capture('hermes', 47, rows, 2, 2)
    assert view.running and view.empty is empty


async def check_routes(monkeypatch, harness, state, width, *, rejected=None, legacy=None, mobile=False,
                       notices=(), preparing=False, race=None, picker_without_generation=None, hermes_retry=None,
                       delayed_command=None, spinner_event=None, repaint_text=None, prompts=None):
    tmux = shutil.which('tmux')
    if tmux is None:
        pytest.skip('tmux unavailable')
    with tempfile.TemporaryDirectory(prefix='oc-submit-', dir='/tmp') as directory:
        root = Path(directory).resolve()
        entered = root / 'entered.jsonl'
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'USER', 'LOGNAME') if key in os.environ}
        env.update(HOME=str(root), TMUX_TMPDIR=str(root), LC_CTYPE='C.UTF-8',
                   PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        if legacy:
            # Keep tmux's real bracketed paste behaviour but hide its format,
            # as on tmux 3.6. Both routes issue commands to the real private tmux.
            monkeypatch.setattr(submission, 'METADATA', submission.METADATA.replace(
                '#{bracket_paste_flag}', '#{orrery_test_unavailable_flag}'))
            env.update(PS1='❯ ', INPUTRC='/dev/null')
        argv = [tmux, '-L', 'submission', '-f', '/dev/null']
        wrapper = root / 'tmux'
        wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(
            ['env', '-i', *(key + '=' + value for key, value in env.items()), *argv]) + ' "$@"\n')
        wrapper.chmod(0o700)

        def call(*args, input=None):
            return subprocess.run([*argv, *args], cwd=root, env=env, input=input,
                                  text=True, capture_output=True, timeout=5)

        fixture = __file__
        if legacy == 'wrapper':
            fixture = root / 'bin' / 'hermes'
            fixture.parent.mkdir()
            fixture.write_text(f'import runpy\nrunpy.run_path({__file__!r}, run_name="__main__")\n')
        editor = shlex.join([sys.executable, str(fixture), harness, state, str(width), str(entered)])
        if legacy == 'wrapper':
            launch_args = ['/bin/bash', '-c', editor + '; :']
        elif legacy == 'shell':
            launch_args = ['/bin/bash', '--noprofile', '--norc', '-i']
        else:
            launch_args = [editor]
        launch = call('new-session', '-d', '-s', 'Fixture', '-x', str(width),
                      '-y', '27' if notices else '32', *launch_args)
        assert launch.returncode == 0, launch.stderr
        try:
            if spinner_event == 'membership':
                assert call('new-session', '-d', '-s', 'Other', 'sleep', '30').returncode == 0
            if spinner_event == 'move':
                assert call('split-window', '-d', '-t', 'Fixture', 'sleep', '30').returncode == 0
            # Keep startup's catalog and recorder traffic inside the fixture.
            monkeypatch.setattr(backend, 'DASHBOARD_URL', 'http://127.0.0.1:1')
            monkeypatch.setenv('ORRERY_HISTORY_DIR', str(root / 'history'))
            app = backend.create_app(backend.LegacyTargetBoundary(str(wrapper), home=root, environ=env),
                                     mobile_input_enabled=mobile)
            if mobile:
                app[mobile_access.INPUT_KEY].resolver = FixturePaneResolver(call)
            async with TestServer(app, host='127.0.0.1') as server, ClientSession() as client:
                async with client.ws_connect(server.make_url('/ws')) as ws:
                    await ws.send_json({'type': 'attach', 'session': 'Fixture'})
                    reset = await receive(ws, 'reset')
                    pane = reset['panes'][0]['paneId']

                    async def get_view():
                        return await asyncio.to_thread(submission.capture, call, pane)

                    async def wait_for_editor():
                        while not ((view := await get_view()) and view.empty):
                            await asyncio.sleep(.025)
                        return view

                    view = await asyncio.wait_for(wait_for_editor(), timeout=5)
                    generation = view.key_state.partition(':')[0] if view.key_state else ''
                    if state.startswith('voice-'):
                        bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                        monkeypatch.setattr(submission, 'steer_process', lambda view: (123, 'fixture'))
                        wire = 'First [Voice 1234abcd · Reply briefly in spoken language.]'
                        async def send(text, mode=None):
                            info = {}
                            proof = dict(session='Fixture', pane_id=pane, incarnation=bridge._incarnation)
                            result = await bridge.send_confirmed_input(
                                pane, text, mode=mode, diagnostics=info, valid=lambda: True,
                                claim=lambda: True, admission=lambda _: contextlib.nullcontext(proof))
                            return result, info.get('reason')
                        if state == 'voice-long':
                            assert await send('確認してください。' * 20 + wire, 'steer') == ('refused', 'editor-not-ready')
                            assert (await get_view()).empty and not entered.exists()
                            wire = '確認してください。' * 2 + wire
                            assert (await send(wire, 'steer'))[0] == 'accepted'
                            assert json.loads(entered.read_text()) == wire
                            return
                        if state in ('voice-wrap', 'voice-mixed', 'voice-footer'):
                            wire = 'Continue reading this sentence carefully. ' * 5 + (
                                wire if harness == 'hermes' else 'Please reply.')
                        first = await send(wire, 'steer')
                        if state == 'voice-mixed':
                            assert first[0] == 'unknown'
                            assert (await get_view()).draft.endswith('!')
                            assert not entered.exists()
                        elif state in ('voice-tool', 'voice-stream', 'voice-wrap', 'voice-footer'):
                            assert first[0] == 'accepted'
                            assert json.loads(entered.read_text()) == ('/steer ' if harness == 'hermes' else '') + wire
                        elif state == 'voice-edited':
                            assert first[0] == 'unknown'
                            assert (await send('Next')) == ('refused', 'editor-not-empty')
                            assert (await get_view()).draft == wire + '!'
                            assert not entered.exists()
                        else:
                            assert first == ('refused', 'steer-state-changed')
                            assert (await send(wire))[0] == 'accepted'
                            assert (await send('Next'))[0] == 'accepted'
                            assert list(map(json.loads, entered.read_text().splitlines())) == [wire, 'Next']
                        return
                    if delayed_command:
                        bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                        fd = bridge.master_fd
                        loop = asyncio.get_running_loop()
                        revision = bridge._approval_generation(pane)
                        window = bridge.panes[pane].window_id
                        commands = {
                            'capture-pane': ['capture-pane', '-p', '-t', pane],
                            'display-message': ['display-message', '-p', '-t', pane, '#{pane_id}'],
                            'resize-window': ['resize-window', '-t', window, '-x', str(width), '-y', '32'],
                        }
                        if delayed_command.startswith('cancel-'):
                            seen = []
                            loop.remove_reader(fd)
                            response = asyncio.create_task(bridge.send_command(
                                ['display-message', '-p', '-t', pane, '#{pane_id}'], timeout=.2,
                                on_ack=lambda result: seen.append(result)))
                            await asyncio.sleep(.1 if '-early-' in delayed_command else .3)
                            response.cancel()
                            with pytest.raises(asyncio.CancelledError):
                                await response
                            if delayed_command.endswith('-ack'):
                                loop.add_reader(fd, bridge._read_ready)
                                await asyncio.sleep(.9)
                                assert bridge.master_fd == fd and len(seen) == 1
                                assert (await bridge.send_command(['display-message', '-p', 'next'])).lines == ['next']
                            else:
                                await asyncio.sleep(.05)
                                assert bridge.master_fd == fd and bridge._pending_blocks
                                await asyncio.sleep(1.1)
                                assert bridge.master_fd is None and not bridge._pending_blocks
                                assert not bridge._command_observers and not bridge._approval_observations
                            return
                        # Back up the real tmux reader without delaying the server, other
                        # clients, or the spinner process. Keep the pause shorter than recovery.
                        timeout = 5 if delayed_command == 'capture-pane' else .2
                        loop.remove_reader(fd)
                        response = asyncio.create_task(bridge.send_command(commands[delayed_command], timeout=timeout))
                        try:
                            await asyncio.sleep(timeout + .1)
                            assert (await asyncio.to_thread(call, 'capture-pane', '-p', '-t', pane)).returncode == 0
                        finally:
                            if bridge.master_fd == fd:
                                loop.add_reader(fd, bridge._read_ready)
                        assert (await response).ok
                        assert bridge.master_fd == fd and bridge._incarnation == reset['incarnation']
                        reply = await bridge.send_command(['display-message', '-p', 'next-reply'])
                        assert reply.ok and reply.lines == ['next-reply']
                        assert bridge._approval_generation(pane) > revision
                        return
                    if state == 'spinner':
                        if not generation:
                            pytest.skip('guarded redraw retry requires tmux pane output generation')
                        bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                        window = bridge.panes[pane].window_id
                        fd = bridge.master_fd
                        original_write = bridge._write_master
                        allowed = spinner_event in ('client', 'server')
                        races = 0
                        race_limit = 2 if allowed else 1

                        def change_screen(label):
                            entered.with_suffix('.change').write_text(label)
                            os.kill(view.process, signal.SIGUSR1)

                        if spinner_event in SPINNER_LINE_CHANGES:
                            change_screen(spinner_event + '-before')
                            await asyncio.sleep(.15)

                        if spinner_event == 'existing':
                            change_screen('Existing fixture draft')
                            async with asyncio.timeout(2):
                                while (current := await get_view()) is None or current.draft != 'Existing fixture draft':
                                    await asyncio.sleep(.005)

                        def advance_server_generation(before_first):
                            before_first()
                            argv = ('display-message', '-p', '-t', pane, '#{pane_output_generation}')
                            previous = call(*argv).stdout
                            deadline = time.monotonic() + .5
                            while call(*argv).stdout == previous:
                                assert time.monotonic() < deadline

                        async def write(payload, *, before_first=None):
                            nonlocal races
                            if races < race_limit and before_first is not None and b'C-m' in payload:
                                if spinner_event == 'membership':
                                    def move_after_check():
                                        nonlocal races
                                        before_first()  # A repaint can stop this key here. Then the next one moves.
                                        races += 1
                                        moved = call('move-window', '-s', window, '-t', 'Other:')
                                        assert moved.returncode == 0, moved.stderr
                                    await original_write(payload, before_first=move_after_check)
                                    return
                                races += 1
                                if spinner_event == 'server':
                                    await original_write(payload, before_first=lambda: advance_server_generation(before_first))
                                    return
                                revision = bridge._approval_generation(pane)
                                if spinner_event in SPINNER_LINE_CHANGES:
                                    before_line, after_line = SPINNER_LINE_CHANGES[spinner_event]
                                    assert before_line in call('capture-pane', '-p', '-J', '-t', pane).stdout.splitlines()
                                    change_screen(spinner_event + '-after')
                                    async with asyncio.timeout(1):
                                        while after_line not in call('capture-pane', '-p', '-J', '-t', pane).stdout.splitlines():
                                            await asyncio.sleep(.005)
                                elif spinner_event == 'modal':
                                    change_screen('modal')
                                elif spinner_event == 'draft':
                                    change_screen('Different fixture draft')
                                elif spinner_event == 'replace':
                                    changed = await asyncio.to_thread(call, 'respawn-pane', '-k', '-t', pane, editor)
                                    assert changed.returncode == 0, changed.stderr
                                elif spinner_event == 'move':
                                    changed = await asyncio.to_thread(call, 'break-pane', '-d', '-s', pane)
                                    assert changed.returncode == 0, changed.stderr
                                async with asyncio.timeout(1):
                                    while bridge._approval_generation(pane) == revision:
                                        await asyncio.sleep(.005)
                            await original_write(payload, before_first=before_first)

                        monkeypatch.setattr(bridge, '_write_master', write)
                        for index in range(10 if allowed else 1):
                            for args in (['capture-pane', '-p', '-t', pane],
                                         ['display-message', '-p', '-t', pane, '#{pane_id}'],
                                         ['resize-window', '-t', window, '-x', str(width), '-y', '32']):
                                reply = await bridge.send_command(args)
                                assert reply.ok, (args, reply.lines)
                            assert await backend.pane_probe_cwd(app, 'Fixture', pane) == root
                            text = f'Spinner test message {index}'
                            start = time.monotonic()
                            await ws.send_json(dict(type='submit-prompt', paneId=pane, session='Fixture',
                                                    incarnation=reset['incarnation'], inputAck=f'1:{index + 1}', data=text))
                            ack = await receive(ws, 'input-ack')
                            if spinner_event == 'trailing':
                                assert ack['status'] == 'accepted', ack
                                assert races == 1
                                assert entered.read_text().splitlines() == [json.dumps(text)]
                                return
                            if not allowed:
                                assert ack['status'] in ('refused', 'unknown'), ack
                                assert races == (0 if spinner_event == 'existing' else 1)
                                if spinner_event == 'existing':
                                    assert ack['status'] == 'refused'
                                    assert (await get_view()).draft == 'Existing fixture draft'
                                assert not entered.exists()
                                return
                            assert ack['status'] == 'accepted', ack
                            assert time.monotonic() - start < 3
                            assert bridge.master_fd == fd and not bridge._closed
                            assert races == race_limit
                            if index < 3:
                                # Force the same races for each queue layout.
                                races = 0
                        assert entered.read_text().splitlines() == [json.dumps(f'Spinner test message {i}') for i in range(10)]
                        async with client.post(server.make_url('/telemetry/prompt-attachment'), json=dict(
                            session='Fixture', paneId=pane, incarnation=reset['incarnation'],
                            kind='file', format='txt', data='U3Bpbm5lciBhdHRhY2htZW50Cg==',
                        )) as response:
                            attachment = await response.json()
                            assert response.status == 200, attachment
                            assert (root / attachment['path']).read_text() == 'Spinner attachment\n'
                        return
                    if state == 'working':
                        scope = dict(contract=mobile_input.CONTRACT, owner='fixture@example.invalid', reader_epoch='1' * 32)

                        async def phone(operation, **values):
                            origin = str(server.make_url('/')).rstrip('/')
                            headers = {'Origin': origin, 'X-ORRERY-Mobile-Contract': mobile_input.CONTRACT}
                            async with client.post(server.make_url('/_mobile/terminal/' + operation),
                                                   json={**scope, **values}, headers=headers) as response:
                                payload = await response.json()
                                assert response.status == 200, payload
                                return payload

                        scope['epoch'] = (await phone('capability'))['epoch']
                        choice = (await phone('targets', name='Fixture'))['targets'][0]['choice']
                        results, expected = [], []
                        for index in range(6):  # the phone route allows six a minute
                            text = f'Relayed message {index}'
                            preview = await phone('preview', choice=choice)
                            prepared = await phone('prepare', choice=choice, revision=preview['target']['revision'], text=text)
                            sent = await phone('commit', intent=prepared['intent'], confirmation=prepared['confirmation'])
                            results.append((sent['state'], sent.get('error')))
                            expected.append(text)
                            text = f'Cockpit message {index}'
                            await ws.send_json(dict(type='submit-prompt', paneId=pane, session='Fixture',
                                                    incarnation=reset['incarnation'], inputAck=f'1:{index + 1}', data=text))
                            ack = await receive(ws, 'input-ack')
                            results.append((ack['status'], ack.get('reason')))
                            expected.append(text)
                        assert results == [('accepted', None)] * len(expected), results
                        assert [json.loads(line) for line in entered.read_text().splitlines()] == expected
                        return
                    if repaint_text is not None:
                        if not generation:
                            pytest.skip('tmux pane output generation unavailable')
                        bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                        original_write = bridge._write_master
                        probe = ('display-message', '-p', '-t', pane, '#{pane_output_generation}')
                        keys = []

                        async def write(payload, *, before_first=None):
                            if before_first is None or b'C-m' not in payload:
                                return await original_write(payload, before_first=before_first)
                            keys.append(payload)

                            def check_then_repaint():
                                before_first()
                                if len(keys) <= 2:
                                    previous, end = call(*probe).stdout, time.monotonic() + 1
                                    while call(*probe).stdout == previous:
                                        assert time.monotonic() < end, 'fixture did not repaint'

                            await original_write(payload, before_first=check_then_repaint)

                        monkeypatch.setattr(bridge, '_write_master', write)
                        diagnostics = {}
                        assert await bridge.submit_prompt(pane, repaint_text, diagnostics=diagnostics) == 'accepted', diagnostics
                        assert len(keys) >= 3  # A natural repaint can add one more.
                        assert [json.loads(line) for line in entered.read_text().splitlines()] == [repaint_text]
                        return
                    if hermes_retry is not None:
                        bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                        original_write = bridge._write_master
                        original_frame = submission.frame
                        paste_writes = key_attempts = snapshot_attempts = 0
                        text = 'A fixture draft.\nWith a second line.'
                        redrawn = {
                            'changed-draft': 'A different draft.',
                            'missing-draft': '',
                            'leading-whitespace': '    ' + text,
                            'trailing-whitespace': text.replace('\n', '  \n', 1),
                        }.get(hermes_retry, text)
                        whitespace_change = hermes_retry in {'leading-whitespace', 'trailing-whitespace'}
                        snapshot_error = {'initial-snapshot-error': 1, 'retry-snapshot-error': 2}.get(hermes_retry)

                        def different_pane(*args):
                            result = original_frame(*args)
                            return replace(result, pane='%999') if result is not None else None

                        async def write(payload, *, before_first=None):
                            nonlocal paste_writes, key_attempts, snapshot_attempts
                            if payload.startswith(b'paste-buffer '):
                                paste_writes += 1
                            if payload.startswith(b'capture-pane -e -J -p '):
                                snapshot_attempts += 1
                                if snapshot_attempts == snapshot_error:
                                    payload = b'capture-pane -e -J -p -t %999999\n'
                            if before_first is not None and b'send-keys' in payload and b'C-m' in payload:
                                key_attempts += 1
                                if key_attempts == 1 or hermes_retry == 'twice':
                                    if whitespace_change:
                                        before_redraw = await get_view()
                                        before_raw = call('capture-pane', '-e', '-p', '-t', pane).stdout
                                    revision = bridge._approval_revisions.get(pane, 0)
                                    entered.with_suffix('.redraw').write_text(redrawn)
                                    os.kill(view.process, signal.SIGUSR1)
                                    async with asyncio.timeout(2):
                                        while bridge._approval_revisions.get(pane, 0) == revision:
                                            await asyncio.sleep(.005)
                                    if whitespace_change:
                                        after_redraw = await get_view()
                                        assert replace(after_redraw, key_state=before_redraw.key_state) == before_redraw
                                        assert after_redraw.key_state.partition(':')[2] == before_redraw.key_state.partition(':')[2]
                                        raw = call('capture-pane', '-J', '-p', '-t', pane).stdout
                                        assert '❯ ' + redrawn.splitlines()[0] in raw.splitlines()
                                        if hermes_retry == 'trailing-whitespace':
                                            assert call('capture-pane', '-e', '-p', '-t', pane).stdout == before_raw
                                    if hermes_retry == 'different-pane':
                                        monkeypatch.setattr(submission, 'frame', different_pane)
                            await original_write(payload, before_first=before_first)

                        monkeypatch.setattr(bridge, '_write_master', write)
                        diagnostics = {}
                        result = await bridge.submit_prompt(pane, text, diagnostics=diagnostics)
                        monkeypatch.setattr(submission, 'frame', original_frame)
                        assert paste_writes == 1
                        assert key_attempts == (2 if hermes_retry in {'same-draft', 'twice'} else 1)
                        if snapshot_error:
                            assert snapshot_attempts == snapshot_error
                        if hermes_retry == 'same-draft':
                            assert result == 'accepted' and not diagnostics
                            assert [json.loads(line) for line in entered.read_text().splitlines()] == [text]
                        else:
                            assert result == 'unknown'
                            assert diagnostics == {'reason': 'screen-changed-before-key'}
                            assert not entered.exists()
                            assert (await get_view()).draft == '\n'.join(line.rstrip() for line in redrawn.split('\n')).strip()
                        reply = await bridge.send_command(['display-message', '-p', 'fixture-next-reply'])
                        assert reply.ok and reply.lines == ['fixture-next-reply']
                        return
                    if picker_without_generation is not None:
                        assert view.key_state and not generation
                        raced = state == 'slash-candidate-tab-race'
                        text = '/model' if state == 'slash-candidate-model' else '/log'
                        expected = {
                            'slash-candidate': ['Down', 'Tab', 'C-m'],
                            'slash-candidate-up': ['Up', 'Tab', 'C-m'],
                            'slash-candidate-selected': ['Tab', 'C-m'],
                            'slash-candidate-model': ['Tab', 'C-m'],
                            'slash-candidate-tab-race': ['Down', 'Tab'],
                        }[state]
                        keys = []

                        def record_key(args):
                            if args[0] in ('send-keys', 'if-shell'):
                                assert args[0] == 'if-shell'
                                keys.append(shlex.split(args[5])[-1])
                                assert keys == expected[:len(keys)]

                        if picker_without_generation == 'cockpit':
                            bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                            original_write = bridge._write_master

                            async def write(payload, *, before_first=None):
                                record_key(shlex.split(payload.decode()))
                                await original_write(payload, before_first=before_first)

                            monkeypatch.setattr(bridge, '_write_master', write)
                            diagnostics = {}
                            result = await bridge.submit_prompt(pane, text, diagnostics=diagnostics)
                            assert result == ('completion-mismatch' if raced else 'accepted')
                            assert diagnostics == ({'reason': 'completion-mismatch'} if raced else {})
                        else:
                            def call_recording_keys(*args, input=None):
                                record_key(args)
                                return call(*args, input=input)

                            reasons = []
                            result = await asyncio.to_thread(submission.submit, call_recording_keys, lambda: True,
                                                             pane, text, on_wait=reasons.append)
                            assert result == ('unknown' if raced else 'accepted')
                            assert reasons == (['completion_mismatch'] if raced else [])
                        assert keys == expected
                        if raced:
                            assert not entered.exists() and (await get_view()).draft == '/logout'
                        else:
                            assert [json.loads(line) for line in entered.read_text().splitlines()] == [text]
                        return
                    if race is not None:
                        route, raced_key = race
                        probe = ('display-message', '-p', '-t', pane, '#{pane_output_generation}')
                        if not call(*probe).stdout.strip():
                            pytest.skip('tmux pane output generation unavailable')

                        def redraw():
                            previous = call(*probe).stdout
                            os.kill(view.process, signal.SIGUSR1)
                            end = time.monotonic() + 1
                            while call(*probe).stdout == previous:
                                assert time.monotonic() < end, 'fixture did not redraw'
                                time.sleep(.01)

                        def is_raced_key(args):
                            return args[0] == 'if-shell' and args[5] == f'send-keys -t {pane} {raced_key}'

                        if route == 'cockpit':
                            bridge = app[backend.BRIDGE_MANAGER_KEY].states['Fixture'].bridge
                            original_write = bridge._write_master

                            async def write(payload, *, before_first=None):
                                if not is_raced_key(shlex.split(payload.decode())):
                                    return await original_write(payload, before_first=before_first)
                                assert before_first is not None

                                def check_then_redraw():
                                    before_first()
                                    redraw()

                                await original_write(payload, before_first=check_then_redraw)

                            monkeypatch.setattr(bridge, '_write_master', write)
                            diagnostics = {}
                            assert await bridge.submit_prompt(pane, '/log', diagnostics=diagnostics) == 'unknown'
                            assert diagnostics == {'reason': 'screen-changed-before-key'}
                            reply = await bridge.send_command(['display-message', '-p', 'fixture-next-reply'])
                            assert reply.ok and reply.lines == ['fixture-next-reply']
                        else:
                            def redraw_after_capture(*args, input=None):
                                if is_raced_key(args):
                                    redraw()
                                return call(*args, input=input)

                            reasons = []
                            result = await asyncio.to_thread(submission.submit, redraw_after_capture, lambda: True,
                                                             pane, '/log', on_wait=reasons.append)
                            assert result == 'unknown' and reasons == ['screen_changed_before_key']
                        assert not entered.exists() and (await get_view()).selected_command == '/logout'
                        return
                    if state in ('slash-candidate', 'wrong-modal') and not generation:
                        pytest.skip('native candidate confirmation requires tmux pane output generation')
                    if preparing:
                        option = submission.MCP_PREPARING
                        assert call('set-option', '-p', '-t', pane, option, '1').returncode == 0
                        assert (await get_view()).mcp_preparing
                        reasons = []
                        assert submission.submit(call, lambda: True, pane, PLAIN, on_wait=reasons.append) == 'refused'
                        assert reasons == ['antigravity_mcp_preparing']
                        await ws.send_json(dict(type='submit-prompt', paneId=pane, session='Fixture',
                                                incarnation=reset['incarnation'], inputAck='1:1', data=PLAIN))
                        await asyncio.sleep(.25)
                        assert not entered.exists() and (await get_view()).draft == ''
                        assert call('set-option', '-pu', '-t', pane, option).returncode == 0
                        assert (await receive(ws, 'input-ack'))['status'] == 'accepted'
                        assert [json.loads(line) for line in entered.read_text().splitlines()] == [PLAIN]
                        return
                    if legacy:
                        view = await get_view()
                        assert view.bracketed is None and view.foreground_command == 'bash'
                    seen = []
                    if mobile:
                        scope = dict(contract=mobile_input.CONTRACT, owner='fixture@example.invalid', reader_epoch='1' * 32)

                        async def phone(operation, **values):
                            origin = str(server.make_url('/')).rstrip('/')
                            headers = {'Origin': origin, 'X-ORRERY-Mobile-Contract': mobile_input.CONTRACT}
                            async with client.post(server.make_url('/_mobile/terminal/' + operation),
                                                   json={**scope, **values}, headers=headers) as response:
                                payload = await response.json()
                                assert response.status == 200, payload
                                return payload

                        scope['epoch'] = (await phone('capability'))['epoch']
                        targets = await phone('targets', name='Fixture')
                        choice = targets['targets'][0]['choice']
                        texts = ('English input from the phone.', 'スマホから日本語を送ります。')
                        if state == 'slow-paste':
                            texts = ('Check this image.\n\n@./.orrery-input-images/' + 'a' * 32 + '.png ',)
                        for text in texts:
                            preview = await phone('preview', choice=choice)
                            prepared = await phone('prepare', choice=choice, revision=preview['target']['revision'], text=text)
                            receipt = dict(intent=prepared['intent'], confirmation=prepared['confirmation'])
                            async with asyncio.timeout(7):
                                sent = await phone('commit', **receipt)
                            assert sent['state'] == 'accepted', (harness, sent)
                            assert await phone('commit', **receipt) == sent
                            seen.append(text.rstrip())
                            assert [json.loads(line) for line in entered.read_text().splitlines()] == seen
                            assert (await get_view()).empty

                        if state == 'slow-paste':
                            return

                        # The phone keeps its one-line review contract. Exercise
                        # multiline through the same shared desktop compositor.
                        text = 'A multiline prompt.\n日本語を含む二行目です。'
                        await ws.send_json(dict(type='submit-prompt', paneId=pane, session='Fixture',
                                                incarnation=reset['incarnation'], inputAck='1:1', data=text))
                        assert (await receive(ws, 'input-ack'))['status'] == 'accepted'
                        seen.append(text)
                        assert [json.loads(line) for line in entered.read_text().splitlines()] == seen
                        assert (await get_view()).empty
                        return

                    routes = ('cockpit',) if rejected or prompts else ('cockpit', 'watcher')
                    for route in routes:
                        texts = (rejected[0],) if rejected else (*COMMANDS[harness], PLAIN)
                        if notices:
                            texts = tuple(notice_text(size) for size in notices)
                        if prompts:
                            texts = prompts
                        if state == 'wrong-modal':
                            texts = ('/help',)
                        if state == 'slash-candidate':
                            texts = ('/log',)
                        if state == 'slash-literal':
                            assert not generation
                            texts = (PLAIN, '/fixture-unknown', '/fixture arg')
                        if state == 'links':
                            texts = ('Plain control message.', LINK, f'Open this test page.\n{LINK}')
                        if legacy:
                            texts = ('> Earlier message\n\nHere is my reply.',) if legacy == 'wrapper' else (
                                f'printf touched > {entered}\n:',)
                        if not generation and not rejected:
                            # A busy Claude composer can send /compact as text without a picker.
                            literal = (('/compact',) if harness == 'claude' and state == 'busy' else ())
                            texts = [text for text in texts if text not in COMMANDS[harness] or text in literal]
                        for text in texts:
                            expected = 'accepted'
                            if rejected:
                                expected = rejected[1]
                            elif route == 'watcher' and harness == 'hermes' and state in BUSY_STATES and text == PLAIN:
                                expected = 'refused'
                            elif state == 'wrong-modal':
                                expected = 'unknown'
                            elif legacy == 'shell':
                                expected = 'paste-unavailable' if route == 'cockpit' else 'refused'

                            if route == 'cockpit':
                                queue = bool(prompts) and state == 'busy' and harness in ('codex', 'dsh') and '\n' not in text
                                if queue:
                                    entered.with_suffix('.queue').touch()
                                await ws.send_json(dict(type='submit-prompt', paneId=pane, session='Fixture', data=text,
                                                        incarnation=reset['incarnation'],
                                                        **(dict(mode='queue', inputAck=f'2:{len(seen)}') if queue
                                                           else dict(inputAck='1:1'))))
                                status = (await receive(ws, 'input-ack'))['status']
                                entered.with_suffix('.queue').unlink(missing_ok=True)
                            else:
                                status = await asyncio.to_thread(submission.submit, call, lambda: True, pane, text)

                            view = await get_view()
                            if expected == 'accepted' or state == 'wrong-modal':
                                seen.append(text)
                            actual = [json.loads(line) for line in entered.read_text().splitlines()] if entered.exists() else []
                            assert status == expected, (harness, state, width, route, text, view, actual)
                            assert actual == seen
                            if rejected:
                                assert view.draft == rejected[2]
                            elif (harness, text) in SLASH_VIEWS:
                                assert view.slash_view == (harness, '/model' if state == 'wrong-modal' else text)
                                resume = call('send-keys', '-t', pane, 'Escape')
                                assert resume.returncode == 0, resume.stderr
                                await asyncio.wait_for(wait_for_editor(), timeout=5)
                            else:
                                assert view.empty

                    if not rejected and not legacy and not notices and state != 'wrong-modal':
                        await ws.send_json(dict(type='interrupt', paneId=pane, session='Fixture',
                                                incarnation=reset['incarnation'], inputAck='1:2'))
                        status = (await receive(ws, 'input-ack'))['status']
                        if state in ('busy', 'tool'):
                            assert status == 'accepted'
                            seen.append('interrupt:03' if harness == 'hermes' else 'interrupt:1b')
                        elif harness == 'hermes':
                            assert status == 'refused'
                        else:
                            assert status == 'sent'
                            # A tmux acknowledgement can precede the editor's read.
                            for _ in range(40):
                                if len(entered.read_text().splitlines()) > len(seen):
                                    break
                                await asyncio.sleep(.025)
                            seen.append('interrupt:1b')
                        assert [json.loads(line) for line in entered.read_text().splitlines()] == seen
                        view = await get_view()
                        assert view.empty and not view.running
                        assert view.hermes_busy == (state == 'starting')
        finally:
            call('kill-server')


if __name__ == '__main__':
    run_editor(*sys.argv[1:3], int(sys.argv[3]), Path(sys.argv[4]))
