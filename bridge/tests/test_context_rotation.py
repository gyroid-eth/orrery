"""Context rotation guards, packet projection, and the live-roster API."""

import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import context_rotation as rotation  # noqa: E402
import orrery_backend as backend  # noqa: E402
import session_actions  # noqa: E402


ENABLED = {rotation.ENABLED_KEY: "1"}


def agent(at, *, generation="start-1", used=80, assignment="assignment-1"):
    return {
        "name": "FixtureChild", "parent_agent": "FixtureParent", "parent_state": "child",
        "running": True, "surface": "tmux", "category": "agent", "lifecycle": "unknown",
        "mail_linked": True, "act_state": "wait", "history_binding": "bound",
        "history_session_id": "native-session", "created": 1000, "session_action_revision": generation,
        "harness_kind": "codex", "ctx_used": used,
        "task": "Finish the fixture review", "annot": {"role": "reviewer"},
        "cwd": "/fixture/tree", "model_id": "fixture-model", "effort": "medium",
        "context_rotation_evidence": {
            "managed_ephemeral_child": True, "generation": generation, "assignment_id": assignment,
            "assignment_state": "unfinished", "checkpoint_safe": True, "checkpoint_at": at,
            "has_children": False, "mail_instance_id": "fixture-instance", "mail_agent_id": 5,
            "context": {"observed_at": at, "source": "codex_rollout", "used_percent": used,
                        "session_id": "native-session", "generation": generation},
            "git": {"head": "a" * 40, "branch": "fixture", "has_uncommitted_changes": True},
            "reservation_paths": ["/fixture/tree/report.md"],
            "owner_token": "never-project-this-field",
        },
    }


def roster(at, *rows, version=1):
    return {"ts": at, "scope_mode": "instance", "mail_instance_id": "fixture-instance",
            "context_rotation_evidence_version": version, "agents": list(rows)}


@pytest.fixture
def tracker():
    now = [1050]
    state = rotation.ContextRotation(clock=lambda: now[0])

    def poll(at, *rows, active=None, version=1):
        now[0] = at
        state.observe(roster(at, *rows, version=version), active or {})
        return state.status(active or {})["candidates"]

    return state, now, poll


def test_default_off_and_persisted_policy(tmp_path, tracker):
    state, _, poll = tracker
    assert poll(1050, agent(1050)) == poll(1051, agent(1051)) == []
    assert state.observations == {}
    path = tmp_path / "prefs.json"
    prefs = backend.merge_prefs(backend.read_prefs(path), {
        "set": {**ENABLED, rotation.THRESHOLD_KEY: "85"},
    })
    backend.write_prefs(prefs, path)
    assert backend.read_prefs(path) == {**ENABLED, rotation.THRESHOLD_KEY: "85"}
    state.configure(backend.read_prefs(path))
    assert poll(1052, agent(1052, used=84)) == poll(1053, agent(1053, used=84)) == []
    assert poll(1054, agent(1054, used=85)) == []
    assert len(poll(1055, agent(1055, used=85))) == 1
    state.configure({rotation.ENABLED_KEY: True})
    assert state.status({})["candidates"] == []


@pytest.mark.parametrize("value, expected", [
    (None, 80), ("69", 80), ("70", 70), ("95", 95), ("96", 80), ("8e1", 80), ("٨٠", 80),
])
def test_threshold_range(value, expected):
    assert rotation.threshold({rotation.THRESHOLD_KEY: value}) == expected


def test_requires_inclusive_threshold_and_distinct_observations(tracker):
    state, _, poll = tracker
    state.configure(ENABLED)
    assert poll(1050, agent(1050, used=79.9)) == []
    assert poll(1051, agent(1051)) == []
    assert poll(1052, agent(1051)) == []
    first, = poll(1053, agent(1053))
    assert first["used_percent"] == first["threshold_percent"] == 80
    assert poll(1054, agent(1053)) == [first]
    assert poll(1055, agent(1055))[0]["id"] == first["id"]
    assert poll(1056, agent(1056, used=79)) == []
    assert state.preview(first["id"], {}) is None


@pytest.mark.parametrize("was_running", [True, False])
def test_uncertain_outcome_requires_a_launch_transition(tracker, was_running):
    state, _, poll = tracker
    state.configure(ENABLED)
    name = "FixtureChild"
    poll(1050, {**agent(1050), "running": was_running})
    before = state.session_changed(name)
    state.session_changed(name, before=before, pending=True)
    state.configure({})
    state.configure(ENABLED)

    assert poll(1051, {**agent(1051), "running": False}) == []
    assert (name in state.uncertain_changes) is not was_running
    assert poll(1052, agent(1052, generation="start-2")) == []
    assert name not in state.uncertain_changes
    assert len(poll(1053, agent(1053, generation="start-2"))) == 1


@pytest.mark.parametrize("location, key, value", [
    ("row", "parent_state", "top"),
    ("row", "lifecycle", "persistent"),
    ("row", "surface", "codex-app"),
    ("row", "history_session_id", "another-thread"),
    ("row", "ctx_used", 81),
    ("row", "running", False),
    ("row", "category", "finished"),
    ("row", "retired_but_alive", True),
    ("row", "act_state", "work"),
    ("row", "act_state", "question"),
    ("row", "provider_stall", {"reason": "waiting"}),
    ("row", "reader_phase", "compacting"),
    ("row", "mail_agent_id", 6),
    ("row", "mail_status", "unavailable"),
    ("evidence", "managed_ephemeral_child", False),
    ("evidence", "assignment_state", "completed"),
    ("evidence", "checkpoint_safe", None),
    ("evidence", "checkpoint_at", 1001),
    ("evidence", "has_children", True),
    ("evidence", "mail_instance_id", "wrong-instance"),
    ("evidence", "generation", "start-0"),
    ("observation", "generation", "start-0"),
    ("observation", "observed_at", None),
    ("observation", "observed_at", 1020),
    ("observation", "observed_at", 1800),
    ("observation", "source", "pane"),
    ("observation", "used_percent", float("nan")),
    ("observation", "used_percent", 101),
])
def test_missing_stale_inconsistent_or_unsafe_rows_clear_the_streak(tracker, location, key, value):
    state, _, poll = tracker
    state.configure(ENABLED)
    poll(1199, agent(1199))
    first, = poll(1200, agent(1200))
    row = agent(1201)
    evidence = row["context_rotation_evidence"]
    targets = {"row": row, "evidence": evidence, "observation": evidence["context"]}
    targets[location][key] = value
    assert poll(1201, row) == []
    assert state.preview(first["id"], {}) is None
    assert poll(1202, agent(1202)) == []


def test_no_guesses_about_legacy_observations_or_duplicate_owners(tracker):
    state, _, poll = tracker
    state.configure(ENABLED)
    assert poll(1050, agent(1050), version=None) == []
    assert state.status({})["supported"] is False

    for at in (1051, 1052):
        row = agent(at)
        assert poll(at, row, {**row, "name": "OtherChild"}) == []
    for at in (1053, 1054):
        row = agent(at)
        assert poll(at, row, row) == []
    for at in (1055, 1056):
        row = agent(at)
        descendant = {"name": "Grandchild", "parent_agent": row["name"], "running": True}
        assert poll(at, row, descendant) == []


def test_packet_whitelists_checkpoint_fields_and_expires(tracker):
    state, now, poll = tracker
    state.configure(ENABLED)
    poll(1050, agent(1050))
    first, = poll(1051, agent(1051))
    key = first["id"]
    data = state.preview(key, {})
    assert data["mode"] == "dry_run"
    assert data["assignment"] == {
        "id": "assignment-1", "objective": "Finish the fixture review",
        "working_directory": "/fixture/tree", "role": "reviewer", "harness": "codex",
        "model": "fixture-model", "effort": "medium",
    }
    assert data["git"] == {"head": "a" * 40, "branch": "fixture", "has_uncommitted_changes": True}
    assert data["file_reservations"] == {"status": "observed", "paths": ["/fixture/tree/report.md"]}
    assert data["mail"]["parent"] == "FixtureParent" and len(data["mail"]["checklist"]) == 3
    assert "never-project-this-field" not in str(data)
    assert state.preview(key, {"FixtureChild": "restarting"}) is None

    unknown = agent(1052)
    evidence = unknown["context_rotation_evidence"]
    evidence.pop("git")
    evidence["reservation_paths"] = ["invalid"]
    poll(1052, unknown)
    data = state.preview(key, {})
    assert data["git"] == {"head": None, "branch": None, "has_uncommitted_changes": None}
    assert data["file_reservations"] == {"status": "unknown", "paths": None}
    now[0] += rotation.ROSTER_MAX_AGE + 1
    assert state.preview(key, {}) is None


def test_cooldown_between_generations_is_shared_across_policy_changes(tracker):
    state, _, poll = tracker
    state.configure(ENABLED)
    poll(1050, agent(1050))
    first, = poll(1051, agent(1051))
    state.configure({})
    state.configure(ENABLED)
    assert poll(1052, agent(1052, generation="start-2")) == []
    assert poll(1053, agent(1053, generation="start-2")) == []
    assert state.preview(first["id"], {}) is None
    later = 1051 + rotation.COOLDOWN_SECONDS
    assert poll(later - 1, agent(later - 1, generation="start-2")) == []
    second, = poll(later, agent(later, generation="start-2"))
    assert second["id"] != first["id"]
    assert poll(later + 1, agent(later + 1, generation="start-2"))[0]["id"] == second["id"]


@pytest.mark.asyncio
async def test_bridge_reads_evidence_only_when_enabled_and_projects_the_preview(monkeypatch, tracker, tmp_path):
    state, now, _ = tracker
    upstream_requests = []
    supports_evidence = False
    upstream_app = web.Application()

    async def roster_route(request):
        evidence = request.headers.get(rotation.EVIDENCE_HEADER)
        upstream_requests.append((dict(request.query), evidence))
        return web.json_response(
            roster(now[0], agent(now[0])) if evidence == "1" and supports_evidence
            else {"ts": now[0], "agents": [agent(now[0]) | {"context_rotation_evidence": None}]},
        )

    async def annotations(_):
        return {}

    prefs = tmp_path / "prefs.json"
    read_prefs, write_prefs, prefs_response = backend.read_prefs, backend.write_prefs, backend.prefs_response
    monkeypatch.setattr(backend, "read_prefs", lambda path=prefs: read_prefs(path))
    monkeypatch.setattr(backend, "write_prefs", lambda data: write_prefs(data, prefs))
    monkeypatch.setattr(backend, "prefs_response", lambda: prefs_response(prefs))
    monkeypatch.setattr(backend, "annotations_by_agent", annotations)
    monkeypatch.setattr(backend, "pane_has_pending_user_question", lambda *args: False)
    upstream_app.router.add_get("/api/agents", roster_route)
    async with TestServer(upstream_app) as upstream, ClientSession() as http:
        monkeypatch.setattr(backend, "DASHBOARD_URL", str(upstream.make_url("/")).rstrip("/"))
        app = web.Application(middlewares=[backend.own_page_only])
        app[backend.HTTP_SESSION_KEY] = http
        app[backend.PROXY_INFLIGHT_KEY] = {}
        app[backend.TMUX_BIN_KEY] = "unused-tmux"
        app[backend.PREFS_LOCK_KEY] = asyncio.Lock()
        app[rotation.ROTATION_KEY] = state
        app.router.add_get("/telemetry/agents", backend.proxy_dashboard)
        app.router.add_put("/telemetry/prefs", backend.update_prefs)
        app.router.add_get(rotation.PREVIEW_PATH, backend.context_rotation_preview)

        async with TestClient(TestServer(app)) as client:
            live_path = "/telemetry/agents?scope=live"
            off = await (await client.get(live_path)).json()
            assert "context_rotation" not in off
            assert upstream_requests == [({"scope": "live"}, None)]
            assert (await client.put("/telemetry/prefs", json={"set": ENABLED})).status == 200
            legacy = await (await client.get(live_path)).json()
            assert legacy["context_rotation"] == {"supported": False, "candidates": []}
            assert len(legacy["agents"]) == 1
            supports_evidence = True
            first = await (await client.get(live_path)).json()
            assert first["context_rotation"] == {"supported": True, "candidates": []}
            assert "context_rotation_evidence" not in first["agents"][0]
            assert upstream_requests[-1] == ({"scope": "live"}, "1")
            now[0] += 1
            second = await (await client.get(live_path)).json()
            candidate, = second["context_rotation"]["candidates"]
            url = rotation.PREVIEW_PATH + "?candidate=" + candidate["id"]
            assert (await (await client.get(url)).json())["candidate"] == candidate
            forbidden = await client.get(url, headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"})
            assert forbidden.status == 403
            await client.get(live_path, headers={"X-Orrery-Action-Check": "1"})
            assert upstream_requests[-1] == ({"scope": "live"}, None)
            assert (await client.put("/telemetry/prefs", json={"remove": [rotation.ENABLED_KEY]})).status == 200
            response = await client.get(url)
            assert response.status == 404
            assert (await response.json())["error"] == "candidate_unavailable"


def rotation_bridge(monkeypatch, tmp_path, state, fetch):
    monkeypatch.setattr(backend, "ContextRotation", lambda: state)
    monkeypatch.setattr(backend, "read_prefs", lambda: ENABLED)
    monkeypatch.setattr(backend, "fetch_proxied", fetch)
    app = backend.create_app(backend.LegacyTargetBoundary("unused-tmux", home=tmp_path, environ={}))
    app[backend.HTTP_SESSION_KEY] = object()
    return app


async def live_poll(app):
    response = await backend.proxy_dashboard(SimpleNamespace(
        app=app, path="/telemetry/agents", query={"scope": "live"}, headers={}))
    return json.loads(response.body)


@pytest.mark.asyncio
async def test_successful_exit_retires_the_candidate_and_fences_inflight_evidence(monkeypatch, tmp_path, tracker):
    state, now, _ = tracker
    launch = "a" * 64
    snapshot_at = [1050]
    delayed = [False]
    first_poll = asyncio.Event()
    release_poll = asyncio.Event()
    exiting = asyncio.Event()
    finish_exit = asyncio.Event()

    async def fetch(*args, **kwargs):
        at = snapshot_at[0]
        data = roster(at, agent(at, generation=launch))
        if delayed[0]:
            delayed[0] = False
            first_poll.set()
            await release_poll.wait()
        return json.dumps(data).encode(), 200, "application/json"

    async def dashboard(_session, _origin, _audit, path, payload, *, timeout):
        if path == "/api/exit":
            assert payload == {"session": "FixtureChild", "expected_start": launch}
            exiting.set()
            await finish_exit.wait()
            return {"ok": True}
        assert path in ("/api/agents?name=FixtureChild", "/api/agents?scope=live")
        return {"agents": [agent(now[0], generation=launch) | (
            {"running": False, "category": "gone"} if finish_exit.is_set() else {})]}

    monkeypatch.setattr(session_actions, "dashboard_request", dashboard)
    app = rotation_bridge(monkeypatch, tmp_path, state, fetch)
    await live_poll(app)
    now[0] = snapshot_at[0] = 1051
    candidate, = (await live_poll(app))["context_rotation"]["candidates"]

    async def preview():
        return (await backend.context_rotation_preview(SimpleNamespace(
            app=app, query={"candidate": candidate["id"]}))).status

    assert await preview() == 200
    now[0] = snapshot_at[0] = 1052
    delayed[0] = True
    inflight = asyncio.create_task(live_poll(app))
    operation = None
    try:
        await asyncio.wait_for(first_poll.wait(), 2)
        now[0] = 1053
        actions = app[session_actions.ACTIONS_KEY]
        operation = asyncio.create_task(actions.run("FixtureChild", "exit"))
        await asyncio.wait_for(exiting.wait(), 2)
        assert await preview() == 404
        finish_exit.set()
        assert (await operation)["result"] == "exited"
        assert await preview() == 404
        release_poll.set()
        await inflight
        assert await preview() == 404 and state.observations == {}
        for at in (1052, 1053):
            snapshot_at[0] = at
            await live_poll(app)
            assert await preview() == 404 and state.observations == {}
    finally:
        finish_exit.set()
        release_poll.set()
        await asyncio.gather(inflight, *([operation] if operation is not None else []), return_exceptions=True)


@pytest.mark.asyncio
async def test_history_resume_fences_candidates_and_live_polls(monkeypatch, tmp_path, tracker):
    state, now, _ = tracker
    stopped = False
    old_poll = asyncio.Event(), asyncio.Event()
    action_poll = asyncio.Event(), asyncio.Event()
    jump_started, finish_jump = asyncio.Event(), asyncio.Event()
    jump_body = {"session": "FixtureChild", "open": False}
    check_body = {**jump_body, "check_only": True,
                  "permission": {"history_session_id": "native-session", "computer_use": "view"}}
    jump_result = {"ok": True, "action": "resumed"}
    held_polls = {1052: old_poll, 1056: action_poll}

    async def upstream_roster(request):
        at = now[0]
        if request.query.get("days") == "7":
            assert stopped
            row = agent(at) | {"running": False, "category": "gone", "resume_capability": "ready"}
            row.pop("context_rotation_evidence")
            return web.json_response({"agents": [row]})
        assert request.query.get("scope") == "live"
        assert request.headers.get(rotation.EVIDENCE_HEADER) == "1"
        snapshot = roster(at, agent(at))
        if at in held_polls:
            started, release = held_polls[at]
            started.set()
            await release.wait()
        return web.json_response(snapshot)

    async def upstream_jump(request):
        payload = await request.json()
        if payload == check_body:
            return web.json_response({"ok": True})
        assert stopped and payload == jump_body
        jump_started.set()
        await finish_jump.wait()
        return web.json_response(jump_result)

    upstream_app = web.Application()
    upstream_app.router.add_get("/api/agents", upstream_roster)
    upstream_app.router.add_post("/api/jump", upstream_jump)

    async def annotations(_):
        return {}

    monkeypatch.setattr(backend, "ContextRotation", lambda: state)
    monkeypatch.setattr(backend, "read_prefs", lambda: ENABLED)
    monkeypatch.setattr(backend, "annotations_by_agent", annotations)
    monkeypatch.setattr(backend, "pane_has_pending_user_question", lambda *_: False)
    async with TestServer(upstream_app) as upstream, ClientSession() as http:
        monkeypatch.setattr(backend, "DASHBOARD_URL", str(upstream.make_url("/")).rstrip("/"))
        app = backend.create_app(backend.LegacyTargetBoundary("unused-tmux", home=tmp_path, environ={}))
        app.cleanup_ctx.remove(backend.app_resources)
        app[backend.HTTP_SESSION_KEY] = http

        async with TestClient(TestServer(app)) as client:
            async def live():
                response = await client.get("/telemetry/agents?scope=live")
                assert response.status == 200
                return await response.json()

            assert (await live())["context_rotation"]["candidates"] == []
            now[0] = 1051
            candidate, = (await live())["context_rotation"]["candidates"]
            preview = rotation.PREVIEW_PATH + "?candidate=" + candidate["id"]
            assert (await client.get(preview)).status == 200
            assert (await client.post("/api/jump", json=check_body)).status == 200
            assert (await client.get(preview)).status == 200

            now[0] = 1052
            started_before = asyncio.create_task(live())
            tasks = [started_before]
            try:
                await asyncio.wait_for(old_poll[0].wait(), 2)
                stopped = True
                history = await (await client.get("/telemetry/agents?days=7")).json()
                assert history["agents"][0]["resume_capability"] == "ready"

                now[0] = 1053
                resume = asyncio.create_task(client.post("/api/jump", json=jump_body))
                tasks.append(resume)
                await asyncio.wait_for(jump_started.wait(), 2)
                assert (await client.get(preview)).status == 404
                for at in (1054, 1055):
                    now[0] = at
                    assert (await live())["context_rotation"]["candidates"] == []
                    assert state.observations == {}

                now[0] = 1056
                started_during = asyncio.create_task(live())
                tasks.append(started_during)
                await asyncio.wait_for(action_poll[0].wait(), 2)
                now[0] = 1057
                finish_jump.set()
                response = await resume
                assert response.status == 200 and await response.json() == jump_result
                assert (await client.get(preview)).status == 404

                for poll, (_, release) in ((started_before, old_poll), (started_during, action_poll)):
                    release.set()
                    assert "context_rotation" not in await poll
                    assert (await client.get(preview)).status == 404
                    assert state.observations == {}
            finally:
                finish_jump.set()
                old_poll[1].set()
                action_poll[1].set()
                await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize(("route", "outcome", "expected_status"), [
    *((route, outcome, status)
      for route in ("/api/jump", "/network/api/exit")
      for outcome, status in (
          ("timeout", 504), ("disconnected", 502), ("pending", 409), ("refused", 409),
          ("non-json", 200),
      )),
    ("/api/jump", "missing-result", 200),
    ("/network/api/exit", "exit-sent", 200),
    ("/network/api/exit", "exit-unconfirmed", 200),
    ("/network/api/exit", "legacy-unknown", 400),
    ("/network/api/exit", "target-missing", 400),
    ("/network/api/exit", "already-stopped", 200),
])
async def test_forwarded_action_suppresses_only_while_outcome_is_uncertain(
        monkeypatch, tmp_path, tracker, route, outcome, expected_status):
    state, now, _ = tracker
    started, finish, completed = asyncio.Event(), asyncio.Event(), asyncio.Event()
    effects = []
    upstream_path = route.removeprefix("/network")
    settled_replies = {
        "refused": {"ok": False, "error": "Rejected before launch"},
        "target-missing": {"ok": False, "error": "tmux session 'FixtureChild' not found"},
        "already-stopped": {"ok": True, "stopped": True},
    }
    unsettled_replies = {
        "pending": {"ok": False, "resume_confirmation_pending": True},
        "missing-result": {},
        "exit-sent": {"ok": True, "session": "FixtureChild", "actions": ["warn-attached", "exit-sent"]},
        "exit-unconfirmed": {"ok": True, "session": "FixtureChild"},
        "legacy-unknown": {"ok": False, "error": (
            "Cannot confirm /exit in the agent input. Check the terminal before trying Exit again.")},
    }

    async def apply_action():
        await finish.wait()
        completed.set()

    async def upstream_action(request):
        assert request.path == upstream_path
        assert (await request.json())["session"] == "FixtureChild"
        started.set()
        if outcome in settled_replies:
            return web.json_response(settled_replies[outcome], status=expected_status)
        effect = asyncio.create_task(apply_action())
        effects.append(effect)
        if outcome == "disconnected":
            request.transport.close()
            return web.Response()
        if outcome in unsettled_replies:
            return web.json_response(unsettled_replies[outcome], status=expected_status)
        if outcome == "non-json":
            return web.Response(text="fixture reply without a result object")
        await asyncio.shield(effect)
        return web.json_response({"ok": True})

    async def fetch(*args, **kwargs):
        at = now[0]
        generation = "start-2" if completed.is_set() else "start-1"
        return json.dumps(roster(at, agent(at, generation=generation))).encode(), 200, "application/json"

    upstream_app = web.Application()
    upstream_app.router.add_post(upstream_path, upstream_action)
    monkeypatch.setattr(backend, "ACTION_PROXY_TIMEOUT", .3)
    async with TestServer(upstream_app) as upstream, ClientSession() as http:
        monkeypatch.setattr(backend, "DASHBOARD_URL", str(upstream.make_url("/")).rstrip("/"))
        app = rotation_bridge(monkeypatch, tmp_path, state, fetch)
        app.cleanup_ctx.remove(backend.app_resources)
        app[backend.HTTP_SESSION_KEY] = http
        async with TestClient(TestServer(app)) as client:
            await live_poll(app)
            now[0] += 1
            old, = (await live_poll(app))["context_rotation"]["candidates"]
            preview = rotation.PREVIEW_PATH + "?candidate=" + old["id"]
            assert (await client.get(preview)).status == 200

            now[0] += 1
            action = asyncio.create_task(client.post(route, json={"session": "FixtureChild"}))
            try:
                await asyncio.wait_for(started.wait(), 2)
                assert (await action).status == expected_status
                assert (await client.get(preview)).status == 404

                now[0] += rotation.COOLDOWN_SECONDS
                for _ in range(2):
                    now[0] += 1
                    data = (await live_poll(app))["context_rotation"]
                    if outcome not in settled_replies:
                        assert data["candidates"] == [] and (await client.get(preview)).status == 404

                if outcome in settled_replies:
                    assert (await client.get(preview)).status == 200
                    return

                assert not completed.is_set()
                finish.set()
                await asyncio.wait_for(completed.wait(), 2)
                assert (await client.get(preview)).status == 404
                now[0] += 1
                assert (await live_poll(app))["context_rotation"]["candidates"] == []
                now[0] += 1
                new, = (await live_poll(app))["context_rotation"]["candidates"]
                assert new["id"] != old["id"]
                assert (await client.get(rotation.PREVIEW_PATH + "?candidate=" + new["id"])).status == 200
            finally:
                finish.set()
                await asyncio.gather(action, return_exceptions=True)
                await asyncio.gather(*effects)


@pytest.mark.asyncio
async def test_reenabled_rotation_starts_a_new_evidence_fetch(monkeypatch, tmp_path, tracker):
    state, now, _ = tracker
    calls = []
    first_poll = asyncio.Event()
    release_poll = asyncio.Event()

    async def fetch(*args, rotation_evidence=False, **kwargs):
        at = now[0]
        calls.append((at, rotation_evidence))
        if len(calls) == 1:
            first_poll.set()
            await release_poll.wait()
        return json.dumps(roster(at, agent(at))).encode(), 200, "application/json"

    app = rotation_bridge(monkeypatch, tmp_path, state, fetch)
    old = asyncio.create_task(live_poll(app))
    try:
        await asyncio.wait_for(first_poll.wait(), 2)
        state.configure({})
        state.configure(ENABLED)
        now[0] = 1051
        new = asyncio.create_task(live_poll(app))
        await asyncio.sleep(0)
        release_poll.set()
        outdated, current = await asyncio.gather(old, new)
        assert "context_rotation" not in outdated
        assert current["context_rotation"]["candidates"] == []
        assert calls == [(1050, True), (1051, True)]
        assert (await live_poll(app))["context_rotation"]["candidates"] == []
        now[0] = 1052
        assert len((await live_poll(app))["context_rotation"]["candidates"]) == 1
    finally:
        release_poll.set()
        await old
