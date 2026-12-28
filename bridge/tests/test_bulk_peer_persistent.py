"""Persistent peers can receive messages but never bulk Exit or Reboot.

Extracts the real bulk-selection functions from ``bridge/cockpit.html`` and
runs them in Node against rows produced by ``peer_fixture.js`` and
``peer_agents.js``. No browser, daemon, tmux server, or live agent is used.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1]
COCKPIT = BRIDGE / "cockpit.html"
FIXTURE = BRIDGE / "peer_fixture.js"
AGENTS = BRIDGE / "peer_agents.js"
NODE = shutil.which("node")


def _extract_function(html: str, name: str) -> str:
    match = re.search(r"^function " + re.escape(name) + r"\(.*?^}", html, re.M | re.S)
    if not match:
        raise AssertionError(f"missing {name} in cockpit.html")
    return match.group(0)


def _extract_cockpit_functions() -> str:
    html = COCKPIT.read_text(encoding="utf-8")
    names = [
        "isBulkSelectableKind",
        "isBulkSelectableAgent",
        "isBulkAgentRunning",
        "isBulkSelectablePeer",
        "isBulkPeerExitEligible",
        "remoteNeedsYouCount",
        "remoteAgentNeedsYou",
        "paintBulkPeerState",
        "bulkMessagePlan",
        "toggleBulkPeer",
        "reconcileBulkSelection",
        "syncPeerAgentsRoster",
        "peerRosterAgent",
    ]
    return "\n".join(_extract_function(html, name) for name in names)


STUBS = r"""
let rosterSelectMode=true,bulkActionBusy=null,bulkActionArmed=null;
let soloSession='',rosterGrouping='machine',peerAgentsRenderer=null;
const currentAgents=[];
let notice='';
function showToast(text){notice=text;}
const bulkSelectedAgents=new Set();
const bulkSelectedPeers=new Map();
let armedCleared=0,bulkUiUpdates=0,syncedCalls=0;
function normalizeSearchText(v){return String(v||'').trim().toLowerCase();}
function isBulkExitEligibleAgent(a){return Boolean(a&&a.running===true);}
function currentAgentNamed(name){return currentAgents.find(a=>a&&a.name===name)||null;}
function recipientRefusal(){return null;}
function clearBulkActionArm(){armedCleared++;bulkActionArmed=null;}
function updateRosterBulkUI(){bulkUiUpdates++;}
function refreshBulkTileStates(){}
function syncPeerPreviewAttr(){}
function syncLocalMachineColorVars(){}
function refreshOpenRemoteTabsFromSnapshot(){}
function renderPeerRoster(){}
function paintPinnedBoundary(){}
function syncRemoteRosterSelection(){}
const rosterEditor={reposition(){}};
function peekPeerSnapshot(fixture=window.OrreryPeerFixture){
  return fixture&&typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot()||null:null;
}
function makeEl(){
  const classes=new Set(),attrs=Object.create(null);
  return {
    classes,attrs,
    classList:{
      toggle(name,force){const on=force===undefined?!classes.has(name):Boolean(force);if(on)classes.add(name);else classes.delete(name);return on;},
      contains(name){return classes.has(name);},
    },
    setAttribute(k,v){attrs[k]=String(v);},
    removeAttribute(k){delete attrs[k];},
  };
}
"""


def _run_node(body: str) -> dict:
    if not NODE:
        raise unittest.SkipTest("node is not installed")
    preamble = (
        f"const F=require({json.dumps(str(FIXTURE))});\n"
        f"const A=require({json.dumps(str(AGENTS))});\n"
        "globalThis.localStorage={_d:{},getItem(k){return this._d[k]??null;},setItem(k,v){this._d[k]=String(v);},removeItem(k){delete this._d[k];}};\n"
        "globalThis.CustomEvent=function(type,init){this.type=type;this.detail=init&&init.detail;};\n"
        "globalThis.document={dispatchEvent(){},getElementById(){return null;}};\n"
        "globalThis.window={OrreryPeerFixture:F};\n"
    )
    script = "\n".join([
        preamble,
        STUBS,
        _extract_cockpit_functions(),
        "(function(){const out={};",
        body,
        "console.log(JSON.stringify(out));})();",
    ])
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    if res.returncode != 0:
        raise AssertionError(f"node failed ({res.returncode}):\n{res.stderr}")
    return json.loads(res.stdout)


SNAPSHOT_BASE = {
    "configured": True,
    "machines": [
        {
            "id": "inst-alpha",
            "mail_instance_id": "inst-alpha",
            "name": "node-alpha",
            "slug": "node-alpha",
            "glyph": "◆",
            "glyph_id": "diamond",
            "pattern_id": "solid",
            "tone_token": "local",
            "isLocal": True,
            "shareable": True,
        },
        {
            "id": "inst-beta",
            "mail_instance_id": "inst-beta",
            "name": "node-beta",
            "slug": "node-beta",
            "glyph": "▲",
            "glyph_id": "triangle",
            "pattern_id": "dashed",
            "tone_token": "peer-a",
            "isLocal": False,
            "shareable": True,
        },
    ],
    "agents": [
        {
            "mail_instance_id": "inst-alpha",
            "agent_id": "1",
            "name": "AlphaLocal",
            "isLocal": True,
            "shareable": True,
            "running": True,
            "category": "agent",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "2",
            "name": "BetaPersistent",
            "isLocal": False,
            "shareable": True,
            "running": True,
            "category": "agent",
            "lifecycle": "persistent",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "3",
            "name": "BetaWorker",
            "isLocal": False,
            "shareable": True,
            "running": True,
            "category": "agent",
            "lifecycle": "ephemeral",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "4",
            "name": "BetaLegacy",
            "isLocal": False,
            "shareable": True,
            "running": True,
            "category": "agent",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "5",
            "name": "BetaRetired",
            "isLocal": False,
            "shareable": True,
            "running": False,
            "retired": True,
            "category": "retired",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "6",
            "name": "BetaWarmup",
            "isLocal": False,
            "shareable": True,
            "running": True,
            "category": "warmup",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "7",
            "name": "BetaNullLifecycle",
            "isLocal": False,
            "shareable": True,
            "running": True,
            "category": "agent",
            "lifecycle": None,
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "8",
            "name": "BetaEmptyLifecycle",
            "isLocal": False,
            "shareable": True,
            "running": True,
            "category": "agent",
            "lifecycle": "",
        },
        {
            "mail_instance_id": "inst-beta",
            "agent_id": "9",
            "name": "BetaOffline",
            "isLocal": False,
            "shareable": True,
            "running": False,
            "category": "agent",
        },
    ],
}


@unittest.skipIf(NODE is None, "node is not installed")
class BulkPeerPersistentTest(unittest.TestCase):
    def test_busy_counts_do_not_enable_bulk_exit_or_reboot(self):
        out = _run_node(f"""
          const snapshot={json.dumps(SNAPSHOT_BASE)};
          globalThis.currentCrewPeerSnapshot=()=>snapshot;
          const machine=snapshot.machines[1];
          machine.connection={{state:'connected',directory_stale:true,last_counts:{{working:1,waiting:2,need:1}}}};
          snapshot.agents=snapshot.agents.filter(a=>['BetaWorker','BetaLegacy','BetaNullLifecycle'].includes(a.name));
          for(const a of snapshot.agents)Object.assign(a,{{directory_stale:true,running:false,act_state:'unknown'}});
          F.setLiveSnapshot(snapshot);
          const model=A.buildModel(F,{{localAgents:[]}},{{enabled:true}});
          const group=model.machineGroups[0];
          out.header=[group.workingCount,group.needCount];
          out.rows=model.remoteAgents.map(a=>[A.presenceInfo(a.raw).key,isBulkPeerExitEligible(a),isBulkPeerExitEligible(a.raw)]);
          out.total=remoteNeedsYouCount();
        """)
        self.assertEqual(out["rows"], [["offline", False, False]] * 3)
        self.assertEqual(out["header"], [1, 1])
        self.assertEqual(out["total"], 1)

    def test_persistent_peer_message_only_in_both_row_and_snapshot_shapes(self):
        out = _run_node(f"""
          F.setEnabled(true);
          F.setLiveSnapshot({json.dumps(SNAPSHOT_BASE)});
          const model=A.buildModel(F,{{localAgents:[{{name:'AlphaLocal',running:true,category:'agent'}}]}},{{enabled:true}});
          const byName=Object.fromEntries(model.remoteAgents.map(a=>[a.name,a]));
          const entry=byName.BetaPersistent;
          const snap=peerRosterAgent(entry.partyKey);
          const wrapper={{name:'BetaWrapper',isLocal:false,shareable:true,partyKey:'v1:inst-beta:99',lifecycle:'persistent',raw:{{name:'BetaWrapper',isLocal:false,shareable:true,running:true}}}};
          const rowEl=makeEl();
          paintBulkPeerState(rowEl,entry);
          const snapEl=makeEl();
          paintBulkPeerState(snapEl,snap);
          out.entryHasTopLifecycle=Object.prototype.hasOwnProperty.call(entry,'lifecycle');
          out.entryRawLifecycle=entry.raw&&entry.raw.lifecycle;
          out.entrySelectable=isBulkSelectablePeer(entry);
          out.entryExitEligible=isBulkPeerExitEligible(entry);
          out.snapLifecycle=snap&&snap.lifecycle;
          out.snapSelectable=isBulkSelectablePeer(snap);
          out.snapExitEligible=isBulkPeerExitEligible(snap);
          out.wrapperSelectable=isBulkSelectablePeer(wrapper);
          out.rowIneligible=rowEl.classList.contains('bulk-ineligible');
          out.rowDisabled=rowEl.attrs['aria-disabled'];
          out.snapIneligible=snapEl.classList.contains('bulk-ineligible');
          out.snapDisabled=snapEl.attrs['aria-disabled'];
        """)
        self.assertFalse(out["entryHasTopLifecycle"])
        self.assertEqual(out["entryRawLifecycle"], "persistent")
        self.assertEqual(out["snapLifecycle"], "persistent")
        self.assertTrue(out["entrySelectable"])
        self.assertFalse(out["entryExitEligible"])
        self.assertTrue(out["snapSelectable"])
        self.assertFalse(out["snapExitEligible"])
        self.assertTrue(out["wrapperSelectable"])
        self.assertFalse(out["rowIneligible"])
        self.assertEqual(out["rowDisabled"], "false")
        self.assertFalse(out["snapIneligible"])
        self.assertEqual(out["snapDisabled"], "false")

    def test_toggle_and_message_plan_include_persistent_but_exit_does_not(self):
        out = _run_node(f"""
          F.setEnabled(true);
          F.setLiveSnapshot({json.dumps(SNAPSHOT_BASE)});
          const model=A.buildModel(F,{{localAgents:[{{name:'AlphaLocal',running:true,category:'agent'}}]}},{{enabled:true}});
          const byName=Object.fromEntries(model.remoteAgents.map(a=>[a.name,a]));
          const ev={{preventDefault(){{}},stopPropagation(){{}}}};
          out.togglePersistent=toggleBulkPeer(byName.BetaPersistent,ev);
          out.toggleWorker=toggleBulkPeer(byName.BetaWorker,ev);
          out.toggleLegacy=toggleBulkPeer(byName.BetaLegacy,ev);
          out.toggleNull=toggleBulkPeer(byName.BetaNullLifecycle,ev);
          out.toggleEmpty=toggleBulkPeer(byName.BetaEmptyLifecycle,ev);
          out.toggleOffline=toggleBulkPeer(byName.BetaOffline,ev);
          out.toggleRetired=toggleBulkPeer(byName.BetaRetired,ev);
          out.toggleWarmup=toggleBulkPeer(byName.BetaWarmup,ev);
          out.selectedNames=[...bulkSelectedPeers.values()].map(a=>a.name).sort();
          out.messageRecipients=bulkMessagePlan().recipients.map(a=>a.name).sort();
          out.exitEligibleNames=[...bulkSelectedPeers.values()].filter(isBulkPeerExitEligible).map(a=>a.name).sort();
          out.localPersistentSelectable=isBulkSelectableAgent({{name:'LocalBot',category:'agent',running:true,lifecycle:'persistent'}});
          out.localWorkerSelectable=isBulkSelectableAgent({{name:'LocalWork',category:'agent',running:true}});
        """)
        self.assertTrue(out["togglePersistent"])
        self.assertTrue(out["toggleRetired"])
        self.assertTrue(out["toggleWarmup"])
        expected_selected = [
            "BetaEmptyLifecycle",
            "BetaLegacy",
            "BetaNullLifecycle",
            "BetaOffline",
            "BetaPersistent",
            "BetaWorker",
        ]
        expected_exit = [
            "BetaEmptyLifecycle",
            "BetaLegacy",
            "BetaNullLifecycle",
            "BetaWorker",
        ]
        self.assertEqual(out["selectedNames"], expected_selected)
        self.assertEqual(out["messageRecipients"], expected_selected)
        self.assertEqual(out["exitEligibleNames"], expected_exit)
        self.assertTrue(out["localPersistentSelectable"])
        self.assertTrue(out["localWorkerSelectable"])

    def test_terminal_less_peer_cannot_enter_message_plan(self):
        out = _run_node(f"""
          F.setEnabled(true);
          const snapshot={json.dumps(SNAPSHOT_BASE)};
          const bot=snapshot.agents.find(a=>a.name==='BetaPersistent');
          bot.terminal=false;
          bot.interaction='headless';
          F.setLiveSnapshot(snapshot);
          const model=A.buildModel(F,{{localAgents:[]}},{{enabled:true}});
          const peer=model.remoteAgents.find(a=>a.name===bot.name);
          toggleBulkPeer(peer);
          out.notice=notice;
          out.selected=bulkMessagePlan().recipients.length;
          out.selectable=isBulkSelectablePeer(peerRosterAgent(peer.partyKey));
        """)
        self.assertEqual(out["notice"], "This agent has no terminal input")
        self.assertEqual(out["selected"], 0)
        self.assertFalse(out["selectable"])

    def test_refresh_keeps_recipient_but_disallows_exit_when_peer_becomes_persistent(self):
        out = _run_node(f"""
          F.setEnabled(true);
          const initial={json.dumps(SNAPSHOT_BASE)};
          F.setLiveSnapshot(initial);
          const model=A.buildModel(F,{{localAgents:[{{name:'AlphaLocal',running:true,category:'agent'}}]}},{{enabled:true}});
          const byName=Object.fromEntries(model.remoteAgents.map(a=>[a.name,a]));
          toggleBulkPeer(byName.BetaLegacy);
          toggleBulkPeer(byName.BetaWorker);
          out.beforeSync=[...bulkSelectedPeers.values()].map(a=>a.name).sort();

          const updatedSync=JSON.parse(JSON.stringify(initial));
          updatedSync.agents.find(a=>a.name==='BetaLegacy').lifecycle='persistent';
          F.setLiveSnapshot(updatedSync);
          bulkUiUpdates=0;
          syncPeerAgentsRoster();
          out.afterSync=[...bulkSelectedPeers.values()].map(a=>a.name).sort();
          out.afterSyncRecipients=bulkMessagePlan().recipients.map(a=>a.name).sort();
          out.syncUpdatedUi=bulkUiUpdates>0;

          out.afterSyncExits=[...bulkSelectedPeers.values()].filter(isBulkPeerExitEligible).map(a=>a.name);
          const updatedReconcile=JSON.parse(JSON.stringify(updatedSync));
          updatedReconcile.agents.find(a=>a.name==='BetaWorker').lifecycle='persistent';
          F.setLiveSnapshot(updatedReconcile);
          reconcileBulkSelection([]);
          out.afterReconcile=[...bulkSelectedPeers.values()].map(a=>a.name).sort();
          out.afterReconcileRecipients=bulkMessagePlan().recipients.map(a=>a.name).sort();
          out.afterReconcileExits=[...bulkSelectedPeers.values()].filter(isBulkPeerExitEligible).map(a=>a.name);
        """)
        self.assertEqual(out["beforeSync"], ["BetaLegacy", "BetaWorker"])
        for key in ("afterSync", "afterSyncRecipients", "afterReconcile", "afterReconcileRecipients"):
            self.assertEqual(out[key], out["beforeSync"])
        self.assertTrue(out["syncUpdatedUi"])
        self.assertEqual(out["afterSyncExits"], ["BetaWorker"])
        self.assertEqual(out["afterReconcileExits"], [])


if __name__ == "__main__":
    unittest.main()
