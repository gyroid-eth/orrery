// Full-screen only. Exit and Resume are still previews.
const paths={
  more:'M5 12h.1M12 12h.1M19 12h.1',
  speed:'M3 18a10 10 0 1 1 18 0M12 15l5-7',clock:'M4 4v6h6M4 10a8 8 0 1 1 1 7M12 8v5l3 2',
  auto:'M8 3h8M12 3v3M20 5l-2 2M12 9v5M20 14a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  ask:'M8 8a4 4 0 1 1 6 3.5Q12 13 12 15M12 19v1',
  mail:'M3 5h18v14H3zM3 6l9 7 9-7',group:'M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4',
  people:'M2 20v-2a6 6 0 0 1 12 0v2M12 6a4 4 0 1 1-8 0 4 4 0 1 1 8 0M16 3a4 4 0 0 1 0 7m1 3q5 1 5 7',
  play:'M6 4l13 8-13 8Z',pause:'M8 5v14m8-14v14',now:'M5 5l10 7-10 7ZM19 5v14',
  back:'M15 5l-7 7 7 7',next:'M9 5l7 7-7 7',exit:'M10 4H4v16h6M9 12h12m-5-5 5 5-5 5',
  resume:'M4 4v6h6M4 10a8 8 0 1 1 1 7',ok:'M4 12l5 5L20 6',list:'M3 6h2m4 0h12M3 12h2m4 0h12M3 18h2m4 0h12',
  close:'M5 5l14 14M19 5L5 19',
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
function configure(el,icon,label){
  if(el.title===label&&el.childNodes.length)return;
  el.dataset.tip=el.title=label;
  el.setAttribute('aria-label',label);
  if(paths[icon])el.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[icon]+'"/></svg>';
  else el.textContent=icon;
}
const fmt=new Intl.DateTimeFormat('en-GB',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const key=a=>a.isLocal===false?a.machine_id+'/'+a.name:a.name;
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
  const bar=element('div','pr-bar'),line=element('div','pr-line');
  const scope=element('span','pr-scope'),notice=element('small','pr-notice');
  const track=element('input','pr-track'),time=element('time');
  track.type='range';
  track.min='0';
  track.setAttribute('aria-label','Replay time');
  const box=element('dialog','pr-dialog');
  panel.append(bar,box);
  panel.classList.add('pr-open');
  const picked=new Set(),rows=new Map(),machines=new Map();
  const hosts=new Map(),localNames=new Set(),peerNames=new Map();
  // The graph may carry the machine on the node rather than on _agent.
  // Normalize it before indexing, including when the first snapshot arrives.
  function identify(node,resolveBare=true){
    const a=node._agent||node;
    const machine=a.machine_id||a.machineId||node.machineId;
    const host=node._machine||hosts.get(machine)||
      hosts.get(a.machine_slug||a.peer_id)||hosts.get(a.party?.mail_instance_id||a.mail_instance_id);
    const name=a.name||node.displayName||node.name;
    if(host?.isLocal===false||node.isRemote||a.isRemote||remote(a)||remote(node)||a.program==='peer-mail'){
      const machine_id=host?.id||machine||a.machine_slug||a.peer_id||
        a.party?.mail_instance_id||a.mail_instance_id||name.split('@')[1]||'peer';
      if(remote(a)&&a.machine_id===machine_id&&!name.includes('@'))return a;
      return {...a,name:name.split('@')[0],machine_id,isLocal:false};
    }
    if(resolveBare&&!localNames.has(name)&&peerNames.has(name))return peerNames.get(name);
    // The graph can render before the machine table resolves.
    return machine&&!a.machine_id?{...a,machine_id:machine}:a;
  }
  const nodeKey=g=>key(identify(g));
  let all=false,frame=0,busy=false,archive=null,intent=0;
  let run=null,group=false,travel=true,last=0,held=false;
  let hasRoster=false,peers=[],peerNote='',localNote='',speed=1,hold=2000,askMs=1000;
  const label=a=>remote(a)?a.name+'@'+(machines.get(a.machine_id)?.slug||a.machine_id):a.name;
  const who=id=>rows.has(id)?label(rows.get(id)):id;
  const names=set=>[...set].map(who).join(', ');
  const expand=button('people','Show all agents',()=>{finish();all=!all;refresh(true);paint();});
  const past=button('archive','Browse past agents',browse);
  const play=button('play','Replay',start);
  const prev=button('back','Previous event',()=>skip(-1));
  const next=button('next','Next event',()=>skip(1));
  const now=button('now','Return to present',finish);
  const list=button('list','Edit selection',()=>directory(false));
  const clear=button('close','Clear selection',()=>{picked.clear();adjust();});
  const resume=button('resume','Preview Resume',()=>preview(false));
  const exit=button('exit','Preview Exit',()=>preview(true));
  exit.classList.add('pr-exit');
  const tools=element('div','pr-float pr-tools');
  const rates=element('div','pr-float pr-rates');
  const peak=element('div','pr-float pr-peak');
  const status=element('div','pr-status');
  status.setAttribute('role','status');
  const axis=element('div','pr-axis'),wave=element('div','pr-wave');
  const needle=element('span','pr-needle');
  const day=element('small'),stamp=element('span');
  const multiplier=element('output','pr-multiplier');
  const more=button('more','Graph and replay settings',()=>togglePanel(tools));
  const pace=button('speed','Playback speed',()=>togglePanel(rates));
  const popups=[tools,rates,peak];
  let clearance=null;
  function hidePeak(){
    clearance?.disconnect();
    clearance=null;
    peak.hidden=true;
    peak.classList.remove('pr-below');
  }
  function hidePanels(){
    hidePeak();
    for(const el of popups)el.hidden=true;
    more.setAttribute('aria-expanded','false');
    pace.setAttribute('aria-expanded','false');
  }
  function dismiss(){
    if(box.open)box.close();
    else if(!tools.hidden||!rates.hidden||!peak.hidden){
      const trigger=!tools.hidden?more:!rates.hidden?pace:track;
      hidePanels();trigger.focus({preventScroll:true});
    }else if(run)finish();
    else return false;
    return true;
  }
  function togglePanel(el){
    const open=el.hidden;
    hidePanels();
    if(!open)return;
    el.hidden=false;
    (el===tools?more:pace).setAttribute('aria-expanded','true');
    el.querySelector('button:enabled')?.focus({preventScroll:true});
  }
  hidePanels();
  document.addEventListener('pointerdown',e=>{
    if(!popups.some(el=>el.contains(e.target))&&!more.contains(e.target)&&!pace.contains(e.target))hidePanels();
  },{signal,capture:true});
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
  function numeric(label,value,min,max,unit,change){
    const wrap=element('label','pr-number'),input=element('input');
    wrap.title=label;
    input.type='number';input.min=min;input.step='0.1';input.max=max;
    input.setAttribute('aria-label',label);
    input.value=value;
    input.onchange=()=>{
      if(Number.isFinite(input.valueAsNumber)){
        value=Math.max(min,Math.min(max,Math.round(input.valueAsNumber*10)/10));
        value=change(value)??value;
      }
      input.value=value;
    };
    wrap.append(input,unit);
    return wrap;
  }
  function duration(icon,label,seconds,change){
    const wrap=numeric(label,seconds,.1,15,'s',n=>{change(n*1000);});
    wrap.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+paths[icon]+'"/></svg>');
    return wrap;
  }
  let automatic=true;
  const custom=numeric('Custom playback speed',1,1,20160,'×',n=>rate(n));
  const auto=button('auto','Fit replay to 30 seconds',()=>{
    rate(run?(run.end-run.start)/30:1,true);
    hidePanels();
  });
  const presets=[1,60,2880,10000];
  const choices=presets.map(n=>button(n+'×','Play at '+n+'×',()=>{
    rate(n);hidePanels();
  }));
  function rate(n,fit=false){
    automatic=fit;
    speed=Math.min(20160,Math.max(1,n<10?+n.toFixed(1):Math.round(n)));
    custom.querySelector('input').value=speed;
    multiplier.textContent=automatic&&!run?'Auto':speed+'×';
    pressed(auto,automatic);
    choices.forEach((choice,i)=>pressed(choice,!automatic&&presets[i]===speed));
    return speed;
  }
  const rateRow=element('div','pr-buttons');
  rateRow.append(auto,custom);
  rates.append(...choices,rateRow);
  const transport=element('div','pr-buttons'),actions=element('div','pr-buttons');
  const lengths=element('div','pr-buttons');
  transport.append(prev,next,now,only,tt);
  actions.append(expand,past,list,clear,resume,exit);
  lengths.append(duration('mail','Mail duration',2,n=>hold=n),duration('ask','Ask duration',1,n=>askMs=n));
  tools.append(scope,actions,transport,lengths,notice);
  modes.append(more);
  time.append(day,stamp);
  track.max=1000000;
  track.title='Drag to seek or select a peak for events';
  axis.append(wave,needle,track);
  line.append(play,time,axis,multiplier,pace);
  bar.append(peak,line,status,rates);
  panel.append(tools);
  const pressed=(el,value)=>el.setAttribute('aria-pressed',String(value));
  rate(1,true);
  function toggle(id){
    if(picked.has(id))picked.delete(id);else picked.add(id);
    adjust();
  }
  function adjust(){
    finish();
    refresh();paint();
  }
  function wide(){return all;}
  function project(graph){
    const seen=new Set();
    for(const g of graph.nodes){
      const a=identify(g);
      if(remote(a))peerNames.set(a.name,a);
      seen.add(key(a));rows.set(key(a),a);
    }
    if(run?.atNow)return;
    const include=new Set(picked);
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
  const eventsByKind={
    birth:'Joined',retire:'Retired',exit:'Exited','last seen':'Last seen',
    ask_start:'Asked for approval',ask_end:'Approval ended',spawn:'Spawned',
    mail_sent:'Sent mail',mail_recv:'Received mail'
  };
  const clockFormat=new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const dateFormat=new Intl.DateTimeFormat('en-GB',{day:'numeric',month:'short'});
  let bins=[],eventCount=0;
  function bucketCount(){
    return Math.max(1,Math.min(240,Math.floor(axis.clientWidth/5)));
  }
  function markers(){
    hidePeak();
    wave.replaceChildren();
    bins=[];eventCount=0;
    if(!run)return;
    bins=Array.from({length:bucketCount()},()=>[]);
    for(const e of run.list){
      if(!run.passes(e,group))continue;
      const index=Math.floor((e.ts-run.start)/(run.end-run.start)*bins.length);
      bins[Math.min(index,bins.length-1)].push(e);
      eventCount++;
    }
    // Use one symmetric bar per interval, regardless of the raw event count.
    const max=Math.max(1,...bins.map(bin=>bin.length));
    const fragment=document.createDocumentFragment();
    for(const bin of bins){
      const tick=element('i');
      tick.style.height=(2+Math.round(28*Math.log1p(bin.length)/Math.log1p(max)))+'px';
      fragment.append(tick);
    }
    wave.append(fragment);
  }
  const resize=new ResizeObserver(()=>{
    if(run&&bins.length!==bucketCount())markers();
  });
  resize.observe(axis);
  // Measure the painted SVG groups, including the detached name and role
  // layers. Keep the waveform fixed even when the graph needs less height.
  function placePeak(index){
    clearance?.disconnect();
    clearance=null;
    const barRect=bar.getBoundingClientRect();
    const width=peak.offsetWidth;
    const right=barRect.width-width;
    const anchor=axis.offsetLeft+(index+.5)*axis.clientWidth/bins.length;
    const sides=anchor<barRect.width/2?[0,right]:[right,0];
    const gap=8;
    const top=barRect.top+peak.offsetTop-gap;
    const bottom=top+peak.offsetHeight+2*gap;
    const nodes=svg.querySelectorAll('[data-telemetry-node],[data-label-for],.prole,.annot-lab');
    const bounds=Array.from(nodes,n=>n.getBoundingClientRect());
    const side=right>=width?sides.find(x=>{
      const left=barRect.left+x;
      return !bounds.some(r=>r.width&&r.height&&r.top<bottom&&r.bottom>top&&
        r.right>left-gap&&r.left<left+width+gap);
    }):undefined;
    if(side===undefined){
      peak.classList.add('pr-below');
      peak.style.left=Math.max(0,Math.min(right,anchor-width/2))+'px';
      return;
    }
    peak.style.left=side+'px';
    // As the force layout settles, yield the whole row if a label crosses
    // the card. No polling or per-frame layout reads.
    const root=panel.getBoundingClientRect();
    const left=barRect.left+side-gap;
    const margin=[root.top-top,left+width+2*gap-root.right,bottom-root.bottom,root.left-left];
    clearance=new IntersectionObserver((entries,observer)=>{
      if(observer!==clearance||!entries.some(e=>e.isIntersecting))return;
      observer.disconnect();
      clearance=null;
      peak.classList.add('pr-below');
    },{root:panel,rootMargin:margin.map(v=>Math.round(v)+'px').join(' ')});
    for(const node of nodes)clearance.observe(node);
  }
  function inspectPeak(index){
    const events=bins[index];
    if(!events?.length)return;
    stop();
    const first=events[0],end=events.at(-1);
    const nearest=events.reduce((a,b)=>Math.abs(b.ts-run.clock)<Math.abs(a.ts-run.clock)?b:a);
    paint();
    hidePanels();
    const header=element('div','pr-modal-head');
    const sameDay=dateFormat.format(first.ts*1000)===dateFormat.format(end.ts*1000);
    const until=(sameDay?clockFormat:fmt).format(end.ts*1000);
    const range=fmt.format(first.ts*1000)+(end.ts===first.ts?'':' – '+until);
    header.append(element('strong','',range),element('small','',events.length+(events.length===1?' event':' events')),
      button('close','Close events',()=>{hidePanels();track.focus();}));
    const items=element('div','pr-items');
    for(const e of events){
      const item=element('button','pr-event');
      const title=[e.from,e.to].filter(Boolean).join(' → ');
      const note=e.subject||eventsByKind[e.kind]||'Activity';
      item.title=[title,note].join('\n');
      item.append(element('time','',clockFormat.format(e.ts*1000)),element('span','',title),element('small','',note));
      pressed(item,e===nearest);
      item.onclick=()=>{
        seek(e.ts);
        for(const row of items.children)pressed(row,row===item);
        if(!peak.classList.contains('pr-below'))placePeak(index);
      };
      items.append(item);
    }
    peak.replaceChildren(header,items);
    peak.hidden=false;
    placePeak(index);
    const selected=items.querySelector('[aria-pressed=true]');
    items.scrollTop=selected.offsetTop-items.offsetTop;
  }
  function clock(){
    const pct=run?(run.clock-run.start)/(run.end-run.start):1;
    track.value=Math.round(1000000*pct);
    axis.style.setProperty('--passed',pct*100+'%');
    const ts=run&&!run.atNow?run.clock*1000:null;
    const date=ts===null?'':dateFormat.format(ts);
    const value=ts===null?'Now':clockFormat.format(ts);
    if(day.textContent!==date||stamp.textContent!==value){
      day.textContent=date;stamp.textContent=value;
      track.setAttribute('aria-valuetext',(date+' '+value).trim());
    }
  }
  function paint(){
    pressed(expand,all);pressed(tt,travel);pressed(only,group);
    configure(expand,'people',all?'Restore view':'Show all agents');
    more.classList.toggle('pr-selected',!!picked.size);
    clear.hidden=resume.hidden=exit.hidden=!picked.size;
    configure(play,frame?'pause':'play',frame?'Pause':run?'Play':'Replay');
    play.disabled=busy;
    now.disabled=prev.disabled=next.disabled=track.disabled=!run;
    axis.classList.toggle('pr-empty',!run);
    const count=sim.gmap.size;
    scope.textContent=picked.size?names(picked):count+(count===1?' agent':' agents');
    scope.title=scope.textContent;
    const summary=run?eventCount+' events, '+fmt.format(run.start*1000)+' – '+fmt.format(run.end*1000):'';
    notice.textContent=[summary,localNote,peerNote].filter(Boolean).join('\n');
    multiplier.textContent=automatic&&!run?'Auto':speed+'×';
    for(const [name,g] of sim.gmap){
      const grp=sim.gEls?.node?.get(name)?.grp;
      if(!grp)continue;
      grp.classList.toggle('pr-picked',picked.has(nodeKey(g)));
      grp.classList.toggle('pr-asking',!!run?.asks.has(name));
    }
    clock();
  }
  function stop(){
    intent++;cancelAnimationFrame(frame);frame=0;
    if(busy)status.textContent='';
    busy=false;held=false;
  }
  function finish(){
    stop();hidePanels();status.textContent=localNote='';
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
  let down=null;
  track.onpointerdown=e=>{
    if(!run||!e.isPrimary)return;
    down={x:e.clientX,id:e.pointerId};
    held=true;
  };
  function release(e){
    if(!down||e.pointerId!==down.id)return;
    const tap=e.type==='pointerup'&&Math.abs(e.clientX-down.x)<5;
    held=false;down=null;last=0;
    if(tap&&run){
      const rect=axis.getBoundingClientRect();
      const pct=(e.clientX-rect.left)/rect.width;
      if(pct>0&&pct<1)inspectPeak(Math.floor(pct*bins.length));
    }
  }
  window.addEventListener('pointerup',release,{signal});
  window.addEventListener('pointercancel',release,{signal});
  track.oninput=()=>{
    if(run){hidePeak();seek(run.start+(run.end-run.start)*track.value/1000000);}
  };
  track.onkeydown=e=>{
    if(!run)return;
    if(e.key==='Enter'){
      e.preventDefault();
      inspectPeak(Math.min(bins.length-1,Math.floor(track.value/track.max*bins.length)));
      if(!peak.hidden)peak.querySelector('[aria-pressed=true]').focus();
    }else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault();hidePeak();skip(e.key==='ArrowLeft'?-1:1);
    }
  };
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
    status.textContent='Couldn’t load replay. Press play to retry.';
    paint();
  }
  async function start(){
    hidePanels();
    if(frame){stop();paint();return;}
    if(busy)return;
    if(!run){
      const token=++intent;
      busy=true;localNote='';status.textContent='Loading…';paint();
      await rosterReady;
      if(signal.aborted||token!==intent)return;
      const targets=new Set(),selected=[];
      for(const [id,a] of rows){
        if(!(picked.size?picked.has(id):a.running))continue;
        targets.add(who(id));
        if(!remote(a)&&!a.name.includes('@'))selected.push(a.name);
      }
      const data=selected.length?await get('agent-history?include_pane_states=1&names='+encodeURIComponent(selected.join(','))).catch(()=>null):null;
      if(signal.aborted||token!==intent)return;
      if(selected.length&&!data?.ok)return retryReplay();
      // A Mail counterparty can be bare even when its roster entry is remote.
      // Qualify it for replay so it also stays out of the second local GET.
      const qualify=name=>peerNames.has(name)&&!localNames.has(name)?label(peerNames.get(name)):name;
      for(const event of data?.events||[]){
        for(const field of ['sender','recipient','ref']){
          if(event[field])event[field]=qualify(event[field]);
        }
      }
      // Peer snapshots can contain months-old messages. The history endpoint
      // only covers seven days, so older traffic has no matching lifetimes.
      const cutoff=(data?.range?.end_ts??Date.now()/1000)-7*86400;
      const recent=peers.filter(e=>e.ts>=cutoff);
      const contacts=await counterpartHistory(data,get,()=>signal.aborted||token!==intent,recent,targets);
      if(signal.aborted||token!==intent)return;
      if(!contacts)return retryReplay();
      busy=false;status.textContent='';
      localNote=contacts.partial?'Some agents have no recorded history.':
        data?.total_raw>data?.events?.length?'Some messages are omitted in busy periods.':'';
      const live=new Set([...rows].filter(([,a])=>a.running).map(([id])=>who(id)));
      run=timeline(data,recent,targets,contacts.agents,hasRoster?live:null);
      if(run.list.some(e=>e.kind==='last seen'))localNote=[localNote,'Missing exit times use the last recorded activity.'].filter(Boolean).join('\n');
      run.reset(group);
      if(!run.list.length){run=null;status.textContent='No events for this selection.';paint();return;}
      metadata.clear();
      for(const [id,a] of rows)metadata.set(who(id),a);
      const span=run.end-run.start;
      if(automatic)rate(span/30,true);
      markers();flush();refresh(true);
    }else if(run.clock>=run.end)seek(run.start);
    last=0;frame=requestAnimationFrame(tick);paint();
  }
  window.addEventListener('keydown',e=>{
    if(box.open||e.target?.matches('input,textarea,[contenteditable=true]'))return;
    if(e.code==='Space'&&run&&!e.target?.closest?.('button')){e.preventDefault();e.stopImmediatePropagation();start();}
  },{capture:true,signal});
  async function get(path){
    const r=await fetch('/telemetry/'+path,{signal,cache:'no-store'});
    if(!r.ok)throw Error(String(r.status));
    return r.json();
  }
  async function read(){
    const snap=await get('peer-snapshot').catch(()=>null);
    if(signal.aborted)return;
    for(const m of snap?.machines||[]){
      machines.set(m.id,m);
      for(const id of [m.id,m.slug,m.peer_id,m.mail_instance_id])if(id)hosts.set(id,m);
    }
    const directory=(snap?.agents||[]).map(a=>identify(a,false));
    const entries=[...rows.values(),...local(),...directory];
    // A local and a peer may share a name. Resolve bare aliases only after
    // both sides of the directory have been classified, independent of order.
    for(const a of directory)if(!remote(a))localNames.add(a.name);
    for(const entry of entries){
      const a=identify(entry,false);
      if(remote(a))peerNames.set(a.name,a);
    }
    rows.clear();
    for(const entry of entries){
      const a=identify(entry);
      rows.set(key(a),a);
      if(remote(a)&&!localNames.has(a.name)&&picked.delete(a.name))picked.add(key(a));
    }
    hasRoster=directory.some(a=>!remote(a)&&a.running);
    const remoteHosts=[...machines.values()].filter(m=>!m.isLocal);
    peerNote=!snap?'Couldn’t load other machines.':remoteHosts.length?'Other machines show recent messages only.':'';
    for(const msg of snap?.messages||[]){
      if(!msg.sender_party?.name)continue;
      const from=identify(msg.sender_party);
      for(const party of msg.recipients||[]){
        if(!party?.name)continue;
        const to=identify(party);
        if(!remote(from)&&!remote(to))continue;
        peers.push({kind:'mail_sent',ts:msg.created_ts,subject:msg.subject,from:label(from),to:label(to)});
      }
    }
    refresh();paint();
  }
  function dialog(title){
    stop();hidePanels();paint();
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
        const label=who(id);
        const info=[a.program,a.running?a.annot?.role||'Running':a.category||'Stopped'].filter(Boolean).join(' / ');
        if(!(label+' '+info).toLowerCase().includes(query))continue;
        const item=element('button','pr-row',label);
        item.append(element('small','',info));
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
    dialog(verb+' '+eligible.length+' (preview)');
    box.append(element('p','','Simulation only. '+(picked.size-eligible.length)+' skipped'));
    for(const id of eligible)box.append(element('div','pr-row',who(id)+'  '+(rows.get(id)?.program||'')));
    if(eligible.length)box.append(button('ok','Confirm preview',()=>{
      dialog('Simulation only');
      box.append(element('p','','Would '+verb.toLowerCase()+' '+eligible.length+' — '+eligible.map(who).join(', ')));
    }));
  }
  document.addEventListener('visibilitychange',()=>{if(document.hidden){stop();paint();}},{signal});
  const rosterReady=read();
  return {wide,project,paint,graph,seed,active:()=>!!run&&!run.atNow,select:g=>{if(g)toggle(nodeKey(g));},
    dismiss,
    dispose(){
      stop();life.abort();hidePeak();resize.disconnect();box.close();
      panel.classList.remove('pr-open');
      for(const el of [sheet,modes,bar,box,tools])el.remove();
      if(run)flush();
      for(const el of svg.querySelectorAll(".pr-picked,.pr-asking"))el.classList.remove("pr-picked","pr-asking");
    }};
}
