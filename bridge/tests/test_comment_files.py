"""Regression and integration checks for per-comment file attachments."""
import json
import sys
from pathlib import Path
import subprocess

import pytest

BRIDGE = Path(__file__).resolve().parent.parent
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

from conversation_preview import attachment_trailer  # noqa: E402
from test_conversation_review_regressions import cockpit, stable_roster  # noqa: E402
from test_conversation_pdf_edit import pdf_edit  # noqa: E402


def _node(script: str, *args: str):
    done = subprocess.run(
        ["node", "-e", script, *args],
        cwd=BRIDGE,
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(done.stdout) if done.stdout.strip() else None


def test_shared_component_reused_without_voice_code():
    for name in (
        "conversation_quote_box.js",
        "conversation_pdf_region.js",
        "conversation_image_region.js",
    ):
        src = (BRIDGE / name).read_text(encoding="utf-8")
        assert "OrreryCommentTools.attach(" in src, f"{name} must reuse OrreryCommentTools"
        assert "M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z" not in src
        assert "if(!commentTools)" not in src
        assert "let commentTools=null" not in src
        assert "OrreryVoiceInput" not in src
    tools_src = (BRIDGE / "conversation_comment_tools.js").read_text(encoding="utf-8")
    assert "queueMicrotask" not in tools_src
    assert "bar,clip" not in tools_src
    pdf_src = (BRIDGE / "conversation_pdf_region.js").read_text(encoding="utf-8")
    assert "openPopup(draft.written,true,draft.attachments||[],draft.baseline||[])" in pdf_src
    css = (BRIDGE / "conversation_view.css").read_text(encoding="utf-8")
    assert ".conversation-pdf-region-editor > .conversation-pdf-region-read" not in css


def test_document_quote_attachment_format_and_exact_trailer_budget():
    script = r"""
    const fs = require('node:fs');
    const vm = require('node:vm');
    const ctx = { window: undefined, globalThis: {}, TextEncoder };
    ctx.globalThis = ctx;
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync('conversation_document_quote.js', 'utf8'), ctx);
    ctx.OrreryConversationDocument = ctx.OrreryDocumentQuote;
    const Q = ctx.OrreryDocumentQuote;

    const bare = {
      agent: 'DemoAgent',
      quotes: [{ agent: 'DemoAgent', path: '/doc/notes.md', heading: 'Intro', text: 'First line' }],
    };
    const bareOut = Q.formatQuote(bare, 'Check this');

    const ref1 = './.orrery-input-images/' + 'a'.repeat(32) + '.png';
    const ref2 = './.orrery-input-files/' + 'b'.repeat(32) + '.pdf';
    const multi = {
      agent: 'DemoAgent',
      quotes: [
        {
          agent: 'DemoAgent', path: '/doc/notes.md', heading: 'Sec 1', text: 'Alpha', comment: 'Compare',
          attachments: [{ name: 'a|b"c.png', ref: ref1 }, { name: 'spec.pdf', ref: ref2 }],
        },
        { agent: 'DemoAgent', path: '/doc/notes.md', heading: 'Sec 2', text: 'Beta', comment: 'No files' },
      ],
    };
    const multiInline = Q.formatQuote(multi, '');
    const multiBundle = Q.formatDesktopNoteBundle(multi, 'Reply');

    // Inline fits alone (<= 4096 B), MUST promote to attachment once trailerBytes push it over 4096 B.
    const prefix = 'Document notes: "DemoAgent" | File: "/doc/notes.md" | Note 1: Heading: "B" | Quote: "Q" | Instruction: "';
    const suffix = '" | Attachments: "shot.png (' + ref1 + ')"';
    const padLen = 4096 - new TextEncoder().encode(prefix + suffix).length - 30;
    const nearLimit = {
      agent: 'DemoAgent',
      quotes: [{
        agent: 'DemoAgent', path: '/doc/notes.md', heading: 'B', text: 'Q',
        comment: 'x'.repeat(padLen),
        attachments: [{ name: 'shot.png', ref: ref1 }],
      }],
    };
    const withoutTrailer = Q.formatDesktopNoteBundle(nearLimit, '');
    const trailerBytes = new TextEncoder().encode('\n\n@' + ref1 + ' ').length;
    const withTrailer = Q.formatDesktopNoteBundle(nearLimit, '', { trailerBytes });

    console.log(JSON.stringify({
      bare: bareOut.prefix,
      multiInline: multiInline.prefix,
      multiBundleText: multiBundle.text,
      withoutTrailerInline: withoutTrailer.inline !== null,
      withTrailerInline: withTrailer.inline !== null,
      withTrailerBytes: new TextEncoder().encode(withTrailer.text).length,
      ref1, ref2,
    }));
    """
    out = _node(script)
    assert out["bare"] == 'Reference: DemoAgent · document | File: "/doc/notes.md" | Heading: "Intro" | Quote: "First line" | Reply: '
    assert 'Attachments: "a\\u007cb\\"c.png (' + out["ref1"] + ')", "spec.pdf (' + out["ref2"] + ')"' in out["multiInline"]
    assert out["multiInline"].count("Attachments:") == 1
    assert out["multiBundleText"].count("Attachments:") == 1
    assert out["withoutTrailerInline"] is True
    assert out["withTrailerInline"] is False
    assert out["withTrailerBytes"] > 0


def test_reply_lifecycle_separator_ownership_baseline_revoke():
    script = r"""
    const fs = require('node:fs');
    const vm = require('node:vm');
    class El {
      constructor(tag) {
        this.tagName = tag.toUpperCase();
        this.className = '';
        this.children = [];
        this.style = { setProperty() {} };
        this.dataset = {};
        this.attributes = {};
        this.hidden = false;
        this.isConnected = true;
        this.value = '';
        this.textContent = '';
        this.title = '';
        this.classList = {
          set: new Set(),
          add: (...c) => c.forEach(x => this.classList.set.add(x)),
          remove: (...c) => c.forEach(x => this.classList.set.delete(x)),
          toggle: (c, on) => on ? this.classList.set.add(c) : this.classList.set.delete(c),
        };
      }
      setAttribute(k, v) { this.attributes[k] = String(v); }
      removeAttribute(k) { delete this.attributes[k]; }
      append(...nodes) { this.children.push(...nodes); }
      prepend(...nodes) { this.children.unshift(...nodes); }
      replaceChildren(...nodes) { this.children = nodes.slice(); }
      addEventListener() {}
      removeEventListener() {}
      remove() {}
      cloneNode() { return new El(this.tagName); }
      closest() { return this; }
      contains() { return false; }
      focus() {}
      setSelectionRange() {}
      getBoundingClientRect() { return { height: 24 }; }
    }
    const revoked = [], errors = [];
    const host = new El('div'), input = new El('textarea');
    const ctx = {
      window: undefined, globalThis: {}, TextEncoder,
      document: { createElement: tag => new El(tag), activeElement: null },
      ResizeObserver: class { observe() {} disconnect() {} },
      URL: { revokeObjectURL: url => revoked.push(url), createObjectURL: () => 'blob:new' },
      OrreryIcons: { markup: () => '<svg></svg>' },
      OrreryPromptAttachments: {
        eventFiles: () => [],
        mount: ({ list, onChange }) => {
          let items = [];
          const paint = () => {
            list.hidden = !items.length;
            list.replaceChildren(...items.map(entry => {
              const li = new El('li'), name = new El('span'), del = new El('button');
              del.onclick = () => { items = items.filter(v => v !== entry); paint(); onChange(); };
              li.append(name, new El('span'), del);
              return li;
            }));
          };
          return {
            load(saved) { items = Array.isArray(saved) ? saved.slice() : []; paint(); },
            take() { const picked = items.slice(); items = []; paint(); return picked; },
            get entries() { return items.slice(); },
          };
        },
      },
    };
    ctx.window = ctx;
    ctx.globalThis = ctx;
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync('conversation_document_quote.js', 'utf8'), ctx);
    ctx.OrreryConversationDocument = ctx.OrreryDocumentQuote;
    vm.runInContext(fs.readFileSync('conversation_comment_tools.js', 'utf8'), ctx);
    vm.runInContext(fs.readFileSync('conversation_reply.js', 'utf8'), ctx);

    const targetA = { pane: { meta: {} }, paneId: '%1', session: 'Alpha', socket: {}, tmuxSessionId: '$1', tmuxSessionCreated: 100 };
    const targetB = { pane: { meta: {} }, paneId: '%2', session: 'Beta', socket: {}, tmuxSessionId: '$2', tmuxSessionCreated: 200 };
    const current = { target: targetA };
    const reply = ctx.OrreryConversationReply.mount({
      host, input, getTarget: name => name === 'Alpha' ? targetA : targetB, onError: msg => errors.push(msg),
    });

    // Regression: compose('') with resolved===null MUST keep "\n\nMessage:\n" for multi/commented quotes.
    reply.add({
      kind: 'text', agent: 'Alpha', eventId: 'evt-1', role: 'assistant', ts: '2026-12-26T00:00:00Z',
      text: 'Original answer', comment: 'Add this case.', isCurrent: () => true,
    });
    const plainComposed = reply.compose('');
    reply.clear();

    // Attachment-only quote (empty comment) must NOT be replaced by a single file reference.
    const f1 = { name: 'crop.png', kind: 'image', extension: 'png', preview: 'blob:saved1' };
    reply.add({
      kind: 'text', agent: 'Alpha', eventId: 'evt-1', role: 'assistant', ts: '2026-12-26T00:00:00Z',
      text: 'Original answer', comment: '', attachments: [f1], isCurrent: () => true,
    });
    const replaced = reply.add({
      kind: 'file', agent: 'Alpha', eventId: 'evt-file', role: 'assistant', text: 'other.md', isCurrent: () => true,
    });

    // Empty-body and whitespace-only message quote with resolved map omit trailing empty "Message:\n".
    const ref1 = './.orrery-input-images/' + 'a'.repeat(32) + '.png';
    const emptyBodyComposed = reply.compose('', new Map([[f1, ref1]]));
    const spaceBodyComposed = reply.compose('   \n  ', new Map([[f1, ref1]]));

    // Ownership check MUST reject Beta, @Beta, and [@Alpha, @Beta] while accepting Alpha.
    const rejectTabB = reply.checkNoteAttachments(targetB, []);
    const rejectAtB = reply.checkNoteAttachments(targetB, ['Beta']);
    const rejectMulti = reply.checkNoteAttachments(targetA, ['Alpha', 'Beta']);
    const acceptA = reply.checkNoteAttachments(targetA, []);
    const acceptAtA = reply.checkNoteAttachments(targetA, ['Alpha']);

    // publicNote estimates full 59-char placeholder path.
    reply.clear();
    reply.add({
      kind: 'document', agent: 'Alpha', path: '/doc/a.md', documentToken: 'tok',
      text: 'Line', comment: '', attachments: [{ name: 'a.png', kind: 'image', extension: 'png' }],
      isCurrent: () => true,
    }, () => {}, { append: true });
    const estRef = reply.document.quotes[0].attachments[0].ref;

    // Comment tools preserve baseline across switch-away and do NOT revoke saved preview on X.
    const box = new El('section'), ta = new El('textarea'), cancelBtn = new El('button');
    const saved = [{ name: 'keep.png', kind: 'image', extension: 'png', preview: 'blob:keep' }];
    const added = { name: 'extra.png', kind: 'image', extension: 'png', preview: 'blob:extra' };
    const tools = ctx.OrreryCommentTools.attach({ box, textarea: ta, buttons: [cancelBtn] });
    tools.load(saved, saved);
    box.children[0].children[0].children[2].onclick();
    const revokedAfterX = revoked.slice();
    tools.load([saved[0], added], saved);
    const changedAfterRestore = tools.changed();
    tools.clearNew(true, true);
    const revokedAfterCancel = revoked.slice();

    console.log(JSON.stringify({
      plainComposed, replaced, emptyBodyComposed, spaceBodyComposed,
      rejectTabB, rejectAtB, rejectMulti, acceptA, acceptAtA,
      estRef, revokedAfterX, changedAfterRestore, revokedAfterCancel,
      pdfHasLostAttach: fs.readFileSync('conversation_pdf_region.js', 'utf8').includes("openPopup('',true,lost?.attachments||[],lost?.baseline||[])"),
      pdfAskPlaceAttach: fs.readFileSync('conversation_pdf_region.js', 'utf8').includes('attachments:note.attachments||[]'),
      imgDisposeClears: fs.readFileSync('conversation_image_region.js', 'utf8').includes('commentTools.clearNew();layout.abort()'),
      imgToggleNotifies: fs.readFileSync('conversation_image_region.js', 'utf8').includes('if(!active)resetSelection(true);'),
    }));
    """
    out = _node(script)
    assert out["plainComposed"].endswith("Add this case.\n\nMessage:\n")
    assert out["replaced"] is False
    assert "Message:" not in out["emptyBodyComposed"]
    assert "Message:" not in out["spaceBodyComposed"]
    assert "Alpha" in out["rejectTabB"]
    assert "Alpha" in out["rejectAtB"]
    assert "Alpha" in out["rejectMulti"]
    assert out["acceptA"] == ""
    assert out["acceptAtA"] == ""
    assert out["estRef"] == "./.orrery-input-images/" + "0" * 32 + ".png"
    assert "blob:keep" not in out["revokedAfterX"]
    assert out["changedAfterRestore"] is True
    assert "blob:extra" in out["revokedAfterCancel"]
    assert "blob:keep" not in out["revokedAfterCancel"]
    assert out["pdfHasLostAttach"] is True
    assert out["pdfAskPlaceAttach"] is True
    assert out["imgDisposeClears"] is True
    assert out["imgToggleNotifies"] is True


def test_attachment_trailer_parses_empty_body_message_quote(tmp_path):
    """Empty-body message quote with trailer parses cleanly in conversation_preview.py."""
    import base64, io
    from PIL import Image
    from mobile_image import save_image
    workspace = (tmp_path / "workspace").resolve()
    workspace.mkdir(mode=0o700)
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (20, 120, 220)).save(buf, format="PNG")
    saved = Path(save_image(workspace, base64.b64encode(buf.getvalue()).decode()))
    ref = "./" + saved.relative_to(workspace).as_posix()
    text = (
        "Reference: Alpha · assistant · 2026-12-26T00:00:00Z\n"
        "Recorded message: evt-1\n"
        "> Original answer\n\n"
        "Comment on quote 1:\n"
        f'Attachments: "crop.png ({ref})"\n\n'
        f"{ref}"
    )
    body, files = attachment_trailer(text, workspace)
    assert len(files) == 1
    assert not body.endswith(ref) and "Message:" not in body
    assert f'Attachments: "crop.png ({ref})"' in body


def test_cross_agent_conversation_quote_attachment_never_uploads_to_other_agent(cockpit):
    """A conversation quote attachment must not upload to another agent via tab switch, mention, or direct send."""
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=2)
    js("conversationView.close()")
    js("""(() => {
      rosterAnnotationEpoch++;
      const a={name:'ReviewFixture',program:'codex',provider:'p1',running:true,act_state:'wait',history_binding:'bound',transcript_path:'/fixture/a.jsonl'};
      const b={name:'AgentB',program:'codex',provider:'p2',running:true,act_state:'wait',history_binding:'bound',transcript_path:'/fixture/b.jsonl'};
      liveRosterAgents=[a,b];currentAgents=[a,b];
      createPane('AgentB',{paneId:'%902',windowId:'@902',width:80,height:20,alternateOn:true,mouseTracking:false});
      sessionGroups.get('ReviewFixture').incarnation='a'.repeat(32);
      sessionGroups.get('AgentB').incarnation='b'.repeat(32);
      window.uploads=[];window.packets=[];
      window.fetch=(input,options)=>{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.pathname==='/telemetry/prompt-attachment'){
          const body=JSON.parse(options.body);
          uploads.push({session:body.session,label:body.label});
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+'d'.repeat(32)+'.png'}));
        }
        if(url.pathname.startsWith('/telemetry/agents'))return Promise.resolve(Response.json({agents:currentAgents.map(x=>({...x}))}));
        return Promise.resolve(Response.json({ok:true}));
      };
      requestComposerInput=async(target,message)=>{packets.push({session:target.session,data:message.data,type:message.type});return {status:'accepted'};};
      setActive('%901');
      renderRoster();
    })()""")
    res = js("""(async () => {
      const file=new File([new Uint8Array([1,2,3,4])],'secret-a.png',{type:'image/png'});
      const entry={file,name:'secret-a.png',kind:'image',extension:'png',preview:null};
      readerReply.add({kind:'text',agent:'ReviewFixture',eventId:'evt-a1',role:'assistant',ts:'2026-12-26T00:00:00Z',
        text:'A answer',comment:'Check A file',attachments:[entry],isCurrent:()=>true});
      // Switch to tab B and try plain send (no @).
      setActive('%902');
      promptInput.value='Hello B';
      await sendPrompt({fromSendButton:true});
      const afterTabB={uploads:uploads.length,packets:packets.length,kept:readerReply.hasNoteAttachments};

      // Try @AgentB explicitly while on tab B.
      promptRecipients.set(['AgentB']);
      await sendPrompt({fromSendButton:true});
      const afterAtB={uploads:uploads.length,packets:packets.length,kept:readerReply.hasNoteAttachments};

      // Try direct sendPreparedPrompt targeting AgentB.
      const rB=namedComposerTarget('AgentB');
      await sendPreparedPrompt([{name:'AgentB',target:rB,vocabulary:composerVocabulary('AgentB'),draft:'Direct B',singlePane:true}],
        'Direct B',v=>readerReply.compose(v),()=>true,[],true,null,null,{quiet:true,manageDraft:false});
      const afterDirectB={uploads:uploads.length,packets:packets.length,kept:readerReply.hasNoteAttachments};

      // Return to ReviewFixture and verify it sends cleanly to A only.
      promptRecipients.set([]);
      setActive('%901');
      promptInput.value='';
      await sendPrompt({fromSendButton:true});
      return {afterTabB,afterAtB,afterDirectB,uploads,packets};
    })()""")
    assert res["afterTabB"] == {"uploads": 0, "packets": 0, "kept": True}
    assert res["afterAtB"] == {"uploads": 0, "packets": 0, "kept": True}
    assert res["afterDirectB"] == {"uploads": 0, "packets": 0, "kept": True}
    assert res["uploads"] == [{"session": "ReviewFixture", "label": "secret-a.png"}]
    assert len(res["packets"]) == 1 and res["packets"][0]["session"] == "ReviewFixture"
    ref = "./.orrery-input-images/" + "d" * 32 + ".png"
    assert f'Attachments: "secret-a.png ({ref})"' in res["packets"][0]["data"]
    assert res["packets"][0]["data"].endswith(f"\n\n{ref}")


@pytest.mark.parametrize("program", ["claude", "codex", "antigravity", "dsh", "hermes"])
def test_real_cockpit_send_for_five_providers_and_no_voice_or_sticker_leak(cockpit, program):
    """Run real sendPreparedPrompt for all five providers and verify voice, sticker, and multi-recipient isolation."""
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=2)
    js("conversationView.close()")
    js(f"""(() => {{
      rosterAnnotationEpoch++;
      const a={{name:'ReviewFixture',program:{json.dumps(program)},provider:'p1',running:true,act_state:'wait',history_binding:'bound',transcript_path:'/fixture/a.jsonl'}};
      const b={{name:'AgentB',program:'codex',provider:'p2',running:true,act_state:'wait',history_binding:'bound',transcript_path:'/fixture/b.jsonl'}};
      liveRosterAgents=[a,b];currentAgents=[a,b];
      createPane('AgentB',{{paneId:'%902',windowId:'@902',width:80,height:20,alternateOn:true,mouseTracking:false}});
      sessionGroups.get('ReviewFixture').incarnation='a'.repeat(32);
      sessionGroups.get('AgentB').incarnation='b'.repeat(32);
      window.uploads=[];window.packets=[];
      window.fetch=(input,options)=>{{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.pathname==='/telemetry/prompt-attachment'){{
          const body=JSON.parse(options.body);
          uploads.push({{session:body.session,label:body.label}});
          return Promise.resolve(Response.json({{ok:true,path:'./.orrery-input-images/'+'c'.repeat(32)+'.png'}}));
        }}
        if(url.pathname.startsWith('/telemetry/agents'))return Promise.resolve(Response.json({{agents:currentAgents.map(x=>({{...x}}))}}));
        return Promise.resolve(Response.json({{ok:true}}));
      }};
      requestComposerInput=async(target,message)=>{{packets.push({{session:target.session,data:message.data,type:message.type}});return {{status:'accepted'}};}};
      setActive('%901');
      renderRoster();
    }})()""")
    # Plain quote WITHOUT attachments still sends to multiple recipients.
    plain_multi = js("""(async () => {
      readerReply.add({kind:'text',agent:'ReviewFixture',eventId:'evt-p',role:'assistant',ts:'2026-12-26T00:00:00Z',
        text:'Shared quote',comment:'',isCurrent:()=>true});
      const rA=namedComposerTarget('ReviewFixture'),rB=namedComposerTarget('AgentB');
      await sendPreparedPrompt([
        {name:'ReviewFixture',target:rA,vocabulary:composerVocabulary('ReviewFixture'),draft:'Check',singlePane:false},
        {name:'AgentB',target:rB,vocabulary:composerVocabulary('AgentB'),draft:'Check',singlePane:false},
      ],'Check',v=>readerReply.compose(v),()=>true,[],true,null,null,{quiet:true,manageDraft:false});
      const sent=packets.splice(0);
      readerReply.clear();
      return sent;
    })()""")
    assert len(plain_multi) == 2 and all("> Shared quote" in p["data"] for p in plain_multi)

    # Stage document note WITH attachment on ReviewFixture.
    js("""(() => {
      const file=new File([new Uint8Array([1,2,3,4])],'pic.png',{type:'image/png'});
      const entry={file,name:'pic.png',kind:'image',extension:'png',preview:null};
      readerReply.add({kind:'document',agent:'ReviewFixture',path:'/fixture/doc.md',documentToken:'/fixture/doc.md',
        text:'Quoted line',comment:'Fix this',attachments:[entry],isCurrent:()=>true},()=>{},{append:true});
    })()""")
    res = js("""(async () => {
      const rA=namedComposerTarget('ReviewFixture'),rB=namedComposerTarget('AgentB');
      await sendPreparedPrompt([{name:'AgentB',target:rB,vocabulary:composerVocabulary('AgentB'),draft:'Hello B',singlePane:true}],
        'Hello B',v=>v,()=>true,[],false,null,null,{voice:true,manageDraft:false,quiet:true});
      await sendPreparedPrompt([{name:'AgentB',target:rB,vocabulary:composerVocabulary('AgentB'),draft:'[Sticker] OK',singlePane:true}],
        '[Sticker] OK',v=>v,()=>true,[],false,null,null,{sticker:true,manageDraft:false,quiet:true});
      const leakUploads=uploads.length;
      const bPackets=packets.splice(0);
      const draftKeptAfterVoice=readerReply.hasNoteAttachments;

      await sendPreparedPrompt([
        {name:'ReviewFixture',target:rA,vocabulary:composerVocabulary('ReviewFixture'),draft:'Try',singlePane:false},
        {name:'AgentB',target:rB,vocabulary:composerVocabulary('AgentB'),draft:'Try',singlePane:false},
      ],'Try',v=>v,()=>true,[],true,readerReply.document,null,{quiet:true,manageDraft:false});
      const multiPackets=packets.splice(0);
      const multiUploads=uploads.length;
      const draftKeptAfterMulti=readerReply.hasNoteAttachments;

      await sendPrompt({fromSendButton:true});
      return {leakUploads,bPackets,draftKeptAfterVoice,multiPackets,multiUploads,draftKeptAfterMulti,
        allUploads:uploads,aPackets:packets.slice()};
    })()""")
    assert res["leakUploads"] == 0
    assert [p["data"] for p in res["bPackets"]] == ["Hello B", "[Sticker] OK"]
    assert res["draftKeptAfterVoice"] is True
    assert res["multiPackets"] == [] and res["multiUploads"] == 0 and res["draftKeptAfterMulti"] is True
    assert res["allUploads"] == [{"session": "ReviewFixture", "label": "pic.png"}]
    assert len(res["aPackets"]) == 1
    body = res["aPackets"][0]["data"]
    ref = "./.orrery-input-images/" + "c" * 32 + ".png"
    assert f'Attachments: "pic.png ({ref})"' in body
    if program == "claude":
        assert body.endswith(f"\n\n@{ref} ")
    else:
        assert body.endswith(f"\n\n{ref}")


def _attach_file_in_comment_box(js, wait, name="only.png"):
    js(f"""(() => {{
      const box = document.querySelector('.conversation-pdf-region-editor:not([hidden])');
      const input = box.querySelector('input[type="file"]');
      const dt = new DataTransfer();
      dt.items.add(new File([new Uint8Array([137,80,78,71,13,10,26,10])], {json.dumps(name)}, {{type:'image/png'}}));
      input.files = dt.files;
      input.dispatchEvent(new Event('change', {{bubbles:true}}));
    }})()""")
    wait("document.querySelectorAll('.conversation-pdf-region-editor:not([hidden]) .prompt-attachment').length>=1")


def test_attachment_only_conversation_quote_sends_from_real_ui(cockpit):
    """Select conversation text, attach only a file, click Send, and verify delivery."""
    from test_conversation_inline_images import message, prepare
    from selecting import PRESS, RELEASE
    js, wait, client = prepare(cockpit, [message("one", "Select this sentence for attachment only.")])
    js("""(() => {
      window.__sent=[];window.__uploads=[];
      const prior=window.fetch;
      window.fetch=(input,options)=>{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.pathname==='/telemetry/prompt-attachment'){
          window.__uploads.push(JSON.parse(options.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+'e'.repeat(32)+'.png'}));
        }
        return prior(input,options);
      };
      requestComposerInput=async(t,m)=>{window.__sent.push(m.data);return {status:'accepted'};};
      const el=document.querySelector('[data-event-id="one"] .conversation-text');
      const r=document.createRange();r.selectNodeContents(el);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })()""")
    js(PRESS + RELEASE)
    wait("Boolean(document.querySelector('.conversation-pdf-region-editor:not([hidden])'))")
    _attach_file_in_comment_box(js, wait, "conv-only.png")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.conversation-reply-chip').length===1")
    wait("!promptSendBtn.disabled")
    js.press()
    wait("!promptBusy && window.__sent.length===1")
    ref = "./.orrery-input-images/" + "e" * 32 + ".png"
    assert js("window.__uploads.length") == 1
    assert f'Attachments: "conv-only.png ({ref})"' in js("window.__sent[0]")
    assert js("window.__sent[0]").endswith(f"\n\n{ref}")


def test_attachment_only_markdown_note_sends_from_real_ui(pdf_edit):
    """Select Markdown passage, attach only a file, click Send, and verify delivery."""
    from selecting import PRESS, RELEASE
    from test_markdown_around import opened
    js, wait, client, drag, at = pdf_edit
    opened(js, wait)
    js("""(() => {
      const doc=document.querySelector('.conversation-preview-markdown'),walk=document.createTreeWalker(doc,4);
      const node=walk.nextNode();
      const r=document.createRange();r.selectNodeContents(node);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })()""")
    js(PRESS + RELEASE)
    wait("Boolean(document.querySelector('.conversation-pdf-region-editor:not([hidden])'))")
    _attach_file_in_comment_box(js, wait, "md-only.png")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-number').length===1")
    wait("!promptSendBtn.disabled")
    js.press()
    wait("!promptBusy && edit.sends===1")
    body = js("packets.filter(p=>p.type==='submit-prompt').at(-1).data")
    assert 'Attachments: "md-only.png (' in body
    assert js("edit.uploads.length") == 1


def test_attachment_only_pdf_note_sends_from_real_ui(pdf_edit):
    """Select PDF area, attach only a file, click Send, and verify delivery."""
    from test_conversation_pdf_edit import EDITOR, NOTES
    js, wait, client, drag, at = pdf_edit
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    _attach_file_in_comment_box(js, wait, "pdf-only.png")
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    wait(f"{NOTES}===1")
    wait("!promptSendBtn.disabled")
    js.press()
    wait("!promptBusy && edit.sends===1")
    body = js("packets.filter(p=>p.type==='submit-prompt').at(-1).data")
    assert 'Attachments: "pdf-only.png (' in body
    assert js("edit.uploads.length") == 1


def test_attachment_only_image_note_sends_from_real_ui(cockpit):
    """Draw image region, attach only a file, click Send, and verify delivery."""
    from test_conversation_image_region_browser import _img_payload, _setup_image_reader, _drag
    js, wait, client = _setup_image_reader(cockpit, _img_payload(200, 120))
    # Keep the session identity captured when the image was opened.
    js("currentAgents=[{...currentAgents[0],running:true,act_state:'wait'}];liveRosterAgents=currentAgents.slice();window.__sent=[];window.__toasts=[];const _ot=showToast;showToast=(m,e)=>{window.__toasts.push(m);return _ot(m,e);};requestComposerInput=async(t,m)=>{window.__sent.push(m.data);return {status:'accepted'};};")
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    r = js("(()=>{const b=document.querySelector('.conversation-preview-image').getBoundingClientRect();return {l:b.left,t:b.top,w:b.width,h:b.height};})()")
    _drag(client, r["l"] + r["w"] * 0.2, r["t"] + r["h"] * 0.2, r["l"] + r["w"] * 0.5, r["t"] + r["h"] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    _attach_file_in_comment_box(js, wait, "img-only.png")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-number').length===1")
    wait("!promptSendBtn.disabled")
    js.press()
    wait("!promptBusy && (window.__sent.length===1 || window.__toasts.length>0)")
    assert js("window.__sent.length") == 1, f"toasts={js('window.__toasts')} uploads={js('window.__img.uploads')}"
    assert 'Attachments: "img-only.png (' in js("window.__sent[0]")
    assert len(js("window.__img.uploads")) == 2  # 1 crop + 1 comment attachment


def test_approval_question_refuses_staged_comment_attachment(cockpit):
    """Answering an approval question must not silently discard staged comment attachments."""
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js("conversationView.close()")
    res = js("""(async () => {
      let answered=0;
      const target=captureComposerTarget();
      readerApproval={question:()=>true,asked:()=>null,waiting:()=>new Set(),answerDraft:async()=>{answered++;return 'accepted';}};
      const entry={file:new File([new Uint8Array([1,2,3])],'keep.png',{type:'image/png'}),name:'keep.png',kind:'image',extension:'png',preview:null};
      readerReply.add({kind:'text',agent:'ReviewFixture',eventId:'evt-q',role:'assistant',ts:'2026-12-26T00:00:00Z',
        text:'Question?',comment:'With file',attachments:[entry],isCurrent:()=>true});
      const out=await sendPreparedPrompt([{name:'ReviewFixture',target,vocabulary:composerVocabulary('ReviewFixture'),draft:'Yes',singlePane:true}],
        'Yes',v=>readerReply.compose(v),()=>true,[],true,null,null,{quiet:true,manageDraft:false});
      return {answered,status:out[0]?.status,problem:out[0]?.problem,kept:readerReply.hasNoteAttachments};
    })()""")
    assert res["answered"] == 0
    assert res["kept"] is True
    assert res["status"] == "refused"
    assert "attachment" in res["problem"].lower()
