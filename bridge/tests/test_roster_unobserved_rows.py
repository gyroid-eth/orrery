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
let lineageParent=new Map(),lineageRevision=0;
const availableSessions=new Set(),pinnedAgents=new Set();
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


def run(body: str, *, setup="", functions=()) -> dict:
    html = COCKPIT.read_text(encoding="utf-8")
    extra = []
    for name in functions:
        match = re.search(r"^(?:async )?function " + name + r"\(.*?^}", html, re.M | re.S)
        assert match, f"missing {name} in cockpit.html"
        extra.append(match.group(0))
    script = "\n".join([STUBS, setup, _functions(html), *extra, "(async()=>{const out={};", body,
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


@pytest.mark.parametrize("observation", ["missing", "304-only", "active", "completed"])
def test_shared_restart_deadline_runs_without_a_new_roster(observation):
    out = run(f"""
      const observation={json.dumps(observation)};
      let tag='W/"initial"',progress;
      const statuses=[];
      fetch=async(_url,options)=>{{
        const unchanged=options.headers['If-None-Match']===tag;
        const status=unchanged?304:200;
        statuses.push(status);
        return {{ok:!unchanged,status,headers:{{get:key=>key==='ETag'?tag:null}},
          async text(){{
            if(unchanged)throw Error('304 has no body');
            const row={{...{json.dumps(ORIGINAL)},ctx_used:now>=45000&&observation!=='304-only'?21:20}};
            return JSON.stringify({{agents:[row],session_actions:progress}});
          }}}};
      }};
      await pollAgents();
      advance(1000);
      beginSharedPermissionRestart('FixtureBot','operation-1');
      advance(45000);
      if(observation!=='304-only')tag='W/"observed"';
      await pollAgents();
      advance(238000);
      if(observation==='active'){{
        progress={{active:{{FixtureBot:'restarting'}}}};
        tag='W/"active"';
      }}
      if(observation==='completed')
        finishSharedPermissionRestart('FixtureBot','operation-1','restarted');
      await pollAgents();
      out.before=pendingAgentAction('FixtureBot');
      advance(303000);
      out.after=pendingAgentAction('FixtureBot');
      out.failed=failed;
      out.reconnected=reconnected;
      out.statuses=statuses;
    """, setup=r"""
      const sessionGroups=new Map(),permissionRefusals=new Map();
      const permissionRefusalKey=agent=>agent.name;
      const currentAgentNamed=name=>currentAgents.find(agent=>agent.name===name);
      function refreshAgentActionDisplay(){}
      let failed=0,reconnected=0,now=0;
      globalThis.performance={now:()=>now};
      const timeouts=new Map();
      let nextTimeout=0;
      globalThis.setTimeout=(fn,delay)=>{
        const id=++nextTimeout;
        timeouts.set(id,{fn,due:now+delay});
        return id;
      };
      globalThis.clearTimeout=id=>timeouts.delete(id);
      function advance(at){
        now=at;
        for(const [id,{fn,due}] of timeouts){
          if(due>now)continue;
          timeouts.delete(id);
          fn();
        }
      }
      function finishPermissionRestart(name,options){
        clearTimeout(permissionRestarts.get(name)?.timer);
        permissionRestarts.delete(name);
        if(options?.failed)failed++;
      }
      function reconnectPermissionRestartTab(){reconnected++;}
    """, functions=("pendingAgentAction", "beginSharedPermissionRestart",
                    "finishSharedPermissionRestart", "observeSharedSessionActions"))
    expires = observation in {"missing", "304-only"}
    assert out == {
        "before": "Restarting",
        "after": "" if expires else "Restarting",
        "failed": int(expires),
        "reconnected": int(observation == "completed"),
        "statuses": [200, 304 if observation == "304-only" else 200,
                     200 if observation == "active" else 304],
    }



def test_roster_304_reorders_a_child_when_the_graph_changes_its_parent():
    out = run("""
      const snapshot=()=>({
        rows:items.map(item=>item.name),
        childHidden:tiles.get('Child').classList.contains('folded-out'),
        oldFoldHidden:tiles.get('ParentA').button.hidden,
      });
      await pollGraph();
      await pollAgents();
      out.before=snapshot();
      graphParent='ParentB';
      await pollGraph();
      await pollAgents();
      out.after=snapshot();
      // Poll the same spawn map again; the cached roster should need no repaint.
      await pollGraph();
      await pollAgents();
      out.parent=lineageParent.get('Child');
      out.statuses=statuses;
      out.renders=renders;
    """, setup=r"""
      const rows=['ParentA','ParentB','Child'].map(name=>({name,running:true,category:'agent'}));
      const networkOverlay={classList:{contains:()=>false}};
      let graphParent='ParentA';
      document.hidden=false;
      const statuses=[],tag='W/"roster"';
      fetch=async(url,options)=>{
        if(url==='/telemetry/graph?all=1&spawn_only=1')
          return {ok:true,status:200,json:async()=>({spawn:[{source:graphParent,target:'Child'}]})};
        const unchanged=options.headers['If-None-Match']===tag;
        statuses.push(unchanged?304:200);
        return {ok:!unchanged,status:unchanged?304:200,headers:{get:k=>k==='ETag'?tag:null},
          async text(){
            if(unchanged)throw Error('304 has no body');
            return JSON.stringify({agents:rows});
          }};
      };

      const tiles=new Map(),foldedAgents=new Set(['ParentA']);
      let items=[],rosterRows=[],rosterRowsByName=new Map(),renders=0;
      const rosterPast=null,detailAnchor=null,rosterEditor={reposition(){}};
      const railPositions=()=>null,paintPinnedBoundary=()=>{},hideAgentDetail=()=>{};
      const activityOf=()=>0,agentNeedsYou=()=>false,renderPeerRoster=()=>null;
      const setAttr=(node,key,value)=>node.attrs.set(key,String(value));
      const setHidden=(node,value)=>node.hidden=Boolean(value);
      const setTitle=(node,value)=>node.title=value;
      const setText=(node,value)=>node.textContent=String(value);
      const setBox=()=>{};
      function tile(name){
        const classes=new Set(['agent']),attrs=new Map(),count={};
        const button={attrs:new Map(),querySelector:()=>count,removeAttribute(key){this.attrs.delete(key);}};
        return {name,button,attrs,get dataset(){return {rosterDepth:attrs.get('data-roster-depth')};},
          querySelector:()=>button,
          toggleAttribute(key,value){if(value)attrs.set(key,'');else attrs.delete(key);},
          hasAttribute:key=>attrs.has(key),
          classList:{contains:key=>classes.has(key),toggle(key,value){if(value)classes.add(key);else classes.delete(key);}},
          get nextElementSibling(){return items[items.indexOf(this)+1]||null;},
        };
      }
      const rosterEl={querySelectorAll:()=>items,contains:()=>false,
        get firstElementChild(){return items[0]||null;},
        insertBefore(el,next){
          items=items.filter(item=>item!==el);
          items.splice(next?items.indexOf(next):items.length,0,el);
        },
      };
      rosterGrouping='team';
      renderRoster=()=>{
        renders++;
        currentAgents=liveRosterAgents;
        for(const row of currentAgents){
          if(!tiles.has(row.name)){
            const el=tile(row.name);
            tiles.set(row.name,el);
            items.push(el);
          }
        }
        reorderRoster(currentAgents);
      };
    """, functions=("pollGraph", "rosterParent", "rosterOrder", "paintRosterFold", "reorderRoster"))
    assert out == {
        "before": {"rows": ["ParentA", "Child", "ParentB"], "childHidden": True, "oldFoldHidden": False},
        "after": {"rows": ["ParentA", "ParentB", "Child"], "childHidden": False, "oldFoldHidden": True},
        "parent": "ParentB",
        "statuses": [200, 304, 304],
        "renders": 2,
    }


def test_roster_activity_label_uses_telemetry_time_units():
    out = run("""
      const ts=1700000000;
      out.labels=[-1,0,59,60,3599,3600,86399,86400].map(seconds=>
        rosterActivityLabel(ts,(ts+seconds)*1000));
      out.missing=[undefined,null,0].map(value=>rosterActivityLabel(value,ts*1000));
    """, functions=("relTime", "rosterActivityLabel"))
    assert out["labels"] == [
        "0s ago", "0s ago", "59s ago", "1m ago", "59m ago", "1h ago", "23h ago", "1d ago",
    ]
    assert out["missing"] == ["—", "—", "—"]


def test_roster_clock_expires_a_fold_and_updates_its_tooltip_after_a_304():
    out = run("""
      const parent={name:'Parent',running:true,category:'agent',act_state:'idle',
        last_active:activityStart/1000};
      const child={...parent,name:'Child',parent_agent:'Parent'};
      let requests=0;
      fetch=async(_url,options)=>{
        requests++;
        const tag='W/"clock-test"';
        const unchanged=options.headers['If-None-Match']===tag;
        return {ok:!unchanged,status:unchanged?304:200,
          headers:{get:key=>key==='ETag'?tag:null},
          async text(){
            if(unchanged)throw Error('304 has no body');
            return JSON.stringify({agents:[parent,child]});
          }};
      };
      let now=activityStart+59000;
      Date.now=()=>now;
      await pollAgents();
      const snapshot=()=>[fold.attrs.get('data-activity')||null,fold.attrs.get('aria-label'),dot.title];
      tickRosterClock(now);
      out.before=snapshot();
      await pollAgents();
      now=activityStart+62000;
      tickRosterClock(now);
      out.after=snapshot();
      out.requests=requests;
      out.renders=renders;
    """, setup=r"""
      const activityStart=1700000000000;
      const tiles=new Map(),foldedAgents=new Set(['Parent']);
      let rosterRows=[],renders=0;
      rosterGrouping='team';
      const makeNode=()=>({attrs:new Map(),title:'',hidden:false,
        getAttribute(key){return this.attrs.get(key);},
        removeAttribute(key){this.attrs.delete(key);}});
      const dot=makeNode(),fold=makeNode(),count=makeNode();
      dot.attrs.set('aria-label','Waiting');
      fold.querySelector=()=>count;
      tiles.set('Parent',{statusDot:dot,matches:()=>false,querySelector:()=>fold});
      tiles.set('Child',{matches:()=>true,querySelector:()=>makeNode()});
      function setHidden(node,hidden){node.hidden=Boolean(hidden);}
      function setAttr(node,key,value){node.attrs.set(key,String(value));}
      function setTitle(node,value){node.title=value;}
      function setText(node,value){node.textContent=String(value);}
      function activityOf(agent){return agent.last_active*1000;}
      function rosterParent(agent){return agent.parent_agent||'';}
      function agentNeedsYou(){return false;}
      function reorderRoster(agents){
        rosterRows=rosterOrder(agents,false,null);
        paintRosterFold(tiles.get('Parent'),rosterRows.find(row=>row.name==='Parent'),false);
      }
      renderRoster=()=>{renders++;currentAgents=liveRosterAgents;reorderRoster(currentAgents);};
    """, functions=("relTime", "rosterActivityLabel", "paintRosterActivityTime",
                    "rosterOrder", "paintRosterFold", "tickRosterClock"))
    assert out == {
        "before": ["active", "Expand Parent, 1 hidden agent. Hidden agents active", "Waiting · 59s ago"],
        "after": [None, "Expand Parent, 1 hidden agent", "Waiting · 1m ago"],
        "requests": 2,
        "renders": 1,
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
