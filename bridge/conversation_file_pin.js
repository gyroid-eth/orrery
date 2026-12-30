/* Recorded files pinned in a local conversation. Never save a path or a live grant. */
(function(root){
  'use strict';
  const digest=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
  const position=value=>typeof value==='string'&&/^\d{1,20}(?::\d{1,20}:\d{1,20})?$/.test(value);
  const prefix=page=>/^([0-9a-f]{24}):/.exec(page?.after)?.[1];
  const items=event=>[...(event.references||[]),...(event.markdown_images||[]),event.step?.image].filter(Boolean);
  const origins=new WeakMap();
  function located(event){
    return [event.references||[],event.markdown_images||[],[event.step?.image]].flatMap((list,kind)=>
      list.map((item,index)=>({item,kind,index,count:list.length})).filter(slot=>slot.item));
  }
  async function lookupRecorded(source,name,pin,signal,valid=()=>true){
    const {file,scope,snapshot,row,peer}=pin;
    if(!name||!valid()||(!peer&&(!digest(scope)||!digest(pin.key)||!position(row)||!file)))return;
    let before;
    for(let pageNo=0;pageNo<(peer?8:1)&&valid();pageNo++){
      const page=await source.read(name,{signal,...(peer?{before}:snapshot?{}:{after:file+':'+row,limit:1})});
      if(!valid()||signal?.aborted||!peer&&(page.file_pin_scope!==scope||prefix(page)!==file))return;
      const rows=page.events.filter(event=>event.id===row);
      if(rows.length){
        if(rows.length!==1)return;
        const event=rows[0],matches=located(event).filter(({item,kind,index,count})=>
          (peer||item.file_pin_key===pin.key)&&(!pin.origin||item.image_origin===pin.origin&&
            kind===pin.kind&&index===pin.index&&count===pin.count));
        if(matches.length===1)return {event,item:matches[0].item};
        return;
      }
      if(!peer||!page.has_older||!page.before||before===page.before)return;
      before=page.before;
    }
  }
  function mount({scroll,source,current,events,open,listen}){
    let scope,file,snapshot,saved=[],action,request;
    const bar=document.createElement('div'),list=document.createElement('div'),reason=document.createElement('span');
    bar.className='conversation-file-pin';
    function button(icon,title,click){
      const node=document.createElement('button');
      node.type='button';node.className='oc-btn oc-btn--quiet oc-btn--s';
      node.innerHTML=root.OrreryIcons.markup(icon);node.title=title;node.setAttribute('aria-label',title);
      node.addEventListener('click',click);return node;
    }
    const nodes=new Map();
    list.className='conversation-file-pins';
    reason.setAttribute('role','status');bar.append(list,reason);
    const key=()=>'oc-pinned-file:'+scope;
    const valid=p=>digest(p?.key)&&position(p.row)&&typeof p.label==='string'&&p.label&&p.label.length<=160;
    const caption=name=>name.length<=22?name:name.slice(0,10)+'…'+name.slice(-10);
    function cancel(){
      request?.abort();request=null;reason.textContent='';
      for(const node of nodes.values()){
        node.show.disabled=false;node.show.removeAttribute('aria-current');
      }
    }
    function make(pin){
      const pair=document.createElement('div'),label=document.createElement('span'),order=document.createElement('small');
      const show=button('pin',root.OrreryDemo?.on?'Open pinned file':pin.label,e=>{
        const agent=current();
        if(agent&&root.fileTabs&&(e.ctrlKey||e.metaKey))
          return root.fileTabs.splitRecord({kind:'record',agent,scope,...pin});
        reopen(pin,show);
      });
      show.classList.add('oc-btn--auto','oc-btn--text');
      label.dataset.demoPath='';label.textContent=caption(pin.label);
      function remove(){
        const index=saved.findIndex(p=>p.key===pin.key);
        if(index<0||!save(saved.filter(p=>p.key!==pin.key)))return;
        const next=saved[index]||saved[index-1];
        if(next)nodes.get(next.key).show.focus();else scroll.focus({preventScroll:true});
      }
      show.onkeydown=e=>{if(e.key==='Delete'){e.preventDefault();remove();}};
      show.append(label,order);pair.append(show,button('close','Unpin file',remove));
      return {pair,show,order};
    }
    function paint(){
      const keep=new Set(saved.map(p=>p.key)),counts=new Map();
      for(const [id,node] of nodes)if(!keep.has(id)){node.pair.remove();nodes.delete(id);}
      if(!saved.length)bar.remove();else if(!bar.parentNode)scroll.before(bar);
      for(const pin of saved){const name=caption(pin.label);counts.set(name,(counts.get(name)||0)+1);}
      saved.forEach((pin,i)=>{
        let node=nodes.get(pin.key);
        if(!node)nodes.set(pin.key,node=make(pin));
        if(list.children[i]!==node.pair)list.insertBefore(node.pair,list.children[i]||null);
        node.order.textContent=counts.get(caption(pin.label))>1?'#'+(i+1):'';
        if(action?.pin.key===pin.key)node.show.setAttribute('aria-current','true');
        else node.show.removeAttribute('aria-current');
      });
      if(!action?.control)return;
      const pressed=keep.has(action.pin.key),control=action.control;
      control.dataset.conversationPinned=String(pressed);
      if(control.updateFilePin){control.updateFilePin();return;}
      control.title=pressed?'Unpin file':'Pin file to this conversation';
      control.setAttribute('aria-label',control.title);control.setAttribute('aria-pressed',String(pressed));
    }
    function restore(){
      cancel();saved=[];
      try{
        const value=scope&&JSON.parse(localStorage.getItem(key()));
        // Read the original one-pin object without rewriting it on load.
        const pins=(Array.isArray(value)?value:[value]).filter(valid);
        saved=[...new Map(pins.map(p=>[p.key,p])).values()];
      }catch(_){}
      paint();
    }
    function save(pins){
      if(!scope||!current())return false;
      try{if(pins.length)localStorage.setItem(key(),JSON.stringify(pins));else localStorage.removeItem(key());}
      catch(_){root.showToast?.('Could not save the file pin. Check device storage.',true);return false;}
      cancel();saved=pins;paint();return true;
    }
    listen(root,'storage',event=>{if(scope&&(!event.key||event.key===key()))restore();});
    function bind(page){
      const next=digest(page?.file_pin_scope)?page.file_pin_scope:null,token=prefix(page);
      if(next===scope&&token===file)return;
      action?.control?.remove();action=null;
      scope=next;file=token;snapshot=page?.mode==='snapshot';restore();
    }
    function preview(ref,record){
      cancel();action=null;
      if(!scope||!file||!current()||ref.note||ref.media)return;
      // A prose path alone has no grant. Inline images have an exact recorded
      // target; step images and thumbnails may arrive without their event.
      const event=ref.path?ref.origin:record||[...events()].find(row=>items(row).some(item=>item.id===ref.id));
      if(!position(event?.id))return;
      const item=ref.path?event.markdown_images?.find(image=>image.target===ref.path):
        items(event).find(item=>item.id===ref.id);
      if(!digest(item?.file_pin_key)||typeof ref.label!=='string'||!ref.label)return;
      const pin={row:event.id,key:item.file_pin_key,label:ref.label.split('/').pop().slice(0,160)};
      const entry=action={pin,
        async renew(signal){
          const name=current();
          if(!name||entry!==action)return;
          const found=await lookup(pin,name,signal);
          if(entry===action&&current()===name)return found?.item.id;
        },
        click(){
          if(action!==entry)return;
          if(nodes.has(pin.key))save(saved.filter(p=>p.key!==pin.key));
          else if(save([...saved,pin]))list.scrollLeft=list.scrollWidth;
        },
        attach(control){if(action!==entry){control.remove();return;}entry.control=control;paint();},
      };
      return entry;
    }
    // Both a pin and an expired chip must still match the original recording,
    // row and exact item. A cursor lookup also reaches older loaded messages.
    async function lookup(pin,name,signal){
      return lookupRecorded(source,name,{...pin,scope,file,snapshot},signal);
    }
    async function reopen(pin,show){
      const name=current();
      if(!name||!file)return;
      cancel();
      const mine=request=new AbortController();
      show.disabled=true;reason.textContent='';
      try{
        const found=await lookup(pin,name,mine.signal);
        if(mine!==request||current()!==name)return;
        if(!found){
          reason.textContent='The original message or file is no longer available in this conversation.';return;
        }
        const {item,event}=found;
        const ref=item.label?item:{...item,kind:'image',label:item.target.split('/').pop()};
        open(ref,event);
      }catch(error){
        if(mine===request&&current()===name)reason.textContent=error.message||'Could not read the original message.';
      }finally{
        if(mine===request){request=null;show.disabled=false;}
      }
    }
    function pinAction(ref,event){
      const peer=source.peerPdf?.()===true;
      const row=ref.origin||event||[...events()].find(e=>items(e).some(i=>i.id===ref.id));
      const slots=row?located(row).filter(({item})=>ref.id?item.id===ref.id:ref.path&&item.target===ref.path):[];
      if(slots.length===1){
        const {item,kind,index,count}=slots[0];
        if(digest(item.image_origin))origins.set(ref,{peer,row:row.id,kind,index,count,origin:item.image_origin,
          ...(peer?{}:{file,scope,snapshot,key:item.file_pin_key,name:current()}),id:item.id||item.ref});
      }
      const local=preview(ref,event),agent=current();
      if(!root.fileTabs||!agent)return local;
      if(ref.mailPath||ref.localSticker)return root.fileTabs.mailPin(ref);
      if(local)return root.fileTabs.choose({kind:'record',agent,scope,...local.pin},local,agent);
      if(ref.path&&!ref.note&&!ref.media&&!ref.remote)
        return root.fileTabs.choose({kind:'path',path:ref.path,label:ref.label},null,agent);
    }
    function adopt(file){
      if(current()!==file.agent||scope!==file.scope||!valid(file))return false;
      const {key,row,label}=file;
      if(!nodes.has(key)&&!save([...saved,{key,row,label}]))return false;
      reopen({key,row,label},nodes.get(key).show);
      return true;
    }
    return {bind,adopt,preview:pinAction,cancel(){action=null;cancel();}};
  }
  root.OrreryConversationFilePin=Object.freeze({mount,lookupRecorded,origin:ref=>origins.get(ref)});
})(window);
