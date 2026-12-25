/* A reference stays browser-local beside the original composer until Send. */
(function(root){
  'use strict';
  function parse(text){
    if(typeof text!=='string'||!text.startsWith('Reference: '))return null;
    const lines=text.replace(/\r\n?/g,'\n').split('\n');
    // Mobile sends a single-line header with a JSON-escaped quote; its reply may contain newlines.
    const oneLine=/^Reference: (.+?) \| Recorded message: (\S+) \| Quote: ("(?:[^"\\\x00-\x1f]|\\.)*") \| Reply:(?: (.*))?$/.exec(lines[0]);
    const fields=(oneLine?oneLine[1]:lines[0].slice(11)).split(' · '),[agent,role,ts]=fields;
    const id=oneLine?oneLine[2]:/^Recorded message: (\S+)$/.exec(lines[1]||'')?.[1];
    if(!id||!agent||agent.trim()!==agent||!/^\S+$/.test(role||'')||fields.length<2||fields.length>3)return null;
    if(ts!==undefined&&(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(ts)||!Number.isFinite(Date.parse(ts))))return null;
    let quote,reply;
    if(oneLine){
      try{quote=JSON.parse(oneLine[3]);}catch(_){return null;}
      reply=[oneLine[4]??'',...lines.slice(1)].join('\n');
    }else{
      let end=2;
      while(lines[end]?.startsWith('> '))end++;
      if(end===2||lines[end]!=='')return null;
      quote=lines.slice(2,end).map(line=>line.slice(2)).join('\n');
      reply=lines.slice(end+1).join('\n');
    }
    return quote.trim()&&reply.trim()?{agent,role,ts,id,quote,reply}:null;
  }
  const normalize=value=>String(value||'').replace(/\s+/gu,' ').trim();
  function matches(sentText,recordText){
    const sent=parse(sentText),record=parse(recordText);
    if(!sent||!record)return false;
    // The reference header's timestamp is decorative: Antigravity writes the
    // turn time there, while the composer kept the quoted message's time.
    // The quoted message id, sender, role, quote and reply identify the send.
    if(sent.agent!==record.agent||sent.id!==record.id||sent.role!==record.role)return false;
    if(normalize(sent.quote)!==normalize(record.quote))return false;
    return normalize(sent.reply)===normalize(record.reply);
  }
  function mount({host,input,getTarget,onError=()=>{}}){
    let reference=null,target=null,version=0;
    const screen=host.closest('.screen');
    const card=document.createElement('section');card.className='conversation-reply-reference';card.hidden=true;
    card.setAttribute('aria-label','Reply reference');
    const label=document.createElement('div');label.className='conversation-reply-label';
    const quote=document.createElement('blockquote');quote.className='conversation-reply-quote';
    const edit=document.createElement('textarea');edit.className='conversation-reply-edit';edit.rows=2;
    edit.setAttribute('aria-label','Document quote');edit.hidden=true;
    const remove=document.createElement('button');remove.type='button';remove.className='conversation-reply-remove';
    remove.textContent='×';remove.title='Remove reference';remove.setAttribute('aria-label',remove.title);
    card.append(label,quote,edit,remove);host.prepend(card);
    for(const type of ['pointerdown','mousedown','keydown','keyup'])card.addEventListener(type,event=>event.stopPropagation());
    function size(){
      const space=reference?Math.ceil(card.getBoundingClientRect().height)+8:0;
      screen.style.setProperty('--conversation-reply-space',space+'px');
    }
    const observer=new ResizeObserver(size);observer.observe(card);
    function clear(){
      if(reference)version++;
      reference=target=null;card.hidden=true;label.textContent=quote.textContent='';
      edit.value='';label.removeAttribute('title');host.classList.remove('has-conversation-reference');size();
    }
    const documents=()=>root.OrreryConversationDocument;
    remove.onclick=()=>{clear();input.focus({preventScroll:true});};
    edit.oninput=()=>{
      if(reference?.kind==='document'){reference={...reference,text:edit.value};version++;}
    };
    function add(value,beforeFocus){
      const selected=getTarget(value.agent);
      if(!selected||selected.session!==value.agent||!value.isCurrent()){
        onError('Reference unavailable — select its agent and try again.');return false;
      }
      if(typeof value.text!=='string'||!value.text.trim()||value.kind!=='document'&&value.text.length>8192){
        onError('Select up to 8,192 characters to reference.');return false;
      }
      const quoted=value.kind==='document'?documents().formatQuote(value,input.value):null;
      if(value.kind==='document'&&!quoted){onError('The file path, heading or reply leaves no room for a quote.');return false;}
      beforeFocus?.();
      reference=quoted?{...value,text:quoted.text,shortened:quoted.shortened}:value;target=selected;version++;
      const at=new Date(value.ts),time=Number.isFinite(at.getTime())?at.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'';
      label.textContent=[quoted?value.path:value.agent,quoted?(value.heading||'Document quote'):
        value.kind==='file'?'File reference':'Message reference',time].filter(Boolean).join(' · ');
      if(quoted?.shortened)label.textContent+=' · Quote shortened';
      label.title=label.textContent;
      quote.hidden=Boolean(quoted);quote.textContent=quoted?'':value.text;quote.title=quote.textContent;card.hidden=false;
      edit.hidden=!quoted;edit.value=quoted?.text||'';
      host.classList.add('has-conversation-reference');
      size();input.focus({preventScroll:true});
      input.setSelectionRange(input.value.length,input.value.length);
      return true;
    }
    function check(value,pinned,selected){
      if(!value)return true;
      if(!selected){onError('Wait for the reference’s terminal to reconnect.');return false;}
      const sameTerminal=/^\$[0-9]+$/.test(pinned.tmuxSessionId)&&
        pinned.tmuxSessionId===selected.tmuxSessionId&&Number.isSafeInteger(pinned.tmuxSessionCreated)&&
        pinned.tmuxSessionCreated>0&&pinned.tmuxSessionCreated===selected.tmuxSessionCreated&&
        ['mail_instance_id','mail_agent_id'].every(
          key=>pinned.pane.meta?.[key]===selected.pane.meta?.[key]);
      const same=(pinned.pane===selected.pane||sameTerminal)&&pinned.paneId===selected.paneId&&
        pinned.session===selected.session&&pinned.socket===selected.socket&&value.isCurrent();
      if(!same)onError('Reference belongs to '+value.agent+' — select its original conversation or remove the reference.');
      return Boolean(same);
    }
    function guard(recipients=[]){
      const value=reference,pinned=target;
      return selected=>{
        if(value!==reference)return false;
        // A selected passage travels with the draft, even before a named recipient
        // has a pane. The send path validates that destination independently.
        if(value?.kind==='text'&&(recipients.length?recipients.some(name=>name!==value.agent):
          selected&&selected.session!==value.agent))return true;
        if(value?.kind==='document'&&recipients.length&&(recipients.length!==1||recipients[0]!==value.agent)){
          onError('Send the document quote to '+value.agent+' or remove the reference.');return false;
        }
        return check(value,pinned,selected);
      };
    }
    function compose(text){
      if(!reference||reference.kind==='document')return text;
      const title='Reference: '+(reference.sourceName||reference.agent)+' · '+reference.role+(reference.ts?' · '+reference.ts:'');
      const provenance='Recorded message: '+reference.eventId;
      const quoted=reference.text.replace(/\r\n?/g,'\n').split('\n').map(line=>'> '+line).join('\n');
      return title+'\n'+provenance+'\n'+quoted+'\n\n'+text;
    }
    return Object.freeze({add,guard,compose,clear,get version(){return version;},
      get document(){return reference?.kind==='document'?reference:null;},
      get hasReference(){return Boolean(reference);},dispose(){observer.disconnect();clear();card.remove();}});
  }
  root.OrreryConversationReply=Object.freeze({mount,parse,matches});
})(window);
