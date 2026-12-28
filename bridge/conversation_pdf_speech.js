/* Reading a PDF aloud: the player of its sentences, and what makes them. The bar with
   the keys is in conversation_preview.js, the yellow marker in conversation_pdf_region.js. */
(function(root){
  'use strict';
  const PATH='/telemetry/conversation/markdown-note',SPEEDS=Object.freeze([0.5,0.75,1,1.25,1.5,1.75,2,2.5,3,4]);
  // One channel of 16 bits behind the plain header of 44 bytes, or an error.
  function wavOf(wav){
    const view=new DataView(wav),size=wav.byteLength-44,rate=view.getUint32(24,true);
    if(size<2||size%2||view.getUint32(8)!==0x57415645||view.getUint16(22,true)!==1||view.getUint16(34,true)!==16||
       view.getUint32(36)!==0x64617461||view.getUint32(40,true)!==size||rate<8000)throw Error('speech_failed');
    return {rate,size};
  }
  /* The document's audio timeline. A "run" is consecutive sentences made from one
     starting place; `play` appends to the newest run and resolves once less than
     `ahead` seconds of listening are made at the current speed, so synthesis goes
     on ahead of playback. Changing the source costs about a quarter of a second,
     so sentences already made are joined into one sound of `joined` seconds of
     listening, with a table of where each begins. */
  function makePlayer({rate=1,ahead=60,joined=10,limit=32*1024*1024}={}){
    const urls=root.URL,audio=new root.Audio(),runs=[],listeners=new Set();
    // `block` is the joined sound in the element and `k` the sentence of it being
    // played. `heard` follows only once the sound moves (`from` is where it began).
    let run=null,made=null,block=null,k=0,from=null,heard=null,paused=false,waiting=true,skip=0,bytes=0,
      stopped=false,gate=null,speed=rate;
    audio.preservesPitch=true;audio.webkitPreservesPitch=true;
    const changed=()=>{for(const listener of listeners)listener();};
    const total=(clips,end=clips.length)=>clips.slice(0,end).reduce((sum,clip)=>sum+clip.duration,0);
    const clip=()=>(waiting?run?.clips.at(-1):block?.clips[k])??null;
    const position=()=>run?run.clips.indexOf(clip()):-1;
    const time=()=>!clip()?0:waiting?clip().duration:
      Math.min(clip().duration,Math.max(0,(audio.currentTime||0)-block.starts[k]));
    const left=()=>!run||waiting?0:total(run.clips)-total(run.clips,position())-time();
    // Where the element is, told by the table. True when that moved on.
    function sync(){
      const before=heard;
      if(!waiting&&block){
        const now=audio.currentTime||0;
        k=Math.max(0,block.starts.findLastIndex(at=>at<=now+0.005));
        if(from!==null&&now>from+0.001)from=null;
      }
      if(clip()&&(waiting||paused||from===null))heard=clip();
      return heard!==before;
    }
    function release(value){const done=gate;gate=null;done?.(value);}
    // Faster listening needs more audio ahead, but what is still to be heard is
    // never evicted, so it stays well inside the kept bytes.
    function check(){
      if(!gate||run!==made)return;
      sync();
      if(left()-skip<ahead*speed&&(left()-skip)*2*made.clips.at(-1).rate<limit*0.75)release(true);
    }
    function start(){
      if(paused||waiting||stopped)return;
      const sound=block;
      Promise.resolve(audio.play()).catch(error=>{
        // A newer sound replacing this one also rejects; only a refusal pauses.
        if(!stopped&&block===sound&&error?.name==='NotAllowedError'){paused=true;changed();}
      });
    }
    function free(){if(block)urls.revokeObjectURL(block.url);block=null;}
    // Join what is made from sentence `at`; nothing is waited for.
    function load(at,offset=0){
      const clips=[],starts=[];let length=0;
      // The two languages may sound at different rates, which one sound cannot hold.
      for(let i=at;i<run.clips.length&&(!clips.length||length-offset<joined*speed&&run.clips[i].rate===clips[0].rate);i++){
        clips.push(run.clips[i]);starts.push(length);length+=run.clips[i].duration;
      }
      const size=clips.reduce((sum,sound)=>sum+sound.size,0);
      const url=urls.createObjectURL(new root.Blob([wavHeader(size,clips[0].rate),...clips.map(sound=>sound.data)],{type:'audio/wav'}));
      const old=block;
      block={clips,starts,url,size};k=0;waiting=false;skip=0;from=offset;
      audio.src=url;audio.defaultPlaybackRate=audio.playbackRate=speed;
      if(offset>0)audio.currentTime=offset;
      if(old)urls.revokeObjectURL(old.url);
      trim();sync();start();changed();check();
    }
    // Past the last sentence made so far: stop there, or wait for the next one.
    function atEnd(rest=0){
      audio.pause();waiting=true;
      skip=run.complete?0:rest;if(run.complete)paused=true;
      sync();changed();check();
    }
    audio.addEventListener('ended',()=>{
      if(stopped||waiting||!run)return;
      const next=run.clips.indexOf(block.clips.at(-1))+1;
      if(next<run.clips.length)load(next);else atEnd();
    });
    audio.addEventListener('timeupdate',()=>{if(!stopped){sync();changed();check();}});
    // `timeupdate` comes too seldom for the marker at high speeds.
    const ticking=root.setInterval(()=>{if(!paused&&!waiting&&sync()){changed();check();}},50);
    // Unlock the element inside the click that asked for reading.
    const silence=urls.createObjectURL(new root.Blob([wavHeader(2,24000),new Uint8Array(2)],{type:'audio/wav'}));
    audio.src=silence;Promise.resolve(audio.play()).catch(()=>{});
    function drop(owner,at){const [gone]=owner.clips.splice(at,1);bytes-=gone.size;}
    // The sentences kept and the joined sound being played stay within `limit`.
    function trim(){
      const over=()=>bytes+(block?.size??0)>limit;
      // Other places first (the oldest), then what is furthest behind.
      for(const other of [...runs]){
        if(!over())return;
        if(other===run||other===made)continue;
        while(over()&&other.clips.length)drop(other,0);
        if(!other.clips.length)runs.splice(runs.indexOf(other),1);
      }
      while(over()&&run&&position()>0)drop(run,0);
    }
    function newRun({fresh=false,hold=false}={}){
      release(false);audio.pause();
      if(fresh){free();runs.length=0;bytes=0;heard=null;}
      run=made={clips:[],complete:false};runs.push(run);waiting=true;skip=0;paused=hold;
      changed();
    }
    function play(wav,isCurrent,place){
      if(stopped||gate||!isCurrent())return Promise.resolve(false);
      const {rate,size}=wavOf(wav);
      if(!made)newRun();
      const target=made,sound={...place,data:new root.Blob([new Uint8Array(wav,44)]),rate,size,duration:size/2/rate};
      const resume=target===run&&waiting;
      target.clips.push(sound);bytes+=sound.size;
      if(resume){
        // A skip past the end goes on into the sentences made after it.
        if(skip>=sound.duration){skip-=sound.duration;sync();}
        else load(target.clips.length-1,skip);
      }
      trim();changed();
      return new Promise(resolve=>{gate=resolve;check();});
    }
    // Skips count the audio's own seconds, whatever the speed. False: before the start.
    function seekBy(seconds){
      if(!run?.clips.length)return true;
      sync();
      const now=total(run.clips,position())+time();
      let target=now+seconds+skip;
      if(target<0){if(seconds<0&&now<1)return false;target=0;}
      if(target>=total(run.clips)){atEnd(target-total(run.clips));return true;}
      let at=0;
      while(target>=run.clips[at].duration)target-=run.clips[at++].duration;
      load(at,target);return true;
    }
    function step(direction){
      if(!run?.clips.length)return true;
      sync();
      const at=position()+direction;
      if(at<0)return false;
      if(at<run.clips.length)load(at);else atEnd();
      return true;
    }
    const count=spans=>spans.reduce((sum,[a,b])=>sum+b-a,0);
    // Play what is already made at a place. False when it has to be made.
    function jump(page,offset){
      for(const other of [run,...runs]){
        const at=other?.clips.findIndex(c=>c.page===page&&c.spans?.some(([a,b])=>a<=offset&&offset<b))??-1;
        if(at<0)continue;
        const sound=other.clips[at];
        const n=sound.spans.findIndex(([a,b])=>a<=offset&&offset<b);
        // Moving within the run being made leaves its making alone.
        if(other!==made)release(false);
        run=other;paused=false;
        load(at,sound.duration*(count(sound.spans.slice(0,n))+offset-sound.spans[n][0])/count(sound.spans));
        return true;
      }
      return false;
    }
    function setPaused(value){
      if(stopped)return;
      if(!value&&paused&&run?.complete&&waiting&&run.clips.length){paused=false;load(0);return;}
      sync();paused=Boolean(value);
      if(paused){audio.pause();sync();}else start();
      changed();
    }
    function setRate(value){
      if(!SPEEDS.includes(value))return;
      speed=value;audio.defaultPlaybackRate=audio.playbackRate=value;changed();check();
    }
    function complete(){
      if(!made)return;
      made.complete=true;
      if(made===run&&waiting){
        skip=0;paused=true;
        // Nothing to read from that place: no sentence is being heard any more.
        if(!run.clips.length)heard=null;
      }
      changed();
    }
    function stop(){
      if(stopped)return;
      stopped=true;release(false);root.clearInterval(ticking);audio.pause();audio.removeAttribute('src');
      free();urls.revokeObjectURL(silence);runs.length=0;run=made=heard=null;bytes=0;waiting=true;listeners.clear();
    }
    function seekPage(page,fraction){
      const at=run?.clips.findIndex(c=>c.page===page&&c.part&&fraction>=c.part.begin&&
        (fraction<c.part.end||fraction===1&&c.part.end===1));
      if(!(at>=0))return false;
      load(at);return true;
    }
    return Object.freeze({play,stop,release:()=>release(false),newRun,complete,seekBy,seekPage,step,jump,setPaused,setRate,
      listen:listener=>{listeners.add(listener);},
      // Make from here on: the run being heard now.
      resume(){release(false);made=run;},
      state(){
        sync();
        return {clip:clip(),heard,time:time(),paused,waiting,rate:speed,ended:Boolean(run?.complete&&waiting),
          made:run===made,complete:Boolean(run?.complete),remaining:left(),
          first:run?.clips[0]??null,last:run?.clips.at(-1)??null,
          buffered:runs.flatMap(other=>other.clips.map(({page,spans})=>({page,spans})))};
      },
    });
  }
  function wavHeader(bytes,rate){
    const wav=new DataView(new ArrayBuffer(44));
    [[0,0x52494646],[8,0x57415645],[12,0x666d7420],[36,0x64617461]].forEach(([at,tag])=>wav.setUint32(at,tag));
    [[4,36+bytes],[16,16],[24,rate],[28,2*rate],[40,bytes]].forEach(([at,n])=>wav.setUint32(at,n,true));
    [[20,1],[22,1],[32,2],[34,16]].forEach(([at,n])=>wav.setUint16(at,n,true));
    return wav.buffer;
  }

  // A version identifies the exact edition. Never persist a path, passage or generated sound.
  const BOOKS='orrery.reading.places.v1',VOICE='orrery.reading.voice';
  function bookmark(){
    let id,last;
    const load=()=>JSON.parse(root.localStorage.getItem(BOOKS)||'[]');
    return {
      // Until the first sentence sounds, a voice change still needs the saved position.
      get ready(){return !!id&&last!==undefined;},
      async open(version){
        if(!version)return null;
        try{
          const hash=await root.crypto.subtle.digest('SHA-256',new TextEncoder().encode(version));
          id=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
          const point=load().find(v=>v.id===id);
          if(Number.isSafeInteger(point?.page)&&point.page>0&&Number.isSafeInteger(point.at)&&point.at>=0)
            return {page:point.page,at:point.at};
        }catch{}
        return null;
      },
      update({heard,ended}){
        const place=ended?null:heard;
        if(!id||last===place||!ended&&!place)return;
        last=place;
        try{
          const rows=load().filter(v=>v.id!==id);
          if(place)rows.unshift({id,page:place.page,at:place.from});
          root.localStorage.setItem(BOOKS,JSON.stringify(rows.slice(0,40)));
        }catch{}
      }
    };
  }
  function voiceChoice(){
    try{const name=root.localStorage.getItem(VOICE);if(name&&/^[a-z]{2,32}$/i.test(name))return name;}catch{}
    return '';
  }
  function controls(bar,{mobile=false,restart,change,voiceMenu}){
    const element=(tag,cls)=>{const el=document.createElement(tag);el.className=cls;return el;};
    const key=(name,action)=>{
      const el=element('button',mobile?'icon-button':'oc-btn oc-btn--standard oc-btn--m');
      el.type='button';el.title=name;el.setAttribute('aria-label',name);el.onclick=action;return el;
    };
    const first=key('Start over',restart),voice=key('Reading voice',null);
    first.innerHTML='<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 8a7 7 0 1 1 1 6M3 3v5h5"/></svg>';
    first.classList.add('reading-first');voice.classList.add('reading-voice');
    const menu=element('div','reading-menu'),faces=element('div','reading-faces'),languages=element('div','reading-languages');
    const portrait=name=>mobile?'/portraits/'+name+'.png':root.bundledPortraitUrl?.(name)||'/telemetry/portrait?v=4&style=pixel&name='+name;
    let chosen='',shown,available,loading,language,face;
    menu.popover='auto';voice.popoverTargetElement=menu;
    const standard=key('Default',()=>select(''));standard.textContent='Default';
    menu.append(standard,languages,faces);
    const wave='<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M2 8v4m4-7v10m4-13v16m4-13v10m4-7v4"/></svg>';
    // Already loaded phone clients may still supply their own arrangement.
    const refresh=voiceMenu?.({menu,standard,faces,voice})||arrange();
    function arrange(){
      const head=element('div','reading-current'),recent=element('div','reading-recent');
      const close=key('Close',()=>menu.hidePopover());
      close.innerHTML='<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="m3.5 3.5 9 9m0-9-9 9"/></svg>';
      menu.classList.add('reading-voices');
      standard.className='';standard.innerHTML=wave+'Default';
      recent.append(standard);menu.prepend(head,recent);
      const storage='orrery.reading.recent';
      let names=[],buttons,painted;
      try{names=(root.localStorage.getItem(storage)||'').split(',').filter(Boolean).slice(0,3);}catch{}
      return (selected,name)=>{
        head.replaceChildren(voice.firstElementChild?.cloneNode(true)||'',name||'Default',close);
        if(!available||painted===selected)return;
        buttons??=[...faces.children];
        const valid=n=>buttons.some(b=>b.dataset.name===n);
        const next=[...new Set([selected,...names].filter(valid))].slice(0,3);
        if(names.join(',')!==next.join(',')){
          names=next;
          try{root.localStorage.setItem(storage,names.join(','));}catch{}
        }
        painted=selected;faces.replaceChildren(...buttons);
        for(const n of names){
          const item=buttons.find(b=>b.dataset.name===n);
          if(item)recent.append(item);
        }
      };
    }
    function select(name){
      menu.hidePopover();
      if(chosen===name)return;
      try{root.localStorage.setItem(VOICE,name);}catch{}
      chosen=name;paint();change(name);
    }
    function paint(){
      const name=available&&language&&!available[language].includes(chosen)?'':chosen;
      if(shown!==name){
        shown=name;face=null;
        voice.title='Reading voice · '+(name||'Default');voice.setAttribute('aria-label',voice.title);
        voice.textContent=name;
        if(!name)voice.innerHTML=wave;
        if(name){
          const img=face=new Image(24,24);img.alt='';img.src=portrait(name);
          img.onerror=()=>{if(img.isConnected)voice.textContent=name[0];};
          voice.replaceChildren(img);
        }
      }
      for(const item of menu.querySelectorAll('button[data-name]'))item.setAttribute('aria-pressed',String(item.dataset.name===chosen));
      standard.setAttribute('aria-pressed',String(!chosen));
      refresh?.(chosen,name);
      if(available){
        const [ja,en]=[available.ja,available.en].map(names=>names.includes(chosen)?chosen:'Default');
        languages.textContent=ja===en?'':'JA '+ja+'  /  EN '+en;
        languages.style.display=ja===en?'none':'';
      }
    }
    function load(){
      if(loading||available)return;
      languages.textContent='…';
      loading=Promise.all([ask('voices',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}).then(r=>r.json()),
        root.OrreryVoiceFaces||import('/view/voice/faces.js')]).then(([info])=>{
        const names=[...new Set([...info.ja,...info.en])].filter(n=>/^[a-z]{2,32}$/i.test(n)).sort();
        root.OrreryVoiceFaces(faces,names,portrait,select);
        available=info;paint();
      }).catch(()=>{languages.textContent='Voices unavailable.';}).finally(()=>{loading=null;});
    }
    menu.ontoggle=()=>{
      if(menu.matches(':popover-open')){faces.scrollTop=0;load();}
      if(mobile)root.OrreryMobileBack?.sync();
    };
    bar.append(menu);
    return {first,voice,menu,get scientist(){return shown;},get portrait(){return face;},open(){
      chosen=voiceChoice();language=null;paint();if(chosen)load();return chosen;
    },update(clip){
      if(clip?.language&&clip.language!==language){language=clip.language;paint();}
    },close(){if(menu.matches(':popover-open'))menu.hidePopover();}};
  }
  async function ask(path,options){
    const answer=await root.fetch('/voice/pdf/'+path,{cache:'no-store',...options});
    if(answer.ok)return answer;
    if(path.startsWith('watch'))throw Error('unwatched');
    const code=(await answer.json().catch(()=>null))?.error;
    if([502,503,504].includes(answer.status)&&(!code||code==='voice_unavailable'||code==='unavailable'))throw Error('offline');
    throw Error(code||'speech_failed');
  }
  const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  // While a voice conversation goes on nothing is made; the player is paused by then.
  async function say(text,signal,voice){
    for(;;){
      try{return await (await ask('say',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,voice}),signal})).arrayBuffer();}
      catch(error){if(error.message!=='voice_in_use')throw error;}
      await pause(1000);signal.throwIfAborted();
    }
  }
  // Why reading has to pause, or null. Given where the sound goes, or '', the answer comes when there is news, or after a while.
  const watch=async(now,signal)=>(await ask('watch'+(now===undefined?'':'?now='+encodeURIComponent(now)),{signal})).json();
  const offline=error=>error.message==='offline'||error instanceof TypeError&&/fetch|network|load failed|terminated/i.test(error.message)||
    ['peer_relay_unavailable','dashboard_unavailable','history_slow'].includes(error.code)||
    [502,503,504].includes(error.status)&&(!error.code||error.code==='unavailable'||error.code==='preview_unavailable');
  async function retry(request,signal,onWait){
    let waiting=false;
    try{
      for(;;){
        signal.throwIfAborted();
        try{return await request();}
        catch(error){
          if(signal.aborted||!offline(error))throw error;
          if(!waiting){waiting=true;onWait?.(true);}
          await pause(1000);
        }
      }
    }finally{if(waiting)onWait?.(false);}
  }
  function rows(pieces){
    const result=[];
    for(const piece of [...pieces].sort((a,b)=>a.mid-b.mid||a.l-b.l)){
      const row=result.at(-1),first=row?.[0];
      if(first&&Math.min(first.b,piece.b)-Math.max(first.t,piece.t)>=0.6*Math.min(first.h,piece.h))row.push(piece);
      else result.push([piece]);
    }
    return result.map(row=>row.sort((a,b)=>a.l-b.l));
  }
  // Match pdf-page-reader.swift in the viewer's 0..10000 coordinates.
  // Prefer a central gutter crossed by the fewest pieces, then require
  // substantial body text on both sides. A short heading alone is not a column.
  const crosses=(p,x)=>p.l<x-8&&p.r>x+8;
  function columnSplit(pieces,insideHeading=false){
    let split=5000,best=Infinity;
    for(let x=3800;x<=6200;x+=16){
      let n=0;
      // A full-width abstract can be much longer than the columns below it.
      for(const p of pieces)if((insideHeading||p.r-p.l<5000)&&crosses(p,x))n++;
      if(n<best||n===best&&Math.abs(x-5000)<Math.abs(split-5000)){split=x;best=n;}
    }
    const left=[],right=[];
    let wide=0;
    for(const p of pieces)if(p.r-p.l>=2000){
      if(crosses(p,split))wide++;
      else (p.cx<split?left:right).push(p);
    }
    if(Math.min(left.length,right.length)<2)return null;
    // Even staggered columns with no shared baselines can overlap vertically.
    const a=bounds(left),b=bounds(right);
    if(a.t>=b.b||b.t>=a.b)return null;
    if(!wide||Math.min(left.length,right.length)>=3&&wide*2<=left.length+right.length)return split;
    // Where full-width text dominates, require actual space between columns.
    // Inline equations often split a single line into adjacent runs.
    const paired=rows(pieces).filter(row=>{
      if(row.some(p=>crosses(p,split)))return false;
      const i=row.findIndex(p=>p.cx>=split);
      return i>0&&row[i].l-row[i-1].r>=120&&split-row[0].l>=2000&&row.at(-1).r-split>=2000;
    });
    return paired.length>=3?split:null;
  }
  // Smaller labels next to a caption belong to its figure/table. The user
  // can still choose to read that group by starting on one of those labels.
  function markLabels(pieces){
    const titles=pieces.filter(p=>p.caption);
    if(!titles.length)return;
    const split=columnSplit(pieces),sizes=new Map();
    for(const p of pieces)if(p.ink>=15)sizes.set(p.h,(sizes.get(p.h)||0)+p.ink);
    const usual=[...sizes.keys()].sort((a,b)=>sizes.get(b)-sizes.get(a)||b-a)[0];
    for(const title of titles){
      const body=Math.min(usual??title.h,title.h),table=/^(表|Table)/.test(title.caption);
      const near=pieces.filter(p=>!split||crosses(title,split)||(p.cx<split)===(title.cx<split));
      function walk(below){
        const ordered=below?near.filter(p=>p.mid>title.b).sort((a,b)=>a.t-b.t):
          near.filter(p=>p.mid<title.t).sort((a,b)=>b.b-a.b);
        const inside=[],letters=[];
        let edge=below?title.b:title.t;
        for(const p of ordered){
          const large=p.h>=body*0.95;
          if(p.caption||p.ink>18||/[.!?\u3002\uff01\uff1f]$/u.test(p.chars.join(''))||large&&p.ink>=3)break;
          if(!large&&near.some(q=>q.ink>=3&&q.h>=body*0.95&&q.t<p.mid&&q.b>p.mid))break;
          if((below?p.t-edge:edge-p.b)>body*2)break;
          edge=below?Math.max(edge,p.b):Math.min(edge,p.t);
          if(large)letters.push(p);
          else{inside.push(...letters,p);letters.length=0;}
        }
        return inside;
      }
      let inside=table?walk(true):[];
      if(!inside.length)inside=walk(false);
      for(const p of inside)p.label=title.index;
    }
  }
  function bounds(row){
    const t=Math.min(...row.map(p=>p.t)),b=Math.max(...row.map(p=>p.b));
    return {t,b,h:b-t};
  }
  // Require repeated body lines in three distinct lanes. Cut the more
  // continuous gutter first so a two-column figure doesn't break the third.
  function threeColumns(pieces){
    const body=pieces.filter(p=>p.ink>=12&&p.r-p.l>=1500&&p.r-p.l<=3200);
    if(body.length<15)return null;
    const cuts=[3500,6500].map(center=>{
      let best=0,cut;
      for(let x=center-500;x<=center+500;x+=25){
        let left=0,right=0;
        for(const p of body){
          // Half of the 120-unit gap required between two columns.
          if(x-p.r>=60&&x-p.r<=250)left++;
          if(p.l-x>=60&&p.l-x<=250)right++;
        }
        const score=Math.min(left,right)>=2&&left+right-Math.abs(x-center)/1000;
        if(score>best){best=score;cut=x;}
      }
      return cut;
    });
    const [a,b]=cuts;
    if(!a||!b)return null;
    const lanes=[body.filter(p=>p.r<a),body.filter(p=>p.l>a&&p.r<b),body.filter(p=>p.l>b)];
    if(lanes.some(lane=>lane.length<5))return null;
    const ranges=lanes.map(bounds);
    if(Math.max(...ranges.map(r=>r.t))>=Math.min(...ranges.map(r=>r.b)))return null;
    // Widely spaced rows aligned across all three lanes are usually a table.
    const lines=rows(lanes.flat());
    const cells=lines.filter(([l,m,r])=>l.r<a&&m?.l>a&&m.r<b&&r?.l>b).map(bounds);
    if(cells.length>=lines.length*0.8&&
       cells.filter((row,i)=>i&&row.t-cells[i-1].b>row.h/2).length>cells.length/2)return null;
    const count=x=>pieces.filter(p=>crosses(p,x)).length;
    return count(a)<=count(b)?cuts:cuts.reverse();
  }
  function blocksOf(pieces,insideHeading=false,inner=null){
    if(!insideHeading&&!inner)markLabels(pieces);
    const body=pieces.filter(p=>p.label===undefined),cuts=!insideHeading&&!inner&&threeColumns(body);
    const split=inner||cuts?.[0]||columnSplit(body,insideHeading),lines=rows(pieces);
    if(!split)return [lines];
    const blocks=[];
    let left=[],right=[],wide=[];
    function flush(){
      // A sidebar beside the abstract may end at a different gutter.
      if(!insideHeading&&!inner&&wide.length>=3)blocks.push(...blocksOf(wide.flat(),true));
      else if(wide.length)blocks.push(wide);
      if(left.length)blocks.push(...(cuts?.[1]<split?blocksOf(left,false,cuts[1]):[rows(left)]));
      if(right.length)blocks.push(...(cuts?.[1]>split?blocksOf(right,false,cuts[1]):[rows(right)]));
      left=[];right=[];wide=[];
    }
    for(const row of lines){
      if(row.some(p=>crosses(p,split))){
        if(left.length||right.length)flush();
        wide.push(row);
        continue;
      }
      if(wide.length&&!left.length&&!right.length&&row.every(p=>p.r<=split)){
        const last=bounds(wide.at(-1)),now=bounds(row);
        if(now.t-last.b<=last.h*1.1&&Math.abs(now.h-last.h)<=last.h*0.2){
          wide.push(row);flush();continue;
        }
      }
      for(const p of row)(p.cx<split?left:right).push(p);
    }
    flush();
    return blocks;
  }
  // Fonts can put a radical or ligature in its own run inside a word.
  // Keep real spaces, number labels and the gaps between words.
  function inlineGap(left,right){
    const h=Math.min(left.h,right.h);
    if(Math.abs(right.l-left.r)>h*0.1||Math.abs(right.mid-left.mid)>h*0.2)return ' ';
    const pair=left.chars.at(-1)+right.chars[0];
    return /^(?:[\u2e80-\u9fff\uf900-\ufaff]{2}|\p{Script=Latin}{2})$/u.test(pair)?'':' ';
  }
  // Give speech, hit testing and the time bar one coordinate system, even
  // when the PDF paints the right column first. Keep note selection unchanged.
  function indexPage(lines){
    if(lines.length>2000||lines.some(line=>line.turn))return null;
    // A missing rotated label should not silence the horizontal body. Avoid
    // speaking a lone unfinished fragment of a mixed-orientation sentence.
    if(lines.incomplete&&lines.length===1&&!/[.!?\u3002\uff01\uff1f]/u.test(lines[0].chars.join('')))return null;
    const pieces=lines.map(({chars,start,box:[l,t,r,b]},index)=>({
      index,chars,start,l,t,r,b,h:b-t,mid:(t+b)/2,cx:(l+r)/2,
      ink:chars.filter(c=>!/[\s\p{Cc}]/u.test(c)).length,
      number:(l>=7500||r<=2500&&(t<1000||b>9000))&&/^(?:\(\d+(?:\.\d+)*\)|(?:Page )?\d+)$/u.test(chars.join('')),
      caption:chars.join('').match(/^(図|表|Fig\.|Figure|Table) ?[0-9]/u)?.[0]
    }));
    const ordered=[];
    for(const block of blocksOf(pieces)){
      const pieces=block.flat(),body=pieces.filter(p=>p.label===undefined);
      const heights=(body.length?body:pieces).map(p=>p.h).sort((a,b)=>a-b),usual=heights[Math.floor(heights.length/2)];
      let previous=null;
      for(const row of block){
        const {t,b,h}=bounds(row);
        // Isolate distant headings or cells on this row from each other and
        // from the surrounding prose. Keep page numbers with their entries.
        const gaps=row.map((p,i)=>i&&p.label===undefined&&!p.number&&!row[i-1].number&&
          p.l-row[i-1].r>350&&p.ink>=3&&row[i-1].ink>=3);
        const separate=gaps.some(Boolean);
        const apart=separate||!previous||t-previous.b>usual*1.1||Math.abs(h-previous.h)>usual*0.2;
        row.forEach((piece,i)=>ordered.push({...piece,separator:(i?gaps[i]:apart)?'\n\n':i?inlineGap(row[i-1],piece):'\n'}));
        previous=separate?null:{b,h};
      }
    }
    let at=0;
    for(const p of ordered){
      lines[p.index].start=p.start=at;
      at+=p.ink;
    }
    return ordered;
  }
  function readingOrder(lines,start){
    const ordered=lines.reading===undefined?indexPage(lines):lines.reading;
    if(!ordered)return null;
    const chosen=ordered.find(p=>p.start<=start&&start<p.start+p.ink)?.label;
    return ordered.filter(p=>p.label===undefined||p.label===chosen);
  }
  function pageText(lines,start){
    const ordered=readingOrder(lines,start);
    if(!ordered)return null;
    let text='',waiting=start!==undefined;
    const runs=[];
    for(const piece of ordered){
      let at=piece.start,part='';
      for(const c of piece.chars){
        if(/[\s\p{Cc}]/u.test(c)){if(part)part+=' ';continue;}
        if(at===start)waiting=false;
        if(!waiting){
          // Some Japanese fonts map ordinary kanji to Kangxi radicals.
          // Each maps back to one character, keeping the marker positions.
          part+=/[\u2f00-\u2fd5]/u.test(c)?c.normalize('NFKC'):c;
          const run=runs.at(-1);
          if(run&&run[0]+run[1]===at)run[1]++;
          else runs.push([at,1]);
        }
        at++;
      }
      if(part)text+=(text?piece.separator:'')+part;
    }
    return text.length>32000?null:{text,runs};
  }
  // The rendered tree may be detached. Keep references for highlighting without
  // depending on layout, innerText or the desktop preview.
  function markdownBlocks(doc){
    const blocks=[];
    const japanese=/[\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Han}]/u.test(doc.textContent);
    let text='',node=doc;
    function flush(){
      const clean=text.replace(/https?:\/\/[!-~]+/gi,'').replace(/\s+/gu,' ').trim();
      if(clean)blocks.push({node,text:clean});
      text='';
    }
    function visit(el){
      if(el.nodeType===3){text+=el.data;return;}
      if(el.nodeType!==1||el.matches('button,script,style,img,[role=status],[hidden],[aria-hidden=true],.markdown-properties,.markdown-front-matter,.conversation-code-head,.markdown-image,[data-document-embed]'))return;
      if(el.matches('details:not([open])')){const summary=el.querySelector(':scope > summary');if(summary)visit(summary);return;}
      if(el.matches('br')){text+=' ';return;}
      const block=el.matches('p,h1,h2,h3,h4,h5,h6,li,tr,pre,blockquote,div,section,summary');
      const parent=node;
      if(block){flush();node=el;}
      if(el.matches('pre'))text=[el.dataset.language,japanese?'コード':'code'].filter(Boolean).join(' ');
      else{
        if(el.matches('th,td')&&text.trim())text+=japanese?'、':', ';
        for(const child of el.childNodes)visit(child);
      }
      if(block){flush();node=parent;}
    }
    visit(doc);flush();return blocks;
  }
  // Give the existing timeline a bounded page of text at a time. Offsets count ink.
  const readable=text=>/[\p{L}\p{N}]/u.test(text||'');
  function textViewer(input){
    const pages=[],blocks=[];
    // Separate Markdown blocks become separate split requests. Keep a number with its words.
    let prefix='';
    for(const block of input){
      if(!readable(block.text))continue;
      if(/\p{N}/u.test(block.text)&&!/\p{L}/u.test(block.text)){prefix+=block.text+' ';continue;}
      blocks.push({...block,text:prefix+block.text});prefix='';
    }
    if(prefix&&blocks.length)blocks.at(-1).text+=' '+prefix.trim();
    else if(prefix)blocks.push(...input);
    for(const {text,node} of blocks){
      // The splitter accepts only spaces and LF as whitespace, including in tables.
      const chars=[...text.replace(/(?!\n)[\s\p{Cc}]/gu,' ')];
      for(let i=0;i<chars.length;i+=8000){
        const part=chars.slice(i,i+8000);
        if(readable(part.join('')))pages.push({node,chars:part,start:0});
      }
    }
    let marked=null;
    return {pageCount:()=>pages.length,version:()=>null,same:()=>true,
      edition:()=>JSON.stringify(blocks.map(b=>b.text)),
      lines:page=>{
        const line=pages[page-1],lines=line?[line]:[];
        lines.reading=lines;return lines;
      },
      body(page,start=0){
        let at=0,text='';
        for(const c of pages[page-1]?.chars||[]){
          if(!/[\s\p{Cc}]/u.test(c))at++;
          if(at>start)text+=c;
        }
        return at>start?{text,runs:[[start,at-start]]}:null;
      },
      mark(place,follow){
        marked?.classList.remove('conversation-reading-block');
        marked=pages[place?.page-1]?.node;
        marked?.classList.add('conversation-reading-block');
        if(follow)marked?.scrollIntoView({block:'nearest'});
      }};
  }
  function speechIcon(active=false){
    const shape=active?'<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/>':
      '<path d="M3 9h4l5-4v14l-5-4H3zM16 8q4 4 0 8M19 5q7 7 0 14"/>';
    return '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+shape+'</svg>';
  }
  function selectionButton(getView,getText){
    const button=document.createElement('button');
    button.type='button';button.className='cockpit-control conversation-action conversation-read-selection';
    let playing=null;
    button.reading=passage=>{if(playing!==passage){playing=passage;button.refresh();}};
    button.refresh=()=>{
      const text=getText(),active=!!playing&&playing===text;
      button.hidden=!getView()?.readSelection||!readable(text);
      button.active=active;
      const label=active?'Stop reading selection':'Read selection';
      if(button.title===label)return;
      button.title=label;button.setAttribute('aria-label',label);
      button.innerHTML=speechIcon(active);
    };
    button.hidden=true;
    button.onmousedown=e=>e.preventDefault();
    button.onclick=()=>getView()?.readSelection?.(button,getText());
    return button;
  }
  const marginKey='orrery.reading.skipMargins';
  let skipMargins=true;
  try{skipMargins=root.localStorage.getItem(marginKey)!=='off';}catch{}
  function marginSwitch(menu){
    const row=document.createElement('label'),key=document.createElement('input');
    row.className='reading-margins';
    key.type='checkbox';key.setAttribute('role','switch');
    const paint=()=>{key.checked=skipMargins;};
    key.onchange=()=>{
      skipMargins=key.checked;
      try{root.localStorage.setItem(marginKey,skipMargins?'on':'off');}catch{}
    };
    row.append('Skip repeated headers and footers',key);menu.append(row);
    menu.addEventListener('toggle',paint);paint();return row;
  }
  // Only isolated, repeated rows. Keep the original clip and all its offsets if any ink is body text.
  function repeatedMargins(history,page,pieces=[]){
    const rows=[],current=[],omit=new Set();
    for(const [y,x,start,n,text] of pieces.slice().sort((a,b)=>a[0]-b[0])){
      if(!rows.length||y-rows.at(-1).y>35)rows.push({y,parts:[]});
      rows.at(-1).parts.push({x,start,n,text});
    }
    rows.forEach(({y,parts},i)=>{
      if(y>800&&y<9100||i&&y-rows[i-1].y<175||rows[i+1]&&rows[i+1].y-y<175)return;
      const s=parts.sort((a,b)=>a.x-b.x).map(p=>p.text).join(' ').replace(/\s+/gu,' ').trim();
      if(!s||s.length>110||!/\p{L}/u.test(s)&&!/^\d+$/.test(s))return;
      // Caption numbers can advance in step with the page number.
      if(/^(?:(?:fig(?:ure)?s?|tables?|schemes?|charts?|boxes|box|algorithms?|appendix|appendices|supplementary)(?!\p{L})|\u56f3|\u8868|\u4ed8\u9332)/iu.test(s))return;
      const keys=/^\d+$/.test(s)?[]:['='+s];
      for(const m of s.matchAll(/^\d+(?=\s|$)|(?<=\s)\d+$|\d+(?=\s+of\s+\d+)/gi)){
        if(m[0].length<=8)keys.push(JSON.stringify([s.slice(0,m.index),Number(m[0])-page,s.slice(m.index+m[0].length)]));
      }
      current.push({y,keys});
      if(keys.some(k=>history.filter(prev=>prev.some(r=>Math.abs(y-r.y)<=35&&r.keys.includes(k))).length>=2))
        for(const p of parts)for(let j=0;j<p.n;j++)omit.add(p.start+j);
    });
    history.push(current);if(history.length>4)history.shift();
    return ({spans})=>spans.every(([a,b])=>{
      for(let i=a;i<b;i++)if(!omit.has(i))return false;
      return true;
    });
  }
  async function viewerPage(viewer,page,start,signal){
    const lines=await viewer.lines(page,true);
    signal.throwIfAborted();
    if(!lines)throw Error('pdf_text_unavailable');
    if(lines.nativeSpeech)return null;
    const pdf_version=viewer.version(),pages=viewer.pageCount();
    if(!await viewer.same(true))throw Error('preview_changed');
    const body=viewer.body?viewer.body(page,start):pageText(lines,start);
    if(!body?.text)return {pdf_version,pages,clips:[],skipped:!body};
    const response=await ask('split',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body),signal});
    const margins=viewer.body?[]:lines.reading?.filter(p=>p.mid<=1010||p.mid>=8890)
      .map(p=>[p.mid,p.l,p.start,p.ink,p.chars.join('')]);
    return {pdf_version,pages,clips:(await response.json()).clips,skipped:!!lines.incomplete,margins};
  }
  /* Make the document from a place on: {page, at} or {page} for its beginning. `note` and `version` are
     those of the pages on screen. Ends as done, empty, stopped, changed, or with what is in the way. */
  async function read({source,note,version,start,signal,player,onPreparing,viewer,voice='',book,onNetwork,timeline=false}){
    let page=start.page,pages=null,made=0,lost=0,missed=0;
    const history=[];
    // Retry the failed request, not a whole page whose first clips may already be playing.
    const parent=signal,run=new AbortController(),cancel=()=>run.abort();
    if(parent.aborted)cancel();else parent.addEventListener('abort',cancel,{once:true});
    signal=run.signal;
    let waiting=0;
    const connected=request=>retry(request,signal,value=>{
      if(!signal.aborted&&(value?waiting++===0:--waiting===0))onNetwork?.(value);
    });
    async function restore(version,count){
      const saved=await book.open(version);
      book=null;
      if(saved&&saved.page<=count&&start.page===1&&start.at===undefined&&(saved.page>1||saved.at)){
        start=saved;page=start.page;return true;
      }
    }
    // The pages on screen can come later than the first text.
    const other=text=>Boolean(version())&&version()!==text.pdf_version;
    const result=status=>({status:signal.aborted?'stopped':status,page,pages,missed});
    try{
      if(book?.ready)book=null;
      if(book&&viewer?.edition)await restore(viewer.edition(),viewer.pageCount());
      for(;;page++){
        onPreparing({page,pages});
        const at=page===start.page?start.at:undefined;
        const text=await connected(async()=>{
          const shown=viewer&&await viewerPage(viewer,page,at,signal);
          return shown??source.pathRequest(PATH,{...note(),pdf_speech:page,...(at!==undefined&&{start:at})},{signal});
        });
        if(other(text))return result('changed');
        if(book&&await restore(text.pdf_version,text.pages)){page--;continue;}
        pages=text.pages;if(text.skipped)missed++;
        // Two at a time stay ahead of fast listening.
        const making=[],rest=[...text.clips];
        // Count the actual spoken spans, after layout, exclusions and sentence splitting.
        // Fractional seeks split just the target page, never a suffix starting mid-word.
        if(timeline&&rest.length){
          let ink=page===start.page?start.at||0:0;
          const ends=rest.map(c=>{for(const [a,b] of c.spans)ink+=b-a;return ink;});
          rest.forEach((c,i)=>{c.part={ink,begin:(i?ends[i-1]:page===start.page?start.at||0:0)/ink,end:ends[i]/ink};});
          if(page===start.page&&start.fraction!=null){
            const i=rest.findIndex(c=>c.part.end>start.fraction);
            rest.splice(0,i<0?rest.length-1:i);
          }
        }
        // Switch only at synthesis boundaries. Never replace audio already playing.
        const repeated=repeatedMargins(history,page,text.margins);
        const canSkip=rest.some(c=>!repeated(c));
        const more=()=>{while(making.length<2&&rest.length){
          if(skipMargins&&canSkip&&repeated(rest[0])){rest.shift();continue;}
          const {text,spans,part}=rest.shift(),sound=connected(()=>say(text,signal,voice));sound.catch(()=>{});
          making.push({spans,part,sound,language:/[\u3040-\u30ff\u3400-\u9fff]/u.test(text)?'ja':'en'});}};
        for(more();making.length;more()){
          const {spans,part,sound,language}=making.shift();let wav;
          try{wav=await sound;lost=0;}
          catch(error){
            // One text the voice cannot say does not end the reading; three in a row do.
            if(signal.aborted||error.message!=='speech_failed'||++lost===3)throw error;
            missed++;continue;
          }
          more();
          if(other(text))return result('changed');
          if(!await player.play(wav,()=>!signal.aborted,{page,language,spans,...(part?{part}:{}),from:spans[0][0],to:spans.at(-1)[1]}))return result('stopped');
          made++;
        }
        if(page>=pages)return result(made?'done':'empty');
      }
    }catch(error){
      const code=error.code||error.message;
      return result(['preview_changed','reference_expired'].includes(code)?'changed':code);
    }finally{parent.removeEventListener('abort',cancel);cancel();}
  }
  root.OrreryPdfSpeech=Object.freeze({SPEEDS,bookmark,controls,marginSwitch,markdownBlocks,textViewer,speechIcon,selectionButton,makePlayer,read,watch,offline,retry,indexPage,readingOrder});
})(window);
