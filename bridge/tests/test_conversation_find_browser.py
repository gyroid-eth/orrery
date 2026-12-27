"""Find in the open conversation: fold, open in place, step, and go back. Made-up messages only."""
import json
import time

import pytest

from test_conversation_review_regressions import cockpit, wait_reading_layout
from test_reader_tool_fold import prepare

# A record of 2000 messages behind the two calls the Reader makes, with the server's own rules.
RECORD = r"""
window.record=Array.from({length:2000},(_,n)=>({id:'m'+n,kind:'text',role:n%7===3?'user':'assistant',ts:new Date(Date.UTC(2026,10,1)+n*6e5).toISOString(),
  cursor_before:'c'+n,cursor_after:'c'+(n+1),
  text:n%300===50?'綴じる側の **余白** を '+n+' mm にしました。':'Generated message '+n+'. '+'This sentence is long enough to wrap at a narrow width. '.repeat(n%4)}));
window.asked=[];window.partial=false;
const at=value=>Number(value.slice(1));
OrreryConversationSource.Source.prototype.read=async(name,o={})=>{
  await new Promise(r=>setTimeout(r,30));const limit=o.limit||80,end=o.before?at(o.before):record.length;
  const from=o.after?at(o.after):Math.max(0,end-limit),to=o.after?Math.min(record.length,from+limit):end,events=record.slice(from,to);
  return {mode:'cursor',provider:'codex',events,before:'c'+from,after:'c'+to,has_older:from>0,has_newer:Boolean(o.after)&&to<record.length,
    ...(o.after&&!events.length&&{unchanged:true})};
};
OrreryConversationSource.Source.prototype.find=async(name,q,{signal})=>{
  asked.push(q);await new Promise((r,f)=>{setTimeout(r,60);signal.addEventListener('abort',()=>f(new DOMException('','AbortError')))});
  const end=q.before?at(q.before):record.length,start=partial&&!q.before?1000:0,rows=record.slice(start,end).reverse();
  return {hits:rows.filter(e=>e.text.replaceAll('**','').toLowerCase().includes(q.words)).map(e=>({id:e.id,role:e.role,ts:e.ts,cursor_after:e.cursor_after,excerpt:e.text.replaceAll('**','')})),
    read:rows.length,before:start?'c'+start:null,since:record[start].ts,limited:false,blocked:false};
};
"""


@pytest.fixture
def reader(cockpit):
    def start(theme='dark', layout='desktop'):
        js, wait, client = prepare(cockpit, theme, layout, [dict(id='x', kind='text', role='assistant', text='x', ts='2026-01-01T12:00:00Z')])
        js('conversationView.close();' + RECORD + 'conversationView.open()')
        wait("Boolean(reader.querySelector('[data-event-id=m1999]'))")
        js("window.box=()=>document.querySelector('.conversation-find');window.field=()=>box().querySelector('input');"
           "window.list=()=>reader.querySelector('.conversation-find-list');window.hits=()=>[...list().querySelectorAll('.conversation-find-hit')];"
           "window.count=()=>box().querySelector('.conversation-find-count').textContent;"
           "window.type=v=>{field().value=v;field().dispatchEvent(new InputEvent('input',{bubbles:true}))};"
           "window.press=(k,o={})=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true,...o}));"
           "window.top_=id=>reader.querySelector('[data-event-id='+id+']')?.getBoundingClientRect().top-readerScroll.getBoundingClientRect().top;"
           "window.seen=()=>readerScroll.scrollHeight-readerScroll.scrollTop-readerScroll.clientHeight")
        return js, wait, client
    return start




def test_find_twentieth_sent_note(reader):
    js, wait, client = reader()
    js("""record[10].text=Array.from({length:20},(_,i)=>
        'Note '+(i+1)+': File: "draft.md" | Quote: "Paragraph" | Instruction: "amendment'+(i+1)+'"').join(' | ')""")
    js("press('f',{ctrlKey:true})")
    wait("document.activeElement===field()")
    js("type('amendment20')")
    wait("hits().length===1")
    # Keep any landing animation in flight while the expanded notes trigger layout.
    client.call('Animation.setPlaybackRate', playbackRate=0.1)
    js("hits()[0].click()")
    wait("!!document.querySelector('.sent-notes button[aria-expanded=true]')")
    wait_reading_layout(js)
    client.call('Animation.setPlaybackRate', playbackRate=1)
    js("Promise.all(reader.querySelector('[data-event-id=m10]').getAnimations().map(a=>a.finished))")
    assert js("""(()=>{const rect=document.querySelectorAll('.sent-notes b')[19].getBoundingClientRect();
        const view=readerScroll.getBoundingClientRect();return rect.top>view.top && rect.bottom<view.bottom})()""")


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_typing_folds_choosing_opens_an_old_message_and_closing_goes_back(reader, theme):
    js, wait, client = reader(theme)
    js("readerScroll.dispatchEvent(new WheelEvent('wheel'));readerScroll.scrollTop-=600;readerScroll.dispatchEvent(new Event('scroll'))")
    before = js("(()=>{const r=[...reader.querySelectorAll('[data-event-id]')].find(e=>e.getBoundingClientRect().bottom>readerScroll.getBoundingClientRect().top+1);return [r.dataset.eventId,top_(r.dataset.eventId)]})()")
    js("press('f',{ctrlKey:true})")
    wait("box().classList.contains('open')&&document.activeElement===field()")
    js("type('余白')")
    wait("hits().length===7")
    assert js("hits().map(e=>e.dataset.id)") == ['m1850', 'm1550', 'm1250', 'm950', 'm650', 'm350', 'm50']
    assert js("count()") == '7' and js("getComputedStyle(readerScroll).visibility") == 'hidden'
    # An old message that is not loaded, at its own place, with what is around it.
    js("hits()[4].click()")
    wait("list().hidden&&Boolean(reader.querySelector('.conversation-find-landed'))")
    assert js("reader.querySelector('.conversation-find-landed').dataset.eventId") == 'm650'
    assert js("Boolean(reader.querySelector('[data-event-id=m640]')&&reader.querySelector('[data-event-id=m660]'))")
    assert 0 < js("top_('m650')") < js("readerScroll.clientHeight*.5")
    assert js("count()") == '3/7'
    assert js("[...CSS.highlights.get('conversation-find-current')].map(String)") == ['余白']
    js("press('Enter')")
    wait("reader.querySelector('.conversation-find-landed')?.dataset.eventId==='m350'")
    assert js("count()") == '2/7'
    js("press('Escape')")
    wait("!list().hidden")
    assert js("list().querySelector('.selected').dataset.id") == 'm350'
    js("press('Escape')")
    wait("!box().classList.contains('open')&&Boolean(reader.querySelector('[data-event-id=" + before[0] + "]'))")
    time.sleep(.3)
    assert abs(js(f"top_('{before[0]}')") - before[1]) <= 2
    assert js("CSS.highlights.get('conversation-find').size+CSS.highlights.get('conversation-find-current').size") == 0


def test_scrolling_down_from_an_old_message_reads_on_without_a_gap(reader):
    js, wait, client = reader()
    js("box().querySelector('.conversation-find-open').click();type('余白')")
    wait("hits().length===7")
    js("hits()[1].click()")
    wait("Boolean(reader.querySelector('[data-event-id=m1550]'))&&list().hidden")
    js("box().querySelector('.conversation-find-close').click()")
    time.sleep(.3)
    assert js("Boolean(reader.querySelector('[data-event-id=m1550]'))")  # The person reads on there.
    for _ in range(60):
        if js("Boolean(reader.querySelector('[data-event-id=m1999]'))"):
            break
        js("readerScroll.dispatchEvent(new WheelEvent('wheel'));readerScroll.scrollTop+=1500")
        time.sleep(.09)
    ids = js("[...reader.querySelectorAll('[data-event-id]')].map(e=>Number(e.dataset.eventId.slice(1)))")
    assert ids[-1] == 1999 and ids == list(range(ids[0], 2000))
    js("readerScroll.scrollTop=1e9")
    time.sleep(.2)
    js("record.push({...record[1999],id:'m2000',cursor_before:'c2000',cursor_after:'c2001',text:'New'});conversationView.refresh()")
    wait("Boolean(reader.querySelector('[data-event-id=m2000]'))")  # And the tail is followed again.


def test_latest_after_an_old_message_and_no_leak_of_the_words(reader):
    js, wait, client = reader()
    js("box().querySelector('.conversation-find-open').click();type('余白')")
    wait("hits().length===7")
    js("press('ArrowDown')")
    js("press('Enter')")
    wait("Boolean(reader.querySelector('[data-event-id=m1550]'))&&list().hidden")
    js("reader.querySelector('.conversation-latest').click()")
    wait("Boolean(reader.querySelector('[data-event-id=m1999]'))&&seen()<=1")
    assert js("performance.getEntriesByType('resource').some(e=>decodeURIComponent(e.name).includes('余白'))") is False
    assert js("JSON.stringify([{...localStorage},{...sessionStorage}]).includes('余白')") is False


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_nothing_found_says_whether_everything_was_read(reader, theme):
    js, wait, client = reader(theme)
    js("box().querySelector('.conversation-find-open').click();type('kraken')")
    wait("list().textContent.includes('No matches')")
    assert js("list().querySelector('.conversation-find-note').textContent") == 'No matchesAll 2,000 messages were read'
    js("partial=true;type('余白 を 50')")
    wait("list().textContent.includes('No matches yet')")
    assert 'Older messages were not read.' in js("list().textContent")
    js("press('Enter')")  # Keep looking.
    wait("hits().length===1")
    assert js("asked.at(-1).before") == 'c1000' and 'Keep looking' not in js("list().textContent")


def test_japanese_is_searched_once_when_settled_and_enter_in_a_conversion_chooses_nothing(reader):
    js, wait, client = reader()
    js("box().querySelector('.conversation-find-open').click();for(const v of ['よ','よは','余白']){field().value=v;"
       "field().dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true}))}")
    time.sleep(.4)
    assert js("asked.length") == 0
    js("field().dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}))")
    wait("hits().length===7")
    js("press('Enter',{isComposing:true})")
    assert js("asked.map(q=>q.words)") == ['余白'] and js("list().hidden") is False
    js("type('mess');type('message');type('message 7')")
    wait("asked.at(-1).words==='message 7'&&hits().length>0")
    assert js("asked.length") == 2


def test_who_gets_the_keys(reader):
    js, wait, client = reader()
    asks = """(mac,target,extra)=>isFindShortcut({key:'f',altKey:false,shiftKey:false,metaKey:mac,ctrlKey:!mac,target:document.querySelector(target),...extra},mac)"""
    js("window.asks=" + asks)
    assert js("[asks(true,'body'),asks(false,'body'),asks(false,'#promptInput'),asks(true,'#termstage'),asks(false,'#termstage')]") == [True, True, True, True, False]
    assert js("[asks(true,'body',{metaKey:false,ctrlKey:true}),asks(true,'body',{key:'k'}),asks(false,'.conversation-find')]") == [False] * 3
    js("conversationView.close()")
    js("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'f',ctrlKey:true,bubbles:true,cancelable:true}))")
    wait("!reader.hidden&&document.activeElement===field()")


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_demo_hides_words_in_the_list_and_find_still_works(reader):
    js, wait, client = reader()
    wait("document.documentElement.dataset.demo==='on'||Boolean(window.OrreryDemoMode||window.ORRERY_DEMO)")
    js("record[1850].text='Fixture Person said 余白';box().querySelector('.conversation-find-open').click();type('余白')")
    wait("hits().length===7&&!list().textContent.includes('Fixture Person')")
    js("hits()[0].click()")
    wait("list().hidden&&Boolean(reader.querySelector('.conversation-find-landed'))")
    assert 'Fixture Person' not in js("reader.textContent")


@pytest.mark.parametrize('layout', ['phone', 'split'])
def test_the_field_fits_a_narrow_header(reader, layout):
    js, wait, client = reader('dark', layout)
    js("box().querySelector('.conversation-find-open').click();type('余白')")
    wait("hits().length===7")
    js("hits()[6].click()")
    wait("list().hidden")
    time.sleep(.5)
    assert js("(()=>{const r=box().getBoundingClientRect(),p=reader.parentElement.getBoundingClientRect();return r.left>=p.left-1&&r.right<=p.right+1&&field().getBoundingClientRect().width>40&&"
              "[...box().children].filter(e=>e.getClientRects().length).every(e=>e.getBoundingClientRect().right<=r.right+1)})()")
