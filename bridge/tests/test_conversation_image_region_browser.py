"""Browser regression tests for review items M1, M3, M4, M5, M6, M8, and M9."""
import base64
import io
import json

from PIL import Image
import pytest

from test_conversation_review_regressions import cockpit, stable_roster


def _img_payload(w, h, color='#4488cc', sha='a' * 64):
    buf = io.BytesIO()
    Image.new('RGB', (w, h), color).save(buf, format='PNG')
    return dict(ok=True, kind='image', mime='image/png', data=base64.b64encode(buf.getvalue()).decode(),
                width=w, height=h, orig_width=w, orig_height=h, image_version=sha)


def _setup_image_reader(cockpit, payload, *, remote=False, running=True):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js('conversationView.close()')
    js('window.__imgPayload=' + json.dumps(payload))
    js("""(() => {
      window.__img={calls:[],uploads:[],version:window.__imgPayload.image_version,remote:""" + ('true' if remote else 'false') + """,running:""" + ('true' if running else 'false') + """};
      const prior=window.fetch;
      window.fetch=(input,options)=>{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.pathname==='/telemetry/prompt-attachment'){
          window.__img.uploads.push(JSON.parse(options.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+'b'.repeat(32)+'.png'}));
        }
        return prior(input,options);
      };
      const source=OrreryConversationSource.Source.prototype;
      source.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
        events:[{id:'img1',kind:'tool',role:'assistant',text:'mcp__orrery_mail__show_files',
          references:[{id:'a'.repeat(32),label:'shot.png',kind:'image'}]}]});
      source.reference=async(id,opts={})=>({...window.__imgPayload,image_version:window.__img.version});
      source.imageRegion=async(body)=>{
        window.__img.calls.push(body);
        if(body.image_version!==window.__img.version){
          const err=new Error('The file changed during this read. Select it again.');
          err.code='preview_changed';throw err;
        }
        if(body.box){
          const [x0,y0,x1,y1]=body.box,w=window.__imgPayload.orig_width,h=window.__imgPayload.orig_height;
          return {ok:true,kind:'image-crop',mime:'image/png',data:window.__imgPayload.data,
            crop_width:10,crop_height:10,
            pixels:[Math.round(x0*w/10000),Math.round(y0*h/10000),Math.round(x1*w/10000),Math.round(y1*h/10000)],
            orig_width:w,orig_height:h,image_version:window.__img.version};
        }
        return {ok:true};
      };
      if(!window.__img.running){
        window.__origNamed=namedComposerTarget;
        namedComposerTarget=()=>null;
        currentAgents=[{name:'ReviewFixture',program:'codex',provider:'openai',running:false,history_binding:'bound',transcript_path:'/fixture/one.jsonl'}];
      }
      conversationView.open();
    })()""")
    wait("document.querySelector('.conversation-inline-image')!==null")
    js("document.querySelector('.conversation-inline-image').click()")
    wait("document.querySelector('.conversation-preview-image')!==null")
    return js, wait, client


def _drag(client, x0, y0, x1, y1):
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x0, y=y0)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=x0, y=y0, button='left', buttons=1, clickCount=1)
    # CDP can drop pointer capture mid-drag if mouseMoved omits the held button.
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x1, y=y1, button='left', buttons=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x1, y=y1, button='left', buttons=0, clickCount=1)


def _add_note(js, wait, client, text='check this'):
    r = js("(()=>{const b=document.querySelector('.conversation-preview-image').getBoundingClientRect();return {l:b.left,t:b.top,w:b.width,h:b.height};})()")
    _drag(client, r['l'] + r['w'] * 0.2, r['t'] + r['h'] * 0.2, r['l'] + r['w'] * 0.5, r['t'] + r['h'] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    js("const ta=document.querySelector('.conversation-pdf-region-editor textarea');ta.value=" + json.dumps(text) + ";ta.dispatchEvent(new Event('input',{bubbles:true}));")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-number').length>=1")


def staged_image(cockpit, reload=False):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))
    configure = """conversationView.close();
      Object.assign(currentAgents[0],{mail_instance_id:'fixture',mail_agent_id:33,act_state:'wait',running:true});
      pinDeck.refresh();window.lookups=0;window.delivered=[];
      window.newGrant='a'.repeat(32);
      window.pageForNote=()=>({agent:'ReviewFixture',mode:'cursor',after:'1'.repeat(24)+':44',
        file_pin_scope:'c'.repeat(64),events:[{id:'12',kind:'tool',role:'assistant',
          text:'mcp__orrery_mail__show_files',references:[{kind:'image',label:'chart.png',id:newGrant,
            file_pin_key:'d'.repeat(64),image_origin:'e'.repeat(64)}]}]});
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        if(options.limit===1&&options.after==='1'.repeat(24)+':12')lookups++;
        return pageForNote();
      };
      requestComposerInput=async(t,r,late)=>{window.lateResult=late;delivered.push(r.data);return {status:window.outcome||'accepted'}};
      conversationView.open()"""
    js(configure)
    wait("pinDeck.enabled()&&!!document.querySelector('.conversation-inline-image')")
    js.press('.conversation-inline-image')
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth>0")
    js.press('.conversation-preview-add-image-note')
    _add_note(js, wait, client, 'Check contrast')
    js.press('.conversation-preview-close')
    if reload:
        from page_reload import reload_page
        client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
        reload_page(client, "typeof pinIdentity==='function'&&!window.__img")
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
        _setup_image_reader(cockpit, _img_payload(400, 300))
        js(configure)
        wait("pinDeck.enabled()&&pinDeck.reader.notes.length===1")
    js("""window.snapshotNote=()=>OrreryImageRegionNote.snapshot(pinDeck.reader.notes[0].imageRegionProof);
        window.originalNote=snapshotNote();window.newGrant='b'.repeat(32);
        const proto=OrreryConversationSource.Source.prototype,originalRead=proto.imageRegion;
        window.reads=[];
        proto.imageRegion=async body=>{
          reads.push(body);
          if(window.failure||body.ref!==newGrant)
            throw Object.assign(Error('untrusted detail'),{status:400,code:window.failure||'reference_expired'});
          return originalRead(body);
        };void 0""")
    assert js("originalNote.origin.origin==='e'.repeat(64)")
    return js, wait


@pytest.mark.parametrize('restart', ['reload', 'owner', 'eviction'])
def test_local_crop_after_original_grant_expires(cockpit, restart):
    js, wait = staged_image(cockpit, reload=restart == 'reload')
    if restart == 'owner':
        js("OrreryConversationSource.Source.prototype.read=async(name,opts)=>{if(opts.limit===1)lookups++;return structuredClone(pageForNote())}")
    js("void sendPrompt({fromSendButton:true});void sendPrompt({fromSendButton:true})")
    wait("delivered.length||!!document.querySelector('.image-text-review')||!!toastEl.textContent")
    assert js("delivered.length===1&&lookups===1&&__img.uploads.length===1"), js("[reads,lookups,toastEl.textContent]")
    first, second = js("reads")
    assert second == dict(first, ref='b' * 32)
    assert first['box'] == js('originalNote.box')


@pytest.mark.parametrize('outcome', ['accepted', 'refused', 'unknown'])
def test_text_only_requires_explicit_choice_and_receipt(cockpit, outcome):
    js, wait = staged_image(cockpit)
    js("window.outcome=" + json.dumps(outcome))
    js("""window.failure='preview_changed';window.claimedInk=0;
        window.OrreryInk={...OrreryInk,claim:async()=>{claimedInk++}};
        promptInput.value='Leave this draft';promptInput.dispatchEvent(new Event('input',{bubbles:true}));
        void sendPrompt({fromSendButton:true})""")
    wait("!!document.querySelector('.image-text-review')")
    assert js("!delivered.length&&!__img.uploads.length&&!claimedInk")
    assert js("document.querySelector('.image-text-review pre').textContent.includes('Check contrast')")
    js.press('.image-text-review button')
    wait("!promptBusy&&delivered.length===1")
    assert js("!__img.uploads.length&&!claimedInk&&reads.length===1&&promptInput.value==='Leave this draft'")
    assert js("delivered[0].includes(originalNote.box.join(', '))&&delivered[0].includes('Check contrast')")
    assert js("!delivered[0].includes('chart.png')&&!delivered[0].includes(originalNote.target.ref)")
    assert js("pinDeck.reader.hasReference") == (outcome != 'accepted')
    assert js("pinDeck.pending") == (outcome == 'unknown')
    if outcome == 'unknown':
        js("void sendPrompt({fromSendButton:true})")
        assert js("delivered.length===1")
        js("lateResult({status:'accepted'})")
        wait("!pinDeck.pending&&!pinDeck.reader.hasReference")
        assert js("delivered.length===1&&promptInput.value==='Leave this draft'")


def test_image_text_review_rechecks_draft_and_conversation(cockpit):
    js, wait = staged_image(cockpit)
    js("window.failure='preview_changed';void sendPrompt({fromSendButton:true})")
    wait("!!document.querySelector('.image-text-review')")
    js("currentAgents[0].session_action_revision='new-launch'")
    js.press('.image-text-review button')
    wait("!promptBusy")
    assert js("!delivered.length&&!__img.uploads.length&&pinDeck.reader.hasReference")
    js("delete currentAgents[0].session_action_revision;void sendPrompt({fromSendButton:true})")
    wait("!!document.querySelector('.image-text-review')")
    js("promptInput.value='Updated';promptInput.dispatchEvent(new Event('input',{bubbles:true}))")
    js.press('.image-text-review button')
    wait("!promptBusy")
    assert js("!delivered.length&&pinDeck.reader.notes[0].comment==='Check contrast'")


@pytest.mark.parametrize('mode', ['images', 'single', 'partial', 'oversize'])
def test_explicit_image_batch_reads_once_and_reviews_once(cockpit, mode):
    js, wait = staged_image(cockpit)
    js("window.batchMode=" + json.dumps(mode))
    js("""(()=>{
      currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
      createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      setActive('%901');
      const reader=pinDeck.reader,note=reader.notes[0];
      if(batchMode==='oversize'){
        reader.restore([{...note,comment:'甲'.repeat(800)},
                        {...note,comment:'乙'.repeat(800),imageRegionProof:OrreryImageRegionNote.restore(originalNote)}]);
      }
      if(batchMode!=='images')window.failure='reference_expired';
      promptRecipients.set(batchMode==='single'?['SecondFixture']:['ReviewFixture','SecondFixture']);
      requestComposerInput=async(target,request)=>{
        delivered.push([target.session,request.data]);
        return {status:batchMode==='partial'&&delivered.length===2?'refused':'accepted'};
      };
      void sendPrompt({fromSendButton:true});
    })()""")
    if mode != 'images':
        wait("!!document.querySelector('.image-text-review')")
        assert js("!delivered.length&&!__img.uploads.length")
        assert js("document.querySelector('.image-text-review').textContent.includes('SecondFixture')")
        if mode == 'oversize':
            assert js("document.querySelector('.image-text-review button').disabled")
            assert js("document.querySelector('.image-text-review').textContent.includes('4096 bytes')")
            js.press('.image-text-review input')
            assert js("!document.querySelector('.image-text-review button').disabled")
        js.press('.image-text-review button')
    wait("!promptBusy&&!pinDeck.pending")
    assert js("delivered.map(row=>row[0])") == (['SecondFixture'] if mode == 'single' else ['ReviewFixture', 'SecondFixture'])
    assert js("lookups===1&&reads.length===2")
    assert js("__img.uploads.length") == (2 if mode == 'images' else 0)
    if mode == 'partial':
        assert js("promptRecipients.names") == ['SecondFixture']
        assert js("pinDeck.reader.notes[0].comment==='Check contrast'")
    elif mode == 'oversize':
        assert js("delivered.every(([,text])=>text.includes('乙'.repeat(800))&&!text.includes('甲')&&new TextEncoder().encode(text).length<=4096)")
        assert js("pinDeck.reader.notes.length===1&&pinDeck.reader.notes[0].comment==='甲'.repeat(800)")
    else:
        assert js("!pinDeck.reader.hasReference")


def test_text_only_demo_keeps_ink_files_and_other_notes(cockpit):
    js, wait = staged_image(cockpit)
    js("""(()=>{
      const reader=pinDeck.reader,note=reader.notes[0];
      const saved={...originalNote,thumbnail:null,ink:{page:1,items:[{point:[10,10],note:'Pen text'}]}};
      reader.restore([{...note,imageRegionProof:OrreryImageRegionNote.restore(saved),
        attachments:[{name:'extra.txt',kind:'file',file:new File(['content'],'extra.txt')}]},
        {kind:'document',path:'other.md',text:'Excerpt',comment:'Another note'}]);
      OrreryDemo.on=true;window.failure='preview_changed';
      void sendPrompt({fromSendButton:true});
    })()""")
    wait("!!document.querySelector('.image-text-review')")
    assert js("document.querySelector('.image-text-review pre').textContent.includes('Check contrast')")
    assert js("""!/(Pen text|extra.txt|untrusted detail)/.test(
        document.querySelector('.image-text-review').outerHTML)""")
    assert js("pinDeck.reader.notes[0].comment==='Check contrast'")
    js.press('.image-text-review button')
    wait("delivered.length===1&&!pinDeck.pending")
    assert js("!__img.uploads.length&&delivered[0].includes('Check contrast')&&!/Pen text|Another note|extra.txt/.test(delivered[0])")
    assert js("""pinDeck.reader.notes[0].comment===''&&pinDeck.reader.notes[0].attachments[0].name==='extra.txt'&&
      pinDeck.reader.notes[1].comment==='Another note'&&snapshotNote().ink.items[0].note==='Pen text'&&
      snapshotNote().version===originalNote.version&&String(snapshotNote().box)===String(originalNote.box)""")


def test_bounded_image_recovery_and_no_write_on_late_failure(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))
    js("""window.exercise=async({peer=false,status=410,code='reference_expired',mode='expired'}={})=>{
      const api=OrreryImageRegionNote,proto=OrreryConversationSource.Source.prototype;
      const original=proto.imageRegion,read=proto.read,owner=window.imageReadOwner;
      const log={reads:0,crops:[],uploads:0,local:0};
      const id='a'.repeat(32),fresh='b'.repeat(32),key='c'.repeat(64),file='d'.repeat(24);
      const origin={origin:key,kind:0,count:1,index:0,peer,row:'12',scope:key,file,key,name:'ReviewFixture'};
      const saved={origin:mode==='legacy'?null:origin,target:{ref:id},owner:owner(),peer,version:__img.version,origWidth:400,origHeight:300,
        text:'selection',referenceLabel:'image',box:[100,200,600,900]};
      const notes=[saved,{...saved,box:[300,400,900,1200]}].map(item=>({
        path:'image',text:item.text,imageRegionProof:api.restore(structuredClone(item))}));
      const lookup=async(name,options)=>{
        log.reads++;
        if(mode==='offline')throw Error();
        const item={id:fresh,file_pin_key:key,image_origin:mode==='changed'?'e'.repeat(64):key};
        return {file_pin_scope:key,after:file+':13',events:[{id:mode==='row'?'13':'12',
          references:mode==='reordered'?[{...item,id:'d'.repeat(32)},item]:[item]}]};
      };
      const crop=async body=>{
        log.crops.push(body);
        if(mode!=='valid'&&(body.ref===id||mode==='twice'))throw Object.assign(Error(),{status,code});
        if(mode==='last'&&body.box[0]===300)throw Error();
        const result=await original(body);
        if(mode==='version')result.image_version='f'.repeat(64);
        return result;
      };
      proto.read=async(...args)=>{log.local++;return lookup(...args)};
      proto.imageRegion=async body=>{log.local++;return crop(body)};
      if(mode==='replaced')window.imageReadOwner=()=>owner()+'changed';
      try{
        const result=await api.prepareCropsForSend(notes,{stillOwnsDraft:()=>true,
          peerCrop:peer?Object.assign(crop,{source:{read:lookup},agentKey:'peer'}):null,
          upload:async()=>{log.uploads++;if(mode==='upload')throw Error();
            return [(peer?'/fixture':'.')+'/.orrery-input-images/'+id+'.png'];}});
        return {...log,ok:!result.error};
      }finally{proto.read=read;proto.imageRegion=original;window.imageReadOwner=owner}
    };void 0""")
    for peer in (False, True):
        for mode, status, code, reads, crops, uploads in [
            ('valid', 200, '', 0, 2, 2), ('expired', 400, 'reference_expired', 1, 3, 2),
            ('expired', 410, 'reference_expired', 1, 3, 2), ('expired', 410, 'other', 0, 1, 0),
            ('expired', 403, 'reference_expired', 0, 1, 0), ('expired', 0, '', 0, 1, 0),
            ('changed', 410, 'reference_expired', 1, 1, 0), ('offline', 410, 'reference_expired', 1, 1, 0),
            ('twice', 400, 'reference_expired', 1, 2, 0), ('version', 400, 'reference_expired', 1, 2, 0),
            ('last', 400, 'reference_expired', 1, 3, 0), ('upload', 400, 'reference_expired', 1, 3, 1),
            ('replaced', 410, 'reference_expired', 0, 0, 0), ('legacy', 410, 'reference_expired', 0, 1, 0),
            ('row', 410, 'reference_expired', 1, 1, 0), ('reordered', 410, 'reference_expired', 1, 1, 0),
        ]:
            result = js('exercise(' + json.dumps(dict(peer=peer, mode=mode, status=status, code=code)) + ')')
            assert (result['reads'], len(result['crops']), result['uploads']) == (reads, crops, uploads), (mode, result)
            assert result['ok'] == (uploads == 2)
            if peer:
                assert result['local'] == 0
            if reads and crops > 1:
                assert result['crops'][1] == dict(result['crops'][0], ref='b' * 32)


def test_reopen_rebinds_scope_and_marks_changed_image_stale(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    _add_note(js, wait, client, 'first note')

    # Close and reopen same version -> preflight prepareCrops MUST succeed (M1 part 1)
    js("document.querySelector('.conversation-preview-close').click()")
    wait("document.querySelector('.conversation-preview').hidden")
    js("document.querySelector('.conversation-inline-image').click()")
    wait("document.querySelector('.conversation-preview-image')!==null")
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelectorAll('.conversation-pdf-region-tag').length===1")
    res = js("""(async()=>{
      const pre=pinDeck.reader.captureImageRegionPreflight();
      return await pre.prepareCrops({program:'codex',upload:async()=>['./.orrery-input-images/'+'b'.repeat(32)+'.png'],stillOwnsDraft:()=>true});
    })()""")
    assert res and not res.get('error') and len(res['attachments']) == 1, res

    # Close, overwrite image version, reopen -> chip MUST immediately be marked stale (M1 part 2)
    js("document.querySelector('.conversation-preview-close').click()")
    wait("document.querySelector('.conversation-preview').hidden")
    js("window.__img.version='c'.repeat(64)")
    js("document.querySelector('.conversation-inline-image').click()")
    wait("document.querySelector('.pin-line.stale .pin-number')!==null")
    assert js("pinDeck.reader.hasStaleImageNotes") is True


def test_small_image_zoom_out_shrinks_instead_of_growing(cockpit):
    js, wait, _ = _setup_image_reader(cockpit, _img_payload(160, 120))
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    w100 = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    js("document.querySelector('.conversation-pdf-region-zoom[aria-label=\"Zoom out\"]').click()")
    w75 = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    assert w75 < w100, f'Expected zoom out to shrink 160px image, got {w100} -> {w75}'


def test_large_image_keeps_pane_and_follows_window_resize(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(1600, 900))
    w_before = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    w_edit = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    assert w_edit == w_before
    assert js("document.querySelector('.conversation-image-region-surface').style.width") == ''

    # Narrow window -> image shrinks with pane
    client.call('Emulation.setDeviceMetricsOverride', width=1000, height=900, deviceScaleFactor=1, mobile=False)
    wait("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width < " + str(w_edit))
    w_narrow = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")

    # Widen window -> image grows with pane
    client.call('Emulation.setDeviceMetricsOverride', width=1500, height=900, deviceScaleFactor=1, mobile=False)
    wait("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width > " + str(w_narrow))
    w_wide = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    assert w_wide > w_narrow

    # Zoom in then back to 100% -> fluid width restored and tracks resize
    js("document.querySelector('.conversation-pdf-region-zoom[aria-label=\"Zoom in\"]').click()")
    assert js("document.querySelector('.conversation-image-region-surface').style.width").endswith('px')
    js("document.querySelector('.conversation-pdf-region-zoom[aria-label=\"Reset zoom\"]').click()")
    assert js("document.querySelector('.conversation-image-region-surface').style.width") == ''
    w_reset = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    assert abs(w_reset - w_wide) <= 2

    # Dragging after resize produces accurate original pixel coordinates
    r = js("(()=>{const b=document.querySelector('.conversation-preview-image').getBoundingClientRect();return {l:b.left,t:b.top,w:b.width,h:b.height};})()")
    _drag(client, r['l'] + r['w'] * 0.25, r['t'] + r['h'] * 0.2, r['l'] + r['w'] * 0.5, r['t'] + r['h'] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    js("const ta=document.querySelector('.conversation-pdf-region-editor textarea');ta.value='after resize';ta.dispatchEvent(new Event('input',{bubbles:true}));")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-number').length===1")
    chip = js("document.querySelector('.pin-number').title")
    assert '400,180–800,540 px' in chip, chip


def test_stale_chip_keeps_amber_color_in_light_theme(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))
    js("OrreryColorTheme?.setPreference?.('light');document.documentElement.dataset.colorTheme='light';")
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    _add_note(js, wait, client, 'stale check')
    js("window.__img.version='d'.repeat(64)")
    res = js("""(async()=>{
      const pre=pinDeck.reader.captureImageRegionPreflight();
      return await pre.prepareCrops({program:'codex',upload:async()=>[],stillOwnsDraft:()=>true});
    })()""")
    assert res and 'error' in res
    wait("document.querySelector('.pin-line.stale .pin-number')!==null")
    styles = js("""(()=>{
      const chip=document.querySelector('.pin-line.stale .pin-number');
      const normal=document.createElement('button');normal.className='pin-number';chip.closest('.pin-file').append(normal);
      const amber=getComputedStyle(document.documentElement).getPropertyValue('--amber').trim();
      const cs=getComputedStyle(chip),ns=getComputedStyle(normal);
      const out={color:cs.color,border:cs.borderTopColor,normalColor:ns.color,normalBorder:ns.borderTopColor,amber,maxW:cs.maxWidth};
      normal.remove();return out;
    })()""")
    assert styles['color'] != styles['normalColor'], styles
    assert styles['border'] != styles['normalBorder'], styles
    assert styles['maxW'] == 'none', styles


def test_edit_mode_crosshair_cursor_and_no_fullscreen_attrs(cockpit):
    js, wait, _ = _setup_image_reader(cockpit, _img_payload(400, 300))
    assert js("getComputedStyle(document.querySelector('.conversation-preview-image')).cursor") == 'zoom-in'
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    info = js("""(()=>{
      const img=document.querySelector('.conversation-preview-image');
      return {cursor:getComputedStyle(img).cursor,role:img.getAttribute('role'),aria:img.getAttribute('aria-label'),title:img.getAttribute('title'),tab:img.getAttribute('tabindex')};
    })()""")
    assert info == {'cursor': 'crosshair', 'role': None, 'aria': None, 'title': None, 'tab': None}, info
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')===null")
    restored = js("""(()=>{
      const img=document.querySelector('.conversation-preview-image');
      return {cursor:getComputedStyle(img).cursor,role:img.getAttribute('role'),aria:img.getAttribute('aria-label'),title:img.getAttribute('title')};
    })()""")
    assert restored == {'cursor': 'zoom-in', 'role': 'button', 'aria': 'Full screen', 'title': 'Full screen'}, restored


def test_local_exited_agent_does_not_say_remote(cockpit):
    js, wait, _ = _setup_image_reader(cockpit, _img_payload(400, 300), running=False)
    notice = js("document.querySelector('.conversation-preview-notice').textContent")
    title = js("document.querySelector('.conversation-preview-add-image-note').title")
    assert 'remote' not in notice.lower() and 'remote' not in title.lower(), (notice, title)
    assert 'terminal' in notice.lower() and 'terminal' in title.lower(), (notice, title)


def test_close_after_reply_keeps_image_edit_open_and_coordinate_precision(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(1200, 800))
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    # M8 part 1: closeAfterReply keeps preview open in image edit mode
    js("document.querySelector('.conversation-preview-reply').click()")
    assert not js("document.querySelector('.conversation-preview').hidden")
    js("readerReply.clear()")
    # M8 part 2: narrow <= 600px viewport keeps conversation thread visible in image edit mode
    client.call('Emulation.setDeviceMetricsOverride', width=540, height=900, deviceScaleFactor=1, mobile=False)
    assert js("getComputedStyle(document.querySelector('.conversation-thread')).display") != 'none'
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    # M9: drag from exact image coordinates (not border of surface)
    r = js("(()=>{const b=document.querySelector('.conversation-preview-image').getBoundingClientRect();return {l:b.left,t:b.top,w:b.width,h:b.height};})()")
    _drag(client, r['l'] + r['w'] * 0.2, r['t'] + r['h'] * 0.2, r['l'] + r['w'] * 0.5, r['t'] + r['h'] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    js("const ta=document.querySelector('.conversation-pdf-region-editor textarea');ta.value='precise';ta.dispatchEvent(new Event('input',{bubbles:true}));")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-number').length===1")
    chip = js("document.querySelector('.pin-number').title")
    assert '240,160–600,480 px' in chip, chip


def test_closing_edit_mode_resets_zoom(cockpit):
    js, wait, _ = _setup_image_reader(cockpit, _img_payload(1200, 800))
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    js("document.querySelector('.conversation-image-region-float [aria-label=\"Zoom in\"]').click()")
    assert js("document.querySelector('.conversation-image-region-surface').style.maxWidth") == 'none'
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')===null")
    assert js("document.querySelector('.conversation-image-region-surface').style.maxWidth") == '100%'
    assert js("document.querySelector('.conversation-image-region-surface').style.width") == ''


def test_same_name_image_and_pdf_send_full_document_path(cockpit):
    js, wait, client, _, enable = cockpit
    from test_conversation_review_regressions import stable_roster
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    stable_roster(js)
    enable(count=1)
    payload = _img_payload(1200, 800)
    js("""(() => {
      const source=OrreryConversationSource.Source.prototype;
      const refA='a'.repeat(32),refB='b'.repeat(32),pdfB='c'.repeat(32);
      const data=""" + json.dumps(payload) + """;
      source.read=async(name)=>({ok:true,agent:name,mode:'cursor',before:'start',after:'end',events:[
        {id:'e1',kind:'tool',role:'assistant',text:'mcp__orrery_mail__show_files',references:[
          {id:refA,label:'boat.png',kind:'image'},
          {id:refB,label:'boat.png',kind:'image'},
          {id:pdfB,label:'paper.pdf',kind:'file',pdf_location:'p'.repeat(64)}]}]});
      source.reference=async(id)=>{
        if(id===refA)return {...data,label:'boat.png',document_path:'/fixture/a/boat.png'};
        if(id===refB)return {...data,label:'boat.png',document_path:'/fixture/b/boat.png'};
        if(id===pdfB)return {ok:true,kind:'pdf',mime:'application/pdf',media:pdfB,location:'p'.repeat(64),label:'paper.pdf',document_path:'/fixture/b/paper.pdf'};
        throw new Error('unexpected ref '+id);
      };
      source.documentMedia=async(token)=>({url:'/telemetry/conversation/markdown-media?media='+token.media,mime:'application/pdf'});
      source.imageRegion=async(body)=>({ok:true,image_version:data.image_version,mime:'image/png',data:data.data,pixels:[240,160,600,480]});
      source.pathRequest=async(path,body)=>body.pdf_version?{ok:true}:{ok:true,kind:'pdf-page',mime:'image/png',data:data.data,page:1,width:1200,height:800,pdf_version:'c'.repeat(64),pages:1,lines:[]};
      const prevFetch=window.fetch;
      window.fetch=(url,opts)=>String(url).includes('/telemetry/prompt-attachment')
        ?Promise.resolve(Response.json({ok:true,path:'./.orrery-input-files/'+'d'.repeat(32)+'.png'}))
        :prevFetch(url,opts);
      conversationView.close();conversationView.open();
    })()""")
    wait("document.querySelectorAll('.conversation-inline-image').length===2")
    js("document.querySelectorAll('.conversation-inline-image')[1].click()")
    wait("document.querySelector('.conversation-preview-image')!==null")
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    _add_note(js, wait, client, 'check boat b')
    assert js("pinDeck.reader.document.quotes[0].path") == '/fixture/b/boat.png'
    formatted = js("OrreryDocumentQuote.formatDesktopNoteBundle({agent:'ReviewFixture',quotes:pinDeck.reader.document.quotes.map(q=>({agent:q.agent,path:q.path,heading:q.heading,text:q.text,comment:q.comment}))},'').inline")
    assert 'File: "/fixture/b/boat.png"' in formatted, formatted
    assert '/fixture/a/boat.png' not in formatted, formatted
    # Same-name PDF also passes its full document_path on Mac.
    js("(async()=>{await hostPlatformReady;hostPlatform={...hostPlatform,host:'mac'};})()")
    js("pinDeck.reader.clear();document.querySelector('.conversation-files [data-ref-id=\"'+'c'.repeat(32)+'\"]').click()")
    wait("document.querySelector('.conversation-preview iframe')!==null")
    wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('.conversation-pdf-region-surface[data-page=\"1\"]')!==null")
    r = js("(()=>{const b=document.querySelector('.conversation-pdf-region-surface[data-page=\"1\"]').getBoundingClientRect();return {l:b.left,t:b.top,w:b.width,h:b.height};})()")
    _drag(client, r['l'] + r['w'] * 0.2, r['t'] + r['h'] * 0.2, r['l'] + r['w'] * 0.5, r['t'] + r['h'] * 0.6)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    js("(()=>{const ta=document.querySelector('.conversation-pdf-region-editor textarea');ta.value='check pdf b';ta.dispatchEvent(new Event('input',{bubbles:true}));})()")
    js("document.querySelector('.conversation-pdf-region-editor .conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-number').length===1")
    assert js("pinDeck.reader.document.quotes[0].path") == '/fixture/b/paper.pdf'
    pdf_fmt = js("OrreryDocumentQuote.formatDesktopNoteBundle({agent:'ReviewFixture',quotes:pinDeck.reader.document.quotes.map(q=>({agent:q.agent,path:q.path,heading:q.heading,text:q.text,comment:q.comment}))},'').inline")
    assert 'File: "/fixture/b/paper.pdf"' in pdf_fmt, pdf_fmt
