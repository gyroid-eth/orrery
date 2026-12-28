/* Local file tabs. Persist only a locator, never a grant or preview contents. */
(function(root){
  'use strict';
  if(document.documentElement.classList.contains('pane-window'))return;
  const storage='oc-file-tabs-v1',entries=new Map();
  const strip=document.createElement('div');
  strip.className='file-tabs';tabsEl.append(strip);
  const key=f=>JSON.stringify(f.kind==='record'?[f.kind,f.scope,f.key]:[f.kind,f.path]);
  const digest=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
  function locator(f){
    if(typeof f?.label!=='string'||!f.label)return;
    const {kind,label,path,agent,scope,row,key}=f;
    if(kind==='record'&&digest(scope)&&digest(key)&&typeof agent==='string'&&typeof row==='string'&&/^\d{1,20}(?::\d{1,20}:\d{1,20})?$/.test(row))
      return {kind,label,agent,scope,row,key};
    if((kind==='path'||kind==='mail')&&typeof path==='string'&&path)return {kind,label,path};
  }
  function button(icon,title,run){
    const b=document.createElement('button');
    b.type='button';b.className='oc-btn oc-btn--quiet oc-btn--s';
    b.title=title;b.setAttribute('aria-label',title);b.innerHTML=OrreryIcons.markup(icon);
    b.addEventListener('click',run);return b;
  }
  function withText(b,name){
    b.classList.add('oc-btn--auto','oc-btn--text');
    const span=document.createElement('span');span.textContent=name;span.dataset.demoPath='';
    b.append(span);return span;
  }
  function save(files){
    try{
      if(files.length)localStorage.setItem(storage,JSON.stringify(files));else localStorage.removeItem(storage);
      return true;
    }catch(_){showToast('Could not save file tabs. Check device storage.',true);return false;}
  }
  function add(file){
    const node=document.createElement('div'),entry={file,node};
    node.className='file-tab';
    const open=entry.open=button('file-text',root.OrreryDemo?.on?'Open file tab':file.label,e=>activate(entry,e));
    entry.caption=withText(open,file.label);
    open.onkeydown=e=>{if(e.key==='Delete'){e.preventDefault();remove(entry);}};
    node.append(open,button('close','Close file tab',()=>remove(entry)));
    entries.set(key(file),entry);strip.append(node);return entry;
  }
  function labels(){
    const counts=new Map();
    for(const entry of entries.values()){
      const name=entry.file.label;
      entry.short=name.length>22?name.slice(0,10)+'…'+name.slice(-10):name;
      counts.set(entry.short,(counts.get(entry.short)||0)+1);
    }
    let i=0;
    for(const entry of entries.values()){
      i++;entry.caption.textContent=entry.short+(counts.get(entry.short)>1?' #'+i:'');
    }
    queueTabOverflow();
    document.dispatchEvent(new Event('oc:file-tabs'));
  }
  function ensure(file){
    const found=entries.get(key(file));
    if(found)return found;
    if(!save([...entries.values()].map(e=>e.file).concat(file)))return;
    const entry=add(file);labels();
    entry.open.scrollIntoView({block:'nearest',inline:'nearest'});return entry;
  }
  function remove(entry){
    const all=[...entries.values()],i=all.indexOf(entry);
    if(i<0||!save(all.filter(e=>e!==entry).map(e=>e.file)))return;
    if(active===entry)leave();
    entries.delete(key(entry.file));entry.node.remove();labels();
    (all[i+1]?.open||all[i-1]?.open||promptInput).focus();
  }

  // Only the selected file incurs I/O. A recorded file must still belong to
  // the same conversation and the same row, even after a launch change.
  async function resolve(file,source,signal){
    if(file.kind!=='record'){
      const {path,label}=file,ref={path,label};
      if(file.kind==='path')return {ref};
      const data=await source.mailPathPreview(path,{signal});
      return {ref:{...ref,mailPath:true},saved:{data}};
    }
    const unavailable=()=>new Error('Original message or file unavailable. Ask for the file to be shared again.');
    const read=async options=>{
      const page=await source.read(file.agent,{signal,...options});
      if(page.file_pin_scope!==file.scope)throw unavailable();
      return page;
    };
    let page=await read({limit:1});
    const prefix=/^([0-9a-f]{24}):/.exec(page.after)?.[1];
    if(!prefix)throw unavailable();
    if(page.mode!=='snapshot'&&!page.events.some(e=>e.id===file.row)){
      page=await read({after:prefix+':'+file.row,limit:1});
      if(!page.after?.startsWith(prefix+':'))throw unavailable();
    }
    const record=page.events.find(e=>e.id===file.row);
    const item=record&&[...(record.references||[]),...(record.markdown_images||[]),record.step?.image]
      .find(r=>r?.file_pin_key===file.key);
    if(!item)throw unavailable();
    const ref=item.label?item:{...item,kind:'image',label:file.label};
    return {ref,record};
  }

  let active=null;
  function leave(){
    if(!active)return;
    const entry=active;active=null;
    entry.open.removeAttribute('aria-current');
    entry.request.abort();entry.viewer?.dispose();entry.viewer=null;
    entry.panel.remove();entry.panel=null;
  }
  document.addEventListener('oc:focus-agent',leave);
  async function activate(entry,event){
    if(active===entry&&!event?.retry&&!entry.panel.querySelector('.file-sheet-status,.conversation-preview-notice:not(:empty)'))return;
    leave();active=entry;
    entry.open.setAttribute('aria-current','page');
    entry.open.scrollIntoView({block:'nearest',inline:'nearest'});
    const request=entry.request=new AbortController(),{signal}=request;
    const panel=entry.panel=document.createElement('section');
    panel.className='conversation-panel file-sheet';
    panel.setAttribute('aria-label','File tab');
    const status=document.createElement('div');status.className='file-sheet-status';status.role='status';
    status.textContent='Loading preview…';panel.append(status);
    document.querySelector('.screen').append(panel);
    try{
      await Promise.all([loadCockpitMarkdown(),loadCockpitAsset('script','src','conversation_preview.js'),
        conversationView.ready()]);
      if(signal.aborted)return;
      const source=new OrreryConversationSource.Source();
      const {ref,record,saved}=await resolve(entry.file,source,signal);
      if(signal.aborted)return;
      const body=document.createElement('div');body.className='conversation-body';
      const scroll=document.createElement('div');scroll.className='conversation-scroll';scroll.hidden=true;
      const host=document.createElement('aside');host.className='conversation-preview';
      body.append(scroll,host);panel.replaceChildren(body);
      const viewer=entry.viewer=OrreryConversationPreview.mount({host,source,openExternalUrl,
        onFilePin:r=>r===ref?choose(entry.file):null,
        onClose:()=>{if(!signal.aborted)leave();},returnFocus:()=>entry.open});
      viewer.setVisible(true);
      await viewer.open(ref,{record,saved});
    }catch(error){
      if(signal.aborted)return;
      status.textContent=error.message||'File unavailable.';
      status.append(button('reboot','Retry preview',()=>activate(entry,{retry:true})));
      panel.replaceChildren(status);
    }
  }

  function choose(file,local=null,agent=null){
    file=locator(file);
    if(!file)return local;
    let control;
    const pinned=()=>entries.has(key(file));
    const here=()=>local?.control?.dataset.conversationPinned==='true';
    function paint(){
      const where=[here()?'conversation':'',pinned()?'tab':''].filter(Boolean);
      control.title=where.length?'Pinned to '+where.join(' and '):'Pin file';
      control.setAttribute('aria-label',control.title);
      control.setAttribute('aria-pressed',String(Boolean(where.length)));
      control.dataset.location=where.join(' ');
      const marks=control.querySelector('.pin-locations')||document.createElement('span');
      marks.className='pin-locations';marks.setAttribute('aria-hidden','true');
      marks.innerHTML=where.map(place=>OrreryIcons.markup(place==='tab'?'browser':'message')).join('');
      if(!marks.parentNode)control.append(marks);
    }
    function toggle(){
      if(pinned())remove(entries.get(key(file)));else ensure(file);
      paint();
    }
    function click(){
      if(!agent){toggle();return;}
      const menu=document.createElement('div');
      menu.className='file-pin-menu';menu.popover='auto';
      menu.setAttribute('role','group');menu.setAttribute('aria-label','Pin file');
      function option(icon,text,pressed,run){
        const b=button(icon,text,()=>{menu.hidePopover();run();paint();});
        withText(b,text).removeAttribute('data-demo-path');
        if(pressed!==null)b.setAttribute('aria-pressed',String(pressed));
        menu.append(b);
      }
      if(local)option('message',agent,here(),local.click);
      option('browser','Tab',pinned(),toggle);
      control.after(menu);menu.showPopover();
      const box=control.getBoundingClientRect();
      menu.style.left=Math.max(4,Math.min(box.right-menu.offsetWidth,innerWidth-menu.offsetWidth-4))+'px';
      menu.style.top=Math.max(4,box.bottom+menu.offsetHeight+6<innerHeight?box.bottom+4:box.top-menu.offsetHeight-4)+'px';
      menu.ontoggle=e=>{if(e.newState==='closed')menu.remove();};
      menu.onkeydown=e=>{
        if(!['ArrowDown','ArrowUp'].includes(e.key))return;
        e.preventDefault();const buttons=[...menu.children];
        buttons[(buttons.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus();
      };
      menu.firstChild.focus();
    }
    return {click,attach(b){
      control=b;local?.attach(b);
      if(agent)control.setAttribute('aria-haspopup','true');
      control.updateFilePin=paint;paint();
    }};
  }
  document.addEventListener('oc:file-tabs',()=>{
    for(const b of document.querySelectorAll('.conversation-file-pin-action'))b.updateFilePin?.();
  });
  function mailPin(ref){
    if(ref.mailPath||ref.localSticker)return choose({kind:'mail',path:ref.path,label:ref.label});
  }
  root.fileTabs=Object.freeze({choose,mailPin});
  try{
    const files=JSON.parse(localStorage.getItem(storage));
    if(Array.isArray(files))for(const f of files){
      const file=locator(f);if(file&&!entries.has(key(file)))add(file);
    }
  }catch(_){}
  if(entries.size)labels();
})(window);
