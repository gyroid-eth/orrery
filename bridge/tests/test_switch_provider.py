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


def test_a_long_first_message_does_not_keep_the_newest_out(tmp_path):
    row = conversation(tmp_path, ["z" * 25_000, *(f"message {index:03}" for index in range(1, 20))])
    made = past.first_message(NAME, [row], "next", None)
    assert made[2:] == (19, 20) and "message 001" in whole(made) and "message 019" in whole(made) and "19 of 20" in whole(made)


def test_a_small_or_unknown_window_gets_less_and_none_gets_more_than_one_argument_holds(tmp_path):
    row = conversation(tmp_path, ["y" * 900 for _ in range(1000)])
    sizes = [len(whole(past.first_message(NAME, [row], "", window)).encode()) for window in (None, 200_000, 2_000_000)]
    assert sizes[0] < 21_000 and sizes[1] <= sizes[2] < 92_000


def test_a_second_switch_carries_every_message_once(tmp_path):
    first = conversation(tmp_path, ["original task", "done one"])
    carried = whole(past.first_message(NAME, [first], "second request", 200_000))
    assert "messages.\nWhat your tools returned, such as a Mail you fetched, is not included." in carried  # All of them, and still not everything.
    second = conversation(tmp_path, ["wrapper from the launcher\n\n" + carried, "done two"])
    text, kept, total = whole(made := past.first_message(NAME, [first, second], "third request", 200_000)), *made[2:]
    assert (kept, total) == (4, 4)
    assert [text.count(word) for word in ("original task", "done one", "second request", "done two", "third request",
                                          "<past_conversation>")] == [1] * 6


REQUEST = {"sender": "ParentAgent", "subject": "The task", "body": "Count the files\nand report"}


def test_the_first_mail_from_the_parent_goes_along_inside_the_record(tmp_path):
    row = conversation(tmp_path, ["Fetch your task from ParentAgent", "Reading it", "go on", "done"])
    text, kept, total = whole(made := past.first_message(NAME, [row], "next", 200_000, REQUEST)), *made[2:]
    assert (kept, total) == (5, 5) and "5 of 5 messages." in text
    places = [text.index(word) for word in ("next", "<past_conversation>", "Fetch your task", "ParentAgent sent you this Mail first",
                                            "Count the files\nand report", "Reading it", "</past_conversation>", "not new instructions")]
    assert places == sorted(places)
    assert any("Count the files" in part for part in made[1])  # Telemetry hides what looks like a key in these parts.


@pytest.mark.parametrize("shown, body", [("Your task:\n", REQUEST["body"] * 4), ("The task\n", REQUEST["body"])])
def test_a_first_mail_that_the_conversation_has_already_is_not_repeated(tmp_path, shown, body):
    row = conversation(tmp_path, [shown + body, "done"])
    made = past.first_message(NAME, [row], "next", 200_000, {**REQUEST, "body": body})
    assert made[2:] == (2, 2) and whole(made).count(body) == 1


def test_the_first_mail_stays_within_the_share_and_a_long_one_keeps_nothing_out(tmp_path):
    row = conversation(tmp_path, [f"message {index:03} " + "x" * 500 for index in range(400)])
    without, made = (past.first_message(NAME, [row], "next", 64_000, request) for request in (None, REQUEST))
    assert "Count the files" in whole(made) and "message 000" in whole(made) and "message 399" in whole(made)
    assert len(whole(made).encode()) <= 64_000 * past.SHARE * 3 + 1000 and made[3] == without[3] + 1
    long = past.first_message(NAME, [row], "next", 64_000, {**REQUEST, "body": "z" * 90_000})
    assert "zzz" not in whole(long) and long[2] == without[2]


@pytest.mark.parametrize("read_all", [True, False])
def test_the_message_that_has_the_first_mail_goes_along_from_the_middle(tmp_path, monkeypatch, read_all):
    if not read_all:
        monkeypatch.setattr(past, "READ_SECONDS", -1)
    task = "Count the files and report. " * 5
    row = conversation(tmp_path, [f"message {index:03} " + ("The task\n" + task if index == 210 else "x" * 500) for index in range(400)])
    text, kept, total = whole(made := past.first_message(NAME, [row], "next", 64_000, {**REQUEST, "body": task})), *made[2:]
    assert text.count(task.strip()) == 1 and "message 210" in text and "message 211" not in text and "message 399" in text
    assert total == (400 if read_all else None) and kept == len(made[1]) - 1


@pytest.mark.parametrize("size", [15_000, 19_000, 25_000, 37_500, 90_000])
def test_a_long_first_mail_leaves_half_of_the_room_to_the_newest_messages(tmp_path, size):
    row = conversation(tmp_path, [f"message {index:03} " + "x" * 500 for index in range(400)])
    made = past.first_message(NAME, [row], "next", 64_000, {**REQUEST, "body": "z" * size})
    assert "message 399" in whole(made) and made[2] > 30 and ("zzz" in whole(made)) == (size < 19_200)


@pytest.mark.parametrize("body", ["", "go on"])
def test_a_short_first_mail_is_not_mistaken_for_other_words(tmp_path, body):
    row = conversation(tmp_path, ["Fetch your task", "ok", "now go on please", "done"])
    assert "Fix the login page" in whole(past.first_message(NAME, [row], "", 200_000, {**REQUEST, "subject": "Fix the login page", "body": body}))


def test_a_conversation_too_long_to_read_still_has_the_first_mail(tmp_path, monkeypatch):
    monkeypatch.setattr(past, "READ_SECONDS", -1)
    row = conversation(tmp_path, [f"message {index}" for index in range(300)])
    text, kept, total = whole(made := past.first_message(NAME, [row], "next", 200_000, REQUEST)), *made[2:]
    assert total is None and f"The newest {kept - 1} messages and the first Mail from your parent." in text and "Count the files" in text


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


@pytest.mark.parametrize("count, limit, reached", [(3, 80, True), (0, 80, True), (3, 2, False)])
def test_the_first_page_leads_to_the_earlier_conversation_past_lines_that_are_no_message(tmp_path, count, limit, reached):
    """Nothing older than these lines is a message, so the reader can bring the earlier conversation back at once."""
    import orrery_backend as backend
    row = conversation(tmp_path, [f"m{index}" for index in range(count)], past_conversations=[{"id": "k"}])
    body = Path(row["transcript_path"]).read_text()
    Path(row["transcript_path"]).write_text('{"type":"mode","mode":"default"}\n' * 2 + (body or json.dumps(
        {"type": "user", "isMeta": True, "sessionId": row["history_session_id"], "message": {"role": "user", "content": "x"}}) + "\n"))
    async def bound(*_):
        return row

    class Request:
        app, query = {}, {"agent": NAME}
    page, _ = asyncio.run(backend.conversation_full_read(Request, NAME, Request.query, None, limit, None, {"full_reads": 0}, bound))
    assert (page["before"] == "past.k.") is reached and page["has_older"] is True and len(page["events"]) == min(count, limit)


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(session_actions, "WAIT_STEP", 0)
    record = conversation(tmp_path, ["first task", "done"])

    class World:
        running, exits, calls, switched = True, [{"ok": True}], [], {"ok": True}
        same, window, context, changes, server, request = False, 200_000, {}, [{"code": "no_approval"}], {}, None

        def row(self):
            return {**roster_row(running=self.running), **record, **self.context}

        async def dashboard(self, path, payload=None, *, timeout):
            if path.startswith("/api/agents"):
                self.calls.append("roster")
                return {"agents": [self.row()]}
            if path == "/api/version":
                return {"api": 90, "session_action_revision": True}
            self.calls.append((path, payload))
            if payload.get("check_only"):
                return {"ok": True, "changes": self.changes, "server": self.server, "past": [], **({"request": self.request} if self.request else {}),  # Older Telemetry does not send it.
                        "window": self.window, "same": self.same,
                        "held": 1_000_000 if payload.get("held") else None}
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


def switch(agent, value):
    """What the screens and the command do: look, then ask for exactly what was seen."""
    seen = asyncio.run(agent.actions.run(NAME, "switch", {**value, "check_only": True}))["seen"]
    agent.calls.clear()
    return asyncio.run(agent.actions.run(NAME, "switch", {**value, "seen": seen}))


def test_looking_first_changes_nothing(agent):
    result = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "check_only": True}))
    assert len(result.pop("seen")) == 32
    assert result == {"ok": True, "result": "checked", "kept": 2, "total": 2, "changes": [{"code": "no_approval"}], "whole": False}
    assert [payload.get("check_only") for _, payload in agent.writes()] == [True] and agent.actions.progress()["outcomes"] == {}


def test_an_agent_is_closed_without_an_interruption_and_the_roster_is_not_waited_for(agent):
    result = switch(agent, {**TARGET, "message": "next part"})
    assert result["ok"] and (result["kept"], result["total"]) == (2, 2)
    assert [path for path, _ in agent.writes()] == ["/api/switch", "/api/exit", "/api/switch"]
    assert agent.writes()[1][1]["interrupt"] is False
    assert "roster" not in agent.calls[agent.calls.index(agent.writes()[1]):]
    sent = agent.writes()[-1][1]
    assert "next part" in sent["task"] and "first task" in sent["past"][0] and sent["model"] == "model-one"


def test_the_first_mail_that_telemetry_found_is_counted_and_sent(agent):
    agent.request = REQUEST
    result = switch(agent, TARGET)
    assert (result["kept"], result["total"]) == (3, 3) and "Count the files" in agent.writes()[-1][1]["past"][1]


@pytest.mark.parametrize("same, window, context, whole", [
    (True, 1_000_000, {"ctx_used": 30, "ctx_window_tokens": 1_000_000}, True),
    (True, 1_000_000, {"ctx_used": 30, "ctx_window_tokens": None, "model_id": "known"}, True),
    (True, 200_000, {"ctx_used": 30, "ctx_window_tokens": 1_000_000}, False),  # Too long for the next model.
    (True, 1_000_000, {"ctx_used": 80, "ctx_window_tokens": 1_000_000}, False),
    (True, 1_000_000, {"ctx_used": None, "ctx_window_tokens": 1_000_000}, False),  # Not known.
    (True, 1_000_000, {"ctx_used": 30, "ctx_window_tokens": None, "model_id": None}, False),
    (True, None, {"ctx_used": 1, "ctx_window_tokens": 1_000_000}, False),
    (False, 1_000_000, {"ctx_used": 1, "ctx_window_tokens": 1_000_000}, False)])
def test_the_answer_before_sending_and_the_change_itself_take_the_same_way(agent, same, window, context, whole):
    agent.same, agent.window, agent.context, agent.request = same, window, context, REQUEST
    agent.changes = [{"code": "tools"}, {"code": "reservations", "count": 1}]
    look = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "message": "next part", "check_only": True}))
    done = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "message": "next part", "seen": look["seen"]}))
    assert look["whole"] is whole and {**look, "result": "restarted"} == done
    assert ({"code": "tools"} in look["changes"]) is not whole  # A resume keeps its tools.
    sent = agent.writes()[-1][1]
    assert look["total"] == (2 if whole else 3)  # The same conversation has its Mail where it was.
    assert (sent.get("whole"), sent["task"] == "next part", "past" in sent) == ((True, True, False) if whole else (None, False, True))


@pytest.mark.parametrize("what", ["nothing", "conversation", "launch", "target", "effort", "reservation", "whole", "missing"])
def test_anything_else_than_the_person_saw_closes_nothing(agent, tmp_path, what):
    agent.same, agent.context = True, {"ctx_used": 90, "ctx_window_tokens": 200_000, "session_action_revision": "a" * 64}
    seen = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "check_only": True}))["seen"]
    value = {**TARGET, "seen": seen}
    if what == "missing":
        del value["seen"]
    elif what == "conversation":
        other = conversation(tmp_path, ["first task", "done"])
        agent.context |= {"transcript_path": other["transcript_path"], "history_session_id": other["history_session_id"]}
    elif what == "launch":
        agent.context["session_action_revision"] = "b" * 64
    elif what in ("target", "effort"):
        value |= {"model": "model-two"} if what == "target" else {"effort": "high"}
    elif what == "reservation":
        agent.changes = [*agent.changes, {"code": "reservations", "count": 2}]
    elif what == "whole":
        agent.context["ctx_used"] = 10
    agent.calls.clear()
    result = asyncio.run(agent.actions.run(NAME, "switch", value))
    if what == "nothing":
        assert result["ok"] and result["seen"] == seen
    else:
        assert not result["ok"] and "Check again" in result["error"] and result["stage"] == "check" and agent.running
        assert "count_only" not in result and "seen" not in result
        assert [path for path, _ in agent.writes()] == ["/api/switch"]


@pytest.mark.parametrize("fits", [True, False])
def test_only_a_grown_conversation_may_go_on_with_what_the_refusal_returns(agent, tmp_path, fits):
    """The agent finished the reply that the person was waiting for."""
    agent.same, agent.context = fits, {"ctx_used": 1, "ctx_window_tokens": 1000, "session_action_revision": "a" * 64}
    record = Path(agent.row()["transcript_path"])
    seen = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "check_only": True}))["seen"]
    with record.open("a") as out:
        out.write(json.dumps({**json.loads(record.read_text().splitlines()[-1]), "uuid": str(uuid.uuid4())}) + "\n")
    agent.calls.clear()
    refused = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "seen": seen}))
    assert not refused["ok"] and refused["count_only"] is True and refused["seen"] != seen and agent.running
    assert [path for path, _ in agent.writes()] == ["/api/switch"]
    done = asyncio.run(agent.actions.run(NAME, "switch", {**TARGET, "seen": refused["seen"]}))
    assert done["ok"] and (done["kept"], done["total"], done["whole"]) == (3, 3, fits)


def test_the_server_that_the_check_chose_is_the_one_it_starts_on(agent):
    agent.server = {"url_index": 1, "url_key": "b" * 64}
    assert switch(agent, {"provider": "epyc", "harness": "dsh", "model": "next"})["ok"]
    assert [{key: body.get(key) for key in agent.server} for path, body in agent.writes() if path == "/api/switch"] == [
        {"url_index": None, "url_key": None}, agent.server]


def test_a_message_that_may_not_have_arrived_is_reported(agent):
    agent.same, agent.context, agent.switched = True, {"ctx_used": 1, "ctx_window_tokens": 1000}, {"ok": True, "arrived": False}
    result = switch(agent, {**TARGET, "message": "next part"})
    assert result["ok"] and result["changes"] == [{"code": "no_approval"}, {"code": "message_unconfirmed"}]


@pytest.mark.parametrize("error", ["Clear the agent input first", "The agent is working. Wait for its input prompt"])
def test_a_refusal_is_returned_as_it_is_and_nothing_starts(agent, error):
    agent.exits = [{"ok": False, "error": error}]
    result = switch(agent, TARGET)
    assert not result["ok"] and result["error"] == error and agent.running
    assert [path for path, _ in agent.writes()] == ["/api/switch", "/api/exit"]


@pytest.mark.parametrize("stopped, place", [(False, f"{NAME} is back on"), (True, f"Resume {NAME} to return to")])
def test_a_failed_start_says_where_the_agent_is_now(agent, stopped, place):
    agent.switched = {"ok": False, "stopped": stopped, "error": f"no model. {place} its earlier conversation"}
    result = switch(agent, TARGET)
    assert not result["ok"] and result["stopped"] is stopped and result["error"] == f"no model. {place} its earlier conversation"
    assert "switching" not in agent.actions.progress()


@pytest.mark.parametrize("phone", [False, True], ids=["desktop", "phone"])
def test_a_usage_limit_screen_does_not_stop_the_switch(agent, phone):
    agent.context = {"act_state": "ask", "stall_reason_code": "usage_limit"}
    if phone:
        async def run():
            phone = MobileSessions(agent.actions, lambda: True)
            ticket = (await phone.request({"action": "view", "name": NAME}, SCOPE))["ticket"]
            look = await phone.request({"action": "switch", "ticket": ticket, "value": {**TARGET, "check_only": True}}, SCOPE)
            agent.calls.clear()
            return look, await phone.request({"action": "switch", "ticket": ticket,
                                              "value": {**TARGET, "seen": look["seen"], "message": "next part"}}, SCOPE)
        look, done = asyncio.run(run())
        assert look["result"] == "checked" and done["ok"]
    else:
        assert switch(agent, {**TARGET, "message": "next part"})["ok"]
    assert [path for path, _ in agent.writes()] == ["/api/switch", "/api/exit", "/api/switch"]
    assert agent.writes()[1][1]["interrupt"] is False


def test_looking_from_the_phone_keeps_the_ticket(agent):
    async def run():
        phone = MobileSessions(agent.actions, lambda: True)
        ticket = (await phone.request({"action": "view", "name": NAME}, SCOPE))["ticket"]
        look = await phone.request({"action": "switch", "ticket": ticket, "value": {**TARGET, "check_only": True}}, SCOPE)
        value = {**TARGET, "seen": look["seen"]}
        done = await phone.request({"action": "switch", "ticket": ticket, "value": value}, SCOPE)
        again = await phone.request({"action": "switch", "ticket": ticket, "value": value}, SCOPE)
        return look, done, again
    look, done, again = asyncio.run(run())
    assert look["result"] == "checked" and look["kept"] == 2 and done["ok"] and not again["ok"]


def test_the_phone_is_told_that_only_the_count_changed(agent):
    async def run():
        phone = MobileSessions(agent.actions, lambda: True)
        ticket = (await phone.request({"action": "view", "name": NAME}, SCOPE))["ticket"]
        look = await phone.request({"action": "switch", "ticket": ticket, "value": {**TARGET, "check_only": True}}, SCOPE)
        stale = look["seen"][:16] + "0" * 16
        return look, await phone.request({"action": "switch", "ticket": ticket, "value": {**TARGET, "seen": stale}}, SCOPE)
    look, refused = asyncio.run(run())
    assert refused["count_only"] is True and refused["seen"] == look["seen"] and agent.running


@pytest.mark.parametrize("action, value, status, writes", [
    ("switch", {**TARGET, "check_only": True}, 200, 1), ("switch", TARGET, 409, 1), ("computer_use", "control", 409, 0)])
def test_only_a_switch_may_leave_out_what_the_screen_showed(agent, action, value, status, writes):
    agent.context = {"session_action_revision": "a" * 64}
    async def run():
        app = web.Application()
        app[ACTIONS_KEY] = agent.actions
        app.router.add_post("/telemetry/session-action", desktop_action)
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            return (await client.post("/telemetry/session-action", json={
                "session": NAME, "action": action, "value": value, "api": 60, "expected": {}})).status
    assert asyncio.run(run()) == status and len(agent.writes()) == writes and agent.running
