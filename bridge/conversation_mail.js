/* Recorded Mail presentation only. No fetching, acknowledgement or active HTML. */
(function(root){
  'use strict';
  const MAX_BODY=65536;
  const CLOUD_TONES=new Set(['tone-local','tone-peer-a','tone-peer-b','tone-peer-c','tone-peer-d']);
  const REMOTE_TONES=['tone-peer-a','tone-peer-b','tone-peer-c'];
  const machineBadges=new WeakMap();
  const create=(tag,cls,text)=>{const el=document.createElement(tag);el.className=cls;if(typeof text==='string')el.textContent=text;return el;};
  function splitPeerName(value){
    if(typeof value!=='string')return {base:'',machine:''};
    const at=value.indexOf('@');
    if(at<=0||at===value.length-1)return {base:value,machine:''};
    const base=value.slice(0,at),machine=value.slice(at+1);
    if(/\s/.test(base)||!/\S/.test(machine))return {base:value,machine:''};
    return {base,machine:machine.trim()};
  }
  function normalizeCloudTone(raw,isLocal,remoteIndex){
    const token=String(raw||'').trim();
    if(token){
      const cls=token.startsWith('tone-')?token:'tone-'+token;
      if(CLOUD_TONES.has(cls))return cls;
    }
    return isLocal?'tone-local':(REMOTE_TONES[remoteIndex%REMOTE_TONES.length]||'tone-peer-a');
  }
  function parseHexColor(value){
    if(typeof value!=='string')return null;
    const trimmed=value.trim();
    const short=/^#([0-9a-fA-F]{3})$/.exec(trimmed);
    const full=short
      ?(short[1][0]+short[1][0]+short[1][1]+short[1][1]+short[1][2]+short[1][2])
      :(/^#([0-9a-fA-F]{6})$/.exec(trimmed)?.[1]||null);
    if(!full)return null;
    const hex='#'+full.toLowerCase();
    const rgb=parseInt(full.slice(0,2),16)+', '+parseInt(full.slice(2,4),16)+', '+parseInt(full.slice(4,6),16);
    return {hex,rgb};
  }
  function resolveMachine(machineName){
    const key=String(machineName||'').trim(),lower=key.toLowerCase();
    const fixture=root.OrreryPeerFixture;
    let snap=null;
    try{snap=fixture?.peekSnapshot?.()||fixture?.getSnapshot?.()||fixture?.visibleSnapshot?.()||fixture?.snapshot?.()||null;}catch(_){snap=null;}
    const machines=Array.isArray(snap?.machines)?snap.machines:[];
    let remoteIndex=0;
    for(const machine of machines){
      if(!machine||typeof machine!=='object')continue;
      const idx=machine.isLocal?0:remoteIndex++;
      const keys=[machine.slug,machine.name,machine.id,machine.mail_instance_id,machine.peer_id];
      if(keys.some(v=>typeof v==='string'&&v.toLowerCase()===lower)){
        const isLocal=Boolean(machine.isLocal);
        return {
          label:String(machine.name||machine.slug||key),
          slug:String(machine.peer_label||machine.slug||machine.name||key),
          glyph:String(machine.emoji||(String(machine.glyph_id||'').toLowerCase()==='emoji'?machine.glyph:'')||''),
          tone:normalizeCloudTone(machine.tone_token,isLocal,idx),
          color:parseHexColor(machine.color),
          isLocal,
        };
      }
    }
    return {label:key,slug:key,glyph:'',tone:'tone-peer-a',color:null,isLocal:false};
  }
  function paintMachineBadge(control,value){
    const {base,machine}=splitPeerName(value);
    const nameEl=control.querySelector('.conversation-mail-peer-name');
    if(nameEl&&nameEl.textContent!==(base||value))nameEl.textContent=base||value;
    const existing=control.querySelector('.conversation-mail-machine');
    if(!machine){
      existing?.remove();
      delete control.dataset.peerRemote;
      return;
    }
    const resolved=resolveMachine(machine);
    if(resolved.isLocal)delete control.dataset.peerRemote;
    else if(control.dataset.peerRemote!=='1')control.dataset.peerRemote='1';
    const badge=existing||create('span','conversation-mail-machine');
    const previous=machineBadges.get(badge);
    if(previous&&previous.label===resolved.label&&previous.tone===resolved.tone&&
      previous.color?.hex===resolved.color?.hex&&previous.glyph===resolved.glyph)return;
    machineBadges.set(badge,resolved);
    badge.className='conversation-mail-machine '+resolved.tone;
    badge.dataset.machine=resolved.label;
    badge.dataset.tone=resolved.tone;
    if(resolved.color&&badge.style){
      badge.style.setProperty('--cloud-rgb',resolved.color.rgb);
      badge.style.setProperty('--cloud-ink',resolved.color.hex);
      badge.style.setProperty('--peer-ring-color',resolved.color.hex);
      badge.dataset.machineColor=resolved.color.hex;
    }else if(badge.style){
      if(typeof badge.style.removeProperty==='function'){
        badge.style.removeProperty('--cloud-rgb');
        badge.style.removeProperty('--cloud-ink');
        badge.style.removeProperty('--peer-ring-color');
      }
      delete badge.dataset.machineColor;
    }
    badge.title='Machine: '+resolved.label;
    badge.textContent='';
    if(resolved.glyph){
      const glyph=create('span','conversation-mail-machine-glyph');
      glyph.setAttribute('aria-hidden','true');
      glyph.textContent=resolved.glyph;
      badge.appendChild(glyph);
    }
    const label=create('span','conversation-mail-machine-name',resolved.label);
    badge.appendChild(label);
    if(!existing)control.appendChild(badge);
  }
  function layoutThreads(cards){
    const open=[];
    for(const details of cards){
      const line=details.querySelector('.conversation-mail-thread');
      if(!line.hidden)line.hidden=true;
      details.classList.toggle('is-threaded',false);
      const avatar=details.open&&details.querySelector('.conversation-mail-sender .conversation-avatar');
      if(avatar)open.push({details,line,avatar});
    }
    const insets=[];
    for(const {details,line,avatar} of open){
      const card=details.getBoundingClientRect(),face=avatar.getBoundingClientRect();
      if(face.width)insets.push({details,line,x:face.left+face.width/2-card.left,y:face.bottom-card.top+3});
    }
    for(const {details,line,x,y} of insets){
      details.style.setProperty('--mail-thread-inset',(x+16)+'px');
      line.style.left=(x-.5)+'px';line.style.top=y+'px';
      details.classList.add('is-threaded');line.hidden=false;
    }
  }
  function recipientNames(message){
    return (Array.isArray(message&&message.recipients)?message.recipients:[])
      .map(recipient=>typeof recipient==='string'?recipient:(recipient&&recipient.name))
      .filter(Boolean);
  }
  function matchesCard(item,message,readerName){
    if(!message||message.id!==item.message_id||message.sender!==item.sender)return false;
    // The signal carries at most 80 subject characters; the Mail subject may
    // be longer, so the recorded prefix must match the canonical start.
    const subject=typeof message.subject==='string'?message.subject:'';
    if(!item.subject||!subject.startsWith(item.subject))return false;
    return item.direction==='received'&&!!readerName&&recipientNames(message).includes(readerName);
  }
  function loadBody(details,text,notice,item,readerName){
    if(!item.message_id||item.coverage==='complete'||details.dataset.mailBody)return;
    details.dataset.mailBody='1';
    fetch('/telemetry/mail/message?id='+encodeURIComponent(item.message_id),{credentials:'same-origin'})
      .then(response=>response.ok?response.json():null)
      .then(payload=>{
        const message=payload&&payload.ok?payload.message:null;
        if(!message||!matchesCard(item,message,readerName)){
          if(message)details.title='Mail body does not match this notification';
          return;
        }
        const full=typeof message.body_md==='string'?message.body_md:'';
        if(!full)return;
        const value=full.slice(0,MAX_BODY);
        text.textContent='';
        if(root.OrreryConversationMarkdown)root.OrreryConversationMarkdown.renderDocument(value,text,{codeControls:true});else text.textContent=value;
        if(message.body_truncated===true||full.length>MAX_BODY){
          notice.hidden=false;
          notice.textContent='Body shortened · read the rest in Mail.';
        }else{
          notice.hidden=true;
        }
        details.classList.add('mail-body-loaded');
      })
      .catch(()=>{});
  }
  function layout(container,force=false){
    const panel=container.matches('.conversation-panel')?container:container.closest('.conversation-panel');
    if(!panel||!panel.getClientRects().length)return;
    const narrow=panel.getBoundingClientRect().width<300;
    const routes=[...container.querySelectorAll('.conversation-mail-route')].map(route=>[route,route.getBoundingClientRect().width]);
    const compactRoutes=[];
    for(const [route,width] of routes){
      const group=route.querySelector('.conversation-mail-recipients'),peers=[...group.querySelectorAll('.conversation-mail-peer')];
      const compact=narrow&&peers.length>1;
      if(!force&&route._mailWidth===width&&route.classList.contains('is-compact')===compact)continue;
      route._mailWidth=width;route.classList.toggle('is-compact',compact);group.classList.remove('is-wrap');
      const more=group.querySelector('.conversation-mail-more');
      for(const peer of peers){
        peer.hidden=false;peer.querySelector('.conversation-mail-peer-name').hidden=compact;
        const machine=peer.querySelector('.conversation-mail-machine');
        if(machine)machine.hidden=compact;
      }
      more.hidden=true;more.textContent='';more.style.marginLeft='';
      if(!compact)continue;
      const known=peers.filter(peer=>peer.querySelector('.conversation-avatar'));
      const count=peers.length-(known.length?1:0);
      compactRoutes.push({route,group,more,peers,known,count,width});
    }
    for(const entry of compactRoutes){
      const {route,width}=entry;
      const sender=route.querySelector('.conversation-mail-sender'),arrow=route.querySelector('.conversation-mail-arrow');
      const gap=parseFloat(getComputedStyle(route).columnGap)||0;
      entry.remaining=width-sender.getBoundingClientRect().width-gap;
      entry.prefix=arrow.getBoundingClientRect().width+6;
    }
    for(const {more,count} of compactRoutes){more.hidden=false;more.textContent='+'+count;}
    for(const entry of compactRoutes){
      const {more,count}=entry;
      entry.widths=new Map([[String(count).length,more.getBoundingClientRect().width]]);
    }
    for(const {group,more,peers,known,width,remaining,prefix,widths} of compactRoutes){
      const counterWidth=count=>{
        if(!count)return 0;
        const digits=String(count).length;
        if(!widths.has(digits)){more.hidden=false;more.textContent='+'+count;widths.set(digits,more.getBoundingClientRect().width);}
        return widths.get(digits);
      };
      const minimum=prefix+(known.length?21+(peers.length>1?6+counterWidth(peers.length-1):0):3+counterWidth(peers.length));
      const wrap=remaining<minimum;group.classList.toggle('is-wrap',wrap);
      const available=wrap?width:remaining;
      let shown=known.length;
      while(shown>0){
        const hidden=peers.length-shown,needed=prefix+21+(shown-1)*14+(hidden?6+counterWidth(hidden):0);
        if(needed<=available)break;
        shown--;
      }
      const visible=new Set(known.slice(0,shown));
      for(const peer of peers)peer.hidden=!visible.has(peer);
      const hidden=peers.length-shown;
      more.textContent=hidden?'+'+hidden:'';more.hidden=!hidden;more.style.marginLeft=shown&&hidden?'6px':'';
      more.title=peers.filter(peer=>!visible.has(peer)).map(peer=>peer.dataset.peerName).join(', ');
    }
    layoutThreads(container.querySelectorAll('.conversation-mail'));
  }
  function refreshPeers(container,renderPeerAvatar,configureAgentButton){
    let changed=false;
    for(const peer of container.querySelectorAll('.conversation-mail-peer')){
      const name=peer.dataset.peerName;
      paintMachineBadge(peer,name);
      configureAgentButton?.(peer,name);
      if(!renderPeerAvatar)continue;
      const previous=peer.querySelector('.conversation-avatar'),avatar=renderPeerAvatar(name,previous);
      if(avatar&&peer.dataset.peerRemote==='1'&&root.OC&&typeof root.OC.remotePortraitUrl==='function'){
        const {base,machine}=splitPeerName(name);
        const resolved=machine?resolveMachine(machine):null;
        const relayUrl=resolved&&!resolved.isLocal?root.OC.remotePortraitUrl(resolved.slug||machine,base):'';
        const fallbackUrl=base
          ?(typeof root.OC.localPortraitUrl==='function'
              ?root.OC.localPortraitUrl(base,{v:4,hi:true})
              :('/telemetry/portrait?v=4&name='+encodeURIComponent(base)+'&hi=1'))
          :'';
        const img=avatar.querySelector?.('.face img');
        if(img&&(relayUrl||fallbackUrl)){
          if(typeof root.OC.applyPortraitSource==='function'){
            root.OC.applyPortraitSource(img,relayUrl,fallbackUrl);
          }else{
            const effectivePrimary=relayUrl||fallbackUrl;
            const effectiveFallback=(relayUrl&&fallbackUrl&&relayUrl!==fallbackUrl)?fallbackUrl:'';
            const prevPrimary=img.getAttribute?.('data-portrait-primary')||img.dataset?.portraitPrimary||'';
            if(prevPrimary!==effectivePrimary&&img.getAttribute?.('src')!==effectivePrimary){
              if(img.style)img.style.display='';
              if('hidden' in img)img.hidden=false;
              img.removeAttribute?.('hidden');
              img.setAttribute?.('data-portrait-primary',effectivePrimary);
              if(effectiveFallback)img.setAttribute?.('data-portrait-fallback',effectiveFallback);
              else img.removeAttribute?.('data-portrait-fallback');
              img.setAttribute?.('data-portrait-fallback-used','0');
              img.onerror=()=>{
                const fb=img.getAttribute?.('data-portrait-fallback')||img.dataset?.portraitFallback||'';
                const used=(img.getAttribute?.('data-portrait-fallback-used')||img.dataset?.portraitFallbackUsed)==='1';
                if(fb&&!used){
                  img.setAttribute?.('data-portrait-fallback-used','1');
                  if(img.style)img.style.display='';
                  if('hidden' in img)img.hidden=false;
                  img.removeAttribute?.('hidden');
                  img.setAttribute?.('src',fb);
                  img.src=fb;
                  return;
                }
                if(img.style)img.style.display='none';
                if('hidden' in img)img.hidden=true;
                img.setAttribute?.('hidden','');
                img.removeAttribute?.('src');
              };
              img.setAttribute('src',effectivePrimary);
              img.src=effectivePrimary;
              if(img.complete&&img.naturalWidth===0)img.onerror();
            }
          }
        }
      }
      if(avatar===previous)continue;
      changed=true;previous?.remove();if(avatar)peer.prepend(avatar);
    }
    layout(container,changed);
  }
  function render(event,article,{name='',renderPeerAvatar=null,configureAgentButton=null}={}){
    article.classList.add('conversation-mail-event');
    for(const item of event.mail.slice(0,8)){
      if(!item||!['received','sent'].includes(item.direction)||typeof item.subject!=='string')continue;
      const details=create('details','conversation-mail');details.dataset.direction=item.direction;
      const sent=item.direction==='sent',direction=sent?'Sent':'Received';
      const summary=create('summary','conversation-mail-summary'),head=create('span','conversation-mail-head');
      const label=create('span','conversation-mail-label','Mail · '+direction);label.title='ORRERY Mail · '+direction;
      summary.appendChild(label);
      const importance=['low','normal','high','urgent'].includes(item.importance)?item.importance:'normal';
      const badge=create('span','conversation-mail-importance');badge.dataset.importance=importance;badge.title=importance+' importance';badge.setAttribute('aria-hidden','true');
      const date=new Date(event.ts),time=create('time','conversation-time');
      if(Number.isFinite(date.getTime())){time.dateTime=event.ts;time.textContent=date.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});time.title=date.toLocaleString();}
      const recipients=Array.isArray(item.recipients)?item.recipients.filter(x=>typeof x==='string'&&x).slice(0,24):[];
      const sender=typeof item.sender==='string'&&item.sender?item.sender:'recorded sender unavailable';
      const from=sent?(name||'recorded sender unavailable'):sender,to=sent?(recipients[0]||'recorded recipient unavailable'):(name||'recorded recipient unavailable');
      const fullTo=sent?(recipients.join(', ')||to):to,route=create('span','conversation-mail-route');
      route.title=from+' → '+fullTo;
      const peer=(value,self)=>{
        const control=create(configureAgentButton?'button':'span','conversation-mail-peer'+(self?' is-self':' is-counterpart'));
        control.dataset.peerName=value;control.title=value;
        control.appendChild(create('span','conversation-mail-peer-name',splitPeerName(value).base||value));
        paintMachineBadge(control,value);
        return control;
      };
      const arrow=create('span','conversation-mail-arrow','→');arrow.setAttribute('aria-hidden','true');
      const chevron=create('span','conversation-mail-chevron','▸');chevron.setAttribute('aria-hidden','true');
      const senderPeer=peer(from,sent);senderPeer.classList.add('conversation-mail-sender');
      const group=create('span','conversation-mail-recipients');group.appendChild(arrow);group.setAttribute('aria-label',fullTo);group.title=fullTo;
      for(const recipient of sent&&recipients.length?recipients:[to])group.appendChild(peer(recipient,!sent));
      const more=create('span','conversation-mail-more');more.hidden=true;group.appendChild(more);
      route.append(senderPeer,group);
      head.append(chevron,route,time);summary.appendChild(head);
      const subject=create('span','conversation-mail-subject-row');subject.append(badge,create('span','conversation-mail-subject',item.subject.slice(0,512)));
      summary.appendChild(subject);
      summary.setAttribute('aria-label',direction+' from '+from+' to '+fullTo+' · '+importance+' importance · '+item.subject.slice(0,512)+(time.textContent?' · '+time.textContent:''));
      details.appendChild(summary);
      const body=create('div','conversation-mail-content');
      const notice=item.coverage==='complete'?'Recorded notification · full message':
        item.coverage==='preview'?'Preview only · read the rest in Mail.':
        item.coverage==='request'?'Recorded send request · delivery is not confirmed here.':
        'No body in this notification · read it in Mail.';
      const noticeLine=create('p','conversation-mail-notice',notice+(item.truncated?' Recorded text shortened.':''));
      body.appendChild(noticeLine);
      const text=create('div','conversation-mail-text conversation-markdown'),value=typeof item.body==='string'?item.body.slice(0,65536):'';
      if(root.OrreryConversationMarkdown)root.OrreryConversationMarkdown.renderDocument(value,text,{codeControls:true});else text.textContent=value;
      body.appendChild(text);
      const line=create('span','conversation-mail-thread');line.hidden=true;line.setAttribute('aria-hidden','true');
      details.append(body,line);details.addEventListener('toggle',()=>{
        layoutThreads([details]);
        if(details.open)loadBody(details,text,noticeLine,item,name);
      });article.appendChild(details);
    }
    refreshPeers(article,renderPeerAvatar,configureAgentButton);return article;
  }
  root.OrreryConversationMail=Object.freeze({render,refreshPeers,layout});
})(window);
