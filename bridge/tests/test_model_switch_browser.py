"""Continuing an agent on another model: nothing changes before the next message, and no text is lost."""
import asyncio
import json
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_submissions import cockpit, prepare  # noqa: F401,E402
from test_split_pane_headers import setup  # noqa: E402
from test_switch_provider import ACTIONS_KEY, NAME, agent, desktop_action, test_utils, web  # noqa: F401,E402

SETUP = """window.S=[];window.answer={ok:true,result:'checked',seen:'s1',kept:32,total:41,changes:[{code:'reservations',count:2},{code:'no_approval'}]};
  {const real=window.fetch;window.fetch=async(url,...args)=>{
    if(String(url)==='/api/version')return new Response('{"api":80,"runtime_mode":"legacy"}');
    if(String(url)!=='/telemetry/session-action')return real(url,...args);
    const {value,expected}=JSON.parse(args[0].body);S.push(value);window.EXPECTED=expected;
    if(value.check_only)return new Response(JSON.stringify(answer));
    return new Promise((done,lost)=>{window.lose=()=>lost(new TypeError('Failed to fetch'));window.finish=r=>done(new Response(JSON.stringify(r),{status:r.ok?200:409}))});}}
  window.act=state=>{Object.assign(currentAgents.find(a=>a.name===activeSession()),{running:true,act_state:state,model:'claude-opus-5-5'});modelSwitch.observe({});};
  window.said=()=>{const line=document.querySelector('.switch-line');return line.hidden?'':line.innerText.replace(/\\s+/g,' ')};
  window.pick=()=>modelSwitch.choose(activeSession(),{label:'gpt-6.2-sol',family:'codex',value:{provider:'codex',model:'gpt-6.2-sol'}});
  window.type=text=>{promptInput.value=text;promptInput.dispatchEvent(new Event('input',{bubbles:true}));};
  act('wait');0"""


@pytest.fixture
def page(cockpit):  # noqa: F811
    js, wait, _ = prepare(cockpit, "claude")
    js(SETUP)
    return js, wait


def test_choice_waits_for_the_message_and_a_failure_gives_the_text_back(page):
    js, wait = page
    js("pick()")
    assert js("said()") == ("Next gpt-6.2-sol Last 32 of 41 messages go to OpenAI "
                            "Releases 2 file reservations No approval prompts")
    assert js("S.map(value=>value.check_only)") == [True]
    js("type('Next step');sendPrompt();0")
    wait("S.length===2")
    assert js("S[1]") == {"provider": "codex", "model": "gpt-6.2-sol", "message": "Next step", "seen": "s1"}
    assert js("EXPECTED") == {}
    assert js("promptInput.value===''&&/^Switching to gpt-6.2-sol, 0:0/.test(said())")
    js("type('One more thing');sendPrompt();0")
    assert js("S.length===2&&promptInput.value==='One more thing'")
    js("finish({ok:false,error:'It is back on its earlier conversation'})")
    wait("said()==='It is back on its earlier conversation'")
    assert js("promptInput.value") == "Next step\n\nOne more thing"


@pytest.mark.parametrize("far", [False, True], ids=["this machine", "another machine"])
def test_a_quote_from_a_file_goes_only_to_the_agent_that_showed_it(cockpit, far):  # noqa: F811
    js, wait, _ = prepare(cockpit, "claude", split=True)
    js(SETUP)
    assert js("""activeSession()==='ReviewFixture'&&readerReply.add({agent:'ReviewFixture',kind:'document',path:'/fixture/paper.md',
      heading:'Methods',text:'A narrow quote',isCurrent:()=>true})""")
    if far:
        js("""acquireRemoteTerminalSession=async()=>({epoch:'e'});
          postPeerSession=async(machine,{action,value})=>action==='view'?{ticket:'t'}:(S.push(value),value.check_only?answer:new Promise(()=>{}));
          openRemoteAgentTab({name:'FarFixture',program:'claude-code',model:'claude-opus-5-5',running:true,isLocal:false,act_state:'wait',
            history_binding:'bound'},{slug:'peer-fixture',name:'Peer Fixture'});0""")
        wait("activeRemoteSession!==null")
        js("pick()")
    else:
        js("focusSession('OtherFixture');act('wait');pick()")
    wait("S.length===1&&said().startsWith('Next gpt-6.2-sol')")
    js("type('Next step');sendPrompt();0")
    assert js("toastEl.textContent") == "Send the document quote to ReviewFixture or remove the reference."
    assert js("[S.length,promptInput.value,readerReply.hasReference]") == [1, "Next step", True]
    # With its own agent, the same draft goes with the switch.
    js("focusSession('ReviewFixture');act('wait');pick()")
    wait("S.length===2&&said().startsWith('Next gpt-6.2-sol')")
    js("sendPrompt();0")
    wait("S.length===3")
    message = js("S[2].message")
    assert 'Quote: "A narrow quote"' in message and message.endswith("Next step")


@pytest.mark.parametrize("far", [False, True], ids=["this machine", "another machine"])
def test_a_file_reference_goes_only_to_the_agent_that_showed_it(cockpit, far):  # noqa: F811
    js, wait, _ = prepare(cockpit, "claude", split=True)
    js(SETUP)
    assert js("""activeSession()==='ReviewFixture'&&readerReply.add({agent:'ReviewFixture',kind:'file',path:'/fixture/paper.md',
      text:'/fixture/paper.md',isCurrent:()=>true})""")
    if far:
        js("""acquireRemoteTerminalSession=async()=>({epoch:'e'});
          postPeerSession=async(machine,{action,value})=>action==='view'?{ticket:'t'}:(S.push(value),value.check_only?answer:new Promise(()=>{}));
          openRemoteAgentTab({name:'FarFixture',program:'claude-code',model:'claude-opus-5-5',running:true,isLocal:false,act_state:'wait',
            history_binding:'bound'},{slug:'peer-fixture',name:'Peer Fixture'});0""")
        wait("activeRemoteSession!==null")
        js("pick()")
    else:
        js("focusSession('OtherFixture');act('wait');pick()")
    wait("S.length===1&&said().startsWith('Next gpt-6.2-sol')")
    js("type('Next step');sendPrompt();0")
    assert js("toastEl.textContent") == "Reference belongs to ReviewFixture — select its original conversation or remove the reference."
    assert js("[S.length,promptInput.value,readerReply.hasReference]") == [1, "Next step", True]
    # With its own agent, the same file reference goes with the switch.
    js("focusSession('ReviewFixture');act('wait');pick()")
    wait("S.length===2&&said().startsWith('Next gpt-6.2-sol')")
    js("sendPrompt();0")
    wait("S.length===3")
    message = js("S[2].message")
    assert "/fixture/paper.md" in message and message.endswith("Next step")


def test_switch_sends_without_reference_and_allows_foreign_message_quote(cockpit):  # noqa: F811
    js, wait, _ = prepare(cockpit, "claude", split=True)
    js(SETUP)
    # Without any reference, the switch sends the draft cleanly.
    js("focusSession('OtherFixture');act('wait');pick()")
    wait("S.length===1&&said().startsWith('Next gpt-6.2-sol')")
    js("type('Plain follow-up');sendPrompt();0")
    wait("S.length===2")
    assert js("S[1].message") == "Plain follow-up"
    # A conversation message quote may travel to another agent on switch.
    js("focusSession('ReviewFixture');act('wait')")
    assert js("""activeSession()==='ReviewFixture'&&readerReply.add({agent:'ReviewFixture',kind:'text',role:'assistant',
      eventId:'e1',text:'A quoted line',isCurrent:()=>true})""")
    js("focusSession('OtherFixture');act('wait');pick()")
    wait("S.length===3&&said().startsWith('Next gpt-6.2-sol')")
    js("type('Follow up');sendPrompt();0")
    wait("S.length===4")
    assert "A quoted line" in js("S[3].message") and js("S[3].message").endswith("Follow up")


def test_message_sent_during_a_reply_switches_once_when_it_ends(page):
    js, wait = page
    js("act('work');pick()")
    js("type('After that');sendPrompt();0")
    assert js("said()").startswith("Next gpt-6.2-sol After this reply, last 32 of 41")
    assert js("S.length") == 1
    js("act('wait');act('wait')")
    wait("S.length===2")
    js("finish({ok:true,changes:[]})")
    wait("said()===''")
    assert js("S.length===2&&S[1].message==='After that'&&promptInput.value===''")


@pytest.mark.parametrize("switching", [False, True], ids=["reply-not-over", "switching"])
def test_files_alone_do_not_go_to_the_model_being_left(page, switching):
    js, wait = page
    js("window.SENT=[];sendPreparedPrompt=async targets=>{SENT.push(targets.length);return []};act('%s');pick()"
       % ("wait" if switching else "work"))
    wait("said().startsWith('Next gpt-6.2-sol')")
    if switching:
        js("type('First');sendPrompt({fromSendButton:true});0")
        wait("said().startsWith('Switching to gpt-6.2-sol')")
    js("promptFiles.addPaths(['/fixture/notes.txt']);sendPrompt({fromSendButton:true});0")
    assert js("toastEl.textContent") == "Files cannot go with a model switch. Send them after it."
    assert js("[SENT.length,promptBusy,promptFiles.entries.length]") == [0, False, 1]


def test_undo_returns_a_waiting_message_and_an_empty_send_continues(page):
    js, wait = page
    js("act('work');pick()")
    js("type('Keep me');sendPrompt();document.querySelector('.switch-action').click()")
    assert js("said()===''&&promptInput.value==='Keep me'&&S.length===1")
    js("type('');act('wait');pick()")
    wait("promptInput.placeholder==='Continue'&&!promptSendBtn.disabled")
    js("promptSendBtn.click()")
    wait("S.length===3")
    assert js("'message' in S[2]") is False


def test_a_message_that_may_not_have_arrived_stays(page):
    js, wait = page
    js("pick()")
    js("type('Did it arrive');sendPrompt();0")
    wait("S.length===2")
    js("finish({ok:true,changes:[{code:'message_unconfirmed'}]})")
    wait("said().startsWith('Now on gpt-6.2-sol, but')")
    assert js("promptInput.value") == "Did it arrive"


def test_picker_leaves_the_new_agent_draft_alone(page):
    js, wait = page
    js("""openSpawnModal();spawnTask.value='A new agent task';spawnTask.dispatchEvent(new Event('input',{bubbles:true}));closeSpawnModal();
       currentAgentNamed(activeSession()).history_session_id='fixture-history';
       openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'))""")
    assert js("[spawnOverlay.className,spawnModelSheet.hidden,document.getElementById('spawnSwitchUse').disabled]") == ["overlay on spawn-switching", False, True]
    # Without a known default the thumb still rests on a level, and the row says that none was chosen.
    js("EffortSlider.mount(effortChoices,{levels:['low','medium','high','max'],named:true,onChange(){}});effortRow.hidden=false")
    assert js("""(()=>{const at=node=>node.style.getPropertyValue('--effort-pos'),orbit=effortChoices.querySelector('.effort-orbit');
      return [[...orbit.querySelectorAll('.effort-stop')].some(stop=>at(stop)===at(orbit)),effortChoices.querySelector('.effort-compact-word').textContent]})()""") == [True, "Default"]
    js("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',cancelable:true}))")
    assert js("!spawnOverlay.classList.contains('on')&&said()===''&&S.length===0")
    js("openSpawnModal()")
    assert js("spawnTask.value==='A new agent task'&&!spawnOverlay.classList.contains('spawn-switching')")


@pytest.mark.parametrize("started", [True, False], ids=["switched", "returned"])
def test_conversation_stays_while_the_terminal_closes_and_opens_again(page, started):
    js, wait = page
    js("""window.NAME=activeSession();window.packets=[];window.send=frame=>{packets.push(frame);return true};
      window.reset=(session,pane,incarnation)=>handle({type:'reset',session,incarnation,panes:[{paneId:pane,windowId:'@1',width:80,height:24,active:true}]});
      reset(NAME,'%1','old');setActive('%1');conversationView.open();window.away=false;
      {const read=OrreryConversationSource.Source.prototype.read;OrreryConversationSource.Source.prototype.read=async(...args)=>{
        if(away)throw Object.assign(new Error('Agent unavailable'),{code:'agent_unavailable'});return read(...args);};}
      window.shown=()=>{const panel=document.querySelector('.conversation-panel:not([hidden])');return Boolean(panel?.querySelector('[data-event-id=old]'));};0""")
    wait("shown()")
    js("pick()")
    js("type('Next step');sendPrompt();0")
    wait("S.length===2")
    js("""away=true;const doing={active:{[NAME]:'restarting'},switching:{[NAME]:true},outcomes:{}};
      observeSharedSessionActions(doing,new Map(liveRosterAgents.map(agent=>[agent.name,agent])));modelSwitch.observe(doing);
      handle({type:'close',session:NAME,paneId:'%1'});handle({type:'sessions',sessions:[]});
      handle({type:'status',state:'closed',session:NAME,sessionGone:true,incarnation:'old'});conversationView.refresh();0""")
    seen = "[shown(),/^Switching to gpt-6.2-sol/.test(said()),document.querySelector('.conversation-panel:not([hidden]) .conversation-activity').hidden]"
    time.sleep(1.5)
    assert js(seen) == [True, True, True]
    js("reset('OtherFixture','%2','other');setActive('%2');0")
    assert js("activeSession()") == "OtherFixture"
    js("focusSession(NAME);0")
    time.sleep(.5)
    assert js(seen) == [True, True, True]
    js("finish(%s);0" % ("{ok:true,changes:[]}" if started else "{ok:false,error:'It is back on its earlier conversation'}"))
    js("""away=false;const done={active:{},outcomes:{[NAME]:{phase:'restarting',result:%s}}};
      observeSharedSessionActions(done,new Map(liveRosterAgents.map(agent=>[agent.name,agent])));modelSwitch.observe(done);handle({type:'sessions',sessions:[NAME,'OtherFixture']});0""" % ("'restarted'" if started else "null"))
    wait("packets.some(frame=>frame.type==='attach'&&frame.session===NAME)")
    assert js("shown()")
    js("reset(NAME,'%3','new');handle({type:'output',session:NAME,paneId:'%3',snapshot:true,data:'> '});0")
    opened = time.monotonic()
    wait("shown()")
    assert time.monotonic() - opened < 3  # It reads at once, not at the next poll four seconds later.
    assert js("activeId==='%3'&&!panes.has('%1')")
    assert js("promptInput.value") == ("" if started else "Next step")


SWITCHED = """window.NAME=activeSession();window.send=frame=>true;window.phase='before';window.asked=[];
  window.reset=(pane,incarnation)=>handle({type:'reset',session:NAME,incarnation,panes:[{paneId:pane,windowId:'@1',width:80,height:24,active:true}]});
  window.said1=(id,role,text,at,more)=>({id,kind:'text',role,text,ts:new Date(clock+at).toISOString(),model:'claude-opus-5-5',...more});
  window.first=[...Array(OLD)].map((_,n)=>said1(`${n*100}:0:0`,n%2?'assistant':'user','Earlier '+n+' word'.repeat(n%2?60:3),n*1000-900000));
  window.second=[said1('0:0:0','user','Next step',4000,{model:undefined,step_index:1}),said1('300:0:0','assistant','A new answer',9000,{model:'gpt-6.2-sol',step_index:2})];
  OrreryConversationSource.Source.prototype.read=async(name,{before,after}={})=>{
    asked.push([phase,before||null,after||null]);await new Promise(done=>setTimeout(done,60));
    const page=(events,more)=>({agent:name,provider:phase==='before'?'claude':PROVIDER,mode:'cursor',events,before:null,after:phase+':'+events.length,has_older:false,...more});
    if(phase==='pending')throw Object.assign(new Error('Not recorded yet'),{code:'history_pending'});
    if(phase==='changed')throw Object.assign(new Error('Another record'),{code:'history_changed'});
    if(phase==='before')return page(after?[]:first,after?{after}:{});
    if(before==='past.k.')return page(first.map(event=>({...event,id:'past.k.'+event.id,cursor_before:'past.k.'+event.id})));
    if(before)return page([],{before:'past.k.',has_older:true});
    if(after&&phase==='rewritten'){phase='again';throw Object.assign(new Error('Moved'),{code:'invalid_cursor'});}
    if(after)return page([],{after});
    return page(second,{before:LEAD&&phase!=='again'?'0:lead':'past.k.',has_older:true,after:phase+':end'});};
  reset('%1','old');setActive('%1');conversationView.open();
  window.panel=()=>document.querySelector('.conversation-panel:not([hidden])');
  window.rows=()=>[...(panel()?.querySelectorAll('[data-event-id]')||[])].filter(row=>row.getClientRects().length).map(row=>row.querySelector('.conversation-text')?.textContent.trim()||'');
  window.scroller=()=>panel().querySelector('.conversation-scroll');
  window.roster=(doing,change={},asked)=>{Object.assign(currentAgents.find(a=>a.name===NAME),change);
    observeSharedSessionActions(doing,new Map(liveRosterAgents.map(agent=>[agent.name,agent])));document.dispatchEvent(new CustomEvent('oc:agents'));modelSwitch.observe(doing,asked);};
  window.frames=[];window.watch=()=>{const seen=JSON.stringify([rows().some(text=>text.startsWith('Earlier '+(OLD-1))),said().replace(/, \\d+:\\d+$/,'')]);
    if(frames.at(-1)!==seen)frames.push(seen);window.watching=requestAnimationFrame(watch);};0"""


def begin_switch(page, old, provider="antigravity", lead=False):
    js, wait = page
    js(f"window.OLD={old};window.PROVIDER='{provider}';window.LEAD={json.dumps(lead)};" + SWITCHED)
    js("conversationView.refresh()")
    wait(f"rows().some(text=>text.startsWith('Earlier {old - 1}'))")
    js("pick()")
    js("type('Next step');sendPrompt();watch();0")
    wait("S.length===2")
    js("""window.doing={active:{[NAME]:'restarting'},switching:{[NAME]:'closing'},outcomes:{}};roster(doing);
      handle({type:'close',session:NAME,paneId:'%1'});handle({type:'sessions',sessions:[]});
      handle({type:'status',state:'closed',session:NAME,sessionGone:true,incarnation:'old'});0""")


def end_switch(page):
    js, wait = page
    js("phase='pending';roster(doing,{history_session_id:'new',transcript_path:'/tmp/new',model:'gpt-6.2-sol'});0")
    time.sleep(.3)
    assert js("modelSwitch.next(NAME)") == ""  # The list has the new model already, and the heading takes it from there.
    js("finish({ok:true,changes:[]});0")
    time.sleep(.3)
    assert js("modelSwitch.next(NAME)") == ""
    js("roster(doing,{},performance.now()-1000);handle({type:'sessions',sessions:[NAME]});reset('%3','new');handle({type:'output',session:NAME,paneId:'%3',snapshot:true,data:'> '});0")
    time.sleep(.3)
    assert js("permissionRestarts.get(NAME)?.accepted") is True
    js("phase='after';conversationView.refresh();0")


@pytest.mark.parametrize("provider", ["claude", "codex", "antigravity", "dsh"])
@pytest.mark.parametrize("lead", [False, True], ids=["plain", "lead-lines"])
def test_the_earlier_conversation_never_leaves_the_screen(page, provider, lead):
    js, wait = page
    begin_switch(page, 4, provider, lead)
    end_switch(page)
    wait("rows().includes('A new answer')")
    time.sleep(.3)
    js("cancelAnimationFrame(watching);0")
    # One line for the whole wait, then none, with the conversation there in every frame.
    assert [json.loads(frame) for frame in js("frames")] == [[True, "Switching to gpt-6.2-sol"], [True, ""]]
    assert [text.split(" word")[0] for text in js("rows()")] == ["Earlier 0", "Earlier 1", "Earlier 2", "Earlier 3", "Next step", "A new answer"]
    assert js("panel().querySelectorAll('.conversation-submission').length") == 0
    assert js("panel().querySelector('.conversation-switched').textContent") == "claude-opus-5-5 → gpt-6.2-sol"
    # Read again from its start: a record that moved keeps what was above it.
    if provider == "antigravity":
        js("phase='rewritten';conversationView.refresh();0")
        wait("phase==='again'")
        time.sleep(.3)
        assert len(js("rows()")) == 6


def test_the_row_stays_in_its_place_in_the_list_while_the_agent_switches(page):
    js, wait = page
    js("""window.NAME=activeSession();window.fetch=()=>new Promise(()=>{});
      window.mine={...currentAgentNamed(NAME),name:NAME,running:true,category:'agent'};window.other={...mine,name:'OtherFixture',history_session_id:'other'};
      window.list=(...rows)=>{liveRosterAgents=rows;renderRoster();return [...document.querySelectorAll('.agent:not(.spawn-pending)')].map(row=>row.dataset.agent||row.dataset.name||row.querySelector('.cname')?.textContent).filter(Boolean)};
      lastActivity[NAME]=1000;lastActivity.OtherFixture=2000;mine.last_active=other.last_active=0;mine.observed_active=other.observed_active=0;mine.mail_active=other.mail_active=0;0""")
    before = js("list(mine,other)")
    assert before == ["OtherFixture", js("NAME")]
    js("observeSharedSessionActions({active:{[NAME]:'restarting'},outcomes:{}},new Map());lastActivity[NAME]=9000;0")
    assert js("list(mine,other)") == js("list(other)") == before
    js("finishPermissionRestart(NAME);0")
    assert js("list(mine,other)") == before[::-1]  # Then the usual order again.


def test_a_person_who_reads_further_up_stays_there(page):
    js, wait = page
    begin_switch(page, 40)
    js("scroller().dispatchEvent(new WheelEvent('wheel',{deltaY:-100,bubbles:true}));scroller().scrollTop=scroller().scrollHeight/3;0")
    time.sleep(.5)
    place = """(()=>{const top=scroller().getBoundingClientRect().top;const row=[...panel().querySelectorAll('[data-event-id]')].find(row=>row.getBoundingClientRect().bottom>top+1);
      return [row.querySelector('.conversation-text').textContent.trim().split(' word')[0],Math.round(row.getBoundingClientRect().top-top)]})()"""
    before = js(place)
    end_switch(page)
    wait("rows().includes('A new answer')")
    time.sleep(.5)
    after = js(place)
    assert after[0] == before[0] and abs(after[1] - before[1]) <= 2, (before, after)


def test_another_launch_under_the_name_never_gets_the_earlier_conversation(page):
    js, wait = page
    begin_switch(page, 4)
    js("cancelAnimationFrame(watching);0")
    js("""{const real=window.fetch;window.fetch=(url,...args)=>String(url).startsWith('/telemetry/agents')  // Only roster() changes the list.
      ?Promise.resolve(new Response('{}',{status:503})):real(url,...args);}0""")
    js("phase='pending';roster(doing,{history_session_id:'new',transcript_path:'/tmp/new',model:'gpt-6.2-sol'});finish({ok:true,changes:[]});0")
    time.sleep(.3)
    js("handle({type:'sessions',sessions:[NAME]});reset('%3','new');handle({type:'output',session:NAME,paneId:'%3',snapshot:true,data:'> '});0")
    wait("asked.some(([when])=>when==='pending')")
    time.sleep(.3)
    assert len(js("rows()")) == 4 and "Not recorded yet" in js("document.querySelector('.conversation-status').textContent")
    js("clearTimeout(permissionRestarts.get(NAME)?.timer);{const real=performance.now.bind(performance);performance.now=()=>real()+90000;}conversationView.refresh();0")
    time.sleep(.5)
    assert len(js("rows()")) == 4  # Only slow.
    # A read that began before the reader heard of the other launch does not tie the rows to it.
    js("""currentAgents.find(a=>a.name===NAME).created=(currentAgents.find(a=>a.name===NAME).created||0)+90;
      phase='changed';asked=[];conversationView.refresh();0""")
    wait("asked.length")
    time.sleep(.3)
    js("phase='pending';roster({active:{},outcomes:{}},{history_session_id:'another'});0")
    time.sleep(.3)
    assert js("rows()") == []


def test_conversation_of_an_agent_on_another_machine_stays_too(page):
    js, wait = page
    js("""window.away=false;{const real=window.fetch;window.fetch=async(url,...args)=>{
        if(!String(url).includes('/view/conversation'))return real(url,...args);
        return away?new Response('{"ok":false,"error":"agent_unavailable"}',{status:404}):Response.json({ok:true,after:'end',events:[oldRecord]});};}
      acquireRemoteTerminalSession=async()=>({epoch:'e'});
      postPeerSession=async(machine,{action,value})=>action==='view'?{ticket:'t'}:value.check_only?answer:(S.push(value),new Promise(done=>{window.finish=done}));
      openRemoteAgentTab({name:'FarFixture',program:'claude-code',model:'claude-opus-5-5',running:true,isLocal:false,act_state:'wait',history_binding:'bound'},{slug:'peer-fixture',name:'Peer Fixture'});
      conversationView.open();window.shown=()=>Boolean(document.querySelector('.conversation-panel:not([hidden]) [data-event-id=old]'));0""")
    wait("activeRemoteSession!==null&&shown()")
    js("pick()")
    js("type('Next step');sendPrompt();0")
    wait("S.length===1")
    js("away=true;conversationView.refresh();0")
    time.sleep(1.5)
    assert js("[shown(),/^Switching to gpt-6.2-sol/.test(said())]") == [True, True]
    js("away=false;finish({ok:true,changes:[]})")
    wait("said()===''&&shown()")


def test_picker_starts_on_the_current_model_and_use_stays_in_place(page):
    js, wait = page
    js("""const row=(id,more)=>({id,display_name:id,efforts:['low','high'],...more}),harness=id=>[{id,available:true,default:true}];
      window.fetch=(real=>async(url,...args)=>String(url)!=='/telemetry/spawn-catalog'?real(url,...args):new Response(JSON.stringify({dirs:[],
        naming:{adjectives:[],scientists:[],taken:[]},providers:[
        {id:'claude',label:'Claude',models:[row('claude-opus-5-6',{default:true}),row('claude-haiku-5-5')].map(m=>({...m,harnesses:harness('claude-code')}))},
        {id:'codex',label:'Codex',models:[...Array(9)].map((_,i)=>row('gpt-6.'+i,{default:!i,harnesses:harness('codex-cli')}))},
        {id:'epyc',label:'EPYC',dynamic_models:true,locality:'local',models:[row('model-one',{url_index:0,url_key:'a'.repeat(64),harnesses:harness('dsh')})]}]})))(window.fetch);
      Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',provider:'anthropic',model_id:'claude-haiku-5-5'});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("selModel")
    assert js("selModel") == "claude-haiku-5-5"
    js("window.useTop=()=>Math.round(document.getElementById('spawnSwitchUse').getBoundingClientRect().top)")
    seen = []
    for family in ("claude", "codex", "local", "claude"):
        js(f"document.querySelector('#providerTabs [data-family={family}]').click();0")
        seen.append(js("[selFamily,selModel,useTop()]"))
    assert [item[:2] for item in seen] == [["claude", "claude-haiku-5-5"], ["codex", "gpt-6.0"], ["local", "model-one"], ["claude", "claude-haiku-5-5"]]
    assert len({item[2] for item in seen}) == 1, seen


ALL_FAMILIES_CATALOG = """const row=(id,more)=>({id,display_name:id,efforts:['low','high'],...more}),
  harness=(id,more)=>([{id,available:true,default:true,...more}]);
window.__catalogHits=0;
window.__catalog={dirs:[],naming:{adjectives:[],scientists:[],taken:[]},providers:[
  {id:'claude',label:'Claude',models:[...Array(8)].map((_,i)=>row('claude-model-'+i,{default:!i,harnesses:harness('claude-code')}))},
  {id:'codex',label:'Codex',models:[row('gpt-6.0',{default:true,harnesses:harness('codex-cli')}),row('gpt-6.1',{harnesses:harness('codex-cli')})]},
  {id:'gemini',label:'Antigravity',efforts:['low','high'],models:[...Array(8)].map((_,i)=>row('gemini-model-'+i+'-high',{default:!i,harnesses:harness('gemini')}))},
  {id:'opencode-go',label:'OpenCode Go',models:[row('go-model-1',{default:true,harnesses:harness('opencode-go')})]},
  {id:'deepseek',label:'DeepSeek',models:[row('deepseek-v4',{default:true,harnesses:harness('dsh')})]},
  {id:'epyc',label:'EPYC',dynamic_models:true,locality:'local',models:[
    row('local-dsh-model',{url_index:0,url_key:'a'.repeat(64),harnesses:harness('dsh')}),
    row('local-hermes-model',{url_index:1,url_key:'b'.repeat(64),harnesses:harness('hermes')})]}]};
window.fetch=(real=>async(url,...args)=>String(url)!=='/telemetry/spawn-catalog'?real(url,...args):
  (window.__catalogHits++,new Response(JSON.stringify(window.__catalog))))(window.fetch);0"""


def test_switch_search_field_stays_one_line_and_space_goes_below(cockpit):  # noqa: F811
    js, wait, client = prepare(cockpit, "claude")
    client.call("Emulation.setDeviceMetricsOverride", width=993, height=575, deviceScaleFactor=1, mobile=False)
    js(SETUP)
    js(ALL_FAMILIES_CATALOG)
    cases = [
        ("anthropic", "cloud", "claude-model-0", "claude"),
        ("google", "cloud", "gemini-model-0-high", "gemini"),
        ("local", "local", "local-dsh-model", "local"),
    ]
    heights = {}
    for provider, locality, model_id, family in cases:
        js(f"""Object.assign(currentAgentNamed(activeSession()),{{history_session_id:'fixture-history',
          provider:{json.dumps(provider)},locality:{json.dumps(locality)},model_id:{json.dumps(model_id)}}});
          openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
        wait(f"!spawnModelSheet.hidden&&!spawnModelSearchField.hidden&&document.querySelector('#providerTabs [aria-pressed=true]')?.dataset.family==={json.dumps(family)}")
        time.sleep(0.15)
        info = js("""(()=>{
          const search=spawnModelSearchField.getBoundingClientRect();
          const scroll=document.querySelector('.spawn-model-scroll').getBoundingClientRect();
          const foot=document.getElementById('spawnSwitchFoot').getBoundingClientRect();
          const sheet=document.querySelector('#spawnModelSheet .spawn-sheet-in').getBoundingClientRect();
          return {searchH:Math.round(search.height),scrollBottom:Math.round(scroll.bottom),
            footTop:Math.round(foot.top),sheetH:Math.round(sheet.height)};
        })()""")
        heights[family] = info
        js("closeSpawnModal();0")
    assert all(38 <= info["searchH"] <= 42 for info in heights.values()), heights
    # The extra space in the 2-row Local sheet sits between the rows and the footer, not inside the search field.
    assert heights["local"]["footTop"] - heights["local"]["scrollBottom"] >= 100, heights


def test_picker_opens_on_every_providers_tab_dot_and_choice(page):
    js, wait = page
    js(ALL_FAMILIES_CATALOG)
    # Prime the catalog cache with a Claude agent first (matching switching an agent from Claude).
    js("""Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',
      provider:'anthropic',locality:'cloud',model_id:'claude-model-0'});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("window.__catalogHits===1&&selModel==='claude-model-0'&&!spawnModelSheet.hidden")
    js("closeSpawnModal();0")

    cases = [
        ("local", "local", "dsh", "local-dsh-model", "local", "epyc"),
        ("local", "local", "hermes", "local-hermes-model", "local", "epyc"),
        ("dsh", "local", "dsh", "local-dsh-model", "local", "epyc"),
        ("anthropic", "cloud", "claude-code", "claude-model-2", "claude", "claude"),
        ("claude-code", "cloud", "claude-code", "claude-model-3", "claude", "claude"),
        ("openai", "cloud", "codex-cli", "gpt-6.1", "codex", "codex"),
        ("codex-cli", "cloud", "codex-cli", "gpt-6.0", "codex", "codex"),
        ("google", "cloud", "gemini", "gemini-model-2-high", "gemini", "gemini"),
        ("antigravity", "cloud", "gemini", "gemini-model-1-high", "gemini", "gemini"),
        ("opencode-go", "cloud", "opencode-go", "go-model-1", "opencode-go", "opencode-go"),
        ("deepseek", "cloud", "dsh", "deepseek-v4", "deepseek", "deepseek"),
        ("dsh", "cloud", "dsh", "deepseek-v4", "deepseek", "deepseek"),
    ]
    seen = []
    for idx, (provider, locality, program, model_id, expected_family, expected_provider) in enumerate(cases):
        hits_before = js("window.__catalogHits")
        js(f"""Object.assign(currentAgentNamed(activeSession()),{{history_session_id:'fixture-history',
          provider:{json.dumps(provider)},locality:{json.dumps(locality)},program:{json.dumps(program)},model_id:{json.dumps(model_id)}}});
          openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
        wait(f"window.__catalogHits>{hits_before}&&!spawnModelSheet.hidden")
        time.sleep(0.08)
        state = js("""(()=>{
          const pressed=document.querySelector('#providerTabs button[aria-pressed="true"]');
          const checked=document.querySelector('#modelChoices input[name="spawnModel"]:checked');
          const markerMatch=Boolean(pressed&&!spawnProviderMarker.hidden&&
            spawnProviderMarker.style.width===pressed.offsetWidth+'px'&&
            spawnProviderMarker.style.transform===`translateX(${pressed.offsetLeft}px)`);
          const choice=switchChoice();
          return {tab:pressed?.dataset.family||null,checked:checked?.value||null,
            markerMatch,family:choice?.family||null,provider:choice?.value?.provider||null,model:choice?.value?.model||null};
        })()""")
        seen.append((provider, locality, program, state))
        assert state == {
            "tab": expected_family,
            "checked": model_id,
            "markerMatch": True,
            "family": expected_family,
            "provider": expected_provider,
            "model": model_id,
        }, (idx, provider, locality, program, state)
        js("closeSpawnModal();0")

    # Verify the selected provider matches what is actually submitted on cold load too.
    js("""spawnCatalogLoader.invalidate();spawnCatalogSignature=null;
      Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',
        provider:'local',locality:'local',program:'dsh',model_id:'local-dsh-model'});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("!spawnModelSheet.hidden&&document.querySelector('#providerTabs button[aria-pressed=\"true\"]')?.dataset.family==='local'&&selModel==='local-dsh-model'")
    js("document.getElementById('spawnSwitchUse').click();0")
    wait("S.length===1")
    assert js("S[0].provider==='epyc'&&S[0].model==='local-dsh-model'") is True
    js("type('go');sendPrompt();0")
    wait("S.length===2")
    assert js("S[1].provider==='epyc'&&S[1].model==='local-dsh-model'") is True


@pytest.mark.parametrize("now, shown", [("low", "low"), ("default", None), ("ultra", None), (None, None)])
def test_picker_starts_on_the_effort_the_agent_has_now(page, now, shown):
    js, wait = page
    js(ALL_FAMILIES_CATALOG)
    js(f"""Object.assign(currentAgentNamed(activeSession()),{{history_session_id:'fixture-history',
      provider:'anthropic',locality:'cloud',model_id:'claude-model-2',effort:{json.dumps(now)}}});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("selModel==='claude-model-2'")
    assert js("selEffort") == shown
    for model, effort in (("claude-model-3", None), ("claude-model-2", shown)):
        js(f"document.querySelector('#modelChoices input[value={model}]').click();0")
        assert js("[selModel,selEffort]") == [model, effort]
    js("selEffort=null;renderProviderTabs();0")  # The person went back to the default, and the list was drawn again.
    assert js("[selModel,selEffort,'effort' in switchChoice().value]") == ["claude-model-2", None, False]


def test_picker_starts_on_the_effort_of_an_agent_on_another_machine(page):
    """This machine's list is drawn first and can name the same model. It must not use up the starting effort."""
    js, wait = page
    js(ALL_FAMILIES_CATALOG)
    js("openSpawnModal();0")
    wait("selModel==='claude-model-0'")
    js("closeSpawnModal();0")
    js("""const far=model=>({provider:'claude',model,label:model,default:model==='claude-model-0',
        harnesses:[{id:'claude-code',label:'Claude Code',available:true,default:true,default_effort:'high',efforts:['low','high']}]});
      loadSpawnMachines=async()=>{};acquireRemoteTerminalSession=async()=>({epoch:'e'});
      {const real=window.fetch;window.fetch=async(url,...args)=>String(url).includes('/view/spawn')?
        Response.json({ok:true,machine:'peer-fixture',configurable:true,launch_choices:1,models:[far('claude-model-0'),far('claude-model-1')],
          directories:[{path:'/tmp/work',label:'work',exists:true}]}):real(url,...args);}
      openRemoteAgentTab({name:'FarFixture',program:'claude-code',provider:'anthropic',model:'claude-model-0',model_id:'claude-model-0',effort:'low',
        running:true,isLocal:false,act_state:'wait',history_binding:'bound'},{slug:'peer-fixture',name:'Peer Fixture'});0""")
    wait("activeRemoteSession!==null&&remoteTabs.has(activeRemoteSession)")
    js("openModelSwitch(activeRemoteSession,document.querySelector('.scr-head .pane-heading'));0")
    wait("spawnRemoteCatalog!==null&&!spawnModelSheet.hidden")
    chosen = "[switchChoice().value.model,switchChoice().value.effort]"
    assert js(chosen) == ["claude-model-0", "low"]
    js("document.querySelector('#modelChoices input[value=\"1\"]').click();0")
    assert js(chosen) == ["claude-model-1", "high"]
    js("document.querySelector('#modelChoices input[value=\"0\"]').click();0")
    assert js(chosen) == ["claude-model-0", "low"]


TWO_HARNESSES = """const both=[{id:'dsh',label:'dsh',available:true,default:true,efforts:[]},{id:'hermes',label:'Hermes',available:true,efforts:[]}],
  models=[['deepseek-a',both],['deepseek-b',both],['deepseek-c',[both[0],{...both[1],available:false}]]];"""


@pytest.mark.parametrize("far", [False, True])
def test_picker_starts_on_the_harness_the_agent_runs_on(page, far):
    js, wait = page
    js("{" + TWO_HARNESSES + """const real=window.fetch;window.fetch=async(url,...args)=>String(url)==='/telemetry/spawn-catalog'?
        Response.json({dirs:[],naming:{adjectives:[],scientists:[],taken:[]},providers:[{id:'deepseek',label:'DeepSeek',models:models.map(([id,harnesses],i)=>({id,display_name:id,default:!i,harnesses}))}]}):
        String(url).includes('/view/spawn')?Response.json({ok:true,machine:'peer-fixture',configurable:true,launch_choices:1,
          models:models.map(([model,harnesses],i)=>({provider:'deepseek',model,label:model,default:!i,harnesses:harnesses.filter(h=>h.available)})),
          directories:[{path:'/tmp/work',label:'work',exists:true}]}):real(url,...args);
      loadSpawnMachines=async()=>{};acquireRemoteTerminalSession=async()=>({epoch:'e'});}0""")
    row = "{provider:'deepseek',locality:'cloud',model:'deepseek-b',model_id:'deepseek-b',effort:null,history_session_id:'fixture-history'}"
    if far:
        js(f"""openRemoteAgentTab({{...{row},name:'FarFixture',harness_kind:'hermes',program:'hermes',running:true,isLocal:false,act_state:'wait',
          history_binding:'bound'}},{{slug:'peer-fixture',name:'Peer Fixture'}});0""")
        wait("activeRemoteSession!==null&&remoteTabs.has(activeRemoteSession)")
    session = "activeRemoteSession" if far else "activeSession()"

    def opened(harness):
        js(f"Object.assign({"remoteTabs.get(activeRemoteSession).agent" if far else "currentAgentNamed(activeSession())"},{{...{row},running:true,harness_kind:'{harness}',program:'{harness}'}});"
           f"openModelSwitch({session},document.querySelector('.scr-head .pane-heading'));0")
        wait("!spawnModelSheet.hidden&&switchChoice()!==null&&switchChoice().value.model==='deepseek-b'")

    def choose(index):
        js(f"document.querySelectorAll('#modelChoices input')[{index}].click();0")
    chosen = "[switchChoice().value.model,switchChoice().value.harness,spawnHarnesses.querySelector('[aria-pressed=true]')?.dataset.harness]"
    opened("hermes")
    assert js(chosen) == ["deepseek-b", "hermes", "hermes"]
    choose(0)
    assert js(chosen) == ["deepseek-a", "hermes", "hermes"]
    choose(2)  # Hermes cannot run this one.
    assert js(chosen)[:2] == ["deepseek-c", "dsh"]
    choose(1)
    assert js(chosen) == ["deepseek-b", "hermes", "hermes"]
    js("spawnHarnesses.querySelector('[data-harness=dsh]').click();0")
    choose(0)
    assert js(chosen) == ["deepseek-a", "dsh", "dsh"]  # What the person picked stays.
    js("closeSpawnModal();0")
    opened("dsh")
    assert js(chosen) == ["deepseek-b", "dsh", "dsh"]
    js("closeSpawnModal();0")
    opened("hermes")
    js("closeSpawnModal();openSpawnModal();0")
    wait("selModel==='deepseek-a'")
    assert js("selHarness") == "dsh"  # A new agent still starts on the default.


def test_missing_provider_waits_unselected_until_it_arrives_and_respects_user_tab(page):
    js, wait = page
    # 1) Stale cache has only Claude while the agent is Local.
    js("""window.__hits=0;window.__replies=[];
      window.fetch=(real=>async(url,...args)=>String(url)!=='/telemetry/spawn-catalog'?real(url,...args):
        new Promise(resolve=>window.__replies.push(body=>resolve(new Response(JSON.stringify(body))))))(window.fetch);
      window.__claudeOnly={dirs:[],naming:{adjectives:[],scientists:[],taken:[]},providers:[
        {id:'claude',label:'Claude',models:[{id:'claude-only',display_name:'claude-only',default:true,efforts:['low','high'],
          harnesses:[{id:'claude-code',available:true,default:true}]}]}]};
      window.__withLocal={...window.__claudeOnly,providers:[...window.__claudeOnly.providers,
        {id:'epyc',label:'EPYC',dynamic_models:true,locality:'local',models:[
          {id:'local-dsh-model',display_name:'local-dsh-model',url_index:0,url_key:'a'.repeat(64),
            harnesses:[{id:'dsh',available:true,default:true}]}]}]};
      Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',
        provider:'anthropic',locality:'cloud',model_id:'claude-only'});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("window.__replies.length===1")
    js("window.__replies.shift()(window.__claudeOnly);0")
    wait("!spawnModelSheet.hidden&&selModel==='claude-only'")
    js("closeSpawnModal();0")

    # Now open for a Local agent while cached catalog only contains Claude.
    js("""Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',
      provider:'local',locality:'local',program:'dsh',model_id:'local-dsh-model'});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("window.__replies.length===1&&!spawnModelSheet.hidden")
    before = js("""({tab:document.querySelector('#providerTabs button[aria-pressed="true"]')?.dataset.family||null,
      selFamily,selModel,choice:switchChoice(),useDisabled:document.getElementById('spawnSwitchUse').disabled})""")
    assert before == {"tab": "local", "selFamily": "local", "selModel": None, "choice": None, "useDisabled": True}, before
    # When Local arrives, it selects Local and enables Use for Local.
    js("window.__replies.shift()(window.__withLocal);0")
    wait("selModel==='local-dsh-model'&&!document.getElementById('spawnSwitchUse').disabled")
    after = js("""({tab:document.querySelector('#providerTabs button[aria-pressed="true"]')?.dataset.family||null,
      checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      provider:switchChoice()?.value?.provider||null,model:switchChoice()?.value?.model||null})""")
    assert after == {"tab": "local", "checked": "local-dsh-model", "provider": "epyc", "model": "local-dsh-model"}, after
    js("closeSpawnModal();0")

    # 2) Repeated failures (unavailable) before recovery must not fall back to Claude.
    js("""spawnCatalogLoader.invalidate();spawnCatalogSignature=null;
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("window.__replies.length===1")
    js("window.__replies.shift()({ok:false});0")
    wait("spawnCatalog.unavailable===true||spawnCatalog.loading===true")
    js("spawnCatalog={providers:[],dirs:[],naming:{adjectives:[],scientists:[],taken:[]},stale:false,loading:false,unavailable:true};spawnCatalogSignature=null;renderProviderTabs();0")
    unavail = js("({selFamily,selModel,choice:switchChoice(),useDisabled:document.getElementById('spawnSwitchUse').disabled})")
    assert unavail == {"selFamily": "local", "selModel": None, "choice": None, "useDisabled": True}, unavail
    js("closeSpawnModal();0")

    # 3) If the user explicitly picks another tab while Local is missing, keep the user's choice when Local arrives.
    js("""spawnCatalogLoader.invalidate();spawnCatalogSignature=null;
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("window.__replies.length===1")
    js("window.__replies.shift()(window.__claudeOnly);0")
    wait("document.querySelector('#providerTabs [data-family=claude]')&&!document.querySelector('#providerTabs [data-family=claude]').disabled")
    js("document.querySelector('#providerTabs [data-family=claude]').click();0")
    wait("selFamily==='claude'&&selModel==='claude-only'")
    js("spawnCatalog={...window.__withLocal,stale:false,loading:false,unavailable:false};spawnCatalogSignature=null;renderProviderTabs(true);0")
    assert js("({selFamily,provider:switchChoice()?.value?.provider||null,model:switchChoice()?.value?.model||null})") == {
        "selFamily": "claude", "provider": "claude", "model": "claude-only"}


def test_saved_local_search_does_not_hide_switch_choice_and_filtered_out_disables_use(page):
    js, wait = page
    js(ALL_FAMILIES_CATALOG)
    js("""localStorage.setItem(SPAWN_SEARCH_STORAGE_KEY,'hermes');
      Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',
        provider:'local',locality:'local',program:'dsh',model_id:'local-dsh-model'});
      openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));0""")
    wait("window.__catalogHits===1&&!spawnModelSheet.hidden")
    time.sleep(0.08)
    opened = js("""({search:spawnModelSearch.value,
      checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      provider:switchChoice()?.value?.provider||null,model:switchChoice()?.value?.model||null,
      useDisabled:document.getElementById('spawnSwitchUse').disabled})""")
    assert opened == {"search": "", "checked": "local-dsh-model", "provider": "epyc", "model": "local-dsh-model", "useDisabled": False}, opened

    # Typing a query that hides the selected row disables Use (never sends a hidden model) and keeps New agent's saved search.
    js("spawnModelSearch.value='hermes';spawnModelSearch.dispatchEvent(new Event('input',{bubbles:true}));0")
    hidden = js("""({checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      choice:switchChoice(),useDisabled:document.getElementById('spawnSwitchUse').disabled,
      visible:[...document.querySelectorAll('#modelChoices input[name="spawnModel"]')].map(i=>i.value)})""")
    assert hidden == {"checked": None, "choice": None, "useDisabled": True, "visible": ["local-hermes-model"]}, hidden

    # Picking the visible row re-enables Use for that exact visible row.
    js("document.querySelector('#modelChoices input[value=\"local-hermes-model\"]').click();0")
    picked = js("""({checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      provider:switchChoice()?.value?.provider||null,model:switchChoice()?.value?.model||null,
      useDisabled:document.getElementById('spawnSwitchUse').disabled})""")
    assert picked == {"checked": "local-hermes-model", "provider": "epyc", "model": "local-hermes-model", "useDisabled": False}, picked

    # Switching away and back to Local in switch mode does not resurrect the saved search, and New agent still keeps it.
    js("spawnModelSearch.value='nomatch';spawnModelSearch.dispatchEvent(new Event('input',{bubbles:true}));0")
    assert js("switchChoice()===null&&document.getElementById('spawnSwitchUse').disabled===true") is True
    js("document.querySelector('#providerTabs [data-family=claude]').click();document.querySelector('#providerTabs [data-family=local]').click();0")
    assert js("spawnModelSearch.value") == ""
    js("closeSpawnModal();0")
    js("openSpawnModal();0")
    wait("spawnOverlay.classList.contains('on')&&window.__catalogHits>=2")
    js("document.querySelector('#providerTabs [data-family=local]').click();0")
    assert js("spawnModelSearch.value") == "hermes"


def test_remote_search_hiding_selected_model_disables_use(page):
    js, wait = page
    js("""window.__remoteCatalog={ok:true,machine:'peer-fixture',configurable:true,launch_choices:1,models:[
        {provider:'local',provider_label:'EPYC',locality:'local',model:'local-a',label:'Local A',url_index:0,default:true,
          harnesses:[{id:'dsh',label:'dsh',available:true,default:true,efforts:[]}]},
        {provider:'local',provider_label:'EPYC',locality:'local',model:'local-b',label:'Local B',url_index:1,
          harnesses:[{id:'dsh',label:'dsh',available:true,default:true,efforts:[]}]}],
      directories:[{path:'/tmp/work',label:'work',exists:true}]};
      loadSpawnMachines=async()=>{};
      acquireRemoteTerminalSession=async()=>({epoch:'e'});
      {const real=window.fetch;window.fetch=async(url,...args)=>String(url).includes('/view/spawn')?
        Response.json(window.__remoteCatalog):real(url,...args);}
      openRemoteAgentTab({name:'FarFixture',program:'dsh',provider:'local',locality:'local',model:'local-a',model_id:'local-a',
        running:true,isLocal:true,act_state:'wait',history_binding:'bound'},{slug:'peer-fixture',name:'Peer Fixture'});0""")
    wait("activeRemoteSession!==null&&remoteTabs.has(activeRemoteSession)")
    js("""openModelSwitch(activeRemoteSession,document.querySelector('.scr-head .pane-heading'));0""")
    wait("!spawnModelSheet.hidden&&spawnRemoteCatalog!==null&&!spawnModelSearchField.hidden")
    initial = js("""({checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      model:switchChoice()?.value?.model||null,useDisabled:document.getElementById('spawnSwitchUse').disabled})""")
    assert initial == {"checked": "0", "model": "local-a", "useDisabled": False}, initial

    # Filtering to B hides A's row: Use must disable instead of sending hidden A.
    js("spawnModelSearch.value='local-b';spawnModelSearch.dispatchEvent(new Event('input',{bubbles:true}));0")
    hidden = js("""({checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      choice:switchChoice(),useDisabled:document.getElementById('spawnSwitchUse').disabled,
      visible:[...document.querySelectorAll('#modelChoices input[name="spawnModel"]')].map(i=>i.value)})""")
    assert hidden == {"checked": None, "choice": None, "useDisabled": True, "visible": ["1"]}, hidden

    # Picking visible B re-enables Use for B; clearing search shows B checked and still valid.
    js("document.querySelector('#modelChoices input[value=\"1\"]').click();0")
    picked = js("""({checked:document.querySelector('#modelChoices input[name="spawnModel"]:checked')?.value||null,
      model:switchChoice()?.value?.model||null,urlIndex:switchChoice()?.value?.url_index,
      useDisabled:document.getElementById('spawnSwitchUse').disabled})""")
    assert picked == {"checked": "1", "model": "local-b", "urlIndex": 1, "useDisabled": False}, picked


@pytest.mark.parametrize("cockpit", ["reply-demo"], indirect=True)
def test_boundary_names_both_models_and_demo_masks_them(cockpit):  # noqa: F811
    js, wait, _ = prepare(cockpit, "codex")
    js("""window.row=(id,role,model)=>({id,kind:'text',role,model,text:id,ts:'2026-01-01T00:00:00Z'});
      OrreryConversationSource.Source.prototype.read=async(agent,{before})=>({agent,provider:'codex',mode:'cursor',has_newer:false,
        events:before?[row('past.1.0','user'),row('past.1.1','assistant','Fixture Person')]:[row('7:0','user'),row('7:1','assistant','gpt-6.2-sol')],
        before:before?null:'past.1.',after:'7:1',has_older:!before});
      conversationView.close();conversationView.open();0""")
    line = "document.querySelector('.conversation-switched')"
    wait(f"{line}!==null&&!{line}.textContent.includes('Fixture Person')")
    assert js(f"document.querySelectorAll('.conversation-switched').length===1&&{line}.nextElementSibling.dataset.eventId") == "7:0"
    assert js(f"{line}.textContent").endswith(" → gpt-6.2-sol")
    # Before the first reply on the new model, the list can still name the earlier one.
    js("""{const read=OrreryConversationSource.Source.prototype.read,model=currentAgentNamed(activeSession()).model='same-model';
      OrreryConversationSource.Source.prototype.read=async(agent,at)=>{const page=await read(agent,at);
        return {...page,events:page.events.map(event=>({...event,model:event.id==='past.1.1'?model:undefined}))}}}
      conversationView.close();conversationView.open();0""")
    wait("document.querySelectorAll('.conversation-panel [data-event-id]').length===4")
    assert js(f"{line}===null")


def test_split_heading_switches_its_own_agent(cockpit):  # noqa: F811
    js, _, client = setup(cockpit, 2)
    js("currentAgents.forEach(agent=>Object.assign(agent,{running:true,model:'gpt-6.2-sol',history_session_id:'fixture'}));refreshPaneHeadings()")
    x, y = js("""(()=>{const r=document.querySelector('.split-cell[data-session=ReviewFixture] .pane-model').getBoundingClientRect();
      return [r.left+r.width/2,r.top+r.height/2]})()""")
    for action in ("mousePressed", "mouseReleased"):
        client.call("Input.dispatchMouseEvent", type=action, button="left", clickCount=1, x=x, y=y)
    assert js("[activeSession(),spawnSwitch?.session]") == ["ReviewFixture"] * 2


def test_a_longer_conversation_is_sent_once_more_and_anything_else_stops(page):
    js, wait = page
    js("pick()")
    js("type('Next step');sendPrompt();0")
    wait("S.length===2")
    js("finish({ok:false,error:'More messages now',count_only:true,seen:'s2'})")
    wait("S.length===3")
    assert js("[S[2].seen,S[2].message,said().startsWith('Switching to')]") == ["s2", "Next step", True]
    js("finish({ok:false,error:'More messages again',count_only:true,seen:'s3'})")
    wait("said()==='More messages again'")
    assert js("S.length===3&&promptInput.value==='Next step'")
    js("document.querySelector('.switch-action').click();pick()")
    js("sendPrompt();0")
    wait("S.length===5")
    js("finish({ok:false,error:'The session changed. Refresh to continue'})")
    wait("said()==='The session changed. Refresh to continue'")
    assert js("S.length===5&&promptInput.value==='Next step'")


def test_a_waiting_message_is_not_replaced_by_choosing_again(page):
    js, wait = page
    js("currentAgentNamed(activeSession()).history_session_id='fixture-history';act('work');pick()")
    js("type('After that');sendPrompt();openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'))")
    assert js("spawnOverlay.classList.contains('on')") is False
    js("act('question')")
    assert js("S.length") == 1
    js("act('wait')")
    wait("S.length===2")
    assert js("S[1].message") == "After that"


def test_an_answer_to_a_question_is_not_a_switch(page):
    js, _ = page
    js("pick()")
    js("act('question')")
    assert js("[modelSwitch.holds(activeSession()),modelSwitch.empty(activeSession())]") == [False, False]
    js("type('Option A');sendPrompt();0")
    assert js("S.length") == 1


def test_an_answer_to_an_approval_is_not_a_switch(page):
    js, _ = page
    js("pick()")
    js("act('ask')")
    assert js("[modelSwitch.holds(activeSession()),modelSwitch.empty(activeSession())]") == [False, False]
    js("type('Yes');sendPrompt();0")
    assert js("S.length") == 1


@pytest.mark.parametrize("state", ["ask", "question"])
def test_a_usage_limit_screen_switches_with_the_next_message(page, state):
    js, wait = page
    js(f"""Object.assign(currentAgentNamed(activeSession()),{{running:true,act_state:'{state}',
      stall_reason_code:'usage_limit',model:'claude-opus-5-5'}});modelSwitch.observe({{}});0""")
    assert js("said()") == "Usage limit reached Switch model"
    js("pick()")
    assert js("said()") == ("Next gpt-6.2-sol Last 32 of 41 messages go to OpenAI "
                            "Releases 2 file reservations No approval prompts")
    assert js("[modelSwitch.holds(activeSession()),modelSwitch.empty(activeSession())]") == [True, True]
    js("type('Next step');sendPrompt();0")
    wait("S.length===2")
    assert js("S[1]") == {"provider": "codex", "model": "gpt-6.2-sol", "message": "Next step", "seen": "s1"}
    assert js("promptInput.value===''&&/^Switching to gpt-6.2-sol, 0:0/.test(said())")
    js("finish({ok:true,changes:[]})")
    wait("!modelSwitch.busy(activeSession())")
    js("Object.assign(currentAgentNamed(activeSession()),{act_state:'wait',model:'gpt-6.2-sol',stall_reason_code:null});modelSwitch.observe({});0")
    wait("said()===''")


def test_a_message_sent_while_checking_waits_for_the_confirmation(page):
    js, wait = page
    js("""{const real=window.fetch;window.fetch=(url,...args)=>{
        if(String(url)!=='/telemetry/session-action')return real(url,...args);
        const {value,expected}=JSON.parse(args[0].body);
        if(!value.check_only)return real(url,...args);
        S.push(value);window.EXPECTED=expected;
        return new Promise(done=>{window.releaseCheck=()=>done(new Response(JSON.stringify(answer)));});};}
      Object.assign(currentAgentNamed(activeSession()),{running:true,act_state:'ask',
        stall_reason_code:'usage_limit',model:'claude-opus-5-5'});modelSwitch.observe({});0""")
    js("void pick()")
    wait("S.length===1&&said().includes('…')")
    js("type('Next step');sendPrompt();0")
    assert js("[S.length,packets.filter(p=>p.type==='submit-prompt').length,promptInput.value]") == [1, 0, "Next step"]
    js("releaseCheck()")
    wait("S.length===1&&!said().includes('…')&&said().startsWith('Next gpt-6.2-sol Last 32 of 41')")
    assert js("promptInput.value") == "Next step"
    js("sendPrompt();0")
    wait("S.length===2")
    assert js("S[1]") == {"provider": "codex", "model": "gpt-6.2-sol", "message": "Next step", "seen": "s1"}
    wait("/^Switching to gpt-6.2-sol, 0:0/.test(said())")
    js("finish({ok:true,changes:[]})")
    wait("!modelSwitch.busy(activeSession())")
    js("Object.assign(currentAgentNamed(activeSession()),{act_state:'wait',model:'gpt-6.2-sol',stall_reason_code:null});modelSwitch.observe({});0")
    wait("said()===''")


def test_a_message_sent_while_checking_stays_when_the_check_fails(page):
    js, wait = page
    js("""{const real=window.fetch;window.fetch=async(url,...args)=>{
        if(String(url)!=='/telemetry/session-action')return real(url,...args);
        const {value,expected}=JSON.parse(args[0].body);
        if(!value.check_only)return real(url,...args);
        S.push(value);window.EXPECTED=expected;
        await new Promise(done=>{window.failCheck=done;});
        return new Response(JSON.stringify({ok:false,error:'Check failed'}),{status:409});};}
      Object.assign(currentAgentNamed(activeSession()),{running:true,act_state:'ask',
        stall_reason_code:'usage_limit',model:'claude-opus-5-5'});modelSwitch.observe({});0""")
    js("void pick()")
    wait("S.length===1&&said().includes('…')")
    js("type('Next step');sendPrompt();0")
    assert js("[S.length,packets.filter(p=>p.type==='submit-prompt').length,promptInput.value]") == [1, 0, "Next step"]
    js("failCheck()")
    wait("said()==='Check failed'")
    assert js("[S.length,promptInput.value,promptUnconfirmed.hidden]") == [1, "Next step", True]


def test_a_reload_returns_each_message_to_its_own_agent(page):
    js, _ = page
    js("act('work');pick()")
    js("type('Mine');sendPrompt();window.dispatchEvent(new PageTransitionEvent('pagehide'))")
    js("""window.who='Someone';window.GOT=[];window.again=OrreryModelSwitch.mount({host:document.createElement('div'),input:promptInput,active:()=>who,
      agentOf:currentAgentNamed,restore:(text,key)=>GOT.push([text,key]),onChange(){}});again.paint()""")
    assert js("GOT") == []
    js("who=activeSession();again.paint();again.paint()")
    assert js("GOT.length===1&&GOT[0][0]==='Mine'&&GOT[0][1]===who&&S.length===1&&sessionStorage.getItem('oc-switch-reloaded')===null")


def test_a_lost_answer_keeps_the_text_and_asks_before_sending_it_again(page):
    js, wait = page
    js("pick()")
    js("type('Next step');sendPrompt();0")
    wait("S.length===2")
    js("lose()")
    wait("promptInput.value==='Next step'&&!promptUnconfirmed.hidden")
    js("document.querySelector('.switch-action').click();sendPrompt()")
    assert js("S.length===2&&promptInput.value==='Next step'&&!promptUnconfirmed.hidden")
    js("pick()")
    js("sendPrompt();0")
    assert js("new Promise(done=>setTimeout(()=>done(S.filter(value=>value.message).length),300))") == 1
    js("promptUnconfirmedAgain.click();0")  # Back to draft: this button never sends.
    assert js("new Promise(done=>setTimeout(()=>done(S.filter(value=>value.message).length),300))") == 1
    js("sendPrompt();0")
    wait("S.filter(value=>value.message).length===2")


def test_what_changes_stays_readable_in_a_narrow_pane(page):
    js, wait = page
    js("answer.changes.push({code:'no_sandbox'});document.querySelector('.prompt-card').style.width='430px';pick()")
    wait("said().includes('No sandbox')")
    assert js("""(()=>{const card=document.querySelector('.prompt-card').getBoundingClientRect();
      return [...document.querySelectorAll('.switch-line>*')].every(node=>{const r=node.getBoundingClientRect();
        return r.width>10&&r.right<=card.right&&node.scrollWidth<=node.clientWidth+1})})()""") is True


def test_the_real_endpoint_takes_what_the_page_sends(page, agent):  # noqa: F811
    """The answers above are made up. Here every request of the page goes through desktop_action."""
    js, wait = page
    js("""{const real=window.fetch;window.OUT=[];window.fetch=(url,...args)=>String(url)!=='/telemetry/session-action'?real(url,...args)
      :new Promise(done=>OUT.push({body:args[0].body,done:(status,text)=>done(new Response(text,{status}))}))}""")

    def relay():
        deadline = time.monotonic() + 5
        while not js("OUT.length") and time.monotonic() < deadline:
            time.sleep(.03)
        body = {**json.loads(js("OUT[0].body")), "session": NAME}

        async def post():
            app = web.Application()
            app[ACTIONS_KEY] = agent.actions
            app.router.add_post("/telemetry/session-action", desktop_action)
            async with test_utils.TestClient(test_utils.TestServer(app)) as client:
                answer = await client.post("/telemetry/session-action", json=body)
                return answer.status, await answer.text()
        status, text = asyncio.run(post())
        js(f"OUT.shift().done({status},{json.dumps(text)});0")
        return status, body["value"]

    assert agent.row()["session_action_revision"]
    js("void pick()")
    assert relay()[0] == 200
    wait("said().includes('No approval prompts')")
    js("type('Next step');sendPrompt();0")
    status, value = relay()
    assert status == 200 and value["seen"] and value["message"] == "Next step"
    wait("said()===''")
    assert [path for path, _ in agent.writes()][-1] == "/api/switch" and "Next step" in agent.writes()[-1][1]["task"]


def test_an_earlier_unconfirmed_mark_does_not_stay_on_a_switch(page):
    js, wait = page
    js("promptInput.value='Earlier';markUnconfirmedSend('Earlier',[{name:activeSession()}]);pick()")
    assert js("promptUnconfirmed.hidden") is False
    js("type('Next step');sendPrompt();0")
    wait("S.length===2")
    during = js("promptUnconfirmed.hidden")
    js("finish({ok:false,error:'It is back on its earlier conversation'})")
    wait("said()==='It is back on its earlier conversation'")
    assert [during, js("promptUnconfirmed.hidden"), js("promptInput.value")] == [True, True, "Next step"]
