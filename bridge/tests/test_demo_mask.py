"""Demo mode masks the user and machine name on screen only (2026-09-30).

Run from bridge/: ``python -m pytest tests/test_demo_mask.py``.

demo_mask.js is plain JavaScript; these tests run it in node. The names are
made up ("mira", "ミラ", "mira-studio"): nothing here reads the real account.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
BRIDGE = HERE.parent
MASK_JS = BRIDGE / "demo_mask.js"
NODE = shutil.which("node")
IDENTITY = {"users": ["mira", "ミラ", "anne"], "hosts": ["mira-studio.local", "mira-studio"]}

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(script: str, **data) -> object:
    """Run `script` in node with M (the module), m (a masker for IDENTITY)
    and D (the data) defined; it prints JSON."""
    prelude = (f"const M=require({json.dumps(str(MASK_JS))});"
               f"const m=M.create({json.dumps(IDENTITY)});"
               f"const D={json.dumps(data)};")
    done = subprocess.run([NODE, "-e", prelude + script], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_launch_review_masks_only_the_confirmation():
    html = (BRIDGE / "cockpit.html").read_text()
    handler = html.split("document.getElementById('railReview').onclick=", 1)[1].split("\n};", 1)[0] + "\n}"
    result = run("""
        const OrreryDemo=M.create({words:['Orchid'],hosts:['test-host']});
        const document={getElementById:()=>({hidePopover(){}})}, spawnSubmit={disabled:false};
        const spawnModelButton={title:'Model'},spawnMachineButton={title:'test-host'},spawnDirButton={title:'Folder'};
        const railFull=false,railPolicyWarning={hidden:true},railSpeed={checked:false},spawnTask={value:'Review Orchid'};
        const result={};globalThis.window={confirm:text=>{result.message=text;return true}};
        const spawnForm={requestSubmit(){result.task=spawnTask.value}};
        eval('('+D.handler+')()');
        console.log(JSON.stringify(result));
    """, handler=handler)
    assert result == {"message": "Model\n*********\nFolder\nReview ******\n\nLaunch?", "task": "Review Orchid"}


def mask(*texts: str) -> list[str]:
    return run("console.log(JSON.stringify(D.t.map(t=>m.mask(t))))", t=list(texts))


# ---------------------------------------------------------------- positive

@pytest.mark.parametrize("text, shown", [
    ("/Users/mira/work/notes.md", "/Users/****/work/notes.md"),
    ("cd /home/mira", "cd /home/****"),
    ("C:\\Users\\mira\\Desktop", "C:\\Users\\****\\Desktop"),
    ("/mnt/c/Users/mira/Downloads", "/mnt/c/Users/****/Downloads"),
    ("file:///Users/mira/a.png", "file:///Users/****/a.png"),
    ("see /USERS/Mira/x", "see /USERS/****/x"),                      # any letter case
    ("mira@mira-studio ~ %", "****@*********** ~ %"),                # a shell prompt
    ("ssh mira-studio.local", "ssh *****************"),
    ("/Users/ミラ/メモ", "/Users/＊＊/メモ"),                           # wide characters, wide masks
])
def test_positive_names_are_masked_in_place(text, shown):
    assert mask(text) == [shown]
    assert len(shown) == len(text)


def test_positive_the_mask_keeps_the_display_width():
    widths = run("""
      const w=s=>[...s].reduce((n,c)=>n+(/[\\u3000-\\u9fff\\uff00-\\uff60]/.test(c)?2:1),0);
      console.log(JSON.stringify(D.t.map(t=>[w(t),w(m.mask(t))])));""",
                 t=["/Users/ミラ/x", "/Users/mira/x", "mira@mira-studio $"])
    assert all(before == after for before, after in widths)


def test_positive_a_colour_change_inside_a_name_does_not_hide_it_from_the_mask():
    """Review P2-4."""
    assert mask("/Users/mi\x1b[31mra\x1b[0m/private.txt") == ["/Users/**\x1b[31m**\x1b[0m/private.txt"]


@pytest.mark.parametrize(("raw", "shown"), [
    ("/mnt/c/Users/Profile/work", "/mnt/c/Users/*******/work"),
    (r"C:\Users\Profile\work", r"C:\Users\*******\work"),
    ("D:/Users/Other Profile/work", "D:/Users/*************/work"),
    ("/mnt/d/Users/Other Profile", "/mnt/d/Users/*************"),
])
def test_windows_profiles_are_hidden_without_a_windows_login_name(raw, shown):
    result = run("""
      console.log(JSON.stringify([
        m.project(D.raw,{wholePath:true}).text,
        m.project('Working directory: '+D.raw,{literalPath:D.raw}).text,
        m.terminal(D.raw+'/work')
      ]));
    """, raw=raw)
    assert result == [shown, f"Working directory: {shown}", shown + "/work"]


def test_positive_a_screen_repainted_row_by_row_keeps_its_rows_apart():
    """Found on the real terminal: tmux repaints with a cursor move before each
    row and no line break, so "…page" + "mira@…" and "/Users/mira" + "mira@…"
    ran together into one word and were not masked."""
    rows = ("\x1b[1;1Hlast page\x1b[K\x1b[2;1Hmira@mira-studio:~$ pwd"
            "\x1b[3;1H/Users/mira\x1b[4;1Hmira@mira-studio:~$ ")
    assert mask(rows) == [rows.replace("mira@mira-studio", "****@***********").replace("/Users/mira", "/Users/****")]


# ---------------------------------------------------------------- negative

@pytest.mark.parametrize("text", [
    "ask mira later",            # the name as an ordinary word
    "admiral",                   # inside another word
    "/Users/miranda/x",          # a different user whose name starts the same
    "/Users/shared/mira",        # the name deeper in a path, not the home folder
    "amira@example.com",         # a longer name before @
    "mira-studios",              # a longer host name
    "~/work/notes.md",           # already short
])
def test_negative_other_text_is_left_alone(text):
    assert mask(text) == [text]


def test_negative_without_names_nothing_changes():
    result = run("""
      const off=M.create({});
      console.log(JSON.stringify([off.active,off.mask(D.t)]));""",
                 t="/Users/mira/x mira@mira-studio")
    assert result == [False, "/Users/mira/x mira@mira-studio"]


# ---------------------------------------------------------------- backend

def test_identity_comes_from_home_and_the_host_name(monkeypatch):
    sys.path.insert(0, str(BRIDGE))
    import orrery_backend as ob
    import socket
    monkeypatch.setenv("HOME", "/Users/mira")
    monkeypatch.setattr(socket, "gethostname", lambda: "mira-studio.local")
    monkeypatch.setattr(ob, "windows_user", lambda: "")
    identity = ob.demo_identity()
    assert identity["home"] == "/Users/mira"
    assert identity["users"][0] == "mira"
    assert identity["hosts"] == ["mira-studio.local", "mira-studio"]


def test_the_page_loads_the_masker_before_it_connects():
    html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    assert html.index('<script src="demo_mask.js">') < html.index('<script src="demo_mode.js">')
    assert "OrreryDemo.ready.then(connect);" in html
    assert "\nconnect();\n" not in html


# ---------------------------------------------------------------- added words
# Words the user adds (a person's name written in Mail, a project name). Made up.

def words_mask(words, *texts):
    return run("const w=M.create({...D.id,words:D.words});console.log(JSON.stringify(D.t.map(t=>w.mask(t))))",
               id=IDENTITY, words=words, t=list(texts))


@pytest.mark.parametrize("text, shown", [
    ("Ask Kobo now", "Ask **** now"),
    ("KOBO.", "****."),                         # any letter case
    ("kobo@example", "****@example"),
    ("from Anne Lee:", "from ********:"),       # a word with a space
    ("ミラノさんへ", "＊＊＊さんへ"),              # a word in Japanese: anywhere, wide masks
])
def test_positive_added_words_are_masked(text, shown):
    assert words_mask(["Kobo", "Anne Lee", "ミラノ"], text) == [shown]


@pytest.mark.parametrize("text", ["kobold", "x_kobo", "Kobo2", "Annie Lee"])
def test_negative_an_added_latin_word_inside_another_word_is_left_alone(text):
    assert words_mask(["Kobo", "Anne Lee"], text) == [text]


def test_negative_one_letter_words_and_blank_entries_are_ignored():
    assert words_mask(["a", " ", ""], "a cat") == ["a cat"]


@pytest.mark.parametrize(("raw", "shown"), [
    ("Go to https://demo.invalid:8443/private?a=secret&b=long#fragment.", "Go to [URL]."),
    ("(wss://demo.invalid/folder[a](b)) and www.demo.invalid/private", "([URL]) and [URL]"),
    ("mailto:someone@desk.invalid", "[URL]"),
    ("file:///var/link%20target/report.png", "[path]"),
    ("file://private-host/shares/report.png", "[path]"),
    ("file:///C:/Users/mira/a.png", "[path]"),
    ("Read /var/lab/private.png then continue", "Read [path] then continue"),
    ("~/secret/日本語.txt", "[path]"),
    (r"Try C:\Program Files\Private\report name.png now", "Try [path] now"),
    (r"Copy \\private-host\shared\report.txt", "Copy [path]"),
    (r"Open /tmp/Red\ Room/private.png and /tmp/other", "Open [path] and [path]"),
    ('Use "/tmp/Red Room/no extension" and continue', 'Use "[path]" and continue'),
    ("<script>alert(1)</script> <img src=\"/tmp/private.png\" onerror=\"alert(2)\">",
     '<script>alert(1)</script> <img src="[path]" onerror="alert(2)">'),
])
def test_strict_location_mask_uses_fixed_labels(raw, shown):
    assert run("""
      const strict=M.create({...D.id,hideLocations:true});
      console.log(JSON.stringify(strict.mask(D.raw)));
    """, id=IDENTITY, raw=raw) == shown


def test_strict_clipboard_offsets_and_known_labels():
    result = run("""
      const strict=M.create({...D.id,hideLocations:true});
      const result=strict.project(D.raw);
      const src=(start,end)=>D.raw.slice(M.originalOffset(start,result.ranges),
        M.originalOffset(end,result.ranges,true));
      console.log(JSON.stringify([
        result.text,src(3,5),src(9,14),src(0,result.text.length),
        strict.project('Preview notes without suffix',{literalPath:'notes without suffix'}).text,
        strict.project('Only a file name',{wholePath:true}).text
      ]));
    """, id=IDENTITY, raw="a https://secret.invalid/a + /very/long/filename b")
    assert result == ["a [URL] + [path] b", "https://secret.invalid/a",
                      " /very/long/filename", "a https://secret.invalid/a + /very/long/filename b",
                      "Preview [path]", "[path]"]


def test_terminal_renders_fixed_markers_in_original_columns():
    url = "https://secret.invalid/abc"
    raw = f"Go {url} then \x1b[31m~/private/日本語.txt\x1b[0m!"
    result = run("""
      let strict=M.create({...D.id,hideLocations:true});
      let out=strict.terminal(D.raw);
      console.log(JSON.stringify([out, D.raw.length===out.length]));
    """, id=IDENTITY, raw=raw)
    assert result == ["Go <>" + " " * (len(url) - 2) + " then \x1b[31m[]        \u3000\u3000\u3000    \x1b[0m!", True]


@pytest.mark.parametrize(("raw", "shown"), [
    ("/log", "/log"),                                              # the composer while typing
    ("$ /compact", "$ /compact"),                                  # a sent command
    ("/frontend-design:frontend-design make it", "/frontend-design:frontend-design make it"),
    ("Run /log, then /review.", "Run /log, then /review."),
    ("/log /tmp/private/notes.md", "/log [path]"),                 # a real path after it is still hidden
    ("/Red Room/private.png", "[path]"),                           # spaces up to a later separator
    ("/var/lab", "[path]"),
])
def test_strict_location_mask_leaves_slash_commands(raw, shown):
    """2026-11-30: with locations hidden, /log showed as [path] in the
    composer, the skill list and the sent command."""
    assert run("""
      const strict=M.create({...D.id,hideLocations:true});
      console.log(JSON.stringify(strict.mask(D.raw)));
    """, id=IDENTITY, raw=raw) == shown


# ---------------------------------------------------------------- badge placement

def test_demo_badge_shown_on_desktop_and_omitted_on_mobile_pages():
    mode_js = BRIDGE / "demo_mode.js"
    script = """
      const fs = require('fs');
      const vm = require('vm');
      const maskCode = fs.readFileSync(D.maskJs, 'utf8');
      const modeCode = fs.readFileSync(D.modeJs, 'utf8');
      function runCase({ mobileDemo = false, selector = '', preExistingBadge = false }) {
        const appended = [];
        const attrs = new Map();
        const makeEl = tag => ({
          nodeType: 1,
          nodeName: tag.toUpperCase(),
          className: '',
          textContent: '',
          hidden: false,
          attrs: {},
          setAttribute(k, v) { this.attrs[k] = v; },
          getAttribute(k) { return this.attrs[k] || null; },
          hasAttribute(k) { return k in this.attrs; },
          appendChild() {},
          querySelector() { return { textContent: '', href: '', addEventListener() {} }; },
          querySelectorAll() { return []; },
        });
        if (preExistingBadge) {
          const existing = makeEl('div');
          existing.className = 'demo-badge';
          appended.push(existing);
        }
        const docEl = {
          nodeType: 1,
          nodeName: 'HTML',
          setAttribute(k, v) { attrs.set(k, v); },
          getAttribute(k) { return attrs.get(k) || null; },
          hasAttribute(k) { return attrs.has(k); },
          appendChild() {},
          querySelectorAll() { return []; },
        };
        const body = {
          nodeType: 1,
          nodeName: 'BODY',
          appendChild(el) { appended.push(el); return el; },
          querySelectorAll() { return []; },
        };
        const doc = {
          documentElement: docEl,
          head: { appendChild() {} },
          body,
          createElement: makeEl,
          createTreeWalker() { return { nextNode() { return null; } }; },
          querySelector(sel) {
            if (sel === '.demo-badge') return appended.find(e => e.className === 'demo-badge') || null;
            if (sel === '.mobile-brand,.reader-bar') return selector ? {} : null;
            return null;
          },
          querySelectorAll() { return []; },
          addEventListener() {},
        };
        docEl.ownerDocument = doc;
        const ctx = {
          document: doc,
          location: { search: '?demo=1', href: 'http://127.0.0.1/?demo=1', reload() {}, replace() {} },
          localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
          MutationObserver: class { observe() {} disconnect() {} },
          requestAnimationFrame() { return 1; },
          setTimeout, clearTimeout, URL, URLSearchParams, Promise, console,
          addEventListener() {},
          removeEventListener() {},
        };
        ctx.window = ctx;
        ctx.OrreryDemoBootstrap = { on: true, words: [], identity: D.id };
        if (mobileDemo) ctx.OrreryMobileDemo = {};
        vm.createContext(ctx);
        vm.runInContext(maskCode, ctx);
        vm.runInContext(modeCode, ctx);
        return ctx.OrreryDemo.ready.then(() => {
          const badge = appended.find(e => e.className === 'demo-badge') || null;
          const afterStart = {
            count: appended.filter(e => e.className === 'demo-badge').length,
            hidden: badge ? badge.hidden : null,
            text: badge ? badge.textContent : null,
            aria: badge ? badge.attrs['aria-label'] : null,
            demoAttr: attrs.get('data-demo'),
          };
          ctx.OrreryDemo.refresh({ on: false, identity: D.id, words: [] });
          const afterOff = { hidden: badge ? badge.hidden : null, demoAttr: attrs.get('data-demo') };
          ctx.OrreryDemo.refresh({ on: true, identity: D.id, words: [] });
          const afterOn = { hidden: badge ? badge.hidden : null, demoAttr: attrs.get('data-demo') };
          return { afterStart, afterOff, afterOn };
        });
      }
      Promise.all([
        runCase({}),
        runCase({ mobileDemo: true, selector: '.mobile-brand' }),
        runCase({ selector: '.reader-bar', preExistingBadge: true }),
      ]).then(res => console.log(JSON.stringify(res)));
    """
    done = subprocess.run(
        [NODE, "-e", f"const D={json.dumps({'maskJs': str(MASK_JS), 'modeJs': str(mode_js), 'id': IDENTITY})};" + script],
        capture_output=True, text=True, check=True,
    )
    desktop, mobile, reader = json.loads(done.stdout)
    assert desktop["afterStart"] == {
        "count": 1, "hidden": False, "text": "DEMO", "aria": "Demo mode", "demoAttr": "on",
    }
    assert desktop["afterOff"] == {"hidden": True, "demoAttr": "off"}
    assert desktop["afterOn"] == {"hidden": False, "demoAttr": "on"}
    assert mobile["afterStart"] == {
        "count": 0, "hidden": None, "text": None, "aria": None, "demoAttr": "on",
    }
    assert reader["afterStart"]["demoAttr"] == "on"
    assert reader["afterOn"] == {"hidden": True, "demoAttr": "on"}


def test_attach_frame_and_refresh_sync_demo_state_and_input_style_to_child_iframes():
    mode_js = BRIDGE / "demo_mode.js"
    script = """
      const fs = require('fs');
      const vm = require('vm');
      const maskCode = fs.readFileSync(D.maskJs, 'utf8');
      const modeCode = fs.readFileSync(D.modeJs, 'utf8');
      function makeDoc(iframes = [], withHead = true) {
        const attrs = new Map();
        const styles = [];
        const docEl = {
          nodeType: 1,
          nodeName: 'HTML',
          setAttribute(k, v) { attrs.set(k, v); },
          getAttribute(k) { return attrs.get(k) || null; },
          hasAttribute(k) { return attrs.has(k); },
          appendChild(el) { if (el.nodeName === 'STYLE') styles.push(el); return el; },
          querySelectorAll() { return []; },
        };
        const head = withHead ? { appendChild(el) { if (el.nodeName === 'STYLE') styles.push(el); return el; } } : null;
        const body = { nodeType: 1, nodeName: 'BODY', appendChild() {}, querySelectorAll() { return []; } };
        const doc = {
          documentElement: docEl,
          head,
          body,
          defaultView: { addEventListener() {}, removeEventListener() {} },
          createElement(tag) {
            return {
              nodeType: 1,
              nodeName: tag.toUpperCase(),
              id: '',
              className: '',
              textContent: '',
              hidden: false,
              attrs: {},
              setAttribute(k, v) { this.attrs[k] = v; },
              getAttribute(k) { return this.attrs[k] || null; },
              hasAttribute(k) { return k in this.attrs; },
              appendChild() {},
              querySelector() { return { textContent: '', href: '', addEventListener() {} }; },
              querySelectorAll() { return []; },
            };
          },
          createTreeWalker() { return { nextNode() { return null; } }; },
          querySelector(sel) {
            if (sel === 'style[data-orrery-demo-frame]') return styles.find(s => 'data-orrery-demo-frame' in s.attrs) || null;
            return null;
          },
          querySelectorAll(sel) { return sel === 'iframe' ? iframes : []; },
          addEventListener() {},
        };
        docEl.ownerDocument = doc;
        return { doc, attrs, styles };
      }
      function makeFrame(childDoc) {
        const props = new Map();
        return {
          contentDocument: childDoc,
          style: {
            setProperty(k, v) { props.set(k, v); },
            removeProperty(k) { props.delete(k); },
            getPropertyValue(k) { return props.get(k) || ''; },
          },
        };
      }
      const nested = makeDoc([], false);
      const child = makeDoc([makeFrame(nested.doc)], true);
      const childFrame = makeFrame(child.doc);
      const parent = makeDoc([childFrame], true);
      const ctx = {
        document: parent.doc,
        location: { search: '?demo=1', href: 'http://127.0.0.1/?demo=1', reload() {}, replace() {} },
        localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
        MutationObserver: class { observe() {} disconnect() {} },
        requestAnimationFrame() { return 1; },
        cancelAnimationFrame() {},
        setTimeout, clearTimeout, URL, URLSearchParams, Promise, console,
        addEventListener() {},
        removeEventListener() {},
      };
      ctx.window = ctx;
      ctx.OrreryDemoBootstrap = { on: true, words: [], identity: D.id };
      vm.createContext(ctx);
      vm.runInContext(maskCode, ctx);
      vm.runInContext(modeCode, ctx);
      ctx.OrreryDemo.ready.then(() => {
        const detach = ctx.OrreryDemo.attachFrame(childFrame);
        const afterAttach = {
          demoAttr: child.attrs.get('data-demo'),
          styleCount: child.styles.length,
          css: child.styles[0]?.textContent || '',
          visibility: childFrame.style.getPropertyValue('visibility'),
        };
        // Re-attaching the same document must not duplicate the injected style.
        ctx.OrreryDemo.attachFrame(childFrame);
        const styleCountAfterReattach = child.styles.length;
        ctx.OrreryDemo.refresh({ on: false, identity: D.id, words: [] });
        const afterOff = {
          childDemo: child.attrs.get('data-demo'),
          nestedDemo: nested.attrs.get('data-demo'),
          childStyles: child.styles.length,
          nestedStyles: nested.styles.length,
        };
        ctx.OrreryDemo.refresh({ on: true, identity: D.id, words: [] });
        const afterOn = {
          childDemo: child.attrs.get('data-demo'),
          nestedDemo: nested.attrs.get('data-demo'),
          childStyles: child.styles.length,
          nestedStyles: nested.styles.length,
        };
        detach();
        console.log(JSON.stringify({ afterAttach, styleCountAfterReattach, afterOff, afterOn }));
      });
    """
    done = subprocess.run(
        [NODE, "-e", f"const D={json.dumps({'maskJs': str(MASK_JS), 'modeJs': str(mode_js), 'id': IDENTITY})};" + script],
        capture_output=True, text=True, check=True,
    )
    result = json.loads(done.stdout)
    assert result["afterAttach"]["demoAttr"] == "on"
    assert result["afterAttach"]["styleCount"] == 1
    assert '.initials' not in result["afterAttach"]["css"]
    assert ".demo-field-mask" in result["afterAttach"]["css"]
    assert result["afterAttach"]["visibility"] == ""
    assert result["styleCountAfterReattach"] == 1
    assert result["afterOff"] == {"childDemo": "off", "nestedDemo": "off", "childStyles": 1, "nestedStyles": 1}
    assert result["afterOn"] == {"childDemo": "on", "nestedDemo": "on", "childStyles": 1, "nestedStyles": 1}
