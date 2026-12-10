"""Real Chromium browser test for miniAppearancePanel mode filtering with real network_core.js."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

CHROMIUM = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def _find_telemetry_dashboard() -> Path | None:
    env_dir = os.environ.get("ORRERY_TELEMETRY_DIR")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir) / "dashboard")
    candidates.append(BRIDGE.parents[1].parent / "orrery-telemetry" / "dashboard")
    try:
        common_dir = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=BRIDGE.parent,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if common_dir:
            repo_parent = Path(common_dir).resolve().parent.parent
            candidates.append(repo_parent / "orrery-telemetry" / "dashboard")
    except Exception:
        pass
    for candidate in candidates:
        if (candidate / "network_core.js").is_file() and (candidate / "network_node.js").is_file():
            return candidate
    return None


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


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_mini_appearance_panel_filters_controls_with_real_network_core(tmp_path, monkeypatch):
    dashboard_dir = _find_telemetry_dashboard()
    if dashboard_dir is None:
        pytest.skip("orrery-telemetry/dashboard/network_core.js not found")

    from aiohttp import ClientSession, web
    import orrery_backend as ob

    network_core_src = (dashboard_dir / "network_core.js").read_text(encoding="utf-8")
    network_node_src = (dashboard_dir / "network_node.js").read_text(encoding="utf-8")
    local_makers_path = dashboard_dir / "local_model_makers.js"
    local_makers_src = (
        local_makers_path.read_text(encoding="utf-8")
        if local_makers_path.is_file()
        else (BRIDGE / "local_model_makers.js").read_text(encoding="utf-8")
    )
    network_css_path = dashboard_dir / "network_graph.css"
    network_css_src = network_css_path.read_text(encoding="utf-8") if network_css_path.is_file() else "/* css */\n"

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
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "Alpha", "isLocal": True, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-a", "agent_id": "2", "name": "Beta", "isLocal": True, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "3", "name": "Gamma", "isLocal": False, "shareable": True, "running": True, "act_state": "work"},
        ],
        "messages": [],
    }

    ready_event = threading.Event()
    loop_holder: dict = {}

    def server_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop

        async def start():
            async def dash_agents(_r):
                return web.json_response({
                    "ok": True,
                    "agents": [
                        {"name": "Alpha", "running": True, "act_state": "wait", "program": "codex-cli", "provider": "openai", "annot": {"role": "Lead"}},
                        {"name": "Beta", "running": True, "act_state": "work", "program": "claude-code", "provider": "anthropic", "annot": {"role": "Builder"}},
                    ],
                })

            async def dash_peer_snapshot(_r):
                return web.json_response(peer_snapshot)

            async def dash_peer_style(_r):
                return web.json_response({
                    "configured": True,
                    "machine": "LocalBox",
                    "style": {"glyph": "\u25C6", "emoji": None, "color": "#f2b65a"},
                    "auto_style": {"glyph": "\u25C6", "color": "#f2b65a"},
                })

            async def dash_graph(_r):
                return web.json_response({"nodes": [{"name": "Alpha"}, {"name": "Beta"}], "links": [], "spawn": []})

            async def dash_messages(_r):
                return web.json_response({"messages": []})

            async def dash_annotations(_r):
                return web.json_response({"annotations": {}})

            async def dash_version(_r):
                return web.json_response({"ok": True, "api": 36})

            async def dash_css(_r):
                return web.Response(text=network_css_src, content_type="text/css")

            async def dash_local_makers(_r):
                return web.Response(text=local_makers_src, content_type="application/javascript")

            async def dash_network_node(_r):
                return web.Response(text=network_node_src, content_type="application/javascript")

            async def dash_network_core(_r):
                return web.Response(text=network_core_src, content_type="application/javascript")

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

            dash_runner = web.AppRunner(dash_app, access_log=None)
            await dash_runner.setup()
            dash_site = web.TCPSite(dash_runner, "127.0.0.1", 0)
            await dash_site.start()
            dash_port = dash_site._server.sockets[0].getsockname()[1]

            monkeypatch.setattr(ob, "DASHBOARD_URL", f"http://127.0.0.1:{dash_port}")
            monkeypatch.setattr(ob, "TELEMETRY_STATIC_TIMEOUT", 15.0)
            prefs_file = tmp_path / "prefs.json"
            orig_read_prefs = ob.read_prefs
            orig_write_prefs = ob.write_prefs
            orig_prefs_response = ob.prefs_response
            monkeypatch.setattr(ob, "PREFS_PATH", prefs_file)
            monkeypatch.setattr(ob, "read_prefs", lambda _p=prefs_file: orig_read_prefs(prefs_file))
            monkeypatch.setattr(ob, "write_prefs", lambda v: orig_write_prefs(v, prefs_file))
            monkeypatch.setattr(ob, "prefs_response", lambda: orig_prefs_response(prefs_file))

            backend_app = ob.create_app("tmux")
            backend_app.cleanup_ctx.clear()
            backend_app[ob.HTTP_SESSION_KEY] = ClientSession()
            backend_runner = web.AppRunner(backend_app, access_log=None)
            await backend_runner.setup()
            backend_site = web.TCPSite(backend_runner, "127.0.0.1", 0)
            await backend_site.start()
            loop_holder["backend_port"] = backend_site._server.sockets[0].getsockname()[1]
            loop_holder["stop"] = (backend_app, backend_runner, dash_runner)
            ready_event.set()

        loop.run_until_complete(start())
        try:
            loop.run_forever()
        finally:
            backend_app, backend_runner, dash_runner = loop_holder["stop"]
            loop.run_until_complete(backend_app[ob.HTTP_SESSION_KEY].close())
            loop.run_until_complete(backend_runner.cleanup())
            loop.run_until_complete(dash_runner.cleanup())
            loop.close()

    t = threading.Thread(target=server_thread, daemon=True)
    t.start()
    assert ready_event.wait(timeout=10)
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"

    cdp_port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-mini-panel-")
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
                page = next((item for item in targets if item.get("type") == "page" and item.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.15)
    assert ws_url

    cdp = _MiniCDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    try:
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            ready = cdp.eval(
                "document.readyState !== 'loading' && Boolean(window.OC && window.OrreryNetworkCore && "
                "document.querySelector('#peerPreviewSettings > .settings-row') && "
                "document.querySelector('#peerMachinesSettings > .settings-row') && "
                "document.getElementById('miniGraphAppearance'))"
            )
            if ready:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Cockpit + real network_core.js did not finish loading")

        res = cdp.eval(
            """(async () => {
              function isVisible(el) {
                if (!el || el.hidden || el.closest('[hidden]')) return false;
                return getComputedStyle(el).display !== 'none';
              }

              // 1. Check global Settings -> Orrery in Telemetry mode too: NO mini-graph controls there, all non-minigraph items stay visible.
              window.OC.setMiniView('telemetry');
              const pop = document.getElementById('settingsPopover');
              pop.showPopover();
              document.querySelector('.settings-rail-item[data-block="orrery"]').click();
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              const orrerySection = document.querySelector('section[data-settings-block="orrery"]');
              const globalOrrery = {
                hasPhysics: Boolean(orrerySection.querySelector('#telemetryPhysicsSettings')),
                hasDepth: Boolean(orrerySection.querySelector('#miniNetworkDepth')),
                hasMailLinks: Boolean(orrerySection.querySelector('#miniMailLinks')),
                hasMiniView: Boolean(orrerySection.querySelector('input[name="miniView"]')),
                visibleItems: [
                  ['Context rotation dry run', document.getElementById('contextRotationEnabled')?.closest('.settings-row')],
                  ['Context rotation threshold (%)', document.getElementById('contextRotationThreshold')?.closest('.settings-row')],
                  ['Multi-machine UI preview', document.getElementById('peerPreviewToggle')?.closest('.settings-row')],
                  ['Recipient mention style', document.getElementById('peerMentionStyleSelect')?.closest('.settings-row')],
                  ['Local machine label in mentions', document.getElementById('peerLocalBadgeSelect')?.closest('.settings-row')],
                  ['Phone graph mode', document.getElementById('peerPhoneGraphSelect')?.closest('.settings-row')],
                  ['Machines', document.getElementById('peerMachinesSettings')?.querySelector('.settings-row')],
                ].filter(([, el]) => isVisible(el)).map(([name]) => name),
              };
              pop.hidePopover();
              await new Promise(r => setTimeout(r, 30));

              // 2. Open miniAppearancePanel and inspect all 3 modes live without closing.
              window.OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              const panel = document.getElementById('miniGraphAppearance');
              function inspectPanel() {
                const controls = [
                  ['Mini view', panel.querySelector('#miniViewOrrery')?.closest('.mini-appearance-control')],
                  ['Network depth', panel.querySelector('#miniNetworkDepth')?.closest('.mini-appearance-select-row')],
                  ['Mail links', panel.querySelector('#miniMailLinks')?.closest('.mini-appearance-select-row')],
                  ['haloWidth', panel.querySelector('input[data-appearance="haloWidth"]')?.closest('.mini-appearance-range')],
                  ['haloOpacity', panel.querySelector('input[data-appearance="haloOpacity"]')?.closest('.mini-appearance-range')],
                  ['coreWidth', panel.querySelector('input[data-appearance="coreWidth"]')?.closest('.mini-appearance-range')],
                  ['opacityFloor', panel.querySelector('input[data-appearance="opacityFloor"]')?.closest('.mini-appearance-range')],
                  ['nodeSize', panel.querySelector('input[data-appearance="nodeSize"]')?.closest('.mini-appearance-range')],
                  ['nameSize', panel.querySelector('input[data-appearance="nameSize"]')?.closest('.mini-appearance-range')],
                  ['roleSize', panel.querySelector('input[data-appearance="roleSize"]')?.closest('.mini-appearance-range')],
                  ['ringGap', panel.querySelector('input[data-appearance="ringGap"]')?.closest('.mini-appearance-range')],
                  ['showRoles', panel.querySelector('input[data-appearance="showRoles"]')?.closest('.settings-toggle-row')],
                  ['Graph physics', panel.querySelector('#telemetryPhysicsSettings')],
                ];
                const visible = controls.filter(([, el]) => isVisible(el)).map(([name]) => name);
                const hidden = controls.filter(([, el]) => !isVisible(el)).map(([name]) => name);
                const visiblePhysicsKeys = [...panel.querySelectorAll('#telemetryPhysicsSettings .telemetry-physics-param')]
                  .filter(isVisible).map(el => el.dataset.paramKey);
                const nodeSizeLabelCount = [...panel.querySelectorAll('label')]
                  .filter(el => el.textContent.trim() === 'Node size' && isVisible(el.closest('.mini-appearance-range, .telemetry-physics-param'))).length;
                const rect = panel.getBoundingClientRect();
                const cs = getComputedStyle(panel);
                return {
                  mode: window.OC.miniView().mode,
                  open: panel.matches(':popover-open'),
                  visible,
                  hidden,
                  visiblePhysicsKeys,
                  nodeSizeLabelCount,
                  overflowY: cs.overflowY,
                  withinViewport: rect.top >= 0 && rect.bottom <= window.innerHeight + 1 && rect.left >= 0 && rect.right <= window.innerWidth + 1,
                };
              }

              const realCoreKeys = Object.keys(window.OrreryNetworkCore.parameters);
              const telemetrySnap = inspectPanel();
              const roleSizeEl = panel.querySelector('input[data-appearance="roleSize"]');
              roleSizeEl.value = '145';
              roleSizeEl.dispatchEvent(new Event('input', { bubbles: true }));

              // Set custom telemetry physics + showRoles before round-trip.
              const nsizeEl = document.getElementById('telemetryParam_NSIZE');
              nsizeEl.value = '19';
              nsizeEl.dispatchEvent(new Event('input', { bubbles: true }));
              const krEl = document.getElementById('telemetryParam_KR');
              krEl.value = '4200';
              krEl.dispatchEvent(new Event('input', { bubbles: true }));

              // Switch live to Lineage.
              document.getElementById('miniViewOrrery').click();
              await new Promise(r => requestAnimationFrame(r));
              const hierarchySnap = inspectPanel();

              // Switch live to Focus and customize its settings.
              document.getElementById('miniViewNetwork').click();
              await new Promise(r => requestAnimationFrame(r));
              const focusSnap = inspectPanel();

              const coreWidthEl = panel.querySelector('input[data-appearance="coreWidth"]');
              coreWidthEl.value = '1.6';
              coreWidthEl.dispatchEvent(new Event('input', { bubbles: true }));
              const nodeSizeEl = panel.querySelector('input[data-appearance="nodeSize"]');
              nodeSizeEl.value = '125';
              nodeSizeEl.dispatchEvent(new Event('input', { bubbles: true }));

              const ringGapEl = panel.querySelector('input[data-appearance="ringGap"]');
              ringGapEl.value = '16';
              ringGapEl.dispatchEvent(new Event('input', { bubbles: true }));

              // Switch live back to Telemetry and verify round-trip storage survival.
              document.getElementById('miniViewTelemetry').click();
              await new Promise(r => requestAnimationFrame(r));
              const telemetryRoundTripSnap = inspectPanel();
              const roundTripState = {
                nsizeVal: document.getElementById('telemetryParam_NSIZE').value,
                krVal: document.getElementById('telemetryParam_KR').value,
                storedNetParams: JSON.parse(localStorage.getItem('oc-telemetry-netparams')),
                storedAppearance: JSON.parse(localStorage.getItem('oc-mini-appearance-v1')),
              };

              // Resetting appearance does NOT wipe oc-telemetry-netparams; resetting physics does NOT wipe oc-mini-appearance-v1.
              panel.querySelector('.mini-appearance-reset').click();
              const afterAppearanceReset = {
                storedAppearance: JSON.parse(localStorage.getItem('oc-mini-appearance-v1')),
                storedNetParams: JSON.parse(localStorage.getItem('oc-telemetry-netparams')),
              };
              const showRolesEl = panel.querySelector('input[data-appearance="showRoles"]');
              showRolesEl.checked = false;
              showRolesEl.dispatchEvent(new Event('input', { bubbles: true }));
              document.getElementById('telemetryPhysicsReset').click();
              const afterPhysicsReset = {
                storedAppearance: JSON.parse(localStorage.getItem('oc-mini-appearance-v1')),
                storedNetParams: localStorage.getItem('oc-telemetry-netparams'),
              };

              return {
                globalOrrery,
                realCoreKeys,
                telemetrySnap,
                hierarchySnap,
                focusSnap,
                telemetryRoundTripSnap,
                roundTripState,
                afterAppearanceReset,
                afterPhysicsReset,
              };
            })()"""
        )

        assert res["globalOrrery"] == {
            "hasPhysics": False,
            "hasDepth": False,
            "hasMailLinks": False,
            "hasMiniView": False,
            "visibleItems": [
                "Context rotation dry run",
                "Context rotation threshold (%)",
                "Multi-machine UI preview",
                "Recipient mention style",
                "Local machine label in mentions",
                "Phone graph mode",
                "Machines",
            ],
        }

        assert res["telemetrySnap"]["mode"] == "telemetry"
        assert res["telemetrySnap"]["open"] is True
        assert res["telemetrySnap"]["visible"] == ["Mini view", "Network depth", "Mail links", "roleSize", "showRoles", "Graph physics"]
        assert res["telemetrySnap"]["hidden"] == ["haloWidth", "haloOpacity", "coreWidth", "opacityFloor", "nodeSize", "nameSize", "ringGap"]
        assert res["telemetrySnap"]["visiblePhysicsKeys"] == res["realCoreKeys"]
        assert res["telemetrySnap"]["nodeSizeLabelCount"] == 1
        assert res["telemetrySnap"]["overflowY"] == "auto"
        assert res["telemetrySnap"]["withinViewport"] is True

        assert res["hierarchySnap"]["mode"] == "orrery"
        assert res["hierarchySnap"]["open"] is True
        assert res["hierarchySnap"]["visible"] == ["Mini view", "roleSize", "showRoles"]
        assert res["hierarchySnap"]["hidden"] == [
            "Network depth", "Mail links", "haloWidth", "haloOpacity", "coreWidth",
            "opacityFloor", "nodeSize", "nameSize", "ringGap", "Graph physics",
        ]
        assert res["hierarchySnap"]["visiblePhysicsKeys"] == []
        assert res["hierarchySnap"]["nodeSizeLabelCount"] == 0

        assert res["focusSnap"]["mode"] == "network"
        assert res["focusSnap"]["open"] is True
        assert res["focusSnap"]["visible"] == [
            "Mini view", "Network depth", "Mail links", "haloWidth", "haloOpacity", "coreWidth", "opacityFloor", "nodeSize", "nameSize", "roleSize", "ringGap", "showRoles",
        ]
        assert res["focusSnap"]["hidden"] == ["Graph physics"]
        assert res["focusSnap"]["visiblePhysicsKeys"] == []
        assert res["focusSnap"]["nodeSizeLabelCount"] == 1

        assert res["telemetryRoundTripSnap"]["visible"] == res["telemetrySnap"]["visible"]
        assert res["roundTripState"]["nsizeVal"] == "19"
        assert res["roundTripState"]["krVal"] == "4200"
        assert res["roundTripState"]["storedNetParams"]["NSIZE"] == 19
        assert res["roundTripState"]["storedNetParams"]["KR"] == 4200
        assert res["roundTripState"]["storedAppearance"]["coreWidth"] == 1.6
        assert res["roundTripState"]["storedAppearance"]["nodeSize"] == 125
        assert res["roundTripState"]["storedAppearance"]["ringGap"] == 16
        assert res["roundTripState"]["storedAppearance"]["roleSize"] == 145

        assert res["afterAppearanceReset"]["storedAppearance"]["nodeSize"] == 95
        assert res["afterAppearanceReset"]["storedAppearance"]["ringGap"] == 0
        assert res["afterAppearanceReset"]["storedAppearance"]["roleSize"] == 90
        assert res["afterAppearanceReset"]["storedAppearance"]["workingRingSpeed"] == 48
        assert res["afterAppearanceReset"]["storedNetParams"]["NSIZE"] == 19
        assert res["afterPhysicsReset"]["storedAppearance"]["showRoles"] is False
        assert res["afterPhysicsReset"]["storedNetParams"] is None
    finally:
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        loop_holder["loop"].call_soon_threadsafe(loop_holder["loop"].stop)
        t.join(timeout=5)
        shutil.rmtree(user_dir, ignore_errors=True)
