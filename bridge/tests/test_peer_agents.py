"""Contract tests for the multi-machine remote Agents roster module.

Covers:
- Per-machine grouping in snapshot.machines order, preserving online empty
  remote machines and hiding private machines.
- Collapsible per-machine headers with exact cloud glyph, Soft Nebula tone,
  machine name, total/working counts, default folded state, and fail-safe
  localStorage persistence (`oc-peer-rail-open`).
- Local-style expanded remote cards (portrait, provider badge, clean base name,
  role, model, context bar, and accurate working/waiting/offline state).
- Removal of noisy status strings ("Address confirmed", "Not seen") in favor
  of compact icon-only indicators for expired/stale/offline states only.
- Demo mode compatibility (OrreryDemo.on + OrreryDemo.mask) and clean removal
  when Peer Mail is disabled.
- Strict Mail-only action surface on remote rows.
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


def test_public_remote_agents_grouped_by_machine_and_private_excluded():
    data = run_node(
        """
        const local = [{name: 'Atlas'}, {name: 'Beacon'}, {name: 'HorizonPlannerAlpha'}];
        const model = A.buildModel(F, {localAgents: local}, {enabled: true});
        const rows = model.remoteAgents.map(a => ({
          key: a.partyKey,
          name: a.name,
          machine: a.machineName,
          glyph: a.machineGlyph,
          tone: a.machineTone,
          pattern: a.machinePattern,
          status: a.addressStatus,
          presence: a.presenceObserved,
          stale: a.directoryStale,
          running: a.running,
          actState: a.actState,
        }));
        const groups = model.machineGroups.map(g => ({
          machineId: g.machineId,
          name: g.machineName,
          glyph: g.glyph,
          tone: g.toneToken,
          total: g.totalCount,
          working: g.workingCount,
          agents: g.agents.map(a => a.name),
        }));

        // Live-style snapshot with @machine suffix, empty online remote machine,
        // empty offline remote machine, and glyph_id without explicit glyph.
        F.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'LocalBox', slug: 'localbox', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-alpha', mail_instance_id: 'inst-alpha', name: 'AlphaNode', slug: 'alphanode', glyph_id: 'triangle', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-empty-on', mail_instance_id: 'inst-empty-on', name: 'EmptyOnline', slug: 'emptyon', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-empty-off', mail_instance_id: 'inst-empty-off', name: 'EmptyOffline', slug: 'emptyoff', glyph: '\u25A0', tone_token: 'peer-c', isLocal: false, shareable: true, status: 'offline', connection: { state: 'offline' } },
          ],
          agents: [
            { mail_instance_id: 'inst-alpha', agent_id: '11', name: 'Curie@alphanode', isLocal: false, shareable: true, running: true, act_state: 'work', model: 'claude-sonnet', provider: 'anthropic', ctx_used: 44, annot: { role: 'Verifier' }, address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-alpha', agent_id: '12', name: 'Turing', isLocal: false, shareable: true, running: true, act_state: 'wait', model: 'codex-default', provider: 'openai', ctx_used: 42000, ctx_window: 200000, address_confirmation: { status: 'confirmed' } },
          ],
        });
        const liveModel = A.buildModel(F, {localAgents: []}, {enabled: true});
        F.clearLiveSnapshot();

        console.log(JSON.stringify({
          active: model.active,
          rows,
          groups,
          collisions: Object.keys(model.collisions).sort(),
          localMachine: model.localMachine,
          partyFallback: A.partyKeyFor(F, {party: {mail_instance_id: 'inst-x', agent_id: '7'}}),
          liveGroups: liveModel.machineGroups.map(g => ({
            id: g.machineId, name: g.machineName, glyph: g.glyph, tone: g.toneToken,
            total: g.totalCount, working: g.workingCount,
            agents: g.agents.map(a => ({ name: a.name, model: a.model, ctxUsed: a.ctxUsed, role: a.role })),
          })),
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

    assert data["groups"] == [
        {
            "machineId": "inst-workstation-02",
            "name": "Workstation",
            "glyph": "\u25B2",
            "tone": "peer-a",
            "total": 3,
            "working": 1,
            "agents": ["Atlas", "Cipher", "Delta"],
        },
        {
            "machineId": "inst-cluster-03",
            "name": "Cluster",
            "glyph": "\u25CF",
            "tone": "peer-b",
            "total": 2,
            "working": 1,
            "agents": ["Echo", "HorizonPlannerAlpha"],
        },
    ]

    assert data["collisions"] == ["Atlas", "HorizonPlannerAlpha"]
    assert data["localMachine"]["name"] == "Studio"
    assert data["localMachine"]["glyph"] == "\u25C6"
    assert data["localMachine"]["tone_token"] == "local"
    assert data["partyFallback"] == "v1:inst-x:7"

    # Live model keeps empty online remote machine, drops empty offline one, strips @machine,
    # resolves glyph from glyph_id, and normalizes both percentage and token ctx_used.
    assert data["liveGroups"] == [
        {
            "id": "inst-alpha",
            "name": "AlphaNode",
            "glyph": "\u25B2",
            "tone": "peer-a",
            "total": 2,
            "working": 1,
            "agents": [
                {"name": "Curie", "model": "claude-sonnet", "ctxUsed": 44, "role": "Verifier"},
                {"name": "Turing", "model": "codex-default", "ctxUsed": 21, "role": ""},
            ],
        },
        {
            "id": "inst-empty-on",
            "name": "EmptyOnline",
            "glyph": "\u25CF",
            "tone": "peer-b",
            "total": 0,
            "working": 0,
            "agents": [],
        },
    ]


def test_preview_gate_disabled_and_demo_behavior():
    data = run_node(
        """
        const off = A.buildModel(F, {localAgents: []}, {enabled: false});
        const demoOff = (() => {
          globalThis.OrreryDemo = {on: true};
          const model = A.buildModel(F, {localAgents: []}, {enabled: false});
          delete globalThis.OrreryDemo;
          return model;
        })();
        const demoOn = (() => {
          globalThis.OrreryDemo = {on: true, mask: s => '[masked]'};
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
          demoOff: {active: demoOff.active, reason: demoOff.reason, rows: demoOff.remoteAgents.length},
          demoOn: {active: demoOn.active, reason: demoOn.reason, groups: demoOn.machineGroups.length, rows: demoOn.remoteAgents.length},
          missing: {active: missing.active, reason: missing.reason},
          actions: A.ACTION_SPECS.map(spec => spec.action),
          allowed: A.ALLOWED_REMOTE_ACTIONS,
        }));
        """
    )
    assert data["off"] == {"active": False, "reason": "disabled", "rows": 0}
    assert data["demoOff"] == {"active": False, "reason": "disabled", "rows": 0}
    assert data["demoOn"] == {"active": True, "reason": "enabled", "groups": 2, "rows": 5}
    assert data["missing"] == {"active": False, "reason": "fixture_missing"}
    assert data["actions"] == ["mail_open", "mail_send"]
    assert data["allowed"] == ["mail_open", "mail_send"]


def test_styles_include_soft_nebula_tones_collapsible_groups_and_wrap_safely():
    css = run_node("console.log(JSON.stringify(A.ROSTER_CSS));")
    assert ".peer-machine-group" in css
    assert ".peer-machine-header" in css
    assert ".peer-machine-body[hidden]{display:none;}" in css
    assert ".agent.peer-agent" in css
    assert ".roster-context" in css
    assert ".agent-detail-meter" in css
    assert ".agent.peer-agent.is-offline" in css
    # Exact Soft Nebula palette for Dark & Light themes.
    for token in (
        "--cloud-rgb:242,182,90;--cloud-ink:#f2b65a",
        "--cloud-rgb:104,182,214;--cloud-ink:#68b6d6",
        "--cloud-rgb:174,146,224;--cloud-ink:#ae92e0",
        "--cloud-rgb:218,134,168;--cloud-ink:#da86a8",
        'html[data-color-theme="light"] .peer-machine-group.tone-local',
        "--cloud-ink:#8a5608",
        "--cloud-ink:#1b6582",
        "--cloud-ink:#5a3c96",
        "--cloud-ink:#91325a",
    ):
        assert token in css, token
    # Machine and agent names wrap cleanly without ellipsis truncation.
    assert "text-overflow:clip" in css
    assert "ellipsis" not in css
    assert "white-space:normal" in css
    assert "overflow-wrap:anywhere" in css
    assert "@media (max-width:560px)" in css
    assert "@media (max-width:380px)" in css
    assert ".peer-local-badge" in css


def test_fold_state_storage_is_default_collapsed_and_failsafe():
    data = run_node(
        """
        const backing = {};
        const goodStore = {
          getItem(k){ return Object.prototype.hasOwnProperty.call(backing, k) ? backing[k] : null; },
          setItem(k, v){ backing[k] = String(v); },
        };
        const def = A.isMachineOpen('m-1', goodStore);
        const saved = A.setMachineOpen('m-1', true, goodStore);
        const afterOpen = A.isMachineOpen('m-1', goodStore);
        const otherDef = A.isMachineOpen('m-2', goodStore);
        A.setMachineOpen('m-1', false, goodStore);
        const afterClose = A.isMachineOpen('m-1', goodStore);

        const corruptStore = { getItem(){ return '{not-json'; }, setItem(){ throw new Error('quota'); } };
        const corruptRead = A.readOpenMap(corruptStore);
        const corruptWrite = A.setMachineOpen('m-1', true, corruptStore);

        const throwingStore = { getItem(){ throw new Error('denied'); }, setItem(){ throw new Error('denied'); } };
        const throwOpen = A.isMachineOpen('m-1', throwingStore);
        const throwWrite = A.setMachineOpen('m-1', true, throwingStore);

        console.log(JSON.stringify({
          key: A.OPEN_STORAGE_KEY,
          def, saved, afterOpen, otherDef, afterClose,
          raw: JSON.parse(backing[A.OPEN_STORAGE_KEY]),
          corruptRead, corruptWrite, throwOpen, throwWrite,
        }));
        """
    )
    assert data["key"] == "oc-peer-rail-open"
    assert data["def"] is False
    assert data["saved"] is True
    assert data["afterOpen"] is True
    assert data["otherDef"] is False
    assert data["afterClose"] is False
    assert data["raw"] == {"m-1": False}
    assert data["corruptRead"] == {}
    assert data["corruptWrite"] is False
    assert data["throwOpen"] is False
    assert data["throwWrite"] is False


def test_module_wires_only_mail_actions_and_public_hooks():
    source = PEER_AGENTS.read_text(encoding="utf-8")
    assert "registerAgentsRenderer" in source
    assert "isActionAllowedForAgent" in source
    assert "iconButtonAttrs" in source
    assert "openMailForParty" in source
    assert "composeMailToParty" in source
    assert "data-peer-remote" in source
    assert "data-peer-synthetic" in source
    assert "data-peer-party-key" in source
    assert "data-peer-machine-group" in source
    assert "oc-peer-rail-open" in source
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
const params = new URLSearchParams(location.search);
const roster = document.getElementById('roster');
const past = document.getElementById('rosterPast');
const localAgents = [{name: 'Atlas'}, {name: 'Beacon'}, {name: 'HorizonPlannerAlpha'}];
const PROVIDER_MAP = {
  claude: {asset: 'anthropic', label: 'Claude'},
  anthropic: {asset: 'anthropic', label: 'Claude'},
  codex: {asset: 'openai', label: 'Codex (OpenAI)'},
  openai: {asset: 'openai', label: 'Codex (OpenAI)'},
  google: {asset: 'google', label: 'Gemini'},
  antigravity: {asset: 'google', label: 'Gemini'},
};
window.OC = {
  providerPresentation: agent => {
    const k = String((agent && (agent.provider || agent.program)) || '').toLowerCase();
    const p = PROVIDER_MAP[k] || null;
    return { provider: p, text: p ? p.label : '', local: false };
  },
  providerLogoSrc: asset => 'cockpit-assets/' + asset + '.svg',
  peer: {
    rosterHost: () => roster,
    rosterBeforeNode: () => past,
    openMailForParty: party => { window.__openParty = party; },
    composeMailToParty: party => { window.__composeParty = party; },
    registerAgentsRenderer: renderer => {
      window.__renderer = renderer;
      if (params.get('live') === '1') {
        OrreryPeerFixture.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'Studio', slug: 'studio', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-alpha', mail_instance_id: 'inst-alpha', name: 'AlphaNode', slug: 'alphanode', glyph: '\u25B2', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-beta', mail_instance_id: 'inst-beta', name: 'BetaNode', slug: 'betanode', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true, connection: { state: 'connected', directory_stale: true } },
            { id: 'inst-gamma', mail_instance_id: 'inst-gamma', name: 'GammaNode', slug: 'gammanode', glyph: '\u25A0', tone_token: 'peer-c', isLocal: false, shareable: true, status: 'offline', connection: { state: 'offline' } },
          ],
          agents: [
            { mail_instance_id: 'inst-alpha', agent_id: '11', name: 'Curie@alphanode', isLocal: false, shareable: true, running: true, act_state: 'work', provider: 'anthropic', model: 'claude-sonnet', ctx_used: 42, annot: { role: 'Verifier' }, address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-alpha', agent_id: '12', name: 'Turing', isLocal: false, shareable: true, running: true, act_state: 'wait', provider: 'openai', model: 'codex-default', ctx_used: 72, annot: { role: 'Reviewer' }, presence_observed: false, address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-beta', agent_id: '21', name: 'Noether', isLocal: false, shareable: true, running: false, act_state: 'idle', provider: 'google', model: 'gemini-pro', annot: { role: 'Archivist' }, address_confirmation: { status: 'expired' } },
            { mail_instance_id: 'inst-gamma', agent_id: '31', name: 'Lovelace', isLocal: false, shareable: true, running: false, act_state: 'idle', provider: 'anthropic', model: 'claude-haiku', annot: { role: 'Standby' }, address_confirmation: { status: 'confirmed' } },
          ],
        });
      }
      renderer.render({localAgents, rosterEl: roster, beforeNode: past});
    },
  },
};
if (params.get('demo') === '1') {
  window.OrreryDemo = {
    on: true,
    mask: text => String(text || '')
      .replace(/Workstation/g, '********')
      .replace(/Cluster/g, '*******')
      .replace(/Atlas/g, '*****')
      .replace(/AlphaNode/g, '*********'),
  };
}
if (params.get('mode') === 'off' || (params.get('demo') === '1' && params.get('peer_preview') !== '1')) {
  const staleGroup = document.createElement('div');
  staleGroup.setAttribute('data-peer-machine-group', '1');
  staleGroup.setAttribute('data-peer-machine-id', 'inst-privatelab-04');
  const stale = document.createElement('div');
  stale.className = 'agent peer-agent';
  stale.setAttribute('data-peer-synthetic', '1');
  stale.setAttribute('data-peer-remote', '1');
  stale.setAttribute('data-peer-party-key', 'v1:inst-privatelab-04:401');
  stale.textContent = 'stale';
  staleGroup.appendChild(stale);
  roster.insertBefore(staleGroup, past);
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
  const toggleId = params.get('click_machine');
  if (toggleId) {
    const btn = document.querySelector('[data-peer-machine-toggle="' + toggleId + '"]');
    if (btn) btn.click();
  }
  if (params.get('rerender') === '1' && window.__renderer) {
    window.__renderer.render({localAgents, rosterEl: roster, beforeNode: past});
  }
  const openButton = document.querySelector('[data-peer-action="mail_open"]');
  if (openButton) openButton.click();
  const sendButton = document.querySelector('[data-peer-action="mail_send"]');
  if (sendButton) sendButton.click();
  document.body.setAttribute('data-peer-open', window.__openParty ? JSON.stringify(window.__openParty) : '');
  document.body.setAttribute('data-peer-compose', window.__composeParty ? JSON.stringify(window.__composeParty) : '');
  document.body.setAttribute('data-open-store', localStorage.getItem('oc-peer-rail-open') || '');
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


def dump_dom(tmp_path: Path, query: str, profile_name: str | None = None) -> str:
    if not CHROME:
        pytest.skip("chromium is not installed")
    harness = tmp_path / "harness.html"
    shutil.copyfile(PEER_FIXTURE, tmp_path / "peer_fixture.js")
    shutil.copyfile(PEER_AGENTS, tmp_path / "peer_agents.js")
    harness.write_text(HARNESS_HTML, encoding="utf-8")
    slug = profile_name or re.sub(r"[^a-z0-9]+", "-", (query or "base").lower())
    profile = tmp_path / ("profile-" + slug)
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
def test_collapsible_machine_groups_default_folded_and_persist_in_localstorage(tmp_path):
    # First load: all groups default folded.
    doc_default = parse_html(dump_dom(tmp_path, "?peer_preview=1", profile_name="fold-persist"))
    groups = by_attr(doc_default, "data-peer-machine-group", "1")
    assert len(groups) == 2
    assert [g.attrs.get("data-peer-machine-id") for g in groups] == [
        "inst-workstation-02", "inst-cluster-03"
    ]
    assert [g.attrs.get("data-peer-tone") for g in groups] == ["peer-a", "peer-b"]
    assert [g.attrs.get("data-peer-machine-glyph") for g in groups] == ["\u25B2", "\u25CF"]
    assert all(g.attrs.get("data-peer-open") == "0" for g in groups)

    headers = by_attr(doc_default, "data-peer-machine-toggle")
    assert len(headers) == 2
    assert all(h.tag == "button" for h in headers)
    assert all(h.attrs.get("aria-expanded") == "false" for h in headers)
    assert "Workstation" in headers[0].text and "\u25B8" in headers[0].text
    assert "Cluster" in headers[1].text and "\u25B8" in headers[1].text

    counts = by_attr(doc_default, "data-peer-count")
    working = by_attr(doc_default, "data-peer-working-count")
    assert [c.attrs["data-peer-count"] for c in counts] == ["3", "2"]
    assert [w.attrs["data-peer-working-count"] for w in working] == ["1", "1"]

    bodies = by_attr(doc_default, "data-peer-machine-body")
    assert len(bodies) == 2
    assert all("hidden" in b.attrs for b in bodies)

    # Same-name local rows still receive glyph + Studio badge.
    badges = by_attr(doc_default, "data-peer-local-badge", "1")
    assert len(badges) == 2
    assert all("\u25C6" in b.text and "Studio" in b.text for b in badges)

    # Click Workstation header: toggles open, persists in localStorage, survives re-render.
    doc_clicked = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&click_machine=inst-workstation-02&rerender=1",
            profile_name="fold-persist",
        )
    )
    body_tag = doc_clicked.find_all(lambda n: n.tag == "body")[0]
    stored = json.loads(body_tag.attrs.get("data-open-store") or "{}")
    assert stored == {"inst-workstation-02": True}

    ws_group = by_attr(doc_clicked, "data-peer-machine-id", "inst-workstation-02")[0]
    cl_group = by_attr(doc_clicked, "data-peer-machine-id", "inst-cluster-03")[0]
    assert ws_group.attrs.get("data-peer-open") == "1"
    assert cl_group.attrs.get("data-peer-open") == "0"
    ws_btn = by_attr(ws_group, "data-peer-machine-toggle")[0]
    assert ws_btn.attrs.get("aria-expanded") == "true"
    assert "\u25BE" in ws_btn.text
    ws_body = by_attr(ws_group, "data-peer-machine-body")[0]
    assert "hidden" not in ws_body.attrs

    # Second load in the same profile without clicking: localStorage keeps Workstation open.
    doc_reloaded = parse_html(dump_dom(tmp_path, "?peer_preview=1", profile_name="fold-persist"))
    ws_reloaded = by_attr(doc_reloaded, "data-peer-machine-id", "inst-workstation-02")[0]
    cl_reloaded = by_attr(doc_reloaded, "data-peer-machine-id", "inst-cluster-03")[0]
    assert ws_reloaded.attrs.get("data-peer-open") == "1"
    assert cl_reloaded.attrs.get("data-peer-open") == "0"


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_expanded_live_cards_match_local_cards_and_omit_noisy_labels(tmp_path):
    doc = parse_html(
        dump_dom(tmp_path, "?peer_preview=1&live=1&click_machine=inst-alpha")
    )
    roster_text = doc.find_all(lambda n: n.attrs.get("id") == "roster")[0].text
    assert "Address confirmed" not in roster_text
    assert "Not seen" not in roster_text
    assert "Address pending" not in roster_text
    assert "Directory stale" not in roster_text

    rows = by_attr(doc, "data-peer-remote", "1")
    assert len(rows) == 4
    assert all(row.attrs.get("data-peer-synthetic") == "0" for row in rows)
    assert all(has_class(row, "agent") and has_class(row, "peer-agent") for row in rows)

    by_key = {row.attrs["data-peer-party-key"]: row for row in rows}
    curie = by_key["v1:inst-alpha:11"]
    turing = by_key["v1:inst-alpha:12"]
    noether = by_key["v1:inst-beta:21"]
    lovelace = by_key["v1:inst-gamma:31"]

    # Clean base name (no @machine), portrait URL + initial fallback, provider badge, role, model, context bar.
    curie_name = next(n for n in curie.find_all(lambda n: has_class(n, "cname")))
    assert curie_name.text == "Curie"
    curie_img = curie.find_all(lambda n: n.tag == "img" and not has_class(n, "provider-logo"))[0]
    assert curie_img.attrs.get("src") == "/telemetry/portrait?v=4&name=Curie&hi=1"
    curie_ini = next(n for n in curie.find_all(lambda n: has_class(n, "ini")))
    assert curie_ini.text == "C"
    curie_provider = next(n for n in curie.find_all(lambda n: has_class(n, "provider-logo")))
    assert curie_provider.attrs.get("src") == "cockpit-assets/anthropic.svg"
    curie_role = next(n for n in curie.find_all(lambda n: has_class(n, "roster-role")))
    assert curie_role.text == "Verifier"
    curie_model = next(n for n in curie.find_all(lambda n: has_class(n, "roster-model")))
    assert curie_model.text == "claude-sonnet"
    curie_ctx = next(n for n in curie.find_all(lambda n: has_class(n, "roster-context")))
    assert curie_ctx.attrs.get("aria-valuenow") == "42"
    assert "42%" in curie_ctx.text

    # Accurate live states: running+work -> working; running+wait (even if presence_observed=false) -> waiting (NOT offline!); running=false -> is-offline.
    assert has_class(curie, "working") and not has_class(curie, "is-offline")
    assert curie.attrs.get("data-peer-presence") == "working"
    assert not has_class(turing, "working") and not has_class(turing, "is-offline")
    assert turing.attrs.get("data-peer-presence") == "waiting"
    turing_dot = next(n for n in turing.find_all(lambda n: has_class(n, "agent-status")))
    assert turing_dot.attrs.get("aria-label") == "Waiting"
    assert has_class(noether, "is-offline")
    assert noether.attrs.get("data-peer-presence") == "offline"

    # Healthy agents have NO warning indicator; expired/stale/offline get icon-only indicators with empty text.
    assert by_attr(curie, "data-peer-issue") == []
    assert by_attr(turing, "data-peer-issue") == []
    noether_issues = by_attr(noether, "data-peer-issue")
    lovelace_issues = by_attr(lovelace, "data-peer-issue")
    assert len(noether_issues) == 1 and noether_issues[0].attrs["data-peer-issue"] == "expired"
    assert noether_issues[0].text == "" and "expired" in noether_issues[0].attrs.get("aria-label", "").lower()
    assert len(lovelace_issues) == 1 and lovelace_issues[0].attrs["data-peer-issue"] == "offline"
    assert lovelace_issues[0].text == "" and "offline" in lovelace_issues[0].attrs.get("aria-label", "").lower()

    beta_group = by_attr(doc, "data-peer-machine-id", "inst-beta")[0]
    beta_issue = by_attr(beta_group, "data-peer-machine-issue", "stale")
    assert len(beta_issue) == 1 and beta_issue[0].text == ""
    gamma_group = by_attr(doc, "data-peer-machine-id", "inst-gamma")[0]
    gamma_issue = by_attr(gamma_group, "data-peer-machine-issue", "offline")
    assert len(gamma_issue) == 1 and gamma_issue[0].text == ""

    # Strictly Mail-only action buttons; clicking reaches public party hooks.
    buttons = by_attr(doc, "data-peer-action")
    assert len(buttons) == 8
    assert {b.attrs["data-peer-action"] for b in buttons} == {"mail_open", "mail_send"}
    for action in FORBIDDEN_ACTIONS:
        assert not by_attr(doc, "data-action", action)
    body = doc.find_all(lambda n: n.tag == "body")[0]
    opened = json.loads(body.attrs.get("data-peer-open") or "null")
    composed = json.loads(body.attrs.get("data-peer-compose") or "null")
    assert opened and opened["mail_instance_id"] == "inst-alpha" and opened["agent_id"] == "11"
    assert composed and composed["mail_instance_id"] == "inst-alpha" and composed["agent_id"] == "11"
    assert by_attr(doc, "data-peer-error") == []


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_demo_mode_renders_masked_groups_and_disabled_removes_all(tmp_path):
    # When OrreryDemo.on is true and Peer Mail is enabled, machine groups render with masked labels.
    doc_demo = parse_html(dump_dom(tmp_path, "?peer_preview=1&demo=1&live=1&click_machine=inst-alpha"))
    demo_groups = by_attr(doc_demo, "data-peer-machine-group", "1")
    assert len(demo_groups) == 3
    alpha_header = by_attr(doc_demo, "data-peer-machine-toggle", "inst-alpha")[0]
    assert "AlphaNode" not in alpha_header.text
    assert "*********" in alpha_header.text
    assert by_attr(doc_demo, "data-peer-error") == []

    # When Peer Mail is OFF (including normal Demo mode without peer_preview), all groups, rows, badges, and styles are removed.
    for query in ("?mode=off", "?demo=1"):
        doc_off = parse_html(dump_dom(tmp_path, query))
        assert by_attr(doc_off, "data-peer-machine-group", "1") == [], query
        assert by_attr(doc_off, "data-peer-synthetic", "1") == [], query
        assert by_attr(doc_off, "data-peer-local-badge", "1") == [], query
        assert by_attr(doc_off, "data-peer-name-collision", "1") == [], query
        assert by_attr(doc_off, "data-peer-local-machine") == [], query
        assert not any(
            node.attrs.get("id") == "peer-agents-styles"
            for node in doc_off.find_all(lambda candidate: True)
        ), query
        local_rows = [
            row for row in by_attr(doc_off, "data-name")
            if has_class(row, "agent")
        ]
        assert len(local_rows) == 3, query
        assert by_attr(doc_off, "data-peer-error") == [], query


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
