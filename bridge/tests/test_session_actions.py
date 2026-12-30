import asyncio
import json

import pytest
from aiohttp import test_utils, web

from test_mobile_session import LAUNCH, NAME, PHONE_ID, ROSTER_ID, ROW, SCOPE, roster_row
from mobile_session import MobileSessions
from session_actions import ACTIONS_KEY, STOP_UNCONFIRMED, SessionActions, _http_result, dashboard_request, desktop_exit


def test_live_lookup_and_unsupported_scope_fallback():
    async def run():
        calls = []
        row = roster_row(running=True)
        async def dashboard(path, payload=None, *, timeout):
            calls.append(path)
            if path.endswith("?scope=live"):
                return {"scope": "live", "agents": [row]}
            return {"agents": [row]}
        actions = SessionActions(dashboard)
        assert await actions.row(NAME, {}, live=True) == row
        assert calls == ["/api/agents?scope=live"]

        async def older(path, payload=None, *, timeout):
            calls.append(path)
            if path.endswith("?scope=live"):
                raise ValueError("unsupported query")
            return {"agents": [row]}
        calls.clear()
        actions.dashboard = older
        ref = dict(mail_instance_id=PHONE_ID, mail_agent_id=17)
        assert await actions.row(NAME, ref, live=True) == row
        assert calls == ["/api/agents?scope=live", ROW]
        row["mail_instance_id"] = PHONE_ID + "-"
        assert await actions.row(NAME, ref) is None
        row.update(mail_instance_id=ROSTER_ID, mail_agent_id=True)
        assert await actions.row(NAME, dict(ref, mail_agent_id=1)) is None
    asyncio.run(run())


def test_legacy_exit_polls_live_and_confirms_finished_in_full_roster(monkeypatch):
    monkeypatch.setattr("session_actions.WAIT_STEP", 0)
    async def run():
        original = roster_row(running=True)
        finished = {**original, "running": False, "category": "finished"}
        gone = {**original, "running": False, "category": "gone"}
        calls = []
        async def dashboard(path, payload=None, *, timeout):
            calls.append(path)
            if path.endswith("?scope=live"):
                return {"scope": "live", "agents": [original] if calls.count(path) <= 2 else []}
            return {"agents": [finished if calls.count(path) == 1 else gone]}
        result = await SessionActions(dashboard)._wait_stopped(original, {}, False)
        assert result == gone
        assert calls == ["/api/agents?scope=live"] * 3 + [ROW] + [
            "/api/agents?scope=live", ROW]
    asyncio.run(run())


def test_exit_is_confirmed_only_after_the_terminal_closes(monkeypatch):
    """Telemetry shows a retired agent as an idle terminal until its clean-up ends."""
    monkeypatch.setattr("session_actions.WAIT_STEP", 0)
    async def run():
        original = roster_row(running=True)
        closing = {**original, "running": False, "category": "idle", "session_action_revision": None}
        retired = {**closing, "category": "retired"}
        for live in ([closing], []):  # Whether or not the live roster still has it.
            reads = []
            async def dashboard(path, payload=None, *, timeout):
                reads.append(path)
                if path.endswith("?scope=live"):
                    return {"scope": "live", "agents": live if len(reads) < 6 else []}
                return {"agents": [closing if len(reads) < 6 else retired]}
            assert await SessionActions(dashboard)._wait_stopped(original, {}, False) == retired
    asyncio.run(run())


def slow_roster(calls, *, running=True, everyone=False, instance=ROSTER_ID):
    """Telemetry where a read of the whole roster never answers in time, and one agent's row does."""
    async def dashboard(path, payload=None, *, timeout):
        nonlocal running
        calls.append(path if payload is None or not payload.get("check_only") else path + ":check")
        row = dict(roster_row(running=running), resume_capability="ready", mail_instance_id=instance, effort_live=True)
        if path == "/api/agents?scope=live":
            return {"scope": "live", "agents": [row] if running else []}
        if path == ROW:
            others = [dict(row, name=other, running=True, category="agent") for other in ("Another", NAME + "2")]
            return {"agents": [*others, row] if everyone else [row], **({} if everyone else {"name": NAME})}
        if path == "/api/version":
            return {"api": 85, "session_action_revision": True, "resume_target_proof": True}
        if path == "/api/exit":
            running = False
            return {"ok": True, "actions": ["exit-sent"]}
        if path == "/api/jump":
            if "effort" in payload:
                return {"ok": True, "result": "effort", "value": payload["effort"]}
            return {"ok": True, "action": "validated" if payload.get("check_only") else "resumed", "tools_changed": True}
        assert path == "/api/agents"
        raise TimeoutError
    return dashboard


@pytest.fixture
def short_wait(monkeypatch):
    monkeypatch.setattr("session_actions.WAIT_SECONDS", 0.2)
    monkeypatch.setattr("session_actions.WAIT_STEP", 0.01)
    monkeypatch.setattr("session_actions.SETTLE_SECONDS", 0.2)


@pytest.mark.parametrize("everyone", [False, True], ids=["one-row", "older-telemetry"])
@pytest.mark.parametrize("phone", [False, True])
def test_permission_change_resumes_the_agent_while_the_whole_roster_is_slow(short_wait, phone, everyone):
    async def run():
        calls = []
        actions = SessionActions(slow_roster(calls, everyone=everyone))
        if phone:
            mobile = MobileSessions(actions, lambda: True)
            view = await mobile.request(dict(action="view", name=NAME, mail_instance_id=PHONE_ID, mail_agent_id=17), SCOPE)
            assert view["ok"], view
            result = await mobile.request(dict(action="computer_use", value="view", ticket=view["ticket"]), SCOPE)
        else:
            result = await actions.run(NAME, "computer_use", "view", api=85,
                                       desktop_expected={"session_action_revision": LAUNCH})
        assert result["ok"] and result["result"] == "restarted", result
        assert [path for path in calls if path.startswith(("/api/exit", "/api/jump"))] == [
            "/api/jump:check", "/api/exit", "/api/jump"]
    asyncio.run(run())


@pytest.mark.parametrize("instance,phone", [(ROSTER_ID, PHONE_ID), (PHONE_ID, ROSTER_ID)])
@pytest.mark.parametrize("action,value,result", [("effort", "high", "effort"), ("browser_mode", "temporary", "restarted")])
def test_phone_session_identity(short_wait, instance, phone, action, value, result):
    async def run():
        calls = []
        actions = SessionActions(slow_roster(calls, instance=instance))
        mobile = MobileSessions(actions, lambda: True)
        view = dict(action="view", name=NAME, mail_instance_id=phone, mail_agent_id=17)
        for wrong in (dict(mail_instance_id="f"*32), dict(mail_agent_id=18)):
            assert not (await mobile.request({**view, **wrong}, SCOPE))["ok"]
        review = await mobile.request(view, SCOPE)
        assert review["ok"], review
        # The live and single-agent feeds can spell the same ID differently.
        if action == "browser_mode":
            actions.dashboard = slow_roster(calls, instance=phone)
        changed = await mobile.request(dict(action=action, value=value, ticket=review["ticket"]), SCOPE)
        assert changed["ok"] and changed["result"] == result, changed
        assert calls[-1] == "/api/jump"
    asyncio.run(run())


UNFINISHED = "The resume configuration or Mail restoration could not be completed safely."


def closing_roster(calls, then, *, harness="claude", early=3):
    """Telemetry that says a just retired agent cannot be resumed, `early` times, and then `then`."""
    reads = 0

    async def dashboard(path, payload=None, *, timeout):
        nonlocal reads
        if path == "/api/version":
            return {"api": 85, "session_action_revision": True}
        if path != ROW:
            calls.append(path + ":check" if payload.get("check_only") else path)
            return {"ok": True, "action": "validated" if payload.get("check_only") else "resumed", "tools_changed": True}
        if "/api/exit" not in calls:
            return {"agents": [dict(roster_row(harness), permission_batch=True)]}
        reads += 1
        row = dict(roster_row(harness, running=False), category="retired", permission_batch=True)
        if reads > early:
            return {"agents": [then(row)]}
        return {"agents": [refused(row)]}
    return dashboard


def refused(row):
    controls = {key: {**control, "can_change": False, "action": None, "change_reason": UNFINISHED}
                for key, control in row["permission_controls"].items()}
    return {key: value for key, value in {**row, "permission_controls": controls}.items() if key != "permission_batch"}


@pytest.mark.parametrize("harness", ["claude", "codex", "antigravity", "dsh", "hermes"])
@pytest.mark.parametrize("action,value", [
    ("computer_use", "view"), ("permissions", {"computer_use": "view", "browser_mode": "temporary"})])
def test_permission_change_waits_until_a_retired_agent_can_be_resumed(short_wait, harness, action, value):
    async def run():
        calls = []
        actions = SessionActions(closing_roster(calls, lambda row: row, harness=harness))
        result = await actions.run(NAME, action, value, api=85)
        assert result["ok"] and result["result"] == "restarted", result
        assert calls == ["/api/jump:check", "/api/exit", "/api/jump"]
    asyncio.run(run())


def test_permission_change_still_refuses_an_agent_that_cannot_be_resumed(short_wait):
    async def run():
        calls = []
        result = await SessionActions(closing_roster(calls, refused)).run(NAME, "computer_use", "view", api=85)
        assert result == dict(ok=False, error=UNFINISHED, stage="resume", stopped=True, resume_confirmation_pending=False)
        assert calls == ["/api/jump:check", "/api/exit"]
    asyncio.run(run())


@pytest.mark.parametrize("change", [
    {"running": True, "category": "agent", "session_action_revision": "c" * 64},
    {"history_session_id": "another-history"}, {"mail_agent_id": 7}], ids=["launch", "conversation", "identity"])
def test_permission_change_leaves_an_agent_that_changed_while_it_waited(short_wait, change):
    async def run():
        calls = []
        result = await SessionActions(closing_roster(calls, lambda row: {**row, **change})).run(
            NAME, "computer_use", "view", api=85)
        assert not result["ok"] and "changed" in result["error"], result
        assert calls == ["/api/jump:check", "/api/exit"]
    asyncio.run(run())


def test_permission_change_does_not_resume_after_the_phone_is_turned_off(short_wait):
    async def run():
        calls, allowed = [], True

        def revoke(row):
            nonlocal allowed
            allowed = False
            return row
        result = await SessionActions(closing_roster(calls, revoke)).run(
            NAME, "computer_use", "view", api=85, authorized=lambda: allowed)
        assert result["stopped"] is True and "turned off" in result["error"], result
        assert calls == ["/api/jump:check", "/api/exit"]
    asyncio.run(run())


def test_reboot_gets_its_confirmed_stop_while_the_whole_roster_is_slow(short_wait):
    async def run():
        app = web.Application()
        app[ACTIONS_KEY] = SessionActions(slow_roster([]))
        app.router.add_post("/api/exit", desktop_exit)
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            response = await client.post("/api/exit", json={"session": NAME, "expected_start": LAUNCH})
            result = await response.json()
        assert result["ok"] and result["stopped"] is True  # Reboot resumes only after this.
    asyncio.run(run())


def test_phone_exits_and_resumes_while_the_whole_roster_is_slow(short_wait):
    async def run():
        mobile = MobileSessions(SessionActions(slow_roster([])), lambda: True)
        view = await mobile.request(dict(action="view", name=NAME), SCOPE)
        assert (await mobile.request(dict(action="exit", ticket=view["ticket"]), SCOPE))["result"] == "exited"
        view = await mobile.request(dict(action="view", name=NAME, resume=True), SCOPE)
        assert (await mobile.request(dict(action="resume", ticket=view["ticket"]), SCOPE))["result"] == "resumed"
    asyncio.run(run())


def test_an_unconfirmed_stop_says_that_resume_brings_the_agent_back(short_wait):
    async def run():
        telemetry, sent = slow_roster([]), False

        async def dashboard(path, payload=None, *, timeout):
            nonlocal sent
            if sent and path.startswith("/api/agents"):
                raise TimeoutError
            sent = sent or path == "/api/exit"
            return await telemetry(path, payload, timeout=timeout)

        result = await SessionActions(dashboard).run(NAME, "computer_use", "view", api=85)
        assert not result["ok"] and result["stage"] == "wait" and result["error"] == STOP_UNCONFIRMED
        assert "may already be stopped" in STOP_UNCONFIRMED and "use Resume" in STOP_UNCONFIRMED
    asyncio.run(run())


@pytest.mark.parametrize("advertised", [False, True])
@pytest.mark.parametrize("action", ["exit", "computer_use"])
def test_api_61_requires_launch_proof_only_with_the_session_capability(advertised, action):
    async def run():
        writes = []

        async def dashboard(path, payload=None, *, timeout):
            if path == "/api/version":
                return {"api": 61, **(
                    {"session_action_revision": True} if advertised else {}
                )}
            if path in (ROW, "/api/agents?scope=live"):
                row = roster_row(running=not any(path == "/api/exit" for path, _ in writes))
                row.pop("session_action_revision", None)
                return {"agents": [row]}
            writes.append((path, payload))
            if path == "/api/exit":
                return {"ok": True}
            if payload.get("check_only"):
                return {"ok": True, "action": "validated"}
            return {"ok": True, "action": "resumed", "tools_changed": True}

        actions = SessionActions(dashboard)
        value = None if action == "exit" else "control"
        result = await actions.run(NAME, action, value, api=61, desktop_expected={"running": True})
        if advertised:
            assert not result["ok"] and writes == []
        else:
            assert result["ok"]
            paths = ["/api/exit"] if action == "exit" else ["/api/jump", "/api/exit", "/api/jump"]
            assert [path for path, _ in writes] == paths
            assert all("expected_start" not in payload for _, payload in writes)

    asyncio.run(run())


@pytest.mark.parametrize("first", ["desktop", "phone"])
def test_desktop_and_phone_share_exclusion_and_progress(first):
    async def run():
        entered_exit = asyncio.Event()
        allow_exit = asyncio.Event()
        writes = []

        async def dashboard(path, payload=None, *, timeout):
            if path in (ROW, "/api/agents?scope=live"):
                return {"agents":[roster_row(running=not allow_exit.is_set())]}
            writes.append((path, payload))
            assert path == "/api/exit"
            entered_exit.set()
            await allow_exit.wait()
            return {"ok":True}

        actions = SessionActions(dashboard)
        mobile = MobileSessions(actions, lambda: True)
        view = await mobile.request(dict(action="view", name=NAME), SCOPE)

        async def phone():
            return await mobile.request(dict(action="exit", ticket=view["ticket"]), SCOPE)

        async def desktop():
            return await actions.run(NAME, "exit", desktop_expected={"session_action_revision":LAUNCH})

        one, two = (desktop, phone) if first == "desktop" else (phone, desktop)
        task = asyncio.create_task(one())
        await asyncio.wait_for(entered_exit.wait(), 2)
        assert actions.progress()["active"] == {NAME:"exiting"}
        assert await mobile.request(dict(action="view", name=NAME), SCOPE) == {"ok":False,"error":"Exiting…"}
        competing = await two()
        assert competing["ok"] is False
        assert "already running" in competing["error"]
        assert writes == [("/api/exit", {"session":NAME, "expected_start":LAUNCH})]
        allow_exit.set()
        assert (await task)["ok"]
        assert actions.progress() == {"active":{}, "outcomes":{NAME:{"phase":"exiting","result":"exited"}}}
    asyncio.run(run())


def test_desktop_restart_announcement_is_queued_before_phone_can_stop_the_pane():
    async def run():
        announced = asyncio.Event()
        allow_announcement = asyncio.Event()
        events, writes = [], []
        async def publish(event):
            events.append(event)
            if event["state"] == "starting":
                announced.set()
                await allow_announcement.wait()

        async def dashboard(path, payload=None, *, timeout):
            if path in (ROW, "/api/agents?scope=live"):
                return {"agents":[roster_row(running="/api/exit" not in writes)]}
            writes.append(path)
            if path == "/api/exit":
                return {"ok":True}
            if payload.get("check_only"):
                return {"ok":True,"action":"validated"}
            return {"ok":True,"action":"resumed","tools_changed":True}

        mobile = MobileSessions(SessionActions(dashboard, announce_restart=publish), lambda: True)
        view = await mobile.request(dict(action="view", name=NAME), SCOPE)
        task = asyncio.create_task(mobile.request(dict(action="computer_use", value="control", ticket=view["ticket"]), SCOPE))
        await asyncio.wait_for(announced.wait(), 2)
        assert writes == ["/api/jump"]
        allow_announcement.set()
        assert (await task)["result"] == "restarted"
        assert writes == ["/api/jump", "/api/exit", "/api/jump"]
        assert [event["state"] for event in events] == ["starting", "finished"]
        assert events[0]["operation"] == events[1]["operation"]
        assert events[1]["result"] == "restarted"
    asyncio.run(run())


def test_speed_is_one_live_codex_write_for_the_observed_launch_only():
    async def run():
        writes, refusal = [], []
        row = dict(roster_row(running=True), effort_live=True, speed_live=True, speed="standard")

        async def dashboard(path, payload=None, *, timeout):
            if path in (ROW, "/api/agents?scope=live"):
                return {"agents": [row]}
            writes.append((path, payload))
            if refusal:
                return {"ok": False, "error_code": "speed_unavailable", "error": refusal[0]}
            return {"ok": True, "action": "speed", "value": payload["speed"], "pending": True}

        actions = SessionActions(dashboard)
        expected = {"session_action_revision": row["session_action_revision"]}
        for value in ("fast", "standard"):
            result = await actions.run(NAME, "speed", value, desktop_expected=expected)
            assert result == {"ok": True, "result": "speed", "value": value, "pending": True}
            assert writes.pop() == ("/api/jump", {"session": NAME, "speed": value,
                                                 "expected_start": row["session_action_revision"]})
        # Codex has no such speed: its reason reaches the caller unchanged.
        refusal.append("Codex did not switch: speed 'fast' is unavailable for this model")
        refused = await actions.run(NAME, "speed", "fast", desktop_expected=expected)
        assert not refused["ok"] and refused["error"] == refusal[0]
        writes.clear()
        for change in ({"speed_live": False}, {"harness_kind": "claude", "speed_live": None},
                       {"session_action_revision": "c" * 64}):
            original = row.copy()
            row.update(change)
            assert not (await actions.run(NAME, "speed", "fast", desktop_expected=expected))["ok"]
            row.clear()
            row.update(original)
        assert writes == []

    asyncio.run(run())


def test_effort_is_one_live_write_without_stopping_or_resuming():
    async def run():
        writes = []
        row = dict(roster_row(running=True), effort_live=True)

        async def dashboard(path, payload=None, *, timeout):
            if path in (ROW, "/api/agents?scope=live"):
                return {"agents": [row]}
            writes.append((path, payload))
            return {"ok": True, "result": "effort", "value": payload["effort"],
                    "applied": "next_request"}

        actions = SessionActions(dashboard)
        result = await actions.run(NAME, "effort", "high", api=67,
                                   desktop_expected={"running": True, "mail_instance_id": PHONE_ID, "mail_agent_id": 17,
                                       "session_action_revision": row["session_action_revision"]})
        assert result["ok"] and result["result"] == "effort"
        assert [path for path, _ in writes] == ["/api/jump"]
        assert writes[0][1] == {"session": NAME, "effort": "high",
                                "expected_start": row["session_action_revision"]}

        row["effort_live"] = False
        refused = await actions.run(NAME, "effort", "high", api=67)
        assert refused["ok"] is False and "launch" in refused["error"]

    asyncio.run(run())


@pytest.mark.parametrize("status,delay,expected", [
    (429, "5", (429, "5")), (429, None, (429, None)), (400, "5", (409, None)),
])
def test_effort_rate_limit_keeps_http_wait_without_changing_json(status, delay, expected):
    async def run():
        async def jump(request):
            assert (await request.json())["effort"] == "high"
            return web.json_response({"ok": False, "error": "Too Many Requests"}, status=status,
                                     headers={"Retry-After": delay} if delay else {})

        upstream = web.Application()
        upstream.router.add_post("/api/jump", jump)
        async with test_utils.TestClient(test_utils.TestServer(upstream)) as client:
            async def dashboard(path, payload=None, *, timeout):
                if payload is None:
                    return {"agents": [dict(roster_row(), effort_live=True)]}
                return await dashboard_request(client.session, str(client.make_url("/")).rstrip("/"),
                                               None, path, payload, timeout=timeout)

            result = await SessionActions(dashboard).run(NAME, "effort", "high")
            response = _http_result(result)
            assert (response.status, response.headers.get("Retry-After")) == expected
            assert response.headers["Cache-Control"] == "no-store"
            assert json.loads(response.body) == {
                "ok": False, "error": "Too Many Requests", "stage": "effort",
                "stopped": False, "resume_confirmation_pending": False,
            }

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["workspace-write", "danger-full-access"])
def test_approval_review_precedes_exit_and_resumes_exact_history(mode):
    async def run():
        previous = "workspace-write" if mode == "danger-full-access" else "danger-full-access"
        writes = []
        async def dashboard(path, payload=None, *, timeout):
            if path == ROW:
                live = "/api/exit" not in writes
                row = roster_row("dsh", running=live)
                row["approval_mode"] = previous
                row["permission_controls"]["approval_mode"] = dict(
                    value=previous, options=[previous, mode], can_change=True, action="restart" if live else "resume")
                return {"agents": [row]}
            writes.append(path)
            if path == "/api/exit":
                return {"ok": True}
            assert payload["permission"]["previous_approval"] == previous
            assert payload["permission"].get("confirmed") is (True if mode == "danger-full-access" else None)
            assert payload["permission"]["history_session_id"] == "fixture-history"
            if payload.get("check_only"):
                assert payload["expected_start"] == LAUNCH
                return {"ok": True, "action": "validated", "review": "a" * 64}
            assert payload["permission"]["review"] == "a" * 64
            assert payload["expected_start"] == "stopped"
            return {"ok": True, "action": "resumed", "tools_changed": True}

        service = SessionActions(dashboard)
        expected = dict(approval_mode=previous, session_action_revision=LAUNCH, history_session_id="fixture-history")
        result = await service.run(NAME, "approval_mode", mode, desktop_expected=expected, api=83,
                                   confirmed=mode == "danger-full-access")
        assert result["ok"], result
        assert writes == ["/api/jump", "/api/exit", "/api/jump"]
    asyncio.run(run())


@pytest.mark.parametrize("auth,profile,api,accepted", [
    ("public", None, 84, True), ("login", None, 84, True), ("login", "Profile 1", 84, True),
    ("login", "Profile 1", 83, False), ("public", "Profile 1", 84, True),
    (None, "x", 84, True), (None, "x" * 64, 84, True), (None, "x" * 65, 84, False),
    (None, "a/b:c", 84, True), (None, "a,b", 84, False), (None, "a'b", 84, False),
    (None, 'a"b', 84, False), (None, "a\\b", 84, False), (None, "a\x1fb", 84, False),
    ("login", "", 84, False), ("unknown", None, 84, False),
])
@pytest.mark.parametrize("mobile", [False, True])
@pytest.mark.parametrize("batch", [False, True])
def test_ego_restart(auth, profile, api, accepted, mobile, batch):
    from mobile_session import valid
    from session_actions import ACTIONS_KEY, desktop_action

    async def run():
        writes = []
        ego = {"browser_auth": auth} if auth else {}
        if profile is not None:
            ego["browser_profile"] = profile
        changes = {"browser_mode": "ego", "computer_use": "control"} if batch else {"browser_mode": "ego"}

        async def dashboard(path, payload=None, *, timeout):
            if path == "/api/version":
                return {"api": api}
            if path == ROW:
                row = roster_row(running=len(writes) < 2, options=("off", "ego"))
                return {"agents": [{**row, "permission_batch": True}]}
            writes.append((path, payload))
            return {"ok": True, "action": "validated" if payload.get("check_only") else "resumed",
                    "tools_changed": True}

        class Request:
            app = {ACTIONS_KEY: SessionActions(dashboard)}
            content_length = 200

            async def json(self):
                return dict(session=NAME, api=84, expected={"session_action_revision": LAUNCH},
                            action="permissions" if batch else "browser_mode",
                            value=changes if batch else "ego", **ego)

        if mobile:
            sessions = MobileSessions(Request.app[ACTIONS_KEY], lambda: True)
            view = await sessions.request(dict(action="view", name=NAME), SCOPE, permission_batch=True)
            if batch:
                payload = dict(ticket=view["ticket"], action="permissions", value={**changes, **ego})
                assert not valid(dict(payload, value=changes, **ego))
            else:
                payload = dict(ticket=view["ticket"], action="browser_mode", value="ego", **ego)
            assert valid(payload) == (accepted or api < 84)
            outcome = await sessions.request(payload, SCOPE)
            assert outcome["ok"] == accepted, outcome
            message = outcome.get("error", "")
        else:
            response = await desktop_action(Request())
            assert response.status == (200 if accepted else 409), response.text
            message = response.text
        if accepted:
            assert [path for path, _ in writes] == ["/api/jump", "/api/exit", "/api/jump"]
            assert writes[0][1]["check_only"] is True
            assert writes[0][1]["permission"] == writes[2][1]["permission"] == {
                "history_session_id": "fixture-history", **changes, **ego}
        else:
            assert not writes
            if api < 84:
                assert "API 84" in message

    asyncio.run(run())
