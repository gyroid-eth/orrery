"""Contract tests for the multi-machine remote Agents roster module.

Covers:
- Per-machine grouping in snapshot.machines order, preserving online empty
  remote machines and hiding private machines.
- Collapsible per-machine headers with machine name, color, total/working
  counts, default folded state, and fail-safe
  localStorage persistence (`oc-peer-rail-open`).
- Local-style expanded remote cards (portrait, provider badge, clean base name,
  role, model, context bar, and accurate working/waiting/offline state).
- Removal of noisy status strings ("Address confirmed", "Not seen") in favor
  of compact icon-only indicators for expired/stale/offline states only.
- Demo mode compatibility (OrreryDemo.on + OrreryDemo.mask) and clean removal
  when Peer Mail is disabled.
- Shared quiet roster controls and qualified remote names.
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


@pytest.mark.parametrize("supported", [False, True], ids=["legacy", "peer-colors"])
def test_settings_gate_linked_machine_colors_on_telemetry_support(supported):
    html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    start = html.index("const PEER_MACHINE_SWATCHES=")
    end = html.index("const TELEMETRY_NETPARAMS_STORAGE_KEY=", start)
    fixture = r"""{
    class Element {
      children=[]; dataset={}; events={};
      style={setProperty(){},removeProperty(){}};
      setAttribute(){}
      addEventListener(type, handler){this.events[type]=handler;}
      append(...children){this.children.push(...children);}
      appendChild(child){this.append(child);}
      replaceChildren(...children){this.children=children;}
      nodes(){return this.children.flatMap(child => [child,...child.nodes()]);}
      contains(node){return this.nodes().includes(node);}
      querySelector(selector){
        return this.nodes().find(el => selector[0]==='#' ? el.id===selector.slice(1) : el.dataset.peerStyleStatus);
      }
    }
    const host=new Element();
    const document={getElementById:()=>host,createElement:()=>new Element(),dispatchEvent(){}};
    const window={}, OrreryDemo={mask:name=>name};
    class CustomEvent {}
    const setHidden=(el, hidden)=>{el.hidden=hidden;};
    let peerSnapshotConfigState='configured';
    let localColor='#68b6d6', peerColor=null;
    const posts=[];
    const style=()=>({configured:true,style:{color:localColor},auto_style:{color:'#f2b65a'},
      ...(supportsPeers ? {peer_colors:peerColor ? {FixturePeer:peerColor} : {}} : {})});
    async function fetch(url, options){
      if(url!=='/telemetry/peer-style')throw new Error(url);
      if(options.method==='POST'){
        const patch=JSON.parse(options.body);
        posts.push(patch);
        if(supportsPeers&&patch.peer)peerColor=patch.color;
        else localColor=patch.color||'#f2b65a';
      }
      return {ok:true,json:async()=>style()};
    }
    async function pollPeerSnapshot(){
      Object.assign(peerLatestSnapshot.machines[1], {color:peerColor||'#b48ef0',color_override:Boolean(peerColor)});
      renderPeerMachinesSettings();
    }
    """
    result = run_node(fixture + f"\nlet supportsPeers={json.dumps(supported)};\n" + html[start:end] + r"""
    (async () => {
      const row = () => host.nodes().find(el => el.dataset.peerRemoteMachine);
      const controls = () => ['peerRemoteSwatch','peerRemoteColor','peerReset']
        .map(key => row().nodes().filter(el => el.dataset[key]).length);
      const choose = async (key, event) => {
        const control = row().nodes().find(el => el.dataset[key]);
        if (control) {
          control.events[event]();
          await new Promise(setImmediate);
        }
      };
      peerLatestSnapshot={machines:[
        {name:'Local fixture',isLocal:true,color:localColor},
        {name:'Linked fixture',slug:'linked',peer_id:'FixturePeer',color:'#b48ef0'},
      ]};
      renderPeerMachinesSettings();
      const beforeGet = controls();
      await loadPeerStyle();
      const afterGet = controls();
      if (supportsPeers) {
        await choose('peerRemoteSwatch','click');
      } else {
        await savePeerStyle({peer:'FixturePeer',color:'#63c98a'});
      }
      const afterSave = controls();
      let afterDowngrade = null;
      if (supportsPeers) {
        const picker = row().nodes().find(el => el.dataset.peerRemoteColor);
        picker.value='#e87f9a';
        supportsPeers=false;
        await choose('peerRemoteColor','change');
        afterDowngrade=controls();
        supportsPeers=true;
        await loadPeerStyle(true);
        await choose('peerReset','click');
      }
      console.log(JSON.stringify({beforeGet,afterGet,afterSave,afterDowngrade,
        posts,localColor,localPicker:host.querySelector('#peerMachineColor')?.value}));
    })().catch(error => {console.error(error); process.exitCode=1;});
    }
    """)
    assert result == {
        "beforeGet": [0, 0, 0],
        "afterGet": [5, 1, 0] if supported else [0, 0, 0],
        "afterSave": [5, 1, 1] if supported else [0, 0, 0],
        "afterDowngrade": [0, 0, 0] if supported else None,
        "posts": [{"peer": "FixturePeer", "color": "#f2b65a"},
                  {"peer": "FixturePeer", "color": None}] if supported else [],
        "localColor": "#68b6d6",
        "localPicker": "#68b6d6",
    }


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
            "glyph": "",
            "tone": "peer-a",
            "total": 3,
            "working": 1,
            "agents": ["Atlas", "Cipher", "Delta"],
        },
        {
            "machineId": "inst-cluster-03",
            "name": "Cluster",
            "glyph": "",
            "tone": "peer-b",
            "total": 2,
            "working": 1,
            "agents": ["Echo", "HorizonPlannerAlpha"],
        },
    ]

    assert data["collisions"] == ["Atlas", "HorizonPlannerAlpha"]
    assert data["localMachine"]["name"] == "Studio"
    assert data["localMachine"]["glyph"] == ""
    assert data["localMachine"]["tone_token"] == "local"
    assert data["partyFallback"] == "v1:inst-x:7"

    # Live model keeps empty online remote machine, drops empty offline one, strips @machine,
    # leaves default shape glyphs empty, and normalizes both percentage and token ctx_used.
    assert data["liveGroups"] == [
        {
            "id": "inst-alpha",
            "name": "AlphaNode",
            "glyph": "",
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
            "glyph": "",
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
        }));
        """
    )
    assert data["off"] == {"active": False, "reason": "disabled", "rows": 0}
    assert data["demoOff"] == {"active": False, "reason": "disabled", "rows": 0}
    assert data["demoOn"] == {"active": True, "reason": "enabled", "groups": 2, "rows": 5}
    assert data["missing"] == {"active": False, "reason": "fixture_missing"}


def test_styles_include_soft_nebula_tones_collapsible_groups_and_remote_affordances():
    css = run_node("console.log(JSON.stringify(A.ROSTER_CSS));")
    assert ".peer-machine-group" in css
    assert ".peer-machine-header" in css
    assert ".peer-machine-body[hidden]{display:none;}" in css
    assert ".agent.peer-agent" in css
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
    # Machine names and secondary metadata may wrap; the shared roster CSS owns
    # the one-line name and role rules, so this module must not override them.
    assert "text-overflow:clip" in css
    assert "text-overflow:ellipsis" in css
    assert "white-space:normal" in css
    assert "overflow-wrap:anywhere" in css
    assert ".agent.peer-agent .cname{" not in css
    assert ".agent.peer-agent .crow1{" not in css
    assert ".agent.peer-agent .roster-role{" not in css
    assert ".agent.peer-agent .roster-runtime{" not in css
    assert ".agent .peer-local-badge" in css
    # Option C borderless typographic machine header + hidden-at-rest chevron.
    assert ".peer-machine-header{" in css
    header_css = css.split(".peer-machine-header{", 1)[1].split("}", 1)[0]
    assert "border:0;" in header_css and "border-radius:0;" in header_css and "background:transparent;" in header_css
    assert "var(--serif" in header_css
    assert "var(--peer-tone-color" in header_css
    assert ".peer-machine-chevron{" in css
    chevron_css = css.split(".peer-machine-chevron{", 1)[1].split("}", 1)[0]
    assert "opacity:0;" in chevron_css and "margin-left:auto;" in chevron_css
    assert '.peer-machine-header:hover .peer-machine-chevron,.peer-machine-header:focus-visible .peer-machine-chevron,.peer-machine-header[aria-expanded="true"] .peer-machine-chevron{' in css
    # Remote static ring uses ~0.55 machine color, selected switches to the neutral ink, motion ring & glow use 1.0 machine color.
    assert ".agent.peer-agent > .medal .ring{position:absolute;inset:-2px;border-radius:50%;border:1.5px solid color-mix(in srgb,var(--peer-ring-color" in css
    static_ring_css = css.split(".agent.peer-agent > .medal .ring{", 1)[1].split("}", 1)[0]
    assert "55%,transparent)" in static_ring_css
    assert ".agent.peer-agent.sel > .medal .ring{border-color:var(--ink" in css
    motion_css = css.split(".agent.peer-agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{", 1)[1].split("}", 1)[0]
    static_glow_css = css.split(".agent.peer-agent:is(.working,[data-folded-working]) > .medal .ring{", 1)[1].split("}", 1)[0]
    assert "border-top-color:var(--peer-ring-color" in motion_css
    assert "border-right-color:var(--peer-ring-color" in motion_css
    assert "box-shadow:" not in motion_css
    assert "box-shadow:" in static_glow_css and "--peer-ring-color" in static_glow_css.split("box-shadow:", 1)[1]
    assert "var(--amber" not in motion_css and "--theme-accent-rgb" not in motion_css
    # Pinned remote card + machine badge + shared quiet actions.
    assert ".agent.peer-agent .pin-toggle{" not in css
    assert ".agent :is(.peer-pinned-machine,.peer-machine-tag){" in css
    assert ".peer-action" not in css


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


def test_module_uses_the_shared_roster_controls_and_public_hooks():
    source = PEER_AGENTS.read_text(encoding="utf-8")
    assert "registerAgentsRenderer" in source
    assert "copyRosterName" in source
    assert "bindRosterRoleEditor" in source
    assert "openMailForParty" not in source
    assert "composeMailToParty" not in source
    assert "data-peer-remote" in source
    assert "data-peer-synthetic" in source
    assert "data-peer-party-key" in source
    assert "data-peer-machine-group" in source
    assert "oc-peer-rail-open" in source
    assert "OrreryDemo" in source


HARNESS_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><style>
body{
  --hair:rgb(127 127 127 / .4);--amber:#f2b65a;--theme-accent-rgb:242 182 90;--ink:#eee;--ink-dim:#b8b8b8;--ink-faint:#8a8478;
  --serif:'Fraunces',Georgia,serif;--rail-sans:'IBM Plex Sans',sans-serif;
  background:#111;color:#eee;font-family:sans-serif
}
#roster{width:340px}
.roster .scroll{display:flex;flex-direction:column;gap:2px}
.agent{
  position:relative;display:grid;grid-template-columns:34px minmax(0,1fr);align-items:center;gap:10px;
  flex:none;min-height:55px;margin-inline-start:var(--roster-indent,0px);
  padding:6px 24px 6px 6px;border-radius:8px;cursor:pointer;
}
.agent:hover{background:rgb(var(--theme-ink-rgb,255 255 255) / .05)}
.agent:is(.filtered-out,.folded-out){display:none}
.agent > .medal{width:34px;height:34px}
.medal{position:relative;width:46px;height:46px}
.medal .ring{position:absolute;inset:-3px;border-radius:50%;border:1.5px solid var(--hair)}
.agent > .medal .ring{inset:-2px}
.medal .face{position:absolute;inset:0;border-radius:50%;overflow:hidden;display:grid;place-items:center;font-family:var(--serif);font-size:18px;background:#24282f;box-shadow:0 0 0 2px var(--hair)}
.medal .face .ini{position:relative;z-index:1}
.medal .face img{position:absolute;inset:0;z-index:2;width:100%;height:100%;object-fit:cover}
.roster-motion-ring{display:none}
.agent:is(.working,[data-folded-working]) > .medal .ring{
  box-shadow:0 0 0 1px rgb(var(--theme-accent-rgb) / var(--decode-glow,0));
}
.agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{
  display:block;position:absolute;inset:-2px;border:1.5px solid transparent;border-radius:50%;
  border-top-color:var(--amber);border-right-color:var(--amber);pointer-events:none;
}
.cbody{min-width:0;display:flex;flex-direction:column;gap:3px}
.crow1{display:flex;align-items:baseline;gap:8px}
.agent .crow1{align-items:center;gap:2px}
.cname{font-family:var(--serif);font-size:16px;font-weight:500;letter-spacing:.01em;line-height:1;color:var(--ink);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.roster-role{font:13px/1.3 var(--rail-sans);color:var(--ink-dim);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.roster-role[hidden]{display:none}
.roster-stall{font:9.5px/1.3 var(--mono);color:var(--amber);letter-spacing:.08em}
.roster-stall[hidden]{display:none}
.roster-runtime{display:flex;align-items:center;gap:7px;min-width:0;font:11px/1.3 var(--rail-sans);color:var(--ink-dim)}
.roster-runtime[hidden],.roster-context[hidden],.roster-model[hidden]{display:none}
.roster-model{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.roster-context{display:flex;align-items:center;flex:0 1 64px;min-width:42px;gap:5px;font-variant-numeric:tabular-nums;white-space:nowrap}
.roster-context .agent-detail-meter{min-width:16px}
.agent-detail-meter{flex:1;height:4px;border-radius:3px;overflow:hidden;background:rgb(var(--theme-accent-rgb) / .18)}
.agent-detail-meter i{display:block;height:100%;border-radius:3px;background:var(--amber)}
.agent-detail-meter.hot i{background:var(--theme-status-alert,#d2685e)}
.agent-status{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.oc-btn{display:inline-grid;place-items:center;min-width:24px;min-height:24px;padding:0;border:0;background:transparent;color:inherit;box-sizing:border-box}
.roster-fold{display:inline-flex;align-items:center;justify-content:center;flex:none;min-width:18px;min-height:24px;padding:0 2px;border:0;border-radius:4px;background:transparent;color:var(--ink-dim);cursor:pointer}
.roster-fold[hidden]{display:none}
.crow1{position:relative}
.roster-edit-toggle{margin-inline-start:auto}
.name-copy{position:absolute;right:42px;top:50%;translate:0 -50%;width:18px;height:18px;display:grid;place-items:center;padding:0;border:0;border-radius:4px;background:transparent;color:var(--ink-faint);opacity:0;cursor:copy}
.agent:hover .name-copy,.name-copy:focus-visible{opacity:1}
.pin-toggle{flex:0 0 16px;width:16px;height:16px;display:grid;place-items:center;padding:0;border:0;border-radius:5px;background:transparent;color:var(--ink-faint);cursor:pointer}
.agent:hover .pin-toggle,.agent:focus-within .pin-toggle{background:rgb(var(--theme-ink-rgb,255 255 255) / .06);color:var(--ink)}
.agent.pinned .pin-toggle{color:var(--ink)}
</style></head><body>
<div id="roster"><div class="scroll" id="rosterScroll">
<div class="roster-past" id="rosterPast" hidden></div>
</div></div>
<script>
var LOCAL_ROWS = [
  { name: 'Atlas', role: 'Orchestrator', model: 'claude-sonnet', ctx: 42, state: 'working' },
  { name: 'Beacon', role: 'Keyboard review', model: 'gpt-6-codex', ctx: 38, state: 'waiting' },
  { name: 'HorizonPlannerAlpha', role: 'Release coordination and verification lead', model: 'claude-sonnet-4-6', ctx: 62, state: 'working' },
  { name: 'WorkerAlphaLongDisplay', role: 'Release coordination and verification lead', model: 'claude-sonnet-4-6', ctx: 48, state: 'working' },
];
(function(){
  var scroll = document.getElementById('rosterScroll');
  var past = document.getElementById('rosterPast');
  LOCAL_ROWS.forEach(function(spec){
    var el = document.createElement('div');
    el.className = 'agent';
    el.dataset.name = spec.name;
    el.dataset.agent = spec.name;
    el.innerHTML = '<div class="medal"><div class="ring"><span class="roster-motion-ring" aria-hidden="true"></span></div>'
      + '<div class="face"><span class="ini">' + spec.name.charAt(0) + '</span><img alt="" referrerpolicy="no-referrer"></div>'
      + '<span class="provider-badge" hidden><img class="provider-logo" alt=""></span></div>'
      + '<div class="cbody"><div class="crow1"><span class="cname">' + spec.name + '</span>'
      + '<button class="oc-btn oc-btn--quiet oc-btn--s roster-fold" type="button" aria-label="Expand agent" hidden></button>'
      + '<button class="oc-btn oc-btn--quiet oc-btn--s name-copy" type="button" aria-label="Copy name">&#10697;</button>'
      + '<button class="oc-btn oc-btn--quiet oc-btn--s pin-toggle" type="button" aria-label="Pin agent">&#128204;</button></div>'
      + '<span class="roster-role">' + spec.role + '</span><span class="roster-stall" hidden>STALLED</span>'
      + '<span class="roster-runtime"><span class="roster-model">' + spec.model + '</span>'
      + '<span class="roster-context" role="meter" aria-label="Context usage" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + spec.ctx + '">'
      + '<span class="agent-detail-meter"><i style="width:' + spec.ctx + '%"></i></span><span aria-hidden="true">' + spec.ctx + '%</span></span></span></div>'
      + '<span class="agent-status" role="img" aria-label="' + spec.state + '"></span>';
    if(spec.state === 'working') el.classList.add('working');
    scroll.insertBefore(el, past);
  });
})();
</script>
<script src="peer_fixture.js"></script>
<script>
const params = new URLSearchParams(location.search);
if (params.get('icon_stub') === '1') {
  window.OrreryIcons = {
    markup: name => '<svg data-stub-icon="' + name + '" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 2h12v12H2z"/></svg>',
  };
}
const roster = document.getElementById('roster');
const past = document.getElementById('rosterPast');
const localAgents = LOCAL_ROWS.map(row => ({name: row.name}));
if (params.get('pinned')) {
  localStorage.setItem('oc-pinned-agents', params.get('pinned'));
}
if (params.get('open_map')) {
  localStorage.setItem('oc-peer-rail-open', params.get('open_map'));
}
if (params.get('fold_map')) {
  localStorage.setItem('oc-peer-roster-folds', params.get('fold_map'));
}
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
    openRemoteAgentTab: agent => { window.__openParty = agent.party; },
    copyRosterName: name => { window.__copiedName = name; },
    registerAgentsRenderer: renderer => {
      window.__renderer = renderer;
      if (params.get('live') === '1') {
        OrreryPeerFixture.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'Studio', slug: 'studio', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-alpha', mail_instance_id: 'inst-alpha', name: 'AlphaNode', slug: 'alphanode', glyph: '\u25B2', tone_token: 'peer-a', color: params.get('alpha_color') || undefined, isLocal: false, shareable: true, connection: { state: 'connected' } },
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
      if (params.get('row_parity') === '1') {
        // Match the row content without triggering the local-only collision badge,
        // whose machine name can wrap independently of the shared row layout.
        OrreryPeerFixture.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'Studio', slug: 'studio', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-alpha', mail_instance_id: 'inst-alpha', name: 'AlphaNode', slug: 'alphanode', glyph: '\u25B2', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected' } },
          ],
          agents: [
            { mail_instance_id: 'inst-alpha', agent_id: '71', name: 'WorkerBravoLongDisplay', isLocal: false, shareable: true, running: true, act_state: 'work', provider: 'anthropic', model: 'claude-sonnet-4-6', ctx_used: 48, annot: { role: 'Release coordination and verification lead' }, address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-alpha', agent_id: '72', name: 'TuringRemote', isLocal: false, shareable: true, running: true, act_state: 'wait', provider: 'openai', model: 'gpt-6-codex', ctx_used: 71, annot: { role: 'Reviewer' }, address_confirmation: { status: 'confirmed' } },
          ],
        });
      }
      if (params.get('custom_pin_snap') === '1') {
        OrreryPeerFixture.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'LocalHost', slug: 'local-host', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-host-a', mail_instance_id: 'inst-host-a', name: 'host-a', slug: 'host-a', glyph: '\u25B2', tone_token: 'peer-a', color: '#45b7d1', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-host-b', mail_instance_id: 'inst-host-b', name: 'host-b', slug: 'host-b', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true, connection: { state: 'connected' } },
          ],
          agents: [
            { mail_instance_id: 'inst-host-a', agent_id: '101', name: 'Atlas', isLocal: false, shareable: true, running: true, act_state: 'working', provider: 'anthropic', model: 'claude-sonnet', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-a', agent_id: '102', name: 'Beta', isLocal: false, shareable: true, running: true, working: true, act_state: 'idle', provider: 'openai', model: 'codex-default', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '201', name: 'Atlas', isLocal: false, shareable: true, running: true, act_state: 'wait', provider: 'google', model: 'gemini-pro', address_confirmation: { status: 'confirmed' } },
          ],
        });
      }
      if (params.get('tree_snap') === '1') {
        OrreryPeerFixture.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'LocalHost', slug: 'local-host', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-host-a', mail_instance_id: 'inst-host-a', name: 'host-a', slug: 'host-a', glyph: '\u25B2', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-host-b', mail_instance_id: 'inst-host-b', name: 'host-b', slug: 'host-b', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true, connection: { state: 'connected' } },
          ],
          agents: [
            { mail_instance_id: 'inst-host-a', agent_id: '1', name: 'Coordinator', isLocal: false, shareable: true, running: true, act_state: 'wait', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '10', name: 'Grandchild', parent_agent: 'child@host-b', isLocal: false, shareable: true, running: true, act_state: 'work', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '11', name: 'Coordinator', isLocal: false, shareable: true, running: true, act_state: 'wait', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '12', name: 'Child', parent_agent: 'coordinator', isLocal: false, shareable: true, running: true, act_state: 'wait', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '13', name: 'CrossChild', parent_agent: 'Coordinator@host-a', isLocal: false, shareable: true, running: true, act_state: 'wait', address_confirmation: { status: 'confirmed' } },
          ],
        });
      }
      if (params.get('need_snap') === '1') {
        OrreryPeerFixture.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'LocalHost', slug: 'local-host', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-host-a', mail_instance_id: 'inst-host-a', name: 'host-a', slug: 'host-a', glyph: '\u25B2', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-host-b', mail_instance_id: 'inst-host-b', name: 'host-b', slug: 'host-b', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true, connection: { state: 'connected' } },
            { id: 'inst-host-c', mail_instance_id: 'inst-host-c', name: 'host-c', slug: 'host-c', glyph: '\u25A0', tone_token: 'peer-c', isLocal: false, shareable: true, connection: { state: 'connected' } },
          ],
          agents: [
            { mail_instance_id: 'inst-host-a', agent_id: '1', name: 'AskA', isLocal: false, shareable: true, running: true, act_state: 'ask', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-a', agent_id: '2', name: 'WorkA', isLocal: false, shareable: true, running: true, act_state: 'work', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '3', name: 'AskB', isLocal: false, shareable: true, running: true, act_state: 'question', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-b', agent_id: '4', name: 'WorkB', isLocal: false, shareable: true, running: true, act_state: 'work', address_confirmation: { status: 'confirmed' } },
            { mail_instance_id: 'inst-host-c', agent_id: '5', name: 'WorkC', isLocal: false, shareable: true, running: true, act_state: 'work', address_confirmation: { status: 'confirmed' } },
          ],
        });
      }
      renderer.render({localAgents, rosterEl: roster, beforeNode: past, query: params.get('query') || ''});
      if (params.get('need_only') === '1') {
        renderer.render({localAgents, rosterEl: roster, beforeNode: past, needOnly: true, reveal: true, query: params.get('query') || ''});
      }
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
  const pinToggleKey = params.get('click_pin');
  if (pinToggleKey) {
    const pinBtn = document.querySelector('[data-peer-pin-toggle="' + pinToggleKey + '"]');
    if (pinBtn) pinBtn.click();
  }
  const foldToggleKey = params.get('click_fold');
  if (foldToggleKey) {
    window.__foldOpenedTab = false;
    const origOpen = window.OC && window.OC.peer && window.OC.peer.openRemoteAgentTab;
    const foldBtn = document.querySelector('[data-peer-fold-toggle="' + foldToggleKey + '"]');
    if (foldBtn) foldBtn.click();
    window.__foldOpenedTab = Boolean(window.__openParty);
  }
  if (params.get('rerender_after') === '1' && window.__renderer) {
    window.__renderer.render({localAgents, rosterEl: roster, beforeNode: past});
  }
  const selectParty = params.get('select_party');
  if (selectParty) {
    const selRow = document.querySelector('[data-peer-party-key="' + selectParty + '"]');
    if (selRow) selRow.classList.add('sel');
  }
  const copyButton = document.querySelector('.peer-agent .name-copy');
  if (copyButton) copyButton.click();
  document.body.setAttribute('data-peer-copy', window.__copiedName || '');
  document.body.setAttribute('data-open-store', localStorage.getItem('oc-peer-rail-open') || '');
  document.body.setAttribute('data-pinned-store', localStorage.getItem('oc-pinned-agents') || '');
  document.body.setAttribute('data-fold-store', localStorage.getItem('oc-peer-roster-folds') || '');
  document.body.setAttribute('data-fold-opened-tab', window.__foldOpenedTab ? 'true' : 'false');
  if (params.get('measure_parity') === '1') {
    const localRow = document.querySelector('.agent[data-name="WorkerAlphaLongDisplay"]');
    const remoteRow = [...document.querySelectorAll('.agent.peer-agent')]
      .find(row => (row.querySelector('.cname')?.textContent || '') === 'WorkerBravoLongDisplay');
    const geo = row => {
      const rect = element => {
        if (!element) return null;
        const box = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return {
          width: box.width, height: box.height, left: box.left, right: box.right, top: box.top,
          opacity: style.opacity, display: style.display, whiteSpace: style.whiteSpace,
        };
      };
      const name = row.querySelector('.cname');
      const role = row.querySelector('.roster-role');
      const model = row.querySelector('.roster-model');
      const context = row.querySelector('.roster-context');
      return {
        row: rect(row),
        medal: rect(row.querySelector('.medal')),
        name: { ...rect(name), text: name?.textContent || '', scrollWidth: name?.scrollWidth || 0, clientWidth: name?.clientWidth || 0 },
        role: { ...rect(role), text: role?.textContent || '' },
        cbody: rect(row.querySelector('.cbody')),
        crow: rect(row.querySelector('.crow1')),
        runtime: rect(row.querySelector('.roster-runtime')),
        model: { ...rect(model), text: model?.textContent || '' },
        context: { ...rect(context), text: context?.textContent || '' },
        copy: rect(row.querySelector('.name-copy')),
        hasSeparateBody: Boolean(row.querySelector('.peer-body,.peer-crow,.peer-name,.peer-role,.peer-trail')),
      };
    };
    const rosterHost = document.getElementById('roster');
    const metrics = { local: geo(localRow), remote: geo(remoteRow), narrow: null };
    rosterHost.style.width = '260px';
    void rosterHost.offsetWidth;
    metrics.narrow = { local: geo(localRow), remote: geo(remoteRow) };
    rosterHost.style.width = '340px';
    document.body.setAttribute('data-parity-metrics', JSON.stringify(metrics));
  }
  if (params.get('measure_tree') === '1') {
    const hostBBody = document.querySelector('[data-peer-machine-body="inst-host-b"]');
    const rows = hostBBody ? [...hostBBody.querySelectorAll('.agent.peer-agent')].map(el => ({
      name: el.querySelector('.cname')?.textContent || '',
      depth: el.getAttribute('data-roster-depth'),
      hasChildAttr: el.hasAttribute('data-roster-child'),
      foldedOut: el.classList.contains('folded-out'),
      foldedWorking: el.hasAttribute('data-folded-working'),
      display: getComputedStyle(el).display,
      marginLeft: getComputedStyle(el).marginLeft,
      foldHidden: el.querySelector('.roster-fold')?.hidden ?? null,
      foldExpanded: el.querySelector('.roster-fold')?.getAttribute('aria-expanded') ?? null,
      foldCount: el.querySelector('.roster-fold-count')?.textContent ?? '',
    })) : [];
    document.body.setAttribute('data-tree-metrics', JSON.stringify(rows));
  }
  if (params.has('busy')) {
    const snap = OrreryPeerFixture.snapshot();
    const conn = snap.machines.find(m => m.id === 'inst-beta').connection;
    const states = [1, 0, null].map(working => {
      conn.last_counts = working === null ? undefined : {working, waiting:2, need:1};
      OrreryPeerFixture.setLiveSnapshot(snap);
      window.__renderer.render({localAgents, rosterEl: roster, beforeNode: past});
      const group = roster.querySelector('[data-peer-machine-group][data-peer-machine-id="inst-beta"]');
      return [!!group.querySelector('[data-peer-machine-issue="stale"]'), group.dataset.peerNeedCount,
              group.querySelector('[data-peer-working-count]')?.dataset.peerWorkingCount || '0'];
    });
    document.body.dataset.busy = JSON.stringify(states);
  }
  if (params.get('measure_stale_shift') === '1') {
    const LONG = {
      lead: 'CoordinatorWithAVeryLongAgentName',
      childA: 'ChildAgentWithAnExtremelyLongDisplayName',
      childB: 'AnotherChildAgentWithLongDisplayName',
      grand: 'GrandchildAgentWithTheLongestNameYet',
    };
    const snap = stale => ({
      synthetic: false,
      machines: [
        { id: 'inst-local', mail_instance_id: 'inst-local', name: 'Studio', slug: 'studio', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
        { id: 'inst-stale', mail_instance_id: 'inst-stale', name: 'StaleBox', slug: 'stalebox', glyph: '\u25B2', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected', directory_stale: stale } },
      ],
      agents: [
        { mail_instance_id: 'inst-stale', agent_id: '1', name: LONG.lead, isLocal: false, shareable: true, running: true, act_state: 'work', provider: 'anthropic', model: 'claude-sonnet', address_confirmation: { status: 'confirmed' } },
        { mail_instance_id: 'inst-stale', agent_id: '2', name: LONG.childA, parent_agent: LONG.lead.toLowerCase(), isLocal: false, shareable: true, running: true, act_state: 'wait', provider: 'openai', model: 'codex-default', address_confirmation: { status: 'confirmed' } },
        { mail_instance_id: 'inst-stale', agent_id: '3', name: LONG.childB, parent_agent: LONG.lead.toLowerCase(), isLocal: false, shareable: true, running: true, act_state: 'work', provider: 'google', model: 'gemini-pro', address_confirmation: { status: 'confirmed' } },
        { mail_instance_id: 'inst-stale', agent_id: '4', name: LONG.grand, parent_agent: LONG.childA.toLowerCase(), isLocal: false, shareable: true, running: true, act_state: 'wait', provider: 'anthropic', model: 'claude-haiku', address_confirmation: { status: 'confirmed' } },
      ],
    });
    localStorage.setItem('oc-peer-rail-open', JSON.stringify({'inst-stale': true}));
    const measure = () => [...roster.querySelectorAll('.agent.peer-agent')].map(el => {
      const name = el.querySelector('.cname');
      const box = name.getBoundingClientRect();
      return { name: name.textContent, depth: el.getAttribute('data-roster-depth'), left: box.left, right: box.right, width: box.width };
    });
    OrreryPeerFixture.setLiveSnapshot(snap(false));
    window.__renderer.render({localAgents, rosterEl: roster, beforeNode: past});
    const fresh = measure();
    OrreryPeerFixture.setLiveSnapshot(snap(true));
    window.__renderer.render({localAgents, rosterEl: roster, beforeNode: past});
    const stale = measure();
    document.body.setAttribute('data-stale-shift', JSON.stringify({fresh, stale}));
  }
  if (params.get('local_working') === '1') {
    const localBeacon = document.querySelector('.agent[data-name="Beacon"]');
    if (localBeacon) localBeacon.classList.add('working');
  }
  if (params.get('measure_styles') === '1') {
    const foldedHeader = document.querySelector('[data-peer-machine-group][data-peer-open="0"] .peer-machine-header');
    const openHeader = document.querySelector('[data-peer-machine-group][data-peer-open="1"] .peer-machine-header');
    const foldedChev = foldedHeader && foldedHeader.querySelector('.peer-machine-chevron');
    const openChev = openHeader && openHeader.querySelector('.peer-machine-chevron');
    const localRing = document.querySelector('.agent[data-name="Atlas"] > .medal .ring');
    const remoteRing = document.querySelector('.agent.peer-agent:not(.sel) > .medal .ring');
    const pinnedRing = document.querySelector('.agent.peer-agent[data-peer-pinned="1"]:not(.sel) > .medal .ring');
    const selRing = document.querySelector('.agent.peer-agent.sel > .medal .ring');
    const workingMotion = document.querySelector('.agent.peer-agent.working > .medal .roster-motion-ring');
    const workingStaticRing = document.querySelector('.agent.peer-agent.working > .medal .ring');
    const localWorkingMotion = document.querySelector('.agent:not(.peer-agent).working > .medal .roster-motion-ring');
    const metrics = {
      foldedHeader: foldedHeader ? {
        borderTopWidth: getComputedStyle(foldedHeader).borderTopWidth,
        borderRadius: getComputedStyle(foldedHeader).borderRadius,
        backgroundColor: getComputedStyle(foldedHeader).backgroundColor,
        fontFamily: getComputedStyle(foldedHeader).fontFamily,
        color: getComputedStyle(foldedHeader).color,
        chevronOpacity: foldedChev ? getComputedStyle(foldedChev).opacity : null,
      } : null,
      openHeader: openHeader ? {
        chevronOpacity: openChev ? getComputedStyle(openChev).opacity : null,
        color: getComputedStyle(openHeader).color,
      } : null,
      localRingBorder: localRing ? getComputedStyle(localRing).borderTopColor : null,
      remoteRingBorder: remoteRing ? getComputedStyle(remoteRing).borderTopColor : null,
      pinnedRingBorder: pinnedRing ? getComputedStyle(pinnedRing).borderTopColor : null,
      selRingBorder: selRing ? getComputedStyle(selRing).borderTopColor : null,
      workingMotion: workingMotion ? {
        display: getComputedStyle(workingMotion).display,
        borderTopColor: getComputedStyle(workingMotion).borderTopColor,
        borderRightColor: getComputedStyle(workingMotion).borderRightColor,
        motionBoxShadow: getComputedStyle(workingMotion).boxShadow,
        boxShadow: workingStaticRing ? getComputedStyle(workingStaticRing).boxShadow : null,
      } : null,
      localWorkingMotion: localWorkingMotion ? {
        display: getComputedStyle(localWorkingMotion).display,
        borderTopColor: getComputedStyle(localWorkingMotion).borderTopColor,
        borderRightColor: getComputedStyle(localWorkingMotion).borderRightColor,
      } : null,
    };
    document.body.setAttribute('data-style-metrics', JSON.stringify(metrics));
  }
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
            "--use-mock-keychain",
            "--password-store=basic",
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
def test_busy_peer_header_until_display_counts_expire(tmp_path):
    doc = parse_html(dump_dom(tmp_path, "?peer_preview=1&live=1&busy"))
    states = json.loads(by_attr(doc, "data-busy")[0].attrs["data-busy"])
    assert states == [[False, "1", "1"], [False, "1", "0"], [True, "0", "0"]]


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
    assert [g.attrs.get("data-peer-machine-glyph") for g in groups] == ["", ""]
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

    # Same-name local rows still receive the machine name badge, with no default shape.
    badges = by_attr(doc_default, "data-peer-local-badge", "1")
    assert len(badges) == 2
    assert all("\u25C6" not in b.text and "Studio" in b.text for b in badges)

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
def test_search_query_filters_remote_rows_and_empty_machine_headers(tmp_path):
    doc = parse_html(dump_dom(tmp_path, "?peer_preview=1&live=1&query=curie", profile_name="search-name"))
    groups = by_attr(doc, "data-peer-machine-group", "1")
    assert [g.attrs.get("data-peer-machine-id") for g in groups] == ["inst-alpha"]
    rows = by_attr(doc, "data-peer-remote", "1")
    assert [r.attrs.get("data-peer-party-key") for r in rows] == ["v1:inst-alpha:11"]
    header = by_attr(groups[0], "data-peer-machine-toggle")[0]
    body = by_attr(groups[0], "data-peer-machine-body")[0]
    assert header.attrs.get("aria-expanded") == "true"
    assert "hidden" not in body.attrs

    doc_role = parse_html(dump_dom(tmp_path, "?peer_preview=1&live=1&query=archivist", profile_name="search-role"))
    groups_role = by_attr(doc_role, "data-peer-machine-group", "1")
    assert [g.attrs.get("data-peer-machine-id") for g in groups_role] == ["inst-beta"]
    rows_role = by_attr(doc_role, "data-peer-remote", "1")
    assert [r.attrs.get("data-peer-party-key") for r in rows_role] == ["v1:inst-beta:21"]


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
    assert (
        curie_img.attrs.get("src") or curie_img.attrs.get("data-portrait-primary")
    ) == "/telemetry/portrait?v=4&name=Curie&hi=1"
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

    # Copy is qualified by the receiver's known machine address.
    assert not by_attr(doc, "data-peer-action")
    assert all(len(row.find_all(lambda n: has_class(n, "name-copy"))) == 1 for row in rows)
    for action in FORBIDDEN_ACTIONS:
        assert not by_attr(doc, "data-action", action)
    body = doc.find_all(lambda n: n.tag == "body")[0]
    assert body.attrs["data-peer-copy"] == "Curie@alphanode"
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
        assert len(local_rows) == 4, query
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


def test_cockpit_remote_copy_and_role_buttons_render_single_svg_after_upgrade(cockpit):
    """The two shared controls each keep one icon through an upgrade."""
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
    wait("document.querySelectorAll('.agent.peer-agent .name-copy').length===5")

    result = js("""(() => {
      if(window.OrreryButtonLanguage)window.OrreryButtonLanguage.upgrade();
      return Array.from(document.querySelectorAll('.agent.peer-agent'), row => ({
        copy: row.querySelectorAll('.name-copy svg').length,
        edit: row.querySelectorAll('.roster-edit-toggle svg').length,
        mail: row.querySelectorAll('[data-peer-action]').length,
      }));
    })()""")
    assert result == [{"copy": 1, "edit": 1, "mail": 0}] * 5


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
        assert b["text"] == "This machine", b
        assert "Studio" not in b["text"] and "Studio" not in b["aria"], b
    for b in badges["refreshed"]:
        assert b["machine"] == "This machine", b
        assert b["text"] == "This machine", b
    assert "Studio" not in badges["rosterText"]


def setup_machine_tags(cockpit):
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[
        {name:'FixtureLocal01',running:true,program:'codex',category:'agent',annot:{role:'Fixture Team'}}];
      renderRoster();
      OrreryPeerFixture.setLiveOnly(true);
      OrreryPeerFixture.setLiveSnapshot({configured:true,machines:[
        {mail_instance_id:'fixture-local',name:'Fixture Node A',isLocal:true,shareable:true},
        {mail_instance_id:'fixture-remote',name:'Fixture Node B',isLocal:false,shareable:true}],
        agents:[{mail_instance_id:'fixture-remote',agent_id:'fixture-agent',name:'FixturePeer01',
          isLocal:false,shareable:true,running:true,program:'codex',address_confirmation:{status:'confirmed'},
          annot:{role:'Fixture Team'}}]});
      OrreryPeerFixture.setEnabled(true);""")
    wait("document.querySelector('#roster .agent.peer-agent') !== null")


@pytest.mark.parametrize("width", [272, 220])
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_machine_tag_right_edge(cockpit, width, theme):
    setup_machine_tags(cockpit)
    js, wait, *_ = cockpit
    js(f"""OrreryColorTheme.setPreference('{theme}');
      document.querySelector('.grid').style.setProperty('--roster-track','{width}px');
      setRosterGrouping('team');OrreryPeerFixture.setEnabled(true)""")
    wait("document.querySelector('#roster .peer-agent .peer-machine-tag') !== null")
    assert js("OrreryColorTheme.resolved") == theme
    assert js("document.querySelector('.roster').getBoundingClientRect().width") == pytest.approx(width, abs=1)
    rows = js("""(()=>{
      const tags=[...document.querySelectorAll('#roster .peer-machine-tag')];
      const rect=(tag,selector)=>tag.closest('.agent').querySelector(selector).getBoundingClientRect();
      const pins=tags.map(tag=>rect(tag,'.pin-toggle'));
      const edges=tags.map(tag=>tag.getBoundingClientRect().right);
      const roster=tags[0].closest('.roster');
      roster.classList.add('select-mode');
      const results=tags.map((tag,i)=>{
        const r=tag.getBoundingClientRect(), check=rect(tag,'.bulk-check');
        return [pins[i].width, pins[i].right-edges[i], r.right-edges[i], r.top-check.bottom];
      });
      roster.classList.remove('select-mode');
      return results;
    })()""")
    assert len(rows) >= 2
    for pin_width, delta, shift, clearance in rows:
        assert pin_width > 0 and abs(delta) <= 1, rows
        assert abs(shift) <= 1 and clearance >= 0, rows


def test_cockpit_machine_tag_layout_follows_roster_grouping_and_peer_toggle(cockpit):
    setup_machine_tags(cockpit)
    js, *_ = cockpit
    for mode, enabled, demo in [('machine', True, False), ('team', True, False), ('machine', True, False),
                                ('team', True, False), ('team', True, True), ('team', False, False)]:
        js(f"OrreryDemo.on=false; setRosterGrouping('{mode}'); OrreryPeerFixture.setEnabled({str(enabled).lower()});")
        if demo:
            assert js("""(async () => {
              const selector = '#roster .agent:not(.peer-agent) .cbody > .peer-machine-tag';
              await pollAgents();
              const tag = document.querySelector(selector);
              await pollAgents();
              if (!tag || document.querySelector(selector) !== tag) return false;
              OrreryDemo.on = true;
              renderRoster();
              return !tag.isConnected;
            })()""")
        rows = js("""Array.from(document.querySelectorAll('#roster .agent .cbody'), body => ({
          remote: body.closest('.agent').classList.contains('peer-agent'),
          tag: [...body.children].some(child => child.classList.contains('peer-machine-tag')),
          layout: body.hasAttribute('data-peer-machine-tag'),
        }))""")
        assert {row['remote'] for row in rows} == ({False, True} if enabled else {False}), (mode, rows)
        assert all(row['tag'] == row['layout'] == (mode == 'team' and enabled) for row in rows), (mode, rows)


def test_cockpit_team_machine_tag_is_reused_when_machine_has_emoji(cockpit):
    js, _, _, _, _ = cockpit
    assert js("""(() => {
      rosterAnnotationEpoch++;
      liveRosterAgents=[{name:'FixtureLocal01',running:true,program:'codex',category:'agent',
        annot:{role:'Fixture Team'}}];
      renderRoster();
      OrreryPeerFixture.setLiveOnly(true);
      OrreryPeerFixture.setLiveSnapshot({configured:true,machines:[{
        mail_instance_id:'fixture-local',name:'Fixture Node A',isLocal:true,shareable:true,emoji:'🧪',
      }]});
      OrreryPeerFixture.setEnabled(true);
      const mutations = new MutationObserver(() => {});
      mutations.observe(document.getElementById('roster'), {childList:true,subtree:true});
      const inserts = () => mutations.takeRecords().flatMap(record => [...record.addedNodes])
        .filter(node => node.matches?.('.peer-machine-tag[data-peer-local-badge="1"]')).length;
      setRosterGrouping('team');
      const first = inserts();
      renderRoster();
      const second = inserts();
      mutations.disconnect();
      return [first, second];
    })()""") == [1, 0]


def test_search_query_matches_remote_name_role_model_and_machine():
    data = run_node(
        """
        const model = A.buildModel(F, { localAgents: [] }, { enabled: true });
        const names = query => model.remoteAgents
          .filter(agent => A.matchesQuery(agent, query))
          .map(agent => agent.name + '@' + agent.machineName)
          .sort();
        console.log(JSON.stringify({
          all: model.remoteAgents.map(agent => agent.name + '@' + agent.machineName).sort(),
          blank: names(''),
          name: names('Cipher'),
          role: names('Code review'),
          model: names('codex-default'),
          rawModel: A.matchesQuery({model:'Compact', raw:{model_raw:'Vendor-Neon'}}, ' NEON '),
          machine: names('Cluster'),
          miss: names('nobody-here'),
        }));
        """
    )
    assert data["blank"] == data["all"]
    assert data["name"] == ["Cipher@Workstation"]
    assert data["role"] == ["Cipher@Workstation"]
    assert data["rawModel"] is True
    assert data["model"] == ["Cipher@Workstation", "Echo@Cluster"]
    assert data["machine"] == ["Echo@Cluster", "HorizonPlannerAlpha@Cluster"]
    assert data["miss"] == []


def test_remote_rows_and_counts_show_act_disp():
    data = run_node(
        """
        const row = (name, state) => ({ mail_instance_id: 'inst-a', agent_id: name, name, isLocal: false, shareable: true, running: true, ...state });
        F.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-a', mail_instance_id: 'inst-a', name: 'host-a', slug: 'host-a', tone_token: 'peer-a', isLocal: false, shareable: true },
          ],
          agents: [
            row('Unread', { act_state: 'wait', act_disp: 'work' }),
            row('Resting', { act_state: 'wait', act_disp: 'wait' }),
            row('Older', { act_state: 'wait' }),
            row('OlderWork', { act_state: 'work' }),
            row('Asking', { act_state: 'question', act_disp: 'question' }),
            row('Stalled', { act_state: 'stalled', act_disp: 'stalled' }),
          ],
        });
        const model = A.buildModel(F, { localAgents: [] }, { enabled: true });
        console.log(JSON.stringify([model.machineGroups[0].workingCount,
          Object.fromEntries(model.remoteAgents.map(a => [a.name, A.presenceInfo(a.raw).key]))]));
        """
    )
    assert data == [2, {"Unread": "working", "Resting": "waiting", "Older": "waiting", "OlderWork": "working",
                        "Asking": "question", "Stalled": "stalled"}]


def test_working_detection_and_pin_key_contract():
    data = run_node(
        """
        F.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'local-host', slug: 'local-host', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-a', mail_instance_id: 'inst-a', name: 'host-a', slug: 'host-a', glyph: '\u25B2', tone_token: 'peer-a', color: '#45b7d1', isLocal: false, shareable: true },
            { id: 'inst-b', mail_instance_id: 'inst-b', name: 'host-b', slug: 'host-b', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true },
          ],
          agents: [
            { mail_instance_id: 'inst-a', agent_id: '1', name: 'Alpha', isLocal: false, shareable: true, running: true, act_state: 'working' },
            { mail_instance_id: 'inst-a', agent_id: '2', name: 'Beta', isLocal: false, shareable: true, running: true, working: true, act_state: 'idle' },
            { mail_instance_id: 'inst-a', agent_id: '3', name: 'Gamma', isLocal: false, shareable: true, running: false, working: true, act_state: 'working' },
            { mail_instance_id: 'inst-b', agent_id: '4', name: 'Alpha', isLocal: false, shareable: true, running: true, act_state: 'wait' },
          ],
        });
        const backing = { 'oc-pinned-agents': JSON.stringify(['Alpha@host-a', 'Alpha']) };
        const store = {
          getItem: k => Object.prototype.hasOwnProperty.call(backing, k) ? backing[k] : null,
          setItem: (k, v) => { backing[k] = String(v); },
        };
        const model = A.buildModel(F, { localAgents: [{ name: 'Alpha' }], storage: store }, { enabled: true, storage: store });
        F.clearLiveSnapshot();
        console.log(JSON.stringify({
          pinnedRemote: model.pinnedRemoteAgents.map(a => ({ name: a.name, pinKey: a.pinKey, machine: a.machineName, color: a.machineColor })),
          groups: model.machineGroups.map(g => ({
            id: g.machineId,
            color: g.machineColor,
            working: g.workingCount,
            total: g.totalCount,
            all: g.agents.map(a => a.name),
            unpinned: g.unpinnedAgents.map(a => a.name),
          })),
          presence: model.remoteAgents.map(a => ({ pinKey: a.pinKey, key: A.presenceInfo(a.raw).key })),
        }));
        """
    )
    assert data["pinnedRemote"] == [
        {"name": "Alpha", "pinKey": "Alpha@host-a", "machine": "host-a", "color": "#45b7d1"}
    ]
    assert data["groups"] == [
        {
            "id": "inst-a",
            "color": "#45b7d1",
            "working": 2,
            "total": 3,
            "all": ["Alpha", "Beta", "Gamma"],
            "unpinned": ["Beta", "Gamma"],
        },
        {
            "id": "inst-b",
            "color": "",
            "working": 0,
            "total": 1,
            "all": ["Alpha"],
            "unpinned": ["Alpha"],
        },
    ]
    assert data["presence"] == [
        {"pinKey": "Alpha@host-a", "key": "working"},
        {"pinKey": "Beta@host-a", "key": "working"},
        {"pinKey": "Gamma@host-a", "key": "offline"},
        {"pinKey": "Alpha@host-b", "key": "waiting"},
    ]


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_option_c_header_and_ring_colors_in_browser(tmp_path):
    doc = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&custom_pin_snap=1&open_map=%7B%22inst-host-a%22%3Atrue%7D&select_party=v1:inst-host-a:102&pinned=%5B%22Atlas%40host-a%22%5D&local_working=1&measure_styles=1",
        )
    )
    body = doc.find_all(lambda n: n.tag == "body")[0]
    metrics = json.loads(body.attrs["data-style-metrics"])

    # Option C header: borderless, transparent, Fraunces serif, machine color, chevron hidden when folded and visible when open.
    fh = metrics["foldedHeader"]
    assert fh["borderTopWidth"] == "0px"
    assert fh["borderRadius"] == "0px"
    assert fh["backgroundColor"] == "rgba(0, 0, 0, 0)"
    assert "Fraunces" in fh["fontFamily"]
    assert fh["chevronOpacity"] == "0"
    oh = metrics["openHeader"]
    assert oh["chevronOpacity"] == "1"
    # host-a uses custom color #45b7d1 -> rgb(69, 183, 209)
    assert oh["color"] == "rgb(69, 183, 209)"

    # Static ring: local stays --hair, remote (both in group and pinned) uses ~0.55 machine color, selected uses neutral ink.
    assert metrics["localRingBorder"] == "rgba(127, 127, 127, 0.4)"
    assert metrics["remoteRingBorder"] == "color(srgb 0.270588 0.717647 0.819608 / 0.55)"
    assert metrics["pinnedRingBorder"] == "color(srgb 0.270588 0.717647 0.819608 / 0.55)"
    assert metrics["selRingBorder"] == "rgb(238, 238, 238)"

    # Working motion ring: remote uses 1.0 machine color + machine-colored glow; local stays amber.
    wm = metrics["workingMotion"]
    assert wm["display"] == "block"
    assert wm["borderTopColor"] == "rgb(69, 183, 209)"
    assert wm["borderRightColor"] == "rgb(69, 183, 209)"
    assert wm["motionBoxShadow"] == "none"
    assert wm["boxShadow"] != "none"
    assert "0.270588 0.717647 0.819608" in wm["boxShadow"] or "69, 183, 209" in wm["boxShadow"]
    assert "242, 182, 90" not in wm["boxShadow"]

    lwm = metrics["localWorkingMotion"]
    assert lwm["display"] == "block"
    assert lwm["borderTopColor"] == "rgb(242, 182, 90)"
    assert lwm["borderRightColor"] == "rgb(242, 182, 90)"

    # Quiet counts: working machine shows '2 / 2', zero-working machine shows '1' with no working dot.
    host_a_hdr = by_attr(doc, "data-peer-machine-toggle", "inst-host-a")[0]
    host_b_hdr = by_attr(doc, "data-peer-machine-toggle", "inst-host-b")[0]
    assert "/" in host_a_hdr.text
    assert by_attr(host_a_hdr, "data-peer-working-count")[0].attrs["data-peer-working-count"] == "2"
    assert by_attr(host_a_hdr, "data-peer-count")[0].attrs["data-peer-count"] == "2"
    assert "/" not in host_b_hdr.text
    assert by_attr(host_b_hdr, "data-peer-count")[0].attrs["data-peer-count"] == "1"
    assert by_attr(host_b_hdr, "data-peer-working-count") == []


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_remote_agent_pinning_top_section_badge_dedup_and_no_collision(tmp_path):
    # Pin Atlas@host-a while host-a is FOLDED: appears at top with machine badge, not duplicated in body.
    doc_pinned = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&custom_pin_snap=1&icon_stub=1&pinned=%5B%22Atlas%40host-a%22%5D",
            profile_name="pin-flow",
        )
    )
    assert by_attr(doc_pinned, "data-peer-error") == []
    host_a_group = next(
        g for g in by_attr(doc_pinned, "data-peer-machine-group", "1")
        if g.attrs.get("data-peer-machine-id") == "inst-host-a"
    )
    assert host_a_group.attrs.get("data-peer-open") == "0"

    pinned_rows = by_attr(doc_pinned, "data-peer-pinned", "1")
    assert len(pinned_rows) == 1
    pin_row = pinned_rows[0]
    assert pin_row.attrs.get("data-peer-pin-key") == "Atlas@host-a"
    assert has_class(pin_row, "pinned") and has_class(pin_row, "working")
    assert "data-pinned-branch" in pin_row.attrs

    # Top pinned section renders remote card BEFORE local unpinned Atlas, with compact machine badge right after name.
    scroll = doc_pinned.find_all(lambda n: has_class(n, "scroll"))[0]
    scroll_agents = [c for c in scroll.children if has_class(c, "agent")]
    assert scroll_agents[0] is pin_row
    assert scroll_agents[1].attrs.get("data-name") == "Atlas"
    assert has_class(pin_row, "pinned-boundary")

    badge = by_attr(pin_row, "data-peer-pinned-machine", "host-a")[0]
    assert "\u25B2" not in badge.text and "host-a" in badge.text
    pin_btn = by_attr(pin_row, "data-peer-pin-toggle", "Atlas@host-a")[0]
    assert pin_btn.attrs.get("aria-pressed") == "true"
    assert has_class(pin_btn.parent, "crow1")
    assert pin_btn.find_all(lambda n: n.tag == "svg" and n.attrs.get("data-stub-icon") == "pin")

    # Local Atlas and host-b Atlas are NOT pinned.
    local_atlas = by_attr(doc_pinned, "data-name", "Atlas")[0]
    assert not has_class(local_atlas, "pinned")
    host_b_body = by_attr(doc_pinned, "data-peer-machine-body", "inst-host-b")[0]
    host_b_rows = by_attr(host_b_body, "data-peer-remote", "1")
    assert len(host_b_rows) == 1 and not has_class(host_b_rows[0], "pinned")

    # Expanding host-a does NOT duplicate Atlas@host-a inside host-a body.
    doc_open = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&custom_pin_snap=1&click_machine=inst-host-a",
            profile_name="pin-flow",
        )
    )
    host_a_body = by_attr(doc_open, "data-peer-machine-body", "inst-host-a")[0]
    body_keys = [r.attrs.get("data-peer-pin-key") for r in by_attr(host_a_body, "data-peer-remote", "1")]
    assert body_keys == ["Beta@host-a"]
    assert len(by_attr(doc_open, "data-peer-party-key", "v1:inst-host-a:101")) == 1

    # Clicking .pin-toggle on Beta@host-a pins it without opening Mail; clicking Atlas@host-a unpins it.
    doc_toggled = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&custom_pin_snap=1&click_pin=Beta%40host-a",
            profile_name="pin-flow",
        )
    )
    body_tag = doc_toggled.find_all(lambda n: n.tag == "body")[0]
    stored = json.loads(body_tag.attrs.get("data-pinned-store") or "[]")
    assert set(stored) == {"Atlas@host-a", "Beta@host-a"}
    assert len(by_attr(doc_toggled, "data-peer-pinned", "1")) == 2
    host_a_body_after = by_attr(doc_toggled, "data-peer-machine-body", "inst-host-a")[0]
    assert by_attr(host_a_body_after, "data-peer-remote", "1") == []

    # Unpinning Atlas@host-a removes it from pinned section and restores it into host-a body.
    doc_unpinned = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&custom_pin_snap=1&click_pin=Atlas%40host-a",
            profile_name="pin-flow",
        )
    )
    pinned_after_unpin = [r.attrs.get("data-peer-pin-key") for r in by_attr(doc_unpinned, "data-peer-pinned", "1")]
    assert pinned_after_unpin == ["Beta@host-a"]
    host_a_body_restored = by_attr(doc_unpinned, "data-peer-machine-body", "inst-host-a")[0]
    assert [r.attrs.get("data-peer-pin-key") for r in by_attr(host_a_body_restored, "data-peer-remote", "1")] == ["Atlas@host-a"]


def test_cockpit_wiring_unifies_remote_rings_and_preserves_local_amber_and_pin_boundary():
    cockpit_html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    assert ".agent.peer-agent > .medal .ring{border-color:color-mix(in srgb,var(--peer-ring-color,var(--cloud-ink,#68b6d6)) 55%,transparent)}" in cockpit_html
    assert ".agent.peer-agent.sel > .medal .ring{border-color:var(--ink)}" in cockpit_html
    assert ".agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{" in cockpit_html
    assert "border-top-color:var(--amber);border-right-color:var(--amber);" in cockpit_html
    assert ".agent.peer-agent:is(.working,[data-folded-working]) > .medal .roster-motion-ring{" in cockpit_html
    assert "border-top-color:var(--peer-ring-color,var(--cloud-ink,#68b6d6));" in cockpit_html
    assert '<link rel="stylesheet" href="/telemetry/static/network_graph.css">' in cockpit_html
    assert '.orrery-agent.peer-agent[data-peer-remote="1"] .peer-agent-ring{' in cockpit_html
    assert '.orrery-agent.peer-agent[data-peer-remote="1"].is-peer-selected .peer-agent-ring{' in cockpit_html
    assert '.orrery-agent.peer-agent[data-peer-remote="1"].is-working .orrery-motion-ring{' in cockpit_html
    assert "pinnedAgents:()=>pinnedAgents" in cockpit_html
    assert "togglePinned:(key,displayLabel)=>togglePeerPinned(key,displayLabel)" in cockpit_html
    assert "paintPinnedBoundary:()=>paintPinnedBoundary()" in cockpit_html
    assert "rosterEl.querySelectorAll(':scope > .agent').forEach(el=>el.classList.toggle('pinned-boundary',el===lastPinned));" in cockpit_html


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_remote_rows_share_local_row_geometry_and_hide_actions_at_rest(tmp_path):
    doc = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&row_parity=1&click_machine=inst-alpha&measure_parity=1",
            profile_name="row-parity",
        )
    )
    body = doc.find_all(lambda n: n.tag == "body")[0]
    assert by_attr(doc, "data-peer-error") == []
    metrics = json.loads(body.attrs["data-parity-metrics"])
    local, remote = metrics["local"], metrics["remote"]

    # Same row, portrait, and line boxes as a local agent card.
    assert abs(local["row"]["height"] - remote["row"]["height"]) <= 1
    assert abs(local["medal"]["width"] - remote["medal"]["width"]) <= 0.5
    assert abs(local["medal"]["height"] - remote["medal"]["height"]) <= 0.5
    local_medal_offset = local["medal"]["top"] - local["row"]["top"]
    remote_medal_offset = remote["medal"]["top"] - remote["row"]["top"]
    assert abs(local_medal_offset - remote_medal_offset) <= 0.5
    assert abs(local["runtime"]["left"] - remote["runtime"]["left"]) <= 0.5
    assert abs(local["model"]["left"] - remote["model"]["left"]) <= 0.5

    # The long name fits on one line at the normal rail width, and the role is
    # a single ellipsised line instead of wrapping into the runtime row.
    for row, expected_name in ((local, "WorkerAlphaLongDisplay"), (remote, "WorkerBravoLongDisplay")):
        assert row["name"]["text"] == expected_name
        assert row["name"]["scrollWidth"] <= row["name"]["clientWidth"] + 1
        assert row["role"]["text"] == "Release coordination and verification lead"
        assert row["role"]["whiteSpace"] == "nowrap"
        assert row["role"]["height"] <= 20
        assert row["model"]["text"] == "claude-sonnet-4-6"
        assert "48%" in row["context"]["text"]

    # Remote and local copy occupy the same quiet-action slot.
    assert float(remote["copy"]["opacity"]) == 0
    assert float(local["copy"]["opacity"]) == 0
    assert abs(local["copy"]["height"] - remote["copy"]["height"]) <= 0.5
    assert remote["hasSeparateBody"] is False

    # Narrowing the rail truncates both names the same way but keeps the role
    # on one line and the shared row boxes identical.
    narrow_local, narrow_remote = metrics["narrow"]["local"], metrics["narrow"]["remote"]
    for row in (narrow_local, narrow_remote):
        assert row["name"]["scrollWidth"] > row["name"]["clientWidth"]
        assert row["role"]["whiteSpace"] == "nowrap"
        assert row["role"]["height"] <= 20
    assert abs(narrow_local["row"]["height"] - narrow_remote["row"]["height"]) <= 3
    assert abs(narrow_local["name"]["left"] - narrow_remote["name"]["left"]) <= 0.5


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_stale_directory_toggle_keeps_remote_row_name_position_stable(tmp_path):
    # A directory flipping stale (and back) must not reflow the name row: the
    # ⚠ indicator takes its own reserved slot instead of stealing width from the
    # name. Regression for the left pane's "shakes left-right" jitter.
    doc = parse_html(
        dump_dom(tmp_path, "?peer_preview=1&measure_stale_shift=1", profile_name="stale-shift")
    )
    assert by_attr(doc, "data-peer-error") == []
    body = doc.find_all(lambda n: n.tag == "body")[0]
    data = json.loads(body.attrs["data-stale-shift"])
    fresh = {row["name"]: row for row in data["fresh"]}
    stale = {row["name"]: row for row in data["stale"]}
    assert set(fresh) == set(stale) and len(fresh) == 4
    for name, before in fresh.items():
        after = stale[name]
        assert before["depth"] == after["depth"]
        # Name start position and width are unchanged across the stale flip.
        assert abs(before["left"] - after["left"]) <= 0.5, (name, before, after)
        assert abs(before["width"] - after["width"]) <= 0.5, (name, before, after)


def test_remote_rows_reuse_shared_row_typography_and_keep_full_names():
    css = run_node("console.log(JSON.stringify(A.ROSTER_CSS));")
    source = PEER_AGENTS.read_text(encoding="utf-8")
    cockpit_html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")

    # One row implementation: the shared local classes, no peer-only body,
    # name, role, or trail wrappers.
    for shared in ("cbody", "crow1", "cname", "roster-role", "roster-runtime",
                   "roster-model", "roster-context", "agent-status", "pin-toggle"):
        assert shared in source, shared
    for removed in ("peer-body", "peer-crow", "peer-role", "peer-trail"):
        assert removed not in source, removed
    assert "cname peer-name" not in source
    assert "roster-role peer-role" not in source

    # The local stylesheet owns the one-line name and role boxes; the peer
    # module only adds remote tone/affordance rules.
    assert "  .cname{font-family:var(--serif)" in cockpit_html
    cname_css = cockpit_html.split("  .cname{font-family:var(--serif)", 1)[1].split("}", 1)[0]
    for required in ("white-space:nowrap", "overflow:hidden", "text-overflow:ellipsis"):
        assert required in cname_css, required
    role_css = cockpit_html.split("  .roster-role{", 1)[1].split("}", 1)[0]
    assert "white-space:nowrap" in role_css
    assert "text-overflow:ellipsis" in role_css
    assert ".agent.peer-agent .cname{" not in css
    assert ".agent.peer-agent .roster-role{" not in css
    assert ".agent.peer-agent .peer-trail" not in css

    # Group cards and pinned cards render .crow1 > .cname with the full title.
    dom_data = run_node(
        """
        function makeDoc(){
          function makeNode(tag){
            const attrs = {};
            const node = {
              tagName: String(tag).toUpperCase(),
              className: '',
              children: [],
              style: {},
              setAttribute(k, v){ attrs[k] = String(v); if (k === 'class') this.className = String(v); },
              getAttribute(k){ return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
              hasAttribute(k){ return Object.prototype.hasOwnProperty.call(attrs, k); },
              appendChild(child){ this.children.push(child); child.parentNode = this; return child; },
              addEventListener(){},
              querySelectorAll(){ return []; },
            };
            return node;
          }
          return { createElement: makeNode, createTextNode: (t) => ({ textContent: String(t) }) };
        }
        const doc = makeDoc();
        const agent = {
          partyKey: 'v1:inst-a:99',
          pinKey: 'VeryLongRemoteAgentNameExample@host-a',
          name: 'VeryLongRemoteAgentNameExample',
          machineId: 'inst-a',
          machineName: 'host-a',
          machineGlyph: '\\u25B2',
          machineTone: 'peer-a',
          addressStatus: 'confirmed',
          directoryStale: false,
          raw: { synthetic: false, running: true, act_state: 'work' },
        };
        function findClass(node, cls){
          const classes = (node.className || '').split(/\\s+/);
          if (classes.indexOf(cls) >= 0) return node;
          for (const c of (node.children || [])){
            const found = findClass(c, cls);
            if (found) return found;
          }
          return null;
        }
        const overflow = A.createRemoteRow(doc, null, {...agent,
          raw: {...agent.raw, harness_kind:'dsh', ctx_used:136, ctx_window:'33K'}}, {isPinned:false});
        const context = findClass(overflow, 'roster-context');
        const groupRow = A.createRemoteRow(doc, null, agent, { isPinned: false });
        const pinnedRow = A.createRemoteRow(doc, null, agent, { isPinned: true });
        const groupName = findClass(groupRow, 'cname');
        const pinnedName = findClass(pinnedRow, 'cname');
        const pinnedBadge = findClass(pinnedRow, 'peer-pinned-machine');
        console.log(JSON.stringify({
          overflow: [context.getAttribute('aria-valuenow'), context.getAttribute('aria-valuetext'),
            context.children[0].children[0].style.width, context.children[1].textContent],
          groupTitle: groupName && groupName.getAttribute('title'),
          groupText: groupName && groupName.textContent,
          pinnedTitle: pinnedName && pinnedName.getAttribute('title'),
          pinnedText: pinnedName && pinnedName.textContent,
          hasPinnedBadge: Boolean(pinnedBadge),
          groupBody: Boolean(findClass(groupRow, 'cbody')),
          groupCrow: Boolean(findClass(groupRow, 'crow1')),
          groupTrail: Boolean(findClass(groupRow, 'peer-trail')),
        }));
        """
    )
    assert dom_data["overflow"] == ["100", "136% used", "100%", "136%"]
    assert dom_data["groupTitle"] == "VeryLongRemoteAgentNameExample"
    assert dom_data["groupText"] == "VeryLongRemoteAgentNameExample"
    assert dom_data["pinnedTitle"] == "VeryLongRemoteAgentNameExample"
    assert dom_data["pinnedText"] == "VeryLongRemoteAgentNameExample"
    assert dom_data["hasPinnedBadge"] is True
    assert dom_data["groupBody"] is True
    assert dom_data["groupCrow"] is True
    assert dom_data["groupTrail"] is False


def test_machine_color_and_emoji_override_tone_token_in_rail_and_mail():
    data = run_node(
        """
        function makeDoc(){
          function makeNode(tag){
            const attrs = {};
            const props = {};
            const node = {
              tagName: String(tag).toUpperCase(),
              className: '',
              children: [],
              style: {
                setProperty(k, v){ props[k] = String(v); },
                removeProperty(k){ delete props[k]; },
                getPropertyValue(k){ return props[k] || ''; },
              },
              setAttribute(k, v){ attrs[k] = String(v); if (k === 'class') this.className = String(v); },
              getAttribute(k){ return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; },
              removeAttribute(k){ delete attrs[k]; },
              hasAttribute(k){ return Object.prototype.hasOwnProperty.call(attrs, k); },
              appendChild(child){ this.children.push(child); child.parentNode = this; return child; },
              append(...items){ for (const c of items) this.appendChild(typeof c === 'string' ? { textContent: c } : c); },
              addEventListener(){},
              querySelectorAll(){ return []; },
              querySelector(){ return null; },
            };
            return node;
          }
          return { createElement: makeNode, createTextNode: (t) => ({ textContent: String(t) }) };
        }
        F.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'LocalHost', slug: 'local-host', glyph: '\\u25C6', emoji: '🧭', color: '#63c98a', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-b', mail_instance_id: 'inst-b', name: 'RemoteHost', slug: 'remote-host', glyph: '\\u25B2', emoji: '🦊', color: '#e87f9a', tone_token: 'peer-a', isLocal: false, shareable: true, connection: { state: 'connected' } },
          ],
          agents: [
            { mail_instance_id: 'inst-b', agent_id: '1', name: 'Alpha', isLocal: false, shareable: true, running: true, act_state: 'work' },
          ],
        });
        const backing = { 'oc-pinned-agents': JSON.stringify(['Alpha@remote-host']) };
        const store = {
          getItem: k => Object.prototype.hasOwnProperty.call(backing, k) ? backing[k] : null,
          setItem: (k, v) => { backing[k] = String(v); },
        };
        const model = A.buildModel(F, { localAgents: [{ name: 'Alpha' }], storage: store }, { enabled: true, storage: store });
        F.clearLiveSnapshot();
        const doc = makeDoc();
        const group = A.createMachineGroup(doc, F, model.machineGroups[0], { open: true, storage: store });
        const pinned = A.createRemoteRow(doc, F, model.pinnedRemoteAgents[0], { isPinned: true });
        const localBadge = A.createLocalBadge(doc, model.localMachine);
        function findClass(node, cls){
          const classes = (node.className || '').split(/\\s+/);
          if (classes.indexOf(cls) >= 0) return node;
          for (const c of (node.children || [])){
            const found = findClass(c, cls);
            if (found) return found;
          }
          return null;
        }
        const pinnedBadge = findClass(pinned, 'peer-pinned-machine');
        const headerGlyph = findClass(group, 'peer-machine-glyph');
        const pinnedGlyph = findClass(pinned, 'peer-pinned-machine-glyph');
        const localGlyph = findClass(localBadge, 'peer-local-badge-glyph');
        console.log(JSON.stringify({
          groupColor: group.style.getPropertyValue('--cloud-ink'),
          groupRgb: group.style.getPropertyValue('--cloud-rgb'),
          groupRing: group.style.getPropertyValue('--peer-ring-color'),
          headerGlyph: headerGlyph && headerGlyph.textContent,
          pinnedColor: pinnedBadge && pinnedBadge.style.getPropertyValue('--cloud-ink'),
          pinnedRgb: pinnedBadge && pinnedBadge.style.getPropertyValue('--cloud-rgb'),
          pinnedGlyph: pinnedGlyph && pinnedGlyph.textContent,
          localColor: localBadge.style.getPropertyValue('--cloud-ink'),
          localRgb: localBadge.style.getPropertyValue('--cloud-rgb'),
          localGlyph: localGlyph && localGlyph.textContent,
        }));
        """
    )
    assert data == {
        "groupColor": "#e87f9a",
        "groupRgb": "232, 127, 154",
        "groupRing": "#e87f9a",
        "headerGlyph": "🦊",
        "pinnedColor": "#e87f9a",
        "pinnedRgb": "232, 127, 154",
        "pinnedGlyph": "🦊",
        "localColor": "#63c98a",
        "localRgb": "99, 201, 138",
        "localGlyph": "🧭",
    }


def test_monochrome_emoji_badges_use_machine_color_across_rail_mail_and_settings(tmp_path):
    if not CHROME:
        pytest.skip("chromium is not installed")
    cockpit_html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    style_blocks = cockpit_html.split("<style>", 1)[1].split("</style>", 1)[0]
    light_css = (BRIDGE / "theme_light.css").read_text(encoding="utf-8")
    peer_fixture_js = PEER_FIXTURE.read_text(encoding="utf-8")
    peer_agents_js = PEER_AGENTS.read_text(encoding="utf-8")
    conv_mail_js = (BRIDGE / "conversation_mail.js").read_text(encoding="utf-8")

    probe_html = f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>{style_blocks}</style>
<style>{light_css}</style>
</head><body>
<div id="roster" class="scroll">
  <div class="agent" data-name="Alpha">
    <div class="crow1"><span class="cname">Alpha</span></div>
  </div>
</div>
<div id="mailPanel" class="conversation-panel">
  <article id="mailArticle"></article>
</div>
<div id="settingsHost">
  <span class="peer-machines-badge-preview" id="settingsPreview" style="--cloud-ink:#e87f9a;--cloud-rgb:232,127,154;">◆</span>
  <div class="peer-machine-remote-row" style="--cloud-ink:#63c98a;--cloud-rgb:99,201,138;">
    <span class="peer-machine-remote-glyph" id="settingsRemoteGlyph">★</span>
  </div>
</div>
<script>{peer_fixture_js}</script>
<script>{peer_agents_js}</script>
<script>{conv_mail_js}</script>
<script>
const F = window.OrreryPeerFixture;
const A = window.OrreryPeerAgents;
const M = window.OrreryConversationMail;
F.setEnabled(true);
F.setLiveSnapshot({{
  configured: true,
  synthetic: false,
  machines: [
    {{ id: 'm-loc', mail_instance_id: 'm-loc', name: 'local-host', slug: 'local-host', glyph_id: 'emoji', emoji: '◆', tone_token: 'local', isLocal: true, shareable: true }},
    {{ id: 'm-rem', mail_instance_id: 'm-rem', name: 'remote-host', slug: 'remote-host', glyph_id: 'emoji', emoji: '★', color: '#63c98a', tone_token: 'peer-a', isLocal: false, shareable: true, connection: {{ state: 'connected' }} }},
  ],
  agents: [
    {{ mail_instance_id: 'm-rem', agent_id: '1', name: 'Alpha', isLocal: false, shareable: true, running: true, act_state: 'work' }},
    {{ mail_instance_id: 'm-rem', agent_id: '2', name: 'Beta', isLocal: false, shareable: true, running: true, act_state: 'wait' }},
  ],
  messages: [],
}});
const storageBacking = {{ 'oc-settings-peer-preview': '1', 'oc-pinned-agents': JSON.stringify(['Alpha@remote-host']) }};
const storage = {{
  getItem: k => Object.prototype.hasOwnProperty.call(storageBacking, k) ? storageBacking[k] : null,
  setItem: (k, v) => {{ storageBacking[k] = String(v); }},
}};
const roster = document.getElementById('roster');
A.render({{ rosterEl: roster, fixture: F, localAgents: [{{ name: 'Alpha' }}], enabled: true, storage }});
const pinnedRow = roster.querySelector('[data-peer-pinned="1"]');
const mailArticle = document.getElementById('mailArticle');
M.render(
  {{
    ts: '2026-12-07T00:00:00Z',
    mail: [{{
      direction: 'received',
      sender: 'Alpha@remote-host',
      recipients: ['LocalLead'],
      subject: 'Sync',
      importance: 'normal',
      coverage: 'complete',
    }}],
  }},
  mailArticle,
  {{ name: 'LocalLead' }}
);

function measure() {{
  const headerGlyph = roster.querySelector('.peer-machine-glyph');
  const pinnedGlyph = pinnedRow && pinnedRow.querySelector('.peer-pinned-machine-glyph');
  const localGlyph = roster.querySelector('.peer-local-badge-glyph');
  const mailGlyph = mailArticle.querySelector('.conversation-mail-machine-glyph');
  const settingsPreview = document.getElementById('settingsPreview');
  const settingsRemoteGlyph = document.getElementById('settingsRemoteGlyph');
  return {{
    headerColor: getComputedStyle(headerGlyph).color,
    pinnedColor: getComputedStyle(pinnedGlyph).color,
    localColor: getComputedStyle(localGlyph).color,
    mailColor: getComputedStyle(mailGlyph).color,
    settingsPreviewColor: getComputedStyle(settingsPreview).color,
    settingsRemoteColor: getComputedStyle(settingsRemoteGlyph).color,
  }};
}}
document.documentElement.dataset.colorTheme = 'dark';
const dark = measure();
document.documentElement.dataset.colorTheme = 'light';
const light = measure();
document.body.setAttribute('data-emoji-colors', JSON.stringify({{ dark, light }}));
</script>
</body></html>"""
    probe_file = tmp_path / "emoji_surfaces_probe.html"
    probe_file.write_text(probe_html, encoding="utf-8")
    user_data = tmp_path / "chrome-emoji-surfaces"
    res = subprocess.run(
        [
            CHROME,
            "--headless=new",
            "--use-mock-keychain",
            "--password-store=basic",
            "--no-sandbox",
            "--disable-gpu",
            "--dump-dom",
            f"--user-data-dir={user_data}",
            probe_file.as_uri(),
        ],
        text=True,
        capture_output=True,
        timeout=25,
    )
    assert res.returncode == 0, res.stderr
    import html as _html
    m = re.search(r'data-emoji-colors="([^"]+)"', res.stdout)
    assert m, res.stdout
    colors = json.loads(_html.unescape(m.group(1)))
    for theme in ("dark", "light"):
        row = colors[theme]
        assert row["headerColor"] == "rgb(99, 201, 138)", (theme, row)
        assert row["pinnedColor"] == "rgb(99, 201, 138)", (theme, row)
        assert row["mailColor"] == "rgb(99, 201, 138)", (theme, row)
        assert row["settingsPreviewColor"] == "rgb(232, 127, 154)", (theme, row)
        assert row["settingsRemoteColor"] == "rgb(99, 201, 138)", (theme, row)
        assert row["localColor"] != "rgb(0, 0, 0)", (theme, row)
    assert colors["dark"]["localColor"] == "rgb(242, 182, 90)"
    assert colors["light"]["localColor"] == "rgb(138, 86, 8)"


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_remote_tree_hierarchy_indentation_cross_machine_and_collapse_in_browser(tmp_path):
    # 1. Expanded host-b shows Coordinator (depth 0) -> Child (depth 1) -> Grandchild (depth 2)
    # and CrossChild (parent_agent: Coordinator@host-a) at top level (depth 0).
    doc_open = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&tree_snap=1&click_machine=inst-host-b&measure_tree=1",
            profile_name="remote-tree",
        )
    )
    assert by_attr(doc_open, "data-peer-error") == []
    body = doc_open.find_all(lambda n: n.tag == "body")[0]
    metrics_open = json.loads(body.attrs["data-tree-metrics"])
    assert [(r["name"], r["depth"], r["hasChildAttr"], r["marginLeft"], r["display"]) for r in metrics_open] == [
        ("Coordinator", "0", False, "0px", "grid"),
        ("Child", "1", True, "15px", "grid"),
        ("Grandchild", "2", True, "30px", "grid"),
        ("CrossChild", "0", False, "0px", "grid"),
    ]
    assert metrics_open[0]["foldHidden"] is False and metrics_open[0]["foldExpanded"] == "true"
    assert metrics_open[0]["foldCount"] == ""
    assert metrics_open[1]["foldHidden"] is False and metrics_open[1]["foldExpanded"] == "true"
    assert metrics_open[2]["foldHidden"] is True
    assert metrics_open[3]["foldHidden"] is True

    # 2. Click Coordinator's .roster-fold: collapses Child & Grandchild, shows count "2",
    # marks data-folded-working (Grandchild is working), persists qualified key in oc-peer-roster-folds,
    # and does not open a remote tab.
    doc_folded = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&tree_snap=1&click_fold=Coordinator%40host-b&rerender_after=1&measure_tree=1",
            profile_name="remote-tree",
        )
    )
    body_folded = doc_folded.find_all(lambda n: n.tag == "body")[0]
    assert body_folded.attrs.get("data-fold-opened-tab") == "false"
    assert json.loads(body_folded.attrs.get("data-fold-store") or "[]") == ["Coordinator@host-b"]
    metrics_folded = json.loads(body_folded.attrs["data-tree-metrics"])
    assert [(r["name"], r["foldedOut"], r["display"]) for r in metrics_folded] == [
        ("Coordinator", False, "grid"),
        ("Child", True, "none"),
        ("Grandchild", True, "none"),
        ("CrossChild", False, "grid"),
    ]
    assert metrics_folded[0]["foldExpanded"] == "false"
    assert metrics_folded[0]["foldCount"] == "2"
    assert metrics_folded[0]["foldedWorking"] is True

    # 3. Reloading preserves folded state; clicking Coordinator's .roster-fold again expands both.
    doc_reloaded = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&tree_snap=1&measure_tree=1",
            profile_name="remote-tree",
        )
    )
    metrics_reloaded = json.loads(doc_reloaded.find_all(lambda n: n.tag == "body")[0].attrs["data-tree-metrics"])
    assert [r["foldedOut"] for r in metrics_reloaded] == [False, True, True, False]

    doc_unfolded = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&tree_snap=1&click_fold=Coordinator%40host-b&measure_tree=1",
            profile_name="remote-tree",
        )
    )
    body_unfolded = doc_unfolded.find_all(lambda n: n.tag == "body")[0]
    assert json.loads(body_unfolded.attrs.get("data-fold-store") or "[]") == []
    metrics_unfolded = json.loads(body_unfolded.attrs["data-tree-metrics"])
    assert [(r["name"], r["foldedOut"], r["display"]) for r in metrics_unfolded] == [
        ("Coordinator", False, "grid"),
        ("Child", False, "grid"),
        ("Grandchild", False, "grid"),
        ("CrossChild", False, "grid"),
    ]
    assert metrics_unfolded[0]["foldExpanded"] == "true"
    assert metrics_unfolded[0]["foldCount"] == ""
    assert metrics_unfolded[0]["foldedWorking"] is False


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_remote_pinned_child_remains_visible_when_parent_and_group_folded(tmp_path):
    doc = parse_html(
        dump_dom(
            tmp_path,
            "?peer_preview=1&tree_snap=1&pinned=%5B%22Child%40host-b%22%5D&fold_map=%5B%22Coordinator%40host-b%22%5D&measure_tree=1",
            profile_name="pinned-tree-child",
        )
    )
    assert by_attr(doc, "data-peer-error") == []
    # host-b machine group is folded (default), Coordinator@host-b is folded, yet pinned Child@host-b stays visible at top!
    host_b_group = next(
        g for g in by_attr(doc, "data-peer-machine-group", "1")
        if g.attrs.get("data-peer-machine-id") == "inst-host-b"
    )
    assert host_b_group.attrs.get("data-peer-open") == "0"
    pinned_rows = by_attr(doc, "data-peer-pinned", "1")
    assert [r.attrs.get("data-peer-pin-key") for r in pinned_rows] == ["Child@host-b"]
    assert pinned_rows[0].attrs.get("data-roster-depth") == "0"
    assert "data-roster-child" not in pinned_rows[0].attrs

    # Inside host-b body, Child is deduplicated out; Grandchild's direct parent (Child) is pinned at top so Grandchild renders at depth 0.
    metrics = json.loads(doc.find_all(lambda n: n.tag == "body")[0].attrs["data-tree-metrics"])
    assert [(r["name"], r["depth"], r["foldedOut"]) for r in metrics] == [
        ("Grandchild", "0", False),
        ("Coordinator", "0", False),
        ("CrossChild", "0", False),
    ]


def test_remote_tree_cycle_safety_and_cross_machine_contract():
    data = run_node(
        """
        F.setLiveSnapshot({
          synthetic: false,
          machines: [
            { id: 'inst-local', mail_instance_id: 'inst-local', name: 'local-host', slug: 'local-host', glyph: '\u25C6', tone_token: 'local', isLocal: true, shareable: true },
            { id: 'inst-a', mail_instance_id: 'inst-a', name: 'host-a', slug: 'host-a', glyph: '\u25B2', tone_token: 'peer-a', isLocal: false, shareable: true },
            { id: 'inst-b', mail_instance_id: 'inst-b', name: 'host-b', slug: 'host-b', glyph: '\u25CF', tone_token: 'peer-b', isLocal: false, shareable: true },
          ],
          agents: [
            { mail_instance_id: 'inst-a', agent_id: '1', name: 'CycleOne', parent_agent: 'CycleTwo', isLocal: false, shareable: true, running: true, act_state: 'work' },
            { mail_instance_id: 'inst-a', agent_id: '2', name: 'CycleTwo', parent_agent: 'CycleOne', isLocal: false, shareable: true, running: true, act_state: 'wait' },
            { mail_instance_id: 'inst-a', agent_id: '3', name: 'SelfRef', parent_agent: 'SelfRef@host-a', isLocal: false, shareable: true, running: true, act_state: 'wait' },
            { mail_instance_id: 'inst-b', agent_id: '4', name: 'Orphan', parent_agent: 'MissingParent', isLocal: false, shareable: true, running: true, act_state: 'wait' },
            { mail_instance_id: 'inst-b', agent_id: '5', name: 'CrossHost', parent_agent: 'CycleOne@host-a', isLocal: false, shareable: true, running: true, act_state: 'wait' },
          ],
        });
        const backing = {};
        const store = {
          getItem: k => Object.prototype.hasOwnProperty.call(backing, k) ? backing[k] : null,
          setItem: (k, v) => { backing[k] = String(v); },
        };
        const model = A.buildModel(F, { localAgents: [], storage: store }, { enabled: true, storage: store });
        F.clearLiveSnapshot();

        const hostAGroup = model.machineGroups[0];
        const hostBGroup = model.machineGroups[1];
        const treeA = A.buildGroupTree(hostAGroup.unpinnedAgents, hostAGroup, new Set(), false);
        const treeB = A.buildGroupTree(hostBGroup.unpinnedAgents, hostBGroup, new Set(), false);
        A.setAgentFolded('CycleOne@host-a', true, store);
        const treeAFolded = A.buildGroupTree(hostAGroup.unpinnedAgents, hostAGroup, A.readFoldSet(store), false);

        console.log(JSON.stringify({
          treeA: treeA.map(r => ({ name: r.agent.name, depth: r.depth, count: r.descendantCount })),
          treeAFolded: treeAFolded.map(r => ({ name: r.agent.name, hidden: r.hidden, folded: r.folded, foldedWorking: r.foldedWorking })),
          treeB: treeB.map(r => ({ name: r.agent.name, depth: r.depth })),
          foldKey: A.FOLD_STORAGE_KEY,
          storedFolds: JSON.parse(backing[A.FOLD_STORAGE_KEY]),
        }));
        """
    )
    assert data["treeA"] == [
        {"name": "SelfRef", "depth": 0, "count": 0},
        {"name": "CycleOne", "depth": 0, "count": 1},
        {"name": "CycleTwo", "depth": 1, "count": 0},
    ]
    assert data["treeAFolded"] == [
        {"name": "SelfRef", "hidden": False, "folded": False, "foldedWorking": False},
        {"name": "CycleOne", "hidden": False, "folded": True, "foldedWorking": False},
        {"name": "CycleTwo", "hidden": True, "folded": False, "foldedWorking": False},
    ]
    assert data["treeB"] == [
        {"name": "Orphan", "depth": 0},
        {"name": "CrossHost", "depth": 0},
    ]
    assert data["foldKey"] == "oc-peer-roster-folds"
    assert data["storedFolds"] == ["CycleOne@host-a"]


@pytest.mark.skipif(not CHROME, reason="set ORRERY_CHROME or install chromium")
def test_machine_headers_show_needs_input_and_need_filter_keeps_only_those_rows(tmp_path):
    def groups(doc):
        return {g.attrs.get("data-peer-machine-id"): g for g in by_attr(doc, "data-peer-machine-group")}

    def names(group):
        return [n.text for n in group.find_all(
            lambda n: has_class(n, "cname") and n.parent and "crow1" in (n.parent.attrs.get("class") or ""))]

    doc = parse_html(dump_dom(tmp_path, "?peer_preview=1&need_snap=1"))
    all_groups = groups(doc)
    assert sorted(all_groups) == ["inst-host-a", "inst-host-b", "inst-host-c"]
    header_a = by_attr(all_groups["inst-host-a"], "data-peer-machine-toggle")[0]
    header_b = by_attr(all_groups["inst-host-b"], "data-peer-machine-toggle")[0]
    header_c = by_attr(all_groups["inst-host-c"], "data-peer-machine-toggle")[0]
    assert all_groups["inst-host-a"].attrs["data-peer-need-count"] == "1"
    assert all_groups["inst-host-b"].attrs["data-peer-need-count"] == "1"
    assert all_groups["inst-host-c"].attrs["data-peer-need-count"] == "0"
    assert "1 need you" in header_a.text and "1 need you" in header_b.text
    assert "need you" not in header_c.text

    filtered = groups(parse_html(dump_dom(tmp_path, "?peer_preview=1&need_snap=1&need_only=1")))
    assert sorted(filtered) == ["inst-host-a", "inst-host-b"]
    assert filtered["inst-host-a"].attrs.get("data-peer-open") == "1"
    assert filtered["inst-host-b"].attrs.get("data-peer-open") == "1"
    assert names(filtered["inst-host-a"]) == ["AskA"]
    assert names(filtered["inst-host-b"]) == ["AskB"]

def test_peer_detail_model_from_raw_matches_the_roster_card_model():
    data = run_node(
        """
        const raw = {
          name: 'RemoteWorker', annot: {role: 'Verifier'},
          model: 'deepseek-v4.1-flash', model_id: 'deepseek-v4.1-flash',
          harness_kind: 'dsh', efforts: ['low', 'high'], effort: 'high', effort_live: true,
          ctx_used: 42, ctx_window: 200000, ctx_window_tokens: 200000,
          cwd: '/workspace/remote', parent_state: 'child', parent_agent: 'RemoteLead',
        };
        const roster = A.peerDetailModel(
          {raw, role: raw.annot.role, machineOffline: false, parentAgent: raw.parent_agent},
          null, 'RemoteWorker', raw.model, A.contextPercentFor(raw), []);
        const map = A.peerDetailModelFromRaw(raw);
        const pick = model => ({
          name: model.name, role: model.role, model: model.model,
          tokens: model.tokens, used: model.used, directory: model.directory, cwd: model.cwd,
          permissions: model.permissions, desktopNotify: model.desktopNotify,
          machineOffline: model.machineOffline, hiddenChildren: model.hiddenChildren,
          parent: model.parent || null,
        });
        console.log(JSON.stringify({
          roster: pick(roster), map: pick(map),
          raw: {name: map.raw.name, harness: map.raw.harness_kind,
            efforts: map.raw.efforts, live: map.raw.effort_live},
        }));
        """
    )
    assert data["map"] == data["roster"], data
    assert data["map"]["tokens"] == 200000
    assert data["map"]["used"] == 42
    assert data["map"]["directory"] == "/workspace/remote"
    assert data["map"]["parent"] == "RemoteLead"
    assert data["raw"] == {
        "name": "RemoteWorker",
        "harness": "dsh",
        "efforts": ["low", "high"],
        "live": True,
    }

def test_peer_detail_model_from_raw_uses_the_roster_machine_offline_rule():
    data = run_node(
        """
        const raw = {name: 'RemoteWorker', model: 'm', ctx_used: 40};
        const states = ['connected', 'degraded', 'offline', 'unreachable', 'stale'];
        const out = {};
        for (const state of states) {
          out[state] = A.peerDetailModelFromRaw(raw, {machine: {connection: {state}}}).machineOffline;
        }
        out.status = A.peerDetailModelFromRaw(raw,
          {machine: {status: 'offline', connection: {state: 'connected'}}}).machineOffline;
        console.log(JSON.stringify(out));
        """
    )
    assert data == {
        "connected": False,
        "degraded": False,
        "offline": True,
        "unreachable": True,
        "stale": True,
        "status": True,
    }


def test_remote_dsh_overflow_is_not_a_legacy_token_count():
    assert run_node("""
      const row = {name:'Peer', program:'dsh', ctx_window:'33K', ctx_used:136};
      const pct = patch => A.contextPercentFor({...row, ...patch});
      console.log(JSON.stringify([A.peerDetailModelFromRaw(row).used, pct({ctx_window:33000}),
        pct({ctx_window:200000,ctx_used:42000}), pct({program:'claude'}), pct({ctx_window:null}),
        pct({ctx_used:44000}), pct({ctx_used:999}), pct({ctx_used:0})]));
    """) == [136, 0, 21, None, None, None, 999, 0]
