"""A sticker from another computer takes a reply while the cockpit's window is hidden.

The roster of other computers is not polled in a hidden window. A sticker whose sender was
not in it never got its reply field (2026-12-25). These run the cockpit's own polling, roster
checks and pinning under node, with a fake clock, dashboard and relay.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCES = Path(os.environ.get("ORRERY_BRIDGE_SOURCES", Path(__file__).resolve().parent.parent))
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

WORLD = r"""
const instance='a'.repeat(32),toasts=[],reads=[],relayed=[];
let now=1e6,nextId=1;const timers=new Map();Date.now=()=>now;
globalThis.setTimeout=(fn,ms)=>{const id=nextId++;timers.set(id,{at:now+(ms||0),fn});return id;};
globalThis.clearTimeout=id=>{timers.delete(id);};
const flush=async()=>{for(let i=0;i<80;i++)await Promise.resolve();};
async function advance(ms){
  const end=now+ms;await flush();
  for(;;){
    const due=[...timers].filter(([,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];
    if(!due)break;
    timers.delete(due[0]);now=due[1].at;due[1].fn();await flush();
  }
  now=end;
}
AbortSignal.timeout=()=>({aborted:false});
const soloSession=false,remoteTabs=new Map();
const document={hidden:true};
let enabled=true;
const window={OrreryPeerFixture:{isEnabled:()=>enabled,isLiveOnly:()=>true}};
const nothing=()=>{};
const peerExplicitlyDisabled=()=>false,loadPeerStyle=nothing,syncLocalMachineColorVars=nothing,
  renderPeerMachinesSettings=nothing,syncTelemetryPhysicsPanel=nothing,renderCrewCounts=nothing;
let peerRoleEpoch=0,peerSnapshotConfigState='',peerLatestSnapshot=null,peerSnapshotRev=0,peerStyleLoaded=true;
const remoteTabKeyOf=a=>a.name+'@lab',remoteMachineRecordFor=()=>({offline:false}),programForRecord=()=>'codex';
const showToast=text=>toasts.push(text),stickerRecords=new Map();
const machine={peer_id:'Lab',id:'peer-Lab',mail_instance_id:instance,slug:'lab',isLocal:false,
  connection:{state:'connected',directory_stale:false}};
const agent={name:'Example',peer_id:'Lab',machine_id:machine.id,mail_instance_id:instance,isLocal:false,agent_id:3,running:true};
const other={...agent,name:'Other',agent_id:9};
let roster=[agent],online=true;
globalThis.fetch=async url=>{
  if(url!=='/telemetry/peer-snapshot')throw Error(url);
  reads.push(now);
  if(!online)return {ok:false,status:503};
  return {ok:true,status:200,text:async()=>JSON.stringify({configured:true,machines:[machine],agents:roster})};
};
async function acquireRemoteTerminalSession(tab,steer,signal,{signedAgentId}){
  relayed.push([tab.name,signedAgentId]);
  return {mode:'mobile_input',epoch:'epoch',revision:'first'};
}
const sticker=(id,name='Example',senderId=3)=>{
  const record={requestId:id,peerSender:name+'@Lab',question:'Q?',verifiedPeer:true,senderId,syncOrigin:instance};
  stickerRecords.set(id,record);return record;
};
async function pin(record){
  let answer;awaitPeerStickerPin(record).then(value=>{answer=value;});
  await advance(30000);
  return !!answer?.pin;
}
"""


def run(steps):
    html = (SOURCES / "cockpit.html").read_text(encoding="utf-8")

    def part(start, end):
        pos = html.index(start)
        return html[pos:html.index(end, pos)]

    code = "\n".join([
        part("let lastPeerSnapshotRaw=", "function peerHasLiveLocalAgents("),
        part("function peerStickerTarget(", "async function openPeerStickerReader("),
        part("function peerStickerRoute(", "async function sendPeerSticker("),
        part("function startPoll(", "const agentsPoll="),
        part("const peerSnapshotPoll=", "if(!soloSession&&typeof startDesktopNotify"),
    ])
    done = subprocess.run(["node", "-e", WORLD + code + "(async()=>{" + steps +
                           "})().then(r=>console.log(JSON.stringify(r)),e=>{console.error(e);process.exitCode=1});"],
                          capture_output=True, text=True, timeout=20)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_window_was_hidden_from_the_start():
    assert run("""peerSnapshotPoll();const before=reads.length;const ok=await pin(sticker('r'));
      return {before,ok,reads:reads.length,relayed,toasts};""") == {
        "before": 0, "ok": True, "reads": 1, "relayed": [["Example", 3]], "toasts": []}


def test_the_sender_started_after_the_window_was_hidden():
    assert run("""document.hidden=false;roster=[other];peerSnapshotPoll();await flush();
      document.hidden=true;roster=[other,agent];await advance(3600000);
      const idle=reads.length;return {idle,ok:await pin(sticker('r')),reads:reads.length};""") == {
        "idle": 1, "ok": True, "reads": 2}


def test_the_last_read_before_the_window_was_hidden_had_failed():
    assert run("""document.hidden=false;online=false;peerSnapshotPoll();await flush();
      document.hidden=true;online=true;await advance(60000);
      return {ok:await pin(sticker('r')),reads:reads.length};""") == {"ok": True, "reads": 2}


def test_a_known_sender_costs_no_read_and_a_hidden_window_stays_quiet():
    assert run("""document.hidden=false;peerSnapshotPoll();await flush();document.hidden=true;
      const ok=await pin(sticker('r'));await advance(3600000);
      return {ok,reads:reads.length};""") == {"ok": True, "reads": 1}


def test_the_reads_stop_after_the_sticker_has_its_answer():
    assert run("""const ok=await pin(sticker('r'));await advance(3600000);
      return {ok,reads:reads.length};""") == {"ok": True, "reads": 1}


def test_an_answer_written_much_later_finds_a_sender_that_the_old_roster_lost():
    # The person answers with the window still hidden. The last read had failed.
    assert run("""peerSnapshotPoll();const ok=await pin(sticker('r'));
      peerSnapshotCurrent=false;await advance(60000);
      return {ok,route:!!await peerStickerPin('Example@Lab',3,instance),reads:reads.length};""") == {
        "ok": True, "route": True, "reads": 2}


def test_stickers_share_a_read_and_an_unknown_sender_ends_with_few():
    shared = run("""const both=[awaitPeerStickerPin(sticker('a')),awaitPeerStickerPin(sticker('b'))];
      await flush();return {ok:(await Promise.all(both)).map(p=>!!p.pin),reads:reads.length};""")
    assert shared == {"ok": [True, True], "reads": 1}
    lost = run("""roster=[other];const ok=await pin(sticker('a'));await advance(3600000);
      return {ok,reads:reads.length,toasts:toasts.length};""")
    assert lost["ok"] is False and lost["toasts"] == 1 and 1 < lost["reads"] <= 5


@pytest.mark.parametrize("change", ["agent.agent_id=4", "machine.mail_instance_id=agent.mail_instance_id='b'.repeat(32)",
                                    "agent.running=false", "machine.connection.directory_stale=true"])
def test_reading_the_roster_does_not_loosen_who_may_be_answered(change):
    assert run(change + """;return {ok:await pin(sticker('r')),relayed};""") == {"ok": False, "relayed": []}
