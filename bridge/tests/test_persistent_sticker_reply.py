"""Persistent agents accept pinned sticker replies while staying out of bulk send."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class PersistentStickerReply(unittest.TestCase):
    def test_persistent_sticker_reply_and_reply_ready_across_providers(self):
        html = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")

        def part(start, stop):
            i = html.index(start)
            return html[i:html.index(stop, i)]

        script = "\n".join([
            part("function recipientRefusal(", "function namedComposerTarget("),
            part("async function sendStickerReply(", "// Resolve only from the authenticated display."),
            part("function stickerLocalInstances(", "function readRemoteEntryBase64("),
            r"""
const assert=require('node:assert/strict');
const none=()=>{};
const isBulkAgentRunning=a=>a?.running!==false;
const pendingAgentAction=()=>'';
const agentHasNoTerminal=n=>noTerminal.has(n);
const paneIdForSession=n=>attached.has(n)?'%1':null;
const paneSessionAllowed=n=>!separateWindow.has(n);
const targetProgram=n=>agents.get(n)?.program||'codex';
const composerVocabulary=n=>({program:targetProgram(n)});
const currentAgentNamed=n=>agents.get(n)||null;
const availableSessions=new Map();
const attached=new Set();
const noTerminal=new Set();
const separateWindow=new Set();
const remoteTabs=new Map();
const stickerDestinationAvailable=()=>true;
const stickerDemoMask=async()=>null;
const stickerPortrait=async()=>({});
const peekPeerSnapshot=()=>({machines:[{isLocal:true,mail_instance_id:'inst-1'}]});
const providerPresentation=()=>({provider:{asset:'openai.svg'}});
const bundledPortraitName=()=>true;
const OrreryDemo={on:false};
const WebSocket={OPEN:1};
const soloSession=null;
const rosterMailScope='instance';
const sessionStorage={data:new Map(),getItem(k){return this.data.get(k);},setItem(k,v){this.data.set(k,v);},removeItem(k){this.data.delete(k);}};
const stickerRecords=new Map();
const closedStickerKeys=new Set();
const socket={readyState:1,stickerEpoch:'ep-1',sent:[],send(m){this.sent.push(JSON.parse(m));}};
const shown=[];
const replies=[];
const appInvoke=()=>async(cmd,args)=>{
  if(cmd==='sticker_show'){shown.push(args.request);return {status:'shown'};}
  if(cmd==='sticker_reply_result'){replies.push(args);}
};
const forgetSticker=id=>stickerRecords.delete(id);
const stickerStorageKey=id=>'sticker:'+id;
const promptBusy=false,promptFiles={pending:false},heldPrompt=null;
const inspectPrompt=()=>false;
const readerApproval={waiting:()=>new Set(),question:()=>false};
let sent=[];
let livePane=null;
const panesInSession=n=>livePane&&livePane.session===n?[livePane]:[];
const namedComposerTarget=n=>livePane&&livePane.session===n?livePane:null;
const sendPreparedPrompt=async(records,text,compose,valid)=>{
  assert.equal(valid(livePane),true,'valid() must accept matching persistent target');
  sent.push({name:records[0].name,data:compose(text)});
  return [{status:'accepted'}];
};
const agents=new Map();

(async()=>{
  const providers=['claude','codex','antigravity','dsh','hermes'];
  for(let i=0;i<providers.length;i++){
    const program=providers[i];
    const name='Beacon'+i;
    const agent={
      name,program,lifecycle:'persistent',running:true,
      mail_instance_id:'inst-1',mail_agent_id:100+i,created:1700000000,
    };
    agents.set(name,agent);
    availableSessions.set(name,{session:name,windows:1,paneId:'%1',sessionId:'$1',created:1700000000});
    livePane={session:name,paneId:'%1',tmuxSessionId:'$1',tmuxSessionCreated:1700000000,incarnation:'v1',pane:{meta:{...agent}}};
    // Bulk send MUST still exclude persistent agents.
    assert.equal(recipientRefusal(agent),'This agent is managed separately',program);
    // Sticker display gets a pin and enables the reply input.
    const nonce=String(i+1).repeat(64).slice(0,64);
    await receiveStickerDisplay({
      request:'req-'+i,nonce,
      sender:{name,id:agent.mail_agent_id,instance:'inst-1'},
      question:'Proceed?',detail:null,
    });
    const req=shown.at(-1);
    assert.ok(req,'sticker_show not called: '+JSON.stringify(socket.sent));
    assert.equal(req.replyReady,true,program+' replyReady must be true');
    // Sticker reply reaches the pinned persistent pane.
    const status=await receiveStickerReply({requestId:req.requestId,id:req.requestId,text:'Yes',files:[]});
    assert.equal(status,'accepted',program+' reply status');
    assert.equal(sent.at(-1).data,'[Sticker] Proceed?\n\nYes',program+' reply text');
    // Identity swap MUST still be rejected.
    agent.mail_agent_id+=1;
    assert.equal(await receiveStickerReply({requestId:req.requestId,id:req.requestId,text:'No',files:[]}),'changed',program+' swapped id');
    agent.mail_agent_id-=1;
  }

  // Warmup stays refused and shows replyReady: false before typing.
  const warmup={name:'Warmup0',program:'codex',category:'warmup',running:true,
    mail_instance_id:'inst-1',mail_agent_id:200,created:1700000000};
  agents.set(warmup.name,warmup);
  availableSessions.set(warmup.name,{session:warmup.name,windows:1,paneId:'%1',sessionId:'$1',created:1700000000});
  await receiveStickerDisplay({
    request:'req-w',nonce:'a'.repeat(64),
    sender:{name:warmup.name,id:warmup.mail_agent_id,instance:'inst-1'},
    question:'Warmup?',detail:null,
  });
  assert.equal(shown.at(-1).replyReady,false,'warmup replyReady must be false');
  assert.equal(await receiveStickerReply({requestId:shown.at(-1).requestId,id:shown.at(-1).requestId,text:'Hi',files:[]}),'unavailable');

  // Stopped persistent agent also disables the reply input before typing.
  const stopped={name:'StoppedPersistent',program:'codex',lifecycle:'persistent',running:false,
    mail_instance_id:'inst-1',mail_agent_id:201,created:1700000000};
  agents.set(stopped.name,stopped);
  availableSessions.set(stopped.name,{session:stopped.name,windows:1,paneId:'%1',sessionId:'$1',created:1700000000});
  await receiveStickerDisplay({
    request:'req-s',nonce:'b'.repeat(64),
    sender:{name:stopped.name,id:stopped.mail_agent_id,instance:'inst-1'},
    question:'Stopped?',detail:null,
  });
  assert.equal(shown.at(-1).replyReady,false,'stopped replyReady must be false');
})();
""",
        ])
        res = subprocess.run(["node", "-e", script], text=True, capture_output=True, timeout=15)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
