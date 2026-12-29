"""Rows far from the view are not drawn (far_rows.js): nothing may move for it."""
import json

from selecting import BOX, PRESS, RELEASE
from test_conversation_review_regressions import cockpit, open_agents_fixture, select_default_view, wait_reading_layout


def test_skipping_far_rows_keeps_heights_and_selection_keys(cockpit):
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    events = [dict(id=str(i), kind="text", role="user" if i % 2 else "assistant", ts="2026-01-01T10:42:00Z",
                   text=f"Message {i}\n" + "\n".join(f"line {n} of {i}" for n in range(3 + i % 5)))
              for i in range(120)]
    page = dict(ok=True, provider="codex", mode="cursor", before="f:0", after="f:120", has_older=False,
                has_newer=False, events=events)
    js("window.farPage=" + json.dumps(page))
    js("""OrreryConversationSource.Source.prototype.read=async(_name,opt={})=>
        opt.after?{...farPage,events:[],unchanged:true}:farPage;
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    wait("document.querySelectorAll('.conversation-events>.conversation-far').length>20")
    wait_reading_layout(js, timeout=5)
    skipping = js("document.querySelector('.conversation-scroll').scrollHeight")
    js("""window.drawAll=document.createElement('style');
        drawAll.textContent='.conversation-events>*{content-visibility:visible!important}';document.head.append(drawAll)""")
    assert js("document.querySelector('.conversation-scroll').scrollHeight") == skipping
    js("drawAll.remove()")
    # A selection across skipped rows draws them; the view must not move for it.
    moved = js("""new Promise(done=>{const s=document.querySelector('.conversation-scroll'),
        t=[...s.querySelectorAll('.conversation-event .conversation-text')],top=s.scrollTop;
        const r=document.createRange();r.setStart(t[0],0);r.setEnd(t.at(-1),t.at(-1).childNodes.length);
        getSelection().removeAllRanges();getSelection().addRange(r);
        setTimeout(()=>done([Math.abs(s.scrollTop-top),s.scrollHeight]),600)})""")
    assert moved == [0, skipping]
    # The comment box for a passage in one message stays.
    js(PRESS + """(()=>{const t=[...document.querySelectorAll('.conversation-event .conversation-text')].at(-1);
        getSelection().removeAllRanges();const r=document.createRange();r.selectNodeContents(t);getSelection().addRange(r)})();""" + RELEASE)
    wait(f'Boolean({BOX})')
    js("new Promise(done=>setTimeout(done,600))")
    assert js(f'Boolean({BOX})')


def test_far_rows_are_measured_again_after_the_width_or_text_size_changes(cockpit):
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    select_default_view(js, 'reader-full')  # Wider than the 420px set below.
    events = [dict(id=str(i), kind="text", role="user" if i % 2 else "assistant", ts="2026-01-01T10:42:00Z",
                   text=f"Message {i} " + "words that wrap differently at another width " * (3 + i % 7))
              for i in range(120)]
    page = dict(ok=True, provider="codex", mode="cursor", before="f:0", after="f:120", has_older=False,
                has_newer=False, events=events)
    js("window.farPage=" + json.dumps(page))
    js("""OrreryConversationSource.Source.prototype.read=async(_name,opt={})=>
        opt.after?{...farPage,events:[],unchanged:true}:farPage;
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    skipped = "document.querySelectorAll('.conversation-events>.conversation-far').length"
    wait(skipped + ">20")
    for change in ("list.style.maxWidth='420px'", "list.style.maxWidth=''",
                   "list.style.setProperty('--conversation-text-size','19px')"):
        js("window.list=document.querySelector('.conversation-events');" + change)
        js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
        assert js(skipped) == 0, change
        wait(skipped + ">20")
        js("new Promise(done=>setTimeout(done,300))")
        height = "document.querySelector('.conversation-scroll').scrollHeight"
        skipping = js(height)
        js("""window.drawAll=document.createElement('style');
            drawAll.textContent='.conversation-events>*{content-visibility:visible!important}';document.head.append(drawAll)""")
        assert js(height) == skipping, change
        js("drawAll.remove()")


def test_nothing_is_skipped_while_text_is_selected(cockpit):
    """WebKit leaves the text of a skipped row out of a copy. Chrome does not, so this checks what
    WebKit needs: no row is skipped while the conversation holds a selection."""
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    events = [dict(id=str(i), kind="text", role="user" if i % 2 else "assistant", ts="2026-01-01T10:42:00Z",
                   text=f"Message {i}\nsecond line\nthird line")
              for i in range(160)]
    page = dict(ok=True, provider="codex", mode="cursor", before="f:0", after="f:160", has_older=False,
                has_newer=False, events=events)
    js("window.farPage=" + json.dumps(page))
    js("""OrreryConversationSource.Source.prototype.read=async(_name,opt={})=>
        opt.after?{...farPage,events:[],unchanged:true}:farPage;
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    skipped = """[...document.querySelectorAll('.conversation-events>*')]
        .filter(row=>getComputedStyle(row).contentVisibility==='auto').length"""
    wait(skipped + ">40")
    js("window.list=document.querySelector('.conversation-events');window.scroller=list.closest('.conversation-scroll')")
    # An idle agent's reserved space shrinks independently of the selection.
    wait("scroller.querySelector('.conversation-tail-room').hidden")
    settle = "new Promise(done=>setTimeout(done,300))"
    place = "[scroller.scrollTop,scroller.scrollHeight]"
    for select in (
            "getSelection().selectAllChildren(list)",
            "getSelection().selectAllChildren(document.body)",
            "getSelection().setBaseAndExtent(list.children[2],0,list.children[120],1)",
    ):
        before = js(place)
        js(select)
        js(settle)
        assert js(skipped) == 0, select
        # Neither starting nor ending a selection moves what is being read.
        assert js(place) == before, select
        for top in ("0", "scroller.scrollHeight", "scroller.scrollHeight/2"):
            js("scroller.dispatchEvent(new WheelEvent('wheel'));scroller.scrollTop=" + top)
            js(settle)
            assert js(skipped) == 0, (select, top)
        # An update that replaces a selected row, and one that adds a row, with no new selection made.
        js("list.children[60].replaceWith(list.children[60].cloneNode(true));list.append(list.children[61].cloneNode(true))")
        js(settle)
        assert js(skipped) == 0, (select, "replaced row")
        js("list.lastElementChild.remove()")
        js(settle)
        before = js(place)
        js("getSelection().removeAllRanges()")
        wait(skipped + ">40")
        assert js(place) == before, (select, "cleared")
    # A copy made in the same task as the selection.
    assert js("""(()=>{getSelection().selectAllChildren(list);
        document.dispatchEvent(new ClipboardEvent('copy',{bubbles:true}));return """ + skipped + """})()""") == 0
    assert js("farPage.events.every(e=>String(getSelection()).includes(e.text.split('\\n')[0]+'\\n'))")
    js("getSelection().removeAllRanges()")
    wait(skipped + ">40")


def test_an_update_leaves_step_cards_far_from_the_view_skipped(cockpit):
    """A new step changes its own card only. Drawing and measuring all the others again made every
    update of a long conversation cost several times as much."""
    js, wait = open_agents_fixture(cockpit, {"Example": "claude-code"})
    ts = "2026-01-01T10:42:00Z"

    def turn(i):
        step = dict(id=f"{i:032x}")
        return [dict(id=f"{i}-text", kind="text", role="assistant", ts=ts, text=f"Message {i}", step_boundary=True),
                dict(id=f"{i}-call", kind="tool", role="assistant", ts=ts, text="Read",
                     step=dict(step, phase="call", tool="Read", started=ts)),
                dict(id=f"{i}-result", kind="tool_result", role="assistant", ts=ts, text="Tool result · completed",
                     step=dict(step, phase="result", ended=ts, status="done"))]

    page = dict(ok=True, provider="claude", mode="cursor", before="f:0", after="f:120", has_older=False,
                has_newer=False, events=[event for i in range(60) for event in turn(i)])
    js("window.farPage=" + json.dumps(page))
    js("""OrreryConversationSource.Source.prototype.read=async()=>farPage;
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    cards = "document.querySelectorAll('.conversation-events>.conversation-steps"
    wait(cards + "').length===60")
    wait_reading_layout(js, timeout=5)
    js("""window.drawn=0;const observer=new MutationObserver(changes=>{drawn+=changes.length});
        for(const notice of document.querySelectorAll('.conversation-steps-notice'))
          observer.observe(notice,{attributeFilter:['hidden']})""")
    js("farPage.events.push(..." + json.dumps(turn(60)) + ");conversationView.refresh()")
    wait(cards + "').length===61")
    assert js("drawn") == 0
    wait(cards + ".conversation-far').length>20")
    height = "document.querySelector('.conversation-scroll').scrollHeight"
    skipping = js(height)
    js("""window.drawAll=document.createElement('style');
        drawAll.textContent='.conversation-events>*{content-visibility:visible!important}';document.head.append(drawAll)""")
    assert js(height) == skipping
