/* Files stay in the browser draft until the operator submits it. */
(function(root){
  'use strict';
  const imageTypes=new Set(['jpg','jpeg','png','webp']);
  const maxFiles=5,mebibyte=1024*1024,fileLimit=50;
  const clipboardImageExtensions={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'};
  function pathName(path){
    return typeof path==='string'&&/^\/(?:[^\x00-\x1f\x7f-\x9f]+)$/u.test(path)?path.split('/').pop():'';
  }
  function eventFiles(data){
    const files=Array.from(data?.files||[]);
    if(!files.length)for(const item of Array.from(data?.items||[])){
      const file=item.kind==='file'&&item.getAsFile();
      if(file)files.push(file);
    }
    return files.map(file=>{
      const extension=clipboardImageExtensions[file.type];
      if(pathName(file.path)||!extension||kindFor(file).kind==='image')return file;
      return new File([file],file.name?file.name+'.'+extension:'Clipboard image.'+extension,
        {type:file.type,lastModified:file.lastModified});
    });
  }
  function snapshotFiles(attachments){
    if(!Array.isArray(attachments))return [];
    return attachments.slice(0,maxFiles).flatMap(item=>{
      if(typeof item?.name!=='string'||item.name.length>256||/[\\/]/u.test(item.name)||
         typeof item.data!=='string'||!item.data)return [];
      const format=kindFor({name:item.name});
      if(item.data.length>4*Math.ceil(format.maxBytes/3))return [];
      try{
        const binary=atob(item.data),bytes=new Uint8Array(binary.length);
        for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);
        return [new File([bytes],item.name,{type:item.type||'',lastModified:item.modified||0})];
      }catch(_){return [];}
    });
  }
  function kindFor(file){
    const dot=file.name.lastIndexOf('.');
    const suffix=dot>0?file.name.slice(dot+1).toLowerCase():'';
    const extension=/^[a-z0-9]{1,32}$/.test(suffix)?suffix:'';
    if(imageTypes.has(extension))return {kind:'image',extension,maxBytes:fileLimit*mebibyte};
    return {kind:'file',extension,maxBytes:fileLimit*mebibyte};
  }
  function dataFor(file){
    return new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onload=()=>resolve(String(reader.result).split(',',2)[1]);
      reader.onerror=()=>reject(new Error('Could not read the selected file.'));
      reader.readAsDataURL(file);
    });
  }
  function mount({host,clip,picker,list,onChange,onError,mayEdit,covered=()=>false,revokeOnRemove=true}){
    let entries=[],dragDepth=0,pending=false,clearGen=0,pickerGen=null;
    const node=(tag,cls)=>{
      const el=document.createElement(tag);el.className=cls;return el;
    };
    function clear(){
      clearGen+=1;
      pending=false;
      for(const entry of entries)if(entry.preview)URL.revokeObjectURL(entry.preview);
      entries=[];paint();
    }
    // Files added while the others were on their way stay.
    function drop(sent){
      for(const entry of sent)if(entry.preview)URL.revokeObjectURL(entry.preview);
      entries=entries.filter(entry=>!sent.includes(entry));paint();
    }
    // Load caller-owned entries without revoking their preview URLs.
    function load(saved){
      clearGen+=1;
      pending=false;
      entries=Array.isArray(saved)?saved.slice():[];
      paint();
    }
    // Hand ownership of current entries to the caller without revoking URLs.
    function take(){
      clearGen+=1;
      pending=false;
      const picked=entries.slice();
      entries=[];paint();
      return picked;
    }
    function paint(){
      list.hidden=!entries.length;
      list.replaceChildren(...entries.map(entry=>{
        const item=node('li','prompt-attachment'),label=node('span','prompt-file-name');
        const remove=node('button','prompt-file-remove');
        let icon;
        if(entry.preview){
          icon=node('img','prompt-file-preview');icon.src=entry.preview;icon.alt='';
        }else{
          const svg='http://www.w3.org/2000/svg';
          icon=document.createElementNS(svg,'svg');icon.classList.add('prompt-file-icon');
          icon.setAttribute('viewBox','0 0 16 18');icon.setAttribute('aria-hidden','true');
          const line=document.createElementNS(svg,'path');
          line.setAttribute('d',entry.extension==='pdf'?'M3 1h6l4 4v12H3z M9 1v5h4 M5 13l2-3 1 3 3-1':
            'M3 1h6l4 4v12H3z M9 1v5h4 M5 10h6 M5 13h5');
          line.setAttribute('stroke','currentColor');line.setAttribute('fill','none');icon.append(line);
        }
        label.textContent=entry.name;item.title=entry.name;
        remove.type='button';remove.textContent='×';remove.title='Remove '+entry.name;
        remove.setAttribute('aria-label',remove.title);
        remove.onclick=()=>{
          if(!mayEdit())return;
          entries=entries.filter(value=>value!==entry);
          if(revokeOnRemove&&entry.preview)URL.revokeObjectURL(entry.preview);
          paint();clip.focus({preventScroll:true});
        };
        item.append(icon,label,remove);
        return item;
      }));
      onChange();
    }
    function append(entry){
      if(entries.length===maxFiles){onError('Attach up to '+maxFiles+' files.');return false;}
      entries.push(entry);return true;
    }
    function appendPath(path){
      const name=pathName(path);
      if(!name||entries.some(entry=>entry.path===path))return true;
      return append({path,name,kind:'file',extension:kindFor({name}).extension});
    }
    function addPaths(paths){
      if(!mayEdit())return;
      for(const path of paths)if(!appendPath(path))break;
      paint();
    }
    function add(files){
      if(!mayEdit())return;
      const errors=[];
      for(const file of Array.from(files)){
        const format=kindFor(file);
        if(file.size>format.maxBytes&&pathName(file.path)){
          if(!appendPath(file.path))break;
          continue;
        }
        if(!file.size){errors.push(file.name+' is empty.');continue;}
        if(file.size>format.maxBytes){
          errors.push(file.name+' exceeds '+format.maxBytes/mebibyte+' MiB.');continue;
        }
        if(entries.some(entry=>entry.file&&entry.name===file.name&&entry.file.size===file.size&&entry.file.lastModified===file.lastModified))continue;
        const mime=format.extension==='jpg'||format.extension==='jpeg'?'image/jpeg':'image/'+format.extension;
        const preview=format.kind==='image'?URL.createObjectURL(file.slice(0,file.size,mime)):null;
        if(!append({file,name:file.name,...format,preview})){
          if(preview)URL.revokeObjectURL(preview);
          break;
        }
      }
      if(errors.length)onError(errors.join(' '));
      paint();
    }
    // A covered draft can finish a prior paste or file choice, but cannot start another.
    const mayStart=()=>!covered()&&mayEdit();
    clip.onclick=()=>{
      if(mayStart()&&!pending){pickerGen=clearGen;picker.click();}
    };
    picker.addEventListener('cancel',()=>{pickerGen=null;});
    picker.onchange=()=>{
      const stale=pickerGen!==null&&pickerGen!==clearGen;
      pickerGen=null;
      if(stale){picker.value='';return;}
      add(picker.files);picker.value='';
    };
    const dropping=event=>Array.from(event.dataTransfer?.types||[]).includes('Files');
    host.addEventListener('dragenter',event=>{
      if(!dropping(event))return;
      event.preventDefault();dragDepth++;
      host.toggleAttribute('data-dragging',mayStart());
    });
    host.addEventListener('dragover',event=>{
      if(!dropping(event))return;
      event.preventDefault();event.dataTransfer.dropEffect=mayStart()?'copy':'none';
    });
    host.addEventListener('dragleave',event=>{
      if(!dropping(event))return;
      dragDepth=Math.max(0,dragDepth-1);
      if(!dragDepth)host.removeAttribute('data-dragging');
    });
    host.addEventListener('drop',event=>{
      if(!dropping(event))return;
      event.preventDefault();dragDepth=0;host.removeAttribute('data-dragging');
      if(!covered())add(event.dataTransfer.files);
    });
    async function paste(read){
      if(pending||!mayStart())return;
      const gen=clearGen;
      pending=true;onChange();
      try{
        const result=await read();
        if(gen!==clearGen||!mayEdit())return;
        const paths=Array.isArray(result.paths)?result.paths.filter(pathName):[];
        const snapshot=Array.isArray(result.attachments)?result.attachments:[];
        const files=snapshotFiles(snapshot);
        if(files.length)add(files);
        if(gen!==clearGen)return;
        if(paths.length)addPaths(paths);
        if(gen!==clearGen)return;
        const skipped=(result.skipped||0)+snapshot.length-files.length;
        if(result.oversized)onError('Clipboard selection exceeds the size limit (50 MiB, or 10 MiB for a clipboard-only image).');
        else if(result.error&&!files.length&&!paths.length)onError('Could not read clipboard attachments.');
        else if(skipped)onError(skipped===1?'1 clipboard item could not be attached.':skipped+' clipboard items could not be attached.');
        else if(!files.length&&!paths.length)onError('No files or images on the clipboard.');
      }catch(_){
        if(gen===clearGen&&mayEdit())onError('Could not read clipboard attachments.');
      }finally{
        if(gen===clearGen){pending=false;onChange();}
      }
    }
    return {add:files=>{if(!covered())add(files);},addPaths:paths=>{if(!covered())addPaths(paths);},
      clear,drop,load,take,paste,get choosing(){return pickerGen!==null;},get pending(){return pending;},get entries(){return entries.slice();}};
  }
  async function upload(target,entries,beforeSave=()=>{}){
    const paths=[];
    for(const entry of entries){
      const label=entry.name.slice(0,256);
      const body=entry.path?{...target,kind:'path',sourcePath:entry.path,label}:
        {...target,kind:entry.kind,data:await dataFor(entry.file),label};
      if(!entry.path&&entry.kind==='file')body.format=entry.extension;
      beforeSave();
      const response=await fetch('/telemetry/prompt-attachment',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),
      });
      const payload=await response.json();
      if(response.status===413||payload.error==='file_too_large'||payload.error==='image_too_large')
        throw new Error(entry.name+' exceeds 50 MiB.');
      const reasons={
        attachment_source_unreadable:'The original file could not be read. Select it using the attachment picker.',
        attachment_target_changed:'The target pane changed. Re-select the recipient and try again.',
        attachment_workspace_unavailable:'The agent workspace is unavailable. Reopen the agent and try again.',
        attachment_workspace_unwritable:'The agent workspace is not writable. Check its permissions and try again.',
        attachment_workspace_full:'The agent workspace is out of disk space. Free some space and try again.',
        image_folder_full:'The agent’s .orrery-input-images folder is full. Move old inputs you no longer need out of that folder and try again.',
        file_folder_full:'The agent’s .orrery-input-files folder is full. Move old inputs you no longer need out of that folder and try again.',
        image_invalid:'The image could not be decoded. Open it and export a new copy.',
        image_format_unsupported:'Export the image as a single-frame PNG, JPEG or WebP and try again.',
        image_pixels_too_large:'The image exceeds 24 megapixels. Resize it and try again.',
        image_decoder_unavailable:'Image decoding is unavailable on the cockpit host.',
      };
      if(!response.ok&&Object.hasOwn(reasons,payload.error))
        throw new Error(entry.name+': '+reasons[payload.error]);
      if(response.ok&&entry.path&&payload.original===true&&payload.path===entry.path){
        paths.push(payload.path);continue;
      }
      if(!response.ok||typeof payload.path!=='string'||!/^\.\/\.orrery-input-(?:images|files)\/[a-f0-9]{32}(?:\.[a-z0-9]{1,32})?$/.test(payload.path))
        throw new Error('Could not save '+entry.name+' in the agent workspace.');
      paths.push(payload.path);
    }
    return paths;
  }
  root.OrreryPromptAttachments=Object.freeze({mount,upload,eventFiles,kindFor});
})(window);
