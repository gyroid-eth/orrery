/* ORRERY Mail shows requests and replies by recipient or in time order.
   The transport has delivery metadata and thread IDs, but no task completion
   state. The rail shows whether a reply has arrived. */
(function(){
'use strict';
const OC=window.OC;
const mailEl=document.getElementById('mail');
let filterTrigger=document.querySelector('.goo-anchor');
const graph=document.getElementById('orrery');
const selectedGraph=document.getElementById('mailSelectedRoute');
if(!mailEl||!OC)return;

const byId=new Map(),groupsByName=new Map(),rowsByKey=new Map();
const requestedAgents=new Map();
const peerAvatars=new Map();
const motion=matchMedia('(prefers-reduced-motion: reduce)');
let activeFilter='',activePair=null,waitingOnly=false,filterRequest=0,clearedAgent='';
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
function highImportance(value){return value==='high'||value==='urgent';}
function threadKeyOf(value){return value==null||value===''?'':String(value);}

function normalizeRecipient(value){
  if(value==null)return null;
  const name=typeof value==='object'?text(value.name??value.recipient):text(value);
  return name?{name,kind:text(value.kind)||'to'}:null;
}
function mergeRecipients(left,right){
  const merged=left.slice();
  for(const recipient of right){
    if(!merged.some(r=>r.name===recipient.name&&r.kind===recipient.kind))merged.push(recipient);
  }
  return merged;
}
function normalizeMessage(raw){
  if(!raw||raw.id==null)return null;
  const recipients=(Array.isArray(raw.recipients)?raw.recipients:[]).map(normalizeRecipient).filter(Boolean);
  const flat=raw.recipient;
  const recipient=normalizeRecipient(flat==null||typeof flat==='object'?flat:{name:flat,kind:raw.kind});
  return {
    id:raw.id,key:String(raw.id),ts:Number(raw.ts)||0,sender:text(raw.sender),
    recipients:mergeRecipients(recipients,recipient?[recipient]:[]),
    subject:text(raw.subject),excerpt:text(raw.excerpt),importance:text(raw.importance),
    thread:threadKeyOf(raw.thread_id),
    body_md:Object.hasOwn(raw,'body_md')?text(raw.body_md):null,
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
function includesAgent(message,name){
  return message.sender===name||message.recipients.some(r=>r.name===name);
}
function matchesMailPair(message){
  if(!activePair)return true;
  const [a,b]=activePair;
  const peer=message.sender===a?b:message.sender===b?a:null;
  return peer!==null&&message.recipients.some(r=>r.name===peer);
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

function directRecipients(message){
  const direct=[...new Set(message.recipients.filter(r=>
    r.kind==='to'&&(!activePair||activePair.includes(r.name))).map(r=>r.name))];
  // Keep a message with only copied recipients accessible without assigning
  // it to an observer.
  return direct.length?direct:[''];
}
function routeKey(sender,recipient){return JSON.stringify([sender,recipient]);}
function makeAssignment(message,recipient,thread=message.thread,scope='message:'+message.key){
  return {key:JSON.stringify([scope,routeKey(message.sender,recipient)]),recipient,thread,
    request:message,latest:message,replies:[],inferred:[],followups:[]};
}
function expectsReply(assignment){
  return Boolean(assignment.recipient&&assignment.recipient!==assignment.request.sender);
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
    for(const recipient of directRecipients(original)){
      const assignment=makeAssignment(original,recipient,thread);
      routes.set(routeKey(original.sender,recipient),assignment);
      remember(assignment);
    }
  }
  for(const message of messages){
    const recipients=directRecipients(message);
    const linked=recipients.length>1&&recipients.some(name=>
      name!==message.sender&&routes.has(routeKey(name,message.sender)));
    for(const recipient of recipients){
      const reverse=message.sender!==recipient&&routes.get(routeKey(recipient,message.sender));
      if(reverse){
        addReply(reverse,message);
      }else if(original||unresolved){
        // Only the delivery back to the original sender answers that request.
        remember(makeAssignment(message,recipient));
      }else{
        const route=routeKey(message.sender,recipient);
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

function assignments(){
  const messages=[...byId.values()].filter(matchesMailPair).sort(chronological);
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
  for(const [thread,items] of threads)collectThreadAssignments(thread,items,remember);

  const awaitReply=assignment=>{
    if(!expectsReply(assignment)||assignment.replies.length)return;
    const route=routeKey(assignment.request.sender,assignment.recipient);
    // null marks an ambiguous route. Inference never clears a pending request.
    pending.set(route,pending.has(route)?null:assignment);
  };
  for(const message of messages){
    const known=explicit.get(message.key);
    if(message.thread||known){
      known?.forEach(awaitReply);
      continue;
    }
    for(const recipient of directRecipients(message)){
      // A direction gives a useful hint only when the pair has one open request.
      const match=recipient&&recipient!==message.sender&&!pending.has(routeKey(message.sender,recipient))&&
        pending.get(routeKey(recipient,message.sender));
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
function visibleAssignments(){
  return assignments().filter(a=>(!waitingOnly||(expectsReply(a)&&!a.replies.length))&&
    (!activeFilter||[a.request,...a.replies,...a.inferred,...a.followups].some(m=>includesAgent(m,activeFilter))));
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
    if(expectsReply(a))record.recipient=a.recipient;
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
function setFilterOpen(open,restoreFocus=false){
  filterEl.hidden=!open;
  document.dispatchEvent(new CustomEvent('oc:mail-filter-open',{detail:{open}}));
  if(open){
    filterEl.replaceChildren(
      filterChoice('Awaiting a reply',waitingOnly,()=>{
        waitingOnly=!waitingOnly;setFilterOpen(false,true);renderMail({animate:true});
      }),
      ...['',...mailboxAgents()].map(agent=>filterChoice(agent||'All agents',!activePair&&activeFilter===agent,()=>{
        selectMailFilter(agent);setFilterOpen(false,true);
      }))
    );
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
clearFilter.addEventListener('click',()=>{
  ++filterRequest;
  clearedAgent=activeFilter;
  activeFilter='';
  activePair=null;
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
async function selectMailFilter(agent,{requireExisting=false}={}){
  const request=++filterRequest,next=text(agent);
  const known=()=>[...byId.values()].some(m=>includesAgent(m,next));
  const missing=next&&!known();
  if(missing&&requireExisting)await loadAgentMail(next);
  if(request!==filterRequest||(requireExisting&&!known()))return false;
  if(activeFilter!==next||activePair){
    activeFilter=next;
    activePair=null;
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
function assignmentRoute(a){return {sender:a.request.sender,recipients:(a.deliveries||[a.recipient]).filter(Boolean)};}
function messageRoute(m){return m?{sender:m.sender,recipients:recipientNames(m)}:null;}
function selectedRoute(){
  if(!drawer)return null;
  if(drawer.message)return messageRoute(drawer.message);
  const route=assignmentRoute(drawer.assignment);
  return route.recipients.length?route:messageRoute(drawer.request);
}
function mountPortrait(slot,avatar){
  slot.replaceChildren(...(avatar?[avatar.cloneNode(true)]:[]));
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
    OC.configureReaderAgentButton(slot.parentElement,name);
    if(!peerAvatars.has(name))peerAvatars.set(name,OC.renderPeerAvatar(name));
    const avatar=peerAvatars.get(name);
    if(avatar)mountPortrait(slot,avatar);
  }
  return true;
}
function refreshPeerAvatars(){
  for(const [name,previous] of peerAvatars){
    const signature=previous?.dataset.readerIdentity;
    const avatar=OC.renderPeerAvatar(name,previous);
    peerAvatars.set(name,avatar);
    const selector='[data-mail-peer="'+CSS.escape(name)+'"]';
    for(const host of [mailEl,selectedGraph]){
      for(const slot of host.querySelectorAll(selector)){
        OC.configureReaderAgentButton(slot.parentElement,name);
        if(avatar!==previous||avatar?.dataset.readerIdentity!==signature)mountPortrait(slot,avatar);
      }
    }
  }
}
for(const host of [mailEl,selectedGraph]){
  host.addEventListener('error',event=>{
    if(event.target.closest?.('.mail-peer-avatar')&&event.target.tagName==='IMG')event.target.style.display='none';
  },true);
}
function paintGraph(){
  const route=selectedRoute();
  const showGraph=manualGraphOpen&&!route;
  graph.toggleAttribute('hidden',!showGraph);
  document.dispatchEvent(new CustomEvent('oc:mail-state',{detail:{graphOpen:showGraph,route:Boolean(route)}}));
  selectedGraph.hidden=!route;
  if(!route)return;
  const markup=routePeople(route.sender,route.recipients.map(name=>({name,kind:'to'})));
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
  if(next!==previous){
    next.setAttribute('aria-hidden','true');
    previous.replaceWith(next);
  }
  OC.configureReaderAgentButton(heading,name);
}
function makeGroup(name){
  const el=document.createElement('section');
  el.className='mail-assignee';
  el.innerHTML='<h3 class="mail-assignee-name"><button class="mail-assignee-peer" type="button">'+
    '<span class="mail-assignee-fallback" aria-hidden="true"></span>'+
    '<span>'+E(name||'No direct recipient')+'</span></button></h3><div class="mail-assignments"></div>';
  const group={name,el,heading:el.querySelector('.mail-assignee-peer'),fallback:el.querySelector('.mail-assignee-fallback'),list:el.lastElementChild};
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
  if(row.request.markup&&request===previous.request&&latest===latestReply(previous)&&
    received===Boolean(previous.replies.length)&&
    sameItems(assignment.deliveries,previous.deliveries))return;
  const state=!assignment.recipient?'No direct recipient':!awaitsReply?'Self-addressed notice':
    received?'Reply received':'Awaiting a reply';
  const sender=request.sender||'Unknown sender';
  const urgency=[request,latest].some(m=>m&&highImportance(m.importance));
  const direct=assignmentRoute(assignment).recipients;
  const targets=direct.length?direct.map(name=>({name,kind:'to'})):request.recipients;
  const recipients=targets.map(({name})=>name).join(', ')||'no direct recipient';
  const action=awaitsReply?'Open request':'Open message';
  const label=`${action}: ${titleFor(request)}, ${sender} to ${recipients}. ${state}${urgency?', high importance':''}`;
  if(row.label!==label){
    row.request.firstElementChild.setAttribute('aria-label',label);
    row.label=label;
  }
  const title=action+'. '+state;
  if(row.request.title!==title)row.request.title=title;
  const parties=routePeople(request.sender,targets,true);
  const senderLine='<span class="mail-requester">'+parties+timeHtml(request.ts)+'</span>';
  const delivery=timeline?'<span class="mail-timeline-start">'+senderLine+
    (request.excerpt?'<span class="thread-excerpt">'+E(request.excerpt)+'</span>':'')+'</span>':senderLine;
  const requestHtml='<span class="mail-state'+(received?' replied':'')+(urgency?' important':'')+
    (awaitsReply?'':' no-reply')+'" aria-hidden="true"></span>'+
    '<span class="mail-subject">'+E(titleFor(request))+'</span><span class="mail-open">'+icon('open')+'</span>'+delivery;
  paintPeerMarkup(row.request,requestHtml);
  if(timeline)return;
  if(row.reply.hidden!==!latest)row.reply.hidden=!latest;
  if(!latest)return;
  const inferred=assignment.inferred.includes(latest);
  row.reply.title=inferred?'Open possible reply':'Open reply';
  row.reply.firstElementChild.setAttribute('aria-label',row.reply.title+': '+titleFor(latest));
  const replyHtml=routePeople(latest.sender,latest.recipients,true)+timeHtml(latest.ts)+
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
  const filters=[activePair?activePair.join(' ↔ '):activeFilter,waitingOnly?'Awaiting a reply':''].filter(Boolean);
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
    const newGroup=!groupsByName.has(a.recipient);
    const group=groupsByName.get(a.recipient)||makeGroup(a.recipient);
    groupsByName.set(a.recipient,group);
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
    const text=filtered?'No matching requests':'No agent mail yet';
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
  document.dispatchEvent(new CustomEvent('oc:mail-state',{detail:{
    filterActive:!filterSummary.hidden,filterOpen:!filterEl.hidden,timeline}}));
}
function ingest(list,{live=false}={}){
  const fresh=new Set();
  for(const raw of Array.isArray(list)?list:[]){
    const next=normalizeMessage(raw);
    if(!next)continue;
    if(live&&seeded&&!byId.has(next.key))fresh.add(next.key);
    mergeMessage(next);
  }
  renderMail({animate:fresh.size>0,fresh});
}
function peerHtml(name,fallback,title=''){
  const label=E(name||fallback);
  if(!name)return '<span class="mail-peer"><span>'+label+'</span></span>';
  return '<button type="button" class="mail-peer"'+(title?' data-delivery="'+E(title)+'"':'')+'>'+
    '<span class="mail-peer-avatar" aria-hidden="true" data-mail-peer="'+label+'"></span>'+
    '<span>'+label+'</span></button>';
}
function routePeople(sender,recipients,compact=false){
  const shown=compact?recipients.slice(0,1):recipients;
  const destinations=shown.map(({name,kind})=>peerHtml(name,'No direct recipient',kind==='to'?'':kind.toUpperCase()));
  if(compact&&recipients.length>1){
    const title='Other recipients: '+recipients.slice(1).map(({name})=>name).join(', ');
    destinations.push('<span class="mail-route-more" role="img" title="'+E(title)+'" aria-label="'+E(title)+'">+'+(recipients.length-1)+'</span>');
  }
  return '<span class="mail-route'+(compact?' mail-route-compact':'')+'">'+peerHtml(sender,'Unknown sender')+icon('arrow')+
    '<span class="mail-route-recipients">'+(destinations.join(' ')||peerHtml('','No direct recipient'))+'</span></span>';
}
function routeHtml(message,compact=false){
  return '<div class="drawer-route">'+routePeople(message.sender,message.recipients,compact)+timeHtml(message.ts)+'</div>';
}
function mailRowAction(label=''){
  return '<button class="mail-row-open" type="button" aria-haspopup="dialog" aria-label="'+E(label)+'"></button>';
}
function detailHtml(message){
  return routeHtml(message)+'<h2>'+E(titleFor(message))+'</h2><div class="mail-md conversation-text"></div>';
}
function renderDrawerBody(message){
  const host=drawerBody.querySelector('.mail-md'),body=message.body_md??message.excerpt;
  if(paintedBody?.host===host&&paintedBody.body===body&&paintedBody.key===message.key)return;
  const item={host,body,key:message.key};paintedBody=item;
  host.textContent=body||'No message text';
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
  return '<div class="thread-item" data-reply="'+E(message.key)+'">'+mailRowAction('Open message: '+titleFor(message))+
    routeHtml(message,compact)+'<span class="thread-excerpt">'+replyExcerpt(message,inferred)+'</span></div>';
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
async function messageBody(message){
  if(message.body_md!==null)return message;
  const data=await fetchJson('/telemetry/mail/message?id='+encodeURIComponent(message.id));
  const normalized=normalizeMessage(data?.message);
  return normalized?mergeMessage(normalized):null;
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

  const threadKey=assignment.thread;
  const threadFetch=threadKey?fetchJson('/telemetry/mail/thread?thread_id='+
    encodeURIComponent(threadKey)+'&limit=50'):null;
  // The thread endpoint only returns records bearing that thread key.
  const rootFetch=isMessageId(threadKey)&&!byId.has(threadKey)?
    fetchJson('/telemetry/mail/message?id='+encodeURIComponent(threadKey)):null;
  const request=await messageBody(assignment.request);
  if(drawer!==state)return;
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
  else if(!filterEl.hidden){event.preventDefault();event.stopPropagation();setFilterOpen(false,true);}
},true);
document.addEventListener('oc:mail',event=>ingest(event.detail?.messages,{live:true}));
function refreshMailPeople(){
  groupsByName.forEach(paintPortrait);
  refreshPeerAvatars();
}
document.addEventListener('oc:agents',refreshMailPeople);
document.addEventListener('oc:prefs-changed',refreshMailPeople);
document.getElementById('conversationEnabled').addEventListener('change',()=>queueMicrotask(refreshMailPeople));
document.addEventListener('oc:filter-agent',event=>{
  clearedAgent='';
  selectMailFilter(event.detail?.agent);
});
document.addEventListener('oc:filter-mail-pair',event=>{
  const {a,b}=event.detail||{};
  if(typeof a!=='string'||typeof b!=='string'||!a||!b||a===b)return;
  ++filterRequest;
  activeFilter=clearedAgent='';
  activePair=[a,b].sort((left,right)=>left.localeCompare(right));
  waitingOnly=false;
  setFilterOpen(false);
  listEl.scrollTop=0;
  renderMail({animate:true});
  activePair.forEach(agent=>loadAgentMail(agent,100));
});
document.addEventListener('oc:focus-agent',event=>{
  const name=event.detail?.name;
  // A pane can finish attaching after its roster selection was cleared.
  if(activePair||name===clearedAgent)return;
  clearedAgent='';
  selectMailFilter(name,{requireExisting:true});
});
window.OrreryMail=Object.freeze({
  setTrigger(el){if(el)filterTrigger=el;},
  openFilterPanel(){if(filterEl.hidden)setFilterOpen(true);},
  closeFilterPanel(){if(!filterEl.hidden)setFilterOpen(false);},
  toggleFilterPanel(){setFilterOpen(filterEl.hidden);},
  filterOpen:()=>!filterEl.hidden,
  state:()=>({filterActive:!filterSummary.hidden,filterOpen:!filterEl.hidden,timeline,
    activeFilter,waitingOnly,activePair:Boolean(activePair)}),
  toggleOrder(){setTimeline(!timeline,{persist:true});},
  graphOpen:()=>manualGraphOpen,
  routeOpen:()=>Boolean(selectedRoute())||Boolean(manualGraphOpen&&graph.hasAttribute('hidden')),
  toggleGraph,
});
paintGraph();
ingest(OC.mailBacklog());
fetchJson('/telemetry/mail/recent?limit=40').then(data=>{
  if(Array.isArray(data?.messages))ingest(data.messages);
  seeded=true;
});
})();
