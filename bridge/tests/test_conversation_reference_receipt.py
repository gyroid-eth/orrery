"""A quoted send must match the record Antigravity writes for the turn."""
import json
import re
import time

import pytest

from selecting import PRESS, RELEASE, add_quote
from test_conversation_review_regressions import cockpit
from test_conversation_reply import PASSAGE, ready, stage as stage_reference


def stage(js, wait, client):
    # The reader follows the pending send to the bottom. Move the referenced
    # passage back into view, just as a user would before selecting it again.
    # The synthetic Range used by stage_reference does not blur the composer.
    js("""promptInput.blur();
      document.querySelector('.conversation-scroll').dispatchEvent(new Event('pointerdown'));
      document.querySelector('[data-event-id=quote]').scrollIntoView({block:'center',behavior:'instant'});""")
    wait("""(()=>{const q=document.querySelector('[data-event-id=quote] .conversation-text').getBoundingClientRect(),
      v=document.querySelector('.conversation-scroll').getBoundingClientRect();return q.bottom>=v.top&&q.top<=v.bottom;})()""")
    time.sleep(.15)
    stage_reference(js, wait, client)


@pytest.mark.parametrize(('provider','mode'), [
    ('claude','cursor'), ('codex','cursor'), ('dsh','cursor'),
    ('hermes','snapshot'), ('antigravity','cursor'),
])
def test_quoted_send_matches_a_record_whose_reference_carries_the_turn_time(cockpit, provider, mode):
    js, wait, client = ready(cockpit)
    js("window.reader=document.querySelector('.conversation-panel:not([hidden])');")
    js("""window.clock=Date.now();window.realNow=Date.now;Date.now=()=>clock;
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.oldRecord={id:'old',kind:'text',role:'user',text:'Generated prior user',
        ts:new Date(clock-10000).toISOString()};""")
    stage(js, wait, client)
    js("promptInput.value='Generated quoted reply';sendPrompt()")
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    wait("receipts.length===1")
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    record_ts = js("new Date(Math.floor((clock+30000)/1000)*1000).toISOString().replace('.000Z','Z')")
    # Antigravity writes the turn timestamp into the reference line, while the
    # composer kept the quoted message's timestamp.  The quote and body are
    # identical; only that timestamp differs.
    record_text = re.sub(r'^(Reference: [^\n]+ · assistant · )[^\n]+',
                         lambda match: match.group(1) + record_ts, sent, count=1, flags=re.M)
    assert record_text != sent
    js("window.quoteRecord={id:'quote-record',kind:'text',role:'user',text:"
       + json.dumps(record_text) + ",ts:" + json.dumps(record_ts) + "};"
       "OrreryConversationSource.Source.prototype.read=async(name)=>({agent:name,provider:"+json.dumps(provider)+",mode:"+json.dumps(mode)+","
       "events:[oldRecord,quoteRecord],after:'tail'});conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=quote-record]')!==null")
    time.sleep(.2)
    label = js("reader.querySelector('.conversation-submission')?.textContent||''")
    print('receipt:', label)
    assert 'Record not matched' not in label
    assert js("reader.querySelectorAll('.conversation-submission').length") == 0


def test_two_quoted_sends_match_two_records_in_order(cockpit):
    js, wait, client = ready(cockpit)
    js("window.reader=document.querySelector('.conversation-panel:not([hidden])');")
    js("""window.clock=Date.now();window.realNow=Date.now;Date.now=()=>clock;
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.oldRecord={id:'old',kind:'text',role:'user',text:'Generated prior user',
        ts:new Date(clock-10000).toISOString()};""")
    stage(js, wait, client)
    for count in (1, 2):
        if count == 2:
            # The composer clears its reference after a send; stage it again.
            stage(js, wait, client)
        js("promptInput.value='Generated quoted reply';sendPrompt()")
        wait("receipts.length===" + str(count))
    assert js("reader.querySelectorAll('.conversation-submission').length") == 2
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    for number in (1, 2):
        record_ts = js("new Date(Math.floor((clock+30000+"+str(number)+"000)/1000)*1000).toISOString().replace('.000Z','Z')")
        record_text = re.sub(r'^(Reference: [^\n]+ · assistant · )[^\n]+',
                             lambda match: match.group(1) + record_ts, sent, count=1, flags=re.M)
        js("window.quoteRecord"+str(number)+"={id:'quote-record-"+str(number)+"',kind:'text',role:'user',text:"
           + json.dumps(record_text) + ",ts:" + json.dumps(record_ts) + "};"
           "OrreryConversationSource.Source.prototype.read=async(name)=>({agent:name,provider:'antigravity',mode:'cursor',"
           "events:[oldRecord,...Array.from({length:"+str(number)+"},(_,i)=>window['quoteRecord'+(i+1)])],after:'tail-"+str(number)+"'});"
           "conversationView.refresh()")
        wait("reader.querySelector('[data-event-id=quote-record-"+str(number)+"')!==null")
        time.sleep(.2)
        assert js("reader.querySelectorAll('.conversation-submission').length") == 2 - number


def test_an_old_quote_record_cannot_consume_a_new_quoted_send(cockpit):
    js, wait, client = ready(cockpit)
    js("window.reader=document.querySelector('.conversation-panel:not([hidden])');")
    js("""window.clock=Date.now();window.realNow=Date.now;Date.now=()=>clock;
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.oldRecord={id:'old',kind:'text',role:'user',text:'Generated prior user',
        ts:new Date(clock-10000).toISOString()};""")
    stage(js, wait, client)
    js("promptInput.value='Generated quoted reply';sendPrompt()")
    wait("receipts.length===1")
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    old_ts = js("new Date(Math.floor((clock-10000)/1000)*1000).toISOString().replace('.000Z','Z')")
    old_text = re.sub(r'^(Reference: [^\n]+ · assistant · )[^\n]+',
                      lambda match: match.group(1) + old_ts, sent, count=1, flags=re.M)
    js("window.quoteRecord={id:'quote-record',kind:'text',role:'user',text:" + json.dumps(old_text)
       + ",ts:" + json.dumps(old_ts) + "};OrreryConversationSource.Source.prototype.read=async(name)=>({agent:name,provider:'antigravity',mode:'cursor',events:[oldRecord,quoteRecord],after:'tail'});conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=quote-record]')!==null")
    time.sleep(.2)
    assert js("reader.querySelectorAll('.conversation-submission').length") == 1
    assert 'Record not matched' not in js("reader.querySelector('.conversation-submission').textContent")


def _two_quoted_sends(js, wait, client, first, second):
    js("window.reader=document.querySelector('.conversation-panel:not([hidden])');")
    js("""window.clock=Date.now();window.realNow=Date.now;Date.now=()=>clock;
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.oldRecord={id:'old',kind:'text',role:'user',text:'Generated prior user',
        ts:new Date(clock-10000).toISOString()};""")
    stage(js, wait, client)
    js("promptInput.value=" + json.dumps(first) + ";sendPrompt()")
    wait("receipts.length===1")
    stage(js, wait, client)
    js("promptInput.value=" + json.dumps(second) + ";sendPrompt()")
    wait("receipts.length===2")
    assert js("reader.querySelectorAll('.conversation-submission').length") == 2
    return js("packets.find(p=>p.type==='submit-prompt').data")


def _publish_truncated_quote(js, wait, sent, reply, draft):
    record_text = sent[:sent.rfind(draft)] + reply
    record_ts = js("new Date(clock+30000).toISOString()")
    js("window.quoteRecord={id:'truncated-quote',kind:'text',role:'user',text:"
       + json.dumps(record_text) + ",truncated:true,ts:" + json.dumps(record_ts) + "};"
       "OrreryConversationSource.Source.prototype.read=async(name)=>({agent:name,provider:'antigravity',mode:'cursor',"
       "events:[oldRecord,quoteRecord],after:'truncated-tail'});conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=truncated-quote]')!==null")
    time.sleep(.2)


def test_a_truncated_quote_reply_cannot_choose_between_two_pending_sends(cockpit):
    js, wait, client = ready(cockpit)
    sent = _two_quoted_sends(js, wait, client, 'Approve release', 'Abort release')
    _publish_truncated_quote(js, wait, sent, 'A', 'Approve release')
    assert js("reader.querySelectorAll('.conversation-submission').length") == 2


def test_a_single_pending_send_is_not_consumed_by_a_short_truncated_reply(cockpit):
    js, wait, client = ready(cockpit)
    js("window.reader=document.querySelector('.conversation-panel:not([hidden])');")
    js("""window.clock=Date.now();window.realNow=Date.now;Date.now=()=>clock;
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.oldRecord={id:'old',kind:'text',role:'user',text:'Generated prior user',
        ts:new Date(clock-10000).toISOString()};""")
    stage(js, wait, client)
    js("promptInput.value='Approve release';sendPrompt()")
    wait("receipts.length===1")
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    _publish_truncated_quote(js, wait, sent, 'A', 'Approve release')
    assert js("reader.querySelectorAll('.conversation-submission').length") == 1


def test_two_pending_sends_with_a_shared_reply_prefix_are_not_consumed(cockpit):
    js, wait, client = ready(cockpit)
    sent = _two_quoted_sends(js, wait, client, 'Release alpha', 'Release beta')
    _publish_truncated_quote(js, wait, sent, 'Release ', 'Release alpha')
    assert js("reader.querySelectorAll('.conversation-submission').length") == 2


@pytest.mark.parametrize('reply_prefix', ['', 'A'])
def test_long_quote_cannot_supply_the_truncated_reply_length_floor(cockpit, reply_prefix):
    from test_conversation_inline_images import message, prepare

    passage = 'Long recorded passage. ' * 24
    js, wait, client = prepare(cockpit, [message('quote', passage)])
    js(PRESS + """window.reader=document.querySelector('.conversation-panel:not([hidden])');
      window.clock=Date.now();Date.now=()=>clock;
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.oldRecord={id:'old',kind:'text',role:'user',text:'Generated prior user',
        ts:new Date(clock-10000).toISOString()};
      const range=document.createRange();range.selectNodeContents(
        document.querySelector('[data-event-id=quote] .conversation-text'));
      getSelection().removeAllRanges();getSelection().addRange(range);
      """ + RELEASE)
    add_quote(js, wait)
    wait("!document.querySelector('.conversation-reply-reference').hidden")
    js("promptInput.value='Approve release';sendPrompt()")
    wait("receipts.length===1")
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    assert len(sent.rsplit('Approve release',1)[0].strip()) >= 256
    _publish_truncated_quote(js, wait, sent, reply_prefix, 'Approve release')
    assert js("reader.querySelectorAll('.conversation-submission').length") == 1
