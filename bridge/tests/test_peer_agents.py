"""Contract tests for the multi-machine remote Agents roster module.

Covers:
- The public remote-agent set, typed party keys, and privacy filtering.
- Same-name identification data (glyph, registered machine name, border
  pattern) and the pending / expired / stale / unseen status distinctions.
- The strict Mail-only action surface on remote rows and icon-only buttons.
- Local same-name badges and their complete removal when the preview is off.
- Desktop and narrow-phone styling guarantees for machine-name wrapping.
- Cleanup in the standard Demo session and on a disabled render.

DOM checks run the real module in headless Chromium when one is available;
they are skipped otherwise so the rest of the suite still runs.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
PEER_AGENTS = BRIDGE / "peer_agents.js"
PEER_FIXTURE = BRIDGE / "peer_fixture.js"
NODE = shutil.which("node")
CHROME = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)

FORBIDDEN_ACTIONS = (
    "terminal",
    "reader",
    "spawn",
    "approve",
    "exit",
    "reboot",
    "edit",
    "pin",
    "bulk",
)


def run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    full = (
        "const F = require(" + json.dumps(str(PEER_FIXTURE)) + ");\n"
        "const A = require(" + json.dumps(str(PEER_AGENTS)) + ");\n"
        + script
    )
    result = subprocess.run([NODE, "-e", full], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_public_remote_agents_are_keyed_and_private_machines_are_excluded():
    data = run_node(
        """
        const local = [{name: 'Atlas'}, {name: 'Beacon'}, {name: 'HorizonPlannerAlpha'}];
        const model = A.buildModel(F, {localAgents: local}, {enabled: true});
        const rows = model.remoteAgents.map(a => ({
          key: a.partyKey,
          name: a.name,
          machine: a.machineName,
          glyph: a.machineGlyph,
          pattern: a.machinePattern,
          status: a.addressStatus,
          presence: a.presenceObserved,
          stale: a.directoryStale,
          running: a.running,
        }));
        console.log(JSON.stringify({
          active: model.active,
          rows,
          collisions: Object.keys(model.collisions).sort(),
          localMachine: model.localMachine,
          partyFallback: A.partyKeyFor(F, {party: {mail_instance_id: 'inst-x', agent_id: '7'}}),
        }));
        """
    )
    assert data["active"] is True
    rows = data["rows"]
    assert len(rows) == 5
    assert len({row["key"] for row in rows}) == 5
    assert all(row["key"].startswith("v1:") for row in rows)
    assert "privatelab" not in " ".join(row["key"] for row in rows).lower()
    assert all(row["name"] != "VaultWatcher" for row in rows)

    by_name = {}
    for row in rows:
        by_name.setdefault((row["name"], row["machine"]), row)
    assert by_name[("Atlas", "Workstation")]["glyph"] == "\u25B2"
    assert by_name[("Echo", "Cluster")]["glyph"] == "\u25CF"
    assert by_name[("Echo", "Cluster")]["pattern"] == "dotted"
    assert by_name[("Atlas", "Workstation")]["pattern"] == "dashed"

    # Same-name collision names are known to the module.
    assert data["collisions"] == ["Atlas", "HorizonPlannerAlpha"]

    # Status distinctions: pending Delta, expired Horizon on Cluster, stale
    # directory on both Cluster agents, and unobserved presence on Delta.
    delta = by_name[("Delta", "Workstation")]
    assert delta["status"] == "pending"
    assert delta["presence"] is False
    assert delta["running"] is False
    expired = by_name[("HorizonPlannerAlpha", "Cluster")]
    assert expired["status"] == "expired"
    assert expired["stale"] is True
    assert by_name[("Echo", "Cluster")]["stale"] is True

    assert data["localMachine"]["name"] == "Studio"
    assert data["localMachine"]["glyph"] == "\u25C6"
    assert data["partyFallback"] == "v1:inst-x:7"


def test_preview_gate_disabled_and_demo_are_inactive():
    data = run_node(
        """
        const off = A.buildModel(F, {localAgents: []}, {enabled: false});
        const demo = (() => {
          globalThis.OrreryDemo = {on: true};
          const model = A.buildModel(F, {localAgents: []}, {enabled: true});
          delete globalThis.OrreryDemo;
          return model;
        })();
        const missing = (() => {
          const saved = globalThis.OrreryPeerFixture;
          delete globalThis.OrreryPeerFixture;
          const model = A.buildModel(null, {localAgents: []}, {enabled: true});
          globalThis.OrreryPeerFixture = saved;
          return model;
        })();
        console.log(JSON.stringify({
          off: {active: off.active, reason: off.reason, rows: off.remoteAgents.length},
          demo: {active: demo.active, reason: demo.reason, rows: demo.remoteAgents.length},
          missing: {active: missing.active, reason: missing.reason},
          actions: A.ACTION_SPECS.map(spec => spec.action),
          forbidden: A.ALLOWED_REMOTE_ACTIONS,
        }));
        """
    )
    assert data["off"] == {"active": False, "reason": "disabled", "rows": 0}
    assert data["demo"] == {"active": False, "reason": "demo", "rows": 0}
    assert data["missing"] == {"active": False, "reason": "fixture_missing"}
    assert data["actions"] == ["mail_open", "mail_send"]
    assert data["forbidden"] == ["mail_open", "mail_send"]


def test_styles_are_non_color_and_keep_machine_names_on_narrow_screens():
    css = run_node("console.log(JSON.stringify(A.ROSTER_CSS));")
    assert ".agent.peer-agent" in css
    for pattern in ("solid", "dashed", "dotted", "double"):
        assert f'data-peer-pattern="{pattern}"' in css
    assert 'data-peer-address="pending"' in css
    assert 'data-peer-address="expired"' in css
    assert 'data-peer-presence="unobserved"' in css
    assert 'data-peer-directory="stale"' in css
    # Machine names wrap instead of being truncated with an ellipsis.
    assert "text-overflow:clip" in css
    assert "ellipsis" not in css
    assert "white-space:normal" in css
    assert "overflow-wrap:anywhere" in css
    assert "@media (max-width:560px)" in css
    assert "@media (max-width:380px)" in css
    assert ".peer-local-badge" in css


def test_module_wires_only_the_two_mail_actions_through_the_public_hooks():
    source = PEER_AGENTS.read_text(encoding="utf-8")
    assert "registerAgentsRenderer" in source
    assert "isActionAllowedForAgent" in source
    assert "iconButtonAttrs" in source
    assert "openMailForParty" in source
    assert "composeMailToParty" in source
    assert "data-peer-remote" in source
    assert "data-peer-synthetic" in source
    assert "data-peer-party-key" in source
    assert "OrreryDemo" in source


HARNESS_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><style>
body{background:#111;color:#eee;font-family:sans-serif}
#roster{width:340px}
.agent{display:grid;grid-template-columns:34px minmax(0,1fr);gap:10px;padding:6px}
.cbody{min-width:0;display:flex;flex-direction:column;gap:3px}
.crow1{display:flex;align-items:baseline;gap:8px}
.cname{font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
</style></head><body>
<div id="roster"><div class="scroll">
<div class="agent" data-name="Atlas" data-agent="Atlas"><div class="medal"></div><div class="cbody"><div class="crow1"><span class="cname">Atlas</span></div></div></div>
<div class="agent" data-name="Beacon" data-agent="Beacon"><div class="medal"></div><div class="cbody"><div class="crow1"><span class="cname">Beacon</span></div></div></div>
<div class="agent" data-name="HorizonPlannerAlpha" data-agent="HorizonPlannerAlpha"><div class="medal"></div><div class="cbody"><div class="crow1"><span class="cname">HorizonPlannerAlpha</span></div></div></div>
<div class="roster-past" id="rosterPast" hidden></div>
</div></div>
<script src="peer_fixture.js"></script>
<script>
const roster = document.getElementById('roster');
const past = document.getElementById('rosterPast');
const localAgents = [{name: 'Atlas'}, {name: 'Beacon'}, {name: 'HorizonPlannerAlpha'}];
window.OC = {peer: {
  rosterHost: () => roster,
  rosterBeforeNode: () => past,
  openMailForParty: party => { window.__openParty = party; },
  composeMailToParty: party => { window.__composeParty = party; },
  registerAgentsRenderer: renderer => {
    window.__renderer = renderer;
    renderer.render({localAgents, rosterEl: roster, beforeNode: past});
  },
}};
if (location.search.indexOf('demo=1') >= 0) window.OrreryDemo = {on: true};
if (location.search.indexOf('mode=off') >= 0 || location.search.indexOf('demo=1') >= 0) {
  const stale = document.createElement('div');
  stale.className = 'agent peer-agent';
  stale.setAttribute('data-peer-synthetic', '1');
  stale.setAttribute('data-peer-remote', '1');
  stale.setAttribute('data-peer-party-key', 'v1:inst-privatelab-04:401');
  stale.textContent = 'stale';
  roster.insertBefore(stale, past);
  const badge = document.createElement('span');
  badge.setAttribute('data-peer-local-badge', '1');
  badge.textContent = 'stale';
  roster.querySelector('.agent[data-name="Atlas"] .crow1').appendChild(badge);
  roster.querySelector('.agent[data-name="Atlas"]').setAttribute('data-peer-name-collision', '1');
}
</script>
<script src="peer_agents.js"></script>
<script>
try {
  const openButton = document.querySelector('[data-peer-action="mail_open"]');
  if (openButton) openButton.click();
  const sendButton = document.querySelector('[data-peer-action="mail_send"]');
  if (sendButton) sendButton.click();
  document.body.setAttribute('data-peer-open', window.__openParty ? JSON.stringify(window.__openParty) : '');
  document.body.setAttribute('data-peer-compose', window.__composeParty ? JSON.stringify(window.__composeParty) : '');
} catch (error) {
  document.body.setAttribute('data-peer-error', String(error));
}
</script>
</body></html>
"""

VOID_ELEMENTS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class DomNode:
    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children = []
        self.text_parts = []

    @property
    def text(self):
        return "".join(self.text_parts)

    def find_all(self, predicate):
        found = []
        if predicate(self):
            found.append(self)
        for child in self.children:
            found.extend(child.find_all(predicate))
        return found


class DomParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = DomNode("#document", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = DomNode(tag, dict(attrs), self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_ELEMENTS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = DomNode(tag, dict(attrs), self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        for node in self.stack:
            node.text_parts.append(data)


def parse_html(source: str) -> DomNode:
    parser = DomParser()
    parser.feed(source)
    return parser.root


def dump_dom(tmp_path: Path, query: str) -> str:
    if not CHROME:
        pytest.skip("chromium is not installed")
    harness = tmp_path / "harness.html"
    shutil.copyfile(PEER_FIXTURE, tmp_path / "peer_fixture.js")
    shutil.copyfile(PEER_AGENTS, tmp_path / "peer_agents.js")
    harness.write_text(HARNESS_HTML, encoding="utf-8")
    profile = tmp_path / ("profile-" + re.sub(r"[^a-z0-9]+", "-", (query or "base").lower()))
    url = "file://" + str(harness) + query
    result = subprocess.run(
        [
            CHROME,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--allow-file-access-from-files",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            "--virtual-time-budget=1500",
            "--dump-dom",
            url,
        ],
        text=True,
        capture_output=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def by_attr(node: DomNode, name: str, value: str | None = None):
    def predicate(candidate):
        if name not in candidate.attrs:
            return False
        return value is None or candidate.attrs[name] == value
    return node.find_all(predicate)


def has_class(node: DomNode, name: str):
    return name in (node.attrs.get("class") or "").split()


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_enabled_render_builds_only_mail_rows_with_machine_identity(tmp_path):
    document = parse_html(dump_dom(tmp_path, "?peer_preview=1"))
    rows = by_attr(document, "data-peer-synthetic", "1")
    assert len(rows) == 5
    assert all(row.attrs.get("data-peer-remote") == "1" for row in rows)
    assert all(has_class(row, "peer-agent") for row in rows)

    keys = [row.attrs.get("data-peer-party-key", "") for row in rows]
    assert len(set(keys)) == 5
    assert all(key.startswith("v1:") for key in keys)
    assert not any("privatelab" in key.lower() for key in keys)
    assert {row.attrs.get("data-peer-machine-name") for row in rows} == {"Workstation", "Cluster"}
    assert {row.attrs.get("data-peer-pattern") for row in rows} == {"dashed", "dotted"}

    for row in rows:
        machine = next((child for child in row.find_all(lambda n: has_class(n, "peer-machine"))), None)
        assert machine is not None
        assert machine.attrs.get("data-peer-machine-glyph") in {"\u25B2", "\u25CF"}
        assert "Workstation" in machine.text or "Cluster" in machine.text
        assert row.attrs.get("aria-label")
        assert "Remote agent on" in row.attrs["aria-label"]

    # Pending / expired / stale / unseen each get an explicit, textual chip.
    chip = lambda name, value: [
        node for node in by_attr(document, name, value) if has_class(node, "peer-chip")
    ]
    pending = chip("data-peer-address", "pending")
    expired = chip("data-peer-address", "expired")
    stale = chip("data-peer-directory", "stale")
    unseen = chip("data-peer-presence", "unobserved")
    assert len(pending) == 1 and "Address pending" in pending[0].text
    assert len(expired) == 1 and "Address expired" in expired[0].text
    assert len(stale) == 2 and all("Directory stale" in chip.text for chip in stale)
    assert len(unseen) == 1 and "Not seen" in unseen[0].text

    buttons = by_attr(document, "data-peer-action")
    assert len(buttons) == 10
    assert {button.attrs["data-peer-action"] for button in buttons} == {"mail_open", "mail_send"}
    assert all(button.tag == "button" for button in buttons)
    assert all(button.attrs.get("title") for button in buttons)
    assert all(button.attrs.get("aria-label") for button in buttons)
    assert all(button.attrs.get("data-touch-hint") for button in buttons)
    assert all(
        button.attrs.get("data-action") in {"mail_open", "mail_send"}
        for button in buttons
    )
    for action in FORBIDDEN_ACTIONS:
        assert not by_attr(document, "data-action", action)

    # Clicking the icon-only buttons reaches the public party hooks.
    body = document.find_all(lambda node: node.tag == "body")[0]
    opened = json.loads(body.attrs.get("data-peer-open") or "null")
    composed = json.loads(body.attrs.get("data-peer-compose") or "null")
    assert opened and opened["mail_instance_id"] == "inst-workstation-02"
    assert opened["agent_id"] == "201"
    assert composed and composed["mail_instance_id"] == "inst-workstation-02"
    assert composed["agent_id"] == "201"
    assert document.find_all(lambda node: node.attrs.get("data-peer-error")) == []

    # Same-name local rows receive a glyph + registered local machine badge.
    badges = by_attr(document, "data-peer-local-badge", "1")
    assert len(badges) == 2
    assert all(badge.attrs.get("data-peer-local-machine") == "Studio" for badge in badges)
    assert all("\u25C6" in badge.text and "Studio" in badge.text for badge in badges)
    atlas_row = next(
        row for row in by_attr(document, "data-name", "Atlas")
        if has_class(row, "agent")
    )
    assert "Studio" in atlas_row.text
    assert len(by_attr(document, "data-peer-name-collision", "1")) == 2


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_off_and_demo_renders_remove_rows_badges_and_styles(tmp_path):
    for query in ("?mode=off", "?peer_preview=1&demo=1"):
        document = parse_html(dump_dom(tmp_path, query))
        assert by_attr(document, "data-peer-synthetic", "1") == [], query
        assert by_attr(document, "data-peer-local-badge", "1") == [], query
        assert by_attr(document, "data-peer-name-collision", "1") == [], query
        assert by_attr(document, "data-peer-local-machine") == [], query
        assert not any(
            node.attrs.get("id") == "peer-agents-styles"
            for node in document.find_all(lambda candidate: True)
        ), query
        # The live local rows survive untouched.
        local_rows = [
            row for row in by_attr(document, "data-name")
            if has_class(row, "agent")
        ]
        assert len(local_rows) == 3, query
        assert {row.attrs["data-name"] for row in local_rows} == {
            "Atlas", "Beacon", "HorizonPlannerAlpha",
        }, query
        assert by_attr(document, "data-peer-error") == [], query


def test_prefs_sync_fires_peer_preview_changed_for_peer_keys():
    prefs_sync = (BRIDGE / "prefs_sync.js").read_text(encoding="utf-8")
    assert "oc-settings-peer-" in prefs_sync
    assert "oc:peer-preview-changed" in prefs_sync
    data = run_node(
        """
        const dispatched = [];
        const store = {
          _d: { 'oc-settings-peer-preview': '1' },
          getItem(k) { return Object.prototype.hasOwnProperty.call(this._d, k) ? this._d[k] : null; },
          setItem(k, v) { this._d[k] = String(v); },
          removeItem(k) { delete this._d[k]; },
        };
        function FakeStorage() {}
        FakeStorage.prototype.setItem = function(k, v) { this._d[k] = String(v); };
        FakeStorage.prototype.removeItem = function(k) { delete this._d[k]; };
        Object.setPrototypeOf(store, FakeStorage.prototype);
        let pollCallback = null;
        let reqCount = 0;
        class FakeXHR {
          open(method, url, asyncFlag) { this.method = method; this.url = url; this.asyncFlag = asyncFlag; }
          setRequestHeader() {}
          send() {
            reqCount++;
            this.readyState = 4;
            this.status = 200;
            if (reqCount === 1) {
              this.responseText = JSON.stringify({ rev: 1, prefs: { 'oc-settings-peer-preview': '1' } });
              this.onreadystatechange();
            } else {
              this.responseText = JSON.stringify({ rev: 2, prefs: { 'oc-settings-peer-preview': '0' } });
              this.onreadystatechange();
            }
          }
        }
        globalThis.Storage = FakeStorage;
        globalThis.XMLHttpRequest = FakeXHR;
        globalThis.CustomEvent = function(type, init) { this.type = type; this.detail = init && init.detail; };
        globalThis.document = {
          hidden: false,
          dispatchEvent(ev) { dispatched.push({ type: ev.type, detail: ev.detail }); },
          addEventListener() {},
        };
        globalThis.setInterval = fn => { pollCallback = fn; return 1; };
        globalThis.window = globalThis;
        globalThis.localStorage = store;
        globalThis.OrreryPeerFixture = F;
        require(""" + json.dumps(str(BRIDGE / "prefs_sync.js")) + """);
        pollCallback();
        console.log(JSON.stringify({ stored: store.getItem('oc-settings-peer-preview'), dispatched }));
        """
    )
    assert data["stored"] == "0"
    assert any(ev["type"] == "oc:prefs-changed" and "oc-settings-peer-preview" in ev["detail"]["keys"] for ev in data["dispatched"])
    peer_events = [ev for ev in data["dispatched"] if ev["type"] == "oc:peer-preview-changed"]
    assert len(peer_events) == 1
    assert peer_events[0]["detail"]["enabled"] is False
    assert peer_events[0]["detail"]["source"] == "prefs_sync"


from test_conversation_review_regressions import cockpit, stable_roster  # noqa: E402


def test_cockpit_peer_action_buttons_render_single_svg_after_upgrade(cockpit):
    """Real Cockpit check: button_language.js upgrade() must never duplicate SVGs on .peer-action buttons."""
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'CoordinatorAlpha',running:true,program:'claude-code',category:'agent',annot:{role:'Coordinator'}},
        {name:'WorkerBeta',running:true,program:'codex',category:'agent',annot:{role:'Worker'}}];
      for(const [i,name] of ['CoordinatorAlpha','WorkerBeta'].entries())createPane(name,{paneId:'%'+(910+i),windowId:'@'+(910+i),width:80,height:20});
      setActive('%910');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      if(window.OrreryButtonLanguage)window.OrreryButtonLanguage.upgrade();""")
    wait("document.querySelectorAll('.agent.peer-agent .peer-action').length===10")

    result = js("""(() => {
      if(window.OrreryButtonLanguage)window.OrreryButtonLanguage.upgrade();
      const buttons = [...document.querySelectorAll('.agent.peer-agent .peer-action')];
      return buttons.map(btn => ({
        action: btn.getAttribute('data-peer-action'),
        icon: btn.getAttribute('data-icon'),
        iconReady: btn.getAttribute('data-icon-ready'),
        svgCount: btn.querySelectorAll('svg').length,
      }));
    })()""")
    assert len(result) == 10
    for btn in result:
        assert btn["action"] in {"mail_open", "mail_send"}, btn
        assert btn["icon"] in {"mail", "send"}, btn
        assert btn["iconReady"] == "1", btn
        assert btn["svgCount"] == 1, btn


def test_cockpit_local_collision_badge_tracks_live_local_machine_name(cockpit):
    """Real Cockpit check: local collision badges use 'This machine' when live agents exist and re-sync on oc:agents."""
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[];
      currentAgents=[];
      renderRoster();
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("document.querySelectorAll('.agent.peer-agent').length===5")
    assert js("OC.peer.localMachineName()") == "Studio"

    # Live agents arrive asynchronously, including same-name Atlas and HorizonPlannerAlpha.
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[
        {name:'Atlas',running:true,act_state:'work',program:'claude-code',category:'agent',annot:{role:'Release planner'}},
        {name:'Beacon',running:true,act_state:'wait',program:'codex',category:'agent',annot:{role:'Coordinator'}},
        {name:'HorizonPlannerAlpha',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Scheduler'}}];
      renderRoster();""")
    wait("document.querySelectorAll('[data-peer-local-badge=\"1\"]').length===2")

    badges = js("""(() => {
      const found = [...document.querySelectorAll('[data-peer-local-badge="1"]')].map(el => ({
        agent: el.closest('.agent')?.getAttribute('data-name') || '',
        machine: el.getAttribute('data-peer-local-machine') || '',
        text: el.textContent || '',
        aria: el.getAttribute('aria-label') || '',
      }));
      // Verify an existing stale badge text updates in place on re-render.
      const first = document.querySelector('[data-peer-local-badge="1"]');
      first.setAttribute('data-peer-local-machine', 'Studio');
      first.textContent = '\u25C6 Studio';
      document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: liveRosterAgents } }));
      const refreshed = [...document.querySelectorAll('[data-peer-local-badge="1"]')].map(el => ({
        machine: el.getAttribute('data-peer-local-machine') || '',
        text: el.textContent || '',
      }));
      const rosterText = document.getElementById('roster')?.textContent || '';
      OrreryPeerFixture.setEnabled(false);
      return { found, refreshed, rosterText };
    })()""")
    assert {b["agent"] for b in badges["found"]} == {"Atlas", "HorizonPlannerAlpha"}
    for b in badges["found"]:
        assert b["machine"] == "This machine", b
        assert "\u25C6 This machine" in b["text"], b
        assert "Studio" not in b["text"] and "Studio" not in b["aria"], b
    for b in badges["refreshed"]:
        assert b["machine"] == "This machine", b
        assert "\u25C6 This machine" in b["text"], b
    assert "Studio" not in badges["rosterText"]
