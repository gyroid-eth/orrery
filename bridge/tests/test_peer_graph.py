"""Tests for multi-machine Mini Graph (Soft hull, cluster physics, and phone support).

Covers:
- Strict privacy filtering (non-shareable machines/agents/messages excluded).
- Delivered-only Mail edge aggregation via OrreryPeerFixture.countsInGraph.
- Typed party_key identity for same-name agents across machines.
- Deterministic cluster physics (intra-machine cohesion + inter-cloud repulsion).
- All four machine boundary styles (soft-hull, orbit-ring, tinted-band, dashed-contour)
  with color + border pattern encoding and no default shape glyph.
- Collision-free cloud label placement clear of nodes, captions, and Mail edges.
- Narrow smartphone viewport default network physics and hierarchy mode switching.
- Real headless Chromium DOM rendering, click selection (`oc:peer-graph-select` /
  `OC.peer.openMailForParty`), and zero-regression guard when OFF or in normal Demo.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
FIXTURE_JS = BRIDGE / "peer_fixture.js"
EFFECTS_JS = BRIDGE / "mail_graph_effects.js"
ORRERY_JS = BRIDGE / "orrery_view.js"
ORRERY_CSS = BRIDGE / "orrery_view.css"
NODE = shutil.which("node")
CHROMIUM = (
    shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    preamble = (
        f"const F = require({json.dumps(str(FIXTURE_JS))});\n"
        f"const E = require({json.dumps(str(EFFECTS_JS))});\n"
        "const PG = E.peerGraph;\n"
    )
    result = subprocess.run(
        [NODE, "-e", preamble + script],
        text=True,
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_js_syntax_and_static_contracts():
    if not NODE:
        pytest.skip("node is not installed")
    for path in (ORRERY_JS, EFFECTS_JS):
        res = subprocess.run([NODE, "--check", str(path)], text=True, capture_output=True, timeout=15)
        assert res.returncode == 0, f"{path.name}: {res.stderr}"
    css = ORRERY_CSS.read_text(encoding="utf-8")
    for token in (
        ".peer-cloud--soft-hull",
        ".peer-cloud-def--soft-hull",
        ".peer-cloud-label--soft-hull",
        ".peer-cloud--orbit-ring",
        ".peer-cloud--tinted-band",
        ".peer-cloud--dashed-contour",
        ".peer-cloud-label-pill",
        ".peer-pattern-dotted",
        ".peer-agent-status-badge",
    ):
        assert token in css


def test_non_shareable_excluded_even_when_given_raw_fixture():
    data = run_node(
        """
        const raw = F.rawFixture({ includeHidden: true });
        const model = PG.buildPeerGraphModel(raw, F);
        const layout = PG.layoutPeerMiniGraph(raw, { cloudStyle: 'soft-hull', phoneGraph: 'network' }, { width: 320, height: 220 }, F);
        console.log(JSON.stringify({
          rawMachines: raw.machines.map(m => m.id),
          modelMachines: model.machines.map(m => m.id),
          cloudMachines: layout.clouds.map(c => c.machineId),
          nodeKeys: [...layout.nodes.keys()],
          nodeNames: [...layout.nodes.values()].map(n => n.agent.name),
          edgeIds: layout.edges.flatMap(e => e.messageIds),
          stats: Object.fromEntries(model.machineStats),
        }));
        """
    )
    assert "inst-privatelab-04" in data["rawMachines"]
    assert "inst-privatelab-04" not in data["modelMachines"]
    assert "inst-privatelab-04" not in data["cloudMachines"]
    assert all("privatelab" not in k for k in data["nodeKeys"])
    assert "VaultWatcher" not in data["nodeNames"]
    assert "syn-mail-10" not in data["edgeIds"]
    assert "inst-privatelab-04" not in data["stats"]
    assert len(data["cloudMachines"]) == 3
    assert len(data["nodeKeys"]) == 8


def test_only_delivered_shareable_messages_count_in_graph_and_updates_live():
    data = run_node(
        """
        F.resetSyntheticState();
        const snap1 = F.visibleSnapshot({ enabled: true });
        const m1 = PG.buildPeerGraphModel(snap1, F);

        // Close an unknown incident: still must NOT appear in graph edges.
        F.applySyntheticAction('close_incident', { id: 'syn-mail-06' }, { enabled: true });
        const snapClosed = F.visibleSnapshot({ enabled: true });
        const mClosed = PG.buildPeerGraphModel(snapClosed, F);

        // Send a new synthetic draft (queued): still must NOT appear in graph edges.
        F.applySyntheticAction('send_draft', {
          recipientKey: 'v1:inst-workstation-02:202',
          text: 'Queued preview check',
        }, { enabled: true });
        const snapQueued = F.visibleSnapshot({ enabled: true });
        const mQueued = PG.buildPeerGraphModel(snapQueued, F);

        // Confirm receipt on syn-mail-06 -> transitions to delivered -> MUST appear in graph edges.
        F.applySyntheticAction('check_receipt', { id: 'syn-mail-06', simulate: 'delivered' }, { enabled: true });
        const snapDelivered = F.visibleSnapshot({ enabled: true });
        const mDelivered = PG.buildPeerGraphModel(snapDelivered, F);

        F.resetSyntheticState();
        console.log(JSON.stringify({
          initialEdges: m1.edges.map(e => ({ a: e.a, b: e.b, count: e.count, ids: e.messageIds })),
          initialTotal: m1.deliveredMessageCount,
          closedEdgeCount: mClosed.edges.length,
          queuedEdgeCount: mQueued.edges.length,
          deliveredEdgeCount: mDelivered.edges.length,
          deliveredIds: mDelivered.edges.flatMap(e => e.messageIds),
        }));
        """
    )
    assert data["initialTotal"] == 4
    assert len(data["initialEdges"]) == 3
    initial_ids = {mid for e in data["initialEdges"] for mid in e["ids"]}
    assert initial_ids == {"syn-mail-01", "syn-mail-02", "syn-mail-03", "syn-mail-04"}
    for excluded in ("syn-mail-05", "syn-mail-06", "syn-mail-07", "syn-mail-08", "syn-mail-09", "syn-mail-10"):
        assert excluded not in initial_ids
    # Closing delivery_unknown or queueing a new message never adds graph edges.
    assert data["closedEdgeCount"] == 3
    assert data["queuedEdgeCount"] == 3
    # Verified receipt promotes syn-mail-06 into the graph.
    assert data["deliveredEdgeCount"] == 4
    assert "syn-mail-06" in data["deliveredIds"]


def test_build_peer_graph_model_excludes_missing_shareable():
    data = run_node(
        """
        const snap = F.visibleSnapshot({ enabled: true });
        const injected = JSON.parse(JSON.stringify(snap));
        injected.messages.push({
          id: 'syn-mail-missing-shareable',
          sender_party: { party: { v: 1, mail_instance_id: 'inst-studio-01', agent_id: '101' }, party_key: 'v1:inst-studio-01:101' },
          recipients: [{ party: { v: 1, mail_instance_id: 'inst-cluster-03', agent_id: '301' }, party_key: 'v1:inst-cluster-03:301' }],
          delivery_state: 'delivered',
          subject: 'Missing shareable flag',
          ts: 1765000010,
        });
        const withFixture = PG.buildPeerGraphModel(injected, F);
        const withoutFixture = PG.buildPeerGraphModel(injected, null);
        console.log(JSON.stringify({
          withIds: withFixture.edges.flatMap(e => e.messageIds),
          withoutIds: withoutFixture.edges.flatMap(e => e.messageIds),
          countWith: withFixture.deliveredMessageCount,
          countWithout: withoutFixture.deliveredMessageCount,
        }));
        """
    )
    assert "syn-mail-missing-shareable" not in data["withIds"]
    assert "syn-mail-missing-shareable" not in data["withoutIds"]
    assert data["countWith"] == 4
    assert data["countWithout"] == 4


def test_same_name_agents_remain_distinct_by_party_key():
    data = run_node(
        """
        const snap = F.visibleSnapshot({ enabled: true });
        const out = PG.layoutPeerMiniGraph(snap, { cloudStyle: 'soft-hull', phoneGraph: 'network' }, { width: 320, height: 220 }, F);
        const atlas = [...out.nodes.values()].filter(n => n.agent.name === 'Atlas');
        const horizon = [...out.nodes.values()].filter(n => n.agent.name === 'HorizonPlannerAlpha');
        console.log(JSON.stringify({
          colliding: [...out.collidingNames].sort(),
          atlas: atlas.map(n => ({ key: n.key, machine: n.machineId, x: n.x, y: n.y })),
          horizon: horizon.map(n => ({ key: n.key, machine: n.machineId, x: n.x, y: n.y })),
        }));
        """
    )
    assert data["colliding"] == ["Atlas", "HorizonPlannerAlpha"]
    assert len(data["atlas"]) == 2
    assert {a["key"] for a in data["atlas"]} == {"v1:inst-studio-01:101", "v1:inst-workstation-02:201"}
    assert len(data["horizon"]) == 2
    assert {h["key"] for h in data["horizon"]} == {"v1:inst-studio-01:103", "v1:inst-cluster-03:302"}
    assert data["atlas"][0]["x"] != data["atlas"][1]["x"] or data["atlas"][0]["y"] != data["atlas"][1]["y"]


def test_network_physics_cohesion_repulsion_and_all_cloud_variants_zero_overlaps():
    data = run_node(
        """
        const snap = F.visibleSnapshot({ enabled: true });
        const results = [];
        for (const cloudStyle of PG.CLOUD_STYLES) {
          for (const spec of [
            { name: 'desktop-network', dims: { width: 320, height: 220, compact: false, mode: 'network' }, prefs: { cloudStyle, phoneGraph: 'network' } },
            { name: 'desktop-hierarchy', dims: { width: 320, height: 220, compact: false, mode: 'hierarchy' }, prefs: { cloudStyle, phoneGraph: 'network' } },
            { name: 'phone-network', dims: { width: 340, height: 260, compact: true }, prefs: { cloudStyle, phoneGraph: 'network' } },
            { name: 'phone-hierarchy', dims: { width: 340, height: 260, compact: true }, prefs: { cloudStyle, phoneGraph: 'hierarchy' } },
          ]) {
            const out = PG.layoutPeerMiniGraph(snap, spec.prefs, spec.dims, F);
            // Independent geometric verification of label collisions & cloud separation.
            const nodeBoxes = [...out.nodes.values()].map(n => PG.nodeFootprint(n, out.metrics));
            const edgeSegs = out.edges.map(e => ({ a: out.nodes.get(e.a), b: out.nodes.get(e.b) }));
            let labelNodeHits = 0, labelEdgeHits = 0, labelCloudHits = 0, labelLabelHits = 0;
            const labelRects = out.clouds.map(c => ({
              left: c.label.x, top: c.label.y,
              right: c.label.x + c.label.width, bottom: c.label.y + c.label.height,
              cloud: c,
            }));
            for (let i = 0; i < labelRects.length; i++) {
              const lr = labelRects[i];
              for (const nb of nodeBoxes) if (PG.rectsOverlap(lr, nb, 0)) labelNodeHits++;
              for (const seg of edgeSegs) if (PG.segmentIntersectsRect(seg.a, seg.b, lr, 0)) labelEdgeHits++;
              const poly = [
                { x: lr.left, y: lr.top }, { x: lr.right, y: lr.top },
                { x: lr.right, y: lr.bottom }, { x: lr.left, y: lr.bottom },
              ];
              for (const other of out.clouds) {
                if (other !== lr.cloud && cloudStyle !== 'soft-hull' && PG.polygonsOverlap(poly, other.collisionPolygon, 0)) labelCloudHits++;
              }
              for (let j = i + 1; j < labelRects.length; j++) {
                if (PG.rectsOverlap(lr, labelRects[j], 0)) labelLabelHits++;
              }
            }
            const nodesAndLabelsOutOfBounds = [...out.nodes.values()].some(n => {
              const fp = PG.nodeFootprint(n, out.metrics);
              return fp.left < 0 || fp.top < 0 || fp.right > out.width || fp.bottom > out.height;
            }) || out.clouds.some(c =>
              c.label.x < 0 || c.label.y < 0 || c.label.x + c.label.width > out.width || c.label.y + c.label.height > out.height
            );
            results.push({
              cloudStyle,
              name: spec.name,
              mode: out.mode,
              patterns: out.clouds.map(c => c.patternId),
              glyphs: out.clouds.map(c => c.glyph),
              hasPath: out.clouds.every(c => Boolean(c.pathD && c.ellipse && c.bandRect)),
              minNodeClusterGap: out.physicsMetrics.minNodeClusterGap,
              intra: out.physicsMetrics.intraMachineMeanDist,
              inter: out.physicsMetrics.interMachineMinCentroidDist,
              labelNodeHits,
              labelEdgeHits,
              labelCloudHits,
              labelLabelHits,
              ownCloudHits: out.clouds.reduce((s, c) => s + (c.label.collisions.ownCloudHit || 0), 0),
              nodesAndLabelsOutOfBounds,
            });
          }
        }
        console.log(JSON.stringify(results));
        """
    )
    assert len(data) == 4
    for row in data:
        tag = f"{row['cloudStyle']}/{row['name']}"
        assert row["hasPath"] is True, tag
        assert set(row["patterns"]) == {"solid", "dashed", "dotted"}, tag
        assert all(glyph == "" for glyph in row["glyphs"]), tag
        assert row["minNodeClusterGap"] >= 14.0, f"{tag} node clusters too close: {row['minNodeClusterGap']}"
        assert row["labelNodeHits"] == 0, f"{tag} cloud label hit node"
        assert row["labelEdgeHits"] == 0, f"{tag} cloud label hit Mail edge"
        assert row["labelCloudHits"] == 0, f"{tag} cloud label hit another cloud"
        assert row["labelLabelHits"] == 0, f"{tag} cloud labels collided"
        if row["cloudStyle"] != "soft-hull":
            assert row["ownCloudHits"] == 0, f"{tag} cloud label touched own cloud border"
        assert row["nodesAndLabelsOutOfBounds"] is False, f"{tag} node/label clipped outside viewBox"
        if "network" in row["name"]:
            assert row["mode"] == "network", tag
            # Same-machine cohesion keeps intra-cluster distance smaller than inter-cluster separation.
            assert row["intra"] < row["inter"] * 0.72, f"{tag}: intra={row['intra']} inter={row['inter']}"
        else:
            assert row["mode"] == "hierarchy", tag


# ── Real headless Chromium DOM & interaction tests ──

class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _cdp_ws_send(sock: socket.socket, payload: str) -> None:
    data = payload.encode("utf-8")
    mask = os.urandom(4)
    header = bytearray([0x81])
    n = len(data)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(n.to_bytes(2, "big"))
    else:
        header.append(0x80 | 127)
        header.extend(n.to_bytes(8, "big"))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    sock.sendall(bytes(header) + masked)


def _cdp_ws_recv(sock: socket.socket) -> str:
    def exact(n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("websocket closed")
            buf.extend(chunk)
        return bytes(buf)

    while True:
        h = exact(2)
        opcode = h[0] & 0x0F
        length = h[1] & 0x7F
        if length == 126:
            length = int.from_bytes(exact(2), "big")
        elif length == 127:
            length = int.from_bytes(exact(8), "big")
        payload = exact(length)
        if opcode == 0x8:
            raise EOFError("close frame")
        if opcode == 0x9:
            # Reply to ping with pong
            _cdp_ws_send(sock, "")
            continue
        if opcode == 0x1:
            return payload.decode("utf-8")


class _MiniCDP:
    def __init__(self, ws_url: str):
        # ws://127.0.0.1:<port>/devtools/page/<id>
        rest = ws_url.split("ws://", 1)[1]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=15)
        key = "dGhlIHNhbXBsZSBub25jZQ=="
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(4096)
        assert b"101 " in resp.splitlines()[0], resp
        self._id = 0

    def call(self, method: str, **params):
        self._id += 1
        cid = self._id
        _cdp_ws_send(self.sock, json.dumps({"id": cid, "method": method, "params": params}))
        while True:
            msg = json.loads(_cdp_ws_recv(self.sock))
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error {method}: {msg['error']}")
                return msg.get("result", {})

    def eval(self, expr: str):
        res = self.call(
            "Runtime.evaluate",
            expression=expr,
            returnByValue=True,
            awaitPromise=True,
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


@pytest.fixture(scope="module")
def browser_harness():
    if not CHROMIUM:
        pytest.skip("chromium binary not found")
    cdp_port = _free_port()
    handler = functools.partial(_QuietHandler, directory=str(BRIDGE))
    # Chromium can open an idle connection while requesting assets on others.
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    http_port = httpd.server_port
    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    user_dir = tempfile.mkdtemp(prefix="orrery-peer-graph-chrome-")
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
                page = next((t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.15)
    assert ws_url, "headless chromium did not expose a CDP target"
    cdp = _MiniCDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    try:
        yield cdp, f"http://127.0.0.1:{http_port}"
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


def _navigate_and_ready(cdp: _MiniCDP, url: str) -> None:
    cdp.call("Page.navigate", url=url)
    deadline = time.time() + 12
    while time.time() < deadline:
        ready = cdp.eval("document.readyState === 'complete' && Boolean(window.OrreryRail && window.OrreryPeerFixture)")
        if ready:
            return
        time.sleep(0.1)
    raise AssertionError(f"Page did not finish loading: {url}")


def test_browser_normal_demo_and_off_have_zero_peer_leakage(browser_harness):
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html?demo=1")
    state = cdp.eval(
        """(() => {
          localStorage.removeItem('oc-settings-peer-preview');
          const svg = document.getElementById('orrery');
          svg.removeAttribute('hidden');
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: [
            { name: 'SoloLead', running: true, act_state: 'work', annot: { role: 'Coordinator' } },
          ] } }));
          return {
            fixtureEnabled: window.OrreryPeerFixture.isEnabled(),
            railPeer: window.OrreryRail.peerGraphState(),
            hasPeerClass: svg.classList.contains('peer-preview-graph'),
            cloudCount: svg.querySelectorAll('.peer-cloud').length,
            text: svg.textContent || '',
          };
        })()"""
    )
    assert state["fixtureEnabled"] is False
    assert state["railPeer"]["enabled"] is False
    assert state["hasPeerClass"] is False
    assert state["cloudCount"] == 0
    for forbidden in ("Workstation", "Cluster", "PrivateLab", "VaultWatcher"):
        assert forbidden not in state["text"]


def test_browser_peer_preview_clouds_selection_variants_and_phone(browser_harness):
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html?peer_preview=1")

    desktop = cdp.eval(
        """(async () => {
          window.OrreryPeerFixture.resetSyntheticState();
          window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
          window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
          const svg = document.getElementById('orrery');
          svg.removeAttribute('hidden');
          document.dispatchEvent(new CustomEvent('oc:peer-preview-changed', { detail: { enabled: true } }));
          await new Promise(requestAnimationFrame);

          const clouds = [...svg.querySelectorAll('.peer-cloud')].map(el => ({
            id: el.dataset.machineId,
            name: el.dataset.machineName,
            style: el.dataset.cloudStyle,
            pattern: el.dataset.patternId,
            rect: el.getBoundingClientRect().toJSON(),
          }));
          const labels = [...svg.querySelectorAll('.peer-cloud-label')].map(el => ({
            id: el.dataset.machineId,
            text: el.querySelector('.peer-cloud-label-text')?.textContent || '',
            aria: el.getAttribute('aria-label') || '',
            rect: el.querySelector('.peer-cloud-label-pill').getBoundingClientRect().toJSON(),
          }));
          const nodes = [...svg.querySelectorAll('.peer-agent')].map(el => ({
            key: el.dataset.partyKey,
            name: el.dataset.agent,
            remote: el.dataset.remote,
            aria: el.getAttribute('aria-label') || '',
          }));
          const edges = [...svg.querySelectorAll('.peer-mail-edge-group')].map(el => ({
            from: el.dataset.edgeFromKey,
            to: el.dataset.edgeToKey,
            count: Number(el.dataset.edgeCount),
          }));

          // Verify clicking remote Atlas fires oc:peer-graph-select & opens remote tab (oc:focus-agent).
          const events = [];
          const onSelect = e => events.push({ type: 'select', key: e.detail?.party_key, isLocal: e.detail?.isLocal });
          const onFocus = e => events.push({ type: 'focus', name: e.detail?.name, isRemote: e.detail?.isRemote });
          document.addEventListener('oc:peer-graph-select', onSelect);
          document.addEventListener('oc:focus-agent', onFocus);
          const remoteAtlas = svg.querySelector('.peer-agent[data-party-key="v1:inst-workstation-02:201"]');
          remoteAtlas.dispatchEvent(new MouseEvent('click', { bubbles: true }));
          document.removeEventListener('oc:peer-graph-select', onSelect);
          document.removeEventListener('oc:focus-agent', onFocus);
          const selectedKeys = [...svg.querySelectorAll('.mini-selection-ring')]
            .map(r => r.closest('.peer-agent')?.dataset.partyKey);

          // Verify clicking Studio Atlas <-> Workstation Atlas same-name edge filters Mail by party_key (P1-5).
          const sameNameEdge = svg.querySelector('.peer-mail-edge-group[data-edge-from-key="v1:inst-studio-01:101"][data-edge-to-key="v1:inst-workstation-02:201"]');
          sameNameEdge.dispatchEvent(new MouseEvent('click', { bubbles: true }));
          const sameNameMailState = window.OrreryMail.state();
          const sameNameSubjects = [...document.querySelectorAll('#mail .mail-subject')].map(el => el.textContent);
          const sameNameFilterText = document.querySelector('.mail-clear-filter span')?.textContent || '';

          // Verify stale non-soft-hull cloudStyle preferences still render Soft Nebula (soft-hull) only.
          const variantStyles = [];
          for (const style of ['orbit-ring', 'tinted-band', 'dashed-contour', 'soft-hull']) {
            window.OrreryPeerFixture.setPreference('cloudStyle', style);
            await new Promise(requestAnimationFrame);
            variantStyles.push({
              style,
              attr: svg.dataset.peerCloudStyle,
              softHullClouds: svg.querySelectorAll('.peer-cloud--soft-hull').length,
              legacyClouds: svg.querySelectorAll('.peer-cloud--' + (style === 'soft-hull' ? 'none' : style)).length,
            });
          }

          // Verify live receipt confirmation adds the 4th delivered edge.
          window.OrreryPeerFixture.applySyntheticAction('check_receipt', { id: 'syn-mail-06', simulate: 'delivered' });
          await new Promise(requestAnimationFrame);
          const edgesAfterConfirm = svg.querySelectorAll('.peer-mail-edge-group').length;
          window.OrreryPeerFixture.resetSyntheticState();

          return {
            state: window.OrreryRail.peerGraphState(),
            clouds,
            labels,
            nodes,
            edges,
            events,
            selectedKeys,
            sameNameMailState,
            sameNameSubjects,
            sameNameFilterText,
            variantStyles,
            edgesAfterConfirm,
            svgText: svg.textContent || '',
          };
        })()"""
    )

    assert desktop["state"]["enabled"] is True
    assert desktop["state"]["cloudStyle"] == "soft-hull"
    assert desktop["state"]["mode"] == "network"
    assert desktop["state"]["viewport"] == "desktop"
    assert len(desktop["clouds"]) == 3
    assert {c["name"] for c in desktop["clouds"]} == {"Studio", "Workstation", "Cluster"}
    assert {c["pattern"] for c in desktop["clouds"]} == {"solid", "dashed", "dotted"}
    assert "PrivateLab" not in desktop["svgText"]
    assert "VaultWatcher" not in desktop["svgText"]
    assert len(desktop["nodes"]) == 8
    assert len(desktop["edges"]) == 3
    assert desktop["edgesAfterConfirm"] == 4
    assert any(e["type"] == "select" and e["key"] == "v1:inst-workstation-02:201" and e["isLocal"] is False for e in desktop["events"])
    assert any(e["type"] == "focus" and e["isRemote"] is True and str(e["name"]).startswith("Atlas@") for e in desktop["events"])
    assert desktop["selectedKeys"] == ["v1:inst-workstation-02:201"]
    assert desktop["sameNameMailState"]["activePair"] is True
    assert desktop["sameNameMailState"]["pairKeys"] == ["v1:inst-studio-01:101", "v1:inst-workstation-02:201"]
    assert desktop["sameNameSubjects"] == ["Verify release build checksums"]
    assert "Studio" in desktop["sameNameFilterText"] and "Workstation" in desktop["sameNameFilterText"]
    for v in desktop["variantStyles"]:
        assert v["attr"] == "soft-hull"
        assert v["softHullClouds"] == 3
        assert v["legacyClouds"] == 0

    # Verify narrow smartphone viewport (390px and 320px): real Mail sheet shows Mini Graph WITHOUT CSS overrides (P1-6).
    for vw, vh in ((390, 844), (320, 700)):
        cdp.call("Emulation.setDeviceMetricsOverride", width=vw, height=vh, deviceScaleFactor=1, mobile=True)
        phone = cdp.eval(
            """(async () => {
              document.querySelector('.flight-close')?.click();
              const launcher = document.querySelector('.mail-phone-launcher');
              const launcherRect = launcher.getBoundingClientRect().toJSON();
              if (!document.getElementById('mailRail').classList.contains('mail-phone-open')) {
                launcher.click();
              }
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              window.dispatchEvent(new Event('resize'));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const vp = document.getElementById('miniGraphViewport');
              const svg = document.getElementById('orrery');
              const vpRect = vp.getBoundingClientRect().toJSON();
              const topAtCenter = document.elementFromPoint(vpRect.left + vpRect.width / 2, vpRect.top + vpRect.height / 2);
              const netState = {
                launcherVisible: !launcher.hidden && launcherRect.width > 0 && launcherRect.height > 0,
                vpWidth: vpRect.width,
                vpHeight: vpRect.height,
                graphHittable: Boolean(topAtCenter && vp.contains(topAtCenter)),
                mode: svg.dataset.peerGraphMode,
                viewport: svg.dataset.peerViewport,
                clouds: svg.querySelectorAll('.peer-cloud').length,
                nodes: svg.querySelectorAll('.peer-agent').length,
                edges: svg.querySelectorAll('.peer-mail-edge-group').length,
              };

              window.OrreryPeerFixture.setPreference('phoneGraph', 'hierarchy');
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const hierState = {
                mode: svg.dataset.peerGraphMode,
                viewport: svg.dataset.peerViewport,
                clouds: svg.querySelectorAll('.peer-cloud').length,
                nodes: svg.querySelectorAll('.peer-agent').length,
                edges: svg.querySelectorAll('.peer-mail-edge-group').length,
              };
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              document.querySelector('.mail-phone-close').click();
              return { netState, hierState };
            })()"""
        )
        assert phone["netState"]["launcherVisible"] is True
        assert phone["netState"]["vpWidth"] > 200 and phone["netState"]["vpHeight"] >= 180
        assert phone["netState"]["graphHittable"] is True
        assert phone["netState"]["mode"] == "network"
        assert phone["netState"]["viewport"] == "phone"
        assert phone["netState"]["clouds"] == 3
        assert phone["netState"]["nodes"] == 8
        assert phone["netState"]["edges"] == 3
        assert phone["hierState"] == {"mode": "hierarchy", "viewport": "phone", "clouds": 3, "nodes": 8, "edges": 3}

    # Verify intermediate width (800px) exposes the launcher when the Mail rail is hidden (P1-6).
    cdp.call("Emulation.setDeviceMetricsOverride", width=800, height=760, deviceScaleFactor=1, mobile=False)
    mid = cdp.eval(
        """(async () => {
          window.dispatchEvent(new Event('resize'));
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const launcher = document.querySelector('.mail-phone-launcher');
          const launcherStyle = getComputedStyle(launcher);
          const launcherRect = launcher.getBoundingClientRect().toJSON();
          launcher.click();
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          const railRect = document.getElementById('mailRail').getBoundingClientRect().toJSON();
          const vpRect = document.getElementById('miniGraphViewport').getBoundingClientRect().toJSON();
          document.querySelector('.mail-phone-close').click();
          return {
            hidden: launcher.hidden,
            display: launcherStyle.display,
            launcherWidth: launcherRect.width,
            railWidth: railRect.width,
            vpHeight: vpRect.height,
          };
        })()"""
    )
    assert mid["hidden"] is False
    assert mid["display"] != "none" and mid["launcherWidth"] > 30
    assert mid["railWidth"] >= 700 and mid["vpHeight"] >= 180


def test_compose_peer_graph_snapshot_preserves_live_local_agents_and_remaps_cross_edges():
    data = run_node(
        """
        const snap = F.visibleSnapshot({ enabled: true });
        const snapBefore = JSON.stringify(snap);
        const fallback = PG.composePeerGraphSnapshot(snap, { agents: [], spawnEdges: [], mailEdges: [] }, F);
        const composed = PG.composePeerGraphSnapshot(snap, {
          agents: [
            { name: 'CoordinatorAlpha', running: true, act_state: 'work', decode_tps: 42, annot: { role: 'Coordinator' } },
            { name: 'WorkerBeta', running: true, act_state: 'wait', parent_agent: 'CoordinatorAlpha', annot: { role: 'Worker' } },
          ],
          spawnEdges: [{ parent: 'CoordinatorAlpha', child: 'WorkerBeta' }],
          mailEdges: [{ a: 'CoordinatorAlpha', b: 'WorkerBeta', count: 2, latestTs: 1765000100, latestSubject: 'Local sync', live: true }],
          focusName: 'CoordinatorAlpha',
        }, F);
        const snapAfter = JSON.stringify(snap);

        const layouts = [];
        for (const cloudStyle of PG.CLOUD_STYLES) {
          for (const mode of ['network', 'hierarchy']) {
            const out = PG.layoutPeerMiniGraph(composed, { cloudStyle, phoneGraph: mode }, { width: 320, height: 220, compact: false, mode }, F);
            layouts.push({
              cloudStyle,
              mode: out.mode,
              minNodeClusterGap: out.physicsMetrics.minNodeClusterGap,
              edgeRoutesSize: out.edgeRoutes.size,
              clouds: out.clouds.map(c => ({ name: c.machineName, isLocal: c.isLocal, glyph: c.glyph, pattern: c.patternId })),
              localNodes: [...out.nodes.values()].filter(n => n.machine.isLocal).map(n => ({ name: n.agent.name, synthetic: n.agent.synthetic, key: n.key, decodeTps: n.agent.decode_tps })),
              allNames: [...out.nodes.values()].map(n => n.agent.name),
              localEdges: out.edges.filter(e => e.isLocalOnly).map(e => ({ a: e.a, b: e.b, isSpawn: e.isSpawn, live: e.live, count: e.count })),
              crossEdges: out.edges.filter(e => e.crossMachine).map(e => ({ a: e.a, b: e.b, remapped: e.remapped })),
            });
          }
        }
        console.log(JSON.stringify({
          snapshotUnmutated: snapBefore === snapAfter,
          fallbackSameRef: fallback === snap,
          layouts,
        }));
        """
    )
    assert data["snapshotUnmutated"] is True
    assert data["fallbackSameRef"] is True
    assert len(data["layouts"]) == 2
    for layout in data["layouts"]:
        assert layout["minNodeClusterGap"] >= 14.0, layout
        assert layout["edgeRoutesSize"] == 0, layout
        cloud_names = {c["name"] for c in layout["clouds"]}
        assert cloud_names == {"This machine", "Workstation", "Cluster"}, layout
        local_cloud = next(c for c in layout["clouds"] if c["isLocal"])
        assert local_cloud == {"name": "This machine", "isLocal": True, "glyph": "", "pattern": "solid"}
        local_names = {n["name"] for n in layout["localNodes"]}
        assert local_names == {"CoordinatorAlpha", "WorkerBeta"}
        assert all(n["synthetic"] is False for n in layout["localNodes"])
        assert all(n["key"].startswith("v1:local-machine:") for n in layout["localNodes"])
        # Synthetic Studio-only local agents (e.g. Beacon) must not overwrite live local agents.
        assert "Beacon" not in layout["allNames"]
        assert "PrivateLab" not in cloud_names
        assert len(layout["localEdges"]) == 1
        assert layout["localEdges"][0]["isSpawn"] is True
        assert layout["localEdges"][0]["live"] is True
        assert len(layout["crossEdges"]) == 3
        assert all(e["remapped"] is True for e in layout["crossEdges"])


def test_browser_live_local_agents_persist_in_this_machine_cloud_with_remote_peers(browser_harness):
    """Real Cockpit check: live local agents and intra-machine edges stay visible when peer preview is ON."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    result = cdp.eval(
        """(async () => {
          window.OrreryPeerFixture.resetSyntheticState();
          window.OrreryPeerFixture.setEnabled(false);
          window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
          window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
          const svg = document.getElementById('orrery');
          svg.removeAttribute('hidden');

          const live = [
            { name: 'CoordinatorAlpha', running: true, act_state: 'work', decode_tps: 38, annot: { role: 'Coordinator' } },
            { name: 'WorkerBeta', running: true, act_state: 'wait', parent_agent: 'CoordinatorAlpha', annot: { role: 'Worker' } },
          ];
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
            { id: 901, sender: 'CoordinatorAlpha', recipients: ['WorkerBeta'], subject: 'Live handoff', ts: Date.now() / 1000 },
          ] } }));
          await new Promise(requestAnimationFrame);

          const offState = {
            enabled: window.OrreryPeerFixture.isEnabled(),
            clouds: svg.querySelectorAll('.peer-cloud').length,
            agents: [...svg.querySelectorAll('.mini-agent')].map(el => el.dataset.agent).sort(),
          };

          // Turn preview ON: CoordinatorAlpha and WorkerBeta must remain inside "This machine" alongside Workstation & Cluster.
          window.OrreryPeerFixture.setEnabled(true);
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

          const collectDesktop = () => ({
            mode: svg.dataset.peerGraphMode,
            clouds: [...svg.querySelectorAll('.peer-cloud')].map(el => ({
              name: el.dataset.machineName,
              local: el.dataset.local,
              pattern: el.dataset.patternId,
            })),
            labels: [...svg.querySelectorAll('.peer-cloud-label-text')].map(el => el.textContent),
            localNodes: [...svg.querySelectorAll('.peer-agent[data-remote="0"]')].map(el => ({
              name: el.dataset.agent,
              synthetic: el.dataset.synthetic,
              machine: el.dataset.machineName,
              partyKey: el.dataset.partyKey,
              hasDecodeRate: el.hasAttribute('data-decode-rate'),
            })),
            remoteNodes: [...svg.querySelectorAll('.peer-agent[data-remote="1"]')].map(el => ({
              name: el.dataset.agent,
              machine: el.dataset.machineName,
            })),
            localEdges: [...svg.querySelectorAll('.peer-mail-edge-group[data-local-edge="1"]')].map(el => ({
              from: el.dataset.edgeFrom,
              to: el.dataset.edgeTo,
              kind: el.dataset.edgeKind,
            })),
            crossEdges: [...svg.querySelectorAll('.peer-mail-edge-group[data-cross-machine="1"]')].map(el => ({
              from: el.dataset.edgeFrom,
              to: el.dataset.edgeTo,
            })),
            minNodeClusterGap: window.OrreryRail.peerGraphState().physicsMetrics.minNodeClusterGap,
          });

          const onNetwork = collectDesktop();

          const familyState = root => ({
            localNodes: [...root.querySelectorAll('.peer-agent[data-remote="0"]')].map(el => el.dataset.agent).sort(),
            remoteNodes: [...root.querySelectorAll('.peer-agent[data-remote="1"]')].map(el => el.dataset.agent).sort(),
            localLinks: root.querySelectorAll('.lineage-edge[data-cross-machine="0"]').length,
            mailLinks: root.querySelectorAll('.orrery-mail-edge').length,
          });
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'orrery', depth: 2, mailLinks: 'all' } }));
          await new Promise(requestAnimationFrame);
          const onHierarchy = familyState(svg);

          // Open Lineage full-screen and verify live local agents are preserved there too.
          window.OrreryRail.openFullGraph();
          await new Promise(requestAnimationFrame);
          const screen = document.getElementById('planetariumOverlay');
          const planetState = {
            machines: [...screen.querySelectorAll('.lineage-legend > span')].map(el => el.textContent),
            family: familyState(screen),
          };
          window.OrreryRail.closePlanetarium();
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'network', depth: 2, mailLinks: 'all' } }));
          await new Promise(requestAnimationFrame);

          // Verify node click behavior: local node dispatches oc:filter-agent (no party) & never opens remote-only flow;
          // remote node dispatches oc:peer-open-mail and never calls jumpToAgent.
          const clickLog = [];
          const onFilter = e => clickLog.push({ type: 'filter', agent: e.detail?.agent, hasParty: Boolean(e.detail?.party) });
          const onFocus = e => clickLog.push({ type: 'focus', name: e.detail?.name, isRemote: Boolean(e.detail?.isRemote) });
          document.addEventListener('oc:filter-agent', onFilter);
          document.addEventListener('oc:focus-agent', onFocus);
          svg.querySelector('.peer-agent[data-agent="CoordinatorAlpha"][data-remote="0"]').dispatchEvent(new MouseEvent('click', { bubbles: true }));
          svg.querySelector('.peer-agent[data-party-key="v1:inst-workstation-02:201"]').dispatchEvent(new MouseEvent('click', { bubbles: true }));
          document.removeEventListener('oc:filter-agent', onFilter);
          document.removeEventListener('oc:focus-agent', onFocus);

          window.OrreryPeerFixture.setEnabled(false);
          return { offState, onNetwork, onHierarchy, planetState, clickLog };
        })()"""
    )

    assert result["offState"] == {
        "enabled": False,
        "clouds": 0,
        "agents": ["CoordinatorAlpha", "WorkerBeta"],
    }
    view = result["onNetwork"]
    assert {c["name"] for c in view["clouds"]} == {"This machine", "Workstation", "Cluster"}
    assert "Studio" not in {c["name"] for c in view["clouds"]}
    assert any("This machine" in lbl for lbl in view["labels"])
    local_names = {n["name"] for n in view["localNodes"]}
    assert local_names == {"CoordinatorAlpha", "WorkerBeta"}
    assert all(n["synthetic"] == "0" for n in view["localNodes"])
    assert all(n["machine"] == "This machine" for n in view["localNodes"])
    assert any(n["name"] == "CoordinatorAlpha" and n["hasDecodeRate"] for n in view["localNodes"])
    assert len(view["remoteNodes"]) == 5
    assert {n["machine"] for n in view["remoteNodes"]} == {"Workstation", "Cluster"}
    assert len(view["localEdges"]) == 1
    assert {view["localEdges"][0]["from"], view["localEdges"][0]["to"]} == {"CoordinatorAlpha", "WorkerBeta"}
    assert len(view["crossEdges"]) == 3
    assert view["minNodeClusterGap"] >= 14.0

    assert set(result["planetState"]["machines"]) == {"This machine", "Workstation", "Cluster"}
    assert result["planetState"]["family"] == result["onHierarchy"]
    assert result["onHierarchy"]["localNodes"] == ["CoordinatorAlpha", "WorkerBeta"]
    assert len(result["onHierarchy"]["remoteNodes"]) == 5
    assert result["onHierarchy"]["localLinks"] == 1
    assert result["onHierarchy"]["mailLinks"] == 0
    assert any(c == {"type": "filter", "agent": "CoordinatorAlpha", "hasParty": False} for c in result["clickLog"])
    assert any(c["type"] == "focus" and c["isRemote"] is True and str(c["name"]).startswith("Atlas@") for c in result["clickLog"])


def test_browser_phone_390_hierarchy_collinear_edges_bow_clear_of_intermediate_node(browser_harness):
    """Phone 390px Hierarchy: non-adjacent same-column edges curve around intervening nodes."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    try:
        result = cdp.eval(
            r"""(async () => {
              window.OrreryPeerFixture.resetSyntheticState();
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryPeerFixture.setPreference('phoneGraph', 'hierarchy');
              window.OrreryPeerFixture.setEnabled(true);

              document.querySelector('.flight-close')?.click();
              const launcher = document.querySelector('.mail-phone-launcher');
              if (launcher && !document.getElementById('mailRail').classList.contains('mail-phone-open')) {
                launcher.click();
              }

              // Six live local agents lay out in 2 columns x 3 rows on Phone Hierarchy:
              // Column 0 holds Root (row 0), ChildB (row 1), ChildD (row 2).
              const live = [
                { name: 'Root', running: true, act_state: 'work', annot: { role: 'Lead' } },
                { name: 'ChildA', running: true, act_state: 'wait', parent_agent: 'Root', annot: { role: 'Worker' } },
                { name: 'ChildB', running: true, act_state: 'wait', parent_agent: 'Root', annot: { role: 'Worker' } },
                { name: 'ChildC', running: true, act_state: 'wait', parent_agent: 'Root', annot: { role: 'Worker' } },
                { name: 'ChildD', running: true, act_state: 'wait', parent_agent: 'Root', annot: { role: 'Worker' } },
                { name: 'ChildE', running: true, act_state: 'wait', parent_agent: 'Root', annot: { role: 'Worker' } },
              ];
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
              window.dispatchEvent(new Event('resize'));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              const svg = document.getElementById('orrery');
              const [vbX, vbY, vbW, vbH] = (svg.getAttribute('viewBox') || '0 0 0 0').split(/\s+/).map(Number);

              const centerOf = name => {
                const hit = svg.querySelector(`.peer-agent[data-remote="0"][data-agent="${name}"] .orrery-hit`);
                return hit ? { x: Number(hit.getAttribute('cx')), y: Number(hit.getAttribute('cy')) } : null;
              };
              const findEdgePath = (a, b) => {
                for (const group of svg.querySelectorAll('.peer-mail-edge-group[data-local-edge="1"]')) {
                  const f = group.dataset.edgeFrom, t = group.dataset.edgeTo;
                  if ((f === a && t === b) || (f === b && t === a)) {
                    return group.querySelector('.orrery-mail-edge-core');
                  }
                }
                return null;
              };

              const rootPos = centerOf('Root');
              const midPos = centerOf('ChildB');
              const leafPos = centerOf('ChildD');
              const adjPath = findEdgePath('Root', 'ChildB');
              const spanPath = findEdgePath('Root', 'ChildD');

              const localCloud = svg.querySelector('.peer-cloud[data-local="1"]');
              const cloudBox = localCloud ? localCloud.getBBox() : null;

              let minDistToMid = Infinity;
              let maxLateralOffset = 0;
              let outOfViewBox = false;
              let outOfCloud = false;
              if (spanPath && rootPos && midPos) {
                const total = spanPath.getTotalLength();
                const steps = 28;
                for (let i = 0; i <= steps; i++) {
                  const pt = spanPath.getPointAtLength((total * i) / steps);
                  const dMid = Math.hypot(pt.x - midPos.x, pt.y - midPos.y);
                  if (dMid < minDistToMid) minDistToMid = dMid;
                  const lat = Math.abs(pt.x - rootPos.x);
                  if (lat > maxLateralOffset) maxLateralOffset = lat;
                  if (pt.x < vbX || pt.x > vbX + vbW || pt.y < vbY || pt.y > vbY + vbH) {
                    outOfViewBox = true;
                  }
                  if (cloudBox && (
                    pt.x < cloudBox.x - 1 || pt.x > cloudBox.x + cloudBox.width + 1 ||
                    pt.y < cloudBox.y - 1 || pt.y > cloudBox.y + cloudBox.height + 1
                  )) {
                    outOfCloud = true;
                  }
                }
              }

              const snapshot = {
                mode: svg.dataset.peerGraphMode,
                viewport: svg.dataset.peerViewport,
                rootPos,
                midPos,
                leafPos,
                adjD: adjPath ? adjPath.getAttribute('d') : '',
                spanD: spanPath ? spanPath.getAttribute('d') : '',
                minDistToMid,
                maxLateralOffset,
                outOfViewBox,
                outOfCloud,
              };

              document.querySelector('.mail-phone-close')?.click();
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              window.OrreryPeerFixture.setEnabled(false);

              return snapshot;
            })()"""
        )
    finally:
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)

    assert result["mode"] == "hierarchy"
    assert result["viewport"] == "phone"
    assert result["rootPos"] and result["midPos"] and result["leafPos"]
    # Confirm all three nodes sit in the same vertical column.
    assert abs(result["rootPos"]["x"] - result["midPos"]["x"]) < 1.0
    assert abs(result["rootPos"]["x"] - result["leafPos"]["x"]) < 1.0
    assert result["rootPos"]["y"] < result["midPos"]["y"] < result["leafPos"]["y"]
    # Both adjacent and spanning collinear edges render as straight segments (no Q/C curves),
    # with the spanning edge cleanly clipped around the intermediate node.
    assert "L" in result["adjD"] and "Q" not in result["adjD"] and "C" not in result["adjD"]
    assert "L" in result["spanD"] and "Q" not in result["spanD"] and "C" not in result["spanD"], result["spanD"]
    assert result["minDistToMid"] > 14.0, result
    assert result["outOfViewBox"] is False, result
    assert result["outOfCloud"] is False, result


def test_browser_reduced_motion_shows_arrival_subject_with_peer_preview_on(browser_harness):
    """Under prefers-reduced-motion: reduce, incoming Mail shows arrival subject when preview is ON."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    cdp.call(
        "Emulation.setEmulatedMedia",
        features=[{"name": "prefers-reduced-motion", "value": "reduce"}],
    )
    try:
        _navigate_and_ready(cdp, f"{base_url}/cockpit.html")
        result = cdp.eval(
            r"""(async () => {
              const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
              const svg = document.getElementById('orrery');
              svg.removeAttribute('hidden');

              window.OrreryPeerFixture.resetSyntheticState();
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              window.OrreryPeerFixture.setEnabled(true);

              const live = [
                { name: 'CoordinatorAlpha', running: true, act_state: 'work', annot: { role: 'Coordinator' } },
                { name: 'WorkerBeta', running: true, act_state: 'wait', parent_agent: 'CoordinatorAlpha', annot: { role: 'Worker' } },
              ];
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
                {
                  id: 951,
                  sender: 'CoordinatorAlpha',
                  recipients: ['WorkerBeta'],
                  subject: 'Reduced motion arrival check',
                  ts: Date.now() / 1000,
                },
              ] } }));
              await new Promise(requestAnimationFrame);

              const onNode = svg.querySelector('.peer-agent[data-remote="0"][data-agent="WorkerBeta"]');
              const onArrivalEl = document.querySelector('#miniGraphViewport .graph-arrival-caption:not([hidden])');
              const onSubjectEl = onArrivalEl?.querySelector('.orrery-arrival-subject');
              const previewOn = {
                nodeFound: Boolean(onNode),
                hasArrivalClass: Boolean(onArrivalEl),
                subjectText: onSubjectEl ? onSubjectEl.textContent : '',
                cometCount: svg.querySelectorAll('.orrery-comet-flight').length,
              };

              // Confirm preview OFF behavior stays intact under reduced motion.
              window.OrreryPeerFixture.setEnabled(false);
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
                {
                  id: 952,
                  sender: 'CoordinatorAlpha',
                  recipients: ['WorkerBeta'],
                  subject: 'Preview off reduced check',
                  ts: Date.now() / 1000,
                },
              ] } }));
              await new Promise(requestAnimationFrame);
              const offNode = svg.querySelector('.mini-agent[data-agent="WorkerBeta"]');
              const offSubjectEl = document.querySelector('#miniGraphViewport [data-arrival-for="WorkerBeta"]:not([hidden]) .orrery-arrival-subject');
              const previewOff = {
                nodeFound: Boolean(offNode),
                subjectText: offSubjectEl ? offSubjectEl.textContent : '',
                cometCount: svg.querySelectorAll('.orrery-comet-flight').length,
              };

              return { reduced, previewOn, previewOff };
            })()"""
        )
    finally:
        cdp.call("Emulation.setEmulatedMedia", features=[])

    assert result["reduced"] is True
    assert result["previewOn"] == {
        "nodeFound": True,
        "hasArrivalClass": True,
        "subjectText": "Reduced motion arrival check",
        "cometCount": 0,
    }
    assert result["previewOff"] == {
        "nodeFound": True,
        "subjectText": "Preview off reduced check",
        "cometCount": 0,
    }


def test_cloud_styles_contract_has_only_soft_hull_borderless_metaball():
    """CLOUD_STYLES is locked to soft-hull only and uses borderless metaball geometry."""
    data = run_node(
        """
        const fixtureStyles = F.CLOUD_STYLES.map(item => item.value);
        const graphStyles = [...PG.CLOUD_STYLES];
        const fallbackUnknown = PG.validCloudStyle('cloud-c-vignette');
        const snap = F.visibleSnapshot({ enabled: true });
        const composed = PG.composePeerGraphSnapshot(snap, {
          agents: [
            { name: 'LeadAlpha', running: true, act_state: 'work', annot: { role: 'Coordinator' } },
            { name: 'WorkerOne', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: { role: 'Worker' } },
            { name: 'WorkerTwo', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: { role: 'Reviewer' } },
            { name: 'WorkerThree', running: true, act_state: 'work', parent_agent: 'LeadAlpha', annot: { role: 'Builder' } },
            { name: 'WorkerFour', running: true, act_state: 'wait', parent_agent: 'WorkerOne', annot: { role: 'Tester' } },
            { name: 'WorkerFive', running: true, act_state: 'wait', parent_agent: 'WorkerTwo', annot: { role: 'Analyst' } },
          ],
          spawnEdges: [
            { parent: 'LeadAlpha', child: 'WorkerOne' },
            { parent: 'LeadAlpha', child: 'WorkerTwo' },
            { parent: 'LeadAlpha', child: 'WorkerThree' },
            { parent: 'WorkerOne', child: 'WorkerFour' },
            { parent: 'WorkerTwo', child: 'WorkerFive' },
          ],
          mailEdges: [
            { a: 'LeadAlpha', b: 'WorkerOne', count: 1, latestTs: 1765000100, latestSubject: 'Build check', live: false },
          ],
          focusName: 'LeadAlpha',
        }, F);

        const checks = [];
        for (const dims of [
          { name: 'desktop', width: 320, height: 220, compact: false, mode: 'network' },
          { name: 'phone', width: 360, height: 240, compact: true, mode: 'network' },
        ]) {
          const out = PG.layoutPeerMiniGraph(composed, { cloudStyle: 'soft-hull', phoneGraph: 'network' }, dims, F);
          const cloudById = new Map(out.clouds.map(c => [c.machineId, c]));
          let outsideNodes = 0;
          let outsideFootprints = 0;
          for (const node of out.nodes.values()) {
            const c = cloudById.get(node.machineId);
            const fp = PG.nodeFootprint(node, out.metrics);
            if (!c || !PG.pointInPolygon(node.x, node.y, c.collisionPolygon)) outsideNodes++;
            if (!c || fp.left < c.bbox.left - 2 || fp.right > c.bbox.right + 2 ||
                fp.top < c.bbox.top - 2 || fp.bottom > c.bbox.bottom + 2) {
              outsideFootprints++;
            }
          }
          const cLeft = Math.min(...out.clouds.map(c => c.bbox.left));
          const cRight = Math.max(...out.clouds.map(c => c.bbox.right));
          const cTop = Math.min(...out.clouds.map(c => c.bbox.top));
          const cBottom = Math.max(...out.clouds.map(c => c.bbox.bottom));
          const cloudWithinFeatherEdge = out.clouds.some(c =>
            c.bbox.left < 21 || c.bbox.top < 21 || c.bbox.right > out.width - 21 || c.bbox.bottom > out.height - 21
          );
          const excludesCloudFeatherPadding = (out.width < (cRight - cLeft + 42) || out.height < (cBottom - cTop + 42)) && cloudWithinFeatherEdge;
          checks.push({
            name: dims.name,
            cloudNames: out.clouds.map(c => c.machineName).sort(),
            allCubicBezier: out.clouds.every(c => c.pathD.includes(' C ') && Array.isArray(c.outerSegments) && c.outerSegments.length >= 8),
            allDashEmpty: out.clouds.every(c => c.dashArray === ''),
            minNodeClusterGap: out.physicsMetrics.minNodeClusterGap,
            excludesCloudFeatherPadding,
            outsideNodes,
            outsideFootprints,
          });
        }
        const orbitOut = PG.layoutPeerMiniGraph(composed, { cloudStyle: 'orbit-ring', phoneGraph: 'network' }, { width: 320, height: 220 }, F);
        const orbitRemoteStyles = orbitOut.clouds.map(c => ({ style: c.cloudStyle, dash: c.dashArray }));

        console.log(JSON.stringify({
          fixtureStyles,
          graphStyles,
          defaultStyle: F.DEFAULTS.cloudStyle,
          fallbackUnknown,
          checks,
          orbitRemoteStyles,
        }));
        """
    )
    canonical = ["soft-hull"]
    assert data["fixtureStyles"] == canonical
    assert data["graphStyles"] == canonical
    assert data["defaultStyle"] == "soft-hull"
    assert data["fallbackUnknown"] == "soft-hull"
    for forbidden in (
        "orbit-ring",
        "tinted-band",
        "dashed-contour",
        "soft-hull-rounded",
        "soft-hull-spline",
        "soft-hull-metaball",
        "cloud-c-vignette",
        "cloud-c-glass",
        "cloud-c-halo",
    ):
        assert forbidden not in data["fixtureStyles"]
        assert forbidden not in data["graphStyles"]
    for row in data["checks"]:
        assert row["cloudNames"] == ["Cluster", "This machine", "Workstation"], row
        assert row["allCubicBezier"] is True, row
        assert row["allDashEmpty"] is True, row
        assert row["minNodeClusterGap"] >= 14.0, row
        assert row["excludesCloudFeatherPadding"] is True, row
        assert row["outsideNodes"] == 0, row
        assert row["outsideFootprints"] == 0, row
    assert all(row["style"] == "soft-hull" and row["dash"] == "" for row in data["orbitRemoteStyles"])


def test_browser_soft_hull_zero_dashes_solid_rings_containment_and_light_theme(browser_harness):
    """Real Cockpit check across Desktop/Phone x Dark/Light for borderless Soft nebula, solid remote rings, containment, and Light theme clarity."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    matrix_results = []
    try:
        for label, vw, vh, mobile, theme in (
            ("desktop-dark", 1280, 820, False, "dark"),
            ("desktop-light", 1280, 820, False, "light"),
            ("phone-dark", 390, 844, True, "dark"),
            ("phone-light", 390, 844, True, "light"),
        ):
            cdp.call("Emulation.setDeviceMetricsOverride", width=vw, height=vh, deviceScaleFactor=2, mobile=mobile)
            res = cdp.eval(
                f"""(async () => {{
                  document.querySelector('.flight-close')?.click();
                  window.OrreryColorTheme.setPreference({json.dumps(theme)});
                  window.OrreryPeerFixture.resetSyntheticState();
                  window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
                  window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
                  window.OrreryPeerFixture.setEnabled(true);
                  const svg = document.getElementById('orrery');
                  svg.removeAttribute('hidden');
                  if ({json.dumps(mobile)}) {{
                    const launcher = document.querySelector('.mail-phone-launcher');
                    if (launcher && !document.getElementById('mailRail').classList.contains('mail-phone-open')) {{
                      launcher.click();
                    }}
                  }} else if (document.getElementById('mailRail').classList.contains('mail-phone-open')) {{
                    document.querySelector('.mail-phone-close')?.click();
                  }}
                  const live = [
                    {{ name: 'LeadAlpha', running: true, act_state: 'work', decode_tps: 38, annot: {{ role: 'Coordinator' }} }},
                    {{ name: 'WorkerOne', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: {{ role: 'Worker' }} }},
                    {{ name: 'WorkerTwo', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: {{ role: 'Reviewer' }} }},
                    {{ name: 'WorkerThree', running: true, act_state: 'work', parent_agent: 'LeadAlpha', annot: {{ role: 'Builder' }} }},
                    {{ name: 'WorkerFour', running: true, act_state: 'wait', parent_agent: 'WorkerOne', annot: {{ role: 'Tester' }} }},
                    {{ name: 'WorkerFive', running: true, act_state: 'wait', parent_agent: 'WorkerTwo', annot: {{ role: 'Analyst' }} }},
                  ];
                  document.dispatchEvent(new CustomEvent('oc:agents', {{ detail: {{ agents: live }} }}));
                  window.dispatchEvent(new Event('resize'));
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

                  const hasDash = el => {{
                    const attr = (el.getAttribute('stroke-dasharray') || '').trim();
                    const comp = getComputedStyle(el).strokeDasharray;
                    return (attr !== '' && attr !== 'none') || (comp && comp !== 'none' && comp !== '0px');
                  }};

                  const cloudDashed = [...svg.querySelectorAll('.peer-cloud *')].filter(hasDash).length;
                  const labelDashed = [...svg.querySelectorAll('.peer-cloud-label *')].filter(hasDash).length;
                  const ringDashed = [...svg.querySelectorAll('.peer-agent .peer-agent-ring, .peer-agent .mini-lineage-ring')].filter(hasDash).length;

                  const cloudInfo = [...svg.querySelectorAll('.peer-cloud')].map(el => {{
                    const veil = el.querySelector('.peer-cloud-nebula-veil');
                    const core = el.querySelector('.peer-cloud-nebula-core');
                    const filterId = (veil?.getAttribute('filter') || '').replace(/^url\\(#|\\)$/g, '');
                    const filterEl = filterId ? svg.querySelector('#' + CSS.escape(filterId)) : null;
                    const bbox = el.getBBox();
                    const fx = filterEl ? Number(filterEl.getAttribute('x')) : 0;
                    const fy = filterEl ? Number(filterEl.getAttribute('y')) : 0;
                    const fw = filterEl ? Number(filterEl.getAttribute('width')) : 0;
                    const fh = filterEl ? Number(filterEl.getAttribute('height')) : 0;
                    const gradId = (veil?.getAttribute('fill') || '').replace(/^url\\(#|\\)$/g, '');
                    const stop0 = gradId ? svg.querySelector('#' + CSS.escape(gradId) + ' .peer-nebula-veil-0') : null;
                    return {{
                      id: el.dataset.machineId,
                      name: el.dataset.machineName,
                      hasVeil: Boolean(veil),
                      hasCore: Boolean(core),
                      veilStroke: veil ? getComputedStyle(veil).stroke : '',
                      coreStroke: core ? getComputedStyle(core).stroke : '',
                      filterPadLeft: filterEl ? (bbox.x - fx) : -1,
                      filterPadTop: filterEl ? (bbox.y - fy) : -1,
                      filterPadRight: filterEl ? ((fx + fw) - (bbox.x + bbox.width)) : -1,
                      filterPadBottom: filterEl ? ((fy + fh) - (bbox.y + bbox.height)) : -1,
                      veilStop0Opacity: stop0 ? parseFloat(getComputedStyle(stop0).stopOpacity) : 0,
                      bbox: {{ x: bbox.x, y: bbox.y, width: bbox.width, height: bbox.height }},
                    }};
                  }});

                  const labelPillStrokes = [...svg.querySelectorAll('.peer-cloud-label-pill')].map(el => getComputedStyle(el).stroke);

                  // Verify every node and caption sits inside its owning cloud bbox
                  const cloudBoxById = new Map(cloudInfo.map(c => [c.id, c.bbox]));
                  let outsideCloudCount = 0;
                  const ringStrokesByTone = {{}};
                  for (const nodeEl of svg.querySelectorAll('.peer-agent')) {{
                    const cb = cloudBoxById.get(nodeEl.dataset.machineId);
                    const hit = nodeEl.querySelector('.orrery-hit');
                    const cap = nodeEl.querySelector('foreignObject');
                    const cx = Number(hit.getAttribute('cx')), cy = Number(hit.getAttribute('cy'));
                    const capX = Number(cap.getAttribute('x')), capY = Number(cap.getAttribute('y'));
                    const capW = Number(cap.getAttribute('width')), capH = Number(cap.getAttribute('height'));
                    if (!cb || cx < cb.x || cx > cb.x + cb.width || cy < cb.y || cy > cb.y + cb.height ||
                        capX + capW * 0.5 < cb.x || capX + capW * 0.5 > cb.x + cb.width ||
                        capY + capH > cb.y + cb.height + 6) {{
                      outsideCloudCount++;
                    }}
                    const ring = nodeEl.querySelector('.peer-agent-ring');
                    const tone = nodeEl.dataset.toneToken;
                    if (!nodeEl.classList.contains('is-presence-unknown') && !nodeEl.classList.contains('is-address-unconfirmed')) {{
                      ringStrokesByTone[tone] = getComputedStyle(ring).stroke;
                    }}
                  }}

                  const deltaEl = svg.querySelector('.peer-agent[data-agent="Delta"][data-remote="1"]');
                  const horizonEl = svg.querySelector('.peer-agent[data-agent="HorizonPlannerAlpha"][data-remote="1"]');
                  const gooLayer = document.getElementById('gooLayer');
                  const gooFilter = gooLayer ? getComputedStyle(gooLayer).filter : '';
                  const svgBg = getComputedStyle(svg).backgroundImage;

                  return {{
                    label: {json.dumps(label)},
                    theme: document.documentElement.dataset.colorTheme || 'dark',
                    cloudDashed,
                    labelDashed,
                    ringDashed,
                    cloudInfo,
                    labelPillStrokes,
                    outsideCloudCount,
                    ringStrokesByTone,
                    deltaStatus: {{
                      mutedClass: Boolean(deltaEl?.classList.contains('is-presence-unknown')),
                      badge: Boolean(deltaEl?.querySelector('.peer-agent-status-badge.is-unobserved')),
                      aria: deltaEl?.getAttribute('aria-label') || '',
                    }},
                    horizonStatus: {{
                      unconfirmedClass: Boolean(horizonEl?.classList.contains('is-address-unconfirmed')),
                      badge: Boolean(horizonEl?.querySelector('.peer-agent-status-badge.is-unconfirmed')),
                      aria: horizonEl?.getAttribute('aria-label') || '',
                    }},
                    gooFilter,
                    svgBg,
                  }};
                }})()"""
            )
            matrix_results.append(res)

        # Check Lineage and alternate Mini Graph styles keep remote rings solid.
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
        extra = cdp.eval(
            """(async () => {
              if (document.getElementById('mailRail').classList.contains('mail-phone-open')) {
                document.querySelector('.mail-phone-close')?.click();
              }
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryRail.openPlanetarium();
              await new Promise(requestAnimationFrame);
              const pSvg = document.querySelector('#planetariumOverlay .planetarium-svg');
              const hasDash = el => {
                const attr = (el.getAttribute('stroke-dasharray') || '').trim();
                const comp = getComputedStyle(el).strokeDasharray;
                return (attr !== '' && attr !== 'none') || (comp && comp !== 'none' && comp !== '0px');
              };
              const planetDashed = {
                clouds: [...pSvg.querySelectorAll('.lineage-cloud *')].filter(hasDash).length,
                rings: [...pSvg.querySelectorAll('.peer-agent .peer-agent-ring')].filter(hasDash).length,
              };
              window.OrreryRail.closePlanetarium();

              // Alternate cloud styles still render cleanly while keeping remote agent rings solid
              const altRingDashed = {};
              const svg = document.getElementById('orrery');
              for (const st of ['orbit-ring', 'tinted-band', 'dashed-contour']) {
                window.OrreryPeerFixture.setPreference('cloudStyle', st);
                await new Promise(requestAnimationFrame);
                altRingDashed[st] = [...svg.querySelectorAll('.peer-agent .peer-agent-ring')].filter(hasDash).length;
              }
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryPeerFixture.setEnabled(false);
              window.OrreryColorTheme.setPreference('dark');
              await new Promise(requestAnimationFrame);
              return {
                planetDashed,
                altRingDashed,
                offClouds: svg.querySelectorAll('.peer-cloud').length,
              };
            })()"""
        )
    finally:
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)

    by_label = {r["label"]: r for r in matrix_results}
    for r in matrix_results:
        tag = r["label"]
        assert r["cloudDashed"] == 0, f"{tag}: dashed cloud elements found"
        assert r["labelDashed"] == 0, f"{tag}: dashed label elements found"
        assert r["ringDashed"] == 0, f"{tag}: dashed agent rings found"
        assert r["outsideCloudCount"] == 0, f"{tag}: node/caption escaped owning cloud"
        assert r["svgBg"] == "none", f"{tag}: unexpected radial gradient background"
        assert len(r["cloudInfo"]) == 3, tag
        assert {c["name"] for c in r["cloudInfo"]} == {"This machine", "Workstation", "Cluster"}, tag
        for c in r["cloudInfo"]:
            assert c["hasVeil"] and c["hasCore"], f"{tag}/{c['name']}"
            assert c["veilStroke"] == "none" and c["coreStroke"] == "none", f"{tag}/{c['name']}"
            assert min(c["filterPadLeft"], c["filterPadTop"], c["filterPadRight"], c["filterPadBottom"]) >= 40.0, f"{tag}/{c['name']}"
        assert all(s == "none" for s in r["labelPillStrokes"]), f"{tag}: pill stroke not none"
        # Three distinct solid machine hues on portrait rings (local amber, workstation teal, cluster lavender)
        assert len(set(r["ringStrokesByTone"].values())) == 3, f"{tag}: {r['ringStrokesByTone']}"
        assert r["deltaStatus"]["mutedClass"] is True and r["deltaStatus"]["badge"] is True
        assert "activity unobserved" in r["deltaStatus"]["aria"].lower()
        assert r["horizonStatus"]["unconfirmedClass"] is True and r["horizonStatus"]["badge"] is True
        assert "confirmation expired" in r["horizonStatus"]["aria"].lower()
        if "light" in tag:
            assert "#goo-filter" in r["gooFilter"], f"{tag}: missing #goo-filter on Light Goo layer"
            assert "drop-shadow" not in r["gooFilter"], f"{tag}: closed Light Goo layer still has drop-shadow"

    # Light Soft nebula opacity is intentionally lifted above Dark Soft nebula opacity
    dark_ws = next(c for c in by_label["desktop-dark"]["cloudInfo"] if c["name"] == "Workstation")
    light_ws = next(c for c in by_label["desktop-light"]["cloudInfo"] if c["name"] == "Workstation")
    assert light_ws["veilStop0Opacity"] > dark_ws["veilStop0Opacity"]

    assert extra["planetDashed"] == {"clouds": 0, "rings": 0}
    assert extra["altRingDashed"] == {"orbit-ring": 0, "tinted-band": 0, "dashed-contour": 0}
    assert extra["offClouds"] == 0


def test_browser_light_goo_shadow_scoped_to_peer_preview_desktop_and_phone(browser_harness):
    """Light theme suppresses closed Goo drop-shadow ONLY while peer preview is ON (Desktop 1280px & Phone 390px)."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    results = {}
    try:
        for label, vw, vh, mobile in (
            ("desktop-light", 1280, 820, False),
            ("phone-light", 390, 844, True),
        ):
            cdp.call("Emulation.setDeviceMetricsOverride", width=vw, height=vh, deviceScaleFactor=2, mobile=mobile)
            results[label] = cdp.eval(
                f"""(async () => {{
                  document.querySelector('.flight-close')?.click();
                  window.OrreryColorTheme.setPreference('light');
                  window.OrreryPeerFixture.resetSyntheticState();
                  window.OrreryPeerFixture.setEnabled(false);

                  const mailRail = document.getElementById('mailRail');
                  const svg = document.getElementById('orrery');
                  svg.removeAttribute('hidden');
                  if ({json.dumps(mobile)}) {{
                    const launcher = document.querySelector('.mail-phone-launcher');
                    if (launcher && !mailRail.classList.contains('mail-phone-open')) {{
                      launcher.click();
                    }}
                  }} else if (mailRail.classList.contains('mail-phone-open')) {{
                    document.querySelector('.mail-phone-close')?.click();
                  }}
                  window.dispatchEvent(new Event('resize'));
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

                  const gooWrap = document.getElementById('gooWrap');
                  const gooAnchor = document.getElementById('gooAnchor');
                  const gooLayer = document.getElementById('gooLayer');
                  if (gooWrap.classList.contains('is-open')) gooAnchor.click();
                  gooAnchor.classList.remove('toasting');

                  const readFilter = () => getComputedStyle(gooLayer).filter;

                  // 1. Preview OFF: closed Light Goo layer keeps default drop-shadow (master parity).
                  const offState = {{
                    theme: document.documentElement.dataset.colorTheme || '',
                    peerAttr: document.documentElement.getAttribute('data-peer-preview'),
                    enabled: window.OrreryPeerFixture.isEnabled(),
                    isOpen: gooWrap.classList.contains('is-open'),
                    toasting: gooAnchor.classList.contains('toasting'),
                    filter: readFilter(),
                  }};

                  // 2. Preview ON: closed suppresses drop-shadow; .is-open and .toasting keep drop-shadow.
                  window.OrreryPeerFixture.setEnabled(true);
                  const onClosedImmediate = readFilter();
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                  const onClosed = {{
                    peerAttr: document.documentElement.getAttribute('data-peer-preview'),
                    enabled: window.OrreryPeerFixture.isEnabled(),
                    immediateFilter: onClosedImmediate,
                    filter: readFilter(),
                  }};

                  gooAnchor.click();
                  const onOpen = {{
                    isOpen: gooWrap.classList.contains('is-open'),
                    filter: readFilter(),
                  }};
                  gooAnchor.click();
                  const onReclosedAfterOpen = {{
                    isOpen: gooWrap.classList.contains('is-open'),
                    filter: readFilter(),
                  }};

                  gooAnchor.classList.add('toasting');
                  const onToasting = {{
                    isOpen: gooWrap.classList.contains('is-open'),
                    toasting: gooAnchor.classList.contains('toasting'),
                    filter: readFilter(),
                  }};
                  gooAnchor.classList.remove('toasting');
                  const onReclosedAfterToast = {{
                    toasting: gooAnchor.classList.contains('toasting'),
                    filter: readFilter(),
                  }};

                  // 3. Preview ON -> OFF: drop-shadow restores immediately and stays restored.
                  window.OrreryPeerFixture.setEnabled(false);
                  const restoredImmediate = {{
                    peerAttr: document.documentElement.getAttribute('data-peer-preview'),
                    enabled: window.OrreryPeerFixture.isEnabled(),
                    filter: readFilter(),
                  }};
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                  const restoredAfterFrame = {{
                    peerAttr: document.documentElement.getAttribute('data-peer-preview'),
                    enabled: window.OrreryPeerFixture.isEnabled(),
                    filter: readFilter(),
                  }};

                  return {{
                    offState,
                    onClosed,
                    onOpen,
                    onReclosedAfterOpen,
                    onToasting,
                    onReclosedAfterToast,
                    restoredImmediate,
                    restoredAfterFrame,
                  }};
                }})()"""
            )

        # Also verify direct URL entry with ?peer_preview=1 sets data-peer-preview="1" on load.
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
        _navigate_and_ready(cdp, f"{base_url}/cockpit.html?peer_preview=1")
        query_entry = cdp.eval(
            """(() => {
              window.OrreryColorTheme.setPreference('light');
              const gooLayer = document.getElementById('gooLayer');
              return {
                peerAttr: document.documentElement.getAttribute('data-peer-preview'),
                enabled: window.OrreryPeerFixture.isEnabled(),
                filter: gooLayer ? getComputedStyle(gooLayer).filter : '',
              };
            })()"""
        )
    finally:
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
        cdp.eval(
            """(() => {
              if (document.getElementById('mailRail')?.classList.contains('mail-phone-open')) {
                document.querySelector('.mail-phone-close')?.click();
              }
              window.OrreryPeerFixture?.setEnabled(false);
              window.OrreryColorTheme?.setPreference('dark');
            })()"""
        )

    for label, row in results.items():
        # 1. Preview OFF: closed Light Goo layer keeps drop-shadow (master parity).
        off = row["offState"]
        assert off["theme"] == "light", label
        assert off["peerAttr"] is None, label
        assert off["enabled"] is False, label
        assert off["isOpen"] is False and off["toasting"] is False, label
        assert "#goo-filter" in off["filter"], f"{label} OFF missing #goo-filter: {off['filter']}"
        assert "drop-shadow" in off["filter"], f"{label} OFF lost master drop-shadow: {off['filter']}"

        # 2. Preview ON: closed suppresses drop-shadow; .is-open and .toasting keep drop-shadow.
        on_closed = row["onClosed"]
        assert on_closed["peerAttr"] == "1", label
        assert on_closed["enabled"] is True, label
        assert "#goo-filter" in on_closed["immediateFilter"] and "drop-shadow" not in on_closed["immediateFilter"], (label, on_closed)
        assert "#goo-filter" in on_closed["filter"] and "drop-shadow" not in on_closed["filter"], (label, on_closed)

        assert row["onOpen"]["isOpen"] is True, label
        assert "#goo-filter" in row["onOpen"]["filter"] and "drop-shadow" in row["onOpen"]["filter"], (label, row["onOpen"])
        assert row["onReclosedAfterOpen"]["isOpen"] is False, label
        assert "drop-shadow" not in row["onReclosedAfterOpen"]["filter"], (label, row["onReclosedAfterOpen"])

        assert row["onToasting"]["isOpen"] is False and row["onToasting"]["toasting"] is True, label
        assert "#goo-filter" in row["onToasting"]["filter"] and "drop-shadow" in row["onToasting"]["filter"], (label, row["onToasting"])
        assert row["onReclosedAfterToast"]["toasting"] is False, label
        assert "drop-shadow" not in row["onReclosedAfterToast"]["filter"], (label, row["onReclosedAfterToast"])

        # 3. Preview ON -> OFF: drop-shadow restores immediately to exact master value.
        for phase, state in (("immediate", row["restoredImmediate"]), ("after-frame", row["restoredAfterFrame"])):
            assert state["peerAttr"] is None, f"{label}/{phase}"
            assert state["enabled"] is False, f"{label}/{phase}"
            assert "#goo-filter" in state["filter"] and "drop-shadow" in state["filter"], f"{label}/{phase}: {state['filter']}"
            assert state["filter"] == off["filter"], f"{label}/{phase}: {state['filter']} != {off['filter']}"

    assert query_entry["peerAttr"] == "1"
    assert query_entry["enabled"] is True
    assert "#goo-filter" in query_entry["filter"] and "drop-shadow" not in query_entry["filter"]


def test_browser_remote_nodes_have_zero_stroke_dasharray_normal_and_reduced_motion(browser_harness):
    """Remote nodes never use stroke-dasharray in normal or reduced-motion mode, while local working rings keep spinning."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    def inspect_mode(reduced_motion: bool):
        features = [{"name": "prefers-reduced-motion", "value": "reduce"}] if reduced_motion else []
        cdp.call("Emulation.setEmulatedMedia", features=features)
        return cdp.eval(
            r"""(async () => {
              document.querySelector('.flight-close')?.click();
              window.OrreryPeerFixture.resetSyntheticState();
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              window.OrreryPeerFixture.setEnabled(true);
              const svg = document.getElementById('orrery');
              svg.removeAttribute('hidden');
              const live = [
                { name: 'LeadAlpha', running: true, act_state: 'work', decode_tps: 38, annot: { role: 'Coordinator' } },
                { name: 'WorkerOne', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: { role: 'Worker' } },
              ];
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
              window.dispatchEvent(new Event('resize'));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              const remoteNodes = [...svg.querySelectorAll('.peer-agent[data-remote="1"]')];
              const shapeViolations = [];
              let inspectedShapes = 0;
              const remoteDetails = [];
              for (const node of remoteNodes) {
                const shapes = [...node.querySelectorAll('circle, path, rect, ellipse')];
                inspectedShapes += shapes.length;
                for (const el of shapes) {
                  const dash = getComputedStyle(el).strokeDasharray;
                  if (dash !== 'none') {
                    shapeViolations.push({
                      agent: node.dataset.agent,
                      tag: el.tagName,
                      cls: el.getAttribute('class') || '',
                      dash,
                    });
                  }
                }
                remoteDetails.push({
                  agent: node.dataset.agent,
                  working: node.classList.contains('is-working'),
                  hasMotionRing: Boolean(node.querySelector('.orrery-motion-ring')),
                  hasActiveHalo: Boolean(node.querySelector('.peer-remote-active-halo')),
                });
              }

              const localWorkingRing = svg.querySelector('.peer-agent[data-remote="0"].is-working .orrery-motion-ring');
              return {
                reducedMatches: window.matchMedia('(prefers-reduced-motion: reduce)').matches,
                remoteCount: remoteNodes.length,
                inspectedShapes,
                shapeViolations,
                remoteDetails,
                localWorkingRingPresent: Boolean(localWorkingRing),
                localWorkingRingDash: localWorkingRing ? getComputedStyle(localWorkingRing).strokeDasharray : '',
              };
            })()"""
        )

    try:
        normal = inspect_mode(False)
        reduced = inspect_mode(True)
    finally:
        cdp.call("Emulation.setEmulatedMedia", features=[])
        cdp.eval("window.OrreryPeerFixture.setEnabled(false);")

    assert normal["reducedMatches"] is False
    assert reduced["reducedMatches"] is True
    for label, res in (("normal", normal), ("reduced-motion", reduced)):
        assert res["remoteCount"] == 5, label
        assert res["inspectedShapes"] >= 15, label
        assert res["shapeViolations"] == [], f"{label}: {res['shapeViolations']}"
        assert all(not d["hasMotionRing"] for d in res["remoteDetails"]), f"{label}: {res['remoteDetails']}"
        working_remotes = {d["agent"] for d in res["remoteDetails"] if d["working"]}
        halo_remotes = {d["agent"] for d in res["remoteDetails"] if d["hasActiveHalo"]}
        assert working_remotes == {"Atlas", "Echo"}, label
        assert halo_remotes == {"Atlas", "Echo"}, label
        assert res["localWorkingRingPresent"] is True, label
    assert normal["localWorkingRingDash"] != "none"
    assert reduced["localWorkingRingDash"] != "none"


def test_browser_delta_dual_status_badges_and_offline_accessibility(browser_harness):
    """Offline + unconfirmed remote nodes render both non-overlapping badges and announce offline status."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    try:
        res = cdp.eval(
            r"""(async () => {
              document.querySelector('.flight-close')?.click();
              window.OrreryPeerFixture.resetSyntheticState();
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              window.OrreryPeerFixture.setEnabled(true);
              window.OC.setMiniView('network');
              const svg = document.getElementById('orrery');
              svg.removeAttribute('hidden');
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              const readNode = selector => {
                const el = svg.querySelector(selector);
                if (!el) return null;
                const badges = [...el.querySelectorAll('.peer-agent-status-badge')].map(b => ({
                  isUnobserved: b.classList.contains('is-unobserved'),
                  isUnconfirmed: b.classList.contains('is-unconfirmed'),
                  hasCircle: Boolean(b.querySelector('circle')),
                  hasPolygon: Boolean(b.querySelector('polygon')),
                  aria: b.getAttribute('aria-label') || '',
                  title: b.querySelector('title')?.textContent || '',
                  rect: b.getBoundingClientRect().toJSON(),
                }));
                return {
                  aria: el.getAttribute('aria-label') || '',
                  title: el.querySelector(':scope > title')?.textContent || '',
                  badges,
                };
              };

              return {
                delta: readNode('.peer-agent[data-agent="Delta"][data-remote="1"]'),
                horizon: readNode('.peer-agent[data-agent="HorizonPlannerAlpha"][data-remote="1"]'),
                atlas: readNode('.peer-agent[data-agent="Atlas"][data-remote="1"]'),
              };
            })()"""
        )
    finally:
        cdp.eval("window.OrreryPeerFixture.setEnabled(false);")

    delta = res["delta"]
    assert delta is not None
    delta_aria = delta["aria"].lower()
    assert "offline" in delta_aria
    assert "unobserved" in delta_aria
    assert "address unconfirmed" in delta_aria
    assert "offline" in delta["title"].lower()
    assert len(delta["badges"]) == 2

    unobserved = next(b for b in delta["badges"] if b["isUnobserved"])
    unconfirmed = next(b for b in delta["badges"] if b["isUnconfirmed"])
    assert unobserved["hasCircle"] is True
    assert unconfirmed["hasPolygon"] is True
    assert "offline" in unobserved["aria"].lower() and "unobserved" in unobserved["aria"].lower()
    assert "offline" in unobserved["title"].lower() and "unobserved" in unobserved["title"].lower()
    assert "address" in unconfirmed["aria"].lower() and "unconfirmed" in unconfirmed["aria"].lower()
    assert "address" in unconfirmed["title"].lower() and "unconfirmed" in unconfirmed["title"].lower()

    # Confirm the two badges do not overlap on screen.
    r1, r2 = unobserved["rect"], unconfirmed["rect"]
    assert r1["width"] > 0 and r1["height"] > 0 and r2["width"] > 0 and r2["height"] > 0
    overlap_x = min(r1["right"], r2["right"]) - max(r1["left"], r2["left"])
    overlap_y = min(r1["bottom"], r2["bottom"]) - max(r1["top"], r2["top"])
    assert not (overlap_x > 0 and overlap_y > 0), (r1, r2)

    # Single-condition remote node keeps a single diamond badge; confirmed active remote node has none.
    assert len(res["horizon"]["badges"]) == 1
    assert res["horizon"]["badges"][0]["isUnconfirmed"] is True
    assert "expired" in res["horizon"]["badges"][0]["aria"].lower()
    assert res["atlas"]["badges"] == []


def test_browser_soft_hull_1x_label_legibility_desktop_and_phone(browser_harness):
    """1x Mini Graph with 6 live local agents + 3 machines keeps effective machine/node label sizes crisp."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    measured = {}
    try:
        for label, vw, vh, mobile in (
            ("desktop", 1280, 820, False),
            ("phone", 390, 844, True),
        ):
            cdp.call("Emulation.setDeviceMetricsOverride", width=vw, height=vh, deviceScaleFactor=1, mobile=mobile)
            measured[label] = cdp.eval(
                f"""(async () => {{
                  document.querySelector('.flight-close')?.click();
                  window.OrreryPeerFixture.resetSyntheticState();
                  window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
                  window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
                  window.OrreryPeerFixture.setEnabled(true);
                  const svg = document.getElementById('orrery');
                  svg.removeAttribute('hidden');
                  if ({json.dumps(mobile)}) {{
                    const l = document.querySelector('.mail-phone-launcher');
                    if (l && !document.getElementById('mailRail').classList.contains('mail-phone-open')) l.click();
                  }} else if (document.getElementById('mailRail').classList.contains('mail-phone-open')) {{
                    document.querySelector('.mail-phone-close')?.click();
                  }}
                  const live = [
                    {{ name: 'LeadAlpha', running: true, act_state: 'work', decode_tps: 38, annot: {{ role: 'Coordinator' }} }},
                    {{ name: 'WorkerOne', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: {{ role: 'Worker' }} }},
                    {{ name: 'WorkerTwo', running: true, act_state: 'wait', parent_agent: 'LeadAlpha', annot: {{ role: 'Reviewer' }} }},
                    {{ name: 'WorkerThree', running: true, act_state: 'work', parent_agent: 'LeadAlpha', annot: {{ role: 'Builder' }} }},
                    {{ name: 'WorkerFour', running: true, act_state: 'wait', parent_agent: 'WorkerOne', annot: {{ role: 'Tester' }} }},
                    {{ name: 'WorkerFive', running: true, act_state: 'wait', parent_agent: 'WorkerTwo', annot: {{ role: 'Analyst' }} }},
                  ];
                  document.dispatchEvent(new CustomEvent('oc:agents', {{ detail: {{ agents: live }} }}));
                  window.dispatchEvent(new Event('resize'));
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                  const viewport = document.getElementById('miniGraphViewport');
                  await Promise.allSettled(viewport.getAnimations().map(animation => animation.finished));
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

                  const svgRect = svg.getBoundingClientRect();
                  const [, , vbW, vbH] = (svg.getAttribute('viewBox') || '0 0 1 1').split(/\\s+/).map(Number);
                  const scale = Math.min(svgRect.width / vbW, svgRect.height / vbH);
                  const machineEff = [...svg.querySelectorAll('.peer-cloud-label-text')]
                    .map(el => parseFloat(getComputedStyle(el).fontSize) * scale);
                  const nodeEff = [...svg.querySelectorAll('.peer-agent .orrery-caption-name')]
                    .map(el => parseFloat(getComputedStyle(el).fontSize) * scale);
                  const nodeRectH = [...svg.querySelectorAll('.peer-agent .orrery-caption-name')]
                    .map(el => el.getBoundingClientRect().height);
                  const labelRectH = [...svg.querySelectorAll('.peer-cloud-label-pill')]
                    .map(el => el.getBoundingClientRect().height);
                  return {{
                    svgHeight: svgRect.height,
                    vbW,
                    vbH,
                    scale,
                    minMachineEffPx: Math.min(...machineEff),
                    minNodeEffPx: Math.min(...nodeEff),
                    minNodeRectH: Math.min(...nodeRectH),
                    minLabelPillH: Math.min(...labelRectH),
                    cloudCount: svg.querySelectorAll('.peer-cloud').length,
                    localCount: svg.querySelectorAll('.peer-agent[data-remote="0"]').length,
                  }};
                }})()"""
            )
    finally:
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
        cdp.eval(
            """(() => {
              if (document.getElementById('mailRail').classList.contains('mail-phone-open')) {
                document.querySelector('.mail-phone-close')?.click();
              }
              window.OrreryPeerFixture.setEnabled(false);
            })()"""
        )

    desk = measured["desktop"]
    phone = measured["phone"]
    assert desk["cloudCount"] == 3 and desk["localCount"] == 6
    assert phone["cloudCount"] == 3 and phone["localCount"] == 6
    assert desk["svgHeight"] == pytest.approx(200.0, abs=1.0)
    assert phone["svgHeight"] == pytest.approx(200.0, abs=1.0)
    # The mini map defaults tuned on screen draw machine names a little smaller
    # (measured 3.68 px desktop, 3.82 px phone; label pills 6.98 and 6.88 px).
    assert desk["minMachineEffPx"] >= 3.6, desk
    assert desk["minNodeEffPx"] >= 3.84, desk
    assert phone["minMachineEffPx"] >= 3.75, phone
    assert phone["minNodeEffPx"] >= 3.83, phone
    assert desk["minNodeRectH"] >= 4.5 and desk["minLabelPillH"] >= 6.8, desk
    assert phone["minNodeRectH"] >= 4.5 and phone["minLabelPillH"] >= 6.8, phone


def test_browser_lineage_selection_and_focus_mail_edges_and_machine_colors(browser_harness):
    """Verify the qualified Lineage selection and the Focus peer decoration."""
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")

    try:
        res = cdp.eval(
            r"""(async () => {
              document.querySelector('.flight-close')?.click();
              window.OrreryPeerFixture.resetSyntheticState();
              window.OrreryPeerFixture.setPreference('cloudStyle', 'soft-hull');
              window.OrreryPeerFixture.setPreference('phoneGraph', 'network');
              window.OrreryPeerFixture.setEnabled(true);

              const svg = document.getElementById('orrery');
              svg.removeAttribute('hidden');

              // 1) Local-only pre-multi-machine Hierarchy mode active-pane white dot.
              const live = [
                { name: 'LeadNode', running: true, act_state: 'work', annot: { role: 'Lead' } },
                { name: 'HelperNode', running: true, act_state: 'wait', parent_agent: 'LeadNode', annot: { role: 'Helper' } },
              ];
              document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
              window.OrreryPeerFixture.setLiveSnapshot({
                configured: true,
                synthetic: false,
                machines: [
                  { id: 'm-local', mail_instance_id: 'm-local', name: 'local-host', slug: 'local-host', glyph_id: 'diamond', tone_token: 'local', isLocal: true, shareable: true },
                ],
                agents: [
                  { mail_instance_id: 'm-local', agent_id: '1', name: 'LeadNode', isLocal: true, shareable: true, running: true, act_state: 'work' },
                  { mail_instance_id: 'm-local', agent_id: '2', name: 'HelperNode', parent_agent: 'LeadNode', isLocal: true, shareable: true, running: true, act_state: 'wait' },
                ],
                messages: [],
              });
              window.OC.setMiniView('orrery');
              document.dispatchEvent(new CustomEvent('oc:stage-agent', { detail: { name: 'LeadNode' } }));
              // In local fallback mode, mock OC.activeAgent isn't bound to tmux; check via synthetic active check below.
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              // 2) Multi-machine Hierarchy with custom machine.color overriding tone_token, emoji pill, hexagon, peer-d, and round-trip messages.
              window.OrreryPeerFixture.setLiveSnapshot({
                configured: true,
                synthetic: false,
                machines: [
                  { id: 'm-local', mail_instance_id: 'm-local', name: 'local-host', slug: 'local-host', glyph_id: 'hexagon', tone_token: 'local', isLocal: true, shareable: true },
                  { id: 'm-custom', mail_instance_id: 'm-custom', name: 'amber-host', slug: 'amber-host', glyph_id: 'emoji', emoji: '🧪', tone_token: 'peer-b', color: '#f2b65a', isLocal: false, shareable: true },
                  { id: 'm-peerd', mail_instance_id: 'm-peerd', name: 'rose-host', slug: 'rose-host', glyph_id: 'hexagon', tone_token: 'peer-d', isLocal: false, shareable: true },
                ],
                agents: [
                  { mail_instance_id: 'm-local', agent_id: '1', name: 'LeadNode', isLocal: true, shareable: true, running: true, act_state: 'work' },
                  { mail_instance_id: 'm-local', agent_id: '2', name: 'HelperNode', parent_agent: 'LeadNode', isLocal: true, shareable: true, running: true, act_state: 'wait' },
                  { mail_instance_id: 'm-custom', agent_id: '3', name: 'AmberRemote', isLocal: false, shareable: true, running: true, act_state: 'work' },
                  { mail_instance_id: 'm-peerd', agent_id: '4', name: 'RoseRemote', isLocal: false, shareable: true, running: true, act_state: 'wait' },
                ],
                messages: [
                  {
                    id: 'rt-1', delivery_state: 'delivered', shareable: true,
                    sender_party: { party: { v: 1, mail_instance_id: 'm-local', agent_id: '1' }, party_key: 'v1:m-local:1', name: 'LeadNode', isLocal: true },
                    recipients: [{ party: { v: 1, mail_instance_id: 'm-custom', agent_id: '3' }, party_key: 'v1:m-custom:3', name: 'AmberRemote', isLocal: false }],
                    subject: 'To Amber', ts: 1765000100,
                  },
                  {
                    id: 'rt-2', delivery_state: 'delivered', shareable: true,
                    sender_party: { party: { v: 1, mail_instance_id: 'm-custom', agent_id: '3' }, party_key: 'v1:m-custom:3', name: 'AmberRemote', isLocal: false },
                    recipients: [{ party: { v: 1, mail_instance_id: 'm-local', agent_id: '1' }, party_key: 'v1:m-local:1', name: 'LeadNode', isLocal: true }],
                    subject: 'Back from Amber', ts: 1765000200,
                  },
                  {
                    id: 'to-rose', delivery_state: 'delivered', shareable: true,
                    sender_party: { party: { v: 1, mail_instance_id: 'm-local', agent_id: '1' }, party_key: 'v1:m-local:1', name: 'LeadNode', isLocal: true },
                    recipients: [{ party: { v: 1, mail_instance_id: 'm-peerd', agent_id: '4' }, party_key: 'v1:m-peerd:4', name: 'RoseRemote', isLocal: false }],
                    subject: 'To Rose', ts: 1765000300,
                  },
                ],
              });
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              // Click AmberRemote in Hierarchy to open qualified AmberRemote@amber-host tab (sets OC.activeAgent()).
              const amberNode = svg.querySelector('.peer-agent[data-agent="AmberRemote"][data-remote="1"]');
              amberNode.dispatchEvent(new MouseEvent('click', { bubbles: true }));
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

              const activeDotsHierarchy = [...svg.querySelectorAll('.mini-active-dot')].map(d => ({
                agent: d.closest('.mini-agent')?.dataset.agent,
                remote: d.closest('.mini-agent')?.dataset.remote,
                fill: d.getAttribute('fill'),
              }));
              const activeAgentAfterRemoteClick = window.OC.activeAgent();

              const lineageMailLines = svg.querySelectorAll('.orrery-mail-edge').length;
              window.OC.setMiniView('network');
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              const customCloud = svg.querySelector('.peer-cloud[data-machine-id="m-custom"]');
              const customPill = svg.querySelector('.peer-cloud-label[data-machine-id="m-custom"]');
              const focusAmberNode = svg.querySelector('.peer-agent[data-agent="AmberRemote"]');
              const customRing = focusAmberNode.querySelector('.peer-agent-ring');
              const peerdCloud = svg.querySelector('.peer-cloud[data-machine-id="m-peerd"]');

              const colorPriority = {
                cloudRgbVar: customCloud?.style.getPropertyValue('--cloud-rgb') || '',
                pillRgbVar: customPill?.style.getPropertyValue('--cloud-rgb') || '',
                nodeRingColorVar: focusAmberNode.style.getPropertyValue('--peer-ring-color') || '',
                nodeRingStroke: customRing ? getComputedStyle(customRing).stroke : '',
                peerdRgbVar: peerdCloud?.style.getPropertyValue('--cloud-rgb') || '',
                emojiText: customPill?.querySelector('.peer-cloud-label-emoji')?.textContent || '',
                emojiPolygons: customPill ? customPill.querySelectorAll('polygon').length : -1,
                localGlyphText: svg.querySelector('.peer-cloud-label[data-machine-id="m-local"] .peer-cloud-label-glyph')?.textContent || '',
              };

              const focusRtEdges = [...svg.querySelectorAll('.peer-mail-edge-group')].filter(g => {
                const a = g.dataset.edgeFrom, b = g.dataset.edgeTo;
                return (a === 'LeadNode' && b === 'AmberRemote') || (a === 'AmberRemote' && b === 'LeadNode');
              }).map(g => ({
                count: Number(g.dataset.edgeCount),
                d: g.querySelector('.orrery-mail-edge-core')?.getAttribute('d') || '',
              }));

              return {
                activeAgentAfterRemoteClick,
                activeDotsHierarchy,
                lineageMailLines,
                focusRtEdges,
                colorPriority,
              };
            })()"""
        )
    finally:
        cdp.eval("window.OrreryPeerFixture.setEnabled(false); window.OC.setMiniView('network');")

    assert res["activeAgentAfterRemoteClick"] == "AmberRemote@amber-host"
    assert res["activeDotsHierarchy"] == [{"agent": "AmberRemote", "remote": "1", "fill": "#ffffff"}]
    assert res["lineageMailLines"] == 0
    assert len(res["focusRtEdges"]) == 1
    assert res["focusRtEdges"][0]["count"] == 2
    assert "L" in res["focusRtEdges"][0]["d"] and "Q" not in res["focusRtEdges"][0]["d"]
    cp = res["colorPriority"]
    assert cp["cloudRgbVar"] == "242,182,90"
    assert cp["pillRgbVar"] == "242,182,90"
    assert cp["nodeRingColorVar"] == "#f2b65a"
    assert "242" in cp["nodeRingStroke"] or "0.949" in cp["nodeRingStroke"]
    assert cp["peerdRgbVar"] == "232,127,154"
    assert cp["emojiText"] == "🧪"
    assert cp["emojiPolygons"] == 0
    assert cp["localGlyphText"] == ""
