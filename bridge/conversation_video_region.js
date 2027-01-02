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
    if(Number.isFinite(from)&&from>=0&&to===undefined)
      return {heading:'Video · '+time(from),text:'Video at '+seconds(from)+' s.'};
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
  // Moving a finger only previews a range. Seek once on release.
  function timeline(viewer,bar,seek,leave,dismiss,options,notify,edit){
    const el=(tag,name,parent)=>{
      const n=document.createElement(tag);n.className='conversation-video-'+name;
      parent?.append(n);return n;
    };
    const panel=el('div','tools'),row=el('div','position',panel);
    const body=viewer.parentElement;
    body.classList.add('video-note-body');
    const style=el('style','style',panel);
    style.textContent=`
.video-note-body{--accent:var(--amber,#f2b65a);--video-height:max(48px,min(55vh,var(--video-room,55vh)))!important}
@media(max-height:620px){
 .conversation-panel:has(.conversation-preview-content.video-note-body){z-index:7}
 .conversation-preview:has(> .conversation-preview-content.video-note-body){position:fixed!important;inset:0;width:auto;z-index:30}
}
.video-note-body>video,.video-note-body>.conversation-image-region-surface{margin:0 auto!important}
.conversation-video-tools{width:100%;max-width:960px;margin:4px auto;box-sizing:border-box;color:var(--ink);font:12px/1.3 var(--mono,monospace)}
.conversation-video-tools [hidden]{display:none!important}
.conversation-video-tools :is(button,select){touch-action:manipulation;min-width:44px;min-height:44px;cursor:pointer}
.conversation-video-position,.conversation-video-marks{display:flex;align-items:center;gap:5px}
.conversation-video-marks{margin-top:4px}
.conversation-video-tools :is(.conversation-video-play,.conversation-video-from,.conversation-video-to,.conversation-video-speed){
 border:1px solid var(--hair,#7776);border-radius:10px;background:var(--panel-2,var(--panel));color:inherit;padding:0;font:14px system-ui}
.conversation-video-marks button{flex:1;height:50px}
.conversation-video-marks button:not(:disabled){color:var(--accent)}
.conversation-video-marks button:disabled{opacity:.48;cursor:default}
.conversation-video-range{flex:1;min-width:44px;position:relative;height:44px;touch-action:pan-y;cursor:pointer;user-select:none}
.conversation-video-track{position:absolute;inset:19px 0;background:linear-gradient(to right,var(--accent) var(--at),#8886 var(--at));border-radius:3px}
.conversation-video-head{position:absolute;top:14px;left:var(--at);width:16px;height:16px;border-radius:50%;background:var(--accent);transform:translateX(-50%)}
.conversation-video-position .conversation-video-speed{width:47px;font:12px system-ui;appearance:none;text-align:center}
.conversation-video-stamp{white-space:nowrap;font-size:clamp(10px,2.8vw,12px);margin-left:5px}
.conversation-video-strip{height:50px;position:relative;isolation:isolate;border-radius:9px;margin-top:4px;touch-action:none;user-select:none;background:var(--panel-2,#444);cursor:pointer}
.conversation-video-strip{background:repeating-linear-gradient(90deg,#ffffff1f 0 2px,transparent 2px var(--cell,8.333%)),linear-gradient(#536078,#303847)}
.conversation-preview:has(.video-comment textarea:focus) .conversation-ink{display:none}
.conversation-video-strip canvas{position:absolute;inset:0;width:100%;height:100%;border-radius:inherit}
.conversation-video-band{position:absolute;inset-block:0;box-sizing:border-box;border-block:2px solid var(--accent);background:#ffb6321f;box-shadow:0 0 0 100vw #0008;clip-path:inset(0 -100vw)}
.conversation-video-shade{position:absolute;inset:0;overflow:hidden;border-radius:inherit}
.conversation-video-strip button{position:absolute;top:0;height:100%;width:44px;border:none;background:none;padding:0;touch-action:none}
.conversation-video-strip span{display:grid;place-items:center;height:100%;width:20px;border-radius:6px;background:var(--accent);color:#17140f;font:bold 19px system-ui}
.conversation-video-bubble{position:absolute;bottom:100%;z-index:2;padding:6px;background:var(--panel,#222);border:1px solid var(--accent);border-radius:8px;white-space:nowrap;pointer-events:none}
.conversation-video-tools .video-comment.video-comment{position:relative;inset:auto;visibility:visible;box-sizing:border-box;width:100%;max-width:none;max-height:none;
 margin:10px 0 0;padding:9px 10px 7px;border:1px solid var(--hair,#7776);border-radius:17px;background:var(--panel,#15161c);box-shadow:none;overflow:visible;display:flex;flex-direction:column;gap:3px;align-items:stretch;z-index:auto}
.conversation-video-tools .video-comment:focus-within{border-color:var(--accent)}
.video-comment .conversation-video-caption{font:12px/18px var(--mono,monospace);color:var(--ink-dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.conversation-video-tools .video-comment textarea{height:53px!important;min-height:0!important;max-height:none;padding:4px 0;font-size:16px;width:100%;background:transparent;color:inherit;resize:none;box-sizing:border-box}
.video-comment .doc-comment-pop-meta{position:absolute;right:6px;top:0;margin:0}
.video-comment .doc-comment-pop-title{display:none}
.video-comment .conversation-preview-add-video-note{background:transparent;border:none;color:inherit;display:grid;place-items:center}
.video-comment .conversation-preview-add-video-note[aria-pressed=true]{color:var(--accent);background:var(--bg)}
.video-comment .conversation-preview-add-video-note svg{width:20px;height:20px}
.video-comment .doc-comment-pop-bar{margin:0}
.video-comment .doc-comment-pop-bar .is-primary{background:var(--accent);color:var(--bg)}
.video-note-body.compact-video .video-comment{margin-top:4px;padding:4px 8px;gap:0}
.video-note-body.compact-video .video-comment textarea{height:32px!important}
.video-note-body.compact-video .conversation-video-marks button,.video-note-body.compact-video .conversation-video-strip{height:44px}
.video-note-body.compact-video .conversation-video-tools{margin-top:0}
`;
    const {width:originalWidth,marginInline}=viewer.style;
    const native=viewer.controls,originalRate=viewer.playbackRate;
    let expanded=false,a=null,b=null,until=null,raf,drag,timer;
    const round=t=>Math.round(t*10)/10;
    const clamp=(t,l,h)=>Math.min(h,Math.max(l,t));
    const fmt=t=>Math.floor(round(t)/60)+':'+(round(t)%60).toFixed(1).padStart(4,'0');
    function label(n,text){n.title=text;n.setAttribute('aria-label',text);}
    function control(name,text,title,fn,parent){
      const n=el('button',name,parent);n.type='button';n.textContent=text;label(n,title);n.onclick=fn;return n;
    }
    const play=control('play','▶','Play',togglePlayback,row);
    const rail=el('div','range',row);
    rail.tabIndex=0;rail.setAttribute('role','slider');rail.setAttribute('aria-valuemin','0');
    label(rail,'Seek');el('div','track',rail);el('div','head',rail);
    const stamp=el('span','stamp',row);
    const speed=el('select','speed',row);
    label(speed,'Playback speed (view only)');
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
    const marks=el('div','marks',panel),strip=el('div','strip',panel);
    const from=control('from','↦  From here','From here',()=>{
      if(!leave())return;
      a=clamp(round(viewer.currentTime),0,Math.max(0,viewer.duration-.1));render();sample(true);
    },marks);
    const to=control('to','To here  ↤','To here',()=>{
      b=clamp(round(viewer.currentTime),a+.1,viewer.duration);
      stop();viewer.pause();render();sample();
    },marks);
    const film=el('canvas','frames',strip),band=el('div','band',el('div','shade',strip));
    film.height=50;
    const lo=control('start','','Start',null,strip),hi=control('end','','End',null,strip);
    el('span','grip',lo).textContent='‹';el('span','grip',hi).textContent='›';
    const bubble=el('div','bubble',strip);bubble.hidden=true;
    const caption=el('div','caption');
    panel.append(bar);
    function dock(box,actions){
      box.classList.add('video-comment');box.prepend(caption);
      box.addEventListener('click',e=>{
        if(a!==null&&b===null&&e.target.closest('button')){
          e.stopPropagation();notify('Choose To here first.');
        }
      },{capture:true,...options});
      actions.insertBefore(edit,actions.querySelector('.doc-comment-spacer,.conversation-comment-spacer'));
      panel.insertBefore(box,bar);resize.observe(box);layout();
    }
    function layout(){
      if(!body.isConnected)return;
      const r=body.getBoundingClientRect(),vv=root.visualViewport;
      const height=Math.min(r.bottom,vv?vv.height+vv.offsetTop:r.bottom)-r.top;
      body.classList.toggle('compact-video',height<510);
      body.style.setProperty('--video-room',Math.max(48,height-panel.offsetHeight+bar.offsetHeight-14)+'px');
      grips();
    }
    let pendingLayout;
    const resize=new ResizeObserver(()=>{cancelAnimationFrame(pendingLayout);pendingLayout=requestAnimationFrame(layout);});resize.observe(body);resize.observe(panel);
    root.visualViewport?.addEventListener('resize',layout,options);
    root.visualViewport?.addEventListener('scroll',layout,options);
    const seen=new Set();
    let cells;
    function sample(start=false){
      // Only frames already decoded for the viewer. Never seek for thumbnails.
      if(start!==true&&(b===null||!viewer.paused)||viewer.seeking||viewer.readyState<2||!viewer.duration)return;
      if(!cells){
        cells=clamp(Math.round(panel.clientWidth/72),4,12);
        film.width=cells*80;strip.style.setProperty('--cell',100/cells+'%');
      }
      const i=Math.min(cells-1,Math.floor(cells*viewer.currentTime/viewer.duration));
      if(seen.has(i))return;seen.add(i);
      try{film.getContext('2d').drawImage(viewer,80*i,0,80,50);}catch{}
    }
    for(const event of ['loadeddata','pause','seeked'])viewer.addEventListener(event,sample,options);
    function stop(){until=null;cancelAnimationFrame(raf);}
    function suspend(){if(until!==null){stop();viewer.pause();}}
    function tick(){
      if(until===null||viewer.paused)return;
      if(!viewer.seeking&&viewer.currentTime>=until){viewer.pause();stop();return;}
      raf=requestAnimationFrame(tick);
    }
    function togglePlayback(){
      if(panel.inert||!leave())return;
      if(!viewer.paused){viewer.pause();return;}
      if(b!==null){seek(a);until=b;}
      viewer.play().catch(()=>{stop();viewer.controls=true;});
    }
    viewer.addEventListener('click',()=>{if(!viewer.controls)togglePlayback();},options);
    function playback(){play.textContent=viewer.paused?'▶':'Ⅱ';label(play,viewer.paused?'Play':'Pause');}
    viewer.addEventListener('play',()=>{playback();cancelAnimationFrame(raf);tick();},options);
    viewer.addEventListener('pause',()=>{playback();stop();},options);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)suspend();},options);
    root.addEventListener('pagehide',suspend,options);
    function position(t=viewer.currentTime){
      if(panel.hidden)return;
      const d=viewer.duration;
      rail.style.setProperty('--at',100*t/d+'%');rail.setAttribute('aria-valuenow',String(t));
      stamp.textContent=fmt(t)+' / '+fmt(d).slice(0,-2);
      caption.textContent='Video · '+(a===null?fmt(t):b===null?fmt(a)+' – …':fmt(a)+' – '+fmt(b)+' · '+seconds(round(b-a))+'s');
      to.disabled=a===null||t<=a;
    }
    function grips(){
      if(b===null)return;
      const w=strip.clientWidth,l=a/viewer.duration*w,r=b/viewer.duration*w;
      band.style.left=l+'px';band.style.width=r-l+'px';
      // Keep two independent 44px targets even for a tenth of a second.
      const x=clamp(Math.min(l-20,(l+r)/2-44),0,w-88),y=clamp(r-24,x+44,w-44);
      lo.style.left=x+'px';hi.style.left=y+'px';
      const start=clamp(l-20,x,x+24);
      lo.firstChild.style.transform='translateX('+(start-x)+'px)';
      hi.firstChild.style.transform='translateX('+(clamp(r,y,y+24)-y)+'px)';
      label(lo,'Start '+seconds(a)+'s');label(hi,'End (exclusive) '+seconds(b)+'s');
    }
    function render(){
      const d=viewer.duration;
      panel.hidden=!(Number.isFinite(d)&&d>0);viewer.controls=panel.hidden||expanded;
      rail.setAttribute('aria-valuemax',String(d));
      marks.hidden=b!==null;strip.hidden=!marks.hidden;
      from.textContent=a===null?'↦  From here':fmt(a);
      position();grips();
    }
    function restore(range){
      a=range?.[1]!=null?range[0]:null;b=range?.[1]??null;stop();render();
    }
    function go(t){
      viewer.pause();stop();
      if(b!==null&&(t<a||t>b)||b===null&&a!==null&&t<a)restore(null);
      seek(t);position(t);
    }
    function adjust(left,t){
      if(left)a=clamp(round(t),0,round(b-.1));
      else b=clamp(round(t),round(a+.1),viewer.duration);
      grips();position(left?a:b);
    }
    for(const n of [lo,hi,rail])n.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
      e.preventDefault();e.stopPropagation();
      if(!dismiss())return;
      const dt=e.key==='ArrowLeft'?-.1:.1;
      if(n===rail)go(clamp(viewer.currentTime+dt,0,viewer.duration));
      else{adjust(n===lo,(n===lo?a:b)+dt);go(n===lo?a:b);}
    };
    function hint(){
      bubble.hidden=false;bubble.textContent=fmt(drag.left?a:b)+(drag.fine?' · 0.1s':'');
      bubble.style.left=clamp(drag.x-drag.rect.left-44,0,strip.clientWidth-bubble.offsetWidth)+'px';
    }
    function cancel(){
      if(!drag)return;
      clearTimeout(timer);bubble.hidden=true;
      a=drag.a;b=drag.b;drag=null;render();
    }
    for(const n of [rail,strip]){
      n.onpointerdown=e=>{
        if(!e.isPrimary||e.button!==0)return cancel();
        if(!dismiss())return;
        const handle=e.target.closest('button');
        drag={a,b,id:e.pointerId,rect:n.getBoundingClientRect(),x:e.clientX,handle,left:handle===lo};
        n.setPointerCapture(e.pointerId);viewer.pause();stop();
        if(handle){hint();timer=setTimeout(()=>{drag.fine=true;hint();},350);}
      };
      n.onpointermove=e=>{
        if(!drag||drag.id!==e.pointerId)return;
        const dx=e.clientX-drag.x;
        if(Math.abs(dx)<3&&!drag.moved)return;
        drag.moved=true;clearTimeout(timer);
        if(drag.handle){
          adjust(drag.left,(drag.left?drag.a:drag.b)+dx*(drag.fine?1/120:viewer.duration/drag.rect.width));
          hint();
        }else position(clamp((e.clientX-drag.rect.left)/drag.rect.width,0,1)*viewer.duration);
      };
      n.onpointerup=e=>{
        if(!drag||drag.id!==e.pointerId)return;
        n.onpointermove(e);
        const {rect,left,handle}=drag;
        drag=null;clearTimeout(timer);bubble.hidden=true;
        go(handle?(left?a:b):clamp((e.clientX-rect.left)/rect.width,0,1)*viewer.duration);
      };
      n.onpointercancel=n.onlostpointercapture=cancel;
    }
    viewer.addEventListener('timeupdate',()=>{if(!drag)position();if(a!==null&&b===null&&!viewer.paused)sample(true);},options);
    viewer.addEventListener('durationchange',render,options);
    render();sample();
    return {panel,restore,dock,range:()=>b===null?null:[a,b],stop,suspend,
      note(){
        viewer.pause();
        if(a!==null&&b===null){notify('Choose To here first.');return null;}
        return b===null?[viewer.currentTime]:[a,b];
      },
      dispose(){
        suspend();resize.disconnect();cancelAnimationFrame(pendingLayout);clearTimeout(timer);panel.remove();
        body.classList.remove('video-note-body','compact-video');body.style.removeProperty('--video-room');
        Object.assign(viewer.style,{width:originalWidth,marginInline});
        viewer.controls=native;viewer.playbackRate=originalRate;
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
      if(!picker?.isActive())return picker?.dismiss?.()!==false;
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
      // The right grip is exclusive. Mark the last instant inside the range.
      const range=controls.range();
      seek(range&&t===range[1]?Math.max(range[0],t-.001):t);
      capture(drawing);
    }
    const inkIds=new Map();
    let showingPins=false;
    const spacing=44;
    function layoutPins(){
      const width=bar.clientWidth,lanes=[];
      for(const pin of bar.children){
        const x=Math.max(22,Math.min(width-22,width*Number(pin.dataset.at)));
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
        pin.dataset.at=fraction;pin.type='button';pin.className='conversation-pdf-region-tag';
        pin.title='Open video note '+(index+1)+' · '+(end?interval([t,end]):time(t));
        pin.textContent=String(index+1);pin.setAttribute('aria-label',pin.title);
        pin.style.cssText='position:absolute;transform:translateX(-50%);cursor:pointer;min-width:22px;height:22px;'+
          'border:0;border-radius:11px 11px 11px 2px;background:var(--amber);color:var(--bg);font:600 12px var(--mono);'+
          'left:clamp(22px,'+fraction*100+'%,100% - 22px)';
        Object.assign(pin.style,{width:'44px',height:'44px',padding:'0',border:'8px solid transparent',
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
        video:{target,version,displayWidth,pins,show,showRange,describeRange,
          note:()=>{const range=controls?.note();return range&&{range,...describeRange(range)};},frame:()=>frame,matches:f=>f&&f.seconds===frame?.seconds,
          describe:box=>summary(frame,box,frame.width||image.naturalWidth,frame.height||image.naturalHeight)},
        onToggle(active){
          viewer.style.display=active?'none':'';
          edit.setAttribute('aria-pressed',String(active));
          host.toggleAttribute('data-image-edit',active);
        }});
      if(picker?.selectRange){
        controls=timeline(viewer,bar,move,leave,()=>picker.dismiss?.()!==false,options,notify,edit);
        picker.dockVideo?.(controls);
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
    async function capture(drawing=false){
      if(controls&&picker.dismiss?.()===false)return;
      const range=controls?.range();
      controls?.stop();
      const alreadyPaused=viewer.paused;
      const loadingFrame=viewer.readyState<2;
      if(range&&(viewer.currentTime<range[0]||viewer.currentTime>=range[1])){
        seek(range[0]);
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
