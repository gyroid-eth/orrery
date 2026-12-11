"""A row kept on screen without a current observation is display only (#478).

#466 keeps the last observed roster row when an answer does not observe the
agent (`running: null`), is truncated, or omits rows while a spawn launches.
That row is the previous observation, not a current one: it must stay on the
rail, but it must not make the agent selectable for a bulk Exit or Reboot,
and it must not count as the restarted session being back. The next pass that
actually observes the agent makes it selectable again.

The real cockpit functions run in Node with small stubs; no browser, daemon,
tmux server or real agent is involved.

Run from bridge/: ``python -m pytest tests/test_roster_unobserved_rows.py``.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

COCKPIT = Path(__file__).resolve().parents[1] / "cockpit.html"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

ORIGINAL = {"name": "FixtureBot", "category": "agent", "running": True,
            "state": "running", "created": 1, "task": "Fixture work"}
UNOBSERVED = {"name": "FixtureBot", "category": "unknown", "running": None,
              "observation": {"state": "unknown", "reason": "unobserved"}}
OBSERVED_AGAIN = {**ORIGINAL, "created": 2}

STUBS = r"""
let rosterAnnotationEpoch=0;
const permissionRestarts=new Map(),pendingAgentExits=new Map();
let liveRosterAgents=[],liveRetiredNames=new Set(),currentAgents=[];
let spawnLaunching=false,spawnLaunchName='';
const lineageParent=new Map(),availableSessions=new Set(),pinnedAgents=new Set();
const bulkSelectedPeers=new Map();
let rosterGrouping='',needOnly=false,rosterSelectMode=false;
const rosterFilter={value:''},window={};
const document={dispatchEvent(){}};
class CustomEvent{constructor(type,init){this.type=type;this.detail=init&&init.detail;}}
const rosterTag={hidden:true,textContent:''},agentDot={className:''};
let lastAgentsRawText='',lastAgentsStateSig='',peerSnapshotRev=0;
function noteBackendBoot(){}
function noteStartupAgentsReady(){}
function pruneRetiredPins(answer){return new Set(answer.retired||[]);}
function prepareRosterRow(agent){return agent;}
function observeSharedSessionActions(){}
function renderRoster(){currentAgents=liveRosterAgents;}
function finishAgentExits(){}
function clearAgentExit(){}
function maybeFinishPermissionRestart(){}
let lastAgentsETag='';
let answer=null;
async function fetch(){
  return {ok:true,headers:{get(){return null;}},async json(){return JSON.parse(JSON.stringify(answer));}};
}
"""


def _functions(html: str) -> str:
    parts = []
    for name in ("normalizeSearchText", "isBulkExitEligibleAgent", "rosterAnswerIncomplete",
                 "reconcileIncompleteRoster"):
        match = re.search(r"^function " + name + r"\(.*?^}", html, re.M | re.S)
        assert match, f"missing {name} in cockpit.html"
        parts.append(match.group(0))
    # The bulk predicates sit together, from the first isBulkSelectable* through
    # isBulkAgentRunning.
    match = re.search(r"^function isBulkSelectable.*?^function isBulkAgentRunning\(.*?^}", html, re.M | re.S)
    assert match, "missing the bulk predicates in cockpit.html"
    parts.append(match.group(0))
    match = re.search(r"^async function pollAgents\(.*?^}", html, re.M | re.S)
    assert match, "missing pollAgents in cockpit.html"
    parts.append(match.group(0))
    return "\n".join(parts)


def run(body: str) -> dict:
    html = COCKPIT.read_text(encoding="utf-8")
    script = "\n".join([STUBS, _functions(html), "(async()=>{const out={};", body,
                        "console.log(JSON.stringify(out));})().catch(e=>{console.error(e);process.exit(1);});"])
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _poll(answer: dict) -> str:
    return f"answer={json.dumps(answer)};await pollAgents();"


def test_live_roster_304_preserves_the_ui_and_reapplies_data_on_a_local_change():
    out = run(f"""
      const asked=[],boots=[];
      let renders=0,ready=0,status=200;
      const tag='W/"fixture"';
      const raw=JSON.stringify({{agents:[{json.dumps(ORIGINAL)}]}});
      noteBackendBoot=id=>boots.push(id);
      noteStartupAgentsReady=()=>ready++;
      renderRoster=()=>{{renders++;currentAgents=liveRosterAgents;}};
      fetch=async(url,options)=>{{
        asked.push([url,options.headers?.['X-Orrery-Live-ETag']||null,
          options.headers?.['If-None-Match']||null]);
        return {{ok:status===200,status,headers:{{get:key=>key==='ETag'?tag:'boot-a'}},
          async text(){{if(status===304)throw Error('304 has no body');return raw;}},
          async json(){{if(status===304)throw Error('304 has no body');return {{error:'busy'}};}}}};
      }};
      await pollAgents();
      status=304;
      await pollAgents();
      out.stable={{renders,ready,names:currentAgents.map(row=>row.name),dot:agentDot.className}};
      needOnly=true;
      await pollAgents();
      out.localChange={{renders,ready,names:currentAgents.map(row=>row.name)}};
      status=503;
      await pollAgents();
      out.failure={{tag:rosterTag.textContent,names:currentAgents.map(row=>row.name)}};
      status=200;
      await pollAgents();
      out.asked=asked;
      out.boots=boots;
    """)
    assert out == {
        "stable": {"renders": 1, "ready": 2, "names": ["FixtureBot"], "dot": "dot open"},
        "localChange": {"renders": 2, "ready": 3, "names": ["FixtureBot"]},
        "failure": {"tag": "dashboard slow", "names": ["FixtureBot"]},
        "asked": [
            ["/telemetry/agents?scope=live", "1", validator]
            for validator in (None, 'W/"fixture"', 'W/"fixture"', 'W/"fixture"', None)
        ],
        "boots": ["boot-a"] * 5,
    }


CARRIED = {
    "unobserved": {"agents": [UNOBSERVED]},
    "truncated": {"agents": [], "observation_truncated": True},
    "launching": {"agents": []},
}


@pytest.mark.parametrize("case", list(CARRIED))
def test_a_carried_row_stays_on_screen_but_is_not_a_bulk_target(case):
    launching = "spawnLaunching=true;spawnLaunchName='ChildFixture';" if case == "launching" else ""
    out = run(f"""
      liveRosterAgents=[{json.dumps(ORIGINAL)}];{launching}
      {_poll(CARRIED[case])}
      const row=liveRosterAgents.find(agent=>agent.name==='FixtureBot');
      out.shown=Boolean(row);out.running=row&&row.running;out.task=row&&row.task;
      out.selectable=isBulkSelectableAgent(row);
      spawnLaunching=false;
      {_poll({"agents": [OBSERVED_AGAIN]})}
      out.selectableAgain=isBulkSelectableAgent(liveRosterAgents.find(agent=>agent.name==='FixtureBot'));
    """)
    # Display keeps the last observation; the bulk actions wait for a new one.
    assert out == {"shown": True, "running": True, "task": "Fixture work",
                   "selectable": False, "selectableAgain": True}


@pytest.mark.parametrize("case", list(CARRIED))
def test_a_carried_row_does_not_finish_a_restart(case):
    launching = "spawnLaunching=true;spawnLaunchName='ChildFixture';" if case == "launching" else ""
    out = run(f"""
      liveRosterAgents=[{json.dumps(ORIGINAL)}];{launching}
      const restart={{accepted:true}};permissionRestarts.set('FixtureBot',restart);
      {_poll(CARRIED[case])}
      out.readyWhileCarried=restart.rosterReady;
      spawnLaunching=false;
      {_poll({"agents": [OBSERVED_AGAIN]})}
      out.readyWhenObserved=restart.rosterReady;
    """)
    assert out == {"readyWhileCarried": False, "readyWhenObserved": True}


def test_a_reused_name_seen_unobserved_is_not_taken_for_the_old_session():
    # A new session under the same name is reported before it is observed:
    # the old row may stay on screen, but neither bulk nor restart uses it.
    out = run(f"""
      liveRosterAgents=[{json.dumps(ORIGINAL)}];
      const restart={{accepted:true}};permissionRestarts.set('FixtureBot',restart);
      {_poll({"agents": [{**UNOBSERVED, "created": 2}]})}
      const row=liveRosterAgents.find(agent=>agent.name==='FixtureBot');
      out.created=row&&row.created;out.selectable=isBulkSelectableAgent(row);
      out.ready=restart.rosterReady;
    """)
    assert out == {"created": 1, "selectable": False, "ready": False}


@pytest.mark.parametrize("answer", [
    {"agents": [{**UNOBSERVED, "category": "retired"}]},
    {"agents": [], "observation_truncated": True, "retired": ["FixtureBot"]},
], ids=["retired row", "retired name in a truncated answer"])
def test_a_retired_agent_is_not_carried(answer):
    out = run(f"""
      liveRosterAgents=[{json.dumps(ORIGINAL)}];
      {_poll(answer)}
      out.names=liveRosterAgents.map(agent=>agent.name);
    """)
    assert out == {"names": []}
