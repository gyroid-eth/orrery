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

    async def fake(ws, *, cpu=False, remote=False):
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
