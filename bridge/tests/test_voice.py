"""Isolated voice protocol tests. No model, microphone or agent required."""
import asyncio
import hashlib
import io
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
      node.port.onmessage({data:{generation:1,paused:true}});
      node.process([[echo]]);
      node.port.onmessage({data:{generation:2,paused:false}});
      node.process([[echo]]);
      assert.equal(frames.length,51);
      global.currentTime+=1;
      node.process([[new Float32Array(rate/50)]]);
      assert.equal(frames.at(-1).generation,2);
      assert.equal(frames.at(-1).level,0);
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
    generation,length=map(int,line.split())
    assert sys.stdin.buffer.read(length)==bytes(41*640)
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

            key = await issue()
            assert not children
            ws = await connect(key)
            assert "ready" in await ws.receive_json()
            replay = await connect(key)
            assert (await replay.receive()).type == WSMsgType.CLOSE
            second = await connect(await issue())
            assert "error" in await second.receive_json()
            await second.close()
            assert len(children) == 1
            await ws.send_bytes(bytes([1])*641)
            await ws.send_str("playback")
            await ws.send_bytes(bytes([1])*641)
            for _ in range(40):
                await ws.send_bytes(bytes(641))
            await ws.send_str("playback_end")
            await ws.send_bytes(bytes([0])+bytes([1])*640)
            await ws.send_str("barge_in")
            await ws.send_bytes(bytes([1]) + bytes(640))
            for _ in range(40):
                await ws.send_bytes(bytes(641))
            assert await ws.receive_json() == {"generation": 3, "text": "hello"}
            await ws.close()
            await children[0].wait()
            # A worker that never reads must not hold the exclusive slot.
            monkeypatch.setattr(voice_gateway, "DRAIN_SECONDS", 0.1)
            await asyncio.sleep(0.05)
            ws = await connect(await issue())
            assert "ready" in await ws.receive_json()
            for _ in range(1500):
                await ws.send_bytes(bytes([1])+bytes(640))
            await asyncio.wait_for(children[1].wait(), 2)
            await ws.close()
            monkeypatch.setattr(voice_gateway, "IDLE_SECONDS", 0.25)
            await asyncio.sleep(0.05)
            ws = await connect(await issue())
            assert "ready" in await ws.receive_json()
            for _ in range(6):
                await ws.send_bytes(bytes(641))
                await asyncio.sleep(0.02)
            assert "error" in await ws.receive_json()
            await ws.close()
            await children[2].wait()

    asyncio.run(asyncio.wait_for(run(), timeout=6))


def test_optional_dependencies_and_assets():
    root = Path(__file__).resolve().parents[1]
    for name in ("voice_ui.js", "voice_worklet.js"):
        assert orrery_backend.PUBLIC_FILES["/" + name] == name
        subprocess.run(["node", "--check", str(root / name)], check=True)
    # No site packages or device probe in this child.
    result = subprocess.run([sys.executable, "-S", "-c",
        "import voice_profiles as p; p.detect=lambda:'CPU-Light'; p.worker()"],
        cwd=root, capture_output=True, timeout=5, check=True)
    assert b"Missing speech dependencies" in result.stdout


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
@pytest.mark.parametrize("mode", ["install", "worker"])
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
        from types import SimpleNamespace
        monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace())
        monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=None))
        monkeypatch.setattr(voice_profiles, "detect", lambda: profile)
        voice_profiles.main(["worker"])
        assert "verification failed" in capsys.readouterr().out
    if entry in ("root", "lock", "target", "file"):
        assert external.exists() and path.is_symlink()


@pytest.mark.parametrize("stall", ["ticket", "socket", "connect", "consent"])
def test_inline_consent_and_startup_cleanup(stall):
    script = """
    const assert=require('node:assert/strict');
    const controls={};
    const get=id=>controls[id]??={focus(){},setAttribute(k,v){this[k]=v},toggleAttribute(){},getContext:()=>({clearRect(){}})};
    let deadline,stopped=false,closed=false,socketClosed=false;
    global.window=global;
    global.document={getElementById:get};
    global.location={host:'fixture'};
    global.addEventListener=()=>{};
    global.matchMedia=()=>({matches:false});
    global.getComputedStyle=()=>({color:'white'});
    global.setTimeout=callback=>{deadline=callback;return 1};
    global.showToast=()=>{};
    global.confirm=()=>false;
    const saved=new Map();
    global.localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
    const mode=process.argv[1];
    let ws,requests=0;
    global.OrreryDemo={ready:Promise.resolve(),mask:s=>s};
    global.OrreryConversationSource={Source:class{}};
    global.loadCockpitAsset=async()=>{};
    global.promptRecipients={names:[],hasRemote:()=>false};
    global.promptRecipientRevision=0;
    global.activeRemoteTab=()=>null;
    global.captureComposerTarget=()=>({session:'Fixture',incarnation:'bound'});
    global.currentAgentNamed=()=>({running:true,program:'codex'});
    global.sameSteerTarget=()=>true;
    global.AudioContext=class{
      audioWorklet={addModule:async()=>{}};
      createMediaStreamSource(){
        return {connect(){if(mode==='connect')throw Error('disconnected')}};
      }
      async resume(){}
      async close(){closed=true}
    };
    global.AudioWorkletNode=class{port={};connect(){}disconnect(){}};
    const track={stop(){stopped=true}};
    Object.defineProperty(global,'navigator',{value:{mediaDevices:{
      getUserMedia:async()=>{requests++;return {getTracks:()=>[track],getAudioTracks:()=>[track]}}
    }}});
    const ticket=process.argv[1]==='ticket';
    global.fetch=async()=>ticket?new Promise(()=>{}):{ok:true,json:async()=>({ticket:'sample'})};
    global.WebSocket=class{constructor(){ws=this}close(){socketClosed=true}};
    require('./voice_ui.js');
    const click=name=>get('voice'+name).onclick({stopPropagation(){}});
    click('Start');
    assert.equal(get('voiceConsent').hidden,false);
    click('Cancel');
    assert.ok(get('voiceDock').hidden&&!saved.size&&!requests);
    click('Start');
    click('Allow');
    assert.equal(saved.size,1);
    setImmediate(async()=>{
      assert.equal(requests,1);
      assert.equal(stopped,false);
      if(mode==='connect'||mode==='consent'){
        ws.onmessage({data:JSON.stringify({ready:'CPU-Light'})});
        if(mode==='consent'){
          assert.equal(get('voiceStatus').textContent,'Listening');
          click('Play');
          click('Cancel');
          assert.equal(get('voiceStatus').textContent,'Listening');
          assert.equal(get('voiceDock').hidden,false);
          click('Play');
          click('Allow');
          assert.equal(get('voicePlay')['aria-pressed'],'true');
          click('Play');
          assert.equal(get('voicePlay')['aria-pressed'],'false');
          click('Close');
          await click('Start');
          assert.equal(requests,2);
          assert.equal(get('voiceConsent').hidden,true);
          click('Close');
        }
      }else deadline();
      assert.ok(stopped&&closed&&get('voiceDock').hidden);
      assert.equal(socketClosed,!ticket);
    });
    """
    subprocess.run(["node", "-e", script, stall], check=True, cwd=Path(__file__).resolve().parents[1])
