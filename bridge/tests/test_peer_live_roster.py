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
    assert data["composedMsgIds"] == ["m1"] and data["hop1"] == {"agents": ["AlphaCoord", "BetaWork"], "machines": ["node-a", "node-b"]}
    assert data["hop2"] == {"agents": ["AlphaCoord", "BetaWork", "GammaWait"], "machines": ["node-a", "node-b"]}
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
        const connectedEmptyHint = E.peerGraph.computeMachineCloud(
          { id: 'peer-remote', name: 'node-b', isLocal: false, connection: { state: 'connected', label: 'Connected' } },
          [],
          'soft-hull'
        ).statusHint;
        const offlineEmptyHint = E.peerGraph.computeMachineCloud(
          { id: 'peer-remote', name: 'node-b', isLocal: false, connection: { state: 'offline', label: 'Offline' } },
          [],
          'soft-hull'
        ).statusHint;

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
          connectedEmptyHint,
          offlineEmptyHint,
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
    assert data["filteredMachines"] == ["pro"]
    assert data["connectedEmptyHint"] == ""
    assert data["offlineEmptyHint"] == "Offline"
    for label, layout in (
        ("netBefore", data["netBefore"]),
        ("netAfter", data["netAfter"]),
        ("hierBefore", data["hierBefore"]),
        ("hierAfter", data["hierAfter"]),
    ):
        assert layout["clouds"] == [], (label, layout)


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
        const filteredLocalOnly = E.peerGraph.layoutPeerMiniGraph(composed, prefs, { width: 340, height: 210, mode: 'network' }, F);
        const model = E.peerGraph.buildPeerGraphModel(composed, F);
        model.machines.push(snap.machines[1]);
        model.agentsByMachine.set('peer-wsl', []);
        const landscape = E.peerGraph.solvePeerNetworkPhysics(model, { width: 340, height: 210, cloudStyle: 'soft-hull' });
        const portrait = E.peerGraph.solvePeerNetworkPhysics(model, { width: 220, height: 320, compact: true, cloudStyle: 'soft-hull' });
        const pick = l => {
          const [pro, wsl] = l.clouds;
          return {
            width: l.width,
            height: l.height,
            edgeCount: l.edges.length,
            minNodeClusterGap: l.physicsMetrics.minNodeClusterGap,
            proArea: pro.bbox.width * pro.bbox.height,
            wslArea: wsl.bbox.width * wsl.bbox.height,
            proCenter: pro.center,
            wslCenter: wsl.center,
            nodesAndLabelsInBounds: [...l.nodes.values()].every(n => n.x >= 0 && n.x <= l.width && n.y >= 0 && n.y <= l.height) &&
              l.clouds.every(c => !c.label || (c.label.x >= 0 && c.label.y >= 0 && c.label.x + c.label.width <= l.width && c.label.y + c.label.height <= l.height)),
          };
        };
        console.log(JSON.stringify({ localOnlyCloudCount: filteredLocalOnly.clouds.length, landscape: pick(landscape), portrait: pick(portrait) }));
        """
    )
    assert data["localOnlyCloudCount"] == 0
    for tag, view in (("landscape", data["landscape"]), ("portrait", data["portrait"])):
        assert view["edgeCount"] == 0, (tag, view)
        assert view["minNodeClusterGap"] >= 14.0, (tag, view)
        assert view["proArea"] > view["wslArea"] * 2.0, (tag, view)
        assert view["nodesAndLabelsInBounds"] is True, (tag, view)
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
          getElementById: () => null,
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


def test_mini_graph_hierarchy_and_focus_keep_the_local_cloud_without_remote_agents():
    if not NODE:
        pytest.skip("node is not installed")
    script = f"""
        const fs = require('fs');
        const vm = require('vm');
        class FakeClassList {{
          constructor(el) {{ this.el = el; this.set = new Set(); }}
          add(...cs) {{ cs.filter(Boolean).forEach(c => this.set.add(c)); this.sync(); }}
          remove(...cs) {{ cs.filter(Boolean).forEach(c => this.set.delete(c)); this.sync(); }}
          toggle(c, f) {{
            const on = f === undefined ? !this.set.has(c) : Boolean(f);
            if (on) this.set.add(c); else this.set.delete(c);
            this.sync(); return on;
          }}
          contains(c) {{ return this.set.has(c); }}
          sync() {{ this.el.attrs.class = [...this.set].join(' '); }}
        }}
        class FakeEl {{
          constructor(tag, id = '') {{
            this.tagName = tag; this.id = id; this.attrs = {{}}; this.dataset = {{}};
            this.style = {{ setProperty(){{}}, removeProperty(){{}}, getPropertyValue(){{ return ''; }} }};
            this.children = []; this.parentElement = null; this.listeners = new Map();
            this.classList = new FakeClassList(this); this.textContent = ''; this.hidden = false;
            this.clientWidth = 300; this.clientHeight = 200; this.offsetWidth = 300; this.offsetHeight = 200;
            this.scrollLeft = 0; this.scrollTop = 0; this.scrollWidth = 300; this.scrollHeight = 200;
            this.isConnected = true;
          }}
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
          insertAdjacentHTML() {{}}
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
          appendChild(child) {{
            if (child.parentElement) {{
              const idx = child.parentElement.children.indexOf(child);
              if (idx >= 0) child.parentElement.children.splice(idx, 1);
            }}
            child.parentElement = this; this.children.push(child); return child;
          }}
          append(...nodes) {{ nodes.forEach(n => this.appendChild(n)); }}
          prepend(child) {{ child.parentElement = this; this.children.unshift(child); }}
          replaceChildren(...nodes) {{ this.children.forEach(c => {{ c.parentElement = null; }}); this.children = []; nodes.forEach(n => this.appendChild(n)); }}
          remove() {{
            if (!this.parentElement) return;
            const idx = this.parentElement.children.indexOf(this);
            if (idx >= 0) this.parentElement.children.splice(idx, 1);
            this.parentElement = null;
          }}
          addEventListener(t, fn) {{ if (!this.listeners.has(t)) this.listeners.set(t, []); this.listeners.get(t).push(fn); }}
          dispatchEvent(ev) {{ ev.target = ev.target || this; ev.currentTarget = this; for (const fn of (this.listeners.get(ev.type) || []).slice()) fn(ev); }}
          matches(sel) {{ return sel.split(',').some(p => p.trim().startsWith('.') && this.classList.contains(p.trim().slice(1))); }}
          closest(sel) {{ let c = this; while (c) {{ if (c.matches && c.matches(sel)) return c; c = c.parentElement; }} return null; }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{ for (const ch of node.children) {{ if (ch.matches(sel)) out.push(ch); walk(ch); }} }};
            walk(this); return out;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement; }} return false; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth, bottom: this.clientHeight, width: this.clientWidth, height: this.clientHeight }}; }}
          focus() {{}}
        }}
        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const resetBtn = new FakeEl('button'); resetBtn.classList.add('mini-appearance-reset'); appearancePanel.append(resetBtn);
        mailRail.append(new FakeEl('header'), miniViewport); miniViewport.append(miniScroll); miniScroll.append(miniSvg);
        for (const el of [miniViewport, miniSvg, mailRail, appearancePanel]) byId.set(el.id, el);
        const docListeners = new Map();
        const documentElement = new FakeEl('html');
        documentElement.dataset.colorTheme = 'dark';
        const document = {{
          documentElement,
          hidden: false, activeElement: null, head: new FakeEl('head'), body: new FakeEl('body'),
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: t => ({{ width: String(t).length * 6 }}) }});
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener: (t, fn) => {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent: ev => {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
        }};
        const storage = new Map();
        const localStorage = {{ getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)), removeItem: k => storage.delete(k) }};
        const currentAgents = [
          {{ name: 'LocalCoord', running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic' }},
          {{ name: 'LocalChild', parent_agent: 'LocalCoord', running: true, act_state: 'wait', program: 'codex-cli', provider: 'openai' }},
        ];
        const window = {{
          innerWidth: 1280, innerHeight: 800, matchMedia: () => ({{ matches: false }}),
          addEventListener() {{}}, requestAnimationFrame: () => 1, cancelAnimationFrame() {{}},
          OC: {{
            agents: () => currentAgents,
            activeAgent: () => 'LocalCoord',
            miniView: () => ({{ mode: 'orrery', depth: 1, mailLinks: 'keep' }}),
            lineageParent: new Map([['LocalChild', 'LocalCoord']]),
            lineageHue: new Map(),
            mailBacklog: () => [],
            graphPendingAgents: () => [],
            pendingAgentAction: () => '',
            decodeRingValues: () => null,
            providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
            providerLogoSrc: () => '',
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
        vm.runInContext(fs.readFileSync({json.dumps(str(FIXTURE))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(EFFECTS))}, 'utf8'), sandbox);
        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / "lineage_view.js"))});
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY))}, 'utf8'), sandbox);

        const PF = sandbox.window.OrreryPeerFixture;
        PF.setEnabled(true);
        const summarizeSvg = () => ({{
          peerClass: miniSvg.classList.contains('peer-preview-graph'),
          clouds: miniSvg.querySelectorAll('.peer-cloud').map(el => el.dataset.machineName),
          lineageClouds: [...new Set(miniSvg.querySelectorAll('.lineage-cloud').map(el => el.getAttribute('data-machine-id')))],
          labels: miniSvg.querySelectorAll('.peer-cloud-label').map(el => el.dataset.machineName),
          nodes: miniSvg.querySelectorAll('.orrery-agent').map(el => el.dataset.agent).sort(),
        }});

        // 1) Local-only snapshot (remote machine connected with 0 agents): only this machine's cloud.
        PF.setLiveSnapshot({{
          configured: true, synthetic: false,
          machines: [
            {{ id: 'inst-a', mail_instance_id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'inst-b', mail_instance_id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '▲', tone_token: 'peer-a', isLocal: false, shareable: true, connection: {{ state: 'connected', label: 'Connected' }} }},
          ],
          agents: [
            {{ mail_instance_id: 'inst-a', agent_id: '1', name: 'LocalCoord', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'inst-a', agent_id: '2', name: 'LocalChild', parent_agent: 'LocalCoord', isLocal: true, shareable: true, running: true, act_state: 'wait' }},
          ],
          messages: [],
        }});
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'orrery', depth: 1, mailLinks: 'keep' }} }}));
        const localOnlyHier = summarizeSvg();
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 1, mailLinks: 'keep' }} }}));
        const localOnlyFocus = summarizeSvg();

        // 2) Focus includes machines by hop count. Lineage includes isolated agents in its own section.
        PF.setLiveSnapshot({{
          configured: true, synthetic: false,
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
            {{ id: 'm-hop2', delivery_state: 'delivered', shareable: true,
               sender_party: {{ party: {{ v: 1, mail_instance_id: 'inst-a', agent_id: '2' }}, party_key: 'v1:inst-a:2', name: 'LocalChild', isLocal: true }},
               recipients: [{{ party: {{ v: 1, mail_instance_id: 'inst-b', agent_id: '3' }}, party_key: 'v1:inst-b:3', name: 'RemoteHop2', isLocal: false }}],
               subject: 'Hop2', ts: 1765000100 }},
          ],
        }});
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 1, mailLinks: 'keep' }} }}));
        const filteredLocalFocus = summarizeSvg();
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 2, mailLinks: 'keep' }} }}));
        const remoteFocus = summarizeSvg();
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'orrery', depth: 2, mailLinks: 'keep' }} }}));
        const remoteHier = summarizeSvg();

        console.log(JSON.stringify({{ localOnlyHier, localOnlyFocus, filteredLocalFocus, remoteFocus, remoteHier }}));
        """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["localOnlyHier"]["lineageClouds"] == ["inst-a"]
    assert data["localOnlyHier"]["nodes"] == ["LocalChild", "LocalCoord"]
    for key in ("localOnlyFocus", "filteredLocalFocus"):
        view = data[key]
        assert view["peerClass"] is False, (key, view)
        assert view["clouds"] == ["node-a"] and view["labels"] == ["node-a"], (key, view)
        assert view["nodes"] == ["LocalChild", "LocalCoord"], (key, view)
    assert data["remoteFocus"]["peerClass"] is True
    assert set(data["remoteFocus"]["clouds"]) == {"node-a", "node-b"}
    assert set(data["remoteFocus"]["labels"]) == {"node-a", "node-b"}
    assert "node-c" not in data["remoteFocus"]["clouds"]
    assert data["remoteFocus"]["nodes"] == ["LocalChild", "LocalCoord", "RemoteHop2"]
    assert data["remoteHier"]["peerClass"] is True
    assert data["remoteHier"]["lineageClouds"] == ["inst-a"]
    assert data["remoteHier"]["nodes"] == ["IsolatedRemote", "LocalChild", "LocalCoord", "RemoteHop2"]


def test_remote_minigraph_nodes_machine_ring_attributes_and_css(tmp_path):
    """Remote mini-graph nodes (Hierarchy, Focus, Telemetry, Planetarium) carry remote/tone/color attrs, working motion rings, and machine-colored CSS while local nodes stay amber."""
    if not NODE:
        pytest.skip("node not installed")

    # 1) Verify DOM attributes, classes, inline --peer-ring-color, and .motion-ring/.orrery-motion-ring across Hierarchy, Focus, and Telemetry.
    script = f"""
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
            this.tagName = tag;
            this.id = id;
            this.attrs = {{}};
            this.dataset = {{}};
            this.styles = {{}};
            this.style = {{
              setProperty: (k, v) => {{ this.styles[k] = String(v); }},
              removeProperty: (k) => {{ delete this.styles[k]; }},
              getPropertyValue: (k) => this.styles[k] || '',
            }};
            this.children = [];
            this.parentElement = null;
            this.listeners = new Map();
            this.classList = new FakeClassList(this);
            this.textContent = '';
            this.hidden = false;
            this.clientWidth = 320; this.clientHeight = 220;
            this.offsetWidth = 320; this.offsetHeight = 220;
            this.scrollLeft = 0; this.scrollTop = 0;
            this.scrollWidth = 320; this.scrollHeight = 220;
            this.isConnected = true;
          }}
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
          insertAdjacentHTML() {{}}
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
            if (idx >= 0) this.children.splice(idx, 0, child);
            else this.children.push(child);
            return child;
          }}
          replaceChildren(...nodes) {{ this.children.forEach(c => {{ c.parentElement = null; }}); this.children = []; nodes.forEach(n => this.appendChild(n)); }}
          remove() {{
            if (!this.parentElement) return;
            const idx = this.parentElement.children.indexOf(this);
            if (idx >= 0) this.parentElement.children.splice(idx, 1);
            this.parentElement = null;
          }}
          addEventListener(t, fn) {{ if (!this.listeners.has(t)) this.listeners.set(t, []); this.listeners.get(t).push(fn); }}
          dispatchEvent(ev) {{ ev.target = ev.target || this; ev.currentTarget = this; for (const fn of (this.listeners.get(ev.type) || []).slice()) fn(ev); }}
          matches(sel) {{ return sel.split(',').some(p => p.trim().startsWith('.') && this.classList.contains(p.trim().slice(1))); }}
          closest(sel) {{ let c = this; while (c) {{ if (c.matches && c.matches(sel)) return c; c = c.parentElement; }} return null; }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{ for (const ch of node.children) {{ if (ch.matches(sel)) out.push(ch); walk(ch); }} }};
            walk(this); return out;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement; }} return false; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth, bottom: this.clientHeight, width: this.clientWidth, height: this.clientHeight }}; }}
          focus() {{}}
        }}
        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const resetBtn = new FakeEl('button'); resetBtn.classList.add('mini-appearance-reset'); appearancePanel.append(resetBtn);
        mailRail.append(new FakeEl('header'), miniViewport); miniViewport.append(miniScroll); miniScroll.append(miniSvg);
        for (const el of [miniViewport, miniSvg, mailRail, appearancePanel]) byId.set(el.id, el);
        const docListeners = new Map();
        const documentElement = new FakeEl('html');
        documentElement.dataset.colorTheme = 'dark';
        const document = {{
          documentElement,
          hidden: false, activeElement: null, head: new FakeEl('head'), body: new FakeEl('body'),
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: t => ({{ width: String(t || '').length * 6 }}) }});
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          addEventListener: (t, fn) => {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent: ev => {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
          querySelector: () => null,
          querySelectorAll: () => [],
        }};
        const storage = new Map();
        const localStorage = {{ getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)) }};
        const currentAgents = [
          {{ name: 'LocalCoord', running: true, act_state: 'work', program: 'claude-code', provider: 'anthropic' }},
        ];
        const window = {{
          innerWidth: 1280, innerHeight: 800,
          matchMedia: () => ({{ matches: true, addEventListener() {{}} }}),
          addEventListener() {{}},
          requestAnimationFrame: () => 1,
          cancelAnimationFrame() {{}},
          OrreryIcons: {{ markup: () => '' }},
          OC: {{
            agents: () => currentAgents,
            activeAgent: () => 'LocalCoord',
            miniView: () => ({{ mode: 'orrery', depth: 2, mailLinks: 'keep' }}),
            lineageParent: new Map(),
            lineageHue: new Map(),
            mailBacklog: () => [],
            graphPendingAgents: () => [],
            pendingAgentAction: () => '',
            decodeRingValues: () => ({{ spin: '2.00s', glow: '0.240' }}),
            providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
            providerLogoSrc: () => '',
            jumpToAgent() {{}},
            peer: {{ openMailForParty() {{}} }},
          }},
          OrreryNetworkCore: {{
            defaults: {{ NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 }},
            createDefs() {{}},
            mergePeerSnapshot(nodes, edges, spawn, peerSnap) {{
              const machinesById = new Map((peerSnap.machines || []).map(m => [m.id || m.mail_instance_id, m]));
              const outNodes = [];
              const keyToName = new Map();
              for (const a of (peerSnap.agents || [])) {{
                const m = machinesById.get(a.machine_id || a.mail_instance_id) || {{}};
                const isRemote = a.isLocal === false;
                const nm = isRemote ? (a.qualified_name || `${{a.name}}@${{m.slug || 'peer'}}`) : a.name;
                keyToName.set(a.party_key, nm);
                outNodes.push({{
                  name: nm, displayName: a.name, running: a.running !== false, actState: a.act_state || 'wait',
                  machineId: m.id || '', machineName: m.name || '', machineTone: m.tone_token || (isRemote ? 'peer-a' : 'local'),
                  isRemote, party_key: a.party_key,
                }});
              }}
              return {{ active: true, nodes: outNodes, edges: edges.slice(), spawn: spawn.slice() }};
            }},
            buildElements(svg, gmap, _e, _s, opts) {{
              const els = {{ node: new Map(), edge: [], badge: [] }};
              for (const [name, g] of gmap) {{
                const grp = opts.render(name, g);
                svg.appendChild(grp);
                els.node.set(name, {{ grp }});
              }}
              return els;
            }},
            step() {{ return 0.01; }},
            separateNodes() {{ return 0.01; }},
            paint() {{}},
            fit() {{ return {{ k: 1, vx: 0, vy: 0 }}; }},
          }},
          OrreryNetworkNode: {{
            render(name, g) {{
              const grp = document.createElementNS('http://www.w3.org/2000/svg', 'g');
              grp.setAttribute('class', g.running ? 'node run' : 'node');
              grp.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'circle')).setAttribute('class', 'ring');
              if (!g.isRemote && g.actState === 'work') {{
                grp.classList.add('act-work');
                grp.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'circle')).setAttribute('class', 'motion-ring');
              }}
              const tx = document.createElementNS('http://www.w3.org/2000/svg', 'text');
              tx.textContent = name;
              grp.appendChild(tx);
              return grp;
            }},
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
        vm.runInContext(fs.readFileSync({json.dumps(str(FIXTURE))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(EFFECTS))}, 'utf8'), sandbox);
        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / "lineage_view.js"))});
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY))}, 'utf8'), sandbox);

        const PF = sandbox.window.OrreryPeerFixture;
        PF.setEnabled(true);
        PF.setLiveSnapshot({{
          configured: true, synthetic: false,
          machines: [
            {{ id: 'inst-a', mail_instance_id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'inst-b', mail_instance_id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '▲', tone_token: 'peer-a', color: '#45b7d1', isLocal: false, shareable: true }},
            {{ id: 'inst-c', mail_instance_id: 'inst-c', name: 'node-c', slug: 'node-c', glyph: '●', tone_token: 'peer-b', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'inst-a', agent_id: '1', name: 'LocalCoord', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'inst-b', agent_id: '2', name: 'RemoteCustom', isLocal: false, shareable: true, running: true, act_state: 'work', decode_tps: 30 }},
            {{ mail_instance_id: 'inst-c', agent_id: '3', name: 'RemoteTone', isLocal: false, shareable: true, running: true, act_state: 'wait' }},
          ],
          messages: [
            {{ id: 'm1', delivery_state: 'delivered', shareable: true,
               sender_party: {{ party: {{ v: 1, mail_instance_id: 'inst-a', agent_id: '1' }}, party_key: 'v1:inst-a:1', name: 'LocalCoord', isLocal: true }},
               recipients: [{{ party: {{ v: 1, mail_instance_id: 'inst-b', agent_id: '2' }}, party_key: 'v1:inst-b:2', name: 'RemoteCustom', isLocal: false }}],
               subject: 'S1', ts: 1765000100 }},
            {{ id: 'm2', delivery_state: 'delivered', shareable: true,
               sender_party: {{ party: {{ v: 1, mail_instance_id: 'inst-a', agent_id: '1' }}, party_key: 'v1:inst-a:1', name: 'LocalCoord', isLocal: true }},
               recipients: [{{ party: {{ v: 1, mail_instance_id: 'inst-c', agent_id: '3' }}, party_key: 'v1:inst-c:3', name: 'RemoteTone', isLocal: false }}],
               subject: 'S2', ts: 1765000101 }},
          ],
        }});

        function inspectNodes(selector) {{
          const out = {{}};
          for (const el of miniSvg.querySelectorAll(selector)) {{
            out[el.dataset.agent] = {{
              peerRemote: el.getAttribute('data-peer-remote'),
              classes: [...el.classList.set],
              ringColorVar: el.style.getPropertyValue('--peer-ring-color'),
              hasOrreryMotionRing: Boolean(el.querySelector('.orrery-motion-ring')),
              hasTelemetryMotionRing: Boolean(el.querySelector('.motion-ring')),
            }};
          }}
          return out;
        }}

        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'orrery', depth: 2, mailLinks: 'keep' }} }}));
        const hier = inspectNodes('.orrery-agent');
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'network', depth: 2, mailLinks: 'keep' }} }}));
        const focus = inspectNodes('.orrery-agent');
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'telemetry', depth: 2, mailLinks: 'keep' }} }}));
        const telemetry = inspectNodes('.node');

        console.log(JSON.stringify({{ hier, focus, telemetry }}));
    """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)

    for mode_name in ("hier", "focus"):
        nodes = data[mode_name]
        assert nodes["LocalCoord"]["peerRemote"] is None
        assert nodes["LocalCoord"]["hasOrreryMotionRing"] is True

        rc = nodes["RemoteCustom"]
        assert rc["peerRemote"] == "1"
        assert "tone-peer-a" in rc["classes"]
        assert "working" in rc["classes"] and "is-working" in rc["classes"]
        assert rc["ringColorVar"] == "#45b7d1"
        assert rc["hasOrreryMotionRing"] is True

        rt = nodes["RemoteTone"]
        assert rt["peerRemote"] == "1"
        assert "tone-peer-b" in rt["classes"]
        assert "working" not in rt["classes"]
        assert rt["ringColorVar"] == ""

    tnodes = data["telemetry"]
    assert tnodes["LocalCoord"]["peerRemote"] is None
    assert "act-work" in tnodes["LocalCoord"]["classes"]
    assert tnodes["LocalCoord"]["hasTelemetryMotionRing"] is True

    trc = tnodes["RemoteCustom"]
    assert trc["peerRemote"] == "1"
    assert "tone-peer-a" in trc["classes"]
    assert "run" in trc["classes"] and "act-work" in trc["classes"] and "working" in trc["classes"]
    assert trc["ringColorVar"] == "#45b7d1"
    assert trc["hasTelemetryMotionRing"] is True

    trt = tnodes["RemoteTone"]
    assert trt["peerRemote"] == "1"
    assert "tone-peer-b" in trt["classes"]
    assert "act-work" not in trt["classes"]
    assert trt["ringColorVar"] == ""

    # 2) Verify actual computed CSS in Chromium for cockpit.html + orrery_view.css + theme_light.css.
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
    telemetry_css_path = BRIDGE.parent.parent / "orrery-telemetry" / "dashboard" / "network_graph.css"
    telemetry_css = telemetry_css_path.read_text(encoding="utf-8") if telemetry_css_path.is_file() else ""
    has_telemetry_css_link = 'href="/telemetry/static/network_graph.css"' in cockpit_html
    check_tel_css = telemetry_css_path.is_file() or (".miniorrery.telemetry-physics .node .motion-ring" in style_blocks)
    if not telemetry_css_path.is_file() and ".miniorrery.telemetry-physics .node .motion-ring" not in style_blocks:
        assert has_telemetry_css_link

    probe_html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>{orrery_css}</style>
<style>{style_blocks}</style>
<style>{telemetry_css}</style>
<style>{light_css}</style>
</head><body>
<svg class="miniorrery peer-preview-graph" viewBox="0 0 300 200">
  <g id="localMini" class="orrery-agent mini-agent peer-agent is-working is-local peer-tone-local" data-remote="0">
    <circle class="mini-lineage-ring peer-agent-ring" cx="30" cy="30" r="11"></circle>
    <circle class="orrery-motion-ring mini-motion-ring" cx="30" cy="30" r="13.7" pathLength="100"></circle>
  </g>
  <g id="remoteMiniCustom" class="orrery-agent mini-agent peer-agent is-working working is-remote tone-peer-a peer-tone-peer-a" data-remote="1" data-peer-remote="1" style="--peer-tone-color:#45b7d1;--peer-ring-color:#45b7d1;">
    <circle class="mini-lineage-ring peer-agent-ring" cx="80" cy="30" r="11"></circle>
    <circle class="orrery-motion-ring mini-motion-ring" cx="80" cy="30" r="13.7" pathLength="100"></circle>
  </g>
  <g id="remoteMiniSel" class="orrery-agent mini-agent peer-agent is-remote is-peer-selected tone-peer-b peer-tone-peer-b" data-remote="1" data-peer-remote="1">
    <circle class="mini-lineage-ring peer-agent-ring" cx="130" cy="30" r="11"></circle>
  </g>
</svg>
<svg class="miniorrery telemetry-physics" viewBox="0 0 300 200">
  <g id="localTel" class="node run act-work">
    <circle class="ring" cx="30" cy="30" r="13"></circle>
    <circle class="motion-ring" cx="30" cy="30" r="15.7" pathLength="100"></circle>
  </g>
  <g id="remoteTelCustom" class="node run act-work working peer-agent tone-peer-a peer-tone-peer-a" data-peer-remote="1" style="--peer-tone-color:#45b7d1;--peer-ring-color:#45b7d1;">
    <circle class="ring" cx="80" cy="30" r="13"></circle>
    <circle class="motion-ring" cx="80" cy="30" r="15.7" pathLength="100"></circle>
  </g>
  <g id="remoteTelTone" class="node run act-work working peer-agent tone-peer-b peer-tone-peer-b" data-peer-remote="1">
    <circle class="ring" cx="130" cy="30" r="13"></circle>
    <circle class="motion-ring" cx="130" cy="30" r="15.7" pathLength="100"></circle>
  </g>
  <g id="remoteTelSel" class="node run selnode peer-agent tone-peer-a peer-tone-peer-a" data-peer-remote="1" style="--peer-tone-color:#45b7d1;--peer-ring-color:#45b7d1;">
    <circle class="ring" cx="180" cy="30" r="13"></circle>
  </g>
</svg>
<script>
const cs = (id, sel) => getComputedStyle(document.querySelector(id + ' ' + sel));
const out = {{
  miniLocalMotion: cs('#localMini', '.orrery-motion-ring').stroke,
  miniRemoteStatic: cs('#remoteMiniCustom', '.peer-agent-ring').stroke,
  miniRemoteMotion: cs('#remoteMiniCustom', '.orrery-motion-ring').stroke,
  miniRemoteMotionGlow: cs('#remoteMiniCustom', '.orrery-motion-ring').filter,
  miniRemoteGlow: cs('#remoteMiniCustom', '.peer-agent-ring').filter,
  miniRemoteSel: cs('#remoteMiniSel', '.peer-agent-ring').stroke,
  telLocalMotion: cs('#localTel', '.motion-ring').stroke,
  telRemoteStatic: cs('#remoteTelCustom', '.ring').stroke,
  telRemoteMotion: cs('#remoteTelCustom', '.motion-ring').stroke,
  telRemoteGlow: cs('#remoteTelCustom', '.motion-ring').filter,
  telRemoteToneStatic: cs('#remoteTelTone', '.ring').stroke,
  telRemoteToneMotion: cs('#remoteTelTone', '.motion-ring').stroke,
  telRemoteSel: cs('#remoteTelSel', '.ring').stroke,
}};
document.body.setAttribute('data-css-out', JSON.stringify(out));
</script>
</body></html>"""
    probe_file = tmp_path / "minigraph_ring_probe.html"
    probe_file.write_text(probe_html, encoding="utf-8")
    user_data = tmp_path / "chrome-probe"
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
    import re as _re
    m = _re.search(r'data-css-out="([^"]+)"', chrome_res.stdout)
    assert m, chrome_res.stdout
    import html as _html
    css_out = json.loads(_html.unescape(m.group(1)))

    # Local stays amber (#f2b65a -> rgb(242, 182, 90))
    assert css_out["miniLocalMotion"] == "rgb(242, 182, 90)"

    # Remote static ring ~0.55 machine color, motion ring 1.0 machine color + machine-colored glow
    assert css_out["miniRemoteStatic"] == "color(srgb 0.270588 0.717647 0.819608 / 0.55)"
    assert css_out["miniRemoteMotion"] == "rgb(69, 183, 209)"
    assert css_out["miniRemoteMotionGlow"] == "none"
    assert "drop-shadow" in css_out["miniRemoteGlow"] and "242, 182, 90" not in css_out["miniRemoteGlow"]

    # Selected remote ring stays amber
    assert css_out["miniRemoteSel"] == "rgb(242, 182, 90)"

    if check_tel_css:
        assert css_out["telLocalMotion"] == "rgb(242, 182, 90)"
        assert css_out["telRemoteStatic"] == "color(srgb 0.270588 0.717647 0.819608 / 0.55)"
        assert css_out["telRemoteMotion"] == "rgb(69, 183, 209)"
        assert "drop-shadow" in css_out["telRemoteGlow"] and "242, 182, 90" not in css_out["telRemoteGlow"]
        # Tone-peer-b fallback (#ae92e0 -> rgb(174, 146, 224))
        assert css_out["telRemoteToneStatic"] == "color(srgb 0.682353 0.572549 0.878431 / 0.55)"
        assert css_out["telRemoteToneMotion"] == "rgb(174, 146, 224)"
        assert css_out["telRemoteSel"] == "rgb(242, 182, 90)"


def test_machine_color_priority_emoji_hexagon_peer_d_and_node_only_bounds():
    data = run_node(
        """
        const snap = {
          version: 1,
          synthetic: false,
          machines: [
            { id: 'm-local', mail_instance_id: 'm-local', name: 'local-host', slug: 'local-host', glyph_id: 'hexagon', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'm-amber', mail_instance_id: 'm-amber', name: 'custom-host', slug: 'custom-host', glyph_id: 'emoji', emoji: '🚀', tone_token: 'peer-b', color: '#f2b65a', isLocal: false, shareable: true },
            { id: 'm-peerd', mail_instance_id: 'm-peerd', name: 'peerd-host', slug: 'peerd-host', glyph_id: 'hexagon', tone_token: 'peer-d', isLocal: false, shareable: true },
          ],
          agents: [
            { mail_instance_id: 'm-local', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work' },
            { mail_instance_id: 'm-amber', agent_id: '2', name: 'AmberBot', isLocal: false, shareable: true, running: true, act_state: 'work' },
            { mail_instance_id: 'm-peerd', agent_id: '3', name: 'RoseBot', isLocal: false, shareable: true, running: true, act_state: 'wait' },
          ],
          messages: [
            { id: 'm-1', delivery_state: 'delivered', shareable: true,
              sender_party: { party: { v: 1, mail_instance_id: 'm-local', agent_id: '1' }, party_key: 'v1:m-local:1', name: 'LocalLead', isLocal: true },
              recipients: [{ party: { v: 1, mail_instance_id: 'm-amber', agent_id: '2' }, party_key: 'v1:m-amber:2', name: 'AmberBot', isLocal: false }],
              subject: 'Ping', ts: 1765000100 },
            { id: 'm-2', delivery_state: 'delivered', shareable: true,
              sender_party: { party: { v: 1, mail_instance_id: 'm-amber', agent_id: '2' }, party_key: 'v1:m-amber:2', name: 'AmberBot', isLocal: false },
              recipients: [{ party: { v: 1, mail_instance_id: 'm-local', agent_id: '1' }, party_key: 'v1:m-local:1', name: 'LocalLead', isLocal: true }],
              subject: 'Pong', ts: 1765000200 },
          ],
        };
        const composed = E.peerGraph.composePeerGraphSnapshot(snap, {
          agents: [
            { name: 'LocalLead', running: true, act_state: 'work' },
            { name: 'LocalChild', running: true, act_state: 'wait' },
          ],
          mailEdges: [
            { a: 'LocalLead', b: 'LocalChild', count: 2, latestTs: 100, latestSubject: 'Out', live: true },
            { a: 'LocalChild', b: 'LocalLead', count: 3, latestTs: 200, latestSubject: 'Back', live: false },
          ],
        }, F);

        const out = {};
        for (const mode of ['network', 'hierarchy']) {
          const layout = E.peerGraph.layoutPeerMiniGraph(composed, { cloudStyle: 'soft-hull', phoneGraph: mode }, { width: 240, height: 165, mode }, F);
          const cLeft = Math.min(...layout.clouds.map(c => c.bbox.left));
          const cRight = Math.max(...layout.clouds.map(c => c.bbox.right));
          const cTop = Math.min(...layout.clouds.map(c => c.bbox.top));
          const cBottom = Math.max(...layout.clouds.map(c => c.bbox.bottom));
          const oldCloudPaddedW = (cRight - cLeft) + 42;
          const oldCloudPaddedH = (cBottom - cTop) + 42;
          const cloudWithinFeatherEdge = layout.clouds.some(c =>
            c.bbox.left < 21 || c.bbox.top < 21 || c.bbox.right > layout.width - 21 || c.bbox.bottom > layout.height - 21
          );
          const allNodesInside = [...layout.nodes.values()].every(n =>
            n.x >= 0 && n.x <= layout.width && n.y >= 0 && n.y <= layout.height
          );
          const crossEdges = layout.edges.filter(e => e.crossMachine);
          const localMailEdges = layout.edges.filter(e => e.isLocalMail);
          out[mode] = {
            edgeRoutesCount: layout.edgeRoutes.size,
            minNodeClusterGap: layout.physicsMetrics.minNodeClusterGap,
            excludesCloudFeatherPadding: (layout.width < oldCloudPaddedW || layout.height < oldCloudPaddedH) && cloudWithinFeatherEdge,
            allNodesInside,
            crossEdgeCounts: crossEdges.map(e => e.count),
            localMailCounts: localMailEdges.map(e => e.count),
            clouds: layout.clouds.map(c => ({
              name: c.machineName,
              glyph: c.glyph,
              glyphId: c.glyphId,
              isEmoji: c.isEmoji,
              color: c.color,
              effectiveColor: c.effectiveColor,
              toneToken: c.toneToken,
            })),
          };
        }
        console.log(JSON.stringify(out));
        """
    )
    for mode in ("network", "hierarchy"):
        view = data[mode]
        assert view["edgeRoutesCount"] == 0, (mode, view)
        assert view["minNodeClusterGap"] >= 14.0, (mode, view)
        assert view["excludesCloudFeatherPadding"] is True, (mode, view)
        assert view["allNodesInside"] is True, (mode, view)
        assert view["crossEdgeCounts"] == [2], (mode, view)
        assert view["localMailCounts"] == [5], (mode, view)
        by_name = {c["name"]: c for c in view["clouds"]}
        assert by_name["local-host"]["glyph"] == ""
        assert by_name["custom-host"]["isEmoji"] is True and by_name["custom-host"]["glyph"] == "🚀"
        assert by_name["custom-host"]["color"] == "#f2b65a"
        assert by_name["custom-host"]["effectiveColor"] == "#f2b65a"
        assert by_name["custom-host"]["toneToken"] == "peer-b"
        assert by_name["peerd-host"]["glyph"] == ""
        assert by_name["peerd-host"]["effectiveColor"] == "#e87f9a"


def test_hierarchy_active_pane_white_dot_local_and_remote():
    if not NODE:
        pytest.skip("node is not installed")
    script = f"""
        const fs = require('fs');
        const vm = require('vm');
        class FakeClassList {{
          constructor(el) {{ this.el = el; this.set = new Set(); }}
          add(...cs) {{ cs.filter(Boolean).forEach(c => this.set.add(c)); this.sync(); }}
          remove(...cs) {{ cs.filter(Boolean).forEach(c => this.set.delete(c)); this.sync(); }}
          toggle(c, f) {{
            const on = f === undefined ? !this.set.has(c) : Boolean(f);
            if (on) this.set.add(c); else this.set.delete(c);
            this.sync(); return on;
          }}
          contains(c) {{ return this.set.has(c); }}
          sync() {{ this.el.attrs.class = [...this.set].join(' '); }}
        }}
        class FakeEl {{
          constructor(tag, id = '') {{
            this.tagName = tag; this.id = id; this.attrs = {{}}; this.dataset = {{}};
            this.style = {{ setProperty(){{}}, removeProperty(){{}}, getPropertyValue(){{ return ''; }} }};
            this.children = []; this.parentElement = null; this.listeners = new Map();
            this.classList = new FakeClassList(this); this.textContent = ''; this.hidden = false;
            this.clientWidth = 300; this.clientHeight = 200; this.offsetWidth = 300; this.offsetHeight = 200;
            this.scrollLeft = 0; this.scrollTop = 0; this.scrollWidth = 300; this.scrollHeight = 200;
            this.isConnected = true;
          }}
          setAttribute(k, v) {{
            this.attrs[k] = String(v);
            if (k === 'class') this.classList.set = new Set(String(v).split(/\\s+/).filter(Boolean));
            else if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
              this.dataset[prop] = String(v);
            }}
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{
            if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
              return Object.hasOwn(this.dataset, prop);
            }}
            return Object.hasOwn(this.attrs, k);
          }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          toggleAttribute(k, on) {{ if (on) this.attrs[k] = ''; else delete this.attrs[k]; }}
          insertAdjacentHTML() {{}}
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
          appendChild(child) {{
            if (child.parentElement) {{
              const idx = child.parentElement.children.indexOf(child);
              if (idx >= 0) child.parentElement.children.splice(idx, 1);
            }}
            child.parentElement = this; this.children.push(child); return child;
          }}
          append(...nodes) {{ nodes.forEach(n => this.appendChild(n)); }}
          prepend(child) {{ child.parentElement = this; this.children.unshift(child); }}
          replaceChildren(...nodes) {{ this.children.forEach(c => {{ c.parentElement = null; }}); this.children = []; nodes.forEach(n => this.appendChild(n)); }}
          remove() {{
            if (!this.parentElement) return;
            const idx = this.parentElement.children.indexOf(this);
            if (idx >= 0) this.parentElement.children.splice(idx, 1);
            this.parentElement = null;
          }}
          addEventListener(t, fn) {{ if (!this.listeners.has(t)) this.listeners.set(t, []); this.listeners.get(t).push(fn); }}
          dispatchEvent(ev) {{ ev.target = ev.target || this; ev.currentTarget = this; for (const fn of (this.listeners.get(ev.type) || []).slice()) fn(ev); }}
          matches(sel) {{ return sel.split(',').some(p => p.trim().startsWith('.') && this.classList.contains(p.trim().slice(1))); }}
          closest(sel) {{ let c = this; while (c) {{ if (c.matches && c.matches(sel)) return c; c = c.parentElement; }} return null; }}
          querySelectorAll(sel) {{
            const out = [];
            const walk = node => {{ for (const ch of node.children) {{ if (ch.matches(sel)) out.push(ch); walk(ch); }} }};
            walk(this); return out;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement; }} return false; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth, bottom: this.clientHeight, width: this.clientWidth, height: this.clientHeight }}; }}
          focus() {{}}
        }}
        const byId = new Map();
        const miniViewport = new FakeEl('div', 'miniGraphViewport');
        const miniScroll = new FakeEl('div');
        const miniSvg = new FakeEl('svg', 'orrery');
        const mailRail = new FakeEl('section', 'mailRail');
        const appearancePanel = new FakeEl('section', 'miniGraphAppearance');
        const resetBtn = new FakeEl('button'); resetBtn.classList.add('mini-appearance-reset'); appearancePanel.append(resetBtn);
        mailRail.append(new FakeEl('header'), miniViewport); miniViewport.append(miniScroll); miniScroll.append(miniSvg);
        for (const el of [miniViewport, miniSvg, mailRail, appearancePanel]) byId.set(el.id, el);
        const docListeners = new Map();
        const documentElement = new FakeEl('html');
        documentElement.dataset.colorTheme = 'dark';
        const document = {{
          documentElement,
          hidden: false, activeElement: null, head: new FakeEl('head'), body: new FakeEl('body'),
          getElementById: id => byId.get(id) || null,
          createElement: tag => {{
            const el = new FakeEl(tag);
            if (tag === 'canvas') el.getContext = () => ({{ font: '', measureText: t => ({{ width: String(t).length * 6 }}) }});
            return el;
          }},
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener: (t, fn) => {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent: ev => {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
        }};
        const storage = new Map();
        const localStorage = {{ getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)) }};
        let activeName = 'LocalLead';
        const currentAgents = [
          {{ name: 'LocalLead', running: true, act_state: 'work' }},
          {{ name: 'LocalHelper', parent_agent: 'LocalLead', running: true, act_state: 'wait' }},
        ];
        const window = {{
          innerWidth: 1280, innerHeight: 800, matchMedia: () => ({{ matches: false }}),
          addEventListener() {{}}, requestAnimationFrame: () => 1, cancelAnimationFrame() {{}},
          OC: {{
            agents: () => currentAgents,
            activeAgent: () => activeName,
            miniView: () => ({{ mode: 'orrery', depth: 2, mailLinks: 'keep' }}),
            lineageParent: new Map([['LocalHelper', 'LocalLead']]),
            lineageHue: new Map(),
            mailBacklog: () => [],
            graphPendingAgents: () => [],
            pendingAgentAction: () => '',
            decodeRingValues: () => null,
            providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
            providerLogoSrc: () => '',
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
        vm.runInContext(fs.readFileSync({json.dumps(str(FIXTURE))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(EFFECTS))}, 'utf8'), sandbox);
        sandbox.OrreryLineage = require({json.dumps(str(BRIDGE / "lineage_view.js"))});
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY))}, 'utf8'), sandbox);

        const PF = sandbox.window.OrreryPeerFixture;
        const readActiveDots = () => miniSvg.querySelectorAll('.mini-active-dot').map(d => ({{
          agent: d.closest('.mini-agent')?.dataset.agent,
          remote: d.closest('.mini-agent')?.dataset.remote || '0',
          fill: d.getAttribute('fill'),
        }}));
        const readSelectionRings = () => miniSvg.querySelectorAll('.mini-selection-ring').map(r => r.closest('.mini-agent')?.dataset.agent);

        // 1) Pre-multi-machine local Hierarchy mode (drawMiniAgent).
        PF.setEnabled(false);
        document.dispatchEvent(new sandbox.CustomEvent('oc:mini-view', {{ detail: {{ mode: 'orrery', depth: 2, mailLinks: 'keep' }} }}));
        const preLocalFirst = {{ dots: readActiveDots(), rings: readSelectionRings() }};
        activeName = 'LocalHelper';
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: activeName }} }}));
        const preLocalSecond = {{ dots: readActiveDots(), rings: readSelectionRings() }};

        // 2) Multi-machine Hierarchy mode (drawPeerMiniAgent): local active AND remote Name@machine active.
        PF.setEnabled(true);
        PF.setLiveSnapshot({{
          configured: true, synthetic: false,
          machines: [
            {{ id: 'm-a', mail_instance_id: 'm-a', name: 'host-a', slug: 'host-a', glyph: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'm-b', mail_instance_id: 'm-b', name: 'host-b', slug: 'host-b', glyph: '▲', tone_token: 'peer-a', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-a', agent_id: '1', name: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'm-a', agent_id: '2', name: 'LocalHelper', parent_agent: 'LocalLead', isLocal: true, shareable: true, running: true, act_state: 'wait' }},
            {{ mail_instance_id: 'm-b', agent_id: '3', name: 'RemotePeer', isLocal: false, shareable: true, running: true, act_state: 'work' }},
          ],
          messages: [],
        }});
        document.dispatchEvent(new sandbox.CustomEvent('oc:peer-preview-changed'));
        document.dispatchEvent(new sandbox.CustomEvent('oc:peer-preview-data'));
        activeName = 'LocalLead';
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: activeName }} }}));
        const peerLocalActive = {{ peerSvg: miniSvg.classList.contains('peer-preview-graph'), dots: readActiveDots(), rings: readSelectionRings() }};

        activeName = 'RemotePeer@host-b';
        document.dispatchEvent(new sandbox.CustomEvent('oc:stage-agent', {{ detail: {{ name: activeName }} }}));
        const peerRemoteActive = {{ peerSvg: miniSvg.classList.contains('peer-preview-graph'), dots: readActiveDots(), rings: readSelectionRings() }};

        console.log(JSON.stringify({{ preLocalFirst, preLocalSecond, peerLocalActive, peerRemoteActive }}));
    """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["preLocalFirst"] == {"dots": [{"agent": "LocalLead", "remote": "0", "fill": "#ffffff"}], "rings": ["LocalLead"]}
    assert data["preLocalSecond"] == {"dots": [{"agent": "LocalHelper", "remote": "0", "fill": "#ffffff"}], "rings": ["LocalHelper"]}
    assert data["peerLocalActive"] == {"peerSvg": True, "dots": [{"agent": "LocalLead", "remote": "0", "fill": "#ffffff"}], "rings": ["LocalLead"]}
    assert data["peerRemoteActive"] == {"peerSvg": True, "dots": [{"agent": "RemotePeer", "remote": "1", "fill": "#ffffff"}], "rings": ["RemotePeer"]}


def test_cloud_pill_monochrome_emoji_uses_machine_color(tmp_path):
    if not NODE:
        pytest.skip("node is not installed")
    script = f"""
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
            if (k.startsWith('data-')) {{
              const prop = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
              this.dataset[prop] = String(v);
            }}
          }}
          getAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }}
          hasAttribute(k) {{ return Object.prototype.hasOwnProperty.call(this.attrs, k); }}
          removeAttribute(k) {{ delete this.attrs[k]; }}
          toggleAttribute(k, on) {{ if (on) this.attrs[k] = ''; else delete this.attrs[k]; }}
          getScreenCTM() {{ return null; }}
          appendChild(c) {{ c.parentElement = this; this.children.push(c); return c; }}
          append(...items) {{ items.forEach(c => this.appendChild(c)); }}
          prepend(...items) {{ items.slice().reverse().forEach(c => {{ c.parentElement = this; this.children.unshift(c); }}); }}
          replaceChildren(...items) {{ this.children = []; this.append(...items); }}
          addEventListener() {{}}
          insertAdjacentHTML() {{}}
          remove() {{}}
          contains(other) {{ let c = other; while (c) {{ if (c === this) return true; c = c.parentElement; }} return false; }}
          getBoundingClientRect() {{ return {{ left: 0, top: 0, right: this.clientWidth || 360, bottom: this.clientHeight || 220, width: this.clientWidth || 360, height: this.clientHeight || 220 }}; }}
          getContext() {{ return {{ font: '', measureText: s => ({{ width: String(s || '').length * 6 }}) }}; }}
          matches() {{ return false; }}
          closest(sel) {{
            const cls = sel.startsWith('.') ? sel.slice(1) : sel;
            let cur = this;
            while (cur) {{
              if (cur.classList && cur.classList.contains(cls)) return cur;
              cur = cur.parentElement;
            }}
            return null;
          }}
          querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
          querySelectorAll(sel) {{
            const parts = sel.split(',').map(s => s.trim());
            const out = [];
            const walk = n => {{
              for (const c of n.children || []) {{
                for (const p of parts) {{
                  const cls = p.startsWith('.') ? p.slice(1) : p;
                  if (c.classList && c.classList.contains(cls)) {{ out.push(c); break; }}
                }}
                walk(c);
              }}
            }};
            walk(this);
            return out;
          }}
        }}
        const miniSvg = new FakeEl('svg');
        const miniViewport = new FakeEl('div');
        miniViewport.clientWidth = 360;
        miniViewport.clientHeight = 220;
        const miniScroll = new FakeEl('div');
        miniScroll.classList.add('mini-graph-scroll');
        miniScroll.clientWidth = 360;
        miniScroll.clientHeight = 220;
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
          getElementById: id => ({{ orrery: miniSvg, miniGraphViewport: miniViewport, miniGraphScroll: miniScroll, miniGraphAppearance: appearancePanel }}[id] || null),
          createElement: tag => new FakeEl(tag),
          createElementNS: (_ns, tag) => new FakeEl(tag),
          querySelector: () => null,
          addEventListener: (t, fn) => {{ if (!docListeners.has(t)) docListeners.set(t, []); docListeners.get(t).push(fn); }},
          dispatchEvent: ev => {{ for (const fn of (docListeners.get(ev.type) || []).slice()) fn(ev); }},
        }};
        const storage = new Map();
        const localStorage = {{ getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, String(v)) }};
        const currentAgents = [
          {{ name: 'LeadOne', running: true, act_state: 'work' }},
        ];
        const window = {{
          innerWidth: 1280, innerHeight: 800, matchMedia: () => ({{ matches: false }}),
          addEventListener() {{}}, requestAnimationFrame: () => 1, cancelAnimationFrame() {{}},
          OC: {{
            agents: () => currentAgents,
            activeAgent: () => '',
            miniView: () => ({{ mode: 'network', depth: 2, mailLinks: 'keep' }}),
            lineageParent: new Map(),
            lineageHue: new Map(),
            mailBacklog: () => [],
            graphPendingAgents: () => [],
            pendingAgentAction: () => '',
            decodeRingValues: () => null,
            providerPresentation: () => ({{ provider: null, text: 'Claude', compactText: 'CL', local: false }}),
            providerLogoSrc: () => '',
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
        vm.runInContext(fs.readFileSync({json.dumps(str(FIXTURE))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(EFFECTS))}, 'utf8'), sandbox);
        vm.runInContext(fs.readFileSync({json.dumps(str(ORRERY))}, 'utf8'), sandbox);

        const PF = sandbox.window.OrreryPeerFixture;
        PF.setEnabled(true);
        PF.setLiveSnapshot({{
          configured: true, synthetic: false,
          machines: [
            {{ id: 'm-loc', mail_instance_id: 'm-loc', name: 'local-node', slug: 'local-node', glyph_id: 'emoji', emoji: '◆', tone_token: 'local', isLocal: true, shareable: true }},
            {{ id: 'm-custom', mail_instance_id: 'm-custom', name: 'peer-node', slug: 'peer-node', glyph_id: 'emoji', emoji: '★', tone_token: 'peer-a', color: '#45b7d1', isLocal: false, shareable: true }},
          ],
          agents: [
            {{ mail_instance_id: 'm-loc', agent_id: '1', name: 'LeadOne', isLocal: true, shareable: true, running: true, act_state: 'work' }},
            {{ mail_instance_id: 'm-custom', agent_id: '2', name: 'PeerTwo', isLocal: false, shareable: true, running: true, act_state: 'wait' }},
          ],
          messages: [],
        }});

        const styles = ['soft-hull', 'dashed-contour', 'orbit-ring', 'tinted-band'];
        const byStyle = {{}};
        for (const st of styles) {{
          PF.setPreference('cloudStyle', st);
          document.dispatchEvent(new sandbox.CustomEvent('oc:peer-preview-changed'));
          byStyle[st] = miniSvg.querySelectorAll('.peer-cloud-label').map(lbl => {{
            const e = lbl.querySelector('.peer-cloud-label-emoji');
            return {{
              machineId: lbl.dataset.machineId,
              text: e && e.textContent,
              fillAttr: e && e.getAttribute('fill'),
              styleFill: e && e.style.getPropertyValue('fill'),
            }};
          }});
        }}
        console.log(JSON.stringify(byStyle));
    """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    by_style = json.loads(res.stdout)
    for style_name, labels in by_style.items():
        by_id = {row["machineId"]: row for row in labels}
        assert by_id["m-loc"]["text"] == "◆", (style_name, by_id)
        assert by_id["m-loc"]["fillAttr"] == "#f2b65a", (style_name, by_id)
        assert by_id["m-custom"]["text"] == "★", (style_name, by_id)
        assert by_id["m-custom"]["fillAttr"] == "#45b7d1", (style_name, by_id)
        assert by_id["m-custom"]["styleFill"] == "#45b7d1", (style_name, by_id)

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
    probe_html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>{orrery_css}</style>
<style>{style_blocks}</style>
<style>{light_css}</style>
</head><body>
<svg class="miniorrery peer-preview-graph" viewBox="0 0 300 200">
  <g id="softDefault" class="peer-cloud-label peer-cloud-label--soft-hull peer-tone-local">
    <rect class="peer-cloud-label-pill" x="10" y="10" width="60" height="20" rx="10" ry="10"></rect>
    <text class="peer-cloud-label-glyph peer-cloud-label-emoji" x="20" y="20" fill="#f2b65a">◆</text>
  </g>
  <g id="dashedDefault" class="peer-cloud-label peer-cloud-label--dashed-contour peer-tone-local">
    <rect class="peer-cloud-label-pill" x="10" y="40" width="60" height="20" rx="10" ry="10"></rect>
    <text class="peer-cloud-label-glyph peer-cloud-label-emoji" x="20" y="50" fill="#f2b65a">◆</text>
  </g>
  <g id="dashedCustom" class="peer-cloud-label peer-cloud-label--dashed-contour peer-tone-peer-a" style="--cloud-ink:#45b7d1;--peer-cloud-ink-rgb:69 183 209;">
    <rect class="peer-cloud-label-pill" x="10" y="70" width="60" height="20" rx="10" ry="10"></rect>
    <text class="peer-cloud-label-glyph peer-cloud-label-emoji" x="20" y="80" fill="#45b7d1">★</text>
  </g>
</svg>
<script>
const sample = () => ['softDefault', 'dashedDefault', 'dashedCustom'].reduce((acc, id) => {{
  acc[id] = getComputedStyle(document.querySelector('#' + id + ' .peer-cloud-label-emoji')).fill;
  return acc;
}}, {{}});
document.documentElement.dataset.colorTheme = 'dark';
const dark = sample();
document.documentElement.dataset.colorTheme = 'light';
const light = sample();
document.body.setAttribute('data-css-out', JSON.stringify({{ dark, light }}));
</script>
</body></html>"""
    probe_file = tmp_path / "cloud_emoji_probe.html"
    probe_file.write_text(probe_html, encoding="utf-8")
    user_data = tmp_path / "chrome-cloud-emoji"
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
    import re as _re
    m = _re.search(r'data-css-out="([^"]+)"', chrome_res.stdout)
    assert m, chrome_res.stdout
    css_out = json.loads(_html.unescape(m.group(1)))
    assert css_out["dark"]["softDefault"] == "rgb(248, 202, 122)"
    assert css_out["dark"]["dashedDefault"] == "rgb(248, 202, 122)"
    assert css_out["dark"]["dashedCustom"] == "rgb(69, 183, 209)"
    assert css_out["light"]["softDefault"] != "rgb(0, 0, 0)"
    assert css_out["light"]["dashedDefault"] == css_out["light"]["softDefault"]
    assert css_out["light"]["dashedCustom"] == "rgb(69, 183, 209)"
