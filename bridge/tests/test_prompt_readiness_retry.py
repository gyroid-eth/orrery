"""Exercise pre-paste recovery without replaying an uncertain submission."""

import asyncio
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import pytest

import control_server as control
import orrery_backend as backend
import pane_submission as submission


RULE = '─' * 48
TEXT = 'Check the input once.'


def snapshot(state='empty', text=''):
    process, mode, bracketed = 200, 0, 1
    rows = [RULE, '❯ ' + text, RULE, '  fixture status']
    cursor, column = 1, len(text) + 2
    if state == 'unreadable':
        rows[2] = '  fixture status'
    elif state == 'draft':
        rows[1] = '❯ Existing human draft'
        column = len(rows[1])
    elif state in ('selected', 'waiting'):
        rows.insert(0, '  ❯ /help  Fixture choice' if state == 'selected' else 'Pasting…')
        cursor += 1
    elif state == 'changed':
        process = 201
    elif state == 'shell':
        rows[1] = '! '
    elif state == 'scrolled-empty':
        rows = ['─── ↑ 1 more ' + RULE, '', RULE, '  fixture status']
        column = 0
    elif state == 'copy-mode':
        mode = 1
    elif state == 'paste-disabled':
        bracketed = 0
    command = 'claude'
    if state == 'other-command':
        command = 'codex'
    if state == 'other-editor':
        rows = [RULE, '› ', RULE, '  gpt-6-sol · 100% context left']
    metadata = f'/tmp/fixture.sock\t100\t%1\t{process}\t{cursor}\t{mode}\t{column}\t{bracketed}\t{command}'
    return metadata, rows


class ComposerFixture:
    def __init__(self, monkeypatch, tmp_path, states, *, revoke=None):
        self.bridge = control.TmuxControlBridge(control.ControlConfig(
            '127.0.0.1', 0, 'Fixture', 'tmux', history_dir=tmp_path))
        self.bridge.master_fd = 100
        self.states = states
        self.captures = 0
        self.admissions = 0
        self.pasted = False
        self.entered = False
        self.captured = False
        self.calls = []
        self.revoke = revoke
        self.captures_before_paste = None
        monkeypatch.setattr(self.bridge, '_read_ready', lambda: None)
        monkeypatch.setattr(self.bridge, '_write_master', self.write)
        monkeypatch.setattr(control, 'admit_command', self.admit)
        monkeypatch.setattr(submission, 'foreground_job', lambda view, editor: ('fixture', 201, 'birth', 'claude'))
        monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
        monkeypatch.setattr(submission, 'POLL', .002)
        monkeypatch.setattr(submission, 'REDRAW_GRACE', .04)
        monkeypatch.setattr(submission, 'TIMEOUT', .4)

    def admit(self, *args, **kwargs):
        self.admissions += 1
        if self.revoke == 'admission' and self.captures >= 2:
            raise control.TargetRefused('fixture membership changed')

    def valid(self):
        return self.revoke != 'binding' or self.captures < 2

    def current(self):
        if self.entered:
            return snapshot()
        if self.pasted:
            return snapshot(text=TEXT)
        return snapshot(self.states[min(self.captures, len(self.states) - 1)])

    async def write(self, data, *, before_first=None):
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        self.calls.append(args)
        metadata, screen = self.current()
        rows = []
        if args[0] == 'display-message':
            rows = [metadata]
            if self.captured:
                self.captured = False
                self.captures += 1
        elif args[0] == 'capture-pane':
            rows = screen
            self.captured = True
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == TEXT
        elif args[0] == 'paste-buffer':
            self.captures_before_paste = self.captures
            self.pasted = True
        elif args[0] == 'send-keys':
            assert args[-1] == 'C-m'
            self.entered = True
        else:
            assert args[0] == 'delete-buffer', args
        pending = self.bridge._pending_blocks.popleft()
        self.bridge._bounded_blocks.pop(pending, None)
        if pending is not None:
            pending.set_result(control.CommandResult(
                ok=True, lines=rows, revision=self.bridge._approval_generation('%1')))

    @property
    def effects(self):
        return [args[0] for args in self.calls
                if args[0] in ('load-buffer', 'paste-buffer', 'send-keys')]

    async def submit(self):
        diagnostics = {}
        result = await self.bridge.submit_prompt(
            '%1', TEXT, diagnostics=diagnostics, valid=self.valid)
        return result, diagnostics


@pytest.mark.asyncio
async def test_unreadable_editor_recovers_before_a_single_paste_and_enter(monkeypatch, tmp_path):
    metadata, rows = snapshot('unreadable')
    initial = submission.frame(metadata, rows, '%1')
    assert initial is not None and initial.draft is None and not initial.redrawing
    fixture = ComposerFixture(monkeypatch, tmp_path, ['unreadable', 'unreadable', 'empty'])
    result, diagnostics = await fixture.submit()
    assert result == 'accepted', diagnostics
    assert fixture.effects == ['load-buffer', 'paste-buffer', 'send-keys']
    assert fixture.captures_before_paste >= 4


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['draft', 'selected', 'waiting', 'changed', 'shell', 'copy-mode', 'paste-disabled'])
async def test_readiness_recovery_does_not_write_into_a_blocked_target(monkeypatch, tmp_path, state):
    fixture = ComposerFixture(monkeypatch, tmp_path, ['unreadable', 'unreadable', state, 'empty'])
    result, diagnostics = await fixture.submit()
    assert result == 'refused', diagnostics
    assert fixture.effects == []
    assert not fixture.pasted and not fixture.entered


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['draft', 'selected', 'waiting', 'shell', 'copy-mode', 'paste-disabled'])
async def test_readiness_does_not_wait_past_a_known_blocker(monkeypatch, tmp_path, state):
    fixture = ComposerFixture(monkeypatch, tmp_path, [state, state, 'empty'])
    result, diagnostics = await fixture.submit()
    assert result == 'refused', diagnostics
    assert fixture.effects == []
    assert fixture.captures == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('states,loads', [
    pytest.param(['empty', 'empty', 'unreadable', 'empty', 'shell', 'empty'], 1,
                 id='shell-after-load'),
    pytest.param(['unreadable', 'unreadable', 'empty', 'shell', 'empty'], 0,
                 id='shell-before-load'),
    pytest.param(['unreadable', 'unreadable', 'empty', 'scrolled-empty', 'empty'], 0,
                 id='scrolled-empty-before-load'),
])
async def test_final_readiness_capture_cannot_forget_a_blocker(monkeypatch, tmp_path, states, loads):
    metadata, rows = snapshot(states[-2])
    blocked = submission.frame(metadata, rows, '%1')
    assert blocked is not None and blocked.empty
    assert blocked.scrolled if states[-2] == 'scrolled-empty' else blocked.bash_mode

    fixture = ComposerFixture(monkeypatch, tmp_path, states)
    result, diagnostics = await fixture.submit()

    assert result == 'refused', diagnostics
    assert fixture.captures == len(states) - 1
    assert fixture.effects == ['load-buffer'] * loads
    assert not fixture.pasted and not fixture.entered
    assert sum(args[0] == 'delete-buffer' for args in fixture.calls) == loads


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['selected', 'waiting', 'copy-mode', 'paste-disabled', 'draft'])
async def test_first_frame_blocker_survives_an_unreadable_then_empty_editor(monkeypatch, tmp_path, state):
    fixture = ComposerFixture(monkeypatch, tmp_path, [state, 'unreadable', 'empty'])
    result, _ = await fixture.submit()
    assert result == 'refused'
    assert fixture.effects == []


@pytest.mark.asyncio
@pytest.mark.parametrize('replacement', ['other-command', 'other-editor'])
@pytest.mark.parametrize('after_load', [False, True])
async def test_same_pane_editor_change_refuses_before_paste(monkeypatch, tmp_path, replacement, after_load):
    first = submission.frame(*snapshot('empty'), '%1')
    changed = submission.frame(*snapshot(replacement), '%1')
    assert first.identity == changed.identity and changed.empty
    assert (first.editor, first.foreground_command) != (changed.editor, changed.foreground_command)
    states = ['empty', 'empty', 'unreadable'] if after_load else ['empty', 'unreadable']
    fixture = ComposerFixture(monkeypatch, tmp_path, [*states, replacement])
    result, _ = await fixture.submit()
    assert result == 'refused'
    assert fixture.effects == ['load-buffer'] * after_load


@pytest.mark.asyncio
@pytest.mark.parametrize('change_at', ['readiness', 'paste', 'screen-before-paste'])
async def test_retried_paste_rechecks_foreground_job_and_screen(monkeypatch, tmp_path, change_at):
    fixture = ComposerFixture(monkeypatch, tmp_path, ['unreadable', 'unreadable', 'empty'])
    job = (200, 'first')
    original_write = fixture.bridge._write_master

    async def write(data, *, before_first=None):
        nonlocal job
        if shlex.split(data.decode())[0] == 'paste-buffer':
            if change_at == 'paste':
                job = (200, 'replacement')
            elif change_at == 'screen-before-paste':
                fixture.bridge._approval_layout_revision += 1
        await original_write(data, before_first=before_first)
        if change_at == 'readiness' and fixture.captures >= 2:
            job = (200, 'replacement')

    monkeypatch.setattr(submission, 'foreground_job', lambda view, editor: job)
    monkeypatch.setattr(fixture.bridge, '_write_master', write)
    result, diagnostics = await fixture.submit()
    assert (result, diagnostics['reason']) == ('refused', 'editor-changed')
    assert fixture.effects == ([] if change_at == 'readiness' else ['load-buffer'])


@pytest.mark.asyncio
@pytest.mark.parametrize('initial', ['empty', 'unreadable'])
@pytest.mark.parametrize('change', ['none', 'foreground', 'screen'])
async def test_waited_lock_checks_first_write(monkeypatch, tmp_path, initial, change):
    fixture = ComposerFixture(monkeypatch, tmp_path, [initial, 'empty'])
    try_lock = submission.try_lock
    attempts = 0

    def contended(view):
        nonlocal attempts
        attempts += 1
        return None if attempts == 1 else try_lock(view)

    job = (200, 'original')
    write = fixture.write

    async def before_write(data, *, before_first=None):
        nonlocal job
        if shlex.split(data.decode())[0] == 'paste-buffer':
            if change == 'foreground':
                job = (200, 'replacement')
            elif change == 'screen':
                fixture.bridge._approval_layout_revision += 1
        await write(data, before_first=before_first)

    monkeypatch.setattr(submission, 'try_lock', contended)
    monkeypatch.setattr(submission, 'foreground_job', lambda view, editor: job)
    monkeypatch.setattr(fixture.bridge, '_write_master', before_write)
    result, diagnostics = await fixture.submit()
    assert attempts == 2
    if change == 'none':
        assert result == 'accepted', diagnostics
        assert fixture.pasted and fixture.entered
    else:
        assert (result, diagnostics['reason']) == ('refused', 'editor-changed')
        assert not fixture.pasted and not fixture.entered


@pytest.mark.asyncio
@pytest.mark.parametrize('after_output', ['empty', 'draft'])
async def test_output_before_first_paste_rechecks_the_editor(monkeypatch, tmp_path, after_output):
    fixture = ComposerFixture(monkeypatch, tmp_path, ['empty'])
    changed = False
    write = fixture.write

    async def before_write(data, *, before_first=None):
        nonlocal changed
        if not changed and shlex.split(data.decode())[0] == 'paste-buffer':
            changed = True
            fixture.states = [after_output]
            fixture.bridge._approval_revisions['%1'] = fixture.bridge._approval_generation('%1')[0] + 1
        await write(data, before_first=before_first)

    monkeypatch.setattr(fixture.bridge, '_write_master', before_write)
    result, diagnostics = await fixture.submit()
    assert changed
    if after_output == 'empty':
        assert result == 'accepted', diagnostics
        assert fixture.effects == ['load-buffer', 'paste-buffer', 'send-keys']
    else:
        assert result == 'refused'
        assert fixture.effects == ['load-buffer']


@pytest.mark.asyncio
@pytest.mark.parametrize('revoke', ['binding', 'admission'])
async def test_readiness_recovery_rechecks_target_admission(monkeypatch, tmp_path, revoke):
    fixture = ComposerFixture(
        monkeypatch, tmp_path, ['unreadable', 'unreadable', 'empty'], revoke=revoke)
    result, diagnostics = await fixture.submit()
    assert result == 'refused', diagnostics
    assert fixture.effects == []


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['detach', 'replace-bridge'])
async def test_backend_rechecks_normal_prompt_binding_during_readiness(monkeypatch, tmp_path, change):
    fixture = ComposerFixture(monkeypatch, tmp_path, ['unreadable', 'unreadable', 'empty'])
    replies = []

    class Peer:
        async def send_json(self, value):
            replies.append(value)

    peer = Peer()
    fixture.bridge.panes['%1'] = object()
    fixture.bridge.clients.add(peer)
    manager = backend.SessionBridgeManager('tmux', history_dir=tmp_path)
    manager.states['Fixture'] = SimpleNamespace(bridge=fixture.bridge)
    attached = {'Fixture'}
    original_write = fixture.bridge._write_master
    changed = False

    async def write(data, *, before_first=None):
        nonlocal changed
        await original_write(data, before_first=before_first)
        if not changed and fixture.captures == 2:
            changed = True
            if change == 'detach':
                attached.remove('Fixture')
            else:
                replacement = control.TmuxControlBridge(fixture.bridge.config)
                replacement.panes['%1'] = object()
                replacement.clients.add(peer)
                manager.states['Fixture'] = SimpleNamespace(bridge=replacement)

    monkeypatch.setattr(fixture.bridge, '_write_master', write)
    packet = dict(type='submit-prompt', session='Fixture', paneId='%1',
                  incarnation=fixture.bridge._incarnation, inputAck='1:1', data=TEXT)
    await manager.handle_message(peer, attached, packet)

    assert changed and fixture.captures == 2
    assert fixture.bridge._incarnation == packet['incarnation']
    metadata, rows = fixture.current()
    assert submission.frame(metadata, rows, '%1').empty
    assert fixture.effects == []
    assert not fixture.pasted and not fixture.entered
    assert len(replies) == 1 and replies[0]['type'] == 'input-ack'
    assert replies[0]['status'] == 'refused', replies


@pytest.mark.asyncio
async def test_permanently_unreadable_editor_stops_without_writing(monkeypatch, tmp_path):
    fixture = ComposerFixture(monkeypatch, tmp_path, ['unreadable'])
    result, diagnostics = await asyncio.wait_for(fixture.submit(), timeout=1)
    assert result == 'refused', diagnostics
    assert fixture.effects == []
    assert 3 <= fixture.captures < 100
    assert diagnostics['input_state'] == {
        'draft': 'unavailable', 'editor': None,
        'waiting': False, 'selected': False, 'redrawing': False,
        'bracketed': True, 'cursor_row': 1, 'cursor_column': 2, 'screen_rows': 4, 'pane_in_mode': False,
    }


@pytest.mark.asyncio
async def test_submission_deadline_bounds_the_pre_paste_readiness_wait(monkeypatch, tmp_path):
    fixture = ComposerFixture(monkeypatch, tmp_path, ['unreadable'])
    diagnostics = {}
    result = await asyncio.wait_for(fixture.bridge._composer_effect(
        '%1', TEXT, proof=None, deadline=time.monotonic() + .015,
        diagnostics=diagnostics), timeout=1)
    assert result == 'refused', diagnostics
    assert fixture.effects == []


@pytest.mark.asyncio
@pytest.mark.parametrize('paste_metadata', [True, False])
async def test_real_tmux_recovers_after_an_observed_missing_editor_border(monkeypatch, tmp_path, paste_metadata):
    tmux = shutil.which('tmux')
    if tmux is None:
        pytest.skip('tmux unavailable')
    if not paste_metadata:
        # tmux before 3.7 supports bracketed paste but cannot expose its flag.
        monkeypatch.setattr(submission, 'METADATA', submission.METADATA.replace('#{bracket_paste_flag}', ''))
    recorder = tmp_path / 'editor.py'
    received = tmp_path / 'received.jsonl'
    recorder.write_text(r"""
import json
import os
from pathlib import Path
import signal
import sys
import tty

tty.setraw(0)
received = Path(sys.argv[1])
rule = '─' * 48

def show(text='', complete=True):
    rows = [rule, '❯ ' + text, rule if complete else '  fixture status', '  fixture status']
    screen = '\x1b[2J\x1b[H' + '\r\n'.join(rows) + f'\x1b[2;{len(text) + 3}H'
    os.write(1, screen.encode())

def record(event, value):
    with received.open('a') as output:
        output.write(json.dumps([event, value]) + '\n')

signal.signal(signal.SIGUSR1, lambda *_: show())
os.write(1, b'\x1b[?2004h')
show(complete=False)
received.with_suffix('.ready').touch()
raw = bytearray()
while not raw.endswith(b'\x1b[201~'):
    raw.extend(os.read(0, 4096))
assert raw.startswith(b'\x1b[200~'), raw
text = raw[6:-6].decode()
record('paste', text)
show(text)
key = os.read(0, 1)
record('enter', key.hex())
assert key == b'\r', key
show()
while True:
    extra = os.read(0, 4096)
    if not extra:
        break
    record('unexpected', extra.hex())
""")
    monkeypatch.setattr(submission, 'TIMEOUT', 3)
    monkeypatch.setattr(submission, 'POLL', .005)
    monkeypatch.setattr(submission, 'REDRAW_GRACE', 1)
    env = {key: value for key, value in os.environ.items()
           if key not in ('TMUX', 'TMUX_PANE', 'LC_ALL')}
    env['LC_CTYPE'] = 'C.UTF-8'
    with tempfile.TemporaryDirectory(prefix='or-ready-', dir='/tmp') as directory:
        argv = [tmux, '-S', str(Path(directory).resolve() / 'tmux.sock'), '-f', '/dev/null']
        wrapper = tmp_path / 'tmux'
        wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(
            ['env', 'LC_CTYPE=C.UTF-8', *argv]) + ' "$@"\n')
        wrapper.chmod(0o700)

        def call(*args, input=None):
            return subprocess.run([*argv, *args], env=env, input=input, capture_output=True,
                                  text=True, timeout=5)

        launch = 'exec ' + shlex.join([sys.executable, str(recorder), str(received)])
        started = call('new-session', '-d', '-s', 'Fixture', '-x', '80', '-y', '24', launch)
        assert started.returncode == 0, started.stderr
        bridge = control.TmuxControlBridge(control.ControlConfig(
            '127.0.0.1', 0, 'Fixture', str(wrapper), history_dir=tmp_path / 'history'))
        try:
            await bridge.start()
            pane = next(iter(bridge.panes))

            async def wait_for_incomplete_editor():
                while True:
                    view = await asyncio.to_thread(submission.capture, call, pane)
                    if (received.with_suffix('.ready').exists() and view is not None
                            and view.bracketed is not False and view.draft is None):
                        return view
                    await asyncio.sleep(.01)

            initial = await asyncio.wait_for(wait_for_incomplete_editor(), timeout=5)
            if not paste_metadata:
                assert initial.bracketed is None
            original_frame = submission.frame
            incomplete_reads = 0

            def observe_frame(metadata, lines, observed_pane, **kwargs):
                nonlocal incomplete_reads
                view = original_frame(metadata, lines, observed_pane, **kwargs)
                if (view is not None and view.identity == initial.identity
                        and view.draft is None and not view.redrawing):
                    incomplete_reads += 1
                    if incomplete_reads == 2:
                        os.kill(initial.process, signal.SIGUSR1)
                return view

            monkeypatch.setattr(submission, 'frame', observe_frame)
            diagnostics = {}
            result = await bridge.submit_prompt(pane, TEXT, diagnostics=diagnostics)
            assert incomplete_reads >= 2
            assert result == 'accepted', diagnostics
            events = [json.loads(line) for line in received.read_text().splitlines()]
            assert events == [['paste', TEXT], ['enter', '0d']]
            final = await asyncio.to_thread(submission.capture, call, pane, verify=True)
            assert final is not None and final.empty
        finally:
            await bridge.stop()
            call('kill-server')
