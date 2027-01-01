"""Chromium through Telemetry's two-peer mTLS fixture to a private tmux pane."""

import asyncio
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from test_peer_relay_cockpit import CHROMIUM, _free_port
from test_prompt_submission_e2e import FixturePaneResolver, receive
from tools.browser_startup import chrome_command, wait_for_page
from tools.docs_media.browser import Camera, CDP
import mobile_access
import orrery_backend as backend
import pane_submission


@contextmanager
def remote_editor(tmp_path, busy):
    tmux = shutil.which('tmux')
    if tmux is None:
        pytest.skip('tmux unavailable')
    with tempfile.TemporaryDirectory(prefix='oc-peer-') as directory:
        home = Path(directory)
        argv = [tmux, '-S', str(home / 'socket'), '-f', '/dev/null']
        wrapper = home / 'tmux'
        wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(argv) + ' "$@"\n')
        wrapper.chmod(0o700)
        entered = tmp_path / 'entered.jsonl'
        editor_file = Path(__file__).with_name('test_prompt_submission_e2e.py')
        harness, state = ('agy', 'busy') if busy else ('claude', 'remote-terminal')
        editor = shlex.join([sys.executable, str(editor_file), harness, state, '82', str(entered)])
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'USER', 'LOGNAME') if key in os.environ}
        env.update(HOME=str(home), PYTHONPATH=str(editor_file.parents[1]), LC_CTYPE='C.UTF-8', PYTHONDONTWRITEBYTECODE='1')

        def call(*args):
            return subprocess.run([*argv, *args], cwd=home, env=env, text=True, capture_output=True, timeout=5)

        result = call('new-session', '-d', '-s', 'Fixture', '-x', '82', '-y', '27', editor)
        assert result.returncode == 0, result.stderr
        try:
            yield backend.LegacyTargetBoundary(str(wrapper), home=home, environ=env), call, entered
        finally:
            call('kill-server')


def telemetry_fixture(root):
    path = root / 'tests/test_peer_relay_bridge.py'
    # The fixture imports its neighbours. Appended, so cockpit's own tests keep priority.
    if str(path.parent) not in sys.path:
        sys.path.append(str(path.parent))
    spec = importlib.util.spec_from_file_location('telemetry_peer_relay_fixture', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def exercise_browser(url, tmp_path, previous_html, busy, queue_without_paste_flag):
    port = _free_port()
    log = tmp_path / 'chromium.log'
    with log.open('wb') as output:
        proc = subprocess.Popen(
            chrome_command(CHROMIUM, tmp_path / "browser", port, window_size="1280,820"),
            stdout=output, stderr=subprocess.STDOUT,
        )
    page = None
    try:
        page = CDP(wait_for_page(proc, port, log)['webSocketDebuggerUrl'])
        camera = Camera(page, (1280, 820), False)
        page.call('Network.setBlockedURLs', urls=[f'*://127.0.0.1:{p}/*' for p in (8770, 8781, 8791, 9443)])
        page.call('Page.addScriptToEvaluateOnNewDocument', source="""
            localStorage.setItem('oc-term-default-view','terminal');
            localStorage.setItem('oc-first-flight-v1','{"seen":true,"open":false}');
        """)
        output_selector = '.remote-termhost.on .remote-terminal-output'

        def open_tab(before=False):
            camera.open(url + ('&before=1' if before else ''),
                        "document.querySelector('[data-peer-machine-toggle=\"inst-b\"]')")
            camera.click('[data-peer-machine-toggle="inst-b"]')
            camera.wait("document.querySelector('[data-peer-party-key=\"v1:inst-b:2\"]')")
            camera.click('[data-peer-remote="1"][data-peer-party-key="v1:inst-b:2"]')
            ready = 'esc to cancel' if busy else 'Remote fixture ready'
            camera.wait(f"document.querySelector('{output_selector}')?.textContent.includes('{ready}')")
            box = camera.rect(output_selector)
            x, y = int(box[0] + 100), int(box[1] + 90)
            for event in ('mousePressed', 'mouseReleased'):
                page.call('Input.dispatchMouseEvent', type=event, x=x, y=y, button='left', clickCount=1)

        def key(value, *, modifiers=0):
            for event in ('keyDown', 'keyUp'):
                page.call('Input.dispatchKeyEvent', type=event, key=value, modifiers=modifiers)

        if previous_html:
            open_tab(before=True)
            assert 'read-only' in camera.js("document.querySelector('.remote-terminal-bar').textContent")
            camera.js(f"document.querySelector('{output_selector}').scrollTop=0")
            camera.shot().save(tmp_path / 'before.png')
        open_tab()
        assert camera.js(f"document.activeElement===document.querySelector('{output_selector}')")
        assert 'read-only' not in camera.js("document.querySelector('.remote-terminal-bar').textContent")
        if busy:
            camera.input('#promptInput', 'First line\nSecond line')
            camera.key('Enter')
            if queue_without_paste_flag:
                camera.wait("toastEl.textContent.includes('the terminal could not safely paste this input')")
                assert camera.js(r"promptInput.value==='First line\nSecond line' && promptUnconfirmed.hidden && !promptRefusal.hidden")
                return
            camera.wait('toastEl.textContent.includes("Draft in Fixture@node-b\'s terminal, awaiting submission")')
            camera.wait(f"document.querySelector('{output_selector}')?.textContent.includes('Second line')")
            camera.key('Enter')
            camera.wait("toastEl.textContent.includes('Delivery unconfirmed for Fixture@node-b')")
            # Dismiss the earlier uncertain receipt so only the new send can raise it.
            camera.click('#promptUnconfirmedDismiss')
            camera.js("promptInput.select()")
            camera.input('#promptInput', 'Another draft')
            camera.key('Enter')
            camera.wait("toastEl.textContent.includes('terminal message box already contains a draft')")
            assert camera.js("promptInput.value==='Another draft' && promptUnconfirmed.hidden && !promptRefusal.hidden")
            return
        for value in ("a", ";", "-", "'", "日", 'Tab', 'Backspace', 'Enter'):
            key(value)
        camera.wait(f"document.querySelector('{output_selector}')?.textContent.includes('Allow the fixture action?')")
        for value in ('ArrowDown', 'ArrowUp', '2', 'Enter'):
            key(value)
        camera.wait(f"document.querySelector('{output_selector}')?.textContent.includes('Response received: denied')")
        if previous_html:
            camera.shot().save(tmp_path / 'after.png')
        key('Escape')
        camera.wait(f"document.querySelector('{output_selector}')?.textContent.includes('Dialog closed')")
        key('c', modifiers=2)
        camera.wait("!activeRemoteTab().sendingTerminalKeys")
        camera.input('#promptInput', 'First line\nSecond line')
        camera.key('Enter')
        camera.wait("document.querySelector('#promptInput').value === ''")

        # Keep a rejected key out of the pane and show its reason even after a snapshot refresh.
        camera.js(f"document.querySelector('{output_selector}').focus()")
        key('x')
        camera.wait("document.querySelector('.remote-terminal-input-notice').textContent.includes('timed out')")
    finally:
        if page is not None:
            page.socket.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


@pytest.mark.asyncio
@pytest.mark.skipif(not CHROMIUM, reason='set ORRERY_CHROME or install Chromium')
@pytest.mark.parametrize('route', ['keys-and-multiline', 'busy-commit', 'busy-queue'])
async def test_remote_terminal_reaches_peer_pane(tmp_path, monkeypatch, route):
    busy = route != 'keys-and-multiline'
    root = os.environ.get('ORRERY_TELEMETRY_ROOT')
    if not root:
        pytest.skip('ORRERY_TELEMETRY_ROOT points at the Telemetry peer-relay checkout')
    for key in list(os.environ):
        if key.startswith(('AGENTSTACK_', 'MCP_AGENT_')) or key in ('TMUX', 'TMUX_PANE', 'AGENT_NAME', 'PARENT_AGENT'):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('AGENTSTACK_HOME', str(tmp_path))
    monkeypatch.setenv('ORRERY_HISTORY_DIR', str(tmp_path / 'history'))
    monkeypatch.setattr(backend, 'DASHBOARD_URL', 'http://127.0.0.1:1')
    monkeypatch.setattr(backend, 'CONFIG_PATH', tmp_path / 'config.json')
    prefs_path = tmp_path / 'prefs.json'
    read_prefs, write_prefs, prefs_response = backend.read_prefs, backend.write_prefs, backend.prefs_response
    monkeypatch.setattr(backend, 'read_prefs', lambda path=prefs_path: read_prefs(prefs_path))
    monkeypatch.setattr(backend, 'write_prefs', lambda prefs: write_prefs(prefs, prefs_path))
    monkeypatch.setattr(backend, 'prefs_response', lambda path=prefs_path: prefs_response(prefs_path))
    monkeypatch.syspath_prepend(root)
    fixture = telemetry_fixture(Path(root))
    from dashboard import mobile_relay

    previous_html = os.environ.get('ORRERY_TEST_PREVIOUS_COCKPIT') if not busy else None
    machine = 'node-b'
    relay_requests = []
    receipts = []
    if busy:
        original_key = pane_submission.observed_key_command

        def reject_enter(pane, view, key):
            if key == 'C-m' and view.editor == 'agy' and view.running:
                # Exercise the guarded refusal branch with a busy Antigravity
                # editor that shows the paste before tmux refuses Enter.
                return ['if-shell', '-F', '-t', pane, '0', f'send-keys -t {pane} C-m',
                        f'display-message -p {pane_submission.KEY_REFUSED}']
            return original_key(pane, view, key)

        monkeypatch.setattr(pane_submission, 'observed_key_command', reject_enter)
    with remote_editor(tmp_path, busy) as (boundary, call, entered):
        # Before tmux 3.7 the native queue cannot verify bracketed paste for multiline input.
        queue_without_paste_flag = (route == 'busy-queue' and
                                    not call('display-message', '-p', '#{bracket_paste_flag}').stdout.strip())
        adapter = backend.create_app(boundary, mobile_input_enabled=True)
        adapter[mobile_access.INPUT_KEY].resolver = FixturePaneResolver(call)
        async with TestServer(adapter, host='127.0.0.1') as remote, ClientSession() as client:
            async with client.ws_connect(remote.make_url('/ws')) as ws:
                await ws.send_json({'type': 'attach', 'session': 'Fixture'})
                await receive(ws, 'reset')

                def start_relay(*, expected_host, expected_origin, expected_login):
                    config = mobile_relay.Config(expected_login, expected_origin,
                        listen_port=_free_port(), upstream_port=1, cockpit_port=remote.port,
                        input_enabled=True, phone_policy_reviewed=True)
                    server = mobile_relay.make_server(config, test_port=0)
                    threading.Thread(target=server.serve_forever, daemon=True).start()
                    return server, []

                monkeypatch.setattr(fixture, '_start_mock_mobile_relay', start_relay)
                stack = await asyncio.to_thread(fixture._make_bridge_stack, tmp_path, monkeypatch)
                try:
                    dashboard_port = stack['dash_httpd'].server_port
                    roster = {'configured': True, 'machines': [
                        {'id': 'inst-a', 'slug': 'node-a', 'name': 'node-a', 'isLocal': True},
                        {'id': 'inst-b', 'slug': machine, 'name': machine, 'peer_label': machine,
                         'isLocal': False, 'connection': {'state': 'connected'}},
                    ], 'agents': [
                        {'mail_instance_id': 'inst-b', 'agent_id': '2', 'name': 'Fixture', 'isLocal': False,
                         'shareable': True, 'running': True, 'act_state': 'work',
                         'program': 'antigravity' if busy else 'claude-code'},
                    ], 'messages': []}

                    async def forward(request):
                        if request.path == '/api/peer-snapshot':
                            return web.json_response(roster)
                        if not request.path.startswith('/api/peer-relay/'):
                            return web.json_response({'agents': [], 'messages': [], 'nodes': [], 'links': []})
                        body = await request.read()
                        relay_requests.append((request.path, json.loads(body) if body else None))
                        # Multiline messages now use the native queue. If its first
                        # probe fails, the same draft must be protected on commit.
                        if (route == 'busy-commit' and request.path.endswith('/queue')
                                and json.loads(body)['action'] == 'capability'
                                and not any(path.endswith('/prepare') for path, _ in relay_requests)):
                            return web.json_response({'error': 'peer_relay_timeout'}, status=503)
                        if request.path.endswith('/keys') and body and json.loads(body)['key'] == 'x':
                            return web.json_response({'error': 'peer_relay_timeout'}, status=503)
                        headers = {'Content-Type': 'application/json'} if body else {}
                        if 'X-ORRERY-Mobile-Steer' in request.headers:
                            headers['X-ORRERY-Mobile-Steer'] = request.headers['X-ORRERY-Mobile-Steer']
                        async with client.request(request.method, f'http://127.0.0.1:{dashboard_port}{request.rel_url}',
                                                  data=body or None, headers=headers) as response:
                            data = await response.read()
                            if request.path.endswith('/commit') or (
                                    request.path.endswith('/queue') and json.loads(body)['action'] == 'queue'):
                                receipt = json.loads(data)
                                receipts.append((request.path.rsplit('/', 1)[-1], receipt.get('state'), receipt.get('error')))
                            return web.Response(status=response.status, body=data,
                                                content_type=response.content_type)

                    async def show_cockpit(request, handler):
                        if request.path == '/cockpit.html' and request.query.get('before') == '1':
                            return web.FileResponse(previous_html)
                        return await handler(request)

                    dashboard = web.Application()
                    dashboard.router.add_route('*', '/{tail:.*}', forward)
                    async with TestServer(dashboard, host='127.0.0.1') as local:
                        monkeypatch.setattr(backend, 'DASHBOARD_URL', str(local.make_url('/')).rstrip('/'))
                        desktop = backend.create_app(boundary)
                        desktop.cleanup_ctx.clear()
                        desktop[backend.HTTP_SESSION_KEY] = client
                        if previous_html:
                            desktop.middlewares.append(web.middleware(show_cockpit))
                        async with TestServer(desktop, host='127.0.0.1') as cockpit:
                            await asyncio.to_thread(exercise_browser, str(cockpit.make_url('/cockpit.html?peer_preview=1')),
                                                     tmp_path, previous_html, busy, queue_without_paste_flag)
                finally:
                    await asyncio.to_thread(fixture._teardown_bridge_stack, stack)

        if busy:
            assert not entered.exists()
            if queue_without_paste_flag:
                assert receipts == [('queue', 'refused', 'paste-unavailable')]
                screen = call('capture-pane', '-p').stdout
                assert 'First line' not in screen and 'Second line' not in screen
                return
            assert 'Second line' in call('capture-pane', '-p').stdout
            first = (('commit', 'drafted', 'screen-changed-before-key') if route == 'busy-commit'
                     else ('queue', 'drafted', None))
            assert receipts == [first, ('queue', 'refused', 'editor-not-empty')]
            return

    assert [json.loads(line) for line in entered.read_text().splitlines()] == [
        ['typed', "a;-'日\t\x7f\r".encode().hex()], ['approval denied', '1b5b421b5b41320d'],
        ['escape', '1b'], ['interrupt', '03'], 'First line\nSecond line',
    ]
    assert [body['text'] for path, body in relay_requests if path.endswith('/prepare')] == ['First line\nSecond line']
    assert sum(path.endswith('/commit') for path, _ in relay_requests) == 1
    assert receipts == [('commit', 'accepted', None)]
