/* One origin for the right pane's graph and mail tools.
   The shape and motion are the Goo Menu prototype: droplets pour out of the
   heading, every action is a spring, and the origin becomes the result toast.
   Spring pairs are the reference's shared/tokens.css values. */
(function mount(){
'use strict';
const wrap=document.getElementById('gooWrap');
if(!wrap)return;
if(document.documentElement.classList.contains('pane-window')&&
   !wrap.closest('#mailRail')?.classList.contains('mail-phone-open')){
  document.addEventListener('oc:mail-phone-sheet',mount,{once:true});
  return;
}
const anchor=document.getElementById('gooAnchor');
const ui=document.getElementById('gooUI');
const layer=document.getElementById('gooLayer');
const countEl=document.getElementById('gooCount');
const toastEl=anchor.querySelector('.goo-toast');
const live=document.createElement('span');
live.className='sr-only';
live.setAttribute('aria-live','polite');
anchor.after(live);
const reduce=matchMedia('(prefers-reduced-motion: reduce)');

const SPRING={out:[230,15],in:[520,34],toast:[260,17]};
const make=(x,k=400,c=30)=>({x,v:0,t:x,k,c});
const tune=(s,k,c)=>{s.k=k;s.c=reduce.matches?2*Math.sqrt(k):c;};
const stepSpring=s=>{const a=-s.k*(s.x-s.t)-s.c*s.v;s.v+=a*s.dt;s.x+=s.v*s.dt;};
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));

/* The same substepped, sim-time loop as the reference motion.js. */
let last=performance.now(),clock=0;
let running=false,sleeping=false,rafId=0;
const timers=[];
const after=(sec,fn)=>{const t={t:sec,fn};timers.push(t);return t;};
const cancel=t=>{const i=timers.indexOf(t);if(i>=0)timers.splice(i,1);};

function frame(now){
  let dt=Math.min((now-last)/1000,1/30);last=now;
  for(let i=timers.length-1;i>=0;i--)if((timers[i].t-=dt)<=0)timers.splice(i,1)[0].fn();
  const sub=4;dt/=sub;
  clock+=dt*sub;
  bubbles.forEach(b=>{
    if(b.pending&&(b.pending.t-=dt*sub)<=0){
      const p=b.pending;b.pending=null;tune(b.x,p.k,p.c);tune(b.y,p.k,p.c);
      b.x.t=p.pos.x;b.y.t=p.pos.y;
    }
    for(let k=0;k<sub;k++){b.x.dt=dt;b.y.dt=dt;b.s.dt=dt;stepSpring(b.x);stepSpring(b.y);stepSpring(b.s);}
  });
  for(let k=0;k<sub;k++){main.sc.dt=dt;main.w.dt=dt;main.rot.dt=dt;
    stepSpring(main.sc);stepSpring(main.w);stepSpring(main.rot);}
  render();
  if(canSleep()){sleep();return;}
  rafId=requestAnimationFrame(frame);
}

const ACTIONS=[
  {id:'planetarium',icon:'fullscreen',name:'Full screen',description:'Show the current graph full screen.'},
  {id:'expand',icon:'expand',kind:'check',name:'Expand in Mail pane',description:'Expand or collapse the graph within the Mail pane.'},
  {id:'graph',icon:'monitor',name:'Mini graph',description:'Show or hide the Mini graph.'},
  {id:'appearance',icon:'settings',kind:'panel',name:'Graph settings',description:'Adjust settings for the current Mini graph.'},
  {id:'zoom-in',icon:'plus',action:'zoomIn',name:'Zoom in',description:'Zoom the Mini graph in.'},
  {id:'zoom-out',icon:'minus',action:'zoomOut',name:'Zoom out',description:'Zoom the Mini graph out.'},
  {id:'view',icon:'focus-neighbors',kind:'panel',name:'Mini graph view',description:'Choose Lineage, Focus or Planetarium.'},
  {id:'order',icon:'users',kind:'check',name:'Order',description:'Mail order: timeline or by recipient.'},
  {id:'filter',icon:'filter',kind:'panel',name:'Filter',description:'Filter Mail by agent or pair.'},
  {id:'telemetry',icon:'gauge',name:'Telemetry',description:'Open Network and Replay in ORRERY Telemetry.'},
  {id:'view-lineage',icon:'lineage',kind:'radio',name:'Lineage',mode:'orrery'},
  {id:'view-focus',icon:'focus-neighbors',kind:'radio',name:'Focus',mode:'network'},
  {id:'view-planetarium',icon:'ringed-planet',kind:'radio',name:'Planetarium',mode:'telemetry'},
];
const HOME={
  planetarium:[10,116],expand:[-28,113],graph:[-63,97],
  appearance:[-91,71],'zoom-in':[-110,38],'zoom-out':[-116,0],
  view:[0,55],order:[-39,39],filter:[-55,0],telemetry:[-32,76],
};
const ZOOM_HOME={'zoom-in':[-46,0],'zoom-out':[-90,0]};
const VIEW_HOME={'view-lineage':[-46,0],'view-focus':[-90,0],'view-planetarium':[-134,0]};
const OX=380,OY=17,BS=38,MS=34;

const mainBlob=document.createElement('div');
mainBlob.className='goo-blob goo-blob-main';
layer.appendChild(mainBlob);
const main={sc:make(1,520,16),w:make(MS,300,20),rot:make(0,320,20)};
const bubbles=ACTIONS.map(action=>{
  const blob=document.createElement('div');
  blob.className='goo-blob';
  layer.appendChild(blob);
  const btn=document.createElement('button');
  btn.type='button';
  btn.className='oc-btn oc-btn--standard goo-bubble';
  btn.setAttribute('role',action.kind==='radio'?'menuitemradio':action.kind==='check'?'menuitemcheckbox':'menuitem');
  if(action.kind==='check'||action.kind==='radio')btn.setAttribute('aria-checked','false');
  btn.setAttribute('data-icon',action.icon);
  // One stable noun and one description per item for maps, keys and menus.
  // The aria-label keeps carrying the current action/state; these do not.
  btn.dataset.goo=action.id;
  btn.dataset.name=action.name;
  if(action.description)btn.dataset.description=action.description;
  if(action.kind==='panel'){
    btn.setAttribute('aria-haspopup',action.id==='appearance'?'dialog':'true');
    btn.setAttribute('aria-expanded','false');
    btn.setAttribute('aria-controls',action.id==='appearance'?'miniGraphAppearance':action.id==='view'?'gooUI':'mailFilters');
  }
  if(action.mode){btn.hidden=true;blob.hidden=true;}
  btn.tabIndex=-1;
  ui.appendChild(btn);
  return {id:action.id,action,blob,btn,x:make(0),y:make(0),s:make(.5,420,22),pending:null};
});
window.OrreryButtonLanguage?.upgrade(ui);
let anchorIcon=null;
const getAnchorIcon=()=>anchorIcon||(anchorIcon=anchor.querySelector('.oc-icon'));
const homes={};

let open=false;
let openedByHover=false;
let submenu=null;
let suppressHover=false;
let hoverTimer=0;
let leaveTimer=0;
let toastTimer=null;
let navIndex=0;

function rail(){return window.OrreryRail||{};}
function mail(){return window.OrreryMail||{};}
function mailState(){return mail().state?mail().state():{filterActive:false,filterOpen:false,timeline:true};}
function mode(){const m=window.OC?.miniView?.().mode;return m==='orrery'||m==='telemetry'?m:'network';}
function isExpanded(){return Boolean(rail().miniExpanded?.());}
function zoom(){return Number(rail().miniZoom?.())||1;}
function zoomMax(){return Number(rail().miniZoomMax?.())||4;}
function appearanceChanged(){return Boolean(rail().miniAppearanceChanged?.());}
function panelOpen(){return Boolean(rail().miniAppearanceOpen?.());}

function measureHomes(){
  for(const [id,[x,y]] of Object.entries(HOME))homes[id]={x,y};
}
measureHomes();

function setIcon(btn,name){
  if(btn.getAttribute('data-icon')===name)return;
  btn.setAttribute('data-icon',name);
  btn.removeAttribute('data-icon-ready');
  btn.replaceChildren();
  // upgrade() walks descendants, so hand it the row rather than the key.
  window.OrreryButtonLanguage?.upgrade(btn.parentElement);
}

function graphOpen(){const m=mail();return m.graphOpen?Boolean(m.graphOpen()):true;}
function routeOpen(){const m=mail();return m.routeOpen?Boolean(m.routeOpen()):false;}
function graphDependent(id){return id==='expand'||id==='appearance'||id==='zoom-out'||id==='zoom-in';}
function viewItem(){return ACTIONS.find(action=>action.mode===mode());}
function itemFor(id){
  return ACTIONS.find(a=>a.id===id)||{};
}
function iconFor(id){
  if(id==='expand')return isExpanded()?'collapse':'expand';
  if(id==='order')return mailState().timeline?'timeline':'users';
  if(id==='view')return viewItem().icon;
  return itemFor(id).icon;
}
function titleFor(id){
  const state=mailState();
  let title='';
  if(id==='planetarium')title='Full screen · '+viewItem().name;
  else if(id==='view')title='Mini graph: '+viewItem().name;
  else if(id==='expand')title=isExpanded()?'Collapse graph in Mail pane':'Expand graph in Mail pane';
  else if(id==='order')title=state.timeline?'Mail order: timeline. Group by recipient':'Mail order: by recipient. Show timeline';
  else if(id==='filter')title=state.filterActive?'Filter mail, on':'Filter mail';
  else if(id==='zoom-out')title='Zoom out, '+Math.round(zoom()*100)+'%';
  else if(id==='appearance')title=appearanceChanged()?'Graph settings, changed':'Graph settings';
  else if(id==='zoom-in')title='Zoom in, '+Math.round(zoom()*100)+'%';
  else if(id==='graph')title=graphOpen()?'Hide mini graph':'Show mini graph';
  if(graphDependent(id)&&!graphOpen())title+=' (show the mini graph first)';
  if(id==='graph'&&routeOpen())title+=' (close the open Mail route first)';
  return title||itemFor(id).name;
}
function labelFor(id){
  // menuitemcheckbox names stay the option, never the next action.
  if(id==='expand')return 'Expand graph in Mail pane';
  if(id==='order')return 'Group by recipient';
  return titleFor(id);
}
function checkedFor(id){
  if(id==='expand')return isExpanded();
  if(id==='order')return !mailState().timeline;
  return false;
}
function onFor(id){
  if(id==='filter')return mailState().filterActive;
  if(id==='appearance')return appearanceChanged();
  if(id==='zoom-in')return zoom()>1.001;
  if(id==='expand')return isExpanded();
  if(id==='view')return mode()!=='telemetry';  // the badge tracks non-default views
  if(id==='order')return !mailState().timeline;
  return false;
}
function disabledFor(id){
  if(id==='graph'&&routeOpen())return true;
  if(graphDependent(id)&&!graphOpen())return true;
  if(id==='zoom-out')return zoom()<=1.001;
  if(id==='zoom-in')return zoom()>=zoomMax()-.001;
  return false;
}

function paintLabel(button,label,title=label){
  button.setAttribute('aria-label',label);
  if(button.dataset.tip===title)return;
  button.title=title;
  button.dataset.tip=title;
  if(button.hasAttribute('aria-describedby'))window.OrreryTooltip?.show(button);
}

function paintState(){
  let active=0;
  for(const b of bubbles){
    const action=b.action;
    paintLabel(b.btn,labelFor(b.id),titleFor(b.id));
    b.btn.dataset.name=itemFor(b.id).name;
    if(!action.mode)b.btn.dataset.description=itemFor(b.id).description;
    if(action.kind==='check')b.btn.setAttribute('aria-checked',String(checkedFor(b.id)));
    if(action.mode)b.btn.setAttribute('aria-checked',String(action.mode===mode()));
    b.btn.classList.toggle('is-on',action.mode?action.mode===mode():onFor(b.id));
    b.btn.setAttribute('aria-disabled',String(disabledFor(b.id)));
    if(b.id==='filter'||b.id==='appearance'){
      const expanded=b.id==='filter'?mailState().filterOpen:panelOpen();
      b.btn.setAttribute('aria-expanded',String(expanded));
    }
    setIcon(b.btn,iconFor(b.id));
    if(b.id==='view'){
      b.btn.setAttribute('aria-expanded',String(submenu===VIEW_HOME));
    }
  }
  for(const id of ['filter','expand','view','order','appearance']){
    if(onFor(id))active++;
  }
  countEl.hidden=active===0;
  countEl.textContent=String(active);
  countEl.setAttribute('aria-hidden','true');
  const label='Graph and mail tools'+(active?', '+active+' active':'');
  paintLabel(anchor,label);
  render();
}

function render(rest=false){
  if(sleeping)return;
  const w=main.w.x,s=rest?1:main.sc.x;
  const boxLeft=OX+MS/2-w;
  mainBlob.style.width=w+'px';
  mainBlob.style.left=boxLeft+'px';
  mainBlob.style.top=(OY-MS/2)+'px';
  mainBlob.style.transform='scale('+s+')';
  anchor.style.width=w+'px';
  anchor.style.left=(MS-w)+'px';
  anchor.style.top='0px';
  anchor.style.transform='scale('+s+')';
  const icon=getAnchorIcon();
  if(icon)icon.style.transform='rotate('+main.rot.x+'deg)';
  for(const b of bubbles){
    const x=OX+b.x.x-BS/2,y=OY+b.y.x-BS/2,sc=b.s.x;
    const speed=Math.hypot(b.x.v,b.y.v);
    const stretch=1+Math.min(speed/2600,.32);
    const angle=Math.atan2(b.y.v,b.x.v);
    b.blob.style.transform='translate('+x+'px,'+y+'px) rotate('+angle+'rad) scale('+
      (sc*stretch)+','+(sc/stretch)+')';
    b.btn.style.transform='translate('+x+'px,'+y+'px) scale('+sc+')';
    const dim=b.btn.getAttribute('aria-disabled')==='true'?.34:1;
    b.btn.style.opacity=clamp((Math.hypot(b.x.x,b.y.x)-8)/24,0,1)*dim;
    b.btn.style.pointerEvents=open&&Boolean(submenu?submenu[b.id]:homes[b.id])?'auto':'none';
  }
}

/* Sleeping: no JS frame loop, no breathing animation, and no filter repaint.
   The closed pill rests completely still until opened or updated. */
function restingValue(s,target){
  return Math.abs(s.x-target)<1e-4&&Math.abs(s.v)<1e-3;
}
function canSleep(){
  if(open||toastTimer||timers.length)return false;
  if(!restingValue(main.sc,1)||!restingValue(main.w,MS)||!restingValue(main.rot,0))return false;
  for(const b of bubbles){
    if(b.pending||!restingValue(b.x,0)||!restingValue(b.y,0)||!restingValue(b.s,.5))return false;
  }
  return true;
}
function sleep(){
  if(sleeping)return;
  if(rafId){cancelAnimationFrame(rafId);rafId=0;}
  running=false;
  main.sc.x=1;main.sc.v=0;main.w.x=MS;main.w.v=0;main.rot.x=0;main.rot.v=0;
  for(const b of bubbles){
    b.pending=null;b.x.x=0;b.y.x=0;b.s.x=.5;
    b.x.v=0;b.y.v=0;b.s.v=0;
  }
  render(true);
  sleeping=true;
  wrap.classList.add('is-resting');
  layer.style.transform='';
  layer.style.transformOrigin='';
}
function wake(){
  if(sleeping){
    sleeping=false;
    wrap.classList.remove('is-resting');
    layer.style.transform='';
    layer.style.transformOrigin='';
    main.sc.x=1;main.sc.v=0;
  }
  if(!running){
    running=true;
    last=performance.now();
    rafId=requestAnimationFrame(frame);
  }
}

function focusableBubbles(){
  return bubbles.filter(b=>Boolean(submenu?submenu[b.id]:homes[b.id]));
}
function inGraph(node){
  const viewport=document.getElementById('miniGraphViewport');
  return Boolean(viewport&&node&&viewport.contains(node));
}
function enterSubmenu(layout,button){
  wake();
  submenu=layout;
  openedByHover=false;
  suppressHover=true;
  wrap.classList.add('is-zoom');
  for(const b of bubbles){
    b.pending=null;
    b.btn.classList.remove('hover');
    if(b.action.mode){
      b.btn.hidden=layout!==VIEW_HOME;
      b.blob.hidden=b.btn.hidden;
    }
    if(layout[b.id]){
      tune(b.x,SPRING.out[0],SPRING.out[1]);tune(b.y,SPRING.out[0],SPRING.out[1]);
      b.x.t=layout[b.id][0];b.y.t=layout[b.id][1];b.s.t=1;
      b.btn.tabIndex=0;b.btn.removeAttribute('aria-hidden');
    }else{
      tune(b.x,SPRING.in[0],SPRING.in[1]);tune(b.y,SPRING.in[0],SPRING.in[1]);
      b.x.t=0;b.y.t=0;b.s.t=.5;
      b.btn.tabIndex=-1;b.btn.setAttribute('aria-hidden','true');
    }
    if(reduce.matches){
      b.x.x=b.x.t;b.y.x=b.y.t;b.s.x=layout[b.id]?1:.5;
    }
  }
  button.btn.focus({preventScroll:true});
  paintState();
}

function setOpen(next,{focus=false,returnFocus=false}={}){
  if(next===open)return;
  wake();
  if(next&&toastTimer){cancel(toastTimer);endToast();}
  const hadFocus=wrap.contains(document.activeElement);
  open=next;
  submenu=null;
  wrap.classList.remove('is-zoom');
  if(next)suppressHover=false;
  if(!next)openedByHover=false;
  wrap.classList.toggle('is-open',next);
  anchor.setAttribute('aria-expanded',String(next));
  ui.inert=!next;
  ui.setAttribute('aria-hidden',String(!next));
  main.rot.t=next?90:0;
  main.sc.v-=next?3:1.6;
  if(next){
    window.OrreryMail?.closeFilterPanel?.();
    rail().closeMiniAppearance?.();
  }
  if(reduce.matches){main.sc.x=1;main.sc.v=0;main.rot.x=next?90:0;main.rot.v=0;}
  for(let i=0;i<bubbles.length;i++){
    const b=bubbles[i];
    if(b.action.mode){
      b.btn.hidden=true;
      b.blob.hidden=true;
    }
    b.btn.tabIndex=next?0:-1;
    b.btn.removeAttribute('aria-hidden');
    const target=next&&homes[b.id]||{x:0,y:0};
    if(b.action.mode)b.btn.tabIndex=-1;
    if(next){
      b.pending=null;tune(b.x,SPRING.out[0],SPRING.out[1]);tune(b.y,SPRING.out[0],SPRING.out[1]);
      b.x.t=target.x;b.y.t=target.y;b.s.t=1;
      if(reduce.matches){b.x.x=target.x;b.y.x=target.y;b.s.x=1;}
      else{b.pending={t:i*.045,pos:target,k:SPRING.out[0],c:SPRING.out[1]};tune(b.s,300,14);}
    }else{
      b.pending=null;tune(b.x,SPRING.in[0],SPRING.in[1]);tune(b.y,SPRING.in[0],SPRING.in[1]);
      if(reduce.matches){b.x.x=0;b.y.x=0;b.x.t=0;b.y.t=0;b.s.x=.5;b.s.t=.5;}
      else{b.pending={t:(bubbles.length-1-i)*.045*.66,pos:{x:0,y:0},k:SPRING.in[0],c:SPRING.in[1]};b.s.t=.5;tune(b.s,420,30);}
    }
    b.btn.classList.remove('hover');
  }
  if(next&&focus){
    const b=bubbles[0];
    if(b)setTimeout(()=>{setTabStop(0);b.btn.focus({preventScroll:true});},170);
  }
  if(!next&&returnFocus&&hadFocus)anchor.focus({preventScroll:true});
  paintState();
}

function setTabStop(index){
  navIndex=index;
  const list=focusableBubbles();
  bubbles.forEach(b=>{b.btn.tabIndex=-1;});
  if(submenu)list.forEach(b=>{b.btn.tabIndex=0;});
  else if(list[index])list[index].btn.tabIndex=0;
}
function moveFocus(delta,fromId){
  const list=focusableBubbles();
  const at=list.findIndex(b=>b.id===fromId);
  if(at<0)return;
  const next=(at+delta+list.length)%list.length;
  setTabStop(next);
  list[next].btn.focus({preventScroll:true});
}

function toastLabel(id){
  if(id==='expand')return isExpanded()?'Expanded graph':'Collapsed graph';
  if(VIEW_HOME[id])return viewItem().name+' view';
  if(id==='order')return mailState().timeline?'Timeline':'By recipient';
  if(id==='graph')return graphOpen()?'Mini graph shown':'Mini graph hidden';
  if(id==='zoom-out'||id==='zoom-in')return 'Zoom '+Math.round(zoom()*100)+'%';
  return '';
}
function showToast(id){
  wake();
  const label=toastLabel(id);
  if(!label)return;
  const icon=id==='expand'?(isExpanded()?'expand':'collapse'):iconFor(id);
  toastEl.innerHTML=(window.OrreryIcons?.markup(icon)||'')+'<span>'+label+'</span>';
  const tw=toastEl.offsetWidth||80;
  anchor.classList.add('toasting');
  main.w.t=Math.min(tw+20,220);
  if(reduce.matches){main.w.x=main.w.t;main.sc.x=1;}
  else{tune(main.w,SPRING.toast[0],SPRING.toast[1]);main.sc.v-=2;}
  live.textContent=label;
  if(toastTimer)cancel(toastTimer);
  toastTimer=after(2.6,endToast);
}
function endToast(){
  toastTimer=null;
  anchor.classList.remove('toasting');
  main.w.t=MS;
  if(reduce.matches)main.w.x=MS;
  else{tune(main.w,320,22);main.sc.v-=1.5;}
}

function runAction(id){
  const r=rail(),m=mail();
  if(id==='planetarium'){
    setTimeout(()=>{
      r.openFullGraph?.();
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'planetarium'}}));
    },380);
  }else if(id==='telemetry'){
    window.openNetwork();
    document.getElementById('networkClose').focus();
    document.addEventListener('oc:planetarium-closed',()=>anchor.focus({preventScroll:true}),{once:true});
  }else if(id==='expand'){
    r.toggleMiniExpand?.();
  }else if(id==='filter'){
    m.openFilterPanel?.();
  }else if(id==='appearance'){
    r.openMiniAppearance?.(anchor);
  }else if(VIEW_HOME[id]){
    window.OC?.setMiniView?.(itemFor(id).mode);
  }else if(id==='order'){
    m.toggleOrder?.();
  }else if(id==='zoom-out'){
    r.zoomMiniOut?.();
  }else if(id==='zoom-in'){
    r.zoomMiniIn?.();
  }else if(id==='graph'){
    m.toggleGraph?.();
  }
  paintState();
}

function choose(b,keyboard){
  if(disabledFor(b.id)||!focusableBubbles().includes(b))return;
  wake();
  b.s.t=1;b.s.v+=4;
  if(b.id==='view'){
    enterSubmenu(VIEW_HOME,bubbles.find(entry=>entry.action.mode===mode()));
    return;
  }
  if(ZOOM_HOME[b.id]){
    enterSubmenu(ZOOM_HOME,b);
    runAction(b.id);
    live.textContent='Zoom '+Math.round(zoom()*100)+'%';
    return;
  }
  const movesFocus=b.id==='filter'||b.id==='appearance'||b.id==='telemetry';
  after(.08,()=>setOpen(false));
  after(.32,()=>{runAction(b.id);showToast(b.id);if(keyboard&&!movesFocus)anchor.focus({preventScroll:true});});
}

bubbles.forEach(b=>{
  b.btn.addEventListener('click',event=>{
    event.stopPropagation();
    choose(b,event.detail===0);
  });
  b.btn.addEventListener('pointerenter',()=>{
    if(!open)return;
    clearTimeout(leaveTimer);
    b.s.t=1.12;
    if(!reduce.matches)tune(b.s,500,18);
  });
  b.btn.addEventListener('pointerleave',()=>{
    if(!open)return;
    b.s.t=1;
    if(!reduce.matches)tune(b.s,420,30);
  });
  b.btn.addEventListener('focus',()=>clearTimeout(leaveTimer));
  b.btn.addEventListener('keydown',event=>{
    if(event.key==='ArrowRight'||event.key==='ArrowDown'){event.preventDefault();moveFocus(1,b.id);}
    else if(event.key==='ArrowLeft'||event.key==='ArrowUp'){event.preventDefault();moveFocus(-1,b.id);}
    else if(event.key==='Home'){event.preventDefault();const list=focusableBubbles();setTabStop(0);list[0]?.btn.focus({preventScroll:true});}
    else if(event.key==='End'){event.preventDefault();const list=focusableBubbles(),last=list.length-1;setTabStop(last);list[last]?.btn.focus({preventScroll:true});}
  });
});

anchor.addEventListener('click',event=>{
  event.stopPropagation();
  if(toastTimer){cancel(toastTimer);endToast();}
  if(open){
    if(openedByHover&&!submenu){openedByHover=false;return;}
    setOpen(false);
  }else{
    setOpen(true,{focus:event.detail===0});
  }
});
anchor.addEventListener('keydown',event=>{
  if(event.key!=='ArrowDown'&&event.key!=='ArrowUp')return;
  event.preventDefault();
  if(!open)setOpen(true,{focus:false});
  setTimeout(()=>{
    const last=event.key==='ArrowUp';
    const list=focusableBubbles();
    const index=last?list.length-1:0;
    setTabStop(index);
    list[index]?.btn.focus({preventScroll:true});
  },100);
});

wrap.addEventListener('pointerenter',event=>{
  if(event.pointerType!=='mouse'||suppressHover)return;
  clearTimeout(leaveTimer);
  clearTimeout(hoverTimer);
  hoverTimer=setTimeout(()=>{
    if(open)return;
    openedByHover=true;
    setOpen(true,{focus:false});
  },350);
});
wrap.addEventListener('pointerleave',event=>{
  if(event.pointerType!=='mouse')return;
  suppressHover=false;
  clearTimeout(hoverTimer);
  if(!open||submenu)return;
  leaveTimer=setTimeout(()=>{
    if(!wrap.contains(document.activeElement))setOpen(false);
  },550);
});
document.getElementById('gooMenu').addEventListener('pointerenter',()=>{
  clearTimeout(leaveTimer);
  clearTimeout(hoverTimer);
});
wrap.addEventListener('focusout',event=>{
  if(!open)return;
  const to=event.relatedTarget;
  if(wrap.contains(to))return;
  if(submenu===ZOOM_HOME&&(to===null||to===document.body||to===document.documentElement||inGraph(to)))return;
  setTimeout(()=>{if(open&&!wrap.contains(document.activeElement))setOpen(false);},0);
});

document.addEventListener('pointerdown',event=>{
  if(!open||wrap.contains(event.target))return;
  if(submenu===ZOOM_HOME){
    const graph=document.getElementById('miniGraphViewport');
    if(graph&&graph.contains(event.target))return;
  }
  setOpen(false);
},true);
document.addEventListener('keydown',event=>{
  if(event.key!=='Escape'||!open)return;
  event.preventDefault();
  setOpen(false,{returnFocus:true});
});
for(const name of ['oc:mail-state','oc:mail-filter-open','oc:mini-view','oc:mini-expanded',
  'oc:mini-zoom','oc:mini-appearance-changed','oc:mini-appearance-open','oc:prefs-changed']){
  document.addEventListener(name,paintState);
}
window.addEventListener('storage',paintState);
window.addEventListener('resize',()=>{
  measureHomes();
  if(sleeping)return;
  if(!open)return;
  for(const b of bubbles){
    const home=submenu?(submenu[b.id]||{x:0,y:0}):homes[b.id];
    if(!home)continue;
    if(reduce.matches){b.x.x=home.x;b.y.x=home.y;}
    else{b.x.t=home.x;b.y.t=home.y;tune(b.x,SPRING.out[0],SPRING.out[1]);tune(b.y,SPRING.out[0],SPRING.out[1]);}
  }
});

paintState();
measureHomes();
reduce.addEventListener('change',wake);
wake();

window.OrreryGoo=Object.freeze({
  isOpen:()=>open,
  open:()=>setOpen(true),
  close:()=>setOpen(false),
  state:()=>({open,resting:sleeping,active:Number(countEl.textContent)||0,items:bubbles.filter(b=>!b.action.mode).map(b=>{
    const action=itemFor(b.id);
    return {
      id:b.id,name:action.name||'',description:action.description||'',
      checked:b.btn.getAttribute('aria-checked'),on:b.btn.classList.contains('is-on'),
      disabled:b.btn.getAttribute('aria-disabled')==='true'};
  })}),
});
})();
