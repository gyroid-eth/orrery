"""The telemetry mini graph must not unmount the node groups it keeps.

A redraw used to lift the kept <g> elements out of the SVG, clear the SVG and
append them again, so every MutationObserver removal fired for every node even
when nothing had changed, and the working ring restarted each time.  This drives
the real cockpit in Chromium with a small core/node stub and counts childList
removals of the node groups while state, context, edge counts and the machine
directory sync stamp change.
"""
from __future__ import annotations

import contextlib
import shutil
import tempfile
import time

import pytest

from test_cockpit_portrait_fallback_and_crew_counts import (
    CHROMIUM,
    _launch_chromium,
    _start_cockpit_servers,
    _stop_cockpit_servers,
    _tiny_png,
)

TELEMETRY_STUB = r"""
(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    return node;
  };
  const nameOf = agent => agent && agent.isLocal === false
    ? agent.name + '@' + ((agent.machine && (agent.machine.slug || agent.machine.name)) || 'peer')
    : (agent && agent.name);
  window.OrreryNetworkCore = {
    defaults: { NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 },
    parameters: [],
    createDefs(svg) { svg.appendChild(el('defs')); },
    mergePeerSnapshot(_nodes, _edges, _spawn, snap) {
      const nodes = (snap.agents || []).map(agent => ({
        name: nameOf(agent),
        displayName: agent.name,
        running: agent.running !== false,
        actState: agent.act_state || 'wait',
        ctxUsed: Number.isFinite(Number(agent.ctx_used)) ? Number(agent.ctx_used) : undefined,
        machineId: agent.machine_id,
        isRemote: agent.isLocal === false,
        party_key: agent.party_key,
        _machine: agent.machine || null,
        _agent: agent,
        avatar: '',
      }));
      const edgeCount = Number(window.__edgeCount) || 0;
      const locals = nodes.filter(node => !node.isRemote);
      const edges = edgeCount > 0 && locals.length > 1
        ? [{ source: locals[0].name, target: locals[1].name, count: edgeCount }]
        : [];
      return { active: true, nodes, edges, spawn: [] };
    },
    buildElements(svg, gmap, edges, _spawn, options) {
      // Mirrors network_core.js: drop the old layer, append links first, then
      // the nodes, re-append running nodes, and lift the marked labels.
      [...svg.querySelectorAll('.edge,.edge-hit,.edge-count,.node,.node-labels-layer')]
        .forEach(node => node.remove());
      const out = { node: new Map(), edge: [], badge: [] };
      for (const edge of edges) {
        const hit = el('line', { class: 'edge-hit' });
        hit.dataset.s = edge.source; hit.dataset.t = edge.target;
        svg.appendChild(hit);
        const line = el('line', { class: 'edge' });
        line.setAttribute('stroke-width', String(1 + Math.min(6, Number(edge.count) || 1)));
        svg.appendChild(line);
        out.edge.push({ ln: line, hit, s: edge.source, t: edge.target });
        const badge = el('text', { class: 'edge-count' });
        badge.textContent = String(edge.count || 0);
        svg.appendChild(badge);
        out.badge.push({ tx: badge, s: edge.source, t: edge.target });
      }
      const running = [];
      for (const [name, g] of gmap) {
        const grp = options.render(name, g);
        if (g.running !== false) running.push(grp);
        svg.appendChild(grp);
        out.node.set(name, { grp });
      }
      running.forEach(grp => svg.appendChild(grp));
      const pending = el('g', { class: 'node-labels-layer' });
      let layer = null;
      for (const [name, entry] of out.node) {
        const lifted = [...entry.grp.children]
          .filter(child => child.__orreryName || child.__orreryNote);
        if (!lifted.length) continue;
        const box = el('g', { class: entry.grp.getAttribute('class') || 'node' });
        box.setAttribute('data-label-for', name);
        for (const child of lifted) box.appendChild(child);
        entry.grp.__orreryLabelsDetached = true;
        entry.lbl = box;
        if (!layer) { layer = pending; svg.appendChild(layer); }
        layer.appendChild(box);
      }
      out.labelLayer = layer;
      return out;
    },
    step() { return 0; },
    separateNodes() { return 0; },
    paint(gmap, gEls) {
      for (const edge of gEls.edge) {
        const a = gmap.get(edge.s), b = gmap.get(edge.t);
        if (!a || !b) continue;
        for (const line of [edge.ln, edge.hit]) {
          line.setAttribute('x1', a.x); line.setAttribute('y1', a.y);
          line.setAttribute('x2', b.x); line.setAttribute('y2', b.y);
        }
      }
      for (const badge of gEls.badge) {
        const a = gmap.get(badge.s), b = gmap.get(badge.t);
        if (!a || !b) continue;
        badge.tx.setAttribute('x', String((a.x + b.x) / 2));
        badge.tx.setAttribute('y', String((a.y + b.y) / 2));
      }
      for (const [name, entry] of gEls.node) {
        const g = gmap.get(name);
        if (!g) continue;
        const transform = `translate(${g.x} ${g.y})`;
        entry.grp.setAttribute('transform', transform);
        if (entry.lbl) entry.lbl.setAttribute('transform', transform);
      }
    },
    fit() { return { k: 1, vx: 0, vy: 0 }; },
    summarizeAgentCounts() {
      return { multiMachine: true, totalWorking: 2, totalWaiting: 1, groups: [] };
    },
  };
  window.OrreryNetworkNode = {
    render(name, g) {
      const grp = el('g', {
        class: 'node' + (g.running !== false ? ' run' : '') + (g.actState ? ' act-' + g.actState : ''),
      });
      grp.appendChild(el('circle', { class: 'node-halo', r: '21' }));
      grp.appendChild(el('circle', { class: 'ring', r: '13' }));
      if (Number.isFinite(g.ctxUsed)) {
        grp.appendChild(el('circle', {
          class: 'ctx-arc', r: '18', 'data-remaining': String(100 - Math.round(g.ctxUsed)),
        }));
      }
      grp.appendChild(el('circle', { class: 'motion-ring', r: '20', pathLength: '100' }));
      grp.appendChild(el('image', {
        class: 'pimg', x: '-13', y: '-13', width: '26', height: '26', href: g.avatar || '',
      }));
      const text = el('text', { y: '29', 'text-anchor': 'middle' });
      text.textContent = name;
      text.__orreryName = true;
      grp.appendChild(text);
      return grp;
    },
  };
  localStorage.setItem('oc-mini-view', 'telemetry');
})();
"""

TELEMETRY_RING_CSS = """
.miniorrery.telemetry-physics .node.act-work .motion-ring {
  fill: none;
  stroke: #f2b65a;
  stroke-dasharray: 30 70;
  animation: motion-spin 1.5s linear infinite;
}
@keyframes motion-spin { to { transform: rotate(360deg); } }
"""


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_telemetry_nodes_show_act_disp(tmp_path, monkeypatch):
    base = {"running": True, "act_state": "wait", "program": "codex-cli", "provider": "openai"}
    agents = [{**base, "name": "UnreadFixture", "act_disp": "work"},
              {**base, "name": "RestingFixture", "act_disp": "wait"}, {**base, "name": "OlderFixture"}]
    t, loop_holder = _start_cockpit_servers(
        tmp_path, monkeypatch, local_agents_fn=lambda: agents,
        peer_snapshot_fn=lambda: (200, {"configured": False, "machines": [], "agents": [], "messages": []}),
        network_core_js=TELEMETRY_STUB, network_graph_css=TELEMETRY_RING_CSS)
    user_dir = tempfile.mkdtemp(prefix="orrery-mini-shown-state-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{loop_holder['backend_port']}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline and cdp.eval("document.querySelectorAll('#orrery .node[data-agent]').length") != 3:
            time.sleep(0.1)
        assert cdp.eval("Object.fromEntries([...document.querySelectorAll('#orrery .node[data-agent]')]"
                        ".map(node=>[node.dataset.agent,node.classList.contains('act-work')]))") == {
            "UnreadFixture": True, "RestingFixture": False, "OlderFixture": False}


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_telemetry_redraws_never_unmount_kept_nodes(tmp_path, monkeypatch):
    from aiohttp import web

    png = _tiny_png((80, 175, 225, 255))

    async def serve_portrait(_request):
        return web.Response(body=png, content_type="image/png",
                            headers={"Cache-Control": "no-store"})

    local_agents = [
        {"name": "LocalLead", "running": True, "act_state": "work", "ctx_used": 20,
         "ctx_window": 100, "program": "codex-cli", "provider": "openai"},
        {"name": "WorkerA", "running": True, "act_state": "work", "ctx_used": 40,
         "ctx_window": 100, "program": "codex-cli", "provider": "openai"},
    ]

    def snapshot():
        return 200, {
            "configured": True,
            "synthetic": False,
            "machines": [
                {"id": "inst-a", "mail_instance_id": "inst-a", "name": "LocalBox",
                 "slug": "local-box", "glyph": "\u25C6", "color": "#f2b65a",
                 "tone_token": "local", "isLocal": True, "shareable": True},
                {"id": "inst-b", "mail_instance_id": "inst-b", "name": "PeerBox",
                 "slug": "peer-box", "peer_label": "peer-box", "glyph": "\u25B2",
                 "color": "#68b6d6", "tone_token": "peer-a", "isLocal": False,
                 "shareable": True,
                 "connection": {"state": "connected", "directory_synced_at": 1000}},
            ],
            "agents": [
                {"mail_instance_id": "inst-a", "agent_id": "1", "name": "LocalLead",
                 "isLocal": True, "shareable": True, "running": True,
                 "act_state": "work", "ctx_used": 20, "ctx_window": 100},
                {"mail_instance_id": "inst-a", "agent_id": "2", "name": "WorkerA",
                 "isLocal": True, "shareable": True, "running": True,
                 "act_state": "work", "ctx_used": 40, "ctx_window": 100},
                {"mail_instance_id": "inst-b", "agent_id": "3", "name": "RemoteWorker",
                 "isLocal": False, "shareable": True, "running": True, "act_state": "wait"},
            ],
            "messages": [],
        }

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=snapshot,
        network_core_js=TELEMETRY_STUB,
        network_graph_css=TELEMETRY_RING_CSS,
        relay_portrait_fn=serve_portrait,
        local_portrait_fn=serve_portrait,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-mini-mounted-nodes-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        # The cockpit pauses its animations while the window is unfocused;
        # a headless page has no focus unless it is emulated.
        cdp.call("Emulation.setFocusEmulationEnabled", enabled=True)
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            ready = cdp.eval(
                "Boolean(window.OC && window.OrreryPeerFixture?.isEnabled?.()"
                " && document.querySelector('#orrery .node[data-agent=\"RemoteWorker\"]'))"
            )
            if ready:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Cockpit did not render remote telemetry nodes")

        result = cdp.eval(
            r"""(async () => {
              const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const svg = document.getElementById('orrery');
              const node = name => svg.querySelector('.node[data-agent="' + name + '"]');
              window.OC.setMiniView('telemetry');
              for (let i = 0; i < 50 && !(node('LocalLead') && node('WorkerA') && node('RemoteWorker')); i++) {
                await settle();
              }
              if (!node('LocalLead') || !node('WorkerA') || !node('RemoteWorker')) {
                return { error: 'missing nodes',
                  names: [...svg.querySelectorAll('.node[data-agent]')].map(n => n.dataset.agent) };
              }
              const center = el => {
                const { x, y, width, height } = el.getBoundingClientRect();
                return [x + width / 2, y + height / 2];
              };
              const leadSprite = () => {
                const placeholder = node('LocalLead')?.querySelector('.motion-ring[data-composited-motion]');
                if (!placeholder) return null;
                const [x, y] = center(placeholder);
                // The image is mounted outside the SVG. Match it to the lead by its center.
                return [...document.querySelectorAll('.telemetry-ring-sprite[src]:not([hidden])')]
                  .find(sprite => {
                    const [cx, cy] = center(sprite);
                    return sprite.complete && sprite.naturalWidth > 0 && Math.hypot(cx - x, cy - y) < 0.5;
                  });
              };
              let ring, animation;
              for (let i = 0; i < 50; i++) {
                ring = leadSprite();
                animation = ring?.getAnimations().find(a => a.animationName === 'motion-spin'
                  && a.playState === 'running' && a.currentTime !== null);
                if (animation) break;
                await settle();
              }
              if (!animation) return { error: 'no composited working-ring animation',
                cls: node('LocalLead').getAttribute('class') };

              const kept = new Map();
              for (const grp of svg.querySelectorAll('.node[data-agent]')) {
                kept.set(grp.dataset.agent, grp);
              }
              const keptNames = [...kept.keys()];

              const removed = [];
              let mutations = 0;
              const observer = new MutationObserver(records => {
                for (const record of records) {
                  mutations++;
                  for (const dropped of record.removedNodes) {
                    if (dropped.nodeType !== 1) continue;
                    const groups = [];
                    if (dropped.matches?.('.node')) groups.push(dropped);
                    if (dropped.querySelectorAll) groups.push(...dropped.querySelectorAll('.node'));
                    for (const grp of groups) removed.push(grp.dataset.agent || '');
                  }
                }
              });
              observer.observe(svg, { childList: true, subtree: true });

              const times = [];
              const sample = () => {
                times.push(Number(animation.currentTime));
                return animation.currentTime;
              };
              sample();

              let agents = window.OC.agents().map(agent => ({ ...agent }));
              const worker = () => agents.find(agent => agent.name === 'WorkerA');
              const dispatch = async () => {
                document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
                await settle();
              };
              const snap = window.OrreryPeerFixture.visibleSnapshot();

              for (let i = 0; i < 5; i++) {
                agents.find(a => a.name === 'LocalLead').ctx_used = 30 + i * 8;
                worker().ctx_used = 45 + i * 5;
                worker().act_state = i % 2 ? 'work' : 'wait';
                await dispatch();
                await new Promise(r => setTimeout(r, 130));
                sample();
                snap.machines.find(m => !m.isLocal).connection.directory_synced_at = 2000 + i;
                window.OrreryPeerFixture.setLiveSnapshot(snap);
                await settle();
              }

              window.__edgeCount = 2;
              await dispatch();
              const edgePainted = svg.querySelector('.edge-count')?.textContent || '';
              const edgeCount = svg.querySelectorAll('.edge').length;

              agents.push({ mail_instance_id: 'inst-a', agent_id: '9', name: 'WorkerB',
                isLocal: true, shareable: true, running: true, act_state: 'wait',
                ctx_used: 10, ctx_window: 100 });
              snap.agents.push({ mail_instance_id: 'inst-a', agent_id: '9', name: 'WorkerB',
                isLocal: true, shareable: true, running: true, act_state: 'wait',
                ctx_used: 10, ctx_window: 100 });
              window.OrreryPeerFixture.setLiveSnapshot(snap);
              await dispatch();
              const added = Boolean(node('WorkerB'));

              agents = agents.filter(agent => agent.name !== 'WorkerB');
              snap.agents = snap.agents.filter(agent => agent.name !== 'WorkerB');
              window.OrreryPeerFixture.setLiveSnapshot(snap);
              await dispatch();
              const removedWorkerB = !node('WorkerB');

              window.__edgeCount = 0;
              await dispatch();
              const edgesGone = svg.querySelectorAll('.edge').length === 0
                && !svg.querySelector('.edge-count');

              const stillMounted = keptNames.filter(name => {
                const grp = kept.get(name);
                return !grp.isConnected || !svg.contains(grp);
              });
              const animationAlive = leadSprite() === ring
                && ring.getAnimations().includes(animation);
              const monotonic = times.every((value, index) => index === 0 || value > times[index - 1]);

              const noopBefore = mutations;
              await dispatch();
              const noopMutations = mutations - noopBefore;

              const order = [...svg.children];
              const lastNode = order.reduce(
                (last, el, index) => el.classList?.contains('node') ? index : last, -1);
              const labelIndex = order.findIndex(el => el.classList?.contains('node-labels-layer'));
              const underNodes = order.every((el, index) =>
                index > lastNode || !(el.classList?.contains('edge')
                  || el.classList?.contains('edge-hit') || el.classList?.contains('edge-count')));
              const labelsAbove = labelIndex === -1 || labelIndex > lastNode;

              observer.disconnect();
              const angle = () => {
                const transform = new DOMMatrixReadOnly(getComputedStyle(ring).transform);
                return Math.atan2(transform.b, transform.a) * 180 / Math.PI;
              };
              animation.pause();
              await animation.ready;
              const duration = animation.effect.getTiming().duration;
              animation.currentTime = duration + 4.25 * (duration / 100);
              const before = angle();
              const speed = document.getElementById('miniAppearance-workingRingSpeed');
              // The default is 48%; double it so one turn takes half as long.
              speed.value = 96;
              speed.dispatchEvent(new Event('input', { bubbles: true }));
              const after = angle();
              const newDuration = animation.effect.getTiming().duration;

              return {
                error: null,
                removedKept: removed.filter(name => keptNames.includes(name)),
                removedAll: removed,
                stillMounted,
                animationAlive,
                times,
                monotonic,
                edgePainted,
                edgeCount,
                added,
                removedWorkerB,
                edgesGone,
                noopMutations,
                underNodes,
                labelsAbove,
                duration, newDuration, before, after,
                names: [...svg.querySelectorAll('.node[data-agent]')].map(n => n.dataset.agent).sort(),
              };
            })()"""
        )

        assert result["error"] is None, result
        assert result["removedKept"] == [], result
        assert result["stillMounted"] == [], result
        assert result["animationAlive"] is True, result
        assert result["monotonic"] is True, result
        assert result["edgePainted"] == "2", result
        assert result["edgeCount"] == 1, result
        assert result["added"] is True, result
        assert result["removedWorkerB"] is True, result
        assert result["edgesGone"] is True, result
        assert result["noopMutations"] == 0, result
        assert result["underNodes"] is True, result
        assert result["labelsAbove"] is True, result
        assert result["duration"] == pytest.approx(150_000 / .48, rel=1e-5)
        assert result["newDuration"] == pytest.approx(result["duration"] / 2, rel=1e-5)
        assert result["before"] == pytest.approx(90, abs=.1)
        assert result["after"] == pytest.approx(result["before"], abs=.1)
        assert result["names"] == ["LocalLead", "RemoteWorker", "WorkerA"], result
