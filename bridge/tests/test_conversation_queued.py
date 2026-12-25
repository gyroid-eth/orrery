"""Consumed Claude prompts use native attachments, ordinary turns use user rows."""
import asyncio
import base64
import io
import json
import os
import queue
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_mail import RESUMED
from test_conversation_providers import claude, line, page, row
from test_conversation_submissions import cockpit, prepare
from conversation_readers import normalize

NOTICE='ORRERY Mail notification: message from FixturePeer [normal]: Generated notice'
COMPLETE=NOTICE+'. Body (complete; no inbox fetch needed): Fixture note'
REFERENCE='Reference: ReviewFixture · assistant · 2026-11-04T07:00:00Z\nRecorded message: fixture:1:0\n> Synthetic quote\n\nこれはなに？'


@contextmanager
def native_bridge(path, monkeypatch):
    """The real read-only HTTP handler with a synthetic authoritative binding."""
    from aiohttp import ClientSession, web
    import orrery_backend as backend
    from conversation_preview import ReferenceStore
    binding = dict(row(path, 'claude-code'), name='ReviewFixture')
    calls = []
    async def bound(*args):
        calls.append(1)
        return binding
    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    ready = queue.Queue()
    loop = asyncio.new_event_loop()
    stop = asyncio.Event()
    async def run():
        @web.middleware
        async def cors(request, handler):
            response = await handler(request)
            response.headers['Access-Control-Allow-Origin'] = '*'
            return response
        async with ClientSession() as client:
            app = web.Application(middlewares=[cors])
            app[backend.HTTP_SESSION_KEY] = client
            app[backend.TMUX_BIN_KEY] = object()
            app[backend.CONVERSATION_REFERENCES_KEY] = ReferenceStore()
            app.router.add_get('/telemetry/conversation', backend.serve_conversation)
            app.router.add_get('/telemetry/conversation/preview', backend.serve_conversation_preview)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, '127.0.0.1', 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            ready.put('http://127.0.0.1:' + str(port))
            try:
                await stop.wait()
            finally:
                await runner.cleanup()
    def worker():
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(run())
        finally:
            loop.close()
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        yield ready.get(timeout=10), calls
    finally:
        loop.call_soon_threadsafe(stop.set)
        thread.join(timeout=10)
        assert not thread.is_alive()


def queued(prompt='Generated mid-turn instruction', **extra):
    attachment = dict(type='queued_command', prompt=prompt, commandMode='prompt',
                      origin=dict(kind='human'), timestamp='2026-11-04T07:00:01.125Z',
                      source_uuid='queued-source', delivery_id='queued-delivery', humanTurn=True)
    attachment.update(extra)
    return dict(type='attachment', sessionId='fixture-session',
                timestamp='2026-11-04T07:00:02Z', attachment=attachment)


def test_consumed_prompt_uses_attachment_timestamp_and_literal_text():
    text = 'Generated  instruction\n\twith <markup>'
    event = normalize(queued(text), 'claude', 'fixture-session')
    assert len(event) == 1 and event[0][0] == 0
    assert event[0][1] == dict(kind='text', role='user', text=text,
                              ts='2026-11-04T07:00:01.125Z', truncated=False, step_boundary=True)


@pytest.mark.parametrize('stamp', [None, ''])
def test_consumed_prompt_falls_back_to_line_timestamp(stamp):
    event = normalize(queued(timestamp=stamp), 'claude', 'fixture-session')[0][1]
    assert event['ts'] == '2026-11-04T07:00:02Z'


@pytest.mark.parametrize('resumed', ['', RESUMED], ids=['plain', 'resumed'])
@pytest.mark.parametrize('notice,reply,body', [
    (COMPLETE,REFERENCE,'Fixture note'),
    (NOTICE+'. Body preview: Excerpt ... Fetch inbox to read the rest.','日本語\nSecond line','Excerpt'),
    (NOTICE+'. Please call fetch_inbox to read it.','Aだね',''),
    (NOTICE+'. Body preview: Excerpt ... Call the ORRERY Mail fetch_inbox tool to read the rest.',
     '日本語\nSecond line','Excerpt'),
    (NOTICE+'. Body preview: Excerpt Call the ORRERY Mail fetch_inbox tool to read the rest.',
     '日本語\nSecond line','Excerpt'),
    (NOTICE+'. Please call the ORRERY Mail fetch_inbox tool to read it.','Aだね',''),
])
def test_queued_notice_recovers_a_structural_boundary(notice,reply,body,resumed):
    (_,event),=normalize(queued(notice+resumed+reply),'claude','fixture-session')
    assert event['kind']=='text' and event['text']==reply
    mail,=event['mail']
    assert mail['subject']=='Generated notice' and mail['body']==body


def test_queued_notice_stays_inert_without_evidence_of_mixed_input():
    (_,event),=normalize(queued(COMPLETE),'claude','fixture-session')
    assert event['kind']=='mail' and event['mail'][0]['body']=='Fixture note'
    quoted='Please discuss this example:\n'+COMPLETE
    (_,event),=normalize(queued(quoted),'claude','fixture-session')
    assert event['kind']=='text' and event['text']==quoted and 'mail' not in event
    (_,event),=normalize(queued(COMPLETE+'Reference: invalid\nSome arbitrary prose.'),'claude','fixture-session')
    assert event['kind']=='mail' and 'Reference: invalid' in event['mail'][0]['body']


@pytest.mark.parametrize('extra', [dict(commandMode='task-notification'), dict(commandMode='bash'),
    dict(origin=dict(kind='task-notification')), dict(origin=dict(kind='peer')),
    dict(origin=None), dict(isMeta=True), dict(type='other'), dict(prompt=None)])
def test_non_human_prompt_attachments_are_not_user_records(extra):
    assert normalize(queued(**extra), 'claude', 'fixture-session') == []


@pytest.mark.parametrize('flag', ['isSidechain', 'isMeta', 'sessionId'])
def test_queued_prompt_keeps_existing_session_and_visibility_rules(flag):
    item = queued()
    item[flag] = 'another-session' if flag == 'sessionId' else True
    assert normalize(item, 'claude', 'fixture-session') == []


@pytest.mark.parametrize('image_first', [False, True])
def test_queued_images_keep_normal_user_block_indexes_and_attachment_display(image_first):
    text = 'Generated image instruction'
    content = [dict(type='text', text=text), dict(type='image', source=dict(type='base64', data='unused'))]
    if image_first:
        content.reverse()
    consumed = normalize(queued(content), 'claude', 'fixture-session')
    ordinary = normalize(dict(claude('user', content), timestamp='2026-11-04T07:00:01.125Z'),
                         'claude', 'fixture-session')
    # Both prompts keep the native text index and the image's old index as an alias.
    assert consumed == ordinary
    (index, event), = consumed
    assert index == int(image_first)
    assert event['text'] == text and event['step_boundary'] is True
    assert event['input_image_count'] == 1 and event['input_image_marker'] == 'prefix'
    assert event['input_image_blocks'] == [1 - index]


def test_tail_forward_and_older_pages_have_identical_stable_ids_without_queue_duplicates(tmp_path):
    path = tmp_path / 'history.jsonl'
    ordinary = 'Generated ordinary queued turn'
    records = [claude('user', 'Generated initial turn'),
        dict(type='queue-operation', operation='enqueue', content=ordinary),
        dict(type='queue-operation', operation='dequeue', content=ordinary),
        claude('user', ordinary), queued(),
        dict(type='queue-operation', operation='remove', reason='absorbed_mid_turn',
             content='Generated mid-turn instruction'),
        claude('assistant', 'Generated answer'), queued('Generated mid-turn instruction')]
    path.write_bytes(b''.join(line(x) for x in records))
    binding = row(path, 'claude-code')
    full = page(binding)['events']
    assert [e['text'] for e in full] == ['Generated initial turn', ordinary,
        'Generated mid-turn instruction', 'Generated answer', 'Generated mid-turn instruction']
    assert full == page(binding)['events']
    assert len({e['id'] for e in full}) == len(full)
    tail = page(binding, limit=1)
    backwards = tail['events']
    while tail['has_older']:
        tail = page(binding, before=tail['before'], limit=1)
        backwards = tail['events'] + backwards
    assert backwards == full
    forwards = [full[0]]
    cursor = full[0]['cursor_after']
    while len(forwards) < len(full):
        result = page(binding, after=cursor, limit=1)
        assert result['events']
        forwards.extend(result['events']); cursor = result['after']
    assert forwards == full
    with path.open('ab') as stream:
        stream.write(line(claude('assistant', 'Generated later answer')))
    assert page(binding)['events'][:-1] == full


def test_codex_mid_turn_user_response_item_is_visible_once(tmp_path):
    path = tmp_path / 'rollout.jsonl'
    records = [dict(type='response_item', payload=dict(type='message', role='assistant',
        content=[dict(type='output_text', text='Generated progress')])),
        dict(type='event_msg', payload=dict(type='user_message', message='Generated interruption')),
        dict(type='response_item', timestamp='2026-11-04T07:00:01Z', payload=dict(type='message',
            role='user', content=[dict(type='input_text', text='Generated interruption')])),
        dict(type='response_item', payload=dict(type='message', role='assistant',
            content=[dict(type='output_text', text='Generated continuation')]))]
    path.write_bytes(b''.join(line(x) for x in records))
    events = page(row(path, 'codex'))['events']
    assert [(e['role'], e['text']) for e in events] == [('assistant', 'Generated progress'),
        ('user', 'Generated interruption'), ('assistant', 'Generated continuation')]


def test_held_poll_returns_when_claude_enqueues(tmp_path, monkeypatch):
    from test_conversation_unchanged import run

    path = tmp_path / 'history.jsonl'
    path.write_bytes(line(claude('assistant', 'Generated progress')))

    async def scenario(get, _calls, _reads):
        _, first = await get()

        async def append():
            await asyncio.sleep(0.2)
            with path.open('ab') as stream:
                stream.write(line(dict(type='queue-operation', operation='enqueue', content='Generated prompt',
                                       sessionId='fixture-session', timestamp='2026-11-04T07:00:01.125Z')))

        (status, page), _ = await asyncio.gather(
            get(after=first['after'], wait='5', reader='fixture-claude-queue', _timeout=3), append())
        assert status == 200 and page['after'] != first['after']
        assert not page['events']
        enqueue, = page['queue_events']
        assert enqueue['kind'] == 'queue_enqueue' and enqueue['text'] == 'Generated prompt'

    run(monkeypatch, row(path, 'claude-code'), scenario)


@pytest.mark.parametrize('completion', [
    'remove-then-attachment', 'mismatched-remove', 'same-read', 'attachment', 'multi-block-attachment', 'ordinary',
    'popOne', 'popAll', 'popAll-without-content', 'cleared_on_cancel',
])
def test_native_queue_receipt_stays_queued_until_consumed(cockpit, tmp_path, monkeypatch, completion):
    js, wait, _client = prepare(cockpit, 'claude')
    text = 'Generated prompt waiting for Claude'
    started = js('clock')

    def stamp(offset):
        return js(f'new Date({started + offset}).toISOString()')

    path = tmp_path / 'history.jsonl'
    path.write_bytes(line(dict(claude('assistant', 'Generated work in progress'), timestamp=stamp(-1000))))

    def append(*rows):
        with path.open('ab') as stream:
            for row in rows:
                stream.write(line(row))

    with native_bridge(path, monkeypatch) as (url, _calls):
        js('OrreryConversationSource.Source.prototype.read=async(name,{after,signal})=>{'
           'const query=new URLSearchParams({agent:name});if(after)query.set("after",after);'
           'const response=await fetch(' + json.dumps(url + '/telemetry/conversation?') + '+query,{signal});'
           'return response.json()};'
           'currentAgents[0]={...currentAgents[0],program:"claude-code",provider:"anthropic",'
           'history_session_id:"fixture-session",transcript_path:"/fixture/claude.jsonl"};'
           'document.dispatchEvent(new Event("oc:agents"))')
        wait("reader.textContent.includes('Generated work in progress')")
        js('promptInput.value=' + json.dumps(text) + ';sendPrompt()')
        wait('receipts.length===1')
        append(dict(type='queue-operation', operation='enqueue', timestamp=stamp(248),
                    sessionId='fixture-session', content=text))
        js('conversationView.refresh()')
        wait("reader.querySelector('.conversation-submission-state')?.textContent==='Sent · Queued'")
        js('clock+=61000;receiptTimers.forEach(f=>f())')
        assert js("reader.querySelector('.conversation-submission').dataset.state") == 'queued'
        assert not js("reader.querySelector('.conversation-event[data-role=user]')")
        js('clock+=72000')

        if completion in ('popOne', 'popAll', 'popAll-without-content', 'cleared_on_cancel'):
            withdrawal = dict(type='queue-operation', operation=completion, timestamp=stamp(132789),
                              sessionId='fixture-session', content=text)
            if completion == 'popAll-without-content':
                withdrawal.update(operation='popAll')
                del withdrawal['content']
            elif completion == 'cleared_on_cancel':
                withdrawal.update(operation='remove', reason=completion)
            append(withdrawal, claude('assistant', 'Generated progress after withdrawal'))
            js('conversationView.refresh()')
            wait("reader.textContent.includes('Generated progress after withdrawal')")
            assert js("reader.querySelector('.conversation-submission').dataset.state") == 'withdrawn'
            assert not js("reader.querySelector('.conversation-event[data-role=user]')")
            js("reader.querySelector('.conversation-submission-dismiss').click()")
            assert not js("reader.querySelector('.conversation-submission')")
            return

        progress = dict(claude('assistant', 'Generated progress before pickup'), timestamp=stamp(125000))
        tools = [dict(claude('assistant', [dict(type='tool_use', name='Read', id=f'call-{i}', input={})]),
                      timestamp=stamp(1000 + i * 800)) for i in range(140)]
        append(*tools, progress)
        remove = dict(type='queue-operation', operation='remove', reason='absorbed_mid_turn',
                      timestamp=stamp(132789), content=text, commandUuid='queued-source', deliveryId='queued-delivery')
        attachment = queued(text, timestamp=stamp(-250))
        attachment.update(timestamp=stamp(-250), renderedRole='system')
        expected = [text]
        if completion == 'multi-block-attachment':
            expected.insert(0, 'Generated other attachment text')
            attachment['attachment'].update(
                prompt=[dict(type='text', text=block) for block in expected], timestamp=stamp(132790))
        recorded = "reader.querySelector('.conversation-event[data-role=user]')"
        if completion in ('remove-then-attachment', 'mismatched-remove'):
            if completion == 'mismatched-remove':
                remove['content'] = 'Generated provisional text differs from the attachment'
            append(remove)
            js('conversationView.refresh()')
            wait(recorded + '!==null')
            assert js("!!reader.querySelector('.conversation-submission')") == (completion == 'mismatched-remove')
            fallback = js(recorded + '.dataset.eventId')
            append(attachment)
            js('conversationView.refresh()')
            wait(recorded + '!==null&&' + recorded + '.dataset.eventId!==' + json.dumps(fallback))
        elif completion == 'ordinary':
            append(dict(type='queue-operation', operation='dequeue', timestamp=stamp(132789),
                        sessionId='fixture-session', content=text),
                   dict(claude('user', text), timestamp=stamp(132800)))
        else:
            if completion == 'same-read':
                append(remove)
            append(attachment)
        js('conversationView.refresh()')
        wait(recorded + '!==null')
        assert not js("reader.querySelector('.conversation-submission')")
        assert js("[...reader.querySelectorAll('.conversation-event[data-role=user] .conversation-text')]"
                  ".map(e=>e.textContent)") == expected
        assert js("reader.textContent.includes('Generated progress before pickup')&&"
                  "reader.textContent.indexOf('Generated progress before pickup')<reader.textContent.indexOf("
                  + json.dumps(text) + ")")


def full_reader(cockpit):
    """A Reader with all the rows it can hold: 760 from before a model switch and 40 of this session."""
    js, wait, _client = prepare(cockpit, 'claude')
    js("""conversationView.close();window.reads=0;window.file='a'.repeat(24);window.queue=[];
      window.row=(id,text)=>({id,kind:'text',role:'assistant',text,ts:new Date(clock-60000).toISOString()});
      window.past=Array.from({length:760},(_,i)=>row('past.1.'+i+':0','Generated earlier paragraph '+i));
      window.rows=Array.from({length:40},(_,i)=>row(1000+i+':0','Generated paragraph '+i));
      window.receipt=(id,kind)=>queue.push({id:id+':0',kind,role:'user',text:receipts[0].text,ts:new Date(clock+id).toISOString()});
      window.states=()=>[...reader.querySelectorAll('.conversation-submission')].map(row=>row.dataset.state).join();
      OrreryConversationSource.Source.prototype.read=async(name,{after})=>{
        if(after&&!after.startsWith(file))throw Object.assign(new Error('changed'),{code:'history_changed'});
        return {mode:'cursor',provider:'claude',binding_id:'c'.repeat(24),events:reads++?rows:[...past,...rows],queue_events:queue,
          after:file+':'+(rows.length+queue.length)+':0:0',has_older:false}};
      conversationView.open()""")
    wait("reader.textContent.includes('Generated paragraph 39')")
    return js, wait


def pause_and_resume(js, wait, page):
    """Further up, a page with one more row pauses updates. Latest resumes them 61 seconds later."""
    js("""{const view=reader.querySelector('.conversation-scroll');view.dispatchEvent(new WheelEvent('wheel'));
      view.scrollTop=110;view.dispatchEvent(new Event('scroll'))}""" + page + ";rows.push(row('2000:0','Generated progress'));conversationView.refresh()")
    wait("reader.querySelector('.conversation-latest').title.includes('resume')")
    assert not js("reader.textContent.includes('Generated progress')")
    js("clock+=61000;reader.querySelector('.conversation-latest').click()")
    wait("reader.textContent.includes('Generated progress')")


@pytest.mark.parametrize('kind,state', [('queue_enqueue', 'queued'), ('queue_withdraw', 'withdrawn')])
def test_a_queue_receipt_in_the_page_that_pauses_updates_counts_after_the_resume(cockpit, kind, state):
    js, wait = full_reader(cockpit)
    js("promptInput.value='Generated prompt for a busy agent';sendPrompt()")
    wait("states()==='awaiting'")
    if kind == 'queue_withdraw':
        js("receipt(1040,'queue_enqueue');conversationView.refresh()")
        wait("states()==='queued'")
    pause_and_resume(js, wait, "receipt(1041,'" + kind + "')")
    assert js('states()') == state


@pytest.mark.parametrize('shift', [0, 42])
def test_a_rewritten_history_that_pauses_updates_counts_no_queue_receipt_twice(cockpit, shift):
    js, wait = full_reader(cockpit)
    for count in (1, 2):
        js("promptInput.value='Generated prompt sent twice';sendPrompt()")
        wait(f'receipts.length==={count}&&!promptBusy')
        js('clock+=1000')
    js("receipt(1040,'queue_enqueue');receipt(1041,'queue_enqueue');receipt(1042,'queue_withdraw');conversationView.refresh()")
    wait("states()==='withdrawn,queued'")
    # The same session is now in another file, so its page holds the receipts again.
    pause_and_resume(js, wait, "{const move=event=>({...event,id:parseInt(event.id)+" + str(shift) + """+':0'});
      file='b'.repeat(24);rows=rows.map(move);queue=queue.map(move)}""")
    assert js('states()') == 'withdrawn,queued'


@pytest.mark.parametrize('combined',['none','notice-first','prompt-first','reference','quoted'])
def test_consumed_native_record_reconciles_submission_in_real_view(cockpit, tmp_path, monkeypatch, combined):
    js, wait, _client = prepare(cockpit, 'claude')
    js("sentText='Generated mid-turn instruction: continue with the updated requirements.'")
    if combined=='notice-first':
        js("sentText='Aだね\\n第二行'")
    elif combined=='reference':
        js('sentText='+json.dumps(REFERENCE))
    elif combined=='quoted':
        js('sentText='+json.dumps('Discuss this example:\n'+COMPLETE))
    text = js('sentText')
    timestamp = js('new Date(clock+1000).toISOString()')
    path = tmp_path / 'history.jsonl'
    initial = dict(claude('user', 'Generated initial turn'), timestamp=js('new Date(clock-2000).toISOString()'))
    progress = dict(claude('assistant', 'Generated work in progress'), timestamp=js('new Date(clock-1000).toISOString()'))
    path.write_bytes(line(initial) + line(progress))
    with native_bridge(path, monkeypatch) as (url, calls):
        js('OrreryConversationSource.Source.prototype.read=async()=>{const r=await fetch(' +
           json.dumps(url + '/telemetry/conversation?agent=ReviewFixture') +
           ');return r.json()};currentAgents[0]={...currentAgents[0],program:"claude-code",provider:"anthropic",'
           'history_session_id:"fixture-session",transcript_path:"/fixture/claude.jsonl"};'
           'document.dispatchEvent(new Event("oc:agents"))')
        wait("reader.textContent.includes('Generated work in progress')")
        assert not js("reader.querySelector('[data-event-id=old]')")
        js('promptInput.value=sentText;sendPrompt()')
        wait('receipts.length===1')
        assert js("reader.querySelectorAll('.conversation-submission').length") == 1
        assert js('receipts[0].submittedAt') <= js('Date.parse(' + json.dumps(timestamp) + ')')
        recorded={'notice-first':COMPLETE+text,'prompt-first':text+COMPLETE,
                  'reference':COMPLETE+text}.get(combined,text)
        with path.open('ab') as stream:
            stream.write(line(queued(recorded, timestamp=timestamp)))
            stream.write(line(dict(type='queue-operation', operation='remove', reason='absorbed_mid_turn', content=text)))
            stream.write(line(dict(claude('assistant', 'Generated continuation after the interruption'),
                                   timestamp=js('new Date(clock+2000).toISOString()'))))
        js('conversationView.refresh()')
        wait("reader.querySelectorAll('.conversation-submission').length===0")
        assert calls
        if combined=='reference':
            assert js("reader.querySelector('.conversation-reference-body').textContent.includes('これはなに？')")
        else:
            assert js("[...reader.querySelectorAll('.conversation-event')].filter(e=>e.textContent.includes(sentText)).length") == 1
        if combined in {'notice-first','prompt-first','reference'}:
            assert js("reader.querySelector('.conversation-mail-text').textContent")=='Fixture note'
        else:
            assert js("reader.querySelector('.conversation-mail-text')") is None
        assert js("[...reader.querySelectorAll('.conversation-speaker')].some(e=>e.ariaLabel.includes('(Claude)'))")
        js('conversationView.refresh()')
        assert js("reader.querySelectorAll('.conversation-submission').length") == 0


def test_consumed_native_image_reaches_the_cockpit_thumbnail(cockpit, tmp_path, monkeypatch):
    from PIL import Image, ImageDraw
    js, wait, client = prepare(cockpit, 'claude')
    path = tmp_path / 'history.jsonl'
    image = Image.new('RGB',(640,400),'#212d42')
    draw = ImageDraw.Draw(image)
    draw.ellipse((190,80,450,340),fill='#bb7747')
    draw.ellipse((263,131,410,280),fill='#e2a87a')
    raw = io.BytesIO()
    image.save(raw,format='PNG')
    attachment=dict(type='image',source=dict(type='base64',media_type='image/png',
                    data=base64.b64encode(raw.getvalue()).decode()))
    path.write_bytes(line(claude('assistant','Generated work in progress',cwd=str(tmp_path)))+
                     line(queued([dict(type='text',text='Check the differences in this image.'),attachment],imagePasteIds=[1])))
    with native_bridge(path,monkeypatch) as (url,_calls):
        js('window.fetchQueued=fetch;window.fetch=(url,...args)=>fetchQueued(' +
           '(String(url).startsWith("/telemetry/conversation")?' + json.dumps(url) + '+url:url),...args);' +
           'OrreryConversationSource.Source.prototype.read=async()=>{const r=await fetch("/telemetry/conversation?agent=ReviewFixture");return r.json()};' +
           'OrreryConversationSource.Source.prototype.reference=async(ref,{thumbnail}={})=>{const r=await fetch("/telemetry/conversation/preview?ref="+ref+(thumbnail?"&thumbnail=1":""));return r.json()};' +
           'currentAgents[0]={...currentAgents[0],program:"claude-code",provider:"anthropic",'
           'history_session_id:"fixture-session",transcript_path:"/fixture/claude.jsonl"};'
           'document.dispatchEvent(new Event("oc:agents"));conversationView.refresh()')
        wait("reader.querySelector('.conversation-inline-image img')?.naturalWidth>0")
        assert js("reader.querySelector('.conversation-inline-image img').naturalWidth")==320
        assert js("reader.querySelector('.conversation-human').textContent.includes('Check the differences')")
        capture=os.environ.get('ORRERY_QUEUED_CAPTURE_DIR')
        if capture:
            for theme in ('dark','light'):
                js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
                js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                (Path(capture)/(theme+'.png')).write_bytes(base64.b64decode(client.call('Page.captureScreenshot',format='png')['data']))
        js("reader.querySelector('.conversation-inline-image').click()")
        wait("document.querySelector('.conversation-preview-image')?.naturalWidth===640")
