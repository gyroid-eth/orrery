"""New agent must not blank the existing roster while it launches.

The dashboard can answer a live roster poll with rows it did not observe this
pass (`running: null`, `observation.state: "unknown"`) or with a truncated /
empty transition while the spawn is still launching. Those answers say
"unknown", not "ended": the Cockpit keeps its last verified row until a pass
actually observes the agent, while a completed launch makes the next ordinary
poll authoritative again.

Run from bridge/: ``python -m pytest tests/test_roster_spawn_keeps_rows.py``.
The page test launches its own headless Chromium; no real agent or tmux server
is involved.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
CHROMIUM = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)

ALPHA = {"name": "Alpha", "provider": "anthropic", "model": "fixture-model",
         "category": "agent", "running": True, "act_state": "work",
         "task": "Existing work", "live": "step 1", "ctx_window": "200k",
         "ctx_used": 12, "last_active": 1}
BETA = {"name": "Beta", "provider": "anthropic", "model": "fixture-model",
        "category": "agent", "running": True, "act_state": "work",
        "task": "Spawned work", "live": "step 1", "ctx_window": "200k",
        "ctx_used": 1, "last_active": 2}
CATALOG = {
    "schema": 1,
    "providers": [{
        "id": "claude",
        "label": "Claude",
        "program": "claude-code",
        "locality": "cloud",
        "models": [{"id": "fixture-model", "label": "Fixture", "default": True}],
        "harnesses": [{"id": "claude-code", "label": "Claude Code", "available": True, "default": True}],
    }],
    "naming": {"scientists": [], "adjectives": [], "taken": []},
    "dirs": [],
}
SUBMIT_SPAWN = """(async()=>{
  document.getElementById('newAgentBtn').click();
  await loadSpawnCatalog();
  spawnTask.value='Fixture spawn task';
  spawnTask.dispatchEvent(new Event('input'));
  if(spawnSubmit.disabled)throw new Error(spawnStatus.textContent||'Spawn form disabled');
  spawnSubmit.click();
})()"""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _CDP:
    def __init__(self, ws_url: str):
        import websockets.sync.client as ws_sync

        self.ws = ws_sync.connect(ws_url, max_size=16 * 1024 * 1024)
        self.seq = 0

    def call(self, method: str, **params):
        self.seq += 1
        request_id = self.seq
        self.ws.send(json.dumps({"id": request_id, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv(timeout=20))
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(f"CDP {method} failed: {message['error']}")
                return message.get("result", {})

    def eval(self, expression: str):
        result = self.call("Runtime.evaluate", expression=expression,
                           awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in result:
            raise RuntimeError(f"JS exception: {result['exceptionDetails']}")
        return result.get("result", {}).get("value")

    def close(self):
        self.ws.close()


def _start_page(state: dict):
    from aiohttp import WSMsgType, web

    ready = threading.Event()
    holder: dict = {}

    async def handle_ws(request):
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        await ws.send_json({"type": "sessions", "sessions": []})
        async for message in ws:
            if message.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR):
                break
        return ws

    def live_rows():
        rows = [ALPHA]
        if state["ready"] and time.monotonic() >= state.get("beta_visible_after", 0.0):
            rows.append(BETA)
        return rows

    async def agents(_request):
        if state.get("alpha_retired"):
            return web.json_response({"scope": "live", "retired": ["Alpha"],
                                      "agents": [BETA]})
        if state["launching"] and state["mode"] == "unobserved":
            # Telemetry's display-only unobserved marker: the agent still
            # exists, this pass simply did not observe it.
            return web.json_response({
                "scope": "live", "retired": [], "observation_truncated": True,
                "agents": [{"name": "Alpha", "category": "unknown", "running": None,
                            "observation": {"state": "unknown", "reason": "unobserved"}}],
            })
        if state["launching"] and state["mode"] == "empty":
            return web.json_response({"scope": "live", "retired": [],
                                      "observation_truncated": True, "agents": []})
        return web.json_response({"scope": "live", "retired": [], "agents": live_rows()})

    async def spawn(request):
        state["launching"] = True
        state["launch_started"] = time.monotonic()
        state["spawn_posts"] += 1
        return web.json_response({
            "ok": True, "pending": True, "child_name": "Beta", "tmux_session": "Beta",
            "verdict_deadline_seconds": 20, "provider": "claude", "model": "fixture-model",
        })

    async def spawn_status(_request):
        if (state["launching"] and state.get("allow_ready", True)
                and time.monotonic() - state["launch_started"] >= 2.0):
            state["launching"] = False
            state["ready"] = True
        if state["ready"]:
            return web.json_response({"ok": True, "state": "ready", "name": "Beta"})
        return web.json_response({"ok": True, "state": "launching", "phase": "startup",
                                  "name": "Beta"})

    async def empty_json(_request):
        return web.json_response({})

    async def graph(_request):
        return web.json_response({"nodes": [], "links": [], "spawn": []})

    async def messages(_request):
        return web.json_response({"ok": True, "messages": [], "now": 1})

    async def prefs(_request):
        return web.json_response({"ok": True, "prefs": {}})

    async def platform(_request):
        return web.json_response({"platform": "linux", "home_dir": "/fixture/home"})

    async def usage(_request):
        return web.json_response({"providers": []})

    async def peer_snapshot(_request):
        return web.json_response({"configured": False, "machines": [], "agents": []})

    async def peer_style(_request):
        return web.json_response({"configured": False})

    async def health(_request):
        return web.json_response({"stuck_recipients": [], "backend": "ok"})

    async def version(_request):
        return web.json_response({"name": "orrery-telemetry", "version": "fixture",
                                  "api": 72, "runtime_mode": "legacy",
                                  "capabilities": {}})

    async def portrait(_request):
        return web.Response(status=404)

    async def catalog(_request):
        return web.json_response(CATALOG)

    async def start():
        app = web.Application()
        app.router.add_get("/ws", handle_ws)
        app.router.add_get("/telemetry/agents", agents)
        app.router.add_post("/telemetry/spawn", spawn)
        app.router.add_get("/telemetry/spawn-status", spawn_status)
        app.router.add_get("/telemetry/spawn-catalog", catalog)
        app.router.add_get("/telemetry/graph", graph)
        app.router.add_get("/telemetry/messages", messages)
        app.router.add_get("/telemetry/prefs", prefs)
        app.router.add_put("/telemetry/prefs", prefs)
        app.router.add_get("/telemetry/platform", platform)
        app.router.add_get("/telemetry/usage", usage)
        app.router.add_get("/telemetry/peer-snapshot", peer_snapshot)
        app.router.add_get("/telemetry/peer-style", peer_style)
        app.router.add_get("/telemetry/version", version)
        app.router.add_get("/telemetry/health", health)
        app.router.add_get("/telemetry/portrait", portrait)
        app.router.add_get("/api/mail-watcher-health", health)
        app.router.add_get("/api/version", version)
        app.router.add_route("GET", "/telemetry/{tail:.*}", empty_json)
        app.router.add_static("/", BRIDGE, show_index=False)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        holder["port"] = site._server.sockets[0].getsockname()[1]
        holder["runner"] = runner
        ready.set()

    def thread_main():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(start())
        try:
            loop.run_forever()
        finally:
            loop.run_until_complete(holder["runner"].cleanup())
            loop.close()

    thread = threading.Thread(target=thread_main, daemon=True)
    thread.start()
    assert ready.wait(timeout=10)
    return holder, thread


def _launch_chromium():
    cdp_port = _free_port()
    profile = tempfile.mkdtemp(prefix="orrery-roster-spawn-")
    process = subprocess.Popen(
        [CHROMIUM, "--headless=new", "--disable-gpu", "--no-sandbox", "--use-mock-keychain",
         "--password-store=basic", f"--remote-debugging-port={cdp_port}",
         f"--user-data-dir={profile}", "--window-size=1280,820", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    ws_url = None
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1) as response:
                targets = json.loads(response.read().decode("utf-8"))
                page = next((item for item in targets if item.get("type") == "page"
                             and item.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.1)
    if not ws_url:
        process.terminate()
        shutil.rmtree(profile, ignore_errors=True)
        raise AssertionError("Chromium CDP endpoint did not become ready")
    cdp = _CDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    cdp.call("Emulation.setFocusEmulationEnabled", enabled=True)
    cdp.call("Network.enable")
    cdp.call("Network.setBlockedURLs", urls=["*/telemetry/usage*"])
    return process, profile, cdp


def _wait(cdp: _CDP, expression: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cdp.eval(expression):
            return True
        time.sleep(0.1)
    return False


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
@pytest.mark.parametrize("mode", ["unobserved", "empty"])
def test_existing_rows_survive_a_spawn_transition(mode):
    state = {"mode": mode, "launching": False, "ready": False,
             "launch_started": 0.0, "spawn_posts": 0, "allow_ready": False}
    holder, _thread = _start_page(state)
    process = profile = cdp = None
    try:
        process, profile, cdp = _launch_chromium()
        base_url = f"http://127.0.0.1:{holder['port']}"
        cdp.call("Page.addScriptToEvaluateOnNewDocument",
                 source="localStorage.clear();localStorage.setItem('oc-term-conversation-enabled','0');")
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        assert _wait(cdp, "Boolean(document.querySelector('#roster [data-agent=\"Alpha\"]'))", timeout=45)
        assert _wait(cdp, "typeof openSpawnModal==='function'&&typeof pollAgents==='function'")

        cdp.eval("""(()=>{
          window.__alphaMissing=false;
          window.__sampler=setInterval(()=>{
            if(!document.querySelector('#roster [data-agent="Alpha"]'))window.__alphaMissing=true;
          },20);
        })()""")
        cdp.eval(SUBMIT_SPAWN)
        assert _wait(cdp, "Boolean(document.querySelector('#pendingSpawnRows .spawn-pending'))")
        cdp.eval("pollAgents()")
        assert cdp.eval("Boolean(document.querySelector('#roster [data-agent=\"Alpha\"]'))")
        assert state["spawn_posts"] == 1

        state["allow_ready"] = True
        assert _wait(cdp, "Boolean(document.querySelector('#roster [data-agent=\"Beta\"]'))", timeout=20)
        missing = cdp.eval("clearInterval(window.__sampler);window.__alphaMissing")
        assert missing is False, "Alpha vanished while the child was starting"
        assert cdp.eval("Boolean(document.querySelector('#roster [data-agent=\"Alpha\"]'))")
        # Once the launch settled, an ordinary completed answer owns the list:
        # a retired agent leaves instead of being carried forever.
        state["alpha_retired"] = True
        cdp.eval("pollAgents()")
        assert _wait(cdp, "!document.querySelector('#roster [data-agent=\"Alpha\"]')")
        assert cdp.eval("Boolean(document.querySelector('#roster [data-agent=\"Beta\"]'))")
    finally:
        if cdp is not None:
            cdp.close()
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        if profile:
            shutil.rmtree(profile, ignore_errors=True)


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_spawned_child_never_vanishes_between_pending_row_and_tile():
    """The pending "Starting…" row must cover the gap until the child's real
    tile lands. On a slow roster the launch flips ready before the child shows
    up in the live answer; the child must not vanish from the rail in between
    (regression: the pending row was removed at launch-ready)."""
    state = {"mode": "complete", "launching": False, "ready": False,
             "launch_started": 0.0, "spawn_posts": 0, "allow_ready": False,
             "beta_visible_after": float("inf")}
    holder, _thread = _start_page(state)
    process = profile = cdp = None
    try:
        process, profile, cdp = _launch_chromium()
        base_url = f"http://127.0.0.1:{holder['port']}"
        cdp.call("Page.addScriptToEvaluateOnNewDocument",
                 source="localStorage.clear();localStorage.setItem('oc-term-conversation-enabled','0');")
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        assert _wait(cdp, "Boolean(document.querySelector('#roster [data-agent=\"Alpha\"]'))", timeout=45)
        assert _wait(cdp, "typeof openSpawnModal==='function'&&typeof pollAgents==='function'")

        # A child is "present" while either its pending row or its real tile is
        # in the rail. Record the longest window where it is absent, counting
        # only after it first appears (the pending row).
        cdp.eval("""(()=>{
          window.__betaGapMs=0;window.__betaOpenGap=null;window.__betaFirstSeen=null;
          window.__betaSampler=setInterval(()=>{
            const t=performance.now();
            const real=document.querySelector('#roster [data-agent="Beta"]');
            const pend=document.querySelector('#pendingSpawnRows [data-spawn-name="Beta"]:not([hidden])');
            const visible=Boolean(real||pend);
            if(visible){
              if(window.__betaFirstSeen===null)window.__betaFirstSeen=t;
              if(window.__betaOpenGap!==null){
                window.__betaGapMs=Math.max(window.__betaGapMs,t-window.__betaOpenGap);
                window.__betaOpenGap=null;
              }
            }else if(window.__betaFirstSeen!==null&&window.__betaOpenGap===null){
              window.__betaOpenGap=t;
            }
          },25);
        })()""")

        cdp.eval(SUBMIT_SPAWN)
        assert _wait(cdp, "window.__betaFirstSeen !== null")
        state["allow_ready"] = True
        assert _wait(cdp, "toastEl.textContent.includes('Beta is ready')")
        # Delay the roster after the browser has processed the launch verdict.
        state["beta_visible_after"] = time.monotonic() + 2.0
        assert _wait(cdp, "Boolean(document.querySelector('#roster [data-agent=\"Beta\"]'))", timeout=20)
        gap = cdp.eval("""(()=>{
          clearInterval(window.__betaSampler);
          const t=performance.now();
          if(window.__betaOpenGap!==null)
            window.__betaGapMs=Math.max(window.__betaGapMs,t-window.__betaOpenGap);
          return Math.round(window.__betaGapMs);
        })()""")
        assert state["spawn_posts"] == 1
        assert gap == 0, f"Beta vanished from the roster for {gap} ms between its pending row and its tile"
        assert cdp.eval("!document.querySelector('#pendingSpawnRows [data-spawn-name=\"Beta\"]')")
    finally:
        if cdp is not None:
            cdp.close()
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        if profile:
            shutil.rmtree(profile, ignore_errors=True)
