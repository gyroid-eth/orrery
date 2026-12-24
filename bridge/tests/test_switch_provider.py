"""Continue an agent under the same name on another provider."""
import asyncio
import json
from pathlib import Path
import sys
import uuid

import pytest
from aiohttp import test_utils, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import past_conversations as past
import session_actions
from conversation_readers import HistoryUnavailable
from mobile_session import MobileSessions
from session_actions import ACTIONS_KEY, SessionActions, desktop_action
from test_mobile_session import NAME, SCOPE, roster_row

TARGET = {"provider": "codex", "model": "model-one"}


def conversation(folder, texts, **row):
    """A made-up Claude record; the person and the agent take turns."""
    sid = str(uuid.uuid4())
    path = folder / f"{sid}.jsonl"
    with path.open("w") as out:
        for index, text in enumerate(texts):
            role = "assistant" if index % 2 else "user"
            out.write(json.dumps({"type": role, "uuid": str(uuid.uuid4()), "sessionId": sid, "cwd": str(folder),
                                  "timestamp": "2026-12-24T00:00:00.000Z", "message": {
                                      "role": role, "content": [{"type": "text", "text": text}] if index % 2 else text}}) + "\n")
    return {"program": "claude-code", "history_binding": "bound", "history_session_id": sid, "transcript_path": str(path), **row}


def whole(parts):
    return parts[0] + "\n\n".join(parts[1])


def test_the_first_and_the_newest_messages_are_carried_within_the_share(tmp_path):
    row = conversation(tmp_path, [f"message {index:03} " + "x" * 500 for index in range(400)])
    text, kept, total = whole(made := past.first_message(NAME, [row], "do the next part", 64_000)), *made[2:]
    assert total == 400 and 60 < kept < 80 and len(text.encode()) < 64_000 * 0.2 * 3 + 1000
    assert text.index("do the next part") < text.index("<past_conversation>")
    assert "message 000" in text and "message 001" not in text and "message 399" in text
    assert f"{kept} of 400 messages." in text and f"orrery-find\" WORD --agent {NAME}" in text


def test_a_small_or_unknown_window_gets_less_and_none_gets_more_than_one_argument_holds(tmp_path):
    row = conversation(tmp_path, ["y" * 900 for _ in range(1000)])
    sizes = [len(whole(past.first_message(NAME, [row], "", window)).encode()) for window in (None, 200_000, 2_000_000)]
    assert sizes[0] < 21_000 and sizes[1] <= sizes[2] < 92_000


def test_a_second_switch_carries_every_message_once(tmp_path):
    first = conversation(tmp_path, ["original task", "done one"])
    carried = whole(past.first_message(NAME, [first], "second request", 200_000))
    second = conversation(tmp_path, ["wrapper from the launcher\n\n" + carried, "done two"])
    text, kept, total = whole(made := past.first_message(NAME, [first, second], "third request", 200_000)), *made[2:]
    assert (kept, total) == (4, 4)
    assert [text.count(word) for word in ("original task", "done one", "second request", "done two", "third request",
                                          "<past_conversation>")] == [1] * 6


def test_the_reader_pages_through_every_earlier_conversation(tmp_path):
    rows = [conversation(tmp_path, [f"c{number} m{index}" for index in range(5)], id=str(number)) for number in range(3)]
    before, said, seen = "past.2.", [], set()
    while before:
        page = past.older_page(rows, before, 2)
        said[:0] = [event["text"] for event in page["events"]]
        seen |= {event["id"] for event in page["events"]}
        assert page["has_older"] is (page["before"] is not None)
        before = page["before"]
    assert said == [f"c{number} m{index}" for number in range(3) for index in range(5)] and len(seen) == 15
    with pytest.raises(HistoryUnavailable):
        past.older_page(rows, "past.9.", 2)


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(session_actions, "WAIT_STEP", 0)
    record = conversation(tmp_path, ["first task", "done"])

    class World:
        running, exits, calls, switched = True, [{"ok": True}], [], {"ok": True, "changes": [{"code": "no_approval"}]}

        def row(self):
            return {**roster_row(running=self.running), **record}

        async def dashboard(self, path, payload=None, *, timeout):
            if path.startswith("/api/agents"):
                self.calls.append("roster")
                return {"agents": [self.row()]}
            if path == "/api/version":
                return {"api": 90, "session_action_revision": True}
            self.calls.append((path, payload))
            if payload.get("check_only"):
                return {"ok": True, "changes": [{"code": "no_approval"}], "past": [], "window": 200_000}
            if path == "/api/exit":
                answer = self.exits.pop(0)
                self.running = not answer["ok"]
                return answer
            return self.switched

        def writes(self):
            return [call for call in self.calls if call != "roster"]

    world = World()
    world.calls = []
    world.actions = SessionActions(world.dashboard)
    return world


def test_looking_first_changes_nothing(agent):
    result = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "check_only": True}))
    assert result == {"ok": True, "result": "checked", "kept": 2, "total": 2, "changes": [{"code": "no_approval"}]}
    assert [payload.get("check_only") for _, payload in agent.writes()] == [True] and agent.actions.progress()["outcomes"] == {}


def test_a_working_agent_is_closed_when_it_can_be_and_the_roster_is_not_waited_for(agent):
    agent.exits = [{"ok": False, "error": "The agent is working. Wait for it"}, {"ok": True}]
    result = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "message": "next part"}))
    assert result["ok"] and (result["kept"], result["total"]) == (2, 2)
    assert [path for path, _ in agent.writes()] == ["/api/switch", "/api/exit", "/api/exit", "/api/switch"]
    assert "roster" not in agent.calls[agent.calls.index(agent.writes()[1]):]
    sent = agent.writes()[-1][1]
    assert "next part" in sent["task"] and "first task" in sent["past"][0] and sent["model"] == "model-one"


def test_another_refusal_is_returned_as_it_is_and_nothing_starts(agent):
    agent.exits = [{"ok": False, "error": "Clear the agent input first"}]
    result = asyncio.run(agent.actions.run(NAME, "switch", TARGET))
    assert not result["ok"] and result["error"] == "Clear the agent input first" and agent.running
    assert [path for path, _ in agent.writes()] == ["/api/switch", "/api/exit"]


def test_a_failed_start_says_where_the_agent_is_now(agent):
    agent.switched = {"ok": False, "error": f"no model. {NAME} is back on its earlier conversation"}
    result = asyncio.run(agent.actions.run(NAME, "switch", TARGET))
    assert not result["ok"] and result["error"].endswith("is back on its earlier conversation")
    assert "switching" not in agent.actions.progress()


def test_looking_from_the_phone_keeps_the_ticket(agent):
    async def run():
        phone = MobileSessions(agent.actions, lambda: True)
        ticket = (await phone.request({"action": "view", "name": NAME}, SCOPE))["ticket"]
        look = await phone.request({"action": "switch", "ticket": ticket, "value": {**TARGET, "check_only": True}}, SCOPE)
        done = await phone.request({"action": "switch", "ticket": ticket, "value": TARGET}, SCOPE)
        again = await phone.request({"action": "switch", "ticket": ticket, "value": TARGET}, SCOPE)
        return look, done, again
    look, done, again = asyncio.run(run())
    assert look["result"] == "checked" and look["kept"] == 2 and done["ok"] and not again["ok"]


@pytest.mark.parametrize("action, value, accepted", [("switch", TARGET, True), ("computer_use", "control", False)])
def test_only_a_switch_may_leave_out_what_the_screen_showed(agent, action, value, accepted):
    async def run():
        app = web.Application()
        app[ACTIONS_KEY] = agent.actions
        app.router.add_post("/telemetry/session-action", desktop_action)
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            answer = await client.post("/telemetry/session-action", json={
                "session": NAME, "action": action, "value": value, "api": 60, "expected": {}})
            return await answer.json()
    assert asyncio.run(run())["ok"] is accepted and bool(agent.writes()) is accepted
