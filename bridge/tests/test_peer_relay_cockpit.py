"""Tests for peer-relay backend proxy and Cockpit remote agent tabs."""
from __future__ import annotations

import asyncio
import base64
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))
if str(BRIDGE.parent) not in sys.path:
    sys.path.insert(0, str(BRIDGE.parent))

from tools.browser_startup import chrome_command, find_chrome

NODE = shutil.which("node")
CHROMIUM = find_chrome()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_peer_relay_backend_proxy_allowlist_headers_binary_and_errors(monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    recorded: list[dict] = []
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-png-body"
    media_bytes = b"0123456789abcdef"
    relay_mode = {"status": 200}
    unknown_reply = b'{"error":"input_unavailable","state":"unknown"}'

    import re
    from urllib.parse import parse_qs

    _NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,95}\Z")
    _TOKEN_RE = re.compile(r"[a-f0-9]{32}\Z")

    def _strict_relay_query_error(tail: str, query_string: str) -> tuple[int, dict] | None:
        query = parse_qs(query_string, keep_blank_values=True)
        if tail == "view/terminal":
            if query_string:
                return 404, {"ok": False, "error": "not_found"}
            return None
        if tail == "view/conversation":
            nm = query.get("name", [""])[0]
            page = query.get("page", [None])[0]
            if (
                set(query) - {"name", "page"}
                or any(len(v) != 1 for v in query.values())
                or not _NAME_RE.fullmatch(nm)
                or (page is not None and not _TOKEN_RE.fullmatch(page))
            ):
                return 400, {"ok": False, "error": "invalid_history_query"}
            return None
        if tail in {"view/conversation/preview", "view/conversation/diff", "view/conversation/detail"}:
            kind = tail.rsplit("/", 1)[1]
            allowed = {"name", "ref", "thumbnail"} if kind == "preview" else {"name", "ref"}
            nm = query.get("name", [""])[0]
            ref = query.get("ref", [""])[0]
            if (
                set(query) - allowed
                or not {"name", "ref"} <= set(query)
                or ("thumbnail" in query and query["thumbnail"] != ["1"])
                or any(len(v) != 1 for v in query.values())
                or not _NAME_RE.fullmatch(nm)
                or not _TOKEN_RE.fullmatch(ref)
            ):
                return 400, {"ok": False, "error": f"invalid_{kind}_query"}
            return None
        if tail == "view/conversation/document-media":
            if (
                set(query) != {"name", "ref"}
                or any(len(v) != 1 for v in query.values())
                or not _NAME_RE.fullmatch(query["name"][0])
                or not _TOKEN_RE.fullmatch(query["ref"][0])
            ):
                return 400, {"ok": False, "error": "invalid_document"}
            return None
        if tail == "view/portrait":
            window = query.get("window", ["day"])[0]
            nm = query.get("name", [""])[0]
            if (
                set(query) - {"name", "window"}
                or any(len(v) != 1 for v in query.values())
                or window not in {"day", "week", "month"}
                or not _NAME_RE.fullmatch(nm)
            ):
                return 400, {"ok": False, "error": "invalid_portrait"}
            return None
        return None

    async def handle_mock_relay(request: web.Request) -> web.Response:
        machine = request.match_info["machine"]
        tail = request.match_info["tail"]
        body = await request.read()
        recorded.append(
            {
                "method": request.method,
                "machine": machine,
                "tail": tail,
                "query": request.query_string,
                "origin": request.headers.get("Origin"),
                "content_type": request.headers.get("Content-Type"),
                "range": request.headers.get("Range"),
                "steer": request.headers.get("X-Orrery-Steer"),
                "mobile_steer": request.headers.get("X-ORRERY-Mobile-Steer"),
                "label": request.headers.get("X-ORRERY-Attachment-Label"),
                "body": body,
            }
        )
        if relay_mode["status"] == 503:
            if tail in {"view/terminal/commit", "view/terminal/interrupt"}:
                return web.Response(body=unknown_reply, status=503, content_type="application/json")
            return web.json_response({"ok": False, "error": "mobile_relay_unavailable"}, status=503)
        if request.method in {"GET", "HEAD"}:
            err = _strict_relay_query_error(tail, request.query_string)
            if err is not None:
                return web.json_response(err[1], status=err[0])
        if tail == "view/portrait":
            return web.Response(body=png_bytes, content_type="image/png")
        if tail == "view/conversation/document-media":
            if request.method == "HEAD":
                return web.Response(
                    body=None,
                    status=200,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Content-Length": str(len(media_bytes)),
                        "Accept-Ranges": "bytes",
                    },
                )
            if request.headers.get("Range") == "bytes=2-5":
                return web.Response(
                    body=media_bytes[2:6],
                    status=206,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Content-Range": f"bytes 2-5/{len(media_bytes)}",
                        "Accept-Ranges": "bytes",
                    },
                )
            return web.Response(body=media_bytes, content_type="application/octet-stream")
        if tail == "view/conversation":
            return web.json_response(
                {
                    "ok": True,
                    "agent": request.query.get("name", ""),
                    "events": [
                        {
                            "id": "ev-1",
                            "kind": "text",
                            "role": "assistant",
                            "text": "Remote hello",
                            "ts": "2026-12-07T02:00:00Z",
                            "truncated": False,
                        }
                    ],
                }
            )
        if tail == "view/terminal":
            return web.json_response({"ok": True, "text": "remote pane line 1\nremote pane line 2"})
        if tail in {"view/terminal/commit", "view/terminal/steer"}:
            return web.json_response({"ok": True, "state": "accepted"})
        if tail == "api/agent-role":
            payload = json.loads(body)
            role = payload["role"]
            return web.json_response({"ok": True, "annot": {"role": role, **({"task": payload["task"]} if "task" in payload else {})}})
        if tail in {"view/terminal/file", "view/terminal/image"}:
            return web.json_response({"ok": True, "path": "./.orrery-input-files/abc123.txt"})
        return web.json_response({"ok": True, "tail": tail})

    async def scenario():
        mock_app = web.Application(client_max_size=16 * 1024 * 1024)
        mock_app.router.add_route("*", "/api/peer-relay/{machine}/{tail:.+}", handle_mock_relay)
        mock_runner = web.AppRunner(mock_app, access_log=None)
        await mock_runner.setup()
        mock_site = web.TCPSite(mock_runner, "127.0.0.1", 0)
        await mock_site.start()
        mock_port = mock_site._server.sockets[0].getsockname()[1]
        dash_url = f"http://127.0.0.1:{mock_port}"
        monkeypatch.setattr(ob, "DASHBOARD_URL", dash_url)

        app = ob.create_app("tmux")
        app.cleanup_ctx.clear()
        from aiohttp import ClientSession
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        try:
            async with TestClient(TestServer(app, host="127.0.0.1")) as client:
                # Allowlisted GET routes + strict mobile_relay query contracts
                tok = "0123456789abcdef0123456789abcdef"
                async with client.get(f"/telemetry/peer-relay/host-b/view/conversation?name=Alpha&page={tok}") as resp:
                    assert resp.status == 200
                    data = await resp.json()
                    assert data["ok"] is True and data["agent"] == "Alpha"
                    assert recorded[-1]["origin"] == dash_url
                    assert recorded[-1]["query"] == f"name=Alpha&page={tok}"

                async with client.get("/telemetry/peer-relay/host-b/view/conversation?agent=Alpha&limit=20") as resp:
                    assert resp.status == 400
                    assert (await resp.json())["error"] == "invalid_history_query"

                async with client.get(f"/telemetry/peer-relay/host-b/view/conversation/preview?name=Alpha&ref={tok}&thumbnail=1") as resp:
                    assert resp.status == 200

                async with client.post(
                    "/telemetry/peer-relay/host-b/view/conversation/document",
                    json={"name": "Alpha", "document": tok, "target": "notes.md"},
                ) as resp:
                    assert resp.status == 200

                # Only the dedicated peer role POST is proxied to the dashboard.
                payload = {"name": "Alpha", "role": "Reviewer"}
                async with client.post("/telemetry/peer-relay/host-b/api/agent-role", json=payload) as resp:
                    assert resp.status == 200
                    assert (await resp.json())["annot"] == {"role": "Reviewer"}
                    assert recorded[-1]["machine"] == "host-b"
                    assert json.loads(recorded[-1]["body"]) == payload
                task_payload = {"name": "Alpha", "role": "Reviewer", "task": "Watch the release"}
                async with client.post("/telemetry/peer-relay/host-b/api/agent-role", json=task_payload) as resp:
                    assert resp.status == 200
                    assert (await resp.json())["annot"] == {"role": "Reviewer", "task": "Watch the release"}
                    assert json.loads(recorded[-1]["body"]) == task_payload
                async with client.get("/telemetry/peer-relay/host-b/api/agent-role") as resp:
                    assert resp.status == 404
                async with client.post("/telemetry/peer-relay/host-b/api/annotate", json=payload) as resp:
                    assert resp.status == 404

                # Binary PNG portrait (no hi=1)
                async with client.get("/telemetry/peer-relay/host-b/view/portrait?name=Alpha") as resp:
                    assert resp.status == 200
                    assert resp.headers.get("Content-Type", "").startswith("image/png")
                    assert await resp.read() == png_bytes

                async with client.get("/telemetry/peer-relay/host-b/view/portrait?name=Alpha&hi=1") as resp:
                    assert resp.status == 400
                    assert (await resp.json())["error"] == "invalid_portrait"

                # Terminal snapshot GET (no query allowed)
                async with client.get("/telemetry/peer-relay/host-b/view/terminal") as resp:
                    assert resp.status == 200
                    assert (await resp.json())["text"].startswith("remote pane line 1")

                async with client.get("/telemetry/peer-relay/host-b/view/terminal?agent=Alpha") as resp:
                    assert resp.status == 404

                # Media Range GET + HEAD
                async with client.get(
                    f"/telemetry/peer-relay/host-b/view/conversation/document-media?name=Alpha&ref={tok}",
                    headers={"Range": "bytes=2-5"},
                ) as resp:
                    assert resp.status == 206
                    assert resp.headers.get("Content-Range") == "bytes 2-5/16"
                    assert await resp.read() == b"2345"
                async with client.head(
                    f"/telemetry/peer-relay/host-b/view/conversation/document-media?name=Alpha&ref={tok}"
                ) as resp:
                    assert resp.status == 200
                    assert resp.headers.get("Content-Length") == "16"
                    assert resp.headers.get("Accept-Ranges") == "bytes"

                # Allowlisted POST commit & steer (with steer headers)
                async with client.post(
                    "/telemetry/peer-relay/host-b/view/terminal/commit",
                    json={"agent": "Alpha", "text": "hello remote"},
                ) as resp:
                    assert resp.status == 200
                    assert (await resp.json())["state"] == "accepted"
                    assert recorded[-1]["origin"] == dash_url

                async with client.post(
                    "/telemetry/peer-relay/host-b/view/terminal/steer",
                    json={"agent": "Alpha", "text": "steer remote"},
                    headers={"X-Orrery-Steer": "1", "X-ORRERY-Mobile-Steer": "1"},
                ) as resp:
                    assert resp.status == 200
                    assert recorded[-1]["steer"] == "1"
                    assert recorded[-1]["mobile_steer"] == "1"

                # File upload >1 MiB (proves 1 MiB aiohttp default does not block up to 12 MiB)
                big_b64 = base64.b64encode(b"A" * (1200 * 1024)).decode("ascii")
                async with client.post(
                    "/telemetry/peer-relay/host-b/view/terminal/file",
                    json={"agent": "Alpha", "file": {"format": "txt", "data": big_b64}},
                    headers={"X-ORRERY-Attachment-Label": "big.txt"},
                ) as resp:
                    assert resp.status == 200
                    assert recorded[-1]["label"] == "big.txt"

                # Image upload
                async with client.post(
                    "/telemetry/peer-relay/host-b/view/terminal/image",
                    json={"agent": "Alpha", "image": base64.b64encode(png_bytes).decode("ascii")},
                ) as resp:
                    assert resp.status == 200

                # >12 MiB POST body capped with 413
                oversized = json.dumps({"agent": "Alpha", "text": "X" * (12 * 1024 * 1024 + 64)}).encode()
                async with client.post(
                    "/telemetry/peer-relay/host-b/view/terminal/commit",
                    data=oversized,
                    headers={"Content-Type": "application/json"},
                ) as resp:
                    assert resp.status == 413

                # The spawn family is the one remote launch surface allowed through.
                for path in (
                    "/telemetry/peer-relay/host-b/view/spawn",
                    "/telemetry/peer-relay/host-b/view/spawn/dirs?catalog=" + "0" * 32 + "&directory=0",
                    "/telemetry/peer-relay/host-b/view/spawn/dir-search?catalog=" + "0" * 32 + "&directory=0&q=proj",
                    "/telemetry/peer-relay/host-b/view/spawn/status?receipt=" + "0" * 32,
                ):
                    async with client.get(path) as resp:
                        assert resp.status == 200, path
                async with client.post(
                    "/telemetry/peer-relay/host-b/view/spawn",
                    json={"task": "Check the remote workspace."},
                ) as resp:
                    assert resp.status == 200
                assert recorded[-1]["tail"] == "view/spawn"

                # Edge Mail reads the other machine's pair history through the
                # same relay allowlist.
                async with client.get(
                    "/telemetry/peer-relay/host-b/api/edge-messages?a=Alpha&b=Beta&limit=10"
                ) as resp:
                    assert resp.status == 200
                assert recorded[-1]["tail"] == "api/edge-messages"

                for tail, query in (("view/mail", "window=day&a=Alpha&b=Beta&direction=forward"),
                                    ("view/message", "window=day&event=abcd&mode=subject")):
                    async with client.get(f"/telemetry/peer-relay/host-b/{tail}?{query}") as resp:
                        assert resp.status == 200
                    assert recorded[-1]["tail"] == tail
                    assert recorded[-1]["query"] == query

                # Disallowed paths MUST fail closed with 404 and never reach upstream
                before_disallowed = len(recorded)
                for method, bad_path in (
                    ("GET", "/telemetry/peer-relay/host-b/view/spawn-extra"),
                    ("POST", "/telemetry/peer-relay/host-b/view/spawn/status"),
                    ("GET", "/telemetry/peer-relay/host-b/view/push"),
                    ("POST", "/telemetry/peer-relay/host-b/view/push-notify"),
                    ("GET", "/telemetry/peer-relay/host-b/view/terminal/session"),
                    ("GET", "/telemetry/peer-relay/host-b/../api/kill"),
                    ("GET", "/telemetry/peer-relay/host-b/%2e%2e/api/kill"),
                    ("GET", "/telemetry/peer-relay/host-b/view//conversation"),
                    ("GET", "/telemetry/peer-relay/bad$host/view/conversation"),
                    ("GET", "/telemetry/peer-relay/host-b/api/agents"),
                    ("GET", "/telemetry/peer-relay/host-b/view/terminal/commit"),
                    ("POST", "/telemetry/peer-relay/host-b/view/conversation"),
                ):
                    async with client.request(
                        method,
                        bad_path,
                        data=b"{}" if method == "POST" else None,
                        headers={"Content-Type": "application/json"} if method == "POST" else None,
                    ) as resp:
                        assert resp.status == 404, (method, bad_path, resp.status)
                assert len(recorded) == before_disallowed

                # Upstream 503 forwarded cleanly
                relay_mode["status"] = 503
                async with client.get("/telemetry/peer-relay/host-b/view/conversation?name=Alpha") as resp:
                    assert resp.status == 503
                    err_body = await resp.json()
                    assert err_body == {"ok": False, "error": "mobile_relay_unavailable"}
                for operation in ("commit", "interrupt"):
                    async with client.post(
                        f"/telemetry/peer-relay/host-b/view/terminal/{operation}",
                        json={"agent": "Alpha"},
                    ) as resp:
                        assert resp.status == 503
                        assert resp.content_type == "application/json"
                        assert await resp.read() == unknown_reply
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await mock_runner.cleanup()

        # Upstream unreachable -> 502 JSON
        app_down = ob.create_app("tmux")
        app_down.cleanup_ctx.clear()
        app_down[ob.HTTP_SESSION_KEY] = ClientSession()
        try:
            async with TestClient(TestServer(app_down, host="127.0.0.1")) as client:
                async with client.get("/telemetry/peer-relay/host-b/view/conversation?name=Alpha") as resp:
                    assert resp.status == 502
                    assert (await resp.json())["ok"] is False
        finally:
            await app_down[ob.HTTP_SESSION_KEY].close()

    asyncio.run(scenario())


def test_minigraph_remote_click_invokes_open_remote_tab_with_mail_fallback():
    if not NODE:
        pytest.skip("node is not installed")
    script = f"""
    const fs = require('fs');
    const src = fs.readFileSync({json.dumps(str(BRIDGE / "orrery_view.js"))}, 'utf8');
    const fnMatch = src.match(/function activatePeerAgent\\(agent,machine\\)\\{{[\\s\\S]*?\\n\\}}/);
    if (!fnMatch) throw new Error('activatePeerAgent not found');

    const calls = [];
    let peerSelectedPartyKey = '';
    const syncPeerSelection = () => {{}};
    const planetarium = {{ classList: {{ contains: () => false }} }};
    const miniExpanded = false;
    const liveAgents = [];
    const peerFixture = () => ({{ partyKey: a => a.party_key || 'v1:host-b:2' }});
    const document = {{ dispatchEvent: ev => calls.push(['event', ev.type, ev.detail]) }};
    const CustomEvent = function(type, init) {{ this.type = type; this.detail = init && init.detail; }};

    // Case 1: openRemoteAgentTab available
    let OC = {{
      jumpToAgent: name => calls.push(['jump', name]),
      peer: {{
        openRemoteAgentTab: (agent, machine) => calls.push(['remote_tab', agent.name, machine && machine.slug]),
        openMailForParty: agent => calls.push(['mail', agent.name]),
      }},
    }};
    const fn1 = eval('(' + fnMatch[0] + ')');
    fn1({{ name: 'Beta', isLocal: false, party_key: 'v1:host-b:2' }}, {{ slug: 'host-b', name: 'host-b' }});

    // Case 2: fallback to openMailForParty when openRemoteAgentTab is unavailable
    OC = {{
      jumpToAgent: name => calls.push(['jump', name]),
      peer: {{
        openMailForParty: agent => calls.push(['mail', agent.name]),
      }},
    }};
    const fn2 = eval('(' + fnMatch[0] + ')');
    fn2({{ name: 'Beta', isLocal: false, party_key: 'v1:host-b:2' }}, {{ slug: 'host-b', name: 'host-b' }});

    console.log(JSON.stringify(calls));
    """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    calls = json.loads(res.stdout)
    assert ["remote_tab", "Beta", "host-b"] in calls
    assert ["mail", "Beta"] in calls
    assert not any(c[0] == "jump" for c in calls)


class _MiniCDP:
    def __init__(self, ws_url: str):
        import websockets.sync.client as ws_sync
        self.ws = ws_sync.connect(ws_url, max_size=16 * 1024 * 1024)
        self.seq = 0

    def call(self, method: str, **params):
        self.seq += 1
        req_id = self.seq
        self.ws.send(json.dumps({"id": req_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=15))
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} failed: {msg['error']}")
                return msg.get("result", {})

    def eval(self, expression: str):
        res = self.call(
            "Runtime.evaluate",
            expression=expression,
            awaitPromise=True,
            returnByValue=True,
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self):
        self.ws.close()


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_cockpit_e2e_remote_tab_reader_terminal_commit_steer_attachments_and_offline(tmp_path, monkeypatch):
    from aiohttp import ClientSession, web
    import threading
    import orrery_backend as ob

    requests_log: list[dict] = []
    relay_state = {
        "offline_host_b": False,
        "terminal_text": "alpha-host-b $ running step 1\nwaiting for prompt",
        "events": [
            {
                "id": "ev-r1",
                "kind": "text",
                "role": "assistant",
                "text": "Hello from remote Alpha on host-b",
                "ts": "2026-12-07T02:00:00Z",
                "truncated": False,
            },
            {
                "id": "ev-r2",
                "kind": "tool",
                "role": "assistant",
                "text": "Bash",
                "ts": "2026-12-07T02:00:05Z",
                "truncated": False,
                "step": {
                    "id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "phase": "complete",
                    "tool": "Bash",
                    "detail": "echo hi",
                    "status": "done",
                    "diff_stat": {"added": 2, "removed": 1, "new_file": False},
                    "diff_ref": "11111111111111111111111111111111",
                    "detail_ref": "22222222222222222222222222222222",
                },
                "files": [
                    {"label": "notes.txt", "kind": "file", "ref": "33333333333333333333333333333333"},
                ],
            },
        ],
    }

    snapshot_payload = {
        "configured": True,
        "synthetic": False,
        "machines": [
            {
                "id": "inst-a",
                "mail_instance_id": "inst-a",
                "name": "host-a",
                "slug": "host-a",
                "glyph": "\u25C6",
                "glyph_id": "diamond",
                "pattern_id": "solid",
                "tone_token": "local",
                "isLocal": True,
                "shareable": True,
            },
            {
                "id": "inst-b",
                "mail_instance_id": "inst-b",
                "name": "host-b",
                "slug": "host-b",
                "peer_label": "host-b",
                "glyph": "\u25B2",
                "glyph_id": "triangle",
                "pattern_id": "dashed",
                "tone_token": "peer-a",
                "color": "#68b6d6",
                "isLocal": False,
                "shareable": True,
                "connection": {"state": "connected"},
            },
        ],
        "agents": [
            {
                "mail_instance_id": "inst-a",
                "agent_id": "1",
                "name": "Alpha",
                "isLocal": True,
                "shareable": True,
                "running": True,
                "act_state": "wait",
                "program": "claude-code",
                "provider": "anthropic",
            },
            {
                "mail_instance_id": "inst-b",
                "agent_id": "2",
                "name": "Alpha",
                "isLocal": False,
                "shareable": True,
                "running": True,
                "act_state": "work",
                "program": "claude-code",
                "provider": "anthropic",
                "model": "claude-sonnet",
                "annot": {"role": "Worker"},
                "address_confirmation": {"status": "confirmed"},
            },
            {
                "mail_instance_id": "inst-b",
                "agent_id": "3",
                "name": "Beta",
                "isLocal": False,
                "shareable": True,
                "running": True,
                "act_state": "wait",
                "program": "codex-cli",
                "provider": "openai",
                "model": "codex-default",
                "annot": {"role": "Verifier"},
                "address_confirmation": {"status": "confirmed"},
            },
        ],
        "messages": [],
    }

    local_agents_payload = {
        "ok": True,
        "agents": [
            {
                "name": "Alpha",
                "running": True,
                "act_state": "wait",
                "program": "claude-code",
                "provider": "anthropic",
                "model": "claude-sonnet",
                "annot": {"role": "LocalLead"},
            }
        ],
    }

    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aK1sAAAAASUVORK5CYII="
    )

    # Start a single asyncio server thread hosting both mock dashboard and real cockpit backend
    ready_event = threading.Event()
    loop_holder: dict = {}

    def server_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop

        async def dash_agents(request: web.Request):
            return web.json_response(local_agents_payload)

        async def dash_peer_snapshot(request: web.Request):
            return web.json_response(snapshot_payload)

        async def dash_graph(request: web.Request):
            return web.json_response({"nodes": [], "links": [], "spawn": []})

        async def dash_messages(request: web.Request):
            return web.json_response({"messages": []})

        async def dash_annotations(request: web.Request):
            return web.json_response({"annotations": {}})

        async def dash_version(request: web.Request):
            return web.json_response({"ok": True, "scope_mode": "instance"})

        import re
        from urllib.parse import parse_qs

        _NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,95}\Z")
        _TOKEN_RE = re.compile(r"[a-f0-9]{32}\Z")

        async def dash_relay(request: web.Request):
            machine = request.match_info["machine"]
            tail = request.match_info["tail"]
            body_bytes = await request.read()
            body_json = None
            if body_bytes:
                try:
                    body_json = json.loads(body_bytes.decode("utf-8"))
                except Exception:
                    body_json = None
            entry = {
                "method": request.method,
                "machine": machine,
                "tail": tail,
                "query": dict(request.query),
                "query_string": request.query_string,
                "steer": request.headers.get("X-Orrery-Steer"),
                "mobile_steer": request.headers.get("X-ORRERY-Mobile-Steer"),
                "label": request.headers.get("X-ORRERY-Attachment-Label"),
                "body": body_json,
                "status": 200,
            }
            requests_log.append(entry)
            if relay_state["offline_host_b"] and machine == "host-b":
                entry["status"] = 503
                return web.json_response({"ok": False, "error": "mobile_relay_unavailable"}, status=503)
            q = parse_qs(request.query_string, keep_blank_values=True)
            if tail == "view/portrait":
                window = q.get("window", ["day"])[0]
                nm = q.get("name", [""])[0]
                if set(q) - {"name", "window"} or any(len(v) != 1 for v in q.values()) or window not in {"day", "week", "month"} or not _NAME_RE.fullmatch(nm):
                    entry["status"] = 400
                    return web.json_response({"ok": False, "error": "invalid_portrait"}, status=400)
                if nm == "Beta":
                    entry["status"] = 404
                    return web.json_response({"ok": False, "error": "portrait_unavailable"}, status=404)
                return web.Response(body=png_1x1, content_type="image/png")
            if tail == "view/conversation":
                nm = q.get("name", [""])[0]
                page = q.get("page", [None])[0]
                if set(q) - {"name", "page"} or any(len(v) != 1 for v in q.values()) or not _NAME_RE.fullmatch(nm) or (page is not None and not _TOKEN_RE.fullmatch(page)):
                    entry["status"] = 400
                    return web.json_response({"ok": False, "error": "invalid_history_query"}, status=400)
                return web.json_response(
                    {
                        "ok": True,
                        "agent": nm,
                        "provider": "claude",
                        "events": relay_state["events"],
                        "older": None,
                        "limited": False,
                        "omitted": False,
                    }
                )
            if tail in {"view/conversation/diff", "view/conversation/detail", "view/conversation/preview"}:
                kind = tail.rsplit("/", 1)[1]
                allowed = {"name", "ref", "thumbnail"} if kind == "preview" else {"name", "ref"}
                nm = q.get("name", [""])[0]
                ref = q.get("ref", [""])[0]
                if set(q) - allowed or not {"name", "ref"} <= set(q) or any(len(v) != 1 for v in q.values()) or not _NAME_RE.fullmatch(nm) or not _TOKEN_RE.fullmatch(ref):
                    entry["status"] = 400
                    return web.json_response({"ok": False, "error": f"invalid_{kind}_query"}, status=400)
                if kind == "diff":
                    return web.json_response({"ok": True, "path": "notes.txt", "new_file": False, "truncated": False, "hunks": [{"header": "@@ -1 +1 @@", "lines": [{"op": "+", "text": "added line"}]}]})
                if kind == "detail":
                    return web.json_response({"ok": True, "kind": "command", "command": "echo hi", "output": "hi", "truncated": False})
                return web.json_response({"ok": True, "kind": "text", "label": "notes.txt", "text": "remote note body", "truncated": False, "notice": ""})
            if tail == "view/terminal":
                if request.query_string:
                    entry["status"] = 404
                    return web.json_response({"ok": False, "error": "not_found"}, status=404)
                return web.json_response({"ok": True, "text": relay_state["terminal_text"]})
            if tail == "view/terminal/capability":
                entry["status"] = 404
                return web.json_response({"ok": False, "error": "not_found"}, status=404)
            if tail == "view/terminal/image":
                return web.json_response({"ok": True, "path": "./.orrery-input-images/mockimg01.png"})
            if tail == "view/terminal/file":
                return web.json_response({"ok": True, "path": "./.orrery-input-files/mockfile01.txt"})
            if tail in {"view/terminal/commit", "view/terminal/steer"}:
                return web.json_response({"ok": True, "state": "accepted"})
            return web.json_response({"ok": True})

        async def start():
            dash_app = web.Application()
            dash_app.router.add_get("/api/agents", dash_agents)
            dash_app.router.add_get("/api/peer-snapshot", dash_peer_snapshot)
            dash_app.router.add_get("/api/graph", dash_graph)
            dash_app.router.add_get("/api/messages-since", dash_messages)
            dash_app.router.add_get("/api/annotations", dash_annotations)
            dash_app.router.add_get("/api/version", dash_version)
            dash_app.router.add_route("*", "/api/peer-relay/{machine}/{tail:.+}", dash_relay)
            dash_runner = web.AppRunner(dash_app, access_log=None)
            await dash_runner.setup()
            dash_site = web.TCPSite(dash_runner, "127.0.0.1", 0)
            await dash_site.start()
            dash_port = dash_site._server.sockets[0].getsockname()[1]

            monkeypatch.setattr(ob, "DASHBOARD_URL", f"http://127.0.0.1:{dash_port}")
            prefs_file = tmp_path / "prefs.json"
            orig_read_prefs = ob.read_prefs
            orig_write_prefs = ob.write_prefs
            orig_prefs_response = ob.prefs_response
            monkeypatch.setattr(ob, "PREFS_PATH", prefs_file)
            monkeypatch.setattr(ob, "read_prefs", lambda _path=prefs_file: orig_read_prefs(prefs_file))
            monkeypatch.setattr(ob, "write_prefs", lambda value: orig_write_prefs(value, prefs_file))
            monkeypatch.setattr(ob, "prefs_response", lambda: orig_prefs_response(prefs_file))
            orig_serve_portrait = ob.serve_portrait

            async def test_serve_portrait(request):
                if request.query.get("name") == "Beta":
                    return web.json_response({"ok": False, "error": "portrait_unavailable"}, status=404)
                return await orig_serve_portrait(request)

            monkeypatch.setattr(ob, "serve_portrait", test_serve_portrait)
            backend_app = ob.create_app("tmux")
            backend_app.cleanup_ctx.clear()
            backend_app[ob.HTTP_SESSION_KEY] = ClientSession()
            backend_runner = web.AppRunner(backend_app, access_log=None)
            await backend_runner.setup()
            backend_site = web.TCPSite(backend_runner, "127.0.0.1", 0)
            await backend_site.start()
            backend_port = backend_site._server.sockets[0].getsockname()[1]

            loop_holder["backend_port"] = backend_port
            loop_holder["stop"] = (backend_app, backend_runner, dash_runner)
            ready_event.set()

        loop.run_until_complete(start())
        try:
            loop.run_forever()
        finally:
            backend_app, backend_runner, dash_runner = loop_holder["stop"]
            loop.run_until_complete(backend_app[ob.HTTP_SESSION_KEY].close())
            loop.run_until_complete(backend_runner.cleanup())
            loop.run_until_complete(dash_runner.cleanup())
            loop.close()

    t = threading.Thread(target=server_thread, daemon=True)
    t.start()
    assert ready_event.wait(timeout=10)
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"

    cdp_port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-peer-relay-chrome-")
    proc = subprocess.Popen(
        chrome_command(CHROMIUM, user_dir, cdp_port, window_size="1280,820"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    ws_url = None
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=1) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
                page = next((item for item in targets if item.get("type") == "page" and item.get("webSocketDebuggerUrl")), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
        except Exception:
            time.sleep(0.15)
    assert ws_url

    cdp = _MiniCDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    try:
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html?peer_preview=1")
        deadline = time.time() + 15
        while time.time() < deadline:
            ready = cdp.eval(
                "document.readyState === 'complete' && Boolean(window.OC && window.OC.peer && document.querySelector('[data-peer-machine-toggle=\"inst-b\"]'))"
            )
            if ready:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Cockpit did not finish loading peer roster")

        # 1. Expand host-b machine group and click remote Alpha card (not its Mail button)
        state = cdp.eval(
            """(async () => {
              const toggle = document.querySelector('[data-peer-machine-toggle="inst-b"]');
              toggle.click();
              await new Promise(r => setTimeout(r, 80));
              const alphaCard = document.querySelector('[data-peer-remote="1"][data-peer-party-key="v1:inst-b:2"]');
              alphaCard.click();
              await new Promise(r => setTimeout(r, 500));
              const tab = document.querySelector('.session-group[data-session="Alpha@host-b"]');
              const tabBadge = tab ? tab.querySelector('.peer-tab-machine')?.textContent : null;
              const tabAva = tab ? tab.querySelector('.session-avatar .face img')?.getAttribute('src') : null;
              const tabState = tab ? tab.querySelector('.session-state') : null;
              const tabLabel = tab ? tab.querySelector('.session-label') : null;
              const promptAva = document.getElementById('promptAva')?.getAttribute('src');
              const scrName = document.getElementById('scrName')?.textContent;
              const scrMachine = document.getElementById('scrMachine');
              const panel = document.querySelector('.conversation-panel:not([hidden])');
              const readerText = panel?.textContent || '';
              const speakerAva = panel?.querySelector('.conversation-avatar img')?.getAttribute('src') || null;
              const stepToggle = panel?.querySelector('.conversation-tool-group, .conversation-step-toggle');
              return {
                tabKey: tab?.dataset.session,
                tabBadge,
                tabAva,
                tabStateText: tabState?.textContent,
                tabStateTitle: tabState?.title,
                tabVisibleText: tabLabel?.innerText || '',
                promptAva,
                speakerAva,
                tabActive: tab?.querySelector('.session-label')?.classList.contains('active-session'),
                scrName,
                scrMachineHidden: scrMachine?.hidden,
                scrMachineText: scrMachine?.textContent,
                readerHasRemoteHello: readerText.includes('Hello from remote Alpha on host-b'),
                activeAgent: window.OC.activeAgent(),
                hasStepToggle: Boolean(stepToggle),
              };
            })()"""
        )
        assert state["tabKey"] == "Alpha@host-b"
        assert "host-b" in (state["tabBadge"] or "")
        assert state["tabAva"] == "/telemetry/peer-relay/host-b/view/portrait?name=Alpha"
        assert state["tabStateText"] == ""
        assert state["tabStateTitle"] == "remote"
        assert "remote" not in state["tabVisibleText"].lower() and "live" not in state["tabVisibleText"].lower()
        assert state["promptAva"] == "/telemetry/peer-relay/host-b/view/portrait?name=Alpha"
        assert state["speakerAva"] == "/telemetry/peer-relay/host-b/view/portrait?name=Alpha"
        assert state["tabActive"] is True
        assert state["scrName"] == "Alpha"
        assert state["scrMachineHidden"] is False
        assert "host-b" in (state["scrMachineText"] or "")
        assert state["readerHasRemoteHello"] is True
        assert state["activeAgent"] == "Alpha@host-b"
        assert any(r["tail"] == "view/conversation" and r["query"] == {"name": "Alpha"} for r in requests_log)
        assert not any(r["status"] == 400 for r in requests_log), [r for r in requests_log if r["status"] == 400]

        # 1a. Click file chip -> /view/conversation/preview with BOTH name & ref
        preview_res = cdp.eval(
            """(async () => {
              const chip = document.querySelector('.conversation-file[data-ref-id="33333333333333333333333333333333"]');
              if (chip) chip.click();
              await new Promise(r => setTimeout(r, 250));
              const content = document.querySelector('.conversation-preview-content')?.textContent || '';
              document.querySelector('.conversation-preview-close')?.click();
              return { hasChip: Boolean(chip), content };
            })()"""
        )
        assert preview_res["hasChip"] is True, preview_res
        assert "remote note body" in preview_res["content"], preview_res
        assert any(
            r["tail"] == "view/conversation/preview"
            and r["query"] == {"name": "Alpha", "ref": "33333333333333333333333333333333"}
            for r in requests_log
        )

        # 1b. Pin Beta@host-b, click its pinned top-section card (Beta portrait 404s -> fallback monogram badge!), and verify mini-graph click too
        pin_and_graph = cdp.eval(
            """(async () => {
              const betaPin = document.querySelector('[data-peer-pin-toggle="Beta@host-b"]');
              betaPin.click();
              await new Promise(r => setTimeout(r, 120));
              const pinnedBeta = document.querySelector('[data-peer-pinned="1"][data-peer-party-key="v1:inst-b:3"]');
              pinnedBeta.click();
              await new Promise(r => setTimeout(r, 400));
              const afterPinned = window.OC.activeAgent();
              const betaTab = document.querySelector('.session-group[data-session="Beta@host-b"]');
              const betaTabIni = betaTab ? betaTab.querySelector('.session-avatar .face .ini') : null;
              const betaPromptIni = document.getElementById('promptAvaIni');
              const betaPromptAva = document.getElementById('promptAva');
              const fallbackState = {
                tabIniHidden: betaTabIni?.hidden,
                tabIniText: betaTabIni?.textContent,
                promptIniHidden: betaPromptIni?.hidden,
                promptIniText: betaPromptIni?.textContent,
                promptAvaHidden: betaPromptAva?.hidden,
              };

              // Switch back to Alpha@host-b via mini-graph node click
              window.OC.setMiniView('orrery');
              const svgNode = document.querySelector('#orrery .peer-agent[data-party-key="v1:inst-b:2"]');
              if (svgNode) svgNode.dispatchEvent(new MouseEvent('click', { bubbles: true }));
              await new Promise(r => setTimeout(r, 400));
              return {
                hasPinnedBeta: Boolean(pinnedBeta),
                afterPinned,
                fallbackState,
                afterMiniClick: window.OC.activeAgent(),
                openTabKeys: [...document.querySelectorAll('.session-group')].map(el => el.dataset.session),
              };
            })()"""
        )
        assert pin_and_graph["hasPinnedBeta"] is True, pin_and_graph
        assert pin_and_graph["afterPinned"] == "Beta@host-b"
        assert pin_and_graph["fallbackState"]["tabIniHidden"] is False, pin_and_graph
        assert pin_and_graph["fallbackState"]["tabIniText"] == "B", pin_and_graph
        assert pin_and_graph["fallbackState"]["promptIniHidden"] is False, pin_and_graph
        assert pin_and_graph["fallbackState"]["promptIniText"] == "B", pin_and_graph
        assert pin_and_graph["fallbackState"]["promptAvaHidden"] is True, pin_and_graph
        assert pin_and_graph["afterMiniClick"] == "Alpha@host-b"
        assert "Alpha@host-b" in pin_and_graph["openTabKeys"]
        assert "Beta@host-b" in pin_and_graph["openTabKeys"]
        assert not any(r["status"] == 400 for r in requests_log), [r for r in requests_log if r["status"] == 400]

        # 2. Switch to Terminal snapshot view by closing Reader and verify snapshot renders
        term_state = cdp.eval(
            """(async () => {
              const readerToggle = document.getElementById('conversationToggle');
              readerToggle.click();
              await new Promise(r => setTimeout(r, 400));
              const host = document.querySelector('.remote-termhost.on');
              const text = host?.querySelector('.remote-terminal-output')?.textContent || '';
              return {
                visible: Boolean(host),
                text,
              };
            })()"""
        )
        assert term_state["visible"] is True
        assert "alpha-host-b $ running step 1" in term_state["text"]

        # 3. Attach a file + image and submit prompt -> uploads to /view/terminal/file + /image and commits to /view/terminal/commit
        send_res = cdp.eval(
            """(async () => {
              const dt = new DataTransfer();
              dt.items.add(new File(['hello remote file'], 'notes.txt', { type: 'text/plain' }));
              dt.items.add(new File([new Uint8Array([137,80,78,71,13,10,26,10])], 'pic.png', { type: 'image/png' }));
              const picker = document.getElementById('promptFilePicker');
              Object.defineProperty(picker, 'files', { configurable: true, value: dt.files });
              picker.dispatchEvent(new Event('change'));
              const input = document.getElementById('promptInput');
              input.value = 'Check attached files';
              input.dispatchEvent(new Event('input', { bubbles: true }));
              await new Promise(r => setTimeout(r, 60));
              document.getElementById('promptSend').click();
              await new Promise(r => setTimeout(r, 400));
              return {
                inputAfter: input.value,
                toast: document.getElementById('toast')?.textContent || '',
              };
            })()"""
        )
        assert send_res["inputAfter"] == ""
        assert "Alpha@host-b" in send_res["toast"]
        assert any(r["tail"] == "view/terminal/file" and r["label"] == "notes.txt" for r in requests_log)
        assert any(r["tail"] == "view/terminal/image" and r["label"] == "pic.png" for r in requests_log)
        commit_reqs = [r for r in requests_log if r["tail"] == "view/terminal/commit"]
        assert commit_reqs
        assert "Check attached files" in commit_reqs[-1]["body"]["text"]
        assert "./.orrery-input-files/mockfile01.txt" in commit_reqs[-1]["body"]["text"]
        assert "./.orrery-input-images/mockimg01.png" in commit_reqs[-1]["body"]["text"]

        # 4. Steering while remote agent is working: open send options and choose Current turn
        steer_res = cdp.eval(
            """(async () => {
              const input = document.getElementById('promptInput');
              input.value = 'Steer this turn';
              input.dispatchEvent(new Event('input', { bubbles: true }));
              await new Promise(r => setTimeout(r, 60));
              const opts = document.getElementById('promptSendOptions');
              const hidden = opts.hidden;
              opts.click();
              await new Promise(r => setTimeout(r, 40));
              document.getElementById('promptSendCurrent').click();
              await new Promise(r => setTimeout(r, 400));
              return { optsHidden: hidden, inputAfter: input.value };
            })()"""
        )
        assert steer_res["optsHidden"] is False
        assert steer_res["inputAfter"] == ""
        steer_reqs = [r for r in requests_log if r["tail"] == "view/terminal/steer"]
        assert steer_reqs
        assert steer_reqs[-1]["steer"] == "1"
        assert steer_reqs[-1]["mobile_steer"] == "1"
        assert steer_reqs[-1]["body"]["text"] == "Steer this turn"

        # 5. Copy uses the remote address and leaves the current tab active.
        copy_check = cdp.eval(
            """(async () => {
              let copied = null;
              Object.defineProperty(navigator,'clipboard',{configurable:true,
                value:{writeText:async value=>{copied=value;}}});
              const row = document.querySelector('[data-peer-remote="1"][data-peer-party-key="v1:inst-b:3"]');
              row.querySelector('.name-copy').click();
              await Promise.resolve();
              return {
                copied,
                hasMailButton: Boolean(row.querySelector('[data-peer-action]')),
                activeStill: window.OC.activeAgent(),
              };
            })()"""
        )
        assert copy_check == {
            "copied": "Beta@host-b", "hasMailButton": False, "activeStill": "Alpha@host-b",
        }

        # 6. Offline / 503 handling: set relay offline, verify notice renders without crashing
        relay_state["offline_host_b"] = True
        offline_res = cdp.eval(
            """(async () => {
              await new Promise(r => setTimeout(r, 2700));
              const notice = document.querySelector('.remote-termhost.on .remote-terminal-notice');
              const badge = document.getElementById('scrBadge')?.textContent;
              return {
                noticeHidden: notice?.hidden,
                noticeText: notice?.textContent || '',
                badge,
              };
            })()"""
        )
        assert offline_res["noticeHidden"] is False
        assert "unavailable" in offline_res["noticeText"].lower()
        assert offline_res["badge"] == "offline"
    finally:
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        loop_holder["loop"].call_soon_threadsafe(loop_holder["loop"].stop)
        t.join(timeout=5)
        shutil.rmtree(user_dir, ignore_errors=True)


def test_peer_relay_spawn_allowlist_and_timeout():
    """Only the four spawn GETs and its POST are relayed, and only that POST
    waits for the launch readiness checks."""
    from types import SimpleNamespace
    import orrery_backend as ob

    def request(method, tail):
        return SimpleNamespace(
            raw_path=f"/telemetry/peer-relay/host-b/{tail}",
            method=method,
            match_info={"machine": "host-b", "tail": tail},
        )

    for tail in ("view/spawn", "view/spawn/dirs", "view/spawn/dir-search", "view/spawn/status"):
        assert ob._validate_peer_relay_target(request("GET", tail)) == ("host-b", tail)
        assert ob._validate_peer_relay_target(request("HEAD", tail)) == ("host-b", tail)
    assert ob._validate_peer_relay_target(request("POST", "view/spawn")) == ("host-b", "view/spawn")
    assert ob._validate_peer_relay_target(request("POST", "view/spawn/dirs")) is None
    assert ob._validate_peer_relay_target(request("GET", "view/spawn-extra")) is None
    assert ob.peer_relay_timeout("POST", "view/spawn") == 100
    assert ob.peer_relay_timeout("GET", "view/spawn") == 35
    assert ob.peer_relay_timeout("POST", "view/spawn/status") == 35
    assert ob.peer_relay_timeout("POST", "view/terminal/commit") == 35
