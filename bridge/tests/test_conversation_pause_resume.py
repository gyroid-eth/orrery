"""A Reader paused at its retention limit resumes when its reader returns to the end."""
import time

import pytest

from test_conversation_review_regressions import cockpit, stable_roster, wait_reading_layout
from test_conversation_submissions import prepare


def paused_reader(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js);enable(count=1)
    js("""conversationView.close();window.tailChunk=0;window.tailReads=[];
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        tailReads.push({before:options.before??null,after:options.after??null});
        return {mode:'cursor',provider:'claude',events:Array.from({length:200},(_,i)=>({
          id:'tail-'+tailChunk+'-'+i,kind:'text',role:'assistant',text:'Generated bounded-window message '+i,
          cursor_before:'c:'+tailChunk+':'+i,cursor_after:'c:'+tailChunk+':'+(i+1)})),
          before:'c:'+tailChunk+':0',after:'c:'+tailChunk+':200',has_older:false};
      };conversationView.open();window.tailScroll=document.querySelector('.conversation-scroll');""")
    wait("document.querySelector('[data-event-id=tail-0-199]')!==null")
    for n in range(1, 4):
        js('tailScroll.scrollTop=1e9;tailChunk=' + str(n) + ';conversationView.refresh()')
        wait("document.querySelector('[data-event-id=tail-" + str(n) + "-199]')!==null")
        wait_reading_layout(js)
    assert js("document.querySelectorAll('.conversation-event').length") == 800
    js("tailScroll.dispatchEvent(new WheelEvent('wheel'));tailScroll.scrollTop=110;tailScroll.dispatchEvent(new Event('scroll'));tailChunk=4;conversationView.refresh()")
    wait("document.querySelector('.conversation-latest').title.includes('resume')")
    wait_reading_layout(js)
    return js, wait, client


def press(client, key, number):
    for kind in ('keyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=kind, key=key, code=key, windowsVirtualKeyCode=number)


@pytest.mark.parametrize('gesture', ['wheel', 'End'])
def test_paused_reader_resumes_at_bottom_without_latest_and_follows_new_rows(cockpit, gesture):
    js, wait, client = paused_reader(cockpit)
    reads = js('tailReads.length')
    if gesture == 'wheel':
        js("tailScroll.dispatchEvent(new WheelEvent('wheel'));tailScroll.scrollTop=1e9;tailScroll.dispatchEvent(new Event('scroll'))")
    else:
        js('tailScroll.focus()')
        client.call('Input.dispatchKeyEvent', type='keyDown', key='End', code='End', windowsVirtualKeyCode=35)
        client.call('Input.dispatchKeyEvent', type='keyUp', key='End', code='End', windowsVirtualKeyCode=35)
    wait("document.querySelector('[data-event-id=tail-4-199]')!==null")
    wait_reading_layout(js)
    assert js('tailReads.length') == reads + 1
    assert js('tailReads[tailReads.length-1]') == {'before': None, 'after': None}
    assert js("document.querySelectorAll('.conversation-event').length") == 200
    assert not js("document.querySelector('.conversation-latest').title.includes('resume')")
    js('tailChunk=5')
    wait("document.querySelector('[data-event-id=tail-5-199]')!==null")
    wait_reading_layout(js)
    assert js('tailScroll.scrollHeight-tailScroll.clientHeight-tailScroll.scrollTop') <= 1
    assert js("packets.filter(p=>p.type==='input')") == []


@pytest.mark.parametrize('mover', ['browser', 'wheel', 'ArrowUp'])
def test_after_end_only_the_reader_leaves_the_end_again(cockpit, mover):
    js, wait, client = paused_reader(cockpit)
    js('tailScroll.focus()')
    press(client, 'End', 35)
    wait("document.querySelector('[data-event-id=tail-4-199]')!==null")
    # The spare room under the last row closes first: it would take up the move below.
    wait("document.querySelector('.conversation-tail-room').hidden")
    wait_reading_layout(js)
    if mover == 'ArrowUp':
        press(client, 'ArrowUp', 38)
    else:
        # Chrome can end the scroll of End like this, after the rows were replaced.
        js(("tailScroll.dispatchEvent(new WheelEvent('wheel'));" if mover == 'wheel' else '') + 'tailScroll.scrollTop-=17')
    wait('tailScroll.scrollHeight-tailScroll.clientHeight-tailScroll.scrollTop>1')
    js('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))')
    js('tailChunk=5')
    wait("document.querySelector('[data-event-id=tail-5-199]')!==null")
    wait_reading_layout(js)
    followed = js('tailScroll.scrollHeight-tailScroll.clientHeight-tailScroll.scrollTop') <= 1
    assert followed is (mover == 'browser')


def test_reading_above_the_end_keeps_reader_paused(cockpit):
    js, wait, client = paused_reader(cockpit)
    reads = js('tailReads.length')
    for offset in (200, 400):
        js("tailScroll.dispatchEvent(new WheelEvent('wheel'));tailScroll.scrollTop=" + str(offset) + ";tailScroll.dispatchEvent(new Event('scroll'));conversationView.refresh()")
    time.sleep(.25)
    assert js('tailReads.length') == reads
    assert js("document.querySelector('.conversation-latest').title.includes('resume')")
    assert js("document.querySelector('[data-event-id=tail-4-199]')") is None


def test_programmatic_layout_scroll_does_not_resume_a_paused_reader(cockpit):
    js, wait, client = paused_reader(cockpit)
    reads = js('tailReads.length')
    # Layout restoration has not received a fresh scrolling gesture.
    js("window.dispatchEvent(new Event('resize'))")
    wait_reading_layout(js)
    js("tailScroll.scrollTop=1e9;tailScroll.dispatchEvent(new Event('scroll'))")
    time.sleep(.25)
    assert js('tailReads.length') == reads


def test_collapsing_tool_group_is_not_a_scroll_to_latest(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js);enable(count=1)
    js("""conversationView.close();window.controlChunk=0;window.controlReads=0;
      OrreryConversationSource.Source.prototype.read=async()=>{
        controlReads++;return {mode:'cursor',provider:'claude',events:Array.from({length:200},(_,i)=>({
          id:'control-'+controlChunk+'-'+i,kind:'tool',role:'assistant',text:'Read'})),after:String(controlChunk)};
      };conversationView.open();window.controlScroll=document.querySelector('.conversation-scroll');""")
    wait("document.querySelector('[data-event-id=control-0-199]')!==null")
    js("document.querySelector('.conversation-tool-group').click()")
    for n in range(1, 4):
        js('controlScroll.scrollTop=1e9;controlChunk='+str(n)+';conversationView.refresh()')
        wait("document.querySelector('[data-event-id=control-"+str(n)+"-199]')!==null")
        wait_reading_layout(js)
    js("controlScroll.dispatchEvent(new WheelEvent('wheel'));controlScroll.scrollTop=110;controlScroll.dispatchEvent(new Event('scroll'));controlChunk=4;conversationView.refresh()")
    wait("document.querySelector('.conversation-latest').title.includes('resume')")
    wait_reading_layout(js)
    reads = js('controlReads')
    js("document.querySelector('.conversation-tool-group').focus()")
    client.call('Input.dispatchKeyEvent', type='keyDown', key=' ', code='Space', windowsVirtualKeyCode=32, text=' ')
    client.call('Input.dispatchKeyEvent', type='keyUp', key=' ', code='Space', windowsVirtualKeyCode=32)
    wait("document.querySelector('.conversation-tool-group').getAttribute('aria-expanded')==='false'")
    time.sleep(.2)
    assert js('controlScroll.scrollHeight-controlScroll.clientHeight-controlScroll.scrollTop') == 0
    assert js('controlReads') == reads
    assert js("document.querySelectorAll('.conversation-event').length") == 800
    assert js("document.querySelector('.conversation-latest').title.includes('resume')")


def send_and_pause(cockpit, before_pause=''):
    """Send at the end, then read further up until the retention limit pauses updates."""
    js, wait, _ = prepare(cockpit)
    # 180 long rows nearly fill the retained window, so the next page pauses a Reader that is further up.
    js("""conversationView.close();window.chunk=1;window.recorded=[];
      OrreryConversationSource.Source.prototype.read=async()=>({mode:'cursor',events:[...Array.from({length:180},(_,i)=>({
        id:'long-'+chunk+'-'+i,role:'assistant',kind:'text',text:'Generated text. '.repeat(750),
        cursor_before:'c:'+(chunk*1000+i),cursor_after:'c:'+(chunk*1000+i+1)})),...recorded],after:'c:'+(chunk*1000+180),has_older:true});
      conversationView.open();window.sentRow=()=>reader.querySelector('.conversation-submission');
      window.sentText=()=>sentRow().querySelector('.conversation-byline').textContent;
      window.scrollToEnd=gap=>{const view=reader.querySelector('.conversation-scroll');view.dispatchEvent(new WheelEvent('wheel'));
        view.scrollTop=view.scrollHeight-view.clientHeight-gap;view.dispatchEvent(new Event('scroll'))}""")
    wait("reader.querySelector('[data-event-id=long-1-179]')!==null")
    wait_reading_layout(js, timeout=5)
    js("promptInput.value='Generated prompt sent before reading back.';sendPrompt()")
    wait("receipts.length===1&&!promptBusy&&sentRow()?.dataset.state==='awaiting'")
    wait_reading_layout(js, timeout=5)
    js(before_pause + ";scrollToEnd(3000);chunk=2;conversationView.refresh()")
    wait("reader.querySelector('.conversation-latest').title.includes('resume')")
    return js, wait


@pytest.mark.parametrize('was_recorded', [True, False])
def test_a_send_is_not_called_missing_while_updates_are_paused(cockpit, was_recorded):
    js, wait = send_and_pause(cockpit)
    js("""window.states=[];new MutationObserver(()=>states.push(sentRow()?.dataset.state))
        .observe(reader.querySelector('.conversation-pending'),{subtree:true,attributes:true,attributeFilter:['data-state']});
      window.instant=0;const timeout=window.setTimeout;window.setTimeout=(f,ms,...args)=>{if(ms===1)instant++;return timeout(f,ms,...args)};
      clock+=60001;receiptTimers.forEach(f=>f())""")
    time.sleep(.2)
    assert 'Awaiting record' in js('sentText()') and js("!reader.querySelector('.conversation-submission-dismiss')")
    assert js('instant') <= 1  # it waits for the reader, not in a loop
    if was_recorded:
        js("recorded=[{id:'sent',role:'user',kind:'text',text:receipts[0].text,ts:new Date(clock-60000).toISOString()}]")
    js('scrollToEnd(60);scrollToEnd(0)')  # reads again
    if was_recorded:
        wait("reader.querySelector('[data-event-id=sent]')!==null&&!sentRow()")
        assert not js("states.includes('late')")
    else:
        wait("sentRow().dataset.state==='late'")
        assert 'Not recorded yet' in js('sentText()')


def test_a_send_that_was_missing_before_the_pause_stays_so(cockpit):
    js, wait = send_and_pause(cockpit, 'clock+=60001;receiptTimers.forEach(f=>f())')
    assert 'Not recorded yet' in js('sentText()')
    # Another send draws the rows again.
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{attemptId:'generated-attempt',name:'ReviewFixture',
      text:'Generated second prompt',startedAt:clock}}))""")
    assert js("reader.querySelectorAll('.conversation-submission').length") == 2
    assert 'Not recorded yet' in js('sentText()') and js("reader.querySelector('.conversation-submission-dismiss')!==null")


@pytest.mark.parametrize('trigger', ['resume', 'reopen'])
def test_a_send_is_not_called_missing_before_first_read_after_resume_or_reopen(cockpit, trigger):
    js, wait = send_and_pause(cockpit)
    js("""window.pendingReads=0;window.finishRead=null;
      OrreryConversationSource.Source.prototype.read=()=>new Promise(resolve=>{pendingReads++;finishRead=resolve;});""")
    if trigger == 'resume':
        js('scrollToEnd(60);scrollToEnd(0)')
    else:
        js('conversationView.close();conversationView.open()')
    wait('pendingReads>=1')
    js('clock+=60001;receiptTimers.forEach(f=>f())')
    time.sleep(.15)
    assert js('sentRow().dataset.state') == 'awaiting'
    assert 'Awaiting record' in js('sentText()') and js("!reader.querySelector('.conversation-submission-dismiss')")
    js("finishRead({mode:'cursor',events:[],after:'c:3:0',has_older:false})")
    wait("sentRow().dataset.state==='late'")
    assert 'Not recorded yet' in js('sentText()')


@pytest.mark.parametrize('mode', ['cursor', 'snapshot'])
def test_a_send_older_than_the_loaded_page_is_not_called_missing(cockpit, mode):
    js, wait = send_and_pause(cockpit)
    js(f"""window.sentAt=clock;window.resumeReads=[];window.snapshotLimited={str(mode == 'snapshot').lower()};
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{{
        resumeReads.push({{before:options.before??null,after:options.after??null}});
        if(options.before)return {{mode:'cursor',events:[{{id:'earlier-1',role:'assistant',kind:'text',
          text:'Earlier message',ts:new Date(sentAt-5000).toISOString(),cursor_before:'c:1:0',cursor_after:'c:1:1'}}],
          before:'c:1:0',after:'c:1:1',has_older:false}};
        return {{mode:{mode!r},provider:{'hermes' if mode == 'snapshot' else 'codex'!r},
          events:[{{id:'newer-1',role:'assistant',kind:'text',text:'Later reply',
            ts:new Date(sentAt+10000).toISOString(),cursor_before:'c:2:0',cursor_after:'c:2:1'}}],
          before:'c:2:0',after:'c:2:1',has_older:{str(mode == 'cursor').lower()},limited:snapshotLimited}};
      }};scrollToEnd(60);scrollToEnd(0)""")
    wait("reader.querySelector('[data-event-id=newer-1]')!==null")
    js('clock+=60001;receiptTimers.forEach(f=>f())')
    time.sleep(.2)
    assert js('sentRow().dataset.state') == 'awaiting'
    assert 'Awaiting record · earlier messages not loaded' in js('sentText()')
    assert js("reader.querySelector('.conversation-submission-dismiss')!==null")
    # No automatic backward paging.
    assert js('resumeReads.filter(r=>r.before!==null).length') == 0
    if mode == 'cursor':
        js("reader.querySelector('.conversation-older').click()")
    else:
        js('snapshotLimited=false;conversationView.refresh()')
    wait("sentRow().dataset.state==='late'")
    assert 'Not recorded yet' in js('sentText()')


def test_snapshot_growth_to_limited_protects_older_send(cockpit):
    js, wait, _ = prepare(cockpit, 'hermes')
    js("""window.sentRow=()=>reader.querySelector('.conversation-submission');
      window.sentText=()=>sentRow().querySelector('.conversation-byline').textContent;
      window.sentAt=clock;window.snapshotLimited=false;window.snapshotTurn=0;
      conversationView.close();
      OrreryConversationSource.Source.prototype.read=async()=>{
        snapshotTurn++;
        return {mode:'snapshot',provider:'hermes',
          events:[{id:snapshotTurn===1?'old':'newer-1',role:'assistant',kind:'text',
            text:snapshotTurn===1?'Initial reply':'Later reply',
            ts:new Date(snapshotTurn===1?sentAt-10000:sentAt+10000).toISOString()}],
          before:null,after:'tail-'+snapshotTurn,has_older:false,limited:snapshotLimited};
      };conversationView.open()""")
    wait("reader.querySelector('[data-event-id=old]')!==null")
    js("promptInput.value='Generated Hermes prompt.';sendPrompt()")
    wait("receipts.length===1&&!promptBusy&&sentRow()?.dataset.state==='awaiting'")
    js('snapshotLimited=true;conversationView.refresh()')
    wait("reader.querySelector('[data-event-id=newer-1]')!==null")
    js('clock+=60001;receiptTimers.forEach(f=>f())')
    time.sleep(.15)
    assert js('sentRow().dataset.state') == 'awaiting'
    assert 'Awaiting record · earlier messages not loaded' in js('sentText()')
    assert js("reader.querySelector('.conversation-submission-dismiss')!==null")
    js('snapshotLimited=false;conversationView.refresh()')
    wait("sentRow().dataset.state==='late'")
    assert 'Not recorded yet' in js('sentText()')


def test_hermes_past_history_keeps_load_earlier_and_does_not_block_late(cockpit):
    js, wait, _ = prepare(cockpit, 'hermes')
    js("""window.sentRow=()=>reader.querySelector('.conversation-submission');
      window.sentText=()=>sentRow().querySelector('.conversation-byline').textContent;
      window.sentAt=clock;window.hermesTurn=0;
      conversationView.close();
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        hermesTurn++;
        if(hermesTurn===1)return {mode:'snapshot',provider:'hermes',
          events:[{id:'past.0',role:'assistant',kind:'text',text:'Previous session',ts:new Date(sentAt-60000).toISOString()},
                  {id:'h-1',role:'assistant',kind:'text',text:'Current Hermes reply',ts:new Date(sentAt+10000).toISOString()}],
          before:'past.0.next',after:'h-tail',has_older:true,limited:false};
        if(options.before)return {mode:'snapshot',provider:'hermes',
          events:[{id:'past.1',role:'assistant',kind:'text',text:'Older session',ts:new Date(sentAt-120000).toISOString()}],
          before:null,after:'h-tail',has_older:false,limited:false};
        return {mode:'snapshot',provider:'hermes',
          events:[{id:'h-1',role:'assistant',kind:'text',text:'Current Hermes reply',ts:new Date(sentAt+10000).toISOString()},
                  {id:'h-2',role:'assistant',kind:'text',text:'Second Hermes reply',ts:new Date(sentAt+20000).toISOString()}],
          before:null,after:'h-tail-2',has_older:false,limited:false};
      };conversationView.open()""")
    wait("reader.querySelector('[data-event-id=h-1]')!==null")
    assert js("!reader.querySelector('.conversation-older').hidden")
    js("promptInput.value='Missing Hermes prompt.';sendPrompt()")
    wait("receipts.length===1&&!promptBusy&&sentRow()?.dataset.state==='awaiting'")
    js('conversationView.refresh()')
    wait("reader.querySelector('[data-event-id=h-2]')!==null")
    assert js("!reader.querySelector('.conversation-older').hidden")
    js('clock+=60001;receiptTimers.forEach(f=>f())')
    wait("sentRow().dataset.state==='late'")
    assert 'Not recorded yet' in js('sentText()')


@pytest.mark.parametrize('case', ['no_ts', 'empty_page', 'full_cursor', 'remote'])
def test_missing_send_becomes_late_when_range_cannot_protect_it(cockpit, case):
    js, wait = send_and_pause(cockpit)
    if case == 'remote':
        js('currentAgents[0].isRemote=true')
    events_js = {
        'no_ts': "[{id:'nots',role:'assistant',kind:'text',text:'No timestamp'}]",
        'empty_page': '[]',
        'full_cursor': "[{id:'newer-1',role:'assistant',kind:'text',text:'Later reply',ts:new Date(sentAt+10000).toISOString()}]",
        'remote': "[{id:'newer-1',role:'assistant',kind:'text',text:'Later reply',ts:new Date(sentAt+10000).toISOString()}]",
    }[case]
    has_older = 'false' if case == 'full_cursor' else 'true'
    js(f"""window.sentAt=clock;window.resumeDone=false;
      OrreryConversationSource.Source.prototype.read=async()=>{{
        const page={{mode:'cursor',events:{events_js},before:'c:2:0',after:'c:2:1',has_older:{has_older}}};
        resumeDone=true;return page;
      }};scrollToEnd(60);scrollToEnd(0)""")
    wait('resumeDone===true')
    time.sleep(.1)
    js('clock+=60001;receiptTimers.forEach(f=>f())')
    wait("sentRow().dataset.state==='late'")
    assert 'Not recorded yet' in js('sentText()')
