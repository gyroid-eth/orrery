"""The cockpit's polls wait for the last answer; the graph stops in a hidden tab (2026-10-01).

A fixed setInterval asked /telemetry/graph again every 6 s whether or not the
last request had come back, so a slow dashboard computed several graphs at
once and used several cores. Now each poll has one request out at a time and
keeps the old pace when answers are quick. The graph poll stops in a hidden
tab and asks again the moment the tab is shown; the agents and mail polls keep
running there (a pause would misorder the roster and lose mail older than the
dashboard's five-minute window). These run the cockpit's own poll scheduling
under node, with a fake clock, a fake document and stand-in poll functions.

Run from bridge/: ``python -m pytest tests/test_cockpit_poll_schedule.py``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCES = Path(os.environ.get("ORRERY_BRIDGE_SOURCES", ROOT))
COCKPIT = SOURCES / "cockpit.html"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

# Everything from the poll scheduling to the end of the main script.
BLOCK = r"(?:/\* A poll sends one request at a time.*?\*/\n)?(?:function startPoll|if\(soloSession\)\{pollAgents).*?(?=</script>)"

HARNESS = r"""
let now=0,nextId=1;const timers=new Map();Date.now=()=>now;
function setTimeout(fn,ms){const id=nextId++;timers.set(id,{at:now+(ms||0),fn});return id;}
function clearTimeout(id){timers.delete(id);}
function setInterval(fn,ms){const id=nextId++;timers.set(id,{at:now+ms,fn,every:ms});return id;}
async function flush(){for(let i=0;i<50;i++)await Promise.resolve();}
async function advance(ms){
  const end=now+ms;
  for(;;){
    let best=null;
    for(const [id,t] of timers)if(t.at<=end&&(best===null||t.at<timers.get(best).at))best=id;
    if(best===null)break;
    const t=timers.get(best);now=t.at;
    if(t.every)t.at+=t.every;else timers.delete(best);
    t.fn();await flush();
  }
  now=end;await flush();
}
const listeners=[];
const classes=new Set();
const document={hidden:false,addEventListener(type,fn){if(type==='visibilitychange')listeners.push(fn);},
  documentElement:{classList:{toggle(name,on){if(on)classes.add(name);else classes.delete(name);return on;}}}};
async function setHidden(h){document.hidden=h;listeners.forEach(fn=>fn());await flush();}
// mode: 'ok' answers at once, 'slow' waits for answer(kind), 'fail' rejects
const calls=[],waiting={graph:[],agents:[],mail:[]},mode={graph:'ok',agents:'ok',mail:'ok'};
function stand(kind){return function(){
  calls.push([kind,now]);
  if(mode[kind]==='fail')return Promise.reject(new Error(kind+' failed'));
  if(mode[kind]==='502')return Promise.resolve(false);
  if(mode[kind]==='slowfail')return new Promise((res,rej)=>waiting[kind].push(()=>rej(new Error('cut'))));
  if(mode[kind]==='slow502')return new Promise(res=>waiting[kind].push(()=>res(false)));
  if(mode[kind]==='slow')return new Promise(res=>waiting[kind].push(res));
  return Promise.resolve();};}
// the graph stand-in fills the lineage on a good answer, as pollGraph does
let lineageParent=new Map(),lineageAnswer=[['Kid','Mom']];
const graphStand=stand('graph');
const pollGraph=()=>graphStand().then(ok=>{if(ok!==false)lineageParent=new Map(lineageAnswer);return ok;});
const pollAgents=stand('agents'),pollMail=stand('mail');
let pollMailStalls=()=>{};
async function answer(kind){waiting[kind].splice(0).forEach(res=>res());await flush();}
const count=kind=>calls.filter(c=>c[0]===kind).length;
"""


def test_native_tick_skips_recent_checks_and_replaces_a_suspended_timer():
    assert run("""
        await advance(14000);
        await globalThis.orreryCheckBackendIfDue();
        const recent=count('backend');
        document.hidden=true;
        now+=60000; // WebKit didn't run any page timers.
        await globalThis.orreryCheckBackendIfDue();
        await advance(1);
        return [recent,count('backend')];
    """, setup="const appInvoke=()=>true,checkBackendUpdate=stand('backend');") == [1, 2]


def run(steps: str, *, setup: str = "", solo: bool = False):
    html = COCKPIT.read_text(encoding="utf-8")
    match = re.search(BLOCK, html, re.DOTALL)
    assert match, "missing the poll scheduling in cockpit.html"
    script = "\n".join([
        HARNESS,
        f"const soloSession={json.dumps(solo)};",
        setup,
        match.group(0),
        f"(async()=>{{await flush();\n{steps}\n}})().then(r=>console.log(JSON.stringify(r)));",
    ])
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# ---------------------------------------------------------------- positive

def test_startup_poll_updates_the_stuck_mail_indicator_and_restores_it_after_a_hidden_tab():
    html = COCKPIT.read_text(encoding="utf-8")
    source = "async function pollMailStalls" + html.split("async function pollMailStalls", 1)[1].split(
        "/* ── spawn lineage", 1)[0]
    setup = """
      const tag={hidden:true,textContent:'',title:''};
      const requests=[];
      let response={stuck_recipients:['Fixture']};
      document.getElementById=()=>tag;
      const fetch=async url=>{
        if(url!=='/api/mail-watcher-health')throw Error(url);
        requests.push(now);
        return {ok:response!==null,json:async()=>response};
      };
      const setTitle=(node,title)=>{node.title=title;};
      const view=()=>[tag.hidden,tag.textContent,tag.title];
      pollMailStalls=
    """ + source + ";"
    result = run("""
      const loaded=view();
      response=null;
      await advance(10000);
      const offline=view();
      await setHidden(true);
      response={stuck_recipients:[]};
      await advance(25000);
      const hidden=view();
      await setHidden(false);
      return {loaded,offline,hidden,visible:view(),requests};
    """, setup=setup)
    clear = [True, "", ""]
    stuck = [False, "Mail stuck · 1", "Notification still in terminal input for Fixture"]
    assert result == dict(loaded=stuck, offline=stuck, hidden=stuck, visible=clear,
                          requests=[0, 10000, 35000])


def test_the_first_round_asks_for_the_lineage_before_the_roster():
    r = run("""
      const before=calls.map(c=>c[0]).sort();
      await advance(1000);await answer('graph');
      return {before,after:calls.map(c=>c[0]).sort()};""",
            setup="mode.graph='slow';")
    assert r == {"before": ["graph", "mail"], "after": ["agents", "graph", "mail"]}


def test_quick_answers_keep_the_old_pace():
    r = run("await advance(12000);return {graph:count('graph'),agents:count('agents'),mail:count('mail')};")
    # at 0 s, then every 6 / 3 / 4 s, as the fixed intervals did
    assert r == {"graph": 3, "agents": 5, "mail": 4}


def test_the_pace_counts_from_when_a_request_started():
    """An answer that takes 2 s must not push the next request to 8 s: the
    screen would show older lineage than before."""
    r = run("""
      await advance(2000);await answer('graph');await advance(4000);
      return calls.filter(c=>c[0]==='graph').map(c=>c[1]);""",
            setup="mode.graph='slow';")
    assert r == [0, 6000]


def test_a_slow_answer_is_waited_for_then_asked_again_at_once():
    r = run("""
      await advance(60000);const during=count('graph');
      await answer('graph');await advance(0);
      return {during,after:count('graph'),last:calls.filter(c=>c[0]==='graph').pop()[1]};""",
            setup="mode.graph='slow';")
    assert r["during"] == 1                    # one request in 60 s while the first is still out
    assert r["after"] == 2 and r["last"] == 60000   # the next one as soon as it answered


def test_a_hidden_tab_stops_the_graph_and_asks_at_once_when_shown():
    r = run("""
      await setHidden(true);const graphAt=count('graph');
      await advance(121000);const whileHidden=count('graph')-graphAt;   // 121 s: off the agents/mail beat
      await setHidden(false);const shownAt=now;
      return {whileHidden,shown:calls.filter(c=>c[1]===shownAt).map(c=>c[0])};""")
    assert r["whileHidden"] == 0
    assert sorted(r["shown"]) == ["agents", "graph", "mail"]
    assert r["shown"].index("graph") < r["shown"].index("agents")


def test_a_hidden_tab_keeps_the_agents_slower_and_the_mail_at_its_pace():
    """The roster stamps changes with the time it saw them, so it stays at 15 s.
    Mail keeps its 4 s: a request carries at most 40 messages and the next one
    starts from the answer's clock, so a longer gap could drop mail for good."""
    r = run("""
      await advance(500);await setHidden(true);const a=count('agents'),m=count('mail');
      await advance(60000);return {agents:count('agents')-a,mail:count('mail')-m,
        agentTimes:calls.filter(c=>c[0]==='agents').map(c=>c[1]).slice(-3)};""")
    # the request already due at 3 s / 4 s goes out, then every 15 s / 20 s
    assert r["agents"] == 4 and r["mail"] == 15      # a visible tab: 20 and 15
    assert r["agentTimes"] == [18000, 33000, 48000]


def test_the_slower_pace_applies_to_the_whole_hidden_stretch_and_ends_when_shown():
    r = run("""
      await setHidden(true);await advance(120000);const hiddenCount=count('agents');
      await setHidden(false);const shownAt=now;const kicked=calls.filter(c=>c[1]===shownAt).map(c=>c[0]);
      await advance(12000);return {hiddenCount,kicked,visible:count('agents')-hiddenCount};""")
    assert r["hiddenCount"] <= 9                 # a visible tab would have asked 41 times
    assert "agents" in r["kicked"] and "mail" in r["kicked"]
    assert r["visible"] >= 5                     # 3 s pace again: 1 at once + 4 in 12 s


def test_a_hidden_tab_pauses_the_animations_and_a_shown_one_runs_them():
    r = run("""
      const start=[...classes];await setHidden(true);const hidden=[...classes];
      await setHidden(false);return {start,hidden,shown:[...classes]};""")
    assert r == {"start": [], "hidden": ["page-hidden"], "shown": []}


def test_a_hidden_tab_asks_for_the_graph_slowly_while_the_lineage_is_empty():
    r = run("""
      await setHidden(true);const g=count('graph');await advance(120000);
      return count('graph')-g;""", setup="lineageAnswer=[];")
    assert r <= 4                                # 30 s pace, not the 6 s one


def test_a_tab_hidden_while_the_graph_is_out_does_not_ask_again_until_shown():
    r = run("""
      await setHidden(true);await answer('graph');
      await advance(60000);const whileHidden=count('graph');
      await setHidden(false);return {whileHidden,shown:count('graph')};""",
            setup="mode.graph='slow';")
    assert r == {"whileHidden": 1, "shown": 2}


def test_showing_the_tab_while_a_request_is_out_does_not_send_a_second():
    r = run("""
      await setHidden(true);await setHidden(false);const shown=count('graph');
      await answer('graph');return {shown};""",
            setup="mode.graph='slow';")
    assert r == {"shown": 1}


def test_hiding_and_showing_again_does_not_double_the_pace():
    r = run("""
      await advance(1000);await setHidden(true);await setHidden(false);const n=count('graph');
      await advance(24000);return {n,later:count('graph')-n};""")
    # asked again on showing (1 s), then every 6 s: 7, 13, 19, 25
    assert r == {"n": 2, "later": 4}


def test_a_failing_poll_keeps_polling():
    r = run("await advance(12000);return count('agents');", setup="mode.agents='fail';")
    assert r == 5


def test_a_popped_out_window_polls_only_the_agents():
    r = run("""
      await advance(9000);const seen=[...new Set(calls.map(c=>c[0]))];
      return {seen,n:calls.length};""", solo=True)
    assert r == {"seen": ["agents"], "n": 4}


@pytest.mark.parametrize("solo,expected", [(False, [0]), (True, [])])
def test_desktop_notifications_start_once_in_the_main_window(solo, expected):
    assert run("await advance(12000);return starts;",
               setup="const starts=[];function startDesktopNotify(){starts.push(now);}", solo=solo) == expected


def test_a_timed_out_request_waits_a_full_interval_before_the_next():
    """The backend gives up after 6 s but the dashboard may still be computing;
    asking again at once would stack a second computation on the first."""
    r = run("""
      await advance(6000);await answer('graph');await advance(5999);const before=count('graph');
      await advance(1);return {before,after:count('graph'),at:now};""",
            setup="mode.graph='slow502';")
    assert r == {"before": 1, "after": 2, "at": 12000}


def test_a_request_that_throws_late_also_waits_a_full_interval():
    r = run("""
      await advance(6000);await answer('graph');await advance(5999);const before=count('graph');
      await advance(1);return {before,after:count('graph')};""",
            setup="mode.graph='slowfail';")
    assert r == {"before": 1, "after": 2}


def test_an_offline_dashboard_is_asked_again_at_the_old_pace():
    r = run("await advance(12000);return count('agents');", setup="mode.agents='502';")
    assert r == 5    # fails at once, so 3 s from its end is 3 s from its start


# ---------------------------------------------------------------- the requests themselves

POLLS = r"async function pollGraph\(\)\{.*?\n\}\n|async function pollMail\(\)\{.*?\n\}\n"
FETCH = r"""
const document={hidden:false,dispatchEvent(){}};const networkOverlay={classList:{contains:()=>false}};
class CustomEvent{constructor(t,o){this.type=t;this.detail=o&&o.detail;}}
let lineageParent=new Map([['Kid','Mom']]);const seenMsg=new Set();let mailSince=0;const mailBacklog=[];
const asked=[];let reply;
function fetch(url,opts){asked.push(url);return Promise.resolve(reply);}
const json=(status,body)=>({ok:status>=200&&status<300,status,json:()=>Promise.resolve(body)});
"""


def run_polls(steps: str):
    html = COCKPIT.read_text(encoding="utf-8")
    parts = [m.group(0) for m in re.finditer(POLLS, html, re.DOTALL)]
    assert len(parts) == 2, "missing pollGraph / pollMail in cockpit.html"
    script = "\n".join([FETCH, *parts, f"(async()=>{{\n{steps}\n}})().then(r=>console.log(JSON.stringify(r)));"])
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_requests_ask_the_same_endpoints_as_before():
    """Same URLs, so the dashboard computes and returns the same payloads."""
    r = run_polls("""
      reply=json(200,{spawn:[]});await pollGraph();
      reply=json(200,{ok:true,messages:[]});await pollMail();return asked;""")
    assert r == ["/telemetry/graph?all=1&spawn_only=1", "/telemetry/messages?since=0&limit=40"]


def test_a_graph_answer_replaces_the_lineage():
    r = run_polls("""
      reply=json(200,{spawn:[{source:'Dad',target:'Kid'}]});const ok=await pollGraph();
      return {ok:ok!==false,lineage:[...lineageParent]};""")
    assert r == {"ok": True, "lineage": [["Kid", "Dad"]]}


def test_a_502_keeps_the_lineage_and_counts_as_a_failure():
    """Before, the backend's 502 body was read as a graph with no spawn edges,
    and every lineage colour went away until the next good answer."""
    r = run_polls("""
      reply=json(502,{error:'dashboard offline'});const ok=await pollGraph();
      return {ok,lineage:[...lineageParent]};""")
    assert r == {"ok": False, "lineage": [["Kid", "Mom"]]}


def test_a_502_from_mail_counts_as_a_failure():
    r = run_polls("reply=json(502,{error:'dashboard offline'});return await pollMail();")
    assert r is False


MAIL_DASHBOARD = r"""
// The dashboard keeps whole-second created_ts rows and returns now = the
// second the query started in; the next request selects created_ts > since.
const document={hidden:false,dispatched:[],dispatchEvent(event){this.dispatched.push(event);}};
class CustomEvent{constructor(t,o){this.type=t;this.detail=o&&o.detail;}}
const seenMsg=new Set();let mailSince=0;const mailBacklog=[];
const asked=[];let serverNow=1000;const inbox=[];
function fetch(url){
  asked.push(url);
  const found=/[?&]since=(\d+)/.exec(url);
  const since=found?Number(found[1]):0;
  const messages=inbox.filter(message=>message.ts>since).slice(-40);
  return Promise.resolve({ok:true,status:200,
    json:()=>Promise.resolve({ok:true,now:serverNow,messages})});
}
"""


def run_mail_polls(steps: str):
    html = COCKPIT.read_text(encoding="utf-8")
    body = re.search(r"async function pollMail\(\)\{.*?\n\}\n", html, re.DOTALL)
    assert body, "missing pollMail in cockpit.html"
    script = "\n".join([
        MAIL_DASHBOARD,
        body.group(0),
        f"(async()=>{{\n{steps}\n}})().then(r=>console.log(JSON.stringify(r)));",
    ])
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_message_created_in_the_poll_second_is_not_lost_by_the_next_cursor():
    """The dashboard selects `created_ts > since` at whole-second resolution
    and calls the second the query started in `now`. A message created in that
    second after the query used to fall behind the `now` cursor and was never
    fetched again; the next poll must look one second back."""
    r = run_mail_polls("""
      await pollMail();
      inbox.push({id:7,sender:'Sender',recipient:'Recipient',subject:'After the query',ts:1000});
      serverNow=1001;await pollMail();
      serverNow=1002;await pollMail();
      serverNow=1004;await pollMail();
      return {asked,delivered:document.dispatched.flatMap(e=>e.detail.messages.map(m=>m.id))};""")
    assert r["delivered"] == [7]
    assert r["asked"][1] == "/telemetry/messages?since=999&limit=40"


def test_the_overlap_second_does_not_deliver_a_message_twice():
    r = run_mail_polls("""
      await pollMail();
      inbox.push({id:8,sender:'Sender',recipient:'Recipient',subject:'Once',ts:1000});
      serverNow=1001;await pollMail();
      serverNow=1001;await pollMail();
      serverNow=1002;await pollMail();
      return {asked,delivered:document.dispatched.flatMap(e=>e.detail.messages.map(m=>m.id))};""")
    assert r["delivered"] == [8]


AGENTS_HARNESS = r"""
const rosterTag={hidden:true,textContent:''},agentDot={className:'dot open'},removed=[];
const tiles=new Map([['Kid',{remove(){removed.push('Kid');}}]]);
let reply;const json=(status,body)=>({ok:status>=200&&status<300,status,headers:{get:()=>null},
  json:()=>Promise.resolve(body)});
const known={rosterTag,agentDot,tiles,permissionRestarts:new Map(),fetch:()=>Promise.resolve(reply)};
// everything else pollAgents touches is a do-nothing stand-in
const nothing=new Proxy(function(){},{get:()=>nothing,apply:()=>nothing});
const env=new Proxy(known,{has:(t,k)=>k in t||!(k in globalThis),
  get:(t,k)=>typeof k==='symbol'?undefined:k in t?t[k]:nothing});   // no Symbol.unscopables
with(env){globalThis.pollAgentsUnderTest=__POLL__;}
const pollAgents=globalThis.pollAgentsUnderTest;
"""


def run_agents(steps: str):
    html = COCKPIT.read_text(encoding="utf-8")
    body = re.search(r"async function pollAgents\(\)\{.*?\n\}\n", html, re.DOTALL).group(0)
    poll = body.replace("async function pollAgents(){", "async function(){", 1)
    script = AGENTS_HARNESS.replace("__POLL__", poll) + f"(async()=>{{\n{steps}\n}})().then(r=>console.log(JSON.stringify(r)));"
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_slow_dashboard_keeps_the_roster_and_says_slow_not_offline():
    """Review P3: the backend gave up after 6 s; the dashboard is still there."""
    r = run_agents("""
      reply=json(502,{error:'dashboard slow'});const ok=await pollAgents();
      return {ok,tag:rosterTag.textContent,shown:!rosterTag.hidden,dot:agentDot.className,removed};""")
    assert r == {"ok": False, "tag": "dashboard slow", "shown": True,
                 "dot": "dot open", "removed": []}


def test_a_busy_dashboard_is_slow_too_not_offline():
    """The dashboard answers 503 {"error":"busy","retry":true} at its wait limit
    (orrery-telemetry #166); the backend passes it through."""
    r = run_agents("""
      reply=json(503,{error:'busy',retry:true});const ok=await pollAgents();
      return {ok,tag:rosterTag.textContent,dot:agentDot.className,removed};""")
    assert r == {"ok": False, "tag": "dashboard slow", "dot": "dot open", "removed": []}


def test_a_503_keeps_the_lineage_and_counts_as_a_failure():
    r = run_polls("""
      reply=json(503,{error:'busy',retry:true});const ok=await pollGraph();
      return {ok,lineage:[...lineageParent]};""")
    assert r == {"ok": False, "lineage": [["Kid", "Mom"]]}


def test_an_offline_dashboard_keeps_the_roster_and_says_offline():
    """Before, the 502 body had no agents, so every tile was removed."""
    r = run_agents("""
      reply=json(502,{error:'dashboard offline'});const ok=await pollAgents();
      return {ok,tag:rosterTag.textContent,dot:agentDot.className,removed};""")
    assert r == {"ok": False, "tag": "dashboard offline", "dot": "dot error", "removed": []}


# ---------------------------------------------------------------- negative

def test_a_page_loaded_hidden_takes_its_first_lineage_and_then_waits():
    """Review P2-1: a tab opened in the background must show the right
    lineage colours the moment it is brought forward."""
    r = run("""
      await advance(30000);const hidden=count('graph'),lineage=[...lineageParent];
      await setHidden(false);return {hidden,lineage,shown:count('graph')};""",
            setup="document.hidden=true;")
    assert r == {"hidden": 1, "lineage": [["Kid", "Mom"]], "shown": 2}


def test_a_hidden_tab_keeps_asking_for_the_graph_while_it_has_no_lineage():
    """No lineage yet (a failed first answer, or no spawns at all): the graph is
    still asked for in a hidden tab, every 30 s instead of every 6 s."""
    r = run("await advance(62000);return count('graph');",
            setup="document.hidden=true;lineageAnswer=[];")
    assert r == 3                                # at 0 s, 30 s and 60 s


def test_switching_back_within_a_second_does_not_ask_again():
    """Review P3: a request that started under a second ago is fresh enough;
    the usual pace goes on."""
    r = run("""
      await advance(500);await setHidden(true);await setHidden(false);
      const quick={graph:count('graph'),agents:count('agents'),mail:count('mail')};
      await advance(1000);await setHidden(true);await setHidden(false);
      const later={graph:count('graph'),agents:count('agents'),mail:count('mail')};
      await advance(4500);return {quick,later,paced:count('agents')};""")
    assert r["quick"] == {"graph": 1, "agents": 1, "mail": 1}
    assert r["later"] == {"graph": 2, "agents": 2, "mail": 2}   # 1.5 s after the first round
    assert r["paced"] == 3   # agents at 0, 1.5 (shown again), then 3 s from that: 4.5


def test_showing_the_tab_right_after_a_hidden_poll_returns_to_the_three_second_pace():
    """A hidden-tab poll answered, the tab is shown within the fresh window, so
    no request is made: the timer must not keep the 15 s hidden gap."""
    r = run("""
      await setHidden(true);await advance(3000);            // the hidden poll runs at 3 s
      const at=now;await advance(500);await setHidden(false);
      const during=count('agents');
      await advance(2600);const after3=count('agents');      // 3.1 s after the poll: asked again
      await advance(3000);return {during,after3,later:count('agents'),
        times:calls.filter(c=>c[0]==='agents').map(c=>c[1]).slice(-3),at};""")
    assert r["after3"] == r["during"] + 1
    assert r["times"][-1] - r["times"][-2] == 3000
