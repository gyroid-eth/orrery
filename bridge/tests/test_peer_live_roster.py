"""Tests for wiring real /telemetry/peer-snapshot roster data into multi-machine UI."""
from __future__ import annotations

import json, shutil, subprocess, sys
from pathlib import Path
import pytest

BRIDGE = Path(__file__).resolve().parents[1]
FIXTURE, EFFECTS, AGENTS = BRIDGE / "peer_fixture.js", BRIDGE / "mail_graph_effects.js", BRIDGE / "peer_agents.js"
COCKPIT, BACKEND, ORRERY = BRIDGE / "cockpit.html", BRIDGE / "orrery_backend.py", BRIDGE / "orrery_view.js"
NODE = shutil.which("node")

sys.path.insert(0, str(BRIDGE))
import orrery_backend as ob  # noqa: E402


def run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    full = f"const F=require({json.dumps(str(FIXTURE))}),E=require({json.dumps(str(EFFECTS))}),A=require({json.dumps(str(AGENTS))});\n" + script
    res = subprocess.run([NODE, "-e", full], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_backend_and_view_wiring():
    assert ob.PROXY_ROUTES["/telemetry/peer-snapshot"] == ("/api/peer-snapshot", ())
    assert "/telemetry/peer-snapshot" in ob.COALESCED_ROUTES
    assert 'app.router.add_get("/telemetry/peer-snapshot", proxy_dashboard)' in BACKEND.read_text(encoding="utf-8")
    html, view = COCKPIT.read_text(encoding="utf-8"), ORRERY.read_text(encoding="utf-8")
    assert "fetch('/telemetry/peer-snapshot'" in html and "startPoll(pollPeerSnapshot,5000)" in html
    assert "const isLiveRemote=isRemote&&agent.synthetic===false;" in view and "filterPeerGraphByDepth(snapshot,focusKey,miniNetworkDepth,fixture)" in view
    planet_block = view.split("function renderPeerPlanetarium()", 1)[1].split("function ", 1)[0]
    assert "filterPeerGraphByDepth" not in planet_block


def test_fixture_live_snapshot_swap_dedup_and_clear_fallback():
    data = run_node(
        """
        const events = [];
        globalThis.localStorage = { _d: {}, getItem(k){ return this._d[k] ?? null; }, setItem(k,v){ this._d[k]=String(v); }, removeItem(k){ delete this._d[k]; } };
        globalThis.CustomEvent = function(type, init){ this.type = type; this.detail = init && init.detail; };
        globalThis.document = { dispatchEvent(ev){ events.push(ev.type); } };
        F.setEnabled(true);
        const live = { configured: true,
          machines: [
            { id: 'inst-a', mail_instance_id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '◆', glyph_id: 'diamond', pattern_id: 'solid', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-b', mail_instance_id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '▲', glyph_id: 'triangle', pattern_id: 'dashed', tone_token: 'peer-a', isLocal: false, shareable: true },
            { id: 'inst-priv', mail_instance_id: 'inst-priv', name: 'hidden-node', slug: 'hidden-node', isLocal: false, shareable: false },
          ],
          agents: [
            { mail_instance_id: 'inst-a', agent_id: '1', name: 'AlphaCoord', isLocal: true, shareable: true, running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic' },
            { mail_instance_id: 'inst-b', agent_id: '2', name: 'BetaWorker', isLocal: false, shareable: true, running: true, act_state: 'work', program: 'codex-cli', provider: 'openai', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-priv', agent_id: '3', name: 'PrivateBot', isLocal: false, shareable: false, running: true, act_state: 'wait', program: 'antigravity', provider: 'google' },
          ] };
        const firstSet = F.setLiveSnapshot(live), dupSet = F.setLiveSnapshot(live), liveVis = F.visibleSnapshot(), liveModeOn = F.isLiveMode();
        const cleared = F.clearLiveSnapshot(), synVis = F.visibleSnapshot();
        console.log(JSON.stringify({ firstSet, dupSet, liveModeOn, cleared, liveModeOff: F.isLiveMode(), liveVis, synVis, dataEvents: events.filter(t => t === 'oc:peer-preview-data').length }));
        """
    )
    assert data["firstSet"] is True and data["dupSet"] is False and data["liveModeOn"] is True and data["cleared"] is True and data["liveModeOff"] is False
    assert data["dataEvents"] == 2 and data["liveVis"]["synthetic"] is False
    assert [m["name"] for m in data["liveVis"]["machines"]] == ["node-a", "node-b"]
    assert [(a["name"], a["program"], a["running"], a["act_state"]) for a in data["liveVis"]["agents"]] == [("AlphaCoord", "claude-code", True, "work"), ("BetaWorker", "codex-cli", True, "work")]
    assert data["synVis"]["synthetic"] is True and data["synVis"]["machines"][0]["name"] == "Studio"


def test_compose_depth_filter_and_peer_agents_preserve_rich_live_state():
    data = run_node(
        """
        F.setLiveSnapshot({
          machines: [
            { id: 'inst-a', mail_instance_id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '◆', glyph_id: 'diamond', pattern_id: 'solid', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-b', mail_instance_id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '▲', glyph_id: 'triangle', pattern_id: 'dashed', tone_token: 'peer-a', isLocal: false, shareable: true },
            { id: 'inst-c', mail_instance_id: 'inst-c', name: 'node-c', slug: 'node-c', glyph: '●', glyph_id: 'circle', pattern_id: 'dotted', tone_token: 'peer-b', isLocal: false, shareable: true },
          ],
          agents: [
            { mail_instance_id: 'inst-a', agent_id: '1', name: 'AlphaCoord', isLocal: true, running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic' },
            { mail_instance_id: 'inst-b', agent_id: '2', name: 'BetaWork', isLocal: false, running: true, act_state: 'work', program: 'codex-cli', provider: 'openai', model: 'codex-default', work_disp: 'Running checks', annot: { role: 'Verifier' }, ctx_used: 42000, ctx_window: 200000, address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-b', agent_id: '3', name: 'GammaWait', parent_agent: 'BetaWork', isLocal: false, running: true, act_state: 'wait', program: 'antigravity', provider: 'google', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-c', agent_id: '4', name: 'DeltaOff', isLocal: false, running: false, act_state: 'idle', program: 'claude-code', provider: 'anthropic', address_confirmation: { status: 'confirmed' } },
          ],
          messages: [
            { id: 'm1', delivery_state: 'delivered', shareable: true, sender_party: { party: { v: 1, mail_instance_id: 'inst-a', agent_id: '1' }, party_key: 'v1:inst-a:1', name: 'AlphaCoord', isLocal: true }, recipients: [{ party: { v: 1, mail_instance_id: 'inst-b', agent_id: '2' }, party_key: 'v1:inst-b:2', name: 'BetaWork', isLocal: false }], subject: 'Sync', ts: 1765000100 },
            { id: 'm-miss', delivery_state: 'delivered', shareable: true, sender_party: { party: { v: 1, mail_instance_id: 'inst-b', agent_id: '2' }, party_key: 'v1:inst-b:2', name: 'BetaWork', isLocal: false }, recipients: [{ party: { v: 1, mail_instance_id: 'inst-a', agent_id: '99' }, party_key: 'v1:inst-a:99', name: 'GoneLocal', isLocal: true }], subject: 'Drop', ts: 1765000101 },
          ] });
        const liveSnap = F.visibleSnapshot({ enabled: true });
        const composed = E.peerGraph.composePeerGraphSnapshot(liveSnap, { agents: [{ name: 'AlphaCoord', running: true, act_state: 'work', program: 'claude-code' }] }, F);
        const hop1 = E.peerGraph.filterPeerGraphByDepth(composed, 'v1:inst-a:1', 1, F);
        const hop2 = E.peerGraph.filterPeerGraphByDepth(composed, 'v1:inst-a:1', 2, F);
        const missingFocus = E.peerGraph.filterPeerGraphByDepth(composed, 'v1:unknown:99', 1, F);
        const graphModel = E.peerGraph.buildPeerGraphModel(composed, F);
        const liveModel = A.buildModel(F, { localAgents: [{ name: 'AlphaCoord' }] }, { enabled: true });
        const mkNode = tag => ({ tag, attrs: {}, children: [], setAttribute(k,v){ this.attrs[k]=String(v); }, appendChild(c){ this.children.push(c); }, addEventListener(){} });
        const liveRow = A.createRemoteRow({ createElement: mkNode, createTextNode: text => ({ text }) }, F, liveModel.remoteAgents[0]);
        const collect = n => [n, ...(n.children || []).flatMap(collect)];
        const liveProgChip = collect(liveRow).find(n => n.attrs && n.attrs['data-peer-program']);
        const presence = liveModel.remoteAgents.map(a => ({ name: a.name, program: a.program, role: a.role, synthetic: a.synthetic, text: A.presenceInfo(a.raw).text }));
        F.clearLiveSnapshot();
        const synModel = A.buildModel(F, { localAgents: [] }, { enabled: true });
        console.log(JSON.stringify({
          composedLocal: composed.machines.find(m => m.isLocal), composedRemote: composed.agents.find(a => a.name === 'BetaWork'), composedMsgIds: composed.messages.map(m => m.id),
          hop1: { agents: hop1.agents.map(a => a.name), machines: hop1.machines.map(m => m.name) },
          hop2: { agents: hop2.agents.map(a => a.name), machines: hop2.machines.map(m => m.name) },
          missingFocusUnchanged: missingFocus === composed, remoteSpawns: graphModel.edges.filter(e => e.isSpawn).map(e => ({ parent: e.parentName, child: e.childName, cross: e.crossMachine })),
          liveLocalName: liveModel.localMachine.name, liveRowSynthetic: liveRow.attrs['data-peer-synthetic'], liveProgAttr: liveProgChip && liveProgChip.attrs['data-peer-program'],
          presence, synLocalName: synModel.localMachine.name, synRemoteSynthetic: synModel.remoteAgents.every(a => a.synthetic === true),
        }));
        """
    )
    assert (data["composedLocal"]["name"], data["composedLocal"]["id"], data["composedLocal"]["mail_instance_id"], data["composedLocal"]["slug"]) == ("node-a", "inst-a", "inst-a", "node-a")
    r = data["composedRemote"]
    assert (r["program"], r["provider"], r["model"], r["work_disp"], r["annot"]["role"], r["ctx_used"], r["ctx_window"], r["synthetic"]) == ("codex-cli", "openai", "codex-default", "Running checks", "Verifier", 42000, 200000, False)
    assert data["composedMsgIds"] == ["m1"] and data["hop1"] == {"agents": ["AlphaCoord", "BetaWork"], "machines": ["node-a", "node-b", "node-c"]}
    assert data["hop2"] == {"agents": ["AlphaCoord", "BetaWork", "GammaWait"], "machines": ["node-a", "node-b", "node-c"]}
    assert data["missingFocusUnchanged"] is True
    assert data["remoteSpawns"] == [{"parent": "BetaWork", "child": "GammaWait", "cross": False}]
    assert data["liveLocalName"] == "node-a" and data["liveRowSynthetic"] == "0" and data["liveProgAttr"] == "codex-cli"
    assert [(x["name"], x["program"], x["role"], x["synthetic"], x["text"]) for x in data["presence"]] == [("BetaWork", "codex-cli", "Verifier", False, "Working"), ("GammaWait", "antigravity", "", False, "Waiting"), ("DeltaOff", "claude-code", "", False, "Offline")]
    assert data["synLocalName"] == "Studio" and data["synRemoteSynthetic"] is True


def test_live_only_guard_and_empty_offline_remote_cloud_layout():
    backend_src = BACKEND.read_text(encoding="utf-8")
    assert 'action_check or request.path == "/telemetry/peer-snapshot"' in backend_src
    data = run_node(
        """
        F.setLiveOnly(true);
        const pendingVis = F.visibleSnapshot({ enabled: true });

        F.setLiveSnapshot({
          configured: true,
          synthetic: false,
          machines: [
            {
              id: 'peer-pro',
              mail_instance_id: 'peer-pro',
              name: 'pro',
              slug: 'pro',
              glyph: '◆',
              glyph_id: 'diamond',
              pattern_id: 'solid',
              tone_token: 'local',
              isLocal: true,
              shareable: true,
              connection: { state: 'local', label: 'pro', directory_stale: false },
            },
            {
              id: 'peer-wsl',
              mail_instance_id: 'peer-wsl',
              name: 'wsl',
              slug: 'wsl',
              glyph: '▲',
              glyph_id: 'triangle',
              pattern_id: 'dashed',
              tone_token: 'peer-a',
              isLocal: false,
              shareable: true,
              connection: { state: 'offline', label: 'Offline', directory_stale: false },
            },
          ],
          agents: [
            { mail_instance_id: 'peer-pro', agent_id: '1', name: 'CoordOne', isLocal: true, shareable: true, running: true, act_state: 'work', program: 'claude-code' },
            { mail_instance_id: 'peer-pro', agent_id: '2', name: 'WorkerTwo', parent_agent: 'CoordOne', isLocal: true, shareable: true, running: true, act_state: 'work', program: 'codex-cli' },
            { mail_instance_id: 'peer-pro', agent_id: '3', name: 'WorkerThree', parent_agent: 'CoordOne', isLocal: true, shareable: true, running: true, act_state: 'wait', program: 'antigravity' },
          ],
          messages: [],
        });

        const vis = F.visibleSnapshot({ enabled: true });
        const localAgents = [
          { name: 'CoordOne', running: true, act_state: 'work', program: 'claude-code' },
          { name: 'WorkerTwo', running: true, act_state: 'work', program: 'codex-cli' },
          { name: 'WorkerThree', running: true, act_state: 'wait', program: 'antigravity' },
        ];
        const composed = E.peerGraph.composePeerGraphSnapshot(vis, { agents: localAgents, focusName: 'CoordOne' }, F);
        const filtered = E.peerGraph.filterPeerGraphByDepth(composed, 'v1:peer-pro:1', 2, F);

        const summarizeLayout = layout => ({
          width: layout.width,
          height: layout.height,
          minCloudGap: layout.physicsMetrics.minCloudGap,
          clouds: layout.clouds.map(c => ({
            name: c.machineName,
            isLocal: c.isLocal,
            nodeKeys: c.nodeKeys,
            statusHint: c.statusHint,
            pathValid: typeof c.pathD === 'string' && c.pathD.startsWith('M ') && !c.pathD.includes('NaN'),
            finite: [
              c.center.x, c.center.y, c.centroid.x, c.centroid.y,
              c.bbox.left, c.bbox.top, c.bbox.right, c.bbox.bottom, c.bbox.width, c.bbox.height,
              c.label && c.label.x, c.label && c.label.y, c.label && c.label.width, c.label && c.label.height,
            ].every(Number.isFinite),
          })),
        });

        const prefs = { cloudStyle: 'soft-hull', phoneGraph: 'network' };
        const netBefore = summarizeLayout(E.peerGraph.layoutPeerMiniGraph(composed, prefs, { width: 320, height: 220, mode: 'network' }, F));
        const netAfter = summarizeLayout(E.peerGraph.layoutPeerMiniGraph(filtered, prefs, { width: 320, height: 220, mode: 'network' }, F));
        const hierBefore = summarizeLayout(E.peerGraph.layoutPeerMiniGraph(composed, prefs, { width: 320, height: 220, mode: 'hierarchy' }, F));
        const hierAfter = summarizeLayout(E.peerGraph.layoutPeerMiniGraph(filtered, prefs, { width: 320, height: 220, mode: 'hierarchy' }, F));

        F.clearLiveSnapshot();
        const afterClearLiveOnly = F.visibleSnapshot({ enabled: true });
        F.setLiveOnly(false);

        console.log(JSON.stringify({
          pendingVis,
          visSynthetic: vis.synthetic,
          visMachines: vis.machines.map(m => m.name),
          visAgents: vis.agents.map(a => a.name),
          composedMachines: composed.machines.map(m => m.name),
          filteredMachines: filtered.machines.map(m => m.name),
          netBefore,
          netAfter,
          hierBefore,
          hierAfter,
          afterClearLiveOnly,
        }));
        """
    )
    assert data["pendingVis"] is None
    assert data["afterClearLiveOnly"] is None
    assert data["visSynthetic"] is False
    assert data["visMachines"] == ["pro", "wsl"]
    assert "Workstation" not in data["visMachines"] and "Cluster" not in data["visMachines"]
    assert "This machine" not in data["composedMachines"]
    assert data["composedMachines"] == ["pro", "wsl"]
    assert data["filteredMachines"] == ["pro", "wsl"]
    for label, layout in (
        ("netBefore", data["netBefore"]),
        ("netAfter", data["netAfter"]),
        ("hierBefore", data["hierBefore"]),
        ("hierAfter", data["hierAfter"]),
    ):
        assert [c["name"] for c in layout["clouds"]] == ["pro", "wsl"], (label, layout)
        assert layout["minCloudGap"] > 0, (label, layout)
        for cloud in layout["clouds"]:
            assert cloud["finite"] is True and cloud["pathValid"] is True, (label, cloud)
        pro_cloud, wsl_cloud = layout["clouds"]
        assert pro_cloud["isLocal"] is True and len(pro_cloud["nodeKeys"]) >= 1
        assert wsl_cloud["isLocal"] is False and wsl_cloud["nodeKeys"] == []
        assert wsl_cloud["statusHint"] == "Offline"


def test_proportional_two_machine_placement_full_local_and_empty_remote():
    data = run_node(
        """
        const agents = ['CoordOne', 'WorkerTwo', 'WorkerThree', 'WorkerFour', 'WorkerFive', 'WorkerSix'].map((name, i) => ({
          mail_instance_id: 'peer-pro',
          agent_id: String(i + 1),
          name,
          isLocal: true,
          shareable: true,
          running: true,
          act_state: i % 2 === 0 ? 'work' : 'wait',
          program: 'claude-code',
        }));
        const snap = {
          version: 1,
          synthetic: false,
          machines: [
            { id: 'peer-pro', mail_instance_id: 'peer-pro', name: 'pro', slug: 'pro', glyph: '◆', glyph_id: 'diamond', pattern_id: 'solid', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'peer-wsl', mail_instance_id: 'peer-wsl', name: 'wsl', slug: 'wsl', glyph: '▲', glyph_id: 'triangle', pattern_id: 'dashed', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'offline', label: 'Offline' } },
          ],
          agents,
          messages: [
            { id: 'syn-leak', synthetic: true, shareable: true, delivery_state: 'delivered', sender_party: { party: { v: 1, mail_instance_id: 'peer-pro', agent_id: '1' }, party_key: 'v1:peer-pro:1', name: 'CoordOne', isLocal: true }, recipients: [{ party: { v: 1, mail_instance_id: 'peer-pro', agent_id: '2' }, party_key: 'v1:peer-pro:2', name: 'WorkerTwo', isLocal: true }], subject: 'Leak', ts: 1765000200 },
          ],
        };
        const composed = E.peerGraph.composePeerGraphSnapshot(snap, { agents }, F);
        const prefs = { cloudStyle: 'soft-hull', phoneGraph: 'network' };
        const landscape = E.peerGraph.layoutPeerMiniGraph(composed, prefs, { width: 340, height: 210, mode: 'network' }, F);
        const portrait = E.peerGraph.layoutPeerMiniGraph(composed, prefs, { width: 220, height: 320, compact: true, mode: 'network' }, F);
        const pick = l => {
          const [pro, wsl] = l.clouds;
          return {
            width: l.width,
            height: l.height,
            edgeCount: l.edges.length,
            minCloudGap: l.physicsMetrics.minCloudGap,
            proArea: pro.bbox.width * pro.bbox.height,
            wslArea: wsl.bbox.width * wsl.bbox.height,
            proCenter: pro.center,
            wslCenter: wsl.center,
            allInBounds: l.clouds.every(c => c.bbox.left >= 0 && c.bbox.top >= 0 && c.bbox.right <= l.width && c.bbox.bottom <= l.height),
          };
        };
        console.log(JSON.stringify({ landscape: pick(landscape), portrait: pick(portrait) }));
        """
    )
    for tag, view in (("landscape", data["landscape"]), ("portrait", data["portrait"])):
        assert view["edgeCount"] == 0, (tag, view)
        assert view["minCloudGap"] > 0, (tag, view)
        assert view["proArea"] > view["wslArea"] * 2.0, (tag, view)
        assert view["allInBounds"] is True, (tag, view)
    # Landscape splits primarily horizontally (wsl to the right of pro); portrait vertically (wsl below pro).
    ls, pt = data["landscape"], data["portrait"]
    assert abs(ls["wslCenter"]["x"] - ls["proCenter"]["x"]) > abs(ls["wslCenter"]["y"] - ls["proCenter"]["y"])
    assert abs(pt["wslCenter"]["y"] - pt["proCenter"]["y"]) > abs(pt["wslCenter"]["x"] - pt["proCenter"]["x"])


def _run_cockpit_peer_poll_with_demo(responses):
    html = COCKPIT.read_text(encoding="utf-8")
    poll_block = html[html.index("let peerAgentsRenderer=null;"):html.index("function peerHasLiveLocalAgents()")]
    listener_block = html[html.index("function syncPeerPreviewAttr(){"):html.index("document.addEventListener('oc:prefs-changed'")]
    return run_node(
        f"""
        const vm = require('vm');
        const listeners = new Map();
        const attrs = new Map();
        const storage = new Map([[F.STORAGE_KEYS.enabled, '1']]);
        globalThis.localStorage = {{
          getItem: k => storage.get(k) ?? null,
          setItem: (k, v) => storage.set(k, String(v)),
          removeItem: k => storage.delete(k),
        }};
        globalThis.CustomEvent = function(type, init) {{ this.type = type; this.detail = init && init.detail; }};
        globalThis.document = {{
          documentElement: {{
            setAttribute: (k, v) => attrs.set(k, String(v)),
            removeAttribute: k => attrs.delete(k),
          }},
          addEventListener: (type, fn) => {{
            if (!listeners.has(type)) listeners.set(type, []);
            listeners.get(type).push(fn);
          }},
          dispatchEvent: ev => {{
            for (const fn of (listeners.get(ev.type) || [])) fn(ev);
          }},
        }};
        const responses = {json.dumps(responses)};
        let fetchCount = 0;
        const sandbox = {{
          window: {{
            OrreryPeerFixture: F,
            OrreryDemo: {{ on: true }},
          }},
          document: globalThis.document,
          CustomEvent: globalThis.CustomEvent,
          currentAgents: [],
          rosterEl: null,
          rosterPast: null,
          promptRecipients: null,
          fetch: async () => {{
            const spec = responses[Math.min(fetchCount++, responses.length - 1)];
            return {{
              status: spec.status,
              ok: spec.status >= 200 && spec.status < 300,
              json: async () => spec.body,
            }};
          }},
          console,
        }};
        sandbox.globalThis = sandbox;
        vm.createContext(sandbox);
        vm.runInContext({json.dumps(poll_block + "\n" + listener_block)}, sandbox);
        (async () => {{
          await sandbox.pollPeerSnapshot();
          const initial = F.visibleSnapshot();
          for (const fn of (listeners.get('oc:peer-preview-changed') || [])) fn();
          await new Promise(r => setTimeout(r, 0));
          const afterEvent = F.visibleSnapshot();
          console.log(JSON.stringify({{ initial, afterEvent, fetchCount }}));
        }})();
        """
    )


def test_demo_mode_keeps_live_peer_snapshot_when_configured():
    live_payload = {
        "configured": True,
        "synthetic": False,
        "machines": [
            {"id": "inst-a", "mail_instance_id": "inst-a", "name": "node-a", "slug": "node-a",
             "glyph": "◆", "glyph_id": "diamond", "pattern_id": "solid", "tone_token": "local",
             "isLocal": True, "shareable": True},
            {"id": "inst-b", "mail_instance_id": "inst-b", "name": "node-b", "slug": "node-b",
             "glyph": "▲", "glyph_id": "triangle", "pattern_id": "dashed", "tone_token": "peer-a",
             "isLocal": False, "shareable": True},
        ],
        "agents": [
            {"mail_instance_id": "inst-a", "agent_id": "1", "name": "AlphaCoord", "isLocal": True,
             "shareable": True, "running": True, "act_state": "work"},
            {"mail_instance_id": "inst-b", "agent_id": "2", "name": "BetaWorker", "isLocal": False,
             "shareable": True, "running": True, "act_state": "work"},
        ],
    }
    data = _run_cockpit_peer_poll_with_demo([{"status": 200, "body": live_payload}])
    assert data["fetchCount"] >= 1
    for snap in (data["initial"], data["afterEvent"]):
        assert snap["synthetic"] is False
        machines = [m["name"] for m in snap["machines"]]
        assert machines == ["node-a", "node-b"]
        assert "Workstation" not in machines and "Cluster" not in machines
        assert [a["name"] for a in snap["agents"]] == ["AlphaCoord", "BetaWorker"]


@pytest.mark.parametrize("unconfigured", [
    {"status": 200, "body": {"configured": False}},
    {"status": 404, "body": {}},
])
def test_demo_mode_uses_synthetic_samples_only_when_peer_unconfigured(unconfigured):
    data = _run_cockpit_peer_poll_with_demo([unconfigured])
    assert data["fetchCount"] >= 1
    for snap in (data["initial"], data["afterEvent"]):
        assert snap["synthetic"] is True
        machines = [m["name"] for m in snap["machines"]]
        assert "Workstation" in machines and "Cluster" in machines
