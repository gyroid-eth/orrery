"""The order in which the cockpit opens the microphone and the sound output."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

AGENTS = {
    "mac": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/140.0.0.0 Safari/537.36",
    "windows": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0.0.0 Safari/537.36",
    "linux": "Mozilla/5.0 (X11; Linux x86_64) Chrome/140.0.0.0 Safari/537.36",
    "iphone": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile/15E148 Safari/604.1",
    "ipad": "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) Version/18.0 Mobile/15E148 Safari/604.1",
    "android": "Mozilla/5.0 (Linux; Android 16; K) Chrome/140.0.0.0 Mobile Safari/537.36",
}
OUTPUT = ["context", "resume", "worklet"]
SCRIPT = """
const [agent,fault]=process.argv.slice(1);
const controls={},order=[],tracks=[],contexts=[],timers=new Map();
const get=id=>controls[id]??={children:[],after(){},append(){},replaceChildren(){},focus(){},contains:()=>false,
  setAttribute(k,v){this[k]=v},toggleAttribute(){},getContext:()=>({clearRect(){}})};
let notice,timer=0,armed=fault,release,socket;
const never=new Promise(()=>{}),fail=name=>{throw Object.assign(Error('fixture'),{name})};
const hit=name=>armed===name;
global.window=global;
global.document={documentElement:{dataset:{}},getElementById:get,createElement:()=>get(Symbol()),createTextNode:t=>t};
global.location={host:'fixture'};
global.addEventListener=()=>{};
global.matchMedia=()=>({matches:false});
global.getComputedStyle=()=>({color:'white'});
global.setTimeout=(run,ms)=>{timers.set(++timer,{run,ms});return timer};
global.clearTimeout=id=>timers.delete(id);
global.showToast=text=>{notice=text};
global.localStorage={getItem:()=>null,setItem(){}};
global.OrreryDemo={ready:Promise.resolve(),mask:s=>s};
global.OrreryConversationSource={Source:class{}};
global.loadCockpitAsset=async()=>{};
global.promptRecipients={names:[],hasRemote:()=>false};
global.promptRecipientRevision=0;
global.activeRemoteTab=()=>null;
global.captureComposerTarget=()=>({session:'Fixture',incarnation:'bound'});
global.currentAgentNamed=()=>({running:true,program:'codex',provider:'one'});
global.sameSteerTarget=()=>true;
global.AudioContext=class{
  constructor(){order.push('context');if(hit('no-output'))fail('NotSupportedError');contexts.push(this)}
  audioWorklet={addModule:async()=>{order.push('worklet');if(hit('worklet'))fail('AbortError')}};
  createMediaStreamSource(){return {connect(){}}}
  async resume(){order.push('resume');if(hit('resume'))fail('InvalidStateError');if(hit('stuck'))await never}
  async close(){this.closed=true}
};
global.AudioWorkletNode=class{port={postMessage(){}};connect(){}disconnect(){}};
Object.defineProperty(global,'navigator',{value:{userAgent:agent,mediaDevices:{getUserMedia:async()=>{
  order.push('microphone');
  if(hit('denied'))fail('NotAllowedError');
  if(hit('cancelled'))await new Promise(done=>{release=done});
  const track={stop(){this.stopped=true},getSettings:()=>({echoCancellation:true})};
  tracks.push(track);
  return {getTracks:()=>[track],getAudioTracks:()=>[track]};
}}}});
global.fetch=async()=>({ok:true,json:async()=>({ticket:'sample'})});
global.WebSocket=class{static OPEN=1;readyState=1;constructor(){order.push('socket');socket=this}send(){}close(){}};
const settle=()=>new Promise(done=>setImmediate(()=>setImmediate(done)));
const state=()=>({order:order.splice(0),notice,open:tracks.filter(t=>!t.stopped).length,
  outputs:contexts.filter(c=>!c.closed).length,dock:!get('voiceDock').hidden,
  timers:[...timers.values()].map(t=>t.ms)});
(async()=>{
  require('./voice_ui.js');
  const click=name=>get('voice'+name).onclick({stopPropagation(){}});
  get('voiceSetup').hidden=true;
  click('Start');
  await settle();
  const seen=[state()];
  if(fault==='cancelled'){click('Start');release?.();await settle();seen.push(state())}
  if(fault==='stuck'){
    for(const {run} of [...timers.values()])run();
    await settle();seen.push(state());
    if(!get('voiceDock').hidden)click('Start');
  }
  if(!fault)click('Start');
  // A second start works after each of these.
  armed='';notice=undefined;get('voiceSetup').hidden=true;
  click('Start');
  await settle();
  socket?.onmessage({data:JSON.stringify({ready:'CPU-Light'})});
  seen.push({...state(),status:get('voiceStatus').textContent});
  click('Start');
  seen.push(state());
  console.log(JSON.stringify(seen));
})().catch(error=>{console.error(error);process.exit(1)});
"""


def start(device, fault=""):
    done = subprocess.run(["node", "-e", SCRIPT, AGENTS[device], fault], capture_output=True, text=True,
                          cwd=Path(__file__).resolve().parents[1])
    assert done.returncode == 0, done.stderr
    *seen, again, closed = json.loads(done.stdout)
    opened = ["microphone", *OUTPUT] if device == "android" else [*OUTPUT, "microphone"]
    assert again["order"] == [*opened, "socket"]
    assert (again["open"], again["outputs"], again["dock"], again["status"]) == (1, 1, True, "Listening")
    assert (closed["open"], closed["outputs"], closed["dock"], closed["timers"]) == (0, 0, False, [])
    return opened, seen


@pytest.mark.parametrize("device", AGENTS)
def test_only_android_opens_the_output_after_the_microphone(device):
    opened, [first] = start(device)
    assert first["order"] == [*opened, "socket"]
    assert (first["open"], first["outputs"], first["timers"]) == (1, 1, [15000])


@pytest.mark.parametrize("device", AGENTS)
@pytest.mark.parametrize("fault, last, notice", [
    ("denied", "microphone", "Microphone access denied"),
    ("no-output", "context", "Voice startup failed · Use text"),
    ("resume", "resume", "Voice startup failed · Use text"),
    ("worklet", "worklet", "AudioWorklet failed to start"),
])
def test_a_failed_start_leaves_nothing_open(device, fault, last, notice):
    opened, [failed] = start(device, fault)
    assert failed["order"] == opened[:opened.index(last) + 1]
    assert failed["notice"] == notice
    assert (failed["open"], failed["outputs"], failed["dock"], failed["timers"]) == (0, 0, False, [])


@pytest.mark.parametrize("device", AGENTS)
def test_a_microphone_allowed_after_closing_is_released(device):
    _, [_, late] = start(device, "cancelled")
    assert (late["order"], late["open"], late["outputs"], late["dock"]) == ([], 0, 0, False)


@pytest.mark.parametrize("device", AGENTS)
def test_an_output_that_never_answers(device):
    _, [waiting, after] = start(device, "stuck")
    if device == "android":  # the microphone is open already, so the wait has an end
        assert (waiting["open"], waiting["timers"]) == (1, [15000])
        assert (after["open"], after["outputs"], after["dock"]) == (0, 0, False)
        assert after["notice"] == "Voice startup timed out · Retry or install models first"
    else:
        assert (waiting["order"], waiting["open"], waiting["timers"]) == (OUTPUT[:2], 0, [])
