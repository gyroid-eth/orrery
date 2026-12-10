"""Tests for Cockpit Settings graph physics sliders and shared top-bar working/waiting counts."""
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

ORRERY_VIEW = BRIDGE / "orrery_view.js"
FIXTURE_JS = BRIDGE / "peer_fixture.js"
EFFECTS_JS = BRIDGE / "mail_graph_effects.js"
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


def _run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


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


def test_orrery_view_forwards_netparams_and_wakes_simulation_on_change():
    data = _run_node(
        f"""
        const fs = require('fs');
        const vm = require('vm');

        class FakeClassList {{
          constructor(el) {{ this.el = el; this.set = new Set(); }}
          add(...cls) {{ cls.filter(Boolean).forEach(c => this.set.add(c)); this.sync(); }}
          remove(...cls) {{ cls.filter(Boolean).forEach(c => this.set.delete(c)); this.sync(); }}
          toggle(c, force) {{
            const on = force === undefined ? !this.set.has(c) : Boolean(force);
            if (on) this.set.add(c); else this.set.delete(c);
            this.sync(); return on;
          }}
          contains(c) {{ return this.set.has(c); }}
          sync() {{ this.el.attrs.class = [...this.set].join(' '); }}
        }}
        class FakeEl {{
          constructor(tag, id = '') {{
            this.tagName = tag; this.id = id; this.attrs = {{}}; this.dataset = {{}};
            this.styles = {{}};
            this.style = {{
              setProperty: (k, v) => {{ this.styles[k] = String(v); }},
              removeProperty: k => {{ delete this.styles[k]; }},
              getPropertyValue: k => this.styles[k] || '',
            }};
            this.children = []; this.parentElement = null; this.listeners = new Map();
            this.classList = new FakeClassList(this); this.textContent = ''; this.hidden = false;
            this.clientWidth = 300; this.clientHeight = 200;
            this.offsetWidth = 300; this.offsetHeight = 200;
            this.scrollLeft = 0; this.scrollTop = 0; this.scrollWidth = 300; this.scrollHeight = 200;
            this.isConnected = true;
          }}
          get className() {{ return this.attrs.class || ''; }}
          set className(v) {{ this.setAttribute('class', v); }}
          setAttribute(k, v) {{
            this.attrs[k] = String(v);
            if (k === 'class') this.classList.set = new Set(String(v).split(/\\s+/).filter(Boolean));
            else if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
              this.dataset[prop] = String(v);
            }}
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k); }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          toggleAttribute(k, on) {{ if (on) this.attrs[k] = ''; else delete this.attrs[k]; }}
          appendChild(child) {{ child.parentElement = this; this.children.push(child); return child; }}
          append(...nodes) {{ nodes.forEach(n => this.appendChild(n)); }}
          prepend(child) {{ child.parentElement = this; this.children.unshift(child); }}
          insertBefore(child, ref) {{ child.parentElement = this; this.children.push(child); }}
          after() {{}}
          replaceChildren(...nodes) {{ this.children.forEach(c => {{ c.parentElement = null; }}); this.children = []; nodes.forEach(n => this.appendChild(n)); }}
          remove() {{}}
          addEventListener(type, fn) {{ if (!this.listeners.has(type)) this.listeners.set(type, []); this.listeners.get(type).push(fn); }}
          dispatchEvent(ev) {{
            ev.target = ev.target || this; ev.currentTarget = this;
            for (const fn of (this.listeners.get(ev.type) || []).slice()) fn(ev);
          }}
          matches(sel) {{ return sel.split(',').some(part => part.trim().startsWith('.') && this.classList.contains(part.trim().slice(1))); }}
          closest(sel) {{ let cur = this; while (cur) {{ if (cur.matches && cur.matches(sel)) return cur; cur = cur.parentElement; }} return null; }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{ for (const ch of node.children) {{ if (ch.matches(sel)) out.push(ch); walk(ch); }} }};
            walk(this); return out;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          get previousElementSibling() {{
            if (!this.parentElement) return null;
            const i = this.parentElement.children.indexOf(this);
            return i > 0 ? this.parentElement.children[i - 1] : null;
          }}
          get nextElementSibling() {{
            if (!this.parentElement) return null;
            const i = this.parentElement.children.indexOf(this);
            return i >= 0 && i + 1 < this.parentElement.children.length ? this.parentElement.children[i + 1] : null;
          }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: 300, bottom: 200, width: 300, height: 200 }}; }}
          insertAdjacentHTML() {{}}
          getScreenCTM() {{ return null; }}
        }}

        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const divider = new FakeEl('div', 'mailGraphDivider');
        const agentDetail = new FakeEl('div', 'agentDetail');
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const resetBtn = new FakeEl('button'); resetBtn.classList.add('mini-appearance-reset'); appearancePanel.append(resetBtn);
        const railHead = new FakeEl('header');
        railHead.classList.add('rail-head');
        mailRail.append(railHead, miniViewport, divider, agentDetail);
        miniViewport.append(miniScroll); miniScroll.append(miniSvg);
        for (const el of [miniViewport, miniSvg, mailRail, divider, agentDetail, appearancePanel]) byId.set(el.id, el);

        const docListeners = new Map();
        const document = {{
          documentElement: new FakeEl('html'),
          hidden: false, activeElement: null, head: new FakeEl('head'), body: new FakeEl('body'),
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: () => ({{ width: 20 }}) }});
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener(t, fn) {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent(ev) {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
        }};

        let rafSeq = 0;
        const pendingRaf = new Map();
        const winListeners = new Map();
        const window = {{
          innerWidth: 1280, innerHeight: 800,
          matchMedia: () => ({{ matches: false }}),
          addEventListener(t, fn) {{ if (!winListeners.has(t)) winListeners.set(t, []); winListeners.get(t).push(fn); }},
          requestAnimationFrame: fn => {{ const id = ++rafSeq; pendingRaf.set(id, fn); return id; }},
          cancelAnimationFrame: id => {{ pendingRaf.delete(id); }},
        }};

        // Seed independent keys alongside oc-telemetry-netparams to verify isolation.
        const storage = new Map([
          ['agentdash.netparams', JSON.stringify({{ L: 999, MGAP: 999 }})],
          ['orrery.mobile.network', JSON.stringify({{ L: 888, MGAP: 888 }})],
          ['oc-telemetry-netparams', JSON.stringify({{ L: 145, MGAP: 260, XSPRING: 0.021 }})],
        ]);
        const localStorage = {{
          getItem: k => storage.has(k) ? storage.get(k) : null,
          setItem: (k, v) => storage.set(k, String(v)),
          removeItem: k => storage.delete(k),
        }};

        const OC = {{
          agents: () => [{{ name: 'Alpha', running: true, act_state: 'work' }}],
          activeAgent: () => 'Alpha',
          miniView: () => ({{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }}),
          lineageParent: new Map(),
          lineageHue: new Map(),
          mailBacklog: () => [],
          graphPendingAgents: () => [],
          pendingAgentAction: () => '',
          decodeRingValues: () => null,
          providerPresentation: () => ({{ provider: null, text: '', compactText: '', local: false }}),
          providerLogoSrc: () => '',
          jumpToAgent() {{}},
          bindMiniAgentDetail() {{}},
          syncMiniAgentDetail() {{}},
        }};
        window.OC = OC;

        const stepCalls = [];
        window.OrreryNetworkCore = {{
          defaults: {{ NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012, MGAP: 180, MREPEL: 4000, MCOHESION: 0.04, XLEN: 220, XSPRING: 0.008 }},
          parameters: [
            {{ key: 'L', label: 'Link length', min: 40, max: 240, step: 5, default: 110 }},
            {{ key: 'MGAP', label: 'Machine gap', min: 40, max: 400, step: 10, default: 180, multiMachine: true }},
            {{ key: 'XSPRING', label: 'Cross link spring', min: 0.001, max: 0.04, step: 0.001, default: 0.008, multiMachine: true }},
          ],
          createDefs() {{}},
          buildElements(svg, gmap, _e, _s, opts) {{
            const els = {{ node: new Map(), edge: [], badge: [] }};
            for (const [name, g] of gmap) {{
              const grp = opts.render(name, g);
              svg.appendChild(grp);
              els.node.set(name, {{ grp }});
            }}
            return els;
          }},
          step(_gmap, _gedges, _gspawn, _dims, params, simCool) {{
            stepCalls.push({{ params: {{ ...params }}, simCool }});
            return simCool > 0.2 ? 0.5 : 0.05;
          }},
          separateNodes() {{ return 0.05; }},
          paint() {{}},
          fit() {{ return {{ k: 1, vx: 0, vy: 0 }}; }},
        }};
        window.OrreryNetworkNode = {{
          render(name) {{
            const grp = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            grp.setAttribute('class', 'node run');
            return grp;
          }},
        }};

        const sandbox = {{
          window, document, localStorage, console, Math, Date, Map, Set, Array, Object, Number, String, Boolean, JSON, Promise, Error,
          AbortController, URLSearchParams,
          setTimeout: (fn, ms) => 1,
          clearTimeout() {{}},
          queueMicrotask,
          performance: {{ now: () => Date.now() }},
          getComputedStyle: () => ({{ getPropertyValue: () => '' }}),
          CustomEvent: function(type, init) {{ this.type = type; this.detail = init && init.detail; }},
          Event: function(type) {{ this.type = type; }},
          ResizeObserver: function() {{ this.observe = () => {{}}; }},
          MutationObserver: function() {{ this.observe = () => {{}}; }},
          requestAnimationFrame: window.requestAnimationFrame,
          cancelAnimationFrame: window.cancelAnimationFrame,
          fetch: () => Promise.resolve({{ ok: false, json: () => Promise.resolve(null) }}),
          CSS: {{ escape: s => String(s) }},
        }};
        sandbox.globalThis = sandbox;
        sandbox.window.document = document;
        sandbox.window.localStorage = localStorage;

        vm.createContext(sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(FIXTURE_JS))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(EFFECTS_JS))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY_VIEW))}, 'utf8'), sandbox);

        const initialStepParams = stepCalls[stepCalls.length - 1].params;

        // Drain simulation until settled (running === false).
        let guard = 0;
        while (pendingRaf.size && guard < 250) {{
          const [[id, fn]] = [...pendingRaf.entries()];
          pendingRaf.delete(id);
          fn();
          guard++;
        }}
        const settledState = sandbox.window.OrreryRail.telemetryState();

        // Update oc-telemetry-netparams and dispatch oc:telemetry-netparams: must wake sim immediately!
        localStorage.setItem('oc-telemetry-netparams', JSON.stringify({{ L: 175, MGAP: 310, MREPEL: 6200, MCOHESION: 0.08, XLEN: 290, XSPRING: 0.019 }}));
        document.dispatchEvent(new sandbox.CustomEvent('oc:telemetry-netparams', {{
          detail: {{ params: {{ L: 175, MGAP: 310, MREPEL: 6200, MCOHESION: 0.08, XLEN: 290, XSPRING: 0.019 }}, reset: false }},
        }}));
        const wokenState = sandbox.window.OrreryRail.telemetryState();
        const [[wakeId, wakeFn]] = [...pendingRaf.entries()];
        pendingRaf.delete(wakeId);
        wakeFn();
        const afterWakeStep = stepCalls[stepCalls.length - 1].params;

        console.log(JSON.stringify({{
          initialStepParams,
          settledRunning: settledState.running,
          wokenRunning: wokenState.running,
          wokenCool: wokenState.simCool,
          afterWakeStep,
          agentdashUntouched: JSON.parse(localStorage.getItem('agentdash.netparams')),
          mobileUntouched: JSON.parse(localStorage.getItem('orrery.mobile.network')),
        }}));
        """
    )

    assert data["initialStepParams"]["L"] == 145
    assert data["initialStepParams"]["MGAP"] == 260
    assert data["initialStepParams"]["XSPRING"] == 0.021
    assert data["settledRunning"] is False
    assert data["wokenRunning"] is True
    assert data["wokenCool"] == 1
    assert data["afterWakeStep"]["L"] == 175
    assert data["afterWakeStep"]["MGAP"] == 310
    assert data["afterWakeStep"]["MREPEL"] == 6200
    assert data["afterWakeStep"]["MCOHESION"] == 0.08
    assert data["afterWakeStep"]["XLEN"] == 290
    assert data["afterWakeStep"]["XSPRING"] == 0.019
    assert data["agentdashUntouched"] == {"L": 999, "MGAP": 999}
    assert data["mobileUntouched"] == {"L": 888, "MGAP": 888}


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_cockpit_settings_physics_sliders_and_shared_crew_counts(tmp_path, monkeypatch):
    from aiohttp import ClientSession, web
    import orrery_backend as ob

    snapshot_mode = {"value": "multi"}
    local_agents_state = {
        "agents": [
            {"name": "Alpha", "running": True, "act_state": "wait", "program": "codex-cli", "provider": "openai"},
            {"name": "Beta", "running": True, "act_state": "work", "program": "claude-code", "provider": "anthropic"},
        ]
    }
    core_gate: dict[str, asyncio.Event] = {}

    def build_snapshot():
        mode = snapshot_mode["value"]
        if mode == "unconfigured":
            return {"configured": False}
        if mode == "single":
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
                {"mail_instance_id": "inst-b", "agent_id": "4", "name": "Delta", "isLocal": False, "shareable": True, "running": True, "act_state": "ask"},
                {"mail_instance_id": "inst-b", "agent_id": "5", "name": "Epsilon", "isLocal": False, "shareable": True, "running": False, "act_state": "work"},
            ],
            "messages": [],
        }

    network_core_js = """
    (function(root){
      const defaults = {
        NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012, FRAME: 0.25,
        MGAP: 72, MREPEL: 0.008, MCOHESION: 0.14, XLEN: 1.6, XSPRING: 0.25,
      };
      const parameters = [
        { key: 'L', label: 'Link length (core)', min: 40, max: 400, step: 5, default: 110 },
        { key: 'KR', label: 'Repulsion', min: 500, max: 10000, step: 100, default: 2600 },
        { key: 'GR', label: 'Gravity', min: 0, max: 0.05, step: 0.001, default: 0.012 },
        { key: 'KS', label: 'Spring', min: 0, max: 0.15, step: 0.005, default: 0.012 },
        { key: 'MGAP', label: 'Machine gap', min: 0, max: 240, step: 4, default: 72, multiMachine: true },
        { key: 'MREPEL', label: 'Machine repel', min: 0, max: 0.03, step: 0.001, default: 0.008, multiMachine: true },
        { key: 'MCOHESION', label: 'Cloud cohesion', min: 0, max: 0.5, step: 0.01, default: 0.14, multiMachine: true },
        { key: 'XLEN', label: 'Cross link length', min: 0.8, max: 3.5, step: 0.1, default: 1.6, multiMachine: true },
        { key: 'XSPRING', label: 'Cross link spring', min: 0, max: 1, step: 0.05, default: 0.25, multiMachine: true },
      ];
      root.__coreCalls = { summarize: 0, stepParams: [] };
      function summarizeAgentCounts(localAgents, peerSnapshot){
        root.__coreCalls.summarize++;
        let totalWorking = 0, totalWaiting = 0;
        let localWorking = 0, localWaiting = 0;
        for (const a of (Array.isArray(localAgents) ? localAgents : [])) {
          if (!a || !a.running) continue;
          if (a.act_state === 'work') { totalWorking++; localWorking++; } else { totalWaiting++; localWaiting++; }
        }
        const groups = [{ isLocal: true, working: localWorking, waiting: localWaiting }];
        const machines = Array.isArray(peerSnapshot && peerSnapshot.machines) ? peerSnapshot.machines : [];
        const multiMachine = Boolean(peerSnapshot && peerSnapshot.configured !== false && machines.length >= 2);
        if (multiMachine) {
          let remoteWorking = 0, remoteWaiting = 0;
          for (const a of (Array.isArray(peerSnapshot.agents) ? peerSnapshot.agents : [])) {
            if (!a || a.isLocal !== false || !a.running) continue;
            if (a.act_state === 'work') { totalWorking++; remoteWorking++; } else { totalWaiting++; remoteWaiting++; }
          }
          groups.push({ isLocal: false, working: remoteWorking, waiting: remoteWaiting });
        }
        return { multiMachine, totalWorking, totalWaiting, groups };
      }
      root.OrreryNetworkCore = {
        defaults,
        parameters,
        tuning: {
          format(param, value){ return String(value); },
        },
        summarizeAgentCounts,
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
          const els = { node: new Map(), edge: [], badge: [] };
          for (const [name, g] of gmap) {
            const grp = opts.render(name, g);
            svg.appendChild(grp);
            els.node.set(name, { grp });
          }
          return els;
        },
        step(_gmap, _e, _s, _d, params, simCool){
          root.__coreCalls.stepParams.push({ ...params });
          return simCool > 0.2 ? 0.5 : 0.05;
        },
        separateNodes(){ return 0.05; },
        paint(){},
        fit(){ return { k: 1, vx: 0, vy: 0 }; },
      };
    })(window);
    """

    network_node_js = """
    window.OrreryNetworkNode = {
      render(name){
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
                return web.json_response({"ok": True, "agents": local_agents_state["agents"]})

            async def dash_peer_snapshot(_r):
                return web.json_response(build_snapshot())

            async def dash_peer_style(_r):
                return web.json_response({"configured": False, "machine": None, "style": None, "auto_style": None})

            async def dash_graph(_r):
                return web.json_response({"nodes": local_agents_state["agents"], "links": [], "spawn": []})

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
    user_dir = tempfile.mkdtemp(prefix="orrery-physics-counts-")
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
    deadline = time.time() + 45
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
        # 1. Hold network_core.js before load: counts must not update and physics table stays hidden until core loads.
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            ready = cdp.eval(
                "document.readyState !== 'loading' && Boolean(window.OC && window.OrreryRail && document.getElementById('telemetryPhysicsSettings') && window.OC.agents().length >= 2)"
            )
            if ready:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Cockpit did not finish loading")

        preload = cdp.eval(
            """({
              coreLoaded: Boolean(window.OrreryNetworkCore),
              crewWork: document.getElementById('crewWork').textContent,
              crewWait: document.getElementById('crewWait').textContent,
              physicsHidden: document.getElementById('telemetryPhysicsSettings').hidden,
              sliderCount: document.querySelectorAll('#telemetryPhysicsSettings input[type="range"]').length,
            })"""
        )
        assert preload == {
            "coreLoaded": False,
            "crewWork": "0",
            "crewWait": "0",
            "physicsHidden": True,
            "sliderCount": 0,
        }

        # 2. Release network_core.js: oc:telemetry-core-ready triggers summarizeAgentCounts and builds the physics table.
        loop_holder["loop"].call_soon_threadsafe(core_gate["event"].set)
        deadline = time.time() + 10
        while time.time() < deadline:
            counts = cdp.eval(
                "({core: Boolean(window.OrreryNetworkCore), "
                "w: document.getElementById('crewWork').textContent, "
                "wt: document.getElementById('crewWait').textContent, "
                "physicsHidden: document.getElementById('telemetryPhysicsSettings').hidden, "
                "multi: document.querySelectorAll('#telemetryPhysicsSettings [data-multimachine-param=\"1\"]:not([hidden])').length, "
                "lLabel: document.querySelector('#telemetryPhysicsSettings label[for=\"telemetryParam_L\"]')?.textContent})"
            )
            if counts == {"core": True, "w": "2", "wt": "2", "physicsHidden": False, "multi": 5, "lLabel": "Link length (core)"}:
                break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Post-core counts/sliders unexpected: {counts}")

        # 3. Open miniAppearancePanel -> Telemetry mode and verify slider persistence, Reset, and step() forwarding.
        settings_res = cdp.eval(
            """(async () => {
              localStorage.setItem('agentdash.netparams', JSON.stringify({ L: 55, MGAP: 77 }));
              localStorage.setItem('orrery.mobile.network', JSON.stringify({ L: 66, MGAP: 88 }));
              window.OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
              await new Promise(r => setTimeout(r, 250));

              // The mini view now opens in Telemetry; check Focus first, then switch back.
              document.getElementById('miniViewNetwork').checked = true;
              document.getElementById('miniViewNetwork').dispatchEvent(new Event('change', { bubbles: true }));
              await new Promise(r => setTimeout(r, 100));
              const corePresent = Boolean(window.OrreryNetworkCore);
              const physicsHiddenBeforeTelemetry = document.getElementById('telemetryPhysicsSettings').hidden;
              const keys = [...document.querySelectorAll('#telemetryPhysicsSettings .telemetry-physics-param[data-param-key]')].map(el => el.dataset.paramKey);
              const lLabelAfterCore = document.querySelector('#telemetryPhysicsSettings label[for="telemetryParam_L"]')?.textContent;

              // Switch mini view to telemetry so physics simulation and sliders become active.
              document.getElementById('miniViewTelemetry').checked = true;
              document.getElementById('miniViewTelemetry').dispatchEvent(new Event('change', { bubbles: true }));
              await new Promise(r => setTimeout(r, 200));

              const physicsHiddenInTelemetry = document.getElementById('telemetryPhysicsSettings').hidden;
              const visibleMulti = [...document.querySelectorAll('#telemetryPhysicsSettings .telemetry-physics-param[data-multimachine-param="1"]')].filter(el => !el.hidden).map(el => el.dataset.paramKey);

              const stepsBeforeSlider = window.__coreCalls.stepParams.length;
              const mgapInput = document.getElementById('telemetryParam_MGAP');
              mgapInput.value = '160';
              mgapInput.dispatchEvent(new Event('input', { bubbles: true }));
              await new Promise(r => setTimeout(r, 150));

              const storedAfterInput = JSON.parse(localStorage.getItem('oc-telemetry-netparams'));
              const stepsAfterSlider = window.__coreCalls.stepParams.length;
              const lastStepParams = window.__coreCalls.stepParams[window.__coreCalls.stepParams.length - 1];

              // Reset button restores defaults and clears oc-telemetry-netparams.
              document.getElementById('telemetryPhysicsReset').click();
              await new Promise(r => setTimeout(r, 150));

              return {
                corePresent,
                physicsHiddenBeforeTelemetry,
                physicsHiddenInTelemetry,
                keys,
                lLabelAfterCore,
                visibleMulti,
                storedAfterInput,
                stepAdvanced: stepsAfterSlider > stepsBeforeSlider,
                lastStepMgap: lastStepParams && lastStepParams.MGAP,
                storedAfterReset: localStorage.getItem('oc-telemetry-netparams'),
                mgapAfterReset: document.getElementById('telemetryParam_MGAP').value,
                agentdashIntact: JSON.parse(localStorage.getItem('agentdash.netparams')),
                mobileIntact: JSON.parse(localStorage.getItem('orrery.mobile.network')),
                summarizeCalls: window.__coreCalls.summarize,
              };
            })()"""
        )
        assert settings_res["corePresent"] is True, settings_res
        assert settings_res["physicsHiddenBeforeTelemetry"] is True, settings_res
        assert settings_res["physicsHiddenInTelemetry"] is False, settings_res
        assert settings_res["keys"] == ["L", "KR", "GR", "KS", "MGAP", "MREPEL", "MCOHESION", "XLEN", "XSPRING"]
        assert settings_res["lLabelAfterCore"] == "Link length (core)"
        assert settings_res["visibleMulti"] == ["MGAP", "MREPEL", "MCOHESION", "XLEN", "XSPRING"]
        assert settings_res["storedAfterInput"]["MGAP"] == 160
        assert settings_res["stepAdvanced"] is True
        assert settings_res["lastStepMgap"] == 160
        assert settings_res["storedAfterReset"] is None
        assert settings_res["mgapAfterReset"] == "140"
        assert settings_res["agentdashIntact"] == {"L": 55, "MGAP": 77}
        assert settings_res["mobileIntact"] == {"L": 66, "MGAP": 88}
        assert settings_res["summarizeCalls"] >= 1

        # 3. Single-machine transition hides multiMachine sliders and switches crew counts to local-only.
        snapshot_mode["value"] = "single"
        single_res = cdp.eval(
            """(async () => {
              await pollPeerSnapshot();
              await new Promise(r => setTimeout(r, 120));
              return {
                crewWork: document.getElementById('crewWork').textContent,
                crewWait: document.getElementById('crewWait').textContent,
                hiddenMulti: [...document.querySelectorAll('#telemetryPhysicsSettings [data-multimachine-param="1"]')].filter(el => el.hidden).length,
                visibleMulti: [...document.querySelectorAll('#telemetryPhysicsSettings [data-multimachine-param="1"]')].filter(el => !el.hidden).length,
              };
            })()"""
        )
        assert single_res == {"crewWork": "1", "crewWait": "1", "hiddenMulti": 5, "visibleMulti": 0}

        # 4. Returning to multi-machine shows multiMachine sliders and immediately sums remote agents again.
        snapshot_mode["value"] = "multi"
        multi_again = cdp.eval(
            """(async () => {
              await pollPeerSnapshot();
              await new Promise(r => setTimeout(r, 120));
              // Also verify oc:agents recomputes immediately.
              document.dispatchEvent(new CustomEvent('oc:agents', {
                detail: {
                  agents: [
                    { name: 'Alpha', running: true, act_state: 'work' },
                    { name: 'Beta', running: true, act_state: 'work' },
                  ],
                },
              }));
              await new Promise(r => setTimeout(r, 40));
              return {
                crewWork: document.getElementById('crewWork').textContent,
                crewWait: document.getElementById('crewWait').textContent,
                visibleMulti: [...document.querySelectorAll('#telemetryPhysicsSettings [data-multimachine-param="1"]')].filter(el => !el.hidden).length,
              };
            })()"""
        )
        assert multi_again == {"crewWork": "3", "crewWait": "1", "visibleMulti": 5}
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


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_cockpit_focus_and_hierarchy_startup_counts_without_settings(tmp_path, monkeypatch):
    from aiohttp import ClientSession, web
    import orrery_backend as ob

    local_agents = [
        {"name": "Alpha", "running": True, "act_state": "work", "program": "codex-cli", "provider": "openai"},
        {"name": "Beta", "running": True, "act_state": "wait", "program": "claude-code", "provider": "anthropic"},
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
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "Alpha", "isLocal": True, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-a", "agent_id": "2", "name": "Beta", "isLocal": True, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "3", "name": "Gamma", "isLocal": False, "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "4", "name": "Delta", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "5", "name": "Epsilon", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "6", "name": "Zeta", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            {"mail_instance_id": "inst-b", "agent_id": "7", "name": "Eta", "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
        ],
        "messages": [],
    }

    network_core_js = """
    (function(root){
      root.OrreryNetworkCore = {
        defaults: { NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 },
        parameters: [],
        summarizeAgentCounts(localAgents, peerSnapshot){
          return {
            multiMachine: true,
            totalWorking: 2,
            totalWaiting: 5,
            groups: [
              { isLocal: true, working: 1, waiting: 1 },
              { isLocal: false, working: 1, waiting: 4 },
            ],
          };
        },
        createDefs(){},
        buildElements(){ return { node: new Map(), edge: [], badge: [] }; },
        step(){ return 0.05; },
        separateNodes(){ return 0.05; },
        paint(){},
        fit(){ return { k: 1, vx: 0, vy: 0 }; },
      };
    })(window);
    """

    network_node_js = "window.OrreryNetworkNode = { render(){ return document.createElementNS('http://www.w3.org/2000/svg', 'g'); } };\n"

    ready_event = threading.Event()
    loop_holder: dict = {}

    def server_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop

        async def start():
            async def dash_agents(_r):
                return web.json_response({"ok": True, "agents": local_agents})

            async def dash_peer_snapshot(_r):
                return web.json_response(peer_snapshot)

            async def dash_peer_style(_r):
                return web.json_response({"configured": False, "machine": None, "style": None, "auto_style": None})

            async def dash_graph(_r):
                return web.json_response({"nodes": local_agents, "links": [], "spawn": []})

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

            async def dash_network_core(_r):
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
            prefs_file = tmp_path / "prefs-startup.json"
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
    user_dir = tempfile.mkdtemp(prefix="orrery-startup-counts-")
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
    deadline = time.time() + 45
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
        # Telemetry view (default) startup WITHOUT opening Settings.
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        time.sleep(0.3)
        deadline = time.time() + 15
        focus_state = None
        while time.time() < deadline:
            ready = cdp.eval(
                "document.readyState !== 'loading' && Boolean(window.OC && window.OrreryRail)"
            )
            if ready:
                focus_state = cdp.eval(
                    "({"
                    "core: Boolean(window.OrreryNetworkCore),"
                    "mode: window.OC?.miniView?.()?.mode,"
                    "peerEnabled: Boolean(window.OrreryPeerFixture?.isEnabled?.()),"
                    "settingsOpen: Boolean(document.getElementById('settingsPopover')?.matches(':popover-open')),"
                    "work: document.getElementById('crewWork')?.textContent,"
                    "wait: document.getElementById('crewWait')?.textContent"
                    "})"
                )
                if (
                    focus_state
                    and focus_state.get("core") is True
                    and focus_state.get("peerEnabled") is True
                    and focus_state.get("work") == "2"
                    and focus_state.get("wait") == "5"
                ):
                    break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Focus startup counts did not update: {focus_state}")
        assert focus_state["mode"] == "telemetry"
        assert focus_state["settingsOpen"] is False

        # Hierarchy mode (orrery) startup WITHOUT opening Settings.
        cdp.eval(
            """(async () => {
              localStorage.setItem('oc-mini-view', 'orrery');
              await fetch('/telemetry/prefs', {
                method: 'PUT',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({set: {'oc-mini-view': 'orrery'}}),
              });
            })()"""
        )
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        time.sleep(0.3)
        deadline = time.time() + 15
        hierarchy_state = None
        while time.time() < deadline:
            ready = cdp.eval(
                "document.readyState !== 'loading' && Boolean(window.OC && window.OrreryRail)"
            )
            if ready:
                hierarchy_state = cdp.eval(
                    "({"
                    "core: Boolean(window.OrreryNetworkCore),"
                    "mode: window.OC?.miniView?.()?.mode,"
                    "settingsOpen: Boolean(document.getElementById('settingsPopover')?.matches(':popover-open')),"
                    "work: document.getElementById('crewWork')?.textContent,"
                    "wait: document.getElementById('crewWait')?.textContent"
                    "})"
                )
                if (
                    hierarchy_state
                    and hierarchy_state.get("core") is True
                    and hierarchy_state.get("mode") == "orrery"
                    and hierarchy_state.get("work") == "2"
                    and hierarchy_state.get("wait") == "5"
                ):
                    break
            time.sleep(0.1)
        else:
            raise AssertionError(f"Hierarchy startup counts did not update: {hierarchy_state}")
        assert hierarchy_state["settingsOpen"] is False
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


from test_conversation_review_regressions import cockpit  # noqa: E402


def test_cockpit_physics_sync_keeps_focused_edit_until_reopen_or_force(cockpit):
    js, wait, _, _, _ = cockpit
    js("""telemetryPhysicsParameters=()=>[
        {key:'L',label:'Spacing',min:20,max:100,step:1,default:55},
      ];
      OC.setMiniView('telemetry');
      localStorage.setItem('oc-telemetry-netparams',JSON.stringify({L:55}));
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));""")
    wait("OrreryRail.miniAppearanceOpen() && Boolean(document.getElementById('telemetryParam_L'))")
    focused = js("""(() => {
      const input=document.getElementById('telemetryParam_L');
      input.focus();
      localStorage.setItem('oc-telemetry-netparams',JSON.stringify({L:75}));
      OrreryRail.syncTelemetryPhysics();
      return [input.value,input.closest('.telemetry-physics-param').querySelector('output').textContent,
              document.activeElement===input];
    })()""")
    assert focused == ["55", "55", True]

    js("""OrreryRail.closeMiniAppearance();
      document.getElementById('gooAnchor').focus();""")
    wait("!OrreryRail.miniAppearanceOpen()")
    reopened = js("""(() => {
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
      const input=document.getElementById('telemetryParam_L');
      return [input.value,input.closest('.telemetry-physics-param').querySelector('output').textContent];
    })()""")
    assert reopened == ["75", "75"]

    forced = js("""(() => {
      const input=document.getElementById('telemetryParam_L');
      const output=input.closest('.telemetry-physics-param').querySelector('output');
      localStorage.setItem('oc-telemetry-netparams',JSON.stringify({L:55}));
      OrreryRail.syncTelemetryPhysics({forceValues:true});
      input.focus();
      const before=[input.value,output.textContent];
      localStorage.setItem('oc-telemetry-netparams',JSON.stringify({L:75}));
      OrreryRail.syncTelemetryPhysics({forceValues:true});
      return [before,[input.value,output.textContent],document.activeElement===input];
    })()""")
    assert forced == [["55", "55"], ["75", "75"], True]
