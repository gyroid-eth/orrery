"""Telemetry mini graph keeps each agent's <g> and portrait <image> across redraws.

The node group used to be rebuilt whenever any visible value changed, including
the edge message count and the machine's directory sync stamp, which made every
portrait blink. This drives the real cockpit with a small telemetry stub.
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
    defaults: { NSIZE: 13, L: 110, LWMUL: 1 },
    createDefs(svg) { svg.appendChild(el('defs')); },
    mergePeerSnapshot(_nodes, _edges, _spawn, snap) {
      const nodes = (snap.agents || []).map(agent => ({
        name: nameOf(agent),
        displayName: agent.name,
        running: agent.running !== false,
        actState: agent.act_state || 'wait',
        // Remote nodes get their context from the snapshot after the merge.
        ...(agent.isLocal ? {ctxUsed: Number(agent.ctx_used)} : {}),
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
      [...svg.querySelectorAll('.node,.edge,.edge-hit,.edge-count')].forEach(node => node.remove());
      const out = { node: new Map(), edge: [], badge: [] };
      for (const edge of edges) {
        const line = el('line', { class: 'edge' });
        line.setAttribute('stroke-width', String(1 + Math.min(6, Number(edge.count) || 1)));
        svg.appendChild(line);
        out.edge.push({ ln: line, s: edge.source, t: edge.target });
        const badge = el('text', { class: 'edge-count' });
        badge.textContent = String(edge.count || 0);
        svg.appendChild(badge);
        out.badge.push({ tx: badge, s: edge.source, t: edge.target });
      }
      for (const [name, g] of gmap) {
        const grp = options.render(name, g);
        svg.appendChild(grp);
        out.node.set(name, { grp });
      }
      return out;
    },
    step() { return 0.05; },
    separateNodes() { return 0; },
    paint(gmap, gEls) {
      for (const edge of gEls.edge) {
        const a = gmap.get(edge.s), b = gmap.get(edge.t);
        if (!a || !b) continue;
        edge.ln.setAttribute('x1', a.x); edge.ln.setAttribute('y1', a.y);
        edge.ln.setAttribute('x2', b.x); edge.ln.setAttribute('y2', b.y);
      }
      for (const badge of gEls.badge) {
        const a = gmap.get(badge.s), b = gmap.get(badge.t);
        if (!a || !b) continue;
        badge.tx.setAttribute('x', String((a.x + b.x) / 2));
        badge.tx.setAttribute('y', String((a.y + b.y) / 2));
      }
      for (const [name, entry] of gEls.node) {
        const g = gmap.get(name);
        if (g) entry.grp.setAttribute('transform', `translate(${g.x} ${g.y})`);
      }
    },
    fit() { return { k: 1, vx: 0, vy: 0 }; },
    summarizeAgentCounts() {
      return { multiMachine: true, totalWorking: 1, totalWaiting: 0, groups: [] };
    },
  };
  window.OrreryNetworkNode = {
    render(name, g) {
      const grp = el('g', { class: 'node' + (g.running ? ' run' : '') });
      if (g.actState) grp.classList.add('act-' + g.actState);
      grp.appendChild(el('circle', { class: 'ring', r: '13' }));
      if (Number.isFinite(g.ctxUsed)) {
        grp.appendChild(el('circle', {
          class: 'ctx-arc', r: '18', 'data-remaining': String(100 - Math.round(g.ctxUsed)),
        }));
      }
      grp.appendChild(el('image', {
        class: 'pimg', x: '-13', y: '-13', width: '26', height: '26', href: g.avatar || '',
      }));
      const text = el('text', { y: '29', 'text-anchor': 'middle' });
      text.textContent = name;
      grp.appendChild(text);
      return grp;
    },
  };
  localStorage.setItem('oc-mini-view', 'telemetry');
})();
"""


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_telemetry_mini_keeps_groups_and_portraits_across_visible_changes(tmp_path, monkeypatch):
    from aiohttp import web

    png = _tiny_png((80, 175, 225, 255))

    async def serve_portrait(_request):
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})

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
                 "isLocal": False, "shareable": True, "running": True, "act_state": "wait",
                 "ctx_used": 84, "ctx_window": 200000},
            ],
            "messages": [],
        }

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=snapshot,
        network_core_js=TELEMETRY_STUB,
        relay_portrait_fn=serve_portrait,
        local_portrait_fn=serve_portrait,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-mini-node-identity-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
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
              const ids = {};
              const mark = () => {
                for (const grp of svg.querySelectorAll('.node[data-agent]')) {
                  const name = grp.dataset.agent;
                  const img = grp.querySelector('image');
                  if (!ids[name]) {
                    ids[name] = { node: 'n:' + name, img: 'i:' + name };
                    grp.__testNode = ids[name].node;
                    if (img) img.__testImage = ids[name].img;
                    continue;
                  }
                  if (img && !img.__testImage) img.__testImage = ids[name].img;
                }
              };
              const same = () => {
                let ok = true;
                for (const grp of svg.querySelectorAll('.node[data-agent]')) {
                  const name = grp.dataset.agent;
                  if (grp.__testNode !== ids[name]?.node) ok = false;
                  const img = grp.querySelector('image');
                  if (img && img.__testImage !== ids[name]?.img) ok = false;
                }
                return ok;
              };
              const apply = async () => {
                const changed = window.OrreryPeerFixture.setLiveSnapshot(snap);
                await settle();
                mark();
                return changed;
              };

              let snap = window.OrreryPeerFixture.visibleSnapshot();
              let agents = window.OC.agents().map(agent => ({ ...agent }));
              window.OC.setMiniView('telemetry');
              for (let i = 0; i < 40 && !node('LocalLead'); i++) await settle();
              mark();
              const initial = same();
              const setAgents = async () => {
                document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
                await settle();
                mark();
              };
              const lead = () => agents.find(a => a.name === 'LocalLead');

              lead().act_state = 'wait';
              await setAgents();
              const stateSame = same();
              const statePainted = node('LocalLead').classList.contains('act-wait');

              lead().act_state = 'work';
              lead().ctx_used = 70;
              await setAgents();
              const ctxSame = same();
              const remaining = name => node(name).querySelector('.ctx-arc')?.dataset.remaining ?? null;
              const ctxPainted = remaining('LocalLead');
              const remote = remaining('RemoteWorker');
              lead().ctx_used = null;
              await setAgents();
              const unknown = remaining('LocalLead');
              lead().ctx_used = 0;
              await setAgents();
              const zero = remaining('LocalLead');

              window.__edgeCount = 2;
              window.OC.setMiniView('telemetry');
              await settle();
              mark();
              const edgeSame = same();
              const edgePainted = svg.querySelector('.edge-count')?.textContent || '';

              snap.machines.find(m => !m.isLocal).connection.directory_synced_at = 2000;
              await apply();
              const syncedSame = same();

              const extra = { mail_instance_id: 'inst-a', agent_id: '9', name: 'WorkerB',
                isLocal: true, shareable: true, running: true, act_state: 'wait',
                ctx_used: 10, ctx_window: 100 };
              agents.push(extra);
              snap.agents.push({ ...extra });
              await setAgents();
              await apply();
              const added = Boolean(node('WorkerB')) && same();

              agents = agents.filter(a => a.name !== 'WorkerB');
              snap.agents = snap.agents.filter(a => a.name !== 'WorkerB');
              await setAgents();
              await apply();
              const removed = !node('WorkerB') && same();

              return {
                initial, stateSame, statePainted, ctxSame, ctxPainted, remote, unknown, zero,
                edgeSame, edgePainted, syncedSame, added, removed,
                remaining: [...svg.querySelectorAll('.node[data-agent]')].map(n => n.dataset.agent).sort(),
              };
            })()"""
        )

        assert result["initial"] is True
        assert result["stateSame"] is True, result
        assert result["statePainted"] is True, result
        assert result["ctxSame"] is True, result
        assert result["ctxPainted"] == "30", result
        assert (result["remote"], result["unknown"], result["zero"]) == ("16", None, "100")
        assert result["edgeSame"] is True, result
        assert result["edgePainted"] == "2", result
        assert result["syncedSame"] is True, result
        assert result["added"] is True, result
        assert result["removed"] is True, result
        assert result["remaining"] == ["LocalLead", "RemoteWorker", "WorkerA"], result
