/* One origin for the right pane’s graph and mail tools. */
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
const countEl=document.getElementById('gooCount');
const toastEl=anchor.querySelector('.goo-toast');
const live=document.createElement('span');
live.className='sr-only';
live.setAttribute('aria-live','polite');
anchor.after(live);
const reduce=matchMedia('(prefers-reduced-motion: reduce)');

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
  {id:'worktrees',icon:'git-branch',name:'Worktrees',description:'View Git worktrees and their agents.'},
  {id:'view-lineage',icon:'lineage',kind:'radio',name:'Lineage',mode:'orrery'},
  {id:'view-focus',icon:'focus-neighbors',kind:'radio',name:'Focus',mode:'network'},
  {id:'view-planetarium',icon:'ringed-planet',kind:'radio',name:'Planetarium',mode:'telemetry'},
];
const HOME={
  // Keep the header clear and leave 2px between the 38px hit boxes.
  planetarium:[14,120],expand:[-26,120],graph:[-66,80],
  appearance:[-106,74],'zoom-in':[-106,34],'zoom-out':[-66,40],
  view:[14,80],order:[-26,80],filter:[-26,40],worktrees:[14,40],
};
const ZOOM_HOME={'zoom-in':[0,46],'zoom-out':[0,90]};
const VIEW_HOME={'view-lineage':[0,46],'view-focus':[0,90],'view-planetarium':[0,134]};
const bubbles=ACTIONS.map(action=>{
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
  if(action.mode)btn.hidden=true;
  btn.tabIndex=-1;
  ui.appendChild(btn);
  return {id:action.id,action,btn,motion:null};
});
window.OrreryButtonLanguage?.upgrade(ui);
let open=false;
let openedByHover=false;
let submenu=null;
let suppressHover=false;
let hoverTimer=0;
let leaveTimer=0;
let toastTimer=0;

function rail(){return window.OrreryRail||{};}
function mail(){return window.OrreryMail||{};}
function mailState(){return mail().state?mail().state():{filterActive:false,filterOpen:false,timeline:true};}
function mode(){const m=window.OC?.miniView?.().mode;return m==='orrery'||m==='telemetry'?m:'network';}
function isExpanded(){return Boolean(rail().miniExpanded?.());}
function zoom(){return Number(rail().miniZoom?.())||1;}
function zoomMax(){return Number(rail().miniZoomMax?.())||4;}
function appearanceChanged(){return Boolean(rail().miniAppearanceChanged?.());}
function panelOpen(){return Boolean(rail().miniAppearanceOpen?.());}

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
  if(!button.hasAttribute('data-tip-off'))button.title=title;
  button.dataset.tip=title;
  if(button.hasAttribute('aria-describedby'))window.OrreryTooltip?.show(button);
}

function paintState(){
  let active=0;
  for(const b of bubbles){
    const action=b.action;
    paintLabel(b.btn,labelFor(b.id),titleFor(b.id));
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
}

function updateLayout(layout){
  let order=0;
  for(const b of bubbles){
    const {btn,action,id}=b;
    const wasPresent=btn.classList.contains('is-present');
    const home=layout?.[id];
    const present=Boolean(home);
    const hidingRadio=action.mode&&layout!==VIEW_HOME;
    let interrupted=null;
    if(!reduce.matches&&wasPresent!==present&&b.motion?.playState==='running'){
      const style=getComputedStyle(btn);
      const x=home?parseFloat(btn.style.left)-(home[0]-19):0;
      const y=home?parseFloat(btn.style.top)-(home[1]-19):0;
      const offset=`translate(${x}px,${y}px)`;
      interrupted={transform:style.transform==='none'?offset:`${offset} ${style.transform}`,opacity:style.opacity};
    }
    b.motion?.cancel();
    b.motion=null;
    if(action.mode)btn.hidden=hidingRadio;
    if(home){
      const [x,y]=home;
      btn.style.left=`${x-19}px`;
      btn.style.top=`${y-19}px`;
    }
    btn.classList.toggle('is-present',present);
    btn.tabIndex=present?0:-1;
    if(layout&&!present)btn.setAttribute('aria-hidden','true');
    else btn.removeAttribute('aria-hidden');

    const delay=present?order++*12:0;
    if(reduce.matches||hidingRadio||present===wasPresent)continue;
    const opacity=btn.getAttribute('aria-disabled')==='true'?.34:1;
    const settled={transform:'none',opacity};
    const transform=present
      ?`translate(${Math.round(home[0]*-.075)}px,${Math.round(home[1]*-.075)}px)`
      :'translate(5px,-4px)';
    const faded={transform,opacity:0};
    b.motion=btn.animate([interrupted||(present?faded:settled),present?settled:faded],{
      duration:present?132:96,delay:interrupted?0:delay,easing:'cubic-bezier(.2,.72,.25,1)',fill:'backwards',
    });
  }
}

function focusableBubbles(){
  const layout=submenu||HOME;
  return bubbles.filter(b=>Boolean(layout[b.id]));
}
function inGraph(node){
  const viewport=document.getElementById('miniGraphViewport');
  return Boolean(viewport&&node&&viewport.contains(node));
}
function enterSubmenu(layout,button){
  openedByHover=false;
  suppressHover=true;
  wrap.classList.add('is-zoom');
  if(submenu!==layout){
    submenu=layout;
    updateLayout(layout);
  }
  button.btn.focus({preventScroll:true});
  paintState();
}

function setOpen(next,{focus=false,returnFocus=false}={}){
  if(next===open)return;
  if(next&&toastTimer)endToast();
  const hadFocus=wrap.contains(document.activeElement);
  open=next;
  submenu=null;
  wrap.classList.remove('is-zoom');
  if(next)suppressHover=false;
  else openedByHover=false;
  wrap.classList.toggle('is-open',next);
  anchor.setAttribute('aria-expanded',String(next));
  anchor.toggleAttribute('data-tip-off',next);
  if(next){
    // Cancel delayed hover and finish the fade before the top row appears.
    const tooltip=window.OrreryTooltip;
    tooltip?.hide();
    tooltip?.element()?.getAnimations().forEach(animation=>animation.finish());
    anchor.removeAttribute('title');
  }else anchor.title=anchor.dataset.tip;
  ui.inert=!next;
  ui.setAttribute('aria-hidden',String(!next));
  if(next){
    mail().closeFilterPanel?.();
    rail().closeMiniAppearance?.();
  }
  updateLayout(next?HOME:null);
  if(next&&focus){
    setTabStop(0);
    bubbles[0].btn.focus({preventScroll:true});
  }
  if(!next&&returnFocus&&hadFocus)anchor.focus({preventScroll:true});
  paintState();
}

function setTabStop(index){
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
  const label=toastLabel(id);
  if(!label)return;
  const icon=id==='expand'?(isExpanded()?'expand':'collapse'):iconFor(id);
  toastEl.innerHTML=(window.OrreryIcons?.markup(icon)||'')+'<span>'+label+'</span>';
  anchor.style.width=Math.min((toastEl.offsetWidth||80)+20,220)+'px';
  anchor.classList.add('toasting');
  live.textContent=label;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(endToast,2600);
}
function endToast(){
  clearTimeout(toastTimer);
  toastTimer=0;
  anchor.classList.remove('toasting');
  anchor.style.removeProperty('width');
}

function runAction(id){
  const r=rail(),m=mail();
  if(id==='planetarium'){
    setTimeout(()=>{
      r.openFullGraph?.();
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'planetarium'}}));
    },380);
  }else if(id==='worktrees'){
    openNetwork('worktrees');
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
  if(!open||disabledFor(b.id)||!focusableBubbles().includes(b))return;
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
  const movesFocus=b.id==='filter'||b.id==='appearance'||b.id==='worktrees';
  setOpen(false);
  runAction(b.id);
  showToast(b.id);
  if(keyboard&&!movesFocus)anchor.focus({preventScroll:true});
}

bubbles.forEach(b=>{
  b.btn.addEventListener('click',event=>{
    event.stopPropagation();
    choose(b,event.detail===0);
  });
  b.btn.addEventListener('pointerenter',()=>clearTimeout(leaveTimer));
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
  if(toastTimer)endToast();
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
  const list=focusableBubbles();
  const index=event.key==='ArrowUp'?list.length-1:0;
  setTabStop(index);
  list[index]?.btn.focus({preventScroll:true});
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
reduce.addEventListener('change',()=>{
  if(reduce.matches){
    for(const b of bubbles){
      b.motion?.cancel();
      b.motion=null;
    }
  }
});
paintState();

window.OrreryGoo=Object.freeze({
  isOpen:()=>open,
  open:()=>setOpen(true),
  close:()=>setOpen(false),
  state:()=>({open,active:Number(countEl.textContent)||0,items:bubbles.filter(b=>!b.action.mode).map(b=>{
    const action=itemFor(b.id);
    return {
      id:b.id,name:action.name||'',description:action.description||'',
      checked:b.btn.getAttribute('aria-checked'),on:b.btn.classList.contains('is-on'),
      disabled:b.btn.getAttribute('aria-disabled')==='true'};
  })}),
});
})();
