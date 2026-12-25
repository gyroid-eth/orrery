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
function refreshAgentActionDisplay(){}
function renderRoster(){currentAgents=liveRosterAgents;}
function noteLapsedExits(){}
function finishAgentExits(){}
const modelSwitch={observe(){}};
function maybeFinishPermissionRestart(){}
let answer=null;
async function fetch(){
  return {ok:true,headers:{get(){return null;}},async json(){return JSON.parse(JSON.stringify(answer));}};
}
"""


def _functions(html: str) -> str:
    parts = []
    for name in ("normalizeSearchText", "isBulkExitEligibleAgent", "rosterAnswerIncomplete",
                 "reconcileIncompleteRoster", "observeSharedSessionActions", "pendingAgentAction",
                 "beginAgentExit", "clearAgentExit"):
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


def test_shared_exit_between_polls_only_marks_the_matching_launch():
    row = {**ORIGINAL, "session_action_revision": "a"*64}
    outcome = {"result": "sent", "session_action_revision": "a"*64}
    sent = {"agents": [row], "session_actions": {"outcomes": {"FixtureBot": outcome}}}
    out = run(f"""
      {_poll(sent)}
      out.exiting=pendingAgentExits.get('FixtureBot')?.accepted;
      {_poll({"agents": [row]})}
      out.expired=pendingAgentExits.size;
      {_poll({**sent, "agents": [{**row, "session_action_revision": "b"*64}]})}
      out.reused=pendingAgentExits.size;
    """)
    assert out == {"exiting": True, "expired": 0, "reused": 0}


@pytest.mark.parametrize("known", [True, False], ids=["seen-before", "opened-during-the-switch"])
def test_an_agent_that_changes_its_model_stays_but_is_no_target(known):
    switching = {"name": "FixtureBot", "category": "agent", "running": None, "retired": False, "switching": True}
    first = _poll({"agents": [ORIGINAL]}) if known else ""
    out = run(f"""
{first}
{_poll({"agents": [switching]})}
out.during=liveRosterAgents.map(a=>[a.name,isBulkSelectableAgent(a)]);
{_poll({"agents": []})}
out.failed=liveRosterAgents.length;
{_poll({"agents": [OBSERVED_AGAIN]})}
out.after=liveRosterAgents.map(a=>isBulkSelectableAgent(a));
""")
    assert out == {"during": [["FixtureBot", False]], "failed": 0, "after": [True]}
