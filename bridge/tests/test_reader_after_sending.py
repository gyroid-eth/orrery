"""After sending in Reader: a person who reads earlier messages can keep the place."""
import json
import time

import pytest

from page_reload import reload_page
from test_conversation_review_regressions import wait_reading_layout
from test_conversation_submissions import cockpit, prepare

GAP = "(readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop)"
LATEST = "reader.querySelector('.conversation-latest')"
# Twelve lines: the composer becomes smaller when they are sent.
LONG = 'Generated line.\n' * 11 + 'The last generated line.'


def choose(js, value):
    js(f"readerAfterSending.value={json.dumps(value)};readerAfterSending.dispatchEvent(new Event('change'))")


def open_reader(cockpit, after_sending, *, prompt=LONG, split=False, count=60, words=8):
    js, wait, _ = prepare(cockpit, split=split)
    choose(js, after_sending)
    js("""conversationView.close();window.reads=0;window.queue=[];window.rows=Array.from({length:%d},(_,i)=>({id:i+':0',role:'assistant',
        kind:'text',text:'Paragraph '+i+'. '+'Generated words to read. '.repeat(%d),cursor_before:'c:'+i,cursor_after:'c:'+(i+1)}));
      OrreryConversationSource.Source.prototype.read=async()=>{reads++;
        return {mode:'cursor',events:rows,queue_events:queue,after:'c:'+rows.length+':'+queue.length,has_older:true}};
      conversationView.open();window.readerScroll=reader.querySelector('.conversation-scroll')""" % (count, words))
    wait(f"reader.querySelector('[data-event-id=\"{count-1}:0\"]')!==null")
    wait_reading_layout(js, timeout=5)
    wait(GAP + '<2')
    js("promptInput.value=" + json.dumps(prompt) + ";promptInput.dispatchEvent(new InputEvent('input',{bubbles:true}))")
    settle(js)
    return js, wait


def settle(js):
    time.sleep(.6)
    wait_reading_layout(js, timeout=5)


def scroll_up(js, gap):
    js("""readerScroll.dispatchEvent(new WheelEvent('wheel'));
      readerScroll.scrollTop=readerScroll.scrollHeight-readerScroll.clientHeight-%d;readerScroll.dispatchEvent(new Event('scroll'))""" % gap)


def read_earlier(js, gap=2000):
    """Read some way above the end, and note how far the text moves in any later frame."""
    scroll_up(js, gap)
    settle(js)
    assert js(LATEST + '.offsetParent!==null')
    js("""{const shown=row=>row.getBoundingClientRect().top-readerScroll.getBoundingClientRect().top;
      const row=[...reader.querySelectorAll('[data-event-id]')].find(row=>shown(row)>=0),start=shown(row);window.moved=0;
      const step=()=>{moved=Math.max(moved,Math.abs(shown(row)-start));requestAnimationFrame(step)};step()}""")


@pytest.mark.parametrize('cockpit', ['shipped-default'], indirect=True)
def test_the_choice_is_saved_and_anything_else_means_go_to_latest(cockpit):
    js, _, client, *_ = cockpit
    below = "agentDefaultView.closest('.settings-row').nextElementSibling"
    assert js(below + ".querySelector('.settings-row-name').textContent") == 'After sending in Reader'
    assert js(below + ".contains(readerAfterSending)&&[...readerAfterSending.options].map(o=>o.textContent)") == ['Go to latest', 'Keep my place']
    assert js("[localStorage.getItem('oc-term-after-sending'),readerAfterSending.value]") == [None, 'latest']
    choose(js, 'keep')
    assert js("localStorage.getItem('oc-term-after-sending')") == 'keep' and js("OrreryPrefs.synced('oc-term-after-sending')")
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    reload_page(client, "readerAfterSending.value==='keep'")
    js("localStorage.setItem('oc-term-after-sending','unknown');document.dispatchEvent(new Event('oc:prefs-changed'))")
    assert js('readerAfterSending.value') == 'latest'
    # Another window of the cockpit chose it.
    js("localStorage.setItem('oc-term-after-sending','keep');window.dispatchEvent(new StorageEvent('storage',{key:'oc-term-after-sending'}))")
    assert js('readerAfterSending.value') == 'keep'


@pytest.mark.parametrize('gap,prompt,split', [
    (2000, LONG, False), (2000, LONG, True), (60, 'Generated prompt.', False),
], ids=['far up', 'far up in a split', 'just above the end'])
def test_keep_my_place_holds_still_from_the_send_to_the_reply(cockpit, gap, prompt, split):
    js, wait = open_reader(cockpit, 'keep', prompt=prompt, split=split)
    read_earlier(js, gap)
    before = js('reads')
    js('sendPrompt()')
    wait('receipts.length===1')
    settle(js)
    assert js('reads') > before  # as after any send, the record is looked for at once
    # The agent was working, so its queue takes the prompt first.
    js("""queue=[{id:'60:0',kind:'queue_enqueue',role:'user',text:receipts[0].text,ts:new Date(clock+1).toISOString()}];
      conversationView.refresh()""")
    wait("reader.querySelector('.conversation-submission').dataset.state==='queued'")
    js("""rows.push({id:'61:0',role:'user',kind:'text',text:receipts[0].text,ts:new Date(clock+1000).toISOString()},
      {id:'62:0',role:'assistant',kind:'text',text:'Generated reply. '.repeat(200),ts:new Date(clock+2000).toISOString()});
      conversationView.refresh()""")
    wait("reader.querySelector('[data-event-id=\"62:0\"]')!==null&&!reader.querySelector('.conversation-submission')")
    settle(js)
    assert js('moved') < 1
    js(LATEST + '.click()')
    settle(js)
    assert js(GAP) < 2


# 30 px above the end is still the end: Latest is not shown.
@pytest.mark.parametrize('after_sending,gap', [('latest', 0), ('keep', 0), ('keep', 30)])
def test_at_the_end_a_send_and_its_reply_are_followed(cockpit, after_sending, gap):
    js, wait = open_reader(cockpit, after_sending)
    if gap:
        scroll_up(js, gap)
        assert js(LATEST + '.offsetParent===null')
    js('sendPrompt()')
    wait('receipts.length===1')
    settle(js)
    assert js(GAP) < 2
    js("rows.push({id:'61:0',role:'assistant',kind:'text',text:'Generated reply. '.repeat(200)});conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=\"61:0\"]')!==null")
    settle(js)
    assert js(GAP) < 2


def test_a_send_while_a_long_reply_appears_is_followed(cockpit):
    # The Reader stays at the top of a long reply until all its words are shown. That is not reading earlier messages.
    js, wait = open_reader(cockpit, 'keep')
    js("""rows.push({id:'61:0',role:'assistant',kind:'text',text:'Generated reply. '.repeat(900),ts:new Date(clock).toISOString()});
      conversationView.refresh()""")
    wait("reader.querySelector('[data-reply-queued]')!==null")
    assert js(GAP) > 45 and js(LATEST + '.offsetParent===null')
    # Looks in the same script, because the read after the send moves to the end as well.
    assert js("""for(const type of ['sending','submitted'])document.dispatchEvent(new CustomEvent('oc:prompt-'+type,{detail:{
      attemptId:'generated-attempt',id:'generated-send',name:'ReviewFixture',text:'Generated prompt.',submittedAt:clock,broadcastCount:1}}));
      """ + GAP) < 2


def test_a_person_who_scrolls_up_before_a_read_ends_stays_there(cockpit):
    js, wait = open_reader(cockpit, 'keep')
    js("""{const read=OrreryConversationSource.Source.prototype.read;OrreryConversationSource.Source.prototype.read=()=>{reads++;
        return new Promise(resolve=>{window.finishRead=()=>resolve(read())})}};window.before=reads;void conversationView.refresh()""")
    wait('reads>before')
    js('sendPrompt()')
    wait('receipts.length===1')
    read_earlier(js)
    js('finishRead()')
    settle(js)
    assert js('moved') < 1


def test_updates_that_are_paused_stay_paused(cockpit):
    # 180 long rows nearly fill the retained window, so one more page pauses a Reader that is further up.
    js, wait = open_reader(cockpit, 'keep', count=180, words=460)
    read_earlier(js, 3000)
    js("rows=rows.map((row,i)=>({...row,id:(i+180)+':0'}));conversationView.refresh()")
    wait(LATEST + ".title.includes('resume')")
    js('sendPrompt()')
    wait('receipts.length===1')
    settle(js)
    assert js('moved') < 1 and js(LATEST + ".title.includes('resume')")
