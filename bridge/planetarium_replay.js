// Disposable full-screen prototype. The only network operation here is GET.
const paths={
  layout:'M3 4h18v16H3zM3 15h18M14 4v11',strip:'M3 4h18v16H3zM3 10h18M3 15h18',
  tune:'M3 6h18M3 12h18M3 18h18M8 4v4M16 10v4M7 16v4',
  speed:'M3 18a10 10 0 1 1 18 0M12 15l5-7',clock:'M4 4v6h6M4 10a8 8 0 1 1 1 7M12 8v5l3 2',
  auto:'M8 3h8M12 3v3M20 5l-2 2M12 9v5M20 14a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  ask:'M8 8a4 4 0 1 1 6 3.5Q12 13 12 15M12 19v1',
  mail:'M3 5h18v14H3zM3 6l9 7 9-7',group:'M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4',
  people:'M2 20v-2a6 6 0 0 1 12 0v2M12 6a4 4 0 1 1-8 0 4 4 0 1 1 8 0M16 3a4 4 0 0 1 0 7m1 3q5 1 5 7',
  play:'M6 4l13 8-13 8Z',pause:'M8 5v14m8-14v14',now:'M5 5l10 7-10 7ZM19 5v14',
  back:'M15 5l-7 7 7 7',next:'M9 5l7 7-7 7',exit:'M10 4H4v16h6M9 12h12m-5-5 5 5-5 5',
  resume:'M4 4v6h6M4 10a8 8 0 1 1 1 7',ok:'M4 12l5 5L20 6',list:'M3 6h2m4 0h12M3 12h2m4 0h12M3 18h2m4 0h12',
  close:'M5 5l14 14M19 5L5 19',pin:'M8 3h8l-1 8 4 4H5l4-4zM12 15v7',
  archive:'M3 4h18v5H3zM5 9v11h14V9M10 13h4'
};
function element(tag,cls='',text=''){
  const el=document.createElement(tag);
  el.className=cls;
  el.textContent=text;
  return el;
}
function button(icon,label,click){
  const el=element('button','pr-btn');
  el.type='button';
  el.onclick=click;
  configure(el,icon,label);
  return el;
}
function configure(el,icon,label,count=''){
  el.dataset.tip=el.title=label;
  el.setAttribute('aria-label',label);
  if(paths[icon])el.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[icon]+'"/></svg>';
  else el.textContent=icon;
  if(count!=='')el.append(String(count));
}
const fmt=new Intl.DateTimeFormat('en-GB',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const key=a=>a.isLocal===false?a.machine_id+'/'+a.name:a.name;
const nodeKey=g=>key(g._agent||g);
const remote=a=>a?.isLocal===false;

function lifetimes(data){
  return data?.name?[[data.name,data]]:Object.entries(data?.agents||{});
}

// Fetch only direct correspondents, never their contacts or pane transcripts.
// Keep each request below the HTTP request-line limit even on a busy week.
async function counterpartHistory(data,get,cancelled,peers,targets){
  const names=new Set();
  for(const e of data?.events||[])for(const name of [e.sender,e.recipient])
    if(name&&!name.includes('@'))names.add(name);
  for(const e of peers)if(targets.has(e.from)||targets.has(e.to)){
    for(const name of [e.from,e.to])if(name&&!name.includes('@'))names.add(name);
  }
  for(const [name] of lifetimes(data))names.delete(name);
  const chunks=[];
  let query='';
  for(const name of names){
    const encoded=encodeURIComponent(name);
    if(query&&query.length+encoded.length>7000){chunks.push(query);query='';}
    query+=(query?',':'')+encoded;
  }
  if(query)chunks.push(query);
  const agents=new Map();
  for(const chunk of chunks){
    if(cancelled())break;
    const extra=await get('agent-history?names='+chunk).catch(()=>null);
    if(!extra||extra.ok===false)return null;
    for(const [name,info] of lifetimes(extra))agents.set(name,{
      inception_ts:info.inception_ts,retired_ts:info.retired_ts
    });
    for(const e of extra?.events||[]){
      const info=agents.get(e.agent||e.sender);
      if(!info)continue;
      if(e.kind==='retire'||e.kind==='exit')info.retired_ts??=e.ts;
      info.lastSeen=Math.max(info.lastSeen||0,e.ts);
    }
  }
  return {agents,partial:agents.size<names.size};
}

// The replay clock owns its graph. Rebuilding it never edits the live roster.
export function timeline(history,peers,targets,contacts=new Map(),live=null){
  const list=(history?.events||[]).map(e=>({...e,from:e.sender||e.agent,to:e.recipient||e.ref||''}));
  const seen=new Set(list.map(e=>JSON.stringify([e.ts,e.from,e.to,e.subject])));
  for(const e of peers){
    if(!targets.has(e.from)&&!targets.has(e.to))continue;
    const k=JSON.stringify([e.ts,e.from,e.to,e.subject]);
    if(!seen.has(k)){list.push(e);seen.add(k);}
  }
  const lives=new Map([...contacts,...lifetimes(history)]);
  const range=history?.range;
  let start=range?.start_ts??Infinity,end=range?.end_ts||0;
  for(const e of list){start=Math.min(start,e.ts);end=Math.max(end,e.ts);}
  const retirements=new Set(list.filter(e=>e.kind==='retire'||e.kind==='exit').map(e=>e.from));
  const initial=new Set(history?.initial_state?.alive_agents||[]);
  for(const a of lives.values())if(a.retired_ts)end=Math.max(end,a.retired_ts+1);
  // For contacts absent from the live directory with no recorded Exit,
  // show only their observed span. Never label this estimate as a retirement.
  const lastSeen=new Map();
  if(live)for(const e of list)for(const name of [e.from,e.to]){
    const info=contacts.get(name);
    if(info&&!info.retired_ts&&!retirements.has(name)&&!live.has(name))
      lastSeen.set(name,Math.max(lastSeen.get(name)||0,info.lastSeen||0,e.ts));
  }
  for(const [from,ts] of lastSeen)if(ts+1<end)
    list.push({kind:'last seen',from,ts:ts+1});
  for(const [name,a] of lives){
    if(a.retired_ts&&a.retired_ts<=start){initial.delete(name);continue;}
    if(a.retired_ts&&!retirements.has(name)){
      list.push({kind:'retire',ts:a.retired_ts,from:name});
    }
    if(a.inception_ts>start){
      initial.delete(name);
      if(a.inception_ts<=end)list.push({kind:'birth',ts:a.inception_ts,from:name});
    }else if(a.inception_ts)initial.add(name);
  }
  end=Math.max(end,start+1);
  list.sort((a,b)=>a.ts-b.ts);
  const alive=new Map(),links=new Map(),parents=new Map(),asks=new Set(),exited=new Set();
  let cursor=0,clock=start,current=null;
  function add(name,parent,ts){
    const life=lives.get(name);
    if(!name||exited.has(name)||life?.inception_ts>ts||
      (life?.retired_ts&&life.retired_ts<=ts))return;
    if(!alive.has(name))alive.set(name,parent);
  }
  function reset(group=false){
    alive.clear();links.clear();parents.clear();asks.clear();exited.clear();cursor=0;clock=start;current=null;
    for(const name of initial)if(!group||targets.has(name))add(name,undefined,start);
  }
  function passes(e,group){
    return !group||(targets.has(e.from)&&(!e.to||targets.has(e.to)));
  }
  function advance(ts,group){
    if(ts<clock)reset(group);
    clock=ts;
    const batch=[];
    while(cursor<list.length&&list[cursor].ts<=clock){
      const e=list[cursor++];
      if(!passes(e,group))continue;
      current=e;batch.push(e);
      const {from,to,kind}=e;
      if(kind==='exit'||kind==='retire'||kind==='last seen'){
        exited.add(from);alive.delete(from);asks.delete(from);
        for(const map of [links,parents])for(const [k,v] of map)
          if(v.source===from||v.target===from)map.delete(k);
      }else if(kind==='ask_start'){add(from,undefined,e.ts);if(alive.has(from))asks.add(from);}
      else if(kind==='ask_end')asks.delete(from);
      else if(kind==='birth')add(from,undefined,e.ts);
      else if(to&&from&&from!==to){
        add(from,to,e.ts);add(to,from,e.ts);
        if(!alive.has(from)||!alive.has(to))continue;
        if(kind==='spawn')parents.set(from+'|'+to,{source:from,target:to});
        else{
          const k=[from,to].sort().join('|');
          if(!links.has(k))links.set(k,{source:from,target:to,count:0});
          links.get(k).count++;
        }
      }
    }
    return batch;
  }
  reset();
  return {list,start,end,alive,asks,links,parents,targets,advance,reset,passes,
    get atNow(){return clock>=end;},get clock(){return clock;},get cursor(){return cursor;},get current(){return current;}};
}

export function mount({panel,svg,sim,local,record,refresh,reduced,ask,deliver,clearMail,dust}){
  const life=new AbortController();
  const {signal}=life;
  const sheet=element('link');
  sheet.rel='stylesheet';
  sheet.href=new URL('./planetarium_replay.css',import.meta.url);
  document.head.append(sheet);
  const head=panel.querySelector('.planetarium-head');
  const modes=element('div','pr-modes');
  head.insertBefore(modes,head.querySelector('.lineage-close'));
  const bar=element('div','pr-bar'),detail=element('div','pr-detail'),line=element('div','pr-line');
  const scope=element('span','pr-scope'),subject=element('button','pr-subject'),notice=element('span','pr-notice');
  const track=element('input','pr-track'),time=element('time'),actions=element('div','pr-actions');
  track.type='range';
  track.min='0';
  track.setAttribute('aria-label','Replay time');
  const box=element('dialog','pr-dialog');
  panel.append(bar,box);
  panel.classList.add('pr-open');
  const picked=new Set(),rows=new Map(),machines=new Map();
  let fixed=false,pins=new Set(),all=false,frame=0,busy=false,archive=null,intent=0;
  let run=null,group=false,travel=true,compact=false,last=0,held=false;
  let hasRoster=false,peers=[],peerNote='',localNote='',speed=1,hold=2000,askMs=1000;
  const focus=()=>fixed&&pins.size?pins:picked;
  const who=id=>{
    const a=rows.get(id);
    return remote(a)?a.name+'@'+(machines.get(a.machine_id)?.slug||a.machine_id):id;
  };
  const names=set=>[...set].map(who).join(', ');
  const a1=button('A1','Follow selection',()=>mode(false));
  const a2=button('A2','Pin history',()=>mode(true));
  const expand=button('people','Show all agents',()=>{finish();all=!all;refresh(true);paint();});
  const past=button('archive','Browse past agents',browse);
  modes.append(a1,a2,expand,past);
  const play=button('play','Replay',start);
  const prev=button('back','Previous event',()=>skip(-1));
  const next=button('next','Next event',()=>skip(1));
  const now=button('now','Return to present',finish);
  const pin=button('pin','Pin selection',()=>{
    pins=pins.size?new Set():new Set(picked);finish();paint();
  });
  const list=button('list','Edit selection',()=>directory(false));
  const clear=button('close','Clear selection',()=>{picked.clear();adjust();});
  const resume=button('resume','Preview Resume',()=>preview(false));
  const exit=button('exit','Preview Exit',()=>preview(true));
  exit.classList.add('pr-exit');
  const layout=button('layout','Compact controls',()=>{
    compact=!compact;
    bar.classList.toggle('pr-compact',compact);
    tools.hidden=compact;
    tune.hidden=!compact;
    configure(layout,compact?'strip':'layout',compact?'Expanded controls':'Compact controls');
    paint();
  });
  const tune=button('tune','Replay settings',()=>{tools.hidden=!tools.hidden;paint();});
  tune.hidden=true;
  const tools=element('div','pr-tools');
  const only=button('group','Group only',()=>{
    group=!group;
    if(run){markers();seek(run.clock);}
    paint();
  });
  const tt=button('clock','Time travel',()=>{
    travel=!travel;
    if(run)seek(run.clock);
    paint();
  });
  function slider(icon,label,min,max,value,change){
    const wrap=element('label','pr-slider');
    const control=element('input'),output=element('output');
    wrap.title=label;
    wrap.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+paths[icon]+'"/></svg>';
    control.type='range';control.min=0;control.max=1000;
    control.setAttribute('aria-label',label);
    function set(n){
      n=Math.min(max,Math.max(min,n));
      output.textContent=change(n);
      control.value=Math.round(1000*Math.log(n/min)/Math.log(max/min));
      control.setAttribute('aria-valuetext',output.textContent);
    }
    control.oninput=()=>set(min*Math.pow(max/min,control.value/1000));
    control.onkeydown=e=>{
      if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
      e.preventDefault();
      control.value=+control.value+(e.key==='ArrowRight'?1:-1)*(e.shiftKey?50:10);
      control.oninput();
    };
    set(value);wrap.append(control,output);tools.append(wrap);
    return set;
  }
  const rate=slider('speed','Playback speed',1,20160,1,n=>'×'+(speed=n<10?+n.toFixed(1):Math.round(n)));
  const preset=button('next','Cycle speed presets',()=>{
    rate([1,60,2880,10000].find(n=>n>speed)||1);
  });

  slider('mail','Mail duration',100,15000,hold,n=>(hold=Math.round(n/100)*100)/1000+'s');
  slider('ask','Ask indicator duration',100,15000,askMs,n=>(askMs=Math.round(n/100)*100)/1000+'s');
  const auto=button('auto','Fit replay to 30 seconds',()=>rate((run.end-run.start)/30));
  tools.append(preset,auto,only,tt);
  const axis=element('div','pr-axis'),ticks=element('div','pr-ticks'),marks=element('div','pr-marks');
  track.max=1000000;
  axis.append(marks,track,ticks);
  actions.append(pin,list,clear,resume,exit,layout);
  detail.append(scope,subject,notice,actions);
  line.append(play,prev,axis,next,time,now,tune);
  bar.append(detail,tools,line);
  const pressed=(el,value)=>el.setAttribute('aria-pressed',String(value));
  function mode(value){
    if(value===fixed)return;
    fixed=value;pins=fixed?new Set(picked):new Set();adjust();
  }
  function toggle(id){
    if(picked.has(id))picked.delete(id);else picked.add(id);
    adjust();
  }
  function adjust(){
    if(!fixed||!pins.size)finish();
    refresh();paint();
  }
  function wide(){return all;}
  function project(graph){
    const seen=new Set();
    for(const g of graph.nodes){
      const a=g._agent||g;
      seen.add(key(a));rows.set(key(a),a);
    }
    if(run?.atNow)return;
    const include=new Set([...picked,...pins]);
    if(all)for(const [id,a] of rows)if(a.running)include.add(id);
    for(const id of include){
      const a=rows.get(id);
      if(!a||seen.has(id))continue;
      graph.nodes.push(makeNode(who(id),a));
    }
  }
  function makeNode(name,a){
    const m=machines.get(a.machine_id);
    return record(a,{name,displayName:a.name,isRemote:remote(a),machineId:m?.id,
      machineName:m?.name,machineTone:m?.tone_token,_machine:m,
      retired:a.category==='retired',state:a.running?'run':a.category});
  }
  const metadata=new Map();
  function graph(){
    if(!run||run.atNow||!travel)return null;
    const nodes=[];
    for(const name of run.alive.keys()){
      const meta=metadata.get(name);
      const a={...meta,name:meta?.name||name,category:'agent',running:true,
        act_state:run.asks.has(name)?'ask':'idle',ctx_used:null,ctx_window:null};
      nodes.push(makeNode(name,a));
    }
    return {nodes,edges:[...run.links.values()],spawn:[...run.parents.values()],machineCount:machines.size};
  }
  function seed(node,next,prev,x,y){
    if(!run||run.atNow||!travel||prev.has(node.name))return;
    const parent=run.alive.get(node.name),p=next.get(parent)||prev.get(parent);
    const angle=Math.random()*Math.PI*2,dx=Math.cos(angle),dy=Math.sin(angle);
    return {x:(p?.x??x)+42*dx,y:(p?.y??y)+42*dy,vx:4*dx,vy:4*dy};
  }
  function eventText(e){
    return [e.from,e.to?'→ '+e.to:'',e.subject||e.kind].filter(Boolean).join('  ');
  }
  function inspect(e){
    if(!e)return;
    dialog(fmt.format(e.ts*1000));
    box.append(element('p','',eventText(e)));
  }
  subject.onclick=()=>inspect(run?.current);
  function markers(){
    ticks.replaceChildren();marks.replaceChildren();
    if(!run)return;
    const span=run.end-run.start;
    for(let i=0;i<5;i++){
      const d=new Date((run.start+span*i/4)*1000);
      ticks.append(element('span','',span>86400?d.toLocaleDateString('en-GB',{day:'numeric',month:'short'}):d.toTimeString().slice(0,5)));
    }
    for(const e of run.list){
      const mark=element('button','pr-mark');
      mark.style.left=(e.ts-run.start)/span*100+'%';
      mark.dataset.kind=e.kind;
      mark.title=fmt.format(e.ts*1000)+' · '+eventText(e);
      mark.setAttribute('aria-label',mark.title);
      mark.tabIndex=-1;
      mark.disabled=!run.passes(e,group);
      mark.onclick=()=>{stop();seek(e.ts);};
      marks.append(mark);
    }
  }
  let shown=-1;
  function clock(){
    const pct=run?(run.clock-run.start)/(run.end-run.start):1;
    track.value=Math.round(1000000*pct);
    marks.style.setProperty('--passed',pct*100+'%');
    const stamp=run&&!run.atNow?fmt.format(run.clock*1000):'Now';
    if(time.textContent!==stamp){
      time.textContent=stamp;track.setAttribute('aria-valuetext',stamp);
    }
    if(shown===run?.cursor)return;
    shown=run?.cursor;
    const e=run?.atNow?null:run?.current;
    subject.textContent=busy?'Loading…':e?eventText(e):'';
    subject.title=subject.textContent;
    subject.disabled=!e;
  }
  function paint(){
    pressed(a1,!fixed);pressed(a2,fixed);pressed(expand,all);
    pressed(tt,travel);pressed(only,group);pressed(tune,!tools.hidden);
    configure(expand,'people',all?'Restore view':'Show all agents',sim.gmap.size);
    pin.hidden=!fixed;pin.disabled=!pins.size&&!picked.size;
    pressed(pin,!!pins.size);
    configure(pin,'pin',pins.size?'Unpin history':'Pin selection',pins.size);
    configure(list,'list','Edit selection',picked.size);
    clear.hidden=resume.hidden=exit.hidden=!picked.size;
    configure(play,frame?'pause':'play',frame?'Pause':run?'Play':'Replay');
    play.disabled=busy;auto.disabled=now.disabled=prev.disabled=next.disabled=track.disabled=!run;
    scope.textContent=(focus().size?names(focus()):'All')+(run?' · '+run.list.filter(e=>run.passes(e,group)).length:'');
    scope.title=scope.textContent;
    notice.textContent=[localNote,peerNote].filter(Boolean).join(' · ');
    notice.title=notice.textContent;
    for(const [name,g] of sim.gmap){
      const grp=sim.gEls?.node?.get(name)?.grp;
      if(!grp)continue;
      grp.classList.toggle('pr-picked',picked.has(nodeKey(g)));
      grp.classList.toggle('pr-pinned',pins.has(nodeKey(g)));
      grp.classList.toggle('pr-asking',!!run?.asks.has(name));
    }
    shown=-1;clock();
  }
  function stop(){intent++;cancelAnimationFrame(frame);frame=0;busy=false;held=false;}
  function finish(){
    stop();
    if(run){
      run=null;flush();markers();refresh(true);
    }
    paint();
  }
  let epoch=0,active=0;
  const pending=[],asks=new Map();
  function flush(){
    epoch++;active=0;pending.length=0;clearMail();
    for(const animation of asks.values())animation.cancel();
    asks.clear();
  }
  function drain(){
    const version=epoch;
    while(active<6&&pending.length){
      const e=pending.shift();
      const flight=deliver(e,hold);
      if(!flight)continue;
      active++;
      flight.finally(()=>{if(version===epoch){active--;drain();}});
    }
  }
  function apply(ts,silent=false){
    const batch=run.advance(ts,group);
    // A missing retirement cannot be inferred from inactivity. At the right
    // edge render the live graph itself, including its current peer filter.
    if(run.atNow){if(!silent)flush();refresh(true);paint();return;}
    if(batch.length||silent){
      if(!silent&&travel)for(const e of batch)if(e.kind==='exit'||e.kind==='retire')dust(e.from);
      const before=new Set(sim.gmap.keys());
      refresh(silent);
      if(!silent&&!reduced())for(const [name,{grp}] of sim.gEls.node){
        if(!before.has(name))grp.animate([{opacity:0},{opacity:1}],{duration:380,easing:'ease-out'});
      }
      if(!silent)for(const e of batch){
        if(e.kind==='ask_start'){
          const grp=sim.gEls.node.get(e.from)?.grp;
          if(grp){
            asks.get(e.from)?.cancel();
            const glyph=ask(grp);
            const fade=glyph.animate([{opacity:1,offset:.85},{opacity:reduced()?1:0}],askMs);
            fade.onfinish=fade.oncancel=()=>{
              glyph.remove();
              if(asks.get(e.from)===fade)asks.delete(e.from);
            };
            asks.set(e.from,fade);
          }
        }
        if(e.to&&['mail_sent','mail_recv','spawn'].includes(e.kind))pending.push(e);
      }
      if(pending.length>40)pending.splice(0,pending.length-40);
      drain();paint();
    }else clock();
  }
  function seek(ts){
    if(!run)return;
    flush();last=0;run.reset(group);
    apply(Math.min(run.end,Math.max(run.start,ts)),true);
  }
  function skip(step){
    if(!run)return;
    stop();
    const e=step<0?run.list.findLast(e=>e.ts<run.clock&&run.passes(e,group)):
      run.list.find(e=>e.ts>run.clock&&run.passes(e,group));
    seek(e?.ts??(step<0?run.start:run.end));
  }
  track.onpointerdown=()=>{held=true;};
  window.addEventListener('pointerup',()=>{held=false;last=0;},{signal});
  window.addEventListener('pointercancel',()=>{held=false;last=0;},{signal});
  track.oninput=()=>{if(run)seek(run.start+(run.end-run.start)*track.value/1000000);};
  function tick(t){
    if(!run||signal.aborted)return;
    if(last&&!held)apply(Math.min(run.end,run.clock+(t-last)*speed/1000));
    last=t;
    if(run.clock>=run.end){stop();paint();return;}
    frame=requestAnimationFrame(tick);
  }
  function retryReplay(){
    // Keep the live graph. A peer-only fallback would cache a failed load
    // as a valid replay and turn the next click into Resume.
    busy=false;
    localNote='Couldn’t load replay. Press play to retry.';
    paint();
  }
  async function start(){
    if(frame){stop();paint();return;}
    if(busy)return;
    if(!run){
      const token=++intent;
      busy=true;localNote='';paint();
      const targets=new Set(focus().size?[...focus()].map(who):[...rows].filter(([,a])=>a.running).map(([id])=>who(id)));
      const selected=[...targets].filter(n=>!n.includes('@'));
      const data=selected.length?await get('agent-history?include_pane_states=1&names='+encodeURIComponent(selected.join(','))).catch(()=>null):null;
      if(signal.aborted||token!==intent)return;
      if(selected.length&&!data?.ok)return retryReplay();
      // Peer snapshots can contain months-old messages. The history endpoint
      // only covers seven days, so older traffic has no matching lifetimes.
      const cutoff=(data?.range?.end_ts??Date.now()/1000)-7*86400;
      const recent=peers.filter(e=>e.ts>=cutoff);
      const contacts=await counterpartHistory(data,get,()=>signal.aborted||token!==intent,recent,targets);
      if(signal.aborted||token!==intent)return;
      if(!contacts)return retryReplay();
      busy=false;
      localNote=contacts.partial?'Partial history':data?.total_raw>data?.events?.length?'Sampled':'';
      const live=new Set([...rows].filter(([,a])=>a.running).map(([id])=>who(id)));
      run=timeline(data,recent,targets,contacts.agents,hasRoster?live:null);
      if(run.list.some(e=>e.kind==='last seen'))localNote=[localNote,'Last seen estimates'].filter(Boolean).join(' · ');
      run.reset(group);
      if(!run.list.length){run=null;localNote='No events';paint();return;}
      metadata.clear();
      for(const [id,a] of rows)metadata.set(who(id),a);
      const span=run.end-run.start;
      rate(span/30);
      markers();flush();refresh(true);
    }else if(run.clock>=run.end)seek(run.start);
    last=0;frame=requestAnimationFrame(tick);paint();
  }
  window.addEventListener('keydown',e=>{
    if(box.open||e.target?.matches('input,textarea,[contenteditable=true]'))return;
    if(e.code==='Space'&&run){e.preventDefault();e.stopImmediatePropagation();start();}
  },{capture:true,signal});
  async function get(path){
    const r=await fetch('/telemetry/'+path,{signal,cache:'no-store'});
    if(!r.ok)throw Error(String(r.status));
    return r.json();
  }
  async function read(){
    for(const a of local())rows.set(a.name,a);
    const snap=await get('peer-snapshot').catch(()=>null);
    if(signal.aborted)return;
    hasRoster=Array.isArray(snap?.agents)&&snap.agents.some(a=>a.isLocal&&a.running);
    for(const m of snap?.machines||[])machines.set(m.id,m);
    for(const a of snap?.agents||[])rows.set(key(a),a);
    const remoteHosts=[...machines.values()].filter(m=>!m.isLocal);
    peerNote=!snap?'Peer history unavailable':remoteHosts.length?'Snapshot only · '+remoteHosts.map(m=>m.slug||m.name).join(', '):'';
    for(const msg of snap?.messages||[]){
      const from=msg.sender_party;
      for(const to of msg.recipients||[]){
        if(!remote(from)&&!remote(to)||!from?.name||!to?.name)continue;
        const label=a=>remote(a)?a.name+'@'+(machines.get(a.machine_id)?.slug||a.machine_id):a.name;
        peers.push({kind:'mail_sent',ts:msg.created_ts,subject:msg.subject,from:label(from),to:label(to)});
      }
    }
    refresh();paint();
  }
  function dialog(title){
    stop();paint();
    const header=element('div','pr-modal-head');
    header.append(element('strong','',title),button('close','Close preview',()=>box.close()));
    box.replaceChildren(header);
    if(!box.open)box.showModal();
    return header;
  }
  async function browse(){
    dialog('Past agents');
    const current=intent;
    if(!archive){
      box.append(element('p','','Loading…'));
      const result=await get('agents?days=all').catch(()=>null);
      if(signal.aborted||!box.open||current!==intent)return;
      if(!result?.agents){box.lastChild.textContent='Roster unavailable';return;}
      archive=result.agents.filter(a=>!a.running&&a.category!=='warmup');
    }
    directory(true);
  }
  function directory(pastOnly=false){
    dialog(pastOnly?'Past agents':'Agents');
    const search=element('input','pr-search');
    search.type='search';search.placeholder='Search';search.setAttribute('aria-label','Search agents');
    const items=element('div','pr-items');
    box.append(search,items);
    function filter(){
      const query=search.value.toLowerCase();
      items.replaceChildren();
      const source=pastOnly?archive:[...rows.values()].sort((a,b)=>Number(picked.has(key(b)))-Number(picked.has(key(a))));
      for(const a of source){
        const id=key(a);
        const label=who(id)+' · '+(a.program||'')+' · '+(a.running?a.annot?.role||'Running':a.category||'Stopped');
        if(!label.toLowerCase().includes(query))continue;
        const item=element('button','pr-row',label);
        item.setAttribute('aria-pressed',String(picked.has(id)));
        item.onclick=()=>{rows.set(id,a);toggle(id);item.setAttribute('aria-pressed',String(picked.has(id)));};
        items.append(item);
      }
    }
    search.oninput=filter;filter();
  }
  function preview(exiting){
    const verb=exiting?'Exit':'Resume';
    const eligible=[...picked].filter(id=>{
      const a=rows.get(id);
      return exiting?a?.running:!a?.running&&a?.category!=='retired'&&a?.resume_capability?.supported!==false;
    });
    dialog(verb+' '+eligible.length+' · Preview');
    box.append(element('p','','Simulation only · '+(picked.size-eligible.length)+' skipped'));
    for(const id of eligible)box.append(element('div','pr-row',who(id)+' · '+(rows.get(id)?.program||'')));
    if(eligible.length)box.append(button('ok','Confirm preview',()=>{
      dialog('Simulation only');
      box.append(element('p','','Would '+verb.toLowerCase()+' '+eligible.length+' · '+eligible.map(who).join(', ')));
    }));
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();paint();}},{signal});
  read();
  return {wide,project,paint,graph,seed,active:()=>!!run&&!run.atNow,select:g=>{if(g)toggle(nodeKey(g));},
    dismiss(){if(box.open)box.close();else if(run)finish();else return false;return true;},
    dispose(){
      stop();life.abort();box.close();
      panel.classList.remove('pr-open');
      for(const el of [sheet,modes,bar,box])el.remove();
      if(run)flush();
      for(const el of svg.querySelectorAll(".pr-picked,.pr-pinned,.pr-asking"))el.classList.remove("pr-picked","pr-pinned","pr-asking");
    }};
}
