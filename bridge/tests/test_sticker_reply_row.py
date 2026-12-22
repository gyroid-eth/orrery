"""Sticker replies render as compact one-line rows with full expansion and parity."""
import json

import pytest

from test_conversation_review_regressions import cockpit, open_agents_fixture


def _event(event_id, text, *, role="user", ts="2026-12-01T05:00:00Z", **extra):
    return dict(id=event_id, role=role, kind="text", text=text, ts=ts, **extra)


def _open_events(cockpit, events, program="codex"):
    js, wait = open_agents_fixture(cockpit, {"Example": program})
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
      mode:'cursor',after:'end',events:""" + json.dumps(events) + """});
      openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    wait("document.querySelectorAll('.conversation-event').length>=" + str(len(events)))
    return js, wait


@pytest.mark.parametrize("program", ["claude", "codex", "antigravity", "dsh", "hermes"])
def test_sticker_row_renders_consistently_across_providers(cockpit, program):
    events = [
        _event("s1", "[Sticker] Deploy staging now?\n\nYes, proceed"),
    ]
    js, _ = _open_events(cockpit, events, program=program)
    info = js("""(()=>{
      const row=document.querySelector('[data-event-id="s1"]');
      const btn=row.querySelector('.conversation-sticker-toggle');
      const q=row.querySelector('.conversation-sticker-question');
      const a=row.querySelector('.conversation-sticker-answer');
      const detail=row.querySelector('.conversation-sticker-detail');
      return {
        isSticker:row.classList.contains('conversation-sticker-reply'),
        open:row.dataset.open,
        expanded:btn.getAttribute('aria-expanded'),
        label:btn.getAttribute('aria-label'),
        title:btn.title,
        hasIcon:Boolean(row.querySelector('.conversation-sticker-icon svg')),
        qText:q.textContent,
        aText:a.textContent,
        detailHidden:detail.hidden,
        hasLiteral:row.textContent.includes('[Sticker]'),
        weight:getComputedStyle(a).fontWeight,
      };
    })()""")
    assert info["isSticker"] is True
    assert info["open"] == "false"
    assert info["expanded"] == "false"
    assert info["detailHidden"] is True
    assert info["hasIcon"] is True
    assert info["hasLiteral"] is False
    assert info["qText"] == "Deploy staging now?"
    assert info["aText"] == "Yes, proceed"
    assert info["title"] == "Deploy staging now?\n\nYes, proceed"
    assert info["label"] == "Sticker reply. Deploy staging now? Answer: Yes, proceed"
    assert int(info["weight"]) >= 600


def test_sticker_row_keyboard_toggle_and_consecutive_shared_borders(cockpit):
    _, _, client, _, _ = cockpit
    events = [
        _event("c1", "[Sticker] Ship feature flag?\n\nOn"),
        _event("c2", "[Sticker] Run smoke suite?\n\nAfter merge"),
        _event("c3", "[Sticker] Which branch should be targeted for release?\n\nrelease-12"),
    ]
    js, wait = _open_events(cockpit, events)
    borders = js("""(()=>{
      return ['c1','c2','c3'].map(id=>{
        const row=document.querySelector('[data-event-id="'+id+'"]');
        const cs=getComputedStyle(row);
        return {top:cs.borderTopWidth,bottom:cs.borderBottomWidth,mb:cs.marginBottom};
      });
    })()""")
    assert borders[0] == {"top": "1px", "bottom": "0px", "mb": "0px"}
    assert borders[1] == {"top": "1px", "bottom": "0px", "mb": "0px"}
    assert borders[2]["top"] == "1px"
    assert borders[2]["bottom"] == "1px"

    btn_sel = '[data-event-id="c3"] .conversation-sticker-toggle'
    js("document.querySelector(" + json.dumps(btn_sel) + ").focus({preventScroll:true})")
    client.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r")
    client.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
    wait("document.querySelector(" + json.dumps(btn_sel) + ").getAttribute('aria-expanded')==='true'")
    assert js("document.querySelector('[data-event-id=\"c3\"] .conversation-sticker-detail').hidden") is False
    assert js("getComputedStyle(document.querySelector('[data-event-id=\"c3\"] .conversation-sticker-answer')).display") == "none"

    client.call("Input.dispatchKeyEvent", type="keyDown", key=" ", code="Space", windowsVirtualKeyCode=32, text=" ")
    client.call("Input.dispatchKeyEvent", type="keyUp", key=" ", code="Space", windowsVirtualKeyCode=32)
    wait("document.querySelector(" + json.dumps(btn_sel) + ").getAttribute('aria-expanded')==='false'")
    assert js("document.querySelector('[data-event-id=\"c3\"] .conversation-sticker-detail').hidden") is True


def test_long_multiline_code_and_image_sticker_replies_start_open(cockpit):
    long_answer = "Keep the existing endpoint and migrate callers after the freeze window ends."
    long_ja = "既存の API を維持し、次回リリース後に呼び出し側を段階的に移行します。"
    multiline = "Option A.\nThen check the logs."
    code_answer = "Run this:\n```sh\npython3 -m unittest\n```"
    image_ref = {"kind": "image", "id": "a" * 32, "label": "screen.png", "input_image": True}
    events = [
        _event("long-en", f"[Sticker] Migration plan?\n\n{long_answer}"),
        _event("long-ja", f"[Sticker] 移行方針は？\n\n{long_ja}"),
        _event("multi", f"[Sticker] Next step?\n\n{multiline}"),
        _event("code", f"[Sticker] Command?\n\n{code_answer}"),
        _event("img", "[Sticker] Check layout?\n\nLooks sharp\n[image attachment]",
               input_images=True, input_image_count=1, input_image_marker="suffix",
               references=[image_ref]),
        _event("att-only", "[Sticker] Upload screenshot?\n\n./.orrery-input-files/note.pdf",
               input_display_text="[Sticker] Upload screenshot?\n\n"),
    ]
    js, _ = _open_events(cockpit, events)
    for event_id in ["long-en", "long-ja", "multi", "code", "img", "att-only"]:
        state = js(f"""(()=>{{
          const row=document.querySelector('[data-event-id="{event_id}"]');
          const btn=row.querySelector('.conversation-sticker-toggle');
          const detail=row.querySelector('.conversation-sticker-detail');
          const text=detail.querySelector('.conversation-text');
          return {{
            sticker:row.classList.contains('conversation-sticker-reply'),
            open:row.dataset.open,
            expanded:btn.getAttribute('aria-expanded'),
            hidden:detail.hidden,
            text:text.textContent,
            hasCode:text.classList.contains('conversation-sticker-code'),
            hasInlineImages:Boolean(detail.querySelector('.conversation-input-images')),
            summary:row.querySelector('.conversation-sticker-answer').textContent,
          }};
        }})()""")
        assert state["sticker"] is True, event_id
        assert state["open"] == "true", event_id
        assert state["expanded"] == "true", event_id
        assert state["hidden"] is False, event_id
        if event_id == "code":
            assert state["hasCode"] is True
        if event_id == "img":
            assert state["hasInlineImages"] is True
            assert state["text"].startswith("Looks sharp")
            assert js("document.querySelector('[data-event-id=\"img\"] [data-input-image-marker]').textContent.trim()") == "[image attachment]"
        if event_id == "att-only":
            assert state["text"] == ""
            assert state["summary"] == "Attachment"


def test_malformed_and_manual_sticker_messages_stay_unchanged(cockpit):
    events = [
        _event("bare", "[Sticker]"),
        _event("manual", "[Sticker] just a note without separator"),
        _event("q-newline", "[Sticker] Line 1\nLine 2\n\nAnswer"),
        _event("empty-q", "[Sticker] \n\nAnswer"),
        _event("empty-a", "[Sticker] Question?\n\n   "),
        _event("truncated", "[Sticker] Question?\n\nAnswer", truncated=True),
        _event("assistant", "[Sticker] Question?\n\nAnswer", role="assistant"),
    ]
    js, _ = _open_events(cockpit, events)
    assert js("document.querySelectorAll('.conversation-sticker-reply').length") == 0
    for ev in events:
        assert "[Sticker]" in js(f"document.querySelector('[data-event-id=\"{ev['id']}\"] .conversation-text').textContent")


def test_provisional_submission_matches_recorded_sticker_row(cockpit):
    js, wait = _open_events(cockpit, [
        _event("prior", "[Sticker] Earlier question?\n\nDone"),
    ])
    wire = "[Sticker] Approve rollout?\n\nOption B"
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
      name:'Example',attemptId:'att-1',text:""" + json.dumps(wire) + """,
      displayText:""" + json.dumps(wire) + """,startedAt:Date.now(),attachments:[]}}))""")
    wait("Boolean(document.querySelector('.conversation-submission.conversation-sticker-reply'))")
    pending = js("""(()=>{
      const row=document.querySelector('.conversation-submission');
      const btn=row.querySelector('.conversation-sticker-toggle');
      const prev=document.querySelector('[data-event-id="prior"]');
      return {
        open:row.dataset.open,
        expanded:btn.getAttribute('aria-expanded'),
        q:row.querySelector('.conversation-sticker-question').textContent,
        a:row.querySelector('.conversation-sticker-answer').textContent,
        title:btn.title,
        label:btn.getAttribute('aria-label'),
        hasLiteral:row.textContent.includes('[Sticker]'),
        borderTop:getComputedStyle(row).borderTopWidth,
        prevBottomMargin:getComputedStyle(prev).marginBottom,
        toggleHeight:Math.round(btn.getBoundingClientRect().height),
      };
    })()""")
    assert pending["open"] == "false"
    assert pending["expanded"] == "false"
    assert pending["q"] == "Approve rollout?"
    assert pending["a"] == "Option B"
    assert pending["hasLiteral"] is False
    assert pending["borderTop"] == "0px"
    assert pending["prevBottomMargin"] == "0px"

    js("""document.dispatchEvent(new CustomEvent('oc:prompt-submitted',{detail:{
      name:'Example',attemptId:'att-1',id:'sub-1',text:""" + json.dumps(wire) + """,
      displayText:""" + json.dumps(wire) + """,submittedAt:Date.now()}}))""")
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
      mode:'cursor',after:'end2',events:[
        """ + json.dumps(_event("prior", "[Sticker] Earlier question?\n\nDone")) + """,
        {...""" + json.dumps(_event("rec-1", wire)) + """,ts:new Date().toISOString()}
      ]});conversationView.refresh()""")
    wait("Boolean(document.querySelector('[data-event-id=\"rec-1\"]')) && !document.querySelector('.conversation-submission')")
    recorded = js("""(()=>{
      const row=document.querySelector('[data-event-id="rec-1"]');
      const btn=row.querySelector('.conversation-sticker-toggle');
      return {
        open:row.dataset.open,
        expanded:btn.getAttribute('aria-expanded'),
        q:row.querySelector('.conversation-sticker-question').textContent,
        a:row.querySelector('.conversation-sticker-answer').textContent,
        title:btn.title,
        label:btn.getAttribute('aria-label'),
        toggleHeight:Math.round(btn.getBoundingClientRect().height),
      };
    })()""")
    for key in ("open", "expanded", "q", "a", "title", "label", "toggleHeight"):
        assert pending[key] == recorded[key], key


def test_provisional_attachment_only_sticker_submission_starts_open(cockpit):
    js, wait = _open_events(cockpit, [])
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
      name:'Example',attemptId:'att-file',
      text:'[Sticker] Share the report?\\n\\n./.orrery-input-files/report.pdf',
      displayText:'[Sticker] Share the report?\\n\\n',
      startedAt:Date.now(),
      attachments:[{path:'/workspace/demo/report.pdf',name:'report.pdf',kind:'file'}]}}))""")
    wait("Boolean(document.querySelector('.conversation-submission.conversation-sticker-reply'))")
    state = js("""(()=>{
      const row=document.querySelector('.conversation-submission');
      const detail=row.querySelector('.conversation-sticker-detail');
      return {
        open:row.dataset.open,
        expanded:row.querySelector('.conversation-sticker-toggle').getAttribute('aria-expanded'),
        hidden:detail.hidden,
        summary:row.querySelector('.conversation-sticker-answer').textContent,
        fileChip:detail.querySelector('.conversation-file')?.textContent||'',
      };
    })()""")
    assert state == {
        "open": "true",
        "expanded": "true",
        "hidden": False,
        "summary": "Attachment",
        "fileChip": "▤ report.pdf",
    }


def test_light_theme_keeps_borderless_table_style(cockpit):
    js, _ = _open_events(cockpit, [
        _event("l1", "[Sticker] Keep warm paper surface?\n\nYes"),
    ])
    js("OrreryColorTheme.setPreference('light')")
    styles = js("""(()=>{
      const row=document.querySelector('[data-event-id="l1"]');
      const cs=getComputedStyle(row);
      return {
        bg:cs.backgroundColor,
        right:cs.borderRightWidth,
        left:cs.borderLeftWidth,
        top:cs.borderTopWidth,
        bottom:cs.borderBottomWidth,
      };
    })()""")
    assert styles == {
        "bg": "rgba(0, 0, 0, 0)",
        "right": "0px",
        "left": "0px",
        "top": "1px",
        "bottom": "1px",
    }
