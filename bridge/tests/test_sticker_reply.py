"""Use the native reply's real composer path with isolated files, pane and transport."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class StickerReply(unittest.TestCase):
    def test_sender_and_draft_are_pinned_across_upload(self):
        self.check_reply("normal")

    def test_demo_ready_and_pinned_reply(self):
        self.check_reply("demo")

    def check_reply(self, mode):
        html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")

        def part(start, stop):
            i = html.index(start)
            return html[i:html.index(stop, i)]

        script = "\n".join([
            part("function agentHasNoTerminal(", "async function openStickerReader("),
            part("function sameRecipient(", "function namedComposerTarget("),
            part("async function sendPreparedPrompt(", "function releaseComposerTarget("),
            part("async function stickerPortrait(", "function readRemoteEntryBase64("),
            r"""
const assert=require('node:assert/strict');
const a={name:'Example',mail_instance_id:'instance',mail_agent_id:12,created:1};
const currentAgents=[a],remoteTabs=new Map(),availableSessions=new Set([a.name]),paneWindows=new Set();
const currentAgentNamed=n=>currentAgents.find(r=>r.name===n),soloSession=null,OrreryDemo={on:process.argv[1]==='demo'};
const pane={session:a.name,paneId:'%1',incarnation:'v1',pane:{meta:{...a}}};
const second={...pane,paneId:'%2',pane:{meta:{}}};
let selected=pane,group=[pane],pending=new Map(),duringUpload=()=>{};
const panesInSession=()=>group;
const socket={},targetProgram=()=> 'codex',composerVocabulary=()=>({program:'codex'});
const none=()=>{}, document={getElementById:()=>({})}, promptCard={refresh:none},promptRecipients={close:none};
const inspectPrompt=s=>s==='/exit',recipientRefusal=()=>'',promptFiles={entries:[{name:'unrelated'}]};
let promptBusy=false,promptSteerPending=false,heldPrompt=null,readerReply=null;
const promptDraftRevision=1,promptRecipientRevision=1,promptInput={value:'my unsent draft'};
const beginBackendOperation=async()=>none,hideRefusalNotice=none,closeSlashMenu=none;
const resolveComposerTarget=async r=>r.target,namedComposerTarget=()=>selected,composerTargetPresent=()=>true;
const releaseComposerTarget=none,logUnroutedPrompt=none,NATIVE_QUEUE_PROGRAMS=new Set();
const trackPrompt=()=>({publish:none,cancel:none}),refusalLabel=()=>'',showToast=none;
class ComposerAttachError extends Error{}
let approval=false,changed=false,sent=[],uploads=0,fetches=0,delivery='accepted';
const readerApproval={waiting:()=>pending,question:()=>approval,answerDraft:()=>assert.fail('never approve')};
const requestComposerInput=async(target,message)=>{sent.push({target,message});return {status:delivery}};
const OrreryPromptAttachments={upload:async(t,files)=>{
  assert.equal(t.session,'Example'); assert.equal(files[0].path,'/private/tmp/example file.pdf');
  assert.equal(t.sourceVersion,'1:2:3:4:5');
  uploads++; duringUpload(); if(changed)a.mail_agent_id++;
  return ['./.orrery-input-files/abc.pdf'];
}};
let bundled=true;
const bundledPortraitName=()=>bundled,localPortraitUrl=n=>'/face/'+n;
const fetch=async path=>{fetches++;assert.equal(path,'/face/Example');return {ok:false}};
(async()=>{
  const initial=await sendStickerReply({session:'Example'});
  assert.equal(initial.status,'ready'); assert.equal(fetches,0);
  bundled=false;
  const file={path:'/private/tmp/example file.pdf',sourceVersion:'1:2:3:4:5'};
  const body={session:a.name,text:'Use A.',question:'A or B?',pin:initial.pin,files:[file]};
  assert.equal((await sendStickerReply({session:a.name})).status,'ready');assert.equal(fetches,1);
  const check=async(status,extra={})=>assert.equal((await sendStickerReply({...body,...extra})).status,status);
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
  changed=true;await check('refused');assert.equal(sent.length,0);
  await check('changed');changed=false;a.mail_agent_id=12;
  await check('accepted');
  assert.equal(sent.length,1);assert.equal(sent[0].target,pane);
  assert.equal(sent[0].message.type,'submit-prompt');
  assert.equal(sent[0].message.data,'[Sticker] A or B?\n\nUse A.\n\n./.orrery-input-files/abc.pdf');
  assert.equal(promptInput.value,'my unsent draft');assert.equal(promptFiles.entries[0].name,'unrelated');
  delivery='unknown';await check('unknown',{files:[]});assert.equal(sent.length,2);
  assert.equal(fetches,1);assert.equal(promptBusy,false);
})().catch(e=>{console.error(e);process.exitCode=1});
"""])
        subprocess.run(["node", "-e", script, mode], check=True, timeout=15)
