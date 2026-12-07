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

from test_peer_graph import CHROMIUM, _free_port, _MiniCDP, _QuietHandler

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
  window.OrreryNetworkCore = {
    defaults: { NSIZE: 13, L: 110, LWMUL: 1 },
    createDefs(svg) { svg.appendChild(el('defs')); },
    buildElements(svg, gmap, edges, spawn, options) {
      const out = { node: new Map(), edge: [], badge: [] };
      for (const [name, g] of gmap) {
        const grp = options.render(name, g);
        svg.appendChild(grp);
        out.node.set(name, { grp });
      }
      return out;
    },
    step() { return 0.05; },
    separateNodes() { return 0; },
    paint() {},
    fit() { return { k: 1, vx: 0, vy: 0 }; },
  };
  window.OrreryNetworkNode = {
    render(name, g) {
      const grp = el('g', { class: 'node run' });
      grp.appendChild(el('circle', { class: 'ring', r: '13' }));
      grp.appendChild(el('circle', { class: 'orrery-hit', r: '14' }));
      const label = el('text', { y: '29', 'text-anchor': 'middle' });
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
          const arrived = {
            flights: svg.querySelectorAll('.orrery-comet-flight').length,
            ripples: svg.querySelectorAll('.orrery-comet-ripple').length,
            annot: [...svg.querySelectorAll('.annot-lab')].map(node => node.textContent),
            arrivalClass: Boolean(svg.querySelector('.annot-lab.orrery-caption-arrival')),
          };
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          const repainted = {
            annot: [...svg.querySelectorAll('.annot-lab')].map(node => node.textContent),
            arrivalClass: Boolean(svg.querySelector('.annot-lab.orrery-caption-arrival')),
          };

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
    assert result["arrived"]["arrivalClass"] is True
    assert result["arrived"]["annot"] == ["SenderRole", "Telemetry arrival subject"]
    assert result["repainted"] == {
        "annot": ["SenderRole", "Telemetry arrival subject"],
        "arrivalClass": True,
    }
    assert result["cleared"] == ["SenderRole", "RecipientRole"]
