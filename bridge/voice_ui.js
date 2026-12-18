// The composer owns delivery. Audio and Reader requests live only inside a voice session.
(()=>{
  'use strict';
  const el=id=>document.getElementById('voice'+id);
  const start=el('Start'),dock=el('Dock'),stop=el('Stop'),wave=el('Wave');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let live=null;

  function selected(){
    const names=promptRecipients.names;
    if(names.length>1||promptRecipients.hasRemote()||activeRemoteTab())return null;
    const target=captureComposerTarget();
    if(!target?.incarnation||names.length&&names[0]!==target.session)return null;
    const agent=currentAgentNamed(target.session);
    if(!agent?.running||!(agent.harness||agent.program||agent.cmd))return null;
    return target;
  }

  function display(state,text=''){
    el('Status').textContent=state;
    el('Caption').textContent=OrreryDemo.mask(text);
    stop.hidden=state!=='Speaking';
    dock.toggleAttribute('data-speaking',!stop.hidden);
  }

  function meter(session,level){
    const amplitude=reduced.matches||level<0.018?0:Math.min(24,Math.round(level*170));
    if(!amplitude&&!session.tail)return;
    const ctx=wave.getContext('2d');
    ctx.drawImage(wave,-10,0);
    ctx.clearRect(350,0,10,52);
    ctx.fillStyle=getComputedStyle(dock).color;
    ctx.fillRect(352,25-amplitude,5,2+2*amplitude);
    session.tail=amplitude?36:session.tail-1;
  }

  function interrupt(session){
    if(!session.speech)return;
    session.speech=null;
    speechSynthesis.cancel();
    session.generation++;
    if(session.ws.readyState===WebSocket.OPEN)session.ws.send('barge_in');
    display('Listening');
  }

  function close(reason){
    const session=live;
    if(!session)return;
    live=null;
    interrupt(session);
    session.abort.abort();
    session.node?.disconnect();
    session.stream?.getTracks().forEach(track=>track.stop());
    session.context?.close().catch(()=>{});
    session.ws?.close();
    dock.hidden=true;
    display('');
    start.setAttribute('aria-pressed','false');
    start.title='Start voice';
    start.setAttribute('aria-label',start.title);
    if(reason)showToast(reason,true);
  }

  function valid(session){
    if(live!==session)return false;
    if(!sameSteerTarget(session.target,selected())||session.revision!==promptRecipientRevision){
      close('Voice closed · Recipient changed');
      return false;
    }
    return true;
  }

  function readAloud(session,text){
    if(!valid(session))return;
    session.ws.send('reply');
    const voice=window.speechSynthesis?.getVoices().find(v=>v.localService&&
      v.lang.toLowerCase().startsWith(/[ぁ-んァ-ン一-龥]/u.test(text)?'ja':'en'));
    if(!voice){display('No local voice · Listening',text);return;}
    const utterance=new SpeechSynthesisUtterance(text.slice(0,1800));
    utterance.voice=voice;
    utterance.lang=voice.lang;
    session.speech=utterance;
    utterance.onend=utterance.onerror=event=>{
      if(live!==session||session.speech!==utterance)return;
      session.speech=null;
      display(event.type==='error'?'Playback unavailable · Listening':'Listening',text);
    };
    display('Speaking',text);
    speechSynthesis.speak(utterance);
  }

  async function historyPage(session,after){
    const query=new URLSearchParams({agent:session.target.session,limit:80});
    if(after){query.set('after',after);query.set('wait','12');}
    const response=await fetch('/telemetry/conversation?'+query,{signal:session.abort.signal,cache:'no-store'});
    const page=await response.json();
    if(!response.ok||page.agent!==session.target.session||!Array.isArray(page.events)||!page.after||page.reset)
      throw Error('Reader unavailable');
    return page;
  }

  async function deliver(session,text){
    if(!valid(session))return;
    if(session.pending){display('Still waiting · Repeat after reply');return;}
    const target=session.target,name=target.session,vocabulary=composerVocabulary(name);
    if(promptBusy||pendingAgentAction(name)||readerApproval?.question(target)||
       !vocabulary.program||/^[!/$>]|[\x00-\x1f]/u.test(text)||inspectPrompt(text,vocabulary)){
      display('Use text for this turn');return;
    }
    session.pending=true;
    display('Sending',text);
    try{
      // Take a cursor before submission. Never read an old or intervening turn aloud.
      let {after}=await historyPage(session);
      if(!valid(session))return;
      if(promptBusy){display('Composer busy · Repeat when ready');return;}
      const record={name,target,vocabulary,draft:text,singlePane:true};
      const results=await sendPreparedPrompt([record],text,value=>value,
        current=>valid(session)&&sameSteerTarget(current,target),[],false,null,null,
        {voice:true,manageDraft:false,quiet:true});
      if(!valid(session))return;
      if(results[0]?.status!=='accepted'){display('Check delivery in Reader');return;}
      display('Waiting',text);
      let matched=false;
      while(valid(session)){
        const page=await historyPage(session,after);
        if(!valid(session))return;
        after=page.after;
        let answer='';
        for(const event of page.events){
          if(event.kind==='mail'){display('Turn changed · Listening');return;}
          if(event.kind!=='text'||event.queued_notice)continue;
          if(event.role==='user'){
            if(matched||event.text.trim()!==text){display('Turn changed · Listening');return;}
            matched=true;
          }else if(matched&&event.role==='assistant'&&event.text.trim()){
            answer=event.text.trim();
          }
        }
        if(answer){readAloud(session,answer);return;}
        if(!page.has_newer)await new Promise(resolve=>setTimeout(resolve,300));
      }
    }catch{
      if(live===session)display('Check Reader · Use text');
    }finally{session.pending=false;}
  }

  async function begin(){
    const target=selected();
    if(!target){showToast('Select one active local agent',true);return;}
    if(!confirm('Send speech automatically to the selected agent? Missing models download from Hugging Face (up to 2.2 GB). Allow local Web Speech playback?'))return;
    const session=live={target,revision:promptRecipientRevision,abort:new AbortController(),generation:0,tail:36};
    start.setAttribute('aria-pressed','true');
    start.title='Close voice';
    start.setAttribute('aria-label',start.title);
    wave.getContext('2d').clearRect(0,0,wave.width,wave.height);
    dock.hidden=false;
    el('Profile').textContent='';
    display('Starting');
    try{
      const context=session.context=new (window.AudioContext||window.webkitAudioContext)();
      await context.resume();
      await OrreryDemo.ready;
      if(!valid(session))return;
      window.speechSynthesis?.getVoices();
      await context.audioWorklet.addModule('/voice_worklet.js');
      if(!valid(session))return;
      const stream=await navigator.mediaDevices.getUserMedia({audio:{
        echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      if(!valid(session)){stream.getTracks().forEach(t=>t.stop());return;}
      session.stream=stream;
      stream.getAudioTracks()[0].onended=()=>{if(live===session)close('Microphone disconnected');};
      const response=await fetch('/voice/session',{method:'POST',headers:{'Content-Type':'application/json'},
        body:'{}',signal:session.abort.signal});
      if(!response.ok)throw Error();
      const {ticket}=await response.json();
      if(!valid(session))return;
      const node=session.node=new AudioWorkletNode(context,'voice-capture');
      const ws=session.ws=new WebSocket('ws://'+location.host+'/voice/ws');
      ws.onopen=()=>ws.send(ticket);
      ws.onclose=()=>{if(live===session)close('Voice unavailable · Use text');};
      ws.onmessage=({data})=>{
        if(!valid(session))return;
        const event=JSON.parse(data);
        if(event.error){close(event.error);return;}
        if(event.fallback){session.ready=false;showToast(event.fallback,true);}
        if(event.loading){el('Profile').textContent=event.loading;display('Loading models');}
        if(event.ready){
          session.ready=true;
          display('Listening');
          if(!session.source){
            session.source=context.createMediaStreamSource(stream);
            session.source.connect(node);
            node.connect(context.destination);
          }
        }
        if(event.generation===session.generation&&event.text)void deliver(session,event.text);
      };
      node.port.onmessage=({data})=>{
        if(!session.ready||ws.readyState!==WebSocket.OPEN||!valid(session))return;
        if(ws.bufferedAmount>64000){close('Audio connection stalled');return;}
        if(data.level>0.018)interrupt(session);
        ws.send(data.pcm);
        meter(session,data.level);
      };
    }catch{
      if(live===session)close('Check microphone permissions and audio support · Use text');
    }
  }

  start.onclick=()=>live?close():begin();
  el('Close').onclick=event=>{event.stopPropagation();close();};
  dock.onclick=()=>{if(live)interrupt(live);};
  window.addEventListener('keydown',event=>{
    if(live&&event.key==='Escape'){
      event.preventDefault();event.stopImmediatePropagation();
      if(live.speech)interrupt(live);else close();
    }
  },true);
  window.addEventListener('pagehide',()=>close());
})();
