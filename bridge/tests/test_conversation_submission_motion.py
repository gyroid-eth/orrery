"""C and M2 run through the real desktop composer and Reader."""
import json

import pytest

from test_conversation_reply_motion import prepare as prepare_arrival, dom_row
from test_conversation_submissions import prepare, cockpit


@pytest.mark.parametrize('with_reference', [False, True])
@pytest.mark.parametrize('cockpit', [False, 'reply-demo'], indirect=True)
def test_prompt_flies_from_real_composer_with_structured_pending_reference(cockpit, with_reference):
    js, wait, client = prepare(cockpit)
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'no-preference'}])
    js("""
      window.sendFrames=[];window.wire=[];
      const animate=Element.prototype.animate;
      Element.prototype.animate=function(frames,options){
        if(this.matches('.conversation-submission,.conversation-human[data-event-id=new]'))
          sendFrames.push({text:this.textContent,reference:!!this.querySelector('.conversation-reference-link'),
            transform:frames[0].transform, duration:options.duration,state:this.dataset.state});
        return animate.call(this,frames,options);
      };
      document.addEventListener('oc:prompt-sending',e=>wire.push(e.detail));
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')
          window.finishPrompt=()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'});
        return true;
      };
      window.draft='Confirm the chart with Fixture Person.';
    """)
    if with_reference:
        js("""readerReply.add({agent:'ReviewFixture',role:'assistant',eventId:'old',text:'Fixture Person checked the labels.',
          ts:'2026-11-24T01:00:00Z',isCurrent:()=>true});""")
    js("promptInput.value=draft;void sendPrompt()")
    wait("wire.length===1")
    assert js("wire[0].origin.width>0 && Number.isFinite(wire[0].origin.top)")
    assert js("sendFrames.length")==1
    [flight] = js("sendFrames")
    assert flight['transform'].startswith('translate(') and flight['duration']==610
    assert flight['reference']==with_reference and flight['state']=='sending'
    assert all(mark not in flight['text'] for mark in ('Reference:', 'Recorded message:', '> '))
    if js("OrreryDemo.on"):
        assert 'Fixture Person' not in flight['text'] and '*' in flight['text']
    assert js("wire[0].text.startsWith('Reference: ')")==with_reference
    js("""window.pendingRow=reader.querySelector('.conversation-submission');
      const flight=pendingRow.getAnimations()[0];flight.currentTime=120;flight.updatePlaybackRate(.05);
      window.newRecord.text=wire[0].text;finishPrompt();""")
    wait("receipts.length===1")
    assert js("pendingRow===reader.querySelector('.conversation-submission')&&pendingRow.dataset.state==='awaiting'")
    js("turnDone=true;conversationView.refresh()")
    wait(f"Boolean({dom_row('new')})")
    assert js("!pendingRow.isConnected")
    assert js(f"Boolean({dom_row('new')}.querySelector('.conversation-reference-link'))")==with_reference
    assert js(f"!{dom_row('new')}.textContent.includes('Recorded message:')")
    assert js("sendFrames.length===2 && sendFrames[1].duration<610")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)")==js("[wire[0].text]")
    assert js("packets.filter(p=>p.type==='input')")==[]


def prepare_early_record(cockpit, provider='codex', motion='no-preference'):
    """A conversation longer than the Reader whose sends wait for finishPrompt()."""
    js, wait, client = prepare(cockpit, provider)
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':motion}])
    js("""
      window.filler=Array.from({length:30},(_,i)=>({id:'fill'+i,kind:'text',role:'assistant',
        text:'Generated earlier line '+i,ts:new Date(clock-9000+i).toISOString()}));
      window.page=[];const read=OrreryConversationSource.Source.prototype.read;
      OrreryConversationSource.Source.prototype.read=async function(...args){
        const result=await read.apply(this,args);
        return {...result,events:[oldRecord,...filler,...page]};
      };
      conversationView.refresh();
    """)
    wait("reader.querySelector('[data-event-id=fill29]')!==null")
    js("""
      window.scroller=reader.querySelector('.conversation-scroll');scroller.scrollTop=scroller.scrollHeight;
      window.rows=()=>[...reader.querySelectorAll('.conversation-submission,.conversation-human[data-event-id=new]')]
        .filter(row=>row.getClientRects().length);
      const place=node=>{let y=0;for(;node;node=node.offsetParent)y+=node.offsetTop;return y;};
      // Laid-out places: a flight moves the paint, not the row's place.
      window.inView=row=>{const top=place(row)-scroller.scrollTop,start=place(scroller);
        return top>=start-1&&top+row.offsetHeight<=start+scroller.clientHeight+1;};
      window.frames=[];window.watching=true;
      const look=()=>{const shown=rows();if(frames.length||shown.length)
          frames.push({count:shown.length,seen:shown.some(inView),opacity:Math.min(...shown.map(row=>+getComputedStyle(row).opacity))});
        if(watching)requestAnimationFrame(look);};
      requestAnimationFrame(look);
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')
          window.finishPrompt=status=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status});
        return true;
      };
      promptInput.value=sentText;void sendPrompt();
    """)
    wait("Boolean(window.finishPrompt)&&rows().length===1")
    return js, wait, client


@pytest.mark.parametrize('provider', ['codex', 'claude', 'dsh', 'hermes', 'antigravity'])
@pytest.mark.parametrize('outcome', ['accepted', 'refused'])
def test_a_record_before_the_receipt_takes_the_place_of_the_sending_row(cockpit, provider, outcome):
    js, wait, client = prepare_early_record(cockpit, provider)
    wait("rows()[0].getAnimations().every(animation=>animation.playState==='finished')")
    js("window.settled=frames.length;page=[newRecord];conversationView.refresh()")
    wait(f"Boolean({dom_row('new')})")
    wait("frames.length>settled+20")
    js("window.acked=frames.length;finishPrompt(%s)" % json.dumps(outcome))
    if outcome == 'accepted':
        wait("receipts.length===1")
    wait("frames.length>acked+40")
    js("watching=false")
    # One row in every painted frame, inside the Reader, and never faded in again.
    assert js("[...new Set(frames.map(frame=>frame.count))]") == [1]
    assert js("frames.every(frame=>frame.seen)")
    assert js("Math.min(...frames.slice(settled).map(frame=>frame.opacity))") == 1
    assert js("rows()[0]===" + dom_row('new'))


def test_a_record_that_lands_during_the_flight_continues_it(cockpit):
    js, wait, client = prepare_early_record(cockpit)
    js("""const flight=rows()[0].getAnimations()[0];flight.currentTime=120;flight.updatePlaybackRate(.05);
      page=[newRecord];conversationView.refresh();""")
    wait(f"Boolean({dom_row('new')})")
    assert js("rows().length") == 1
    [duration] = js(f"{dom_row('new')}.getAnimations().map(a=>a.effect.getTiming().duration)")
    assert 0 < duration < 610


@pytest.mark.parametrize('provider', ['claude', 'hermes'])
@pytest.mark.parametrize('receipt_first', [False, True])
@pytest.mark.parametrize('at', [120, 500])
def test_the_record_starts_where_the_sending_row_was_painted(cockpit, provider, receipt_first, at):
    """In flight and almost at rest: the place on screen never jumps."""
    js, wait, client = prepare_early_record(cockpit, provider)
    if receipt_first:
        js("finishPrompt('accepted')")
        wait("receipts.length===1")
    js("""
      window.painted=row=>{const box=row.getBoundingClientRect();return [box.top,box.right];};
      const [flight]=rows()[0].getAnimations();
      flight.pause();flight.currentTime=%s;flight.updatePlaybackRate(.0001);flight.play();
      const animate=Element.prototype.animate;
      Element.prototype.animate=function(frames,options){
        const animation=animate.call(this,frames,options);
        if(this.matches('[data-event-id=new]'))animation.pause();
        return animation;
      };
    """ % at)
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    # Measure as the page is handed over; the Reader may scroll before that.
    js("""const readPage=OrreryConversationSource.Source.prototype.read;
      OrreryConversationSource.Source.prototype.read=async function(...args){
        const result=await readPage.apply(this,args);
        if(!reader.querySelector('[data-event-id=new]'))window.before=painted(rows()[0]);
        return result;
      };
      page=[newRecord];conversationView.refresh();""")
    wait(f"Boolean({dom_row('new')})")
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    before, after = js("[before,painted(rows()[0])]")
    assert js("rows()[0]===" + dom_row('new'))
    assert after == pytest.approx(before, abs=2)


@pytest.mark.parametrize('change', ["text:'Another prompt'", "ts:new Date(clock-5000).toISOString()"])
def test_another_record_during_a_send_leaves_the_sending_row(cockpit, change):
    js, wait, client = prepare_early_record(cockpit)
    js("page=[{...newRecord,%s}];conversationView.refresh()" % change)
    wait(f"Boolean({dom_row('new')})")
    assert js("reader.querySelectorAll('.conversation-submission[data-state=sending]').length") == 1


@pytest.mark.parametrize('cockpit', [False, 'reply-demo'], indirect=True)
def test_a_prompt_from_elsewhere_moves_the_same_in_demo(cockpit):
    js, wait, client = prepare(cockpit)
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'no-preference'}])
    js("""
      window.arrivals=[];window.painted=[];
      const animate=Element.prototype.animate;
      Element.prototype.animate=function(frames,options){
        if(this.matches('.conversation-human[data-event-id=new]')){
          arrivals.push(options.duration);
          const row=this;let left=4;
          const look=()=>{painted.push(row.textContent);if(--left)requestAnimationFrame(look);};
          requestAnimationFrame(look);
        }
        return animate.call(this,frames,options);
      };
      newRecord.text='Typed in the terminal for Fixture Person.';turnDone=true;conversationView.refresh();
    """)
    wait("painted.length===4")
    assert js("arrivals.length")==1
    shown=js("painted")
    if js("OrreryDemo.on"):
        assert all('Fixture Person' not in text and '*' in text for text in shown)
    else:
        assert all('Fixture Person' in text for text in shown)


@pytest.mark.parametrize('reduced', [False, True])
@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_mail_showing_sender_arrow_recipients_and_subject_is_live_only(cockpit, reduced):
    js, wait, client = prepare_arrival(cockpit,'snapshot')
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion',
        'value':'reduce' if reduced else 'no-preference'}])
    wait("OrreryDemo.on")
    message=dict(id='mail-arrival',kind='mail',role='assistant',text='',mail=[
        dict(direction='sent',importance='high',recipients=['ArchiveFixture','ChartFixture'],
             subject='Review by Fixture Person keeps the chart clear.',body='Checked',coverage='complete')])
    js("""
      window.mailFrames=[];const base=Element.prototype.animate;
      Element.prototype.animate=function(frames,options){
        if(this.closest('.conversation-mail'))mailFrames.push({
          kind:this.className,delay:options.delay,text:this.textContent,
          complete:this.closest('.conversation-mail')?.textContent});
        return base.call(this,frames,options);
      };
      window.mailArrival="""+json.dumps(message)+""";
      replyPage=[{...mailArrival,ts:new Date().toISOString()}];conversationView.refresh();
    """)
    wait(f"Boolean({dom_row('mail-arrival')})")
    effects = js('mailFrames')
    if reduced:
        assert not effects
    else:
        by_kind = {effect['kind']:effect for effect in effects}
        assert next(effect['delay'] for effect in effects if 'conversation-mail-sender' in effect['kind']) == 0
        assert by_kind['conversation-mail-arrow']['delay'] == 85
        assert {effect['delay'] for effect in effects if 'conversation-mail-peer' in effect['kind'] and
                'conversation-mail-sender' not in effect['kind']} == {170}
        assert [effect['delay'] for effect in effects if effect['kind']=='conversation-mail-arrival-word'] == [245,315,385,455]
        assert all('Fixture Person' not in effect['complete'] for effect in effects)
        assert '*' in by_kind['conversation-mail-subject']['text']
    js('conversationView.refresh()')
    assert js('mailFrames.length')==len(effects)


def test_reduced_motion_keeps_the_structured_receipt_without_a_flight(cockpit):
    js, wait, client = prepare(cockpit)
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'reduce'}])
    js("""readerReply.add({agent:'ReviewFixture',role:'assistant',eventId:'old',
      text:'These labels are readable.',isCurrent:()=>true});
      promptInput.value='Confirm the chart.';sendPrompt();""")
    wait("Boolean(reader.querySelector('.conversation-submission .conversation-reference-link'))")
    assert js("reader.querySelector('.conversation-submission').getAnimations({subtree:true}).length")==0
    assert js("reader.querySelector('.conversation-submission-text').textContent")=='Confirm the chart.'
