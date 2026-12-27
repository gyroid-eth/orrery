/* Pure document quote formatting for the cockpit and Phone Reader. */
(function(root){
  'use strict';

  const replyMarker=' | Reply: ';
  const quoteField=text=>JSON.stringify(text).replace(/[|\p{Cc}\p{Cs}\u2028\u2029\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu,
    character=>'\\u'+character.charCodeAt(0).toString(16).padStart(4,'0'));

  const encoder=new TextEncoder(),size=value=>encoder.encode(value).length;
  function attachmentListField(attachments){
    if(!Array.isArray(attachments)||!attachments.length)return '';
    return attachments.flatMap(item=>{
      if(typeof item==='string'&&item)return [quoteField(item)];
      const ref=typeof item?.ref==='string'&&item.ref?item.ref:typeof item?.path==='string'&&item.path?item.path:'';
      const name=typeof item?.name==='string'&&item.name?item.name:'';
      if(ref&&name&&name!==ref)return [quoteField(name+' ('+ref+')')];
      if(ref)return [quoteField(ref)];
      if(name)return [quoteField(name)];
      return [];
    }).join(', ');
  }
  // The passage is in the file more than once: the words around it tell which one is meant.
  const aroundField=note=>note.around?' | Around: '+quoteField(note.around):'';
  // Coordinates describe the rendered page, including for Office previews.
  function sentHeading(note){
    const h=note.heading;
    if(typeof h!=='string'||!/^PDF (area|text) · page \d+(?:–\d+)? · TeX location unverified$/u.test(h))return h;
    const ext=String(note.path).split('.').pop().toLowerCase();
    const label=ext==='pptx'?'PowerPoint preview':ext==='docx'?'Word preview':ext==='pdf'?'PDF':null;
    return label?label+h.slice(3,h.lastIndexOf(' · ')):h;
  }
  function formatQuote(value,reply){
    if(Array.isArray(value.quotes))return formatNotes(value,reply);
    const {agent,path,text,shortened=false}=value,heading=sentHeading(value);
    if(!text.trim())return null;
    const title='Reference: '+agent+' · document | File: '+quoteField(path)+
      (heading?' | Heading: '+quoteField(heading):'')+' | Quote: ';
    const limit=4096-size(reply);
    const base=title+quoteField(text)+(shortened?' (shortened)':'')+replyMarker;
    const withAround=!shortened&&value.around?title+quoteField(text)+aroundField(value)+replyMarker:null;
    if(withAround&&size(withAround)<=limit)return {prefix:withAround,text,shortened};
    if(size(base)<=limit)return {prefix:base,text,shortened};
    const characters=[...text];
    let left=1,right=Math.min(characters.length,4096),result=null;
    while(left<=right){
      const length=Math.floor((left+right)/2);
      const clipped=characters.slice(0,length).join('');
      const candidate=title+quoteField(clipped)+' (shortened)'+replyMarker;
      if(size(candidate)>limit)right=length-1;
      else{result={prefix:candidate,text:clipped,shortened:true};left=length+1;}
    }
    return result;
  }

  // Reads a sent quote back for its bubble. quoteField leaves no bar in a field, so the first marker starts the reply.
  function parseQuote(text){
    const match=/^Reference: [^|\n]+? · document \| File: ("[^|]+")(?: \| Heading: "[^|]+")? \| Quote: ("[^|]+")(?: \(shortened\))?(?: \| Around: "[^|]+")? \| Reply:(?: ([^]*)|(\r?\n[^]*))?$/.exec(text);
    const reply=match?.[3]??match?.[4]??'';
    if(!reply.trim())return null;
    try{return {path:JSON.parse(match[1]),quote:JSON.parse(match[2]),reply};}catch(_){return null;}
  }

  function formatNotes({agent,quotes},reply){
    const first=quotes[0];
    if(!first||quotes.length>4||typeof agent!=='string'||typeof first.path!=='string'||quotes.some(note=>
      note?.agent!==agent||note.path!==first.path||typeof note.text!=='string'||!note.text.trim()))return null;
    if(quotes.length===1&&!first.comment?.trim()&&!first.attachments?.length)return formatQuote(first,reply);
    let prefix='Document notes: '+quoteField(agent)+' | File: '+quoteField(first.path);
    for(const [index,note] of quotes.entries()){
      const attached=attachmentListField(note.attachments);
      prefix+=' | Note '+(index+1)+': '+(note.heading?'Heading: '+quoteField(sentHeading(note))+' | ':'')+
        'Quote: '+quoteField(note.text)+(note.shortened?' (shortened)':'')+aroundField(note)+
        (note.comment?.trim()?' | Instruction: '+quoteField(note.comment.trim()):'')+
        (attached?' | Attachments: '+attached:'');
    }
    if(reply.length)prefix+=replyMarker;
    return size(prefix)+size(reply)<=4096?{prefix,text:first.text,shortened:false}:null;
  }

  const desktopNoteCountMax=256,desktopNoteBytesMax=2*1024*1024;
  function formatDesktopNoteBundle(value,reply='',options={}){
    const trailerBytes=Number.isSafeInteger(options?.trailerBytes)&&options.trailerBytes>0?options.trailerBytes:0;
    const {agent,quotes}=value||{};
    const first=Array.isArray(quotes)&&quotes[0],path=first?.path;
    if(!first||quotes.length>desktopNoteCountMax||typeof agent!=='string'||!agent||
      typeof path!=='string'||!path||typeof reply!=='string'||
      agent.length+path.length+reply.length>desktopNoteBytesMax)return null;
    let bytes=0;
    const lines=[];
    const append=line=>{
      if(line.length>desktopNoteBytesMax-bytes)return false;
      const used=size(line);
      if(used>desktopNoteBytesMax-bytes)return false;
      lines.push(line);bytes+=used;return true;
    };
    const pathField=quoteField(path),agentField=quoteField(agent);
    if(!append('Document notes\nFile: '+pathField+'\n'))return null;
    let inline='Document notes: '+agentField+' | File: '+pathField;
    const replyBytes=size(reply);
    const notesOnly=!reply.trim();
    for(const [index,note] of quotes.entries()){
      if(note?.agent!==agent||note.path!==path||note.shortened||
        typeof note.text!=='string'||!note.text.trim()||
        (note.heading!=null&&typeof note.heading!=='string')||(note.around!=null&&typeof note.around!=='string')||
        (note.comment!=null&&typeof note.comment!=='string'))return null;
      const heading=sentHeading(note)??'',comment=note.comment??'',attached=attachmentListField(note.attachments);
      if((notesOnly&&!comment.trim()&&!attached)||
        heading.length+note.text.length+comment.length+attached.length>desktopNoteBytesMax-bytes)return null;
      const h=heading?quoteField(heading):'',q=quoteField(note.text),c=quoteField(comment);
      const label='Note '+(index+1)+':';
      if(!append('\n'+label+'\n'+(h?'Heading: '+h+'\n':'')+'Quote: '+q+'\n'+(note.around?'Around: '+quoteField(note.around)+'\n':'')+
        (comment.trim()?'Instruction: '+c+'\n':'')+
        (attached?'Attachments: '+attached+'\n':'')))return null;
      if(inline!==null){
        inline+=' | '+label+' '+(h?'Heading: '+h+' | ':'')+'Quote: '+q+aroundField(note)+
          (comment.trim()?' | Instruction: '+c:'')+
          (attached?' | Attachments: '+attached:'');
        if(size(inline)+replyBytes+(reply.length?replyMarker.length:0)+trailerBytes>4096)inline=null;
      }
    }
    if(reply.length&&!append('\nReply: '+quoteField(reply)+'\n'))return null;
    if(inline!==null&&reply.length)inline+=replyMarker+reply;
    return {text:lines.join(''),bytes,count:quotes.length,inline};
  }

  const isMobileMarker=value=>typeof value==='string'&&/^\[(?:image|file): '/u.test(value);
  const markerBase=value=>{
    const m=/^\[(?:image|file): '(.*)'\]$/u.exec(String(value||''));
    return m?(m[1].replaceAll("'\\''","'").split(/[\\/]/).pop()||''):'';
  };

  function collectAttachmentMarkers(quotes){
    const seen=new Set(),out=[];
    for(const note of Array.isArray(quotes)?quotes:[]){
      for(const att of Array.isArray(note?.attachments)?note.attachments:[]){
        if(att?.marker&&!seen.has(att.marker)){seen.add(att.marker);out.push(att.marker);}
      }
      if(note?.cropRef&&!seen.has(note.cropRef)){seen.add(note.cropRef);out.push(note.cropRef);}
    }
    return out;
  }

  function formatImageAreaNote({x0,y0,x1,y1,width,height,sha256,cropRef,cropLabel}){
    if(![x0,y0,x1,y1,width,height].every(n=>Number.isInteger(n)&&n>=0)||
      x1<=x0||y1<=y0||x1>width||y1>height||typeof sha256!=='string'||!/^[0-9a-f]{64}$/u.test(sha256))return null;
    const rawCrop=typeof cropRef==='string'?cropRef.trim():'';
    const shownCrop=isMobileMarker(rawCrop)?(cropLabel||'crop.png'):rawCrop;
    const crop=shownCrop?'; crop: '+shownCrop:'';
    return {
      heading:`Image area · ${x0},${y0}–${x1},${y1} px`,
      text:`Image area: pixels x0,y0,x1,y1=${x0},${y0},${x1},${y1} of ${width}x${height}; oriented top-left; SHA-256 ${sha256}${crop}.`,
    };
  }

  function formatPins({summary,attachments,notes=[]}){
    const parts=[];
    const files=list=>list?.map(a=>quoteField(a.label+' ('+markerBase(a.marker)+')')).join(', ');
    if(summary?.trim())parts.push('Overall: '+quoteField(summary.trim()));
    if(attachments?.length)parts.push('Overall attachments: '+files(attachments));
    notes.forEach((note,index)=>{
      parts.push('Note '+(index+1)+': File: '+quoteField(note.path));
      if(note.heading)parts.push('Heading: '+quoteField(sentHeading(note)));
      if(note.text)parts.push('Quote: '+quoteField(note.text));
      if(note.around)parts.push('Around: '+quoteField(note.around));
      if(note.comment?.trim())parts.push('Instruction: '+quoteField(note.comment.trim()));
      if(note.attachments?.length)parts.push('Attachments: '+files(note.attachments));
    });
    return {body:parts.join(' | '),markers:collectAttachmentMarkers([{attachments},...notes])};
  }

  root.OrreryDocumentQuote=Object.freeze({quoteField,markerBase,formatImageAreaNote,collectAttachmentMarkers,formatPins,formatQuote,parseQuote,formatDesktopNoteBundle,attachmentListField});
})(typeof window==='undefined'?globalThis:window);
