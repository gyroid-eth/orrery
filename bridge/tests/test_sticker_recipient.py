"""A sticker from another computer can be answered while its sender is the same agent."""

import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from aiohttp import ClientSession
from aiohttp.test_utils import TestServer
import pytest

import mobile_access
import mobile_input
import orrery_backend as backend
import pane_submission as submission
import test_prompt_submission_e2e as editors
from test_runtime_target import telemetry_root

COCKPIT = Path(backend.__file__).with_name('cockpit.html')


def sticker_pins(sessions):
    """Run the cockpit's own pin over the answers that the sending computer gave."""
    page = COCKPIT.read_text(encoding='utf-8')
    source = re.search(r'^async function peerStickerPin\(.*?^}', page, re.M | re.S)[0]
    script = source + '''
const sessions=JSON.parse(process.argv[1]);let session;
const document={hidden:false};
const peerStickerRoute=()=>({identity:'same agent',tab:{agent:{}}});
const acquireRemoteTerminalSession=async()=>session;
(async()=>{
  const pins=[];
  for(session of sessions)pins.push((await peerStickerPin('Fixture@lab',2)).pin);
  console.log(JSON.stringify(pins));
})();'''
    done = subprocess.run(['node', '-e', script, json.dumps(sessions)], text=True, capture_output=True, timeout=15)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@contextlib.asynccontextmanager
async def sending_computer(monkeypatch, harness):
    """Fixture runs in a private tmux; cockpit() is one start of that computer's cockpit."""
    if not shutil.which('tmux') or not shutil.which('node'):
        pytest.skip('tmux and node are needed')
    with tempfile.TemporaryDirectory(prefix='oc-recipient-', dir='/tmp') as directory:
        root = Path(directory).resolve()
        entered = root / 'entered.jsonl'
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'USER', 'LOGNAME') if key in os.environ}
        env.update(HOME=str(root), TMUX_TMPDIR=str(root), LC_CTYPE='C.UTF-8',
                   PYTHONPATH=str(COCKPIT.parent))
        argv = [shutil.which('tmux'), '-L', 'recipient', '-f', '/dev/null']
        wrapper = root / 'tmux'
        wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(
            ['env', '-i', *(key + '=' + value for key, value in env.items()), *argv]) + ' "$@"\n')
        wrapper.chmod(0o700)

        def tmux(*args, input=None):
            return subprocess.run([*argv, *args], cwd=root, env=env, input=input,
                                  text=True, capture_output=True, timeout=5)

        editor = shlex.join([sys.executable, editors.__file__, harness, 'mobile', '80', str(entered)])

        def launch():
            started = tmux('new-session', '-d', '-s', 'Fixture', '-x', '80', '-y', '32', editor)
            assert started.returncode == 0, started.stderr

        launch()
        try:
            assert tmux('new-session', '-d', '-s', 'Keep', 'sleep', '60').returncode == 0
            path, pid = tmux('display-message', '-p', '#{socket_path}|#{pid}').stdout.strip().rsplit('|', 1)
            shared = runpy.run_path(str(telemetry_root() / 'bin/lib/runtime_tmux.py'))
            transport = shared['Transport'](Path(path).resolve(), binary=shutil.which('tmux'))
            transport.server_pid = int(pid)
            boundary = SimpleNamespace(shared=shared, transport=transport, home=root, pin=transport.public())
            monkeypatch.setattr(backend, 'DASHBOARD_URL', 'http://127.0.0.1:1')
            monkeypatch.setenv('ORRERY_HISTORY_DIR', str(root / 'history'))

            @contextlib.asynccontextmanager
            async def cockpit():
                app = backend.create_app(backend.LegacyTargetBoundary(str(wrapper), home=root, environ=env),
                                         mobile_input_enabled=True)
                app[mobile_access.INPUT_KEY].resolver = mobile_input.PaneResolver(boundary)
                async with TestServer(app, host='127.0.0.1') as server, ClientSession() as client:
                    scope = dict(contract=mobile_input.CONTRACT, owner='fixture@example.invalid', reader_epoch='1' * 32)

                    async def phone(operation, **values):
                        headers = {'Origin': str(server.make_url('/')).rstrip('/'),
                                   'X-ORRERY-Mobile-Contract': mobile_input.CONTRACT}
                        async with client.post(server.make_url('/_mobile/terminal/' + operation),
                                               json={**scope, **values}, headers=headers) as response:
                            return await response.json()

                    async def ask():
                        # The steps the other cockpit takes to pin or to answer a sticker.
                        scope.pop('epoch', None)
                        scope['epoch'] = (await phone('capability'))['epoch']
                        choice = (await phone('targets', name='Fixture'))['targets'][0]['choice']
                        target = (await phone('preview', choice=choice))['target']
                        return dict(mode='mobile_input', epoch=scope['epoch'], choice=choice, revision=target['revision'])

                    manager = app[backend.BRIDGE_MANAGER_KEY]

                    async def reconnect():
                        # A lost connection is replaced by a new bridge, as when a cockpit view returns.
                        old = manager.states['Fixture'].bridge
                        await old.stop()
                        assert (await manager._ensure_bridge('Fixture')).bridge is not old

                    yield SimpleNamespace(phone=phone, ask=ask, origin=server.make_url('/'), reconnect=reconnect,
                                          coordinator=app[mobile_access.INPUT_KEY], scope=scope,
                                          bridge=lambda: manager.states['Fixture'].bridge)

            async def editor_ready():
                async with asyncio.timeout(5):
                    while True:
                        pane = tmux('display-message', '-p', '-t', '=Fixture:', '#{pane_id}').stdout.strip()
                        view = pane and await asyncio.to_thread(submission.capture, tmux, pane)
                        if view and view.empty:
                            return
                        await asyncio.sleep(.025)

            await editor_ready()
            yield SimpleNamespace(root=root, tmux=tmux, cockpit=cockpit, launch=launch, editor=editor, editor_ready=editor_ready,
                                  entered=lambda: [json.loads(line) for line in entered.read_text().splitlines()]
                                  if entered.exists() else [])
        finally:
            tmux('kill-server')


async def resize(computer, bridge):
    pane, = bridge().panes
    before = (bridge().panes[pane].width, bridge().panes[pane].height)
    assert computer.tmux('resize-window', '-t', 'Fixture', '-x', '100', '-y', '40').returncode == 0
    async with asyncio.timeout(5):
        while (bridge().panes[pane].width, bridge().panes[pane].height) == before:
            await asyncio.sleep(.02)


async def answer_after(monkeypatch, harness, change):
    """Return (same recipient, text that arrived) for an answer sent after the change."""
    async with sending_computer(monkeypatch, harness) as computer:
        async with contextlib.AsyncExitStack() as stack:
            cockpit = await stack.enter_async_context(computer.cockpit())
            shown = await cockpit.ask()
            if change == 'resize':
                await resize(computer, cockpit.bridge)
            elif change == 'reconnect':
                await cockpit.reconnect()
            elif change == 'restart':
                await stack.aclose()
                cockpit = await stack.enter_async_context(computer.cockpit())
            elif change == 'process':
                assert computer.tmux('respawn-pane', '-k', '-t', 'Fixture:', computer.editor).returncode == 0
                await computer.editor_ready()
            elif change == 'same-name':
                assert computer.tmux('kill-session', '-t', '=Fixture').returncode == 0
                computer.launch()
                await computer.editor_ready()
                await cockpit.reconnect()
            now = await cockpit.ask()
            pins = sticker_pins([shown, now])
            if pins[0] != pins[1]:
                return False, computer.entered()
            prepared = await cockpit.phone('prepare', choice=now['choice'], revision=now['revision'], text='Use A.')
            receipt = dict(intent=prepared['intent'], confirmation=prepared['confirmation'])
            sent = await cockpit.phone('commit', **receipt)
            assert sent['state'] == 'accepted', sent
            assert await cockpit.phone('commit', **receipt) == sent
            return True, computer.entered()


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['resize', 'reconnect', 'restart'])
@pytest.mark.parametrize('harness', editors.COMMANDS)
async def test_the_same_agent_gets_the_answer_once(monkeypatch, harness, change):
    assert await answer_after(monkeypatch, harness, change) == (True, ['Use A.'])


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['process', 'same-name'])
async def test_another_process_is_refused(monkeypatch, change):
    assert await answer_after(monkeypatch, 'claude', change) == (False, [])


@pytest.mark.asyncio
async def test_a_resize_after_the_check_still_stops_the_send(monkeypatch):
    async with sending_computer(monkeypatch, 'claude') as computer, computer.cockpit() as cockpit:
        now = await cockpit.ask()
        await resize(computer, cockpit.bridge)
        with pytest.raises(mobile_input.InputRefused, match='input_target_changed'):
            await cockpit.coordinator.request('prepare', dict(
                cockpit.scope, choice=now['choice'], revision=now['revision'], text='Use A.'))
        assert not computer.entered()


PROOF = dict(session='Fixture', session_id='$1', pane_id='%2', pane_pid=10, pane_birth='linux:boot:500:77',
             server_pid=9, server_birth='linux:boot:400:66', uid=1, socket_identity=[1, 2], socket_path='/tmp/fixture',
             transport='legacy-default', incarnation='a' * 32, height=24, width=80)


@pytest.mark.parametrize('field,value,same', [
    ('height', 30, True), ('width', 120, True), ('incarnation', 'b' * 32, True),
    # Linux may give /proc/<pid> a new inode while the process stays the same.
    ('pane_birth', 'linux:boot:500:78', True), ('server_birth', 'linux:boot:400:67', True),
    ('pane_birth', 'linux:boot:501:77', False), ('pane_birth', 'linux:other:500:77', False),
    ('pane_birth', 'darwin:boot:500:78', False), ('server_birth', 'linux:boot:401:66', False),
    ('session', 'Other', False), ('session_id', '$2', False), ('pane_id', '%3', False), ('pane_pid', 11, False),
    ('server_pid', 8, False), ('uid', 2, False), ('socket_identity', [1, 3], False),
    ('socket_path', '/tmp/other', False), ('transport', 'other', False),
])
def test_only_what_the_same_process_can_change_is_left_out(field, value, same):
    first, second = (mobile_input.revision(proof) for proof in (PROOF, {**PROOF, field: value}))
    # A send still compares everything, and older relays accept only this form.
    assert first != second and mobile_input.REVISION.fullmatch(first)
    old, new = sticker_pins([dict(mode='mobile_input', epoch=epoch, revision=revision)
                             for epoch, revision in (('one', first), ('two', second))])
    assert (old == new) is same


def test_the_log_says_why_an_answer_was_not_sent_without_its_words(capsys):
    page = COCKPIT.read_text(encoding='utf-8')
    source = '\n'.join(re.search(rf'^(?:async )?function {name}\(.*?^}}', page, re.M | re.S)[0]
                       for name in ('validStickerFiles', 'sendPeerSticker', 'deliverPeerSticker'))
    script = source + """
const traces=[],stickerTrace=(stage,key,result)=>traces.push([stage,key,result]);
const remoteTextRefusal=()=>'';let current;
const peerStickerPin=async()=>current;
(async()=>{
  const record={syncKey:'key',question:'Private?',peerPin:Promise.resolve({identity:'one',pin:'one-1'})};
  for(current of [{identity:'one',pin:'one-2'},{identity:'two',pin:'two-1'},null])await sendPeerSticker(record,'Secret',[]);
  console.log(JSON.stringify(traces));
})();"""
    done = subprocess.run(['node', '-e', script], text=True, capture_output=True, timeout=15, check=True)
    traces = json.loads(done.stdout)
    assert traces == [['peer-changed', 'key', 'process'], ['peer-reply', 'key', 'changed'],
                      ['peer-changed', 'key', 'identity'], ['peer-reply', 'key', 'changed'],
                      ['peer-reply', 'key', 'unavailable']]
    for stage, _, result in [*traces, ['peer-reply', None, 'the words of the answer']]:
        backend.StickerBridge.trace(SimpleNamespace(), object(), dict(stage=stage, key=None, result=result))
    lines = [json.loads(line.split('] ', 1)[1]) for line in capsys.readouterr().err.splitlines()]
    assert [line.get('result') for line in lines] == [result for *_, result in traces] + [None]


def test_an_older_sending_computer_is_compared_as_before():
    import hashlib
    old = [hashlib.sha256(mobile_input.encode_json({**PROOF, 'height': height})).hexdigest() for height in (24, 24, 30)]
    first, again, resized = sticker_pins([dict(mode='mobile_input', epoch='one', revision=value) for value in old])
    assert first == again != resized
