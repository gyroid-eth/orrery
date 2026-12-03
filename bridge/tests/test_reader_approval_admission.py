"""Exercise Reader confirmation against one private tmux server and real admission."""
import asyncio
import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest

import control_server as control
import mobile_input as mobile
import orrery_backend as backend
from approval_fixture import TUI
from pane_submission import wrapped_claude_identity
from runtime_target import LegacyTargetBoundary
from test_reader_approval_folded import claude, screen, write_reader
from test_runtime_target import deploy, endpoint


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [
    'none', 'quiet', 'quiet-old-record', 'command', 'selection', 'same-command-new-request', 'target',
    'late-screen', 'late-request', 'late-process', 'late-cancel', 'late-layout', 'before-first-byte',
    'window-rename', 'pane-mode',
])
async def test_private_reader_permission_rechecks_output_during_commit(endpoint, monkeypatch, change):
    node = shutil.which('node')
    if node is None:
        pytest.skip('node is required for the synthetic terminal')
    home = endpoint['home']
    deploy(home)
    pane, session = endpoint['pane'], 'orrery-normal'
    folder = home / 'provider' / 'bin'
    folder.mkdir(parents=True)
    editor = folder / 'claude'
    editor.write_text(TUI)
    dialog = home / 'dialog.json'
    keys = Path(str(dialog) + '.keys')
    command = 'echo reader fixture'
    original_screen = screen(folded=False, command=[command])
    dialog.write_text(json.dumps({'text': original_screen}))

    def transcript(call_id):
        pending = dict(type='tool_use', id=call_id, name='Bash', input={'command': command})
        return write_reader(home, [claude('user', 'run the fixture'), claude('assistant', [pending])])

    row = transcript('fixture-call-one')

    def tmux(*args):
        return subprocess.run([*endpoint['prefix'], *args], env=endpoint['env'],
                              capture_output=True, text=True, timeout=5, check=True).stdout

    shell = shutil.which('zsh') or '/bin/bash'
    launch = shlex.join([node, str(editor), str(dialog)]) + '; :'
    tmux('set-window-option', '-t', pane, 'automatic-rename', 'off')
    tmux('set-window-option', '-t', pane, 'window-size', 'manual')
    tmux('respawn-pane', '-k', '-t', pane, shell, '-c', launch)
    deadline = time.monotonic() + 3
    while 'Esc to cancel · Tab to amend' not in tmux('capture-pane', '-p', '-J', '-t', pane):
        assert time.monotonic() < deadline
        await asyncio.sleep(.025)

    async def roster(_):
        return {'agents': [dict(name=session, program='claude-code', provider='anthropic', running=True)]}

    async def bound(*_):
        return row

    monkeypatch.setattr(backend, 'conversation_live_agents', roster)
    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    boundary = LegacyTargetBoundary(endpoint['binary'], home=home, environ=endpoint['env'])
    assert boundary.shared and boundary.transport
    bridge = control.TmuxControlBridge(control.ControlConfig('127.0.0.1', 0, session, boundary,
                                                           history_dir=home / 'history'))
    resolver = mobile.PaneResolver(boundary)
    proof_lock_states = []
    pulse = None
    original_read = resolver.read
    original_keys = bridge.approval_keys_locked
    original_command = bridge._approval_command_locked
    original_write = bridge._write_master
    original_handle_line = bridge._handle_line
    renamed = asyncio.Event()
    observations = []
    screen_matches = None

    def read(target, pane_id, deadline):
        proof_lock_states.append(bridge._write_lock.locked())
        return original_read(target, pane_id, deadline)

    async def wait_for_redraw(revision):
        async with asyncio.timeout(1):
            while bridge._approval_revisions.get(pane, 0) == revision:
                await asyncio.sleep(.005)

    def repaint(text=original_screen, selected=1):
        if selected == 2:
            text = text.replace(' ❯ 1. Yes', '   1. Yes').replace('   2. No', ' ❯ 2. No')
        dialog.write_text(json.dumps({'text': text, 'selected': selected}))
        os.kill(foreground[3], signal.SIGUSR2)

    async def repeat_redraw():
        while True:
            os.kill(foreground[3], signal.SIGUSR2)
            await asyncio.sleep(.025)

    async def guarded_keys(*args, **kwargs):
        nonlocal pulse, screen_matches
        assert bridge._write_lock.locked()
        if kwargs.get('redraw') is not None:
            screen_matches = kwargs['redraw'][1]
            return await original_keys(*args, **kwargs)
        if change in {'quiet', 'quiet-old-record'}:
            if change == 'quiet-old-record':
                transcript('fixture-call-two')
            return await original_keys(*args, **kwargs)
        if change == 'window-rename':
            tmux('rename-window', '-t', pane, 'ReaderFixtureRenamed')
            await asyncio.wait_for(renamed.wait(), timeout=1)
            return await original_keys(*args, **kwargs)
        if change == 'pane-mode':
            bridge._handle_line('%pane-mode-changed ' + pane)
            return await original_keys(*args, **kwargs)
        revision = bridge._approval_revisions.get(pane, 0)
        if change == 'none':
            pulse = asyncio.create_task(repeat_redraw())
        elif change == 'command':
            repaint(screen(folded=False, command=['echo other fixture']))
        elif change == 'selection':
            repaint(selected=2)
        else:
            if change == 'same-command-new-request':
                transcript('fixture-call-two')
            repaint()
        await wait_for_redraw(revision)
        if change == 'target':
            bridge.panes[pane] = replace(bridge.panes[pane], height=bridge.panes[pane].height - 1)
        return await original_keys(*args, **kwargs)

    async def observed_command(args, **kwargs):
        result = await original_command(args, **kwargs)
        if kwargs.get('observe_pane') is None:
            return result
        observations.append((result[1], bridge._approval_revisions.get(pane, 0),
                             screen_matches('\n'.join(result[0]).rstrip())))
        if change == 'late-screen':
            repaint(selected=2)
            await wait_for_redraw(result[1][0])
        elif change == 'late-request':
            transcript('fixture-call-two')
        elif change == 'late-process':
            os.kill(foreground[3], signal.SIGTERM)
            async with asyncio.timeout(1):
                while await asyncio.to_thread(wrapped_claude_identity, *foreground[:2]) == foreground:
                    await asyncio.sleep(.005)
        elif change == 'late-cancel':
            await request('cancel', intent=commit['intent'])
        return result

    async def observed_write(payload, **kwargs):
        if kwargs.get('before_first') and change == 'before-first-byte':
            revision = bridge._approval_revisions.get(pane, 0)
            repaint(selected=2)
            await wait_for_redraw(revision)
        elif kwargs.get('before_first') and change == 'late-layout':
            bridge._handle_line('%pane-mode-changed ' + pane)
        return await original_write(payload, **kwargs)

    def observe_control_event(line):
        original_handle_line(line)
        raw = line if isinstance(line, bytes) else line.encode()
        if raw.startswith(b'%window-renamed ') and raw.endswith(b' ReaderFixtureRenamed'):
            renamed.set()

    monkeypatch.setattr(resolver, 'read', read)
    monkeypatch.setattr(bridge, 'approval_keys_locked', guarded_keys)
    monkeypatch.setattr(bridge, '_approval_command_locked', observed_command)
    monkeypatch.setattr(bridge, '_write_master', observed_write)
    monkeypatch.setattr(bridge, '_handle_line', observe_control_event)

    async def get_bridge(_):
        return bridge

    reader = mobile.InputCoordinator(resolver, get_bridge, enabled=True,
                                     approval_for=lambda target: backend.approval_coordinator(object(), target))
    scope = dict(contract=mobile.CONTRACT, epoch=reader.epoch, owner='fixture@example.invalid',
                 reader_epoch='a' * 32)

    async def request(operation, **kwargs):
        return await reader.request(operation, dict(scope, **kwargs))

    try:
        await bridge.start()
        pid, tty, current = tmux('display-message', '-p', '-t', pane,
                                '#{pane_pid}\t#{pane_tty}\t#{pane_current_command}').rstrip().split('\t')
        assert current == Path(shell).name
        # The dialog can be drawn before the process table yields its
        # foreground identity. Wait for that proof before exercising commit.
        async with asyncio.timeout(3):
            while (foreground := await asyncio.to_thread(wrapped_claude_identity, int(pid), tty)) is None:
                await asyncio.sleep(.025)
        listed = await request('targets', name=session)
        choice = listed['targets'][0]['choice']
        async with asyncio.timeout(5):
            while True:
                preview = await request('preview', choice=choice)
                if preview.get('approval', {}).get('state') == 'ready':
                    break
                await asyncio.sleep(.05)
        card = preview['approval']
        assert card['state'] == 'ready' and card['body'] == command
        assert '_record_current' not in card
        option = card['choices'][1]
        payload = dict(choice=choice, revision=preview['target']['revision'], text=option['label'])
        with pytest.raises(mobile.InputRefused):
            await request('prepare', **payload, question=dict(token='wrong', choice=option['id']))
        answer = dict(token=card['token'], choice=option['id'])
        prepared = await request('prepare', **payload, question=answer)
        assert not keys.exists()
        commit = dict(intent=prepared['intent'], confirmation=prepared['confirmation'])
        with pytest.raises(mobile.InputRefused):
            await reader.request('commit', dict(scope, **commit) | {'reader_epoch': 'b' * 32})
        with pytest.raises(mobile.InputRefused):
            await reader.request('commit', dict(scope, **commit) | {'owner': 'other@example.invalid'})
        assert not keys.exists()
        # Background bridge commands can hold the lock during preview and prepare.
        proof_lock_states.clear()
        if change == 'none':
            result, duplicate = await asyncio.gather(request('commit', **commit), request('commit', **commit))
            assert duplicate['state'] in {'pending', 'accepted'}
        else:
            result = await request('commit', **commit)
        if pulse is not None:
            pulse.cancel()
            await asyncio.gather(pulse, return_exceptions=True)
        log = home / 'history' / 'approval-actions.jsonl'
        assert log.exists(), (result, proof_lock_states, observations)
        assert command not in log.read_text()
        direct = {'quiet', 'quiet-old-record', 'window-rename', 'pane-mode'}
        assert proof_lock_states == ([True] if change in direct else [True, True])
        if change not in {'none', 'quiet', 'window-rename'}:
            assert result['state'] == 'refused'
            assert not keys.exists()
            assert (await request('commit', **commit))['state'] == 'refused'
            assert not keys.exists()
            return
        assert result['state'] == 'accepted', (observations, log.read_text())

        def received_keys():
            return [byte for line in keys.read_text().splitlines() for byte in json.loads(line)] if keys.exists() else []

        deadline = time.monotonic() + 2
        while 13 not in received_keys():
            assert time.monotonic() < deadline
            await asyncio.sleep(.025)
        assert (await request('commit', **commit))['state'] == 'accepted'
        assert received_keys().count(13) == 1
    finally:
        if pulse is not None:
            pulse.cancel()
            await asyncio.gather(pulse, return_exceptions=True)
        reader.close()
        await bridge.stop()
