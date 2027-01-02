/* Inert record renderer and preview outlet. Recorded references retain their
   grants; an explicit body-path click uses the local preview route. */
(function(root){
  'use strict';
  const MAX_TEXT=131072,INLINE_MARGIN=200;
  const recordedPdfUrl=token=>'/telemetry/conversation/markdown-media?media='+token;
  function fixedRecordedPdfMedia(token,media){
    return typeof token==='string'&&/^[A-Za-z0-9_-]{32}$/.test(token)&&media?.mime==='application/pdf'&&
      media.url===recordedPdfUrl(token);
  }
  // All Readers in this window share one playback slot.
  let reading=null;
  function mount({host,source,onActivate=()=>{},onBeforeOpen=()=>{},onClose=()=>{},onReference=null,
    onDocumentReference=null,canAddDocumentNotes=()=>false,onFilePin=null,returnFocus=null,openExternalUrl=null,mutate=fn=>fn(),capturePdfEditOwner=null,openPdfUrl=null,
    conversationKey=null,findShownPdf=()=>null,captureMailOwner=null,
    quoteFile=()=>{},
    canStagePdfRegions=()=>false,isRemoteContext=()=>false}){
    // sourceView: this reader's last Markdown/Source choice for .md previews.
    let request=null,generation=0,objectUrl=null,selected=null,sourceView=false,pdfDialog=null,pdfFull=null;
    const readingDocument=()=>reading?.owner===host;
    let pdfEditView=null,releasePdfPages=null,noticeTimer=0;
    let linkRequest=null,nativePreview=null,pdfRegionPicker=null,imageRegionPicker=null,disposePdfSpeech=null;
    // notePlace: the open note and where it is scrolled. A picture, or a PDF in full screen, opened inside it closes back to it.
    let notePlace=null,pictureOpen=false;
    // openPdf: keeps the PDF that is open the same as its saved file.
    let openPdf=null;
    // Edit of a Markdown file: it stands beside the conversation as a PDF does in Edit. Links, pictures and
    // Back stay in it; a file opened from the conversation starts without it.
    // openMarkdown: keeps the file in Edit the same as its saved file.
    let markdownEdit=false,openMarkdown=null;
    const noteHistory=[],documentView=root.OrreryConversationDocument;
    const create=(tag,cls,text)=>{const el=document.createElement(tag);el.className=cls;if(text!==undefined)el.textContent=text;return el;};
    function setLabel(el,text){
      el.textContent=text;
      if(el.classList.contains('conversation-preview-title'))el.title=text;
    }
    const fileLabel=(tag,cls,text)=>{const el=create(tag,cls);el.dataset.demoPath='';setLabel(el,text);return el;};
    const button=(cls,text,action)=>{const el=create('button','cockpit-control conversation-action '+cls,text);el.type='button';el.addEventListener('click',action);return el;};
    // Heading buttons are icons only; the name lives in aria-label and title.
    const ICONS={
      reply:'<path d="M6.5 3.5 2.5 7.5l4 4"/><path d="M2.5 7.5h6a5 5 0 0 1 5 5v0"/>',
      back:'<path d="m7 3-5 5 5 5M2 8h12"/>',
      source:'<path d="m5.5 4.5-3.5 3.5 3.5 3.5"/><path d="m10.5 4.5 3.5 3.5-3.5 3.5"/>',
      fullscreen:'<path d="M2.5 6V2.5H6"/><path d="M10 2.5h3.5V6"/><path d="M13.5 10v3.5H10"/><path d="M6 13.5H2.5V10"/>',
      reveal:'<path d="M1.8 4.2c0-.7.5-1.2 1.2-1.2h3l1.4 1.6H13c.7 0 1.2.5 1.2 1.2v6.2c0 .7-.5 1.2-1.2 1.2H3c-.7 0-1.2-.5-1.2-1.2z"/>',
      close:'<path d="m3.5 3.5 9 9"/><path d="m12.5 3.5-9 9"/>',
      fit:'<path d="M6 2.5V6H2.5"/><path d="M10 2.5V6h3.5"/><path d="M13.5 10H10v3.5"/><path d="M2.5 10H6v3.5"/>',
      actual:'<path d="m2.5 6.8 1.7-1.3v5.5"/><path d="M8 7.2v.01"/><path d="M8 10.2v.01"/><path d="m11.3 6.8 1.7-1.3v5.5"/>',
      edit:'<path d="m3 11-1 3 3-1 8.5-8.5-2-2z"/><path d="m10 4 2 2"/>',

      speechPlay:'<path d="M4.5 3v10l8.5-5z" fill="currentColor"/>',
      speechPause:'<path d="M5 3v10M11 3v10"/>',
      speechMore:'<path d="M2 8h.2m5.7 0h.2m5.7 0h.2" stroke-width="2.4"/>',
      speechStop:'<rect x="3" y="3" width="10" height="10" rx="1" fill="currentColor"/>',
      speechBack:'<path d="M3.6 5.2A5.5 5.5 0 1 1 2.5 8.5M3.2 2v3.5h3.5"/><text x="8.2" y="10.8" font-size="6.5" text-anchor="middle" stroke="none" fill="currentColor">10</text>',
      speechForward:'<path d="M12.4 5.2A5.5 5.5 0 1 0 13.5 8.5M12.8 2v3.5H9.3"/><text x="7.8" y="10.8" font-size="6.5" text-anchor="middle" stroke="none" fill="currentColor">10</text>',
      speechPrevious:'<path d="M3.5 3v10M12.5 3 6 8l6.5 5z"/>',
      speechNext:'<path d="M12.5 3v10M3.5 3 10 8l-6.5 5z"/>',
    };
    const svgIcon=icon=>{
      const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.setAttribute('viewBox','0 0 16 16');svg.setAttribute('width','16');svg.setAttribute('height','16');svg.setAttribute('fill','none');
      svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.5');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
      svg.setAttribute('aria-hidden','true');svg.innerHTML=ICONS[icon];return svg;
    };
    // The preview's heading buttons are the shared instrument keys. Icons
    // come from the bundle; fit/actual are local lightbox glyphs that have no
    // bundle twin.
    const ICON_NAMES={browser:'browser',network:'network',expand:'expand',reply:'reply',back:'back',source:'code',fullscreen:'fullscreen',reveal:'folder',close:'close',pin:'pin',edit:'edit'};
    const iconButton=(cls,icon,name,action)=>{
      const el=create('button','oc-btn oc-btn--standard oc-btn--m conversation-preview-icon '+cls,'');
      el.type='button';el.addEventListener('click',action);
      const bundled=ICON_NAMES[icon]&&root.OrreryIcons?.markup(ICON_NAMES[icon]);
      if(bundled)el.innerHTML=bundled;else if(icon)el.appendChild(svgIcon(icon));
      el.setAttribute('aria-label',name);el.title=name;return el;
    };
    const panel=host.closest('.conversation-panel'),scroll=panel.querySelector('.conversation-scroll');
    host.addEventListener('keydown',event=>{
      if(event.key!=='Escape'||event.defaultPrevented||!selected)return;
      event.preventDefault();event.stopPropagation();closeView();
    });
    // The browser itself can close full screen, as on Escape with nothing in it focused.
    // This event comes a little later, when full screen may already be open again.
    host.addEventListener('toggle',event=>{if(pdfFull&&event.newState==='closed'&&!host.matches(':popover-open'))closeView();});
    if(openExternalUrl){
      const activate=event=>{
        if(event.defaultPrevented||event.type==='auxclick'&&event.button!==1)return;
        const link=event.target.closest('a[href]');
        if(!link||!/^https?:$/i.test(link.protocol))return;
        event.preventDefault();
        if(event.detail<=1&&root.getSelection()?.isCollapsed)openExternalUrl(link.href);
      };
      host.addEventListener('click',activate);host.addEventListener('auxclick',activate);
    }
    const inlineRows=new Map(),markdownImages=new Map(),near=new Set();let visible=false,behind=false,loading=0,inlineTimer=0;
    function onIntersection(changes){
      for(const change of changes){const entry=change.target.inlineEntry;if(entry?.alive&&change.isIntersecting)near.add(entry);else near.delete(entry);}
      schedule();
    }
    const observer=new IntersectionObserver(onIntersection,{root:scroll,rootMargin:INLINE_MARGIN+'px'});
    const previewObserver=new IntersectionObserver(onIntersection,{root:host,rootMargin:INLINE_MARGIN+'px'});
    function schedule(){if(!inlineTimer)inlineTimer=setTimeout(()=>{inlineTimer=0;pump();},0);}
    function release(entry){
      entry.request?.abort();entry.request=null;
      if(entry.url)URL.revokeObjectURL(entry.url);entry.url=null;
      if(entry.image.hasAttribute('src')){
        if(!entry.record&&!entry.failed&&entry.button.isConnected)
          entry.button.style.minHeight=entry.button.offsetHeight+'px';
        entry.image.removeAttribute('src');
        if(entry.embed?.kind==='video')entry.image.load();
      }
      entry.image.hidden=true;entry.status.hidden=false;
      if(entry.expand)entry.expand.hidden=true;
    }
    function forgetEntry(entry){
      entry.alive=false;entry.observer.unobserve(entry.button);near.delete(entry);release(entry);
      delete entry.button.inlineEntry;
    }
    function forget(row){for(const entry of row.entries){forgetEntry(entry);entry.button.remove();}row.node.remove();}
    function forgetMarkdown(entry){forgetEntry(entry);entry.image.remove();entry.expand?.remove();}
    function* inlineEntries(){for(const row of inlineRows.values())yield* row.entries;yield* markdownImages.values();}
    function observeEntry(entry){
      entry.observer.observe(entry.button);
      if(!entry.ref.path&&!entry.embed)return;
      // On insertion the DOM already has bounds. Start nearby Markdown
      // images while waiting for the observer's first rendered frame.
      const viewport=(entry.observer===previewObserver?host:scroll).getBoundingClientRect();
      const rect=entry.button.getBoundingClientRect();
      if(rect.width&&rect.height&&viewport.width&&viewport.height&&rect.bottom>=viewport.top-INLINE_MARGIN&&
         rect.top<=viewport.bottom+INLINE_MARGIN&&rect.right>=viewport.left-INLINE_MARGIN&&rect.left<=viewport.right+INLINE_MARGIN)near.add(entry);
    }
    function resetInline(){
      observer.disconnect();previewObserver.disconnect();near.clear();
      for(const row of inlineRows.values())forget(row);inlineRows.clear();
      for(const entry of markdownImages.values())forgetMarkdown(entry);markdownImages.clear();
      clearTimeout(inlineTimer);inlineTimer=0;
    }
    function setVisible(value,{covered=false}={}){
      // Another window in front does not end the reading; leaving this Reader does.
      behind=!value&&covered;if(!value&&!covered)closePdfSpeech();
      if(visible===value)return;visible=value;observer.disconnect();previewObserver.disconnect();near.clear();
      for(const entry of inlineEntries()){
        if(value)observeEntry(entry);else if(entry.request||entry.embed)release(entry);
      }
      if(!value){closePdfFullscreen();pdfRegionPicker?.pause();imageRegionPicker?.releaseVoice?.();}
      else{pdfRegionPicker?.resume();openPdf?.free();openMarkdown?.free();}
      schedule();
    }
    function pngUrl(data){
      const bytes=Uint8Array.from(atob(data),char=>char.charCodeAt(0));
      return URL.createObjectURL(new Blob([bytes],{type:'image/png'}));
    }
    function syncInputMarkers(record){
      if(!record.input||!record.row.isConnected)return;
      const ready=new Set(record.entries.filter(entry=>entry.confirmed).map(entry=>entry.ref.input_image_slot).filter(Number.isInteger));
      const changes=[...record.row.querySelectorAll('.conversation-text > [data-input-image-marker]')].map(marker=>{
        const slot=marker.dataset.inputImageMarker;
        return [marker,slot==='all'?ready.size===record.count:ready.has(Number(slot))];
      }).filter(([marker,hide])=>marker.hidden!==hide);
      if(changes.length)mutate(()=>{for(const [marker,hide] of changes)marker.hidden=hide;});
    }
    // A picture that arrives above the view must not push down the text being read.
    function showInline(entry){
      const view=entry.observer===observer?scroll:entry.button.closest('.conversation-preview-content');
      const above=entry.button.getBoundingClientRect().top<view.getBoundingClientRect().top;
      const toEnd=view.scrollHeight-view.scrollTop;
      entry.button.style.minHeight='';entry.image.hidden=false;entry.status.hidden=true;
      if(above&&view.scrollHeight-view.scrollTop!==toEnd)view.scrollTop=view.scrollHeight-toEnd;
    }
    async function loadInline(entry){
      const request=new AbortController();entry.request=request;loading++;
      try{
        const metadata=entry.embed&&entry.embed.kind!=='image';
        const data=await (entry.embed?source.documentMedia(entry.ref,{signal:request.signal,metadata,background:true}):
          entry.ref.path?source.pathPreview(entry.ref.path,{signal:request.signal,background:true}):
          source.reference(entry.ref.id,{signal:request.signal,thumbnail:true}));
        if(entry.request!==request||!visible||!entry.button.isConnected)return;
        if(metadata){
          const pdf=entry.embed.kind==='pdf',page=entry.embed.page;
          if(pdf?data.mime!=='application/pdf':!/^video\/(mp4|quicktime|webm)$/.test(data.mime))throw new Error('Preview unavailable');
          entry.image.src=data.url+(pdf&&page?'#page='+page:'');
          if(entry.expand)entry.expand.hidden=false;
        }else{
          if(data.kind!=='image'||data.mime!=='image/png'||typeof data.data!=='string'||data.data.length>=12*1024*1024)throw new Error('Preview unavailable');
          entry.url=pngUrl(data.data);
          entry.image.src=entry.url;
        }
        if(!metadata){
          // Until it is decoded the picture has no height to show.
          await entry.image.decode().catch(()=>{throw new Error('Preview unavailable');});
          if(entry.request!==request||!visible||!entry.button.isConnected)return;
          if(entry.record?.input)entry.confirmed=true;
        }
        showInline(entry);
        if(entry.record)syncInputMarkers(entry.record);
      }catch(error){if(entry.request===request&&error.name!=='AbortError'){
        entry.failed=true;
        if(entry.embed)entry.status.textContent=entry.embed.alt+' · '+error.message;
        else if(!entry.ref.path)entry.status.textContent='Preview unavailable · click to retry';
        if(entry.record?.input){release(entry);entry.confirmed=false;syncInputMarkers(entry.record);}
      }}
      finally{loading--;if(entry.request===request)entry.request=null;schedule();}
    }
    function pump(){
      if(!visible)return;
      // 近い画像を優先する。同時取得と Blob の保持を各 Reader で制限する。
      const top=scroll.getBoundingClientRect().top,previewTop=host.getBoundingClientRect().top;
      const distance=entry=>Math.abs(entry.button.getBoundingClientRect().top-(entry.observer===previewObserver?previewTop:top));
      const wanted=new Set([...near].filter(entry=>entry.button.isConnected).sort((a,b)=>
        distance(a)-distance(b)).slice(0,8));
      for(const entry of inlineEntries())if(!wanted.has(entry))release(entry);
      for(const entry of wanted)if(loading<2&&!entry.image.hasAttribute('src')&&!entry.request&&!entry.failed)loadInline(entry);
    }
    function closePdfFullscreen(){
      const dialog=pdfDialog;
      if(dialog){pdfDialog=null;dialog.close();dialog.remove();}
      const full=pdfFull;if(!full)return;
      changePdfView(full.viewer,()=>{
        pdfFull=null;full.copy?.remove();
        resizePdf(()=>{host.classList.remove('conversation-pdf-full');host.removeAttribute('popover');});
      });
      for(const node of full.inerted)node.inert=false;
      full.closeButton.title='Close preview';full.closeButton.setAttribute('aria-label','Close preview');
      full.key.setAttribute('aria-pressed','false');
    }
    const resizePdf=change=>{if(pdfRegionPicker)pdfRegionPicker.keepPlace(change);else change();};
    /* The browser's own PDF view keeps the scale it was opened with. Behind the pages and
       full screen it therefore keeps its size, and full screen shows a copy opened at its own. */
    function changePdfView(viewer,change){
      if(!viewer){change();return;}
      const {style}=viewer;
      if(!style.width&&viewer.offsetWidth){style.width=viewer.offsetWidth+'px';style.height=viewer.offsetHeight+'px';}
      change();
      if(host.hasAttribute('data-pdf-pages'))return;
      if(!pdfFull)style.width=style.height='';
      else if(!pdfFull.copy){
        // A file saved again is seen here at once, also while the view behind stays as it is.
        const copy=pdfFull.copy=documentView.mediaElement('pdf',viewer.title);
        copy.classList.add('conversation-pdf-copy');viewer.after(copy);
        // At the page that was last chosen; the view does not tell where it was scrolled by hand.
        copy.src=nativePreview.src.split('#',1)[0]+(viewer.contentWindow.location.hash||new URL(viewer.src).hash);
      }
    }
    function leavePdfFullscreen(){
      const key=pdfFull?.key;if(!key)return false;
      closePdfFullscreen();key.focus({preventScroll:true});return true;
    }
    function closeView(){if(pictureOpen||!leavePdfFullscreen())dismiss();}
    /* Notes and reading aloud keep working in full screen because it is this same
       preview, lifted over the window; the PDF in it is not moved or loaded again. */
    function togglePdfFullscreen(viewer,name,actions,closeButton){
      if(leavePdfFullscreen())return;
      if(viewer&&!actions.querySelector(':scope > :is(.conversation-preview-add-pdf-note,.conversation-preview-pdf-speech)')||
         typeof host.showPopover!=='function'){openPdfFullscreen(nativePreview,name);return;}
      const key=actions.querySelector(':scope > .conversation-preview-fullscreen'),inerted=[];
      changePdfView(viewer,()=>{
        resizePdf(()=>{host.classList.add('conversation-pdf-full');host.setAttribute('popover','auto');host.showPopover();});
        pdfFull={viewer,key,closeButton,inerted};
      });
      for(let node=host;node!==document.body&&node.parentElement;node=node.parentElement)
        for(const other of node.parentElement.children)if(other!==node&&!other.inert){other.inert=true;inerted.push(other);}
      closeButton.title='Close full screen';closeButton.setAttribute('aria-label','Close full screen');
      key.setAttribute('aria-pressed','true');closeButton.focus({preventScroll:true});
    }
    function openPdfFullscreen(sourceFrame,name){
      if(pdfDialog||!sourceFrame.hasAttribute('src'))return;
      const dialog=create('dialog','conversation-pdf-fullscreen');
      dialog.setAttribute('aria-label',name);
      const head=create('div','conversation-preview-head');
      head.append(fileLabel('h3','conversation-preview-title',name),
        iconButton('conversation-preview-close','close','Close full screen',closePdfFullscreen));
      const frame=documentView.mediaElement('pdf',name);frame.src=sourceFrame.src;
      dialog.append(head,frame);document.body.append(dialog);pdfDialog=dialog;
      dialog.addEventListener('cancel',event=>{event.preventDefault();closePdfFullscreen();});
      dialog.addEventListener('close',()=>{dialog.remove();if(pdfDialog===dialog)pdfDialog=null;},{once:true});
      dialog.showModal();
    }
    // Full screen for a PDF inside a note is the PDF opened as from a link there, with the same keys.
    function openEmbeddedPdf(frame,embed){
      const place=notePlace?.();
      // A path from the root is no link the server opens. Its PDF is only shown.
      if(!place||canStagePdfRegions()!==true||!embed.wiki&&/^~?\//.test(embed.target)){openPdfFullscreen(frame,embed.alt);return;}
      void open({label:embed.target,via:place.ref,from:place.data.document_path,note:{document:embed.document,target:embed.target,wiki:embed.wiki}},
        {picture:place,full:true,record:place.record,heading:embed.page?'page='+embed.page:''});
    }
    async function resolveWikiLinks(doc,documentId,follow){
      const controller=new AbortController();linkRequest=controller;
      try{
        await documentView.resolveLinks(doc,documentId,
          (id,links,signal)=>source.documentLinks(id,links,{signal}),follow,controller.signal);
      }finally{if(linkRequest===controller)linkRequest=null;}
    }
    function attachDocumentMedia(node,embed,status){
      const ref={document:embed.document,target:embed.target,wiki:embed.wiki,label:embed.alt};
      const entry={ref,embed,button:node,status,observer:previewObserver,url:null,request:null,failed:false,alive:true};
      const media=documentView.mediaElement(embed.kind,embed.alt);entry.image=media;
      if(embed.kind==='pdf'){
        node.classList.add('conversation-markdown-embed-pdf');
        entry.expand=iconButton('conversation-markdown-expand','fullscreen','Full screen PDF',()=>openEmbeddedPdf(entry.image,embed));
        entry.expand.hidden=true;node.append(entry.expand);
      }else if(embed.kind==='image'){
        media.tabIndex=0;media.setAttribute('role','button');media.title='Open image preview';
        const activate=()=>open({label:embed.alt,media:ref},{picture:notePlace?.()||false});
        media.addEventListener('click',activate);
        media.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();activate();}});
      }
      media.hidden=true;documentView.sizeMedia(media,embed);
      media.addEventListener('error',()=>{
        if(!media.hasAttribute('src'))return;
        entry.failed=true;release(entry);
        status.textContent=embed.alt+' · '+(embed.kind==='video'?'Video playback unavailable':'Preview unavailable');
      });
      node.append(media);
      return entry;
    }
    const markdownSelector='a[data-markdown-image], [data-document-embed]';
    function syncMarkdown(){
      const added=[];
      for(const [link,entry] of markdownImages)if(!panel.contains(link)){
        forgetMarkdown(entry);markdownImages.delete(link);
      }
      for(const link of panel.querySelectorAll(markdownSelector)){
        if(markdownImages.has(link))continue;
        const path=link.dataset.localPath,status=link.querySelector('.markdown-image-label');
        if(link.dataset.documentEmbed!==undefined){
          if(!link.documentMedia)continue;
          const entry=attachDocumentMedia(link,link.documentMedia,status);
          link.inlineEntry=entry;markdownImages.set(link,entry);added.push(entry);
          continue;
        }
        const alt=link.dataset.markdownImage;
        const image=alt?create('img','conversation-markdown-image'):fileLabel('img','conversation-markdown-image');
        image.alt=alt||path.split('/').pop();
        image.hidden=true;image.draggable=false;link.prepend(image);
        const entry={ref:{path},button:link,image,status,observer:host.contains(link)?previewObserver:observer,
          url:null,request:null,failed:false,alive:true};
        link.inlineEntry=entry;markdownImages.set(link,entry);
        image.addEventListener('error',()=>{if(entry.url){entry.failed=true;release(entry);}});
        added.push(entry);
      }
      if(visible&&added.length){for(const entry of added)observeEntry(entry);schedule();}
    }
    const markdownObserver=new MutationObserver(records=>{
      const hasLink=node=>node.nodeType===1&&(node.matches(markdownSelector)||node.querySelector(markdownSelector));
      if(records.some(record=>[...record.addedNodes,...record.removedNodes].some(hasLink)))syncMarkdown();
    });
    markdownObserver.observe(panel,{childList:true,subtree:true});
    scroll.addEventListener('scroll',schedule,{passive:true});
    function syncInline(rows,events){
      const keep=new Set();
      for(const row of rows){
        const event=events.get(row.dataset.eventId);
        const input=event?.kind==='text'&&event.role==='user'&&event.input_images===true;
        const inMessage=input&&row.classList.contains('conversation-human');
        if(!input&&(event?.kind!=='tool'||!/^mcp__orrery[-_]mail__show_files$/.test(event.text)))continue;
        const refs=(Array.isArray(event.references)?event.references:[]).slice(0,input?8:24).filter(ref=>
          ref?.kind==='image'&&/^[A-Za-z0-9_-]{32}$/.test(ref.id)&&typeof ref.label==='string'&&(!input||ref.input_image===true));
        if(!refs.length)continue;
        const id=event.id,signature=JSON.stringify(refs);keep.add(id);
        let record=inlineRows.get(id);
        if(record?.signature!==signature){if(record)forget(record);record=null;}
        if(!record){
          const node=create('div','conversation-inline-images');node.dataset.inlineFor=id;
          node.classList.toggle('conversation-input-images',inMessage);
          record={node,signature,entries:[],input:inMessage,count:event.input_image_count,row};inlineRows.set(id,record);
          for(const ref of refs){
            remember(ref);
            const control=button('conversation-inline-image conversation-file','',()=>open(ref));
            control.dataset.refId=ref.id;control.setAttribute('aria-label','Preview '+ref.label);
            control.dataset.demoPathValue=ref.label;
            const image=create('img','conversation-inline-thumbnail');image.alt='';image.hidden=true;image.draggable=false;
            const status=create('span','conversation-inline-status','Preview image');
            control.append(image,status);
            if(!inMessage)control.append(fileLabel('span','conversation-inline-label',ref.label));
            const entry={ref,button:control,image,status,observer,record,url:null,request:null,failed:false,alive:true};control.inlineEntry=entry;
            record.entries.push(entry);node.appendChild(control);if(visible)observer.observe(control);
          }
        }
        record.row=row;
        if(inMessage){
          const body=row.querySelector(':scope > .conversation-reference-body, :scope > .conversation-sticker-detail')||row;
          if(record.node.parentElement!==body){body.append(record.node);syncInputMarkers(record);body.querySelector(".sent-notes")?.placeCrops([...record.node.children]);}
        }else if(row.nextElementSibling!==record.node)row.after(record.node);
      }
      for(const [id,row] of inlineRows)if(!keep.has(id)){forget(row);inlineRows.delete(id);}
      markSelected();schedule();
    }
    let waitingForPins=null;
    function stopWaiting(){
      if(waitingForPins)root.removeEventListener('oc:pin-ready',waitingForPins);
      waitingForPins=null;
    }
    function cancel(){
      stopWaiting();
      generation++;notePlace=null;closePdfFullscreen();closePdfSpeech();request?.abort();request=null;
      openPdf?.stop();openPdf=null;openMarkdown?.stop();openMarkdown=null;
      pdfRegionPicker?.dispose();pdfRegionPicker=null;imageRegionPicker?.dispose();imageRegionPicker=null;releasePdfPages?.();releasePdfPages=null;
      host.classList.remove('conversation-preview-pdf');host.removeAttribute('data-pdf-pages');host.removeAttribute('data-markdown-edit');host.removeAttribute('data-image-edit');host.removeAttribute('data-visual-preview');
      linkRequest?.abort();linkRequest=null;quoteFile(null);
      if(nativePreview){
        nativePreview.removeAttribute('src');
        if(nativePreview.tagName==='VIDEO')nativePreview.load();
        nativePreview=null;
      }
      if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=null;
    }
    function markSelected(){host.closest('.conversation-panel').querySelectorAll('.conversation-file').forEach(chip=>chip.setAttribute('aria-pressed',String(chip.dataset.refId===selected?.id)));}
    // ---- Lightbox: the open image on a dark layer over the whole window. It
    // draws the bytes the preview already holds; Left/Right ask open() for the
    // neighbouring image so every fetch keeps the preview's route and limits.
    const known=new Map();            // id -> image reference seen in this conversation
    let current=null,lightbox=null;   // current: {ref,url,width,height} of the open preview image
    const SVG_NS='http://www.w3.org/2000/svg';
    function remember(ref){if(ref&&ref.kind==='image'&&typeof ref.id==='string')known.set(ref.id,ref);}
    function imageRefs(){
      const list=[],seen=new Set();
      for(const node of host.closest('.conversation-panel').querySelectorAll('[data-ref-id]')){
        const ref=known.get(node.dataset.refId);
        if(ref&&!seen.has(ref.id)){seen.add(ref.id);list.push(ref);}
      }
      if(selected&&!seen.has(selected.id)&&!list.includes(selected))list.push(selected);
      return list;
    }
    function lbButton(text,title,action){
      const el=create('button','conversation-lightbox-btn',text);el.type='button';el.title=title;el.addEventListener('click',action);return el;
    }
    // Bar buttons are icons only, built like the heading's (#140); the name is aria-label and title.
    function lbIcon(icon,name,action){
      const el=lbButton('',name,action);el.classList.add('oc-btn','oc-btn--quiet','oc-btn--s','conversation-lightbox-icon');
      const bundled=icon==='close'?root.OrreryIcons?.markup('close'):'';
      if(bundled)el.innerHTML=bundled;else el.appendChild(svgIcon(icon));
      el.setAttribute('aria-label',name);return el;
    }
    function openLightbox(returnTo){
      if(lightbox||!current)return;
      const lb={returnTo,w:current.width||1,h:current.height||1,s:1,x:0,y:0,drag:null,inerted:[],ready:false};
      const rootEl=create('div','conversation-lightbox');
      rootEl.setAttribute('role','dialog');rootEl.setAttribute('aria-modal','true');rootEl.setAttribute('aria-label','Image viewer');rootEl.tabIndex=-1;
      const bar=create('div','conversation-lightbox-bar');
      lb.name=fileLabel('span','conversation-lightbox-name');lb.count=create('span','conversation-lightbox-meta conversation-lightbox-count');lb.zoom=create('span','conversation-lightbox-meta conversation-lightbox-zoom');
      lb.fitBtn=lbIcon('fit','Fit to window (0)',()=>setFit(true));lb.oneBtn=lbIcon('actual','Actual size (1)',()=>setActual(null,true));
      lb.closeBtn=lbIcon('close','Close (Esc)',()=>closeLightbox(true));
      bar.append(lb.name,lb.count,lb.zoom,lb.fitBtn,lb.oneBtn,lb.closeBtn);
      lb.stage=create('div','conversation-lightbox-stage');
      lb.img=create('img','conversation-lightbox-image');lb.img.alt='';lb.img.draggable=false;
      lb.status=create('div','conversation-lightbox-status');lb.status.hidden=true;lb.status.setAttribute('role','status');
      lb.stage.append(lb.img,lb.status);
      lb.prev=lbIcon('back','Previous image (←)',()=>nav(-1));lb.next=lbIcon('chevron-right','Next image (→)',()=>nav(1));
      lb.prev.classList.add('conversation-lightbox-nav','prev');lb.next.classList.add('conversation-lightbox-nav','next');
      lb.stage.title='Wheel zoom · drag pan · click fit ↔ 100% · ← → images · + − 0 1 · Esc close';
      rootEl.append(bar,lb.stage,lb.prev,lb.next);lb.root=rootEl;
      // The layer is modal: everything else is inert and keys never reach the page behind it.
      for(const node of [...document.body.children])if(!node.inert){node.inert=true;lb.inerted.push(node);}
      document.body.appendChild(rootEl);lightbox=lb;
      lb.onKey=event=>{
        if(lightbox!==lb)return;
        event.stopPropagation();
        if(event.type!=='keydown'||event.ctrlKey||event.metaKey||event.altKey)return;
        const half=()=>{const r=lb.stage.getBoundingClientRect();return [r.width/2,r.height/2];};
        let handled=true;
        switch(event.key){
          case 'Escape':closeLightbox(true);break;
          case 'ArrowLeft':nav(-1);break;
          case 'ArrowRight':nav(1);break;
          case '+':case '=':zoomAt(1.25,...half(),true);break;
          case '-':case '_':zoomAt(1/1.25,...half(),true);break;
          case '0':setFit(true);break;
          case '1':setActual(null,true);break;
          case 'Tab':{
            const items=[lb.fitBtn,lb.oneBtn,lb.closeBtn,lb.prev,lb.next].filter(el=>!el.disabled);
            const at=items.indexOf(document.activeElement),next=event.shiftKey?(at<=0?items.length-1:at-1):(at+1)%items.length;
            items[next]?.focus();break;
          }
          default:handled=false;
        }
        if(handled)event.preventDefault();
      };
      for(const type of ['keydown','keyup','keypress'])window.addEventListener(type,lb.onKey,true);
      lb.stage.addEventListener('wheel',event=>{
        event.preventDefault();
        const unit=event.deltaMode===1?16:event.deltaMode===2?400:1,delta=Math.max(-240,Math.min(240,event.deltaY*unit));
        const rect=lb.stage.getBoundingClientRect();
        zoomAt(Math.exp(-delta*(event.ctrlKey?0.01:0.0015)),event.clientX-rect.left,event.clientY-rect.top,false);
      },{passive:false});
      lb.stage.addEventListener('pointerdown',event=>{
        if(event.button!==0||!lb.ready)return;
        lb.drag={id:event.pointerId,sx:event.clientX,sy:event.clientY,x:lb.x,y:lb.y,moved:false};
        try{lb.stage.setPointerCapture(event.pointerId);}catch(_){}
      });
      lb.stage.addEventListener('pointermove',event=>{
        const d=lb.drag;if(!d||d.id!==event.pointerId)return;
        const dx=event.clientX-d.sx,dy=event.clientY-d.sy;
        if(!d.moved&&Math.hypot(dx,dy)>4){d.moved=true;lb.stage.classList.add('dragging');}
        if(d.moved){lb.x=d.x+dx;lb.y=d.y+dy;paint(false);}
      });
      const endDrag=event=>{
        const d=lb.drag;if(!d||d.id!==event.pointerId)return;
        lb.drag=null;lb.stage.classList.remove('dragging');
        try{lb.stage.releasePointerCapture(event.pointerId);}catch(_){}
        if(d.moved||event.type==='pointercancel')return;
        // A click (no drag): fit <-> actual size, but only on the image itself.
        const rect=lb.stage.getBoundingClientRect(),px=event.clientX-rect.left,py=event.clientY-rect.top;
        if(px<lb.x||py<lb.y||px>lb.x+lb.w*lb.s||py>lb.y+lb.h*lb.s)return;
        if(isFit())setActual([px,py],true);else setFit(true);
      };
      lb.stage.addEventListener('pointerup',endDrag);lb.stage.addEventListener('pointercancel',endDrag);
      lb.ro=new ResizeObserver(()=>{if(!lb.ready)return;if(lb.fitMode)setFit(false);else paint(false);});lb.ro.observe(lb.stage);
      setImage(current);rootEl.focus({preventScroll:true});
    }
    function fitScale(){const r=lightbox.stage.getBoundingClientRect();return Math.min(1,r.width/lightbox.w,r.height/lightbox.h)||1;}
    function isFit(){return Math.abs(lightbox.s-fitScale())<1e-3;}
    function paint(animate){
      const lb=lightbox;if(!lb)return;
      const r=lb.stage.getBoundingClientRect(),iw=lb.w*lb.s,ih=lb.h*lb.s;
      lb.x=iw<=r.width?(r.width-iw)/2:Math.min(0,Math.max(r.width-iw,lb.x));
      lb.y=ih<=r.height?(r.height-ih)/2:Math.min(0,Math.max(r.height-ih,lb.y));
      lb.img.classList.toggle('animate',!!animate);
      lb.img.style.transform='translate('+lb.x+'px,'+lb.y+'px) scale('+lb.s+')';
      lb.img.classList.toggle('pixelated',lb.s>=2);
      lb.fitMode=Math.abs(lb.s-fitScale())<1e-3;
      lb.zoom.textContent=Math.round(lb.s*100)+'%';
      lb.fitBtn.setAttribute('aria-pressed',String(lb.fitMode));lb.oneBtn.setAttribute('aria-pressed',String(Math.abs(lb.s-1)<1e-3));
    }
    function zoomAt(factor,cx,cy,animate){
      const lb=lightbox;if(!lb||!lb.ready)return;
      const fit=fitScale(),next=Math.max(fit*0.8,Math.min(Math.max(8,fit),lb.s*factor)),k=next/lb.s;
      lb.x=cx-(cx-lb.x)*k;lb.y=cy-(cy-lb.y)*k;lb.s=next;paint(animate);
    }
    function setFit(animate){const lb=lightbox;if(!lb||!lb.ready)return;lb.s=fitScale();lb.x=lb.y=0;paint(animate);}
    function setActual(point,animate){
      const lb=lightbox;if(!lb||!lb.ready)return;
      const r=lb.stage.getBoundingClientRect();
      // Put the clicked image point at the centre of the window (centre of the image when no point).
      const ix=point?(point[0]-lb.x)/lb.s:lb.w/2,iy=point?(point[1]-lb.y)/lb.s:lb.h/2;
      lb.s=1;lb.x=r.width/2-ix;lb.y=r.height/2-iy;paint(animate);
    }
    function lbState(){
      const lb=lightbox;if(!lb)return;
      const list=imageRefs(),index=Math.max(0,list.findIndex(ref=>ref===selected||(ref.id&&ref.id===selected?.id)));
      lb.count.textContent=list.length>1?(index+1)+' / '+list.length:'';lb.count.hidden=list.length<2;
      lb.prev.disabled=index<=0;lb.next.disabled=index>=list.length-1;
      lb.name.textContent=selected?.label||'';
    }
    function setImage(info){
      const lb=lightbox;if(!lb)return;
      lb.w=info.width||info.image?.naturalWidth||1;lb.h=info.height||info.image?.naturalHeight||1;
      lb.status.hidden=true;lb.img.style.width=lb.w+'px';lb.img.style.height=lb.h+'px';
      lb.img.src=info.url;lb.img.hidden=false;lb.ready=true;lbState();setFit(false);
    }
    function lbMessage(text){
      const lb=lightbox;if(!lb)return;
      lb.ready=false;lb.img.hidden=true;lb.img.removeAttribute('src');lb.status.textContent=text;lb.status.hidden=false;lb.zoom.textContent='';lbState();
    }
    function nav(delta){
      const lb=lightbox;if(!lb)return;
      const list=imageRefs(),index=list.findIndex(ref=>ref===selected||(ref.id&&ref.id===selected?.id)),ref=list[index+delta];
      if(!ref)return;
      lbMessage('Loading…');open(ref,{picture:pictureOpen});
    }
    function closeLightbox(restoreFocus){
      const lb=lightbox;if(!lb)return;
      lightbox=null;lb.ro.disconnect();
      for(const type of ['keydown','keyup','keypress'])window.removeEventListener(type,lb.onKey,true);
      lb.root.remove();for(const node of lb.inerted)node.inert=false;
      if(restoreFocus){
        const target=host.querySelector(lb.returnTo==='image'?'.conversation-preview-image':'.conversation-preview-fullscreen')||host.querySelector('.conversation-preview-close');
        target?.focus();
      }
    }
    function close(){
      const visual=host.matches('[data-visual-preview],[data-markdown-edit]:not(.conversation-preview-document)');
      noteHistory.length=0;
      closeLightbox(false);current=null;cancel();selected=null;markSelected();host.hidden=true;host.replaceChildren();
      host.classList.remove('conversation-preview-document');
      host.parentElement.classList.remove('conversation-has-preview');onClose(visual);
    }
    function closeAfterReply(){
      if(!host.matches('.conversation-preview-pdf,[data-markdown-edit],[data-image-edit]')&&!host.querySelector('.workbook'))close();
    }
    // The words at the top of a file stay there while its lines are broken anew for another width.
    function holdPlace(view,change){
      const box=node=>node.getBoundingClientRect(),top=box(view).top,shown=view.firstElementChild;
      const block=[...shown?.children??[]].find(node=>box(node).bottom>top)||shown;
      if(!block||!view.scrollTop){change();return;}
      const {top:start,height}=box(block),part=start<top&&height?(top-start)/height:0;
      change();
      const now=box(block);view.scrollTop+=(part?now.top+part*now.height:now.top-start+top)-box(view).top;
    }
    /* The same while parts of a drawn file are replaced. Returns what to do afterwards: the first block in view, or
       else the nearest one that stayed, goes back to where it was. */
    function holdBlocks(view,doc){
      if(!view.scrollTop)return ()=>{};
      const top=view.getBoundingClientRect().top,blocks=[...doc.children],boxes=blocks.map(node=>node.getBoundingClientRect());
      const first=boxes.findIndex(box=>box.bottom>top),order=[...blocks.keys()];
      order.sort((a,b)=>(a>first)-(b>first)||Math.abs(a-first)-Math.abs(b-first));
      return ()=>{
        const kept=order.find(index=>blocks[index].isConnected);if(kept===undefined||first<0)return;
        const edge=kept<first?'bottom':'top';
        view.scrollTop+=blocks[kept].getBoundingClientRect()[edge]-boxes[kept][edge];
      };
    }
    function rememberNote(place){noteHistory.push(place);if(noteHistory.length>32)noteHistory.shift();}
    function previousNote(){const entry=noteHistory.pop();if(entry)open(entry.ref,{saved:entry,record:entry.record});}
    function dismiss(){
      if(noteHistory.length&&(pictureOpen||current)){closeLightbox(false);return previousNote();}
      close();(returnFocus?.()||scroll)?.focus({preventScroll:true});
    }
    function recordedFixedPdf(ref,data,mediaToken,media){
      if((ref.localSticker||ref.mailPath)&&ref.path&&fixedRecordedPdfMedia(mediaToken,media)){
        return Object.freeze({note:{media:mediaToken},label:ref.label,path:ref.path,url:media.url,page:1,location:data.location??null});
      }
      if(ref.note||ref.media||ref.path||typeof ref.id!=='string'||!/^[A-Za-z0-9_-]{32}$/u.test(ref.id)||
         !(fixedRecordedPdfMedia(mediaToken,media)||isRemoteContext()&&source.peerPdf?.()&&
           /^[a-f0-9]{32}$/.test(mediaToken)&&media?.mime==='application/pdf')||typeof data.label!=='string'||
         !/^[^/\\\x00-\x1f\x7f]{1,155}\.(?:pdf|docx|pptx)$/iu.test(data.label))return null;
      return Object.freeze({note:{media:mediaToken},label:data.label,path:data.document_path||data.label,url:media.url,page:1,location:null});
    }
    // A PDF that the open note points to. Its pages are asked for by note and link,
    // so every page is resolved and checked again as the viewer itself is.
    function linkedPdf(ref,data,media,heading){
      if(!ref.note?.document||typeof ref.note.target!=='string')return null;
      const page=/^page=([1-9]\d{0,3})$/u.exec(heading)?.[1];
      return Object.freeze({note:ref.note,label:data.label||ref.label,path:data.document_path||ref.note.target,url:media.url,
        page:Number(page||1),location:data.location??null});
    }
    /* Edit shows the saved PDF's pages beside the conversation. Selecting text or
       drawing an area adds a quote with its comment to the existing reply box. */
    function attachPdfEdit(fixed,draftKey,token,viewer,body,actions,closeButton,pinSource,reloadKey){
      if(!onDocumentReference||!canAddDocumentNotes())return;
      const documentToken=draftKey&&root.OrreryPdfRegionNote?.documentToken?.(draftKey)||Symbol('recorded-pdf-view');
      const current=()=>token===generation&&nativePreview?.isConnected&&
        nativePreview.getAttribute('src')?.split('#',1)[0]===fixed.url&&!host.hidden&&visible&&canAddDocumentNotes();
      const form=create('section','conversation-preview-notice conversation-pdf-edit');form.hidden=true;
      form.setAttribute('aria-label','Edit this PDF');form.tabIndex=-1;
      const region=root.OrreryPdfRegionNote;let ownerCurrent=null,moves=0;
      // Whose PDF this is, taken when its pages are first asked for.
      const regionCurrent=()=>{ownerCurrent??=capturePdfEditOwner?.()??null;return ownerCurrent?.()===true&&current();};
      const page=create('input','conversation-reply-edit');
      page.type='number';page.min='1';page.max='9999';page.step='1';page.value=String(fixed.page);
      page.setAttribute('aria-label','PDF page');page.title='Go to page';
      const count=create('span','conversation-pdf-page-count',''),pager=create('div','conversation-pdf-region-pageno');
      pager.append(page,count);
      const wanted=()=>/^[1-9]\d{0,3}$/u.test(page.value)?Number(page.value):null;
      const unavailable=create('p','','PDF notes are not available right now. Close Edit PDF and open it again.');
      body.insertBefore(form,viewer);
      // Pages load on the first Edit or with the thumbnails; opening a PDF only shows it.
      const controller=pdfRegionPicker=region?.mount?.({form,beside:body,source,note:fixed.note,pager,draftKey,location:fixed.location,
        referenceLabel:fixed.label,filePath:fixed.path,getPage:wanted,fill:true,openUrl:openPdfUrl,reloadKey,
        // The browser's PDF view turns to a page only when its address changes.
        move(number){
          moves++;openPdf?.cover();
          for(const frame of body.querySelectorAll(':scope > iframe'))frame.contentWindow.location.replace(fixed.url+'#page='+number+'&go='+moves);
        },
        onPage:number=>{if(document.activeElement!==page)page.value=String(number);},
        onPages:number=>{count.textContent='/ '+number;},
        onUnavailable:reason=>{if(current()){toggle(false);root.showToast?.(reason,true);}},
        isCurrent:regionCurrent,regionSendReady:true,
        onFree:()=>openPdf?.free(),onStale:()=>openPdf?.now(),
        stage:value=>onDocumentReference({...value,pinSource,path:fixed.path,documentToken},()=>{},
          {append:true,pdfViewIsCurrent:draftKey?()=>region.openFor(draftKey):regionCurrent})})??null;
      body.classList.toggle('conversation-pdf-beside',Boolean(controller));
      page.addEventListener('change',()=>controller?.goTo(wanted()));
      function toggle(open=form.hidden){
        if(!current())return null;
        changePdfView(nativePreview,()=>{
          form.hidden=!open;
          host.toggleAttribute('data-pdf-pages',open);
          host.classList.toggle('conversation-preview-document',form.hidden&&!fixed.note.document);
        });
        edit.setAttribute('aria-pressed',String(!form.hidden&&!readingDocument()));
        if(form.hidden){openPdf?.uncover();readingPages=false;controller?.hide();return null;}
        openPdf?.cover();
        const ready=controller&&canStagePdfRegions()===true&&regionCurrent();
        if(ready)unavailable.remove();else{controller?.hide();form.append(unavailable);}
        form.focus({preventScroll:true});if(!ready)return null;
        void controller.show().then(()=>openPdf?.remember());
        return controller;
      }
      // Reading aloud uses the same page view. Pages it opened itself close with it,
      // unless a note is being written on them.
      let readingPages=false;
      pdfEditView=open=>{
        if(open){readingPages||=form.hidden;toggle(true);}
        else if(readingPages&&!form.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')?.value.trim()&&
          !form.querySelector('.conversation-pdf-region-editor:not([hidden]) .prompt-attachment')&&
          !form.querySelector('.conversation-pdf-region-editor:not([hidden])[data-comment-voice]'))toggle(false);
      };
      // Notes work on the same pages while reading; pressing the key then ends the
      // reading and leaves them for notes.
      const edit=iconButton('conversation-preview-add-pdf-note','edit','Add notes',()=>{
        if(!readingDocument()){toggle();return;}
        reading.stop();readingPages=false;toggle(true);
      });
      edit.setAttribute('aria-pressed','false');
      for(const type of ['pointerdown','mousedown','keydown','keyup'])
        form.addEventListener(type,event=>{if(event.key!=='Escape')event.stopPropagation();});
      // A PDF opened from a note stays beside the conversation, as before.
      if(!fixed.note.document)host.classList.add('conversation-preview-document');
      actions.insertBefore(edit,closeButton);
      // A note's chip above the reply box opens these pages.
      if(draftKey)releasePdfPages=region?.showsPages?.(draftKey,()=>current()?toggle(true)?.show():null)??null;
      // A note left unfinished on this PDF is shown again.
      if(region?.hasDraft?.(draftKey))toggle(true);
      return value=>{fixed=value;};
    }

    /* An open PDF follows its file. It looks only when a card of the same file arrives or
       the agent's work ends, and waits while a comment is being written on it, while it is
       read aloud and while this Reader is not on screen. */
    function followPdf({reference,rebind,report,token,body,location,media,setFixed}){
      const BEHIND='conversation-pdf-behind',scope=new AbortController(),signal=scope.signal;
      let due=false,running=null,unseen=false;
      const live=()=>token===generation&&!signal.aborted&&Boolean(nativePreview?.isConnected);
      const waits=()=>!visible||readingDocument()||pdfRegionPicker?.busy()===true;
      const run=()=>running??=Promise.resolve().then(async()=>{
        while(due&&live()&&!waits()){due=false;if(await renew()===null)due=true;}
      }).finally(()=>{running=null;});
      // null: something came between, so look again once it is over.
      async function renew(adding=false){
        // The server refuses a grant once its file has been saved again. A note's PDF can be
        // open without one: then its pages tell, and before any was read it is opened again.
        if(await(media?source.documentMedia({media},{signal,metadata:true}).then(()=>true,()=>false):pdfRegionPicker?.same())||!live())return;
        try{
          const ref=reference();
          const data=await (ref.note?source.documentNote(ref.note,{signal}):source.reference(ref.id,{signal}));
          // The link must still lead to the same file.
          if(!data||ref.note&&(data.kind!=='pdf'||data.location!==location))return;
          const nextMedia=data.media||data.media_ref;
          const file=await source.documentMedia(nextMedia?{media:nextMedia}:{...ref.note,wiki:ref.note.wiki!==false},{signal,metadata:true});
          const fixed=file.mime==='application/pdf'&&(recordedFixedPdf(ref,data,nextMedia,file)||linkedPdf(ref,data,file,''));
          if(!fixed||!live())return;
          if(!adding&&waits())return null;
          const drawn=pdfRegionPicker?await pdfRegionPicker.renew(fixed.note,adding):true;
          if(!drawn||!live())return drawn;
          const frame=documentView.mediaElement('pdf',fixed.label),page=pdfRegionPicker?.page();
          frame.src=fixed.url+(page?'#page='+page:'');
          media=nextMedia;setFixed(fixed);place(frame);report(true);
          remember();
          return true;
        }catch(_){if(live())report(false);}
      }
      // The browser's own PDF view cannot say where it is. On screen it stays as it is, with
      // the new one behind it until the pages for notes or reading cover it.
      function place(frame){
        const old=nativePreview,{offsetWidth,offsetHeight}=body.querySelector(':scope > iframe');
        Object.assign(frame.style,{width:offsetWidth+'px',height:offsetHeight+'px'});
        nativePreview=frame;unseen=true;
        if(host.hasAttribute('data-pdf-pages')){old.replaceWith(frame);freshFull();return;}
        frame.classList.add(BEHIND);
        if(old.classList.contains(BEHIND))old.replaceWith(frame);else old.after(frame);
      }
      // The next look at the plain view in full screen opens its copy again, from the new file.
      function freshFull(){if(pdfFull){pdfFull.copy?.remove();pdfFull.copy=null;pdfFull.viewer=nativePreview;}}
      // While the agent works, the words of this file are read, so that its changes can be shown.
      function remember(){if(agentWorks)void pdfRegionPicker?.readAll();}
      return Object.freeze({location,remember,stop:()=>scope.abort(),
        look(next){if(next)rebind(next);due=true;void run();},
        // A comment is added on a file that was saved again: this one is not waited for.
        async now(){await running;return visible&&!readingDocument()&&live()&&await renew(true)===true;},
        free(){if(due)setTimeout(run,0);},
        cover(){
          if(!nativePreview?.classList.contains(BEHIND))return;
          for(const frame of body.querySelectorAll(':scope > iframe'))if(frame!==nativePreview)frame.remove();
          nativePreview.classList.remove(BEHIND);
          freshFull();changePdfView(nativePreview,()=>{});
        },
        // A new one is first seen at the page that was open for notes.
        uncover(){
          const page=unseen&&pdfRegionPicker?.page();unseen=false;
          if(page)for(const frame of [nativePreview,pdfFull?.copy])if(frame)frame.src=frame.getAttribute('src').split('#',1)[0]+'#page='+page;
        }});
    }

    /* A Markdown file in Edit follows its saved file, at the same times as a PDF. It waits while a comment
       box is open on it, while words are being selected and while this Reader is not on screen. */
    function followMarkdown({name,read,live,busy,renewed,rebind,report,conversation,clear}){
      const scope=new AbortController();let due=false,running=null,timer=0;
      const selecting=()=>{const selection=root.getSelection();return Boolean(selection)&&!selection.isCollapsed&&host.contains(selection.anchorNode);};
      const waits=()=>!visible||!markdownEdit&&conversationKey?.()===conversation||busy()||selecting();
      const run=()=>running??=(async()=>{
        while(due&&live()&&!scope.signal.aborted){
          if(waits()){if(selecting()){clearTimeout(timer);timer=setTimeout(run,1000);}return;}
          due=false;
          let data;
          try{data=await read(scope.signal);}catch(_){if(live())report(false);return;}
          if(scope.signal.aborted||!live())return;
          report(true);
          if(waits())due=true;else renewed(data);
        }
      })().finally(()=>{running=null;});
      return Object.freeze({name,rebind,look(){due=true;void run();},free(){if(due)setTimeout(run,0);},
        stop(){scope.abort();clearTimeout(timer);clear();}});
    }

    let agentWorks=false;
    function agentState(state){
      if(agentWorks===(state==='work'))return;
      const ended=agentWorks&&state!=='work';
      agentWorks=state==='work';
      if(ended){openPdf?.look();openMarkdown?.look();}else openPdf?.remember();
    }

    function stopReading(){
      if(reading&&(reading.owner===scroll||reading.owner===host))reading.stop();
    }
    function closePdfSpeech(){
      stopReading();
      disposePdfSpeech?.();disposePdfSpeech=null;
    }

    // Anchor both menus to this Reader, even when it shares a window with another.
    function readingLayout(body,bar,status,menus,follow){
      let panel;
      function place(){
        if(bar.hidden||!bar.isConnected)return;
        const anchor=bar.getBoundingClientRect(),frame=body.getBoundingClientRect();
        if(!anchor.width)return;
        let top=anchor.top;
        if(panel){
          const width=Math.min(frame.width-12,350),left=Math.max(0,Math.min(anchor.left,frame.right-width-6));
          const tools=body.querySelector('.conversation-pdf-region-float')?.getBoundingClientRect();
          if(tools?.width&&tools.left<left+width+8)top=Math.min(top,tools.top);
          Object.assign(panel.style,{maxHeight:Math.max(96,Math.floor(top-frame.top-80))+'px',width:width+'px',
            bottom:root.innerHeight-top+8+'px',left:left+'px'});
          top-=panel.offsetHeight+8;
        }else if(status.textContent)top-=status.offsetHeight+6;
        const inset=Math.max(66,Math.ceil(frame.bottom-top)+12)+'px';
        if(body.style.getPropertyValue('--reading-room')!==inset){
          body.style.setProperty('--reading-room',inset);follow();
        }
      }
      const resize=new ResizeObserver(place);
      for(const menu of menus)menu.addEventListener('toggle',()=>{
        if(menu.matches(':popover-open')){panel=menu;resize.observe(menu);}
        else{resize.unobserve(menu);if(panel===menu)panel=null;}
        place();
      });
      return {
        open(){resize.observe(body);resize.observe(bar);resize.observe(status);root.addEventListener('resize',place);place();},
        close(){
          resize.disconnect();root.removeEventListener('resize',place);
          for(const menu of menus)if(menu.matches(':popover-open'))menu.hidePopover();
          panel=null;body.style.removeProperty('--reading-room');
        }
      };
    }
    function attachPlayer(shownPdf,token,body,actions,closeButton,markdown=null){
      const voice=root.OrreryPdfSpeech,speeds=voice.SPEEDS;
      // Another window in front does not end the reading.
      const isCurrent=()=>session?.button?.classList.contains('read-reply')||
        body.isConnected&&(!actions||token===generation&&!host.hidden)&&(visible||behind);
      // The pages are asked for with the same grant as those on screen.
      const note=()=>{
        const {media,document,target,wiki}=shownPdf().note;
        return media?{media}:{document,target,...(wiki===undefined?{}:{wiki})};
      };
      let session=null,chain=Promise.resolve();
      const play=actions&&iconButton('conversation-preview-pdf-speech',null,'Read aloud',()=>{
        if(session&&!session.player.state().ended)close();
        else if(session&&!session.button)void resume(true);
        else openBar(markdown?voice.textViewer(markdown()):null);
      });
      function pressed(value){
        if(!play||play.getAttribute('aria-pressed')===String(value))return;
        play.innerHTML=voice.speechIcon(value);
        play.setAttribute('aria-pressed',String(value));play.title=value?'Stop reading':'Read aloud';
        play.setAttribute('aria-label',play.title);play.dataset.tip=play.title;
      }
      pressed(false);
      const bar=create('div','conversation-pdf-player');bar.setAttribute('role','group');bar.setAttribute('aria-label',shownPdf?'PDF reading':'Reading');bar.hidden=true;
      const key=(cls,icon,name,action)=>iconButton('conversation-pdf-player-key '+cls,icon,name,action);
      const toggle=key('conversation-pdf-player-toggle','speechPause','Pause',()=>{
        if(!session)return;
        const state=session.player.state();
        if(!state.paused&&!session.stopped){session.player.setPaused(true);return;}
        void resume();
      });
      async function resume(fromStart=false){
        const own=session;
        if(!await free()||session!==own)return;
        if(own.stopped){begin(own.stopped);return;}
        const state=own.player.state();
        // The heading starts at the beginning even if the last run began partway through.
        if(own.newVoice){begin({page:1,at:0},{fresh:true});return;}
        if(state.ended&&(fromStart||!state.first)){goTo({page:1,at:0});return;}
        own.player.setPaused(false);keepWatch();
      }
      // A voice conversation comes first, and headphones that are pulled out must not leave the
      // speakers reading. Going on is always the person's own press.
      const REASONS={conversation:'Paused for voice input. Stop it, then press play.',output:'Paused because the sound output changed.',
        unwatched:'Paused because changes of the sound output could not be noticed.'};
      const listening=()=>root.OrreryVoices?.listening?.()===true;
      function hold(reason){
        const own=session;if(!own)return;
        own.watching?.abort();own.watching=null;own.player.setPaused(true);own.held=REASONS[reason];paint();
      }
      // Before anything sounds again. The page knows its own microphone, the server that of other windows.
      async function free(){
        const own=session;if(!own)return false;
        const {stop}=listening()?{stop:'conversation'}:await voice.watch().catch(error=>voice.offline(error)?{}:{stop:'unwatched'});
        if(session!==own)return false;
        if(stop){hold(stop);return false;}
        own.held='';return true;
      }
      function keepWatch(){
        const own=session;if(!own||own.watching)return;
        const {signal}=own.watching=new AbortController();
        void (async()=>{
          let output='',missed=0;
          while(!signal.aborted){
            const seen=await voice.watch(output,signal).catch(error=>({failed:true,offline:voice.offline(error)}));
            if(signal.aborted)return;
            if(seen.failed){
              if(!seen.offline&&++missed>1){hold('unwatched');return;}
              await new Promise(resolve=>setTimeout(resolve,1000));continue;
            }
            missed=0;
            if(seen.stop){hold(seen.stop);return;}
            output=seen.output||'';
          }
        })();
      }
      // A move supersedes any earlier one that is still looking up its page.
      const moving=()=>{if(!session)return 0;session.seeking=false;return ++session.turn;};
      const back=key('','speechBack','Back 10 seconds',()=>{moving();if(session&&!session.player.seekBy(-10))rewind(70);});
      const forward=key('','speechForward','Forward 10 seconds',()=>{moving();session?.player.seekBy(10);});
      const previous=key('','speechPrevious','Previous sentence',()=>{moving();if(session&&!session.player.step(-1))rewind(1);});
      const next=key('','speechNext','Next sentence',()=>{moving();session?.player.step(1);});
      const seek=create('div','conversation-pdf-player-seek'),made=create('div','conversation-pdf-player-made');
      made.setAttribute('aria-hidden','true');
      const range=create('input','conversation-pdf-player-range');
      range.type='range';range.min='0';range.max='1000';range.step='1';range.value='0';range.setAttribute('aria-label','Position in document');
      seek.append(made,range);
      // The speed uses the same bar as the effort setting; its word shows the value.
      const rate=create('div','conversation-pdf-player-speed');let speed=1;
      const slider=root.EffortSlider?.mount(rate,{levels:speeds.map(value=>value+'×'),value:'1×',fallback:'1×',compact:true,
        label:'Reading speed',name:'pdfSpeed',resetLabel:'Reset speed to 1×',onChange:value=>{
          speed=value===null?1:parseFloat(value);
          if(value===null)slider.setValue('1×');
          session?.player.setRate(speed);
        }});
      const follow=button('cockpit-control conversation-action conversation-pdf-player-follow','Back to current',()=>{
        if(!session)return;
        session.follow=true;session.marked=null;if(!session.viewer)pdfEditView?.(true);paint();
      });
      follow.hidden=true;
      const shut=key('conversation-pdf-player-close','speechStop','Close reading',()=>{close();(play||body).focus({preventScroll:true});});
      const status=create('div','conversation-pdf-player-status');status.setAttribute('role','status');
      const controls=voice.controls(bar,{restart:()=>goTo({page:1,at:0},true),change:async name=>{
        const own=session;if(!own)return;
        const turn=moving();
        own.voice=name;own.newVoice=true;
        if(own.player.state().ended||own.stopped)return;
        if(!own.player.state().paused)await free();
        if(session!==own||own.turn!==turn)return;
        const state=own.player.state(),clip=state.clip||state.heard;
        if(!state.ended)begin(clip?{page:clip.page,at:clip.from}:own.start,{fresh:true,hold:state.paused});
      }});
      const more=key('reading-more','speechMore','More playback controls',null);
      const menu=create('div','reading-menu reading-actions'),row=create('div','reading-steps');
      menu.popover='auto';menu.setAttribute('role','group');menu.setAttribute('aria-label','Playback controls');
      more.popoverTargetElement=menu;toggle.popoverTargetAction='show';
      menu.onbeforetoggle=e=>{toggle.popoverTargetElement=e.newState==='open'?menu:null;};
      row.append(controls.first,previous,back,forward,next,shut);
      const settings=create('div','reading-rate');
      settings.append(rate,key('','close','Close controls',()=>menu.hidePopover()));
      menu.append(seek,row,settings);
      const margins=shownPdf&&voice.marginSwitch?.(menu);
      bar.append(controls.voice,toggle,more,follow,status,controls.menu,menu);
      const layout=readingLayout(body,bar,status,[controls.menu,menu],()=>{
        if(session?.follow&&session.marked)picker()?.mark(session.marked,true);
      });
      // The page view closes on Escape elsewhere; keys here stay with the bar.
      for(const type of ['pointerdown','mousedown','keydown','keyup'])
        bar.addEventListener(type,event=>{if(event.key!=='Escape'||bar.querySelector('.reading-menu:popover-open'))event.stopPropagation();});
      const say=text=>{if(status.textContent!==text)status.textContent=text;};
      const picker=()=>session?.viewer||pdfRegionPicker;
      const linesOf=async page=>await picker()?.lines(page)??null;
      // Characters per page place a sentence inside the document's length.
      async function measure(page){
        const own=session;
        if(!own||own.lengths.has(page))return;
        own.lengths.set(page,0);
        const lines=await linesOf(page);
        if(session!==own)return;
        if(lines)own.lengths.set(page,root.OrreryPdfRegionNote.speech.length(lines));
        else own.lengths.delete(page);
        paint();
      }
      const fraction=(page,at)=>{
        const length=session.lengths.get(page);
        return (page-1+(length?Math.min(1,at/length):0))/session.pages;
      };
      function paint(){
        const own=session;if(!own)return;
        const state=own.player.state(),clip=state.clip;
        own.book?.update(state);controls.update(clip);
        if(!state.paused&&!own.stopped&&listening()){hold('conversation');return;}
        if(state.paused){own.watching?.abort();own.watching=null;}
        const held=state.paused||Boolean(own.stopped);
        if(reading)reading.active=!held&&!state.ended;
        if(state.ended&&!own.ended)bar.querySelector('.reading-menu:popover-open')?.hidePopover();
        own.ended=state.ended;
        pressed(!state.ended);
        own.button?.reading(!state.ended&&!own.stopped?own.passage:null);
        if(toggle.dataset.held!==String(held)){
          toggle.dataset.held=String(held);toggle.replaceChildren(svgIcon(held?'speechPlay':'speechPause'));
          toggle.title=held?'Play':'Pause';toggle.setAttribute('aria-label',toggle.title);
        }
        const count=picker()?.pageCount()||0;
        if(count>1)own.pages=count;
        const page=Math.min(clip?.page??own.target,own.pages||Infinity);
        range.disabled=!own.pages;
        if(clip?.spans)void measure(clip.page);
        if(own.pages&&!own.seeking){
          let at=0,passed=clip?.spans?state.time/clip.duration*clip.spans.reduce((sum,[a,b])=>sum+b-a,0):0;
          for(const [a,b] of clip?.spans??[]){at=a+Math.min(passed,b-a);if(passed<b-a)break;passed-=b-a;}
          range.value=String(Math.round(1000*fraction(page,at)));
          range.setAttribute('aria-valuetext','Page '+page+' of '+own.pages);
        }
        const known=own.pages?state.buffered.filter(item=>item.spans&&own.lengths.get(item.page)):[];
        const shape=known.flatMap(item=>item.spans.map(([a,b])=>[fraction(item.page,a),fraction(item.page,b)]));
        const drawn=JSON.stringify(shape);
        if(drawn!==own.drawn){
          own.drawn=drawn;
          made.replaceChildren(...shape.map(([from,to])=>{
            const node=create('span');node.style.left=100*from+'%';node.style.width=100*(to-from)+'%';return node;
          }));
        }
        for(const item of known.length?[]:state.buffered)if(item.spans)void measure(item.page);
        const marked=state.heard?.spans?state.heard:null;
        if(marked!==own.marked){own.marked=marked;picker()?.mark(marked,own.follow);}
        follow.hidden=own.follow||!picker();
        if(own.message||own.held)say(own.message||own.held);
        else if(state.ended)say('Reading complete.'+(own.missed?' Some text was left out.':''));
        else if(own.offline&&state.waiting)say('Waiting for connection…');
        else if(state.waiting)say(clip?'Waiting for audio…':'Preparing page '+own.target+'…');
        else say(state.paused?'Paused.':'');
        // Another place became the one being heard: go on making from its end.
        if(!state.made){
          own.abort?.abort();own.offline=false;own.continuing=false;
          if(state.complete)own.player.resume();else continueRun();
        }
      }
      // What is asked for is given up before the next place is made.
      const TROUBLE={
        empty:'No readable text in this PDF.',
        changed:'The PDF was saved again. Close reading and start it again.',
        speech_missing:'Turn on Converse once to install the voices, then press play.',
        pdf_text_unavailable:'The text of this PDF cannot be read here.'
      };
      function produce(start,attempt=0){
        const own=session;if(!own)return;
        own.abort?.abort();own.player.release();
        const abort=own.abort=new AbortController();
        const live=()=>session===own&&own.abort===abort&&!abort.signal.aborted&&isCurrent();
        chain=chain.then(async()=>{
          if(!live())return;
          const before=own.player.state().buffered.length;
          const {status,pages,missed}=await voice.read({source,note,version:()=>picker()?.version(),start,signal:abort.signal,player:own.player,
            voice:own.voice,book:own.book,onNetwork:value=>{if(live()){own.offline=value;paint();}},
            viewer:picker(),
            onPreparing:info=>{if(live()){own.target=info.page;own.pages=info.pages??own.pages;paint();}}});
          if(!live())return;
          const state=own.player.state();
          own.pages=pages??own.pages;own.missed||=missed>0;
          if(status==='stopped')return;
          if(status==='done'||status==='empty'&&state.buffered.length){own.player.complete();paint();return;}
          if(status==='empty'&&own.viewer){stop();root.showToast?.('No readable text.',true);return;}
          if(TROUBLE[status]){fail(start,TROUBLE[status]);return;}
          // One missed page turn: go on where the audio ends. A second failure stops everything.
          if(state.buffered.length>before){continueRun();return;}
          if(attempt<2){
            await new Promise(resolve=>setTimeout(resolve,1000));
            if(live())produce(start,attempt+1);
            return;
          }
          fail(start,'Reading is not available right now. Press play to try again.');
        });
      }
      function fail(start,message){
        const own=session;if(!own)return;
        own.abort?.abort();own.watching?.abort();own.watching=null;own.player.stop();picker()?.mark(null);
        own.stopped=start;own.message=message;paint();
      }
      // The place after the last sentence made: the same page, or the next one.
      function continueRun(){
        const own=session;if(!own||own.continuing)return;
        const last=own.player.state().last;
        if(!last)return;
        own.player.resume();own.continuing=true;
        const abort=own.abort=new AbortController();
        void (async()=>{
          const lines=last.spans?await voice.retry(()=>picker().lines(last.page,true),abort.signal,value=>{
            if(session===own&&own.abort===abort){own.offline=value;paint();}
          }).catch(()=>null):null;
          if(session!==own||own.abort!==abort)return;
          own.continuing=false;
          if(!lines){fail({page:last.page},'Reading unavailable.');return;}
          const place=root.OrreryPdfRegionNote.speech.after(lines,last.to);
          if(place)produce({page:last.page,...place});
          else if(own.pages&&last.page>=own.pages){own.player.complete();paint();}
          else produce({page:last.page+1});
        })();
      }
      // Make and play from a place that has no audio yet.
      function begin(start,options){
        const own=session;if(!own)return;
        if(own.stopped){own.player=createPlayer();own.stopped=null;}
        own.message='';own.continuing=false;own.follow=true;own.target=start.page;
        if(own.newVoice){options={...options,fresh:true};own.newVoice=false;}
        own.start=start;own.offline=false;
        own.player.newRun(options);produce(start);keepWatch();paint();
      }
      async function goTo(start,restart=false){
        if(!session)return;
        const own=session,turn=moving();
        if((restart||own.held)&&!await free()||session!==own||own.turn!==turn)return;
        session.follow=true;session.marked=null;session.message='';
        if(start.at!==undefined&&!session.stopped&&!own.newVoice&&session.player.jump(start.page,start.at)){keepWatch();paint();return;}
        begin(start);
      }
      // Before the first sentence made: start again further up the page.
      async function rewind(characters){
        const own=session,first=own?.player.state().first;
        if(!first?.spans)return;
        const turn=moving(),latest=()=>session===own&&own.turn===turn;
        let page=first.page,lines=await linesOf(page);
        if(!latest()||!lines)return;
        const speech=root.OrreryPdfRegionNote.speech;
        let place=speech.sentence(lines,first.from,characters);
        if(!place&&page>1){
          lines=await linesOf(--page);
          if(!latest()||!lines)return;
          place=speech.sentence(lines,speech.length(lines)-1);
        }
        if(place)goTo({page,...place});
      }
      range.addEventListener('input',()=>{
        if(!session?.pages)return;
        moving();session.seeking=true;
        const page=Math.min(session.pages,Math.floor(Number(range.value)/1000*session.pages)+1);
        range.setAttribute('aria-valuetext','Page '+page+' of '+session.pages);range.title='Page '+page;
      });
      range.addEventListener('change',async()=>{
        const own=session;if(!own?.pages)return;
        const value=Math.min(1,Number(range.value)/1000)*own.pages;
        const page=Math.min(own.pages,Math.floor(value)+1),turn=++own.turn;
        const lines=await linesOf(page);
        if(session!==own||own.turn!==turn||own.held&&!await free()||own.turn!==turn)return;
        own.seeking=false;
        const speech=root.OrreryPdfRegionNote?.speech,length=lines?speech.length(lines):0;
        if(!length){goTo({page});return;}
        own.lengths.set(page,length);
        const at=Math.min(length-1,Math.floor((value-(page-1))*length));
        if(!own.stopped&&own.player.jump(page,at)){own.follow=true;own.marked=null;keepWatch();paint();return;}
        const place=speech.sentence(lines,at);
        goTo(place?{page,...place}:{page});
      });
      function createPlayer(){
        const player=voice.makePlayer({rate:speed});
        player.listen(()=>{if(session?.player===player&&!session.stopped)paint();});
        return player;
      }
      function openBar(viewer=null,button=null,passage=null){
        if(!isCurrent())return;
        if(root.OrreryVoiceInput?.busyReason?.()){root.showToast?.('Close voice input before reading aloud.',true);return;}
        if(viewer&&!viewer.pageCount()){root.showToast?.('No readable text.',true);return;}
        // The heading replaces a finished selection with the whole document.
        const fromStart=viewer||session?.button;
        reading?.stop();
        const from=fromStart?{page:1}:picker().selectedStart()??{page:picker().page()||shownPdf().page};
        // The player is made inside the click so that the browser lets it sound.
        session={viewer,button,passage,player:createPlayer(),lengths:new Map(),follow:true,target:from.page,pages:0,missed:false,message:'',held:'',turn:0};
        if(margins)margins.hidden=!!viewer;
        session.voice=controls.open();
        if(!button)session.book=voice.bookmark();
        reading={owner:button?.classList.contains('read-reply')?button:play?host:scroll,stop,active:true};
        button?.reading(passage);
        if(!bar.isConnected)body.after(bar);
        bar.hidden=false;pressed(true);
        if(!viewer)pdfEditView?.(true);
        actions?.querySelector(':scope > .conversation-preview-add-pdf-note')?.setAttribute('aria-pressed','false');
        if(!viewer)picker()?.setReader({read:goTo,scrolled:()=>{if(session){session.follow=false;paint();}}});
        layout.open();begin(from);
        if(!button)toggle.focus({preventScroll:true});
      }
      function stop(){
        const own=session;if(!own)return;
        layout.close();own.book?.update(own.player.state());
        session=null;own.abort?.abort();own.watching?.abort();own.player.stop();
        own.button?.reading(null);
        if(own.viewer)own.viewer.mark(null);else picker()?.setReader(null);
        bar.hidden=true;made.replaceChildren();range.value='0';say('');
        reading=null;
        if(play)openPdf?.free();else bar.remove();
        const notes=actions?.querySelector(':scope > .conversation-preview-add-pdf-note');
        if(notes)notes.setAttribute('aria-pressed',String(Boolean(body.querySelector(':scope > .conversation-pdf-edit:not([hidden])'))));
        pressed(false);
      }
      function close(){
        const pages=session&&!session.viewer;
        stop();if(pages)pdfEditView?.(false);
      }
      body.readSelection=(button,text)=>{
        if(session?.button===button&&button.active){close();return;}
        if(button.classList.contains('read-reply')){
          const doc=document.createElement('div');
          root.OrreryConversationMarkdown.renderDocument(text,doc);
          openBar(voice.textViewer(voice.markdownBlocks(doc).map(({text})=>({text}))),button,text);
        }else openBar(voice.textViewer([{text}]),button,text);
      };
      if(!play)return;
      body.after(bar);
      actions.insertBefore(play,closeButton);
      if(markdown){
        for(const event of ['wheel','touchmove','pointerdown','keydown'])
          body.addEventListener(event,e=>{
            if(!session||session.button||event==='pointerdown'&&e.target!==body||
               event==='keydown'&&!/^(Arrow|Page|Home|End| )/u.test(e.key))return;
            session.follow=false;paint();
          },{passive:true});
      }
      disposePdfSpeech=()=>{stop();bar.remove();play.remove();delete body.readSelection;};
      return play;
    }
    // Build the conversation controls on first use, then reuse the bar and speed.
    if(root.OrreryPdfSpeech)scroll.readSelection=(button,text)=>{
      attachPlayer(null,null,scroll);
      scroll.readSelection(button,text);
    };

    async function open(ref,{follow=false,saved=null,heading='',wiki=true,record=null,picture=false,full=false}={}){
      // Reader path clicks must use a recorded grant for video playback.
      if(ref.path&&/\.(mp4|mov|webm|stl|obj|step|stp)$/i.test(ref.path)){
        const recorded=ref.origin?.references?.find(item=>item.target===ref.path);
        if(recorded)ref=recorded;
      }
      const html=ref.id&&ref.format==='html'||ref.path&&/\.html$/i.test(ref.path);
      const remote=isRemoteContext();
      const peerHtml=remote&&ref.id&&(html||/\.html$/i.test(ref.label));
      const htmlReader=root.OrreryHtml&&(remote?peerHtml&&source.peerHtmlReader:html&&source.htmlDocument);
      if(html&&!htmlReader&&await source.openHtml?.(ref))return;
      if(picture?.ref)rememberNote(picture);else if(!follow&&!saved&&!picture)noteHistory.length=0;
      pictureOpen=Boolean(picture);if(!follow&&!saved&&!picture)markdownEdit=false;
      onBeforeOpen(ref);cancel();pdfEditView=null;current=null;selected=ref;markSelected();const token=generation;
      // Whose PDF this is, taken before another conversation can take the view.
      const conversation=conversationKey?.()||null;
      // Keep the current viewer (including zoom and scroll) if its first
      // directory lookup finishes after the file opens.
      function whenReady(attach){
        if(canAddDocumentNotes()){attach();return;}
        if(!isRemoteContext())return;
        waitingForPins=()=>{
          if(token!==generation||conversationKey?.()!==conversation||!canAddDocumentNotes())return;
          stopWaiting();
          attach(true);
        };
        root.addEventListener('oc:pin-ready',waitingForPins);
      }
      const pinOwner=()=>canAddDocumentNotes()&&root.pinDeck?.owner?.()||conversation;
      const pinSource={id:ref.id,format:ref.format,label:ref.label,kind:ref.kind,note:ref.note,media:ref.media,path:ref.path};
      if(peerHtml)pinSource.remote=true;
      if(ref.file)pinSource.file=ref.file;
      if(ref.pdf_location)pinSource.pdf_location=ref.pdf_location;
      const openingPdf=/\.(?:pdf|docx|pptx)$/i.test(ref.note?.target||ref.label);
      const remoteModel=(ref.remote||isRemoteContext())&&/\.(stl|obj|step|stp)$/i.exec(ref.path||ref.target||ref.note?.target||ref.label);
      const meshPeer=remoteModel&&source.meshPeer?.();
      let isMarkdown=!openingPdf&&(Boolean(ref.note)||(!ref.media&&/\.(?:md|markdown)$/i.test(ref.label)));
      host.classList.toggle('conversation-preview-pdf',openingPdf);
      host.classList.toggle('conversation-preview-document',isMarkdown);
      host.toggleAttribute('data-markdown-edit',markdownEdit&&!openingPdf);
      host.hidden=false;host.parentElement.classList.add('conversation-has-preview');onActivate(ref);
      const head=create('div','conversation-preview-head'),title=fileLabel('h3','conversation-preview-title',ref.label);
      const actions=create('div','oc-tray oc-tray--m');actions.dataset.traySelect='independent';
      const closeButton=iconButton('conversation-preview-close','close','Close preview',closeView);
      const pin=onFilePin?.(ref,record);
      function addPin(){
        if(!pin)return;
        const control=iconButton('conversation-file-pin-action','pin','Pin file to this conversation',pin.click);
        actions.insertBefore(control,actions.querySelector(':scope > .conversation-reveal,:scope > .conversation-preview-pdf-speech')||closeButton);
        pin.attach(control);
      }
      head.append(title,actions);actions.append(closeButton);
      if(noteHistory.length&&!pictureOpen){
        const back=iconButton('conversation-preview-back','back','Back to previous note',()=>{sourceView=false;previousNote();});
        actions.prepend(back);
      }
      // A PDF opened from a note belongs to the message that led to the note.
      let shown=ref;if(openingPdf)while(shown.via)shown=shown.via;
      if(onReference&&(shown.path?shown.origin:shown.id)){
        const reply=iconButton('conversation-preview-reply','reply','Reply with reference',()=>onReference(shown,ref.path||ref.label,record));
        reply.addEventListener('pointerdown',event=>event.preventDefault());
        actions.insertBefore(reply,closeButton);
      }
      const currentPdfNotice=openingPdf&&!ref.path&&!ref.media&&!ref.note&&!ref.input_image;
      const notice=create('div','conversation-preview-notice',ref.sticker??(currentPdfNotice?
        'Current saved file · may differ from when it was shown.':
        ref.path||ref.media||ref.note?'':ref.input_image?'Recorded input image':'Current file · may differ from the recorded edit'));
      if(currentPdfNotice){notice.title='This preview opens the latest saved file.';notice.classList.add('conversation-preview-current-pdf');}
      else if(notice.textContent)notice.classList.add('conversation-preview-current-file');
      const body=create('div','conversation-preview-content',/\.(docx|pptx)$/i.test(ref.label)?'Preparing PDF with LibreOffice…':'Loading preview…');body.tabIndex=0;
      host.replaceChildren(head,notice,body);closeButton.focus();
      function addReveal(){
        const reveal=iconButton('conversation-reveal','reveal','Reveal in file manager',async()=>{
          reveal.disabled=true;
          try{
            if(ref.path)await source.revealPath(ref.path);
            else await source.reference(ref.id||{...ref.note,wiki:ref.note.wiki!==false},{reveal:true});
            if(token===generation){
              notice.textContent='Selected in file manager';notice.classList.remove('conversation-preview-current-pdf','conversation-preview-current-file');
              clearTimeout(noticeTimer);
              noticeTimer=setTimeout(()=>{if(notice.textContent==='Selected in file manager')notice.textContent='';},4000);
            }
          }
          catch(error){if(token===generation)notice.textContent=error.message;}
          finally{reveal.disabled=false;}
        });
        actions.insertBefore(reveal,closeButton);
      }
      if(ref.path&&!remoteModel)addReveal();
      const openingRequest=request=new AbortController();
      let setFixed=null,shownPdf=null;
      const sameOwner=captureMailOwner?.(),usualNotice=notice.textContent,failed='Could not refresh this file.';
      function report(ok){
        if(ok&&notice.textContent===failed)notice.textContent=usualNotice;
        if(!ok&&conversationKey?.()!==conversation&&notice.textContent===usualNotice)notice.textContent=failed;
      }
      function rebind(next){
        if(peerHtml)return false;
        if(!ref.id||ref.id===next.id)return true;
        const key=htmlReader?'html_location':openingPdf?'pdf_location':'file';
        if(!sameOwner?.()||!ref[key]||ref[key]!==next[key])return false;
        ref=selected=shown=next;pinSource.id=next.id;
        return true;
      }
      const isOpening=()=>request===openingRequest&&token===generation&&!openingRequest.signal.aborted;
      async function firstRead(read){
        try{return await read();}
        catch(error){
          if(error.code!=='reference_expired'||!ref.id||ref.path||!pin?.renew||!isOpening())throw error;
          const id=await pin.renew(openingRequest.signal);
          if(!id||id===ref.id||!isOpening())throw error;
          for(const chip of host.closest('.conversation-panel').querySelectorAll('[data-ref-id]'))
            if(chip.dataset.refId===ref.id)chip.dataset.refId=id;
          known.delete(ref.id);ref.id=pinSource.id=id;remember(ref);
          return read();
        }
      }
      try{
        if(htmlReader){
          if(!peerHtml&&ref.html_location)pinSource.html_location=ref.html_location;
          const viewer=await root.OrreryHtml.open({host,body,actions,closeButton,notice,iconButton,
            quoteFile,onDocumentReference,canAddDocumentNotes,pinSource,readOnly:peerHtml,browser:()=>source.openHtml(ref),
            read:peerHtml?source.peerHtmlReader(ref):(signal,edit,image)=>signal===openingRequest.signal&&!edit&&!image
              ?firstRead(()=>source.htmlDocument(ref,null,signal)):source.htmlDocument(ref,edit,signal,image),
            live:()=>token===generation,
            player:blocks=>root.OrreryPdfSpeech&&attachPlayer(null,token,body,actions,closeButton,blocks),
            stop:()=>{if(readingDocument())reading.stop();}},openingRequest.signal);
          if(!isOpening()){viewer?.stop();return;}
          viewer.rebind=rebind;
          markdownEdit=true;openMarkdown=viewer;
          if(!peerHtml)addPin();
          return;
        }
        if(remoteModel){
          if(!meshPeer||!ref.remote||!isRemoteContext()||ref.kind!=='file'||ref.path||ref.note||ref.media||
             typeof ref.id!=='string'||!/^[a-f0-9]{32}$/.test(ref.id))throw Error('3D preview is only available for files on this computer.');
          if(/^st(e)?p$/i.test(remoteModel[1]))throw Error('STEP preview unavailable. Export as STL.');
          pinSource.remote=true;
        }
        const click=ref.path&&ref.origin&&ref.agent&&!isRemoteContext()&&/\.(pdf|docx|pptx|xlsx|mp4|mov|webm|stl|obj|step|stp)$/i.test(ref.path)
          ?{agent:ref.agent,event:ref.origin.id}:undefined;
        const fetchPreview=(options={signal:openingRequest.signal})=>ref.note?source.documentNote(ref.note,options):
          ref.media?source.documentMedia(ref.media,options):
          ref.path?source.pathPreview(ref.path,{...options,click}):source.reference(ref.id,options);
        let data=saved?.data||await firstRead(fetchPreview);
        if(!isOpening())return;
        if(meshPeer){
          if(source.meshPeer()!==meshPeer)return;
          if(data.kind!=='mesh'||typeof data.data!=='string'||!data.data)
            throw Error('Update ORRERY on the other PC to preview 3D files.');
          if(data.format!==remoteModel[1].toLowerCase()||typeof data.mesh_version!=='string'||!/^[a-f0-9]{64}$/.test(data.mesh_version)||
             typeof data.document_path!=='string'||!data.document_path||/[\x00-\x1f]/.test(data.document_path))
            throw Error('Invalid 3D preview.');
        }
        if(click&&data.reference){
          const shown=data.reference.location&&findShownPdf(data.reference.location);
          return open(shown?.ref||{...data.reference,origin:ref.origin},{record:shown?.record||ref.origin});
        }
        // Mail already supplied a checked preview. Only a bare conversation path needs a shown file.
        if(ref.path&&!saved?.data&&data.kind==='pdf'){
          const shown=findShownPdf(data.location);
          if(!shown&&click&&ref.origin.kind==='mail'&&/\.pdf$/i.test(ref.path)){
            const checked=await source.mailPathPreview(ref.path,{signal:openingRequest.signal});
            if(isOpening())return open({...ref,mailPath:true},{saved:{data:checked}});
            return;
          }
          if(!shown)throw new Error('Ask the agent to share this file with show_files, then open it from the conversation.');
          return open(shown.ref,{record:shown.record});
        }
        if(ref.note){
          if(data.label)setLabel(title,data.label);
          isMarkdown=data.kind==='text'&&Boolean(data.document);
          host.classList.toggle('conversation-preview-document',isMarkdown);
        }
        host.classList.toggle('conversation-preview-pdf',data.kind==='pdf');
        // Choose the columns when opening the file, independently of the pencil.
        host.toggleAttribute('data-visual-preview',!!onDocumentReference&&(
          data.kind==='video'||data.kind==='mesh'||data.kind==='image'&&!data.animated));
        body.toggleAttribute('data-scoped-document',isMarkdown);
        body.replaceChildren();
        const fits=text=>typeof text==='string'&&text.length<=MAX_TEXT*2&&(text.length<=MAX_TEXT||[...text].length<=MAX_TEXT);
        const noteOptions=()=>({
          body,host,source,ref,data,actions,closeButton,iconButton,owner:pinOwner()||'local',
          isCurrent:()=>token===generation&&!host.hidden&&visible&&canAddDocumentNotes(),
          stage:(value,path,key)=>onDocumentReference({...value,pinSource,path,
            documentToken:root.OrreryImageRegionNote.documentToken(key)},()=>{},
            {append:true,pdfViewIsCurrent:()=>root.OrreryImageRegionNote.openFor(key)}),
        });
        if(data.kind==='workbook'&&ref.id){
          const book=await import('./conversation_workbook.js');
          if(!isOpening())return;
          const edit=onDocumentReference&&canAddDocumentNotes()?iconButton('conversation-preview-edit-markdown','edit','Comment on cells',()=>{}):null;
          if(edit)actions.insertBefore(edit,closeButton);
          openMarkdown=book.mount({body,data,edit,read:signal=>fetchPreview({signal}),live:()=>visible&&token===generation&&!host.hidden,
            stage:value=>onDocumentReference({...value,pinSource,path:data.document_path},()=>{},{append:true})});
        }else if(data.kind==='text'&&fits(data.text)){
          const raw=create('pre','conversation-preview-text',data.text),markdown=root.OrreryConversationMarkdown;
          if(markdown){raw.textContent='';markdown.renderText(data.text,raw);}
          if(isMarkdown&&typeof markdown?.renderDocument==='function'){
            // Drawn as a document by default; Source shows the file's own text.
            // Attachments resolve only through the open document's scope.
            const changes=root.OrreryDocumentChanges,render=text=>markdown.renderDocument(text,create('div','conversation-preview-markdown'),{
              media:spec=>documentView.embed(data.document,spec),wikiLink:documentView.wikiLink,
              relativeLink:documentView.relativeLink,obsidian:true
            });
            // drawn: the text in doc. seen: the text at the last click on the file, once a newer one is drawn.
            let doc=null,drawn=data.text,seen=null,quotes=null,usual=null,revision=0;
            // The file was saved again: only what changed is drawn anew, and what is being read stays where it is.
            function redraw(){
              let fresh,before;
              if(readingDocument()){reading.stop();root.showToast?.('Reading stopped because the document changed.',true);}
              try{fresh=render(data.text);before=render(seen??drawn);}catch(_){return;}
              void resolveWikiLinks(fresh,data.document,followLink);
              const was=quotes?.read(),hold=holdBlocks(body,doc);
              seen??=drawn;drawn=data.text;
              changes.renew(doc,fresh);documentView.showRemoteImages(doc);
              const saved=++revision;
              void changes.markRanges(doc,before,()=>saved===revision&&seen!==null&&token===generation);
              quotes?.renewed(was);hold();
            }
            function tellLost(numbers){
              const top=body.getBoundingClientRect().top;
              if(numbers.length){
                usual??=[notice.textContent,notice.className];
                notice.className='conversation-preview-notice';notice.textContent='The file changed. Select the place again for quote '+numbers.join(', ')+'.';
              }else if(usual){[notice.textContent,notice.className]=usual;usual=null;}
              if(body.scrollTop)body.scrollTop+=body.getBoundingClientRect().top-top;
            }
            notePlace=()=>({ref,data,record,...documentView.captureLayout(doc,body)});
            const followLink=link=>{
              if(token!==generation)return;
              rememberNote(notePlace());
              const options={follow:true,heading:link.heading,wiki:link.wiki,record};
              if(link.target)open({label:link.target,via:ref,from:data.document_path,note:{document:data.document,target:link.target,wiki:link.wiki}},options);
              else open(ref,{...options,saved:{data}});
            };
            let readButton=null,inkView=null;
            const toggle=iconButton('conversation-preview-source','source','Source',()=>{sourceView=!sourceView;show();});
            const show=()=>{
              if(!sourceView&&!doc){
                // A drawing failure shows the file's own text, never an error in its place.
                try{doc=render(data.text);changes?.remember(doc);drawn=data.text;
                  documentView.restoreLayout(doc,saved);
                  resolveWikiLinks(doc,data.document,followLink);
                }
                catch(_){doc=raw;toggle.disabled=true;toggle.title='Markdown view unavailable for this file';}
              }
              if(readingDocument())reading.stop();
              if(readButton)readButton.hidden=sourceView||doc===raw;
              quoteFile(null);body.replaceChildren(sourceView?raw:doc);body.scrollTop=0;
              inkView?.toggle(markdownEdit&&!sourceView&&doc!==raw);
              if(!sourceView&&doc!==raw){
                documentView.showRemoteImages(doc);
                const path=data.document_path;
                if(onDocumentReference&&typeof path==='string')quotes=quoteFile({doc,view:body,path,free:()=>openMarkdown?.free(),lost:tellLost,
                  add:value=>onDocumentReference({...value,pinSource,path,documentToken:path},()=>{},{append:canAddDocumentNotes()})});
              }
              if(!sourceView&&doc!==raw&&drawn!==data.text)redraw();
              if(toggle.disabled)return;
              toggle.setAttribute('aria-pressed',String(sourceView));
              toggle.title=sourceView?'Show as Markdown':'Show the original text';
            };
            if(onDocumentReference&&typeof data.document_path==='string'){
              const edit=iconButton('conversation-preview-edit-markdown','edit','Add notes',()=>{
                markdownEdit=!markdownEdit;
                // Comments are written on the drawn file.
                if(markdownEdit&&sourceView&&!toggle.disabled){sourceView=false;show();}
                holdPlace(body,()=>host.toggleAttribute('data-markdown-edit',markdownEdit));
                edit.setAttribute('aria-pressed',String(markdownEdit));
                inkView?.toggle(markdownEdit);
                if(markdownEdit)openMarkdown.look();
              });
              const path=data.document_path;
              inkView=root.OrreryImageRegionNote?.documentInk?.({host,view:body,path,
                grab:()=>root.OrreryInk.markdown(doc,body),feedback:t=>{notice.className='conversation-preview-notice';notice.textContent=t;},
                stage:value=>onDocumentReference({...value,pinSource,path,documentToken:path},()=>{},{append:true}),
                isCurrent:()=>token===generation&&!host.hidden&&visible&&canAddDocumentNotes(),
                onToggle:on=>{if(on){markdownEdit=true;edit.setAttribute('aria-pressed','true');host.setAttribute('data-markdown-edit','');}}
              });
              openingRequest.signal.addEventListener('abort',()=>inkView?.dispose(),{once:true});
              edit.setAttribute('aria-pressed',String(markdownEdit));
              actions.insertBefore(edit,actions.querySelector(':scope > .conversation-reveal')||closeButton);
            }
            // What changed stays yellow until the file is clicked. A drag selects and is no click.
            let pressed=null;
            body.addEventListener('pointerdown',event=>{pressed=event;},true);
            body.addEventListener('click',event=>{
              if(!pressed||Math.hypot(event.clientX-pressed.clientX,event.clientY-pressed.clientY)>=4||seen===null||!doc?.isConnected)return;
              pressed=seen=null;changes.clear(doc);
            },true);
            openMarkdown=followMarkdown({rebind,report,conversation,name:data.document_path?.split('/').at(-1),live:()=>token===generation&&host.contains(body),
              clear:()=>doc&&changes?.clear(doc),
              busy:()=>!sourceView&&quotes?.busy()===true,read:signal=>fetchPreview({signal}),
              renewed(next){
                if(next.kind!=='text'||!fits(next.text))return;
                if(next.text===data.text){data=next;return;}
                data=next;raw.textContent='';markdown.renderText(data.text,raw);
                if(!sourceView&&doc&&doc!==raw)redraw();
              }});
            if(root.OrreryPdfSpeech)readButton=attachPlayer(null,token,body,actions,closeButton,()=>root.OrreryPdfSpeech.markdownBlocks(doc));
            show();actions.insertBefore(toggle,closeButton);
            if(markdownEdit&&saved)openMarkdown.look(); // What Back shows is as it was read before.
            if(saved?.scrollTop)body.scrollTop=saved.scrollTop;
            if(heading&&doc&&doc!==raw){
              if(!documentView.jump(doc,heading,body,wiki)){notice.textContent='Heading not found';notice.classList.remove('conversation-preview-current-file');}
            }
          }else body.appendChild(raw);
        }else if(data.kind==='image'&&data.mime==='image/png'&&
            (ref.pasted&&data.blob instanceof Blob||typeof data.data==='string'&&data.data.length<12*1024*1024)){
          objectUrl=ref.pasted?URL.createObjectURL(data.blob):pngUrl(data.data);
          const image=fileLabel('img','conversation-preview-image');image.alt=ref.label;image.src=objectUrl;image.draggable=false;
          const origW=Number.isInteger(data.orig_width)&&data.orig_width>0?data.orig_width:data.width;
          const origH=Number.isInteger(data.orig_height)&&data.orig_height>0?data.orig_height:data.height;
          const scaled=origW!==data.width||origH!==data.height;
          const sizeLabel=origW+' × '+origH+(scaled?' (shown '+data.width+' × '+data.height+')':'');
          body.appendChild(image);notice.textContent+=(notice.textContent?' · ':'')+sizeLabel;
          current={ref,url:objectUrl,width:data.width,height:data.height};
          image.tabIndex=0;image.setAttribute('role','button');image.setAttribute('aria-label','Full screen');image.title='Full screen';
          image.addEventListener('click',event=>{if(!imageRegionPicker?.isActive())openLightbox('image');else event.preventDefault();});
          image.addEventListener('keydown',event=>{if(!imageRegionPicker?.isActive()&&(event.key==='Enter'||event.key===' ')){event.preventDefault();openLightbox('image');}});
          const regionApi=root.OrreryImageRegionNote;
          if(data.animated===true&&onDocumentReference){
            const frames=Number.isInteger(data.frames)?data.frames:2;
            notice.textContent+=' · Animated GIF ('+frames+' frames) · area notes unavailable';
            const disabledEdit=iconButton('conversation-preview-add-image-note','edit','Animated GIF ('+frames+' frames) — area notes are unavailable because the frame is ambiguous.',()=>{});
            disabledEdit.disabled=true;actions.insertBefore(disabledEdit,closeButton);
          }else if(data.animated!==true&&onDocumentReference&&regionApi?.mount&&(canAddDocumentNotes()||isRemoteContext())){
            whenReady(()=>{
              const draftKey=JSON.stringify([pinOwner()||'local',ref.pasted?.id||ref.path||ref.media?.target||ref.id||ref.label]);
              const docToken=regionApi.documentToken(draftKey);
              const filePath=data.document_path||ref.path||ref.media?.target||data.label||ref.label||'image.png';
              const edit=iconButton('conversation-preview-add-image-note','edit','Add notes',async()=>{
                if(ref.pasted&&!imageRegionPicker){
                  edit.disabled=true;
                  try{
                    data.image_version=await data.begin();
                    if(token!==generation||!canAddDocumentNotes())return;
                    attach();
                    if(data.proof&&regionApi.openNote(data.proof))return;
                  }catch(error){notice.textContent=error.message;return;}
                  finally{edit.disabled=false;}
                }
                imageRegionPicker?.toggle();
              });
              edit.setAttribute('aria-pressed','false');
              const attach=()=>imageRegionPicker=regionApi.mount({
                body,image,source,ref,data,draftKey,filePath,
                isCurrent:()=>token===generation&&!host.hidden&&visible&&canAddDocumentNotes(),
                onToggle:active=>{
                  edit.setAttribute('aria-pressed',String(Boolean(active)));
                  host.toggleAttribute('data-image-edit',Boolean(active));
                },
                stage:value=>onDocumentReference({...value,pinSource,path:filePath,documentToken:docToken},()=>{},
                  {append:true,pdfViewIsCurrent:()=>regionApi.openFor(draftKey)}),
              });
              if(!ref.pasted||data.image_version)attach();
              if(ref.pasted||imageRegionPicker)actions.insertBefore(edit,closeButton);
            });
          }else if(data.animated!==true&&onDocumentReference&&!canAddDocumentNotes()){
            const remote=isRemoteContext();
            const disabledEdit=iconButton('conversation-preview-add-image-note','edit',
              remote?'Area notes cannot be sent to remote agents yet.':'Area notes require an active local terminal.',()=>{});
            disabledEdit.disabled=true;actions.insertBefore(disabledEdit,closeButton);
            notice.textContent+=remote?' · Area notes unavailable for remote agents':' · Area notes unavailable (no active terminal)';
          }
          actions.insertBefore(iconButton('conversation-preview-fullscreen','fullscreen','Full screen',()=>openLightbox('button')),closeButton);
          if(lightbox)setImage(current);
        }else if(data.kind==='mesh'&&ref.id&&(meshPeer||!isRemoteContext()&&!ref.remote)&&root.OrreryMesh){
          if(typeof host.showPopover==='function')actions.insertBefore(iconButton('conversation-preview-fullscreen','fullscreen','Full screen',
            ()=>togglePdfFullscreen(null,data.label,actions,closeButton)),closeButton);
          imageRegionPicker=root.OrreryMesh.mount({...noteOptions(),meshPeer,editable:Boolean(onDocumentReference&&canAddDocumentNotes())});
          if(meshPeer)return;
        }else if((ref.note||data.media||data.media_ref)&&['pdf','video'].includes(data.kind)){
          const mediaToken=data.media||data.media_ref;
          const mediaRef=mediaToken?{media:mediaToken}:{...ref.note,wiki:ref.note.wiki!==false};
          const media=saved?.media||await source.documentMedia(mediaRef,{signal:openingRequest.signal,metadata:true});
          if(!isOpening())return;
          if(media.mime!==data.mime)throw new Error('Unsupported preview response.');
          const pdf=data.kind==='pdf',name=data.label||ref.label;
          const viewer=pdf?documentView.mediaElement('pdf',name):documentView.mediaElement('video',name);
          const page=pdf&&/^page=[1-9]\d{0,8}$/.test(heading)?'#'+heading:'';
          viewer.addEventListener('error',()=>{
            if(token===generation){
              closePdfSpeech();pdfRegionPicker?.dispose();pdfRegionPicker=null;
              imageRegionPicker?.dispose();imageRegionPicker=null;
              body.textContent='Media playback unavailable.';
            }
          });
          // A nonzero media fragment asks WebKit for a paused frame with metadata preload.
          nativePreview=viewer;viewer.src=media.url+(pdf?page:'#t=0.001');body.appendChild(viewer);
          if(!pdf&&onDocumentReference&&root.OrreryVideoRegion)whenReady(()=>{
            if(viewer.error)return;
            imageRegionPicker=root.OrreryVideoRegion.mount({...noteOptions(),viewer,mediaRef});
          });
          if(pdf)actions.insertBefore(iconButton('conversation-preview-fullscreen','fullscreen','Full screen PDF',
            ()=>togglePdfFullscreen(body.querySelector(':scope > iframe'),name,actions,closeButton)),closeButton);
          if(pdf&&media.mime==='application/pdf'){
            const fixed=recordedFixedPdf(ref,data,mediaToken,media)||linkedPdf(ref,data,media,heading);
            if(fixed&&root.OC?.missingPdfJs?.())title.title='Update telemetry to enable PDF notes with PDF.js.';
            if(fixed)whenReady(later=>{
              if(!canStagePdfRegions())return;
              const draftKey=conversation&&typeof data.location==='string'&&data.location?
                JSON.stringify([pinOwner(),data.location]):root.pinDeck?.enabled()?
                  JSON.stringify([pinOwner(),mediaToken||ref.id||fixed.path]):null;
              // Window-only pin IDs change on reload. Match the recording and the actual file.
              const reloadKey=conversation&&/^[a-f0-9]{64}$/.test(data.location)?JSON.stringify([conversation,data.location]):null;
              const set=attachPdfEdit(fixed,draftKey,token,viewer,body,actions,closeButton,pinSource,reloadKey);
              shownPdf=fixed;if(set)setFixed=value=>{shownPdf=value;set(value);};
              if(later)finishPdf();
            });
          }
        }else throw new Error('Unsupported preview response.');
        if(ref.id?!ref.input_image&&!ref.target:ref.note&&data.kind==='pdf')addReveal();
        function finishPdf(){
          if(setFixed&&pdfRegionPicker&&root.OrreryPdfSpeech)attachPlayer(()=>shownPdf,token,body,actions,closeButton);
          if(setFixed)openPdf=followPdf({reference:()=>ref,rebind,report,token,body,location:data.location,media:data.media||data.media_ref,setFixed});
        }
        finishPdf();
        addPin();
        if(full&&visible)actions.querySelector(':scope > .conversation-preview-fullscreen')?.click();
        return Boolean(record&&data.kind==='pdf'&&data.mime==='application/pdf');
      }catch(error){
        if(token!==generation||error.name==='AbortError')return;
        host.classList.remove('conversation-preview-pdf');
        if(ref.path){
          notice.textContent=error.message;
          body.replaceChildren(fileLabel('div','conversation-preview-text',ref.path));
        }else body.textContent=error.message;
        if(lightbox)lbMessage(error.message);
      }
      finally{
        if(token===generation)request=null;
      }
    }
    function render(event,article){
      if(Array.isArray(event.references)){
        const chips=create('div','conversation-files');
        for(const ref of event.references.slice(0,24)){
          if(!ref||!/^[A-Za-z0-9_-]{32}$/.test(ref.id)||typeof ref.label!=='string')continue;
          // Desktop only opens agent show_files PDFs that carry pdf_location (trial #853);
          // keep user-role attachments (including parent prompts) and phone chips unaffected.
          // Another computer answers as it does its phone, which opens these PDFs.
          if(ref.kind==='file'&&/\.pdf$/i.test(ref.label)&&!ref.pdf_location&&!ref.remote&&event.role!=='user')continue;
          if(event.input_images===true&&ref.input_image===true&&article.classList.contains('conversation-human'))continue;
          remember(ref);
          if(ref.pdf_location&&ref.pdf_location===openPdf?.location)openPdf.look(ref);
          if(openMarkdown&&ref.label.split('/').at(-1)===openMarkdown.name&&openMarkdown.rebind?.(ref)!==false)openMarkdown.look();
          const chip=button('conversation-file',ref.kind==='image'?'▧ ':'▤ ',()=>open(ref,{record:event}));
          chip.appendChild(fileLabel('span','',ref.label));
          chip.title=source.openHtml&&!source.htmlDocument&&ref.format==='html'?'Open in browser':'Preview current '+(ref.kind==='image'?'image':'file');chip.dataset.refId=ref.id;chips.appendChild(chip);
          chip.setAttribute('aria-pressed',String(selected?.id===ref.id));
          root.OrreryVaultNotes?.mark(chip,ref.file);
        }
        if(chips.childElementCount){
          const body=article.querySelector(':scope > .conversation-reference-body')||article;
          body.appendChild(chips);
        }
      }
      if(typeof event.diff==='string'&&event.diff){
        const details=create('details','conversation-diff');
        details.appendChild(create('summary','conversation-diff-summary',event.diff_status||'Recorded edit request · outcome unconfirmed'));
        const code=create('pre','conversation-diff-code');code.tabIndex=0;
        for(const line of event.diff.slice(0,49152).split('\n')){
          const kind=line.startsWith('+++')||line.startsWith('---')?'file':line.startsWith('+')?'add':line.startsWith('-')?'remove':line.startsWith('@@')?'hunk':'context';
          const text=create('span','conversation-diff-line conversation-diff-'+kind);
          if(root.OrreryConversationMarkdown)root.OrreryConversationMarkdown.renderText(line+'\n',text);else text.textContent=line+'\n';
          code.appendChild(text);
        }
        details.appendChild(code);article.appendChild(details);
      }
      return article;
    }
    return Object.freeze({render,open,close,closeAfterReply,dismiss,syncInline,setVisible,resetInline,agentState,stopReading,
      dispose(){markdownObserver.disconnect();resetInline();scroll.removeEventListener('scroll',schedule);close();},get selected(){return selected;}});
  }
  root.OrreryConversationPreview=Object.freeze({mount,reading:()=>!!reading?.active});
})(window);
