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
    global.AudioWorkletProcessor=class {};
    global.registerProcessor=(_,klass)=>global.Capture=klass;
    require('./voice_worklet.js');
    for(const rate of [44100,48000]){
      global.sampleRate=rate;
      const node=new Capture(), frames=[];
      node.port={postMessage:m=>frames.push(m)};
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
import sys,json
print(json.dumps(dict(ready="CPU-Light")))
for line in sys.stdin.buffer:
    generation,length=map(int,line.split())
    sys.stdin.buffer.read(length)
    print(json.dumps(dict(text="hello", generation=generation)))
""", **kwargs)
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
            await ws.send_str("barge_in")
            await ws.send_bytes(bytes([1]) + bytes(640))
            for _ in range(40):
                await ws.send_bytes(bytes(641))
            assert await ws.receive_json() == {"generation": 1, "text": "hello"}
            await ws.close()
            await children[0].wait()
            monkeypatch.setattr(voice_gateway, "IDLE_SECONDS", 0.25)
            await asyncio.sleep(0.05)
            ws = await connect(await issue())
            assert "ready" in await ws.receive_json()
            for _ in range(6):
                await ws.send_bytes(bytes(641))
                await asyncio.sleep(0.02)
            assert "error" in await ws.receive_json()
            await ws.close()
            await children[1].wait()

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
