"""Morph Pill tooltip behaviour and cockpit accessible names.

The component test runs tooltip.js in a small fake DOM under Node, so the
label order, title parking, keyboard, reduced-motion, touch and clamping rules
have a gate without a browser. The cockpit-wide name audit uses CDP when a
test browser is provided (CI skips it, as with the other browser tests).
"""
import contextlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

FAKE_DOM = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[1], 'utf8');

class Style {
  constructor() { this.props = new Map(); }
  setProperty(name, value) { this.props.set(name, value); }
  getPropertyValue(name) { return this.props.get(name) || ''; }
  removeProperty(name) { this.props.delete(name); }
}

class Element {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase();
    this.nodeType = 1;
    this.childNodes = [];
    this.parentElement = null;
    this.attrs = new Map();
    this.style = new Style();
    this._classes = new Set();
    this.rect = {left: 100, top: 100, width: 30, height: 30};
    this.isConnected = false;
    this.hidden = false;
    this.focusVisible = false;
  }
  get className() { return [...this._classes].join(' '); }
  set className(value) { this._classes = new Set(String(value).split(/\s+/).filter(Boolean)); }
  get classList() {
    const el = this;
    return {
      add(...names) { names.forEach(name => el._classes.add(name)); },
      remove(...names) { names.forEach(name => el._classes.delete(name)); },
      toggle(name, force) {
        const on = force === undefined ? !el._classes.has(name) : Boolean(force);
        if (on) el._classes.add(name); else el._classes.delete(name);
        return on;
      },
      contains(name) { return el._classes.has(name); },
    };
  }
  get textContent() {
    return this.childNodes.map(child => child.nodeType === 3 ? child.nodeValue : child.textContent).join('');
  }
  set textContent(value) {
    this.childNodes = [];
    if (value !== '' && value !== null && value !== undefined) {
      this.childNodes.push({nodeType: 3, nodeValue: String(value), parentElement: this});
    }
  }
  appendChild(child) {
    child.parentElement = this;
    this.childNodes.push(child);
    child.isConnected = this.isConnected || this === document.body;
    return child;
  }
  setAttribute(name, value) { this.attrs.set(name, String(value)); }
  getAttribute(name) { return this.attrs.has(name) ? this.attrs.get(name) : null; }
  hasAttribute(name) { return this.attrs.has(name); }
  removeAttribute(name) { this.attrs.delete(name); }
  getBoundingClientRect() {
    return {
      left: this.rect.left, top: this.rect.top, width: this.rect.width, height: this.rect.height,
      right: this.rect.left + this.rect.width, bottom: this.rect.top + this.rect.height,
    };
  }
  get offsetWidth() {
    const text = this.textContent;
    return Math.min(304, Math.max(24, Math.round(text.length * 6.5) + 22));
  }
  get offsetHeight() { return this.offsetWidth >= 304 ? 40 : 26; }
  get innerText() { return this.textContent; }
  matches(selector) { return selector === ':focus-visible' ? this.focusVisible : false; }
  contains(node) {
    for (let at = node; at; at = at.parentElement) if (at === this) return true;
    return false;
  }
  querySelector(selector) {
    if (selector !== '.orrery-tip-text') return null;
    return this.childNodes.find(child => child.nodeType === 1 && child.classList.contains('orrery-tip-text')) || null;
  }
}

let reduced = false;
class Document {
  constructor() {
    this.listeners = new Map();
    this.body = new Element('body');
    this.body.isConnected = true;
  }
  createElement(tag) { return new Element(tag); }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  fire(type, init) {
    const event = Object.assign({type, preventDefault() {}, stopPropagation() {}}, init || {});
    (this.listeners.get(type) || []).forEach(fn => fn(event));
    return event;
  }
}

const document = new Document();
const browser = {
  document, innerWidth: 1280, innerHeight: 800,
  performance: {now: () => Date.now()},
  requestAnimationFrame: fn => setTimeout(fn, 0),
  cancelAnimationFrame: id => clearTimeout(id),
  addEventListener() {},
  matchMedia: () => ({matches: reduced, addEventListener() {}, addListener() {}}),
};
browser.window = browser;
const context = {
  window: browser, document, console, Math,
  setTimeout, clearTimeout, performance: browser.performance,
  requestAnimationFrame: browser.requestAnimationFrame,
  cancelAnimationFrame: browser.cancelAnimationFrame,
};
vm.createContext(context);
vm.runInContext(source, context);
const api = browser.OrreryTooltip;
assert.ok(api, 'OrreryTooltip was not installed');
const tip = api.element();
const tick = () => new Promise(resolve => setTimeout(resolve, 20));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const button = attrs => {
  const el = document.createElement('button');
  for (const [name, value] of Object.entries(attrs || {})) el.setAttribute(name, value);
  el.rect = {left: 100, top: 100, width: 30, height: 30};
  document.body.appendChild(el);
  return el;
};

(async () => {
  // Label order: data-tip, then title, then aria-label.
  assert.equal(api.resolveLabel(button({'data-tip': 'Explicit', title: 'Title', 'aria-label': 'Aria'})), 'Explicit');
  assert.equal(api.resolveLabel(button({title: 'Title', 'aria-label': 'Aria'})), 'Title');
  assert.equal(api.resolveLabel(button({'aria-label': 'Aria'})), 'Aria');
  assert.equal(api.resolveLabel(button({})), '');

  // Showing parks the native title; hiding restores it exactly.
  const settings = button({title: 'Settings'});
  assert.equal(api.show(settings), true);
  await tick();
  assert.equal(settings.getAttribute('title'), null);
  assert.equal(settings.getAttribute('aria-describedby'), 'orreryTip');
  assert.equal(tip.textContent, 'Settings');
  assert.equal(tip.getAttribute('aria-hidden'), null);
  assert.ok(tip.classList.contains('orrery-tip-open'));
  api.hide();
  await tick();
  assert.equal(settings.getAttribute('title'), 'Settings');
  assert.equal(settings.getAttribute('aria-describedby'), null);
  assert.equal(tip.getAttribute('aria-hidden'), 'true');

  // data-tip wins and the title is still parked so the browser does not draw a
  // second, slower tooltip underneath the pill.
  const glidingButton = button({'data-tip': 'Planetarium', title: 'Planetarium'});
  api.show(glidingButton);
  await tick();
  assert.equal(tip.textContent, 'Planetarium');
  assert.equal(glidingButton.getAttribute('title'), null);
  api.hide();

  // Keyboard focus shows immediately; Escape closes.
  const keyboard = button({'aria-label': 'Planetarium'});
  keyboard.focusVisible = true;
  document.fire('focusin', {target: keyboard});
  await tick();
  assert.equal(api.isOpen(), true);
  assert.equal(tip.textContent, 'Planetarium');
  document.fire('keydown', {key: 'Escape'});
  assert.equal(api.isOpen(), false);
  assert.equal(keyboard.getAttribute('aria-describedby'), null);
  await wait(300);

  // Hover waits 180 ms, then a neighbouring icon glides with no delay.
  const first = button({title: 'Find agents'});
  document.fire('pointerover', {target: first, pointerType: 'mouse'});
  await wait(90);
  assert.equal(api.isOpen(), false);
  await wait(130);
  assert.equal(api.isOpen(), true);
  const second = button({title: 'Select agents'});
  document.fire('pointerover', {target: second, pointerType: 'mouse'});
  assert.ok(tip.classList.contains('orrery-tip-open'), 'glide must not close the pill');
  assert.ok(tip.classList.contains('orrery-tip-gliding'), 'neighbouring icons should glide');
  await wait(80);
  assert.equal(tip.textContent, 'Select agents');
  document.fire('pointerout', {target: second, relatedTarget: null, pointerType: 'mouse'});
  await wait(170);
  assert.equal(api.isOpen(), false);

  // Reduced motion shows without the 180 ms wait.
  reduced = true;
  const quiet = button({title: 'Reader'});
  document.fire('pointerover', {target: quiet, pointerType: 'mouse'});
  assert.equal(api.isOpen(), true);
  assert.equal(tip.textContent, 'Reader');
  api.hide();
  reduced = false;

  // Clamp inside the viewport, and flip above when the bottom would clip.
  const low = api.computePosition({left: 1250, top: 760, width: 30, height: 30}, 120, 26, {width: 1280, height: 800});
  assert.ok(low.x >= 8 && low.x + 120 <= 1272, JSON.stringify(low));
  assert.equal(low.above, true);
  const left = api.computePosition({left: 0, top: 100, width: 30, height: 30}, 120, 26, {width: 1280, height: 800});
  assert.equal(left.x, 8);

  // Touch long-press: 420 ms, then finger-up dismisses.
  const touch = button({'aria-label': 'Pin Alpha'});
  document.fire('pointerdown', {target: touch, pointerType: 'touch', clientX: 10, clientY: 10});
  await wait(300);
  assert.equal(api.isOpen(), false);
  await wait(160);
  assert.equal(api.isOpen(), true);
  assert.equal(tip.textContent, 'Pin Alpha');
  document.fire('pointerup', {target: touch, pointerType: 'touch'});
  assert.equal(api.isOpen(), false);

  // A touch drag past 8 px cancels the pending long-press.
  document.fire('pointerdown', {target: touch, pointerType: 'touch', clientX: 10, clientY: 10});
  document.fire('pointermove', {target: touch, pointerType: 'touch', clientX: 30, clientY: 10});
  await wait(440);
  assert.equal(api.isOpen(), false);

  console.log('tooltip component ok');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


def test_tooltip_component_behaviour():
    if not NODE:
        pytest.skip("Node is required to exercise tooltip.js")
    result = subprocess.run([NODE, "-e", FAKE_DOM, str(BRIDGE / "tooltip.js")],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "tooltip component ok" in result.stdout


CDP = os.environ.get("ORRERY_TEST_CDP_URL") or os.environ.get("ORRERY_CDP_URL")
AGENTS = [{
    "name": name, "task": "Fixture task " + name, "running": True, "category": "agent",
    "provider": "anthropic" if index % 2 else "openai", "model": "fixture-model",
    "ctx_window": "200k", "ctx_used": 10 + index * 5,
    "act_state": "work" if index < 2 else "wait", "live": "step %d" % index,
} for index, name in enumerate(["AlphaNode", "BetaNode", "GammaNode", "DeltaNode"])]


@pytest.fixture
def cockpit():
    if not CDP:
        pytest.skip("set ORRERY_TEST_CDP_URL to an existing test browser "
                    "(or run scripts/test-browser.sh start and export its output)")
    sys.path.insert(0, str(BRIDGE.parent))
    from tools.theme_axis_browser_test import _WebSocket

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(BRIDGE), **kwargs)

        def log_message(self, *_):
            pass

        def answer(self, data):
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/version":
                self.answer({"api": 38})
            elif path == "/telemetry/agents":
                self.answer({"agents": AGENTS})
            elif path == "/telemetry/prefs":
                self.answer({})
            elif path.startswith(("/api/", "/telemetry/")):
                self.answer({"agents": [], "prefs": {}, "messages": [], "spawn": [], "providers": []})
            else:
                super().do_GET()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tab = json.load(urllib.request.urlopen(urllib.request.Request(
        CDP + "/json/new?about:blank", method="PUT"), timeout=5))
    client = _WebSocket(tab["webSocketDebuggerUrl"])
    client.call("Page.enable")
    client.call("Runtime.enable")
    client.call("Emulation.setDeviceMetricsOverride", width=1600, height=1000, deviceScaleFactor=1, mobile=False)
    client.call("Page.addScriptToEvaluateOnNewDocument",
                source="localStorage.clear();localStorage.setItem('oc-term-conversation-enabled','0');")

    def evaluate(expression):
        result = client.call("Runtime.evaluate", expression=expression,
                             awaitPromise=True, returnByValue=True)
        assert "exceptionDetails" not in result, result
        return result.get("result", {}).get("value")

    def wait(expression, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if evaluate(expression):
                return
            time.sleep(0.05)
        raise AssertionError(expression)

    try:
        client.call("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/cockpit.html")
        wait("Boolean(window.OrreryTooltip && document.getElementById('settingsBtn'))")
        yield client, evaluate
    finally:
        with contextlib.suppress(OSError):
            urllib.request.urlopen(CDP + "/json/close/" + tab["id"], timeout=5).close()
        server.shutdown()
        server.server_close()


NAME_AUDIT = """(async()=>{
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const name=el=>(el.getAttribute('aria-label')||el.getAttribute('title')||el.getAttribute('data-tip')
    ||el.innerText||el.textContent||'').replace(/\\s+/g,' ').trim();
  const visible=el=>{
    for(let at=el;at;at=at.parentElement)if(at.hidden||at.getAttribute('aria-hidden')==='true')return false;
    const style=getComputedStyle(el);
    if(style.display==='none'||style.visibility==='hidden')return false;
    const box=el.getBoundingClientRect();
    return box.width>0&&box.height>0;
  };
  const missing=[];
  const seen=new Set();
  const scan=where=>{
    for(const el of document.querySelectorAll('button')){
      if(seen.has(el)||!visible(el))continue;
      seen.add(el);
      if(!name(el))missing.push({where,id:el.id,cls:String(el.className||'')});
    }
  };
  scan('base');
  for(const [id,popover] of [['settingsBtn','settingsPopover'],['usageBtn','usagePopover']]){
    document.getElementById(id).click();await wait(140);scan(id);
    document.getElementById(popover).hidePopover();await wait(60);
  }
  openNetwork();await wait(140);scan('network');
  document.getElementById('networkClose').click();await wait(80);
  document.getElementById('newAgentBtn').click();await wait(220);scan('spawn');
  if(typeof closeSpawnModal==='function')closeSpawnModal();
  await wait(80);
  const clear=document.querySelector('.mail-clear-filter');
  const clearNamed=Boolean(clear&&(clear.getAttribute('aria-label')||clear.getAttribute('title')));
  return {missing,clearNamed,checked:seen.size,
    tooltip:Boolean(document.getElementById('orreryTip'))};
})()"""


def test_every_visible_cockpit_button_has_a_name(cockpit):
    _, evaluate = cockpit
    result = evaluate(NAME_AUDIT)
    assert result["tooltip"] is True
    assert result["checked"] > 20, result
    assert result["clearNamed"] is True, result
    assert result["missing"] == [], result["missing"]


INTERACTION = """(async()=>{
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const tip=document.getElementById('orreryTip');
  const settings=document.getElementById('settingsBtn');
  const second=document.getElementById('usageBtn');
  const fire=(el,type,extra)=>el.dispatchEvent(new PointerEvent(type,Object.assign(
    {bubbles:true,pointerType:'mouse',clientX:0,clientY:0},extra||{})));
  fire(settings,'pointerover');
  await wait(50);
  const early=tip.classList.contains('orrery-tip-open');
  OrreryTooltip.hide();
  OrreryTooltip.show(settings);
  const opened=OrreryTooltip.isOpen()&&tip.textContent==='Settings';
  const firstText=tip.textContent;
  const titleParked=!settings.hasAttribute('title');
  fire(second,'pointerover');
  const gliding=tip.classList.contains('orrery-tip-gliding');
  await wait(230);
  const secondText=tip.textContent;
  fire(second,'pointerout',{relatedTarget:null});
  await wait(300);
  const closed=!OrreryTooltip.isOpen();
  const titleRestored=Boolean(second.getAttribute('title'))&&second.getAttribute('title')===secondText;
  return {early,opened,firstText,titleParked,gliding,secondText,closed,titleRestored};
})()"""


def test_tooltip_hover_gap_and_glide(cockpit):
    _, evaluate = cockpit
    result = evaluate(INTERACTION)
    assert result["early"] is False, result
    assert result["opened"] is True, result
    assert result["firstText"] == "Settings", result
    assert result["titleParked"] is True, result
    assert result["gliding"] is True, json.dumps(result)
    assert result["secondText"] and result["secondText"] != "Settings", result
    assert result["closed"] is True, result
    assert result["titleRestored"] is True, result


KEYBOARD = """(async()=>{
  const tip=document.getElementById('orreryTip');
  const settings=document.getElementById('settingsBtn');
  settings.focus();
  const visible=settings.matches(':focus-visible');
  const open=OrreryTooltip.isOpen()&&tip.textContent==='Settings';
  const text=tip.textContent;
  settings.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
  return {visible,open,text,closed:!tip.classList.contains('orrery-tip-open'),
    described:settings.getAttribute('aria-describedby')};
})()"""


def test_tooltip_follows_keyboard_focus_and_escape(cockpit):
    client, evaluate = cockpit
    # A real Tab first puts the page in keyboard modality, so :focus-visible
    # matches the programmatic focus used by this assertion.
    client.call("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9)
    client.call("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9)
    result = evaluate(KEYBOARD)
    assert result["visible"] is True, result
    assert result["open"] is True, result
    assert result["text"] == "Settings", result
    assert result["closed"] is True, result
    assert result["described"] is None, result


REDUCED = """(async()=>{
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const tip=document.getElementById('orreryTip');
  const settings=document.getElementById('settingsBtn');
  settings.dispatchEvent(new PointerEvent('pointerover',{bubbles:true,pointerType:'mouse'}));
  const immediate=!tip.hasAttribute('aria-hidden')&&tip.textContent==='Settings';
  const style=getComputedStyle(tip);
  const transition=style.transitionDuration;
  settings.dispatchEvent(new PointerEvent('pointerout',{bubbles:true,pointerType:'mouse',relatedTarget:null}));
  await wait(200);
  return {immediate,transition,reduced:matchMedia('(prefers-reduced-motion: reduce)').matches};
})()"""


def test_tooltip_respects_reduced_motion(cockpit):
    client, evaluate = cockpit
    client.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "reduce"}])
    result = evaluate(REDUCED)
    assert result["reduced"] is True, result
    assert result["immediate"] is True, result
    assert result["transition"].split(",")[0].strip() in ("0s", "0.00s"), result


LIGHT = """(async()=>{
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const tip=document.getElementById('orreryTip');
  OrreryColorTheme.setPreference('light');
  await wait(120);
  const settings=document.getElementById('settingsBtn');
  OrreryTooltip.show(settings);
  const style=getComputedStyle(tip);
  const parse=value=>value.match(/\\d+(\\.\\d+)?/g).slice(0,3).map(Number);
  const lum=rgb=>{const c=rgb.map(v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)});
    return .2126*c[0]+.7152*c[1]+.0722*c[2];};
  const bg=parse(style.backgroundColor),ink=parse(style.color);
  const contrast=(Math.max(lum(bg),lum(ink))+.05)/(Math.min(lum(bg),lum(ink))+.05);
  const result={theme:document.documentElement.dataset.colorTheme,attr:document.documentElement.getAttribute('data-color-theme'),
    pref:OrreryColorTheme.preference,resolved:OrreryColorTheme.resolved,bg,ink,contrast,
    open:OrreryTooltip.isOpen()};
  settings.dispatchEvent(new PointerEvent('pointerout',{bubbles:true,pointerType:'mouse',relatedTarget:null}));
  OrreryColorTheme.setPreference('dark');
  return result;
})()"""


def test_tooltip_reads_in_the_light_theme(cockpit):
    _, evaluate = cockpit
    result = evaluate(LIGHT)
    assert result.get("theme") == "light", json.dumps(result)
    assert result["contrast"] >= 7, result
    assert result["open"] is True, result
