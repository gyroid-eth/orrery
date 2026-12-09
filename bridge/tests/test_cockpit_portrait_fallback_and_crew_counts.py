"""Real-page Chromium tests for remote portrait fallbacks and multi-machine crew counts."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import patch

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
REPO = BRIDGE.parent
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools.browser_startup import chrome_command, chrome_page, find_chrome

CHROMIUM = find_chrome()


def _tiny_png(rgba: tuple[int, int, int, int] = (90, 180, 220, 255)) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    raw = b"\x00" + bytes(rgba)
    idat = zlib.compress(raw)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _load_real_network_core_js() -> str | None:
    env_path = os.environ.get("ORRERY_TELEMETRY_NETWORK_CORE")
    if env_path:
        p = Path(env_path)
        if p.is_file():
            text = p.read_text(encoding="utf-8")
            if "summarizeAgentCounts" in text:
                return text

    candidates: list[Path] = []
    for parent in REPO.parents:
        candidates.append(parent / "orrery-telemetry")

    git_bin = shutil.which("git")
    if git_bin:
        res = subprocess.run(
            [git_bin, "-C", str(REPO), "rev-parse", "--git-common-dir"],
            text=True,
            capture_output=True,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            common_git = Path(res.stdout.strip())
            if not common_git.is_absolute():
                common_git = (REPO / common_git).resolve()
            candidates.insert(0, common_git.parent.parent / "orrery-telemetry")

    seen: set[Path] = set()
    for tel_dir in candidates:
        tel_dir = tel_dir.resolve()
        if tel_dir in seen or not tel_dir.is_dir():
            continue
        seen.add(tel_dir)
        core_path = tel_dir / "dashboard" / "network_core.js"
        if core_path.is_file():
            text = core_path.read_text(encoding="utf-8")
            if "summarizeAgentCounts" in text:
                return text
        if git_bin:
            for ref in ("live/multi-machine", "HEAD"):
                res = subprocess.run(
                    [git_bin, "-C", str(tel_dir), "show", f"{ref}:dashboard/network_core.js"],
                    text=True,
                    capture_output=True,
                    timeout=5,
                )
                if res.returncode == 0 and "summarizeAgentCounts" in res.stdout:
                    return res.stdout
    return None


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


@contextlib.contextmanager
def _launch_chromium(user_dir: str, *, window_size="1280,860"):
    command = chrome_command(CHROMIUM, user_dir, 0, window_size=window_size)
    with chrome_page(command, user_dir, 0) as page:
        cdp = _MiniCDP(page["webSocketDebuggerUrl"])
        try:
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            yield cdp
        finally:
            cdp.close()


async def _fixture_websocket(request):
    # These tests exercise the live Cockpit and fake Telemetry, not the
    # terminal bridge. Keep the startup session-list handshake isolated.
    from aiohttp import web
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    await ws.send_json({"type": "sessions", "sessions": []})
    async for _ in ws:
        pass
    return ws


def _fixture_cockpit_app(
    tmp_path, monkeypatch, dashboard_url, *, local_portrait_fn=None, mail_recent_fn=None,
):
    from aiohttp import ClientSession

    # Backend import reads user config and captures paths in default arguments.
    # Load a private module so these paths and caches belong to this test.
    env = {
        "HOME": str(tmp_path),
        "AGENTSTACK_HOME": str(tmp_path / "agentstack"),
        "AGENTSTACK_RUNTIME_MODE": "legacy",
        "ORRERY_PREFS_PATH": str(tmp_path / "prefs.json"),
        "ORRERY_MAIL_DB": str(tmp_path / "no-mail.sqlite3"),
    }
    spec = spec_from_file_location("_cockpit_fixture_backend", BRIDGE / "orrery_backend.py")
    backend = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, backend)
    with patch.dict(os.environ, env, clear=True):
        spec.loader.exec_module(backend)
        tmux = backend.LegacyTargetBoundary(str(tmp_path / "no-tmux"))

    for name in ("HOME", "AGENTSTACK_HOME", "AGENTSTACK_RUNTIME_MODE"):
        monkeypatch.setenv(name, env[name])
    for name in ("ORRERY_MOBILE_HELPER", "ORRERY_PROTECTED_ROOTS_HELPER"):
        monkeypatch.delenv(name, raising=False)

    backend.DASHBOARD_URL = dashboard_url
    backend.TELEMETRY_STATIC_TIMEOUT = 15.0
    backend.websocket_handler = _fixture_websocket
    backend.list_tmux_sessions = lambda _tmux: []
    backend.pane_has_pending_user_question = lambda *_args: False
    if mail_recent_fn is not None:
        backend.serve_mail_recent = mail_recent_fn
    if local_portrait_fn is not None:
        backend.serve_portrait = local_portrait_fn

    app = backend.create_app(tmux)
    app.cleanup_ctx.clear()
    session = app[backend.HTTP_SESSION_KEY] = ClientSession()
    return app, session


def _start_cockpit_servers(
    tmp_path: Path,
    monkeypatch,
    *,
    local_agents_fn,
    peer_snapshot_fn,
    network_core_js: str,
    network_node_js: str | None = None,
    network_graph_css: str = "/* css */\n",
    relay_portrait_fn=None,
    local_portrait_fn=None,
    mail_recent_fn=None,
):
    from aiohttp import web

    if network_node_js is None:
        network_node_js = (
            "window.OrreryNetworkNode = {\n"
            "  render(name, g) {\n"
            "    const grp = document.createElementNS('http://www.w3.org/2000/svg', 'g');\n"
            "    grp.setAttribute('class', g.actState === 'work' ? 'node run act-work' : 'node run');\n"
            "    const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');\n"
            "    ring.setAttribute('class', 'ring'); ring.setAttribute('cx', '0'); ring.setAttribute('cy', '0'); ring.setAttribute('r', '13');\n"
            "    const pimg = document.createElementNS('http://www.w3.org/2000/svg', 'image');\n"
            "    pimg.setAttribute('class', 'pimg'); pimg.setAttribute('x', '-11'); pimg.setAttribute('y', '-11');\n"
            "    pimg.setAttribute('width', '22'); pimg.setAttribute('height', '22');\n"
            "    pimg.setAttribute('href', g.avatar || '');\n"
            "    grp.append(ring, pimg);\n"
            "    return grp;\n"
            "  },\n"
            "};\n"
        )

    ready_event = threading.Event()
    loop_holder: dict = {}

    def server_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop

        async def start():
            async def dash_agents(_r):
                return web.json_response({"ok": True, "agents": local_agents_fn()})

            async def dash_peer_snapshot(_r):
                status, payload = peer_snapshot_fn()
                return web.json_response(payload, status=status)

            async def dash_peer_style(_r):
                return web.json_response({"configured": False, "machine": None, "style": None, "auto_style": None})

            async def dash_graph(_r):
                return web.json_response({"nodes": local_agents_fn(), "links": [], "spawn": []})

            async def dash_messages(_r):
                return web.json_response({"messages": []})

            async def dash_annotations(_r):
                return web.json_response({"annotations": {}})

            async def dash_version(_r):
                return web.json_response({"ok": True, "api": 36})

            async def dash_css(_r):
                return web.Response(text=network_graph_css, content_type="text/css")

            async def dash_local_makers(_r):
                return web.Response(
                    text="window.OrreryLocalModelMakers = window.OrreryLocalModelMakers || {};\n",
                    content_type="application/javascript",
                )

            async def dash_network_node(_r):
                return web.Response(text=network_node_js, content_type="application/javascript")

            async def dash_network_core(_r):
                return web.Response(text=network_core_js, content_type="application/javascript")

            async def dash_relay_portrait(request):
                if relay_portrait_fn is not None:
                    return await relay_portrait_fn(request)
                return web.json_response({"ok": False, "error": "portrait_unavailable"}, status=404)

            dash_app = web.Application()
            dash_app.router.add_get("/api/agents", dash_agents)
            dash_app.router.add_get("/api/peer-snapshot", dash_peer_snapshot)
            dash_app.router.add_get("/api/peer-style", dash_peer_style)
            dash_app.router.add_get("/api/graph", dash_graph)
            dash_app.router.add_get("/api/messages-since", dash_messages)
            dash_app.router.add_get("/api/annotations", dash_annotations)
            dash_app.router.add_get("/api/version", dash_version)
            dash_app.router.add_get("/network_graph.css", dash_css)
            dash_app.router.add_get("/local_model_makers.js", dash_local_makers)
            dash_app.router.add_get("/network_node.js", dash_network_node)
            dash_app.router.add_get("/network_core.js", dash_network_core)
            dash_app.router.add_get("/api/peer-relay/{machine}/view/portrait", dash_relay_portrait)
            dash_runner = web.AppRunner(dash_app, access_log=None)
            await dash_runner.setup()
            dash_site = web.TCPSite(dash_runner, "127.0.0.1", 0)
            await dash_site.start()
            dash_port = dash_site._server.sockets[0].getsockname()[1]

            backend_app, session = _fixture_cockpit_app(
                tmp_path, monkeypatch, f"http://127.0.0.1:{dash_port}",
                local_portrait_fn=local_portrait_fn, mail_recent_fn=mail_recent_fn,
            )
            backend_runner = web.AppRunner(backend_app, access_log=None)
            await backend_runner.setup()
            backend_site = web.TCPSite(backend_runner, "127.0.0.1", 0)
            await backend_site.start()
            loop_holder["backend_port"] = backend_site._server.sockets[0].getsockname()[1]
            loop_holder["stop"] = (session, backend_runner, dash_runner)
            ready_event.set()

        loop.run_until_complete(start())
        try:
            loop.run_forever()
        finally:
            session, backend_runner, dash_runner = loop_holder["stop"]
            loop.run_until_complete(session.close())
            loop.run_until_complete(backend_runner.cleanup())
            loop.run_until_complete(dash_runner.cleanup())
            loop.close()

    t = threading.Thread(target=server_thread, daemon=True)
    t.start()
    assert ready_event.wait(timeout=10)
    return t, loop_holder


def _stop_cockpit_servers(t: threading.Thread, loop_holder: dict) -> None:
    loop_holder["loop"].call_soon_threadsafe(loop_holder["loop"].stop)
    t.join(timeout=5)


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_portrait_fallback_chain_in_real_chromium(tmp_path, monkeypatch):
    from aiohttp import web

    png_bytes = _tiny_png((80, 175, 225, 255))
    relay_hits: list[tuple[str, dict[str, str]]] = []
    local_hits: list[tuple[str, dict[str, str]]] = []

    local_agents = [
        {"name": "LocalLead", "running": True, "act_state": "work", "program": "codex-cli", "provider": "openai"},
    ]
    peer_snapshot = {
        "configured": True,
        "synthetic": False,
        "machines": [
            {
                "id": "inst-a",
                "mail_instance_id": "inst-a",
                "name": "LocalBox",
                "slug": "local-box",
                "glyph": "\u25C6",
                "color": "#f2b65a",
                "tone_token": "local",
                "isLocal": True,
                "shareable": True,
            },
            {
                "id": "inst-b",
                "mail_instance_id": "inst-b",
                "name": "PeerBox",
                "slug": "peer-box",
                "peer_label": "peer-box",
                "glyph": "\u25B2",
                "color": "#68b6d6",
                "tone_token": "peer-a",
                "isLocal": False,
                "shareable": True,
                "connection": {"state": "connected"},
            },
        ],
        "agents": [
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "LocalLead", "isLocal": True, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "2", "name": "AgentAlpha", "isLocal": False, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "3", "name": "AgentBeta", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "4", "name": "AgentGamma", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
        ],
        "messages": [
            {
                "id": "msg-alpha",
                "delivery_state": "delivered",
                "shareable": True,
                "sender": "AgentAlpha@peer-box",
                "sender_party": {"party": {"v": 1, "mail_instance_id": "inst-b", "agent_id": "2"}, "party_key": "v1:inst-b:2", "name": "AgentAlpha", "qualified_name": "AgentAlpha@peer-box", "machine_slug": "peer-box", "isLocal": False},
                "recipients": [{"name": "LocalLead", "kind": "to", "party": {"v": 1, "mail_instance_id": "inst-a", "agent_id": "1"}, "party_key": "v1:inst-a:1", "isLocal": True}],
                "subject": "Fallback check",
                "thread_id": "thread-alpha",
                "ts": 1765000100,
            },
        ],
    }

    network_core_js = _load_real_network_core_js() or """
    (function(root){
      root.OrreryNetworkCore = {
        defaults: { NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 },
        parameters: [],
        summarizeAgentCounts(){ return { multiMachine: true, totalWorking: 2, totalWaiting: 2, groups: [] }; },
        createDefs(){},
        mergePeerSnapshot(_n, edges, spawn, snap){
          const outNodes = (snap.agents || []).map(a => ({
            name: a.isLocal === false ? a.name + '@peer-box' : a.name,
            displayName: a.name,
            running: a.running !== false,
            actState: a.act_state || 'wait',
            machineId: a.mail_instance_id,
            isRemote: a.isLocal === false,
            party_key: a.party_key,
          }));
          return { active: true, nodes: outNodes, edges: edges.slice(), spawn: spawn.slice() };
        },
        buildElements(svg, gmap, _e, _s, opts){
          const els = { node: new Map(), edge: [], badge: [] };
          for (const [name, g] of gmap) {
            const grp = opts.render(name, g);
            svg.appendChild(grp);
            els.node.set(name, { grp });
          }
          return els;
        },
        step(){ return 0; },
        separateNodes(){ return 0; },
        paint(){},
        fit(){ return { k: 1, vx: 0, vy: 0 }; },
      };
    })(window);
    """

    async def relay_portrait(request):
        name = request.query.get("name", "")
        relay_hits.append((name, dict(request.query)))
        if name == "AgentBeta":
            return web.Response(body=png_bytes, content_type="image/png", headers={"Cache-Control": "no-store"})
        return web.json_response(
            {"ok": False, "error": "portrait_unavailable"},
            status=404,
            headers={"Cache-Control": "public, max-age=3600" if name == "AgentGamma" else "no-store"},
        )

    async def local_portrait(request):
        name = request.query.get("name", "")
        local_hits.append((name, dict(request.query)))
        if name in {"LocalLead", "AgentAlpha", "AgentBeta"}:
            return web.Response(body=png_bytes, content_type="image/png", headers={"Cache-Control": "no-store"})
        return web.json_response(
            {"ok": False, "error": "not_found"},
            status=404,
            headers={"Cache-Control": "public, max-age=3600"},
        )

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=lambda: (200, peer_snapshot),
        network_core_js=network_core_js,
        relay_portrait_fn=relay_portrait,
        local_portrait_fn=local_portrait,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-portrait-fallback-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            ready = cdp.eval(
                "Boolean(window.OC && window.OrreryPeerFixture?.isEnabled?.()"
                " && document.querySelector('[data-peer-machine-group=\"1\"]')"
                " && document.querySelector('#orrery .peer-agent[data-agent=\"AgentAlpha\"]'))"
            )
            if ready:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Cockpit did not finish rendering remote rail and mini-graph")

        # Expand the remote machine group in the left rail so all remote cards are visible and images load.
        cdp.eval(
            """(() => {
              const group = document.querySelector('[data-peer-machine-group="1"]');
              const btn = group?.querySelector('button');
              if (group?.getAttribute('data-peer-open') !== '1' && btn) btn.click();
            })()"""
        )

        # Wait for all left-rail and Focus mini-graph portraits to finish settling.
        def inspect_rail_and_mini():
            return cdp.eval(
                """(() => {
                  const railInfo = name => {
                    const row = [...document.querySelectorAll('.agent.peer-agent')]
                      .find(r => (r.getAttribute('data-peer-party-key') || '').endsWith(':' + (name === 'AgentAlpha' ? '2' : name === 'AgentBeta' ? '3' : '4')));
                    const img = row?.querySelector('.face img');
                    const ini = row?.querySelector('.face .ini');
                    const cs = img ? getComputedStyle(img) : null;
                    const iniCs = ini ? getComputedStyle(ini) : null;
                    return {
                      found: Boolean(row && img),
                      hasSrc: Boolean(img?.hasAttribute('src')),
                      src: img?.getAttribute('src') || '',
                      complete: Boolean(img?.complete),
                      naturalWidth: img?.naturalWidth || 0,
                      hidden: Boolean(img?.hidden),
                      display: cs?.display || '',
                      iniVisible: iniCs ? iniCs.display !== 'none' : false,
                      iniText: ini?.textContent || '',
                      fallbackUsed: img?.getAttribute('data-portrait-fallback-used') || '',
                    };
                  };
                  const miniInfo = name => {
                    const node = document.querySelector('#orrery .orrery-agent[data-agent="' + name + '"], #orrery .node[data-agent="' + name + '"]');
                    const img = node?.querySelector('image');
                    const ini = node?.querySelector('.mini-initial, .planet-initials');
                    const cs = img ? getComputedStyle(img) : null;
                    const iniCs = ini ? getComputedStyle(ini) : null;
                    return {
                      found: Boolean(node && img),
                      hasHref: Boolean(img?.hasAttribute('href') || img?.hasAttribute('xlink:href')),
                      href: img?.getAttribute('href') || '',
                      failed: Boolean(img?.classList.contains('failed')),
                      display: cs?.display || '',
                      iniText: ini?.textContent || '',
                      iniVisible: iniCs ? (iniCs.display !== 'none' && iniCs.visibility !== 'hidden' && iniCs.opacity !== '0') : false,
                      fallbackUsed: img?.getAttribute('data-portrait-fallback-used') || '',
                    };
                  };
                  return {
                    rail: {
                      alpha: railInfo('AgentAlpha'),
                      beta: railInfo('AgentBeta'),
                      gamma: railInfo('AgentGamma'),
                    },
                    mini: {
                      alpha: miniInfo('AgentAlpha'),
                      beta: miniInfo('AgentBeta'),
                      gamma: miniInfo('AgentGamma'),
                    },
                  };
                })()"""
            )

        deadline = time.time() + 10
        focus_state = None
        while time.time() < deadline:
            focus_state = inspect_rail_and_mini()
            ra, rb, rg = focus_state["rail"]["alpha"], focus_state["rail"]["beta"], focus_state["rail"]["gamma"]
            ma, mb, mg = focus_state["mini"]["alpha"], focus_state["mini"]["beta"], focus_state["mini"]["gamma"]
            if (
                ra["naturalWidth"] > 0 and rb["naturalWidth"] > 0 and rg["display"] == "none"
                and "/telemetry/portrait?" in ma["href"]
                and "/telemetry/peer-relay/" in mb["href"]
                and mg["failed"] is True
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Portrait states did not settle in Focus mode: {focus_state}")

        # Verify left-rail assertions.
        ra, rb, rg = focus_state["rail"]["alpha"], focus_state["rail"]["beta"], focus_state["rail"]["gamma"]
        assert ra["src"] == "/telemetry/portrait?v=4&name=AgentAlpha&hi=1"
        assert ra["complete"] and ra["naturalWidth"] > 0
        assert not ra["hidden"] and ra["display"] != "none"
        assert ra["fallbackUsed"] == "1"

        assert rb["src"] == "/telemetry/peer-relay/peer-box/view/portrait?name=AgentBeta"
        assert rb["complete"] and rb["naturalWidth"] > 0
        assert not rb["hidden"] and rb["display"] != "none"
        assert rb["fallbackUsed"] == "0"

        assert rg["display"] == "none" and rg["hidden"] is True
        assert rg["hasSrc"] is False and rg["src"] == ""
        assert rg["iniVisible"] is True and rg["iniText"] != ""
        assert rg["fallbackUsed"] == "1"

        # Verify Focus mini-graph assertions.
        ma, mb, mg = focus_state["mini"]["alpha"], focus_state["mini"]["beta"], focus_state["mini"]["gamma"]
        assert ma["href"] == "/telemetry/portrait?v=4&style=pixel&name=AgentAlpha"
        assert ma["failed"] is False and ma["display"] != "none"
        assert mb["href"] == "/telemetry/peer-relay/peer-box/view/portrait?name=AgentBeta"
        assert mb["failed"] is False and mb["display"] != "none"
        assert mg["failed"] is True and mg["display"] == "none" and mg["hasHref"] is False
        assert mg["iniVisible"] is True and mg["iniText"] != ""

        # Also verify Lineage and Telemetry mini-graph modes.
        for mode_name in ("orrery", "telemetry"):
            cdp.eval(f"window.OC.setMiniView({json.dumps(mode_name)})")
            deadline = time.time() + 10
            mode_state = None
            while time.time() < deadline:
                mode_state = inspect_rail_and_mini()["mini"]
                if (
                    mode_state["alpha"]["href"] == "/telemetry/portrait?v=4&style=pixel&name=AgentAlpha"
                    and mode_state["beta"]["href"] == "/telemetry/peer-relay/peer-box/view/portrait?name=AgentBeta"
                    and mode_state["gamma"]["failed"] is True
                    and mode_state["gamma"]["hasHref"] is False
                ):
                    break
                time.sleep(0.1)
            else:
                raise AssertionError(f"Mini-graph {mode_name} portrait fallback did not settle: {mode_state}")
            assert mode_state["alpha"]["failed"] is False and mode_state["alpha"]["display"] != "none"
            assert mode_state["beta"]["failed"] is False and mode_state["beta"]["display"] != "none"
            assert mode_state["gamma"]["display"] == "none" and mode_state["gamma"]["hasHref"] is False
            assert mode_state["gamma"]["iniVisible"] is True and mode_state["gamma"]["iniText"] != ""

        # Re-render left rail and Focus mini-graph against cached 404s for AgentGamma.
        cdp.eval(
            """(() => {
              const snap = window.OrreryPeerFixture.visibleSnapshot();
              const gamma = snap.agents.find(a => a.name === 'AgentGamma');
              if (gamma) gamma.role = 'Updated reviewer';
              window.OrreryPeerFixture.setLiveSnapshot(snap);
              window.OC.setMiniView('network');
            })()"""
        )
        deadline = time.time() + 8
        rerender_state = None
        while time.time() < deadline:
            rerender_state = inspect_rail_and_mini()
            rg2 = rerender_state["rail"]["gamma"]
            mg2 = rerender_state["mini"]["gamma"]
            if (
                rg2["display"] == "none" and rg2["hasSrc"] is False and rg2["iniVisible"] is True
                and mg2["failed"] is True and mg2["display"] == "none" and mg2["hasHref"] is False and mg2["iniVisible"] is True
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Cached 404 re-render failed to hide broken image: {rerender_state}")

        # Verify peer-relay never received forbidden query parameters and Gamma never loops.
        for name, qs in relay_hits:
            assert qs == {"name": [name]} or qs == {"name": name}
        gamma_relay_before = sum(1 for n, _ in relay_hits if n == "AgentGamma")
        gamma_local_before = sum(1 for n, _ in local_hits if n == "AgentGamma")
        time.sleep(0.35)
        gamma_relay_after = sum(1 for n, _ in relay_hits if n == "AgentGamma")
        gamma_local_after = sum(1 for n, _ in local_hits if n == "AgentGamma")
        assert gamma_relay_after == gamma_relay_before
        assert gamma_local_after == gamma_local_before
        assert sum(1 for n, _ in local_hits if n == "AgentBeta") == 0

        # Also check remote tab & prompt avatar fallback when clicking AgentAlpha card in left rail.
        cdp.eval(
            """(() => {
              const row = [...document.querySelectorAll('.agent.peer-agent')]
                .find(r => r.getAttribute('data-peer-party-key') === 'v1:inst-b:2');
              row?.click();
            })()"""
        )
        deadline = time.time() + 8
        tab_state = None
        while time.time() < deadline:
            tab_state = cdp.eval(
                """(() => {
                  const ava = document.querySelector('.session-group.remote-session .session-avatar .face img');
                  const promptAva = document.getElementById('promptAva');
                  return {
                    tabSrc: ava?.getAttribute('src') || '',
                    tabW: ava?.naturalWidth || 0,
                    tabDisp: ava ? getComputedStyle(ava).display : '',
                    promptSrc: promptAva?.getAttribute('src') || '',
                    promptW: promptAva?.naturalWidth || 0,
                    promptHidden: Boolean(promptAva?.hidden),
                  };
                })()"""
            )
            if tab_state and tab_state["tabW"] > 0 and tab_state["promptW"] > 0:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Remote tab/prompt portrait fallback did not load: {tab_state}")
        assert tab_state["tabSrc"] == "/telemetry/portrait?v=4&name=AgentAlpha&hi=1"
        assert tab_state["tabDisp"] != "none"
        assert tab_state["promptSrc"] == "/telemetry/portrait?v=4&name=AgentAlpha&hi=1"
        assert tab_state["promptHidden"] is False

        # Verify Mail card cloned avatar in #mail also fell back cleanly.
        deadline = time.time() + 8
        mail_state = None
        while time.time() < deadline:
            mail_state = cdp.eval(
                """(() => {
                  const slot = document.querySelector('#mail .mail-peer-avatar[data-mail-peer^="AgentAlpha"]');
                  const img = slot?.querySelector('img');
                  return {
                    found: Boolean(slot && img),
                    src: img?.getAttribute('src') || '',
                    naturalWidth: img?.naturalWidth || 0,
                    display: img ? getComputedStyle(img).display : '',
                    fallbackUsed: img?.getAttribute('data-portrait-fallback-used') || '',
                  };
                })()"""
            )
            if mail_state and mail_state["found"] and mail_state["naturalWidth"] > 0:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Mail card portrait fallback did not load: {mail_state}")
        assert mail_state["src"] == "/telemetry/portrait?v=4&name=AgentAlpha&hi=1"
        assert mail_state["display"] != "none"
        assert mail_state["fallbackUsed"] == "1"

        # Verify guard resets cleanly when the same <img> element is reused for a different agent/machine.
        cdp.eval(
            """(() => {
              const img = document.createElement('img');
              img.id = 'reusePortraitProbe';
              document.body.appendChild(img);
              window.OC.applyPortraitSource(
                img,
                '/telemetry/peer-relay/peer-box/view/portrait?name=AgentGamma',
                '/telemetry/portrait?v=4&name=AgentGamma&hi=1'
              );
            })()"""
        )
        deadline = time.time() + 5
        while time.time() < deadline:
            failed_state = cdp.eval(
                """(() => {
                  const img = document.getElementById('reusePortraitProbe');
                  return {
                    disp: img ? getComputedStyle(img).display : '',
                    used: img?.getAttribute('data-portrait-fallback-used') || '',
                  };
                })()"""
            )
            if failed_state and failed_state["disp"] == "none" and failed_state["used"] == "1":
                break
            time.sleep(0.05)
        else:
            raise AssertionError(f"Reused probe image did not reach failed state: {failed_state}")

        cdp.eval(
            """(() => {
              const img = document.getElementById('reusePortraitProbe');
              window.OC.applyPortraitSource(
                img,
                '/telemetry/peer-relay/peer-box/view/portrait?name=AgentBeta',
                '/telemetry/portrait?v=4&name=AgentBeta&hi=1'
              );
            })()"""
        )
        deadline = time.time() + 5
        while time.time() < deadline:
            reused_state = cdp.eval(
                """(() => {
                  const img = document.getElementById('reusePortraitProbe');
                  return {
                    src: img?.getAttribute('src') || '',
                    disp: img ? getComputedStyle(img).display : '',
                    used: img?.getAttribute('data-portrait-fallback-used') || '',
                    w: img?.naturalWidth || 0,
                  };
                })()"""
            )
            if reused_state and reused_state["w"] > 0:
                break
            time.sleep(0.05)
        else:
            raise AssertionError(f"Reused probe image did not reset and load AgentBeta: {reused_state}")
        assert reused_state["src"] == "/telemetry/peer-relay/peer-box/view/portrait?name=AgentBeta"
        assert reused_state["disp"] != "none"
        assert reused_state["used"] == "0"


_DATE_OFFSET_JS = """
(() => {
  const original = Date.now;
  let offset = 0;
  Object.defineProperty(window, '__dateOffset', {
    get() { return offset; },
    set(value) { offset = Number(value) || 0; },
  });
  Date.now = () => original() + offset;
})();
"""


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_peer_relay_portrait_failure_is_remembered_and_retried_offscreen(tmp_path, monkeypatch):
    """A relay 503 must not be tried again for ten minutes, and its retry must
    not blank the circle: the relay image is decoded off-screen first."""
    from aiohttp import web

    network_core_js = _load_real_network_core_js()
    if not network_core_js:
        pytest.skip("real network_core.js with summarizeAgentCounts not available")
    png = _tiny_png((90, 190, 235, 255))
    relay_hits = {"plain": 0, "face": 0}
    allow_recovery = asyncio.Event()

    local_agents = [
        {"name": "LocalLead", "running": True, "act_state": "work", "program": "codex-cli", "provider": "openai"},
    ]
    peer_snapshot = {
        "configured": True,
        "synthetic": False,
        "machines": [
            {"id": "inst-a", "mail_instance_id": "inst-a", "name": "LocalBox",
             "slug": "local-box", "glyph": "\u25C6", "color": "#f2b65a",
             "tone_token": "local", "isLocal": True, "shareable": True},
            {"id": "inst-b", "mail_instance_id": "inst-b", "name": "PeerBox",
             "slug": "peer-box", "peer_label": "peer-box", "glyph": "\u25B2",
             "color": "#68b6d6", "tone_token": "peer-a", "isLocal": False,
             "shareable": True, "connection": {"state": "connected"}},
        ],
        "agents": [
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "LocalLead",
             "isLocal": True, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "2", "name": "RemotePlain",
             "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "3", "name": "RemoteFace",
             "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
        ],
        "messages": [],
    }

    async def relay_portrait(request):
        name = request.query.get("name", "")
        if name == "RemotePlain":
            relay_hits["plain"] += 1
            if relay_hits["plain"] >= 3:
                await allow_recovery.wait()
                return web.Response(body=png, content_type="image/png",
                                    headers={"Cache-Control": "no-store"})
            return web.json_response({"ok": False, "error": "portrait_unavailable"}, status=503,
                                     headers={"Cache-Control": "no-store"})
        relay_hits["face"] += 1
        return web.Response(body=png, content_type="image/png",
                            headers={"Cache-Control": "no-store"})

    async def local_portrait(request):
        if request.query.get("name") in {"LocalLead", "RemotePlain", "RemoteFace"}:
            return web.Response(body=png, content_type="image/png",
                                headers={"Cache-Control": "no-store"})
        return web.json_response({"ok": False, "error": "not_found"}, status=404)

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=lambda: (200, peer_snapshot),
        network_core_js=network_core_js,
        relay_portrait_fn=relay_portrait,
        local_portrait_fn=local_portrait,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-portrait-memory-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        stack.callback(loop_holder["loop"].call_soon_threadsafe, allow_recovery.set)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        cdp.call("Page.addScriptToEvaluateOnNewDocument", source=_DATE_OFFSET_JS)
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            if cdp.eval(
                "Boolean(window.OC && window.OrreryPeerFixture?.isEnabled?.()"
                " && document.querySelector('#orrery .node[data-agent=\"RemotePlain\"]'))"
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Cockpit did not render the remote telemetry nodes")

        cdp.eval("window.OC.setMiniView('telemetry')")

        def portrait_state():
            return cdp.eval(
                """(() => {
                  const href = name => document.querySelector(
                    '#orrery .node[data-agent="' + name + '"] image')?.getAttribute('href') || '';
                  return { plain: href('RemotePlain'), face: href('RemoteFace') };
                })()"""
            )

        plain_fallback = "/telemetry/portrait?v=4&style=pixel&name=RemotePlain"
        face_relay = "/telemetry/peer-relay/peer-box/view/portrait?name=RemoteFace"
        deadline = time.time() + 10
        initial = None
        while time.time() < deadline:
            initial = portrait_state()
            if initial["plain"] == plain_fallback and initial["face"] == face_relay:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Portraits did not settle: {initial}")

        plain_hits = relay_hits["plain"]
        rebuilds = cdp.eval(
            """(async () => {
              const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const svg = document.getElementById('orrery');
              const href = () => document.querySelector(
                '#orrery .node[data-agent="RemotePlain"] image')?.getAttribute('href') || '';
              const toTelemetry = async () => {
                window.OC.setMiniView('network');
                await settle();
                window.OC.setMiniView('telemetry');
                for (let i = 0; i < 20 && !svg.classList.contains('telemetry-physics'); i++) await settle();
              };
              const rounds = [];
              for (let i = 0; i < 2; i++) {
                await toTelemetry();
                rounds.push(href());
                await settle();
                rounds.push(href());
              }
              return rounds;
            })()"""
        )
        assert rebuilds == [plain_fallback] * 4, rebuilds
        assert relay_hits["plain"] == plain_hits, relay_hits

        cdp.eval("window.__dateOffset = 11 * 60 * 1000")
        expired = cdp.eval(
            """(async () => {
              const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const svg = document.getElementById('orrery');
              const href = () => document.querySelector(
                '#orrery .node[data-agent="RemotePlain"] image')?.getAttribute('href') || '';
              window.OC.setMiniView('network');
              await settle();
              window.OC.setMiniView('telemetry');
              for (let i = 0; i < 20 && !svg.classList.contains('telemetry-physics'); i++) await settle();
              const immediate = href();
              await new Promise(r => setTimeout(r, 400));
              return { immediate, later: href() };
            })()"""
        )
        assert expired["immediate"] == plain_fallback, expired
        assert expired["later"] == plain_fallback, expired
        assert relay_hits["plain"] == plain_hits + 1, relay_hits

        cdp.eval("window.__dateOffset = 22 * 60 * 1000")
        recovering = cdp.eval(
            """(async () => {
              const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const svg = document.getElementById('orrery');
              const href = () => document.querySelector(
                '#orrery .node[data-agent="RemotePlain"] image')?.getAttribute('href') || '';
              window.OC.setMiniView('network');
              await settle();
              window.OC.setMiniView('telemetry');
              for (let i = 0; i < 20 && !svg.classList.contains('telemetry-physics'); i++) await settle();
              return href();
            })()"""
        )
        assert recovering == plain_fallback, recovering
        loop_holder["loop"].call_soon_threadsafe(allow_recovery.set)

        recovered = cdp.eval(
            """(async () => {
              const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const href = () => document.querySelector(
                '#orrery .node[data-agent="RemotePlain"] image')?.getAttribute('href') || '';
              const deadline = Date.now() + 3000;
              while (Date.now() < deadline && !href().startsWith('/telemetry/peer-relay/')) await settle();
              window.__dateOffset = 0;
              return href();
            })()"""
        )
        assert recovered == "/telemetry/peer-relay/peer-box/view/portrait?name=RemotePlain", recovered
        assert portrait_state()["face"] == face_relay


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_real_network_core_multi_machine_crew_counts_and_synthetic_isolation(tmp_path, monkeypatch):
    network_core_js = _load_real_network_core_js()
    if not network_core_js:
        pytest.skip("real orrery-telemetry network_core.js with summarizeAgentCounts not available")

    local_agents = [
        {"name": "LocalWorker", "running": True, "act_state": "work", "program": "codex-cli", "provider": "openai"},
        {"name": "LocalWaiter", "running": True, "act_state": "wait", "program": "claude-code", "provider": "anthropic"},
    ]
    live_snapshot = {
        "configured": True,
        "synthetic": False,
        "machines": [
            {
                "id": "inst-a",
                "mail_instance_id": "inst-a",
                "name": "LocalBox",
                "slug": "local-box",
                "glyph": "\u25C6",
                "color": "#f2b65a",
                "tone_token": "local",
                "isLocal": True,
                "shareable": True,
            },
            {
                "id": "inst-b",
                "mail_instance_id": "inst-b",
                "name": "RemoteBox",
                "slug": "remote-box",
                "peer_label": "remote-box",
                "glyph": "\u25B2",
                "color": "#68b6d6",
                "tone_token": "peer-a",
                "isLocal": False,
                "shareable": True,
                "connection": {"state": "connected"},
            },
        ],
        "agents": [
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "LocalWorker", "isLocal": True, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-a", "agent_id": "2", "name": "LocalWaiter", "isLocal": True, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "3", "name": "RemoteWorkA", "isLocal": False, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "4", "name": "RemoteWorkB", "isLocal": False, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "5", "name": "RemoteWaitA", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "6", "name": "RemoteWaitB", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "7", "name": "RemoteWaitC", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
        ],
        "messages": [],
    }
    snap_state = {"status": 200, "payload": live_snapshot}

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=lambda: (snap_state["status"], snap_state["payload"]),
        network_core_js=network_core_js,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-real-crew-counts-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        # 1) Live 2-machine non-synthetic startup WITHOUT opening Settings.
        #    Local: 1 working + 1 waiting. Remote: 2 working + 3 waiting.
        #    Expected combined crew totals: 3 working, 4 waiting.
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        live_state = None
        while time.time() < deadline:
            live_state = cdp.eval(
                """(() => {
                  const vis = window.OrreryPeerFixture?.visibleSnapshot?.() || null;
                  return {
                    hasCore: Boolean(window.OrreryNetworkCore?.summarizeAgentCounts),
                    peerEnabled: Boolean(window.OrreryPeerFixture?.isEnabled?.()),
                    visSynthetic: vis ? vis.synthetic : null,
                    visHasConfigured: vis ? Object.prototype.hasOwnProperty.call(vis, 'configured') : null,
                    settingsOpen: Boolean(document.getElementById('settingsPopover')?.matches(':popover-open')),
                    work: document.getElementById('crewWork')?.textContent,
                    wait: document.getElementById('crewWait')?.textContent,
                  };
                })()"""
            )
            if (
                live_state
                and live_state.get("hasCore") is True
                and live_state.get("peerEnabled") is True
                and live_state.get("visSynthetic") is False
                and live_state.get("work") == "3"
                and live_state.get("wait") == "4"
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Real network_core.js multi-machine crew count failed: {live_state}")

        assert live_state["settingsOpen"] is False
        assert live_state["visHasConfigured"] is False

        # 2) Unconfigured peer endpoint + synthetic preview enabled (?peer_preview=1):
        #    synthetic remote agents MUST NOT be counted in .topstat.crew!
        snap_state["status"] = 404
        snap_state["payload"] = {"ok": False, "error": "not_configured"}
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html?peer_preview=1")
        deadline = time.time() + 15
        syn_state = None
        while time.time() < deadline:
            syn_state = cdp.eval(
                """(() => {
                  const vis = window.OrreryPeerFixture?.visibleSnapshot?.() || null;
                  return {
                    hasCore: Boolean(window.OrreryNetworkCore?.summarizeAgentCounts),
                    visSynthetic: vis ? vis.synthetic : null,
                    visRemoteCount: vis ? (vis.agents || []).filter(a => a && a.isLocal === false).length : 0,
                    work: document.getElementById('crewWork')?.textContent,
                    wait: document.getElementById('crewWait')?.textContent,
                  };
                })()"""
            )
            if (
                syn_state
                and syn_state.get("hasCore") is True
                and syn_state.get("visSynthetic") is True
                and syn_state.get("visRemoteCount", 0) > 0
                and syn_state.get("work") == "1"
                and syn_state.get("wait") == "1"
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Synthetic snapshot leaked into crew counts: {syn_state}")


def _need_snapshot(local_ask="ask", remote_a="ask", remote_b="work"):
    return {
        "configured": True,
        "synthetic": False,
        "machines": [
            {
                "id": "inst-a", "mail_instance_id": "inst-a", "name": "LocalBox", "slug": "local-box",
                "glyph": "\u25C6", "color": "#f2b65a", "tone_token": "local", "isLocal": True, "shareable": True,
            },
            {
                "id": "inst-b", "mail_instance_id": "inst-b", "name": "RemoteBox", "slug": "remote-box",
                "peer_label": "remote-box", "glyph": "\u25B2", "color": "#68b6d6", "tone_token": "peer-a",
                "isLocal": False, "shareable": True, "connection": {"state": "connected"},
            },
            {
                "id": "inst-c", "mail_instance_id": "inst-c", "name": "OtherBox", "slug": "other-box",
                "peer_label": "other-box", "glyph": "\u25CF", "color": "#ae92e0", "tone_token": "peer-b",
                "isLocal": False, "shareable": True, "connection": {"state": "connected"},
            },
        ],
        "agents": [
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "LocalAsk", "isLocal": True, "shareable": True,
             "running": True, "act_state": local_ask},
            {"mail_instance_id": "inst-a", "agent_id": "2", "name": "LocalWork", "isLocal": True, "shareable": True,
             "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "3", "name": "RemoteAskA", "isLocal": False, "shareable": True,
             "running": True, "act_state": remote_a},
            {"mail_instance_id": "inst-b", "agent_id": "4", "name": "RemoteWorkA", "isLocal": False, "shareable": True,
             "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-c", "agent_id": "5", "name": "RemoteAskB", "isLocal": False, "shareable": True,
             "running": True, "act_state": remote_b},
            {"mail_instance_id": "inst-c", "agent_id": "6", "name": "RemoteWorkB", "isLocal": False, "shareable": True,
             "running": True, "act_state": "work"},
        ],
        "messages": [],
    }


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_needs_input_counts_drive_need_filter_and_clear(tmp_path, monkeypatch):
    snapshot = {"payload": _need_snapshot()}
    local_agents = [
        {"name": "LocalAsk", "running": True, "act_state": "ask", "program": "codex-cli", "provider": "openai"},
        {"name": "LocalWork", "running": True, "act_state": "work", "program": "claude-code", "provider": "anthropic"},
    ]
    network_core_js = """
    (function(root){
      root.OrreryNetworkCore = {
        defaults: {}, parameters: [],
        summarizeAgentCounts(){ return {multiMachine: true, totalWorking: 0, totalWaiting: 0, groups: []}; },
        createDefs(){},
        buildElements(){ return {node: new Map(), edge: [], badge: []}; },
        step(){ return 0.05; }, separateNodes(){ return 0.05; }, paint(){},
        fit(){ return {k: 1, vx: 0, vy: 0}; },
      };
    })(window);
    """
    t, loop_holder = _start_cockpit_servers(
        tmp_path, monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=lambda: (200, snapshot["payload"]),
        network_core_js=network_core_js,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-remote-need-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        state = None
        while time.time() < deadline:
            state = cdp.eval(
                """(() => ({
                  ready: document.readyState !== 'loading' && Boolean(window.OC),
                  need: document.getElementById('needCount')?.textContent,
                  hidden: document.getElementById('needChip')?.hidden,
                  groups: [...document.querySelectorAll('[data-peer-machine-group]')].map(g => ({
                    id: g.getAttribute('data-peer-machine-id'),
                    need: g.querySelector('[data-peer-need-count]')?.getAttribute('data-peer-need-count') || '',
                    open: g.getAttribute('data-peer-open'),
                  })),
                }))()"""
            )
            if state and state.get("ready") and state.get("need") == "2":
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Remote needs were not counted: {state}")
        assert state["hidden"] is False
        by_id = {g["id"]: g for g in state["groups"]}
        assert by_id["inst-b"]["need"] == "1"
        assert by_id["inst-c"]["need"] == ""

        cdp.eval("document.getElementById('needChip').click()")
        deadline = time.time() + 10
        filtered = None
        while time.time() < deadline:
            filtered = cdp.eval(
                """(() => ({
                  pressed: document.getElementById('needChip').getAttribute('aria-pressed'),
                  groups: [...document.querySelectorAll('[data-peer-machine-group]')].map(g => ({
                    id: g.getAttribute('data-peer-machine-id'),
                    open: g.getAttribute('data-peer-open'),
                    rows: [...g.querySelectorAll('.agent.peer-agent .cname')].map(n => n.textContent),
                  })),
                  local: [...document.querySelectorAll('.agent[data-name]')]
                    .filter(n => !n.hasAttribute('data-peer-remote'))
                    .map(n => [n.dataset.name, n.classList.contains('filtered-out')]),
                }))()"""
            )
            if filtered and filtered.get("pressed") == "true" and len(filtered.get("groups", [])) == 1:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Need filter did not narrow the remote roster: {filtered}")
        assert filtered["groups"] == [{"id": "inst-b", "open": "1", "rows": ["RemoteAskA"]}]
        assert filtered["local"] == [["LocalAsk", False], ["LocalWork", True]]

        snapshot["payload"] = _need_snapshot(remote_a="work", remote_b="question")
        cdp.eval("pollPeerSnapshot()")
        deadline = time.time() + 10
        moved = None
        while time.time() < deadline:
            moved = cdp.eval(
                """(() => ({
                  need: document.getElementById('needCount').textContent,
                  groups: [...document.querySelectorAll('[data-peer-machine-group]')].map(g => ({
                    id: g.getAttribute('data-peer-machine-id'),
                    open: g.getAttribute('data-peer-open'),
                    rows: [...g.querySelectorAll('.agent.peer-agent .cname')].map(n => n.textContent),
                  })),
                }))()"""
            )
            if moved and moved.get("need") == "2" and len(moved.get("groups", [])) == 1:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Need filter did not follow a remote roster update: {moved}")
        assert moved["groups"] == [{"id": "inst-c", "open": "1", "rows": ["RemoteAskB"]}]

        snapshot["payload"] = _need_snapshot(local_ask="work", remote_a="work", remote_b="work")
        cdp.eval("pollPeerSnapshot()")
        cdp.eval("""document.dispatchEvent(new CustomEvent('oc:agents', {detail: {agents: [
          {name: 'LocalAsk', running: true, act_state: 'work'},
          {name: 'LocalWork', running: true, act_state: 'work'},
        ]}}))""")
        deadline = time.time() + 10
        cleared = None
        while time.time() < deadline:
            cleared = cdp.eval(
                """(() => ({
                  need: document.getElementById('needCount').textContent,
                  hidden: document.getElementById('needChip').hidden,
                  pressed: document.getElementById('needChip').getAttribute('aria-pressed'),
                  groups: [...document.querySelectorAll('[data-peer-machine-group]')].map(g => ({
                    id: g.getAttribute('data-peer-machine-id'),
                    rows: [...g.querySelectorAll('.agent.peer-agent .cname')].map(n => n.textContent),
                  })),
                  local: [...document.querySelectorAll('.agent[data-name]')]
                    .filter(n => !n.hasAttribute('data-peer-remote'))
                    .map(n => [n.dataset.name, n.classList.contains('filtered-out')]),
                }))()"""
            )
            if cleared and cleared.get("need") == "0" and cleared.get("hidden") is True:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Need filter did not clear at zero: {cleared}")
        assert cleared["pressed"] == "false"
        assert {g["id"]: g["rows"] for g in cleared["groups"]} == {
            "inst-b": ["RemoteAskA", "RemoteWorkA"],
            "inst-c": ["RemoteAskB", "RemoteWorkB"],
        }
        assert cleared["local"] == [["LocalAsk", False], ["LocalWork", False]]
