/* One recorded file per local conversation. Never save a path or a live grant. */
(function(root){
  'use strict';
  const digest=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
  const position=value=>typeof value==='string'&&/^\d{1,20}(?::\d{1,20}:\d{1,20})?$/.test(value);
  const prefix=page=>/^([0-9a-f]{24}):/.exec(page?.after)?.[1];
  const items=event=>[...(event.references||[]),...(event.markdown_images||[]),event.step?.image].filter(Boolean);
  function mount({scroll,source,current,events,open,listen}){
    let scope,file,snapshot,saved,action,request;
    const bar=document.createElement('div'),label=document.createElement('span'),reason=document.createElement('span');
    bar.className='conversation-file-pin';
    function button(icon,title,click){
      const node=document.createElement('button');
      node.type='button';node.className='oc-btn oc-btn--quiet oc-btn--s';
      node.innerHTML=root.OrreryIcons.markup(icon);node.title=title;node.setAttribute('aria-label',title);
      node.addEventListener('click',click);bar.append(node);return node;
    }
    const show=button('pin','Open pinned file',reopen);
    show.classList.add('oc-btn--auto','oc-btn--text');label.dataset.demoPath='';show.append(label);
    show.removeAttribute('aria-label');  // The file name it shows is its name.
    button('close','Unpin file',()=>{if(save(null))scroll.focus({preventScroll:true});});
    reason.setAttribute('role','status');bar.append(reason);
    const key=()=>'oc-pinned-file:'+scope;
    function cancel(){
      request?.abort();request=null;show.disabled=false;reason.textContent='';
    }
    function paint(){
      // Without a pin the conversation gains no row or hidden buttons. A row in
      // place never moves, because one of its buttons may hold the focus.
      if(!saved)bar.remove();else if(!bar.parentNode)scroll.before(bar);
      label.textContent=saved?.label||'';
      if(!action?.control)return;
      const pressed=action.pin.key===saved?.key,control=action.control;
      control.title=pressed?'Unpin file':saved?'Replace pinned file':'Pin file to this conversation';
      control.setAttribute('aria-label',control.title);control.setAttribute('aria-pressed',String(pressed));
    }
    function restore(){
      cancel();saved=null;
      try{
        const pin=scope&&JSON.parse(localStorage.getItem(key()));
        if(digest(pin?.key)&&position(pin.row)&&typeof pin.label==='string'&&pin.label&&pin.label.length<=160)saved=pin;
      }catch(_){}
      paint();
    }
    function save(pin){
      if(!scope||!current())return false;
      try{if(pin)localStorage.setItem(key(),JSON.stringify(pin));else localStorage.removeItem(key());}
      catch(_){root.showToast?.('Could not save the file pin. Check device storage.',true);return false;}
      cancel();saved=pin;paint();return true;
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
        click(){if(action===entry)save(saved?.key===pin.key?null:pin);},
        attach(control){if(action!==entry){control.remove();return;}entry.control=control;paint();},
      };
      return entry;
    }
    async function reopen(){
      const name=current(),pin=saved;
      if(!name||!pin||!file||request)return;
      const mine=request=new AbortController();
      show.disabled=true;reason.textContent='';
      try{
        // A new launch can change the cursor prefix. Use the current record
        // and match the original row and item, even outside the loaded window.
        const page=await source.read(name,{signal:mine.signal,...(snapshot?{}:{after:file+':'+pin.row,limit:1})});
        if(mine!==request||current()!==name)return;
        const event=page.events.find(row=>row.id===pin.row);
        const item=event&&items(event).find(value=>value.file_pin_key===pin.key);
        if(page.file_pin_scope!==scope||prefix(page)!==file||!item){
          reason.textContent='The original message or file is no longer available in this conversation.';return;
        }
        const ref=item.label?item:{...item,kind:'image',label:item.target.split('/').pop()};
        open(ref,event);
      }catch(error){
        if(mine===request&&current()===name)reason.textContent=error.message||'Could not read the original message.';
      }finally{
        if(mine===request){request=null;show.disabled=false;}
      }
    }
    return {bind,preview,cancel};
  }
  root.OrreryConversationFilePin=Object.freeze({mount});
})(window);
