/* One subscription per visible, writable local conversation. Files never cross peers. */
window.OrreryPasteShare=(()=>{
  'use strict';
  const states=new WeakMap(),images=window.OrreryPastedImage;
  const id=()=>Array.from(crypto.getRandomValues(new Uint8Array(24)),n=>n.toString(16).padStart(2,'0')).join('');
  const remote='This device only · remote conversation',local='This device only · ';
  const conflict='Shared image changed. Draft kept.';
  const active=entry=>promptFiles.entries.includes(entry);
  let live=null,applying=false;
  const parked=new Map();
  function context(){
    if(!window.pinDeck||!window.OrreryInk||document.hidden||window.OrreryDemoBootstrap||
       window.OrreryDemo?.on||activeRemoteTab()||!pinDeck.owner())return;
    const session=activeSession(),row=currentAgentNamed(session);
    const instance=row?.mail_instance_id?.replaceAll('-','').toLowerCase(),agent=row?.mail_agent_id;
    if(!row?.running||row.history_binding!=='bound'||!canAddDocumentNotes(session)||
       !/^[a-f0-9]{32}$/.test(instance)||!Number.isSafeInteger(agent)||agent<1)return;
    const owner=pastedOwner();
    if(owner)return {owner,session,target:{pasted:1,mail_instance_id:instance,mail_agent_id:agent}};
  }
  function current(s){return s&&s===live&&context()?.owner===s.owner;}
  function mark(st,message){
    st.message=message;
    if(active(st.entry))promptFiles.repaint();
  }
  function restored(entries){
    for(const entry of entries){
      if(!entry.pasteId||states.has(entry))continue;
      const saved=images.pasted(images.linked(entry.pasteId)[0]||{});
      if(saved?.sharedRoom){
        const last=saved.sharedSync?.notes;
        const dirty=saved.sharedDirty!==false||!saved.sharedRev||last!==JSON.stringify(notes(entry));
        states.set(entry,{entry,room:saved.sharedRoom,owner:saved.owner,awaiting:true,
          sha:saved.version,rev:saved.sharedRev,last,dirty,blocked:dirty});
      }
    }
  }
  function reason(entry){
    return activeRemoteTab()?remote:states.get(entry)?.message;
  }
  async function post(s,action,fields={}){
    const leaving=action==='leave',original=['put','get','remove'].includes(action);
    if(!leaving&&!current(s))throw Error();
    const response=await fetch('/telemetry/conversation/'+(original?'pasted-image':'ink'),{
      method:'POST',cache:'no-store',redirect:'error',signal:leaving?undefined:s.life.signal,
      headers:{'Content-Type':'application/json',Accept:'application/json'},
      body:JSON.stringify({session:s.session,key:s.key,device:s.device,room:s.room,action,...fields})});
    const data=await response.json().catch(()=>null);
    if(action==='join'&&([404,405,501].includes(response.status)||response.status===400&&!data?.error||
       response.ok&&data?.pasted!==1))throw Error('unsupported');
    if(!response.ok||data?.ok!==true)throw Error(data?.error||'unavailable');
    return data;
  }
  function stop(){
    const s=live;
    live=null;
    if(!s)return;
    clearTimeout(s.retry);
    s.life.abort();
    if(s.room)post(s,'leave').catch(()=>{});
  }
  // Unmarked shared originals have no pin to carry them across a tab switch.
  // Keep even an unacknowledged registration with the originating conversation.
  function changeOwner(){
    if(!window.pinDeck||pinDeck.restoring||promptBusy||!activeSession())return;
    const owner=pastedOwner();
    const away=promptFiles.entries.filter(e=>{
      const st=states.get(e);
      return st&&!st.local&&st.owner&&st.owner!==owner;
    });
    for(const entry of away){
      const key=states.get(entry).owner;
      if(!parked.has(key))parked.set(key,new Map());
      parked.get(key).set(entry.pasteId,entry);
    }
    if(away.length)promptFiles.drop(away);
    const saved=parked.get(owner);
    if(saved){
      parked.delete(owner);
      const entries=promptFiles.entries;
      for(const entry of saved.values()){
        if(entries.some(e=>e.pasteId===entry.pasteId))continue;
        entry.preview=URL.createObjectURL(entry.file);
        entries.push(entry);
      }
      promptFiles.load(entries);
    }
  }
  function refresh(){
    changeOwner();
    const c=context();
    if(!c){stop();return;}
    if(live?.owner===c.owner)return;
    stop();
    const s=live={...c,key:id(),device:OrreryInk.deviceOf(),life:new AbortController()};
    s.ready=join(s);
  }
  async function join(s){
    try{
      if(!await pinDeck.whenRestored()||!current(s))throw Error();
      const snapshot=await post(s,'join',{client:id(),target:s.target});
      if(!current(s)||!/^[a-f0-9]{64}$/.test(snapshot.room))throw Error();
      s.room=snapshot.room;
      listen(s,snapshot).catch(()=>retry(s));
      return true;
    }catch(e){
      if(e.message==='unsupported')s.unsupported=true;
      else retry(s);
      return false;
    }
  }
  function retry(s){
    if(current(s)&&!s.retry)s.retry=setTimeout(()=>{if(current(s)){stop();refresh();}},2000);
  }
  async function listen(s,snapshot){
    let seq=snapshot.seq;
    for(const entry of promptFiles.entries){
      const st=states.get(entry);
      if(st?.unstarted&&st.owner===s.owner&&!promptBusy&&!pinDeck.pending){
        added(entry);
        promptFiles.repaint();
      }
    }
    for(const m of snapshot.items)await receive(s,'set',m);
    for(const entry of promptFiles.entries){
      if(!current(s))return;
      const st=states.get(entry);
      if(!st||st.local||st.work||st.room!==s.room||snapshot.items.some(m=>m.id===entry.pasteId))continue;
      // Absence alone is not a receipt. Check the original's terminal record.
      const saved=images.pasted(images.linked(entry.pasteId)[0]||{});
      try{
        await post(s,'get',{id:entry.pasteId,rev:st.rev||saved?.sharedRev||1});
        throw Error();
      }catch(e){
        if(!current(s)||!active(entry))return;
        if(['already_sent','removed','expired'].includes(e.message)&&!st.dirty&&!st.blocked&&
           !images.linked(entry.pasteId).some(n=>n.attachments?.length)&&drop(st))continue;
        st.blocked=true;mark(st,conflict);
      }
    }
    while(current(s)){
      const {events}=await post(s,'wait');
      for(const raw of events){
        if(!current(s))return;
        const [tag,n,op,m]=JSON.parse(raw);
        if(n<=seq)continue;
        if(tag!=='paste'||n!==++seq)throw Error();
        await receive(s,op,m);
      }
    }
  }
  function encode(bytes){
    let raw='';
    for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(raw);
  }
  function notes(entry){
    const result=[];
    for(const note of images.linked(entry.pasteId)){
      const image=OrreryImageRegionNote.snapshot(note.imageRegionProof),lines=[];
      for(const a of image.ink?.items||[]){
        if(a.point){
          const x=Math.max(0,Math.min(9999,Math.round(a.point[0]*10000/760)));
          const y=Math.max(0,Math.min(9999,Math.round(a.point[1]*image.origWidth*10000/(760*image.origHeight))));
          result.push({id:a.pasteId??=id(),box:[x,y,x+1,y+1],comment:a.note||'',lines:[]});
        }
        if(a.line?.length){
          const {type,w,alpha,color,dark}=a.pen;
          const uid=a.point?(a.pasteLineId??=id()):(a.pasteId??=id());
          lines.push([uid,1,{type,w,alpha,color,dark},encode(new Uint8Array(new Float32Array(a.line.flat()).buffer))]);
        }
      }
      if(!image.ink||lines.length||note.comment)
        result.push({id:note.pasteNoteId??=id(),box:image.box,comment:note.comment||'',lines});
    }
    return result;
  }
  function imported(entry,m,thumbnail){
    const key=JSON.stringify([pinDeck.owner(),m.id]),owner=pastedOwner();
    const {width,height,sha256:version}=m;
    const pasted={id:m.id,owner,file:entry.file,width,height,version,sharedRoom:live.room,sharedRev:m.rev,
      sharedSync:{notes:JSON.stringify(m.notes)},sharedDirty:false};
    return m.notes.map(n=>{
      const items=n.lines.map(([pasteId,page,pen,raw])=>{
        const xy=new Float32Array(Uint8Array.from(atob(raw),c=>c.charCodeAt(0)).buffer),line=[];
        for(let i=0;i<xy.length;i+=2)line.push([xy[i],xy[i+1]]);
        return {pasteId,page,pen,line,note:''};
      });
      const {heading,text}=items.length?{heading:'Ink · 1',text:'Annotated page 1'}:
        OrreryImageRegionNote.wording(n.box,width,height,version);
      const proof=OrreryImageRegionNote.restore({key,thumbnail,owner:imageReadOwner(),target:{pasted},version,
        referenceLabel:entry.name,origWidth:width,origHeight:height,text,box:n.box,
        ...(items.length?{ink:{page:1,items}}:{})});
      return {kind:'document',agent:activeSession(),path:entry.name,documentToken:OrreryImageRegionNote.documentToken(key),
        heading,text,comment:n.comment,pasteNoteId:n.id,imageRegionProof:proof,isCurrent:()=>owner===pastedOwner()};
    });
  }
  function apply(entry,quotes){
    applying=true;
    try{return pinDeck.applyPaste(entry.pasteId,quotes);}
    finally{applying=false;}
  }
  function drop(st){
    if(!active(st.entry)||!apply(st.entry,[]))return false;
    promptFiles.drop([st.entry]);
    states.delete(st.entry);
    return true;
  }
  // File bytes are immutable. A replacement File must pass the digest and size checks again.
  const bases=new WeakMap();
  async function verifiedBase(file,m){
    if(file.size!==m.bytes||!/^[a-f0-9]{64}$/.test(m.sha256))throw Error();
    const cached=bases.get(file);
    if(cached){
      if(cached.sha256!==m.sha256||cached.width!==m.width||cached.height!==m.height)throw Error();
      return cached.thumbnail;
    }
    const {bitmap}=await images.decode(file,m.sha256);
    try{
      if(bitmap.width!==m.width||bitmap.height!==m.height)throw Error();
      const canvas=document.createElement('canvas'),scale=Math.min(1,320/m.width,200/m.height);
      canvas.width=Math.max(1,m.width*scale);canvas.height=Math.max(1,m.height*scale);
      canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
      const thumbnail=canvas.toDataURL();
      bases.set(file,{sha256:m.sha256,width:m.width,height:m.height,thumbnail});
      return thumbnail;
    }finally{bitmap.close();}
  }
  async function receive(s,op,m){
    if(!current(s))return;
    let entry=promptFiles.entries.find(e=>e.pasteId===m.id),st=states.get(entry);
    while(st?.work)await st.work;
    if(!current(s)||entry&&!active(entry)||st?.removing)return;
    if(st?.room&&st.room!==s.room)throw Error();
    if(st?.rev>m.rev)return;
    if(st?.rev===m.rev&&op==='set'&&!st.blocked&&!st.awaiting){
      st.state=m.state;
      if(m.state==='ready')st.sending=null;
      mark(st,m.state==='ready'?'':'Shared image · '+m.state);
      if(st.dirty&&m.state==='ready')flush(st);
      return;
    }
    if(entry&&(st?.blocked||st?.dirty||images.linked(m.id).some(n=>n.attachments?.length))){
      // A lost reply can be reconciled only with the exact bytes and local edits.
      if(op==='set'&&st?.sha===m.sha256&&JSON.stringify(notes(entry))===JSON.stringify(m.notes)){
        Object.assign(st,{blocked:false,dirty:false,awaiting:false,rev:m.rev,state:m.state,last:JSON.stringify(m.notes)});
        pinDeck.saveSharedPaste?.();
        mark(st,m.state==='ready'?'':'Shared image · '+m.state);
        return;
      }
      st=st||{entry};states.set(entry,st);st.blocked=true;mark(st,conflict);return;
    }
    if(op==='drop'){
      if(st&&(!st.sending||m.reason!=='sent')&&!drop(st))throw Error();
      return;
    }
    if(op!=='set')throw Error();
    const version=entry&&images.pasted(images.linked(m.id)[0]||{});
    const before=pinDeck.reader.version;
    let file=entry?.file;
    if(!file){
      const {item,data}=await post(s,'get',{id:m.id,rev:m.rev});
      if(item.sha256!==m.sha256||item.rev!==m.rev||item.id!==m.id)throw Error();
      file=new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],
        'Pasted image.'+m.mime.split('/')[1],{type:m.mime});
    }
    const thumbnail=await verifiedBase(file,m);
    if(entry&&entry.file!==file)throw Error();
    if(!current(s)||entry&&(!active(entry)||st?.dirty||st?.work||st?.removing)||promptBusy||
       before!==pinDeck.reader.version||pinDeck.pending||pinDeck.reader.pinBusy())throw Error();
    if(!entry){
      entry={file,name:file.name,pasteId:m.id,preview:URL.createObjectURL(file),...OrreryPromptAttachments.kindFor(file)};
      promptFiles.load([...promptFiles.entries,entry]);
    }
    st=st||{entry,owner:s.owner,room:s.room};
    states.set(entry,st);
    if(version&&(!st.rev&&JSON.stringify(notes(entry))!==JSON.stringify(m.notes)||version.sharedRoom&&version.sharedRoom!==s.room)){
      st.blocked=true;mark(st,conflict);return;
    }
    if(!apply(entry,imported(entry,m,thumbnail)))throw Error();
    Object.assign(st,{awaiting:false,rev:m.rev,state:m.state,last:JSON.stringify(notes(entry)),sha:m.sha256});
    mark(st,m.state==='ready'?'':'Shared image · '+m.state);
  }
  function run(st,task){
    const work=Promise.resolve().then(task).catch(error=>{
      if(st.removing)return;
      if(!st.rev&&['image_limit','room_limit','store_limit','image_invalid'].includes(error.message)){
        st.local=true;mark(st,local+(error.message==='image_invalid'?'unsupported image':'sharing limit'));
      }else{
        st.blocked=true;
        mark(st,error.message==='notes_limit'?'Notes exceed sharing limit':conflict);
        if(current(live)&&live.room===st.room&&error.message==='version_conflict')retry(live);
      }
    }).finally(()=>{
      if(st.work===work)st.work=null;
      if(st.dirty&&!st.local&&!st.blocked&&!st.removing&&active(st.entry))flush(st);
    });
    st.work=work;
  }
  function added(entry){
    if(!entry.pasteId)return;
    refresh();
    const s=live,st={entry,owner:s?.owner,rev:0,last:'[]',local:!s};
    states.set(entry,st);
    if(!s){st.message=activeRemoteTab()?remote:local+'sharing unavailable';return;}
    run(st,async()=>{
      if(!await s.ready){
        // No put could have reached the server. Only this case may retry on join.
        st.local=true;st.unstarted=!s.unsupported;
        mark(st,local+(s.unsupported?'update required':'sharing unavailable'));return;
      }
      st.room=s.room;
      if(entry.file.size>10*1024*1024)throw Error('image_limit');
      const bytes=await entry.file.arrayBuffer();
      st.sha=await images.digest(bytes);
      if(st.removing)return;
      if(!active(entry))throw Error();
      const {item}=await post(s,'put',{id:entry.pasteId,rev:0,sha256:st.sha,
        mime:entry.file.type||'image/'+(entry.extension==='jpg'?'jpeg':entry.extension),data:encode(new Uint8Array(bytes))});
      if(item.id!==entry.pasteId||item.sha256!==st.sha||item.rev!==1)throw Error();
      st.rev=item.rev;st.state=item.state;
      if(active(entry)&&images.linked(entry.pasteId).length)pinDeck.saveSharedPaste?.();
    });
  }
  function flush(st){
    const s=live;
    if(!current(s)||s.owner!==st.owner||s.room!==st.room||!st.rev)return;
    run(st,async()=>{
      const next=notes(st.entry),json=JSON.stringify(next);
      st.dirty=false;
      if(json===st.last)return;
      const {item}=await post(s,'push',{delta:{id:st.entry.pasteId,rev:st.rev,notes:next}});
      if(item.rev!==st.rev+1||item.sha256!==st.sha)throw Error();
      st.rev=item.rev;st.last=json;
      if(current(s)&&active(st.entry))pinDeck.saveSharedPaste?.();
    });
  }
  function edited(){
    if(applying)return;
    for(const entry of promptFiles.entries){
      const st=states.get(entry);
      if(!st||st.local||st.removing||st.owner!==pastedOwner())continue;
      const json=JSON.stringify(notes(entry)),sync={notes:st.last};
      // IndexedDB clones this object once even when many boxes reference it.
      for(const n of images.linked(entry.pasteId)){
        const p=images.pasted(n);
        if(st.room){
          p.sharedRoom=st.room;p.sharedRev=st.rev;p.sharedSync=sync;
          p.sharedDirty=st.blocked||!st.rev||json!==st.last;
        }
      }
      if(st.blocked)continue;
      if(st.awaiting){st.dirty=true;continue;}
      if(st.work||json!==st.last){
        st.dirty=true;
        if(!st.work)flush(st);
      }
    }
  }
  function removal(entry,confirmed){
    const st=states.get(entry),s=live;
    if(!st||st.local)return;
    const rev=st.rev;
    return async()=>{
      try{
        if(st.removing||st.blocked||!current(s)||s.owner!==st.owner||!await s.ready||st.room&&st.room!==s.room)throw Error();
        st.removing=true;
        await post(s,'remove',{id:entry.pasteId,rev,confirmed});
        if(!current(s)||!drop(st))throw Error();
      }catch{st.removing=false;showToast(conflict,true);}
    };
  }
  const has=entries=>entries?.some(e=>states.has(e)&&!states.get(e).local);
  function owns(entries){
    return current(live)&&entries.every(e=>{
      const st=states.get(e);
      return !st||st.local||st.owner===live.owner&&active(e);
    });
  }
  async function claim(entries,ids){
    const s=live;
    try{
      const pastes=[];
      for(const entry of entries){
        const st=states.get(entry);
        if(!st||st.local)continue;
        while(st.work)await st.work;
        if(st.local)continue;
        if(!current(s)||st.owner!==s.owner||st.room!==s.room||st.state!=='ready'||!st.rev||
           !active(entry)||st.removing||st.blocked||st.dirty||JSON.stringify(notes(entry))!==st.last)throw Error();
        pastes.push({id:entry.pasteId,rev:st.rev});
      }
      if(!pastes.length)return ids.length?OrreryInk.claim([{items:ids.map(uid=>({uid}))}]):undefined;
      const {taken}=await post(s,'claim',{pastes,ids});
      if(!current(s)||!/^[a-f0-9]{48}$/.test(taken))throw Error();
      for(const e of entries)if(states.has(e))states.get(e).sending=taken;
      dispatchEvent(new CustomEvent('ink-ready',{detail:{ticket:taken,ids}}));
      return taken;
    }catch{throw Error(conflict);}
  }
  document.addEventListener('visibilitychange',refresh);
  document.addEventListener('oc:agents',()=>queueMicrotask(refresh));
  addEventListener('oc:pin-ready',refresh);
  addEventListener('pagehide',stop);
  addEventListener('pageshow',refresh);
  new MutationObserver(refresh).observe(document.documentElement,{attributes:true,attributeFilter:['data-demo']});
  return {added,restored,edited,refresh,reason,id,has,owns,claim,removal};
})();
