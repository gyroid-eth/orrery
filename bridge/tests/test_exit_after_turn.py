"""Exit during a turn is accepted once and shown until Telemetry closes the agent.

Run from bridge/: ``python -m pytest tests/test_exit_after_turn.py``. The page
tests need ``ORRERY_CDP_URL``.
"""
import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from mobile_session import MobileSessions, valid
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


@pytest.mark.parametrize("seen", ["working", "waiting"])
def test_what_the_screen_said_reaches_telemetry_and_its_answer_comes_back(seen):
    async def run():
        actions, writes, _ = service({"ok": True, "actions": ["interrupted"], "interrupted": seen})
        answer = await press(actions, {**identity(), "stop_now": seen}, Prefer="respond-async")
        assert writes[0][1]["stop_now"] == seen and answer["interrupted"] == seen
        actions, writes, _ = service({"ok": False, "error": "It asks", "error_code": "exit_waiting", "stop_now": "waiting"})
        answer = await press(actions, identity(), Prefer="respond-async")
        assert (answer["ok"], answer["error_code"], answer["stop_now"]) == (False, "exit_waiting", "waiting")
        # Reboot can never stop a turn, and nothing else is a valid word.
        actions, writes, _ = service({"ok": True})
        await press(actions, {**identity(), "stop_now": seen})
        assert "stop_now" not in writes[0][1] and "after_turn" not in writes[0][1]
        actions, writes, _ = service({"ok": True})
        assert not (await press(actions, {**identity(), "stop_now": True}, Prefer="respond-async"))["ok"] and not writes
    asyncio.run(run())


SCOPE = ("owner@example.test", "a" * 32)


@pytest.mark.parametrize(("changes", "said"), [
    ({}, "available"), ({"exit_after_turn": True}, "booked"),
    ({"exit_after_turn": True, "exit_stop_now": True, "act_state": "work"}, "working"),
    ({"exit_after_turn": True, "exit_stop_now": True, "act_state": "ask"}, "waiting"),
])
def test_a_phone_or_another_computer_asks_and_is_told_the_same(changes, said):
    async def run():
        actions, writes, _ = service(BOOKED | {"stop_now": "working"}, **changes)
        phone = MobileSessions(actions, lambda: True)
        view = await phone.request({"action": "view", "name": "FixtureAgent"}, SCOPE, exit_after_turn=True)
        assert view["exit_after_turn"] == said
        order = {"action": "exit", "ticket": view["ticket"], "after_turn": True, "stop_now": "working"}
        assert valid(order) and not valid({**order, "stop_now": "x"}) and not valid({**order, "after_turn": 1})
        reply = await phone.request(order, SCOPE, exit_after_turn=True)
        assert reply == {"ok": True, "result": "booked", "stopped": False, "stop_now": "working"}
        assert writes[0][1]["after_turn"] is True and writes[0][1]["stop_now"] == "working"
        # Reboot from another computer, and older versions, send neither and wait for the stop.
        actions, writes, _ = service({"ok": True})
        phone = MobileSessions(actions, lambda: True)
        view = await phone.request({"action": "view", "name": "FixtureAgent"}, SCOPE)
        assert "exit_after_turn" not in view
        reply = await phone.request({"action": "exit", "ticket": view["ticket"]}, SCOPE)
        assert reply == {"ok": True, "result": "exited", "stopped": True} and "after_turn" not in writes[0][1]
    asyncio.run(run())


@pytest.mark.parametrize("reply, wire", [
    ({"ok": True, "interrupted": "waiting"}, {"ok": True, "result": "exited", "stopped": True, "interrupted": "waiting"}),
    ({"ok": False, "error": "It asks", "error_code": "exit_waiting", "stop_now": "waiting"},
     {"ok": False, "error": "It asks", "stopped": False, "stop_now": "waiting"}),
])
def test_a_phone_hears_what_was_stopped_and_what_can_be(reply, wire):
    async def run():
        actions, _, _ = service(reply)
        phone = MobileSessions(actions, lambda: True)
        view = await phone.request({"action": "view", "name": "FixtureAgent"}, SCOPE, exit_after_turn=True)
        order = {"action": "exit", "ticket": view["ticket"], "after_turn": True, "stop_now": "waiting"}
        assert await phone.request(order, SCOPE) == wire
    asyncio.run(run())


# ---- the page ----

def answer_exit(js, reply, status=200):
    js("""
      window.exitBodies=[];window.sendOther??=window.fetch;
      window.fetch=async(url,options)=>{
        if(url!=='/api/exit')return sendOther(url,options);
        exitBodies.push([JSON.parse(options.body),options.headers.Prefer||'']);
        return new Response(JSON.stringify(%s),{status:%d});
      };
    """ % (json.dumps(reply), status))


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


def test_the_bulk_list_tells_accepted_work_from_a_stop(roster):
    js, wait, state = roster
    state["failures"][("/api/exit", "IndigoFixture")] = "Exit was refused"
    answer_exit(js, BOOKED)
    js("""
      const booked=window.fetch;
      window.fetch=(url,options)=>url==='/api/exit'&&JSON.parse(options.body).session==='IndigoFixture'?sendOther(url,options):booked(url,options);
      for(const name of ['CopperFixture','IndigoFixture'])tiles.get(name).click();
      rosterBulkExit.click();rosterBulkExit.click();
    """)
    wait("document.getElementById('bulkExitResults').open")
    assert js("[...document.querySelectorAll('.bulk-exit-result-head span')].map(e=>e.textContent)") == [TEXT, "Exit not confirmed"]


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


LINE = "tiles.get('CopperFixture').querySelector('.roster-runtime').firstElementChild.textContent"
AGAIN = TEXT + " · Exit again to stop now"
DECLINE = "Waiting for your answer. Exit again to decline it and close"
PRESS = ("if(!rosterSelectMode)rosterSelectBtn.click();tiles.get('CopperFixture').click();"
         "rosterBulkExit.click();rosterBulkExit.click()")


def test_a_second_exit_stops_only_what_the_row_said(roster):
    js, wait, state = roster
    working = ACTIVE | {"act_state": "work", "session_action_revision": START}
    asking = working | {"act_state": "ask"}
    held = {"exit_after_turn": True, "exit_stop_now": True}
    answer_exit(js, BOOKED | {"stop_now": "working"})
    sent = "exitBodies.at(-1)[0].stop_now??null"

    def exits(rows, count):
        show(js, state, rows, TOP)
        js(PRESS)
        wait(f"exitBodies.length==={count}&&!rosterSelectMode")
        return js(sent)

    assert exits(working, 1) is None                      # the first press never stops a turn
    assert exits(working | {"exit_after_turn": True}, 2) == "working"  # this page's own answer offered it
    js("exitOffers.clear()")
    assert exits(working | {"exit_after_turn": True}, 3) is None       # a harness that cannot be stopped
    js("exitOffers.clear()")
    show(js, state, working | held, TOP)
    assert js(LINE) == AGAIN
    assert exits(working | held, 4) == "working"
    show(js, state, asking | held, TOP)
    assert js(LINE) == DECLINE
    # The narrow roster shows all of it: this press declines something.
    assert js("(e=>e.scrollWidth<=e.clientWidth&&e.scrollHeight<=e.clientHeight+1)(%s)" % LINE.removesuffix(".textContent"))
    assert exits(asking | held, 5) == "waiting"


def test_a_message_back_in_the_input_is_told_once(roster):
    js, wait, state = roster
    working = ACTIVE | {"act_state": "work", "session_action_revision": START}
    show(js, state, working | {"exit_after_turn": True, "exit_stop_now": True}, TOP)
    back = "Stopped. Your message is back in the input. Send or clear it, then Exit"
    answer_exit(js, {"ok": False, "error": back, "interrupted": "working"}, 409)
    js(PRESS)
    wait("exitBodies.length===1&&!rosterSelectMode")
    show(js, state, working | {"act_state": "wait"}, TOP)
    assert back in js("toastEl.textContent") and TEXT not in js("tiles.get('CopperFixture').textContent")


def test_an_approval_is_declined_only_after_the_row_said_so(roster):
    js, wait, state = roster
    asking = ACTIVE | {"act_state": "ask", "session_action_revision": START}
    show(js, state, asking, TOP)
    assert DECLINE not in js("tiles.get('CopperFixture').textContent")
    answer_exit(js, {"ok": False, "error": "x", "error_code": "exit_waiting", "stop_now": "waiting"}, 409)
    js(PRESS)
    wait("exitBodies.length===1&&!rosterSelectMode")
    assert DECLINE in js("toastEl.textContent") and js("'stop_now' in exitBodies[0][0]") is False
    show(js, state, asking, TOP)
    assert js(LINE) == DECLINE
    answer_exit(js, {"ok": True, "actions": ["exit-sent"], "interrupted": "waiting"})
    js(PRESS)
    wait("exitBodies.length===1&&!rosterSelectMode")
    assert js("exitBodies[0][0].stop_now") == "waiting"
    assert js("toastEl.textContent") == "BULK EXIT · 1 accepted · 1 declined a request"


def test_an_answered_approval_and_a_new_launch_drop_the_offer(roster):
    js, wait, state = roster
    asking = ACTIVE | {"act_state": "ask", "session_action_revision": START}
    offer = "exitOffers.set('CopperFixture',{original:currentAgentNamed('CopperFixture'),seen:'waiting',at:0})"
    for after in (asking | {"act_state": "work"}, asking | {"session_action_revision": "b" * 64}):
        show(js, state, asking, TOP)
        js(offer)
        show(js, state, after, TOP)
        assert js("exitOffers.size") == 0


def test_a_harness_that_cannot_be_stopped_asks_for_the_answer(roster):
    js, wait, state = roster
    answer_exit(js, {"ok": False, "error": "x", "error_code": "exit_waiting"}, 409)
    js(PRESS)
    wait("exitBodies.length===1&&!rosterSelectMode")
    assert "Waiting for your answer. Answer it, then try Exit again" in js("toastEl.textContent")
    assert js("exitOffers.size") == 0


def test_demo_hides_the_name_and_keeps_the_words(roster):
    js, wait, state = roster
    js("OrreryDemo.mask=()=>'AGENT'")
    answer_exit(js, BOOKED)
    js("tiles.get('CopperFixture').click();rosterBulkExit.click();rosterBulkExit.click()")
    wait("exitBodies.length===1&&!rosterSelectMode")
    js("exitBooked('CopperFixture',beginAgentExit('CopperFixture'),{stop_now:'working'})")
    assert js("toastEl.textContent") == f"AGENT · {AGAIN}"


def test_another_computers_agent_is_asked_the_same_way(roster):
    js, wait, state = roster
    js("""
      window.sent=[];window.peerAnswers={};
      acquireRemoteTerminalSession=async()=>({mode:'mobile_input',epoch:'e'.repeat(32)});
      remoteTabForParty=()=>({key:'FarFixture@machine-b',machine:'machine-b',name:'FarFixture'});
      remoteTabKeyOf=()=>'FarFixture@machine-b';
      const other=window.fetch;
      window.fetch=async(url,options)=>{
        if(!String(url).includes('/view/terminal/session'))return other(url,options);
        const body=JSON.parse(options.body);sent.push(body);
        const [status,reply]=peerAnswers[body.action];
        return new Response(JSON.stringify(reply),{status});
      };
      window.far={name:'FarFixture',running:true,act_state:'work'};
      window.farRow=document.createElement('div');
      farRow.innerHTML='<div class="cbody"><span class="roster-runtime"><span class="roster-model">Model</span></span></div>';
      window.farLine=()=>{paintPeerExitNote(farRow,far);return [...farRow.querySelectorAll('.roster-runtime')].filter(e=>!e.hidden).map(e=>e.textContent).join('|')};
      window.farExit=()=>exitPeerAgent(far).then(tab=>tab.booked?'booked':'closed',error=>error.message);
    """)
    view = lambda after=None: {"ok": True, "can_exit": True, "ticket": "t", **({"exit_after_turn": after} if after else {})}
    answers = lambda v, reply, status=200: js("peerAnswers=" + json.dumps({"view": [200, v], "exit": [status, reply]}))
    order = lambda: {key: value for key, value in js("sent.at(-1)").items() if key in ("after_turn", "stop_now")}
    closed = {"ok": True, "result": "exited", "stopped": True}
    booked = {"ok": True, "result": "booked", "stopped": False}

    # An older computer is asked as before, and shows nothing new.
    answers(view(), closed)
    assert js("farExit()") == "closed" and order() == {} and js("farLine()") == "Model"
    # It can wait but not be stopped: the row keeps saying only that.
    answers(view("available"), booked)
    assert js("farExit()") == "booked" and order() == {"after_turn": True} and js("farLine()") == TEXT
    answers(view("booked"), booked)
    assert js("farExit()") == "booked" and order() == {"after_turn": True}
    # The second press stops it, and only after the row said so.
    answers(view("working"), booked | {"stop_now": "working"})
    assert js("farExit()") == "booked" and order() == {"after_turn": True} and js("farLine()") == AGAIN
    answers(view("available"), booked | {"stop_now": "working"})  # Started again meanwhile: a first press.
    assert js("farExit()") == "booked" and order() == {"after_turn": True}
    js("far.act_state='ask'")
    assert js("farLine()") == DECLINE
    answers(view("waiting"), closed | {"interrupted": "waiting"})
    assert js("farExit()") == "closed" and order() == {"after_turn": True, "stop_now": "waiting"}
    assert js("farLine()") == "Model"
    # An approval on the first press.
    answers(view("available"), {"ok": False, "error": "It asks", "stopped": False, "stop_now": "waiting"})
    assert js("farExit()") == DECLINE and js("farLine()") == DECLINE
    # Reboot of another computer's agent never waits or stops a turn.
    answers(view("waiting"), {"ok": True, "result": "exited", "stopped": False})
    js("rebootPeerAgent(far).catch(()=>{})")
    wait("sent.at(-1).action==='exit'")
    assert order() == {}



def test_the_confirm_button_counts_what_it_stops_now(roster):
    js, wait, state = roster
    copper = ACTIVE | {"act_state": "work", "session_action_revision": START}
    indigo = TOP | {"act_state": "work", "session_action_revision": START}
    held = {"exit_after_turn": True, "exit_stop_now": True}
    js("""
      window.peerSent=[];
      acquireRemoteTerminalSession=async()=>({mode:'mobile_input',epoch:'e'.repeat(32)});
      remoteTabForParty=agent=>({key:remoteTabKeyOf(agent),machine:'machine-b',name:agent.name});
      remoteTabKeyOf=agent=>agent.name+'@machine-b';
      postPeerSession=async(machine,body)=>{
        if(body.action==='view')return {can_exit:true,ticket:'t',exit_after_turn:'working'};
        peerSent.push(body);return {ok:true,result:'exited',stopped:true};
      };
      window.pick=(names,peers)=>{
        setRosterSelectMode(true);
        for(const name of names)bulkSelectedAgents.add(name);
        for(const name of peers)bulkSelectedPeers.set(name,{name,isLocal:false,running:true,act_state:'work'});
        updateRosterBulkUI();rosterBulkExit.click();return rosterBulkExitLabel.textContent;
      };
    """)
    answer_exit(js, {"ok": True, "actions": ["exit-sent"]})
    show(js, state, copper, indigo)
    # Nothing is stopped: the words stay as they were.
    assert js("pick(['CopperFixture','IndigoFixture'],['FarFixture'])") == "Confirm Exit (3)"
    js("setRosterSelectMode(false)")
    # A turn, a request that waits for an answer, and another computer's agent.
    show(js, state, copper | held, indigo | held | {"act_state": "ask"})
    js("peerExits.set('FarFixture@machine-b',{booked:true,seen:'working',at:Date.now()})")
    label = js("""(()=>{
      const label=pick(['CopperFixture','IndigoFixture'],['FarFixture','OtherFixture']);
      rosterBulkExit.click();return label;
    })()""")
    assert label == "Confirm Exit 4 · 3 stop now"
    wait("exitBodies.length===2&&peerSent.length===2&&!bulkActionBusy")
    assert js("[...exitBodies.map(([body])=>body),...peerSent].filter(body=>body.stop_now).length") == 3

@pytest.mark.parametrize("reply", [
    {"ok": True, "actions": ["exit-sent"], "interrupted": "working"},
    BOOKED | {"stop_now": "working", "interrupted": "working"},  # Stopped, and Telemetry sends /exit a moment later.
])
def test_a_row_that_is_closing_asks_for_nothing_more(roster, reply):
    js, wait, state = roster
    held = ACTIVE | {"act_state": "work", "session_action_revision": START, "exit_after_turn": True, "exit_stop_now": True}
    show(js, state, held, TOP)
    assert js(LINE) == AGAIN
    answer_exit(js, reply)
    js(PRESS)
    wait("exitBodies.length===1&&!rosterSelectMode")
    assert js("exitBodies[0][0].stop_now") == "working"
    assert js("toastEl.textContent") == "BULK EXIT · 1 accepted"
    for state_shown in ("work", "ask", "question"):  # What the pane shows while it closes.
        show(js, state, held | {"act_state": state_shown}, TOP)
        text = js("tiles.get('CopperFixture').innerText")
        assert "Exiting CopperFixture" in text and "Exit again" not in text and TEXT not in text
    # It did not close: the row says again what another Exit does.
    js("clearAgentExit('CopperFixture',pendingAgentExits.get('CopperFixture'))")
    show(js, state, held, TOP)
    assert js(LINE) == AGAIN


# ruff: noqa: E731
