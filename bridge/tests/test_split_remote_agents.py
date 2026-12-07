"""Remote agents join the cockpit split by the same modified click as local
panes, using the existing read-only remote terminal in the new cell."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
CHROMIUM = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


class _CDP:
    def __init__(self, ws_url: str):
        import websockets.sync.client as ws_sync

        self.ws = ws_sync.connect(ws_url, max_size=16 * 1024 * 1024)
        self.seq = 0

    def call(self, method: str, **params):
        self.seq += 1
        req_id = self.seq
        self.ws.send(json.dumps({"id": req_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=15))
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result", {})

    def eval(self, expression: str):
        res = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BRIDGE), **kwargs)

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.startswith(("/telemetry/", "/api/", "/ws")):
            self.send_error(404)
            return
        super().do_GET()


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_agents_join_split_like_local_panes():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.request_queue_size = 32
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cdp_port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-split-remote-chrome-")
    proc = subprocess.Popen(
        [
            CHROMIUM,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_dir}",
            "--window-size=1280,820",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    ws_url = None
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
                page = next((t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.15)
    assert ws_url, "headless chromium did not expose a CDP target"
    cdp = _CDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        cdp.call("Page.navigate", url=f"{base}/cockpit.html?peer_preview=1")
        deadline = time.time() + 15
        while time.time() < deadline:
            if cdp.eval("document.readyState === 'complete' && Boolean(window.OC && window.OrreryPeerFixture && window.OrreryPeerFixture.visibleSnapshot())"):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("cockpit did not finish loading the synthetic peer snapshot")

        state = cdp.eval(
            """
            (async () => {
              const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
              window.__sent = [];
              window.send = message => { window.__sent.push(message); return true; };
              for (const name of ['LocalOne', 'LocalTwo']) {
                ensureSessionGroup(name);
                attachedSessions.add(name);
              }
              createPane('LocalOne', {paneId: '%1', width: 80, height: 24, active: true});
              createPane('LocalTwo', {paneId: '%2', width: 80, height: 24, active: true});
              const snapshot = OrreryPeerFixture.visibleSnapshot();
              const machine = snapshot.machines.find(item => !item.isLocal && item.shareable !== false);
              const remote = snapshot.agents.filter(item => item.machine_slug === machine.slug).slice(0, 2);
              const remoteKeys = remote.map(agent => agent.name + '@' + machine.slug);
              for (const agent of remote) OC.peer.openRemoteAgentTab(agent, machine);
              await wait(120);
              conversationView.close();
              await wait(60);

              const snapshotOf = () => ({
                split: [...splitSessions],
                visible: splitVisible,
                focused: focusedSplitSession,
                activeRemote: activeRemoteSession,
                chip: document.getElementById('splitChip').textContent,
                cells: [...document.querySelectorAll('.split-cell')].map(cell => {
                  const host = cell.querySelector(':scope > .termhost.on, :scope > .remote-termhost.on');
                  const rect = host ? host.getBoundingClientRect() : null;
                  return {
                    session: cell.dataset.session,
                    host: host ? (host.classList.contains('remote-termhost') ? 'remote' : 'local') : null,
                    w: rect ? Math.round(rect.width) : 0,
                    h: rect ? Math.round(rect.height) : 0,
                    focused: cell.classList.contains('focused'),
                  };
                }),
              });
              const reset = () => {
                replaceSplitSessions([]);
                splitVisible = false;
                focusedSplitSession = null;
                renderStage();
              };
              const modClick = session => {
                sessionGroups.get(session).label.dispatchEvent(
                  new MouseEvent('click', {bubbles: true, cancelable: true, ctrlKey: true}));
              };
              reset();
              const machineToggle = document.querySelector(`[data-peer-machine-toggle="${machine.id}"]`);
              if (machineToggle && machineToggle.getAttribute('aria-expanded') !== 'true') machineToggle.click();
              await wait(120);
              const firstRow = document.querySelector(`[data-peer-remote="1"][data-peer-party-key="${remote[0].party_key}"]`);
              if (firstRow) {
                firstRow.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true, ctrlKey: true}));
                await wait(100);
              }
              const rowOpen = snapshotOf();

              const cases = {};
              for (const [name, first, second] of [
                ['local-local', 'LocalOne', 'LocalTwo'],
                ['local-remote', 'LocalTwo', remoteKeys[0]],
                ['remote-remote', remoteKeys[0], remoteKeys[1]],
              ]) {
                reset();
                modClick(first);
                modClick(second);
                cases[name] = snapshotOf();
              }
              reset();
              modClick('LocalOne');
              modClick(remoteKeys[0]);
              sessionGroups.get(remoteKeys[0]).label.dispatchEvent(
                new MouseEvent('click', {bubbles: true, cancelable: true}));
              const plainClick = snapshotOf();
              document.getElementById('splitChip').click();
              const restored = snapshotOf();

              reset();
              modClick('LocalOne');
              modClick(remoteKeys[0]);
              document.querySelector('.split-cell[data-session="LocalOne"]').dispatchEvent(
                new MouseEvent('mousedown', {bubbles: true, cancelable: true, button: 0}));
              const selectedLocal = snapshotOf();
              document.querySelector('.split-cell[data-session="' + remoteKeys[0] + '"]').dispatchEvent(
                new MouseEvent('mousedown', {bubbles: true, cancelable: true, button: 0}));
              const selectedRemote = snapshotOf();
              document.querySelector('.split-cell[data-session="' + remoteKeys[0] + '"] .scl-close').click();
              await wait(60);
              const closedRemote = snapshotOf();

              return {cases, rowOpen, card: Boolean(firstRow), keys: {remote: remoteKeys},
                plainClick, restored, selectedLocal, selectedRemote, closedRemote,
                remoteTabs: [...remoteTabs.keys()]};
            })()
            """
        )
        remote_keys = state["keys"]["remote"]
        assert state["card"] is True, state
        assert state["rowOpen"]["split"] == [remote_keys[0]], state
        assert state["rowOpen"]["visible"] is True, state
        assert state["cases"]["local-local"]["split"] == ["LocalOne", "LocalTwo"], state
        assert state["cases"]["local-remote"]["split"] == ["LocalTwo", remote_keys[0]], state
        assert state["cases"]["remote-remote"]["split"] == remote_keys, state
        for name, hosts in [
            ("local-local", ["local", "local"]),
            ("local-remote", ["local", "remote"]),
            ("remote-remote", ["remote", "remote"]),
        ]:
            case = state["cases"][name]
            assert case["visible"] is True, case
            assert case["focused"] == case["split"][-1], case
            assert case["chip"] == "SPLIT 2", case
            assert [cell["host"] for cell in case["cells"]] == hosts, case
            assert all(cell["w"] > 0 and cell["h"] > 0 for cell in case["cells"]), case
            assert all(cell["focused"] == (cell["session"] == case["split"][-1]) for cell in case["cells"]), case

        assert state["plainClick"]["visible"] is False, state
        assert state["plainClick"]["activeRemote"] == remote_keys[0], state
        assert state["plainClick"]["split"] == ["LocalOne", remote_keys[0]], state
        assert state["plainClick"]["chip"] == "SPLIT 2", state
        assert state["restored"]["visible"] is True, state
        assert state["restored"]["split"] == ["LocalOne", remote_keys[0]], state
        assert [cell["host"] for cell in state["restored"]["cells"]] == ["local", "remote"], state
        assert state["selectedLocal"]["focused"] == "LocalOne", state
        assert state["selectedLocal"]["activeRemote"] is None, state
        assert state["selectedRemote"]["focused"] == remote_keys[0], state
        assert state["selectedRemote"]["activeRemote"] == remote_keys[0], state
        assert state["closedRemote"]["split"] == [], state
        assert state["closedRemote"]["visible"] is False, state
        assert remote_keys[0] not in state["remoteTabs"], state
    finally:
        cdp.ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        server.shutdown()
        server.server_close()
        shutil.rmtree(user_dir, ignore_errors=True)
