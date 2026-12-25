"""Exit during a turn is accepted once and shown until Telemetry closes the agent.

Run from bridge/: ``python -m pytest tests/test_exit_after_turn.py``. The page
tests need ``ORRERY_CDP_URL``.
"""
import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from session_actions import ACTIONS_KEY, SessionActions, desktop_exit
from tests.test_exit_mail_identity import identity, row
from tests.test_roster_bulk_reboot import ACTIVE, TOP, roster  # noqa: F401

START = "a" * 64
BOOKED = {"ok": True, "booked": True, "actions": ["exit-booked"]}
TEXT = "Closes when the work is done"


def service(reply, **changes):
    original, writes, audits = {**row(), **changes}, [], []

    async def dashboard(path, payload=None, *, timeout):
        if path.startswith("/api/agents"):
            closed = writes and not reply.get("booked")
            return {"agents": [{**original, "running": False, "category": "gone"} if closed else original]}
        if path == "/api/version":
            return {"api": 90, "session_action_revision": True}
        writes.append((path, payload))
        return reply

    return SessionActions(dashboard, audit=lambda *line: audits.append(line)), writes, audits


async def press(actions, body, **headers):
    app = web.Application()
    app[ACTIONS_KEY] = actions
    app.router.add_post("/api/exit", desktop_exit)
    async with TestClient(TestServer(app)) as client:
        response = await client.post("/api/exit", json=body, headers=headers)
        return await response.json()


def test_the_exit_button_may_wait_and_is_not_remembered_as_sent():
    async def run():
        actions, writes, audits = service(BOOKED)
        for _ in range(2):
            answer = await press(actions, identity(), Prefer="respond-async")
            assert answer["ok"] and answer["booked"] is True and answer["stopped"] is False
        assert [payload["after_turn"] for _, payload in writes] == [True, True]
        assert audits == [("exit", "FixtureAgent", "accepted", "after-turn")] * 2
        assert actions.progress()["outcomes"]["FixtureAgent"]["result"] == "booked"
    asyncio.run(run())


@pytest.mark.parametrize("body, headers", [
    ({}, {}),                                                                 # Reboot
    ({"history_session_id": "fixture-history"}, {"Prefer": "respond-async"}),  # a verified conversation
])
def test_an_exit_that_something_follows_never_waits_for_the_turn(body, headers):
    async def run():
        actions, writes, _ = service({"ok": True})
        answer = await press(actions, {**identity(), **body}, **headers)
        assert answer["ok"] and answer["stopped"] is True
        assert "after_turn" not in writes[0][1]
    asyncio.run(run())


def test_a_permission_change_and_an_older_telemetry_stay_as_they_were():
    async def run():
        actions, writes, _ = service({"ok": True, "actions": ["exit-sent"]})
        answer = await press(actions, identity(), Prefer="respond-async")
        assert answer["ok"] and answer["result"] == "sent" and "booked" not in answer
        again = await press(actions, identity(), Prefer="respond-async")
        assert again == {**again, "ok": False, "error": "Exit was already requested"}
        original = row()
        actions, writes, _ = service({"ok": True})
        await actions._stop(original, {}, lambda: True, history="fixture-history", permission=False)
        assert "after_turn" not in writes[0][1]
    asyncio.run(run())


# ---- the page ----

def answer_exit(js, reply, status=200):
    js("""
      window.exitBodies=[];const sendOther=window.fetch;
      window.fetch=async(url,options)=>{
        if(url!=='/api/exit')return sendOther(url,options);
        exitBodies.push([JSON.parse(options.body),options.headers.Prefer||'']);
        return new Response(JSON.stringify(%s),{status:%d});
      };
    """ % (__import__("json").dumps(reply), status))


def show(js, state, *rows):
    state["checks"] = [(200, list(rows))]
    js("window.fetch.scope=1;(async()=>{const kept=window.fetch;window.fetch=fixtureFetch;"
       "try{await pollAgents()}finally{window.fetch=kept}})()")


def test_the_row_says_so_until_it_closes_and_the_agent_stays_usable(roster):
    js, wait, state = roster
    answer_exit(js, BOOKED)
    js("tiles.get('CopperFixture').click();rosterBulkExit.click();rosterBulkExit.click()")
    wait("!rosterSelectMode&&exitBodies.length===1")
    assert js("pendingAgentExits.size") == 0
    assert js("exitBodies[0][1]") == "respond-async"
    working = ACTIVE | {"act_state": "work", "session_action_revision": START}
    show(js, state, working | {"exit_after_turn": True}, TOP)
    line = "tiles.get('CopperFixture').querySelector('.roster-runtime').firstElementChild.textContent"
    assert js(line) == TEXT
    assert js("tiles.get('CopperFixture').querySelector('.agent-status').ariaLabel") == TEXT
    assert js("tiles.get('CopperFixture').classList.contains('working')")
    assert js("!tiles.get('CopperFixture').hasAttribute('data-exiting')&&!pendingAgentAction('CopperFixture')")
    js("toastEl.textContent=''")
    show(js, state, TOP)
    assert js("!tiles.has('CopperFixture')&&toastEl.textContent===''")


def test_a_cancelled_request_is_told_once(roster):
    js, wait, state = roster
    working = ACTIVE | {"act_state": "work", "session_action_revision": START}
    show(js, state, working | {"exit_after_turn": True}, TOP)
    show(js, state, working, TOP)
    assert js("toastEl.textContent") == "CopperFixture is still open · Exit was cancelled"
    assert TEXT not in js("tiles.get('CopperFixture').textContent")
    js("toastEl.textContent=''")
    show(js, state, working | {"task": "Next"}, TOP)
    assert js("toastEl.textContent") == ""
    # A new launch under the same name was never asked to close.
    show(js, state, working | {"exit_after_turn": True}, TOP)
    show(js, state, working | {"session_action_revision": "b" * 64}, TOP)
    assert js("toastEl.textContent") == ""


def test_demo_hides_the_name_and_keeps_the_words(roster):
    js, wait, state = roster
    js("OrreryDemo.mask=()=>'AGENT'")
    answer_exit(js, BOOKED)
    js("tiles.get('CopperFixture').click();rosterBulkExit.click();rosterBulkExit.click()")
    wait("exitBodies.length===1&&!rosterSelectMode")
    js("exitBooked('CopperFixture',beginAgentExit('CopperFixture'))")
    assert js("toastEl.textContent") == f"AGENT · {TEXT}"
