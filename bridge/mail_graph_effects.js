/* Shared Mail effects for the cockpit mini graph and the Phone access graph. */
(function(root){
'use strict';
const MINI_COMET_TRAVEL_MS=1700;
const MINI_RIPPLE_MS=550;
const MINI_ARRIVAL_SUBJECT_MS=2000;
const MAX_COMETS=6;
let cometId=0;
const heldMiniFrames=new Set();
let miniPauseStarted=null,miniPausedMs=0;
function holdMiniFrame(frame,now){
  if(!document.documentElement.classList.contains('page-typing'))return false;
  if(miniPauseStarted===null)miniPauseStarted=now;
  heldMiniFrames.add(frame);
  return true;
}
root.document?.addEventListener('oc:composer-idle',()=>{
  if(miniPauseStarted===null)return;
  // The paused interval does not count toward each effect's travel time.
  miniPausedMs+=performance.now()-miniPauseStarted;
  miniPauseStarted=null;
  for(const frame of heldMiniFrames)requestAnimationFrame(frame);
  heldMiniFrames.clear();
});
function svgEl(tag,attributes={}){
  const element=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attributes))element.setAttribute(key,value);
  return element;
}
function paintCaption(caption,arrival){
  const text=document.createElement('span');
  text.className='orrery-arrival-subject';
  text.textContent=arrival.subject;
  caption.replaceChildren(text);
  if(arrival.count>1){
    const count=document.createElement('span');
    count.className='orrery-arrival-count';
    count.textContent='+'+(arrival.count-1);
    caption.appendChild(count);
  }
  const delay=`${arrival.started-performance.now()}ms`;
  for(const part of caption.children){
    part.style.animationDelay=delay;
    if(arrival.duration!==MINI_ARRIVAL_SUBJECT_MS&&arrival.duration)part.style.animationDuration=arrival.duration+'ms';
  }
}
function createArrivals(paint){
  const arrivals=new Map();
  function clear(){
    for(const [recipient,arrival] of arrivals){
      clearTimeout(arrival.timeout);
      paint(recipient,null);
    }
    arrivals.clear();
  }
  function show(recipient,subject,count=1,duration=MINI_ARRIVAL_SUBJECT_MS){
    const previous=arrivals.get(recipient);
    clearTimeout(previous?.timeout);
    const arrival={
      subject:String(subject||'').trim()||'(No subject)',
      count:(previous?.count||0)+count,
      duration,started:performance.now(),
    };
    arrivals.set(recipient,arrival);
    paint(recipient,arrival);
    arrival.timeout=setTimeout(()=>{
      arrivals.delete(recipient);
      paint(recipient,null);
    },duration);
  }
  return {get:recipient=>arrivals.get(recipient),show,clear};
}
function playRipple({target,node:findNode,scale,visible,reduced,onEnd}){
  const ring=svgEl('circle',{class:'orrery-comet-ripple','aria-hidden':'true',opacity:0});
  target.appendChild(ring);
  let started=null;
  function animateRipple(now){
    if(holdMiniFrame(animateRipple,now))return;
    now-=miniPausedMs;
    const node=findNode();
    if(started===null)started=now;
    const elapsed=now-started;
    if(!ring.isConnected||!node||node.removing||elapsed>=MINI_RIPPLE_MS||
       !visible()||reduced()){
      ring.remove();
      onEnd?.();
      return;
    }
    const progress=elapsed/MINI_RIPPLE_MS;
    ring.setAttribute('cx',node.x);
    ring.setAttribute('cy',node.y);
    ring.setAttribute('r',(13+13*progress)*scale());
    ring.style.opacity=String(.85*(1-progress));
    requestAnimationFrame(animateRipple);
  }
  requestAnimationFrame(animateRipple);
  return ring;
}
function animateComet({target,node,fromName,toName,message,scale=()=>1,pauseWithMini=true,path,visible,reduced,onArrival}){
  const important=/^(high|urgent)$/i.test(message.importance||'');
  const flight=svgEl('g',{
    class:'orrery-comet-flight'+(important?' important':''),
  });
  const tail=svgEl('ellipse',{class:'orrery-comet-tail',cx:-7,cy:0,rx:9,ry:1.45});
  const halo=svgEl('circle',{class:'orrery-comet-halo',cx:0,cy:0,r:4.8});
  const head=svgEl('circle',{class:'orrery-comet',cx:0,cy:0,r:important?2.9:2.1});
  const id='mini-comet-tail-'+(++cometId);
  const gradient=svgEl('linearGradient',{id});
  gradient.append(
    svgEl('stop',{offset:0,'stop-color':'var(--amber)','stop-opacity':0}),
    svgEl('stop',{offset:1,'stop-color':'var(--amber)'}),
  );
  const defs=svgEl('defs');
  defs.appendChild(gradient);
  tail.style.fill=`url(#${id})`;
  flight.append(defs,tail,halo,head);
  target.appendChild(flight);
  return new Promise(resolve=>{
    let started=null;
    function finish(){flight.remove();resolve();}
    function animateFlight(now){
      if(pauseWithMini){
        if(holdMiniFrame(animateFlight,now))return;
        now-=miniPausedMs;
      }
      const from=node(fromName),to=node(toName);
      if(!flight.isConnected||!visible()||reduced()||
         !from||from.removing||!to||to.removing){finish();return;}
      if(started===null)started=now;
      const progress=Math.min(1,(now-started)/MINI_COMET_TRAVEL_MS);
      const eased=progress<.5
        ?4*progress*progress*progress
        :1-Math.pow(-2*progress+2,3)/2;
      const curve=path(from,to);
      const point=curve.point(eased);
      const envelope=cometEnvelope(progress);
      const ahead=curve.point(Math.min(1,eased+.01)),behind=curve.point(Math.max(0,eased-.01));
      const angle=Math.atan2(ahead.y-behind.y,ahead.x-behind.x)*180/Math.PI;
      flight.setAttribute('transform',`translate(${point.x} ${point.y}) scale(${envelope.scale*scale()})`);
      flight.style.opacity=String(envelope.opacity);
      tail.setAttribute('transform',`rotate(${angle})`);
      tail.style.opacity=String(envelope.tailOpacity);
      if(progress<1)requestAnimationFrame(animateFlight);
      else{
        onArrival?.();
        finish();
      }
    }
    requestAnimationFrame(animateFlight);
  });
}
function cometEnvelope(t){
  t=Math.max(0,Math.min(1,t));
  const smooth=x=>x*x*(3-2*x);
  const opacity=smooth(Math.min(1,t/.15))*(1-smooth(Math.max(0,(t-.82)/.18)));
  return {opacity,scale:t<=.5?1+.6*smooth(t/.5):1.6-.8*smooth((t-.5)/.5),
    tailOpacity:opacity*(.2+.8*Math.sin(Math.PI*t))};
}

/* ── Multi-machine peer graph geometry, physics, and cloud layout ──
   Pure deterministic helpers shared by Desktop Mini Graph, narrow Phone
   viewports, and Node unit tests. Never performs network I/O. */
const PEER_CLOUD_STYLES=Object.freeze([
  'soft-hull',
]);
const PEER_PHONE_MODES=Object.freeze(['network','hierarchy']);
const PEER_PATTERN_DASH=Object.freeze({
  solid:'',
  dashed:'7 4',
  dotted:'2 3.5',
  double:'9 3 2 3',
});

const PEER_LOCAL_MACHINE_ID='local-machine';
const PEER_TONE_HEX=Object.freeze({
  local:'#f2b65a',
  'peer-a':'#68b6d6',
  'peer-b':'#ae92e0',
  'peer-c':'#da86a8',
  'peer-d':'#e87f9a',
});
function parsePeerHexColor(value){
  if(typeof value!=='string')return null;
  const trimmed=value.trim();
  const short=trimmed.match(/^#([0-9a-f]{3})$/i);
  if(short){
    const s=short[1];
    const hex=`#${s[0]}${s[0]}${s[1]}${s[1]}${s[2]}${s[2]}`.toLowerCase();
    return {
      hex,
      r:parseInt(hex.slice(1,3),16),
      g:parseInt(hex.slice(3,5),16),
      b:parseInt(hex.slice(5,7),16),
    };
  }
  const full=trimmed.match(/^#([0-9a-f]{6})$/i);
  if(!full)return null;
  const hex=`#${full[1].toLowerCase()}`;
  return {
    hex,
    r:parseInt(hex.slice(1,3),16),
    g:parseInt(hex.slice(3,5),16),
    b:parseInt(hex.slice(5,7),16),
  };
}
function validatePeerHexColor(value){
  const parsed=parsePeerHexColor(value);
  return parsed?parsed.hex:'';
}
function resolvePeerMachineGlyph(machine){
  const emoji=machine&&typeof machine.emoji==='string'?machine.emoji.trim():'';
  const rawGlyphId=String((machine&&machine.glyph_id)||'').trim().toLowerCase();
  const rawGlyph=machine&&typeof machine.glyph==='string'?machine.glyph.trim():'';
  if(emoji){
    return {glyph:emoji,glyphId:'emoji',emoji,isEmoji:true};
  }
  if(rawGlyphId==='emoji'&&rawGlyph){
    return {glyph:rawGlyph,glyphId:'emoji',emoji:rawGlyph,isEmoji:true};
  }
  const glyphId=rawGlyphId||(machine&&machine.isLocal?'diamond':'triangle');
  // A default shape is machine styling, not user data: do not paint it.
  // Only the user-chosen emoji returned above is rendered.
  return {glyph:'',glyphId,emoji:'',isEmoji:false};
}
function resolvePeerMachineColor(machine){
  const toneToken=String((machine&&machine.tone_token)||(machine&&machine.isLocal?'local':'peer-a'));
  const explicit=parsePeerHexColor(machine&&machine.color);
  const fallbackHex=PEER_TONE_HEX[toneToken]||'';
  const effective=explicit||parsePeerHexColor(fallbackHex);
  return {
    toneToken,
    color:explicit?explicit.hex:'',
    effectiveColor:effective?effective.hex:'',
    rgb:effective?{r:effective.r,g:effective.g,b:effective.b}:null,
  };
}
function localPeerPartyKey(name){
  const clean=String(name||'');
  return clean?`v1:${PEER_LOCAL_MACHINE_ID}:local-${encodeURIComponent(clean)}`:'';
}
function peerPairKey(a,b){
  const left=String(a||''),right=String(b||'');
  return left.localeCompare(right)<=0?`${left}\u001f${right}`:`${right}\u001f${left}`;
}
function peerPartyKeyOf(item,fixture){
  if(fixture&&typeof fixture.partyKey==='function'){
    const key=fixture.partyKey(item);
    if(key)return key;
  }
  if(!item||typeof item!=='object')return '';
  if(typeof item.party_key==='string'&&item.party_key)return item.party_key;
  const party=item.party&&typeof item.party==='object'?item.party:item;
  const inst=party.mail_instance_id||party.instance_id||item.machine_id||'';
  const aid=party.agent_id!=null?party.agent_id:'';
  return inst&&aid!==''?`v1:${inst}:${aid}`:'';
}
function peerCountsInGraph(message,fixture){
  if(!message||typeof message!=='object')return false;
  if(message.shareable!==true)return false;
  if(fixture&&typeof fixture.countsInGraph==='function'){
    return Boolean(fixture.countsInGraph(message));
  }
  return message.delivery_state==='delivered';
}
function peerHasNameCollision(name,agents,fixture){
  if(fixture&&typeof fixture.hasNameCollision==='function'){
    return Boolean(fixture.hasNameCollision(name,agents));
  }
  const seen=new Set();
  for(const agent of agents||[]){
    if(!agent||agent.name!==name||agent.shareable===false)continue;
    seen.add(agent.machine_id||agent.mail_instance_id||'local');
    if(seen.size>=2)return true;
  }
  return false;
}
function validPeerCloudStyle(){
  return 'soft-hull';
}
function validPeerPhoneMode(mode){
  return PEER_PHONE_MODES.includes(mode)?mode:'network';
}
function estimateTextWidth(text,fontSize){
  const str=String(text||'');
  let width=0;
  for(const ch of str){
    if(ch===' '||ch==='.'||ch==='i'||ch==='l'||ch==='I')width+=fontSize*0.36;
    else if(ch>='A'&&ch<='Z')width+=fontSize*0.66;
    else if(ch.codePointAt(0)>0x2000)width+=fontSize*0.86;
    else width+=fontSize*0.56;
  }
  return Math.ceil(width);
}

/* Compose a peer graph snapshot that keeps real live local agents and their
   real intra-machine edges in a "This machine" cloud whenever live local
   agents exist. Falls back to the synthetic local machine ("Studio") untouched
   when no live local agents are present. Never mutates inputs. */
function composePeerGraphSnapshot(snapshot,localContext,fixture){
  if(!snapshot)return null;
  const activeFixture=fixture||(root&&root.OrreryPeerFixture)||null;
  const isLiveSnapshot=snapshot.synthetic===false;
  const rawLive=localContext&&Array.isArray(localContext.agents)?localContext.agents:[];
  const rawMachines=Array.isArray(snapshot.machines)?snapshot.machines:[];
  const rawAgents=Array.isArray(snapshot.agents)?snapshot.agents:[];
  const sourceLocalMachine=isLiveSnapshot
    ?(rawMachines.find(m=>m&&m.isLocal)||null)
    :null;
  const localMachineId=sourceLocalMachine
    ?String(sourceLocalMachine.id||sourceLocalMachine.mail_instance_id||PEER_LOCAL_MACHINE_ID)
    :PEER_LOCAL_MACHINE_ID;
  const localMailInstanceId=sourceLocalMachine
    ?String(sourceLocalMachine.mail_instance_id||sourceLocalMachine.id||localMachineId)
    :PEER_LOCAL_MACHINE_ID;
  const localMachineName=sourceLocalMachine&&(sourceLocalMachine.name||sourceLocalMachine.slug)
    ?String(sourceLocalMachine.name||sourceLocalMachine.slug)
    :'This machine';
  const localMachineSlug=sourceLocalMachine&&sourceLocalMachine.slug
    ?String(sourceLocalMachine.slug)
    :(localMachineName==='This machine'?'this-machine':localMachineName.toLowerCase());
  const localByName=new Map();
  const localEntries=[];
  const localGlyph=resolvePeerMachineGlyph(sourceLocalMachine||{isLocal:true});
  const localColor=validatePeerHexColor(sourceLocalMachine&&sourceLocalMachine.color);
  const localMachine={
    id:localMachineId,
    mail_instance_id:localMailInstanceId,
    peer_id:sourceLocalMachine&&sourceLocalMachine.peer_id!=null?sourceLocalMachine.peer_id:null,
    name:localMachineName,
    slug:localMachineSlug,
    glyph:localGlyph.glyph,
    glyph_id:localGlyph.glyphId,
    emoji:localGlyph.emoji,
    color:localColor,
    pattern_id:String((sourceLocalMachine&&sourceLocalMachine.pattern_id)||'solid'),
    tone_token:String((sourceLocalMachine&&sourceLocalMachine.tone_token)||'local'),
    isLocal:true,
    shareable:true,
    synthetic:false,
    connection:sourceLocalMachine&&sourceLocalMachine.connection
      ?{...sourceLocalMachine.connection}
      :{
        state:'local',
        label:localMachineName,
        directory_stale:false,
      },
  };
  const sourceLocalByName=new Map();
  const machineIds=new Map();
  if(isLiveSnapshot){
    for(const machine of rawMachines){
      if(machine?.id&&machine.mail_instance_id)machineIds.set(machine.mail_instance_id,machine.id);
    }
    for(const machine of rawMachines)if(machine?.id)machineIds.set(machine.id,machine.id);
    for(const agent of rawAgents){
      if(agent&&agent.isLocal&&agent.name&&!sourceLocalByName.has(agent.name)){
        sourceLocalByName.set(agent.name,agent);
      }
    }
  }
  for(const raw of rawLive){
    if(!raw||!raw.name)continue;
    const name=String(raw.name);
    if(localByName.has(name))continue;
    const matchedLocal=isLiveSnapshot?sourceLocalByName.get(name):null;
    const aid=matchedLocal&&matchedLocal.agent_id!=null
      ?String(matchedLocal.agent_id)
      :(isLiveSnapshot&&raw.mail_agent_id!=null?String(raw.mail_agent_id):`local-${encodeURIComponent(name)}`);
    const party=matchedLocal&&matchedLocal.party
      ?{...matchedLocal.party}
      :{v:1,mail_instance_id:localMailInstanceId,agent_id:aid};
    const key=(matchedLocal&&peerPartyKeyOf(matchedLocal,activeFixture))
      ||(isLiveSnapshot?`v1:${localMailInstanceId}:${aid}`:localPeerPartyKey(name));
    const role=String((raw.annot&&raw.annot.role)||raw.role||'').trim();
    // Live local lineage takes precedence over an older peer snapshot.
    // Only fill missing cross-machine links, leaving local resolution alone.
    const address=String(raw.parent_agent||'').trim();
    const useSnapshot=!address||(address.includes('@')&&address===matchedLocal?.parent_agent);
    const parent=raw.parent_party||(useSnapshot?matchedLocal?.parent_party:null);
    const parentId=machineIds.get(parent?.machine_id);
    const entry={
      ...raw,
      ...(parentId&&parentId!==localMachine.id&&raw.parent_state!=='top'
        ?{parent_party:{...parent,machine_id:parentId}}:{}),
      party,
      party_key:key,
      mail_instance_id:localMailInstanceId,
      agent_id:aid,
      name,
      qualified_name:`${name}@${localMachine.slug}`,
      machine_id:localMachine.id,
      machine_name:localMachine.name,
      machine_slug:localMachine.slug,
      machine_glyph:localMachine.glyph,
      machine_glyph_id:localMachine.glyph_id,
      machine_emoji:localMachine.emoji,
      machine_color:localMachine.color,
      machine_pattern_id:localMachine.pattern_id,
      isLocal:true,
      shareable:true,
      presence_observed:raw.presence_observed!==false,
      role,
      annot:raw.annot?{...raw.annot}:(role?{role}:{}),
      synthetic:false,
    };
    localByName.set(name,entry);
    localEntries.push(entry);
  }
  if(!localEntries.length)return snapshot;

  const syntheticLocalMachineIds=new Set();
  const remoteMachines=[];
  const remoteMachineIds=new Set();
  for(const machine of rawMachines){
    if(!machine)continue;
    const machineId=machine.id||machine.mail_instance_id;
    if(!machineId)continue;
    if(machine.isLocal){
      syntheticLocalMachineIds.add(machineId);
      if(machine.mail_instance_id)syntheticLocalMachineIds.add(machine.mail_instance_id);
      continue;
    }
    if(isLiveSnapshot&&machine.synthetic===true)continue;
    if(machine.shareable===false||remoteMachineIds.has(machineId))continue;
    remoteMachineIds.add(machineId);
    remoteMachines.push(machine.id?machine:{...machine,id:machineId});
  }

  const syntheticLocalByKey=new Map();
  const remoteEntries=[];
  for(const agent of rawAgents){
    if(!agent||agent.shareable===false)continue;
    if(isLiveSnapshot&&agent.synthetic===true)continue;
    const key=peerPartyKeyOf(agent,activeFixture);
    const agentMachineId=agent.machine_id||agent.mail_instance_id||(agent.party&&agent.party.mail_instance_id)||'';
    if(agent.isLocal||syntheticLocalMachineIds.has(agentMachineId)){
      if(key)syntheticLocalByKey.set(key,agent);
      continue;
    }
    if(!remoteMachineIds.has(agentMachineId))continue;
    if(isLiveSnapshot){
      const remoteRole=String((agent.annot&&agent.annot.role)||agent.role||'').trim();
      const remoteAnnot=agent.annot&&typeof agent.annot==='object'
        ?{...agent.annot,...(remoteRole&&!agent.annot.role?{role:remoteRole}:{})}
        :(remoteRole?{role:remoteRole}:{});
      remoteEntries.push({
        ...agent,
        machine_id:agentMachineId,
        role:remoteRole,
        annot:remoteAnnot,
        synthetic:false,
      });
    }else{
      remoteEntries.push(agent);
    }
  }

  const focusName=String((localContext&&localContext.focusName)||'');
  const rankAnchor=entry=>[
    entry.running===true?0:1,
    entry.running===true&&entry.act_state==='work'?0:1,
    focusName&&entry.name===focusName?0:1,
    entry.name,
  ];
  const defaultAnchor=localEntries.slice().sort((a,b)=>{
    const ra=rankAnchor(a),rb=rankAnchor(b);
    return (ra[0]-rb[0])||(ra[1]-rb[1])||(ra[2]-rb[2])||ra[3].localeCompare(rb[3]);
  })[0];

  function isSyntheticLocalParty(partyObj,key){
    if(key&&syntheticLocalByKey.has(key))return true;
    if(!partyObj||typeof partyObj!=='object')return false;
    const mid=partyObj.machine_id||partyObj.mail_instance_id||(partyObj.party&&partyObj.party.mail_instance_id)||'';
    if(mid&&syntheticLocalMachineIds.has(mid))return true;
    return partyObj.isLocal===true;
  }
  function mapSyntheticLocal(partyObj,key){
    const syn=syntheticLocalByKey.get(key)||partyObj;
    const synName=syn&&syn.name?String(syn.name):'';
    if(synName&&localByName.has(synName))return localByName.get(synName);
    return isLiveSnapshot?null:defaultAnchor;
  }

  const rawMessages=Array.isArray(snapshot.messages)?snapshot.messages:[];
  const remappedMessages=[];
  for(const msg of rawMessages){
    if(!peerCountsInGraph(msg,activeFixture))continue;
    if(isLiveSnapshot&&msg.synthetic===true)continue;
    const origSenderKey=peerPartyKeyOf(msg.sender_party||msg,activeFixture);
    const senderIsSynLocal=isSyntheticLocalParty(msg.sender_party||msg,origSenderKey);
    const mappedSender=senderIsSynLocal?mapSyntheticLocal(msg.sender_party||msg,origSenderKey):null;
    if(senderIsSynLocal&&!mappedSender)continue;
    const nextSenderParty=mappedSender?{
      party:mappedSender.party,
      party_key:mappedSender.party_key,
      name:mappedSender.name,
      qualified_name:mappedSender.qualified_name,
      machine_id:mappedSender.machine_id,
      machine_name:mappedSender.machine_name,
      machine_slug:mappedSender.machine_slug,
      machine_glyph:mappedSender.machine_glyph,
      machine_glyph_id:mappedSender.machine_glyph_id,
      machine_emoji:mappedSender.machine_emoji,
      isLocal:true,
    }:msg.sender_party;
    const nextRecipients=[];
    for(const rec of (Array.isArray(msg.recipients)?msg.recipients:[])){
      const origRecKey=peerPartyKeyOf(rec&&rec.party?rec.party:rec,activeFixture);
      const recIsSynLocal=isSyntheticLocalParty(rec,origRecKey);
      if(senderIsSynLocal&&recIsSynLocal)continue;
      const mappedRec=recIsSynLocal?mapSyntheticLocal(rec,origRecKey):null;
      if(recIsSynLocal&&!mappedRec)continue;
      const recRemapped=Boolean(mappedRec&&(!isLiveSnapshot||mappedRec.party_key!==origRecKey));
      nextRecipients.push(mappedRec?{
        ...rec,
        name:mappedRec.name,
        party:mappedRec.party,
        party_key:mappedRec.party_key,
        qualified_name:mappedRec.qualified_name,
        machine_id:mappedRec.machine_id,
        machine_name:mappedRec.machine_name,
        machine_slug:mappedRec.machine_slug,
        machine_glyph:mappedRec.machine_glyph,
        machine_glyph_id:mappedRec.machine_glyph_id,
        machine_emoji:mappedRec.machine_emoji,
        isLocal:true,
        _origPartyKey:origRecKey,
        _origParty:rec,
        _remapped:recRemapped,
      }:{
        ...rec,
        _origPartyKey:origRecKey,
        _origParty:rec,
      });
    }
    if(!nextRecipients.length)continue;
    const senderRemapped=Boolean(mappedSender&&(!isLiveSnapshot||mappedSender.party_key!==origSenderKey));
    remappedMessages.push({
      ...msg,
      sender:mappedSender?mappedSender.name:msg.sender,
      sender_party:nextSenderParty,
      recipients:nextRecipients,
      _origSenderKey:origSenderKey,
      _origSenderParty:msg.sender_party||null,
      _remapped:Boolean(senderRemapped||nextRecipients.some(r=>r._remapped)),
    });
  }

  const localEdges=[];
  for(const spawn of (Array.isArray(localContext&&localContext.spawnEdges)?localContext.spawnEdges:[])){
    if(!spawn||!spawn.parent||!spawn.child||spawn.parent===spawn.child)continue;
    const parentEntry=localByName.get(String(spawn.parent));
    const childEntry=localByName.get(String(spawn.child));
    if(!parentEntry||!childEntry)continue;
    localEdges.push({
      a:parentEntry.party_key,
      b:childEntry.party_key,
      isSpawn:true,
      parentKey:parentEntry.party_key,
      childKey:childEntry.party_key,
      parentName:parentEntry.name,
      childName:childEntry.name,
      count:0,
      latestTs:0,
      latestSubject:'',
      live:false,
    });
  }
  const localMailByPair=new Map();
  for(const mail of (Array.isArray(localContext&&localContext.mailEdges)?localContext.mailEdges:[])){
    if(!mail||!mail.a||!mail.b||mail.a===mail.b)continue;
    const entryA=localByName.get(String(mail.a));
    const entryB=localByName.get(String(mail.b));
    if(!entryA||!entryB||entryA.party_key===entryB.party_key)continue;
    const pk=peerPairKey(entryA.party_key,entryB.party_key);
    const count=Math.max(1,Number(mail.count)||1);
    const ts=Number(mail.latestTs)||0;
    const subject=String(mail.latestSubject||'').trim();
    const prev=localMailByPair.get(pk);
    if(prev){
      prev.count+=count;
      if(mail.live)prev.live=true;
      if(ts>=prev.latestTs&&subject){
        prev.latestTs=ts;
        prev.latestSubject=subject;
      }
    }else{
      localMailByPair.set(pk,{
        a:entryA.party_key,
        b:entryB.party_key,
        isLocalMail:true,
        count,
        latestTs:ts,
        latestSubject:subject,
        live:Boolean(mail.live),
      });
    }
  }
  for(const item of localMailByPair.values())localEdges.push(item);

  return {
    ...snapshot,
    machines:[localMachine,...remoteMachines],
    agents:[...localEntries,...remoteEntries],
    messages:remappedMessages,
    local_edges:localEdges,
    hasLiveLocal:true,
  };
}

function crossMachineParent(agent){
  const party=agent.parent_party;
  return agent.parent_state!=='top'&&party?.machine_id&&party.name&&party.machine_id!==agent.machine_id?party:null;
}

/* Filter a combined multi-machine snapshot to agents within `depth` undirected
   hops of `focusKey` (local edges, peer lineage and delivered shareable
   cross-machine Mail). Never mutates inputs. */
function filterPeerGraphByDepth(snapshot,focusKey,depth,fixture){
  if(!snapshot||!focusKey)return snapshot;
  const activeFixture=fixture||(root&&root.OrreryPeerFixture)||null;
  const rawAgents=Array.isArray(snapshot.agents)?snapshot.agents:[];
  const agentByKey=new Map();
  const byMachineName=new Map();
  const localKeyByName=new Map();
  for(const agent of rawAgents){
    if(!agent||agent.shareable===false)continue;
    const key=peerPartyKeyOf(agent,activeFixture);
    if(!key||agentByKey.has(key))continue;
    agentByKey.set(key,agent);
    const mid=agent.machine_id||agent.mail_instance_id||(agent.party&&agent.party.mail_instance_id)||'';
    if(mid&&agent.name){
      if(!byMachineName.has(mid))byMachineName.set(mid,new Map());
      if(!byMachineName.get(mid).has(agent.name))byMachineName.get(mid).set(agent.name,key);
    }
    if(agent.isLocal&&agent.name&&!localKeyByName.has(agent.name))localKeyByName.set(agent.name,key);
  }
  if(!agentByKey.has(focusKey))return snapshot;

  const adj=new Map([...agentByKey.keys()].map(k=>[k,new Set()]));
  const keyFor=v=>(v&&adj.has(v))?v:(v&&localKeyByName.get(String(v)))||'';
  const connect=(rawA,rawB)=>{
    const a=keyFor(rawA),b=keyFor(rawB);
    if(!a||!b||a===b)return;
    adj.get(a).add(b);adj.get(b).add(a);
  };
  for(const edge of (Array.isArray(snapshot.local_edges)?snapshot.local_edges:[])){
    if(edge)connect(edge.a,edge.b);
  }
  for(const edge of (Array.isArray(snapshot.localSpawnEdges)?snapshot.localSpawnEdges:[])){
    if(edge)connect(edge.a||edge.parentKey||edge.parent,edge.b||edge.childKey||edge.child);
  }
  for(const edge of (Array.isArray(snapshot.localMailEdges)?snapshot.localMailEdges:[])){
    if(edge)connect(edge.a,edge.b);
  }
  for(const [key,agent] of agentByKey){
    const party=crossMachineParent(agent);
    if(party){
      connect(byMachineName.get(party.machine_id)?.get(party.name),key);
      continue;
    }
    const parentName=typeof agent.parent_agent==='string'?agent.parent_agent.trim():'';
    if(!parentName||parentName===agent.name)continue;
    const mid=agent.machine_id||agent.mail_instance_id||(agent.party&&agent.party.mail_instance_id)||'';
    const parentKey=mid&&byMachineName.get(mid)?.get(parentName);
    if(parentKey)connect(parentKey,key);
  }
  const rawMessages=Array.isArray(snapshot.messages)?snapshot.messages:[];
  for(const msg of rawMessages){
    if(!msg||msg.shareable===false||msg.delivery_state!=='delivered')continue;
    const senderKey=peerPartyKeyOf(msg.sender_party||msg,activeFixture);
    if(!senderKey||!adj.has(senderKey))continue;
    for(const rec of (Array.isArray(msg.recipients)?msg.recipients:[])){
      const recKey=peerPartyKeyOf(rec&&rec.party?rec.party:rec,activeFixture);
      if(recKey)connect(senderKey,recKey);
    }
  }

  const maxHops=Math.max(1,Math.min(3,Number(depth)||2));
  const visited=new Set([focusKey]);
  let frontier=[focusKey];
  for(let hop=0;hop<maxHops&&frontier.length;hop++){
    const next=[];
    for(const key of frontier){
      for(const other of adj.get(key)||[]){
        if(visited.has(other))continue;
        visited.add(other);next.push(other);
      }
    }
    frontier=next;
  }

  const keptAgents=[];
  const keptMachineIds=new Set();
  for(const agent of rawAgents){
    const key=peerPartyKeyOf(agent,activeFixture);
    if(!key||!visited.has(key))continue;
    keptAgents.push(agent);
    const mid=agent.machine_id||agent.mail_instance_id||(agent.party&&agent.party.mail_instance_id)||'';
    if(mid)keptMachineIds.add(mid);
  }
  const keptMachines=(Array.isArray(snapshot.machines)?snapshot.machines:[]).filter(m=>{
    if(!m)return false;
    const mid=m.id||m.mail_instance_id||'';
    return Boolean(mid&&keptMachineIds.has(mid));
  });
  const keptMessages=[];
  for(const msg of rawMessages){
    if(!msg)continue;
    const senderKey=peerPartyKeyOf(msg.sender_party||msg,activeFixture);
    if(!senderKey||!visited.has(senderKey))continue;
    const recs=(Array.isArray(msg.recipients)?msg.recipients:[]).filter(rec=>{
      const rk=peerPartyKeyOf(rec&&rec.party?rec.party:rec,activeFixture);
      return Boolean(rk&&visited.has(rk));
    });
    if(recs.length)keptMessages.push(recs.length===msg.recipients.length?msg:{...msg,recipients:recs});
  }
  const filterEdges=list=>list.filter(e=>e&&visited.has(keyFor(e.a||e.parentKey||e.parent))&&visited.has(keyFor(e.b||e.childKey||e.child)));
  const out={...snapshot,machines:keptMachines,agents:keptAgents,messages:keptMessages};
  if(Array.isArray(snapshot.local_edges))out.local_edges=filterEdges(snapshot.local_edges);
  if(Array.isArray(snapshot.localSpawnEdges))out.localSpawnEdges=filterEdges(snapshot.localSpawnEdges);
  if(Array.isArray(snapshot.localMailEdges))out.localMailEdges=filterEdges(snapshot.localMailEdges);
  return out;
}

/* Build a strictly filtered multi-machine model:
   - Excludes every non-shareable machine, agent, and message.
   - Keys every node by typed party_key so same-name agents stay distinct.
   - Aggregates ONLY delivered shareable messages (`countsInGraph === true`),
     plus real intra-machine live edges when composed with live local agents. */
function buildPeerGraphModel(snapshot,fixture){
  const activeFixture=fixture||(root&&root.OrreryPeerFixture)||null;
  const rawMachines=Array.isArray(snapshot&&snapshot.machines)?snapshot.machines:[];
  const rawAgents=Array.isArray(snapshot&&snapshot.agents)?snapshot.agents:[];
  const rawMessages=Array.isArray(snapshot&&snapshot.messages)?snapshot.messages:[];

  const machines=[];
  const machineById=new Map();
  for(const machine of rawMachines){
    if(!machine||machine.shareable===false||!machine.id)continue;
    if(machineById.has(machine.id))continue;
    machineById.set(machine.id,machine);
    machines.push(machine);
  }
  machines.sort((a,b)=>{
    if(Boolean(a.isLocal)!==Boolean(b.isLocal))return a.isLocal?-1:1;
    return String(a.name||'').localeCompare(String(b.name||''))||
      String(a.id||'').localeCompare(String(b.id||''));
  });

  const agents=[];
  const agentByKey=new Map();
  const agentsByMachine=new Map(machines.map(m=>[m.id,[]]));
  for(const agent of rawAgents){
    if(!agent||agent.shareable===false)continue;
    const machine=machineById.get(agent.machine_id);
    if(!machine)continue;
    const key=peerPartyKeyOf(agent,activeFixture);
    if(!key||agentByKey.has(key))continue;
    const entry={...agent,party_key:key,machine};
    agentByKey.set(key,entry);
    agents.push(entry);
    agentsByMachine.get(machine.id).push(entry);
  }
  for(const list of agentsByMachine.values()){
    list.sort((a,b)=>String(a.name||'').localeCompare(String(b.name||''))||
      String(a.party_key||'').localeCompare(String(b.party_key||'')));
  }

  const collidingNames=new Set();
  for(const agent of agents){
    if(peerHasNameCollision(agent.name,agents,activeFixture))collidingNames.add(agent.name);
  }

  const edgeMap=new Map();
  let deliveredMessageCount=0;
  for(const msg of rawMessages){
    if(!peerCountsInGraph(msg,activeFixture))continue;
    const senderKey=peerPartyKeyOf(msg.sender_party||msg,activeFixture);
    if(!senderKey||!agentByKey.has(senderKey))continue;
    const recipients=Array.isArray(msg.recipients)?msg.recipients:[];
    const ts=Number(msg.delivered_at||msg.ts||msg.created_at)||0;
    const subject=String(msg.subject||'').trim()||'(No subject)';
    for(const recipient of recipients){
      const recipientKey=peerPartyKeyOf(recipient&&recipient.party?recipient.party:recipient,activeFixture);
      if(!recipientKey||recipientKey===senderKey||!agentByKey.has(recipientKey))continue;
      deliveredMessageCount+=1;
      const pk=peerPairKey(senderKey,recipientKey);
      const [a,b]=senderKey.localeCompare(recipientKey)<=0?[senderKey,recipientKey]:[recipientKey,senderKey];
      const existing=edgeMap.get(pk);
      const origAKey=msg._origSenderKey||senderKey;
      const origBKey=recipient._origPartyKey||recipientKey;
      const origPairKey=origAKey&&origBKey?peerPairKey(origAKey,origBKey):'';
      const origPair=msg._remapped&&origPairKey?{
        key:origPairKey,
        aKey:origAKey,
        bKey:origBKey,
        aParty:msg._origSenderParty||null,
        bParty:recipient._origParty||null,
      }:null;
      if(existing){
        existing.count+=1;
        existing.messageIds.push(msg.id);
        if(origPair&&!existing.origPairs.some(p=>p.key===origPair.key)){
          existing.origPairs.push(origPair);
        }
        if(ts>=existing.latestTs){
          existing.latestTs=ts;
          existing.latestSubject=subject;
        }
      }else{
        const agentA=agentByKey.get(a),agentB=agentByKey.get(b);
        edgeMap.set(pk,{
          key:pk,a,b,count:1,latestTs:ts,latestSubject:subject,
          crossMachine:agentA.machine_id!==agentB.machine_id,
          isLocalOnly:false,
          isSpawn:false,
          isLocalMail:false,
          live:false,
          remapped:Boolean(msg._remapped),
          origPairs:origPair?[origPair]:[],
          messageIds:[msg.id],
        });
      }
    }
  }
  const rawLocalEdges=Array.isArray(snapshot&&snapshot.local_edges)?snapshot.local_edges:[];
  for(const item of rawLocalEdges){
    if(!item||!item.a||!item.b||item.a===item.b)continue;
    const agentLeft=agentByKey.get(item.a),agentRight=agentByKey.get(item.b);
    if(!agentLeft||!agentRight||!agentLeft.isLocal||!agentRight.isLocal)continue;
    const pk=peerPairKey(item.a,item.b);
    const [a,b]=item.a.localeCompare(item.b)<=0?[item.a,item.b]:[item.b,item.a];
    const existing=edgeMap.get(pk);
    if(existing){
      if(item.isSpawn){
        existing.isSpawn=true;
        existing.parentKey=item.parentKey||item.a;
        existing.childKey=item.childKey||item.b;
        existing.parentName=item.parentName||agentLeft.name;
        existing.childName=item.childName||agentRight.name;
      }
      if(item.isLocalMail){
        if(existing.isLocalMail)existing.count+=Math.max(1,Number(item.count)||1);
        else existing.count=Math.max(existing.count,Number(item.count)||1);
        existing.isLocalMail=true;
        if(item.live)existing.live=true;
        if((Number(item.latestTs)||0)>=existing.latestTs&&item.latestSubject){
          existing.latestTs=Number(item.latestTs)||0;
          existing.latestSubject=item.latestSubject;
        }
      }
    }else{
      edgeMap.set(pk,{
        key:pk,a,b,
        count:Number(item.count)||0,
        latestTs:Number(item.latestTs)||0,
        latestSubject:String(item.latestSubject||''),
        crossMachine:false,
        isLocalOnly:true,
        isSpawn:Boolean(item.isSpawn),
        parentKey:item.isSpawn?(item.parentKey||item.a):null,
        childKey:item.isSpawn?(item.childKey||item.b):null,
        parentName:item.isSpawn?(item.parentName||agentLeft.name):null,
        childName:item.isSpawn?(item.childName||agentRight.name):null,
        isLocalMail:Boolean(item.isLocalMail),
        live:Boolean(item.live),
        remapped:false,
        origPairs:[],
        messageIds:[],
      });
    }
  }
  if(snapshot&&snapshot.synthetic===false){
    const namesByMachine=new Map();
    for(const machine of machines){
      const members=agentsByMachine.get(machine.id)||[];
      const byName=new Map();
      namesByMachine.set(machine.id,byName);
      for(const member of members){
        if(member.name&&!byName.has(member.name))byName.set(member.name,member);
      }
    }
    for(const machine of machines){
      for(const child of agentsByMachine.get(machine.id)){
        const party=crossMachineParent(child);
        if(machine.isLocal&&!party)continue;
        const parentName=party?party.name:String(child.parent_agent||'').trim();
        const parent=namesByMachine.get(party?.machine_id||machine.id)?.get(parentName);
        if(!parent||parent.party_key===child.party_key)continue;
        const pk=peerPairKey(parent.party_key,child.party_key);
        const [a,b]=parent.party_key.localeCompare(child.party_key)<=0
          ?[parent.party_key,child.party_key]
          :[child.party_key,parent.party_key];
        const existing=edgeMap.get(pk);
        if(existing){
          existing.isSpawn=true;
          existing.parentKey=parent.party_key;
          existing.childKey=child.party_key;
          existing.parentName=parent.name;
          existing.childName=child.name;
        }else{
          edgeMap.set(pk,{
            key:pk,a,b,
            count:0,
            latestTs:0,
            latestSubject:'',
            crossMachine:Boolean(party),
            isLocalOnly:false,
            isSpawn:true,
            parentKey:parent.party_key,
            childKey:child.party_key,
            parentName:parent.name,
            childName:child.name,
            isLocalMail:false,
            live:false,
            remapped:false,
            origPairs:[],
            messageIds:[],
          });
        }
      }
    }
  }
  const edges=[...edgeMap.values()].sort((x,y)=>x.key.localeCompare(y.key));

  const machineStats=new Map();
  for(const machine of machines){
    const members=agentsByMachine.get(machine.id)||[];
    let edgeCount=0,msgCount=0;
    for(const edge of edges){
      const aM=agentByKey.get(edge.a)?.machine_id;
      const bM=agentByKey.get(edge.b)?.machine_id;
      if(aM===machine.id||bM===machine.id){
        edgeCount+=1;
        msgCount+=edge.count;
      }
    }
    machineStats.set(machine.id,{
      visibleAgentCount:members.length,
      deliveredEdgeCount:edgeCount,
      deliveredMessageCount:msgCount,
    });
  }
  const activeMachines=machines.filter(m=>(agentsByMachine.get(m.id)||[]).length>0);
  return {
    machines:activeMachines,
    machineById,
    agents,
    agentByKey,
    agentsByMachine,
    edges,
    collidingNames,
    machineStats,
    deliveredMessageCount,
  };
}

/* ── 2D Computational Geometry Helpers ── */
function cross2d(o,a,b){
  return (a.x-o.x)*(b.y-o.y)-(a.y-o.y)*(b.x-o.x);
}
function convexHull(points){
  if(!points||points.length<=2)return (points||[]).slice();
  const sorted=points.slice().sort((a,b)=>a.x-b.x||a.y-b.y);
  const lower=[];
  for(const p of sorted){
    while(lower.length>=2&&cross2d(lower[lower.length-2],lower[lower.length-1],p)<=0)lower.pop();
    lower.push(p);
  }
  const upper=[];
  for(let i=sorted.length-1;i>=0;i--){
    const p=sorted[i];
    while(upper.length>=2&&cross2d(upper[upper.length-2],upper[upper.length-1],p)<=0)upper.pop();
    upper.push(p);
  }
  lower.pop();
  upper.pop();
  return lower.concat(upper);
}
function offsetConvexPolygon(poly,distance){
  const n=poly.length;
  if(n<3||!distance)return poly.map(p=>({x:p.x,y:p.y}));
  let cx=0,cy=0;
  for(const p of poly){cx+=p.x;cy+=p.y;}
  cx/=n;cy/=n;
  return poly.map((curr,i)=>{
    const prev=poly[(i+n-1)%n],next=poly[(i+1)%n];
    const e1x=curr.x-prev.x,e1y=curr.y-prev.y,l1=Math.hypot(e1x,e1y)||1;
    const e2x=next.x-curr.x,e2y=next.y-curr.y,l2=Math.hypot(e2x,e2y)||1;
    // Outward normals for CCW polygon in screen coordinates (y down):
    let n1x=e1y/l1,n1y=-e1x/l1;
    if(n1x*(curr.x-cx)+n1y*(curr.y-cy)<0){n1x=-n1x;n1y=-n1y;}
    let n2x=e2y/l2,n2y=-e2x/l2;
    if(n2x*(curr.x-cx)+n2y*(curr.y-cy)<0){n2x=-n2x;n2y=-n2y;}
    let bx=n1x+n2x,by=n1y+n2y,bl=Math.hypot(bx,by);
    if(bl<1e-4){
      bx=curr.x-cx;by=curr.y-cy;bl=Math.hypot(bx,by)||1;
    }
    const scale=distance/Math.max(0.65,bl/2);
    return {x:curr.x+(bx/bl)*scale,y:curr.y+(by/bl)*scale};
  });
}
function smoothClosedHullPath(poly){
  const n=poly.length;
  if(n<3)return '';
  const fmt=v=>Number(v.toFixed(2));
  const mid=(a,b)=>({x:(a.x+b.x)/2,y:(a.y+b.y)/2});
  const start=mid(poly[n-1],poly[0]);
  const parts=[`M ${fmt(start.x)} ${fmt(start.y)}`];
  for(let i=0;i<n;i++){
    const curr=poly[i],next=poly[(i+1)%n],m=mid(curr,next);
    parts.push(`Q ${fmt(curr.x)} ${fmt(curr.y)} ${fmt(m.x)} ${fmt(m.y)}`);
  }
  parts.push('Z');
  return parts.join(' ');
}
function polygonSignedArea(pts){
  let area=0;
  const n=pts.length;
  for(let i=0;i<n;i++){
    const a=pts[i],b=pts[(i+1)%n];
    area+=a.x*b.y-b.x*a.y;
  }
  return area*0.5;
}
function ensurePositiveArea(pts){
  if(pts.length<3)return pts.slice();
  return polygonSignedArea(pts)<0?pts.slice().reverse():pts.slice();
}
function dedupeClosePoints(pts,minDist=1){
  if(!pts||pts.length<3)return (pts||[]).slice();
  const out=[pts[0]];
  for(let i=1;i<pts.length;i++){
    const prev=out[out.length-1];
    if(Math.hypot(pts[i].x-prev.x,pts[i].y-prev.y)>=minDist)out.push(pts[i]);
  }
  while(out.length>3&&Math.hypot(out[out.length-1].x-out[0].x,out[out.length-1].y-out[0].y)<minDist){
    out.pop();
  }
  return out;
}
function closedPerimeter(pts){
  let total=0;
  const n=pts.length;
  for(let i=0;i<n;i++){
    const a=pts[i],b=pts[(i+1)%n];
    total+=Math.hypot(b.x-a.x,b.y-a.y);
  }
  return total;
}
function resampleClosedLoop(pts,count){
  const n=pts.length;
  if(n<3||count<3)return pts.slice();
  const cum=[0];
  for(let i=0;i<n;i++){
    const a=pts[i],b=pts[(i+1)%n];
    cum.push(cum[i]+Math.hypot(b.x-a.x,b.y-a.y));
  }
  const total=cum[n];
  if(total<1e-6)return pts.slice();
  const out=[];
  let seg=0;
  for(let k=0;k<count;k++){
    const target=(k*total)/count;
    while(seg<n-1&&cum[seg+1]<target)seg++;
    const segLen=cum[seg+1]-cum[seg];
    const t=segLen>1e-6?(target-cum[seg])/segLen:0;
    const a=pts[seg],b=pts[(seg+1)%n];
    out.push({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t});
  }
  return out;
}
function taubinSmoothClosed(pts,iterations=4,lambda=0.5,mu=-0.52){
  let cur=pts.map(p=>({x:p.x,y:p.y}));
  const n=cur.length;
  if(n<4)return cur;
  const pass=(arr,weight)=>{
    const next=new Array(n);
    for(let i=0;i<n;i++){
      const prev=arr[(i+n-1)%n],p=arr[i],nxt=arr[(i+1)%n];
      const lx=(prev.x+nxt.x)*0.5-p.x;
      const ly=(prev.y+nxt.y)*0.5-p.y;
      next[i]={x:p.x+weight*lx,y:p.y+weight*ly};
    }
    return next;
  };
  for(let it=0;it<iterations;it++){
    cur=pass(cur,lambda);
    cur=pass(cur,mu);
  }
  return cur;
}
function offsetSmoothLoop(pts,delta,smoothPasses=0){
  const oriented=ensurePositiveArea(pts);
  const n=oriented.length;
  if(n<3||!delta)return oriented;
  const out=new Array(n);
  for(let i=0;i<n;i++){
    const prev=oriented[(i+n-1)%n],curr=oriented[i],next=oriented[(i+1)%n];
    const e1x=curr.x-prev.x,e1y=curr.y-prev.y,l1=Math.hypot(e1x,e1y)||1;
    const e2x=next.x-curr.x,e2y=next.y-curr.y,l2=Math.hypot(e2x,e2y)||1;
    // Outward normal for positive-area (screen-CW) loop is (ey/l, -ex/l)
    const n1x=e1y/l1,n1y=-e1x/l1;
    const n2x=e2y/l2,n2y=-e2x/l2;
    let nx=n1x+n2x,ny=n1y+n2y;
    const nl=Math.hypot(nx,ny);
    if(nl<1e-4){nx=n1x;ny=n1y;}
    else{nx/=nl;ny/=nl;}
    out[i]={x:curr.x+nx*delta,y:curr.y+ny*delta};
  }
  return smoothPasses>0?taubinSmoothClosed(out,smoothPasses,0.45,-0.47):out;
}
function pointInPolygon(px,py,poly){
  let inside=false;
  const n=poly.length;
  for(let i=0,j=n-1;i<n;j=i++){
    const xi=poly[i].x,yi=poly[i].y;
    const xj=poly[j].x,yj=poly[j].y;
    if(((yi>py)!==(yj>py))&&(px<((xj-xi)*(py-yi))/((yj-yi)||1e-9)+xi)){
      inside=!inside;
    }
  }
  return inside;
}
function minDistToClosedPolyline(px,py,poly){
  let bestSq=Infinity;
  const n=poly.length;
  for(let i=0;i<n;i++){
    const a=poly[i],b=poly[(i+1)%n];
    const dSq=pointToSegmentDistSq(px,py,a.x,a.y,b.x,b.y);
    if(dSq<bestSq)bestSq=dSq;
  }
  return Math.sqrt(bestSq);
}
function segmentsToSvgPath(segs){
  if(!segs||!segs.length)return '';
  const fmt=v=>Number(v.toFixed(2));
  const parts=[`M ${fmt(segs[0].p0.x)} ${fmt(segs[0].p0.y)}`];
  for(const s of segs){
    parts.push(`C ${fmt(s.c1.x)} ${fmt(s.c1.y)} ${fmt(s.c2.x)} ${fmt(s.c2.y)} ${fmt(s.p3.x)} ${fmt(s.p3.y)}`);
  }
  parts.push('Z');
  return parts.join(' ');
}
function shiftCubicSegments(segs,dx,dy){
  if(!segs||!segs.length)return null;
  return segs.map(s=>({
    p0:{x:s.p0.x+dx,y:s.p0.y+dy},
    c1:{x:s.c1.x+dx,y:s.c1.y+dy},
    c2:{x:s.c2.x+dx,y:s.c2.y+dy},
    p3:{x:s.p3.x+dx,y:s.p3.y+dy},
  }));
}
function evalCubicBezier(s,t){
  const mt=1-t,mt2=mt*mt,t2=t*t;
  return {
    x:mt2*mt*s.p0.x+3*mt2*t*s.c1.x+3*mt*t2*s.c2.x+t2*t*s.p3.x,
    y:mt2*mt*s.p0.y+3*mt2*t*s.c1.y+3*mt*t2*s.c2.y+t2*t*s.p3.y,
  };
}
function sampleCubicSegments(segs,stepsPerSeg=6){
  const pts=[];
  for(const s of segs){
    for(let k=0;k<stepsPerSeg;k++){
      pts.push(evalCubicBezier(s,k/stepsPerSeg));
    }
  }
  return pts;
}
/* Exact periodic centripetal Catmull-Rom spline (alpha=0.5) -> cubic Bezier C segments. */
function catmullRomClosedSegments(pts,alpha=0.5){
  const clean=dedupeClosePoints(pts,0.5);
  const n=clean.length;
  if(n<3)return [];
  const segs=[];
  const knot=(a,b)=>Math.pow(Math.max(1e-4,Math.hypot(b.x-a.x,b.y-a.y)),alpha);
  for(let i=0;i<n;i++){
    const p0=clean[(i+n-1)%n];
    const p1=clean[i];
    const p2=clean[(i+1)%n];
    const p3=clean[(i+2)%n];
    const d01=knot(p0,p1),d12=knot(p1,p2),d23=knot(p2,p3);
    const d02=d01+d12,d13=d12+d23;
    const m1x=d12*((p1.x-p0.x)/d01-(p2.x-p0.x)/d02+(p2.x-p1.x)/d12);
    const m1y=d12*((p1.y-p0.y)/d01-(p2.y-p0.y)/d02+(p2.y-p1.y)/d12);
    const m2x=d12*((p2.x-p1.x)/d12-(p3.x-p1.x)/d13+(p3.x-p2.x)/d23);
    const m2y=d12*((p2.y-p1.y)/d12-(p3.y-p1.y)/d13+(p3.y-p2.y)/d23);
    segs.push({
      p0:p1,
      c1:{x:p1.x+m1x/3,y:p1.y+m1y/3},
      c2:{x:p2.x-m2x/3,y:p2.y-m2y/3},
      p3:p2,
    });
  }
  return segs;
}
/* Collect key points of every node's portrait + caption so cloud contours
   guarantee clean outward clearance around portraits, rings, and text. */
function nodeEnclosureCheckPoints(nodes,metrics){
  const pts=[];
  for(const node of nodes){
    const box=nodeFootprint(node,metrics);
    pts.push(
      {x:box.left,y:box.top},{x:box.right,y:box.top},
      {x:box.right,y:box.bottom},{x:box.left,y:box.bottom},
      {x:node.x,y:box.top},{x:node.x,y:box.bottom},
      {x:box.left,y:(box.top+box.bottom)/2},{x:box.right,y:(box.top+box.bottom)/2},
    );
  }
  return pts;
}
/* Smooth periodic Catmull-Rom fallback loop if Marching Squares yields no loop. */
function buildSplineLoopCloud(nodes,metrics,hullPad){
  const pad=hullPad+7;
  let ctrl=[];
  if(nodes.length===1){
    const b=nodeFootprint(nodes[0],metrics);
    const cx=(b.left+b.right)/2,cy=(b.top+b.bottom)/2;
    const rx=b.width/2+pad+6,ry=b.height/2+pad+5;
    for(let i=0;i<8;i++){
      const a=(i*2*Math.PI)/8;
      ctrl.push({x:cx+Math.cos(a)*rx,y:cy+Math.sin(a)*ry});
    }
  }else if(nodes.length===2){
    const a=nodes[0],b=nodes[1];
    const ba=nodeFootprint(a,metrics),bb=nodeFootprint(b,metrics);
    const ca={x:(ba.left+ba.right)/2,y:(ba.top+ba.bottom)/2};
    const cb={x:(bb.left+bb.right)/2,y:(bb.top+bb.bottom)/2};
    const mid={x:(ca.x+cb.x)/2,y:(ca.y+cb.y)/2};
    const dx=cb.x-ca.x,dy=cb.y-ca.y,dist=Math.hypot(dx,dy)||1;
    const ux=dx/dist,uy=dy/dist,nx=-uy,ny=ux;
    const maxRx=Math.max(ba.width,bb.width)/2+pad+3;
    const maxRy=Math.max(ba.height,bb.height)/2+pad+3;
    const extU=Math.abs(ux)*maxRx+Math.abs(uy)*maxRy;
    const extN=Math.abs(nx)*maxRx+Math.abs(ny)*maxRy;
    const halfLen=dist/2+extU*0.92;
    const halfWid=extN*1.06;
    const count=10;
    for(let i=0;i<count;i++){
      const ang=(i*2*Math.PI)/count;
      const cu=Math.cos(ang),cn=Math.sin(ang);
      const su=Math.sign(cu)*Math.pow(Math.abs(cu),0.88);
      const sn=Math.sign(cn)*Math.pow(Math.abs(cn),0.92);
      ctrl.push({
        x:mid.x+ux*(su*halfLen)+nx*(sn*halfWid),
        y:mid.y+uy*(su*halfLen)+ny*(sn*halfWid),
      });
    }
  }else{
    const ellPts=[];
    for(const node of nodes){
      const b=nodeFootprint(node,metrics);
      const cx=(b.left+b.right)/2,cy=(b.top+b.bottom)/2;
      const rx=b.width/2+pad+3,ry=b.height/2+pad+2;
      for(let i=0;i<12;i++){
        const ang=(i*2*Math.PI)/12;
        ellPts.push({x:cx+Math.cos(ang)*rx,y:cy+Math.sin(ang)*ry});
      }
    }
    const hull=ensurePositiveArea(convexHull(ellPts));
    const perim=closedPerimeter(hull);
    const knotCount=Math.max(8,Math.min(12,Math.round(perim/64)));
    ctrl=resampleClosedLoop(hull,knotCount);
    ctrl=taubinSmoothClosed(ctrl,3,0.42,-0.38);
    ctrl=offsetSmoothLoop(ctrl,4,0);
  }
  ctrl=ensurePositiveArea(ctrl);

  const checkPts=nodeEnclosureCheckPoints(nodes,metrics);
  const minClear=Math.max(10,hullPad*0.82);
  let cx=0,cy=0;
  for(const p of ctrl){cx+=p.x;cy+=p.y;}
  cx/=ctrl.length;cy/=ctrl.length;

  for(let iter=0;iter<3;iter++){
    const testSegs=catmullRomClosedSegments(ctrl,0.5);
    const testSampled=sampleCubicSegments(testSegs,6);
    let maxScale=1;
    for(const pt of checkPts){
      const inside=pointInPolygon(pt.x,pt.y,testSampled);
      const dist=minDistToClosedPolyline(pt.x,pt.y,testSampled);
      if(!inside||dist<minClear){
        const deficit=inside?(minClear-dist):(dist+minClear);
        const radial=Math.max(20,Math.hypot(pt.x-cx,pt.y-cy));
        const need=1+(deficit+2.5)/radial;
        if(need>maxScale)maxScale=need;
      }
    }
    if(maxScale<=1)break;
    ctrl=ctrl.map(p=>({x:cx+(p.x-cx)*maxScale,y:cy+(p.y-cy)*maxScale}));
  }
  const finalKnotCount=Math.max(8,ctrl.length);
  ctrl=ensurePositiveArea(resampleClosedLoop(ctrl,finalKnotCount));
  ctrl=taubinSmoothClosed(ctrl,2,0.36,-0.34);

  const outerSegments=catmullRomClosedSegments(ctrl,0.5);
  const innerCtrl=offsetSmoothLoop(ctrl,-5.5,1);
  const innerSegments=polygonSignedArea(innerCtrl)>200?catmullRomClosedSegments(innerCtrl,0.5):null;
  const sampled=sampleCubicSegments(outerSegments,6);
  return {outerSegments,innerSegments,sampled};
}
/* Marching Squares iso-contour extractor returning closed loops (screen coords). */
function extractMarchingSquaresLoops(grid,cols,rows,originX,originY,cell,threshold){
  const at=(gx,gy)=>grid[gy*(cols+1)+gx];
  const interp=(a,b,va,vb)=>{
    const denom=vb-va;
    const t=Math.abs(denom)<1e-9?0.5:Math.max(0.02,Math.min(0.98,(threshold-va)/denom));
    return a+(b-a)*t;
  };
  const edgePts=new Map();
  const adj=new Map();
  const addEdge=(k1,p1,k2,p2)=>{
    if(k1===k2)return;
    if(!edgePts.has(k1))edgePts.set(k1,p1);
    if(!edgePts.has(k2))edgePts.set(k2,p2);
    let a1=adj.get(k1);
    if(!a1){a1=[];adj.set(k1,a1);}
    a1.push(k2);
    let a2=adj.get(k2);
    if(!a2){a2=[];adj.set(k2,a2);}
    a2.push(k1);
  };
  const hPt=(gx,gy)=>({
    key:`H:${gx},${gy}`,
    pt:{x:interp(originX+gx*cell,originX+(gx+1)*cell,at(gx,gy),at(gx+1,gy)),y:originY+gy*cell},
  });
  const vPt=(gx,gy)=>({
    key:`V:${gx},${gy}`,
    pt:{x:originX+gx*cell,y:interp(originY+gy*cell,originY+(gy+1)*cell,at(gx,gy),at(gx,gy+1))},
  });

  for(let gy=0;gy<rows;gy++){
    for(let gx=0;gx<cols;gx++){
      const vTL=at(gx,gy),vTR=at(gx+1,gy),vBR=at(gx+1,gy+1),vBL=at(gx,gy+1);
      const mask=(vTL>=threshold?8:0)|(vTR>=threshold?4:0)|(vBR>=threshold?2:0)|(vBL>=threshold?1:0);
      if(mask===0||mask===15)continue;
      let pairs;
      if(mask===5){
        const center=(vTL+vTR+vBR+vBL)*0.25;
        pairs=center>=threshold?[[3,0],[2,1]]:[[3,2],[0,1]];
      }else if(mask===10){
        const center=(vTL+vTR+vBR+vBL)*0.25;
        pairs=center>=threshold?[[0,1],[3,2]]:[[3,0],[2,1]];
      }else{
        switch(mask){
          case 1:case 14:pairs=[[3,2]];break;
          case 2:case 13:pairs=[[2,1]];break;
          case 3:case 12:pairs=[[3,1]];break;
          case 4:case 11:pairs=[[0,1]];break;
          case 6:case 9:pairs=[[0,2]];break;
          case 7:case 8:pairs=[[3,0]];break;
          default:pairs=[];
        }
      }
      const side=idx=>{
        if(idx===0)return hPt(gx,gy);
        if(idx===1)return vPt(gx+1,gy);
        if(idx===2)return hPt(gx,gy+1);
        return vPt(gx,gy);
      };
      for(const [eA,eB] of pairs){
        const sA=side(eA),sB=side(eB);
        addEdge(sA.key,sA.pt,sB.key,sB.pt);
      }
    }
  }

  const visited=new Set();
  const loops=[];
  for(const startKey of adj.keys()){
    if(visited.has(startKey))continue;
    const loop=[];
    let prev=null,curr=startKey;
    let guard=adj.size+4;
    while(curr&&guard-->0){
      if(visited.has(curr))break;
      visited.add(curr);
      loop.push(edgePts.get(curr));
      const nbrs=adj.get(curr)||[];
      let next=null;
      for(const nb of nbrs){
        if(nb!==prev&&!visited.has(nb)){next=nb;break;}
      }
      prev=curr;
      curr=next;
    }
    if(loop.length>=6)loops.push(loop);
  }
  return loops;
}
/* Soft nebula organic cloud geometry (`soft-hull` default):
   Anisotropic Gaussian metaball potential field per node (portrait + caption) +
   MST single-component bond bridges + high-res Marching Squares + Taubin smoothing +
   exact periodic centripetal Catmull-Rom cubic Beziers. */
function buildMetaballCloud(nodes,metrics,hullPad){
  const threshold=0.44;
  const pad=hullPad+2;
  const baseKernels=[];
  const nodeCenters=[];
  for(const node of nodes){
    const b=nodeFootprint(node,metrics);
    const hw=b.width*0.5;
    const portraitR=metrics.portraitRadius||12;
    const captionCy=node.y+metrics.captionTop+metrics.captionHeight*0.44;
    const boxCy=(b.top+b.bottom)*0.5;
    nodeCenters.push({x:node.x,y:boxCy,node});
    // Portrait lobe: circular soft pillow hugging the portrait medallion + ring
    const psx=Math.max(portraitR+pad*0.92,22);
    const psy=Math.max(metrics.nodeAbove+pad*0.72,22);
    baseKernels.push({x:node.x,y:node.y-1,sx:psx,sy:psy,w:1.0});
    // Caption lobe: wider rounded base hugging name + role text without ballooning
    const csx=Math.max((hw+pad*0.82)/1.05,23);
    const csy=Math.max((metrics.captionHeight*0.56+pad*0.86)/1.04,17);
    baseKernels.push({x:node.x,y:captionCy,sx:csx,sy:csy,w:0.96});
  }

  // Build Euclidean Minimum Spanning Tree over nodes to prevent disconnected islands (O(N^2) Prim).
  const mstEdges=[];
  if(nodeCenters.length>=2){
    const n=nodeCenters.length;
    const inTree=new Uint8Array(n);
    const minDist=new Float64Array(n);
    const nearest=new Int32Array(n);
    inTree[0]=1;
    const x0=nodeCenters[0].x,y0=nodeCenters[0].y;
    for(let i=1;i<n;i++){
      minDist[i]=Math.hypot(x0-nodeCenters[i].x,y0-nodeCenters[i].y);
      nearest[i]=0;
    }
    for(let added=1;added<n;added++){
      let bestV=-1,bestD=Infinity;
      for(let v=1;v<n;v++){
        if(!inTree[v]&&minDist[v]<bestD){bestD=minDist[v];bestV=v;}
      }
      if(bestV<0)break;
      inTree[bestV]=1;
      mstEdges.push([nodeCenters[nearest[bestV]],nodeCenters[bestV],bestD]);
      const bx=nodeCenters[bestV].x,by=nodeCenters[bestV].y;
      for(let v=1;v<n;v++){
        if(inTree[v])continue;
        const d=Math.hypot(bx-nodeCenters[v].x,by-nodeCenters[v].y);
        if(d<minDist[v]){minDist[v]=d;nearest[v]=bestV;}
      }
    }
  }

  const CUTOFF_Q=14;
  const CUTOFF_R=Math.sqrt(CUTOFF_Q);
  const evalKernels=(kernels,x,y)=>{
    let sum=0;
    for(let i=0;i<kernels.length;i++){
      const k=kernels[i];
      const adx=Math.abs(x-k.x);
      if(adx>=k.sx*CUTOFF_R)continue;
      const ady=Math.abs(y-k.y);
      if(ady>=k.sy*CUTOFF_R)continue;
      const dx=adx/k.sx,dy=ady/k.sy;
      const q=dx*dx+dy*dy;
      if(q<CUTOFF_Q)sum+=k.w*Math.exp(-0.5*q);
    }
    return sum;
  };

  const makeKernels=bondBoost=>{
    const kernels=baseKernels.slice();
    for(const [u,v,dist] of mstEdges){
      const steps=Math.max(1,Math.ceil(dist/20));
      const waistSigma=Math.max(15,Math.min(23,dist*0.23));
      for(let s=1;s<=steps;s++){
        const t=s/(steps+1);
        const mx=u.x+(v.x-u.x)*t;
        const my=u.y+(v.y-u.y)*t;
        const curVal=evalKernels(baseKernels,mx,my);
        const targetVal=threshold*1.52*bondBoost;
        if(curVal<targetVal){
          kernels.push({
            x:mx,y:my,sx:waistSigma,sy:waistSigma,
            w:Math.max(0.26,(targetVal-curVal)*1.08),
          });
        }
      }
    }
    return kernels;
  };

  // Compute grid domain with generous padding so field decays below threshold on every border.
  let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity,maxSig=26;
  for(const k of baseKernels){
    if(k.x<minX)minX=k.x;
    if(k.x>maxX)maxX=k.x;
    if(k.y<minY)minY=k.y;
    if(k.y>maxY)maxY=k.y;
    if(k.sx>maxSig)maxSig=k.sx;
    if(k.sy>maxSig)maxSig=k.sy;
  }
  const gridPad=maxSig*2.4+16;
  const originX=minX-gridPad,originY=minY-gridPad;
  const spanX=(maxX-minX)+gridPad*2;
  const spanY=(maxY-minY)+gridPad*2;
  const cell=Math.max(2.4,Math.min(3.5,Math.max(spanX,spanY)/96));
  const cols=Math.ceil(spanX/cell);
  const rows=Math.ceil(spanY/cell);

  let bestLoop=null;
  for(let attempt=0;attempt<3;attempt++){
    const bondBoost=1+attempt*0.38;
    const kernels=makeKernels(bondBoost);
    const grid=new Float32Array((cols+1)*(rows+1));
    const stride=cols+1;
    for(let i=0;i<kernels.length;i++){
      const k=kernels[i];
      const invSx=1/k.sx,invSy=1/k.sy;
      const rx=k.sx*CUTOFF_R,ry=k.sy*CUTOFF_R;
      const gx0=Math.max(0,Math.floor((k.x-rx-originX)/cell));
      const gx1=Math.min(cols,Math.ceil((k.x+rx-originX)/cell));
      const gy0=Math.max(0,Math.floor((k.y-ry-originY)/cell));
      const gy1=Math.min(rows,Math.ceil((k.y+ry-originY)/cell));
      for(let gy=gy0;gy<=gy1;gy++){
        const dy=(originY+gy*cell-k.y)*invSy;
        const dy2=dy*dy;
        if(dy2>=CUTOFF_Q)continue;
        const rowOff=gy*stride;
        for(let gx=gx0;gx<=gx1;gx++){
          const dx=(originX+gx*cell-k.x)*invSx;
          const q=dx*dx+dy2;
          if(q<CUTOFF_Q)grid[rowOff+gx]+=k.w*Math.exp(-0.5*q);
        }
      }
    }
    const loops=extractMarchingSquaresLoops(grid,cols,rows,originX,originY,cell,threshold);
    if(!loops.length)continue;
    let largest=null,largestArea=-1;
    for(const lp of loops){
      const a=Math.abs(polygonSignedArea(lp));
      if(a>largestArea){largestArea=a;largest=lp;}
    }
    if(largest){
      const oriented=ensurePositiveArea(largest);
      const allInside=nodeCenters.every(nc=>pointInPolygon(nc.x,nc.y,oriented));
      bestLoop=oriented;
      if(allInside)break;
    }
  }

  if(!bestLoop||bestLoop.length<6){
    return buildSplineLoopCloud(nodes,metrics,hullPad);
  }

  // Anti-jaggy pipeline: uniform dense resample -> non-shrinking Taubin smoothing ->
  // clean knot resample -> periodic centripetal Catmull-Rom cubic Bezier segments.
  const perim1=closedPerimeter(bestLoop);
  const denseCount=Math.max(32,Math.min(110,Math.round(perim1/8.5)));
  let smooth=resampleClosedLoop(bestLoop,denseCount);
  smooth=taubinSmoothClosed(smooth,6,0.5,-0.52);
  const perim2=closedPerimeter(smooth);
  const knotCount=Math.max(20,Math.min(56,Math.round(perim2/15.5)));
  const knots=ensurePositiveArea(resampleClosedLoop(smooth,knotCount));

  const outerSegments=catmullRomClosedSegments(knots,0.5);
  const innerKnots=offsetSmoothLoop(knots,-3.8,3);
  const outerArea=Math.abs(polygonSignedArea(knots));
  const innerArea=polygonSignedArea(innerKnots);
  const innerSegments=(innerArea>Math.max(180,outerArea*0.42))
    ?catmullRomClosedSegments(innerKnots,0.5)
    :null;
  const sampled=sampleCubicSegments(outerSegments,5);
  return {outerSegments,innerSegments,sampled};
}
function polygonBBox(poly){
  let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
  for(const p of poly){
    if(p.x<left)left=p.x;
    if(p.x>right)right=p.x;
    if(p.y<top)top=p.y;
    if(p.y>bottom)bottom=p.y;
  }
  return {left,top,right,bottom,width:right-left,height:bottom-top};
}
function rectToPolygon(rect){
  return [
    {x:rect.left,y:rect.top},
    {x:rect.right,y:rect.top},
    {x:rect.right,y:rect.bottom},
    {x:rect.left,y:rect.bottom},
  ];
}
function ellipseToPolygon(cx,cy,rx,ry,segments=20){
  const pts=[];
  for(let i=0;i<segments;i++){
    const a=(i*2*Math.PI)/segments;
    pts.push({x:cx+Math.cos(a)*rx,y:cy+Math.sin(a)*ry});
  }
  return pts;
}
function rectsOverlap(a,b,pad=0){
  return a.left-pad<b.right&&a.right+pad>b.left&&a.top-pad<b.bottom&&a.bottom+pad>b.top;
}
function rectOverlapArea(a,b,pad=0){
  const ox=Math.min(a.right+pad,b.right)-Math.max(a.left-pad,b.left);
  const oy=Math.min(a.bottom+pad,b.bottom)-Math.max(a.top-pad,b.top);
  return ox>0&&oy>0?ox*oy:0;
}
function pointToSegmentDistSq(px,py,ax,ay,bx,by){
  const dx=bx-ax,dy=by-ay,lenSq=dx*dx+dy*dy;
  if(lenSq<1e-9)return (px-ax)*(px-ax)+(py-ay)*(py-ay);
  const t=Math.max(0,Math.min(1,((px-ax)*dx+(py-ay)*dy)/lenSq));
  const qx=ax+t*dx,qy=ay+t*dy;
  return (px-qx)*(px-qx)+(py-qy)*(py-qy);
}
function segmentIntersectsRect(a,b,rect,pad=0){
  const left=rect.left-pad,right=rect.right+pad,top=rect.top-pad,bottom=rect.bottom+pad;
  // Liang-Barsky clipping test
  const dx=b.x-a.x,dy=b.y-a.y;
  let t0=0,t1=1;
  const checks=[
    [-dx,a.x-left],
    [dx,right-a.x],
    [-dy,a.y-top],
    [dy,bottom-a.y],
  ];
  for(const [p,q] of checks){
    if(Math.abs(p)<1e-9){
      if(q<0)return false;
    }else{
      const r=q/p;
      if(p<0){
        if(r>t1)return false;
        if(r>t0)t0=r;
      }else{
        if(r<t0)return false;
        if(r<t1)t1=r;
      }
    }
  }
  return t0<=t1;
}
function segmentDistanceToRect(a,b,rect){
  if(segmentIntersectsRect(a,b,rect,0))return 0;
  const corners=rectToPolygon(rect);
  let bestSq=Infinity;
  for(const c of corners){
    bestSq=Math.min(bestSq,pointToSegmentDistSq(c.x,c.y,a.x,a.y,b.x,b.y));
  }
  const rectEdges=[
    [corners[0],corners[1]],[corners[1],corners[2]],
    [corners[2],corners[3]],[corners[3],corners[0]],
  ];
  for(const end of [a,b]){
    for(const [e0,e1] of rectEdges){
      bestSq=Math.min(bestSq,pointToSegmentDistSq(end.x,end.y,e0.x,e0.y,e1.x,e1.y));
    }
  }
  return Math.sqrt(bestSq);
}
function projectPolygon(poly,ax,ay){
  let min=Infinity,max=-Infinity;
  for(const p of poly){
    const proj=p.x*ax+p.y*ay;
    if(proj<min)min=proj;
    if(proj>max)max=proj;
  }
  return [min,max];
}
/* Separating Axis Theorem gap between two convex polygons.
   Positive return value = minimum separating gap; <= 0 = overlapping. */
function convexPolygonGap(polyA,polyB){
  if(!polyA.length||!polyB.length)return Infinity;
  let maxGap=-Infinity;
  for(const poly of [polyA,polyB]){
    const n=poly.length;
    for(let i=0;i<n;i++){
      const p1=poly[i],p2=poly[(i+1)%n];
      const ex=p2.x-p1.x,ey=p2.y-p1.y,len=Math.hypot(ex,ey);
      if(len<1e-6)continue;
      const ax=-ey/len,ay=ex/len;
      const [minA,maxA]=projectPolygon(polyA,ax,ay);
      const [minB,maxB]=projectPolygon(polyB,ax,ay);
      const gap=Math.max(minB-maxA,minA-maxB);
      if(gap>maxGap)maxGap=gap;
    }
  }
  return maxGap;
}
function polygonsOverlap(polyA,polyB,margin=0){
  return convexPolygonGap(polyA,polyB)<margin;
}

function nodeFootprint(node,metrics){
  const cw=node.captionWidth||metrics.captionWidth;
  const hw=Math.max(metrics.portraitRadius+4,cw/2+2);
  const topH=metrics.nodeAbove+2;
  const botH=metrics.captionTop+metrics.captionHeight+2;
  return {
    left:node.x-hw,
    right:node.x+hw,
    top:node.y-topH,
    bottom:node.y+botH,
    width:hw*2,
    height:topH+botH,
  };
}
function footprintHullPoints(box,pad){
  const l=box.left-pad,r=box.right+pad,t=box.top-pad,b=box.bottom+pad;
  const c=Math.min(10,(r-l)*0.22,(b-t)*0.22);
  return [
    {x:l+c,y:t},{x:r-c,y:t},
    {x:r,y:t+c},{x:r,y:b-c},
    {x:r-c,y:b},{x:l+c,y:b},
    {x:l,y:b-c},{x:l,y:t+c},
  ];
}

function computeMachineCloud(machine,nodes,cloudStyle,options={}){
  const style=validPeerCloudStyle(cloudStyle);
  const metrics=options.metrics||{
    portraitRadius:12,nodeAbove:17,captionTop:15,captionHeight:20,captionWidth:62,
  };
  const glyphSpec=resolvePeerMachineGlyph(machine);
  const colorSpec=resolvePeerMachineColor(machine);
  const hullPad=Number.isFinite(options.hullPad)?options.hullPad:11;
  const patternId=machine.pattern_id||(machine.isLocal?'solid':'dashed');
  const dashArray=style==='soft-hull'
    ?''
    :(PEER_PATTERN_DASH[patternId]!=null?PEER_PATTERN_DASH[patternId]:PEER_PATTERN_DASH.dashed);
  const conn=machine.connection||null;
  const connLabel=conn&&typeof conn.label==='string'?conn.label.trim():'';
  const connState=conn&&typeof conn.state==='string'?conn.state.trim():'';
  let statusHint='';
  if(connState==='offline'){
    statusHint=connLabel||'Offline';
  }else if(conn&&conn.directory_stale&&!(connState==='connected'&&conn.last_counts)){
    statusHint='Directory stale';
  }else if(connState==='degraded'){
    statusHint=connLabel||'Waiting for contact';
  }else if(!nodes||!nodes.length){
    if(!machine.isLocal&&connState!=='connected'){
      statusHint=connLabel||'Offline';
    }
  }

  if(!nodes||!nodes.length){
    const anchor=options.emptyCenter||{x:0,y:0};
    const cx=Number.isFinite(anchor.x)?anchor.x:0;
    const cy=Number.isFinite(anchor.y)?anchor.y:0;
    const rx=Number.isFinite(options.emptyRx)?options.emptyRx:42;
    const ry=Number.isFinite(options.emptyRy)?options.emptyRy:26;
    const outerHull=ensurePositiveArea(ellipseToPolygon(cx,cy,rx,ry,12));
    const innerHull=ensurePositiveArea(ellipseToPolygon(cx,cy,Math.max(12,rx-4),Math.max(10,ry-4),12));
    const ellipse={cx,cy,rx,ry};
    const innerEllipse={cx,cy,rx:Math.max(12,rx-4),ry:Math.max(10,ry-4)};
    const bandRect={
      x:cx-rx-3,y:cy-ry-3,
      width:(rx+3)*2,height:(ry+3)*2,
      rx:15,ry:15,
    };
    let collisionPolygon=outerHull;
    let outerSegments=null,innerSegments=null;
    let pathD=smoothClosedHullPath(outerHull);
    let innerPathD=smoothClosedHullPath(innerHull);
    if(style==='soft-hull'){
      outerSegments=catmullRomClosedSegments(outerHull,0.5);
      innerSegments=catmullRomClosedSegments(innerHull,0.5);
      pathD=segmentsToSvgPath(outerSegments);
      innerPathD=segmentsToSvgPath(innerSegments);
      collisionPolygon=convexHull(sampleCubicSegments(outerSegments,4));
    }else if(style==='orbit-ring'){
      collisionPolygon=ellipseToPolygon(cx,cy,rx,ry,20);
    }else if(style==='tinted-band'){
      collisionPolygon=rectToPolygon({
        left:bandRect.x,top:bandRect.y,
        right:bandRect.x+bandRect.width,bottom:bandRect.y+bandRect.height,
      });
    }
    const shapeBBox=polygonBBox(collisionPolygon);
    return {
      machine,
      machineId:machine.id,
      machineName:machine.name,
      glyph:glyphSpec.glyph,
      glyphId:glyphSpec.glyphId,
      emoji:glyphSpec.emoji,
      isEmoji:glyphSpec.isEmoji,
      color:colorSpec.color,
      effectiveColor:colorSpec.effectiveColor,
      rgb:colorSpec.rgb,
      isLocal:Boolean(machine.isLocal),
      cloudStyle:style,
      patternId,
      dashArray,
      toneToken:colorSpec.toneToken,
      statusHint,
      centroid:{x:cx,y:cy},
      center:{x:(shapeBBox.left+shapeBBox.right)/2,y:(shapeBBox.top+shapeBBox.bottom)/2},
      bbox:shapeBBox,
      hull:outerHull,
      collisionPolygon,
      outerSegments,
      innerSegments,
      pathD,
      innerPathD,
      ellipse,
      innerEllipse,
      bandRect,
      labelText:`${glyphSpec.glyph?glyphSpec.glyph+' ':''}${machine.name}`,
      nodeKeys:[],
    };
  }

  const anchorPoints=[];
  let sumX=0,sumY=0;
  for(const node of nodes){
    sumX+=node.x;
    sumY+=node.y;
    const box=nodeFootprint(node,metrics);
    anchorPoints.push(...footprintHullPoints(box,hullPad));
  }
  const rawHull=convexHull(anchorPoints);
  const outerHull=offsetConvexPolygon(rawHull,3);
  const innerHull=offsetConvexPolygon(rawHull,-3.5);
  const bbox=polygonBBox(outerHull);
  const cx=(bbox.left+bbox.right)/2;
  const cy=(bbox.top+bbox.bottom)/2;
  const centroid=nodes.length?{x:sumX/nodes.length,y:sumY/nodes.length}:{x:cx,y:cy};

  // Enclosing ellipse for orbit-ring style that wraps every node box cleanly.
  let rx=Math.max(38,bbox.width/2+4),ry=Math.max(32,bbox.height/2+4);
  for(const pt of anchorPoints){
    const q=Math.hypot((pt.x-cx)/rx,(pt.y-cy)/ry);
    if(q>0.94){
      const grow=q/0.94;
      rx*=grow;
      ry*=grow;
    }
  }
  const ellipse={cx,cy,rx,ry};
  const innerEllipse={cx,cy,rx:Math.max(12,rx-4),ry:Math.max(12,ry-4)};
  const bandRect={
    x:bbox.left-3,y:bbox.top-3,
    width:bbox.width+6,height:bbox.height+6,
    rx:15,ry:15,
  };

  let collisionPolygon=outerHull;
  let outerSegments=null,innerSegments=null;
  let pathD=smoothClosedHullPath(outerHull);
  let innerPathD=smoothClosedHullPath(innerHull);
  if(style==='soft-hull'){
    const built=buildMetaballCloud(nodes,metrics,hullPad);
    outerSegments=built.outerSegments;
    innerSegments=built.innerSegments;
    pathD=segmentsToSvgPath(outerSegments);
    innerPathD=innerSegments?segmentsToSvgPath(innerSegments):'';
    collisionPolygon=convexHull(built.sampled);
  }else if(style==='orbit-ring'){
    collisionPolygon=ellipseToPolygon(ellipse.cx,ellipse.cy,ellipse.rx,ellipse.ry,20);
  }else if(style==='tinted-band'){
    collisionPolygon=rectToPolygon({
      left:bandRect.x,top:bandRect.y,
      right:bandRect.x+bandRect.width,bottom:bandRect.y+bandRect.height,
    });
  }
  const shapeBBox=polygonBBox(collisionPolygon);

  return {
    machine,
    machineId:machine.id,
    machineName:machine.name,
    glyph:glyphSpec.glyph,
    glyphId:glyphSpec.glyphId,
    emoji:glyphSpec.emoji,
    isEmoji:glyphSpec.isEmoji,
    color:colorSpec.color,
    effectiveColor:colorSpec.effectiveColor,
    rgb:colorSpec.rgb,
    isLocal:Boolean(machine.isLocal),
    cloudStyle:style,
    patternId,
    dashArray,
    toneToken:colorSpec.toneToken,
    statusHint,
    centroid,
    center:{x:(shapeBBox.left+shapeBBox.right)/2,y:(shapeBBox.top+shapeBBox.bottom)/2},
    bbox:shapeBBox,
    hull:outerHull,
    collisionPolygon,
    outerSegments,
    innerSegments,
    pathD,
    innerPathD,
    ellipse,
    innerEllipse,
    bandRect,
    labelText:`${glyphSpec.glyph?glyphSpec.glyph+' ':''}${machine.name}`,
    nodeKeys:nodes.map(n=>n.key),
  };
}

function measureLabelSize(cloud,options={}){
  const fontSize=options.labelFontSize||9.5;
  const extra=cloud.statusHint?11:0;
  const measured=typeof options.measureLabel==='function'
    ?options.measureLabel(cloud.labelText)
    :estimateTextWidth(cloud.labelText,fontSize);
  return {
    width:Math.max(54,Math.ceil(measured+16+extra)),
    height:Math.ceil(fontSize+8),
  };
}

/* Ray distance from center of convex polygon to its boundary along unit (ux, uy). */
function rayExitDistance(poly,cx,cy,ux,uy){
  let best=0;
  const n=poly.length;
  for(let i=0;i<n;i++){
    const a=poly[i],b=poly[(i+1)%n];
    const rx=a.x-cx,ry=a.y-cy;
    const sx=b.x-a.x,sy=b.y-a.y;
    const denom=ux*sy-uy*sx;
    if(Math.abs(denom)<1e-8)continue;
    const t=(rx*sy-ry*sx)/denom;
    const u=(rx*uy-ry*ux)/denom;
    if(t>=0&&u>=-1e-4&&u<=1+1e-4){
      if(t>best)best=t;
    }
  }
  return best||32;
}

function nodeClusterBBox(nodes,metrics,fallbackCenter){
  if(!nodes||!nodes.length){
    const cx=fallbackCenter?fallbackCenter.x:0,cy=fallbackCenter?fallbackCenter.y:0;
    return {left:cx-24,right:cx+24,top:cy-14,bottom:cy+14,width:48,height:28,cx,cy};
  }
  let left=Infinity,top=Infinity,right=-Infinity,bottom=-Infinity;
  for(const node of nodes){
    const b=nodeFootprint(node,metrics);
    if(b.left<left)left=b.left;
    if(b.top<top)top=b.top;
    if(b.right>right)right=b.right;
    if(b.bottom>bottom)bottom=b.bottom;
  }
  return {left,top,right,bottom,width:right-left,height:bottom-top,cx:(left+right)/2,cy:(top+bottom)/2};
}
function clusterCollisionPolygon(nodes,metrics,emptyCenter=null){
  if(!nodes||!nodes.length){
    const cx=emptyCenter&&Number.isFinite(emptyCenter.x)?emptyCenter.x:0;
    const cy=emptyCenter&&Number.isFinite(emptyCenter.y)?emptyCenter.y:0;
    return rectToPolygon({left:cx-24,right:cx+24,top:cy-14,bottom:cy+14});
  }
  const pts=[];
  for(const node of nodes){
    const box=nodeFootprint(node,metrics);
    pts.push(
      {x:box.left,y:box.top},{x:box.right,y:box.top},
      {x:box.right,y:box.bottom},{x:box.left,y:box.bottom},
    );
  }
  return ensurePositiveArea(convexHull(pts));
}
function separateNodeClusters(machines,bodiesByMachine,metrics,minMargin,emptyCenters=null){
  for(let pass=0;pass<24;pass++){
    let moved=false;
    const clusters=machines.map(m=>{
      const list=bodiesByMachine.get(m.id)||[];
      const empty=emptyCenters&&emptyCenters.get(m.id);
      const poly=clusterCollisionPolygon(list,metrics,empty);
      const box=polygonBBox(poly);
      return {
        machineId:m.id,
        poly,
        center:{x:(box.left+box.right)/2,y:(box.top+box.bottom)/2},
        list,
        empty,
      };
    });
    for(let i=0;i<clusters.length;i++){
      for(let j=i+1;j<clusters.length;j++){
        const cA=clusters[i],cB=clusters[j];
        const gap=convexPolygonGap(cA.poly,cB.poly);
        if(gap<minMargin){
          moved=true;
          let dx=cB.center.x-cA.center.x,dy=cB.center.y-cA.center.y;
          const d=Math.hypot(dx,dy)||1;
          if(d<1e-3){dx=1;dy=0;}
          const push=(minMargin-gap)/2+1.5;
          const ux=dx/d,uy=dy/d;
          if(cA.list.length){for(const b of cA.list){b.x-=ux*push;b.y-=uy*push;}}
          else if(cA.empty){cA.empty.x-=ux*push;cA.empty.y-=uy*push;}
          if(cB.list.length){for(const b of cB.list){b.x+=ux*push;b.y+=uy*push;}}
          else if(cB.empty){cB.empty.x+=ux*push;cB.empty.y+=uy*push;}
        }
      }
    }
    if(!moved)break;
  }
}

/* Place every machine cloud's label around its perimeter so it NEVER overlaps
   agent nodes, agent captions, delivered Mail edges, other clusters, or other labels. */
function placeCloudLabels(clouds,nodesByKey,edges,options={}){
  const metrics=options.metrics||{
    portraitRadius:12,nodeAbove:17,captionTop:15,captionHeight:20,captionWidth:62,
  };
  const nodeBoxes=[...nodesByKey.values()].map(node=>nodeFootprint(node,metrics));
  const edgeSegments=[];
  for(const edge of edges||[]){
    const a=nodesByKey.get(edge.a),b=nodesByKey.get(edge.b);
    if(a&&b)edgeSegments.push({a,b,edge});
  }
  const clusterByCloud=new Map();
  for(const cloud of clouds){
    const cNodes=(cloud.nodeKeys||[]).map(k=>nodesByKey.get(k)).filter(Boolean);
    const cBox=nodeClusterBBox(cNodes,metrics,cloud.center);
    const cPoly=clusterCollisionPolygon(cNodes,metrics,cloud.center);
    clusterByCloud.set(cloud,{box:cBox,poly:cPoly});
  }
  let gx=0,gy=0;
  for(const cloud of clouds){gx+=cloud.center.x;gy+=cloud.center.y;}
  if(clouds.length){gx/=clouds.length;gy/=clouds.length;}

  const placedRects=[];
  for(const cloud of clouds){
    const {width:lw,height:lh}=measureLabelSize(cloud,options);
    const isSoft=cloud.cloudStyle==='soft-hull';
    const cluster=clusterByCloud.get(cloud);
    const outX=cloud.center.x-gx,outY=cloud.center.y-gy;
    const outLen=Math.hypot(outX,outY);
    const dirOut=outLen>1?{x:outX/outLen,y:outY/outLen}:{x:0,y:-1};

    const candidates=[];
    const b=isSoft?cluster.box:cloud.bbox;
    const anchorCx=isSoft?cluster.box.cx:cloud.center.x;
    const anchorCy=isSoft?cluster.box.cy:cloud.center.y;
    const anchorPoly=isSoft?cluster.poly:cloud.collisionPolygon;
    const gaps=isSoft?[4,9,14]:[5,12,20];
    for(const gap of gaps){
      candidates.push(
        {cx:anchorCx,cy:b.top-gap-lh/2,ring:gap},
        {cx:b.left+lw/2,cy:b.top-gap-lh/2,ring:gap},
        {cx:b.right-lw/2,cy:b.top-gap-lh/2,ring:gap},
        {cx:anchorCx,cy:b.bottom+gap+lh/2,ring:gap},
        {cx:b.left+lw/2,cy:b.bottom+gap+lh/2,ring:gap},
        {cx:b.right-lw/2,cy:b.bottom+gap+lh/2,ring:gap},
        {cx:b.left-gap-lw/2,cy:anchorCy,ring:gap},
        {cx:b.right+gap+lw/2,cy:anchorCy,ring:gap},
      );
    }
    // Perimeter rays every 15 degrees at two radial offsets
    for(const gap of (isSoft?[5,12]:[6,15])){
      for(let deg=0;deg<360;deg+=15){
        const rad=(deg*Math.PI)/180;
        const ux=Math.cos(rad),uy=Math.sin(rad);
        const exit=rayExitDistance(anchorPoly,anchorCx,anchorCy,ux,uy);
        const halfExtent=Math.abs(ux)*(lw/2)+Math.abs(uy)*(lh/2);
        const dist=exit+gap+halfExtent*0.72;
        candidates.push({
          cx:anchorCx+ux*dist,
          cy:anchorCy+uy*dist,
          ring:gap,
        });
      }
    }

    let best=null;
    for(const cand of candidates){
      const rect={
        left:cand.cx-lw/2,right:cand.cx+lw/2,
        top:cand.cy-lh/2,bottom:cand.cy+lh/2,
        width:lw,height:lh,
      };
      let score=0;
      let nodeHits=0,edgeHits=0,cloudHits=0,labelHits=0;
      for(const nb of nodeBoxes){
        if(rectsOverlap(rect,nb,3)){
          nodeHits+=1;
          score+=120000+rectOverlapArea(rect,nb,3)*60;
        }
      }
      for(const seg of edgeSegments){
        if(segmentIntersectsRect(seg.a,seg.b,rect,5)){
          edgeHits+=1;
          score+=100000;
        }else{
          const dist=segmentDistanceToRect(seg.a,seg.b,rect);
          if(dist<14)score+=(14-dist)*120;
        }
      }
      const rectPoly=rectToPolygon(rect);
      let ownCloudHit=0;
      if(!isSoft&&polygonsOverlap(rectPoly,cloud.collisionPolygon,5)){
        ownCloudHit=1;
        score+=50000;
      }
      for(const other of clouds){
        if(other===cloud)continue;
        const otherPoly=isSoft?clusterByCloud.get(other).poly:other.collisionPolygon;
        if(polygonsOverlap(rectPoly,otherPoly,4)){
          cloudHits+=1;
          score+=70000;
        }
      }
      for(const placed of placedRects){
        if(rectsOverlap(rect,placed,4)){
          labelHits+=1;
          score+=120000+rectOverlapArea(rect,placed,4)*60;
        }
      }
      // Prefer exterior side away from global graph center (where cross-machine edges live),
      // and prefer top/bottom crowns over side wings to keep horizontal aspect compact.
      const vx=cand.cx-anchorCx,vy=cand.cy-anchorCy;
      const vLen=Math.hypot(vx,vy)||1;
      const ux=vx/vLen,uy=vy/vLen;
      const outward=ux*dirOut.x+uy*dirOut.y;
      score-=outward*28;
      score+=Math.abs(ux)*22;
      // Gentle top bias for natural reading, and stay close to own cluster
      if(uy<-0.3)score-=6;
      score+=cand.ring*1.6;
      if(!best||score<best.score){
        best={
          score,rect,cx:cand.cx,cy:cand.cy,
          collisions:{nodeHits,edgeHits,cloudHits,labelHits,ownCloudHit},
        };
      }
    }
    placedRects.push(best.rect);
    cloud.label={
      x:best.rect.left,
      y:best.rect.top,
      cx:best.cx,
      cy:best.cy,
      width:lw,
      height:lh,
      text:cloud.labelText,
      statusHint:cloud.statusHint,
      collisions:best.collisions,
      ariaLabel:`${cloud.machineName}, ${cloud.isLocal?'this machine':'remote machine'}`+
        `${cloud.statusHint?`, ${cloud.statusHint}`:''}, ${cloud.nodeKeys.length} agents`,
    };
  }
  return clouds;
}

/* ── Deterministic Cluster Physics Engine ──
   - Same-machine agents attract (cluster cohesion).
   - Different-machine clouds repel (inter-cluster repulsion) so clouds never overlap.
   - Delivered Mail edges gently orient connected nodes toward facing sides.
   - Final SAT polish guarantees strict separation between every pair of clouds. */
function solvePeerNetworkPhysics(model,options={}){
  const compact=Boolean(options.compact);
  const targetWidth=Math.max(220,Number(options.width)||280);
  const targetHeight=Math.max(160,Number(options.height)||200);
  const nodeScale=Number(options.nodeScale)||1;
  const metrics={
    portraitRadius:12*nodeScale,
    nodeAbove:Math.ceil((options.nodeAbove||18)*nodeScale),
    captionTop:Math.ceil((options.captionTop||15)*nodeScale),
    captionHeight:options.captionHeight||20,
    captionWidth:options.captionWidth||60,
  };
  const cloudStyle=validPeerCloudStyle(options.cloudStyle);
  const hullPad=compact?9:11;
  const clusterGap=compact?14:18;

  const machines=model.machines;
  if(!machines.length){
    return {
      width:targetWidth,height:targetHeight,nodes:new Map(),clouds:[],
      edges:model.edges,edgeRoutes:new Map(),mode:'network',cloudStyle,metrics,
      physicsMetrics:{intraMachineMeanDist:0,interMachineMinCentroidDist:0,minCloudGap:Infinity,minNodeClusterGap:Infinity},
    };
  }

  // Deterministic macro seeding adapted to viewport aspect ratio and visible agent counts.
  const aspect=targetWidth/targetHeight;
  const portrait=compact||aspect<1.05;
  const memberCountOf=m=>(model.agentsByMachine.get(m.id)||[]).length;
  const weightOf=m=>{
    const n=memberCountOf(m);
    return n>0?Math.max(1,Math.sqrt(n)):0.55;
  };
  const estRadiusOf=m=>{
    const n=memberCountOf(m);
    if(!n)return portrait?22:26;
    if(n===1)return portrait?24:28;
    return Math.min(portrait?86:104,20+Math.sqrt(n)*(portrait?20:24));
  };
  const seedCenters=new Map();
  if(machines.length===1){
    seedCenters.set(machines[0].id,{x:0,y:0});
  }else if(machines.length===2){
    const w0=weightOf(machines[0]),w1=weightOf(machines[1]);
    const wSum=w0+w1;
    const sep=estRadiusOf(machines[0])+estRadiusOf(machines[1])+clusterGap+4;
    const c0=-sep*(w1/wSum);
    const c1=sep*(w0/wSum);
    seedCenters.set(machines[0].id,portrait?{x:0,y:c0}:{x:c0,y:0});
    seedCenters.set(machines[1].id,portrait?{x:0,y:c1}:{x:c1,y:0});
  }else{
    const weights=machines.map(weightOf);
    const wSum=weights.reduce((s,w)=>s+w,0)||1;
    const avgEstR=machines.reduce((s,m)=>s+estRadiusOf(m),0)/machines.length;
    const ringDist=Math.max(portrait?62:70,avgEstR*1.32+clusterGap*0.65);
    const macroRx=ringDist*(portrait?0.92:1.18);
    const macroRy=ringDist*(portrait?1.12:0.84);
    let angleCursor=-Math.PI/2;
    machines.forEach((machine,idx)=>{
      const slice=(weights[idx]/wSum)*2*Math.PI;
      const angle=idx===0?-Math.PI/2:(angleCursor+slice/2);
      if(idx===0)angleCursor=-Math.PI/2+slice/2;
      else angleCursor+=slice;
      seedCenters.set(machine.id,{
        x:Math.cos(angle)*macroRx,
        y:Math.sin(angle)*macroRy,
      });
    });
  }

  // Orient each machine's initial local ring toward cross-machine Mail partners
  // so delivered edges emerge cleanly from facing edges without cutting across siblings.
  const partnerDirs=new Map();
  for(const edge of model.edges){
    if(!edge.crossMachine)continue;
    const a=model.agentByKey.get(edge.a),b=model.agentByKey.get(edge.b);
    if(!a||!b)continue;
    const ca=seedCenters.get(a.machine_id),cb=seedCenters.get(b.machine_id);
    if(!ca||!cb)continue;
    const addDir=(key,dx,dy)=>{
      const len=Math.hypot(dx,dy)||1;
      const cur=partnerDirs.get(key)||{x:0,y:0,n:0};
      cur.x+=dx/len;cur.y+=dy/len;cur.n+=1;
      partnerDirs.set(key,cur);
    };
    addDir(a.party_key,cb.x-ca.x,cb.y-ca.y);
    addDir(b.party_key,ca.x-cb.x,ca.y-cb.y);
  }

  const bodies=[];
  const bodyByKey=new Map();
  machines.forEach((machine,mIdx)=>{
    const members=model.agentsByMachine.get(machine.id)||[];
    const sc=seedCenters.get(machine.id);
    const localR=members.length<=1?0:28+members.length*5;
    const outAngle=Math.atan2(sc.y,sc.x);
    const ranked=members.map(agent=>{
      const dir=partnerDirs.get(agent.party_key);
      const prefAngle=dir&&Math.hypot(dir.x,dir.y)>1e-3
        ?Math.atan2(dir.y,dir.x)
        :outAngle;
      return {agent,prefAngle,hasPartner:Boolean(dir)};
    }).sort((a,b)=>a.prefAngle-b.prefAngle||a.agent.party_key.localeCompare(b.agent.party_key));
    const slotCount=ranked.length;
    const baseAngle=ranked.find(r=>r.hasPartner)?.prefAngle??(-Math.PI/2+mIdx*0.35);
    ranked.forEach(({agent,prefAngle,hasPartner},aIdx)=>{
      const slotAngle=slotCount<=1?0:baseAngle+(aIdx*2*Math.PI)/slotCount;
      const angle=hasPartner&&slotCount>1
        ?prefAngle*0.45+slotAngle*0.55
        :slotAngle;
      const measuredW=options.captionWidths&&options.captionWidths.get(agent.party_key);
      const cw=Math.min(compact?76:90,Math.max(46,measuredW||estimateTextWidth(agent.name,9)+8));
      const body={
        key:agent.party_key,
        agent,
        machine,
        machineId:machine.id,
        x:sc.x+Math.cos(angle)*localR,
        y:sc.y+Math.sin(angle)*localR,
        vx:0,vy:0,fx:0,fy:0,
        captionWidth:cw,
        hw:Math.max(metrics.portraitRadius+4,cw/2+2),
        hh:(metrics.nodeAbove+metrics.captionTop+metrics.captionHeight)/2+2,
      };
      bodies.push(body);
      bodyByKey.set(body.key,body);
    });
  });

  const bodiesByMachine=new Map(machines.map(m=>[m.id,[]]));
  for(const body of bodies)bodiesByMachine.get(body.machineId).push(body);
  const emptyCenters=new Map();
  for(const m of machines){
    if((bodiesByMachine.get(m.id)||[]).length===0){
      const sc=seedCenters.get(m.id)||{x:0,y:0};
      emptyCenters.set(m.id,{x:sc.x,y:sc.y});
    }
  }

  const STEPS=150;
  for(let step=0;step<STEPS;step++){
    const cool=1-(step/(STEPS*1.25));
    for(const b of bodies){b.fx=0;b.fy=0;}

    // Compute live cluster centroids and bounding radii
    const clusters=new Map();
    for(const m of machines){
      const list=bodiesByMachine.get(m.id)||[];
      if(!list.length){
        const anchor=emptyCenters.get(m.id)||{x:0,y:0};
        clusters.set(m.id,{cx:anchor.x,cy:anchor.y,r:46,list,anchor});
        continue;
      }
      let cx=0,cy=0;
      for(const b of list){cx+=b.x;cy+=b.y;}
      cx/=list.length;cy/=list.length;
      let maxR=22;
      for(const b of list){
        const r=Math.hypot(b.x-cx,b.y-cy)+Math.max(b.hw,b.hh);
        if(r>maxR)maxR=r;
      }
      clusters.set(m.id,{cx,cy,r:maxR,list,anchor:null});
    }

    // 1. Intra-machine cohesion (same-machine attraction)
    for(const m of machines){
      const c=clusters.get(m.id);
      for(const b of c.list){
        b.fx+=(c.cx-b.x)*0.095;
        b.fy+=(c.cy-b.y)*0.095;
      }
      for(let i=0;i<c.list.length;i++){
        for(let j=i+1;j<c.list.length;j++){
          const a=c.list[i],b=c.list[j];
          const dx=b.x-a.x,dy=b.y-a.y;
          const dist=Math.hypot(dx,dy)||1;
          const ideal=Math.max(a.hw+b.hw+8,a.hh+b.hh+8);
          if(dist>ideal){
            const pull=(dist-ideal)*0.022;
            const ux=dx/dist,uy=dy/dist;
            a.fx+=ux*pull;a.fy+=uy*pull;
            b.fx-=ux*pull;b.fy-=uy*pull;
          }
        }
      }
    }

    // 2. Pairwise node+caption collision avoidance & cross-machine node repulsion
    for(let i=0;i<bodies.length;i++){
      for(let j=i+1;j<bodies.length;j++){
        const a=bodies[i],b=bodies[j];
        let dx=b.x-a.x,dy=b.y-a.y;
        if(Math.abs(dx)<1e-3&&Math.abs(dy)<1e-3){
          const angle=((i*7+j*13)%16)*(Math.PI/8);
          dx=Math.cos(angle);dy=Math.sin(angle);
        }
        const sameMachine=a.machineId===b.machineId;
        const extraX=sameMachine?6:clusterGap*0.8;
        const extraY=sameMachine?6:clusterGap*0.8;
        const reqX=a.hw+b.hw+extraX;
        const reqY=a.hh+b.hh+extraY;
        const nx=dx/reqX,ny=dy/reqY;
        const nd=Math.hypot(nx,ny);
        if(nd<1){
          const overlap=1-nd;
          const dist=Math.hypot(dx,dy)||1;
          const strength=(sameMachine?20:32)*overlap;
          const ux=dx/dist,uy=dy/dist;
          a.fx-=ux*strength;a.fy-=uy*strength;
          b.fx+=ux*strength;b.fy+=uy*strength;
        }
      }
    }

    // 3. Inter-machine node-cluster repulsion (tight cluster separation)
    for(let i=0;i<machines.length;i++){
      for(let j=i+1;j<machines.length;j++){
        const cA=clusters.get(machines[i].id),cB=clusters.get(machines[j].id);
        let dx=cB.cx-cA.cx,dy=cB.cy-cA.cy;
        const dist=Math.hypot(dx,dy)||1;
        if(dist<1e-3){dx=1;dy=0;}
        const minSep=cA.r+cB.r+clusterGap;
        const ux=dx/dist,uy=dy/dist;
        let push=0;
        if(dist<minSep){
          push=(minSep-dist)*0.34;
        }else if(dist<minSep*1.35){
          push=(1-(dist-minSep)/(minSep*0.35))*2.4;
        }
        if(push>0){
          if(cA.list.length){for(const b of cA.list){b.fx-=ux*push;b.fy-=uy*push;}}
          else if(cA.anchor){cA.anchor.x-=ux*push*0.22;cA.anchor.y-=uy*push*0.22;}
          if(cB.list.length){for(const b of cB.list){b.fx+=ux*push;b.fy+=uy*push;}}
          else if(cB.anchor){cB.anchor.x+=ux*push*0.22;cB.anchor.y+=uy*push*0.22;}
        }
      }
    }

    // 4. Delivered Mail edge spring (gently faces connected nodes toward each other)
    for(const edge of model.edges){
      const a=bodyByKey.get(edge.a),b=bodyByKey.get(edge.b);
      if(!a||!b)continue;
      const dx=b.x-a.x,dy=b.y-a.y,dist=Math.hypot(dx,dy)||1;
      const ideal=edge.crossMachine?128:72;
      if(dist>ideal){
        const k=edge.crossMachine?0.015:0.032;
        const pull=Math.min(6,(dist-ideal)*k);
        const ux=dx/dist,uy=dy/dist;
        a.fx+=ux*pull;a.fy+=uy*pull;
        b.fx-=ux*pull;b.fy-=uy*pull;
      }
    }

    // 5. Gentle centering gravity to keep layout balanced
    for(const b of bodies){
      b.fx-=b.x*(portrait?0.014:0.01);
      b.fy-=b.y*(portrait?0.009:0.014);
    }
    for(const anchor of emptyCenters.values()){
      anchor.x-=anchor.x*(portrait?0.012:0.009);
      anchor.y-=anchor.y*(portrait?0.008:0.012);
    }

    // Integrate with damping & speed clamp
    for(const b of bodies){
      b.vx=(b.vx+b.fx*0.26)*0.76;
      b.vy=(b.vy+b.fy*0.26)*0.76;
      const spd=Math.hypot(b.vx,b.vy);
      const maxSpd=14*cool+1.2;
      if(spd>maxSpd){
        b.vx=(b.vx/spd)*maxSpd;
        b.vy=(b.vy/spd)*maxSpd;
      }
      b.x+=b.vx;
      b.y+=b.vy;
    }
  }

  // Final strict polish: resolve any residual node overlaps and guarantee
  // strictly positive SAT gap between every pair of machine clouds.
  for(let pass=0;pass<24;pass++){
    let moved=false;
    for(let i=0;i<bodies.length;i++){
      for(let j=i+1;j<bodies.length;j++){
        const a=bodies[i],b=bodies[j];
        const boxA=nodeFootprint(a,metrics),boxB=nodeFootprint(b,metrics);
        const ox=Math.min(boxA.right+6,boxB.right)-Math.max(boxA.left-6,boxB.left);
        const oy=Math.min(boxA.bottom+5,boxB.bottom)-Math.max(boxA.top-5,boxB.top);
        if(ox>0&&oy>0){
          moved=true;
          if(ox<oy){
            const s=a.x<=b.x?-1:1;
            const shift=ox/2+1;
            a.x+=s*shift;b.x-=s*shift;
          }else{
            const s=a.y<=b.y?-1:1;
            const shift=oy/2+1;
            a.y+=s*shift;b.y-=s*shift;
          }
        }
      }
    }
    separateNodeClusters(machines,bodiesByMachine,metrics,clusterGap,emptyCenters);
    if(!moved)break;
  }

  return finalizePeerLayout(model,bodies,bodiesByMachine,cloudStyle,'network',metrics,hullPad,{...options,emptyCenters});
}

/* ── Structured Hierarchy Layout (Desktop Orrery or Phone Hierarchy mode) ── */
function solvePeerHierarchyLayout(model,options={}){
  const compact=Boolean(options.compact);
  const targetWidth=Math.max(220,Number(options.width)||280);
  const targetHeight=Math.max(160,Number(options.height)||200);
  const nodeScale=Number(options.nodeScale)||1;
  const metrics={
    portraitRadius:12*nodeScale,
    nodeAbove:Math.ceil((options.nodeAbove||18)*nodeScale),
    captionTop:Math.ceil((options.captionTop||15)*nodeScale),
    captionHeight:options.captionHeight||20,
    captionWidth:options.captionWidth||60,
  };
  const cloudStyle=validPeerCloudStyle(options.cloudStyle);
  const hullPad=compact?9:11;
  const machines=model.machines;
  if(!machines.length){
    return {
      width:targetWidth,height:targetHeight,nodes:new Map(),clouds:[],
      edges:model.edges,edgeRoutes:new Map(),mode:'hierarchy',cloudStyle,metrics,
      physicsMetrics:{intraMachineMeanDist:0,interMachineMinCentroidDist:0,minCloudGap:Infinity,minNodeClusterGap:Infinity},
    };
  }

  const bodies=[];
  const bodiesByMachine=new Map(machines.map(m=>[m.id,[]]));
  const emptyCenters=new Map();
  const spawnParentByKey=new Map();
  for(const edge of model.edges||[]){
    if(edge.isSpawn&&edge.parentKey&&edge.childKey){
      spawnParentByKey.set(edge.childKey,edge.parentKey);
    }
  }
  const machineBlocks=[];
  for(const machine of machines){
    const rawMembers=model.agentsByMachine.get(machine.id)||[];
    if(!rawMembers.length){
      machineBlocks.push({machine,localBodies:[],width:96,height:66});
      continue;
    }
    const memberSet=new Set(rawMembers.map(a=>a.party_key));
    const depthOf=key=>{
      let d=0,cur=key;
      const seen=new Set([cur]);
      while(spawnParentByKey.has(cur)){
        const p=spawnParentByKey.get(cur);
        if(!memberSet.has(p)||seen.has(p))break;
        seen.add(p);cur=p;d+=1;
      }
      return d;
    };
    const members=rawMembers.slice().sort((a,b)=>depthOf(a.party_key)-depthOf(b.party_key)||
      String(a.name||'').localeCompare(String(b.name||''))||
      String(a.party_key||'').localeCompare(String(b.party_key||'')));
    const cols=compact?Math.min(2,members.length):Math.min(3,members.length);
    let maxW=metrics.captionWidth;
    const widths=members.map(agent=>{
      const measuredW=options.captionWidths&&options.captionWidths.get(agent.party_key);
      const cw=Math.min(compact?78:92,Math.max(48,measuredW||estimateTextWidth(agent.name,9)+8));
      if(cw>maxW)maxW=cw;
      return cw;
    });
    const pitchX=maxW+16;
    const pitchY=metrics.nodeAbove+metrics.captionTop+metrics.captionHeight+14;
    const rows=Math.ceil(members.length/Math.max(1,cols));
    const localBodies=members.map((agent,idx)=>{
      const row=Math.floor(idx/cols);
      const col=idx%cols;
      const inRow=row===rows-1?(members.length-row*cols):cols;
      const x=(col-(inRow-1)/2)*pitchX;
      const y=(row-(rows-1)/2)*pitchY;
      return {
        key:agent.party_key,agent,machine,machineId:machine.id,
        x,y,captionWidth:widths[idx],
      };
    });
    const blockW=Math.max(1,cols)*pitchX+(compact?6:8);
    const blockH=Math.max(1,rows)*pitchY+(compact?6:8);
    machineBlocks.push({machine,localBodies,width:blockW,height:blockH});
  }

  const tierGapY=compact?20:24;
  const tierGapX=compact?16:20;
  if(machineBlocks.length<=2){
    let cursorY=0;
    for(const block of machineBlocks){
      const cy=cursorY+block.height/2;
      if(!block.localBodies.length){
        emptyCenters.set(block.machine.id,{x:0,y:cy});
      }else{
        for(const b of block.localBodies){
          b.y+=cy;
          bodies.push(b);
          bodiesByMachine.get(block.machine.id).push(b);
        }
      }
      cursorY+=block.height+tierGapY;
    }
  }else{
    // Local machine centered on tier 0; remote machines in structured tiers below.
    const [topBlock,...rest]=machineBlocks;
    if(!topBlock.localBodies.length){
      emptyCenters.set(topBlock.machine.id,{x:0,y:0});
    }else{
      for(const b of topBlock.localBodies){
        bodies.push(b);
        bodiesByMachine.get(topBlock.machine.id).push(b);
      }
    }
    const perRow=2;
    let cursorY=topBlock.height/2+tierGapY;
    for(let i=0;i<rest.length;i+=perRow){
      const slice=rest.slice(i,i+perRow);
      const rowH=Math.max(...slice.map(s=>s.height));
      const totalW=slice.reduce((sum,s)=>sum+s.width,0)+tierGapX*(slice.length-1);
      let cursorX=-totalW/2;
      const cy=cursorY+rowH/2;
      for(const block of slice){
        const cx=cursorX+block.width/2;
        if(!block.localBodies.length){
          emptyCenters.set(block.machine.id,{x:cx,y:cy});
        }else{
          for(const b of block.localBodies){
            b.x+=cx;b.y+=cy;
            bodies.push(b);
            bodiesByMachine.get(block.machine.id).push(b);
          }
        }
        cursorX+=block.width+tierGapX;
      }
      cursorY+=rowH+tierGapY;
    }
  }

  return finalizePeerLayout(model,bodies,bodiesByMachine,cloudStyle,'hierarchy',metrics,hullPad,{...options,emptyCenters});
}

function separateCloudPolygons(machines,bodiesByMachine,cloudStyle,metrics,hullPad,minMargin,emptyCenters=null){
  for(let pass=0;pass<24;pass++){
    let moved=false;
    const testClouds=machines.map(m=>computeMachineCloud(
      m,bodiesByMachine.get(m.id),cloudStyle,{metrics,hullPad,emptyCenter:emptyCenters&&emptyCenters.get(m.id)}));
    for(let i=0;i<testClouds.length;i++){
      for(let j=i+1;j<testClouds.length;j++){
        const cA=testClouds[i],cB=testClouds[j];
        const gap=convexPolygonGap(cA.collisionPolygon,cB.collisionPolygon);
        if(gap<minMargin){
          moved=true;
          let dx=cB.center.x-cA.center.x,dy=cB.center.y-cA.center.y;
          const d=Math.hypot(dx,dy)||1;
          if(d<1e-3){dx=1;dy=0;}
          const push=(minMargin-gap)/2+2.5;
          const ux=dx/d,uy=dy/d;
          const listA=bodiesByMachine.get(cA.machineId)||[];
          const listB=bodiesByMachine.get(cB.machineId)||[];
          if(listA.length){for(const b of listA){b.x-=ux*push;b.y-=uy*push;}}
          else if(emptyCenters&&emptyCenters.has(cA.machineId)){const a=emptyCenters.get(cA.machineId);a.x-=ux*push;a.y-=uy*push;}
          if(listB.length){for(const b of listB){b.x+=ux*push;b.y+=uy*push;}}
          else if(emptyCenters&&emptyCenters.has(cB.machineId)){const b=emptyCenters.get(cB.machineId);b.x+=ux*push;b.y+=uy*push;}
        }
      }
    }
    if(!moved)break;
  }
}

function finalizePeerLayout(model,bodies,bodiesByMachine,cloudStyle,mode,metrics,hullPad,options){
  const emptyCenters=options&&options.emptyCenters?options.emptyCenters:null;
  const hasRemoteAgents=Array.isArray(model.agents)&&model.agents.some(a=>a&&a.isLocal===false);
  const suppressClouds=!hasRemoteAgents&&model.machines.every(m=>m&&m.isLocal);
  const clusterSepMargin=options.compact?14:18;
  if(!suppressClouds){
    separateNodeClusters(model.machines,bodiesByMachine,metrics,clusterSepMargin,emptyCenters);
  }
  const nodesByKey=new Map(bodies.map(b=>[b.key,b]));
  const clouds=suppressClouds
    ?[]
    :model.machines.map(machine=>computeMachineCloud(
      machine,bodiesByMachine.get(machine.id)||[],cloudStyle,{metrics,hullPad,emptyCenter:emptyCenters&&emptyCenters.get(machine.id)}));
  if(clouds.length){
    placeCloudLabels(clouds,nodesByKey,model.edges,{
      metrics,
      labelFontSize:options.compact?9.5:9.5,
      measureLabel:options.measureLabel,
    });
  }

  // Compute node-only scene bounds (node footprints + captions + cloud pill labels).
  // Cloud hull polygons and feather clearance are intentionally excluded so Soft Nebula
  // clouds may bleed past the frame edges without shrinking node size.
  let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
  const includeRect=(r,pad=0)=>{
    if(r.left-pad<minX)minX=r.left-pad;
    if(r.top-pad<minY)minY=r.top-pad;
    if(r.right+pad>maxX)maxX=r.right+pad;
    if(r.bottom+pad>maxY)maxY=r.bottom+pad;
  };
  const basePad=options.compact?8:10;
  const nodePad=options.compact?6:8;
  const labelPad=options.compact?3:4;
  for(const b of bodies)includeRect(nodeFootprint(b,metrics),nodePad);
  for(const c of clouds){
    if(c.label){
      includeRect({
        left:c.label.x,top:c.label.y,
        right:c.label.x+c.label.width,bottom:c.label.y+c.label.height,
      },labelPad);
    }
  }
  if(!Number.isFinite(minX)){minX=0;minY=0;maxX=120;maxY=90;}
  const contentW=Math.max(120+basePad*2,maxX-minX);
  const contentH=Math.max(90+basePad*2,maxY-minY);
  const targetW=Math.max(220,Number(options.width)||280);
  const targetH=Math.max(160,Number(options.height)||200);
  // Fit content cleanly while gently matching container aspect ratio so nothing looks squashed.
  const baseW=contentW;
  const baseH=contentH;
  const targetAspect=targetW/targetH;
  const contentAspect=baseW/baseH;
  let sceneW=baseW,sceneH=baseH;
  if(contentAspect<targetAspect*0.85){
    sceneW=Math.min(baseW*1.35,baseH*targetAspect);
  }else if(contentAspect>targetAspect*1.25){
    sceneH=Math.min(baseH*1.35,baseW/targetAspect);
  }
  const shiftX=(sceneW-(maxX-minX))/2-minX;
  const shiftY=(sceneH-(maxY-minY))/2-minY;

  for(const b of bodies){b.x+=shiftX;b.y+=shiftY;}
  const shiftedNodes=new Map(bodies.map(b=>[b.key,b]));
  const shiftedClouds=clouds.map(c=>shiftCloud(c,shiftX,shiftY));

  // Diagnostic metrics (cohesion vs separation)
  let intraSum=0,intraCount=0;
  for(const m of model.machines){
    const list=bodiesByMachine.get(m.id)||[];
    for(let i=0;i<list.length;i++){
      for(let j=i+1;j<list.length;j++){
        intraSum+=Math.hypot(list[i].x-list[j].x,list[i].y-list[j].y);
        intraCount+=1;
      }
    }
  }
  let minCentroidDist=Infinity,minCloudGap=Infinity,minNodeClusterGap=Infinity;
  const shiftedClusters=shiftedClouds.map(c=>clusterCollisionPolygon(
    (c.nodeKeys||[]).map(k=>shiftedNodes.get(k)).filter(Boolean),
    metrics,
    c.center
  ));
  for(let i=0;i<shiftedClouds.length;i++){
    for(let j=i+1;j<shiftedClouds.length;j++){
      const cA=shiftedClouds[i],cB=shiftedClouds[j];
      const cd=Math.hypot(cA.centroid.x-cB.centroid.x,cA.centroid.y-cB.centroid.y);
      if(cd<minCentroidDist)minCentroidDist=cd;
      const gap=convexPolygonGap(cA.collisionPolygon,cB.collisionPolygon);
      if(gap<minCloudGap)minCloudGap=gap;
      const cGap=convexPolygonGap(shiftedClusters[i],shiftedClusters[j]);
      if(cGap<minNodeClusterGap)minNodeClusterGap=cGap;
    }
  }

  const finalW=Math.ceil(sceneW);
  const finalH=Math.ceil(sceneH);
  const edgeRoutes=new Map();

  return {
    width:finalW,
    height:finalH,
    nodes:shiftedNodes,
    clouds:shiftedClouds,
    edges:model.edges,
    edgeRoutes,
    collidingNames:model.collidingNames,
    machineStats:model.machineStats,
    deliveredMessageCount:model.deliveredMessageCount,
    mode,
    cloudStyle,
    metrics,
    physicsMetrics:{
      intraMachineMeanDist:intraCount?intraSum/intraCount:0,
      interMachineMinCentroidDist:Number.isFinite(minCentroidDist)?minCentroidDist:0,
      minCloudGap:Number.isFinite(minCloudGap)?minCloudGap:Infinity,
      minNodeClusterGap:Number.isFinite(minNodeClusterGap)?minNodeClusterGap:Infinity,
    },
  };
}
function evalQuadraticBezier(p0,ctrl,p1,t){
  const mt=1-t;
  return {
    x:mt*mt*p0.x+2*mt*t*ctrl.x+t*t*p1.x,
    y:mt*mt*p0.y+2*mt*t*ctrl.y+t*t*p1.y,
  };
}
function trimmedQuadPath(p0,ctrl,p1,radius=0){
  const dist0=Math.hypot(p1.x-p0.x,p1.y-p0.y);
  if(dist0<1e-6)return '';
  const r=Math.max(0,Number(radius)||0);
  let t0=0,t1=1;
  if(r>0){
    let lo=0,hi=0.48;
    for(let i=0;i<14;i++){
      const mid=(lo+hi)/2;
      const pt=evalQuadraticBezier(p0,ctrl,p1,mid);
      if(Math.hypot(pt.x-p0.x,pt.y-p0.y)<r)lo=mid;
      else hi=mid;
    }
    t0=hi;
    lo=0.52;hi=1;
    for(let i=0;i<14;i++){
      const mid=(lo+hi)/2;
      const pt=evalQuadraticBezier(p0,ctrl,p1,mid);
      if(Math.hypot(pt.x-p1.x,pt.y-p1.y)<r)hi=mid;
      else lo=mid;
    }
    t1=lo;
  }
  if(t1<=t0+1e-4)return '';
  const lerp=(a,b,t)=>({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t});
  const a0=lerp(p0,ctrl,t0);
  const a1=lerp(ctrl,p1,t0);
  const s0=lerp(a0,a1,t0);
  const u=(t1-t0)/Math.max(1e-6,1-t0);
  const b0=lerp(s0,a1,u);
  const b1=lerp(a1,p1,u);
  const s1=lerp(b0,b1,u);
  const fmt=v=>Number(v.toFixed(2));
  return `M ${fmt(s0.x)} ${fmt(s0.y)} Q ${fmt(b0.x)} ${fmt(b0.y)} ${fmt(s1.x)} ${fmt(s1.y)}`;
}
/* Route collinear / occluded edges in Hierarchy mode with a gentle quadratic
   bow so non-adjacent edges in the same column or row never overlap adjacent
   straight edges or pass through intermediate node portraits. */
function computePeerHierarchyEdgeRoutes(nodesByKey,clouds,edges,width,height,metrics){
  const routes=new Map();
  if(!nodesByKey||!edges||!edges.length)return routes;
  const allNodes=[...nodesByKey.values()];
  const cloudByMachine=new Map((clouds||[]).map(c=>[c.machineId,c]));
  const labelRects=(clouds||[]).filter(c=>c.label).map(c=>({
    left:c.label.x,top:c.label.y,
    right:c.label.x+c.label.width,bottom:c.label.y+c.label.height,
  }));
  const nodeScale=metrics&&metrics.portraitRadius?metrics.portraitRadius/12:1;
  const radius=Math.max(15,17*nodeScale);
  const clearance=Math.max(radius+4,21);
  const colTol=Math.max(12,radius*0.75);
  const rowPitch=metrics
    ?(metrics.nodeAbove+metrics.captionTop+metrics.captionHeight+14)
    :66;
  const usedCurves=[];

  for(const edge of edges){
    const from=nodesByKey.get(edge.a),to=nodesByKey.get(edge.b);
    if(!from||!to)continue;
    const dx=to.x-from.x,dy=to.y-from.y,dist=Math.hypot(dx,dy);
    if(dist<1e-3)continue;

    const intervening=[];
    for(const other of allNodes){
      if(other.key===from.key||other.key===to.key)continue;
      const t=((other.x-from.x)*dx+(other.y-from.y)*dy)/(dist*dist);
      if(t<=0.05||t>=0.95)continue;
      const perp=Math.abs((other.x-from.x)*dy-(other.y-from.y)*dx)/dist;
      if(perp<clearance)intervening.push(other);
    }
    const isSameColumn=Math.abs(dx)<=colTol;
    const spansMultipleRows=isSameColumn&&Math.abs(dy)>rowPitch*1.35;
    if(!intervening.length&&!spansMultipleRows)continue;

    const flip=dy<0||(dy===0&&dx<0);
    const ux=(flip?-dx:dx)/dist,uy=(flip?-dy:dy)/dist;
    const nx=-uy,ny=ux;
    const midX=(from.x+to.x)/2,midY=(from.y+to.y)/2;
    const ownCloud=from.machineId===to.machineId?cloudByMachine.get(from.machineId):null;
    const isHorizontal=Math.abs(dy)<=colTol;

    const candidatePeaks=[
      Math.max(24,radius+9),
      Math.max(32,radius+16),
      Math.max(40,radius+24),
    ];
    let best=null;
    for(const peak of candidatePeaks){
      for(const side of [1,-1]){
        const ctrl={
          x:midX+nx*side*(peak*2),
          y:midY+ny*side*(peak*2),
        };
        const samples=Array.from({length:17},(_,i)=>evalQuadraticBezier(from,ctrl,to,i/16));
        const apex=samples[8];
        let score=peak*4;

        let nodeHits=0;
        for(const other of allNodes){
          if(other.key===from.key||other.key===to.key)continue;
          let minSq=Infinity;
          for(let i=1;i<samples.length;i++){
            const dSq=pointToSegmentDistSq(other.x,other.y,samples[i-1].x,samples[i-1].y,samples[i].x,samples[i].y);
            if(dSq<minSq)minSq=dSq;
          }
          const minD=Math.sqrt(minSq);
          if(minD<radius+3){
            nodeHits+=1;
            score+=100000+(radius+3-minD)*1000;
          }else if(minD<radius+7){
            score+=(radius+7-minD)*40;
          }
        }

        let oob=0;
        for(const pt of samples){
          if(pt.x<4)oob+=4-pt.x;
          else if(pt.x>width-4)oob+=pt.x-(width-4);
          if(pt.y<4)oob+=4-pt.y;
          else if(pt.y>height-4)oob+=pt.y-(height-4);
        }
        if(oob>0)score+=50000+oob*500;

        for(const lr of labelRects){
          for(let i=1;i<samples.length;i++){
            if(segmentIntersectsRect(samples[i-1],samples[i],lr,2)){
              score+=20000;
              break;
            }
          }
        }

        if(ownCloud){
          const bb=ownCloud.bbox;
          let cloudOvershoot=0;
          for(const pt of samples){
            if(pt.x<bb.left+2)cloudOvershoot+=(bb.left+2)-pt.x;
            else if(pt.x>bb.right-2)cloudOvershoot+=pt.x-(bb.right-2);
            if(pt.y<bb.top+2)cloudOvershoot+=(bb.top+2)-pt.y;
            else if(pt.y>bb.bottom-2)cloudOvershoot+=pt.y-(bb.bottom-2);
          }
          if(cloudOvershoot>0)score+=2500+cloudOvershoot*40;
          if(isSameColumn){
            const distMidToCenter=Math.abs(midX-ownCloud.center.x);
            const distApexToCenter=Math.abs(apex.x-ownCloud.center.x);
            if(distMidToCenter>4&&distApexToCenter<distMidToCenter)score-=28;
          }else if(isHorizontal&&apex.y<midY){
            score-=28;
          }
        }

        for(const prev of usedCurves){
          let minCurveDist=Infinity;
          for(let i=3;i<samples.length-3;i++){
            const pt=samples[i];
            for(let j=3;j<prev.samples.length-3;j++){
              const d=Math.hypot(pt.x-prev.samples[j].x,pt.y-prev.samples[j].y);
              if(d<minCurveDist)minCurveDist=d;
            }
          }
          if(minCurveDist<8)score+=6000+(8-minCurveDist)*300;
        }

        if(!best||score<best.score){
          best={score,ctrl,apex,peak,side,nodeHits,samples};
        }
      }
    }
    if(best){
      usedCurves.push({apex:best.apex,ctrl:best.ctrl,samples:best.samples});
      routes.set(edge.key,{
        curved:true,
        ctrl:best.ctrl,
        apex:best.apex,
        peak:best.peak,
        side:best.side,
        d:trimmedQuadPath(from,best.ctrl,to,radius),
      });
    }
  }
  return routes;
}
function shiftCloud(cloud,dx,dy){
  const shiftPts=pts=>pts.map(p=>({x:p.x+dx,y:p.y+dy}));
  const hull=shiftPts(cloud.hull);
  const collisionPolygon=shiftPts(cloud.collisionPolygon);
  const outerSegments=cloud.outerSegments?shiftCubicSegments(cloud.outerSegments,dx,dy):null;
  const innerSegments=cloud.innerSegments?shiftCubicSegments(cloud.innerSegments,dx,dy):null;
  const innerHull=outerSegments?null:offsetConvexPolygon(hull,-6.5);
  return {
    ...cloud,
    centroid:{x:cloud.centroid.x+dx,y:cloud.centroid.y+dy},
    center:{x:cloud.center.x+dx,y:cloud.center.y+dy},
    bbox:{
      left:cloud.bbox.left+dx,top:cloud.bbox.top+dy,
      right:cloud.bbox.right+dx,bottom:cloud.bbox.bottom+dy,
      width:cloud.bbox.width,height:cloud.bbox.height,
    },
    hull,
    collisionPolygon,
    outerSegments,
    innerSegments,
    pathD:outerSegments?segmentsToSvgPath(outerSegments):smoothClosedHullPath(hull),
    innerPathD:outerSegments
      ?(innerSegments?segmentsToSvgPath(innerSegments):'')
      :smoothClosedHullPath(innerHull),
    ellipse:{...cloud.ellipse,cx:cloud.ellipse.cx+dx,cy:cloud.ellipse.cy+dy},
    innerEllipse:{...cloud.innerEllipse,cx:cloud.innerEllipse.cx+dx,cy:cloud.innerEllipse.cy+dy},
    bandRect:{...cloud.bandRect,x:cloud.bandRect.x+dx,y:cloud.bandRect.y+dy},
    label:cloud.label?{
      ...cloud.label,
      x:cloud.label.x+dx,y:cloud.label.y+dy,
      cx:cloud.label.cx+dx,cy:cloud.label.cy+dy,
    }:null,
  };
}

function layoutPeerMiniGraph(snapshot,prefs,dimensions,fixture){
  const activePrefs=prefs||{};
  const dims=dimensions||{};
  const model=buildPeerGraphModel(snapshot,fixture);
  const compact=Boolean(dims.compact);
  const requestedMode=compact
    ?validPeerPhoneMode(activePrefs.phoneGraph)
    :(dims.mode==='hierarchy'||dims.mode==='orrery'?'hierarchy':'network');
  const opts={
    width:dims.width||280,
    height:dims.height||200,
    compact,
    cloudStyle:validPeerCloudStyle(activePrefs.cloudStyle),
    nodeScale:dims.nodeScale||1,
    nodeAbove:dims.nodeAbove||18,
    captionTop:dims.captionTop||15,
    captionHeight:dims.captionHeight||20,
    captionWidth:dims.captionWidth||60,
    captionWidths:dims.captionWidths||null,
    measureLabel:dims.measureLabel||null,
  };
  return requestedMode==='hierarchy'
    ?solvePeerHierarchyLayout(model,opts)
    :solvePeerNetworkPhysics(model,opts);
}

const peerGraph=Object.freeze({
  LOCAL_MACHINE_ID:PEER_LOCAL_MACHINE_ID,
  CLOUD_STYLES:PEER_CLOUD_STYLES,
  PHONE_GRAPH_MODES:PEER_PHONE_MODES,
  PATTERN_DASH:PEER_PATTERN_DASH,
  localPartyKey:localPeerPartyKey,
  pairKey:peerPairKey,
  partyKeyOf:peerPartyKeyOf,
  countsInGraph:peerCountsInGraph,
  validCloudStyle:validPeerCloudStyle,
  validPhoneMode:validPeerPhoneMode,
  composePeerGraphSnapshot,
  filterPeerGraphByDepth,
  buildPeerGraphModel,
  computeMachineCloud,
  placeCloudLabels,
  solvePeerNetworkPhysics,
  solvePeerHierarchyLayout,
  computePeerHierarchyEdgeRoutes,
  trimmedQuadPath,
  layoutPeerMiniGraph,
  convexHull,
  smoothClosedHullPath,
  convexPolygonGap,
  pointInPolygon,
  polygonsOverlap,
  rectsOverlap,
  segmentIntersectsRect,
  nodeFootprint,
});

const api={animateComet,playRipple,paintCaption,createArrivals,MAX_COMETS,peerGraph};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
root.OrreryMailGraphEffects=api;
})(typeof window==='object'?window:globalThis);
