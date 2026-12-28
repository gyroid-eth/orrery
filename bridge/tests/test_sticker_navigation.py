"""Check the desktop sticker event through the cockpit and Reader, offline."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

import pytest

from conversation_history import codex_event
from conversation_readers import normalize
from test_conversation_review_regressions import cockpit, open_agents_fixture


BRIDGE = Path(__file__).resolve().parents[1]


def between(text, start, end):
    at = text.index(start)
    return text[at:text.index(end, at)]


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class StickerNavigation(unittest.TestCase):
    def test_sticker_reader(self):
        cockpit = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
        reader = (BRIDGE / "conversation_view.js").read_text(encoding="utf-8")
        # Use the production navigation functions with in-memory pane and DOM
        # boundaries. No app, active terminal or desktop permissions required.
        program = "\n".join([
            "const assert = require('node:assert/strict');",
            between(cockpit, "function agentHasNoTerminal(", "function jumpToAgent("),
            between(reader, "const referenceCards=new WeakMap", "function referenceCard("),
            "const conversationView=(()=>{",
            between(cockpit, "return Object.freeze({ready:ensure,", "})();"),
            "})();",
            """
            let active='Local', currentAgents=[{name:'Local'}], opened=true, presented=true,
                busy=false, generation=0, agent='Local', contextKey='recording', userScrolling=false,
                before='older', hasOlder=true, retainedBytes=0, MAX_BYTES=300, MAX_EVENTS=100,
                referenceCount=0, focused=0, reads=0, opens=0, available=true, resolveKind='focus',
                pendingJump=null, pendingJumpSince=0, pendingJumpReader=false, paneWindowSelection=null,
                scrMachine=null, activeRemoteSession=null, pendingStageSession=null, warnings=[];
            let raised=0, ready=true, tails=0;
            const latest={click:()=>tails++};
            const soloSession=null;
            const window={__TAURI__:{window:{getCurrentWindow:()=>({
              unminimize:()=>raised++,show:()=>raised++,setFocus:()=>raised++})}}};
            const destination={session:agent,eventID:'42',eventTime:'2026-01-02T12:00:00Z'};
            const remoteTabs=new Map(), paneWindows=new Map(), availableSessions=new Map(),
                  attachedSessions=new Set(), requestedSessions=new Set(), toolGroupFor=new Map(),
                  events=new Map(), rows=new Map();
            const panel={querySelectorAll:()=>[]}, CSS={escape:s=>s};
            const eventsEl={querySelector:s=>rows.get(s.split('"')[1])};
            const scroll={scrollTop:0,getBoundingClientRect:()=>({top:10})};
            const row={dataset:{eventId:'42'},focus:()=>focused++,getBoundingClientRect:()=>({top:100}),
              classList:{add:key=>{assert.equal(key,'conversation-reference-target');referenceCount++},remove(){}}};
            const event={id:'42',ts:destination.eventTime,role:'assistant',kind:'text'};
            function showToast(text){warnings.push(text)}
            function panesInSession(){return []}
            function resolveJump(){return {kind:resolveKind}}
            function activeSession(){return active}
            function focusSession(name){active=name}
            function getContext(){return {name:agent}}
            function fingerprint(){return contextKey}
            function enabled(){return available}
            function userScroll(){} function position(){} function remember(){}
            async function ensure(){if(!ready)return null;return {open:()=>opens++,openState:()=>opened,revealSticker}}
            async function loadEarlier(){
              reads++;events.set('42',event);rows.set('42',row);hasOlder=false;return true;
            }
            const tick=()=>new Promise(done=>setImmediate(done));
            (async()=>{
              for(const name of ['Unknown','../Local',''])openStickerReader({session:name});
              availableSessions.set(agent,{});
              remoteTabs.set(agent,{});openStickerReader(destination);remoteTabs.clear();
              currentAgents[0].cmd='codex-app';openStickerReader(destination);delete currentAgents[0].cmd;
              assert.equal(warnings.length,5);assert.equal(opens,0);
              openStickerReader({session:agent});await tick();
              assert.equal(opens,1);assert.equal(focused,0);assert.equal(raised,3);
              let release;initialRead=new Promise(done=>{release=done});
              openStickerReader(destination);await tick();
              assert.equal(reads,0);release();await tick();
              assert.equal(reads,1);assert.equal(focused,1);assert.equal(referenceCount,1);
              assert.equal(scroll.scrollTop,68);
              openStickerReader({...destination,eventTime:'2025-01-02T12:00:00Z'});await tick();
              event.role='user';openStickerReader(destination);await tick();event.role='assistant';
              openStickerReader({...destination,eventID:'missing'});await tick();
              assert.equal(focused,1);assert.equal(warnings.length,9);
              initialRead=new Promise(done=>{release=done});
              openStickerReader(destination);await tick();generation++;release();await tick();
              assert.equal(focused,1);
              const prior=raised;active='Other';
              available=false;openStickerReader(destination);await tick();
              assert.equal(active,'Other');assert.equal(raised,prior);assert.equal(focused,1);
              available=true;ready=false;openStickerReader(destination);await tick();
              assert.equal(active,'Other');assert.equal(raised,prior);
              ready=true;openStickerReader(destination);availableSessions.clear();await tick();
              assert.equal(active,'Other');assert.equal(raised,prior);
              openStickerReader(destination);await tick();
              assert.equal(pendingJump,null);assert.equal(raised,prior);
              availableSessions.set(agent,{});resolveKind='wait';openStickerReader(destination);await tick();
              assert.equal(pendingJumpReader,destination);assert.equal(pendingJump,agent);
              assert.equal(active,'Other');assert.equal(raised,prior);
              // Existing in-Reader quote buttons share the scroll path.
              const button={getAttribute(){},setAttribute(){},removeAttribute(){}};
              await jumpReference(button,{id:'42'});assert.equal(focused,2);
              events.clear();rows.clear();hasOlder=true;before='older';
              const moment={session:agent,eventID:'sticker:moment:v1',eventTime:'2026-01-02T12:00:03Z'};
              for(const [id,role,kind,ts] of [
                ['43','user','text','2026-01-02T12:00:01Z'],
                ['44','assistant','tool','2026-01-02T12:00:02Z'],
                ['45','assistant','text','2026-01-02T12:00:04Z'],
                ['46','assistant','text','invalid']]){
                events.set(id,{id,role,kind,ts});rows.set(id,{...row,dataset:{eventId:id}});
              }
              assert.equal(await revealSticker(moment),true);
              assert.equal(reads,2);assert.equal(referenceFlash,row);
              const priorTails=tails;
              assert.equal(await revealSticker({...moment,eventTime:'2025-01-01T00:00:00Z'}),false);
              assert.equal(tails,priorTails+1);
              assert.equal(referenceFlash,null);
              clearReferenceFlash();
            })().catch(e=>{console.error(e);process.exitCode=1});
            """,
        ])
        result = subprocess.run(["node", "-"], input=program, text=True,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


@pytest.mark.parametrize("cockpit", [False, "reply-demo"], indirect=True)
@pytest.mark.parametrize("program", ["claude", "codex", "dsh", "hermes", "agy"])
def test_sticker_moment_across_history_pages(cockpit, program):
    ts = "2026-01-02T12:00:00Z"
    text = "Which report should we use?"
    message = dict(role="assistant", content=text)
    if program == "codex":
        item = dict(type="response_item", timestamp=ts, payload=dict(type="message", **message))
        event = codex_event(json.dumps(item).encode(), 42)
    else:
        item = {
            "claude": dict(sessionId="fixture", type="assistant", message=message, timestamp=ts),
            "dsh": dict(type="assistant/message", time=1767355200000, data=dict(message=message)),
            "hermes": dict(timestamp=1767355200, **message),
            "agy": dict(step_index=42, type="PLANNER_RESPONSE", source="MODEL", status="DONE",
                        created_at=ts, content=text),
        }[program]
        event = normalize(item, "antigravity" if program == "agy" else program, "fixture")[0][1]
        event["id"] = "42"
    assert event["ts"] == ts
    js, wait = open_agents_fixture(cockpit, {"ReviewFixture": program})
    js("""window.olderReads=0;
        OrreryConversationSource.Source.prototype.read=async(name,{before,after})=>{
          if(before)olderReads++;
          return {agent:name,mode:'cursor',before:before?'start':'older',after:'end',has_older:!before,
            events:after?[]:before?[""" + json.dumps(event) + """]:Array.from({length:80},(_,i)=>({
              id:String(i+100),ts:'2026-01-02T12:01:00Z',role:'assistant',kind:'text',text:'Later report '+i}))};
        };
        openFixtureAgent('ReviewFixture');finishAgentAttach('ReviewFixture',901);
        openStickerReader({session:'ReviewFixture',eventID:'sticker:moment:v1',eventTime:'2026-01-02T12:00:01Z'})""")
    wait("document.querySelector('.conversation-reference-target')?.dataset.eventId==='42'")
    assert js("olderReads") == 1
    js("openStickerReader({session:'ReviewFixture'})")
    wait("!document.querySelector('.conversation-reference-target') && "
         "document.body.innerText.includes('The original message is not available in this Reader.')")
    assert js("(()=>{const s=document.querySelector('.conversation-scroll');"
              "return s.scrollHeight-s.scrollTop-s.clientHeight<2})()")


if __name__ == "__main__":
    unittest.main()


@pytest.mark.parametrize("cockpit", ["reply-demo"], indirect=True)
def test_peer_sticker_reader(cockpit):
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    wait("!peerSnapshotPending")
    js('''localStorage.setItem('oc-term-default-view','terminal');
      pollPeerSnapshot=()=>{};
      OrreryPeerFixture.setEnabled(true);
      const machine=(peer_id,isLocal=false)=>({peer_id,isLocal,slug:peer_id.toLowerCase(),
        id:'peer-'+peer_id,mail_instance_id:'peer-'+peer_id,connection:{state:'connected',directory_stale:false}});
      const agent=({peer_id,isLocal,id:machine_id,mail_instance_id},id)=>({
        name:'Example',peer_id,isLocal,machine_id,mail_instance_id,id,agent_id:id,running:true});
      window.machineFixture=machine('Lab');
      window.agentFixture=agent(machineFixture,'2');
      window.caseTwin=machine('lab');
      const local=machine('Home',true),other=machine('Other');
      peerLatestSnapshot={configured:true,synthetic:false,machines:[local,other,machineFixture],
        agents:[agent(local,'1'),agent(other,'3'),agentFixture]};
      peerSnapshotCurrent=true;
      window.peerReads=[];
      const originalFetch=window.fetch;
      window.fetch=async(url,...args)=>{
        if(String(url).startsWith('/telemetry/peer-relay/lab/view/conversation')){
          peerReads.push(url);
          if(url.includes('/preview?'))return Response.json({ok:true,kind:'text',label:'notes.txt',text:'Remote note'});
          return Response.json({ok:true,events:[{id:'1',role:'assistant',kind:'tool',shown:true,
            text:'mcp__orrery_mail__show_files',files:[{label:'notes.txt',kind:'file',ref:'3'.repeat(32)}]}]});
        }
        return originalFetch(url,...args);
      };
      window.warnings=[];
      window.windowEvents=[];
      window.__TAURI__={window:{getCurrentWindow:()=>({
        unminimize:()=>windowEvents.push('restore'),show:()=>windowEvents.push('show'),
        setFocus:()=>windowEvents.push('focus')})}};
      showToast=msg=>{windowEvents.push('toast');warnings.push(msg)};
      jumpToSessionTarget=()=>{throw Error('local navigation')};
      window.clickPeer=()=>openStickerReader({peerSender:'Example@Lab'});
    ''')
    assert js("OrreryDemo.on")
    js('''(async()=>{
      await openStickerReader({peerSender:'Example@Lab',session:'Example'});
      await openStickerReader({peerSender:'Example@lab'});
      peerLatestSnapshot.machines.push(caseTwin);await clickPeer();peerLatestSnapshot.machines.pop();
      machineFixture.slug='other';await clickPeer();machineFixture.slug='lab';
      peerLatestSnapshot.agents.pop();await clickPeer();peerLatestSnapshot.agents.push(agentFixture);
      delete agentFixture.running;await clickPeer();agentFixture.running=true;
      const conn=machineFixture.connection;
      delete machineFixture.connection;await clickPeer();machineFixture.connection=conn;
      delete conn.directory_stale;await clickPeer();
      conn.directory_stale=true;await clickPeer();conn.directory_stale=false;
      delete conn.state;await clickPeer();conn.state='connected';
      peerLatestSnapshot.agents.push({...agentFixture});await clickPeer();peerLatestSnapshot.agents.pop();
      machineFixture.connection.state='offline';await clickPeer();machineFixture.connection.state='connected';
      peerSnapshotPending++;await clickPeer();peerSnapshotPending--;
      const pending=clickPeer();peerLatestSnapshot={...peerLatestSnapshot};await pending;
      localStorage.setItem('oc-term-conversation-enabled','0');await clickPeer();
      localStorage.setItem('oc-term-conversation-enabled','1');
    })()''')
    assert js("warnings.length===15 && !remoteTabs.size && !peerReads.length"), js("warnings")
    assert js("windowEvents") == ["restore", "show", "focus", "toast"] * 15
    js("document.body.insertAdjacentHTML('beforeend','<div id=sticker-root></div>')")
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    js("""window.clicks=[];
      OrreryStickers.onEvent=ev=>{if(ev.type==='open_reader')clicks.push(ev.id)};
      OrreryStickers.render({oneList:true,items:[true,false].map((available,i)=>({
        agent:'Peer Mail',text:'Review?',id:'peer'+i,forwardedFrom:'Example@Lab',
        verifiedPeer:available,replyReady:false,attachmentsEnabled:false,readerAvailable:available
      }))});
      for(const id of ['peer0','peer1']){
        OrreryStickers.toggleExpand(id);
        document.querySelector('[data-id="'+id+'"] .sticker-relay-btn').click();
      }""")
    assert js("clicks") == ["peer0"]
    assert js("!document.querySelector('[data-id=peer0] textarea')")
    js("OrreryStickers.enablePeerReply('peer0')")
    assert js("""(()=>{
      const S=OrreryStickers,replies=[];
      S.onEvent=ev=>{if(ev.type==='reply')replies.push(ev.text)};
      S.toggleExpand('peer0');
      const card=document.querySelector('[data-id="peer0"]');
      const input=card.querySelector('textarea');
      input.value='Original draft';
      input.dispatchEvent(new Event('input'));
      const enter=opts=>input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',...opts}));
      enter({shiftKey:true});
      enter({isComposing:true});
      enter({});
      S.setReplyStatus('peer0','unavailable');
      const kept=input.value;
      enter({});
      return [replies,kept,card.querySelector('.sticker-attach-btn').style.display,
              !!document.querySelector('[data-id="peer1"] textarea')];
    })()""") == [["Original draft"] * 2, "Original draft", "none", False]
    js("clickPeer()")
    assert js("activeSession()==='Example@lab' && remoteTabs.size===1"), js("warnings")
    wait("document.querySelector('.screen').classList.contains('conversation-open')")
    wait("Boolean(document.querySelector('.conversation-file[data-ref-id]'))")
    assert js("peerReads") == ["/telemetry/peer-relay/lab/view/conversation?name=Example"]
    js("document.querySelector('.conversation-file[data-ref-id]').click()")
    wait("document.querySelector('.conversation-preview-content')?.textContent.includes('Remote note')")
    assert "/telemetry/peer-relay/lab/view/conversation/preview?name=Example&ref=" + "3"*32 in js("peerReads")
    js("window.originalTab=remoteTabs.get('Example@lab');clickPeer()")
    assert js("warnings.length===15 && remoteTabs.size===1 && remoteTabs.get('Example@lab')===originalTab"
              " && originalTab.agent===agentFixture && activeSession()==='Example@lab'"), js("warnings")
    # Upgrade the live snapshot while the old peer's Reader tab is open.
    # The machine key stays stable, while relay targets use the real Mail ID.
    assert js("""(async()=>{
      const instance='abcdef01-2345-4678-9abc-def012345678',peerSender='Example@Lab';
      if(await peerStickerPin(peerSender,2))return 'legacy identity accepted';
      const nextMachine={...machineFixture,mail_instance_id:instance};
      const nextAgent={...agentFixture,mail_instance_id:instance,party_key:'v1:'+instance+':2',
        party:{v:1,mail_instance_id:instance,agent_id:'2'},program:'codex'};
      peerLatestSnapshot={...peerLatestSnapshot,
        machines:peerLatestSnapshot.machines.map(m=>m===machineFixture?nextMachine:m),
        agents:peerLatestSnapshot.agents.map(a=>a===agentFixture?nextAgent:a)};
      OrreryPeerFixture.setLiveSnapshot(peerLatestSnapshot);
      refreshOpenRemoteTabsFromSnapshot();
      if(originalTab.agent.mail_instance_id!==instance)return 'stale tab';
      await clickPeer();
      const tab=remoteTabs.get('Example@lab');
      if(tab!==originalTab||tab.agent.machine_id!=='peer-Lab'||tab.agent.mail_instance_id!==instance)
        return 'tab identity changed';
      const previous=window.fetch,ready=[],targets=[],calls=[];
      window.fetch=async(url,opts)=>{
        if(!String(url).startsWith('/telemetry/peer-relay/lab/view/terminal'))return previous(url,opts);
        const op=url.split('/').pop();
        calls.push(op);
        if(op==='targets')targets.push(JSON.parse(opts.body));
        const target={name:'Example',choice:'pane',revision:'revision',mail_instance_id:instance,mail_agent_id:2};
        return Response.json({terminal:{enabled:true,epoch:'epoch',supported:'fresh-managed-pane'},
          targets:{epoch:'epoch',targets:[target],truncated:false},preview:{epoch:'epoch',target}}[op]);
      };
      window.__TAURI__.core={invoke:async(cmd,args)=>{
        if(cmd==='sticker_show')return {status:'shown',windowLabel:'stack'};
        if(cmd==='sticker_peer_ready')ready.push(args.requestId);
      }};
      const id='s'+'a'.repeat(32);
      await receiveStickerDisplay({request:'verified',nonce:'a'.repeat(64),
        sender:{name:'Example',id:2,instance:'',peer_label:'Lab'},question:'Review?'});
      const probe=await macPeerStickerReply({requestId:id,peerSender,question:'Review?'});
      return [probe.status,ready,calls,targets,OrreryDemo.on];
    })()""") == ["ready", ["s" + "a"*32], ["terminal", "targets", "preview"],
                 [{"epoch": "epoch", "name": "Example", "mail_instance_id": "abcdef01-2345-4678-9abc-def012345678", "mail_agent_id": 2}], True]
    # The Windows sticker window keeps its enabled reply button while the main page reloads.
    assert js("""(async()=>{
      const id='s'+'a'.repeat(32), S=OrreryStickers, sent=[];
      stickerRecords.clear();
      relayRemotePrompt=async(tab,{draft,referencePrefix})=>{
        sent.push([tab.name,draft,referencePrefix]);return {ok:true,receipt:{publish(){}}};
      };
      let answer;
      S.onEvent=ev=>{
        if(ev.type==='reply')answer=receiveStickerReply({id,requestId:id,text:ev.text,
          agent:null,route:null,question:'Review?',files:[]});
      };
      S.render({oneList:true,items:[{id,text:'Review?',agent:'Peer Mail',forwardedFrom:'Example@Lab',
        verifiedPeer:true,replyReady:true,attachmentsEnabled:false}]});
      S.toggleExpand(id);
      document.querySelector('[data-id="'+id+'"] .sticker-ok-btn').click();
      return [await answer,sent];
    })()""") == ['accepted', [['Example', 'OK', '[Sticker] Review?\n\n']]]



def test_ok_sends_one_ordinary_reply(cockpit):
    js, wait, *_ = cockpit
    js("document.body.insertAdjacentHTML('beforeend','<div id=sticker-root></div>')")
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    assert js("""(()=>{
      const S=OrreryStickers,sent=[];
      S.onEvent=ev=>{if(ev.type==='reply')sent.push([ev.id,ev.text])};
      S.render({oneList:true,items:['a','b'].map(id=>({id,text:'Start?',agent:'Example'}))});
      S.toggleExpand('a');
      const part=q=>document.querySelector('[data-id="a"] '+q),ok=part('.sticker-ok-btn'),field=part('textarea');
      const click=detail=>ok.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,detail}));
      click(2);const double=sent.length;
      const type=text=>{field.value=text;field.dispatchEvent(new Event('input'))};
      type('Draft');ok.click();const draft=[ok.disabled,field.value,sent.length];
      type('');click(1);click(1);const sending=[ok.disabled,field.value];
      S.setReplyStatus('a','unavailable');
      return {double,draft,sending,sent,kept:field.value,retry:!part('.sticker-send-btn').disabled};
    })()""") == {"double": 0, "draft": [True, "Draft", 0], "sending": [True, "OK"], "sent": [["a", "OK"]],
                 "kept": "OK", "retry": True}


def test_only_the_written_form_becomes_choices(cockpit):
    js, *_ = cockpit
    js("document.body.insertAdjacentHTML('beforeend','<div id=sticker-root></div>')")
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    cases = json.loads((BRIDGE / "tests/fixtures/sticker_choices.json").read_text(encoding="utf-8"))
    for case in cases:
        want = None if case["list"] is None else {key: case[key] for key in ("many", "list", "before")}
        assert js("OrreryStickers.choices(%s)" % json.dumps(case["detail"])) == want, case["detail"]


def test_choices_answer_like_a_written_reply(cockpit):
    js, wait, *_ = cockpit
    js("document.body.insertAdjacentHTML('beforeend','<div id=sticker-root></div>')")
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    assert js("""(()=>{
      const S=OrreryStickers,sent=[];
      S.onEvent=ev=>{if(ev.type==='reply')sent.push(ev.text)};
      S.render({oneList:true,items:[
        {id:'one',text:'Merge?',agent:'Example',detail:'Tests passed. Pick one: Merge | Wait'},
        {id:'any',text:'Which?',agent:'Example',detail:'Pick any: Tests | Docs | Mac app'},
        {id:'far',text:'Merge?',agent:'Peer Mail',forwardedFrom:'Example@lab',detail:'Pick one: Merge | Wait'}]});
      const part=(id,q)=>document.querySelector(`[data-id="${id}"] ${q}`),all=(id,q)=>[...document.querySelectorAll(`[data-id="${id}"] ${q}`)];
      const type=(id,text)=>{const f=part(id,'textarea');f.value=text;f.dispatchEvent(new Event('input'))};
      const click=(el,detail=1)=>el.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,detail}));
      const out={};
      S.toggleExpand('one');
      let [merge,later]=all('one','.sticker-choice');
      out.shown=[part('one','.sticker-detail').textContent,part('one','.sticker-ok-btn'),merge.textContent,later.textContent];
      click(merge,2);
      type('one','after 18:00');out.also=!part('one','.sticker-also').hidden;
      click(merge);click(later);
      out.locked=[merge.disabled,merge.classList.contains('is-chosen'),later.classList.contains('is-chosen'),part('one','textarea').value];
      S.setReplyStatus('one','unavailable');
      out.again=[merge.disabled,merge.classList.contains('is-chosen'),part('one','textarea').value];
      click(later);S.setReplyStatus('one','unknown');out.unknown=all('one','.sticker-choice').every(e=>e.disabled);
      S.toggleExpand('any');
      const any=all('any','.sticker-choice'),arrow=part('any','.sticker-send-btn');
      out.empty=arrow.disabled;
      for(const n of [2,1,0,1])click(any[n]);
      out.count=[arrow.dataset.picks,any.map(e=>e.getAttribute('aria-checked')).join(),arrow.title.startsWith('Send 2 choices')];
      S.render({oneList:true,selected:'any',items:[{id:'any',text:'Which?',agent:'Example',detail:'Pick any: Tests | Docs | Mac app'},
        {id:'far',text:'Merge?',agent:'Peer Mail',forwardedFrom:'Example@lab',verifiedPeer:true,detail:'Pick one: Merge | Wait'}]});
      out.kept=all('any','.is-chosen').length;
      click(part('any','.sticker-send-btn'));click(part('any','.sticker-send-btn'));
      out.far=[part('far','.sticker-detail').textContent,all('far','.sticker-choice').length];
      S.enablePeerReply('far');
      out.farReady=[part('far','.sticker-detail'),all('far','.sticker-choice').length];
      return {...out,sent};
    })()""") == {
        "shown": ["Tests passed.", None, "Merge", "Wait"], "also": True,
        "locked": [True, True, False, "after 18:00"], "again": [False, False, "after 18:00"], "unknown": True,
        "empty": True, "count": ["2", "true,false,true", True], "kept": 2,
        "far": ["Pick one: Merge | Wait", 0], "farReady": [None, 2],
        "sent": ["Merge\n\nafter 18:00", "Wait\n\nafter 18:00", "Tests\nMac app"]}


def test_choices_stay_under_the_pointer(cockpit):
    js, wait, *_ = cockpit
    css, code = ((BRIDGE.parent / "app/sticker-win" / name).read_text(encoding="utf-8") for name in ("stickers.css", "stickers.js"))
    js("document.body.innerHTML='<style>'+%s+'</style><div id=sticker-root class=sticker-stage></div>'" % json.dumps(css))
    js(code)
    assert js("""(async()=>{
      const S=OrreryStickers,sent=[],pause=ms=>new Promise(r=>setTimeout(r,ms));
      S.onEvent=e=>{if(e.type==='reply')sent.push(e.text)};
      S.render({oneList:true,items:[{id:'one',text:'Merge?',agent:'Example',detail:'Tests passed. Pick one: Merge | Wait'}]});
      S.toggleExpand('one');await pause(900);
      const all=()=>[...document.querySelectorAll('[data-id=one] .sticker-choice')],tops=()=>[...all().map(e=>Math.round(e.getBoundingClientRect().top)),document.querySelector('[data-id=one]').offsetHeight].join();
      const press=n=>all()[n].dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,detail:1}));
      const out={},f=document.querySelector('[data-id=one] textarea');f.value='after 18:00';f.dispatchEvent(new Event('input'));await pause(300);
      const before=tops(),status=document.querySelector('[data-id=one] .sticker-reply-status');
      press(1);await pause(300);out.sending=tops()===before;S.setReplyStatus('one','busy');await pause(300);
      out.failed=[status.textContent,tops()===before,status.getBoundingClientRect().top>all()[1].getBoundingClientRect().bottom];
      press(1);await pause(100);out.sent=sent.slice();S.setReplyStatus('one','busy');await pause(500);
      S.append({items:[{id:'new',text:'A new one?',agent:'Other'}]});await pause(30);
      const moved=tops()!==before;press(1);out.early=moved?sent.length:2;
      await pause(900);press(1);out.later=sent.length;
      return out})()""") == {"sending": True, "failed": ["Another message is being sent", True, True], "sent": ["Wait\n\nafter 18:00"] * 2, "early": 2, "later": 3}


def test_native_dismiss_waits_for_durable_removal(cockpit):
    js, wait, *_ = cockpit
    js("document.body.insertAdjacentHTML('beforeend','<div id=sticker-root></div>')")
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    js("""window.removals=[];
      window.__TAURI__={core:{invoke:async(command,{id})=>{
        if(command==='sticker_close')return new Promise((resolve,reject)=>removals.push({id,resolve,reject}));
      }}};
      const S=OrreryStickers;
      S.bindTauri();
      S.render({oneList:true,items:['a','b'].map(id=>({id,text:'Review?',agent:'Example'}))});
      S.dismissCard('a');S.dismissCard('a');""")
    assert js("removals.length===1 && S.getSnapshot().orderedIds.length===2")
    js("removals[0].reject()")
    wait("document.querySelector('.sticker-subtitle-override')?.textContent.includes('Could not dismiss')")
    js("S.dismissCard('a');removals[1].resolve()")
    wait("S.getSnapshot().orderedIds.join()==='b'")
    js("S.setReplyStatus('b','unknown');S.setReplyStatus('b','accepted')")
    wait("S.getSnapshot().orderedIds.length===0")
    assert js("removals.length") == 2


def test_a_folded_stack_is_dragged_or_opened_from_anywhere_on_it(cockpit):
    js, _, client, *_ = cockpit
    js("document.body.innerHTML='<div id=sticker-root></div>'")
    js("document.head.insertAdjacentHTML('beforeend','<style>'+%s+'</style>')"
       % json.dumps((BRIDGE.parent / "app/sticker-win/stickers.css").read_text(encoding="utf-8")))
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    js("""window.sent=[];OrreryStickers.onEvent=event=>sent.push(event);
      OrreryStickers.render({oneList:true,items:[{id:'a',agent:'Example',text:'Start?'}]});
      window.folded=()=>document.querySelector('.sticker-header').classList.contains('is-compact');
      window.at=name=>{const r=document.querySelector(name).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]};""")

    def mouse(kind, x, y):
        client.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left",
                    buttons=int(kind != "mouseReleased"), clickCount=1)

    def drag(name, *steps):
        x, y = js("at(%s)" % json.dumps(name))
        js("sent.length=0")
        mouse("mousePressed", x, y)
        for dx, dy in steps:
            mouse("mouseMoved", x + dx, y + dy)
        dx, dy = steps[-1] if steps else (0, 0)
        mouse("mouseReleased", x + dx, y + dy)
        js("new Promise(done=>setTimeout(done,60))")
        return js("sent.filter(event=>event.type==='move_window').reduce((sum,e)=>[sum[0]+e.dx,sum[1]+e.dy],[0,0])")

    icon, number = ".sticker-fold-btn", ".sticker-header-title"
    drag(icon)
    assert js("folded()") is True
    for name in (icon, number):
        assert drag(name, (20, 10), (60, 30)) == [60, 30], name
        assert js("folded()") is True and js("sent.at(-1)") == {"type": "move_window", "dx": 0, "dy": 0, "ended": True}
        # A press that hardly moves opens it, once, and the button folds it again.
        assert drag(name, (2, 2)) == [0, 0]
        assert js("folded()") is False and js("sent.filter(e=>e.type==='fold').length") == 1
        drag(icon)
        assert js("folded()") is True
    # The keyboard presses the button itself.
    js("document.querySelector('.sticker-fold-btn').click()")
    assert js("folded()") is False
    # Without a mask Demo keeps it folded. It still moves.
    js("OrreryStickers.applyDemo({active:true,blocked:true})")
    assert js("folded()") is True and drag(icon, (20, 10), (60, 30)) == [60, 30]
    drag(icon)
    assert js("folded()") is True


def test_human_wait_sticker_hides_ok_and_fills_row(cockpit):
    js, *_ = cockpit
    js("document.body.innerHTML='<div id=sticker-root></div>'")
    js("document.head.insertAdjacentHTML('beforeend','<style>'+%s+'</style>')"
       % json.dumps((BRIDGE.parent / "app/sticker-win/stickers.css").read_text(encoding="utf-8")))
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    js("""OrreryStickers.render({oneList:true,items:[
        {id:'s00000000000000000000000000000001',agent:'Sample',text:'Approval pending in terminal.',replyReady:true,
         sync:{key:{origin_instance:'lab',sender_id:1,request_id:'hw-0123456789abcdef'},revision:1}},
        {id:'r2:0',agent:'Sample',text:'Forwarded wait.',forwardedFrom:'Sample@Lab',verifiedPeer:true,replyReady:true,
         sync:{key:{origin_instance:'lab',sender_id:1,request_id:'hw-fedcba9876543210'},revision:2}},
        {id:'s00000000000000000000000000000003',agent:'Sample',text:'Normal question?',replyReady:true,
         sync:{key:{origin_instance:'lab',sender_id:1,request_id:'req-1'},revision:3}}
      ]});""")
    result = js("""(()=>{
      const card=id=>document.querySelector('.sticker-card[data-id="'+id+'"]');
      return ['s00000000000000000000000000000001','r2:0','s00000000000000000000000000000003'].map(id=>{
        const c=card(id), ok=c.querySelector('.sticker-ok-btn'), box=c.querySelector('.sticker-reply-box');
        return {id,hasOk:Boolean(ok),marginLeft:getComputedStyle(box).marginLeft};
      });
    })()""")
    assert result == [
        {"id": "s00000000000000000000000000000001", "hasOk": False, "marginLeft": "0px"},
        {"id": "r2:0", "hasOk": False, "marginLeft": "0px"},
        {"id": "s00000000000000000000000000000003", "hasOk": True, "marginLeft": "56px"},
    ]
