"""Enter sends dictated text wherever the focus was, and stays with whatever the person used last."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_review_regressions import cockpit, open_agents_fixture, select_default_view  # noqa: E402,F401
import test_voice_fold as fold  # noqa: E402

TERMINAL = "panes.get(activeId).term.textarea"
ROW = "rosterEl.querySelector('[data-agent=\"Example\"]')"


def press(client, key="Enter", **more):
    code = {"Enter": 13, "Tab": 9, "ArrowDown": 40}.get(key, ord(key[0].upper()))
    text = {"Enter": "\r"}.get(key, key if len(key) == 1 else "")
    client.call("Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code,
                **({"text": text} if text else {}), **more)
    client.call("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code)


def click(client, js, element):
    x, y = js(f"(()=>{{const r={element}.getBoundingClientRect();return [r.left+Math.min(40,r.width/2),r.top+r.height/2]}})()")
    for kind in ("mousePressed", "mouseReleased"):
        client.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)


def dictate(cockpit, monkeypatch, program="codex", text="Run the tests"):
    """Start Dictation with the real terminal and composer. Only the send itself is recorded."""
    js, wait, client, _, _ = cockpit
    opened = open_agents_fixture

    def open_fixture(page, _programs, **options):
        # The Reader would cover the terminal.
        select_default_view(js, "terminal")
        result = opened(page, {"Example": program}, **options)
        # Voice wraps the send while it loads, so this stand-in must be there first.
        js("""window.sent=[];window.keys=[];
          const wrapped=sendPrompt;
          promptSent=opts=>{sent.push([promptInput.value,!!opts?.fromEnter]);promptInput.value='';promptCard.refresh()};""")
        return result

    monkeypatch.setattr(fold, "open_agents_fixture", open_fixture)
    fold.start_voice(cockpit)
    js("finishStartup()")
    wait("voiceStatus.textContent==='Listening'")
    js("""sendPrompt=opts=>promptSent(opts);
      // A terminal takes the focus only after its first picture.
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
    assert js("[sent,keys]") == [[["Run the tests", True]], []]
    # A second Enter must not reach the terminal by accident.
    press(client)
    assert js("[keys,document.activeElement===promptInput]") == [[], True]


@pytest.mark.parametrize("focus", ["voiceDict", ROW, "document.body", "reader"])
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
    assert js("sent") == [["Run the tests", True]]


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
    js("window.ask=document.createElement('button');ask.onclick=()=>keys.push('ask');document.body.append(ask);voiceDict.focus()")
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
    js("voiceDict.focus()")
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
