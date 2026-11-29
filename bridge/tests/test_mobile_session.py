"""Session controls reuse desktop Telemetry actions with scoped, one-use reviews."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mobile_session import SessionControls
from mobile_input import CONTRACT, InputCoordinator, InputRefused

NAME = "FixtureTuring"
SCOPE = ("owner@example.test", "a" * 32)


def roster_row(harness="codex", *, running=True, options=("off", "temporary", "personal")):
    action = "restart" if running else "resume"
    return dict(name=NAME, category="agent" if running else "gone", running=running, created=100,
                program=harness, harness_kind=harness, parent_state="child", project_key="/workspace",
                history_session_id="fixture-history", history_binding="bound",
                permission_controls={
                    "computer_use": dict(value=None, observation_reason="Screen relay mode could not be verified",
                                         can_change=True, action=action),
                    "browser_use": dict(value=False, mode="off", options=list(options),
                                        unavailable={"personal":{"reason":"This harness cannot use My Chrome"}} if "personal" not in options else {},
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
            assert path == "/api/agents"
            return {"agents":[roster_row(harness, options=options)]}
        controls = SessionControls(dashboard, lambda: True)
        result = await controls.request(dict(action="view", name=NAME), SCOPE)
        assert result["can_exit"] and result["ticket"]
        assert result["controls"]["computer_use"]["options"] == ["off", "view", "control"]
        assert result["controls"]["computer_use"]["value"] is None
        assert result["controls"]["computer_use"]["observation"] == "Screen relay mode could not be verified"
        assert result["controls"]["browser_use"]["options"] == list(options)
        if "personal" not in options:
            assert result["controls"]["browser_use"]["unavailable"]["personal"] == "This harness cannot use My Chrome"
    asyncio.run(run())


@pytest.mark.parametrize("case", ["success", "invalidated", "different_scope", "preflight_refused",
                                   "changed_after_stop", "resume_refused", "disabled_after_check"])
def test_restart_sequence_and_failure_boundaries(case):
    async def run():
        calls = []
        enabled = True
        original = roster_row()
        stopped = roster_row(running=False)
        if case == "changed_after_stop":
            stopped["history_session_id"] = "another-history"
        async def dashboard(path, payload=None, *, timeout):
            nonlocal enabled
            calls.append((path, payload))
            if path == "/api/agents":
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
        controls = SessionControls(dashboard, lambda: enabled)
        view = await controls.request(dict(action="view", name=NAME), SCOPE)
        action = dict(action="browser_mode", value="personal", ticket=view["ticket"])
        scope = ("other@example.test", SCOPE[1]) if case == "different_scope" else SCOPE
        result = await controls.request(action, scope)
        assert result["ok"] is (case == "success")
        request = dict(session=NAME, open=False, open_terminal=False,
                       permission={"history_session_id":"fixture-history", "browser_mode":"personal"})
        stages = {
            "different_scope": [], "invalidated": [("/api/agents", None)],
            "preflight_refused": [("/api/agents", None), ("/api/jump", {**request, "check_only":True})],
        }
        checked = stages["preflight_refused"]
        exited = [*checked, ("/api/exit", {"session":NAME,"history_session_id":"fixture-history"}), ("/api/agents", None)]
        stages.update(disabled_after_check=checked, changed_after_stop=exited,
                      success=[*exited, ("/api/jump", request)], resume_refused=[*exited, ("/api/jump", request)])
        assert calls[1:] == stages[case]
        if case == "resume_refused":
            assert result["error"] == "Session stopped. Resume result: Resume refused"
        if case != "different_scope":
            assert not (await controls.request(action, SCOPE))["ok"]
            assert calls[1:] == stages[case]
    asyncio.run(run())


@pytest.mark.parametrize("fresh", [False, True])
def test_exit_waits_for_the_roster_and_preserves_fresh_identity(monkeypatch, fresh):
    monkeypatch.setattr("mobile_session.WAIT_STEP", 0)
    async def run():
        ref = dict(mail_instance_id="a"*32, mail_agent_id=9) if fresh else {}
        row = {**roster_row(), **ref}
        calls = []
        async def dashboard(path, payload=None, *, timeout):
            calls.append((path, payload))
            if path == "/api/exit":
                return {"ok":True}
            return {"agents":[row] if len(calls) <= 4 else []}
        controls = SessionControls(dashboard, lambda: True, fresh=fresh)
        if fresh:
            assert not (await controls.request(dict(action="view", name=NAME), SCOPE))["ok"]
        view = await controls.request(dict(action="view", name=NAME, **ref), SCOPE)
        result = await controls.request(dict(action="exit", ticket=view["ticket"]), SCOPE)
        assert result == {"ok":True,"result":"exited"}
        assert calls == [("/api/agents", None), ("/api/agents", None), ("/api/exit", dict(session=NAME, **ref)),
                         ("/api/agents", None), ("/api/agents", None)]
    asyncio.run(run())


def test_mobile_bridge_checks_gate_epoch_and_discards_review_when_disabled():
    async def run():
        writes = []
        async def dashboard(path, payload=None, *, timeout):
            if payload is not None:
                writes.append(payload)
            return {"agents":[roster_row()]}
        service = SessionControls(dashboard, lambda: coordinator.enabled)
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
