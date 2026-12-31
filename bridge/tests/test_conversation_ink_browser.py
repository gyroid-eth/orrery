"""Desktop ink uses the existing composer and its PNG upload path."""
import base64
import io
import json
import math
from pathlib import Path
import time

from PIL import Image
import pytest

from test_conversation_image_region_browser import _drag, _img_payload, _setup_image_reader
from test_conversation_review_regressions import cockpit
from test_conversation_pdf_edit import pdf_edit


def settled(wait):
    wait("""(()=>{const w=document.querySelector('.conversation-ink:not([hidden]) .ink-wheel');
        return !!w && !w.classList.contains('pw-glide') && !w.getAnimations({subtree:true}).length})()""")


def take(js, wait, tool=None):
    """Open the pen wheel, pick a tool and fold the wheel out of the way."""
    settled(wait)
    if js("document.querySelector('.ink-wheel').classList.contains('pw-shut')"):
        js.press('[data-ink=bead]')
        settled(wait)
    held = "document.querySelector('.ink-wheel .pw-tool[aria-pressed=true]').dataset.ink"
    if tool and js(held) != tool:
        js.press(f'[data-ink={tool}]')
        settled(wait)
    js.press(f'[data-ink={js(held)}]')
    settled(wait)


def hold_ink_wait(js):
    js("""(()=>{
      const original=window.fetch
      window.joins=0
      window.fetch=(url,opts)=>{
        if(url!='/telemetry/conversation/ink')return original(url,opts)
        if(JSON.parse(opts.body).action==='wait')
          return new Promise(resolve=>window.wake=()=>resolve(Response.json({ok:true,events:[]})))
        joins++
        return Promise.resolve(Response.json({ok:true,others:[]}))
      }
    })()""")


def test_ink_rejoins_when_hidden_wait_ends(cockpit):
    js, wait, *_ = cockpit
    hold_ink_wait(js)
    js(Path(__file__).parents[1].joinpath('conversation_ink.js').read_text())
    js("""(()=>{
      const host=document.body.appendChild(document.createElement('div'))
      const controller=new AbortController()
      window.shown=true
      OrreryInk.mount({host,scroller:host,signal:controller.signal,mine:()=>[],
        share:()=>({target:{},current:()=>shown})}).bind(host,1,1000)
    })()""")
    wait("typeof wake==='function'")
    js("shown=false; wake(); window.wake=null")
    js("shown=true; document.dispatchEvent(new Event('visibilitychange'))")
    wait("typeof wake==='function'")
    js("document.dispatchEvent(new Event('visibilitychange'))")
    assert js("joins")==2


def test_lost_push_and_empty_rejoin_keep_stroke_local(cockpit):
    js, wait, client, *_ = cockpit
    js("""(()=>{
      const fetch0=window.fetch
      window.joins=window.pushes=0
      window.fetch=async(url,opts)=>{
        if(url!='/telemetry/conversation/ink')return fetch0(url,opts)
        const {action}=JSON.parse(opts.body)
        if(action==='join')joins++
        if(action==='push'){pushes++;throw Error('lost response')}
        if(action==='wait')return new Promise((_,fail)=>opts.signal.addEventListener('abort',()=>fail(Error())))
        return Response.json({ok:true,others:[],own:[],draft:[]})
      }
    })()""")
    _setup_image_reader(cockpit, _img_payload(640, 360))
    wait("joins===1")
    js.press('.conversation-preview-add-image-note')
    take(js,wait)
    r=js("document.querySelector('.conversation-ink-layer').getBoundingClientRect().toJSON()")
    _drag(client,r['x']+40,r['y']+50,r['x']+120,r['y']+50)
    wait("joins>=2")
    assert js("""pushes===1&&OrreryImageRegionNote.inkFor(pinDeck.reader.notes[0].imageRegionProof)
        .ink.items.every(a=>a.localOnly&&!a.uid)""")


def test_ink_rejoins_after_conversation_switch(cockpit):
    js, wait, *_ = cockpit
    hold_ink_wait(js)
    _setup_image_reader(cockpit, _img_payload(640, 360))
    wait("typeof wake==='function'")
    js("""currentAgents.push({...currentAgents[0],name:'OtherFixture',transcript_path:'/fixture/other.jsonl'})
      createPane('OtherFixture',{paneId:'%898',windowId:'@898',width:80,height:20})
      setActive('%898');conversationView.open()""")
    wait("activeSession()==='OtherFixture'&&!document.querySelector('.conversation-ink-layer')")
    js("wake();window.wake=null")
    js("setActive('%901')")
    wait("document.querySelector('.conversation-ink-layer')?.offsetWidth && typeof wake==='function'")


def undo(js, wait):
    settled(wait)
    js.press('[data-ink=bead]')
    settled(wait)
    js.press('[data-ink=Undo]')
    settled(wait)


@pytest.mark.parametrize("kind", ["image", "pdf"])
def test_ink_delivery(cockpit, kind):
    js, wait, client, _, _ = cockpit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    _setup_image_reader(cockpit, _img_payload(1200, 800, '#ffffff'))
    js("""(()=>{
      rosterAnnotationEpoch++;
      const a={name:'ReviewFixture',program:'codex',provider:'openai',running:true,act_state:'wait',
        history_binding:'bound',transcript_path:'/fixture/one.jsonl'};
      liveRosterAgents=[a];currentAgents=[a];sessionGroups.get(a.name).incarnation='b'.repeat(32);
      const prior=window.fetch;
      window.fetch=(url,opts)=>String(url).includes('/telemetry/agents')?
        Promise.resolve(Response.json({agents:[a]})):prior(url,opts);
      renderRoster();conversationView.close();
    })()""")
    if kind == "pdf":
        js("""(async()=>{
          await hostPlatformReady;hostPlatform={...hostPlatform,host:'mac'};
          const s=OrreryConversationSource.Source.prototype,id='c'.repeat(32);
          s.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
            events:[{id:'pdf1',kind:'tool',role:'assistant',text:'mcp__orrery_mail__show_files',
              references:[{id,label:'paper.pdf',kind:'file',pdf_location:'p'.repeat(64)}]}]});
          s.reference=async()=>({ok:true,kind:'pdf',mime:'application/pdf',media:id,
            location:'p'.repeat(64),label:'paper.pdf',document_path:'/fixture/paper.pdf'});
          s.documentMedia=async token=>({url:'/telemetry/conversation/markdown-media?media='+token.media,mime:'application/pdf'});
          s.pathRequest=async(path,b)=>b.pdf_version?{ok:true}:{...__imgPayload,kind:'pdf-page',
            page:b.pdf_page,pdf_version:'c'.repeat(64),pages:2,lines:[]};
          conversationView.close();conversationView.open();
        })()""")
        wait("document.querySelector('.conversation-files [data-ref-id]')!==null")
        js("document.querySelector('.conversation-files [data-ref-id]').click()")
    else:
        js("conversationView.open()")
        wait("!!document.querySelector('.conversation-inline-image')")
        js("document.querySelector('.conversation-inline-image').click()")
    key = '.conversation-preview-add-' + kind + '-note'
    wait(f"!!document.querySelector('{key}')")
    js.press(key)
    wait("!!document.querySelector('.conversation-ink:not([hidden])')")
    take(js, wait)
    x, y, w, h = js("""(()=>{const r=document.querySelector('.conversation-ink-layer').getBoundingClientRect();
        return [r.left,r.top,r.width,r.height]})()""")
    _drag(client, x+w*.2, y+h*.35, x+w*.5, y+h*.35)
    wait("document.querySelectorAll('.pin-number').length===1")
    _drag(client, x+w*.21, y+h*.39, x+w*.51, y+h*.39)
    undo(js, wait)
    # Opening the wheel under a resting pointer must not raise a tooltip over it.
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert not js("OrreryTooltip.isOpen()")
    js.press('[data-ink=color]')
    settled(wait)
    blue = js("""(()=>{
      const bar=document.querySelector('.conversation-ink').getBoundingClientRect(),turn=document.querySelector('.ink-wheel .pw-turn')
      const wheel=new DOMMatrix(getComputedStyle(document.querySelector('.ink-wheel')).transform)
      const spin=new DOMMatrix(getComputedStyle(turn).transform),preview=document.querySelector('.conversation-preview').getBoundingClientRect()
      for(const ray of turn.querySelectorAll('.pw-ray')){
        const a=parseFloat(ray.style.getPropertyValue('--a'))*Math.PI/180+Math.atan2(spin.b,spin.a),r=wheel.a*(131+198/7*2.5)
        const x=bar.left+wheel.e+r*Math.sin(a),y=bar.top+wheel.f-r*Math.cos(a)
        const [R,G,B]=[...ray.style.background.matchAll(/rgb\\((\\d+), (\\d+), (\\d+)\\)/g)][4].slice(1).map(Number)
        if(B>150&&B>R+90&&B>G+40&&x>preview.left+20&&x<preview.right-20&&y>preview.top+20&&y<preview.bottom-20)return [x,y,R,G,B]
      }
    })()""")
    for phase, buttons in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=phase, x=blue[0], y=blue[1], button='left', buttons=buttons, clickCount=1)
    settled(wait)
    assert js("JSON.parse(localStorage.getItem('orrery.pen.v1')).brush.color") == '#%02x%02x%02x' % tuple(blue[2:])
    take(js, wait, 'Loop')
    for i in range(33):
        t = i * math.pi / 16
        client.call('Input.dispatchMouseEvent', type='mousePressed' if i == 0 else 'mouseMoved',
                    x=x+w*(.42+.15*math.cos(t)), y=y+h*(.62+.12*math.sin(t)),
                    button='left', buttons=1, clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x+w*.57, y=y+h*.62,
                button='left', buttons=0, clickCount=1)
    wait("document.activeElement.matches('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText', text='Check this')
    wait("!!document.querySelector('.conversation-ink-layer button')")
    js.press('.conversation-pdf-region-editor .conversation-pdf-region-add')
    assert js("pinDeck.reader.document.quotes.length") == 1
    if kind == "image":
        js.press('.conversation-preview-close')
        wait("document.querySelector('.conversation-preview').hidden")
        js("document.querySelector('.conversation-inline-image').click()")
        wait("!!document.querySelector('.conversation-ink-layer button')")
        js.press(key)
    client.call('Emulation.setDeviceMetricsOverride', width=1180, height=900, deviceScaleFactor=1, mobile=False)
    js.press('.conversation-pdf-region-zoom[aria-label="Zoom in"]')
    assert js("""(()=>{const b=document.querySelector('.conversation-ink-layer button')
        const r=b.parentNode.getBoundingClientRect(),p=b.getBoundingClientRect()
        return Math.abs((p.y+p.height/2-r.y)/r.height-.62)<.04})()""")
    wait("!promptSendBtn.disabled && !document.hidden")
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    assert '#1 Check this' in sent
    assert '.orrery-input-images/' in sent
    assert js("__img.uploads.length") == 1
    image = Image.open(io.BytesIO(base64.b64decode(js('__img.uploads[0].data'))))
    assert image.size == (1200, 800)
    assert image.getpixel((400, 280))[:3] == (212, 45, 67)
    assert image.getpixel((400, 312))[:3] == (255, 255, 255)
    assert image.getpixel((324, 496))[:3] == tuple(blue[2:])


@pytest.mark.parametrize('erase', [True, False])
def test_ink_undo(pdf_edit, erase):
    js, wait, client, drag, at = pdf_edit
    take(js, wait, 'Loop')
    drag(1, (850, 900), (6600, 3700))
    wait("document.activeElement.matches('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText', text='First')
    js("""(()=>{const input=document.querySelector('.conversation-pdf-region-editor input[type=file]')
        const files=new DataTransfer()
        files.items.add(new File(['Note'],'proof.txt',{type:'text/plain'}))
        input.files=files.files;input.dispatchEvent(new Event('change'))})()""")
    wait("pinDeck.reader.document.quotes[0].attachments?.length===1")
    js.press('.conversation-pdf-region-editor .conversation-pdf-region-add')
    assert js('pinDeck.reader.document.quotes.length') == 1
    if erase:
        take(js, wait, 'Erase')
        drag(1, (850, 900), (6600, 3700))
        assert not js('pinDeck.reader.document?.quotes.length')
    else:
        take(js, wait, 'Loop')
        drag(1, (850, 4100), (5500, 4100))
        js.press('.conversation-ink-layer button')
        wait("document.activeElement.matches('.conversation-pdf-region-editor textarea')")
        js("document.activeElement.select()")
        client.call('Input.insertText', text='Revised')
        js.press('.conversation-pdf-region-editor .conversation-pdf-region-add')
    undo(js, wait)
    take(js, wait)
    assert js("pinDeck.reader.document.quotes.length") == 1
    assert js("pinDeck.reader.document.quotes[0].attachments[0].name") == 'proof.txt'
    js.press('.conversation-ink-layer button')
    assert js("document.activeElement.value") == ('First' if erase else 'Revised')


def test_long_translucent_strokes_apply_alpha_only_once(cockpit):
    js, *_ = cockpit
    js(Path(__file__).parents[1].joinpath('conversation_ink.js').read_text())
    result = js("""(async()=>{
      const proto=CanvasRenderingContext2D.prototype,stroke=proto.stroke,alphas=[]
      proto.stroke=function(){
        if(this.canvas.width===192)stroke.call(this) // reproduce a double-painted join on the probe
        else alphas.push(this.globalAlpha)
        return stroke.call(this)
      }
      const paper=document.createElement('canvas');paper.width=760;paper.height=240
      const circle=Array.from({length:401},(_,i)=>[230+90*Math.cos(i*Math.PI/200),120+90*Math.sin(i*Math.PI/200)])
      const items=[0,1,2].map(type=>({line:circle,pen:{type,color:'#2468ac',w:12,alpha:45}}))
      // Short marker strokes can also be batched into one long path.
      const batch=Array.from({length:10},()=>({...items[1],line:circle.slice(0,40)}))
      try{
        for(const mini of [false,true]){
          await OrreryInk.compose({items},paper,mini)
          await OrreryInk.compose({items:batch},paper,mini)
        }
      }finally{proto.stroke=stroke}
      return alphas
    })()""")
    assert result and all(a == 1 for a in result)


def test_chisel_one_coat(pdf_edit):
    js, *_ = pdf_edit
    data = js("""(async()=>{
      const canvas=document.createElement('canvas')
      canvas.width=760;canvas.height=120
      const pen={type:2,w:24,color:'#8944c6',alpha:45}
      const line=[[20,60],[250,60],[20,60],[250,60],[330,95],[330,25]]
      return (await OrreryInk.compose({items:[{line,pen}]},canvas)).data
    })()""")
    image = Image.open(io.BytesIO(base64.b64decode(data)))
    # No double-painted edge or cancellation where the nib swept back over itself.
    assert image.getchannel('R').getextrema()[0] >= 200
    assert all(image.getpixel((x, 60))[0] <= 204 for x in range(24, 250))


@pytest.mark.parametrize("kind",['html','md'])
def test_document_still(cockpit,kind):
    from test_reader_offline import registered, prepare
    html = """<style>:root{--swatch:#7565ae}
    body{background:linear-gradient(#fff,#eddfcd)}
    h1::before{content:'';display:inline-block;width:28px;height:20px;background:var(--swatch)}
    svg path{stroke:#136bcc;stroke-width:6}</style>
    <section><h1>Map</h1><canvas width="320" height="180"></canvas>
    <svg width="128" height="90"><path d="M5 12 H116"/><text x="6" y="48">Pier</text></svg>
    <input placeholder="Scale"></section>
    <script>const g=document.querySelector('canvas').getContext('2d')
    g.fillStyle='#198457';g.fillRect(0,0,320,180)</script>"""
    md = '# Map\n\n## Scale\n\nReadings at the pier.'
    js,wait,client=prepare(cockpit,width=1440)
    payload=dict(ok=True,kind='html' if kind=='html' else 'text',document_path='/test/flow.'+kind,text=html if kind=='html' else md,editable=[])
    js("window.payload="+json.dumps(payload)+""";
    hdEvents[0].references=[{kind:'file',label:'flow."""+kind+"""',id:'a'.repeat(32)}];
    if(payload.kind==='html')hdEvents[0].references[0].format='html';
    hdData['a'.repeat(32)]=payload
    OrreryConversationSource.Source.prototype.pathRequest=async()=>payload;
    window.up=[];const prev=window.fetch;window.fetch=(url,opt)=>String(url).includes('/telemetry/prompt-attachment')?
      (up.push(JSON.parse(opt.body)),Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+'b'.repeat(32)+'.png'}))):prev(url,opt);0""")
    registered(js,wait)
    js("Object.assign(currentAgents[0],{act_state:'wait',running:true});pinDeck.refresh()")
    js.press('.conversation-preview [aria-label="Add notes"]')
    if kind=='md':
        js("""window.realInk=OrreryInk;window.OrreryInk={...realInk,markdown:async()=>{throw Error()}};
            document.querySelector('.conversation-preview-notice').classList.add('conversation-preview-current-file');0""")
        js.press('[data-ink=bead]')
        wait("""Array.from(document.querySelectorAll('.conversation-preview-notice')).some(n=>
            n.offsetHeight && n.textContent.includes('You can still add regular comments.'))""")
        js("window.OrreryInk=realInk;0")
        # Locate the first heading in the actual PNG, not the DOM underneath it.
        top = js("""(()=>{
          const h=document.querySelector('.conversation-preview-markdown h1');
          h.style.backgroundColor='#00ff00';
          return h.getBoundingClientRect().top
        })()""")
    take(js, wait)
    wait("!!document.querySelector('.ink-paper .conversation-ink-layer.drawing')")
    if kind=='md':
        painted = js("""(()=>{
          const img=document.querySelector('.ink-still img'),r=img.getBoundingClientRect();
          const c=document.createElement('canvas');c.width=1;c.height=img.naturalHeight;
          const g=c.getContext('2d');g.drawImage(img,-Math.floor(img.naturalWidth/2),0);
          const p=g.getImageData(0,0,1,c.height).data;
          for(let i=0;i<p.length;i+=4)if(p[i]<32&&p[i+1]>220&&p[i+2]<32)return r.top+i/4*r.height/c.height;
        })()""")
        assert abs(painted-top)<1, (painted,top)
    js("""window.OrreryDemo={...window.OrreryDemo,on:true,project:text=>({text,ranges:[]})};
        document.documentElement.dataset.demo='on'""")
    assert js("getComputedStyle(document.querySelector('.ink-still img')).opacity==='0'")
    assert js("!!document.querySelector('.ink-paper:not([hidden]) .conversation-ink-layer.drawing')")
    x,y,w,h=js("""(()=>{let r=document.querySelector('.ink-still').getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()""")
    _drag(client,x+w*.1,y+h*.26,x+w*.52,y+h*.26)
    take(js, wait, 'Loop')
    for i in range(33):
        t=i*math.pi/16;px=x+w*(.48+.12*math.cos(t));py=y+h*(.46+.11*math.sin(t))
        client.call('Input.dispatchMouseEvent',type='mousePressed' if not i else 'mouseMoved',x=px,y=py,button='left',buttons=1,clickCount=1)
    client.call('Input.dispatchMouseEvent',type='mouseReleased',x=px,y=py,button='left',buttons=0,clickCount=1)
    wait("document.activeElement.matches('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText', text='Label the peak')
    before=js("document.querySelector('.ink-still img').src")
    client.call('Emulation.setDeviceMetricsOverride', width=1180, height=800, deviceScaleFactor=1, mobile=False)
    assert js("document.querySelector('.ink-still img').src") == before
    js.press('.ink-paper .conversation-pdf-region-add')
    js.press('.conversation-preview-close')
    wait("document.querySelector('.pin-file .pin-preview img')?.naturalWidth>0")
    assert js("document.querySelector('.pin-file .pin-text').placeholder")=='#1 Label the peak'
    assert js("getComputedStyle(document.querySelector('.pin-file .pin-preview img')).visibility==='hidden'")
    mini=js("document.querySelector('.pin-file .pin-preview img').src.split(',')[1]")
    assert (212,45,67) in Image.open(io.BytesIO(base64.b64decode(mini))).convert('RGB').getdata()
    wait('!promptSendBtn.disabled')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    sent=js("packets.find(p=>p.type==='submit-prompt').data")

    assert '#1 Label the peak' in sent
    image = Image.open(io.BytesIO(base64.b64decode(js('up[0].data')))).convert('RGB')
    if kind=='html':
        assert (25,132,87) in image.getdata()
        assert (117,101,174) in image.getdata()
        assert (19,107,204) in image.getdata()
    assert (212,45,67) in image.getdata()


PEN = "JSON.parse(localStorage.getItem('orrery.pen.v1'))"
OPEN = "!document.querySelector('.ink-wheel').classList.contains('pw-shut')"


def centre(js, selector):
    return js("(()=>{const r=document.querySelector(" + json.dumps(selector) + """).getBoundingClientRect();
        return [r.x+r.width/2,r.y+r.height/2]})()""")


@pytest.mark.parametrize("during", [False, True])
def test_demo_at_capture(cockpit, during):
    from test_reader_offline import registered, prepare
    js,wait,_=prepare(cockpit,width=1440)
    js("""hdEvents[0].references=[{kind:'file',label:'page.md',id:'a'.repeat(32)}];
        hdData['a'.repeat(32)]={ok:true,kind:'text',document_path:'/test/page.md',text:'# Map'};
        OrreryConversationSource.Source.prototype.pathRequest=async()=>hdData['a'.repeat(32)];
        window.enableDemo=()=>{
          window.OrreryDemo={...window.OrreryDemo,on:true,project:text=>({text,ranges:[]})};
          document.documentElement.dataset.demo='on'
        };0""")
    registered(js,wait)
    js("Object.assign(currentAgents[0],{act_state:'wait',running:true});pinDeck.refresh()")
    js.press('.conversation-preview [aria-label="Add notes"]')
    if during:
        js("""const original=OrreryInk.markdown;
            window.OrreryInk={...OrreryInk,markdown:async(...args)=>{
              const shot=await original(...args);enableDemo();return shot
            }};0""")
    else:
        js("enableDemo()")
    take(js,wait)
    wait("!!document.querySelector('.ink-paper .conversation-ink-layer.drawing')")
    assert js("getComputedStyle(document.querySelector('.ink-still img')).opacity") == ('0' if during else '1')


def test_wheel(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    marks = "(pinDeck.reader.document?.quotes.length||0)"
    settled(wait)
    # Moving the bead over the page saves its place and never leaves a line.
    x, y = centre(js, '[data-ink=bead]')
    _drag(client, x, y, x + 300, y - 60)
    settled(wait)
    assert not js(OPEN) and js(marks) == 0
    moved = centre(js, '[data-ink=bead]')
    assert moved[0] > x + 280
    js.press('[data-ink=bead]')
    settled(wait)
    # Width and opacity slide inside the wheel. A highlighter stays translucent.
    for tool, most in (('Pen', 100), ('Marker', 60)):
        if tool == 'Marker':
            js.press('[data-ink=Marker]')
            settled(wait)
        for name in ('width', 'opacity'):
            x, y = centre(js, f'[data-ink={name}]')
            _drag(client, x, y, x + 260, y)
        assert (js(PEN + '.brush.w'), js(PEN + '.brush.alpha')) == (30, most)
    assert js(OPEN) and js(marks) == 0
    # Every target is large enough for a finger, and rests without any animation.
    assert js("""[...document.querySelectorAll('.ink-wheel button')].filter(b=>b.dataset.ink!=='bead')
        .every(b=>Math.min(b.offsetWidth,b.offsetHeight)>=44)""")
    # The tool in hand folds the wheel. So does a stroke on the page below it.
    js.press('[data-ink=Marker]')
    settled(wait)
    assert not js(OPEN)
    js.press('[data-ink=bead]')
    settled(wait)
    drag(1, (6500, 3600), (9000, 3600))
    settled(wait)
    assert not js(OPEN) and js(marks) == 1
    # The highlighter is multiplied with the page, as in the picture that is sent.
    assert js("getComputedStyle(document.querySelector('.conversation-ink-tint')).mixBlendMode") == 'multiply'
    undo_key = dict(key='z', code='KeyZ', windowsVirtualKeyCode=90, modifiers=2)
    client.call('Input.dispatchKeyEvent', type='rawKeyDown', **undo_key)
    assert js(marks) == 0


def test_wheel_keyboard(pdf_edit):
    js, wait, client, *_ = pdf_edit

    def key(name, code=0):
        text = {'Enter': '\r'}.get(name)
        client.call('Input.dispatchKeyEvent', type='keyDown' if text else 'rawKeyDown', key=name, code=name,
                    windowsVirtualKeyCode=code, **(dict(text=text) if text else {}))
        client.call('Input.dispatchKeyEvent', type='keyUp', key=name, code=name, windowsVirtualKeyCode=code)

    client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
    focus = "document.activeElement.dataset.ink||document.activeElement.className"
    settled(wait)
    assert js("document.querySelector('.pw-kick').inert")
    js("document.querySelector('[data-ink=bead]').focus()")
    key('Enter', 13)
    assert js(OPEN) and js(focus) == 'Pen'
    assert js("document.querySelector('.ink-wheel').getAnimations({subtree:true}).length") == 0
    js("document.querySelector('[data-ink=width]').focus()")
    key('ArrowUp', 38)
    assert js(PEN + '.brush.w') == 5
    js("document.querySelector('[data-ink=smoothing]').focus()")
    key('ArrowUp', 38)
    assert js(PEN + '.brush.smoothing') == 41
    recent = "getComputedStyle(document.querySelector('[data-ink=recent0]')).visibility"
    assert js(recent) == 'visible'
    js("document.querySelector('[data-ink=color]').focus()")
    key('Enter', 13)
    assert 'pw-corona' in js(focus) and js(recent) == 'hidden'
    assert js("[document.activeElement.ariaLabel,document.activeElement.ariaValueMin,document.activeElement.ariaValueMax]") == ['Color','0','23']
    before = js(PEN + '.brush.color')
    ray = js("Number(document.activeElement.ariaValueNow)")
    key('ArrowRight', 39)
    assert js("Number(document.activeElement.ariaValueNow)") == (ray+1)%24
    key('ArrowDown', 40)
    picked = js("document.activeElement.ariaValueText")
    key('Enter', 13)
    assert js(PEN + '.brush.color') == picked != before and js(focus) == 'color'
    assert js(recent) == 'visible'
    assert js("document.querySelector('[data-ink=recent0]').title") == 'Recent color ' + before
    key('Escape', 27)
    assert not js(OPEN) and js(focus) == 'bead'
    assert js("!document.querySelector('.conversation-preview').hidden")


def load_ink(js):
    js("(async()=>{if(!window.OrreryInk)await new Promise((done,fail)=>{const s=document.createElement('script');"
       "s.src='conversation_ink.js';s.onload=done;s.onerror=fail;document.head.append(s)})})()")


def test_pen_memory(cockpit):
    js, *_ = cockpit
    js("(async()=>{if(!window.OrreryInk)await new Promise((done,fail)=>{const s=document.createElement('script');"
       "s.src='conversation_ink.js';s.onload=done;s.onerror=fail;document.head.append(s)})})()")
    state = js("""(()=>{
      const pens=[{type:0,color:'#e25276',w:9,alpha:80},{type:1,color:'#ffc312',w:22,alpha:45},{type:2,color:'#8944c6',w:14,alpha:90}]
      const mount=saved=>{
        localStorage.setItem('orrery.pen.v1',saved)
        const host=document.createElement('div');host.style.cssText='position:fixed;inset:0';document.body.append(host)
        const life=new AbortController(),api=OrreryInk.mount({host,scroller:host,signal:life.signal,draft:{find(){}},ready:()=>true})
        api.show(true);host.querySelector('[data-ink=bead]').click()
        host.querySelector('[data-ink=color]').click()
        const q=s=>host.querySelector(s),r=[q('[aria-pressed=true]').dataset.ink,q('[data-ink=width]').innerText,q('[data-ink=opacity]').innerText,
          q('[data-ink=color]').dataset.c]
        life.abort();host.remove();return r
      }
      return [mount(JSON.stringify({brush:pens[0],pens,recent:[pens[1]]})),mount('{"brush":{"type":7},"pens":[1,2,3],"recent":4}'),mount('broken')]
    })()""")
    assert state == [['Pen', '9', '80', '#e25276'], ['Pen', '4', '100', '#d42d43'], ['Pen', '4', '100', '#d42d43']]


@pytest.mark.parametrize('tool', ['Pen', 'Marker', 'Brush', 'Loop', 'Erase'])
def test_pen_remembers_last_tool(cockpit, tool):
    js, *_ = cockpit
    load_ink(js)
    other = 'Marker' if tool == 'Pen' else 'Pen'
    assert js(f"""(()=>{{
      const ink={{
        open(){{
          this.host=document.createElement('div');this.host.className='ink-persist-host'
          this.host.style.cssText='position:fixed;inset:0;z-index:99999';document.body.append(this.host)
          this.life=new AbortController()
          this.api=OrreryInk.mount({{host:this.host,scroller:this.host,signal:this.life.signal,draft:{{find(){{}}}},ready:()=>true}})
          this.api.show(true);this.q('[data-ink=bead]').click()
        }},
        q(selector){{return this.host.querySelector(selector)}},
        pick(id){{
          if(this.q('.ink-wheel').classList.contains('pw-shut'))this.q('[data-ink=bead]').click()
          if(this.held()!==id)this.q('[data-ink='+id+']').click()
        }},
        held(){{return this.q('.pw-tool[aria-pressed=true]').dataset.ink}},
        close(){{this.life.abort();this.host.remove()}}
      }};
      ink.open()
      ink.pick({json.dumps(other)})
      ink.pick({json.dumps(tool)})
      const picked=ink.held()
      ink.api.show(false);ink.api.show(true)
      const same=ink.held()
      ink.api.clear();ink.api.show(false);ink.api.show(true)
      const switched=ink.held()
      ink.close()
      ink.open()
      const fresh=ink.held()
      const stored=JSON.parse(localStorage.getItem('orrery.pen.v1')).tool
      ink.close()
      return [picked,same,switched,fresh,stored]
    }})()""") == [tool, tool, tool, tool, tool]


def test_pen_remembers_per_tool_settings_and_recent(cockpit):
    js, *_ = cockpit
    load_ink(js)
    result = js("""(()=>{
      const tools=['Pen','Marker','Brush']
      const mount=()=>{
        const host=document.createElement('div');host.className='ink-persist-host'
        host.style.cssText='position:fixed;inset:0;z-index:99999';document.body.append(host)
        const life=new AbortController()
        const api=OrreryInk.mount({host,scroller:host,signal:life.signal,draft:{find(){}},ready:()=>true})
        const q=s=>host.querySelector(s), wheel=()=>q('.ink-wheel'), held=()=>q('.pw-tool[aria-pressed=true]').dataset.ink
        api.show(true);q('[data-ink=bead]').click()
        const pick=id=>{
          if(wheel().classList.contains('pw-shut'))q('[data-ink=bead]').click()
          if(held()!==id)q('[data-ink='+id+']').click()
        }
        const key=(id,key)=>q('[data-ink='+id+']').dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}))
        const set=(id,target)=>{
          for(let k=0;k<100&&Number(q('[data-ink='+id+']').innerText)!==target;k++)
            key(id,Number(q('[data-ink='+id+']').innerText)<target?'ArrowUp':'ArrowDown')
          if(Number(q('[data-ink='+id+']').innerText)!==target)throw Error(id+' stuck at '+q('[data-ink='+id+']').innerText)
        }
        const recolour=steps=>{
          const before=q('[data-ink=color]').dataset.c
          q('[data-ink=color]').click()
          const corona=q('.pw-corona')
          for(let k=0;k<steps;k++)corona.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))
          corona.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}))
          corona.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))
          if(q('[data-ink=color]').dataset.c===before)throw Error('colour unchanged')
        }
        return {host,life,api,q,held,pick,set,recolour,close(){life.abort();host.remove()}}
      }
      const m=mount()
      const settings={Pen:[7,85],Marker:[11,50],Brush:[5,70]}
      for(const [i,tool] of tools.entries()){
        m.pick(tool)
        m.set('width',settings[tool][0])
        m.set('opacity',settings[tool][1])
        m.recolour(i+1)
      }
      const saved=JSON.parse(localStorage.getItem('orrery.pen.v1'))
      const expected=saved.pens.map(p=>({type:p.type,w:p.w,alpha:p.alpha,color:p.color}))
      const recent=saved.recent.map(p=>p.color), active=saved.tool
      m.close()
      const r=mount(), actual={}
      for(const tool of tools){
        r.pick(tool)
        actual[tool]=[Number(r.q('[data-ink=width]').innerText),Number(r.q('[data-ink=opacity]').innerText),r.q('[data-ink=color]').dataset.c]
      }
      const titles=[r.q('[data-ink=recent0]').title,r.q('[data-ink=recent1]').title]
      const stored=JSON.parse(localStorage.getItem('orrery.pen.v1'))
      const after={tool:stored.tool,pens:stored.pens.map(p=>({type:p.type,w:p.w,alpha:p.alpha,color:p.color})),recent:stored.recent.map(p=>p.color)}
      r.close()
      return {expected,actual,recent,titles,active,after}
    })()""")
    assert result['expected'] == [
        {'type': 0, 'w': 7, 'alpha': 85, 'color': result['actual']['Pen'][2]},
        {'type': 1, 'w': 11, 'alpha': 50, 'color': result['actual']['Marker'][2]},
        {'type': 2, 'w': 5, 'alpha': 70, 'color': result['actual']['Brush'][2]},
    ]
    assert result['actual'] == {
        'Pen': [7, 85, result['expected'][0]['color']],
        'Marker': [11, 50, result['expected'][1]['color']],
        'Brush': [5, 70, result['expected'][2]['color']],
    }
    assert result['active'] == 'Brush'
    assert result['after'] == {'tool': 'Brush', 'pens': result['expected'], 'recent': result['recent']}
    assert len(result['recent']) == 3
    assert result['titles'] == ['Recent color ' + result['recent'][0], 'Recent color ' + result['recent'][1]]


def test_pen_remembers_placement_across_reopen_and_switch(cockpit):
    js, wait, client, *_ = cockpit
    client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
    load_ink(js)
    js("""(()=>{
      window.inkPlace={
        mount(){
          this.host=document.createElement('div');this.host.className='ink-place-host'
          this.host.style.cssText='position:fixed;inset:0;z-index:99999';document.body.append(this.host)
          this.life=new AbortController()
          this.api=OrreryInk.mount({host:this.host,scroller:this.host,signal:this.life.signal,draft:{find(){}},ready:()=>true})
          this.api.show(true)
        },
        close(){this.life.abort();this.host.remove()},
        bead(){const r=this.host.querySelector('[data-ink=bead]').getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]},
        place(){return JSON.parse(localStorage.getItem('orrery.pen.place'))}
      };
      inkPlace.mount()
    })()""")
    settled(wait)
    wait("(()=>{const b=document.querySelector('.ink-place-host [data-ink=bead]');if(!b)return false;"
         "const r=b.getBoundingClientRect();return r.width>0&&r.left+r.width/2>1})()")
    start = js("inkPlace.bead()")
    _drag(client, start[0], start[1], start[0] + 260, start[1] - 90)
    settled(wait)
    moved = js("inkPlace.bead()")
    place = js("inkPlace.place()")
    assert moved[0] > start[0] + 200 and moved[1] < start[1] - 50
    assert isinstance(place, list) and len(place) == 2 and all(isinstance(n, (int, float)) and 0 <= n <= 1 for n in place)
    js("inkPlace.api.show(false);inkPlace.api.clear();inkPlace.api.show(true)")
    settled(wait)
    switched = js("inkPlace.bead()")
    assert all(abs(a - b) <= 1 for a, b in zip(switched, moved)), (switched, moved)
    assert js("inkPlace.place()") == place
    js("inkPlace.close();inkPlace.mount()")
    settled(wait)
    wait("(()=>{const b=document.querySelector('.ink-place-host [data-ink=bead]');if(!b)return false;"
         "const r=b.getBoundingClientRect();return r.width>0&&r.left+r.width/2>1})()")
    reopened = js("inkPlace.bead()")
    assert all(abs(a - b) <= 1 for a, b in zip(reopened, moved)), (reopened, moved)
    assert js("inkPlace.place()") == place
    js("inkPlace.close()")


def test_pen_legacy_corrupt_and_storage_errors(cockpit):
    js, *_ = cockpit
    load_ink(js)
    result = js("""(()=>{
      const pens=[{type:0,color:'#e25276',w:9,alpha:80},{type:1,color:'#ffc312',w:22,alpha:45},{type:2,color:'#8944c6',w:14,alpha:90}]
      const open=()=>{
        const host=document.createElement('div');host.className='ink-fallback-host'
        host.style.cssText='position:fixed;inset:0;z-index:99999';document.body.append(host)
        const life=new AbortController()
        const api=OrreryInk.mount({host,scroller:host,signal:life.signal,draft:{find(){}},ready:()=>true})
        api.show(true);host.querySelector('[data-ink=bead]').click()
        const q=s=>host.querySelector(s)
        return {host,life,api,q,read(){return [q('.pw-tool[aria-pressed=true]').dataset.ink,
          q('[data-ink=width]').innerText,q('[data-ink=opacity]').innerText,q('[data-ink=color]').dataset.c]},
          close(){life.abort();host.remove()}}
      }
      const one=(saved,place)=>{
        if(saved===null)localStorage.removeItem('orrery.pen.v1');else localStorage.setItem('orrery.pen.v1',saved)
        if(place===null)localStorage.removeItem('orrery.pen.place');else localStorage.setItem('orrery.pen.place',place)
        const m=open(),r=m.read();m.close();return r
      }
      const out={}
      out.legacy=one(JSON.stringify({brush:pens[1],pens,recent:[pens[0]]}),null)
      out.bogus=one(JSON.stringify({brush:pens[1],pens,recent:[pens[0]],tool:'Bogus'}),'["x","y"]')
      out.corrupt=one('broken','[1,')
      out.invalid=one('{"brush":{"type":7},"pens":[1,2,3],"recent":4,"tool":"Loop"}','null')
      const get=Storage.prototype.getItem,set=Storage.prototype.setItem
      let attempts=0
      Storage.prototype.getItem=function(k){if(String(k).startsWith('orrery.pen')){attempts++;throw new DOMException('blocked','SecurityError')}return get.call(this,k)}
      Storage.prototype.setItem=function(k,v){if(String(k).startsWith('orrery.pen')){attempts++;throw new DOMException('full','QuotaExceededError')}return set.call(this,k,v)}
      try{
        const m=open()
        m.q('[data-ink=Marker]').click()
        m.q('[data-ink=width]').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true,cancelable:true}))
        const blocked=m.read()
        m.api.show(false);m.api.show(true)
        const same=m.read()
        m.close()
        const n=open(),fresh=n.read();n.close()
        out.blocked={attempts,blocked,same,fresh}
      }finally{Storage.prototype.getItem=get;Storage.prototype.setItem=set}
      return out
    })()""")
    assert result['legacy'] == ['Marker', '22', '45', '#ffc312']
    assert result['bogus'] == ['Marker', '22', '45', '#ffc312']
    assert result['corrupt'] == ['Pen', '4', '100', '#d42d43']
    assert result['invalid'] == ['Pen', '4', '100', '#d42d43']
    assert result['blocked']['attempts'] > 0
    assert result['blocked']['blocked'] == ['Marker', '23', '45', '#ffc312']
    assert result['blocked']['same'] == ['Marker', '23', '45', '#ffc312']
    assert result['blocked']['fresh'] == ['Pen', '4', '100', '#d42d43']


@pytest.mark.parametrize("width,height", [(390, 844), (1440, 900)])
def test_dial_uses_the_open_palette_centre(cockpit, width, height):
    js, _, client, *_ = cockpit
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
    client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
    js(Path(__file__).parents[1].joinpath('conversation_ink.js').read_text())
    js("""(()=>{
        const host=document.createElement('div')
        host.style.cssText='position:fixed;inset:0;z-index:99999';document.body.append(host)
        const api=OrreryInk.mount({host,scroller:host,signal:new AbortController().signal,ready:()=>true})
        api.show(true);host.querySelector('[data-ink=bead]').click()
    })()""")
    for dial, value, angle in [('width', 13, -60), ('opacity', 55, 60), ('smoothing', 50, 180)]:
        js("document.querySelector('[data-ink=color]').click()")
        x, y = js(f"""(()=>{{
            const m=document.querySelector('.pw-bands').getScreenCTM()
            const p=new DOMPoint(0,-62).matrixTransform(new DOMMatrix().rotate({angle})).matrixTransform(m)
            return [p.x,p.y]
        }})()""")
        for phase, buttons in [('mousePressed', 1), ('mouseReleased', 0)]:
            client.call('Input.dispatchMouseEvent', type=phase, x=x, y=y, button='left', buttons=buttons, clickCount=1)
        assert js(f"Number(document.querySelector('[data-ink={dial}]').ariaValueNow)") == value


def test_wide_palette_at_phone_edge(cockpit):
    js, wait, client, *_ = cockpit
    client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
    js(Path(__file__).parents[1].joinpath('conversation_ink.js').read_text())
    # Both saved colours were present before the palette was narrowed to 140.
    js("""(()=>{
      const pens=[{type:0,color:'#e25276',w:4,alpha:100},{type:1,color:'#ffc312',w:22,alpha:45},{type:2,color:'#8944c6',w:14,alpha:90}]
      localStorage.setItem('orrery.pen.v1',JSON.stringify({brush:pens[0],pens,recent:[{...pens[0],color:'#fa9ea8'}]}))
      localStorage.setItem('orrery.pen.place','[1,1]')
      window.reopen=(pickRecent=false)=>{
        const host=document.createElement('div'),life=new AbortController()
        host.style.cssText='position:fixed;left:0;top:0;width:390px;height:844px'
        document.body.append(host)
        const api=OrreryInk.mount({host,scroller:host,signal:life.signal,ready:()=>true})
        const q=s=>host.querySelector(s),hub=()=>q('[data-ink=color]')
        api.show(true);q('[data-ink=bead]').click()
        const x=hub().getBoundingClientRect().x
        if(pickRecent)q('[data-ink=recent0]').click()
        hub().click()
        const box=q('.pw-hit').getBoundingClientRect()
        const result=[hub().dataset.c,q('[data-ink=recent0]').title,q('.pw-corona').ariaValueNow,
          box.left>0&&box.right<390&&box.top>0&&box.bottom<844]
        hub().click()
        result.push(hub().getBoundingClientRect().x===x)
        life.abort();host.remove();return result
      }
    })()""")
    for _ in range(2):
        assert js("reopen()") == ['#e25276', 'Recent color #fa9ea8', '23', True, True]
        assert js(PEN + '.brush.color') == '#e25276'
    js("""(()=>{
      const pref=JSON.parse(localStorage.getItem('orrery.pen.v1'))
      pref.brush.color=pref.pens[0].color='#1d8947'
      pref.recent[0].color='#cc5caf'
      localStorage.setItem('orrery.pen.v1',JSON.stringify(pref))
    })()""")
    assert js('reopen()')[:3] == ['#1d8947', 'Recent color #cc5caf', '8']
    for pick in ('true', 'false'):
        assert js(f'reopen({pick})')[:3] == ['#cc5caf', 'Recent color #1d8947', '22']


def test_highlighter_on_dark(cockpit):
    js, *_ = cockpit
    js("(async()=>{if(!window.OrreryInk)await new Promise((done,fail)=>{const s=document.createElement('script');"
       "s.src='conversation_ink.js';s.onload=done;s.onerror=fail;document.head.append(s)})})()")
    data = js("""(async()=>{
      const canvas=document.createElement('canvas');canvas.width=760;canvas.height=120
      const g=canvas.getContext('2d');g.fillStyle='#111';g.fillRect(0,0,760,120)
      const pen={type:1,w:24,color:'#ffc312',alpha:45,dark:true}
      const items=[{line:[[20,60],[700,60]],pen},{line:[[200,20],[200,100]],pen}]
      return (await OrreryInk.compose({items},canvas)).data
    })()""")
    image = Image.open(io.BytesIO(base64.b64decode(data))).convert('RGB')
    assert image.getpixel((300, 60))[0] > 90
    assert image.getpixel((200,60))==image.getpixel((300,60))
    assert image.getpixel((9,49))==(17,17,17)  # outside the round cap


def touch_page(cockpit):
    js,wait,*_=cockpit
    js(Path(__file__).resolve().parents[1].joinpath('conversation_ink.js').read_text())
    js("""(()=>{
      const host=document.createElement('div'),page=document.createElement('div')
      host.style.cssText='position:fixed;inset:0;z-index:99999'
      page.style.cssText='position:relative;width:760px;height:360px'
      host.append(page);document.body.append(host)
      let items=[]
      window.counts={pan:0,zoom:0}
      const api=OrreryInk.mount({host,scroller:{scrollBy(){counts.pan++}},signal:new AbortController().signal,
        zoom(){counts.zoom++},ready:()=>true,draft:{find:()=>({ink:{items}}),write:(p,v)=>{items=v;return true}}})
      api.bind(page,1,360);api.show(true);api.mode(true)
      const layer=page.querySelector('.conversation-ink-layer'),wheel=host.querySelector('.ink-wheel')
      window.inkItems=()=>items
      layer.setPointerCapture=()=>{} // synthetic pointers have no native capture
      window.emit=(id,type,x,width=10,onWheel=false)=>{
        const el=onWheel?wheel.querySelector(onWheel==='Undo'?'[data-ink=Undo]':'[data-ink=bead]'):layer
        el.dispatchEvent(new PointerEvent('pointer'+type,{bubbles:true,pointerId:id,
          pointerType:id===9?'pen':'touch',isPrimary:true,width,clientX:x,clientY:140}))
      }
      window.check=()=>[items.length,counts.pan,counts.zoom,wheel.classList.contains('pw-shut')]
    })()""")
    wait("!!document.querySelector('.conversation-ink-layer.drawing')?.offsetWidth")
    return js


def test_smoothing_only_filters_new_samples(cockpit):
    js = touch_page(cockpit)
    lines = js("""(()=>{
      const dial=document.querySelector('[data-ink=smoothing]'), layer=document.querySelector('.conversation-ink-layer')
      const move=(x,y)=>layer.dispatchEvent(new PointerEvent('pointermove',
        {pointerType:'pen',pointerId:9,buttons:1,bubbles:true,clientX:x,clientY:y}))
      for(const key of ['ArrowDown','ArrowUp']){
        for(let i=0;i<100;i++)dial.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}))
        emit(9,'down',100)
        for(let i=1;i<=40;i++)move(100+2*i,140+(i%2?1:-1))
        move(250,140);move(250,220);move(320,220)
        emit(9,'up',320)
      }
      return inkItems().map(item=>item.line)
    })()""")
    raw, smooth = lines
    assert raw[1:41] == [[100+2*i, 140+(1 if i%2 else -1)] for i in range(1,41)]
    assert max(abs(y-140) for x,y in smooth[1:41]) < .6
    for line in lines:
        assert line[41:44] == [[250,140], [250,220], [320,220]]
        assert line[-1] == [320,140]


def test_smoothing_tracks_time_and_reaches_release(cockpit):
    js = touch_page(cockpit)
    values = js("""(()=>{
      const dial=document.querySelector('[data-ink=smoothing]'),layer=document.querySelector('.conversation-ink-layer')
      for(let i=0;i<100;i++)dial.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true}))
      return [60,120,240].map(hz=>{
        for(let k=0;k<=hz+1;k++){
          const t=Math.min(k/hz,1),type=k===0?'down':k>hz?'up':'move'
          const event=new PointerEvent('pointer'+type,{pointerType:'pen',pointerId:9,buttons:1,bubbles:true,
            clientX:30+650*t,clientY:140+2.5*Math.sin(24*Math.PI*t)})
          Object.defineProperty(event,'timeStamp',{value:t*1000})
          layer.dispatchEvent(event)
        }
        const line=inkItems().at(-1).line,inside=line.filter(([x])=>x>110&&x<600)
        return [line.at(-1),Math.sqrt(inside.reduce((sum,[x,y])=>sum+(y-140)**2,0)/inside.length)]
      })
    })()""")
    for end, rms in values:
        assert end == pytest.approx([680, 140])
        assert rms < .5
    assert max(v for _, v in values) - min(v for _, v in values) < .1


def test_sparse_circle_is_one_rounded_erasable_stroke(cockpit):
    js = touch_page(cockpit)
    js("""(()=>{
      const layer=document.querySelector('.conversation-ink-layer')
      for(let i=0;i<=12;i++){
        const a=i*Math.PI/6
        layer.dispatchEvent(new PointerEvent(i?'pointermove':'pointerdown',{pointerType:'pen',pointerId:9,
          buttons:1,bubbles:true,clientX:300+85*Math.cos(a),clientY:140+85*Math.sin(a)}))
      }
      emit(9,'up',385)
    })()""")
    line, = js("inkItems().map(item=>item.line)")
    # Original samples are on the circle. Straight chords miss by almost 3 px.
    for (x, y), (u, v) in zip(line, line[1:]):
        assert abs(math.hypot((x+u)/2-300, (y+v)/2-140)-85) < .5
    js("""document.querySelector('[data-ink=bead]').click()
        document.querySelector('[data-ink=Erase]').click()
        emit(9,'down',215);emit(9,'up',215)""")
    assert js("inkItems().length") == 0


def test_tap_history_limits():
    import subprocess
    source = Path(__file__).resolve().parents[1].joinpath('conversation_ink.js').read_text()
    helper = source[source.index('function historyTap()'):source.index('function mount({host,scroller')]
    subprocess.run(['node', '-e', helper + """
      const assert=require('node:assert/strict')
      function gesture(n,delay,travel,cancel=false){
        const tap=historyTap(),point=(pointerId,clientX=0,timeStamp=0)=>({pointerId,clientX,clientY:5,timeStamp,type:'pointerup'})
        for(let i=0;i<n;i++)tap.down(point(i))
        tap.move(point(1,travel))
        for(let i=0;i<n-1;i++)assert.equal(tap.end({...point(i),type:cancel?'pointercancel':'pointerup'}),undefined)
        return tap.end(point(n-1,0,delay))
      }
      assert.equal(gesture(2,300,10),2)
      assert.equal(gesture(3,200,0),3)
      for(const args of [[1,0,0],[4,0,0],[2,321,0],[3,10,15],[2,30,1,true]])
        assert.equal(gesture(...args),undefined)
    """], check=True)


def test_touch_history(cockpit):
    js=touch_page(cockpit)
    js("""window.stroke=x=>{emit(1,'down',x);emit(1,'move',x+30);emit(1,'up',x+50)}
      window.chord=(n,move=0)=>{
        emit(1,'down',80);emit(1,'move',84);
        for(let i=2;i<=n;i++)emit(i,'down',80*i);
        if(move)emit(2,'move',160+move);
        for(let i=1;i<=n;i++)emit(i,'up',80*i);
      }
      stroke(40);stroke(160);window.savedLines=JSON.stringify(inkItems())
      chord(2,55);chord(2)""")
    assert js("inkItems().length===1 && inkItems()[0].line[0][0]===JSON.parse(savedLines)[0].line[0][0]")
    js("chord(3)")
    assert js("JSON.stringify(inkItems())===savedLines")
    js("chord(2);stroke(250);chord(3)")
    assert js("inkItems().length===2 && JSON.stringify(inkItems())!==savedLines")
    js("""document.querySelector('[data-ink=bead]').click()
          document.querySelector('[data-ink=Erase]').click()
          emit(1,'down',265);emit(1,'up',265)""")
    assert js("inkItems().length")==1
    js("chord(2)")
    assert js("inkItems().length")==2
    js("chord(3)")
    assert js("inkItems().length")==1
    js("""document.querySelector('[data-ink=Pen]').click();chord(2)
          emit(9,'down',150);chord(2);emit(9,'up',210)""")
    assert js("inkItems().length===3")


def test_touch_history_native_contacts(cockpit):
    js=touch_page(cockpit)
    client=cockpit[2]
    client.call('Emulation.setTouchEmulationEnabled', enabled=True, maxTouchPoints=5)
    js("emit(1,'down',120);emit(1,'move',200);emit(1,'up',210)")
    js("delete document.querySelector('.conversation-ink-layer').setPointerCapture")
    for count,expected in [(2,0),(3,1)]:
        touches=[dict(x=90+i*60,y=160,id=i+1) for i in range(count)]
        client.call('Input.dispatchTouchEvent',type='touchStart',touchPoints=touches[:1])
        client.call('Input.dispatchTouchEvent',type='touchStart',touchPoints=touches)
        client.call('Input.dispatchTouchEvent',type='touchEnd',touchPoints=[])
        assert js("check().slice(0,3)")==[expected,0,0]


def test_palm_alone_does_not_pan_before_the_pen_lands(cockpit):
    js=touch_page(cockpit)
    js("emit(1,'down',60,48);emit(1,'move',90);emit(1,'move',110)")
    assert js("check()")==[0,0,0,True]
    js("emit(9,'down',140);emit(9,'move',190);emit(9,'up',205)")
    js("new Promise(r=>setTimeout(r,360))")
    js("emit(1,'move',180);emit(1,'up',180);emit(2,'down',20,46);emit(2,'move',50)")
    assert js("check()")==[1,0,0,True]


def test_undo_by_finger_immediately_after_pen_up(cockpit):
    js=touch_page(cockpit)
    js("""emit(9,'down',120);emit(9,'move',180);emit(9,'up',210)
          emit(1,'down',300,48,true);emit(1,'up',300,48,true)
          emit(2,'down',300,48,'Undo');emit(2,'up',300,48,'Undo')""")
    assert js("check()")==[0,0,0,False]


def test_pen_suppresses_palms_during_and_after_ink(cockpit):
    js=touch_page(cockpit)
    # A broad finger can write. Two big thumbs can still move and zoom.
    js("""emit(1,'down',30,36);emit(1,'move',60,36);emit(1,'up',80,36)
          emit(2,'down',50,48);emit(3,'down',120,48);emit(3,'move',160,48)
          emit(2,'up',50);emit(3,'up',160)""")
    assert js("check()")==[1,1,1,True]
    js("""emit(9,'move',120);emit(1,'down',30,32);emit(1,'move',60);emit(1,'up',80,32)""")
    assert js("check()")==[1,1,1,True]
    js("new Promise(r=>setTimeout(r,360))")
    js("""emit(2,'down',50);emit(2,'move',90);emit(9,'down',120);emit(9,'move',180)
          emit(3,'down',160);emit(2,'move',140);emit(3,'move',180)
          emit(4,'down',250,10,true);emit(4,'up',250,10,true)
          emit(9,'up',210);emit(2,'up',150);emit(3,'up',200)
          emit(5,'down',40);emit(5,'move',60);emit(5,'up',60)""")
    assert js("check()")==[2,1,1,True]
    js("new Promise(r=>setTimeout(r,360))")
    js("emit(6,'down',100,28);emit(6,'move',110);emit(7,'down',180,28);emit(7,'move',200)")
    assert js("check()")==[2,3,2,True]


# Points on everything the wheel shows right now, as [what, x, y], that a press would pass through.
LEAKS = """(()=>{
  const bar=document.querySelector('.conversation-ink').getBoundingClientRect(),wheel=document.querySelector('.ink-wheel'),spots=[];
  const disc=wheel.querySelector('.pw-disc').getBoundingClientRect(),R=disc.width/2;
  for(let a=0;a<360;a+=15)for(const k of [.4,.96])spots.push(['disc',disc.x+R+R*k*Math.sin(a*Math.PI/180),disc.y+R-R*k*Math.cos(a*Math.PI/180)]);
  for(const path of wheel.querySelectorAll('.pw-wedge:not(.pw-r,.pw-fold) path:last-child')){
    const m=path.getScreenCTM(),box=path.getBBox(),mid=[box.x+box.width/2,box.y+box.height/2];
    for(let i=0;i<24;i++){
      const p=path.getPointAtLength(path.getTotalLength()*i/24);
      const x=p.x+(mid[0]-p.x)*.04,y=p.y+(mid[1]-p.y)*.04;
      if(path.isPointInFill(new DOMPoint(x,y)))spots.push(['wedge',m.a*x+m.c*y+m.e,m.b*x+m.d*y+m.f]);
    }
  }
  for(const ray of wheel.querySelectorAll('.pw-live .pw-ray')){const r=ray.getBoundingClientRect();spots.push(['ray',r.x+r.width/2,r.y+r.height/2])}
  const inside=spots.filter(([,x,y])=>x>bar.left+1&&x<bar.right-1&&y>bar.top+1&&y<bar.bottom-1);
  return {seen:[...new Set(inside.map(s=>s[0]))].sort(),leaks:inside.filter(([,x,y])=>!document.elementFromPoint(x,y)?.closest('.ink-wheel'))};
})()"""


def test_wheel_catches_every_press(pdf_edit):
    js, wait, client, _, _ = pdf_edit
    marks = "(pinDeck.reader.document?.quotes.length||0)"
    client.call('Animation.enable')
    settled(wait)
    # Room for the colors on every side.
    x, y = centre(js, '[data-ink=bead]')
    _drag(client, x, y, *centre(js, '.conversation-ink'))
    settled(wait)

    def during(press, parts):
        """Look at six moments of a movement played slowly."""
        client.call('Animation.setPlaybackRate', playbackRate=.25)
        js.press(press)
        found = []
        for _ in range(6):
            found.append(js(LEAKS))
            js("new Promise(r=>setTimeout(r,170))")
        client.call('Animation.setPlaybackRate', playbackRate=1)
        settled(wait)
        assert found[1]['seen'] == parts
        return [(i, *spot) for i, frame in enumerate(found) for spot in frame['leaks']]

    for tool in ('Pen', 'Marker', 'Brush', 'Erase', 'Loop'):
        js.press('[data-ink=bead]')
        settled(wait)
        if js("document.querySelector('.pw-tool[aria-pressed=true]').dataset.ink") != tool:
            js.press(f'[data-ink={tool}]')
            settled(wait)
        assert js(LEAKS) == dict(seen=['disc', 'wedge'], leaks=[]), tool
        # A real press on the colored tip moves the wheel. It neither draws nor erases.
        slot = dict(Pen=-2, Marker=-1, Brush=0, Erase=1, Loop=2)[tool]
        a = math.radians(slot * 360 / 7)
        x, y = centre(js, '[data-ink=color]')
        px, py = x + 121 * math.sin(a), y - 121 * math.cos(a)
        _drag(client, px, py, px + (30 if x < centre(js, '.conversation-ink')[0] + 1 else -30), py)
        settled(wait)
        assert js(OPEN) and js(marks) == 0, tool
        assert abs(centre(js, '[data-ink=color]')[0] - x) > 20, tool
        assert during(f'[data-ink={tool}]', ['disc', 'wedge']) == [], tool
    x, y = centre(js, '[data-ink=bead]')
    _drag(client, x, y, *centre(js, '.conversation-ink'))
    settled(wait)
    js.press('[data-ink=bead]')
    settled(wait)
    assert during('[data-ink=color]', ['disc', 'ray', 'wedge']) == []
    assert js(LEAKS) == dict(seen=['disc', 'ray', 'wedge'], leaks=[])
    assert during('[data-ink=color]', ['disc', 'ray', 'wedge']) == []
    # Once folded, only the bead is left. The page around it is free again.
    js.press('[data-ink=Loop]')
    settled(wait)
    x, y = centre(js, '[data-ink=bead]')
    js("new Promise(r=>setTimeout(r,450))")
    assert not js(f"!!document.elementFromPoint({x + 60},{y})?.closest('.ink-wheel')")


@pytest.mark.parametrize('page', ['#ffffff', '#8a9a78', '#14161c'])
def test_ink_order_matches_the_sent_picture(cockpit, page):
    js, wait, client, *_ = cockpit
    js("(async()=>{if(!window.OrreryInk)await new Promise((done,fail)=>{const s=document.createElement('script');"
       "s.src='conversation_ink.js';s.onload=done;s.onerror=fail;document.head.append(s)})})()")
    dark = page == '#14161c'
    data = js("""(async()=>{
      const canvas=document.createElement('canvas');canvas.width=760;canvas.height=300;
      const g=canvas.getContext('2d');g.fillStyle='""" + page + """';g.fillRect(0,0,760,300);
      const pen=(type,color,alpha)=>({type,w:30,color,alpha,...(type===1&&""" + json.dumps(dark) + """?{dark:true}:{})});
      const across=(y,p)=>({line:[[40,y],[720,y]],pen:p,note:''}),down=(x,p)=>({line:[[x,20],[x,280]],pen:p,note:''});
      const items=[across(90,pen(0,'#1669db',100)),down(160,pen(1,'#ffc312',45)),down(300,pen(1,'#ff66aa',60)),
        across(200,pen(2,'#d42d43',70)),down(440,pen(1,'#ffc312',45)),across(200,pen(1,'#66ccff',50)),
        across(250,pen(1,'#ffc312',45))];
      const host=document.createElement('div');host.id='order';host.style.cssText='position:fixed;left:0;top:0;width:760px;height:300px;z-index:99999;background:#333';
      const node=document.createElement('div');node.style.cssText='position:relative;width:760px;height:300px';node.append(canvas);host.append(node);document.body.append(host);
      const life=new AbortController(),api=OrreryInk.mount({host,scroller:host,signal:life.signal,draft:{find:()=>({ink:{items}})},ready:()=>true});
      api.bind(node,1,300);
      await new Promise(r=>setTimeout(r,300));
      return (await OrreryInk.compose({items},canvas)).data;
    })()""")
    sent = Image.open(io.BytesIO(base64.b64decode(data))).convert('RGB')
    shot = client.call('Page.captureScreenshot', clip=dict(x=0, y=0, width=760, height=300, scale=1))['data']
    shown = Image.open(io.BytesIO(base64.b64decode(shot))).convert('RGB').resize((760, 300))
    # Highlighter strokes that cross keep one shade. Renderers may round it by one level.
    crossed, single = sent.getpixel((440, 250)), sent.getpixel((600, 250))
    assert max(abs(p - q) for p, q in zip(crossed, single)) <= 1, (crossed, single)
    for spot in [(x, y) for x in (100, 160, 300, 440, 600) for y in (50, 90, 200, 250)]:
        a, b = shown.getpixel(spot), sent.getpixel(spot)
        assert max(abs(p - q) for p, q in zip(a, b)) <= 5, (page, spot, a, b)


def test_markdown_still_keeps_the_page(cockpit):
    """The frozen page has the type, the line breaks and the places of the page that was read."""
    js, wait, client, *_ = cockpit
    fonts = Path(__file__).resolve().parents[1] / 'fonts'
    faces = [base64.b64encode((fonts / name).read_bytes()).decode()
             for name in ('fraunces/' + next(p.name for p in sorted((fonts / 'fraunces').glob('normal*latin.woff2'))),
                          'plex-mono/normal-400-latin.woff2')]
    js("(async()=>{if(!window.OrreryInk)await new Promise((done,fail)=>{const s=document.createElement('script');"
       "s.src='conversation_ink.js';s.onload=done;s.onerror=fail;document.head.append(s)})})()")
    lines = js("""(async faces=>{
      for(const [i,name] of ['Still Serif','Still Mono'].entries()){
        const f=new FontFace(name,'url(data:font/woff2;base64,'+faces[i]+')');await f.load();document.fonts.add(f)}
      const view=document.createElement('div');view.id='view';
      view.style.cssText='position:fixed;left:0;top:0;width:360px;height:700px;overflow:auto;z-index:99999;background:#fff;color:#000;font:17px/1.6 Still Serif,monospace';
      view.innerHTML=`<style>#view p,#view pre,#view table{margin:0 0 10px}#view code,#view pre{font:14px/1.6 Still Mono,serif}#view table{border-collapse:collapse}#view td{border:1px solid #bbb;padding:5px 9px}#view pre{white-space:pre;overflow:auto;width:300px}</style>
        <div id="doc"><p>Peak tide reached <b>1.8 m</b> before noon, and the crew moved the <em>second</em> pontoon by <code>09:40</code>, as planned.</p>
        <ol start="0"><li>First check the gauge at the north pier</li><li>Then call the harbour office<ol start="0"><li>by radio</li></ol></li></ol>
        <ol start="7"><li>seven</li></ol>
        <table><tr><td>06:00</td><td>north pier</td></tr><tr><td>12:00</td><td>gauge</td></tr></table>
        <details><summary>Folded</summary><p id="hidden">SECRET WORDS IN HERE</p></details>
        <pre><code id="listing"></code></pre></div>`;
      view.querySelector('#listing').textContent=Array.from({length:4000},(_,i)=>'row '+String(i).padStart(4,'0')+' of a very long line that scrolls').join('\\n');
      document.body.append(view);await document.fonts.ready;view.querySelector('pre').scrollLeft=30;
      const out=[],range=document.createRange(),walk=document.createTreeWalker(view.querySelector('#doc'),4);let n;
      while(n=walk.nextNode()){if(!n.data.trim()||n.parentNode.id==='hidden'||n.parentNode.id==='listing')continue;range.selectNodeContents(n);
        for(const r of range.getClientRects())if(r.width>4)out.push([r.left,r.top,r.right,r.bottom])}
      const p=view.querySelector('pre').getBoundingClientRect();out.push([p.left,p.top+1,p.right,Math.min(690,p.top+68)]);
      return out;
    })(""" + json.dumps(faces) + ")")
    assert len(lines) > 12
    got = js("""(async()=>{
      let drawn=[];const f=CanvasRenderingContext2D.prototype.fillText;
      CanvasRenderingContext2D.prototype.fillText=function(t,...a){drawn.push(t);return f.call(this,t,...a)};
      try{const s=await OrreryInk.markdown(document.querySelector('#doc'),document.querySelector('#view'));return {...s,drawn}}
      finally{CanvasRenderingContext2D.prototype.fillText=f}
    })()""")
    # Only what is in view is drawn, even from one text of 4000 lines. Folded text stays folded.
    assert 'SECRET' not in got['drawn'] and '0001' in got['drawn'] and '3999' not in got['drawn']
    assert len(got['drawn']) < 400
    assert [t for t in got['drawn'] if t.endswith('. ')] == ['0. ', '1. ', '0. ', '7. ']
    still = Image.open(io.BytesIO(base64.b64decode(got['png']))).convert('L').resize((360, 700), Image.LANCZOS)
    shot = client.call('Page.captureScreenshot', clip=dict(x=0, y=0, width=360, height=700, scale=1))['data']
    page = Image.open(io.BytesIO(base64.b64decode(shot))).convert('L').resize((360, 700))
    for left, top, right, bottom in lines:
        box = [max(0, round(left) - 1), round(top), min(360, round(right) + 1), min(700, round(bottom))]
        ends = [im.crop(box).point(lambda v: 255 if v < 130 else 0).getbbox() for im in (page, still)]
        assert all(ends) and all(abs(a - b) <= 2 for a, b in zip(*ends)), (box, ends)


def test_html_still_keeps_embedded_type(cockpit):
    from test_reader_offline import registered, prepare
    mono = base64.b64encode((Path(__file__).resolve().parents[1] / 'fonts/plex-mono/normal-400-latin.woff2').read_bytes()).decode()
    html = ("<style>@font-face{font-family:Own;src:url(data:font/woff2;base64," + mono + ")}"
            "body{margin:0;background:#fff;color:#000}p{margin:20px;font:40px/1 Own,sans-serif}</style><p>iiiiiiiiii</p>")
    js, wait, client = prepare(cockpit, width=1440)
    payload = dict(ok=True, kind='html', document_path='/test/type.html', text=html, editable=[])
    js("window.payload=" + json.dumps(payload) + """;
      hdEvents[0].references=[{kind:'file',label:'type.html',id:'a'.repeat(32),format:'html'}];hdData['a'.repeat(32)]=payload;
      OrreryConversationSource.Source.prototype.pathRequest=async()=>payload;0""")
    registered(js, wait)
    js("Object.assign(currentAgents[0],{act_state:'wait',running:true});pinDeck.refresh()")
    js.press('.conversation-preview [aria-label="Add notes"]')
    take(js, wait)
    wait("!!document.querySelector('.ink-paper .conversation-ink-layer.drawing')")
    width, src = js("(()=>{const i=document.querySelector('.ink-still img');return [i.naturalWidth/i.getBoundingClientRect().width,i.src.split(',')[1]]})()")
    image = Image.open(io.BytesIO(base64.b64decode(src))).convert('L').point(lambda v: 255 if v < 130 else 0)
    left, _, right, _ = image.getbbox()
    # Ten letters of a fixed pitch. The fallback type would set them in half of this.
    assert 215 < (right - left) / width < 245


def test_folding_during_a_spin_frees_the_page(pdf_edit):
    js, wait, client, _, _ = pdf_edit
    settled(wait)
    x, y = centre(js, '[data-ink=bead]')
    _drag(client, x, y, *centre(js, '.conversation-ink'))
    settled(wait)
    js.press('[data-ink=bead]')
    settled(wait)
    js.press('[data-ink=color]')
    settled(wait)
    # The colors coast for a long time; the wheel is folded meanwhile.
    left = js("""(async()=>{
      const turn=document.querySelector('.pw-turn'),wheel=document.querySelector('.ink-wheel');
      turn.style.transition='transform 3s linear';turn.style.transform='rotate(300deg)';turn.getBoundingClientRect();
      document.querySelector('.pw-tool[aria-pressed=true]').click();
      const spinning=turn.getAnimations().length>0;await new Promise(r=>setTimeout(r,900));
      const b=wheel.getBoundingClientRect(),at=(x,y)=>!!document.elementFromPoint(b.x+x,b.y+y)?.closest('.ink-wheel');
      return {spinning,shut:wheel.classList.contains('pw-shut'),caught:[at(60,0),at(100,0),at(0,-60),at(0,-100)]}
    })()""")
    assert left == dict(spinning=True, shut=True, caught=[False] * 4)


class Dials:
    """The open pen wheel on a 374 px phone, touched by a finger, without its movements to wait for."""
    def __init__(self, page, tool):
        self.js, self.wait, self.client, *_ = page
        self.client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
        self.client.call('Emulation.setDeviceMetricsOverride', width=374, height=812, deviceScaleFactor=1, mobile=True)
        self.client.call('Emulation.setTouchEmulationEnabled', enabled=True)
        settled(self.wait)
        self.press('[data-ink=bead]')
        if self.held() != tool:
            self.press(f'[data-ink={tool}]')
        self.top = 60 if tool == 'Marker' else 100
        self.home, self.clock = self.middle(), 0
        self.js("""window.dialLog=[];document.addEventListener('pointermove',()=>dialLog.push(['width','opacity','smoothing'].map(id=>{
          const m=new DOMMatrix(getComputedStyle(document.querySelector('[data-moon='+id+']')).transform);
          return (Math.atan2(m.b,m.a)*180/Math.PI-({width:-60,opacity:60,smoothing:180})[id]+540)%360-180})));0""")

    def press(self, selector):
        self.js.press(selector)
        settled(self.wait)

    def middle(self):
        return centre(self.js, '[data-ink=color]')

    def held(self):
        return self.js("document.querySelector('.pw-tool[aria-pressed=true]').dataset.ink")

    def value(self, dial):
        return int(self.js(f"document.querySelector('[data-ink={dial}]').getAttribute('aria-valuenow')"))

    def put(self, dial, v):
        self.js(f"""(()=>{{const b=document.querySelector('[data-ink={dial}]'),now=()=>+b.getAttribute('aria-valuenow');
          for(let k=0;k<105&&now()!=={v};k++)b.dispatchEvent(new KeyboardEvent('keydown',{{key:now()<{v}?'ArrowUp':'ArrowDown',bubbles:true}}))}})()""")
        assert self.value(dial) == v

    def at(self, angle, r=57):
        return self.home[0] + r * math.sin(math.radians(angle)), self.home[1] - r * math.cos(math.radians(angle))

    def touch(self, *points, ms=120, radius=14):
        """The events carry the length of the press, so a slow machine does not turn a tap into a rest."""
        self.js('dialLog.length=0')
        start = self.clock = max(time.time(), self.clock + .05)
        for k, (x, y) in enumerate(points):  # a finger is wide: Chrome looks for a button around it
            self.client.call('Input.dispatchTouchEvent', type='touchMove' if k else 'touchStart',
                             touchPoints=[dict(x=x, y=y, radiusX=radius, radiusY=radius)], timestamp=start + ms / 1000 * k / len(points))
        self.clock = start + ms / 1000
        self.client.call('Input.dispatchTouchEvent', type='touchEnd', touchPoints=[], timestamp=self.clock)
        self.wait("!document.querySelector('.pw-held')")
        return self.js('dialLog.slice()')


@pytest.mark.parametrize('tool', ['Pen', 'Marker'])
@pytest.mark.parametrize('dial', ['width', 'opacity', 'smoothing'])
def test_dials_follow_the_finger(pdf_edit, tool, dial):
    """A dial starts from the bead, the arc or the number, and never stalls."""
    d = Dials(pdf_edit, tool)
    low, high, mid, col = {'width': (1,30,-60,0), 'opacity': (10,d.top,60,1), 'smoothing': (0,100,180,2)}[dial]
    # From either end the bead stays under the finger, a little at a time.
    for v, a, step in ((low, -50, 3), (high, 50, -3)):
        d.put(dial, v)
        log = [row[col] for row in d.touch(*[d.at(mid + a + step * k) for k in range(21)])]
        assert len(log) > 10
        assert abs(log[-1] - (a + step * 20)) < 2, (v, log[-1])
        assert max(abs(p - q) for p, q in zip(log, log[1:])) < 8, v
    # From the number, no direction is dead.
    start, least = (8, 3) if dial == 'width' else (35, 5)
    for turn in range(0, 360, 45):
        d.put(dial, start)
        x, y = centre(d.js, f'[data-ink={dial}]')
        dx, dy = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        d.touch(*[(x + 8 * k * dx, y + 8 * k * dy) for k in range(6)])
        assert abs(d.value(dial) - start) >= least, turn
    # A tap on the arc goes there, also next to a tool.
    for a, share in ((-29, .21), (0, .5), (29, .79)):
        d.touch(d.at(mid + a),radius=22)
        expected = 1 + 29 * share ** 1.25 if dial == 'width' else low + (high - low) * share
        assert abs(d.value(dial) - expected) <= (1 if dial == 'width' else 5), (a, d.value(dial))
    assert d.held() == tool and d.middle() == d.home and d.js(OPEN)


def test_dials_take_a_trembling_tap(pdf_edit):
    """Close to the bead a tap still calls it, whichever way the finger shook."""
    d = Dials(pdf_edit, 'Pen')
    for off in (5, 10, 20):
        for shake in (0, 1, 2, 3):
            d.put('opacity', 55)
            x, y = d.at(60 + off)
            d.touch((x, y), *[(x + shake, y), (x, y + shake)] if shake else [])
            assert d.value('opacity') > 55, (off, shake)
            assert abs(d.value('opacity') - (10 + 90 * (50 + off) / 100)) <= 3.75, (off, shake, d.value('opacity'))
    assert d.middle() == d.home


@pytest.mark.parametrize('dial', ['width', 'opacity', 'smoothing'])
def test_dials_tell_a_tap_from_a_rest(pdf_edit, dial):
    """The number and the bead keep the value under a finger that does not drag. The arc takes the finger's."""
    d = Dials(pdf_edit, 'Pen')
    mid, wrong = {'width': -60, 'opacity': 60, 'smoothing': 180}[dial], []
    low = 0 if dial == 'smoothing' else 10
    for start in ((4, 15) if dial == 'width' else (55, 100)):
        d.put(dial, start)
        share = ((start - 1) / 29) ** .8 if dial == 'width' else (start - low) / (100 - low)
        bead = mid - 50 + 100 * share
        # 11 degrees beside the bead is just outside its circle.
        aside = bead - 11
        there = 1 + 29 * (share - .11) ** 1.25 if dial == 'width' else low + (100 - low) * (share - .11)
        for place, spot, expected in (('number', centre(d.js, f'[data-ink={dial}]'), start), ('bead', d.at(bead), start),
                                      ('arc', d.at(aside), there)):
            for press, shakes, ms in (('tap', [0], 120), ('rest', [0], 400), ('shake', [1, 2, 3], 120), ('slow shake', [1, 2], 400)):
                for shake in shakes:
                    d.put(dial, start)
                    x, y = spot
                    d.touch((x, y), *[(x + shake, y), (x, y + shake)] if shake else [], ms=ms)
                    if abs(d.value(dial) - expected) > (0 if place != 'arc' else 3.75 if dial == 'opacity' else .75):
                        wrong.append((place, press, shake, start, d.value(dial)))
    assert not wrong
    assert d.middle() == d.home


def test_dials_leave_the_tools_alone(pdf_edit):
    d = Dials(pdf_edit, 'Marker')
    d.put('width', 8)
    # Outside the inner circle a press is the tool's, inside it is the dial's.
    d.touch(d.at(-360 / 7, 68))
    assert d.held() == 'Marker' and not d.js(OPEN)
    d.press('[data-ink=bead]')
    # The value and the place are kept when the wheel is folded and opened again.
    assert d.value('width') == 8 and d.middle() == d.home
    d.touch(d.at(-360 / 7, 64))
    assert d.held() == 'Marker' and d.js(OPEN) and d.value('width') > 8
    d.put('width', 5)
    # A drag that missed the arc by a hair is still the dial's.
    d.touch(*[d.at(-360 / 7 - 4 * k, 70) for k in range(8)])
    assert 5 < d.value('width') < 20 and d.middle() == d.home
    d.put('width', 8)
    # A drag that starts on a tool carries the wheel and leaves the value.
    d.touch(*[(d.at(-360 / 7, 76)[0] - 4 * k, d.at(-360 / 7, 76)[1] - 4 * k) for k in range(8)])
    settled(d.wait)
    assert d.value('width') == 8 and d.middle() != d.home
    # The eraser has no width: a drag there does not change the pen.
    d.press('[data-ink=Erase]')
    d.home = d.middle()
    d.touch(*[d.at(-90 - 3 * k) for k in range(10)])
    settled(d.wait)
    d.press('[data-ink=Marker]')
    assert d.value('width') == 8
