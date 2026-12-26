/* Shared voice dictation and attachment controls for comment boxes. */
(function(root){
  'use strict';

  const MIC_SVG='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 10v2a7 7 0 0 0 14 0v-2 M12 19v3"/></svg>';
  const VOICE_LABELS={starting:'Starting',listening:'Listening',finishing:'Transcribing'};
  const sameEntries=(a,b)=>a===b||Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&a.every((e,i)=>e===b[i]);
  const releaseEntries=entries=>{for(const e of entries||[])if(e?.preview)try{URL.revokeObjectURL(e.preview);}catch(_){}};

  function summaryText(entries){
    const names=(entries||[]).map(e=>e?.name).filter(Boolean);
    return names.length?names.length+' attachment'+(names.length===1?'':'s')+' ('+names.slice(0,2).join(', ')+(names.length>2?', +'+(names.length-2):'')+')':'';
  }

  function appendSpoken(textarea,text){
    const clean=String(text||'');
    if(!clean)return;
    const draft=textarea.value,space=/[a-z0-9]$/i.test(draft)&&/^[a-z0-9]/i.test(clean);
    textarea.value=draft+(space?' ':'')+clean;
    textarea.dispatchEvent(new Event('input',{bubbles:true}));
  }

  function attach({
    box,textarea,buttons=[],signal,onChange=()=>{},onError=m=>root.showToast?.(m,true),
    mayEdit=()=>true,canAttach=()=>true,attachReason=()=>'Attachments are unavailable for this view.',
  }){
    const doc=box.ownerDocument||document,el=(tag,cls)=>Object.assign(doc.createElement(tag),{className:cls});
    const list=el('ul','prompt-attachments conversation-comment-attachments');
    list.setAttribute('aria-label','Comment attachments');list.hidden=true;
    const picker=Object.assign(doc.createElement('input'),{type:'file',multiple:true,hidden:true});
    const bar=el('div','conversation-comment-actions');
    const clip=el('button','cockpit-control conversation-action conversation-comment-clip');
    clip.type='button';clip.innerHTML=root.OrreryIcons?.markup('paperclip')||'';
    const mic=el('button','cockpit-control conversation-action conversation-comment-mic');
    mic.type='button';mic.setAttribute('aria-pressed','false');mic.innerHTML=MIC_SVG;
    const voiceState=el('span','conversation-comment-voice-state');
    voiceState.setAttribute('role','status');voiceState.hidden=true;
    const spacer=el('span','conversation-comment-spacer');spacer.setAttribute('aria-hidden','true');
    bar.append(picker,clip,mic,voiceState,spacer,...buttons);
    box.classList.add('has-comment-tools');
    box.replaceChildren(list,textarea,bar);

    let savedEntries=[],voiceActive=false,finishing=false,syncing=false;
    let saveAfter=null;
    const attachments=root.OrreryPromptAttachments.mount({
      host:box,clip,picker,list,revokeOnRemove:false,
      onChange:()=>{if(!syncing)onChange();},onError,mayEdit:()=>mayEdit()&&canAttach(),
    });
    const label=(btn,text)=>{if(btn.title!==text){btn.title=text;btn.setAttribute('aria-label',text);}};
    const voiceBlock=()=>{
      const v=root.OrreryVoiceInput;
      if(!v?.startComment)return 'Voice input is unavailable right now.';
      return v.busyReason?.()||'';
    };
    function syncAvailability(){
      const attachOk=mayEdit()&&canAttach();
      clip.disabled=!attachOk;
      label(clip,attachOk?'Attach files':(canAttach()?'Attachments unavailable right now.':attachReason()));
      if(voiceActive){mic.disabled=finishing;label(mic,finishing?'Transcribing':'Stop dictating to comment');return;}
      const reason=voiceBlock(),voiceOk=mayEdit()&&!reason;
      mic.disabled=!voiceOk;
      label(mic,voiceOk?'Start voice input':(reason||'Voice input is unavailable right now.'));
    }
    function paintVoice(state){
      finishing=state==='finishing';
      voiceActive=finishing||state==='starting'||state==='listening';
      mic.setAttribute('aria-pressed',String(voiceActive));
      box.toggleAttribute('data-comment-voice',voiceActive);
      voiceState.textContent=voiceActive?(VOICE_LABELS[state]||'Listening'):'';
      voiceState.hidden=!voiceActive;
      if(voiceActive)voiceState.dataset.state=state;else delete voiceState.dataset.state;
      syncAvailability();
      if(!syncing)onChange();
    }
    const sink={
      canAccept:()=>voiceActive&&!box.hidden&&box.isConnected&&mayEdit(),
      insert:text=>{if(sink.canAccept())appendSpoken(textarea,text);},
      onState:paintVoice,
      onRelease:(interrupted,reason)=>{
        const save=saveAfter;
        save?.removeAttribute('aria-busy');saveAfter=null;
        const commit=save&&!interrupted&&sink.canAccept();
        const warn=voiceActive&&finishing&&interrupted&&!reason;
        paintVoice('idle');
        if(warn)onError('Dictation interrupted. Check the last words.');
        if(commit)save.click();
      },
    };
    function finishVoice(save){
      if(!voiceActive)return false;
      if(save){saveAfter=save;save.setAttribute('aria-busy','true');}
      if(!finishing){
        paintVoice('finishing');
        root.OrreryVoiceInput.releaseComment(sink,true);
      }
      return true;
    }
    const releaseVoice=()=>{
      if(!voiceActive)return;
      voiceActive=false;
      root.OrreryVoiceInput?.releaseComment?.(sink);
      paintVoice('idle');
    };
    mic.addEventListener('click',event=>{
      event.stopPropagation();
      if(finishVoice())return;
      const reason=voiceBlock();
      if(!mayEdit()||reason){onError(reason||'Voice input is unavailable right now.');syncAvailability();return;}
      if(!root.OrreryVoiceInput?.startComment?.(sink))paintVoice('idle');
    },{signal});
    textarea.addEventListener('paste',event=>{
      const files=root.OrreryPromptAttachments.eventFiles(event.clipboardData);
      if(!files.length)return;
      event.preventDefault();
      if(!mayEdit()||!canAttach()){onError(attachReason());return;}
      attachments.add(files);
    },{signal});
    root.addEventListener?.('orrery:voice-ready',syncAvailability,{signal});
    signal?.addEventListener('abort',releaseVoice,{once:true});

    // Pick a side from the opening size, not the growing text. Recompute
    // against the current selection on scroll.
    let openingHeight=0;
    function place(clip,anchor,finger=false){
      box.style.visibility=anchor?'visible':'hidden';
      if(!anchor)return;
      box.style.width=Math.max(0,Math.min(340,clip.right-clip.left))+'px';
      box.style.maxHeight='';
      textarea.style.height='auto';
      textarea.style.height=textarea.scrollHeight+'px';
      openingHeight||=box.offsetHeight;
      const within=(value,low,high)=>Math.max(low,Math.min(value,high));
      const left=within(anchor.left,clip.left,clip.right-box.offsetWidth);
      // Leave the phone's selection handles clear.
      const above=!finger&&anchor.top-28-openingHeight>=clip.top;
      const edge=within(above?anchor.top-28:anchor.bottom+(finger?28:6),clip.top,clip.bottom);
      const room=above?edge-clip.top:clip.bottom-edge;
      const controls=box.offsetHeight-textarea.offsetHeight;
      textarea.style.maxHeight=Math.min(120,Math.max(0,Math.floor(room)-controls))+'px';
      // When the view is short, let the attachment list scroll before the
      // action row is pushed out of reach.
      box.style.maxHeight=Math.max(0,clip.bottom-clip.top)+'px';
      bar.style.flexShrink='0';
      // Files and voice controls can change the height since opening.
      const height=box.offsetHeight;
      const top=within(above?edge-height:edge,clip.top,clip.bottom-height);
      Object.assign(box.style,{left:left+'px',top:top+'px'});
    }
    function load(entries,baseline=entries){
      openingHeight=0;textarea.style.maxHeight='';
      syncing=true;
      savedEntries=Array.isArray(baseline)?baseline.slice():[];
      attachments.load(entries);
      syncing=false;syncAvailability();onChange();
    }
    function take(){
      syncing=true;
      const picked=attachments.take();savedEntries=[];
      syncing=false;onChange();return picked;
    }
    function clearNew(canceled=false,wasSaved=false){
      const current=attachments.entries,unsaved=current.filter(e=>!savedEntries.includes(e));
      syncing=true;attachments.load([]);savedEntries=[];syncing=false;
      releaseEntries(unsaved);onChange();
      if(canceled&&unsaved.length){
        onError((wasSaved?'Comment edit canceled · Discarded ':'Comment canceled · Not attached: ')+summaryText(unsaved));
      }
      return unsaved;
    }
    syncAvailability();
    return Object.freeze({
      load,place,entries:()=>attachments.entries,
      changed:()=>!sameEntries(attachments.entries,savedEntries),
      take,clearNew,syncAvailability,releaseVoice,finishVoice,
    });
  }

  root.OrreryCommentTools=Object.freeze({attach,releaseEntries,summaryText});
})(typeof window==='undefined'?globalThis:window);
