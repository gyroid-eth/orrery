"""Two isolated cockpits and a model-free voice worker."""
import asyncio
import json
from pathlib import Path
import socket
import subprocess
import sys

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend
import voice_gateway
import voice_peer


def pair(root):
    configs = {}
    for name in ("desk", "gpu"):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1] - voice_peer.OFFSET
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-nodes", "-keyout", name+".key", "-out", name+".pem", "-days", "1",
            "-subj", "/CN="+name, "-addext", "subjectAltName=IP:127.0.0.1",
            "-addext", "basicConstraints=critical,CA:FALSE",
        ], cwd=root, check=True, capture_output=True)
        configs[name] = dict(enabled=True, self_label=name, bind_ip="127.0.0.1", https_port=port,
                             tls_cert_path=name+".pem", tls_key_path=name+".key")
    for name, other in (("desk", "gpu"), ("gpu", "desk")):
        url = "https://127.0.0.1:" + str(configs[other]["https_port"])
        configs[name]["peers"] = {other: dict(base_url=url, ca_cert_path=other+".pem")}
        (root / (name+".json")).write_text(json.dumps(configs[name]))


async def connect(client, machine=""):
    headers = {"Origin": str(client.make_url("/")).rstrip("/")}
    ticket = await (await client.post("/voice/session", json={}, headers=headers)).json()
    ws = await client.ws_connect("/voice/ws", params={"machine": machine} if machine else {}, headers=headers)
    await ws.send_str(ticket["ticket"])
    return ws


def cockpit(root, monkeypatch, name):
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.setenv("AGENTSTACK_MAIL_PEER_CONFIG", str(root / (name + ".json")))
    monkeypatch.setattr(orrery_backend.SpawnCatalogCache, "refresh", lambda self: None)
    monkeypatch.setattr(orrery_backend, "USER_CONFIG", {"enable_peer_voice": name == "gpu"})
    return TestServer(orrery_backend.create_app(tmux_bin="/bin/false"))


def test_voice_machine(tmp_path, monkeypatch):
    pair(tmp_path)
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
        async with TestClient(cockpit(tmp_path, monkeypatch, "desk")) as client:
            assert await (await client.get("/voice/machines")).json() == ["gpu"]
            ws = await connect(client)
            assert await ws.receive_json() == {"ready": "CUDA"}
            await ws.close()
            ws = await connect(client, "127.0.0.1")
            assert "not paired" in (await ws.receive_json())["error"]
            await ws.close()
            ws = await connect(client, "gpu")
            assert "unreachable" in (await ws.receive_json())["error"]
            await ws.close()
            assert calls == [False]
            async with cockpit(tmp_path, monkeypatch, "gpu"):
                status = await client.get("/voice/status?machine=gpu")
                assert await status.json() == voice_peer.installed()
                ws = await connect(client, "gpu")
                assert await ws.receive_json() == {"ready": "CUDA"}
                await ws.send_bytes(b"\1" + bytes(640))
                assert (await ws.receive_json())["text"] == "hello"
                await ws.send_str("tts:say:Preston:hello")
                assert await ws.receive_bytes() == bytes(4) + b"RIFF"
                assert calls == [False, True]
                await ws.close()
                # A changed pin invalidates a previously saved selection.
                path = tmp_path / "desk.json"
                config = json.loads(path.read_text())
                config["peers"]["gpu"]["cert_sha256"] = "0" * 64
                path.write_text(json.dumps(config))
                assert await (await client.get("/voice/machines")).json() == []
                assert (await client.get("/voice/status?machine=gpu")).status == 404

    asyncio.run(asyncio.wait_for(exercise(), 15))


def test_peer_missing_models_never_offers_install(tmp_path, monkeypatch):
    pair(tmp_path)

    async def exercise():
        async with TestClient(cockpit(tmp_path, monkeypatch, "desk")) as client:
            async with cockpit(tmp_path, monkeypatch, "gpu"):
                ws = await connect(client, "gpu")
                event = await ws.receive_json()
                assert "progress" in event
                assert "not installed" in (await ws.receive_json())["error"]
                await ws.close()
                assert not list(tmp_path.rglob("venv-*"))

    asyncio.run(asyncio.wait_for(exercise(), 15))
