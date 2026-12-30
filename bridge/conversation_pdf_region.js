/* Notes on a saved PDF: select its text, or draw around a figure or table.
   The current Reader grants all document access.
   Keep this disabled until the existing Composer calls verifyForSend before transport. */
(function(root){
  'use strict';
  const PATH='/telemetry/conversation/markdown-note', SHA=/^[0-9a-f]{64}$/u;
  const PNG_LIMIT=8*1024*1024, SCALE=10000, proofs=new WeakMap();
  // The reply box owns the notes; every open page view draws the ones made on it.
  const views=new Set();let staged=[],composer=null,noteNumber=0;
  // Notes being written when their page view went away, until the same
  // conversation opens the same file again: the text, its place, the version that
  // place belongs to and the number of the note being edited. This window only.
  const drafts=new Map(),tokens=new Map(),sent=new Set(); // sent: note numbers
  // Pass closed editors to the next document in this tab only. Do not store
  // PDF text, file grants, attachments or page-local note numbers.
  const reloadStorage='orrery.pdf-editors.v1';
  let reloading=[];
  try{
    const raw=root.sessionStorage.getItem(reloadStorage);
    if(raw){
      root.sessionStorage.removeItem(reloadStorage);
      if(root.performance.getEntriesByType('navigation')[0]?.type==='reload'){
        reloading=JSON.parse(raw).filter(d=>typeof d?.reloadKey==='string'&&typeof d.text==='string'&&
          Array.isArray(d.place?.boxes)&&Number.isInteger(d.place.boxes[0]?.page));
      }
    }
  }catch(_){/* Storage may be disabled. */}
  root.addEventListener?.('pagehide',event=>{
    if(event.persisted)return;
    const next=reloading.slice();
    for(const list of drafts.values())for(const {reloadKey,pinned,text,version,place,written} of list){
      if(reloadKey&&text.trim())next.push({reloadKey,pinned,text,version,written:pinned?written:'',
        place:{boxes:place.boxes,ends:place.ends}});
    }
    try{if(next.length)root.sessionStorage.setItem(reloadStorage,JSON.stringify(next));}catch(_){}
  });
  // One file of one conversation is one document to the reply box, however often
  // it is reopened, and its notes are current while a view of it is open.
  const documentToken=key=>{if(!tokens.has(key))tokens.set(key,Symbol('pdf-file'));return tokens.get(key);};
  const openFor=key=>[...views].some(view=>view.key===key&&view.current());
  function syncNotes(notes,actions){
    staged=notes;composer=actions;
    // A draft editing a note that was removed or sent goes with that note.
    for(const [key,list] of drafts){
      const owner=root.pinDeck?.owner();
      if(owner&&!key.startsWith('['+JSON.stringify(owner)+','))continue;
      keepList(key,list.filter(draft=>!draft.note||proofOf(draft.note)));
    }
    for(const view of views)view.sync();
  }
  // The reply box's note with this number, if it is still there.
  const proofOf=number=>staged.find(note=>proofs.get(note.pdfRegionProof)?.number===number)?.pdfRegionProof;
  const keepList=(key,list)=>{if(list.length)drafts.set(key,list);else drafts.delete(key);};
  // How to show the pages of the PDF on screen while they are closed, by its file.
  const closed=new Map();
  function showsPages(key,show){closed.set(key,show);return ()=>{if(closed.get(key)===show)closed.delete(key);};}
  // True once the note is open at its place; a promise of that when its pages have to open first.
  function openNote(proof){
    const open=()=>[...views].some(view=>view.open(proof));
    if(open())return true;
    const show=closed.get(proofs.get(proof)?.key);
    return show?Promise.resolve(show()).then(open):false;
  }
  // How the reply box, and so the agent, is told about a place.
  function inside(lines,[l,t,r,b]){
    let text='';
    for(const {chars,box:[x,y,u,v]} of lines){
      if(x<l||y<t||u>r||v>b)continue;
      text+=(text?' ':'')+chars.join('');
      if(text.length>300&&Array.from(text).length>300)return Array.from(text).slice(0,300).join('')+'…';
    }
    return text;
  }
  function areaDetails({box:[l,t,r,b],excerpt}){
    return ' left '+l/100+'–'+r/100+'%, top '+t/100+'–'+b/100+'%.'+(excerpt?' PDF text wholly inside: '+excerpt:'');
  }
  const wording=(chosen,version)=>chosen.kind==='area'?{
    heading:'PDF area · page '+chosen.page+' · TeX location unverified',
    text:'PDF area: physical page '+chosen.page+'; rotated CropBox top-left; scale 10000; x0,y0,x1,y1='+
      chosen.box.join(',')+'; saved PDF SHA-256 '+version+'.'+areaDetails(chosen)}:{
    heading:'PDF text · page '+chosen.from+(chosen.to>chosen.from?'–'+chosen.to:'')+' · TeX location unverified',
    text:chosen.text};
  const pageOk=value=>Number.isInteger(value)&&value>=1&&value<=9999;
  const TOKEN=/^[A-Za-z0-9_-]{32}$/u;
  const rectOf=el=>{const {left,top,width,height}=el.getBoundingClientRect();return {left,top,width,height};};
  const sameRect=(a,b)=>Object.keys(a).every(key=>a[key]===b[key]);
  function point(box,x,y){
    if(![box.left,box.top,box.width,box.height,x,y].every(Number.isFinite)||box.width<=0||box.height<=0)return null;
    const u=x-box.left,v=y-box.top;
    if(u<0||v<0||u>box.width||v>box.height)return null;
    return [Math.round(SCALE*u/box.width),Math.round(SCALE*v/box.height)];
  }
  function area(a,b){
    if(!a||!b)return null;
    const x0=Math.min(a[0],b[0]),y0=Math.min(a[1],b[1]),x1=Math.max(a[0],b[0]),y1=Math.max(a[1],b[1]);
    return x1>x0&&y1>y0?[x0,y0,x1,y1]:null;
  }
  function grantOf(note){
    if(note&&Object.hasOwn(note,'media'))return Object.keys(note).length===1&&
      typeof note.media==='string'&&TOKEN.test(note.media)?Object.freeze({media:note.media}):null;
    if(typeof note?.document!=='string'||!TOKEN.test(note.document)||
       typeof note.target!=='string'||!note.target||note.target.length>2000||
       (note.wiki!==undefined&&typeof note.wiki!=='boolean'))return null;
    return Object.freeze({document:note.document,target:note.target,...(note.wiki===undefined?{}:{wiki:note.wiki})});
  }
  function raster(value,page){
    if(value?.ok!==true||value.kind!=='pdf-page'||value.mime!=='image/png'||value.page!==page||
       !Number.isInteger(value.width)||!Number.isInteger(value.height)||value.width<1||value.height<1||
       value.width>1600||value.height>1600||value.width*value.height>2000000||
       typeof value.pdf_version!=='string'||!SHA.test(value.pdf_version)||
       typeof value.data!=='string'||value.data.length>Math.ceil(PNG_LIMIT/3)*4)return null;
    try{
      const raw=root.atob(value.data);
      if(raw.length<33||raw.length>PNG_LIMIT)return null;
      const bytes=Uint8Array.from(raw,char=>char.charCodeAt(0)), info=new DataView(bytes.buffer);
      if(info.getUint32(0)!==0x89504e47||info.getUint32(4)!==0x0d0a1a0a||
         info.getUint32(8)!==13||info.getUint32(12)!==0x49484452||
         info.getUint32(16)!==value.width||info.getUint32(20)!==value.height)return null;
      const pages=Number.isInteger(value.pages)&&value.pages>=page&&value.pages<=9999?value.pages:null;
      return {blob:new root.Blob([bytes],{type:'image/png'}),page,width:value.width,height:value.height,version:value.pdf_version,
        pages,lines:pages===null?Object.assign([],{nativeSpeech:true}):textLines(value.lines),links:pages===null?[]:linksOf(value.links,pages)};
    }catch(_){return null;}
  }
  // Links lead to a web page or to a place in the same PDF; anything else is not one.
  function linksOf(value,pages){
    return (Array.isArray(value)?value:[]).slice(0,500).filter(link=>
      Array.isArray(link?.box)&&link.box.length===4&&link.box.every(n=>Number.isInteger(n)&&n>=0&&n<=SCALE)&&
      (typeof link.url==='string'?/^https?:\/\/[^\s]+$/iu.test(link.url)&&link.url.length<=2048:
        Number.isInteger(link.page)&&link.page>=1&&link.page<=pages&&Number.isInteger(link.y)&&link.y>=0&&link.y<=SCALE));
  }
  const blank=char=>/[\s\p{Cc}]/u.test(char);
  const wide=char=>char>='\u2e80';
  // One entry per run of characters on a line, in reading order (left column first).
  function textLines(value){
    if(!Array.isArray(value))return [];
    const result=[];
    for(const line of value){
      const chars=typeof line?.text==='string'?[...line.text]:[];
      if(!chars.length||!Array.isArray(line.box)||line.box.length!==4||!Array.isArray(line.x)||line.x.length!==chars.length||
         ![...line.box,...line.x].every(n=>Number.isInteger(n)&&n>=0&&n<=SCALE)||!Number.isInteger(line.start)||line.start<0)return [];
      result.push({chars,box:line.box,x:line.x,start:line.start,turn:line.turn||0});
    }
    // Keep PDFKit offsets when the page may exceed the JS layout or split
    // limit. Allow two separator characters per line before laying it out.
    if(!root.OC?.usePdfJs?.()&&!value.speechOnly&&
       (result.length>2000||value.reduce((n,line)=>n+line.text.length+2,0)>32000)){
      result.nativeSpeech=true;
      return result;
    }
    // Keep selection in the renderer's order. Both PDFKit and PDF.js use
    // the same playback offsets for seeking, speech and the yellow marker.
    const reading=value.speechOnly?.length?result.slice():result;
    for(const {text,box,turn,start} of value.speechOnly??[])reading.push({chars:[...text],box,turn,start});
    if(value.incomplete)result.incomplete=reading.incomplete=true;
    result.reading=root.OrreryPdfSpeech?.indexPage(reading);
    return result;
  }
  // Advances run along the displayed baseline, including rotated PDF.js pages.
  const along=({turn=0},x,y)=>[x,y,SCALE-x,SCALE-y][turn];
  const lineEnd=({box:[l,t,r,b],turn=0})=>[r,b,SCALE-l,SCALE-t][turn];
  function spanBox(line,i,j){
    const {box:[l,t,r,b],x,turn=0}=line;
    const a=x[i],z=Math.max(a+1,x[j]??lineEnd(line));
    return [[a,t,z,b],[l,a,r,z],[SCALE-z,t,SCALE-a,b],[l,SCALE-z,r,SCALE-a]][turn];
  }
  function textPosition(lines,[x,y],ratio=1){
    let best=null;
    lines.forEach((line,index)=>{
      const [x0,y0,x1,y1]=line.box,dx=Math.max(x0-x,0,x-x1),dy=Math.max(y0-y,0,y-y1)*ratio,far=Math.hypot(dx,dy);
      if(!best||far<best.far)best={far,index};
    });
    if(!best)return null;
    const line=lines[best.index];
    let at=0;
    const pos=along(line,x,y),end=lineEnd(line);
    while(at<line.chars.length&&pos>(line.x[at]+(line.x[at+1]??end))/2)at++;
    return {line:best.index,at};
  }
  function joinText(parts){
    let text='';
    for(const part of parts){
      const next=part.trim();
      if(!next)continue;
      if(text&&!(wide([...text].at(-1))&&wide([...next][0])))text+=' ';
      text+=next;
    }
    return text;
  }
  // Places for reading aloud. `at` counts the page's visible characters, as the
  // page reader does; the order of the lines is the reading order.
  function inked(lines){
    const all=[];
    lines.forEach((line,index)=>{
      let at=line.start;
      line.chars.forEach((char,i)=>{if(!blank(char))all.push({char,at:at++,line:index,i});});
    });
    return all;
  }
  const textFrom=(lines,all,k)=>({at:all[k].at,
    text:[...lines[all[k].line].chars.slice(all[k].i).join('')].filter(char=>!blank(char)).slice(0,40).join('')});
  // Japanese and full-width stops end a sentence, but not the full-width point in a number.
  const ends=(all,k)=>/[\u3002\uff0e\uff01\uff1f!?]/u.test(all[k].char)&&!(all[k].char==='\uff0e'&&/\p{Nd}/u.test(all[k+1]?.char??''))||
    all[k].char==='.'&&all[k+1]?.line!==all[k].line;
  const speech=Object.freeze({
    length:lines=>inked(lines.reading??lines).reduce((max,item)=>Math.max(max,item.at+1),0),
    // The start of the sentence holding `at`, or of the one `back` characters before it.
    sentence(lines,at,back=0){
      if(lines.reading!==undefined)lines=root.OrreryPdfSpeech.readingOrder(lines,at)??[];
      const all=inked(lines);
      let k=all.findIndex(item=>item.at===at);
      if(k<0)k=all.findIndex(item=>item.at>at);
      if(k<0)k=all.length-1;
      if(k<0||back&&k===0)return null;
      k=Math.max(0,k-back);
      while(k>0&&!ends(all,k-1)){
        if(all[k].line!==all[k-1].line&&lines[all[k].line].separator==='\n\n')break;
        k--;
      }
      return textFrom(lines,all,k);
    },
    after(lines,to){
      if(lines.reading!==undefined)lines=root.OrreryPdfSpeech.readingOrder(lines,to-1)??[];
      const all=inked(lines),k=all.findIndex(item=>item.at===to-1);
      return k>=0&&k+1<all.length?textFrom(lines,all,k+1):null;
    },
    boxes(lines,spans){
      const result=[];
      for(const line of lines){
        const chars=inked([line]);
        for(const [from,to] of spans){
          const hit=chars.filter(item=>item.at>=from&&item.at<to);
          if(!hit.length)continue;
          result.push(spanBox(line,hit[0].i,hit.at(-1).i+1));
        }
      }
      return result;
    },
  });
  // Searching ignores case, width and spaces, so words broken over lines are found too.
  const folded=(text,skip=blank)=>[...text].filter(char=>!skip(char)).flatMap(char=>[...char.normalize('NFKC').toLowerCase()]);
  // The lines as one text. `at` has the line and character of every UTF-16 unit of it.
  function foldLines(lines,skip){
    const chars=[];
    lines.forEach((line,index)=>line.chars.forEach((char,i)=>{for(const c of folded(char,skip))chars.push({c,line:index,i});}));
    return {text:chars.map(item=>item.c).join(''),at:chars.flatMap(item=>Array(item.c.length).fill(item))};
  }
  /* A word broken over two lines has a hyphen there, which goes when the lines change. Any other
     one is a sign or part of a word. `inside` leaves out those inside words too, because a word
     that has one can be broken there. */
  function foldWords(lines,inside=false){
    const {text,at}=foldLines(lines,char=>blank(char)||char==='\u00ad'),letter=char=>/\p{L}/u.test(char??'')&&!wide(char);
    const kept=at.map((_,k)=>k).filter(k=>!(/[-\u2010]/u.test(text[k])&&letter(text[k-1])&&letter(text[k+1])&&
      (inside||at[k].line!==at[k+1].line)));
    return {text:kept.map(k=>text[k]).join(''),at:kept.map(k=>at[k])};
  }
  function findText(lines,query){
    const want=folded(query).join(''),result=[];
    if(!want)return result;
    const {text,at}=foldLines(lines);
    for(let from=text.indexOf(want);from>=0;from=text.indexOf(want,from+want.length)){
      const boxes=[];
      for(const {line,i} of at.slice(from,from+want.length)){
        const last=boxes.at(-1);
        if(last?.line===line)last.box=spanBox(lines[line],last.i,i+1);
        else boxes.push({line,i,box:spanBox(lines[line],i,i+1)});
      }
      result.push(boxes.map(item=>item.box));
    }
    return result;
  }
  async function verify(scope,version,current,outerSignal){
    if(!scope.current()||!current()||outerSignal?.aborted||scope.version!==version)return false;
    const controller=new root.AbortController();
    let timer;
    let abort;
    const stop=new Promise(resolve=>{
      abort=()=>{controller.abort();resolve(false);};
      if(outerSignal)outerSignal.addEventListener('abort',abort,{once:true});
      timer=root.setTimeout(abort,3000);
    });
    try{
      const result=await Promise.race([stop,Promise.resolve().then(()=>{
        if(controller.signal.aborted||!scope.current()||!current())return false;
        return scope.request({pdf_version:version},controller.signal);
      })]);
      return !controller.signal.aborted&&scope.current()&&current()&&result?.ok===true&&Object.keys(result).length===1;
    }catch(_){return false;}
    finally{root.clearTimeout(timer);outerSignal?.removeEventListener('abort',abort);}
  }
  /* Only call with internal Composer notes, never public DTOs or receipt data. */
  async function verifyForSend(notes,stillOwnsDraft,{signal,peerVerify}={}){
    if(!Array.isArray(notes)||typeof stillOwnsDraft!=='function'||stillOwnsDraft()!==true||signal?.aborted)return false;
    const checked=new Map();
    for(const note of notes){
      if(!note||!Object.hasOwn(note,'pdfRegionProof'))continue;
      const item=proofs.get(note.pdfRegionProof);
      if(!item||note.path!==item.scope.filePath||note.text!==item.text)return false;
      const {scope,version}=item;
      if(checked.has(scope)){
        if(checked.get(scope)!==version)return false;
        continue;
      }
      const detached=scope.closed?.()&&scope.grant;
      const verifier=peerVerify?{version,current:stillOwnsDraft,request:(fields,signal)=>
        peerVerify({...scope.grant,...fields},signal)}:detached?{version,current:stillOwnsDraft,request:(fields,signal)=>
        new root.OrreryConversationSource.Source().pathRequest(PATH,{...detached,...fields},{signal})}:scope;
      if(!await verify(verifier,version,stillOwnsDraft,signal))return false;
      checked.set(scope,version);
    }
    // Remembered so that a note leaving the reply box can be told from a removed one.
    for(const note of notes)if(note?.pdfRegionProof)sent.add(proofs.get(note.pdfRegionProof)?.number);
    return true;
  }
  // ---- what changed when a file was saved again ---------------------------
  const RUN=10;
  const plain=line=>foldWords([line],true).text;
  // The top and the bottom of a page, where its number and the title of the paper can stand.
  const atEdge=({box})=>box[3]<=1000||box[1]>=9000;
  /* The words of the old file: each page as one text, its lines, and every RUN characters in a
     row. The end of a page and the start of the next one are one text too, without page numbers
     and what else stands at the edge of more than one page. */
  function wordsBefore(pages){
    const texts=[],known=new Set(),runs=new Set(),name=line=>plain(line).replace(/\p{N}/gu,'');
    const edges=[...pages.values()].flatMap(({lines})=>[...new Set(lines.filter(atEdge).map(name))]);
    const body=({lines})=>foldWords(lines.filter(line=>!atEdge(line)||
      /\p{L}/u.test(name(line))&&edges.indexOf(name(line))===edges.lastIndexOf(name(line))),true).text;
    for(const [number,{lines}] of pages){
      const {text,at}=foldWords(lines,true),next=pages.get(number+1);
      texts.push(text);
      if(next)texts.push(body({lines}).slice(-2*RUN)+body(next).slice(0,2*RUN));
      for(let i=0,end;i<at.length;i=end){for(end=i+1;at[end]?.line===at[i].line;)end++;known.add(text.slice(i,end));}
    }
    for(const text of texts)for(let i=0;i+RUN<=text.length;i++)runs.add(text.slice(i,i+RUN));
    return {texts,runs,lines:known};
  }
  /* Where a page has words that the old file does not have, as boxes. Words that only moved or
     broke over the lines in another way are in it. Where words were taken out, the characters on
     both sides of the gap stand for them. `now` gives the texts of the new pages read so far. */
  function changedBoxes(lines,old,now){
    const {text,at}=foldWords(lines,true),length=text.length;
    const lit=new Uint8Array(length).fill(1),seams=[];
    for(let i=0,last=-1;i+RUN<=length;i++)if(old.runs.has(text.slice(i,i+RUN))){
      // The old file has what is on both sides of this place, but not together.
      if(last>=0&&i>last+1&&i<=last+RUN)seams.push(last+RUN-1);
      lit.fill(0,i,i+RUN);last=i;
    }
    for(let i=0,end;i<length;i=end){
      for(end=i+1;end<length&&at[end].line===at[i].line;)end++;
      const own=text.slice(i,end);
      // The number of an added page is not a change.
      if(old.lines.has(own)||/^[\p{N}\p{P}]{1,9}$/u.test(own)&&atEdge(lines[at[i].line]))lit.fill(0,i,end);
    }
    // Lines that follow each other in one paragraph, not a caption or the next column.
    const follows=(a,b)=>a===b||b.box[1]>a.box[1]&&b.box[1]-a.box[3]<1.5*(a.box[3]-a.box[1])&&a.box[0]<b.box[2]&&b.box[0]<a.box[2];
    let read=null;
    const takenOut=i=>{
      const before=text.slice(Math.max(0,i+1-RUN),i+1);
      return before.length===RUN&&old.texts.some(was=>{
        const from=was.indexOf(before),gone=from<0?'':was.slice(from+RUN,from+2*RUN);
        return gone.length===RUN&&!(read??=now()).some(page=>page.includes(gone));
      });
    };
    for(const i of seams)if(follows(lines[at[i].line],lines[at[i+1].line])&&takenOut(i))lit[i]=lit[i+1]=1;
    const marks=lines.map(()=>[]),boxes=[],letter=char=>/[\p{L}\p{N}.]/u.test(char)&&!wide(char);
    at.forEach(({line,i},k)=>{if(lit[k]&&marks[line].at(-1)!==i)marks[line].push(i);});
    marks.forEach((found,index)=>{
      const {chars}=lines[index];
      for(let k=0;k<found.length;k++){
        let from=found[k],to=from;
        while(k+1<found.length&&found[k+1]-to<=3)to=found[++k];
        // Whole words and numbers, where words have spaces between them.
        while(from>0&&letter(chars[from])&&letter(chars[from-1]))from--;
        while(to+1<chars.length&&letter(chars[to])&&letter(chars[to+1]))to++;
        boxes.push(spanBox(lines[index],from,to+1));
      }
    });
    return boxes;
  }
  const sameWords=(a,b)=>a.length===b.length&&a.every((line,i)=>plain(line)===plain(b[i])&&line.box.every((n,k)=>n===b[i].box[k]));
  // Where two pictures of a page differ, as boxes.
  async function changedPicture(...blobs){
    const width=400,cell=10,across=width/cell,images=await Promise.all(blobs.map(blob=>root.createImageBitmap(blob)));
    const height=Math.round(width*images[1].height/images[1].width);
    const [old,now]=images.map(image=>{
      const canvas=root.document.createElement('canvas');canvas.width=width;canvas.height=height;
      const pen=canvas.getContext('2d',{willReadFrequently:true});
      pen.drawImage(image,0,0,width,height);image.close();
      return pen.getImageData(0,0,width,height).data;
    });
    const cells=new Set(),boxes=[];
    for(let i=0;i<now.length;i++)if(Math.abs(now[i]-old[i])>24){
      const pixel=i>>2;cells.add(Math.floor(Math.floor(pixel/width)/cell)*across+Math.floor(pixel%width/cell));
    }
    while(cells.size){
      const [first]=cells,open=[first],xs=[],ys=[];cells.delete(first);
      while(open.length){
        const at=open.pop(),x=at%across,y=Math.floor(at/across);xs.push(x);ys.push(y);
        for(let dy=-2;dy<=2;dy++)for(let dx=-2;dx<=2;dx++)
          if(x+dx>=0&&x+dx<across&&cells.delete((y+dy)*across+x+dx))open.push((y+dy)*across+x+dx);
      }
      boxes.push([Math.min(...xs)*cell/width,Math.min(...ys)*cell/height,(Math.max(...xs)+1)*cell/width,
        (Math.max(...ys)+1)*cell/height].map(n=>Math.min(SCALE,Math.round(n*SCALE))));
    }
    return boxes;
  }
  function regionAnchor(image,clip,box){
    const x=image.left+image.width*box[0]/SCALE,y=image.top+image.height*box[1]/SCALE;
    const right=image.left+image.width*box[2]/SCALE,bottom=image.top+image.height*box[3]/SCALE;
    if(![x,y,right,bottom,clip.left,clip.top,clip.right,clip.bottom].every(Number.isFinite)||
       right<=clip.left||x>=clip.right||bottom<=clip.top||y>=clip.bottom)return null;
    return {left:x,top:y,bottom};
  }
  /* `fill` shows every page in the Edit view; otherwise the button opens the pages below the form.
     With it, `beside` holds the views of the PDF, and `move` turns the browser's own view to a page. */
  function mount({form,beside=null,move=null,source,note,referenceLabel,filePath,getPage,onPage,onPages,onUnavailable,pager=null,isCurrent,stage,regionSendReady=false,fill=false,draftKey=null,reloadKey=null,location=null,openUrl=null,onFree=()=>{},onStale=async()=>false}={}){
    if(regionSendReady!==true||!form?.ownerDocument||typeof source?.pathRequest!=='function'||
       typeof getPage!=='function'||typeof isCurrent!=='function'||typeof stage!=='function')return null;
    let grant=grantOf(note);
    if(!grant)return null;
    const label=grant.media?referenceLabel:grant.target;
    if(typeof label!=='string'||!label||label.length>(grant.media?160:2000)||
       grant.media&&/[/\\\u0000-\u001f\u007f]/u.test(label))return null;
    const owner=root.pinDeck?.owner?.(),durable=owner&&owner!==root.pinDeck?.windowOwner?.()?.id;
    if(draftKey&&reloadKey&&reloading.length){
      const saved=reloading.filter(d=>d.reloadKey===reloadKey);
      if(saved.length){
        reloading=reloading.filter(d=>d.reloadKey!==reloadKey);
        drafts.set(draftKey,saved.map(d=>({...d,afterReload:true,name:label.split('/').at(-1)})));
      }
    }
    const doc=form.ownerDocument, el=(tag,id)=>{const node=doc.createElement(tag);node.className=id;return node;};
    const button=(id,label)=>{const item=el('button','cockpit-control conversation-action '+id);item.type='button';item.textContent=label;return item;};
    const select=button('conversation-pdf-region-open','Select figure or table area');
    const icon=(id,name,label)=>{const item=button(id,'');item.setAttribute('aria-label',label);item.title=label;
      const svg=name==='speech'?root.OrreryPdfSpeech?.speechIcon():root.OrreryIcons?.markup(name);
      if(svg)item.innerHTML=svg;else item.textContent=label;return item;};
    const add=icon('conversation-pdf-region-add','send','Add note');
    const exit=button('conversation-pdf-region-close','Close page view');
    const smaller=button('conversation-pdf-region-zoom','−'),larger=button('conversation-pdf-region-zoom','+');
    // Edit shows the scale between the keys; it also returns to the fitted width.
    const fit=button('conversation-pdf-region-zoom',fill?'100%':'Fit width');
    if(fill){fit.setAttribute('aria-label','Reset zoom');fit.title='Reset zoom';}
    const read=icon('conversation-pdf-region-read','speech','Read from here');read.hidden=true;
    smaller.setAttribute('aria-label','Zoom out');larger.setAttribute('aria-label','Zoom in');
    const section=el('section','conversation-pdf-region'), status=el('p','conversation-pdf-region-status'), said=el('p','conversation-pdf-region-said');
    const tools=el('div','conversation-pdf-region-actions');
    const scroller=el('div','conversation-pdf-region-scroll'), sheet=el('div','conversation-pdf-region-pages');
    // The words of the selection or of the opened note; a drawn area has none.
    const quoted=()=>selected?.kind==='text'&&!selected.lost?selected.text:'';
    const selection=root.OrreryPdfSpeech?.selectionButton(()=>beside,()=>quoted()&&(selected.speechText||quoted()));
    const popup=el('section','conversation-pdf-region-editor'),comment=el('textarea','conversation-reply-edit');
    const cancel=icon('conversation-pdf-region-cancel-note','close','Cancel'),drop=button('conversation-pdf-region-remove-note','Remove');
    popup.setAttribute('aria-label','Note for the selection');popup.setAttribute('role','group');
    comment.setAttribute('aria-label','Instruction for the selection');comment.placeholder='Add a comment…';
    comment.rows=1;comment.maxLength=4096;
    const copy=icon('conversation-pdf-region-copy','copy','Copy text');
    section.setAttribute('aria-label','PDF pages for notes');status.setAttribute('role','status');said.setAttribute('role','status');
    if(fill)select.setAttribute('aria-pressed','false');else select.setAttribute('aria-expanded','false');
    popup.style.visibility='hidden';
    section.classList.toggle('conversation-pdf-region-fill',fill);exit.hidden=fill;
    section.hidden=true;scroller.hidden=true;popup.hidden=true;drop.hidden=true;add.disabled=true;
    scroller.append(sheet);
    const frame=el('div','conversation-pdf-region-body'),thumbs=el('div','conversation-pdf-region-thumbs');
    thumbs.setAttribute('role','group');thumbs.setAttribute('aria-label','Page thumbnails');thumbs.hidden=true;
    frame.append(scroller);section.append(status,frame,popup,said);
    const list=icon('conversation-pdf-region-key','rows','Page thumbnails'),search=icon('conversation-pdf-region-key','search','Find in PDF');
    const finder=el('div','conversation-pdf-region-find'),query=el('input','conversation-reply-edit'),found=el('span','conversation-pdf-region-found-count');
    const previous=icon('conversation-pdf-region-key','chevron-up','Previous match'),next=icon('conversation-pdf-region-key','chevron-down','Next match');
    const unfind=icon('conversation-pdf-region-key','close','Close search');
    list.setAttribute('aria-pressed','false');finder.hidden=true;finder.setAttribute('role','search');
    query.type='text';query.placeholder='Find in PDF';query.maxLength=200;query.setAttribute('aria-label','Find in PDF');found.setAttribute('role','status');
    finder.append(query,found,previous,next,unfind);
    // Edit has no tool row: the page number and the scale float over the page. The
    // thumbnails and their key stand beside every view of the PDF, the browser's own too.
    const float=el('div','conversation-pdf-region-float');
    if(fill){
      tools.classList.add('conversation-pdf-region-scale');tools.append(smaller,fit,larger);
      const more=el('div','conversation-pdf-region-tools');more.append(list,search);
      float.append(more);if(pager)float.append(pager);float.append(tools);
      section.append(finder);beside.prepend(thumbs);beside.append(float);
      for(const node of [thumbs,float])for(const type of ['pointerdown','mousedown','keydown','keyup'])
        node.addEventListener(type,event=>{if(event.key!=='Escape')event.stopPropagation();});
    }else{tools.append(smaller,larger,fit,exit);form.append(select);section.prepend(tools);}
    form.append(section);
    const layout=new root.AbortController();
    const pendingNoteNotice='Add or cancel this PDF note before making another selection.';
    const hintText=()=>areaMode?'Drag around a figure or table to add a note at that spot.':
      pageViews.some(view=>view.page?.lines.length)?'':
      // No page count: there is no text reader, or it failed on this page.
      pageViews.some(view=>view.page&&!view.page.pages)?'The text of this page could not be read, so it cannot be selected. You can still draw an area to add a note.':
      fill?'This page has no selectable text. Drag around a figure or table to add a note.':
      'This page has no selectable text. Use Select figure or table area.';
    // A confirmation lies over the page and leaves after a while, so the page stays where it is.
    let fading=0;
    const flash=text=>{status.textContent=hintText();said.textContent=text;root.clearTimeout(fading);
      fading=root.setTimeout(()=>{said.textContent='';},4000);};
    // Reading aloud: {read(place)} while the playback bar is open.
    let reader=null,spoken=null,loading=new Map();
    let disposed=false,serial=0,request=null,pageViews=[],near=new Set(),drag=null,selected=null,saving=false,placement=0;
    let areaMode=false,zoom=1,shown=1;
    const ZOOMS=[0.5,0.75,1,1.25,1.5,2,3];
    // One request at a time: the page renderer refuses a second one as busy.
    let queue=Promise.resolve(),renderer=null;
    const scope={get grant(){return grant;},referenceLabel:label,filePath:filePath||label,version:null,current:()=>!disposed&&form.isConnected&&isCurrent()===true,
      request:(fields,signal,from=null)=>{
        const run=queue.then(async()=>{
          if(signal?.aborted)throw Error('aborted');
          if(fields.pdf_page&&(root.OC?.usePdfJs?.()||source.peerPdf?.())){
            const module=await import('./conversation_pdfjs.mjs');
            signal.throwIfAborted();
            renderer??=module.createRenderer();
            return renderer.page(fields.pdf_page,from||grant,signal,
              body=>source.pathRequest(PATH,{...(from||grant),...body},{signal}));
          }
          return source.pathRequest(PATH,{...(from||grant),...fields},{signal});
        });
        queue=run.catch(()=>{});
        return run;
      }};
    scope.closed=()=>disposed;
    const commentTools=root.OrreryCommentTools.attach({
      box:popup,textarea:comment,buttons:[copy,selection,read,drop,cancel,add].filter(Boolean),signal:layout.signal,
      onChange:()=>{planPopup();if(root.pinDeck?.enabled())queueMicrotask(()=>{if(commentTools.changed())stageDraft();});},
      onError:message=>{status.textContent=message;root.showToast?.(message,true);},
      mayEdit:()=>!saving&&Boolean(selected)&&scope.current(),
    });
    const active=turn=>turn===serial&&!section.hidden&&scope.current();
    const mine=()=>staged.map((note,index)=>({note,index,item:proofs.get(note.pdfRegionProof)})).filter(({item})=>item?.scope===scope);
    function drawBoxes(layer,{boxes,kind},number,onOpen){
      for(const {page,box} of boxes){
        const view=pageViews.find(item=>item.number===page);
        if(!view)continue;
        const mark=el('div',kind==='area'?'conversation-pdf-region-marker':'conversation-pdf-region-highlight');
        Object.assign(mark.style,{left:box[0]/100+'%',top:box[1]/100+'%',width:(box[2]-box[0])/100+'%',height:(box[3]-box[1])/100+'%'});
        view[layer].append(mark);
      }
      const end=boxes.at(-1),view=number&&end&&pageViews.find(item=>item.number===end.page);
      if(!view)return;
      const tag=el(onOpen?'button':'span','conversation-pdf-region-tag');
      tag.textContent=String(number);
      Object.assign(tag.style,{left:end.box[2]/100+'%',top:end.box[1]/100+'%'});
      if(onOpen){tag.type='button';tag.setAttribute('aria-label','Open note '+number);tag.onclick=onOpen;tag.onpointerdown=event=>event.stopPropagation();}
      view[layer].append(tag);
    }
    // Notes already in the reply box stay on the page with their numbers.
    function paintNotes(){
      for(const view of pageViews)view.notes.replaceChildren();
      for(const {note,index,item} of mine())if(!item.ink&&item.version===scope.version)drawBoxes('notes',item.chosen,index+1,()=>openMine(note.pdfRegionProof));
    }
    function paint(){
      for(const view of pageViews)view.marks.replaceChildren();
      const value=drag?.value||selected;
      if(value&&!value.inkEdit&&!value.proof&&!value.lost)drawBoxes('marks',value,selected?staged.length+1:0);
    }
    function resetSelection(canceled=false){
      commentTools.releaseVoice();
      commentTools.clearNew(canceled,Boolean(selected?.proof));
      drag=selected=null;paint();popup.hidden=true;popup.style.visibility='hidden';
      comment.value=written='';comment.readOnly=false;add.disabled=true;drop.hidden=true;onFree();
    }
    // `written` is the comment as last saved, so an opened note is only pending once it was changed.
    let written='';
    const pending=()=>!popup.hidden&&(comment.value!==written||commentTools.changed());
    function stageDraft(keepQuote=false){
      if(selected?.inkEdit)return saveInk();
      if(!root.pinDeck?.enabled()||!selected||selected.lost||saving||popup.hidden||!scope.current())return;
      const attached=commentTools.entries(),instruction=comment.value;
      if(selected.kind==='text'&&!selected.proof&&!keepQuote&&!instruction.trim()&&!attached.length)return;
      if(selected.proof){
        if(composer?.setComment(selected.proof,instruction,attached)!==true)return;
      }else{
        const chosen=lookAround(selected),version=scope.version,{heading,text}=wording(chosen,version);
        const proof=issueProof(text,version,chosen);
        if(!stage({heading,text,comment:instruction,pdfRegionProof:proof,attachments:attached}))return;
        selected.proof=proof;drop.hidden=false;paint();
      }
      written=instruction;
      if(commentTools.changed())commentTools.load(attached);
    }
    comment.addEventListener('input',()=>{planPopup();stageDraft();});
    // Dictation writes to the overall message without focusing its textarea.
    function keepQuote(){
      if(selected?.kind==='text'&&!selected.proof&&!selected.replaces&&!section.hidden)stageDraft(true);
    }
    const prompt=doc.getElementById('promptInput');
    for(const type of ['focus','input'])prompt?.addEventListener(type,keepQuote,{signal:layout.signal});
    function openPopup(text='',focus=true,attachments=[],baseline=attachments){
      comment.value=written=text;drop.hidden=!selected.proof;add.disabled=false;
      read.hidden=!reader||!selected.start;copy.hidden=!quoted();
      selection?.refresh();
      commentTools.load(attachments,baseline);
      popup.hidden=false;positionPopup();
      if(focus&&popup.style.visibility==='visible')comment.focus({preventScroll:true});
    }
    const reopen=({text,replaces,attachments=[],baseline=attachments})=>openLost(text,replaces,{attachments,baseline});
    /* The text of a note whose place no longer exists, waiting for a new selection. It is
       shown at the top of what is in sight. `saved` is the text the reply box already has. */
    function openLost(text,replaces,{saved='',focus=true,attachments=[],baseline=attachments}={}){
      const top=scroller.getBoundingClientRect().top;
      const view=pageViews.find(({node})=>node.getBoundingClientRect().bottom>top)??pageViews[0];
      const r=view.node.getBoundingClientRect(),y=r.height?Math.min(SCALE-1000,Math.max(0,(top-r.top)/r.height*SCALE)):0;
      selected={lost:true,replaces,start:null,boxes:[{page:view.number,box:[0,y,SCALE,y+1000]}]};
      openPopup(saved,focus,attachments,baseline);comment.value=text;add.disabled=true;planPopup();
      status.textContent='The PDF changed. Select the place again to keep this note.';
    }
    const askPlace=({note,item},focus)=>openLost(note.comment||'',item.number,{saved:note.comment||'',focus,attachments:note.attachments||[]});
    // One at a time, without moving the pages or taking the keyboard.
    function askNext(){
      const gone=!section.hidden&&popup.hidden&&!drag&&mine().find(({item})=>item.gone);
      if(gone)steady(()=>askPlace(gone,false));
    }
    function keepDraft(){
      if(selected?.inkEdit)return;
      const keptFiles=commentTools.entries();
      // A live edit is already on the card. Remember the open editor too.
      if(!draftKey||!selected||popup.hidden||(!pending()&&!selected.proof&&!selected.replaces)||
         (!comment.value.trim()&&!keptFiles.length))return;
      const {proof,replaces,...place}=lookAround(selected);
      const note=proof?proofs.get(proof)?.number:replaces;
      if(proof&&!note)return;
      const baseline=proof?staged.find(item=>item.pdfRegionProof===proof)?.attachments||[]:[];
      drafts.set(draftKey,[...drafts.get(draftKey)??[],{version:place.version,place,note,text:comment.value,written,
        reloadKey,pinned:Boolean(note&&durable),attachments:commentTools.take(),baseline,name:label.split('/').at(-1)}]);
    }
    // Notes already in the reply box, made in a view of this file that has closed,
    // belong to this one. An open view keeps its own.
    function adoptNotes(){
      for(const note of staged){
        const item=proofs.get(note.pdfRegionProof);
        if(draftKey&&item?.key===draftKey&&item.scope!==scope&&item.scope.closed()&&
           item.scope.referenceLabel===label&&item.scope.filePath===scope.filePath)proofs.set(note.pdfRegionProof,{...item,scope});
      }
    }
    // Before the words of this file go: whether those of its notes stand anywhere else in it.
    function markNotes(){
      for(const {note,item} of mine())proofs.set(note.pdfRegionProof,{...item,chosen:lookAround(item.chosen)});
    }
    // Notes made on the file as it was before go to the same place in this one, and can be
    // sent from there. Those whose place is gone or in doubt ask for it again.
    async function carryNotes(){
      const turn=serial,read=({item})=>Boolean(linesOf(item.chosen.boxes[0].page));
      paintNotes(); // none stays at its old place on the new pages
      for(const {note:{pdfRegionProof:proof},item} of mine().sort((a,b)=>read(b)-read(a))){
        if(item.ink||item.version===scope.version)continue;
        let chosen=null;
        try{chosen=await findAgain(item.chosen);}catch(_){return;} // not readable now
        if(turn!==serial)return;
        const next=chosen&&wording(chosen,scope.version);
        if(next&&composer?.move(proof,next)===true)
          proofs.set(proof,{...item,version:scope.version,text:next.text,chosen,gone:false});
        else proofs.set(proof,{...item,gone:true});
        paintNotes();
      }
      askNext();
    }
    async function reselect({version,place:{boxes,ends}}){
      if(version!==scope.version)return null;
      const {page,box}=boxes[0];
      if(!ends)return withLandmarks({kind:'area',page,box,boxes});
      for(const number of new Set(boxes.map(b=>b.page)))await wordsOf(number);
      return withLandmarks(textBetween(...ends));
    }
    async function restoreDraft(){
      const turn=serial,draft=drafts.get(draftKey)?.at(-1);
      if(!pageViews.length||!draft)return;
      if(draft.afterReload&&draft.pinned){
        // Pages can arrive before the card. Only a completed read for this
        // owner can tell us whether the pin was removed.
        if(!await root.pinDeck?.whenRestored()||!active(turn)||root.pinDeck.owner()!==owner||
           drafts.get(draftKey)?.at(-1)!==draft)return;
        adoptNotes();paintNotes();
        // Reuse the card's current proof and files. A removed or sent pin stays gone.
        const pin=mine().find(({note,item})=>item.version===draft.version&&(note.comment||'')===draft.written&&
          JSON.stringify(item.chosen.boxes)===JSON.stringify(draft.place.boxes));
        if(!pin){keepList(draftKey,drafts.get(draftKey).slice(0,-1));return;}
        draft.note=pin.item.number;
        draft.attachments=draft.baseline=pin.note.attachments||[];
      }
      const {note}=draft,proof=note&&proofOf(note),item=proof&&proofs.get(proof);
      let place=draft.place.lost?null:draft.place;
      // The version only decides whether the old place still holds. A note being
      // edited must also have come over to this view.
      if(note)place=place&&item?.scope===scope&&item.version===scope.version?item.chosen:null;
      else if(draft.afterReload)place=await reselect(draft).catch(()=>null);
      else if(place&&draft.version!==scope.version)place=await findAgain(place).catch(()=>null);
      const list=drafts.get(draftKey);
      if(turn!==serial||list?.at(-1)!==draft||drag||!popup.hidden&&!selected.lost)return;
      keepList(draftKey,list.slice(0,-1));
      const {page}=(place??draft.place).boxes[0],own=pageViews.find(({number})=>number===page),view=own??pageViews[0];
      if(!own)place=null;
      scroller.scrollTop=view.node.offsetTop+(place?view.node.offsetHeight*place.boxes[0].box[1]/SCALE-scroller.clientHeight/3:0);
      if(!place){openLost(draft.text,note,{attachments:draft.attachments||[],baseline:proof?draft.baseline||[]:[]});return;}
      selected=proof?{...place,proof}:place;paint();openPopup(draft.written,true,draft.attachments||[],draft.baseline||[]);comment.value=draft.text;planPopup();
    }
    function openMine(proof){
      const found=mine().find(({note})=>note.pdfRegionProof===proof);
      if(!found||section.hidden||!pageViews.length||!scope.current()||saving)return false;
      if(pending()){status.textContent=pendingNoteNotice;return true;}
      resetSelection();
      if(found.item.ink){
        if(found.item.version!==scope.version)flash('PDF changed. Remove the old annotation first.');
        else{goTo(found.item.ink.page);ink?.mode(true);}
        return true;
      }
      if(found.item.version!==scope.version){askPlace(found);return true;}
      selected={...found.item.chosen,proof};
      const view=pageViews.find(item=>item.number===selected.boxes[0].page);
      if(view){
        const top=view.node.offsetTop+view.node.offsetHeight*selected.boxes[0].box[1]/SCALE;
        if(top<scroller.scrollTop+90||top>scroller.scrollTop+scroller.clientHeight-40)scroller.scrollTop=top-scroller.clientHeight/3;
      }
      openPopup(found.note.comment||'',true,found.note.attachments||[]);
      return true;
    }
    function sync(){
      ink?.sync();
      if(selected?.inkEdit&&!mine().some(({item})=>item.ink?.page===selected.boxes[0].page))resetSelection();
      // The staged note being edited, or the one a new selection is to replace.
      const number=selected?.proof?proofs.get(selected.proof)?.number:selected?.replaces;
      if(number&&!proofOf(number)){
        // Sent while it was being edited again: the newer text stays, as a new note.
        if(sent.has(number)&&pending()){
          const {proof,replaces,...place}=selected;selected=place;written='';drop.hidden=true;
          if(!place.lost)status.textContent='The earlier text was sent. Add keeps this one as a new note.';
        }else{resetSelection();askNext();}
      }
      paintNotes();paint();
    }
    drop.onclick=()=>{
      const proof=selected?.proof;if(!proof)return;
      resetSelection();composer?.remove(proof);flash('Note removed.');scroller.focus({preventScroll:true,focusVisible:false});
    };
    function positionPopup(){
      placement=0;
      if(popup.hidden)return;
      const viewport=root.visualViewport,raw=scroller.getBoundingClientRect(),left=viewport?.offsetLeft??0,top=viewport?.offsetTop??0;
      const clip={left:Math.max(left+4,raw.left),top:Math.max(top+4,raw.top),
        right:Math.min(raw.right,left+(viewport?.width??root.innerWidth)-4),
        bottom:Math.min(raw.bottom,top+(viewport?.height??root.innerHeight)-4)};
      const first=selected?.boxes[0],view=first&&pageViews.find(item=>item.number===first.page);
      if(!view||!scope.current()||clip.right-clip.left<100){popup.style.visibility='hidden';return;}
      const same=selected.boxes.filter(item=>item.page===first.page).map(item=>item.box);
      const box=[first.box[0],Math.min(...same.map(b=>b[1])),Math.max(...same.map(b=>b[2])),Math.max(...same.map(b=>b[3]))];
      commentTools.place(clip,regionAnchor(rectOf(view.node),clip,box));
    }
    const planPopup=()=>{if(!placement&&!popup.hidden)placement=root.requestAnimationFrame(positionPopup);};
    doc.addEventListener('scroll',planPopup,{capture:true,passive:true,signal:layout.signal});
    root.addEventListener('resize',planPopup,{signal:layout.signal});
    root.visualViewport?.addEventListener('resize',planPopup,{signal:layout.signal});
    root.visualViewport?.addEventListener('scroll',planPopup,{signal:layout.signal});
    function cancelSelection(){
      if(status.textContent===pendingNoteNotice)status.textContent=hintText();
      resetSelection(true);scroller.focus({preventScroll:true,focusVisible:false});
    }
    cancel.onclick=cancelSelection;
    // Reading from a selection keeps the note being written on it.
    read.onclick=()=>{const start=selected?.start;if(start&&reader)reader.read(start);};
    popup.addEventListener('keydown',event=>{
      if(event.key==='Enter'&&event.target===comment&&!event.shiftKey&&!event.isComposing&&event.keyCode!==229){
        event.preventDefault();add.click();return;
      }
      if(event.key!=='Escape')return;
      event.stopPropagation();if(event.isComposing||event.keyCode===229)return;
      event.preventDefault();cancelSelection();
    },{signal:layout.signal});
    const observer=typeof root.IntersectionObserver==='function'?new root.IntersectionObserver(entries=>{
      for(const entry of entries){
        const view=pageViews.find(item=>item.node===entry.target);
        if(!view)continue;
        if(entry.isIntersecting)near.add(view);else near.delete(view);
      }
      loadNear();
    },{root:scroller,rootMargin:'100% 0px'}):null;
    let showing=null,going=0,settled=false,restored=null;
    // Search, page number and scale belong to these pages and show with them.
    function paintKeys(){
      if(!fill)return;
      ink?.show(!section.hidden&&pageViews.length>0);
      search.hidden=tools.hidden=section.hidden||!pageViews.length;if(pager)pager.hidden=tools.hidden;
    }
    function clear(){
      ink?.clear();
      renderer?.close();renderer=null;
      // The next show() reads again instead of repeating this answer.
      keepDraft();markNotes();serial++;request?.abort();request=showing=null;saving=settled=false;
      resetSelection();scroller.hidden=true;observer?.disconnect();near.clear();loading.clear();
      for(const view of pageViews)if(view.url)root.URL.revokeObjectURL(view.url);
      pageViews=[];sheet.replaceChildren();was=null;paintKeys();
      texts.clear();hits=[];hit=null;looking++;found.textContent='';
      thumbWatch?.disconnect();thumbNear.clear();thumbs.replaceChildren();
    }
    function setAreaMode(value){
      areaMode=value;if(fill)select.setAttribute('aria-pressed',String(value));
      sheet.classList.toggle('conversation-pdf-region-drawing',value);
    }
    function dismiss(){clear();section.hidden=true;setAreaMode(false);if(!fill)select.setAttribute('aria-expanded','false');}
    function picture(number){
      const image=el('img','conversation-pdf-region-image');
      image.alt='Page '+number;image.draggable=false;return image;
    }
    function addView(number,like){
      const node=el('div','conversation-pdf-region-surface'),image=picture(number),marks=el('div','conversation-pdf-region-marks'),notes=el('div','conversation-pdf-region-marks');
      node.dataset.page=String(number);node.style.aspectRatio=like.width+' / '+like.height;
      image.hidden=true;marks.setAttribute('aria-hidden','true');
      const hitsLayer=el('div','conversation-pdf-region-marks conversation-pdf-region-hits');hitsLayer.setAttribute('aria-hidden','true');
      node.append(image,hitsLayer,notes,marks);sheet.append(node);
      const voice=el('div','conversation-pdf-region-marks conversation-pdf-region-speech');voice.setAttribute('aria-hidden','true');
      const changed=el('div','conversation-pdf-region-marks conversation-pdf-region-changes');changed.setAttribute('aria-hidden','true');
      node.append(voice,changed);
      const view={number,node,image,marks,notes,voice,changed,hits:hitsLayer,page:null,url:null,loading:false,failed:false};
      pageViews.push(view);return view;
    }
    // `ready` is a picture of the page that is already decoded, with its address.
    function showPage(view,page,ready=null){
      if(view.page)return;
      const old=view.url;
      ink?.bind(view.node,view.number,760*page.height/page.width,page.blob);
      view.page=page;view.node.style.aspectRatio=page.width+' / '+page.height;
      view.url=ready?.url??root.URL.createObjectURL(page.blob);
      if(ready){view.image.replaceWith(ready.image);view.image=ready.image;}
      view.image.onerror=()=>{view.image.hidden=true;view.page=null;view.failed=true;};
      if(!ready)view.image.src=view.url;
      view.image.hidden=false;
      if(old)root.URL.revokeObjectURL(old);
      const button=thumbs.children[pageViews.indexOf(view)];
      if(button&&!thumbs.hidden)drawThumb(button,page);
      if(was)root.setTimeout(()=>void lightUp(view),0);
    }
    async function fetchPage(number,signal){
      const reply=await scope.request({pdf_page:number},signal),page=raster(reply,number);
      // The link must still lead to the file this view and its drafts are for.
      if(!page||(location&&reply.location&&reply.location!==location)||(scope.version&&scope.version!==page.version))throw Error('page_unavailable');
      return page;
    }
    async function loadNear(){
      const turn=serial;
      if(!request||[...pageViews].some(view=>view.loading))return;
      const middle=scroller.getBoundingClientRect().top+scroller.clientHeight/2;
      const far=view=>{const r=view.node.getBoundingClientRect();return Math.abs((r.top+r.bottom)/2-middle);};
      const view=[...near].filter(item=>!item.page&&!item.failed).sort((a,b)=>far(a)-far(b))[0];
      if(!view||!active(turn))return;
      view.loading=true;
      try{
        const page=await fetchPage(view.number,request.signal);
        if(turn!==serial)return;
        showPage(view,page);
      }catch(_){
        // Hiding the window only pauses; resume() asks again.
        if(turn===serial&&active(turn)){view.failed=true;steady(()=>{status.textContent='Page '+view.number+' could not be displayed. Reopen the PDF.';});}
      }finally{view.loading=false;}
      loadNear();
    }
    // The same pages serve the page view and the thumbnails; either can be open alone.
    const inUse=()=>!section.hidden||!thumbs.hidden,underWay=()=>showing&&!pageViews.length&&inUse();
    function show(){
      const same=underWay();
      if(scope.current())section.hidden=false;
      return same?showing:showing=load();
    }
    async function load(){
      if(!scope.current())return unavailable();
      if(pageViews.length){settle();await restored;return true;}
      clear();views.add(shared);if(!fill)select.setAttribute('aria-expanded','true');
      const turn=serial,wanted=getPage()??drafts.get(draftKey)?.at(-1)?.place.boxes[0].page??(fill?1:null);
      if(!pageOk(wanted)){status.textContent='Enter the PDF page number first.';return false;}
      status.textContent='Loading the current saved page…';
      request=new root.AbortController();
      const wantedStill=()=>turn===serial&&inUse()&&scope.current();
      try{
        const page=await fetchPage(wanted,request.signal);
        if(!wantedStill())return false;
        scope.version=page.version;
        if(page.pages)onPages?.(page.pages);
        const total=page.pages&&observer?page.pages:null;
        if(total)for(let n=1;n<=total;n++)addView(n,page);else addView(wanted,page);
        showPage(pageViews.find(item=>item.number===wanted),page);
        adoptNotes();ink?.sync();paintNotes();shown=going=wanted;
        for(const item of pageViews)observer?.observe(item.node);
        status.textContent=hintText();
        settle();
        if(!thumbs.hidden)fillThumbs();
        if(!finder.hidden)void lookFor();
        await restored;
        return true;
      }catch(error){
        if(wantedStill()){
          clear();unavailable();
          if(root.OC?.usePdfJs?.())onUnavailable?.(error.pdfReason||'PDF notes unavailable. Check the PDF and the telemetry PDF.js installation.');
        }
        return false;
      }
    }
    function unavailable(){
      status.textContent='PDF pages are unavailable here. Reopen the PDF and try again.';
      if(section.hidden)thumbs.textContent=status.textContent;
      return false;
    }
    // The pages take their place when they are first seen, and again after a page
    // was chosen among the thumbnails while the browser's own view was open.
    function settle(){
      if(section.hidden)return;
      scroller.hidden=false;paintKeys();
      if(!settled)setZoom(zoom);
      const view=going&&pageViews.find(item=>item.number===going);going=0;
      if(view){
        scroller.scrollTop=view.node.offsetTop;
        if(shown!==view.number){shown=view.number;onPage?.(shown);}
      }
      if(settled)askNext();else{settled=true;restored=carryNotes().then(restoreDraft);}
      markThumb();loadNear();
    }
    function setZoom(value){
      const top=scroller.scrollHeight?scroller.scrollTop/scroller.scrollHeight:0;
      zoom=value;sheet.style.width=zoom*100+'%';
      smaller.disabled=zoom<=ZOOMS[0];larger.disabled=zoom>=ZOOMS.at(-1);
      if(fill)fit.textContent=zoom*100+'%';else fit.setAttribute('aria-pressed',String(zoom===1));
      scroller.scrollTop=top*scroller.scrollHeight;planPopup();
    }
    // Full screen changes the width of the pages; the text being read stays.
    function keepPlace(change){
      const top=scroller.scrollHeight?scroller.scrollTop/scroller.scrollHeight:null;
      change();
      if(top!==null)scroller.scrollTop=top*scroller.scrollHeight;
      planPopup();
    }
    smaller.onclick=()=>setZoom(ZOOMS.findLast(value=>value<zoom));
    larger.onclick=()=>setZoom(ZOOMS.find(value=>value>zoom));fit.onclick=()=>setZoom(1);
    scroller.addEventListener('scroll',()=>{
      const line=scroller.getBoundingClientRect().top+scroller.clientHeight*0.3;
      const view=pageViews.find(item=>item.node.getBoundingClientRect().bottom>line);
      if(view&&view.number!==shown){shown=view.number;onPage?.(shown);markThumb();}
    },{passive:true,signal:layout.signal});
    function goTo(number){
      const view=pageViews.find(item=>item.number===number);
      if(view){scroller.scrollTop=view.node.offsetTop;return;}
      if(pageViews.length===1&&pageOk(number)){clear();void show();}
    }
    select.onclick=async()=>{
      if(!scope.current())return;
      if(section.hidden||!pageViews.length){setAreaMode(true);if(await show())status.textContent=hintText();return;}
      if(pending()){status.textContent=pendingNoteNotice;return;}
      resetSelection();setAreaMode(!areaMode);status.textContent=hintText();
    };
    // ---- selecting -------------------------------------------------------
    const viewAt=event=>pageViews.find(view=>{
      const r=view.node.getBoundingClientRect();
      return event.clientX>=r.left&&event.clientX<=r.right&&event.clientY>=r.top&&event.clientY<=r.bottom;
    });
    function place(view,event){
      const r=rectOf(view.node),clamp=n=>Math.min(1,Math.max(0,n));
      const at=[SCALE*clamp((event.clientX-r.left)/r.width),SCALE*clamp((event.clientY-r.top)/r.height)];
      const found=textPosition(view.page.lines,at,r.height/r.width);
      return found&&{page:view.number,...found};
    }
    const before=(a,b)=>a.page-b.page||a.line-b.line||a.at-b.at;
    function textBetween(a,b){
      const ends=before(a,b)<=0?[a,b]:[b,a],[from,to]=ends,boxes=[],parts=[];
      let start=null;
      for(const view of pageViews){
        if(view.number<from.page||view.number>to.page)continue;
        const lines=linesOf(view.number);
        if(!lines)return null; // a page between the two ends is not loaded yet
        lines.forEach((line,index)=>{
          const first=view.number===from.page&&index<from.line||view.number===to.page&&index>to.line;
          if(first)return;
          const i=view.number===from.page&&index===from.line?from.at:0;
          const j=view.number===to.page&&index===to.line?to.at:line.chars.length;
          if(j<=i)return;
          const text=line.chars.slice(i,j).join('');
          if(!text.trim())return;
          parts.push(text);
          boxes.push({page:view.number,box:spanBox(line,i,j)});
          if(!start)start={page:view.number,at:line.start+line.chars.slice(0,i).filter(char=>!blank(char)).length,text:''};
          if(start.page===view.number)start.text+=text;
        });
      }
      if(!parts.length)return null;
      start.text=[...start.text].filter(char=>!blank(char)).slice(0,40).join('');
      return {kind:'text',text:joinText(parts),speechText:parts.join('\n'),boxes,from:boxes[0].page,to:boxes.at(-1).page,start,ends};
    }
    const linesOf=number=>pageViews.find(view=>view.number===number)?.page?.lines??texts.get(number);
    // The pages first..last as one text, with the place of every character of it.
    const folds=new WeakMap();
    function printed(first,last){
      const pages=[];
      for(let page=first;page<=last;page++){
        const lines=linesOf(page)||[];
        if(!folds.has(lines)){
          const {text,at}=foldWords(lines);
          folds.set(lines,{text,at:at.map(({line,i})=>({page,line,at:i}))});
        }
        pages.push(folds.get(lines));
      }
      return pages.length===1?pages[0]:{text:pages.map(item=>item.text).join(''),at:pages.flatMap(item=>item.at)};
    }
    // The end of a sentence; the point in a number is none.
    const stops=(text,k)=>/[\u3002!?]/u.test(text[k])||text[k]==='.'&&!(/\p{N}/u.test(text[k-1]??'')&&/\p{N}/u.test(text[k+1]??''));
    const REACH=12,BESIDE=20,ENOUGH=30;
    /* What tells a place again after the file was saved again: for words, themselves with what
       their sentence has beside them, in the text of their page; for an area, the lines right
       above and below it. */
    function withLandmarks(place){
      if(place.kind==='area'){
        const [x0,y0,x1,y1]=place.box,beside=(linesOf(place.page)||[]).filter(({box})=>box[0]<x1&&box[2]>x0);
        const above=beside.filter(({box})=>box[3]<=y0).sort((a,b)=>b.box[3]-a.box[3])[0];
        const below=beside.filter(({box})=>box[1]>=y1).sort((a,b)=>a.box[1]-b.box[1])[0];
        return {...place,version:scope.version,excerpt:inside(beside,place.box),
          near:[above,below].filter(Boolean).map(({chars,box})=>({text:folded(chars.join('')).join(''),box}))};
      }
      const {text,at}=printed(place.from,place.to),[from,to]=place.ends;
      const first=at.findIndex(item=>before(item,from)>=0),end=at.findIndex(item=>before(item,to)>=0),last=end<0?at.length:end;
      let head=first,tail=last;
      while(head>0&&first-head<REACH&&!stops(text,head-1))head--;
      while(tail<text.length&&tail-last<REACH&&!stops(text,tail-1))tail++;
      return {...place,version:scope.version,near:{text,from:head,to:tail,start:first-head,length:last-first}};
    }
    // Where the words of a place stand on page `number`, or on as many pages from there as they take.
    function sightings({near,from,to},number){
      const {text,at}=printed(number,number+to-from),words=near.text.slice(near.from,near.to),result=[];
      for(let k=text.indexOf(words);k>=0;k=text.indexOf(words,k+1))result.push({number,text,at,from:k,to:k+words.length});
      return result;
    }
    // How many characters right before and right after two such places are the same.
    function alike(a,b){
      let head=0,tail=0;
      while(head<Math.min(a.from,b.from)&&a.text[a.from-1-head]===b.text[b.from-1-head])head++;
      while(tail<Math.min(a.text.length-a.to,b.text.length-b.to)&&a.text[a.to+tail]===b.text[b.to+tail])tail++;
      return [head,tail];
    }
    // The same on both sides, as far as the page of the first one goes.
    function framed(near,item){
      const [head,tail]=alike(near,item);
      return head>=Math.min(BESIDE,near.from)&&tail>=Math.min(BESIDE,near.text.length-near.to);
    }
    // `alone`: the words stand nowhere else in this file. `twin`: they do, with the same on both sides.
    function lookAround(place){
      const {near}=place;
      if(place.version!==scope.version||place.kind!=='text'||!near.length||near.alone)return place;
      const others=pageViews.flatMap(({number})=>sightings(place,number)).filter(({number,from})=>number!==place.from||from!==near.from);
      return {...place,near:{...near,alone:!others.length&&pageViews.length>0&&pageViews.every(({number})=>linesOf(number)),
        twin:near.twin||others.some(item=>framed(near,item))}};
    }
    /* The same place in the file shown now, or null when it is gone or in any doubt: a comment
       must not go to other words. Pages are read from the old one outward. */
    async function findAgain(place){
      const {near}=place;
      if(place.kind==='area'){
        if(!near.length||!pageViews.some(view=>view.number===place.page))return null;
        const lines=await wordsOf(place.page);
        const still=near.every(({text,box})=>lines.some(line=>line.box.every((n,i)=>Math.abs(n-box[i])<=50)&&
          folded(line.chars.join('')).join('')===text));
        return still?withLandmarks(place):null;
      }
      const span=place.to-place.from,far=view=>Math.abs(view.number-place.from);
      if(!near.length)return null;
      const here=({at,from})=>{
        const first=from+near.start,end=at[first+near.length-1];
        return withLandmarks(textBetween(at[first],{...end,at:end.at+1}));
      };
      const found=[];
      for(const {number} of [...pageViews].sort((a,b)=>far(a)-far(b))){
        if(number+span>pageViews.length)continue;
        for(let page=number;page<=number+span;page++)await wordsOf(page);
        const seen=sightings(place,number),same=seen.find(item=>item.text===near.text&&item.from===near.from);
        if(same&&number===place.from)return here(same); // this page did not change
        found.push(...seen);
      }
      // Words that stand in one place in both files are known by the text on either side of them,
      // others by both sides, in one place only.
      const single=near.alone&&found.length===1,left=single?found:near.twin?[]:found.filter(item=>framed(near,item));
      if(left.length!==1)return null;
      const [head,tail]=alike(near,left[0]);
      return single&&Math.max(head,tail)>=BESIDE||head+near.to-near.from+tail>=ENOUGH?here(left[0]):null;
    }
    sheet.onpointerdown=event=>{
      if(saving||!scope.current()||drag||event.button!==0||event.isPrimary===false)return;
      following++;
      const view=viewAt(event);
      if(!view?.page)return;
      if(pending()&&!selected.lost){event.preventDefault();status.textContent=pendingNoteNotice;return;}
      const lost=selected?.lost?{text:comment.value,replaces:selected.replaces,attachments:commentTools.take(),
        baseline:selected.replaces&&staged.find(note=>proofs.get(note.pdfRegionProof)?.number===selected.replaces)?.attachments||[]}:null;
      // In Edit a drag from text selects it; from anywhere else it draws an area.
      const boxed=fill?!onText(view,event):areaMode;
      const from=boxed?point(rectOf(view.node),event.clientX,event.clientY):place(view,event);
      event.preventDefault();
      const closing=!popup.hidden;
      resetSelection();
      if(!from){if(lost)reopen(lost);else status.textContent=hintText();return;}
      try{sheet.setPointerCapture(event.pointerId);}catch(_){if(lost)reopen(lost);return;}
      drag={id:event.pointerId,view,from,boxed,lost,boxes:[],value:null,x:event.clientX,y:event.clientY,closing};
    };
    // The text line at a pointer position, with a little room around it.
    function lineAt(view,event){
      const at=view.page&&point(rectOf(view.node),event.clientX,event.clientY);
      const lines=view.page?.lines;
      return at&&(lines.find(({box:[l,t,r,b]})=>at[0]>=l&&at[0]<=r&&at[1]>=t&&at[1]<=b)||lines.find(({box,turn})=>{
        const room=(turn%2?box[2]-box[0]:box[3]-box[1])*0.35;
        const [rx,ry]=turn%2?[room,150]:[150,room];
        return at[0]>=box[0]-rx&&at[0]<=box[2]+rx&&at[1]>=box[1]-ry&&at[1]<=box[3]+ry;
      }));
    }
    const onText=(view,event)=>Boolean(lineAt(view,event));
    function follow(event){
      if(drag.boxed){
        const box=area(drag.from,point(rectOf(drag.view.node),event.clientX,event.clientY));
        drag.value=box&&{kind:'area',box,boxes:[{page:drag.view.number,box}],page:drag.view.number};
      }else{
        const view=viewAt(event);
        if(view?.page)drag.last=place(view,event)||drag.last;
        drag.value=drag.last?textBetween(drag.from,drag.last):null;
      }
      drag.boxes=drag.value?.boxes||[];paint();
    }
    // Links work while the pages are open for notes. While reading aloud, a click
    // chooses the sentence to read from instead.
    function linkAt(view,event){
      if(!fill||reader||!view?.page)return null;
      const at=point(rectOf(view.node),event.clientX,event.clientY);
      return at&&view.page.links.find(({box})=>at[0]>=box[0]&&at[0]<=box[2]&&at[1]>=box[1]&&at[1]<=box[3])||null;
    }
    // The file may have been saved again since this page was drawn; its old links are
    // not followed then. Any later press on the pages takes the place of this one.
    let following=0;
    async function openLink(link){
      const turn=serial,own=++following,current=()=>active(turn)&&own===following&&!reader;
      const ok=await verify(scope,scope.version,current,request?.signal);
      if(!current())return;
      if(!ok){status.textContent='The PDF version changed or could not be checked. Reopen it before following a link.';return;}
      if(link.url){openUrl?.(link.url);return;}
      const view=pageViews.find(item=>item.number===link.page);
      if(view)scroller.scrollTop=view.node.offsetTop+view.node.offsetHeight*link.y/SCALE-12;else goTo(link.page);
    }
    sheet.onpointermove=event=>{
      if(fill&&!drag){
        const view=viewAt(event),link=linkAt(view,event);
        sheet.style.cursor=link?'pointer':view&&onText(view,event)?'text':'crosshair';
        const title=link?link.url||'Go to page '+link.page:'';
        if(sheet.title!==title)sheet.title=title;
      }
      if(drag?.id!==event.pointerId)return;
      const r=scroller.getBoundingClientRect(),edge=28;
      if(event.clientY<r.top+edge)scroller.scrollTop-=14;else if(event.clientY>r.bottom-edge)scroller.scrollTop+=14;
      follow(event);
    };
    sheet.onpointerup=event=>{
      if(drag?.id!==event.pointerId)return;
      follow(event);
      const {value,view,x,y,closing,boxed,lost}=drag;
      const click=Math.hypot(event.clientX-x,event.clientY-y)<4;
      drag=null;selected=click||!value?null:withLandmarks(value);paint();add.disabled=!selected;
      if(click&&reader&&!boxed&&!closing)clicked(view,event);
      if(!selected){
        const link=click&&!closing&&!lost&&linkAt(view,event);
        if(lost)reopen(lost);else if(link)openLink(link);
        return;
      }
      if(lost)selected={...selected,replaces:lost.replaces};
      openPopup('',true,lost?.attachments||[],lost?.baseline||[]);
      if(lost){comment.value=lost.text;planPopup();status.textContent=hintText();}
      else if(selected.kind==='area')stageDraft();
    };
    // A plain click on a line of text reads from its sentence.
    function clicked(view,event){
      const at=point(rectOf(view.node),event.clientX,event.clientY),line=lineAt(view,event);
      if(!line)return;
      let i=0;
      while(i<line.chars.length-1&&along(line,...at)>line.x[i+1])i++;
      const found=speech.sentence(view.page.lines,line.start+line.chars.slice(0,i).filter(char=>!blank(char)).length);
      if(found)reader.read({page:view.number,...found});
    }
    sheet.onpointercancel=sheet.onlostpointercapture=event=>{
      if(drag?.id!==event.pointerId)return;
      const {lost}=drag;resetSelection();if(lost)reopen(lost);
    };
    const addNote=async()=>{
      if(commentTools.finishVoice(add))return;
      if(saving||!selected||!scope.current())return;
      if(selected.inkEdit){if(saveInk()){commentTools.take();resetSelection();}return;}
      const turn=serial,chosen=selected=lookAround(selected),version=scope.version,instruction=comment.value;
      const attached=commentTools.entries();
      if(new TextEncoder().encode(instruction).length>4096){
        status.textContent='The instruction is too long. Shorten it before adding this note.';return;
      }
      if(chosen.kind!=='text'&&!instruction.trim()&&!attached.length){status.textContent='Write a comment first.';comment.focus({preventScroll:true});return;}
      // A blank quote must be in the draft before Send. verifyForSend checks its version.
      const quoteOnly=chosen.kind==='text'&&!chosen.replaces&&!instruction.trim()&&!attached.length&&root.pinDeck?.enabled();
      if(chosen.proof||quoteOnly){
        if(chosen.proof){
          if(composer?.setComment(chosen.proof,instruction,attached)!==true)return;
        }else{
          keepQuote();
          if(!chosen.proof)return;
        }
        commentTools.take();resetSelection();scroller.focus({preventScroll:true,focusVisible:false});flash('Note updated.');return;
      }
      saving=true;add.disabled=true;comment.readOnly=true;
      const current=()=>active(turn)&&selected===chosen&&scope.version===version&&comment.value===instruction;
      const ok=await verify(scope,version,current,request?.signal);
      if(turn!==serial)return;
      // Saved again since the place was chosen: the pages change now and take the comment along.
      if(!ok&&current()&&await onStale()===true){
        const now=serial,place=selected===chosen?await findAgain(chosen).catch(()=>null):null;
        if(now!==serial)return;
        saving=false;comment.readOnly=false;
        if(selected!==chosen)return;
        if(!place){openLost(instruction,chosen.replaces,{attachments:attached});return;}
        selected={...place,replaces:chosen.replaces};paint();planPopup();return addNote();
      }
      if(turn!==serial)return;
      saving=false;add.disabled=!selected;comment.readOnly=false;
      if(!current())return;
      if(!ok){status.textContent='The PDF version changed or could not be checked. Reopen it before adding a note.';return;}
      const {heading,text}=wording(chosen,version),pdfRegionProof=issueProof(text,version,chosen);
      if(stage({heading,text,comment:instruction,pdfRegionProof,...(attached.length?{attachments:attached}:{})})!==true){proofs.delete(pdfRegionProof);return;}
      commentTools.take();
      // The note whose place was chosen again takes over from the old one.
      const old=chosen.replaces&&proofOf(chosen.replaces);
      if(old)composer?.remove(old);
      resetSelection();scroller.focus({preventScroll:true,focusVisible:false});
      flash('Added to the Composer. Select more, then send them together.');
      askNext();
    };
    add.onclick=addNote;
    function issueProof(text,version,chosen){
      const proof=Object.freeze({});
      const {replaces,...place}=chosen;
      proofs.set(proof,{scope,version,text,chosen:place,key:draftKey,number:++noteNumber});
      return proof;
    }
    // ---- copying ----------------------------------------------------------
    async function copyText(){
      const text=quoted();if(!text)return;
      try{await root.navigator.clipboard.writeText(text);if(!disposed)flash('Copied.');}
      catch(_){if(!disposed)flash('The text could not be copied.');}
    }
    copy.onclick=()=>{void copyText();};
    // ---- searching --------------------------------------------------------
    // The words of each page, kept without its image. Pages are read one at a
    // time from the shown one onward, and the matches appear as they are found.
    const texts=new Map();
    let hits=[],hit=null,looking=0,typing=0;
    async function wordsOf(number){
      const view=pageViews.find(item=>item.number===number);
      if(view?.page)return view.page.lines;
      if(!texts.has(number))texts.set(number,(await fetchPage(number,request.signal)).lines);
      return texts.get(number);
    }
    function paintHits(){
      for(const view of pageViews)view.hits.replaceChildren();
      for(const item of hits){
        const view=pageViews.find(({number})=>number===item.page);
        for(const box of view?item.boxes:[]){
          const mark=el('div','conversation-pdf-region-hit');mark.toggleAttribute('data-current',item===hit);
          Object.assign(mark.style,{left:box[0]/100+'%',top:box[1]/100+'%',width:(box[2]-box[0])/100+'%',height:(box[3]-box[1])/100+'%'});
          view.hits.append(mark);
        }
      }
      previous.disabled=next.disabled=!hits.length;
    }
    function goToHit(item){
      hit=item;paintHits();
      const node=item&&pageViews.find(({number})=>number===item.page)?.hits.querySelector('[data-current]');
      if(!node)return;
      reader?.scrolled?.();
      const spot=node.getBoundingClientRect(),frame=scroller.getBoundingClientRect();
      if(spot.top<frame.top+50||spot.bottom>frame.bottom-60)scroller.scrollTop+=spot.top-frame.top-scroller.clientHeight/3;
      if(spot.left<frame.left||spot.right>frame.right)scroller.scrollLeft+=spot.left-frame.left-20;
    }
    // `stay` marks the matches without moving to one.
    async function lookFor(stay=false){
      const turn=++looking,words=query.value,all=pageViews.map(view=>view.number),begin=Math.max(0,all.indexOf(shown));
      hits=[];hit=null;paintHits();found.textContent='';
      if(!words.trim()||!all.length)return;
      let missed=0,failing=0,any=false;
      const tell=left=>{found.textContent=(hits.length?(hits.indexOf(hit)+1)+' / '+hits.length:left?'':any?'No matches':'No text to search')+
        (left?' …':missed?' · '+missed+(missed===1?' page':' pages')+' not read':'');};
      for(const [done,number] of [...all.slice(begin),...all.slice(0,begin)].entries()){
        let lines=null;
        try{lines=await wordsOf(number);failing=0;}catch(_){missed++;failing++;}
        if(turn!==looking||disposed)return;
        if(lines?.length){
          any=true;
          const more=findText(lines,words).map(boxes=>({page:number,boxes}));
          if(more.length){hits=[...hits,...more].sort((a,b)=>a.page-b.page);if(!hit&&stay)hit=more[0];if(hit)paintHits();else goToHit(more[0]);}
        }
        // A changed file refuses every page.
        if(failing===3){missed+=all.length-done-1;break;}
        tell(done+1<all.length);
      }
      tell(false);
    }
    function step(by){
      if(!hits.length)return;
      goToHit(hits[(hits.indexOf(hit)+by+hits.length)%hits.length]);
      found.textContent=(hits.indexOf(hit)+1)+' / '+hits.length+found.textContent.replace(/^\d+ \/ \d+/u,'');
    }
    function openFinder(){finder.hidden=false;search.setAttribute('aria-pressed','true');query.focus({preventScroll:true});query.select();if(query.value&&!hits.length)void lookFor();}
    function closeFinder(){
      looking++;root.clearTimeout(typing);finder.hidden=true;search.setAttribute('aria-pressed','false');
      hits=[];hit=null;paintHits();found.textContent='';scroller.focus({preventScroll:true,focusVisible:false});
    }
    search.setAttribute('aria-pressed','false');search.onclick=()=>finder.hidden?openFinder():closeFinder();
    unfind.onclick=closeFinder;previous.onclick=()=>step(-1);next.onclick=()=>step(1);
    const typed=()=>{root.clearTimeout(typing);typing=root.setTimeout(()=>{if(!finder.hidden)void lookFor();},200);};
    query.addEventListener('input',event=>{if(!event.isComposing)typed();});
    query.addEventListener('compositionend',typed);
    finder.addEventListener('keydown',event=>{
      if(event.key==='Escape')event.stopPropagation();
      if(event.isComposing||event.keyCode===229)return;
      if(event.key==='Escape'){event.preventDefault();closeFinder();}
      else if(event.key==='Enter'&&event.target===query){event.preventDefault();step(event.shiftKey?-1:1);}
    });
    // Before the page's own keys: the form around the pages keeps theirs to itself.
    if(fill)doc.addEventListener('keydown',event=>{
      if(event.defaultPrevented||event.isComposing||event.altKey||event.shiftKey||event.metaKey===event.ctrlKey||
         section.hidden||!pageViews.length||!scope.current())return;
      const host=form.closest('.conversation-preview'),inside=Boolean(host?.contains(event.target)),key=event.key.toLowerCase();
      // Control+F and the keys of another open file stay theirs.
      if(key==='f'&&(inside||event.metaKey&&!event.target.closest?.('.conversation-preview'))){event.preventDefault();openFinder();}
      else if(key==='c'&&inside&&quoted()&&event.target!==query&&
        !(event.target===comment&&comment.selectionStart!==comment.selectionEnd)){event.preventDefault();void copyText();}
    },{capture:true,signal:layout.signal});
    // ---- thumbnails -------------------------------------------------------
    const thumbNear=new Set();let thumbLoading=false;
    const thumbWatch=fill&&observer?new root.IntersectionObserver(entries=>{
      for(const entry of entries)if(entry.isIntersecting)thumbNear.add(entry.target);else thumbNear.delete(entry.target);
      void loadThumbs();
    },{root:thumbs,rootMargin:'50% 0px'}):null;
    function drawThumb(button,page){
      const canvas=button.firstChild;
      if(canvas.dataset.drawn)return;
      canvas.dataset.drawn='true';
      root.createImageBitmap(page.blob).then(image=>{
        canvas.width=220;canvas.height=Math.round(220*image.height/image.width);canvas.style.aspectRatio=canvas.width+' / '+canvas.height;
        const pen=canvas.getContext('2d');pen.imageSmoothingQuality='high';
        pen.drawImage(image,0,0,canvas.width,canvas.height);image.close();
      }).catch(()=>{delete canvas.dataset.drawn;});
    }
    async function loadThumbs(){
      if(thumbLoading||thumbs.hidden)return;
      thumbLoading=true;
      try{
        for(;;){
          const button=[...thumbNear].find(item=>item.isConnected&&!item.firstChild.dataset.drawn&&!item.dataset.failed);
          if(!button||thumbs.hidden||!request||!scope.current())return;
          const number=Number(button.dataset.page),view=pageViews.find(item=>item.number===number),turn=serial;
          try{
            const page=view?.page??await fetchPage(number,request.signal);
            if(button.isConnected&&turn===serial){texts.set(number,page.lines);drawThumb(button,page);}
          }catch(_){if(button.isConnected&&turn===serial)button.dataset.failed='true';}
        }
      }finally{thumbLoading=false;}
    }
    function markThumb(){
      if(thumbs.hidden)return;
      // The browser's own view does not tell which page it is showing.
      for(const button of thumbs.children)button.toggleAttribute('aria-current',!section.hidden&&Number(button.dataset.page)===shown);
      const button=thumbs.querySelector('[aria-current]');if(!button)return;
      const top=button.offsetTop-thumbs.offsetTop,bottom=top+button.offsetHeight;
      if(top<thumbs.scrollTop)thumbs.scrollTop=top-8;
      else if(bottom>thumbs.scrollTop+thumbs.clientHeight)thumbs.scrollTop=bottom-thumbs.clientHeight+8;
    }
    function fillThumbs(){
      if(!thumbs.children.length)thumbs.replaceChildren();
      while(thumbs.children.length>pageViews.length){
        const gone=thumbs.lastChild;thumbWatch?.unobserve(gone);thumbNear.delete(gone);gone.remove();
      }
      for(const view of pageViews.slice(thumbs.children.length)){
        const button=el('button','conversation-pdf-region-thumb'),canvas=el('canvas',''),name=el('span','');
        button.type='button';button.dataset.page=String(view.number);button.setAttribute('aria-label','Go to page '+view.number);
        canvas.style.aspectRatio=view.node.style.aspectRatio;name.textContent=String(view.number);
        button.append(canvas,name);thumbs.append(button);
        button.onclick=()=>{
          if(section.hidden){going=view.number;move?.(view.number);return;}
          reader?.scrolled?.();goTo(view.number);
        };
        thumbWatch?.observe(button);
      }
      markThumb();void loadThumbs();
    }
    function showThumbs(open){
      const same=underWay();
      thumbs.hidden=!open;beside.toggleAttribute('data-pdf-thumbs',open);list.setAttribute('aria-pressed',String(open));
      if(open&&pageViews.length)fillThumbs();else if(open&&!same)showing=load();
      planPopup();
    }
    list.onclick=()=>showThumbs(thumbs.hidden);
    exit.onclick=()=>{dismiss();select.focus({preventScroll:true});};
    scroller.tabIndex=0;scroller.setAttribute('aria-label','PDF pages');
    // ---- reading aloud ----------------------------------------------------
    // A page's lines, fetched when the page is not on screen yet.
    async function lines(number,strict=false){
      await showing;
      const view=pageViews.find(item=>item.number===number);
      // If PDFKit's line reply exceeded 512 KiB, only the initial picture
      // exists. Its empty lines let the text-only reader page through the PDF.
      if(!view&&request&&pageViews[0]?.page?.pages===null)return pageViews[0].page.lines;
      if(!view||!request)return null;
      if(view.page)return view.page.lines;
      const turn=serial;
      if(!loading.has(number))loading.set(number,fetchPage(number,request.signal).then(page=>{
        if(turn!==serial)return null;
        showPage(view,page);return view.page.lines;
      }).finally(()=>loading.delete(number)));
      return strict?loading.get(number):loading.get(number).catch(()=>null);
    }
    // The yellow marker on the sentence being read. `follow` keeps it in sight.
    function mark(place,follow){
      spoken=place;
      for(const view of pageViews)view.voice.replaceChildren();
      const view=place&&pageViews.find(item=>item.number===place.page);
      if(!view)return;
      if(!view.page){void lines(place.page).then(found=>{if(found&&spoken===place)mark(place,follow);});return;}
      const boxes=speech.boxes(view.page.lines,place.spans);
      for(const box of boxes){
        const node=el('div','conversation-pdf-region-spoken');
        Object.assign(node.style,{left:box[0]/100+'%',top:box[1]/100+'%',width:(box[2]-box[0])/100+'%',height:(box[3]-box[1])/100+'%'});
        view.voice.append(node);
      }
      // The view stays put only while a note is being typed.
      if(follow&&boxes.length&&!section.hidden&&!drag&&!pending()&&doc.activeElement!==comment){
        const node=view.voice.firstChild.getBoundingClientRect(),last=view.voice.lastChild.getBoundingClientRect();
        const frame=scroller.getBoundingClientRect();
        const room=parseFloat(getComputedStyle(scroller).scrollPaddingBottom)||0;
        const visible=Math.max(0,scroller.clientHeight-room);
        if(node.top<frame.top+20||last.bottom>frame.bottom-room||node.left<frame.left||node.left>frame.right-20){
          scroller.scrollTop+=node.top-frame.top-Math.max(0,Math.min(visible/3,visible-(last.bottom-node.top)));
          if(node.left<frame.left||node.left>frame.right-20)scroller.scrollLeft+=node.left-frame.left-20;
        }
      }
    }
    // Scrolling by hand (never by the marker) stops following.
    for(const type of ['wheel','touchmove','keydown','pointerdown'])scroller.addEventListener(type,event=>{
      if(!reader||type==='pointerdown'&&event.target!==scroller||
         type==='keydown'&&!/^(Arrow|Page|Home|End| )/u.test(event.key))return;
      reader.scrolled?.();
    },{passive:true,signal:layout.signal});
    function setReader(value){
      reader=value;
      if(!reader){mark(null);read.hidden=true;}
      else if(!popup.hidden)read.hidden=!selected?.start;
    }
    // Reading aloud starts from selected text; not from a drawn area.
    const selectedStart=()=>!section.hidden&&selected?.kind==='text'?selected.start:null;
    // A hidden window stops loading but keeps the page, the zoom and an unfinished note.
    function pause(){commentTools.releaseVoice();if(!drag)return;const {lost}=drag;resetSelection();if(lost)reopen(lost);}
    function resume(){
      if(!pageViews.length)return;
      if(!section.hidden){loadNear();planPopup();}
      void loadThumbs();
    }
    // ---- what changed ------------------------------------------------------
    // The file as it was when the PDF was last clicked, or opened: the words of its pages and the
    // pictures of those that were shown. Every page of a file saved since is compared with it once.
    let was=null,reading=null;
    // A changed place stays yellow until the PDF is clicked. A drag selects and is no click.
    let pressed=null;
    scroller.addEventListener('pointerdown',event=>{pressed=event;},{capture:true,signal:layout.signal});
    scroller.addEventListener('click',event=>{
      if(!pressed||Math.hypot(event.clientX-pressed.clientX,event.clientY-pressed.clientY)>=4)return;
      was=pressed=null;for(const view of pageViews)view.changed.replaceChildren();
    },{capture:true,signal:layout.signal});
    async function lightUp(view){
      const {page,number}=view,file=was,old=file?.pages.get(number);
      if(!page||!file||file.done.has(number))return;
      file.done.add(number);
      file.words??=wordsBefore(file.pages);
      const now=()=>pageViews.map(item=>linesOf(item.number)).filter(Boolean).map(lines=>foldWords(lines,true).text);
      let boxes=changedBoxes(page.lines,file.words,now);
      // Words can have come over from the page before or after, if that one is not known.
      if(boxes.length&&[number-1,number,number+1].some(n=>n>=1&&n<=file.count&&!file.pages.has(n)))return;
      if(!boxes.length&&old?.blob&&sameWords(old.lines,page.lines))boxes=await changedPicture(old.blob,page.blob).catch(()=>[]);
      if(view.page!==page||was!==file)return;
      for(const [x0,y0,x1,y1] of boxes){
        const node=el('div','conversation-pdf-region-changed');
        Object.assign(node.style,{left:x0/100+'%',top:y0/100+'%',width:(x1-x0)/100+'%',height:(y1-y0)/100+'%'});
        view.changed.append(node);
      }
    }
    // The words of every page, while they can still be read: the file is about to change.
    const readAll=()=>reading??=Promise.resolve(showing).then(async()=>{
      const turn=serial,far=view=>Math.abs(view.number-shown);
      for(const {number} of [...pageViews].sort((a,b)=>far(a)-far(b))){
        if(turn!==serial||!scope.current())return;
        await wordsOf(number);
      }
    }).catch(()=>{}).finally(()=>{reading=null;});
    // ---- the file saved again ---------------------------------------------
    // A comment being written here, or reading aloud. `adding`: the comment goes along.
    const busy=adding=>Boolean(reader)||(adding?!saving:saving||Boolean(drag)||!popup.hidden);
    // A line above the pages comes or goes, and the pages stay where they are on the screen.
    function steady(change){
      const top=()=>scroller.getBoundingClientRect().top,old=top();
      change();scroller.scrollTop+=top()-old;
    }
    /* Draw the pages from the new file at the same place and scale. They change all at
       once, when every page in sight is read and decoded; until then, and when the new
       file cannot be read (false), the old ones stay. null: interrupted, ask again. */
    async function renew(note,adding=false){
      const next=grantOf(note),turn=serial,fresh=new Map();
      if(busy(adding))return null;
      if(!pageViews.length){grant=next;if(inUse()){clear();showing=load();}return true;}
      let version=null,total=null;
      const inSight=()=>{
        const frame=scroller.getBoundingClientRect();
        const seen=pageViews.filter(({node})=>{const r=node.getBoundingClientRect();return r.bottom>frame.top&&r.top<frame.bottom;});
        // Closed pages have no size: the one they open at stands for them.
        return seen.length?seen:pageViews.filter(view=>view.number===shown);
      };
      const read=async number=>{
        const reply=await scope.request({pdf_page:number},request.signal,next),page=raster(reply,number);
        if(!page||location&&reply.location&&reply.location!==location||version&&page.version!==version)throw Error('page_unavailable');
        const image=picture(number),url=root.URL.createObjectURL(page.blob);
        fresh.set(number,{page,image,url});image.src=url;
        version=page.version;total??=page.pages;
        await image.decode();
      };
      const drop=result=>{for(const {url} of fresh.values())root.URL.revokeObjectURL(url);return result;};
      const interrupted=()=>turn!==serial||busy(adding)||!scope.current();
      try{
        for(;;){
          // Scrolling goes on meanwhile. Past the new end, the last page comes into sight.
          const number=inSight().map(view=>Math.min(view.number,total??view.number)).find(item=>!fresh.has(item));
          if(!number)break;
          try{await read(number);}
          catch(error){if(error.code!=='pdf_page_out_of_range'||fresh.has(1))throw error;await read(1);}
          if(interrupted())return drop(null);
        }
      }catch(_){return drop(interrupted()?null:false);}
      if(version===scope.version){grant=next;return drop(true);} // the same file, copied or moved
      const top=()=>scroller.getBoundingClientRect().top,anchor=inSight()[0];
      const spot=()=>{const r=anchor.node.getBoundingClientRect();return [r.top-top(),r.height];};
      const [above,height]=spot();
      markNotes();
      const pages=new Map();
      for(const {number,page} of pageViews){const lines=linesOf(number);if(lines)pages.set(number,{lines,blob:page?.blob});}
      // Not clicked since it last changed: the older file stays the one to compare with. What
      // was not read of it then is taken from this one.
      if(was)for(const [number,page] of pages){
        const old=was.pages.get(number);
        if(!old){if(number<=was.count)was.pages.set(number,page);}
        else if(!old.blob&&sameWords(old.lines,page.lines))old.blob=page.blob;
      }
      was={pages:was?.pages??pages,count:was?.count??pageViews.length,words:null,done:new Set()};
      grant=next;scope.version=version;serial++;loading.clear();texts.clear();
      if(total&&observer){
        while(pageViews.length>total){
          const gone=pageViews.pop();observer.unobserve(gone.node);near.delete(gone);gone.node.remove();
          if(gone.url)root.URL.revokeObjectURL(gone.url);
        }
        const like=fresh.values().next().value.page;
        while(pageViews.length<total)observer.observe(addView(pageViews.length+1,like).node);
        onPages?.(total);
        // The page that was open, or is to be opened next, may be gone.
        going=Math.min(going,total);
        if(shown>total){shown=total;onPage?.(shown);}
      }
      for(const button of thumbs.children){delete button.firstChild.dataset.drawn;delete button.dataset.failed;}
      ink?.clear();
      // The other pages keep their old picture until they are near and read again.
      for(const view of pageViews){
        view.page=null;view.failed=false;view.changed.replaceChildren();
        const item=fresh.get(view.number);
        if(item){showPage(view,item.page,item);fresh.delete(view.number);}
      }
      drop();
      if(anchor.node.isConnected){
        const [now,size]=spot(),shift=now-above*size/height;
        if(Math.abs(shift)>=1)scroller.scrollTop+=shift;
      }
      if(!adding)steady(()=>{status.textContent=hintText();});
      if(!thumbs.hidden)fillThumbs();
      if(!finder.hidden&&query.value.trim())void lookFor(true);
      loadNear();void carryNotes();
      return true;
    }
    // Whether the pages here are still those of the saved file. Not known before any was read.
    const same=async(strict=false)=>pageViews.length>0&&await scope.request({pdf_version:scope.version},request.signal)
      .then(reply=>reply?.ok===true,error=>{if(strict)throw error;return false;});
    // An Edit view counts as open for its file once its pages were asked for.
    const ink=!fill?null:root.OrreryInk?.mount({
      host:beside.closest('.conversation-preview')||section,scroller,signal:layout.signal,stage,proofs,field:'pdfRegionProof',mine,
      share:()=>!source.peerPdf?.()&&{target:{...grant,version:scope.version},current:scope.current},
      current:item=>item.version===scope.version&&!item.stale,composer:()=>composer,
      ready(){if(!scope.current()||saving||pending())return false;if(selected)resetSelection();return true;},
      zoom:r=>setZoom(Math.max(.5,Math.min(3,zoom*r))),
      create(page,text){
        return issueProof(text,scope.version,{kind:'area',boxes:[{page,box:[0,0,10000,10000]}]});
      },
      edit(page,box,text,files,inkEdit){selected={kind:'area',boxes:[{page,box}],inkEdit};openPopup(text,true,files);},
    });
    function saveInk(){
      if(!scope.current()||saving)return false;
      const files=commentTools.entries();
      if(!selected.inkEdit(comment.value,files))return false;
      written=comment.value;
      if(commentTools.changed())commentTools.load(files);
      return true;
    }
    const shared={sync,open:openMine,key:draftKey,current:()=>scope.current()};if(!fill)views.add(shared);
    paintKeys();
    return Object.freeze({dismiss,show,hide(){commentTools.releaseVoice();section.hidden=true;paintKeys();markThumb();},pause,resume,goTo,keepPlace,selectedStart,
      version:()=>scope.version,showThumbs,thumbsOpen:()=>!thumbs.hidden,
      lines,mark,setReader,busy:()=>busy(),renew,same,readAll,page:()=>pageViews.length?going||shown:null,pageCount:()=>pageViews.length,dispose(){
      disposed=true;views.delete(shared);layout.abort();if(placement)root.cancelAnimationFrame(placement);dismiss();
      for(const node of [section,select,tools,thumbs,float])node.remove();
    }});
  }
  const hasDraft=key=>drafts.has(key);
  // The file of a note that was put away unfinished, if there is one.
  const draftName=()=>[...drafts.values()].at(-1)?.[0].name;
  function snapshot(proof,windowOnly=false){
    const item=proofs.get(proof);
    if(!item)return null;
    const {scope,number,...saved}=item;
    return {...saved,...(windowOnly?{number}:{}),grant:scope.grant,referenceLabel:scope.referenceLabel,filePath:scope.filePath};
  }
  function restore(saved){
    const proof=Object.freeze({});
    const scope={referenceLabel:saved.referenceLabel,filePath:saved.filePath,
      grant:saved.grant,version:saved.version,closed:()=>true,current:()=>false};
    proofs.set(proof,{...saved,scope,number:saved.number??++noteNumber});
    return proof;
  }
  const inkFor=proof=>proofs.get(proof)?.ink?proofs.get(proof):null;
  root.OrreryPdfRegionNote=Object.freeze({inkFor,snapshot,restore,mount,hasDraft,draftName,documentToken,openFor,verifyForSend,syncNotes,openNote,showsPages,point,area,rectOf,regionAnchor,SCALE,textPosition,joinText,findText,speech});
})(typeof window==='undefined'?globalThis:window);
