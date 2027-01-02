
import base64
import pytest
from page_reload import reload_page
import json
import urllib.request

from test_conversation_image_region_browser import _setup_image_reader, _img_payload, _drag
from test_conversation_review_regressions import cockpit, CDP, _WebSocket
from test_conversation_quote_comment import reader, FIRST, SECOND
from test_conversation_pdf_edit import pdf_edit


def test_pin_card(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))

    def click(selector):
        x, y = js(f"""(async()=>{{const b=document.querySelector('{selector}');
          b.scrollIntoView({{block:'nearest',behavior:'instant'}});
          await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))));
          const r=b.getBoundingClientRect();
          return [r.x+r.width/2,r.y+r.height/2]}})()""")
        assert js(f"document.elementFromPoint({x},{y})?.closest('{selector}')!==null"), selector
        for event in ('mousePressed', 'mouseReleased'):
            client.call('Input.dispatchMouseEvent', type=event, x=x, y=y, button='left', clickCount=1)

    js("""Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
          pinDeck.refresh();conversationView.close();conversationView.open()""")
    wait("document.querySelector('.conversation-inline-image')!==null")
    click('.conversation-inline-image')
    wait("document.querySelector('.conversation-preview-add-image-note')!==null")
    click('.conversation-preview-add-image-note')
    wait("pinDeck.enabled()&&document.querySelector('.conversation-preview-image').naturalWidth>0")
    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
    x,y,w,h = js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+w*.2,y+h*.2,x+w*.5,y+h*.6)
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
    client.call('Input.insertText', text='Increase contrast here')
    wait("document.querySelector('.pin-card .pin-number')!==null")
    click('.conversation-preview-close')
    wait("document.querySelector('.conversation-preview').hidden")
    js.press('#promptInput')
    client.call('Input.insertText', text='Keep the layout consistent throughout.')
    assert not js("readerReply.hasReference")
    assert js("document.querySelector('.pin-card').parentElement.dataset.pinOwner") == 'ReviewFixture'
    assert js("promptInput.value").startswith('Keep')
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    assert js("document.querySelector('.pin-card').hidden")
    js("currentAgents[0].mail_agent_id=33;pinDeck.refresh()")
    wait("promptInput?.value.startsWith('Keep')")
    client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
    js("sessionStorage.clear()")
    reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    _setup_image_reader(cockpit, _img_payload(400, 300))
    # Deliver the new identity to both the pin deck and the Reader, as the roster poll does.
    js("""Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
          liveRosterAgents=currentAgents;renderRoster()""")
    wait("promptInput?.value.startsWith('Keep')")
    click('.conversation-preview-close')
    click('.pin-card .pin-number')
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')?.value==='Increase contrast here'")
    click('.conversation-preview-close')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text = js("packets.find(p=>p.type==='submit-prompt').data")
    assert js("promptInput.value") == ''
    assert text.startswith('Overall: "Keep')
    assert 'Note 1: File:' in text and 'Increase contrast' in text
    wait("document.querySelector('.pin-card').hidden")


def test_peer_draft_delivery(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))
    result = js("""(async()=>{
      const tab={machine:'peer',key:'Demo@peer',name:'Demo',agent:{program:'codex'}};
      const target={name:tab.name,mail_instance_id:'a'.repeat(32),mail_agent_id:13,choice:'c',revision:'r'};
      activeRemoteTab=()=>tab;
      voicePeerIdentity=()=>({mail_instance_id:target.mail_instance_id,mail_agent_id:13});
      const sent=[],calls=[],previews=[];
      document.addEventListener('oc:prompt-sending',e=>previews.push(e.detail.attachments.map(a=>a.file instanceof File)));
      let outcome='accepted';
      window.fetch=async (url,opts={})=>{
        const op=url.split('/').pop(),data=JSON.parse(opts.body||'{}');
        calls.push(op);
        if(op==='terminal')return Response.json({enabled:true,epoch:'e',supported:'fresh-managed-pane'});
        if(op==='targets')return Response.json({epoch:'e',targets:[target],truncated:false});
        if(op==='preview')return Response.json({epoch:'e',target});
        if(op==='image-region'){
          if(outcome==='legacy')return Response.json({error:'not_found'},{status:404});
          return Response.json({...__imgPayload,kind:'image-crop',pixels:[0,0,40,30]});
        }
        if(op==='image')return Response.json({path:'/workspace/.orrery-input-images/'+'b'.repeat(32)+'.png'});
        if(op==='prepare'){
          sent.push(data.text);
          return Response.json({epoch:'e',target,state:'prepared',text:data.text,intent:'i',confirmation:'yes'});
        }
        if(op==='commit')return Response.json({state:outcome});
        throw Error(url);
      };
      const proof=OrreryImageRegionNote.restore({target:{ref:'a'.repeat(32)},referenceLabel:'a.png',text:'region',
        version:__imgPayload.image_version,box:[0,0,1000,1000],origWidth:400,origHeight:300});
      const quotes=[{agent:tab.key,path:'a.png',text:'region',comment:'Fix',imageRegionProof:proof},
        {agent:tab.key,path:'b.md',text:'Paragraph',comment:'Trim'}];
      const reader={captureImageRegionPreflight:()=>({prepareCrops:opts=>OrreryImageRegionNote.prepareCropsForSend(quotes,opts)}),
        capturePdfRegionPreflight:()=>null,noteAttachmentEntries:[],bindDocumentAttachments:()=>({quotes})};
      const run=()=>sendPeerPins(tab,reader,{agent:tab.key,pinCard:true,quotes},'Overall review',[],()=>true);
      const first=await run();outcome='unknown';const second=await run();
      outcome='legacy';const third=await run();
      return [first,second,third,sent,calls,toastEl.textContent,previews];
    })()""")
    assert result[:3] == ['accepted','unknown','refused'], result
    assert result[4].count('commit') == 2
    assert result[4].count('image') == 2
    assert result[6] == [[True],[True]]
    assert "[image: '/workspace/.orrery-input-images/" in result[3][0]
    assert 'Note 2: File: "b.md"' in result[3][0]
    assert 'Update ORRERY' in result[5]


def test_persist_files_and_unconfirmed_delivery(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400,300))
    js("""Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
       pinDeck.refresh();document.querySelector('.conversation-preview-close').click();
       sessionStorage.setItem('first','yes')""")
    wait('pinDeck.enabled()')
    js("""pinDeck.add({agent:activeSession(),kind:'document',path:'a.md',text:'Passage',
      documentToken:'a.md',comment:'Change wording',isCurrent:()=>true,
      attachments:[{name:'image.png',file:new File(['abc'],'image.png'),kind:'image',extension:'png'}]},
      null,{append:true})""")
    timing = js("""(async()=>{
      const field=promptInput;
      const t=performance.now();
      for(let i=0;i<50;i++){field.value='Overview '+i;field.dispatchEvent(new Event('input'))}
      const elapsed=performance.now()-t;
      return {elapsed,rows:document.querySelectorAll('.conversation-event').length};
    })()""")
    print('50 draft inputs', timing)
    # The deck captures its delivery callback at mount. Simulate a lost reply after submit.
    js("requestComposerInput=async()=>({status:'unknown'})")
    js.press()
    wait("promptSendBtn.disabled && !document.querySelector('.pin-head button').disabled")
    url=js('location.href')
    tab = json.load(urllib.request.urlopen(urllib.request.Request(CDP + '/json/new?about:blank',method='PUT')))
    other = _WebSocket(tab['webSocketDebuggerUrl'])
    try:
        other.call('Page.enable')
        other.call('Page.navigate',url=url)
        other.call('Page.getFrameTree')
        other.call('Page.bringToFront')
        result = other.call('Runtime.evaluate',awaitPromise=True,returnByValue=True,expression="""(async()=>{
          for(let n=0;n<150&&!window.pinDeck;n++)await new Promise(r=>setTimeout(r,30));
          clearTimeout(reconnectTimer);scheduleReconnect=()=>{};
          currentAgents=[{name:'ReviewFixture',program:'codex',mail_instance_id:'test',mail_agent_id:33,
            provider:'openai',running:true,history_binding:'bound',transcript_path:'/fixture/one.jsonl'}];
          createPane('ReviewFixture',{paneId:'%902',windowId:'@902',width:80,height:20,alternateOn:true,mouseTracking:false});
          setActive('%902');conversationView.open();pinDeck.refresh();
          for(let n=0;n<100&&!document.querySelector('.pin-restore:not([hidden])');n++)await new Promise(r=>setTimeout(r,30));
          return [sessionStorage.getItem('first'),promptSendBtn?.disabled,
            promptInput?.value,
            document.querySelector('.pin-card .prompt-file-name')?.textContent];
        })()""")
        assert result['result'].get('value') == [None,True,'Overview 49','image.png'], result
    finally:
        urllib.request.urlopen(CDP+'/json/close/'+tab['id']).close()
        client.call('Page.bringToFront')


def test_pdf_card_closed(pdf_edit):
    js, wait, client, drag, _ = pdf_edit
    js("""Object.assign(edit.agent,{mail_instance_id:'test',mail_agent_id:33});
      pinDeck.refresh();conversationView.close();conversationView.open();""")
    wait("document.querySelector('.conversation-files .conversation-file')!==null")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth>0")
    wait('pinDeck.enabled()')
    js("document.querySelector('[aria-label=\"Zoom in\"]').click();document.querySelector('.conversation-pdf-region-scroll').scrollTop=60")
    drag(1,(800,1700),(4700,1700))
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
    client.call('Input.insertText',text='Correct the figure caption')
    assert js("document.querySelector('.pin-card .pin-text')?.value==='Correct the figure caption'")
    js("document.querySelector('.conversation-preview-close').click()")
    wait("document.querySelector('.conversation-preview').hidden")
    js("document.querySelector('.pin-number').click()")
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')?.value==='Correct the figure caption'")
    js("document.querySelector('.conversation-preview-close').click()")
    wait("document.querySelector('.conversation-preview').hidden")
    js.press()
    wait('edit.sends===1')
    assert js("packets.find(p=>p.type==='submit-prompt').data.includes('Correct the figure caption')")

@pytest.fixture
def staged(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400,300))
    js.route_uploads()
    js("""Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
      pinDeck.refresh();conversationView.close();conversationView.open();
      window.note=(comment='Review')=>pinDeck.add({agent:activeSession(),kind:'document',path:'a.md',text:'Passage',
        documentToken:'a.md',comment,isCurrent:()=>true},null,{append:true});
      window.quote=(comment,text='The plan')=>readerReply.add({agent:activeSession(),eventId:'one',role:'assistant',ts:'',kind:'text',
        text,comment,isCurrent:()=>true},()=>{});
      window.summary=text=>{const f=promptInput;
        f.value=text;f.dispatchEvent(new Event('input'))};
      window.readDraft=async()=>new Promise(resolve=>{
        const req=indexedDB.open('orrery.desktop.pins.v1');
        req.onsuccess=()=>{const db=req.result,get=db.transaction('drafts').objectStore('drafts').get(pinIdentity());
          get.onsuccess=()=>{db.close();resolve(get.result)}}});""")
    wait("pinDeck.enabled()&&!!document.querySelector('.conversation-inline-image')")
    return js,wait,client


@pytest.mark.parametrize('state', ['question', 'approval'])
def test_pin_to_selected_agent_while_owner_waits(staged, state):
    js, wait, _ = staged
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
      createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      setActive('%901');window.sentNotes=[];
      requestComposerInput=async(target,request)=>{
        sentNotes.push([target.session,request.data]);return {status:'accepted'};
      };
      note('Use this');summary('Review elsewhere');promptRecipients.set(['SecondFixture'])""")
    if state == 'question':
        js("readerApproval={question:t=>t.session==='ReviewFixture',asked:()=>null,waiting:()=>new Set()}")
    else:
        js("readerApproval={question:()=>false,asked:()=>null,waiting:()=>new Set(['ReviewFixture'])}")
    js.press()
    wait("sentNotes.length===1&&!promptBusy")
    assert js("sentNotes[0][0]==='SecondFixture'&&sentNotes[0][1].includes('Use this')&&sentNotes[0][1].includes('Review elsewhere')")
    assert js("!pinDeck.reader.hasReference")


def test_note_batch_retries_only_the_refused_agent(staged):
    js, wait, _ = staged
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
      createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      setActive('%901');window.sentNotes=[];
      requestComposerInput=async(target,request)=>{
        sentNotes.push([target.session,request.data]);
        return {status:sentNotes.length===2?'refused':'accepted'};
      };
      note('Use this');summary('Review both');promptRecipients.set(['ReviewFixture','SecondFixture'])""")
    assert js("!document.querySelector('.prompt-party-list').hidden")
    js("modelSwitch.observe({switching:{SecondFixture:'switching'}});void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending&&toastEl.textContent.includes('SecondFixture')")
    assert js("sentNotes.length===0&&pinDeck.reader.hasReference")
    js("modelSwitch.observe({})")
    js.press()
    wait("sentNotes.length===2&&!promptBusy&&!pinDeck.pending")
    assert js("promptRecipients.names") == ['SecondFixture']
    assert js("sentNotes[0][1]===sentNotes[1][1]&&sentNotes[0][1].includes('Use this')&&sentNotes[0][1].includes('Review both')")
    js.press()
    wait("sentNotes.length===3&&!pinDeck.reader.hasReference")
    assert js("sentNotes.map(n=>n[0])") == ['ReviewFixture', 'SecondFixture', 'SecondFixture']


def test_note_batch_switch_after_first_acceptance(staged):
    js, wait, _ = staged
    js("""for(const [i,name] of ['FirstTarget','LastTarget'].entries()){
          currentAgents.push({...currentAgents[0],name,mail_agent_id:34+i});
          createPane(name,{paneId:'%'+(902+i),windowId:'@'+(902+i),width:80,height:20},{render:false});
        }
        window.sentNotes=[];
        const resolve=resolveComposerTarget;
        resolveComposerTarget=async(...args)=>{
          if(args[0].name==='LastTarget'&&sentNotes.length===1&&!window.moved){
            window.moved=true;setActive('%902');
          }
          return resolve(...args);
        };
        requestComposerInput=async target=>{sentNotes.push(target.session);return {status:'accepted'}};
        note();summary('Keep this');promptRecipients.set(['FirstTarget','LastTarget'])""")
    js.press()
    wait("window.moved&&!promptBusy")
    assert js("sentNotes") == ['FirstTarget']
    js("setActive('%901');conversationView.open()")
    wait("pinDeck.enabled()&&pinDeck.reader.hasReference")
    assert js("promptRecipients.names") == ['LastTarget']
    wait("""(()=>{const r=promptSendBtn.getBoundingClientRect();
        return !promptSendBtn.disabled&&promptSendBtn.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()""")
    js.press()
    wait("!promptBusy&&!pinDeck.reader.hasReference")
    assert js("sentNotes") == ['FirstTarget', 'LastTarget']


@pytest.mark.parametrize('addressed,edited', [(True, False), (True, True), (False, False)])
def test_pin_acceptance_after_switch_clears_only_sent_text(staged, addressed, edited):
    js, wait, _ = staged
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
        createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20},{render:false});
        requestComposerInput=async(target,request)=>{
          window.delivery=[target.session,request.data];
          return new Promise(resolve=>window.accept=()=>resolve({status:'accepted'}));
        };
        note('One note');summary('Sent text');quote('Add a date')""")
    if addressed:
        js("promptRecipients.set(['SecondFixture'])")
    js.press()
    wait("!!window.accept")
    js("setActive('%902')")
    if edited:
        js("summary('New draft')")
    js("accept()")
    wait("!promptBusy&&!promptRecipients.names.length")
    assert js("delivery[0]") == ('SecondFixture' if addressed else 'ReviewFixture')
    assert js("delivery[1].includes('Sent text')&&delivery[1].includes('Add a date')")
    assert not js("readerReply.hasReference")
    js("setActive('%901');conversationView.open()")
    wait("pinDeck.enabled()&&!pinDeck.reader.hasReference")
    assert js("promptInput.value") == ('New draft' if edited else '')
    assert js("promptRecipients.names") == []


def test_fix_1_return_after_unknown(staged):
    js,wait,_ = staged
    js("note();requestComposerInput=async()=>({status:'unknown'})")
    js.press()
    wait("promptSendBtn.disabled&&!document.querySelector('.pin-head button').disabled")
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh();currentAgents[0].mail_agent_id=33;pinDeck.refresh()")
    wait("document.querySelector('.pin-card .pin-text')?.value==='Review'")
    assert js("Boolean(document.querySelector('.pin-restore:not([hidden])'))")
    js("window.confirm=()=>true;document.querySelector('.pin-restore').click()")
    wait("!promptSendBtn.disabled")
    assert not js("packets.some(p=>p.type==='submit-prompt')")


def test_fix_2_keep_summary(staged):
    js,wait,_ = staged
    js("note();summary('Keep this');window.confirm=()=>false")
    js.press('.pin-head [title="Discard draft"]')
    assert js("promptInput?.value") == 'Keep this'
    assert not js("document.querySelector('.pin-card').hidden")
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert js("packets.find(p=>p.type==='submit-prompt').data").startswith('Overall: "Keep this" | Note 1:')


def draw(staged):
    js,wait,client = staged
    js.press('.conversation-inline-image')
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth>0")
    js.press('.conversation-preview-add-image-note')
    x,y,w,h=js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+w*.2,y+h*.2,x+w*.5,y+h*.6)
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")



def compare_demo(js, selector):
    js("""localStorage.removeItem('orrery.demo-mask-locations.v1');
        window.inspectDemo=(selector,on)=>{
          OrreryDemo.refresh({on,identity:{users:['viewer'],hosts:[]},words:['Orchid']});
          const root=document.querySelector(selector);
          const nodes=[root,...root.querySelectorAll(
            'img,svg image,.face,.initials,button,input,textarea,select,[role=button],[aria-label],a')];
          const text=[], walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
          for(let n; (n=walker.nextNode());){
            if(!n.parentElement.closest('.demo-field-mask') && n.parentElement.checkVisibility() && n.data.trim())
              text.push(n.data);
          }
          return [text.join(' '),nodes.map(e=>[
            e.localName,e.title||'',e.getAttribute('aria-label'),e.getAttribute('src'),
            e.matches('input,textarea') ? (e.__demoOverlay?.textContent.trim() ?? e.value) : null,
            e.checkVisibility({opacityProperty:true,visibilityProperty:true}),
            e.matches(':disabled,[aria-disabled=true]'),!!e.closest('[inert]'),getComputedStyle(e).pointerEvents
          ])];
        }""")

    def inspect(on):
        return json.dumps(js(f"inspectDemo({json.dumps(selector)},{json.dumps(on)})"))

    before = inspect(False)
    assert 'Orchid' in before
    assert inspect(True) == before.replace('Orchid', '******')
    assert inspect(False) == before


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_demo_keeps_pin_and_picture_controls(staged):
    js, wait, client = staged
    draw(staged)
    client.call('Input.insertText', text='Review Orchid labels')
    wait("document.querySelector('.pin-card .pin-number')!==null")
    js.press('.conversation-preview-close')
    wait("document.querySelector('.pin-card img')?.naturalWidth>0")
    compare_demo(js, '.pin-card')
    js("""promptFiles.add([new File([Uint8Array.from(atob(%s),c=>c.charCodeAt(0))],
          'Orchid.png',{type:'image/png'})])""" % json.dumps(_img_payload(160, 100)['data']))
    wait("document.querySelector('#promptFiles img')?.naturalWidth>0")
    compare_demo(js, '#promptFiles')


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_demo_keeps_sticker_and_sent_images(cockpit):
    from test_conversation_inline_images import prepare
    from test_sent_note_cards import pasted_wire
    from test_sticker_reply_row import _event

    wire, count = pasted_wire('both')
    refs = [dict(id=str(i)*32, label='Upload.png', kind='image', input_image=True,
                 input_image_slot=i+1) for i in range(count)]
    events = [_event('sticker', '[Sticker] Review Orchid?\n\nYes, proceed'),
              _event('notes', wire.replace('Check here', 'Check Orchid'), input_images=True,
                     input_image_marker='none', input_image_count=count, references=refs)]
    js, wait, _ = prepare(cockpit, events)
    wait("document.querySelector('.sent-crop img')?.naturalWidth>0 && !!document.querySelector('.conversation-sticker-toggle')")
    compare_demo(js, '.conversation-panel')


def test_fix_3_working(staged):
    js,wait,client = staged
    draw(staged)
    client.call('Input.insertText',text='Fix the label')
    js.press('.conversation-preview-close')
    js("currentAgents[0].act_state='work';promptCard.refresh()")
    js.press()
    wait("!promptBusy&&!document.querySelector('.pin-head button')?.disabled")
    assert js("packets.some(p=>p.type==='submit-prompt')"),js("[toastEl.textContent,packets.map(p=>p.type),document.querySelector('.pin-card')?.innerText,promptBusy]")


def test_fix_4_storage_retry(staged):
    js,wait,_ = staged
    js("""const put=IDBObjectStore.prototype.put;window.attempts=0;
      IDBObjectStore.prototype.put=function(...a){if(this.name==='drafts'&&!attempts++){this.transaction.abort();return}
        return put.apply(this,a)};note()""")
    wait("attempts===1")
    js("note('Retry')")
    wait("readDraft().then(d=>d?.notes[1]?.comment==='Retry')")
    assert js("attempts") == 2


def test_fix_5_blank_pin(staged):
    js,wait,_ = staged
    draw(staged)
    assert js("Boolean(document.querySelector('.pin-card .pin-number'))")
    js.press('.conversation-preview-close')
    js('note()')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert 'Note 2:' in js("packets.find(p=>p.type==='submit-prompt').data")


def test_demo_keeps_pin_thumbnail(staged):
    js,wait,client = staged
    draw(staged)
    client.call('Input.insertText',text='Check')
    js("""document.querySelector('.conversation-preview-close').click();
      document.querySelector('.pin-head button:last-child').click();document.documentElement.dataset.demo='on'""")
    assert js("""(()=>{const img=document.querySelector('.pin-hint img');
      return img&&img.checkVisibility({opacityProperty:true,visibilityProperty:true})})()""")


def test_fix_7_batch(staged):
    js,wait,_ = staged
    js("""const put=IDBObjectStore.prototype.put;window.writes=0;
      IDBObjectStore.prototype.put=function(...a){if(this.name==='drafts')writes++;return put.apply(this,a)};
      note();for(let i=0;i<30;i++)summary('Batch '+i);window.dispatchEvent(new Event('pagehide'))""")
    wait("readDraft().then(d=>d?.notes.length===1)")
    assert js("localStorage.getItem(PROMPT_DRAFT_KEY)")== 'Batch 29'
    assert js('writes') == 1


def test_window_only_then_mail_id(cockpit):
    js,wait,_ = _setup_image_reader(cockpit, _img_payload(400,300))
    # Hermes snapshots have no binding_id. Confirm the same mode on both reads.
    js("""conversationView.close();
      const source=OrreryConversationSource.Source.prototype,read=source.read;
      source.read=async()=>({...await read(),mode:'snapshot',before:null,after:'fixture:snapshot'});
      conversationView.open()""")
    wait("document.querySelector('.conversation-inline-image')!==null")
    js("document.querySelector('.conversation-inline-image').click()")
    wait("document.querySelector('.conversation-preview-image')!==null")
    js("""Object.assign(currentAgents[0],{running:true,act_state:'wait'});
      pinDeck.add({agent:activeSession(),kind:'document',path:'a.md',text:'Words',comment:'Edit',
        documentToken:'a.md',isCurrent:()=>true},null,{append:true})""")
    assert js("document.querySelector('.pin-head').innerText.includes('This window only')")
    assert not js("readerReply.hasReference")
    js("Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33});pinDeck.refresh()")
    assert not js("pinDeck.enabled()")
    js("document.dispatchEvent(new Event('oc:agents'))")
    wait("pinDeck.enabled()&&document.querySelector('.pin-text')?.value==='Edit'")
    assert not js("document.querySelector('.pin-head').innerText.includes('This window only')")
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("pinDeck.enabled()")
    assert not js("pinDeck.reader.hasReference")
    js("currentAgents[0].mail_agent_id=33;pinDeck.refresh()")
    wait("pinDeck.enabled()&&document.querySelector('.pin-text')?.value==='Edit'")


def test_window_only_stops_at_relaunch(cockpit):
    js,wait,_ = _setup_image_reader(cockpit, _img_payload(400,300))
    js("""pinDeck.add({agent:activeSession(),kind:'document',path:'a.md',text:'Words',comment:'Edit',
        documentToken:'a.md',isCurrent:()=>true},null,{append:true});
      sessionGroups.get(activeSession()).incarnation='c'.repeat(32);
      Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33});pinDeck.refresh()""")
    wait("pinDeck.enabled()")
    assert not js("pinDeck.reader.hasReference")


def test_last_pin_keeps_overall_attachment(staged):
    js,wait,_ = staged
    js('''note();
      const field=document.getElementById('promptFilePicker'),data=new DataTransfer();
      data.items.add(new File(['text'],'overall.txt',{type:'text/plain'}));
      field.files=data.files;field.dispatchEvent(new Event('change',{bubbles:true}))''')
    wait("promptFiles.entries.length===1")
    js.press('.pin-text')
    js.press('.pin-remove')
    wait("readDraft().then(d=>!d)")
    assert js("promptFiles.entries[0].name")=='overall.txt'
    assert js("promptFiles.entries[0].file.text()")=='text'


def test_pin_attachment_failure_then_send(staged):
    js,wait,_=staged
    js("""note();summary('Together');
      const original=fetch;window.uploadCount=0;
      window.fetch=(url,options)=>url==='/telemetry/prompt-attachment'&&++uploadCount===1?
        Promise.resolve(Response.json({error:'image_folder_full'},{status:403})):original(url,options);
      promptFiles.add([new File(['picture'],'example.png',{type:'image/png'})])""")
    wait("!promptSendBtn.disabled&&promptSendBtn.dataset.pins==='1'")
    js.press()
    wait("!pinDeck.pending&&!promptBusy&&!!document.querySelector('#promptFiles .prompt-upload-note.failed')")
    assert js("pinDeck.reader.hasReference&&promptInput.value==='Together'&&!packets.some(p=>p.type==='submit-prompt')")
    js.press()
    wait('!promptBusy&&!pinDeck.reader.hasReference')
    sent=js("packets.filter(p=>p.type==='submit-prompt')")
    assert js('uploadCount')==2 and len(sent)==1
    assert 'Together' in sent[0]['data'] and 'Note 1:' in sent[0]['data'] and sent[0]['data'].count('[image:')==1


def test_pin_is_never_an_approval_answer(staged):
    js,wait,_ = staged
    js('''note();window.answered=[];
      readerApproval={question:()=>true,asked:()=>null,waiting:()=>new Set(),
        answerDraft:async(_,answer)=>{answered.push(answer);return 'accepted'}};
      promptInput.value='Yes';promptInput.dispatchEvent(new Event('input',{bubbles:true}))''')
    js.press()
    wait("answered.length===1")
    assert js("answered[0]==='Yes'&&!packets.some(p=>p.type==='submit-prompt')&&pinDeck.reader.hasReference")


def test_database_open_failure_is_retried(cockpit):
    js,wait,_ = _setup_image_reader(cockpit, _img_payload(400,300))
    js('''const originalOpen=indexedDB.open.bind(indexedDB);window.opens=0;
      indexedDB.open=(...args)=>{
        if(args[0]==='orrery.desktop.pins.v1'&&!opens++)throw Error('Once');
        return originalOpen(...args);
      };
      Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33});pinDeck.refresh()''')
    wait("opens===1&&pinDeck.enabled()")
    js('''pinDeck.add({agent:activeSession(),kind:'document',path:'a.md',text:'Retry',
      documentToken:'a.md',isCurrent:()=>true},null,{append:true});
      currentAgents[0].mail_agent_id=34;pinDeck.refresh();
      currentAgents[0].mail_agent_id=33;pinDeck.refresh()''')
    wait("pinDeck.enabled()&&pinDeck.reader.document?.quotes[0].text==='Retry'")
    assert js('opens') == 2


def peer_reader(cockpit, kind='image', cold=False):
    js,wait,client = _setup_image_reader(cockpit,_img_payload(400,300))
    js("window.cold="+json.dumps(cold)+";window.peerKind="+json.dumps(kind))
    js("""(()=>{
      conversationView.close();
      const instance='a'.repeat(32),name='Remote',id='a'.repeat(32);
      const machine={slug:'peer',peer_id:'peer',isLocal:false,mail_instance_id:instance,
        connection:{state:'connected',directory_stale:false}};
      const agent={name,peer_id:'peer',isLocal:false,mail_instance_id:instance,agent_id:13,
        running:true,history_binding:'bound',program:'codex',act_state:'wait'};
      const target={name,mail_instance_id:instance,mail_agent_id:13,choice:'c',revision:'r'};
      window.OrreryPeerFixture={...OrreryPeerFixture,isEnabled:()=>true,isLiveOnly:()=>true};
      peerLatestSnapshot={configured:true,machines:[machine],agents:[agent]};
      peerStyleLoaded=true;peerSnapshotConfigState='configured';lastPeerSnapshotRaw=JSON.stringify(peerLatestSnapshot);
      window.cycle=(pending,current=false)=>{
        if(pending)peerSnapshotSettled=peerSnapshotCurrent;
        peerSnapshotPending=Number(pending);peerSnapshotCurrent=current;pinDeck.refresh()
      };
      cycle(false,!cold);
      window.sent=[];window.commits=0;
      const prior=window.fetch;
      window.fetch=async(input,opts={})=>{
        const url=new URL(input,location.href),path=url.pathname,op=path.split('/').pop();
        if(op==='peer-snapshot'){
          if(window.failRoster)throw Error('Peer temporarily unreachable');
          if(window.slowRoster){
            ticks++;
            pinDeck.refresh();
            await new Promise(resolve=>setTimeout(resolve,1000));
          }
          return Response.json(peerLatestSnapshot);
        }
        if(op==='document-media')return new Response(null,{headers:{'Content-Type':'application/pdf'}});
        if(!path.includes('/peer-relay/'))return prior(input,opts);
        if(peerKind==='html'&&op==='conversation')return Response.json({ok:true,events:[
          {id:'page1',kind:'text',role:'assistant',text:'Remote files',files:[
            {kind:'file',label:'old.html',ref:'b'.repeat(32)},
            {kind:'file',label:'report.html',format:'html',ref:id}]}]});
        if(peerKind==='html'&&path.endsWith('/conversation/preview')){
          if(url.searchParams.get('ref')!==id)return Response.json({ok:false,error:'html_update_required'});
          window.htmlQuery=url.search;
          return Response.json({ok:true,kind:'html',document_path:'/remote/report.html',
            text:"<h1 style='margin:0'>Peer page</h1><script>top.postMessage(document.querySelector('h1').textContent,'*')</script>"});
        }
        if(['obj','stl','step'].includes(peerKind)){
          if(op==='conversation')return Response.json({ok:true,events:[{id:'mesh1',kind:'text',role:'assistant',
            text:'Remote model',files:[{kind:'file',label:'part.'+peerKind,ref:id}]}]});
          if(path.endsWith('/conversation/preview')){
            modelReads.push(url.search);return Response.json(remoteModel);
          }
        }
        const label={image:'boat.png',md:'paper.md',pdf:'paper.pdf'}[peerKind];
        if(op==='conversation')return Response.json({ok:true,events:[{id:'img1',kind:'text',role:'assistant',
          text:'Remote file',references:[{id,label,image_origin:'c'.repeat(64),...(peerKind==='pdf'?{pdf_location:'1'.repeat(64)}:{}),kind:peerKind==='image'?'image':'file'}]}]});
        if(path.endsWith('/conversation/preview'))return Response.json(peerKind==='image'?__imgPayload:peerKind==='md'?
          {ok:true,kind:'text',text:'# Paper\\n\\nA passage.',document:id,document_path:'/paper.md'}:
          {ok:true,kind:'pdf',mime:'application/pdf',media:id,label,location:'1'.repeat(64)});
        if(op==='terminal')return Response.json({enabled:true,epoch:'e',supported:'fresh-managed-pane'});
        if(op==='targets')return Response.json({epoch:'e',targets:[target],truncated:false});
        if(op==='preview')return Response.json({epoch:'e',target});
        if(op==='image-region'){
          const {box}=JSON.parse(opts.body);
          return Response.json({...__imgPayload,kind:'image-crop',pixels:box.map((v,i)=>Math.round(v*(i%2?300:400)/10000))});
        }
        if(op==='image')return Response.json({path:'/workspace/.orrery-input-images/'+'b'.repeat(32)+'.png'});
        if(op==='prepare'){
          const {text}=JSON.parse(opts.body);sent.push(text);
          return Response.json({epoch:'e',target,state:'prepared',text,intent:'i',confirmation:'yes'});
        }
        if(op==='commit'){commits++;return Response.json({state:'accepted'})}
        return Response.json({ok:false},{status:404});
      };
      hostPlatform={...hostPlatform,host:'mac'};
      openRemoteAgentTab({...agent},machine);conversationView.open();
      pinDeck.refresh();
    })()""")
    assert js("voicePeerIdentity(activeRemoteTab())?.mail_agent_id") == (None if cold else 13)
    wait("(cold||pinDeck.enabled())&&!!document.querySelector('.conversation-panel:not([hidden]) .conversation-files .conversation-file')")
    return js,wait,client


def peer_model(cockpit,fmt):
    from test_mesh_preview import OBJ, STL
    js,wait,client=peer_reader(cockpit,fmt)
    model=dict(ok=True,kind='mesh',format=fmt,data=base64.b64encode(OBJ if fmt=='obj' else STL).decode(),
               mesh_version='1'*64,document_path='/remote/part.'+fmt,label='part.'+fmt)
    js('window.modelReads=[];window.remoteModel='+json.dumps(model)+';0')
    return js,wait,client


@pytest.mark.parametrize('fmt',['obj','stl'])
def test_peer_mesh_comment(cockpit,fmt):
    js,wait,client=peer_model(cockpit,fmt)
    if not js("!!document.createElement('canvas').getContext('webgl2')"):
        pytest.skip('WebGL 2 unavailable in this browser')
    peer_click(js,client,'.conversation-file')
    wait("!!document.querySelector('.conversation-preview-add-mesh-note')")
    assert js('modelReads')==['?name=Remote&ref='+'a'*32]
    assert js("!document.querySelector('.conversation-reveal,.conversation-file-pin-action')")
    js.press('.conversation-preview-add-mesh-note')
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    wait("document.querySelector('.mesh-views').inert")
    x,y=js("""(async()=>{await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      const b=document.querySelector('.conversation-preview-content canvas').getBoundingClientRect();
      return [b.left+b.width/2-.11*Math.min(b.width,b.height),b.top+b.height/2]})()""")
    _drag(client,x,y,x,y)
    wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText',text='Round here')
    js.press('.conversation-pdf-region-add')
    wait("document.querySelectorAll('.mesh-pin').length===1")
    peer_click(js,client,'.conversation-preview-close')
    js.press('.pin-card .pin-number')
    wait("document.querySelectorAll('.mesh-pin').length===1")
    js.press('#promptSend')
    wait("commits===1&&!pinDeck.reader.hasReference")
    assert js("sent.length===1&&sent[0].includes('Round here')")
    js("setActive('%901')")
    wait("activeSession()==='ReviewFixture'&&!document.querySelector('.conversation-preview-content canvas')")


@pytest.mark.parametrize('fmt,change,message',[
    ('step','0','Export as STL'),
    ('obj','delete remoteModel.data','Update ORRERY'),
    ('obj',"remoteModel.format='stl'",'Invalid 3D'),
    ('stl',"remoteModel.mesh_version='bad'",'Invalid 3D'),
    ('stl',"remoteModel.data='AAAA'.repeat(1398102)",'4 MiB'),
])
def test_peer_mesh_rejected(cockpit,fmt,change,message):
    js,wait,client=peer_model(cockpit,fmt)
    js(change+';0')
    peer_click(js,client,'.conversation-file')
    wait(f"document.querySelector('.conversation-preview-content')?.textContent.includes('{message}')")
    assert js("!document.querySelector('.conversation-preview-content canvas')&&commits===0")
    assert js("modelReads.length")==int(fmt!='step')


def peer_click(js,client,selector):
    x,y=js(f"""(()=>{{const b=document.querySelector('.conversation-panel:not([hidden]) '+{json.dumps(selector)});
      b.scrollIntoView({{block:'nearest',behavior:'instant'}});const r=b.getBoundingClientRect();
      return [r.left+r.width/2,r.top+r.height/2]}})()""")
    for event in ('mousePressed','mouseReleased'):
        client.call('Input.dispatchMouseEvent',type=event,x=x,y=y,button='left',clickCount=1)


@pytest.mark.parametrize('kind',['image','md','pdf'])
def test_peer_open_while_refreshing(cockpit,kind):
    js,wait,client=peer_reader(cockpit,kind)
    js('cycle(true)')
    assert js('voicePeerIdentity(activeRemoteTab())===null')
    peer_click(js,client,'.conversation-files .conversation-file')
    selector={'image':'.conversation-preview-add-image-note','md':'.conversation-preview-markdown p',
              'pdf':'.conversation-preview-add-pdf-note'}[kind]
    wait(f"!!document.querySelector('.conversation-panel:not([hidden]) {selector}')")
    assert js(f"!document.querySelector('.conversation-panel:not([hidden]) {selector}').disabled&&canAddDocumentNotes()")



def test_peer_html_switch_while_loading(cockpit):
    js,wait,client=peer_reader(cockpit,'html')
    js("""(()=>{
      const original=window.fetch;
      window.fetch=async(url,opts)=>{
        const reply=await original(url,opts);
        if(String(url).includes('&html=1'))await new Promise(done=>window.releaseHtml=done);
        return reply;
      };
      window.addEventListener('message',e=>{if(e.data==='Peer page')window.stalePage=true});
    })()""")
    peer_click(js,client,'.conversation-file[data-ref-id^="a"]')
    wait("!!window.releaseHtml")
    js("setActive('%901')")
    wait("activeSession()==='ReviewFixture'")
    js("releaseHtml();new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    assert js("""!window.stalePage&&!document.querySelector('iframe[title="HTML preview"]')""")


@pytest.mark.parametrize('reopen', [False, True], ids=['direct', 'reopen'])
def test_peer_html(cockpit, reopen):
    js,wait,client=peer_reader(cockpit,'html')
    js("window.addEventListener('message',e=>{if(e.data==='Peer page')window.pageOrigin=e.origin})")
    peer_click(js,client,'.conversation-file[data-ref-id^="b"]')
    wait("document.querySelector('.conversation-preview-content')?.textContent==='Update ORRERY on the other PC to preview HTML.'")
    peer_click(js,client,'.conversation-preview-close')
    page='.conversation-file[data-ref-id^="a"]'
    peer_click(js,client,page)
    wait("window.pageOrigin==='null'")
    assert js("htmlQuery") == '?name=Remote&ref='+'a'*32+'&html=1'
    frame="""document.querySelector('iframe[title="HTML preview"]')"""
    assert js(frame+".contentDocument.querySelector('iframe').getAttribute('sandbox')")=='allow-scripts'
    actions=js("[...document.querySelectorAll('.conversation-preview-head button')].map(b=>b.title)")
    assert not {'Open in browser','Save text','Pin file to this conversation'} & set(actions)
    wait("""!!document.querySelector('.conversation-preview [aria-label="Select area"]')""")
    peer_click(js,client,'.conversation-preview [aria-label="Add notes"]')
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    x,y=js("(()=>{const r="+frame+".getBoundingClientRect();return [r.x+24,r.y+22]})()")
    for kind,held in [('mousePressed',1),('mouseReleased',0)]:
        client.call('Input.dispatchMouseEvent',type=kind,x=x,y=y,clickCount=2,button='left',buttons=held)
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
    assert js("""document.querySelector('[title="Edit text"]')===null""")
    client.call('Input.insertText',text='Revise this heading')
    peer_click(js,client,'[aria-label="Add quote"]')
    if reopen:
        peer_click(js,client,'.conversation-preview-close')
        wait("!"+frame)
        js("window.pageOrigin=null;window.htmlQuery=null")
        js.press('.pin-card .pin-number')
        wait("window.pageOrigin==='null'")
        assert js("htmlQuery") == '?name=Remote&ref='+'a'*32+'&html=1'
    js.press('#promptSend')
    wait("commits===1&&!pinDeck.reader.hasReference")
    assert js("sent[0].includes('Revise this heading')&&sent[0].includes('/remote/report.html')")
    peer_click(js,client,page)
    wait(frame+"!==null")
    js("setActive('%901')")
    wait("activeSession()==='ReviewFixture'&&!"+frame)


def peer_draw(cockpit):
    js,wait,client=peer_reader(cockpit)
    peer_click(js,client,'.conversation-file')
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth>0")
    peer_click(js,client,'.conversation-preview-add-image-note')
    x,y,w,h=js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+w*.2,y+h*.2,x+w*.5,y+h*.6)
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
    client.call('Input.insertText',text='Start')
    peer_click(js,client,'.conversation-preview-close')
    peer_click(js,client,'.pin-text')
    js("window.original=document.activeElement;original.setSelectionRange(5,5)")
    assert js("original.value==='Start'")
    return js,wait,client


@pytest.mark.parametrize('restart', ['reload', 'owner', 'eviction'])
def test_peer_image_renewal_stays_on_original_machine(cockpit, restart):
    js, wait, client = peer_draw(cockpit)
    if restart == 'reload':
        client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
        reload_page(client, "typeof pinIdentity==='function'&&!window.__img")
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
        peer_reader(cockpit)
        wait("pinDeck.enabled()&&pinDeck.reader.notes.length===1")
    js("window.expiryStatus=" + ('400' if restart == 'owner' else '410'))
    js("""(()=>{
      const prior=fetch;
      window.recovery={history:0,crops:[],writes:0};
      const history=window.peerImageHistory;
      window.peerImageHistory=(...args)=>{
        const source=history(...args);
        return {read(...options){recovery.history++;return source.read(...options)}};
      };
      window.fetch=async(input,options={})=>{
        const path=new URL(input,location.href).pathname;
        if(path.endsWith('/conversation/image-region')){
          const body=JSON.parse(options.body);
          recovery.crops.push([path,body]);
          if(body.ref==='a'.repeat(32))return Response.json({error:'reference_expired'},{status:expiryStatus});
        }
        if(path.endsWith('/peer/view/conversation')){
          return Response.json({ok:true,events:[{id:'img1',kind:'text',role:'assistant',text:'Remote file',
            files:[{ref:'b'.repeat(32),label:'boat.png',image_origin:'c'.repeat(64),kind:'image'}]}]});
        }
        if(path.endsWith('/image'))recovery.writes++;
        return prior(input,options);
      };
      void sendPrompt({fromSendButton:true});void sendPrompt({fromSendButton:true});
    })()""")
    wait("commits===1||!!document.querySelector('.image-text-review')||!!toastEl.textContent")
    assert js("commits===1&&sent.length===1&&recovery.history===1&&recovery.writes===1"), js("[recovery,toastEl.textContent,pinDeck.visible,pinDeck.pending,document.querySelector('.image-text-review')?.textContent]")
    first, second = js("recovery.crops")
    assert first[0] == second[0] == '/telemetry/peer-relay/peer/view/conversation/image-region'
    assert second[1] == dict(first[1], ref='b' * 32)


@pytest.mark.parametrize('stage',['preview','prepare','commit'])
def test_peer_note_recovery_after_stale_roster(cockpit,stage):
    js,wait,client=peer_draw(cockpit)
    js.press('#promptInput')
    client.call('Input.insertText',text='Review this')
    js("window.breakAt="+json.dumps(stage))
    js("""(()=>{
      const prior=fetch;
      window.stale=value=>{
        peerLatestSnapshot.machines[0].connection.directory_stale=value;
        pinDeck.refresh();
      };
      window.fetch=async(input,opts)=>{
        const response=await prior(input,opts);
        if(String(input).endsWith('/terminal/'+breakAt)){
          stale(true);
          window.lostOwner=pinIdentity()===null;
          if(breakAt==='commit')throw Error('Reply lost');
        }
        return response;
      };
    })()""")
    js.press()
    wait("window.lostOwner&&!promptBusy")
    message=js('toastEl.textContent')
    js('stale(false)')
    wait("document.querySelector('.pin-card .pin-text')?.value==='Start'")
    assert js("promptInput.value")=='Review this'
    if stage=='commit':
        assert js("commits===1&&pinDeck.pending&&promptSendBtn.disabled")
        assert js("document.querySelector('.pin-head').textContent.includes('Check delivery')")
    else:
        assert js("commits===0&&pinDeck.enabled()&&!promptSendBtn.disabled"),message
        assert 'Not sent' in message and 'try again' in message
        js("window.breakAt=''")
        js.press()
        wait("commits===1&&!pinDeck.reader.hasReference")


@pytest.mark.parametrize('action',['send','switch'])
def test_note_tooltip_clears_with_the_count(staged,action):
    js,wait,client=staged
    js("note('First');note('Second')")
    wait("promptSendBtn.dataset.pins==='2'&&!promptSendBtn.disabled")
    x,y=js("(()=>{const r=promptSendBtn.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
    client.call('Input.dispatchMouseEvent',type='mouseMoved',x=x,y=y)
    wait("OrreryTooltip.isOpen()&&OrreryTooltip.element().textContent.includes('2 notes')")
    if action=='send':
        js.press()
    else:
        js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("!pinDeck.reader.hasReference&&!promptSendBtn.dataset.pins")
    assert not js("OrreryTooltip.resolveLabel(promptSendBtn).includes('2 notes')")
    assert not js("OrreryTooltip.isOpen()&&OrreryTooltip.element().textContent.includes('2 notes')")


def test_peer_typing_across_two_polls_and_sending(cockpit):
    js,wait,client=peer_draw(cockpit)
    js("window.ticks=0;window.slowRoster=true;void peerSnapshotPoll()")
    for n in (1,2):
        wait(f"ticks==={n}&&peerSnapshotPending")
        assert js("document.activeElement===original&&original.isConnected")
        client.call('Input.insertText',text=f' {n}')
        if n==1:
            wait("!peerSnapshotPending")
            assert js("document.activeElement===original")
            client.call('Input.insertText',text=' again')
    assert js('!voicePeerIdentity(activeRemoteTab())&&peerSnapshotPending===1')
    js.press()
    wait("commits===1||!!toastEl.textContent")
    assert js("commits===1&&sent[0].includes('Start 1 again 2')"),js("toastEl.textContent")


def test_peer_failure_preserves_draft_and_stops_send(cockpit):
    js,wait,client=peer_draw(cockpit)
    js("window.failRoster=true;pollPeerSnapshot()")
    assert js("original.isConnected&&original===document.activeElement")
    client.call('Input.insertText',text=' after failure')
    js.press()
    js("new Promise(done=>setTimeout(done,150))")
    assert js("!sent.length&&!commits&&original.value==='Start after failure'")
    js("window.failRoster=false;pollPeerSnapshot()")
    assert js("original.isConnected&&pinDeck.enabled()")
    js("peerLatestSnapshot.agents[0].agent_id=14;pinDeck.refresh()")
    assert js("!pinDeck.enabled()&&!original.isConnected&&!commits")



@pytest.mark.parametrize('kind',['image','pdf'])
def test_peer_first_verification_enables_open_file(cockpit,kind):
    js,wait,client=peer_reader(cockpit,kind,cold=True)
    peer_click(js,client,'.conversation-file')
    wait("!!document.querySelector('.conversation-preview-image,.conversation-preview iframe')")
    js("window.viewBefore=document.querySelector('.conversation-preview-image,.conversation-preview iframe');pollPeerSnapshot()")
    wait(f"document.querySelector('.conversation-preview-add-{kind}-note')?.disabled===false")
    assert js("viewBefore.isConnected")


@pytest.mark.parametrize('change',[
    "agents[0].agent_id=14","machines[0].mail_instance_id='d'.repeat(32)",
    "machines[0].slug='another'","machines[0].connection.directory_stale=true","agents[0].running=false",
])
def test_peer_changes_while_preparing_never_commit(cockpit,change):
    js,wait,client=peer_draw(cockpit)
    js("""const priorFetch=fetch;window.fetch=async(input,opts)=>{
      const response=await priorFetch(input,opts);
      if(String(input).endsWith('/prepare')){peerLatestSnapshot."""+change+""";pinDeck.refresh()}
      return response;
    }""")
    js.press()
    wait("sent.length===1&&!promptBusy")
    assert js("commits===0&&!voicePeerIdentity(activeRemoteTab(),true)")


def test_peer_failed_poll_keeps_dictation_and_file(cockpit):
    js,wait,client=peer_draw(cockpit)
    js("""const field=document.getElementById('promptFilePicker'),data=new DataTransfer();
      data.items.add(new File(['text'],'overall.txt',{type:'text/plain'}));
      field.files=data.files;field.dispatchEvent(new Event('change',{bubbles:true}))""")
    wait("!!document.querySelector('#promptFiles .prompt-attachment')")
    js.press('#promptInput')
    js("window.failRoster=true;pollPeerSnapshot()")
    client.call('Input.insertText',text='Still here')
    js("promptInput.spokenDraft={text:promptInput.value};window.failRoster=false;pollPeerSnapshot()")
    assert js("promptInput.spokenDraft.text==='Still here'&&promptInput.value==='Still here'")
    assert js("document.querySelector('#promptFiles .prompt-attachment').textContent.includes('overall.txt')")


@pytest.mark.parametrize('mode',['alone','words','voice','photo','work','refusal'])
def test_one_composer(staged,mode):
    js,wait,client=staged
    js("note()")
    assert not js("document.querySelector('.pin-send')!==null")
    if mode=='work':
        js("currentAgents[0].act_state='work';promptCard.refresh()")
    if mode in ('words','photo','refusal'):
        js.press('#promptInput')
        client.call('Input.insertText',text='Together')
    if mode=='voice':
        from test_voice_fold import VOICE_STUBS
        js(VOICE_STUBS)
        js.press('#voiceStart')
        wait("typeof finishStartup==='function'")
        js("finishStartup()")
        wait("voiceStatus.textContent==='Listening'")
        js("emit({generation:window.generation??0,text:'Together'})")
        wait("promptInput.value==='Together'")
        js.press('#voiceClose')
    if mode in ('photo','refusal'):
        js("""const dt=new DataTransfer();dt.items.add(new File(['picture'],'example.png',{type:'image/png'}));
          promptFiles.add(dt.files)""")
    if mode=='refusal':
        js("requestComposerInput=async()=>({status:'refused'})")
    wait("!promptSendBtn.disabled&&promptSendBtn.dataset.pins==='1'")
    assert not js("promptSendBtn.title.includes('Stop')")
    js.press()
    wait('!promptBusy&&!pinDeck.reader.hasReference' if mode!='refusal' else "toastEl.textContent.includes('Not sent')")
    if mode=='refusal':
        assert js("promptInput.value==='Together'&&promptFiles.entries.length===1&&pinDeck.reader.hasReference")
        return
    sent=js("packets.filter(p=>p.type==='submit-prompt'&&p.mode!=='queue-status')")
    assert len(sent)==1 and 'Note 1: File: "a.md"' in sent[0]['data']
    assert ('Overall: "Together"' in sent[0]['data']) == (mode not in ('alone','work'))
    if mode=='photo':
        assert 'Overall attachments: "example.png' in sent[0]['data'] and sent[0]['data'].count('[image:')==1
    if mode=='work':
        assert sent[0].get('mode')=='queue'
    assert js("!promptInput.value&&!promptFiles.entries.length")


@pytest.mark.parametrize('hidden', [False, True])
def test_one_composer_command(staged, hidden):
    js,wait,client=staged
    js("note();promptInput.value='/compact';promptInput.dispatchEvent(new Event('input',{bubbles:true}))")
    if hidden:
        js("document.querySelector('.pin-card').style.visibility='hidden'")
        assert not js("pinDeck.visible")
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert js("packets.find(p=>p.type==='submit-prompt').data")=="/compact"
    assert js("pinDeck.reader.hasReference")


def test_one_composer_old_draft(staged):
    js,wait,client=staged
    js("""(async()=>{
      const key=pinIdentity();
      currentAgents[0].mail_agent_id=34;pinDeck.refresh();
      const db=await new Promise(resolve=>{const req=indexedDB.open('orrery.desktop.pins.v1');
        req.onsuccess=()=>resolve(req.result)});
      const tx=db.transaction('drafts','readwrite');
      tx.objectStore('drafts').put({revision:'old',summary:'Old draft',pending:false,collapsed:false,
        notes:[{path:'old.md',text:'Old quote',comment:'Old comment',attachments:[]}],
        attachments:[{name:'photo.png',kind:'image',extension:'png',file:new File(['abc'],'photo.png')}]},key);
      await new Promise(resolve=>tx.oncomplete=resolve);db.close();
      summary('Other text');
      await promptFiles.add([new File(['test'],'other.txt',{type:'text/plain'})]);
      currentAgents[0].mail_agent_id=33;pinDeck.refresh();
    })()""")
    wait("pinDeck.enabled()&&pinDeck.reader.hasReference")
    assert js("promptInput.value==='Other text'&&promptFiles.entries[0]?.name==='other.txt'")
    js.press('.pin-head [title="Collapse"]')
    wait("readDraft().then(d=>d?.collapsed&&d.summary==='Old draft'&&d.attachments.length===1)")
    js.press('.pin-head [aria-label="Expand"]')
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("pinDeck.enabled()&&!pinDeck.reader.hasReference")
    js("summary('');promptFiles.clear();currentAgents[0].mail_agent_id=33;pinDeck.refresh()")
    wait("promptInput.value==='Old draft'&&promptFiles.entries.length===1&&pinDeck.enabled()")
    wait("readDraft().then(d=>d?.notes.length===1&&!('summary' in d)&&!('attachments' in d))")
    js.press('#promptInput')
    client.call('Input.insertText',text=' edited')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    sent=js("packets.find(p=>p.type==='submit-prompt').data")
    assert all(word in sent for word in ('Old draft','edited','photo.png','Old quote','Old comment'))
    assert 'other.txt' not in sent and 'Other text' not in sent
    wait("!promptBusy&&!promptInput.value&&!promptFiles.entries.length")


@pytest.mark.parametrize('mode',['sticker','converse'])
def test_one_composer_independent_delivery(staged,mode):
    js,wait,_=staged
    js("note();summary('My draft')")
    js("""(async mode=>{
      const target=captureComposerTarget(),name=target.session,text='Independent';
      const record={name,target,vocabulary:composerVocabulary(name),draft:text,singlePane:true};
      await sendPreparedPrompt([record],text,v=>v,()=>true,[],false,null,null,
        {manageDraft:false,quiet:true,sticker:mode==='sticker',voice:mode==='converse',converse:mode==='converse'});
    })("""+json.dumps(mode)+")")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)")==['Independent']
    assert js("pinDeck.reader.hasReference&&promptInput.value==='My draft'")


def test_one_composer_screens(staged):
    js,wait,client=staged
    client.call('Emulation.setDeviceMetricsOverride',width=1350,height=900,deviceScaleFactor=1,mobile=False)
    draw(staged)
    client.call('Input.insertText',text='Increase contrast in this area.')
    js.press('.conversation-preview-close')
    js.press('#promptInput')
    client.call('Input.insertText',text='Keep the rest of the figure unchanged.')
    for state in ('before','after'):
        if state=='after':
            js.press()
            wait("!pinDeck.reader.hasReference&&!!document.querySelector('.conversation-submission')")
        client.call('Input.dispatchMouseEvent',type='mouseMoved',x=32,y=700)
        js("new Promise(resolve=>setTimeout(resolve,850))")


def test_one_composer_steer(staged):
    js,wait,_=staged
    js("""socket={readyState:WebSocket.OPEN};
       sessionGroups.get(activeSession()).incarnation='a'.repeat(32);
       currentAgents[0].act_state='work';
       window.send=packet=>{packets.push(packet);
         if(packet.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'}));
         return true};
       note();summary('Now');promptCard.refresh()""")
    js.press('#promptSendOptions')
    assert js("!promptSendCurrent.disabled")
    js.press('#promptSendCurrent')
    wait("packets.some(p=>p.type==='steer-prompt')")
    assert js("packets.some(p=>p.steerVersion===2&&p.data.includes('Note 1: File:'))")
    assert not js("packets.some(p=>p.type==='submit-prompt')")

def test_fold_keeps_composer(staged):
    js,wait,client=staged
    js("note();currentAgents[0].act_state='work';promptCard.refresh()")
    js.press('#promptInput')
    client.call('Input.insertText',text='Park me')
    js("promptFiles.add([new File(['example'],'photo.png',{type:'image/png'})])")
    wait("!promptFiles.pending&&promptFiles.entries.length===1")
    js.press('.pin-head [title="Collapse"]')
    assert js("promptInput.value==='Park me'&&promptFiles.entries.length===1&&!promptSendBtn.dataset.pins")
    assert js("document.querySelector('.pin-head').innerText.includes('Not attached')")
    js.press()
    wait("!promptBusy&&!promptInput.value&&!promptFiles.entries.length")
    sent=js("packets.find(p=>p.type==='submit-prompt').data")
    assert 'Park me' in sent and './.orrery-input-images/' in sent and 'Note 1:' not in sent
    wait("readDraft().then(d=>d?.collapsed&&!('summary' in d)&&!('attachments' in d))")
    # The outgoing bubble crosses the card while flying from the composer.
    wait("document.querySelector('.conversation-submission')?.getAnimations().length===0")
    js.press('.pin-head [title="Expand"]')
    assert js("!promptInput.value&&!promptFiles.entries.length&&promptSendBtn.dataset.pins==='1'")


def test_fold_allows_stop(staged):
    js,wait,_=staged
    js("note();currentAgents[0].act_state='work';promptCard.refresh()")
    js.press('.pin-head [title="Collapse"]')
    js.press()
    wait("packets.some(p=>p.type==='interrupt')")
    assert js("pinDeck.reader.hasReference")



@pytest.mark.parametrize('mixed',[False,True])
def test_message_comments_with_overall(reader,mixed):
    js,wait,client,select,write,key=reader
    js("Object.assign(currentAgents[0],{act_state:'wait',running:true});pinDeck.refresh()")
    wait('pinDeck.enabled()')
    for text,comment in [(FIRST,'Set a limit.'),(SECOND,'Check again.')]:
        select(text)
        write(comment)
        key('Enter',13)
    if mixed:
        assert js("""pinDeck.add({agent:activeSession(),kind:'document',path:'cache.md',text:'Read policy',
          documentToken:'cache.md',comment:'Update this.',isCurrent:()=>true},null,{append:true})""")
    js.press('#promptInput')
    client.call('Input.insertText',text='Review the cache.')
    js.press()
    wait("!promptBusy&&!pinDeck.pending")
    assert js("packets.some(p=>p.type==='submit-prompt')"),js("[toastEl.textContent,promptSendBtn.title]")
    sent=js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)")
    assert len(sent)==1 and all(x in sent[0] for x in (FIRST,SECOND,'Set a limit.','Check again.','Review the cache.'))
    if not mixed:
        assert 'Comment on quote 2:' in sent[0]
        return
    assert 'Update this.' in sent[0] and 'Note 3:' in sent[0]
    assert 'assistant · 2026-11-01T04:00:00Z · Recorded message: one' in sent[0]
    wait("!!document.querySelector('.conversation-submission .sent-notes')")
    js("conversationView.followLatest?.();new Promise(r=>setTimeout(r,800))")


def press_without_receipt(js,wait,late):
    js("""const original=requestComposerInput;
          requestComposerInput=async(target,request,onLate)=>{
            requestComposerInput=original;
            window.sent=request.data;
            return new Promise(resolve=>{
              window.accept=()=>resolve({status:'accepted'});
              window.defer=()=>{window.accept=()=>onLate({status:'accepted'});resolve({status:'unknown'});};
            });
          }""")
    js.press()
    wait('Boolean(window.accept)')
    if late:
        js('defer()')
        wait("Boolean(document.querySelector('.pin-restore:not([hidden])'))")


@pytest.mark.parametrize('late',[False,True],ids=['receipt','late-receipt'])
@pytest.mark.parametrize('added',['text','comment'])
def test_pin_receipt_keeps_only_new_work(staged,late,added):
    js,wait,_=staged
    js("note('Shorter');summary('Review both')")
    if added=='text':
        js("quote('Add a date')")
    press_without_receipt(js,wait,late)
    if added=='text':
        js("summary('Review both and add the results')")
    else:
        assert js("quote('Add a date')")
    js('accept()')
    wait('!promptBusy&&!pinDeck.pending')
    assert js("sent.includes('Shorter')&&sent.includes('Review both')&&!sent.includes('results')")
    assert js("sent.includes('Add a date')")==(added=='text')
    assert js("promptInput.value")==('Review both and add the results' if added=='text' else '')
    assert js("readerReply.messages.map(item=>item.comment)")==(['Add a date'] if added=='comment' else [])


@pytest.mark.parametrize('edit',[False,True],ids=['added','edited'])
@pytest.mark.parametrize('late',[False,True],ids=['receipt','late-receipt'])
def test_pin_receipt_removes_only_unchanged_comments(staged,edit,late):
    js,wait,_=staged
    js("note('Shorter');summary('Review both');quote('Add a date')")
    if edit:
        assert js("quote('Check the price','The budget')")
    press_without_receipt(js,wait,late)
    if edit:
        js("""const box=document.querySelector('[aria-label="Comment on quote 2"]');
              box.value='Check the cost';box.dispatchEvent(new Event('input'))""")
    else:
        assert js("quote('Check the cost','The budget')")
    js('accept()')
    wait('!promptBusy&&!pinDeck.pending')
    assert js('promptInput.value')==''
    js('void sendPrompt()')
    wait("packets.some(p=>p.type==='submit-prompt')")
    first,second=js("[sent,packets.find(p=>p.type==='submit-prompt').data]")
    assert 'Add a date' in first and ('Check the price' in first)==edit and 'Check the cost' not in first
    assert 'Check the cost' in second and 'The budget' in second
    assert not any(text in second for text in ('The plan','Add a date','Check the price','Shorter','Review both'))


@pytest.mark.parametrize('mode',['folded','terminal'])
def test_one_composer_ordinary_send(staged,mode):
    js,wait,client=staged
    js('note()')
    if mode=='folded':
        js.press('.pin-head [title="Collapse"]')
        wait('readDraft().then(d=>d?.collapsed===true)')
        js('currentAgents[0].mail_agent_id=34;pinDeck.refresh()')
        wait('pinDeck.enabled()&&!pinDeck.reader.hasReference')
        js('currentAgents[0].mail_agent_id=33;pinDeck.refresh()')
        wait("pinDeck.collapsed&&pinDeck.reader.hasReference&&!promptInput.value")
    else:
        js('conversationView.close()')
    js.press('#promptInput')
    client.call('Input.insertText',text='Ordinary')
    assert not js('promptSendBtn.dataset.pins')
    js.press()
    wait("!promptBusy&&packets.some(p=>p.type==='submit-prompt')")
    assert js("packets.find(p=>p.type==='submit-prompt').data")=='Ordinary'
    assert js('pinDeck.reader.hasReference')
    if mode=='folded':
        # The outgoing bubble crosses the Expand button on its way from the composer.
        wait("document.querySelector('.conversation-submission')?.getAnimations().length===0")
        js.press('.pin-head [title="Expand"]')
        assert not js('promptInput.value')
    else:
        js('conversationView.open()')
    wait("promptSendBtn.dataset.pins==='1'")

def compose_with_photo(staged):
    js,wait,client=staged
    js.press('#promptInput')
    client.call('Input.insertText',text='Keep this')
    js("promptFiles.add([new File(['picture'],'mine.png',{type:'image/png'})])")
    wait("!promptFiles.pending&&promptFiles.entries.length===1")


def test_review_switch_fold_return(staged):
    js,wait,_=staged
    js("note();currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("pinDeck.enabled()&&!pinDeck.reader.hasReference")
    compose_with_photo(staged)
    js("currentAgents[0].mail_agent_id=33;pinDeck.refresh()")
    wait("pinDeck.enabled()&&pinDeck.reader.hasReference")
    js.press('.pin-head [title="Collapse"]')
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("pinDeck.enabled()&&!pinDeck.reader.hasReference")
    assert js("promptInput.value==='Keep this'&&promptFiles.entries[0]?.name==='mine.png'")


def test_review_trash_only_notes(staged):
    js,wait,_=staged
    compose_with_photo(staged)
    js("note();window.confirm=()=>true")
    js.press('.pin-head [title="Discard draft"]')
    assert js("!pinDeck.reader.hasReference&&promptInput.value==='Keep this'&&promptFiles.entries[0]?.name==='mine.png'")


@pytest.mark.parametrize('mode',['command','terminal','answer'])
def test_review_no_copy(staged,mode):
    js,wait,client=staged
    js("note()")
    if mode=='terminal':
        js('conversationView.close()')
    if mode=='answer':
        js("readerApproval={question:()=>true,asked:()=>null,waiting:()=>new Set()}")
    js.press('#promptInput')
    client.call('Input.insertText',text='/compact' if mode=='command' else 'Yes')
    js("new Promise(r=>setTimeout(r,350))")
    assert js("readDraft().then(d=>d.notes.length===1&&!('summary' in d)&&!('attachments' in d))")


def test_note_buttons_while_another_note_is_edited(staged):
    js,wait,_=staged
    js("""note();note('Second');
      const field=document.querySelector('.pin-line:last-child input[type=file]'),data=new DataTransfer();
      data.items.add(new File(['text'],'own.txt',{type:'text/plain'}));
      field.files=data.files;field.dispatchEvent(new Event('change',{bubbles:true}))""")
    wait("pinDeck.reader.notes[1].attachments?.length===1")
    js.press('.pin-text')
    js.press('.pin-line:last-child .prompt-file-remove')
    assert js("pinDeck.reader.notes[1].attachments.length")==0
    js("document.querySelector('.pin-text').focus()")
    js.press('.pin-line:last-child .pin-number')
    assert js("document.activeElement.value")=='Second'
    js("document.querySelector('.pin-text').focus()")
    js.press('.pin-line:last-child .pin-remove')
    assert js("pinDeck.reader.notes.map(note=>note.comment)")==['Review']


def test_review_last_pin_plain_text(staged):
    js,wait,_=staged
    js("note();summary('Plain')")
    js.press('.pin-text')
    js.press('.pin-remove')
    assert not js('pinDeck.reader.hasReference')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert js("packets.find(p=>p.type==='submit-prompt').data")=='Plain'


def test_review_note_file_can_steer(staged):
    js,wait,_=staged
    js("""socket={readyState:WebSocket.OPEN};sessionGroups.get(activeSession()).incarnation='a'.repeat(32);
        currentAgents[0].act_state='work';
        pinDeck.add({agent:activeSession(),kind:'document',path:'a.md',text:'Passage',
          documentToken:'a.md',comment:'Check',isCurrent:()=>true,
          attachments:[{name:'chart.png',kind:'image',extension:'png',file:new File(['abc'],'chart.png')}]},null,{append:true});
        summary('Now');promptCard.refresh()""")
    js.press('#promptSendOptions')
    assert js("!promptSendCurrent.disabled")
    assert not js("packets.some(p=>p.type==='steer-prompt')")


def test_review_converse_typed(staged):
    js,wait,_=staged
    js("note();voiceDock.setAttribute('data-converse','');summary('Only this')")
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    assert js("packets.find(p=>p.type==='submit-prompt').data")=='Only this'
    assert js("pinDeck.reader.hasReference")
