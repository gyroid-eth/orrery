/* Presentation only: source.read is replaceable for another provider/layout.
   This view renders inert text. Future file/preview navigation belongs in an
   explicit renderer/activation adapter, never arbitrary HTML or browser paths. */
(function(root){
  'use strict';
// Sent notes. Keep in sync between conversation.js and conversation_view.js.
function noteIcon(d){
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
 svg.setAttribute('aria-hidden','true');svg.setAttribute('viewBox','0 0 24 24');
 svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');
 svg.setAttribute('stroke-linejoin','round');svg.setAttribute('stroke-linecap','round');
 path.setAttribute('d',d);svg.append(path);return svg;
}
// Early mobile builds interleaved one marker per note. Accept only their exact
// pasted-image grammar. Keep raw unchanged for Original and never open paths.
function legacyPaste(source){
 const marker=/\[image: '[^'\n]+\/\.orrery-input-images\/[a-f0-9]{32}\.\w+'\]/y;
 const note=/Note 1: File: "Image (\d+)" \| Heading: "(Image area|Ink · 1)" \| Quote: "(\d{1,5}, \d{1,5}, \d{1,5}, \d{1,5}|Annotated image)"(?: \| Instruction: ("(?:[^"\\\n]|\\.)*"))?/y;
 let pos=source.indexOf("[image: '");
 if(pos<0||pos>0&&source[pos-1]!==' ')return;
 const summary=source.slice(0,pos).trim(),files=[],parts=[];
 const take=re=>{re.lastIndex=pos;const m=re.exec(source);if(m)pos=re.lastIndex+(source[re.lastIndex]===' '?1:0);return m;};
 while(take(marker))files.push('"Image '+(files.length+1)+'"');
 while(pos<source.length&&parts.length<10){
  const m=take(note);
  // A recorded caption can omit the final verified attachment trailer.
  if(!m||!files[m[1]-1]||pos<source.length&&!take(marker))return;
  const ink=m[2]==='Ink · 1';
  if(ink!==(m[3]==='Annotated image'))return;
  const [x,y,r,b]=m[3].split(', ').map(Number);
  const label=ink?'Annotated image':r-x===1&&b-y===1?'Image point':'Image comment';
  parts.push('Note '+(parts.length+1)+': File: "Image '+m[1]+'" | Quote: "'+label+'"'+(m[4]?' | Instruction: '+m[4]:''));
 }
 if(parts.length&&pos===source.length)return [...(summary?['Overall: '+JSON.stringify(summary)]:[]),'Overall attachments: '+files.join(', '),...parts].join(' | ');
}
function sentNotes(source,raw=source,expanded=null,identity=null,layout=change=>change(),onParts=null){
 if(typeof source!=='string'||source.length>65536)return null;
 const legacy=source.includes('] Note 1: File: "Image ')&&legacyPaste(source);
 if(legacy)source=legacy;
 if(!/^(?:Document notes[:\r\n]|Overall(?: attachments)?: "|(?:\r?\n)?Note 1: File: ")/.test(source))return null;
 const multiline=/^(?:Document notes\r?\n|\r?\n|Overall: "(?:[^"\\]|\\.)*"\r?\n|Note 1: File: "(?:[^"\\]|\\.)*"\r?\n)/.test(source);
 let s=source.replace(/\r\n/g,'\n').trimStart();
 if(pinsTrailer(s))s=s.slice(0,s.lastIndexOf('\n\n'));
 function pinsTrailer(text){
  const at=text.lastIndexOf('\n\n');
  return at>0&&text.slice(at+2).trim().split('\n').every(line=>/^@?\.\/\.orrery-input-images\/[a-f0-9]{32}\.png$/.test(line));
 }
 const sep=multiline?'\n':' | ';
 function take(value){
  if(!s.startsWith(value))return false;
  s=s.slice(value.length);return true;
 }
 function field(){
  const token=/^"(?:[^"\\\n]|\\.)*"/.exec(s)?.[0];
  if(!token)throw Error();
  s=s.slice(token.length);
  return JSON.parse(token);
 }
 const rows=[];
 let reply='',path='';
 const overall=[];
 try{
  const pins=!s.startsWith('Document notes');
  if(pins){
   if(take('Overall: ')){reply=field();if(s.trim()&&(!take(multiline?'\n\n':sep)||!s.trim()))return null;}
   if(take('Overall attachments: ')){
    do{overall.push(field());}while(take(', '));
    if(take(sep)&&!s.startsWith('Note '))return null;
   }
  }else{
   if(!multiline){if(!take('Document notes: ')||!field()||!take(sep))return null;}
   else if(!take('Document notes\n'))return null;
   if(!take('File: ')||!(path=field())||!take(multiline?'\n\n':sep))return null;
  }
  if(!pins||s.startsWith('Note '))do{
   if(rows.length>=256||!take('Note '+(rows.length+1)+':'))return null;
   if(pins&&(!take(' File: ')||!(path=field())))return null;
   if(!take(pins||multiline?sep:' '))return null;
   const heading=take('Heading: ')?field():null;
   if(heading!==null&&(!heading||!take(sep)))return null;
   if(!take('Quote: '))return null;
   const quote=field();
   if(!quote.trim())return null;
   take(' (shortened)');
   if(take(sep+'Around: '))field();
   const comment=take(sep+'Instruction: ')?field():'';
   const files=[];
   if(take(sep+'Attachments: ')){do{files.push(field());}while(take(', '));}
   rows.push({path,quote,comment,files,ink:sentInk({heading,quote,comment})});
  }while(s.startsWith((multiline?'\n\n':sep)+'Note ')&&take(multiline?'\n\n':sep));
  if(!pins&&take((multiline?'\n\n':sep)+'Reply: ')){
   if(!s.trim())return null;
   if(multiline)reply=field();
   else{reply=s;s='';}
  }
  const trailer=/^(?:\s*\[(?:image|file): '[^'\n]+'\])+\s*$/;
  // Antigravity can join the sends that waited behind one-line notes to the same record.
  if(!pins&&!multiline&&/^ *\n[^\n]*\S/.test(s)&&!trailer.test(s)){reply=s.slice(s.indexOf('\n')+1);s='';}
  if(s.trim()&&!trailer.test(s))return null;
  if(!pins&&!multiline){
   const at=reply.search(/ \[(?:image|file): '/);
   if(at>=0&&trailer.test(reply.slice(at)))reply=reply.slice(0,at);
  }
  if(!(pins&&rows.length)&&!reply.trim()&&!overall.length&&!rows.some(r=>r.comment.trim()||r.files.length))return null;
 }catch{return null;}
 // Include the comments in the collapsed part as well. Original still owns the wire text.
 onParts?.([...rows.map(row=>row.ink?.words??row.comment),reply]);
 const box=document.createElement('div');box.className='sent-notes';
 function add(parent,type,value,css=''){
  const el=document.createElement(type);el.textContent=value;el.style.cssText=css;parent.append(el);return el;
 }
 const base=p=>p.split(/[\\/]/).pop();
 const attachmentName=value=>base(value.replace(/ \([^()\n]+\)$/u,''));
 // Image N indexes all overall attachments. The Reader only supplies image
 // tiles, ordered as originals, then each note's attachments and crop.
 const imageFile=file=>/\.(?:png|jpe?g|webp|gif)\)$/i.test(file);
 const originals=new Map();
 overall.forEach((file,index)=>{
  if(legacy||imageFile(file))originals.set(index,originals.size);
 });
 for(const r of rows){
  if(!/^Image [1-9]\d*$/.test(r.path)||!(legacy||r.ink||r.quote.startsWith('Image area: pixels ')))continue;
  const index=Number(r.path.slice(6))-1;
  if(originals.has(index))r.original=index;
 }
 const pasted=rows.some(r=>r.original!==undefined);
 if(pasted&&reply)add(box,'div',reply,'white-space:pre-wrap;overflow-wrap:anywhere;margin-bottom:8px');
 let previous='',group=box;
 for(const [i,r] of rows.entries()){
  if(i===3){
   const key=JSON.stringify(identity);
   const more=add(box,'button','','font:inherit;color:inherit;text-decoration:underline;text-underline-offset:3px;background:none;border:0;padding:8px;cursor:pointer');
   more.type='button';
   group=add(box,'div','');group.className='sent-extra';
   function show(open){
    group.hidden=!open;
    more.textContent=open?'Show less':'+'+(rows.length-3)+' more';
    more.setAttribute('aria-expanded',String(open));
   }
   show(expanded?.has(key)??false);
   box.setExpanded=open=>{
    show(open);
    if(open)expanded?.add(key);else expanded?.delete(key);
   };
   more.onclick=e=>{
    e.stopPropagation();
    layout(()=>box.setExpanded(group.hidden),false);
   };
  }
  if(r.original===undefined&&previous!==r.path)add(group,'small',base(r.path),'opacity:.76');
  previous=r.path;
  const card=add(group,'div','','display:flex;gap:9px;margin:6px 0;padding:9px;border-radius:12px;background:color-mix(in srgb,currentColor 7%,transparent)');
  add(card,'b',i+1,'border-radius:50%;background:color-mix(in srgb,currentColor 12%,transparent);text-align:center;width:24px;height:24px;line-height:24px;flex:none');
  const crop=/^(Image area: pixels x0,y0,x1,y1=|Video frame at \d+\.\d+ s, top-left |Model XYZ \()/.test(r.quote);
  const body=add(card,'div','','min-width:0;white-space:pre-wrap;overflow-wrap:anywhere');
  if(crop||legacy){
   card.dataset.crop='';
   if(r.quote.startsWith('Video'))add(body,'small',r.quote.split(',')[0],'opacity:.75');
  }else if(/^PDF area: physical page \d+; rotated CropBox /.test(r.quote)){
   add(body,'small',r.quote.split(' PDF text wholly inside: ')[1]||'PDF · p. '+r.quote.split(' ')[4].split(';')[0],
    'opacity:.75;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden');
  }
  else add(body,'small',r.quote,'opacity:.75;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden');
  // Keep the section coordinates visible alongside its recorded image.
  if(/^(?:(?:Section plane |Slice )[XYZ] = |Orthographic view from )/.test(r.quote)&&r.quote.includes(' Frame: '))card.dataset.crop='';
  if(r.comment)add(body,'div',r.comment);
  for(const f of r.files)add(body,'small',attachmentName(f),'display:block');
  // Leave the original card intact until the image count agrees with the notes.
  const ink=r.ink||(legacy&&r.quote==='Annotated image'?{words:r.comment,ratio:'4/3'}:null);
  if(ink){
   card.dataset.crop='';
   card.showInk=()=>{
    card.style.cssText+=';display:grid;grid-template-columns:24px minmax(0,1fr);align-items:center;gap:8px';
    if(ink.time)card.insertBefore(add(card,'small',ink.time,'opacity:.75'),body);
    body.style.gridColumn='1/-1';
    let words=ink.words;
    if(r.original!==undefined){
     const pins=rows.filter(p=>p.path===r.path&&p.quote.includes('; point x,y=')&&p.comment);
     const labels=pins.map((p,i)=>'#'+(i+1)+' '+p.comment).join('\n');
     if(labels&&(words===labels||words.startsWith(labels+'\n')))words=words.slice(labels.length+1);
    }
    body.textContent=words;body.hidden=!words;
    card.showInk=null;
   };
   card.inkRatio=ink.ratio;
   if(r.original!==undefined){
    card.showInk();
    card.placeholder=add(card,'small','Annotated image','grid-column:1/-1;opacity:.75');
   }
  }
  r.crop=card.dataset.crop!==undefined;
 }
 if(!pasted&&reply)add(box,'div',reply,'margin-top:12px;padding-top:8px;border-top:1px solid color-mix(in srgb,currentColor 20%,transparent);white-space:pre-wrap;overflow-wrap:anywhere');
 overall.forEach((file,i)=>{
  if(!pasted||!originals.has(i))add(box,'small',attachmentName(file),'display:block');
 });
 const originalKey='original:'+JSON.stringify(identity);
 const details=add(box,'details','');
 const toggle=add(details,'summary','');
 toggle.title='Original';toggle.setAttribute('aria-label','Original');
 toggle.append(noteIcon('M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6M8 12h8M8 16h6'), 'Original',noteIcon('M5 9l7 7 7-7'));
 details.open=expanded?.has(originalKey)??false;
 details.onclick=e=>e.stopPropagation();
 details.ontoggle=()=>{
  if(!details.isConnected)return;
  if(details.open)expanded?.add(originalKey);else expanded?.delete(originalKey);
 };
 const bar=add(details,'span','Sent text');
 const copy=add(bar,'button','');copy.type='button';copy.title='Copy original message';
 copy.append(noteIcon('M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM15 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v9a1 1 0 0 0 1 1h1'));
 const label=add(copy,'span','Copy');
 copy.onclick=async()=>{try{await navigator.clipboard.writeText(raw);label.textContent='Copied';}catch{label.textContent='Select text below';}};
 add(details,'div',raw,'white-space:pre-wrap;overflow-wrap:anywhere;user-select:text');
 box.placeCrops=tiles=>{
  if(pasted){
   let slot=originals.size;
   const crops=[];
   for(const r of rows){
    slot+=r.files.filter(imageFile).length;
    if(r.crop)crops.push(tiles[slot++]);
   }
   if(slot!==tiles.length){
    if(legacy&&tiles.length===1&&rows.at(-1).quote==='Image point')tiles[0].style.display='none';
    return;
   }
   for(const [index,i] of originals)if(rows.some(r=>r.original===index))details.append(tiles[i]);
   placeCrops(box,crops);
   if(legacy)crops.forEach((tile,i)=>{
    if(rows[i].quote==='Image point')tile.style.display='none';
   });
  }else if(!overall.length&&!rows.some(r=>r.files.length))placeCrops(box,tiles);
 };
 return box;
}
// Match the complete generated line AND the annotated page or full-frame receipt.
// The receipt is never used to fetch an image.
function sentInk({heading,quote,comment}){
 const intro='Read the handwritten marks and numbered comments. List the edits by number before revising. Highlights may be for emphasis only. Ask about unclear marks.';
 if(!heading||comment!==intro&&!comment.startsWith(intro+'\n'))return;
 const page=heading.startsWith('Ink · '),sep=page?' · ':' Frame: ',at=quote.lastIndexOf(sep);
 if(at<0||!page&&!quote.endsWith('.'))return;
 const receipt=quote.slice(at+sep.length,page?undefined:-1);
 if(!/^(?:@?(?:\.|\/[^\n]*)\/\.orrery-input-images\/)?[a-f0-9]{32}\.png$/.test(receipt))return;
 const text=quote.slice(0,at),words=comment.slice(intro.length+1);
 if(page){
  if(/^Ink · \d+$/.test(heading)&&text==='Annotated page '+heading.slice(6)||
     heading==='Ink · HTML'&&/^HTML(?: slide \d+)? · step \d+ · \d+×\d+ · scroll -?\d+,-?\d+$/.test(text)||
     heading==='Ink · Markdown'&&/^Markdown · .+ · width \d+ · scroll \d+$/s.test(text))return {words,ratio:'4/3'};
 }else{
  const frame=/^Video frame at (\d+\.\d+) s, top-left x0,y0,x1,y1=0,0,(\d+),(\d+) px of \2x\3\.(?: Video range .+)?$/.exec(text);
  if(frame&&heading.startsWith('Video · ')){
   const t=Math.floor(Number(frame[1]));
   return {words,time:Math.floor(t/60)+':'+String(t%60).padStart(2,'0'),ratio:frame[2]+'/'+frame[3]};
  }
  if(/^(?:Slice [XYZ] = .+ · )?3D view(?: · [+-][XYZ])?$/.test(heading)&&
     /^(?:Slice [XYZ] = .+ )?(?:Orthographic|Solid) view from \(/.test(text))return {words,ratio:'4/3'};
 }
}
// Carry already decoded local previews across the receipt transition.
// No transcript path is ever used as a URL.
function carryCrops(pending,record){
 const original=record?.querySelector('.sent-notes details');
 if(original&&pending?.querySelector('.sent-notes details[open]'))original.open=true;
 if(pending?.querySelector('.sent-notes button[aria-expanded="true"]'))record?.querySelector('.sent-notes')?.setExpanded?.(true);
 const images=pending?.querySelectorAll('.sent-crop img');
 if(!images?.length)return;
 const cards=record?.querySelectorAll('.sent-notes [data-crop]');
 if(cards?.length!==images.length)return;
 cards.forEach((card,i)=>{
  if(!images[i].naturalWidth)return;
  const tile=card.querySelector('.sent-crop');
  if(tile)holdCrop(tile,images[i]);
  else{
   card.showInk?.();
   card.insertBefore(images[i].parentElement,card.lastChild);
   card.placeholder?.remove();
  }
 });
}
function holdCrop(tile,old){
 const image=tile.querySelector('img');
 if(!image||image.naturalWidth)return;
 old.style.cssText+=';position:absolute;inset:0';
 tile.style.position='relative';tile.append(old);
 image.addEventListener('load',()=>old.remove(),{once:true});
}
function placeCrops(box,tiles){
 const cards=box?.querySelectorAll('[data-crop]');
 if(!cards?.length||cards.length!==tiles.length)return;
 cards.forEach((card,i)=>{
  const tile=tiles[i];
  card.placeholder?.remove();
  const previous=card.querySelector('.sent-crop');
  previous?.remove();
  tile.classList.add('sent-crop');
  tile.style.cssText='display:block;flex:none;width:54px;height:54px;padding:0;overflow:hidden;border-radius:8px';
  if(card.inkRatio){
   card.showInk?.();
   tile.style.cssText+=';grid-column:1/-1;width:100%;height:auto;aspect-ratio:'+card.inkRatio+';max-height:230px';
  }
  const img=tile.querySelector('img');
  if(img)img.style.cssText='width:100%;height:100%;object-fit:contain';
  if(previous?.querySelector('img')?.naturalWidth)holdCrop(tile,previous.querySelector('img'));
  card.insertBefore(tile,card.lastChild);
 });
}
// End sent notes.
  const KEY='oc-term-conversation-enabled';
  const RELOAD_POSITION_KEY='oc-reader-reload-position.v1:';
  const AGY_PROGRAMS=new Set(['agy','antigravity','antigravity-cli','antigravity-agent']);
  const READER_PROGRAMS=new Set(['codex','codex-cli','claude','claude-code','dsh','hermes',...AGY_PROGRAMS]);
  const READER_UNAVAILABLE=new Set(['provider_unavailable','claude_next_phase','dashboard_upgrade_required',
    'dsh_decoder_unavailable','history_format_unsupported']);
  const MAX_EVENTS=800,MAX_BYTES=2*1024*1024;
  // One Load earlier gathers about OLDER_EVENTS events with up to OLDER_READS
  // pages of OLDER_LIMIT (the server's cap). Tool calls and results are one
  // event each, and a page also stops at the server's scan window, so one
  // 80-event page went back only a few exchanges. MAX_EVENTS keeps two such
  // loads beside the first page before older rows are released.
  const OLDER_LIMIT=200,OLDER_EVENTS=300,OLDER_READS=4;
  // Failures about the record's binding: never keep content read with it.
  const BINDING_ERRORS=['history_changed','history_unconfirmed','history_stale','agent_unavailable','claude_next_phase','provider_unavailable',
    'dashboard_upgrade_required','dsh_decoder_unavailable','history_format_unsupported','history_unreadable','history_pending'];
  // A held poll keeps one browser connection busy; HTTP/1.1 allows about six
  // per host, which the rest of the cockpit also needs. Four, the same as the
  // server's cap, lets every pane of a 4-way split hold (measured with the
  // roster and graph polls, 2026-11-05: History waited <=4 ms for a
  // connection). Panes beyond it, or beyond the server's cap shared by every
  // tab, keep the plain interval.
  const WAIT_SECONDS=25,MAX_WAITING=4,waiting=new Set();
  // After a server-slot answer with new rows, the next read starts after this
  // gap: a record that changes all the time costs a few reads a second at most.
  const CONTENT_GAP_MS=250;
  // A held poll is background work. While any user operation is in flight in
  // this tab or another cockpit tab (BroadcastChannel), no poll is held: its
  // start ends every held poll, so the operation gets a browser connection,
  // and when the last one ends every reader plans again (plan() below).
  // What counts as a user operation is decided in one place, userRequest().
  // The longest an operation counts, ours or another tab's: the backend allows
  // a spawn 90 s (other actions 60 s). Past it an operation that never settled
  // (a closed tab, a frame navigated mid-request) stops holding History back.
  const OP_MAX_MS=90000;
  const ops={own:new Map(),foreign:new Map(),planners:new Set(),seq:0,tab:Math.random().toString(36).slice(2)};
  function yieldLocal(){for(const holder of waiting)holder.yield?.();}
  let holdChannel=null;
  function post(message){try{holdChannel?.postMessage(message);}catch(_){}}
  function opsActive(){
    const now=Date.now();
    for(const [id,at] of ops.foreign)if(now-at>OP_MAX_MS)ops.foreign.delete(id);
    for(const [id,at] of ops.own)if(now-at>OP_MAX_MS){ops.own.delete(id);post({type:'end',id});}
    return ops.own.size>0||ops.foreign.size>0;
  }
  function replanAll(){if(!opsActive())for(const plan of ops.planners)plan();}
  function beginOp(){
    const id=ops.tab+':'+(++ops.seq);ops.own.set(id,Date.now());yieldLocal();post({type:'begin',id});
    setTimeout(()=>endOp(id),OP_MAX_MS+50);  // one that never settles expires
    return id;
  }
  function endOp(id){if(id&&ops.own.delete(id)){post({type:'end',id});replanAll();}}
  try{
    holdChannel=new root.BroadcastChannel('orrery-history-holds');
    holdChannel.onmessage=({data})=>{
      if(data?.type==='begin'&&typeof data.id==='string'){
        ops.foreign.set(data.id,Date.now());yieldLocal();
        setTimeout(replanAll,OP_MAX_MS+50);  // a closed tab's operation expires
      }else if(data?.type==='end'&&typeof data.id==='string'){ops.foreign.delete(data.id);replanAll();}
      else if(data?.type==='who'){for(const id of ops.own.keys())post({type:'begin',id});}
    };
    // A tab opened later asks once for the operations already in flight.
    post({type:'who'});
  }catch(_){holdChannel=null;}
  // A closing tab ends its operations for the other tabs.
  root.addEventListener?.('pagehide',()=>{for(const id of ops.own.keys())post({type:'end',id});});
  // The user operations (README: Reader, "user operations"), by name. Same
  // origin only. Not History's own polls, not the terminal hover's path
  // probe, and not the dashboard frame's automatic error report (/api/jserr):
  // nobody asked for those. From the NETWORK frame: the dashboard's actions.
  const USER_POSTS=new Set(['/telemetry/open-url','/telemetry/reveal-path','/telemetry/open-ghostty',
    '/telemetry/spawn','/api/exit','/telemetry/session-action','/telemetry/conversation/reveal','/telemetry/conversation/path-image','/telemetry/conversation/image-region','/telemetry/conversation/markdown-note',
    '/telemetry/conversation/mail-path','/telemetry/clipboard/attachments']);
  const FRAME_POSTS=new Set(['/api/jump','/api/kill','/api/exit','/api/annotate','/api/spawn','/api/reactivate']);
  const USER_GETS=new Set(['/telemetry/clipboard/files','/telemetry/conversation/preview','/telemetry/conversation/markdown-media']);
  function userRequest(input,init,{frame=false,origin=root.location?.origin}={}){
    try{
      const url=new URL(typeof input==='string'?input:input.url,root.location.href);
      const method=String(init?.method||(typeof input==='string'?'GET':input.method)||'GET').toUpperCase();
      if(url.origin!==origin)return false;
      // Markdown images load in the background. Opening one still yields held polls.
      if(init?.backgroundPreview===true&&['/telemetry/conversation/path-image','/telemetry/conversation/markdown-media',
         '/telemetry/conversation/markdown-note'].includes(url.pathname))return false;
      if(method==='GET')return USER_GETS.has(url.pathname);
      return (frame?FRAME_POSTS:USER_POSTS).has(url.pathname);
    }catch(_){return false;}
  }
  // fetch for a page (the cockpit, the NETWORK frame): a user operation is
  // counted from its start until it settles, failed or aborted alike.
  // `endAll()` ends this wrapper's operations at once: a frame whose document
  // navigates away mid-request never settles its fetch.
  function trackFetch(nativeFetch,options={}){
    const mine=new Set();
    const end=id=>{mine.delete(id);endOp(id);};
    const tracked=(input,init)=>{
      if(!userRequest(input,init,options))return nativeFetch(input,init);
      const id=beginOp();mine.add(id);
      try{return Promise.resolve(nativeFetch(input,init)).finally(()=>end(id));}
      catch(error){end(id);throw error;}
    };
    tracked.endAll=()=>{for(const id of [...mine])end(id);};
    return tracked;
  }
  function yieldHolds(){const id=beginOp();queueMicrotask(()=>endOp(id));}
  const readerIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 11h8M8 15h6"/></svg>';
  const expandIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6m0-6-6 6M10 20H4v-6m0 6 6-6"/></svg>';
  const latestIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v14m-6-6 6 6 6-6M5 21h14"/></svg>';
  const warningIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2 21h20L12 3Z"/><path d="M12 9v5m0 3v.1"/></svg>';
  const retryIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6"/></svg>';
  const referenceIcon='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7.5 18 16.5 7.5m-9 0h9v9"/></svg>';
  const stickerIcon='<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 2.5h11v7.5L10 13.5H2.5z"/><path d="M9.5 13.5V9.5h4"/></svg>';
  const referenceClock=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Tokyo',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const missingReference='The quoted message is not in the loaded part of this conversation.';
  let closeActiveNotice=null;
  function mount({getContext,searchAll=null,findHere=()=>'',recordName=hit=>hit.record,openAgent=null,leaveRecord=null,referenceSourceName=name=>name,source=new root.OrreryConversationSource.Source(),pollMs=4000,renderEvent=null,host=null,control=null,expandControl=null,panelId='conversationPanel',bindToggle=true,onActivate=()=>{},onState=()=>{},onCoverageChange=null,onTerminalReveal=null,focusControl=null,jumpToEvent=null,openExternalUrl=null,renderPeerAvatar=null,renderAvatar=null,configureAgentButton=null,onReference=null,canAddDocumentNotes=()=>false,canStagePdfRegions=()=>false,afterSending=()=>'latest'}){
    let screen=host||document.querySelector('.screen');
    const toggle=control||document.getElementById('conversationToggle');
    const listeners=[];
    function listen(target,type,handler,options){if(!target)return;target.addEventListener(type,handler,options);listeners.push(()=>target.removeEventListener(type,handler,options));}
    const setting=document.getElementById('conversationEnabled');
    const panel=document.createElement('section');
    panel.className='conversation-panel';panel.id=panelId;panel.hidden=true;
    panel.setAttribute('aria-label','Reader');
    panel.innerHTML='<div class="conversation-process" hidden><span class="conversation-process-dot" aria-hidden="true"></span><span class="conversation-process-label" role="status" aria-live="polite">Compacting context…</span><span class="conversation-process-time"></span></div><div class="conversation-body"><div class="conversation-thread">'+
      '<div class="conversation-scroll" tabindex="0" aria-label="Conversation messages">'+
      '<button class="oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text conversation-action conversation-older" type="button" aria-label="Load earlier" hidden>'+(root.OrreryIcons?.markup('chevron-up')||'')+'<span>Load earlier</span></button>'+
      '<div class="conversation-events"></div><div class="conversation-pending" role="status" aria-live="polite"></div>'+
      '<div class="conversation-activity" hidden><span class="conversation-activity-mark" aria-hidden="true"></span><span class="conversation-activity-copy"><span class="conversation-activity-label" role="status" aria-live="polite"><span class="working-text"></span><span class="working-light" aria-hidden="true"><span class="working-band"><span></span></span></span></span></span><span class="conversation-activity-time" aria-hidden="true"></span></div><div class="conversation-empty"></div></div>'+
      '<div class="conversation-bottom" hidden><button class="oc-btn oc-btn--standard oc-btn--m conversation-latest" type="button" title="Latest" aria-label="Latest">'+(root.OrreryIcons?.markup('latest')||latestIcon)+'</button></div></div>'+
      '<aside class="conversation-preview" aria-label="Selected file preview" hidden></aside></div><div class="file-notes"></div>';
    screen.appendChild(panel);
    const notices=document.createElement('span');notices.className='conversation-notices';notices.hidden=true;
    notices.innerHTML='<span class="conversation-toolbar" hidden><span class="conversation-status" role="status"></span>'+
      '<span class="conversation-status-label" aria-hidden="true"></span><span class="conversation-warning" aria-hidden="true">'+warningIcon+'</span>'+
      '<button class="oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text conversation-action conversation-retry" type="button" title="Retry" aria-label="Retry" hidden><span>Retry</span>'+(root.OrreryIcons?.markup('reboot')||retryIcon)+'</button>'+
      '<button class="oc-btn oc-btn--quiet oc-btn--s conversation-notice-toggle" type="button" aria-haspopup="dialog" aria-expanded="false">'+(root.OrreryIcons?.markup('warning')||warningIcon)+'</button></span>'+
      '<button class="oc-btn oc-btn--quiet oc-btn--s conversation-mode" type="button" hidden>'+(root.OrreryIcons?.markup('more')||'i')+'</button>';
    const noticeMenu=document.createElement('div');noticeMenu.className='conversation-notice-menu';noticeMenu.id=panelId+'-status';noticeMenu.hidden=true;
    noticeMenu.setAttribute('role','dialog');noticeMenu.setAttribute('aria-label','Reader status');noticeMenu.tabIndex=-1;
    noticeMenu.innerHTML='<div class="conversation-notice-copy"></div><button class="oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text conversation-menu-retry" type="button">Retry</button>';
    document.body.appendChild(noticeMenu);
    let noticeControl=toggle,noticeTimer=0,noticeTemporary=false,menuAnchor=null;
    let noticeState={text:'',label:''},noticeOverlay=null;
    let startup=false,unconfirmed='';
    function paintUnconfirmed(){
      retry.hidden=startup;
      empty.hidden=startup;
      empty.textContent=startup?'':unconfirmed;
      message(empty.textContent,startup?'':'Read failed');
    }
    function setStartup(active){
      if(startup===active)return;
      startup=active;
      if(unconfirmed)paintUnconfirmed();
    }
    const expandButton=expandControl||document.createElement('button');
    expandButton.type='button';expandButton.className='oc-btn oc-btn--standard oc-btn--m conversation-expand';expandButton.hidden=true;
    expandButton.innerHTML=root.OrreryIcons?.markup('expand')||expandIcon;expandButton.setAttribute('aria-controls',panelId);
    if(!expandControl)toggle.after(expandButton);
    const el=selector=>panel.querySelector(selector);
    const scroll=el('.conversation-scroll'),eventsEl=el('.conversation-events');
    // Before the Reader's own observers: a row is drawn again before the reading position is restored.
    const releaseFarRows=(root.OrrerySkipFarRows?.(scroll,eventsEl)||(()=>{}));
    let replyScrollTarget=null;
    const motion=root.OrreryConversationMotion?.mount({
      visible:()=>opened&&presented&&!document.hidden,
      animateReply:()=>!screen.classList.contains('split-cell')||screen.classList.contains('focused'),
      follow:({settled=false}={})=>{
        if(!opened||!presented||motion?.followingReply())return;
        replyScrollTarget=null;
        // The live text grows in height over several frames: held room must
        // give way to it frame by frame, and keep the height it reaches.
        reserveTail();
        scroll.scrollTop=scroll.scrollHeight;
        if(settled){position();remember(true);}
      },
      followReply:(_word,previousHeight)=>{
        if(Number.isFinite(previousHeight)){
          if(scroll.scrollHeight-previousHeight>scroll.clientHeight-40){
            replyScrollTarget=Math.max(0,previousHeight-40);
            scroll.scrollTop=replyScrollTarget;
            return;
          }
          replyScrollTarget=null;
        }
        if(replyScrollTarget!==null){
          scroll.scrollTop=replyScrollTarget;
        }else{
          scroll.scrollTop=scroll.scrollHeight;
        }
      },
    });
    function reference(event,text,kind,beforeFocus,extra={}){
      const key=contextKey,signature=JSON.stringify(event),owner=agent;
      const value={agent:owner,eventId:event.id,role:event.role||'assistant',ts:event.ts||'',text,kind,...extra,
        sourceName:kind==='text'?referenceSourceName(owner):owner,
        isCurrent:()=>fingerprint(getContext()||{})===key&&(!events.has(event.id)||JSON.stringify(events.get(event.id))===signature)};
      return onReference?.(value,()=>{
        onActivate();beforeFocus();
      })===true;
    }
    const fileKey=()=>documentOwner?.key||contextKey;
    const quotes=root.OrreryQuoteBox.mount({panel,scroll,key:()=>contextKey,fileKey,
      ready:()=>!record&&Boolean(onReference)&&opened&&presented&&!document.hidden&&fingerprint(getContext()||{})===contextKey,
      message:id=>events.get(id),row:id=>referenceRow(id),quote:(event,text,extra)=>reference(event,text,'text',()=>{},extra),
      reveal(move){userScroll();userScrolling=false;move();position();remember(true);}});
    listeners.push(quotes.dispose);
    // Each row only holds a plain button. One set of listeners serves every row, and
    // the button gets the code Copy's face when its row is first pointed at or focused.
    const messageCopies=new WeakMap();
    const copyHolder=':is(.conversation-reply-copy,.conversation-message-copy)';
    const rowCopy=event=>event.target.closest(copyHolder);
    function dressRowCopy(event){
      const holder=event.target.closest('.conversation-event')?.querySelector(':scope>'+copyHolder);
      const button=holder?.querySelector('button:not(.conversation-code-copy,.read-reply)');if(!button)return;
      const focused=document.activeElement===button;
      button.classList.add('conversation-code-copy');motion?.enhanceCopies(holder);
      // The face wraps the button, and moving a focused button drops its focus.
      if(focused)button.focus({preventScroll:true});
    }
    listen(eventsEl,'pointerover',dressRowCopy,{passive:true});listen(eventsEl,'focusin',dressRowCopy);
    listen(eventsEl,'click',event=>{
      const holder=rowCopy(event),button=holder&&event.target.closest('button');if(!button)return;
      event.stopPropagation();clearTimeout(jumpTimer);
      const row=button.closest('.conversation-event'),record=events.get(row.dataset.eventId);
      if(!record)return;
      if(holder.classList.contains('conversation-reply-copy')){
        if(button.classList.contains('read-reply')){
          if(record.truncated||!scroll.readSelection){root.showToast?.('Full reply or reading unavailable.',true);return;}
          scroll.readSelection(button,record.text);
          return;
        }
        if(record.role==='assistant')root.OrreryConversationMarkdown.copyWith(button,record.text);
        return;
      }
      const mine=messageCopies.get(button);
      if(!mine||record.role!=='user'||record.truncated!==false||
         mine.sent!==record.text||mine.shown!==record.input_display_text)return;
      const masked=row.hasAttribute('data-demo-copy-masked')&&root.OrreryDemo?.on;
      root.OrreryConversationMarkdown.copyWith(button,masked?root.OrreryDemo.mask(mine.words):mine.words);
    });
    // A mouse press leaves focus where it was: kept here, it would hold the button on screen.
    listen(eventsEl,'mousedown',event=>{if(rowCopy(event))event.preventDefault();});
    listen(eventsEl,'keydown',event=>{if(rowCopy(event)&&event.key!=='Escape')event.stopPropagation();});
    let linkPress=null;
    listen(panel,'pointerdown',event=>{
      const link=event.target.closest('a'),selection=root.getSelection();
      const selected=!selection?.isCollapsed;
      const range=link&&selected&&selection?.rangeCount===1?selection.getRangeAt(0).cloneRange():null;
      linkPress={x:event.clientX,y:event.clientY,link,selected,range};
      // A slight move over selected link text can start a WebKit drag and consume the click.
      if(event.button===0&&!event.shiftKey&&range&&link.contains(range.startContainer)&&link.contains(range.endContainer)&&
        [...range.getClientRects()].some(rect=>event.clientX>=rect.left&&event.clientX<=rect.right&&
          event.clientY>=rect.top&&event.clientY<=rect.bottom))event.preventDefault();
    });
    function activateLink(event){
      if(event.type==='auxclick'&&event.button!==1)return;
      const link=event.target.closest('a');if(!link||!panel.contains(link))return;
      clearTimeout(jumpTimer);event.stopPropagation();
      const selection=root.getSelection(),selected=!selection?.isCollapsed;
      const pointer=event.detail>0,dragged=pointer&&linkPress&&Math.hypot(event.clientX-linkPress.x,event.clientY-linkPress.y)>5;
      const current=selected&&selection?.rangeCount===1?selection.getRangeAt(0):null;
      const previous=linkPress?.range;
      // WebKit may keep the old selection on a stationary click over a link.
      const retained=event.detail===1&&linkPress?.link===link&&!event.shiftKey&&previous&&
        (!selected||current&&current.compareBoundaryPoints(Range.START_TO_START,previous)===0&&
          current.compareBoundaryPoints(Range.END_TO_END,previous)===0);
      if(event.detail>1||dragged||(!retained&&(selected||pointer&&linkPress?.selected))){
        event.preventDefault();return;
      }
      // Mail links retain the browser's native handling. HTTP links use the
      // same opener as the terminal, including modified clicks in the app.
      if(link.dataset.localPath){
        event.preventDefault();const path=link.dataset.localPath;
        const article=link.closest('.conversation-event');
        const origin=eventsEl.contains(article)?events.get(article.dataset.eventId):null;
        if(preview&&(origin||/\.(png|jpe?g|gif|webp|html)$/i.test(path)))preview.open({path,label:path.split('/').pop(),origin,agent:origin&&agent});
        else source.revealPath(path).catch(error=>message(error.message));
        return;
      }
      if(!/^https?:$/i.test(link.protocol))return;
      event.preventDefault();
      if(openExternalUrl)openExternalUrl(link.href);
      else root.open(link.href,'_blank','noopener,noreferrer');
    }
    listen(panel,'click',activateLink);listen(panel,'auxclick',activateLink);
    const toolbar=notices.querySelector('.conversation-toolbar'),status=notices.querySelector('.conversation-status'),statusLabel=notices.querySelector('.conversation-status-label'),modeInfo=notices.querySelector('.conversation-mode'),empty=el('.conversation-empty');
    const earlier=el('.conversation-older'),retry=notices.querySelector('.conversation-retry'),latest=el('.conversation-latest');
    const noticeToggle=notices.querySelector('.conversation-notice-toggle'),menuCopy=noticeMenu.querySelector('.conversation-notice-copy'),menuRetry=noticeMenu.querySelector('.conversation-menu-retry');
    for(const button of [noticeToggle,modeInfo]){button.setAttribute('aria-controls',noticeMenu.id);button.setAttribute('aria-expanded','false');button.setAttribute('aria-haspopup','dialog');}
    let fullWidth=false,tableMutating=false,tableFrame=0;
    const tablePositions=new Map();
    let toolGroups=[],toolSerial=0,shellRows=new Map();
    const stepRowContent=new WeakMap();
    const toolGroupFor=new Map();
    let submissions=[],submissionTimer=0,flashTimer=0,readSequence=0,coalescingRecord=null;
    const sending=new Map();
    const observedIds=new Set(),matchedSubmissions=new Set(),pendingEl=el('.conversation-pending');
    const normalizePrompt=text=>(root.OrreryConversationMarkdown?.submissionText(text)??text).replace(/\s+/gu,' ').trim();
    const COALESCING_MS=5000;
    function splitImageMarkers(event,text=event.text){
      let body=text;
      const prefix=[],count=event.input_image_count;
      if(event.truncated||!Number.isInteger(count)||count<1||count>64)return {body,prefix,suffix:''};
      if(event.input_image_marker==='prefix'){
        for(let slot=1;slot<=count;slot++){
          const marker=/^\s*\[Image #\d+\]\s*/u.exec(body)?.[0];
          if(!marker)break;
          prefix.push(marker);body=body.slice(marker.length);
        }
      }
      const suffix=event.input_image_marker==='suffix'?/\n\[image attachment\]$/u.exec(body)?.[0]:
        event.input_image_marker==='single'&&/^\[(?:image )?attachment\]$/u.test(body)?body:'';
      return {body:suffix?body.slice(0,-suffix.length):body,prefix,suffix:suffix||''};
    }
    function imagePromptText(event){
      if(event.input_image_marker)return normalizePrompt(splitImageMarkers(event).body);
      let text=event.text;
      // Older conversation responses carried provenance without marker slots.
      const images=providerLabel==='Claude'&&Number.isInteger(event.input_image_count)&&event.input_image_count>0&&event.input_image_count<=64
        ?event.input_image_count:event.input_images===true?(event.references||[]).filter(ref=>ref.input_image===true).length:0;
      if(images&&['dsh','Claude'].includes(providerLabel)){
        for(let i=0;i<images;i++){
          const prefix=/^\s*\[Image #\d+\]\s*/u.exec(text);
          if(!prefix)break;
          text=text.slice(prefix[0].length);
        }
      }else if(images&&providerLabel==='Codex'){
        // conversation_history appends exactly one attachment label after the
        // recorded text; retain any identical label the person actually typed.
        text=text.replace(/\n\[image attachment\]$/u,'');
      }
      return normalizePrompt(text);
    }
    function keepReaderFocus(container){
      // A detached control leaves BODY focused, which terminal fitting may
      // interpret as permission to focus xterm and send the next reading key.
      if(opened&&presented&&container?.contains(document.activeElement))scroll.focus({preventScroll:true});
    }
    const activityEl=el('.conversation-activity'),activityLabel=el('.conversation-activity-label .working-text'),activityTime=el('.conversation-activity-time');
    const activityLight=el('.conversation-activity-label .working-band>span');
    // The word often moves between a step heading and the row below. Every light runs on the page's
    // clock, so it goes on from where it was instead of starting over at the W.
    panel.addEventListener('animationstart',event=>{
      if(event.animationName==='conversation-working-light'||event.animationName==='conversation-working-word'){
        for(const light of event.target.getAnimations())if(light.playState==='running')light.startTime=0;
      }
    });
    const workingByline=document.createElement('div'),workingSpeaker=document.createElement('span');
    workingByline.className='conversation-byline conversation-working-byline';workingByline.hidden=true;
    workingSpeaker.className='conversation-working-speaker';workingByline.append(workingSpeaker);activityEl.prepend(workingByline);
    const process=el('.conversation-process'),processTime=el('.conversation-process-time');
    // Below the last record, the live text, a working step card and the activity
    // row replace one another. Keep their room while the agent runs, so a reader
    // at the bottom does not bounce; new records fill that room first.
    const tailRoom=document.createElement('div');
    tailRoom.className='conversation-tail-room';tailRoom.hidden=true;tailRoom.setAttribute('aria-hidden','true');
    activityEl.after(tailRoom);
    let heldTail=null,tailIdleTimer=0,tailCollapse=null,tailReleased=false;
    function stopTailRelease(){
      if(tailIdleTimer){clearTimeout(tailIdleTimer);tailIdleTimer=0;}
      if(tailCollapse){tailCollapse.onfinish=null;tailCollapse.cancel();tailCollapse=null;}
      tailReleased=false;
    }
    function scheduleTailRelease(current){
      if(!opened||!presented||current.act_state==='work'||tailIdleTimer||tailReleased||tailRoom.hidden)return;
      // An idle roster observation can precede the recorded reply or the next
      // terminal sample. Give either update time to use the held room.
      tailIdleTimer=setTimeout(()=>{
        tailIdleTimer=0;
        if(!opened||!presented||tailRoom.hidden||getContext()?.act_state==='work')return;
        heldTail=null;tailReleased=true;
        const finish=()=>{
          tailRoom.hidden=true;
          tailCollapse?.cancel();tailCollapse=null;
          position();
        };
        if(document.hidden||root.matchMedia('(prefers-reduced-motion: reduce)').matches){finish();return;}
        const {height,marginTop}=tailRoom.style;
        // Only the space after the last row shrinks. The scroll range clamps
        // each frame at the end and leaves a reader higher up in place.
        tailCollapse=tailRoom.animate([{height,marginTop},{height:'0px',marginTop:'0px'}],
          {duration:250,easing:'ease-in-out',fill:'forwards'});
        tailCollapse.onfinish=finish;
      },2500);
    }
    function reserveTail(current=getContext()||{}){
      if(!(opened&&presented))return;
      if(current.act_state==='work'||current.running!==true||paused)stopTailRelease();
      if(tailReleased)return;
      // Measuring takes the room away. Keep the scroll range meanwhile: cut
      // short, it moves a reader near the end, and putting them back undoes
      // what they have scrolled since.
      const spare=tailRoom.hidden?0:tailRoom.offsetHeight+8;
      if(spare)scroll.style.paddingBottom=parseFloat(getComputedStyle(scroll).paddingBottom)+spare+'px';
      measureTail(current,spare);
      if(spare)scroll.style.paddingBottom='';
    }
    function measureTail(current,spare){
      tailRoom.hidden=true;
      const row=current.running===true&&!paused?rawRows().findLast(child=>!child.hidden):null;
      if(!row||scroll.scrollHeight-spare<=scroll.clientHeight){heldTail=null;return;}
      // The bottom padding grows while the Latest button shows; it is not content.
      const below=from=>scroll.scrollHeight-parseFloat(getComputedStyle(scroll).paddingBottom)-
        scroll.scrollTop+scroll.getBoundingClientRect().top-from.getBoundingClientRect().top;
      // With neither shown, hold the place of the activity row (8px + 32px).
      const base=activityEl.hidden&&!liveRow?32:0;
      tailRoom.style.marginTop=base?'8px':'0';tailRoom.style.height=base+'px';tailRoom.hidden=!base;
      if(heldTail?.row.isConnected&&heldTail.row.getClientRects().length){
        const short=heldTail.height-below(heldTail.row);
        if(short>.5){
          // At the end of a turn the full difference must survive until
          // the collapse, including when a long step card folds to Idle.
          const room=current.act_state==='work'?Math.min(short,scroll.clientHeight/2):short;
          tailRoom.style.height=base+room+'px';tailRoom.hidden=false;
        }
      }
      heldTail={row,height:below(row)};
      if(tailRoom.hidden)stopTailRelease();else scheduleTailRelease(current);
    }
    function paintTail(current){
      if(current.act_state==='work'&&(tailIdleTimer||tailReleased))reserveTail(current);
      // Drop a finished live row first: painted beside the next activity row it
      // would count as room to keep.
      if(liveRow&&!current.reader_live_text)paintLiveText(current);
      paintActivity(current);paintLiveText(current);
      scheduleTailRelease(current);
      pinFollowingTail();
    }
    let waitingForModel=false;
    const loadWatch=root.OrreryModelLoad?.watch({
      read:async()=>{const r=await fetch('/telemetry/model-load?name='+encodeURIComponent(agent),{cache:'no-store'});return r.ok?r.json():{supported:false};},
      active:()=>waitingForModel&&opened&&presented&&!document.hidden,paint:()=>paintActivity(),
    })||{load:null,kick(){},stop(){}};
    function paintActivity(current=getContext()||{},maintainPosition=true){
      if(opened&&events.size&&stepView?.needsSync(current)){
        // Regroup and repaint as one change: the state between them is never shown.
        if(maintainPosition){changeTail(()=>{regroupTools();paintActivity(current,false);});return;}
        regroupTools();
      }
      const atBottom=maintainPosition&&nearBottom(true);
      const stepActivity=stepView?.activity(current,opened&&presented&&!document.hidden);
      const compacting=opened&&presented&&current.running===true&&current.reader_phase==='compacting';
      if(process.hidden===compacting)process.hidden=!compacting;
      const phaseTime=compacting&&typeof current.reader_phase_elapsed==='string'?current.reader_phase_elapsed:'';
      if(processTime.textContent!==phaseTime)processTime.textContent=phaseTime;
      const active=opened&&presented&&current.running===true&&!current.switching;
      const shown=current.act_disp??current.act_state;
      const state=active&&['work','wait','ask','question','stalled'].includes(shown)?
        (shown==='ask'?'question':shown):'';
      let label=state==='work'?'Working':state==='wait'?'Idle':state==='stalled'?'Stalled':state?'Waiting for you':'';
      let elapsed=state==='work'&&typeof current.work_disp==='string'?current.work_disp.trim():'';
      activityEl.classList.toggle('activity-paused',document.hidden||!presented||!opened);
      panel.classList.toggle('conversation-inactive',document.hidden||!presented||!opened);
      const hidden=!state||compacting||stepActivity||state==='work'&&Boolean(liveRow)||!events.size&&(!mode||last.failed)&&['work','wait'].includes(state);
      const speaking=state==='work'&&!hidden;
      waitingForModel=speaking&&current.act_state==='work'&&!current.isRemote&&current.localModel===true&&['dsh','hermes'].includes(current.program);
      loadWatch.kick();
      const load=loadWatch.load,mark=load?.mark,shownMark=workingByline.querySelector('.load-orbit');
      if(load){label=root.OrreryModelLoad.label(load);elapsed=root.OrreryModelLoad.time(load);}
      if(shownMark!==mark){shownMark?.remove();if(mark)workingByline.append(mark);}
      workingByline.hidden=!speaking;
      if(speaking)root.OrreryConversationSpeaker?.paint(workingSpeaker,{name:agent,model:'',harness:providerLabel,context:current,renderAvatar,configureAgentButton});
      const nextTitle=(state==='stalled'?(current.stall_reason||'Stalled'):label)+(elapsed?' · '+elapsed:'');
      const sameBody=activityEl.hidden===hidden&&activityEl.dataset.state===(state||'')&&activityTime.textContent===(elapsed?'· '+elapsed:'')&&activityLabel.textContent===label;
      if(!current.switching)preview?.agentState(active?current.act_state:'');
      if(sameBody){
        if(activityEl.title!==nextTitle)activityEl.title=nextTitle;
        return;
      }
      activityEl.hidden=hidden;activityEl.dataset.state=state;
      if(activityLabel.textContent!==label){
        activityLabel.textContent=label;
        activityLight.dataset.text=label;
      }
      activityTime.textContent=elapsed?'· '+elapsed:'';
      if(activityEl.title!==nextTitle)activityEl.title=nextTitle;
      if(maintainPosition&&opened&&presented){
        reserveTail(current);
        if(atBottom&&endGap()>1)scroll.scrollTop=scroll.scrollHeight;
        position();if(atBottom)remember(true);
      }
    }
    function changeTail(change,follow=true){
      const atBottom=nearBottom(true)&&follow,top=scroll.scrollTop,saved=anchor();
      change();reserveTail();
      if(atBottom)scroll.scrollTop=scroll.scrollHeight;else restoreAnchor(saved,top);
      position();remember(true);
    }
    function paintLiveText(current=getContext()||{}){
      const sample=opened&&presented&&!document.hidden&&mode&&!paused&&current.running===true&&
        fingerprint(current)===contextKey?current.reader_live_text:null;
      if(liveSample?.id===sample?.id&&liveSample?.text===sample?.text)return;
      const newSample=sample&&liveSample?.id!==sample.id;
      if(!sample||sample.id===consumedLiveId||newSample&&[...events.values()].slice(-16).some(event=>liveMatches(event,sample))){
        if(liveRow)changeTail(()=>{
          revealedLiveText=motion?.visiblePrefix()??seenLiveText;
          motion?.stopReply();liveRow.remove();liveRow=null;liveSample=null;
          empty.hidden=events.size>0||submissions.length>0;paintActivity(current,false);
        });
        return;
      }
      const keepBottom=nearBottom(true),seen=sample.text.startsWith(seenLiveText)?seenLiveText.length:
        seenLiveText.startsWith(sample.text)?sample.text.length:0;
      changeTail(()=>{
        if(newSample){
          liveRow?.remove();
          liveRow=node({role:'assistant',kind:'text',text:sample.text,ts:sample.at},{live:true});
          eventsEl.appendChild(liveRow);paintActivity(current,false);
        }
        const body=liveRow.querySelector('.conversation-text');
        if(motion)motion.write(body,sample.text,{seen,keepBottom});
        else body.textContent=sample.text;
        if(!seenLiveText.startsWith(sample.text))seenLiveText=sample.text;
        liveSample=sample;empty.hidden=true;
      });
    }
    function paintSubmissionExpansion(){
      for(const row of pendingEl.children){
        const text=row.querySelector('.conversation-submission-text'),more=row.querySelector('.conversation-submission-more');
        if(!text||!more)continue;
        const expanded=row.classList.contains('submission-expanded');
        if(!expanded)row._expandable=text.scrollHeight>text.clientHeight+1;
        if(!row._expandable&&document.activeElement===more)keepReaderFocus(more);
        more.hidden=!row._expandable;more.textContent=expanded?'Show less':'Show more';more.setAttribute('aria-expanded',String(expanded));
      }
    }
    const broadcasted=new Map();
    function showBroadcast(container,count,after=null){
      if(count<2||!container||container.querySelector('.conversation-broadcast'))return;
      const badge=document.createElement(after?'div':'span');badge.className='conversation-broadcast';
      badge.textContent='Sent to '+count+' agents';
      if(after)after.after(badge);else container.append(badge);
    }
    function showRecordedBroadcast(row,count){
      if(!row?.classList.contains('conversation-human')||count<2)return;
      const content=row.querySelector(':scope > .conversation-reference-body, :scope > .conversation-sticker-detail')||row;
      const text=content.querySelector(':scope > .conversation-text');
      if(text)showBroadcast(content,count,text);
    }
    const submissionUrls=new WeakMap();
    function addSubmissionAttachments(row,body,attachments){
      const images=document.createElement('div'),files=document.createElement('div'),urls=[];
      images.className='conversation-inline-images conversation-input-images';files.className='conversation-files';
      for(const entry of attachments||[]){
        if(!(entry?.file instanceof File)&&!entry?.path)continue;
        if(entry.kind==='image'){
          const tile=document.createElement('span'),image=document.createElement('img');
          tile.className='conversation-inline-image';image.className='conversation-inline-thumbnail';
          const url=URL.createObjectURL(entry.file);urls.push(url);image.src=url;
          image.alt=entry.file.name;tile.append(image);images.append(tile);
        }else{
          const chip=document.createElement('span');chip.className='conversation-file';
          chip.textContent='▤ '+(entry.name||entry.file.name);files.append(chip);
        }
      }
      if(files.childElementCount)body.append(files);
      if(images.childElementCount)body.querySelector(".sent-notes")?.placeCrops([...images.children]);
      if(images.childElementCount)body.append(images);
      if(urls.length)submissionUrls.set(row,urls);
    }
    function referenceContent(wireText,displayText=wireText){
      const {sections}=root.OrreryConversationReply||{};
      const several=sections?.(displayText);
      if(several)return {reference:several.quotes[0],quotes:several.quotes,body:several.message};
      const parse=text=>root.OrreryConversationReply?.parse(text)||root.OrreryDocumentQuote?.parseQuote(text);
      const reference=parse(displayText);
      if(reference)return {reference,body:reference.reply};
      // A verified attachment can be the whole reply. Its display removes
      // the attachment path, so parse the full message to keep the quote card.
      const attachmentOnly=displayText!==wireText&&parse(wireText);
      return {reference:attachmentOnly||null,body:attachmentOnly?'':displayText};
    }
    function parseSticker(text){
      if(typeof text!=='string'||!text.startsWith('[Sticker] '))return null;
      const normalized=text.replace(/\r\n?/g,'\n');
      const sep=normalized.indexOf('\n\n');
      if(sep===-1)return null;
      const question=normalized.slice(10,sep);
      const answer=normalized.slice(sep+2);
      if(!question.trim()||question.includes('\n'))return null;
      return {question,answer};
    }
    function stickerContent(wireText,displayText=wireText,hasImages=false){
      const sticker=parseSticker(displayText);
      if(sticker&&(sticker.answer.trim()||hasImages))return {sticker,body:sticker.answer};
      if(displayText!==wireText){
        const attachmentOnly=parseSticker(wireText);
        if(attachmentOnly&&(attachmentOnly.answer.trim()||hasImages))return {sticker:attachmentOnly,body:'',stickerAttachmentOnly:true};
      }
      return null;
    }
    function stickerTextUnits(text){
      let units=0;
      for(const ch of text)units+=ch.charCodeAt(0)>0x7f?2:1;
      return units;
    }
    function stickerAutoOpen(body,hasAttachments=false){
      if(hasAttachments)return true;
      if(!body)return false;
      return body.includes('\n')||/`{3,}|~{3,}/.test(body)||stickerTextUnits(body)>56;
    }
    function stickerSummaryAnswer(body,hasAttachments){
      const oneLine=body.replace(/\s+/gu,' ').trim();
      return oneLine||(hasAttachments?'Attachment':'');
    }
    function paintStickerRow(article,sticker,body,{hasAttachments=false,textEl}){
      const open=stickerAutoOpen(body,hasAttachments);
      const summary=stickerSummaryAnswer(body,hasAttachments);
      const hasCode=/(?:^|\n)[ \t]*(?:`{3,}|~{3,})/.test(body);
      article.classList.add('conversation-sticker-reply');
      article.dataset.open=String(open);
      const toggle=document.createElement('button');
      toggle.type='button';toggle.className='conversation-sticker-toggle';
      toggle.setAttribute('aria-expanded',String(open));
      const full=sticker.question+(body?'\n\n'+body:hasAttachments?'\n\nAttachment':'');
      toggle.title=full;
      toggle.setAttribute('aria-label','Sticker reply. '+sticker.question+(summary?' Answer: '+summary:''));
      const icon=document.createElement('span');icon.className='conversation-sticker-icon';icon.innerHTML=stickerIcon;icon.setAttribute('aria-hidden','true');
      const q=document.createElement('span');q.className='conversation-sticker-question';q.textContent=sticker.question;
      const a=document.createElement('span');a.className='conversation-sticker-answer';a.textContent=summary;
      toggle.append(icon,q,a);
      const detail=document.createElement('div');
      detail.className='conversation-sticker-detail';
      detail.id='conversation-sticker-'+(++toolSerial)+'-'+Math.random().toString(36).slice(2);
      detail.hidden=!open;
      toggle.setAttribute('aria-controls',detail.id);
      if(hasCode)textEl.classList.add('conversation-sticker-code');
      detail.append(textEl);
      toggle.addEventListener('click',()=>{
        const next=detail.hidden;
        if(!next)keepReaderFocus(detail);
        detail.hidden=!next;
        article.dataset.open=String(next);
        toggle.setAttribute('aria-expanded',String(next));
      });
      article.append(toggle,detail);
      return detail;
    }
    const VOICE_TAG=/ \[Voice [a-f0-9]{8} · Reply briefly in spoken language\.(?: Converse mode: reply in 1-3 spoken sentences of plain text with no markdown, lists, symbols, or code, using natural spoken phrasing such as katakana for English terms in Japanese\. Before searching or running tools, say a short phrase like "Let me check\." in the user's language first so the user does not wait in silence\.)?(?: Previous spoken reply was interrupted; treat any unplayed part as unheard\.)?\]$/;
    // Presentation only. Receipt reconciliation and voice matching need the wire text.
    function humanPresentation(wire,shown,hasImages=false){
      const result=referenceContent(wire,shown);
      const {body,reference}=result;
      if(!reference){
        const sticker=stickerContent(wire,shown,hasImages);
        if(sticker)return {reference:null,...sticker};
      }
      const tag=VOICE_TAG.exec(body);
      if(!tag||!tag.index||(!reference&&shown.startsWith('Reference: ')))return result;
      const clean=body.slice(0,tag.index);
      if(!clean.trim()||clean.startsWith('[Sticker]')||root.OrreryConversationMarkdown?.commandRecord(clean)||
         root.OrreryConversationMotion?.promptAuthor(clean,agent,(getContext()||{}).parent_agent))return result;
      return {...result,body:clean,voice:true};
    }
    // A quote comment can end in an attachment list. Only remove a complete
    // list whose paths the attachment reader verified on this same message.
    function commentText(item,event){
      if(!item.note)return '';
      if(!item.labelled)return null;
      const lines=item.note.split('\n'),last=lines.at(-1);
      if(last.startsWith('Attachments: ')){
        const shown=event.input_display_text;
        if(typeof shown!=='string'||!event.text.startsWith(shown))return null;
        const paths=event.text.slice(shown.length).trim().split('\n').map(s=>s.trim().replace(/^@/,''));
        const list=last.slice('Attachments: '.length);
        let files;
        try{files=JSON.parse('['+list+']');}catch{return null;}
        const verified=file=>typeof file==='string'&&paths.some(path=>path&&(file===path||file.endsWith(' ('+path+')')));
        if(!files.length||!files.every(verified)||root.OrreryDocumentQuote?.attachmentListField(files)!==list)return null;
        lines.pop();
      }
      return lines.some(line=>line.startsWith('Attachments:'))?null:lines.join('\n');
    }
    // The display keeps malformed envelopes literal. That fallback cannot tell
    // us what the person wrote. Check only the outer envelope, never a pasted
    // example inside a reply or a comment.
    function unparsedMessage(text){
      return /^(?:Reference:|Document notes[:\r\n]|Overall(?: attachments)?: "|Note \d+: File:|\[Sticker\])/u.test(text)||
        text.startsWith('Read the attached document review notes and follow each instruction in order:')||
        /^You are \S+\. The parent agent is \S+\. The child name /u.test(text)||
        /^\u3042\u306a\u305f\u306f \S+\uff08\u89aa: \S+\uff09\u3002\u3053\u306e\u8d77\u52d5\u306f --embed-task mode/u.test(text);
    }
    // An unescaped Message: in a quote comment can put later quotes or the real
    // Message: in the apparent body. The separator already consumed one newline.
    function ambiguousComment(body){
      const blocks=('\n'+body).split(/\n{2,}/u);
      const quote=/^Reference: [^\n]+\nRecorded message: \S+\n> [^\n]*(?:\n> [^\n]*)*$/u;
      return blocks.some((block,i)=>{
        if(!i)return false;
        if(/^Message:(?:\n|$)/u.test(block))return true;
        const next=blocks[i+1];
        return quote.test(block)&&(!next||/^Comment on quote \d+:\n/u.test(next));
      });
    }
    const recipientNotice=/^Also (?:sent|addressed) to [^\r\n]+\. You can contact each other via ORRERY Mail\.(?:\r?\n\r?\n|$)/u;
    // Antigravity records everything that waited in its queue as one text, a newline
    // apart. When a line starts like a send of its own, nothing marks where the words
    // before it end. Rows of an earlier conversation do not name their provider.
    function joinedSends(event,parts){
      return (providerLabel==='Antigravity'||isPast(event))&&parts.some(text=>
        text.split('\n').some(line=>unparsedMessage(line+'\n')||recipientNotice.test(line)));
    }
    function myMessage(event,markers,{reference,quotes,sticker,body},notes){
      if(event.truncated!==false||event.queued_notice||event.mail?.length||event.queue_fallback)return '';
      const {input_image_marker:marker,input_image_count:count}=event;
      if(marker==='prefix'){
        if(!markers.prefix.length||markers.prefix.length!==count)return '';
      }else if(marker==='suffix'){
        if(!markers.suffix)return '';
      }else if(marker&&marker!=='none'||/^\s*\[Image #\d+\]|\[(?:image )?attachment\]$/u.test(markers.body))return '';
      if(!reference&&!sticker&&!notes&&unparsedMessage(body.trimStart()))return '';
      // A recipient notice and the same words typed by hand look identical.
      if(!notes&&!sticker&&recipientNotice.test(body))return '';
      if(quotes?.some(item=>item.labelled)&&ambiguousComment(body))return '';
      // Malformed comment blocks may look like a single desktop reply.
      if(reference&&!quotes&&/^(?:Reference: [^\n]+\nRecorded message: \S+\n(?:> [^\n]*\n)+\n)*Comment on quote \d+:/u.test(body)&&
         markers.body.split('\n',2)[1]?.startsWith('Recorded message: '))return '';
      const parts=notes&&!sticker?notes:[...(quotes||[]).map(item=>commentText(item,event)),body];
      // Even a verified caption can still contain an unresolved attachment. One sent
      // to another computer is recorded with its full path there.
      const attachment=/\/\.orrery-input-(?:files|images)\/|(?:^|\s)\[(?:image|file): '/u;
      const automatic=/ORRERY Mail notification: message | \[Voice [a-f0-9]{8} · |<(?:task-notification|system-reminder)>/u;
      if(parts.some(text=>text===null||attachment.test(text)||automatic.test(text))||joinedSends(event,parts))return '';
      return parts.filter(text=>text.trim()).join('\n\n');
    }
    function markVoice(row,content,at){
      row.dataset.demoCopyMasked='';
      content.classList.add('conversation-voice');
      const button=document.createElement('button');
      button.className='conversation-voice-source';button.type='button';
      button.title='Voice input';button.setAttribute('aria-label',button.title);
      button.setAttribute('aria-expanded','false');
      const date=new Date(at);
      const time=Number.isFinite(date.getTime())?date.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'';
      button.dataset.detail=button.title+(time?' · '+time:'');
      button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0M12 18v4M9 22h6"/></svg>';
      const show=open=>{
        button.setAttribute('aria-expanded',String(open));
        if(open)root.OrreryTooltip?.hide();
        button.setAttribute('aria-label',open?button.dataset.detail:'Voice input');
      };
      button.onclick=()=>{button.focus({preventScroll:true});show(button.getAttribute('aria-expanded')!=='true');};
      button.onblur=()=>show(false);
      button.onkeydown=e=>{if(e.key==='Escape'){e.stopPropagation();show(false);}};
      content.append(button);
    }
    function submissionPreview(detail){
      const hasImages=Boolean(detail.attachments?.some(entry=>entry?.kind==='image'));
      const {reference,quotes,sticker,body,voice}=humanPresentation(detail.text,typeof detail.displayText==='string'?detail.displayText:detail.text,hasImages);
      return {reference,quotes,sticker,voice,notes:!reference&&sentNotes(body,detail.text),preview:body.slice(0,1000)+(body.length>1000?'…':'')};
    }
    function paintQueueAction(row,item){
      const previous=row.querySelector('.conversation-queue-promote');
      if(!item.queueAction||item!==submissions.at(-1)){
        if(previous){keepReaderFocus(row);previous.remove();}
        return;
      }
      if(previous)return;
      const button=document.createElement('button');
      button.type='button';button.hidden=true;
      button.className='oc-btn oc-btn--quiet oc-btn--s conversation-queue-promote';
      button.title='Send queued message to the current turn';button.setAttribute('aria-label',button.title);
      button.innerHTML='<svg class="oc-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="m14 3-8 11h6l-2 7 8-11h-6z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>';
      let inspection=null;
      button.onclick=async()=>{
        button.disabled=true;
        await inspection;
        const status=await Promise.resolve().then(()=>item.queueAction('promote')).catch(()=>'unknown');
        item.queueAction=null;item.queueHint=item.queueProved=false;renderSubmissions();
        document.dispatchEvent(new CustomEvent('oc:queued-prompt-promoted',{detail:status}));
      };
      row.querySelector('.conversation-byline').appendChild(button);
      async function inspect(){
        if(!button.isConnected||button.disabled)return;
        if(!panel.hidden&&!document.hidden){
          inspection=Promise.resolve().then(()=>item.queueAction('queue-status')).catch(()=>'unknown');
          const status=await inspection;
          inspection=null;
          if(button.isConnected&&!button.disabled){
            button.hidden=status!=='accepted';
            item.queueProved=!button.hidden;
            item.queueHint=button.hidden;
            const state=row.querySelector('.conversation-submission-state');
            const text=item.queueHint?'Queued · check in Terminal':'Queued';
            if(state)state.title=item.queueHint?"Can't verify which message will be sent.":'';
            if(state&&['queued','awaiting'].includes(row.dataset.state)&&state.textContent!==text)state.textContent=text;
          }
        }
        if(button.isConnected&&!button.disabled)setTimeout(inspect,2000);
      }
      queueMicrotask(inspect);
    }
    function renderSubmissions({preserve=true}={}){
      clearTimeout(submissionTimer);submissionTimer=0;
      const flights=[];
      const paint=()=>{
        const existing=new Map([...pendingEl.children].map(row=>[row.dataset.receiptKey,row]));
        const items=[...submissions,...[...sending.values()].filter(item=>!item.recorded)].sort((a,b)=>a.at-b.at);let next=Infinity,previous=null;
        const receiptKey=item=>JSON.stringify([item.attemptId?'attempt':'sent',item.attemptId||item.id]);
        const retained=new Set(items.map(receiptKey));
        const truncated=(limited||hasOlder&&before&&!before.startsWith('past.'))&&getContext()?.isRemote!==true;
        let oldest;
        // Remove stale siblings before ordering rows that still own focus.
        for(const [key,row] of existing)if(!retained.has(key)){
          for(const url of submissionUrls.get(row)||[])URL.revokeObjectURL(url);
          submissionUrls.delete(row);keepReaderFocus(row);row.remove();existing.delete(key);
        }
        for(const item of items){
          const key=receiptKey(item);
          let row=existing.get(key);existing.delete(key);
          const fresh=!row;
          if(fresh){
            row=document.createElement('article');row.className='conversation-submission';row.dataset.receiptKey=key;
            humanBubble(row);
            let wash=row;
            if(item.reference){
              row.classList.add('conversation-has-reference');
              wash=document.createElement('div');wash.className='conversation-reference-body';
              appendReferences(row,item);row.append(wash);
            }
            const text=document.createElement(item.sticker||item.notes?'div':'p');
            text.className=item.sticker?'conversation-text':'conversation-text conversation-submission-text';
            if(item.notes){text.append(item.notes);row.classList.add("submission-expanded");}
            else if(root.OrreryConversationMarkdown)root.OrreryConversationMarkdown.renderText(item.preview,text,!item.sticker);else text.textContent=item.preview;
            if(!item.sticker){
              text.addEventListener('focusin',event=>{
                if(row.classList.contains('submission-expanded'))return;
                changeTail(()=>{row.classList.add('submission-expanded');paintSubmissionExpansion();},false);
                event.target.scrollIntoView({block:'nearest'});remember(true);
              });
            }
            const label=document.createElement('div');label.className='conversation-byline';
            label.innerHTML='<span class="conversation-submission-mark" aria-hidden="true"></span><span class="conversation-submission-state"></span><span class="conversation-submission-recipient"></span>';
            const note=document.createElement('div');note.className='conversation-submission-note';
            if(item.sticker){
              const detail=paintStickerRow(row,item.sticker,item.preview,{hasAttachments:Boolean(item.attachments?.length),textEl:text});
              addSubmissionAttachments(row,detail,item.attachments);
              row.append(label,note);
            }else{
              const more=document.createElement('button');more.type='button';more.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text conversation-submission-more';more.hidden=true;more.innerHTML=root.OrreryIcons?.markup('chevron-down')||'';
              more.addEventListener('click',()=>changeTail(()=>{row.classList.toggle('submission-expanded');paintSubmissionExpansion();},false));
              wash.append(text,more);
              if(item.voice)markVoice(row,wash,item.at);
              addSubmissionAttachments(row,wash,item.attachments);wash.append(label,note);
            }
          }
          // While updates are paused, unread, or do not reach the send time, a send cannot turn out to be missing.
          const elapsed=Date.now()-item.at;
          const waitingOver60=elapsed>=60000&&mode&&!paused&&row.dataset.state!=='late'&&!item.sending&&!item.withdrawn&&item.queuedAt===undefined&&!item.unmatched;
          if(waitingOver60&&truncated&&oldest===undefined){
            oldest=[...events.values()].reduce((min,event)=>{
              if(isPast(event))return min;const ts=Date.parse(event.ts);return Number.isFinite(ts)&&ts<min?ts:min;
            },Infinity);
          }
          const unreached=waitingOver60&&truncated&&Number.isFinite(oldest)&&oldest>item.at;
          // A send held in the terminal's queue is recorded when the running turn ends.
          const held=waitsInQueue(item)&&getContext()?.act_state==='work';
          const late=elapsed>=60000&&!held&&(mode&&!paused&&!unreached||row.dataset.state==='late');
          const state=item.sending?'sending':item.withdrawn?'withdrawn':item.queuedAt!==undefined?'queued':
            item.unmatched?'unmatched':late?'late':'awaiting';
          const status=state==='sending'?'Sending…':state==='queued'?'Queued':
            state==='withdrawn'?'Removed from queue':
            state==='unmatched'?'Record not matched':state==='late'?'Not recorded yet':
            unreached?'Awaiting record · earlier messages not loaded':'Awaiting record';
          row.dataset.state=state;row.dataset.submissionId=item.id;
          const label=row.querySelector('.conversation-byline');label.title=(item.sending?'Sending to ':'Sent → ')+item.name+' · '+status;
          paintQueueAction(row,item);
          if(!item.sending)showBroadcast(label,item.broadcastCount||0);
          const copy={mark:state==='sending'?'◌':state==='unmatched'?'ⓘ':'✓',state:item.sending?status:'Sent · '+status,recipient:' → '+item.name};
          if((item.queueHint||item.queueProved)&&['queued','awaiting'].includes(state))
            copy.state=item.queueHint?'Queued · check in Terminal':'Queued';
          for(const [part,value] of Object.entries(copy)){
            const span=label.querySelector('.conversation-submission-'+part);if(span.textContent!==value)span.textContent=value;
          }
          const dismissible=state==='late'||state==='unmatched'||state==='withdrawn'||unreached;
          let dismiss=label.querySelector('.conversation-submission-dismiss');
          if(dismissible&&!dismiss){
            dismiss=document.createElement('button');dismiss.type='button';dismiss.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text conversation-submission-dismiss';dismiss.textContent='Dismiss';dismiss.setAttribute('aria-label','Dismiss send receipt');
            dismiss.addEventListener('click',()=>{keepReaderFocus(row);submissions=submissions.filter(entry=>entry.id!==item.id);renderSubmissions();});label.appendChild(dismiss);
          }else if(!dismissible&&dismiss){keepReaderFocus(dismiss);dismiss.remove();}
          const note=row.querySelector('.conversation-submission-note');note.hidden=state!=='unmatched';
          const noteText=item.unmatched?'Check the conversation above.':'';if(note.textContent!==noteText)note.textContent=noteText;
          note.title=item.unmatched?'A user record arrived after this send, but it cannot be matched to this text.':'';
          const after=previous?previous.nextElementSibling:pendingEl.firstElementChild;
          if(row!==after){keepReaderFocus(row);pendingEl.insertBefore(row,after);}
          if(fresh&&item.origin){flights.push([row,item.origin]);item.origin=null;}
          previous=row;
          if(state==='awaiting'&&elapsed<60000)next=Math.min(next,60000-elapsed);
        }
        updateReferenceCards();
        paintSubmissionExpansion();
        if(Number.isFinite(next))submissionTimer=setTimeout(()=>renderSubmissions(),Math.max(1,next));
      };
      if(preserve)changeTail(paint);else paint();
      for(const [row,origin] of flights)motion?.flyPrompt(row,origin);
    }
    function clearSubmissions(){
      copiedInputs.clear();
      submissions=[];coalescingRecord=null;sending.clear();observedIds.clear();matchedSubmissions.clear();broadcasted.clear();clearTimeout(submissionTimer);clearTimeout(flashTimer);
      flashTimer=0;screen.classList.remove('conversation-just-submitted');renderSubmissions();
    }
    function recoverQueuedPrompt(event,eligible,ts){
      const candidate=event.queued_notice;
      if(!candidate||event.truncated||!Number.isFinite(ts))return null;
      // A copied notice belongs to the complete send, including while its
      // acknowledgement is in flight. Do not give a shorter receipt its edge.
      const input=lineText(event.input_text||event.text);
      if([...eligible,...sending.values()].some(item=>item.raw&&lineText(item.raw)===input))return null;
      const plausible=eligible.filter(item=>item.matchable&&item.raw&&ts>=item.at&&ts-item.at<=5000);
      if(candidate.mail){
        if(/[\r\n]/.test(event.text.slice(candidate.prefix.length).trim()))return null;
        const text=candidate.prefix.trimEnd();
        const matches=plausible.filter(item=>item.text===normalizePrompt(text));
        if(matches.length===1){
          return {receipt:matches[0],event:{...event,kind:'text',text,mail:[candidate.mail],queued_notice:undefined}};
        }
        return null;
      }
      const mail=event.mail?.[0];
      if(event.kind!=='mail'||mail?.coverage!=='complete')return null;
      const body=mail.body.replace(/\r\n?/g,'\n');
      // A full notice has no terminator in older recordings. Match only the
      // exact edge of a single contemporary send, never an interior substring.
      const matches=plausible.map(receipt=>({receipt,text:receipt.raw.replace(/\r\n?/g,'\n').trim()}))
        .filter(({text})=>{
          if(!text||!body.endsWith(text))return false;
          const notice=body.slice(0,-text.length).trim();
          return notice&&!notice.includes('\n');
        });
      if(matches.length!==1)return null;
      const [{receipt,text}]=matches;
      return {receipt,event:{...event,kind:'text',text,mail:[{...mail,body:body.slice(0,-text.length).trimEnd()}],queued_notice:undefined}};
    }
    // A send can end with an added space that the agent's record may keep.
    const lineText=text=>text.replace(/\r\n?/g,'\n').replace(/ +(\n|$)/g,'$1');
    const distinctPlain=body=>body.replace(/\s/gu,'').length>=8;
    // A send held in the terminal's queue waits for the turn to end, however
    // long that takes. Antigravity then records everything it held as one text.
    const waitsInQueue=item=>Boolean(item.queueAction||item.queueHint||item.overtaken);
    function coalescingText(event){
      if(event.role!=='user'||event.kind!=='text'||event.truncated||event.input_part||event.queued_notice||event.mail?.length
          ||event.input_image_count||event.input_images||event.references?.length)return '';
      return lineText(event.text);
    }
    function receiptBody(item){
      return item.matchable&&item.raw&&!item.attachments?.length&&!(item.broadcastCount>1)?lineText(item.raw):'';
    }
    let sendOrder=0;
    // Antigravity can stamp a whole queued turn with the first send's time.
    // Require a fresh read and every staged image path, even without previews.
    function joinedImages(event,eligible,sequence,key,ts){
      if(providerLabel!=='Antigravity'||mode!=='cursor'||!eligible.length||!Number.isFinite(ts)
          ||!Number.isSafeInteger(event.step_index)||event.step_index<0||isPast(event)
          ||event.kind!=='text'||event.truncated||event.input_part||event.queued_notice||event.mail?.length||event.input_image_count
          ||!event.text.includes('./.orrery-input-images/')||fingerprint(getContext()||{})!==contextKey)return null;
      const rows=[...submissions,...sending.values()].sort((a,b)=>a.order-b.order),text=lineText(event.text);
      let match=null;
      for(const [i,first] of rows.entries()){
        if(!eligible.includes(first)||!receiptBody(first))continue;
        let remaining=text,images=false;
        for(let j=i;j<rows.length;j++){
          const item=rows[j],files=item.attachments||[];
          if(item.scope!==contextKey||item.order!==first.order+j-i||j>i&&item.at<=rows[j-1].at
              ||sequence<item.nextRead||item.withdrawn||item.recorded||item.known.has(key)||item.uncertain?.has(key)
              ||!item.sending&&item.broadcastCount!==1||!item.matchable||!item.raw)break;
          const raw=lineText(item.raw);
          if(files.length){
            const paths=raw.split('\n').slice(-files.length);
            if(paths.length!==files.length||files.some(file=>file.kind!=='image')
                ||paths.some(path=>!/^\.\/\.orrery-input-images\/[a-f0-9]{32}\.(?:png|jpg)$/u.test(path)))break;
            images=true;
          }
          if(remaining===raw&&images){
            if(match)return null;
            match=rows.slice(i,j+1);
            break;
          }
          if(item.sending||!remaining.startsWith(raw+'\n'))break;
          remaining=remaining.slice(raw.length+1);
        }
      }
      // A skipped duplicate outside the run could have supplied the same line.
      if(match){
        const bodies=new Set(match.map(item=>lineText(item.raw)));
        if(rows.some(item=>!match.includes(item)&&!item.recorded&&!item.withdrawn&&item.raw&&bodies.has(lineText(item.raw))))return null;
      }
      return match;
    }
    function sameReference(sent,record){
      return sent&&record&&sent.agent===record.agent&&sent.id===record.id&&sent.role===record.role&&sent.quote===record.quote;
    }
    function recordedReference(body,text){
      const parse=root.OrreryConversationReply?.parse,sent=parse?.(body),record=parse?.(text);
      if(!sameReference(sent,record))return '';
      if(!sent.ts||!record.ts)return body;
      const prefix='Reference: '+sent.agent+' · '+sent.role+' · ';
      return prefix+record.ts+body.slice(prefix.length+sent.ts.length);
    }
    function afterReceipt(text,body,notices){
      // Only a recognized notice at a send boundary can be skipped. A copied
      // notice inside the send must match literally along with the other lines.
      while(text!==body&&!text.startsWith(body+'\n')){
        if(!notices?.has(text.length))return null;
        text=text.slice(notices.get(text.length));
      }
      if(text===body)return '';
      const rest=text.slice(body.length+1);
      if(!rest)return null;
      let tail=rest;
      while(notices?.has(tail.length))tail=tail.slice(notices.get(tail.length));
      return tail?rest:'';
    }
    function matchingReceiptTail(index,remaining,accepts,{plain=false,previousAt=-Infinity,notices,allowReference=false}={}){
      const group=[];
      for(let next=index;next<submissions.length;next++){
        const item=submissions[next];
        let body=receiptBody(item);
        if(!accepts(item)||item.at<=previousAt||!body.trim()
            ||plain&&!waitsInQueue(item)&&!distinctPlain(body))return [];
        if(body.startsWith('Reference: ')){
          if(!allowReference)return [];
          // A later reference may carry the turn's time. Only the timestamp
          // can differ: consume the full envelope and reply at this boundary.
          let text=remaining;
          while(notices?.has(text.length))text=text.slice(notices.get(text.length));
          body=recordedReference(body,text);
          if(!body)return [];
        }
        group.push(item);
        remaining=afterReceipt(remaining,body,notices);
        if(remaining===null)return [];
        if(!remaining)return group;
        previousAt=item.at;
      }
      return [];
    }
    function coalescedSubmissions(body,eligible,isRecent,canJoin,notices,consider){
      if(!body)return [];
      const parse=root.OrreryConversationReply?.parse;
      const record=parse?.(body);
      if(!record&&providerLabel!=='Antigravity')return [];
      // For a new record, require the entire input and a unique run of recent
      // sends. A plain sequence of very short fragments is too ambiguous.
      const plausible=new Set(eligible.filter(isRecent));
      let match=[];
      for(const [index,first] of submissions.entries()){
        if(!plausible.has(first))continue;
        const raw=receiptBody(first);
        if(!raw||!record&&(raw.startsWith('Reference: ')||!waitsInQueue(first)&&!distinctPlain(raw)))continue;
        const sent=parse?.(raw);
        if(record&&!sameReference(sent,record))continue;
        const prefix=record?sent.reply:raw,text=record?record.reply:body;
        const remaining=afterReceipt(text,prefix,notices);
        if(!remaining)continue;
        // A coalesced record can keep the first send's timestamp.
        const tail=matchingReceiptTail(index+1,remaining,
          item=>canJoin(item)&&(waitsInQueue(item)||item.at-first.at<=COALESCING_MS),
          {plain:!record,previousAt:first.at,notices,allowReference:providerLabel==='Antigravity'});
        if(!tail.length)continue;
        if(consider){consider([first,...tail]);continue;}
        if(match.length)return [];
        match=[first,...tail];
      }
      return match;
    }
    const copiedNotices=item=>item.raw?.match(/^ORRERY Mail notification: /gm)?.length||0;
    const copyIn=input=>item=>!item.withdrawn&&copiedNotices(item)&&input.includes('\n'+lineText(item.raw)+'\n');
    const copiedInputs=new Set();
    const inputKey=event=>recordKey(event).replace(/:\d+$/,'');
    function receiptEvent(event){
      if(providerLabel!=='Antigravity'||event.role!=='user')return event;
      const key=inputKey(event);
      // Remember the entire step across replays, even if the sender times out.
      if(event.input_notices&&!copiedInputs.has(key)&&(submissions.length||sending.size)){
        const copied=copyIn('\n'+lineText(event.input_text)+'\n');
        if(submissions.some(copied)||[...sending.values()].some(copied))copiedInputs.add(key);
      }
      return copiedInputs.has(key)?{...event,input_part:true}:event;
    }
    function inputSubmissions(event,eligible,isRecent,canJoin){
      const text=lineText(event.input_text);
      const exact=eligible.find(item=>receiptBody(item)===text);
      if(!event.input_part)return exact?[exact]:[];
      // The matcher consumes prefixes. Key each skip by the suffix still to read.
      const lines=text.split('\n'),offsets=[0],notices=new Map(),spans=event.input_notices||[];
      for(const line of lines)offsets.push(offsets.at(-1)+line.length+1);
      for(const [from,to] of spans){
        if(offsets[to]>offsets[from])notices.set(text.length-offsets[from],offsets[to]-offsets[from]);
      }
      // The same input can explain a short receipt by discarding more notices.
      // Prefer the run that accounts for the most copied lines. Never settle
      // a tie, or spend a part of a send while its acknowledgement is pending.
      const included=copyIn('\n'+text+'\n');
      if([...sending.values()].some(included))return [];
      let best=[],score=0;
      const consider=group=>{
        const count=group.reduce((sum,item)=>sum+copiedNotices(item),0);
        if(count===score)best=[];
        if(count>score){best=group;score=count;}
      };
      for(const item of eligible){
        const body=receiptBody(item);
        // Repeated literal sends use the ordinary one-record, one-receipt FIFO.
        if(body===text&&item!==exact)continue;
        if(body&&afterReceipt(text,body,notices)==='')consider([item]);
      }
      coalescedSubmissions(text,eligible,isRecent,canJoin,notices,consider);
      return best;
    }
    function appendedText(previous,body,ts,direction){
      if(providerLabel!=='Antigravity'||direction!=='newer'||ts!==previous.ts||!body.startsWith(previous.body+'\n'))return '';
      return body.slice(previous.body.length+1);
    }
    function canAppend(item,previous,sequence,now){
      return item.at>previous.at&&item.at<=now&&now-item.at<=COALESCING_MS
        &&item.at-previous.at<=COALESCING_MS&&sequence>=item.nextRead;
    }
    function appendedSubmissions(previous,tail,sequence){
      const start=submissions.findIndex(item=>item.at>previous.at),now=Date.now();
      if(start<0)return [];
      // The record retains the first send's timestamp. Require a later send
      // and a read that started after it, rather than comparing it to that timestamp.
      return matchingReceiptTail(start,tail,item=>canAppend(item,previous,sequence,now),{previousAt:previous.at});
    }
    function deferAppend(previous,tail,event,sequence){
      if(submissions.some(item=>item.at>previous.at))return null;
      const now=Date.now();
      const pending=[...sending.values()].filter(item=>canAppend(item,previous,sequence,now));
      if(pending.length!==1||receiptBody(pending[0])!==tail||tail.startsWith('Reference: '))return null;
      return {...previous,deferred:{attemptId:pending[0].attemptId,event,sequence}};
    }
    function recordKey(event){
      if(event.queue_delivery)return 'claude-queue:'+event.queue_delivery;
      // Native Antigravity ids locate JSONL bytes. A step and its block
      // stay the same when an earlier line changes length.
      return Number.isSafeInteger(event.step_index)?'step:'+event.step_index+':'+event.id.split(':').at(-1):event.id;
    }
    function receiptHistory(attemptId){
      const deferred=coalescingRecord?.deferred;
      const history=[...events.values()];
      if(!deferred||deferred.attemptId!==attemptId)return history;
      return history.map(event=>recordKey(event)===coalescingRecord.key&&lineText(event.text)===coalescingRecord.body?
        deferred.event.input_part?deferred.event:{...event,text:deferred.event.text}:event);
    }
    function rememberCoalescingRecord(event,body,ts,matched,appended,recent){
      if(providerLabel!=='Antigravity'||!body||!Number.isFinite(ts))return;
      if(!appended&&!recent)return;
      const receipt=matched[0];
      if(!appended&&matched.length===1&&body!==receiptBody(receipt)){
        const parse=root.OrreryConversationReply?.parse;
        const sent=parse?.(receiptBody(receipt)),record=parse?.(body);
        if(!sameReference(sent,record)||sent.reply!==record.reply)return;
      }
      coalescingRecord={key:recordKey(event),body,ts,at:matched.at(-1).at};
    }
    // The record of a send can arrive before its receipt. It takes the place of
    // the sending row at once; showing both would draw the prompt twice.
    function landEarlyRecords(additions,origins){
      const landings=[];
      for(const original of sending.size?additions:[]){
        const event=receiptEvent(original);
        if(event.role!=='user'||event.kind!=='text'||event.truncated||event.input_part)continue;
        const key=recordKey(event),text=normalizePrompt(event.text),ts=Date.parse(event.ts);
        // Some records carry whole seconds; a peer's clock is not comparable.
        const sameTime=item=>!Number.isFinite(ts)||getContext()?.isRemote===true||ts>=Math.floor(item.at/1000)*1000&&(ts>=item.at||ts%1000===0);
        const item=[...sending.values()].find(item=>item.matchable&&!item.recorded&&!item.known.has(key)&&sameTime(item)&&
          ([text,imagePromptText(event)].includes(normalizePrompt(item.raw))||root.OrreryConversationReply?.matches?.(item.raw,event.text)));
        const record=item&&rawRows().find(row=>row.dataset.eventId===event.id);
        if(!record)continue;
        item.recorded=key;
        const row=[...pendingEl.children].find(row=>row.dataset.submissionId===item.id);
        if(item.notes)carryCrops(row,record);
        landings.push([record,origins.get(row)]);
      }
      if(landings.length)renderSubmissions({preserve:false});
      return landings;
    }
    function reconcileSubmissions(incoming,direction,sequence,replayed=null,origins=null,ack=null){
      const landings=[];
      if(coalescingRecord&&Date.now()-coalescingRecord.at>COALESCING_MS)coalescingRecord=null;
      if(!submissions.length&&!coalescingRecord&&
        !(sending.size&&(providerLabel==='Antigravity'||incoming.some(event=>event.kind==='queue_enqueue'||event.kind==='queue_withdraw'))))return landings;
      let repairedRows=false;
      // A cursor page is append-only: a record it returns at a cursor is new
      // to this reader even when the poll that carried it began before Enter.
      // A snapshot repeats its whole window, so the same whole-second
      // timestamp there may still name a record written before the send.
      const appendOnly=mode==='cursor';
      // Peer timestamps use another machine's clock. For unseen records
      // from a newer read begun after send, use read order as evidence.
      const remoteRead=direction==='newer'&&getContext()?.isRemote===true;
      const order=new Map(incoming.map((event,index)=>[recordKey(event),index]));
      const confirmedIndex=order.get(coalescingRecord?.key),confirmedAt=coalescingRecord?.at;
      const canCompete=(key,index,candidateIndex)=>!replayed?.has(key)||(candidateIndex??Infinity)<index;
      for(const [index,original] of incoming.entries()){
        let event=receiptEvent(original);
        if(event.input_part&&!event.input_text)continue;
        const key=recordKey(event),body=event.input_part?lineText(event.input_text):coalescingText(event),ts=Date.parse(event.ts);
        if(event.kind==='queue_enqueue'||event.kind==='queue_withdraw'){
          if(direction!=='older'&&!replayed?.has(key)&&Number.isFinite(ts)){
            const text=normalizePrompt(event.text);
            const items=[...submissions,...sending.values()].filter(item=>!item.withdrawn);
            const sameText=item=>item.matchable&&(item.text??normalizePrompt(item.raw))===text;
            if(event.kind==='queue_enqueue'){
              const item=items.find(item=>item.queuedAt===undefined&&!item.known.has(key)&&ts>=item.at&&sameText(item));
              if(item)item.queuedAt=ts;
            }else{
              const queued=items.filter(item=>item.queuedAt!==undefined&&ts>=item.queuedAt);
              // Claude logs one pop per edited prompt, or a contentless popAll.
              const withdrawn=event.text?queued.filter(sameText).slice(0,1):queued;
              for(const item of withdrawn)item.withdrawn=true;
            }
          }
          continue;
        }
        const candidateIndex=coalescingRecord&&order.get(coalescingRecord.key);
        // A recovery page can reveal a previously hidden user row before the
        // candidate. Only an already seen row before it is safe to ignore.
        if(coalescingRecord&&direction!=='older'&&event.role==='user'&&key!==coalescingRecord.key
            &&canCompete(key,index,candidateIndex)
            &&ts>=coalescingRecord.ts)coalescingRecord=null;
        let appended=[];
        if(coalescingRecord?.key===key&&direction!=='older'&&coalescingRecord.body!==body){
          const previous=coalescingRecord;
          // A revision seen before its send (or with a different body) must
          // stay ineligible when history repeats it later.
          coalescingRecord=null;
          const tail=appendedText(previous,body,ts,direction);
          const competing=incoming.some((other,otherIndex)=>{
            if(other.role!=='user'||event.input_part&&inputKey(other)===inputKey(event))return false;
            const otherKey=recordKey(other);
            return otherKey!==key&&canCompete(otherKey,otherIndex,index)&&Date.parse(other.ts)>=previous.ts;
          });
          if(tail&&!competing){
            const deferred=previous.deferred;
            if(deferred){
              if(deferred.event.text===event.text){
                if(sending.has(deferred.attemptId))coalescingRecord=previous;
                else{
                  appended=appendedSubmissions(previous,tail,deferred.sequence);
                  if(appended.length!==1||appended[0].attemptId!==deferred.attemptId)appended=[];
                }
              }
            }else{
              appended=appendedSubmissions(previous,tail,sequence);
              if(!appended.length)coalescingRecord=deferAppend(previous,tail,event,sequence);
            }
          }
        }
        const held=ack?.heldImage?.key===key;
        // A send made before the roster shows the agent at work has no queue mark. Antigravity
        // records a send before answering it: a turn that goes on without that record holds it.
        if(providerLabel==='Antigravity'&&event.role==='assistant'&&direction!=='older'&&!replayed?.has(key)){
          for(const item of [...submissions,...sending.values()])if(sequence>=item.nextRead)item.overtaken=true;
        }
        if(event.role!=='user'||event.kind!=='text'&&!event.queued_notice&&!event.input_text
            ||matchedSubmissions.has(key)&&!appended.length&&!held)continue;
        const text=normalizePrompt(event.text),imageText=imagePromptText(event);
        const fraction=/\.(\d+)(?:Z|[+-]\d\d:\d\d)$/.exec(event.ts||'');
        const secondsOnly=!fraction||!/[1-9]/.test(fraction[1]);
        const coarseSameSecond=item=>secondsOnly&&Number.isFinite(ts)&&ts===Math.floor(item.at/1000)*1000;
        // Claude can timestamp an appended attachment slightly before the
        // enqueue. Only a matching, observed enqueue permits this clock skew.
        const nearEnqueue=item=>appendOnly&&event.queue_attachment&&!event.truncated&&
          ts>=item.queuedAt-1000&&ts<=item.queuedAt&&(item.text===text||item.text===imageText);
        // Carry this exclusion into send confirmation if it is still pending.
        // Becoming visible cannot make an earlier row evidence of a later send.
        if(confirmedIndex!==undefined&&index<confirmedIndex){
          for(const item of [...submissions,...sending.values()]){
            if(item.at>confirmedAt&&coarseSameSecond(item))item.known.add(key);
          }
        }
        for(const item of submissions){
          const sameSecond=coarseSameSecond(item);
          // A response begun before this send cannot later promote its old
          // user IDs just because Hermes repeats them in a newer snapshot.
          if(direction==='older')item.known.add(key);
          else if(sequence<item.nextRead&&!item.known.has(key)){
            if(sameSecond&&!appendOnly){
              item.uncertain.add(key);
              if(item.text===text||item.text===imageText||event.truncated&&text.length>=256&&item.text.startsWith(text))item.unmatched=true;
            }else if(!(Number.isFinite(ts)&&(ts>=item.at||appendOnly&&sameSecond||nearEnqueue(item))))item.known.add(key);
          }
        }
        if(direction==='older')continue;
        const repair=repaired=>{
          const row=rawRows().find(node=>node.dataset.eventId===event.id);
          if(events.has(event.id)){retainedBytes+=byteSize(repaired)-byteSize(events.get(event.id));events.set(event.id,repaired);}
          if(row){keepReaderFocus(row);row.replaceWith(draw(repaired));repairedRows=true;}
          event=repaired;
        };
        const unseen=item=>!item.withdrawn&&!item.known.has(key)&&!item.uncertain.has(key);
        const eligible=submissions.filter(item=>{
          if(!unseen(item))return false;
          if(remoteRead&&sequence>=item.nextRead)return true;
          if(!Number.isFinite(ts))return sequence>=item.nextRead&&direction==='newer';
          if(ts>=item.at)return true;
          return nearEnqueue(item)||coarseSameSecond(item)&&(appendOnly||sequence>=item.nextRead);
        });
        let candidates=event.kind==='text'?eligible.filter(item=>item.matchable&&!event.truncated&&item.text===text):[];
        if(!candidates.length&&event.kind==='text'&&!event.truncated&&text.startsWith('$'))
          candidates=eligible.filter(item=>item.matchable&&root.OrreryConversationMarkdown?.skillEcho?.(item.text,providerLabel)===text);
        // Prefer a literal exact match before trying a known attachment wrapper.
        if(!candidates.length&&event.kind==='text'&&imageText!==text)candidates=eligible.filter(item=>item.matchable&&!event.truncated&&item.text===imageText);
        // A quoted send is compared as a reference: the header timestamp is
        // not part of the send's identity (Antigravity rewrites it).  Only a
        // complete record can use this structural comparison; a truncated
        // reply keeps the existing length and ambiguity guards below.
        const referenceMatch=item=>item.raw&&root.OrreryConversationReply?.matches?.(item.raw,event.text);
        if(!candidates.length&&event.kind==='text'&&!event.truncated){
          candidates=eligible.filter(item=>item.matchable&&referenceMatch(item));
        }
        if(!candidates.length&&event.truncated&&text.length>=256){
          candidates=eligible.filter(item=>item.text.startsWith(text));
          // A shared prefix cannot distinguish two different pending prompts.
          if(candidates.some(item=>item.text!==candidates[0].text||item.length!==candidates[0].length))candidates=[];
          // A long quotation is not evidence of the reply. Apply the same
          // prefix-length floor to the reply itself for recorded references.
          if(candidates.some(item=>root.OrreryConversationReply?.parse?.(item.raw))){
            const reference=root.OrreryConversationReply.parse(event.text);
            if(!reference||normalizePrompt(reference.reply).length<256)candidates=[];
          }
        }
        if(!candidates.length){
          const recovery=recoverQueuedPrompt(event,eligible,ts);
          if(recovery){repair(recovery.event);candidates=[recovery.receipt];}
        }
        const isRecent=item=>(ts>=item.at||coarseSameSecond(item))&&ts-item.at<=COALESCING_MS;
        const group=!appended.length&&!candidates.length&&(held||!replayed?.has(key))&&joinedImages(event,eligible,sequence,key,ts);
        // A record can precede the final acknowledgement. Only that attempt may reuse it.
        if(held&&(!group||ack.heldImage.ts!==ts||ack.heldImage.first!==group[0].order||ack.order!==group.at(-1).order))continue;
        if(group&&group.at(-1).sending){
          group.at(-1).heldImage={key,ts,first:group[0].order};
          matchedSubmissions.add(key);
          continue;
        }
        const canJoin=item=>unseen(item)&&(ts>=item.at||sequence>=item.nextRead);
        const recent=item=>waitsInQueue(item)||isRecent(item);
        const whole=!appended.length&&event.input_text?inputSubmissions(event,eligible,recent,canJoin):[];
        if(event.input_part&&!whole.length&&!appended.length)continue;
        // The person sent the line that looks like a notice, so it is not one for the agent.
        if(whole.length&&event.kind==='mail'&&!event.input_part)
          repair({...event,kind:'text',text:event.input_text,mail:undefined,queued_notice:undefined,input_text:undefined});
        const matched=appended.length?appended:whole.length?whole:candidates.length?[candidates[0]]:group||
          coalescedSubmissions(body,eligible,recent,canJoin);
        if(matched.length){
          const receipt=matched[0];
          let record=rawRows().find(row=>row.dataset.eventId===event.id||
            event.queue_fallback&&events.get(row.dataset.eventId)?.queue_delivery===event.queue_delivery);
          if(appended.length&&events.has(event.id)&&events.get(event.id).text!==event.text){
            retainedBytes+=byteSize(event)-byteSize(events.get(event.id));events.set(event.id,event);
            if(record){keepReaderFocus(record);const updated=draw(event);record.replaceWith(updated);record=updated;repairedRows=true;}
          }
          rememberCoalescingRecord(event,whole.length?'':body,ts,matched,appended.length,isRecent(receipt));
          const pending=[...pendingEl.children].find(row=>row.dataset.submissionId===receipt.id);
          const flight=pending&&(origins?origins.get(pending):motion?.promptPosition(pending));
          if(receipt.notes)carryCrops(pending,record);
          if(record&&flight)landings.push([record,flight]);
          if(receipt.broadcastCount>1){
            broadcasted.set(key,receipt.broadcastCount);
            showRecordedBroadcast(record,receipt.broadcastCount);
          }
          // A later complete record makes older, incompatible receipts
          // dismissible. Keep them eligible for a delayed exact record.
          if(!event.truncated&&Number.isFinite(ts)){
            for(const item of eligible){
              if(item.at<receipt.at&&item.at<ts
                  &&!(item.matchable&&(item.text===text||item.text===imageText||referenceMatch(item))))item.unmatched=true;
            }
          }
          const consumed=new Set(matched);
          submissions=submissions.filter(item=>!consumed.has(item));matchedSubmissions.add(key);
        }else if(eligible.length&&event.kind==='text'&&!event.input_part){
          // A new user record exists, but we cannot assert which send it is.
          // Keep the receipt without claiming that no record has arrived.
          eligible[0].unmatched=true;
          // A later attachment or text block can carry the matching text, and a
          // record standing in for a newer send still has to meet its receipt.
          // So does one that Antigravity ends with a send not accepted yet.
          const endsWith=item=>{
            const raw=receiptBody(item);
            if(providerLabel!=='Antigravity'||!raw)return false;
            if(body.endsWith('\n'+raw))return true;
            const edge=raw.startsWith('Reference: ')?body.lastIndexOf('\nReference: '):-1;
            if(edge<0)return false;
            const tail=body.slice(edge+1);
            return recordedReference(raw,tail)===tail;
          };
          if(!event.queue_delivery&&![...sending.values()].some(item=>item.recorded===key||endsWith(item)))matchedSubmissions.add(key);
        }
      }
      if(repairedRows)updateReferenceCards();
      renderSubmissions({preserve:false});
      return landings;
    }
    function viewport(){
      if(!opened||!enabled||!presented)return;
      const view=root.visualViewport;
      screen.style.setProperty('--conversation-viewport-height',(view?view.height:root.innerHeight)+'px');
      screen.style.setProperty('--conversation-viewport-top',(view?view.offsetTop:0)+'px');
    }
    listen(root.visualViewport,'resize',viewport);
    listen(root.visualViewport,'scroll',viewport);
    function expand(value){
      fullWidth=value;screen.classList.toggle('conversation-full',value);
      paintControls();onState();onCoverageChange?.();
    }
    function paintControls(){
      toggle.setAttribute('aria-pressed',String(opened));
      toggle.title=opened?'Close Reader':'Reader';toggle.setAttribute('aria-label',toggle.title);
      expandButton.hidden=!opened||!presented;
      expandButton.setAttribute('aria-pressed',String(fullWidth));
      expandButton.title=fullWidth?'Restore side panel':'Full width';expandButton.setAttribute('aria-label',expandButton.title);
      paintStatus();
      paintActivity();
    }
    // PDF notes belong to this conversation's terminal while its page is in view.
    function capturePdfEditOwner(){
      const owner=getContext()||{},name=agent,key=contextKey,pane=owner.terminalPaneId;
      if(!opened||!presented||document.hidden||!name||!key||owner.name!==name||
         owner.isRemote===true&&!canStagePdfRegions(name)||typeof pane!=='string'||!pane||fingerprint(owner)!==key)return null;
      return ()=>{
        const current=getContext()||{};
        return opened&&presented&&!document.hidden&&agent===name&&current.name===name&&current.isRemote===owner.isRemote&&
          (contextKey===key&&current.terminalPaneId===pane&&fingerprint(current)===key||
            contextKey!==key&&!!mailOwner(owner)&&mailOwner(owner)===mailOwner(current)&&canPin());
      };
    }
    // A model switch recreates tmux and the recording, but keeps the Mail identity.
    let documentOwner=null;
    const missing=c=>!c.program&&!c.history_binding&&!c.isRemote;
    const mailOwner=c=>c.mail_instance_id&&(c.mail_agent_id??c.agent_id)?[c.mail_instance_id,c.mail_agent_id??c.agent_id].join(':'):null;
    function canPin(){
      if(!documentOwner)return !root.pinDeck?.windowOwner?.()?.pendingOwner?.();
      const current=getContext()||{};
      return !missing(current)&&!current.switching&&!carried&&!(last.failed&&!events.size)&&
        (documentOwner.mail?mailOwner(current)===documentOwner.mail:
          !mailOwner(current)&&!documentOwner.changed&&documentOwner.key===fingerprint(current)&&
          !!documentOwner.pane&&documentOwner.pane===root.pinDeck?.windowOwner?.());
    }
    function checkDocument(current,binding){
      const local=root.pinDeck?.windowOwner?.();
      const owner=documentOwner||local?.draft&&local.owner;
      if(!owner||current.name!==owner.name)return;
      const {mail,record,pane}=owner,next=mailOwner(current);
      if(mail){if(next&&mail!==next)preview.close();return;}
      if(pane!==local||missing(current))return;
      if(current.created!==owner.created||binding!==undefined&&record!==binding)owner.changed=true;
      if(!owner.changed&&next&&pane&&record&&record===binding){
        owner.mail=next;root.pinDeck.refresh();
      }
    }
    const filePin=leaveRecord||!root.OrreryIcons?.markup('pin')?null:root.OrreryConversationFilePin?.mount({
      scroll,source,listen,events:()=>events.values(),open:(ref,event)=>preview.open(ref,{record:event}),
      current(){
        const current=getContext()||{};
        return opened&&presented&&!record&&!carried&&!current.isRemote&&!current.switching&&
          fingerprint(current)===contextKey&&agent;
      },
    });
    let beforePreview;
    const preview=root.OrreryConversationPreview?.mount({host:el('.conversation-preview'),source,
      onFilePin:filePin?.preview,
      onBeforeOpen:()=>{
        if(!beforePreview){
          remember(true);
          beforePreview={fullWidth,contextKey,position:lastPosition,scrollAt:lastUserScrollAt};
        }
        const mail=mailOwner(boundContext),pane=root.pinDeck?.windowOwner?.();
        const record=mode==='snapshot'?'snapshot':last.bindingId;
        documentOwner=pane?.draft&&pane.owner||{name:agent,mail,key:mail||contextKey,pane,created:boundContext.created,record};
        if(!mail&&pane&&!pane.draft){
          const owner=pane.owner=documentOwner;
          pane.pendingOwner=()=>!!pane.draft&&!owner.mail&&(owner.changed||!!mailOwner(getContext()||{}));
        }
        layoutChanged();
      },
      onClose:visual=>{
        filePin?.cancel();documentOwner=null;
        const prior=beforePreview;beforePreview=null;
        if(visual&&opened&&prior&&prior.contextKey===contextKey){
          if(!prior.fullWidth)expand(false);
          if(prior.scrollAt===lastUserScrollAt){
            lastPosition=prior.position;restoreReading(true);
          }
        }
        layoutChanged();
      },onActivate:()=>{expand(true);root.pinDeck?.place();},mutate:changeTail,
      capturePdfEditOwner,openPdfUrl:openExternalUrl,conversationKey:()=>contextKey,
      captureMailOwner(){
        const owner=documentOwner;
        return ()=>!!owner?.mail&&owner===documentOwner&&mailOwner(getContext()||{})===owner.mail&&canPin();
      },
      canStagePdfRegions:()=>canStagePdfRegions(agent),quoteFile:quotes.showFile,
      isRemoteContext:()=>Boolean(getContext()?.isRemote),
      findShownPdf(location){
        for(const record of events.values())for(const ref of record.references||[])if(ref.pdf_location===location)return {ref,record};
        return null;
      },
      canAddDocumentNotes:()=>canAddDocumentNotes(agent),
      onDocumentReference:onReference?(value,clearSelection,options)=>{
        if(!documentOwner||!canPin())return false;
        const owner=agent,key=contextKey,pdfViewIsCurrent=options?.pdfViewIsCurrent;
        const isCurrent=()=>fingerprint(getContext()||{})===key&&
          (pdfViewIsCurrent===undefined||typeof pdfViewIsCurrent==='function'&&pdfViewIsCurrent());
        return onReference({...value,agent:owner,kind:'document',isCurrent},()=>{
          clearSelection();
          if(!options?.append){onActivate();preview.close();}
        },options);
      }:null,
      onReference:onReference?(ref,label,record)=>{
        let event;
        if(ref.origin)event=ref.origin;
        else if(ref.kind==='image'&&ref.target){
          // A reopened inline image belongs to the row read for the pin.
          const holds=row=>row?.markdown_images?.some(image=>image.id===ref.id);
          if(!holds(record))return;
          event=events.get(record.id)||record;
          if(!holds(event))return;
        }else{
          const holds=event=>event?.step?.image?.id===ref.id||event?.references?.some(value=>value.id===ref.id);
          event=[...events.values()].find(holds)||holds(record)&&(events.get(record.id)||record);
        }
        if(event)reference(event,label,'file',()=>preview.closeAfterReply());
      }:null});
    listen(root,'oc:pin-open',async event=>{
      const {note}=event.detail;
      if(!opened||!presented||note.agent!==agent||!preview||!note.isCurrent())return;
      const key=contextKey;
      await preview.open(note.pinSource);
      if(!opened||contextKey!==key||!note.isCurrent())return;
      if(note.mark)note.mark.key=JSON.stringify([fileKey(),note.path]);
      const found=note.imageRegionProof?root.OrreryImageRegionNote.openNote(note.imageRegionProof):
        note.pdfRegionProof?await root.OrreryPdfRegionNote.openNote(note.pdfRegionProof):root.OrreryQuoteBox.open(note.mark);
      if(!found)root.showToast?.('Reopen the document and check this note.',true);
    });
    const stopPathLinks=root.OrreryConversationMarkdown?.observePaths?.(panel,source);
    let enabled=false,opened=false,automaticOpening=false,agent='',generation=0,controller=null,timer=0,busy=false,sessionReloadAttempted=false,invalidCursor=null;
    let before=null,after=null,hasOlder=false,limited=false,mode='',newCount=0,events=new Map();
    let presented=true,lastPosition=null,lastWidth=0,lastHeight=0,lastFocused=null;
    let pendingPosition=null;
    let layoutTimer=0,layoutFrame=0,layoutPending=false,restoring=false,userScrolling=false,layoutStarted=0,lastUserScrollAt=0,layoutScroll=null;
    panel.dataset.conversationLayout="idle";
    const label=()=>boundContext.recordAgent||agent;
    let record=null,finder=null,detached=false,landing=null; // A window opened around an older message: newer pages are read as the person scrolls down.
    let contextKey='',boundContext={},paused=false,retainedBytes=0,providerLabel='Codex',followPending=false,jumpTimer=0;
    let liveRow=null,liveSample=null,consumedLiveId=null,seenLiveText='',revealedLiveText='',lastReplyPoll=null;
    const assistantText=event=>event.role==='assistant'&&event.kind==='text'&&event.variant!=='update';
    const liveMatches=(event,sample)=>assistantText(event)&&
      event.text.replace(/\s+/gu,' ').trim().startsWith(sample.text.replace(/\s+/gu,' ').trim());
    const stepView=root.OrreryConversationSteps?.mount({host:eventsEl,
      mutate:fn=>changeTail(fn,false),onFocusLost:()=>scroll.focus({preventScroll:true}),
      previewImage:preview?ref=>preview.open(ref):null,
      readDiff:(ref,options)=>source.stepDiff(ref,options),
      readCommand:(ref,options)=>source.stepCommand(ref,options)});
    const byteSize=event=>new TextEncoder().encode(JSON.stringify(event)).byteLength;
    const fingerprint=root.OrreryConversationSource.bindingIdentity;
    const expandedNotes=new Set();
    function followingTail(){
      // Reflow can clamp scrollTop even when nobody scrolled. Keep the last
      // settled tail position until input moves the Reader away from it.
      return !paused&&!motion?.followingReply()&&lastPosition?.bottom===true&&
        (!userScrolling||performance.now()-lastUserScrollAt>=300);
    }
    // Scrolling up leaves the end, even when the reader stops close to it.
    let leftEnd=false,downKey=false,markTop=0,markHeight=0;
    const endGap=()=>scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop;
    const markPlace=()=>{markTop=scroll.scrollTop;markHeight=scroll.scrollHeight;};
    // Counts what the reader has scrolled since the last mark. Text added above
    // moves the position down as well, but it makes the conversation longer.
    // Chrome can end the scroll of a down key a few pixels higher when the rows
    // were replaced meanwhile. The reader did not scroll up then.
    function noteMove(){
      const moved=scroll.scrollTop-markTop,longer=scroll.scrollHeight>markHeight;markPlace();
      if(endGap()<=1||userScrolling&&moved>0&&!longer)leftEnd=false;
      else if(userScrolling&&moved<0&&!downKey)leftEnd=true;
    }
    function nearBottom(keepFollow=false){
      if(keepFollow&&followingTail())return true;
      noteMove();
      return endGap()<45&&!leftEnd;
    }
    function pinFollowingTail(){
      if(!opened||!presented||!followingTail())return;
      const height=scroll.scrollHeight;
      if(height-scroll.clientHeight-scroll.scrollTop<=1)return;
      scroll.scrollTop=height;position();
    }
    function position(){
      const bottom=el('.conversation-bottom'),gap=endGap();
      // Hiding Latest removes its room below the text, and that moves a reader close to the end all
      // the way there. It stays for one who left the end, also when the emptied composer brings it closer.
      const atBottom=gap<45&&!(gap>1&&leftEnd&&!bottom.hidden)||motion?.followingReply();
      if(atBottom)newCount=0;
      bottom.hidden=!events.size||atBottom&&!paused;
      markPlace(); // What changed until now, the room for Latest included, is not a move of the reader.
      latest.title=paused&&!detached?'Latest · resume':newCount?'Latest · '+newCount+' new messages':'Latest';
      latest.setAttribute('aria-label',latest.title);
      paintStatus();
    }
    function paintStatus(){
      const focused=document.activeElement;
      toolbar.hidden=!status.textContent&&retry.hidden;
      modeInfo.hidden=!opened||!modeInfo.title;
      if(finder){
        finder.box.hidden=!opened;
        const tray=noticeControl.closest('.oc-tray'),host=tray||(notices.parentElement===noticeControl.parentElement?notices:noticeControl);
        if(!presented)finder.box.remove();else if(!leaveRecord&&host.parentElement&&finder.box.nextElementSibling!==host)host.before(finder.box);
        // One field in the header: while an ended conversation is open, its own.
        finder.box.classList.toggle('covered',Boolean(record));
        if(record&&presented&&finder.box.previousElementSibling!==record.view.findBox)finder.box.before(record.view.findBox);
      }
      notices.hidden=!presented||!opened&&!noticeTemporary||toolbar.hidden&&modeInfo.hidden;
      if(!presented){closeNotice();notices.remove();return;}
      if(noticeControl.parentElement&&(notices.parentElement!==noticeControl.parentElement||notices.nextElementSibling!==noticeControl))noticeControl.before(notices);
      const full=[...new Set([noticeOverlay?.text,noticeState.text,modeInfo.title].filter(Boolean))].join('\n\n');
      noticeToggle.title=full;noticeToggle.setAttribute('aria-label',full+(retry.hidden?'':' · Retry available'));
      menuCopy.textContent=full;
      if(focused===menuRetry&&retry.hidden&&opened)scroll.focus({preventScroll:true});
      menuRetry.hidden=retry.hidden;
      if(!noticeMenu.hidden&&(notices.hidden||!menuAnchor?.getClientRects().length))closeNotice();
      if([modeInfo,noticeToggle].includes(focused)&&!focused.getClientRects().length&&opened){
        (noticeToggle.getClientRects().length?noticeToggle:scroll).focus({preventScroll:true});
      }
    }
    function closeNotice({focus=false}={}){
      if(noticeMenu.hidden)return;
      const owned=noticeMenu.contains(document.activeElement),anchor=menuAnchor;
      noticeMenu.hidden=true;menuAnchor=null;
      if(closeActiveNotice===closeNotice)closeActiveNotice=null;
      for(const button of [noticeToggle,modeInfo])button.setAttribute('aria-expanded','false');
      const target=[anchor,noticeToggle,modeInfo,scroll].find(e=>e?.getClientRects().length)||scroll;
      // A parked reader cannot focus yet. Retain a reader target rather than
      // its hidden menu control so relocate can restore it once visible.
      if(owned||noticeMenu.contains(lastFocused))lastFocused=target;
      if((focus||owned)&&opened&&presented)target.focus({preventScroll:true});
    }
    function openNotice(anchor){
      if(!noticeMenu.hidden){closeNotice({focus:true});return;}
      if(closeActiveNotice&&closeActiveNotice!==closeNotice)closeActiveNotice();
      closeActiveNotice=closeNotice;
      menuAnchor=anchor;noticeMenu.hidden=false;anchor.setAttribute('aria-expanded','true');
      const r=anchor.getBoundingClientRect(),box=noticeMenu.getBoundingClientRect();
      noticeMenu.style.left=Math.max(8,Math.min(r.right-box.width,root.innerWidth-box.width-8))+'px';
      noticeMenu.style.top=Math.max(8,Math.min(r.bottom+6,root.innerHeight-box.height-8))+'px';
      (menuRetry.hidden?noticeMenu:menuRetry).focus({preventScroll:true});
    }
    function paintMessage(){
      const value=noticeOverlay||noticeState;noticeTemporary=Boolean(noticeOverlay);
      status.textContent=value.text;status.title=value.text;toolbar.title=value.text;statusLabel.textContent=value.label;paintStatus();
    }
    function endTemporary(){clearTimeout(noticeTimer);noticeTimer=0;noticeOverlay=null;paintMessage();}
    function message(text,label=text,temporary=false){
      if(temporary){clearTimeout(noticeTimer);noticeOverlay={text,label};noticeTimer=setTimeout(endTemporary,5000);}
      else noticeState={text,label};
      paintMessage();
    }
    function modeMessage(text){if(!text&&document.activeElement===modeInfo&&opened)scroll.focus({preventScroll:true});modeInfo.title=text;modeInfo.setAttribute('aria-label',text);paintStatus();}
    function resetReplyMotion(){lastReplyPoll=null;motion?.stop();}
    function stop(keepFollow=false){stopTailRelease();resetReplyMotion();clearReferenceFlash();referenceJump=null;clearTimeout(timer);clearTimeout(jumpTimer);timer=jumpTimer=0;sessionReloadAttempted=false;endTemporary();if(controller)controller.abort();controller=null;generation++;busy=holding=false;cancelEarlier();if(!keepFollow)followPending=false;}
    function clear({keepSubmissions=false,keepReading=true,keepPreview=false}={}){
      unconfirmed='';
      filePin?.bind();
      pendingPosition=keepReading?(events.size?readingPosition():pendingPosition):null;
      stopTailRelease();
      if(keepPreview)preview?.syncInline([],events);
      else{preview?.close();preview?.resetInline();}
      closeNotice();noticeState={text:'',label:''};endTemporary();tablePositions.clear();toolGroups=[];toolGroupFor.clear();shellRows.clear();stepView?.reset();if(!keepSubmissions)clearSubmissions();lastPosition=null;layoutScroll=null;clearTimeout(jumpTimer);jumpTimer=0;events.clear();keepReaderFocus(eventsEl);eventsEl.replaceChildren();motion?.stopReply();liveRow=null;liveSample=null;heldTail=null;tailRoom.hidden=true;seenLiveText=revealedLiveText='';before=after=invalidCursor=null;last.bindingId=null;hasOlder=false;limited=false;newCount=0;mode='';modeMessage('');paused=detached=false;followPending=false;retainedBytes=0;earlier.hidden=true;retry.hidden=true;empty.hidden=false;empty.textContent='Loading conversation…';position();
    }
    const tableKey=(article,index)=>JSON.stringify([article.dataset.eventId,index]);
    function saveTables(){
      if(tableMutating)return;
      for(const article of eventsEl.children)article.querySelectorAll('.conversation-table-scroll').forEach((table,index)=>{
        if(table.isConnected&&table.getClientRects().length)tablePositions.set(tableKey(article,index),table.scrollLeft);
      });
    }
    function restoreTables(){
      tableMutating=true;cancelAnimationFrame(tableFrame);
      const apply=()=>{for(const article of eventsEl.children)article.querySelectorAll('.conversation-table-scroll').forEach((table,index)=>{
        const key=tableKey(article,index);if(tablePositions.has(key))table.scrollLeft=tablePositions.get(key);
      });};
      apply();tableFrame=requestAnimationFrame(()=>{tableFrame=0;apply();tableMutating=false;});
    }
    function draw(event,reuse){
      const article=renderEvent?renderEvent(event,node):node(event,{article:reuse});
      stepRowContent.delete(article);
      motion?.enhanceCopies(article);
      article.querySelectorAll('.conversation-table-scroll').forEach((table,index)=>{
        table.addEventListener('scroll',()=>{
          if(!tableMutating&&table.isConnected&&table.getClientRects().length)tablePositions.set(tableKey(article,index),table.scrollLeft);
        },{passive:true});
      });
      return preview?preview.render(event,article):article;
    }
    // Keep message nodes in place so selections and previews survive polling.
    const rawRows=()=>[...eventsEl.children].filter(child=>child.dataset.eventId!==undefined);
    const visibleRows=()=>[...eventsEl.children,...pendingEl.children,activityEl].filter(child=>!child.hidden);
    const liveKey=JSON.stringify(['live']);
    const rowKey=child=>child===liveRow?liveKey:JSON.stringify(child.dataset.stepsGroup?['steps',child.dataset.stepsGroup]:child.dataset.inlineFor?['images',child.dataset.inlineFor]:child.dataset.toolGroup?['tools',child.dataset.toolGroup]:child.dataset.receiptKey?['receipt',child.dataset.receiptKey]:child===activityEl?['activity']:['event',child.dataset.eventId]);
    function setGroupOpen(group,open){
      saveTables();const top=group.button.getBoundingClientRect().top;
      group.open=open;group.button.setAttribute('aria-expanded',String(open));
      for(const row of group.rows){if(!open)keepReaderFocus(row);row.hidden=!open;}
      restoreTables();scroll.scrollTop+=group.button.getBoundingClientRect().top-top;
      position();remember(true);
    }
    // Where the agent went on with another model: a line above the first message on the new one.
    function markSwitches(){
      eventsEl.querySelectorAll(':scope>.conversation-switched').forEach(line=>line.remove());
      const list=[...events.values()],owner=event=>/^past\.([^.]+)\./.exec(event.id)?.[1]||'';
      if(!list.some(owner))return;
      const rows=new Map(rawRows().map(row=>[row.dataset.eventId,row]));
      const model=(from,step)=>{
        for(let at=from,own=owner(list[from]);list[at]&&owner(list[at])===own;at+=step)if(list[at].model)return list[at].model;
        return '';
      };
      list.forEach((event,index)=>{
        const row=rows.get(event.id);if(!row||!index||owner(list[index-1])===owner(event))return;
        const from=model(index-1,-1),known=model(index,1),to=known||(owner(event)?'':(getContext()||{}).model);
        if(!from||!to||!known&&to===from)return; // The list can still name the earlier model.
        const line=document.createElement('div');line.className='conversation-switched';line.textContent=from+' → '+to;row.before(line);
      });
    }
    function regroupTools(focused=toolGroups.find(group=>group.button===document.activeElement)){
      const rows=rawRows();
      const stepRows=stepView?.sync({events:[...events.values()],provider:providerLabel,mode,rows,
        context:getContext()||{},isVisible:opened&&presented&&!document.hidden})||new Set();
      const previous=toolGroups,used=new Set(),groups=[];let run=[];
      // Share the local clock for this update only, so later zone changes still apply.
      let clock;
      const time=date=>(clock??=new Intl.DateTimeFormat([],{hour:'2-digit',minute:'2-digit'})).format(date);
      const finish=()=>{
        if(!run.length)return;
        const matches=[...new Set(run.map(row=>toolGroupFor.get(row.dataset.eventId)).filter(Boolean))];
        let group=matches.find(value=>value===focused&&!used.has(value))||matches.find(value=>!used.has(value));
        const open=matches.some(value=>value.open);
        if(!group){
          const button=document.createElement('button');button.type='button';button.className='conversation-tool-group';
          button.dataset.toolGroup=String(++toolSerial);
          button.innerHTML='<span class="conversation-tool-arrow" aria-hidden="true">'+(root.OrreryIcons?.markup('chevron-right')||'▸')+'</span><span class="conversation-tool-count"></span><span class="conversation-tool-names"></span><span class="conversation-tool-times"></span>';
          group={button,open:false,rows:[]};
          button.addEventListener('click',()=>{clearTimeout(jumpTimer);setGroupOpen(group,!group.open);});
        }
        used.add(group);group.rows=run;group.open=open;
        const calls=run.map(row=>events.get(row.dataset.eventId)).filter(event=>event.kind==='tool');
        const counts=new Map();for(const event of calls)counts.set(event.text,(counts.get(event.text)||0)+1);
        const names=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0])).map(([name,count])=>(name||'Tool')+' ×'+count).join(', ');
        const count=calls.length||run.length,label=count+' '+(calls.length?'tool call':'tool result')+(count===1?'':'s');
        const dates=run.map(row=>new Date(events.get(row.dataset.eventId).ts)).filter(date=>Number.isFinite(date.getTime()));
        const times=dates.length?time(dates[0])+(dates.length>1?'–'+time(dates[dates.length-1]):''):'';
        const full=label+(names?' · '+names:'')+(dates.length?' · '+dates[0].toLocaleString()+(dates.length>1?' – '+dates[dates.length-1].toLocaleString():''):'');
        const button=group.button;button.title=full;button.setAttribute('aria-label',full);button.setAttribute('aria-expanded',String(open));
        // Unchanged text is left alone: a rewrite counts as a change to the row and redraws it.
        for(const [part,value] of [['count',label],['names',names?'· '+names:''],['times',times]]){
          const node=button.querySelector('.conversation-tool-'+part);if(node.textContent!==value)node.textContent=value;
        }
        if(button.nextElementSibling!==run[0])run[0].before(button);
        for(const row of run)if(row.hidden===open)row.hidden=!open;
        groups.push(group);run=[];
      };
      for(const row of rows){
        const event=events.get(row.dataset.eventId);
        if(event&&stepRows.has(event.id)){
          finish();
          let content=stepRowContent.get(row);
          if(!content){
            const first=row.firstElementChild,last=row.lastElementChild;
            content={files:!!(first?.classList.contains('conversation-byline')&&first.nextElementSibling===last&&
              last.classList.contains('conversation-files')),hidden:!row.querySelector('.conversation-files,.conversation-diff,.conversation-mail')};
            stepRowContent.set(row,content);
          }
          row.classList.toggle('conversation-step-record',true);
          row.classList.toggle('conversation-step-files',content.files);
          if(content.hidden)keepReaderFocus(row);
          if(row.hidden!==content.hidden)row.hidden=content.hidden;
          continue;
        }
        if(row.classList.contains('conversation-step-record'))row.classList.remove('conversation-step-record','conversation-step-files');
        if(event&&['tool','tool_result'].includes(event.kind)&&!event.mail?.length)run.push(row);
        else{finish();if(row.hidden)row.hidden=false;}
      }
      finish();
      for(const group of previous)if(!used.has(group)){keepReaderFocus(group.button);group.button.remove();}
      toolGroups=groups;toolGroupFor.clear();
      for(const group of groups)for(const row of group.rows)toolGroupFor.set(row.dataset.eventId,group);
      // Keep native IDs and nodes as siblings for cursors and reading anchors,
      // while adjacent shell records share one visible heading and boundary.
      let shellStart=null,compactDetail=null;
      const nextShellRows=new Map();
      for(const row of rows){
        const event=events.get(row.dataset.eventId),record=event?.role==='user'&&event.kind==='text'?
          root.OrreryConversationMarkdown?.commandRecord(event.text):null;
        if(providerLabel==='Claude'&&!event?.truncated&&(record?.compactArgs!==undefined||record?.compactOutput)){
          row.hidden=true;shellStart=null;
          if(compactDetail&&record.compactArgs?.trim()&&!compactDetail.querySelector('[data-compact-instructions]')){
            const instructions=document.createElement('span');instructions.dataset.compactInstructions='';
            instructions.textContent='Instructions: '+record.compactArgs+'\n\n';compactDetail.prepend(instructions);
          }
          continue;
        }
        compactDetail=event?.kind==='system'&&event.text==='Context compacted'?row.querySelector('.conversation-system-detail'):null;
        if(!record?.shell){shellStart=null;continue;}
        if(record.command!==null)shellStart=row;
        else if(shellStart){nextShellRows.set(shellStart,'conversation-shell-start');nextShellRows.set(row,'conversation-shell-continuation');}
      }
      for(const [row,cls] of shellRows)if(nextShellRows.get(row)!==cls&&row.parentElement===eventsEl)row.classList.remove(cls);
      for(const [row,cls] of nextShellRows)row.classList.toggle(cls,true);
      shellRows=nextShellRows;
      if(focused&&(document.activeElement===document.body||document.activeElement===scroll))(groups.includes(focused)?focused.button:scroll).focus({preventScroll:true});
      preview?.syncInline(rows,events);
      for(const heading of eventsEl.querySelectorAll(':scope > .conversation-steps')){
        let next=heading.nextElementSibling;
        while(next?.hidden)next=next.nextElementSibling;
        heading.classList.toggle('conversation-steps-with-files',!!next?.classList.contains('conversation-step-files'));
      }
    }
    function anchor(){
      const top=scroll.getBoundingClientRect().top;
      const rows=visibleRows(),index=rows.findIndex(child=>child.getBoundingClientRect().bottom>top),first=rows[index],next=rows[index+1];
      return first?{id:rowKey(first),offset:first.getBoundingClientRect().top-top,
        next:next?{id:rowKey(next),offset:next.getBoundingClientRect().top-top}:null}:null;
    }
    function restoreAnchor(saved,fallback){
      let target=saved&&visibleRows().find(child=>rowKey(child)===saved.id),offset=saved?.offset;
      // Rewrapping can make the former tail offset longer than the whole
      // event. Keep its next visible boundary instead of skipping past it.
      if(target&&offset<0&&-offset>=target.getBoundingClientRect().height&&saved.next){
        const next=visibleRows().find(child=>rowKey(child)===saved.next.id);
        if(next){target=next;offset=saved.next.offset;}
      }
      if(target)scroll.scrollTop+=target.getBoundingClientRect().top-scroll.getBoundingClientRect().top-offset;
      else scroll.scrollTop=fallback;
    }
    function textNodes(article){
      const walker=document.createTreeWalker(article,NodeFilter.SHOW_TEXT),nodes=[];
      while(walker.nextNode())if(!walker.currentNode.parentElement?.closest('.conversation-code-head,'+copyHolder))nodes.push(walker.currentNode);return nodes;
    }
    function remember(force=false,recordedOnly=false){
      if(!opened||!presented||!panel.isConnected||!scroll.getClientRects().length)return;
      const rect=screen.getBoundingClientRect();
      if(!force&&(layoutPending||restoring||rect.width!==lastWidth||rect.height!==lastHeight))return;
      if(nearBottom()){lastPosition={bottom:true};return;}
      const bounds=scroll.getBoundingClientRect(),top=bounds.top;
      const article=visibleRows().find(child=>(!recordedOnly||events.has(child.dataset.eventId))&&child.getBoundingClientRect().bottom>top+1);
      if(!article)return;
      const point=document.caretPositionFromPoint?.(bounds.left+parseFloat(getComputedStyle(scroll).paddingLeft)+2,top+2);
      let caret=point?{node:point.offsetNode,offset:point.offset}:null;
      if(!caret&&document.caretRangeFromPoint){const r=document.caretRangeFromPoint(bounds.left+20,top+2);if(r)caret={node:r.startContainer,offset:r.startOffset};}
      const nodes=textNodes(article);let offset=0,node=null,local=0;
      if(caret&&article.contains(caret.node)&&caret.node.nodeType===Node.TEXT_NODE){
        node=caret.node;local=Math.min(caret.offset,node.length);
        for(const value of nodes){if(value===node)break;offset+=value.length;}
        offset+=local;
      }else{
        // A padded message boundary: store its next text character, never a
        // distance from the end of the previous wrapping paragraph.
        node=nodes.find(value=>{const r=document.createRange();r.selectNodeContents(value);return r.getBoundingClientRect().bottom>top;})||nodes[0];
        if(node)for(const value of nodes){if(value===node)break;offset+=value.length;}
      }
      if(!node)return;
      const range=document.createRange();range.setStart(node,Math.min(local,node.length));range.setEnd(node,Math.min(local+1,node.length));
      const r=range.getBoundingClientRect();
      return lastPosition={id:rowKey(article),offset,atTextEnd:local===node.length,top:r.top-top,bottom:false,
        eventId:article.dataset.eventId};
    }
    function readingPosition(allowNonWheel=false){
      if((!allowNonWheel&&nearBottom(true))||nearBottom()||motion?.followingReply())return null;
      const saved=remember(true,true);
      if(!saved)return null;
      const {ts,role,kind,text}=events.get(saved.eventId);
      return {...saved,ts,role,kind,textHash:readingTextHash(text)};
    }
    function storedReading(){
      try{
        const value=JSON.parse(root.sessionStorage.getItem(RELOAD_POSITION_KEY+agent));
        return typeof value?.eventId==='string'&&Number.isSafeInteger(value.offset)&&value.offset>=0&&Number.isFinite(value.top)?value:null;
      }catch(_){return null;}
    }
    function storeReading(value){
      try{
        const key=RELOAD_POSITION_KEY+agent;
        if(value)root.sessionStorage.setItem(key,JSON.stringify(value));
        else root.sessionStorage.removeItem(key);
      }catch(_){}
    }
    function layoutScrollPosition(){
      return {top:scroll.scrollTop,height:scroll.scrollHeight,width:scroll.clientWidth,viewport:scroll.clientHeight};
    }
    function preservePendingScroll(){
      if(!layoutScroll)return false;
      const current=layoutScrollPosition();
      if(current.height!==layoutScroll.height||current.width!==layoutScroll.width||
         current.viewport!==layoutScroll.viewport||Math.abs(current.top-layoutScroll.top)<=1)return false;
      // A scroll with unchanged geometry after scheduling is a newer position,
      // not a rewrap or a size-induced clamp. Save it for subsequent restores.
      remember(true);userScrolling=false;
      return true;
    }
    function restoreReading(initial=false){
      if(!opened||!presented||!lastPosition||!scroll.getClientRects().length)return;
      if(motion?.followingReply()&&motion.keepReplyInView())return;
      // A person who is at the bottom right now is not asking for the old
      // reading anchor. A layout restore scheduled just before their last
      // wheel would otherwise pull them back up by the previous row.
      if(!initial&&nearBottom()){scroll.scrollTop=scroll.scrollHeight;remember(true);return;}
      if(!initial&&preservePendingScroll())return;
      // A wheel/touch/key around the restore owns the position; an old wheel
      // must not suppress the reading anchor five seconds later.
      if(userScrolling){
        const recent=lastUserScrollAt>=layoutStarted-300;userScrolling=false;
        if(recent&&!initial){remember(true);return;}
      }
      if(lastPosition.bottom){scroll.scrollTop=scroll.scrollHeight;return;}
      const article=visibleRows().find(child=>rowKey(child)===lastPosition.id);
      if(!article)return;
      let remaining=lastPosition.offset;
      for(const node of textNodes(article)){
        // Adjacent text nodes share a cumulative offset at their boundary.
        // Restore the same side: a body start must not become a label end.
        if(remaining>node.length||remaining===node.length&&!lastPosition.atTextEnd){remaining-=node.length;continue;}
        const range=document.createRange();range.setStart(node,remaining);range.setEnd(node,Math.min(remaining+1,node.length));
        const rect=range.getBoundingClientRect();if(rect.height)scroll.scrollTop+=rect.top-scroll.getBoundingClientRect().top-lastPosition.top;
        break;
      }
    }
    function layoutChanged(){
      if(!opened||!presented)return;
      root.pinDeck?.place();
      root.OrreryConversationMail?.layout?.(panel);
      if(layoutPending&&!restoring)preservePendingScroll();
      pinFollowingTail();
      layoutScroll=layoutScrollPosition();
      layoutPending=true;layoutStarted=performance.now();
      panel.dataset.conversationLayout='pending';
      clearTimeout(layoutTimer);cancelAnimationFrame(layoutFrame);
      layoutTimer=setTimeout(()=>{layoutTimer=0;layoutFrame=requestAnimationFrame(()=>{layoutFrame=requestAnimationFrame(()=>{
        layoutFrame=0;restoring=true;restoreReading();
        const r=screen.getBoundingClientRect();lastWidth=r.width;lastHeight=r.height;
        layoutFrame=requestAnimationFrame(()=>{
          layoutFrame=0;restoring=false;layoutPending=false;layoutScroll=null;
          // A layout completion signal lets callers wait for the restored
          // character rather than assuming a fixed animation-frame duration.
          panel.dataset.conversationLayoutMs=String(performance.now()-layoutStarted);
          panel.dataset.conversationLayout='settled';
        });
      });});},32);
    }
    function relocate(target,{visible=true,suspend=true,focus=false,noticeAnchor=toggle}={}){
      noticeControl=noticeAnchor;
      const changed=screen!==target||presented!==visible||panel.parentElement!==target;
      if(changed){
        saveTables();tableMutating=true;layoutPending=true;
        screen.classList.remove('conversation-open','conversation-full','conversation-reading','conversation-enabled','conversation-just-submitted');
        screen.style.removeProperty('--conversation-viewport-height');screen.style.removeProperty('--conversation-viewport-top');
        if(!visible&&presented&&suspend){
          if(root.fileTabs?.active&&preview?.selected)preview.close();
          quotes.releaseVoice();stop(true);
        }
        screen=target;presented=visible;
        if(panel.parentElement!==target)target.appendChild(panel);
      }
      panel.hidden=!opened||!presented;
      preview?.setVisible(opened&&presented&&!document.hidden,{covered:opened&&presented});
      paintControls();
      screen.classList.toggle('conversation-enabled',enabled);
      screen.classList.toggle('conversation-just-submitted',Boolean(flashTimer));
      screen.classList.toggle('conversation-open',opened&&presented);
      screen.classList.toggle('conversation-full',opened&&presented&&fullWidth);
      screen.classList.toggle('conversation-reading',Boolean(record)&&opened&&presented);
      if(screen.classList.contains('split-cell')&&!screen.classList.contains('focused'))motion?.finishRecorded();
      onCoverageChange?.();
      if(!presented||!opened)return;
      viewport();restoreTables();
      // Moving the panel between hosts resets scrollTop. Restore the saved
      // character before the first paint, so layout never samples that reset
      // as a recent user scroll. Later input still wins the normal reflow.
      if(changed)restoreReading(true);
      const rect=screen.getBoundingClientRect(),resized=rect.width!==lastWidth||rect.height!==lastHeight;
      if(changed||resized)layoutChanged();
      if(focus&&lastFocused&&(document.activeElement===document.body||noticeMenu.hidden&&noticeMenu.contains(document.activeElement))){
        lastFocused=[lastFocused,noticeToggle,modeInfo,scroll].find(e=>e?.isConnected&&e.getClientRects().length)||scroll;
        lastFocused.focus({preventScroll:true});layoutChanged();
      }
      if(followPending&&!busy){followPending=false;followSubmitted();}
      else if(changed&&!busy){if(!events.size)load();else plan();}
    }
    function trim(fromStart){
      const overLimit=()=>events.size>MAX_EVENTS||retainedBytes>MAX_BYTES;
      if(!overLimit())return false;
      // A whole page can fall out at once. Index its rows once, before removing any.
      const ids=[...events.keys()],rows=new Map(rawRows().map(row=>[row.dataset.eventId,row]));
      if(!fromStart)ids.reverse();
      for(const id of ids){
        retainedBytes-=byteSize(events.get(id));events.delete(id);
        const child=rows.get(id);
        if(child){keepReaderFocus(child);child.remove();}
        if(!overLimit())break;
      }
      if(!['fresh_tail','snapshot'].includes(mode)){
        const kept=[...events.values()];
        before=kept[0]?.cursor_before||before;
        if(!fromStart){after=kept[kept.length-1]?.cursor_after||after;paused=true;}
        hasOlder=true;
      }
      return true;
    }
    function humanBubble(article){
      article.classList.add('conversation-human');article.setAttribute('aria-label','You');article.title='You';
    }
    const referenceCards=new WeakMap();
    let referenceJump=null,referenceFlash=null,referenceTimer=0,initialRead=null;
    function clearReferenceFlash(){
      clearTimeout(referenceTimer);referenceFlash?.classList.remove('conversation-reference-target','conversation-find-landed');referenceFlash=null;
    }
    function referenceRow(id){
      const find=value=>eventsEl.querySelector('[data-event-id="'+CSS.escape(value)+'"]');
      let row=find(id);
      if(!row){
        const owner=[...events.values()].find(event=>Array.isArray(event.input_image_aliases)&&event.input_image_aliases.includes(id));
        if(owner)row=find(owner.id);
      }
      return row&&(!row.hidden||toolGroupFor.has(id))?row:null;
    }
    function canReadReference(ref){
      return hasOlder&&typeof before==='string'&&before!==ref.failedCursor&&events.size<MAX_EVENTS&&retainedBytes<MAX_BYTES;
    }
    function updateReferenceCards(){
      for(const button of panel.querySelectorAll('.conversation-reference-link')){
        const ref=referenceCards.get(button);
        if(!ref)continue;
        // Recorded ids are scoped to the source conversation.
        const available=ref.sameConversation&&Boolean(referenceRow(ref.id)||canReadReference(ref));
        button.setAttribute('aria-disabled',String(!available));
        button.title=ref.label+'\n'+ref.quote+(available?'':'\n\n'+missingReference);
        button.setAttribute('aria-label',available?'Jump to '+ref.label:ref.label+'. '+missingReference);
      }
    }
    async function previewSticker(session,ref,data){
      const current=getContext()||{};
      if(!preview||!opened||!presented||record||carried||current.isRemote||current.switching||
         agent!==session||current.name!==session||fingerprint(current)!==contextKey)return false;
      if(ref.id){
        for(const event of [...events.values()].reverse()){
          const chip=event.references?.find(item=>item.id===ref.id);
          if(chip){await preview.open(chip,{record:event});return true;}
        }
        return false;
      }
      await preview.open({...ref,localSticker:true},{saved:{data}});
      return true;
    }
    async function revealSticker({session,eventID,eventTime}){
      const token=generation;
      await initialRead;
      const current=()=>opened&&presented&&token===generation&&agent===session;
      if(!current()||referenceJump)return;
      const moment=eventID==='sticker:moment:v1';
      const at=moment?Date.parse(eventTime):null;
      if(eventID&&eventTime&&(!moment||Number.isFinite(at))){
        const found=await jumpReference(null,moment?{at}:{id:eventID,stickerTime:eventTime});
        if(found||!current())return found;
      }
      clearReferenceFlash();latest.click();
      return false;
    }
    // Native stickers without an explicit reference carry their display time.
    // Equal timestamps are common in second-resolution histories. Prefer the
    // last visible assistant message in recording order for that instant.
    function stickerRow(ref){
      let best=-Infinity,row=null;
      for(const event of [...events.values()].reverse()){
        if(event.role!=='assistant'||event.kind!=='text'||!event.id)continue;
        const time=Date.parse(event.ts);
        if(!Number.isFinite(time)||time>ref.at||time<=best)continue;
        const candidate=referenceRow(event.id);
        if(candidate?.dataset.eventId!==event.id)continue;
        best=time;row=candidate;ref.id=event.id;
      }
      return row;
    }
    async function jumpReference(button,ref){
      if(referenceJump||button?.getAttribute('aria-disabled')==='true')return;
      const token=generation,key=contextKey,cursors=new Set();
      const current=()=>token===generation&&opened&&presented&&fingerprint(getContext()||{})===key;
      if(!current())return;
      const action=button||ref;referenceJump=action;button?.setAttribute('aria-busy','true');
      try{
        const locate=()=>ref.at===undefined?referenceRow(ref.id):stickerRow(ref);
        let row=locate();
        while(!row&&canReadReference(ref)&&!cursors.has(before)&&cursors.size<MAX_EVENTS){
          cursors.add(before);
          const loaded=await loadEarlier();
          if(!current()||!loaded)return;
          row=locate();
        }
        if(!row){ref.failedCursor=before;return;}
        if(ref.stickerTime){
          // Record offsets can recur after an agent restarts. Do not follow
          // image aliases, a different recording or a non-assistant row.
          const event=events.get(ref.id);
          if(row.dataset.eventId!==ref.id||event?.role!=='assistant'||event.kind!=='text'||
             event.ts!==ref.stickerTime)return false;
        }
        const group=toolGroupFor.get(ref.id);
        if(group&&!group.open)setGroupOpen(group,true);
        userScroll();userScrolling=false;
        scroll.scrollTop+=row.getBoundingClientRect().top-scroll.getBoundingClientRect().top-22;
        row.tabIndex=-1;row.focus({preventScroll:true});
        position();remember(true);
        clearReferenceFlash();referenceFlash=row;row.classList.add('conversation-reference-target');
        referenceTimer=setTimeout(clearReferenceFlash,1550);
        return true;
      }finally{
        if(referenceJump===action)referenceJump=null;
        button?.removeAttribute('aria-busy');if(current())updateReferenceCards();
      }
    }
    // A line like a quoted message; its file name opens the path when available.
    function referenceLine(name,text,path){
      const line=document.createElement('div');line.className='conversation-reference-link';line.setAttribute('aria-disabled','true');line.title=path+'\n'+text;line.dataset.demoPathValue=path;
      const title=document.createElement('span');title.className='conversation-reference-name';title.dataset.demoPath='';
      const candidate=document.createElement('span');candidate.dataset.pathCandidate=path;candidate.dataset.pathLabel='true';candidate.dataset.demoPath='';candidate.textContent=name;
      title.append(candidate);
      const quote=document.createElement('span');quote.className='conversation-reference-quote';quote.textContent=text.trimStart().split('\n',1)[0].trimEnd();
      line.append(title,quote);return line;
    }
    function referenceCard(ref){
      if(ref.path)return referenceLine(ref.path.split(/[\\/]/).pop(),ref.quote,ref.path);
      const button=document.createElement('button');button.type='button';button.className='conversation-reference-link';
      const at=ref.ts?referenceClock.format(Date.parse(ref.ts)):'';
      ref.label='quoted message from '+ref.agent+(at?' at '+at+' JST':'');
      ref.sameConversation=ref.agent===agent||ref.agent===referenceSourceName(agent);
      const avatar=(ref.sameConversation&&renderAvatar?.(label(),events.get(ref.id)?.model))||renderPeerAvatar?.(ref.agent);
      if(avatar)button.append(avatar);
      const name=document.createElement('span');name.className='conversation-reference-name';name.textContent=ref.agent;
      const quote=document.createElement('span');quote.className='conversation-reference-quote';quote.textContent=ref.quote.trimStart().split('\n',1)[0].trimEnd();
      const icon=document.createElement('template');icon.innerHTML=referenceIcon;
      button.append(name,quote,icon.content);referenceCards.set(button,ref);
      button.addEventListener('click',()=>{clearTimeout(jumpTimer);jumpReference(button,ref);});
      return button;
    }
    function appendReferences(row,{reference:single,quotes}){
      if(!quotes){row.append(referenceCard(single));return;}
      for(const item of quotes){
        const card=referenceCard(item);row.append(card);
        if(!item.note){card.classList.add('conversation-reference-uncommented');continue;}
        const note=document.createElement('div');note.className='conversation-reference-note conversation-text';
        if(root.OrreryConversationMarkdown)root.OrreryConversationMarkdown.renderText(item.note,note,true);else note.textContent=item.note;
        row.append(note);
      }
    }
    function node(event,{article=document.createElement('article'),live=false}={}){
      article.replaceChildren();article.className='conversation-event';
      delete article.dataset.demoCopyMasked;
      if(live)article.classList.add('conversation-live');else article.dataset.eventId=event.id;
      article.dataset.role=event.role;article.dataset.kind=event.kind;
      if(event.step_turn){article.hidden=true;return article;}
      if(event.kind==='system'){
        const toggle=document.createElement('button');toggle.type='button';toggle.className='conversation-system-toggle';toggle.setAttribute('aria-expanded','false');
        if(event.task_failed===true)toggle.classList.add('is-failed');
        const arrow=document.createElement('span');arrow.className='conversation-tool-arrow';arrow.innerHTML=root.OrreryIcons?.markup('chevron-right')||'▸';arrow.setAttribute('aria-hidden','true');
        const label=document.createElement('span');label.textContent=event.text;toggle.append(arrow,label);
        const detail=document.createElement('div');detail.className='conversation-system-detail';detail.hidden=true;
        detail.id='conversation-system-'+(++toolSerial)+'-'+Math.random().toString(36).slice(2);toggle.setAttribute('aria-controls',detail.id);
        if(root.OrreryConversationMarkdown)root.OrreryConversationMarkdown.renderText(event.system_detail||event.text,detail);else detail.textContent=event.system_detail||event.text;
        toggle.addEventListener('click',()=>{if(!detail.hidden)keepReaderFocus(detail);detail.hidden=!detail.hidden;toggle.setAttribute('aria-expanded',String(!detail.hidden));});
        article.append(toggle,detail);return article;
      }
      if(event.kind==='mail'&&Array.isArray(event.mail)&&root.OrreryConversationMail)return root.OrreryConversationMail.render(event,article,{name:label(),renderPeerAvatar,configureAgentButton});
      const byline=document.createElement('div');byline.className='conversation-byline';
      const role=document.createElement('span');role.className='conversation-role';
      const shownText=event.input_display_text??event.text;
      const command=event.role==='user'&&root.OrreryConversationMarkdown?.commandRecord(shownText);
      if(providerLabel==='Claude'&&event.kind==='text'&&!event.truncated&&(command?.compactArgs!==undefined||command?.compactOutput)){
        article.hidden=true;return article;
      }
      const shell=command?.shell;
      const user=event.role==='user'&&event.kind==='text'&&!shell;
      const parent=user&&root.OrreryConversationMotion?.promptAuthor(shownText,label(),(getContext()||{}).parent_agent);
      const human=user&&!parent;
      if(human)humanBubble(article);
      const markers=human?splitImageMarkers(event,shownText):{body:shownText,prefix:[],suffix:''};
      const hasImages=human&&(event.input_images===true||markers.prefix.length>0||Boolean(markers.suffix));
      const wireBody=event.input_display_text===undefined?markers.body:splitImageMarkers(event).body;
      const presentation=human&&!event.truncated
        ?humanPresentation(wireBody,markers.body,hasImages):{reference:null,sticker:null,body:markers.body};
      const {reference:ref,quotes,sticker,body,voice,stickerAttachmentOnly}=presentation;
      let noteParts=null;
      let content=article;
      if(ref){
        article.classList.add('conversation-has-reference');
        content=document.createElement('div');content.className='conversation-reference-body';
        appendReferences(article,{reference:ref,quotes});article.append(content);
      }
      role.textContent=event.kind==='tool'?'Tool':event.kind==='tool_result'?'Tool result':shell?'Shell':parent||providerLabel;
      if(parent){
        const avatar=renderPeerAvatar?.(parent);
        role.classList.add('conversation-parent');
        const identity=configureAgentButton?document.createElement('button'):role;
        if(identity!==role){
          identity.textContent=parent;role.replaceChildren(identity);configureAgentButton(identity,parent);
        }
        if(avatar)identity.prepend(avatar);
        role.setAttribute('aria-label',parent);role.title=parent;
      }
      if(event.kind==='text'&&event.role==='assistant'&&root.OrreryConversationSpeaker){
        role.dataset.recordedModel=typeof event.model==='string'?event.model:'';
        root.OrreryConversationSpeaker.paint(role,{name:label(),model:role.dataset.recordedModel,harness:providerLabel,context:getContext()||{},renderAvatar,configureAgentButton});
      }
      byline.appendChild(role);
      if(['tool','tool_result'].includes(event.kind)){
        const tool=document.createElement('span');tool.className='conversation-tool-name';tool.textContent=event.text;byline.appendChild(tool);
      }
      const time=document.createElement('time');time.className='conversation-time';
      const date=new Date(event.ts);
      if(Number.isFinite(date.getTime())){time.dateTime=event.ts;time.textContent=date.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});time.title=date.toLocaleString();}
      byline.appendChild(time);
      if(human){if(time.title)article.title+=' · '+time.title;}
      else article.appendChild(byline);
      if(!['tool','tool_result'].includes(event.kind)){
        const text=document.createElement('div');text.className='conversation-text';
        if(live)text.textContent=motion?'':event.text;
        else if(event.role==='assistant'&&root.OrreryConversationMarkdown){
          text.className+=' conversation-markdown';root.OrreryConversationMarkdown.renderDocument(event.text,text,{codeControls:true});
          // A single paragraph needs no block wrapper in a conversation row.
          if(text.childNodes.length===1&&text.firstChild.nodeName==='P')text.replaceChildren(...text.firstChild.childNodes);
        }
        else{
          const marker=(copy,slot)=>{
            const span=document.createElement('span');span.dataset.inputImageMarker=slot;
            span.textContent=copy;text.append(span);
          };
          const notes=human&&!event.truncated&&!ref&&sentNotes(body,event.text,expandedNotes,[event.id,event.ts],changeTail,parts=>{noteParts=parts;});
          if(notes)text.append(notes);
          else{
          markers.prefix.forEach((copy,index)=>marker(copy,index+1));
          if(root.OrreryConversationMarkdown){
            if(!root.OrreryConversationMarkdown.renderCommand(body,text))root.OrreryConversationMarkdown.renderText(body,text,human&&!sticker);
          }else text.append(body);
          if(markers.suffix)marker(markers.suffix,'all');
          if(!body&&(markers.prefix.length||markers.suffix))text.classList.add('conversation-image-only');
          }
        }
        if(sticker)paintStickerRow(article,sticker,body,{hasAttachments:hasImages||Boolean(stickerAttachmentOnly),textEl:text});
        else content.appendChild(text);
      }
      if(live)return article;
      if(voice)markVoice(article,content,event.ts);
      if(human)showRecordedBroadcast(article,broadcasted.get(recordKey(event))||0);
      if(event.truncated){const note=document.createElement('div');note.className='conversation-truncated';note.textContent='Long message shortened in this reader.';article.appendChild(note);}
      else if(root.OrreryConversationMarkdown){
        const words=human&&!command&&myMessage(event,markers,presentation,noteParts);
        if(words||assistantText(event)){
          const holder=document.createElement('div'),copy=document.createElement('button');
          holder.className=words?'conversation-message-copy':'conversation-reply-copy';
          copy.type='button';copy.className='cockpit-control';copy.textContent='Copy';
          copy.setAttribute('aria-label',words?'Copy my message':'Copy reply');
          if(words)messageCopies.set(copy,{words,sent:event.text,shown:event.input_display_text});
          holder.append(copy);article.append(holder);
          if(!words&&root.OrreryPdfSpeech){
            const speaker=document.createElement('button');
            speaker.type='button';speaker.className='cockpit-control read-reply';
            speaker.reading=passage=>{
              const active=Boolean(passage);
              if(speaker.active===active)return;
              speaker.active=active;speaker.title=active?'Stop reading':'Read reply';
              speaker.setAttribute('aria-label',speaker.title);
              speaker.innerHTML=root.OrreryPdfSpeech.speechIcon(active);
            };
            speaker.reading(null);holder.append(speaker);
          }
        }
      }
      // Comments sent without a message have no text below them, so the last comment takes the press.
      const target=!body&&[...article.querySelectorAll(':scope > .conversation-reference-note')].at(-1)||content.querySelector('.conversation-text')||byline;
      if(jumpToEvent){
        target.classList.add('conversation-jumpable');target.tabIndex=0;target.setAttribute('role','button');
        const jumpLabel='Show this message in its terminal';
        target.setAttribute('aria-label',human?'You · '+jumpLabel:jumpLabel);
        target.title=human?'You · '+jumpLabel:'Click to find this message in the terminal';
        const selected=e=>!root.getSelection()?.isCollapsed||root.OrreryQuoteBox.holds(document,e);
        let press=null;
        target.addEventListener('pointerdown',e=>{press={x:e.clientX,y:e.clientY,selected:selected(e)};});
        target.addEventListener('click',e=>{
          clearTimeout(jumpTimer);
          if(e.target.closest('button,a')||e.detail>1||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||press?.selected||selected())return;
          if(press&&Math.hypot(e.clientX-press.x,e.clientY-press.y)>5)return;
          const token=generation;
          // Give double click and drag selection their native copy behaviour.
          jumpTimer=setTimeout(()=>{if(token===generation&&opened&&!selected())jump(event);},600);
        });
        target.addEventListener('keydown',e=>{if(e.target.closest('button,a')){clearTimeout(jumpTimer);return;}if(!['Enter',' '].includes(e.key)||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return;e.preventDefault();e.stopPropagation();clearTimeout(jumpTimer);if(root.getSelection()?.isCollapsed)jump(event);});
      }
      if(Array.isArray(event.mail)&&root.OrreryConversationMail)root.OrreryConversationMail.render(event,article,{name:label(),renderPeerAvatar,configureAgentButton});
      return article;
    }
    function jump(event){
      const group=toolGroupFor.get(event.id);
      if(group&&!group.open){setGroupOpen(group,true);group.rows.find(row=>row.dataset.eventId===event.id)?.scrollIntoView({block:'nearest'});remember(true);}
      const result=fingerprint(getContext()||{})!==contextKey?{state:'changed'}:
        jumpToEvent({agent,event,context:boundContext})||{state:'changed'};
      if(result.state==='unique'){
        preview?.close();
        if(screen.getBoundingClientRect().width<800||root.innerWidth<=1200)close({focus:false});
        else expand(false);
        message('Matching message shown in this terminal.','Match shown',true);
      }else if(result.state==='limited')message('Terminal scrollback exceeds the search limit; cannot confirm a unique match. Keep reading history here.','Search limit',true);
      else if(result.state==='multiple')message('Same text found in '+result.count+(result.limited?' or more':'')+' places in the terminal. Keep reading history here.','Multiple matches',true);
      else if(result.state==='alternate')message('Earlier output of this screen is not kept in the terminal. Keep reading history here.','Output not retained',true);
      else if(result.state==='changed')message('Terminal changed. Search again.','Terminal changed',true);
      else message('Not found in terminal scrollback. Keep reading history here.','Not found',true);
    }
    let holding=false,pendingAction=null;
    // A random id made in this page for this reader (pane); see orrery_backend.py
    // conversation_legacy_read: the server lets it take over its own held slot.
    const readerId=Array.from(root.crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
    // What the last answer said, for plan().
    const initialPoll={hold:false,slot:false,refused:false,rows:0,catchUp:false,failed:false,bindingId:null};
    let last={...initialPoll};
    // While the agent changes its model, what it said stays on the screen until its new record can be shown below it.
    let leftAt=-Infinity,carried=false,launch;
    const leaving=()=>events.size>0&&performance.now()-leftAt<30000;
    const carry=()=>{if(!carried||leaving())launch=(getContext()||{}).created;carried=true;before=after=invalidCursor=null;last.bindingId=null;hasOlder=false;};
    // Load earlier gives way to the end of this pane's held poll and
    // releases other panes' held polls while the request runs.
    function cancelEarlier(){
      if(!pendingAction)return;
      endOp(pendingAction.op);pendingAction.resolve(false);pendingAction=null;
    }
    function loadEarlier(){
      if(pendingAction)return pendingAction.result;
      const op=beginOp();
      if(!busy)return load('older',op);
      let resolve;
      const result=new Promise(done=>{resolve=done;});
      pendingAction={op,resolve,result};
      return result;
    }
    /* The one place that decides when this reader asks next.
       - nothing while it is closed, hidden, paused or already asking;
       - while a user operation is in flight anywhere: no held poll, only the
         plain one after pollMs; the last operation's end plans again
         (replanAll), so holding resumes at once;
       - at once (a held poll) when the server can hold, did not refuse last
         time and this page's cap has room; after new rows, CONTENT_GAP_MS;
       - at once for a catch-up page from a slot;
       - otherwise, and after a failure, pollMs.
       Planning again never postpones a read already planned sooner, so
       frequent operations cannot starve a reader. */
    let timerDue=0;
    function plan(reloadDelay=null){
      if(leaveRecord&&!detached||!opened||!presented||!enabled||paused||busy||!agent||document.hidden){clearTimeout(timer);timer=0;return;}
      let delay=pollMs;
      if(opsActive()||last.failed)delay=pollMs;
      else if(last.catchUp&&last.slot)delay=0;
      else if(last.hold&&!last.refused&&waiting.size<MAX_WAITING)delay=last.rows>0?CONTENT_GAP_MS:0;
      if(reloadDelay!==null&&!opsActive())delay=reloadDelay;
      const due=performance.now()+delay;
      if(timer&&timerDue<=due)return;
      clearTimeout(timer);timerDue=due;timer=setTimeout(()=>{timer=0;load(after===null?'initial':'newer');},delay);
    }
    ops.planners.add(plan);
    // Older pages, newest first, merged into one page in reading order.
    // A later page that fails for a reason other than the binding (a record
    // over the byte limit, a dashboard or network failure) ends this load
    // with the pages already read; the next Load earlier continues from them.
    async function readOlder(name,options,token){
      const pages=[];let cursor=options.before,count=0;
      for(let n=0;n<OLDER_READS;n++){
        let page;
        try{page=await source.read(name,{...options,before:cursor,limit:Math.min(OLDER_LIMIT,OLDER_EVENTS-count)});}
        catch(error){
          if(!pages.length||token!==generation||error?.name==='AbortError'||BINDING_ERRORS.includes(error?.code))throw error;
          break;
        }
        pages.push(page);count+=page.events.length;
        if(token!==generation||page.has_older!==true||(page.mode||'cursor')!=='cursor'||
          typeof page.before!=='string'||page.before===cursor||count>=OLDER_EVENTS)break;
        cursor=page.before;
      }
      const oldest=pages[pages.length-1],seen=new Set();
      // Pages never overlap at the server's cursors; drop a repeated id anyway.
      const events=pages.reverse().flatMap(page=>page.events).filter(event=>!(event?.id&&seen.has(event.id))&&(seen.add(event?.id),true));
      return {...pages[pages.length-1],events,before:oldest.before,has_older:oldest.has_older,
        queue_events:pages.flatMap(page=>page.queue_events||[]),
        skipped_large_record:pages.some(page=>page.skipped_large_record===true)};
    }
    function repeatsLoadedStep(incoming){
      const keys=new Set(incoming.filter(event=>Number.isSafeInteger(event?.step_index)&&
        typeof event.id==='string').map(recordKey));
      return keys.size>0&&[...events.values()].some(event=>keys.has(recordKey(event)));
    }
    const nativeFileId=cursor=>/^([0-9a-f]{24}):\d+:\d+:\d+$/.exec(cursor)?.[1]||null;
    const validBindingId=value=>typeof value==='string'&&/^[a-f0-9]{24}$/.test(value);
    function claudeEventKey(event){
      const block=typeof event?.id==='string'?event.id.split(':')[2]||'':'';
      return JSON.stringify([event?.kind||'',event?.role||'',event?.ts||'',event?.variant||'',
        event?.step?.id||'',event?.queue_delivery||'',event?.system_detail||'',Boolean(event?.truncated),block,event?.text||'']);
    }
    function alignClaudeEvents(previousRows,incoming){
      const matched=new Map();
      if(!previousRows.length||!incoming.length)return matched;
      const prevKeys=previousRows.map(claudeEventKey);
      const incKeys=incoming.map(claudeEventKey);
      const positions=new Map();
      for(let i=0;i<prevKeys.length;i++){
        let list=positions.get(prevKeys[i]);
        if(!list){list=[];positions.set(prevKeys[i],list);}
        list.push(i);
      }
      let bestStart={pi:previousRows.length,ii:incoming.length,score:0};
      for(let ii=0;ii<incoming.length&&bestStart.score<8;ii++){
        const list=positions.get(incKeys[ii]);
        if(!list)continue;
        for(const pi of list.slice(0,8)){
          let score=0;
          for(let k=0;pi+k<prevKeys.length&&ii+k<incKeys.length&&k<16;k++){
            if(prevKeys[pi+k]===incKeys[ii+k])score++;
          }
          if(score>bestStart.score)bestStart={pi,ii,score};
        }
        if(bestStart.score>=2)break;
      }
      if(!bestStart.score)return matched;
      let pi=bestStart.pi,ii=bestStart.ii;
      while(pi<previousRows.length&&ii<incoming.length){
        if(prevKeys[pi]===incKeys[ii]){
          matched.set(incoming[ii],previousRows[pi]);
          pi++;ii++;
          continue;
        }
        const nextPrev=positions.get(incKeys[ii])?.find(index=>index>=pi&&index<pi+6);
        if(nextPrev!==undefined){pi=nextPrev;continue;}
        ii++;
      }
      return matched;
    }
    // The page that ends with one message, and the page after it.
    async function readAround(name,{signal},at){
      const page=await source.read(name,{signal,before:at,limit:60}),newer=await source.read(name,{signal,after:at,limit:60});
      const seen=new Set(page.events.map(event=>event.id));
      return {...page,events:[...page.events,...newer.events.filter(event=>!seen.has(event.id))],after:newer.after,has_newer:newer.has_newer,
        queue_events:[...(page.queue_events||[]),...(newer.queue_events||[])]};
    }
    async function readConversationPage(name,options,direction,token){
      let sequence=++readSequence;
      if(direction==='initial'&&landing)return {page:await readAround(name,options,landing),sequence};
      if(direction==='older')return {page:await readOlder(name,options,token),sequence};
      const canRecover=()=>direction==='newer'&&options.after&&providerLabel==='Antigravity'&&
        token===generation&&!options.signal.aborted;
      const canResyncClaude=()=>direction==='newer'&&options.after&&providerLabel==='Claude'&&
        token===generation&&!options.signal.aborted;
      let page,retryLatest=false,claudeResync=false;
      try{page=await source.read(name,options);}
      catch(error){
        if(error.code==='invalid_cursor'&&canRecover()){
          retryLatest=true;
        }else if(error.code==='history_changed'&&canResyncClaude()){
          claudeResync=true;
        }else{
          throw error;
        }
      }
      if(retryLatest||claudeResync||(canRecover()&&repeatsLoadedStep(page.events))){
        // A rewrite can leave the old byte offset on a different valid line,
        // or move a Claude transcript to a new inode within the same session.
        invalidCursor=options.after;after=null;
        sequence=++readSequence;
        page=await source.read(name,{signal:options.signal});
      }
      if(invalidCursor!==null){
        if(claudeResync){
          const incoming=Array.isArray(page.events)?page.events.filter(e=>e&&typeof e.id==='string'&&typeof e.text==='string'):[];
          if(page.provider!=='claude'||!validBindingId(last.bindingId)||!validBindingId(page.binding_id)||
             page.binding_id!==last.bindingId||(events.size>0&&!incoming.length)){
            throw Object.assign(new Error('New session'),{code:'history_changed'});
          }
          if(events.size>0&&!nearBottom()&&!motion?.followingReply()){
            const savedReading=readingPosition(true);
            if(savedReading&&!findReadingEvent(incoming,savedReading)){
              page=await readToPosition(name,page,savedReading,options.signal,token,{requireBinding:true});
            }
          }
        }else{
          // Native cursors carry the recording's identity before the offset.
          // Dropping the offset must not carry receipts into another recording.
          const prior=nativeFileId(invalidCursor);
          if(prior&&nativeFileId(page.after)!==prior)throw Object.assign(new Error('New session'),{code:'history_changed'});
        }
      }
      return {page,sequence};
    }
    function readingTextHash(text){
      let hash=0;
      for(let i=0;i<text.length;i++)hash=(Math.imul(hash,31)+text.charCodeAt(i))|0;
      return hash;
    }
    function findReadingEvent(records,saved){
      const candidates=records.filter(event=>event?.ts===saved.ts&&event?.role===saved.role&&event?.kind===saved.kind);
      const exact=candidates.find(event=>event.id===saved.eventId);
      if(exact||!saved.ts)return exact;
      // A rewrite may move byte offsets without changing the message.
      const moved=candidates.filter(event=>typeof event.text==='string'&&readingTextHash(event.text)===saved.textHash);
      return moved.length===1?moved[0]:null;
    }
    async function readToPosition(name,latest,saved,signal,token,{requireBinding=false}={}){
      // Rebuild only as much of the older window as a Reader can retain.
      let page=latest;
      let bytes=page.events.reduce((total,event)=>total+byteSize(event),0);
      for(let i=0;i<OLDER_READS;i++){
        if(findReadingEvent(page.events,saved))return page;
        if((page.mode||'cursor')!=='cursor'||!page.has_older||!page.before||page.events.length>=MAX_EVENTS)break;
        let older;
        try{older=await source.read(name,{signal,before:page.before,limit:Math.min(OLDER_LIMIT,MAX_EVENTS-page.events.length)});}
        catch(error){if(error.name==='AbortError'||BINDING_ERRORS.includes(error.code))throw error;break;}
        if(requireBinding&&(!validBindingId(older.binding_id)||older.binding_id!==last.bindingId)){
          throw Object.assign(new Error('New session'),{code:'history_changed'});
        }
        if(token!==generation||older.before===page.before)break;
        bytes+=older.events.reduce((total,event)=>total+byteSize(event),0);
        if(bytes>MAX_BYTES)break;
        page={...page,events:[...older.events,...page.events],before:older.before,has_older:older.has_older};
      }
      return findReadingEvent(page.events,saved)?page:latest;
    }
    const isPast=event=>event.id.startsWith('past.');
    function recoveryPrefix(previous,incoming){
      const replayed=new Map(incoming.map(event=>[recordKey(event),event.id]));
      // Keep the old pagination boundary only when the windows overlap at
      // unchanged byte positions. A shift can leave the old cursor inside a line.
      let overlap=false;
      for(const event of previous){
        const currentId=replayed.get(recordKey(event));
        if(currentId===undefined)continue;
        if(currentId!==event.id)return [];
        overlap=true;
      }
      if(!overlap)return [];
      const firstId=incoming[0].id,positions=new Intl.Collator(undefined,{numeric:true});
      const start=previous.findIndex(event=>replayed.has(recordKey(event))||
        positions.compare(event.id,firstId)>=0);
      return previous.slice(0,start);
    }
    const nearEnd=()=>scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop<600;
    async function load(direction='initial',op=null){
      if(!opened||!presented||!enabled||busy||!agent||(paused||leaveRecord)&&!detached&&direction==='newer'){endOp(op);return;}
      if(carried)direction='initial';
      if(direction!=='older'&&(getContext()||{}).switching){endOp(op);plan(pollMs);return;} // Nothing to read until it is open again.
      const token=generation,name=agent,started=Date.now();
      let pollAgain=true,reloadDelay=null;
      if(document.activeElement===retry)scroll.focus({preventScroll:true});
      unconfirmed='';
      controller=new AbortController();busy=true;retry.hidden=true;paintStatus();
      const options={signal:controller.signal},mine=controller;
      if(direction==='older')options.before=before;
      if(direction==='newer')options.after=after;
      const holder={yield:()=>mine.abort()};
      // A hidden tab never asks to be held: it keeps no connection open.
      if(direction==='newer'&&!detached&&after!==null&&!document.hidden&&!opsActive()&&waiting.size<MAX_WAITING){options.wait=WAIT_SECONDS;options.reader=readerId;waiting.add(holder);}
      holding=Boolean(options.wait);
      // Load earlier stays usable while the poll only waits in the background.
      earlier.disabled=!holding;paintStatus();
      if(direction!=='newer'||op){
        if(direction==='initial'&&!events.size&&!last.failed)empty.hidden=true;
        if(!last.failed||op)message('');
      }
      try{
        let savedPosition=null;
        let scrollAt=lastUserScrollAt;
        const around=direction==='initial'&&landing!==null;
        if(direction==='initial'&&!around)savedPosition=events.size?readingPosition():pendingPosition||storedReading();
        let {page,sequence}=await readConversationPage(name,options,direction,token);
        if(token===generation&&direction!=='older')checkDocument(getContext()||{},page.mode==='snapshot'?'snapshot':page.binding_id);
        if(savedPosition&&token===generation)page=await readToPosition(name,page,savedPosition,options.signal,token);
        if(carried&&token===generation){
          if(page.has_older&&!page.events.some(event=>event.id?.startsWith('past.')))try{
            const older=await readOlder(name,{signal:options.signal,before:page.before},token);
            page={...page,events:[...older.events,...page.events],before:older.before,has_older:older.has_older};
          }catch(error){if(error.name==='AbortError')throw error;} // Load earlier can still read it.
          if(token===generation&&opened&&enabled){
            savedPosition=readingPosition();scrollAt=lastUserScrollAt;carried=false;
            clear({keepSubmissions:true,keepPreview:true});
            leftAt=-Infinity;
            // The new record counts its places from the start again.
            observedIds.clear();matchedSubmissions.clear();broadcasted.clear();
            for(const item of [...submissions,...sending.values()]){item.known.clear();item.uncertain.clear();}
            for(const event of page.events)if(event.id?.startsWith('past.'))observedIds.add(recordKey(event));
          }
        }
        waiting.delete(holder);
        if(token!==generation||!opened||!enabled)return;
        const resynchronizing=invalidCursor!==null&&direction!=='older';
        // A cursorless retry on a later poll still continues the loaded timeline.
        if(resynchronizing)direction='newer';
        automaticOpening=false;
        holding=false;
        if(page.hold===true)last.hold=true;
        last.slot=page.slot===true;last.refused=Boolean(options.wait)&&!last.slot;
        last.catchUp=page.has_newer===true&&direction!=='older';last.rows=0;last.failed=false;
        sessionReloadAttempted=false;
        const replySince=lastReplyPoll===null?null:Math.max(lastReplyPoll,started-2*pollMs)-pollMs;
        // The first visible read after a gap establishes the tail. Drain any
        // catch-up pages before arming motion again.
        if(direction!=='older'&&presented&&!document.hidden&&(!page.has_newer||replySince!==null))lastReplyPoll=started;
        // The server saw no change since this cursor: keep every row as is.
        if(!resynchronizing&&page.unchanged===true&&direction==='newer'&&page.after===after){message('');return;}
        if(direction!=='older'&&validBindingId(page.binding_id)){
          if(validBindingId(last.bindingId)&&page.binding_id!==last.bindingId)throw Object.assign(new Error('New session'),{code:'history_changed'});
          last.bindingId=page.binding_id;
        }
        if(direction!=='older'&&!boundContext.isRemote)filePin?.bind(page);
        const within=detached||around;
        const atBottom=!within&&(nearBottom()||motion?.followingReply()),oldHeight=scroll.scrollHeight,oldEventsHeight=eventsEl.offsetHeight,oldTop=scroll.scrollTop,saved=anchor();
        const records=page.events.filter(event=>event&&typeof event.id==='string'&&typeof event.text==='string');
        if(page.queue_events?.length){
          // Cursor IDs start with the native byte offset. Interleave receipts
          // with user records so repeated sends are reconciled in append order.
          records.push(...page.queue_events);
          records.sort((a,b)=>Number(a.id.split(':',1)[0])-Number(b.id.split(':',1)[0]));
        }
        // A remove can be polled on its own. Replace its text-only row once
        // the native attachment is available, including across page boundaries.
        const deliveries=new Set(records.filter(event=>event.queue_attachment&&event.queue_delivery).map(event=>event.queue_delivery));
        const superseded=[];
        if(deliveries.size||records.some(event=>event.queue_fallback)){
          for(const event of events.values()){
            if(event.queue_attachment&&event.queue_delivery)deliveries.add(event.queue_delivery);
            else if(event.queue_fallback&&deliveries.has(event.queue_delivery))superseded.push(event);
          }
        }
        const incoming=records.filter(event=>event.kind!=='queue_enqueue'&&event.kind!=='queue_withdraw'&&
          !(event.queue_fallback&&deliveries.has(event.queue_delivery)));
        const previousMode=mode;
        mode=page.mode||'cursor';
        providerLabel=({codex:'Codex',claude:'Claude',dsh:'dsh',hermes:'Hermes',antigravity:'Antigravity'})[page.provider]||providerLabel;
        const nativeSnapshot=['fresh_tail','snapshot'].includes(mode),fresh=nativeSnapshot||resynchronizing;
        const resyncClaude=resynchronizing&&providerLabel==='Claude';
        const previousRows=fresh?[...events.values()]:null;
        const matchedPrior=resyncClaude?alignClaudeEvents(previousRows,incoming):null;
        const prevObserved=resyncClaude?new Set(observedIds):null;
        const prevMatched=resyncClaude?new Set(matchedSubmissions):null;
        const prevBroadcasted=resyncClaude?new Map(broadcasted):null;
        const replayed=new Set();
        if(resyncClaude){
          observedIds.clear();matchedSubmissions.clear();broadcasted.clear();
          for(const key of prevObserved)if(key.startsWith('claude-queue:'))observedIds.add(key);
          for(const key of prevMatched)if(key.startsWith('claude-queue:'))matchedSubmissions.add(key);
          for(const [key,count] of prevBroadcasted)if(key.startsWith('claude-queue:'))broadcasted.set(key,count);
        }
        for(const event of records){
          const key=recordKey(event);
          const prior=matchedPrior?.get(event);
          const priorKey=prior?recordKey(prior):null;
          if(resyncClaude){
            if(priorKey&&prevObserved.has(priorKey))replayed.add(key);
            if(priorKey&&prevMatched.has(priorKey))matchedSubmissions.add(key);
            if(priorKey&&prevBroadcasted.has(priorKey))broadcasted.set(key,prevBroadcasted.get(priorKey));
          }else{
            if(observedIds.has(key))replayed.add(key);
          }
          observedIds.add(key);
        }
        const previousRecords=resynchronizing&&!resyncClaude?new Map(previousRows.map(event=>[recordKey(event),event])):events;
        const previousRecord=event=>resyncClaude?matchedPrior.get(event):previousRecords.get(resynchronizing?recordKey(event):event.id);
        const additions=incoming.filter(event=>!previousRecord(event));
        // Where each sending row is painted now: a new record above it moves it.
        const origins=new Map([...pendingEl.children].map(row=>[row,motion?.promptPosition(row)]));
        const prefix=resynchronizing?((resyncClaude&&nativeFileId(invalidCursor)!==nativeFileId(page.after))?[]:recoveryPrefix(previousRows.filter(event=>!isPast(event)),incoming)):[];
        // Conversations from before a model switch stay above a record that was read again up to its start.
        if(resynchronizing&&(prefix.length||page.has_older!==true||page.before?.startsWith('past.')))prefix.unshift(...previousRows.filter(isPast));
        const snapshot=resynchronizing?[...prefix,...incoming]:nativeSnapshot?[...(direction==='initial'?incoming:previousRows).filter(isPast),...incoming.filter(event=>!isPast(event)).slice(-200)]:null;
        if(!nativeSnapshot&&direction==='newer'&&!atBottom&&!within){
          const count=resynchronizing?snapshot.length:events.size+additions.length-superseded.length;
          const replacedBytes=superseded.reduce((n,event)=>n+byteSize(event),0);
          const bytes=(resynchronizing?snapshot:additions).reduce((n,event)=>n+byteSize(event),resynchronizing?0:retainedBytes-replacedBytes);
          if(count>MAX_EVENTS||bytes>MAX_BYTES){
            // This page is dropped and read again on resume: its queue receipts are not used yet.
            // A recovery page repeats receipts that were used before, so all of them stay observed.
            if(!resynchronizing)for(const event of page.queue_events||[])observedIds.delete(recordKey(event));
            paused=true;paintLiveText();message('Updates paused at reader limit. Scroll to the bottom or select Latest to resume.','Updates paused');position();return;
          }
        }
        // Native snapshots and recovery reads repeat their window. Leave an identical
        // window attached so a poll neither clears a text selection nor lays
        // out every message again. Order and the complete event still matter.
        const unchangedSnapshot=fresh&&snapshot.length===previousRows.length&&snapshot.every((event,index)=>
          event===previousRows[index]||event.id===previousRows[index].id&&JSON.stringify(event)===JSON.stringify(previousRows[index]));
        let replacement=null,reused,visiblePrefix='';
        const previewed=liveSample||(seenLiveText?{text:seenLiveText}:null);
        if(previewed&&direction!=='older'){
          const recorded=(fresh?snapshot:additions).filter(event=>assistantText(event)&&
            (!previousRecord(event)||fresh&&previousRecord(event).text!==event.text));
          if(recorded.length){
            const matches=recorded.filter(event=>liveMatches(event,previewed));
            replacement=matches.length===1?matches[0]:null;
            if(liveSample)consumedLiveId=liveSample.id;
            visiblePrefix=liveRow?(motion?.visiblePrefix()??previewed.text):revealedLiveText;
            motion?.stopReply();seenLiveText=revealedLiveText='';
            if(replacement&&!renderEvent&&liveRow)reused=liveRow;else liveRow?.remove();
            if(replacement){
              const id=JSON.stringify(['event',replacement.id]);
              if(saved?.id===liveKey)saved.id=id;
              if(saved?.next?.id===liveKey)saved.next.id=id;
            }
            liveRow=null;liveSample=null;
          }
        }
        const arrivingPrompts=[],arrivingReplies=[],arrivingMail=[];
        const tail=fresh?snapshot.findLastIndex(event=>previousRecord(event)):-1;
        const selected=root.getSelection();
        const followReplies=replySince!==null&&direction==='newer'&&atBottom&&mode===previousMode&&
          (!fresh||tail>=0||!events.size)&&!(selected&&!selected.isCollapsed&&eventsEl.contains(selected.anchorNode))&&!root.OrreryQuoteBox?.holds(eventsEl);
        const arrivals=followReplies?new Set((fresh?snapshot.slice(tail+1):additions)
          .filter(event=>Date.parse(event.ts)>=replySince)):null;
        const arrivingIds=direction==='newer'&&atBottom?new Set(additions.map(event=>event.id)):null;
        const drawRecorded=event=>{
          const article=draw(event,event===replacement?reused:undefined);
          if(arrivingIds?.has(event.id)&&article.classList.contains('conversation-human'))arrivingPrompts.push([article,recordKey(event)]);
          if(arrivals?.has(event)){
            if(assistantText(event))arrivingReplies.push({article,prefix:event===replacement?visiblePrefix:''});
            if(event.mail?.length)arrivingMail.push(article);
          }
          return article;
        };
        if(!unchangedSnapshot){saveTables();tableMutating=true;}
        for(const event of superseded){
          events.delete(event.id);retainedBytes-=byteSize(event);
          const row=rawRows().find(row=>row.dataset.eventId===event.id);
          if(row){keepReaderFocus(row);row.remove();}
        }
        const focusedGroup=toolGroups.find(group=>group.button===document.activeElement);let added=0;
        if(fresh&&!unchangedSnapshot){
          const previous=events;
          const currentRows=rawRows(),existing=new Map(currentRows.map(row=>[row.dataset.eventId,row]));
          const next=new Map(),ordered=[],migratedIds=new Map();let bytes=0;
          for(const event of snapshot){
            if(next.has(event.id))continue;
            next.set(event.id,event);bytes+=byteSize(event);
            const prior=resyncClaude?previousRecord(event):previous.get(event.id);
            if(prior&&prior.id!==event.id)migratedIds.set(prior.id,event.id);
            const same=Boolean(prior)&&(prior===event||(resyncClaude
              ?claudeEventKey(prior)===claudeEventKey(event)&&
                JSON.stringify(prior.mail||null)===JSON.stringify(event.mail||null)&&
                JSON.stringify(prior.references||null)===JSON.stringify(event.references||null)&&
                JSON.stringify(prior.input_image_aliases||null)===JSON.stringify(event.input_image_aliases||null)&&
                (prior.diff||null)===(event.diff||null)&&(prior.diff_status||null)===(event.diff_status||null)
              :JSON.stringify(prior)===JSON.stringify(event)));
            if(!previousRecord(event))added++;
            const reusedRow=same&&existing.get(prior.id);
            if(reusedRow){
              if(prior.id!==event.id)reusedRow.dataset.eventId=event.id;
              ordered.push(reusedRow);
            }else{
              ordered.push(drawRecorded(event));
            }
          }
          if(migratedIds.size){
            const migratedNewIds=new Set(migratedIds.values());
            const migrateRowKey=value=>{
              if(typeof value!=='string')return value;
              try{
                const parsed=JSON.parse(value);
                if(Array.isArray(parsed)&&parsed[0]==='event'&&migratedIds.has(parsed[1])){
                  return JSON.stringify(['event',migratedIds.get(parsed[1])]);
                }
              }catch(_){}
              return value;
            };
            if(saved){
              saved.id=migrateRowKey(saved.id);
              if(saved.next)saved.next.id=migrateRowKey(saved.next.id);
            }
            if(typeof lastPosition!=='undefined'&&lastPosition?.eventId&&migratedIds.has(lastPosition.eventId)){
              const newId=migratedIds.get(lastPosition.eventId);
              lastPosition.eventId=newId;
              lastPosition.id=JSON.stringify(['event',newId]);
            }
            if(typeof toolGroupFor!=='undefined'){
              const prevGroups=new Map(toolGroupFor);
              for(const oldId of migratedIds.keys())toolGroupFor.delete(oldId);
              for(const newId of migratedNewIds)toolGroupFor.delete(newId);
              for(const [oldId,newId] of migratedIds){
                const group=prevGroups.get(oldId);
                if(group)toolGroupFor.set(newId,group);
              }
            }
            const prevTables=new Map(tablePositions);
            tablePositions.clear();
            for(const [key,value] of prevTables){
              const parsed=JSON.parse(key);
              const oldId=parsed[0];
              if(migratedIds.has(oldId)){
                tablePositions.set(JSON.stringify([migratedIds.get(oldId),parsed[1]]),value);
              }else if(!migratedNewIds.has(oldId)){
                tablePositions.set(key,value);
              }
            }
          }
          // Stage new records first. Older elements stay connected so their
          // selection, focus and in-progress preview loads survive a poll.
          const keep=new Set(ordered);
          for(const row of currentRows)if(!keep.has(row)){keepReaderFocus(row);row.remove();}
          const present=rawRows(),placed=new Set();let cursor=0;
          for(const row of ordered){
            while(placed.has(present[cursor]))cursor++;
            if(row===present[cursor])cursor++;
            else eventsEl.insertBefore(row,present[cursor]||liveRow);
            placed.add(row);
          }
          events=next;retainedBytes=bytes;
        }else if(!fresh){
          const fragment=document.createDocumentFragment();
          for(const event of additions){fragment.appendChild(drawRecorded(event));added++;}
          if(direction==='older'){
            events=new Map([...additions.map(event=>[event.id,event]),...events]);eventsEl.prepend(fragment);
          }else{
            additions.forEach(event=>events.set(event.id,event));eventsEl.insertBefore(fragment,liveRow);
          }
          retainedBytes+=additions.reduce((n,event)=>n+byteSize(event),0);
        }
        // The recovery page describes its own oldest row. Keep the pagination
        // state if the loaded window still starts further back.
        if(direction!=='newer'||(resynchronizing&&!prefix.length)){
          before=page.before;hasOlder=page.has_older===true;
        }
        if(direction!=='older')limited=page.limited===true;
        if(direction!=='older'){
          after=page.after===invalidCursor?null:page.after;
          if(resynchronizing){
            if(after){invalidCursor=null;}
            else{after=null;last.failed=true;}
          }
        }
        if(within&&direction!=='older')paused=detached=page.has_newer===true;
        const trimmed=trim(direction!=='older');earlier.hidden=!hasOlder;
        if(!unchangedSnapshot)regroupTools(focusedGroup);
        markSwitches();
        paintActivity(getContext()||{},false);
        updateReferenceCards();
        for(const key of tablePositions.keys())if(!events.has(JSON.parse(key)[0]))tablePositions.delete(key);
        if(!unchangedSnapshot)restoreTables();
        const early=direction==='newer'?landEarlyRecords(additions,origins):[];
        const landings=[...early.filter(([,flight])=>flight),...reconcileSubmissions(records,direction,sequence,replayed,origins)];
        // A queued send may be timestamped after a later identical attempt.
        // Give accepted receipts first claim and leave ambiguous records alone.
        if(direction==='newer'&&!getContext()?.isRemote){
          for(const original of additions){
            const event=receiptEvent(original);
            if(event.role!=='user'||event.kind!=='text'||event.truncated||event.input_part)continue;
            const key=recordKey(event);
            if(!replayed.has(key)&&!matchedSubmissions.has(key)&&!submissions.some(item=>item.raw===event.text))
              document.dispatchEvent(new CustomEvent('oc:prompt-recorded',{detail:{name:agent,text:event.text,at:Date.parse(event.ts)}}));
          }
        }
        for(const [article,key] of arrivingPrompts)if(!matchedSubmissions.has(key)&&!early.some(([row])=>row===article))motion?.prompt(article);
        for(const {article,prefix} of arrivingReplies)motion?.revealReply(article.querySelector('.conversation-text'),prefix);
        for(const article of arrivingMail)motion?.revealMail(article);
        empty.hidden=events.size>0||submissions.length>0||Boolean(liveRow);empty.textContent='No conversation messages in this portion yet.';
        reserveTail();
        if(around)scroll.scrollTop=0;
        else if(direction==='initial'||direction==='newer'&&atBottom){
          if(!motion?.keepReplyInView(oldEventsHeight))scroll.scrollTop=scroll.scrollHeight;
          if(savedPosition&&direction==='initial'){
            pendingPosition=null;storeReading(null);
            const target=findReadingEvent(incoming,savedPosition);
            if(target&&lastUserScrollAt===scrollAt){
              const group=toolGroupFor.get(target.id);
              if(group&&!group.open)setGroupOpen(group,true);
              lastPosition={...savedPosition,id:JSON.stringify(['event',target.id])};restoreReading(true);
            }
          }
        }
        else if(direction==='older')restoreAnchor(saved,Math.max(0,oldTop+scroll.scrollHeight-oldHeight));
        else{restoreAnchor(saved,oldTop);if(!within)newCount+=added;}
        modeMessage(mode==='snapshot'?page.notice||'Recent provider snapshot.':
          nativeSnapshot?(page.limited||trimmed?'Fresh · limited recent snapshot; earlier history and tools need telemetry support.':'Fresh · recent snapshot (up to 200 messages).'):
          page.notice||'');
        message(paused&&!detached?'Reader window is bounded. Scroll to the bottom or select Latest to resume.':
          trimmed&&!within&&!nativeSnapshot?'Older loaded messages were released. Load earlier to read them again.':
          page.skipped_large_record?'A large record was skipped. Load earlier to continue.':'',
          paused&&!detached?'Updates paused':trimmed&&!within&&!nativeSnapshot?'Older released':page.skipped_large_record?'Record skipped':'');
        position();if(direction!=='older')remember(true);
        paintLiveText();finder?.paint();
        // Last: hiding the Latest button above also removes the padding under the rows.
        for(const [row,flight] of landings)motion?.flyPrompt(row,flight,flight.remaining);
        if(direction!=='older')last.rows=added;
        // After a model switch the page ends where the earlier conversation does. Keep it in view.
        if(direction==='initial'&&/^past\.[^.]+\.$/.test(before||''))void loadEarlier();
        return true;
      }catch(error){
        waiting.delete(holder);
        if(token!==generation)return;
        holding=false;
        if(error.name==='AbortError'||(getContext()||{}).switching)return;
        if(direction!=='older')lastReplyPoll=null;
        if(automaticOpening&&READER_UNAVAILABLE.has(error.code)){
          close({focus:false});return;
        }
        last.failed=true;
        if(error.code==='history_pending'&&leaving())carry();
        if(['agent_unavailable','history_changed','history_unconfirmed'].includes(error.code)&&leaving()){carry();reloadDelay=pollMs/4;}
        else if(error.code==='history_changed'){
          carried=false;
          // One short retry for a changed binding; repeated changes use the
          // normal poll interval instead of spinning on an unsettled session.
          clear({keepPreview:!!documentOwner});empty.textContent='New session';message('New session','New session',true);
          cancelEarlier();
          if(!sessionReloadAttempted){sessionReloadAttempted=true;reloadDelay=250;}
          position();
        }else{
          pollAgain=carried||error.code!=='record_too_large'&&!READER_UNAVAILABLE.has(error.code);
          if(BINDING_ERRORS.includes(error.code)&&!(carried&&['history_pending','agent_unavailable'].includes(error.code))){
            carried=false;
            // Never retain content from a stale, unbound or different native session.
            clear({keepSubmissions:error.code==='history_pending',
              keepPreview:['agent_unavailable','history_stale','history_unconfirmed','history_pending'].includes(error.code)});
            if(error.code==='history_unconfirmed'){
              unconfirmed=error.message;
              paintUnconfirmed();
            }else{
              retry.hidden=false;empty.hidden=false;
              empty.textContent=error.message;
              message(error.message,'Read failed');
            }
            position();
          }else{retry.hidden=false;message(error.message,'Read failed');}
        }
        paintActivity(getContext()||{},false);paintStatus();
      }finally{
        if(token===generation){
          busy=false;controller=null;earlier.disabled=false;paintStatus();
          if(followPending){followPending=false;followSubmitted();}
          else if(pendingAction){const next=pendingAction;pendingAction=null;next.resolve(load('older',next.op));}
          // At the very end no scroll can ask for the rest of a window opened by Find.
          else if(detached&&direction!=='older'&&!last.failed&&last.rows>0&&nearEnd())void load('newer');
          else if(pollAgain)plan(reloadDelay);
        }
        endOp(op);
      }
    }
    function context(){
      const current=getContext()||{};const name=String(current.name||''),key=fingerprint(current);
      if(!opened)return;
      checkDocument(current);
      root.OrreryConversationMail?.refreshPeers?.(panel,renderPeerAvatar,configureAgentButton);
      for(const button of panel.querySelectorAll('.conversation-parent .reader-agent-link'))configureAgentButton?.(button,button.dataset.agentName);
      for(const heading of panel.querySelectorAll('.conversation-speaker'))root.OrreryConversationSpeaker?.paint(heading,
        {name:label(),model:heading.dataset.recordedModel,harness:heading.dataset.harness,context:current,renderAvatar,configureAgentButton});
      if(screen.classList.contains('split-cell')&&!screen.classList.contains('focused'))motion?.finishRecorded();
      if(name===agent&&current.switching)leftAt=performance.now();
      else if(key===contextKey&&!carried)leftAt=-Infinity;
      if(name===agent&&missing(current))return;
      if(name===agent&&(key===contextKey||current.switching&&events.size)){paintTail(current);return;}
      readContext(current);
    }
    function readContext(current,op=null){
      const key=fingerprint(current),sameBinding=key===contextKey,name=String(current.name||''),sameAgent=name===agent;
      if(!sameAgent)leftAt=-Infinity;
      if(!sameBinding){loadWatch.stop();expandedNotes.clear();}
      // A slow record may take its time, but another launch under this name is another conversation.
      if(!sameAgent||!sameBinding&&!leaving()&&!carried){closeRecord();finder?.close({focus:false});}
      const keep=sameAgent&&(leaving()?carried||!sameBinding:carried&&events.size>0&&current.created===launch);
      stop();last={...initialPoll};quotes.releaseVoice();quotes.drop();agent=name;contextKey=key;
      if(keep){filePin?.bind();carry();}
      else{carried=false;clear({keepSubmissions:sameBinding,keepReading:sameAgent,keepPreview:sameAgent&&!!documentOwner});}
      boundContext={...current};
      paintActivity(current);
      scroll.dataset.pinOwner=agent;
      root.pinDeck?.place();
      panel.setAttribute('aria-label',agent?'Reader for '+agent:'Reader');message('');
      if(!agent){empty.textContent='Select an agent pane to read its conversation.';message('No agent selected');endOp(op);return;}
      providerLabel=AGY_PROGRAMS.has(current.program)?'Antigravity':
        ({'claude-code':'Claude',claude:'Claude',dsh:'dsh',hermes:'Hermes'})[current.program]||'Codex';
      initialRead=load('initial',op);
    }
    function retryRead(){
      scroll.focus({preventScroll:true});
      readContext(getContext()||{},beginOp());
    }
    function close({focus=true}={}){
      if(!opened)return;
      closeRecord();finder?.close({focus:false});
      if(presented)onTerminalReveal?.(getContext(),panel);
      quotes.drop();
      stop();opened=false;automaticOpening=false;agent='';panel.hidden=true;preview?.setVisible(false);screen.classList.remove('conversation-open','conversation-full');
      screen.style.removeProperty('--conversation-viewport-height');screen.style.removeProperty('--conversation-viewport-top');
      toggle.setAttribute('aria-expanded','false');paintControls();clear({keepSubmissions:true,keepReading:false});onState();onCoverageChange?.();const target=typeof focusControl==='function'?focusControl():focusControl||toggle;
      if(focus&&target&&!target.hidden&&target.getClientRects().length)target.focus();
    }
    function open({automatic=false,full=fullWidth}={}){
      if(!enabled)return;
      if(!automatic)onActivate();
      if(opened)return;
      automaticOpening=automatic;
      fullWidth=full;
      opened=true;panel.hidden=false;preview?.setVisible(presented&&!document.hidden);screen.classList.add('conversation-open');screen.classList.toggle('conversation-full',fullWidth);
      viewport();const rect=screen.getBoundingClientRect();lastWidth=rect.width;lastHeight=rect.height;
      toggle.setAttribute('aria-expanded','true');paintControls();readContext(getContext()||{});
      if(!automatic)scroll.focus();
      onState();onCoverageChange?.();
    }
    function preference(){
      try{enabled=localStorage.getItem(KEY)==='1';}catch(_){enabled=false;}
      setting.checked=enabled;toggle.hidden=!enabled;
      screen.classList.toggle('conversation-enabled',enabled);
      if(!enabled)close({focus:false});
    }
    listen(setting,'change',()=>{try{localStorage.setItem(KEY,setting.checked?'1':'0');}catch(_){}preference();});
    listen(document,'oc:prefs-changed',preference);
    listen(window,'storage',event=>{if(event.key===KEY)preference();});
    if(bindToggle)listen(toggle,'click',()=>{
      if(opened){onActivate();close();}else open();
    });
    listen(expandButton,'click',event=>{event.stopPropagation();onActivate();const next=!fullWidth;if(!next)preview?.close();expand(next);});
    for(const type of ['pointerdown','mousedown'])listen(expandButton,type,event=>event.stopPropagation());
    listen(expandButton,'keydown',event=>{event.stopPropagation();if(event.key==='Escape'){event.preventDefault();close();}});
    listen(expandButton,'focus',()=>onActivate());
    listen(panel,'pointerdown',()=>onActivate());
    listen(panel,'focusin',event=>{lastFocused=event.target;onActivate();});
    listen(notices,'focusin',event=>{lastFocused=event.target;onActivate();});
    listen(noticeMenu,'focusin',event=>{lastFocused=event.target;onActivate();});
    for(const type of ['pointerdown','mousedown'])listen(notices,type,event=>event.stopPropagation());
    for(const type of ['pointerdown','mousedown'])listen(noticeMenu,type,event=>event.stopPropagation());
    listen(notices,'keydown',event=>{event.stopPropagation();if(event.key==='Escape'){event.preventDefault();close();}});
    listen(noticeMenu,'keydown',event=>{event.stopPropagation();if(event.key==='Escape'){event.preventDefault();closeNotice({focus:true});}});
    listen(document,'pointerdown',event=>{if(!noticeMenu.hidden&&!noticeMenu.contains(event.target)&&!notices.contains(event.target))closeNotice();},{capture:true});
    listen(document,'scroll',event=>{if(!noticeMenu.hidden&&!noticeMenu.contains(event.target))closeNotice();},{capture:true,passive:true});
    for(const button of [noticeToggle,modeInfo])listen(button,'click',event=>{event.stopPropagation();openNotice(button);});
    listen(menuRetry,'click',retryRead);
    listen(panel,'mousedown',event=>event.stopPropagation());
    listen(panel,'keydown',event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();if(preview?.selected)preview.dismiss();else if(!finder?.escape())close();}});
    // Arrow/Page keys and wheels belong only to the browser scroll container;
    // there is no path from this module to xterm or tmux input.
    listen(earlier,'click',()=>{scroll.focus({preventScroll:true});loadEarlier();});
    listen(retry,'click',retryRead);
    function openAround(cursor){
      stop();clear({keepSubmissions:true,keepReading:false});landing=cursor;
      return load('initial').finally(()=>{if(landing===cursor)landing=null;});
    }
    finder=root.OrreryConversationFind?.mount({thread:el('.conversation-thread'),rows:eventsEl,scroll,agent:label,renderAvatar,
      search:(query,options)=>source.find(agent,query,options),row:referenceRow,leave:leaveRecord,searchAll:leaveRecord?null:searchAll,here:()=>findHere(agent),
      async openHit(hit,words){
        const asked={words,ts:hit.ts,excerpt:hit.excerpt};
        if(!hit.live||hit.prefix||!openAgent||await openAgent(hit,asked)===false)openRecord(hit,asked);
        else finder.close({focus:false});
      },
      place:()=>nearBottom()?{bottom:true}:{anchor:anchor(),cursor:events.get(anchorEvent())?.cursor_after},
      async restore(place){
        findTravel?.cancel();
        if(place.bottom){if(!resumePaused())scroll.scrollTop=scroll.scrollHeight;position();remember(true);return;}
        if(place.cursor&&!referenceRow(anchorEvent(place.anchor)))await openAround(place.cursor);
        userScroll();userScrolling=false;restoreAnchor(place.anchor,scroll.scrollTop);position();remember(true);
      },
      async reveal(hit,{travel,noteTarget}){
        if(!referenceRow(hit.id)&&hit.cursor_after)await openAround(hit.cursor_after);
        const row=referenceRow(hit.id);if(!row||!opened)return null;
        findTravel?.cancel();userScroll();userScrolling=false;
        const target=noteTarget(row);
        const offset=target.getBoundingClientRect().top-scroll.getBoundingClientRect().top-scroll.clientHeight*.34;
        const before=scroll.scrollTop;scroll.scrollTop+=offset;
        const moved=scroll.scrollTop-before;position();remember(true);
        clearReferenceFlash();referenceFlash=row;row.classList.add('conversation-find-landed');
        referenceTimer=setTimeout(clearReferenceFlash,1550);
        if(target===row&&travel&&moved)findTravel=eventsEl.animate([{transform:'translateY('+Math.max(-240,Math.min(240,moved))+'px)',opacity:Math.abs(moved)>400?.2:1},{transform:'none',opacity:1}],
          {duration:340,easing:'cubic-bezier(.22,1,.36,1)'});
        return row;
      }});
    let findTravel=null;
    // An ended conversation opens over this one, to read only. Nothing is resumed.
    function closeRecord(){if(!record)return;const {host,view}=record;record=null;screen.classList.remove('conversation-reading');view.dispose();host.remove();paintStatus();}
    function openRecord(hit,asked){
      closeRecord();quotes.releaseVoice();preview?.stopReading?.();
      const host=document.createElement('div'),bar=document.createElement('div'),name=document.createElement('b'),state=document.createElement('small'),control=document.createElement('button');
      host.className='conversation-record';bar.className='conversation-record-bar';control.className='conversation-record-control';
      name.textContent=hit.agent;state.textContent=[hit.live?'read only':'ended, read only',hit.machine].filter(Boolean).join(' · ');
      const face=renderAvatar?.(hit.agent,'',null);if(face)bar.append(face);
      bar.append(name,state,control);host.append(bar);panel.append(host);
      const context={name:recordName(hit),recordAgent:hit.agent,program:hit.harness};
      const view=mount({getContext:()=>context,source,host,control,expandControl:document.createElement('button'),panelId:panelId+'-record',bindToggle:false,
        referenceSourceName,renderAvatar,renderPeerAvatar,configureAgentButton,leaveRecord(){if(!record)return;closeRecord();finder.show();}});
      record={host,view};screen.classList.add('conversation-reading');paintStatus();view.open();void view.follow(asked);
    }
    const anchorEvent=(saved=anchor())=>{for(const part of [saved,saved?.next])if(part){const [kind,id]=JSON.parse(part.id);if(kind==='event')return id;}return null;};
    function resumePaused(){
      if(!paused)return false;
      stop();clear({keepSubmissions:true,keepReading:false});load('initial');
      return true;
    }
    listen(latest,'click',()=>{
      if(!resumePaused()){
        motion?.finishRecorded();
        scroll.scrollTop=scroll.scrollHeight;newCount=0;position();remember(true);
        if(!busy)plan();
      }
      scroll.focus({preventScroll:true});
    });
    // Submission remains owned by the existing composer/input guards. This
    // notification adds an ephemeral delivery receipt, never a provider event.
    // Only a subsequent exact user record replaces it (FIFO for repeated text).
    function followSubmitted(){
      // A person who reads earlier messages (Latest is shown) can choose to stay there.
      if(afterSending()==='keep'&&!nearBottom(true)&&!motion?.followingReply()){load('newer');return;}
      if(!resumePaused()){scroll.scrollTop=scroll.scrollHeight;newCount=0;position();remember(true);load('newer');}
    }
    listen(document,'oc:prompt-sending',event=>{
      const detail=event.detail;
      if(!opened||!enabled||detail?.name!==agent||typeof detail.attemptId!=='string'||typeof detail.text!=='string')return;
      const matchable=detail.text.length<=65536,current=detail.paneId&&getContext();
      sending.set(detail.attemptId,{id:detail.attemptId,attemptId:detail.attemptId,name:agent,sending:true,
        order:++sendOrder,scope:current&&detail.paneId===current.terminalPaneId?fingerprint(current):null,
        raw:matchable?detail.text:null,matchable,known:new Set(observedIds),nextRead:readSequence+1,
        at:Number.isFinite(detail.startedAt)?detail.startedAt:Date.now(),
        origin:detail.origin,attachments:detail.attachments,...submissionPreview(detail)});
      // A message sent from just above the end is shown at once. With Keep my place, a reader who
      // sees Latest has left the end, also after coming part of the way back down. An earlier send
      // can have left less than 45 px below a place that is kept.
      leftEnd=afterSending()==='keep'&&(endGap()>=45||leftEnd)&&!el('.conversation-bottom').hidden&&!motion?.followingReply();
      renderSubmissions();empty.hidden=true;
      if(presented&&nearBottom())detail.onPresented?.();
    });
    listen(document,'oc:prompt-send-cancelled',event=>{
      const attempt=event.detail?.attemptId;
      if(sending.delete(attempt)){
        if(coalescingRecord?.deferred?.attemptId===attempt)coalescingRecord=null;
        renderSubmissions();
      }
    });
    listen(document,'oc:prompt-submitted',event=>{
      const detail=event.detail,attempt=detail?.attemptId;
      const pending=attempt&&sending.get(attempt);if(pending)sending.delete(attempt);
      if(!opened||!enabled||detail?.name!==agent||attempt&&!pending){if(pending)renderSubmissions();return;}
      if(typeof detail.text==='string'&&typeof detail.id==='string'&&!submissions.some(item=>item.id===detail.id)){
        const text=normalizePrompt(detail.text);
        const presentation=pending?{reference:pending.reference,quotes:pending.quotes,sticker:pending.sticker,voice:pending.voice,notes:pending.notes,preview:pending.preview}:submissionPreview(detail);
        submissions.push({id:detail.id,attemptId:pending?attempt:null,name:agent,at:Number.isFinite(detail.submittedAt)?detail.submittedAt:Date.now(),
          text:text.slice(0,65536),raw:detail.text.length<=65536?detail.text:null,
          length:text.length,matchable:text.length<=65536,attachments:pending?.attachments,...presentation,
          order:pending?.order,scope:pending?.scope,
          known:pending?pending.known:new Set(observedIds),uncertain:new Set(),
          nextRead:pending?pending.nextRead:readSequence+1,queuedAt:pending?.queuedAt,withdrawn:pending?.withdrawn,
          broadcastCount:detail.broadcastCount,queueAction:detail.queueAction,queueHint:detail.queueHint,overtaken:pending?.overtaken});
        if(pending){
          let landings;
          changeTail(()=>{landings=reconcileSubmissions(receiptHistory(attempt),'newer',readSequence,observedIds,null,pending);});
          for(const [row,flight] of landings)motion?.flyPrompt(row,flight,flight.remaining);
        }else renderSubmissions();
        empty.hidden=true;
        const speakers=[...eventsEl.querySelectorAll('.conversation-event[data-role="assistant"][data-kind="text"]:not([hidden]) .conversation-speaker')];
        motion?.acknowledge(speakers.at(-1));
        screen.classList.add('conversation-just-submitted');clearTimeout(flashTimer);
        flashTimer=setTimeout(()=>{flashTimer=0;screen.classList.remove('conversation-just-submitted');},1800);
      }
      if((carried||(getContext()||{}).switching)&&!nearBottom())return; // Sent when the switch began, and the person reads further up since.
      if(!presented){followPending=true;return;}
      preview?.closeAfterReply();
      // Finish the in-flight page first; an older page may trim the newest
      // events and pause polling. Its finally must still honour this request.
      // A held poll began before this send: end it, so the record of the send
      // is read by a request that started after it.
      if(busy){followPending=true;if(holding)controller?.abort();return;}
      followSubmitted();
    });
    function userScroll(){downKey=false;motion?.stopFollowing();clearTimeout(layoutTimer);cancelAnimationFrame(layoutFrame);layoutTimer=layoutFrame=0;layoutPending=restoring=false;layoutScroll=null;panel.dataset.conversationLayout='settled';userScrolling=true;lastUserScrollAt=performance.now();const r=screen.getBoundingClientRect();lastWidth=r.width;lastHeight=r.height;}
    listen(scroll,'wheel',event=>{userScroll();if(detached&&event.deltaY>=0&&nearEnd())load('newer');},{passive:true});listen(scroll,'touchstart',userScroll,{passive:true});listen(scroll,'pointerdown',userScroll,{passive:true});
    listen(scroll,'keydown',event=>{
      if(!['ArrowUp','ArrowDown','PageUp','PageDown','Home','End',' '].includes(event.key))return;
      userScroll();downKey=['ArrowDown','PageDown','End'].includes(event.key)||event.key===' '&&!event.shiftKey;
    });
    let previousScrollTop=scroll.scrollTop,previousScrollHeight=scroll.scrollHeight;
    listen(scroll,'scroll',()=>{
      const top=scroll.scrollTop,height=scroll.scrollHeight;
      // Collapsing content can clamp the viewport to the end without the
      // reader moving downward. Keep that retained window paused.
      const movedDown=top>previousScrollTop&&height>=previousScrollHeight;
      previousScrollTop=top;previousScrollHeight=height;
      if(!presented)return;
      noteMove();position();
      if(userScrolling){
        remember();
        if(opened&&enabled&&detached&&movedDown){if(nearEnd())load('newer');}
        else if(opened&&enabled&&paused&&movedDown&&nearBottom())resumePaused();
      }
    },{passive:true});
    listen(window,'resize',()=>{closeNotice();paintStatus();layoutChanged();});
    const layoutObserver=new ResizeObserver(layoutChanged);
    layoutObserver.observe(panel);
    // Latest changes the scroll padding. Observe the viewport size so the
    // button cannot schedule another scroll restoration through that padding.
    layoutObserver.observe(scroll,{box:'border-box'});
    layoutObserver.observe(eventsEl);
    const submissionObserver=new ResizeObserver(paintSubmissionExpansion);submissionObserver.observe(pendingEl);
    listen(document,'oc:stage-agent',context);
    listen(document,'oc:focus-agent',context);
    listen(document,'oc:agents',context);
    listen(document,'oc:reader-activity',()=>{if(opened&&presented)paintTail(getContext()||{});});
    // A click may fold something on purpose; do not hold the room it frees.
    listen(scroll,'click',()=>{heldTail=null;},true);
    // A hidden tab keeps no held poll: end one that is waiting, so its
    // browser connection and the server's slot are returned at once.
    listen(document,'oc:reader-connection',resetReplyMotion);
    listen(window,'offline',resetReplyMotion);
    listen(window,'online',resetReplyMotion);
    listen(document,'visibilitychange',()=>{if(document.hidden){resetReplyMotion();quotes.releaseVoice();}preview?.setVisible(opened&&presented&&!document.hidden,{covered:opened&&presented});paintActivity();paintLiveText();if(document.hidden){clearTimeout(timer);timer=0;if(holding)controller?.abort();}else if(opened){if(events.size)plan();else load('initial');}});
    preference();paintControls();
    return Object.freeze({open,close,relocate,canPin,find(){if(opened&&presented)(record?.view.find||finder?.show)?.();},follow:asked=>finder?.follow(asked),findBox:finder?.box,revealSticker,reconcile:context,get opened(){return opened;},get panel(){return panel;},refresh:()=>load(events.size?'newer':'initial'),
      previewSticker,setStartup,
      async pinFile(file){await initialRead;return filePin?.adopt(file);},
      stickerRefs:()=>[...events.values()].reverse().flatMap(event=>event.references?.map(ref=>ref.id)||[]),
      saveReading:()=>storeReading(events.size?readingPosition():pendingPosition||storedReading()),
      dispose(){releaseFarRows();closeRecord();finder?.dispose();stopPathLinks?.();ops.planners.delete(plan);cancelAnimationFrame(tableFrame);layoutObserver.disconnect();submissionObserver.disconnect();clearTimeout(layoutTimer);cancelAnimationFrame(layoutFrame);close({focus:false});preview?.dispose();motion?.dispose();clearSubmissions();stop();listeners.forEach(remove=>remove());panel.remove();notices.remove();noticeMenu.remove();expandButton.remove();screen.classList.remove('conversation-enabled','conversation-full');}});
  }
  function mountWorkspace({getContext,getSlots,filesOnly=()=>false,getOwner=name=>getContext(name)?.terminalPaneId,activate,defaultView=()=> 'terminal',initialOpen=()=>undefined,...options}){
    const screen=document.querySelector('.screen'),toggle=document.getElementById('conversationToggle');
    // Keep one reader per live pane. A split cell is only a display destination.
    // Detached readers retain bounded DOM/cursors; inactive readers do not poll.
    const views=new Map();let sequence=0,syncing=false,coveragePending=false;
    function coverageChanged(){
      // Parking one full reader briefly uncovers the terminal under the next one.
      if(syncing)coveragePending=true;
      else options.onCoverageChange?.();
    }
    const enabled=()=>{try{return localStorage.getItem(KEY)==='1';}catch(_){return false;}};
    const current=()=>views.get(getContext()?.name)?.view;
    function paint(){
      const view=current();screen.classList.toggle('conversation-enabled',enabled());
      toggle.hidden=!enabled();toggle.setAttribute('aria-expanded',String(Boolean(view?.opened)));
      toggle.setAttribute('aria-pressed',String(Boolean(view?.opened)));
      toggle.title=view?.opened?'Close Reader':'Reader';toggle.setAttribute('aria-label',toggle.title);
      toggle.setAttribute('aria-controls',view?.panel.id||'conversationPanel');
    }
    function create(name,owner){
      const park=document.createElement('div'),control=document.createElement('button'),expandControl=document.createElement('button');
      control.type='button';control.className='oc-btn oc-btn--standard oc-btn--s split-history-toggle';
      control.innerHTML=root.OrreryIcons?.markup('reader')||readerIcon;
      control.title='Reader';control.setAttribute('aria-label','Reader');control.setAttribute('aria-expanded','false');
      const id='conversationPanel-'+(++sequence);control.setAttribute('aria-controls',id);park.append(control,expandControl);
      control.addEventListener('mousedown',event=>event.stopPropagation());control.addEventListener('pointerdown',event=>event.stopPropagation());
      const view=mount({...options,host:park,control,expandControl,panelId:id,getContext:()=>getContext(name),
        onCoverageChange:coverageChanged,
        focusControl:()=>control.getClientRects().length?control:toggle,
        onActivate:()=>{if((getContext()||{}).name!==name)activate(name);},onState:paint});
      view.relocate(park,{visible:false});
      const entry={name,owner,view,park,host:park,control,expandControl,visible:false,initialViewPending:true};views.set(name,entry);return entry;
    }
    function sync(){
      if(syncing)return;syncing=true;
      try{
        const active=enabled(),layout=active?getSlots():[];
        for(const [name,entry] of views){
          if(active&&getOwner(name)===entry.owner){entry.view.reconcile();continue;}
          entry.view.dispose();entry.control.remove();entry.host.classList.remove('conversation-cell');views.delete(name);
        }
        // With no selected pane, park every reader outside the visible split.
        const selected=getContext()?.name;
        if(active){
          for(const name of new Set([...layout.map(slot=>slot.name),selected].filter(Boolean))){
            const owner=getOwner(name);if(owner&&!views.has(name))create(name,owner);
          }
        }
        const targets=new Map(layout.map(slot=>[slot.name,slot]));
        if(active&&!layout.length&&!filesOnly()&&views.has(selected))targets.set(selected,{host:screen});
        // Remove old host decorations before any reader enters the shared screen.
        // A visible-to-visible move must not abort its in-flight read/preview.
        for(const [name,entry] of views){
          const target=targets.get(name);
          if(target&&entry.host===target.host&&entry.view.panel.parentElement===target.host)continue;
          entry.host.classList.remove('conversation-cell');
          entry.view.relocate(entry.park,{visible:false,suspend:!target});
          if(entry.control.parentElement!==entry.park)entry.park.appendChild(entry.control);
          if(entry.expandControl.parentElement!==entry.park)entry.park.appendChild(entry.expandControl);
          entry.host=entry.park;entry.visible=false;
        }
        screen.classList.toggle('conversation-enabled',active);
        for(const [name,target] of targets){
          const entry=views.get(name);if(!entry)continue;
          if(target.host!==screen){
            target.host.classList.add('conversation-cell');const controls=target.controlHost||target.host;
            if(entry.control.parentElement!==controls)controls.insertBefore(entry.control,controls.firstChild);
          }
          // Re-inserting a focused button drops its focus on every roster update.
          const before=target.host===screen||!screen.classList.contains('split-pane-headers')?toggle:entry.control;
          if(before.nextSibling!==entry.expandControl)before.after(entry.expandControl);
          entry.view.relocate(target.host,{visible:true,focus:name===selected,noticeAnchor:target.host===screen||!screen.classList.contains('split-pane-headers')?toggle:entry.control});entry.host=target.host;entry.visible=true;
          if(entry.initialViewPending){
            entry.initialViewPending=false;
            const mode=defaultView();
            const openByDefault=(mode==='reader'||mode==='reader-full')&&READER_PROGRAMS.has(getContext(name)?.program);
            if(initialOpen(name)??openByDefault){
              entry.view.open({automatic:true,full:mode==='reader-full'});
            }
          }
        }
        paint();
      }finally{
        syncing=false;
        if(coveragePending){coveragePending=false;options.onCoverageChange?.();}
      }
    }
    toggle.addEventListener('click',()=>{sync();const view=current();if(view)view.opened?view.close():view.open();});
    for(const event of ['oc:stage-agent','oc:focus-agent','oc:agents','oc:prefs-changed'])document.addEventListener(event,sync);
    document.addEventListener('oc:backend-reload',()=>{
      for(const {view,visible} of views.values())if(visible&&view.opened)view.saveReading();
    });
    document.getElementById('conversationEnabled').addEventListener('change',event=>{
      try{localStorage.setItem(KEY,event.target.checked?'1':'0');}catch(_){}sync();
    });
    window.addEventListener('storage',event=>{if(event.key===KEY)sync();});window.addEventListener('resize',sync);
    sync();
    return Object.freeze({open:()=>{sync();current()?.open();},find(){sync();const view=current();view?.open();view?.find();},revealSticker:target=>current()?.revealSticker(target),
      previewSticker:(...args)=>current()?.previewSticker(...args),
      setStartup:name=>{for(const entry of views.values())entry.view.setStartup(entry.name===name);},
      pinFile:file=>current()?.pinFile(file),
      stickerRefs:name=>views.get(name)?.view.stickerRefs()||[],
      close:()=>current()?.close(),refresh:()=>current()?.refresh(),
      canPin:name=>views.get(name)?.view.canPin()!==false,
      follow:(name,asked)=>{
        const view=views.get(name)?.view;if(!view?.opened)return false;
        view.follow(asked);return true;
      },
      openState:name=>{
        const entry=views.get(name);
        return entry?.owner===getOwner(name)?entry?.view.opened:undefined;
      }});
  }
  root.OrreryConversation=Object.freeze({mount,mountWorkspace,KEY,yieldHolds,trackFetch,userRequest});
})(window);
