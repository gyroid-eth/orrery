/* A video note owns the still that was actually marked. Seeking is only for
   resuming playback, never for making the attachment. */
(function(root){
  'use strict';
  const png='data:image/png;base64,';
  const fail='Frame unavailable. Draft kept.';
  const loading=new Map();
  function whenReady(item,open){
    if(!(item?.frame||item?.range)||!loading.has(item.key))return false;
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
  // Keep exact media ends and previously saved boundaries off the tenths grid.
  const seconds=t=>Number.isInteger(t*10)?t.toFixed(1):String(Number(t.toFixed(6)));
  const interval=([from,to])=>seconds(from)+'s – '+seconds(to)+'s';
  function describeRange([from,to]){
    if(!Number.isFinite(from)||!Number.isFinite(to)||from<0||to<=from)throw Error(fail);
    return {heading:'Video · '+interval([from,to]),
      text:'Video range ['+seconds(from)+', '+seconds(to)+') s (end excluded).'};
  }
  function summary(frame,box,w,h){
    const pixels=root.OrreryImageRegionNote.pixelsOf(box,w,h);
    const range=frame.range&&describeRange(frame.range);
    return {heading:range?.heading||'Video · '+time(frame.seconds),
      text:'Video frame at '+frame.seconds.toFixed(6)+' s, top-left x0,y0,x1,y1='+pixels.join(',')+' px of '+w+'x'+h+'.'+(range?' '+range.text:'')};
  }
  async function prepare(item,signal){
    const {frame,origWidth:w,origHeight:h,box}=item;
    if(frame.blob?.type!=='image/png'||!Number.isFinite(frame.seconds)||
       summary(frame,box,w,h).text!==item.text)throw Error(fail);
    if(item.ink)return root.OrreryInk.compose({...item.ink,blob:frame.blob});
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
  // Use the player's timebase. A presentation callback is not a frame index.
  // Moving a finger only previews a range; one seek on release avoids remote reads.
  function timeline(viewer,bar,seek,leave,editing,comment,options,notify){
    const el=(tag,name,parent)=>{
      const n=document.createElement(tag);n.className='conversation-video-'+name;
      parent?.append(n);return n;
    };
    const panel=el('div','tools'),row=el('div','position',panel),tools=el('div','selection',panel);
    const accent='var(--amber,#f2b65a)';
    const {width:originalWidth,marginInline}=viewer.style;
    viewer.style.marginInline='auto';
    panel.style.cssText='width:100%;box-sizing:border-box;margin:4px 0';
    for(const line of [row,tools])line.style.cssText='display:flex;gap:4px;align-items:center;justify-content:center;flex-wrap:wrap';
    function label(n,text){n.title=text;n.setAttribute('aria-label',text);}
    function control(name,text,title,fn,parent=tools){
      const b=el('button',name,parent);b.type='button';b.textContent=text;label(b,title);
      b.style.cssText='box-sizing:border-box;min-width:40px;min-height:42px;padding:3px;border-radius:9px;'+
        'border:1px solid var(--hair,#7776);background:var(--panel-2,#20242b);color:var(--ink,#eee);font:16px system-ui;cursor:pointer;touch-action:manipulation';
      b.onclick=fn;return b;
    }
    const native=viewer.controls,originalRate=viewer.playbackRate;
    let expanded=false;
    function togglePlayback(){
      if(panel.inert||!leave())return;
      if(viewer.paused)viewer.play().catch(()=>{viewer.controls=true;});
      else viewer.pause();
    }
    const play=control('play','▶','Play',togglePlayback,row);
    function playback(){
      play.textContent=viewer.paused?'▶':'Ⅱ';label(play,viewer.paused?'Play':'Pause');
    }
    viewer.addEventListener('click',()=>{if(!viewer.controls)togglePlayback();},options);
    viewer.addEventListener('play',playback,options);
    viewer.addEventListener('pause',playback,options);
    playback();
    const lane=el('div','lane',row),rail=el('div','range',lane);
    lane.style.cssText='flex:1;min-width:64px';
    rail.style.cssText='position:relative;height:44px;touch-action:pan-y pinch-zoom;cursor:crosshair;user-select:none';
    rail.tabIndex=0;rail.setAttribute('role','slider');rail.setAttribute('aria-valuemin','0');
    label(rail,'Drag to select a range, tap to seek');
    const track=el('div','track',rail),band=el('div','band',rail),head=el('div','head',rail);
    track.style.cssText='position:absolute;inset:20px 0;background:currentColor;opacity:.32;border-radius:4px';
    band.style.cssText='position:absolute;top:17px;height:10px;border-radius:4px;background:'+accent;
    head.style.cssText='position:absolute;top:10px;width:3px;height:24px;background:currentColor;transform:translateX(-50%)';
    const stamp=control('stamp','','Set range start',mark,row);
    stamp.style.font='12px monospace';
    const speed=el('select','speed',row);
    label(speed,'Playback speed (view only)');
    speed.style.cssText=stamp.style.cssText+';width:58px;appearance:auto';
    function rate(){
      const values=[...new Set([.5,.75,1,1.25,1.5,2,viewer.playbackRate])].sort((a,b)=>a-b);
      speed.replaceChildren(...values.map(x=>new Option(x+'×',String(x),false,x===viewer.playbackRate)));
      speed.add(new Option(expanded?'Hide video controls':'Audio / full screen…','native'));
    }
    rate();speed.onchange=()=>{
      if(speed.value==='native'){expanded=!expanded;viewer.controls=expanded;rate();}
      else viewer.playbackRate=Number(speed.value);
    };
    viewer.addEventListener('ratechange',rate,options);
    let a=null,b=null,first=true,loop=false,drag=null,raf;
    control('prev','‹','Move selected boundary back 0.1 s',()=>step(-.1));
    const start=control('start','','Start',()=>focus(true));
    const end=control('end','','End',()=>b===null?mark():focus(false));
    start.style.font=end.style.font='12px monospace';
    start.style.flexGrow=end.style.flexGrow='1';
    control('next','›','Move selected boundary forward 0.1 s',()=>step(.1));
    const repeat=control('loop','↻','Repeat selection',()=>{
      if(!leave())return;
      loop=!loop;
      if(loop){viewer.pause();seek(a);viewer.play().catch(stop);}
      else viewer.pause();
      render();
    });
    const needEnd=()=>notify('Drag across the timeline to select a start and end.');
    const add=control('comment','+','Comment on range without a box',()=>b===null?needEnd():comment());
    control('clear','×','Clear range',()=>restore(null));
    function stop(){loop=false;cancelAnimationFrame(raf);render();}
    function suspend(){
      if(loop){stop();viewer.pause();}
    }
    document.addEventListener('visibilitychange',()=>{if(document.hidden)suspend();},options);
    root.addEventListener('pagehide',suspend,options);
    function select(n,on){
      n.setAttribute('aria-pressed',String(on));
      n.style.borderColor=on?accent:'var(--hair,#7776)';
      n.style.color=on?accent:'var(--ink,#eee)';
    }
    const round=t=>Math.round(t*10)/10;
    function position(t=viewer.currentTime){
      if(!Number.isFinite(viewer.duration)||!viewer.duration)return;
      const shown=Math.min(viewer.duration,round(t));
      head.style.left=100*t/viewer.duration+'%';stamp.textContent=seconds(shown)+'s';
      rail.setAttribute('aria-valuenow',String(shown));
    }
    function render(){
      const d=viewer.duration;
      panel.hidden=!(Number.isFinite(d)&&d>0);
      viewer.controls=panel.hidden||expanded;
      if(panel.hidden)return;
      rail.setAttribute('aria-valuemax',String(d));
      position();
      tools.style.display=a===null?'none':'flex';
      label(stamp,a!==null&&b===null?'Set range end':'Set range start');
      band.hidden=b===null;
      if(b!==null){band.style.left=100*a/d+'%';band.style.width=100*(b-a)/d+'%';}
      start.textContent=a===null?'':seconds(a)+'s';end.textContent=b===null?'→|':seconds(b)+'s';
      label(start,'Start '+start.textContent);label(end,b===null?'Set range end':'End (exclusive) '+end.textContent);
      select(start,first);select(end,!first);select(repeat,loop);
      repeat.disabled=b===null;add.disabled=a===null;
    }
    function restore(range){
      a=range?.[0]??null;b=range?.[1]??null;first=true;stop();
    }
    function focus(left){viewer.pause();first=left;seek(left?a:b);stop();}
    function mark(){
      viewer.pause();
      const t=Math.min(viewer.duration,round(viewer.currentTime));
      if(a!==null&&b===null&&t>a){b=t;first=false;}
      else if(t<viewer.duration){a=t;b=null;first=true;needEnd();}
      else needEnd();
      stop();
    }
    function step(delta){
      const old=first?a:b,t=round(old+delta);
      if(first&&t<(b??viewer.duration))a=Math.max(0,t);
      if(!first&&t>a)b=Math.min(viewer.duration,t);
      if(old===(first?a:b))return notify('Cannot move this boundary any further.');
      focus(first);
    }
    const point=e=>{
      const r=rail.getBoundingClientRect();
      const seconds=(e.clientX-r.left)*viewer.duration/r.width;
      return Math.min(viewer.duration,Math.max(0,drag?.scrub?seconds:round(seconds)));
    };
    function cancel(){
      if(!drag)return;
      ({a,b,first}=drag);drag=null;render();
    }
    rail.onpointerdown=e=>{
      if(!e.isPrimary){cancel();return;}
      if(e.button!==0)return;
      try{rail.setPointerCapture(e.pointerId);}catch{}
      drag={id:e.pointerId,t:point(e),x:e.clientX,a,b,first,scrub:editing()&&e.pointerType!=='touch'};
    };
    function preview(e){
      const t=point(e);
      if(drag.scrub){position(t);return true;}
      if(Math.abs(e.clientX-drag.x)<3||t===drag.t){
        if(drag.moved){({a,b,first}=drag);render();}
        return false;
      }
      viewer.pause();loop=false;drag.moved=true;
      a=Math.min(t,drag.t);b=Math.max(t,drag.t);first=t<drag.t;
      render();position(t);
      return true;
    }
    rail.onpointermove=e=>{if(drag&&e.pointerId===drag.id)preview(e);};
    rail.onpointerup=e=>{
      if(!drag||e.pointerId!==drag.id)return;
      if(!preview(e)&&drag.moved)return cancel();
      // Touch drags select a range even on a paused drawing. A tap still
      // changes the frame. Keep the old range if a draft prevents leaving.
      if(drag.moved&&editing()&&!leave())return cancel();
      const t=drag.moved?a:point(e);
      drag=null;viewer.pause();stop();seek(t);
    };
    rail.onpointercancel=rail.onlostpointercapture=cancel;
    rail.onkeydown=e=>{
      if(e.key==='Enter')mark();
      else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
        const delta=e.key==='ArrowLeft'?-.1:.1;
        if(a!==null)step(delta);else{viewer.pause();seek(viewer.currentTime+delta);}
      }else return;
      e.preventDefault();e.stopPropagation();
    };
    function tick(){
      if(!loop||viewer.paused||options.signal.aborted)return;
      if(!viewer.seeking&&viewer.currentTime>=b)seek(a);
      raf=requestAnimationFrame(tick);
    }
    viewer.addEventListener('play',()=>{cancelAnimationFrame(raf);tick();},options);
    viewer.addEventListener('pause',()=>cancelAnimationFrame(raf),options);
    viewer.addEventListener('ended',()=>{if(loop){seek(a);viewer.play().catch(stop);}},options);
    viewer.addEventListener('timeupdate',()=>{if(!drag)position();},options);
    viewer.addEventListener('durationchange',render,options);
    render();
    lane.prepend(bar);
    return {panel,restore,range:()=>b===null?null:[a,b],stop,suspend,
      dispose(){
        suspend();viewer.controls=native;viewer.style.width=originalWidth;viewer.style.marginInline=marginInline;
        if(viewer.playbackRate!==originalRate)viewer.playbackRate=originalRate;
        cancelAnimationFrame(raf);panel.remove();
      }};
  }
  function mount({viewer,body,host,source,ref,data,mediaRef,actions,closeButton,iconButton,owner,isCurrent,stage,notify=message=>{root.showToast?.(message,true);}}){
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
    bar.style.cssText='position:relative;margin:4px 0 0';
    function leave(){
      if(!picker?.isActive())return true;
      if(!isCurrent())return false;
      if(picker.canResume&&!picker.canResume()){
        notify('Finish the open note, voice input or upload first.');return false;
      }
      picker.toggle(false);
      return !picker.isActive();
    }
    const edit=iconButton('conversation-preview-add-video-note','edit','Add notes',toggle);
    edit.setAttribute('aria-pressed','false');
    actions.insertBefore(edit,closeButton);
    let controls,pts,callback,frame,picker,serial=0,ownSeek=false,displayUrl;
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
    // Only editor seeks capture a still. Playback and loop seeks stay native.
    function move(t){
      if(!picker.isActive())return seek(t);
      const drawing=host.classList.contains('inking');
      if(!leave())return;
      seek(t);
      capture(true,drawing);
    }
    const inkIds=new Map();
    let showingPins=false;
    const spacing=viewer.ownerDocument?.defaultView?.matchMedia('(pointer: coarse)').matches?40:26;
    function layoutPins(){
      const width=bar.clientWidth,lanes=[];
      for(const pin of bar.children){
        const x=width*parseFloat(pin.style.left)/100;
        const lane=lanes.findIndex(row=>row.every(other=>Math.abs(other-x)>=spacing));
        const level=lane<0?lanes.length:lane;
        (lanes[level]??=[]).push(x);
        pin.style.bottom=spacing*level+'px';
      }
      bar.style.height=spacing*lanes.length+'px';
    }
    const resize=new ResizeObserver(layoutPins);
    function pins(entries,open){
      bar.replaceChildren();bar.hidden=!entries.length;
      if(showingPins!==Boolean(entries.length)){
        showingPins=!showingPins;
        if(showingPins)resize.observe(bar);
        else resize.disconnect();
      }
      for(const {note,item,index} of entries){
        if(!item.frame&&!item.range)continue;
        if(frame&&item.ink&&(item.frame?.id===frame.id||item.ink.version===frame.id))inkIds.set(frame.seconds,frame.id);
        const [t,end]=item.range||item.frame.range||[item.frame.seconds],pin=document.createElement('button');
        const fraction=viewer.duration?Math.min(1,t/viewer.duration):0;
        pin.type='button';pin.className='conversation-pdf-region-tag';
        pin.title='Open video note '+(index+1)+' · '+(end?interval([t,end]):time(t));
        pin.textContent=String(index+1);pin.setAttribute('aria-label',pin.title);
        pin.style.cssText='position:absolute;transform:translateX(-50%);cursor:pointer;min-width:22px;height:22px;'+
          'border:0;border-radius:11px 11px 11px 2px;background:var(--amber);color:var(--bg);font:600 12px var(--mono);'+
          'left:'+fraction*100+'%';
        if(spacing===40)Object.assign(pin.style,{width:'40px',height:'40px',padding:'0',border:'8px solid transparent',
          borderRadius:'20px 20px 20px 10px',boxSizing:'border-box',backgroundClip:'padding-box'});
        pin.onclick=()=>open(note.imageRegionProof);bar.append(pin);
      }
      if(showingPins)layoutPins();
    }
    function display(saved){
      if(displayUrl)URL.revokeObjectURL(displayUrl);
      displayUrl=URL.createObjectURL(saved.blob);
      image.src=displayUrl;
    }
    function show(saved){
      ++serial;viewer.pause();frame=saved;display(saved);controls?.restore(saved.range);
      seek(saved.seconds+.005);
    }
    function showRange(range){
      viewer.pause();controls.restore(range);seek(range[0]);
    }
    function setup(){
      if(picker||!viewer.videoWidth||!viewer.videoHeight)return;
      const width=viewer.videoWidth,height=viewer.videoHeight;
      const displayWidth='min(100%, calc(min(55vh, var(--video-height,55vh)) * '+width/height+'))';
      viewer.after(image,bar);
      picker=regions.mount({body,image,source,ref,data:{width,height},draftKey,filePath,isCurrent,
        stage:value=>stage(value,filePath,draftKey),
        video:{target,version,displayWidth,pins,show,showRange,describeRange,anchor:()=>controls.panel.getBoundingClientRect(),frame:()=>frame,matches:f=>f&&f.seconds===frame?.seconds,
          describe:box=>summary(frame,box,frame.width||image.naturalWidth,frame.height||image.naturalHeight)},
        onToggle(active){
          viewer.style.display=active?'none':'';
          edit.setAttribute('aria-pressed',String(active));
          host.toggleAttribute('data-image-edit',active);
        }});
      if(picker?.selectRange){
        controls=timeline(viewer,bar,move,leave,picker.isActive,()=>{
          if(!leave())return;
          const range=controls.range();
          if(!range||!isCurrent())return;
          viewer.pause();controls.stop();
          picker.selectRange(range,describeRange(range),controls.panel.getBoundingClientRect());
        },options,notify);
        image.parentElement.after(controls.panel);
        viewer.style.width=displayWidth;
      }
      forget();pending.open?.();pending.open=null;
    }
    viewer.addEventListener('loadedmetadata',setup,options);
    viewer.addEventListener('error',forget,options);
    setup();
    function toggle(){
      if(edit.disabled)return;
      if(picker?.isActive())return leave();
      return capture();
    }
    async function capture(moved=false,drawing=false){
      if(controls&&picker.dismiss?.()===false)return;
      let range=controls?.range();
      controls?.stop();
      const alreadyPaused=viewer.paused;
      const loadingFrame=viewer.readyState<2;
      if(range&&(viewer.currentTime<range[0]||viewer.currentTime>=range[1])){
        if(moved)range=null;else seek(range[0]);
      }
      viewer.pause();
      const id=++serial;
      edit.disabled=true;
      if(controls)controls.panel.inert=true;
      let clearWaiting;
      const waiting=setTimeout(()=>{
        if(id===serial&&isCurrent())clearWaiting=notify('Waiting for the video frame…');
      },350);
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
              if(id!==serial||!isCurrent())return;
              if(!viewer.paused||viewer.error)throw Error(fail);
              const missing=viewer.seeking||!Number.isFinite(pts);
              seek(position);
              if(missing)throw Error(fail);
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
          const saved={id:inkIds.get(seconds)||crypto.randomUUID(),seconds,blob,width:w,height:h,thumbnail:encode(mini),...(range?{range}:{})};
          display(saved);await image.decode();
          if(id!==serial||!isCurrent())return;
          if(pts!==seconds||!viewer.paused||viewer.seeking)continue;
          clearWaiting?.();frame=saved;picker.toggle(true,drawing);
          return;
        }
        throw Error(fail);
      }catch(_){
        if(id===serial&&isCurrent())notify(loadingFrame?'Video still loading. Try again.':fail);
      }
      finally{clearTimeout(waiting);edit.disabled=false;if(controls)controls.panel.inert=false;}
    }
    return {releaseVoice(){controls?.suspend();picker?.releaseVoice();},dispose(){
      ++serial;forget();abort.abort();controls?.dispose();resize.disconnect();picker?.dispose();edit.remove();
      host.removeAttribute('data-image-edit');
      if(displayUrl)URL.revokeObjectURL(displayUrl);
      if(callback!=null)viewer.cancelVideoFrameCallback(callback);
    }};
  }
  root.OrreryVideoRegion=Object.freeze({mount,prepare,whenReady});
})(window);
