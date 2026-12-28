"""Header counts and destinations use the same roster snapshot."""
import os
from pathlib import Path

import pytest
from test_conversation_review_regressions import cockpit, stable_roster


def crew(cockpit):
    js, wait, client, _, enable = cockpit
    core = Path(os.getenv('ORRERY_TELEMETRY_DIR') or os.getenv('ORRERY_TEST_TELEMETRY_ROOT') or '') / 'dashboard/network_core.js'
    if not core.is_file():
        pytest.skip('telemetry network core unavailable')
    enable(count=1)
    stable_roster(js)
    js(core.read_text(encoding='utf-8'))
    js("""currentCrewPeerSnapshot=()=>({configured:true,machines:[
        {id:'a',name:'Studio',slug:'studio',isLocal:true},
        {id:'b',name:'Loft',slug:'loft',isLocal:false},
        {id:'c',isLocal:false,connection:{state:'connected',directory_stale:true,last_counts:{working:8,waiting:2}}}],
        agents:[{name:'CedarBohr',machine_id:'b',machine_slug:'loft',isLocal:false,
          program:'codex',history_binding:'bound',running:true,act_state:'work'}]});
        Object.assign(currentAgents[0],{running:true,act_state:'wait'});
        renderCrewCounts(currentAgents)""")
    return js, wait, client


def test_crew_counts_and_dismiss(cockpit):
    js, wait, client = crew(cockpit)
    js("liveRosterAgents=currentAgents.slice();setRosterSelectMode(true);toggleBulkAgent('ReviewFixture')")
    assert js("bulkSelectedAgents.has('ReviewFixture')")
    js("currentAgents.push(...Array.from({length:32},(_,i)=>({name:'Sample'+i,running:true,act_state:'wait'})));renderCrewCounts(currentAgents)")
    assert js("crewWait.textContent==='33' && !document.querySelector('.crew-list button')")
    js.press('[popovertarget=waiting]')
    wait("document.querySelectorAll('#waiting button').length===33")
    assert js("waiting.scrollHeight>waiting.clientHeight")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Escape', windowsVirtualKeyCode=27)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Escape', windowsVirtualKeyCode=27)
    assert js("rosterSelectMode && bulkSelectedAgents.has('ReviewFixture')")
    wait("!document.querySelector('.crew-list:popover-open')")
    js.press('[popovertarget=working]')
    wait("crewWork.textContent==='1' && document.querySelectorAll('#working button').length===1")
    for event in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=event, x=8, y=10, button='left', clickCount=1)
    wait("!document.querySelector('.crew-list:popover-open')")


def test_crew_focus_survives_preceding_agent_leaving(cockpit):
    js, wait, _ = crew(cockpit)
    js("currentAgents.push(...['B','C'].map(name=>({name,running:true,act_state:'wait'})));renderCrewCounts(currentAgents)")
    js.press('[popovertarget=waiting]')
    wait("document.activeElement===waiting.firstElementChild")
    js("waiting.children[1].focus();currentAgents[0].act_state='work';renderCrewCounts(currentAgents)")
    assert js("document.activeElement===waiting.firstElementChild && document.activeElement.key==='B'")


def test_crew_opens_peer(cockpit):
    js, wait, client = crew(cockpit)
    js.press('[popovertarget=working]')
    wait("document.activeElement.matches('#working button')")
    assert js("document.activeElement.getAttribute('aria-label')") == 'CedarBohr · Loft'
    js.press('#working button')
    wait("activeSession()==='CedarBohr@loft' && !document.querySelector('.crew-list:popover-open')")
