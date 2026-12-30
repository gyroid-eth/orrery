"""Enter sends dictated text wherever the focus was, and stays with whatever the person used last."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_review_regressions import cockpit, open_agents_fixture, select_default_view  # noqa: E402,F401
from test_model_switch_browser import SETUP as MODEL_SWITCH  # noqa: E402
import test_voice_fold as fold  # noqa: E402

TERMINAL = "panes.get(activeId).term.textarea"
ROW = "rosterEl.querySelector('[data-agent=\"Example\"]')"


def press(client, key="Enter", **more):
    code = {"Enter": 13, "Tab": 9, "ArrowUp": 38, "ArrowDown": 40}.get(key, ord(key[0].upper()))
    text = {"Enter": "\r"}.get(key, key if len(key) == 1 else "")
    client.call("Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code,
                **({"text": text} if text else {}), **more)
    client.call("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code)


def click(client, js, element):
    x, y = js(f"(()=>{{const r={element}.getBoundingClientRect();return [r.left+Math.min(40,r.width/2),r.top+r.height/2]}})()")
    for kind in ("mousePressed", "mouseReleased"):
        client.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)


def dictate(cockpit, monkeypatch, program="codex", text="Run the tests"):
    """Start Dictation with the real terminal and composer. The send stops once it is recorded."""
    js, wait, client, _, _ = cockpit
    opened = open_agents_fixture

    def open_fixture(page, _programs, **options):
        # The Reader would cover the terminal.
        select_default_view(js, "terminal")
        result = opened(page, {"Example": program, "Other": program}, **options)
        js("""window.sent=[];window.keys=[];
          // Every send asks who it is for. Record it there and stop.
          addresseesFor=draft=>{sent.push(draft);promptInput.value='';promptCard.refresh();throw 'recorded'};
          addEventListener('error',event=>{if(event.error==='recorded')event.preventDefault()});
          // This gateway can say when the last words are in.
          const json=Response.json.bind(Response);
          Response.json=(value,...rest)=>json(value.ticket?{...value,finish:true}:value,...rest);""")
        return result

    monkeypatch.setattr(fold, "open_agents_fixture", open_fixture)
    fold.start_voice(cockpit)
    js("finishStartup()")
    wait("voiceStatus.textContent==='Listening'")
    js("""// A terminal takes the focus only after its first picture.
      endPaneSnapshot(panes.get(activeId));
      panes.get(activeId).term.onData(data=>keys.push(data))""")
    wait(f"getComputedStyle({TERMINAL}).visibility==='visible'")

    def say(words=text):
        js(f"emit({{generation:window.generation??0,text:{words!r}}})")
        wait("promptInput.value!==''")
    return js, wait, client, say


@pytest.mark.parametrize("program", ["claude", "codex", "dsh", "hermes", "antigravity"])
def test_enter_in_the_terminal_sends_dictated_text(cockpit, monkeypatch, program):
    js, wait, client, say = dictate(cockpit, monkeypatch, program)
    js(TERMINAL + ".focus()")
    say()
    # The text alone does not move the focus.
    assert js(f"document.activeElement==={TERMINAL}")
    press(client)
    assert js("[sent,keys]") == [["Run the tests"], []]
    # A second Enter must not reach the terminal by accident.
    press(client)
    assert js("[keys,document.activeElement===promptInput]") == [[], True]


# The microphone stays in the footer while the Dictation mode key lives in the closed picker.
@pytest.mark.parametrize("focus", ["voiceClose", ROW, "document.body", "reader"])
def test_enter_elsewhere_sends_dictated_text(cockpit, monkeypatch, focus):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    if focus == "reader":
        js("conversationView.open()")
        wait("document.querySelector('.conversation-panel')?.getClientRects().length>0")
        js("""(()=>{const panel=document.querySelector('.conversation-panel');
          window.spot=panel.querySelector('[tabindex],button,a')??panel;spot.focus()})()""")
        focus = "spot"
    js("document.activeElement.blur()" if focus == "document.body" else focus + ".focus()")
    assert js("document.activeElement===" + focus)
    say()
    press(client)
    assert js("sent") == ["Run the tests"]


def test_enter_stays_with_another_field(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js("window.field=document.createElement('input');document.body.append(field);"
       "field.addEventListener('keydown',e=>{if(e.key==='Enter')keys.push('field')});field.focus()")
    say()
    press(client)
    assert js("[sent,keys,promptInput.value]") == [[], ["field"], "Run the tests"]


@pytest.mark.parametrize("act", ["click", "type", "shift-enter"])
def test_enter_stays_with_a_terminal_used_after_the_text(cockpit, monkeypatch, act):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js(TERMINAL + ".focus()")
    say()
    if act == "click":
        click(client, js, "panes.get(activeId).term.element")
    elif act == "type":
        press(client, "ArrowDown")
    else:
        press(client, modifiers=8)
    js("keys.length=0;" + TERMINAL + ".focus()")
    press(client)
    assert js("[sent,keys]") == [[], ["\r"]]
    # More speech is the last act again.
    say("and the docs")
    press(client)
    assert js("sent.length") == 1


def test_enter_stays_with_a_control_that_took_the_focus(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js("window.ask=document.createElement('button');ask.onclick=()=>keys.push('ask');document.body.append(ask);voiceClose.focus()")
    say()
    js("ask.focus()")
    press(client)
    assert js("[sent,keys]") == [[], ["ask"]]


def test_enter_is_unchanged_without_dictated_text(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    # Nothing said, then typed text, then text typed after a send.
    js("promptInput.value='';" + TERMINAL + ".focus()")
    press(client)
    js("promptInput.value='typed';" + TERMINAL + ".focus()")
    press(client)
    assert js("[sent,keys]") == [[], ["\r", "\r"]]
    js("promptInput.value=''")
    say()
    press(client)
    assert js("[sent.length,document.activeElement===promptInput]") == [1, True]
    press(client, "x")
    js(TERMINAL + ".focus();keys.length=0")
    press(client)
    assert js("[sent.length,keys]") == [1, ["\r"]]


def test_a_conversion_and_a_held_enter_do_not_send(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js("voiceClose.focus()")
    say()
    js("""for(const more of [{isComposing:true},{keyCode:229},{repeat:true}])
      document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,...more}))""")
    assert js("sent") == []


@pytest.mark.parametrize("mode", ["voiceTalk", "voiceClose"])
def test_enter_is_unchanged_in_converse_and_after_voice_ends(cockpit, monkeypatch, mode):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    say()
    js(mode + ".click()")
    js(TERMINAL + ".focus()")
    press(client)
    assert js("[sent,keys]") == [[], ["\r"]]


def speak(js, sound=1, frames=4):
    """Audio frames as the capture worklet sends them, before any text."""
    js(f"""(()=>{{for(let i=0;i<{frames};i++)
      capture.onmessage({{data:{{generation:window.generation??0,pcm:new Uint8Array([{sound},0]).buffer,level:.1}}}})}})()""")


def finish(js):
    js("try{emit({generation:window.generation??0,finished:true})}catch(error){if(error!=='recorded')throw error}")


def test_enter_in_the_terminal_waits_for_the_words(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js(TERMINAL + ".focus()")
    speak(js)
    press(client)
    assert js("[sent,keys,voiceStatus.textContent]") == [[], [], "Finishing"]
    # Neither does a second Enter reach the terminal or send twice.
    press(client)
    say()
    finish(js)
    assert js("[sent,keys]") == [["Run the tests"], []]
    # Text that Enter already waited for leaves nothing behind.
    js("promptInput.value='typed later';" + TERMINAL + ".focus()")
    press(client)
    assert js("[sent.length,keys]") == [1, ["\r"]]


def test_enter_without_words_says_so_and_keeps_the_draft(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js("window.toasts=[];const shown=showToast;showToast=(text,...more)=>{toasts.push(text);shown(text,...more)};"
       "promptInput.value='typed';" + TERMINAL + ".focus()")
    speak(js)
    press(client)
    finish(js)
    assert js("[sent,keys,promptInput.value,toasts]") == [[], [], "typed", ["Not sent · No words heard"]]


@pytest.mark.parametrize("act", ["click", "type", "enter"])
def test_enter_stays_with_a_terminal_used_after_the_speech(cockpit, monkeypatch, act):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js(TERMINAL + ".focus()")
    if act != "enter":
        speak(js)
    if act == "click":
        click(client, js, "panes.get(activeId).term.element")
    else:
        press(client, "Enter" if act == "enter" else "ArrowDown")
    # The sound of the key or the click is no speech.
    speak(js)
    js("keys.length=0;" + TERMINAL + ".focus()")
    press(client)
    assert js("[sent,keys,voiceStatus.textContent]") == [[], ["\r"], "Listening"]


@pytest.mark.parametrize("sound, frames, later", [(0, 9, 0), (1, 2, 0), (1, 4, 7000)])
def test_silence_a_short_noise_and_old_speech_leave_enter_alone(cockpit, monkeypatch, sound, frames, later):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js(TERMINAL + ".focus()")
    speak(js, sound, frames)
    js(f"const now=performance.now.bind(performance);performance.now=()=>now()+{later}")
    press(client)
    assert js("[sent,keys]") == [[], ["\r"]]


def test_speech_after_a_pause_takes_enter_again(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js(TERMINAL + ".focus()")
    press(client, "ArrowDown")
    js("keys.length=0;const now=performance.now.bind(performance);performance.now=()=>now()+1500")
    speak(js)
    press(client)
    assert js("[keys,voiceStatus.textContent]") == [[], "Finishing"]


@pytest.mark.parametrize("sound, frames", [(0, 9), (1, 2)])
def test_silence_and_a_short_noise_after_earlier_speech_leave_enter_alone(cockpit, monkeypatch, sound, frames):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js(TERMINAL + ".focus()")
    speak(js)
    say()
    press(client, "ArrowDown")
    # The microphone never pauses, so frames also arrive right after the key.
    speak(js, 0, 1)
    js("keys.length=0;const now=performance.now.bind(performance);performance.now=()=>now()+1500")
    speak(js, sound, frames)
    press(client)
    assert js("[sent,keys]") == [[], ["\r"]]


@pytest.mark.parametrize("terminal", [False, True])
@pytest.mark.parametrize("pending", [False, True])
def test_enter_after_recipient_switch(cockpit, monkeypatch, terminal, pending):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    if pending:
        speak(js)
    else:
        say()
    js("""openFixtureAgent('Other');finishAgentAttach('Other',2);
        endPaneSnapshot(panes.get(activeId));panes.get(activeId).term.onData(data=>keys.push(data))""")
    wait(f"activeSession()==='Other'&&getComputedStyle({TERMINAL}).visibility==='visible'")
    js(TERMINAL + ".focus()" if terminal else "document.activeElement.blur()")
    assert js("document.activeElement===" + (TERMINAL if terminal else "document.body"))
    press(client)
    assert js("[sent,keys,voiceStatus.textContent]") == [[], ["\r"] if terminal else [], "Listening"]
    if pending:
        say()
        # Attaching the new terminal may focus it asynchronously.
        js(TERMINAL + ".focus()" if terminal else "document.activeElement.blur()")
        press(client)
        assert js('[sent,keys]') == [[], ['\r', '\r'] if terminal else []]
    js("promptInput.focus()")
    press(client)
    assert js("sent") == []
    js("openFixtureAgent('Example');finishAgentAttach('Example',1)")
    wait("activeSession()==='Example'")
    assert js("promptInput.value") == "Run the tests"


def test_words_after_the_send_button_stay_with_their_agent(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    speak(js)
    say()
    click(client, js, "promptSendBtn")
    finish(js)
    assert js("sent") == ["Run the tests"]
    js("const now=performance.now.bind(performance);performance.now=()=>now()+1500")
    speak(js)
    js("openFixtureAgent('Other');finishAgentAttach('Other',2)")
    wait("activeSession()==='Other'")
    say("Update the docs")
    js("promptInput.focus()")
    press(client)
    finish(js)
    assert js("[sent.length,promptInput.value]") == [1, "Update the docs"]
    js("openFixtureAgent('Example');finishAgentAttach('Example',1)")
    wait("activeSession()==='Example'")
    js("promptInput.focus()")
    press(client)
    finish(js)
    assert js("sent") == ["Run the tests", "Update the docs"]


def test_enter_keeps_reader_approval(cockpit, monkeypatch):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    js("""const box=document.createElement('div');box.className='reader-approval';
        const approve=document.createElement('button');box.append(approve);document.body.append(box);
        approve.onclick=()=>keys.push('approve');approve.focus()""")
    say()
    press(client)
    assert js("[sent,keys,promptInput.value]") == [[], ["approve"], "Run the tests"]


@pytest.mark.parametrize("intent", ["click", "edit", "recipient", "close-click", "reconnect"])
def test_explicit_editor_intent_after_dictation(cockpit, monkeypatch, intent):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    say()
    if intent == "reconnect":
        js("captureComposerTarget=()=>({session:'Example',incarnation:'new'});document.activeElement.blur()")
    else:
        js("openFixtureAgent('Other');finishAgentAttach('Other',2)")
        wait("activeSession()==='Other'")
        if intent == "close-click":
            js("voiceClose.click()")
        if intent.endswith("click"):
            click(client, js, "promptInput")
        else:
            js("promptInput.focus()")
            if intent == "edit":
                client.call("Input.insertText", text="!")
            else:
                js("promptRecipients.set(['Other']);promptInput.focus()")
        assert js("document.activeElement===promptInput")
    press(client)
    assert js("sent") == ["Run the tests!" if intent == "edit" else "Run the tests"]


@pytest.mark.parametrize("history", [True, False])
def test_sent_dictation_does_not_bind_the_next_draft(cockpit, monkeypatch, history):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    say()
    js("promptInput.focus()")
    press(client)
    assert js("sent") == ["Run the tests"]
    js("openFixtureAgent('Other');finishAgentAttach('Other',2)")
    wait("activeSession()==='Other'")
    js("promptInput.focus()")
    if history:
        js("pushPromptHistory('Run the tests')")
        press(client, "ArrowUp", code="ArrowUp")
    else:
        js("promptInput.value='New draft';promptCard.refresh()")
    press(client)
    assert js("sent") == ["Run the tests", "Run the tests" if history else "New draft"]


@pytest.mark.parametrize("way", ["back to draft", "history", "model switch"])
def test_a_message_put_back_does_not_leave_with_the_last_words(cockpit, monkeypatch, way):
    js, wait, client, say = dictate(cockpit, monkeypatch)
    if way == "model switch":
        js("currentAgentNamed=name=>currentAgents.find(agent=>agent.name===name);" + MODEL_SWITCH + ";act('work');pick()")
        wait("said().includes('Last 32')||said().includes('last 32')")
        js("type('For the other agent.');sendPrompt();promptRecipients.set(['Other']);0")
        assert js("[promptInput.value,said().includes('After this reply')]") == ["", True]
    else:
        mark = "markUnconfirmedSend(promptInput.value,[{name:'Example'}]);" if way == "back to draft" else ""
        js("""promptInput.value='For the other agent.';pushPromptHistory(promptInput.value);""" + mark + """promptInput.value='';
          openFixtureAgent('Other');finishAgentAttach('Other',2)""")
        wait("activeSession()==='Other'")
    js("promptInput.focus()")
    speak(js)
    press(client)
    wait("voiceStatus.textContent==='Finishing'")
    if way == "history":
        press(client, "ArrowUp")
    else:
        click(client, js, "promptUnconfirmedAgain" if way == "back to draft" else "document.querySelector('.switch-action')")
    assert js("promptInput.value") == "For the other agent."
    say()
    finish(js)
    wait("voiceStatus.textContent==='Listening'")
    assert js("[sent,promptInput.value]") == [[], "For the other agent.Run the tests"]
