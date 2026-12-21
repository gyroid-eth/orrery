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


def test_peer_reconnect_and_offline_boot_do_not_replay_old_comets(telemetry_browser):
    """Reconnecting or booting offline must not replay historical peer deliveries."""
    cdp = telemetry_browser
    base_url = cdp.eval("location.origin")

    def reset_page():
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html?peer_preview=1")
        for _ in range(120):
            if cdp.eval(
                "document.readyState === 'complete' && !!window.OrreryRail"
                " && !!window.OrreryPeerFixture"
            ):
                return
            time.sleep(0.1)
        raise AssertionError("cockpit did not finish loading")

    common = r"""
      const fixture = window.OrreryPeerFixture;
      const svg = document.getElementById('orrery');
      const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const party = (id, aid, name, isLocal) => ({
        party: { v: 1, mail_instance_id: id, agent_id: aid },
        party_key: `v1:${id}:${aid}`, name, machine_id: id, isLocal, shareable: true,
        running: true, act_state: 'wait',
      });
      const mac = party('mac-local', '1', 'ProOpus', true);
      const wslAgents = Array.from({ length: 8 }, (_, i) =>
        party('wsl-remote', String(10 + i), `WslAgent${i + 1}`, false)
      );
      const nowSec = () => Math.floor(Date.now() / 1000);
      const oldSec = nowSec() - 7200;
      const makeOut = (prefix, ts) => wslAgents.map((w, i) => ({
        id: `${prefix}-${i}-${w.name}`,
        sender_party: mac, recipients: [w], shareable: true,
        delivery_state: 'delivered', resolution_state: 'resolved',
        subject: `Task ${i + 1}`, created_ts: ts, delivered_at: ts,
      }));
      const oldOutgoing = makeOut('peer-edge-wsl-old', oldSec);
      const oldIncoming = wslAgents.slice(0, 2).map((w, i) => ({
        id: `peer-edge-mac-old-${i}-ProOpus`,
        sender_party: w, recipients: [mac], shareable: true,
        delivery_state: 'delivered', resolution_state: 'resolved',
        subject: `Reply ${i + 1}`, created_ts: oldSec, delivered_at: oldSec,
      }));
      const fullSnap = (messages) => ({
        configured: true,
        machines: [
          { id: 'mac-local', name: 'Mac', isLocal: true, shareable: true },
          { id: 'wsl-remote', name: 'WSL', isLocal: false, shareable: true },
        ],
        agents: [mac, ...wslAgents],
        messages,
      });
      const localOnlySnap = (messages) => ({
        configured: true,
        machines: [{ id: 'mac-local', name: 'Mac', isLocal: true, shareable: true }],
        agents: [mac],
        messages,
      });
      const raf = window.requestAnimationFrame;
      const countFlights = () => svg.querySelectorAll('.orrery-comet-flight').length;
      const clearFlights = () => svg.querySelectorAll('.orrery-comet-flight,.orrery-comet-ripple').forEach(n => n.remove());
      window.requestAnimationFrame = cb => {
        if (cb.name === 'animateFlight') return 0;
        return raf(cb);
      };
      fixture.setEnabled(true);
      fixture.setLiveOnly(true);
      document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: [mac] } }));
      document.dispatchEvent(new CustomEvent('oc:stage-agent', { detail: { name: 'ProOpus' } }));
    """

    try:
        reset_page()
        telemetry_reconnect = cdp.eval(
            f"(async () => {{ {common}\n"
            r"""
              try {
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                const initial = countFlights();

                fixture.setLiveSnapshot(localOnlySnap([]));
                await settle();
                const disconnect = countFlights();

                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                const reconnectSameIds = countFlights();
                clearFlights();

                fixture.setLiveSnapshot(localOnlySnap([]));
                await settle();
                fixture.setLiveSnapshot(fullSnap([...makeOut('peer-edge-wsl-reid', oldSec), ...oldIncoming]));
                await settle();
                const reconnectNewOldIds = countFlights();
                clearFlights();

                const freshMsg = {
                  id: 'peer-edge-wsl-fresh-0',
                  sender_party: mac, recipients: [wslAgents[0]], shareable: true,
                  delivery_state: 'delivered', resolution_state: 'resolved',
                  subject: 'Fresh task', created_ts: nowSec(), delivered_at: nowSec(),
                };
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming, freshMsg]));
                await settle();
                const freshWhileConnected = countFlights();
                clearFlights();

                const staleWhileConnectedMsg = {
                  id: 'peer-edge-wsl-stale-live',
                  sender_party: mac, recipients: [wslAgents[1]], shareable: true,
                  delivery_state: 'delivered', resolution_state: 'resolved',
                  subject: 'Stale task', created_ts: oldSec, delivered_at: oldSec,
                };
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming, freshMsg, staleWhileConnectedMsg]));
                await settle();
                const staleWhileConnected = countFlights();
                clearFlights();

                // Message temporarily disappears and returns while WSL stays connected.
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming, freshMsg]));
                await settle();
                const flapSameId = countFlights();
                clearFlights();

                // Burst of 8 genuinely fresh messages in one poll is capped at MAX_COMETS (6).
                const freshBurst = makeOut('peer-edge-wsl-burst', nowSec());
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming, freshMsg, ...freshBurst]));
                await settle();
                const burstCapped = countFlights();
                clearFlights();

                return {
                  initial, disconnect, reconnectSameIds, reconnectNewOldIds,
                  freshWhileConnected, staleWhileConnected, flapSameId, burstCapped,
                };
              } finally {
                window.requestAnimationFrame = raf;
              }
            })()"""
        )

        reset_page()
        telemetry_boot_offline = cdp.eval(
            f"(async () => {{ {common}\n"
            r"""
              try {
                fixture.setLiveSnapshot(localOnlySnap([]));
                await settle();
                const bootOffline = countFlights();

                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                const firstConnect = countFlights();
                clearFlights();

                const freshMsg = {
                  id: 'peer-edge-wsl-after-boot',
                  sender_party: mac, recipients: [wslAgents[0]], shareable: true,
                  delivery_state: 'delivered', resolution_state: 'resolved',
                  subject: 'After boot', created_ts: nowSec(), delivered_at: nowSec(),
                };
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming, freshMsg]));
                await settle();
                const freshAfterConnect = countFlights();
                clearFlights();

                return { bootOffline, firstConnect, freshAfterConnect };
              } finally {
                window.requestAnimationFrame = raf;
              }
            })()"""
        )

        reset_page()
        network_peer_mini = cdp.eval(
            f"(async () => {{ {common}\n"
            r"""
              try {
                document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'network', depth: 2, mailLinks: 'keep' } }));
                await settle();
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                const initial = countFlights();

                fixture.setLiveSnapshot(localOnlySnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                const agentsDropped = countFlights();

                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming]));
                await settle();
                const reconnect = countFlights();
                clearFlights();

                const freshMsg = {
                  id: 'peer-edge-wsl-net-fresh',
                  sender_party: mac, recipients: [wslAgents[0]], shareable: true,
                  delivery_state: 'delivered', resolution_state: 'resolved',
                  subject: 'Net fresh', created_ts: nowSec(), delivered_at: nowSec(),
                };
                fixture.setLiveSnapshot(fullSnap([...oldOutgoing, ...oldIncoming, freshMsg]));
                await settle();
                const freshWhileConnected = countFlights();
                clearFlights();

                return { initial, agentsDropped, reconnect, freshWhileConnected };
              } finally {
                window.requestAnimationFrame = raf;
              }
            })()"""
        )
    finally:
        reset_page()

    assert telemetry_reconnect == {
        "initial": 0,
        "disconnect": 0,
        "reconnectSameIds": 0,
        "reconnectNewOldIds": 0,
        "freshWhileConnected": 1,
        "staleWhileConnected": 0,
        "flapSameId": 0,
        "burstCapped": 6,
    }
    assert telemetry_boot_offline == {
        "bootOffline": 0,
        "firstConnect": 0,
        "freshAfterConnect": 1,
    }
    assert network_peer_mini == {
        "initial": 0,
        "agentsDropped": 0,
        "reconnect": 0,
        "freshWhileConnected": 1,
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
