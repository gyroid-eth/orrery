"""Exit accepts the Mail identity the roster actually carries.

The roster reports a hyphenated UUID for every agent.  Exit used to require
a bare 32-hex value, refused the real one before any Telemetry write, and the
refusal never reached the ``[orrery action] exit`` audit line.

Run from bridge/: ``python -m pytest tests/test_exit_mail_identity.py``.
"""
import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from mobile_session import MobileSessions
from session_actions import ACTIONS_KEY, SessionActions, _desktop_ref, desktop_exit

MAIL_INSTANCE = "3f2b8c1a-9d4e-4b7a-8c5f-2a6d9e0b1c7d"
MAIL_AGENT_ID = 17
LAUNCH = "b" * 64
SCOPE = ("owner@example.test", "a" * 32)
HARNESSES = ("claude-code", "codex", "dsh", "hermes", "antigravity",
             "antigravity-cli", "antigravity-agent", "agy")


def row(program="codex", *, category="agent", running=True):
    return {
        "name": "FixtureAgent", "category": category, "running": running,
        "program": program, "harness_kind": program, "parent_state": "child",
        "history_session_id": "fixture-history", "history_binding": "bound",
        "session_action_revision": LAUNCH if running else None,
        "mail_instance_id": MAIL_INSTANCE, "mail_agent_id": MAIL_AGENT_ID,
    }


def identity(name="FixtureAgent"):
    return {"session": name, "mail_instance_id": MAIL_INSTANCE,
            "mail_agent_id": MAIL_AGENT_ID}


def dashboard_for(original):
    writes = []

    async def dashboard(path, payload=None, *, timeout):
        if path in ("/api/agents", "/api/agents?scope=live"):
            gone = any(one == "/api/exit" for one, _ in writes)
            return {"agents": [{**original, "running": False, "category": "gone"}
                               if gone else original]}
        if path == "/api/version":
            return {"api": 75, "session_action_revision": True}
        writes.append((path, payload))
        return {"ok": True}

    return dashboard, writes


async def desktop(body, *, fresh, audit=None):
    original = row("codex")
    dashboard, writes = dashboard_for(original)
    app = web.Application()
    app[ACTIONS_KEY] = SessionActions(dashboard, fresh=fresh, audit=audit)
    app.router.add_post("/api/exit", desktop_exit)
    async with TestClient(TestServer(app)) as client:
        response = await client.post("/api/exit", json=body)
        return response.status, await response.json(), writes


async def phone(*, fresh, program="codex"):
    original = row(program)
    dashboard, writes = dashboard_for(original)
    actions = SessionActions(dashboard, fresh=fresh)
    mobile = MobileSessions(actions, lambda: True)
    view = await mobile.request(
        dict(action="view", name="FixtureAgent", mail_instance_id=MAIL_INSTANCE,
             mail_agent_id=MAIL_AGENT_ID), SCOPE)
    assert view["ok"] is True and view["can_exit"] is True
    result = await mobile.request(dict(action="exit", ticket=view["ticket"]), SCOPE)
    return result, writes


@pytest.mark.parametrize("value", [
    "a" * 32, MAIL_INSTANCE, "01234567-89ab-cdef-0123-456789abcdef",
])
def test_the_exit_identity_accepts_both_known_shapes(value):
    assert _desktop_ref(dict(mail_instance_id=value, mail_agent_id=1)) == {
        "mail_instance_id": value, "mail_agent_id": 1}


@pytest.mark.parametrize("value", [
    "", "a" * 31, "a" * 33, MAIL_INSTANCE.replace("-", "", 1),
    "3f2b8c1a-9d4e-4b7a-8c5f-2a6d9e0b1c7", "3f2b8c1a-9d4e-4b7a-8c5f-2a6d9e0b1c7d0",
    "3F2B8C1A-9D4E-4B7A-8C5F-2A6D9E0B1C7D", "not-an-instance",
])
def test_the_exit_identity_still_refuses_other_shapes(value):
    with pytest.raises(ValueError, match="Invalid Mail identity"):
        _desktop_ref(dict(mail_instance_id=value, mail_agent_id=1))


@pytest.mark.parametrize("program", HARNESSES)
@pytest.mark.parametrize("fresh", [False, True], ids=["legacy", "fresh"])
@pytest.mark.parametrize("entry", ["roster", "embedded"])
def test_both_cockpit_entries_reach_exit_for_every_harness(program, fresh, entry):
    async def run():
        original = row(program)
        dashboard, writes = dashboard_for(original)
        audit = []
        app = web.Application()
        app[ACTIONS_KEY] = SessionActions(dashboard, fresh=fresh, audit=lambda *args: audit.append(args))
        app.router.add_post("/api/exit", desktop_exit)
        # Both entries send the same sessionExitBody: the embedded dashboard's
        # own {session} plus the identity merged by observeNetworkExits.
        body = (identity() if entry == "roster"
                else {"session": "FixtureAgent", **identity("FixtureAgent")})
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/api/exit", json=body)
            answer = await response.json()
        assert response.status == 200 and answer["ok"] is True
        assert [path for path, _ in writes] == ["/api/exit"]
        assert writes[0][1]["session"] == "FixtureAgent"
        if fresh:
            assert writes[0][1]["mail_instance_id"] == MAIL_INSTANCE
            assert writes[0][1]["mail_agent_id"] == MAIL_AGENT_ID
        assert audit == [("exit", "FixtureAgent", "accepted", None)]
    asyncio.run(run())


@pytest.mark.parametrize("program", HARNESSES)
@pytest.mark.parametrize("fresh", [False, True], ids=["legacy", "fresh"])
def test_the_phone_reader_reaches_exit_for_every_harness(program, fresh):
    result, writes = asyncio.run(phone(fresh=fresh, program=program))
    assert result["ok"] is True and result["result"] == "exited"
    assert [path for path, _ in writes] == ["/api/exit"]
    assert writes[0][1]["session"] == "FixtureAgent"
    if fresh:
        assert writes[0][1]["mail_instance_id"] == MAIL_INSTANCE


def test_antigravity_noninteractive_finished_row_is_still_exitable():
    async def run():
        original = {**row("antigravity-agent", category="finished", running=False),
                    "session_action_revision": LAUNCH}
        dashboard, writes = dashboard_for(original)
        app = web.Application()
        app[ACTIONS_KEY] = SessionActions(dashboard, audit=lambda *args: None)
        app.router.add_post("/api/exit", desktop_exit)
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/api/exit", json=identity())
        assert response.status == 200
        assert [path for path, _ in writes] == ["/api/exit"]
    asyncio.run(run())


def test_an_unavailable_exit_is_also_audited():
    audit = []

    async def run():
        original = {**row("codex"), "category": "retired", "running": False}
        dashboard, writes = dashboard_for(original)
        actions = SessionActions(dashboard, audit=lambda *args: audit.append(args))
        result = await actions.run("FixtureAgent", "exit")
        assert result["ok"] is False and result["stage"] == "check"
        assert writes == []
    asyncio.run(run())
    assert audit == [("exit", "FixtureAgent", "refused",
                      "Exit is unavailable for this session")]


def test_a_refused_exit_reaches_the_audit_line_with_its_reason(capsys):
    from orrery_backend import log_agent_action

    async def run():
        status, body, writes = await desktop(
            {"session": "FixtureAgent", "mail_instance_id": "not-an-instance",
             "mail_agent_id": MAIL_AGENT_ID}, fresh=False, audit=log_agent_action)
        assert status == 409 and body["error"] == "Invalid Mail identity"
        assert writes == []
    asyncio.run(run())
    record = json.loads(capsys.readouterr().err.removeprefix("[orrery action] "))
    assert record == {"operation": "exit", "recipient": "FixtureAgent",
                      "status": "refused", "confirmed": False,
                      "reason": "Invalid Mail identity"}


@pytest.mark.parametrize("prefer,stale,busy", [
    (True, False, False), (False, False, False), (True, True, False), (True, False, True),
])
def test_desktop_exit_delivery_and_stop_are_distinct(prefer, stale, busy):
    async def run():
        calls = []
        changes = []

        async def dashboard(path, payload=None, *, timeout):
            calls.append(path)
            if payload is None:
                return {"agents": [row()] if len(calls) == 1 else []}
            assert payload == {"session": "FixtureAgent", "expected_start": LAUNCH}
            return {"ok": False, "error": "Working"} if busy else {"ok": True}

        app = web.Application()
        app[ACTIONS_KEY] = SessionActions(dashboard, on_session_change=lambda name, **kw: changes.append(kw))
        app.router.add_post("/api/exit", desktop_exit)
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/api/exit", headers={"Prefer": "respond-async"} if prefer else {},
                                         json={"session": "FixtureAgent", "expected_start": "c"*64 if stale else LAUNCH})
            result = await response.json()
        assert calls[0] == "/api/agents?scope=live"
        assert calls.count("/api/exit") == (0 if stale else 1)
        if stale or busy:
            assert not result["ok"] and result["stage"] == ("check" if stale else "exit")
        elif prefer:
            assert len(calls) == 2 and result["result"] == "sent" and result["stopped"] is False
            assert changes[-1]["pending"] is True
        else:
            assert calls[2:] == ["/api/agents?scope=live", "/api/agents"]
            assert result["result"] == "exited" and result["stopped"] is True
    asyncio.run(run())


def test_fast_exit_is_audited_once_and_blocks_repeats_until_expiry(capsys):
    from orrery_backend import log_agent_action
    from session_actions import dashboard_request

    async def run():
        writes = []

        async def send(request):
            writes.append(await request.json())
            return web.json_response({"ok": True, "actions": ["exit-sent"]})

        upstream = web.Application()
        upstream.router.add_post("/api/exit", send)
        async with TestClient(TestServer(upstream)) as client:
            async def dashboard(path, payload=None, *, timeout):
                if payload is None:
                    return {"agents": [row()]}
                return await dashboard_request(client.session, str(client.make_url("/")).rstrip("/"),
                                               log_agent_action, path, payload, timeout=timeout)

            service = SessionActions(dashboard, audit=log_agent_action)
            name = "FixtureAgent"
            assert (await service.run(name, "exit", wait_for_exit=False))["result"] == "sent"
            for wait in (True, False):
                repeat = await service.run(name, "exit", wait_for_exit=wait)
                assert not repeat["ok"] and repeat["error"] == "Exit was already requested"
            assert len(writes) == 1
            service.recent[name] = (0, service.recent[name][1])
            assert (await service.run(name, "exit", wait_for_exit=False))["ok"]
            assert len(writes) == 2

    asyncio.run(run())
    records = [json.loads(line.removeprefix("[orrery action] ")) for line in capsys.readouterr().err.splitlines()]
    assert [item["status"] for item in records] == ["sent", "refused", "refused", "sent"]
    assert all(item["confirmed"] is False for item in records)


def test_fast_exit_after_external_resume_targets_the_new_launch():
    async def run():
        current = row()
        writes = []

        async def dashboard(path, payload=None, *, timeout):
            if payload is None:
                return {"agents": [current.copy()]}
            assert path == "/api/exit"
            writes.append(payload["expected_start"])
            return {"ok": True}

        service = SessionActions(dashboard)
        name = current["name"]
        assert (await service.run(name, "exit", wait_for_exit=False))["ok"]
        # Resume outside this coordinator leaves the previous send in recent.
        current["session_action_revision"] = "c" * 64
        assert (await service.run(name, "exit", wait_for_exit=False))["ok"]
        repeat = await service.run(name, "exit", wait_for_exit=False)
        assert not repeat["ok"] and repeat["error"] == "Exit was already requested"
        assert writes == [LAUNCH, current["session_action_revision"]]

    asyncio.run(run())
