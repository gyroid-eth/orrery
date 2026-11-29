/* A reference stays browser-local beside the original composer until Send. */
(function(root){
  'use strict';
  function parse(text){
    if(typeof text!=='string'||!text.startsWith('Reference: '))return null;
    const lines=text.replace(/\r\n?/g,'\n').split('\n');
    // Mobile sends one line and escapes the quoted selection as a JSON string.
    const oneLine=lines.length===1&&/^Reference: (.+?) \| Recorded message: (\S+) \| Quote: ("(?:[^"\\\x00-\x1f]|\\.)*") \| Reply: (.*)$/.exec(lines[0]);
    const fields=(oneLine?oneLine[1]:lines[0].slice(11)).split(' · '),[agent,role,ts]=fields;
    const id=oneLine?oneLine[2]:/^Recorded message: (\S+)$/.exec(lines[1]||'')?.[1];
    if(!id||!agent||agent.trim()!==agent||!/^\S+$/.test(role||'')||fields.length<2||fields.length>3)return null;
    if(ts!==undefined&&(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(ts)||!Number.isFinite(Date.parse(ts))))return null;
    let quote,reply;
    if(oneLine){
      try{quote=JSON.parse(oneLine[3]);}catch(_){return null;}
      reply=oneLine[4];
    }else{
      let end=2;
      while(lines[end]?.startsWith('> '))end++;
      if(end===2||lines[end]!=='')return null;
      quote=lines.slice(2,end).map(line=>line.slice(2)).join('\n');
      reply=lines.slice(end+1).join('\n');
    }
    return quote.trim()&&reply.trim()?{agent,ts,id,quote,reply}:null;
  }
  function mount({host,input,getTarget,onError=()=>{}}){
    let reference=null,target=null;
    const screen=host.closest('.screen');
    const card=document.createElement('section');card.className='conversation-reply-reference';card.hidden=true;
    card.setAttribute('aria-label','Reply reference');
    const label=document.createElement('div');label.className='conversation-reply-label';
    const quote=document.createElement('blockquote');quote.className='conversation-reply-quote';
    const remove=document.createElement('button');remove.type='button';remove.className='conversation-reply-remove';
    remove.textContent='×';remove.title='Remove reference';remove.setAttribute('aria-label',remove.title);
    card.append(label,quote,remove);host.prepend(card);
    for(const type of ['pointerdown','mousedown','keydown','keyup'])card.addEventListener(type,event=>event.stopPropagation());
    function size(){
      const space=reference?Math.ceil(card.getBoundingClientRect().height)+8:0;
      screen.style.setProperty('--conversation-reply-space',space+'px');
    }
    const observer=new ResizeObserver(size);observer.observe(card);
    function clear(){
      reference=target=null;card.hidden=true;label.textContent=quote.textContent='';
      host.classList.remove('has-conversation-reference','has-document-quote');size();
    }
    const documents=()=>root.OrreryConversationDocument;
    function setDraft(value){
      input.value=value;
      input.dispatchEvent(new Event('input',{bubbles:true}));
    }
    remove.onclick=()=>{
      const draft=reference?.kind==='document'?(documents().draftReply(input.value)??input.value):null;
      clear();if(draft!==null)setDraft(draft);input.focus({preventScroll:true});
    };
    const emptyDraft=()=>{if(reference?.kind==='document'&&!input.value.trim())clear();};
    input.addEventListener('input',emptyDraft);
    function add(value,beforeFocus){
      const selected=getTarget(value.agent);
      if(!selected||selected.session!==value.agent||!value.isCurrent()){
        onError('Reference unavailable — select its agent and try again.');return false;
      }
      if(typeof value.text!=='string'||!value.text.trim()||value.kind!=='document'&&value.text.length>8192){
        onError('Select up to 8,192 characters to reference.');return false;
      }
      const previousDocument=reference?.kind==='document';
      const reply=previousDocument?(documents().draftReply(input.value)??input.value):input.value;
      const quoted=value.kind==='document'?documents().quoteDraft(value,reply):null;
      if(value.kind==='document'&&!quoted){onError('Shorten the input to make room for the quote.');return false;}
      beforeFocus?.();
      reference=value;target=selected;
      const at=new Date(value.ts),time=Number.isFinite(at.getTime())?at.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'';
      label.textContent=[value.agent,quoted?(quoted.shortened?'Document quote shortened':'Document quote'):
        value.kind==='file'?'File reference':'Message reference',time].filter(Boolean).join(' · ');
      quote.hidden=Boolean(quoted);quote.textContent=quoted?'':value.text;quote.title=quote.textContent;card.hidden=false;
      host.classList.add('has-conversation-reference');host.classList.toggle('has-document-quote',Boolean(quoted));
      if(quoted||previousDocument)setDraft(quoted?.draft??reply);
      size();input.focus({preventScroll:true});
      input.setSelectionRange(input.value.length,input.value.length);
      return true;
    }
    function check(value,pinned,selected){
      if(!value)return true;
      const same=selected&&pinned.pane===selected.pane&&pinned.paneId===selected.paneId&&
        pinned.session===selected.session&&pinned.socket===selected.socket&&value.isCurrent();
      if(!same)onError('Reference belongs to '+value.agent+' — select its original conversation or remove the reference.');
      return Boolean(same);
    }
    function guard(recipients=[]){
      const value=reference,pinned=target;
      return selected=>{
        if(value?.kind==='document'&&recipients.length&&(recipients.length!==1||recipients[0]!==value.agent)){
          onError('Send the document quote to '+value.agent+' or remove the reference.');return false;
        }
        return check(value,pinned,selected);
      };
    }
    function compose(text){
      if(!reference||reference.kind==='document')return text;
      const title='Reference: '+reference.agent+' · '+reference.role+(reference.ts?' · '+reference.ts:'');
      const provenance='Recorded message: '+reference.eventId;
      const quoted=reference.text.replace(/\r\n?/g,'\n').split('\n').map(line=>'> '+line).join('\n');
      return title+'\n'+provenance+'\n'+quoted+'\n\n'+text;
    }
    const draftForStorage=()=>reference?.kind==='document'?(documents().draftReply(input.value)??''):input.value;
    return Object.freeze({add,guard,compose,clear,draftForStorage,get hasReference(){return Boolean(reference);},
      dispose(){input.removeEventListener('input',emptyDraft);observer.disconnect();clear();card.remove();}});
  }
  root.OrreryConversationReply=Object.freeze({mount,parse});
})(window);
