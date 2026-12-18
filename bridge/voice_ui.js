// The composer owns delivery. Audio and Reader requests live only inside a voice session.
(()=>{
  'use strict';
  const el=id=>document.getElementById('voice'+id);
  const start=el('Start'),dock=el('Dock'),play=el('Play'),stop=el('Stop'),wave=el('Wave');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const consent=el('Consent');
  let live=null,pending=null,approved=null;

  const picker=el('Picker'),languageButton=el('Language'),options=el('Options'),infoButton=el('Info');
  const locale=navigator.language||'';
  let language=/^ja/i.test(locale)?'ja':/^en/i.test(locale)?'en':'auto';

  function setMenu(visible,focus=false){
    options.hidden=!visible;
    languageButton.setAttribute('aria-expanded',String(visible));
    if(visible)options.querySelector('[aria-pressed=true]').focus({preventScroll:true});
    else if(focus)languageButton.focus({preventScroll:true});
  }

  function selectLanguage(value){
    language=value;
    const code=value==='auto'?'Auto':value.toUpperCase();
    el('Code').textContent=code;
    languageButton.title='Transcription language: '+code;
    languageButton.setAttribute('aria-label',languageButton.title);
    for(const button of options.children)button.setAttribute('aria-pressed',String(button.dataset.language===value));
    if(live?.ws?.readyState===WebSocket.OPEN)live.ws.send('language:'+value);
  }
  selectLanguage(language);
  languageButton.onclick=()=>setMenu(options.hidden);
  options.onclick=event=>{
    const button=event.target.closest('#voiceOptions button[data-language]');
    if(button){selectLanguage(button.dataset.language);setMenu(false,true);}
  };
  window.addEventListener('pointerdown',event=>{
    if(!options.hidden&&!picker.contains(event.target))setMenu(false);
  },true);
  picker.onfocusout=event=>{if(event.relatedTarget&&!picker.contains(event.relatedTarget))setMenu(false);};
  infoButton.onclick=()=>{
    const details=el('Details');
    details.hidden=!details.hidden;
    infoButton.setAttribute('aria-expanded',String(!details.hidden));
  };

  function showDetails(info){
    const facts=el('Facts');
    facts.replaceChildren();
    const size=(info.size/1e9).toFixed(3);
    const sections=[
      ['JA / EN transcription',info.repo+' · '+size+' GB · '+info.license],
      ['Hugging Face revision',info.revision],
      ['Python packages',info.packages.join(' · ')],
      ['Model cache',info.model],
      ['Private environment',info.venv],
      ['Data','Audio and transcription stay on this device. Final text goes to the selected agent’s provider.'],
      ['Remove','Close voice, then delete the model and environment folders shown above.']
    ];
    for(const [label,value] of sections){
      const row=document.createElement('div'),title=document.createElement('strong');
      title.textContent=label;
      row.append(title,document.createTextNode('\n'+OrreryDemo.mask(value)));
      facts.append(row);
    }
    infoButton.hidden=false;
  }

  function ask(note,allow,install=false){
    setMenu(false);
    pending={allow,install};
    if(install)el('Note').after(infoButton);
    el('Allow').textContent=install?'Install & Start':'Allow';
    el('Note').textContent=note;
    el('Session').hidden=install||!live;
    dock.hidden=consent.hidden=false;
    el('Cancel').focus();
  }

  function dismiss(){
    if(pending?.install)el('State').append(infoButton);
    pending=null;
    consent.hidden=true;
    el('Session').hidden=false;
    dock.hidden=!live;
  }

  function cancel(){
    if(pending?.install){close();start.focus();return;}
    dismiss();
    (live?play:start).focus();
  }

  el('Cancel').onclick=cancel;
  el('Allow').onclick=()=>{
    const allow=pending?.allow;
    dismiss();
    (live?play:start).focus();
    allow?.();
  };

  function selected(){
    const names=promptRecipients.names;
    if(names.length>1||promptRecipients.hasRemote()||activeRemoteTab())return null;
    const target=captureComposerTarget();
    if(!target?.incarnation||names.length&&names[0]!==target.session)return null;
    const agent=currentAgentNamed(target.session);
    if(!agent?.running||!(agent.harness||agent.program||agent.cmd))return null;
    return target;
  }

  function recipient(target){
    const agent=currentAgentNamed(target.session);
    const provider=agent?.provider;
    return typeof provider==='string'&&provider.trim()
      ?JSON.stringify([target.session,target.incarnation,agent.harness||agent.program,provider]):null;
  }

  function display(state,text=''){
    el('Status').textContent=state;
    el('Caption').textContent=OrreryDemo.mask(text);
    stop.hidden=state!=='Speaking';
    play.hidden=!stop.hidden||!live?.ready;
    dock.toggleAttribute('data-speaking',!stop.hidden);
  }

  let curves;
  function meter(session,level){
    if(document.hidden)return;
    const quiet=reduced.matches||level<0.018;
    if(quiet&&session.quiet)return;
    session.quiet=quiet;
    const levels=session.levels,ctx=wave.getContext('2d'),mid=wave.height/2;
    ctx.clearRect(0,0,wave.width,wave.height);
    ctx.strokeStyle=session.color;
    ctx.lineWidth=2.6;
    if(quiet){
      levels.fill(0);
      ctx.globalAlpha=0.38;
      ctx.beginPath();ctx.moveTo(0,mid);ctx.lineTo(wave.width,mid);ctx.stroke();
      return;
    }
    const db=20*Math.log10(level);
    const x=Math.max(0,Math.min(1,(db+54)/48));
    levels.copyWithin(0,1);
    levels[levels.length-1]=x*x*(3-2*x);
    curves??=Array.from({length:3},(_,j)=>Float32Array.from(levels,
      (_,i)=>Math.sin(i*(.36+j*.09))*(.82-j*.1)));
    for(let j=0;j<3;j++){
      ctx.globalAlpha=[1,.54,.28][j];
      ctx.beginPath();
      for(let i=0;i<levels.length;i++){
        const offset=levels[i]*curves[j][i]*mid;
        ctx.lineTo(i*wave.width/(levels.length-1),mid+offset);
      }
      ctx.stroke();
    }
  }

  function boundary(session,event){
    const generation=++session.generation;
    session.node.port.postMessage({generation,paused:event==='playback'});
    if(session.ws.readyState===WebSocket.OPEN)session.ws.send(event);
  }

  function interrupt(session){
    if(!session.speech)return;
    session.speech=null;
    speechSynthesis.cancel();
    boundary(session,'barge_in');
    display('Listening');
  }

  function close(reason){
    dismiss();
    const session=live;
    if(!session)return;
    live=null;
    setMenu(false);
    infoButton.hidden=true;
    infoButton.setAttribute('aria-expanded','false');
    el('Details').hidden=true;
    clearTimeout(session.deadline);
    play.setAttribute('aria-pressed','false');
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
    if(!sameSteerTarget(session.target,selected())||session.recipient!==recipient(session.target)||session.revision!==promptRecipientRevision){
      close('Voice closed · Recipient changed');
      return false;
    }
    return true;
  }

  function readAloud(session,text){
    if(!valid(session))return;
    session.ws.send('reply');
    if(!session.playback){display('Listening',text);return;}
    const voice=window.speechSynthesis?.getVoices().find(v=>v.localService&&
      v.lang.toLowerCase().startsWith(/[\u3040-\u30ff\u3400-\u9fff]/u.test(text)?'ja':'en'));
    if(!voice){display('No local voice · Listening',text);return;}
    const utterance=new SpeechSynthesisUtterance(text.slice(0,1800));
    utterance.voice=voice;
    utterance.lang=voice.lang;
    session.speech=utterance;
    boundary(session,'playback');
    utterance.onend=utterance.onerror=event=>{
      if(live!==session||session.speech!==utterance)return;
      session.speech=null;
      boundary(session,'playback_end');
      display(event.type==='error'?'Playback unavailable · Listening':'Listening',text);
    };
    display('Speaking',text);
    try{speechSynthesis.speak(utterance);}catch{interrupt(session);}
  }

  async function historyPage(session,after){
    const page=await session.reader.read(session.target.session,{after,wait:12,signal:session.abort.signal});
    if(!page.after||page.reset)throw Error('Reader unavailable');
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

  async function begin(target,cpu=false){
    const session=live={target,recipient:recipient(target),revision:promptRecipientRevision,abort:new AbortController(),generation:0,levels:new Float32Array(113)};
    start.setAttribute('aria-pressed','true');
    start.title='Close voice';
    start.setAttribute('aria-label',start.title);
    wave.getContext('2d').clearRect(0,0,wave.width,wave.height);
    dock.hidden=false;
    el('Profile').textContent='';
    display('Starting');
    let stage='startup';
    try{
      const context=session.context=new (window.AudioContext||window.webkitAudioContext)();
      await context.resume();
      await OrreryDemo.ready;
      if(!valid(session))return;
      session.color=getComputedStyle(dock).color;
      await loadCockpitAsset('script','src','conversation_source.js');
      if(!valid(session))return;
      session.reader=new OrreryConversationSource.Source();
      stage='worklet';
      await context.audioWorklet.addModule('/voice_worklet.js');
      if(!valid(session))return;
      stage='microphone';
      const stream=await navigator.mediaDevices.getUserMedia({audio:{
        echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      if(!valid(session)){stream.getTracks().forEach(t=>t.stop());return;}
      session.stream=stream;
      const timeout=()=>{if(live===session)close('Voice startup timed out · Retry or install models first');};
      session.deadline=setTimeout(timeout,15000);
      stream.getAudioTracks()[0].onended=()=>{if(live===session)close('Microphone disconnected');};
      stage='session';
      const response=await fetch('/voice/session',{method:'POST',headers:{'Content-Type':'application/json'},
        body:'{}',signal:session.abort.signal});
      if(!response.ok)throw Error();
      const {ticket}=await response.json();
      if(typeof ticket!=='string'||!ticket)throw Error();
      if(!valid(session))return;
      stage='worklet';
      const node=session.node=new AudioWorkletNode(context,'voice-capture');
      stage='connection';
      const ws=session.ws=new WebSocket('ws://'+location.host+'/voice/ws'+(cpu?'?profile=CPU-Light':''));
      ws.onopen=()=>{
        if(live!==session)return;
        ws.send(ticket);
        ws.send('language:'+language);
      };
      ws.onerror=()=>{if(live===session)close('Voice connection failed · Use text');};
      ws.onclose=()=>{if(live===session)close('Voice unavailable · Use text');};
      ws.onmessage=({data})=>{
        if(!valid(session))return;
        const event=JSON.parse(data);
        if(event.error){close(event.error);return;}
        if(event.details){
          showDetails(event.details);
          el('Profile').textContent=event.details.profile;
        }
        if(event.progress||event.install){
          clearTimeout(session.deadline);
          session.deadline=setTimeout(timeout,event.install?300000:1800000);
          if(event.install){
            ask('Install '+el('Profile').textContent+' voice · ~'+event.install,()=>{
              if(!valid(session))return;
              display('Preparing voice setup');
              ws.send('install');
            },true);
          }else display(event.progress);
        }
        if(event.restart_cpu){
          close();
          ask('Accelerator failed. Restart on CPU and repeat your last turn?',()=>{
            if(!sameSteerTarget(target,selected())||session.recipient!==recipient(target)){
              showToast('Recipient changed · Start again',true);return;
            }
            requestStart(target,true);
          });
          el('Allow').textContent='Restart on CPU';
          return;
        }
        if(event.loading){
          clearTimeout(session.deadline);
          session.deadline=setTimeout(timeout,300000);
          el('Profile').textContent=event.loading;display('Loading models');}
        if(event.ready){
          try{
            if(!session.source){
              session.source=context.createMediaStreamSource(stream);
              session.source.connect(node);
              node.connect(context.destination);
            }
          }catch{
            close('Microphone connection failed · Use text');
            return;
          }
          clearTimeout(session.deadline);
          session.ready=true;
          display('Listening');
        }
        if(event.generation===session.generation){
          if(event.too_long)display('Listening','Too long. Please repeat in shorter phrases.');
          else if(event.text)void deliver(session,event.text);
        }
      };
      node.port.onmessage=({data})=>{
        if(!session.ready||ws.readyState!==WebSocket.OPEN||!valid(session))return;
        if(session.speech||data.generation!==session.generation)return;
        if(ws.bufferedAmount>64000){close('Audio connection stalled');return;}
        ws.send(data.pcm);
        meter(session,data.level);
      };
    }catch(error){
      if(live!==session)return;
      if(stage==='microphone'){
        if(error?.name==='NotAllowedError')return close('Microphone access denied');
        if(error?.name==='NotFoundError')return close('No microphone found');
        return close('Microphone unavailable');
      }
      if(stage==='worklet')return close('AudioWorklet failed to start');
      if(stage==='session')return close('Voice session request failed');
      if(stage==='connection')return close('Voice connection failed · Use text');
      close('Voice startup failed · Use text');
    }
  }

  play.onclick=event=>{
    event.stopPropagation();
    if(!live?.ready)return;
    if(pending){cancel();return;}
    if(live.playback){
      live.playback=false;
      play.setAttribute('aria-pressed','false');
      return;
    }
    ask('Use local Web Speech? Others can hear original replies even in Demo mode.',()=>{
      if(!live||!valid(live))return;
      live.playback=true;
      play.setAttribute('aria-pressed','true');
      window.speechSynthesis?.getVoices();
    });
  };
  start.onclick=()=>{
    if(live||pending){close();return;}
    const target=selected();
    if(!target){showToast('Select one active local agent',true);return;}
    return requestStart(target,false);
  };
  function requestStart(target,cpu){
    const key=recipient(target);
    if(key&&key===approved)return begin(target,cpu);
    approved=null;
    ask("Auto-send transcripts to this agent's provider?",()=>{
      if(!sameSteerTarget(target,selected())||key!==recipient(target)){
        showToast('Recipient changed · Start again',true);return;
      }
      approved=key;
      void begin(target,cpu);
    });
  }
  el('Close').onclick=event=>{event.stopPropagation();close();};
  dock.onclick=event=>{if(live&&!event.target.closest('#voicePicker,#voiceDetails,#voiceInfo'))interrupt(live);};
  window.addEventListener('keydown',event=>{
    if((live||pending)&&event.key==='Escape'){
      event.preventDefault();event.stopImmediatePropagation();
      if(!options.hidden)setMenu(false,true);else if(pending)cancel();else if(live.speech)interrupt(live);else close();
    }
  },true);
  window.addEventListener('pagehide',()=>{approved=null;close();});
})();
