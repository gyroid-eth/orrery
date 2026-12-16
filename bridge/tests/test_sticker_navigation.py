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
            between(cockpit, "return Object.freeze({ready:ensure,open:async", "})();"),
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
      window.machineFixture={id:'remote',isLocal:false,peer_label:'lab',connection:{state:'connected'}};
      window.agentFixture={name:'Example',isLocal:false,mail_instance_id:'remote',agent_id:'2',running:true};
      peerLatestSnapshot={configured:true,machines:[machineFixture],agents:[
        {name:'Example',isLocal:true,mail_instance_id:'local'},agentFixture]};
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
      showToast=msg=>warnings.push(msg);
      jumpToSessionTarget=()=>{throw Error('local navigation')};
      window.clickPeer=()=>openStickerReader({peerSender:'Example@lab'});
    ''')
    assert js("OrreryDemo.on")
    js('''(async()=>{
      await openStickerReader({peerSender:'Example@lab',session:'Example'});
      await openStickerReader({peerSender:'Example@other'});
      peerLatestSnapshot.machines.push({...machineFixture});await clickPeer();peerLatestSnapshot.machines.pop();
      peerLatestSnapshot.agents.push({...agentFixture});await clickPeer();peerLatestSnapshot.agents.pop();
      machineFixture.connection.state='offline';await clickPeer();machineFixture.connection.state='connected';
      peerSnapshotPending++;await clickPeer();peerSnapshotPending--;
      const pending=clickPeer();peerLatestSnapshot={...peerLatestSnapshot};await pending;
      localStorage.setItem('oc-term-conversation-enabled','0');await clickPeer();
      localStorage.setItem('oc-term-conversation-enabled','1');
    })()''')
    assert js("warnings.length===8 && !remoteTabs.size && !peerReads.length"), js("warnings")
    js("document.body.insertAdjacentHTML('beforeend','<div id=sticker-root></div>')")
    js((BRIDGE.parent / "app/sticker-win/stickers.js").read_text(encoding="utf-8"))
    js("""window.clicks=[];
      OrreryStickers.onEvent=ev=>{if(ev.type==='open_reader')clicks.push(ev.id)};
      OrreryStickers.render({oneList:true,items:[true,false].map((available,i)=>({
        agent:'Peer Mail',text:'Review?',id:'peer'+i,forwardedFrom:'Example@lab',
        replyReady:false,readerAvailable:available
      }))});
      for(const id of ['peer0','peer1']){
        OrreryStickers.toggleExpand(id);
        document.querySelector('[data-id="'+id+'"] .sticker-relay-btn').click();
      }""")
    assert js("clicks") == ["peer0"]
    js("clickPeer()")
    assert js("activeSession()==='Example@lab' && remoteTabs.size===1"), js("warnings")
    wait("document.querySelector('.screen').classList.contains('conversation-open')")
    wait("Boolean(document.querySelector('.conversation-file[data-ref-id]'))")
    assert js("peerReads") == ["/telemetry/peer-relay/lab/view/conversation?name=Example"]
    js("document.querySelector('.conversation-file[data-ref-id]').click()")
    wait("document.querySelector('.conversation-preview-content')?.textContent.includes('Remote note')")
    assert "/telemetry/peer-relay/lab/view/conversation/preview?name=Example&ref=" + "3"*32 in js("peerReads")
