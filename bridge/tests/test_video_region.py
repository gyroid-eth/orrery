"""Synthetic 30 Hz H.264 with dropped frames and a binary counter in the top row."""
import base64
import io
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


@pytest.mark.parametrize('cockpit,program',[
    (False,'codex'),('reply-demo','codex'),(False,'claude-code'),
    (False,'antigravity-cli'),(False,'dsh'),(False,'hermes'),
],indirect=['cockpit'])
def test_video_pins(cockpit,program):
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
      source.documentMedia=async()=>({url:window.clip,mime:'video/mp4'});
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
      window.cost=[0,0];window.videoReads=0;
      CanvasRenderingContext2D.prototype.drawImage=function(image,...args){
        if(image instanceof HTMLVideoElement)videoReads++;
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
    pen='.conversation-preview-add-video-note'
    wait("!!document.querySelector('.conversation-preview-add-video-note')")
    js("window.movie=document.querySelector('.conversation-preview video');movie.play()")
    wait("movie.currentTime>.65")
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
            js.press('.conversation-preview-resume-video')
            wait("movie.getBoundingClientRect().width>0&&!movie.paused&&movie.currentTime>"+str(before+.1))
            js('movie.pause()')
            if program=='hermes':
                js('window.dropPresentation=true')
            if program=='dsh':
                js('window.stalePresentation=true')
            js('movie.currentTime=3.31')
            wait('!movie.seeking')
            if program=='codex':
                # Reproduce the Mac ordering, even if the native event ran first.
                wait('Math.abs(presented-3.3)<.001')
                js("movie.dispatchEvent(new Event('seeking'))")
        js.press(pen)
        wait("!!document.querySelector('.conversation-preview[data-image-edit]')")
        stills.append(still())
        assert js("new Promise(r=>{const before=cost[0];setTimeout(()=>r(cost[0]===before),180)})")
        x,y,w,h=js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
        _drag(client,x+w*.1,y+h*.3,x+w*.55,y+h*.6)
        wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
        client.call('Input.insertText',text='Larger '+str(index))
        if index and program=='codex':  # This draft is already in the composer.
            js.press('.conversation-preview-resume-video')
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
    js.press('.conversation-video-pins button')
    wait("!movie.seeking&&movie.currentTime<3")
    assert still()==stills[0]
    js("document.querySelector('.conversation-pdf-region-cancel-note').click()")
    if program=='codex':
        js.press('.conversation-preview-close')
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
    js.press('#promptInput')
    client.call('Input.insertText',text='Review both')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    if program=='codex':
        wait("readVideoDraft().then(([count])=>count===0)")
        wait("document.querySelectorAll('.conversation-submission .sent-crop img').length===2")
    assert 'Review both' in text and '/fixture/sample.mp4' in text
    assert all('Larger '+str(i) in text for i in range(2))
    assert text.count('[image:')==2
    times=re.findall(r'Video frame at ([0-9.]+) s',text)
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
    let click,video,callback,clock=1.005
    Object.assign(viewer,{readyState:0,duration:NaN,paused:true,pause(){this.paused=true},
      requestVideoFrameCallback(fn){callback=fn},after(){}})
    Object.defineProperty(viewer,'currentTime',{get:()=>clock,set:t=>writes.push(t)})
    global.OrreryImageRegionNote={mount:opts=>{video=opts.video;return {isActive:()=>false}}}
    require('./conversation_video_region.js')
    OrreryVideoRegion.mount({viewer,mediaRef:{media:'a'.repeat(32)},data:{},ref:{},isCurrent:()=>true,
      actions:{insertBefore(){}},iconButton:(_,__,___,fn)=>{click=fn;return {setAttribute(){}}}})
    ;(async()=>{
      await click()
      const early=writes.length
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
      console.log(JSON.stringify([early,writes[0]??null]))
    })()
    """
    import json
    result=subprocess.check_output(['node','-e',script],cwd=Path(__file__).parents[1])
    assert json.loads(result)==[0,7.5]
