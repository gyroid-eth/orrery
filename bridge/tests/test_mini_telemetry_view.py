"""Tests for the 3-option Mini view (Hierarchy / Focus / Telemetry) and static proxy."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT = BRIDGE / "cockpit.html"
GOO_MENU = BRIDGE / "goo_menu.js"
ORRERY_VIEW = BRIDGE / "orrery_view.js"
EFFECTS_JS = BRIDGE / "mail_graph_effects.js"
FIXTURE_JS = BRIDGE / "peer_fixture.js"
NODE = shutil.which("node")

sys.path.insert(0, str(BRIDGE))
import orrery_backend as ob  # noqa: E402


def run_node(script: str):
    if not NODE:
        pytest.skip("node not installed")
    result = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_telemetry_static_proxy_allowlist_and_traversal(monkeypatch):
    upstream_hits: list[str] = []
    files = {
        "network_core.js": "window.OrreryNetworkCore={ok:true};",
        "network_node.js": "window.OrreryNetworkNode={ok:true};",
        "local_model_makers.js": "window.OrreryLocalModelMakers={};",
        "secret.js": "should-never-be-served",
    }

    async def upstream_handler(request: web.Request) -> web.Response:
        upstream_hits.append(request.path)
        name = request.path.lstrip("/")
        if name in files:
            return web.Response(text=files[name], content_type="application/javascript")
        return web.Response(status=404, text="missing")

    async def scenario():
        upstream = web.Application()
        upstream.router.add_get("/{tail:.*}", upstream_handler)
        async with TestServer(upstream) as dash_server:
            monkeypatch.setattr(ob, "DASHBOARD_URL", str(dash_server.make_url("")).rstrip("/"))
            app = ob.create_app()
            async with TestClient(TestServer(app)) as client:
                for allowed in ("network_core.js", "network_node.js", "local_model_makers.js"):
                    resp = await client.get(f"/telemetry/static/{allowed}")
                    assert resp.status == 200, allowed
                    assert resp.headers["Content-Type"] == "application/javascript; charset=utf-8"
                    assert await resp.text() == files[allowed]

                for blocked in (
                    "/telemetry/static/secret.js",
                    "/telemetry/static/..%2fsecret.js",
                    "/telemetry/static/..%2Fnetwork_core.js",
                    "/telemetry/static/sub/network_core.js",
                    "/telemetry/static/network_core.js.bak",
                    "/telemetry/static/index.html",
                    "/telemetry/static/",
                ):
                    resp = await client.get(blocked)
                    assert resp.status == 404, blocked

    asyncio.run(scenario())
    non_api_hits = [p for p in upstream_hits if not p.startswith("/api/")]
    assert non_api_hits == ["/network_core.js", "/network_node.js", "/local_model_makers.js"]


def test_settings_orrery_three_mini_views_storage_and_cloud_css():
    html = COCKPIT.read_text(encoding="utf-8")
    menu = GOO_MENU.read_text(encoding="utf-8")

    start = html.index('<section data-settings-block="orrery"')
    end = html.index("</section>", start)
    orrery_block = html[start:end]
    choices = re.findall(
        r'<input id="([^"]+)" type="radio" name="miniView" value="([^"]+)">([^<]+)</label>',
        orrery_block,
    )
    assert choices == [
        ("miniViewOrrery", "orrery", "Hierarchy"),
        ("miniViewNetwork", "network", "Focus"),
        ("miniViewTelemetry", "telemetry", "Telemetry"),
    ]
    assert "Hierarchy shows agent families." in orrery_block
    assert "Focus centers the active tab" in orrery_block
    assert "Telemetry runs the live physics graph" in orrery_block

    # Dark & Light Soft Nebula tokens for network_core.js .peer-cloud elements.
    for token in (
        ".peer-clouds-layer{pointer-events:none}",
        ".peer-cloud.tone-local{--cloud-rgb:242,182,90;--cloud-ink:#f2b65a}",
        ".peer-cloud.tone-peer-a{--cloud-rgb:104,182,214;--cloud-ink:#68b6d6}",
        ".peer-cloud-pill{",
        'html[data-color-theme="light"] .peer-cloud.tone-local{--cloud-ink:#8a5608}',
        'html[data-color-theme="light"] .peer-cloud-pill{',
    ):
        assert token in html, token

    declarations = "\n".join((
        re.search(r"^const MINI_VIEW_STORAGE_KEY=.*$", html, re.M).group(),
        re.search(r"^let miniViewMode=.*$", html, re.M).group(),
        next(
            line for line in html.splitlines()
            if line.lstrip().startswith("if(localStorage.getItem(MINI_VIEW_STORAGE_KEY)")
        ),
        html[html.index("function setMiniViewMode("):html.index("function setMiniNetworkDepth(")],
        re.search(r"^function mode\(\).*?$", menu, re.M).group(),
        menu[menu.index("function graphDependent("):menu.index("function checkedFor(")],
        menu[menu.index("function toastLabel("):menu.index("function actionIcon(")],
    ))

    data = run_node(
        """
        const storage = new Map([['oc-mini-view', 'network']]);
        const localStorage = { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v) };
        const announceMiniView = () => {};
        const window = { OC: { miniView: () => ({ mode: miniViewMode }), setMiniView: m => setMiniViewMode(m) } };
        const mailState = () => ({});
        """
        + declarations
        + """
        const initial = { mode: mode(), title: titleFor('view'), toast: toastLabel('view'), stored: storage.get('oc-mini-view') };
        setMiniViewMode('telemetry');
        const telemetry = { mode: mode(), title: titleFor('view'), toast: toastLabel('view'), stored: storage.get('oc-mini-view') };
        setMiniViewMode('unknown-garbage');
        const fallback = { mode: mode(), stored: storage.get('oc-mini-view') };
        // Verify 3-mode cycle from goo_menu.js: network -> orrery -> telemetry -> network.
        const cycle = [];
        for (let i = 0; i < 3; i++) {
          const cur = mode();
          setMiniViewMode(cur === 'network' ? 'orrery' : cur === 'orrery' ? 'telemetry' : 'network');
          cycle.push([mode(), titleFor('view'), toastLabel('view')]);
        }
        console.log(JSON.stringify({ initial, telemetry, fallback, cycle }));
        """
    )
    assert data["initial"] == {
        "mode": "network",
        "title": "Mini graph: Focus",
        "toast": "Focus view",
        "stored": "network",
    }
    assert data["telemetry"] == {
        "mode": "telemetry",
        "title": "Mini graph: Telemetry",
        "toast": "Telemetry view",
        "stored": "telemetry",
    }
    assert data["fallback"] == {"mode": "network", "stored": "network"}
    assert data["cycle"] == [
        ["orrery", "Mini graph: Hierarchy", "Hierarchy view"],
        ["telemetry", "Mini graph: Telemetry", "Telemetry view"],
        ["network", "Mini graph: Focus", "Focus view"],
    ]


def test_telemetry_mode_filters_depth_before_physics_and_falls_back_gracefully():
    data = run_node(
        f"""
        const fs = require('fs');
        const vm = require('vm');

        // Minimal DOM harness for running orrery_view.js without a browser.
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
            this.tagName = tag;
            this.id = id;
            this.attrs = {{}};
            this.dataset = {{}};
            this.style = {{ setProperty(){{}}, removeProperty(){{}}, getPropertyValue(){{ return ''; }} }};
            this.children = [];
            this.parentElement = null;
            this.listeners = new Map();
            this.classList = new FakeClassList(this);
            this.textContent = '';
            this.hidden = false;
            this.clientWidth = 300;
            this.clientHeight = 200;
            this.offsetWidth = 300;
            this.offsetHeight = 200;
            this.scrollLeft = 0;
            this.scrollTop = 0;
            this.scrollWidth = 300;
            this.scrollHeight = 200;
            this.isConnected = true;
          }}
          setAttribute(k, v) {{
            this.attrs[k] = String(v);
            if (k === 'class') {{
              this.classList.set = new Set(String(v).split(/\\s+/).filter(Boolean));
            }} else if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
              this.dataset[prop] = String(v);
            }}
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k); }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          toggleAttribute(k, on) {{ if (on) this.attrs[k] = ''; else delete this.attrs[k]; }}
          appendChild(child) {{
            if (child.parentElement) {{
              const idx = child.parentElement.children.indexOf(child);
              if (idx >= 0) child.parentElement.children.splice(idx, 1);
            }}
            child.parentElement = this;
            this.children.push(child);
            return child;
          }}
          append(...nodes) {{ nodes.forEach(n => this.appendChild(n)); }}
          prepend(child) {{ child.parentElement = this; this.children.unshift(child); }}
          insertBefore(child, ref) {{
            child.parentElement = this;
            const idx = this.children.indexOf(ref);
            if (idx >= 0) this.children.splice(idx, 0, child);
            else this.children.push(child);
          }}
          replaceChildren(...nodes) {{
            this.children.forEach(c => {{ c.parentElement = null; }});
            this.children = [];
            nodes.forEach(n => this.appendChild(n));
          }}
          remove() {{
            if (!this.parentElement) return;
            const idx = this.parentElement.children.indexOf(this);
            if (idx >= 0) this.parentElement.children.splice(idx, 1);
            this.parentElement = null;
          }}
          addEventListener(type, fn) {{
            if (!this.listeners.has(type)) this.listeners.set(type, []);
            this.listeners.get(type).push(fn);
          }}
          dispatchEvent(ev) {{
            ev.target = ev.target || this;
            ev.currentTarget = this;
            for (const fn of (this.listeners.get(ev.type) || []).slice()) fn(ev);
          }}
          matches(sel) {{
            return sel.split(',').some(part => {{
              const s = part.trim();
              if (s.startsWith('.')) return this.classList.contains(s.slice(1));
              return false;
            }});
          }}
          closest(sel) {{
            let cur = this;
            while (cur) {{ if (cur.matches && cur.matches(sel)) return cur; cur = cur.parentElement; }}
            return null;
          }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{
              for (const child of node.children) {{
                if (child.matches(sel)) out.push(child);
                walk(child);
              }}
            }};
            walk(this);
            return out;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          contains(other) {{
            let cur = other;
            while (cur) {{ if (cur === this) return true; cur = cur.parentElement; }}
            return false;
          }}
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
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth, bottom: this.clientHeight, width: this.clientWidth, height: this.clientHeight }}; }}
          insertAdjacentHTML() {{}}
          getScreenCTM() {{ return null; }}
          focus() {{}}
        }}

        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const mailHead = new FakeEl('header');
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const head = new FakeEl('head');
        const body = new FakeEl('body');
        mailRail.append(mailHead, miniViewport);
        miniViewport.append(miniScroll);
        miniScroll.append(miniSvg);
        body.append(mailRail);
        for (const el of [miniViewport, miniSvg, mailRail, appearancePanel]) byId.set(el.id, el);
        // Stub minimal reset button inside appearance panel.
        const resetBtn = new FakeEl('button');
        resetBtn.classList.add('mini-appearance-reset');
        appearancePanel.append(resetBtn);

        const docListeners = new Map();
        const winListeners = new Map();
        const createdScripts = [];
        let failStaticScripts = false;

        const document = {{
          hidden: false,
          activeElement: null,
          head, body,
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: t => ({{ width: String(t).length * 6 }}) }});
            if (tag === 'script') {{
              createdScripts.push(el);
              setTimeout(() => {{
                if (failStaticScripts) el.dispatchEvent({{ type: 'error' }});
              }}, 0);
            }}
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: sel => {{
            if (sel.startsWith('script[data-telemetry-static=')) return null;
            return null;
          }},
          addEventListener(type, fn) {{
            if (!docListeners.has(type)) docListeners.set(type, []);
            docListeners.get(type).push(fn);
          }},
          dispatchEvent(ev) {{
            for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev);
          }},
        }};

        let rafSeq = 0;
        const pendingRaf = new Map();
        const cancelledRafs = [];
        let jumpedTo = [];

        const window = {{
          innerWidth: 1280,
          innerHeight: 800,
          matchMedia: () => ({{ matches: false }}),
          addEventListener(type, fn) {{
            if (!winListeners.has(type)) winListeners.set(type, []);
            winListeners.get(type).push(fn);
          }},
          requestAnimationFrame: fn => {{
            const id = ++rafSeq;
            pendingRaf.set(id, fn);
            return id;
          }},
          cancelAnimationFrame: id => {{
            if (pendingRaf.delete(id)) cancelledRafs.push(id);
          }},
        }};

        const storage = new Map();
        const localStorage = {{
          getItem: k => storage.has(k) ? storage.get(k) : null,
          setItem: (k, v) => storage.set(k, String(v)),
          removeItem: k => storage.delete(k),
        }};

        const lineageParent = new Map();
        const lineageHue = new Map();
        let activeAgentName = 'LocalCoord';
        let currentAgents = [
          {{ name: 'LocalCoord', running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic' }},
        ];
        const OC = {{
          agents: () => currentAgents,
          activeAgent: () => activeAgentName,
          miniView: () => ({{ mode: 'network', depth: 1, mailLinks: 'keep' }}),
          lineageParent,
          lineageHue,
          mailBacklog: () => [],
          graphPendingAgents: () => [],
          pendingAgentAction: () => '',
          decodeRingValues: () => null,
          providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
          providerLogoSrc: () => '',
          jumpToAgent: name => jumpedTo.push(name),
          peer: {{ openMailForParty: () => {{}} }},
        }};
        window.OC = OC;

        const unrefTimeout = (fn, ms) => {{ const t = setTimeout(fn, ms); if (t && t.unref) t.unref(); return t; }};
        const sandbox = {{
          window, document, localStorage, console, Math, Date, Map, Set, Array, Object, Number, String, Boolean, JSON, Promise, Error,
          AbortController, URLSearchParams,
          setTimeout: unrefTimeout, clearTimeout, queueMicrotask,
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

        // Spy on OrreryNetworkCore and OrreryNetworkNode to prove filtering runs BEFORE physics.
        const coreLog = {{ merge: [], step: [], separate: [], build: [], paint: [], fit: [] }};
        sandbox.window.OrreryNetworkCore = {{
          defaults: {{ NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 }},
          createDefs(svg) {{ svg.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'defs')); }},
          mergePeerSnapshot(nodes, edges, spawn, peerSnap) {{
            coreLog.merge.push({{
              localInput: nodes.map(n => n.name).sort(),
              snapAgents: (peerSnap.agents || []).map(a => a.name).sort(),
              snapMachines: (peerSnap.machines || []).map(m => m.name).sort(),
            }});
            const machinesById = new Map((peerSnap.machines || []).map(m => [m.id || m.mail_instance_id, m]));
            const outNodes = [];
            const keyToName = new Map();
            const seen = new Set();
            for (const a of (peerSnap.agents || [])) {{
              const m = machinesById.get(a.machine_id || a.mail_instance_id) || {{}};
              const isRemote = a.isLocal === false;
              const nm = isRemote ? (a.qualified_name || `${{a.name}}@${{m.slug || 'peer'}}`) : a.name;
              const pk = a.party_key || `v1:${{a.mail_instance_id}}:${{a.agent_id}}`;
              keyToName.set(pk, nm);
              if (seen.has(nm)) continue;
              seen.add(nm);
              outNodes.push({{
                name: nm,
                displayName: a.name,
                running: a.running !== false,
                actState: a.act_state || 'wait',
                machineId: m.id || a.machine_id || '',
                machineName: m.name || '',
                machineGlyph: m.glyph || '',
                machineTone: m.tone_token || (isRemote ? 'peer-a' : 'local'),
                isRemote,
              }});
            }}
            const outEdges = edges.slice();
            for (const msg of (peerSnap.messages || [])) {{
              const sKey = msg.sender_party && msg.sender_party.party_key;
              const sName = keyToName.get(sKey);
              for (const rec of (msg.recipients || [])) {{
                const tName = keyToName.get(rec.party_key);
                if (sName && tName && sName !== tName) outEdges.push({{ source: sName, target: tName, count: 1 }});
              }}
            }}
            return {{ active: true, nodes: outNodes, edges: outEdges, spawn: spawn.slice() }};
          }},
          buildElements(svg, gmap, gedges, gspawn, options) {{
            coreLog.build.push([...gmap.keys()].sort());
            coreLog.buildMeta = [...gmap.values()].map(g => ({{
              name: g.name,
              machineId: g.machineId || null,
              machineName: g.machineName || null,
              isRemote: Boolean(g.isRemote),
            }}));
            const els = {{ node: new Map(), edge: [], badge: [] }};
            for (const [name, g] of gmap) {{
              const grp = options.render(name, g);
              for (const [evName, cb] of Object.entries(options.events || {{}})) {{
                grp.addEventListener(evName, ev => cb(ev, name));
              }}
              svg.appendChild(grp);
              els.node.set(name, {{ grp }});
            }}
            return els;
          }},
          step(gmap, _gedges, _gspawn, _dims, _params, simCool) {{
            coreLog.step.push({{ nodes: [...gmap.keys()].sort(), simCool }});
            return simCool > 0.2 ? 0.5 : 0.05;
          }},
          separateNodes(gmap) {{
            coreLog.separate.push([...gmap.keys()].sort());
            return 0.05;
          }},
          paint(gmap, gEls) {{
            coreLog.paint.push([...gmap.keys()].sort());
          }},
          fit(gmap) {{
            coreLog.fit.push([...gmap.keys()].sort());
            return {{ k: 1, vx: 0, vy: 0 }};
          }},
        }};
        sandbox.window.OrreryNetworkNode = {{
          render(name) {{
            const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            g.setAttribute('class', 'node run');
            const tx = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            tx.textContent = name;
            g.appendChild(tx);
            return g;
          }},
        }};

        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY_VIEW))}, 'utf8'), sandbox);

        // 1) Multi-machine peer graph: 1-hop vs 2-hop filtering BEFORE OrreryNetworkCore.
        const F = sandbox.window.OrreryPeerFixture;
        F.setEnabled(true);
        F.setLiveSnapshot({{
          configured: true,
          synthetic: false,
          machines: [
            {{ id: 'inst-a', mail_instance_id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'inst-b', mail_instance_id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '▲', tone_token: 'peer-a', isLocal: false, shareable: true }},
            {{ id: 'inst-c', mail_instance_id: 'inst-c', name: 'node-c', slug: 'node-c', glyph: '●', tone_token: 'peer-b', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'inst-a', agent_id: '1', name: 'LocalCoord', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'inst-b', agent_id: '2', name: 'RemoteHop1', isLocal: false, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'inst-b', agent_id: '3', name: 'RemoteHop2', parent_agent: 'RemoteHop1', isLocal: false, shareable: true, running: true, act_state: 'wait' }},
            {{ mail_instance_id: 'inst-b', agent_id: '4', name: 'RemoteHop3', parent_agent: 'RemoteHop2', isLocal: false, shareable: true, running: true, act_state: 'wait' }},
            {{ mail_instance_id: 'inst-c', agent_id: '5', name: 'IsolatedRemote', isLocal: false, shareable: true, running: true, act_state: 'idle' }},
          ],
          messages: [
            {{
              id: 'm-cross-1',
              delivery_state: 'delivered',
              shareable: true,
              sender_party: {{ party: {{ v: 1, mail_instance_id: 'inst-a', agent_id: '1' }}, party_key: 'v1:inst-a:1', name: 'LocalCoord', isLocal: true }},
              recipients: [{{ party: {{ v: 1, mail_instance_id: 'inst-b', agent_id: '2' }}, party_key: 'v1:inst-b:2', name: 'RemoteHop1', isLocal: false }}],
              subject: 'Cross hop',
              ts: 1765000100,
            }},
          ],
        }});

        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 1, mailLinks: 'keep' }} }}));
        const hop1State = sandbox.window.OrreryRail.telemetryState();
        const hop1Aria = miniSvg.getAttribute('aria-label');
        const hop1LastMerge = coreLog.merge[coreLog.merge.length - 1];
        const hop1LastBuild = coreLog.build[coreLog.build.length - 1];
        const hop1LastStep = coreLog.step[coreLog.step.length - 1];

        // Drain rAF ticks and verify simulation cools down and stops automatically.
        let ticks = 0;
        while (pendingRaf.size && ticks < 200) {{
          const [[id, fn]] = [...pendingRaf.entries()];
          pendingRaf.delete(id);
          fn();
          ticks++;
        }}
        const settledRunning = sandbox.window.OrreryRail.telemetryState().running;

        // Verify clicking local node triggers OC.jumpToAgent.
        const localNodeEl = miniSvg.querySelectorAll('.node').find(el => el.dataset.agent === 'LocalCoord');
        localNodeEl.dispatchEvent({{ type: 'click', stopPropagation() {{}} }});

        // Switch to depth=2 and verify RemoteHop2 enters while RemoteHop3 & IsolatedRemote stay excluded.
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }} }}));
        const hop2State = sandbox.window.OrreryRail.telemetryState();
        const hop2LastMerge = coreLog.merge[coreLog.merge.length - 1];
        const hadPendingBeforeSwitch = pendingRaf.size > 0;

        // Switching away from telemetry must immediately cancel rAF.
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 2, mailLinks: 'keep' }} }}));
        const afterSwitchState = sandbox.window.OrreryRail.telemetryState();
        const pendingAfterSwitch = pendingRaf.size;

        // 1b) Local-only filtered Telemetry graph (depth=1 excludes RemoteHop2): skips mergePeerSnapshot & emits no machine metadata.
        currentAgents = [
          {{ name: 'LocalCoord', running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic' }},
          {{ name: 'LocalChild', parent_agent: 'LocalCoord', running: true, act_state: 'wait', program: 'codex-cli', provider: 'openai' }},
        ];
        lineageParent.set('LocalChild', 'LocalCoord');
        document.dispatchEvent(new sandbox.CustomEvent('oc:agents', {{ detail: {{ agents: currentAgents }} }}));
        F.setLiveSnapshot({{
          configured: true,
          synthetic: false,
          machines: [
            {{ id: 'inst-a', mail_instance_id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'inst-b', mail_instance_id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '▲', tone_token: 'peer-a', isLocal: false, shareable: true }},
            {{ id: 'inst-c', mail_instance_id: 'inst-c', name: 'node-c', slug: 'node-c', glyph: '●', tone_token: 'peer-b', isLocal: false, shareable: true, connection: {{ state: 'offline', label: 'Offline' }} }},
          ],
          agents: [
            {{ mail_instance_id: 'inst-a', agent_id: '1', name: 'LocalCoord', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'inst-a', agent_id: '2', name: 'LocalChild', parent_agent: 'LocalCoord', isLocal: true, shareable: true, running: true, act_state: 'wait' }},
            {{ mail_instance_id: 'inst-b', agent_id: '3', name: 'RemoteHop2', isLocal: false, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'inst-c', agent_id: '4', name: 'IsolatedRemote', isLocal: false, shareable: true, running: false, act_state: 'idle' }},
          ],
          messages: [
            {{
              id: 'm-hop2-only',
              delivery_state: 'delivered',
              shareable: true,
              sender_party: {{ party: {{ v: 1, mail_instance_id: 'inst-a', agent_id: '2' }}, party_key: 'v1:inst-a:2', name: 'LocalChild', isLocal: true }},
              recipients: [{{ party: {{ v: 1, mail_instance_id: 'inst-b', agent_id: '3' }}, party_key: 'v1:inst-b:3', name: 'RemoteHop2', isLocal: false }}],
              subject: 'Two hops',
              ts: 1765000200,
            }},
          ],
        }});
        const mergesBeforeLocalTelemetry = coreLog.merge.length;
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 1, mailLinks: 'keep' }} }}));
        const localFilteredTelemetry = {{
          mergeCountDelta: coreLog.merge.length - mergesBeforeLocalTelemetry,
          nodeNames: sandbox.window.OrreryRail.telemetryState().nodeNames.slice().sort(),
          buildMeta: coreLog.buildMeta.slice(),
        }};
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }} }}));
        const remoteRestoredTelemetry = {{
          mergeCountDelta: coreLog.merge.length - mergesBeforeLocalTelemetry,
          lastMerge: coreLog.merge[coreLog.merge.length - 1],
          nodeNames: sandbox.window.OrreryRail.telemetryState().nodeNames.slice().sort(),
        }};

        // 2) Single-machine mode (peer fixture OFF): reuses shared telemetryNetworkSubset BFS.
        F.clearLiveSnapshot();
        F.setEnabled(false);
        currentAgents = [
          {{ name: 'AgentA', running: true, act_state: 'work' }},
          {{ name: 'AgentB', running: true, act_state: 'work', parent_agent: 'AgentA' }},
          {{ name: 'AgentC', running: true, act_state: 'wait', parent_agent: 'AgentB' }},
          {{ name: 'AgentD', running: true, act_state: 'idle', parent_agent: 'AgentC' }},
        ];
        activeAgentName = 'AgentA';
        document.dispatchEvent(new sandbox.CustomEvent('oc:agents', {{ detail: {{ agents: currentAgents }} }}));
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: 'AgentA' }} }}));
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 1, mailLinks: 'keep' }} }}));
        const singleHop1 = sandbox.window.OrreryRail.telemetryState().nodeNames.slice().sort();
        const singleHop1Built = coreLog.build[coreLog.build.length - 1];

        // 3) Graceful fallback to Focus mode when OrreryNetworkCore is unavailable.
        delete sandbox.window.OrreryNetworkCore;
        delete sandbox.window.OrreryNetworkNode;
        failStaticScripts = true;
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 1, mailLinks: 'keep' }} }}));
        const fallbackActive = sandbox.window.OrreryRail.telemetryState().active;
        const fallbackHasFocusClass = miniSvg.classList.contains('telemetry-network');
        const fallbackAria = miniSvg.getAttribute('aria-label');
        const fallbackNodes = miniSvg.querySelectorAll('.mini-agent').map(el => el.dataset.agent).sort();

        console.log(JSON.stringify({{
          hop1State,
          hop1Aria,
          hop1LastMerge,
          hop1LastBuild,
          hop1LastStepNodes: hop1LastStep.nodes,
          ticks,
          settledRunning,
          jumpedTo,
          hop2Nodes: hop2State.nodeNames.slice().sort(),
          hop2LastMerge,
          hadPendingBeforeSwitch,
          afterSwitchActive: afterSwitchState.active,
          pendingAfterSwitch,
          cancelledCount: cancelledRafs.length,
          localFilteredTelemetry,
          remoteRestoredTelemetry,
          singleHop1,
          singleHop1Built,
          fallbackActive,
          fallbackHasFocusClass,
          fallbackAria,
          fallbackNodes,
          scriptsRequested: createdScripts.map(s => s.src),
        }}));
        """
    )

    assert data["hop1State"]["active"] is True
    assert data["hop1Aria"] == "Telemetry view for LocalCoord, 1 hops"
    assert data["hop1LastMerge"]["snapAgents"] == ["LocalCoord", "RemoteHop1"]
    assert data["hop1LastMerge"]["snapMachines"] == ["node-a", "node-b"]
    assert data["hop1LastBuild"] == ["LocalCoord", "RemoteHop1@node-b"]
    assert data["hop1LastStepNodes"] == ["LocalCoord", "RemoteHop1@node-b"]
    assert 0 < data["ticks"] < 200
    assert data["settledRunning"] is False
    assert data["jumpedTo"] == ["LocalCoord"]

    assert data["hop2LastMerge"]["snapAgents"] == ["LocalCoord", "RemoteHop1", "RemoteHop2"]
    assert data["hop2LastMerge"]["snapMachines"] == ["node-a", "node-b"]
    assert data["hop2Nodes"] == ["LocalCoord", "RemoteHop1@node-b", "RemoteHop2@node-b"]
    assert data["hadPendingBeforeSwitch"] is True
    assert data["afterSwitchActive"] is False
    assert data["pendingAfterSwitch"] == 0
    assert data["cancelledCount"] >= 1

    assert data["localFilteredTelemetry"]["mergeCountDelta"] == 0
    assert data["localFilteredTelemetry"]["nodeNames"] == ["LocalChild", "LocalCoord"]
    assert all(m["machineId"] is None and m["machineName"] is None and m["isRemote"] is False for m in data["localFilteredTelemetry"]["buildMeta"])
    assert data["remoteRestoredTelemetry"]["mergeCountDelta"] == 1
    assert data["remoteRestoredTelemetry"]["lastMerge"]["snapMachines"] == ["node-a", "node-b"]
    assert data["remoteRestoredTelemetry"]["nodeNames"] == ["LocalChild", "LocalCoord", "RemoteHop2@node-b"]

    assert data["singleHop1"] == ["AgentA", "AgentB"]
    assert data["singleHop1Built"] == ["AgentA", "AgentB"]

    assert data["fallbackActive"] is False
    assert data["fallbackHasFocusClass"] is True
    assert data["fallbackAria"] == "Telemetry network for AgentA, 1 hops"
    assert data["fallbackNodes"] == ["AgentA", "AgentB"]
    assert data["scriptsRequested"][:1] == ["/telemetry/static/local_model_makers.js"]
