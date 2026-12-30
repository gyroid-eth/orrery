"""Use the native reply's real composer path with isolated files, pane and transport."""
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class StickerReply(unittest.TestCase):
    def test_sender_and_draft_are_pinned_across_upload(self):
        self.check_reply("normal")

    def test_helper_answer_uses_the_command_and_old_apps_get_the_event(self):
        page = (Path(__file__).parents[1] / "cockpit.html").read_text(encoding="utf-8")
        start = page.index("    window.orreryStickerRequest=async")
        source = page[start:page.index("    tauriEvents.listen('orrery://sticker-reader'", start)]
        subprocess.run(["node", "-e", r"""
const assert=require('assert/strict');
const window={},calls=[];
let app='new';
const tauriEvents={emit:async(...args)=>{calls.push(['event',...args]);}};
const appInvoke=()=>app==='none'?null:async(name,args)=>{
  if(app==='old')throw Error('Command sticker_answer not found');
  calls.push([name,args]);
};
const stickerTrace=()=>{},stickerSync=async()=>'pending';
""" + source + r"""
(async()=>{
  const ack='sticker-ack-'+'a'.repeat(32),result={status:'pending'};
  const ask=async kind=>{app=kind;calls.length=0;
    await window.orreryStickerRequest({action:'check',sync:'{}'},ack);return calls;};
  assert.deepEqual(await ask('new'),[['sticker_answer',{ack,result}]]);
  for(const kind of ['old','none'])assert.deepEqual(await ask(kind),[['event',ack,result]]);
  calls.length=0;await window.orreryStickerRequest({action:'check',sync:'{}'},'other');
  assert.deepEqual(calls,[]);
})().catch(e=>{console.error(e);process.exitCode=1});
"""], check=True, timeout=15)

    def test_demo_ready_and_pinned_reply(self):
        self.check_reply("demo")

    @unittest.skipUnless(shutil.which("tmux"), "requires tmux")
    def test_restart_with_same_and_recreated_session(self):
        # Two independent backend processes, each serving its roster on a free port.
        backend = """
import asyncio, json, sys
from aiohttp.test_utils import TestClient, TestServer
import orrery_backend as ob
from control_server import ControlConfig, TmuxControlBridge
async def main():
    target = ob.LegacyTargetBoundary(sys.argv[1])
    target.prefix = sys.argv[1:]
    async with TestClient(TestServer(ob.create_app(target, port=0))) as client:
        async with client.get('/telemetry/sessions') as response:
            assert response.status == 200, await response.text()
            row, = await response.json()
            bridge = TmuxControlBridge(ControlConfig('localhost', 0, row['session'], target))
            print(json.dumps(dict(row, incarnation=bridge._incarnation)))
asyncio.run(main())
"""
        tmux = [shutil.which("tmux"), "-L", "sticker-" + uuid.uuid4().hex]
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, PATH=os.environ["PATH"], PYTHONDONTWRITEBYTECODE="1")

            def roster():
                return json.loads(subprocess.check_output(
                    [sys.executable, "-c", backend, *tmux], env=env,
                    cwd=Path(__file__).resolve().parents[1], timeout=15))

            def create():
                subprocess.run([*tmux, "new-session", "-d", "-s", "Example", "sleep 90"],
                               env=env, check=True, timeout=5)

            try:
                create()
                before, after = roster(), roster()
                subprocess.run([*tmux, "rename-session", "-t", "Example", "Old"], env=env, check=True)
                create()
                subprocess.run([*tmux, "kill-session", "-t", "Old"], env=env, check=True)
                self.check_reply("restart", [before, after, roster()])
            finally:
                subprocess.run([*tmux, "kill-server"], env=env, timeout=5)

    def check_reply(self, mode, rows=None):
        html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")

        def part(start, stop):
            i = html.index(start)
            return html[i:html.index(stop, i)]

        script = "\n".join([
            part("function handle(msg){", "function connect(){"),
            part("function agentHasNoTerminal(", "async function openStickerReader("),
            part("function sameRecipient(", "function namedComposerTarget("),
            part("class ComposerAttachError ", "function waitForComposerAttach("),
            part("async function sendPreparedPrompt(", "function readRemoteEntryBase64("),
            r"""
const assert=require('node:assert/strict');
const a={name:'Example',mail_instance_id:'instance',mail_agent_id:12,created:1};
const entry={session:a.name,windows:1,paneId:'%1',sessionId:'$1',created:1};
const currentAgents=[a],remoteTabs=new Map(),availableSessions=new Map([[a.name,entry]]),paneWindows=new Set();
const currentAgentNamed=n=>currentAgents.find(r=>r.name===n),soloSession=null,OrreryDemo={on:process.argv[1]==='demo'};
const pane={session:a.name,paneId:'%1',tmuxSessionId:'$1',tmuxSessionCreated:1,incarnation:'v1',pane:{meta:{...a}}};
const second={...pane,paneId:'%2',pane:{meta:{}}};
let selected=pane,group=[pane],pending=new Map(),duringUpload=()=>{};
const panesInSession=()=>group;
const socket={},targetProgram=()=> 'codex',composerVocabulary=()=>({program:'codex'});
const none=()=>{}, document={getElementById:()=>({})}, promptCard={refresh:none},promptRecipients={close:none};
const inspectPrompt=s=>s==='/exit',recipientRefusal=()=>'',promptFiles={entries:[{name:'unrelated'}]};
let promptBusy=false,promptSteerPending=false,heldPrompt=null,readerReply=null;
const promptDraftRevision=1,promptRecipientRevision=1,promptInput={value:'my unsent draft'};
const beginBackendOperation=async()=>none,hideRefusalNotice=none,closeSlashMenu=none;
const namedComposerTarget=()=>selected,composerTargetPresent=()=>true;
const logUnroutedPrompt=none,NATIVE_QUEUE_PROGRAMS=new Set();
const attachedSessions=new Set(),requestedSessions=new Set(),manualDetached=new Set([a.name]);
const composerAttaching=new Map(),occupiedSessions=()=>attachedSessions,MAX_ATTACHED_SESSIONS=12;
const activeSession=()=>null,splitSessions=[],pendingJump=null;
let attaches=0,detaches=0,next=[pane];
function requestAttach(name,priority){
  assert.equal(name,a.name);assert.equal(priority,false);attaches++;return true;
}
async function waitForComposerAttach(){
  if(!next)throw new ComposerAttachError('terminal-attach-timeout','Timed out');
  group=next;return selected=group[0];
}
function detachSession(name,remember){
  assert.equal(name,a.name);assert.equal(remember,manualDetached.has(name));detaches++;group=[];selected=null;
}
const trackPrompt=()=>({publish:none,cancel:none}),refusalLabel=()=>'',showToast=none;
let approval=false,changed=false,sent=[],uploads=0,fetches=0,delivery='accepted',deliveryReason;
const readerApproval={waiting:()=>pending,question:()=>approval,answerDraft:()=>assert.fail('never approve')};
let requestComposerInput=async(target,message)=>{sent.push({target,message});return {status:delivery,reason:deliveryReason}};
const OrreryPromptAttachments={upload:async(t,files)=>{
  assert.equal(t.session,'Example'); assert.equal(files[0].path,'/private/tmp/example file.pdf');
  assert.equal(t.sourceVersion,'1:2:3:4:5');
  uploads++; duringUpload(); if(changed)a.mail_agent_id++;
  return ['./.orrery-input-files/abc.pdf'];
}};
let bundled=true;
const bundledPortraitName=()=>bundled,localPortraitUrl=n=>'/face/'+n;
const fetch=async path=>{fetches++;assert.equal(path,'/face/Example');return {ok:false}};
const frames=[],applyAutoClaims=none;
const resetSession=()=>frames.push('reset'),createPane=()=>frames.push('add'),updatePane=()=>frames.push('update');
let rosterMailScope=null;
(async()=>{
  const d={};
  const scope=()=>{ """ + part("rosterMailScope=d.scope_mode", "lastAgentsRawText=rawText;") + r""" };
  assert.equal((await sendStickerReply({session:a.name})).status,'unavailable');
  for(const mode of ['project',undefined]){
    d.scope_mode=mode;scope();
    assert.deepEqual(await sendStickerReply({session:a.name}),{status:'cutover'});
  }
  d.scope_mode='instance';scope();
  if(process.argv[1]==='restart'){
    const [before,after,replacement]=JSON.parse(process.argv[2]);
    function load(row){
      Object.assign(entry,row);
      a.created=row.created;
      selected={...pane,paneId:row.paneId,tmuxSessionId:row.sessionId,
        tmuxSessionCreated:row.created,incarnation:row.incarnation};
      group=[selected];delete socket.stickerEpoch;
      return sendStickerReply({session:a.name});
    }
    const storage=new Map();
    const sessionStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),
      removeItem:k=>storage.delete(k)};
    const WebSocket={OPEN:1},providerPresentation=()=>({});
    let shown;
    const replies=[];
    const appInvoke=()=>async (command,args)=>{
      if(command==='sticker_show'){shown=args.request;return {status:'shown'};}
      if(command==='sticker_reply_result')replies.push(args);
    };
    function page(){
      """ + part("const stickerRecords=new Map();", "function readRemoteEntryBase64(") + r"""
      return {receiveStickerDisplay,receiveStickerReply,receiveStickerClosed};
    }
    const original=await load(before);
    const nonce='a'.repeat(64),id='s'+nonce.slice(0,32);
    const payload={requestId:id,id,text:'Yes',files:[]};
    await page().receiveStickerDisplay({request:'first',nonce,question:'Proceed?',
      sender:{name:a.name,id:a.mail_agent_id,instance:a.mail_instance_id}});
    const probe=await load(after),reloaded=page();
    assert.equal(original.status,'ready');assert.equal(probe.status,'ready');
    assert.notEqual(original.pin,probe.pin);
    const reply=()=>reloaded.receiveStickerReply(payload);
    a.mail_agent_id++;
    assert.equal(await reply(),'changed');
    a.mail_agent_id--;
    a.mail_instance_id='other';
    assert.equal(await reply(),'changed');
    a.mail_instance_id='instance';
    const other=await load(replacement);
    assert.equal(await reply(),'changed');
    await load(after);
    assert.equal(await reply(),'accepted');
    assert.equal(sent[0].message.data,'[Sticker] Proceed?\n\nYes');
    reloaded.receiveStickerClosed(payload);
    assert.equal(await page().receiveStickerReply(payload),'unavailable');
    assert.equal(sent.length,1);
    // Native PID-change probe must distinguish route from connection signature.
    assert.ok(probe.route && original.pin.startsWith(probe.route+':'));
    assert.notEqual(other.route,probe.route);
    // A full app restart loses sessionStorage, the socket and its epoch.
    storage.clear();
    assert.equal(shown.replyRoute,original.route);
    const restored={...payload,agent:shown.agent,route:shown.replyRoute,question:shown.items[0].text};
    await load(replacement);
    assert.equal(await page().receiveStickerReply(restored),'changed');
    await load(after);
    assert.equal(await page().receiveStickerReply({...restored,route:null}),'unavailable');
    assert.equal(sent.length,1);
    assert.equal(await page().receiveStickerReply(restored),'accepted');
    assert.equal(sent.length,2);
    // Drive the real composer timeout and receipt path with a virtual clock.
    const clock=(()=>{
      let promptAckSequence=0,packet;
      const composerAcks=new Map(),lateAcks=new Map(),COMPOSER_ACK_GRACE=60000;
      const send=p=>{packet=p;return true;};
      const setTimeout=(fn,ms)=>{if(ms===6500)queueMicrotask(fn);return ms;};
      const clearTimeout=()=>{};
      """ + part("function requestComposerInput(", "function recipientRefusal(") + r"""
      """ + part("function receiveComposerAck(", "function cancelComposerAcks(") + r"""
      return {requestComposerInput,ack:status=>receiveComposerAck({
        id:packet.inputAck,paneId:packet.paneId,status})};
    })();
    requestComposerInput=clock.requestComposerInput;
    replies.length=0;
    assert.equal(await page().receiveStickerReply(restored),'unknown');
    clock.ack('accepted');clock.ack('accepted');
    assert.deepEqual(replies,[{requestId:id,id,status:'unknown'},{requestId:id,id,status:'accepted'}]);
    assert.equal(await page().receiveStickerReply(restored),'unknown');
    clock.ack('refused');
    assert.equal(replies.length,3);
    return;
  }
  const initial=await sendStickerReply({session:'Example'});
  assert.equal(initial.status,'ready'); assert.equal(fetches,0);
  bundled=false;
  const file={path:'/private/tmp/example file.pdf',sourceVersion:'1:2:3:4:5'};
  const body={session:a.name,text:'Use A.',question:'A or B?',pin:initial.pin,files:[file]};
  assert.equal((await sendStickerReply({session:a.name})).status,'ready');assert.equal(fetches,1);
  const check=async(status,extra={})=>assert.equal((await sendStickerReply({...body,...extra})).status,status);
  d.scope_mode='project';scope();
  await check('cutover');
  assert.equal(uploads+sent.length+attaches,0);
  d.scope_mode='instance';scope();
  await check('changed',{pin:'x'});
  await check('invalid',{text:'/exit'});
  await check('invalid',{files:[{...file,path:'relative-path'}]});
  await check('invalid',{files:[{path:file.path}]});
  await check('invalid',{files:Array(6).fill(file)});
  group=[pane,second];selected=second;
  await check('changed');
  bundled=true;
  assert.equal((await sendStickerReply({session:a.name})).status,'unavailable');
  group=[second];await check('changed');
  group=[pane];selected={...pane,incarnation:'v2'};await check('changed');selected=pane;
  pending.set(a.name,'ask');await check('approval');pending.clear();
  remoteTabs.set(a.name,{});await check('unavailable');remoteTabs.clear();
  approval=true;await check('approval');approval=false;
  assert.equal(uploads,0);assert.equal(sent.length,0);
  duringUpload=()=>{selected=second};
  await check('refused',{files:[file,{...file,path:'/tmp/next'}]});
  assert.equal(uploads,1);assert.equal(sent.length,0);
  selected=pane;duringUpload=()=>{};
  const reason='example file.pdf changed or is unavailable. Attach it again.';
  duringUpload=()=>{throw Object.assign(Error(reason),{code:'attachment_source_unreadable'});};
  assert.deepEqual(await sendStickerReply(body),{status:'refused',reason});
  duringUpload=()=>{};
  changed=true;await check('refused');assert.equal(sent.length,0);
  await check('changed');changed=false;a.mail_agent_id=12;
  global.promptCovered=()=>true;
  await check('accepted');
  global.promptCovered=()=>false;
  assert.equal(sent.length,1);assert.equal(sent[0].target,pane);
  assert.equal(sent[0].message.type,'submit-prompt');
  assert.equal(sent[0].message.data,'[Sticker] A or B?\n\nUse A.\n\n./.orrery-input-files/abc.pdf');
  assert.equal(promptInput.value,'my unsent draft');assert.equal(promptFiles.entries[0].name,'unrelated');
  delivery='unknown';await check('unknown',{files:[]});assert.equal(sent.length,2);
  deliveryReason='screen-changed-before-key';
  await check('screen-changed-before-key',{files:[]});
  assert.equal(sent.length,3);
  deliveryReason=undefined;
  assert.equal(fetches,1);assert.equal(promptBusy,false);
  // No pane or tab at presentation. Only the user's send may attach.
  selected=null;group=[];delivery='accepted';sent=[];uploads=0;
  const detached=await sendStickerReply({session:a.name});
  assert.equal(detached.status,'ready');assert.equal(attaches,0);
  const sendClosed=(status,extra={})=>check(status,{pin:detached.pin,...extra});
  entry.paneId='%2';await sendClosed('changed');
  delete entry.paneId;
  assert.equal((await sendStickerReply({session:a.name})).status,'unavailable');
  entry.paneId='%1';a.act_state='ask';await sendClosed('approval');delete a.act_state;
  assert.equal(attaches,0);
  for(next of [[second],[pane,second],[{...pane,tmuxSessionId:'$9'}],[{...pane,tmuxSessionCreated:2}]]){
    await sendClosed('refused');
  }
  next=[{...pane,incarnation:'v2'}];await check('refused');
  next=[pane];approval=true;await sendClosed('approval');approval=false;
  assert.equal(uploads,0);assert.equal(sent.length,0);
  duringUpload=()=>{selected={...pane,incarnation:'v2'}};
  await sendClosed('refused');assert.equal(uploads,1);assert.equal(sent.length,0);
  duringUpload=()=>{};await sendClosed('accepted');
  assert.equal(attaches,8);assert.equal(detaches,attaches);
  assert.equal(sent.length,1);assert.equal(sent[0].target,pane);
  assert.equal(promptInput.value,'my unsent draft');
  const fresh={...pane,paneId:'fresh-revision-1'};
  availableSessions.set(a.name,{...a,windows:1,paneId:fresh.paneId,created:0});
  const bound=await sendStickerReply({session:a.name});
  assert.equal(bound.status,'ready');next=[fresh];
  await check('accepted',{pin:bound.pin,files:[]});assert.equal(sent[1].target,fresh);
  socket.stickerEpoch='new-connection';
  await check('accepted',{pin:bound.pin,files:[]});
  availableSessions.set(a.name,entry);
  selected={...pane,incarnation:'after-restart'};group=[selected];
  a.mail_agent_id++;await check('changed');a.mail_agent_id--;
  selected=second;group=[second];await check('changed');
  selected={...pane,incarnation:'after-restart'};group=[selected];
  pending.set(a.name,'ask');await check('approval');pending.clear();
  await check('accepted',{files:[]});
  assert.equal(sent.length,4);
  group=[];selected=null;
  assert.equal(detaches,attaches);assert.equal(composerAttaching.size,0);
  // Never opened manually. A late reset after timeout must not steal focus.
  manualDetached.clear();next=null;
  const retry=await sendStickerReply({session:a.name});
  await check('refused',{pin:retry.pin});assert.equal(detaches,attaches);
  const frame=type=>handle({type,session:a.name});
  ['reset','add','update'].forEach(frame);assert.deepEqual(frames,[]);
  requestedSessions.add(a.name);frame('reset');
  requestedSessions.clear();attachedSessions.add(a.name);frame('add');frame('update');
  assert.deepEqual(frames,['reset','add','update']);
})().catch(e=>{console.error(e);process.exitCode=1});
"""])
        subprocess.run(["node", "-e", script, mode, json.dumps(rows)], check=True, timeout=15)
