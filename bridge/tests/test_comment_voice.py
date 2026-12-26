"""Regression and integration checks for fixed-destination comment voice input."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parent.parent
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

from test_conversation_review_regressions import cockpit  # noqa: E402
from test_conversation_pdf_edit import pdf_edit  # noqa: E402


def _node(script: str):
    done = subprocess.run(
        ["node", "-e", script],
        cwd=BRIDGE,
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(done.stdout) if done.stdout.strip() else None


def test_no_pending_sink_or_closing_timer_state_machine():
    voice_src = (BRIDGE / "voice_ui.js").read_text(encoding="utf-8")
    tools_src = (BRIDGE / "conversation_comment_tools.js").read_text(encoding="utf-8")
    for forbidden in ("pendingSink", "commentCloseTimer", "closeReason", "COMMENT_MARK", "toggleComment"):
        assert forbidden not in voice_src, f"unexpected {forbidden} in voice_ui.js"
        assert forbidden not in tools_src, f"unexpected {forbidden} in conversation_comment_tools.js"
    assert "OrreryVoiceInput=Object.freeze({startComment,releaseComment,busyReason})" in voice_src
    assert "Last words were not added" in voice_src
    assert "!session.commentSink" in voice_src
    assert "key!=='fromEnter'&&key!=='fromSendButton'" in voice_src
    assert "tools.releaseVoice();\n      quoteDraft=draft;" in (BRIDGE / "conversation_quote_box.js").read_text(encoding="utf-8")
    assert "quotes.releaseVoice();quotes.drop();" in (BRIDGE / "conversation_view.js").read_text(encoding="utf-8")
    assert "if(!session.commentSink)void watchOutput(session);" in voice_src
    assert "drop(){tools.releaseVoice();" in (BRIDGE / "conversation_quote_box.js").read_text(encoding="utf-8")
    assert "releaseVoice(){messages.releaseVoice();files.releaseVoice();}" in (BRIDGE / "conversation_quote_box.js").read_text(encoding="utf-8")
    view_src = (BRIDGE / "conversation_view.js").read_text(encoding="utf-8")
    assert view_src.count("quotes.releaseVoice()") >= 2
    pdf_src = (BRIDGE / "conversation_pdf_region.js").read_text(encoding="utf-8")
    assert "function pause(){commentTools.releaseVoice();" in pdf_src
    assert "hide(){commentTools.releaseVoice();" in pdf_src
    assert "imageRegionPicker?.releaseVoice?.()" in (BRIDGE / "conversation_preview.js").read_text(encoding="utf-8")


def test_voice_ui_fixed_destination_blocking_and_late_words_notice():
    script = r"""
    const fs = require('node:fs');
    const vm = require('node:vm');

    const listeners = {};
    const toasts = [];
    const elements = new Map();
    function makeEl(id = '', tag = 'div') {
      const attrs = {};
      const node = {
        id, tagName: tag.toUpperCase(), hidden: id === 'voiceDock' || id === 'voiceSetup' || id === 'voiceOptions' || id === 'voiceDetails',
        textContent: '', value: '', disabled: false, title: '', className: '',
        width: 100, height: 24, dataset: {}, style: { setProperty() {} },
        children: [],
        attributes: attrs,
        classList: {
          set: new Set(),
          add(...c) { c.forEach(x => this.set.add(x)); },
          remove(...c) { c.forEach(x => this.set.delete(x)); },
          toggle(c, on) { if (on === undefined) on = !this.set.has(c); on ? this.set.add(c) : this.set.delete(c); },
          contains(c) { return this.set.has(c); },
        },
        setAttribute(k, v) { attrs[k] = String(v); },
        getAttribute(k) { return attrs[k] ?? null; },
        removeAttribute(k) { delete attrs[k]; },
        hasAttribute(k) { return Object.hasOwn(attrs, k); },
        toggleAttribute(k, on) { if (on) attrs[k] = ''; else delete attrs[k]; },
        append(...xs) { this.children.push(...xs); },
        prepend(...xs) { this.children.unshift(...xs); },
        replaceChildren(...xs) { this.children = xs.slice(); },
        addEventListener(type, fn) { (this._l ||= {})[type] = (this._l[type] || []).concat(fn); },
        removeEventListener() {},
        dispatchEvent() { return true; },
        selectionStart: 0, selectionEnd: 0, setSelectionRange() {},
        querySelector() { return makeEl('', 'svg'); },
        querySelectorAll() { return []; },
        closest() { return null; },
        contains() { return false; },
        focus() {},
        click() { this.onclick?.({ stopPropagation() {}, preventDefault() {} }); },
        cloneNode() { return makeEl('', this.tagName); },
        getContext() { return { clearRect() {}, fillRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {}, fill() {}, arc() {} }; },
        getClientRects() { return [{}]; },
      };
      if (id) elements.set(id, node);
      return node;
    }
    for (const id of [
      'voiceDock','voiceStart','voiceClose','voiceStatus','voiceState','voiceCaption','voiceDetail','voiceWave','voiceAuto','voicePlay',
      'voiceSetup','voiceOptions','voiceDetails','voiceProfile','voiceInfo','voiceDict','voiceTalk',
      'voiceFold','voiceCancel','voiceProceed','voicePicker','voiceNow','voiceNext','voiceLang',
      'voiceSounds','voiceCpu','voiceModel','voiceModelRow','voiceLangRow','voiceFollow','voiceFollowRow',
      'promptInput','promptFiles',
    ]) makeEl(id, id === 'voiceWave' ? 'canvas' : id === 'promptInput' ? 'textarea' : 'button');
    elements.get('voiceDock').closest = () => null;

    const sockets = [];
    const tracks = [];
    class FakeWS {
      static OPEN = 1;
      constructor(url) {
        this.url = url;
        this.readyState = 1;
        this.closed = false;
        this.sent = [];
        sockets.push(this);
      }
      send(x) { this.sent.push(x); }
      close() { this.closed = true; this.readyState = 3; }
    }
    class FakeAudioContext {
      constructor() {
        this.audioWorklet = { addModule: async () => {} };
        this.destination = {};
      }
      async resume() {}
      createMediaStreamSource() { return { connect() {} }; }
      async close() {}
    }
    class FakeWorkletNode {
      constructor() { this.port = { onmessage: null, postMessage() {} }; FakeWorkletNode.last = this; }
      connect() {}
      disconnect() {}
    }
    const targetA = {
      session: 'Alpha', paneId: '%1', pane: { meta: {} }, socket: {},
      tmuxSessionId: '$1', tmuxSessionCreated: 100, incarnation: 'a'.repeat(32),
    };
    const ctx = {
      window: undefined, globalThis: {},
      console, TextEncoder, URL, URLSearchParams, Event, AbortController, Float32Array, Uint8Array, ArrayBuffer,
      performance: { now: () => 1000 },
      setTimeout: (fn) => 1, clearTimeout() {}, setInterval: () => 1, clearInterval() {},
      requestAnimationFrame: (fn) => { fn(); return 1; }, cancelAnimationFrame() {},
      localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
      navigator: {
        userAgent: 'Linux',
        mediaDevices: { getUserMedia: async () => {
          const track = { stopped: false, onended: null, stop() { this.stopped = true; }, getSettings: () => ({ echoCancellation: true }) };
          tracks.push(track);
          return { getTracks: () => [track], getAudioTracks: () => [track] };
        } },
      },
      location: { host: '127.0.0.1:1234', protocol: 'http:' },
      document: {
        activeElement: null, body: makeEl('body'), documentElement: makeEl('html'),
        getElementById: id => elements.get(id) || makeEl(id),
        createElement: tag => makeEl('', tag),
        querySelector: () => null, querySelectorAll: () => [],
        addEventListener() {},
      },
      getComputedStyle: () => ({ color: '#fff' }),
      matchMedia: () => ({ matches: false, addEventListener() {} }),
      WebSocket: FakeWS,
      AudioContext: FakeAudioContext,
      AudioWorkletNode: FakeWorkletNode,
      OrreryDemo: { ready: Promise.resolve(), mask: x => x },
      promptInput: elements.get('promptInput'),
      promptFiles: { entries: [], pending: false, choosing: false },
      promptRecipients: { names: [], hasRemote: () => false },
      promptRecipientRevision: 0,
      promptComposing: false,
      promptBusy: false,
      readerReply: { hasReference: false },
      activeSession: () => 'Alpha',
      activeRemoteTab: () => null,
      captureComposerTarget: () => targetA,
      namedComposerTarget: () => targetA,
      sameSteerTarget: (a, b) => Boolean(a && b && a.paneId === b.paneId && a.session === b.session),
      voiceAgent: () => ({ name: 'Alpha', program: 'codex', running: true, act_state: 'wait' }),
      currentAgentNamed: () => ({ name: 'Alpha', program: 'codex', running: true, act_state: 'wait' }),
      conversationView: { key: () => 'Alpha' },
      voiceTargets: () => [targetA],
      composerVocabulary: () => ({ program: 'codex' }),
      pendingAgentAction: () => null,
      addSpoken: (text) => { elements.get('promptInput').value += text; },
      showToast: (msg, err) => toasts.push({ msg, err }),
      fetch: async (url) => ({
        ok: true,
        json: async () => url === '/voice/session' ? { ticket: 'tok-1', finish: true } : {},
      }),
      addEventListener: (type, fn) => { listeners[type] = (listeners[type] || []).concat(fn); },
      removeEventListener() {},
      dispatchEvent: (ev) => { for (const fn of listeners[ev.type] || []) fn(ev); },
    };
    ctx.window = ctx;
    ctx.globalThis = ctx;
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync('voice_ui.js', 'utf8'), ctx);

    (async () => {
      const V = ctx.OrreryVoiceInput;
      const idleReason = V.busyReason();

      // 1. Start comment voice while idle -> exclusive routing to sink1.
      const s1Texts = [], s1States = [];
      let s1Accept = true, s1Released = 0;
      const sink1 = {
        canAccept: () => s1Accept,
        insert: t => s1Texts.push(t),
        onState: st => s1States.push(st),
        onRelease: () => { s1Released++; },
      };
      const started1 = V.startComment(sink1);
      for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r));
      const ws1 = sockets[0];
      const busyOther = V.busyReason();
      const started2WhileBusy = V.startComment({ canAccept: () => true, insert() {} });

      ws1.onmessage({ data: JSON.stringify({ ready: true }) });
      const dockCaptionReady = elements.get('voiceStatus').textContent;
      // Speech PCM frames arrive during comment dictation -> must NOT hold normal #promptInput Enter!
      for (let i = 0; i < 4; i++) {
        FakeWorkletNode.last.port.onmessage({ data: { generation: 0, pcm: new Uint8Array([1, 2, 3, 4]).buffer } });
      }
      elements.get('promptInput').value = 'type normally';
      const heldDuringComment = ctx.holdVoiceSend ? ctx.holdVoiceSend({ fromEnter: true }) : null;
      const finishSentDuringComment = ws1.sent.includes('finish');

      // Attempt to click Talk/Auto while comment session is running -> must NOT hijack!
      elements.get('voiceTalk').click();
      elements.get('voiceAuto').click();
      ws1.onmessage({ data: JSON.stringify({ generation: 0, text: 'hello comment' }) });
      const promptAfterComment = elements.get('promptInput').value;

      // 2. Late words after sink1 stops accepting -> silently discarded + closed (ws & track)!
      s1Accept = false;
      ws1.onmessage({ data: JSON.stringify({ generation: 0, text: 'too late' }) });
      const ws1ClosedAfterLate = ws1.closed;
      const track1StoppedAfterLate = tracks[0].stopped;
      const busyAfterClose = V.busyReason();
      const lateToast = toasts.map(t => t.msg);
      // Even if a stray frame arrives after close, nothing happens.
      ws1.onmessage({ data: JSON.stringify({ generation: 0, text: 'after close' }) });

      // 3. Normal dictation active -> notifies listeners immediately & blocks comment mic with reason!
      toasts.length = 0;
      let readyEvents = 0;
      listeners['orrery:voice-ready'] = (listeners['orrery:voice-ready'] || []).concat(() => { readyEvents++; });
      elements.get('promptInput').value = '';
      elements.get('voiceStart').click();
      const readyEventsOnStart = readyEvents;
      for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r));
      const ws2 = sockets[1];
      ws2.onmessage({ data: JSON.stringify({ ready: true }) });
      const busyDict = V.busyReason();
      const startedDuringDict = V.startComment(sink1);
      ws2.onmessage({ data: JSON.stringify({ generation: 0, text: 'normal speech' }) });
      const promptAfterNormal = elements.get('promptInput').value;

      // Esc inside comment editor does NOT close voice!
      let prevented = false;
      for (const fn of listeners.keydown || []) {
        fn({
          key: 'Escape',
          target: { closest: sel => sel.includes('.conversation-pdf-region-editor') ? {} : null },
          preventDefault() { prevented = true; },
          stopImmediatePropagation() {},
        });
      }
      const dictStillOpenAfterEditorEsc = !ws2.closed && !prevented;

      // Switch normal session to Converse -> comment mic blocked with call reason!
      elements.get('voiceTalk').click();
      const busyCall = V.busyReason();
      const startedDuringCall = V.startComment(sink1);
      const callStillOpen = !ws2.closed;

      // Close normal dictation -> late frame dropped immediately after !live.
      elements.get('voiceClose').click();
      const ws2Closed = ws2.closed;
      const promptBeforeLateNormal = elements.get('promptInput').value;
      ws2.onmessage({ data: JSON.stringify({ generation: 0, text: 'ghost words' }) });
      const promptAfterLateNormal = elements.get('promptInput').value;

      // 4. restart_cpu from comment voice shows reason toast and closes WITHOUT opening setup modal.
      toasts.length = 0;
      const s1StatesBeforeCpu = s1States.slice();
      const s1ReleasedBeforeCpu = s1Released;
      const startedCpu = V.startComment(sink1);
      for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r));
      const ws3 = sockets[2];
      ws3.onmessage({ data: JSON.stringify({ restart_cpu: true }) });
      const commentCpuClosed = ws3.closed && elements.get('voiceSetup').hidden;
      const commentCpuToast = toasts.map(t => t.msg);

      // 5. While setup modal is open (e.g. from normal voice restart_cpu), comment mic is blocked until dismissed.
      elements.get('voiceStart').click();
      for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r));
      const ws4 = sockets[3];
      ws4.onmessage({ data: JSON.stringify({ restart_cpu: true }) });
      const setupOpen = !elements.get('voiceSetup').hidden;
      const busySetup = V.busyReason();
      const startedDuringSetup = V.startComment(sink1);
      elements.get('voiceCancel').click();
      const busyAfterDismiss = V.busyReason();

      console.log(JSON.stringify({
        idleReason, started1, busyOther, started2WhileBusy,
        dockCaptionReady, heldDuringComment, finishSentDuringComment,
        s1States: s1StatesBeforeCpu, s1Texts, s1Released: s1ReleasedBeforeCpu, promptAfterComment,
        ws1ClosedAfterLate, track1StoppedAfterLate, busyAfterClose, lateToast,
        readyEventsOnStart, busyDict, startedDuringDict, promptAfterNormal, dictStillOpenAfterEditorEsc,
        busyCall, startedDuringCall, callStillOpen,
        ws2Closed, promptBeforeLateNormal, promptAfterLateNormal,
        startedCpu, commentCpuClosed, commentCpuToast,
        setupOpen, busySetup, startedDuringSetup, busyAfterDismiss,
      }));
    })();
    """
    out = _node(script)
    assert out["idleReason"] == ""
    assert out["started1"] is True
    assert out["busyOther"] == "Voice input is already active for another comment."
    assert out["started2WhileBusy"] is False
    assert out["dockCaptionReady"] == "Listening"
    assert out["heldDuringComment"] is not True
    assert out["finishSentDuringComment"] is False
    assert out["s1States"] == ["starting", "listening"]
    assert out["s1Texts"] == ["hello comment"]
    assert out["s1Released"] == 1
    assert out["promptAfterComment"] == "type normally"
    assert out["ws1ClosedAfterLate"] is True
    assert out["track1StoppedAfterLate"] is True
    assert out["busyAfterClose"] == ""
    assert out["lateToast"] == ["Last words were not added"]
    assert out["readyEventsOnStart"] >= 1
    assert out["busyDict"] == "Voice comments are unavailable while dictation is active."
    assert out["startedDuringDict"] is False
    assert out["promptAfterNormal"] == "normal speech"
    assert out["dictStillOpenAfterEditorEsc"] is True
    assert out["busyCall"] == "Voice comments are unavailable during a call."
    assert out["startedDuringCall"] is False
    assert out["callStillOpen"] is True
    assert out["ws2Closed"] is True
    assert out["promptAfterLateNormal"] == out["promptBeforeLateNormal"]
    assert out["startedCpu"] is True
    assert out["commentCpuClosed"] is True
    assert any("Accelerator failed" in m for m in out["commentCpuToast"])
    assert out["setupOpen"] is True
    assert out["busySetup"] == "Voice comments are unavailable while voice setup is open."
    assert out["startedDuringSetup"] is False
    assert out["busyAfterDismiss"] == ""


def _install_fake_voice_in_cockpit(js):
    js("""(() => {
      window.__fv = { sockets: [], tracks: [] };
      window.WebSocket = class FakeWS {
        static OPEN = 1;
        constructor(url) {
          this.url = url; this.readyState = 1; this.closed = false; this.sent = [];
          if (url.includes('/voice/ws')) window.__fv.sockets.push(this);
        }
        send(x) { this.sent.push(x); }
        close() { this.closed = true; this.readyState = 3; }
      };
      window.AudioContext = class {
        constructor() { this.audioWorklet = { addModule: async () => {} }; this.destination = {}; }
        async resume() {}
        createMediaStreamSource() { return { connect() {} }; }
        async close() {}
      };
      window.AudioWorkletNode = class {
        constructor() { this.port = { onmessage: null, postMessage() {} }; window.__fv.node = this; }
        connect() {} disconnect() {}
      };
      Object.defineProperty(navigator, 'mediaDevices', {
        configurable: true,
        value: {
          getUserMedia: async () => {
            const track = { stopped: false, onended: null, stop() { this.stopped = true; }, getSettings: () => ({ echoCancellation: true }) };
            window.__fv.tracks.push(track);
            return { getTracks: () => [track], getAudioTracks: () => [track] };
          },
        },
      });
      const prior = window.fetch;
      window.fetch = (input, options) => {
        const url = new URL(typeof input === 'string' ? input : input.url, location.href);
        if (url.pathname === '/voice/session') return Promise.resolve(Response.json({ ticket: 'tok-ui', finish: true }));
        return prior(input, options);
      };
    })()""")


def _start_and_speak_in_comment(js, wait, text="spoken word"):
    prev = js("window.__fv.sockets.length")
    wait("Boolean(window.OrreryVoiceInput && !document.querySelector('.conversation-pdf-region-editor:not([hidden]) .conversation-comment-mic')?.disabled)")
    js("document.querySelector('.conversation-pdf-region-editor:not([hidden]) .conversation-comment-mic').click()")
    wait(f"window.__fv.sockets.length==={prev + 1} && window.__fv.tracks.length==={prev + 1}")
    js(f"""(() => {{
      const ws = window.__fv.sockets[{prev}];
      ws.onmessage({{ data: JSON.stringify({{ ready: true }}) }});
      ws.onmessage({{ data: JSON.stringify({{ generation: 0, text: {json.dumps(text)} }}) }});
    }})()""")
    wait(f"document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea').value.includes({json.dumps(text)})")
    return prev


def test_real_ui_closing_reader_or_surface_stops_mic_and_ws(cockpit):
    """Spoken words in conversation quote, Reader close, and agent switch all stop track and close WS."""
    from test_conversation_inline_images import message, prepare
    from selecting import PRESS, RELEASE
    js, wait, client = prepare(cockpit, [message("one", "Select this passage for voice input.")])
    _install_fake_voice_in_cockpit(js)
    # 1. Start comment voice, speak, send normal Enter on #promptInput while comment mic is open!
    js("""(() => {
      window.__sent=[];
      requestComposerInput=async(t,m)=>{window.__sent.push(m.data);return {status:'accepted'};};
      const el=document.querySelector('[data-event-id="one"] .conversation-text');
      const r=document.createRange();r.selectNodeContents(el);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })()""")
    js(PRESS + RELEASE)
    wait("Boolean(document.querySelector('.conversation-pdf-region-editor:not([hidden])'))")
    idx = _start_and_speak_in_comment(js, wait, "alpha note")
    # Speech frames arrive -> #promptInput Enter MUST still send immediately, not send 'finish' to comment WS!
    js("""(() => {
      for (let i = 0; i < 4; i++) window.__fv.node.port.onmessage({ data: { generation: 0, pcm: new Uint8Array([1,2,3,4]).buffer } });
      promptInput.value = 'normal message';
      promptInput.focus();
      promptInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    })()""")
    wait("window.__sent.length===1")
    assert js("window.__sent[0]") == "normal message"
    assert not js(f"window.__fv.sockets[{idx}].sent.includes('finish')")
    # Closing Reader MUST stop track AND close WS even with spoken words written!
    js("conversationView.close()")
    assert js(f"window.__fv.tracks[{idx}].stopped") is True
    assert js(f"window.__fv.sockets[{idx}].closed") is True


def test_real_ui_closing_pdf_and_image_surfaces_stops_mic_and_ws(cockpit):
    """Closing an image edit surface or Reader stops mic track and closes WS."""
    from test_conversation_image_region_browser import _img_payload, _setup_image_reader, _drag
    js, wait, client = _setup_image_reader(cockpit, _img_payload(200, 120))
    _install_fake_voice_in_cockpit(js)
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    r = js("(()=>{const b=document.querySelector('.conversation-preview-image').getBoundingClientRect();return {l:b.left,t:b.top,w:b.width,h:b.height};})()")
    _drag(client, r["l"] + r["w"] * 0.2, r["t"] + r["h"] * 0.2, r["l"] + r["w"] * 0.5, r["t"] + r["h"] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    idx1 = _start_and_speak_in_comment(js, wait, "img voice")
    # Toggle image edit off -> both track and WS close immediately.
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    assert js(f"window.__fv.tracks[{idx1}].stopped") is True
    assert js(f"window.__fv.sockets[{idx1}].closed") is True
    # Reopen image edit, speak, then close Reader -> both track and WS close immediately.
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    _drag(client, r["l"] + r["w"] * 0.2, r["t"] + r["h"] * 0.2, r["l"] + r["w"] * 0.5, r["t"] + r["h"] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    idx2 = _start_and_speak_in_comment(js, wait, "img reader close")
    js("conversationView.close()")
    assert js(f"window.__fv.tracks[{idx2}].stopped") is True
    assert js(f"window.__fv.sockets[{idx2}].closed") is True


@pytest.mark.parametrize('action', ['mic', 'save', 'cancel', 'unheard', 'timeout'])
def test_comment_final_words(pdf_edit, action):
    from test_conversation_pdf_edit import EDITOR, NOTES, notes_in, send
    js, wait, _, drag, _ = pdf_edit
    _install_fake_voice_in_cockpit(js)
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    _start_and_speak_in_comment(js, wait, "first")
    js(f"window.box={EDITOR};window.ws=__fv.sockets[0]")
    if action == 'timeout':
        js("""{const timer=window.setTimeout;
          window.setTimeout=(fn,ms,...rest)=>ms===6000?(window.endWait=fn,0):timer(fn,ms,...rest)}""")
    if action in ('save', 'unheard', 'timeout'):
        js("box.querySelector('textarea').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))")
        assert js("!!box.querySelector('[aria-busy=true]')")
    else:
        js("box.querySelector('.conversation-comment-mic').click()")
    assert js("__fv.tracks[0].stopped && ws.sent.includes('finish') && !ws.closed && !box.hidden")
    if action == 'timeout':
        js("endWait()")
        assert js("ws.closed && !box.hidden && !box.querySelector('[aria-busy=true]')")
        assert js("box.querySelector('textarea').value==='first' && document.body.innerText.includes('Check the last words')")
        return
    if action == 'cancel':
        js("conversationView.close()")
    if action == 'unheard':
        js("ws.onmessage({data:JSON.stringify({generation:0,unheard:true})})")
    else:
        js("ws.onmessage({data:JSON.stringify({generation:0,text:'last'})})")
    if action == 'cancel':
        assert js("ws.closed && !box.querySelector('textarea').value.includes('last')")
        return
    js("ws.onmessage({data:JSON.stringify({generation:0,finished:true})})")
    if action == 'save':
        wait(f"ws.closed && box.hidden && {NOTES}===1")
        assert js("edit.sends") == 0
        assert notes_in(send(js, wait, 1))[0][-1] == 'first last'
        return
    wait("ws.closed && !box.hidden && !box.querySelector('.conversation-comment-mic').disabled")
    assert js("box.querySelector('textarea').value") == ("first" if action == 'unheard' else "first last")


def test_real_ui_closing_pdf_surface_stops_mic_and_ws(pdf_edit):
    """Closing a PDF edit surface or Reader while dictating stops track and closes WS."""
    from test_conversation_pdf_edit import EDITOR
    js, wait, client, drag, at = pdf_edit
    _install_fake_voice_in_cockpit(js)
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    idx1 = _start_and_speak_in_comment(js, wait, "pdf voice")
    js("conversationView.close()")
    assert js(f"window.__fv.tracks[{idx1}].stopped") is True
    assert js(f"window.__fv.sockets[{idx1}].closed") is True


def test_real_ui_agent_tab_switch_and_browser_tab_hide_stop_conversation_and_md_voice(pdf_edit):
    """Switching agent tab or hiding browser tab stops mic track and closes WS for conversation and Markdown."""
    from selecting import PRESS, RELEASE
    from test_markdown_around import opened
    js, wait, client, drag, at = pdf_edit
    _install_fake_voice_in_cockpit(js)
    # Prepare a second agent tab so switching calls relocate(..., {visible:false, suspend:true}).
    js("""(() => {
      const b={name:'AgentB',program:'codex',provider:'p2',running:true,act_state:'wait',history_binding:'bound',transcript_path:'/fixture/b.jsonl'};
      liveRosterAgents=[...liveRosterAgents,b];currentAgents=[...currentAgents,b];
      createPane('AgentB',{paneId:'%902',windowId:'@902',width:80,height:20,alternateOn:true,mouseTracking:false});
      sessionGroups.get('AgentB').incarnation='b'.repeat(32);
      renderRoster();
    })()""")
    # 1. Markdown quote box: hide browser tab -> track and WS close.
    opened(js, wait)
    js("""(() => {
      const doc=document.querySelector('.conversation-preview-markdown'),walk=document.createTreeWalker(doc,4);
      const node=walk.nextNode();
      const r=document.createRange();r.selectNodeContents(node);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })()""")
    js(PRESS + RELEASE)
    wait("Boolean(document.querySelector('.conversation-pdf-region-editor:not([hidden])'))")
    md_hide = _start_and_speak_in_comment(js, wait, "md hide")
    js("""(() => {
      Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
      document.dispatchEvent(new Event('visibilitychange'));
    })()""")
    assert js(f"window.__fv.tracks[{md_hide}].stopped") is True
    assert js(f"window.__fv.sockets[{md_hide}].closed") is True
    js("Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'));")

    # 2. Markdown quote box: switch to another agent tab -> track and WS close.
    md_switch = _start_and_speak_in_comment(js, wait, "md switch")
    js("setActive('%902')")
    assert js(f"window.__fv.tracks[{md_switch}].stopped") is True
    assert js(f"window.__fv.sockets[{md_switch}].closed") is True
    js("setActive('%901')")
    wait("Boolean(document.querySelector('.conversation-scroll'))")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-cancel-note')?.click()")

    # 3. Conversation quote box: hide browser tab & switch agent tab -> track and WS close.
    js("""(() => {
      const ev=document.querySelector('.conversation-event .conversation-text');
      const r=document.createRange();r.selectNodeContents(ev);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })()""")
    js(PRESS + RELEASE)
    wait("Boolean(document.querySelector('.conversation-pdf-region-editor:not([hidden])'))")
    c_hide = _start_and_speak_in_comment(js, wait, "conv hide")
    js("""(() => {
      Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
      document.dispatchEvent(new Event('visibilitychange'));
    })()""")
    assert js(f"window.__fv.tracks[{c_hide}].stopped") is True
    assert js(f"window.__fv.sockets[{c_hide}].closed") is True
    js("Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'));")

    c_switch = _start_and_speak_in_comment(js, wait, "conv switch")
    js("setActive('%902')")
    assert js(f"window.__fv.tracks[{c_switch}].stopped") is True
    assert js(f"window.__fv.sockets[{c_switch}].closed") is True


def test_real_ui_send_button_refuses_recipient_change_during_dictation(cockpit):
    """Speaking to A, switching to B, and clicking Send by coordinates must refuse instead of sending to B."""
    from test_conversation_inline_images import message, prepare
    js, wait, client = prepare(cockpit, [message("one", "Hello from A.")])
    _install_fake_voice_in_cockpit(js)
    js("""(() => {
      const b={name:'AgentB',program:'codex',provider:'p2',running:true,act_state:'wait',history_binding:'bound',transcript_path:'/fixture/b.jsonl'};
      liveRosterAgents=[...liveRosterAgents,b];currentAgents=[...currentAgents,b];
      createPane('AgentB',{paneId:'%902',windowId:'@902',width:80,height:20,alternateOn:true,mouseTracking:false});
      sessionGroups.get('AgentB').incarnation='b'.repeat(32);
      renderRoster();
      window.__sent=[];
      requestComposerInput=async(t,m)=>{window.__sent.push({session:t.session,data:m.data});return {status:'accepted'};};
      promptInput.value='draft for A';
      promptInput.dispatchEvent(new Event('input',{bubbles:true}));
      document.getElementById('voiceStart').click();
    })()""")
    wait("window.__fv.sockets.length===1 && window.__fv.tracks.length===1")
    js("""(() => {
      const ws=window.__fv.sockets[0];
      ws.onmessage({data:JSON.stringify({ready:true})});
      for(let i=0;i<4;i++)window.__fv.node.port.onmessage({data:{generation:0,pcm:new Uint8Array([1,2,3,4]).buffer}});
      setActive('%902');
    })()""")
    wait("activeSession()==='AgentB'")
    btn = js("(()=>{const r=promptSendBtn.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2,disabled:promptSendBtn.disabled};})()")
    assert not btn["disabled"]
    client.call("Input.dispatchMouseEvent", type="mouseMoved", x=btn["x"], y=btn["y"])
    client.call("Input.dispatchMouseEvent", type="mousePressed", x=btn["x"], y=btn["y"], button="left", clickCount=1)
    client.call("Input.dispatchMouseEvent", type="mouseReleased", x=btn["x"], y=btn["y"], button="left", clickCount=1)
    wait("Boolean(document.getElementById('promptVoiceRefusal') && !document.getElementById('promptVoiceRefusal').hidden)")
    assert js("window.__sent.length") == 0


def test_real_ui_switching_to_another_quote_before_words_stops_prior_voice(cockpit):
    """Selecting another passage before first spoken words arrive stops the first comment mic and WS."""
    from test_conversation_inline_images import message, prepare
    from selecting import PRESS, RELEASE
    js, wait, client = prepare(cockpit, [message("one", "First passage."), message("two", "Second passage.")])
    _install_fake_voice_in_cockpit(js)

    def select_msg(ev):
        js(f"""(() => {{
          const el=document.querySelector('[data-event-id="{ev}"] .conversation-text');
          const r=document.createRange();r.selectNodeContents(el);
          getSelection().removeAllRanges();getSelection().addRange(r);
        }})()""")
        js(PRESS + RELEASE)
        wait("Boolean(document.querySelector('.conversation-pdf-region-editor:not([hidden])'))")

    select_msg("one")
    wait("Boolean(window.OrreryVoiceInput && !document.querySelector('.conversation-pdf-region-editor:not([hidden]) .conversation-comment-mic')?.disabled)")
    js("document.querySelector('.conversation-pdf-region-editor:not([hidden]) .conversation-comment-mic').click()")
    wait("window.__fv.sockets.length===1 && window.__fv.tracks.length===1")
    js("window.__fv.sockets[0].onmessage({data:JSON.stringify({ready:true})})")
    # Switch to passage two BEFORE any event.text arrives!
    select_msg("two")
    assert js("window.__fv.tracks[0].stopped") is True
    assert js("window.__fv.sockets[0].closed") is True
    js("window.__fv.sockets[0].onmessage({data:JSON.stringify({generation:0,text:'late for one'})})")
    assert js("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea').value") == ""
