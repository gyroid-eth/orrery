"""Cockpit Mail reads follow the dashboard's scope_mode.

Project scope keeps the historical human key. Instance scope has no key at
all: the one project row is the scope, and a database that holds two projects
is refused instead of blended. A dashboard that does not answer scope_mode is
the older project behaviour.
"""
from __future__ import annotations

import asyncio
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

INSTANCE = "a" * 32
OTHER_INSTANCE = "b" * 32

import pytest
from aiohttp import ClientSession, web

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))
import orrery_backend as ob  # noqa: E402

SCHEMA = """
CREATE TABLE projects (id INTEGER PRIMARY KEY, human_key TEXT NOT NULL);
CREATE TABLE agents (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, sender_id INTEGER NOT NULL,
    created_ts TEXT NOT NULL, subject TEXT, body_md TEXT, importance TEXT, thread_id TEXT
);
CREATE TABLE message_recipients (message_id INTEGER, agent_id INTEGER, kind TEXT);
"""


def make_db(path: Path, projects: list[tuple[int, str]], *, instance_scope=False) -> None:
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA)
    for project_id, key in projects:
        connection.execute("INSERT INTO projects VALUES (?,?)", (project_id, key))
        connection.execute("INSERT INTO agents VALUES (?,?)", (project_id, "sender"))
        connection.execute(
            "INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)",
            (project_id * 10, project_id, project_id, "2026-11-30T00:00:00Z",
             f"subject-{project_id}", f"body-{project_id}", "normal", "thread-1"),
        )
        connection.execute("INSERT INTO message_recipients VALUES (?,?,?)",
                           (project_id * 10, project_id, "to"))
    if instance_scope:
        connection.executescript("""
            CREATE TABLE mail_instances (id INTEGER PRIMARY KEY, instance_id TEXT);
            CREATE TABLE namespace_metadata (key TEXT PRIMARY KEY, value TEXT);
        """)
        connection.execute("INSERT INTO mail_instances VALUES (1, ?)", (INSTANCE,))
        connection.execute("INSERT INTO namespace_metadata VALUES ('scope_mode', 'instance')")
    connection.commit()
    connection.close()


class Dashboard:
    """A stand-in /api/version; `fail_times` covers a lost first answer."""

    def __init__(self, payload=None, *, fail_times: int = 0):
        self.payload = payload if payload is not None else {"api": 58}
        self.fail_times = fail_times
        self.hits = 0

    async def version(self, request):
        self.hits += 1
        if self.hits <= self.fail_times:
            return web.json_response({"error": "offline"}, status=503)
        return web.json_response(self.payload)


async def serve(monkeypatch, tmp_path, projects, payload, *, key, call, fail_times=0):
    db = tmp_path / f"mail-{uuid4().hex}.sqlite3"
    make_db(db, projects, instance_scope=ob.parse_scope_mode(payload) == "instance")
    monkeypatch.setattr(ob, "MAIL_DB", db)
    monkeypatch.setattr(ob, "MAIL_PROJECT_KEY", key)
    if isinstance(payload, dict) and payload.get("scope_mode") == "instance":
        payload = {"mail_instance_id": INSTANCE, **payload}
    dashboard = Dashboard(payload, fail_times=fail_times)
    dashboard_app = web.Application()
    dashboard_app.router.add_get("/api/version", dashboard.version)
    dashboard_runner = web.AppRunner(dashboard_app)
    await dashboard_runner.setup()
    dashboard_site = web.TCPSite(dashboard_runner, "127.0.0.1", 0)
    await dashboard_site.start()
    port = dashboard_site._server.sockets[0].getsockname()[1]
    monkeypatch.setattr(ob, "DASHBOARD_URL", f"http://127.0.0.1:{port}")

    app = web.Application()
    app[ob.HTTP_SESSION_KEY] = ClientSession()
    app[ob.DASHBOARD_SCOPE_KEY] = {}
    app.router.add_get("/recent", ob.serve_mail_recent)
    app.router.add_get("/message", ob.serve_mail_message)
    app.router.add_get("/thread", ob.serve_mail_thread)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = "http://127.0.0.1:" + str(site._server.sockets[0].getsockname()[1])
    try:
        async with ClientSession() as browser:
            return await call(browser, base), dashboard
    finally:
        await app[ob.HTTP_SESSION_KEY].close()
        await runner.cleanup()
        await dashboard_runner.cleanup()


def test_project_scope_keeps_the_human_key_and_still_requires_one(monkeypatch, tmp_path):
    async def recent(browser, base):
        async with browser.get(base + "/recent") as response:
            assert response.status == 200
            return await response.json()

    payload, _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(1, "key-a"), (2, "key-b")], {"api": 58},
        key="key-b", call=recent))
    assert [m["subject"] for m in payload["messages"]] == ["subject-2"]

    payload, _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(1, "key-a")], {"api": 58}, key=None, call=recent))
    assert payload == {"ok": False, "error": "project key not configured", "messages": []}


def test_instance_scope_reads_the_only_project_without_any_key(monkeypatch, tmp_path):
    async def read(browser, base):
        async with browser.get(base + "/recent") as response:
            recent = await response.json()
        async with browser.get(base + "/message?id=70") as response:
            message = await response.json()
        async with browser.get(base + "/thread?thread_id=thread-1") as response:
            thread = await response.json()
        return recent, message, thread

    # Neither a missing key nor a key renamed away may pick the scope: the one
    # project row does.
    for key in (None, "retired-key"):
        (recent, message, thread), _ = asyncio.run(serve(
            monkeypatch, tmp_path, [(7, "renamed-key")],
            {"api": 59, "scope_mode": "instance"}, key=key, call=read))
        assert [m["subject"] for m in recent["messages"]] == ["subject-7"]
        assert message["message"]["body_md"] == "body-7"
        assert [m["subject"] for m in thread["messages"]] == ["subject-7"]


def test_instance_scope_refuses_a_database_with_two_projects(monkeypatch, tmp_path):
    async def read(browser, base):
        async with browser.get(base + "/recent") as response:
            return response.status, await response.json()

    (status, payload), _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(1, "a"), (2, "b")], {"scope_mode": "instance"},
        key=None, call=read))
    assert status == 409 and payload["error"] == "scope_not_single_project"


def test_scope_answer_is_cached_for_a_minute(monkeypatch, tmp_path):
    async def read(browser, base):
        for _ in range(3):
            async with browser.get(base + "/recent") as response:
                assert response.status == 200
                await response.json()

    _, dashboard = asyncio.run(serve(
        monkeypatch, tmp_path, [(1, "a")], {"scope_mode": "instance"}, key=None, call=read))
    assert dashboard.hits == 1


def test_a_lost_version_answer_reads_as_project_and_is_retried(monkeypatch, tmp_path):
    async def read(browser, base):
        results = []
        for _ in range(2):
            async with browser.get(base + "/recent") as response:
                results.append((response.status, await response.json()))
        return results

    # The first answer is lost: that read keeps the historical behaviour (no
    # key set, so it refuses) and the next one asks again and reads instance.
    results, dashboard = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "a")], {"scope_mode": "instance"},
        key=None, call=read, fail_times=1))
    assert results[0][1]["error"] == "project key not configured"
    assert results[1][0] == 200 and results[1][1]["ok"] is True
    assert dashboard.hits == 2


def test_parse_scope_mode_never_invents_instance():
    assert ob.parse_scope_mode({"scope_mode": "instance"}) == "instance"
    for value in ({"scope_mode": "project"}, {"api": 58}, {}, None, {"scope_mode": 1}, []):
        assert ob.parse_scope_mode(value) == "project"


def test_instance_scope_rejects_other_mail_database(monkeypatch, tmp_path):
    async def read(browser, base):
        results = []
        for route in ("/recent", "/message?id=70", "/thread?thread_id=thread-1"):
            async with browser.get(base + route) as response:
                results.append((response.status, await response.json()))
        return results
    results, _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "unrelated")],
        {"scope_mode": "instance", "mail_instance_id": OTHER_INSTANCE},
        key="my-project", call=read))
    assert all(status == 503 and body["error"] == "mail_instance_scope_unavailable" for status, body in results)


def test_instance_scope_rejects_missing_identity(monkeypatch, tmp_path):
    async def read(browser, base):
        async with browser.get(base + "/recent") as response:
            return response.status, await response.json()
    (status, body), _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "unrelated")],
        {"scope_mode": "instance", "mail_instance_id": None},
        key="my-project", call=read))
    assert status == 503 and body["error"] == "mail_instance_scope_unavailable"


def test_cached_instance_scope_refuses_rolled_back_project_database(monkeypatch, tmp_path):
    async def read(browser, base):
        async with browser.get(base + "/recent") as response:
            assert response.status == 200
        with sqlite3.connect(ob.MAIL_DB) as db:
            db.execute("UPDATE namespace_metadata SET value='project' WHERE key='scope_mode'")
        async with browser.get(base + "/recent") as response:
            return response.status, await response.json()
    (status, body), dashboard = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "unrelated")],
        {"scope_mode": "instance"}, key="my-project", call=read))
    assert dashboard.hits == 1
    assert status == 503 and body["error"] == "mail_instance_scope_unavailable"


def test_instance_scope_rejects_legacy_schema(monkeypatch, tmp_path):
    async def read(browser, base):
        with sqlite3.connect(ob.MAIL_DB) as db:
            db.execute("DROP TABLE namespace_metadata")
        async with browser.get(base + "/recent") as response:
            return response.status, await response.json()
    (status, body), _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "unrelated")],
        {"scope_mode": "instance"}, key="my-project", call=read))
    assert status == 503 and body["error"] == "mail_instance_scope_unavailable"


REFUSED = (503, {"error": "mail_instance_scope_unavailable"})
RESTARTING = (503, {"error": "offline"})


@pytest.mark.parametrize("answers, statuses", [
    # Only a dashboard that names the project scope lets the configured key choose the reads.
    ([REFUSED, RESTARTING, (200, {"api": 58})], [503, 503, 200]),
    ([(200, {"scope_mode": "instance", "mail_instance_id": OTHER_INSTANCE}), RESTARTING], [503, 503]),
    ([(200, {"scope_mode": "instance", "mail_instance_id": INSTANCE}), RESTARTING], [200, 200]),
], ids=["refused", "other-instance", "same-instance"])
def test_instance_scope_never_falls_back_to_the_configured_key(monkeypatch, tmp_path, answers, statuses):
    current = []

    async def version(self, request):
        status, payload = current[-1]
        return web.json_response(payload, status=status)

    async def read(browser, base):
        seen = []
        for answer in answers:
            current.append(answer)
            for route in ("/recent", "/message?id=70", "/thread?thread_id=thread-1"):
                async with browser.get(base + route) as response:
                    seen.append(response.status)
        return seen

    monkeypatch.setattr(Dashboard, "version", version)
    monkeypatch.setattr(ob, "DASHBOARD_SCOPE_SECONDS", 0)
    seen, _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "configured-key")], {"scope_mode": "instance"},
        key="configured-key", call=read))
    assert seen == [status for status in statuses for _ in range(3)]


def test_an_answer_asked_for_before_a_refusal_does_not_reopen_the_mail(monkeypatch, tmp_path):
    asked, release = asyncio.Event(), asyncio.Event()

    async def version(self, request):
        self.hits += 1
        if self.hits == 1:
            asked.set()
            await release.wait()
            return web.json_response({"scope_mode": "instance", "mail_instance_id": INSTANCE})
        status, payload = REFUSED if self.hits == 2 else RESTARTING
        return web.json_response(payload, status=status)

    async def read(browser, base):
        async def recent():
            async with browser.get(base + "/recent") as response:
                return response.status

        early = asyncio.create_task(recent())
        await asked.wait()
        refused = await recent()
        release.set()
        return [refused, await early, await recent()]

    monkeypatch.setattr(Dashboard, "version", version)
    seen, _ = asyncio.run(serve(
        monkeypatch, tmp_path, [(7, "configured-key")], {"scope_mode": "instance"},
        key="configured-key", call=read))
    assert seen == [503, 503, 503]
