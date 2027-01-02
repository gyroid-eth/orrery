"""Quoting several messages in one reply: staging, the sent text, matching and the Reader."""
import base64
import json
from pathlib import Path
import subprocess

import pytest

from page_reload import reload_page
from selecting import add_quote
from test_conversation_inline_images import message, prepare
from test_conversation_review_regressions import cockpit
from test_voice_fold import VOICE_STUBS

BRIDGE = Path(__file__).resolve().parents[1]
FIRST, SECOND, THIRD = 'The cache grows with open files.', 'The first read takes 200 ms.', 'Two windows are not covered.'
AT = '2026-11-01T04:00:00Z'
SENT = (f'Reference: ReviewFixture · assistant · {AT}\nRecorded message: one\n> {FIRST}\n\n'
        'Comment on quote 1:\nHow much per file?\n\n'
        f'Reference: ReviewFixture · assistant · {AT}\nRecorded message: one\n> {SECOND}\n\n'
        f'Reference: ReviewFixture · assistant · {AT}\nRecorded message: two\n> {THIRD}\n\n'
        'Comment on quote 3:\nAdd this case.\n\nMessage:\nGo ahead.')


def run_node(script):
    source = 'const window={};\n' + (BRIDGE / 'conversation_reply.js').read_text()
    result = subprocess.run(['node', '-e', "const assert=require('node:assert/strict');\n" + source
                             + '\nconst sent=' + json.dumps(SENT) + ',R=window.OrreryConversationReply;\n' + script],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_sent_text_reads_back_and_matches_its_record():
    run_node(r"""
    const {quotes,message}=R.sections(sent);
    assert.deepEqual(quotes.map(q=>[q.id,q.note]),[['one','How much per file?'],['one',''],['two','Add this case.']]);
    assert.equal(message,'Go ahead.');
    // Antigravity rewrites header times, and a record may use other line ends.
    assert.ok(R.matches(sent,sent.replaceAll('T04:','T09:').replaceAll('\n','\r\n')));
    for(const [from,to] of [['Go ahead.','Stop.'],['How much per file?','Why?'],['takes 200 ms','takes 300 ms'],
      ['message: two','message: three'],['Comment on quote 3:\nAdd this case.\n\n','']])
      assert.ok(!R.matches(sent,sent.replace(from,to)),from);
    // An older Reader sees the first quote as a card and the rest as the reply.
    assert.equal(R.parse(sent).id,'one');
    assert.ok(R.parse(sent).reply.includes('Two windows are not covered.'));
    """)


def test_one_quote_with_a_pasted_reference_stays_one_quote():
    run_node(r"""
    const block='Reference: Fixture · assistant\nRecorded message: one\n> Quoted\n\n';
    assert.equal(R.sections(block+'Plain reply'),null);
    assert.equal(R.sections(block+block+'Pasted above'),null);
    assert.equal(R.sections(block+'Message:\nPlain reply'),null);
    assert.ok(R.matches(block+'Plain reply',block+'Plain reply'));
    // A comment on a single quote is shown as its comment.
    const noted=R.sections(block+'Comment on quote 1:\nWhy?\n\nMessage:\nGo ahead.');
    assert.deepEqual([noted.quotes.map(q=>q.note),noted.message],[['Why?'],'Go ahead.']);
    // Without a message the text ends at the last comment or quote.
    const alone=block+'Comment on quote 1:\nWhy?',two=alone+'\n\n'+block.trimEnd();
    for(const text of [alone,two]){
      assert.deepEqual([R.sections(text).quotes[0].note,R.sections(text).message],['Why?','']);
      assert.ok(R.matches(text,text+'\n'));assert.ok(!R.matches(text,text.replace('Why?','How?')));
    }
    assert.equal(R.sections(two).quotes.length,2);
    """)


@pytest.fixture
def reader(cockpit):
    js, wait, client = prepare(cockpit, [message('one', FIRST + '\n\n' + SECOND), message('two', THIRD)])

    def quote(event, text, note=''):
        # A real drag: the composer has the focus after the first quote.
        x, y, end_x, _ = js("""(()=>{const walk=document.createTreeWalker(
            document.querySelector('[data-event-id=%s] .conversation-text'),NodeFilter.SHOW_TEXT);
          let node;while(node=walk.nextNode()){const at=node.textContent.indexOf(%s);if(at<0)continue;
            const range=document.createRange();range.setStart(node,at);range.setEnd(node,at+%d);
            const box=range.getBoundingClientRect(),y=box.top+box.height/2;return [box.left+1,y,box.right-1,y];}
          throw Error('passage not found');})()""" % (event, json.dumps(text), len(text)))
        def mouse(kind, x, buttons):
            client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', buttons=buttons, clickCount=1)
        mouse('mousePressed', x, 1)
        for step in range(1, 9):
            mouse('mouseMoved', x + (end_x - x) * step / 8, 1)
        mouse('mouseReleased', end_x, 0)
        add_quote(js, wait, note)

    return js, wait, quote


NOTES = "[...document.querySelectorAll('.conversation-reply-note')]"


def comment(js, index, text):
    js(f"(()=>{{const box={NOTES}[{index}].querySelector('textarea');box.value={json.dumps(text)};"
       "box.dispatchEvent(new Event('input',{bubbles:true}))})()")


def stage_three(js, wait, quote):
    quote('one', FIRST, 'How much per file?')
    quote('one', SECOND)
    quote('two', THIRD, 'Add this case.')
    assert js(NOTES + ".map(n=>n.querySelector('blockquote').textContent)") == [FIRST, SECOND, THIRD]


def test_quotes_stack_and_leave_in_one_send(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("packets.length=0;promptInput.value='Go ahead.';sendPrompt()")
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)") == [SENT]
    wait("!readerReply.hasReference&&promptInput.value===''")
    # The bubble shown before the record arrives already has every quote.
    wait("document.querySelectorAll('.conversation-submission .conversation-reference-link').length===3")
    assert js("[...document.querySelectorAll('.conversation-submission .conversation-reference-note')].map(n=>n.textContent)") == [
        'How much per file?', 'Add this case.']
    assert js("document.querySelector('.conversation-submission .conversation-submission-text').textContent") == 'Go ahead.'


def test_a_refused_send_keeps_every_quote_and_comment(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("""window.refusals=0;send=p=>{if(p.type==='submit-prompt')queueMicrotask(()=>{refusals++;
      handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'refused'});});return true};
      promptInput.value='Go ahead.';sendPrompt()""")
    wait('refusals===1&&!promptBusy')
    assert js("readerReply.compose(promptInput.value)") == SENT
    assert js(NOTES + '.length') == 3


NO_MESSAGE = SENT.removesuffix('\n\nMessage:\nGo ahead.')
READY = "[promptSendBtn.disabled,promptSendBtn.hasAttribute('data-ready')]"
SENDS = "packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)"


@pytest.mark.parametrize('how', ['button', 'enter'])
def test_comments_leave_without_a_message(reader, how):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("packets.length=0;currentAgents[0].running=true;currentAgents[0].act_state='work';promptCard.refresh()")
    # An agent at work gets the comments; the button does not turn into Stop.
    assert js(READY) == [False, True] and js('promptSendBtn.title') != 'Stop agent (Esc)'
    enter = "promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true,repeat:%s}))"
    if how == 'enter':
        js(enter % 'true')   # still held from adding the last comment
        assert js(SENDS) == [] and not js('promptBusy')
    js('promptSendBtn.click()' if how == 'button' else enter % 'false')
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert js(SENDS) == [NO_MESSAGE]
    wait('!readerReply.hasReference&&!promptBusy')
    assert js(NOTES + '.length') == 0
    wait("!document.querySelector('.conversation-quote-marks')")
    # The bubble names each quote and its comment.
    wait("document.querySelectorAll('.conversation-submission .conversation-reference-link').length===3")
    assert js("[...document.querySelectorAll('.conversation-submission .conversation-reference-note')].map(n=>n.textContent)") == [
        'How much per file?', 'Add this case.']


def test_comments_refused_without_a_message_stay(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("""window.refusals=0;send=p=>{if(p.type==='submit-prompt')queueMicrotask(()=>{refusals++;
      handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'refused'});});return true};promptSendBtn.click()""")
    wait('refusals===1&&!promptBusy')
    assert js(NOTES + ".map(n=>n.querySelector('textarea').value)") == ['How much per file?', '', 'Add this case.']
    assert js(READY) == [False, True]


def test_comments_alone_do_not_answer_a_question_in_the_terminal(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("""packets.length=0;window.answers=[];readerApproval={...readerApproval,question:()=>({}),
      answerDraft:(target,text)=>{answers.push(text);return Promise.resolve('accepted')}};promptSendBtn.click()""")
    wait('!promptBusy')
    assert js('answers') == [] and js(SENDS) == []
    assert js(NOTES + ".map(n=>n.querySelector('textarea').value)") == ['How much per file?', '', 'Add this case.']


@pytest.mark.parametrize('quotes', [0, 1, 2])
def test_nothing_leaves_without_a_message_or_a_comment(reader, quotes):
    js, wait, quote = reader
    for event, text in [('one', FIRST), ('two', THIRD)][:quotes]:
        quote(event, text)
    js('packets.length=0')
    assert js(READY) == [True, False]
    js("sendPrompt({fromEnter:true});sendPrompt({fromSendButton:true})")
    assert js(SENDS) == [] and not js('promptBusy') and js('readerReply.hasReference') == bool(quotes)


def test_removing_quotes_returns_to_the_single_quote_text(reader):
    js, wait, quote = reader
    quote('one', FIRST)
    quote('two', THIRD)
    js(NOTES + "[0].querySelector('.conversation-reply-remove').click()")
    assert js(NOTES + ".map(n=>n.querySelector('.conversation-reply-chip').textContent)") == ['1 · ' + THIRD]
    assert js("readerReply.compose('Yes')") == (
        f'Reference: ReviewFixture · assistant · {AT}\nRecorded message: two\n> {THIRD}\n\nYes')
    # A comment already written is not thrown away with the other quote.
    quote('one', FIRST)
    comment(js, 0, 'Keep this.')
    js(NOTES + "[1].querySelector('.conversation-reply-remove').click()")
    assert js(NOTES + ".map(n=>n.querySelector('textarea').value)") == ['Keep this.']
    js(NOTES + "[0].querySelector('.conversation-reply-remove').click()")
    assert not js('readerReply.hasReference')


def fill_quotes(js, count, width=0):
    assert js("""(()=>{
      for(let i=readerReply.messages.length;i<%d;i++){
        if(!readerReply.add({agent:'ReviewFixture',eventId:i===%d?'two':'one',role:'assistant',ts:'',
          kind:'text',text:('Passage '+i).padEnd(%d,'文'),isCurrent:()=>true}))return false;
      }
      return true;
    })()""" % (count, count-1, width))


def test_limits_and_duplicates_keep_the_existing_quotes(reader):
    js, wait, quote = reader
    add = ("readerReply.add({agent:'ReviewFixture',eventId:'one',role:'assistant',ts:'',kind:%s,"
           "text:%s,isCurrent:()=>true},()=>{})")
    quote('one', FIRST)
    assert not js(add % ("'text'", json.dumps(FIRST)))
    assert not js(add % ("'text'", "'x'.repeat(8193)"))
    assert '8,192 characters' in js('toastEl.textContent')
    assert js(NOTES + ".map(n=>n.querySelector('blockquote').textContent)") == [FIRST]
    assert js(add % ("'text'", "'x'.repeat(8192)"))
    fill_quotes(js, 9)
    assert js(NOTES + '.length') == 9
    fill_quotes(js, 256)
    assert not js(add % ("'text'", "'One too many'"))
    assert '256' in js('toastEl.textContent')
    assert not js(add % ("'file'", "'report.md'"))
    assert js(NOTES + '.length') == 256
    assert js("(()=>{const c=document.querySelector('.conversation-reply-reference:not([hidden])');"
              "return c.scrollHeight>c.clientHeight&&c.scrollTop>0})()")
    comment(js, 255, 'Check the last one.')
    js("packets.length=0;promptInput.value='a'.repeat(65536-readerReply.compose('').length);sendPrompt()")
    wait(SENDS + '.length===1&&!promptBusy')
    assert js(SENDS + '[0].length') == 65536
    assert js("OrreryConversationReply.sections("+SENDS+"[0]).quotes.at(-1).note") == 'Check the last one.'
    wait("document.querySelectorAll('.conversation-submission .conversation-reference-link').length===256")
    js("document.querySelectorAll('.conversation-submission .conversation-reference-link')[255].click()")
    wait("document.querySelector('[data-event-id=two]').classList.contains('conversation-reference-target')")


@pytest.mark.parametrize('count', [8, 100])
def test_typing_keeps_the_quote_rows_and_draft(reader, cockpit, count):
    js, wait, _ = reader
    fill_quotes(js, count)
    js("window.keptRows="+NOTES)
    elapsed = js("""(()=>{
      const start=performance.now();
      for(let i=0;i<50;i++){
        promptInput.value+='a';promptInput.dispatchEvent(new Event('input',{bubbles:true}));
        void promptInput.offsetHeight;
      }
      return performance.now()-start;
    })()""")
    print('quotes', count, '50 inputs ms', elapsed)
    comment(js, count-1, 'Keep this.')
    assert js(NOTES + '.every((row,i)=>row===keptRows[i])')
    assert js('localStorage.getItem(PROMPT_DRAFT_KEY)') == 'a'*50
    js("conversationView.close();conversationView.open()")
    wait("document.querySelector('[data-event-id=two]')!==null")
    assert js(NOTES + '.length') == count
    assert js("readerReply.messages.at(-1).comment") == 'Keep this.'
    # Only the shared text draft survives a page reload.
    client = cockpit[2]
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    reload_page(client, "typeof promptInput!=='undefined'&&promptInput")
    assert js('promptInput.value') == 'a'*50


def test_quotes_with_a_document_note_keep_the_original(reader):
    js, wait, _ = reader
    js("Object.assign(currentAgents[0],{running:true,act_state:'wait'});pinDeck.refresh()")
    wait("pinDeck.enabled()")
    assert js("""pinDeck.add({agent:activeSession(),kind:'document',path:'guide.md',text:'Section',
        documentToken:'guide.md',comment:'Review',isCurrent:()=>true},null,{append:true})""")
    fill_quotes(js, 9)
    comment(js, 8, 'Compare.')
    js("packets.length=0;promptInput.value='Together';sendPrompt()")
    wait(SENDS + '.length===1&&!promptBusy')
    wire, = js(SENDS)
    assert wire.count('Recorded message: ') == 9
    wait("document.querySelectorAll('.conversation-submission .sent-notes b').length===10")
    js("document.querySelector('.conversation-submission .sent-notes summary').click()")
    assert js("document.querySelector('.sent-notes details[open] div').textContent") == wire


def test_large_quoted_reply_reads_back_from_the_recorded_attachment(reader, tmp_path):
    from conversation_preview import ReferenceStore
    from mobile_attachment_store import store

    js, wait, _ = reader
    fill_quotes(js, 9, 7500)
    comment(js, 8, 'Check the last one.')
    expected = js("promptInput.value='文'.repeat(131072-readerReply.compose('').length);readerReply.compose(promptInput.value)")
    assert len(expected) == 131072 and len(expected.encode()) > 262144
    saved = Path(store(tmp_path, 'file', 'txt', expected.encode(), label='orrery-conversation-quotes.txt'))
    path = './' + saved.relative_to(tmp_path).as_posix()
    js("""window.uploads=[];const quoteFetch=window.fetch;
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return quoteFetch(url,options);
        uploads.push(JSON.parse(options.body));return Promise.resolve(Response.json({path:%s}));
      };
      packets.length=0;sendPrompt()""" % json.dumps(path))
    wait('!promptBusy')
    upload, = js('uploads')
    assert upload['label'] == 'orrery-conversation-quotes.txt'
    assert base64.b64decode(upload['data']) == saved.read_bytes()
    wire, = js(SENDS)
    assert path in wire and len(wire.encode()) < 4096
    wait("document.querySelectorAll('.conversation-submission .conversation-reference-link').length===9")
    event = {**message('record', wire, truncated=False), 'role': 'user'}
    event['ts'] = js("new Date(Date.now()+1000).toISOString()")
    ReferenceStore().decorate_attachments({}, None, event, b'', tmp_path)
    assert event['input_display_text'] == expected and not event.get('references')
    js("inlineEvents.push("+json.dumps(event, ensure_ascii=False)+");conversationView.refresh()")
    wait("document.querySelectorAll('[data-event-id=record] .conversation-reference-link').length===9")
    wait("!document.querySelector('.conversation-submission')")
    js("document.querySelectorAll('[data-event-id=record] .conversation-reference-link')[8].click()")
    wait("document.querySelector('[data-event-id=two]').classList.contains('conversation-reference-target')")


@pytest.mark.parametrize('count,size', [(7, 65537), (8, 65536), (8, 65537)])
def test_quote_file_needs_a_free_attachment_slot_before_any_upload(reader, count, size):
    js, wait, _ = reader
    js("""window.uploads=[];const quoteFetch=window.fetch;
      const ref=i=>'./.orrery-input-files/'+String(i).padStart(32,'0')+'.txt';
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return quoteFetch(url,options);
        const i=uploads.push(JSON.parse(options.body).label);
        return Promise.resolve(Response.json({path:ref(i)}));
      };
      const files=Array.from({length:%d},(_,i)=>{
        const name=i+'.txt';return {name,kind:'file',extension:'txt',file:new File(['abc'],name)};
      });
      for(const [i,attachments] of [files.slice(0,4),files.slice(4)].entries())
        readerReply.add({agent:'ReviewFixture',eventId:'one',kind:'text',role:'assistant',text:'Quote '+i,
          isCurrent:()=>true,comment:'Keep this.',attachments});
    """ % count)
    assert js('readerReply.noteAttachmentEntries.length') == count
    fill_quotes(js, 10, 7900)
    js(r"""const saved=new Map(files.map((file,i)=>[file,ref(i+1)]));
      const wire=readerReply.compose('x',saved)+'\n\n'+[...saved.values()].join('\n');
      promptInput.value='x'.repeat(%d-wire.length+1);window.draft=promptInput.value;
      packets.length=0;sendPrompt()""" % size)
    wait('!promptBusy')
    if count == 8 and size > 65536:
        assert js('uploads') == [] and js(SENDS) == []
        assert '7 attachments' in js('toastEl.textContent')
        assert js('promptInput.value===window.draft&&readerReply.messages.length===10')
        assert js('readerReply.messages[0].comment') == 'Keep this.'
        assert js('readerReply.noteAttachmentEntries.length') == 8
    else:
        sent, = js(SENDS)
        assert len(sent.split('\n\n')[-1].splitlines()) == 8
        assert js('uploads.length') == 8
        if count == 7:
            assert js('uploads.at(-1)') == 'orrery-conversation-quotes.txt'
        else:
            assert len(sent) == size and sent.startswith('Reference: ')


def test_quote_headers_and_comments_count_towards_the_limit(reader):
    js, wait, _ = reader
    fill_quotes(js, 15, 8192)
    assert not js("""readerReply.add({agent:'ReviewFixture',eventId:'two',role:'assistant',ts:'',
        kind:'text',text:'x'.repeat(8192),isCurrent:()=>true})""")
    assert js(NOTES + '.length') == 15
    comment(js, 14, 'Keep this.')
    js("packets.length=0;promptInput.value='y'.repeat(8192);sendPrompt()")
    wait('!promptBusy')
    assert js(SENDS) == []
    assert '131,072' in js('toastEl.textContent')
    assert js("readerReply.messages.at(-1).comment") == 'Keep this.'
    assert js("promptInput.value.length") == 8192


def test_quoted_switch_checks_the_request_before_clearing_the_draft(reader):
    from test_model_switch_browser import SETUP

    js, wait, _ = reader
    js(SETUP)
    js("pick()")
    wait("said().startsWith('Next gpt-6.2-sol Last 32')")
    fill_quotes(js, 8)
    # The message fits in 64 KiB. The model selection and JSON encoding push it over.
    js("type('文'.repeat(Math.floor((65536-new TextEncoder().encode(readerReply.compose('')).length)/3)));"
       "sendPrompt({fromSendButton:true});0")
    assert js("readerReply.messages.length===8&&promptInput.value.length>0&&S.length===1")
    assert 'too long for a model switch' in js('toastEl.textContent')


def test_remote_quoted_reply_checks_utf8_before_sending(reader):
    js, wait, _ = reader
    fill_quotes(js, 8)
    js("""window.requests=[];const quoteFetch=window.fetch;
      window.fetch=(url,options)=>{
        if(String(url).endsWith('/view/terminal/commit')){
          requests.push(JSON.parse(options.body).text);return Promise.resolve(Response.json({ok:true,state:'accepted'}));
        }
        return quoteFetch(url,options);
      };
      openRemoteAgentTab({name:'PeerFixture',program:'codex',running:true,history_binding:'bound'},
        {slug:'node-b',name:'node-b'});
      const prefix=new TextEncoder().encode(readerReply.compose('文')).length;
      promptInput.value='文'+'a'.repeat(4097-prefix);sendPrompt()""")
    wait('!promptBusy')
    assert js('requests') == []
    assert '4,096' in js('toastEl.textContent')
    assert js(NOTES + '.length') == 8
    js("promptInput.value=promptInput.value.slice(0,-1);sendPrompt()")
    wait('!promptBusy')
    sent, = js('requests')
    assert len(sent.encode()) == 4096 and sent.count('Recorded message: ') == 8


SUBMITS = "packets.filter(p=>p.type==='submit-prompt').map(p=>[p.paneId,p.data])"


def add_other_agent(js):
    # An agent without `running` counts as stopped until the 3s roster poll answers.
    js("currentAgents[0].running=true;currentAgents.push({name:'OtherFixture',running:true,program:'codex'});"
       "createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});setActive('%901')")


def test_an_unknown_result_does_not_send_the_quotes_twice(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("""packets.length=0;send=p=>{packets.push(p);if(p.type==='submit-prompt')queueMicrotask(()=>
      handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'unknown'}));return true};
      promptInput.value='Go ahead.';sendPrompt()""")
    wait('Boolean(unconfirmedSend)&&!promptBusy')
    # Sending by reflex is stopped, and the draft with its quotes stays.
    js('sendPrompt()')
    js('new Promise(resolve=>setTimeout(resolve,200))')
    assert js(SUBMITS) == [['%901', SENT]]
    assert js("readerReply.compose(promptInput.value)") == SENT
    # Back to draft sends nothing; the next ordinary Send does, once, with the quotes.
    js('promptUnconfirmedAgain.click()')
    js('new Promise(resolve=>setTimeout(resolve,200))')
    assert js(SUBMITS) == [['%901', SENT]] and js(NOTES + '.length') == 3
    js('sendPrompt()')
    wait(SUBMITS + '.length===2&&!promptBusy')
    assert js(SUBMITS + '[1]') == ['%901', SENT]


def test_quotes_go_only_to_the_selected_recipient(reader):
    js, wait, quote = reader
    add_other_agent(js)
    stage_three(js, wait, quote)
    js("setActive('%902');packets.length=0;promptInput.value='Go ahead.';sendPrompt()")
    wait(SUBMITS + ".length===1&&!promptBusy")
    # As with one quote, the text names who was quoted, not who receives it.
    assert js(SUBMITS) == [['%902', SENT]]
    wait('!readerReply.hasReference')
    js("setActive('%901');promptInput.value='Next.';sendPrompt()")
    wait(SUBMITS + ".length===2")
    assert js(SUBMITS + '[1]') == ['%901', 'Next.']


def test_switching_agents_during_a_send_does_not_redirect_the_quotes(reader):
    js, wait, quote = reader
    add_other_agent(js)
    stage_three(js, wait, quote)
    js("""packets.length=0;send=p=>{packets.push(p);if(p.type==='submit-prompt')window.answer=()=>
      handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'});return true};
      promptInput.value='Go ahead.';void sendPrompt()""")
    wait("typeof answer==='function'")
    assert js('[promptBusy,composerAcks.size]') == [True, 1]   # still waiting for the answer
    js("setActive('%902');answer()")
    wait('!promptBusy')
    assert js(SUBMITS) == [['%901', SENT]]


def test_a_replaced_recipient_of_the_same_name_does_not_get_the_quotes(reader):
    js, wait, quote = reader
    add_other_agent(js)
    js("Object.assign(currentAgents[1],{created:1,mail_instance_id:'m',mail_agent_id:7})")
    stage_three(js, wait, quote)
    js("""promptRecipients.set(['OtherFixture']);promptInput.value='Go ahead.';packets.length=0;
      currentAgents=currentAgents.map(a=>a.name==='OtherFixture'?{...a,created:2,mail_agent_id:8}:a);sendPrompt()""")
    wait('!promptBusy')
    assert js(SUBMITS) == []
    assert js("readerReply.compose(promptInput.value)") == SENT


@pytest.mark.parametrize('changed', [False, True])
def test_several_recipients_check_each_quoted_agent_among_them(reader, changed):
    js, wait, quote = reader
    add_other_agent(js)
    quote('one', FIRST)
    assert js("window.otherCurrent=true;readerReply.add({agent:'OtherFixture',eventId:'far',role:'assistant',ts:'',kind:'text',"
              "text:'From the other agent.',isCurrent:()=>otherCurrent},()=>{})")
    # The second quote's conversation changes, not the one that is open.
    js(f"otherCurrent={json.dumps(not changed)};promptRecipients.set(['ReviewFixture','OtherFixture']);"
       "packets.length=0;promptInput.value='Compare these.';sendPrompt()")
    wait('!promptBusy')
    assert js(SUBMITS + '.map(p=>p[0])') == ([] if changed else ['%901', '%902'])
    assert js(NOTES + '.length') == (2 if changed else 0)


def test_a_changed_conversation_stops_the_send_and_keeps_the_quotes(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js("packets.length=0;promptInput.value='Go ahead.';currentAgents[0].history_session_id='new';sendPrompt()")
    assert js(SUBMITS) == []
    assert js("readerReply.compose(promptInput.value)") == SENT


def test_voice_text_is_sent_with_the_quotes(reader):
    js, wait, quote = reader
    stage_three(js, wait, quote)
    js(VOICE_STUBS + "document.getElementById('voiceStart').click()")
    wait("typeof finishStartup==='function'")
    js('finishStartup()')
    wait("voiceStatus.textContent==='Listening'")
    js("emit({generation:0,text:'Go ahead.'})")
    wait("promptInput.value==='Go ahead.'")
    assert js(NOTES + '.length') == 3
    js('packets.length=0;sendPrompt()')
    wait(SUBMITS + '.length===1')
    assert js(SUBMITS) == [['%901', SENT]]
    wait('!readerReply.hasReference')


def test_quotes_of_two_agents_can_go_to_either(reader):
    js, wait, quote = reader
    add_other_agent(js)
    quote('one', FIRST)
    assert js("readerReply.add({agent:'OtherFixture',eventId:'far',role:'assistant',ts:'',kind:'text',"
              "text:'From the other agent.',isCurrent:()=>false},()=>{})") is False   # must be current when quoted
    assert js("window.otherCurrent=true;readerReply.add({agent:'OtherFixture',eventId:'far',role:'assistant',ts:'',kind:'text',"
              "text:'From the other agent.',isCurrent:()=>otherCurrent},()=>{})")
    js("otherCurrent=false;packets.length=0;promptInput.value='Compare these.';sendPrompt()")
    wait("packets.some(p=>p.type==='submit-prompt')")
    sent = js("packets.filter(p=>p.type==='submit-prompt')")
    assert [p['paneId'] for p in sent] == ['%901']
    assert '> ' + FIRST in sent[0]['data'] and '> From the other agent.' in sent[0]['data']


def test_the_record_shows_each_quote_with_its_comment(cockpit):
    js, wait, _ = prepare(cockpit, [message('one', FIRST + '\n\n' + SECOND), message('two', THIRD),
                                    {**message('reply', SENT), 'role': 'user'}])
    row = "document.querySelector('[data-event-id=reply]')"
    assert js(f"[...{row}.querySelectorAll('.conversation-reference-link,.conversation-reference-note,.conversation-reference-body')]"
              ".map(n=>[n.tagName,n.querySelector('.conversation-reference-quote')?.textContent||n.textContent.trim()])") == [
        ['BUTTON', FIRST], ['DIV', 'How much per file?'], ['BUTTON', SECOND], ['BUTTON', THIRD],
        ['DIV', 'Add this case.'], ['DIV', 'Go ahead.']]
    # A quote without a comment stands apart from the next quote and its comment.
    gaps = js(f"(()=>{{const [,b,c]={row}.querySelectorAll('.conversation-reference-link');"
              f"const note={row}.querySelectorAll('.conversation-reference-note')[1];"
              "const r=n=>n.getBoundingClientRect();return [r(c).top-r(b).bottom,r(note).top-r(c).bottom]})()")
    assert gaps[0] > gaps[1] + 15
    js(f"{row}.querySelectorAll('.conversation-reference-link')[2].click()")
    wait("document.querySelector('[data-event-id=two]').classList.contains('conversation-reference-target')")


def test_the_record_of_comments_without_a_message_ends_with_the_last_comment(cockpit):
    js, wait, _ = prepare(cockpit, [message('one', FIRST + '\n\n' + SECOND), message('two', THIRD),
                                    {**message('reply', NO_MESSAGE), 'role': 'user'}])
    row = "document.querySelector('[data-event-id=reply]')"
    assert js(f"[...{row}.children].filter(n=>n.getBoundingClientRect().height>0).at(-1).textContent") == 'Add this case.'
    # The box below shows nothing and keeps its width: a message still in flight lands on it.
    assert js(f"{row}.querySelector('.conversation-reference-body').getBoundingClientRect().width") > 0
    # A press on the last comment finds the message in the terminal, as a press on a message does.
    assert js(f"[...{row}.querySelectorAll('.conversation-jumpable')].map(n=>n.textContent)") == ['Add this case.']
