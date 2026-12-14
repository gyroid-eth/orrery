// Disposable full-screen prototype. The only network operation here is GET.
const paths={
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
const endpoint=a=>a?.name?key(a):'';
const remote=a=>a?.isLocal===false;

export function mount({panel,svg,sim,local,record,refresh}){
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
  let fixed=false,pins=new Set(),all=false,events=[],filtered=[],index=-1,frame=0,busy=false;
  let localNote='',peerNote='',archive=null,loaded=new Set(),intent=0;
  const focus=()=>fixed?pins:picked;
  const wide=()=>all||pins.size>0;
  const who=id=>{
    const a=rows.get(id);
    return remote(a)?a.name+'@'+(machines.get(a.machine_id)?.slug||a.machine_id):id;
  };
  const names=set=>[...set].map(who).join(', ');
  const a1=button('A1','Follow selection',()=>mode(false));
  const a2=button('A2','Pin history',()=>mode(true));
  const expand=button('people','Show all agents',()=>fixed?directory(true):toggleAll());
  const past=button('archive','Browse past agents',browse);
  modes.append(a1,a2,expand,past);
  const play=button('play','Replay',start);
  const prev=button('back','Previous event',()=>seek(index<0?filtered.length-1:Math.max(0,index-1)));
  const next=button('next','Next event',()=>seek(index+1));
  const now=button('now','Return to present',()=>seek(-1));
  const pin=button('pin','Pin selection',()=>{
    pins=pins.size?new Set():new Set(picked);
    if(pins.size)all=false;
    adjust();
  });
  const list=button('list','Edit selection',()=>directory(false));
  const clear=button('close','Clear selection',()=>{picked.clear();adjust();});
  const resume=button('resume','Preview Resume',()=>preview(false));
  const exit=button('exit','Preview Exit',()=>preview(true));
  exit.classList.add('pr-exit');
  actions.append(pin,list,clear,resume,exit);
  subject.onclick=()=>{
    const e=filtered[index];
    if(!e)return;
    dialog(time.textContent);
    box.append(element('p','',who(e.from)+(e.to?' → '+who(e.to):'')),element('p','',e.subject));
  };
  detail.append(scope,subject,notice);
  line.append(play,prev,track,next,time,now,actions);
  bar.append(detail,line);

  function mode(value){
    if(fixed===value)return;
    fixed=value;
    pins=fixed?new Set(picked):new Set();
    if(pins.size)all=false;
    adjust();
  }
  function toggleAll(){all=!all;stop();refresh(true);paint();}
  function toggle(id){
    if(picked.has(id))picked.delete(id);else picked.add(id);
    adjust();
  }
  function adjust(fromRead=false){
    if(!fromRead)stop();
    const old=filtered[index];
    const set=focus();
    filtered=set.size?events.filter(e=>set.has(e.from)||set.has(e.to)):events;
    index=old?filtered.indexOf(old):-1;
    if(index<0&&set.size&&filtered.length)index=0;
    refresh();
    paint();
  }
  function project(graph){
    const seen=new Set();
    for(const g of graph.nodes){
      const a=g._agent||g;
      seen.add(key(a));
      rows.set(key(a),a);
    }
    const include=new Set([...picked,...pins]);
    if(wide())for(const [id,a] of rows)if(a.running)include.add(id);
    for(const id of include){
      const a=rows.get(id);
      if(!a||seen.has(id))continue;
      const m=machines.get(a.machine_id);
      graph.nodes.push(record(a,{name:remote(a)?who(id):a.name,displayName:a.name,
        isRemote:remote(a),machineId:m?.id,machineName:m?.name,_machine:m,
        retired:a.category==='retired',state:a.running?'run':a.category}));
    }
    if(!all&&pins.size){
      const keep=new Set([...pins,...picked]);
      for(const e of filtered){keep.add(e.from);keep.add(e.to);}
      graph.nodes=graph.nodes.filter(g=>keep.has(nodeKey(g)));
    }
  }
  // Use the graph's own physics paints, including drag, without a second loop.
  const layer=document.createElementNS(svg.namespaceURI,'g');
  layer.setAttribute('pointer-events','none');
  const rings=new Map();
  const link=document.createElementNS(svg.namespaceURI,'path');
  link.setAttribute('fill','none');
  link.setAttribute('stroke','#ffb957');
  link.setAttribute('stroke-width','2.5');
  layer.append(link);
  let source,target;
  function position(){
    for(const [g,ring] of rings)ring.setAttribute('transform','translate('+g.x+' '+g.y+')');
    if(!source||!target||source===target){link.removeAttribute('d');return;}
    const dx=target.x-source.x,dy=target.y-source.y,d=Math.hypot(dx,dy)||1;
    const x=dx/d,y=dy/d,r=Math.min(sim.nsize+10,d*.4);
    const u=target.x-r*x,v=target.y-r*y;
    link.setAttribute('d',`M${source.x+r*x} ${source.y+r*y} L${u} ${v} m${-9*x+5*y} ${-9*y-5*x} L${u} ${v} l${-9*x-5*y} ${-9*y+5*x}`);
  }
  function paint(){
    const ev=filtered[index];
    rings.clear();
    layer.replaceChildren(link);
    source=target=null;
    for(const g of sim.gmap.values()){
      const id=nodeKey(g);
      if(ev?.from===id)source=g;
      if(ev?.to===id)target=g;
      if(!picked.has(id)&&!pins.has(id)&&g!==source&&g!==target)continue;
      const group=document.createElementNS(svg.namespaceURI,'g');
      function circle(offset,color,dashed=false){
        const c=document.createElementNS(svg.namespaceURI,'circle');
        c.setAttribute('r',sim.nsize+offset);
        c.setAttribute('fill','none');
        c.setAttribute('stroke',color);
        c.setAttribute('stroke-width',3);
        if(dashed)c.setAttribute('stroke-dasharray','4 3');
        group.append(c);
      }
      if(picked.has(id))circle(5,'#79e6ff');
      if(pins.has(id))circle(10,'#e4b1ff',true);
      if(g===source||g===target)circle(14,'#ffb957');
      rings.set(g,group);
      layer.append(group);
    }
    if(!layer.isConnected)svg.append(layer);
    position();
    a1.setAttribute('aria-pressed',String(!fixed));
    a2.setAttribute('aria-pressed',String(fixed));
    expand.setAttribute('aria-pressed',String(all));
    configure(expand,'people',fixed?'Choose roster':all?'Restore view':'Show all agents',sim.gmap.size);
    pin.hidden=!fixed;
    pin.disabled=!pins.size&&!picked.size;
    pin.setAttribute('aria-pressed',String(!!pins.size));
    configure(pin,'pin',pins.size?'Unpin history':'Pin selection',pins.size);
    configure(list,'list','Edit selection',picked.size);
    clear.hidden=resume.hidden=exit.hidden=!picked.size;
    configure(play,frame?'pause':'play',frame?'Pause':'Replay');
    play.disabled=busy;
    prev.disabled=next.disabled=track.disabled=!filtered.length;
    const first=filtered[0]?.ts||0,last=filtered.at(-1)?.ts||0;
    const max=fixed?filtered.length:Math.max(1,last-first+1);
    track.max=String(max);
    track.value=String(ev?(fixed?index:ev.ts-first):max);
    time.textContent=ev?fmt.format(ev.ts*1000):'Now';
    track.setAttribute('aria-valuetext',time.textContent);
    scope.textContent=(focus().size?names(focus()):'All')+' · '+(ev?index+1+'/':'')+filtered.length;
    scope.title=scope.textContent;
    subject.textContent=ev?[who(ev.from),ev.to?'→ '+who(ev.to):'',ev.subject].filter(Boolean).join('  '):busy?'Loading…':filtered.length?'':'No events';
    subject.disabled=!ev;
    subject.title=subject.textContent;
    subject.setAttribute('aria-label',subject.textContent||'Event details');
    notice.textContent=[localNote,peerNote,[...focus()].some(id=>!remote(rows.get(id))&&!loaded.has(id))&&!busy?'Replay to load':''].filter(Boolean).join(' · ');
    notice.title=notice.textContent;
  }
  track.oninput=()=>{
    const v=Number(track.value);
    if(v===Number(track.max))return seek(-1);
    if(fixed)return seek(v);
    const ts=filtered[0].ts+v;
    let lo=0,hi=filtered.length-1;
    while(lo<hi){
      const mid=(lo+hi)>>1;
      if(filtered[mid].ts<ts)lo=mid+1;else hi=mid;
    }
    seek(lo&&ts-filtered[lo-1].ts<filtered[lo].ts-ts?lo-1:lo);
  };
  function stop(){intent++;cancelAnimationFrame(frame);frame=0;}
  function seek(i){stop();index=i>=filtered.length?-1:i;paint();}
  async function start(){
    if(frame){stop();paint();return;}
    const launch=++intent;
    await read();
    if(signal.aborted||intent!==launch||document.hidden||!filtered.length)return;
    if(index<0||index===filtered.length-1)index=0;
    let last=performance.now();
    function advance(ts){
      if(ts-last>=850){
        last=ts;
        if(++index>=filtered.length)return seek(-1);
        paint();
      }
      frame=requestAnimationFrame(advance);
    }
    frame=requestAnimationFrame(advance);
    paint();
  }
  async function get(path){
    const r=await fetch('/telemetry/'+path,{signal,cache:'no-store'});
    if(!r.ok)throw Error(String(r.status));
    return r.json();
  }
  async function read(){
    busy=true;
    paint();
    const localRows=local();
    for(const a of localRows)rows.set(a.name,a);
    const targets=new Set([...localRows.map(a=>a.name),...[...focus()].filter(id=>!remote(rows.get(id)))]);
    const [history,snap]=await Promise.all([
      targets.size?get('agent-history?names='+encodeURIComponent([...targets].join(','))).catch(()=>null):null,
      get('peer-snapshot').catch(()=>null)
    ]);
    if(signal.aborted)return;
    busy=false;
    loaded=new Set(history?.names||[history?.name].filter(Boolean));
    localNote=!history?.ok?'Local history unavailable':history.total_raw>history.events.length?'Sampled':'';
    machines.clear();
    for(const m of snap?.machines||[])machines.set(m.id,m);
    for(const a of snap?.agents||[])rows.set(key(a),a);
    const peers=[...machines.values()].filter(m=>!m.isLocal);
    peerNote=!snap?'Peer history unavailable':peers.length?'Snapshot only · '+peers.map(m=>m.slug||m.name).join(', '):'';
    const out=[],seen=new Set();
    function add(id,ts,from,to,subject){
      if(!from||!Number.isFinite(ts))return;
      const k=JSON.stringify([id,from,to]);
      if(seen.has(k))return;
      seen.add(k);
      out.push({ts,from,to,subject,id:k});
    }
    for(const e of history?.events||[])add(e.id,e.ts,e.sender||e.agent,e.recipient,e.subject);
    for(const msg of snap?.messages||[]){
      const from=msg.sender_party;
      for(const to of msg.recipients||[]){
        if(!remote(from)&&!remote(to))continue;
        add(msg.id,msg.created_ts,endpoint(from),endpoint(to),msg.subject);
      }
    }
    const old=filtered[index]?.id;
    events=out.sort((a,b)=>a.ts-b.ts);
    adjust(true);
    if(old)index=filtered.findIndex(e=>e.id===old);
    paint();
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
    directory(false,true);
  }
  function directory(roster,pastOnly=false){
    const header=dialog(pastOnly?'Past agents':'Agents');
    if(roster)header.insertBefore(button('people',all?'Restore view':'Show all agents',()=>{toggleAll();box.close();}),header.lastChild);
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
  return {wide,project,paint,position,select:g=>{if(g)toggle(nodeKey(g));},
    dismiss(){if(!box.open)return false;box.close();return true;},
    dispose(){
      stop();life.abort();box.close();
      panel.classList.remove('pr-open');
      for(const el of [sheet,modes,bar,box])el.remove();
      layer.remove();
    }};
}
