/* Lineage: the full screen of the Mini Graph's Lineage view. One parent/child
   forest, even when a family crosses machines; the machine is told by colour
   only (node ring and a soft cloud behind the tree). Layout, parent matching
   and the ground drawing live here; orrery_view.js draws the agents. */
(function(root){
'use strict';

const SLOT=176,ROW=186,TREE_GAP=60,MARGIN=40;
const MIN_HEIGHT=700,PACK_WIDTH=1500;
const LONE_SLOT=140,LONE_ROW=112,LONE_SCALE=.82,LONE_COLUMNS=8;
const TOP=64;
// Space a node takes above and below its centre, ring and caption included.
const ABOVE=36,BELOW=80;
// The agents below the line need room for their heading above them.
const LONE_TOP=64,LONE_HEAD=48;

const lower=value=>String(value||'').toLowerCase();

/* agents: [{key,name,machine}]. machines: [{id,aliases:[...],labels:[...]}].
   Telemetry's parent state and resolved party take precedence over a recorded
   "Name" or "Name@machine" address. Returns child -> parent.
   A parent that is not on screen, and any link closing a cycle, is left out. */
function resolveParents(agents,machines,{stateOf=()=>'',partyOf=()=>null,addressOf=()=>''}={}){
  const find=(name,machine)=>agents.find(other=>
    other.machine===machine&&lower(other.name)===lower(name));
  const machineIds=new Map();
  for(const {id,aliases=[]} of machines||[]){
    for(const key of [id,...aliases])if(key)machineIds.set(key,id);
  }
  const parents=new Map();
  for(const agent of agents){
    if(stateOf(agent)==='top')continue;
    let found=null;
    const party=partyOf(agent);
    if(party?.name&&party.machine_id){
      const id=machineIds.get(party.machine_id)||party.machine_id;
      found=agents.find(other=>other.machine===id&&other.name===party.name);
    }else{
      const address=String(addressOf(agent)||'').trim();
      const at=address.indexOf('@');
      if(at<0){
        if(address)found=find(address,agent.machine);
      }else{
        const label=lower(address.slice(at+1));
        const machine=(machines||[]).find(m=>(m.labels||[]).some(v=>v&&lower(v)===label));
        if(machine)found=find(address.slice(0,at),machine.id);
      }
    }
    if(!found||found.key===agent.key)continue;
    let cursor=found.key;
    while(cursor&&cursor!==agent.key)cursor=parents.get(cursor);
    if(!cursor)parents.set(agent.key,found.key);
  }
  return parents;
}

/* Parents above their children. Families that do not fit side by side wrap
   onto the next shelf; agents with neither parent nor child sit small below. */
function layout(keys,parents,{compact=false,slot=SLOT}={}){
  const lonerTop=compact?56:LONE_TOP;
  const children=new Map(keys.map(key=>[key,[]]));
  keys.forEach(key=>{
    const parent=parents.get(key);
    if(parent&&children.has(parent))children.get(parent).push(key);
  });
  const height=key=>children.get(key).reduce((n,c)=>Math.max(n,height(c)+1),0);
  const leaves=key=>children.get(key).reduce((n,c)=>n+leaves(c),0)||1;
  children.forEach(list=>list.sort((a,b)=>height(b)-height(a)));
  const isRoot=key=>!children.has(parents.get(key));
  const roots=keys.filter(key=>isRoot(key)&&children.get(key).length);
  const loners=keys.filter(key=>isRoot(key)&&!children.get(key).length);

  const shelves=[];
  for(const rootKey of roots){
    const count=leaves(rootKey);
    let shelf=shelves[shelves.length-1];
    // Keep the family shelves and their vertical levels when tightening the seats.
    if(!shelf||shelf.leaves*SLOT+shelf.roots.length*TREE_GAP+count*SLOT>PACK_WIDTH){
      shelf={roots:[],width:-TREE_GAP,depth:0,leaves:0};
      shelves.push(shelf);
    }
    shelf.roots.push(rootKey);
    shelf.leaves+=count;
    shelf.width+=TREE_GAP+count*slot;
    shelf.depth=Math.max(shelf.depth,height(rootKey));
  }
  const lonerWidth=Math.min(loners.length,LONE_COLUMNS)*LONE_SLOT;
  const width=Math.max(slot,lonerWidth,...shelves.map(shelf=>shelf.width))+MARGIN*2;
  const positions=new Map();
  let top=compact?48:TOP;
  for(const shelf of shelves){
    let cursor=(width-shelf.width)/2;
    const place=(key,depth)=>{
      const kids=children.get(key);
      let x;
      if(kids.length){
        kids.forEach(kid=>place(kid,depth+1));
        x=(positions.get(kids[0]).x+positions.get(kids[kids.length-1]).x)/2;
      }else{x=cursor+slot/2;cursor+=slot;}
      positions.set(key,{x,y:top+depth*ROW,scale:1,loner:false});
    };
    shelf.roots.forEach(key=>{place(key,0);cursor+=TREE_GAP;});
    top+=(shelf.depth+1)*ROW;
  }
  const treeBottom=shelves.length?top-ROW+BELOW:0;
  const perLine=Math.max(1,Math.floor((width-MARGIN*2)/LONE_SLOT));
  const lines=Math.ceil(loners.length/perLine);
  const loneHeight=lines
    ?(lines-1)*LONE_ROW+(compact?lonerTop+88:LONE_ROW+LONE_HEAD)
    :0;
  const total=Math.max(compact?0:MIN_HEIGHT,treeBottom+loneHeight+(compact&&lines?8:16));
  const dividerY=lines?total-loneHeight-8:null;
  loners.forEach((key,index)=>positions.set(key,{
    x:MARGIN+LONE_SLOT/2+(index%perLine)*LONE_SLOT,
    y:dividerY+lonerTop+Math.floor(index/perLine)*LONE_ROW,
    scale:LONE_SCALE,loner:true,
  }));
  return {width,height:total,positions,roots,loners,dividerY};
}

const APPEARANCE_DEFAULTS=Object.freeze({shape:'curved',widthMode:'standard',width:1.5,backgroundOpacity:100});
function normalizeAppearance(saved){
  const range=(key,min,max,step)=>{
    const value=saved?.[key];
    const clamped=Number.isFinite(value)?Math.max(min,Math.min(max,value)):APPEARANCE_DEFAULTS[key];
    return Number((min+Math.round((clamped-min)/step)*step).toFixed(2));
  };
  return {
    shape:['orthogonal','rounded','curved'].includes(saved?.shape)?saved.shape:APPEARANCE_DEFAULTS.shape,
    // Preserve explicit fixed widths saved by the first version of this setting.
    widthMode:['standard','fixed'].includes(saved?.widthMode)?saved.widthMode:
      Number.isFinite(saved?.width)?'fixed':APPEARANCE_DEFAULTS.widthMode,
    width:range('width',.5,4,.1),
    backgroundOpacity:range('backgroundOpacity',0,100,1),
  };
}

// From under the parent's caption to the top of the child's ring.
// Every child retains its own complete path so Mail can follow it in either direction.
function linkPath(from,to,shape=APPEARANCE_DEFAULTS.shape){
  const x1=from.x,x2=to.x,y1=from.y+BELOW,y2=to.y-ABOVE,middle=(y1+y2)/2;
  if(shape==='curved')return `M${x1},${y1} C${x1},${middle} ${x2},${middle} ${x2},${y2}`;
  if(x1===x2)return `M${x1},${y1} L${x2},${y2}`;
  if(shape==='rounded'){
    const radius=Math.min(12,Math.abs(x2-x1)/2,Math.abs(y2-y1)/2);
    const dx=Math.sign(x2-x1)*radius,dy=Math.sign(y2-y1)*radius;
    return `M${x1},${y1} L${x1},${middle-dy} Q${x1},${middle} ${x1+dx},${middle} L${x2-dx},${middle} Q${x2},${middle} ${x2},${middle+dy} L${x2},${y2}`;
  }
  return `M${x1},${y1} L${x1},${middle} L${x2},${middle} L${x2},${y2}`;
}

/* A Mail line bows aside, so it never reads as a parent link and does not run
   through the agents that sit between its two ends. */
function mailPath(from,to){
  const dx=to.x-from.x,dy=to.y-from.y,length=Math.hypot(dx,dy)||1;
  const side=dx<0||(dx===0&&dy<0)?-1:1;
  const bend=Math.min(90,36+length*.08)*side;
  const cx=(from.x+to.x)/2-dy/length*bend,cy=(from.y+to.y)/2+dx/length*bend;
  const clip=end=>{
    const ex=cx-end.x,ey=cy-end.y,reach=Math.hypot(ex,ey)||1;
    return `${end.x+ex/reach*34},${end.y+ey/reach*34}`;
  };
  return `M${clip(from)} Q${cx},${cy} ${clip(to)}`;
}

/* The cloud: discs on a machine's agents and along the links that stay on it,
   blurred together. It breaks where a family moves to another machine. */
const NEBULA_MARGIN=100;
function drawNebula(svgEl,{defs,layer,width,height,positions,parents,machineOf,colors,idPrefix='lineage'}){
  const members=new Map();
  const add=(machine,x,y,share)=>{
    if(!members.has(machine))members.set(machine,[]);
    members.get(machine).push({x,y,share});
  };
  positions.forEach((spot,key)=>{
    if(!spot.loner)add(machineOf(key),spot.x,spot.y+14,1);
  });
  parents.forEach((parent,child)=>{
    const from=positions.get(parent),to=positions.get(child);
    const machine=machineOf(child);
    if(!from||!to||machineOf(parent)!==machine)return;
    for(let step=1;step<5;step++){
      const t=step/5,ease=t*t*(3-2*t);
      add(machine,from.x+(to.x-from.x)*ease,from.y+14+(to.y-from.y)*t,.68);
    }
  });
  for(const [name,deviation,radius,opacity] of [['wide',34,92,.2],['core',16,52,.2]]){
    const id=`${idPrefix}-nebula-${name}`;
    const filter=svgEl('filter',{id,filterUnits:'userSpaceOnUse',
      x:-NEBULA_MARGIN,y:-NEBULA_MARGIN,width:width+2*NEBULA_MARGIN,height:height+2*NEBULA_MARGIN});
    filter.appendChild(svgEl('feGaussianBlur',{stdDeviation:deviation}));
    defs.appendChild(filter);
    members.forEach((discs,machine)=>{
      const cloud=svgEl('g',{class:'lineage-cloud',filter:`url(#${id})`,opacity,
        'data-machine-id':machine,'aria-hidden':'true'});
      discs.forEach(disc=>cloud.appendChild(svgEl('circle',{
        cx:disc.x,cy:disc.y,r:radius*disc.share,fill:colors.get(machine),
      })));
      layer.appendChild(cloud);
    });
  }
}

function createNebulaLayer(svgEl,viewport){
  const element=svgEl('g',{class:'lineage-background','aria-hidden':'true','pointer-events':'none'});
  const vector=svgEl('g');
  element.appendChild(vector);
  let geometry='',source='',width=0,height=0,rasterSize='',revision=0,picture=null;

  function rasterize(){
    if(!source||!viewport.clientWidth||!viewport.clientHeight)return;
    const paddedWidth=width+2*NEBULA_MARGIN,paddedHeight=height+2*NEBULA_MARGIN;
    const scale=Math.min(
      Math.min(viewport.clientWidth/width,viewport.clientHeight/height)*(root.devicePixelRatio||1),
      4096/Math.max(paddedWidth,paddedHeight),
    );
    const w=Math.max(1,Math.round(paddedWidth*scale)),h=Math.max(1,Math.round(paddedHeight*scale));
    const size=`${w}x${h}`;
    if(size===rasterSize)return;
    rasterSize=size;
    const token=++revision,svg=new root.Image();
    svg.onload=()=>{
      if(token!==revision)return;
      const canvas=root.document.createElement('canvas');
      canvas.width=w;canvas.height=h;
      const context=canvas.getContext('2d');
      if(!context)return;
      context.drawImage(svg,0,0,w,h);
      const next=svgEl('image',{class:'lineage-nebula-image',x:-NEBULA_MARGIN,y:-NEBULA_MARGIN,
        width:paddedWidth,height:paddedHeight,preserveAspectRatio:'none'});
      next.addEventListener('load',()=>{
        if(token!==revision){next.remove();return;}
        picture?.remove();
        picture=next;
        vector.setAttribute('display','none');
        next.removeAttribute('display');
      },{once:true});
      next.addEventListener('error',()=>next.remove(),{once:true});
      next.setAttribute('display','none');
      next.setAttribute('href',canvas.toDataURL());
      element.appendChild(next);
    };
    // SVG images paint their filters once into a bitmap outside the animated scene.
    svg.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(
      source.replace('<svg ',`<svg width="${w}" height="${h}" `));
  }

  function update(scene){
    const key=JSON.stringify([scene.width,scene.height,[...scene.positions].map(([id,spot])=>
      [id,spot.x,spot.y,spot.loner,scene.machineOf(id)]),[...scene.parents],[...scene.colors]]);
    if(geometry===key)return;
    geometry=key;
    ({width,height}=scene);
    rasterSize='';revision++;
    picture?.remove();picture=null;
    vector.removeAttribute('display');
    const defs=svgEl('defs'),clouds=svgEl('g');
    drawNebula(svgEl,{...scene,defs,layer:clouds});
    vector.replaceChildren(defs,clouds);
    // The viewport can show blur outside the layout when the viewBox is letterboxed.
    const paddedWidth=width+2*NEBULA_MARGIN,paddedHeight=height+2*NEBULA_MARGIN;
    const svg=svgEl('svg',{viewBox:`${-NEBULA_MARGIN} ${-NEBULA_MARGIN} ${paddedWidth} ${paddedHeight}`,
      preserveAspectRatio:'none'});
    svg.append(defs.cloneNode(true),clouds.cloneNode(true));
    source=new root.XMLSerializer().serializeToString(svg);
    rasterize();
  }
  new root.ResizeObserver(rasterize).observe(viewport);
  root.addEventListener('resize',rasterize);
  return {element,update};
}

function drawLinks(svgEl,{layer,positions,parents,nameOf,machineOf,shape}){
  parents.forEach((parent,child)=>{
    const from=positions.get(parent),to=positions.get(child);
    if(!from||!to)return;
    layer.appendChild(svgEl('path',{
      class:'lineage-edge',d:linkPath(from,to,shape),fill:'none',
      stroke:'var(--ink)','stroke-opacity':.86,'stroke-width':3.4,'stroke-linecap':'round',
      'data-parent':nameOf(parent),'data-child':nameOf(child),'data-child-key':child,
      'data-cross-machine':machineOf(parent)===machineOf(child)?'0':'1',
    }));
  });
}

const api={resolveParents,layout,linkPath,normalizeAppearance,APPEARANCE_DEFAULTS,mailPath,drawNebula,createNebulaLayer,drawLinks,LONE_SCALE};
if(typeof module!=='undefined'&&module.exports)module.exports=api;
else root.OrreryLineage=api;
})(typeof window!=='undefined'?window:globalThis);
