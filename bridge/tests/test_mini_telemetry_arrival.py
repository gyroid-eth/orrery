"""Telemetry Mini Graph arrival effects survive a roster refresh and paint the subject."""
from __future__ import annotations

import functools
import json
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from test_peer_graph import CHROMIUM, _free_port, _MiniCDP, _navigate_and_ready, _QuietHandler
from tools.browser_startup import chrome_command  # noqa: E402

BRIDGE = Path(__file__).resolve().parents[1]

# The upstream telemetry scripts are not part of this repo. Replace them with
# the same node/caption markup the real cockpit receives.
TELEMETRY_STUB = r"""
(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    return node;
  };
  const place = (node, x, y) => node.setAttribute('transform', `translate(${x} ${y})`);
  // Mirrors the real core/node pair: the name text is lifted out of the node
  // group into one g[data-label-for] box above every medallion, while the role
  // text (annot-lab) stays in the node group.
  window.OrreryNetworkCore = {
    defaults: { NSIZE: 13, L: 110, LWMUL: 1 },
    createDefs(svg) { svg.appendChild(el('defs')); },
    buildElements(svg, gmap, edges, spawn, options) {
      [...svg.querySelectorAll('.node,.node-labels-layer')].forEach(n => n.remove());
      const out = { node: new Map(), edge: [], badge: [], labelLayer: null };
      for (const [name, g] of gmap) {
        const grp = options.render(name, g);
        svg.appendChild(grp);
        out.node.set(name, { grp, lbl: null });
      }
      const layer = el('g', { class: 'node-labels-layer' });
      for (const [name, entry] of out.node) {
        const box = el('g', { class: entry.grp.getAttribute('class'), 'data-label-for': name });
        for (const child of [...entry.grp.children]) {
          if (child.__orreryName) box.appendChild(child);
        }
        if (!box.children.length) continue;
        if (!out.labelLayer) {
          out.labelLayer = layer;
          svg.appendChild(layer);
        }
        entry.lbl = box;
        layer.appendChild(box);
      }
      return out;
    },
    step() { return 0.05; },
    separateNodes() { return 0; },
    paint(gmap, gEls) {
      for (const [name, entry] of gEls.node) {
        const g = gmap.get(name);
        if (!g) continue;
        place(entry.grp, g.x, g.y);
        if (entry.lbl) place(entry.lbl, g.x, g.y);
      }
    },
    fit(gmap, {w,h}) {
      const nodes=[...gmap.values()];
      const x0=Math.min(...nodes.map(node=>node.x))-46;
      const x1=Math.max(...nodes.map(node=>node.x))+46;
      const y0=Math.min(...nodes.map(node=>node.y))-46;
      const y1=Math.max(...nodes.map(node=>node.y))+46;
      const k=Math.min(1,w/(x1-x0),h/(y1-y0));
      return {k,vx:(x0+x1-w/k)/2,vy:(y0+y1-h/k)/2};
    },
  };
  window.OrreryNetworkNode = {
    render(name, g) {
      const grp = el('g', { class: 'node run sp-none' });
      if (g.actState) grp.classList.add('act-' + g.actState);
      grp.appendChild(el('circle', { class: 'ring', r: '13' }));
      grp.appendChild(el('circle', { class: 'orrery-hit', r: '14' }));
      const label = el('text', { y: '29', 'text-anchor': 'middle' });
      label.__orreryName = true;
      label.textContent = name;
      grp.appendChild(label);
      const role = (g.annot && g.annot.role) || '';
      if (role) {
        const annot = el('text', { class: 'annot-lab', y: '42', 'text-anchor': 'middle' });
        annot.textContent = role;
        grp.appendChild(annot);
      }
      return grp;
    },
  };
  localStorage.setItem('oc-mini-view', 'telemetry');
})();
"""


@pytest.fixture(scope="module")
def telemetry_browser():
    if not CHROMIUM:
        pytest.skip("chromium binary not found")
    httpd = socketserver.TCPServer(
        ("127.0.0.1", 0), functools.partial(_QuietHandler, directory=str(BRIDGE))
    )
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    cdp_port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-telemetry-arrival-chrome-")
    proc = subprocess.Popen(
        chrome_command(CHROMIUM, user_dir, cdp_port, window_size="1280,820"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    ws_url = None
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
                page = next(
                    (t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")),
                    None,
                )
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.15)
    assert ws_url, "headless chromium did not expose a CDP target"
    cdp = _MiniCDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    cdp.call("Page.addScriptToEvaluateOnNewDocument", source=TELEMETRY_STUB)
    try:
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{httpd.server_address[1]}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            if cdp.eval("document.readyState === 'complete' && Boolean(window.OrreryRail)"):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("cockpit did not finish loading")
        yield cdp
    finally:
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(user_dir, ignore_errors=True)


def test_telemetry_arrival_ripple_and_subject_survive_a_roster_refresh(telemetry_browser):
    result = telemetry_browser.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const agents = [
            { name: 'Sender', provider: 'openai', running: true, act_state: 'work', annot: { role: 'SenderRole' } },
            { name: 'Recipient', provider: 'openai', running: true, act_state: 'work', annot: { role: 'RecipientRole' } },
          ];
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' } }));
          await settle();
          const svg = document.getElementById('orrery');

          window.__flights = [];
          window.__ripples = [];
          window.__origRaf = window.requestAnimationFrame;
          window.requestAnimationFrame = callback => {
            if (callback.name === 'animateFlight') { __flights.push(callback); return 0; }
            if (callback.name === 'animateRipple') { __ripples.push(callback); return 0; }
            return __origRaf(callback);
          };
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [{
            id: 7101, sender: 'Sender', recipients: ['Recipient'],
            subject: 'Telemetry arrival subject', ts: Date.now() / 1000,
          }] } }));
          await settle();
          const before = {
            flights: svg.querySelectorAll('.orrery-comet-flight').length,
            captured: __flights.length,
          };

          // A roster refresh re-renders the whole Telemetry SVG mid-flight.
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          const kept = { flights: svg.querySelectorAll('.orrery-comet-flight').length };

          __flights.splice(0).forEach(callback => callback(10000));
          __flights.splice(0).forEach(callback => callback(11700));
          await new Promise(requestAnimationFrame);
          const subject = () => document.querySelector('[data-arrival-for="Recipient"]:not([hidden])')?.textContent;
          const arrived = {
            flights: svg.querySelectorAll('.orrery-comet-flight').length,
            ripples: svg.querySelectorAll('.orrery-comet-ripple').length,
            subject: subject(),
            roles: [...svg.querySelectorAll('.annot-lab')].filter(node=>getComputedStyle(node).visibility==='visible')
              .map(node=>node.textContent),
          };
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          await settle();
          const repainted = subject();

          await new Promise(r => setTimeout(r, 2100));
          const cleared = [...svg.querySelectorAll('.annot-lab')].map(node => node.textContent);
          window.requestAnimationFrame = __origRaf;
          return { before, kept, arrived, repainted, cleared };
        })()"""
    )
    assert result["before"] == {"flights": 1, "captured": 1}
    assert result["kept"] == {"flights": 1}
    assert result["arrived"]["flights"] == 0
    assert result["arrived"]["ripples"] == 1
    assert result["arrived"]["subject"] == "Telemetry arrival subject"
    assert result["arrived"]["roles"] == ["SenderRole"]
    assert result["repainted"] == "Telemetry arrival subject"
    assert result["cleared"] == ["SenderRole", "RecipientRole"]


@pytest.mark.parametrize("demo", [False, True], ids=["demo-off", "demo-on"])
def test_telemetry_animates_outgoing_peer_mail_on_delivery(telemetry_browser, demo):
    cdp = telemetry_browser
    base_url = cdp.eval("location.origin")
    search = f"?peer_preview=1&demo={int(demo)}"
    bootstrap = cdp.call(
        "Page.addScriptToEvaluateOnNewDocument",
        source=(
            "window.OrreryDemoBootstrap = { on: " + json.dumps(demo) +
            ", identity: { hosts: ['peer-remote'] }, words: ['LocalSender', 'RemoteRecipient'] };"
        ),
    )
    try:
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html{search}")
        for _ in range(120):
            if cdp.eval(
                "document.readyState === 'complete' && !!window.OrreryRail"
                f" && location.search === {json.dumps(search)}"
                + (" && document.documentElement.dataset.demo === 'on'" if demo else "")
            ):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("cockpit did not finish loading")

        result = cdp.eval(
            r"""(async () => {
              const fixture = window.OrreryPeerFixture;
              const party = (id, agentId, name, isLocal) => ({
                party: { v: 1, mail_instance_id: id, agent_id: agentId },
                party_key: `v1:${id}:${agentId}`, name, machine_id: id, isLocal,
              });
              const local = party('peer-local', '1', 'LocalSender', true);
              const remote = party('peer-remote', '2', 'RemoteRecipient', false);
              const agents = [local, remote].map(agent => ({
                ...agent, running: true, act_state: 'wait', shareable: true,
              }));
              const snapshot = {
                configured: true,
                machines: [
                  { id: 'peer-local', name: 'Local', isLocal: true },
                  { id: 'peer-remote', name: 'Remote', isLocal: false },
                ],
                agents,
              };
              const outgoing = {
                id: 'peer-edge-remote-1-RemoteRecipient',
                sender_party: local, recipients: [remote], shareable: true,
                subject: 'Peer delivery subject',
              };
              const incoming = {
                ...outgoing, id: 'peer-edge-local-2-LocalSender',
                sender_party: remote, recipients: [local],
              };
              const deliver = msg => ({ ...msg, delivery_state: 'delivered', resolution_state: 'resolved' });
              const update = messages => fixture.setLiveSnapshot({ ...snapshot, messages });
              const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const svg = document.getElementById('orrery');
              const flightCount = () => svg.querySelectorAll('.orrery-comet-flight').length;
              const nodes = () => OrreryRail.telemetryState().nodeNames;
              const raf = window.requestAnimationFrame;
              const flights = [];
              window.requestAnimationFrame = callback => {
                if (callback.name === 'animateFlight') { flights.push(callback); return 0; }
                return raf(callback);
              };
              try {
                document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: [agents[0]] } }));
                document.dispatchEvent(new CustomEvent('oc:stage-agent', { detail: { name: local.name } }));
                update([{ ...outgoing, delivery_state: 'queued' }]);
                await settle();
                const queued = flightCount();
                update([deliver(outgoing)]);
                const delivered = flightCount();
                document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: [agents[0]] } }));
                const repeated = flightCount();
                flights.splice(0).forEach(callback => callback(10000));
                flights.splice(0).forEach(callback => callback(11700));
                await new Promise(requestAnimationFrame);
                const arrival = {
                  ripple: svg.querySelectorAll('.orrery-comet-ripple').length,
                  caption: document.querySelector('[data-arrival-for="RemoteRecipient@peer-remote"]:not([hidden])')
                    ?.textContent || '',
                };
                update([deliver(outgoing), deliver(incoming)]);
                const incomingFlights = flightCount();
                // A different message can replace an edge's latest delivery without changing its count.
                update([deliver({ ...outgoing, id: 'peer-edge-remote-3-RemoteRecipient' }), deliver(incoming)]);
                return {
                  masked: OrreryDemo.mask(remote.name) !== remote.name,
                  nodes: nodes(), edges: OrreryRail.telemetryState().edgeCount,
                  queued, delivered, repeated, arrival, incoming: incomingFlights, replacement: flightCount(),
                };
              } finally {
                window.requestAnimationFrame = raf;
              }
            })()"""
        )
    finally:
        cdp.call("Page.removeScriptToEvaluateOnNewDocument", identifier=bootstrap["identifier"])
        _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    assert result["masked"] is demo
    assert result["nodes"] == ["LocalSender", "RemoteRecipient@peer-remote"]
    assert result["edges"] == 1
    assert result["queued"] == 0
    assert result["delivered"] == result["repeated"] == 1
    assert result["arrival"] == {"ripple": 1, "caption": "Peer delivery subject"}
    assert result["incoming"] == 0
    assert result["replacement"] == 1


def test_peer_delivery_tracking_handles_no_edges_reconnect_and_partial_peer_return():
    """Verify both Network and Telemetry modes via Node against the real JS helpers."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    orrery_js = BRIDGE / "orrery_view.js"
    effects_js = BRIDGE / "mail_graph_effects.js"
    fixture_js = BRIDGE / "peer_fixture.js"
    source = orrery_js.read_text(encoding="utf-8")

    # Guard the wiring in renderPeerMini so depth filtering cannot drop a connected peer.
    assert "clearPeerMiniState();\n    // Record the unfiltered snapshot" in source
    assert "playNewPeerDeliveries(composed.messages,fixture,null,peerRemoteMachineIds(composed),{animate:false});" in source
    assert "playNewPeerDeliveries(composed.messages,fixture,null,peerRemoteMachineIds(composed));" in source
    assert "peerSeenDeliveredIds=new Set();" not in source.split("function playNewPeerDeliveries")[0]

    def grab(start: str, end: str) -> str:
        i = source.index(start)
        j = source.index(end, i)
        return source[i:j]

    extracted = "\n".join([
        grab("function clearPeerMiniState(){", "function activatePeerAgent("),
        grab("function timestampMs(", "function observedMailTime("),
        grab("function peerPartyMachineId(", "function drawnMailDeliveryPath("),
    ])

    script = f"""
      const F = require({json.dumps(str(fixture_js))});
      const E = require({json.dumps(str(effects_js))});
      const PG = E.peerGraph;
      const mailEffects = E;
      const MAIL_EDGE_LIFETIME = 90000;
      const document = {{ hidden: false }};
      const replay = null;
      const miniMotion = {{}};
      const miniSvg = {{ classList: {{ remove() {{}} }}, dataset: {{}} }};
      const peerEdgeSubjects = new Map();
      let peerSelectedPartyKey = '', peerLastLayout = null;
      let peerSeenDeliveredIds = null, peerConnectedMachines = null, peerMachinesWithHistory = null;
      let peerSeenIdsByMachine = null, peerMaxTsByMachine = null, peerPageStartedAt = Math.floor(Date.now() / 1000) * 1000;
      let fired = [];
      const motionSurfaces = () => [miniMotion];
      const peerFixture = () => F;
      const showMailDelivery = (_surface, from, to, msg) => {{
        fired.push({{ id: msg.id, from, to }});
        return true;
      }};
      {extracted}

      const nowSec = Math.floor(Date.now() / 1000);
      const freshSec = nowSec + 1;
      const oldSec = nowSec - 600;
      const recentSec = nowSec - 5;
      const party = (id, aid, name, isLocal) => ({{
        party: {{ v: 1, mail_instance_id: id, agent_id: aid }},
        party_key: `v1:${{id}}:${{aid}}`, name, machine_id: id, isLocal, shareable: true,
        running: true, act_state: 'wait',
      }});
      const mac = party('mac', '1', 'ProOpus', true);
      const wslA = party('wsl-a', '10', 'AgentA', false);
      const wslB = party('wsl-b', '20', 'AgentB', false);
      const msg = (id, sender, rec, ts = recentSec) => ({{
        id, sender_party: sender, recipients: [rec], shareable: true,
        delivery_state: 'delivered', resolution_state: 'resolved',
        subject: id, created_ts: ts, delivered_at: ts,
      }});
      const makeSnap = (remotes, messages) => ({{
        configured: true,
        synthetic: false,
        machines: [
          {{ id: 'mac', name: 'Mac', isLocal: true, shareable: true }},
          ...remotes.map(r => ({{ id: r.machine_id, name: r.machine_id, isLocal: false, shareable: true }})),
        ],
        agents: [mac, ...remotes],
        messages,
      }});

      function step(mode, raw) {{
        fired = [];
        const composed = PG.composePeerGraphSnapshot(raw, {{ agents: [mac], focusName: 'ProOpus' }}, F);
        if (mode === 'network') {{
          const filtered = PG.filterPeerGraphByDepth(composed, mac.party_key, 2, F);
          const model = PG.buildPeerGraphModel(filtered, F);
          const hasRemote = model.agents.some(a => a && a.isLocal === false);
          if (!hasRemote && raw.synthetic === false) {{
            clearPeerMiniState();
            playNewPeerDeliveries(composed.messages, F, null, peerRemoteMachineIds(composed), {{ animate: false }});
          }} else {{
            playNewPeerDeliveries(composed.messages, F, null, peerRemoteMachineIds(composed));
          }}
        }} else {{
          const nodes = composed.agents.map(a => ({{ name: a.name, party_key: a.party_key }}));
          playTelemetryPeerDeliveries({{
            peerMessages: composed.messages,
            peerRemoteMachines: peerRemoteMachineIds(composed),
            nodes,
          }});
        }}
        return fired.map(x => x.id);
      }}

      function runScenarios(mode) {{
        resetPeerDeliveryTracking();
        // 1. Connected peer with no edges yet -> first fresh delivery must animate (1).
        const noEdge0 = step(mode, makeSnap([wslA], []));
        const noEdgeFirst = step(mode, makeSnap([wslA], [msg('first', mac, wslA, freshSec)]));

        // 2. Recent history (5s old) -> disconnect -> reconnect -> next new delivery: 0, 0, 0, 1.
        resetPeerDeliveryTracking();
        const hist0 = step(mode, makeSnap([wslA], [msg('h1', mac, wslA), msg('h2', mac, wslA)]));
        const histDisc = step(mode, makeSnap([], []));
        const histBack = step(mode, makeSnap([wslA], [msg('h1', mac, wslA), msg('h2', mac, wslA)]));
        const histNext = step(mode, makeSnap([wslA], [msg('h1', mac, wslA), msg('h2', mac, wslA), msg('h3', mac, wslA, freshSec)]));

        // 3. First-ever appearance of a remote machine:
        //    - fresh delivery (created after page load) still animates: [0, 1, 1].
        resetPeerDeliveryTracking();
        const boot0 = step(mode, makeSnap([], []));
        const bootConn = step(mode, makeSnap([wslA], [msg('b1', mac, wslA, freshSec)]));
        const bootNext = step(mode, makeSnap([wslA], [msg('b1', mac, wslA, freshSec), msg('b2', mac, wslA, freshSec)]));

        // 3b. App restart with historical rows arriving on first snapshot of a peer:
        //     local-only empty -> peer with old history -> [0, 0, 1]
        resetPeerDeliveryTracking();
        const restartLocalFirst = [
          step(mode, makeSnap([], [])).length,
          step(mode, makeSnap([wslA], [msg('old-1', mac, wslA, oldSec), msg('old-2', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [msg('old-1', mac, wslA, oldSec), msg('old-2', mac, wslA, oldSec), msg('new-1', mac, wslA, freshSec)])).length,
        ];
        //     peer present with empty messages -> old history arrives -> [0, 0, 1]
        resetPeerDeliveryTracking();
        const restartEmptyMsgsFirst = [
          step(mode, makeSnap([wslA], [])).length,
          step(mode, makeSnap([wslA], [msg('old-3', mac, wslA, oldSec), msg('old-4', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [msg('old-3', mac, wslA, oldSec), msg('old-4', mac, wslA, oldSec), msg('new-2', mac, wslA, freshSec)])).length,
        ];

        // 3c. Connected peer's messages transiently drop to [] or partially drop while agent stays -> same IDs return: [0, 0, 0, 1].
        resetPeerDeliveryTracking();
        const flapConnected = [
          step(mode, makeSnap([wslA], [msg('f1', mac, wslA, oldSec), msg('f2', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [])).length,
          step(mode, makeSnap([wslA], [msg('f1', mac, wslA, oldSec), msg('f2', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [msg('f1', mac, wslA, oldSec), msg('f2', mac, wslA, oldSec), msg('f3', mac, wslA, freshSec)])).length,
        ];
        resetPeerDeliveryTracking();
        const partialFlapConnected = [
          step(mode, makeSnap([wslA], [msg('p-stay', mac, wslA, oldSec), msg('p1', mac, wslA, oldSec), msg('p2', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [msg('p-stay', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [msg('p-stay', mac, wslA, oldSec), msg('p1', mac, wslA, oldSec), msg('p2', mac, wslA, oldSec)])).length,
          step(mode, makeSnap([wslA], [msg('p-stay', mac, wslA, oldSec), msg('p1', mac, wslA, oldSec), msg('p2', mac, wslA, oldSec), msg('p3', mac, wslA, freshSec)])).length,
        ];

        // 4. Multi-peer: only wsl-a drops & returns while wsl-b gets a new delivery in the same snapshot.
        resetPeerDeliveryTracking();
        step(mode, makeSnap([wslA, wslB], [msg('a1', mac, wslA), msg('b1', mac, wslB)]));
        step(mode, makeSnap([wslB], [msg('b1', mac, wslB)]));
        const partialReturn = step(mode, makeSnap([wslA, wslB], [
          msg('a1', mac, wslA), msg('a-new-same-snap', mac, wslA, freshSec),
          msg('b1', mac, wslB), msg('b-new', mac, wslB, freshSec),
        ]));

        // 5. No artificial 6-comet cap, no browser-vs-peer clock-skew cutoff, and no 1000-ID eviction replay.
        resetPeerDeliveryTracking();
        step(mode, makeSnap([wslA], []));
        const burst8 = step(mode, makeSnap([wslA], Array.from({{ length: 8 }}, (_, i) => msg(`burst-${{i}}`, mac, wslA, freshSec))));
        resetPeerDeliveryTracking();
        step(mode, makeSnap([wslA], [msg('skew-base', mac, wslA, nowSec - 100)]));
        const skew95 = step(mode, makeSnap([wslA], [msg('skew-base', mac, wslA, nowSec - 100), msg('skew', mac, wslA, nowSec - 95)]));
        const big = Array.from({{ length: 1001 }}, (_, i) => msg(`big-${{i}}`, mac, wslA));
        resetPeerDeliveryTracking();
        step(mode, makeSnap([wslA], big));
        const bigRepeat = step(mode, makeSnap([wslA], big));

        // 6. Display clearPeerMiniState() preserves delivery tracking; resetPeerDeliveryTracking() clears it.
        resetPeerDeliveryTracking();
        step(mode, makeSnap([wslA], [msg('keep-1', mac, wslA)]));
        clearPeerMiniState();
        const afterDisplayClear = step(mode, makeSnap([wslA], [msg('keep-1', mac, wslA)]));
        const freshAfterDisplayClear = step(mode, makeSnap([wslA], [msg('keep-1', mac, wslA), msg('keep-2', mac, wslA, freshSec)]));

        return {{
          noEdge: [noEdge0.length, noEdgeFirst.length],
          history: [hist0.length, histDisc.length, histBack.length, histNext.length],
          offlineBoot: [boot0.length, bootConn.length, bootNext.length],
          restartLocalFirst,
          restartEmptyMsgsFirst,
          flapConnected,
          partialFlapConnected,
          partialReturn,
          burst8: burst8.length,
          skew95: skew95.length,
          bigRepeat: bigRepeat.length,
          afterDisplayClear: [afterDisplayClear.length, freshAfterDisplayClear.length],
        }};
      }}

      console.log(JSON.stringify({{
        network: runScenarios('network'),
        telemetry: runScenarios('telemetry'),
      }}));
    """

    res = subprocess.run([node, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    expected = {
        "noEdge": [0, 1],
        "history": [0, 0, 0, 1],
        "offlineBoot": [0, 1, 1],
        "restartLocalFirst": [0, 0, 1],
        "restartEmptyMsgsFirst": [0, 0, 1],
        "flapConnected": [0, 0, 0, 1],
        "partialFlapConnected": [0, 0, 0, 1],
        "partialReturn": ["b-new"],
        "burst8": 8,
        "skew95": 1,
        "bigRepeat": 0,
        "afterDisplayClear": [0, 1],
    }
    assert data["network"] == expected
    assert data["telemetry"] == expected


def test_telemetry_animates_remote_to_remote_peer_mail_once():
    """Intra-remote and cross-remote deliveries animate once in Telemetry without doubling local Mail."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    source = (BRIDGE / "orrery_view.js").read_text(encoding="utf-8")

    def grab(start: str, end: str) -> str:
        i = source.index(start)
        j = source.index(end, i)
        return source[i:j]

    extracted = "\n".join([
        grab("function clearPeerMiniState(){", "function activatePeerAgent("),
        grab("function timestampMs(", "function observedMailTime("),
        grab("function peerPartyMachineId(", "function drawnMailDeliveryPath("),
    ])

    script = f"""
      const F = require({json.dumps(str(BRIDGE / "peer_fixture.js"))});
      const E = require({json.dumps(str(BRIDGE / "mail_graph_effects.js"))});
      const PG = E.peerGraph;
      const mailEffects = E;
      const MAIL_EDGE_LIFETIME = 90000;
      const document = {{ hidden: false }};
      const replay = null;
      const miniMotion = {{}};
      const miniSvg = {{ classList: {{ remove() {{}} }}, dataset: {{}} }};
      const peerEdgeSubjects = new Map();
      let peerSelectedPartyKey = '', peerLastLayout = null;
      let peerSeenDeliveredIds = null, peerConnectedMachines = null, peerMachinesWithHistory = null;
      let peerSeenIdsByMachine = null, peerMaxTsByMachine = null, peerPageStartedAt = Math.floor(Date.now() / 1000) * 1000;
      let fired = [];
      const motionSurfaces = () => [miniMotion];
      const peerFixture = () => F;
      const showMailDelivery = (_surface, from, to, msg) => {{
        fired.push({{ id: msg.id, from, to }});
        return true;
      }};
      {extracted}

      const nowSec = Math.floor(Date.now() / 1000);
      const freshSec = nowSec + 1;
      const oldSec = nowSec - 600;
      const party = (id, aid, name, isLocal, slug) => ({{
        party: {{ v: 1, mail_instance_id: id, agent_id: aid }},
        party_key: `v1:${{id}}:${{aid}}`, name, machine_id: id, machine_slug: slug,
        qualified_name: isLocal ? name : `${{name}}@${{slug}}`,
        isLocal, shareable: true, running: true, act_state: 'wait',
      }});
      const localA = party('mac', '1', 'LocalA', true, 'mac');
      const localB = party('mac', '2', 'LocalB', true, 'mac');
      const airA = party('air', '10', 'RemoteA', false, 'air');
      const airB = party('air', '11', 'RemoteB', false, 'air');
      const wslA = party('wsl', '20', 'RemoteC', false, 'wsl');
      const msg = (id, sender, recipients, ts) => ({{
        id, sender_party: sender, recipients, shareable: true,
        delivery_state: 'delivered', resolution_state: 'resolved',
        subject: id, created_ts: ts, delivered_at: ts,
      }});
      const makeSnap = messages => ({{
        configured: true, synthetic: false,
        machines: [
          {{ id: 'mac', name: 'Mac', slug: 'mac', isLocal: true, shareable: true }},
          {{ id: 'air', name: 'Air', slug: 'air', isLocal: false, shareable: true }},
          {{ id: 'wsl', name: 'WSL', slug: 'wsl', isLocal: false, shareable: true }},
        ],
        agents: [localA, localB, airA, airB, wslA],
        messages,
      }});
      const step = messages => {{
        fired = [];
        const raw = makeSnap(messages);
        const composed = PG.composePeerGraphSnapshot(raw, {{ agents: [localA, localB], focusName: 'LocalA' }}, F);
        const nodes = composed.agents.map(a => ({{ name: a.isLocal ? a.name : a.qualified_name, party_key: a.party_key }}));
        playTelemetryPeerDeliveries({{
          peerMessages: composed.messages,
          peerRemoteMachines: peerRemoteMachineIds(composed),
          nodes,
        }});
        return fired;
      }};

      // Initial snapshot with stale intra-remote history must stay silent.
      const initial = step([msg('peer-edge-air-1-RemoteB', airA, [airB], oldSec)]);

      // Fresh intra-remote (Air -> Air) and cross-remote (Air -> WSL) animate once.
      const intra = step([
        msg('peer-edge-air-1-RemoteB', airA, [airB], oldSec),
        msg('peer-edge-air-2-RemoteB', airA, [airB], freshSec),
      ]);
      const intraRepeat = step([
        msg('peer-edge-air-1-RemoteB', airA, [airB], oldSec),
        msg('peer-edge-air-2-RemoteB', airA, [airB], freshSec),
      ]);
      const cross = step([
        msg('peer-edge-air-1-RemoteB', airA, [airB], oldSec),
        msg('peer-edge-air-2-RemoteB', airA, [airB], freshSec),
        msg('peer-edge-wsl-3-RemoteC', airA, [wslA], freshSec),
      ]);

      // Mixed recipients (remote -> [local, remote]) only animate the remote recipient.
      const mixed = step([
        msg('peer-edge-air-4-mixed', airA, [localA, airB], freshSec),
      ]);

      // Remote -> local and local -> local stay skipped (handled by local Mail poll).
      const toLocal = step([
        msg('peer-edge-mac-5-LocalA', airA, [localA], freshSec),
        msg('peer-edge-mac-6-LocalB', localA, [localB], freshSec),
      ]);

      // Reconnect of Air with prior history suppresses intra-remote history.
      const rawNoAir = {{
        configured: true, synthetic: false,
        machines: [
          {{ id: 'mac', name: 'Mac', slug: 'mac', isLocal: true, shareable: true }},
          {{ id: 'wsl', name: 'WSL', slug: 'wsl', isLocal: false, shareable: true }},
        ],
        agents: [localA, localB, wslA],
        messages: [],
      }};
      const compNoAir = PG.composePeerGraphSnapshot(rawNoAir, {{ agents: [localA, localB], focusName: 'LocalA' }}, F);
      playTelemetryPeerDeliveries({{
        peerMessages: compNoAir.messages,
        peerRemoteMachines: peerRemoteMachineIds(compNoAir),
        nodes: compNoAir.agents.map(a => ({{ name: a.isLocal ? a.name : a.qualified_name, party_key: a.party_key }})),
      }});
      const afterReconnect = step([
        msg('peer-edge-air-2-RemoteB', airA, [airB], freshSec),
        msg('peer-edge-air-7-RemoteB', airA, [airB], freshSec),
      ]);

      console.log(JSON.stringify({{ initial, intra, intraRepeat, cross, mixed, toLocal, afterReconnect }}));
    """

    res = subprocess.run([node, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == {
        "initial": [],
        "intra": [{"id": "peer-edge-air-2-RemoteB", "from": "RemoteA@air", "to": "RemoteB@air"}],
        "intraRepeat": [],
        "cross": [{"id": "peer-edge-wsl-3-RemoteC", "from": "RemoteA@air", "to": "RemoteC@wsl"}],
        "mixed": [{"id": "peer-edge-air-4-mixed", "from": "RemoteA@air", "to": "RemoteB@air"}],
        "toLocal": [],
        "afterReconnect": [],
    }


def test_peer_window_churn_does_not_replay_old_ids_while_allowing_clock_skew():
    """Old rows sliding into a bounded per-machine window stay silent while fresh rows still animate."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    source = (BRIDGE / "orrery_view.js").read_text(encoding="utf-8")

    def grab(start: str, end: str) -> str:
        i = source.index(start)
        j = source.index(end, i)
        return source[i:j]

    extracted = "\n".join([
        grab("function clearPeerMiniState(){", "function activatePeerAgent("),
        grab("function timestampMs(", "function observedMailTime("),
        grab("function peerPartyMachineId(", "function drawnMailDeliveryPath("),
    ])

    script = f"""
      const F = require({json.dumps(str(BRIDGE / "peer_fixture.js"))});
      const E = require({json.dumps(str(BRIDGE / "mail_graph_effects.js"))});
      const PG = E.peerGraph;
      const mailEffects = E;
      const MAIL_EDGE_LIFETIME = 90000;
      const document = {{ hidden: false }};
      const replay = null;
      const miniMotion = {{}};
      const miniSvg = {{ classList: {{ remove() {{}} }}, dataset: {{}} }};
      const peerEdgeSubjects = new Map();
      let peerSelectedPartyKey = '', peerLastLayout = null;
      let peerSeenDeliveredIds = null, peerConnectedMachines = null, peerMachinesWithHistory = null;
      let peerSeenIdsByMachine = null, peerMaxTsByMachine = null;
      let peerPageStartedAt = Math.floor(Date.now() / 1000) * 1000;
      let fired = [];
      const motionSurfaces = () => [miniMotion];
      const peerFixture = () => F;
      const showMailDelivery = (_surface, from, to, msg) => {{
        fired.push({{ id: msg.id, from, to }});
        return true;
      }};
      {extracted}

      const nowSec = Math.floor(Date.now() / 1000);
      const party = (id, aid, name, isLocal, slug) => ({{
        party: {{ v: 1, mail_instance_id: id, agent_id: aid }},
        party_key: `v1:${{id}}:${{aid}}`, name, machine_id: id, machine_slug: slug,
        qualified_name: isLocal ? name : `${{name}}@${{slug}}`,
        isLocal, shareable: true, running: true, act_state: 'wait',
      }});
      const localA = party('mac', '1', 'LocalA', true, 'mac');
      const airA = party('air', '10', 'RemoteA', false, 'air');
      const wslA = party('wsl', '20', 'RemoteB', false, 'wsl');
      const msg = (id, sender, rec, ts) => ({{
        id, sender_party: sender, recipients: [rec], shareable: true,
        delivery_state: 'delivered', resolution_state: 'resolved',
        subject: id, created_ts: ts, delivered_at: ts,
      }});
      const makeSnap = messages => ({{
        configured: true, synthetic: false,
        machines: [
          {{ id: 'mac', name: 'Mac', slug: 'mac', isLocal: true, shareable: true }},
          {{ id: 'air', name: 'Air', slug: 'air', isLocal: false, shareable: true }},
          {{ id: 'wsl', name: 'WSL', slug: 'wsl', isLocal: false, shareable: true }},
        ],
        agents: [localA, airA, wslA],
        messages,
      }});
      const step = messages => {{
        fired = [];
        const composed = PG.composePeerGraphSnapshot(makeSnap(messages), {{ agents: [localA], focusName: 'LocalA' }}, F);
        const nodes = composed.agents.map(a => ({{ name: a.isLocal ? a.name : a.qualified_name, party_key: a.party_key }}));
        playTelemetryPeerDeliveries({{
          peerMessages: composed.messages,
          peerRemoteMachines: peerRemoteMachineIds(composed),
          nodes,
        }});
        return fired.map(x => x.id);
      }};

      // Connected peer with recent rows in a bounded window.
      const base = step([
        msg('peer-edge-wsl-7350-RemoteB', localA, wslA, nowSec),
        msg('peer-edge-wsl-7351-RemoteB', localA, wslA, nowSec),
      ]);
      // Never-seen old rows slide into the window as newer rows rotate out.
      const oldSlide = step([
        msg('peer-edge-wsl-6671-RemoteB', localA, wslA, nowSec - 1800),
        msg('peer-edge-wsl-6710-RemoteB', localA, wslA, nowSec - 600),
      ]);
      // Even a row 100s older than the peer's latest seen timestamp stays silent.
      const slightlyOldSlide = step([
        msg('peer-edge-wsl-6734-RemoteB', localA, wslA, nowSec - 100),
        msg('peer-edge-wsl-6671-RemoteB', localA, wslA, nowSec - 1800),
      ]);
      // Cross-remote old row sliding into WSL's window also stays silent.
      const crossOldSlide = step([
        msg('peer-edge-wsl-6769-RemoteB', airA, wslA, nowSec - 600),
        msg('peer-edge-wsl-6671-RemoteB', localA, wslA, nowSec - 1800),
      ]);
      // Genuinely fresh row and slightly delayed real row (30s) still animate.
      const freshAndDelayed = step([
        msg('peer-edge-wsl-7352-RemoteB', localA, wslA, nowSec + 1),
        msg('peer-edge-wsl-7353-RemoteB', localA, wslA, nowSec - 30),
      ]);

      // A peer whose entire clock lags the browser by 5 minutes still animates new rows
      // relative to its own high-water mark, while older rows stay suppressed.
      resetPeerDeliveryTracking();
      const skewBase = step([msg('peer-edge-air-100-RemoteA', localA, airA, nowSec - 300)]);
      const skewNew = step([
        msg('peer-edge-air-100-RemoteA', localA, airA, nowSec - 300),
        msg('peer-edge-air-101-RemoteA', localA, airA, nowSec - 295),
      ]);
      const skewOldSlide = step([
        msg('peer-edge-air-101-RemoteA', localA, airA, nowSec - 295),
        msg('peer-edge-air-050-RemoteA', localA, airA, nowSec - 600),
      ]);

      console.log(JSON.stringify({{
        base, oldSlide, slightlyOldSlide, crossOldSlide, freshAndDelayed,
        skewBase, skewNew, skewOldSlide,
      }}));
    """

    res = subprocess.run([node, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == {
        "base": [],
        "oldSlide": [],
        "slightlyOldSlide": [],
        "crossOldSlide": [],
        "freshAndDelayed": ["peer-edge-wsl-7352-RemoteB", "peer-edge-wsl-7353-RemoteB"],
        "skewBase": [],
        "skewNew": ["peer-edge-air-101-RemoteA"],
        "skewOldSlide": [],
    }


def test_telemetry_arrival_subject_shows_and_clears_on_a_node_without_a_role(telemetry_browser):
    """A roleless node gets the same temporary caption below its name."""
    result = telemetry_browser.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const agents = [
            { name: 'Sender', provider: 'openai', running: true, act_state: 'work', annot: { role: 'SenderRole' } },
            { name: 'Plain', provider: 'openai', running: true, act_state: 'work', annot: { role: '' } },
          ];
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' } }));
          await settle();
          const svg = document.getElementById('orrery');

          window.__flights = [];
          window.__origRaf = window.requestAnimationFrame;
          window.requestAnimationFrame = callback => {
            if (callback.name === 'animateFlight') { __flights.push(callback); return 0; }
            return __origRaf(callback);
          };
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [{
            id: 7201, sender: 'Sender', recipients: ['Plain'],
            subject: 'Roleless subject', ts: Date.now() / 1000,
          }] } }));
          await settle();
          const before = {
            flights: svg.querySelectorAll('.orrery-comet-flight').length,
            captured: __flights.length,
          };
          __flights.splice(0).forEach(callback => callback(10000));
          __flights.splice(0).forEach(callback => callback(11700));
          await new Promise(requestAnimationFrame);
          const node = svg.querySelector('[data-telemetry-node="Plain"]');
          const box = svg.querySelector('[data-label-for="Plain"]');
          const label = document.querySelector('[data-arrival-for="Plain"]:not([hidden])');
          const nameText = box ? [...box.querySelectorAll('text')].find(text => !text.getAttribute('class')) : null;
          const shown = {
            text: label ? label.textContent : '',
            arrival: Boolean(label && label.classList.contains('orrery-caption-arrival')),
            html: Boolean(label && !label.closest('svg')),
            belowName: Boolean(label && nameText &&
              Math.abs(label.getBoundingClientRect().top-nameText.getBoundingClientRect().bottom)<1),
          };
          await new Promise(r => setTimeout(r, 2100));
          const afterNode = svg.querySelector('[data-telemetry-node="Plain"]');
          const afterBox = svg.querySelector('[data-label-for="Plain"]');
          const afterLabel = document.querySelector('[data-arrival-for="Plain"]');
          const roleOther = svg.querySelector('[data-telemetry-node="Sender"] .annot-lab');
          window.requestAnimationFrame = __origRaf;
          return {
            before, shown,
            after: afterLabel ? afterLabel.textContent : null,
            afterNodeSame: afterNode === node,
            afterBoxName: afterBox ? afterBox.textContent : '',
            roleOther: roleOther ? roleOther.textContent : '',
          };
        })()"""
    )
    assert result["before"] == {"flights": 1, "captured": 1}
    assert result["shown"] == {
        "text": "Roleless subject",
        "arrival": True,
        "html": True,
        "belowName": True,
    }
    assert result["after"] is None
    assert result["afterNodeSame"] is True
    assert result["afterBoxName"] == "Plain"
    assert result["roleOther"] == "SenderRole"


def test_telemetry_arrival_subject_is_hidden_when_roles_are_off(telemetry_browser):
    """Show role off keeps the existing policy: the subject caption is off too,
    while the comet still flies."""
    result = telemetry_browser.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const agents = [
            { name: 'Sender', provider: 'openai', running: true, act_state: 'work', annot: { role: 'SenderRole' } },
            { name: 'Quiet', provider: 'openai', running: true, act_state: 'work', annot: { role: '' } },
          ];
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' } }));
          await settle();
          const svg = document.getElementById('orrery');
          const input = document.querySelector('#miniGraphAppearance input[data-appearance="showRoles"]');
          input.checked = false;
          input.dispatchEvent(new Event('input', { bubbles: true }));
          await settle();
          const rolesAfterOff = svg.querySelectorAll('.annot-lab').length;

          window.__flights = [];
          window.__origRaf = window.requestAnimationFrame;
          window.requestAnimationFrame = callback => {
            if (callback.name === 'animateFlight') { __flights.push(callback); return 0; }
            return __origRaf(callback);
          };
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [{
            id: 7202, sender: 'Sender', recipients: ['Quiet'],
            subject: 'Quiet subject', ts: Date.now() / 1000,
          }] } }));
          await settle();
          const flights = svg.querySelectorAll('.orrery-comet-flight').length;
          __flights.splice(0).forEach(callback => callback(10000));
          __flights.splice(0).forEach(callback => callback(11700));
          await new Promise(requestAnimationFrame);
          const label = document.querySelector('[data-arrival-for="Quiet"]:not([hidden])');

          await new Promise(r => setTimeout(r, 2100));
          input.checked = true;
          input.dispatchEvent(new Event('input', { bubbles: true }));
          await settle();
          const rolesRestored = [...svg.querySelectorAll('.annot-lab')].map(node => node.textContent);
          window.requestAnimationFrame = __origRaf;
          return {
            rolesAfterOff, flights,
            label: label ? label.textContent : null,
            rolesRestored,
          };
        })()"""
    )
    assert result["rolesAfterOff"] == 0
    assert result["flights"] == 1
    assert result["label"] is None
    assert result["rolesRestored"] == ["SenderRole"]


def test_a_comet_is_launched_whether_the_recipient_goes_to_work_before_or_after_the_mail(telemetry_browser):
    result = telemetry_browser.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const idle = [
            { name: 'Sender', provider: 'openai', running: true, act_state: 'work', annot: { role: 'SenderRole' } },
            { name: 'Alpha', provider: 'openai', running: true, act_state: 'wait', annot: { role: 'AlphaRole' } },
            { name: 'Beta', provider: 'openai', running: true, act_state: 'wait', annot: { role: 'BetaRole' } },
          ];
          const working = name => idle.map(agent => ({
            ...agent, act_state: agent.name === name ? 'work' : 'wait',
          }));
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: idle } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' } }));
          await settle();
          const svg = document.getElementById('orrery');

          window.__flights = [];
          window.__origRaf = window.requestAnimationFrame;
          window.requestAnimationFrame = callback => {
            if (callback.name === 'animateFlight') { __flights.push(callback); return 0; }
            return __origRaf(callback);
          };
          const run = async (name, mailFirst, id) => {
            __flights.length = 0;
            svg.querySelectorAll('.orrery-comet-flight').forEach(node => node.remove());
            const message = {
              id, sender: 'Sender', recipients: [name],
              subject: 'Order ' + name, ts: Date.now() / 1000,
            };
            if (mailFirst) {
              document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [message] } }));
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: working(name) } }));
            } else {
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: working(name) } }));
              document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [message] } }));
            }
            await settle();
            return {
              flights: svg.querySelectorAll('.orrery-comet-flight').length,
              captured: __flights.length,
            };
          };
          const mailThenWorking = await run('Alpha', true, 7301);
          const workingThenMail = await run('Beta', false, 7302);
          svg.querySelectorAll('.orrery-comet-flight').forEach(node => node.remove());
          window.requestAnimationFrame = __origRaf;
          return { mailThenWorking, workingThenMail };
        })()"""
    )
    assert result["mailThenWorking"] == {"flights": 1, "captured": 1}
    assert result["workingThenMail"] == {"flights": 1, "captured": 1}


def test_a_comet_survives_the_recipient_going_to_work_and_a_redraw_mid_flight(telemetry_browser):
    result = telemetry_browser.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const idle = [
            { name: 'Sender', provider: 'openai', running: true, act_state: 'work', annot: { role: 'SenderRole' } },
            { name: 'Runner', provider: 'openai', running: true, act_state: 'wait', annot: { role: 'RunnerRole' } },
          ];
          const working = idle.map(agent => ({ ...agent, act_state: 'work' }));
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: idle } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' } }));
          await settle();
          const svg = document.getElementById('orrery');
          svg.querySelectorAll('.orrery-comet-ripple').forEach(node => node.remove());

          window.__flights = [];
          window.__origRaf = window.requestAnimationFrame;
          window.requestAnimationFrame = callback => {
            if (callback.name === 'animateFlight') { __flights.push(callback); return 0; }
            return __origRaf(callback);
          };
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [{
            id: 7303, sender: 'Sender', recipients: ['Runner'],
            subject: 'Working redraw', ts: Date.now() / 1000,
          }] } }));
          await settle();
          const before = svg.querySelectorAll('.orrery-comet-flight').length;

          // The recipient starts working; two roster refreshes arrive mid-flight.
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: working } }));
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: working } }));
          const kept = svg.querySelectorAll('.orrery-comet-flight').length;

          __flights.splice(0).forEach(callback => callback(10000));
          __flights.splice(0).forEach(callback => callback(11700));
          await new Promise(requestAnimationFrame);
          const arrived = {
            flights: svg.querySelectorAll('.orrery-comet-flight').length,
            ripples: svg.querySelectorAll('.orrery-comet-ripple').length,
            subject: document.querySelector('[data-arrival-for="Runner"]:not([hidden])')?.textContent,
          };
          window.requestAnimationFrame = __origRaf;
          return { before, kept, arrived };
        })()"""
    )
    assert result["before"] == 1
    assert result["kept"] == 1
    assert result["arrived"]["flights"] == 0
    assert result["arrived"]["ripples"] == 1
    assert result["arrived"]["subject"] == "Working redraw"


def test_telemetry_nodes_keep_their_dom_when_name_and_state_do_not_change(telemetry_browser):
    """Unchanged snapshots reuse the very same node and label elements; a real
    state change is repainted into that same node."""
    result = telemetry_browser.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const agents = [
            { name: 'Sender', provider: 'openai', running: true, act_state: 'work', annot: { role: 'SenderRole' } },
            { name: 'Plain', provider: 'openai', running: true, act_state: 'wait', annot: { role: '' } },
          ];
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 2, mailLinks: 'keep' } }));
          await settle();
          const svg = document.getElementById('orrery');
          const firstNode = svg.querySelector('[data-telemetry-node="Plain"]');
          const firstLabel = svg.querySelector('[data-label-for="Plain"]');

          let renders = 0;
          const realRender = window.OrreryNetworkNode.render;
          window.OrreryNetworkNode.render = function (...args) {
            renders++;
            return realRender.apply(this, args);
          };
          for (let i = 0; i < 4; i++) {
            document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
            await settle();
          }
          const unchanged = {
            sameNode: svg.querySelector('[data-telemetry-node="Plain"]') === firstNode,
            sameLabel: svg.querySelector('[data-label-for="Plain"]') === firstLabel,
            renders,
          };

          // The reused group must still carry exactly one click handler.
          let activations = 0;
          const countActivation = event => {
            if (event.detail && event.detail.id === 'choose') activations++;
          };
          document.addEventListener('oc:tour-action', countActivation);
          firstNode.dispatchEvent(new MouseEvent('click', { bubbles: true }));
          await settle();
          document.removeEventListener('oc:tour-action', countActivation);
          renders = 0;

          const working = agents.map(agent => agent.name === 'Plain'
            ? { ...agent, act_state: 'work' } : agent);
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: working } }));
          await settle();
          const changedNode = svg.querySelector('[data-telemetry-node="Plain"]');
          const changed = {
            cls: changedNode.getAttribute('class'),
            sameNode: changedNode === firstNode,
            renders,
          };
          window.OrreryNetworkNode.render = realRender;
          return { unchanged, changed, activations };
        })()"""
    )
    assert result["unchanged"] == {"sameNode": True, "sameLabel": True, "renders": 0}
    assert result["activations"] == 1
    assert result["changed"]["cls"].endswith("act-work mini-agent")
    assert result["changed"]["sameNode"] is True
    assert result["changed"]["renders"] == 1
