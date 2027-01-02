"""Isolated voice protocol tests. No model, microphone or agent required."""
import asyncio
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys

from aiohttp import web, WSMsgType
from aiohttp.test_utils import TestClient, TestServer
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend
import voice_gateway
import voice_profiles
import voice_setup


def test_persona_voices():
    script = """
    const assert=require('node:assert/strict');
    const source=require('node:fs').readFileSync('voice_ui.js','utf8');
    const OrreryDemo={on:false,mask:name=>name};
    const resolve=new Function('OrreryDemo',source.slice(source.indexOf('const speakers='),
      source.indexOf('const el='))+';return speakerFor')(OrreryDemo);
    const groups={
      Edwin:'Archimedes Darwin Edison Einstein Fabre Galileo Gauss Mendeleev',
      Preston:'Arrhenius Bell Boltzmann Euler Fermi Feynman Guericke Kepler Koch Linnaeus Maxwell Ostwald Pasteur Pauling Planck Watt Yukawa',
      Easton:'Bohr Bose Copernicus Dirac Faraday Hooke Hubble Langmuir Lavoisier Leeuwenhoek Mendel Newton Pascal Ramanujan Tesla Turing Vesalius',
      Hadley:'Curie Goodall Hopper',
      Harper:'Franklin Lamarr Lovelace Noether Somerville'
    };
    for(const [key,names] of Object.entries(groups)){
      for(const name of names.split(' ')){
        OrreryDemo.on=false;
        assert.equal(resolve('Example'+name+'@Curie'),key);
        OrreryDemo.on=true;
        assert.equal(resolve('Example'+name),key);
      }
    }
    OrreryDemo.mask=name=>name.replace('Hidden','***');
    assert.equal(resolve('HiddenCurie'),'Preston');
    assert.equal(resolve('ExampleCurie'),'Hadley');
    OrreryDemo.on=false;
    assert.equal(resolve('Custom@Tesla'),'Preston');
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def test_playback_logging(capsys):
    normal = dict(event="playback_end", aec=False, peak_rms=0.123456)
    stopped = dict(normal, event="barge_in_stop", aec=True, latency_ms=252)
    for record in (stopped, normal):
        assert voice_gateway.log_playback("metrics:" + json.dumps(record))
        line = capsys.readouterr().err
        assert line.startswith("[orrery voice] ") and line.endswith("\n")
        logged = json.loads(line.removeprefix("[orrery voice] "))
        assert datetime.fromisoformat(logged.pop("timestamp")).tzinfo == timezone.utc
        assert logged == dict(record, peak_rms=0.1235)
    invalid = [dict(normal, event="private"), dict(normal, extra="private"),
               dict(normal, timestamp="2026-12-18T00:00:00.000+00:00"),
               dict(normal, aec=1), dict(normal, latency_ms=0), dict(normal, event="barge_in_stop"),
               dict(stopped, aec=False)]
    invalid += [dict(normal, peak_rms=x) for x in (True, "private", -1, 1.001, float("inf"), float("nan"))]
    invalid += [dict(stopped, latency_ms=x) for x in (False, "private", -1, 60001, 1.0)]
    for record in invalid:
        assert not voice_gateway.log_playback("metrics:" + json.dumps(record))
    assert not voice_gateway.log_playback("metrics:" + " " * 1024 + json.dumps(normal))
    assert not voice_gateway.log_playback('metrics:{"event":"private",' + json.dumps(normal)[1:])
    assert not voice_gateway.log_playback("metrics:private")
    assert not capsys.readouterr().err


def test_capture_frames():
    script = """
    const assert=require('node:assert/strict');
    global.currentTime=0;
    global.AudioWorkletProcessor=class {port={postMessage:m=>this.frames.push(m)};};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    for(const rate of [44100,48000]){
      global.sampleRate=rate;
      const node=new Capture(), frames=[];
      node.frames=frames;
      for(let offset=0;offset<rate;offset+=128){
        const block=new Float32Array(Math.min(128,rate-offset));
        node.process([[block,block.map(()=>0.5)]]);
      }
      assert.equal(frames.length,50);
      const frame=new DataView(frames[0].pcm);
      assert.equal(frame.byteLength,641);
      assert.equal(frame.getUint8(0),1);
      assert.equal(frame.getInt16(1,true),8192);
      node.process([[new Float32Array(rate/50)]]);
      assert.equal(frames.at(-1).level,0);
      const echo=new Float32Array(rate/50).fill(1);
      node.process([[echo.subarray(0,100)]]);
      node.port.onmessage({data:{generation:1,mode:'pause'}});
      node.process([[echo]]);
      node.port.onmessage({data:{generation:2,mode:'listen'}});
      node.process([[echo]]);
      assert.equal(frames.length,51);
      global.currentTime+=1;
      node.process([[new Float32Array(rate/50)]]);
      assert.equal(frames.at(-1).generation,2);
      assert.equal(frames.at(-1).level,0);
      node.port.onmessage({data:{generation:3,mode:'monitor',clip:1}});
      const count=frames.length;
      for(let i=0;i<5;i++)node.process([[echo]]);
      for(let i=0;i<20;i++)node.process([[echo.map(()=>0.03)]]);
      for(let i=0;i<11;i++)node.process([[echo.map(()=>0.08)]]);
      assert.equal(frames.length,count);
      node.process([[echo]]);
      assert.deepEqual(frames.at(-1),{generation:3,detected:true,clip:1});
      node.process([[echo]]);
      assert.equal(node.generation,3);
      // A partial pre-stop frame cannot shorten the 100 ms decay window.
      node.process([[echo.subarray(0,rate/100+1)]]);
      node.port.onmessage({data:{generation:4,mode:'confirm'}});
      for(let i=0;i<5;i++)node.process([[new Float32Array(rate/50)]]);
      assert.equal(node.after,5);
      assert.equal(node.index,0);
      assert.equal(node.phase,0);
      for(let i=0;i<6;i++)node.process([[echo]]);
      const roll=frames.at(-1).preRoll;
      assert.equal(roll.length,30);
      assert.ok(new Uint8Array(roll[19]).every(byte=>byte===0));
      assert.equal(new DataView(roll[6]).getInt16(1,true),2621);
      node.process([[echo]]);
      assert.equal(frames.at(-1).generation,4);
      node.port.onmessage({data:{generation:5,mode:'listen'}});
      node.process([[echo]]);
      assert.equal(frames.at(-1).generation,4);
      node.port.onmessage({data:{generation:5,mode:'monitor',clip:1}});
      for(let i=0;i<12;i++)node.process([[echo.map(()=>i===6?0.01:0.038)]]);
      assert.ok(frames.at(-1).detected);
      node.port.onmessage({data:{generation:6,mode:'monitor',clip:2}});
      for(let i=0;i<23;i++)node.process([[echo]]);
      assert.equal(node.ring.length,22);
      node.port.onmessage({data:{generation:7,mode:'confirm'}});
      for(let i=0;i<11;i++)node.process([[echo]]);
      assert.deepEqual(frames.at(-1),{generation:7,preRoll:[]});
    }
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def test_install_is_atomic_and_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path)
    body = b"verified"
    monkeypatch.setitem(voice_profiles.MANIFEST, "test", ("fixture", "revision", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"corrupt!"))
    with pytest.raises(ValueError):
        voice_profiles.install("test")
    assert not (tmp_path / "test").exists()
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(body))
    assert (voice_profiles.install("test") / "data").read_bytes() == body
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", None)
    assert voice_profiles.install("test").is_dir()


def test_profiles(monkeypatch):
    monkeypatch.setattr(voice_profiles.platform, "system", lambda: "Linux")
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    for memory, result in [(4095, "CPU-Light"), (4096, "CUDA")]:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: str(memory).encode())
        assert voice_profiles.detect() == result
    monkeypatch.setattr(voice_profiles.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(voice_profiles.platform, "machine", lambda: "arm64")
    assert voice_profiles.detect() == "MLX"


def test_authenticated_voice(monkeypatch):
    async def run():
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        children = []
        spawn = asyncio.create_subprocess_exec
        async def fixture(*args, **kwargs):
            child = await spawn(sys.executable, "-u", "-c", """
import sys,json,time
print(json.dumps(dict(ready="CPU-Light")))
if sys.argv[1]=="1": time.sleep(30)
for line in sys.stdin.buffer:
    generation,length,language,voiced=line.split()
    assert (language, int(voiced)) in ((b"ja", 3), (b"en", 1550), (b"en", 14949))
    generation=int(generation)
    onset=b"o"*640 if int(voiced)==3 else b""
    assert sys.stdin.buffer.read(int(length))==onset+bytes((int(voiced)+50)*640)
    if generation == 4:
        time.sleep(1.4)
    print(json.dumps(dict(text="hello", generation=generation)))
""", str(len(children)), **kwargs)
            children.append(child)
            return child
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        async with TestClient(TestServer(app)) as client:
            origin = str(client.make_url("/")).rstrip("/")
            headers = {"Origin": origin}
            assert (await client.post("/voice/session")).status == 403
            assert (await client.post("/voice/session", headers={"Origin": "https://invalid.example"})).status == 403

            async def issue():
                response = await client.post("/voice/session", headers=headers)
                return (await response.json())["ticket"]

            async def connect(key):
                ws = await client.ws_connect("/voice/ws", headers=headers)
                await ws.send_str(key)
                return ws

            async def ready(ws):
                # A worker that is still warming reports its progress first.
                while "progress" in (event := await ws.receive_json()):
                    pass
                assert "ready" in event

            key = await issue()
            assert not children
            ws = await connect(key)
            await ready(ws)
            replay = await connect(key)
            assert (await replay.receive()).type == WSMsgType.CLOSE
            second = await connect(await issue())
            assert "error" in await second.receive_json()
            await second.close()
            assert len(children) == 1
            await ws.send_bytes(bytes([1])*641)
            await ws.send_str("playback")
            await ws.send_bytes(bytes([1])*641)
            for _ in range(50):
                await ws.send_bytes(bytes(641))
            await ws.send_str("playback_end")
            await ws.send_bytes(bytes([0])+bytes([1])*640)
            await ws.send_str("barge_in")
            await ws.send_str("language:ja")
            await ws.send_bytes(bytes([0]) + b"o"*640)
            await ws.send_bytes(bytes([1]) + bytes(640))
            await ws.send_str("language:en")
            for _ in range(2):
                await ws.send_bytes(bytes([1]) + bytes(640))
            for _ in range(50):
                await ws.send_bytes(bytes(641))
            assert await ws.receive_json() == {"generation": 3, "text": "hello"}
            # Send 31 seconds, then the largest complete turn through the real pipe.
            for count in (1550, 14949):
                for _ in range(count):
                    await ws.send_bytes(bytes([1]) + bytes(640))
                for _ in range(50):
                    await ws.send_bytes(bytes(641))
                assert await asyncio.wait_for(ws.receive_json(), 10) == {"generation": 3, "text": "hello"}
            # Generation 4 computes longer than the pipe drain deadline. Generation 5
            # is larger than the pipe and must wait without starting that deadline.
            for _ in range(2):
                await ws.send_str("barge_in")
                for _ in range(1550):
                    await ws.send_bytes(bytes([1]) + bytes(640))
                for _ in range(50):
                    await ws.send_bytes(bytes(641))
            assert await asyncio.wait_for(ws.receive_json(), 5) == {"generation": 5, "text": "hello"}
            await ws.close()
            await children[0].wait()
            # A worker that never reads must not hold the exclusive slot.
            monkeypatch.setattr(voice_gateway, "DRAIN_SECONDS", 0.1)
            await asyncio.sleep(0.05)
            ws = await connect(await issue())
            await ready(ws)
            for _ in range(1400):
                await ws.send_bytes(bytes([1])+bytes(640))
            for _ in range(50):
                await ws.send_bytes(bytes(641))
            await asyncio.wait_for(children[1].wait(), 2)
            await ws.close()
            # Longer than a busy computer needs to start the worker.
            monkeypatch.setattr(voice_gateway, "IDLE_SECONDS", 2)
            await asyncio.sleep(0.05)
            ws = await connect(await issue())
            await ready(ws)
            for _ in range(6):
                await ws.send_bytes(bytes(641))
                await asyncio.sleep(0.02)
            assert "error" in await ws.receive_json()
            await ws.close()
            await children[2].wait()

    asyncio.run(asyncio.wait_for(run(), timeout=20))


def test_optional_dependencies_and_assets():
    root = Path(__file__).resolve().parents[1]
    for name in ("voice_ui.js", "voice_worklet.js"):
        assert orrery_backend.PUBLIC_FILES["/" + name] == name
        subprocess.run(["node", "--check", str(root / name)], check=True)
    # No site packages or GPU probe. EOF declines setup without downloading.
    import tempfile
    with tempfile.TemporaryDirectory() as home:
        result = subprocess.run([sys.executable, "-S", "voice_profiles.py", "launch",
                                 "--profile", "CPU-Light"], input=b"", env={"HOME": home},
                                cwd=root, capture_output=True, timeout=5, check=True)
        assert b'"install"' in result.stdout
        assert not list(Path(home).rglob("venv-*"))


def test_expired_session():
    async def run():
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_get("/voice/ws", gateway.connect)
        async with TestClient(TestServer(app)) as client:
            origin = str(client.make_url("/")).rstrip("/")
            gateway.tickets["expired"] = (origin, 0)
            ws = await client.ws_connect("/voice/ws", headers={"Origin": origin})
            await ws.send_str("expired")
            assert (await ws.receive()).data == 1008
            assert not gateway.busy

    asyncio.run(run())


@pytest.mark.parametrize("entry", ["root", "lock", "target", "file", "hash", "revision", "owner", "type"])
@pytest.mark.parametrize("mode", ["install", "launch"])
def test_untrusted_cache(monkeypatch, tmp_path, entry, mode, capsys):
    root = tmp_path / "cache"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    profile = "CPU-Light"
    body = b"model"
    monkeypatch.setitem(voice_profiles.MANIFEST, profile, ("fixture", "revision", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(body))
    target = voice_profiles.install(profile)
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", None)
    if entry in ("root", "lock", "target", "file"):
        path = dict(root=root, lock=root / ".install.lock", target=target, file=target / "data")[entry]
        external = tmp_path / "external"
        path.rename(external)
        path.symlink_to(external)
    elif entry == "hash":
        (target / "data").write_bytes(b"other")
    elif entry == "owner":
        monkeypatch.setattr(voice_profiles.os, "getuid", lambda: -1)
    elif entry == "type":
        (target / "data").unlink()
        (target / "data").mkdir()
    else:
        (target / ".revision").write_bytes(b"other")
    if mode == "install":
        with pytest.raises(voice_profiles.UnsafeCache):
            voice_profiles.main(["install", "--profile", profile])
    else:
        voice_profiles.main(["launch", "--profile", profile])
        assert "verification failed" in capsys.readouterr().out
    if entry in ("root", "lock", "target", "file"):
        assert external.exists() and path.is_symlink()


def test_macos_microphone_entitlement():
    import json
    import plistlib

    root = Path(__file__).resolve().parents[2] / "app" / "src-tauri"
    config = json.loads((root / "tauri.macos.conf.json").read_text())
    path = config["bundle"]["macOS"]["entitlements"]
    assert path == "Entitlements.plist"
    assert plistlib.loads((root / path).read_bytes()) == {"com.apple.security.device.audio-input": True}
    assert plistlib.loads((root / "Info.plist").read_bytes())["NSMicrophoneUsageDescription"]


@pytest.mark.parametrize("stall", ["ticket", "socket", "connect", "toggles", "setup",
                                   "early", "reverse", "multiple", "switch", "saved-ja", "saved-en", "invalid-lang", "blocked-lang",
                                   "NotAllowedError", "NotFoundError", "NotReadableError",
                                   "worklet", "session", "startup", "captions", *[f"talk-codex-{case}" for case in
                                     ("paste","pane","localpane","input_disabled","input_target_changed","input_epoch_changed","unexpected","input_busy","network","mail","before","interrupt","quote","expired","replaced","lost","omitted","unknown","legacy","legacy_instance","legacy_instance_demo","missing","other","multiple","stale",
                                      "leading","space","junk","unsafe","different","slug","noid","badid","zero","offline","noepoch","revision","notfound","unprepared","ambiguous","changed")],
                                   *[f"talk-{program}-{route}" for program in
                                     ("claude", "codex", "dsh", "hermes", "antigravity")
                                     for route in ("local", "tab", "party")]])
def test_direct_toggles_and_startup_cleanup(stall):
    script = """
    const assert=require('node:assert/strict');
    const controls={};
    const get=id=>controls[id]??={children:[],after(){},rows:[],append(...items){this.rows.push(...items)},replaceChildren(){this.rows=[]},focus(){},setAttribute(k,v){this[k]=v},toggleAttribute(){},getContext:()=>({clearRect(){}})};
    let deadline,stopped=false,closed=false,socketClosed=false;
    global.window=global;
    global.document={documentElement:{dataset:{}},getElementById:get,createElement:()=>({append(title,text){this.text=text}}),
      createTextNode:text=>text};
    global.location={host:'fixture'};
    let keydown;
    global.addEventListener=(type,callback)=>{if(type==='keydown')keydown=callback};
    global.matchMedia=()=>({matches:false});
    global.getComputedStyle=()=>({color:'white'});
    global.setTimeout=callback=>{deadline=callback;return 1};
    let notice;
    global.showToast=message=>{notice=message};
    global.confirm=()=>false;
    const saved=new Map();
    global.localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
    const mode=process.argv[1];
    let ws,requests=0;
    const fail=name=>{throw Object.assign(Error('private device details'),{name})};
    global.OrreryDemo={ready:Promise.resolve(),mask:s=>s.replaceAll('PrivateFolder','***')};
    global.OrreryConversationSource={Source:class{}};
    global.loadCockpitAsset=async()=>{};
    global.promptRecipients={names:[],hasRemote:()=>false};
    global.promptRecipientRevision=0;
    global.activeRemoteTab=()=>null;
    let name='Fixture',provider='one';
    global.captureComposerTarget=()=>({session:name,incarnation:'bound'});
    global.currentAgentNamed=()=>({running:true,program:'codex',provider});
    global.sameSteerTarget=()=>true;
    global.AudioContext=class{
      get currentTime(){return global.currentTime+0.032}
      audioWorklet={addModule:async()=>{if(mode==='worklet')fail('NotAllowedError')}};
      createMediaStreamSource(){
        return {connect(){if(mode==='connect')throw Error('disconnected')}};
      }
      async resume(){if(mode==='startup')fail('NotAllowedError')}
      async close(){closed=true}
    };
    global.currentTime=1;
    global.sampleRate=16000;
    global.AudioWorkletProcessor=class{port={postMessage:data=>voiceNode.port.onmessage({data})}};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    const processor=new Capture();
    const feed=(n,level=0.1)=>{
      for(let i=0;i<n;i++){
        processor.process([[new Float32Array(320).fill(level)]]);
        global.currentTime+=0.020;
      }
    };
    global.AudioWorkletNode=class{
      port={postMessage:data=>processor.port.onmessage({data})};
      connect(){global.voiceNode=this}
      disconnect(){}
    };
    const track={stop(){stopped=true}};
    if(!mode.endsWith('-party'))track.getSettings=()=>({echoCancellation:!mode.endsWith('-local')&&!mode.endsWith('-before')});
    Object.defineProperty(global,'navigator',{value:{mediaDevices:{
      getUserMedia:async()=>{requests++;if(mode.startsWith('Not'))fail(mode);return {getTracks:()=>[track],getAudioTracks:()=>[track]}}
    }}});
    const ticket=process.argv[1]==='ticket';
    global.fetch=async()=>ticket?new Promise(()=>{}):{ok:mode!=='session',json:async()=>({ticket:'sample'})};
    global.WebSocket=class{static OPEN=1;sent=[];constructor(url){ws=this;this.url=url}send(s){this.sent.push(s)}close(){socketClosed=true}};
    get('voiceDetails').hidden=true;
    const code=mode.startsWith('saved-')?mode.slice(6):'auto';
    if(mode==='invalid-lang')saved.set('oc-voice-language','unsupported');
    if(mode==='blocked-lang')global.localStorage.getItem=()=>{throw Error('denied')};
    if(code!=='auto')saved.set('oc-voice-language',code);
    require('./voice_ui.js');
    assert.equal(get('voiceSensitivity').value,'standard');
    get('voiceSensitivity').value='high';
    get('voiceSensitivity').onchange();
    assert.equal(saved.get('oc-voice-sensitivity'),'high');
    saved.delete('oc-voice-sensitivity');
    const click=name=>get('voice'+name).onclick({stopPropagation(){}});
    get('voiceSetup').hidden=true;
    click('Start');
    assert.equal(get('voiceSetup').hidden,true);
    assert.equal(saved.size,mode==='invalid-lang'||code!=='auto'?1:0);
    assert.equal(get('voiceCode').textContent,code==='auto'?'Auto':code.toUpperCase());
    if(mode==='early'||mode==='switch'){
      click('Talk');
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
      assert.equal(get('voiceStatus').textContent,'Starting');
    }
    setImmediate(async()=>{
      const expected={
        NotAllowedError:'Microphone access denied',NotFoundError:'No microphone found',
        NotReadableError:'Microphone unavailable',worklet:'AudioWorklet failed to start',
        session:'Voice session request failed',startup:'Voice startup failed · Use text'
      }[mode];
      if(expected){
        assert.equal(notice,expected);
        assert.ok(closed&&get('voiceDock').hidden);
        assert.equal(stopped,mode==='session');
        return;
      }
      assert.equal(requests,1);
      assert.equal(stopped,false);
      if(['early','reverse','multiple','switch','saved-ja','saved-en','invalid-lang','blocked-lang'].includes(mode)){
        ws.readyState=1;
        ws.onopen();
        assert.equal(ws.sent.at(-1),'language:'+code);
        ws.sent.length=0;
        const emit=event=>ws.onmessage({data:JSON.stringify(event)});
        emit({progress:'Checking voice setup'});
        if(mode==='reverse'){
          click('Talk');
          assert.equal(get('voiceTalk')['aria-pressed'],'true');
          click('Dict');
          assert.equal(get('voiceDict')['aria-pressed'],'true');
        }
        if(mode==='multiple'){
          promptRecipients.names=['One','Two'];
          click('Talk');
          assert.equal(notice,'Select one active agent');
        }
        if(mode==='switch')global.promptRecipientRevision++;
        assert.deepEqual(ws.sent,[]);
        emit({ready:'CPU-Light'});
        if(mode==='early'){
          assert.deepEqual(ws.sent,['barge_in','tts:on']);
          emit({tts:'ready',epoch:1});
          emit({generation:0,text:'stale'});
          assert.equal(get('voiceTalk')['aria-pressed'],'true');
        }else{
          assert.ok(!ws.sent.includes('tts:on'));
          assert.notEqual(get('voiceTalk')['aria-pressed'],'true');
        }
        assert.equal(get('voiceStatus').textContent,'Listening');
        if(mode.startsWith('saved-')){
          get('voiceLanguage').focus=()=>{};
          get('voiceOptions').onclick({target:{closest:()=>({dataset:{language:'auto'}})}});
          assert.equal(saved.get('oc-voice-language'),'auto');
        }
        if(mode==='early'){
          get('voiceOptions').hidden=true;
          keydown({key:'Escape',preventDefault(){},stopImmediatePropagation(){}});
          assert.ok(get('voiceDock').hidden&&socketClosed);
        }else click('Close');
        return;
      }
      if(mode.startsWith('talk-')){
        const [_,program,route]=mode.split('-'),peer=route!=='local'&&route!=='localpane';
        global.crypto??=require('node:crypto').webcrypto;
        global.promptBusy=false;
        global.promptFiles={entries:[],pending:false};
        global.pendingAgentAction=global.inspectPrompt=()=>false;
        global.readerApproval=global.readerReply=null;
        global.composerVocabulary=global.remoteVocabulary=()=>({program});
        global.promptInput={value:'draft',dispatchEvent(){}};
        global.pushPromptHistory=()=>{};
        global.remoteRelayErrorMessage=code=>code;
        global.currentAgentNamed=()=>({running:true,program,provider:'local'});
        const instance=(route==='party'||route==='legacy_instance'||route==='legacy_instance_demo')
          ?'01234567-89ab-cdef-0123-456789abcdef':'a'.repeat(32);
        const label=route==='party'?'Peer':'peer';
        if(route==='legacy_instance_demo')OrreryDemo.on=true;
        const agent={...currentAgentNamed(),name:'Fixture',peer_id:label,isLocal:false,
          agent_id:route==='party'?'9':9,mail_instance_id:instance};
        const tab={name:'Fixture',machine:'peer',key:'Fixture@peer',agent};
        global.peerSnapshotPending=false;
        global.peerSnapshotCurrent=true;
        global.OrreryPeerFixture={isEnabled:()=>true};
        global.peerLatestSnapshot={configured:true,machines:[{peer_id:label,slug:'peer',isLocal:false,
          mail_instance_id:instance,connection:{state:'connected',directory_stale:false}}],agents:[agent]};
        global.remoteTabs=new Map();
        global.remoteMachineRecordFor=()=>({offline:false});
        global.remoteTabKeyOf=()=>tab.key;
        global.programForRecord=()=>program;
        global.remoteTextRefusal=()=>null;
        global.trackPrompt=()=>({publish(){},cancel(){}});
        const html=require('fs').readFileSync('cockpit.html','utf8');
        for(const [start,end] of [['function peerAgentId','async function openPeerStickerReader'],
          ['function validMailInstanceId','async function peerStickerPin'],
          ['async function acquireRemoteTerminalSession','async function uploadRemoteAttachments'],
          ['function withReference','function clearDeliveredDraft'],
      ['async function relayRemotePrompt','async function sendRemoteTabPrompt']]){
          (0,eval)(html.slice(html.indexOf(start),html.indexOf(end,html.indexOf(start))));
        }
        const party=route==='party'||route==='replaced';
        if(party){
          promptRecipients.hasRemote=()=>true;
          promptRecipients.selectedParties=()=>[{isLocal:false}];
          global.remoteTabForParty=()=>({...tab,agent:{...agent}});
        }else if(peer)global.activeRemoteTab=()=>tab;
        let sent='',sends=0,source;
        const run=async text=>{
          sends++;sent=text;
          return [route==='localpane'?{status:'unknown',reason:'pane-changed'}:{status:'accepted'}];
        };
        global.sendPreparedPrompt=async(records,text)=>{assert.ok(!peer);return run(text)};
        const events=()=>[
          ...(route==='mail'?[{kind:'mail',id:'m1',role:'user',text:'notice'}]:[]),
          ...(route==='before'?[{kind:'text',role:'user',id:'old',text:'Other input'},
            {kind:'text',role:'assistant',id:'oldreply',text:'Skip this'}]:[]),
          {kind:'text',role:'user',id:'q',text:route==='quote'?'Quoted: '+sent:sent},
          ...(route==='mail'?[{kind:'mail',id:'m2',role:'assistant',text:'notice'}]:[]),
          ...(route==='interrupt'?[{kind:'text',role:'user',id:'new',text:'New question'}]:[]),
          {kind:'text',role:'assistant',id:'a',text:'PrivateFolder passed.'}];
        OrreryConversationSource.Source.prototype.read=async()=>({after:'cursor',events:sent?events():[]});
        const declined=['legacy','missing','other','multiple','stale','leading','space','junk','unsafe','different','slug','noid','badid','zero','offline','noepoch','revision','notfound','unprepared','ambiguous','changed'];
        const response=(payload,status=200)=>({ok:status===200,status,json:async()=>payload});
        global.fetch=async(url,opts)=>{
          const target={name:'Fixture',mail_instance_id:instance,mail_agent_id:9,choice:'choice',revision:'rev'};
          const epoch='epoch';
          if(url.endsWith('/terminal')){
            if(route==='legacy_instance'||route==='legacy_instance_demo'){
              assert.equal(opts?.headers?.['X-ORRERY-Mobile-Instance-Identity'],'1');
              return response({enabled:true,epoch:route==='noepoch'?'':epoch,
                supported:'legacy-managed-pane',instance_identity:true});
            }
            return response({enabled:true,epoch:route==='noepoch'?'':epoch,
              supported:route==='legacy'?'legacy-managed-pane':'fresh-managed-pane'});
          }
          if(url.endsWith('/targets')){
            if(route==='legacy_instance'||route==='legacy_instance_demo'){
              assert.equal(opts?.headers?.['X-ORRERY-Mobile-Instance-Identity'],'1');
            }
            const body=JSON.parse(opts.body);
            assert.equal(body.mail_instance_id,instance);
            assert.equal(body.mail_agent_id,9);
            if(route==='other')target.mail_agent_id++;
            if(route==='missing')delete target.mail_instance_id;
            return response({epoch,targets:route==='multiple'?[target,target]:[target],truncated:false});
          }
          if(url.endsWith('/preview')){
            if(route==='revision')delete target.revision;
            return response({epoch,target});
          }
          if(url.endsWith('/prepare')){
            sent=JSON.parse(opts.body).text;
            if(route==='notfound')return response({},404);
            if(route==='changed')agent.agent_id=10;
            return response({epoch,target,intent:'intent',confirmation:'confirmation',
              text:JSON.parse(opts.body).text,state:route==='unprepared'?'refused':'prepared'});
          }
          if(url.endsWith('/commit')){
            sends++;
            if(route==='paste'||route==='pane'){
              return response({state:'unknown',error:route==='paste'?'paste-unconfirmed':'pane-changed',ok:false});
            }
            if(route==='network')throw new TypeError('Failed to fetch');
            if(route.startsWith('input_')||route==='unexpected'){
              return response({state:'refused',error:route,ok:false});
            }
            return response({state:'accepted',ok:true});
          }
          assert.ok(url.endsWith('/peer-relay/peer/view/conversation?name=Fixture'));
          if(route==='expired'&&sent){
            global.performance={now:()=>31000};
            return response({ok:true,agent:'Fixture',events:[{id:'anchor',kind:'text',role:'assistant',text:'old'}]});
          }
          const first={id:sent&&route==='lost'?'lost':'anchor',kind:'text',role:'assistant',text:'old'};
          return response({ok:true,agent:sent&&route==='unknown'?undefined:'Fixture',
            omitted:sent&&route==='omitted',events:sent?[first,...events()]:[first]});
        };
        AudioContext.prototype.decodeAudioData=async()=>({});
        AudioContext.prototype.createBufferSource=()=>source={connect(){},start(){},stop(){this.stopped=true}};
        const emit=event=>ws.onmessage({data:JSON.stringify(event)});
        ws.readyState=1;
        if(route==='expired')global.performance={now:()=>0};
        if(party)click('Talk');
        if(route==='replaced')agent.agent_id='10';
        emit({ready:'CPU-Light'});
        if(route==='replaced'){
          assert.equal(get('voiceDict')['aria-pressed'],'true');
          assert.ok(!ws.sent.includes('tts:on'));
          assert.equal(sends,0);
          click('Close');
          return;
        }
        if(!party)click('Talk');
        assert.deepEqual(ws.sent,['barge_in','tts:on']);
        emit({tts:'install'});
        click('Proceed');
        assert.equal(ws.sent.at(-1),'tts:install');
        emit({tts:'ready'});
        if(!peer){
          const normal=sendPreparedPrompt;
          let attempts=0;
          for(const [status,reason,caption] of [
            ['unknown','paste-unconfirmed','Check terminal · Not confirmed'],
            ['unknown','screen-changed-before-key','Check terminal · Not confirmed'],
            ['refused','editor-not-empty','Check terminal draft'],
            ['refused','editor-not-ready','Not sent · Check terminal'],
            ['network',null,'Check terminal · Not confirmed']
          ]){
            // Only a full terminal editor is tried again, for about three seconds.
            const clash=reason==='editor-not-empty',expected=attempts+(clash?7:1);
            const timer=global.setTimeout;
            if(clash)global.setTimeout=f=>setImmediate(f);
            global.sendPreparedPrompt=async()=>{
              attempts++;
              if(status==='network')throw new TypeError('Failed to fetch');
              return [{status,reason}];
            };
            emit({generation:1,text:'Pending'});
            for(let i=0;i<(clash?60:1);i++)await new Promise(setImmediate);
            global.setTimeout=timer;
            assert.equal(attempts,expected);
            assert.equal(get('voiceTalk')['aria-pressed'],'true');
            assert.equal(get('voiceStatus').textContent,'Listening');
            assert.equal(get('voiceCaption').textContent,caption);
            assert.ok(!ws.sent.includes('tts:off'));
          }
          global.sendPreparedPrompt=normal;
        }
        const invalid={leading:'09',space:' 9',junk:'9a',unsafe:'9007199254740992'};
        if(route in invalid)agent.agent_id=invalid[route];
        if(route==='different')peerLatestSnapshot.agents=[{...agent,agent_id:'10'}];
        if(route==='slug')tab.machine='other';
        if(route==='noid')delete agent.agent_id;
        if(route==='badid')agent.mail_instance_id='A'.repeat(32);
        if(route==='zero')agent.agent_id=0;
        if(route==='offline')agent.running=false;
        if(route==='stale')peerLatestSnapshot.machines[0].connection.directory_stale=true;
        if(route==='ambiguous')peerLatestSnapshot.agents.push({...agent});
        emit({generation:1,text:'Review'});
        await new Promise(setImmediate);
        assert.equal(sends,declined.includes(route)?0:1);
        if(sends)assert.ok(sent.startsWith('Review [Voice '));
        assert.equal(promptInput.value,'draft');
        if(['pane','localpane','input_disabled','input_target_changed','input_epoch_changed','unexpected'].includes(route)){
          assert.equal(get('voiceDict')['aria-pressed'],'true');
          assert.equal(get('voiceTalk')['aria-pressed'],'false');
          assert.equal(ws.sent.at(-1),'tts:off');
          emit({generation:2,text:'Next'});
          await new Promise(setImmediate);
          assert.equal(promptInput.value,'draft Next');
          assert.equal(sends,1);
        }else if(route==='paste'||route==='network'||route==='input_busy'){
          assert.equal(get('voiceTalk')['aria-pressed'],'true');
          assert.equal(get('voiceStatus').textContent,'Listening');
          assert.equal(get('voiceCaption').textContent,route==='input_busy'?'Not sent · Check terminal':'Check terminal · Not confirmed');
          assert.ok(!ws.sent.includes('tts:off'));
        }else if(route==='interrupt'||route==='quote'){
          assert.equal(get('voiceTalk')['aria-pressed'],'true');
          assert.equal(get('voiceStatus').textContent,'Listening');
          assert.ok(!ws.sent.some(s=>s.startsWith('tts:say:')||s==='tts:off'));
        }else if(declined.includes(route)||['lost','omitted','unknown','expired'].includes(route)){
          assert.equal(ws.sent.at(-1),'tts:off');
          assert.equal(get('voiceDict')['aria-pressed'],'true');
        }else{
          assert.equal(ws.sent.at(-1),'tts:say:Preston:PrivateFolder passed.');
          const before=ws.sent.length;
          feed(18);
          assert.equal(ws.sent.length,before);
          assert.equal(processor.mode,'pause');
          const data=new ArrayBuffer(8);
          new DataView(data).setUint32(0,2);
          ws.onmessage({data});
          await new Promise(setImmediate);
          assert.equal(get('voiceCaption').textContent,'');
          assert.equal(get('voiceStatus').textContent,'Speaking');
          if(route==='party')assert.equal(get('voiceManualStop').hidden,false);
          if(route==='tab'){
            const send=processor.port.postMessage;
            processor.port.postMessage=data=>{
              if(data.detected){
                get('voiceSensitivity').value='low';
                get('voiceSensitivity').onchange();
                assert.equal(processor.mode,'pending');
              }
              send(data);
            };
          }
          if(route==='mail'||route==='before'||route==='legacy_instance'||route==='legacy_instance_demo'){
            feed(10);
            source.onended();
            feed(20);
            assert.equal(processor.ring.length,0);
            assert.equal(ws.sent.length,before+2);
            assert.ok(ws.sent[before].startsWith('metrics:'));
            const report=JSON.parse(ws.sent[before].slice(8));
            assert.deepEqual(Object.keys(report),['event','aec','peak_rms']);
            assert.equal(report.event,'playback_end');
            assert.equal(report.aec,route!=='before');
            assert.ok(Math.abs(report.peak_rms-0.1)<1e-6);
            assert.equal(ws.sent.at(-1),'tts:next');
            emit({tts:'end',generation:2});
            assert.equal(get('voiceStatus').textContent,'Listening');
            assert.equal(get('voiceTalk')['aria-pressed'],'true');
            click('Close');
            return;
          }
          if(route==='tab'){
            global.document.hidden=true;
            const frame={level:0.08,generation:2,pcm:new ArrayBuffer(641)};
            voiceNode.port.onmessage({data:frame});
            assert.ok(!source.stopped);
            voiceNode.port.onmessage({data:frame});
            assert.ok(!source.stopped);
            assert.ok(!ws.sent.includes(frame.pcm));
          }
          if(route==='tab'){
            if(mode.includes('-dsh-')||mode.includes('-hermes-')){
              let pending;
              processor.port.postMessage=data=>{pending=data};
              feed(12);
              assert.ok(pending.detected);
              if(mode.includes('-dsh-'))click('Dict');
              else keydown({key:'Escape',preventDefault(){},stopImmediatePropagation(){}});
              assert.ok(source.stopped);
              const stoppedAt=ws.sent.length;
              voiceNode.port.onmessage({data:pending});
              assert.equal(ws.sent.length,stoppedAt);
              assert.equal(processor.mode,'listen');
              assert.equal(processor.ring.length,0);
              click('Close');
              return;
            }
            feed(4,0.038);
            feed(2,0.008);
            feed(6,0.05);
            assert.ok(source.stopped);
            assert.ok(ws.sent[before].startsWith('metrics:'));
            const report=JSON.parse(ws.sent[before].slice(8));
            assert.equal(report.event,'barge_in_stop');
            assert.equal(report.aec,true);
            assert.equal(report.latency_ms,252);
            assert.ok(Math.abs(report.peak_rms-0.05)<1e-6);
            assert.equal(ws.sent.at(-1),'barge_in');
            assert.equal(ws.sent.length,before+2);
            if(mode.includes('-codex-')){
              feed(11,0);
              assert.equal(ws.sent.length,before+2);
            }else if(mode.includes('-claude-')){
              keydown({key:'Escape',preventDefault(){},stopImmediatePropagation(){}});
              feed(10);
              assert.equal(ws.sent.length,before+3);
              assert.equal(ws.sent.at(-1),'barge_in');
            }else{
              feed(5,0);
              feed(2,0.038);
              feed(2,0.01);
              feed(1,0.038);
              assert.equal(ws.sent.length,before+2);
              feed(1);
              assert.equal(ws.sent.length,before+25);
              assert.equal(new DataView(ws.sent[before+2]).getInt16(1,true),1245);
            }
            assert.equal(get('voiceStatus').textContent,'Listening');
            click('Close');
            return;
          }
          feed(20);
          assert.equal(ws.sent.length,before);
          assert.ok(!source.stopped);
          get('voiceDock').onclick({target:{closest:()=>false}});
          assert.ok(source.stopped);
          source.onended();
          ws.onmessage({data});
          await new Promise(setImmediate);
          assert.equal(ws.sent.at(-1),'barge_in');
          assert.equal(get('voiceStatus').textContent,'Listening');
          click('Dict');
          assert.equal(get('voiceAuto')['aria-pressed'],'false');
          assert.equal(get('voicePlay')['aria-pressed'],'false');
          assert.equal(ws.sent.at(-1),'tts:off');
        }
        click('Close');
      }else if(mode==='captions'){
        ws.readyState=1;
        ws.onmessage({data:JSON.stringify({ready:'CPU-Light'})});
        let inputs=0;
        global.promptInput={value:'Draft',dispatchEvent:e=>{assert.equal(e.type,'input');inputs++}};
        const dictate=text=>ws.onmessage({data:JSON.stringify({generation:0,text})});
        promptRecipients.hasRemote=()=>true;
        dictate('PrivateFolder');
        click('Auto');
        assert.equal(get('voiceSetup').hidden,true);
        promptRecipients.hasRemote=()=>false;
        promptRecipients.names=['Fixture','Second'];
        dictate('次の');
        dictate('項目。');
        click('Auto');
        assert.equal(get('voiceSetup').hidden,true);
        promptRecipients.names=[];
        dictate('UI');
        dictate('2');
        assert.equal(promptInput.value,'Draft PrivateFolder次の項目。UI 2');
        assert.equal(inputs,5);
        click('Auto');
        assert.equal(get('voiceSetup').hidden,true);
        assert.equal(get('voiceAuto')['aria-pressed'],'true');
        dictate('stale');
        assert.equal(inputs,5);
        global.promptBusy=false;
        global.promptFiles={entries:[],pending:false};
        global.readerApproval=null;
        global.pendingAgentAction=global.inspectPrompt=()=>false;
        global.composerVocabulary=()=>({program:'codex'});
        const delivered=[];
        global.sendPreparedPrompt=async(_,text)=>{delivered.push(text);return [{status:'accepted'}]};
        const caption=(state,text='')=>{
          assert.equal(get('voiceStatus').textContent,state);
          assert.equal(get('voiceCaption').textContent,text);
        };
        let answer,source;
        AudioContext.prototype.decodeAudioData=async()=>({});
        AudioContext.prototype.createBufferSource=()=>source={connect(){},start(){},stop(){this.stopped=true}};
        const emit=event=>ws.onmessage({data:JSON.stringify(event)});
        const audio=async generation=>{
          const data=new ArrayBuffer(8);
          new DataView(data).setUint32(0,generation);
          ws.onmessage({data});
          await new Promise(setImmediate);
          caption('Speaking');
        };
        OrreryConversationSource.Source.prototype.read=async(name,{after})=>{
          if(!after)return {after:'start'};
          return new Promise(resolve=>{answer=resolve});
        };
        const turn=async generation=>{
          ws.onmessage({data:JSON.stringify({generation,text:'Ask PrivateFolder'})});
          caption('Sending','Ask PrivateFolder');
          await new Promise(setImmediate);
          caption('Waiting');
          answer({after:'end',events:[
            {kind:'text',role:'user',text:'Ask PrivateFolder'},
            {kind:'text',role:'assistant',text:'**PrivateFolder** reply'}]});
          await new Promise(setImmediate);
        };
        await turn(1);
        caption('Listening');
        assert.ok(!ws.sent.includes('tts:on'));
        click('Play');
        assert.deepEqual(ws.sent.slice(-2),['barge_in','tts:on']);
        delivered.length=0;
        emit({tts:'install',epoch:2});
        assert.match(get('voiceNote').textContent,/Install JA .*includes Node.js/);
        assert.equal(get('voiceSetup').hidden,false);
        click('Proceed');
        assert.equal(ws.sent.at(-1),'tts:install');
        emit({generation:1,text:'before setup'});
        await new Promise(setImmediate);
        assert.deepEqual(delivered,[]);
        emit({tts:'ready',epoch:2});
        emit({generation:1,text:'late result'});
        await new Promise(setImmediate);
        assert.deepEqual(delivered,[]);
        await turn(2);
        assert.deepEqual(delivered,['Ask PrivateFolder']);
        assert.equal(ws.sent.at(-1),'tts:say:Preston:**PrivateFolder** reply');
        await audio(3);
        source.onended();
        assert.equal(ws.sent.at(-1),'tts:next');
        emit({tts:'end',generation:3});
        caption('Listening');
        let submissions=0;
        global.sendPreparedPrompt=async()=>{submissions++;return []};
        ws.onmessage({data:JSON.stringify({generation:4,text:'still pending'})});
        caption('Sending','still pending');
        click('Auto');
        await new Promise(setImmediate);
        assert.equal(submissions,0);
        caption('Listening');

        // A reader may resolve after cancellation. Keep both promises controllable.
        const reads=[],sent=[];
        OrreryConversationSource.Source.prototype.read=async(name,{after,signal})=>{
          if(!after)return {after:'start'};
          return new Promise(resolve=>reads.push({resolve,signal}));
        };
        global.sendPreparedPrompt=async(records,text)=>{sent.push(text);return [{status:'accepted'}]};
        const speak=async(generation,text)=>{
          ws.onmessage({data:JSON.stringify({generation,text})});
          await new Promise(setImmediate);
        };
        click('Auto');
        assert.equal(get('voiceSetup').hidden,true);
        await speak(6,'first');
        caption('Waiting');
        click('Auto');
        assert.ok(reads[0].signal.aborted);
        click('Auto');
        assert.equal(get('voiceSetup').hidden,true);
        await speak(8,'second');
        caption('Waiting');
        assert.deepEqual(sent,['first','second']);
        const reply=text=>({after:'end',events:[
          {kind:'text',role:'user',text},
          {kind:'text',role:'assistant',text:'reply '+text}]});
        reads[0].resolve(reply('first'));
        await new Promise(setImmediate);
        caption('Waiting');
        assert.ok(!reads[1].signal.aborted);
        await speak(8,'third');
        caption('Still waiting · Repeat after reply');
        for(const key of ['title','aria-label'])
          assert.equal(get('voiceClose')[key],'Stop voice · Still waiting · Repeat after reply');
        assert.deepEqual(sent,['first','second']);
        reads[1].resolve(reply('second'));
        await new Promise(setImmediate);
        await audio(9);
        keydown({key:'Escape',preventDefault(){},stopImmediatePropagation(){}});
        assert.ok(source.stopped);
        assert.equal(ws.sent.at(-1),'barge_in');
        caption('Listening');
        click('Close');
      }else if(mode==='setup'){
        const send=event=>ws.onmessage({data:JSON.stringify(event)});
        send({details:{profile:'CPU-Light',size:500000000,repo:'fixture',revision:'r',
          legacy:['~/irodori'],license:'MIT',packages:['fixture==1'],model:'PrivateFolder/model',venv:'PrivateFolder/env'}});
        send({install:'800 MB'});
        assert.equal(get('voiceSetup').hidden,false);
        assert.equal(get('voiceProceed').textContent,'Install & Start');
        assert.equal(get('voiceInfo').hidden,false);
        click('Info');
        assert.equal(get('voiceDetails').hidden,false);
        assert.ok(JSON.stringify(get('voiceFacts').rows).includes('~/irodori'));
        assert.ok(JSON.stringify(get('voiceFacts').rows).includes('PrivateFolder'));
        assert.deepEqual(ws.sent,[]);
        click('Proceed');
        assert.equal(get('voiceSetup').hidden,true);
        assert.deepEqual(ws.sent,['install']);
        send({progress:'Installing speech packages'});
        assert.equal(get('voiceStatus').textContent,'Installing speech packages');
        send({ready:'CPU-Light'});
        send({generation:0,too_long:true});
        assert.equal(get("voiceCaption").textContent,"Too long. Please repeat in shorter phrases.");
        assert.equal(get('voiceStatus').textContent,'Listening');
        assert.equal(get('voiceDetails').hidden,false);
        click('Close');
      }else if(mode==='connect'||mode==='toggles'){
        ws.onmessage({data:JSON.stringify({ready:'CPU-Light'})});
        if(mode==='toggles'){
          assert.equal(get('voiceStatus').textContent,'Listening');
          click('Play');
          assert.equal(get('voiceSetup').hidden,true);
          assert.equal(get('voicePlay')['aria-pressed'],'true');
          ws.onmessage({data:JSON.stringify({tts:'install',epoch:1})});
          assert.equal(get('voiceSetup').hidden,false);
          click('Cancel');
          assert.equal(ws.sent.at(-1),'tts:off');
          assert.equal(get('voiceStatus').textContent,'Listening');
          assert.equal(get('voicePlay')['aria-pressed'],'false');
          click('Close');
          await click('Start');
          assert.equal(requests,2);
          assert.equal(get('voiceSetup').hidden,true);
          const failed=ws;
          ws.onmessage({data:JSON.stringify({restart_cpu:true})});
          assert.equal(get('voiceProceed').textContent,'Restart on CPU');
          assert.equal(requests,2);
          click('Proceed');
          await new Promise(resolve=>setImmediate(resolve));
          assert.ok(ws.url.endsWith('?profile=CPU-Light'));
          assert.equal(requests,3);
          assert.deepEqual(failed.sent,[]);
          assert.deepEqual(ws.sent,[]);
          click('Close');
          const ready=()=>ws.onmessage({data:JSON.stringify({ready:'CPU-Light'})});
          await click('Start');
          ready();
          click('Auto');
          assert.equal(get('voiceSetup').hidden,true);
          provider='two';
          ws.onmessage({data:JSON.stringify({generation:1,text:'stale'})});
          assert.equal(get('voiceDock').hidden,true);
          await click('Start');
          ready();
          assert.equal(get('voiceSetup').hidden,true);
          assert.equal(get('voiceAuto')['aria-pressed'],'false');
          click('Auto');
          assert.equal(get('voiceSetup').hidden,true);
          click('Auto');
          assert.equal(get('voiceAuto')['aria-pressed'],'false');
          click('Close');
        }
      }else deadline();
      assert.ok(stopped&&closed&&get('voiceDock').hidden);
      assert.equal(socketClosed,!ticket);
    });
    """
    subprocess.run(["node", "-e", script, stall], check=True, cwd=Path(__file__).resolve().parents[1])


@pytest.mark.parametrize("profile", ["MLX", "CUDA", "CPU-Light"])
def test_private_install_and_manifest(tmp_path, monkeypatch, profile):
    root = tmp_path / "voice"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    details = voice_profiles.details(profile)
    repo, revision, files = voice_profiles.MANIFEST[profile]
    assert details["repo"] == repo and details["revision"] == revision
    assert details["size"] == sum(item[0] for item in files.values())
    assert all("==" in spec for spec in details["packages"])
    assert "ptts==0.9.0" in details["english"]
    assert "venv-Phonon-" in details["english_env"]
    assert {item["name"] for item in details["speech"]} == {"Phonon", "Preston", "chibi-tts", "chibi-yomi", "Edwin", "Hadley", "Easton", "Harper"}
    assert all("#sha256=" in wheel for wheel in voice_setup.PTTS_WHEELS.values())
    assert details["model"].startswith("~/") and details["venv"].startswith("~/")
    for doc in ("docs/voice.md", "docs/en/voice.md"):
        text = (Path(__file__).resolve().parents[2] / doc).read_text()
        row = next(line for line in text.splitlines() if line.startswith(f"| {profile} |"))
        for value in (repo, revision, details["license"], f'{details["size"]/1e9:.3f}', *details["packages"]):
            assert value in (text if value == "numpy==2.3.5" else row)

    body = b"model"
    monkeypatch.setitem(voice_profiles.MANIFEST, profile, ("fixture", "revision", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(body))
    calls = []
    def build(folder, selected, progress):
        calls.append(selected)
        folder.mkdir(mode=0o700)
        (folder / ".packages").write_bytes(voice_setup.fingerprint(selected))
        (folder / ".packages").chmod(0o600)
    monkeypatch.setattr(voice_setup, "build", build)
    monkeypatch.setattr(voice_setup, "static_check", lambda _, p: voice_setup.fingerprint(p))
    monkeypatch.setattr(voice_setup, "probe", lambda *args: pytest.fail("unexpected probe"))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    assert voice_profiles.provision(profile, True)
    voice_profiles.main(["install", "--profile", profile])
    assert calls == [profile, voice_profiles.KANARIA]
    folder = voice_setup.environment(root, profile)
    folder.chmod(0o755)
    with pytest.raises(voice_setup.UnsafeEnvironment):
        voice_profiles.provision(profile, False)
    outside = tmp_path / "outside"
    folder.rename(outside)
    folder.symlink_to(outside)
    with pytest.raises(voice_setup.UnsafeEnvironment):
        voice_profiles.provision(profile, False)
    assert (outside / ".packages").exists()


def test_wsl_wheels(tmp_path, monkeypatch):
    wsl = tmp_path / "wsl"
    wsl.mkdir(mode=0o700)
    monkeypatch.setattr(voice_setup, "WSL_LIB", wsl)
    monkeypatch.setattr(voice_profiles.platform, "system", lambda: "Linux")
    monkeypatch.setattr(voice_profiles.shutil, "which", lambda name: None)
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    def smi(command, **kwargs):
        assert command[0] == str(wsl / "nvidia-smi")
        return b"6144"
    monkeypatch.setattr(subprocess, "check_output", smi)
    assert voice_profiles.detect() == "CUDA"
    folder = tmp_path / "env"
    folder.mkdir(mode=0o700)
    (folder / "bin").mkdir(mode=0o700)
    for path in ("pyvenv.cfg", "bin/python"):
        (folder / path).touch(mode=0o600)
    for name in ("cublas", "cudnn"):
        assert any(p.startswith(f"nvidia-{name}-cu12==") for p in voice_setup.PACKAGES["CUDA"])
        current = folder
        for item in ("lib", f"python{sys.version_info.major}.{sys.version_info.minor}",
                     "site-packages", "nvidia", name, "lib"):
            current /= item
            current.mkdir(mode=0o700, exist_ok=True)
    monkeypatch.setenv("LD_LIBRARY_PATH", "wrong:../another")
    _, env = voice_setup.runtime(folder, "CUDA")
    assert "wrong" not in env["LD_LIBRARY_PATH"] and ".." not in env["LD_LIBRARY_PATH"]
    assert all(path in env["LD_LIBRARY_PATH"] for path in ("cublas/lib", "cudnn/lib", str(wsl)))
    link = tmp_path / "alias"
    link.symlink_to(wsl)
    monkeypatch.setattr(voice_setup, "WSL_LIB", link)
    assert str(link) not in voice_setup.runtime(folder, "CUDA")[1]["LD_LIBRARY_PATH"]


def make_environment(folder):
    import shutil
    folder.mkdir(mode=0o700)
    (folder / "bin").mkdir(mode=0o700)
    shutil.copyfile(voice_setup.BASE, folder / "bin/python")
    (folder / "bin/python").chmod(0o700)
    cfg = folder / "pyvenv.cfg"
    cfg.write_text(f"home = {voice_setup.BASE.parent}\ninclude-system-site-packages = false\n")
    cfg.chmod(0o600)
    site = folder / "lib" / ("python" + voice_setup.VERSION) / "site-packages"
    for path in (folder / "lib", site.parent, site):
        path.mkdir(mode=0o700)
    for spec in voice_setup.PACKAGES["CPU-Light"]:
        name, version = spec.split("==")
        package = site / name.replace("-", "_")
        package.mkdir(mode=0o700)
        (package / "__init__.py").touch(mode=0o600)
        metadata = site / (name + ".dist-info")
        metadata.mkdir(mode=0o700)
        record = metadata / "METADATA"
        record.write_text(f"Name: {name}\nVersion: {version}\n")
        record.chmod(0o600)
    marker = folder / ".packages"
    marker.write_bytes(voice_setup.static_check(folder, "CPU-Light"))
    marker.chmod(0o600)
    return site


@pytest.mark.parametrize("change", ["python", "config", "link", "version", "module", "manifest"])
def test_static_environment_guard(tmp_path, monkeypatch, change):
    profile = "CPU-Light"
    folder = voice_setup.environment(tmp_path, profile)
    site = make_environment(folder)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("executed cached Python"))
    assert voice_setup.installed(folder, profile)
    if change == "python":
        (folder / "bin/python").write_bytes(b"not the base")
    elif change == "config":
        (folder / "pyvenv.cfg").write_text("home = .\ninclude-system-site-packages = true")
    elif change == "link":
        (site / "numpy/other.so").symlink_to(voice_setup.BASE)
    elif change == "version":
        (site / "numpy.dist-info/METADATA").write_text("Name: numpy\nVersion: 0")
    elif change == "module":
        (site / "numpy/__init__.py").write_text("changed")
    else:
        (folder / ".packages").write_bytes(b"stale")
    with pytest.raises(voice_setup.UnsafeEnvironment):
        voice_setup.installed(folder, profile)
    with pytest.raises(voice_setup.UnsafeEnvironment):
        voice_setup.build(folder, profile, print)
    monkeypatch.setitem(voice_setup.PACKAGES, profile, ("numpy==0",))
    assert voice_setup.environment(tmp_path, profile) != folder
    assert folder.is_dir()


def test_voice_tree_rejects_group_writable_package(tmp_path):
    module = tmp_path / "_yaml"
    module.mkdir(mode=0o700)
    entry = module / "__init__.py"
    entry.touch()
    entry.chmod(0o664)
    with pytest.raises(voice_setup.UnsafeEnvironment, match=r"_yaml/__init__\.py.*0664"):
        voice_setup.tree_hash(tmp_path)
    assert entry.stat().st_mode & 0o777 == 0o664


@pytest.mark.parametrize("reason", ["fixture venv error", "ensurepip is not available"])
def test_cuda_setup_user_uv_and_failure_log(tmp_path, monkeypatch, capsys, reason):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path / "voice")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    uv = tmp_path / ".local" / "bin" / "uv"
    uv.parent.mkdir(parents=True)
    uv.write_text(f"#!/bin/sh\necho '{reason}'\nexit 17\n")
    uv.chmod(0o700)

    voice_profiles.main(["launch", "--profile", "CUDA"])
    out, err = capsys.readouterr()
    assert "CalledProcessError" in err and reason in err and str(uv) in err
    assert "--no-config" in err and "venv" in err
    assert reason not in out and str(tmp_path) not in out
    message = json.loads(out.splitlines()[-1])["error"]
    assert ("ensurepip" in message) == ("ensurepip" in reason)


def test_framework_voice_home(tmp_path, monkeypatch):
    base = tmp_path / "Frameworks" / "bin" / ("python" + voice_setup.VERSION)
    base.parent.mkdir(parents=True)
    base.write_bytes(b"framework interpreter")
    monkeypatch.setattr(voice_setup, "BASE", base)
    folder = tmp_path / "env"
    make_environment(folder)
    home = tmp_path / "bin"
    home.mkdir()
    alias = home / base.name
    alias.symlink_to(base)
    (folder / "pyvenv.cfg").write_text(f"home = {home}\ninclude-system-site-packages = false\n")
    voice_setup.static_check(folder, "CPU-Light")
    alias.unlink()
    alias.write_bytes(base.read_bytes())
    with pytest.raises(voice_setup.UnsafeEnvironment):
        voice_setup.static_check(folder, "CPU-Light")


@pytest.mark.parametrize("uv", [None, "/opt/bin/uv"])
def test_relative_libpython(tmp_path, monkeypatch, uv):
    import shutil
    base = tmp_path / "bin" / ("python" + voice_setup.VERSION)
    base.parent.mkdir()
    base.write_bytes(b"interpreter")
    base.chmod(0o700)
    library = tmp_path / "lib" / f"lib{base.name}.dylib"
    library.parent.mkdir()
    library.write_bytes(b"libpython")
    monkeypatch.setattr(voice_setup, "BASE", base)
    monkeypatch.setattr(voice_setup, "PLATFORM", "darwin-arm64")
    monkeypatch.setattr(shutil, "which", lambda _: uv)

    def run(command, **kwargs):
        if "venv" in command:
            stage = Path(command[-1])
            (stage / "bin").mkdir(mode=0o700)
            (stage / "lib").mkdir(mode=0o700, exist_ok=True)
            python = stage / "bin/python"
            if uv:
                python.symlink_to(base)
                return
            shutil.copy2(base, python)
        else:
            python = Path(command[command.index("--python") + 1] if uv else command[0])
        # stdlib venv runs ensurepip during creation, uv first runs the copy at install.
        assert (python.parent.parent / "lib" / library.name).read_bytes() == library.read_bytes()
        raise TimeoutError

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(TimeoutError):
        voice_setup.build(tmp_path / "env", "MLX", lambda _: None)


@pytest.mark.parametrize("uv", [None, "/opt/bin/uv"])
def test_isolated_installer(tmp_path, monkeypatch, uv):
    import shutil
    for key in ("PIP_TARGET", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH", "VIRTUAL_ENV",
                "LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        monkeypatch.setenv(key, "untrusted")
    monkeypatch.setattr(shutil, "which", lambda name: uv)
    seen = []
    def run(command, *, env, cwd, **kwargs):
        assert not list(Path(cwd).iterdir())
        assert "untrusted" not in env.values()
        if uv:
            assert "--no-config" in command
            if seen:
                # --link-mode copy alone preserves group-write bits from cached wheels.
                assert "--no-cache" in command
        elif seen:
            assert "--isolated" in command
        seen.append(command)
        if len(seen) == 1:
            binary = Path(command[-1]) / "bin"
            binary.mkdir(mode=0o700)
            shutil.copyfile(voice_setup.BASE, binary / "python")
            (binary / "python").chmod(0o700)
        else:
            raise TimeoutError
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(TimeoutError):
        voice_setup.build(tmp_path / "env", "CPU-Light", lambda _: None)
    assert len(seen) == 2
    assert not list(tmp_path.glob("*.partial"))


@pytest.mark.parametrize("profile", ["MLX", "CUDA"])
@pytest.mark.parametrize("stage", ["load", "transcribe", "unsafe"])
def test_cpu_restart_is_explicit(monkeypatch, profile, stage):
    from types import SimpleNamespace
    audio = io.BytesIO(b"0 2 ja 4\nab0 2 ja 4\ncd")
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=audio))
    events = []
    monkeypatch.setattr(voice_profiles, "emit", lambda **kw: events.append(kw))
    def broken(*_):
        if stage == "unsafe":
            raise voice_profiles.UnsafeCache()
        raise MemoryError
    monkeypatch.setattr(voice_profiles, "recognizer", broken if stage == "load" else lambda *_: broken)
    monkeypatch.setattr(voice_profiles, "_verified_snapshot", lambda _: ((), b""))
    if stage == "unsafe":
        with pytest.raises(voice_profiles.UnsafeCache):
            voice_profiles.worker(profile)
        assert not any("restart_cpu" in event for event in events)
    else:
        voice_profiles.worker(profile)
        assert events[-1] == {"restart_cpu": True}
        assert audio.read().endswith(b"0 2 ja 4\ncd")
        assert not any("text" in event for event in events)


def test_cancel_setup_releases_descendant_lock(monkeypatch, tmp_path):
    import fcntl
    async def run():
        lock = tmp_path / "installer.lock"
        spawn = asyncio.create_subprocess_exec
        async def fixture(*args, **kwargs):
            assert kwargs.get("stderr") is None  # Setup diagnostics reach the backend log.
            child = """import fcntl,sys,time
lock=open(sys.argv[1],'w')
fcntl.flock(lock,fcntl.LOCK_EX)
print('{"progress":"Installing"}', flush=True)
time.sleep(15)
"""
            return await spawn(sys.executable, "-c",
                               "import subprocess,sys; subprocess.run([sys.executable,'-c',*sys.argv[1:]])",
                               child, str(lock), **kwargs)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        started = asyncio.Event()
        class Socket:
            async def send_json(self, event):
                assert event.get("progress") == "Installing"
                started.set()
            async def close(self):
                pass
            async def __aiter__(self):
                await started.wait()
                if False:
                    yield
        await asyncio.wait_for(voice_gateway.session(Socket()), 4)
        assert started.is_set()
        with lock.open("r") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    asyncio.run(run())


@pytest.mark.parametrize("profile", ["MLX", "CUDA"])
@pytest.mark.parametrize("failure", ["accelerator", "verification", "dependency", "installer"])
def test_first_probe_cpu_restart(monkeypatch, tmp_path, profile, failure):
    events = []
    monkeypatch.setattr(voice_profiles, "emit", lambda **event: events.append(event))
    monkeypatch.setattr(voice_setup, "runtime", lambda *_: (sys.executable, {}))
    run = subprocess.run

    def isolated_probe(command, **kwargs):
        # Exercise the actual probe script without requiring GPU packages or drivers.
        stub = "import sys, types\n"
        if failure != "dependency":
            stub += "sys.modules['numpy'] = sys.modules['faster_whisper'] = types.ModuleType('stub')\n"
        stub += "sys.modules['mlx_whisper'] = None\n"
        stub += "import ctypes\ndef missing(name): raise OSError(name)\nctypes.CDLL = missing\n"
        return run([sys.executable, "-I", "-S", "-c", stub + command[-1]],
                   stderr=subprocess.DEVNULL, **kwargs)

    def provision(selected, interactive, *_, remote=False, language="auto"):
        if failure == "verification":
            raise voice_setup.UnsafeEnvironment("Invalid virtual environment base")
        if failure == "installer":
            raise subprocess.CalledProcessError(42, ["uv", "pip", "install"])
        voice_setup.probe(tmp_path, selected, tmp_path)

    monkeypatch.setattr(subprocess, "run", isolated_probe)
    monkeypatch.setattr(voice_profiles, "provision", provision)
    voice_profiles.main(["launch", "--profile", profile])
    if failure == "accelerator":
        assert events == [{"restart_cpu": True}]
        with pytest.raises(voice_setup.AcceleratorLoadError):
            voice_profiles.main(["install", "--profile", profile])
    else:
        assert len(events) == 1 and set(events[0]) == {"error"}
        if failure == "installer":
            assert "package installation failed (exit 42)" in events[0]["error"]
        if failure == "verification":
            assert "Invalid virtual environment base" in events[0]["error"]


def frames(turns, speech, silence):
    for active in [True] * speech + [False] * silence:
        turns.add(active, bytes(640))
    return turns.advance()


@pytest.mark.parametrize("late", [False, True])
def test_join_keeps_original_language(late):
    turns = voice_gateway.Turns()
    turns.language = "ja"
    assert frames(turns, 6, 50).startswith(b"0 35840 ja 6\n")
    turns.language = "en"
    if late:
        assert frames(turns, 0, 10) is None
        assert frames(turns, 5, 0) is None
    turns.resolve({"generation": 0, "text": "あとね、この"})
    assert turns.advance() is None
    if not late:
        assert frames(turns, 0, 10) is None
        assert frames(turns, 5, 0) is None
    assert frames(turns, 0, 50).startswith(b"0 77440 ja 11\n")
    turns.resolve({"generation": 0, "text": "あとね、この UI"})
    assert turns.advance()["text"] == "あとね、この UI"
    assert frames(turns, 4, 50).startswith(b"0 34560 en 4\n")


@pytest.mark.parametrize("text", ["はい", "いいえ", "OK", "と", "こんにちは", "その", "私が", "これの", "次は", "続けて"])
def test_short_answers_and_grace(text):
    turns = voice_gateway.Turns()
    assert frames(turns, 2, 50) is None
    assert frames(turns, 4, 50)
    turns.resolve({"generation": 0, "text": text})
    if text in ("その", "私が", "これの", "次は", "続けて"):
        assert frames(turns, 0, 24) is None
        turns.add(False, bytes(640))
    assert turns.advance()["text"] == text


@pytest.mark.parametrize("profile", ["MLX", "CUDA", "CPU-Light"])
def test_language_and_noise(monkeypatch, tmp_path, profile):
    from types import SimpleNamespace

    # Never write fake turns into a developer's real diagnostic captures.
    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path)
    calls = []

    def decode(samples, **kwargs):
        calls.append(kwargs)
        segments = [dict(text="UI", no_speech_prob=.95), dict(text="と", no_speech_prob=.1)]
        if profile == "MLX":
            return {"segments": segments, "language": "ja"}
        return ([SimpleNamespace(**s) for s in segments],
                SimpleNamespace(language="ja", language_probability=1.0))

    fake = SimpleNamespace(transcribe=decode)
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=lambda *a, **kw: fake))
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(
        frombuffer=lambda *a, **kw: SimpleNamespace(astype=lambda dtype: 0), float32=float))
    transcribe = voice_profiles.recognizer(profile, "whisper")
    for language in ("ja", "en", "auto"):
        assert transcribe(b"", language, 5) == "と"
        assert calls[-1]["language"] == (None if language == "auto" else language)
        assert calls[-1]["initial_prompt"] is None
        assert transcribe(b"", language, 20) == "と"
        expected = (
            voice_profiles.TECH_TERMS_JA if language == "ja"
            else voice_profiles.TECH_TERMS if language == "en"
            else None  # Auto must not pass an English-only prompt that biases language detection.
        )
        assert calls[-1]["initial_prompt"] == expected


@pytest.fixture(params=["MLX", "CUDA", "CPU-Light"])
def auto_language(request, monkeypatch, tmp_path):
    """Drive one recognizer with scripted detection and per-language decodes."""
    import types
    from types import SimpleNamespace

    profile = request.param
    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path)
    turn, calls = {}, []

    def decode(samples, language=None, **kwargs):
        calls.append((language, kwargs.get("temperature")))
        used = language or turn["detected"]
        text, logprob, *ratio = turn["decodes"][used]
        segment = dict(text=text, no_speech_prob=0.0, avg_logprob=logprob)
        if ratio:
            segment["compression_ratio"] = ratio[0]
        if profile == "MLX":
            return {"segments": [segment], "language": used}
        return iter([SimpleNamespace(**segment)]), SimpleNamespace(
            language=used, language_probability=turn["probability"])

    class Samples:
        def astype(self, dtype):
            return self

        __truediv__ = astype

    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(
        frombuffer=lambda *a, **kw: Samples(), float32=float))
    if profile == "MLX":
        whisper = SimpleNamespace(
            dims=SimpleNamespace(n_mels=128), parameters=lambda: {},
            detect_language=lambda mel: (None, {turn["detected"]: turn["probability"], "xx": 0.01}))
        core = SimpleNamespace(float16="fp16", eval=lambda _: None, clear_cache=lambda: None)
        package = types.ModuleType("mlx_whisper")
        package.transcribe = decode
        for name, module in {
            "mlx": SimpleNamespace(core=core), "mlx.core": core, "mlx_whisper": package,
            "mlx_whisper.transcribe": SimpleNamespace(
                ModelHolder=SimpleNamespace(model=whisper, get_model=lambda *a: None)),
            "mlx_whisper.audio": SimpleNamespace(
                N_FRAMES=3000, N_SAMPLES=480000, pad_or_trim=lambda mel, *a, **kw: mel,
                log_mel_spectrogram=lambda *a, **kw: Samples()),
        }.items():
            monkeypatch.setitem(sys.modules, name, module)
    else:
        monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(
            WhisperModel=lambda *a, **kw: SimpleNamespace(
                transcribe=decode,
                detect_language=lambda samples: (turn["detected"], turn["probability"], []))))
    transcribe = voice_profiles.recognizer(profile, "whisper")

    def say(detected, probability, decodes, voiced=23, language="auto"):
        turn.update(detected=detected, probability=probability, decodes=decodes)
        calls.clear()
        return transcribe(tone(*[.1] * 25), language, voiced)

    return SimpleNamespace(say=say, calls=calls, transcribe=transcribe, root=tmp_path,
                           profile=profile, turn=turn)


THANKS = {"en": ("Thank you.", -.75), "ja": ("ありがとう", -.53)}
LONG_JA = ("ja", .99, {"ja": ("今の画面を確認してください", -.3)}, 130)


def test_auto_brief_turn_uses_recent_language_when_it_fits_better(auto_language):
    # A first brief turn has nothing to compare with.
    assert auto_language.say("en", .36, THANKS) == "Thank you."
    assert len(auto_language.calls) == 1
    auto_language.say(*LONG_JA)
    assert auto_language.say("en", .36, THANKS) == "ありがとう"
    assert auto_language.calls[-1] == ("ja", 0.0)  # One greedy pass only.
    assert len(auto_language.calls) == 2
    # Brief turns never replace the reference, however sure they look.
    assert auto_language.say("en", .98, {"en": ("Right?", -.6)}) == "Right?"
    assert auto_language.say("en", .36, THANKS) == "ありがとう"


@pytest.mark.parametrize("detected, probability, decodes, voiced, expected, passes", [
    # Sure detection: no second decode, even if the other language scores well.
    ("en", .65, THANKS, 23, "Thank you.", 1),
    # Unsure, but English fits better.
    ("en", .4, {"en": ("Stop.", -.43), "ja": ("ストック", -.71)}, 15, "Stop.", 2),
    # A near tie goes to the recent language only when detection was a guess.
    ("ta", .24, {"ta": ("அடிகதோ", -.55), "ja": ("ありがとう", -.59)}, 23, "ありがとう", 2),
    ("ta", .24, {"ta": ("அடிகதோ", -.55), "ja": ("ありがとう", -.70)}, 23, "அடிகதோ", 2),
    ("en", .51, {"en": ("Yeah.", -.576), "ja": ("や", -.58)}, 17, "Yeah.", 2),
    # The other language gives no usable text.
    ("en", .4, {"en": ("Stop.", -.9), "ja": ("すとっぷ", -1.7)}, 15, "Stop.", 2),
    ("en", .4, {"en": ("Oh", -.9), "ja": ("ご視聴ありがとうございました", -.2)}, 5, "Oh", 2),
    # A dropped sound does not get a second chance to become a sentence.
    ("en", .4, {"en": ("Mmm", -1.9), "ja": ("うん", -.2)}, 15, "", 1),
    # Long turns keep Whisper's own choice.
    ("en", .4, THANKS, 50, "Thank you.", 1),
    ("ja", .3, {"ja": ("うん", -.5)}, 12, "うん", 1),
])
def test_auto_weighs_the_detected_and_recent_language(
        auto_language, detected, probability, decodes, voiced, expected, passes):
    auto_language.say(*LONG_JA)
    assert auto_language.say(detected, probability, decodes, voiced) == expected
    assert len(auto_language.calls) == passes


def test_auto_follows_a_long_switch_and_forgets_at_session_start(auto_language):
    auto_language.say(*LONG_JA)
    auto_language.say("en", .98, {"en": ("Please open the second window", -.3)}, 99)
    assert auto_language.say("en", .36, THANKS) == "Thank you."
    assert len(auto_language.calls) == 1

    for restart in (auto_language.transcribe.load, auto_language.transcribe.unload):
        auto_language.say(*LONG_JA)
        restart()
        assert auto_language.say("en", .36, THANKS) == "Thank you."
        assert len(auto_language.calls) == 1


@pytest.mark.parametrize("command", [b"warm\n", b"warm whisper\n"])
def test_reused_worker_forgets_the_language_between_sessions(
        auto_language, tmp_path, monkeypatch, capsys, command):
    _setup_worker_fixture(tmp_path, monkeypatch, auto_language.profile)
    pcm = tone(*[.1] * 25)
    session = [
        (command, None),
        (b"0 %d auto 130\n" % len(pcm), LONG_JA[:3]),
        (b"0 %d auto 23\n" % len(pcm), ("en", .36, THANKS)),
    ]
    # The second session starts with a brief turn, without an unload between.
    script = iter([*session, session[0], session[2], (b"quit\n", None)])

    class Stdin:
        def readline(self):
            line, turn = next(script)
            if turn:
                auto_language.turn.update(zip(("detected", "probability", "decodes"), turn))
            return line

        def read(self, length):
            assert length == len(pcm)
            return pcm

    monkeypatch.setattr(sys, "stdin", type("S", (), {"buffer": Stdin()})())
    voice_profiles.worker(auto_language.profile)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [e["text"] for e in events if "text" in e] == [LONG_JA[2]["ja"][0], "ありがとう", "Thank you."]
    assert sum("warmed" in e for e in events) == 2


def test_fixed_language_neither_retries_nor_sets_the_reference(auto_language):
    auto_language.say(*LONG_JA, language="ja")
    assert auto_language.say("en", .36, THANKS) == "Thank you."
    assert len(auto_language.calls) == 1
    auto_language.say(*LONG_JA)
    assert auto_language.say("en", .36, THANKS, language="en") == "Thank you."
    assert auto_language.calls == [("en", None)]


JA_WORDS, EN_WORDS = "今の画面を確認してください", "Please open the second window"


@pytest.mark.parametrize("language, detected, probability, decodes, voiced, expected, note, calls", [
    # Lost words come back. Whisper often takes unclear Japanese for a third language.
    ("en", "ja", .95, {"en": ("Oh", -2.6), "ja": (JA_WORDS, -.24)}, 300, JA_WORDS, {"sounds": "ja"}, "en0 ja0"),
    ("en", "is", .9, {"en": ("Oh", -1.9), "ja": (JA_WORDS, -.7)}, 260, JA_WORDS, {"sounds": "ja"}, "en0 ja0"),
    # Too unclear in both: nothing is sent, and the person hears about it.
    ("en", "is", .86, {"en": ("Oh", -3.0), "ja": ("それは", -.84)}, 79, "", {"unheard": True}, "en0 ja0 en"),
    ("en", "is", .86, {"en": ("Oh", -3.0), "ja": ("Oh no", -.3)}, 79, "", {"unheard": True}, "en0 ja0 en"),
    # Noise sounds like English. It never gets a chance to become Japanese.
    ("en", "en", .5, {"en": ("Oh", -1.4), "ja": (JA_WORDS, -.3)}, 250, "", {"unheard": True}, "en0 en"),
    ("en", "ja", .9, {"en": ("Oh", -1.4), "ja": (JA_WORDS, -.3)}, 49, "", {}, "en"),
    # Whisper may write the Japanese by itself.
    ("en", "ja", 1.0, {"en": (JA_WORDS, -.3)}, 130, JA_WORDS, {"sounds": "ja"}, "en0"),
    # Ordinary sentences are heard once.
    ("en", "en", 1.0, {"en": (EN_WORDS, -.68)}, 130, EN_WORDS, {}, "en0"),
    ("ja", "ja", 1.0, {"ja": (JA_WORDS, -.9)}, 130, JA_WORDS, {}, "ja0"),
    # A loanword or an unsure guess is no English.
    ("ja", "en", .97, {"ja": ("サンフランシスコ", -.4), "en": ("San Francisco", -.2)}, 60, "サンフランシスコ", {}, "ja0 en0"),
    ("ja", "en", .45, {"ja": ("了解", -.4), "en": (EN_WORDS, -.2)}, 60, "了解", {}, "ja0"),
    # Likely English still has to be heard clearly, and not as a repeated phrase.
    ("ja", "en", .6, {"ja": ("了解", -.4), "en": (EN_WORDS, -.9)}, 60, "了解", {}, "ja0 en0"),
    ("ja", "en", .6, {"ja": ("了解", -.4), "en": ("no " * 40, -.2, 9.0)}, 60, "了解", {}, "ja0 en0"),
    # Japanese with little hiragana is checked, and stays when it sounds Japanese.
    ("ja", "ja", 1.0, {"ja": ("次回会議資料最終確認の件", -.4), "en": (EN_WORDS, -.2)}, 130,
     "次回会議資料最終確認の件", {}, "ja0"),
])
def test_speech_in_the_other_language(
        auto_language, language, detected, probability, decodes, voiced, expected, note, calls):
    if auto_language.profile == "CPU-Light" and language == "ja":
        calls = "ja0"  # Whisper is slow there, and the words are not lost.
    assert auto_language.say(detected, probability, decodes, voiced, language) == expected
    assert auto_language.transcribe.note == note
    assert [name + ("0" if temperature == 0.0 else "") for name, temperature in auto_language.calls] == calls.split()


def test_unsure_words_become_the_other_language(auto_language):
    turn = ("ja", .89, {"en": ("Oh, hey there now", -.91), "ja": (JA_WORDS, -.4)}, 93, "en")
    slow = auto_language.profile == "CPU-Light"
    assert auto_language.say(*turn) == ("Oh, hey there now" if slow else JA_WORDS)
    japanese = ("en", .99, {"ja": ("プリーズオープン", -.5), "en": (EN_WORDS, -.3)}, 130, "ja")
    assert auto_language.say(*japanese) == ("プリーズオープン" if slow else EN_WORDS)
    assert auto_language.transcribe.note == ({} if slow else {"sounds": "en"})


def test_english_that_kanaria_wrote_as_japanese(auto_language, monkeypatch):
    if auto_language.profile == "CPU-Light":
        pytest.skip("Whisper is too slow there")
    numpy = sys.modules["numpy"]
    samples = type(numpy.frombuffer())
    monkeypatch.setattr(samples, "any", lambda self: True, raising=False)
    monkeypatch.setattr(voice_profiles, "kanaria_helper", lambda: lambda pcm: written[0])
    auto_language.transcribe.select("auto")
    written = ["プリーズオープン"]
    decodes = {"en": (EN_WORDS, -.3)}
    assert auto_language.say("en", .99, decodes, 130, "ja") == EN_WORDS
    assert auto_language.transcribe.note == {"sounds": "en"}
    # Accented English was detected at 0.59-0.66, and a few hiragana may slip in.
    assert auto_language.say("en", .59, decodes, 130, "ja") == EN_WORDS
    written[0] = "プリーズオープンザセカンドウィンドウです"
    assert auto_language.say("en", .97, decodes, 130, "ja") == EN_WORDS
    written[0] = JA_WORDS
    assert auto_language.say("en", .99, decodes, 130, "ja") == JA_WORDS
    assert auto_language.transcribe.note == {} and auto_language.calls == []


def test_a_note_reaches_the_client_with_or_without_words():
    turns = voice_gateway.Turns()
    for text, note in ((JA_WORDS, {"sounds": "ja"}), ("", {"unheard": True}), ("OK", {})):
        assert frames(turns, 60, 80)
        turns.resolve({"generation": 0, "text": text, "capture": "x", **note})
        assert turns.advance() == {"generation": 0, "text": text, **note}
    # Dropped noise stays silent.
    assert frames(turns, 60, 80)
    turns.resolve({"generation": 0, "text": ""})
    assert turns.advance() is None


def test_auto_capture_records_the_language_decision(auto_language):
    capture = auto_language.root / "capture"
    capture.mkdir(mode=0o700)
    auto_language.say(*LONG_JA)
    auto_language.say("en", .36, THANKS)
    meta = json.loads(sorted(capture.glob("*.json"))[-1].read_text(encoding="utf-8"))
    assert meta["text"] == meta["segments"][0]["text"] == "ありがとう"
    assert (meta["detected_language"], meta["language_probability"]) == ("en", .36)
    assert (meta["retry"]["language"], meta["retry"]["used"]) == ("ja", True)
    assert meta["retry"]["segments"][0]["text"] == "Thank you."


@pytest.mark.parametrize("suffix", ["", "。", ".", "．"])
def test_punctuated_endings(suffix):
    assert voice_gateway.unfinished("あとね、この" + suffix)
    for answer in ("はい", "ありがとう", "こんにちは"):
        assert not voice_gateway.unfinished(answer + suffix)


@pytest.mark.parametrize("length", [14999, 15000, 15001])
@pytest.mark.parametrize("join", [False, True])
def test_audio_limit(length, join):
    turns = voice_gateway.Turns()
    if join:
        assert frames(turns, 60, 50)
        assert frames(turns, length - 160, 50) is None
        turns.resolve({"generation": 0, "text": "あとね、この。"})
        result = turns.advance()
    else:
        result = frames(turns, length - 50, 50)
    if length < 15000:
        assert result.startswith(b"0 9599360 ")
        turns.resolve({"generation": 0, "text": "complete"})
        assert turns.advance()["text"] == "complete"
    else:
        assert result == {"generation": 0, "too_long": True}
    assert turns.advance() is None
    assert frames(turns, 4, 50).startswith(b"0 34560 ")


def test_overflow_swallows_tail_until_pause():
    turns = voice_gateway.Turns()
    assert frames(turns, 15000, 0)["too_long"]
    assert frames(turns, 100, 49) is None
    assert frames(turns, 50, 50) is None
    assert frames(turns, 5, 50).startswith(b"0 35200 ")


def test_overflow_discards_late_result_before_next_turn():
    turns = voice_gateway.Turns()
    assert frames(turns, 14949, 50)
    assert frames(turns, 0, 1)["too_long"]
    assert frames(turns, 5, 50) is None
    turns.resolve({"generation": 0, "text": "partial"})
    assert turns.advance().startswith(b"0 35200 ")
    turns.resolve({"generation": 0, "text": "next"})
    assert turns.advance()["text"] == "next"


@pytest.mark.parametrize("text, logprob, voiced, dropped", [
    # Noise: every fallback temperature failed, whatever the length.
    ("Von", -4.1, 49, ["low_confidence"]),
    ("peu", -1.9, 5, ["low_confidence"]),
    # Noise: a confident sentence from a sound far too short to hold it.
    ("ご視聴ありがとうございました", -0.3, 4, ["too_fast"]),
    ("Oops.", -0.9, 3, ["too_fast"]),
    # Real speech, including the same phrase at a possible speed.
    ("ご視聴ありがとうございました", -0.3, 60, []),
    ("ありがとうございました", -0.9, 12, []),
    ("Thank you.", -0.6, 18, []),
    ("はい。", -0.7, 3, []),
    ("OK!", -0.88, 3, []),
    ("オート", -0.65, 10, []),
    ("ライト", -0.96, 13, []),
    ("はい", -1.0, 3, []),
])
@pytest.mark.parametrize("as_dict", [True, False])
def test_whisper_hallucinations_do_not_use_a_phrase_list(text, logprob, voiced, dropped, as_dict):
    from types import SimpleNamespace

    raw = dict(text=text, no_speech_prob=0.0, avg_logprob=logprob)
    segments = voice_profiles.decoded(iter([raw if as_dict else SimpleNamespace(**raw)]))
    assert voice_profiles.transcript(segments, voiced) == ("" if dropped else text, dropped)


def tone(*peaks):
    """20 ms square-wave frames with the given RMS levels."""
    return b"".join(int(peak * 32768).to_bytes(2, "little", signed=True) * 320 for peak in peaks)


@pytest.mark.parametrize("pcm, voiced, expected", [
    (tone(*[.023] * 22), 22, True),
    (tone(0, .030, .025, 0), 13, True),
    (tone(0, *[.03] * 6, .054, .03, 0), 9, True),  # The loudest room noise.
    (tone(0, .025, .062, .025, 0), 3, False),  # One louder frame is enough.
    (tone(*[.084] * 10), 10, False),
    (tone(*[.030] * 25), 25, False),  # A longer quiet utterance is always recognized.
    (b"", 5, False),
])
def test_only_short_and_faint_sounds_are_skipped(pcm, voiced, expected):
    assert voice_profiles.faint(pcm, voiced) is expected


@pytest.mark.parametrize("pcm, voiced, expected", [
    (tone(0, .081, .032, .018, .006, 0), 3, True),  # One click.
    (tone(0, .4, .1, .03, 0, 0, .3, .05, .02, .02, 0), 7, True),  # Several clicks in a row.
    (tone(0, .1, .1, .1, .1, 0), 4, True),
    (tone(0, .1, .1, .1, .1, .1, 0), 5, False),  # 100 ms may be a word.
    (tone(0, .03, .16, .15, .15, .10, .08, .04, 0), 7, False),  # The shortest real "はい".
    (tone(0, *[.02] * 5, 0), 5, False),  # A soft voice counts too.
    (tone(*([.03] * 4 + [0]) * 3), 12, False),  # Longer broken speech is always recognized.
    (b"", 3, False),
])
def test_only_clicks_are_skipped(pcm, voiced, expected):
    assert voice_profiles.click(pcm, voiced) is expected


def test_failed_whisper_segment_keeps_its_neighbours():
    segments = voice_profiles.decoded([
        dict(text="確認して", avg_logprob=-0.2), dict(text=" тысячYA", avg_logprob=-3.5),
        dict(text="ください", avg_logprob=-0.4)])
    assert voice_profiles.transcript(segments, 90) == ("確認してください", ["low_confidence"])


@pytest.mark.parametrize("text, expected", [
    ("ふ", True),
    ("ふっ", True),
    ("ふ。", True),
    ("ふっ。", True),
    ("　ふっ！？　", True),
    ("…ふ、", True),
    ("「ふっ」", True),
    ("ふ.", True),
    ("", False),
    ("ふー", False),
    ("ふう", False),
    ("ふむ", False),
    ("ぶ", False),
    ("\u3075\u3099", False),  # NFD "ぶ" must not normalize into "ふ".
    ("ふっ、なるほど", False),
    ("ふたつ", False),
    ("ファイルの確認", False),
])
def test_breath_only_matches_whole_text_without_punctuation(text, expected):
    assert voice_profiles.breath(text) is expected


@pytest.mark.parametrize("text, voiced, kept, dropped", [
    ("ふっ。", 10, "", ["breath"]),
    ("ふ。", 5, "", ["breath"]),
    ("ふっ", 60, "", ["breath"]),
    ("ふっ", 1, "", ["too_fast"]),
    ("ふっ、なるほど", 20, "ふっ、なるほど", []),
    ("ふー", 10, "ふー", []),
    ("はい。", 3, "はい。", []),
])
def test_transcript_drops_breath_only_when_whole_text_matches(text, voiced, kept, dropped):
    segments = voice_profiles.decoded([dict(text=text, no_speech_prob=0.0, avg_logprob=-0.3)])
    assert voice_profiles.transcript(segments, voiced) == (kept, dropped)


def test_breath_is_dropped_and_recorded_for_kanaria_and_whisper(auto_language, monkeypatch):
    cap = auto_language.root / "capture"
    cap.mkdir(mode=0o700, exist_ok=True)
    cap.chmod(0o700)

    def read_newest():
        return json.loads(sorted(cap.glob("*.json"))[-1].read_text(encoding="utf-8"))

    # Whisper (ja, en, auto): dropped as "breath", no retry/other-language pass, segments preserved.
    for language in ("ja", "en", "auto"):
        assert auto_language.say("ja", 0.99, {"ja": ("ふっ。", -0.3), "en": ("ふっ。", -0.3)}, voiced=60, language=language) == ""
        assert len(auto_language.calls) == 1
        meta = read_newest()
        assert (meta["text"], meta["dropped"]) == ("", ["breath"])
        assert meta["segments"][0]["text"] == "ふっ。"
        assert auto_language.transcribe.note == {}

    # A mixed segment keeps "low_confidence" + "breath" without flagging "unheard".
    def multi(samples, language=None, **kwargs):
        segs = [dict(text="ふ", no_speech_prob=0.0, avg_logprob=-0.3),
                dict(text="っ", no_speech_prob=0.0, avg_logprob=-1.5)]
        if auto_language.profile == "MLX":
            return {"segments": segs, "language": "ja"}
        from types import SimpleNamespace
        return iter([SimpleNamespace(**s) for s in segs]), SimpleNamespace(language="ja", language_probability=0.99)

    if auto_language.profile == "MLX":
        monkeypatch.setattr(sys.modules["mlx_whisper"], "transcribe", multi)
    else:
        monkeypatch.setattr(sys.modules["faster_whisper"], "WhisperModel",
                            lambda *a, **kw: __import__("types").SimpleNamespace(
                                transcribe=multi, detect_language=lambda _s: ("ja", 0.99, [])))
    worker = voice_profiles.recognizer(auto_language.profile, "whisper")
    assert worker(tone(*[.1] * 60), "ja", 60) == ""
    meta = read_newest()
    assert (meta["text"], meta["dropped"]) == ("", ["low_confidence", "breath"])
    assert worker.note == {}

    # Kanaria: dropped as "breath" before Whisper second passes, original text preserved.
    def unused(*_args, **_kwargs):
        raise AssertionError("Whisper must not run for a Kanaria breath")

    if auto_language.profile == "MLX":
        monkeypatch.setattr(sys.modules["mlx_whisper"], "transcribe", unused)
    else:
        monkeypatch.setattr(sys.modules["faster_whisper"], "WhisperModel",
                            lambda *a, **kw: __import__("types").SimpleNamespace(
                                transcribe=unused, detect_language=unused))
    class Samples:
        def astype(self, _dtype):
            return self

        def __truediv__(self, _value):
            return self

        def any(self):
            return True

    monkeypatch.setattr(sys.modules["numpy"], "frombuffer", lambda *a, **kw: Samples())
    monkeypatch.setattr(voice_profiles, "kanaria_helper", lambda: (lambda _pcm: "ふっ。"))
    kanaria = voice_profiles.recognizer(auto_language.profile, "auto")
    assert kanaria(tone(*[.1] * 60), "ja", 60) == ""
    meta = read_newest()
    assert (meta["engine"], meta["text"], meta["corrected_text"], meta["dropped"]) == ("kanaria", "ふっ。", "", ["breath"])


def test_reset_keeps_worker_busy_until_obsolete_result_arrives():
    turns = voice_gateway.Turns()
    assert frames(turns, 1550, 50).startswith(b"0 ")
    turns.reset()
    assert frames(turns, 14949, 50) is None
    turns.resolve({"generation": 0, "text": "obsolete"})
    assert turns.advance().startswith(b"1 9599360 ")
    turns.resolve({"generation": 1, "text": "current"})
    assert turns.advance() == {"generation": 1, "text": "current"}


def test_speech_numbers_follow_their_words():
    from voice_tts import sentences
    for gap in ("", "\n"):
        assert list(sentences("1. 速いこと。" + gap + "2. 軽いこと。")) == ["1. 速いこと。", "2. 軽いこと。"]
    assert list(sentences("3.\n2026.\n速さ。\n100%")) == ["3. 2026. 速さ。 100%"]
    assert list(sentences("1. Fast. 2. Light.")) == ["1. Fast.", "2. Light."]
    assert list(sentences("Dr. Smith measured 3.14. Next.")) == ["Dr.", "Smith measured 3.14.", "Next."]
    assert list(sentences("100%")) == ["100%"]
    assert list(sentences("1. `foo.py`!\n---\n速い。")) == ["1. 速い。"]
    assert list(sentences("3.\n2026.\n100%")) == ["3.", "2026.", "100%"]
    assert all(len(s) <= 180 for s in sentences("1. " + "文" * 400))


def test_speech_sentences_skip_markup_and_code():
    import voice_tts
    text = "**Done**. [Next](https://example.invalid) \u3067\u3059\u3002 `skip`\n```py\nsecret()\n```"
    assert list(voice_tts.sentences(text)) == ["Done.", "Next \u3067\u3059\u3002"]
    assert not list(voice_tts.sentences("```unclosed"))
    assert all(len(s) <= 180 for s in voice_tts.sentences("a" * 480))


@pytest.mark.parametrize("failure", ["archive", "executable", "model", "symlink", "replace", "node_archive", "node_binary", "node_replace", "none"])
def test_speech_install_checks(tmp_path, monkeypatch, failure):
    import tarfile
    import voice_tts as tts

    def pin(data):
        return len(data), hashlib.sha256(data).hexdigest()

    monkeypatch.setattr(voice_setup, "installed", lambda *_, **__: True)
    monkeypatch.setattr(voice_setup, "environment", lambda root, _: root / "Phonon")
    archive = io.BytesIO()
    executable = b"runtime"
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        member = tarfile.TarInfo("package/js/ptts")
        member.size = len(executable)
        tar.addfile(member, io.BytesIO(executable))
    data = archive.getvalue()
    root = tmp_path / "voice"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    monkeypatch.setattr(tts, "ARCHIVE", pin(data))
    node_archive = io.BytesIO()
    with tarfile.open(fileobj=node_archive, mode="w:gz") as tar:
        for name in ("bin/node", "LICENSE"):
            member = tarfile.TarInfo(tts.NODE + "/" + name)
            member.size = len(executable)
            tar.addfile(member, io.BytesIO(executable))
    node_data = node_archive.getvalue()
    monkeypatch.setattr(tts, "NODE_ARCHIVE", pin(node_data))
    monkeypatch.setattr(tts, "NODE_FILES", {
        "node": pin(b"wrong" if failure == "node_binary" else executable), "LICENSE": pin(executable)})
    fixture = tmp_path / "fixture"
    (fixture / "js").mkdir(mode=0o700, parents=True)
    (fixture / "js" / "ptts").write_bytes(b"changed" if failure == "executable" else executable)
    (fixture / "js" / "ptts").chmod(0o600)
    monkeypatch.setattr(tts, "TREE", voice_setup.tree_hash(fixture))
    models = {name: ("fixture", "pinned", {"weights": pin(b"model")}) for name in ("Phonon", "Preston")}
    monkeypatch.setattr(tts, "MODELS", models)
    monkeypatch.setattr(voice_profiles, "MANIFEST", models)
    requests = []

    def fetch(url, **_):
        requests.append(url)
        if url == tts.NODE_URL:
            return io.BytesIO(b"wrong" if failure == "node_archive" else node_data)
        if url == tts.URL:
            return io.BytesIO(b"wrong" if failure == "archive" else data)
        return io.BytesIO(b"wrong" if failure == "model" else b"model")

    monkeypatch.setattr(tts.urllib.request, "urlopen", fetch)
    assert tts.prepare(voice_profiles, False) is None and not requests
    if failure in ("archive", "executable", "model", "node_archive", "node_binary"):
        with pytest.raises(voice_profiles.UnsafeCache):
            tts.prepare(voice_profiles, True)
        return
    snapshot = tts.prepare(voice_profiles, True)
    assert tts.prepare(voice_profiles, False) == snapshot
    assert len(requests) == 4
    node = root / tts.NODE / "node"
    assert node.stat().st_mode & 0o777 == 0o700
    if failure == "none":
        monkeypatch.setenv("PATH", "")
        assert tts.speech_request(root, snapshot, "確認")[0][0] == node
        node.rename(tmp_path / "binary")
        with pytest.raises(voice_profiles.UnsafeCache):
            tts.prepare(voice_profiles, False)
        return
    entry = node if failure == "node_replace" else root / tts.BIN / "js" / "ptts"
    if failure == "symlink":
        external = tmp_path / "external"
        entry.rename(external)
        entry.symlink_to(external)
    else:
        entry.write_bytes(b"changed")
    with pytest.raises(voice_profiles.UnsafeCache):
        tts.prepare(voice_profiles, False)
    with pytest.raises(voice_profiles.UnsafeCache):
        tts.speech_request(root, snapshot, "確認")
    assert entry.exists()


def test_legacy_speech_removal_and_install_prompt(tmp_path, monkeypatch):
    import voice_tts as tts
    root = tmp_path / "voice"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    legacy = ["irodori", "irodori-speaker-v1", "irodori-speaker-v2-m_middle",
              "speech-" + voice_setup.PLATFORM + "-0.2.0"]
    for name in legacy + ["CPU-Light"]:
        (root / name).mkdir()
    assert tts.prepare(voice_profiles, False) is None
    assert "irodori" not in voice_profiles.MANIFEST
    paths = voice_profiles.details("CPU-Light")["legacy"]
    assert set(paths) == {"~/.cache/orrery/voice/" + name for name in legacy}
    for path in paths:
        (root / Path(path).name).rmdir()
    assert not voice_profiles.details("CPU-Light")["legacy"]
    assert (root / "CPU-Light").exists()


def test_dictation_details_without_speech_wheel(monkeypatch):
    monkeypatch.setattr(voice_setup, "PLATFORM", "unsupported")
    assert voice_profiles.details("CPU-Light")["profile"] == "CPU-Light"


def test_stt_cli_excludes_speech_profile(monkeypatch):
    monkeypatch.setattr(voice_profiles, "provision", lambda *_: pytest.fail("unexpected install"))
    with pytest.raises(SystemExit) as exc:
        voice_profiles.main(["install", "--profile", "Phonon"])
    assert exc.value.code == 2


def test_speech_private_input(tmp_path, monkeypatch):
    import json
    import voice_tts as tts
    scans = []
    monkeypatch.setattr(voice_setup, "speech_snapshot", lambda *_: [(1,)])
    monkeypatch.setattr(voice_setup, "private", lambda *_: None)
    monkeypatch.setattr(voice_setup, "tree_hash", lambda path, **kw: scans.append(path) or b"env")
    snapshot = tts.speech_snapshot(tmp_path, False) + [(b"env".hex(),)]
    monkeypatch.setattr(voice_setup, "runtime", lambda *_: (sys.executable, {}))
    japanese = "非公開の返信です。"
    args, body = tts.speech_request(tmp_path, snapshot, japanese)
    assert not scans
    assert japanese not in str(args)
    assert json.loads(body)["text"] == japanese
    assert tts.JAPANESE_WORKER in args
    assert json.loads(body)["voice"] == "yamato"
    for key in tts.VOICES:
        _, body = tts.speech_request(tmp_path, snapshot, japanese, key)
        assert json.loads(body)["voice"] == ("mio" if key in ("Hadley", "Harper") else "yamato")
    monkeypatch.setattr(tts.shutil, "which", lambda _: None)
    assert tts.speech_request(tmp_path, snapshot, japanese)[0][0] == tmp_path / tts.NODE / "node"
    english = "Private English reply."
    args, body = tts.speech_request(tmp_path, snapshot, english)
    assert scans == [voice_setup.environment(tmp_path, "Phonon")]
    with pytest.raises(voice_setup.UnsafeEnvironment):
        tts.speech_request(tmp_path, snapshot[:-1] + [("changed",)], english)
    assert english not in str(args) and json.loads(body)["text"] == english
    assert tts.ENGLISH_WORKER in args
    for key in tts.VOICES:
        args, body = tts.speech_request(tmp_path, snapshot, english, key)
        assert json.loads(body)["voice"] == key
    with pytest.raises(KeyError):
        tts.speech_request(tmp_path, snapshot, english, "../invalid")
    for text, worker in [("1. 速いこと。2. 軽いこと。", tts.JAPANESE_WORKER),
                         ("結果。\n3.\n2026.\n100%", tts.JAPANESE_WORKER), ("1. Fast.", tts.ENGLISH_WORKER)]:
        for part in tts.sentences(text):
            assert worker in tts.speech_request(tmp_path, snapshot, part)[0]


@pytest.mark.parametrize("stop", ["barge_in", "tts:off", "invalid"])
def test_converse_gateway_interrupt_and_limits(monkeypatch, tmp_path, stop, capsys):
    import fcntl
    async def run():
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        children = []
        spawn = asyncio.create_subprocess_exec
        marker = tmp_path / "locked"
        import voice_tts as tts
        monkeypatch.setattr(tts, "speech_snapshot", lambda *_: [])
        monkeypatch.setattr(voice_gateway.shutil, "which", lambda name: "/opt/bin/" + name)
        monkeypatch.setattr(voice_setup, "runtime", lambda *_: (sys.executable, {}))

        async def fixture(*args, **kwargs):
            if "launch" in args:
                script = """
import json, sys
print(json.dumps(dict(ready="CPU-Light")))
for text in ("SunnyEuler, hi", "SunnyEular, hi"):
    generation, size, *_ = sys.stdin.buffer.readline().split()
    sys.stdin.buffer.read(int(size))
    print(json.dumps(dict(text=text, generation=int(generation))))
sys.stdin.buffer.read()
"""
            elif tts.JAPANESE_WORKER in args or tts.ENGLISH_WORKER in args:
                assert "English." not in str(args) + str(kwargs["env"])
                assert kwargs["start_new_session"]
                assert "非公開" not in str(args) + str(kwargs["env"])
                script = """
import sys,json,os,fcntl,time
text=json.loads(input())["text"]
if text=="非公開":
    with open(sys.argv[1], "w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if not os.fork():
            lock.write("ready")
            lock.flush()
        time.sleep(20)
    sys.exit(1)
print(json.dumps(dict(type="ready",model=dict(sample_rate=24000 if text.isascii() else 48000))))
print(json.dumps(dict(type="chunk",pcm="AAAAAA==")))
print(json.dumps(dict(type="end")))
"""
            else:
                assert kwargs["env"]["PATH"].split(":")[0] == "/opt/bin"
                script = """
import json
print(json.dumps(dict(tts="install")))
assert input()=="install"
print(json.dumps(dict(tts="ready",snapshot=[])))
"""
            child = await spawn(sys.executable, "-u", "-c", script, str(marker), **kwargs)
            children.append(child)
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        assert voice_gateway.IDLE_SECONDS == 1800
        monkeypatch.setattr(voice_gateway, "IDLE_SECONDS", 2)
        async with TestClient(TestServer(app)) as client:
            headers = {"Origin": str(client.make_url("/")).rstrip("/")}
            ticket = await (await client.post("/voice/session", headers=headers)).json()
            ws = await client.ws_connect("/voice/ws", headers=headers)
            await ws.send_str(ticket["ticket"])
            assert "ready" in await ws.receive_json()
            assert len(children) == 1

            async def enable():
                await ws.send_str("tts:on")
                assert (await ws.receive_json())["tts"] == "install"
                await ws.send_str("tts:install")
                assert (await ws.receive_json())["tts"] == "ready"

            await enable()
            gateway._names = frozenset({"SunnyEuler"})
            gateway._names_at = voice_gateway.time.monotonic()
            for raw in ("SunnyEuler, hi", "SunnyEular, hi"):
                for _ in range(5):
                    await ws.send_bytes(bytes([1]) + bytes(640))
                for _ in range(50):
                    await ws.send_bytes(bytes(641))
                assert await ws.receive_json() == {"generation": 0, "text": "SunnyEuler, hi", "heard_text": raw}
            await ws.send_str("playback")
            # The second sentence starts before tts:next, but cannot be delivered yet.
            if stop == "invalid":
                await ws.send_str("tts:say:Preston:非公開")
            else:
                await ws.send_str("tts:say:Preston:First. 非公開")
                assert (await ws.receive_bytes())[4:8] == b"RIFF"
            for _ in range(100):
                if marker.exists() and marker.read_text():
                    break
                await asyncio.sleep(.01)
            assert marker.read_text() == "ready"
            stalled = children[-1]
            await ws.send_str("barge_in" if stop == "invalid" else stop)
            if stop == "tts:off":
                await ws.send_str("barge_in")
                await enable()
            await ws.send_str("playback")
            await ws.send_str("tts:say:Preston:" + "あ" * 1800)
            audio = await asyncio.wait_for(ws.receive_bytes(), 1.5)
            assert audio[:8] == (3).to_bytes(4, "big") + b"RIFF"
            await ws.send_str('metrics:{"event":"playback_end","aec":false,"peak_rms":0.1}')
            assert stalled.returncode is not None
            with marker.open() as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            await ws.send_str("tts:say:Preston:English. 確認。 English. 次です。")
            for rate in (24000, 48000, 24000, 48000):
                data = await ws.receive_bytes()
                assert int.from_bytes(data[28:32], "little") == rate
                await ws.send_str("tts:next")
            assert (await ws.receive_json())["tts"] == "end"
            assert capsys.readouterr().err.count("[orrery voice]") == 1
            await ws.send_str('metrics:{"event":"barge_in_stop","aec":true,"peak_rms":0.0478,"latency_ms":252}')
            for text in ("x" * 1800, "x" * 1798 + "\U0001f600"):
                await ws.send_str("tts:say:Preston:" + text)
                assert (await ws.receive_bytes())[4:8] == b"RIFF"
            # The stopped fake speech server may add its own broken-pipe trace.
            lines = [line for line in capsys.readouterr().err.splitlines() if line.startswith("[orrery voice] ")]
            assert len(lines) == 1
            logged = json.loads(lines[0].removeprefix("[orrery voice] "))
            assert datetime.fromisoformat(logged.pop("timestamp")).tzinfo == timezone.utc
            assert logged == {"event": "barge_in_stop", "aec": True, "peak_rms": 0.0478, "latency_ms": 252}
            if stop == "invalid":
                await ws.send_str("tts:say:../bad:hello")
                assert (await ws.receive()).type == WSMsgType.CLOSE
            elif stop == "barge_in":
                await ws.send_str("tts:say:Preston:" + "x" * 1799 + "\U0001f600")
                assert (await ws.receive()).type == WSMsgType.CLOSE
            else:
                assert "error" in await asyncio.wait_for(ws.receive_json(), 4)
            await ws.close()
            for child in children:
                await asyncio.wait_for(child.wait(), 2)
    asyncio.run(run())


@pytest.mark.parametrize("case", ["exact", "overflow", "unterminated"])
def test_speech_output_bounds(tmp_path, monkeypatch, case):
    import voice_tts as tts
    script = """
import base64, json, sys, time
input()
print(json.dumps(dict(type="ready", model=dict(sample_rate=48000))))
if sys.argv[1] == "unterminated":
    sys.stdout.write("x" * 1000000)
else:
    def chunk(n):
        print(json.dumps(dict(type="chunk", pcm=base64.b64encode(bytes(n)).decode())))
    for _ in range(119):
        chunk(100000)
    chunk(99956)
    if sys.argv[1] == "exact":
        print(json.dumps(dict(type="end")))
        sys.exit()
    chunk(2)
time.sleep(20)
"""
    args = [sys.executable, "-u", "-c", script, case]
    monkeypatch.setattr(tts, "speech_request", lambda *_: (args, b"{}\n"))

    async def run():
        return await asyncio.wait_for(tts.synthesize(tmp_path, tmp_path, [], "test"), 5)

    if case == "exact":
        assert len(asyncio.run(run())) == 12_000_000
    else:
        with pytest.raises(ValueError):
            asyncio.run(run())


@pytest.mark.parametrize("program", ["claude", "codex", "dsh", "hermes", "antigravity"])
@pytest.mark.parametrize("remote", [False, True])
def test_converse_guidance_and_continuation(program, remote):
    script = """
    const assert=require('node:assert/strict');
    const controls={};
    const get=id=>controls[id]??={children:[],after(){},rows:[],append(...items){this.rows.push(...items)},replaceChildren(){this.rows=[]},focus(){},setAttribute(k,v){this[k]=v},toggleAttribute(){},getContext:()=>({clearRect(){}})};
    global.window=global;
    global.document={documentElement:{dataset:{}},getElementById:get,createElement:()=>({append(title,text){this.text=text}}),createTextNode:text=>text};
    global.location={host:'fixture'};
    let keydown;
    global.addEventListener=(type,callback)=>{if(type==='keydown')keydown=callback};
    global.matchMedia=()=>({matches:false});
    global.getComputedStyle=()=>({color:'white'});
    let now=0;
    global.performance={now:()=>now};
    global.showToast=()=>{};
    global.localStorage={getItem:k=>k==='oc-voice-follow-pane'?'0':null,setItem(){}};
    global.crypto??=require('node:crypto').webcrypto;
    global.OrreryDemo={ready:Promise.resolve(),mask:s=>s};
    global.OrreryConversationSource={Source:class{}};
    global.loadCockpitAsset=async()=>{};
    global.promptRecipients={names:[],hasRemote:()=>false};
    global.promptRecipientRevision=0;
    global.promptBusy=false;
    global.pendingAgentAction=global.inspectPrompt=()=>false;
    global.readerApproval=global.readerReply=null;
    const program=process.argv[1], remote=process.argv[2]==='1';
    const agent={name:'Fixture',running:true,program,provider:'local',act_state:'wait',peer_id:'peer',isLocal:false,agent_id:9,mail_instance_id:'a'.repeat(32)};
    const tab={name:'Fixture',machine:'peer',key:'Fixture@peer',agent};
    global.activeRemoteTab=()=>remote?tab:null;
    global.captureComposerTarget=()=>({session:'Fixture',incarnation:'bound'});
    global.currentAgentNamed=()=>agent;
    global.sameSteerTarget=()=>true;
    global.composerVocabulary=global.remoteVocabulary=()=>({program});
    global.promptInput={value:'',dispatchEvent(){}};
    const recovered=[];
    global.pushPromptHistory=text=>recovered.push(text);
    global.promptFiles={entries:[],pending:false};
    global.remoteRelayErrorMessage=code=>code;
    global.peerSnapshotPending=false;
    global.peerSnapshotCurrent=true;
    global.OrreryPeerFixture={isEnabled:()=>true};
    global.peerLatestSnapshot={configured:true,machines:[{peer_id:'peer',slug:'peer',isLocal:false,mail_instance_id:'a'.repeat(32),connection:{state:'connected',directory_stale:false}}],agents:[agent]};
    global.remoteTabs=new Map();
    global.remoteMachineRecordFor=()=>({offline:false});
    global.remoteTabKeyOf=()=>tab.key;
    global.programForRecord=()=>program;
    global.remoteTextRefusal=()=>null;
    global.trackPrompt=()=>({publish(){},cancel(){}});
    const html=require('fs').readFileSync('cockpit.html','utf8');
    for(const [start,end] of [['function peerAgentId','async function openPeerStickerReader'],
      ['function validMailInstanceId','async function peerStickerPin'],
      ['async function acquireRemoteTerminalSession','async function uploadRemoteAttachments'],
      ['function withReference','function clearDeliveredDraft'],
      ['async function relayRemotePrompt','async function sendRemoteTabPrompt']]){
      (0,eval)(html.slice(html.indexOf(start),html.indexOf(end,html.indexOf(start))));
    }
    global.currentTime=1;
    global.sampleRate=16000;
    global.AudioContext=class{
      get currentTime(){return global.currentTime+0.032}
      get outputLatency(){return 0.040}
      audioWorklet={addModule:async()=>{}};
      createMediaStreamSource(){return {connect(){}}}
      createBufferSource(){return source={connect(){},start(){},stop(){this.stopped=true}}}
      async decodeAudioData(){return {}}
      async resume(){}
      async close(){}
    };
    let source,ws;
    global.AudioWorkletProcessor=class{port={postMessage:data=>voiceNode.port.onmessage({data})}};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    const processor=new Capture();
    global.AudioWorkletNode=class{
      port={postMessage:data=>processor.port.onmessage({data})};
      connect(){global.voiceNode=this}
      disconnect(){}
    };
    const track={stop(){},getSettings:()=>({echoCancellation:true})};
    Object.defineProperty(global,'navigator',{value:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}}});
    let sentTexts=[], pages=[], cursorSeq=0, preparedText='', readyToServePages=false;
    const remoteHistory=[{id:'anchor',kind:'text',role:'assistant',text:'old'}];
    const response=(payload,status=200)=>({ok:status===200,status,json:async()=>payload});
    const modes=[];
    let outcome='accepted',preparedMode,releaseDraft,heldDraft=false,clashes=0;
    // A full terminal editor is tried again every half second. Do not wait for it here.
    const timer=setTimeout;
    global.setTimeout=(f,ms)=>ms===500?setImmediate(f):timer(f,ms);
    const holdDraft=async()=>{if(!heldDraft){heldDraft=true;await new Promise(resolve=>{releaseDraft=resolve});}};
    global.STEER_PROGRAMS=new Set(['codex']);
    global.nativeQueueText=()=>true;
    global.sendPreparedPrompt=async(records,text,compose,valid,entries,explicit,quote,steer)=>{
      modes.push(steer?'steer':'normal');
      sentTexts.push(text);
      if(outcome==='draft')await holdDraft();
      if(outcome==='draft')return [{status:'refused',reason:'editor-not-empty'}];
      if(outcome==='clash'&&++clashes<3)return [{status:'refused',reason:'editor-not-empty'}];
      if(steer&&outcome==='refused')return [{status:'refused',reason:'steer-state-changed'}];
      if(text.startsWith('Refused'))return [{status:'refused',reason:'editor-not-empty'}];
      if(pages[0]?.[0]?.role==='user'&&pages[0][0].text==='')pages[0][0].text=text;
      readyToServePages=true;
      return [{status:steer?outcome:'accepted'}];
    };
    let failFirstRemote=true;
    global.fetch=async(url,opts)=>{
      if(url==='/voice/session')return response({ticket:'sample'});
      const target={name:'Fixture',mail_instance_id:'a'.repeat(32),mail_agent_id:9,choice:'choice',revision:'rev'};
      if(url.endsWith('/terminal'))return response({enabled:true,epoch:'epoch',supported:'fresh-managed-pane',steer:opts.headers['X-ORRERY-Mobile-Steer']==='1'});
      if(url.endsWith('/targets'))return response({epoch:'epoch',targets:[target],truncated:false});
      if(url.endsWith('/preview'))return response({epoch:'epoch',target});
      if(url.endsWith('/prepare')){
        preparedText=JSON.parse(opts.body).text;
        preparedMode=JSON.parse(opts.body).mode;
        if(preparedMode)assert.equal(opts.headers['X-ORRERY-Mobile-Steer'],'1');
        return response({epoch:'epoch',target,intent:'intent',confirmation:'confirmation',text:preparedText,state:'prepared',mode:preparedMode});
      }
      if(url.endsWith('/commit')){
        sentTexts.push(preparedText);
        modes.push(preparedMode||'normal');
        if(outcome==='draft')await holdDraft();
        if(outcome==='draft')return response({state:'refused',error:'editor-not-empty',ok:false});
        if(outcome==='clash'&&++clashes<3)return response({state:'refused',error:'editor-not-empty',ok:false});
        if(preparedMode&&outcome==='refused')return response({state:'refused',error:'steer-state-changed',ok:false});
        if(failFirstRemote&&preparedText.startsWith('Refused')){
          failFirstRemote=false;
          return response({state:'refused',error:'input_busy',ok:false});
        }
        if(pages[0]?.[0]?.role==='user'&&pages[0][0].text==='')pages[0][0].text=preparedText;
        readyToServePages=true;
        return response({state:preparedMode?outcome:'accepted',mode:preparedMode,ok:true});
      }
      assert.ok(url.endsWith('/peer-relay/peer/view/conversation?name=Fixture'));
      if(!readyToServePages||!pages.length)return response({ok:true,agent:'Fixture',provider:program,events:remoteHistory});
      const next=pages.shift();
      if(next?.[0]?.id==='uaccepted')now+=45000;
      if(next?.throwOmitted)return response({ok:true,agent:'Fixture',omitted:true,events:remoteHistory});
      remoteHistory.push(...next);
      return response({ok:true,agent:'Fixture',provider:program,events:remoteHistory});
    };
    OrreryConversationSource.Source.prototype.read=async(name,{after})=>{
      if(!after)return {provider:program,after:'c0',events:[]};
      if(!pages.length)return {after:'c'+(++cursorSeq),events:[]};
      const next=pages.shift();
      if(next?.[0]?.id==='uaccepted')now+=45000;
      if(next.throwOmitted)return {after:'c'+(++cursorSeq),omitted:true,events:[]};
      return {after:'c'+(++cursorSeq),events:next};
    };
    global.WebSocket=class{static OPEN=1;sent=[];constructor(){ws=this}send(s){this.sent.push(s)}close(){}};
    get('voiceDetails').hidden=true;
    get('voiceSetup').hidden=true;
    get('voiceOptions').hidden=true;
    require('./voice_ui.js');
    const click=name=>get('voice'+name).onclick({stopPropagation(){}});
    const emit=event=>ws.onmessage({data:JSON.stringify(event)});
    const audio=async gen=>{const b=new ArrayBuffer(8);new DataView(b).setUint32(0,gen);ws.onmessage({data:b});await new Promise(setImmediate);};
    const tick=async(n=8)=>{for(let i=0;i<n;i++)await new Promise(setImmediate);};

    click('Start');
    setImmediate(async()=>{
      try{
        ws.readyState=1;ws.onopen();
        emit({ready:'CPU-Light'});
        click('Talk');
        emit({tts:'ready',epoch:1});
        // Current generation after mode(): 1
        let gen=1;
        const nextGen=()=>++gen;

        // 0) Refused send must keep initial guidance for the next accepted send.
        emit({generation:gen,text:'Refused'});
        await tick(80);
        assert.ok(sentTexts.at(-1).includes('Converse mode:'));
        assert.equal(promptInput.value,'Refused');
        promptInput.value='';

        // 1) Initial turn: two-stage filler + tool -> final answer (separated by tool delay).
        readyToServePages=false;
        pages=[
          [{id:'u1',kind:'text',role:'user',text:''},{id:'a1',kind:'text',role:'assistant',text:'確認しますね。'},{id:'t1',kind:'tool',role:'assistant',text:'Bash'}],
          [{id:'m1',kind:'mail',role:'user',text:'Mail notice'}],
          [{id:'tr1',kind:'tool_result',role:'assistant',text:'Bash · completed'},{id:'a2',kind:'text',role:'assistant',text:'エラーはありませんでした。'}]
        ];
        emit({generation:gen,text:'Check logs'});
        await tick();
        const turn1=sentTexts.at(-1);
        assert.ok(turn1.startsWith('Check logs [Voice '));
        assert.ok(turn1.includes('Reply briefly in spoken language. Converse mode:'));
        assert.ok(turn1.includes('Before searching or running tools, say a short phrase like "Let me check."'));
        assert.ok(!turn1.includes('interrupted'));
        assert.equal(ws.sent.at(-1),'tts:say:Preston:確認しますね。');
        await audio(nextGen());
        source.onended();
        await tick();
        // Finish filler speech while tool is still running; must keep listening and pick up final answer.
        emit({tts:'end',generation:gen});
        nextGen();
        assert.equal(get('voiceStatus').textContent,'Listening');
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:エラーはありませんでした。');
        await audio(nextGen());
        source.onended();
        emit({tts:'end',generation:gen});
        nextGen();
        await tick();

        // 2) Normal follow-up turn (no redundant guidance) + queued second part arriving during playback.
        readyToServePages=false;
        pages=[
          [{id:'u2',kind:'text',role:'user',text:''},{id:'a3',kind:'text',role:'assistant',text:'Let me check.'},{id:'t2',kind:'tool',role:'assistant',text:'Read'}],
          [{id:'tr2',kind:'tool_result',role:'assistant',text:'Read · completed'},{id:'a4',kind:'text',role:'assistant',text:'All good.'}]
        ];
        emit({generation:gen,text:'Status'});
        await tick();
        const turn2=sentTexts.at(-1);
        assert.ok(turn2.startsWith('Status [Voice '));
        assert.ok(!turn2.includes('Converse mode:'));
        assert.ok(!turn2.includes('interrupted'));
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Let me check.');
        await audio(nextGen());
        // Wait for Page 2 to arrive WHILE filler is still playing; must queue, not cut off.
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.ok(!source.stopped);
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Let me check.');
        source.onended();
        emit({tts:'end',generation:gen});
        assert.equal(ws.sent.at(-1),'tts:say:Preston:All good.');
        await audio(nextGen());

        // 3) Barge-in during playback with pre-window VAD + outputLatency + followUp cancellation.
        pages=[[{id:'a5',kind:'text',role:'assistant',text:'Should never speak.'}]];
        const feed=(n,level)=>{for(let i=0;i<n;i++){processor.process([[new Float32Array(320).fill(level)]]);global.currentTime+=0.020;}};
        // 5 frames above VAD floor 0.018 (100ms), then 12 frames >= 0.035 (240ms) -> 352ms + 40ms outputLatency = 392ms.
        feed(5,0.025);
        feed(12,0.045);
        nextGen();
        assert.ok(source.stopped);
        const metric=JSON.parse(ws.sent.findLast(s=>s.startsWith('metrics:')).slice(8));
        assert.equal(metric.event,'barge_in_stop');
        assert.equal(metric.latency_ms,392);
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Should never speak.')));

        // 4) Next turn after interruption carries interrupted notice, then clears on subsequent normal turn.
        readyToServePages=false;
        pages=[
          [{id:'u3',kind:'text',role:'user',text:''},{id:'a6',kind:'text',role:'assistant',text:'Understood.'}]
        ];
        emit({generation:gen,text:'Stop there'});
        await tick();
        const turn3=sentTexts.at(-1);
        assert.ok(turn3.includes('Previous spoken reply was interrupted; treat any unplayed part as unheard.'));
        assert.ok(!turn3.includes('Converse mode:'));
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();
        readyToServePages=false;
        pages=[
          [{id:'u4',kind:'text',role:'user',text:''},{id:'a7',kind:'text',role:'assistant',text:'Done.'}]
        ];
        emit({generation:gen,text:'Continue'});
        await tick();
        const turn4=sentTexts.at(-1);
        assert.ok(!turn4.includes('interrupted'));
        assert.ok(!turn4.includes('Converse mode:'));
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // 5) Manual Esc interruption cancels followUp and sets interrupted notice.
        readyToServePages=false;
        pages=[
          [{id:'u5',kind:'text',role:'user',text:''},{id:'a8',kind:'text',role:'assistant',text:'Checking...'},{id:'t5',kind:'tool',role:'assistant',text:'Grep'}]
        ];
        emit({generation:gen,text:'Search'});
        await tick();
        assert.ok(!sentTexts.at(-1).includes('interrupted'));
        await audio(nextGen());
        keydown({key:'Escape',preventDefault(){},stopImmediatePropagation(){}});
        nextGen();
        assert.ok(source.stopped);
        pages.push([{id:'a9',kind:'text',role:'assistant',text:'Never after esc.'}]);
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Never after esc.')));

        const unmarked=['dsh','hermes','antigravity'].includes(program);
        // 6) New human input during followUp stops reading; omitted falls back to Dictation; timeout exits cleanly.
        readyToServePages=false;
        pages=[
          [{id:'u6',kind:'text',role:'user',text:''},{id:'a10',kind:'text',role:'assistant',text:'One moment.'},...(unmarked?[]:[{id:'t6',kind:'tool',role:'assistant',text:'Bash'}])],
          [{id:'u_other',kind:'text',role:'user',text:'Manual typed prompt'},{id:'a11',kind:'text',role:'assistant',text:'Reply to typed.'}]
        ];
        emit({generation:gen,text:'After esc'});
        await tick();
        assert.ok(sentTexts.at(-1).includes('Previous spoken reply was interrupted'));
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Reply to typed.')));

        // A sticker's answer, or words the agent takes while it works, do not end the reply.
        const joins=[{text:'[Sticker] Yes'},{text:'Also this',queue_delivery:'d1'},{text:'Also this',queue_attachment:true}];
        for(const [n,extra] of joins.entries())for(const early of [true,false]){
          const id='join'+n+early,joined={id:id+'j',kind:'text',role:'user',...extra};
          readyToServePages=false;
          pages=[
            [{id:id+'u',kind:'text',role:'user',text:''},...(early?[joined]:[]),{id:id+'a',kind:'text',role:'assistant',text:'First '+id},{id:id+'t',kind:'tool',role:'assistant',text:'Bash'}],
            [...(early?[]:[joined]),{id:id+'b',kind:'text',role:'assistant',text:'After '+id}]
          ];
          emit({generation:gen,text:'Joined'});
          await tick();
          await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();
          await new Promise(r=>setTimeout(r,350));
          await tick();
          for(const word of ['First ','After '])assert.equal(ws.sent.filter(s=>s.includes(word+id)).length,1,word+id);
          await audio(gen+1);source.onended();emit({tts:'end',generation:gen});nextGen();
        }
        // The relay marks a remote Claude's words. dsh, Hermes and Antigravity mark
        // none: there, words right after a tool came while the agent worked.
        const typed=async(id,before,extra={})=>{
          readyToServePages=false;
          pages=[
            [{id:id+'u',kind:'text',role:'user',text:''},{id:id+'a',kind:'text',role:'assistant',text:'First '+id},...before],
            [{id:id+'j',kind:'text',role:'user',text:'Also this',...extra},{id:id+'b',kind:'text',role:'assistant',text:'After '+id}]
          ];
          emit({generation:gen,text:'Typed'});
          await tick();
          agent.act_state='work';
          await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();
          await new Promise(r=>setTimeout(r,350));
          await tick();
          const heard=ws.sent.some(s=>s.includes('After '+id));
          agent.act_state='wait';
          if(heard){await audio(gen+1);source.onended();emit({tts:'end',generation:gen});nextGen();}
          return heard;
        };
        const used={id:'used',kind:'tool',role:'assistant',text:'Bash'};
        assert.equal(await typed('mark',[{...used,id:'mt'}],{joined:true}),true,'marked');
        assert.equal(await typed('tool',[{...used,id:'tt'}]),unmarked,'after a tool');
        assert.equal(await typed('done',[]),false,'after the reply');
        assert.equal(await typed('note',[{...used,id:'nt',text:'Context compacted',step_boundary:true}]),false,'after a notice');
        // Another spoken question takes over, even when it joins the turn.
        readyToServePages=false;
        pages=[
          [{id:'uv',kind:'text',role:'user',text:''},{id:'av',kind:'text',role:'assistant',text:'Before speech.'},{id:'tv',kind:'tool',role:'assistant',text:'Bash'}],
          [{id:'uv2',kind:'text',role:'user',queue_delivery:'d2',text:'Other [Voice 0123abcd · Reply briefly.]'},{id:'av2',kind:'text',role:'assistant',text:'Reply to other speech.'}]
        ];
        emit({generation:gen,text:'Other speech'});
        await tick();
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Reply to other speech.')));

        // Timeout test: followUp stops when performance.now exceeds 90s.
        readyToServePages=false;
        pages=[
          [{id:'u7',kind:'text',role:'user',text:''},{id:'a12',kind:'text',role:'assistant',text:'Working...'},{id:'t7',kind:'tool',role:'assistant',text:'Bash'}]
        ];
        emit({generation:gen,text:'Long tool'});
        await tick();
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();
        now+=95000;
        pages.push([{id:'a13',kind:'text',role:'assistant',text:'Too late.'}]);
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Too late.')));

        if(program==='codex'){
          const pause=ms=>new Promise(r=>setTimeout(r,ms));
          const finish=async()=>{await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();};
          for(const scenario of ['accepted','unknown','refused','stalled','unsupported']){
            outcome=scenario==='stalled'?'refused':scenario;
            if(scenario==='unsupported')STEER_PROGRAMS.clear();
            readyToServePages=false;
            pages=[];
            emit({generation:gen,text:'First part'});
            await tick();
            const first=sentTexts.at(-1),start=modes.length;
            agent.act_state='work';
            const held=['refused','stalled','unsupported'].includes(scenario);
            const second=[{id:'u'+scenario,kind:'text',role:'user',text:''},
                          {id:'a'+scenario,kind:'text',role:'assistant',text:'Answer '+scenario}];
            if(!held){readyToServePages=false;pages=[second];}
            emit({generation:gen,text:'Second part'});
            await tick();
            assert.deepEqual(modes.slice(start),scenario==='unsupported'?[]:['steer']);
            if(held){
              if(scenario==='unsupported')emit({generation:gen,text:'and more'});
              pages=[[{id:'first'+scenario,kind:'text',role:'user',text:first},
                      {id:'old'+scenario,kind:'text',role:'assistant',text:'First answer'}]];
              agent.act_state=scenario==='unsupported'?'unknown':'wait';
              await pause(450);
              assert.equal(ws.sent.at(-1),'tts:say:Preston:First answer');
              // A long first answer must not consume the hold budget.
              now+=121000;
              await pause(400);
              assert.equal(promptInput.value,'');
              assert.deepEqual(modes.slice(start),scenario==='unsupported'?[]:['steer']);
              if(scenario==='stalled'){
                // The worker never sends end after the last clip.
                await audio(nextGen());source.onended();
                const stalledGen=gen;
                now+=480000;
                await pause(400);
                assert.equal(ws.sent.at(-1),'barge_in');
                nextGen();
                assert.equal(promptInput.value,'Second part');
                assert.equal(get('voiceCaption').textContent,'Not sent · Check terminal');
                emit({tts:'end',generation:stalledGen});
                assert.deepEqual(modes.slice(start),['steer']);
                promptInput.value='';
                continue;
              }
              readyToServePages=false;
              pages=[second];
              await finish();
              await pause(400);
              assert.deepEqual(modes.slice(start),scenario==='unsupported'?['normal']:['steer','normal']);
              if(scenario==='refused')assert.equal(sentTexts.at(-1),sentTexts.at(-2));
            }
            agent.act_state='wait';
            const prefix=scenario==='unsupported'?'Second part and more':'Second part';
            assert.ok(sentTexts.at(-1).startsWith(prefix+' [Voice '));
            assert.equal(ws.sent.at(-1),'tts:say:Preston:Answer '+scenario);
            await finish();
          }
          const count=modes.length;
          agent.act_state='work';
          emit({generation:gen,text:'Expired'});
          await tick();
          now+=121000;
          await pause(400);
          assert.equal(modes.length,count);
          assert.equal(get('voiceCaption').textContent,'Not sent · Check terminal');
          assert.equal(promptInput.value,'Expired');
          promptInput.value='';
          STEER_PROGRAMS.add('codex');
          outcome='draft';
          emit({generation:gen,text:'Draft blocked'});
          await tick();
          emit({generation:gen,text:'while sending'});
          releaseDraft();
          await pause(450);
          assert.equal(modes.length,count+7);
          assert.equal(get('voiceCaption').textContent,'Check terminal draft');
          assert.equal(promptInput.value,'Draft blocked while sending');
          promptInput.value='Typed draft';
          heldDraft=false;
          emit({generation:gen,text:'Next'});
          await tick();
          emit({generation:gen,text:'part'});
          releaseDraft();
          await tick(80);
          assert.equal(promptInput.value,'Typed draft');
          assert.deepEqual(recovered,['Next part']);
          // A notice that leaves the editor in time does not cost the user a turn.
          promptInput.value='';
          agent.act_state='wait';
          readyToServePages=false;
          pages=[[{id:'uclash',kind:'text',role:'user',text:''},{id:'aclash',kind:'text',role:'assistant',text:'Forgotten.'}]];
          const from=sentTexts.length;
          outcome='clash';
          emit({generation:gen,text:'Forget that'});
          await tick(80);
          assert.deepEqual(sentTexts.slice(from).map(text=>text.split(' [Voice ')[0]),Array(3).fill('Forget that'));
          assert.equal(promptInput.value,'');
          assert.equal(ws.sent.at(-1),'tts:say:Preston:Forgotten.');
          await finish();
          agent.act_state='wait';
          outcome='accepted';
        }

        // A message sent by hand is answered aloud too, and images go with the words.
        const heard=text=>assert.equal(ws.sent.at(-1),'tts:say:Preston:'+text);
        const done=async()=>{await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();};
        global.trackPrompt=(target,text,shown,entries,single,readReply)=>{
          const read=readReply?.(text);
          return {publish(){read?.(true)},cancel(){read?.(false)}};
        };
        global.uploadRemoteAttachments=async(tab,entries)=>entries.map(entry=>'./'+entry.name);
        const local=global.sendPreparedPrompt;
        global.sendPreparedPrompt=async([record],draft,compose,valid,entries,...rest)=>local([record],
          compose([draft,...entries.map(entry=>'./'+entry.name)].join('\\n\\n'),record),compose,valid,entries,...rest);
        readyToServePages=false;
        pages=[[{id:'uhand',kind:'text',role:'user',text:'Look at this'},{id:'ahand',kind:'text',role:'assistant',text:'A cat.'}]];
        if(remote){
          const result=await relayRemotePrompt(tab,{draft:'Look at this',vocabulary:{program}});
          assert.ok(result.ok,result.message);result.receipt.publish(1);
        }else{
          const read=await OrreryVoices.typed('Fixture');read('Look at this')(true);readyToServePages=true;
        }
        await tick();heard('A cat.');await done();
        promptFiles.entries=[{name:'a.png',kind:'image'}];promptFiles.drop=sent=>{promptFiles.entries=promptFiles.entries.filter(entry=>!sent.includes(entry))};
        // A file that is added while the others are on their way stays.
        const late={name:'late.png',kind:'image'},deliver=global.fetch;
        if(remote)global.fetch=(url,opts)=>{if(url.endsWith('/commit'))promptFiles.entries=[...promptFiles.entries,late];return deliver(url,opts)};
        const words=text=>[{id:'uimage',kind:'text',role:'user',text:text+'\\n[image attachment]'},{id:'aimage',kind:'text',role:'assistant',text:'It is black.'}];
        readyToServePages=false;pages=[];
        emit({generation:gen,text:'Which colour?'});
        await tick(80);
        assert.match(sentTexts.at(-1),/^Which colour\\? \\[Voice [^\\n]+\\]\\n\\n@?\\.\\/a\\.png ?$/);
        assert.deepEqual(promptFiles.entries,remote?[late]:[]);
        global.fetch=deliver;promptFiles.entries=[];
        pages=[words(sentTexts.at(-1).trim())];
        await new Promise(r=>setTimeout(r,350));await tick();
        heard('It is black.');await done();
        global.sendPreparedPrompt=local;

        // Omitted history during followUp falls back safely to Dictation.
        readyToServePages=false;
        pages=[
          [{id:'u8',kind:'text',role:'user',text:''},{id:'a14',kind:'text',role:'assistant',text:'Hold on.'},{id:'t8',kind:'tool',role:'assistant',text:'Bash'}]
        ];
        emit({generation:gen,text:'Trigger omitted'});
        await tick();
        await audio(nextGen());
        pages.push({throwOmitted:true});
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        assert.equal(ws.sent.at(-1),'tts:off');

        click('Close');
      }catch(e){
        console.error(e);
        process.exit(1);
      }
    });
    """
    subprocess.run(["node", "-e", script, program, "1" if remote else "0"], check=True, cwd=Path(__file__).resolve().parents[1])


def test_worklet_vad_onset_and_silence_reset():
    script = """
    const assert=require('node:assert/strict');
    global.currentTime=0;
    global.sampleRate=16000;
    global.AudioWorkletProcessor=class {port={postMessage:m=>this.frames.push(m)};};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');

    const node=new Capture(), frames=[];
    node.frames=frames;
    const feed=(n,level)=>{
      for(let i=0;i<n;i++){
        node.process([[new Float32Array(320).fill(level)]]);
        global.currentTime+=0.020;
      }
    };
    // 1) Isolated early blip followed by >= 80 ms (4 frames) silence must reset onset.
    node.port.onmessage({data:{generation:1,mode:'monitor',clip:1}});
    feed(2,0.040);
    feed(4,0.005);
    feed(3,0.025);
    feed(12,0.045);
    assert.ok(frames.at(-1).detected);
    // Blip was at t=0..0.04, silence at t=0.04..0.12, true voice started at t=0.12.
    // Trigger happened at frame 20 (t=0.42), stoppedAt=0.432 -> 432-120 = 312ms.
    node.port.onmessage({data:{generation:2,mode:'confirm',stoppedAt:global.currentTime+0.012}});
    assert.equal(frames.at(-1).latency,312);
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def test_converse_round1_boundary_guards():
    script = """
    const assert=require('node:assert/strict');
    const controls={};
    const get=id=>controls[id]??={children:[],after(){},rows:[],append(...items){this.rows.push(...items)},replaceChildren(){this.rows=[]},focus(){},setAttribute(k,v){this[k]=v},toggleAttribute(){},getContext:()=>({clearRect(){}})};
    global.window=global;
    global.document={documentElement:{dataset:{}},getElementById:get,createElement:()=>({append(title,text){this.text=text}}),createTextNode:text=>text};
    global.location={host:'fixture'};
    global.addEventListener=()=>{};
    global.matchMedia=()=>({matches:false});
    global.getComputedStyle=()=>({color:'white'});
    let now=0;
    global.performance={now:()=>now};
    global.showToast=()=>{};
    global.localStorage={getItem:()=>null,setItem(){}};
    global.crypto??=require('node:crypto').webcrypto;
    global.OrreryDemo={ready:Promise.resolve(),mask:s=>s};
    global.OrreryConversationSource={Source:class{}};
    global.loadCockpitAsset=async()=>{};
    global.promptRecipients={names:[],hasRemote:()=>false};
    global.promptRecipientRevision=0;
    global.promptBusy=false;
    global.promptFiles={entries:[],pending:false};
    global.pendingAgentAction=global.inspectPrompt=()=>false;
    global.readerApproval=global.readerReply=null;
    const myInstance='a'.repeat(32), otherInstance='b'.repeat(32);
    const otherAgent={name:'Fixture',running:true,program:'codex',provider:'local',act_state:'work',agent_id:9,mail_instance_id:otherInstance};
    const myAgent={name:'Fixture',running:true,program:'codex',provider:'local',act_state:'wait',peer_id:'peer',isLocal:false,agent_id:9,mail_instance_id:myInstance};
    const tab={name:'Fixture',machine:'peer',key:'Fixture@peer',agent:myAgent};
    global.activeRemoteTab=()=>tab;
    global.captureComposerTarget=()=>({session:'Fixture',incarnation:'bound'});
    global.currentAgentNamed=()=>myAgent;
    global.sameSteerTarget=()=>true;
    global.composerVocabulary=global.remoteVocabulary=()=>({program:'codex'});
    global.promptInput={value:'',dispatchEvent(){}};
    global.remoteRelayErrorMessage=code=>code;
    global.peerSnapshotPending=false;
    global.peerSnapshotCurrent=true;
    global.OrreryPeerFixture={isEnabled:()=>true};
    global.peerLatestSnapshot={configured:true,machines:[{peer_id:'peer',slug:'peer',isLocal:false,mail_instance_id:myInstance,connection:{state:'connected',directory_stale:false}}],agents:[otherAgent,myAgent]};
    global.remoteTabs=new Map();
    global.remoteMachineRecordFor=()=>({offline:false});
    global.remoteTabKeyOf=()=>tab.key;
    global.programForRecord=()=>'codex';
    global.remoteTextRefusal=()=>null;
    global.trackPrompt=()=>({publish(){},cancel(){}});
    const html=require('fs').readFileSync('cockpit.html','utf8');
    for(const [start,end] of [['function peerAgentId','async function openPeerStickerReader'],
      ['function validMailInstanceId','async function peerStickerPin'],
      ['async function acquireRemoteTerminalSession','async function uploadRemoteAttachments'],
      ['function withReference','function clearDeliveredDraft'],
      ['async function relayRemotePrompt','async function sendRemoteTabPrompt']]){
      (0,eval)(html.slice(html.indexOf(start),html.indexOf(end,html.indexOf(start))));
    }
    const timers=new Map();
    let timerSeq=100;
    const nativeSetTimeout=global.setTimeout, nativeClearTimeout=global.clearTimeout;
    const followTimers=[];
    global.setTimeout=(fn,ms)=>{
      if(ms===90000){
        const id=++timerSeq;
        const entry={id,fn,ms,cleared:false};
        timers.set(id,entry);
        followTimers.push(entry);
        return id;
      }
      return nativeSetTimeout(fn,ms);
    };
    global.clearTimeout=id=>{
      if(timers.has(id)){timers.get(id).cleared=true;timers.delete(id);return;}
      return nativeClearTimeout(id);
    };
    global.currentTime=1;global.sampleRate=16000;
    let source,ws;
    global.AudioContext=class{
      get currentTime(){return global.currentTime+0.032}
      audioWorklet={addModule:async()=>{}};
      createMediaStreamSource(){return {connect(){}}}
      createBufferSource(){return source={connect(){},start(){},stop(){this.stopped=true}}}
      async decodeAudioData(){return {}}
      async resume(){}
      async close(){}
    };
    global.AudioWorkletProcessor=class{port={postMessage:data=>voiceNode.port.onmessage({data})}};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    const processor=new Capture();
    global.AudioWorkletNode=class{port={postMessage:data=>processor.port.onmessage({data})};connect(){global.voiceNode=this}disconnect(){}};
    const track={stop(){},getSettings:()=>({echoCancellation:true})};
    Object.defineProperty(global,'navigator',{value:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}}});
    let pages=[], preparedText='', readyToServePages=false, hangNextPoll=false, abortedSignals=[];
    const remoteHistory=[{id:'anchor',kind:'text',role:'assistant',text:'old'}];
    const response=(payload,status=200)=>({ok:status===200,status,json:async()=>payload});
    global.fetch=async(url,opts)=>{
      if(url==='/voice/session')return response({ticket:'sample'});
      const target={name:'Fixture',mail_instance_id:myInstance,mail_agent_id:9,choice:'choice',revision:'rev'};
      if(url.endsWith('/terminal'))return response({enabled:true,epoch:'epoch',supported:'fresh-managed-pane'});
      if(url.endsWith('/targets'))return response({epoch:'epoch',targets:[target],truncated:false});
      if(url.endsWith('/preview'))return response({epoch:'epoch',target});
      if(url.endsWith('/prepare')){
        preparedText=JSON.parse(opts.body).text;
        return response({epoch:'epoch',target,intent:'intent',confirmation:'confirmation',text:preparedText,state:'prepared'});
      }
      if(url.endsWith('/commit')){
        const u=pages[0]?.find(e=>e.role==='user'&&e.text==='');
        if(u)u.text=preparedText;
        readyToServePages=true;
        return response({state:'accepted',ok:true});
      }
      if(hangNextPoll){
        hangNextPoll=false;
        return new Promise((_,reject)=>{
          const sig=opts.signal;
          const fail=()=>{abortedSignals.push(sig.aborted);reject(Object.assign(new Error('Aborted'),{name:'AbortError'}));};
          if(sig.aborted)fail(); else sig.addEventListener('abort',fail,{once:true});
        });
      }
      if(!readyToServePages||!pages.length)return response({ok:true,agent:'Fixture',events:remoteHistory});
      const next=pages.shift();
      remoteHistory.push(...next);
      return response({ok:true,agent:'Fixture',events:remoteHistory});
    };
    global.WebSocket=class{static OPEN=1;sent=[];constructor(){ws=this}send(s){this.sent.push(s)}close(){}};
    get('voiceDetails').hidden=true;get('voiceSetup').hidden=true;get('voiceOptions').hidden=true;
    require('./voice_ui.js');
    const click=name=>get('voice'+name).onclick({stopPropagation(){}});
    const emit=event=>ws.onmessage({data:JSON.stringify(event)});
    const audio=async gen=>{const b=new ArrayBuffer(8);new DataView(b).setUint32(0,gen);ws.onmessage({data:b});await new Promise(setImmediate);};
    const tick=async(n=8)=>{for(let i=0;i<n;i++)await new Promise(setImmediate);};

    click('Start');
    setImmediate(async()=>{
      try{
        ws.readyState=1;ws.onopen();
        emit({ready:'CPU-Light'});
        click('Talk');
        emit({tts:'ready',epoch:1});
        let gen=1;const nextGen=()=>++gen;

        // A) Same-page Codex step_turn: start(t1)->user->assistant->end(t1)->start(t2)->assistant(leak)
        readyToServePages=false;
        pages=[[
          {id:'st1',kind:'system',role:'system',step_turn:{id:'turn1',phase:'start'}},
          {id:'u1',kind:'text',role:'user',text:''},
          {id:'a1',kind:'text',role:'assistant',text:'Turn 1 same page.'},
          {id:'et1',kind:'system',role:'system',step_turn:{id:'turn1',phase:'end'}},
          {id:'st2',kind:'system',role:'system',step_turn:{id:'turn2',phase:'start'}},
          {id:'a2',kind:'text',role:'assistant',text:'Turn 2 same page leak.'}
        ]];
        emit({generation:gen,text:'Same page turn'});
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Turn 1 same page.');
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Turn 2 same page leak.')));

        // B) Cross-page Codex step_turn: start(t1)->user->assistant on page 1, end(t1)->start(t2)->assistant on page 2
        readyToServePages=false;
        pages=[
          [{id:'st3',kind:'system',role:'system',step_turn:{id:'turn3',phase:'start'}},
           {id:'u2',kind:'text',role:'user',text:''},
           {id:'a3',kind:'text',role:'assistant',text:'Cross page 1.'}],
          [{id:'et3',kind:'system',role:'system',step_turn:{id:'turn3',phase:'end'}},
           {id:'st4',kind:'system',role:'system',step_turn:{id:'turn4',phase:'start'}},
           {id:'a4',kind:'text',role:'assistant',text:'Cross page leak.'}]
        ];
        emit({generation:gen,text:'Cross page turn'});
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Cross page 1.');
        await audio(nextGen());
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Cross page leak.')));
        source.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // C) Cross-page missing end: new turn start(turn6) immediately ends turn5 and stops scan before turn6 assistant
        readyToServePages=false;
        pages=[
          [{id:'st5',kind:'system',role:'system',step_turn:{id:'turn5',phase:'start'}},
           {id:'u3',kind:'text',role:'user',text:''},
           {id:'a5',kind:'text',role:'assistant',text:'Turn 5 ok.'}],
          [{id:'st6',kind:'system',role:'system',step_turn:{id:'turn6',phase:'start'}},
           {id:'a6',kind:'text',role:'assistant',text:'Turn 6 leak.'}]
        ];
        emit({generation:gen,text:'Missing end'});
        await tick();
        await audio(nextGen());
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Turn 6 leak.')));
        source.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // D) followTurn newHuman priority: [oldAnswer, newUser] while existing speech + queue are active
        //    must NOT play/queue oldAnswer, must stop active source & queue, and send barge_in.
        readyToServePages=false;
        pages=[
          [{id:'u4',kind:'text',role:'user',text:''},
           {id:'a7',kind:'text',role:'assistant',text:'Part one.'},
           {id:'t7',kind:'tool',role:'assistant',text:'Read'},
           {id:'a8',kind:'text',role:'assistant',text:'Queued part two.'}]
        ];
        emit({generation:gen,text:'New human priority'});
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Part one.');
        await audio(nextGen());
        pages.push([
          {id:'a9',kind:'text',role:'assistant',text:'Stale answer before user.'},
          {id:'u_new',kind:'text',role:'user',text:'Manual interrupt'}
        ]);
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        nextGen();
        assert.ok(source.stopped);
        assert.equal(ws.sent.at(-1),'barge_in');
        assert.equal(get('voiceStatus').textContent,'Listening');
        assert.ok(!ws.sent.some(s=>s.includes('Stale answer before user.')||s.includes('Queued part two.')));

        // D2) Same-page boundary + new user simultaneous arrival:
        // (1) Initial page [start(t), user, oldAnswer, end(t), start(t_next), newUser] -> never speaks oldAnswer.
        readyToServePages=false;
        pages=[[
          {id:'r2_st1',kind:'system',role:'system',step_turn:{id:'r2t1',phase:'start'}},
          {id:'r2_u1',kind:'text',role:'user',text:''},
          {id:'r2_a1',kind:'text',role:'assistant',text:'Initial old before boundary+user.'},
          {id:'r2_et1',kind:'system',role:'system',step_turn:{id:'r2t1',phase:'end'}},
          {id:'r2_st2',kind:'system',role:'system',step_turn:{id:'r2t2',phase:'start'}},
          {id:'r2_u1_new',kind:'text',role:'user',text:'New user right after end'}
        ]];
        emit({generation:gen,text:'Boundary initial with end'});
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Initial old before boundary+user.')));
        assert.equal(get('voiceStatus').textContent,'Listening');

        // (2) Initial page missing end: [start(t), user, oldAnswer, start(t_next), newUser] -> never speaks oldAnswer.
        readyToServePages=false;
        pages=[[
          {id:'r2_st3',kind:'system',role:'system',step_turn:{id:'r2t3',phase:'start'}},
          {id:'r2_u2',kind:'text',role:'user',text:''},
          {id:'r2_a2',kind:'text',role:'assistant',text:'Initial old missing end.'},
          {id:'r2_st4',kind:'system',role:'system',step_turn:{id:'r2t4',phase:'start'}},
          {id:'r2_u2_new',kind:'text',role:'user',text:'New user after start'}
        ]];
        emit({generation:gen,text:'Boundary initial missing end'});
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Initial old missing end.')));
        assert.equal(get('voiceStatus').textContent,'Listening');

        // (3) followTurn page [oldAnswer, end(t), start(t_next), newUser] and [oldAnswer, start(t_next), newUser]
        //     must stop active speech, discard queue, and emit zero extra tts:say.
        for(const withEnd of [true,false]){
          readyToServePages=false;
          const tid=withEnd?'r2t5':'r2t7', tidNext=withEnd?'r2t6':'r2t8';
          pages=[[
            {id:`${tid}_st`,kind:'system',role:'system',step_turn:{id:tid,phase:'start'}},
            {id:`${tid}_u`,kind:'text',role:'user',text:''},
            {id:`${tid}_a1`,kind:'text',role:'assistant',text:`Active ${tid}.`},
            {id:`${tid}_tool`,kind:'tool',role:'assistant',text:'Read'},
            {id:`${tid}_q`,kind:'text',role:'assistant',text:`Queued ${tid}.`}
          ]];
          emit({generation:gen,text:`Follow boundary ${tid}`});
          await tick();
          assert.equal(ws.sent.at(-1),`tts:say:Preston:Active ${tid}.`);
          await audio(nextGen());
          const tail=[
            {id:`${tid}_old`,kind:'text',role:'assistant',text:`Late old ${tid}.`},
            ...(withEnd?[{id:`${tid}_et`,kind:'system',role:'system',step_turn:{id:tid,phase:'end'}}]:[]),
            {id:`${tidNext}_st`,kind:'system',role:'system',step_turn:{id:tidNext,phase:'start'}},
            {id:`${tidNext}_unew`,kind:'text',role:'user',text:`Interrupt ${tid}`}
          ];
          pages.push(tail);
          await new Promise(r=>nativeSetTimeout(r,350));
          await tick();
          nextGen();
          assert.ok(source.stopped);
          assert.equal(ws.sent.at(-1),'barge_in');
          assert.ok(!ws.sent.some(s=>s.includes(`Late old ${tid}.`)||s.includes(`Queued ${tid}.`)));
        }

        // (4) No trailing user: [oldAnswer, end(t), start(t_next), otherAnswer] plays ONLY oldAnswer.
        readyToServePages=false;
        pages=[[
          {id:'r2_st9',kind:'system',role:'system',step_turn:{id:'r2t9',phase:'start'}},
          {id:'r2_u9',kind:'text',role:'user',text:''},
          {id:'r2_a9',kind:'text',role:'assistant',text:'Only old answer.'},
          {id:'r2_et9',kind:'system',role:'system',step_turn:{id:'r2t9',phase:'end'}},
          {id:'r2_st10',kind:'system',role:'system',step_turn:{id:'r2t10',phase:'start'}},
          {id:'r2_a10',kind:'text',role:'assistant',text:'Other turn answer.'}
        ]];
        emit({generation:gen,text:'No trailing user'});
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Only old answer.');
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Other turn answer.')));

        // E) Remote identity isolation with sawTool=false:
        // otherAgent has act_state:'work' and same name 'Fixture', but different mail_instance_id;
        // myAgent has act_state:'wait', so after tts:end with no tools, followTurn must stop immediately.
        readyToServePages=false;
        pages=[[{id:'iso_u',kind:'text',role:'user',text:''},{id:'iso_a',kind:'text',role:'assistant',text:'Isolated reply.'}]];
        emit({generation:gen,text:'Identity isolation'});
        await tick();
        await audio(nextGen());source.onended();emit({tts:'end',generation:gen});nextGen();await tick();
        pages.push([{id:'iso_late',kind:'text',role:'assistant',text:'Should not poll after end.'}]);
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('Should not poll after end.')));

        // Fixed 90s deadline (NOT reset by tool progress) + hanging fetch abort.
        readyToServePages=false;
        pages=[
          [{id:'u5',kind:'text',role:'user',text:''},{id:'a10',kind:'text',role:'assistant',text:'Checking...'},{id:'t10',kind:'tool',role:'assistant',text:'Bash'}]
        ];
        emit({generation:gen,text:'Fixed deadline'});
        await tick();
        await audio(nextGen());
        // Tool progress at t=60s must NOT extend the 90s deadline beyond t=90s!
        now=60000;
        pages.push([{id:'tr10',kind:'tool_result',role:'assistant',text:'Bash · completed'},{id:'t11',kind:'tool',role:'assistant',text:'Grep'}]);
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        now=91000;
        pages.push([{id:'a11',kind:'text',role:'assistant',text:'After 90s fixed cap.'}]);
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        assert.ok(!ws.sent.some(s=>s.includes('After 90s fixed cap.')));
        source.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // Hanging fetch aborted by single-shot 90s setTimeout without falling back to Dictation.
        now=0;
        readyToServePages=false;
        pages=[
          [{id:'u6',kind:'text',role:'user',text:''},{id:'a12',kind:'text',role:'assistant',text:'Wait fetch.'},{id:'t12',kind:'tool',role:'assistant',text:'Bash'}]
        ];
        emit({generation:gen,text:'Hung fetch'});
        await tick();
        await audio(nextGen());
        hangNextPoll=true;
        await new Promise(r=>nativeSetTimeout(r,350));
        await tick();
        const activeTimer=followTimers.at(-1);
        assert.ok(activeTimer&&!activeTimer.cleared);
        activeTimer.fn();
        await tick();
        assert.deepEqual(abortedSignals,[true]);
        assert.ok(activeTimer.cleared);
        assert.equal(get('voiceTalk')['aria-pressed'],'true');
        source.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // F) Speech queue bounds:
        // (1) Item count cap: 1 first + 8 queued = 9 spoken from 11 short items (total chars << 7200).
        readyToServePages=false;
        const shortMany=Array.from({length:11},(_,i)=>({id:'qs'+i,kind:'text',role:'assistant',text:`Item${i}`}));
        pages=[[{id:'u7a',kind:'text',role:'user',text:''},...shortMany]];
        emit({generation:gen,text:'Queue count cap'});
        await tick();
        let shortCount=0;
        while(ws.sent.at(-1).startsWith('tts:say:')){
          shortCount++;
          await audio(nextGen());
          source.onended();
          emit({tts:'end',generation:gen});
          await tick();
        }
        nextGen();
        assert.equal(shortCount,9);
        assert.ok(!ws.sent.some(s=>s.includes('Item9')||s.includes('Item10')));

        // (2) Char cap (7200): 6 items * 1500 chars -> 1 first + 4 queued (6000 <= 7200; 5th would be 7500 > 7200) = 5 spoken.
        readyToServePages=false;
        const charMany=Array.from({length:6},(_,i)=>({id:'qc'+i,kind:'text',role:'assistant',text:`Char${i}-`+'x'.repeat(1494)}));
        pages=[[{id:'u7b',kind:'text',role:'user',text:''},...charMany]];
        emit({generation:gen,text:'Queue char cap'});
        await tick();
        let charCount=0;
        while(ws.sent.at(-1).startsWith('tts:say:')){
          charCount++;
          await audio(nextGen());
          source.onended();
          emit({tts:'end',generation:gen});
          await tick();
        }
        nextGen();
        assert.equal(charCount,5);
        assert.ok(!ws.sent.some(s=>s.includes('Char5-')));

        click('Close');
      }catch(e){
        console.error(e);
        process.exit(1);
      }
    });
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def test_converse_claude_atomic_rewrite_resyncs_and_fails_closed_on_bounds():
    script = """
    const assert=require('node:assert/strict');
    const controls={};
    const get=id=>controls[id]??={children:[],after(){},rows:[],append(...items){this.rows.push(...items)},replaceChildren(){this.rows=[]},focus(){},setAttribute(k,v){this[k]=v},toggleAttribute(){},getContext:()=>({clearRect(){}})};
    global.window=global;
    global.document={documentElement:{dataset:{}},getElementById:get,createElement:()=>({append(title,text){this.text=text}}),createTextNode:text=>text};
    global.location={host:'fixture'};
    global.addEventListener=()=>{};
    global.matchMedia=()=>({matches:false});
    global.getComputedStyle=()=>({color:'white'});
    global.performance={now:()=>0};
    global.showToast=()=>{};
    global.localStorage={getItem:k=>k==='oc-voice-follow-pane'?'0':null,setItem(){}};
    global.crypto??=require('node:crypto').webcrypto;
    global.OrreryDemo={ready:Promise.resolve(),mask:s=>s};
    global.OrreryConversationSource={Source:class{}};
    global.loadCockpitAsset=async()=>{};
    global.promptRecipients={names:[],hasRemote:()=>false};
    global.promptRecipientRevision=0;
    global.promptBusy=false;
    global.promptFiles={entries:[],pending:false};
    global.pendingAgentAction=global.inspectPrompt=()=>false;
    global.readerApproval=global.readerReply=null;
    let currentProgram='claude-code';
    const myAgent=()=>({running:true,program:currentProgram,provider:'anthropic',act_state:'wait'});
    global.activeRemoteTab=()=>null;
    global.captureComposerTarget=()=>({session:'Fixture',incarnation:'bound'});
    global.currentAgentNamed=myAgent;
    global.sameSteerTarget=()=>true;
    global.composerVocabulary=()=>({program:currentProgram});
    global.promptInput={value:'',dispatchEvent(){}};
    global.currentTime=1;global.sampleRate=16000;
    global.AudioContext=class{
      get currentTime(){return global.currentTime+0.032}
      audioWorklet={addModule:async()=>{}};
      createMediaStreamSource(){return {connect(){}}}
      createBufferSource(){return global.lastSource={connect(){},start(){},stop(){this.stopped=true}}}
      async decodeAudioData(){return {}}
      async resume(){}
      async close(){}
    };
    global.AudioWorkletProcessor=class{port={postMessage:data=>voiceNode.port.onmessage({data})}};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    const processor=new Capture();
    global.AudioWorkletNode=class{port={postMessage:data=>processor.port.onmessage({data})};connect(){global.voiceNode=this}disconnect(){}};
    const track={stop(){},getSettings:()=>({echoCancellation:true})};
    Object.defineProperty(global,'navigator',{value:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}}});
    let ws;
    global.WebSocket=class{static OPEN=1;sent=[];constructor(){ws=this}send(s){this.sent.push(s)}close(){}};
    global.fetch=async url=>{
      if(url==='/voice/session')return {ok:true,status:200,json:async()=>({ticket:'sample'})};
      throw Error('Unexpected fetch: '+url);
    };
    get('voiceDetails').hidden=true;get('voiceSetup').hidden=true;get('voiceOptions').hidden=true;

    let sentText='';
    global.sendPreparedPrompt=async(_,text)=>{sentText=text;return [{status:'accepted'}];};
    let readHandler=async()=>({after:'init'});
    OrreryConversationSource.Source.prototype.read=async(name,opts)=>readHandler(name,opts);
    require('./voice_ui.js');

    const click=name=>get('voice'+name).onclick({stopPropagation(){}});
    const emit=event=>ws.onmessage({data:JSON.stringify(event)});
    const audio=async gen=>{const b=new ArrayBuffer(8);new DataView(b).setUint32(0,gen);ws.onmessage({data:b});await new Promise(setImmediate);};
    const tick=async(n=10)=>{for(let i=0;i<n;i++)await new Promise(setImmediate);};

    click('Start');
    setImmediate(async()=>{
      try{
        await tick();
        ws.readyState=1;ws.onopen();
        emit({ready:'CPU-Light'});
        click('Talk');
        emit({tts:'ready',epoch:1});
        let gen=1;const nextGen=()=>++gen;
        const bindingId='a'.repeat(24);

        // 1) Atomic rewrite during deliver() before marker matched: resyncs without fallback, never speaks old turn.
        let step=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(step===0)return {provider:'claude',binding_id:bindingId,after:'f1:100:0:0',events:[]};
            return {
              provider:'claude',binding_id:bindingId,after:'f2:500:0:0',
              events:[
                {id:'100:0:0',kind:'text',role:'user',text:'Old turn prompt',ts:'t0'},
                {id:'200:0:0',kind:'text',role:'assistant',text:'Old turn reply should never speak.',ts:'t1'},
                {id:'300:0:0',kind:'text',role:'user',text:sentText,ts:'t2'},
                {id:'400:0:0',kind:'text',role:'assistant',text:'Resynced reply one.',ts:'t3'}
              ]
            };
          }
          if(after==='f1:100:0:0'){
            step=1;
            throw Object.assign(new Error('changed'),{code:'history_changed'});
          }
          return {provider:'claude',binding_id:bindingId,after,events:[]};
        };
        emit({generation:gen,text:'First rewrite'});
        await tick();
        assert.equal(get('voiceTalk')['aria-pressed'],'true');
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Resynced reply one.');
        assert.ok(!ws.sent.some(s=>s.includes('Old turn reply')));
        await audio(nextGen());lastSource.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // 2) Atomic rewrite during followTurn() after marker & first answer + tool were spoken:
        //    must NOT double-speak first answer, must speak ONLY the new answer after rewrite, and stay in Converse!
        step=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(step===0)return {provider:'claude',binding_id:bindingId,after:'f3:100:0:0',events:[]};
            return {
              provider:'claude',binding_id:bindingId,after:'f4:900:0:0',
              events:[
                {id:'50:0:0',kind:'text',role:'user',text:'Old prompt',ts:'t0'},
                {id:'150:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'250:0:0',kind:'text',role:'assistant',text:'Let me check.',ts:'t2'},
                {id:'350:0:0',kind:'tool',role:'assistant',text:'Read',ts:'t3',step:{id:'s'.repeat(32),phase:'call'}},
                {id:'450:0:0',kind:'tool_result',role:'user',text:'Tool result',ts:'t4',step:{id:'s'.repeat(32),phase:'result'}},
                {id:'550:0:0',kind:'text',role:'assistant',text:'Follow-up answer after rewrite.',ts:'t5'}
              ]
            };
          }
          if(after==='f3:100:0:0'){
            step=1;
            return {
              provider:'claude',binding_id:bindingId,after:'f3:400:0:0',
              events:[
                {id:'120:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'220:0:0',kind:'text',role:'assistant',text:'Let me check.',ts:'t2'},
                {id:'320:0:0',kind:'tool',role:'assistant',text:'Read',ts:'t3',step:{id:'s'.repeat(32),phase:'call'}}
              ]
            };
          }
          if(after==='f3:400:0:0'){
            throw Object.assign(new Error('changed'),{code:'history_changed'});
          }
          return {provider:'claude',binding_id:bindingId,after,events:[]};
        };
        emit({generation:gen,text:'Follow rewrite'});
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Let me check.');
        await audio(nextGen());
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(get('voiceTalk')['aria-pressed'],'true');
        assert.equal(ws.sent.filter(s=>s.includes('Let me check.')).length,1);
        lastSource.onended();emit({tts:'end',generation:gen});nextGen();await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Follow-up answer after rewrite.');
        await audio(gen);lastSource.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        // 3) Retry bound (MAX_HISTORY_RESYNCS=3): 4th history_changed in one turn falls back safely to Dictation.
        let resyncCalls=0;
        readHandler=async(name,{after})=>{
          if(!after){
            resyncCalls++;
            return {
              provider:'claude',binding_id:bindingId,after:`b${resyncCalls}:100:0:0`,
              events:resyncCalls===1?[]:[{id:'10:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'20:0:0',kind:'tool',role:'assistant',text:'Read',ts:'t2'}]
            };
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Retry cap'});
        await new Promise(r=>setTimeout(r,1100));
        await tick();
        assert.equal(resyncCalls,4); // 1 initial + 3 bounded resyncs
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        nextGen(); // fallback -> barge_in

        // 4) Control: foreign binding_id falls back immediately.
        click('Talk');emit({tts:'ready',epoch:nextGen()});
        readHandler=async(name,{after})=>{
          if(!after){
            if(ws.sent.includes('tts:on')&&resyncCalls++===4)return {provider:'claude',binding_id:bindingId,after:'c1:100:0:0',events:[]};
            return {provider:'claude',binding_id:'b'.repeat(24),after:'c2:100:0:0',
              events:[{id:'10:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},{id:'20:0:0',kind:'text',role:'assistant',text:'Foreign',ts:'t2'}]};
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Foreign binding'});
        await tick();
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        assert.ok(!ws.sent.some(s=>s.includes('Foreign')));
        nextGen(); // fallback -> barge_in

        // 5) Control: missing marker after matched falls back immediately.
        click('Talk');emit({tts:'ready',epoch:nextGen()});
        let phase=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(phase===0)return {provider:'claude',binding_id:bindingId,after:'d1:100:0:0',events:[]};
            return {provider:'claude',binding_id:bindingId,after:'d2:200:0:0',
              events:[{id:'10:0:0',kind:'text',role:'assistant',text:'Truncated without marker.',ts:'t9'}]};
          }
          if(phase===0){
            phase=1;
            return {provider:'claude',binding_id:bindingId,after:'d1:200:0:0',
              events:[{id:'10:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},{id:'20:0:0',kind:'tool',role:'assistant',text:'Read',ts:'t2'}]};
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Missing marker'});
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        assert.ok(!ws.sent.some(s=>s.includes('Truncated without marker.')));
        nextGen(); // fallback -> barge_in

        // 6) Control: Codex history_changed still falls back immediately.
        currentProgram='codex';
        click('Talk');emit({tts:'ready',epoch:nextGen()});
        let codexCursorless=0;
        readHandler=async(name,{after})=>{
          if(!after){codexCursorless++;return {provider:'codex',after:'x1:100',events:[]};}
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Codex change'});
        await tick();
        assert.equal(codexCursorless,1);
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        nextGen(); // fallback -> barge_in

        // 7) Regression (P2 #1): head-shortening position reuse with new human user + new reply
        //    must clear/rebuild seenIds so newHuman stops the turn instead of speaking the new reply,
        //    and also clear pre-match seenIds across atomic rewrite.
        currentProgram='claude-code';
        click('Talk');emit({tts:'ready',epoch:nextGen()});
        let preStep=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(preStep===0)return {provider:'claude',binding_id:bindingId,after:'pm0:100:0:0',events:[]};
            return {
              provider:'claude',binding_id:bindingId,after:'pm1:400:0:0',
              events:[
                {id:'100:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'320:0:0',kind:'text',role:'assistant',text:'Pre-match reused offset reply.',ts:'t2'}
              ]
            };
          }
          if(after==='pm0:100:0:0'){
            preStep=1;
            return {
              provider:'claude',binding_id:bindingId,after:'pm0:350:0:0',
              events:[{id:'320:0:0',kind:'text',role:'assistant',text:'Unrelated pre-match noise',ts:'t0'}]
            };
          }
          if(after==='pm0:350:0:0')throw Object.assign(new Error('changed'),{code:'history_changed'});
          return {provider:'claude',binding_id:bindingId,after,events:[]};
        };
        emit({generation:gen,text:'Pre-match offset reuse'});
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:Pre-match reused offset reply.');
        await audio(nextGen());lastSource.onended();emit({tts:'end',generation:gen});nextGen();await tick();

        let p7=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(p7===0)return {provider:'claude',binding_id:bindingId,after:'r1:100:0:0',events:[]};
            return {
              provider:'claude',binding_id:bindingId,after:'r2:500:0:0',
              events:[
                // Head-shortening shifted earlier events down (-70 bytes); 320:0:0 is now a new human prompt!
                {id:'50:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'150:0:0',kind:'text',role:'assistant',text:'First reply already spoken.',ts:'t2'},
                {id:'250:0:0',kind:'tool',role:'assistant',text:'Read',ts:'t3',step:{id:'a'.repeat(32),phase:'call'}},
                {id:'320:0:0',kind:'text',role:'user',text:'Interrupting new human turn',ts:'t4'},
                {id:'400:0:0',kind:'text',role:'assistant',text:'Reply to interrupting turn MUST NOT speak!',ts:'t5'}
              ]
            };
          }
          if(after==='r1:100:0:0'){
            p7=1;
            return {
              provider:'claude',binding_id:bindingId,after:'r1:350:0:0',
              events:[
                {id:'120:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'220:0:0',kind:'text',role:'assistant',text:'First reply already spoken.',ts:'t2'},
                {id:'320:0:0',kind:'tool',role:'assistant',text:'Read',ts:'t3',step:{id:'a'.repeat(32),phase:'call'}}
              ]
            };
          }
          if(after==='r1:350:0:0'){
            p7=2;
            return {provider:'claude',binding_id:bindingId,after:'r1:400:0:0',events:[]};
          }
          if(after==='r1:400:0:0')throw Object.assign(new Error('changed'),{code:'history_changed'});
          return {provider:'claude',binding_id:bindingId,after,events:[]};
        };
        emit({generation:gen,text:'Offset reuse stop'});
        await tick();
        assert.equal(ws.sent.at(-1),'tts:say:Preston:First reply already spoken.');
        await audio(nextGen());
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(get('voiceTalk')['aria-pressed'],'true');
        assert.ok(!ws.sent.some(s=>s.includes('Reply to interrupting turn')));
        emit({tts:'end',generation:gen});nextGen();await tick();

        // 8) Regression (P2 #2): quoted/altered marker or duplicate prompt after matched falls back immediately.
        p7=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(p7===0)return {provider:'claude',binding_id:bindingId,after:'q1:100:0:0',events:[]};
            return {
              provider:'claude',binding_id:bindingId,after:'q2:300:0:0',
              events:[
                {id:'10:0:0',kind:'text',role:'user',text:`Quoted: ${sentText}`,ts:'t1'},
                {id:'20:0:0',kind:'text',role:'assistant',text:'Should never speak quoted.',ts:'t2'}
              ]
            };
          }
          if(p7===0){
            p7=1;
            return {
              provider:'claude',binding_id:bindingId,after:'q1:200:0:0',
              events:[{id:'10:0:0',kind:'text',role:'user',text:sentText,ts:'t1'}]
            };
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Quoted marker'});
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        assert.ok(!ws.sent.some(s=>s.includes('Should never speak quoted.')));
        nextGen(); // fallback -> barge_in

        click('Talk');emit({tts:'ready',epoch:nextGen()});
        let dupPhase=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(dupPhase===0)return {provider:'claude',binding_id:bindingId,after:'u1:100:0:0',events:[]};
            return {
              provider:'claude',binding_id:bindingId,after:'u2:400:0:0',
              events:[
                {id:'10:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},
                {id:'20:0:0',kind:'text',role:'user',text:sentText,ts:'t2'},
                {id:'30:0:0',kind:'text',role:'assistant',text:'Duplicate prompt reply must not speak.',ts:'t3'}
              ]
            };
          }
          if(dupPhase===0){
            dupPhase=1;
            return {
              provider:'claude',binding_id:bindingId,after:'u1:200:0:0',
              events:[{id:'10:0:0',kind:'text',role:'user',text:sentText,ts:'t1'}]
            };
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Duplicate marker'});
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        assert.ok(!ws.sent.some(s=>s.includes('Duplicate prompt reply')));
        nextGen(); // fallback -> barge_in

        // 9) Regression (P2 #2 + P3 #5): missing binding_id fails closed; MAX_TURN_LOG=200 overflow disables resync.
        click('Talk');emit({tts:'ready',epoch:nextGen()});
        let missingPhase=0;
        readHandler=async(name,{after})=>{
          if(!after){
            if(missingPhase===0)return {provider:'claude',after:'m1:100:0:0',events:[]};
            missingPhase=2;
            return {provider:'claude',binding_id:bindingId,after:'m2:200:0:0',events:[]};
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Missing initial binding'});
        await tick();
        assert.equal(missingPhase,0); // did not even call resync because initial state lacked valid binding_id
        assert.equal(get('voiceDict')['aria-pressed'],'true');
        nextGen(); // fallback -> barge_in

        click('Talk');emit({tts:'ready',epoch:nextGen()});
        let overPhase=0;
        const hugeEvents=Array.from({length:201},(_,i)=>({
          id:`${(i+1)*10}:0:0`,kind:'tool',role:'assistant',text:`Tool ${i}`,ts:`t${i+2}`,
          step:{id:String(i).padStart(32,'b'),phase:'call'}
        }));
        readHandler=async(name,{after})=>{
          if(!after){
            if(overPhase===0)return {provider:'claude',binding_id:bindingId,after:'o1:100:0:0',events:[]};
            overPhase=2;
            return {provider:'claude',binding_id:bindingId,after:'o2:999:0:0',events:[]};
          }
          if(overPhase===0){
            overPhase=1;
            return {
              provider:'claude',binding_id:bindingId,after:'o1:9000:0:0',
              events:[{id:'5:0:0',kind:'text',role:'user',text:sentText,ts:'t1'},...hugeEvents]
            };
          }
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        };
        emit({generation:gen,text:'Turn log overflow'});
        await new Promise(r=>setTimeout(r,350));
        await tick();
        assert.equal(overPhase,1); // resync disabled once turnLog hits >200
        assert.equal(get('voiceDict')['aria-pressed'],'true');

        click('Close');
      }catch(e){
        console.error(e);
        process.exit(1);
      }
    });
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def test_interruption_sensitivity_changes_only_the_monitor_threshold():
    script = """
    const assert=require('node:assert/strict');
    global.currentTime=0;
    global.sampleRate=16000;
    global.AudioWorkletProcessor=class {port={postMessage:m=>this.frames.push(m)};};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    for(const [sensitivity,threshold] of [['low',.045],['standard',.035],['high',.028],
                                          [undefined,.035],['invalid',.035]]){
      const node=new Capture();
      node.frames=[];
      function feed(count,rms){
        for(let i=0;i<count;i++){
          node.process([[new Float32Array(320).fill(rms)]]);
          global.currentTime+=.02;
        }
      }
      node.port.onmessage({data:{mode:'monitor',sensitivity}});
      feed(12,threshold-.0001);
      feed(5,threshold+.0001);
      feed(2,0);
      feed(4,threshold+.0001);
      assert.equal(node.frames.length,0);
      feed(1,threshold+.0001);
      assert.equal(node.frames.at(-1).detected,true);
      node.port.onmessage({data:{mode:'confirm',stoppedAt:currentTime}});
      feed(5,.05);
      feed(6,.023);
      assert.deepEqual(node.frames.at(-1).preRoll,[]);
    }
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def test_pending_detection_survives_same_clip_monitor():
    script = """
    const assert=require('node:assert/strict');
    global.currentTime=0;
    global.sampleRate=16000;
    const messages=[];
    global.AudioWorkletProcessor=class {port={postMessage:m=>messages.push(m)}};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    const node=new Capture();
    function feed(count){
      for(let i=0;i<count;i++){
        node.process([[new Float32Array(320).fill(.05)]]);
        global.currentTime+=.020;
      }
    }
    const monitor={mode:'monitor',generation:1,clip:1};
    node.port.onmessage({data:monitor});
    feed(12);
    assert.ok(messages.at(-1).detected);
    node.port.onmessage({data:{...monitor,sensitivity:'high'}});
    node.port.onmessage({data:{mode:'confirm',generation:2,stoppedAt:currentTime}});
    feed(200);
    assert.equal(node.mode,'listen');
    assert.equal(node.ring.length,0);
    assert.equal(messages.filter(m=>m.preRoll?.length).length,1);
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


def _setup_worker_fixture(tmp_path, monkeypatch, profile):
    root = tmp_path / "cache"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    body = b"model-bytes"
    monkeypatch.setitem(voice_profiles.MANIFEST, profile, ("fixture", "rev1", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(body))
    target = voice_profiles.install(profile)
    env_dir = voice_setup.environment(root, profile)
    site = make_environment(env_dir) if profile == "CPU-Light" else None
    if site is None:
        env_dir.mkdir(mode=0o700, parents=True)
        site = env_dir / "lib" / ("python" + voice_setup.VERSION) / "site-packages"
        site.mkdir(mode=0o700, parents=True)
    subdep = site / "subdep"
    subdep.mkdir(mode=0o700)
    lib = subdep / "helper.so"
    lib.write_bytes(b"v1")
    lib.chmod(0o600)
    return root, target, env_dir, lib


def _mock_recognizer_modules(monkeypatch, profile, events):
    import types
    numpy_mod = types.ModuleType("numpy")
    numpy_mod.float32 = float
    numpy_mod.frombuffer = lambda b, dtype=None: types.SimpleNamespace(astype=lambda _: b)
    monkeypatch.setitem(sys.modules, "numpy", numpy_mod)
    if profile == "MLX":
        holder = types.SimpleNamespace(model=None, model_path=None)

        def get_model(path, dtype):
            events.append(("load", path))
            holder.model = types.SimpleNamespace(parameters=lambda: {})

        holder.get_model = get_model
        mlx_core = types.SimpleNamespace(
            float16="fp16", eval=lambda _: None,
            clear_cache=lambda: events.append(("clear_cache", None)))
        mlx_pkg = types.ModuleType("mlx")
        mlx_pkg.core = mlx_core
        mlx_transcribe = types.ModuleType("mlx_whisper.transcribe")
        mlx_transcribe.ModelHolder = holder
        mlx_whisper = types.ModuleType("mlx_whisper")
        mlx_whisper.transcribe = lambda samples, path_or_hf_repo, **kw: {
            "segments": [{"text": "ok", "no_speech_prob": 0.0}], "language": "en"}
        monkeypatch.setitem(sys.modules, "mlx", mlx_pkg)
        monkeypatch.setitem(sys.modules, "mlx.core", mlx_core)
        monkeypatch.setitem(sys.modules, "mlx_whisper", mlx_whisper)
        monkeypatch.setitem(sys.modules, "mlx_whisper.transcribe", mlx_transcribe)
    else:
        class FakeModel:
            def __init__(self, path, device, compute_type, local_files_only):
                events.append(("load", device, compute_type))

            def transcribe(self, samples, **kw):
                return [types.SimpleNamespace(text="ok", no_speech_prob=0.0)], types.SimpleNamespace(language="ja", language_probability=1.0)

        fw = types.ModuleType("faster_whisper")
        fw.WhisperModel = FakeModel
        monkeypatch.setitem(sys.modules, "faster_whisper", fw)


@pytest.mark.parametrize("tamper", ["model", "transitive_venv"])
def test_worker_standby_detects_tamper_before_load(tmp_path, monkeypatch, capsys, tamper):
    profile = "MLX"
    _, target, _, lib = _setup_worker_fixture(tmp_path, monkeypatch, profile)
    events = []
    _mock_recognizer_modules(monkeypatch, profile, events)

    class MutatingStdin:
        def __init__(self):
            self.step = 0

        def readline(self):
            self.step += 1
            if self.step == 1:
                if tamper == "model":
                    (target / "data").write_bytes(b"tampered-bytes")
                else:
                    lib.write_bytes(b"tampered-so")
                return b"warm\n"
            return b""

    monkeypatch.setattr(sys, "stdin", type("S", (), {"buffer": MutatingStdin()})())
    voice_profiles.worker(profile)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines == [{"ready": profile, "standby": True}, {"stale": profile}]
    assert events == []


def test_base_interpreter_compared_by_content_not_owner(tmp_path, monkeypatch):
    profile = "CPU-Light"
    folder = voice_setup.environment(tmp_path, profile)
    make_environment(folder)
    real_lstat = Path.lstat

    def foreign_base_stat(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        if path == voice_setup.BASE:
            # Simulate a root-owned system interpreter (e.g. /usr/bin/python).
            return type("FakeStat", (), {k: (0 if k == "st_uid" else getattr(info, k)) for k in (
                "st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid",
                "st_size", "st_atime", "st_mtime", "st_ctime", "st_ctime_ns", "st_mtime_ns")})()
        return info

    monkeypatch.setattr(Path, "lstat", foreign_base_stat)
    assert voice_setup.installed(folder, profile)


@pytest.mark.parametrize("profile", ["MLX", "CUDA", "CPU-Light"])
def test_worker_standby_warm_unload_all_profiles(tmp_path, monkeypatch, capsys, profile):
    _setup_worker_fixture(tmp_path, monkeypatch, profile)
    events = []
    _mock_recognizer_modules(monkeypatch, profile, events)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"warm\nunload\nquit\n")))
    voice_profiles.worker(profile)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines == [
        {"ready": profile, "standby": True},
        {"warmed": profile},
        {"unloaded": profile},
    ]
    assert events[0][0] == "load"
    if profile == "MLX":
        assert ("clear_cache", None) in events
    elif profile == "CUDA":
        assert events[0][1:] == ("cuda", "int8_float16")
    else:
        assert events[0][1:] == ("cpu", "int8")


@pytest.mark.parametrize("profile", ["MLX", "CUDA", "CPU-Light"])
def test_worker_model_follows_each_session(tmp_path, monkeypatch, capsys, profile):
    _setup_worker_fixture(tmp_path, monkeypatch, profile)
    _mock_recognizer_modules(monkeypatch, profile, [])
    monkeypatch.setattr(voice_profiles, "kanaria_helper", lambda: (lambda pcm: "kanaria"))

    class Samples:
        astype = __truediv__ = lambda self, _: self
        any = lambda self: True

    monkeypatch.setattr(sys.modules["numpy"], "frombuffer", lambda *a, **kw: Samples(), raising=False)
    turn = b"0 2 ja 20\n\1\1"
    script = b"".join(command + turn + b"unload\n" for command in (
        b"warm whisper\n", b"warm\n", b"warm whisper\n", b"warm kanaria\n", b"warm\n")) + b"quit\n"
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(script)))
    voice_profiles.worker(profile)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [line["text"] for line in lines if "text" in line] == ["ok", "kanaria", "ok", "kanaria", "kanaria"]


def test_gateway_standby_reuse_race_cancel_idle_and_isolation(monkeypatch):
    async def run():
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        app.on_shutdown.append(gateway.close)
        children = []
        mode = {"behavior": "normal"}
        spawn = asyncio.create_subprocess_exec
        import voice_peer
        monkeypatch.setattr(voice_peer, "installed", lambda: {"profile": "MLX", "recognition": True, "speech": False})

        async def fixture(*args, **kwargs):
            prof = "CPU-Light" if "CPU-Light" in args else "MLX"
            behavior = mode["behavior"]
            script = f"""
import json, sys, time
prof = {prof!r}
behavior = {behavior!r}
print(json.dumps(dict(details=dict(profile=prof))), flush=True)
if behavior == "slow_warm":
    print(json.dumps(dict(progress="Checking voice setup")), flush=True)
    time.sleep(0.25)
    print(json.dumps(dict(loading=prof)), flush=True)
    time.sleep(0.05)
elif behavior == "hang_warm":
    print(json.dumps(dict(progress="Checking voice setup")), flush=True)
    time.sleep(10)
print(json.dumps(dict(ready=prof, standby=True)), flush=True)
for line in sys.stdin.buffer:
    if line.startswith(b"warm"):
        if behavior == "stale":
            print(json.dumps(dict(stale=prof)), flush=True)
            break
        sys.stderr.write("WARM\\n"); sys.stderr.flush()
        print(json.dumps(dict(warmed=prof)), flush=True)
    elif line == b"unload\\n":
        if behavior == "hang_unload":
            time.sleep(10)
        sys.stderr.write("UNLOAD\\n"); sys.stderr.flush()
        print(json.dumps(dict(unloaded=prof)), flush=True)
    elif line == b"quit\\n":
        break
"""
            child = await spawn(sys.executable, "-u", "-c", script,
                                stderr=asyncio.subprocess.PIPE, **kwargs)
            children.append(child)
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        async with TestClient(TestServer(app)) as client:
            headers = {"Origin": str(client.make_url("/")).rstrip("/")}

            async def open_ws(query=""):
                ticket = await (await client.post("/voice/session", headers=headers)).json()
                ws = await client.ws_connect("/voice/ws" + query, headers=headers)
                await ws.send_str(ticket["ticket"])
                return ws

            async def wait_standby():
                for _ in range(100):
                    if gateway._standby is not None:
                        return
                    await asyncio.sleep(0.01)
                raise AssertionError("standby did not park")

            # Launch race: session arriving during warm() receives progress/loading and shares the single worker.
            mode["behavior"] = "slow_warm"
            gateway.schedule_warm()
            await asyncio.sleep(0.04)
            ws1 = await open_ws()
            seen = []
            while True:
                ev = await ws1.receive_json()
                seen.append(next(iter(ev)))
                if "ready" in ev:
                    assert ev == {"ready": "MLX"}
                    break
            assert "progress" in seen and "loading" in seen
            assert len(children) == 1
            mode["behavior"] = "normal"
            await ws1.close()
            await wait_standby()
            assert children[0].returncode is None

            # Second session reuses standby with zero extra spawn.
            ws2 = await open_ws()
            assert "details" in await ws2.receive_json()
            assert await ws2.receive_json() == {"ready": "MLX"}
            assert len(children) == 1
            await ws2.close()
            await wait_standby()

            # Client disconnecting while waiting for warm releases busy immediately; warm finishes into standby.
            gateway._standby = None
            await _kill_if_alive(children[0])
            mode["behavior"] = "slow_warm"
            gateway.schedule_warm()
            await asyncio.sleep(0.04)
            ws_drop = await open_ws()
            ev_drop = await ws_drop.receive_json()
            assert "details" in ev_drop or "progress" in ev_drop
            await ws_drop.close()
            for _ in range(50):
                if not gateway.busy:
                    break
                await asyncio.sleep(0.01)
            assert not gateway.busy
            await wait_standby()
            drop_standby = gateway._standby[0]
            mode["behavior"] = "normal"

            # Actual idle timeout sends the 30-min message, unloads, and returns to standby.
            monkeypatch.setattr(voice_gateway, "IDLE_SECONDS", 0.2)
            ws_idle = await open_ws()
            assert "details" in await ws_idle.receive_json()
            assert await ws_idle.receive_json() == {"ready": "MLX"}
            err = await asyncio.wait_for(ws_idle.receive_json(), 2)
            assert err == {"error": "Voice closed after thirty minutes of inactivity."}
            await ws_idle.close()
            await wait_standby()
            monkeypatch.setattr(voice_gateway, "IDLE_SECONDS", 1800)

            # Whisper shares the standby. Each session states its model, so Auto never inherits it.
            for query, command in (("?model=whisper&language=ja", b"warm whisper\n"), ("", b"warm\n")):
                shared, spawned = gateway._standby[0], len(children)
                writes, write = [], shared.stdin.write
                monkeypatch.setattr(shared.stdin, "write", lambda data: (writes.append(data), write(data))[1])
                ws_shared = await open_ws(query)
                assert "details" in await ws_shared.receive_json()
                assert await ws_shared.receive_json() == {"ready": "MLX"}
                await ws_shared.close()
                await wait_standby()
                monkeypatch.setattr(shared.stdin, "write", write)
                assert writes == [command, b"unload\n"]
                assert gateway._standby[0] is shared and len(children) == spawned

            # Without a standby, a worker launched for Whisper is replaced by a general one.
            gateway._standby = None
            await _kill_if_alive(shared)
            gateway._warm_task = None
            ws_whisper = await open_ws("?model=whisper")
            assert "details" in await ws_whisper.receive_json()
            assert await ws_whisper.receive_json() == {"ready": "MLX"}
            whisper_proc = children[-1]
            await ws_whisper.close()
            await asyncio.wait_for(whisper_proc.wait(), 2)
            await wait_standby()
            drop_standby = gateway._standby[0]
            assert drop_standby is not whisper_proc

            # Explicit CPU-Light and Kanaria leave standby untouched, track active, and kill on close.
            ws_cpu = await open_ws("?profile=CPU-Light")
            assert "details" in await ws_cpu.receive_json()
            assert await ws_cpu.receive_json() == {"ready": "CPU-Light"}
            cpu_proc = children[-1]
            assert cpu_proc in gateway._active
            await ws_cpu.close()
            await asyncio.wait_for(cpu_proc.wait(), 2)

            ws_kanaria = await open_ws("?model=kanaria")
            assert "details" in await ws_kanaria.receive_json()
            assert await ws_kanaria.receive_json() == {"ready": "MLX"}
            kanaria_proc = children[-1]
            assert kanaria_proc in gateway._active and kanaria_proc is not drop_standby
            await ws_kanaria.close()
            await asyncio.wait_for(kanaria_proc.wait(), 2)

            # Stale cache on warm emits error, kills worker, does not recycle.
            mode["behavior"] = "stale"
            gateway._standby = None
            await _kill_if_alive(drop_standby)
            gateway._warm_task = None
            ws_stale = await open_ws()
            assert "details" in await ws_stale.receive_json()
            assert await ws_stale.receive_json() == {"ready": "MLX"}
            stale_child = children[-1]
            assert "cache changed" in (await ws_stale.receive_json())["error"]
            await ws_stale.close()
            await asyncio.wait_for(stale_child.wait(), 2)
            assert gateway._standby is None

            # Deadline-boundary press: warm() times out cleanly, kills hung process, fallback launches once.
            mode["behavior"] = "hang_warm"
            monkeypatch.setattr(voice_gateway, "WARM_TIMEOUT_SECONDS", 1)
            gateway.schedule_warm()
            # A busy computer can take longer than a fixed sleep to start the worker.
            while gateway._warm_progress is None:
                assert not gateway._warm_task.done()
                await asyncio.sleep(0.01)
            ws_edge = await open_ws()
            assert "details" in await ws_edge.receive_json()
            assert "progress" in await ws_edge.receive_json()
            hung_warm_proc = children[-1]
            mode["behavior"] = "normal"
            await asyncio.wait_for(hung_warm_proc.wait(), 2)
            # Fallback launch delivers details + ready without leaving duplicate warm child alive.
            while True:
                ev = await asyncio.wait_for(ws_edge.receive_json(), 2)
                if "ready" in ev:
                    assert ev == {"ready": "MLX"}
                    break
            fallback_proc = children[-1]
            assert fallback_proc is not hung_warm_proc
            await ws_edge.close()
            await wait_standby()
            monkeypatch.setattr(voice_gateway, "WARM_TIMEOUT_SECONDS", 120)

            # Slow unload (> UNLOAD_SECONDS) kills worker instead of hanging or recycling.
            gateway._standby = None
            await _kill_if_alive(fallback_proc)
            gateway._warm_task = None
            mode["behavior"] = "hang_unload"
            monkeypatch.setattr(voice_gateway, "UNLOAD_SECONDS", 0.2)
            ws_hang = await open_ws()
            assert "details" in await ws_hang.receive_json()
            assert await ws_hang.receive_json() == {"ready": "MLX"}
            hung_proc = children[-1]
            await ws_hang.close()
            await asyncio.wait_for(hung_proc.wait(), 2)
            assert not gateway._active

            # Cancelling a borrowed model!=auto session via gateway.close() kills its active child cleanly.
            mode["behavior"] = "normal"
            monkeypatch.setattr(voice_gateway, "UNLOAD_SECONDS", 2)
            ws_cancel = await open_ws("?model=kanaria")
            assert "details" in await ws_cancel.receive_json()
            assert await ws_cancel.receive_json() == {"ready": "MLX"}
            assert len(gateway._active) == 1
            cancel_proc = next(iter(gateway._active))
            await gateway.close()
            await asyncio.wait_for(cancel_proc.wait(), 2)
            await ws_cancel.close()
            assert not gateway._active and gateway._standby is None

        # Shutdown cancels any re-warm and kills all children.
        for child in children:
            await asyncio.wait_for(child.wait(), 2)
        stderr = (await children[0].stderr.read()).decode().splitlines()
        assert stderr == ["WARM", "UNLOAD", "WARM", "UNLOAD"]

    async def _kill_if_alive(proc):
        await voice_gateway._kill_process(proc)

    asyncio.run(asyncio.wait_for(run(), timeout=12))


def test_gateway_press_during_uninstalled_check(monkeypatch):
    async def run():
        import threading
        import voice_peer

        entered = threading.Event()
        release = threading.Event()

        def slow_uninstalled():
            entered.set()
            release.wait(2)
            return {"profile": "MLX", "recognition": False, "speech": False}

        monkeypatch.setattr(voice_peer, "installed", slow_uninstalled)
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        app.on_shutdown.append(gateway.close)
        spawn = asyncio.create_subprocess_exec
        children = []

        async def fixture(*args, **kwargs):
            script = 'import json; print(json.dumps({"install": "2.5 GB"}), flush=True)'
            child = await spawn(sys.executable, "-u", "-c", script, **kwargs)
            children.append(child)
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        async with TestClient(TestServer(app)) as client:
            headers = {"Origin": str(client.make_url("/")).rstrip("/")}
            gateway.schedule_warm()
            assert await asyncio.to_thread(entered.wait, 2)
            ticket = await (await client.post("/voice/session", headers=headers)).json()
            ws = await client.ws_connect("/voice/ws", headers=headers)
            await ws.send_str(ticket["ticket"])
            # Progress arrives immediately even before installed() finishes.
            assert await asyncio.wait_for(ws.receive_json(), 1) == {"progress": "Checking voice setup"}
            release.set()
            # Early return from installed() still notifies waiter so install prompt launches.
            assert await asyncio.wait_for(ws.receive_json(), 2) == {"install": "2.5 GB"}
            await ws.close()
        for child in children:
            await asyncio.wait_for(child.wait(), 2)

    asyncio.run(asyncio.wait_for(run(), timeout=8))


@pytest.mark.parametrize("state", ["prompt", "declined", "installed", "english", "cuda", "no_standby"])
def test_cpu_light_ja_kanaria_prompt_bypasses_standby(tmp_path, monkeypatch, state):
    async def run():
        import voice_peer

        root = tmp_path / "voice"
        root.mkdir(mode=0o700)
        monkeypatch.setattr(voice_profiles, "ROOT", root)
        profile = "CUDA" if state == "cuda" else "CPU-Light"
        detect_calls = []
        monkeypatch.setattr(voice_profiles, "detect",
                            lambda: (detect_calls.append(1) or profile))
        monkeypatch.setattr(voice_peer, "installed",
                            lambda: {"profile": profile, "recognition": True, "speech": False})
        if state == "declined":
            (root / ".kanaria-declined").touch()
        elif state == "installed":
            k_model = root / voice_profiles.KANARIA
            k_model.mkdir(mode=0o700)
            (k_model / ".revision").write_text("rev")
            k_env = voice_setup.environment(root, voice_profiles.KANARIA)
            k_env.mkdir(mode=0o700)
            (k_env / ".packages").write_bytes(b"ok")

        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        app.on_shutdown.append(gateway.close)
        spawn = asyncio.create_subprocess_exec
        children = []
        cmds = []

        async def fixture(*cmd, **kwargs):
            cmds.append(cmd)
            if "--remote" in cmd:
                script = f"""
import json, sys
print(json.dumps({{"details": {{"profile": {profile!r}}}}}), flush=True)
print(json.dumps({{"ready": {profile!r}, "standby": True}}), flush=True)
for line in sys.stdin.buffer:
    if line == b"warm\\n":
        print(json.dumps({{"warmed": {profile!r}}}), flush=True)
    elif line == b"unload\\n":
        print(json.dumps({{"unloaded": {profile!r}}}), flush=True)
    elif line == b"quit\\n":
        break
"""
            else:
                script = 'import json; print(json.dumps({"install": "350 MB", "optional": True}), flush=True)'
            child = await spawn(sys.executable, "-u", "-c", script, **kwargs)
            children.append(child)
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        async with TestClient(TestServer(app)) as client:
            headers = {"Origin": str(client.make_url("/")).rstrip("/")}
            standby_pid = None
            if state != "no_standby":
                await gateway.warm()
                assert len(children) == 1 and gateway._standby is not None
                standby_pid = gateway._standby[0].pid
            detect_calls.clear()

            lang = "en" if state == "english" else "ja"
            ticket = await (await client.post("/voice/session", headers=headers)).json()
            ws = await client.ws_connect(f"/voice/ws?language={lang}", headers=headers)
            await ws.send_str(ticket["ticket"])
            if state in ("prompt", "cuda", "no_standby"):
                ev = await asyncio.wait_for(ws.receive_json(), 2)
                assert ev == {"install": "350 MB", "optional": True}
                assert "--remote" not in cmds[-1] and "--language" in cmds[-1] and "ja" in cmds[-1]
                if standby_pid is not None:
                    assert len(children) == 2
                    assert gateway._standby is not None and gateway._standby[0].pid == standby_pid
                await ws.close()
                await asyncio.wait_for(children[-1].wait(), 2)
            else:
                assert "details" in await ws.receive_json()
                assert await ws.receive_json() == {"ready": profile}
                assert len(children) == 1
                await ws.close()
                for _ in range(100):
                    if gateway._standby is not None:
                        break
                    await asyncio.sleep(0.01)
                assert gateway._standby is not None and gateway._standby[0].pid == standby_pid
            assert detect_calls == []
        for child in children:
            await asyncio.wait_for(child.wait(), 2)

    asyncio.run(asyncio.wait_for(run(), timeout=10))


def test_cpu_light_kanaria_switch_and_fallback(tmp_path, monkeypatch):
    import types

    root = tmp_path / "voice"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    details = voice_profiles.details("CPU-Light")
    ja = details["japanese"]
    repo, revision, files = voice_profiles.MANIFEST[voice_profiles.KANARIA]
    assert ja["repo"] == repo and ja["revision"] == revision
    assert ja["size"] == sum(item[0] for item in files.values())
    assert ja["model"] == "~/.cache/orrery/voice/Kanaria"
    assert "sherpa-onnx==2.0.4" in ja["packages"]
    assert "venv-Kanaria-" in ja["venv"]
    assert "sherpa-onnx==2.0.4" not in details["packages"]
    assert "sherpa-onnx==2.0.4" not in voice_setup.PACKAGES["CUDA"]
    for doc in ("docs/voice.md", "docs/en/voice.md"):
        text = (Path(__file__).resolve().parents[2] / doc).read_text()
        row = next(line for line in text.splitlines() if line.startswith("| Kanaria (JA) |"))
        for value in (repo, revision, ja["license"], f'{ja["size"]/1e9:.3f}', "sherpa-onnx==2.0.4"):
            assert value in row

    # Verify Kanaria downloads from onnx/v1_0/ inside approved provision and CPU-Light tolerates failure.
    seen_urls = []
    body = b"small"
    ja_body = b"kanaria"
    monkeypatch.setitem(voice_profiles.MANIFEST, "CPU-Light", ("fixture", "r1", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    monkeypatch.setitem(voice_profiles.MANIFEST, voice_profiles.KANARIA, ("fixture/kanaria", "r2", {
        "encoder.q8.onnx": (len(ja_body), hashlib.sha256(ja_body).hexdigest())}))

    def fetch(url, timeout=45):
        seen_urls.append(url)
        if "kanaria" in url:
            raise OSError("offline")
        return io.BytesIO(body)

    def build(folder, selected, progress):
        folder.mkdir(mode=0o700)
        (folder / ".packages").write_bytes(voice_setup.fingerprint(selected))
        (folder / ".packages").chmod(0o600)

    events = []
    monkeypatch.setattr(voice_profiles, "emit", lambda **kw: events.append(kw))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", fetch)
    monkeypatch.setattr(voice_setup, "build", build)
    monkeypatch.setattr(voice_setup, "static_check", lambda _, p: voice_setup.fingerprint(p))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    assert voice_profiles.provision("CPU-Light", True, language="ja")
    assert any(u.endswith("/onnx/v1_0/encoder.q8.onnx") for u in seen_urls)
    assert (root / "CPU-Light" / "data").read_bytes() == body
    assert not (root / voice_profiles.KANARIA).exists()
    assert any("using Whisper" in e.get("progress", "") for e in events)

    # InstallTimeout must not be swallowed during optional Kanaria install.
    def timeout_fetch(url, timeout=45):
        if "kanaria" in url:
            raise voice_profiles.InstallTimeout("deadline")
        return io.BytesIO(body)

    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen", timeout_fetch)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    with pytest.raises(voice_profiles.InstallTimeout):
        voice_profiles.provision("CPU-Light", True, language="ja")

    # Tampered Kanaria venv must not block Whisper startup or overwrite the venv.
    ja_folder = voice_setup.environment(root, voice_profiles.KANARIA)
    ja_folder.chmod(0o755)
    events.clear()
    called_build = []
    monkeypatch.setattr(voice_setup, "build", lambda *a: called_build.append(a))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen",
                        lambda *a, **kw: pytest.fail("unexpected download"))
    assert voice_profiles.provision("CPU-Light", True, language="ja")
    assert called_build == []
    assert any("using Whisper" in e.get("progress", "") for e in events)

    # Explicit CLI `install --model kanaria` must fail (re-raise) on invalid venv or bad hash.
    with pytest.raises(voice_setup.UnsafeEnvironment):
        voice_profiles.main(["install", "--profile", "CPU-Light", "--model", "kanaria"])
    ja_folder.chmod(0o700)
    bad_ja = root / voice_profiles.KANARIA
    bad_ja.mkdir(mode=0o700)
    (bad_ja / "encoder.q8.onnx").write_bytes(b"corrupt")
    (bad_ja / "encoder.q8.onnx").chmod(0o600)
    (bad_ja / ".revision").write_text("r2")
    (bad_ja / ".revision").chmod(0o600)
    with pytest.raises(voice_profiles.UnsafeCache):
        voice_profiles.main(["install", "--profile", "CPU-Light", "--model", "kanaria"])
    import shutil
    shutil.rmtree(bad_ja)

    # Worker/helper must NEVER call urlopen when Kanaria is missing.
    class FakeArray:
        def __init__(self, data):
            self.data = data

        def astype(self, dtype):
            return self

        def __truediv__(self, value):
            return self

        def any(self):
            return any(self.data)

    monkeypatch.setitem(sys.modules, "numpy", types.SimpleNamespace(
        frombuffer=lambda buf, dtype=None: FakeArray(buf), float32=float))
    calls = []
    fake_seg = types.SimpleNamespace(text="whisper", no_speech_prob=0.0)

    class FakeWhisper:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, samples, **kwargs):
            calls.append(("whisper", kwargs.get("language")))
            return [fake_seg], types.SimpleNamespace(language="ja", language_probability=1.0)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper))
    transcribe_missing = voice_profiles.recognizer("CPU-Light", "auto")
    pcm = (b"\x01\x10" * 1600)
    assert transcribe_missing(pcm, "ja", 20) == "whisper"
    assert calls == [("whisper", "ja")]

    # Switching JA <-> EN/Auto mid-session applies on the next utterance.
    calls.clear()
    monkeypatch.setattr(voice_profiles, "kanaria_helper",
                        lambda: (lambda p: (calls.append(("kanaria-helper", "ja")) or "kanaria")))
    transcribe = voice_profiles.recognizer("CPU-Light")
    silence = bytes(3200)
    assert transcribe(pcm, "ja", 20) == "kanaria"
    assert transcribe(pcm, "en", 20) == "whisper"
    assert transcribe(pcm, "auto", 20) == "whisper"
    assert transcribe(pcm, "ja", 20) == "kanaria"
    assert transcribe(silence, "ja", 20) == ""
    assert calls == [("kanaria-helper", "ja"), ("whisper", "en"), ("whisper", None), ("kanaria-helper", "ja")]

    # Failing/corrupt Kanaria falls back to faster-whisper small.
    calls.clear()

    def broken():
        raise voice_profiles.UnsafeCache("bad hash")

    monkeypatch.setattr(voice_profiles, "kanaria_helper", broken)
    transcribe_fb = voice_profiles.recognizer("CPU-Light")
    assert transcribe_fb(pcm, "ja", 20) == "whisper"
    assert transcribe_fb(pcm, "ja", 20) == "whisper"
    assert calls == [("whisper", "ja"), ("whisper", "ja")]

    # Runtime failure during Kanaria inference also falls back cleanly.
    calls.clear()

    def failing_run(data):
        raise RuntimeError("boom")

    monkeypatch.setattr(voice_profiles, "kanaria_helper", lambda: failing_run)
    transcribe_rt = voice_profiles.recognizer("CPU-Light")
    assert transcribe_rt(pcm, "ja", 20) == "whisper"
    assert transcribe_rt(pcm, "ja", 20) == "whisper"
    assert calls == [("whisper", "ja"), ("whisper", "ja")]


@pytest.mark.parametrize("profile", ["MLX", "CUDA", "CPU-Light"])
@pytest.mark.parametrize("choice", ["auto", "whisper", "kanaria"])
@pytest.mark.parametrize("language", ["ja", "en", "auto"])
def test_voice_model_matrix(tmp_path, monkeypatch, profile, choice, language):
    import types

    expected_kanaria = language == "ja" and choice != "whisper"
    assert voice_profiles.use_kanaria(profile, choice, language) is expected_kanaria

    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path / "voice")
    details = voice_profiles.details(profile, choice)
    if voice_profiles.use_kanaria(profile, choice, "ja"):
        assert details["japanese"]["repo"] == "Parakeet-Inc/kanaria"
        assert "sherpa-onnx==2.0.4" in details["japanese"]["packages"]
        assert "venv-Kanaria-" in details["japanese"]["venv"]
    else:
        assert "japanese" not in details

    class FakeArray:
        def __init__(self, data):
            self.data = data

        def astype(self, dtype):
            return self

        def __truediv__(self, value):
            return self

        def any(self):
            return any(self.data)

    monkeypatch.setitem(sys.modules, "numpy", types.SimpleNamespace(
        frombuffer=lambda buf, dtype=None: FakeArray(buf), float32=float))
    calls = []
    if profile == "MLX":
        monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(
            transcribe=lambda *a, **kw: (calls.append(("whisper", kw.get("language")))
                                         or {"segments": [{"text": "whisper", "no_speech_prob": 0.0}],
                                             "language": "ja"})))
    else:
        class FakeWhisper:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, samples, **kwargs):
                calls.append(("whisper", kwargs.get("language")))
                return [types.SimpleNamespace(text="whisper", no_speech_prob=0.0)], types.SimpleNamespace(language="ja", language_probability=1.0)

        monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeWhisper))

    monkeypatch.setattr(voice_profiles, "kanaria_helper",
                        lambda: (lambda p: (calls.append(("kanaria-helper", "ja")) or "kanaria")))
    transcribe = voice_profiles.recognizer(profile, choice)
    result = transcribe(b"\x01\x10" * 1600, language, 20)
    if expected_kanaria:
        assert result == "kanaria"
        assert calls == [("kanaria-helper", "ja")]
    else:
        assert result == "whisper"
        assert calls == [("whisper", None if language == "auto" else language)]


def test_kanaria_install_on_cuda_and_ui_selector(tmp_path, monkeypatch):
    root = tmp_path / "voice"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    body = b"cuda-model"
    ja_body = b"kanaria-model"
    monkeypatch.setitem(voice_profiles.MANIFEST, "CUDA", ("fixture/cuda", "r1", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    monkeypatch.setitem(voice_profiles.MANIFEST, voice_profiles.KANARIA, ("fixture/kanaria", "r2", {
        "encoder.q8.onnx": (len(ja_body), hashlib.sha256(ja_body).hexdigest())}))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen",
                        lambda url, timeout=45: io.BytesIO(ja_body if "kanaria" in url else body))
    built = []

    def build(folder, selected, progress):
        built.append(selected)
        folder.mkdir(mode=0o700)
        (folder / ".packages").write_bytes(voice_setup.fingerprint(selected))
        (folder / ".packages").chmod(0o600)

    monkeypatch.setattr(voice_setup, "build", build)
    monkeypatch.setattr(voice_setup, "static_check", lambda _, p: voice_setup.fingerprint(p))
    events = []
    monkeypatch.setattr(voice_profiles, "emit", lambda **kw: events.append(kw))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    assert voice_profiles.provision("CUDA", True, "kanaria")
    assert built == ["CUDA", voice_profiles.KANARIA]
    assert any(e.get("install") == "4 GB + 350 MB" for e in events)
    assert (root / voice_profiles.KANARIA / "encoder.q8.onnx").read_bytes() == ja_body
    # Second launch with both present does not prompt for install again.
    events.clear()
    built.clear()
    assert voice_profiles.provision("CUDA", True, "kanaria")
    assert built == [] and not any("install" in e for e in events)

    # Existing CPU-Light without Kanaria: JA/EN x accept/decline.
    cpu_root = tmp_path / "cpu_upgrade"
    cpu_root.mkdir(mode=0o700)
    monkeypatch.setattr(voice_profiles, "ROOT", cpu_root)
    small_body = b"small-existing"
    monkeypatch.setitem(voice_profiles.MANIFEST, "CPU-Light", ("fixture/small", "rs", {
        "data": (len(small_body), hashlib.sha256(small_body).hexdigest())}))
    small_dir = cpu_root / "CPU-Light"
    small_dir.mkdir(mode=0o700)
    (small_dir / "data").write_bytes(small_body)
    (small_dir / "data").chmod(0o600)
    (small_dir / ".revision").write_text("rs")
    (small_dir / ".revision").chmod(0o600)
    small_env = voice_setup.environment(cpu_root, "CPU-Light")
    small_env.mkdir(mode=0o700)
    (small_env / ".packages").write_bytes(voice_setup.fingerprint("CPU-Light"))
    (small_env / ".packages").chmod(0o600)

    # EN + Auto: never prompts for Kanaria install regardless of accept/decline.
    for reply in (b"install\n", b"skip\n"):
        events.clear()
        built.clear()
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(reply)))
        assert voice_profiles.provision("CPU-Light", True, "auto", language="en")
        assert built == [] and not any("install" in e for e in events)

    # JA + Auto + decline: continues with Whisper and writes declined marker (no repeat nag).
    events.clear()
    built.clear()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"skip\n")))
    assert voice_profiles.provision("CPU-Light", True, "auto", language="ja")
    assert built == []
    assert any(e.get("install") == "350 MB" and e.get("optional") is True for e in events)
    assert any("skipped" in e.get("progress", "") for e in events)
    assert (cpu_root / ".kanaria-declined").is_file()

    # Second JA + Auto launch does not nag again.
    events.clear()
    built.clear()
    assert voice_profiles.provision("CPU-Light", True, "auto", language="ja")
    assert built == [] and not any("install" in e for e in events)

    # Even when main venv needs upgrade (need_main=True), declined marker excludes Kanaria from estimate & build.
    import shutil
    shutil.rmtree(small_env)
    events.clear()
    built.clear()
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen",
                        lambda *a, **kw: pytest.fail("unexpected Kanaria download"))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    assert voice_profiles.provision("CPU-Light", True, "auto", language="ja")
    assert built == ["CPU-Light"]
    assert any(e.get("install") == "800 MB" for e in events)
    assert not any("350 MB" in str(e.get("install", "")) for e in events)

    # Failure to write .kanaria-declined must still continue with Whisper.
    (cpu_root / ".kanaria-declined").unlink()
    real_checked_file = voice_profiles.checked_file
    def fail_declined(path, *a, **kw):
        if Path(path).name == ".kanaria-declined":
            raise OSError("read-only")
        return real_checked_file(path, *a, **kw)
    monkeypatch.setattr(voice_profiles, "checked_file", fail_declined)
    events.clear()
    built.clear()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"skip\n")))
    assert voice_profiles.provision("CPU-Light", True, "auto", language="ja")
    assert built == []
    assert any("skipped" in e.get("progress", "") for e in events)
    monkeypatch.undo()
    monkeypatch.setattr(voice_profiles, "ROOT", cpu_root)
    monkeypatch.setattr(voice_setup, "build", build)
    monkeypatch.setattr(voice_setup, "static_check", lambda _, p: voice_setup.fingerprint(p))
    monkeypatch.setattr(voice_profiles, "emit", lambda **kw: events.append(kw))
    monkeypatch.setitem(voice_profiles.MANIFEST, "CPU-Light", ("fixture/small", "rs", {
        "data": (len(small_body), hashlib.sha256(small_body).hexdigest())}))
    monkeypatch.setitem(voice_profiles.MANIFEST, voice_profiles.KANARIA, ("fixture/kanaria", "r2", {
        "encoder.q8.onnx": (len(ja_body), hashlib.sha256(ja_body).hexdigest())}))

    # Explicit Kanaria selection prompts even after auto decline; accept installs & clears marker.
    (cpu_root / ".kanaria-declined").write_bytes(b"")
    (cpu_root / ".kanaria-declined").chmod(0o600)
    events.clear()
    built.clear()
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen",
                        lambda url, timeout=45: io.BytesIO(ja_body if "kanaria" in url else small_body))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"install\n")))
    assert voice_profiles.provision("CPU-Light", True, "kanaria", language="ja")
    assert built == [voice_profiles.KANARIA]
    assert any(e.get("install") == "350 MB" and e.get("optional") is True for e in events)
    assert not (cpu_root / ".kanaria-declined").exists()

    # Verify Settings UI disables model selector on remote peer, and optional install Cancel vs Escape.
    ui_script = """
    const assert=require('node:assert/strict');
    const fs=require('node:fs');
    const store={'oc-voice-model':'kanaria','oc-voice-machine':'peer-a'};
    const nodes={};
    const keyHandlers=[];
    const mk=id=>nodes[id]??={value:'',textContent:'',hidden:true,disabled:false,children:[],options:[],
      append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},
      add(x){this.children.push(x)},after(){},focus(){},setAttribute(){},removeAttribute(){},
      addEventListener(){},toggleAttribute(){},click(){this.onclick?.();},getContext:()=>({clearRect(){}})};
    global.window=global;
    global.addEventListener=(t,fn)=>{if(t==='keydown')keyHandlers.push(fn);};
    global.Option=function(text,value){this.text=text;this.value=value;};
    global.document={body:{},documentElement:{dataset:{}},getElementById:mk,addEventListener(){},
      createElement:()=>({append(){},setAttribute(){},classList:{add(){},remove(){},toggle(){}}}),createTextNode:t=>t};
    global.location={host:'fixture'};
    global.matchMedia=()=>({matches:false,addEventListener(){}});
    global.localStorage={getItem:k=>store[k]??null,setItem:(k,v)=>{store[k]=v;}};
    global.OrreryDemo={on:false,ready:Promise.resolve(),mask:x=>x};
    global.peerLatestSnapshot=null;
    global.showToast=()=>{};
    global.getComputedStyle=()=>({color:'white'});
    global.performance={now:()=>0};
    global.promptInput={};
    global.promptComposing=false;
    global.promptRecipients={names:[]};
    eval(fs.readFileSync('voice_ui.js','utf8'));
    assert.equal(mk('voiceModel').value,'kanaria');
    assert.equal(mk('voiceModel').disabled,true);
    assert.match(mk('voiceModelHelp').textContent,/This machine only/);
    mk('voiceMachine').value='';
    mk('voiceMachine').onchange();
    assert.equal(mk('voiceModel').disabled,false);
    assert.match(mk('voiceModelHelp').textContent,/Kanaria/);
    // Escape vs Skip & use Whisper on optional install prompt.
    (async()=>{
      const sockets=[];
      global.fetch=async()=>({ok:true,json:async()=>({ticket:'t'})});
      Object.defineProperty(global,'navigator',{configurable:true,value:{mediaDevices:{getUserMedia:async()=>({getAudioTracks:()=>[{getSettings:()=>({})}],getTracks:()=>[{stop(){}}]})}}});
      global.AudioContext=class{constructor(){this.sampleRate=16000;this.audioWorklet={addModule:async()=>{}};this.destination={};}async resume(){}async close(){}};
      global.AudioWorkletNode=class{constructor(){this.port={onmessage:null,postMessage(){}};}connect(){}disconnect(){}};
      global.WebSocket=class{constructor(url){this.url=url;this.sent=[];this.closed=false;sockets.push(this);queueMicrotask(()=>this.onopen?.());}send(m){this.sent.push(m);}close(){this.closed=true;}};
      // 1. Optional install -> click Skip & use Whisper sends skip_install and keeps socket open.
      mk('voiceStart').onclick();
      for(let i=0;i<20&&!sockets.length;i++)await new Promise(r=>setTimeout(r,5));
      assert.equal(sockets.length,1);
      const ws1=sockets[0];
      assert.match(ws1.url,/model=kanaria/);
      ws1.onmessage({data:JSON.stringify({install:'350 MB',optional:true})});
      assert.equal(mk('voiceCancel').textContent,'Skip & use Whisper');
      mk('voiceCancel').onclick();
      assert.ok(ws1.sent.includes('skip_install'));
      assert.equal(ws1.closed,false);
      assert.equal(mk('voiceCancel').textContent,'Cancel');
      // 2. Optional install -> press Escape closes socket WITHOUT skip_install.
      const ws1Count=ws1.sent.length;
      ws1.onmessage({data:JSON.stringify({install:'350 MB',optional:true})});
      assert.equal(mk('voiceCancel').textContent,'Skip & use Whisper');
      keyHandlers[keyHandlers.length-1]({key:'Escape',target:null,preventDefault(){},stopImmediatePropagation(){}});
      assert.equal(ws1.closed,true);
      assert.equal(ws1.sent.filter(x=>x==='skip_install').length,1);
      assert.equal(ws1.sent.length,ws1Count);
    })().catch(e=>{console.error(e);process.exit(1);});
    """
    subprocess.run(["node", "-e", ui_script], check=True, cwd=Path(__file__).resolve().parents[1])


@pytest.mark.parametrize("profile", ["MLX", "CUDA"])
@pytest.mark.parametrize("kanaria_state", ["installed", "missing", "declined"])
@pytest.mark.parametrize("language", ["ja", "en"])
def test_gpu_kanaria_default_ja_matrix(tmp_path, monkeypatch, profile, kanaria_state, language):
    root = tmp_path / "voice"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    main_body = b"whisper-weights"
    ja_body = b"kanaria-weights"
    monkeypatch.setitem(voice_profiles.MANIFEST, profile, ("fixture/main", "rm", {
        "data": (len(main_body), hashlib.sha256(main_body).hexdigest())}))
    monkeypatch.setitem(voice_profiles.MANIFEST, voice_profiles.KANARIA, ("fixture/kanaria", "rk", {
        "encoder.q8.onnx": (len(ja_body), hashlib.sha256(ja_body).hexdigest())}))
    main_dir = root / profile
    main_dir.mkdir(mode=0o700)
    (main_dir / "data").write_bytes(main_body)
    (main_dir / "data").chmod(0o600)
    (main_dir / ".revision").write_text("rm")
    (main_dir / ".revision").chmod(0o600)
    main_env = voice_setup.environment(root, profile)
    main_env.mkdir(mode=0o700)
    (main_env / ".packages").write_bytes(voice_setup.fingerprint(profile))
    (main_env / ".packages").chmod(0o600)

    if kanaria_state == "installed":
        ja_dir = root / voice_profiles.KANARIA
        ja_dir.mkdir(mode=0o700)
        (ja_dir / "encoder.q8.onnx").write_bytes(ja_body)
        (ja_dir / "encoder.q8.onnx").chmod(0o600)
        (ja_dir / ".revision").write_text("rk")
        (ja_dir / ".revision").chmod(0o600)
        ja_env = voice_setup.environment(root, voice_profiles.KANARIA)
        ja_env.mkdir(mode=0o700)
        (ja_env / ".packages").write_bytes(voice_setup.fingerprint(voice_profiles.KANARIA))
        (ja_env / ".packages").chmod(0o600)
    elif kanaria_state == "declined":
        (root / ".kanaria-declined").write_bytes(b"")
        (root / ".kanaria-declined").chmod(0o600)

    monkeypatch.setattr(voice_setup, "static_check", lambda _, p: voice_setup.fingerprint(p))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen",
                        lambda *a, **kw: pytest.fail("unexpected download"))
    events = []
    monkeypatch.setattr(voice_profiles, "emit", lambda **kw: events.append(kw))
    if language == "ja" and kanaria_state == "missing":
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"skip\n")))
        assert voice_profiles.provision(profile, True, "auto", language=language)
        assert any(e.get("install") == "350 MB" and e.get("optional") is True for e in events)
        assert (root / ".kanaria-declined").is_file()
    else:
        assert voice_profiles.provision(profile, True, "auto", language=language)
        assert not any("install" in e for e in events)


@pytest.mark.parametrize(
    "case,saved,query,remote,expected_initial",
    [
        ("saved_ja_no_query", {"oc-voice-language": "ja"}, "", False, "ja"),
        ("saved_en_no_query", {"oc-voice-language": "en"}, "", False, "en"),
        ("saved_ja_message_auto", {"oc-voice-language": "ja"}, "", False, "auto"),
        ("saved_ja_explicit_en", {"oc-voice-language": "ja"}, "?language=en", False, "en"),
        ("no_saved_no_query", {}, "", False, "auto"),
        ("invalid_saved_no_query", {"oc-voice-language": "unsupported"}, "", False, "auto"),
        ("saved_ja_remote_ignored", {"oc-voice-language": "ja"}, "", True, "auto"),
    ],
)
def test_saved_voice_language_default_and_standby(tmp_path, monkeypatch, case, saved, query, remote, expected_initial):
    async def run():
        import voice_peer

        root = tmp_path / "voice"
        root.mkdir(mode=0o700)
        monkeypatch.setattr(voice_profiles, "ROOT", root)
        # No Kanaria installed and not declined: mobile fallback to saved "ja" must still reuse standby.
        monkeypatch.setattr(voice_peer, "installed",
                            lambda: {"profile": "MLX", "recognition": True, "speech": False})
        gateway = voice_gateway.Gateway(
            orrery_backend.request_from_own_page,
            orrery_backend.BackendActivity().prepare_websocket,
            read_prefs=lambda: dict(saved),
        )
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        app.on_shutdown.append(gateway.close)
        spawn = asyncio.create_subprocess_exec
        children = []
        cmds = []

        async def fixture(*cmd, **kwargs):
            cmds.append(cmd)
            script = """
import json, sys
print(json.dumps({"details": {"profile": "MLX"}}), flush=True)
print(json.dumps({"ready": "MLX", "standby": True}), flush=True)
for line in sys.stdin.buffer:
    if line == b"warm\\n":
        print(json.dumps({"warmed": "MLX"}), flush=True)
    elif line == b"unload\\n":
        print(json.dumps({"unloaded": "MLX"}), flush=True)
    elif line == b"quit\\n":
        break
    else:
        gen, length, lang, voiced = line.decode("ascii").split()
        sys.stdin.buffer.read(int(length))
        print(json.dumps({"generation": int(gen), "text": lang}), flush=True)
"""
            child = await spawn(sys.executable, "-u", "-c", script, **kwargs)
            children.append(child)
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        async with TestClient(TestServer(app)) as client:
            origin = str(client.make_url("/")).rstrip("/")
            await gateway.warm()
            assert len(children) == 1 and gateway._standby is not None
            standby_pid = gateway._standby[0].pid

            if remote:
                headers = {"Origin": origin, "X-Orrery-Voice": "1"}
                ws = await client.ws_connect("/voice/ws", headers=headers, protocols=["orrery-voice-v1"])
            else:
                headers = {"Origin": origin}
                ticket = await (await client.post("/voice/session", headers=headers)).json()
                ws = await client.ws_connect(f"/voice/ws{query}", headers=headers)
                await ws.send_str(ticket["ticket"])

            if not remote:
                assert "details" in await ws.receive_json()
            assert await ws.receive_json() == {"ready": "MLX"}
            assert len(children) == 1 and gateway._standby is None

            if case == "saved_ja_message_auto":
                await ws.send_str("language:auto")
            for _ in range(3):
                await ws.send_bytes(b"\x01" + bytes(640))
            for _ in range(50):
                await ws.send_bytes(bytes(641))
            assert await asyncio.wait_for(ws.receive_json(), 5) == {"generation": 0, "text": expected_initial}

            if case == "saved_ja_no_query":
                await ws.send_str("language:en")
                for _ in range(3):
                    await ws.send_bytes(b"\x01" + bytes(640))
                for _ in range(50):
                    await ws.send_bytes(bytes(641))
                assert await asyncio.wait_for(ws.receive_json(), 5) == {"generation": 0, "text": "en"}

            await ws.close()
            for _ in range(100):
                if gateway._standby is not None:
                    break
                await asyncio.sleep(0.01)
            assert gateway._standby is not None and gateway._standby[0].pid == standby_pid
        for child in children:
            await asyncio.wait_for(child.wait(), 2)

    asyncio.run(asyncio.wait_for(run(), timeout=10))


def test_session_initializes_turns_language_from_argument(monkeypatch):
    async def run():
        spawn = asyncio.create_subprocess_exec

        async def fixture(*cmd, **kwargs):
            assert "--language" in cmd and "ja" in cmd
            script = """
import json, sys
print(json.dumps({"ready": "CPU-Light"}), flush=True)
for line in sys.stdin.buffer:
    gen, length, lang, voiced = line.decode("ascii").split()
    sys.stdin.buffer.read(int(length))
    print(json.dumps({"generation": int(gen), "text": lang}), flush=True)
"""
            return await spawn(sys.executable, "-u", "-c", script, **kwargs)

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fixture)
        app = web.Application()

        async def handler(request):
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            await voice_gateway.session(ws, allow_standby=False, language="ja")
            return ws

        app.router.add_get("/ws", handler)
        async with TestClient(TestServer(app)) as client:
            ws = await client.ws_connect("/ws")
            assert await ws.receive_json() == {"ready": "CPU-Light"}
            for _ in range(3):
                await ws.send_bytes(b"\x01" + bytes(640))
            for _ in range(50):
                await ws.send_bytes(bytes(641))
            assert await asyncio.wait_for(ws.receive_json(), 5) == {"generation": 0, "text": "ja"}
            await ws.close()

    asyncio.run(asyncio.wait_for(run(), timeout=10))


def test_voice_ui_prefs_changed_listener():
    script = """
    const assert=require('node:assert/strict');
    const source=require('node:fs').readFileSync('voice_ui.js','utf8');
    const start=source.indexOf("document.addEventListener?.('oc:prefs-changed'");
    const end=source.indexOf('languageButton.onclick',start);
    assert.ok(start>0&&end>start);
    let handler,selected;
    const store=new Map([['oc-voice-language','en']]);
    const document={addEventListener(type,fn){if(type==='oc:prefs-changed')handler=fn;}};
    const localStorage={getItem:k=>store.get(k)??null};
    new Function('document','localStorage','languageKey','language','selectLanguage',
      source.slice(start,end))(document,localStorage,'oc-voice-language','ja',v=>{selected=v;});
    handler({detail:{keys:['oc-voice-language']}});
    assert.equal(selected,'en');
    store.set('oc-voice-language','unsupported');
    handler({detail:{keys:['oc-voice-language']}});
    assert.equal(selected,'auto');
    """
    subprocess.run(["node", "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])


@pytest.fixture
def fake_mlx_recognizer(monkeypatch, tmp_path):
    from types import SimpleNamespace

    class FakeSamples:
        def astype(self, dtype):
            return self

        def __truediv__(self, value):
            return self

        def any(self):
            return True

    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path)
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(
        frombuffer=lambda *a, **kw: FakeSamples(), float32=float))
    monkeypatch.setitem(sys.modules, "mlx_whisper", SimpleNamespace(
        transcribe=lambda *a, **kw: {
            "segments": [{"text": "こんにちは", "no_speech_prob": 0.0}], "language": "ja"}))
    return tmp_path


def test_voice_capture_off_unless_private_dir(fake_mlx_recognizer):
    import stat

    transcribe = voice_profiles.recognizer("MLX", "whisper")
    pcm = b"\x01\x00" * 160
    cap = fake_mlx_recognizer / "capture"
    assert transcribe(pcm, "ja", 20) == "こんにちは"
    assert not cap.exists()

    cap.mkdir(mode=0o755)
    cap.chmod(0o755)
    assert transcribe(pcm, "ja", 20) == "こんにちは"
    assert stat.S_IMODE(cap.lstat().st_mode) == 0o755
    assert list(cap.iterdir()) == []

    cap.rmdir()
    real = fake_mlx_recognizer / "real"
    real.mkdir(mode=0o700)
    real.chmod(0o700)
    cap.symlink_to(real)
    assert transcribe(pcm, "ja", 20) == "こんにちは"
    assert list(real.iterdir()) == []


def test_voice_capture_saves_private_wav_json_and_prunes(fake_mlx_recognizer, monkeypatch):
    import os
    import stat
    import wave

    cap = fake_mlx_recognizer / "capture"
    cap.mkdir(mode=0o700)
    cap.chmod(0o700)
    keep_json = cap / "keep.json"
    keep_wav = cap / "keep.wav"
    keep_json.write_text("user", encoding="utf-8")
    keep_wav.write_bytes(b"user")

    old_umask = os.umask(0o022)
    try:
        transcribe = voice_profiles.recognizer("MLX", "whisper")
        pcm = b"\x01\x10" * 800
        assert transcribe(pcm, "ja", 20) == "こんにちは"
        captured_json = sorted(p for p in cap.glob("*.json") if p != keep_json)
        captured_wav = sorted(p for p in cap.glob("*.wav") if p != keep_wav)
        assert len(captured_json) == 1 and len(captured_wav) == 1
        assert stat.S_IMODE(captured_json[0].lstat().st_mode) == 0o600
        assert stat.S_IMODE(captured_wav[0].lstat().st_mode) == 0o600
        with wave.open(str(captured_wav[0]), "rb") as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
            assert wav.readframes(wav.getnframes()) == pcm
        meta = json.loads(captured_json[0].read_text(encoding="utf-8"))
        assert meta["profile"] == "MLX"
        assert meta["engine"] == "whisper"
        assert meta["model"] == voice_profiles.MANIFEST["MLX"][0]
        assert meta["host"] == voice_profiles.platform.node()
        assert meta["platform"] == f"{voice_profiles.platform.system()} {voice_profiles.platform.machine()}"
        assert meta["language"] == "ja"
        assert meta["requested_language"] == "ja"
        assert meta["voiced"] == 20
        assert meta["initial_prompt"] == voice_profiles.TECH_TERMS_JA
        assert meta["bytes"] == len(pcm)
        assert meta["duration_s"] == 0.05
        assert meta["text"] == "こんにちは"
        assert datetime.fromisoformat(meta["timestamp"]).tzinfo == timezone.utc

        transcribe(pcm, "auto", 20)
        auto_meta = json.loads(sorted(p for p in cap.glob("*.json") if p != keep_json)[-1].read_text(encoding="utf-8"))
        assert auto_meta["language"] is None
        assert auto_meta["requested_language"] == "auto"
        assert auto_meta["initial_prompt"] is None

        assert auto_meta["dropped"] == []
        assert auto_meta["segments"][0]["text"] == "こんにちは"

        # A faint sound is never decoded, but the recording and the reason remain.
        assert transcribe(tone(*[.025] * 20), "auto", 20) == ""
        faint_meta = json.loads(sorted(p for p in cap.glob("*.json") if p != keep_json)[-1].read_text(encoding="utf-8"))
        assert (faint_meta["text"], faint_meta["dropped"], faint_meta["segments"]) == ("", ["faint"], [])

        # A dropped turn keeps its discarded text and scores for diagnosis.
        assert transcribe(tone(*[.2] * 5), "ja", 3) == ""
        noise_meta = json.loads(sorted(p for p in cap.glob("*.json") if p != keep_json)[-1].read_text(encoding="utf-8"))
        assert noise_meta["text"] == ""
        assert noise_meta["dropped"] == ["too_fast"]
        assert noise_meta["segments"][0]["text"] == "こんにちは"

        monkeypatch.setattr(voice_profiles, "kanaria_helper", lambda: (lambda p: "カナリア"))
        assert voice_profiles.recognizer("MLX", "auto")(pcm, "ja", 20) == "カナリア"
        kanaria_meta = json.loads(sorted(p for p in cap.glob("*.json") if p != keep_json)[-1].read_text(encoding="utf-8"))
        assert kanaria_meta["engine"] == "kanaria"
        assert kanaria_meta["model"] == voice_profiles.MANIFEST[voice_profiles.KANARIA][0]
        assert kanaria_meta["initial_prompt"] is None

        # Noise reaches no model, but its recording and the reason remain.
        def unused(*_args, **_kwargs):
            raise AssertionError("noise must not be recognized")

        click = tone(0, .4, .1, .03, 0, 0, .3, .05, 0)
        room = tone(0, *[.03] * 6, .054, .03, 0)
        with monkeypatch.context() as patch:
            patch.setattr(voice_profiles, "kanaria_helper", lambda: unused)
            patch.setattr(sys.modules["mlx_whisper"], "transcribe", unused)
            for engine, sound, voiced, reason in (("kanaria", click, 5, "click"), ("whisper", click, 5, "click"),
                                                  ("kanaria", room, 9, "faint"), ("whisper", room, 9, "faint")):
                worker = voice_profiles.recognizer("MLX", engine)
                assert worker(sound, "ja", voiced) == ""
                newest = sorted(p for p in cap.glob("*.json") if p != keep_json)[-1]
                noise_meta = json.loads(newest.read_text(encoding="utf-8"))
                assert (noise_meta["engine"], noise_meta["text"], noise_meta["dropped"]) == (engine, "", [reason])
                assert newest.with_suffix(".wav").stat().st_size > len(sound)
                assert worker.capture == newest.stem

        for _ in range(voice_profiles.CAPTURE_LIMIT + 5):
            transcribe(b"\x03\x00" * 160, "en", 15)
        kept_json = sorted(p for p in cap.glob("*.json") if p != keep_json)
        kept_wav = sorted(p for p in cap.glob("*.wav") if p != keep_wav)
        assert len(kept_json) == voice_profiles.CAPTURE_LIMIT
        assert len(kept_wav) == voice_profiles.CAPTURE_LIMIT
        assert keep_json.read_text(encoding="utf-8") == "user"
        assert keep_wav.read_bytes() == b"user"
    finally:
        os.umask(old_umask)
