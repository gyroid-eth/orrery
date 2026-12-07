"""Tests for dynamic view-mode filtering in Settings -> Orrery (Hierarchy / Focus / Telemetry)."""
from __future__ import annotations

import asyncio
import json
import os
import re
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

COCKPIT_HTML = BRIDGE / "cockpit.html"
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


def test_cockpit_orrery_settings_markup_tags_mode_dependent_controls():
    html = COCKPIT_HTML.read_text(encoding="utf-8")
    start = html.index('<section data-settings-block="orrery"')
    end = html.index("</section>", start)
    orrery_block = html[start:end]

    assert re.search(
        r'<div class="settings-row" data-mini-view-modes="network,telemetry">\s*'
        r'<label class="settings-toggle-row" for="miniNetworkDepth">',
        orrery_block,
    )
    assert (
        '<div id="telemetryPhysicsSettings" data-settings-rows-host="telemetry-physics" '
        'data-mini-view-modes="telemetry" hidden></div>'
    ) in orrery_block
    assert ".settings-row[hidden],[data-settings-rows-host][hidden]{display:none}" in html


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_settings_orrery_filters_by_view_mode_and_preserves_saved_values(tmp_path, monkeypatch):
    from aiohttp import ClientSession, web
    import orrery_backend as ob

    snapshot_mode = {"value": "multi"}
    core_gate: dict[str, asyncio.Event] = {}

    def build_snapshot():
        if snapshot_mode["value"] == "single":
            return {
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
                ],
                "agents": [
                    {"mail_instance_id": "inst-a", "agent_id": "1", "name": "Alpha", "isLocal": True, "shareable": True, "running": True, "act_state": "wait"},
                    {"mail_instance_id": "inst-a", "agent_id": "2", "name": "Beta", "isLocal": True, "shareable": True, "running": True, "act_state": "work"},
                ],
                "messages": [],
            }
        return {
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

    network_core_js = """
    (function(root){
      const defaults = {
        NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012,
        MGAP: 72, MREPEL: 0.008, MCOHESION: 0.14, XLEN: 1.6, XSPRING: 0.25,
      };
      const parameters = {
        NSIZE: { label: 'Node size', min: 6, max: 28, step: 1, apply: 'repaint' },
        L: { label: 'Link distance', min: 40, max: 400, step: 5, apply: 'force' },
        LWMUL: { label: 'Link width', min: 0.5, max: 3, step: 0.1, apply: 'rebuild' },
        KR: { label: 'Repel force', min: 500, max: 10000, step: 100, apply: 'force' },
        GR: { label: 'Center gravity', min: 0, max: 0.05, step: 0.001, apply: 'force' },
        KS: { label: 'Link spring', min: 0, max: 0.15, step: 0.005, apply: 'force' },
        MGAP: { label: 'Machine gap', min: 0, max: 240, step: 4, apply: 'force', multiMachine: true },
        MREPEL: { label: 'Machine repel', min: 0, max: 0.03, step: 0.001, apply: 'force', multiMachine: true },
        MCOHESION: { label: 'Cloud cohesion', min: 0, max: 0.5, step: 0.01, apply: 'force', multiMachine: true },
        XLEN: { label: 'Cross link length', min: 0.8, max: 3.5, step: 0.1, apply: 'force', multiMachine: true },
        XSPRING: { label: 'Cross link spring', min: 0, max: 1, step: 0.05, apply: 'force', multiMachine: true },
      };
      const FMT_DECIMALS = { NSIZE: 0, L: 0, KR: 0, MGAP: 0, MCOHESION: 2, XSPRING: 2, GR: 3, KS: 3, MREPEL: 3 };
      function tuning(bindings) {
        const out = {};
        for (const [k, p] of Object.entries(parameters)) {
          out[k] = {
            ...(bindings && bindings[k] ? bindings[k] : {}),
            apply: p.apply,
            multiMachine: Boolean(p.multiMachine),
            fmt: v => (k === 'LWMUL' || k === 'XLEN') ? '\\u00d7' + v.toFixed(1) : v.toFixed(FMT_DECIMALS[k] ?? 0),
          };
        }
        return out;
      }
      root.__coreCalls = { widthMultipliers: [], paintNsizes: [] };
      root.OrreryNetworkCore = {
        defaults,
        parameters,
        tuning,
        summarizeAgentCounts(){ return { working: 2, waiting: 1 }; },
        createDefs(){},
        mergePeerSnapshot(nodes, edges, spawn, snap){
          const outNodes = (snap.agents || []).map(a => ({
            name: a.isLocal === false ? a.name + '@remote-box' : a.name,
            displayName: a.name,
            running: a.running !== false,
            actState: a.act_state || 'wait',
            machineId: a.mail_instance_id,
            isRemote: a.isLocal === false,
          }));
          return { active: true, nodes: outNodes, edges: edges.slice(), spawn: spawn.slice() };
        },
        buildElements(svg, gmap, _e, _s, opts){
          root.__coreCalls.widthMultipliers.push(opts && opts.widthMultiplier);
          const els = { node: new Map(), edge: [], badge: [] };
          for (const [name, g] of gmap) {
            const grp = opts.render(name, g);
            svg.appendChild(grp);
            els.node.set(name, { grp });
          }
          return els;
        },
        step(){ return 0.05; },
        separateNodes(){ return 0.05; },
        paint(_gmap, _els, nsize){ root.__coreCalls.paintNsizes.push(nsize); },
        fit(){ return { k: 1, vx: 0, vy: 0 }; },
      };
    })(window);
    """

    network_node_js = """
    window.OrreryNetworkNode = {
      render(){
        const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        g.setAttribute('class', 'node run');
        const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        c.setAttribute('class', 'ring'); c.setAttribute('r', '13');
        g.appendChild(c);
        return g;
      },
    };
    """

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
                        {"name": "Alpha", "running": True, "act_state": "wait", "program": "codex-cli", "provider": "openai"},
                        {"name": "Beta", "running": True, "act_state": "work", "program": "claude-code", "provider": "anthropic"},
                    ],
                })

            async def dash_peer_snapshot(_r):
                return web.json_response(build_snapshot())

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
                return web.Response(text="/* css */\n", content_type="text/css")

            async def dash_local_makers(_r):
                return web.Response(text="window.OrreryLocalModelMakers = window.OrreryLocalModelMakers || {};\n", content_type="application/javascript")

            async def dash_network_node(_r):
                return web.Response(text=network_node_js, content_type="application/javascript")

            core_gate["event"] = asyncio.Event()

            async def dash_network_core(_r):
                await core_gate["event"].wait()
                return web.Response(text=network_core_js, content_type="application/javascript")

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
    user_dir = tempfile.mkdtemp(prefix="orrery-view-mode-filter-")
    proc = subprocess.Popen(
        [
            CHROMIUM,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_dir}",
            "--window-size=1280,860",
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
                "document.readyState !== 'loading' && Boolean(window.OC && window.OrreryGoo && "
                "document.querySelector('#peerPreviewSettings > .settings-row') && "
                "document.querySelector('#peerMachinesSettings > .settings-row'))"
            )
            if ready:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Cockpit did not finish loading")

        # Release network_core.js so oc:telemetry-core-ready fires while still in default Focus ('network') mode.
        loop_holder["loop"].call_soon_threadsafe(core_gate["event"].set)
        deadline = time.time() + 10
        while time.time() < deadline:
            if cdp.eval("Boolean(window.OrreryNetworkCore) && document.querySelectorAll('#telemetryPhysicsSettings .telemetry-physics-param').length === 11"):
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Telemetry network core did not finish loading")

        res = cdp.eval(
            """(async () => {
              const section = document.querySelector('section[data-settings-block="orrery"]');
              const pop = document.getElementById('settingsPopover');
              pop.showPopover();
              document.querySelector('.settings-rail-item[data-block="orrery"]').click();
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              function isVisible(el) {
                if (!el || el.hidden || el.closest('[hidden]')) return false;
                return getComputedStyle(el).display !== 'none';
              }

              function snapshotControls() {
                const controls = [
                  ['Mini view', document.getElementById('miniViewNetwork')?.closest('.settings-row')],
                  ['Network depth', document.getElementById('miniNetworkDepth')?.closest('.settings-row')],
                  ['Mail links', document.getElementById('miniMailLinks')?.closest('.settings-row')],
                  ['Graph physics', document.getElementById('telemetryPhysicsSettings')],
                  ['Context rotation dry run', document.getElementById('contextRotationEnabled')?.closest('.settings-row')],
                  ['Context rotation threshold (%)', document.getElementById('contextRotationThreshold')?.closest('.settings-row')],
                  ['Multi-machine UI preview', document.getElementById('peerPreviewToggle')?.closest('.settings-row')],
                  ['Recipient mention style', document.getElementById('peerMentionStyleSelect')?.closest('.settings-row')],
                  ['Local machine label in mentions', document.getElementById('peerLocalBadgeSelect')?.closest('.settings-row')],
                  ['Phone graph mode', document.getElementById('peerPhoneGraphSelect')?.closest('.settings-row')],
                  ['Machines', document.getElementById('peerMachinesSettings')?.querySelector('.settings-row')],
                ];
                const visible = [];
                const hidden = [];
                for (const [name, el] of controls) {
                  if (isVisible(el)) visible.push(name);
                  else hidden.push(name);
                }
                const allPhysicsSliders = [...document.querySelectorAll('#telemetryPhysicsSettings .telemetry-physics-param')];
                const visiblePhysicsSliders = allPhysicsSliders.filter(isVisible).map(el => el.dataset.paramKey);
                const hiddenPhysicsSliders = allPhysicsSliders.filter(el => !isVisible(el)).map(el => el.dataset.paramKey);
                return {
                  mode: window.OC.miniView().mode,
                  visible,
                  hidden,
                  visiblePhysicsSliders,
                  hiddenPhysicsSliders,
                  physicsHostHiddenAttr: document.getElementById('telemetryPhysicsSettings').hidden,
                };
              }

              function switchViaSettings(modeId) {
                const el = document.getElementById(modeId);
                el.checked = true;
                el.dispatchEvent(new Event('change', { bubbles: true }));
              }

              // 1. Default Focus ('network') mode after core loaded with 2+ machines.
              // Also verify Machine boundary style (#peerCloudStyleSelect) is removed and stale dashed-contour still renders soft-hull.
              const cloudStyleSelectAbsent = document.getElementById('peerCloudStyleSelect') === null && document.querySelector('[data-peer-variant-row="cloudStyle"]') === null;
              localStorage.setItem('oc-settings-peer-cloud-style', 'dashed-contour');
              document.dispatchEvent(new CustomEvent('oc:prefs-changed', { detail: { keys: ['oc-settings-peer-cloud-style'] } }));
              await new Promise(r => requestAnimationFrame(r));
              const svgAfterStaleCloudPref = {
                prefCloudStyle: window.OrreryPeerFixture.getPreferences().cloudStyle,
                svgAttr: document.getElementById('orrery')?.dataset?.peerCloudStyle || null,
                softHullCount: document.querySelectorAll('#orrery .peer-cloud--soft-hull').length,
                dashedCount: document.querySelectorAll('#orrery .peer-cloud--dashed-contour').length,
                orbitCount: document.querySelectorAll('#orrery .peer-cloud--orbit-ring').length,
                bandCount: document.querySelectorAll('#orrery .peer-cloud--tinted-band').length,
              };
              const focusInitial = snapshotControls();

              // Set custom saved values in Focus mode before round-trips.
              const depthSel = document.getElementById('miniNetworkDepth');
              depthSel.value = '3';
              depthSel.dispatchEvent(new Event('change', { bubbles: true }));
              const phoneSel = document.getElementById('peerPhoneGraphSelect');
              phoneSel.value = 'hierarchy';
              phoneSel.dispatchEvent(new Event('change', { bubbles: true }));

              // 2. Switch via Settings -> Hierarchy ('orrery').
              switchViaSettings('miniViewOrrery');
              const hierarchyViaSettings = snapshotControls();
              await new Promise(r => requestAnimationFrame(r));
              const hierarchyCloudStyle = document.getElementById('orrery')?.dataset?.peerCloudStyle || null;

              // 3. Round-trip back via Settings -> Focus ('network'): saved values must remain intact.
              switchViaSettings('miniViewNetwork');
              const focusRoundTrip = snapshotControls();
              const focusValuesPreserved = {
                depthSelect: document.getElementById('miniNetworkDepth').value,
                depthStorage: localStorage.getItem('oc-mini-network-depth'),
                phoneSelect: document.getElementById('peerPhoneGraphSelect').value,
                phoneStorage: localStorage.getItem('oc-settings-peer-phone-graph'),
              };

              // 4. Switch via Settings -> Telemetry ('telemetry') with 2+ machines.
              switchViaSettings('miniViewTelemetry');
              const telemetryMulti = snapshotControls();
              const coreParamKeys = Object.keys(window.OrreryNetworkCore.parameters);
              const lwmulFormattedInitial = document.querySelector('#telemetryPhysicsSettings [data-param-key="LWMUL"] output')?.textContent;

              // Tune NSIZE, L, LWMUL, and MGAP sliders in Telemetry mode, verify live graph wiring, then round-trip telemetry -> orrery -> telemetry.
              const nsizeInput = document.getElementById('telemetryParam_NSIZE');
              nsizeInput.value = '22';
              nsizeInput.dispatchEvent(new Event('input', { bubbles: true }));
              const lwmulInput = document.getElementById('telemetryParam_LWMUL');
              lwmulInput.value = '2.2';
              lwmulInput.dispatchEvent(new Event('input', { bubbles: true }));
              const lInput = document.getElementById('telemetryParam_L');
              lInput.value = '165';
              lInput.dispatchEvent(new Event('input', { bubbles: true }));
              const mgapInput = document.getElementById('telemetryParam_MGAP');
              mgapInput.value = '140';
              mgapInput.dispatchEvent(new Event('input', { bubbles: true }));
              const liveGraphEffect = {
                lastNsizePainted: window.__coreCalls.paintNsizes[window.__coreCalls.paintNsizes.length - 1],
                lastWidthMultiplier: window.__coreCalls.widthMultipliers[window.__coreCalls.widthMultipliers.length - 1],
                lwmulFormattedUpdated: document.querySelector('#telemetryPhysicsSettings [data-param-key="LWMUL"] output')?.textContent,
              };

              switchViaSettings('miniViewOrrery');
              const hierarchyAfterTelemetry = snapshotControls();

              switchViaSettings('miniViewTelemetry');
              const telemetryRoundTrip = snapshotControls();
              const telemetryValuesPreserved = {
                nsizeValue: document.getElementById('telemetryParam_NSIZE').value,
                lwmulValue: document.getElementById('telemetryParam_LWMUL').value,
                lValue: document.getElementById('telemetryParam_L').value,
                mgapValue: document.getElementById('telemetryParam_MGAP').value,
                storedNetParams: JSON.parse(localStorage.getItem('oc-telemetry-netparams')),
                depthSelect: document.getElementById('miniNetworkDepth').value,
                phoneStorage: localStorage.getItem('oc-settings-peer-phone-graph'),
              };

              // 5. Switch via the mini-graph '...' (goo) menu view button: telemetry -> network -> orrery -> telemetry.
              async function clickGooViewAndWait(expectedMode) {
                document.getElementById('gooAnchor').click();
                const btn = [...document.querySelectorAll('#gooUI button')].find(b => (b.getAttribute('aria-label') || '').startsWith('Mini graph:'));
                btn.click();
                const deadline = performance.now() + 3000;
                while (window.OC.miniView().mode !== expectedMode && performance.now() < deadline) {
                  await new Promise(r => setTimeout(r, 25));
                }
              }
              await clickGooViewAndWait('network');
              const gooToFocus = snapshotControls();

              await clickGooViewAndWait('orrery');
              const gooToHierarchy = snapshotControls();

              await clickGooViewAndWait('telemetry');
              const gooToTelemetry = snapshotControls();

              // 6. Direct oc:mini-view, oc:prefs-changed, and storage event updates.
              document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'orrery', depth: 3, mailLinks: 'keep' } }));
              const directEventHierarchy = snapshotControls();

              localStorage.setItem('oc-mini-view', 'network');
              document.dispatchEvent(new CustomEvent('oc:prefs-changed', { detail: { keys: ['oc-mini-view'] } }));
              const prefsChangedFocus = snapshotControls();

              localStorage.setItem('oc-mini-view', 'telemetry');
              window.dispatchEvent(new StorageEvent('storage', { key: 'oc-mini-view', newValue: 'telemetry' }));
              const storageEventTelemetry = snapshotControls();

              // 7. Re-open settingsPopover in Hierarchy mode: visibility syncs on open.
              switchViaSettings('miniViewOrrery');
              pop.hidePopover();
              await new Promise(r => setTimeout(r, 40));
              pop.showPopover();
              await new Promise(r => setTimeout(r, 40));
              const reopenHierarchy = snapshotControls();

              // 8. Toggle Multi-machine UI preview OFF while in Telemetry -> back ON in Telemetry:
              // phoneGraph stays hidden in Telemetry even after oc:peer-preview-changed!
              switchViaSettings('miniViewTelemetry');
              const previewToggle = document.getElementById('peerPreviewToggle');
              previewToggle.checked = false;
              previewToggle.dispatchEvent(new Event('change', { bubbles: true }));
              const telemetryPreviewOff = snapshotControls();
              previewToggle.checked = true;
              previewToggle.dispatchEvent(new Event('change', { bubbles: true }));
              const telemetryPreviewOnAgain = snapshotControls();

              window.__snap = snapshotControls;
              return {
                cloudStyleSelectAbsent,
                svgAfterStaleCloudPref,
                hierarchyCloudStyle,
                focusInitial,
                hierarchyViaSettings,
                focusRoundTrip,
                focusValuesPreserved,
                telemetryMulti,
                coreParamKeys,
                lwmulFormattedInitial,
                liveGraphEffect,
                hierarchyAfterTelemetry,
                telemetryRoundTrip,
                telemetryValuesPreserved,
                gooToFocus,
                gooToHierarchy,
                gooToTelemetry,
                directEventHierarchy,
                prefsChangedFocus,
                storageEventTelemetry,
                reopenHierarchy,
                telemetryPreviewOff,
                telemetryPreviewOnAgain,
              };
            })()"""
        )

        expected_focus_visible = [
            "Mini view",
            "Network depth",
            "Mail links",
            "Context rotation dry run",
            "Context rotation threshold (%)",
            "Multi-machine UI preview",
            "Recipient mention style",
            "Local machine label in mentions",
            "Phone graph mode",
            "Machines",
        ]
        expected_focus_hidden = ["Graph physics"]

        expected_hierarchy_visible = [
            "Mini view",
            "Mail links",
            "Context rotation dry run",
            "Context rotation threshold (%)",
            "Multi-machine UI preview",
            "Recipient mention style",
            "Local machine label in mentions",
            "Phone graph mode",
            "Machines",
        ]
        expected_hierarchy_hidden = ["Network depth", "Graph physics"]

        expected_telemetry_visible = [
            "Mini view",
            "Network depth",
            "Mail links",
            "Graph physics",
            "Context rotation dry run",
            "Context rotation threshold (%)",
            "Multi-machine UI preview",
            "Recipient mention style",
            "Local machine label in mentions",
            "Machines",
        ]
        expected_telemetry_hidden = ["Phone graph mode"]

        assert res["cloudStyleSelectAbsent"] is True
        assert res["svgAfterStaleCloudPref"]["prefCloudStyle"] == "soft-hull"
        assert res["svgAfterStaleCloudPref"]["svgAttr"] == "soft-hull"
        assert res["svgAfterStaleCloudPref"]["softHullCount"] >= 1
        assert res["svgAfterStaleCloudPref"]["dashedCount"] == 0
        assert res["svgAfterStaleCloudPref"]["orbitCount"] == 0
        assert res["svgAfterStaleCloudPref"]["bandCount"] == 0
        assert res["hierarchyCloudStyle"] == "soft-hull"

        all_physics_keys = [
            "NSIZE", "L", "LWMUL", "KR", "GR", "KS",
            "MGAP", "MREPEL", "MCOHESION", "XLEN", "XSPRING",
        ]
        assert res["coreParamKeys"] == all_physics_keys
        assert res["lwmulFormattedInitial"] == "\u00d71.0"
        assert res["liveGraphEffect"] == {
            "lastNsizePainted": 22,
            "lastWidthMultiplier": 2.2,
            "lwmulFormattedUpdated": "\u00d72.2",
        }

        # Focus mode assertions
        for snap in (res["focusInitial"], res["focusRoundTrip"], res["gooToFocus"], res["prefsChangedFocus"]):
            assert snap["mode"] == "network"
            assert snap["visible"] == expected_focus_visible
            assert snap["hidden"] == expected_focus_hidden
            assert snap["physicsHostHiddenAttr"] is True
            assert snap["visiblePhysicsSliders"] == []
            assert snap["hiddenPhysicsSliders"] == all_physics_keys

        # Hierarchy mode assertions
        for snap in (
            res["hierarchyViaSettings"],
            res["hierarchyAfterTelemetry"],
            res["gooToHierarchy"],
            res["directEventHierarchy"],
            res["reopenHierarchy"],
        ):
            assert snap["mode"] == "orrery"
            assert snap["visible"] == expected_hierarchy_visible
            assert snap["hidden"] == expected_hierarchy_hidden
            assert snap["physicsHostHiddenAttr"] is True
            assert snap["visiblePhysicsSliders"] == []
            assert snap["hiddenPhysicsSliders"] == all_physics_keys

        # Telemetry (multi-machine) assertions
        for snap in (
            res["telemetryMulti"],
            res["telemetryRoundTrip"],
            res["gooToTelemetry"],
            res["storageEventTelemetry"],
            res["telemetryPreviewOnAgain"],
        ):
            assert snap["mode"] == "telemetry"
            assert snap["visible"] == expected_telemetry_visible
            assert snap["hidden"] == expected_telemetry_hidden
            assert snap["physicsHostHiddenAttr"] is False
            assert snap["visiblePhysicsSliders"] == all_physics_keys
            assert snap["hiddenPhysicsSliders"] == []

        # Preview OFF in Telemetry hides all 3 peer variant rows while keeping Graph physics visible
        assert res["telemetryPreviewOff"]["visible"] == [
            "Mini view",
            "Network depth",
            "Mail links",
            "Graph physics",
            "Context rotation dry run",
            "Context rotation threshold (%)",
            "Multi-machine UI preview",
            "Machines",
        ]
        assert res["telemetryPreviewOff"]["hidden"] == [
            "Recipient mention style",
            "Local machine label in mentions",
            "Phone graph mode",
        ]

        # Saved values preserved across round-trips
        assert res["focusValuesPreserved"] == {
            "depthSelect": "3",
            "depthStorage": "3",
            "phoneSelect": "hierarchy",
            "phoneStorage": "hierarchy",
        }
        assert res["telemetryValuesPreserved"]["nsizeValue"] == "22"
        assert res["telemetryValuesPreserved"]["lwmulValue"] == "2.2"
        assert res["telemetryValuesPreserved"]["lValue"] == "165"
        assert res["telemetryValuesPreserved"]["mgapValue"] == "140"
        assert res["telemetryValuesPreserved"]["storedNetParams"]["NSIZE"] == 22
        assert res["telemetryValuesPreserved"]["storedNetParams"]["LWMUL"] == 2.2
        assert res["telemetryValuesPreserved"]["storedNetParams"]["L"] == 165
        assert res["telemetryValuesPreserved"]["storedNetParams"]["MGAP"] == 140
        assert res["telemetryValuesPreserved"]["depthSelect"] == "3"
        assert res["telemetryValuesPreserved"]["phoneStorage"] == "hierarchy"

        # 9. Single-machine vs multi-machine inside Telemetry mode (and hidden in Focus/Hierarchy even with 1 or 2+ machines)
        snapshot_mode["value"] = "single"
        single_machine = cdp.eval(
            """(async () => {
              await pollPeerSnapshot();
              await new Promise(r => setTimeout(r, 80));
              const inTelemetrySingle = window.__snap();
              document.getElementById('miniViewNetwork').checked = true;
              document.getElementById('miniViewNetwork').dispatchEvent(new Event('change', { bubbles: true }));
              const inFocusSingle = window.__snap();
              return { inTelemetrySingle, inFocusSingle };
            })()"""
        )
        assert single_machine["inTelemetrySingle"]["mode"] == "telemetry"
        assert single_machine["inTelemetrySingle"]["physicsHostHiddenAttr"] is False
        assert single_machine["inTelemetrySingle"]["visiblePhysicsSliders"] == ["NSIZE", "L", "LWMUL", "KR", "GR", "KS"]
        assert single_machine["inTelemetrySingle"]["hiddenPhysicsSliders"] == ["MGAP", "MREPEL", "MCOHESION", "XLEN", "XSPRING"]
        assert single_machine["inFocusSingle"]["mode"] == "network"
        assert single_machine["inFocusSingle"]["physicsHostHiddenAttr"] is True
        assert single_machine["inFocusSingle"]["visiblePhysicsSliders"] == []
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
