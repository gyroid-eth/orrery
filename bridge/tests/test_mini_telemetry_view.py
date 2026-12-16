"""Tests for the 3-option Mini view (Lineage / Focus / Planetarium) and static proxy."""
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


def test_dsh_probe_is_separate_from_cloud_asset(monkeypatch):
    async def scenario():
        async def asset(request):
            return web.Response(status=status, content_type=mime, body=b'<svg/>')

        upstream = web.Application()
        upstream.router.add_get('/assets/deepseek.svg', asset)
        async with TestServer(upstream) as dashboard:
            monkeypatch.setattr(ob, 'DASHBOARD_URL', str(dashboard.make_url('')).rstrip('/'))
            async with TestClient(TestServer(ob.create_app())) as client:
                for status, mime in [(200, 'image/svg+xml'), (404, 'text/plain'), (200, 'text/html')]:
                    probe = await client.get('/telemetry/assets/deepseek.svg')
                    assert probe.status == (502 if mime == 'text/html' else status)
                    cloud = await client.get('/cockpit-assets/deepseek.svg')
                    assert cloud.status == 200 and cloud.content_type == 'image/svg+xml'
                    assert (await client.get('/assets/deepseek.svg')).status == status

    asyncio.run(scenario())


def test_dsh_probe_redraws_once_only_after_delayed_svg():
    html = COCKPIT.read_text()
    probe = html[html.index('window.AGENTSTACK_DSH_ENABLED=false;'):html.index('void loadLocalDeepSeekLogo();')]
    result = run_node("""
      async function start(status,mime){
        const window={};let redraws=0,calls=0,finish;
        function renderRoster(){redraws++;}
        function fetch(path){
          if(path!=='/telemetry/assets/deepseek.svg')throw Error(path);
          calls++;
          return new Promise((resolve,reject)=>{finish=()=>status?
            resolve({status,headers:{get:()=>mime}}):reject(Error('offline'));});
        }
    """ + probe + """
        const pending=loadLocalDeepSeekLogo();
        const initial=[window.AGENTSTACK_DSH_ENABLED,redraws];
        finish();await pending;
        return [...initial,calls,window.AGENTSTACK_DSH_ENABLED,redraws];
      }
      Promise.all([start(200,'image/svg+xml; charset=utf-8'),start(404,'image/svg+xml'),
        start(200,'text/html'),start(0)]).then(rows=>console.log(JSON.stringify(rows)));
    """)
    assert result == [[False, 0, 1, True, 1]] + [[False, 0, 1, False, 0]] * 3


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
    graph = ORRERY_VIEW.read_text(encoding="utf-8")

    start = html.index('<section data-settings-block="orrery"')
    end = html.index("</section>", start)
    orrery_block = html[start:end]
    assert 'name="miniView"' not in orrery_block

    choices = re.findall(
        r'<input id="([^"]+)" type="radio" name="miniView" value="([^"]+)">([^<]+)</label>',
        graph,
    )
    assert choices == [
        ("miniViewOrrery", "orrery", "Lineage"),
        ("miniViewNetwork", "network", "Focus"),
        ("miniViewTelemetry", "telemetry", "Planetarium"),
    ]

    # The graph and machine resources use the same tones in both themes.
    tone_selector = ":is(.peer-cloud,.machine-resources-machine)"
    for token in (
        ".peer-clouds-layer{pointer-events:none}",
        tone_selector + ".tone-local{--cloud-rgb:242,182,90;--cloud-ink:#f2b65a}",
        tone_selector + ".tone-peer-a{--cloud-rgb:104,182,214;--cloud-ink:#68b6d6}",
        ".peer-cloud-pill{",
        'html[data-color-theme="light"] ' + tone_selector + '.tone-local{--cloud-ink:#8a5608}',
        'html[data-color-theme="light"] .peer-cloud-pill{',
    ):
        assert token in html, token

    declarations = "\n".join((
        re.search(r"^const MINI_VIEW_STORAGE_KEY=.*$", html, re.M).group(),
        re.search(r"^let miniViewMode=.*$", html, re.M).group(),
        next(
            line for line in html.splitlines()
            if line.lstrip().startswith("const storedMiniView=localStorage.getItem(MINI_VIEW_STORAGE_KEY)")
        ),
        next(
            line for line in html.splitlines()
            if line.lstrip().startswith("if(storedMiniView===")
        ),
        html[html.index("function setMiniViewMode("):html.index("function setMiniNetworkDepth(")],
    ))

    data = run_node(
        """
        const storage = new Map([['oc-mini-view', 'network']]);
        const localStorage = { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v) };
        const announceMiniView = () => {};
        """
        + declarations
        + """
        const initial = { mode: miniViewMode, stored: storage.get('oc-mini-view') };
        setMiniViewMode('telemetry');
        const telemetry = { mode: miniViewMode, stored: storage.get('oc-mini-view') };
        setMiniViewMode('unknown-garbage');
        const fallback = { mode: miniViewMode, stored: storage.get('oc-mini-view') };
        console.log(JSON.stringify({ initial, telemetry, fallback }));
        """
    )
    assert data["initial"] == {
        "mode": "network",
        "stored": "network",
    }
    assert data["telemetry"] == {
        "mode": "telemetry",
        "stored": "telemetry",
    }
    assert data["fallback"] == {"mode": "network", "stored": "network"}


def test_mini_view_defaults_to_telemetry_and_keeps_every_saved_choice():
    # Old saved 'network' is moved to Telemetry by the one-time prefs_sync
    # migration before this init code runs; this checks values that survive it.
    html = COCKPIT.read_text(encoding="utf-8")
    declarations = "\n".join((
        re.search(r"^const MINI_VIEW_STORAGE_KEY=.*$", html, re.M).group(),
        re.search(r"^let miniViewMode=.*$", html, re.M).group(),
        next(
            line for line in html.splitlines()
            if line.lstrip().startswith("const storedMiniView=localStorage.getItem(MINI_VIEW_STORAGE_KEY)")
        ),
        next(
            line for line in html.splitlines()
            if line.lstrip().startswith("if(storedMiniView===")
        ),
    ))
    data = run_node(
        """
        const cases = [null, 'network', 'orrery', 'telemetry', 'garbage'];
        const out = [];
        for (const stored of cases) {
          const localStorage = { getItem: () => stored };
        """
        + declarations
        + """
          out.push([stored, miniViewMode]);
        }
        console.log(JSON.stringify(out));
        """
    )
    assert data == [
        [None, 'telemetry'],
        ['network', 'network'],
        ['orrery', 'orrery'],
        ['telemetry', 'telemetry'],
        ['garbage', 'telemetry'],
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
            const styleValues = new Map();
            this.style = {{
              setProperty: (k, v) => styleValues.set(k, String(v)),
              removeProperty: k => styleValues.delete(k),
              getPropertyValue: k => styleValues.get(k) || '',
              get cssText() {{ return [...styleValues].map(([k, v]) => k + ':' + v).join(';'); }},
              set cssText(text) {{
                styleValues.clear();
                for (const part of String(text || '').split(';')) {{
                  const at = part.indexOf(':');
                  if (at > 0) styleValues.set(part.slice(0, at).trim(), part.slice(at + 1).trim());
                }}
              }},
            }};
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
          get className() {{ return this.attrs.class || ''; }}
          set className(v) {{ this.setAttribute('class', v); }}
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
          get attributes() {{ return Object.entries(this.attrs).map(([name, value]) => ({{ name, value: String(value) }})); }}
          get childNodes() {{ return this.children; }}
          get parentNode() {{ return this.parentElement; }}
          replaceChild(next, prev) {{
            const i = this.children.indexOf(prev);
            if (i >= 0) {{ this.children[i] = next; next.parentElement = this; }}
            return prev;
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
          get nextSibling() {{ return this.nextElementSibling; }}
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
          documentElement: new FakeEl('html'),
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
        const renderedAvatars = [];
        sandbox.window.OrreryNetworkNode = {{
          render(name, g) {{
            renderedAvatars.push({{ name, avatar: g.avatar || '' }});
            const grp = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            grp.setAttribute('class', 'node run');
            if (!g.isRemote) {{
              // Simulate upstream network_node.js bare `.dot` bot node (no portrait <image>) + provider badge logo.
              const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              dot.setAttribute('class', 'dot'); dot.setAttribute('cx', '0'); dot.setAttribute('cy', '0'); dot.setAttribute('r', '11');
              const badge = document.createElementNS('http://www.w3.org/2000/svg', 'g');
              badge.setAttribute('class', 'provider-badge');
              const logo = document.createElementNS('http://www.w3.org/2000/svg', 'image');
              logo.setAttribute('class', 'provider-logo');
              logo.setAttribute('href', '/assets/anthropic.svg');
              badge.appendChild(logo);
              grp.append(dot, badge);
            }} else {{
              // Simulate remote node rendered with legacy `/portrait?name=RemotePeer@host-b`.
              const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              ring.setAttribute('class', 'ring'); ring.setAttribute('cx', '0'); ring.setAttribute('cy', '0'); ring.setAttribute('r', '13');
              const pimg = document.createElementNS('http://www.w3.org/2000/svg', 'image');
              pimg.setAttribute('class', 'pimg'); pimg.setAttribute('x', '-11'); pimg.setAttribute('y', '-11'); pimg.setAttribute('width', '22'); pimg.setAttribute('height', '22');
              pimg.setAttribute('href', `/portrait?name=${{name}}`);
              grp.append(ring, pimg);
            }}
            const tx = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            tx.textContent = name;
            grp.appendChild(tx);
            return grp;
          }},
        }};

        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / 'lineage_view.js'))});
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

        // 1b) Local-only filtered Telemetry graph (depth=1 excludes RemoteHop2): skips mergePeerSnapshot & keeps only this machine's metadata (its cloud).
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
        activeAgentName = 'RemoteHop2@node-b';
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: activeAgentName }} }}));
        const remoteSelected = miniSvg.querySelector('.mini-selection-ring')?.parentElement.dataset.agent;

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
        const selected = () => miniSvg.querySelector('.mini-selection-ring')?.parentElement.dataset.agent;
        const selectedBefore = selected();
        activeAgentName = 'AgentB';
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: 'AgentB' }} }}));
        const selectedAfter = selected();
        activeAgentName = 'AgentA';
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: 'AgentA' }} }}));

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
          remoteSelected,
          singleHop1,
          singleHop1Built,
          selectedBefore,
          selectedAfter,
          fallbackActive,
          fallbackHasFocusClass,
          fallbackAria,
          fallbackNodes,
          scriptsRequested: createdScripts.map(s => s.src),
        }}));
        """
    )

    assert data["hop1State"]["active"] is True
    assert data["hop1Aria"] == "Planetarium view for LocalCoord, 1 hops"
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
    assert all(m["machineId"] == "inst-a" and m["machineName"] == "node-a" and m["isRemote"] is False for m in data["localFilteredTelemetry"]["buildMeta"])
    assert data["remoteRestoredTelemetry"]["mergeCountDelta"] == 1
    assert data["remoteRestoredTelemetry"]["lastMerge"]["snapMachines"] == ["node-a", "node-b"]
    assert data["remoteRestoredTelemetry"]["nodeNames"] == ["LocalChild", "LocalCoord", "RemoteHop2@node-b"]
    assert data["remoteSelected"] == "RemoteHop2"

    assert data["singleHop1"] == ["AgentA", "AgentB"]
    assert data["singleHop1Built"] == ["AgentA", "AgentB"]
    assert (data["selectedBefore"], data["selectedAfter"]) == ("AgentA", "AgentB")

    assert data["fallbackActive"] is False
    assert data["fallbackHasFocusClass"] is True
    assert data["fallbackAria"] == "Focus network for AgentA, 1 hops"
    assert data["fallbackNodes"] == ["AgentA", "AgentB"]
    assert data["scriptsRequested"][:1] == ["/telemetry/static/local_model_makers.js"]


def test_telemetry_hover_card_local_remote_settings_and_flicker_guard():
    data = run_node(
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
            const styleValues = {{}};
            this.styles = styleValues;
            this.style = {{
              setProperty: (k, v) => {{ styleValues[k] = String(v); }},
              removeProperty: k => {{ delete styleValues[k]; }},
              getPropertyValue: k => styleValues[k] || '',
              get cssText() {{ return Object.entries(styleValues).map(([k, v]) => k + ':' + v).join(';'); }},
              set cssText(text) {{
                for (const k of Object.keys(styleValues)) delete styleValues[k];
                for (const part of String(text || '').split(';')) {{
                  const at = part.indexOf(':');
                  if (at > 0) styleValues[part.slice(0, at).trim()] = part.slice(at + 1).trim();
                }}
              }},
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
          appendChild(child) {{
            if (child.parentElement) {{
              const idx = child.parentElement.children.indexOf(child);
              if (idx >= 0) child.parentElement.children.splice(idx, 1);
            }}
            child.parentElement = this; this.children.push(child); return child;
          }}
          append(...nodes) {{ nodes.forEach(n => this.appendChild(n)); }}
          prepend(child) {{ child.parentElement = this; this.children.unshift(child); }}
          insertBefore(child, ref) {{
            child.parentElement = this;
            const idx = this.children.indexOf(ref);
            if (idx >= 0) this.children.splice(idx, 0, child); else this.children.push(child);
          }}
          after(node) {{
            if (!this.parentElement) return;
            const i = this.parentElement.children.indexOf(this);
            node.parentElement = this.parentElement;
            if (i >= 0) this.parentElement.children.splice(i + 1, 0, node);
            else this.parentElement.children.push(node);
          }}
          replaceChildren(...nodes) {{ this.children.forEach(c => {{ c.parentElement = null; }}); this.children = []; nodes.forEach(n => this.appendChild(n)); }}
          get attributes() {{ return Object.entries(this.attrs).map(([name, value]) => ({{ name, value: String(value) }})); }}
          get childNodes() {{ return this.children; }}
          get parentNode() {{ return this.parentElement; }}
          replaceChild(next, prev) {{
            const i = this.children.indexOf(prev);
            if (i >= 0) {{ this.children[i] = next; next.parentElement = this; }}
            return prev;
          }}
          remove() {{
            if (!this.parentElement) return;
            const idx = this.parentElement.children.indexOf(this);
            if (idx >= 0) this.parentElement.children.splice(idx, 1);
            this.parentElement = null;
          }}
          addEventListener(type, fn) {{ if (!this.listeners.has(type)) this.listeners.set(type, []); this.listeners.get(type).push(fn); }}
          dispatchEvent(ev) {{
            ev.target = ev.target || this; ev.currentTarget = this;
            let stopped = false;
            ev.stopImmediatePropagation = () => {{ stopped = true; }};
            for (const fn of (this.listeners.get(ev.type) || []).slice()) {{
              if (stopped) break;
              fn(ev);
            }}
          }}
          matches(sel) {{ return sel.split(',').some(part => part.trim().startsWith('.') && this.classList.contains(part.trim().slice(1))); }}
          closest(sel) {{ let cur = this; while (cur) {{ if (cur.matches && cur.matches(sel)) return cur; cur = cur.parentElement; }} return null; }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{ for (const ch of node.children) {{ if (ch.matches(sel)) out.push(ch); walk(ch); }} }};
            walk(this); return out;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement; }} return false; }}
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
          get nextSibling() {{ return this.nextElementSibling; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth, bottom: this.clientHeight, width: this.clientWidth, height: this.clientHeight }}; }}
          insertAdjacentHTML() {{}}
          getScreenCTM() {{ return null; }}
          focus() {{ document.activeElement = this; }}
        }}

        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const divider = new FakeEl('div', 'mailGraphDivider');
        const agentDetail = new FakeEl('div', 'agentDetail');
        agentDetail.classList.add('agent-detail');
        agentDetail.hidden = true;
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const resetBtn = new FakeEl('button'); resetBtn.classList.add('mini-appearance-reset'); appearancePanel.append(resetBtn);
        mailRail.append(new FakeEl('header'), miniViewport, divider, agentDetail);
        miniViewport.append(miniScroll); miniScroll.append(miniSvg);
        for (const el of [miniViewport, miniSvg, mailRail, divider, agentDetail, appearancePanel]) byId.set(el.id, el);

        const docListeners = new Map();
        const hoverEvents = [];
        const document = {{
          documentElement: new FakeEl('html'),
          hidden: false, activeElement: null, head: new FakeEl('head'), body: new FakeEl('body'),
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: t => ({{ width: String(t).length * 6 }}) }});
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener(t, fn) {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent(ev) {{
            if (ev.type === 'oc:agent-hover') hoverEvents.push(ev.detail);
            for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev);
          }},
        }};

        let rafSeq = 0;
        const pendingRaf = new Map();
        const timers = new Map();
        let timerSeq = 0;
        const window = {{
          innerWidth: 1280, innerHeight: 800,
          matchMedia: () => ({{ matches: false }}),
          addEventListener() {{}},
          requestAnimationFrame: fn => {{ const id = ++rafSeq; pendingRaf.set(id, fn); return id; }},
          cancelAnimationFrame: id => {{ pendingRaf.delete(id); }},
        }};

        const storage = new Map();
        const localStorage = {{ getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)), removeItem: k => storage.delete(k) }};
        let hoverCardsOn = true;
        const localDetailCalls = [];
        const currentAgents = [
          {{ name: 'LocalLead', running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic', model: 'sonnet', cwd: '/repo/work', computer_use: 'auto', annot: {{ role: 'Coordinator' }} }},
        ];
        const OC = {{
          agents: () => currentAgents,
          activeAgent: () => 'LocalLead',
          miniView: () => ({{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }}),
          hoverCardsEnabled: () => hoverCardsOn,
          bindMiniAgentDetail: el => {{
            el.setAttribute('aria-controls', 'agentDetail');
            el.addEventListener('mouseenter', () => localDetailCalls.push({{ type: 'enter', name: el.dataset.agent }}));
            el.addEventListener('focusin', () => localDetailCalls.push({{ type: 'focus', name: el.dataset.agent }}));
          }},
          showAgentDetail: el => {{
            const model = el.__ocPeerModel;
            if (!model) return;
            agentDetail.hidden = false;
            agentDetail.setAttribute('data-mini-dock', '');
            agentDetail.setAttribute('data-model-efforts', JSON.stringify((model.raw && model.raw.efforts) || null));
            const heading = document.createElement('div');
            heading.className = 'agent-detail-dock-heading';
            const name = document.createElement('div');
            name.className = 'agent-detail-name';
            name.textContent = model.name || '';
            heading.append(name);
            const identity = document.createElement('div');
            identity.className = 'agent-detail-identity';
            const role = document.createElement('span');
            role.className = 'agent-detail-value agent-detail-role';
            role.textContent = model.role || '';
            identity.append(role);
            const modelEl = document.createElement('div');
            modelEl.className = 'agent-detail-value agent-detail-model';
            modelEl.textContent = model.model || '';
            const harness = document.createElement('div');
            harness.className = 'agent-detail-value agent-detail-harness';
            harness.textContent = (model.raw && model.raw.harness_kind) || '';
            const folder = document.createElement('div');
            folder.className = 'agent-detail-value agent-detail-directory';
            folder.textContent = model.directory || '';
            const effort = document.createElement('div');
            effort.className = 'agent-detail-item agent-detail-effort';
            if (model.raw && Array.isArray(model.raw.efforts) && model.raw.efforts.length) {{
              const control = document.createElement('span');
              control.className = 'effort-control';
              effort.append(control);
            }}
            const permissions = document.createElement('div');
            permissions.className = 'agent-detail-permissions';
            agentDetail.replaceChildren(heading, identity, modelEl, harness, effort, folder, permissions);
          }},
          syncMiniAgentDetail: () => {{}},
          renderPeerAvatar: name => {{ const av = new FakeEl('span'); av.textContent = name.slice(0, 1); return av; }},
          lineageParent: new Map(),
          lineageHue: new Map(),
          mailBacklog: () => [],
          graphPendingAgents: () => [],
          pendingAgentAction: () => '',
          decodeRingValues: () => null,
          providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
          providerLogoSrc: () => '',
          jumpToAgent() {{}},
          peer: {{
            openMailForParty() {{}},
            peerDetailModelFromRaw: (rawAgent, options = {{}}) => {{
              const raw = rawAgent || {{}};
              const agent = raw.raw || raw;
              const used = Number.isFinite(agent.ctx_used) && agent.ctx_used >= 0 && agent.ctx_used <= 100
                ? agent.ctx_used : null;
              return {{
                name: options.displayName || agent.name || '',
                role: (agent.annot && agent.annot.role) || agent.role || '',
                model: agent.model || agent.model_id || '',
                tokens: Number(agent.ctx_window) > 0 ? agent.ctx_window : null,
                used, directory: agent.cwd || null, cwd: agent.cwd || null,
                permissions: false, desktopNotify: false,
                machineOffline: options.machineOffline === true,
                hiddenChildren: [], raw: agent,
              }};
            }},
          }},
        }};
        window.OC = OC;

        const simGmapRef = {{ current: null }};
        const sandbox = {{
          window, document, localStorage, console, Math, Date, Map, Set, Array, Object, Number, String, Boolean, JSON, Promise, Error,
          AbortController, URLSearchParams,
          setTimeout: (fn, ms) => {{ const id = ++timerSeq; timers.set(id, {{ fn, ms }}); return id; }},
          clearTimeout: id => {{ timers.delete(id); }},
          queueMicrotask,
          performance: {{ now: () => 1000 }},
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

        sandbox.window.OrreryNetworkCore = {{
          defaults: {{ NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 }},
          createDefs() {{}},
          mergePeerSnapshot(nodes, edges, spawn, peerSnap) {{
            const machinesById = new Map((peerSnap.machines || []).map(m => [m.id || m.mail_instance_id, m]));
            const outNodes = (peerSnap.agents || []).map(a => {{
              const m = machinesById.get(a.machine_id || a.mail_instance_id) || {{}};
              const isRemote = a.isLocal === false;
              return {{
                name: isRemote ? `${{a.name}}@${{m.slug || 'peer'}}` : a.name,
                displayName: a.name,
                running: a.running !== false,
                actState: a.act_state || 'wait',
                machineId: m.id || '', machineName: m.name || '', machineGlyph: m.glyph || '',
                machineTone: m.tone_token || (isRemote ? 'peer-a' : 'local'),
                isRemote, party_key: a.party_key,
              }};
            }});
            return {{ active: true, nodes: outNodes, edges: edges.slice(), spawn: spawn.slice() }};
          }},
          buildElements(svg, gmap, _e, _s, opts) {{
            simGmapRef.current = gmap;
            const els = {{ node: new Map(), edge: [], badge: [] }};
            for (const [name, g] of gmap) {{
              const grp = opts.render(name, g);
              svg.appendChild(grp);
              els.node.set(name, {{ grp }});
            }}
            return els;
          }},
          step(gmap) {{
            for (const g of gmap.values()) {{
              if (!g.fixed) {{ g.x += 5; g.y += 3; }}
            }}
            return 1.0;
          }},
          separateNodes(gmap) {{
            // Simulate physics separateNodes nudging even fixed nodes unless guarded by runTelemetryPhysicsStep.
            for (const g of gmap.values()) {{ g.x += 2; g.y += 2; }}
            return 0.5;
          }},
          paint() {{}},
          fit() {{ return {{ k: 1, vx: 0, vy: 0 }}; }},
        }};
        const renderedAvatars = [];
        sandbox.window.OrreryNetworkNode = {{
          render(name, g) {{
            renderedAvatars.push({{ name, avatar: g.avatar || '' }});
            const grp = document.createElementNS('http://www.w3.org/2000/svg', 'g');
            grp.setAttribute('class', 'node run');
            if (!g.isRemote) {{
              // Simulate upstream network_node.js bare `.dot` bot node (no portrait <image>) + provider badge logo.
              const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              dot.setAttribute('class', 'dot'); dot.setAttribute('cx', '0'); dot.setAttribute('cy', '0'); dot.setAttribute('r', '11');
              const badge = document.createElementNS('http://www.w3.org/2000/svg', 'g');
              badge.setAttribute('class', 'provider-badge');
              const logo = document.createElementNS('http://www.w3.org/2000/svg', 'image');
              logo.setAttribute('class', 'provider-logo');
              logo.setAttribute('href', '/assets/anthropic.svg');
              badge.appendChild(logo);
              grp.append(dot, badge);
            }} else {{
              // Simulate remote node rendered with legacy `/portrait?name=RemotePeer@host-b`.
              const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
              ring.setAttribute('class', 'ring'); ring.setAttribute('cx', '0'); ring.setAttribute('cy', '0'); ring.setAttribute('r', '13');
              const pimg = document.createElementNS('http://www.w3.org/2000/svg', 'image');
              pimg.setAttribute('class', 'pimg'); pimg.setAttribute('x', '-11'); pimg.setAttribute('y', '-11'); pimg.setAttribute('width', '22'); pimg.setAttribute('height', '22');
              pimg.setAttribute('href', `/portrait?name=${{name}}`);
              grp.append(ring, pimg);
            }}
            const tx = document.createElementNS('http://www.w3.org/2000/svg', 'text');
            tx.textContent = name;
            grp.appendChild(tx);
            return grp;
          }},
        }};

        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / 'lineage_view.js'))});
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY_VIEW))}, 'utf8'), sandbox);

        const F = sandbox.window.OrreryPeerFixture;
        F.setEnabled(true);
        F.setLiveSnapshot({{
          configured: true, synthetic: false,
          machines: [
            {{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', glyph: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'm-b', mail_instance_id: 'm-b', name: 'host-b', slug: 'host-b', glyph: '▲', tone_token: 'peer-a', color: '#45b7d1', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'm-b', agent_id: '2', name: 'RemotePeer', isLocal: false, shareable: true, running: true, act_state: 'work', model: 'codex-mini', ctx_used: 40, ctx_window: 100, cwd: '/repo/peer', harness_kind: 'codex', efforts: ['low', 'high'], effort: 'high', effort_live: true, computer_use: 'view', browser_use: false, annot: {{ role: 'Verifier' }} }},
          ],
          messages: [
            {{ id: 'msg1', delivery_state: 'delivered', shareable: true,
               sender_party: {{ party: {{ v: 1, mail_instance_id: 'm-a', agent_id: '1' }}, party_key: 'v1:m-a:1', name: 'LocalLead', isLocal: true }},
               recipients: [{{ party: {{ v: 1, mail_instance_id: 'm-b', agent_id: '2' }}, party_key: 'v1:m-b:2', name: 'RemotePeer', isLocal: false }}],
               subject: 'Check', ts: 1765000100 }},
          ],
        }});

        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }} }}));

        const localNode = miniSvg.querySelectorAll('.node').find(el => el.dataset.agent === 'LocalLead');
        const remoteNode = miniSvg.querySelectorAll('.node').find(el => el.dataset.agent === 'RemotePeer');

        // 1) Respect hoverCardsEnabled = false (neither local bindMiniAgentDetail nor remote dock triggers).
        hoverCardsOn = false;
        localNode.dispatchEvent({{ type: 'mouseenter' }});
        remoteNode.dispatchEvent({{ type: 'mouseenter' }});
        const disabledState = {{
          localCalls: localDetailCalls.length,
          dockHidden: agentDetail.hidden,
          hoverEventsCount: hoverEvents.length,
        }};

        // 2) hoverCardsEnabled = true: local node triggers bindMiniAgentDetail, remote node renders peer-only dock.
        hoverCardsOn = true;
        localNode.dispatchEvent({{ type: 'mouseenter' }});
        const afterLocalEnter = {{
          localCalls: localDetailCalls.slice(),
          localHasMiniClass: localNode.classList.contains('mini-agent'),
        }};
        localNode.dispatchEvent({{ type: 'mouseleave' }});

        remoteNode.dispatchEvent({{ type: 'mouseenter' }});
        const remoteG = simGmapRef.current.get('RemotePeer@host-b');
        const beforeTickPos = {{ x: remoteG.x, y: remoteG.y, fixed: Boolean(remoteG.fixed) }};
        const [[rafId, rafFn]] = [...pendingRaf.entries()];
        pendingRaf.delete(rafId);
        rafFn();
        const afterTickPos = {{ x: remoteG.x, y: remoteG.y, fixed: Boolean(remoteG.fixed) }};

        const collectTexts = el => [el.textContent, ...el.children.flatMap(collectTexts)].filter(Boolean);
        const dockTexts = collectTexts(agentDetail);
        const remoteDockState = {{
          hidden: agentDetail.hidden,
          miniDockAttr: agentDetail.hasAttribute('data-mini-dock'),
          remoteDockData: agentDetail.dataset.peerRemoteDock,
          name: agentDetail.querySelector('.agent-detail-name')?.textContent || '',
          role: agentDetail.querySelector('.agent-detail-role')?.textContent || '',
          model: agentDetail.querySelector('.agent-detail-model')?.textContent || '',
          harness: agentDetail.querySelector('.agent-detail-harness')?.textContent || '',
          folder: agentDetail.querySelector('.agent-detail-directory')?.textContent || '',
          effort: Boolean(agentDetail.querySelector('.agent-detail-effort')),
          effortControl: Boolean(agentDetail.querySelector('.agent-detail-effort')
            && agentDetail.querySelector('.agent-detail-effort').querySelector('.effort-control')),
          permissions: Boolean(agentDetail.querySelector('.agent-detail-permissions')),
          ctx: agentDetail.querySelector('.agent-detail-context')?.textContent || '',
          machineBadge: agentDetail.querySelector('.conversation-mail-machine')?.textContent || '',
          dockTexts,
        }};

        // 3) Flicker guard: mouseleave schedules ~150ms timer; re-entering before it fires cancels hide and keeps dock open!
        remoteNode.dispatchEvent({{ type: 'mouseleave' }});
        const scheduledDelay = [...timers.values()][0]?.ms || 0;
        remoteNode.dispatchEvent({{ type: 'mouseenter' }});
        const timersAfterReenter = timers.size;

        // Leave and flush hide timer -> dock closes and node unfreezes.
        remoteNode.dispatchEvent({{ type: 'mouseleave' }});
        for (const t of [...timers.values()]) t.fn();
        const afterLeave = {{
          hidden: agentDetail.hidden,
          fixed: Boolean(remoteG.fixed),
        }};

        // Keyboard focus/blur also opens and schedules close.
        remoteNode.dispatchEvent({{ type: 'focus' }});
        const afterFocusHidden = agentDetail.hidden;
        remoteNode.dispatchEvent({{ type: 'blur' }});

        // 4) Bot/non-scientist portraits: injected for bare `.dot`, rewritten from `/portrait?name=@machine`, fallback initials + error handler, provider-logo preserved.
        const localPortrait = localNode.querySelector('.mini-portrait');
        const remotePortrait = remoteNode.querySelector('.mini-portrait');
        const remoteHrefBeforeError = remotePortrait?.getAttribute('href') || '';
        remotePortrait.dispatchEvent({{ type: 'error' }});
        const defsEl = miniSvg.children.find(el => String(el.tagName || '').toLowerCase() === 'defs');
        const clipCount = defsEl ? defsEl.children.filter(el => String(el.tagName || '').toLowerCase() === 'clippath').length : 0;
        const portraitChecks = {{
          renderedAvatars: renderedAvatars.slice(-2),
          localHref: localPortrait?.getAttribute('href') || '',
          localHasClip: Boolean(localPortrait?.getAttribute('clip-path')),
          localInitial: localNode.querySelector('.mini-initial')?.textContent || '',
          providerLogoHref: localNode.querySelector('.provider-logo')?.getAttribute('href') || '',
          remoteHref: remoteHrefBeforeError,
          remoteHrefAfterError: remotePortrait?.getAttribute('href') || '',
          remoteInitial: remoteNode.querySelector('.mini-initial')?.textContent || '',
          remoteErrorFailed: Boolean(remotePortrait?.classList.contains('failed')),
          clipCount,
        }};

        console.log(JSON.stringify({{
          disabledState,
          afterLocalEnter,
          beforeTickPos,
          afterTickPos,
          remoteDockState,
          scheduledDelay,
          timersAfterReenter,
          afterLeave,
          afterFocusHidden,
          portraitChecks,
        }}));
        """
    )
    assert data["disabledState"] == {"localCalls": 0, "dockHidden": True, "hoverEventsCount": 0}
    assert data["afterLocalEnter"]["localHasMiniClass"] is True
    assert data["afterLocalEnter"]["localCalls"] == [{"type": "enter", "name": "LocalLead"}]
    assert data["beforeTickPos"]["fixed"] is True
    assert data["afterTickPos"] == data["beforeTickPos"]
    dock = data["remoteDockState"]
    assert dock["hidden"] is False and dock["miniDockAttr"] is True and dock["remoteDockData"] == "1"
    assert dock["name"] == "RemotePeer"
    assert dock["role"] == "Verifier"
    assert dock["model"] == "codex-mini"
    assert dock["harness"] == "codex"
    assert dock["folder"] == "/repo/peer"
    assert dock["effort"] is True, dock
    assert dock["permissions"] is True
    assert dock["ctx"] == ""
    assert dock["machineBadge"] == ""
    assert data["scheduledDelay"] == 150
    assert data["timersAfterReenter"] == 0
    assert data["afterLeave"] == {"hidden": True, "fixed": False}
    assert data["afterFocusHidden"] is False
    pc = data["portraitChecks"]
    assert pc["renderedAvatars"] == [
        {"name": "LocalLead", "avatar": "/telemetry/portrait?v=4&style=pixel&name=LocalLead"},
        {"name": "RemotePeer@host-b", "avatar": "/telemetry/portrait?v=4&style=pixel&name=RemotePeer"},
    ]
    assert pc["localHref"] == "/telemetry/portrait?v=4&style=pixel&name=LocalLead"
    assert pc["localHasClip"] is True and pc["clipCount"] >= 1
    assert pc["localInitial"] == "LL"
    assert pc["providerLogoHref"] == "/assets/anthropic.svg"
    assert pc["remoteHref"] == "/telemetry/portrait?v=4&style=pixel&name=RemotePeer"
    assert pc["remoteHrefAfterError"] == ""
    assert pc["remoteInitial"] == "RP"
    assert pc["remoteErrorFailed"] is True


def test_provider_badge_icon_centered_across_focus_hierarchy_and_telemetry(tmp_path):
    # 1) Verify drawProviderBadge DOM geometry in Focus, Lineage, and Planetarium.
    dom_check = run_node(
        f"""
        const fs = require('fs');
        const vm = require('vm');
        class FakeEl {{
          constructor(tag) {{
            this.tagName = tag;
            this.attrs = {{}};
            this.children = [];
            this.dataset = {{}};
            this.textContent = '';
            this.parentElement = null;
            this._cls = new Set();
            this._style = {{}};
            this.style = {{
              setProperty: (k, v) => {{ this._style[k] = String(v); }},
              removeProperty: k => {{ delete this._style[k]; }},
              getPropertyValue: k => this._style[k] || '',
            }};
            this.classList = {{
              add: (...a) => a.forEach(c => this._cls.add(c)),
              remove: (...a) => a.forEach(c => this._cls.delete(c)),
              contains: c => this._cls.has(c),
              toggle: (c, f) => (f === undefined ? !this._cls.has(c) : f) ? (this._cls.add(c), true) : (this._cls.delete(c), false),
            }};
          }}
          setAttribute(k, v) {{
            this.attrs[k] = String(v);
            if (k === 'class') this._cls = new Set(String(v).split(/\\s+/).filter(Boolean));
            else if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
              this.dataset[prop] = String(v);
            }}
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k); }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          toggleAttribute(k, on) {{ if (on) this.attrs[k] = ''; else delete this.attrs[k]; }}
          getScreenCTM() {{ return null; }}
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
          appendChild(c) {{
            c.parentElement = this; this.children.push(c); return c;
          }}
          get nextSibling() {{
            if (!this.parentElement) return null;
            const i = this.parentElement.children.indexOf(this);
            return i >= 0 && i + 1 < this.parentElement.children.length ? this.parentElement.children[i + 1] : null;
          }}
          append(...items) {{ items.forEach(c => this.appendChild(c)); }}
          prepend(...items) {{ items.slice().reverse().forEach(c => {{ c.parentElement = this; this.children.unshift(c); }}); }}
          replaceChildren(...items) {{ this.children = []; this.append(...items); }}
          addEventListener() {{}}
          insertAdjacentHTML() {{}}
          remove() {{
            if (!this.parentElement) return;
            const i = this.parentElement.children.indexOf(this);
            if (i >= 0) this.parentElement.children.splice(i, 1);
            this.parentElement = null;
          }}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement; }} return false; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth || 320, bottom: this.clientHeight || 200, width: this.clientWidth || 320, height: this.clientHeight || 200 }}; }}
          getContext() {{ return {{ font: '', measureText: s => ({{ width: String(s || '').length * 6 }}) }}; }}
          matches() {{ return false; }}
          closest() {{ return null; }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          querySelectorAll(sel) {{
            const cls = sel.startsWith('.') ? sel.slice(1) : sel;
            const out = [];
            const walk = n => {{
              for (const c of n.children || []) {{
                if ((c.classList && c.classList.contains(cls)) || c.tagName === sel) out.push(c);
                walk(c);
              }}
            }};
            walk(this);
            return out;
          }}
        }}
        const miniSvg = new FakeEl('svg');
        const planetSvg = new FakeEl('svg');
        const planetarium = new FakeEl('div');
        planetarium.classList.add('on');
        const miniViewport = new FakeEl('div');
        miniViewport.clientWidth = 320;
        miniViewport.clientHeight = 200;
        const miniScroll = new FakeEl('div');
        miniScroll.classList.add('mini-graph-scroll');
        miniScroll.clientWidth = 320;
        miniScroll.clientHeight = 200;
        miniViewport.appendChild(miniScroll);
        miniScroll.appendChild(miniSvg);
        const appearancePanel = new FakeEl('section');
        const resetBtn = new FakeEl('button');
        resetBtn.classList.add('mini-appearance-reset');
        appearancePanel.appendChild(resetBtn);
        const docListeners = new Map();
        const documentElement = new FakeEl('html');
        documentElement.dataset.colorTheme = 'dark';
        const document = {{
          documentElement,
          getElementById: id => ({{ orrery: miniSvg, planetSvg, planetariumOverlay: planetarium, miniGraphViewport: miniViewport, miniGraphScroll: miniScroll, miniGraphAppearance: appearancePanel }}[id] || null),
          createElement: tag => new FakeEl(tag),
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener: (t, fn) => {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent: ev => {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
        }};
        const storage = new Map();
        const localStorage = {{ getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)) }};
        const currentAgents = [
          {{ name: 'LeadClaude', running: true, act_state: 'work', provider: 'anthropic' }},
          {{ name: 'WorkerCodex', parent_agent: 'LeadClaude', running: true, act_state: 'wait', provider: 'openai' }},
          {{ name: 'WorkerGemini', parent_agent: 'LeadClaude', running: true, act_state: 'wait', provider: 'google' }},
        ];
        const providers = {{
          anthropic: {{ asset: 'anthropic', label: 'Claude' }},
          openai: {{ asset: 'openai', label: 'Codex (OpenAI)' }},
          google: {{ asset: 'google', label: 'Gemini' }},
        }};
        let mode = 'network';
        const window = {{
          innerWidth: 1280, innerHeight: 800, matchMedia: () => ({{ matches: false }}),
          addEventListener() {{}}, requestAnimationFrame: () => 1, cancelAnimationFrame() {{}},
          OC: {{
            agents: () => currentAgents,
            activeAgent: () => 'LeadClaude',
            miniView: () => ({{ mode, depth: 2, mailLinks: 'keep' }}),
            lineageParent: new Map([['WorkerCodex', 'LeadClaude'], ['WorkerGemini', 'LeadClaude']]),
            lineageHue: new Map(),
            mailBacklog: () => [],
            graphPendingAgents: () => [],
            pendingAgentAction: () => '',
            decodeRingValues: () => null,
            providerPresentation: a => ({{ provider: providers[a.provider], text: providers[a.provider].label, compactText: '', local: false }}),
            providerLogoSrc: asset => 'cockpit-assets/' + asset + '.svg',
            jumpToAgent() {{}},
            peer: {{ openMailForParty() {{}} }},
          }},
        }};
        const unrefTimeout = (fn, ms) => {{ const t = setTimeout(fn, ms); if (t && t.unref) t.unref(); return t; }};
        const sandbox = {{
          window, document, localStorage, console, Math, Date, Map, Set, Array, Object, Number, String, Boolean, JSON, Promise, Error,
          AbortController, URLSearchParams, setTimeout: unrefTimeout, clearTimeout, queueMicrotask,
          performance: {{ now: () => 1000 }},
          getComputedStyle: () => ({{ getPropertyValue: () => '' }}),
          CustomEvent: function(t, i) {{ this.type = t; this.detail = i && i.detail; }},
          Event: function(t) {{ this.type = t; }},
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
        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / 'lineage_view.js'))});
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY_VIEW))}, 'utf8'), sandbox);

        const inspectBadges = svg => svg.querySelectorAll('.mini-provider-badge').map(badge => {{
          const seat = badge.querySelector('.mini-provider-seat');
          const img = badge.querySelector('.mini-provider-logo');
          const cx = Number(seat.getAttribute('cx') || 0);
          const cy = Number(seat.getAttribute('cy') || 0);
          const ix = Number(img.getAttribute('x')) + Number(img.getAttribute('width')) / 2;
          const iy = Number(img.getAttribute('y')) + Number(img.getAttribute('height')) / 2;
          return {{ dx: ix - cx, dy: iy - cy, w: Number(img.getAttribute('width')), h: Number(img.getAttribute('height')) }};
        }});
        mode = 'network';
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 2, mailLinks: 'keep' }} }}));
        const focus = inspectBadges(miniSvg);
        mode = 'orrery';
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'orrery', depth: 2, mailLinks: 'keep' }} }}));
        const hierarchy = inspectBadges(miniSvg);
        console.log(JSON.stringify({{ focus, hierarchy }}));
        """
    )
    assert len(dom_check["focus"]) == 3
    assert len(dom_check["hierarchy"]) == 3
    for mode_rows in (dom_check["focus"], dom_check["hierarchy"]):
        for row in mode_rows:
            assert abs(row["dx"]) <= 1e-6 and abs(row["dy"]) <= 1e-6

    # 2) Verify rendered getBoundingClientRect() centering in headless Chromium across Focus, Lineage, Planetarium, and Telemetry.
    chrome = (
        shutil.os.environ.get("ORRERY_CHROME")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
        or shutil.which("google-chrome")
    )
    if not chrome:
        return

    cockpit_html = COCKPIT.read_text(encoding="utf-8")
    style_blocks = cockpit_html.split("<style>", 1)[1].split("</style>", 1)[0]
    orrery_css = (BRIDGE / "orrery_view.css").read_text(encoding="utf-8")
    light_css = (BRIDGE / "theme_light.css").read_text(encoding="utf-8")
    assets = (BRIDGE / "assets").resolve()
    probe_html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>{orrery_css}</style>
<style>{style_blocks}</style>
<style>{light_css}</style>
</head><body>
<div class="agent" style="position:relative;width:46px;height:46px;">
  <div class="medal"><span class="provider-badge" id="htmlBadge"><img class="provider-logo" src="{assets.as_uri()}/anthropic.svg" alt=""></span></div>
</div>
<svg class="miniorrery telemetry-network" viewBox="0 0 200 200" width="200" height="200">
  <g class="orrery-agent mini-agent">
    <g class="mini-provider-badge" id="focusBadge" transform="translate(50 50)">
      <circle class="mini-provider-seat" r="7"></circle>
      <image class="mini-provider-logo" x="-4.06" y="-4.06" width="8.12" height="8.12" href="{assets.as_uri()}/anthropic.svg" preserveAspectRatio="xMidYMid meet"></image>
    </g>
  </g>
</svg>
<svg class="miniorrery" viewBox="0 0 200 200" width="200" height="200">
  <g class="orrery-agent mini-agent">
    <g class="mini-provider-badge" id="hierarchyBadge" transform="translate(50 50)">
      <circle class="mini-provider-seat" r="7"></circle>
      <image class="mini-provider-logo" x="-3.9975" y="-4.06" width="7.995" height="8.12" href="{assets.as_uri()}/openai.svg" preserveAspectRatio="xMidYMid meet"></image>
    </g>
  </g>
</svg>
<svg class="miniorrery telemetry-physics" viewBox="0 0 200 200" width="200" height="200">
  <g class="node run mini-agent" transform="translate(50 50)">
    <g class="provider-badge" id="telemetryBadge" transform="translate(10.08 10.08)">
      <circle class="provider-seat-shadow" cy="1.5" r="7"></circle>
      <circle class="provider-seat" r="7"></circle>
      <image class="provider-logo" x="-4.06" y="-4.06" width="8.12" height="8.12" href="{assets.as_uri()}/google.svg" preserveAspectRatio="xMidYMid meet"></image>
    </g>
  </g>
</svg>
<svg class="planetarium-svg" viewBox="0 0 200 200" width="200" height="200">
  <g class="orrery-agent planet-agent">
    <g class="mini-provider-badge planet-provider-badge" id="planetBadge" transform="translate(50 50)">
      <circle class="mini-provider-seat" r="13"></circle>
      <image class="mini-provider-logo" x="-10.245" y="-7.54" width="20.49" height="15.08" href="{assets.as_uri()}/deepseek.svg" preserveAspectRatio="xMidYMid meet"></image>
    </g>
  </g>
</svg>
<script>
window.addEventListener('load', () => {{
  const measure = id => {{
    const g = document.getElementById(id);
    const seat = g.querySelector('.mini-provider-seat, .provider-seat');
    const img = g.querySelector('image');
    const sr = seat.getBoundingClientRect();
    const ir = img.getBoundingClientRect();
    return {{
      dx: Math.abs((ir.left + ir.width / 2) - (sr.left + sr.width / 2)),
      dy: Math.abs((ir.top + ir.height / 2) - (sr.top + sr.height / 2)),
      seatW: sr.width,
      imgW: ir.width,
      imgH: ir.height,
    }};
  }};
  const htmlLogo = document.querySelector('#htmlBadge .provider-logo').getBoundingClientRect();
  document.body.setAttribute('data-badge-geom', JSON.stringify({{
    focus: measure('focusBadge'),
    hierarchy: measure('hierarchyBadge'),
    telemetry: measure('telemetryBadge'),
    planetarium: measure('planetBadge'),
    htmlLogoH: htmlLogo.height,
  }}));
}});
</script>
</body></html>"""
    probe_file = tmp_path / "provider_badge_center_probe.html"
    probe_file.write_text(probe_html, encoding="utf-8")
    user_data = tmp_path / "chrome-provider-badge"
    chrome_res = subprocess.run(
        [
            chrome,
            "--headless=new",
            "--use-mock-keychain",
            "--password-store=basic",
            "--no-sandbox",
            "--disable-gpu",
            "--dump-dom",
            f"--user-data-dir={user_data}",
            probe_file.as_uri(),
        ],
        text=True,
        capture_output=True,
        timeout=25,
    )
    assert chrome_res.returncode == 0, chrome_res.stderr
    import html as _html
    m = re.search(r'data-badge-geom="([^"]+)"', chrome_res.stdout)
    assert m, chrome_res.stdout
    geom = json.loads(_html.unescape(m.group(1)))
    for surface in ("focus", "hierarchy", "telemetry", "planetarium"):
        assert geom[surface]["dx"] <= 0.5, (surface, geom[surface])
        assert geom[surface]["dy"] <= 0.5, (surface, geom[surface])
        assert geom[surface]["imgW"] < geom[surface]["seatW"], (surface, geom[surface])
    assert abs(geom["htmlLogoH"] - 14.0) <= 0.5, geom["htmlLogoH"]
