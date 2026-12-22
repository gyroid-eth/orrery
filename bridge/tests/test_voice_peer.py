"""Two isolated cockpits with the dashboard's fixed voice upgrade contract."""
import asyncio
from pathlib import Path
import sys

from aiohttp import ClientSession, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend
import voice_gateway
import voice_peer


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("AGENTSTACK_HOME", raising=False)  # An agent's shell names the live install.
    monkeypatch.setattr(orrery_backend.SpawnCatalogCache, "refresh", lambda self: None)
    monkeypatch.setattr(orrery_backend, "DASHBOARD_URL", "http://127.0.0.1:1")
    return tmp_path


def cockpit():
    return TestServer(orrery_backend.create_app(tmux_bin="/bin/false"))


def origin(client):
    return {"Origin": str(client.make_url("/")).rstrip("/")}


async def connect(client, machine="", action="ws"):
    path = ("/telemetry/peer-relay/"+machine if machine else "")+"/voice/"+action
    if action == "status":
        return await client.ws_connect(path, headers=origin(client))
    ticket = await (await client.post("/voice/session", json={}, headers=origin(client))).json()
    ws = await client.ws_connect(path, headers=origin(client))
    await ws.send_str(ticket["ticket"])
    return ws


def test_voice_machine(isolated, monkeypatch):
    calls = []

    async def fake(ws, *, cpu=False, remote=False, gateway=None, allow_standby=True,
                   model="auto", language="auto"):
        calls.append(remote)
        await ws.send_json({"ready": "CUDA"})
        if remote:
            assert await ws.receive_bytes() == b"\1" + bytes(640)
            await ws.send_json({"generation": 0, "text": "hello"})
            assert await ws.receive_str() == "tts:say:Preston:hello"
            await ws.send_bytes(bytes(4) + b"RIFF")
        await ws.close()

    monkeypatch.setattr(voice_gateway, "session", fake)
    monkeypatch.setattr(voice_peer, "installed", lambda: dict(profile="CUDA", recognition=True, speech=False))

    async def exercise():
        async with cockpit() as gpu:
            async def dashboard(request):
                assert request.headers["X-Orrery-Voice"] == "1"
                machine = request.match_info["machine"]
                if machine != "gpu":
                    return web.Response(status={"old": 404, "offline": 503, "legacy": 426}.get(machine, 403))
                protocol = request.headers["Sec-WebSocket-Protocol"]
                assert protocol == "orrery-voice-v1"
                headers = {**origin(gpu), "X-Orrery-Voice": "1"}
                async with ClientSession() as session:
                    async with session.ws_connect(gpu.make_url("/voice/"+request.match_info["action"]),
                                                  protocols=[protocol], headers=headers) as worker:
                        assert worker.protocol == protocol
                        ws = web.WebSocketResponse(protocols=[protocol])
                        await ws.prepare(request)
                        await voice_peer.duplex(ws, worker)
                        return ws

            app = web.Application()
            app.router.add_get("/api/peer-relay/{machine}/voice/{action}", dashboard)
            async with TestServer(app) as relay:
                monkeypatch.setattr(orrery_backend, "DASHBOARD_URL", str(relay.make_url("/")).rstrip("/"))
                async with TestClient(cockpit()) as client:
                    ws = await connect(client)
                    assert await ws.receive_json() == {"ready": "CUDA"}
                    await ws.close()
                    for machine, reason in (("old", "unsupported"), ("legacy", "unsupported"),
                                            ("offline", "unreachable"), ("other", "not paired")):
                        for action in ("status", "ws"):
                            ws = await connect(client, machine, action)
                            assert reason in (await ws.receive_json())["error"]
                            await ws.close()
                    for tail in ("voice/ws?machine=next", "voice/session", "ws", "view/history"):
                        with pytest.raises(WSServerHandshakeError) as error:
                            await client.ws_connect("/telemetry/peer-relay/gpu/"+tail, headers=origin(client))
                        assert error.value.status == 404
                    assert calls == [False]
                    status = await connect(client, "gpu", "status")
                    assert await status.receive_json() == voice_peer.installed()
                    await status.close()
                    ws = await connect(client, "gpu")
                    assert await ws.receive_json() == {"ready": "CUDA"}
                    await ws.send_bytes(b"\1" + bytes(640))
                    assert (await ws.receive_json())["text"] == "hello"
                    await ws.send_str("tts:say:Preston:hello")
                    assert await ws.receive_bytes() == bytes(4) + b"RIFF"
                    assert calls == [False, True]
                    await ws.close()

    asyncio.run(asyncio.wait_for(exercise(), 15))


def test_peer_missing_models_never_offers_install(isolated):
    async def exercise():
        async with TestClient(cockpit()) as client:
            headers = {**origin(client), "X-Orrery-Voice": "1"}
            ws = await client.ws_connect("/voice/ws", headers=headers, protocols=["orrery-voice-v1"])
            assert "progress" in await ws.receive_json()
            assert "not installed" in (await ws.receive_json())["error"]
            await ws.close()
            assert not list(isolated.rglob("venv-*"))

    asyncio.run(asyncio.wait_for(exercise(), 15))


def test_peer_cpu_light_without_kanaria_does_not_reject(isolated, monkeypatch):
    import hashlib
    import io
    import sys
    import voice_profiles
    import voice_setup

    seen = {}
    spawn = asyncio.create_subprocess_exec

    async def fake_spawn(*cmd, **kwargs):
        seen["cmd"] = cmd
        assert "--remote" in cmd
        script = 'import json; print(json.dumps({"ready": "CPU-Light"}), flush=True)'
        return await spawn(sys.executable, "-c", script, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)

    async def exercise():
        async with TestClient(cockpit()) as client:
            headers = {**origin(client), "X-Orrery-Voice": "1"}
            ws = await client.ws_connect("/voice/ws", headers=headers, protocols=["orrery-voice-v1"])
            assert await ws.receive_json() == {"ready": "CPU-Light"}
            await ws.close()

    asyncio.run(asyncio.wait_for(exercise(), 15))
    assert "--remote" in seen["cmd"]

    root = isolated / "voice"
    monkeypatch.setattr(voice_profiles, "ROOT", root)
    body = b"small"
    monkeypatch.setitem(voice_profiles.MANIFEST, "CPU-Light", ("fixture", "r1", {
        "data": (len(body), hashlib.sha256(body).hexdigest())}))
    small = root / "CPU-Light"
    root.mkdir(parents=True, mode=0o700)
    root.chmod(0o700)
    small.mkdir(mode=0o700)
    (small / "data").write_bytes(body)
    (small / "data").chmod(0o600)
    (small / ".revision").write_text("r1")
    (small / ".revision").chmod(0o600)
    folder = voice_setup.environment(root, "CPU-Light")
    folder.mkdir(mode=0o700)
    (folder / ".packages").write_bytes(voice_setup.fingerprint("CPU-Light"))
    (folder / ".packages").chmod(0o600)
    monkeypatch.setattr(voice_setup, "static_check", lambda _, p: voice_setup.fingerprint(p))
    monkeypatch.setattr(voice_profiles.urllib.request, "urlopen",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("unexpected download")))
    events = []
    monkeypatch.setattr(voice_profiles, "emit", lambda **kw: events.append(kw))
    assert voice_profiles.provision("CPU-Light", True, "auto", remote=True)
    assert not any("install" in e for e in events)
    (small / "data").unlink()
    (small / ".revision").unlink()
    small.rmdir()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"")))
    events.clear()
    assert not voice_profiles.provision("CPU-Light", True, "auto", remote=True)
    assert any("install" in e for e in events)


def test_peer_reuses_standby_worker(isolated, monkeypatch):
    import json
    import sys

    monkeypatch.setattr(voice_peer, "installed", lambda: dict(profile="CUDA", recognition=True, speech=False))
    spawn = asyncio.create_subprocess_exec
    children = []
    cmds = []

    async def fake_spawn(*cmd, **kwargs):
        cmds.append(cmd)
        script = """
import json, sys
print(json.dumps({"details": {"profile": "CUDA"}}), flush=True)
print(json.dumps({"ready": "CUDA", "standby": True}), flush=True)
for line in sys.stdin.buffer:
    if line == b"warm\\n":
        sys.stderr.write("WARM\\n"); sys.stderr.flush()
        print(json.dumps({"warmed": "CUDA"}), flush=True)
    elif line == b"unload\\n":
        sys.stderr.write("UNLOAD\\n"); sys.stderr.flush()
        print(json.dumps({"unloaded": "CUDA"}), flush=True)
    elif line == b"quit\\n":
        break
    else:
        gen, length, lang, voiced = line.decode("ascii").split()
        sys.stdin.buffer.read(int(length))
        print(json.dumps({"generation": int(gen), "text": "peer-ok"}), flush=True)
"""
        child = await spawn(sys.executable, "-u", "-c", script, stderr=asyncio.subprocess.PIPE, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_spawn)

    async def exercise():
        app = web.Application()
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app.router.add_get("/voice/ws", gateway.connect)
        app.on_shutdown.append(gateway.close)
        async with TestClient(TestServer(app)) as client:
            await gateway.warm()
            assert len(children) == 1 and gateway._standby is not None
            standby_pid = gateway._standby[0].pid
            assert "--remote" in cmds[0]

            headers = {**origin(client), "X-Orrery-Voice": "1"}
            # First incoming peer session reuses the exact standby PID without forwarding details.
            ws1 = await client.ws_connect("/voice/ws", headers=headers, protocols=["orrery-voice-v1"])
            assert await ws1.receive_json() == {"ready": "CUDA"}
            assert len(children) == 1
            for _ in range(3):
                await ws1.send_bytes(b"\x01" + bytes(640))
            for _ in range(50):
                await ws1.send_bytes(bytes(641))
            assert await asyncio.wait_for(ws1.receive_json(), 5) == {"generation": 0, "text": "peer-ok"}
            await ws1.close()
            for _ in range(100):
                if gateway._standby is not None:
                    break
                await asyncio.sleep(0.01)
            assert gateway._standby is not None and gateway._standby[0].pid == standby_pid

            # Second incoming peer session also reuses the exact same standby PID.
            ws2 = await client.ws_connect("/voice/ws", headers=headers, protocols=["orrery-voice-v1"])
            assert await ws2.receive_json() == {"ready": "CUDA"}
            assert len(children) == 1
            await ws2.close()
            for _ in range(100):
                if gateway._standby is not None:
                    break
                await asyncio.sleep(0.01)
            assert gateway._standby is not None and gateway._standby[0].pid == standby_pid

        for child in children:
            await asyncio.wait_for(child.wait(), 2)
        stderr = (await children[0].stderr.read()).decode().splitlines()
        assert stderr == ["WARM", "UNLOAD", "WARM", "UNLOAD"]

    asyncio.run(asyncio.wait_for(exercise(), 15))
