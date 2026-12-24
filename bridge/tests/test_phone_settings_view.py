"""Settings → Phone as drawn: phone_settings.js under node with a small fake
DOM and a fake /telemetry/mobile, plus the desktop history default as the
page actually runs it.

- A reader started by hand holds the port: the panel says so (Manual) instead
  of "OFF · Reader off", and offers no switch that would claim to stop it.
- Demo mode: the owner login, the phone address and the Serve URL are not put
  on the page at all (demo_mask hides only the user and host names).
- Desktop conversation history: on when never chosen, an explicit "0" stays.

Run from bridge/: ``python -m pytest tests/test_phone_settings_view.py``.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

OWNER = "owner.name@example.test"
ORIGIN = "https://studio.tail-example.ts.net:9443"
DNS = "studio.tail-example.ts.net"

DOM = r"""
class Node{constructor(tag){this.tagName=tag;this.children=[];this._text='';this.className='';this.dataset={};
  this.hidden=false;this.disabled=false;this.checked=false;this.value='';this.listeners={};}
  append(...xs){for(const x of xs)this.children.push(typeof x==='string'?Object.assign(new Node('#text'),{_text:x}):x);}
  replaceChildren(){this.children=[];}
  set textContent(v){this._text=String(v);this.children=[];}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join(' ');}
  addEventListener(t,f){this.listeners[t]=f;}
  setAttribute(k,v){this[k]=String(v);}
  scrollIntoView(){EVENTS.push('scroll:'+this.id);}
  focus(){EVENTS.push('focus:'+this.id);}
  all(){return [this,...this.children.flatMap(c=>c.all())];}
  values(){return this.all().filter(n=>n.tagName==='input').map(n=>n.value+' '+n.placeholder).join(' ');}
}
const byId={},EVENTS=[],PUTS=[];
for(const id of ['phoneSettings','phoneBadge','settingsPopover'])byId[id]=new Node('div');
global.document={getElementById:id=>byId[id]||byId.phoneSettings.all().find(n=>n.id===id)||null,createElement:t=>new Node(t)};
global.window=global;
"""

RUN = r"""
global.fetch=async(_,init)=>{
  if(global.HANG&&init.method==='GET')return new Promise(()=>{});
  if(global.REFUSE)return {json:async()=>({ok:false,error:REFUSE})};
  if(init.method==='PUT'){const body=JSON.parse(init.body);PUTS.push(body);
    for(const k of ['access','send','owner_login','public_origin'])if(k in body)STATE.settings[k]=body[k];
    if(body.policy_reviewed)STATE.settings.policy_reviewed_at='2026-11-05T01:02:03Z';}
  return {json:async()=>JSON.parse(JSON.stringify(STATE))};
};
const tick=()=>new Promise(r=>setTimeout(r,5));
global.navigator={clipboard:{writeText(){}}};
require(SCRIPT.replace('phone_settings','phone_qr'));require(SCRIPT);
(async()=>{
  await window.OrreryPhoneSettings.refresh();
  const missing=[];
  for(const step of STEPS){
    const all=byId.phoneSettings.all();
    if(step==='~hang'){global.HANG=true;continue;}
    if(step.startsWith('~refuse:')){global.REFUSE=step.slice(8);continue;}
    if(step[0]==='!'){eval('STATE.'+step.slice(1));continue;}
    if(step==='@open'){byId.settingsPopover.listeners.toggle({newState:'open'});await tick();continue;}
    if(step[0]==='='){const [id,...v]=step.slice(1).split('=');all.find(n=>n.id===id).value=v.join('=');continue;}
    if(step[0]==='#'){const input=all.find(n=>n.id===step.slice(1));input.checked=!input.checked;input.listeners.change();await tick();continue;}
    const button=all.find(n=>n.tagName==='button'&&n.textContent===step);
    if(button){button.listeners.click();await tick();}else missing.push(step);
  }
  const root=byId.phoneSettings,inputs=Object.fromEntries(root.all().filter(n=>n.id).map(n=>[n.id,{disabled:n.disabled,checked:n.checked}]));
  const order=root.all().map(n=>n.id||(n.className==='phone-note'?'note':'')).filter(Boolean);
  const note=root.all().find(n=>n.className==='phone-note');
  console.log(JSON.stringify({missing,badge:byId.phoneBadge.textContent,text:root.textContent,fields:root.values(),inputs,
    code:root.all().filter(n=>n.className==='phone-qr').map(n=>n.src).join(),
    order,note:note?note.textContent:null,events:EVENTS,puts:PUTS,reloads:global.RELOADS||[]}));
})();
"""


def state(**over):
    relay = {"job": "loaded", "listening": True, "manual": False, "python_missing": False, "port": 8781}
    relay.update(over.pop("relay", {}))
    settings = {"access": True, "send": True, "owner_login": OWNER, "public_origin": ORIGIN,
                "policy_reviewed_at": "2026-11-05T01:02:03Z"}
    settings.update(over.pop("settings", {}))
    tailscale = {"found": True, "signed_in": True, "dns_name": DNS, "login": OWNER, "serve": "ok", "funnel": False}
    tailscale.update(over.pop("tailscale", {}))
    return {"ok": True, "error": None, "settings": settings, "relay": relay, "tailscale": tailscale,
            "effective": {"read": True, "history": True, "send": True}, "saved": True,
            "suggest": {"owner_login": OWNER, "public_origin": ORIGIN}, "cockpit": {"send": True}, **over}


def draw(value, *, demo=False, steps=(), demo_reload=False, host=None):
    platform = (
        f"const HOST={json.dumps(host)};global.hostPlatform={{host:'unknown'}};"
        "global.hostPlatformReady=new Promise(resolve=>setTimeout(()=>{hostPlatform.host=HOST;resolve();},10));"
        if host else ""
    )
    script = (DOM + f"const STATE={json.dumps(value)};const STEPS={json.dumps(list(steps))};"
              + f"const SCRIPT={json.dumps(str(ROOT / 'phone_settings.js'))};"
              + platform
              + ("global.OrreryDemo={on:true};" if demo else "")
              + ("global.RELOADS=[];global.OrreryDemo.reloadFor=v=>RELOADS.push(v);" if demo and demo_reload else "")
              + RUN)
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_hand_started_reader_is_shown_as_manual_not_off():
    view = draw(state(settings={"access": False}, relay={"job": "absent", "listening": True, "manual": True}))
    assert view["badge"] == "Manual"
    assert "Reader off" not in view["text"]
    assert "not started from Settings" in view["text"] and "127.0.0.1:8781" in view["text"]
    assert view["inputs"]["phoneAccess"]["disabled"] is True


def test_settings_reader_is_not_mistaken_for_a_manual_one():
    view = draw(state())
    assert view["badge"] == "On" and "not started from Settings" not in view["text"]
    assert view["inputs"]["phoneAccess"]["disabled"] is False


def test_status_says_when_the_readers_python_is_gone():
    view = draw(state(relay={"listening": False, "python_missing": True}))
    assert "Python" in view["text"] and "off and on" in view["text"]


def test_wsl_serve_setup_uses_telemetry_and_check_again_reads_the_result():
    value = state(tailscale={"serve": "missing"}, settings={"policy_reviewed_at": None})
    view = draw(value, host="wsl")
    assert "Network → Settings → Phone access → Review Serve" in view["text"]
    assert "You, on Telemetry" in view["text"]
    assert "Run this once in a terminal" not in view["text"]
    assert "tailscale serve --https" not in view["text"] and "Copy" not in view["text"]
    checked = draw(value, host="wsl", steps=("!tailscale.serve='ok'", "Check again"))
    assert checked["missing"] == [] and checked["puts"] == []
    assert "Review Serve" not in checked["text"] and "→ this computer" in checked["text"]


def test_macos_serve_setup_still_shows_the_terminal_command_and_copy():
    value = state(tailscale={"serve": "missing"}, settings={"policy_reviewed_at": None})
    view = draw(value, host="mac", steps=("Copy",))
    assert "Run this once in a terminal; ORRERY only reads the result." in view["text"]
    assert "tailscale serve --https=9443 http://127.0.0.1:8781" in view["text"]
    assert view["missing"] == [] and "Review Serve" not in view["text"]


@pytest.mark.parametrize("case", ["ready", "setup", "first", "edit"])
def test_demo_mode_puts_no_owner_address_or_serve_url_on_the_page(case):
    value, steps = state(), ()
    if case == "setup":
        value = state(tailscale={"serve": "missing"}, settings={"policy_reviewed_at": None})
    elif case == "first":
        value = state(settings={"access": False, "owner_login": "", "public_origin": ""})
        steps = ("#phoneAccess",)
    elif case == "edit":
        steps = ("Change owner or address",)
    shown = draw(value, demo=True, steps=steps)
    plain = draw(value, demo=False, steps=steps)
    page = shown["text"] + " " + shown["fields"]
    for secret in (OWNER, "owner.name", ORIGIN, DNS, "tail-example"):
        assert secret not in page, (case, secret)
    # without demo mode the same panel does show them, so the test can see them
    assert OWNER in plain["text"] + " " + plain["fields"] and plain["missing"] == []
    assert "hidden in demo mode" in shown["text"]
    if case == "edit":
        assert shown["missing"] == ["Change owner or address"]


def test_first_setup_in_demo_mode_offers_no_fields_to_fill():
    value = state(settings={"access": False, "owner_login": "", "public_origin": ""})
    view = draw(value, demo=True, steps=("#phoneAccess",))
    assert "phoneOwner" not in view["inputs"] and "phoneAddress" not in view["inputs"]


def test_editing_owner_after_review_says_the_review_is_asked_again():
    view = draw(state(), steps=("Change owner or address",))
    assert "step 4 again" in view["text"]


GENERIC = "Phone access is unavailable right now."


@pytest.mark.parametrize("code, words", [
    ("systemd_failed", "journalctl --user -u org.agentstack.mobile-relay.service"),
    ("systemd_unavailable", "systemctl --user show-environment"),
    ("systemd_unit_conflict", "changed outside Settings"),
    ("systemd_path_invalid", "character systemd cannot use"),
    ("mobile_settings_busy", "Try again in a moment"),
    ("mobile_lock_unavailable", "mobile.lock"),
    ("mobile_push_runtime_invalid", "--with-mobile-push"),
])
def test_every_refusal_of_agentstack_mobile_says_why(code, words):
    """A press that failed, and a panel that could not be read at all."""
    pressed = draw(state(), steps=("~refuse:" + code, "#phoneAccess"))["text"]
    opened = draw({"ok": False, "error": code})["text"]
    for page in (pressed, opened):
        assert words in page and GENERIC not in page


def test_an_unknown_refusal_keeps_the_general_message():
    assert GENERIC in draw({"ok": False, "error": "not_in_the_list"})["text"]


# --- the line under the Phone access switch --------------------------------

FIRST = {"access": False, "owner_login": "", "public_origin": "", "policy_reviewed_at": None}


def under_the_switch(view):
    order = view["order"]
    return order.index("phoneAccess") < order.index("phoneSwitchNote") < order.index("phoneSend")


def test_demo_mode_first_press_says_to_turn_off_demo_mode_right_under_the_switch():
    view = draw(state(settings=FIRST), demo=True, steps=("#phoneAccess",), demo_reload=True)
    assert "Turn off demo mode to set up phone access (once)" in view["note"]
    assert "switch it on and off in demo mode" in view["note"]
    assert under_the_switch(view)
    assert view["puts"] == [] and view["badge"] == "Off" and view["inputs"]["phoneAccess"]["checked"] is False
    pressed = draw(state(settings=FIRST), demo=True, steps=("#phoneAccess", "Turn off demo mode"), demo_reload=True)
    assert pressed["reloads"] == [False] and pressed["missing"] == []


def test_demo_mode_first_press_does_not_move_the_page_or_the_cursor():
    assert draw(state(settings=FIRST), demo=True, steps=("#phoneAccess",))["events"] == []


def test_reopening_settings_drops_the_note_and_the_steps_it_opened():
    for demo in (False, True):
        view = draw(state(settings=FIRST), demo=demo, steps=("#phoneAccess", "@open"))
        assert view["note"] is None
        assert "Tailscale signed in" not in view["text"]


def test_second_press_keeps_what_was_typed_in_step_two():
    typed = "https://other.example.ts.net:9443"
    view = draw(state(settings=FIRST), steps=("#phoneAccess", "=phoneAddress=" + typed, "#phoneAccess"))
    assert typed in view["fields"]
    assert view["events"] == ["scroll:phoneStepOwner", "focus:phoneOwner"] * 2
    assert view["puts"] == [] and view["inputs"]["phoneAccess"]["checked"] is False


def test_first_press_without_tailscale_sign_in_points_to_step_one():
    view = draw(state(settings=FIRST, tailscale={"signed_in": False}), steps=("#phoneAccess",))
    assert "sign in to Tailscale" in view["note"] and "step 1 below" in view["note"]
    assert "step 2" not in view["note"]
    assert view["events"] == [] and view["puts"] == []
    assert "Tailscale is installed but not signed in" in view["text"]


def test_sign_in_made_after_settings_opened_goes_straight_to_step_two():
    view = draw(state(settings=FIRST, tailscale={"signed_in": False}),
                steps=("!tailscale.signed_in=true", "#phoneAccess"))
    assert "sign in" not in view["note"] and "step 2 below" in view["note"]
    assert view["events"] == ["scroll:phoneStepOwner", "focus:phoneOwner"]
    assert "not signed in" not in view["text"]


def test_press_after_signing_in_goes_to_step_two_at_once():
    # told to sign in, signs in in a terminal, presses again: the second press
    # must already lead to step 2 (the switch's own view was drawn before)
    view = draw(state(settings=FIRST, tailscale={"signed_in": False}),
                steps=("#phoneAccess", "!tailscale.signed_in=true", "#phoneAccess"))
    assert "step 2 below" in view["note"] and "sign in" not in view["note"]
    assert view["events"] == ["scroll:phoneStepOwner", "focus:phoneOwner"]


def test_while_tailscale_is_read_again_the_press_is_answered_at_once():
    view = draw(state(settings=FIRST, tailscale={"signed_in": False}), steps=("~hang", "#phoneAccess"))
    assert view["note"] == "Checking Tailscale on this computer…"
    assert view["inputs"]["phoneAccess"]["checked"] is False


def test_no_tailscale_on_this_computer_says_install_not_sign_in():
    view = draw(state(settings=FIRST, tailscale={"found": False, "signed_in": False}), steps=("#phoneAccess",))
    assert "not found on this computer" in view["note"] and "Install it" in view["note"]
    assert "sign in to Tailscale" not in view["note"]
    assert view["events"] == [] and view["puts"] == []


def test_nothing_is_said_under_the_switch_before_it_is_pressed():
    assert draw(state(settings=FIRST), demo=True)["note"] is None
    assert draw(state(settings=FIRST))["note"] is None


def test_first_press_points_to_step_two_and_puts_the_cursor_there():
    view = draw(state(settings=FIRST), steps=("#phoneAccess",))
    assert "step 2 below" in view["note"] and "Confirm and turn on" in view["note"]
    assert under_the_switch(view)
    assert view["events"] == ["scroll:phoneStepOwner", "focus:phoneOwner"]
    assert view["puts"] == [] and view["inputs"]["phoneAccess"]["checked"] is False
    assert "Turn off demo mode" not in view["text"]


def test_after_confirm_the_first_press_note_gives_way_to_what_is_still_off():
    view = draw(state(settings=FIRST), steps=("#phoneAccess", "Confirm and turn on"))
    assert view["puts"] and view["puts"][0]["access"] is True and view["missing"] == []
    assert "step 2 below" not in view["note"]
    assert "Reader and Send from phone stay off until step 4" in view["note"]


def test_on_before_the_policy_review_says_conversation_and_send_are_off():
    view = draw(state(settings={"policy_reviewed_at": None}))
    assert view["badge"] == "Setup"
    assert "Reader and Send from phone stay off until step 4 below" in view["note"]
    assert under_the_switch(view)


@pytest.mark.parametrize("case", ["reviewed", "off", "manual"])
def test_no_policy_line_when_it_would_not_be_true(case):
    value = {"reviewed": state(),
             "off": state(settings={"access": False, "policy_reviewed_at": None}),
             "manual": state(settings={"policy_reviewed_at": None},
                             relay={"job": "absent", "listening": True, "manual": True})}[case]
    assert draw(value)["note"] is None


# --- desktop conversation history default, as cockpit.html runs it ----------

def bootstrap():
    html = (ROOT / "cockpit.html").read_text()
    match = re.search(r"const key='oc-term-conversation-enabled'.*?const enabled=[^\n]*\n", html, re.S)
    assert match, "the history bootstrap moved"
    return match.group(0)


@pytest.mark.parametrize("stored,expected", [(None, True), ("0", False), ("1", True)])
def test_desktop_history_is_on_unless_this_browser_chose_off(stored, expected):
    script = ("const store=new Map(" + json.dumps([] if stored is None else [["oc-term-conversation-enabled", stored]]) + ");"
              "global.localStorage={getItem:k=>store.has(k)?store.get(k):null,setItem:(k,v)=>store.set(k,String(v))};"
              "global.document={getElementById:()=>null};"
              + bootstrap() + "console.log(JSON.stringify({on:enabled(),stored:store.get(key)}));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    value = json.loads(done.stdout)
    assert value["on"] is expected
    assert value["stored"] == ("1" if stored is None else stored)


def test_the_android_code_holds_the_address_and_needs_a_finished_setup():
    view = draw(state())
    assert "tap Scan code" in view["text"]
    assert view["code"].startswith("data:image/svg+xml,") and "http" not in view["code"].replace("http%3A%2F%2Fwww.w3.org", "")
    for unfinished in (state(settings={"policy_reviewed_at": None}), state(settings={"access": False}),
                       state(settings={"owner_login": "", "public_origin": ""}), state(tailscale={"serve": "missing"}), state(relay={"job": "absent", "manual": True})):
        assert draw(unfinished)["code"] == ""


def test_demo_mode_covers_the_android_code_until_it_is_asked_for():
    covered = draw(state(), demo=True)
    assert covered["code"] == "" and "Show code" in covered["text"]
    assert draw(state(), demo=True, steps=("Show code",))["code"] == draw(state())["code"]
    assert draw(state(), demo=True, steps=("Show code", "@open"))["code"] == ""


@pytest.mark.parametrize("text,digest", [
    ("https://my-computer.example.ts.net:9443", "40296bc05adf471e"),
    ("https://" + "a" * 63 + ".tail-example.ts.net:9443", "39daea0d7d9fe3f0"),
    ("a" * 107, None),
])
def test_the_code_is_the_one_that_readers_read(text, digest):
    # Each was read back with OpenCV when it was recorded.
    script = "require(process.argv[1]);const m=OrreryPhoneQr.matrix(process.argv[2]);console.log(m&&m.map(r=>r.map(Number).join('')).join())"
    done = subprocess.run([NODE, "-e", script, str(ROOT / "phone_qr.js"), text], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert (done.stdout.strip() == "null") if digest is None else hashlib.sha256(done.stdout.strip().encode()).hexdigest()[:16] == digest
