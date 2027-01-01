/* ORRERY Mail shows requests and replies by recipient or in time order.
   The transport has delivery metadata and thread IDs, but no task completion
   state. The rail shows whether a reply has arrived. */
(function(){
'use strict';
const OC=window.OC;
const mailEl=document.getElementById('mail');
const paneWindow=document.documentElement.classList.contains('pane-window');
let filterTrigger=document.querySelector('.goo-anchor');
const graph=document.getElementById('orrery');
const selectedGraph=document.getElementById('mailSelectedRoute');
if(!mailEl||!OC)return;

const byId=new Map(),groupsByName=new Map(),rowsByKey=new Map();
const requestedAgents=new Map();
const pairRemoteRequests=new Map();
const peerAvatars=new Map();
// The cached originals are detached, so updating visible clones misses them.
document.addEventListener('oc:portrait-style-changed',()=>peerAvatars.clear());
const motion=matchMedia('(prefers-reduced-motion: reduce)');
let activeFilter='',activePair=null,activePairParties=null,waitingOnly=false,filterRequest=0,clearedAgent='';
let attentionOnly=false,activePeerParty=null,lastPeerSignature='',lastPeerLocalMachine='',lastPeerData=null;
const confirmingPeers=new Set();
const peerActionNotices=new Map();
const peerMessages=new Map();
const peerPartyByName=new Map();
let peerAgentsCache=[];
let drawer=null,drawerMotion=null,drawerMotionTimer=0,replyRequest=0;
let paintedBody=null,observingPaths=false,pathPreview=null;
let hoveredRoute=null,focusedRoute=null;
const VIEW_KEY='oc-mail-view';
const GRAPH_KEY='oc-mini-mail-graph';
let manualGraphOpen=readGraphPreference();
let timeline=readTimelinePreference();
let seeded=false;

mailEl.classList.add('mailview-host');
mailEl.innerHTML='<div class="mailview-list"><div class="mailcards"></div></div>'+
  '<div class="mailfilters" id="mailFilters" role="group" aria-label="Filter agent mail" hidden></div>'+
  '<aside class="maildrawer" role="dialog" aria-label="Mail thread" hidden>'+
  '<div class="drawer-head"></div><div class="drawer-scroll">'+
  '<div class="drawer-body"></div><p class="mail-path-status" role="status" hidden></p>'+
  '<div class="thread-chain" hidden></div></div></aside>';
const listEl=mailEl.querySelector('.mailview-list');
const filterEl=mailEl.querySelector('.mailfilters');
document.querySelector('.mail-head')?.appendChild(filterEl);
const cardsEl=mailEl.querySelector('.mailcards');
const drawerEl=mailEl.querySelector('.maildrawer');
const drawerHead=drawerEl.querySelector('.drawer-head');
const drawerScroll=drawerEl.querySelector('.drawer-scroll');
const drawerBody=drawerEl.querySelector('.drawer-body');
const drawerPathStatus=drawerEl.querySelector('.mail-path-status');
const drawerChain=drawerEl.querySelector('.thread-chain');

const icons={
  arrow:'<path d="M4 12h15m-5-5 5 5-5 5"/>',
  open:'<path d="m9 6 6 6-6 6"/>',
  close:'<path d="m6 6 12 12M18 6 6 18"/>',
  thread:'<path d="M5 5v14h6M5 12h6"/><circle cx="14" cy="12" r="2"/><circle cx="14" cy="19" r="2"/>',
  group:'<circle cx="7" cy="6" r="2"/><circle cx="7" cy="15" r="2"/><path d="M12 6h7m-7 9h7m-7 4h5"/>',
  reverse:'<path d="M4 8h15m-4-4 4 4-4 4M20 16H5m4-4-4 4 4 4"/>',
};
function icon(name){
  return '<svg class="mail-icon" viewBox="0 0 24 24" aria-hidden="true">'+icons[name]+'</svg>';
}

const CONTROL_ICON={arrow:'back',open:'chevron-right',close:'close',thread:'back',reverse:'reboot'};
function control(action,label,symbol){
  return '<button class="oc-btn oc-btn--quiet oc-btn--s" type="button" data-action="'+action+'" title="'+label+'" aria-label="'+label+'">'+
    (OrreryIcons.markup(CONTROL_ICON[symbol]||'more')||'')+'</button>';
}
function text(value){return value==null?'':String(value);}
function E(value){return OC.esc(text(value));}
/* Same initials rule as the Orrery avatars (orrery_view.js). */
function initials(name){
  name=String(name).trim();
  const words=name.replace(/([A-Z])([A-Z][a-z])/g,'$1 $2')
    .replace(/([a-z0-9])([A-Z])/g,'$1 $2').match(/[A-Za-z0-9]+/g)||[];
  return words.length>=2?(words[0][0]+words[1][0]).toUpperCase()
    :Array.from(name).slice(0,2).join('').toUpperCase()||'??';
}
function highImportance(value){return value==='high'||value==='urgent';}
function threadKeyOf(value){return value==null||value===''?'':String(value);}

function normalizeRecipient(value){
  if(value==null)return null;
  const name=typeof value==='object'?text(value.name??value.recipient):text(value);
  if(!name)return null;
  const recipient={name,kind:text(value.kind)||'to'};
  if(typeof value!=='object')return recipient;
  for(const key of ['party','party_key','qualified_name','machine_id','machine_name',
    'machine_slug','machine_glyph','machine_glyph_id','machine_emoji','isLocal']){
    if(Object.hasOwn(value,key))recipient[key]=value[key];
  }
  return recipient;
}
function mergeRecipients(left,right){
  const merged=left.slice();
  for(const recipient of right){
    if(!merged.some(r=>r.name===recipient.name&&r.kind===recipient.kind&&
      text(r.party_key)===text(recipient.party_key)))merged.push(recipient);
  }
  return merged;
}
function normalizeMessage(raw){
  if(!raw||raw.id==null)return null;
  const recipients=(Array.isArray(raw.recipients)?raw.recipients:[]).map(normalizeRecipient).filter(Boolean);
  const flat=raw.recipient;
  const recipient=normalizeRecipient(flat==null||typeof flat==='object'?flat:{name:flat,kind:raw.kind});
  const senderParty=raw.sender_party&&typeof raw.sender_party==='object'?raw.sender_party:null;
  const synthetic=Boolean(raw.synthetic);
  return {
    id:raw.id,key:String(raw.id),ts:Number(raw.ts)||0,sender:text(raw.sender),
    recipients:mergeRecipients(recipients,recipient?[recipient]:[]),
    subject:text(raw.subject),excerpt:text(raw.excerpt),importance:text(raw.importance),
    thread:threadKeyOf(raw.thread_id),
    body_md:Object.hasOwn(raw,'body_md')?text(raw.body_md):null,
    senderParty,
    synthetic,
  };
}
function mergeMessage(next){
  const prior=byId.get(next.key);
  if(prior)next={
    ...prior,ts:next.ts||prior.ts,sender:next.sender||prior.sender,
    recipients:mergeRecipients(prior.recipients,next.recipients),
    subject:next.subject||prior.subject,excerpt:next.excerpt||prior.excerpt,
    importance:next.importance||prior.importance,thread:next.thread||prior.thread,
    body_md:next.body_md??prior.body_md,
    peer:next.peer??prior.peer,senderParty:next.senderParty??prior.senderParty,
    peerId:next.peerId??prior.peerId,
    synthetic:Boolean(next.synthetic||prior.synthetic),
  };
  byId.set(next.key,next);
  return next;
}
function chronological(a,b){
  return a.ts-b.ts||(Number(a.id)-Number(b.id))||a.key.localeCompare(b.key);
}
function recipientNames(message){
  return [...new Set(message.recipients.map(recipient=>recipient.name))];
}
function partyMatchesQualifiedName(party,name){
  const at=typeof name==='string'?name.indexOf('@'):-1;
  if(at<=0||at>=name.length-1||!party)return false;
  const base=name.slice(0,at),machine=name.slice(at+1).trim().toLowerCase();
  return text(party.name).replace(/@[^@\s]+$/,'')===base&&
    [party.machine_slug,party.peer_label,party.machine_name,party.machine_id,party.mail_instance_id]
      .some(value=>typeof value==='string'&&value.trim().toLowerCase()===machine);
}
function includesAgent(message,name){
  if(message.sender===name||message.recipients.some(r=>r.name===name))return true;
  return Boolean(partyMatchesQualifiedName(message.senderParty,name)||
    message.recipients.some(recipient=>partyMatchesQualifiedName(recipient,name)));
}
/* ── mail pair matching helpers ─────────────────────────────────────────
   A graph edge knows both party keys; a direct Mail record carries only the
   names it was addressed to (`Name@machine`). Resolve each endpoint by key
   first, then by its machine-qualified name, and never mix same-named agents
   from different machines. */
function pairText(value){return value==null?'':String(value);}
function pairValueKey(value){
  if(!value||typeof value!=='object')return '';
  if(value.party_key)return String(value.party_key);
  if(typeof value.key==='string'&&value.key)return value.key;
  const party=value.party&&typeof value.party==='object'?value.party:value;
  const instance=party.mail_instance_id!=null?party.mail_instance_id:value.machine_id;
  const agent=party.agent_id!=null?party.agent_id:(value.mail_agent_id!=null?value.mail_agent_id:'');
  if(instance==null||instance===''||agent==='')return '';
  return 'v1:'+String(instance)+':'+String(agent);
}
function pairPartyValue(party,key){
  let current=party;
  for(let depth=0;depth<3&&current&&typeof current==='object';depth++){
    const value=current[key];
    if(value!=null&&value!=='')return value;
    current=current.party&&typeof current.party==='object'?current.party:null;
  }
  return '';
}
function pairPartyBaseName(party){
  return pairText(pairPartyValue(party,'name')).trim().replace(/@[^@\s]+$/,'');
}
function pairPartyQualifiedNames(party){
  const names=new Set();
  if(!party||typeof party!=='object')return names;
  const base=pairPartyBaseName(party);
  if(!base)return names;
  const qualified=pairText(pairPartyValue(party,'qualified_name')).trim();
  if(qualified)names.add(qualified);
  for(const machine of [pairPartyValue(party,'machine_slug'),pairPartyValue(party,'machine_name')]){
    const suffix=pairText(machine).trim();
    if(suffix)names.add(base+'@'+suffix);
  }
  return names;
}
function pairNameMatchesParty(name,party,other){
  name=pairText(name).trim();
  if(!name||!party||typeof party!=='object')return false;
  if(pairPartyQualifiedNames(party).has(name))return true;
  // A qualified address belongs to exactly one machine; never fall back.
  if(name.indexOf('@')!==-1)return false;
  const base=pairPartyBaseName(party);
  if(!base||name!==base)return false;
  // A bare name cannot pick one of two same-named agents on other machines.
  return pairPartyBaseName(other)!==name;
}
function pairEndpointParty(value,pairParties){
  if(!Array.isArray(pairParties)||pairParties.length!==2)return null;
  const key=pairValueKey(value);
  if(key)return pairParties.find(party=>pairValueKey(party)===key)||null;
  if(value&&typeof value==='object'&&(value.party||Object.hasOwn(value,'party_key')))return null;
  const name=typeof value==='string'?value:pairText(value&&value.name);
  if(!name)return null;
  const matches=[];
  for(let i=0;i<2;i++){
    if(pairNameMatchesParty(name,pairParties[i],pairParties[1-i]))matches.push(pairParties[i]);
  }
  return matches.length===1?matches[0]:null;
}
function messageMatchesPartyPair(message,pairParties){
  if(!message||typeof message!=='object')return false;
  const peer=message.peer&&typeof message.peer==='object'?message.peer:null;
  const senderValue=(message.senderParty&&typeof message.senderParty==='object')
    ?message.senderParty:(peer&&peer.sender_party)||message.sender;
  const sender=pairEndpointParty(senderValue,pairParties);
  if(!sender)return false;
  const target=pairParties[0]===sender?pairParties[1]:pairParties[0];
  if(!target)return false;
  const recipients=(peer&&Array.isArray(peer.recipients))?peer.recipients:message.recipients;
  return (Array.isArray(recipients)?recipients:[]).some(recipient=>
    pairEndpointParty(recipient,pairParties)===target);
}
function pairNameMatchesEdgeName(edgeName,valueName,otherEdgeName){
  edgeName=pairText(edgeName).trim();
  valueName=pairText(valueName).trim();
  if(!edgeName||!valueName)return false;
  if(edgeName===valueName)return true;
  // A qualified edge name is already unambiguous.
  if(edgeName.indexOf('@')!==-1||valueName.indexOf('@')===-1)return false;
  if(valueName.replace(/@[^@\s]+$/,'')!==edgeName)return false;
  // A bare edge name cannot pick the same agent name on two machines.
  return pairText(otherEdgeName).trim().replace(/@[^@\s]+$/,'')!==edgeName;
}
function pairNameForEndpoint(value,pairNames){
  if(!Array.isArray(pairNames)||pairNames.length!==2)return null;
  const name=typeof value==='string'?value:pairText(value&&value.name);
  if(!name)return null;
  const matches=[];
  for(let i=0;i<2;i++){
    if(pairNameMatchesEdgeName(pairNames[i],name,pairNames[1-i]))matches.push(pairNames[i]);
  }
  return matches.length===1?matches[0]:null;
}
function messageMatchesNamePair(message,pairNames){
  if(!message||typeof message!=='object')return false;
  const peer=message.peer&&typeof message.peer==='object'?message.peer:null;
  const senderValue=(message.senderParty&&typeof message.senderParty==='object')
    ?message.senderParty:(peer&&peer.sender_party)||message.sender;
  const sender=pairNameForEndpoint(senderValue,pairNames);
  if(!sender)return false;
  const target=pairNames[0]===sender?pairNames[1]:pairNames[0];
  if(!target)return false;
  const recipients=(peer&&Array.isArray(peer.recipients))?peer.recipients:message.recipients;
  return (Array.isArray(recipients)?recipients:[]).some(recipient=>
    pairNameForEndpoint(recipient,pairNames)===target);
}
/* ── end mail pair matching helpers ─────────────────────────────────── */
function matchesMailPair(message){
  if(activePairParties)return messageMatchesPartyPair(message,activePairParties);
  if(!activePair)return true;
  return messageMatchesNamePair(message,activePair);
}
function mailboxAgents(){
  const names=new Set();
  for(const m of [...byId.values()].sort((a,b)=>chronological(b,a))){
    if(m.sender)names.add(m.sender);
    recipientNames(m).forEach(name=>names.add(name));
  }
  return [...names];
}
function clock(ts){
  const date=new Date(ts*1000);
  if(!ts||Number.isNaN(date.getTime()))return null;
  return {short:date.toTimeString().slice(0,5),full:date.toLocaleString('en')};
}
function timeHtml(ts){
  const time=clock(ts);
  return time?'<time title="'+E(time.full)+'">'+E(time.short)+'</time>':'';
}
function titleFor(message){return message.subject||message.excerpt||'(No subject)';}

/* Whether a Mail's notice appeared in the recipient's terminal, as Telemetry's watcher recorded it.
   No record, an unconfirmed attempt and an older Telemetry (404) show nothing, so none of them
   looks like "not delivered". It never says that the Mail was read. */
let terminalCheckAt=0;
async function readTerminalDelivery(messages=[...byId.values()]){
  const settled=(message,name)=>['shown','no_session'].includes(message.terminal?.[name]?.state);
  const ids=messages.filter(m=>/^\d+$/.test(m.key)&&!recipientNames(m).every(name=>settled(m,name)))
    .sort(chronological).map(m=>m.key).slice(-500);
  if(document.hidden||!ids.length)return;
  const data=await fetchJson('/api/mail/terminal-delivery?ids='+ids.join(','));
  let changed=false;
  for(const [key,answer] of Object.entries(data?.deliveries||{})){
    const message=byId.get(key),terminal={...message?.terminal,...answer}; // an older, empty answer can come last
    if(!message||JSON.stringify(terminal)===JSON.stringify(message.terminal||{}))continue;
    byId.set(key,{...message,terminal}); // a new object paints its row again
    changed=true;
  }
  if(changed)renderMail();
}
/* Names the recipients who had no terminal and have not written back in the thread since, or says nothing.
   Only their own Mail ends the warning, and a guessed link (possible reply) does not. */
function undelivered(message,names){
  const terminal=byId.get(message.key)?.terminal,thread=message.thread||message.key;
  const wroteBack=name=>[...byId.values()].some(m=>m.thread===thread&&m.sender===name&&
    recipientNames(m).includes(message.sender)&&chronological(m,message)>0);
  const missing=names.filter(name=>terminal?.[name]?.state==='no_session'&&!wroteBack(name));
  return missing.length?missing.join(', ')+' had no open terminal, so the notice did not appear.':'';
}
function undeliveredHtml(why){
  return why&&'<span class="mail-terminal is-missing" title="'+E(why)+'">Not delivered</span>';
}
function shownHtml(message,names){
  const terminal=byId.get(message.key)?.terminal;
  if(!names.length||!names.every(name=>terminal?.[name]?.state==='shown'))return '';
  const at=clock(Math.max(...names.map(name=>terminal[name].ts_unix)));
  return '<span class="mail-terminal" title="'+E((at?'The notice appeared at '+at.short+'. ':'')+
    'This does not mean the Mail was read.')+'">Shown in terminal</span>';
}

/* ── peer Mail presentation helpers ─────────────────────────────────────
   Kept free of layout state so the delivery-state contract can be exercised
   directly: icon (or fallback symbol) + border pattern + English label +
   aria-label, never colour alone. */
const PEER_KEY='peer:';
let peerObservedLiveAgents=null;
function peerLocalMachineName(fallback='Studio'){
  const oc=typeof window!=='undefined'?window.OC:null;
  if(oc&&oc.peer&&typeof oc.peer.localMachineName==='function'){
    try{
      const name=oc.peer.localMachineName(fallback);
      if(name)return String(name);
    }catch(_){/* fall through */}
  }
  const live=peerObservedLiveAgents!==null
    ?peerObservedLiveAgents
    :(oc&&typeof oc.agents==='function'?oc.agents():null);
  if(Array.isArray(live)&&live.some(agent=>agent&&agent.name))return 'This machine';
  const pending=oc&&typeof oc.graphPendingAgents==='function'?oc.graphPendingAgents():null;
  if(Array.isArray(pending)&&pending.some(agent=>agent&&agent.name))return 'This machine';
  return String(fallback||'Studio');
}
function peerDisplayParty(party){
  if(!party||typeof party!=='object'||party.isLocal!==true)return party;
  const localName=peerLocalMachineName(party.machine_name||'Studio');
  if(!localName||localName===party.machine_name)return party;
  const slug=localName==='This machine'?'this-machine':(party.machine_slug||localName.toLowerCase());
  return {
    ...party,
    machine_name:localName,
    machine_slug:slug,
    qualified_name:party.name?party.name+'@'+slug:party.qualified_name,
  };
}
const PEER_ACTION_SPECS=Object.freeze({
  check_receipt:{
    icon:'search',label:'Check receipt',
    hint:'Read-only receipt check. It never resends this message.',
  },
  close_incident:{
    icon:'close',label:'Close incident',
    hint:'Record that no further action is needed. The delivery state is preserved.',
  },
  new_delivery_confirm:{
    icon:'plus',label:'Send as new delivery',
    hint:'Confirm to create a new delivery with a new delivery ID.',
  },
});
function peerModule(){
  try{return window.OrreryPeerFixture||null;}catch(_){return null;}
}
function peerEnabled(){
  const fixture=peerModule();
  try{return Boolean(fixture&&fixture.isEnabled());}catch(_){return false;}
}
function peerSnapshot(){
  if(!peerEnabled())return null;
  try{const m=peerModule();return (m.peekSnapshot?m.peekSnapshot():m.visibleSnapshot())||null;}catch(_){return null;}
}
function peerVisibleMessages(snapshot){
  const list=snapshot&&Array.isArray(snapshot.messages)?snapshot.messages:[];
  return list.filter(message=>message&&message.id!=null&&message.shareable!==false);
}
function peerAttentionMessages(snapshot){
  const fixture=peerModule();
  if(!fixture||typeof fixture.needsAttention!=='function')return [];
  return peerVisibleMessages(snapshot).filter(message=>{
    try{return fixture.needsAttention(message)===true;}catch(_){return false;}
  });
}
function peerStatusInfo(message){
  const fixture=peerModule(),raw=message&&message.peer;
  if(!fixture||!raw||typeof fixture.deliveryStatusInfo!=='function')return null;
  try{return fixture.deliveryStatusInfo(raw);}catch(_){return null;}
}
function peerExternalId(message){
  const raw=message&&message.peer;
  return raw&&raw.id!=null?String(raw.id):'';
}
function peerIcon(name){
  try{return OrreryIcons&&OrreryIcons.markup?OrreryIcons.markup(name)||'':'';}catch(_){return '';}
}
function deliveryChip(info){
  if(!info)return '';
  const closed=info.code==='delivery_unknown'&&info.resolutionState==='closed';
  const reference=closed&&info.referenceId?
    '<span class="mail-delivery-ref">'+E(info.referenceId)+'</span>':'';
  const iconMarkup=peerIcon(info.icon);
  const mark=iconMarkup
    ?'<span class="mail-delivery-icon" aria-hidden="true">'+iconMarkup+'</span>'
    :'<span class="mail-delivery-symbol" aria-hidden="true">'+E(info.symbol)+'</span>';
  return '<span class="mail-delivery" role="img"'+
    ' data-delivery-state="'+E(info.code)+'"'+
    ' data-delivery-pattern="'+E(info.badge_pattern)+'"'+
    ' data-delivery-tone="'+E(info.tone)+'"'+
    ' aria-label="'+E(info.ariaLabel)+'" title="'+E(info.ariaLabel)+'">'+
    mark+
    '<span class="mail-delivery-label">'+E(info.label)+'</span>'+reference+'</span>';
}
function peerIconButton(action,spec,messageId){
  const fixture=peerModule();
  let attrs=null;
  try{
    attrs=fixture&&typeof fixture.iconButtonAttrs==='function'
      ? fixture.iconButtonAttrs({action,icon:spec.icon,label:spec.label,description:spec.hint})
      : null;
  }catch(_){attrs=null;}
  if(!attrs){
    attrs={type:'button','data-action':action,title:spec.label,
      'aria-label':spec.label+'. '+spec.hint,'data-touch-hint':spec.hint};
  }
  const rendered=[];
  for(const name of ['type','title','aria-label','data-touch-hint','data-icon']){
    if(attrs[name]!=null&&attrs[name]!=='')rendered.push(name+'="'+E(attrs[name])+'"');
  }
  return '<button class="oc-btn oc-btn--quiet oc-btn--s mail-peer-action" '+rendered.join(' ')+
    ' data-icon-ready="1" data-peer-action="'+E(action)+'" data-peer-id="'+E(messageId)+'">'+
    peerIcon(spec.icon)+'</button>';
}
function peerActionMarkup(action,message){
  const spec=PEER_ACTION_SPECS[action];
  if(!spec)return '';
  return peerIconButton(action,spec,peerExternalId(message));
}
function peerConfirmMarkup(message){
  return '<span class="mail-delivery-confirm" role="group" aria-label="Confirm a new delivery">'+
    '<span class="mail-delivery-confirm-text">Create a new delivery with a new ID?</span>'+
    peerIconButton('new_delivery_confirm_commit',{
      icon:'select',label:'Confirm new delivery',
      hint:'Create a new delivery. The failed or expired delivery ID is not reused.',
    },peerExternalId(message))+
    peerIconButton('new_delivery_cancel',{
      icon:'close',label:'Cancel new delivery',hint:'Keep the current delivery record unchanged.',
    },peerExternalId(message))+
    '</span>';
}
function peerActionsMarkup(info,message){
  if(!info)return '';
  if(info.code==='queued')return '';
  const actions=(info.allowedActions||[]).filter(action=>action!=='view_reference'&&action!=='reply');
  if(!actions.length)return '';
  if(actions.includes('new_delivery_confirm')&&confirmingPeers.has(peerExternalId(message))){
    return peerConfirmMarkup(message);
  }
  return actions.map(action=>peerActionMarkup(action,message)).join('');
}
function peerActionNotice(message){
  const notice=peerActionNotices.get(peerExternalId(message));
  return notice?'<span class="mail-delivery-notice" role="status">'+E(notice)+'</span>':'';
}
function peerDeliveryRow(info,message){
  if(!info)return '';
  const actions=peerActionsMarkup(info,message);
  // The list keeps a row for mail that has not arrived yet (queued, chip only)
  // and for states that still need a person. Delivered and resolved-unknown
  // rows take no space; a delivered message says so in the opened detail.
  if(info.code!=='queued'&&!actions)return '';
  return '<span class="mail-delivery-row">'+deliveryChip(info)+actions+
    peerActionNotice(message)+'</span>';
}
function peerReferenceLine(info){
  if(!info)return '';
  const parts=[];
  if(info.referenceId)parts.push('Reference '+info.referenceId);
  if(info.code==='delivery_unknown'&&info.resolutionState==='closed'){
    parts.push('Closed in history. The reference is kept.');
  }
  return parts.length?'<span class="mail-delivery-reference">'+E(parts.join(' · '))+'</span>':'';
}
function peerDeliveryDetail(info,message){
  if(!info)return '';
  return '<div class="mail-delivery-detail" role="group" aria-label="Delivery status">'+
    '<div class="mail-delivery-detail-head">'+deliveryChip(info)+
    peerActionsMarkup(info,message)+'</div>'+
    '<p class="mail-delivery-summary">'+E(info.summary)+'</p>'+
    '<p class="mail-delivery-hint">'+E(info.touch_hint)+'</p>'+
    peerReferenceLine(info)+peerActionNotice(message)+'</div>';
}
function peerPartyLabel(party){
  if(!party||!party.name)return null;
  const resolved=peerDisplayParty(party);
  const fixture=peerModule();
  if(fixture&&typeof fixture.formatRecipientLabel==='function'){
    try{
      const info=fixture.formatRecipientLabel(resolved,{agents:peerAgentsCache,collision:true});
      if(info&&info.name)return info;
    }catch(_){/* fall through to the plain label */}
  }
  return {
    name:resolved.name,display:resolved.name,ariaLabel:resolved.name,
    glyph:resolved.machine_emoji||(String(resolved.machine_glyph_id||'').toLowerCase()==='emoji'?resolved.machine_glyph:'')||'',machineName:resolved.machine_name||'',
    showMachine:Boolean(resolved.machine_name),
  };
}
function peerPartyByKey(key){
  if(!key)return null;
  for(const list of peerPartyByName.values()){
    for(const agent of list)if(peerPartyKeyOf(agent)===key)return agent;
  }
  return null;
}
function peerPartyText(name,party){
  const label=peerEnabled()?peerPartyLabel(peerPartyForName(name,party)):null;
  return text(name)+(label&&label.machineName?' on '+label.machineName:'');
}
function hasTypedPeerParty(value){
  if(!value||typeof value!=='object')return false;
  if(peerPartyKeyOf(value))return true;
  return Boolean(value.party&&typeof value.party==='object');
}
function isPeerMessage(message){
  if(!message||typeof message!=='object')return false;
  if(message.synthetic===true||Boolean(message.peer&&message.peer.synthetic!==false))return true;
  if(hasTypedPeerParty(message.senderParty))return true;
  return Array.isArray(message.recipients)&&message.recipients.some(hasTypedPeerParty);
}
function peerPartyForName(name,explicitParty){
  const explicitKey=explicitParty?peerPartyKeyOf(explicitParty):'';
  if(explicitKey){
    const known=peerPartyByKey(explicitKey);
    if(known)return known;
  }
  if(explicitParty&&explicitParty.name&&hasTypedPeerParty(explicitParty))return explicitParty;
  return null;
}
function peerPartyKeyOf(value){
  if(!value||typeof value!=='object')return '';
  const fixture=peerModule();
  if(fixture&&typeof fixture.partyKey==='function'){
    try{
      const key=fixture.partyKey(value.party||value);
      if(key)return key;
    }catch(_){/* fall through */}
  }
  if(value.party_key)return String(value.party_key);
  const party=value.party;
  if(party&&party.mail_instance_id!=null&&party.agent_id!=null){
    return 'v1:'+party.mail_instance_id+':'+party.agent_id;
  }
  return '';
}
function peerGroupKey(assignment){
  const party=assignment&&assignment.recipientParty;
  const key=party&&text(party.party_key);
  return key?'party:'+key:text(assignment&&assignment.recipient);
}
function peerFilterText(state){
  if(!state)return '';
  const explicit=state.party||(state.key?{party_key:state.key,name:state.name}:null);
  const label=peerPartyLabel(peerPartyForName(state.name,explicit));
  return label&&label.display?label.display:state.name;
}
function peerMessageFromRaw(raw){
  if(!raw||raw.id==null||raw.shareable===false)return null;
  const senderParty=peerDisplayParty(raw.sender_party)||null;
  const recipients=Array.isArray(raw.recipients)?raw.recipients.map(peerDisplayParty):raw.recipients;
  // A live /telemetry/peer-snapshot row names the sender only through
  // `sender_party`, carries its time in `created_ts`, and has no body—only a
  // subject. Read the same shape as the synthetic fixture instead of drawing
  // "Unknown sender" and "No message text".
  const sender=text(senderParty&&senderParty.name)||text(raw.sender);
  const body=raw.body_md!=null?text(raw.body_md):
    (raw.body!=null?text(raw.body):(raw.text!=null?text(raw.text):null));
  const payload={
    id:PEER_KEY+raw.id,
    ts:raw.ts??raw.created_ts??raw.delivered_at,
    sender,
    sender_party:senderParty,
    recipients,
    subject:raw.subject,
    excerpt:text(raw.excerpt)||text(raw.subject),
    importance:raw.importance,
    thread_id:raw.thread_id,
    synthetic:true,
  };
  if(body)payload.body_md=body;
  const message=normalizeMessage(payload);
  if(!message)return null;
  message.peer=raw;
  message.peerId=String(raw.id);
  message.senderParty=senderParty;
  message.synthetic=true;
  return message;
}
function peerThreadFor(message){
  const raw=message&&message.peer?message.peer:message;
  return raw&&raw.thread_key?raw.thread_key:null;
}
function isRemotePeerParty(party){
  if(!party||typeof party!=='object')return false;
  const fixture=peerModule();
  if(fixture&&typeof fixture.isRemoteParty==='function'){
    try{return Boolean(fixture.isRemoteParty(party));}catch(_){/* fall through */}
  }
  return party.isLocal===false;
}
/* ── remote pair Mail helpers ────────────────────────────────────────── */
/* The peer relay already carries the dashboard's edge-messages view. It reads
   the other machine's Mail both ways, which is where a sent copy lives. */
function pairPartyObject(party){
  return party&&party.party&&typeof party.party==='object'?party.party:party;
}
function pairMachineSlug(party){
  const raw=pairPartyObject(party)||{};
  return text(raw.machine_slug||raw.peer_label||raw.machine_name||raw.machine_id)
    .trim().toLowerCase().replace(/\s+/gu,'-');
}
function pairBareName(party){
  return text(party&&party.name).replace(/@[^@\s]+$/,'').trim();
}
function pairQualifiedName(party){
  const raw=pairPartyObject(party)||{};
  const qualified=text(raw.qualified_name).trim();
  if(qualified&&!/@this-machine$/u.test(qualified))return qualified;
  const name=pairBareName(party),slug=pairMachineSlug(party);
  if(name&&slug&&slug!=='this-machine')return `${name}@${slug}`;
  return qualified||name;
}
function remotePairQuery(party,other){
  if(!isRemotePeerParty(pairPartyObject(party)))return null;
  const machine=pairMachineSlug(party),a=pairBareName(party),b=pairQualifiedName(other);
  return machine&&a&&b?{machine,a,b}:null;
}
function remotePairMessage(raw,machine){
  if(!raw||raw.id==null)return null;
  const parsed=Date.parse(raw.ts);
  const ts=Number(raw.ts_unix)||(Number.isFinite(parsed)?Math.floor(parsed/1000):0)||Number(raw.ts)||0;
  const body=text(raw.body_md??raw.body);
  const recipient=typeof raw.recipient==='string'?raw.recipient:text(raw.recipient&&raw.recipient.name);
  return {
    id:'pair:'+machine+':'+raw.id,
    ts,
    sender:raw.sender,
    recipients:recipient?[{name:recipient,kind:text(raw.kind)||'to'}]:[],
    subject:raw.subject,
    excerpt:text(raw.excerpt)||body.split('\n')[0].slice(0,120),
    importance:raw.importance,
    thread_id:raw.thread_id?machine+':'+raw.thread_id:null,
    body_md:body,
  };
}
function activePairPartyList(){
  if(activePairParties)return activePairParties;
  if(!activePair)return null;
  const resolved=activePair.map(name=>{
    const list=peerPartyByName.get(name)||
      peerPartyByName.get(name.replace(/@[^@\s]+$/,''))||[];
    return list.length===1?list[0]:null;
  });
  return resolved.every(Boolean)?resolved:null;
}
function loadPairRemoteMail(parties=activePairPartyList()){
  if(!Array.isArray(parties)||parties.length!==2)return;
  for(let index=0;index<2;index++){
    const query=remotePairQuery(parties[index],parties[1-index]);
    if(!query)continue;
    const key=JSON.stringify([query.machine,query.a,query.b]);
    if(pairRemoteRequests.has(key))continue;
    const params=new URLSearchParams({a:query.a,b:query.b,limit:'100'});
    const request=fetchJson('/telemetry/peer-relay/'+encodeURIComponent(query.machine)+'/api/edge-messages?'+params)
      .then(data=>{
        if(!data||data.ok!==true||!Array.isArray(data.messages)){
          pairRemoteRequests.delete(key);return;
        }
        const messages=data.messages.map(raw=>remotePairMessage(raw,query.machine)).filter(Boolean);
        if(messages.length)ingest(messages);
      });
    pairRemoteRequests.set(key,request);
  }
}
/* ── end remote pair Mail helpers ────────────────────────────────────── */
function peerAssignmentUsesParty(assignment,partyKey,name){
  if(!assignment)return false;
  const messages=[assignment.request].concat(assignment.replies||[],assignment.inferred||[],assignment.followups||[]);
  return messages.some(message=>{
    if(message&&message.peer){
      if(partyKey){
        if(message.peer.sender_party&&peerPartyKeyOf(message.peer.sender_party)===partyKey)return true;
        return (message.peer.recipients||[]).some(recipient=>peerPartyKeyOf(recipient)===partyKey);
      }
      return Boolean(name&&(message.sender===name||message.recipients.some(recipient=>recipient.name===name)));
    }
    if(partyKey)return false;
    return Boolean(name&&includesAgent(message,name));
  });
}
function peerAttentionKeys(snapshot){
  return new Set(peerAttentionMessages(snapshot).map(message=>PEER_KEY+message.id));
}
/* ── end peer Mail presentation helpers ───────────────────────────────── */

function directRecipients(message){
  const direct=[],seen=new Set();
  for(const recipient of message.recipients){
    if(recipient.kind!=='to')continue;
    if(activePairParties){
      if(!pairEndpointParty(recipient,activePairParties))continue;
    }else if(activePair&&!pairNameForEndpoint(recipient,activePair))continue;
    const key=text(recipient.party_key)||recipient.name;
    if(seen.has(key))continue;
    seen.add(key);
    direct.push(recipient);
  }
  // Keep a message with only copied recipients accessible without assigning
  // it to an observer.
  return direct.length?direct:[{name:'',kind:'to'}];
}
function routeKey(sender,recipient){return JSON.stringify([sender,recipient]);}
function partyIdentity(value){
  if(value==null)return '';
  if(typeof value==='string')return value;
  const key=text(value.party_key);
  return key?'party:'+key:text(value.name);
}
function messageSenderIdentity(message){return partyIdentity(message.senderParty||message.sender);}
function makeAssignment(message,recipient,thread=message.thread,scope='message:'+message.key){
  const recipientName=typeof recipient==='string'?recipient:text(recipient&&recipient.name);
  const recipientParty=recipient&&typeof recipient==='object'?recipient:null;
  const senderId=messageSenderIdentity(message),recipientId=partyIdentity(recipientParty||recipientName);
  return {key:JSON.stringify([scope,routeKey(senderId,recipientId)]),recipient:recipientName,
    recipientParty,recipientKey:text(recipientParty&&recipientParty.party_key)||recipientName,
    senderId,recipientId,thread,request:message,latest:message,replies:[],inferred:[],followups:[]};
}
function expectsReply(assignment){
  return Boolean(assignment.recipient&&assignment.recipientId!==assignment.senderId);
}
function addReply(assignment,message,inferred=false){
  (inferred?assignment.inferred:assignment.replies).push(message);
  if(chronological(message,assignment.latest)>0)assignment.latest=message;
}
function isMessageId(thread){
  return /^[1-9][0-9]*$/.test(thread);
}
function collectThreadAssignments(thread,messages,remember){
  const candidate=byId.get(thread);
  // reply_message uses the unthreaded original's ID as the thread key.
  const original=candidate&&!candidate.thread&&matchesMailPair(candidate)&&
    chronological(candidate,messages[0])<0?candidate:null;
  const unresolved=isMessageId(thread)&&!original&&!messages.some(m=>m.key===thread);
  const routes=new Map();
  if(original){
    const senderId=messageSenderIdentity(original);
    for(const recipient of directRecipients(original)){
      const assignment=makeAssignment(original,recipient,thread);
      routes.set(routeKey(senderId,partyIdentity(recipient)),assignment);
      remember(assignment);
    }
  }
  for(const message of messages){
    const recipients=directRecipients(message);
    const senderId=messageSenderIdentity(message);
    const linked=recipients.length>1&&recipients.some(recipient=>
      partyIdentity(recipient)!==senderId&&routes.has(routeKey(partyIdentity(recipient),senderId)));
    for(const recipient of recipients){
      const recipientId=partyIdentity(recipient);
      const reverse=recipientId!==senderId&&routes.get(routeKey(recipientId,senderId));
      if(reverse){
        addReply(reverse,message);
      }else if(original||unresolved){
        // Only the delivery back to the original sender answers that request.
        remember(makeAssignment(message,recipient));
      }else{
        const route=routeKey(senderId,recipientId);
        const known=routes.get(route);
        if(known&&linked){
          remember(makeAssignment(message,recipient));
        }else if(known){
          known.followups.push(message);
          known.latest=message;
        }else{
          const assignment=makeAssignment(message,recipient,thread,'thread:'+thread);
          routes.set(route,assignment);
          remember(assignment);
        }
      }
    }
  }
}

// A live edge summary names the receiving mailbox, message ID and recipient.
// Prefer its full local or relayed row, regardless of which feed arrived first.
function edgeMailId(message,recipient){
  const machine=text(recipient.machine_id).replace(/^peer-/,'');
  const prefix='peer-edge-'+machine+'-',suffix='-'+recipient.name;
  if(!machine||!message.peerId.startsWith(prefix)||!message.peerId.endsWith(suffix))return null;
  const id=message.peerId.slice(prefix.length,-suffix.length);
  return /^\d+$/.test(id)?id:null;
}
function hasMailboxRow(message){
  const edge=message.peer;
  if(!edge||edge.synthetic!==false||edge.recipients?.length!==1)return false;
  const recipient=edge.recipients[0];
  const machine=text(recipient.machine_id).replace(/^peer-/,'');
  const id=edgeMailId(message,recipient);
  if(!id)return false;
  const row=byId.get(recipient.isLocal?id:'pair:'+machine+':'+id);
  return row&&row.recipients.some(r=>r.name===recipient.name);
}
const AUTO_PEER_THREAD=/^(?:[^:\s]+:)?peer-[0-9a-f]{16}$/;
function assignments(){
  const messages=[...byId.values()].filter(m=>matchesMailPair(m)&&!hasMailboxRow(m)).sort(chronological);
  const threads=new Map(),explicit=new Map(),pending=new Map(),result=[];
  for(const message of messages){
    if(!message.thread)continue;
    if(!threads.has(message.thread))threads.set(message.thread,[]);
    threads.get(message.thread).push(message);
  }
  const remember=assignment=>{
    const id=assignment.request.key;
    if(!explicit.has(id))explicit.set(id,[]);
    explicit.get(id).push(assignment);
    result.push(assignment);
  };
  // An auto-assigned peer thread ID with only one message carries no link yet;
  // let it participate in directional reply inference like an unthreaded note.
  const isSingletonAutoThread=thread=>AUTO_PEER_THREAD.test(thread)&&threads.get(thread)?.length===1;
  for(const [thread,items] of threads){
    if(isSingletonAutoThread(thread))continue;
    collectThreadAssignments(thread,items,remember);
  }

  const awaitReply=assignment=>{
    if(!expectsReply(assignment)||assignment.replies.length)return;
    const route=routeKey(assignment.senderId,assignment.recipientId);
    // null marks an ambiguous route. Inference never clears a pending request.
    pending.set(route,pending.has(route)?null:assignment);
  };
  for(const message of messages){
    const known=explicit.get(message.key);
    const threaded=Boolean(message.thread)&&!isSingletonAutoThread(message.thread);
    if(threaded||known){
      known?.forEach(awaitReply);
      continue;
    }
    const senderId=messageSenderIdentity(message);
    for(const recipient of directRecipients(message)){
      const recipientId=partyIdentity(recipient);
      // A direction gives a useful hint only when the pair has one open request.
      const match=recipientId&&recipientId!==senderId&&
        !pending.has(routeKey(senderId,recipientId))&&
        pending.get(routeKey(recipientId,senderId));
      if(match){
        addReply(match,message,true);
        continue;
      }
      const assignment=makeAssignment(message,recipient);
      result.push(assignment);
      awaitReply(assignment);
    }
  }
  return result.sort((a,b)=>chronological(b.latest,a.latest));
}
function assignmentHasAttention(assignment,attentionKeys){
  if(!assignment||!attentionKeys)return false;
  return [assignment.request,...assignment.replies,...assignment.inferred,...assignment.followups]
    .some(message=>message&&message.peer&&attentionKeys.has(message.key));
}
function visibleAssignments(){
  const attentionKeys=attentionOnly?peerAttentionKeys(peerSnapshot()):null;
  return assignments().filter(assignment=>{
    if(attentionOnly&&!assignmentHasAttention(assignment,attentionKeys))return false;
    if(activePeerParty&&!peerAssignmentUsesParty(assignment,activePeerParty.key,activePeerParty.name))return false;
    if(waitingOnly&&!(expectsReply(assignment)&&!assignment.replies.length))return false;
    if(activePeerParty)return true;
    return !activeFilter||[assignment.request,...assignment.replies,...assignment.inferred,...assignment.followups]
      .some(message=>includesAgent(message,activeFilter));
  });
}

function assignmentsForView(source){
  if(!timeline)return source;
  const byRequest=new Map();
  for(const a of source){
    const key='timeline:'+a.request.key;
    const record=byRequest.get(key);
    if(!record){
      byRequest.set(key,{...a,key,deliveries:[a.recipient],replies:new Map(a.replies.map(m=>[m.key,m])),
        inferred:new Map(a.inferred.map(m=>[m.key,m])),
        followups:new Map(a.followups.map(m=>[m.key,m]))});
      continue;
    }
    record.deliveries.push(a.recipient);
    if(expectsReply(a)){
      record.recipient=a.recipient;
      record.recipientParty=a.recipientParty;
      record.recipientId=a.recipientId;
      record.senderId=a.senderId;
    }
    for(const m of a.replies)record.replies.set(m.key,m);
    for(const m of a.inferred)record.inferred.set(m.key,m);
    for(const m of a.followups)record.followups.set(m.key,m);
  }
  return [...byRequest.values()].sort((a,b)=>chronological(b.request,a.request)).map(a=>({
    ...a,replies:[...a.replies.values()].sort(chronological),
    inferred:[...a.inferred.values()].sort(chronological),
    followups:[...a.followups.values()].sort(chronological)
  }));
}

function filterChoice(label,pressed,activate){
  const option=document.createElement('button');
  option.type='button';option.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text';
  option.textContent=label;option.setAttribute('aria-pressed',String(pressed));
  option.addEventListener('click',activate);
  return option;
}
function renderFilterChoices(){
  const attentionCount=peerEnabled()?peerAttentionMessages(peerSnapshot()).length:0;
  const choices=[];
  if(peerEnabled()){
    choices.push(filterChoice('Pending & Needs attention ('+attentionCount+')',attentionOnly,()=>{
      attentionOnly=!attentionOnly;
      if(attentionOnly){activePair=null;activePairParties=null;activeFilter='';activePeerParty=null;}
      setFilterOpen(false,true);renderMail({animate:true});
    }));
  }
  choices.push(filterChoice('Awaiting a reply',waitingOnly,()=>{
    waitingOnly=!waitingOnly;setFilterOpen(false,true);renderMail({animate:true});
  }));
  choices.push(...['',...mailboxAgents()].map(agent=>filterChoice(agent||'All agents',
    !activePair&&!activePeerParty&&!attentionOnly&&activeFilter===agent,()=>{
      selectMailFilter(agent);setFilterOpen(false,true);
    })));
  filterEl.replaceChildren(...choices);
}
function setFilterOpen(open,restoreFocus=false){
  if(open)selectRail(false);
  filterEl.hidden=!open;
  document.dispatchEvent(new CustomEvent('oc:mail-filter-open',{detail:{open}}));
  if(open){
    renderFilterChoices();
    filterEl.querySelector('button')?.focus({preventScroll:true});
    if(!document.hidden)filterEl.animate(motion.matches?[{opacity:0},{opacity:1}]:[
      {opacity:.3,transform:'scale(.94)'},{opacity:1,transform:'none'}
    ],{duration:motion.matches?90:160,easing:'ease-out'});
  }else if(restoreFocus)filterTrigger?.focus({preventScroll:true});
}

const filterSummary=document.createElement('div');
filterSummary.className='mail-filter-summary';
filterSummary.hidden=true;
filterSummary.innerHTML='<button type="button" class="oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text mail-clear-filter" aria-label="Clear filter" title="Clear filter"><span></span>'+OrreryIcons.markup('close')+'</button>';
const clearFilter=filterSummary.querySelector('button');
const filterLabel=clearFilter.querySelector('span');
mailEl.before(filterSummary);
const attentionBadge=document.createElement('button');
attentionBadge.type='button';
attentionBadge.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto mail-attention-badge';
attentionBadge.hidden=true;
attentionBadge.innerHTML=OrreryIcons.markup('warning')+'<span class="mail-attention-count">0</span>';
attentionBadge.addEventListener('click',()=>{
  selectRail(false);
  attentionOnly=!attentionOnly;
  if(attentionOnly){activePair=null;activePairParties=null;activeFilter='';activePeerParty=null;}
  setFilterOpen(false);
  listEl.scrollTop=0;
  renderMail({animate:true});
});
const mailHead=document.querySelector('.mail-head');
const gooWrap=mailHead?.querySelector('.goo-wrap');
if(mailHead)mailHead.insertBefore(attentionBadge,gooWrap||filterEl);
const phoneMedia=matchMedia('(max-width:1000px)');
const mailRail=mailEl.closest('.col.mail')||mailEl.parentElement;
// Keep the existing Mail DOM (including its thread, filters and scroll position).
const tabs=document.getElementById('railTabs'), jobs=document.getElementById('railJobs');
const mailTab=document.getElementById('railMail'), workTab=document.getElementById('railWork');
const tabKey='oc-mail-rail-worktrees';
let supported=false, workSession=null, newMail=0, preferWork=false;
try{preferWork=localStorage.getItem(tabKey)==='1';}catch{}

function badge(tab,count){
  const mark=tab.lastElementChild, value=count>99?'99+':String(count);
  if(mark.textContent===value)return;
  mark.textContent=value;
  mark.hidden=!count;
  mark.title=tab===mailTab?'New mail':'Your turn';
}
function updateTurns(){
  if(!supported)return;
  let count=0;
  for(const a of liveRosterAgents)if(a.running)count+=a.open_stickers?.count||0;
  for(const a of peerSnapshot()?.agents||[])if(a.isLocal===false&&a.running&&a.shareable!==false&&!a.synthetic)
    count+=a.open_stickers?.count||0;
  badge(workTab,count);
}
function arrived(count){
  if(count&&workSelected())badge(mailTab,newMail+=count);
}
function workSelected(){return !!jobs&&!jobs.hidden;}
function sizeWork(){
  if(!workSession?.loaded)return;
  const root=workSession.frame.contentDocument.documentElement;
  root.style.setProperty('--rail-text',getComputedStyle(mailRail).getPropertyValue('--right-text-size')||'12px');
}
function railReady(frame){
  const style=frame.contentDocument.createElement('style');
  style.textContent=`
    body.wt-page .nettool,.wh-header>h3,.wh-header>.wh-sep{display:none}
    body.wt-page .wt-view{inset:0;padding:0 8px 8px}
    .wt-view .wt-search-toggle{width:32px;height:32px;min-height:32px;border:none;background:none}
    .wt-view .wt-search-toggle svg{width:16px;height:16px}
    .wt-page .wt-small .wt-current{grid-template-rows:21px 19px;grid-template-columns:36px minmax(0,max-content) 1fr auto;padding:1px 0}
    .wt-small .wt-current .wt-pick{min-height:20px;font-size:calc(var(--rail-text) + 1px)}
    .wt-small .wt-current :is(.wt-reader,.wt-face){justify-self:center}
    .wt-small .wt-current .wt-reader{width:36px;height:40px;min-height:40px}
    .wt-small .wt-current .wt-state{min-height:18px}
    .wt-small .wt-current :is(.wt-who,.wt-place,.wt-state){font-size:var(--rail-text)}
    .wt-page .wt-small .wd-enabled .wh-header{grid-template-columns:0 0 minmax(0,max-content) minmax(0,1fr) auto;gap:0;min-height:34px}
    .wh-filter-wrap{grid-column:3}
    .wh-header>.wh-pill{grid-column:4;margin-left:5px}
    .wt-small .wd-row{grid-template-columns:32px 36px minmax(0,1fr);min-height:40px}
    .wt-small .wd-plot{transform:scaleX(.5);transform-origin:left}
    .wt-small .wd-copy{display:flex;flex-direction:column-reverse}
    .wt-small .wd-meta .wd-status{order:-2;margin:0;max-width:47%}
    .wt-small .wd-meta .wd-status:empty{display:none}
    .wt-small .wd-meta .wd-who{order:-1;min-width:0}
    .wt-small .wd-faces .wt-reader{width:36px;height:40px}
    .wt-small .wd-label,.wt-task strong{font-size:calc(var(--rail-text) + 1px);line-height:1.35}
    .wt-small :is(.wd-meta,.wd-when,.wd-status,.wt-task){font-size:var(--rail-text)}
    .wt-small .wd-date,.wt-small .wd-fold{min-height:22px}
    .wt-small .wd-date{padding-left:32px}
    .wt-small .wt-turn .wt-task{display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:5px}
    .wt-small .wt-turn .wt-task strong{grid-area:2/1/3/3}
    .wt-small .wt-turn .wt-task span{font-size:var(--rail-text)}
    .wt-view .wt-turn button{min-height:36px}
    .wt-small .wt-turn{padding:2px 5px;gap:5px;min-height:40px;--wt-size:24px}
    .wt-small .wt-turn small{font-size:var(--rail-text)}
    .wt-small .wt-history .wd-card.wd-drawer{max-height:90dvh;padding:12px}
  `;
  frame.contentDocument.head.append(style);
  sizeWork();
}
function dropWork(){
  if(workSession)disconnectWorktrees(workSession);
  workSession=null;
}
function syncWork(hide=false){
  const visible=hide!==true&&workSelected()&&jobs.clientHeight>0&&!document.hidden;
  if(!visible){
    if(!workSession||workSession.paused)return;
    if(!workSession.loaded||!workSession.ready)return dropWork();
    workSession.paused=true;
    // A hidden iframe already reports zero scrollTop when a posted pause arrives.
    const child=workSession.frame.contentWindow;
    child.pauseWorktrees?.();
    // Order the pause after any resume still waiting in the message queue.
    child.postMessage({type:'net-pause'},location.origin);
  }else if(!workSession){
    workSession=connectWorktrees({host:jobs,ready:railReady,
      close:()=>{selectRail(false);mailTab.focus();},
      fail:()=>{selectRail(false);dropWork();showToast('Worktrees unavailable',true);}});
  }else if(workSession.paused){
    workSession.paused=false;
    workSession.frame.contentWindow.postMessage({type:'net-resume'},location.origin);
    workSession.syncRoster();
  }
}
function selectRail(work,remember=true){
  if(work===workSelected()||work&&tabs.hidden)return;
  if(work){
    if(drawer)closeDrawer(false);
    if(!filterEl.hidden)setFilterOpen(false);
  }else{
    syncWork(true);
    badge(mailTab,newMail=0);
  }
  if(remember){
    preferWork=work;
    try{localStorage.setItem(tabKey,work?'1':'0');}catch{}
  }
  jobs.hidden=!work;
  mailRail.classList.toggle('work-selected',work);
  for(const tab of [mailTab,workTab]){
    const selected=tab===(work?workTab:mailTab);
    tab.setAttribute('aria-selected',String(selected));
    tab.tabIndex=selected?0:-1;
  }
  paintGraph();
  if(work)syncWork();
}
function refreshTabs(){
  const enabled=supported&&!phoneMedia.matches&&!paneWindow;
  if(!supported)dropWork();
  if(enabled===!tabs.hidden)return;
  tabs.hidden=!enabled;
  if(enabled){
    mailEl.setAttribute('role','tabpanel');
    mailEl.setAttribute('aria-labelledby','railMail');
    if(preferWork)selectRail(true,false);
  }else{
    selectRail(false,false);
    mailEl.removeAttribute('role');
    mailEl.removeAttribute('aria-labelledby');
  }
}
function worktreesAvailable(value){
  if(supported===value||!tabs)return;
  supported=value;
  updateTurns();
  refreshTabs();
}
if(tabs){
  mailTab.onclick=()=>selectRail(false);
  workTab.onclick=()=>selectRail(true);
  tabs.onkeydown=e=>{
    if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
    e.preventDefault();
    const work=e.key==='End'||(e.key!=='Home'&&!workSelected());
    selectRail(work);
    (workSelected()?workTab:mailTab).focus();
  };
  phoneMedia.addEventListener('change',refreshTabs);
  new ResizeObserver(syncWork).observe(jobs);
  document.addEventListener('visibilitychange',syncWork);
  document.addEventListener('oc:right-text-size',sizeWork);
  for(const event of ['oc:agents','oc:peer-preview-data','oc:peer-preview-changed'])
    document.addEventListener(event,updateTurns);
}
const phoneLauncher=document.createElement('button');
phoneLauncher.type='button';
phoneLauncher.className='mail-phone-launcher';
phoneLauncher.hidden=true;
phoneLauncher.innerHTML=OrreryIcons.markup('mail')+'<span class="mail-phone-launcher-count" aria-hidden="true"></span>';
phoneLauncher.setAttribute('aria-controls','mailRail');
phoneLauncher.setAttribute('aria-expanded','false');
document.body.appendChild(phoneLauncher);
const phoneClose=document.createElement('button');
phoneClose.type='button';
phoneClose.className='mail-phone-close';
phoneClose.hidden=true;
phoneClose.innerHTML=OrreryIcons.markup('close');
phoneClose.title='Close ORRERY Mail';
phoneClose.setAttribute('aria-label','Close ORRERY Mail');
if(mailHead)mailHead.insertBefore(phoneClose,filterEl);
function mailPhoneOpen(){return Boolean(mailRail&&mailRail.classList.contains('mail-phone-open'));}
let phoneOpener=null;
function setMailPhone(open,{focus=true}={}){
  const next=Boolean(open&&phoneMedia.matches);
  const wasOpen=mailPhoneOpen();
  if(next&&!wasOpen)phoneOpener=document.activeElement;
  if(mailRail)mailRail.classList.toggle('mail-phone-open',next);
  document.body.classList.toggle('mail-phone-sheet',next);
  phoneLauncher.setAttribute('aria-expanded',String(next));
  phoneClose.hidden=!next;
  if(next!==wasOpen){
    document.dispatchEvent(new CustomEvent('oc:mail-phone-sheet',{detail:{open:next}}));
  }
  if(focus)(next?phoneClose:phoneLauncher.hidden?phoneOpener:phoneLauncher)?.focus({preventScroll:true});
  if(!next)phoneOpener=null;
  return next!==wasOpen;
}
function syncMailPhone(){
  const available=peerEnabled()&&phoneMedia.matches;
  const count=peerEnabled()?peerAttentionMessages(peerSnapshot()).length:0;
  phoneLauncher.hidden=!available;
  phoneLauncher.querySelector('.mail-phone-launcher-count').textContent=count?String(count):'';
  const label='Open ORRERY Mail'+(count?' ('+count+' need attention)':'');
  phoneLauncher.title=label;
  phoneLauncher.setAttribute('aria-label',label);
  if(!phoneMedia.matches&&mailPhoneOpen())setMailPhone(false,{focus:false});
}
phoneLauncher.addEventListener('click',()=>{
  if(setMailPhone(true)&&paneWindow)renderMail();
});
phoneClose.addEventListener('click',()=>setMailPhone(false));
phoneMedia.addEventListener?.('change',syncMailPhone);
clearFilter.addEventListener('click',()=>{
  ++filterRequest;
  clearedAgent=activeFilter;
  activeFilter='';
  activePair=null;
  activePairParties=null;
  activePeerParty=null;
  attentionOnly=false;
  waitingOnly=false;
  setFilterOpen(false,true);
  renderMail({animate:true});
});
document.addEventListener('pointerdown',event=>{
  if(!filterEl.hidden&&!filterEl.contains(event.target)&&!filterTrigger?.contains(event.target))setFilterOpen(false);
});
async function loadAgentMail(agent,limit=40){
  const key=JSON.stringify([agent,limit]);
  if(!requestedAgents.has(key)){
    const query=new URLSearchParams({limit,agent});
    const request=fetchJson('/telemetry/mail/recent?'+query).then(data=>{
      if(!Array.isArray(data?.messages)){requestedAgents.delete(key);return;}
      ingest(data.messages);
    });
    requestedAgents.set(key,request);
  }
  await requestedAgents.get(key);
}
async function selectMailFilter(agent,{requireExisting=false,openMail=false}={}){
  const request=++filterRequest,next=text(agent);
  if(openMail){
    waitingOnly=false;
    setFilterOpen(false);
    if(phoneMedia.matches&&!mailPhoneOpen())setMailPhone(true,{focus:false});
  }
  const known=()=>[...byId.values()].some(m=>includesAgent(m,next));
  const missing=next&&!known();
  if(missing&&requireExisting)await loadAgentMail(next);
  if(request!==filterRequest||(requireExisting&&!known()))return false;
  if(openMail||activeFilter!==next||activePair||activePairParties||activePeerParty||attentionOnly){
    activeFilter=next;
    activePair=null;
    activePairParties=null;
    activePeerParty=null;
    attentionOnly=false;
    if(openMail&&listEl)listEl.scrollTop=0;
    renderMail({animate:true});
  }
  if(missing&&!requireExisting)await loadAgentMail(next);
  return true;
}

function emitRoute(){
  document.dispatchEvent(new CustomEvent('oc:mail-route',{detail:selectedRoute()||hoveredRoute||focusedRoute}));
}
function bindRoute(button,message){
  button.addEventListener('pointerenter',()=>{hoveredRoute=message();emitRoute();});
  button.addEventListener('pointerleave',()=>{hoveredRoute=null;emitRoute();});
  button.addEventListener('focusin',()=>{focusedRoute=message();emitRoute();});
  button.addEventListener('focusout',event=>{
    if(!button.contains(event.relatedTarget)){focusedRoute=null;emitRoute();}
  });
}
function assignmentRoute(a){
  const names=(a.deliveries||[a.recipient]).filter(Boolean);
  if(!peerEnabled()||!isPeerMessage(a.request))return {sender:a.request.sender,recipients:names};
  const recipientObjects=names.map(name=>a.recipientParty&&a.recipientParty.name===name
    ?a.recipientParty:{name,kind:'to'});
  return {sender:a.request.sender,senderParty:a.request.senderParty,
    recipients:names,recipientObjects};
}
function messageRoute(m){
  if(!m)return null;
  if(!peerEnabled()||!isPeerMessage(m))return {sender:m.sender,recipients:recipientNames(m)};
  return {sender:m.sender,senderParty:m.senderParty,recipients:recipientNames(m),
    recipientObjects:m.recipients};
}
function selectedRoute(){
  if(!drawer)return null;
  if(drawer.message)return messageRoute(drawer.message);
  const route=assignmentRoute(drawer.assignment);
  return route.recipients.length?route:messageRoute(drawer.request);
}
function mountPortrait(slot,avatar,name){
  if(!avatar){
    slot.classList.add('mail-peer-initials');
    slot.textContent=initials(name);
    return;
  }
  slot.classList.remove('mail-peer-initials');
  // cloneNode drops handlers, and a detached card's errors never reach the list.
  const clone=avatar.cloneNode(true);
  for(const img of clone.querySelectorAll('img')){
    img.onerror=()=>OC.handlePortraitError(img);
  }
  slot.replaceChildren(clone);
}
function configureRemoteMailButton(button,name,party){
  button.type='button';
  button.classList.remove('reader-agent-link');
  button.classList.add('mail-peer-remote');
  button.dataset.agentName=name;
  button.dataset.peerRemote='1';
  button._remoteAgentClickBound=false;
  const info=peerPartyLabel(party);
  const base=(info&&info.ariaLabel)||name;
  const clickable=Boolean(party&&peerEnabled()&&OC.peer&&typeof OC.peer.openMailForParty==='function');
  if(button.disabled===clickable)button.disabled=!clickable;
  const label=clickable?base+'. Open Mail':base;
  if(button.getAttribute('aria-label')!==label)button.setAttribute('aria-label',label);
  const title=[label,button.dataset.delivery].filter(Boolean).join(' · ');
  if(button.title!==title)button.title=title;
  button.onclick=clickable?event=>{
    event.stopPropagation();
    OC.peer.openMailForParty(party);
  }:null;
}
function configureRemotePeerButton(button,name,party){
  // The roster and the map open a peer's pane; Mail's name does the same and
  // falls back to filtering Mail only when no remote pane can open.
  if(party&&OC.peer&&typeof OC.peer.openRemoteAgentTab==='function'){
    button.classList.toggle('mail-peer-remote',false);
    const base=peerPartyLabel(party)?.ariaLabel||name;
    OC.configureReaderAgentButton(button,name,{
      remoteAgent:party,fallbackParty:party,formatLabel:()=>base+'. Open pane',
    });
    if(button._remoteAgentClickBound)return;
  }
  configureRemoteMailButton(button,name,party);
}
function configurePeerIdentity(button,name){
  if(!button)return;
  if(peerEnabled()){
    const key=button.dataset.partyKey||'';
    const party=key?peerPartyByKey(key):null;
    if(button.dataset.peerRemote==='1'||isRemotePeerParty(party)){
      configureRemotePeerButton(button,name,party);
      return;
    }
    if(button.classList.contains('mail-peer-remote')){
      button.classList.remove('mail-peer-remote');
      delete button.dataset.peerRemote;
      button.onclick=null;
    }
    const info=peerPartyLabel(party);
    OC.configureReaderAgentButton(button,name,info?.machineName?{
      formatLabel:disabled=>info.ariaLabel+(disabled?'':'. Open the reader'),
    }:undefined);
    return;
  }
  if(button.classList.contains('mail-peer-remote')||button.dataset.peerRemote==='1'){
    button.classList.remove('mail-peer-remote');
    delete button.dataset.peerRemote;
    button.onclick=null;
  }
  OC.configureReaderAgentButton(button,name);
}
function paintPeerMarkup(host,markup){
  if(host.markup===markup)return false;
  const action=host.querySelector(':scope > .mail-row-open');
  if(action){
    for(const child of [...host.childNodes])if(child!==action)child.remove();
    host.insertAdjacentHTML('beforeend',markup);
  }else host.innerHTML=markup;
  host.markup=markup;
  for(const slot of host.querySelectorAll('[data-mail-peer]')){
    const name=slot.dataset.mailPeer;
    configurePeerIdentity(slot.parentElement,name);
    if(!peerAvatars.has(name))peerAvatars.set(name,OC.renderPeerAvatar(name));
    const avatar=peerAvatars.get(name);
    mountPortrait(slot,avatar,name);
  }
  return true;
}
function refreshPeerAvatars(){
  if(!peerAvatars.size)return;
  const changed=new Set();
  for(const [name,previous] of peerAvatars){
    const signature=previous?.dataset.readerIdentity;
    const avatar=OC.renderPeerAvatar(name,previous);
    peerAvatars.set(name,avatar);
    if(avatar!==previous||avatar?.dataset.readerIdentity!==signature)changed.add(name);
  }
  for(const host of [mailEl,selectedGraph]){
    for(const slot of host.querySelectorAll('[data-mail-peer]')){
      const name=slot.dataset.mailPeer;
      if(!peerAvatars.has(name))continue;
      configurePeerIdentity(slot.parentElement,name);
      if(changed.has(name))mountPortrait(slot,peerAvatars.get(name),name);
    }
  }
}
function paintGraph(){
  const route=workSelected()?null:selectedRoute();
  const showGraph=manualGraphOpen&&!route;
  graph.toggleAttribute('hidden',!showGraph);
  document.dispatchEvent(new CustomEvent('oc:mail-state',{detail:{graphOpen:showGraph,route:Boolean(route)}}));
  selectedGraph.hidden=!route;
  if(!route)return;
  const markup=routePeople(route.sender,
    route.recipientObjects||route.recipients.map(name=>({name,kind:'to'})),false,route.senderParty);
  if(!paintPeerMarkup(selectedGraph,markup))return;
  selectedGraph.setAttribute('role','group');
  selectedGraph.setAttribute('aria-label',(route.sender||'Unknown sender')+' to '+
    (route.recipients.join(', ')||'no direct recipient'));
}
function readGraphPreference(){
  try{return localStorage.getItem(GRAPH_KEY)!=='0';}catch(_){return true;}
}
function syncGraphPreference(){
  manualGraphOpen=readGraphPreference();
  paintGraph();
}
function toggleGraph(){
  manualGraphOpen=!manualGraphOpen;
  try{
    localStorage.setItem(GRAPH_KEY,manualGraphOpen?'1':'0');
    window.OrreryPrefs?.flush();
  }catch(_){/* preference unavailable */}
  paintGraph();
}
window.addEventListener('storage',event=>{
  if(event.key===GRAPH_KEY)syncGraphPreference();
  if(event.key===VIEW_KEY)syncTimelinePreference();
  if(!event||event.key===null||String(event.key).startsWith('oc-settings-peer-'))syncPeerMail();
});
document.addEventListener('oc:prefs-changed',event=>{
  if(event.detail?.keys?.includes(GRAPH_KEY))syncGraphPreference();
  if(event.detail?.keys?.includes(VIEW_KEY))syncTimelinePreference();
});

function readTimelinePreference(){
  try{return localStorage.getItem(VIEW_KEY)!=='recipient';}catch(_){return true;}
}
function syncTimelinePreference(){
  const next=readTimelinePreference();
  if(next===timeline)return;
  setTimeline(next);
}
function setTimeline(next,{persist=false}={}){
  if(drawer)closeDrawer(false);
  timeline=next;
  renderMail();
  listEl.scrollTop=0;
  if(persist){
    try{
      localStorage.setItem(VIEW_KEY,timeline?'timeline':'recipient');
      window.OrreryPrefs?.flush();
    }catch(_){/* preference unavailable */}
  }
}

function paintPortrait(group){
  const {name,heading,fallback}=group;
  const previous=heading.firstElementChild;
  const avatar=name&&OC.renderPeerAvatar?.(name,previous===fallback?null:previous);
  const next=avatar||fallback;
  if(!avatar&&name){const label=initials(name);if(fallback.textContent!==label)fallback.textContent=label;}
  if(next!==previous){
    next.setAttribute('aria-hidden','true');
    previous.replaceWith(next);
  }
  if(peerEnabled()&&isRemotePeerParty(group.party)){
    configureRemotePeerButton(heading,name,group.party);
    return;
  }
  if(heading.classList.contains('mail-peer-remote')||heading.dataset.peerRemote==='1'){
    heading.classList.remove('mail-peer-remote');
    delete heading.dataset.peerRemote;
    heading.onclick=null;
  }
  OC.configureReaderAgentButton(heading,name);
  if(group.partyLabel){
    const action=heading.disabled?'':'. Open the reader';
    const label=group.partyLabel.ariaLabel+action;
    if(heading.getAttribute('aria-label')!==label)heading.setAttribute('aria-label',label);
    if(heading.title!==label)heading.title=label;
  }
}
function makeGroup(name,party=null){
  const el=document.createElement('section');
  el.className='mail-assignee';
  const resolvedParty=peerEnabled()?peerPartyForName(name,party):null;
  const partyLabel=peerEnabled()?peerPartyLabel(resolvedParty):null;
  const glyphHtml=partyLabel&&partyLabel.glyph
    ?'<span class="mail-machine-glyph" aria-hidden="true">'+E(partyLabel.glyph)+'</span>'
    :'';
  const qualified=partyLabel&&partyLabel.machineName?
    glyphHtml+
    '<span class="mail-peer-name">'+E(name)+'</span>'+
    '<span class="mail-machine-name">'+E('('+partyLabel.machineName+')')+'</span>':
    '<span>'+E(name||'No direct recipient')+'</span>';
  const described=partyLabel?' aria-label="'+E(partyLabel.ariaLabel)+'"':'';
  const remoteAttr=resolvedParty&&isRemotePeerParty(resolvedParty)?' data-peer-remote="1"':'';
  const keyAttr=resolvedParty&&peerPartyKeyOf(resolvedParty)?' data-party-key="'+E(peerPartyKeyOf(resolvedParty))+'"':'';
  el.innerHTML='<h3 class="mail-assignee-name"><button class="mail-assignee-peer" type="button"'+described+remoteAttr+keyAttr+'>'+
    '<span class="mail-assignee-fallback" aria-hidden="true"></span>'+qualified+'</button></h3>'+
    '<div class="mail-assignments"></div>';
  const group={name,party:resolvedParty,partyLabel,el,heading:el.querySelector('.mail-assignee-peer'),
    fallback:el.querySelector('.mail-assignee-fallback'),list:el.lastElementChild};
  paintPortrait(group);
  return group;
}
function makeRow(assignment){
  const el=document.createElement('article');
  el.className='mail-assignment';
  el.innerHTML='<div class="mail-request">'+mailRowAction()+'</div>'+
    '<div class="mail-reply" title="Open reply" hidden>'+mailRowAction()+'</div>';
  const row={el,request:el.firstElementChild,reply:el.lastElementChild,history:null,assignment};
  row.request.addEventListener('click',()=>openThread(row.assignment,row.request.firstElementChild));
  row.reply.addEventListener('click',()=>openThread(row.assignment,row.reply.firstElementChild,latestReply(row.assignment)));
  bindRoute(row.request,()=>assignmentRoute(row.assignment));
  bindRoute(row.reply,()=>messageRoute(latestReply(row.assignment)));
  return row;
}
function latestReply(assignment){
  const confirmed=assignment.replies.at(-1),possible=assignment.inferred.at(-1);
  return possible&&(!confirmed||chronological(possible,confirmed)>0)?possible:confirmed;
}
function sameItems(left,right){
  if(left===right)return true;
  return Boolean(left&&right&&left.length===right.length&&left.every((item,index)=>item===right[index]));
}
function paintRow(row,assignment){
  const previous=row.assignment;
  row.assignment=assignment;
  const {request,replies}=assignment;
  const latest=latestReply(assignment),received=Boolean(replies.length),awaitsReply=expectsReply(assignment);
  const direct=assignmentRoute(assignment).recipients;
  const missing=undelivered(request,direct.length?direct:recipientNames(request));
  if(row.request.markup&&request===previous.request&&latest===latestReply(previous)&&
    received===Boolean(previous.replies.length)&&missing===row.missing&&
    sameItems(assignment.deliveries,previous.deliveries))return;
  row.missing=missing;
  const state=!assignment.recipient?'No direct recipient':!awaitsReply?'Self-addressed notice':
    received?'Reply received':'Awaiting a reply';
  const sender=request.sender||'Unknown sender';
  const senderText=peerPartyText(sender,request.senderParty);
  const urgency=[request,latest].some(m=>m&&highImportance(m.importance));
  const targets=direct.length?direct.map(name=>request.recipients.find(recipient=>
    recipient.name===name&&(!assignment.recipientParty||!recipient.party_key||
      recipient.party_key===assignment.recipientParty.party_key))||{name,kind:'to'}):request.recipients;
  const recipients=targets.map(recipient=>peerPartyText(recipient.name,recipient)).join(', ')||'no direct recipient';
  const action=awaitsReply?'Open request':'Open message';
  const label=`${action}: ${titleFor(request)}, ${senderText} to ${recipients}. ${state}${urgency?', high importance':''}`;
  if(row.label!==label){
    row.request.firstElementChild.setAttribute('aria-label',label);
    row.label=label;
  }
  const title=action+'. '+state+(missing&&'. '+missing); // the button lies over the word
  if(row.request.title!==title)row.request.title=title;
  const parties=routePeople(request.sender,targets,true,request.senderParty);
  const senderLine='<span class="mail-requester">'+parties+timeHtml(request.ts)+'</span>'+undeliveredHtml(missing);
  const delivery=timeline?'<span class="mail-timeline-start">'+senderLine+
    (request.excerpt?'<span class="thread-excerpt">'+E(request.excerpt)+'</span>':'')+'</span>':senderLine;
  const status=peerDeliveryRow(peerStatusInfo(request),request);
  const requestHtml='<span class="mail-state'+(received?' replied':'')+(urgency?' important':'')+
    (awaitsReply?'':' no-reply')+'" aria-hidden="true"></span>'+
    '<span class="mail-subject">'+E(titleFor(request))+'</span><span class="mail-open">'+icon('open')+'</span>'+
    delivery+status;
  paintPeerMarkup(row.request,requestHtml);
  if(timeline)return;
  if(row.reply.hidden!==!latest)row.reply.hidden=!latest;
  if(!latest)return;
  const inferred=assignment.inferred.includes(latest);
  row.reply.title=inferred?'Open possible reply':'Open reply';
  row.reply.firstElementChild.setAttribute('aria-label',row.reply.title+': '+titleFor(latest));
  const replyHtml=routePeople(latest.sender,latest.recipients,true,latest.senderParty)+timeHtml(latest.ts)+
    peerDeliveryRow(peerStatusInfo(latest),latest)+
    '<span class="mail-reply-excerpt">'+replyExcerpt(latest,inferred)+'</span>';
  paintPeerMarkup(row.reply,replyHtml);
}
function paintTimelineReplies(row){
  const entries=threadEntries(row.assignment);
  if(sameItems(entries,row.entries))return;
  row.entries=entries;
  if(row.history)row.history.hidden=!entries.length;
  if(!entries.length)return;
  if(!row.history){
    row.history=document.createElement('div');
    row.history.className='mail-timeline-replies';
    row.el.appendChild(row.history);
    row.history.addEventListener('click',event=>{
      const item=event.target.closest('[data-reply]');
      const message=item&&row.entries.find(m=>m.key===item.dataset.reply);
      if(message)openThread(row.assignment,item.firstElementChild,message);
    });
  }
  const inferred=new Set(row.assignment.inferred);
  const markup=entries.map(message=>replyHtml(message,inferred.has(message),true)).join('');
  const focused=row.history.contains(document.activeElement)?document.activeElement.closest('[data-reply]')?.dataset.reply:null;
  if(!paintPeerMarkup(row.history,markup))return;
  for(const item of row.history.children){
    item.title='Open message';
    bindRoute(item,()=>messageRoute(row.entries.find(m=>m.key===item.dataset.reply)));
    if(item.dataset.reply===focused)item.firstElementChild.focus({preventScroll:true});
  }
}
function reconcile(parent,want){
  const keep=new Set(want);
  for(const old of [...parent.children]){if(!keep.has(old))old.remove();}
  let next=parent.firstElementChild;
  for(const node of want){
    if(node!==next)parent.insertBefore(node,next);
    next=node.nextElementSibling;
  }
}
function renderMail({animate=false,fresh=new Set()}={}){
  if(paneWindow&&!mailPhoneOpen()){
    syncMailPhone();
    return;
  }
  const attentionCount=peerEnabled()?peerAttentionMessages(peerSnapshot()).length:0;
  attentionBadge.hidden=!peerEnabled();
  if(peerEnabled()){
    attentionBadge.querySelector('.mail-attention-count').textContent=String(attentionCount);
    attentionBadge.setAttribute('aria-pressed',String(attentionOnly));
    attentionBadge.classList.toggle('is-on',attentionOnly);
    attentionBadge.title='Pending and needs attention ('+attentionCount+')';
    attentionBadge.setAttribute('aria-label','Pending and needs attention: '+attentionCount+
      '. Show only messages that need attention.');
  }
  syncMailPhone();
  const filters=[
    activePairParties?activePairParties.map(party=>peerFilterText(party)).join(' ↔ '):(activePair?activePair.join(' ↔ '):''),
    activePeerParty?peerFilterText(activePeerParty):activeFilter,
    attentionOnly?'Pending & Needs attention':'',
    waitingOnly?'Awaiting a reply':'',
  ].filter(Boolean);
  const filtered=filters.length>0;
  filterSummary.hidden=!filtered;
  if(filtered){
    const label=filters.join(' · ');
    filterLabel.textContent=label;
    clearFilter.title=label+' · Clear mail filters';
    clearFilter.setAttribute('aria-label','Clear mail filters: '+label);
  }
  const visible=assignmentsForView(visibleAssignments());
  const focus=cardsEl.contains(document.activeElement)?document.activeElement:null;
  const moving=animate?OC.railPositions([
    ...[...groupsByName.values()].map(group=>group.el),
    ...[...rowsByKey.values()].map(row=>row.el)
  ],listEl):null;
  const groups=new Map(),used=new Set(),arrivals=new Set(),timelineRows=[];
  for(const a of visible){
    const existing=rowsByKey.get(a.key);
    const row=existing||makeRow(a);
    const lastReply=existing&&latestReply(existing.assignment)?.key;
    const latest=latestReply(a);
    rowsByKey.set(a.key,row);
    used.add(a.key);
    paintRow(row,a);
    if(timeline){
      paintTimelineReplies(row);
      timelineRows.push(row.el);
      if(!existing&&fresh.has(a.request.key))arrivals.add(row.el);
      else if(latest&&lastReply!==latest.key&&fresh.has(latest.key)){
        const button=row.history?.querySelector('[data-reply="'+CSS.escape(latest.key)+'"]');
        if(button)arrivals.add(button);
      }
      continue;
    }
    const groupKey=peerGroupKey(a)||a.recipient;
    const newGroup=!groupsByName.has(groupKey);
    const group=groupsByName.get(groupKey)||makeGroup(a.recipient,a.recipientParty);
    groupsByName.set(groupKey,group);
    if(!groups.has(group))groups.set(group,[]);
    groups.get(group).push(row.el);
    if((newGroup||!existing)&&fresh.has(a.request.key))arrivals.add(newGroup?group.el:row.el);
    else if(latest&&lastReply!==latest.key&&fresh.has(latest.key))arrivals.add(row.reply);
  }
  for(const [group,rows] of groups)reconcile(group.list,rows);
  const visibleGroups=new Set(groups.keys());
  for(const [name,group] of groupsByName)if(!visibleGroups.has(group))groupsByName.delete(name);
  for(const key of rowsByKey.keys())if(!used.has(key))rowsByKey.delete(key);
  const display=timeline?timelineRows:[...groups.keys()].map(group=>group.el);
  if(!display.length){
    const empty=cardsEl.querySelector('.mailempty')||document.createElement('p');
    empty.className='mailempty';
    const text=attentionOnly?'No messages need attention':filtered?'No matching requests':'No agent mail yet';
    if(empty.textContent!==text)empty.textContent=text;
    display.push(empty);
  }
  reconcile(cardsEl,display);
  if(focus?.isConnected&&focus!==document.activeElement)focus.focus({preventScroll:true});
  else if(focus&&!cardsEl.contains(document.activeElement)){hoveredRoute=focusedRoute=null;emitRoute();}
  if(moving)OC.railMoveRows(moving);
  if(arrivals.size){
    const revealed=[...arrivals].filter(node=>!arrivals.has(node.parentElement.closest('.mail-assignee')));
    cardsEl.querySelectorAll('.mail-arrival-still').forEach(node=>node.classList.remove('mail-arrival-still'));
    if(motion.matches)revealed.forEach(node=>node.classList.add('mail-arrival-still'));
    else OC.railRevealRows(revealed,listEl);
  }
  if(drawer)paintDrawerTerminal();
  document.dispatchEvent(new CustomEvent('oc:mail-state',{detail:{
    filterActive:!filterSummary.hidden,filterOpen:!filterEl.hidden,timeline,
    peerEnabled:peerEnabled(),attentionOnly,attentionCount}}));
}
function ingest(list,{live=false}={}){
  const fresh=new Set();
  for(const raw of Array.isArray(list)?list:[]){
    const next=normalizeMessage(raw);
    if(!next)continue;
    if(live&&seeded&&!byId.has(next.key))fresh.add(next.key);
    mergeMessage(next);
  }
  arrived(fresh.size);
  renderMail({animate:fresh.size>0,fresh});
  // The record follows a Mail within seconds: ask now for the Mail before it, and once more on a later roster tick.
  terminalCheckAt=Date.now()+10000;
  void readTerminalDelivery();
}
function rebuildPeerParties(snapshot){
  peerAgentsCache=Array.isArray(snapshot&&snapshot.agents)
    ?snapshot.agents.filter(agent=>agent&&agent.shareable!==false).map(peerDisplayParty):[];
  peerPartyByName.clear();
  for(const agent of peerAgentsCache){
    if(!peerPartyByName.has(agent.name))peerPartyByName.set(agent.name,[]);
    peerPartyByName.get(agent.name).push(agent);
  }
}
function refreshPeerDrawer(){
  if(!drawer)return;
  if([drawer.request,drawer.message].some(item=>item?.peer&&!byId.has(item.key))){
    closeDrawer(false);
    return;
  }
  const requested=drawer.request?.key||drawer.assignment?.request?.key;
  const list=assignments();
  const updated=list.find(assignment=>assignment.key===drawer.assignment?.key)||
    list.find(assignment=>assignment.request.key===requested);
  if(updated){
    drawer.assignment=updated;
    drawer.request=updated.request;
    drawer.entries=threadEntries(updated);
  }
  if(drawer.message)drawer.message=byId.get(drawer.message.key)||drawer.message;
  renderDrawer();
}
function peerSignature(snapshot,localMachine){
  try{
    return JSON.stringify({
      localMachine:localMachine||peerLocalMachineName(),
      agents:(snapshot&&snapshot.agents)||[],
      messages:peerVisibleMessages(snapshot).map(message=>[
        message.id,message.subject,message.created_ts,message.ts,message.sender_party,message.recipients,
        message.delivery_state,message.resolution_state,
        message.last_checked_at,message.closed_at,message.body_md,
      ]),
    });
  }catch(_){return '';}
}
function syncPeerMail(snapshot=null){
  syncMailPhone();
  if(!peerEnabled()){
    const hadOpenFilter=!filterEl.hidden;
    const hadPeerFilterMenu=Boolean(hadOpenFilter&&[...filterEl.children]
      .some(btn=>btn.textContent.startsWith('Pending & Needs attention')));
    const peerNames=new Set(peerAgentsCache.map(agent=>agent&&agent.name).filter(Boolean));
    const hadPeerFilter=Boolean(activePeerParty||activePairParties||attentionOnly||
      (activeFilter&&peerNames.has(activeFilter)&&![...byId.values()].some(m=>!m.peer&&includesAgent(m,activeFilter))));
    const hadPeerState=Boolean(peerMessages.size||peerAgentsCache.length||hadPeerFilter||
      hadPeerFilterMenu||confirmingPeers.size||peerActionNotices.size);
    lastPeerSignature='';
    lastPeerLocalMachine='';
    lastPeerData=null;
    const openPeerDrawer=Boolean(drawer&&[drawer.request,drawer.message,
      ...(drawer.entries||[])].some(message=>message&&message.peer));
    for(const key of peerMessages.keys())byId.delete(key);
    peerMessages.clear();
    peerAgentsCache=[];
    peerPartyByName.clear();
    if(activePeerParty){
      activePeerParty=null;
      activeFilter='';
    }else if(activeFilter&&peerNames.has(activeFilter)&&![...byId.values()].some(m=>includesAgent(m,activeFilter))){
      activeFilter='';
    }
    if(activePairParties){
      activePairParties=null;
      activePair=null;
    }
    attentionOnly=false;
    confirmingPeers.clear();
    peerActionNotices.clear();
    if(hadOpenFilter){
      renderFilterChoices();
      if(hadPeerState)setFilterOpen(false);
    }
    if(hadPeerState){
      forcePeerRepaint();
      groupsByName.clear();
    }
    if(openPeerDrawer)closeDrawer(false);
    else if(hadPeerState)renderMail();
    return;
  }
  const data=snapshot||peerSnapshot();
  const localMachine=peerLocalMachineName();
  // The live fixture retains its read-only peek until the peer data changes.
  const peek=data&&typeof peerModule()?.peekSnapshot==='function'&&(!snapshot||data===peerSnapshot())?data:null;
  const signature=peek&&peek===lastPeerData&&localMachine===lastPeerLocalMachine&&lastPeerSignature||peerSignature(data,localMachine);
  lastPeerData=data;
  if(signature&&signature===lastPeerSignature){
    if(drawer)refreshPeerDrawer();
    return;
  }
  const localMachineChanged=lastPeerLocalMachine!==localMachine;
  const notify=lastPeerSignature&&!localMachineChanged;
  lastPeerSignature=signature;
  lastPeerLocalMachine=localMachine;
  rebuildPeerParties(data);
  const seen=new Set();
  for(const raw of peerVisibleMessages(data)){
    const next=peerMessageFromRaw(raw);
    if(!next)continue;
    const prior=byId.get(next.key);
    if(!prior&&notify)arrived(1);
    if(next.body_md===null&&prior&&samePeerMail(prior,next)){
      next.body_md=prior.body_md;
      next.bodyTruncated=prior.bodyTruncated;
    }
    seen.add(next.key);
    peerMessages.set(next.key,raw);
    byId.set(next.key,next);
  }
  for(const key of [...peerMessages.keys()]){
    if(seen.has(key))continue;
    peerMessages.delete(key);
    byId.delete(key);
    const externalId=String(key).slice(PEER_KEY.length);
    confirmingPeers.delete(externalId);
    peerActionNotices.delete(externalId);
  }
  if(localMachineChanged){
    forcePeerRepaint();
    groupsByName.clear();
  }
  renderMail();
  if(!filterEl.hidden)renderFilterChoices();
  if(drawer)refreshPeerDrawer();
  if(activePairParties||activePair)void loadPairRemoteMail();
}
function forcePeerRepaint(){
  for(const row of rowsByKey.values()){
    row.request.markup=null;
    row.reply.markup=null;
    row.entries=null;
    if(row.history)row.history.markup=null;
  }
}
function openPeerMail(party){
  if(!peerEnabled()||!party||typeof party!=='object')return false;
  const key=peerPartyKeyOf(party);
  const name=text(party.name||party.agent_name||party.display_name);
  const resolved=key?(peerPartyByKey(key)||party):party;
  activePeerParty={key,name,party:resolved.party||resolved};
  activeFilter=name;
  activePair=null;
  activePairParties=null;
  waitingOnly=false;
  attentionOnly=false;
  clearedAgent='';
  setFilterOpen(false);
  if(phoneMedia.matches&&!mailPhoneOpen())setMailPhone(true,{focus:false});
  renderMail({animate:true});
  const matches=assignments().filter(assignment=>peerAssignmentUsesParty(assignment,key,name));
  if(matches.length===1){
    const sameOpen=Boolean(drawer&&drawer.request&&drawer.request.key===matches[0].request.key);
    if(!sameOpen){
      const row=[...rowsByKey.values()].find(item=>item.assignment&&
        (item.assignment.key===matches[0].key||item.assignment.request.key===matches[0].request.key));
      openThread(matches[0],row?.request?.firstElementChild||cardsEl);
    }
  }else{
    if(drawer)closeDrawer(false);
    listEl.scrollTop=0;
  }
  return true;
}
function runPeerAction(action,id){
  const fixture=peerModule(),raw=peerMessages.get(PEER_KEY+id);
  if(!fixture||!raw)return;
  if(action==='check_receipt'){
    peerActionNotices.delete(id);
    const result=fixture.applySyntheticAction(action,{id});
    if(result&&result.ok&&result.message){
      const checkResult=result.message.last_check_result||'NOT_OBSERVED';
      const notices={
        NOT_OBSERVED:'Receipt check: NOT_OBSERVED — delivery status remains unknown (read-only; not resent).',
        QUERY_EXPIRED:'Receipt check: QUERY_EXPIRED — query window ended; delivery status remains unknown.',
        DELIVERED:'Receipt check: DELIVERED — confirmed in recipient inbox.',
      };
      peerActionNotices.set(id,notices[checkResult]||('Receipt check: '+checkResult));
    }
    forcePeerRepaint();
    syncPeerMail(result&&result.snapshot?result.snapshot:null);
    renderMail();
    if(drawer)renderDrawer();
    return;
  }
  if(action==='close_incident'){
    peerActionNotices.delete(id);
    const result=fixture.applySyntheticAction(action,{id,reason:'Closed from the Mail preview after operator review.'});
    forcePeerRepaint();
    syncPeerMail(result&&result.snapshot?result.snapshot:null);
    return;
  }
  if(action==='new_delivery_confirm'){
    peerActionNotices.delete(id);
    confirmingPeers.add(id);
    forcePeerRepaint();
    renderMail();
    if(drawer)renderDrawer();
    return;
  }
  if(action==='new_delivery_cancel'){
    peerActionNotices.delete(id);
    confirmingPeers.delete(id);
    forcePeerRepaint();
    renderMail();
    if(drawer)renderDrawer();
    return;
  }
  if(action==='new_delivery_confirm_commit'){
    const recipient=(raw.recipients||[])[0]||{};
    const party=recipient.party||{
      v:1,mail_instance_id:recipient.machine_id,agent_id:recipient.agent_id,
    };
    const result=fixture.applySyntheticAction('new_delivery_confirm',{
      confirmed:true,
      recipient:party,
      recipientKey:recipient.party_key,
      sender_party:raw.sender_party||null,
      subject:raw.subject,
      body_md:raw.body_md,
      thread_key:raw.thread_key||null,
      origin_thread_id:raw.thread_key&&raw.thread_key.origin_thread_id,
    });
    confirmingPeers.delete(id);
    if(!result||!result.ok){
      const reasons={
        address_confirmation_pending:'Address confirmation is pending. A new delivery was not created.',
        address_confirmation_expired:'Address confirmation expired. A new delivery was not created.',
        recipient_unconfirmed:'The recipient could not be confirmed. A new delivery was not created.',
      };
      peerActionNotices.set(id,reasons[result&&result.reason]||
        'A new delivery was not created. Check the recipient and try again.');
      forcePeerRepaint();
      renderMail();
      if(drawer)renderDrawer();
      return;
    }
    const createdRef=result.message&&result.message.reference_id?result.message.reference_id:'new delivery';
    peerActionNotices.set(id,'Created new delivery '+createdRef+' (Queued).');
    forcePeerRepaint();
    syncPeerMail(result&&result.snapshot?result.snapshot:null);
    renderMail();
    if(drawer)renderDrawer();
    return;
  }
}
function peerHtml(name,fallback,title='',party=null){
  if(!name)return '<span class="mail-peer"><span>'+E(fallback)+'</span></span>';
  const resolved=peerEnabled()?peerPartyForName(name,party):null;
  const label=resolved&&peerEnabled()?peerPartyLabel(resolved):null;
  const avatarLabel=E(name);
  const delivery=title?' data-delivery="'+E(title)+'"':'';
  const remoteAttr=resolved&&peerEnabled()&&isRemotePeerParty(resolved)?' data-peer-remote="1"':'';
  if(label&&label.machineName){
    const glyphHtml=label.glyph
      ?'<span class="mail-machine-glyph" aria-hidden="true">'+E(label.glyph)+'</span>'
      :'';
    return '<button type="button" class="mail-peer mail-peer-qualified"'+delivery+remoteAttr+
      ' data-party-key="'+E(peerPartyKeyOf(resolved)||name)+'" aria-label="'+E(label.ariaLabel)+'">'+
      '<span class="mail-peer-avatar" aria-hidden="true" data-mail-peer="'+avatarLabel+'"></span>'+
      '<span class="mail-party">'+glyphHtml+
      '<span class="mail-peer-name">'+avatarLabel+'</span>'+
      '<span class="mail-machine-name">'+E('('+label.machineName+')')+'</span></span></button>';
  }
  return '<button type="button" class="mail-peer"'+delivery+remoteAttr+'>'+
    '<span class="mail-peer-avatar" aria-hidden="true" data-mail-peer="'+avatarLabel+'"></span>'+
    '<span>'+avatarLabel+'</span></button>';
}
function routePeople(sender,recipients,compact=false,senderParty=null){
  const shown=compact?recipients.slice(0,1):recipients;
  const destinations=shown.map(recipient=>
    peerHtml(recipient.name,'No direct recipient',recipient.kind==='to'?'':text(recipient.kind).toUpperCase(),
      recipient));
  if(compact&&recipients.length>1){
    const title='Other recipients: '+recipients.slice(1).map(({name})=>name).join(', ');
    destinations.push('<span class="mail-route-more" role="img" title="'+E(title)+'" aria-label="'+E(title)+'">+'+(recipients.length-1)+'</span>');
  }
  return '<span class="mail-route'+(compact?' mail-route-compact':'')+'">'+
    peerHtml(sender,'Unknown sender','',senderParty)+icon('arrow')+
    '<span class="mail-route-recipients">'+(destinations.join(' ')||peerHtml('','No direct recipient'))+'</span></span>';
}
function routeHtml(message,compact=false){
  return '<div class="drawer-route">'+
    routePeople(message.sender,message.recipients,compact,message.senderParty)+timeHtml(message.ts)+'</div>';
}
function mailRowAction(label=''){
  return '<button class="mail-row-open" type="button" aria-haspopup="dialog" aria-label="'+E(label)+'"></button>';
}
function detailHtml(message){
  const info=peerStatusInfo(message);
  return routeHtml(message)+'<h2>'+E(titleFor(message))+'</h2>'+
    peerDeliveryDetail(info,message)+'<div class="mail-md conversation-text"></div>'+
    (message.bodyTruncated?'<p class="drawer-empty">Message truncated.</p>':'');
}
function renderDrawerBody(message){
  const host=drawerBody.querySelector('.mail-md');
  // A peer snapshot row already shows its subject as the heading. When the
  // snapshot carried no body, leave the body area empty instead of repeating
  // the subject there.
  const body=message.peer?(text(message.body_md)||''):(message.body_md??message.excerpt);
  if(paintedBody?.host===host&&paintedBody.body===body&&paintedBody.key===message.key)return;
  const item={host,body,key:message.key};paintedBody=item;
  host.textContent=body||(message.peer?'':'No message text');
  host.classList.toggle('md-empty',!body);
  host.classList.remove('conversation-markdown');
  if(!body)return;
  loadCockpitMarkdown().then(()=>{
    if(paintedBody!==item)return;
    const markdown=window.OrreryConversationMarkdown;
    host.replaceChildren();host.classList.add('conversation-markdown');
    markdown.renderDocument(body,host,{codeControls:true});
    if(!observingPaths){
      markdown.observePaths(drawerBody,new OrreryConversationSource.Source());
      observingPaths=true;
    }
  },()=>{if(paintedBody===item)paintedBody=null;});
}
function replyHtml(message,inferred=false,compact=false){
  const info=peerStatusInfo(message);
  return '<div class="thread-item" data-reply="'+E(message.key)+'">'+mailRowAction('Open message: '+titleFor(message))+
    routeHtml(message,compact)+peerDeliveryRow(info,message)+
    '<span class="thread-excerpt">'+replyExcerpt(message,inferred)+'</span></div>';
}
function replyExcerpt(message,inferred){
  const mark=inferred?linkMark('Possible reply (linked by delivery direction)','reverse')+' ':'';
  return mark+E(message.excerpt||titleFor(message));
}
function threadEntries(assignment){
  return [...assignment.followups,...assignment.replies,...assignment.inferred].sort(chronological);
}

function linkMark(label,symbol,className=''){
  const css=className?' class="'+className+'"':'';
  return '<span'+css+' role="img" title="'+label+'" aria-label="'+label+'">'+icon(symbol)+'</span>';
}
function drawerLinkSource(assignment,message=null){
  const threaded=assignment.replies.length>0||assignment.followups.length>0;
  const inferred=message?assignment.inferred?.some(item=>item.key===message.key):assignment.inferred?.length;
  if(inferred){
    const label=threaded&&!message?'Linked by thread and inferred delivery direction':'Linked by reverse delivery direction (inferred)';
    return linkMark(label,'reverse','drawer-link-source');
  }
  return threaded?linkMark('Linked by thread','thread','drawer-link-source'):'';
}

// Kept out of the body's markup, so a word that comes later does not draw the text again.
function paintDrawerTerminal(){
  const {message,request,assignment}=drawer,shown=message||request||assignment.request,names=recipientNames(shown);
  drawerBody.querySelector('.mail-terminal')?.remove();
  drawerBody.querySelector('.drawer-route')?.insertAdjacentHTML('afterend',
    undeliveredHtml(undelivered(shown,names))||shownHtml(shown,names));
}
function renderDrawer({initial=false}={}){
  const state=drawer;
  if(!state)return;
  paintGraph();
  emitRoute();
  const focused=document.activeElement;
  const focusAction=drawerHead.contains(focused)?focused.dataset.action:'';
  const focusReply=drawerChain.contains(focused)?focused.closest('[data-reply]')?.dataset.reply:'';
  const {message,assignment,entries}=state;
  const head=drawerLinkSource(assignment,message)+(message?control('thread','Back to request','thread'):'')+
    control('close','Close mail','close');
  if(drawerHead.markup!==head){drawerHead.innerHTML=head;drawerHead.markup=head;}
  const shown=message||state.request||assignment.request;
  const body=detailHtml(shown)+
    (state.failed?'<p class="drawer-empty" role="status">Could not load the full message. Reopen it to retry.</p>':'');
  const previousBody=paintedBody;
  paintPeerMarkup(drawerBody,body);
  paintDrawerTerminal();
  if(initial)void readTerminalDelivery([shown]);
  renderDrawerBody(shown);
  if(previousBody!==paintedBody)cancelPathPreview();
  drawerChain.hidden=Boolean(message||!entries.length);
  const inferred=new Set(assignment.inferred);
  const chain=entries.map(item=>replyHtml(item,inferred.has(item))).join('');
  if(paintPeerMarkup(drawerChain,chain)){
    drawerChain.querySelectorAll('[data-reply]').forEach(item=>{
      bindRoute(item,()=>messageRoute(drawer?.entries.find(m=>m.key===item.dataset.reply)));
    });
  }
  if(initial||!focused?.isConnected){
    const next=(focusAction&&drawerHead.querySelector('[data-action="'+focusAction+'"]'))||
      (!drawerChain.hidden&&focusReply&&[...drawerChain.children].find(item=>item.dataset.reply===focusReply)?.firstElementChild)||
      drawerHead.querySelector('[data-action="close"]');
    next.focus({preventScroll:true});
  }
}
function anchorClip(anchor){
  if(!anchor?.isConnected||!anchor.getClientRects().length)return null;
  const a=anchor.getBoundingClientRect(),b=drawerEl.getBoundingClientRect();
  return `inset(${Math.max(0,a.top-b.top)}px ${Math.max(0,b.right-a.right)}px ${Math.max(0,b.bottom-a.bottom)}px ${Math.max(0,a.left-b.left)}px round 8px)`;
}
function morphDrawer(anchor,open){
  clearTimeout(drawerMotionTimer);
  drawerMotion?.cancel();
  drawerEl.inert=!open;
  if(document.hidden){
    drawerEl.hidden=!open;
    return;
  }
  const origin=anchorClip(anchor);
  const frames=!motion.matches&&origin
    ?[{clipPath:origin,opacity:.35},{clipPath:'inset(0 round 0px)',opacity:1}]
    :[{opacity:0},{opacity:1}];
  const duration=motion.matches?90:open?260:215;
  const animation=drawerEl.animate(open?frames:frames.reverse(),{
    duration,easing:'cubic-bezier(.2,.8,.2,1)',fill:'both'
  });
  drawerMotion=animation;
  const finish=()=>{
    if(drawerMotion!==animation)return;
    clearTimeout(drawerMotionTimer);
    if(!open&&!drawer)drawerEl.hidden=true;
    drawerMotion=null;
    animation.cancel();
  };
  animation.onfinish=finish;
  // A hidden or occluded compositor can suspend frame callbacks mid-close.
  drawerMotionTimer=setTimeout(finish,duration+75);
}
async function fetchJson(url){
  try{
    const response=await fetch(url,{cache:'no-store'});
    if(!response.ok)return null;
    const data=await response.json();
    return data&&data.ok!==false?data:null;
  }catch(_){return null;}
}
function samePeerMail(a,b){
  return a?.peer&&b?.peer&&a.peerId===b.peerId&&a.ts===b.ts&&a.subject===b.subject&&a.sender===b.sender&&
    a.peer.synthetic===b.peer.synthetic&&a.senderParty?.machine_id===b.senderParty?.machine_id&&
    pairValueKey(a.senderParty)===pairValueKey(b.senderParty)&&
    a.recipients.length===b.recipients.length&&a.recipients.every((r,i)=>
      pairValueKey(r)===pairValueKey(b.recipients[i])&&r.kind===b.recipients[i].kind&&
      r.name===b.recipients[i].name&&r.machine_id===b.recipients[i].machine_id);
}
function mailMachine(party){
  const instance=party?.party?.mail_instance_id;
  return lastPeerData?.machines?.find(m=>(party?.machine_id&&m.id===party.machine_id)||
    (instance&&m.mail_instance_id===instance));
}
function mailSourceKey(name){
  return text(name).replace(/@[^@]+$/,suffix=>suffix.toLowerCase());
}
async function remoteMailBody(message,machine,source,target){
  const base='/telemetry/peer-relay/'+encodeURIComponent(machine)+'/view/';
  const windows=Date.now()/1000-message.ts<23*3600?['day','all']:['all'];
  for(const window of windows){
    const query=new URLSearchParams({window,a:source,b:target,direction:'forward'});
    const page=await fetchJson(base+'mail?'+query);
    if(!Array.isArray(page?.events))return null;
    // The receiver records both timestamps in whole seconds. Pages are newest first.
    if(page.next_cursor&&!(page.events.at(-1)?.event_at<message.ts))return null;
    const matches=e=>e?.event_at===message.ts&&e.target===target&&
      mailSourceKey(e.source)===mailSourceKey(source);
    const events=page.events.filter(matches);
    if(!events.length)continue;
    if(events.length>5)return null;
    // Only content reads support qualified senders. Every candidate must be
    // resolved before a matching subject can be considered unique.
    let match=null;
    for(const event of events){
      if(!event.key)return null;
      const detail=await fetchJson(base+'message?'+new URLSearchParams({window,event:event.key}));
      if(detail?.event?.key!==event.key||!matches(detail.event)||detail.subject_truncated||
         typeof detail.subject!=='string'||typeof detail.body!=='string')return null;
      if(detail.subject!==message.subject)continue;
      if(match)return null;
      match=detail;
    }
    return match;
  }
  return null;
}
async function peerMailBody(message){
  const sender=mailMachine(message.senderParty);
  const slug=m=>m?.slug||m?.peer_id||m?.name;
  for(const recipient of message.recipients){
    const machine=mailMachine(recipient);
    if(machine?.isLocal===true){
      const id=edgeMailId(message,recipient);
      if(!id)continue;
      const row=byId.get(id)?.body_md!=null?byId.get(id):
        (await fetchJson('/telemetry/mail/message?id='+id))?.message;
      if(String(row?.id)===id&&row.subject===message.subject&&typeof row.body_md==='string')return {body:row.body_md};
    }else if(slug(machine)&&slug(sender)){
      const source=pairBareName(message.senderParty)+(sender===machine?'':'@'+slug(sender));
      const body=await remoteMailBody(message,slug(machine),source,pairBareName(recipient));
      if(body!==null)return body;
    }
  }
  return null;
}
async function messageBody(message){
  if(message.body_md!==null||message.peer?.synthetic===true)return message;
  if(message.peer){
    const detail=await peerMailBody(message);
    return detail?{...message,body_md:detail.body,bodyTruncated:detail.body_truncated===true}:message;
  }
  const data=await fetchJson('/telemetry/mail/message?id='+encodeURIComponent(message.id));
  const normalized=normalizeMessage(data?.message);
  return normalized?mergeMessage(normalized):null;
}
// Commit only to the delivery still selected after the asynchronous read.
function applyPeerBody(state,slot,result){
  const current=byId.get(result.key);
  if(!samePeerMail(current,result)||!samePeerMail(state[slot],result))return;
  if(current.body_md===null&&result.body_md!==null){
    current.body_md=result.body_md;
    current.bodyTruncated=result.bodyTruncated;
  }
  state[slot]=current;
  renderDrawer();
}
async function openThread(assignment,anchor,selectedMessage=null){
  cancelPathPreview();
  setFilterOpen(false);
  const entries=threadEntries(assignment);
  const state={assignment,anchor,request:assignment.request,entries,message:null,failed:false};
  drawer=state;
  hoveredRoute=focusedRoute=null;
  drawerEl.hidden=false;
  drawerEl.inert=false;
  listEl.inert=true;
  if(selectedMessage)openReply(selectedMessage);
  else renderDrawer({initial:true});
  drawerScroll.scrollTop=0;
  morphDrawer(anchor,true);

  const synthetic=[assignment.request,...assignment.replies,...assignment.inferred,...assignment.followups]
    .some(message=>message&&message.peer);
  const threadKey=assignment.thread;
  const threadFetch=!synthetic&&threadKey?fetchJson('/telemetry/mail/thread?thread_id='+
    encodeURIComponent(threadKey)+'&limit=50'):null;
  // The thread endpoint only returns records bearing that thread key.
  const rootFetch=!synthetic&&isMessageId(threadKey)&&!byId.has(threadKey)?
    fetchJson('/telemetry/mail/message?id='+encodeURIComponent(threadKey)):null;
  const request=await messageBody(assignment.request);
  if(drawer!==state)return;
  if(assignment.request.peer)return applyPeerBody(state,'request',request);
  state.request=request||assignment.request;
  state.requestFailed=!request;
  if(!state.message){
    state.failed=state.requestFailed;
    renderDrawer();
  }
  const [thread,rootData]=await Promise.all([threadFetch,rootFetch]);
  if(drawer!==state)return;
  let fullRequest=request,original=assignment.request;
  const root=normalizeMessage(rootData?.message);
  if(root||Array.isArray(thread?.messages)){
    if(root)mergeMessage(root);
    for(const raw of Array.isArray(thread?.messages)?thread.messages:[]){
      const normalized=normalizeMessage(raw);
      if(normalized)mergeMessage(normalized);
    }
    const updatedAssignments=assignmentsForView(assignments());
    const updated=updatedAssignments.find(a=>a.key===assignment.key)||
      updatedAssignments.find(a=>assignmentRoute(a).recipients.includes(assignment.request.sender)&&
        a.replies.some(m=>m.key===assignment.request.key));
    if(updated){
      original=updated.request;
      if(original.key!==assignment.request.key)fullRequest=await messageBody(original);
      if(drawer!==state)return;
      state.assignment=updated;
      state.entries=threadEntries(updated);
    }
  }
  state.request=fullRequest||original;
  state.requestFailed=!fullRequest;
  if(!state.message){
    state.failed=state.requestFailed;
  }
  renderDrawer();
}
async function openReply(item){
  if(!item)return;
  const state=drawer,token=++replyRequest;
  state.message=item;state.failed=false;
  renderDrawer({initial:true});
  drawerScroll.scrollTop=0;
  const message=await messageBody(item);
  if(token!==replyRequest||drawer!==state)return;
  if(item.peer)return applyPeerBody(state,'message',message);
  state.message=message||item;state.failed=!message;
  renderDrawer();
}
function closeDrawer(restoreFocus=true){
  if(!drawer)return;
  cancelPathPreview();
  const {anchor}=drawer;
  ++replyRequest;
  drawer=null;
  hoveredRoute=focusedRoute=null;
  paintGraph();
  emitRoute();
  morphDrawer(anchor,false);
  listEl.inert=false;
  renderMail();
  if(restoreFocus)(anchor?.isConnected?anchor:filterTrigger)?.focus({preventScroll:true});
}
mailEl.addEventListener('click',event=>{
  const button=event.target.closest?.('[data-peer-action]');
  if(!button||!mailEl.contains(button))return;
  event.preventDefault();
  event.stopPropagation();
  runPeerAction(button.dataset.peerAction,button.dataset.peerId);
},true);
drawerEl.addEventListener('click',event=>{
  if(!drawer)return;
  const button=event.target.closest('button');
  if(button?.dataset.action==='close')closeDrawer();
  else if(button?.dataset.action==='thread'){
    ++replyRequest;drawer.message=null;drawer.failed=drawer.requestFailed;
    renderDrawer({initial:true});drawerScroll.scrollTop=0;
  }else{
    const reply=event.target.closest('[data-reply]');
    if(reply)openReply(drawer.entries.find(item=>item.key===reply.dataset.reply));
  }
});
function pathPreviewStatus(message){
  drawerPathStatus.textContent=message;drawerPathStatus.hidden=!message;
}
function cancelPathPreview(){
  pathPreview?.abort();pathPreview=null;pathPreviewStatus('');
}
async function previewPath(link){
  cancelPathPreview();
  const state=drawer,content=paintedBody,request=new AbortController(),path=link.dataset.localPath;
  pathPreview=request;
  const opener=()=>drawer===state&&paintedBody===content&&link.isConnected&&!drawerEl.inert?link:null;
  const isCurrent=()=>pathPreview===request&&!request.signal.aborted&&Boolean(opener());
  pathPreviewStatus('Opening preview…');
  try{
    await openMailFilePreview(path,{signal:request.signal,isCurrent,opener});
    if(isCurrent())pathPreviewStatus('');
  }catch(error){
    if(!isCurrent())return;
    if(typeof error.code==='string'&&error.code.startsWith('preview_')){
      pathPreviewStatus(error.code==='preview_path_denied'?'Reader could not preview this path safely.':error.message);
      await revealLocalPath(path,{literal:true});
    }else{
      pathPreviewStatus(error.code?error.message:'Could not load the Reader preview. Try again.');
    }
  }finally{if(pathPreview===request)pathPreview=null;}
}
function activateMailLink(event){
  if(!drawer||event.type==='auxclick'&&event.button!==1)return;
  const link=event.target.closest('.mail-md a');
  if(!link)return;
  if(event.detail>1||!window.getSelection()?.isCollapsed){event.preventDefault();return;}
  if(link.dataset.localPath){
    event.preventDefault();previewPath(link);
  }else if(/^https?:$/i.test(link.protocol)){
    event.preventDefault();openExternalUrl(link.href);
  }
}
drawerBody.addEventListener('click',activateMailLink);
drawerBody.addEventListener('auxclick',activateMailLink);

document.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||event.defaultPrevented||document.querySelector('.overlay.on,.conversation-pdf-fullscreen[open]')||
     event.target.closest?.('.mail-file-panel'))return;
  if(drawer){event.preventDefault();event.stopPropagation();closeDrawer();}
  else if(mailPhoneOpen()){event.preventDefault();event.stopPropagation();setMailPhone(false);}
  else if(!filterEl.hidden){event.preventDefault();event.stopPropagation();setFilterOpen(false,true);}
},true);
document.addEventListener('oc:mail',event=>ingest(event.detail?.messages,{live:true}));
function refreshMailPeople(){
  groupsByName.forEach(paintPortrait);
  refreshPeerAvatars();
}
document.addEventListener('oc:agents',event=>{
  if(event&&event.detail&&Array.isArray(event.detail.agents)){
    peerObservedLiveAgents=event.detail.agents;
  }
  if(peerEnabled())syncPeerMail();
  refreshMailPeople();
  if(terminalCheckAt&&Date.now()>=terminalCheckAt&&!document.hidden){
    terminalCheckAt=0;
    void readTerminalDelivery();
  }
});
document.addEventListener('oc:prefs-changed',event=>{
  refreshMailPeople();
  const keys=event.detail&&event.detail.keys;
  if(!keys||keys.some(k=>String(k).startsWith('oc-settings-peer-')))syncPeerMail();
});
document.getElementById('conversationEnabled').addEventListener('change',()=>queueMicrotask(refreshMailPeople));
document.addEventListener('oc:filter-agent',event=>{
  if(event.detail?.openMail)selectRail(false);
  const party=event.detail?.party;
  if(party&&peerEnabled()&&openPeerMail(party))return;
  clearedAgent='';
  selectMailFilter(event.detail?.agent,{openMail:event.detail?.openMail===true});
});
document.addEventListener('oc:peer-open-mail',event=>{selectRail(false);openPeerMail(event.detail?.party);});
document.addEventListener('oc:peer-compose-mail',()=>{if(mailPhoneOpen())setMailPhone(false,{focus:false});});
document.addEventListener('oc:peer-preview-changed',()=>syncPeerMail());
document.addEventListener('oc:peer-preview-data',event=>syncPeerMail(event.detail?.snapshot||null));
document.addEventListener('oc:filter-mail-pair',event=>{
  selectRail(false);
  const {a,b,aParty,bParty,aKey,bKey}=event.detail||{};
  const resolvedAKey=text(aKey||peerPartyKeyOf(aParty));
  const resolvedBKey=text(bKey||peerPartyKeyOf(bParty));
  if(peerEnabled()&&resolvedAKey&&resolvedBKey&&resolvedAKey!==resolvedBKey){
    ++filterRequest;
    activeFilter=clearedAgent='';
    const left={key:resolvedAKey,name:text(a||aParty?.name),party:aParty||peerPartyByKey(resolvedAKey)};
    const right={key:resolvedBKey,name:text(b||bParty?.name),party:bParty||peerPartyByKey(resolvedBKey)};
    activePairParties=[left,right].sort((x,y)=>x.key.localeCompare(y.key));
    activePair=[activePairParties[0].name,activePairParties[1].name];
    activePeerParty=null;
    attentionOnly=false;
    waitingOnly=false;
    if(drawer)closeDrawer(false);
    setFilterOpen(false);
    listEl.scrollTop=0;
    renderMail({animate:true});
    // A reselected edge must see Mail sent since the last visit; keep the
    // cache only for the lifetime of one selection.
    pairRemoteRequests.clear();
    void loadPairRemoteMail(activePairParties);
    return;
  }
  if(typeof a!=='string'||typeof b!=='string'||!a||!b||a===b)return;
  ++filterRequest;
  activeFilter=clearedAgent='';
  activePairParties=null;
  activePair=[a,b].sort((left,right)=>left.localeCompare(right));
  activePeerParty=null;
  attentionOnly=false;
  waitingOnly=false;
  setFilterOpen(false);
  listEl.scrollTop=0;
  renderMail({animate:true});
  activePair.forEach(agent=>loadAgentMail(agent,100));
  pairRemoteRequests.clear();
  void loadPairRemoteMail();
});
document.addEventListener('oc:focus-agent',event=>{
  const name=event.detail?.name;
  // A pane can finish attaching after its roster selection was cleared.
  if(activePair||activePairParties||name===clearedAgent)return;
  if(activePeerParty){
    const party=peerPartyByKey(activePeerParty.key)||activePeerParty.party;
    if(party&&partyMatchesQualifiedName(party.name?party:{...party,name:activePeerParty.name},name))return;
  }
  clearedAgent='';
  selectMailFilter(name,{requireExisting:true});
});
window.OrreryMail=Object.freeze({
  worktreesAvailable,
  setTrigger(el){if(el)filterTrigger=el;},
  openFilterPanel(){if(filterEl.hidden)setFilterOpen(true);},
  closeFilterPanel(){if(!filterEl.hidden)setFilterOpen(false);},
  toggleFilterPanel(){setFilterOpen(filterEl.hidden);},
  filterOpen:()=>!filterEl.hidden,
  state:()=>({filterActive:!filterSummary.hidden,filterOpen:!filterEl.hidden,timeline,
    activeFilter,waitingOnly,activePair:Boolean(activePair||activePairParties),
    pairKeys:activePairParties?activePairParties.map(party=>party.key):null,
    peerEnabled:peerEnabled(),
    attentionOnly,attentionCount:peerEnabled()?peerAttentionMessages(peerSnapshot()).length:0,
    peerParty:activePeerParty?{key:activePeerParty.key,name:activePeerParty.name}:null}),

  toggleOrder(){selectRail(false);setTimeline(!timeline,{persist:true});},
  graphOpen:()=>manualGraphOpen,
  routeOpen:()=>Boolean(selectedRoute())||Boolean(manualGraphOpen&&graph.hasAttribute('hidden')),
  toggleGraph,
});
if(typeof mailWorktreesSupported!=='undefined')worktreesAvailable(mailWorktreesSupported);
paintGraph();
ingest(OC.mailBacklog());
syncPeerMail();
fetchJson('/telemetry/mail/recent?limit=40').then(data=>{
  if(Array.isArray(data?.messages))ingest(data.messages);
  seeded=true;
});
})();
