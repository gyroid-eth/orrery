/* A Local model being loaded: one star, one lap per load. The cockpit keeps a byte-identical copy. */
(() => {
'use strict';
const POLL_MS=5000,TRIES=12,NS='http://www.w3.org/2000/svg';
const sheet=new CSSStyleSheet();
sheet.replaceSync(`
.model-load-state{display:flex;align-items:center;gap:8px;margin-left:auto;flex:none;color:var(--ink-dim);font-size:11px;white-space:nowrap}
:is(.model-choice,.spawn-model-choice):has(.model-load-state)::after{margin-left:0!important}
.load-orbit{position:relative;display:inline-block;flex:none;width:22px;height:12px;color:var(--ink);--line:2.6;--star:8}
.load-orbit svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible;transform:rotate(-18deg)}
.load-orbit .front{clip-path:inset(50% -20% -40%)}
.load-orbit path{fill:none;stroke:currentColor;stroke-linecap:round;stroke-width:var(--line)}
.load-orbit .track{opacity:.24}
.load-orbit .trail{stroke-dasharray:100 100;stroke-dashoffset:100}
.load-orbit .star{stroke-width:var(--star);stroke-dasharray:.01 100}
.load-orbit[data-orbit=known] .trail{animation:load-trail var(--estimate) linear var(--at) both,load-trail-late calc(var(--estimate)*3) cubic-bezier(.1,.7,.3,1) calc(var(--estimate) + var(--at)) forwards}
.load-orbit[data-orbit=known] .star{animation:load-star var(--estimate) linear var(--at) both,load-star-late calc(var(--estimate)*3) cubic-bezier(.1,.7,.3,1) calc(var(--estimate) + var(--at)) forwards}
.load-orbit[data-orbit=unknown] .trail,.load-orbit[data-orbit=ready] .star{display:none}
.load-orbit[data-orbit=unknown] .star{animation:load-lap 2.4s linear var(--at) infinite}
.load-orbit[data-orbit=ready] .trail{stroke-dashoffset:0}
@keyframes load-trail{to{stroke-dashoffset:14}}
@keyframes load-trail-late{from{stroke-dashoffset:14}to{stroke-dashoffset:6}}
@keyframes load-star{to{stroke-dashoffset:-86}}
@keyframes load-star-late{from{stroke-dashoffset:-86}to{stroke-dashoffset:-94}}
@keyframes load-lap{to{stroke-dashoffset:-100.01}}
@media(prefers-reduced-motion:reduce){.load-orbit path{animation-play-state:paused!important}.load-orbit[data-orbit=unknown] .star{animation:none!important}}`);
document.adoptedStyleSheets=[...document.adoptedStyleSheets,sheet];
const seconds=load=>(performance.now()-load.start)/1000;
/* The lap closes only when the server says ready; past the estimate it slows and leaves a gap. */
function orbit(load){
  const box=document.createElement('span');box.className='load-orbit';box.setAttribute('aria-hidden','true');
  box.dataset.orbit=load.phase==='ready'?'ready':load.estimate?'known':'unknown';
  box.style.setProperty('--at',-seconds(load)+'s');
  if(load.estimate)box.style.setProperty('--estimate',load.estimate+'s');
  for(const side of ['back','front']){
    const svg=document.createElementNS(NS,'svg');svg.setAttribute('class',side);svg.setAttribute('viewBox','-19 -10 38 20');
    for(const part of ['track','trail','star']){
      const path=document.createElementNS(NS,'path');path.setAttribute('class',part);path.setAttribute('pathLength','100');
      path.setAttribute('d','M0 7A17 7 0 0 1 0 -7A17 7 0 0 1 0 7');svg.append(path);
    }
    box.append(svg);
  }
  return box;
}
const label=load=>load.phase==='ready'?'Loaded, working':
  load.estimate&&seconds(load)>load.estimate*1.15?'Still loading':('Loading '+load.model).trim();
/* Empty when nobody saw the wait begin. */
function time(load){
  if(load.elapsed===null)return '';
  const all=Math.floor(seconds(load)),h=Math.floor(all/3600),m=Math.floor(all%3600/60),s=all%60;
  return (h?h+'h ':'')+(m||h?m+'m '+String(s).padStart(2,'0'):s)+'s';
}
/* The New agent list. Asks once when rows with data-load are on screen, and again only while one is loading. */
function list(box,read){
  const seen=new Set();let loads=[],timer=0,asked=false,turn=0;
  const rows=()=>document.hidden||!box.getClientRects().length?[]:[...box.querySelectorAll('[data-load]')];
  async function paint(){
    const shown=rows();
    for(const row of shown){
      const load=loads.find(l=>l.key===row.dataset.load),old=row.querySelector('.model-load-state');
      const text=load?'Loading':row.dataset.unloaded&&!seen.has(row.dataset.load)?'Not loaded':'';
      if((old?.textContent||'')===text)continue;
      old?.remove();if(!text)continue;
      const state=document.createElement('span');state.className='model-load-state';
      if(load)state.append(orbit({...load,start:performance.now()-(load.elapsed||0)*1000}));
      state.append(text);row.append(state);
    }
    if(!shown.length&&!document.hidden)loads=[];
    if(asked||!shown.length)return;
    asked=true;const mine=++turn;let answer=[];
    try{answer=(await read()).loads||[];}catch{}
    if(mine!==turn)return;
    loads=answer.map(l=>({...l,key:JSON.stringify([l.provider,l.url_index,l.id])}));
    for(const l of loads)seen.add(l.key);
    if(loads.length)timer=setTimeout(open,POLL_MS);
    paint();
  }
  function open(){clearTimeout(timer);turn++;asked=false;paint();}
  document.addEventListener('visibilitychange',()=>{if(loads.length)open();});
  return {open,paint,forget(){clearTimeout(timer);turn++;asked=false;loads=[];seen.clear();}};
}
/* Asks only while `active()` holds, and gives up on a turn after TRIES answers without a load. */
function watch({read,active,paint}){
  let load=null,timer=0,clock=0,busy=false,done=false,misses=0,turn=0;
  function stop(){turn++;clearTimeout(timer);clearInterval(clock);timer=clock=misses=0;load=null;done=false;}
  function show(next){
    if(next?.phase==='ready'&&!load)next=null;
    if(!next&&!load)return;
    if(next){
      const start=performance.now()-(next.elapsed||0)*1000,same=load&&load.phase===next.phase&&
        load.estimate===next.estimate&&(next.elapsed===null?load.elapsed===null:Math.abs(load.start-start)<2000);
      next={...next,start:same?load.start:start};
      next.mark=orbit(next);
    }
    load=next;clearInterval(clock);clock=load?setInterval(()=>{if(!active())stop();paint();},1000):0;
    paint();
  }
  async function ask(){
    busy=true;let result=null;const mine=turn;
    try{result=await read();}catch{}
    busy=false;
    if(mine!==turn||!active()){kick();return;}
    misses=result?.load?0:misses+1;
    done=result?.supported===false||result?.load?.phase==='ready'||misses>=TRIES;
    if(!done)timer=setTimeout(()=>{timer=0;kick();},POLL_MS);
    show(result?.load||null);
  }
  function kick(){if(!active())stop();else if(!timer&&!busy&&!done)void ask();}
  return {get load(){return load;},kick,stop};
}
window.OrreryModelLoad={label,time,list,watch};
})();
