/* A reference stays browser-local beside the original composer until Send. */
(function(root){
  'use strict';
  function parse(text){
    if(typeof text!=='string'||!text.startsWith('Reference: '))return null;
    const lines=text.replace(/\r\n?/g,'\n').split('\n');
    // Mobile sends a single-line header with a JSON-escaped quote; its reply may contain newlines.
    const oneLine=/^Reference: (.+?) \| Recorded message: (\S+) \| Quote: ("(?:[^"\\\x00-\x1f]|\\.)*") \| Reply:(?: (.*))?$/.exec(lines[0]);
    const fields=(oneLine?oneLine[1]:lines[0].slice(11)).split(' · '),[agent,role,ts]=fields;
    const id=oneLine?oneLine[2]:/^Recorded message: (\S+)$/.exec(lines[1]||'')?.[1];
    if(!id||!agent||agent.trim()!==agent||!/^\S+$/.test(role||'')||fields.length<2||fields.length>3)return null;
    if(ts!==undefined&&(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(ts)||!Number.isFinite(Date.parse(ts))))return null;
    let quote,reply;
    if(oneLine){
      try{quote=JSON.parse(oneLine[3]);}catch(_){return null;}
      reply=[oneLine[4]??'',...lines.slice(1)].join('\n');
    }else{
      let end=2;
      while(lines[end]?.startsWith('> '))end++;
      if(end===2||lines[end]!=='')return null;
      quote=lines.slice(2,end).map(line=>line.slice(2)).join('\n');
      reply=lines.slice(end+1).join('\n');
    }
    return quote.trim()&&reply.trim()?{agent,role,ts,id,quote,reply}:null;
  }
  // Several quotes repeat the single-quote block and end with a Message: line. An
  // older Reader still shows the first quote as a card and the rest as text.
  const MESSAGE_LINE='Message:';
  const block=/^(Reference: [^\n]+\nRecorded message: \S+\n(?:> [^\n]*\n)+)\n/;
  function sections(text){
    let rest=String(text||'').replace(/\r\n?/g,'\n')+'\n\n';const quotes=[];
    for(let match;(match=block.exec(rest));){
      const found=parse(match[1]+'\nx');if(!found)return null;
      rest=rest.slice(match[0].length);
      const next=rest.search(/(?:^|\n\n)(?:Reference: [^\n]+\nRecorded message: \S+\n> |Message:(?:\n|$))/);
      // Comments sent without a message end the text.
      const last=next<0;
      const {agent,role,ts,id,quote}=found,label='Comment on quote '+(quotes.length+1)+':\n';
      const note=(last?rest:rest.slice(0,next)).trim();
      const labelled=note.startsWith(label);
      if(last&&note&&!labelled)return null;
      quotes.push({agent,role,ts,id,quote,note:labelled?note.slice(label.length):note,...(labelled?{labelled}:{})});
      if(last)return quotes.some(item=>item.labelled)?{quotes,message:''}:null;
      rest=rest.slice(next).replace(/^\n+/,'');
    }
    // One quote takes this form only with a comment.
    return (quotes.length>1||quotes[0]?.labelled)&&/^Message:(?:\n|$)/.test(rest)?{quotes,message:rest.slice(MESSAGE_LINE.length+1,-2)}:null;
  }
  const normalize=value=>String(value||'').replace(/\s+/gu,' ').trim();
  function matches(sentText,recordText){
    const sent=parse(sentText),record=parse(recordText);
    if(!sent||!record)return false;
    // The reference header's timestamp is decorative: Antigravity writes the
    // turn time there, while the composer kept the quoted message's time.
    // The quoted message id, sender, role, quote and reply identify the send.
    if(sent.agent!==record.agent||sent.id!==record.id||sent.role!==record.role)return false;
    if(normalize(sent.quote)!==normalize(record.quote))return false;
    const several=sections(sentText),recorded=sections(recordText);
    if(several||recorded)return Boolean(several&&recorded)&&several.quotes.length===recorded.quotes.length&&
      normalize(several.message)===normalize(recorded.message)&&several.quotes.every((item,index)=>
        ['agent','id','role','quote','note'].every(key=>normalize(item[key])===normalize(recorded.quotes[index][key])));
    return normalize(sent.reply)===normalize(record.reply);
  }
  // Reader keeps 64 Ki characters per record and twice that for a text attachment.
  const INLINE_CHARS=65536,ATTACHED_CHARS=131072,MAX_QUOTES=256;
  const BUNDLE_DRAFT_BYTES=2*1024*1024,encoder=new TextEncoder();
  const textBytes=value=>typeof value==='string'?encoder.encode(value).length:0;
  const estimatedRef=entry=>entry?.ref||entry?.path||
    ('./.orrery-input-'+(entry?.kind==='image'?'images':'files')+'/'+'0'.repeat(32)+(entry?.extension?'.'+entry.extension:''));
  const attachmentBytes=list=>Array.isArray(list)?list.reduce((n,e)=>n+textBytes(e?.name)+textBytes(estimatedRef(e))+8,0):0;
  const noteBytes=note=>textBytes(note.path)+textBytes(note.heading)+textBytes(note.text)+textBytes(note.around)+textBytes(note.comment)+attachmentBytes(note.attachments);
  // A read/write transaction compares the previous revision before replacing a draft.
  // File objects are structured-cloned by IndexedDB. Never persist blob URLs or pane handles.
  let database;
  // Keep immutable video stills outside the record edited on each keystroke.
  // Array keys cannot collide with the existing string draft identities.
  function saveFrames(table,key,previous,next){
    const ids=draft=>new Set((draft?.notes||[]).map(n=>n.image?.frame?.id).filter(Boolean));
    const old=ids(previous),keep=ids(next);
    for(const id of old)if(!keep.has(id))table.delete([key,id]);
    if(!keep.size)return next;
    const notes=next.notes.map(note=>{
      const frame=note.image?.frame;
      if(!frame?.id)return note;
      if(!old.has(frame.id)){
        table.put(frame,[key,frame.id]);
        old.add(frame.id);
      }
      return {...note,image:{...note.image,thumbnail:undefined,frame:{id:frame.id}}};
    });
    return {...next,notes};
  }
  // Immutable pasted originals share the note revision transaction.
  function savePastes(table,key,previous,next){
    const ids=draft=>new Set((draft?.notes||[]).map(n=>n.image?.target?.pasted?.id).filter(Boolean));
    const old=ids(previous),keep=ids(next);
    for(const id of old)if(!keep.has(id))table.delete([key,'paste',id]);
    if(!keep.size)return next;
    return {...next,notes:next.notes.map(note=>{
      const image=note.image,p=image?.target?.pasted;
      if(!p)return note;
      if(!old.has(p.id)&&p.file){table.put(p.file,[key,'paste',p.id]);old.add(p.id);}
      return {...note,image:{...image,target:{pasted:{...p,file:undefined}}}};
    })};
  }
  function loadFrames(table,key,draft){
    const originals=new Map();
    for(const {image} of draft?.notes||[]){
      const p=image?.target?.pasted;
      if(!p)continue;
      if(!originals.has(p.id))originals.set(p.id,table.get([key,'paste',p.id]));
      originals.get(p.id).addEventListener('success',event=>{p.file=event.target.result;});
    }
    for(const {image} of draft?.notes||[]){
      if(!image?.frame?.id)continue;
      const read=table.get([key,image.frame.id]);
      read.onsuccess=()=>{
        if(!read.result){image.stale=true;return;}
        image.frame=read.result;image.thumbnail=read.result.thumbnail;
      };
    }
  }
  function storePins(key,revision,next){
    database??=new Promise((resolve,reject)=>{
      const request=indexedDB.open('orrery.desktop.pins.v1',1);
      request.onupgradeneeded=()=>request.result.createObjectStore('drafts');
      request.onerror=request.onblocked=()=>reject(Error('Draft storage unavailable'));
      request.onsuccess=()=>resolve(request.result);
    }).catch(error=>{database=null;throw error;});
    return database.then(db=>new Promise((resolve,reject)=>{
      const tx=db.transaction('drafts',next===undefined?'readonly':'readwrite');
      const table=tx.objectStore('drafts'),read=table.get(key);
      let conflict=false;
      read.onsuccess=()=>{
        if(next===undefined)return loadFrames(table,key,read.result);
        if((read.result?.revision??null)!==revision){conflict=true;tx.abort();return;}
        const stored=saveFrames(table,key,read.result,savePastes(table,key,read.result,next));
        if(stored)table.put(stored,key);else table.delete(key);
      };
      tx.oncomplete=()=>resolve(read.result);
      tx.onabort=()=>reject(Error(conflict?'Draft changed in another window. Reload before editing.':'Draft not saved. Check device storage.'));
    }));
  }
  function pinDeck({host,input,attachments,identity,windowOwner,session,getTarget,onError,refreshPrompt,persistPrompt,draftRevision,accepted}){
    let key,record={revision:null},pending=false,collapsed=false,restoring=false,queue=Promise.resolve(),generation=0;
    let sending=false,windowAtOpen,restoreFailed=false;
    // Keep the original comparison revision even when another window won the write.
    const unsaved=new Map();
    function toggle(){
      if(pending||reader.pinBusy())return;
      collapsed=!collapsed;
      save();
    }
    const button=(name,text,action)=>{
      const b=document.createElement('button');b.type='button';b.title=name;b.setAttribute('aria-label',name);
      b.textContent=text;b.onclick=action;return b;
    };
    const fold=button('Collapse','',toggle);
    const trash=button('Discard draft','',()=>{
      if(!sending&&root.confirm('Discard this draft and all its pins?')){
        root.OrreryInk?.discard?.(reader.notes);
        reader.clear();
      }
    });
    const resume=button('Return to draft','Return to draft',()=>{
      if(!pending||sending||key!==identity())return;
      if(root.confirm('Check the terminal first. If the message did not arrive, return it to drafts?')){
        pending=false;save();
      }
    });
    resume.className='pin-restore';
    const header=document.createElement('div'),caption=document.createElement('strong');
    header.className='pin-head';const hint=document.createElement('span');hint.className='pin-hint';
    header.append(caption,hint,trash,resume,fold);
    const bin='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/></svg>';
    trash.innerHTML=bin;
    const reader=mount({host,input,getTarget,onError,onChange:save,canStageNoteBundle:()=>true,
      pins:{header,paint,bin,session,locked:()=>pending}});
    const card=host.querySelector('.pin-card');
    card.remove();
    function place(){
      if(card.hidden)return;
      const owner=reader.notes[0]?.agent||session();
      let scroll=owner===session()&&(
        document.querySelector('.file-sheet .file-notes')||
        [...document.querySelectorAll('.conversation-scroll')].find(el=>el.dataset.pinOwner===owner));
      if(!scroll){card.remove();return;}
      // A document can cover the thread without closing its Reader.
      if(scroll.matches('.conversation-scroll')&&!scroll.checkVisibility({visibilityProperty:true})){
        const panel=scroll.closest('.conversation-panel:not([hidden])');
        if(panel?.querySelector('.conversation-preview:not([hidden])'))scroll=panel.querySelector(':scope > .file-notes');
      }
      if(card.parentElement!==scroll){
        const follow=scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight<80;
        scroll.append(card);
        if(follow)scroll.scrollTop=scroll.scrollHeight;
      }
    }
    function paint(){
      place();
      refreshPrompt();
      card.classList.toggle('folded',collapsed);
      fold.innerHTML=root.OrreryIcons.markup(collapsed?'chevron-right':'chevron-down');
      caption.textContent=(sending?'Sending':pending?'Check delivery':'Draft')+' · '+reader.notes.length+(key&&typeof key==='object'?' · This window only':'');
      fold.disabled=pending;
      if(collapsed){
        const status=document.createElement('small');status.textContent='Not attached';caption.append(status);
      }
      fold.title=collapsed?'Expand':'Collapse';fold.setAttribute('aria-label',fold.title);
      hint.replaceChildren();
      if(collapsed&&reader.notes.length){
        const photo=card.querySelector('.pin-file .pin-preview');
        if(photo){
          const mini=photo.cloneNode(true);mini.tabIndex=-1;mini.onclick=()=>photo.click();hint.append(mini);
        }
        const file=document.createElement('span');file.textContent=reader.notes[0].path.split('/').pop();hint.append(file);
      }
      fold.setAttribute('aria-expanded',String(!collapsed));
      for(const child of card.children)if(child!==header)child.inert=pending;
      input.readOnly=pending;trash.disabled=sending;
      resume.hidden=!pending||sending;

    }
    function files(list=[]){return list.map(({preview,...file})=>file);}
    function snapshot(){
      return {revision:crypto.randomUUID(),...record.legacy,collapsed,pending,
        notes:reader.notes.map(n=>({pasteNoteId:n.pasteNoteId,pinSource:n.pinSource,path:n.path,heading:n.heading,text:n.text,comment:n.comment,around:n.around,mark:n.mark,
          attachments:files(n.attachments),image:root.OrreryImageRegionNote?.snapshot?.(n.imageRegionProof),
          pdf:root.OrreryPdfRegionNote?.snapshot?.(n.pdfRegionProof,typeof key==='object')}))};
    }
    function save(inkOnly=false){
      if(restoring||!key)return;
      attachments.syncPreviews?.(reader.notes);
      root.OrreryPasteShare?.edited();
      if(!reader.hasReference)pending=collapsed=false;
      return persist(reader.hasReference||record.legacy?snapshot():null,inkOnly);
    }
    function persist(next,inkOnly=false){
      const state=record,id=key,beforeSend=sending;
      if(!inkOnly)paint();
      if(typeof id==='object'){
        id.draft=next;
        state.revision=next?.revision??null;
        return true;
      }
      queue=queue.then(()=>storePins(id,state.revision,next)).then(()=>{
        state.revision=next?.revision??null;
        unsaved.delete(id);
        const migration=state.migration;
        if(migration&&migration.local.draft===migration.draft)migration.local.draft=null;
        state.migration=null;
        return true;
      },error=>{
        if(next?.notes?.some(n=>n.image?.target?.pasted)||unsaved.has(id))
          unsaved.set(id,{draft:beforeSend&&next?.pending?{...next,pending:false}:next,
            revision:state.revision,migration:state.migration});
        onError(error.message);return false;
      });
      return queue;
    }
    function refresh(){
      if(root.OrreryPasteShare)queueMicrotask(root.OrreryPasteShare.refresh);
      const id=identity(),local=windowOwner();
      const mismatch=reader.notes.some(note=>{
        const p=root.OrreryPastedImage?.pasted(note);
        return p&&!root.OrreryPastedImage.matches(p);
      });
      if(key===id&&!mismatch&&(!record.blocked||record.blockedOwner===root.pastedOwner())){place();return;}
      // Never migrate a window draft before its original recording is confirmed.
      if(local&&local===windowAtOpen&&reader.hasReference&&
        (!mismatch&&typeof key==='string'&&id===local||key===local&&local.pendingOwner?.())){refreshPrompt();return;}
      const previous=new Set(reader.notes.map(n=>root.OrreryPastedImage?.pasted(n)?.id).filter(Boolean));
      if(previous.size)attachments.drop(attachments.entries.filter(e=>previous.has(e.pasteId)));
      root.OrreryPastedImage?.close();
      windowAtOpen=local;
      key=id;const turn=++generation;
      restoreFailed=false;
      restoring=true;
      if(pending)input.readOnly=false;
      reader.clear();record={revision:null};pending=collapsed=sending=false;
      refreshPrompt();
      restoring=false;
      if(!id)return;
      function load(data){
        if(!data)return;
        const originals=data.notes.map(n=>n.image?.target?.pasted).filter(Boolean);
        record.blocked=originals.some(p=>!root.OrreryPastedImage?.matches(p));
        if(record.blocked){
          record.blockedOwner=root.pastedOwner();
          restoreFailed=true;onError('Image notes belong to another conversation. Draft kept.');return;
        }
        record.revision=data.revision;pending=data.pending;collapsed=!pending&&data.collapsed;
        // Only older versions stored the composer's contents with the notes.
        const {summary='',attachments:old=[]}=data;
        if(summary||old.length){
          if(input.value||attachments.pending||attachments.entries.length)record.legacy={summary,attachments:old};
          else{
            input.value=summary;
            attachments.load(old.map(file=>file.kind==='image'&&file.file?
              {...file,preview:URL.createObjectURL(file.file)}:file));
            persistPrompt();
          }
        }
        if(!data.notes.length)return true;
        const restored=attachments.entries.slice();
        for(const {id:pasteId,file} of originals){
          if(!file||restored.some(e=>e.pasteId===pasteId))continue;
          restored.push({pasteId,file,name:file.name,...root.OrreryPromptAttachments.kindFor(file),preview:URL.createObjectURL(file)});
        }
        if(originals.length)attachments.load(restored);
        reader.restore(data.notes.map(({image,pdf,...note})=>({...note,kind:'document',agent:session(),
          documentToken:note.path,isCurrent:()=>identity()===id,
          ...(image?{imageRegionProof:root.OrreryImageRegionNote.restore(image)}:{}),
          ...(pdf?{pdfRegionProof:root.OrreryPdfRegionNote.restore(pdf)}:{})})));
        attachments.syncPreviews?.(reader.notes);
        root.OrreryPasteShare?.restored(restored);
        paint();
        return true;
      }
      restoring=true;
      if(typeof id==='object'){
        try{load(id.draft);}finally{restoring=false;}
        return;
      }
      queue=queue.then(()=>unsaved.has(id)?unsaved.get(id).draft:storePins(id)).then(data=>{
        if(turn!==generation||id!==identity())return;
        const fallback=unsaved.get(id);
        if(fallback){
          if(!data||load(data)){
            record.revision=fallback.revision;
            record.migration=fallback.migration;
          }
          return;
        }
        const temporary=local===windowOwner()&&!local?.pendingOwner?.()&&local?.draft;
        if(!temporary){
          if(!load(data))return;
          if((data?.summary||data?.attachments?.length)&&!record.legacy){restoring=false;save();}
          return;
        }
        // Reopening the same region after Mail resolves uses the durable owner.
        const copy={...temporary,notes:temporary.notes.map(note=>({...note,
          image:note.image&&{...note.image},pdf:note.pdf&&{...note.pdf}}))};
        for(const {image,pdf} of copy.notes){
          if(pdf)delete pdf.number;
          const region=image||pdf;
          if(region?.key){
            const [owner,file]=JSON.parse(region.key);
            if(owner===local.id){
              if(image?.target?.pasted)Object.assign(image,root.resolvePasteMail(local,image));
              region.key=JSON.stringify([id,file]);
            }
          }
        }
        const merged=data?{...data,notes:[...data.notes,...copy.notes],
          pending:data.pending||copy.pending}:copy;
        if(!load(merged))return;
        record.revision=data?.revision??null;
        record.migration={local,draft:temporary};
        restoring=false;
        save();
      }).catch(error=>{
        if(turn===generation)restoreFailed=true;
        onError(error.message);
      }).finally(()=>{
        if(turn!==generation)return;
        restoring=false;
        if(id===identity())root.dispatchEvent(new Event('oc:pin-ready'));
      });
    }
    async function submit(deliver,clearComments){
      if(pending||restoring||!key||key!==identity()||reader.pinBusy())return;
      const id=key,turn=generation;
      const current=()=>turn===generation&&identity()===id;
      const draft=input.value,entries=attachments.entries,revision=draftRevision();
      const sameText=()=>input.value===draft&&revision===draftRevision();
      sending=pending=true;
      const attempt=snapshot(),sentRevision=attempt.revision,legacy=record.legacy;
      if(!await persist(attempt)){if(current()){sending=pending=false;paint();}return;}
      const version=reader.version;
      const valid=()=>current()&&reader.version===version&&pending&&record.revision===sentRevision;
      let textOnly;
      const finish=status=>{
        if(textOnly&&(status==='accepted'||status==='sent')){
          if(valid()){
            sending=pending=false;
            textOnly.commit();
            paint();
          }
          return;
        }
        if(!valid()){
          // The roster can lose and regain this owner during preview. Undo only
          // this attempt, in order with any restore already reading the draft.
          if(status==='refused'){
            const next={...attempt,pending:false,revision:crypto.randomUUID()};
            const restored=()=>{
              if(key!==id||record.revision!==sentRevision)return;
              record.revision=next.revision;
              sending=pending=false;
              paint();
            };
            if(typeof id==='string'){
              queue=queue.then(()=>storePins(id,sentRevision,next)).then(restored).catch(error=>onError(error.message));
            }else if(id.draft?.revision===sentRevision){id.draft=next;restored();}
          }
          if(!current()&&(status==='accepted'||status==='sent')){
            // The composer is shared. A different conversation may have its own new text or files.
            if(sameText()){input.value='';persistPrompt();}
            if(entries.length)attachments.drop(entries);
            clearComments();
            if(key===id&&record.revision===sentRevision&&!restoring)reader.clear();
            else if(typeof id==='string')queue=queue.then(()=>storePins(id,sentRevision,legacy?{...legacy,revision:crypto.randomUUID(),notes:[]}:null)).catch(error=>onError(error.message));
            else if(id.draft?.revision===sentRevision)id.draft=null;
          }
          return;
        }
        sending=false;
        if(status==='accepted'||status==='sent'){
          reader.clear();
          if(sameText())accepted(draft);
          else if(entries.length)attachments.drop(entries);
          clearComments();
        }
        else if(status==='refused'){pending=false;save();}
        else paint();
      };
      if(!current()){
        finish('refused');
        onError('Not sent. Return to the original conversation and try again. Draft kept.');
        return;
      }
      try{finish(await deliver(reader,draft,entries,valid,finish,plan=>{textOnly=plan;}));}
      catch(error){onError(error.message);finish('unknown');}
    }
    function applyPaste(id,quotes){
      if(!key||key!==identity()||restoring||pending||sending||reader.pinBusy())return false;
      const keep=reader.notes.filter(n=>root.OrreryPastedImage.pasted(n)?.id!==id);
      if(keep.length===reader.notes.length&&!quotes.length)return true;
      if(keep.length||quotes.length)reader.restore([...keep,...quotes]);
      else reader.clear();
      save();
      return true;
    }
    return {applyPaste,saveSharedPaste:()=>!pending&&!sending&&save(true),refresh,place,reader,submit,windowOwner,get restoring(){return restoring;},
      async whenRestored(){
        const turn=generation;
        if(restoring)await queue;
        return generation===turn&&key===identity()&&!restoring&&!restoreFailed;
      },
      get visible(){return !!card.offsetHeight&&card.checkVisibility({visibilityProperty:true});},
      get collapsed(){return collapsed;},
      get pending(){return pending;},
      owner:()=>key===identity()?key?.id||key:null,openNote(note){
      if(!key||key!==identity())return;
      if(root.OrreryPastedImage?.pasted(note))return root.OrreryPastedImage.reopen(note);
      if(!note.pinSource)return;
      root.dispatchEvent(new CustomEvent('oc:pin-open',{detail:{note}}));
    },enabled:()=>Boolean(key&&!record.blocked&&!restoring&&!pending&&key===identity()),add(value,beforeFocus,options){
      refresh();
      if(!key||record.blocked||restoring||pending||value.agent!==session()||!value.isCurrent()){onError('Draft unavailable for this conversation.');return false;}
      const id=key;
      const added=reader.add({...value,isCurrent:()=>identity()===id},beforeFocus,options);
      if(added&&collapsed)toggle();
      if(added&&value.documentToken?.cells)card.querySelector('[data-cell-note="'+(reader.notes.length-1)+'"]')?.focus();
      return added;
    }};
  }
  function mount({host,input,getTarget,onError=()=>{},onChange=()=>{},canStageNoteBundle=()=>false,
    pins=null,getDocumentNoteDelivery=()=>null}){
    let reference=null,target=null,version=0,bundleBytes=null,noteDelivery=null;
    const screen=host.closest('.screen');
    const card=document.createElement('section');card.className='conversation-reply-reference';card.hidden=true;
    if(pins)card.className='pin-card';
    card.setAttribute('aria-label',pins?'Draft':'Reply reference');
    const label=document.createElement('div');label.className='conversation-reply-label';
    const quote=document.createElement('blockquote');quote.className='conversation-reply-quote';
    const edit=document.createElement('textarea');edit.className='conversation-reply-edit';edit.rows=2;
    edit.setAttribute('aria-label','Document quote');edit.hidden=true;
    const remove=document.createElement('button');remove.type='button';remove.className='conversation-reply-remove';
    remove.textContent='×';remove.title='Remove reference';remove.setAttribute('aria-label',remove.title);
    card.append(label,quote,edit,remove);host.prepend(card);
    for(const type of ['pointerdown','mousedown','keydown','keyup'])card.addEventListener(type,event=>event.stopPropagation());
    // The tools below a note's text go with its focus. Keep it until the click, or the rows move up and the click misses its button.
    if(pins)card.addEventListener('mousedown',event=>{
      const button=event.target.closest('.pin-line button');
      if(button&&!button.closest('.has-comment-tools:focus-within'))event.preventDefault();
    });
    function size(){
      if(pins)return;
      const space=reference?Math.ceil(card.getBoundingClientRect().height)+8:0;
      screen.style.setProperty('--conversation-reply-space',space+'px');
    }
    const observer=new ResizeObserver(size);observer.observe(card);
    function updateNoteDelivery(){
      if(pins)return;
      const count=reference?.quotes?.length||0;
      let mode=null;
      if(bundleBytes!==null&&count){
        try{mode=getDocumentNoteDelivery({kind:'document',agent:reference.agent,
          quotes:reference.quotes.map(publicNote)},input.value,version);}catch(_){}
      }
      const plain=count===1&&publicDocument();
      const text=mode==='attachment'?count+' document notes use one text file in the original agent’s workspace when sent.':
        plain&&!plain.quotes&&documents().formatQuote(plain,input.value)?.shortened?'Quote shortened':'';
      if(!text){if(noteDelivery){noteDelivery.hidden=true;noteDelivery.textContent='';}return;}
      if(!noteDelivery){
        noteDelivery=document.createElement('div');
        noteDelivery.className='conversation-reply-label conversation-note-delivery';noteDelivery.setAttribute('role','status');
        noteDelivery.style.cssText='white-space:normal;position:sticky;bottom:0;background:var(--panel);padding:4px 0';
      }
      if(noteDelivery.parentNode!==card)card.append(noteDelivery);
      if(noteDelivery.textContent!==text)noteDelivery.textContent=text;
      noteDelivery.hidden=false;
    }
    function paintChipFiles(chip,attachments){
      if(!attachments?.length)return;
      const badge=document.createElement('span');badge.className='conversation-reply-chip-files';
      badge.innerHTML=(root.OrreryIcons?.markup('paperclip')||'')+'<span>'+attachments.length+'</span>';
      chip.append(badge);
      const summary=root.OrreryCommentTools?.summaryText(attachments);
      if(summary)chip.title=(chip.title?chip.title+'\n':'')+summary;
    }
    const inkImages=new WeakMap(),inkItems=new WeakMap();
    const inkOf=note=>root.OrreryImageRegionNote?.inkFor?.(note.imageRegionProof)||root.OrreryPdfRegionNote?.inkFor?.(note.pdfRegionProof);
    function paintInk(proof){
      const img=inkImages.get(proof);
      if(!img)return;
      const item=root.OrreryImageRegionNote?.inkFor(proof)||root.OrreryPdfRegionNote?.inkFor(proof);
      if(item)inkItems.set(proof,item);
      if(item)root.OrreryInk.thumbnail(img,item.ink,item.thumbnail).then(()=>{
        if(!img.hasAttribute('src'))inkItems.delete(proof); // It could not be drawn: try again the next time.
        if(card.querySelector('.pin-file .pin-preview img')===img){
          const mini=card.querySelector('.pin-hint .pin-preview img');
          if(mini&&img.hasAttribute('src'))mini.src=img.src;
        }
      });
    }
    // The small picture shows a mark and its number, not the words of its comment.
    const sameDrawing=(before,now)=>Boolean(before)&&before.thumbnail===now.thumbnail&&before.ink.shot===now.ink.shot&&
      before.ink.blob===now.ink.blob&&before.ink.items.length===now.ink.items.length&&now.ink.items.every((mark,i)=>{
        const was=before.ink.items[i];
        return mark.line===was.line&&mark.pen===was.pen&&!mark.note.trim()===!was.note.trim();
      });
    function nameInk(row,note){
      const item=inkOf(note);
      if(!item)return;
      const {ink,frame}=item,t=frame?.seconds;
      const where=Number.isFinite(t)?Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0'):note.pdfRegionProof?'Page '+ink.page:'';
      row.querySelector('.pin-number').title=(row.classList.contains('stale')?'Redraw · ':'')+[note.path,where].filter(Boolean).join(' · ');
      row.querySelector('.pin-text').placeholder=[where,...ink.items.filter(a=>a.point&&a.note.trim()).map((a,i)=>'#'+(i+1)+' '+a.note)].filter(Boolean).join(' · ');
    }
    // A pinned note is saved at each letter. Only its own row changes: drawing every row again
    // would also draw the small picture of every marked page again.
    let pinRows=[],pinController,activeTools,deferredPaint=false;
    function pinBusy(){
      if(activeTools?.finishVoice()||card.querySelector('[data-picking]')){
        onError('Wait for dictation or file selection to finish, then try again.');
        return true;
      }
      return false;
    }
    function flushPaint(){
      if(deferredPaint&&!activeTools&&!card.querySelector('[data-picking]')){
        repaint();size();
      }
    }
    function pinEditor(row,index,comment,note){
      const box=document.createElement('div'),signal=pinController.signal;
      const mayEdit=()=>!signal.aborted&&!pins.locked()&&row.isConnected&&pinRows[index]===row;
      let tools;
      tools=root.OrreryCommentTools.attach({box,textarea:comment,signal,mayEdit,onError,
        onChange(){
          if(signal.aborted||!tools)return;
          if(box.hasAttribute('data-comment-voice'))activeTools=tools;
          else if(activeTools===tools){
            activeTools=null;
            queueMicrotask(flushPaint);
          }
          if(!mayEdit())return;
          const old=reference.quotes[index].attachments||[],next=tools.entries();
          if(old.length===next.length&&old.every((file,i)=>file===next[i]))return;
          if(setComment(index,comment.value,next)){
            root.OrreryCommentTools.releaseEntries(old.filter(file=>!next.includes(file)));
          }else{
            tools.load(old);
            root.OrreryCommentTools.releaseEntries(next.filter(file=>!old.includes(file)));
          }
        }});
      tools.load(note.attachments||[]);
      box.addEventListener('focusin',()=>{
        if(activeTools!==tools)activeTools?.finishVoice();
        tools.syncAvailability();
      });
      // Safari can blur the textarea without focusing the pressed button.
      box.onpointerdown=e=>{if(box.contains(document.activeElement))e.target.closest('button')?.focus({preventScroll:true});};
      const picker=box.querySelector('input[type=file]');
      picker.onclick=()=>box.toggleAttribute('data-picking',true);
      for(const event of ['cancel','change'])picker.addEventListener(event,()=>{
        box.removeAttribute('data-picking');
        flushPaint();
      });
      return box;
    }
    function showComment(index,files){
      const note=reference.quotes[index],row=pins&&pinRows[index],now=note.attachments||[];
      if(!row?.isConnected||files.length!==now.length||files.some((file,i)=>file!==now[i])){repaint();size();return;}
      const comment=row.querySelector('.pin-text'),proof=note.imageRegionProof||note.pdfRegionProof,item=inkOf(note);
      if(comment!==document.activeElement){comment.value=note.comment||'';comment.style.height='';}
      if(item){nameInk(row,note);if(!sameDrawing(inkItems.get(proof),item))paintInk(proof);}
    }
    function repaint(){
      // Keep the original row and its sink until the last words or files arrive.
      if(pins&&reference?.quotes&&(activeTools||card.querySelector('[data-picking]'))){
        deferredPaint=true;
        return;
      }
      deferredPaint=false;
      pinController?.abort();
      activeTools=null;
      pinRows=[];
      if(pins)pinController=new AbortController();
      const notes=reference?.quotes;
      if(!notes){
        card.classList.remove('has-document-notes');card.replaceChildren(label,quote,edit,remove);
        return;
      }
      card.classList.add('has-document-notes');
      const rows=notes.map((note,index)=>{
        const row=document.createElement('div');row.className='conversation-reply-note';
        const message=reference.kind==='text';
        const title=label.cloneNode(false);
        title.textContent=[index+1,...(message?[note.agent,clock(note.ts)]:[note.path,note.heading])].filter(Boolean).join(' · ');
        const excerpt=quote.cloneNode(false);excerpt.hidden=false;excerpt.textContent=excerpt.title=note.text;
        const comment=edit.cloneNode(false);comment.hidden=false;comment.rows=1;
        comment.setAttribute('aria-label',message?'Comment on quote '+(index+1):'Instruction for document note '+(index+1));
        comment.placeholder=message?'Add a comment (optional)':'Add an instruction';comment.value=note.comment||'';
        comment.oninput=()=>{
          if(!row.isConnected||!reference?.quotes)return;
          if(!setComment(index,comment.value))comment.value=reference.quotes[index].comment||'';
        };
        const close=remove.cloneNode(true);if(message)close.title='Remove quote';
        close.setAttribute('aria-label',(message?'Remove quote ':'Remove document note ')+(index+1));
        close.onclick=()=>{
          if(!row.isConnected||!reference?.quotes)return;
          removeNote(index,true);input.focus({preventScroll:true});
        };
        const fileList=document.createElement('ul');fileList.className='prompt-attachments conversation-reply-note-files';
        fileList.hidden=!note.attachments?.length;
        if(!pins)for(const entry of note.attachments||[]){
          const item=document.createElement('li');item.className='prompt-attachment';item.title=entry.name;
          const name=document.createElement('span');name.className='prompt-file-name';name.textContent=entry.name;
          const del=document.createElement('button');del.type='button';del.className='prompt-file-remove';
          del.textContent='×';del.title='Remove '+entry.name;del.setAttribute('aria-label',del.title);
          del.onclick=()=>{
            if(!row.isConnected||!reference?.quotes)return;
            const next=(reference.quotes[index].attachments||[]).filter(value=>value!==entry);
            root.OrreryCommentTools?.releaseEntries([entry]);
            change(index,{attachments:next});repaint();size();
          };
          item.append(name,del);fileList.append(item);
        }
        row.append(title,excerpt,comment,fileList,close);
        if(note.pdfRegionProof){
          // Its number and comment are on the page; here it is one short chip.
          const chip=document.createElement('button');chip.type='button';chip.className='conversation-reply-chip';
          chip.textContent=(index+1)+' · '+(note.heading?.startsWith('PDF area')?note.heading.split(' · ').slice(0,2).join(' · '):note.text);
          chip.title=note.text+'\n'+(note.comment||'');chip.setAttribute('aria-label','Open document note '+(index+1));
          paintChipFiles(chip,note.attachments);
          chip.onclick=async()=>{
            // Without its PDF in view, the note opens in place.
            if(!await root.OrreryPdfRegionNote?.openNote?.(note.pdfRegionProof)){if(pins)return root.pinDeck.openNote(note);row.classList.toggle('conversation-reply-note-chip');size();}
          };
          row.classList.add('conversation-reply-note-chip');row.prepend(chip);
        }
        if(note.imageRegionProof){
          const stale=root.OrreryImageRegionNote?.isStale?.(note.imageRegionProof)===true;
          const chip=document.createElement('button');chip.type='button';
          chip.className='conversation-reply-chip'+(stale?' conversation-reply-chip-stale':'');
          chip.textContent=(index+1)+' · '+(stale?'Earlier version · ':'')+(note.heading||note.text);
          chip.title=(stale?'Earlier image version — redraw or remove this note.\n':'')+note.text+'\n'+(note.comment||'');
          chip.setAttribute('aria-label','Open image note '+(index+1)+(stale?' (earlier version)':''));
          paintChipFiles(chip,note.attachments);
          chip.onclick=()=>{
            if(!root.OrreryImageRegionNote?.openNote?.(note.imageRegionProof)){
              if(pins){root.pinDeck.openNote(note);return;}
              row.classList.toggle('conversation-reply-note-chip');size();}
          };
          row.classList.add('conversation-reply-note-chip');row.prepend(chip);
        }
        if(message||note.mark){
          // The passage has its number and comment box in the conversation or the Markdown file.
          const passage=document.createElement('button');passage.type='button';passage.className='conversation-reply-chip';
          passage.textContent=(index+1)+' · '+note.text;passage.title=note.text+'\n'+(note.comment||'');
          passage.setAttribute('aria-label',(message?'Open quote ':'Open document note ')+(index+1));
          paintChipFiles(passage,note.attachments);
          passage.addEventListener('click',()=>{
            // Without its message or file in view, the quote opens in place.
            if(!root.OrreryQuoteBox?.open(note.mark)){if(pins)return root.pinDeck.openNote(note);row.classList.toggle('conversation-reply-note-chip');size();}
          });
          row.classList.add('conversation-reply-note-chip');row.prepend(passage);
        }
        if(pins){
          let chip=row.querySelector('.conversation-reply-chip');
          if(!chip){chip=document.createElement('button');chip.type='button';chip.onclick=()=>comment.focus();}
          const stale=chip.classList.contains('conversation-reply-chip-stale');
          chip.className='pin-number';chip.textContent=index+1;
          chip.title=(stale?'Redraw · ':'')+[note.path,note.heading,note.text].filter(Boolean).join(' · ');
          chip.setAttribute('aria-label','Open note '+(index+1));close.innerHTML=pins.bin;
          close.title='Remove note '+(index+1);close.className='pin-remove';
          row.className='pin-line';row.classList.toggle('stale',stale);
          comment.className='pin-text';
          comment.onfocus=()=>{comment.style.height='auto';comment.style.height=comment.scrollHeight+'px';};
          comment.addEventListener('input',comment.onfocus);
          row.replaceChildren(chip,pinEditor(row,index,comment,note),close);
          nameInk(row,note);
          if(/\.xlsx$/i.test(note.path)&&note.heading){
            comment.dataset.cellNote=index;
            const cell=document.createElement('strong');cell.textContent=note.heading;
            cell.style.cssText='grid-column:1/-1;overflow-wrap:anywhere';row.prepend(cell);
          }
        }
        return row;
      });
      if(!pins)card.replaceChildren(...rows);
      else{
        pinRows=rows;
        const sections=new Map();
        for(const [index,row] of rows.entries()){
          const note=notes[index],image=note.imageRegionProof&&root.OrreryImageRegionNote.snapshot(note.imageRegionProof);
          const paste=image?.target?.pasted,group=paste?.id||note.path;
          let section=sections.get(group);
          if(!section){
            section=document.createElement('div');section.className='pin-file';
            const label=document.createElement('div');label.className='pin-name';label.textContent=note.path.split('/').pop();label.title=note.path;
            if(paste)section.dataset.pasted='';
            section.append(label);sections.set(group,section);
          }
          section.append(row);
          const ink=image?.ink||root.OrreryPdfRegionNote?.inkFor?.(note.pdfRegionProof)?.ink;
          if(ink?.shot||ink?.blob||image?.thumbnail){
            let preview=ink||image?.frame?null:section.querySelector('.pin-preview:not(.ink-mini)');
            if(!preview){
              preview=document.createElement('button');preview.type='button';preview.className='pin-preview';
              preview.title='Open '+note.path;preview.setAttribute('aria-label',preview.title);
              if(ink||image?.frame){
                preview.style.clear='left';
                preview.title=row.querySelector('.pin-number').title;preview.setAttribute('aria-label',preview.title);
              }
              let img=document.createElement('img');img.alt='';
              if(ink){
                const proof=note.imageRegionProof||note.pdfRegionProof;
                preview.classList.add('ink-mini');
                if(inkImages.has(proof)&&sameDrawing(inkItems.get(proof),inkOf(note)))img=inkImages.get(proof);
                else{inkImages.set(proof,img);paintInk(proof);}
              }else img.src=image.thumbnail;
              preview.append(img);section.insertBefore(preview,row);
              preview.onclick=()=>row.firstChild.click();
            }
            if(ink)continue;
            const box=document.createElement('span'),[x,y,r,b]=image.box;
            box.style.cssText='left:'+x/100+'%;top:'+y/100+'%;width:'+(r-x)/100+'%;height:'+(b-y)/100+'%';
            box.textContent=index+1;box.onclick=e=>{e.stopPropagation();row.firstChild.click();};
            preview.append(box);
          }
        }
        card.replaceChildren(pins.header,...sections.values());pins.paint();
      }
    }
    function notifyRemovedAttachments(note,index){
      if(!note?.attachments?.length)return;
      const summary=root.OrreryCommentTools?.summaryText(note.attachments)||note.attachments.length+' attachment(s)';
      root.OrreryCommentTools?.releaseEntries(note.attachments);
      onError('Removed '+(reference?.kind==='text'?'quote ':'note ')+(index+1)+' with '+summary+' · Not sent.');
    }
    function removeNote(index,discardInk=false){
      if(pins&&(pins.locked()||pinBusy()))return;
      const removed=reference.quotes[index];
      if(pins&&discardInk)root.OrreryInk?.discard?.([removed]);
      const remaining=reference.quotes.filter((_,i)=>i!==index);
      if(bundleBytes!==null)bundleBytes-=noteBytes(removed);
      if(!remaining.length){notifyRemovedAttachments(removed,index);clear();return;}
      reference={...reference,quotes:remaining};version++;repaint();updateNoteDelivery();size();showMarks();onChange();
      notifyRemovedAttachments(removed,index);
    }
    const setComment=(index,value,attachments)=>change(index,{comment:value,...(attachments!==undefined?{attachments:attachments.slice()}:{})});
    function change(index,fields){
      if(pins&&pins.locked())return false;
      const prior=reference.quotes[index],updated={...prior,...fields};
      if(bundleBytes!==null){
        const size=bundleBytes-noteBytes(prior)+noteBytes(updated);
        if(size>BUNDLE_DRAFT_BYTES){
          onError('Document note draft exceeds 2 MiB. The previous instruction was kept.');return false;
        }
        bundleBytes=size;
      }
      reference={...reference,quotes:reference.quotes.map((note,i)=>i===index?updated:note)};
      version++;updateNoteDelivery();showMarks();onChange();
      return true;
    }
    // The PDF pages and the conversation show these notes where they belong and change them only through here.
    let sheets=new Set();
    function write(index,value,attachments){
      const files=reference?.quotes?.[index]?.attachments||[];
      if(index<0||!setComment(index,value,attachments))return false;
      showComment(index,files);return true;
    }
    function showMarks(){
      const notes=reference?.quotes||[],active=new Set(notes.map(n=>n.documentToken).filter(t=>t?.cells));
      for(const token of new Set([...sheets,...active]))token.cells(notes);
      sheets=active;
      const at=proof=>reference?.quotes?.findIndex(note=>note.pdfRegionProof===proof)??-1;
      root.OrreryQuoteBox?.sync(reference?.quotes||[],(mark,value,attachments)=>{
        return write(reference?.quotes?.findIndex(note=>note.mark===mark)??-1,value,attachments);
      },(mark,fields)=>{
        // The file was saved again, and the passage has another place in it.
        const index=reference?.quotes?.findIndex(note=>note.mark===mark)??-1;
        if(index<0||!change(index,fields))return false;
        if(!card.contains(document.activeElement)){repaint();size();}
        return true;
      },Boolean(pins));
      if(!pins&&root.pinDeck&&reference?.kind!=='document')return;
      // Strokes change only the private proof. Save its revision without laying out the card again.
      const inkChanged=proof=>{
        if(pins?.locked()||!reference?.quotes?.some(n=>n.imageRegionProof===proof||n.pdfRegionProof===proof))return false;
        version++;onChange(true);paintInk(proof);return true;
      };
      root.OrreryPdfRegionNote?.syncNotes?.(reference?.quotes||[],{
        inkChanged,
        setComment:(proof,value,attachments)=>write(at(proof),value,attachments),
        remove(proof){const index=at(proof);if(index>=0)removeNote(index);},
        // The note's words are somewhere else now that the PDF was saved again.
        move(proof,{heading,text}){
          const index=at(proof),note=reference?.quotes?.[index];
          if(!note)return false;
          if(note.heading===heading&&note.text===text)return true;
          if(!change(index,{heading,text}))return false;
          if(!card.contains(document.activeElement)){repaint();size();}
          return true;
        },
      });
      const atImage=proof=>reference?.quotes?.findIndex(note=>note.imageRegionProof===proof)??-1;
      root.OrreryImageRegionNote?.syncNotes?.(reference?.quotes||[],{
        inkChanged,
        setComment:(proof,value,attachments)=>write(atImage(proof),value,attachments),
        remove(proof){const index=atImage(proof);if(index>=0)removeNote(index);},
        repaint(){repaint();size();},
      });
    }
    function clearSentMessages(sent){
      if(!sent?.length||reference?.kind!=='text')return;
      // Editing a comment replaces its quote object. Adding a quote keeps the others intact.
      const quotes=reference.quotes.filter(note=>!sent.includes(note));
      if(!quotes.length)return clear();
      if(quotes.length===reference.quotes.length)return;
      for(const note of reference.quotes)if(sent.includes(note))root.OrreryCommentTools?.releaseEntries(note.attachments);
      reference={...reference,agent:quotes[0].agent,quotes};target=quotes.at(-1).target;
      version++;repaint();size();showMarks();onChange();
    }
    function clear(){
      const hadNotes=Boolean(reference?.quotes);
      if(reference?.quotes)for(const note of reference.quotes)root.OrreryCommentTools?.releaseEntries(note.attachments);
      if(reference)version++;
      reference=target=bundleBytes=null;card.hidden=true;label.textContent=quote.textContent='';
      edit.value='';label.removeAttribute('title');if(!pins)host.classList.remove('has-conversation-reference');
      if(hadNotes){repaint();showMarks();}
      size();
      if(hadNotes)onChange();
    }
    const documents=()=>root.OrreryConversationDocument;
    remove.onclick=()=>{clear();input.focus({preventScroll:true});};
    edit.oninput=()=>{
      if(reference?.kind==='document'){reference={...reference,text:edit.value};version++;}
    };
    const clock=ts=>{const at=new Date(ts);return Number.isFinite(at.getTime())?at.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'';};
    // A single quote without a comment or attachments gives way to another reference, and the reverse.
    const single=()=>!reference?.quotes||reference.quotes.length===1&&!reference.quotes[0].comment&&!reference.quotes[0].attachments?.length;
    function appendQuote(value,selected,beforeFocus){
      const previous=reference?.kind==='text'?reference.quotes:[];
      if(previous.some(item=>item.eventId===value.eventId&&item.agent===value.agent&&item.text===value.text)){
        onError('This passage is already quoted.');return false;
      }
      if(previous.length>=MAX_QUOTES){onError('Quote up to '+MAX_QUOTES+' passages.');return false;}
      const quotes=[...previous,{...value,target:selected}];
      const next={kind:'text',agent:quotes[0].agent,quotes};
      if(compose(input.value,new Map(),next).length>ATTACHED_CHARS){
        onError('The quotes and reply exceed 131,072 characters. Existing quotes were kept.');return false;
      }
      beforeFocus?.();
      reference=next;target=selected;bundleBytes=null;version++;card.hidden=false;
      host.classList.add('has-conversation-reference');repaint();size();showMarks();card.scrollTop=card.scrollHeight;
      input.focus({preventScroll:true});
      if(!previous.length)input.setSelectionRange(input.value.length,input.value.length);
      onChange();
      return true;
    }
    function appendNote(value,selected,beforeFocus){
      let previous=reference?.quotes||(reference?.kind==='document'?[reference]:[]);
      const elsewhere=!pins&&reference&&!previous.length||previous.some(note=>
        note.agent!==value.agent||!pins&&(note.path!==value.path||note.documentToken!==value.documentToken));
      if(elsewhere&&value.mark&&single())previous=[];
      else if(value.kind!=='document'||!value.documentToken||elsewhere){
        onError('A message can hold comments on one document or one conversation. Send or remove the earlier ones first.');return false;
      }
      if(previous.some(note=>!check(note,target,selected)))return false;
      const bundle=canStageNoteBundle(selected)===true;
      const limit=bundle?MAX_QUOTES:4;
      if(previous.length>=limit){
        onError(bundle?'Select up to 256 document notes.':'Select up to four document notes.');return false;
      }
      const quotes=[...previous,value];
      const next={kind:'document',agent:value.agent,quotes};
      // Bulk draft storage does not serialize/shorten notes through the legacy text path.
      let bytes=null;
      if(bundle){
        if(quotes.some(note=>note.shortened)){
          onError('Remove the shortened quote and select it again before adding document notes.');return false;
        }
        bytes=(previous.length&&bundleBytes||previous.reduce((n,note)=>n+noteBytes(note),0))+noteBytes(value);
        if(bytes>BUNDLE_DRAFT_BYTES){onError('Document note draft exceeds 2 MiB. Existing notes were kept.');return false;}
      }else{
        const formatted=documents().formatQuote(next,input.value);
        if(!formatted||(!previous.length&&formatted.shortened)){
          onError('The notes and input do not fit. Shorten your selection or remove a note.');return false;
        }
      }
      beforeFocus?.();
      reference=next;target=selected;bundleBytes=bytes;version++;card.hidden=false;
      if(!pins)host.classList.add('has-conversation-reference');
      repaint();updateNoteDelivery();size();showMarks();
      if(bundle&&!pins)card.scrollTop=card.scrollHeight;
      onChange();
      return true;
    }
    function add(value,beforeFocus,{append=false}={}){
      const selected=getTarget(value.agent);
      if(!selected||selected.session!==value.agent||!value.isCurrent()){
        onError('Reference unavailable — select its agent and try again.');return false;
      }
      if(typeof value.text!=='string'||!value.text.trim()||value.kind!=='document'&&value.text.length>8192){
        onError('Select up to 8,192 characters to reference.');return false;
      }
      if(append)return appendNote(value,selected,beforeFocus);
      if(value.kind==='text'&&(reference?.kind==='text'||single()))return appendQuote(value,selected,beforeFocus);
      if(!single()){onError('Remove the '+(reference.kind==='text'?'quotes':'document notes')+' before using a single reference.');return false;}
      const quoted=value.kind==='document'?documents().formatQuote(value,input.value):null;
      if(value.kind==='document'&&!quoted){onError('The file path, heading or reply leaves no room for a quote.');return false;}
      beforeFocus?.();
      const replaced=reference?.quotes;
      reference=quoted?{...value,text:quoted.text,shortened:quoted.shortened}:value;target=selected;bundleBytes=null;version++;
      if(replaced){repaint();showMarks();}
      const time=clock(value.ts);
      label.textContent=[quoted?value.path:value.agent,quoted?(value.heading||'Document quote'):
        value.kind==='file'?'File reference':'Message reference',time].filter(Boolean).join(' · ');
      if(quoted?.shortened)label.textContent+=' · Quote shortened';
      label.title=label.textContent;
      quote.hidden=Boolean(quoted);quote.textContent=quoted?'':value.text;quote.title=quote.textContent;card.hidden=false;
      edit.hidden=!quoted;edit.value=quoted?.text||'';
      host.classList.add('has-conversation-reference');
      size();input.focus({preventScroll:true});
      input.setSelectionRange(input.value.length,input.value.length);
      return true;
    }
    function sameTerminal(value,pinned,selected){
      if(!value)return true;
      if(!selected||!pinned)return false;
      const sameSession=/^\$[0-9]+$/.test(pinned.tmuxSessionId)&&
        pinned.tmuxSessionId===selected.tmuxSessionId&&Number.isSafeInteger(pinned.tmuxSessionCreated)&&
        pinned.tmuxSessionCreated>0&&pinned.tmuxSessionCreated===selected.tmuxSessionCreated&&
        ['mail_instance_id','mail_agent_id'].every(
          key=>pinned.pane.meta?.[key]===selected.pane.meta?.[key]);
      return Boolean((pinned.pane===selected.pane||sameSession)&&pinned.paneId===selected.paneId&&
        pinned.session===selected.session&&pinned.socket===selected.socket&&value.isCurrent());
    }
    function check(value,pinned,selected){
      if(!value)return true;
      if(!selected){onError('Wait for the reference’s terminal to reconnect.');return false;}
      const same=sameTerminal(value,pinned,selected);
      if(!same)onError('Reference belongs to '+value.agent+' — select its original conversation or remove the reference.');
      return same;
    }
    function checkNoteAttachments(selected,recipients=[]){
      const attached=(reference?.quotes||[]).filter(note=>note?.attachments?.length);
      if(!attached.length)return '';
      const owners=new Set(attached.map(note=>note.agent));
      if(owners.size!==1)return 'Comment attachments belong to different conversations — remove the extras before sending. Draft kept.';
      const owner=[...owners][0];
      if(recipients.length&&(recipients.length!==1||recipients[0]!==owner))
        return 'Comment attachments belong to '+owner+' — send them to their original conversation or remove them. Draft kept.';
      if(!selected||selected.session!==owner)
        return 'Comment attachments belong to '+owner+' — send them to their original conversation or remove them. Draft kept.';
      return attached.every(note=>sameTerminal(note,note.target||target,selected))?'':
        'Comment attachments belong to '+owner+' — select its original conversation or remove them. Draft kept.';
    }
    function guard(recipients=[]){
      const value=reference,pinned=target;
      return selected=>{
        if(value!==reference)return false;
        // A selected passage travels with the draft, even before a named recipient
        // has a pane. The send path validates that destination independently.
        if(value?.kind==='text')return (value.quotes||[value]).every(item=>{
          if(recipients.length?!recipients.includes(item.agent):selected&&selected.session!==item.agent)return true;
          // Among several recipients, the quoted agent's own conversation is the one to check.
          return check(item,item.target||pinned,recipients.length>1?getTarget(item.agent):selected);
        });
        if(value?.kind==='document'&&recipients.length&&(recipients.length!==1||recipients[0]!==value.agent)){
          onError('Send the document quote to '+value.agent+' or remove the reference.');return false;
        }
        return value?.quotes?value.quotes.every(note=>check(note,pinned,selected)):check(value,pinned,selected);
      };
    }
    function compose(text,resolved=null,source=reference){
      if(!source||source.kind==='document')return text;
      const hasExtra=source.quotes&&(source.quotes.length>1||source.quotes[0].comment?.trim()||source.quotes[0].attachments?.length);
      if(hasExtra){
        const formatList=root.OrreryDocumentQuote?.attachmentListField;
        const parts=source.quotes.map((item,index)=>{
          const files=item.attachments?.map(entry=>resolved?.get(entry)||entry.path||entry.name);
          const list=files?.length&&formatList?formatList(files.map((ref,i)=>({name:item.attachments[i].name,ref}))):'';
          const block=[
            item.comment?.trim()?'Comment on quote '+(index+1)+':\n'+item.comment.trim():(list?'Comment on quote '+(index+1)+':':''),
            list?'Attachments: '+list:'',
          ].filter(Boolean).join('\n');
          return quoted(item)+(block?'\n\n'+block:'');
        });
        return parts.join('\n\n')+(resolved&&!text.trim()?'':'\n\n'+MESSAGE_LINE+'\n'+text);
      }
      return quoted(source.quotes?.[0]||source)+'\n\n'+text;
    }
    function quoted(reference){
      const title='Reference: '+(reference.sourceName||reference.agent)+' · '+reference.role+(reference.ts?' · '+reference.ts:'');
      const provenance='Recorded message: '+reference.eventId;
      const lines=reference.text.replace(/\r\n?/g,'\n').split('\n').map(line=>'> '+line).join('\n');
      return title+'\n'+provenance+'\n'+lines;
    }
    const publicNote=({pinSource,documentToken,pdfRegionProof,imageRegionProof,mark,attachments,...value})=>
      attachments?.length?{...value,attachments:attachments.map(entry=>({name:entry.name,ref:estimatedRef(entry)}))}:value;
    // One passage of a file without a comment leaves as a plain quote: also with attachments, and shortened if long.
    function publicDocument(){
      if(reference?.kind!=='document')return null;
      const [note,...more]=reference.quotes||[reference];
      return reference.quotes&&(pins||more.length||note.comment?.trim()||note.attachments?.length||note.pdfRegionProof||note.imageRegionProof)?
        {...reference,quotes:reference.quotes.map(publicNote)}:publicNote(note);
    }
    function noteAttachmentEntries(){
      const all=[];
      for(const note of reference?.quotes||[])for(const entry of note.attachments||[])if(!all.includes(entry))all.push(entry);
      return all;
    }
    function fitsInlineWithFiles(text,files,formatRefs){
      const refs=files.map(file=>{
        // Images are saved as jpg or png. A large file may keep its original path.
        const image=file.kind==='image'||file.path&&/^(?:jpe?g|png|webp)$/.test(file.extension);
        const stored=estimatedRef(image?{kind:'image',extension:'png'}:{extension:file.extension});
        return file.path?file.path.padEnd(stored.length,'0'):stored;
      });
      const resolved=new Map(files.map((file,i)=>[file,refs[i]]));
      return compose(text,resolved).length+2+formatRefs(refs).length<=INLINE_CHARS;
    }
    function bindDocumentAttachments(resolved){
      if(reference?.kind!=='document'||!reference.quotes?.length)return publicDocument();
      return {...reference,quotes:reference.quotes.map(note=>{
        const clean=publicNote(note);
        if(!note.attachments?.length)return clean;
        return {...clean,attachments:note.attachments.map(entry=>({name:entry.name,kind:entry.kind,ref:resolved.get(entry)||entry.path||entry.name}))};
      })};
    }
    function capturePdfRegionPreflight(){
      const draft=reference,notes=draft?.quotes||(draft?.kind==='document'?[draft]:[]);
      if(!notes.some(note=>Object.hasOwn(note,'pdfRegionProof')))return null;
      return async(ownsDraft,{signal,peerVerify}={})=>{
        const valid=()=>reference===draft&&typeof ownsDraft==='function'&&ownsDraft()===true;
        const verify=root.OrreryPdfRegionNote?.verifyForSend;
        if(typeof verify!=='function'||!valid()||signal?.aborted)return false;
        try{return await verify(notes,valid,{signal,peerVerify})===true&&valid()&&!signal?.aborted;}
        catch(_){return false;}
      };
    }
    // A text-only receipt covers neither other notes, files, nor pen strokes.
    function imageTextPlan(indices=null){
      const draft=reference,revision=version,selected=new Set(),lines=[],choices=[];
      for(const [index,note] of (draft?.quotes||[]).entries()){
        const item=root.OrreryImageRegionNote?.snapshot(note.imageRegionProof);
        if(item?.owner&&item.owner!==root.imageReadOwner?.())return null;
        if(!item||item.frame||item.range||item.ink?.shot||!note.comment?.trim()||
           !Array.isArray(item.box)||item.box.length!==4||!item.box.every(n=>Number.isInteger(n)&&n>=0&&n<=10000))continue;
        const [x,y,r,b]=item.box;
        if(x>=r||y>=b)continue;
        choices.push(index);
        if(indices&&!indices.has(index))continue;
        selected.add(note);
        lines.push('Image note '+(index+1)+' ['+item.box.join(', ')+']\n'+note.comment);
      }
      if(!lines.length)return null;
      const text='Original image positions (top-left, 0–10000, left/top/right/bottom). Images and pen strokes omitted.\n\n'+lines.join('\n\n');
      const current=()=>reference===draft&&version===revision;
      return {text,choices,current,commit(){
        if(!current())return;
        const quotes=draft.quotes.flatMap(note=>!selected.has(note)?[note]:
          inkOf(note)||note.attachments?.length?[{...note,comment:''}]:[]);
        if(!quotes.length)return clear();
        reference={...draft,quotes};version++;
        bundleBytes=quotes.reduce((sum,n)=>sum+noteBytes(n),0);
        repaint();updateNoteDelivery();size();showMarks();onChange();
      }};
    }
    function captureImageRegionPreflight(){
      const draft=reference,notes=draft?.quotes||(draft?.kind==='document'?[draft]:[]);
      if(!notes.some(note=>Object.hasOwn(note,'imageRegionProof')||root.OrreryPdfRegionNote?.inkFor?.(note.pdfRegionProof)))return null;
      return {
        prepareCrops:async({program,upload,stillOwnsDraft,signal,peerCrop,pasteEntries,readOnly=false}={})=>{
          const valid=()=>reference===draft&&typeof stillOwnsDraft==='function'&&stillOwnsDraft()===true;
          const fn=root.OrreryImageRegionNote?.prepareCropsForSend;
          if(typeof fn!=='function'||!valid()||signal?.aborted)return {error:'The original terminal changed. Draft kept.'};
          const result=await fn(notes,{program,upload,stillOwnsDraft:valid,signal,peerCrop,pasteEntries,readOnly});
          if(result?.write)return {write:async(upload,current)=>{
            const saved=await result.write(upload,current);
            return saved.error?saved:{...saved,quotes:saved.quotes.map(publicNote)};
          }};
          if(!result||result.error)return {imageFailure:result?.imageFailure,error:result?.error||'Could not prepare the image crop. Draft kept.'};
          return {...result,quotes:result.quotes.map(publicNote)};
        },
        markSent:()=>root.OrreryImageRegionNote?.markSent?.(notes),
      };
    }
    input.addEventListener?.('input',updateNoteDelivery);
    return Object.freeze({get notes(){return reference?.quotes||[];},
      restore(quotes){
        if(!pins)return;
        const agent=pins.session();
        target=getTarget(agent);reference={kind:'document',agent,quotes};
        bundleBytes=quotes.reduce((sum,n)=>sum+noteBytes(n),0);version++;card.hidden=false;
        repaint();size();showMarks();
      },pinBusy,removeNote,add,guard,compose,clear,clearSentMessages,capturePdfRegionPreflight,captureImageRegionPreflight,imageTextPlan,get version(){return version;},
      get document(){return publicDocument();},
      get hasReference(){return Boolean(reference);},
      get hasStaleImageNotes(){return Boolean(reference?.quotes?.some(note=>note.imageRegionProof&&root.OrreryImageRegionNote?.isStale?.(note.imageRegionProof)));},
      get hasNoteAttachments(){return noteAttachmentEntries().length>0;},
      get noteAttachmentEntries(){return noteAttachmentEntries();},
      checkNoteAttachments,fitsInlineWithFiles,
      bindDocumentAttachments,
      // The numbers of the quotes whose place in their file is not certain since it was saved again.
      get lostQuotes(){return (reference?.quotes||[]).flatMap((note,index)=>note.mark?.lost?[index+1]:[]);},
      get messages(){return reference?.kind==='text'?reference.quotes:[];},
      get hasComment(){return reference?.kind==='text'&&Boolean(reference.quotes?.some(note=>note.comment?.trim()||note.attachments?.length));},
      dispose(){
        input.removeEventListener?.('input',updateNoteDelivery);observer.disconnect();clear();card.remove();
      }});
  }
  root.OrreryConversationReply=Object.freeze({mount,pinDeck,parse,matches,sections,INLINE_CHARS,ATTACHED_CHARS});
})(window);
