"""Real-mouse tests for the Telemetry mini graph: node click, drag, pan, fit, caption colour.

The page is the real cockpit, served with the real telemetry network_core.js /
network_node.js / network_graph.css when that checkout is available. Mouse
input goes through CDP Input.dispatchMouseEvent, so the browser synthesises the
same pointerdown/pointerup/click sequence as a person.
"""
from __future__ import annotations

import base64
import functools
import json
import os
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
from tools.browser_startup import chrome_command  # noqa: E402

BRIDGE = Path(__file__).resolve().parents[1]
PORTRAIT_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAA6ElEQVR4nO2XvRHCMAyFBZchGIaCUShSc5QeIWUudQpGoWAYtoAOQmJJT7KNjyOvSs6W3hcpyg/RqsraeILut8uDW9vtj6ac8GbJNAVmW8ocjVMBvOZovAiQao7kYQFymWv5ogC5zaW8C4BS5lz+xhJ8aLvX8XUM5vWYoDGcJ/ecQwClyx/zgStQSjDAvKfWc04fz+pvtYDo/Z74nRb8B4D1Y8KrqQ9cgT4M1Ich+97qLYiWnBvH6VWdu5N5nWjZZrbnCAQn1FwEkCA4EM6YM1cBNAhU0nSpN2HqaGrx0BR4IZC46n9Gq560C3bxKOJlRQAAAABJRU5ErkJggg=="
)


def _find_telemetry_dashboard() -> Path | None:
    env_dir = os.environ.get("ORRERY_TELEMETRY_DIR")
    candidates = []
    if env_dir:
        candidates.append(Path(env_dir) / "dashboard")
    candidates.append(BRIDGE.parents[1].parent / "orrery-telemetry" / "dashboard")
    try:
        common = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=BRIDGE.parent, text=True, stderr=subprocess.DEVNULL,
        ).strip()
        if common:
            candidates.append(Path(common).resolve().parent.parent / "orrery-telemetry" / "dashboard")
    except Exception:
        pass
    for candidate in candidates:
        if (candidate / "network_core.js").is_file() and (candidate / "network_node.js").is_file():
            return candidate
    return None


ASSETS = _find_telemetry_dashboard()
pytestmark = [
    pytest.mark.skipif(not CHROMIUM and not os.environ.get("ORRERY_TEST_CDP_URL"), reason="chromium binary not found"),
    pytest.mark.skipif(ASSETS is None, reason="orrery-telemetry/dashboard assets not found"),
]


class _Handler(_QuietHandler):
    def do_GET(self):
        if self.path.startswith("/cockpit-assets/"):
            self.path = self.path.replace("/cockpit-assets/", "/assets/", 1)
        if "portrait" in self.path:
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(PORTRAIT_PNG)))
            self.end_headers()
            self.wfile.write(PORTRAIT_PNG)
            return
        if self.path.startswith("/telemetry/static/"):
            name = self.path.rsplit("/", 1)[-1]
            path = ASSETS / name
            if path.is_file():
                body = path.read_bytes()
                ctype = "text/css" if name.endswith(".css") else "application/javascript"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        return super().do_GET()


def _configure_page(cdp):
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    cdp.call("Page.addScriptToEvaluateOnNewDocument", source=(
        "localStorage.setItem('oc-mini-view','telemetry');"
        "localStorage.setItem('oc-mini-graph-height','480');"
        "localStorage.setItem('oc-settings-peer-preview','0');"
    ))


@pytest.fixture(scope="module")
def browser():
    httpd = socketserver.TCPServer(
        ("127.0.0.1", 0), functools.partial(_Handler, directory=str(BRIDGE))
    )
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    endpoint = os.environ.get("ORRERY_TEST_CDP_URL")
    if endpoint:
        request = urllib.request.Request(endpoint + "/json/new", method="PUT")
        with urllib.request.urlopen(request, timeout=5) as response:
            target = json.load(response)
        cdp = _MiniCDP(target["webSocketDebuggerUrl"])
        try:
            _configure_page(cdp)
            cdp.call("Emulation.setDeviceMetricsOverride", width=1500, height=1000, deviceScaleFactor=1, mobile=False)
            yield cdp, f"http://127.0.0.1:{httpd.server_address[1]}"
        finally:
            cdp.close()
            urllib.request.urlopen(endpoint + "/json/close/" + target["id"], timeout=5).close()
            httpd.shutdown()
            httpd.server_close()
        return
    cdp_port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-telemetry-pointer-")
    proc = subprocess.Popen(
        chrome_command(CHROMIUM, user_dir, cdp_port, window_size="1500,1000"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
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
    _configure_page(cdp)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield cdp, base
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


def _open(cdp, base, query="?peer_preview=0"):
    cdp.call("Page.navigate", url=f"{base}/cockpit.html{query}")
    deadline = time.time() + 20
    while time.time() < deadline:
        if cdp.eval(
            "document.readyState === 'complete' && Boolean(window.OrreryNetworkNode)"
            " && Boolean(window.OrreryRail)"
        ):
            break
        time.sleep(0.1)
    else:
        raise AssertionError("cockpit did not finish loading")
    cdp.eval(
        "document.querySelectorAll('.flight-guide,.flight-ring,.flight-here,.flight-cover')"
        ".forEach(el => el.remove());"
        "new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


def _show_agents(cdp, agents, depth=3, wait_ms=450):
    return cdp.eval(
        """(async () => {
          const agents = %s;
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: %d, mailLinks: 'keep' } }));
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          await new Promise(r => setTimeout(r, %d));
          const svg = document.getElementById('orrery');
          return {
            nodes: [...svg.querySelectorAll('[data-telemetry-node]')].map(n => n.getAttribute('data-telemetry-node')),
            remote: [...svg.querySelectorAll('[data-telemetry-node][data-peer-remote="1"]')].map(n => n.getAttribute('data-telemetry-node')),
            k: svg.viewBox.baseVal.width ? svg.clientWidth / svg.viewBox.baseVal.width : 0,
          };
        })()""" % (json.dumps(agents), depth, wait_ms)
    )


def _node_center(cdp, name):
    return cdp.eval(
        """(() => {
          const node = document.querySelector('[data-telemetry-node="%s"]');
          if (!node) return null;
          const image = node.querySelector('image.pimg');
          const target = image && getComputedStyle(image).display !== 'none'
            ? image : (node.querySelector('.ring') || node);
          const r = target.getBoundingClientRect();
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
        })()""" % name
    )


def _portrait(cdp, name):
    return cdp.eval(
        """(() => {
          const node = document.querySelector('[data-telemetry-node="%s"]');
          if (!node) return null;
          const image = node.querySelector('image.pimg');
          return image ? {
            href: image.getAttribute('href') || image.getAttribute('xlink:href') || '',
            display: getComputedStyle(image).display,
            failed: image.classList.contains('failed'),
            width: image.getBBox ? image.getBBox().width : 0,
            hit: (() => {
              const r = image.getBoundingClientRect();
              const el = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
              return el && el.closest('[data-telemetry-node]') ? 'node' : (el && el.tagName || 'none');
            })(),
          } : null;
        })()""" % name
    )


def _click(cdp, x, y):
    cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y,
             button="left", buttons=1, clickCount=1)
    cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y,
             button="left", buttons=0, clickCount=1)
    time.sleep(0.2)


def test_a_real_mouse_click_opens_a_local_node(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    shown = _show_agents(cdp, [
        {"name": "Alpha", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
        {"name": "Beta", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
    ])
    assert "Alpha" in shown["nodes"]
    portrait = _portrait(cdp, "Alpha")
    assert portrait and portrait["display"] != "none", portrait
    assert portrait["failed"] is False and portrait["width"] > 0, portrait
    assert portrait["hit"] == "node", portrait
    center = _node_center(cdp, "Alpha")
    assert center, "Alpha node is missing"
    cdp.eval(
        "window.__activations = [];"
        "document.addEventListener('oc:filter-agent', e => __activations.push(e.detail && e.detail.agent));"
    )
    _click(cdp, center["x"], center["y"])
    activations = cdp.eval("window.__activations")
    # activateAgent dispatches one, and jumpToAgent/selectAgent dispatches the
    # second for the same single click.
    assert activations == ["Alpha", "Alpha"], activations


def test_a_real_mouse_click_opens_a_remote_node(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=1")
    shown = _show_agents(cdp, [
        {"name": "Alpha", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
    ])
    assert shown["remote"], "peer fixture did not render a remote machine node"
    remote = shown["remote"][0]
    portrait = _portrait(cdp, remote)
    assert portrait and portrait["display"] != "none", portrait
    assert portrait["failed"] is False and portrait["width"] > 0, portrait
    assert portrait["hit"] == "node", portrait
    center = _node_center(cdp, remote)
    assert center, f"remote node {remote} is missing"
    cdp.eval(
        "window.__peerSelects = [];"
        "document.addEventListener('oc:peer-graph-select', e => __peerSelects.push(e.detail && e.detail.party_key));"
    )
    _click(cdp, center["x"], center["y"])
    selects = cdp.eval("window.__peerSelects")
    assert len(selects) == 1, selects


def test_mail_only_roster_badges(browser):
    cdp, base = browser
    _open(cdp, base)
    labels = {"dot": "OpenAI dot", "muse": "Meta Muse", "chatgpt": "ChatGPT"}
    agents = [{"name": name, "program": "orrery-" + kind, "running": True, "annot": {}}
              for name, kind in zip(["BlueLake", "RedPine", "MintHill"], labels)]
    cdp.eval("liveRosterAgents=" + json.dumps(agents) + ";renderRoster()")
    logos = cdp.eval("""(async () => Promise.all(liveRosterAgents.map(async a => {
      const img = tiles.get(a.name).querySelector('.provider-logo');
      await img.decode();
      return [img.alt, img.getAttribute('src')];
    })))()""")
    assert logos == [[label, f"cockpit-assets/{kind}.svg"] for kind, label in labels.items()]


@pytest.mark.parametrize("remote,source", [(False, "graph"), (True, "graph"),
                                           (False, "row"), (True, "row"), (False, "palette")])
@pytest.mark.parametrize("local_kind,peer_kind", [("dot", "muse"), ("chatgpt", "chatgpt")])
def test_mail_only_agent_click(browser, remote, source, local_kind, peer_kind):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=" + str(int(remote)))
    agents = [{"name": "AmberFixture", "program": "orrery-" + local_kind, "provider": local_kind,
               "terminal": False, "running": True, "act_state": "wait", "annot": {}}]
    cdp.eval("liveRosterAgents=" + json.dumps(agents) + ";renderRoster()")
    if remote:
        cdp.eval("""(() => {
          const snap=OrreryPeerFixture.snapshot();
          for(const a of snap.agents)if(a.isLocal===false)
            Object.assign(a,{program:'orrery-%s',provider:'%s',running:true});
          OrreryPeerFixture.setLiveSnapshot(snap);
        })()""" % (peer_kind, peer_kind))
    shown = _show_agents(cdp, agents)
    node = shown["remote"][0] if remote else "AmberFixture"
    name = node.split("@")[0]
    if source == "graph":
        center = _node_center(cdp, node)
    else:
        target = "tiles.get('AmberFixture')"
        if remote:
            cdp.eval("rosterFilter.value=" + json.dumps(name) + ";renderPeerRoster(currentAgents)")
            target = "document.querySelector('.agent.peer-agent')"
        elif source == "palette":
            cdp.eval("openPalette()")
            target = "paletteResults.querySelector('.palette-row')"
        center = cdp.eval(f"""(() => {{
            const el={target};el.scrollIntoView();
            const r=el.getBoundingClientRect();return {{x:r.x+r.width/2,y:r.y+r.height/2}};
        }})()""")
    _click(cdp, center["x"], center["y"])
    state = cdp.eval("""({mail:document.querySelector('.mail-filter-summary').textContent,
                         tabs:remoteTabs.size, empty:terminalLessAgent, jump:pendingJump})""")
    assert name in state["mail"], state
    assert not state["tabs"] and not state["empty"] and not state["jump"], state


@pytest.mark.parametrize("demo", [False, True])
@pytest.mark.parametrize("kind", ["muse", "chatgpt"])
def test_narrow_mail_only_without_peers(browser, demo, kind):
    cdp, base = browser
    init = cdp.call("Page.addScriptToEvaluateOnNewDocument", source="""
        window.OrreryDemoBootstrap={on:%s,words:[],identity:{users:['FixtureUser'],hosts:[]}};
    """ % json.dumps(demo))
    try:
        cdp.call("Emulation.setDeviceMetricsOverride", width=900, height=850, deviceScaleFactor=1, mobile=False)
        _open(cdp, base, "?peer_preview=0")
        cdp.eval("""liveRosterAgents=[{name:'AmberFixture',program:'orrery-%s',provider:'%s',
            terminal:false,running:true,act_state:'wait',annot:{}}];renderRoster()""" % (kind, kind))
        if demo:
            assert cdp.eval("document.documentElement.dataset.demo==='on'")
        assert cdp.eval("document.querySelector('.mail-phone-launcher').hidden")
        def press(target):
            point = cdp.eval(f"""(() => {{const r={target}.getBoundingClientRect();
                return {{x:r.x+r.width/2,y:r.y+r.height/2}}}})()""")
            _click(cdp, point["x"], point["y"])
        press("tiles.get('AmberFixture')")
        assert cdp.eval("document.querySelector('.mail-filter-summary').textContent.includes('AmberFixture')")
        cdp.eval("document.dispatchEvent(new Event('oc:peer-preview-data'))")
        assert cdp.eval("document.querySelector('#mailRail.mail-phone-open')?.offsetWidth===900")
        press("document.querySelector('.mail-phone-close')")
        assert cdp.eval("!document.querySelector('.mail-phone-open') && document.activeElement===tiles.get('AmberFixture')")
    finally:
        cdp.call("Page.removeScriptToEvaluateOnNewDocument", identifier=init["identifier"])
        cdp.call("Emulation.setDeviceMetricsOverride", width=1500, height=1000, deviceScaleFactor=1, mobile=False)


def test_dragging_a_node_moves_it_without_opening_a_pane(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    _show_agents(cdp, [
        {"name": "Alpha", "provider": "openai", "running": True, "act_state": "work", "annot": {"role": ""}},
    ])
    ready = cdp.eval("""(async()=>{
      const arc=document.querySelector('[data-telemetry-node="Alpha"] .motion-ring');
      const center=element=>{
        const {left,top,width,height}=element.getBoundingClientRect();
        return [left+width/2,top+height/2];
      };
      window.workingRingOffset=()=>{
        const sprite=document.querySelector('#miniGraphViewport .telemetry-ring-sprite[src]:not([hidden])');
        if(!arc.hasAttribute('data-composited-motion')||!sprite?.naturalWidth)return null;
        const [x,y]=center(arc),[sx,sy]=center(sprite);
        return Math.hypot(x-sx,y-sy);
      };
      for(let frame=0;frame<60;frame++){
        const offset=workingRingOffset();
        if(offset!==null)return offset;
        await new Promise(requestAnimationFrame);
      }
      return null;
    })()""")
    assert ready is not None and ready < 0.25, ready
    center = _node_center(cdp, "Alpha")
    cdp.eval(
        "window.__activations = 0;"
        "document.addEventListener('oc:filter-agent', () => __activations++);"
    )
    before = cdp.eval("document.querySelector('[data-telemetry-node=\"Alpha\"]').getAttribute('transform')")
    cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=center["x"], y=center["y"],
             button="left", buttons=1, clickCount=1)
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=center["x"] + 28, y=center["y"] + 18,
             button="left", buttons=1)
    dragging_offset = cdp.eval("workingRingOffset()")
    cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=center["x"] + 28, y=center["y"] + 18,
             button="left", buttons=0, clickCount=1)
    time.sleep(0.25)
    after = cdp.eval("document.querySelector('[data-telemetry-node=\"Alpha\"]').getAttribute('transform')")
    activations = cdp.eval("window.__activations")
    assert after != before, (before, after)
    assert activations == 0, activations
    assert dragging_offset is not None and dragging_offset < 0.25, dragging_offset


@pytest.mark.parametrize("finish", ["release", "cancel", "fullscreen"])
def test_drag_focus_tracks_direct_neighbors_until_release(browser, finish):
    cdp, base = browser
    _open(cdp, base)
    agents = [
        {"name": name, "parent_agent": parent, "provider": "openai", "running": True}
        for name, parent in [("Root", ""), ("Hub", "Root"), ("Leaf", "Hub"), ("Far", "Leaf")]
    ]
    _show_agents(cdp, agents)
    if finish == "fullscreen":
        assert cdp.eval("""(async()=>{
          OrreryRail.openFullGraph();
          await new Promise(r=>setTimeout(r,350));
          return !!document.querySelector('#planetariumOverlay.on #orrery.telemetry-physics');
        })()""")
    cdp.eval("""(()=>{
      const svg=document.getElementById('orrery');
      svg.addEventListener('pointerdown',e=>window.dragId=e.pointerId,{once:true});
      window.readFocus=()=>({
        active:svg.classList.contains('focus'),
        nodes:[...svg.querySelectorAll('[data-telemetry-node].hl')].map(n=>n.dataset.telemetryNode).sort(),
        edges:svg.querySelectorAll('.edge.hl').length,
        badges:svg.querySelectorAll('.edge-count.hl').length
      });
    })()""")
    point = _node_center(cdp, "Hub")
    x, y = point["x"], point["y"]
    idle = {"active": False, "nodes": [], "edges": 0, "badges": 0}
    cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", buttons=1, clickCount=1)
    try:
        assert cdp.eval("readFocus()") == idle
        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=x+20, y=y+10, button="left", buttons=1)
        expected = {"active": True, "nodes": ["Hub", "Leaf", "Root"], "edges": 2, "badges": 0}
        assert cdp.eval("readFocus()") == expected
        cdp.eval("""document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[
          {id:810,sender:'Hub',recipients:['Leaf'],subject:'Update',body_md:''},
          {id:811,sender:'Leaf',recipients:['Far'],subject:'Update',body_md:''}
        ]}}))""")
        _show_agents(cdp, agents)
        assert cdp.eval("readFocus()") == dict(expected, edges=3, badges=1)
        if finish == "cancel":
            cdp.eval("document.getElementById('orrery').dispatchEvent(new PointerEvent('pointercancel',{pointerId:dragId}))")
            assert cdp.eval("readFocus()") == idle
    finally:
        cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=x+20, y=y+10, button="left", buttons=0, clickCount=1)
    assert cdp.eval("readFocus()") == idle


def test_dragging_the_background_pans_the_view(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    _show_agents(cdp, [
        {"name": "Alpha", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
    ])
    point = cdp.eval(
        """(() => {
          const svg = document.getElementById('orrery');
          const r = svg.getBoundingClientRect();
          for (let x = r.x + 12; x < r.right - 12; x += 14) {
            for (let y = r.y + 12; y < r.bottom - 12; y += 14) {
              const el = document.elementFromPoint(x, y);
              if (el && svg.contains(el) && !el.closest('.node,.edge-hit,.edge')) return { x, y };
            }
          }
          return null;
        })()"""
    )
    assert point, "no empty graph background to pan"
    before = cdp.eval("document.getElementById('orrery').getAttribute('viewBox')")
    cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=point["x"], y=point["y"],
             button="left", buttons=1, clickCount=1)
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=point["x"] + 30, y=point["y"] + 25,
             button="left", buttons=1)
    panning = cdp.eval("document.getElementById('orrery').classList.contains('is-panning')")
    cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=point["x"] + 30, y=point["y"] + 25,
             button="left", buttons=0, clickCount=1)
    after = cdp.eval("document.getElementById('orrery').getAttribute('viewBox')")
    assert panning is True
    assert after != before, (before, after)


def test_auto_fit_caps_one_and_two_node_graphs_like_ten(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    measured = {}
    for n in (1, 2, 10):
        agents = [
            {"name": f"Agent{i:02d}", "provider": "openai", "running": True,
             "act_state": "wait", "annot": {"role": ""}}
            for i in range(1, n + 1)
        ]
        measured[n] = _show_agents(cdp, agents, depth=3, wait_ms=500)["k"]
    assert 0.70 < measured[10] <= 0.805, measured
    assert abs(measured[1] - 0.8) < 0.02, measured
    assert abs(measured[2] - 0.8) < 0.02, measured


def test_arrival_subject_is_amber_on_role_and_roleless_nodes(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    _show_agents(cdp, [
        {"name": "Sender", "provider": "openai", "running": True, "act_state": "work", "annot": {"role": "SenderRole"}},
        {"name": "Plain", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
    ])
    # Mirror Telemetry's SVG role colour while testing the HTML subject.
    cdp.eval(
        "(() => {"
        "const style = document.createElement('style');"
        "style.textContent = ':is(#net,.miniorrery.telemetry-physics) .node .annot-lab{fill:rgb(154,147,132)}';"
        "document.head.appendChild(style);"
        "})()"
    )
    result = cdp.eval(
        r"""(async () => {
          window.__flights = [];
          const raf = window.requestAnimationFrame;
          window.requestAnimationFrame = cb => {
            if (cb.name === 'animateFlight') { __flights.push(cb); return 0; }
            return raf(cb);
          };
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
            { id: 7801, sender: 'Sender', recipients: ['Plain'], subject: 'Build done', ts: Date.now() / 1000 },
            { id: 7802, sender: 'Plain', recipients: ['Sender'], subject: 'Build done', ts: Date.now() / 1000 },
          ] } }));
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          __flights.splice(0).forEach(cb => cb(10000));
          __flights.splice(0).forEach(cb => cb(11700));
          await new Promise(r => setTimeout(r, 250));
          const arrivals = [...document.querySelectorAll('#miniGraphViewport .graph-arrival-caption:not([hidden])')];
          const colors = arrivals.map(node => getComputedStyle(node).color);
          const subjects = arrivals.map(node => node.textContent);
          window.requestAnimationFrame = raf;
          return { colors, subjects };
        })()"""
    )
    assert result["subjects"] == ["Build done", "Build done"], result
    assert result["colors"] == ["rgb(242, 182, 90)", "rgb(242, 182, 90)"], result


def test_every_portrait_clip_path_resolves_after_mixed_updates(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    result = cdp.eval(
        r"""(async () => {
          const settle = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const alpha = { name: 'Alpha', provider: 'openai', running: true, act_state: 'wait', annot: { role: '' } };
          const beta = { name: 'Beta', provider: 'openai', running: true, act_state: 'wait', annot: { role: '' } };
          const gamma = { name: 'Gamma', provider: 'openai', running: true, act_state: 'wait', annot: { role: '' } };
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'telemetry', depth: 3, mailLinks: 'keep' } }));
          for (let round = 0; round < 6; round++) {
            const agents = [
              { ...beta, act_state: round % 2 ? 'work' : 'wait' },
              alpha,
              gamma,
            ];
            document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents } }));
            await settle();
            await new Promise(r => setTimeout(r, 120));
          }
          const svg = document.getElementById('orrery');
          const images = [...svg.querySelectorAll('image.pimg')];
          const refs = images.map(image => {
            const match = /^url\(#(.+)\)$/.exec(image.getAttribute('clip-path') || '');
            const id = match ? match[1] : '';
            const clip = id ? document.getElementById(id) : null;
            return {
              id,
              exists: Boolean(clip && clip.tagName && clip.tagName.toLowerCase() === 'clippath'),
              pointsToImageSize: Boolean(clip && clip.querySelector('circle') &&
                Number(clip.querySelector('circle').getAttribute('r')) > 0),
            };
          });
          const ids = refs.map(ref => ref.id).filter(Boolean);
          return {
            images: images.length,
            refs,
            missing: refs.filter(ref => !ref.exists).length,
            duplicates: [...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))],
          };
        })()"""
    )
    assert result["images"] >= 1, result
    assert result["missing"] == 0, result
    assert result["duplicates"] == [], result
    assert all(ref["pointsToImageSize"] for ref in result["refs"]), result


def test_ring_click_still_works_with_portrait_hit_targets(browser):
    cdp, base = browser
    _open(cdp, base, "?peer_preview=0")
    _show_agents(cdp, [
        {"name": "Alpha", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
        {"name": "Beta", "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}},
    ])
    cdp.eval(
        "window.__filters = [];"
        "document.addEventListener('oc:filter-agent', e => __filters.push(e.detail && e.detail.agent));"
    )
    ring = cdp.eval(
        """(() => {
          const r = document.querySelector('[data-telemetry-node="Alpha"] .ring').getBoundingClientRect();
          return { x: r.x + 1.5, y: r.y + r.height / 2 };
        })()"""
    )
    _click(cdp, ring["x"], ring["y"])
    filters = cdp.eval("window.__filters")
    assert filters == ["Alpha", "Alpha"], filters


def _drag(cdp, center):
    cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=center["x"], y=center["y"],
             button="left", buttons=1, clickCount=1)
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=center["x"] + 20, y=center["y"] + 12,
             button="left", buttons=1)


def _release(cdp, center):
    cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=center["x"] + 20, y=center["y"] + 12,
             button="left", buttons=0, clickCount=1)


def test_only_the_keyboard_draws_a_focus_ring_on_a_node(browser):
    cdp, base = browser
    _open(cdp, base)
    _show_agents(cdp, [
        {"name": name, "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}}
        for name in ("Alpha", "Beta")
    ])
    focused = """(() => {
      const node = document.activeElement;
      return [node.dataset.telemetryNode || null, getComputedStyle(node).outlineStyle];
    })()"""
    center = _node_center(cdp, "Alpha")
    _drag(cdp, center)
    dragged = cdp.eval(focused)
    _release(cdp, center)
    assert dragged == ["Alpha", "none"], dragged

    for modifiers in (0, 8):  # Tab away from the node, then Shift+Tab back to it.
        for kind in ("keyDown", "keyUp"):
            cdp.call("Input.dispatchKeyEvent", type=kind, key="Tab", code="Tab",
                     windowsVirtualKeyCode=9, modifiers=modifiers)
    name, outline = cdp.eval(focused)
    assert name == "Alpha" and outline != "none", (name, outline)


def test_faded_portraits_do_not_show_the_initials_beneath_them(browser):
    cdp, base = browser
    _open(cdp, base)
    names = ["Alpha", "Beta", "Gamma"]
    _show_agents(cdp, [
        {"name": name, "provider": "openai", "running": True, "act_state": "wait", "annot": {"role": ""}}
        for name in names
    ])
    cdp.eval("""(() => {
      const real = window.fetch;
      const similarity = {version: '1', eligible: %s, pairs: [['Alpha', 'Beta', .3]]};
      window.fetch = (url, options) => String(url).includes('similarity=only')
        ? Promise.resolve(new Response(JSON.stringify({similarity}), {status: 200}))
        : real(url, options);
      return true;
    })()""" % json.dumps(names))
    faces = """(() => Object.fromEntries(%s.map(name => {
      const node = document.querySelector(`[data-telemetry-node="${name}"]`);
      return [name, [Number(getComputedStyle(node.querySelector('.pimg')).opacity),
        getComputedStyle(node.querySelector('.mini-initial')).visibility]];
    })))()""" % json.dumps(names)
    center = _node_center(cdp, "Alpha")
    _drag(cdp, center)
    try:
        deadline = time.time() + 5
        while (shown := cdp.eval(faces))["Gamma"][0] == 1 and time.time() < deadline:
            time.sleep(0.05)
        assert shown["Gamma"][0] < 0.5, shown
        assert {visibility for _, visibility in shown.values()} == {"hidden"}, shown
        cdp.eval("document.querySelector('[data-telemetry-node=\"Gamma\"] .pimg').classList.add('failed')")
        assert cdp.eval(faces)["Gamma"][1] == "visible"
    finally:
        _release(cdp, center)
    assert {visibility for _, visibility in cdp.eval(faces).values()} == {"visible"}
