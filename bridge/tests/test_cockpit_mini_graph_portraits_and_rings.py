"""The mini graph keeps a loaded portrait and draws no dark circle borders.

Two regressions met in the Cockpit Telemetry mini graph:

* network_node.js hides a portrait until its ``load`` event.  When a kept node
  was reconciled with a freshly rendered group, the merge copied that
  ``visibility: hidden`` style back onto the already loaded image.  Its href
  did not change, so no second load ever cleared it and the initials stayed.
* network_graph.css borders every ``.node circle``.  In the mini graph those
  borders landed on the decorative halo, the portrait shade and the invisible
  hit target, so dark rings appeared outside the medallion and above the
  coloured work/context arcs and edges.
"""
from __future__ import annotations

import json
import shutil
import contextlib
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

# The one rule from the shared stylesheet that is responsible here.  The real
# file is proxied from Telemetry, so this fixture carries the exact declaration
# the Cockpit receives and nothing else.
SHARED_GRAPH_CSS = """
:is(#net, .miniorrery.telemetry-physics) .node circle {
  stroke: var(--bg, #0b0d11);
  stroke-width: 1.5;
}
"""

NETWORK_CORE_JS = r"""
(function(root){
  root.OrreryNetworkCore = {
    defaults: { NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012 },
    parameters: [],
    createDefs(svg) {
      const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
      svg.appendChild(defs);
    },
    buildElements(svg, gmap, _edges, _spawn, options) {
      [...svg.querySelectorAll('.node')].forEach(node => node.remove());
      const els = { node: new Map(), edge: [], badge: [] };
      for (const [name, g] of gmap) {
        const grp = options.render(name, g);
        svg.appendChild(grp);
        els.node.set(name, { grp });
      }
      return els;
    },
    mergePeerSnapshot(_localNodes, edges, spawn, snap) {
      const nodes = (snap.agents || []).map(agent => ({
        name: agent.isLocal === false ? agent.name + '@peer-box' : agent.name,
        displayName: agent.name,
        running: agent.running !== false,
        actState: agent.act_state || 'wait',
        ctxUsed: Number.isFinite(Number(agent.ctx_used)) ? Number(agent.ctx_used) : undefined,
        machineId: agent.mail_instance_id,
        isRemote: agent.isLocal === false,
        party_key: agent.party_key,
        avatar: '',
        _agent: agent,
      }));
      return { active: true, nodes, edges: edges.slice(), spawn: spawn.slice() };
    },
    step() { return 0; },
    separateNodes() { return 0; },
    paint(gmap, els) {
      for (const [name, entry] of els.node) {
        const g = gmap.get(name);
        if (g) entry.grp.setAttribute('transform', `translate(${g.x} ${g.y})`);
      }
    },
    fit() { return { k: 1, vx: 0, vy: 0 }; },
  };
})(window);
"""

NETWORK_NODE_JS = r"""
(function(){
  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    return node;
  };
  window.OrreryNetworkNode = {
    render(name, g) {
      const grp = el('g', { class: 'node run sp-none act-' + (g.actState || 'wait') });
      grp.appendChild(el('circle', { class: 'node-halo', r: '24' }));
      grp.appendChild(el('circle', { class: 'ring', r: '14' }));
      if (Number.isFinite(g.ctxUsed)) {
        grp.appendChild(el('circle', { class: 'ctx-track', r: '18' }));
        grp.appendChild(el('circle', { class: 'ctx-arc-glow', r: '18' }));
        grp.appendChild(el('circle', { class: 'ctx-arc', r: '18' }));
      }
      grp.appendChild(el('circle', { class: 'motion-ring', r: '22', pathLength: '100' }));
      const dot = el('circle', { class: 'dot', r: '8', style: 'display:none' });
      const img = el('image', {
        class: 'pimg', x: '-13', y: '-13', width: '26', height: '26',
        preserveAspectRatio: 'xMidYMid slice',
      });
      // Mirrors network_node.js: the image stays invisible until it loads.
      img.style.visibility = 'hidden';
      img.addEventListener('load', () => {
        img.style.removeProperty('visibility');
        dot.style.display = 'none';
      });
      grp.appendChild(dot);
      grp.appendChild(img);
      grp.appendChild(el('circle', { class: 'portrait-shade', r: '13' }));
      grp.appendChild(el('circle', { class: 'prole', r: '13', fill: 'none' }));
      const label = el('text', { x: '0', y: '29', 'text-anchor': 'middle' });
      label.textContent = name;
      grp.appendChild(label);
      img.setAttribute('href', '/telemetry/portrait?name=' + encodeURIComponent(name));
      return grp;
    },
  };
})();
"""


def _node_state(cdp, name):
    return cdp.eval(
        """(name => {
          const svg = document.getElementById('orrery');
          const nodes = [...svg.querySelectorAll('.node')]
            .filter(node => (node.textContent || '').includes(name));
          const node = nodes[nodes.length - 1];
          if (!node) return { found: false };
          const img = node.querySelector('image.pimg');
          const halo = node.querySelector('.node-halo');
          const shade = node.querySelector('.portrait-shade');
          const hit = node.querySelector('.telemetry-hit');
          const style = el => el ? getComputedStyle(el) : null;
          return {
            found: true,
            klass: node.getAttribute('class') || '',
            visibility: img ? style(img).visibility : '',
            haloStroke: halo ? style(halo).stroke : '',
            shadeStroke: shade ? style(shade).stroke : '',
            hitStroke: hit ? style(hit).stroke : '',
          };
        })("""
        + json.dumps(name)
        + ")"
    )


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_mini_graph_keeps_loaded_portrait_and_has_no_circle_borders(tmp_path, monkeypatch):
    from aiohttp import web

    png = _tiny_png((80, 175, 225, 255))
    agents = [
        {
            "name": "DemoKepler",
            "running": True,
            "act_state": "work",
            "ctx_used": 40,
            "ctx_window": 100,
            "provider": "openai",
        },
        {
            "name": "NovaCurie",
            "running": True,
            "act_state": "work",
            "ctx_used": 55,
            "ctx_window": 100,
            "provider": "openai",
        },
    ]

    async def local_portrait(_request):
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: agents,
        peer_snapshot_fn=lambda: (200, {"configured": False, "machines": [], "agents": [], "messages": []}),
        network_core_js=NETWORK_CORE_JS,
        network_node_js=NETWORK_NODE_JS,
        network_graph_css=SHARED_GRAPH_CSS,
        local_portrait_fn=local_portrait,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-mini-graph-rings-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        cdp.call(
            "Page.addScriptToEvaluateOnNewDocument",
            source="localStorage.setItem('oc-mini-view', 'telemetry');",
        )
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 20
        while time.time() < deadline:
            ready = cdp.eval(
                "Boolean(document.getElementById('orrery')"
                " && document.querySelector('#orrery .node image.pimg')"
                " && getComputedStyle(document.querySelector('#orrery .node image.pimg')).visibility !== 'hidden')"
            )
            if ready:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("mini graph did not mount with a loaded portrait")

        cdp.eval(
            """(() => {
              document.querySelectorAll('.flight-guide').forEach(el => el.remove());
              document.dispatchEvent(new CustomEvent('oc:mini-view', {
                detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' },
              }));
            })()"""
        )

        before = _node_state(cdp, "DemoKepler")
        assert before["found"], before
        assert before["visibility"] != "hidden", before
        assert before["haloStroke"] == "none", before
        assert before["shadeStroke"] == "none", before
        assert before["hitStroke"] == "none", before

        # A state change gives the kept node a fresh group to reconcile.  The
        # fresh portrait is hidden until its own load; that must not overwrite
        # the visibility of the portrait already on screen.
        changed = [dict(agent) for agent in agents]
        for agent in changed:
            agent["act_state"] = "wait"
            agent["ctx_used"] = 20
        cdp.eval(
            """(changed => {
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: changed } }));
            })("""
            + json.dumps(changed)
            + ")"
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            state = _node_state(cdp, "DemoKepler")
            if state.get("found") and "act-wait" in state.get("klass", ""):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("kept mini graph node did not reconcile")

        after = _node_state(cdp, "DemoKepler")
        assert after["visibility"] != "hidden", after
        assert after["haloStroke"] == "none", after
        assert after["shadeStroke"] == "none", after
        assert after["hitStroke"] == "none", after


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_kept_portrait_survives_a_peer_refresh(tmp_path, monkeypatch):
    """The same merge path keeps a relayed portrait from another machine."""
    from aiohttp import web

    png = _tiny_png((80, 175, 225, 255))
    local_agents = [
        {
            "name": "DemoKepler",
            "running": True,
            "act_state": "work",
            "ctx_used": 40,
            "ctx_window": 100,
        },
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
                "tone_token": "peer-a",
                "isLocal": False,
                "shareable": True,
                "connection": {"state": "connected"},
            },
        ],
        "agents": [
            {
                "mail_instance_id": "inst-a",
                "agent_id": "1",
                "name": "DemoKepler",
                "isLocal": True,
                "shareable": True,
                "running": True,
                "act_state": "work",
                "ctx_used": 40,
                "ctx_window": 100,
            },
            {
                "mail_instance_id": "inst-b",
                "agent_id": "2",
                "name": "NovaCurie",
                "isLocal": False,
                "shareable": True,
                "running": True,
                "act_state": "work",
                "ctx_used": 55,
                "ctx_window": 100,
            },
        ],
        "messages": [],
    }

    async def portrait(_request):
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})

    t, loop_holder = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: local_agents,
        peer_snapshot_fn=lambda: (200, peer_snapshot),
        network_core_js=NETWORK_CORE_JS,
        network_node_js=NETWORK_NODE_JS,
        network_graph_css=SHARED_GRAPH_CSS,
        relay_portrait_fn=portrait,
        local_portrait_fn=portrait,
    )
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"
    user_dir = tempfile.mkdtemp(prefix="orrery-mini-graph-remote-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(_stop_cockpit_servers, t, loop_holder)
        cdp = stack.enter_context(_launch_chromium(user_dir))
        cdp.call(
            "Page.addScriptToEvaluateOnNewDocument",
            source=(
                "localStorage.setItem('oc-mini-view', 'telemetry');"
                "localStorage.setItem('oc-settings-peer-preview', '1');"
            ),
        )
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 20
        while time.time() < deadline:
            ready = cdp.eval(
                "Boolean(document.querySelector('#orrery .node[data-peer-remote]')"
                " && document.querySelector('#orrery .node[data-peer-remote] image.pimg')"
                " && getComputedStyle(document.querySelector('#orrery .node[data-peer-remote] image.pimg')).visibility !== 'hidden')"
            )
            if ready:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("remote mini graph node did not mount with a loaded relay portrait")

        before = _node_state(cdp, "NovaCurie")
        assert before["found"], before
        assert before["visibility"] != "hidden", before
        assert before["haloStroke"] == "none", before
        assert before["hitStroke"] == "none", before

        peer_snapshot["agents"][1]["act_state"] = "wait"
        cdp.eval(
            "(snapshot => window.OrreryPeerFixture.setLiveSnapshot(snapshot))("
            + json.dumps(peer_snapshot)
            + ")"
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            state = _node_state(cdp, "NovaCurie")
            if state.get("found") and "act-wait" in state.get("klass", ""):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("kept remote mini graph node did not reconcile")

        after = _node_state(cdp, "NovaCurie")
        assert after["visibility"] != "hidden", after
        assert after["haloStroke"] == "none", after
        assert after["hitStroke"] == "none", after



@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_telemetry_physics_ring_centers_match_native_ctm(tmp_path, monkeypatch):
    from aiohttp import web

    async def portrait(_request):
        return web.Response(body=_tiny_png((80, 175, 225, 255)), content_type="image/png")

    agents = [
        {"name": name, "running": True, "act_state": "work", "provider": "openai"}
        for name in ("FixtureDirect", "FixtureNested")
    ]
    thread, server = _start_cockpit_servers(
        tmp_path,
        monkeypatch,
        local_agents_fn=lambda: agents,
        peer_snapshot_fn=lambda: (200, {"configured": False, "agents": [], "machines": []}),
        network_core_js=NETWORK_CORE_JS,
        network_node_js=NETWORK_NODE_JS,
        network_graph_css=SHARED_GRAPH_CSS,
        local_portrait_fn=portrait,
    )
    with contextlib.ExitStack() as stack:
        stack.callback(_stop_cockpit_servers, thread, server)
        profile = stack.enter_context(tempfile.TemporaryDirectory(prefix="orrery-ring-ctm-"))
        cdp = stack.enter_context(_launch_chromium(profile))
        cdp.call("Emulation.setFocusEmulationEnabled", enabled=True)
        cdp.call("Page.addScriptToEvaluateOnNewDocument",
                 source="localStorage.setItem('oc-mini-view', 'telemetry');")
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{server['backend_port']}/cockpit.html")
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if cdp.eval("""
                document.querySelectorAll('#orrery .motion-ring[data-composited-motion]').length === 2
                && !OrreryRail.telemetryState().running
            """):
                break
            time.sleep(.05)
        else:
            pytest.fail("The two telemetry rings did not start and settle")

        result = cdp.eval("""(async () => {
          const svg = document.getElementById('orrery');
          const [direct, nested] = svg.querySelectorAll('.motion-ring[data-composited-motion]');
          const anchors = [...document.querySelectorAll('.telemetry-ring-anchor')];
          const outerNodes = [direct.parentNode, nested.parentNode];
          const inner = document.createElementNS(svg.namespaceURI, 'g');
          inner.setAttribute('transform', 'translate(6 -3) rotate(25) scale(1.2)');
          outerNodes[1].appendChild(inner).appendChild(nested);
          const rings = [direct, nested];
          rings.forEach((ring, i) => {
            ring.setAttribute('cx', i + 1.25);
            ring.setAttribute('cy', i - 2.5);
          });
          const parents = rings.map(ring => ring.parentNode);
          const native = parents.map(parent => parent.getCTM.bind(parent));
          const reads = [0, 0], results = [];
          parents.forEach((parent, i) => parent.getCTM = () => { reads[i]++; return native[i](); });

          const core = OrreryNetworkCore;
          const originalPaint = core.paint;
          const originalFit = core.fit;
          const originalStep = core.step;
          let steps = 0;
          core.step = () => 3;
          core.paint = (...args) => {
            originalPaint(...args);
            steps++;
            outerNodes.forEach((el, i) => {
              el.setAttribute('transform', `translate(${20 + steps * 5 + i * 90} ${30 - steps * 2}) scale(${1.1 + steps / 10})`);
            });
          };
          core.fit = () => ({k: 1 + steps / 5, vx: -steps * 4, vy: steps * 3});
          try {
            OrreryRail.setTelemetryParams({L: 140});
            const scroll = svg.parentElement;
            for (let frame = 0; frame < 2; frame++) {
              await new Promise(resolve => requestAnimationFrame(resolve));
              results.push(rings.map((ring, i) => {
                const matrix = native[i]();
                const point = new DOMPoint(+ring.getAttribute('cx'), +ring.getAttribute('cy')).matrixTransform(matrix);
                const placed = new DOMMatrix(anchors[i].style.transform);
                return {
                  expected: [point.x - scroll.scrollLeft, point.y - scroll.scrollTop, Math.hypot(matrix.a, matrix.b)],
                  actual: [placed.e, placed.f, placed.a],
                };
              }));
            }
            return {results, reads, steps};
          } finally {
            core.paint = originalPaint;
            core.fit = originalFit;
            core.step = originalStep;
          }
        })()""")
        assert result["steps"] >= 2
        assert result["reads"][0] == 0
        assert result["reads"][1] >= 2
        for frame in result["results"]:
            for placement in frame:
                # The browser rounds the serialized CSS transform.
                assert placement["actual"] == pytest.approx(placement["expected"], abs=1e-3)
