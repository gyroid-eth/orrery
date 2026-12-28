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
  const iconFor=icon=>icon==='tab'
    ?'<svg class="oc-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="2.75" y="4" width="18.5" height="16" rx="2.5"/><path d="M3 10h3l1.3-3h6.4l1.3 3h6"/></svg>'
    :OrreryIcons.markup(icon);
  function button(icon,title,run){
    const b=document.createElement('button');
    b.type='button';b.className='oc-btn oc-btn--quiet oc-btn--s';
    b.title=title;b.setAttribute('aria-label',title);b.innerHTML=iconFor(icon);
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
    node.className='file-tab session-label';
    const open=entry.open=button('file-text',root.OrreryDemo?.on?'Open file tab':file.label,e=>activate(entry,e));
    entry.caption=withText(open,file.label);
    open.onkeydown=e=>{if(e.key==='Delete'){e.preventDefault();remove(entry);}};
    const mark=document.createElement('span');mark.className='split-mark';mark.textContent='⊞';
    node.append(open,mark,button('close','Close file tab',()=>remove(entry)));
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
    if(active===entry){leave();renderStage();}
    if(splitFiles.includes(entry))toggleSplit(entry);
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

  let active=null,selectedFile=null;
  // The conversation remains the recipient when a file cell takes focus.
  function selectCell(event){
    const cell=event.target.closest('.split-cell');
    if(cell)selectedFile=cell.fileEntry||null;
  }
  stageEl.addEventListener('pointerdown',selectCell,true);
  stageEl.addEventListener('focusin',selectCell,true);
  function closeCurrent(){
    const entry=active||(splitVisible&&(selectedFile||(!splitSessions.length&&splitFiles[0])));
    if(!entry)return false;
    remove(entry);
    return true;
  }
  function closeAll(){
    if(!entries.size||!save([]))return false;
    leave();
    for(const entry of entries.values()){stop(entry);entry.cell?.remove();}
    splitFiles.length=0;entries.clear();strip.replaceChildren();labels();
    return true;
  }
  function stop(entry){
    if(!entry.panel)return;
    entry.open.removeAttribute('aria-current');
    entry.node.classList.remove('active-session');
    entry.request.abort();entry.viewer?.dispose();entry.viewer=null;
    entry.panel.remove();entry.panel=null;
  }
  function leave(){
    selectedFile=null;
    if(!active)return;
    stop(active);active=null;
  }
  function activate(entry,event){
    if(isSplitToggle(event))return toggleSplit(entry);
    if(active===entry&&!entry.panel.querySelector('.file-sheet-status,.conversation-preview-notice:not(:empty)'))return;
    leave();splitVisible=false;active=entry;
    stop(entry);blurTerminalFocus();renderStage();
    show(entry,document.querySelector('.screen'));
  }
  function addCell(entry){
    entry.cell=document.createElement('div');entry.cell.className='split-cell file-cell';
    entry.cell.fileEntry=entry;entry.slot=splitCount();splitFiles.push(entry);
  }
  function startSplit(){
    if(!active||splitCount())return;
    const entry=active;leave();addCell(entry);
  }
  function toggleSplit(entry,agent){
    const i=splitFiles.indexOf(entry);
    if(i>=0){
      splitFiles.splice(i,1);entry.cell.remove();entry.cell=null;
      if(active!==entry)stop(entry);
      if(splitVisible&&splitCount()===1&&splitSessions.length){
        replaceSplitSessions([]);splitVisible=false;focusedSplitSession=null;
      }
      if(!splitCount())splitVisible=false;
      renderStage();return;
    }
    const session=agent||activeSession();
    if(active&&active!==entry)startSplit();
    const initial=!splitVisible&&!splitFiles.length&&!splitSessions.length&&session&&
      (paneIdForSession(session)||remoteTabs.has(session));
    if(splitCount()>=MAX_SPLIT_SESSIONS){showToast('Split limit reached.',true);return;}
    leave();
    if(initial)replaceSplitSessions([session]);
    addCell(entry);
    splitVisible=true;
    if(splitSessions.length===1&&activeSession()!==splitSessions[0])focusSplitSession(splitSessions[0]);
    else renderStage();
  }
  function sync(members){
    if(selectedFile&&!members.includes(selectedFile))selectedFile=null;
    for(const entry of entries.values()){
      entry.node.classList.toggle('split-member',splitFiles.includes(entry));
      if(members.includes(entry)){
        if(!entry.panel)show(entry,entry.cell);
      }else if(entry!==active){stop(entry);entry.cell?.remove();}
    }
  }
  function dragTitle(entry,title){
    if(!title||!entry.cell)return;
    title.addEventListener('pointerdown',e=>beginSplitLabelPointer(e,entry,title));
    title.addEventListener('pointermove',updateSplitLabelDrag);
    title.addEventListener('pointerup',e=>finishSplitLabelDrag(e));
    title.addEventListener('pointercancel',e=>finishSplitLabelDrag(e,{cancel:true}));
  }
  async function show(entry,parent){
    const full=parent!==entry.cell;
    if(full){entry.open.setAttribute('aria-current','page');entry.node.classList.add('active-session');}
    entry.open.scrollIntoView({block:'nearest',inline:'nearest'});
    const request=entry.request=new AbortController(),{signal}=request;
    const panel=entry.panel=document.createElement('section');
    panel.className='conversation-panel file-sheet';
    panel.setAttribute('aria-label','File tab');
    const status=document.createElement('div');status.className='file-sheet-status';status.role='status';
    const notes=document.createElement('div');notes.className='file-notes';
    status.textContent='Loading preview…';panel.append(status,notes);
    parent.append(panel);
    if(panel.isConnected){root.pinDeck?.place();promptCard.refresh();}
    try{
      await Promise.all([loadCockpitMarkdown(),loadCockpitAsset('script','src','conversation_preview.js'),
        conversationView.ready()]);
      if(signal.aborted)return;
      const source=new OrreryConversationSource.Source();
      Object.assign(source,localHtmlActions(source));
      const {ref,record,saved}=await resolve(entry.file,source,signal);
      if(signal.aborted)return;
      const body=document.createElement('div');body.className='file-sheet-body';
      const scroll=document.createElement('div');scroll.className='conversation-scroll';scroll.hidden=true;
      const host=document.createElement('aside');host.className='conversation-preview';
      body.append(scroll,host);status.replaceWith(body);
      const owner=()=>root.pinDeck?.owner(),session=activeSession(),id=owner();
      const current=()=>!signal.aborted&&!!id&&owner()===id&&session===activeSession()&&
        !activeRemoteTab()&&canAddDocumentNotes(session);
      const events=document.createElement('div');events.className='conversation-events';scroll.append(events);
      const quotes=root.OrreryQuoteBox?.mount({panel,scroll,ready:current,
        key:()=>String(id).replace(/^orrery\.desktop\.pins\.v1:/,''),row:()=>null});
      signal.addEventListener('abort',()=>quotes?.dispose(),{once:true});
      const viewer=entry.viewer=OrreryConversationPreview.mount({host,source,openExternalUrl,
        quoteFile:quotes?.showFile,captureMailOwner:()=>current,
        conversationKey:()=>id,canAddDocumentNotes:current,
        capturePdfEditOwner:()=>current()?current:null,openPdfUrl:openExternalUrl,
        canStagePdfRegions:()=>current()&&canStagePdfRegions(session),
        onDocumentReference:(value,clear,options)=>{
          const isCurrent=()=>current()&&(!options?.pdfViewIsCurrent||options.pdfViewIsCurrent());
          if(!isCurrent())return false;
          return root.pinDeck.add({...value,kind:'document',agent:session,isCurrent},clear,{append:true});
        },
        onFilePin:r=>r===ref?choose(entry.file,null,null,entry):null,
        onClose:()=>{
          if(signal.aborted)return;
          if(full){leave();renderStage();}else toggleSplit(entry);
        },returnFocus:()=>entry.open});
      viewer.setVisible(true);
      await viewer.open(ref,{record,saved});
      if(!full&&!signal.aborted)dragTitle(entry,host.querySelector('.conversation-preview-title'));
    }catch(error){
      if(signal.aborted)return;
      status.textContent=error.message||'File unavailable.';
      status.append(button('reboot','Retry preview',()=>{stop(entry);show(entry,parent);}));
      if(!full)status.append(button('close','Close pane',()=>toggleSplit(entry)));
      panel.firstElementChild.replaceWith(status);
    }
  }

  function choose(file,local=null,agent=null,sheet=null){
    file=locator(file);
    if(!file)return local;
    let control;
    const item=()=>entries.get(key(file));
    const split=()=>splitVisible&&splitFiles.includes(item());
    const here=()=>local?.control?.dataset.conversationPinned==='true';
    function paint(){
      const where=[here()?'conversation':'',split()?'split':item()?'tab':''].filter(Boolean);
      control.title=where.length?'Pinned to '+where.join(' and '):'Pin file';
      control.setAttribute('aria-label',control.title);
      control.setAttribute('aria-pressed',String(Boolean(where.length)));
      control.dataset.location=where.join(' ');
      const marks=control.querySelector('.pin-locations')||document.createElement('span');
      marks.className='pin-locations';marks.setAttribute('aria-hidden','true');
      marks.innerHTML=where.map(place=>iconFor(place==='split'?'columns':place==='tab'?'tab':'message')).join('');
      if(!marks.parentNode)control.append(marks);
    }
    function remember(entry){
      const host=control.closest('.conversation-preview');
      if(!host)return;
      const body=host.querySelector('.conversation-preview-content');
      entry.reading={top:body.scrollTop,left:body.scrollLeft,page:host.querySelector('[aria-label="PDF page"]')?.value,
        edit:host.matches('[data-markdown-edit],[data-pdf-pages],[data-image-edit]')};
      if(!sheet)host.querySelector('.conversation-preview-close').click();
    }
    async function conversation(){
      if(local)return local.click();
      const view=await conversationView.ready();
      if(!control.isConnected||!view)return;
      remember(sheet);
      if(splitFiles.includes(sheet))toggleSplit(sheet);
      focusSession(file.agent);
      view.open();
      if(!await view.pinFile(file)){
        if(activeSession()===file.agent&&item()===sheet)activate(sheet);
        showToast('Original conversation unavailable.',true);
      }
    }
    function click(){
      const menu=document.createElement('div');
      menu.className='file-pin-menu';menu.popover='auto';
      menu.setAttribute('role','group');menu.setAttribute('aria-label','Pin file');
      function option(icon,text,pressed,run){
        const b=button(icon,text,()=>{
          menu.hidePopover();
          // Changing the layout can also dispose a neighbouring preview.
          const edit=document.querySelector('.conversation-preview:not([hidden]) > [aria-label="Replace text"]');
          if(edit&&!(local&&icon==='message')){
            edit.focus({preventScroll:true});showToast('Save or cancel the text edit first.',true);return;
          }
          run();paint();
        });
        withText(b,text).removeAttribute('data-demo-path');
        if(pressed!==null)b.setAttribute('aria-pressed',String(pressed));
        menu.append(b);return b;
      }
      if(local||sheet&&file.kind==='record'&&paneIdForSession(file.agent)&&!remoteTabs.has(file.agent))
        option('message',file.agent,here(),conversation);
      option('tab','Tab',!!item()&&!split(),()=>{
        if(sheet&&active===sheet)return;
        const entry=ensure(file);
        if(!entry)return;
        remember(entry);
        if(splitFiles.includes(entry))toggleSplit(entry);
        activate(entry);
      });
      const columns=option('columns','Split',split(),()=>{
        if(split()&&sheet)return;
        const member=splitFiles.includes(item());
        if(!member&&splitCount()>=MAX_SPLIT_SESSIONS){showToast('Split limit reached.',true);return;}
        const entry=ensure(file);
        if(!entry)return;
        remember(entry);
        if(member)restoreSplit();else toggleSplit(entry,agent);
        if(split())selectedFile=entry;
      });
      columns.disabled=!splitCount()&&!activeSession()&&(!active||active===sheet);
      control.after(menu);menu.showPopover();
      const box=control.getBoundingClientRect();
      menu.style.left=Math.max(4,Math.min(box.right-menu.offsetWidth,innerWidth-menu.offsetWidth-4))+'px';
      menu.style.top=Math.max(4,box.bottom+menu.offsetHeight+6<innerHeight?box.bottom+4:box.top-menu.offsetHeight-4)+'px';
      menu.ontoggle=e=>{if(e.newState==='closed')menu.remove();};
      menu.onkeydown=e=>{
        if(e.key==='Escape'){
          e.preventDefault();e.stopPropagation();menu.hidePopover();control.focus({preventScroll:true});return;
        }
        if(!['ArrowDown','ArrowUp'].includes(e.key))return;
        e.preventDefault();const buttons=[...menu.querySelectorAll('button:enabled')];
        buttons[(buttons.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus();
      };
      menu.firstChild.focus();
    }
    return {click,renew:local?.renew,attach(b){
      control=b;local?.attach(b);
      control.setAttribute('aria-haspopup','true');
      control.updateFilePin=paint;paint();
      const entry=item(),reading=entry?.reading;
      if(!reading)return;
      delete entry.reading;
      const host=b.closest('.conversation-preview'),body=host.querySelector('.conversation-preview-content');
      const page=host.querySelector('[aria-label="PDF page"]');
      // PDF notes read the initial page when the editor opens.
      if(page&&reading.page)page.value=reading.page;
      if(reading.edit)host.querySelector('[aria-label="Add notes"][aria-pressed="false"]')?.click();
      body.scrollTo(reading.left,reading.top);
    }};
  }
  document.addEventListener('oc:file-tabs',()=>{
    for(const b of document.querySelectorAll('.conversation-file-pin-action'))b.updateFilePin?.();
  });
  function mailPin(ref){
    if(ref.mailPath||ref.localSticker)return choose({kind:'mail',path:ref.path,label:ref.label});
  }
  function splitRecord(file){
    const entry=ensure(file);if(entry)toggleSplit(entry,file.agent);
  }
  root.fileTabs=Object.freeze({choose,mailPin,sync,leave,closeCurrent,closeAll,startSplit,splitRecord,get active(){return active;}});
  try{
    const files=JSON.parse(localStorage.getItem(storage));
    if(Array.isArray(files))for(const f of files){
      const file=locator(f);if(file&&!entries.has(key(file)))add(file);
    }
  }catch(_){}
  if(entries.size)labels();
})(window);
