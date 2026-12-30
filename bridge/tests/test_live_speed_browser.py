"""The agent card's Fast button for a running Codex, beside the effort slider."""
from test_conversation_review_regressions import cockpit, stable_roster  # noqa: F401

SETUP = """window.fixture={name:'CopperFixture',program:'codex-cli',harness_kind:'codex',running:true,
    category:'agent',act_state:'work',speed_live:true,speed:null,model_id:'gpt-6.3-astra',
    efforts:['max','persistent'],effort:'persistent',effort_live:true,session_action_revision:'a'.repeat(64)};
  permissionApi=90;permissionApiCheckedAt=performance.now();effortChangeSupported=true;
  window.changes=[];window.reread=null;
  window.draw=()=>{currentAgents=[fixture];liveRosterAgents=[fixture];renderRoster();showAgentDetail(tiles.get(fixture.name));};
  window.fast=()=>agentDetail.querySelector('[data-live-fast]');
  window.shown=()=>[fast().textContent.trim(),fast().getAttribute('aria-pressed')];
  const previous=window.fetch;
  window.fetch=async(url,options)=>{
    if(url==='/api/version')return Response.json({api:90,runtime_mode:'legacy'});
    if(url==='/telemetry/agents?name=CopperFixture')return Response.json({agents:[{...fixture,speed:reread}]});
    if(url!=='/telemetry/session-action')return previous(url,options);
    const request=JSON.parse(options.body);changes.push(request);
    return new Promise(done=>window.finish=()=>done(Response.json(
      {ok:true,result:request.action,value:request.value,pending:true})));
  };
  draw();0"""


def test_fast_reads_an_unknown_speed_again_and_follows_the_roster(cockpit):  # noqa: F811
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js(SETUP)
    assert js("shown()") == ["Fast ?", "mixed"]
    js("fast().click()")
    wait("toastEl.textContent.includes('could not be read, so nothing was sent')")
    assert js("changes.length") == 0
    js("reread='fast';fast().click()")
    wait("changes.length===1")
    assert js("[changes[0].action,changes[0].value,changes[0].expected.session_action_revision]") == [
        "speed", "standard", "a" * 64]
    js("finish()")
    wait("toastEl.textContent.includes('Standard speed requested. Applies from the next reply.')")
    # A request is not proof: the button changes when the roster reads the new speed.
    assert js("shown()") == ["Fast ?", "mixed"]
    js("fixture.speed='standard';draw();0")
    assert js("shown()") == ["Fast", "false"]
    js("fast().click()")
    wait("changes.length===2")
    assert js("changes[1].value") == "fast"
    js("finish();fixture.speed='fast';draw();0")
    assert js("shown()") == ["Fast", "true"]


def test_fast_waits_while_a_setting_is_sent_even_across_redraws(cockpit):  # noqa: F811
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js(SETUP)
    js("fixture.speed='standard';fixture.effort='max';draw();0")
    js("window.waiting=()=>fast().getAttribute('aria-disabled')==='true';0")
    for count, action in enumerate(("speed", "effort"), 1):
        if action == "speed":
            js("fast().click()")
        else:
            js("""(()=>{const input=agentDetail.querySelector('.effort-range');input.value='1';
                input.dispatchEvent(new Event('input'));input.dispatchEvent(new Event('change'))})()""")
        wait(f"changes.length==={count}&&changes.at(-1).action==='{action}'")
        assert js("waiting()")
        js("window.old=fast();fixture.cwd='/workspace/'+changes.length;draw();0")
        assert js("!old.isConnected&&waiting()")
        js("fast().click()")  # a press while waiting sends nothing
        assert js(f"changes.length==={count}")
        js("finish()")
        wait("!waiting()")


def test_a_keyboard_press_keeps_the_card_open(cockpit):  # noqa: F811
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js(SETUP)
    js("fixture.speed='standard';fixture.effort='max';draw();0")
    presses = (("fast()", "Enter", 13, "\r"), ("agentDetail.querySelector('.effort-range')", "ArrowRight", 39, ""))
    for count, (target, key, key_code, text) in enumerate(presses, 1):
        js(f"{target}.focus();0")
        for event in ("keyDown", "keyUp"):
            client.call("Input.dispatchKeyEvent", type=event, key=key, code=key, windowsVirtualKeyCode=key_code,
                        **({"text": text} if text and event == "keyDown" else {}))
        wait(f"changes.length==={count}")
        js("new Promise(done=>setTimeout(done,400))")  # past the card's close delay
        assert js(f"[agentDetail.hidden,document.activeElement==={target}]") == [False, True]
        js("finish()")
