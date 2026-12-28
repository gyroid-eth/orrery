"""A resident agent outside tmux uses the existing no-terminal view."""
import json

import pytest
from test_conversation_review_regressions import cockpit, stable_roster

ROW = dict(name="GatewayFixture", program="hermes", harness_kind="hermes", category="agent", terminal=False,
           lifecycle="persistent", interaction="headless", parentless=True)


@pytest.mark.parametrize("live, label", [
    (dict(running=True, act_state="wait"), "Waiting"),
    (dict(running=True, act_state="work"), "Working"),
    (dict(running=True, act_state="stalled", stall_reason="telegram: retrying"), "Stalled · telegram: retrying"),
    (dict(running=False, act_state=None), "Offline"),
    (dict(running=None, act_state=None), "Status unknown"),
])
def test_status_is_named_and_no_action_is_offered(cockpit, live, label):
    js, wait, _, _, _ = cockpit
    row = json.dumps({**ROW, **live})
    # Every roster poll of the page answers with this row, as Telemetry would.
    js("""window.originalFetch=window.fetch;window.fetch=(url,...args)=>String(url).startsWith('/telemetry/agents')
      ?Promise.resolve(new Response(JSON.stringify({agents:[""" + row + """]}),{headers:{'Content-Type':'application/json'}}))
      :originalFetch(url,...args);rosterAnnotationEpoch++;
      window.gatewayRows=reconcileIncompleteRoster([""" + row + """]);liveRosterAgents=gatewayRows;renderRoster()""")
    assert js("gatewayRows.map(a=>a.rosterUnobserved===true)") == [False]
    tile = "document.querySelector('#roster [data-agent=GatewayFixture]')"
    wait(tile + "!==null")
    assert js(tile + ".querySelector('.agent-status').getAttribute('aria-label')") == label
    assert js("isBulkSelectableAgent(currentAgentNamed('GatewayFixture'))") is False
    js("setRosterSelectMode(true);tiles.get('GatewayFixture').click()")
    assert js("bulkSelectedAgents.size===0 && toastEl.textContent==='This agent has no terminal input'")
    js("setRosterSelectMode(false)")
    assert js("recipientRefusal(currentAgentNamed('GatewayFixture'))")
    js("jumpToSessionTarget('GatewayFixture')")
    assert js("[scrName.textContent,scrBadge.textContent,activeSession()]") == ["GatewayFixture", "no terminal", None]
    assert "runs outside ORRERY" in js("stageEmpty.textContent")
    assert js("promptSend.disabled") is True


def test_an_unobserved_agent_with_a_terminal_still_keeps_its_last_row(cockpit):
    js, _, _, _, _ = cockpit
    stable_roster(js)
    js("liveRosterAgents=[{name:'PaneFixture',category:'agent',running:true}]")
    assert js("reconcileIncompleteRoster([{name:'PaneFixture',category:'agent',running:null}])") == [
        {"name": "PaneFixture", "category": "agent", "running": True, "rosterUnobserved": True}]


def test_an_attachable_session_is_never_called_terminal_less(cockpit):
    js, _, _, _, _ = cockpit
    stable_roster(js)
    js("currentAgents.push(" + json.dumps({**ROW, "running": True}) + ");availableSessions.set('GatewayFixture',{})")
    assert js("agentHasNoTerminal('GatewayFixture')") is False
