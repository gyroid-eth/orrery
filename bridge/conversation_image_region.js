/* Notes on a saved image: draw a rectangle over a region and attach a comment
   to the existing reply box. Reuses geometry helpers and CSS from
   conversation_pdf_region.js without copying the PDF viewer. */
(function(root){
  'use strict';
  const SHA=/^[0-9a-f]{64}$/u;
  const ZOOM_LEVELS=[0.5,0.75,1,1.25,1.5,2,3];
  const proofs=new WeakMap(),views=new Set(),tokens=new Map(),sent=new Set();
  let staged=[],composer=null,noteNumber=0;

  function helpers(){
    const pdf=root.OrreryPdfRegionNote;
    if(!pdf||typeof pdf.point!=='function'||typeof pdf.area!=='function'||
       typeof pdf.rectOf!=='function'||typeof pdf.regionAnchor!=='function')return null;
    return {point:pdf.point,area:pdf.area,rectOf:pdf.rectOf,regionAnchor:pdf.regionAnchor,SCALE:pdf.SCALE||10000};
  }
  const documentToken=key=>{if(!tokens.has(key))tokens.set(key,Symbol('image-file'));return tokens.get(key);};
  const proofOf=number=>staged.find(note=>proofs.get(note.imageRegionProof)?.number===number)?.imageRegionProof;
  const openFor=key=>[...views].some(view=>view.key===key&&view.current());

  function pixelsOf(box,origW,origH,scale=10000){
    const x0=Math.min(origW-1,Math.max(0,Math.round(box[0]*origW/scale)));
    const y0=Math.min(origH-1,Math.max(0,Math.round(box[1]*origH/scale)));
    const x1=Math.max(x0+1,Math.min(origW,Math.round(box[2]*origW/scale)));
    const y1=Math.max(y0+1,Math.min(origH,Math.round(box[3]*origH/scale)));
    return [x0,y0,x1,y1];
  }
  // Shared pasted-image pins use a single unit on each normalized axis.
  function pastedRegion({box,origWidth:w,origHeight:h,ink}){
    const pixels=pixelsOf(box,w,h);
    if(ink||box[2]-box[0]!==1||box[3]-box[1]!==1)return {pixels};
    const [x,y]=pixels;
    const left=Math.max(0,Math.min(w-128,x-64)),top=Math.max(0,Math.min(h-128,y-64));
    return {point:[x,y],pixels:[left,top,Math.min(w,left+128),Math.min(h,top+128)]};
  }
  function wording(box,origW,origH,version,cropRef=null,exactPixels=null){
    const px=Array.isArray(exactPixels)&&exactPixels.length===4?exactPixels:pixelsOf(box,origW,origH);
    return {
      heading:'Image area · '+px[0]+','+px[1]+'–'+px[2]+','+px[3]+' px',
      text:'Image area: pixels x0,y0,x1,y1='+px.join(',')+' of '+origW+'x'+origH+
        '; oriented top-left; SHA-256 '+version+(cropRef?'; crop: '+cropRef:'')+'.',
      pixels:px,
    };
  }
  function targetOf(ref){
    const id=ref?.id||root.OrreryConversationFilePin?.origin?.(ref)?.id;
    if(typeof id==='string'&&/^[A-Za-z0-9_-]{32}$/u.test(id))return {ref:id};
    if(ref?.path&&typeof ref.path==='string')return {path:ref.path};
    if(ref?.media&&typeof ref.media.document==='string'&&typeof ref.media.target==='string')
      return {document:ref.media.document,target:ref.media.target,wiki:Boolean(ref.media.wiki)};
    return null;
  }
  function syncNotes(notes,actions){
    staged=notes;composer=actions;
    for(const view of views)view.sync();
  }
  const openNote=proof=>[...views].some(view=>view.open(proof))||
    Boolean(root.OrreryMesh?.whenReady(proofs.get(proof),()=>openNote(proof)))||
    Boolean(root.OrreryVideoRegion?.whenReady(proofs.get(proof),()=>openNote(proof)));
  const isStale=proof=>Boolean(proofs.get(proof)?.stale);
  const kindOf=item=>item?.frame?.mesh?'The model':item?.frame||item?.range?'The video':'The image';
  const changed=item=>kindOf(item)+' changed. Remove or redraw the note marked as earlier version. Draft kept.';
  function markStale(proof){
    const item=proofs.get(proof);
    if(!item||item.stale)return;
    proofs.set(proof,{...item,stale:true});
    for(const view of views)view.sync();
    composer?.repaint?.();
  }
  function b64ToFile(data,name){
    const raw=root.atob(data);
    return new root.File([Uint8Array.from(raw,ch=>ch.charCodeAt(0))],name,{type:'image/png'});
  }
  async function verifyOne(scope,version,current,outerSignal){
    if(!scope.current()||!current()||outerSignal?.aborted||!SHA.test(version))return {ok:false,changed:false};
    const timeout=typeof root.AbortSignal?.timeout==='function'?root.AbortSignal.timeout(4000):null;
    const signal=timeout&&outerSignal&&typeof root.AbortSignal?.any==='function'?root.AbortSignal.any([outerSignal,timeout]):(outerSignal||timeout||undefined);
    try{
      const reply=await scope.request({image_version:version},signal);
      return !signal?.aborted&&scope.current()&&current()?{ok:reply?.ok===true,changed:false}:{ok:false,changed:false};
    }catch(error){
      return !signal?.aborted&&scope.current()&&current()?{ok:false,changed:error?.code==='preview_changed'}:{ok:false,changed:false};
    }
  }
  function readFailure(error){
    const code=error?.code;
    const reason=code==='peer_update'?'Update ORRERY on the other computer to send image notes.':
      code==='preview_changed'?'The original image changed.':
      code==='reference_expired'?'The original image reference could not be verified.':
      [401,403].includes(error?.status)||code==='preview_type_denied'?'Image access was denied.':
      error?.status===404||code==='preview_unavailable'?'The original image is missing.':
      'The image is temporarily unavailable.';
    return {error:reason+' Comments and pen marks are still in the draft.',imageFailure:true};
  }
  async function readCrop(item,fields,signal,peerCrop,renewals,current){
    const {scope}=item,{target,origin,owner}=scope;
    const timeout=root.AbortSignal?.timeout?.(12000);
    if(timeout)signal=signal&&root.AbortSignal.any?root.AbortSignal.any([signal,timeout]):signal||timeout;
    const valid=()=>current()&&!signal?.aborted&&(!owner||root.imageReadOwner?.()===owner);
    const check=()=>{if(!valid())throw Error();};
    check();
    if((scope.peer!==undefined&&scope.peer!==Boolean(peerCrop))||
       (peerCrop&&(target.path||scope.peer===true&&!owner)))throw Error();
    const key=origin&&SHA.test(origin.origin)?JSON.stringify([owner,origin.origin,item.version]):null;
    const read=ref=>{
      check();
      if(peerCrop)return peerCrop({...ref,...fields},signal);
      return scope.request(fields,signal,ref);
    };
    let reply;
    if(key&&renewals.has(key))reply=await read(await renewals.get(key));
    else try{reply=await read(target);}
    catch(error){
      if(![400,410].includes(error?.status)||error.code!=='reference_expired'||!target.ref||
         !key||!owner||origin.peer!==Boolean(peerCrop))throw error;
      check();
      const renew=async()=>{
        const source=peerCrop?peerCrop.source:new root.OrreryConversationSource.Source();
        const name=peerCrop?peerCrop.agentKey:origin.name;
        if(!source)throw error;
        const found=await root.OrreryConversationFilePin.lookupRecorded(source,name,origin,signal,valid);
        check();
        const id=found?.item.id||found?.item.ref;
        if(typeof id!=='string'||id===target.ref||!(peerCrop?/^[a-f0-9]{32}$/:/^[A-Za-z0-9_-]{32}$/).test(id))throw error;
        return {ref:id};
      };
      if(!renewals.has(key))renewals.set(key,renew());
      reply=await read(await renewals.get(key));
    }
    check();
    if(reply?.ok!==true||reply.kind!=='image-crop'||reply.mime!=='image/png'||!reply.data)throw Error();
    if(reply.image_version!==item.version||reply.orig_width!==item.origWidth||reply.orig_height!==item.origHeight)
      throw Object.assign(Error(),{code:'preview_changed'});
    return reply;
  }
  /* Single-pass SHA-256 verify + crop + upload for all staged image region notes.
     Returns {quotes, attachments} on success or {error} on failure. */
  async function prepareCropsForSend(notes,options={}){
    const {upload,stillOwnsDraft,signal,readOnly}=options;
    if(!Array.isArray(notes)||(!readOnly&&typeof upload!=='function')||typeof stillOwnsDraft!=='function'||!stillOwnsDraft()||signal?.aborted)
      return {error:'The original terminal changed. Draft kept.'};
    const items=[];
    const pdfInk=note=>root.OrreryPdfRegionNote?.inkFor?.(note?.pdfRegionProof);
    for(const note of notes){
      const pdf=pdfInk(note);
      if(pdf){
        if(note.path!==pdf.scope.filePath||note.text!==pdf.text)return {error:'PDF changed. Draft kept.'};
        items.push({note,item:pdf});continue;
      }
      if(!note||!Object.hasOwn(note,'imageRegionProof'))continue;
      const item=proofs.get(note.imageRegionProof);
      if(!item||item.stale||note.path!==item.scope.referenceLabel||note.text!==item.text)
        return {error:item?.stale?changed(item):kindOf(item)+' version changed or could not be verified. Draft kept.',
          imageFailure:Boolean(item&&!item.frame&&!item.range&&!item.ink?.shot)};
      items.push({note,item});
    }
    if(!items.length)return {quotes:notes,attachments:[]};
    const pastes=new Map();
    try{return await readAll(notes,items,pdfInk,pastes,options);}
    finally{for(const {bitmap} of pastes.values())bitmap.close();}
  }
  async function readAll(notes,items,pdfInk,pastes,{program,upload,stillOwnsDraft,signal,peerCrop,readOnly,pasteEntries}){
    const renewals=new Map(),prepared=[];
    // A local loop still carries its pin inside the stroke. Send the same
    // context crop as a restored pin, after the original attachment slots.
    const pins=new Map();
    for(const {item} of items){
      if(!item.scope.target?.pasted||!item.ink)continue;
      for(const {point,note} of item.ink.items){
        if(!point||!note?.trim())continue;
        const x=Math.max(0,Math.min(9999,Math.round(point[0]*10000/760)));
        const y=Math.max(0,Math.min(9999,Math.round(point[1]*item.origWidth*10000/(760*item.origHeight))));
        pins.set({comment:note,path:item.scope.referenceLabel},{...item,ink:null,box:[x,y,x+1,y+1]});
      }
    }
    let cropIndex=0,total=0;
    for(const note of [...notes,...pins.keys()]){
      const pdf=pdfInk(note);
      if(!pdf&&!pins.has(note)&&(!note||!Object.hasOwn(note,'imageRegionProof'))){prepared.push({note});continue;}
      if(!stillOwnsDraft()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
      const item=pdf||pins.get(note)||proofs.get(note.imageRegionProof);
      if(!item||item.stale)return {error:changed(item)};
      // A time-only selection carries no frame or upload.
      if(item.range){prepared.push({note});continue;}
      let reply,ink=item.ink;
      // Shared point notes are separate records. Number them on the sent
      // illustration without changing either the source strokes or the claim.
      const paste=item.scope.target?.pasted;
      if(paste&&ink&&!ink.items.some(a=>a.point)){
        const marks=[];
        for(const {item:pin,note:label} of items){
          if(pin.scope.target?.pasted?.id!==paste.id||pin.ink||!label.comment?.trim()||!pastedRegion(pin).point)continue;
          const [x,y]=pin.box;
          marks.push({point:[x*760/10000,y*760*pin.origHeight/(10000*pin.origWidth)],note:label.comment,pen:{type:0}});
        }
        ink={...ink,items:[...ink.items,...marks]};
      }
      try{
        const fields={image_version:item.version,box:item.box};
        if(pdf)reply=await root.OrreryInk.compose(pdf.ink);
        else if(item.scope.target?.pasted)reply=await root.OrreryPastedImage.crop(item,pastedRegion(item).pixels,pastes);
        else if(item.version==='still'&&item.ink?.shot)reply=await root.OrreryInk.compose(item.ink,item.ink.shot.png);
        else if(item.frame?.mesh)reply=await root.OrreryMesh.prepare(item,signal);
        else if(item.frame)reply=await root.OrreryVideoRegion.prepare(item,signal);
        else reply=await readCrop(item,fields,signal,peerCrop,renewals,stillOwnsDraft);
        if(!pdf&&!item.frame&&item.ink&&item.version!=='still'&&reply?.ok&&reply.data)
          reply=await root.OrreryInk.compose({items:ink.items},reply.data);
      }catch(error){
        if(error?.code==='preview_changed'){
          for(const entry of items)if(entry.item.key===item.key)markStale(entry.note.imageRegionProof);
          return {error:changed(item),imageFailure:!pdf&&!item.frame&&!item.ink?.shot};
        }
        if(!pdf&&!item.frame&&!item.ink?.shot)return readFailure(error);
        return {error:error?.message||kindOf(item)+' version changed or could not be verified. Draft kept.'};
      }
      if(!stillOwnsDraft()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
      if(reply?.ok!==true||reply.kind!=='image-crop'||reply.mime!=='image/png'||typeof reply.data!=='string'||!reply.data)
        return {error:'Could not prepare the image crop. Draft kept.'};
      if(++cropIndex>256||(total+=Math.ceil(reply.data.length*3/4))>50*1024*1024)
        return {error:'Image crops exceed the draft limit. Draft kept.'};
      let file;
      try{file=b64ToFile(reply.data,'orrery-image-crop-'+cropIndex+'.png');}
      catch(_){return {error:'Image crop is unreadable. Draft kept.',imageFailure:!pdf&&!item.frame};}
      if(peerCrop&&item.scope.target?.pasted&&file.size>=9*1024*1024)
        return {error:'Image crops for another computer must be under 9 MiB. Draft kept.'};
      const index=paste?pasteEntries?.findIndex(e=>e.pasteId===paste.id):-1;
      const sent=index>=0?{...note,path:'Image '+(index+1)}:note;
      prepared.push({note:sent,item,file,ink,reply:{orig_width:reply.orig_width,orig_height:reply.orig_height,pixels:reply.pixels}});
    }
    // A batch shares verified bytes and one ink claim, never upload receipts.
    let claim;
    const write=(save,current)=>writeCrops(prepared,program,save,
      ()=>stillOwnsDraft()&&current(),signal,peerCrop,
      ()=>claim??=Promise.resolve().then(()=>root.OrreryInk?.claim?.(items.map(({item})=>item.ink),undefined,'claim',pasteEntries)));
    return readOnly?{write}:write(upload,stillOwnsDraft);
  }
  async function writeCrops(prepared,program,upload,stillOwnsDraft,signal,peerCrop,claim){
    const isClaude=program==='claude',updated=[],attachments=[];
    for(const {note,item,file,ink,reply} of prepared){
      if(!file){updated.push(note);continue;}
      if(!stillOwnsDraft()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
      let paths;
      try{
        paths=await upload([{name:file.name,kind:'image',extension:'png',file}]);
      }catch(error){
        return {error:error?.message||'Could not save the image crop. Draft kept.'};
      }
      if(!Array.isArray(paths)||paths.length!==1||!(peerCrop&&/^\/[^\x00-\x1f]+\/\.orrery-input-images\/[a-f0-9]{32}\.png$/u.test(paths[0]))&&!/^\.\/\.orrery-input-images\/[a-f0-9]{32}\.png$/u.test(paths[0]))
        return {error:'Unexpected image crop receipt. Draft kept.'};
      if(!stillOwnsDraft()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
      attachments.push(paths[0]);
      const receipt=program?(isClaude?'@':'')+paths[0]:paths[0].split('/').pop();
      const next=item.frame?{heading:note.heading,text:item.text+' Frame: '+receipt+'.'}:
        item.ink?{heading:note.heading,text:item.text+' · '+receipt}:
        wording(item.box,reply.orig_width||item.origWidth,reply.orig_height||item.origHeight,item.version,receipt,reply.pixels);
      const point=item.scope.target?.pasted&&!item.ink&&pastedRegion(item).point;
      if(point){
        next.heading='Image point · '+point.join(',')+' px';
        next.text=next.text.replace('; oriented','; point x,y='+point.join(',')+'; oriented');
      }
      updated.push({...note,heading:next.heading,text:next.text,...(ink?{comment:root.OrreryInk.instruction(ink,note.comment)}:{}),...(!program?{cropPath:paths[0]}:{})});
    }
    try{
      if(!stillOwnsDraft()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
      const inkTicket=await claim();
      if(!stillOwnsDraft()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
      return {quotes:updated,attachments,inkTicket};
    }
    catch(error){return {error:error.message};}

  }
  function markSent(notes){
    if(!Array.isArray(notes))return;
    for(const note of notes){const num=note?.imageRegionProof&&proofs.get(note.imageRegionProof)?.number;if(num)sent.add(num);}
  }

  function mount({paper,body,image,source,ref,data,draftKey,filePath,isCurrent,stage,onToggle=()=>{},video=null,mesh=null}={}){
    const still=video||mesh;
    const h=helpers();
    if(!h||!body||!image||!paper&&!ref?.pasted&&typeof source?.imageRegion!=='function'||typeof isCurrent!=='function'||typeof stage!=='function')return null;
    const target=paper?{path:filePath}:still?.target||(ref?.pasted?{pasted:ref.pasted}:targetOf(ref));
    const version=paper?'still':still?.version||(typeof data?.image_version==='string'&&SHA.test(data.image_version)?data.image_version:null);
    const origW=Number.isInteger(data?.orig_width)&&data.orig_width>0?data.orig_width:data?.width;
    const origH=Number.isInteger(data?.orig_height)&&data.orig_height>0?data.orig_height:data?.height;
    if(!target||!version||!origW||!origH||data?.animated===true)return null;
    const label=typeof filePath==='string'&&filePath?filePath:(data?.label||ref?.label||'image.png');
    const doc=body.ownerDocument,el=(tag,cls)=>{const node=doc.createElement(tag);node.className=cls;return node;};
    const button=(cls,text)=>{const node=el('button','cockpit-control conversation-action '+cls);node.type='button';node.textContent=text;return node;};
    const icon=(cls,name,title)=>{
      const node=button(cls,'');node.setAttribute('aria-label',title);node.title=title;
      const svg=root.OrreryIcons?.markup(name);if(svg)node.innerHTML=svg;else node.textContent=title;return node;
    };
    const surface=el('div','conversation-pdf-region-surface conversation-image-region-surface');
    const notesLayer=el('div','conversation-pdf-region-marks');notesLayer.setAttribute('aria-hidden','false');
    const marksLayer=el('div','conversation-pdf-region-marks');marksLayer.setAttribute('aria-hidden','true');
    image.replaceWith(surface);surface.append(image,notesLayer,marksLayer);
    surface.style.aspectRatio=origW+' / '+origH;
    if(video)image.addEventListener('load',()=>{surface.style.aspectRatio=image.naturalWidth+' / '+image.naturalHeight;});

    const status=el('p','conversation-pdf-region-status conversation-image-region-status');status.setAttribute('role','status');
    const said=el('p','conversation-pdf-region-said');said.setAttribute('role','status');
    const popup=el('section','conversation-pdf-region-editor');
    popup.setAttribute('role','group');popup.setAttribute('aria-label','Note for the image area');
    popup.hidden=true;popup.style.visibility='hidden';
    const comment=el('textarea','conversation-reply-edit');
    comment.setAttribute('aria-label','Instruction for the image area');
    comment.placeholder='Add a comment…';comment.rows=1;comment.maxLength=4096;
    const cancel=icon('conversation-pdf-region-cancel-note','close','Cancel');
    const drop=button('conversation-pdf-region-remove-note','Remove');drop.hidden=true;
    const add=icon('conversation-pdf-region-add',video?'pin':'send','Add note');add.disabled=true;

    const floatBar=el('div','conversation-pdf-region-float conversation-image-region-float');
    const scaleBox=el('div','conversation-pdf-region-scale');
    const smaller=button('conversation-pdf-region-zoom','−');smaller.setAttribute('aria-label','Zoom out');
    const fit=button('conversation-pdf-region-zoom','100%');fit.setAttribute('aria-label','Reset zoom');fit.title='Reset zoom';
    const larger=button('conversation-pdf-region-zoom','+');larger.setAttribute('aria-label','Zoom in');
    scaleBox.append(smaller,fit,larger);floatBar.append(scaleBox);floatBar.hidden=true;
    body.prepend(status);body.append(popup,said,floatBar);

    let disposed=false,active=false,drag=null,selected=null,saving=false,placement=0,zoom=1,baseW=null,fading=0,written='';
    const layout=new root.AbortController();
    const scope={
      referenceLabel:label,target,version,key:draftKey,
      origin:root.OrreryConversationFilePin?.origin?.(ref),peer:Boolean(source?.peerPdf?.()),owner:root.imageReadOwner?.(),
      current:()=>!disposed&&body.isConnected&&isCurrent()===true,
      request:mesh?.verify||((fields,signal,grant=target)=>source.imageRegion({...grant,...fields},{signal})),
    };
    const commentTools=root.OrreryCommentTools.attach({
      box:popup,textarea:comment,buttons:[drop,cancel,add],signal:layout.signal,
      onChange:()=>{planPopup();if(root.pinDeck?.enabled())queueMicrotask(()=>{if(commentTools.changed())keepDraft();});},
      onError:message=>{status.textContent=message;root.showToast?.(message,true);},
      mayEdit:()=>!saving&&Boolean(selected||video)&&scope.current(),
    });
    const mine=()=>staged.map((note,index)=>({note,index,item:proofs.get(note.imageRegionProof)}))
      .filter(({item})=>item?.key===draftKey&&item.scope.referenceLabel===label);
    // Rebind notes left open when this image was closed; mark stale immediately if file changed.
    function adoptNotes(){
      let changed=false;
      for(const {note,item} of mine()){
        if(item.scope.origin&&item.scope.origin.origin!==scope.origin?.origin||
           item.scope.owner&&item.scope.owner!==scope.owner)continue;
        if(item.scope!==scope){
          const stale=Boolean(item.stale||item.version!==version);
          if(stale!==Boolean(item.stale))changed=true;
          proofs.set(note.imageRegionProof,{...item,scope,stale});
        }else if(item.version!==version&&!item.stale){
          proofs.set(note.imageRegionProof,{...item,stale:true});changed=true;
        }
      }
      if(changed)composer?.repaint?.();
    }
    const pending=()=>!popup.hidden&&(comment.value!==written||commentTools.changed());
    const flash=text=>{said.textContent=text;root.clearTimeout(fading);fading=root.setTimeout(()=>{said.textContent='';},4000);};
    const staleHint=()=>{
      const stale=mine().filter(({item})=>item.version!==version||item.stale).map(({index})=>index+1);
      if(stale.length)return (mesh?'The model':video?'The video':'The image')+' changed. '+(stale.length===1?'Note '+stale[0]+' belongs':'Notes '+stale.join(', ')+' belong')+' to an earlier version.';
      return active&&!still&&!paper?'Drag around an area of the image to add a note.':'';
    };
    const updateStatus=()=>{if(!disposed)status.textContent=staleHint();};
    function drawBox(layer,box,number,onOpen){
      const mark=el('div','conversation-pdf-region-marker');
      Object.assign(mark.style,{left:box[0]/100+'%',top:box[1]/100+'%',width:(box[2]-box[0])/100+'%',height:(box[3]-box[1])/100+'%'});
      layer.append(mark);
      if(!number)return;
      const tag=el(onOpen?'button':'span','conversation-pdf-region-tag');tag.textContent=String(number);
      Object.assign(tag.style,{left:box[2]/100+'%',top:box[1]/100+'%'});
      if(onOpen){
        tag.type='button';tag.setAttribute('aria-label','Open image note '+number);
        tag.addEventListener('pointerdown',event=>event.stopPropagation());
        tag.addEventListener('click',event=>{event.stopPropagation();onOpen();});
      }
      layer.append(tag);
    }
    function paintNotes(){
      notesLayer.replaceChildren();
      const entries=mine().filter(({item})=>(video||!item.ink)&&item.version===version&&!item.stale);
      still?.pins(entries,openMine);
      if(mesh)return;
      for(const {note,index,item} of entries)
        if(!item.ink&&(!video||item.frame&&video.matches(item.frame)))drawBox(notesLayer,item.box,index+1,()=>openMine(note.imageRegionProof));
    }
    function paint(){
      marksLayer.replaceChildren();
      const box=drag?.box||(!selected?.inkEdit&&!selected?.proof?selected?.box:null);
      if(mesh){mesh.pending(Boolean(box),staged.length+1);return;}
      if(box)drawBox(marksLayer,box,selected&&!selected.proof?staged.length+1:0);
    }
    function resetSelection(canceled=false){
      commentTools.releaseVoice();
      commentTools.clearNew(canceled,Boolean(selected?.proof));
      drag=selected=null;paint();popup.hidden=!video;popup.style.visibility=video?'visible':'hidden';
      if(video){cancel.hidden=true;comment.blur();}
      comment.value=written='';comment.readOnly=false;add.disabled=!video;drop.hidden=true;
    }
    function positionPopup(){
      placement=0;
      if(video){cancel.hidden=!selected;popup.style.visibility='visible';return;}
      if(popup.hidden||!selected)return;
      const viewport=root.visualViewport,raw=body.getBoundingClientRect();
      const left=viewport?.offsetLeft??0,top=viewport?.offsetTop??0;
      const clip={
        left:Math.max(left+4,raw.left),top:Math.max(top+4,raw.top),
        right:Math.min(raw.right,left+(viewport?.width??root.innerWidth)-4),
        bottom:Math.min(raw.bottom,top+(viewport?.height??root.innerHeight)-4),
      };
      if(clip.right-clip.left<100){popup.style.visibility='hidden';return;}
      const anchor=selected.inkEdit?body.querySelector('.conversation-ink-layer')||image:image;
      // Leave the diameter label above the rim clear by placing the editor below.
      commentTools.place(clip,h.regionAnchor(h.rectOf(anchor),clip,selected.box),
        !selected.inkEdit&&!!mesh?.frame()?.bore);
    }
    const planPopup=()=>{if(!placement&&!popup.hidden)placement=root.requestAnimationFrame(positionPopup);};
    function openPopup(text='',focus=true,attachments=[]){
      comment.value=written=text;drop.hidden=!selected?.proof;add.disabled=false;
      commentTools.load(attachments);
      popup.hidden=false;positionPopup();
      if(focus&&popup.style.visibility==='visible')comment.focus({preventScroll:true});
    }
    function openMine(proof){
      const found=mine().find(({note})=>note.imageRegionProof===proof);
      if(!found||!scope.current()||saving)return false;
      if(pending()){status.textContent='Add or cancel this note before opening another.';return true;}
      resetSelection();
      if(found.item.version!==version||found.item.stale){
        status.textContent=kindOf(found.item)+' changed. Remove note '+(found.index+1)+' or draw a new area.';return true;
      }
      if(still)ink?.show(false);
      if(found.item.ink){
        still?.show(found.item.frame);
        if(!active||still)setActive(true);
        if(paper)ink.openShot(found.item.ink.shot);else ink?.mode(true);return true;
      }
      if(found.item.range){
        if(active)setActive(false);
        video.showRange(found.item.range);
        selected={range:found.item.range,proof};
        openPopup(found.note.comment||'',true,found.note.attachments||[]);return true;
      }
      still?.show(found.item.frame);
      if(!active||still)setActive(true);
      paintNotes();
      selected={box:found.item.box,proof};
      const top=surface.offsetTop+surface.offsetHeight*found.item.box[1]/h.SCALE;
      if(!mesh&&(top<body.scrollTop+80||top>body.scrollTop+body.clientHeight-40))body.scrollTop=Math.max(0,top-body.clientHeight/3);
      openPopup(found.note.comment||'',true,found.note.attachments||[]);return true;
    }
    function setZoom(next){
      if(mesh)return;
      const frac=body.scrollHeight?body.scrollTop/body.scrollHeight:0;
      if(next===1){
        baseW=null;surface.style.width=video?.displayWidth||'';surface.style.maxWidth='100%';
      }else{
        if(baseW===null){
          const shown=image.getBoundingClientRect().width,inner=Math.max(0,body.clientWidth-24);
          baseW=shown>0?shown:(inner>0?Math.min(origW,inner):origW);
        }
        surface.style.width=Math.max(1,Math.round(baseW*next))+'px';
        surface.style.maxWidth='none';
      }
      zoom=next;
      smaller.disabled=zoom<=ZOOM_LEVELS[0];larger.disabled=zoom>=ZOOM_LEVELS.at(-1);
      fit.textContent=Math.round(zoom*100)+'%';
      body.scrollTop=frac*body.scrollHeight;planPopup();
    }
    const savedAttrs=['title','role','aria-label','tabindex'].map(name=>[name,image.getAttribute(name)]);
    function setActive(value){
      active=Boolean(value);
      if(video&&ink){
        ink.clear();
        const f=video.frame();
        if(active)ink.bind(surface,1,760*(f.height||origH)/(f.width||origW));
      }
      ink?.show(active);
      surface.classList.toggle('conversation-pdf-region-drawing',active);
      for(const [name,val] of savedAttrs){
        if(active)image.removeAttribute(name);
        else if(val!==null)image.setAttribute(name,val);
      }
      floatBar.hidden=!active||Boolean(mesh||paper||video);
      onToggle(active);
      if(video){surface.hidden=!active;paintNotes();}
      setZoom(1);if(!active)resetSelection(true);
      updateStatus();
    }
    function sync(){
      ink?.sync();
      if(selected?.inkEdit&&!mine().some(({item})=>item.ink))resetSelection();
      const number=selected?.proof?proofs.get(selected.proof)?.number:null;
      if(number&&!proofOf(number)){
        if(sent.has(number)&&pending()){
          selected={box:selected.box,range:selected.range};written='';drop.hidden=true;
          status.textContent='The earlier text was sent. Add keeps this as a new note.';
        }else resetSelection();
      }
      paintNotes();paint();updateStatus();
    }

    surface.addEventListener('pointerdown',event=>{
      if(mesh||!active||saving||!scope.current()||drag||event.button!==0||event.isPrimary===false)return;
      if(pending()){event.preventDefault();status.textContent='Add or cancel this note before making another selection.';return;}
      const from=h.point(h.rectOf(image),event.clientX,event.clientY);if(!from)return;
      event.preventDefault();resetSelection();
      try{surface.setPointerCapture(event.pointerId);}catch(_){return;}
      drag={id:event.pointerId,from,box:null,x:event.clientX,y:event.clientY};
    },{signal:layout.signal});
    surface.addEventListener('pointermove',event=>{
      if(drag?.id!==event.pointerId)return;
      const r=body.getBoundingClientRect(),edge=28;
      if(event.clientY<r.top+edge)body.scrollTop-=14;else if(event.clientY>r.bottom-edge)body.scrollTop+=14;
      const to=h.point(h.rectOf(image),event.clientX,event.clientY);if(to)drag.box=h.area(drag.from,to);
      paint();
    },{signal:layout.signal});
    surface.addEventListener('pointerup',event=>{
      if(drag?.id!==event.pointerId)return;
      const to=h.point(h.rectOf(image),event.clientX,event.clientY);if(to)drag.box=h.area(drag.from,to);
      const {box,x,y}=drag,click=Math.hypot(event.clientX-x,event.clientY-y)<4;
      drag=null;if(click||!box){paint();return;}
      selected={box};paint();openPopup();keepDraft();
    },{signal:layout.signal});
    const abortDrag=event=>{if(drag?.id===event.pointerId)resetSelection();};
    surface.addEventListener('pointercancel',abortDrag,{signal:layout.signal});
    surface.addEventListener('lostpointercapture',abortDrag,{signal:layout.signal});

    const describe=box=>selected.range?video.describeRange(selected.range):still?still.describe(box):wording(box,origW,origH,version);
    function remember(proof,box,text,thumbnail){
      proofs.set(proof,{scope,version,text,box,thumbnail,origWidth:video?image.naturalWidth:origW,origHeight:video?image.naturalHeight:origH,key:draftKey,
        number:++noteNumber,stale:false,...(selected.range?{range:selected.range}:still?{frame:still.frame(),thumbnail:still.frame().thumbnail}:{})});
    }
    function miniature(){
      if(still||paper)return;
      try{
        const canvas=document.createElement('canvas');
        const scale=Math.min(1,320/origW,200/origH);
        canvas.width=Math.max(1,origW*scale);canvas.height=Math.max(1,origH*scale);
        canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);
        return canvas.toDataURL('image/png');
      }catch(_){}
    }
    function beginVideoNote(){
      if(video&&!selected){
        const note=video.note();
        if(note){selected={range:note.range};cancel.hidden=false;}
        else comment.blur();
      }
    }
    function keepDraft(){
      if(video&&(comment.value||commentTools.changed()))beginVideoNote();
      if(selected?.inkEdit)return saveInk();
      if(!root.pinDeck?.enabled()||!selected||selected.lost||saving||popup.hidden||!scope.current())return;
      const attached=commentTools.entries(),instruction=comment.value;
      if(selected.proof){
        if(composer?.setComment(selected.proof,instruction,attached)!==true)return;
      }else{
        const {box}=selected,{heading,text}=describe(box),proof=Object.freeze({});
        const thumbnail=miniature();
        remember(proof,box,text,thumbnail);
        if(!stage({heading,text,comment:instruction,imageRegionProof:proof,attachments:attached}))return;
        selected.proof=proof;drop.hidden=false;paint();
      }
      written=instruction;
      if(commentTools.changed())commentTools.load(attached);
    }
    comment.addEventListener('input',()=>{planPopup();keepDraft();},{signal:layout.signal});
    cancel.addEventListener('click',()=>{resetSelection(true);updateStatus();},{signal:layout.signal});
    drop.addEventListener('click',()=>{const proof=selected?.proof;if(!proof)return;resetSelection();composer?.remove(proof);flash('Note removed.');},{signal:layout.signal});
    async function addNote(){
      if(commentTools.finishVoice(add))return;
      beginVideoNote();
      if(saving||!selected||!scope.current())return;
      if(selected.inkEdit){if(saveInk()){commentTools.take();resetSelection();}return;}
      const instruction=comment.value,attached=commentTools.entries();
      if(new TextEncoder().encode(instruction).length>4096){status.textContent='The instruction is too long. Shorten it before adding this note.';return;}
      if(!instruction.trim()&&!attached.length){status.textContent='Write a comment first.';comment.focus({preventScroll:true});return;}
      if(selected.proof){
        if(composer?.setComment(selected.proof,instruction,attached)!==true)return;
        commentTools.take();resetSelection();flash('Note updated.');return;
      }
      const box=selected.box;saving=true;add.disabled=true;comment.readOnly=true;
      const check=video||target.pasted?{ok:scope.current()}:await verifyOne(scope,version,()=>!disposed&&selected?.box===box&&comment.value===instruction);
      saving=false;comment.readOnly=false;add.disabled=!selected;
      if(disposed||selected?.box!==box)return;
      if(!check.ok){
        if(check.changed){for(const {note} of mine())markStale(note.imageRegionProof);status.textContent=(mesh?'The model':'The image')+' changed. Reopen it before adding a note.';}
        else status.textContent=(mesh?'The model':'The image')+' version could not be checked. Reopen it before adding a note.';
        return;
      }
      const {heading,text}=describe(box),imageRegionProof=Object.freeze({});
      remember(imageRegionProof,box,text);
      if(stage({heading,text,comment:instruction,imageRegionProof,...(attached.length?{attachments:attached}:{})})!==true){proofs.delete(imageRegionProof);return;}
      commentTools.take();
      resetSelection();flash('Added to the Composer. Draw more, then send them together.');
    }
    add.addEventListener('click',()=>{void addNote();},{signal:layout.signal});
    popup.addEventListener('keydown',event=>{
      if(event.key==='Enter'&&event.target===comment&&!event.shiftKey&&!event.isComposing&&event.keyCode!==229){event.preventDefault();add.click();return;}
      if(event.key==='Escape'){event.stopPropagation();if(event.isComposing||event.keyCode===229)return;event.preventDefault();resetSelection(true);updateStatus();}
    },{signal:layout.signal});
    for(const type of ['pointerdown','mousedown','keydown','keyup'])
      floatBar.addEventListener(type,event=>{if(event.key!=='Escape')event.stopPropagation();},{signal:layout.signal});
    smaller.addEventListener('click',()=>setZoom(ZOOM_LEVELS.findLast(v=>v<zoom)??zoom),{signal:layout.signal});
    larger.addEventListener('click',()=>setZoom(ZOOM_LEVELS.find(v=>v>zoom)??zoom),{signal:layout.signal});
    fit.addEventListener('click',()=>setZoom(1),{signal:layout.signal});
    doc.addEventListener('scroll',planPopup,{capture:true,passive:true,signal:layout.signal});
    root.addEventListener('resize',planPopup,{signal:layout.signal});
    root.visualViewport?.addEventListener('resize',planPopup,{signal:layout.signal});
    root.visualViewport?.addEventListener('scroll',planPopup,{signal:layout.signal});

    const full=[0,0,10000,10000];
    const ink=root.OrreryInk?.mount({
      paper,host:body.parentElement,scroller:body,signal:layout.signal,proofs,field:'imageRegionProof',mine,
      share:()=>!target.pasted&&!paper&&!still&&!source.peerPdf?.()&&{target:{...target,version},current:scope.current},
      stage:note=>stage(still?{...note,...still.describe(full)}:note),
      current:item=>item.version===scope.version&&!item.stale&&(!still||item.frame.id===still.frame()?.id),composer:()=>composer,
      onMode:mesh?enabled=>{
        ink.clear();
        mesh.inkMode(enabled,(node,height)=>ink.bind(node,1,height));
      }:undefined,
      ready(){if(!scope.current()||saving||pending())return false;if(selected)resetSelection();return true;},
      zoom:r=>paper?paper.zoom(r):setZoom(Math.max(.5,Math.min(3,zoom*r))),
      create(page,text){
        const proof=Object.freeze({});
        if(still){
          const frame=still.frame();
          proofs.set(proof,{scope,version,text:still.describe(full).text,box:full,frame,thumbnail:frame.thumbnail,
            origWidth:frame.width||origW,origHeight:frame.height||origH,key:draftKey,number:++noteNumber});
        }else proofs.set(proof,{scope,version,text,box:full,thumbnail:miniature(),origWidth:origW,origHeight:origH,key:draftKey,number:++noteNumber});
        return proof;
      },
      edit(page,box,text,files,inkEdit){selected={box,inkEdit};openPopup(text,true,files);},
    });
    function saveInk(){
      if(!scope.current()||saving)return false;
      const files=commentTools.entries();
      if(!selected.inkEdit(comment.value,files))return false;
      written=comment.value;
      if(commentTools.changed())commentTools.load(files);
      return true;
    }
    if(paper)surface.className='ink-still';else if(!still)ink?.bind(surface,1,760*origH/origW);
    const view={sync,open:openMine,key:draftKey,current:()=>scope.current()};
    if(mesh)surface.style.cssText='width:100%;height:100%;display:block;border:0';
    if(video)surface.hidden=true;
    views.add(view);adoptNotes();ink?.sync();setZoom(1);paintNotes();updateStatus();
    return Object.freeze({
      dockVideo(controls){
        resetSelection();
        comment.setAttribute('aria-label','Video comment');
        controls.dock(popup,add.parentElement);
        comment.addEventListener('focus',beginVideoNote,{signal:layout.signal});
      },
      exitInk(){ink?.show(false);ink?.show(active);},
      dismiss(){
        if(saving||pending()){flash('Add or cancel this note first.');return false;}
        if(selected)resetSelection();
        return true;
      },
      selectRange(range){
        if(!video||active||!scope.current()||saving||pending())return;
        resetSelection();selected={range};openPopup();keepDraft();
      },
      select(box){
        if(!mesh||!active||!scope.current()||saving||pending())return;
        selected={box};paint();openPopup();keepDraft();
      },
      toggle(next=!active,draw=false){
        if(still&&(saving||pending())){flash('Add or cancel this note first.');return active;}
        setActive(next);
        if(draw)ink?.mode(true);
        return active;
      },
      canResume:()=>!commentTools.finishVoice(),
      isActive:()=>active,
      sync,
      releaseVoice:()=>commentTools.releaseVoice(),
      dispose(){
        disposed=true;paper?.dispose();views.delete(view);commentTools.releaseVoice();commentTools.clearNew();layout.abort();
        if(placement)root.cancelAnimationFrame(placement);root.clearTimeout(fading);
        for(const node of [status,popup,said,floatBar])node.remove();
      },
    });
  }

  function snapshot(proof){
    const item=proofs.get(proof);
    if(!item)return null;
    const {scope,number,...saved}=item;
    return {...saved,origin:scope.origin,owner:scope.owner,peer:scope.peer,target:scope.target,referenceLabel:scope.referenceLabel,filePath:scope.filePath};
  }
  function restore(saved){
    const proof=Object.freeze({});
    const scope={referenceLabel:saved.referenceLabel,filePath:saved.filePath,
      target:saved.target,origin:saved.origin,owner:saved.owner,peer:saved.peer,version:saved.version,current:()=>false,
      request:(fields,signal,grant=saved.target)=>{
        if(saved.peer)throw Error('Original computer unavailable.');
        const source=new root.OrreryConversationSource.Source();
        if(saved.frame?.mesh)return root.OrreryMesh.verify(source,saved.target,signal);
        return source.imageRegion({...grant,...fields},{signal});
      }};
    proofs.set(proof,{...saved,scope,number:++noteNumber});
    return proof;
  }
  const inkFor=proof=>proofs.get(proof)?.ink?proofs.get(proof):null;
  function documentInk({host,view,path,grab,feedback,stage,isCurrent,onToggle}){
    if(!root.OrreryInk||!path)return null;
    const paper=root.OrreryInk.paper(host,view,grab,feedback);
    return mount({paper,body:paper.body,image:paper.image,filePath:path,data:{width:1,height:1},
      draftKey:'paper:'+path,stage,isCurrent,onToggle});
  }
  root.OrreryImageRegionNote=Object.freeze({documentInk,inkFor,snapshot,restore,
    mount,documentToken,openFor,syncNotes,openNote,isStale,prepareCropsForSend,markSent,wording,pixelsOf,
  });
})(typeof window==='undefined'?globalThis:window);
