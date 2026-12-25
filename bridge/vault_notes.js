/* The Obsidian button beside a vault note. Every place that shows a note calls
   mark(); the paths are asked about together, never one request per note. */
(function(root){
  'use strict';
  const KEY='orrery.obsidian-button.v1',URL_PATH='/telemetry/obsidian',BATCH=200,STALE=30000;
  const GEM='<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M9.6 1.6 5 4.6l-.6 4.2L2.6 11l3.6 3.4 5 .2 2.2-4.4-1.2-3.4z"/><path d="M9.6 1.6 8.8 6l3.4.8M8.8 6 4.4 8.8M8.8 6l-2.6 8.4"/></svg>';
  const known=new Map(),waiting=new Map();
  let available=null,timer=0;  // null until the first answer
  const wanted=()=>{try{return localStorage.getItem(KEY)!=='off';}catch(_){return true;}};
  async function post(body,signal){
    const response=await fetch(URL_PATH,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
    const data=await response.json().catch(()=>null);
    if(!response.ok||data?.ok!==true)throw new Error(data?.error||'Could not open Obsidian');
    return data;
  }
  function show(element,path,inline){
    if(!element.isConnected||element.nextElementSibling?.classList.contains('vault-note-open'))return;
    const button=document.createElement('button');button.type='button';
    button.className='vault-note-open'+(inline?' vault-note-inline':'');
    button.title='Open in Obsidian';button.setAttribute('aria-label','Open in Obsidian');button.innerHTML=GEM;
    button.addEventListener('click',event=>{
      event.preventDefault();event.stopPropagation();
      post({open:path}).catch(error=>root.showToast?.(error.message,true));
    });
    if(!inline){
      // Keep the button with its chip when the row wraps.
      const pair=document.createElement('span');pair.className='vault-note-pair';
      element.replaceWith(pair);pair.append(element,button);
    }else element.after(button);
  }
  async function ask(){
    timer=0;
    const batch=[...waiting].slice(0,BATCH);
    for(const [path] of batch)waiting.delete(path);
    if(waiting.size)timer=setTimeout(ask,0);
    let notes=[];
    try{notes=(await post({paths:batch.map(([path])=>path)})).notes||[];}catch(_){return;}
    batch.forEach(([path,places],index)=>{
      known.set(path,{here:notes[index]===true,at:Date.now()});
      if(notes[index]===true)for(const [element,inline] of places)show(element,path,inline);
    });
    while(known.size>2000)known.delete(known.keys().next().value);
  }
  /* inline: the button waits for the pointer or Tab and never moves the text. */
  function mark(element,path,{inline=false}={}){
    if(available===false||typeof path!=='string'||!/\.md$/i.test(path))return;
    const saved=known.get(path);
    if(saved&&Date.now()-saved.at<STALE){
      // The caller attaches the element after this returns.
      if(saved.here)queueMicrotask(()=>show(element,path,inline));
      return;
    }
    if(!waiting.has(path))waiting.set(path,[]);
    waiting.get(path).push([element,inline]);
    if(available&&!timer)timer=setTimeout(ask,40);
  }
  function mountSetting(){
    const template=document.getElementById('obsidianSettings');
    if(!template||document.querySelector('[data-settings-block="obsidian"]'))return;
    template.after(template.content.cloneNode(true));
    const select=document.getElementById('obsidianButton');select.value=wanted()?'on':'off';
    document.documentElement.classList.toggle('vault-notes-off',!wanted());
    select.addEventListener('change',()=>{
      try{localStorage.setItem(KEY,select.value);}catch(_){}
      document.documentElement.classList.toggle('vault-notes-off',select.value==='off');
    });
  }
  /* For the sticker helper on the Mac, which cannot read the setting: say whether
     the button belongs beside this note, or open the note. */
  async function sticker(path,open){
    if(available===false||!wanted())return 'none';
    if(open)return post({open:path}).then(()=>'opened',()=>'failed');
    return (await post({paths:[path]})).notes?.[0]===true?'here':'none';
  }
  /* A sticker of another computer names its note as "Vault/inside.md". The path of the copy
     here, or null. The name of the file waits for this answer, so do not wait long. */
  async function named(note){
    if(available===false||!wanted()||typeof note!=='string')return null;
    return post({named:note},AbortSignal.timeout(3000)).then(data=>data.path||null,()=>null);
  }
  // Without Obsidian on this computer, neither the buttons nor the setting exist.
  const ready=post({paths:[]}).then(data=>{available=data.available===true;}).catch(()=>{available=false;}).then(()=>{
    if(!available){waiting.clear();return;}
    mountSetting();if(waiting.size&&!timer)timer=setTimeout(ask,0);
  });
  root.OrreryVaultNotes=Object.freeze({mark,sticker,named,ready});
})(window);
