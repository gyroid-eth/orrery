/* A video note owns the still that was actually marked. Seeking is only for
   resuming playback, never for making the attachment. */
(function(root){
  'use strict';
  const png='data:image/png;base64,';
  const fail='Frame unavailable. Draft kept.';
  const loading=new Map();
  function whenReady(item,open){
    if(!item?.frame||!loading.has(item.key))return false;
    loading.get(item.key).open=open;
    return true;
  }
  function canvas(w,h){
    const el=document.createElement('canvas');
    el.width=Math.max(1,Math.round(w));el.height=Math.max(1,Math.round(h));
    return el;
  }
  function encode(el){
    const url=el.toDataURL('image/png');
    if(!url.startsWith(png))throw Error(fail);
    return url;
  }
  function time(t){
    const ms=Math.round(t*1000);
    return Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')+'.'+String(ms%1000).padStart(3,'0');
  }
  function summary(frame,box,w,h){
    const pixels=root.OrreryImageRegionNote.pixelsOf(box,w,h);
    return {heading:'Video · '+time(frame.seconds),
      text:'Video frame at '+frame.seconds.toFixed(6)+' s, top-left x0,y0,x1,y1='+pixels.join(',')+' px of '+w+'x'+h+'.'};
  }
  async function prepare(item,signal){
    const {frame,origWidth:w,origHeight:h,box}=item;
    if(frame.blob?.type!=='image/png'||!Number.isFinite(frame.seconds)||
       summary(frame,box,w,h).text!==item.text)throw Error(fail);
    const image=new Image();image.src=URL.createObjectURL(frame.blob);
    try{await image.decode();}finally{URL.revokeObjectURL(image.src);}
    if(image.naturalWidth!==w||image.naturalHeight!==h||signal?.aborted)throw Error(fail);
    const [x,y,r,b]=root.OrreryImageRegionNote.pixelsOf(box,w,h);
    const a=Math.min(1,960/w,540/h),z=Math.min(1,960/(r-x),540/(b-y));
    const top=Math.round(h*a),cw=Math.max(1,Math.round((r-x)*z)),ch=Math.max(1,Math.round((b-y)*z));
    const sheet=canvas(Math.max(w*a,cw),top+8+ch),ctx=sheet.getContext('2d');
    ctx.fillStyle='#14171b';ctx.fillRect(0,0,sheet.width,sheet.height);
    const left=(sheet.width-w*a)/2;
    ctx.drawImage(image,left,0,w*a,top);
    ctx.strokeStyle='#ffb548';ctx.lineWidth=3;
    ctx.strokeRect(left+x*a,y*a,(r-x)*a,(b-y)*a);
    ctx.drawImage(image,x,y,r-x,b-y,Math.floor((sheet.width-cw)/2),top+8,cw,ch);
    return {ok:true,kind:'image-crop',mime:'image/png',data:encode(sheet).slice(png.length)};
  }
  function mount({viewer,body,host,source,ref,data,mediaRef,actions,closeButton,iconButton,owner,isCurrent,stage}){
    const regions=root.OrreryImageRegionNote;
    if(!regions||!mediaRef.media)return null;
    const filePath=data.document_path||ref.path||ref.target||ref.note?.target||ref.media?.target||data.label||ref.label;
    const draftKey=JSON.stringify([owner,filePath]);
    const target={video:true};
    const version=data.video_version||'unversioned';
    // A click in a restored draft can arrive before loadedmetadata.
    const pending={};
    loading.set(draftKey,pending);
    function forget(){if(loading.get(draftKey)===pending)loading.delete(draftKey);}
    const abort=new AbortController(),options={signal:abort.signal};
    const image=new Image();image.className='conversation-preview-image';image.draggable=false;
    const bar=document.createElement('div');
    bar.className='conversation-video-pins';bar.hidden=true;
    bar.style.cssText='position:relative;margin:8px 14px 16px;border-bottom:3px solid var(--hair)';
    const resume=iconButton('conversation-preview-resume-video','play','Resume playback',()=>{
      if(!isCurrent()||!picker?.isActive()||!picker.canResume?.())return;
      picker.toggle(false);
      // An unfinished note can veto leaving the still. Keep play in the user gesture.
      if(!picker.isActive())viewer.play().catch(()=>{}); // Native controls remain available.
    });
    resume.innerHTML='<svg class="mobile-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M6 3v18l15-9Z"/></svg>';
    const edit=iconButton('conversation-preview-add-video-note','edit','Add notes',toggle);
    edit.setAttribute('aria-pressed','false');
    actions.insertBefore(edit,closeButton);
    let pts,callback,frame,picker,serial=0,ownSeek=false,displayUrl;
    // Only retain the timestamp during playback. No per-frame pixel reads.
    function track(_,metadata){
      pts=metadata.mediaTime;
      callback=viewer.requestVideoFrameCallback(track);
    }
    if(viewer.requestVideoFrameCallback)callback=viewer.requestVideoFrameCallback(track);
    // A native seek can fire its event after the new frame callback. For
    // seeks we initiate, invalidate BEFORE the assignment so either order
    // works. A missing native notification gets a fresh presentation below.
    viewer.addEventListener('seeking',()=>{
      if(!ownSeek)pts=undefined;
      ownSeek=false;
    },options);
    viewer.addEventListener('seeked',()=>{ownSeek=false;},options);
    function seek(t){
      pts=undefined;
      viewer.currentTime=Math.max(0,Math.min(viewer.duration,t));
      ownSeek=viewer.seeking;
    }
    function progress(){
      if(bar.hidden||!viewer.duration)return;
      const fraction=(picker?.isActive()?frame.seconds:pts||0)/viewer.duration;
      bar.style.borderImage='linear-gradient(90deg,var(--amber) '+fraction*100+'%,var(--hair) 0) 1';
    }
    let showingPins=false;
    function layoutPins(){
      const width=bar.clientWidth,lanes=[];
      for(const pin of bar.children){
        const x=width*parseFloat(pin.style.left)/100;
        const lane=lanes.findIndex(row=>row.every(other=>Math.abs(other-x)>25));
        const level=lane<0?lanes.length:lane;
        (lanes[level]??=[]).push(x);
        pin.style.bottom=24*level+'px';
      }
      bar.style.height=24*lanes.length+'px';
    }
    const resize=new ResizeObserver(layoutPins);
    function pins(entries,open){
      bar.replaceChildren();bar.hidden=!entries.length;
      if(showingPins!==Boolean(entries.length)){
        showingPins=!showingPins;
        if(showingPins){viewer.addEventListener('timeupdate',progress,options);resize.observe(bar);}
        else{viewer.removeEventListener('timeupdate',progress);resize.disconnect();}
      }
      for(const {note,item,index} of entries){
        if(!item.frame)continue;
        const t=item.frame.seconds,pin=document.createElement('button');
        const fraction=viewer.duration?Math.min(1,t/viewer.duration):0;
        pin.type='button';pin.className='conversation-pdf-region-tag';
        pin.title=time(t);pin.textContent=String(index+1);pin.setAttribute('aria-label','Open video note '+(index+1)+' · '+time(t));
        pin.style.cssText='position:absolute;transform:translateX(-50%);cursor:pointer;min-width:22px;height:22px;'+
          'border:0;border-radius:11px 11px 11px 2px;background:var(--amber);color:var(--bg);font:600 12px var(--mono);'+
          'left:'+fraction*100+'%';
        pin.onclick=()=>open(note.imageRegionProof);bar.append(pin);
      }
      if(showingPins){layoutPins();progress();}
    }
    function display(saved){
      if(displayUrl)URL.revokeObjectURL(displayUrl);
      displayUrl=URL.createObjectURL(saved.blob);
      image.src=displayUrl;
    }
    function show(saved){
      ++serial;viewer.pause();frame=saved;display(saved);
      seek(saved.seconds+.005);
    }
    function setup(){
      if(picker||!viewer.videoWidth||!viewer.videoHeight)return;
      const width=viewer.videoWidth,height=viewer.videoHeight;
      viewer.after(image,bar);
      picker=regions.mount({body,image,source,ref,data:{width,height},draftKey,filePath,isCurrent,
        stage:value=>stage(value,filePath,draftKey),
        video:{target,version,pins,show,frame:()=>frame,matches:f=>f&&f.seconds===frame?.seconds,
          describe:box=>summary(frame,box,image.naturalWidth,image.naturalHeight)},
        onToggle(active){
          // Older phone pickers cannot close the editor safely.
          if(active&&picker?.canResume)actions.insertBefore(resume,edit);else resume.remove();
          viewer.style.display=active?'none':'';
          edit.setAttribute('aria-pressed',String(active));
          host.toggleAttribute('data-image-edit',active);
        }});
      forget();pending.open?.();pending.open=null;
    }
    viewer.addEventListener('loadedmetadata',setup,options);
    viewer.addEventListener('error',forget,options);
    setup();
    async function toggle(){
      if(picker?.isActive()){picker.toggle(false);return;}
      const alreadyPaused=viewer.paused;
      viewer.pause();
      const id=++serial;
      edit.disabled=true;
      try{
        // WebKit can present another frame after pause. Wait for quiet before
        // drawing once and use the presentation timestamp, not the playhead.
        let retries=0,position;
        for(let n=0;n<12;n++){
          const before=pts;
          await new Promise(resolve=>setTimeout(resolve,110));
          if(id!==serial||!isCurrent())return;
          if(!viewer.paused||viewer.error)throw Error(fail);
          if(viewer.seeking||viewer.readyState<2||!Number.isFinite(viewer.duration)||pts!==before)continue;
          if(alreadyPaused&&!retries&&Math.abs(pts-viewer.currentTime)>.5)pts=undefined;
          if(!Number.isFinite(pts)){
            // The playhead is only a seek target. Never send it as the
            // timestamp. A decoder can suppress a same-frame notification.
            if(!viewer.requestVideoFrameCallback)break;
            if(retries===0){
              position=viewer.currentTime;
              seek(position);
            }else if(retries===2){
              // Force a different decoded frame, then return to the requested
              // position. Ignore the intermediate presentation completely.
              seek(position<viewer.duration/2?position+.5:position-.5);
              for(let wait=0;wait<10&&(viewer.seeking||!Number.isFinite(pts));wait++){
                await new Promise(resolve=>setTimeout(resolve,60));
                if(id!==serial||!isCurrent())return;
              }
              if(id!==serial||!isCurrent()||!viewer.paused||viewer.error)return;
              if(viewer.seeking||!Number.isFinite(pts))throw Error(fail);
              seek(position);
            }
            retries++;
            continue;
          }
          setup();
          if(!picker)throw Error(fail);
          const seconds=pts,w=viewer.videoWidth,h=viewer.videoHeight;
          const still=canvas(w,h);still.getContext('2d').drawImage(viewer,0,0);
          const scale=Math.min(1,320/w,200/h),mini=canvas(w*scale,h*scale);
          mini.getContext('2d').drawImage(still,0,0,mini.width,mini.height);
          const blob=await new Promise(resolve=>still.toBlob(resolve,'image/png'));
          if(id!==serial||!isCurrent())return;
          if(!blob?.size)throw Error(fail);
          const saved={id:crypto.randomUUID(),seconds,blob,thumbnail:encode(mini)};
          display(saved);await image.decode();
          if(id!==serial||!isCurrent())return;
          if(pts!==seconds||!viewer.paused||viewer.seeking)continue;
          frame=saved;picker.toggle(true);return;
        }
        throw Error(fail);
      }catch(_){if(id===serial)root.showToast?.(fail,true);}
      finally{edit.disabled=false;}
    }
    return {releaseVoice:()=>picker?.releaseVoice(),dispose(){
      ++serial;forget();abort.abort();resize.disconnect();picker?.dispose();resume.remove();edit.remove();
      host.removeAttribute('data-image-edit');
      if(displayUrl)URL.revokeObjectURL(displayUrl);
      if(callback!=null)viewer.cancelVideoFrameCallback(callback);
    }};
  }
  root.OrreryVideoRegion=Object.freeze({mount,prepare,whenReady});
})(window);
