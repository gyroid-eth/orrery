"""Synthetic 30 Hz H.264 with dropped frames and a binary counter in the top row."""
import base64
import io
import os
import re
from pathlib import Path

import pytest
from PIL import Image
from test_conversation_image_region_browser import _drag
from test_conversation_review_regressions import cockpit, stable_roster
from test_conversation_preview import call, preview, setup


def test_video_version(tmp_path):
    path=tmp_path/'sample.mp4'
    path.write_bytes(b'\0\0\0\x18ftypisom')
    refs=setup(tmp_path,call('mcp__orrery_mail__show_files',{'paths':[path.name]}))
    first=preview(*refs)
    assert first['document_path']==str(path)
    assert preview(*refs)['video_version']==first['video_version']
    path.write_bytes(path.read_bytes()+b'changed')
    assert preview(*refs)['video_version']!=first['video_version']
    store,row,event=refs
    mobile=store.read(event['references'][0]['id'],row,mobile=True)
    assert mobile['document_path']==str(path) and 'video_version' not in mobile
    assert 'document_path' not in store.grant_media(path,mobile=True)


def test_linked_video_path(tmp_path):
    from conversation_preview import clicked_path, ReferenceStore
    note=tmp_path/'review.md'
    note.write_text('[[sample.mp4]]')
    path=tmp_path/'sample.mp4'
    path.write_bytes(b'\0\0\0\x18ftypisom')
    store=ReferenceStore(workspace_roots=[tmp_path])
    link=store.read_document_link(clicked_path(str(note),store)['document'],path.name)
    assert link['document_path']==str(path)
    assert store.media_context(link['media']).path==path


def open_video(cockpit,program='codex',*,paused=False):
    js,wait,client,_,enable=cockpit
    client.call('Page.bringToFront')
    stable_roster(js)
    enable(count=1)
    js('conversationView.close()')
    js(f"currentAgents[0].program='{program}'")
    encoded=base64.b64encode(Path(__file__).with_name('video-vfr.mp4').read_bytes()).decode()
    js("window.clip=URL.createObjectURL(new Blob([Uint8Array.from(atob('"+encoded+"'),c=>c.charCodeAt(0))],{type:'video/mp4'}))")
    js("""(()=>{
      Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
      pinDeck.refresh();
      const source=OrreryConversationSource.Source.prototype,prior=window.fetch;
      source.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
        events:[{id:'clip',kind:'text',role:'assistant',text:'Review',
          references:[{id:'a'.repeat(32),label:'sample.mp4',kind:'file'}]}]});
      let grant=0;
      source.reference=async()=>({ok:true,kind:'video',mime:'video/mp4',media_ref:String(++grant).padStart(32,'0'),
        document_path:'/fixture/sample.mp4',label:'sample.mp4'});
      window.mediaReads=0;source.documentMedia=async()=>{mediaReads++;return {url:window.clip,mime:'video/mp4'};};
      window.sentFrames=[];
      window.fetch=(url,opts)=>{
        if(String(url).includes('/telemetry/prompt-attachment')){
          sentFrames.push(JSON.parse(opts.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+String(sentFrames.length).repeat(32)+'.png'}));
        }
        return prior(url,opts);
      };
      const register=HTMLVideoElement.prototype.requestVideoFrameCallback;
      const draw=CanvasRenderingContext2D.prototype.drawImage;
      window.cost=[0,0];window.videoReads=0;window.filmReads=0;
      CanvasRenderingContext2D.prototype.drawImage=function(image,...args){
        if(image instanceof HTMLVideoElement){
          if(this.canvas.className==='conversation-video-frames')filmReads++;else videoReads++;
        }
        return draw.call(this,image,...args);
      };
      HTMLVideoElement.prototype.requestVideoFrameCallback=function(fn){
        return register.call(this,(t,m)=>{
          if(window.dropPresentation&&m.mediaTime>3){
            window.dropPresentation=false;
            this.requestVideoFrameCallback(fn);
            return;
          }
          if(window.stalePresentation&&m.mediaTime>3){
            window.stalePresentation=false;
            m={...m,mediaTime:1.7};
          }
          const start=performance.now();fn(t,m);cost[0]++;cost[1]+=performance.now()-start;
          window.presented=m.mediaTime;
        });
      };
      conversationView.open();
    })()""")
    wait("!!document.querySelector('.conversation-file')")
    js("document.querySelector('.conversation-file').click()")
    wait("!!document.querySelector('.conversation-preview-add-video-note')")
    js("window.movie=document.querySelector('.conversation-preview video')")
    if paused:
        return
    js("movie.play()")
    wait("movie.currentTime>.65")


@pytest.mark.parametrize('model',[False,True])
def test_scene_ink(cockpit,tmp_path,model):
    import math
    from test_conversation_ink_browser import settled,take
    js,wait,client,*_=cockpit
    if model:
        from test_mesh_ruler import begin,plate
        begin(cockpit,tmp_path,1440,plate())
    else:
        open_video(cockpit)
        js.press('.conversation-preview-add-video-note')
    js("window.q=s=>document.querySelector(s)")
    count=3 if model else 2
    for index in range(count):
        if index:
            if model:
                settled(wait)
                js.press('[data-ink=bead]')
                settled(wait)
                js.press('[data-ink=Select]')
                if index==1:
                    _drag(client,x+w*.5,y+h*.5,x+w*.5+62,y+h*.5-48)
                else:
                    js.press('.mesh-slice')
                    wait("q('.mesh-section-view').getAttribute('aria-busy')==='false'")
            else:
                js.press('.conversation-video-play')
                wait("!movie.paused")
                js("movie.currentTime=3.31")
                wait("!movie.seeking")
                js.press('.conversation-preview-add-video-note')
        take(js,wait,'Loop')
        wait("!!q('.conversation-ink-layer.drawing')?.offsetWidth")
        assert not js("!!q('.conversation-ink-layer button')")
        x,y,w,h=js("(()=>{const r=q('.conversation-ink-layer').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
        cx,cy=((.72,.42) if index==2 else (.5,.5)) if model else (.18,.49)
        for j in range(34):
            angle=math.tau*j/32
            client.call('Input.dispatchMouseEvent',type='mousePressed' if not j else 'mouseReleased' if j==33 else 'mouseMoved',
                        button='left',buttons=int(j!=33),x=x+w*(cx+(.08 if model else .16)*math.cos(angle)),y=y+h*(cy+.17*math.sin(angle)))
        wait("document.activeElement===q('.conversation-pdf-region-editor textarea')")
        client.call('Input.insertText',text='Inspect detail '+str(index))
        js.press('.conversation-pdf-region-add')
        wait("!!q('.conversation-ink-layer button')")
    wait(f"Array.from(document.querySelectorAll('.pin-file .pin-preview img')).filter(i=>i.naturalWidth).length==={count}")
    assert not js("!!q('.pin-file .pin-preview span')")
    assert js("q('.pin-file .pin-text').placeholder.includes('Inspect detail 0')")
    js.press('.pin-file .pin-preview' if model else '.conversation-video-pins button')
    wait("!!q('.conversation-ink-layer button')")
    js.press('.conversation-ink-layer button')
    wait("document.activeElement.value==='Inspect detail 0'")
    js.press('.conversation-pdf-region-cancel-note')
    # Additional freehand strokes belong to the restored scene, not a new upload.
    x,y,w,h=js("(()=>{const r=q('.conversation-ink-layer').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+.4*w,y+.75*h,x+.63*w,y+.75*h)
    js.press('#promptInput')
    client.call('Input.insertText',text='Check views')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    assert all('Inspect detail '+str(i) in text for i in range(count))
    assert js('meshUploads.length' if model else 'sentFrames.length')==count
    data=js(('meshUploads' if model else 'sentFrames')+'[0].data')
    png=Image.open(io.BytesIO(base64.b64decode(data))).convert('RGB')
    assert any(r>160 and g<100 and b<120 for r,g,b in png.crop(
        (int(.42*png.width),int(.73*png.height),int(.6*png.width),int(.77*png.height))).getdata())
    if model:
        eyes=re.findall(r'Orthographic view from \(([^)]*)\)',text)
        assert len(eyes)==2 and eyes[0]!=eyes[1]
        assert text.count('3D view')==3 and re.findall(r'3D view · ([+-][XYZ])',text)==['+Z']
        assert 'Slice Z = 2, zoom 1, pan (0, 0). Solid view from (' in text
    else:
        times=re.findall(r'Video frame at ([0-9.]+) s',text)
        assert len(times)==2 and float(times[0])<3<float(times[1])


def test_video_first_frame(cockpit):
    js,wait,client,_,_=cockpit
    open_video(cockpit,paused=True)
    wait("movie.readyState>=2&&!movie.seeking")
    assert js("movie.preload==='metadata'&&new URL(movie.src).hash==='#t=0.001'")
    assert js("movie.paused&&movie.muted&&!movie.played.length&&movie.currentTime<.01")
    assert js("""(()=>{const c=document.createElement('canvas'),ctx=c.getContext('2d');
        ctx.drawImage(movie,0,0,32,18);
        return ctx.getImageData(0,0,32,18).data.some((v,i)=>i%4!==3&&v>50)})()""")
    if os.getenv('FIRST_SHOT'):
        Path(os.environ['FIRST_SHOT']).write_bytes(base64.b64decode(client.call('Page.captureScreenshot',format='png')['data']))
    # A fragment is only a seek target. Pin the actual decoded timestamp.
    js.press('.conversation-preview-add-video-note')
    wait("!!document.querySelector('.conversation-preview[data-image-edit]')")
    x,y,w,h=js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+w*.1,y+h*.3,x+w*.55,y+h*.6)
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
    client.call('Input.insertText',text='Opening frame')
    js.press('.conversation-pdf-region-add')
    wait("document.querySelector('.conversation-video-pins button')?.title.endsWith('0:00.000')")


def test_video_editor_scrub(cockpit):
    from test_conversation_ink_browser import take
    js,wait,client,*_=cockpit
    client.call('Emulation.setDeviceMetricsOverride',width=1440,height=900,deviceScaleFactor=1,mobile=False)
    open_video(cockpit,paused=True)
    wait("!movie.seeking&&movie.readyState>=2")
    js("""window.q=s=>document.querySelector(s);
      window.layout=()=>['.conversation-preview','.conversation-preview-add-video-note','.conversation-video-play']
        .map(s=>{const r=q(s).getBoundingClientRect();return [r.x,r.y,r.width,r.height]})""")
    before=js('layout()')
    js.press('.conversation-preview-add-video-note')
    wait("!!q('.conversation-preview[data-image-edit]')")
    assert js('layout()')==before
    take(js,wait,'Pen')
    wait("!!q('.conversation-ink-layer.drawing')")
    x,y=js("(()=>{const r=q('.conversation-ink-layer').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
    _drag(client,x-40,y,x+40,y)
    wait("!!q('.conversation-video-pins button')")
    x,y,w=js("(()=>{const r=q('.conversation-video-range').getBoundingClientRect();return [r.x,r.y+r.height/2,r.width]})()")
    for a,b in [(0,.6),(.6,0)]:
        _drag(client,x+max(1,w*a),y,x+max(1,w*b),y)
        wait("!q('.conversation-preview-add-video-note').disabled&&!!q('.conversation-ink-layer.drawing')")
        assert abs(js('movie.currentTime/movie.duration')-b)<.02
        if b:
            assert not js("!!q('.conversation-ink-layer canvas')")
        else:
            wait("!!q('.conversation-ink-layer canvas')")
    assert js('videoReads')==3
    marked=js('layout()')
    js.press('.conversation-video-play')
    wait('!movie.paused')
    js.press('.conversation-video-play')
    assert js('movie.paused&&layout()')==marked


def select_interval(js,wait,start,end):
    for name,t in [('from',start),('to',end)]:
        js(f'movie.pause();movie.currentTime={t}')
        wait(f"!movie.seeking&&Math.abs(movie.currentTime-{t})<.04")
        js.press('.conversation-video-'+name)
    wait("!!document.querySelector('.conversation-video-end').offsetWidth")


def test_video_point_comment(cockpit):
    js,wait,client,*_=cockpit
    open_video(cockpit,paused=True)
    wait("movie.readyState>=2&&!movie.seeking")
    js("movie.currentTime=2.25")
    wait("!movie.seeking")
    js.press('.video-comment textarea')
    client.call('Input.insertText',text='Keep this moment')
    js.press('.conversation-pdf-region-add')
    wait("document.querySelector('.conversation-video-pins button')?.title.endsWith('0:02.250')")
    js.press('.conversation-video-pins button')
    wait("document.querySelector('.video-comment textarea').value==='Keep this moment'")
    assert js("document.querySelector('.conversation-video-strip').hidden&&movie.paused&&Math.abs(movie.currentTime-2.25)<.01")


def test_video_drag_return(cockpit):
    open_video(cockpit)
    js,wait,client,_,_=cockpit
    select_interval(js,wait,1.8,3.6)
    x,y=js("""(()=>{const r=document.querySelector('.conversation-video-start').getBoundingClientRect();
        return [r.x+22,r.y+22]})()""")
    for kind,dx in [('mousePressed',0),('mouseMoved',45),('mouseMoved',0),('mouseReleased',0)]:
        client.call('Input.dispatchMouseEvent',type=kind,x=x+dx,y=y,button='left',
                    buttons=0 if kind=='mouseReleased' else 1,clickCount=1)
    assert js("document.querySelector('.conversation-video-start').title==='Start 1.8s'")
    assert js("document.querySelector('.conversation-video-end').title.endsWith('3.6s')")
    js.press('.conversation-video-play')
    wait("!movie.paused&&movie.currentTime>=1.8")
    wait("movie.paused&&Math.abs(movie.currentTime-3.6)<.15")
    js("document.querySelector('.conversation-video-start').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}))")
    assert js("document.querySelector('.conversation-video-start').title==='Start 1.9s'")


@pytest.mark.parametrize('hide',['background','reader'])
def test_video_hidden_loop(cockpit,hide):
    open_video(cockpit)
    js,wait,client,_,_=cockpit
    select_interval(js,wait,1.2,4.8)
    js.press('.conversation-video-play')
    wait("!movie.paused")
    js("window.restarts=0;movie.play=()=>{restarts++;return Promise.resolve()}")
    if hide=='background':
        js("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))")
    else:
        js("activeId=null;document.dispatchEvent(new Event('oc:stage-agent'))")
    js("movie.dispatchEvent(new Event('ended'))")
    assert js("[movie.paused,restarts]")==[True,0]


@pytest.mark.parametrize('cockpit,program',[
    (False,'codex'),('reply-demo','codex'),(False,'claude-code'),
    (False,'antigravity-cli'),(False,'dsh'),(False,'hermes'),
],indirect=['cockpit'])
def test_video_pins(cockpit,program):
    open_video(cockpit,program)
    js,wait,client,_,_=cockpit
    pen='.conversation-preview-add-video-note'
    print('elapsed, callbacks and ms',js('[movie.currentTime,...cost]'))
    assert js('videoReads')==0
    def still():
        return js("""(async()=>{
          const image=document.querySelector('.conversation-preview-image');
          await image.decode();
          const canvas=document.createElement('canvas');
          canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
          canvas.getContext('2d').drawImage(image,0,0);
          return canvas.toDataURL();
        })()""")
    stills=[]
    for index in range(2):
        if index:
            before=js('movie.currentTime')
            js.press('.conversation-video-play')
            wait("movie.getBoundingClientRect().width>0&&!movie.paused&&movie.currentTime>"+str(before+.1))
            js('movie.pause()')
            if program=='hermes':
                js('window.dropPresentation=true')
            if program=='dsh':
                js('window.stalePresentation=true')
            js('movie.currentTime=3.34')
            wait('!movie.seeking')
            if program=='codex':
                # Reproduce the Mac ordering, even if the native event ran first.
                wait('Math.abs(presented-10/3)<.001')
                js("movie.dispatchEvent(new Event('seeking'))")
            assert js("!!document.querySelector('.conversation-video-range')")
            js("""(()=>{const speed=document.querySelector('.conversation-video-speed');
              speed.value='1.5';speed.dispatchEvent(new Event('change'));})()""")
            assert js("movie.playbackRate===1.5")
            select_interval(js,wait,3.3,5.4)
            js.press('.conversation-video-start')
            wait("!movie.seeking && Math.abs(movie.currentTime-3.3)<.04")
            assert js("document.querySelector('.conversation-video-end').title.includes('5.')")
            assert js('mediaReads===1&&videoReads===1&&filmReads<=12')
            if program=='hermes' and os.getenv('VIDEO_SHOT'):
                Path(os.environ['VIDEO_SHOT']).write_bytes(base64.b64decode(client.call('Page.captureScreenshot',format='png')['data']))
        js.press(pen)
        wait("!!document.querySelector('.conversation-preview[data-image-edit]')")
        stills.append(still())
        assert js("new Promise(r=>{const before=cost[0];setTimeout(()=>r(cost[0]===before),180)})")
        x,y,w,h=js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
        _drag(client,x+w*.1,y+h*.3,x+w*.55,y+h*.6)
        wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
        client.call('Input.insertText',text='Larger '+str(index))
        if index and program=='codex':  # This draft is already in the composer.
            js.press('.conversation-video-play')
            wait('!movie.paused')
            continue
        js("document.querySelector('.conversation-pdf-region-add').click()")
        wait("document.querySelectorAll('.conversation-video-pins button').length==="+str(index+1))
    assert js("document.querySelectorAll('.pin-file .pin-preview').length")==2
    if program=='codex':
        # The per-keystroke record must only reference the two immutable stills.
        js("""window.readVideoDraft=async()=>{
          const db=await new Promise(r=>{const req=indexedDB.open('orrery.desktop.pins.v1');req.onsuccess=()=>r(req.result)});
          const rows=await new Promise(r=>{const req=db.transaction('drafts').objectStore('drafts').getAll();req.onsuccess=()=>r(req.result)});
          db.close();
          return [rows.filter(v=>v.blob?.size).length,
            rows.some(v=>v.notes?.length===2&&v.notes.every(n=>n.image.frame.id&&!n.image.frame.blob))];
        }""")
        wait("readVideoDraft().then(([count,lean])=>count===2&&lean)")
    if program=='antigravity-cli':
        js.press(pen)
        before=js('videoReads')
        js.press('.video-comment textarea')
        wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
        client.call('Input.insertText',text='Shorten this interval')
        js.press('.conversation-pdf-region-add')
        wait("document.querySelectorAll('.conversation-video-pins button').length===3")
        assert js('videoReads')==before
        js.press('.conversation-video-pins button:nth-child(3)')
        wait("document.activeElement.value==='Shorten this interval'")
        js.press('.conversation-pdf-region-cancel-note')
    js.press('.conversation-video-pins button')
    wait("!movie.seeking&&movie.currentTime<3")
    assert still()==stills[0]
    js("document.querySelector('.conversation-pdf-region-cancel-note').click()")
    if program=='codex':
        js.press('.conversation-preview-close')
        assert js("movie.playbackRate===1")
        assert js("""(async()=>{
          const before=cost[0];
          await new Promise(r=>setTimeout(r,150));
          return cost[0]===before;
        })()""")
        js.press('.pin-file .pin-preview')
        wait("!!document.querySelector('.conversation-preview[data-image-edit]')")
        assert still()==stills[0]
        js("document.querySelector('.conversation-pdf-region-cancel-note').click()")
        # An unavailable still must never silently degrade to a text-only note.
        assert js("""(async()=>{
          const native=HTMLCanvasElement.prototype.toDataURL;
          try{
            HTMLCanvasElement.prototype.toDataURL=()=> 'data:,';
            const result=await pinDeck.reader.captureImageRegionPreflight().prepareCrops({
              upload:async()=>{throw Error('unexpected upload')},stillOwnsDraft:()=>true});
            return result.error;
          }finally{HTMLCanvasElement.prototype.toDataURL=native}
        })()""")=='Frame unavailable. Draft kept.'
    js("OrreryConversationSource.Source.prototype.documentMedia=()=>{throw Error('offline')}")
    if program=='hermes':
        # Peer delivery uses a saved still and an absolute upload receipt.
        assert js("""(async()=>{
          const path='/remote/.orrery-input-images/'+'c'.repeat(32)+'.png';
          const result=await pinDeck.reader.captureImageRegionPreflight().prepareCrops({
            program:'hermes',stillOwnsDraft:()=>true,upload:async()=>[path],
            peerCrop:()=>{throw Error('unexpected source read')}});
          return result.quotes[1].text.includes('Video range [')&&result.quotes[1].text.endsWith(path+'.');
        })()""")
    js.press('#promptInput')
    client.call('Input.insertText',text='Review both')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    if program=='codex':
        wait("readVideoDraft().then(([count])=>count===0)")
        wait("document.querySelectorAll('.conversation-submission .sent-crop img').length===2")
    assert '1.5×' not in text
    assert 'Review both' in text and '/fixture/sample.mp4' in text
    assert all('Larger '+str(i) in text for i in range(2))
    assert text.count('[image:')==2
    times=re.findall(r'Video frame at ([0-9.]+) s',text)
    ranges=re.findall(r'Video range \[([0-9.]+), ([0-9.]+)\) s',text)
    if program=='antigravity-cli':
        assert 'Shorten this interval' in text and len(ranges)==2
    else:
        assert len(ranges)==1
    for span in ranges:
        assert tuple(map(float,span))==pytest.approx((3.3,5.4),abs=.04)
    assert len(times)==2 and float(times[1])>3>float(times[0])
    boxes=re.findall(r'x0,y0,x1,y1=([0-9,]+) px',text)
    assert len(boxes)==2
    assert js('sentFrames.length')==2
    for i,t in enumerate(times):
        payload=js('sentFrames['+str(i)+']')
        raw=payload['data']
        im=Image.open(io.BytesIO(base64.b64decode(raw)))
        assert im.height>360
        original=Image.open(io.BytesIO(base64.b64decode(stills[i].split(',')[1])))
        assert original.crop((0,0,640,80)).convert('RGB').tobytes()==im.crop((0,0,640,80)).convert('RGB').tobytes()
        crop=original.crop(tuple(map(int,boxes[i].split(',')))).convert('RGB')
        left=(im.width-crop.width)//2
        sent=im.crop((left,368,left+crop.width,im.height)).convert('RGB')
        assert crop.size==sent.size
        assert crop.tobytes()==sent.tobytes()
        tick=sum((im.getpixel((38+b*40,38))[0]>128)<<(9-b) for b in range(10))
        assert tick==round(float(t)*30)


def test_noop_seek_and_early_pencil():
    """No seek events for a no-op assignment. A slow load has no duration yet."""
    import subprocess
    script = r"""
    global.window=global
    global.Image=class {}
    global.ResizeObserver=class {}
    global.document={createElement:()=>({style:{}})}
    global.setTimeout=fn=>queueMicrotask(fn)
    const viewer=new EventTarget(),writes=[]
    const notices=[]
    let click,video,callback,clock=1.005
    Object.assign(viewer,{readyState:0,duration:NaN,paused:true,pause(){this.paused=true},
      requestVideoFrameCallback(fn){callback=fn},after(){}})
    Object.defineProperty(viewer,'currentTime',{get:()=>clock,set:t=>writes.push(t)})
    global.OrreryImageRegionNote={mount:opts=>{video=opts.video;return {isActive:()=>false}}}
    require('./conversation_video_region.js')
    OrreryVideoRegion.mount({viewer,mediaRef:{media:'a'.repeat(32)},data:{},ref:{},isCurrent:()=>true,
      notify:text=>{notices.push(text)},actions:{insertBefore(){}},iconButton:(_,__,___,fn)=>{click=fn;return {setAttribute(){}}}})
    ;(async()=>{
      await click()
      const early=writes.length,loading=notices.at(-1)
      writes.length=0
      Object.assign(viewer,{videoWidth:640,videoHeight:360,duration:9,readyState:4})
      viewer.dispatchEvent(new Event('loadedmetadata'))
      video.show({seconds:1,blob:new Blob()})
      writes.length=0
      callback(0,{mediaTime:1})
      viewer.paused=false
      clock=7.5
      viewer.dispatchEvent(new Event('seeking'))
      viewer.dispatchEvent(new Event('seeked'))
      await click()
      const retry=writes[0],restored=writes.at(-1),failed=notices.at(-1)
      viewer.requestVideoFrameCallback=undefined
      notices.length=0
      await click()
      console.log(JSON.stringify([early,loading,retry,restored,failed,notices.at(-1)]))
    })()
    """
    import json
    result=subprocess.check_output(['node','-e',script],cwd=Path(__file__).parents[1])
    assert json.loads(result)==[0, 'Video still loading. Try again.', 7.5, 7.5,
                                'Frame unavailable. Draft kept.', 'Frame unavailable. Draft kept.']
