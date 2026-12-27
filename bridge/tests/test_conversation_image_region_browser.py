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


def test_large_image_follows_expanded_pane_and_window_resize(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(1600, 900))
    w_before = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    wait("document.querySelector('.conversation-preview[data-image-edit]')!==null")
    w_edit = js("document.querySelector('.conversation-image-region-surface').getBoundingClientRect().width")
    assert w_edit > w_before, f'Expected edit mode to widen large image: {w_before} -> {w_edit}'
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
