"""Session controls reuse desktop Telemetry actions with scoped, one-use reviews."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mobile_session import MobileSessions
from session_actions import SessionActions
from mobile_input import CONTRACT, InputCoordinator, InputRefused

NAME = "FixtureTuring"
LAUNCH = "b" * 64
SCOPE = ("owner@example.test", "a" * 32)
ROSTER_ID = "01234567-89ab-cdef-0123-456789abcdef"
PHONE_ID = ROSTER_ID.replace("-", "")

ROW = "/api/agents?name=" + NAME

def roster_row(harness="codex", *, running=True, options=("off", "temporary", "personal")):
    action = "restart" if running else "resume"
    return dict(name=NAME, category="agent" if running else "gone", running=running, created=100,
                mail_instance_id=ROSTER_ID, mail_agent_id=17,
                program=harness, harness_kind=harness, parent_state="child", project_key="/workspace",
                session_action_revision=LAUNCH if running else None,
                history_session_id="fixture-history", history_binding="bound",
                permission_controls={
                    "computer_use": dict(value=None, observation_reason="Screen relay mode could not be verified",
                                         can_change=True, action=action),
                    "browser_use": dict(value=False, mode="off", options=list(options),
                                        unavailable={"personal":{"reason":"This harness cannot use My Browser"}} if "personal" not in options else {},
                                        can_change=True, action=action),
                })


@pytest.mark.parametrize("harness,options", [
    ("claude", ("off", "personal")),
    ("codex", ("off", "temporary", "personal")),
    ("dsh", ("off", "temporary")),
    ("hermes", ("off", "temporary")),
    ("antigravity", ("off", "personal")),
])
def test_desktop_roster_controls_supply_choices_and_observation(harness, options):
    async def run():
        async def dashboard(path, *, timeout):
            assert path == ROW
            return {"agents":[{**roster_row(harness, options=options), "permission_batch":True}]}
        controls = MobileSessions(SessionActions(dashboard), lambda: True)
        view = dict(action="view", name=NAME, mail_instance_id=PHONE_ID, mail_agent_id=17)
        assert "permission_batch" not in await controls.request(view, SCOPE)
        result = await controls.request(view, SCOPE, permission_batch=True)
        assert result["permission_batch"] is True
        assert result["can_exit"] and result["ticket"]
        assert result["controls"]["computer_use"]["options"] == ["off", "view", "control"]
        assert result["controls"]["computer_use"]["value"] is None
        assert result["controls"]["computer_use"]["observation"] == "Screen relay mode could not be verified"
        assert result["controls"]["browser_use"]["options"] == list(options)
        if "personal" not in options:
            assert result["controls"]["browser_use"]["unavailable"]["personal"] == "This harness cannot use My Browser"
    asyncio.run(run())


@pytest.mark.parametrize('harness,category,capability', [
    ('claude','retired','verification_required'), ('codex','finished','ready'),
    ('dsh','gone','ready'), ('hermes','gone','ready'), ('antigravity','gone','ready'),
])
def test_plain_resume_uses_the_desktop_jump_and_preserves_saved_permissions(harness, category, capability):
    async def run():
        row = dict(roster_row(harness, running=False), category=category, resume_capability=capability,
                   permission_batch=True, permission_resume_supported=True)
        if category == 'finished':
            row['session_action_revision'] = LAUNCH
        calls = []
        async def dashboard(path, payload=None, *, timeout):
            if path == ROW:
                return {'agents':[row]}
            if path == '/api/version':
                return {'resume_target_proof':True}
            calls.append((path, payload))
            return {'ok':True, 'action':'resumed'}
        mobile = MobileSessions(SessionActions(dashboard), lambda:True)
        view = await mobile.request(dict(action='view', name=NAME, resume=True), SCOPE, permission_batch=True)
        assert view['can_resume'] and view['permission_batch'] and view['ticket'] and not calls
        resume = dict(action='resume', ticket=view['ticket'])
        assert not (await mobile.request(resume, ('different@example.test', SCOPE[1])))['ok']
        assert not (await mobile.request(resume, (SCOPE[0], 'c'*32)))['ok']
        assert (await mobile.request(resume, SCOPE)) == {'ok':True, 'result':'resumed', 'warning':''}
        assert not (await mobile.request(resume, SCOPE))['ok']
        assert calls == [('/api/jump', dict(session=NAME, open=False, resume_expected=dict(
            program=harness, category=category, history_session_id='fixture-history',
            session_action_revision=LAUNCH if category == 'finished' else None)))]
    asyncio.run(run())


@pytest.mark.parametrize('case', [
    'changed_identity','running','husk','no_history','unbound','legacy_view','disabled','old_telemetry','already_running',
])
def test_plain_resume_refuses_stale_or_unsupported_review(case):
    async def run():
        enabled = True
        row = dict(roster_row('codex', running=False), resume_capability='ready')
        if case == 'no_history':
            row['resume_capability'] = 'no_history'
        if case == 'unbound':
            row['history_session_id'] = None
        if case == 'husk':
            row.update(program='antigravity', category='finished', session_action_revision=LAUNCH)
        writes = []
        async def dashboard(path, payload=None, *, timeout):
            if path == ROW:
                return {'agents':[dict(row)]}
            if path == '/api/version':
                return {'resume_target_proof':case != 'old_telemetry'}
            writes.append(path)
            return {'ok':True, 'action':'already_running'}
        mobile = MobileSessions(SessionActions(dashboard), lambda:enabled)
        fields = {} if case == 'legacy_view' else {'resume':True}
        view = await mobile.request(dict(action='view', name=NAME, **fields), SCOPE)
        if case == 'legacy_view':
            assert 'can_resume' not in view
        if case in {'no_history','husk','unbound'}:
            assert not view['can_resume'] and view['resume_reason']
        if case == 'changed_identity':
            row['history_session_id'] = 'replacement'
        if case == 'running':
            row['running'] = True
        if case == 'disabled':
            enabled = False
        assert not (await mobile.request(dict(action='resume', ticket=view['ticket']), SCOPE))['ok']
        assert writes == (['/api/jump'] if case == 'already_running' else [])
    asyncio.run(run())


@pytest.mark.parametrize("case", ["success", "invalidated", "different_scope", "preflight_refused",
                                   "changed_after_stop", "resume_refused", "disabled_after_check",
                                   "unsupported_setting", "unavailable_after_stop"])
@pytest.mark.parametrize("combined", [False, True])
def test_restart_sequence_and_failure_boundaries(case, combined):
    async def run():
        calls = []
        enabled = True
        limited = ("off", "temporary")
        full = ("off", "temporary", "personal")
        original = roster_row(options=limited if case == "unsupported_setting" else full)
        stopped = roster_row(running=False, options=limited if case == "unavailable_after_stop" else full)
        if combined:
            original["permission_batch"] = stopped["permission_batch"] = True
        if case == "changed_after_stop":
            stopped["history_session_id"] = "another-history"
        async def dashboard(path, payload=None, *, timeout):
            nonlocal enabled
            if path == "/api/version":
                return {"api": 71}
            calls.append((path, payload))
            if path == ROW:
                if any(route == "/api/exit" for route, _ in calls):
                    return {"agents":[stopped]}
                if case == "invalidated" and len(calls) > 1:
                    return {"agents":[{**original, "created":200}]}
                return {"agents":[original]}
            if path == "/api/exit":
                return {"ok":True}
            if payload.get("check_only"):
                if case == "disabled_after_check":
                    enabled = False
                if case == "preflight_refused":
                    return {"ok":False, "error":"The screen relay is unavailable"}
                return {"ok":True, "action":"validated"}
            if case == "resume_refused":
                return {"ok":False, "error":"Resume refused"}
            return {"ok":True, "action":"resumed", "tools_changed":True}
        controls = MobileSessions(SessionActions(dashboard), lambda: enabled)
        view = await controls.request(dict(action="view", name=NAME), SCOPE, permission_batch=combined)
        assert view.get("permission_batch", False) is combined
        changes = {"browser_mode":"personal", **({"computer_use":"control"} if combined else {})}
        action = dict(action="permissions" if combined else "browser_mode",
                      value=changes if combined else "personal", ticket=view["ticket"])
        scope = ("other@example.test", SCOPE[1]) if case == "different_scope" else SCOPE
        result = await controls.request(action, scope)
        assert result["ok"] is (case == "success")
        request = dict(session=NAME, open=False, open_terminal=False,
                       permission={"history_session_id":"fixture-history", **changes})
        stages = {
            "different_scope": [], "invalidated": [(ROW, None)],
            "unsupported_setting": [(ROW, None)],
            "preflight_refused": [(ROW, None), ("/api/jump", {**request, "check_only":True, "expected_start":LAUNCH})],
        }
        checked = stages["preflight_refused"]
        exited = [*checked, ("/api/exit", {"session":NAME,"history_session_id":"fixture-history","expected_start":LAUNCH}), (ROW, None)]
        stages.update(disabled_after_check=checked, changed_after_stop=exited, unavailable_after_stop=exited,
                      success=[*exited, ("/api/jump", {**request,"expected_start":"stopped"})], resume_refused=[*exited, ("/api/jump", {**request,"expected_start":"stopped"})])
        assert calls[1:] == stages[case]
        if case == "resume_refused":
            assert result["error"] == "Resume refused" and result["stopped"] is True
        if case != "different_scope":
            assert not (await controls.request(action, SCOPE))["ok"]
            assert calls[1:] == stages[case]
    asyncio.run(run())


@pytest.mark.parametrize("combined", [False, True])
def test_new_mobile_personal_selection_uses_settings_for_check_and_resume(combined):
    async def run():
        original = roster_row()
        stopped = roster_row(running=False)
        original["permission_batch"] = stopped["permission_batch"] = True
        writes = []
        async def dashboard(path, payload=None, *, timeout):
            if path == ROW:
                return {"agents": [stopped if any(route == "/api/exit" for route, _ in writes) else original]}
            if path == "/api/version":
                return {"api": 72}
            if path == "/api/browser-prefs":
                assert not writes
                return {"managed_personal_browser": True, "personal_browser": "brave"}
            writes.append((path, payload))
            if path == "/api/exit":
                return {"ok": True}
            if payload.get("check_only"):
                return {"ok": True, "action": "validated"}
            return {"ok": True, "action": "resumed", "tools_changed": True}

        controls = MobileSessions(SessionActions(dashboard), lambda: True)
        view = await controls.request(dict(action="view", name=NAME), SCOPE, permission_batch=combined)
        action = "permissions" if combined else "browser_mode"
        changes = {"browser_mode": "personal"}
        if combined:
            changes["computer_use"] = "control"
        value = changes if combined else "personal"
        result = await controls.request(dict(action=action, value=value, ticket=view["ticket"]), SCOPE)
        assert result["ok"]
        assert [path for path, _ in writes] == ["/api/jump", "/api/exit", "/api/jump"]
        expected = {"history_session_id": "fixture-history", "personal_browser": "brave", **changes}
        assert writes[0][1]["permission"] == writes[2][1]["permission"] == expected
    asyncio.run(run())


def test_exit_waits_for_the_roster(monkeypatch):
    monkeypatch.setattr("session_actions.WAIT_STEP", 0)
    async def run():
        row = roster_row()
        calls = []
        async def dashboard(path, payload=None, *, timeout):
            calls.append((path, payload))
            if path == "/api/exit":
                return {"ok":True}
            return {"agents":[row] if len(calls) <= 4 else []}
        controls = MobileSessions(SessionActions(dashboard), lambda: True)
        view = await controls.request(dict(action="view", name=NAME), SCOPE)
        result = await controls.request(dict(action="exit", ticket=view["ticket"]), SCOPE)
        assert result == {"ok":True,"result":"exited","stopped":True}
        assert calls == [(ROW, None), ("/api/agents?scope=live", None),
                         ("/api/exit", dict(session=NAME, expected_start=LAUNCH)),
                         ("/api/agents?scope=live", None), ("/api/agents?scope=live", None),
                         (ROW, None)]
    asyncio.run(run())


def test_mobile_bridge_checks_gate_epoch_and_discards_review_when_disabled():
    async def run():
        writes = []
        async def dashboard(path, payload=None, *, timeout):
            if payload is not None:
                writes.append(payload)
            return {"agents":[roster_row()]}
        service = MobileSessions(SessionActions(dashboard), lambda: coordinator.enabled)
        coordinator = InputCoordinator(SimpleNamespace(), None, enabled=True, session_controls=service)
        base = dict(contract=CONTRACT, owner=SCOPE[0], reader_epoch=SCOPE[1], epoch=coordinator.epoch)
        view = await coordinator.request("session", dict(base, action="view", name=NAME))
        with pytest.raises(InputRefused, match="input_epoch_changed"):
            await coordinator.request("session", dict(base, epoch="b"*32, action="exit", ticket=view["ticket"]))
        coordinator.set_enabled(False)
        disabled = await coordinator.request("session", dict(base, action="exit", ticket=view["ticket"]))
        assert disabled["error"] == "Send from phone is off"
        coordinator.set_enabled(True)
        expired = await coordinator.request("session", dict(base, action="exit", ticket=view["ticket"]))
        assert "expired" in expired["error"] and not writes
    asyncio.run(run())


@pytest.mark.parametrize("point", ["preflight", "stop_confirmation"])
def test_revocation_generation_survives_turning_send_back_on(point):
    async def run():
        enabled = True
        entered = asyncio.Event()
        continue_request = asyncio.Event()
        trace = []
        writes = []

        async def dashboard(path, payload=None, *, timeout):
            trace.append(path)
            if payload is not None:
                writes.append(path)
            if path == "/api/jump" and payload.get("check_only"):
                if point == "preflight":
                    entered.set()
                    await continue_request.wait()
                return {"ok":True, "action":"validated"}
            if path == "/api/exit":
                return {"ok":True}
            if path == ROW:
                if "/api/exit" in trace:
                    if point == "stop_confirmation":
                        entered.set()
                        await continue_request.wait()
                    return {"agents":[roster_row(running=False)]}
                return {"agents":[roster_row()]}
            raise AssertionError("A revoked action must never resume")

        mobile = MobileSessions(SessionActions(dashboard), lambda: enabled)
        view = await mobile.request(dict(action="view", name=NAME), SCOPE)
        task = asyncio.create_task(mobile.request(dict(action="computer_use", value="control", ticket=view["ticket"]), SCOPE))
        await asyncio.wait_for(entered.wait(), 2)
        enabled = False
        mobile.clear()
        enabled = True
        continue_request.set()
        result = await task
        assert not result["ok"] and "Send from phone" in result["error"]
        assert result["stopped"] is (point == "stop_confirmation")
        assert writes == (["/api/jump", "/api/exit"] if point == "stop_confirmation" else ["/api/jump"])
    asyncio.run(run())


def test_session_flag_is_opt_in_to_preserve_old_terminal_clients():
    async def run():
        coordinator = InputCoordinator(SimpleNamespace(), None, enabled=True, session_controls=SimpleNamespace())
        base = dict(contract=CONTRACT, owner=SCOPE[0], reader_epoch=SCOPE[1])
        assert "session_controls" not in await coordinator.request("capability", base)
        legacy = await coordinator.request("capability", base, session_capability=True)
        assert legacy["session_controls"] is True and "session_resume" not in legacy
        current = await coordinator.request("capability", base, session_capability=True, session_resume_capability=True)
        assert current["session_controls"] is True and current["session_resume"] is True
        assert "session_speed" not in current
        speed = await coordinator.request("capability", base, session_capability=True, session_speed_capability=True)
        assert speed["session_speed"] is True
        assert "session_speed" not in await coordinator.request("capability", base, session_speed_capability=True)
    asyncio.run(run())


@pytest.mark.parametrize("speed_live", [True, False], ids=["offered", "not-offered"])
def test_the_phone_switches_the_speed_of_a_running_codex(speed_live):
    async def run():
        writes = []
        row = dict(roster_row(), **({"speed_live": True, "speed": "standard"} if speed_live else {}))

        async def dashboard(path, payload=None, *, timeout):
            if path in (ROW, "/api/agents?scope=live"):
                return {"agents": [row]}
            writes.append((path, payload))
            return {"ok": True, "action": "speed", "value": payload["speed"], "pending": True}

        mobile = MobileSessions(SessionActions(dashboard), lambda: True)
        view = await mobile.request(dict(action="view", name=NAME), SCOPE)
        result = await mobile.request(dict(action="speed", ticket=view["ticket"], value="fast"), SCOPE)
        if speed_live:
            assert result == {"ok": True, "result": "speed", "value": "fast", "pending": True}
            assert writes == [("/api/jump", {"session": NAME, "speed": "fast", "expected_start": LAUNCH})]
        else:
            assert not result["ok"] and writes == []
    asyncio.run(run())


@pytest.mark.parametrize("reenable", [False, True])
def test_saved_send_revocation_reaches_an_already_accepted_request(tmp_path, reenable):
    import json
    import os
    from mobile_access import saved_send_generation

    path = tmp_path / "mobile.json"

    def save(send):
        staged = path.with_suffix(".new")
        staged.write_text(json.dumps(dict(access=True, send=send, owner_login=SCOPE[0],
                                          policy_reviewed_at="2026-01-01T00:00:00Z")))
        staged.chmod(0o600)
        os.replace(staged, path)

    async def run():
        save(True)
        admitted = asyncio.Event()
        proceed = asyncio.Event()
        writes = []
        async def dashboard(route, payload=None, *, timeout):
            if payload is not None:
                writes.append(route)
            if route == ROW:
                if "/api/exit" in writes:
                    admitted.set()
                    await proceed.wait()
                    return {"agents":[roster_row(running=False)]}
                return {"agents":[roster_row()]}
            if route == "/api/exit":
                return {"ok":True}
            if payload.get("check_only"):
                return {"ok":True, "action":"validated"}
            raise AssertionError("Resume crossed a revoked Send grant")

        mobile = MobileSessions(SessionActions(dashboard), lambda: True,
                                saved_generation=lambda owner: saved_send_generation(owner, path))
        view = await mobile.request(dict(action="view", name=NAME), SCOPE, managed_send=True)
        task = asyncio.create_task(mobile.request(dict(action="computer_use", value="control", ticket=view["ticket"]),
                                                  SCOPE, managed_send=True))
        await asyncio.wait_for(admitted.wait(), 2)
        accepted = saved_send_generation(SCOPE[0], path)
        save(False)
        assert saved_send_generation(SCOPE[0], path) is None
        if reenable:
            save(True)
            assert saved_send_generation(SCOPE[0], path) != accepted
        proceed.set()
        result = await task
        assert mobile.generation == 0  # Settings was never opened.
        assert result == dict(ok=False, stopped=True, error="Resume skipped because Send from phone was turned off")
        assert writes == ["/api/jump", "/api/exit"]
    asyncio.run(run())


def test_off_restart_is_a_same_value_permission_change():
    async def run():
        original = roster_row()
        original["permission_controls"]["computer_use"]["value"] = "off"
        original["permission_batch"] = True
        stopped = roster_row(running=False)
        stopped["permission_controls"]["computer_use"]["value"] = "off"
        stopped["permission_controls"]["computer_use"]["action"] = "resume"
        stopped["permission_batch"] = True
        stopped["session_action_revision"] = LAUNCH
        calls = []
        async def dashboard(path, payload=None, *, timeout):
            calls.append((path, payload))
            if path == ROW:
                return {"agents":[stopped if any(route == "/api/exit" for route, _ in calls) else original]}
            if path == "/api/exit":
                return {"ok": True}
            if payload and payload.get("check_only"):
                return {"ok": True, "action": "validated"}
            return {"ok": True, "action": "resumed", "tools_changed": True}
        controls = MobileSessions(SessionActions(dashboard), lambda: True)
        view = await controls.request(dict(action="view", name=NAME), SCOPE, permission_batch=True)
        result = await controls.request(dict(action="computer_use", value="off",
                                             ticket=view["ticket"]), SCOPE)
        assert result == {"ok": True, "result": "restarted", "warning": ""}
        jump = [payload for path, payload in calls if path == "/api/jump" and payload.get("permission")]
        assert jump and jump[-1]["permission"] == {
            "history_session_id": "fixture-history", "computer_use": "off"}
    asyncio.run(run())


def test_computer_unavailable_reaches_the_reader_controls():
    async def run():
        row = roster_row("claude")
        row["permission_controls"]["computer_use"]["unavailable"] = {
            "view": {"reason": "cua-driver is not in ~/.claude.json"},
            "control": {"reason": "cua-driver is not in ~/.claude.json"},
        }
        async def dashboard(path, *, timeout):
            return {"agents": [row]}
        controls = MobileSessions(SessionActions(dashboard), lambda: True)
        result = await controls.request(dict(action="view", name=NAME), SCOPE, permission_batch=True)
        assert result["controls"]["computer_use"]["unavailable"] == {
            "view": "cua-driver is not in ~/.claude.json",
            "control": "cua-driver is not in ~/.claude.json",
        }
        assert result["controls"]["computer_use"]["options"] == ["off", "view", "control"]
    asyncio.run(run())


def test_unavailable_computer_choice_is_refused_before_jump():
    async def run():
        row = roster_row()
        row["permission_controls"]["computer_use"]["value"] = "off"
        row["permission_controls"]["computer_use"]["unavailable"] = {
            "view": {"reason": "cua-driver is not defined; add it to ~/.claude.json or choose Off (docs/computer-use.md)"},
        }
        calls = []
        async def dashboard(path, payload=None, *, timeout):
            calls.append(path)
            return {"agents": [row]}
        controls = MobileSessions(SessionActions(dashboard), lambda: True)
        view = await controls.request(dict(action="view", name=NAME), SCOPE, permission_batch=True)
        result = await controls.request(dict(action="computer_use", value="view", ticket=view["ticket"]), SCOPE)
        assert result["ok"] is False
        assert result["error"] == "cua-driver is not defined; add it to ~/.claude.json or choose Off (docs/computer-use.md)"
        assert "/api/jump" not in calls
    asyncio.run(run())


def test_ordinary_mobile_ticket_cannot_change_dsh_approval():
    from mobile_session import valid

    async def run():
        row = dict(roster_row("dsh"), approval_mode="workspace-write")
        row["permission_controls"]["approval_mode"] = dict(
            value="workspace-write", options=["danger-full-access"], can_change=True, action="restart")
        async def dashboard(path, payload=None, *, timeout):
            assert path == ROW and payload is None
            return {"agents": [row]}
        sessions = MobileSessions(SessionActions(dashboard), lambda: True)
        view = await sessions.request(dict(action="view", name=NAME), SCOPE)
        assert view["ticket"] and "approval_mode" not in view["controls"]
        request = dict(action="approval_mode", ticket=view["ticket"], value="danger-full-access")
        assert not valid(request) and not valid(dict(request, confirmed=True))
        assert not (await sessions.request(request, SCOPE))["ok"]
    asyncio.run(run())
