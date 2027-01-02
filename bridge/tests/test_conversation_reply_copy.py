"""Whole-reply Copy: the recorded Markdown of one reply, from one plain button per row."""
import json

import pytest

from test_conversation_review_regressions import cockpit, open_agents_fixture  # noqa: F401  (fixture)
from test_reader_live_text import FINAL, MORE, SEED, commit, frame, live_text, open_fixture, write_frame

REPLY = ("## Result\n\n- **one** `code`\n- [link](https://example.com)\n\n```python\nprint('x')\n```\n\n"
         "| a | b |\n|---|---|\n| 1 | 2 |\n\nLast line  \n")
STICKER = "[Sticker] Go on?\n\nYes"
QUOTE = "Reference: Example · assistant\nRecorded message: last\n> " + "Quoted words " * 20 + "\n\nNext request"


def event(key, text, role="assistant", kind="text", **extra):
    return dict(id=key, kind=kind, role=role, ts="2026-01-01T10:42:00Z", text=text, **extra)


def open_reader(cockpit, events):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    page = dict(ok=True, provider="codex", mode="cursor", before="f:0", after="f:9", has_older=False,
                has_newer=False, events=events)
    js("window.copyPage=" + json.dumps(page))
    js("""window.copied=[];window.copyFails=false;
        Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{
          if(copyFails)throw new Error('denied');copied.push(text);}}});
        OrreryConversationSource.Source.prototype.read=async(_name,opt={})=>
          opt.after?{...copyPage,events:[],unchanged:true}:copyPage;
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open();
        window.row=id=>document.querySelector(`.conversation-event[data-event-id="${id}"]`);
        window.key=id=>row(id).querySelector('.conversation-reply-copy button')""")
    wait(f"!!row({json.dumps(events[-1]['id'])})")
    return js, wait


def test_read_reply(cockpit):
    story = '夜の森で。' * 2000
    js, wait = open_reader(cockpit, [event('user','Ask',role='user'),event('reply',REPLY+story)])
    js("""window.spoken=[];
      window.OrreryPdfSpeech={...OrreryPdfSpeech,watch:async(_,signal)=>signal?new Promise(()=>{}):{},
        read:async({viewer,signal})=>{
          window.readSignal=signal;
          for(let i=1;i<=viewer.pageCount();i++)spoken.push(viewer.body(i).text);
          return new Promise(done=>signal.addEventListener('abort',()=>done({status:'stopped'})));
        }};
      window.speak=row('reply').querySelector('.read-reply');speak.click()""")
    wait("spoken.length>0")
    words=js("spoken.join('')")
    assert words.endswith(story) and "print('x')" not in words and 'https:' not in words
    assert js("speak.title==='Stop reading' && !row('user').querySelector('.read-reply')")
    js("speak.click()")
    assert js("readSignal.aborted && speak.title==='Read reply'")
    js("speak.click()")
    wait("!readSignal.aborted")
    js("row('reply').scrollIntoView({block:'start'})")
    assert js("!readSignal.aborted")
    js("conversationView.close()")
    assert js("readSignal.aborted")


def test_copy_gives_the_recorded_markdown_and_says_so(cockpit):  # noqa: F811
    js, wait = open_reader(cockpit, [
        event("first", "Please check"), event("mine", "My words", role="user"), event("tool", "Read", kind="tool"),
        event("mail", "Card", kind="mail", mail=[dict(direction="received", sender="Example", subject="Card",
                                                      coverage="complete", body="Mail body")]),
        event("long", "Shortened", truncated=True), event("update", "Still checking", variant="update"),
        event("reply", REPLY), event("other", "Another reply")])
    # Only the agent's own complete replies have the button; a progress update beside one does not.
    assert js("[...document.querySelectorAll('.conversation-reply-copy')].map(x=>x.parentElement.dataset.eventId)") == [
        "first", "reply", "other"]
    assert js("[key('reply').type,key('reply').getAttribute('aria-label')]") == ["button", "Copy reply"]
    # A keyboard reaches it, and the face is the code Copy's.
    js("key('reply').focus()")
    assert js("document.activeElement===key('reply')") is True
    assert js("getComputedStyle(row('reply').querySelector('.conversation-reply-copy')).opacity") == "1"
    assert js("!!row('reply').querySelector('.conversation-reply-copy .conversation-code-copy-face')") is True
    js("key('reply').click()")
    wait("row('reply').querySelector('.conversation-reply-copy [role=status]').textContent==='Copied'")
    assert js("copied") == [REPLY]
    wait("key('reply').textContent==='Copy'")
    # A mouse press takes no focus, so the button goes when the pointer leaves.
    assert js("key('other').dispatchEvent(new MouseEvent('mousedown',{bubbles:true,cancelable:true}))") is False
    js("copyFails=true;key('other').focus();key('other').click()")
    wait("row('other').querySelector('.conversation-reply-copy [role=status]').textContent==='Copy unavailable'")
    assert js("copied") == [REPLY]


def test_a_reply_being_written_has_no_copy(cockpit):  # noqa: F811
    js, wait, *_ = cockpit
    open_fixture(cockpit, "codex", "openai", "cursor", count=1)
    write_frame(js, frame("codex", SEED), snapshot=True)
    write_frame(js, frame("codex", MORE))
    assert live_text(js) == MORE
    assert js("document.querySelectorAll('.conversation-reply-copy').length") == 0
    commit(js, FINAL)
    wait("document.querySelectorAll('[data-event-id=confirmed]>.conversation-reply-copy').length===1")


def test_rows_keep_their_height_and_stay_plain_until_pointed_at(cockpit):  # noqa: F811
    js, _ = open_reader(cockpit, [event(str(i), f"Message {i}\n" + "line\n" * (i % 5)) for i in range(40)])
    height = "document.querySelector('.conversation-scroll').scrollHeight"
    before = js(height)
    assert js("document.querySelectorAll('.conversation-reply-copy').length") == 40
    assert js("document.querySelectorAll('.conversation-code-copy-face').length") == 0
    js("document.head.insertAdjacentHTML('beforeend','<style>.conversation-reply-copy{display:none!important}</style>')")
    assert js(height) == before
    js("document.head.lastElementChild.remove();row('31').dispatchEvent(new PointerEvent('pointerover',{bubbles:true}))")
    assert js("document.querySelectorAll('.conversation-code-copy-face').length") == 1
    # Selecting across replies does not pick the button's word up (a plain button shows it as COPY).
    text = js("""(()=>{const s=getSelection(),r=document.createRange();r.setStart(row('30'),0);
        r.setEnd(row('32'),row('32').childNodes.length);s.removeAllRanges();s.addRange(r);return s.toString()})()""")
    assert "Message 30" in text and "Message 32" in text and "copy" not in text.lower()


@pytest.mark.parametrize("width,touch", [(1440, False), (390, True)])
@pytest.mark.parametrize("state,sent", [("wait", "Next request"), ("work", STICKER), ("wait", QUOTE)],
                         ids=["message", "sticker", "quote"])
def test_the_last_copy_leaves_the_rows_below_it_clear(cockpit, width, touch, state, sent):  # noqa: F811
    client = cockpit[2]
    client.call("Emulation.setDeviceMetricsOverride", width=width, height=844, deviceScaleFactor=1, mobile=touch)
    client.call("Emulation.setTouchEmulationEnabled", enabled=touch)
    js, wait = open_reader(cockpit, [event("first", "First reply"), event("last", "Last reply")])
    js(f"currentAgents.forEach(a=>{{a.act_state={state!r};a.work_disp='2m 10s'}});conversationView.close();conversationView.open()")
    wait(f"!document.querySelector('.conversation-activity').hidden&&"
         f"document.querySelector('.conversation-activity').dataset.state==={state!r}")
    # The button and every word of the row below it are apart; an earlier reply's button stays at the left.
    assert js("""(()=>{const copy=key('last').getBoundingClientRect(),words=[];
        const walk=document.createTreeWalker(document.querySelector('.conversation-activity'),NodeFilter.SHOW_TEXT);
        while(walk.nextNode()){const r=document.createRange();r.selectNodeContents(walk.currentNode);
          words.push(...[...r.getClientRects()].filter(b=>b.width>2));}
        return words.length>0&&words.every(b=>b.right<=copy.left||b.left>=copy.right||b.top>=copy.bottom)})()""") is True
    assert js("Math.round(key('first').getBoundingClientRect().left-row('first').getBoundingClientRect().left)") == 0
    assert js("key('first').getBoundingClientRect().bottom<=row('last').getBoundingClientRect().top") is True
    # A message being sent sits at the right, so the button goes back to the left. A sticker answer or a long
    # quote is as wide as the reply, and starts below the button. (Offsets: the row still flies in from the composer.)
    js(f"promptInput.value={json.dumps(sent)};sendPrompt()")
    wait("!!document.querySelector('.conversation-pending>.conversation-submission')")
    assert js("""(()=>{const last=row('last'),copy=last.querySelector('.conversation-reply-copy'),
        sent=document.querySelector('.conversation-submission');
        return [last.offsetParent===sent.offsetParent,copy.offsetLeft,
          sent.offsetLeft>=last.offsetLeft+copy.offsetWidth||
          sent.offsetTop+2>=last.offsetTop+copy.offsetTop+copy.offsetHeight]})()""") == [True, 0, True]
