// The composer owns delivery. Audio and Reader requests live only inside a voice session.
(()=>{
  'use strict';
  const el=id=>document.getElementById('voice'+id);
  const start=el('Start'),dock=el('Dock'),play=el('Play'),stop=el('Stop'),wave=el('Wave');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const setup=el('Setup');
  let live=null;
  const auto=el('Auto');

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
      ['JA / EN transcription · '+info.profile,info.repo+' · '+size+' GB · '+info.license],
      ['Hugging Face revision',info.revision],
      ...(info.speech||[]).map(m=>[m.name+' · '+m.purpose,
        (m.size/1e9).toFixed(3)+' GB · '+m.license+'\n'+m.repo+'\n'+m.revision+'\n'+m.path]),
      ...(info.runtime?[['Japanese speech · irodori-cpu 0.2.0',info.runtime]]:[]),
      ['Python packages',info.packages.join(' · ')],
      ['Model cache',info.model],
      ['Private environment',info.venv],
      ['Data','Audio and transcription stay on this device. Text stays in the draft until sent. Auto-send and Converse send text to the selected provider. Converse speaks original Japanese replies even in Demo. English is text only.'],
      ['Remove','Close voice, then delete the model, speech and environment folders shown above.']
    ];
    for(const [label,value] of sections){
      const row=document.createElement('div'),title=document.createElement('strong');
      title.textContent=label;
      row.append(title,document.createTextNode('\n'+OrreryDemo.mask(value)));
      facts.append(row);
    }
    infoButton.hidden=false;
  }

  function showSetup(note){
    setMenu(false);
    if(live)el('Note').after(infoButton);
    el('Proceed').textContent=live?'Install & Start':'Restart on CPU';
    el('Note').textContent=note;
    el('Session').hidden=true;
    dock.hidden=setup.hidden=false;
    el('Cancel').focus();
  }

  function dismiss(){
    if(setup.hidden)return;
    el('State').append(infoButton);
    setup.hidden=true;
    el('Session').hidden=false;
    dock.hidden=!live;
  }

  el('Cancel').onclick=()=>{if(live?.talk)mode(live);else close();start.focus();};
  el('Proceed').onclick=()=>{
    if(setup.hidden)return;
    dismiss();
    start.focus();
    if(!live)return begin(true);
    display('Preparing voice setup');
    live.ws.send(live.talk?'tts:install':'install');
  };

  function selected(converse=false){
    const names=promptRecipients.names;
    if(converse&&names.length<=1){
      const parties=promptRecipients.selectedParties?.()||[];
      const tab=promptRecipients.hasRemote()
        ?parties.length===1&&parties[0].isLocal===false&&remoteTabForParty(parties[0])
        :!names.length&&activeRemoteTab();
      if(tab&&tab.machine&&tab.name&&tab.key&&!tab.machineOffline&&tab.agent?.running===true){
        return {remote:tab,session:tab.key,incarnation:peerAgentId(tab.agent.agent_id)};
      }
    }
    if(names.length>1||promptRecipients.hasRemote()||activeRemoteTab())return null;
    const target=captureComposerTarget();
    if(!target?.incarnation||names.length&&names[0]!==target.session)return null;
    const agent=currentAgentNamed(target.session);
    if(!agent?.running||!(agent.harness||agent.program||agent.cmd))return null;
    return target;
  }

  function recipient(target){
    if(target.remote){
      const tab=target.remote;
      return JSON.stringify([tab.key,tab.machine,tab.name,tab.agent.mail_instance_id,target.incarnation,tab.agent?.provider,tab.agent?.program]);
    }
    const agent=currentAgentNamed(target.session);
    const provider=agent?.provider;
    return typeof provider==='string'&&provider.trim()
      ?JSON.stringify([target.session,target.incarnation,agent.harness||agent.program,provider]):null;
  }

  function display(state,text=''){
    el('Status').textContent=state;
    el('Caption').textContent=OrreryDemo.mask(text);
    stop.hidden=state!=='Speaking';
    play.hidden=!!live?.talk||!stop.hidden||!live?.ready;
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
    const speech=session.speech;
    session.speech=null;
    if(session.talk)speech.source?.stop();else speechSynthesis.cancel();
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
    paintMode(null);
    interrupt(session);
    cancelDelivery(session);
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
    if(!session.target)return true;
    const current=selected(session.talk);
    if(!current||(!session.target.remote&&!sameSteerTarget(session.target,current))||
       session.recipient!==recipient(current)||session.revision!==promptRecipientRevision){
      if(session.talk){fallback(session,'Recipient changed · Dictation');return false;}
      close('Voice closed · Recipient changed');
      return false;
    }
    return true;
  }

  function paintMode(session){
    const talk=!!session?.talk;
    dock.toggleAttribute('data-converse',talk);
    el('Dict').setAttribute('aria-pressed',String(!talk));
    el('Talk').setAttribute('aria-pressed',String(talk));
    auto.hidden=talk;
    auto.setAttribute('aria-pressed','false');
    play.setAttribute('aria-pressed','false');
    if(session)session.color=getComputedStyle(dock).color;
  }

  function mode(session,target=null){
    dismiss();
    cancelDelivery(session);
    if(session.speech)interrupt(session);else boundary(session,'barge_in');
    if(session.talk)session.ws.send('tts:off');
    Object.assign(session,{target,talk:!!target,epoch:session.generation,preparing:!!target,playback:false,
      recipient:target&&recipient(target),revision:promptRecipientRevision});
    paintMode(session);
    display(target?'Idle':'Listening');
    if(target)session.ws.send('tts:on');
  }

  function fallback(session,note='Check Reader · Dictation'){
    mode(session);
    display('Listening',note);
  }

  el('Dict').onclick=event=>{
    event.stopPropagation();
    if(live?.talk)mode(live);
  };
  el('Talk').onclick=event=>{
    event.stopPropagation();
    if(!live?.ready||live.talk)return;
    const target=selected(true);
    if(!target){mode(live);showToast('Select one active agent',true);return;}
    if(target.remote){
      target.identity=voicePeerIdentity(target.remote);
      if(!target.identity){mode(live);showToast('Peer unavailable · Dictation',true);return;}
    }
    mode(live,target);
  };

  function speechEvent(session,event){
    if(!session.talk||event.epoch!==undefined&&event.epoch!==session.epoch)return;
    switch(event.tts){
      case 'install':showSetup('Install Japanese voice · ~1.65 GB');break;
      case 'ready':session.preparing=false;display('Listening');break;
      case 'failed':fallback(session,'Local speech unavailable · Dictation');break;
      case 'audio':
        if(event.generation===session.generation&&session.speech)session.speech.caption=event.caption;
        break;
      case 'unavailable':
      case 'end':
        if(event.generation!==session.generation||!session.speech)return;
        session.speech=null;
        boundary(session,'playback_end');
        display('Listening',event.tts==='unavailable'?'English voice unavailable · Read in Reader':'');
    }
  }

  async function playSentence(session,data){
    const speech=session.speech;
    if(!session.talk||!speech||data.byteLength<5||new DataView(data).getUint32(0)!==session.generation)return;
    try{
      const buffer=await session.context.decodeAudioData(data.slice(4));
      if(session.speech!==speech||!valid(session))return;
      const source=speech.source=session.context.createBufferSource();
      source.buffer=buffer;
      source.connect(session.context.destination);
      source.onended=()=>{
        if(session.speech!==speech||!valid(session))return;
        speech.source=null;
        session.ws.send('tts:next');
      };
      display('Speaking',speech.caption);
      source.start();
    }catch{
      if(session.speech===speech&&live===session)fallback(session,'Playback unavailable · Dictation');
    }
  }

  function readAloud(session,text){
    if(!valid(session))return;
    session.ws.send('reply');
    if(session.talk){
      session.speech={};
      boundary(session,'playback');
      const excerpt=text.slice(0,1800).replace(/[\uD800-\uDBFF]$/u,'');
      session.ws.send('tts:say:'+excerpt);
      return;
    }
    if(!session.playback){display('Listening');return;}
    const voice=window.speechSynthesis?.getVoices().find(v=>v.localService&&
      v.lang.toLowerCase().startsWith(/[\u3040-\u30ff\u3400-\u9fff]/u.test(text)?'ja':'en'));
    if(!voice){display('Listening');return;}
    const utterance=new SpeechSynthesisUtterance(text.slice(0,1800));
    utterance.voice=voice;
    utterance.lang=voice.lang;
    session.speech=utterance;
    boundary(session,'playback');
    utterance.onend=utterance.onerror=event=>{
      if(live!==session||session.speech!==utterance)return;
      session.speech=null;
      boundary(session,'playback_end');
      display(event.type==='error'?'Playback unavailable · Listening':'Listening');
    };
    display('Speaking',text);
    try{speechSynthesis.speak(utterance);}catch{interrupt(session);}
  }

  function cancelDelivery(session){
    const delivery=session.pending;
    session.pending=null;
    delivery?.abort();
  }

  async function historyPage(session,signal,after){
    const tab=session.target.remote;
    if(tab){
      // Peer Reader returns a tail, not an incremental cursor. Require overlap.
      const url='/telemetry/peer-relay/'+encodeURIComponent(tab.machine)+
        '/view/conversation?'+new URLSearchParams({name:tab.name});
      const response=await fetch(url,{cache:'no-store',signal});
      const page=await response.json();
      const events=page.events;
      if(!response.ok||!page.ok||page.reset||!Array.isArray(events)||
         page.agent!==tab.name||page.omitted||events.some(e=>!e||e.omitted||e.kind==='omitted'))throw Error('Peer Reader unavailable');
      const ids=events.map(event=>event.id);
      if(ids.some(id=>typeof id!=='string'||!id)||new Set(ids).size!==ids.length)
        throw Error('Ambiguous history');
      const cursor=after?ids.indexOf(after):-1;
      if(after&&cursor<0)throw Error('Lost history');
      return {after:ids.at(-1)||null,events:events.slice(cursor+1)};
    }
    const page=await session.reader.read(session.target.session,{after,wait:12,signal});
    if(!page.after||page.reset)throw Error('Reader unavailable');
    return page;
  }

  async function deliver(session,text){
    if(!valid(session))return;
    if(!session.target){
      const draft=promptInput.value;
      const space=/[a-z0-9]$/i.test(draft)&&/^[a-z0-9]/i.test(text);
      promptInput.value=draft+(space?' ':'')+text;
      promptInput.dispatchEvent(new Event('input',{bubbles:true}));
      display('Listening');
      return;
    }
    if(session.pending){
      if(session.talk)display('Thinking','Still waiting · Repeat after reply');
      else display('Still waiting · Repeat after reply');
      return;
    }
    const target=session.target,name=target.session;
    const vocabulary=target.remote?remoteVocabulary(target.remote):composerVocabulary(name);
    if(promptBusy||pendingAgentAction(name)||readerApproval?.question(target)||
       !vocabulary.program||/^[!/$>]|[\x00-\x1f]/u.test(text)||inspectPrompt(text,vocabulary)){
      if(session.talk)fallback(session,'Use text for this turn');
      else display('Use text for this turn');
      return;
    }
    const delivery=session.pending=new AbortController();
    const active=()=>session.pending===delivery&&valid(session);
    display('Sending',text);
    try{
      if(!target.remote&&!session.reader){
        await loadCockpitAsset('script','src','conversation_source.js');
        if(!active())return;
        session.reader=new OrreryConversationSource.Source();
      }
      // Take a cursor before submission. Never read an old or intervening turn aloud.
      let {after}=await historyPage(session,delivery.signal);
      if(!active())return;
      if(promptBusy)throw Error('Busy');
      if(session.talk)text+=' [Voice '+crypto.randomUUID().slice(0,8)+' · Reply briefly in spoken language.]';
      if(target.remote){
        const tab=target.remote;
        const guard=readerReply?.guard([tab.key]);
        if(guard&&!guard(tab.replyTarget))throw Error('Reference changed');
        const identity=target.identity;
        if(!identity)throw Error('Peer changed');
        const relay=await acquireRemoteTerminalSession(tab,false,delivery.signal,{identity});
        if(!active())return;
        const result=await relayRemotePrompt(tab,{draft:text,vocabulary,session:relay,stillValid:active,identity});
        if(!result.ok)throw Error('Relay refused');
        result.receipt?.publish(1,result.queueAction);
      }else{
        const record={name,target,vocabulary,draft:text,singlePane:true};
        const results=await sendPreparedPrompt([record],text,value=>value,
          current=>active()&&sameSteerTarget(current,target),[],false,null,null,
          {voice:true,manageDraft:false,quiet:true});
        if(results[0]?.status!=='accepted')throw Error('Delivery failed');
      }
      if(!active())return;
      display(session.talk?'Thinking':'Waiting');
      let matched=false,delay=300;
      while(active()){
        const page=await historyPage(session,delivery.signal,after);
        if(!active())return;
        after=page.after;
        let answer='';
        for(const event of page.events){
          if(event.kind==='mail')throw Error('Turn changed');
          if(event.kind!=='text'||event.queued_notice)continue;
          if(event.role==='user'){
            if(matched||event.text.trim()!==text)throw Error('Turn changed');
            matched=true;
          }else if(matched&&event.role==='assistant'&&event.text.trim()){
            answer=event.text.trim();
          }
        }
        if(answer){readAloud(session,answer);return;}
        if(!page.has_newer){
          if(page.events.length)delay=300;
          await new Promise(resolve=>setTimeout(resolve,delay));
          if(target.remote)delay=Math.min(2400,delay*2);
        }
      }
    }catch{
      if(active()){
        if(session.talk)fallback(session);
        else display('Check Reader · Use text');
      }
    }finally{
      if(session.pending===delivery)session.pending=null;
    }
  }

  async function begin(cpu=false){
    const session=live={target:null,abort:new AbortController(),generation:0,levels:new Float32Array(113)};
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
      ws.binaryType='arraybuffer';
      ws.onopen=()=>{
        if(live!==session)return;
        ws.send(ticket);
        ws.send('language:'+language);
      };
      ws.onerror=()=>{if(live===session)close('Voice connection failed · Use text');};
      ws.onclose=()=>{if(live===session)close('Voice unavailable · Use text');};
      ws.onmessage=({data})=>{
        if(!valid(session))return;
        if(data instanceof ArrayBuffer){void playSentence(session,data);return;}
        const event=JSON.parse(data);
        if(event.tts){speechEvent(session,event);return;}
        if(event.error){close(event.error);return;}
        if(event.details){
          showDetails(event.details);
          el('Profile').textContent=event.details.profile;
        }
        if(event.progress||event.install){
          clearTimeout(session.deadline);
          session.deadline=setTimeout(timeout,event.install?300000:1800000);
          if(event.install)showSetup('Install '+el('Profile').textContent+' voice · ~'+event.install);
          else display(event.progress);
        }
        if(event.restart_cpu){
          close();
          showSetup('Accelerator failed. Restart on CPU and repeat your last turn.');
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
        if(session.preparing||data.generation!==session.generation)return;
        if(session.speech)return;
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
    live.playback=!live.playback;
    play.setAttribute('aria-pressed',String(live.playback));
    if(live.playback)window.speechSynthesis?.getVoices();
    else interrupt(live);
  };
  start.onclick=()=>{
    if(live||!setup.hidden){close();return;}
    return begin();
  };
  auto.onclick=event=>{
    event.stopPropagation();
    const session=live;
    if(!session?.ready)return;
    if(session.target){
      cancelDelivery(session);
      session.target=null;
      auto.setAttribute('aria-pressed','false');
      if(session.speech)interrupt(session);
      else{
        boundary(session,'barge_in');
        display('Listening');
      }
      return;
    }
    const target=selected();
    if(!target){showToast('Select one active local agent',true);return;}
    // Keep draft audio and late transcripts out of Auto-send.
    boundary(session,'barge_in');
    Object.assign(session,{target,recipient:recipient(target),revision:promptRecipientRevision});
    auto.setAttribute('aria-pressed','true');
  };
  el('Close').onclick=event=>{event.stopPropagation();close();};
  dock.onclick=event=>{if(live&&!event.target.closest('#voicePicker,#voiceDetails,#voiceInfo'))interrupt(live);};
  window.addEventListener('keydown',event=>{
    if((live||!setup.hidden)&&event.key==='Escape'){
      event.preventDefault();event.stopImmediatePropagation();
      if(!options.hidden)setMenu(false,true);else if(!setup.hidden)el('Cancel').click();else if(live?.speech)interrupt(live);else close();
    }
  },true);
  window.addEventListener('pagehide',()=>close());
})();
