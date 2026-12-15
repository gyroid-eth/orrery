"""Check the desktop sticker event through the cockpit and Reader, offline."""
from pathlib import Path
import shutil
import subprocess
import unittest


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
            let raised=0, ready=true;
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
              assert.equal(focused,1);assert.equal(warnings.length,8);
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
              clearReferenceFlash();
            })().catch(e=>{console.error(e);process.exitCode=1});
            """,
        ])
        result = subprocess.run(["node", "-"], input=program, text=True,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
