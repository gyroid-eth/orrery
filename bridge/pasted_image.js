/* A paste is a private File, never a recorded reference or a workspace path. */
window.OrreryPastedImage=(()=>{
  'use strict';
  const fail=()=>{throw Error('Use a single PNG, JPEG or WebP up to 24 MP. The original can still be attached.');};
  function header(bytes){
    const v=new DataView(bytes),n=v.byteLength;
    const u=i=>v.getUint32(i),le=i=>v.getUint32(i,true);
    let w,h;
    if(u(0)===0x89504e47&&u(4)===0xd0a1a0a&&u(12)===0x49484452){
      w=u(16);h=u(20);
      for(let p=8;p+12<=n;p+=12+u(p)){
        if(u(p+4)===0x6163544c)fail();
        if(u(p+4)===0x49444154)break;
      }
    }else if(v.getUint16(0)===0xffd8){
      for(let p=2;p+9<n;){
        if(v.getUint8(p++)!==255)fail();
        const tag=v.getUint8(p++),size=v.getUint16(p);
        if(size<2||p+size>n||tag===0xda||tag===0xe2&&u(p+2)===0x4d504600)fail();
        if([192,193,194].includes(tag)){h=v.getUint16(p+3);w=v.getUint16(p+5);break;}
        p+=size;
      }
    }else if(u(0)===0x52494646&&u(8)===0x57454250){
      const tag=u(12);
      if(tag===0x56503858){
        if(v.getUint8(20)&2)fail();
        w=(le(24)&0xffffff)+1;h=(le(26)>>>8)+1;
      }else if(tag===0x5650384c){
        w=(le(21)&16383)+1;h=((le(21)>>>14)&16383)+1;
      }else if(tag===0x56503820){
        w=v.getUint16(26,true)&16383;h=v.getUint16(28,true)&16383;
      }
    }
    if(!w||!h||w*h>24000000)fail();
    return w*h;
  }
  const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),
    byte=>byte.toString(16).padStart(2,'0')).join('');
  async function decode(file,expected){
    const bytes=await file.arrayBuffer(),area=header(bytes);
    if(expected&&await digest(bytes)!==expected)throw Error('Image changed');
    const bitmap=await createImageBitmap(new Blob([bytes],{type:file.type}),{imageOrientation:'from-image'});
    if(bitmap.width*bitmap.height!==area){bitmap.close();fail();}
    return {bitmap,bytes};
  }
  function raster(bitmap,[x,y,r,b],preview=false){
    const canvas=document.createElement('canvas'),w=r-x,h=b-y;
    const scale=Math.min(1,Math.sqrt(8000000/(w*h)));
    canvas.width=Math.max(1,Math.floor(w*scale));canvas.height=Math.max(1,Math.floor(h*scale));
    canvas.getContext('2d').drawImage(bitmap,x,y,w,h,0,0,canvas.width,canvas.height);
    if(preview)return new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?
      resolve({blob,width:canvas.width,height:canvas.height}):reject(Error('Image preview unavailable.')),'image/png'));
    const data=canvas.toDataURL('image/png').split(',')[1];
    if(!data)fail();
    return {data,width:canvas.width,height:canvas.height};
  }
  const pasted=note=>window.OrreryImageRegionNote?.snapshot(note.imageRegionProof)?.target?.pasted;
  const linked=id=>window.pinDeck?.reader.notes.filter(n=>pasted(n)?.id===id)||[];
  const masked=()=>window.OrreryDemo?.on||window.OrreryDemoBootstrap;
  function matches(p){return p.owner&&p.owner===pastedOwner();}
  async function crop(item,pixels,cache){
    const p=item.scope.target.pasted;
    const entry=promptFiles.entries.find(e=>e.pasteId===p.id);
    if(!matches(p)||!entry||!p.file||item.scope.owner!==imageReadOwner()||
       !Array.isArray(item.box)||item.box.length!==4||item.box.some(v=>!Number.isInteger(v)||v<0||v>10000)||
       item.box[0]>=item.box[2]||item.box[1]>=item.box[3])throw Error();
    if(!cache.has(p.id)){
      const {bitmap}=await decode(entry.file,item.version);
      cache.set(p.id,{bitmap,version:item.version});
    }
    const {bitmap,version}=cache.get(p.id);
    if(version!==item.version)throw Error();
    if(bitmap.width!==item.origWidth||bitmap.height!==item.origHeight||p.version!==item.version||
       p.width!==bitmap.width||p.height!==bitmap.height||!matches(p))throw Error();
    return {ok:true,kind:'image-crop',mime:'image/png',...raster(bitmap,pixels),pixels,
      orig_width:p.width,orig_height:p.height,image_version:item.version};
  }
  let viewer,active,opener,serial=0;
  // Reopen from a draft chip using the attachment ID, even for duplicate names.
  function reopen(note){
    const p=pasted(note),entry=promptFiles.entries.find(e=>e.pasteId===p.id);
    if(!entry||!matches(p)){showToast('Original pasted image unavailable.',true);return;}
    open(entry,null,note);
  }
  function close(){serial++;viewer?.close();active=null;}
  async function open(entry,icon,note){
    if(masked())return;
    close();
    const turn=serial,owner=pastedOwner(),agent=activeSession();
    const current=()=>turn===serial&&!masked()&&promptFiles.entries.includes(entry)&&owner===pastedOwner();
    try{
      if(!await conversationView.ready()||!current()||!owner||!await pinDeck.whenRestored()||!current())
        throw Error('Open the original conversation to add notes.');
      const {bitmap,bytes}=await decode(entry.file);
      const {width,height}=bitmap;
      let preview;
      try{preview=await raster(bitmap,[0,0,width,height],true);}finally{bitmap.close();}
      if(!current())return;
      if(!viewer){
        const panel=document.createElement('section');
        panel.hidden=true;
        panel.className='conversation-panel mail-file-panel pasted-panel';
        panel.innerHTML='<div class="conversation-body"><div class="conversation-scroll" hidden></div><aside class="conversation-preview" hidden></aside></div>';
        document.querySelector('.screen').append(panel);
        viewer=OrreryConversationPreview.mount({host:panel.querySelector('aside'),
          source:{},
          canAddDocumentNotes:()=>active?.current()&&pinDeck.enabled()&&canAddDocumentNotes(),
          onDocumentReference:(value,before,options)=>active?.stage(value,before,options),
          returnFocus:()=>opener?.isConnected?opener:promptInput,
          onClose:()=>{panel.hidden=true;active=null;serial++;queueMicrotask(()=>{if(!active)opener=null;});}});
        panel.addEventListener('keydown',e=>{if(e.key==='Escape'&&!e.defaultPrevented&&!e.isComposing)viewer.dismiss();});
        new MutationObserver(()=>{if(masked())close();}).observe(document.documentElement,{attributes:true,attributeFilter:['data-demo']});
      }
      const pasted={id:entry.pasteId,owner,file:entry.file,width,height};
      async function begin(){
        const version=await digest(bytes);
        if(!current()||linked(pasted.id).some(n=>window.OrreryImageRegionNote.snapshot(n.imageRegionProof).version!==version))
          throw Error('Original image unavailable. Draft kept.');
        pasted.version=version;
        return version;
      }
      // Mount existing marks without entering edit mode. Plain previews stay lazy.
      if(!note&&linked(pasted.id).length)await begin();
      if(!current())return;
      opener=icon;
      active={entry,current,stage:(value,before,options)=>current()&&pinDeck.add({
        ...value,pinSource:null,agent,kind:'document',isCurrent:current},before,options)};
      document.querySelector('.pasted-panel').hidden=false;
      viewer.setVisible(true);
      await viewer.open({label:entry.name,sticker:'Pasted image',pasted},{saved:{data:{
        ...preview,kind:'image',mime:'image/png',orig_width:width,orig_height:height,
        proof:note?.imageRegionProof,image_version:pasted.version,begin}}});
      if(note&&current()){
        const host=document.querySelector('.pasted-panel');
        host.querySelector('.conversation-preview-add-image-note')?.click();
      }
    }catch(error){if(turn===serial)showToast(error.message,true);}
  }
  function remove(entry){
    const notes=linked(entry.pasteId);
    const shared=window.OrreryPasteShare?.removal(entry,notes.length>0);
    if(notes.length){
      const reader=pinDeck.reader;
      if(!pinDeck.enabled()||reader.pinBusy()||!confirm('Remove this image and its notes and drawings?'))return false;
    }
    if(shared){shared();return false;}
    if(notes.length){
      const reader=pinDeck.reader;
      for(const note of notes.reverse())reader.removeNote(reader.notes.indexOf(note));
      if(linked(entry.pasteId).length)return false;
    }
    if(active?.entry===entry)close();
    return true;
  }
  function refresh(){if(active&&!active.current())close();}
  return {decode,digest,linked,open,remove,crop,pasted,matches,close,reopen,refresh};
})();
