"""Browser tests for the subtle 1-line Cockpit startup loading status."""
from __future__ import annotations

import asyncio
import json
import os
import re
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
COCKPIT_HTML = BRIDGE / "cockpit.html"

NODE = shutil.which("node")
CHROMIUM = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _MiniCDP:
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
        res = self.call(
            "Runtime.evaluate",
            expression=expression,
            awaitPromise=True,
            returnByValue=True,
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self):
        self.ws.close()


def _start_delayed_cockpit_server(
    *,
    ws_delay: float,
    agents_delay: float,
    sessions: list[dict],
    agents: list[dict],
):
    from aiohttp import WSMsgType, web

    ready_event = threading.Event()
    loop_holder: dict = {}
    counts = {"ws": 0, "agents": 0}

    def server_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop

        async def handle_ws(request: web.Request) -> web.WebSocketResponse:
            counts["ws"] += 1
            ws = web.WebSocketResponse(heartbeat=30)
            await ws.prepare(request)
            if ws_delay > 0:
                await asyncio.sleep(ws_delay)
            await ws.send_json({"type": "sessions", "sessions": sessions})
            async for msg in ws:
                if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR):
                    break
            return ws

        async def handle_agents(_request: web.Request) -> web.Response:
            counts["agents"] += 1
            if counts["agents"] == 1 and agents_delay > 0:
                await asyncio.sleep(agents_delay)
            return web.json_response({"agents": agents})

        async def handle_graph(_request: web.Request) -> web.Response:
            return web.json_response({"nodes": [], "links": [], "spawn": []})

        async def handle_messages(_request: web.Request) -> web.Response:
            return web.json_response({"ok": True, "messages": [], "now": 1})

        async def handle_prefs(_request: web.Request) -> web.Response:
            return web.json_response({"ok": True, "prefs": {}})

        async def handle_platform(_request: web.Request) -> web.Response:
            return web.json_response({"platform": "linux", "home_dir": "/tmp/home"})

        async def handle_usage(_request: web.Request) -> web.Response:
            return web.json_response({"providers": []})

        async def handle_peer_snapshot(_request: web.Request) -> web.Response:
            return web.json_response({"configured": False, "machines": [], "agents": []})

        async def handle_peer_style(_request: web.Request) -> web.Response:
            return web.json_response({"configured": False})

        async def handle_mail_health(_request: web.Request) -> web.Response:
            return web.json_response({"stuck_recipients": []})

        async def handle_static_stub(request: web.Request) -> web.Response:
            name = request.match_info.get("name", "")
            if name.endswith(".css"):
                return web.Response(text="", content_type="text/css")
            if name.endswith(".js"):
                return web.Response(text="", content_type="application/javascript")
            return web.Response(status=404)

        async def handle_cockpit_assets(request: web.Request) -> web.Response:
            rel = request.match_info.get("tail", "")
            target = (BRIDGE / "assets" / rel).resolve()
            if not target.is_file() or not str(target).startswith(str((BRIDGE / "assets").resolve())):
                return web.Response(status=404)
            return web.FileResponse(target)

        async def handle_portrait(_request: web.Request) -> web.Response:
            return web.Response(status=404)

        async def start():
            app = web.Application()
            app.router.add_get("/ws", handle_ws)
            app.router.add_get("/telemetry/agents", handle_agents)
            app.router.add_get("/telemetry/graph", handle_graph)
            app.router.add_get("/telemetry/messages", handle_messages)
            app.router.add_get("/telemetry/prefs", handle_prefs)
            app.router.add_put("/telemetry/prefs", handle_prefs)
            app.router.add_get("/telemetry/platform", handle_platform)
            app.router.add_get("/telemetry/usage", handle_usage)
            app.router.add_get("/telemetry/peer-snapshot", handle_peer_snapshot)
            app.router.add_get("/telemetry/peer-style", handle_peer_style)
            app.router.add_get("/telemetry/portrait", handle_portrait)
            app.router.add_get("/telemetry/static/{name:.*}", handle_static_stub)
            app.router.add_get("/api/mail-watcher-health", handle_mail_health)
            app.router.add_get("/cockpit-assets/{tail:.*}", handle_cockpit_assets)
            app.router.add_static("/", BRIDGE, show_index=False)

            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            loop_holder["port"] = site._server.sockets[0].getsockname()[1]
            loop_holder["runner"] = runner
            ready_event.set()

        loop.run_until_complete(start())
        try:
            loop.run_forever()
        finally:
            loop.run_until_complete(loop_holder["runner"].cleanup())
            loop.close()

    thread = threading.Thread(target=server_thread, daemon=True)
    thread.start()
    assert ready_event.wait(timeout=10)
    return loop_holder, thread, counts


def _launch_chromium():
    cdp_port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-startup-loading-")
    proc = subprocess.Popen(
        [
            CHROMIUM,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--password-store=basic",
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
                page = next(
                    (item for item in targets if item.get("type") == "page" and item.get("webSocketDebuggerUrl")),
                    None,
                )
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.1)
    if not ws_url:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(user_dir, ignore_errors=True)
        raise AssertionError("Chromium CDP endpoint did not become ready")
    cdp = _MiniCDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    return proc, user_dir, cdp


def _read_startup_snapshot(cdp: _MiniCDP) -> dict:
    return cdp.eval(
        """(() => {
          const el = document.getElementById('startupLoadingStatus');
          const tabsEmptyEl = typeof tabsEmpty !== 'undefined' ? tabsEmpty : null;
          const tabs = document.getElementById('tabs');
          const rect = el ? el.getBoundingClientRect() : null;
          const style = el ? getComputedStyle(el) : null;
          const emptyStyle = tabsEmptyEl ? getComputedStyle(tabsEmptyEl) : null;
          return {
            exists: Boolean(el),
            hidden: el ? el.hidden : null,
            text: el ? el.textContent : '',
            display: style ? style.display : '',
            height: rect ? rect.height : 0,
            tabsLoadingClass: Boolean(tabs && tabs.classList.contains('is-startup-loading')),
            tabsEmptyText: tabsEmptyEl ? tabsEmptyEl.textContent : '',
            tabsEmptyDisplay: emptyStyle ? emptyStyle.display : '',
            rosterCount: document.querySelectorAll('#roster .agent').length,
            hasAlpha: Boolean(document.querySelector('#roster .agent[data-agent="Alpha"]')),
            done: typeof startupLoadingState !== 'undefined' ? startupLoadingState.done : null,
            hasTimer: typeof startupLoadingState !== 'undefined' ? startupLoadingState.timer !== null : null,
          };
        })()"""
    )


def test_cockpit_html_inline_scripts_syntax():
    if not NODE:
        pytest.skip("node is not installed")
    html = COCKPIT_HTML.read_text(encoding="utf-8")
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.DOTALL)
    assert scripts, "expected inline scripts in cockpit.html"
    for idx, script in enumerate(scripts):
        proc = subprocess.run(
            [NODE, "--check", "-"],
            input=script,
            text=True,
            capture_output=True,
            timeout=15,
        )
        assert proc.returncode == 0, f"inline script #{idx} syntax error: {proc.stderr}"


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_startup_loading_ticks_advances_stages_and_clears_when_ready():
    agents = [
        {
            "name": "Alpha",
            "task": "Startup fixture task",
            "running": True,
            "category": "agent",
            "provider": "anthropic",
            "model": "fixture-model",
            "ctx_window": "200k",
            "ctx_used": 14,
            "act_state": "work",
            "live": "step 1",
        }
    ]
    sessions = [{"name": "Alpha", "attached": 0, "windows": 1}]
    loop_holder, server_thread, counts = _start_delayed_cockpit_server(
        ws_delay=1.2,
        agents_delay=2.4,
        sessions=sessions,
        agents=agents,
    )
    proc = user_dir = cdp = None
    try:
        proc, user_dir, cdp = _launch_chromium()
        base_url = f"http://127.0.0.1:{loop_holder['port']}"
        cdp.call(
            "Page.addScriptToEvaluateOnNewDocument",
            source="localStorage.clear();localStorage.setItem('oc-term-conversation-enabled','0');",
        )
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")

        seen_texts: list[str] = []
        seen_backend_stage = False
        seen_agents_stage = False
        seen_seconds: list[int] = []
        ready_snapshot = None

        deadline = time.time() + 15
        while time.time() < deadline:
            snap = _read_startup_snapshot(cdp)
            if snap["exists"] and not snap["hidden"] and snap["text"]:
                text = snap["text"]
                if not seen_texts or seen_texts[-1] != text:
                    seen_texts.append(text)
                assert snap["tabsLoadingClass"] is True
                assert snap["tabsEmptyDisplay"] == "none"
                assert 0 < snap["height"] < 36, f"loading status should stay 1-line, got height={snap['height']}"
                match = re.search(r"(\d+)s$", text)
                assert match, f"expected elapsed seconds suffix, got {text!r}"
                sec = int(match.group(1))
                if not seen_seconds or seen_seconds[-1] != sec:
                    seen_seconds.append(sec)
                if text.startswith(("Connecting to backend…", "Loading sessions…")):
                    seen_backend_stage = True
                if text.startswith("Loading agents…"):
                    seen_agents_stage = True
            if snap["done"] is True and snap["hasAlpha"]:
                ready_snapshot = snap
                break
            time.sleep(0.15)

        assert ready_snapshot is not None, f"Cockpit did not finish loading: seen={seen_texts!r}"
        assert seen_backend_stage, f"Expected backend stage before sessions arrived: {seen_texts!r}"
        assert seen_agents_stage, f"Expected Loading agents stage while agents were delayed: {seen_texts!r}"
        assert len(seen_seconds) >= 2 and seen_seconds[-1] > seen_seconds[0], (
            f"Expected elapsed seconds to tick upward while waiting: {seen_seconds!r} ({seen_texts!r})"
        )

        # Loading line cleared and timer stopped; existing empty tabstrip state restored.
        assert ready_snapshot["hidden"] is True
        assert ready_snapshot["text"] == ""
        assert ready_snapshot["display"] == "none"
        assert ready_snapshot["tabsLoadingClass"] is False
        assert ready_snapshot["hasTimer"] is False
        assert ready_snapshot["tabsEmptyText"] == "waiting for sessions…"
        assert ready_snapshot["tabsEmptyDisplay"] == "block"

        # Subsequent polls must not flash the loading status back.
        polls_before = counts["agents"]
        cdp.eval("pollAgents()")
        poll_deadline = time.time() + 5
        while time.time() < poll_deadline:
            if counts["agents"] > polls_before:
                break
            time.sleep(0.05)
        assert counts["agents"] > polls_before
        after_poll = _read_startup_snapshot(cdp)
        assert after_poll["done"] is True
        assert after_poll["hidden"] is True
        assert after_poll["text"] == ""
        assert after_poll["hasTimer"] is False
        assert after_poll["hasAlpha"] is True
    finally:
        if cdp is not None:
            cdp.close()
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        loop_holder["loop"].call_soon_threadsafe(loop_holder["loop"].stop)
        server_thread.join(timeout=5)
        if user_dir is not None:
            shutil.rmtree(user_dir, ignore_errors=True)


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_startup_loading_clears_with_zero_sessions_and_zero_agents():
    loop_holder, server_thread, _counts = _start_delayed_cockpit_server(
        ws_delay=2.2,
        agents_delay=2.2,
        sessions=[],
        agents=[],
    )
    proc = user_dir = cdp = None
    try:
        proc, user_dir, cdp = _launch_chromium()
        base_url = f"http://127.0.0.1:{loop_holder['port']}"
        cdp.call(
            "Page.addScriptToEvaluateOnNewDocument",
            source="localStorage.clear();localStorage.setItem('oc-term-conversation-enabled','0');",
        )
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")

        seen_seconds: list[int] = []
        ready_snapshot = None
        deadline = time.time() + 15
        while time.time() < deadline:
            snap = _read_startup_snapshot(cdp)
            if snap["exists"] and not snap["hidden"] and snap["text"]:
                match = re.search(r"(\d+)s$", snap["text"])
                assert match, f"expected elapsed seconds suffix, got {snap['text']!r}"
                sec = int(match.group(1))
                if not seen_seconds or seen_seconds[-1] != sec:
                    seen_seconds.append(sec)
            if snap["done"] is True:
                ready_snapshot = snap
                break
            time.sleep(0.15)

        assert ready_snapshot is not None
        assert len(seen_seconds) >= 2 and seen_seconds[-1] > seen_seconds[0], seen_seconds
        assert ready_snapshot["hidden"] is True
        assert ready_snapshot["text"] == ""
        assert ready_snapshot["hasTimer"] is False
        assert ready_snapshot["rosterCount"] == 0
        assert ready_snapshot["tabsEmptyText"] == "waiting for sessions…"
        assert ready_snapshot["tabsEmptyDisplay"] == "block"
    finally:
        if cdp is not None:
            cdp.close()
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        loop_holder["loop"].call_soon_threadsafe(loop_holder["loop"].stop)
        server_thread.join(timeout=5)
        if user_dir is not None:
            shutil.rmtree(user_dir, ignore_errors=True)
