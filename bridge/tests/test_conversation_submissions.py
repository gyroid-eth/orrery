"""Ephemeral send receipts stay distinct from delayed provider records."""
import sys,json,time
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_conversation_review_regressions import cockpit,stable_roster
from test_split_pane_headers import setup


def prepare(cockpit,provider='codex',split=False):
    js,wait,client,requests,enable=cockpit
    if split:js,wait,client=setup(cockpit,2);js("document.querySelector('.split-cell[data-session=ReviewFixture] .split-history-toggle').click()")
    else:stable_roster(js);enable(count=1)
    wait("document.querySelector('.conversation-event')!==null")
    # This HTTP fixture has no WebSocket backend. Its reconnect loop must not
    # replace the captured socket halfway through a generated paste/Enter.
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    js("""window.clock=Date.now();window.realNow=Date.now;Date.now=()=>clock;
      window.sentText='Generated queued prompt <img src=x onerror=alert(1)>';window.turnDone=false;
      window.oldRecord={id:'old',kind:'text',role:'user',text:sentText,ts:new Date(clock-10000).toISOString()};
      window.newRecord={id:'new',kind:'text',role:'user',text:sentText,ts:new Date(clock+600000).toISOString()};
      window.receipts=[];document.addEventListener('oc:prompt-submitted',e=>receipts.push(e.detail));
      window.receiptTimers=[];window.originalTimeout=window.setTimeout;window.setTimeout=(f,ms,...args)=>{if(ms>=59000&&ms<=60000)receiptTimers.push(f);return originalTimeout(f,ms,...args)};
      OrreryConversationSource.Source.prototype.read=async(name,options)=>({agent:name,provider:"""+json.dumps(provider)+""",mode:"""+json.dumps('snapshot' if provider=='hermes' else 'cursor')+""",events:turnDone?[oldRecord,newRecord,{id:'reply',kind:'text',role:'assistant',text:'Generated turn response'}]:[oldRecord],after:'tail',has_older:true});
      conversationView.refresh();
      window.reader=document.querySelector('.conversation-panel:not([hidden])');
      if(reader.parentElement.querySelector('.conversation-expand').getAttribute('aria-pressed')!=='true')reader.parentElement.querySelector('.conversation-expand').click();
    """)
    wait("reader.querySelector('[data-event-id=old]')!==null")
    return js,wait,client


def test_delayed_first_record_does_not_clear_second_unconfirmed_send(cockpit):
    js,wait,_=prepare(cockpit)
    js("""sentText='はい';promptInput.value=sentText;sendPrompt()""")
    wait('receipts.length===1&&!promptBusy')
    js("""clock+=1000;
        window.send=p=>{
          if(p.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',
            paneId:p.paneId,id:p.inputAck,status:'unknown'}));
          return true;
        };
        promptInput.value=sentText;sendPrompt()""")
    wait('!promptBusy&&!promptUnconfirmed.hidden')
    js("""newRecord={...newRecord,text:sentText,ts:new Date(clock+1000).toISOString()};
        turnDone=true;conversationView.refresh()""")
    wait("reader.querySelector('[data-event-id=new]')!==null")
    assert js("!reader.querySelector('.conversation-submission')")
    assert js("!promptUnconfirmed.hidden&&promptInput.value===sentText")
    js("newRecord={...newRecord,id:'second',ts:new Date(clock+2000).toISOString()};conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=second]')!==null")
    assert js("promptUnconfirmed.hidden&&promptInput.value===''")


@pytest.mark.parametrize('text', ['はい', '試験です。'+'Sample text '*15+'ok'])
@pytest.mark.parametrize('mode', ['click', 'instant', 'edited', 'addressed'])
def test_new_user_record_resolves_unconfirmed_send(cockpit,text,mode):
    js,wait,_=prepare(cockpit)
    if mode=='instant':
        from test_instant_prompt import SETUP
        js(SETUP)
    if mode=='addressed':
        js("currentAgents[0].running=true;promptRecipients.set(['ReviewFixture'])")
    js("""sentText=oldRecord.text=newRecord.text="""+json.dumps(text)+""";
        window.attempts=0;
        window.send=p=>{
          if(p.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',
            paneId:p.paneId,id:p.inputAck,status:++attempts===1?'unknown':'accepted'}));
          return true;
        };
        promptInput.value=sentText;sendPrompt({fromEnter:"""+json.dumps(mode=='instant')+"""})""")
    wait('!promptBusy')
    assert js('!promptUnconfirmed.hidden'),js('[attempts,toastEl.textContent,promptRecipients.names,promptInput.value,unconfirmedSend?.names]')
    if mode=='instant':
        assert js('!!heldPrompt')
    js("newRecord.id='stale';newRecord.ts=oldRecord.ts;turnDone=true;conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=stale]')!==null")
    assert js('promptInput.value===sentText&&!promptUnconfirmed.hidden')
    if mode=='edited':
        js("promptInput.value+='次';promptInput.dispatchEvent(new Event('input'))")
    js("newRecord={...newRecord,id:'new',ts:new Date(clock+10000).toISOString()};conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=new]')!==null")
    if mode=='edited':
        assert js("promptInput.value===sentText+'次'&&promptUnconfirmed.hidden")
        return
    assert js("promptUnconfirmed.hidden&&promptInput.value===''")
    js('promptInput.value=sentText;sendPrompt()')
    wait('attempts===2&&!promptBusy')


@pytest.mark.parametrize('provider',['codex','claude','dsh','hermes','antigravity'])
def test_queued_turn_keeps_receipt_until_exact_new_user_record(cockpit,provider):
    js,wait,client=prepare(cockpit,provider)
    js("promptInput.value=sentText;sendPrompt()")
    wait('receipts.length===1')
    assert js("reader.querySelectorAll('.conversation-submission').length")==1
    assert js("reader.querySelector('.conversation-submission').textContent.includes('ReviewFixture')")
    assert not js("reader.querySelector('.conversation-submission img')")
    assert js("reader.parentElement.classList.contains('conversation-just-submitted')")
    # The receipt starts at the composer and moves into the Reader. Check its
    # final position after that flight has brought it inside the scroll area.
    wait("""(()=>{const el=reader.querySelector('.conversation-submission');
        return el&&el.getAnimations().every(animation=>animation.playState==='finished')&&
          el.getBoundingClientRect().bottom<=reader.querySelector('.conversation-scroll').getBoundingClientRect().bottom;
      })()""")
    js("clock+=60001;receiptTimers.forEach(f=>f());conversationView.refresh()")
    assert js("reader.querySelector('.conversation-submission').textContent.includes('Not recorded yet')")
    js("clock+=600000;conversationView.refresh()")
    assert js("reader.querySelectorAll('.conversation-submission').length")==1
    js('turnDone=true;conversationView.refresh()')
    wait("reader.querySelector('[data-event-id=new]')!==null")
    assert js("reader.querySelectorAll('.conversation-submission').length")==0
    js('conversationView.refresh()')
    assert js("reader.querySelectorAll('[data-event-id=new]').length")==1
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)")==['%901']


@pytest.mark.parametrize('second,shown,held',[('Then run every check again','work',False),('はい','work',False),
                                              ('Then run every check again\nand send me the result','work',False),
                                              ('はい','wait',False),('はい','wait',True)],
                         ids=['line','short','two-lines','roster-behind','record-first'])
def test_messages_queued_in_one_turn_share_the_record_antigravity_joins_them_in(cockpit,second,shown,held):
    js,wait,_=prepare(cockpit,'antigravity')
    js(f"Object.assign(currentAgents[0],{{program:'agy',running:true,act_state:{json.dumps(shown)}}})")
    def step():
        # The turn that was already running records a step that began before both messages.
        js("""const read=OrreryConversationSource.Source.prototype.read;
          const step={id:'step',kind:'text',role:'assistant',text:'Generated step',ts:new Date(clock-30000).toISOString()};
          OrreryConversationSource.Source.prototype.read=async function(...args){
            const page=await read.apply(this,args),[old,...rest]=page.events;return {...page,events:[old,step,...rest]};};
          conversationView.refresh()""")
        wait("reader.querySelector('[data-event-id=step]')!==null")
    first='Look at the failing check first'
    for number,text in enumerate((first,second),1):
        if held and number==2:
            step()
            js("""const original=send;
              window.send=p=>{
                if(p.type!=='submit-prompt'||p.mode==='queue-status')return original(p);
                window.accept=()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'});
                return true;
              };""")
        js(f"clock+=11000;promptInput.value={json.dumps(text)};void sendPrompt()")
        wait('!!window.accept&&promptBusy' if held and number==2 else f"receipts.length==={number}&&!promptBusy")
        js("currentAgents[0].act_state='work'")
    if not held:
        assert js("receipts.map(receipt=>Boolean(receipt.queueAction||receipt.queueHint))")==[shown=='work',True]
        if shown!='work':step()
    # The turn ends 44 seconds after the second message.
    js(f"clock+=44000;newRecord={{...newRecord,text:{json.dumps(first+chr(10)+second)},ts:new Date(clock).toISOString()}};"
       "turnDone=true;conversationView.refresh()")
    wait("reader.querySelector('[data-event-id=new]')!==null")
    if held:
        assert js("reader.querySelectorAll('.conversation-submission').length")==2
        js("accept()")
        wait("receipts.length===2&&!promptBusy")
    assert js("reader.querySelectorAll('.conversation-submission').length")==0


@pytest.mark.parametrize('case', ['queued', 'no-queue', 'first-stamp', 'record-first', 'reopen', 'image-only', 'two-images'])
def test_antigravity_combined_image_shows_one_record_after_reply(cockpit, tmp_path, case):
    import base64
    from mobile_image import save_image
    from test_conversation_antigravity import SID, history, line, page, step, ReferenceStore
    from test_conversation_input_images import png

    js, wait, _ = prepare(cockpit, 'antigravity')
    js.route_uploads()
    picture = base64.b64encode(png()).decode()
    labels = ['Tiles.png', 'Stars.png'] if case == 'two-images' else ['Tiles.png']
    saved = [Path(save_image(tmp_path, picture, label=label)) for label in labels]
    paths = ['./' + path.relative_to(tmp_path).as_posix() for path in saved]
    relative = '\n'.join(paths)
    first = 'Count the tiles in the grid.'
    caption = '' if case == 'image-only' else 'Check the blue tile\nand count the stars.'
    second = caption + '\n\n' + relative if caption else relative
    js("""conversationView.close();
      Object.assign(currentAgents[0],{program:'agy',provider:'antigravity',running:true,
        act_state:""" + json.dumps('wait' if case == 'no-queue' else 'work') + """,history_session_id:""" + json.dumps(SID) + """});
      conversationView.open();
      const base=fetch,paths=""" + json.dumps(paths) + """;
      window.fetch=(url,options)=>String(url).includes('/telemetry/prompt-attachment')
        ?Promise.resolve(Response.json({path:paths.shift()})):base(url,options);
      clock=Math.floor(clock/1000)*1000+1020;""")
    wait("reader.querySelector('[data-event-id=old]')!==null")
    js("promptInput.value=" + json.dumps(first) + ";void sendPrompt()")
    wait('receipts.length===1&&!promptBusy')
    if case == 'record-first':
        js("""const original=send;
          window.send=p=>{
            if(p.type!=='submit-prompt'||p.mode==='queue-status')return original(p);
            packets.push(p);
            window.acceptImage=()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'});
            return true;
          };""")
    js("clock+=" + ("400" if case == 'first-stamp' else "165000") + """;
      const pixels=Uint8Array.from(atob(""" + json.dumps(picture) + """),c=>c.charCodeAt(0));
      promptFiles.add(""" + json.dumps(labels) + """.map(label=>new File([pixels],label,{type:'image/png'})));
      promptInput.value=""" + json.dumps(caption) + """;void sendPrompt()""")
    wait('!!window.acceptImage&&promptBusy' if case == 'record-first' else 'receipts.length===2&&!promptBusy')
    sent = ("packets.filter(p=>p.type==='submit-prompt'&&p.mode!=='queue-status')"
            ".map(p=>[p.session,p.paneId,p.data,p.mode||null,p.steerVersion||null])")
    mode = None if case == 'no-queue' else 'queue'
    expected = [['ReviewFixture', '%901', first, mode, None],
                ['ReviewFixture', '%901', second, mode, 2 if mode else None]]
    assert js(sent) == expected
    assert js("reader.querySelectorAll('.conversation-submission').length") == 2
    if case == 'reopen':
        js('conversationView.close()')

    # Feed one native input and its answer through the actual transcript and preview adapters.
    joined = first + '\n' + second
    stamp = js('clock+=28000;new Date(clock).toISOString()')
    first_stamp = js('new Date(receipts[0].submittedAt+30).toISOString()') if case == 'first-stamp' else stamp
    transcript = tmp_path / 'antigravity-cli/brain' / SID / '.system_generated/logs/transcript.jsonl'
    transcript.parent.mkdir(parents=True)
    request = '<USER_REQUEST>\n' + joined + '\n</USER_REQUEST>'
    prompts = [dict(step(4, 'USER_INPUT', 'USER_EXPLICIT', request), created_at=first_stamp),
               dict(step(5, 'PLANNER_RESPONSE', 'MODEL', 'Fixture response.'), created_at=stamp)]
    transcript.write_bytes(b''.join(line(item) for item in prompts))
    binding = dict(name='ReviewFixture', program='agy', history_binding='bound',
                   history_session_id=SID, history_receipt_ts=stamp, transcript_path=str(transcript))
    result = page(binding)
    store = ReferenceStore()
    for path, image in zip(paths, saved):
        store.remember_upload(binding['name'], path, image)
    with history.open_reader(binding) as reader:
        store.decorate_all(binding, reader, result['events'])
    record, reply = result['events']
    assert record['text'] == joined
    if caption:
        assert record['input_display_text'] == first + '\n' + caption
        thumb = store.read(record['references'][0]['id'], binding, thumbnail=True)
        js("OrreryConversationSource.Source.prototype.reference=async()=>(" + json.dumps(thumb) + ")")
    js("OrreryConversationSource.Source.prototype.read=async()=>(" + json.dumps(result) + ");" +
       ("conversationView.open()" if case == 'reopen' else "conversationView.refresh()"))
    wait("reader.querySelector('[data-event-id=\"" + reply['id'] + "\"]')!==null")
    if caption:
        wait("reader.querySelector('.conversation-event .conversation-inline-image img')?.naturalWidth>0")
    if case == 'record-first':
        assert js("receipts.length===1&&reader.querySelectorAll('.conversation-submission').length===2")
        js('acceptImage()')
        wait('receipts.length===2&&!promptBusy')
    assert js('receipts.map(r=>Boolean(r.queueAction||r.queueHint))') == [bool(mode)] * 2
    assert js('receipts.map(r=>r.text)') == [first, second]
    assert js(sent) == expected
    for event in (record, reply):
        assert js("reader.querySelectorAll('[data-event-id=\"" + event['id'] + "\"]').length") == 1
    assert js("Array.from(reader.querySelectorAll('.conversation-submission'),"
              "r=>[r.querySelector('.conversation-submission-text').textContent,r.dataset.state])") == []


def test_split_receipt_stays_on_sent_pane_when_focus_moves(cockpit):
    js,wait,client=prepare(cockpit,split=True)
    js("promptInput.value=sentText;sendPrompt();document.querySelector('.split-cell[data-session=OtherFixture] .split-history-toggle').click()")
    wait('receipts.length===1')
    assert js("document.querySelectorAll('.split-cell[data-session=ReviewFixture] .conversation-submission').length")==1
    assert js("document.querySelectorAll('.split-cell[data-session=OtherFixture] .conversation-submission').length")==0
    assert js('promptTarget.textContent')=='OtherFixture'
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)")==['%901']
    js("promptInput.value='Next on right';sendPrompt()")
    wait('receipts.length===2')
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)")==['%901','%902']


@pytest.mark.parametrize('failure',['disconnected','refused','removed','guard'])
def test_failed_or_guarded_send_never_claims_sent(cockpit,failure):
    js,wait,client=prepare(cockpit)
    if failure=='disconnected':js("send=()=>false")
    if failure=='refused':
        js("send=p=>{queueMicrotask(()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'refused'}));return true}")
    js("promptInput.value="+('"/logout"' if failure=='guard' else 'sentText')+";sendPrompt()"+(";panes.delete('%901')" if failure=='removed' else ''))
    time.sleep(.35)
    assert js('receipts.length')==0
    assert js("reader.querySelectorAll('.conversation-submission').length")==0


def test_repeated_prompt_matches_fifo_once_and_binding_change_clears(cockpit):
    js,wait,client=prepare(cockpit)
    for i in range(2):
        js('promptInput.value=sentText;sendPrompt()');wait('receipts.length==='+str(i+1))
    assert js("reader.querySelectorAll('.conversation-submission').length")==2
    js('turnDone=true;conversationView.refresh()')
    wait("reader.querySelectorAll('.conversation-submission').length===1")
    js('conversationView.refresh()')
    assert js("reader.querySelectorAll('.conversation-submission').length")==1
    js("currentAgents[0].history_session_id='different';document.dispatchEvent(new Event('oc:agents'))")
    assert js("reader.querySelectorAll('.conversation-submission').length")==0


def test_receipt_survives_close_reopen_and_clears_on_off(cockpit):
    js,wait,client=prepare(cockpit)
    js('promptInput.value=sentText;sendPrompt()');wait('receipts.length===1')
    js('conversationView.close();conversationView.open()')
    wait("reader.querySelectorAll('.conversation-submission').length===1")
    js("conversationEnabled.checked=false;conversationEnabled.dispatchEvent(new Event('change'))")
    assert js("document.querySelectorAll('.conversation-submission').length")==0


def test_inflight_new_page_can_reconcile_but_older_page_cannot(cockpit):
    js,wait,client=prepare(cockpit)
    js("window.finishRead=null;OrreryConversationSource.Source.prototype.read=()=>new Promise(r=>finishRead=r);conversationView.refresh();promptInput.value=sentText;sendPrompt()")
    wait('receipts.length===1')
    js("finishRead({events:[newRecord],after:'new-tail'});OrreryConversationSource.Source.prototype.read=async()=>({events:[],after:'new-tail'})")
    wait("reader.querySelectorAll('.conversation-submission').length===0")
    js('promptInput.value=sentText;sendPrompt()');wait('receipts.length===2')
    js("OrreryConversationSource.Source.prototype.read=async()=>({events:[{...newRecord,id:'older-copy'}],after:'older'});reader.querySelector('.conversation-older').hidden=false;reader.querySelector('.conversation-older').click()")
    time.sleep(.1)
    assert js("reader.querySelectorAll('.conversation-submission').length")==1


EARLY_RECORDS="""window.entries=[];
  const readPage=OrreryConversationSource.Source.prototype.read;
  OrreryConversationSource.Source.prototype.read=async function(...args){
    const page=await readPage.apply(this,args);return {...page,events:[oldRecord,...entries]};};
  window.finish=[];
  window.send=p=>{packets.push(p);
    if(p.type==='submit-prompt')finish.push(()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'}));return true;};
  window.typeIn=text=>{promptInput.value=text;promptInput.dispatchEvent(new Event('input'));void sendPrompt();};
  window.record=(id,text)=>{entries.push({...newRecord,id,text,ts:new Date(clock+50).toISOString()});conversationView.refresh();};
  // [recorded rows, waiting rows] that show this text
  window.shown=text=>['.conversation-human[data-event-id]','.conversation-submission'].map(rows=>
    [...reader.querySelectorAll(rows)].filter(row=>row.getClientRects().length&&row.textContent.includes(text)).length);"""


def send_two(cockpit,provider,first,second):
    """The first send has its receipt but no record; the second is still being sent."""
    js,wait,_=prepare(cockpit,provider)
    js(EARLY_RECORDS)
    for number,text in enumerate((first,second),1):
        js(f"clock+=3000;typeIn({json.dumps(text)})")
        wait(f"finish.length==={number}")
        if number==1:
            js("finish[0]()")
            wait("receipts.length===1&&!promptBusy")
    return js,wait


@pytest.mark.parametrize('provider',['codex','claude','antigravity'])
def test_a_record_before_its_receipt_is_kept_for_its_own_send(cockpit,provider):
    js,wait=send_two(cockpit,provider,'First without a record','Second with an early record')
    js("record('second','Second with an early record')")
    wait("shown('Second with').join()==='1,0'")
    js("clock+=100;finish[1]()")
    wait("receipts.length===2&&!promptBusy")
    js("clock+=61000;receiptTimers.forEach(f=>f());conversationView.refresh()")
    assert js("[shown('Second with'),shown('First without')]")==[[1,0],[0,1]]
    # The first send still finds its own record when that comes last.
    js("record('first','First without a record')")
    wait("shown('First without').join()==='1,0'")
    assert js("shown('Second with')")==[1,0]


def test_one_record_never_stands_for_two_sends_of_the_same_text(cockpit):
    js,wait=send_two(cockpit,'codex','The same text twice','The same text twice')
    js("record('one','The same text twice')")
    wait("shown('The same text')[0]===1")
    js("clock+=100;finish[1]()")
    wait("receipts.length===2&&!promptBusy")
    js("conversationView.refresh()")
    assert js("shown('The same text')")==[1,1]
    js("record('two','The same text twice')")
    wait("shown('The same text').join()==='2,0'")
