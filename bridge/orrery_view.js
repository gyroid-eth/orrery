/* ── orrery view: real spawn + communication graph (rail + planetarium) ──
   Owns <svg id="orrery"> and its full-stage planetarium.
   Inputs (read-only):
     window.OC — { jumpToAgent, lineageHue, lineageParent, agents(),
                   mailBacklog() }
     document events:
       'oc:agents'  detail:{agents}    — every roster poll tick (~3s)
       'oc:mail'    detail:{messages}  — NEW mail since last tick (deduped)
   Colour stays reserved for spawn lineage; state/events use motion. */
(function(){
'use strict';
const OC=window.OC;
const miniSvg=document.getElementById('orrery');
if(!miniSvg||!OC)return;
const paneWindow=document.documentElement.classList.contains('pane-window');
const paneMailRail=paneWindow?document.getElementById('mailRail'):null;
const miniViewport=document.getElementById('miniGraphViewport');
const miniScroll=miniSvg.parentElement;
const miniGraphDivider=document.getElementById('mailGraphDivider');
let miniExpanded=false,miniObserver=null;
let miniAppearanceAnchor=null,miniAppearanceHadFocus=false,miniAppearanceEscape=false;

const SVG_NS='http://www.w3.org/2000/svg';
const MINI={
  width:280,height:200,large:false,
  xPadding:34,topPadding:30,bottomPadding:38,
  treePitchX:66,treePitchY:64,singlePitchX:66,singlePitchY:64,
  singleColumns:5,sectionGap:64,treeGapUnits:.55,promoteComms:true,
  captionWidth:62,captionTop:15,captionHeight:20,nodeAbove:20,
};
const MINI_HEIGHT_KEY='oc-mini-graph-height';
const MINI_APPEARANCE_KEY='oc-mini-appearance-v1';
const MINI_APPEARANCE_RANGES={
  haloWidth:{label:'Maximum halo width',min:2,max:12,step:.5,value:7,unit:'px'},
  haloOpacity:{label:'Halo opacity',min:0,max:35,step:1,value:26,unit:'%'},
  coreWidth:{label:'Core width',min:.5,max:2,step:.1,value:.5,unit:'px'},
  opacityFloor:{label:'Minimum line opacity',min:20,max:80,step:1,value:56,unit:'%'},
  nodeSize:{label:'Node size',min:70,max:160,step:5,value:95,unit:'%'},
  nameSize:{label:'Name text size',min:7,max:14,step:.5,value:11,unit:'px'},
  roleSize:{label:'Role text size',min:70,max:160,step:5,value:90,unit:'%'},
  ringGap:{label:'Ring spacing',min:0,max:26,step:1,value:0,unit:'px'},
  workingRingSpeed:{label:'Working ring speed',min:0,max:200,step:1,value:48,unit:'%'},
  workingRingOpacity:{label:'Working ring opacity',min:0,max:100,step:1,value:90,unit:'%'},
  workingRingWidth:{label:'Working ring stroke width',min:.5,max:4,step:.1,value:1.6,unit:'px'},
};
const MINI_APPEARANCE_MODES={
  haloWidth:'network',
  haloOpacity:'network',
  coreWidth:'network',
  opacityFloor:'network',
  nodeSize:'network',
  nameSize:'network',
  roleSize:'orrery,network,telemetry',
  ringGap:'network',
  workingRingSpeed:'orrery,network,telemetry',
  workingRingOpacity:'orrery,network',
  workingRingWidth:'orrery,network',
  showRoles:'orrery,network,telemetry',
};
let miniAppearance=readMiniAppearance();
let miniAppearancePanel=null;
// Aim for about 12 px names, with a fit floor of 9.9 px names and 7.4 px
// roles at the default text sizes.
const MINI_PREFERRED_SCALE=1.3;
const MINI_MIN_FIT_SCALE=1.1;
const MINI_MAX_CAPTION_WIDTH=112;
const MINI_PORTRAIT_CLEARANCE=17;
const miniCaptionMeasure=document.createElement('canvas').getContext('2d');
const MINI_MIN_HEIGHT=120;
const MINI_MAX_HEIGHT=520;
const MAIL_BELOW_GRAPH=160; // Leave room for the handle and at least several Mail rows.
const PLANET={
  width:1000,height:620,large:true,
  captionWidth:104,captionTop:37,captionHeight:34,nodeAbove:37,
};
const MAIL_EDGE_LIFETIME=90000;
const MAIL_HISTORY_REFRESH=30000;
const COMM_PROMOTION_HYSTERESIS=4000;
const MAX_QUEUED_COMETS=40;
const MOTION_STIFFNESS=150;
const MOTION_DAMPING=22;
const MOTION_SETTLE_DISTANCE=.1;
const MOTION_SETTLE_SPEED=.12;
const MOTION_SETTLE_FRAMES=4;
const reducedMotion=window.matchMedia&&
  window.matchMedia('(prefers-reduced-motion: reduce)');
let liveAgents=OC.agents()||[];
let miniPositions=new Map();
let planetarium=null;
let planetSvg=null;
let planetLastFocus=null;
let activeComets=0;
const queuedComets=[];
const mailEffects=window.OrreryMailGraphEffects;
const dirtyArrivalSurfaces=new Set();
let arrivalFrame=null;
const latestEdgeSubjects=new Map(),edgeSubjectFetches=new Map();
let activeMailRoute=null;
const commPairs=new Map();
let historyPairs=new Map(),historyRequest=null,historyTimer=null;
let keepMailLinks=OC.miniView?.().mailLinks!=='recent';
let commRefreshTimer=null;
let motionFrameId=null;
let motionLastTime=null;
function normalizeMiniMode(raw){
  return raw==='orrery'||raw==='telemetry'?raw:'network';
}
let miniMode=normalizeMiniMode(OC.miniView?.().mode);
let miniNetworkDepth=Number(OC.miniView&&OC.miniView().depth)||2;
let miniFocusName=OC.activeAgent&&OC.activeAgent()||'';
let miniWidth=MINI.width,miniHeight=MINI.height;
let miniOverflow=false;
const MINI_MAX_ZOOM=2.5;
const FOCUS_OVERVIEW_LABEL='Agent families and Mail links';
let miniZoom=1,miniDefaultZoom=1,miniMaxZoom=MINI_MAX_ZOOM,miniZoomControls;
let miniViewAdjusted=false;
let miniHoveredAgent='',miniFocusedAgent='';
let miniEdgeSubjectTip=null,miniEdgePointer=null,describedMiniEdge=null;
let miniEdgeSubjectKey='',miniEdgeSubjectTimer=0;
let peerSelectedPartyKey='',peerLastLayout=null,peerLastNarrow=null;
const peerEdgeSubjects=new Map();
let peerSeenDeliveredIds=null;
let peerConnectedMachines=null;
let peerMachinesWithHistory=null;
let peerSeenIdsByMachine=null;
let peerMaxTsByMachine=null;
let peerPageStartedAt=Math.floor(Date.now()/1000)*1000;

function svgEl(tag,attrs={}){
  const el=document.createElementNS(SVG_NS,tag);
  Object.entries(attrs).forEach(([key,value])=>el.setAttribute(key,value));
  return el;
}
// Telemetry's act_disp is the state to show; older versions send only act_state.
function shownState(agent){return agent.act_disp??agent.act_state;}
function stateOf(agent){
  return String(shownState(agent)||(agent.running?'activity unknown':'idle')).replaceAll('_',' ');
}
function roleOf(agent){
  return String((agent&&agent.annot&&agent.annot.role)||(agent&&agent.role)||'').trim();
}
function modelOf(agent){
  return String(agent&&(agent.model_raw||agent.model||agent.cmd)||'agent').trim();
}
function stateGlyph(agent){
  const state=String(agent&&agent.act_state||'').toLowerCase();
  if(state==='question'||state==='ask_user_question')return '?';
  if(state==='ask'||agent&&agent.annot&&agent.annot.attention)return '!';
  return '';
}
function drawStateGlyph(target,{glyph,glyphStartedAt,x,y},large){
  if(!glyph)return;
  const radius=large?36:14,offset=large?31:13;
  const group=svgEl('g',{class:'orrery-state-glyph '+(glyph==='?'?'question':'attention')});
  group.appendChild(svgEl('circle',{class:'orrery-state-orbit',cx:x,cy:y,r:radius,pathLength:'100'}));
  // Give WebKit a local origin for scaling SVG text, separate from its position by the node.
  const anchor=svgEl('g',{transform:`translate(${x+offset} ${y-offset+1})`});
  const text=svgEl('text',{x:0,y:0,'text-anchor':'middle'});
  text.style.animationDelay=`${glyphStartedAt-performance.now()}ms`;
  text.textContent=glyph;
  anchor.appendChild(text);group.appendChild(anchor);target.appendChild(group);
}
function initials(name){
  name=String(name).trim();
  const words=name.replace(/([A-Z])([A-Z][a-z])/g,'$1 $2')
    .replace(/([a-z0-9])([A-Z])/g,'$1 $2').match(/[A-Za-z0-9]+/g)||[];
  return words.length>=2?(words[0][0]+words[1][0]).toUpperCase()
    :Array.from(name).slice(0,2).join('').toUpperCase()||'??';
}
function initialLetter(name){
  return String(name).trim().slice(0,1).toUpperCase()||'?';
}
function activateAgent(agent){
  document.dispatchEvent(new CustomEvent(
    'oc:filter-agent',{detail:{agent:agent.name}}));
  // The jump switches the stage BEHIND the overlay — close it so the
  // pane is actually revealed (2026-07-30 product decision).
  if(planetarium&&planetarium.classList.contains('on'))closePlanetarium();
  if(miniExpanded)setMiniExpanded(false,{focus:false});
  OC.jumpToAgent(agent.name);
}
function makeInteractive(group,agent,status=stateOf(agent)){
  group.setAttribute('role','button');
  group.setAttribute('tabindex','0');
  const role=roleOf(agent),model=modelOf(agent);
  group.setAttribute('aria-label',`Jump to ${agent.name}, ${model}${role?`, ${role}`:''}, ${status}`);
  group.addEventListener('click',()=>activateAgent(agent));
  group.addEventListener('keydown',event=>{
    if(event.key==='Enter'||event.key===' '){
      event.preventDefault();
      activateAgent(agent);
    }
  });
}

function parentNameOf(agent){
  if(!agent||!agent.name)return '';
  const fromMap=OC.lineageParent&&OC.lineageParent.get(agent.name);
  if(fromMap)return fromMap;
  return typeof agent.parent_agent==='string'?agent.parent_agent:'';
}
/* Build a live-only forest. Invalid/cyclic parent links are ignored so a stale
   graph cannot hide agents. Connected trees lead; true singletons form the
   compact grid that follows them. */
function buildForest(live){
  const byName=new Map();
  (live||[]).forEach(agent=>{
    if(agent&&agent.name&&!byName.has(agent.name))byName.set(agent.name,agent);
  });
  const names=[...byName.keys()].sort((a,b)=>a.localeCompare(b));
  const parentOf=new Map();
  // Accepted parent links are acyclic. Each child is processed only once,
  // so it is still its own component root when its outgoing edge is tested.
  // Compress longer ancestor paths separately, keeping parentOf unchanged.
  const ancestorHints=new Map();
  function root(name){
    let next=parentOf.get(name);
    while(next!==undefined){
      next=ancestorHints.get(name)??next;
      const grand=parentOf.get(next);
      if(grand===undefined)return next;
      const jump=ancestorHints.get(next)??grand;
      ancestorHints.set(name,jump);name=jump;
      next=parentOf.get(name);
    }
    return name;
  }
  names.forEach(child=>{
    const agent=byName.get(child);
    const parent=(typeof OC!=='undefined'&&OC&&OC.lineageParent&&OC.lineageParent.get(child))
      ||(agent&&typeof agent.parent_agent==='string'?agent.parent_agent:'');
    if(!parent||parent===child||!byName.has(parent))return;
    if(root(parent)===child)return;
    parentOf.set(child,parent);
  });
  const children=new Map(names.map(name=>[name,[]]));
  parentOf.forEach((parent,child)=>children.get(parent).push(child));
  children.forEach(items=>items.sort((a,b)=>a.localeCompare(b)));
  const roots=names.filter(name=>!parentOf.has(name));
  return {
    byName,parentOf,children,
    trees:roots.filter(name=>children.get(name).length),
    singletons:roots.filter(name=>!children.get(name).length),
  };
}

function activePromotionPartners(forest,now=Date.now()){
  if(!forest||!forest.singletons.length)return new Map();
  const constellation=new Set();
  forest.byName.forEach((agent,name)=>{
    if(forest.parentOf.has(name)||(forest.children.get(name)||[]).length){
      constellation.add(name);
    }
  });
  if(!constellation.size)return new Map();
  const singletons=new Set(forest.singletons);
  const strongest=new Map();
  commPairs.forEach(pair=>{
    if(now-pair.ts>=MAIL_EDGE_LIFETIME+COMM_PROMOTION_HYSTERESIS)return;
    let singleton=null,partner=null;
    if(singletons.has(pair.a)&&constellation.has(pair.b)){
      singleton=pair.a;partner=pair.b;
    }else if(singletons.has(pair.b)&&constellation.has(pair.a)){
      singleton=pair.b;partner=pair.a;
    }
    if(!singleton)return;
    const previous=strongest.get(singleton);
    if(!previous||pair.ts>previous.ts||
       (pair.ts===previous.ts&&partner.localeCompare(previous.partner)<0)){
      strongest.set(singleton,{partner,ts:pair.ts});
    }
  });
  return new Map([...strongest].map(([name,value])=>[name,value.partner]));
}

function captionClearance(dimensions){
  return [dimensions.captionWidth+4,dimensions.nodeAbove+dimensions.captionTop+dimensions.captionHeight+2];
}
function promotedPosition(name,partnerPosition,occupied,dimensions){
  const [horizontal,vertical]=captionClearance(dimensions);
  const angles=[0,Math.PI,-Math.PI/2,Math.PI/2,-Math.PI/4,Math.PI/4,
    -3*Math.PI/4,3*Math.PI/4];
  const seed=[...String(name)].reduce((sum,char)=>sum+char.codePointAt(0),0);
  const ordered=angles.map((_,index)=>angles[(index+seed)%angles.length]);
  let best=null;
  for(const angle of ordered){
    const x=partnerPosition.x+Math.cos(angle)*vertical;
    const y=partnerPosition.y+Math.sin(angle)*vertical;
    if(x<dimensions.xPadding||x>dimensions.width-dimensions.xPadding||
       y<dimensions.topPadding||y>dimensions.height-dimensions.bottomPadding)continue;
    let nearest=Infinity;
    for(const [other,position] of occupied){
      if(other===name)continue;
      const clearance=Math.max(Math.abs(x-position.x)/horizontal,Math.abs(y-position.y)/vertical);
      nearest=Math.min(nearest,clearance);
    }
    if(nearest>=1&&(!best||nearest>best.score))best={x,y,score:nearest};
  }
  return best;
}

/* Keep each portrait and its caption in a separate cell. The SVG viewport
   fits the resulting coordinate space on both surfaces. */
function layoutAgents(live,dimensions){
  const forest=buildForest(live);
  const promotionPartners=dimensions.promoteComms
    ?activePromotionPartners(forest):new Map();
  const promotions=new Map();
  const spanCache=new Map();
  function treeSpan(name){
    if(spanCache.has(name))return spanCache.get(name);
    const children=forest.children.get(name);
    const span=children.length
      ?children.reduce((sum,child)=>sum+treeSpan(child),0):1;
    spanCache.set(name,span);
    return span;
  }

  const rawTreePositions=new Map();
  let maxDepth=0;
  function placeTree(name,depth,start){
    maxDepth=Math.max(maxDepth,depth);
    const children=forest.children.get(name);
    let unitX=start+.5;
    if(children.length){
      let cursor=start;
      const childXs=[];
      children.forEach(child=>{
        placeTree(child,depth+1,cursor);
        childXs.push(rawTreePositions.get(child).unitX);
        cursor+=treeSpan(child);
      });
      unitX=(childXs[0]+childXs[childXs.length-1])/2;
    }
    rawTreePositions.set(name,{unitX,depth});
  }
  let treeCursor=0;
  forest.trees.forEach(root=>{
    placeTree(root,0,treeCursor);
    treeCursor+=treeSpan(root)+dimensions.treeGapUnits;
  });

  const rawXs=[...rawTreePositions.values()].map(item=>item.unitX);
  const rawMin=rawXs.length?Math.min(...rawXs):0;
  const rawMax=rawXs.length?Math.max(...rawXs):0;
  const rawTreeWidth=rawMax-rawMin;
  // Reserve every singleton's cell before selecting promotion destinations.
  const singletonCount=forest.singletons.length;
  const singletonColumns=singletonCount
    ?Math.min(singletonCount,dimensions.singleColumns):0;
  const singletonRows=singletonCount
    ?Math.ceil(singletonCount/singletonColumns):0;
  const desiredTreeWidth=rawTreeWidth*dimensions.treePitchX;
  const desiredSingletonWidth=Math.max(
    0,(singletonColumns-1)*dimensions.singlePitchX);
  const desiredContentWidth=Math.max(desiredTreeWidth,desiredSingletonWidth);
  const width=Math.max(dimensions.width,desiredContentWidth+dimensions.xPadding*2);
  const treeLeft=(width-desiredTreeWidth)/2;
  const singletonWidth=(singletonColumns-1)*dimensions.singlePitchX;
  const singletonLeft=(width-singletonWidth)/2;

  const idealTreeHeight=rawTreePositions.size
    ?maxDepth*dimensions.treePitchY:0;
  const idealSingletonHeight=singletonRows
    ?(singletonRows-1)*dimensions.singlePitchY:0;
  const idealGap=rawTreePositions.size&&singletonCount
    ?dimensions.sectionGap:0;
  const idealContentHeight=idealTreeHeight+idealGap+idealSingletonHeight;
  const minimumHeight=idealContentHeight+dimensions.topPadding+dimensions.bottomPadding;
  const height=Math.max(dimensions.height,minimumHeight);
  const top=dimensions.topPadding+(height-minimumHeight)/2;
  const singletonTop=top+idealTreeHeight+idealGap;

  const positions=new Map();
  rawTreePositions.forEach((raw,name)=>{
    const agent=forest.byName.get(name);
    positions.set(name,{
      x:treeLeft+(raw.unitX-rawMin)*dimensions.treePitchX,
      y:top+raw.depth*dimensions.treePitchY,
      agent,
      hue:OC.lineageHue.get(name)||'#7a8794',
      working:shownState(agent)==='work',
    });
  });
  forest.singletons.forEach((name,index)=>{
    const agent=forest.byName.get(name);
    const column=index%singletonColumns;
    const row=Math.floor(index/singletonColumns);
    positions.set(name,{
      x:singletonLeft+column*dimensions.singlePitchX,
      y:singletonTop+row*dimensions.singlePitchY,
      agent,
      hue:OC.lineageHue.get(name)||'#7a8794',
      working:shownState(agent)==='work',
    });
  });
  [...promotionPartners].sort(([a],[b])=>a.localeCompare(b))
    .forEach(([name,partner])=>{
      const partnerPosition=positions.get(partner);
      if(!partnerPosition)return;
      const target=promotedPosition(name,partnerPosition,positions,{
        ...dimensions,width,height,
      });
      if(!target)return;
      Object.assign(positions.get(name),{x:target.x,y:target.y,promoted:true,promotionPartner:partner});
      promotions.set(name,partner);
    });
  return {
    width,height,positions,parentOf:forest.parentOf,
    trees:forest.trees,singletons:forest.singletons.filter(name=>!promotions.has(name)),promotions,
  };
}

/* The compact telemetry view is a bounded, undirected subgraph. A hop is
   one lineage or visible Mail edge; once selected, every internal edge is
   retained by the normal spawn/mail layers below. */
function telemetryNetworkSubset(live,focus,depth,now=Date.now()){
  const byName=new Map((live||[]).filter(agent=>agent&&agent.name)
    .map(agent=>[agent.name,agent]));
  if(!focus||!byName.has(focus))return null;
  const adjacent=new Map([...byName.keys()].map(name=>[name,new Set()]));
  OC.lineageParent.forEach((parent,child)=>{
    if(!adjacent.has(parent)||!adjacent.has(child))return;
    adjacent.get(parent).add(child);adjacent.get(child).add(parent);
  });
  byName.forEach((agent,child)=>{
    const parent=parentNameOf(agent);
    if(!parent||parent===child||!adjacent.has(parent)||!adjacent.has(child))return;
    adjacent.get(parent).add(child);adjacent.get(child).add(parent);
  });
  const connect=pair=>{
    if(!adjacent.has(pair.a)||!adjacent.has(pair.b))return;
    adjacent.get(pair.a).add(pair.b);adjacent.get(pair.b).add(pair.a);
  };
  if(keepMailLinks)historyPairs.forEach(connect);
  commPairs.forEach(pair=>{
    if(now-pair.ts<MAIL_EDGE_LIFETIME)connect(pair);
  });
  const distances=new Map([[focus,0]]);
  let frontier=[focus];
  for(let hop=0;hop<Math.max(1,Math.min(3,Number(depth)||2));hop++){
    const next=[];
    frontier.forEach(name=>(adjacent.get(name)||[]).forEach(other=>{
      if(distances.has(other))return;
      distances.set(other,hop+1);next.push(other);
    }));
    frontier=next;
    if(!frontier.length)break;
  }
  return {byName,distances};
}
function ringNetworkOffsets(names,focus,dimensions){
  const rx=dimensions.width/2-dimensions.xPadding;
  const ry=dimensions.height/2-Math.max(dimensions.topPadding,dimensions.bottomPadding);
  if(rx<=0||ry<=0)return null;
  const {captionWidth,captionWidths,captionTop,captionHeight,nodeScale}=dimensions;
  const portrait=MINI_PORTRAIT_CLEARANCE*nodeScale;
  const gap=miniAppearance.ringGap;
  const horizontal=captionWidth+gap,vertical=portrait+captionTop+captionHeight+gap/2;
  const overlaps=(a,b)=>{
    const x=Math.abs(a.x-b.x),y=Math.abs(a.y-b.y);
    const [upper,lower]=a.y<=b.y?[a,b]:[b,a];
    // A caption can sit beside another portrait even when their full node
    // bounds intersect. Check the two regions separately to avoid wasted seats.
    return (x<(a.caption+b.caption)/2+gap&&y<captionHeight+gap/2)||
      (x<2*portrait+gap&&y<2*portrait+gap/2)||
      (x<upper.caption/2+portrait+gap&&y<vertical)||
      (x<lower.caption/2+portrait+gap&&y<portrait-captionTop+gap/2);
  };
  const fits=(positions,placed)=>positions.every((point,index)=>
    !placed.some(other=>overlaps(point,other))&&
    !positions.slice(0,index).some(other=>overlaps(point,other)));
  const arrangements=[[1],[.6,1],[.53,1],[.7,1],[.42,.71,1],[.48,.74,1],[.32,.58,.79,1]];
  const rotations=[0,.5,.25,.75];
  // Retry the whole arrangement so the inner ring can leave room for the
  // outer ring's captions, even when its first rotation already fits.
  for(const rotation of rotations){
    for(const rings of arrangements){
      const placed=[{x:0,y:0,caption:captionWidths.get(focus)??captionWidth}];
      for(const ratio of rings){
        const capacity=Math.min(names.length+1-placed.length,
          Math.ceil(Math.PI*2*ratio*Math.max(rx,ry)/Math.min(horizontal,vertical)));
        let seated=[];
        for(let count=capacity;count>0&&!seated.length;count--){
          for(const phase of rotations){
            const positions=Array.from({length:count},(_,i)=>{
              const angle=(i+phase+rotation)*2*Math.PI/count-Math.PI/2;
              const caption=captionWidths.get(names[placed.length-1+i])??captionWidth;
              return {x:rx*ratio*Math.cos(angle),y:ry*ratio*Math.sin(angle),caption};
            });
            if(fits(positions,placed)){seated=positions;break;}
          }
        }
        placed.push(...seated);
        if(placed.length===names.length+1)return placed.slice(1).map((point,i)=>({...point,name:names[i]}));
      }
    }
  }
  return null;
}
function telemetryMiniLayout(subset,focus,dimensions){
  const names=[...subset.distances.keys()].filter(name=>name!==focus);
  const {width,height}=dimensions;
  const mailCount=name=>historyPairs.get(pairKey(focus,name))?.count||0;
  names.sort((a,b)=>mailCount(b)-mailCount(a)||
    subset.distances.get(a)-subset.distances.get(b)||a.localeCompare(b));
  const offsets=ringNetworkOffsets(names,focus,dimensions);
  if(!offsets)return null;
  const positions=new Map();
  [{name:focus,x:0,y:0},...offsets].forEach(({name,x,y})=>{
    const agent=subset.byName.get(name);
    positions.set(name,{x:width/2+x,y:height/2+y,agent,
      hue:OC.lineageHue.get(name)||'#7a8794',working:shownState(agent)==='work',networkFocus:name===focus});
  });
  const parentOf=new Map();
  OC.lineageParent.forEach((parent,child)=>{
    if(positions.has(parent)&&positions.has(child))parentOf.set(child,parent);
  });
  return {width,height,positions,parentOf,networkFocus:focus};
}
function fitMiniTree(live,dimensions){
  const [pitchX,pitchY]=captionClearance(dimensions);
  const columns=Math.max(1,1+Math.floor((dimensions.width-2*dimensions.xPadding)/pitchX));
  const layout=layoutAgents(live,{...dimensions,treePitchX:pitchX,treePitchY:pitchY,
    singlePitchX:pitchX,singlePitchY:pitchY,singleColumns:columns});
  if(layout.width===dimensions.width&&layout.height===dimensions.height)return layout;
  const unpromoted=layout.promotions.size?layoutAgents(live,{...dimensions,promoteComms:false}):layout;
  const levels=new Map();
  const ordered=[...unpromoted.positions.values()].sort((a,b)=>a.y-b.y||a.x-b.x);
  for(const node of ordered){
    if(!levels.has(node.y))levels.set(node.y,[]);
    levels.get(node.y).push(node);
  }
  const rows=[...levels.values()].flatMap(level=>{
    const count=Math.ceil(level.length/columns),length=Math.ceil(level.length/count);
    return Array.from({length:count},(_,i)=>level.slice(i*length,(i+1)*length));
  });
  const required=dimensions.topPadding+Math.max(0,rows.length-1)*pitchY+dimensions.bottomPadding;
  if(required>dimensions.height)return null;
  const top=dimensions.topPadding+(dimensions.height-required)/2;
  rows.forEach((row,i)=>row.forEach((node,j)=>{
    node.x=dimensions.width/2+(j-(row.length-1)/2)*pitchX;
    node.y=top+i*pitchY;
  }));
  return {...unpromoted,width:dimensions.width,height:dimensions.height};
}
function measureMiniCaptions(agents,includeRoles,font,fontScale){
  const widths=new Map();
  if(!miniCaptionMeasure)return widths;
  for(const agent of agents){
    miniCaptionMeasure.font=`600 ${miniAppearance.nameSize*fontScale}px ${font}`;
    let width=miniCaptionMeasure.measureText(agent.name||'').width;
    const action=OC.pendingAgentAction(agent.name);
    if(action||includeRoles){
      miniCaptionMeasure.font=`${action?600:400} ${7.5*fontScale*(action?1:miniAppearance.roleSize/100)}px ${font}`;
      width=Math.max(width,miniCaptionMeasure.measureText(action?`${action}…`:roleOf(agent)).width);
    }
    widths.set(agent.name,Math.min(MINI_MAX_CAPTION_WIDTH*fontScale,Math.ceil(width)+3));
  }
  return widths;
}
function fitMiniScene(live,width,height,visibleActions){
  const subset=telemetryNetworkSubset(live,miniFocusName,miniNetworkDepth);
  if(subset){
    // Keep an action already on screen visible if changing focus or losing
    // an edge moves it outside the new network. It leaves when the action ends.
    for(const name of visibleActions){
      if(!subset.distances.has(name))subset.distances.set(name,miniNetworkDepth+1);
    }
  }
  const agents=subset?[...subset.distances.keys()].map(name=>subset.byName.get(name)):live;
  let scale=Math.max(MINI_PREFERRED_SCALE,Math.min(width/MINI.width,height/MINI.height)),zoom=1;
  const style=getComputedStyle(miniSvg);
  const font=style.getPropertyValue('--rail-sans').trim()||'sans-serif';
  const fontScale=(parseFloat(style.getPropertyValue('--right-text-size'))||12)/12;
  const roleScale=miniAppearance.roleSize/100;
  const fitRoles=miniAppearance.showRoles&&(subset||roleScale!==1);
  const captions=measureMiniCaptions(agents,fitRoles,font,fontScale);
  const captionWidth=Math.max(MINI.captionWidth,...captions.values()),xPadding=Math.max(MINI.xPadding,captionWidth/2+3);
  const nodeScale=miniAppearance.nodeSize/100,nameSize=miniAppearance.nameSize;
  const captionTop=Math.ceil(MINI.captionTop*nodeScale),nodeAbove=Math.ceil(MINI.nodeAbove*nodeScale);
  const actionHeight=agents.some(agent=>OC.pendingAgentAction(agent.name))?9:0;
  const roleHeight=miniAppearance.showRoles?9*roleScale:0;
  const captionHeight=Math.ceil((nameSize+2+Math.max(actionHeight,roleHeight))*fontScale);
  const topPadding=Math.max(MINI.topPadding,nodeAbove+2);
  const bottomPadding=Math.max(MINI.bottomPadding,captionTop+captionHeight+2);
  // Try the viewport at successively smaller readable scales. Only grow the
  // scrollable scene after the text reaches its fit floor.
  for(;;){
    const dimensions={...MINI,captionWidth,captionWidths:subset?captions:null,captionTop,captionHeight,nodeAbove,nodeScale,nameSize,
      xPadding,topPadding,bottomPadding,showRoles:miniAppearance.showRoles,width:width/scale*zoom,height:height/scale*zoom};
    const layout=subset?telemetryMiniLayout(subset,miniFocusName,dimensions):fitMiniTree(live,dimensions);
    if(layout)return {layout,dimensions,zoom};
    if(scale>MINI_MIN_FIT_SCALE)scale=Math.max(MINI_MIN_FIT_SCALE,scale/1.12);
    else zoom*=1.12;
  }
}

function createMotionSurface(target,dimensions){
  const surface={
    target,dimensions,states:new Map(),positions:new Map(),nodes:new Map(),
    ripples:new Map(),arrivalCaptions:new Map(),spawnEdges:[],initialized:false,active:false,settledFrames:0,
  };
  surface.arrivals=mailEffects.createArrivals((name,arrival)=>updateArrivalCaption(surface,name,arrival));
  return surface;
}
const miniMotion=createMotionSurface(miniSvg,MINI);
let planetMotion=null;
miniPositions=miniMotion.positions;

function motionIsReduced(){
  return Boolean(reducedMotion&&reducedMotion.matches);
}
function newNodeStart(name,target,dimensions){
  const centerX=dimensions.width/2,centerY=dimensions.height/2;
  let dx=target.x-centerX,dy=target.y-centerY;
  let distance=Math.hypot(dx,dy);
  if(distance<1){
    const angle=[...String(name)].reduce((sum,char)=>
      sum+char.codePointAt(0),0)%360*Math.PI/180;
    dx=Math.cos(angle);dy=Math.sin(angle);distance=1;
  }
  const offset=dimensions.large?46:16;
  return {
    x:target.x+dx/distance*offset,
    y:target.y+dy/distance*offset,
  };
}
function layoutSeatsChanged(surface,layout){
  if(surface.states.size!==layout.positions.size)return true;
  for(const [name,target] of layout.positions){
    const state=surface.states.get(name);
    if(!state||state.tx!==target.x||state.ty!==target.y)return true;
  }
  return false;
}
function prepareMotion(surface,layout,viewportChanged=false,dimensions=surface.dimensions){
  // The rail graph applies settled seats at once so nodes and captions cannot
  // cross while a report or pane change adds or moves agents. The Planetarium
  // keeps its entry/exit motion, where the same update fades a node in.
  const instant=viewportChanged||!surface.initialized||motionIsReduced()||
    (surface===miniMotion&&layoutSeatsChanged(surface,layout));
  const now=performance.now();
  surface.layoutDimensions={
    ...dimensions,width:layout.width,height:layout.height,
  };
  const seen=new Set();
  layout.positions.forEach((target,name)=>{
    seen.add(name);
    let state=surface.states.get(name);
    if(!state){
      const start=instant?target:newNodeStart(name,target,{
        ...surface.dimensions,width:layout.width,height:layout.height,
      });
      state={
        name,x:start.x,y:start.y,vx:0,vy:0,opacity:instant?1:0,
        targetOpacity:1,removing:false,
      };
      surface.states.set(name,state);
    }
    state.tx=target.x;state.ty=target.y;
    state.baseX=target.x;state.baseY=target.y;
    state.agent=target.agent;state.hue=target.hue;
    state.working=target.working;
    const glyph=stateGlyph(target.agent);
    if(glyph!==state.glyph){
      // SVG nodes are rebuilt on refresh. Keep the current attention's start time.
      state.glyph=glyph;
      state.glyphStartedAt=now;
    }
    state.promoted=Boolean(target.promoted);
    state.promotionPartner=target.promotionPartner||null;
    state.targetOpacity=1;state.removing=false;
    if(instant){
      state.x=state.tx;state.y=state.ty;state.vx=0;state.vy=0;state.opacity=1;
    }
  });
  [...surface.states].forEach(([name,state])=>{
    if(seen.has(name))return;
    if(instant){surface.states.delete(name);return;}
    state.tx=state.x;state.ty=state.y;
    state.baseX=state.x;state.baseY=state.y;
    state.targetOpacity=0;state.removing=true;
  });
  surface.positions.clear();
  surface.states.forEach((state,name)=>surface.positions.set(name,state));
  surface.initialized=true;surface.settledFrames=0;
  surface.active=!instant&&[...surface.states.values()].some(state=>
    Math.hypot(state.tx-state.x,state.ty-state.y)>MOTION_SETTLE_DISTANCE||
    Math.hypot(state.vx,state.vy)>MOTION_SETTLE_SPEED||
    Math.abs(state.targetOpacity-state.opacity)>.006);
}
function miniParallelOffsets(surface){
  const offsets=new Map(),axes=new Map();
  const edges=[...miniSvg.querySelectorAll('.orrery-mail-edge')]
    .map(edge=>[edge.dataset.edgeFrom,edge.dataset.edgeTo])
    .sort(([a,b],[c,d])=>pairKey(a,b).localeCompare(pairKey(c,d)));
  for(const [a,b] of edges){
    const from=surface.states.get(a),to=surface.states.get(b);
    if(!from||!to)continue;
    const dx=to.tx-from.tx,dy=to.ty-from.ty,length=Math.hypot(dx,dy);
    if(!length)continue;
    const direction=dx<0||dx===0&&dy<0?-1:1;
    const x=dx*direction/length,y=dy*direction/length;
    const axis=[x,y,-y*from.tx+x*from.ty].map(value=>Math.round(value*1000)).join(',');
    const start=Math.min(x*from.tx+y*from.ty,x*to.tx+y*to.ty),end=start+length;
    const lines=axes.get(axis)||[];
    const taken=new Set(lines.filter(line=>Math.min(end,line.end)-Math.max(start,line.start)>16)
      .map(line=>line.lane));
    let lane=0;
    while(taken.has(lane))lane=lane>0?-lane:1-lane;
    lines.push({start,end,lane});
    axes.set(axis,lines);
    if(lane)offsets.set(pairKey(a,b),{x:-y*lane*8,y:x*lane*8});
  }
  return offsets;
}
function updateMiniEdgeGeometry(edge,d,opacity){
  if(edge.getAttribute('d')!==d){
    edge.setAttribute('d',d);
    edge.previousElementSibling.setAttribute('d',d);
    edge.nextElementSibling.setAttribute('d',d);
  }
  edge.parentElement.style.opacity=String(opacity);
}
function updateSurfaceGeometry(surface){
  const edgePath=makeEdgePathResolver(surface);
  surface.states.forEach((state,name)=>{
    const node=surface.nodes.get(name);
    if(node){
      const dx=state.x-state.baseX,dy=state.y-state.baseY;
      if(Math.abs(dx)>.001||Math.abs(dy)>.001){
        node.setAttribute('transform',`translate(${dx} ${dy})`);
      }else node.removeAttribute('transform');
      node.style.opacity=String(Math.max(0,Math.min(1,state.opacity)));
    }
  });
  surface.spawnEdges.forEach(edge=>{
    const from=surface.states.get(edge.dataset.parent);
    const to=surface.states.get(edge.dataset.child);
    if(!from||!to)return;
    const opacity=Math.min(from.opacity,to.opacity);
    if(surface===miniMotion){
      const offset=surface.edgeOffsets.get(pairKey(from.name,to.name));
      updateMiniEdgeGeometry(edge,edgePath(from,to,offset),opacity);
    }else edge.style.opacity=String(opacity);
    edge.setAttribute('x1',from.x);edge.setAttribute('y1',from.y);
    edge.setAttribute('x2',to.x);edge.setAttribute('y2',to.y);
  });
  surface.target.querySelectorAll('.orrery-comm-edge,.orrery-history-edge').forEach(edge=>{
    const from=surface.states.get(edge.dataset.a);
    const to=surface.states.get(edge.dataset.b);
    if(!from||!to)return;
    const offset=surface.edgeOffsets?.get(pairKey(from.name,to.name));
    const d=edgePath(from,to,offset);
    const life=Number(edge.dataset.life||0);
    const opacity=Math.min(from.opacity,to.opacity);
    if(surface===miniMotion){
      updateMiniEdgeGeometry(edge,d,opacity);
      edge.style.setProperty('--mini-edge-core-opacity',(.64+.28*life).toFixed(3));
    }else{
      if(edge.getAttribute('d')!==d)edge.setAttribute('d',d);
      edge.setAttribute('stroke-opacity',(.58*life*opacity).toFixed(3));
    }
  });
  if(activeMailRoute)renderMailFocus(surface);
  if(surface.ringLayer)syncWorkingRingLayer(surface);
}
function finishSurfaceMotion(surface){
  const removing=[];
  surface.states.forEach((state,name)=>{
    state.x=state.tx;state.y=state.ty;state.vx=0;state.vy=0;
    state.opacity=state.targetOpacity;
    if(state.removing)removing.push(name);
  });
  removing.forEach(name=>{
    const node=surface.nodes.get(name);if(node)node.remove();
    surface.nodes.delete(name);surface.states.delete(name);surface.positions.delete(name);
  });
  surface.active=false;surface.settledFrames=0;
  updateSurfaceGeometry(surface);
}
function stepSurfaceMotion(surface,dt){
  if(!surface.active)return false;
  let unsettled=false;
  surface.states.forEach(state=>{
    const ax=(state.tx-state.x)*MOTION_STIFFNESS-state.vx*MOTION_DAMPING;
    const ay=(state.ty-state.y)*MOTION_STIFFNESS-state.vy*MOTION_DAMPING;
    state.vx+=ax*dt;state.vy+=ay*dt;
    state.x+=state.vx*dt;state.y+=state.vy*dt;
    const alpha=1-Math.exp(-11*dt);
    state.opacity+=(state.targetOpacity-state.opacity)*alpha;
    const distance=Math.hypot(state.tx-state.x,state.ty-state.y);
    const speed=Math.hypot(state.vx,state.vy);
    if(distance>=MOTION_SETTLE_DISTANCE||speed>=MOTION_SETTLE_SPEED||
       Math.abs(state.targetOpacity-state.opacity)>=.006)unsettled=true;
  });
  updateSurfaceGeometry(surface);
  scheduleArrivalPositions(surface);
  surface.settledFrames=unsettled?0:surface.settledFrames+1;
  if(surface.settledFrames>=MOTION_SETTLE_FRAMES){
    finishSurfaceMotion(surface);return false;
  }
  return true;
}
function motionSurfaces(){
  const surfaces=[miniMotion];
  if(planetMotion&&planetarium&&planetarium.classList.contains('on')){
    surfaces.push(planetMotion);
  }
  return surfaces;
}
function syncMotionLoop(){
  const active=motionSurfaces().some(surface=>surface.active);
  if(!active){
    if(motionFrameId!==null)cancelAnimationFrame(motionFrameId);
    motionFrameId=null;motionLastTime=null;return;
  }
  if(motionFrameId===null)motionFrameId=requestAnimationFrame(runMotionFrame);
}
function runMotionFrame(now){
  motionFrameId=null;
  const dt=motionLastTime===null?1/60:
    Math.max(1/240,Math.min(1/30,(now-motionLastTime)/1000));
  motionLastTime=now;
  motionSurfaces().forEach(surface=>stepSurfaceMotion(surface,dt));
  syncMotionLoop();
}

function highlightMiniEdge(edge,agent){
  const from=edge.dataset.edgeFromKey||edge.dataset.edgeFrom;
  const to=edge.dataset.edgeToKey||edge.dataset.edgeTo;
  edge.classList.toggle('is-incident',Boolean(agent)&&(from===agent||to===agent));
}
function syncMiniEdgeHighlight(){
  const agent=miniHoveredAgent||miniFocusedAgent;
  miniSvg.classList.toggle('has-node-edge-highlight',Boolean(agent));
  miniSvg.querySelectorAll('.orrery-mail-edge').forEach(edge=>highlightMiniEdge(edge,agent));
}
function miniAgentName(element){
  const node=element?.closest?.('.mini-agent');
  return node?(node.dataset.partyKey||node.dataset.agent||''):'';
}
function miniKeyboardAgentName(element){
  return element?.matches?.(':focus-visible')?miniAgentName(element):'';
}
function setMiniEdgeVolume(group,count){
  group.style.setProperty('--mini-edge-volume-width',`${(2+Math.log2(count+1)).toFixed(2)}px`);
}
function appendMailEdge(layer,edge,a,b,mini,count=0){
  if(!mini){layer.appendChild(edge);return;}
  const label=`Show mail between ${a} and ${b}`;
  const group=svgEl('g',{class:'orrery-mail-edge',role:'button',tabindex:'0',
    'aria-label':label,'aria-controls':'mail','data-edge-from':a,'data-edge-to':b,
    'data-edge-key':`${edge.getAttribute('class')}:${pairKey(a,b)}`});
  if(count)setMiniEdgeVolume(group,count);
  edge.classList.add('orrery-mail-edge-core');
  highlightMiniEdge(group,miniHoveredAgent||miniFocusedAgent);
  const d=edge.getAttribute('d')||'';
  const halo=svgEl('path',{class:'orrery-mail-edge-halo',d,'aria-hidden':'true'});
  const hit=svgEl('path',{class:'orrery-mail-edge-hit',d});
  group.append(halo,edge,hit);
  const activate=()=>document.dispatchEvent(new CustomEvent('oc:filter-mail-pair',{detail:{a,b}}));
  group.addEventListener('click',activate);
  group.addEventListener('keydown',event=>{
    if(event.key!=='Enter'&&event.key!==' ')return;
    event.preventDefault();event.stopPropagation();activate();
  });
  layer.appendChild(group);
}
function focusedEdgeKey(container){
  const focused=document.activeElement;
  return container.contains(focused)?focused.dataset.edgeKey:null;
}
function restoreEdgeFocus(container,key){
  if(key)container.querySelector(`[data-edge-key="${CSS.escape(key)}"]`)?.focus({preventScroll:true});
}
function drawSpawnEdges(target,layout){
  const layer=svgEl('g',{class:'orrery-spawn-layer'});
  layout.parentOf.forEach((parent,child)=>{
    const from=layout.positions.get(parent),to=layout.positions.get(child);
    if(!from||!to)return;
    appendMailEdge(layer,svgEl('path',{
      class:'orrery-spawn-edge',
      x1:from.x,y1:from.y,x2:to.x,y2:to.y,
      'data-parent':parent,'data-child':child,
    }),parent,child,true);
  });
  target.appendChild(layer);
  return layer;
}

// Keep provider choice and unknown labels identical across portrait views.
// Compact fallback text is shared with the roster; hover keeps it whole.
function drawProviderBadge(group,agent,x,y,portraitRadius,size=14){
  const presentation=OC.providerPresentation(agent);
  const {provider,text,compactText,local}=presentation;
  const label=local?text:(provider?provider.label:text);
  const seat=svgEl('g',{class:'mini-provider-badge'+(size>14?' planet-provider-badge':'')+(local?' local-provider-badge':''),role:'img','aria-label':label,
    transform:`translate(${x+portraitRadius*.72} ${y+portraitRadius*.72})`});
  const title=svgEl('title');title.textContent=label;seat.appendChild(title);
  if(local){
    const r=size/2;
    seat.appendChild(svgEl('polygon',{class:'mini-provider-seat',
      points:`0,${-r*.92} ${r*.8},${-r*.46} ${r*.8},${r*.46} 0,${r*.92} ${-r*.8},${r*.46} ${-r*.8},${-r*.46}`}));
  }else seat.appendChild(svgEl('circle',{class:'mini-provider-seat',r:size/2}));
  const fallback=()=>{
    if(local)return; // Unknown local maker keeps the hexagon without an adapter mark.
    const mark=svgEl('text',{class:'mini-provider-fallback',x:0,y:0,
      'text-anchor':'middle','dominant-baseline':'central',transform:`scale(${size/14})`});
    mark.textContent=compactText;seat.appendChild(mark);
  };
  if(provider){
    const h=size*.58;
    const aspect={anthropic:1,openai:256/260,google:1,deepseek:71.69/52.76,'opencode-go':4/5};
    const w=h*(aspect[provider.asset]||1);
    const mark=svgEl('image',{class:'mini-provider-logo',x:-w/2,y:-h/2,width:w,height:h,
      href:OC.providerLogoSrc(provider.asset),'aria-label':label,
      preserveAspectRatio:'xMidYMid meet'});
    mark.addEventListener('error',()=>{mark.remove();fallback();},{once:true});
    seat.appendChild(mark);
  }else fallback();
  group.appendChild(seat);
  return label;
}
function drawAgentCaption(group,{agent,x,y},dimensions,provider,showTitle=true,action=''){
  const role=roleOf(agent);
  if(showTitle){
    const title=svgEl('title');
    title.textContent=[agent.name,role,modelOf(agent),provider].filter(Boolean).join(' · ');
    group.prepend(title);
  }

  // Keep the full text in the DOM so Demo can mask whole names before the
  // browser clips them to the cell.
  const width=dimensions.captionWidths?.get(agent.name)??dimensions.captionWidth;
  const caption=svgEl('foreignObject',{x:x-width/2,y:y+dimensions.captionTop,
    width,height:dimensions.captionHeight,'aria-hidden':'true'});
  const text=document.createElement('div');
  text.className='orrery-caption';
  const name=document.createElement('div');
  name.className='orrery-caption-name';
  name.textContent=agent.name;
  if(dimensions.nameSize)name.style.setProperty('--mini-caption-name',dimensions.nameSize);
  text.appendChild(name);
  if(action||(role&&dimensions.showRoles!==false)){
    const roleLabel=document.createElement('div');
    roleLabel.className='orrery-caption-role';
    if(action){
      roleLabel.classList.add('orrery-caption-action');
      OC.paintActionText(roleLabel,`${action}…`,true);
    }else roleLabel.textContent=role;
    text.appendChild(roleLabel);
  }
  caption.appendChild(text);
  group.appendChild(caption);
}
function paintDecodeRing(group,agent,working){
  const decode=working?OC.decodeRingValues(agent.decode_tps):null;
  group.style.setProperty('--decode-spin',decode?.spin||'');
  group.style.setProperty('--decode-glow',decode?.glow||'');
  group.toggleAttribute('data-decode-rate',Boolean(decode));
}
function drawMiniAgent(target,defs,position,index,dimensions){
  const {agent,x,y,hue,working}=position;
  const action=OC.pendingAgentAction(agent.name);
  const isWorking=agent.running===true&&working&&!action;
  const portraitRadius=8.5;
  const ringRadius=11;
  const clipId=`mini-portrait-${index}`;
  const clip=svgEl('clipPath',{id:clipId});
  clip.appendChild(svgEl('circle',{cx:x,cy:y,r:portraitRadius}));
  defs.appendChild(clip);
  const group=svgEl('g',{
    class:'orrery-agent mini-agent'+(isWorking?' is-working':'')+(position.networkFocus?' is-network-focus':''),
    'data-agent':agent.name,
  });
  makeInteractive(group,agent,action||stateOf(agent));
  paintDecodeRing(group,agent,isWorking);
  applyLocalMultiMachineAttrs(group);
  OC.bindMiniAgentDetail?.(group);
  const scale=dimensions.nodeScale;
  const face=scale===1?group:svgEl('g',{transform:`translate(${x} ${y}) scale(${scale}) translate(${-x} ${-y})`});
  if(face!==group)group.appendChild(face);
  face.appendChild(svgEl('circle',{class:'orrery-hit',cx:x,cy:y,r:14}));
  face.appendChild(svgEl('circle',{
    class:'mini-portrait-fallback',cx:x,cy:y,r:portraitRadius,
  }));
  const fallback=svgEl('text',{
    class:'mini-initial',x,y:y+2.7,'text-anchor':'middle',
  });
  fallback.textContent=initialLetter(agent.name);
  face.appendChild(fallback);
  const image=svgEl('image',{
    class:'mini-portrait',
    x:x-portraitRadius,y:y-portraitRadius,
    width:portraitRadius*2,height:portraitRadius*2,
    'clip-path':`url(#${clipId})`,
    preserveAspectRatio:'xMidYMid slice',
    'aria-hidden':'true',
  });
  bindSvgPortrait(image,'/telemetry/portrait?v=4&style=pixel&name='+encodeURIComponent(agent.name));
  face.appendChild(image);
  // Neutral ring in the compact rail (2026-07-30 product decision): spawn edges already
  // tie families together at this scale — lineage hue stays in the dense
  // fullscreen views (planetarium / NETWORK) only.
  face.appendChild(svgEl('circle',{
    class:'mini-lineage-ring',cx:x,cy:y,r:ringRadius,
    stroke:'rgba(236,229,214,.30)',
  }));
  face.appendChild(svgEl('circle',{
    class:'orrery-motion-ring mini-motion-ring',cx:x,cy:y,r:ringRadius+2.7,
    pathLength:'100',
  }));
  // Last, so the portrait cannot bury it: SVG has no z-index — paint order is
  // DOM order. Drawn before the <image>, "someone is waiting on you" was
  // silently painted over by the face (2026-08-06).
  const providerLabel=drawProviderBadge(face,agent,x,y,portraitRadius);
  drawStateGlyph(face,position,false);
  drawAgentCaption(group,position,dimensions,providerLabel,!OC.bindMiniAgentDetail,action);
  target.appendChild(group);
  return group;
}

function drawPlanetAgent(target,defs,position,index,idPrefix,dimensions){
  const {agent,x,y,hue,working}=position;
  const action=OC.pendingAgentAction(agent.name);
  const radius=28;
  const portraitRadius=24;
  const clipId=`${idPrefix}-portrait-${index}`;
  const clip=svgEl('clipPath',{id:clipId});
  clip.appendChild(svgEl('circle',{cx:x,cy:y,r:portraitRadius}));
  defs.appendChild(clip);
  const group=svgEl('g',{
    class:'orrery-agent planet-agent'+(working?' is-working':''),
    'data-agent':agent.name,
  });
  makeInteractive(group,agent,action||stateOf(agent));
  paintDecodeRing(group,agent,working);
  applyLocalMultiMachineAttrs(group);
  group.appendChild(svgEl('circle',{class:'orrery-hit',cx:x,cy:y,r:radius+8}));
  group.appendChild(svgEl('circle',{
    class:'planet-portrait-fallback',cx:x,cy:y,r:portraitRadius,
  }));
  const fallback=svgEl('text',{
    class:'planet-initials',x,y:y+6,'text-anchor':'middle',
  });
  fallback.textContent=initials(agent.name);
  group.appendChild(fallback);
  // Line art, not the photographs: at medallion size the greyscale portraits
  // read as smudges against the dark ground, and the whole point of the
  // disc is telling one agent from another at a glance (2026-08-25 maintainer).
  const image=svgEl('image',{
    class:'planet-portrait',
    x:x-portraitRadius,y:y-portraitRadius,
    width:portraitRadius*2,height:portraitRadius*2,
    'clip-path':`url(#${clipId})`,
    preserveAspectRatio:'xMidYMid slice',
    'aria-hidden':'true',
  });
  bindSvgPortrait(image,'/telemetry/portrait?v=4&style=pixel&name='+encodeURIComponent(agent.name));
  group.appendChild(image);
  group.appendChild(svgEl('circle',{
    class:'planet-lineage-ring',cx:x,cy:y,r:radius,
  }));
  group.appendChild(svgEl('circle',{
    class:'orrery-motion-ring planet-motion-ring',cx:x,cy:y,r:radius+5,
    pathLength:'100',
  }));
  // After the motion ring, not before: the rotating arc was painting over the
  // state orbit that sits just outside it.
  const providerLabel=drawProviderBadge(group,agent,x,y,portraitRadius,26);
  drawStateGlyph(group,position,true);
  drawAgentCaption(group,position,dimensions,providerLabel,true,action);
  target.appendChild(group);
  return group;
}

function preservedMailEffects(target){
  return [...target.children].filter(child=>
    child.matches('.orrery-comet-flight,.orrery-comet-ripple'));
}
function resolveActiveGraphGroup(surface,activeName){
  if(!activeName)return null;
  const direct=surface.nodes.get(activeName);
  if(direct)return direct;
  const target=String(activeName);
  const at=target.lastIndexOf('@');
  if(at>0){
    const baseName=target.slice(0,at);
    const machinePart=target.slice(at+1).toLowerCase();
    for(const node of surface.nodes.values()){
      if(!node||!node.dataset)continue;
      if(node.dataset.qualifiedName===target)return node;
      if(node.dataset.agent===baseName){
        const candidates=[
          node.dataset.machinePeerLabel,
          node.dataset.machineSlug,
          node.dataset.machineName,
          node.dataset.machineId,
        ];
        if(candidates.some(v=>v&&v.toLowerCase()===machinePart))return node;
      }
    }
    return null;
  }
  let fallback=null;
  for(const node of surface.nodes.values()){
    if(!node||!node.dataset||node.dataset.agent!==target)continue;
    if(node.dataset.remote!=='1')return node;
    if(!fallback)fallback=node;
  }
  return fallback;
}
function appendMiniSelectionMarkers(group,{ring=true,dot=false}={}){
  if(!group)return;
  const hit=group.querySelector('.orrery-hit,.telemetry-hit');
  if(!hit)return;
  const cx=Number(hit.getAttribute('cx'));
  const cy=Number(hit.getAttribute('cy'));
  const scale=miniAppearance.nodeSize/100;
  if(ring){
    const outside=hit.classList.contains('telemetry-hit')||group.closest('[data-lineage]');
    const orbit=outside&&(group.querySelector('.orrery-motion-ring,.motion-ring')||group.querySelector('.ring'));
    const radius=outside?Math.max(Number(hit.getAttribute('r')),Number(orbit?.getAttribute('r'))||0)+5:19.5*scale;
    group.appendChild(svgEl('circle',{
      class:'mini-selection-ring',
      cx:hit.getAttribute('cx'),
      cy:hit.getAttribute('cy'),
      r:radius,
    }));
  }
  if(dot&&Number.isFinite(cx)&&Number.isFinite(cy)){
    group.appendChild(svgEl('circle',{
      class:'mini-active-dot',
      cx:(cx-9*scale).toFixed(2),
      cy:(cy-9*scale).toFixed(2),
      r:(2.7*scale).toFixed(2),
      fill:'#ffffff',
      stroke:'var(--panel,#111419)',
      'stroke-width':'1',
      'pointer-events':'none',
    }));
  }
}
function syncGraphSelection(surface=miniMotion){
  if(surface===miniMotion&&telemetrySim.mounted)return;
  if(surface===miniMotion&&miniSvg.classList.contains('peer-preview-graph')&&miniMode!=='orrery'){
    syncPeerSelection();
    return;
  }
  surface.target.querySelectorAll('.mini-selection-ring,.mini-active-dot').forEach(el=>el.remove());
  // The roster can point to a separate window or a terminal-less agent.
  // Only the pane actually displayed in the center owns this marker.
  const name=OC.activeAgent&&OC.activeAgent();
  const group=resolveActiveGraphGroup(surface,name);
  if(surface===miniMotion&&miniMode==='orrery'&&lineageMailLines){
    syncLineageMailSelection(surface.target,group);
  }
  if(!group)return;
  appendMiniSelectionMarkers(group,{ring:true,dot:surface.target.hasAttribute('data-lineage')});
}
let syncMiniGraphHeight=()=>{};
function installMiniGraphDivider(){
  const divider=document.getElementById('mailGraphDivider');
  if(!divider)return;
  const rail=miniViewport.parentElement,head=miniViewport.previousElementSibling;
  let preferred=readPreference(),drag=null;
  function readPreference(){
    try{
      const saved=Number(localStorage.getItem(MINI_HEIGHT_KEY));
      if(Number.isFinite(saved)&&saved>=MINI_MIN_HEIGHT&&saved<=MINI_MAX_HEIGHT)return Math.round(saved);
    }catch(_){/* preference unavailable */}
    return null;
  }
  function maxHeight(){
    return Math.max(MINI_MIN_HEIGHT,Math.min(MINI_MAX_HEIGHT,rail.clientHeight-head.offsetHeight-MAIL_BELOW_GRAPH));
  }
  function automaticHeight(){
    const scene=miniMotion.layoutDimensions;
    if(miniMode!=='orrery'||!miniMotion.lineageRenderSignature||!scene)return MINI.height;
    // A narrow family can fill a taller pane when the user drags the divider.
    // Keep the automatic allocation compact for the same roster.
    const width=Math.max(1200,scene.width);
    return Math.min(MINI.height,Math.ceil(miniViewport.clientWidth*scene.height/width));
  }
  function paint(height=drag?.preview??preferred??automaticHeight()){
    const max=maxHeight(),value=Math.max(MINI_MIN_HEIGHT,Math.min(max,Math.round(height)));
    miniViewport.classList.toggle('auto-height',preferred===null&&!drag);
    miniViewport.style.height=value+'px';
    divider.setAttribute('aria-valuemin',MINI_MIN_HEIGHT);
    divider.setAttribute('aria-valuemax',max);
    divider.setAttribute('aria-valuenow',value);
    divider.setAttribute('aria-valuetext',value+' pixels');
    return value;
  }
  function save(height){
    preferred=height;
    paint();
    try{
      if(preferred===null)localStorage.removeItem(MINI_HEIGHT_KEY);
      else localStorage.setItem(MINI_HEIGHT_KEY,String(preferred));
      window.OrreryPrefs?.flush();
    }catch(_){/* keep the live height */}
  }
  function syncPreference(){
    preferred=readPreference();
    if(!drag)paint();
  }
  divider.addEventListener('pointerdown',event=>{
    if(event.button!==0||drag)return;
    event.preventDefault();
    const height=miniViewport.clientHeight;
    drag={id:event.pointerId,y:event.clientY,height,preview:height};
    paint(height);
    divider.focus({preventScroll:true});
    divider.classList.add('dragging');
    divider.setPointerCapture(event.pointerId);
  });
  function move(event){
    if(!drag||drag.id!==event.pointerId)return;
    drag.preview=paint(drag.height+event.clientY-drag.y);
  }
  function finish(event){
    if(!drag||drag.id!==event.pointerId)return;
    if(event.type==='pointerup')move(event);
    const {height,preview}=drag;
    drag=null;
    divider.classList.remove('dragging');
    if(event.type==='pointerup'&&preview!==height)save(preview);
    else paint();
  }
  divider.addEventListener('pointermove',move);
  for(const type of ['pointerup','pointercancel','lostpointercapture'])divider.addEventListener(type,finish);
  divider.addEventListener('dblclick',()=>save(null));
  divider.addEventListener('keydown',event=>{
    if(drag)return;
    const step=event.shiftKey?64:24;
    const current=miniViewport.clientHeight;
    let height;
    switch(event.key){
      case 'ArrowUp':height=Math.max(MINI_MIN_HEIGHT,current-step);break;
      case 'ArrowDown':height=Math.min(maxHeight(),current+step);break;
      case 'Home':height=MINI_MIN_HEIGHT;break;
      case 'End':height=maxHeight();break;
      case 'Enter':height=null;break;
      default:return;
    }
    event.preventDefault();save(height);
  });
  window.addEventListener('storage',event=>{if(event.key===MINI_HEIGHT_KEY)syncPreference();});
  document.addEventListener('oc:prefs-changed',event=>{
    if(event.detail?.keys?.includes(MINI_HEIGHT_KEY))syncPreference();
  });
  new ResizeObserver(()=>paint()).observe(rail);
  syncMiniGraphHeight=paint;
  paint();
}
function miniFocusPoint(){
  const focus=miniMotion.states.get(miniFocusName);
  const matrix=miniSvg.getScreenCTM();
  return focus&&matrix?new DOMPoint(focus.tx,focus.ty).matrixTransform(matrix):null;
}
function centerMiniViewport(){
  if(!miniOverflow)return;
  const center=miniFocusPoint();
  if(!center){
    miniScroll.scrollLeft=(miniScroll.scrollWidth-miniScroll.clientWidth)/2;
    miniScroll.scrollTop=0;
    return;
  }
  const bounds=miniScroll.getBoundingClientRect();
  miniScroll.scrollLeft+=center.x-bounds.left-miniScroll.clientWidth/2;
  miniScroll.scrollTop+=center.y-bounds.top-miniScroll.clientHeight/2;
}
function paintMiniZoom(){
  miniSvg.style.width=miniWidth*miniZoom+'px';
  miniSvg.style.height=miniHeight*miniZoom+'px';
  const [out,into]=miniZoomControls||[];
  if(out)out.disabled=miniZoom===1;
  if(into)into.disabled=miniZoom===miniMaxZoom;
  miniOverflow=miniZoom>1;
  miniScroll.classList.toggle('can-pan',miniOverflow);
  if(miniOverflow)miniScroll.tabIndex=0;
  else miniScroll.removeAttribute('tabindex');
  scheduleArrivalPositions(miniMotion);
}
function setMiniZoom(next,clientX,clientY){
  next=Math.max(1,Math.min(miniMaxZoom,next));
  if(next===miniZoom)return;
  miniViewAdjusted=true;
  const bounds=miniScroll.getBoundingClientRect();
  const x=Number.isFinite(clientX)?clientX-bounds.left:bounds.width/2;
  const y=Number.isFinite(clientY)?clientY-bounds.top:bounds.height/2;
  const factor=next/miniZoom;
  const left=(miniScroll.scrollLeft+x)*factor-x;
  const top=(miniScroll.scrollTop+y)*factor-y;
  miniZoom=next;
  paintMiniZoom();
  miniScroll.scrollLeft=left;
  miniScroll.scrollTop=top;
  syncWorkingRingLayer();
  document.dispatchEvent(new CustomEvent('oc:mini-zoom',{detail:{zoom:miniZoom}}));
}
function normalizeMiniAppearance(saved){
  const next={showRoles:typeof saved?.showRoles==='boolean'?saved.showRoles:true};
  for(const [key,{min,max,step,value}] of Object.entries(MINI_APPEARANCE_RANGES)){
    const raw=saved?.[key];
    const clamped=Number.isFinite(raw)?Math.max(min,Math.min(max,raw)):value;
    next[key]=Number((min+Math.round((clamped-min)/step)*step).toFixed(2));
  }
  return next;
}
const MINI_APPEARANCE_DEFAULTS=normalizeMiniAppearance(null);
function readMiniAppearance(){
  try{return normalizeMiniAppearance(JSON.parse(localStorage.getItem(MINI_APPEARANCE_KEY)));}
  catch(_){return normalizeMiniAppearance(null);}
}
function paintMiniAppearance(){
  const style=miniSvg.style;
  style.setProperty('--mini-role-scale',miniAppearance.roleSize/100);
  style.setProperty('--mini-edge-halo-max',`${miniAppearance.haloWidth}px`);
  style.setProperty('--mini-edge-halo-opacity',miniAppearance.haloOpacity/100);
  style.setProperty('--mini-edge-core-width',`${miniAppearance.coreWidth}px`);
  style.setProperty('--mini-edge-opacity-floor',miniAppearance.opacityFloor/100);
  const ringPlayState=miniAppearance.workingRingSpeed===0?'paused':'running';
  style.setProperty('--mini-working-ring-rate',miniAppearance.workingRingSpeed/100||1);
  style.setProperty('--mini-working-ring-play-state',ringPlayState);
  miniViewport.style.setProperty('--mini-working-ring-play-state',ringPlayState);
  style.setProperty('--mini-working-ring-opacity',miniAppearance.workingRingOpacity/100);
  style.setProperty('--mini-working-ring-width',`${miniAppearance.workingRingWidth}px`);
  for(const input of miniAppearancePanel.querySelectorAll('input[data-appearance]')){
    const field=input.dataset.appearance;
    if(input.type==='checkbox')input.checked=miniAppearance[field];
    else{
      input.value=miniAppearance[field];
      const valueText=`${miniAppearance[field]} ${MINI_APPEARANCE_RANGES[field].unit}`;
      input.nextElementSibling.value=valueText;
      input.setAttribute('aria-valuetext',valueText);
    }
  }
}
function miniAppearanceChanged(){
  return Object.keys(MINI_APPEARANCE_DEFAULTS).some(key=>miniAppearance[key]!==MINI_APPEARANCE_DEFAULTS[key]);
}
function applyMiniAppearance(next,save=false,field=null){
  const previous=miniAppearance;
  miniAppearance=normalizeMiniAppearance(next);
  if(save){
    try{localStorage.setItem(MINI_APPEARANCE_KEY,JSON.stringify(miniAppearance));}
    catch(_){/* live-only preference */}
  }
  paintMiniAppearance();
  const roleSizeChanged=previous.roleSize!==miniAppearance.roleSize;
  if(miniMode==='telemetry'){
    if(roleSizeChanged){telemetrySim.simCool=1;telemetrySim.settledFrames=0;}
    if(roleSizeChanged||previous.showRoles!==miniAppearance.showRoles)renderMini({recenter:false});
    else if(previous.workingRingSpeed!==miniAppearance.workingRingSpeed)syncWorkingRingLayer();
  }else if(['nodeSize','nameSize','roleSize','showRoles','ringGap'].some(key=>previous[key]!==miniAppearance[key])){
    renderMini({recenter:true});
  }else if(previous.workingRingSpeed!==miniAppearance.workingRingSpeed){
    retimeMiniWorkingRings();
  }else if(previous.workingRingOpacity!==miniAppearance.workingRingOpacity||
    previous.workingRingWidth!==miniAppearance.workingRingWidth){
    syncWorkingRingLayer();
  }
  document.dispatchEvent(new CustomEvent('oc:mini-appearance-changed',
    {detail:{changed:miniAppearanceChanged(),field}}));
}
function setPanelMiniMode(mode){
  const normalized=normalizeMiniMode(mode);
  if(typeof OC.setMiniView==='function'){OC.setMiniView(normalized);return;}
  try{localStorage.setItem('oc-mini-view',normalized);}catch(_){}
  document.dispatchEvent(new CustomEvent('oc:mini-view',{detail:{
    mode:normalized,depth:miniNetworkDepth,mailLinks:keepMailLinks?'keep':'recent',
  }}));
}
function setPanelMiniDepth(depth){
  if(typeof OC.setMiniNetworkDepth==='function'){OC.setMiniNetworkDepth(depth);return;}
  const next=Number(depth);
  const normalized=[1,2,3].includes(next)?next:2;
  try{localStorage.setItem('oc-mini-network-depth',String(normalized));}catch(_){}
  document.dispatchEvent(new CustomEvent('oc:mini-view',{detail:{
    mode:miniMode,depth:normalized,mailLinks:keepMailLinks?'keep':'recent',
  }}));
}
function setPanelMailLinks(value){
  if(typeof OC.setMiniMailLinks==='function'){OC.setMiniMailLinks(value);return;}
  const normalized=value==='recent'?'recent':'keep';
  try{localStorage.setItem('oc-mini-mail-links',normalized);}catch(_){}
  document.dispatchEvent(new CustomEvent('oc:mini-view',{detail:{
    mode:miniMode,depth:miniNetworkDepth,mailLinks:normalized,
  }}));
}
function panelPhysicsParameters(){
  if(typeof OC.telemetryPhysicsParameters==='function'){
    const params=OC.telemetryPhysicsParameters();
    if(!window.OrreryNetworkCore?.workSimilarity)return params;
    return params.concat([
      {key:'SIM',label:'Work similarity',min:0,max:2,step:.01,default:0},
      {key:'SIM_SHOW',label:'Show similarity while dragging',min:0,max:1,step:1,default:0},
      {key:'SIM_MIN',label:'Minimum score',min:0,max:1,step:.01,default:.10},
    ]);
  }
  const core=window.OrreryNetworkCore;
  const defs=core&&core.defaults&&typeof core.defaults==='object'?core.defaults:null;
  return telemetryParameterList(core).map(p=>{
    const key=String(p.key||p.id||p.name||'').trim();
    const defVal=defs&&Number.isFinite(Number(defs[key]))?Number(defs[key]):Number(p.default);
    const min=Number.isFinite(Number(p.min))?Number(p.min):0;
    const max=Number.isFinite(Number(p.max))?Number(p.max):Math.max(100,defVal||100);
    const step=Number.isFinite(Number(p.step))&&Number(p.step)>0?Number(p.step):1;
    return {
      ...p,key,label:String(p.label||key),min,max,step,
      default:Number.isFinite(defVal)?defVal:min,
      multiMachine:p.multiMachine===true,
    };
  }).filter(p=>p.key);
}
function panelHasMultipleMachines(){
  if(typeof OC.hasMultipleTelemetryMachines==='function')return Boolean(OC.hasMultipleTelemetryMachines());
  const fixture=peerFixture();
  const vis=fixture&&(typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():(typeof fixture.visibleSnapshot==='function'?fixture.visibleSnapshot():null));
  if(vis&&Array.isArray(vis.machines))return vis.machines.filter(m=>m&&m.shareable!==false).length>=2;
  return false;
}
function panelFormatPhysicsValue(param,value){
  if(param.key==='SIM_SHOW')return '';
  if(param.key==='SIM'||param.key==='SIM_MIN')return Number(value).toFixed(2);
  if(typeof OC.formatTelemetryParamValue==='function')return OC.formatTelemetryParamValue(param,value);
  const core=window.OrreryNetworkCore;
  if(core&&core.tuning&&typeof core.tuning.format==='function'){
    try{return String(core.tuning.format(param,value));}catch(_){}
  }
  if(core&&typeof core.tuning==='function'){
    try{
      const tuned=core.tuning({[param.key]:{get:()=>value,set:()=>{}}});
      const fmt=tuned&&tuned[param.key]&&tuned[param.key].fmt;
      if(typeof fmt==='function')return String(fmt(Number(value)));
    }catch(_){}
  }
  const stepStr=String(param.step),dot=stepStr.indexOf('.');
  const decimals=dot>=0?Math.min(4,stepStr.length-dot-1):0;
  const num=Number(value);
  const formatted=Number.isFinite(num)?(decimals>0?Number(num.toFixed(decimals)).toString():String(Math.round(num))):String(value);
  return param.unit?`${formatted} ${param.unit}`:formatted;
}
function panelCurrentPhysicsValues(params){
  if(typeof OC.currentTelemetryNetParams==='function')return OC.currentTelemetryNetParams(params);
  return resolveTelemetryNetParams(window.OrreryNetworkCore);
}
function commitPanelPhysicsParam(key,value){
  if(typeof OC.setTelemetryNetParam==='function'){OC.setTelemetryNetParam(key,value);return;}
  const params=panelPhysicsParameters();
  const spec=params.find(item=>item.key===key);
  const num=Number(value);
  if(!Number.isFinite(num))return;
  const clamped=spec?Math.max(spec.min,Math.min(spec.max,num)):num;
  const next={...readStoredTelemetryNetParams(),...panelCurrentPhysicsValues(params),[key]:clamped};
  try{localStorage.setItem(TELEMETRY_NETPARAMS_STORAGE_KEY,JSON.stringify(next));}catch(_){}
  document.dispatchEvent(new CustomEvent('oc:telemetry-netparams',{detail:{params:next,reset:false}}));
}
function resetPanelPhysics(){
  if(typeof OC.resetTelemetryNetParams==='function'){OC.resetTelemetryNetParams();return;}
  try{localStorage.removeItem(TELEMETRY_NETPARAMS_STORAGE_KEY);}catch(_){}
  const defaults=resolveTelemetryNetParams(window.OrreryNetworkCore);
  document.dispatchEvent(new CustomEvent('oc:telemetry-netparams',{detail:{params:defaults,reset:true}}));
  syncTelemetryPhysicsPanel({forceValues:true});
}
function syncTelemetryPhysicsPanel({forceValues=false}={}){
  const host=miniAppearancePanel?.querySelector('#telemetryPhysicsSettings');
  if(!host)return;
  const params=panelPhysicsParameters();
  if(!params.length){
    delete host.dataset.schemaKey;
    if(!host.hidden)host.hidden=true;
    if(host.firstChild)host.replaceChildren();
    if(!window.OrreryNetworkCore)void ensureTelemetryCore();
    return;
  }
  const hidden=miniMode!=='telemetry';
  if(host.hidden!==hidden)host.hidden=hidden;
  const values=panelCurrentPhysicsValues(params);
  const multi=panelHasMultipleMachines();
  const schemaKey=JSON.stringify(params.map(p=>[p.key,p.label,p.min,p.max,p.step,p.multiMachine,p.unit||'']));
  if(host.dataset.schemaKey===schemaKey&&host.querySelector('.telemetry-physics-list')){
    for(const p of params){
      const row=host.querySelector(`.telemetry-physics-param[data-param-key="${CSS.escape(p.key)}"]`);
      if(!row)continue;
      if(p.multiMachine){
        if(row.dataset.multimachineParam!=='1')row.dataset.multimachineParam='1';
      }else if(row.dataset.multimachineParam!==undefined){
        delete row.dataset.multimachineParam;
      }
      const rowHidden=Boolean(p.multiMachine&&!multi||p.key==='SIM_MIN'&&!values.SIM_SHOW);
      if(row.hidden!==rowHidden)row.hidden=rowHidden;
      if(p.key==='SIM_SHOW'){
        row.querySelector('input').checked=!!values.SIM_SHOW;
        continue;
      }
      const input=row.querySelector('input[type="range"]');
      if(!forceValues&&document.activeElement===input)continue;
      const output=row.querySelector('output');
      const value=String(values[p.key]);
      if(input&&input.value!==value)input.value=value;
      const label=panelFormatPhysicsValue(p,values[p.key]);
      if(output&&output.textContent!==label)output.textContent=label;
    }
    return;
  }
  host.dataset.schemaKey=schemaKey;
  const head=document.createElement('div');head.className='mini-appearance-physics-head';
  const title=document.createElement('span');title.className='mini-appearance-section-title';title.textContent='Graph physics';
  const resetBtn=document.createElement('button');resetBtn.type='button';
  resetBtn.id='telemetryPhysicsReset';
  resetBtn.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text';
  resetBtn.textContent='Reset';
  resetBtn.addEventListener('click',resetPanelPhysics);
  head.append(title,resetBtn);
  const help=document.createElement('div');help.className='settings-help mini-appearance-help';
  help.textContent='Tune node spacing and forces for the Planetarium physics graph.';
  const list=document.createElement('div');list.className='telemetry-physics-list';
  for(const p of params){
    const paramRow=document.createElement('div');
    paramRow.className='telemetry-physics-param';
    paramRow.dataset.paramKey=p.key;
    if(p.key==='SIM_MIN')paramRow.hidden=!values.SIM_SHOW;
    if(p.multiMachine){
      paramRow.dataset.multimachineParam='1';
      paramRow.hidden=!multi;
    }
    const pHead=document.createElement('div');pHead.className='telemetry-physics-param-head';
    const inputId='telemetryParam_'+p.key;
    const label=document.createElement('label');label.className='telemetry-physics-param-label';
    label.htmlFor=inputId;label.textContent=p.label;
    const output=document.createElement('output');output.className='settings-value telemetry-physics-param-value';
    output.htmlFor=inputId;output.textContent=panelFormatPhysicsValue(p,values[p.key]);
    pHead.append(label,output);
    const input=document.createElement('input');
    if(p.key==='SIM_SHOW'){
      input.id=inputId;input.type='checkbox';input.checked=!!values.SIM_SHOW;
      input.onchange=()=>commitPanelPhysicsParam(p.key,Number(input.checked));
      pHead.append(input);paramRow.append(pHead);list.appendChild(paramRow);
      continue;
    }
    input.type='range';input.id=inputId;input.className='settings-range telemetry-physics-range';
    input.min=String(p.min);input.max=String(p.max);input.step=String(p.step);
    input.value=String(values[p.key]);
    input.dataset.paramKey=p.key;
    input.setAttribute('aria-label',p.label);
    const commit=()=>{
      const latestParams=panelPhysicsParameters();
      const spec=latestParams.find(item=>item.key===p.key)||p;
      const num=Number(input.value);
      const clamped=Number.isFinite(num)?Math.max(spec.min,Math.min(spec.max,num)):spec.default;
      output.textContent=panelFormatPhysicsValue(spec,clamped);
      commitPanelPhysicsParam(spec.key,clamped);
    };
    input.addEventListener('input',commit);
    input.addEventListener('change',commit);
    paramRow.append(pHead,input);
    list.appendChild(paramRow);
  }
  host.replaceChildren(head,help,list);
}
function syncMiniAppearancePanel(){
  if(!miniAppearancePanel)return;
  const modeOrrery=miniAppearancePanel.querySelector('#miniViewOrrery');
  const modeNetwork=miniAppearancePanel.querySelector('#miniViewNetwork');
  const modeTelemetry=miniAppearancePanel.querySelector('#miniViewTelemetry');
  if(modeOrrery)modeOrrery.checked=miniMode==='orrery';
  if(modeNetwork)modeNetwork.checked=miniMode==='network';
  if(modeTelemetry)modeTelemetry.checked=miniMode==='telemetry';
  const depthSelect=miniAppearancePanel.querySelector('#miniNetworkDepth');
  if(depthSelect)depthSelect.value=String(miniNetworkDepth);
  const mailSelect=miniAppearancePanel.querySelector('#miniMailLinks');
  if(mailSelect)mailSelect.value=keepMailLinks?'keep':'recent';
  syncLineageAppearancePanel();
  for(const el of miniAppearancePanel.querySelectorAll?.('[data-mini-modes]')||[]){
    if(el.id==='telemetryPhysicsSettings')continue;
    const allowed=(el.dataset.miniModes||'').split(',').map(s=>s.trim()).filter(Boolean);
    el.hidden=!allowed.includes(miniMode);
  }
  syncTelemetryPhysicsPanel();
  if(miniMode==='telemetry'&&!telemetryCoreAvailable()){
    void ensureTelemetryCore().then(ok=>{
      if(ok){
        syncMiniAppearancePanel();
        if(miniAppearancePanel?.matches?.(':popover-open'))positionMiniAppearancePanel();
      }
    });
  }
  if(miniAppearancePanel.matches?.(':popover-open'))positionMiniAppearancePanel();
}
function openMiniAppearance(anchor){
  miniAppearanceAnchor=anchor||null;
  if(!miniAppearancePanel)return false;
  syncMiniAppearancePanel();
  if(!miniAppearancePanel.matches(':popover-open'))miniAppearancePanel.showPopover();
  else positionMiniAppearancePanel();
  // A popover does not focus itself; the keyboard has to land on its first visible range.
  const isVisible=el=>!el.hidden&&!el.closest('[hidden]');
  const first=[...miniAppearancePanel.querySelectorAll('input[type="range"]')].find(isVisible)
    ||[...miniAppearancePanel.querySelectorAll('input')].find(isVisible);
  first?.focus({preventScroll:true});
  return true;
}
function closeMiniAppearance(){
  if(miniAppearancePanel?.matches(':popover-open'))miniAppearancePanel.hidePopover();
}
function positionMiniAppearancePanel(){
  const bounds=miniViewport.getBoundingClientRect(),gap=8;
  if(!bounds.width&&!miniAppearanceAnchor?.isConnected){
    if(miniAppearancePanel.matches(':popover-open'))miniAppearancePanel.hidePopover();
    return;
  }
  // The sheet opens from the Goo gear now. Fall back to the graph surface
  // when the gear has gone away (solo pane, tests, older callers).
  const anchor=miniAppearanceAnchor?.isConnected
    ?miniAppearanceAnchor.getBoundingClientRect():bounds;
  // The graph can be hidden by a selected Mail route; the pane still sets the
  // widest sheet that fits.
  const pane=(document.getElementById('mailRail')||miniViewport).getBoundingClientRect();
  const width=Math.min(320,innerWidth-2*gap,Math.max(230,Math.min(pane.width||bounds.width||320,320)));
  const left=Math.min(innerWidth-width-gap,Math.max(gap,anchor.right-width));
  const graphVisible=bounds.width>0&&bounds.height>0;
  let top=anchor.bottom+gap;
  let maxHeight=innerHeight-top-gap;
  if(graphVisible){
    // Keep the graph itself visible above the sheet so slider changes show.
    top=Math.max(top,bounds.bottom+gap);
    maxHeight=innerHeight-top-gap;
    if(maxHeight<160){
      maxHeight=Math.min(360,innerHeight-2*gap);
      top=Math.max(gap,innerHeight-gap-maxHeight);
    }
  }else if(maxHeight<200){
    const wanted=Math.min(360,innerHeight-2*gap);
    top=Math.max(gap,anchor.top-gap-wanted);
    maxHeight=innerHeight-top-gap;
  }
  Object.assign(miniAppearancePanel.style,{width:`${width}px`,left:`${left}px`,
    top:`${top}px`,maxHeight:`${maxHeight}px`});
}
function installMiniAppearance(){
  const ranges=Object.entries(MINI_APPEARANCE_RANGES).map(([field,{label,min,max,step}])=>`
    <div class="mini-appearance-range" data-mini-modes="${MINI_APPEARANCE_MODES[field]}">
      <label for="miniAppearance-${field}">${label}</label>
      <input class="settings-range" id="miniAppearance-${field}" type="range" min="${min}" max="${max}"
        step="${step}" data-appearance="${field}"><output for="miniAppearance-${field}"></output>
    </div>`).join('');
  // Keep the sheet out of the graph subtree: a selected Mail route hides
  // #orrery and would take the popover with it.
  const panelHost=document.getElementById('mailRail')||miniViewport;
  panelHost.insertAdjacentHTML('beforeend',`<section id="miniGraphAppearance" class="mini-graph-appearance"
    popover="auto" role="dialog" aria-label="Mini graph settings">
    <h2>Mini graph</h2>
    <div class="mini-appearance-section" data-mini-section="view">
      <div class="mini-appearance-control" data-mini-modes="orrery,network,telemetry">
        <div class="mini-appearance-label">View</div>
        <div class="settings-choice-row mini-appearance-choices" role="radiogroup" aria-label="Mini graph view mode">
          <label class="settings-choice"><input id="miniViewOrrery" type="radio" name="miniView" value="orrery">Lineage</label>
          <label class="settings-choice"><input id="miniViewNetwork" type="radio" name="miniView" value="network">Focus</label>
          <label class="settings-choice"><input id="miniViewTelemetry" type="radio" name="miniView" value="telemetry">Planetarium</label>
        </div>
      </div>
      <label class="mini-appearance-select-row" for="miniNetworkDepth" data-mini-modes="network,telemetry">
        <span>Network depth</span>
        <select class="settings-select" id="miniNetworkDepth" aria-label="Focus network depth">
          <option value="1">1 hop</option>
          <option value="2" selected>2 hops</option>
          <option value="3">3 hops</option>
        </select>
      </label>
      <label class="mini-appearance-select-row" for="miniMailLinks" data-mini-modes="network,telemetry">
        <span>Mail links</span>
        <select class="settings-select" id="miniMailLinks" aria-label="Mail links">
          <option value="keep" selected>Keep visible</option>
          <option value="recent">Fade after 90 seconds</option>
        </select>
      </label>
    </div>
    <div class="mini-appearance-section" data-mini-section="appearance">
      <div class="mini-appearance-section-title">Appearance</div>
      <label class="mini-appearance-select-row" for="miniLineageShape" data-mini-modes="orrery">
        <span>Parent link shape</span>
        <select class="settings-select" id="miniLineageShape" data-lineage-appearance="shape">
          <option value="curved">Curve (standard)</option>
          <option value="orthogonal">Right angle</option>
          <option value="rounded">Rounded corners</option>
        </select>
      </label>
      <label class="mini-appearance-select-row" for="miniLineageWidthMode" data-mini-modes="orrery">
        <span>Line width mode</span>
        <select class="settings-select" id="miniLineageWidthMode" data-lineage-appearance="widthMode">
          <option value="standard">Standard (scales with zoom)</option>
          <option value="fixed">Fixed screen width</option>
        </select>
      </label>
      <div class="mini-appearance-range" data-mini-modes="orrery">
        <label for="miniLineageWidth">Fixed width</label>
        <input class="settings-range" id="miniLineageWidth" type="range" min="0.5" max="4" step="0.1" data-lineage-appearance="width"><output for="miniLineageWidth"></output>
      </div>
      <div class="mini-appearance-range" data-mini-modes="orrery">
        <label for="miniLineageBackgroundOpacity">Background strength</label>
        <input class="settings-range" id="miniLineageBackgroundOpacity" type="range" min="0" max="100" step="1" data-lineage-appearance="backgroundOpacity"><output for="miniLineageBackgroundOpacity"></output>
      </div>
      ${ranges}
      <label class="settings-toggle-row" data-mini-modes="${MINI_APPEARANCE_MODES.showRoles}"><span>Show role</span><span class="settings-switch">
        <input type="checkbox" data-appearance="showRoles"></span></label>
      <button type="button" class="oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text mini-appearance-reset">Reset to defaults</button>
    </div>
    <div id="telemetryPhysicsSettings" class="mini-appearance-section" data-settings-rows-host="telemetry-physics" data-mini-modes="telemetry" hidden></div>
  </section>`);
  miniAppearancePanel=document.getElementById('miniGraphAppearance');
  miniAppearancePanel.addEventListener('focusin',()=>{miniAppearanceHadFocus=true;});
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&miniAppearancePanel?.matches(':popover-open'))miniAppearanceEscape=true;
  },true);
  miniAppearancePanel.addEventListener('beforetoggle',event=>{
    if(event.newState==='open'){
      syncMiniAppearancePanel();
      positionMiniAppearancePanel();
    }
  });
  miniAppearancePanel.addEventListener('toggle',event=>{
    if(event.newState==='closed'){
      const restore=miniAppearanceEscape&&miniAppearanceHadFocus;
      miniAppearanceEscape=false;miniAppearanceHadFocus=false;
      if(restore&&miniAppearanceAnchor?.isConnected)
        miniAppearanceAnchor.focus({preventScroll:true});
    }
    document.dispatchEvent(new CustomEvent('oc:mini-appearance-open',{detail:{open:event.newState==='open'}}));
  });
  miniAppearancePanel.addEventListener('input',event=>{
    const input=event.target,field=input.dataset?.appearance;
    if(field)applyMiniAppearance({...miniAppearance,[field]:input.type==='checkbox'?input.checked:input.valueAsNumber},true,field);
    const lineageField=input.dataset?.lineageAppearance;
    if(lineageField&&input.type==='range'&&!input.disabled)
      applyLineageAppearance({...lineageAppearance,[lineageField]:input.valueAsNumber},{persist:true});
  });
  miniAppearancePanel.querySelector('#miniViewOrrery')?.addEventListener('change',event=>{
    if(event.target.checked)setPanelMiniMode('orrery');
  });
  miniAppearancePanel.querySelector('#miniViewNetwork')?.addEventListener('change',event=>{
    if(event.target.checked)setPanelMiniMode('network');
  });
  miniAppearancePanel.querySelector('#miniViewTelemetry')?.addEventListener('change',event=>{
    if(event.target.checked)setPanelMiniMode('telemetry');
  });
  miniAppearancePanel.querySelector('#miniNetworkDepth')?.addEventListener('change',event=>{
    setPanelMiniDepth(event.target.value);
  });
  miniAppearancePanel.querySelector('#miniMailLinks')?.addEventListener('change',event=>{
    setPanelMailLinks(event.target.value);
  });
  miniAppearancePanel.addEventListener('change',event=>{
    const input=event.target,field=input.dataset?.lineageAppearance;
    if(field&&input.tagName==='SELECT')
      applyLineageAppearance({...lineageAppearance,[field]:input.value},{persist:true});
  });
  miniAppearancePanel.querySelector('.mini-appearance-reset')?.addEventListener('click',()=>{
    applyMiniAppearance(null,true);
    applyLineageAppearance(null,{persist:true});
  });
  document.addEventListener('oc:prefs-changed',event=>{
    if(event.detail?.keys?.includes(MINI_APPEARANCE_KEY))applyMiniAppearance(readMiniAppearance());
    if(event.detail?.keys?.includes(LINEAGE_APPEARANCE_KEY))applyLineageAppearance(readLineageAppearance());
  });
  window.addEventListener('storage',event=>{
    if(event.key===MINI_APPEARANCE_KEY)applyMiniAppearance(readMiniAppearance());
    if(event.key===LINEAGE_APPEARANCE_KEY||event.key===null)applyLineageAppearance(readLineageAppearance());
  });
  window.addEventListener('resize',()=>{
    if(miniAppearancePanel.matches(':popover-open'))positionMiniAppearancePanel();
  });
  paintMiniAppearance();
  syncMiniAppearancePanel();
}
function setMiniExpanded(next){
  if(miniExpanded===Boolean(next))return;
  miniExpanded=Boolean(next);
  miniViewport.classList.toggle('is-expanded',miniExpanded);
  document.dispatchEvent(new CustomEvent('oc:mini-expanded',
    {detail:{expanded:miniExpanded}}));
  requestAnimationFrame(()=>renderMini({recenter:true}));
}
function closeExpandedIfHidden(){
  if(miniExpanded&&(miniViewport.hidden||miniViewport.offsetParent===null||miniSvg.hasAttribute('hidden')))
    setMiniExpanded(false,{focus:false});
}
function watchMiniExpanded(){
  if(!window.MutationObserver)return;
  miniObserver=new MutationObserver(records=>{
    closeExpandedIfHidden();
    if(records.some(record=>record.target===miniSvg))syncWorkingRingLayer();
  });
  miniObserver.observe(miniViewport,{attributes:true,attributeFilter:['hidden','class','style']});
  miniObserver.observe(miniSvg,{attributes:true,attributeFilter:['hidden']});
  const mail=document.getElementById('mailRail');
  if(mail)miniObserver.observe(mail,{attributes:true,attributeFilter:['hidden','class','style']});
}
document.addEventListener('keydown',event=>{
  if(!miniExpanded||event.key!=='Escape')return;
  // The tour's pointer ring and HERE tag are manual popovers so they can sit
  // over the Mini graph sheet; they are not dialogs and must not swallow Esc.
  if(document.querySelector(':popover-open:not(.flight-ring):not(.flight-here)'))return;
  if(document.getElementById('gooWrap')?.classList.contains('is-open'))return;
  event.preventDefault();
  event.stopImmediatePropagation();
  setMiniExpanded(false);
},true);
document.addEventListener('oc:stage-agent',()=>{if(miniExpanded)setMiniExpanded(false,{focus:false});});
const settingsPopover=document.getElementById('settingsPopover');
settingsPopover?.addEventListener('beforetoggle',event=>{
  if(event.newState==='open'&&miniExpanded)setMiniExpanded(false,{focus:false});
});
function installMiniZoom(){
  // The four keys moved into the Goo menu. The graph keeps pinch, wheel and
  // pan; the menu calls setMiniZoom through the rail surface below.
  miniZoomControls=null;
  let gestureZoom=null;
  miniViewport.addEventListener('wheel',event=>{
    if(miniAppearancePanel?.contains(event.target))return;
    if(miniMode==='telemetry'&&telemetrySim.mounted)return;
    if(!event.ctrlKey&&!event.metaKey){
      if(miniOverflow)miniViewAdjusted=true;
      return;
    }
    event.preventDefault();
    if(gestureZoom!==null)return;
    const units=event.deltaMode===1?16:event.deltaMode===2?miniHeight:1;
    // Chromium sends a pinch as small Ctrl-wheel deltas. Command-wheel also
    // accepts larger deltas from a physical mouse.
    const sensitivity=event.metaKey ? .004 : .01;
    setMiniZoom(miniZoom*Math.exp(-event.deltaY*units*sensitivity),event.clientX,event.clientY);
  },{passive:false});
  miniViewport.addEventListener('gesturestart',event=>{
    if(miniAppearancePanel?.contains(event.target))return;
    event.preventDefault();
    gestureZoom=miniMode==='telemetry'&&telemetrySim.mounted?telemetrySim.view.k:miniZoom;
  },{passive:false});
  miniViewport.addEventListener('gesturechange',event=>{
    if(miniAppearancePanel?.contains(event.target))return;
    event.preventDefault();
    if(gestureZoom===null||!Number.isFinite(event.scale))return;
    const next=gestureZoom*event.scale;
    // Planetarium has its own camera. A resized SVG is undone by the next redraw.
    if(miniMode==='telemetry'&&telemetrySim.mounted)
      zoomTelemetryView(next/telemetrySim.view.k,event.clientX,event.clientY);
    else setMiniZoom(next,event.clientX,event.clientY);
  },{passive:false});
  miniViewport.addEventListener('gestureend',()=>{gestureZoom=null;});
}
function installMiniPan(){
  let drag=null,suppressClick=false;
  miniScroll.addEventListener('pointerdown',event=>{
    if(drag)return;
    suppressClick=false;
    if(miniMode==='telemetry'&&telemetrySim.mounted)return;
    if(!miniOverflow||!event.isPrimary||event.pointerType!=='mouse'||event.button!==0||
      event.target.closest('.mini-agent,.orrery-mail-edge'))return;
    drag={id:event.pointerId,x:event.clientX,y:event.clientY,active:false};
    // Capture the background gesture before it can reach a node or an edge.
    miniScroll.setPointerCapture(event.pointerId);
  });
  function move(event){
    if(!drag||event.pointerId!==drag.id||!miniOverflow)return;
    const dx=event.clientX-drag.x,dy=event.clientY-drag.y;
    if(!drag.active){
      if(dx*dx+dy*dy<16)return;
      drag.active=suppressClick=true;
      miniViewAdjusted=true;
      miniScroll.classList.add('is-panning');
    }
    miniScroll.scrollLeft-=dx;
    miniScroll.scrollTop-=dy;
    drag.x=event.clientX;drag.y=event.clientY;
  }
  function finish(event){
    if(!drag||event.pointerId!==drag.id)return;
    if(event.type==='pointerup')move(event);
    drag=null;
    miniScroll.classList.remove('is-panning');
  }
  miniScroll.addEventListener('pointermove',move);
  for(const type of ['pointerup','pointercancel','lostpointercapture'])miniScroll.addEventListener(type,finish);
  miniScroll.addEventListener('click',event=>{
    if(!suppressClick||!event.detail)return;
    suppressClick=false;
    event.preventDefault();
    event.stopImmediatePropagation();
  },true);
}
// Advance each ring using its previous period before installing the new one.
// Delays use one physical turn even though a CSS iteration spans 100 turns.
const miniRingPhases=new Map();
function updateMiniRingPhase(phases,name,group,now,rate=miniAppearance.workingRingSpeed/100){
  if(!group.classList.contains('is-working')){
    phases.delete(name);
    return;
  }
  const spin=parseFloat(group.style.getPropertyValue('--decode-spin'));
  const durationMs=(Number.isFinite(spin)&&spin>0?spin*1000:2800)/(rate||1);
  const previous=phases.get(name);
  let phase=previous?.phase??0;
  if(previous&&!previous.paused)phase=(phase+Math.max(0,now-previous.time)/previous.durationMs)%1;
  phases.set(name,{phase,time:now,durationMs,paused:rate===0});
  group.style.setProperty('--mini-working-ring-delay',`${-phase*durationMs}ms`);
}
function pruneMiniRingPhases(phases,visible){
  for(const name of phases.keys())if(!visible.has(name))phases.delete(name);
}
/* ── Multi-machine preview Mini Graph rendering (Soft hull + cluster physics) ──
   Active ONLY when OrreryPeerFixture.isEnabled() is true.
   When OFF (including normal Demo mode), this block is completely bypassed. */
function peerFixture(){
  return window.OrreryPeerFixture||null;
}
function peerPreviewEnabled(){
  const fixture=peerFixture();
  return Boolean(fixture&&typeof fixture.isEnabled==='function'&&fixture.isEnabled()&&mailEffects&&mailEffects.peerGraph);
}
function isPeerNarrowViewport(){
  if(miniViewport&&miniViewport.dataset.peerPhone==='1')return true;
  if(window.matchMedia&&window.matchMedia('(max-width: 760px)').matches)return true;
  return Boolean(window.innerWidth>0&&window.innerWidth<=760);
}
function clearPeerMiniState(){
  miniSvg.classList.remove('peer-preview-graph');
  delete miniSvg.dataset.peerCloudStyle;
  delete miniSvg.dataset.peerGraphMode;
  delete miniSvg.dataset.peerViewport;
  peerSelectedPartyKey='';
  peerLastLayout=null;
  peerEdgeSubjects.clear();
}
function resetPeerDeliveryTracking(){
  peerSeenDeliveredIds=null;
  peerConnectedMachines=null;
  peerMachinesWithHistory=null;
  peerSeenIdsByMachine=null;
  peerMaxTsByMachine=null;
  peerPageStartedAt=Math.floor(Date.now()/1000)*1000;
}
function activatePeerAgent(agent,machine){
  const fixture=peerFixture();
  const key=agent.party_key||(fixture?fixture.partyKey(agent):'');
  peerSelectedPartyKey=key;
  syncPeerSelection();
  document.dispatchEvent(new CustomEvent('oc:peer-graph-select',{
    detail:{
      party:agent.party||null,
      party_key:key,
      agent,
      machine:machine||null,
      isLocal:Boolean(agent.isLocal),
    },
  }));
  if(planetarium&&planetarium.classList.contains('on'))closePlanetarium();
  if(miniExpanded)setMiniExpanded(false,{focus:false});
  if(agent.isLocal===false){
    if(OC.peer&&typeof OC.peer.openRemoteAgentTab==='function'){
      OC.peer.openRemoteAgentTab(agent,machine);
    }else if(OC.peer&&typeof OC.peer.openMailForParty==='function'){
      OC.peer.openMailForParty(agent);
    }
    return;
  }
  const hasLiveLocal=liveAgents.some(a=>a&&a.name===agent.name);
  if(hasLiveLocal&&!agent.synthetic){
    document.dispatchEvent(new CustomEvent('oc:filter-agent',{detail:{agent:agent.name}}));
    OC.jumpToAgent(agent.name);
  }else if(OC.peer&&typeof OC.peer.openMailForParty==='function'){
    OC.peer.openMailForParty(agent);
  }else{
    document.dispatchEvent(new CustomEvent('oc:filter-agent',{detail:{agent:agent.name,party:agent}}));
  }
}
function collectPeerLocalContext({useNetworkSubset=false,includeLinks=true}={}){
  const baseLive=liveAgents.length
    ?liveAgents
    :(OC.agents?(OC.agents()||[]).filter(agent=>agent&&agent.running!==false):[]);
  const agents=new Map(baseLive.filter(agent=>agent&&agent.name).map(agent=>[agent.name,agent]));
  const visibleActions=[];
  const localKeyFn=mailEffects&&mailEffects.peerGraph&&mailEffects.peerGraph.localPartyKey;
  for(const agent of (OC.graphPendingAgents?OC.graphPendingAgents():[])){
    if(!agent||!agent.name)continue;
    if(!agents.has(agent.name))agents.set(agent.name,agent);
    const lKey=localKeyFn?localKeyFn(agent.name):'';
    if(miniMotion.nodes.has(agent.name)||(lKey&&miniMotion.nodes.has(lKey))){
      visibleActions.push(agent.name);
    }
  }
  const all=[...agents.values()];
  if(!all.length)return null;
  let visible=all;
  if(useNetworkSubset){
    const subset=telemetryNetworkSubset(all,miniFocusName,miniNetworkDepth);
    if(subset){
      for(const name of visibleActions){
        if(!subset.distances.has(name)&&subset.byName.has(name))subset.distances.set(name,miniNetworkDepth+1);
      }
      visible=[...subset.distances.keys()].map(name=>subset.byName.get(name)).filter(Boolean);
    }
  }
  if(!visible.length)return null;
  if(!includeLinks)return {agents:visible,focusName:miniFocusName||''};
  const visibleByName=new Map(visible.map(agent=>[agent.name,agent]));
  const spawnEdges=[];
  const seenSpawn=new Set();
  for(const agent of visible){
    const parent=parentNameOf(agent);
    if(!parent||parent===agent.name||!visibleByName.has(parent))continue;
    const pk=pairKey(parent,agent.name);
    if(seenSpawn.has(pk))continue;
    seenSpawn.add(pk);
    spawnEdges.push({parent,child:agent.name});
  }
  const now=Date.now();
  const mailByPair=new Map();
  if(keepMailLinks){
    historyPairs.forEach(({a,b,count})=>{
      if(!visibleByName.has(a)||!visibleByName.has(b)||a===b)return;
      const pk=pairKey(a,b);
      const subjectInfo=latestEdgeSubjects.get(pk);
      mailByPair.set(pk,{
        a,b,count:count||1,
        latestTs:subjectInfo?.ts||0,
        latestSubject:subjectInfo?.subject||'',
        live:false,
      });
    });
  }
  commPairs.forEach(pair=>{
    if(now-pair.ts>=MAIL_EDGE_LIFETIME)return;
    if(!visibleByName.has(pair.a)||!visibleByName.has(pair.b)||pair.a===pair.b)return;
    const pk=pairKey(pair.a,pair.b);
    const subjectInfo=latestEdgeSubjects.get(pk);
    const existing=mailByPair.get(pk);
    if(existing){
      existing.live=true;
      if(pair.ts>=existing.latestTs)existing.latestTs=pair.ts;
      if(subjectInfo?.subject)existing.latestSubject=subjectInfo.subject;
    }else{
      mailByPair.set(pk,{
        a:pair.a,b:pair.b,count:1,
        latestTs:pair.ts,
        latestSubject:subjectInfo?.subject||'',
        live:true,
      });
    }
  });
  return {
    agents:visible,
    spawnEdges,
    mailEdges:[...mailByPair.values()],
    focusName:miniFocusName||'',
  };
}
function syncPeerSelection(){
  miniSvg.querySelectorAll('.mini-selection-ring,.mini-active-dot').forEach(el=>el.remove());
  miniSvg.querySelectorAll('.is-peer-selected').forEach(el=>{
    el.classList.remove('is-peer-selected');
    if(el.hasAttribute&&el.hasAttribute('data-peer-remote'))el.classList.remove('selnode');
  });
  const activeName=OC.activeAgent&&OC.activeAgent();
  const activeGroup=resolveActiveGraphGroup(miniMotion,activeName);
  let selectedGroup=null;
  if(peerSelectedPartyKey){
    selectedGroup=miniMotion.nodes.get(peerSelectedPartyKey)||null;
    if(!selectedGroup){
      for(const node of miniMotion.nodes.values()){
        if(node&&node.getAttribute&&node.getAttribute('data-party-key')===peerSelectedPartyKey){
          selectedGroup=node;
          break;
        }
      }
    }
  }
  if(selectedGroup){
    selectedGroup.classList.add('is-peer-selected');
    if(selectedGroup.classList.contains('node'))selectedGroup.classList.add('selnode');
    if(!activeName){
      appendMiniSelectionMarkers(selectedGroup,{ring:true,dot:false});
    }
  }
  if(activeGroup){
    appendMiniSelectionMarkers(activeGroup,{ring:true,dot:false});
  }
}
function matchesRemoteStage(agent,name){
  return agent?.qualified_name===name||[agent?.peer_label,agent?.machine_slug]
    .some(label=>label&&`${agent.name}@${label}`===name);
}
function peerGraphFocus(agents){
  const active=miniFocusName&&agents.find(agent=>agent&&
    (agent.isLocal?agent.name===miniFocusName:matchesRemoteStage(agent,miniFocusName)));
  return active||(peerSelectedPartyKey&&agents.find(agent=>agent?.party_key===peerSelectedPartyKey));
}
function measurePeerCaptions(agents,collidingNames,prefs,font,fontScale,compact){
  const widths=new Map();
  if(!miniCaptionMeasure)return widths;
  const fixture=peerFixture();
  for(const agent of agents){
    const labelInfo=fixture&&typeof fixture.formatRecipientLabel==='function'
      ?fixture.formatRecipientLabel(agent,{agents,localBadge:prefs.localBadge})
      :null;
    const prefix=(labelInfo&&labelInfo.showMachine&&collidingNames.has(agent.name)&&labelInfo.glyph)?`${labelInfo.glyph} `:'';
    miniCaptionMeasure.font=`600 ${miniAppearance.nameSize*fontScale}px ${font}`;
    let width=miniCaptionMeasure.measureText(prefix+(agent.name||'')).width;
    if(miniAppearance.showRoles){
      const sub=(agent.isLocal===false&&agent.synthetic===false&&typeof agent.work_disp==='string'&&agent.work_disp.trim())
        ||roleOf(agent);
      if(sub){
        miniCaptionMeasure.font=`400 ${7.5*fontScale*miniAppearance.roleSize/100}px ${font}`;
        width=Math.max(width,miniCaptionMeasure.measureText(sub).width);
      }
    }
    const maxW=(compact?78:92)*fontScale;
    widths.set(agent.party_key,Math.min(maxW,Math.max(46,Math.ceil(width)+4)));
  }
  return widths;
}
let peerCloudDefSeq=0;
function makePeerCloudBlurFilter(defs,id,bbox,stdDeviation,pad){
  const filter=svgEl('filter',{
    id,
    filterUnits:'userSpaceOnUse',
    x:(bbox.left-pad).toFixed(1),
    y:(bbox.top-pad).toFixed(1),
    width:(bbox.width+pad*2).toFixed(1),
    height:(bbox.height+pad*2).toFixed(1),
    'color-interpolation-filters':'sRGB',
  });
  filter.appendChild(svgEl('feGaussianBlur',{
    in:'SourceGraphic',
    stdDeviation:Number(stdDeviation).toFixed(2),
  }));
  defs.appendChild(filter);
  return id;
}
const PEER_TONE_COLORS=Object.freeze({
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
function resolvePeerMachineStyleColor(machine,agent=null,toneToken=''){
  const explicitRaw=safePeerCssColor((machine&&machine.color)||(agent&&agent.machine_color)||'');
  const explicitParsed=parsePeerHexColor(explicitRaw);
  const fallbackHex=PEER_TONE_COLORS[toneToken]||'';
  const parsed=explicitParsed||parsePeerHexColor(fallbackHex);
  const isExplicit=Boolean(explicitRaw);
  const hex=explicitParsed?explicitParsed.hex:(explicitRaw||fallbackHex);
  return {
    isExplicit,
    hasInlineOverride:isExplicit||toneToken==='peer-c'||toneToken==='peer-d',
    hex,
    parsed,
  };
}
function peerInkFromParsed(parsed,isLight){
  const r=isLight?Math.max(12,Math.round(parsed.r*0.58)):parsed.r;
  const g=isLight?Math.max(12,Math.round(parsed.g*0.58)):parsed.g;
  const b=isLight?Math.max(12,Math.round(parsed.b*0.58)):parsed.b;
  const hex=isLight
    ?`#${r.toString(16).padStart(2,'0')}${g.toString(16).padStart(2,'0')}${b.toString(16).padStart(2,'0')}`
    :parsed.hex;
  return {r,g,b,hex};
}
function applyPeerColorVars(el,colorSpec,{includeRingVars=false}={}){
  if(!el||!el.style||typeof el.style.setProperty!=='function'||!colorSpec||!colorSpec.hasInlineOverride)return;
  const {hex,parsed}=colorSpec;
  if(parsed){
    const isLight=typeof document!=='undefined'&&document.documentElement?.dataset?.colorTheme==='light';
    const ink=peerInkFromParsed(parsed,isLight);
    const rgbSpace=`${parsed.r} ${parsed.g} ${parsed.b}`;
    const inkSpace=`${ink.r} ${ink.g} ${ink.b}`;
    el.style.setProperty('--peer-cloud-rgb',rgbSpace);
    el.style.setProperty('--peer-cloud-ink-rgb',inkSpace);
    el.style.setProperty('--cloud-rgb',`${parsed.r},${parsed.g},${parsed.b}`);
    el.style.setProperty('--cloud-ink',ink.hex);
    if(includeRingVars){
      el.style.setProperty('--peer-tone-color',hex);
      el.style.setProperty('--peer-ring-color',hex);
    }
  }else if(hex){
    el.style.setProperty('--cloud-ink',hex);
    if(includeRingVars){
      el.style.setProperty('--peer-tone-color',hex);
      el.style.setProperty('--peer-ring-color',hex);
    }
  }
}
function drawPeerCloud(layer,cloud,machineStats,defs=null,large=false){
  const stats=machineStats&&machineStats.get(cloud.machineId);
  const count=stats?stats.visibleAgentCount:cloud.nodeKeys.length;
  const cloudStyle='soft-hull';
  const colorSpec=resolvePeerMachineStyleColor(cloud.machine||{color:cloud.color},null,cloud.toneToken);
  const group=svgEl('g',{
    class:`peer-cloud peer-cloud--${cloudStyle} peer-pattern-${cloud.patternId} peer-tone-${cloud.toneToken}`,
    role:'group',
    'data-machine-id':cloud.machineId,
    'data-machine-name':cloud.machineName,
    'data-cloud-style':cloudStyle,
    'data-pattern-id':cloud.patternId,
    'data-tone-token':cloud.toneToken,
    'data-local':cloud.isLocal?'1':'0',
    'aria-label':`${cloud.machineName}, ${cloud.isLocal?'this machine':'remote machine'}`+
      `${cloud.statusHint?`, ${cloud.statusHint}`:''}, ${count} visible agents`,
  });
  applyPeerColorVars(group,colorSpec);
  const smoothAttrs={'shape-rendering':'geometricPrecision'};
  const scale=large?1.45:1;
  const activeDefs=defs||group;
  const defPrefix=`peer-cloud-${++peerCloudDefSeq}`;
  const toneCls=`peer-tone-${cloud.toneToken}`;
  // Soft Nebula only (borderless metaball silhouette + 2-layer radial gradient + Gaussian feather)
  const bx=cloud.bbox.left,by=cloud.bbox.top;
  const bw=Math.max(1,cloud.bbox.width),bh=Math.max(1,cloud.bbox.height);
  const cxRatio=Math.max(0.32,Math.min(0.68,(cloud.centroid.x-bx)/bw)).toFixed(3);
  const cyRatio=Math.max(0.32,Math.min(0.68,(cloud.centroid.y-by)/bh)).toFixed(3);
  const veilFilterId=makePeerCloudBlurFilter(activeDefs,`${defPrefix}-nebula-veil-blur`,cloud.bbox,6.5*scale,56*scale);
  const coreFilterId=makePeerCloudBlurFilter(activeDefs,`${defPrefix}-nebula-core-blur`,cloud.bbox,4.0*scale,44*scale);

  const veilGradId=`${defPrefix}-nebula-veil-grad`;
  const veilGrad=svgEl('radialGradient',{
    id:veilGradId,
    class:`peer-cloud-def peer-cloud-def--soft-hull ${toneCls}`,
    gradientUnits:'objectBoundingBox',
    cx:cxRatio,cy:cyRatio,fx:cxRatio,fy:cyRatio,r:'0.72',
  });
  applyPeerColorVars(veilGrad,colorSpec);
  for(const [offset,cls] of [
    ['0%','peer-nebula-veil-0'],
    ['38%','peer-nebula-veil-1'],
    ['72%','peer-nebula-veil-2'],
    ['100%','peer-nebula-veil-3'],
  ]){
    veilGrad.appendChild(svgEl('stop',{offset,class:cls}));
  }
  activeDefs.appendChild(veilGrad);

  const coreGradId=`${defPrefix}-nebula-core-grad`;
  const coreGrad=svgEl('radialGradient',{
    id:coreGradId,
    class:`peer-cloud-def peer-cloud-def--soft-hull ${toneCls}`,
    gradientUnits:'objectBoundingBox',
    cx:cxRatio,cy:cyRatio,fx:cxRatio,fy:cyRatio,r:'0.56',
  });
  applyPeerColorVars(coreGrad,colorSpec);
  for(const [offset,cls] of [
    ['0%','peer-nebula-core-0'],
    ['26%','peer-nebula-core-1'],
    ['52%','peer-nebula-core-2'],
    ['76%','peer-nebula-core-3'],
    ['100%','peer-nebula-core-4'],
  ]){
    coreGrad.appendChild(svgEl('stop',{offset,class:cls}));
  }
  activeDefs.appendChild(coreGrad);

  group.appendChild(svgEl('path',{
    class:'peer-cloud-nebula-veil',
    d:cloud.pathD,
    fill:`url(#${veilGradId})`,
    stroke:'none',
    filter:`url(#${veilFilterId})`,
    ...smoothAttrs,
  }));
  group.appendChild(svgEl('path',{
    class:'peer-cloud-nebula-core',
    d:cloud.pathD,
    fill:`url(#${coreGradId})`,
    stroke:'none',
    filter:`url(#${coreFilterId})`,
    ...smoothAttrs,
  }));
  layer.appendChild(group);
  return group;
}
function drawPeerCloudLabel(layer,cloud){
  if(!cloud.label)return null;
  const {x,y,width,height,text,statusHint,ariaLabel}=cloud.label;
  const cloudStyle='soft-hull';
  const isSoftHull=true;
  const colorSpec=resolvePeerMachineStyleColor(cloud.machine||{color:cloud.color},null,cloud.toneToken);
  const group=svgEl('g',{
    class:`peer-cloud-label peer-cloud-label--${cloudStyle}`+
      ` peer-pattern-${cloud.patternId} peer-tone-${cloud.toneToken}`+
      (statusHint?' is-degraded':''),
    role:'img',
    'data-machine-id':cloud.machineId,
    'data-machine-name':cloud.machineName,
    'data-cloud-style':cloudStyle,
    'aria-label':ariaLabel,
  });
  applyPeerColorVars(group,colorSpec);
  const title=svgEl('title');
  title.textContent=ariaLabel;
  group.appendChild(title);
  group.appendChild(svgEl('rect',{
    class:'peer-cloud-label-pill',
    x,y,width,height,rx:height/2,ry:height/2,
  }));
  const isEmoji=Boolean(cloud.isEmoji||cloud.emoji||cloud.glyphId==='emoji'||cloud.machine?.emoji||cloud.machine?.glyph_id==='emoji');
  const emojiText=isEmoji?String(cloud.emoji||cloud.machine?.emoji||cloud.glyph||'').trim():'';
  if(isEmoji&&emojiText){
    const emojiWidth=13;
    const centerX=x+width/2-(statusHint?4:0);
    const nameTextStr=String(cloud.machineName||'').trim()||text.slice(emojiText.length).trim();
    const isLight=typeof document!=='undefined'&&document.documentElement?.dataset?.colorTheme==='light';
    const fallbackColor=PEER_TONE_COLORS[cloud.toneToken]||'#68b6d6';
    const resolvedGlyphFill=colorSpec.parsed
      ?peerInkFromParsed(colorSpec.parsed,isLight).hex
      :(colorSpec.hex||fallbackColor);
    const fallbackRgb=colorSpec.parsed
      ?`${colorSpec.parsed.r} ${colorSpec.parsed.g} ${colorSpec.parsed.b}`
      :'104 182 214';
    const emojiEl=svgEl('text',{
      class:'peer-cloud-label-glyph peer-cloud-label-emoji',
      x:x+10,
      y:y+height/2+0.5,
      'text-anchor':'middle',
      'dominant-baseline':'central',
      'font-size':'10',
      fill:resolvedGlyphFill,
      'aria-hidden':'true',
    });
    emojiEl.style?.setProperty?.('font-family',"'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', sans-serif");
    emojiEl.style?.setProperty?.(
      'fill',
      colorSpec.hasInlineOverride
        ?resolvedGlyphFill
        :`var(--cloud-ink,rgb(var(--peer-cloud-ink-rgb,${fallbackRgb})))`,
    );
    emojiEl.textContent=emojiText;
    const labelText=svgEl('text',{
      class:'peer-cloud-label-text',
      x:centerX+emojiWidth/2-1,
      y:y+height/2+0.5,
      'text-anchor':'middle',
      'dominant-baseline':'central',
    });
    labelText.textContent=nameTextStr;
    group.append(emojiEl,labelText);
  }else{
    const labelText=svgEl('text',{
      class:'peer-cloud-label-text',
      x:x+width/2-(statusHint?4:0),
      y:y+height/2+0.5,
      'text-anchor':'middle',
      'dominant-baseline':'central',
    });
    if(isSoftHull&&cloud.glyph&&text.startsWith(cloud.glyph)){
      const glyphSpan=svgEl('tspan',{class:'peer-cloud-label-glyph'});
      glyphSpan.textContent=cloud.glyph;
      const nameSpan=svgEl('tspan',{class:'peer-cloud-label-name'});
      nameSpan.textContent=text.slice(cloud.glyph.length);
      labelText.append(glyphSpan,nameSpan);
    }else{
      labelText.textContent=text;
    }
    group.appendChild(labelText);
  }
  if(statusHint){
    const badge=svgEl('text',{
      class:'peer-cloud-label-status',
      x:x+width-8,
      y:y+height/2+0.5,
      'text-anchor':'middle',
      'dominant-baseline':'central',
      'aria-hidden':'true',
    });
    badge.textContent='!';
    group.appendChild(badge);
  }
  layer.appendChild(group);
  return group;
}
function drawPeerMailEdge(layer,edge,fromNode,toNode,positions,dimensions,large,peerLayout=null){
  const agentA=fromNode.agent,agentB=toNode.agent;
  const radius=large?30:miniEdgeRadius(dimensions);
  const d=clipMiniSegment(fromNode,toNode,positions,radius);
  const isSpawn=Boolean(edge.isSpawn);
  const isLocalOnly=Boolean(edge.isLocalOnly);
  const coreClass=isSpawn
    ?('orrery-spawn-edge peer-mail-edge'+(edge.live?' mail-live':''))
    :((edge.live?'orrery-comm-edge':'orrery-history-edge')+' peer-mail-edge'+
      (edge.crossMachine?' is-cross-machine':'')+(edge.live?' mail-live':''));
  const pathAttrs={
    class:coreClass,
    d,
    'data-a':edge.a,
    'data-b':edge.b,
  };
  if(isSpawn){
    pathAttrs['data-parent']=edge.parentName||agentA.name;
    pathAttrs['data-child']=edge.childName||agentB.name;
  }
  const path=svgEl('path',pathAttrs);
  const label=isSpawn&&!edge.count
    ?(isLocalOnly
      ?`Spawn link between ${agentA.name} and ${agentB.name}. Show mail between ${agentA.name} and ${agentB.name}`
      :`Spawn link between ${agentA.name} and ${agentB.name} (${agentA.machine_name})`)
    :(isLocalOnly
      ?`Show mail between ${agentA.name} and ${agentB.name}`
      :`Show ${edge.count===1?'1 delivered Mail message':`${edge.count} delivered Mail messages`} between ${agentA.name} (${agentA.machine_name}) and ${agentB.name} (${agentB.machine_name})`);
  const edgeKind=isSpawn?'spawn':(isLocalOnly?'local-mail':'peer-mail');
  const group=svgEl('g',{
    class:'orrery-mail-edge peer-mail-edge-group'+
      (edge.crossMachine?' is-cross-machine':'')+
      (isSpawn?' peer-local-spawn-edge':'')+
      (isLocalOnly&&!isSpawn?' peer-local-mail-edge':''),
    role:'button',tabindex:'0',
    'aria-label':label,
    'aria-controls':'mail',
    'data-edge-from':agentA.name,
    'data-edge-to':agentB.name,
    'data-edge-from-key':edge.a,
    'data-edge-to-key':edge.b,
    'data-edge-count':String(edge.count||0),
    'data-cross-machine':edge.crossMachine?'1':'0',
    'data-local-edge':isLocalOnly?'1':'0',
    'data-edge-kind':edgeKind,
    'data-edge-key':`peer:${edge.key}`,
  });
  if(edge.count)setMiniEdgeVolume(group,edge.count);
  path.classList.add('orrery-mail-edge-core');
  highlightMiniEdge(group,miniHoveredAgent||miniFocusedAgent);
  const halo=svgEl('path',{class:'orrery-mail-edge-halo',d,'aria-hidden':'true'});
  const hit=svgEl('path',{class:'orrery-mail-edge-hit',d});
  group.append(halo,path,hit);
  const activate=()=>{
    if(isLocalOnly){
      document.dispatchEvent(new CustomEvent('oc:filter-mail-pair',{
        detail:{a:agentA.name,b:agentB.name},
      }));
      return;
    }
    if(edge.remapped&&Array.isArray(edge.origPairs)&&edge.origPairs.length>1){
      const remote=agentA.isLocal===false?agentA:(agentB.isLocal===false?agentB:null);
      if(remote&&OC.peer&&typeof OC.peer.openMailForParty==='function'){
        OC.peer.openMailForParty(remote);
      }
      document.dispatchEvent(new CustomEvent('oc:peer-graph-select',{
        detail:{edge,aParty:agentA,bParty:agentB},
      }));
      return;
    }
    const orig=edge.remapped&&Array.isArray(edge.origPairs)&&edge.origPairs.length===1?edge.origPairs[0]:null;
    const filterDetail=orig
      ?{a:orig.aParty?.name||agentA.name,b:orig.bParty?.name||agentB.name,
        aParty:orig.aParty||agentA,bParty:orig.bParty||agentB,aKey:orig.aKey,bKey:orig.bKey}
      :{a:agentA.name,b:agentB.name,aParty:agentA,bParty:agentB,aKey:edge.a,bKey:edge.b};
    document.dispatchEvent(new CustomEvent('oc:filter-mail-pair',{detail:filterDetail}));
    document.dispatchEvent(new CustomEvent('oc:peer-graph-select',{
      detail:{edge,aParty:agentA,bParty:agentB},
    }));
  };
  group.addEventListener('click',activate);
  group.addEventListener('keydown',event=>{
    if(event.key!=='Enter'&&event.key!==' ')return;
    event.preventDefault();event.stopPropagation();activate();
  });
  layer.appendChild(group);
  return group;
}
function safePeerCssColor(value){
  if(typeof value!=='string')return '';
  const trimmed=value.trim();
  if(!trimmed||trimmed.length>64)return '';
  if(/[;{}<>]/.test(trimmed)||/url\s*\(/i.test(trimmed))return '';
  return trimmed;
}
function stripAgentMachineSuffix(name){
  return String(name||'').replace(/@[^@\s]+$/,'').trim();
}
function hasSharedPeerPortraitHelper(){
  return Boolean(OC&&(typeof OC.portraitUrlForParty==='function'||typeof OC.remotePortraitUrl==='function'));
}
function resolveAgentPortraitUrl(agent,machine=null,{v=4,style='pixel',hi=false}={}){
  const raw=agent?._agent||agent||{};
  const baseName=stripAgentMachineSuffix(agent?.displayName||raw.name||agent?.name||'');
  if(!baseName)return '';
  if(OC&&typeof OC.portraitUrlForParty==='function'){
    return OC.portraitUrlForParty(raw,machine,{v,style,hi});
  }
  const isRemote=Boolean(agent?.isRemote||raw.isLocal===false);
  if(isRemote&&OC&&typeof OC.remotePortraitUrl==='function'){
    const peerSlug=(machine&&(machine.peer_label||machine.slug||machine.name||machine.id||machine.mail_instance_id))||
      raw.peer_label||raw.machine_slug||raw.machine_name||raw.machine_id||raw.mail_instance_id||'';
    const relay=OC.remotePortraitUrl(peerSlug,baseName,{v,style,hi});
    if(relay)return relay;
  }
  return '/telemetry/portrait?v='+encodeURIComponent(String(v))+(style?'&style='+encodeURIComponent(String(style)):'')+'&name='+encodeURIComponent(baseName)+(hi?'&hi=1':'');
}
function resolveAgentPortraitFallbackUrl(agent,machine=null,{v=4,style='pixel',hi=false}={}){
  const raw=agent?._agent||agent||{};
  const baseName=stripAgentMachineSuffix(agent?.displayName||raw.name||agent?.name||'');
  if(!baseName)return '';
  const isRemote=Boolean(agent?.isRemote||raw.isLocal===false||(machine&&machine.isLocal===false));
  if(!isRemote)return '';
  if(OC&&typeof OC.portraitFallbackUrlForParty==='function'){
    const fb=OC.portraitFallbackUrlForParty(raw,machine,{v,style,hi});
    if(fb)return fb;
  }
  if(OC&&typeof OC.localPortraitUrl==='function'){
    return OC.localPortraitUrl(baseName,{v,style,hi});
  }
  return '/telemetry/portrait?v='+encodeURIComponent(String(v))+(style?'&style='+encodeURIComponent(String(style)):'')+'&name='+encodeURIComponent(baseName)+(hi?'&hi=1':'');
}
function bindSvgPortrait(image,primaryUrl,fallbackUrl=''){
  if(!image)return;
  if(OC&&typeof OC.applyPortraitSource==='function'){
    OC.applyPortraitSource(image,primaryUrl,fallbackUrl,{svg:true});
    return;
  }
  const hideSvg=()=>{
    image.classList?.add?.('failed');
    if(image.style)image.style.display='none';
    image.setAttribute?.('display','none');
    image.removeAttribute?.('href');
    image.removeAttribute?.('xlink:href');
    image.removeAttributeNS?.('http://www.w3.org/1999/xlink','href');
  };
  const primary=String(primaryUrl||'');
  const rawFallback=String(fallbackUrl||'');
  const effectivePrimary=primary||rawFallback;
  const effectiveFallback=(primary&&rawFallback&&primary!==rawFallback)?rawFallback:'';
  if(!effectivePrimary){
    hideSvg();
    return;
  }
  const prevPrimary=image.getAttribute?.('data-portrait-primary')||image.dataset?.portraitPrimary||'';
  const prevFallback=image.getAttribute?.('data-portrait-fallback')||image.dataset?.portraitFallback||'';
  const changed=prevPrimary!==effectivePrimary||prevFallback!==effectiveFallback;
  if(!image._portraitErrorBound){
    image._portraitErrorBound=true;
    image.addEventListener?.('error',()=>{
      const fb=image.getAttribute?.('data-portrait-fallback')||image.dataset?.portraitFallback||'';
      const used=(image.getAttribute?.('data-portrait-fallback-used')||image.dataset?.portraitFallbackUsed)==='1';
      const cur=image.getAttribute?.('href')||'';
      if(fb&&!used&&cur!==fb){
        image.setAttribute?.('data-portrait-fallback-used','1');
        image.classList?.remove?.('failed');
        if(image.style)image.style.display='';
        image.removeAttribute?.('display');
        image.setAttribute?.('href',fb);
        image.removeAttribute?.('xlink:href');
        return;
      }
      hideSvg();
    });
  }
  if(changed){
    image.setAttribute?.('data-portrait-primary',effectivePrimary);
    if(effectiveFallback)image.setAttribute?.('data-portrait-fallback',effectiveFallback);
    else image.removeAttribute?.('data-portrait-fallback');
    image.setAttribute?.('data-portrait-fallback-used','0');
    image.classList?.remove?.('failed');
    if(image.style)image.style.display='';
    image.removeAttribute?.('display');
    image.setAttribute?.('href',effectivePrimary);
    image.removeAttribute?.('xlink:href');
  }
}
function resolveMultiMachineLocalColorSpec(machine=null){
  const ocStyle=OC&&OC.peer&&typeof OC.peer.localMachineStyle==='function'?OC.peer.localMachineStyle():null;
  if(ocStyle&&typeof ocStyle.active==='boolean'){
    if(!ocStyle.active)return null;
    return parsePeerHexColor(ocStyle.color?.hex||ocStyle.color||'');
  }
  const fixture=peerFixture();
  const snap=fixture&&(typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():(typeof fixture.visibleSnapshot==='function'?fixture.visibleSnapshot():null));
  const machines=Array.isArray(snap?.machines)?snap.machines.filter(m=>m&&m.shareable!==false):[];
  if(machines.length<2)return null;
  const localM=machine||(machines.find(m=>m&&m.isLocal)||null);
  return parsePeerHexColor(localM?.color||'');
}
function applyLocalMultiMachineAttrs(group,machine=null){
  const parsed=resolveMultiMachineLocalColorSpec(machine);
  if(!group||!parsed)return false;
  group.setAttribute('data-multimachine-local','1');
  if(group.style&&typeof group.style.setProperty==='function'){
    const rgbComma=`${parsed.r}, ${parsed.g}, ${parsed.b}`;
    group.style.setProperty('--machine-color',parsed.hex);
    group.style.setProperty('--machine-rgb',rgbComma);
    group.style.setProperty('--peer-ring-color',parsed.hex);
    group.style.setProperty('--peer-tone-color',parsed.hex);
    group.style.setProperty('--local-machine-color',parsed.hex);
    group.style.setProperty('--local-machine-rgb',rgbComma);
    applyPeerColorVars(group,{isExplicit:true,hasInlineOverride:true,hex:parsed.hex,parsed},{includeRingVars:true});
  }
  return true;
}
function graphContextPercent(agent){
  // The roster also handles legacy token counts and dsh pressure above 100%.
  const normalize=window.OrreryPeerAgents?.contextPercentFor;
  if(normalize)return normalize(agent)??undefined;
  // The graph can render before peer_agents.js loads.
  const used=agent.ctx_used;
  return Number.isFinite(used)&&used>=0&&used<=100?Math.round(used):undefined;
}
function peerContextLabel(agent){
  const used=graphContextPercent(agent);
  return used===undefined?'':`ctx ${used}%`;
}
function drawPeerMiniAgent(target,defs,node,dimensions,prefs,allAgents,collidingNames,large=false,index=0,idPrefix=large?'peer-planet':'peer-mini'){
  const {agent,machine,x,y}=node;
  const fixture=peerFixture();
  const isRemote=agent.isLocal===false;
  const isLiveLocal=!isRemote&&agent.synthetic===false;
  const isLiveRemote=isRemote&&agent.synthetic===false;
  const isLiveAgent=isLiveLocal||isLiveRemote;
  const toneToken=(machine&&machine.tone_token)||(isRemote?'peer-a':'local');
  const action=isLiveLocal&&OC.pendingAgentAction?OC.pendingAgentAction(agent.name):'';
  const workDisp=isLiveRemote&&typeof agent.work_disp==='string'?agent.work_disp.trim():'';
  const presenceUnknown=agent.presence_observed===false||agent.act_state==='unknown';
  const isOffline=agent.running===false;
  const machineOffline=Boolean(isRemote&&machine&&machine.connection&&
    ['offline','unreachable','stale'].includes(String(machine.connection.state||'').toLowerCase()));
  const presenceMuted=presenceUnknown||(isRemote&&isOffline)||machineOffline;
  const confirmStatus=isRemote&&agent.address_confirmation&&agent.address_confirmation.status
    ?String(agent.address_confirmation.status):'';
  const addressUnconfirmed=isRemote&&confirmStatus!==''&&confirmStatus!=='confirmed';
  const isWorking=agent.running===true&&shownState(agent)==='work'&&!presenceMuted&&!action;
  const labelInfo=fixture&&typeof fixture.formatRecipientLabel==='function'
    ?fixture.formatRecipientLabel(agent,{agents:allAgents,localBadge:prefs.localBadge})
    :{name:agent.name,machineName:agent.machine_name||'',glyph:agent.machine_emoji||'',
      showMachine:isRemote||collidingNames.has(agent.name),
      ariaLabel:`${agent.name} on ${agent.machine_name||''}`};
  const portraitRadius=large?20:8.5;
  const ringRadius=large?24:11;
  const role=roleOf(agent);
  const statusParts=[];
  if(action){
    statusParts.push(action);
  }else{
    if(isOffline)statusParts.push('offline');
    if(presenceUnknown)statusParts.push('activity unobserved');
    else if(!isOffline)statusParts.push(stateOf(agent));
  }
  if(addressUnconfirmed){
    statusParts.push(confirmStatus==='expired'?'address confirmation expired':'address unconfirmed');
  }
  const status=statusParts.join(', ');
  const actionHint=isRemote
    ?`Open Mail for ${agent.qualified_name||agent.name}`
    :(isLiveLocal?`Jump to ${agent.name} on ${agent.machine_name}`:`Select ${agent.name} on ${agent.machine_name}`);
  const ariaLabel=`${labelInfo.ariaLabel}${role?`, ${role}`:''}, ${status}. ${actionHint}`;

  const groupAttrs={
    class:'orrery-agent mini-agent peer-agent'+
      (isWorking?' is-working':'')+
      (isRemote&&isWorking?' working':'')+
      (isRemote?' is-remote':' is-local')+
      (isLiveLocal?' is-live-local':'')+
      (presenceMuted?' is-presence-unknown':'')+
      (addressUnconfirmed?' is-address-unconfirmed':'')+
      (agent.party_key===peerSelectedPartyKey?' is-peer-selected':'')+
      ` tone-${toneToken} peer-tone-${toneToken}`+
      ` peer-pattern-${agent.machine_pattern_id||(isRemote?'dashed':'solid')}`,
    role:'button',
    tabindex:'0',
    'data-agent':agent.name,
    'data-party-key':agent.party_key,
    'data-machine-id':agent.machine_id,
    'data-machine-name':agent.machine_name,
    'data-machine-slug':agent.machine_slug||(machine&&machine.slug)||'',
    'data-machine-peer-label':(machine&&machine.peer_label)||agent.peer_label||'',
    'data-qualified-name':agent.qualified_name||'',
    'data-tone-token':toneToken,
    'data-remote':isRemote?'1':'0',
    'data-synthetic':(isLiveLocal||agent.synthetic===false)?'0':'1',
    'aria-label':ariaLabel,
  };
  if(isRemote){
    groupAttrs['data-peer-remote']='1';
    groupAttrs['data-peer-tone']=toneToken;
  }
  if(confirmStatus)groupAttrs['data-confirmation-status']=confirmStatus;
  const group=svgEl('g',groupAttrs);
  if(isRemote){
    const colorSpec=resolvePeerMachineStyleColor(machine,agent,toneToken);
    applyPeerColorVars(group,colorSpec,{includeRingVars:true});
  }else{
    applyLocalMultiMachineAttrs(group,machine);
  }
  const title=svgEl('title');
  const modelLabel=isLiveAgent&&agent.model?String(agent.model).trim():'';
  const ctxPct=isLiveAgent?peerContextLabel(agent):'';
  title.textContent=[
    `${labelInfo.glyph?labelInfo.glyph+' ':''}${agent.name} (${agent.machine_name})`.trim(),
    role,
    workDisp,
    modelLabel,
    ctxPct,
    status,
    isRemote?'Mail only':'Local machine',
  ].filter(Boolean).join(' · ');
  group.appendChild(title);
  if(isLiveAgent){
    paintDecodeRing(group,agent,isWorking);
    if(isLiveRemote)bindTelemetryHoverCard(group,{_agent:agent,_machine:machine},agent.party_key,true,false);
    else if(isLiveLocal&&!large)OC.bindMiniAgentDetail?.(group);
  }
  group.addEventListener('click',()=>activatePeerAgent(agent,machine));
  group.addEventListener('keydown',event=>{
    if(event.key==='Enter'||event.key===' '){
      event.preventDefault();
      activatePeerAgent(agent,machine);
    }
  });

  const scale=large?1:(dimensions.nodeScale||1);
  const face=scale===1?group:svgEl('g',{transform:`translate(${x} ${y}) scale(${scale}) translate(${-x} ${-y})`});
  if(face!==group)group.appendChild(face);

  face.appendChild(svgEl('circle',{class:'orrery-hit',cx:x,cy:y,r:large?30:15}));
  face.appendChild(svgEl('circle',{
    class:'mini-portrait-fallback peer-portrait-disc',cx:x,cy:y,r:portraitRadius,
  }));
  const initial=svgEl('text',{
    class:large?'planet-initials':'mini-initial',
    x,y:y+(large?6:2.7),'text-anchor':'middle',
  });
  initial.textContent=large?initials(agent.name):initialLetter(agent.name);
  face.appendChild(initial);

  if(isLiveAgent&&defs){
    const portraitHref=resolveAgentPortraitUrl(agent,machine,{v:4,style:'pixel'});
    const fallbackHref=resolveAgentPortraitFallbackUrl(agent,machine,{v:4,style:'pixel'});
    if(portraitHref||fallbackHref){
      const clipId=`${idPrefix}-portrait-${index}`;
      const clip=svgEl('clipPath',{id:clipId});
      clip.appendChild(svgEl('circle',{cx:x,cy:y,r:portraitRadius}));
      defs.appendChild(clip);
      const image=svgEl('image',{
        class:large?'planet-portrait':'mini-portrait',
        x:x-portraitRadius,y:y-portraitRadius,
        width:portraitRadius*2,height:portraitRadius*2,
        'clip-path':`url(#${clipId})`,
        preserveAspectRatio:'xMidYMid slice',
        'aria-hidden':'true',
      });
      bindSvgPortrait(image,portraitHref,fallbackHref);
      face.appendChild(image);
    }
  }

  face.appendChild(svgEl('circle',{
    class:'mini-lineage-ring peer-agent-ring',
    cx:x,cy:y,r:ringRadius,
    'shape-rendering':'geometricPrecision',
  }));

  if(!isRemote||isLiveRemote){
    face.appendChild(svgEl('circle',{
      class:'orrery-motion-ring mini-motion-ring',cx:x,cy:y,r:ringRadius+(large?4.5:2.7),
      pathLength:'100',
    }));
  }else if(isWorking){
    face.appendChild(svgEl('circle',{
      class:'peer-remote-active-halo',
      cx:x,cy:y,r:ringRadius+(large?4.2:2.5),
      'shape-rendering':'geometricPrecision',
    }));
  }
  drawProviderBadge(face,agent,x,y,portraitRadius,large?22:13);
  if(isRemote&&(presenceMuted||addressUnconfirmed)){
    const statusBadges=[];
    if(presenceMuted){
      const unobservedLabel=isOffline
        ?(presenceUnknown?'Offline, activity unobserved':'Offline')
        :'Activity unobserved';
      statusBadges.push({kind:'unobserved',label:unobservedLabel});
    }
    if(addressUnconfirmed){
      const addressLabel=confirmStatus==='expired'
        ?'Address confirmation expired'
        :'Address unconfirmed';
      statusBadges.push({kind:'unconfirmed',label:addressLabel});
    }
    const badgeRadius=ringRadius+(large?1.2:0.5);
    const badgeAngles=statusBadges.length===2?[-80,-26]:[-45];
    statusBadges.forEach((spec,badgeIdx)=>{
      const rad=(badgeAngles[badgeIdx]*Math.PI)/180;
      const bx=x+Math.cos(rad)*badgeRadius;
      const by=y+Math.sin(rad)*badgeRadius;
      const badge=svgEl('g',{
        class:`peer-agent-status-badge is-${spec.kind}`,
        role:'img',
        'aria-label':spec.label,
        transform:`translate(${bx.toFixed(2)} ${by.toFixed(2)})`,
      });
      const badgeTitle=svgEl('title');
      badgeTitle.textContent=spec.label;
      badge.appendChild(badgeTitle);
      if(spec.kind==='unobserved'){
        badge.appendChild(svgEl('circle',{
          class:'peer-agent-status-dot',
          cx:0,cy:0,r:large?4.6:2.6,
          'shape-rendering':'geometricPrecision',
        }));
      }else{
        const s=large?5.2:3.0;
        badge.appendChild(svgEl('polygon',{
          class:'peer-agent-status-dot',
          points:`0,${-s} ${s},0 0,${s} ${-s},0`,
          'shape-rendering':'geometricPrecision',
        }));
      }
      face.appendChild(badge);
    });
  }
  if(isLiveAgent){
    const glyph=stateGlyph(agent);
    if(glyph)drawStateGlyph(face,{glyph,glyphStartedAt:performance.now(),x,y},large);
  }

  // Caption: always clear; prefix machine glyph on same-name collision so
  // even isolated nodes remain visually unambiguous.
  const cw=node.captionWidth||dimensions.captionWidth;
  const captionTop=large?30:dimensions.captionTop;
  const captionHeight=large?32:dimensions.captionHeight;
  const caption=svgEl('foreignObject',{
    x:x-cw/2,y:y+captionTop,width:cw,height:captionHeight,'aria-hidden':'true',
  });
  const text=document.createElement('div');
  text.className='orrery-caption peer-caption';
  const nameEl=document.createElement('div');
  nameEl.className='orrery-caption-name';
  const showGlyphPrefix=collidingNames.has(agent.name)&&labelInfo.showMachine&&Boolean(labelInfo.glyph);
  nameEl.textContent=showGlyphPrefix?`${labelInfo.glyph} ${agent.name}`.trim():agent.name;
  if(!large&&dimensions.nameSize)nameEl.style.setProperty('--mini-caption-name',dimensions.nameSize);
  text.appendChild(nameEl);
  const captionSub=action||workDisp||role;
  if(action||(captionSub&&dimensions.showRoles!==false)){
    const roleEl=document.createElement('div');
    roleEl.className='orrery-caption-role';
    if(action){
      roleEl.classList.add('orrery-caption-action');
      OC.paintActionText(roleEl,`${action}…`,true);
    }else roleEl.textContent=captionSub;
    text.appendChild(roleEl);
  }
  caption.appendChild(text);
  group.appendChild(caption);

  target.appendChild(group);
  return group;
}
function renderPeerMini({recenter=false}={}){
  const fixture=peerFixture();
  const rawSnapshot=typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():fixture.visibleSnapshot();
  const prefs={...fixture.getPreferences(),cloudStyle:'soft-hull'};
  if(!rawSnapshot){clearPeerMiniState();resetPeerDeliveryTracking();return false;}

  const focusedEdge=focusedEdgeKey(miniSvg);
  const compact=isPeerNarrowViewport();
  peerLastNarrow=compact;
  const activeMode=compact
    ?mailEffects.peerGraph.validPhoneMode(prefs.phoneGraph)
    :'network';

  const isLivePeerNetwork=rawSnapshot.synthetic===false&&activeMode==='network';
  const localContext=collectPeerLocalContext({useNetworkSubset:!isLivePeerNetwork&&activeMode==='network'});
  const composed=mailEffects.peerGraph.composePeerGraphSnapshot(rawSnapshot,localContext,fixture);
  let snapshot=composed;
  if(isLivePeerNetwork&&typeof mailEffects.peerGraph.filterPeerGraphByDepth==='function'){
    const focusKey=peerGraphFocus(composed.agents||[])?.party_key;
    if(focusKey){
      snapshot=mailEffects.peerGraph.filterPeerGraphByDepth(composed,focusKey,miniNetworkDepth,fixture);
    }
  }

  const model=mailEffects.peerGraph.buildPeerGraphModel(snapshot,fixture);
  const hasRemoteAgents=model.agents.some(a=>a&&a.isLocal===false);
  if(!hasRemoteAgents&&rawSnapshot.synthetic===false&&((localContext&&localContext.agents&&localContext.agents.length)||!model.agents.length)){
    clearPeerMiniState();
    // Record the unfiltered snapshot so a connected peer with no edges yet
    // stays connected across the local-only fallback render.
    playNewPeerDeliveries(composed.messages,fixture,null,peerRemoteMachineIds(composed),{animate:false});
    return false;
  }

  miniViewport.classList.toggle('orrery-mode',activeMode==='hierarchy');
  const width=miniViewport.clientWidth||miniWidth,height=miniViewport.clientHeight||miniHeight;
  const resized=width!==miniWidth||height!==miniHeight;
  miniWidth=width;miniHeight=height;
  const resetView=resized||recenter||!miniMotion.initialized;
  if(resetView)miniViewAdjusted=false;

  const style=getComputedStyle(miniSvg);
  const font=style.getPropertyValue('--rail-sans').trim()||'sans-serif';
  const fontScale=(parseFloat(style.getPropertyValue('--right-text-size'))||12)/12;
  const nodeScale=miniAppearance.nodeSize/100;
  const nameSize=miniAppearance.nameSize;
  const captionTop=Math.ceil(MINI.captionTop*nodeScale);
  const nodeAbove=Math.ceil(MINI.nodeAbove*nodeScale);
  const roleHeight=miniAppearance.showRoles?9*miniAppearance.roleSize/100:0;
  const captionHeight=Math.ceil((nameSize+2+roleHeight)*fontScale);
  const captionWidths=measurePeerCaptions(model.agents,model.collidingNames,prefs,font,fontScale,compact);
  const measureLabel=miniCaptionMeasure?(text=>{
    miniCaptionMeasure.font=`600 9.5px ${font}`;
    return miniCaptionMeasure.measureText(text).width;
  }):null;

  const peerLayout=mailEffects.peerGraph.layoutPeerMiniGraph(snapshot,prefs,{
    width,height,compact,mode:activeMode,
    nodeScale,nodeAbove,captionTop,captionHeight,
    captionWidth:MINI.captionWidth,captionWidths,measureLabel,
  },fixture);
  peerLastLayout=peerLayout;

  // Populate in-memory edge subjects from delivered synthetic and local messages.
  peerEdgeSubjects.clear();
  for(const edge of peerLayout.edges){
    if(edge.latestSubject)peerEdgeSubjects.set(edge.key,edge.latestSubject);
  }
  // Build standard surface position map keyed strictly by party_key.
  const positions=new Map();
  for(const [key,node] of peerLayout.nodes){
    positions.set(key,{
      x:node.x,y:node.y,agent:node.agent,machine:node.machine,
      hue:node.machine.isLocal?(OC.lineageHue.get(node.agent.name)||'#f2b65a'):'#7aa6d6',
      working:node.agent.running===true&&shownState(node.agent)==='work'&&node.agent.presence_observed!==false,
      captionWidth:node.captionWidth,
    });
  }
  const dims={
    ...MINI,width:peerLayout.width,height:peerLayout.height,
    nodeScale,nameSize,captionTop,captionHeight,nodeAbove,
    showRoles:miniAppearance.showRoles,
  };
  const surfaceLayout={
    width:peerLayout.width,height:peerLayout.height,
    positions,parentOf:new Map(),networkFocus:null,
  };

  // Fit inside viewport cleanly; only scroll very tall hierarchy stacks.
  const aspectRatio=peerLayout.height/Math.max(1,peerLayout.width);
  const viewRatio=height/Math.max(1,width);
  const tallPhoneHierarchy=compact&&activeMode==='hierarchy'&&aspectRatio>viewRatio*1.9;
  miniDefaultZoom=1;
  miniMaxZoom=MINI_MAX_ZOOM;
  miniZoom=miniViewAdjusted?Math.min(miniMaxZoom,miniZoom):1;

  const flights=preservedMailEffects(miniSvg);
  miniSvg.replaceChildren();
  prepareMotion(miniMotion,surfaceLayout,true,dims);
  miniSvg.setAttribute('viewBox',`0 0 ${peerLayout.width} ${peerLayout.height}`);
  if(tallPhoneHierarchy){
    const fitH=Math.max(height,Math.round(width*aspectRatio));
    miniSvg.style.width=width*miniZoom+'px';
    miniSvg.style.height=fitH*miniZoom+'px';
    miniOverflow=fitH*miniZoom>height||miniZoom>1;
    miniScroll.classList.toggle('can-pan',miniOverflow);
    if(miniOverflow)miniScroll.tabIndex=0;
    else miniScroll.removeAttribute('tabindex');
  }else{
    paintMiniZoom();
  }

  miniSvg.classList.add('peer-preview-graph');
  miniSvg.classList.toggle('telemetry-network',peerLayout.mode==='network');
  miniSvg.dataset.peerCloudStyle='soft-hull';
  miniSvg.dataset.peerGraphMode=peerLayout.mode;
  miniSvg.dataset.peerViewport=compact?'phone':'desktop';
  const modeText=peerLayout.mode==='hierarchy'?'Lineage':'Network with physics';
  miniSvg.setAttribute('aria-label',
    `Multi-machine preview graph (${modeText}, soft-hull): `+
    `${peerLayout.clouds.length} machines, ${peerLayout.nodes.size} agents, `+
    `${peerLayout.edges.length} links`);

  const defs=svgEl('defs');
  miniSvg.appendChild(defs);
  const cloudLayer=svgEl('g',{class:'orrery-peer-cloud-layer'});
  for(const cloud of peerLayout.clouds){
    drawPeerCloud(cloudLayer,cloud,peerLayout.machineStats,defs,false);
  }
  miniSvg.appendChild(cloudLayer);

  const historyLayer=svgEl('g',{class:'orrery-history-layer'});
  const spawnLayer=svgEl('g',{class:'orrery-spawn-layer'});
  for(const edge of peerLayout.edges){
    const from=peerLayout.nodes.get(edge.a),to=peerLayout.nodes.get(edge.b);
    if(!from||!to)continue;
    drawPeerMailEdge(edge.isSpawn?spawnLayer:historyLayer,edge,from,to,positions,dims,false,peerLayout);
  }
  miniSvg.appendChild(historyLayer);
  miniSvg.appendChild(spawnLayer);
  miniSvg.appendChild(svgEl('g',{class:'orrery-comm-layer'}));

  const nodeLayer=svgEl('g',{class:'orrery-node-layer'});
  const ringTime=performance.now(),visibleRings=new Set();
  miniMotion.nodes.clear();
  let nodeIndex=0;
  for(const [key,node] of peerLayout.nodes){
    const group=drawPeerMiniAgent(nodeLayer,defs,node,dims,prefs,model.agents,peerLayout.collidingNames,false,nodeIndex++);
    if(node.agent.isLocal!==false||node.agent.synthetic===false){
      updateMiniRingPhase(miniRingPhases,key,group,ringTime);
      if(group.classList.contains('is-working'))visibleRings.add(key);
    }
    miniMotion.nodes.set(key,group);
  }
  pruneMiniRingPhases(miniRingPhases,visibleRings);
  miniSvg.appendChild(nodeLayer);

  const labelLayer=svgEl('g',{class:'orrery-peer-label-layer'});
  for(const cloud of peerLayout.clouds){
    drawPeerCloudLabel(labelLayer,cloud);
  }
  miniSvg.appendChild(labelLayer);
  flights.forEach(flight=>miniSvg.appendChild(flight));

  miniMotion.spawnEdges=[];
  miniMotion.edgeOffsets=new Map();
  syncPeerSelection();
  restoreEdgeFocus(miniSvg,focusedEdge);
  if(!positions.has(miniHoveredAgent))miniHoveredAgent='';
  miniFocusedAgent=miniKeyboardAgentName(document.activeElement);
  syncMiniEdgeHighlight();
  syncMiniEdgeSubject();
  if(!miniViewAdjusted&&resetView&&!tallPhoneHierarchy)centerMiniViewport();
  syncWorkingRingLayer();

  playNewPeerDeliveries(composed.messages,fixture,null,peerRemoteMachineIds(composed));
  return true;
}
/* ── Telemetry Mini view (proxied network_core.js physics + Soft Nebula clouds) ──
   Loads network_core.js / network_node.js / local_model_makers.js lazily from
   /telemetry/static/* with zero duplicated physics code. Applies shared n-hop
   depth filtering BEFORE passing nodes to OrreryNetworkCore. */
const TELEMETRY_STATIC_SCRIPTS=[
  '/telemetry/static/local_model_makers.js',
  '/telemetry/static/network_node.js',
  '/telemetry/static/network_core.js',
];
const TELEMETRY_NETPARAMS_STORAGE_KEY='oc-telemetry-netparams';
let telemetryCoreState='idle';
let telemetryCorePromise=null;
let telemetryCoreRetryAt=0;
const telemetrySim={
  mounted:false,
  rafId:null,
  gmap:new Map(),
  gedges:[],
  gspawn:[],
  gEls:null,
  simCool:1,
  settledFrames:0,
  view:{k:1,vx:0,vy:0},
  fitK:1,
  userAdjusted:false,
  arranged:false,
  sizeFrame:null,
  simDims:{w:480,h:340},
  nsize:13,
  lwMul:1,
  params:{},
  drag:null,
  pan:null,
  suppressClick:false,
  interactionsBound:false,
  structureKey:'',
  hoveredNodeName:'',
  hoverTimer:null,
  remoteDockAnchor:null,
  dockListenersBound:false,
};
function telemetryParameterList(core=window.OrreryNetworkCore){
  const raw=core&&core.parameters;
  if(Array.isArray(raw))return raw.filter(Boolean);
  if(raw&&typeof raw==='object'){
    return Object.entries(raw).map(([key,spec])=>({key,...(spec&&typeof spec==='object'?spec:{})}));
  }
  return [];
}
function readStoredTelemetryNetParams(){
  const out={};
  try{
    if(typeof localStorage==='undefined'||!localStorage)return out;
    const raw=localStorage.getItem(TELEMETRY_NETPARAMS_STORAGE_KEY);
    if(!raw)return out;
    const parsed=JSON.parse(raw);
    if(!parsed||typeof parsed!=='object'||Array.isArray(parsed))return out;
    for(const [key,val] of Object.entries(parsed)){
      const num=Number(val);
      if(Number.isFinite(num))out[key]=num;
    }
  }catch(_){}
  return out;
}
function clampTelemetryParam(num,spec){
  let v=Number(num);
  if(!Number.isFinite(v))return null;
  if(spec&&Number.isFinite(Number(spec.min)))v=Math.max(Number(spec.min),v);
  if(spec&&Number.isFinite(Number(spec.max)))v=Math.min(Number(spec.max),v);
  return v;
}
function resolveTelemetryNetParams(core=window.OrreryNetworkCore,override=null){
  const base=core&&core.defaults&&typeof core.defaults==='object'?{...core.defaults}:{};
  const byKey=new Map();
  for(const p of telemetryParameterList(core)){
    const key=String(p.key||p.id||p.name||'').trim();
    if(!key)continue;
    byKey.set(key,p);
    if(base[key]===undefined&&Number.isFinite(Number(p.default))){
      base[key]=Number(p.default);
    }
  }
  const stored=readStoredTelemetryNetParams();
  /* Cockpit owns the mini map's tuned defaults; seed them before saved values
     so an untouched graph starts from the small-view tuning, not the large
     Telemetry page's network_core.js defaults. */
  for(const p of panelPhysicsParameters()){
    const clamped=clampTelemetryParam(p.default,byKey.get(String(p.key)));
    if(clamped!==null)base[String(p.key)]=clamped;
  }
  for(const [key,val] of Object.entries(stored)){
    const clamped=clampTelemetryParam(val,byKey.get(key));
    if(clamped!==null)base[key]=clamped;
  }
  if(override&&typeof override==='object'){
    for(const [key,val] of Object.entries(override)){
      const clamped=clampTelemetryParam(val,byKey.get(key));
      if(clamped!==null)base[key]=clamped;
    }
  }
  return base;
}
function telemetryNodeSize(params,core=window.OrreryNetworkCore){
  const baseNsize=Number(core?.defaults?.NSIZE)||13;
  const raw=Number(params?.NSIZE);
  const nsize=Number.isFinite(raw)&&raw>0?raw:baseNsize;
  return Math.max(6,Math.round(nsize));
}
function telemetryWidthMultiplier(params,core=window.OrreryNetworkCore){
  const baseMul=Number(core?.defaults?.LWMUL)||1;
  const raw=Number(params?.LWMUL);
  return Number.isFinite(raw)&&raw>0?raw:baseMul;
}
// Reserve a slot for the ring and its caption. Preserve the pre-slider camera
// so reducing the size again restores the user's zoom.
function resizePlanetariumFrame(previousSize,resolveContacts=false){
  const sim=telemetrySim;
  // The rail and the full view share this simulation and the same size slider.
  if(!sim.gmap.size||!miniWidth||!miniHeight)return;
  sim.sizeFrame??={...sim.view,baseSize:previousSize};
  const frame=sim.sizeFrame;
  const scale=sim.nsize/(window.OrreryNetworkCore?.defaults?.NSIZE||13);
  // paint updates _labelWidth after the slider event, so scale the old width.
  const nodes=[...sim.gmap.entries()];
  // 14 units above the center and 34 below it, plus a gutter.
  const height=48*scale+8;
  let width=28*scale+8;
  for(const [,g] of nodes)width=Math.max(width,(g._labelWidth||0)*sim.nsize/previousSize+8);
  let capacity=0,rows=1;
  for(let r=1;r<=nodes.length;r++){
    const fit=Math.min(miniWidth/(Math.ceil(nodes.length/r)*width),miniHeight/(r*height));
    if(fit>capacity){capacity=fit;rows=r;}
  }
  const k=Math.min(frame.k,capacity);
  const offset=(1/frame.k-1/k)/2;
  sim.view={k,vx:frame.vx+miniWidth*offset,vy:frame.vy+miniHeight*offset};
  frame.slots=null;
  if(k===frame.k&&!resolveContacts)return;
  // Keep neighbouring clusters together. Assign once, in current screen order.
  frame.slots=new Map();
  nodes.sort((a,b)=>a[1].x-b[1].x);
  const cols=Math.ceil(nodes.length/rows);
  for(let col=0;col<cols;col++){
    const column=nodes.slice(col*rows,(col+1)*rows).sort((a,b)=>a[1].y-b[1].y);
    column.forEach(([name],row)=>frame.slots.set(name,{
      x:sim.view.vx+(col+0.5)*miniWidth/(k*cols),
      y:sim.view.vy+(row+0.5)*miniHeight/(k*column.length)-10*scale,
    }));
  }
}
function syncTelemetryParams({wake=false,params=null}={}){
  const core=window.OrreryNetworkCore;
  const previous=telemetrySim.params;
  const prevNsize=telemetrySim.nsize;
  const prevLwMul=telemetrySim.lwMul;
  telemetrySim.params=resolveTelemetryNetParams(core,params);
  telemetrySim.nsize=telemetryNodeSize(telemetrySim.params,core);
  telemetrySim.lwMul=telemetryWidthMultiplier(telemetrySim.params,core);
  if(!wake||!telemetrySim.mounted||miniMode!=='telemetry')return;
  if(previous&&prevNsize===telemetrySim.nsize&&prevLwMul===telemetrySim.lwMul&&
     (previous.SIM_SHOW!==telemetrySim.params.SIM_SHOW||previous.SIM_MIN!==telemetrySim.params.SIM_MIN)&&
     Object.keys(telemetrySim.params).every(k=>
      k==='SIM_SHOW'||k==='SIM_MIN'||previous[k]===telemetrySim.params[k]))return;
  if(telemetrySim.params.SIM)refreshMiniSimilarity();
  if(telemetrySim.nsize!==prevNsize){
    const oldK=telemetrySim.view.k;
    resizePlanetariumFrame(prevNsize);
    if(oldK!==telemetrySim.view.k)applyTelemetryViewBox(false,!motionIsReduced(),oldK);
  }
  if(telemetrySim.lwMul!==prevLwMul){
    renderTelemetryMini({recenter:false});
    return;
  }
  if(telemetrySim.nsize!==prevNsize&&core&&typeof core.paint==='function'&&telemetrySim.gEls){
    core.paint(telemetrySim.gmap,telemetrySim.gEls,telemetrySim.nsize,!motionIsReduced());
  }
  telemetrySim.simCool=1;
  telemetrySim.settledFrames=0;
  if(motionIsReduced()){
    for(let i=0;i<80;i++){
      const d=runTelemetryPhysicsStep();
      if(d<0.28||telemetrySim.simCool<=0.13)break;
    }
    if(core&&typeof core.paint==='function'&&telemetrySim.gEls){
      core.paint(telemetrySim.gmap,telemetrySim.gEls,telemetrySim.nsize);
    }
    stopTelemetrySim();
    applyTelemetryViewBox(!telemetrySim.userAdjusted);
  }else{
    scheduleTelemetryTick();
  }
}
function isTelemetryHoverCardsEnabled(){
  return typeof OC.hoverCardsEnabled==='function'?Boolean(OC.hoverCardsEnabled()):true;
}
function unfreezeTelemetryHoveredNode(name){
  if(!name)return;
  const g=telemetrySim.gmap.get(name);
  if(g&&g._hoverPrevFixed!==undefined){
    g.fixed=Boolean(g._hoverPrevFixed);
    delete g._hoverPrevFixed;
  }
  if(telemetrySim.hoveredNodeName===name)telemetrySim.hoveredNodeName='';
  if(telemetrySim.mounted&&miniMode==='telemetry'&&telemetrySim.simCool>0.13){
    scheduleTelemetryTick();
  }
}
function freezeTelemetryHoveredNode(name){
  if(!name)return;
  if(telemetrySim.hoveredNodeName&&telemetrySim.hoveredNodeName!==name){
    unfreezeTelemetryHoveredNode(telemetrySim.hoveredNodeName);
  }
  const g=telemetrySim.gmap.get(name);
  if(!g)return;
  if(g._hoverPrevFixed===undefined)g._hoverPrevFixed=Boolean(g.fixed);
  telemetrySim.hoveredNodeName=name;
  g.fixed=true;
  g.vx=0;
  g.vy=0;
}
function hideRemoteTelemetryDock(force=false){
  if(telemetrySim.hoverTimer!==null){
    clearTimeout(telemetrySim.hoverTimer);
    telemetrySim.hoverTimer=null;
  }
  const dock=typeof document!=='undefined'&&document.getElementById('agentDetail');
  if(dock&&dock.dataset&&dock.dataset.peerRemoteDock==='1'){
    delete dock.dataset.peerRemoteDock;
    if(!telemetrySim.remoteDockAnchor||typeof OC.hideAgentDetail!=='function')dock.hidden=true;
  }
  if(typeof OC.hideAgentDetail==='function'&&telemetrySim.remoteDockAnchor){
    OC.hideAgentDetail(telemetrySim.remoteDockAnchor,force);
  }
  telemetrySim.remoteDockAnchor=null;
  document.dispatchEvent(new CustomEvent('oc:agent-hover',{detail:null}));
}
function scheduleHideRemoteTelemetryDock(grp,name){
  if(telemetrySim.hoverTimer!==null)clearTimeout(telemetrySim.hoverTimer);
  telemetrySim.hoverTimer=setTimeout(()=>{
    telemetrySim.hoverTimer=null;
    const dock=typeof document!=='undefined'&&document.getElementById('agentDetail');
    const grpHover=Boolean(grp&&typeof grp.matches==='function'&&grp.matches(':hover'));
    const dockHover=Boolean(dock&&typeof dock.matches==='function'&&dock.matches(':hover'));
    const hasFocus=Boolean(document.activeElement&&(document.activeElement===grp||
      (grp&&typeof grp.contains==='function'&&grp.contains(document.activeElement))||
      (dock&&typeof dock.contains==='function'&&dock.contains(document.activeElement))));
    if(grpHover||dockHover||hasFocus)return;
    hideRemoteTelemetryDock(false);
    unfreezeTelemetryHoveredNode(name);
  },150);
}
function showRemoteTelemetryDock(grp,g,name){
  if(!isTelemetryHoverCardsEnabled())return;
  if(telemetrySim.hoverTimer!==null){
    clearTimeout(telemetrySim.hoverTimer);
    telemetrySim.hoverTimer=null;
  }
  if(telemetrySim.remoteDockAnchor!==grp)OC.syncMiniAgentDetail?.(new Map());
  const rawAgent=(g&&g._agent)||g||{};
  const displayName=String(g?.displayName||rawAgent.name||name||'').trim();
  // Feed the raw peer snapshot to the same model builder as the left rail,
  // then let the common mini card render it. Nothing is assembled here.
  const model=OC.peer?.peerDetailModelFromRaw?.(rawAgent,{
    displayName,
    machine:g&&g._machine,
  });
  if(!model)return;
  telemetrySim.remoteDockAnchor=grp;
  grp.__ocPeerModel=model;
  const dock=typeof document!=='undefined'&&document.getElementById('agentDetail');
  if(dock){
    if(!telemetrySim.dockListenersBound&&typeof dock.addEventListener==='function'){
      telemetrySim.dockListenersBound=true;
      dock.addEventListener('mouseenter',()=>{
        if(dock.dataset&&dock.dataset.peerRemoteDock==='1'&&telemetrySim.hoverTimer!==null){
          clearTimeout(telemetrySim.hoverTimer);
          telemetrySim.hoverTimer=null;
        }
      });
      dock.addEventListener('mouseleave',()=>{
        if(dock.dataset&&dock.dataset.peerRemoteDock==='1'&&telemetrySim.remoteDockAnchor){
          scheduleHideRemoteTelemetryDock(telemetrySim.remoteDockAnchor,telemetrySim.hoveredNodeName);
        }
      });
    }
    dock.dataset.peerRemoteDock='1';
    dock.dataset.agent=model.name;
  }
  if(typeof OC.showAgentDetail==='function')OC.showAgentDetail(grp);
  document.dispatchEvent(new CustomEvent('oc:agent-hover',{detail:{
    name:model.name,
    isRemote:true,
    party_key:g?.party_key||rawAgent.party_key||'',
  }}));
}
function bindTelemetryHoverCard(grp,g,name,isRemote,freeze=true){
  grp.classList.add('mini-agent');
  if(!isRemote){
    const onEnter=()=>{
      if(!isTelemetryHoverCardsEnabled())return false;
      hideRemoteTelemetryDock(true);
      freezeTelemetryHoveredNode(name);
      if(typeof OC.showAgentDetail==='function'&&typeof OC.bindMiniAgentDetail!=='function'){
        if(telemetrySim.hoverTimer!==null){
          clearTimeout(telemetrySim.hoverTimer);
          telemetrySim.hoverTimer=null;
        }
        OC.showAgentDetail(grp);
      }
      document.dispatchEvent(new CustomEvent('oc:agent-hover',{
        detail:{name:g.displayName||name,isRemote:false,agent:g._agent||null,node:grp},
      }));
      return true;
    };
    const onLeave=()=>{
      unfreezeTelemetryHoveredNode(name);
      if(typeof OC.hideAgentDetail==='function'&&typeof OC.bindMiniAgentDetail!=='function'){
        if(telemetrySim.hoverTimer!==null)clearTimeout(telemetrySim.hoverTimer);
        telemetrySim.hoverTimer=setTimeout(()=>{
          telemetrySim.hoverTimer=null;
          OC.hideAgentDetail(grp,false);
        },150);
      }
      document.dispatchEvent(new CustomEvent('oc:agent-hover',{detail:null}));
    };
    if(!OC.enterRosterDetail)grp.addEventListener('mouseenter',event=>{
      if(!onEnter())event.stopImmediatePropagation?.();
    });
    grp.addEventListener('focus',event=>{
      if(!onEnter())event.stopImmediatePropagation?.();
    });
    grp.addEventListener('focusin',event=>{
      if(!isTelemetryHoverCardsEnabled()){
        event.stopImmediatePropagation?.();
        return;
      }
      onEnter();
    });
    grp.addEventListener('mouseleave',onLeave);
    grp.addEventListener('blur',onLeave);
    grp.addEventListener('focusout',onLeave);
    OC.bindMiniAgentDetail?.(grp,onEnter);
    return;
  }
  grp.setAttribute('aria-controls','agentDetail');
  const openRemote=()=>{
    if(!isTelemetryHoverCardsEnabled())return;
    if(freeze)freezeTelemetryHoveredNode(name);
    showRemoteTelemetryDock(grp,g,name);
  };
  const closeRemote=()=>{
    scheduleHideRemoteTelemetryDock(grp,freeze?name:null);
  };
  grp.addEventListener('mouseenter',event=>OC.enterRosterDetail?OC.enterRosterDetail(event,openRemote):openRemote());
  const focusRemote=()=>{if(!grp.matches(':focus:not(:focus-visible)'))openRemote();};
  grp.addEventListener('focus',focusRemote);
  grp.addEventListener('focusin',focusRemote);
  grp.addEventListener('mouseleave',closeRemote);
  grp.addEventListener('blur',closeRemote);
  grp.addEventListener('focusout',closeRemote);
}

function telemetryCoreAvailable(){
  return Boolean(window.OrreryNetworkCore&&window.OrreryNetworkNode);
}
function loadTelemetryScript(src){
  return new Promise((resolve,reject)=>{
    const existing=document.querySelector(`script[data-telemetry-static="${src}"]`);
    if(existing){
      if(existing.dataset.loaded==='1'){resolve();return;}
      existing.addEventListener('load',()=>resolve(),{once:true});
      existing.addEventListener('error',()=>reject(new Error('Could not load '+src)),{once:true});
      return;
    }
    const el=document.createElement('script');
    el.src=src;
    el.async=false;
    el.dataset.telemetryStatic=src;
    el.addEventListener('load',()=>{el.dataset.loaded='1';resolve();},{once:true});
    el.addEventListener('error',()=>{el.remove();reject(new Error('Could not load '+src));},{once:true});
    document.head.appendChild(el);
  });
}
function ensureTelemetryCore(){
  if(telemetryCoreAvailable()){
    telemetryCoreState='ready';
    return Promise.resolve(true);
  }
  if(telemetryCorePromise)return telemetryCorePromise;
  if(telemetryCoreState==='failed'&&Date.now()<telemetryCoreRetryAt){
    return Promise.resolve(false);
  }
  telemetryCoreState='loading';
  telemetryCorePromise=(async()=>{
    for(const src of TELEMETRY_STATIC_SCRIPTS){
      await loadTelemetryScript(src);
    }
    if(!telemetryCoreAvailable())throw new Error('OrreryNetworkCore unavailable');
    // Telemetry can start after this page: ask again for its stylesheet if the page could not load it.
    const style=document.querySelector('link[href="/telemetry/static/network_graph.css"]');
    if(style&&!style.sheet?.cssRules.length)style.replaceWith(style.cloneNode());
    telemetryCoreState='ready';
    if(typeof document!=='undefined'&&typeof CustomEvent==='function'){
      document.dispatchEvent(new CustomEvent('oc:telemetry-core-ready'));
    }
    return true;
  })().catch(()=>{
    telemetryCoreState='failed';
    telemetryCoreRetryAt=Date.now()+15000;
    return false;
  }).finally(()=>{
    telemetryCorePromise=null;
  });
  return telemetryCorePromise;
}
function stopTelemetrySim({unmount=false}={}){
  if(telemetrySim.rafId!==null){
    cancelAnimationFrame(telemetrySim.rafId);
    telemetrySim.rafId=null;
  }
  if(unmount){
    const wasMounted=telemetrySim.mounted;
    if(telemetrySim.hoveredNodeName){
      unfreezeTelemetryHoveredNode(telemetrySim.hoveredNodeName);
    }
    const anchor=telemetrySim.remoteDockAnchor;
    // Lineage closes its card if it replaces the anchor, not on every refresh.
    if(!anchor||anchor.dataset.telemetryNode||(miniMode!=='orrery'&&miniSvg.contains(anchor)))hideRemoteTelemetryDock(true);
    if(telemetrySim.drag?.moved)syncTelemetryDragFocus(null);
    telemetrySim.mounted=false;
    telemetrySim.gEls=null;
    telemetrySim.drag=null;
    telemetrySim.pan=null;
    telemetrySim.structureKey='';
    telemetrySim.layoutKey='';
    miniSvg.classList.remove('telemetry-physics','is-panning');
    if(wasMounted)syncWorkingRingLayer();
  }
}
function telemetryBaseName(g,name){
  const raw=String(g?.displayName||g?._agent?.name||name||'').trim();
  const at=raw.lastIndexOf('@');
  return at>0?raw.slice(0,at):raw;
}
function telemetryPortraitUrl(baseName){
  return baseName?('/telemetry/portrait?v=4&style=pixel&name='+encodeURIComponent(baseName)):'';
}
function telemetryNodePortraitUrl(g,name){
  const isRemote=Boolean(g?.isRemote||g?._agent?.isLocal===false);
  if(isRemote){
    const agentObj=g?._agent||{};
    const machineObj=g?._machine||(g?.machineSlug||g?.machinePeerLabel||g?.machineName||g?.machineId
      ?{slug:g.machineSlug,peer_label:g.machinePeerLabel,name:g.machineName,id:g.machineId,isLocal:false}
      :null);
    return resolveAgentPortraitUrl(
      {...agentObj,displayName:g?.displayName||agentObj.name||name,name:g?.displayName||agentObj.name||name,isLocal:false,isRemote:true},
      machineObj,
      {v:4,style:'pixel'},
    );
  }
  return telemetryPortraitUrl(telemetryBaseName(g,name));
}
function telemetryNodeFallbackUrl(g,name){
  const isRemote=Boolean(g?.isRemote||g?._agent?.isLocal===false);
  if(!isRemote)return '';
  const agentObj=g?._agent||{};
  const machineObj=g?._machine||(g?.machineSlug||g?.machinePeerLabel||g?.machineName||g?.machineId
    ?{slug:g.machineSlug,peer_label:g.machinePeerLabel,name:g.machineName,id:g.machineId,isLocal:false}
    :null);
  return resolveAgentPortraitFallbackUrl(
    {...agentObj,displayName:g?.displayName||agentObj.name||name,name:g?.displayName||agentObj.name||name,isLocal:false,isRemote:true},
    machineObj,
    {v:4,style:'pixel'},
  );
}
function insertTelemetryChildBefore(parent,child,ref){
  if(ref&&typeof parent.insertBefore==='function')parent.insertBefore(child,ref);
  else parent.appendChild(child);
}
function ensureTelemetryDefs(){
  let defs=[...(miniSvg.children||[])].find(el=>String(el.tagName||'').toLowerCase()==='defs')||null;
  if(!defs){
    defs=svgEl('defs');
    if(typeof miniSvg.prepend==='function')miniSvg.prepend(defs);
    else miniSvg.appendChild(defs);
  }
  return defs;
}
function findTelemetryPortraitImage(root){
  for(const ch of root.children||[]){
    if(ch.classList?.contains('provider-badge')||ch.classList?.contains('provider-logo'))continue;
    if(String(ch.tagName||'').toLowerCase()==='image')return ch;
    const nested=findTelemetryPortraitImage(ch);
    if(nested)return nested;
  }
  return null;
}
function shouldRewriteTelemetryPortraitHref(href,baseName){
  const val=String(href||'').trim();
  if(!val)return true;
  if(val.startsWith('data:')||val.startsWith('/telemetry/peer-relay/'))return false;
  if(/^\/portrait(?:[?/]|$)/.test(val))return true;
  return val.includes('portrait')&&!val.startsWith('/telemetry/portrait')||
    (val.startsWith('/telemetry/portrait')&&val.includes('%40')&&!baseName.includes('@'));
}
function telemetryPortraitClipId(name){
  const raw=String(name||'');
  let hash=2166136261;
  for(let i=0;i<raw.length;i++){
    hash^=raw.charCodeAt(i);
    hash=Math.imul(hash,16777619);
  }
  return `telemetry-portrait-${(hash>>>0).toString(36)}`;
}
function syncTelemetryPortraitClip(grp,name){
  const image=findTelemetryPortraitImage(grp);
  if(!image)return;
  const width=Number(image.getAttribute('width'))||0;
  const height=Number(image.getAttribute('height'))||0;
  if(!(width>0&&height>0))return;
  const cx=String((Number(image.getAttribute('x'))||0)+width/2);
  const cy=String((Number(image.getAttribute('y'))||0)+height/2);
  const r=String(Math.max(1,Math.min(width,height)/2));
  const clipId=telemetryPortraitClipId(name);
  const clipAttr=`url(#${clipId})`;
  if(image.getAttribute('clip-path')!==clipAttr)image.setAttribute('clip-path',clipAttr);
  let cache=miniSvg.__telemetryClipCache;
  if(!cache){cache=new Map();miniSvg.__telemetryClipCache=cache;}
  let entry=cache.get(clipId);
  if(!entry||!entry.clip.isConnected){
    let clip=miniSvg.querySelector(`clipPath[id="${clipId}"]`);
    if(!clip){
      clip=svgEl('clipPath',{id:clipId});
      ensureTelemetryDefs().appendChild(clip);
    }
    let circle=clip.querySelector('circle');
    if(!circle){circle=svgEl('circle');clip.appendChild(circle);}
    entry={clip,circle,cx:'',cy:'',r:''};
    cache.set(clipId,entry);
  }
  if(entry.cx!==cx){entry.circle.setAttribute('cx',cx);entry.cx=cx;}
  if(entry.cy!==cy){entry.circle.setAttribute('cy',cy);entry.cy=cy;}
  if(entry.r!==r){entry.circle.setAttribute('r',r);entry.r=r;}
}
function ensureTelemetryPortrait(grp,g,name){
  const baseName=telemetryBaseName(g,name);
  if(!grp||!baseName)return;
  const isRemote=Boolean(g?.isRemote||g?._agent?.isLocal===false);
  const url=telemetryNodePortraitUrl(g,name);
  const fallbackUrl=telemetryNodeFallbackUrl(g,name);
  const dotEl=grp.querySelector('.dot');
  const ringEl=grp.querySelector('.ring');
  const existingImg=findTelemetryPortraitImage(grp);
  if(existingImg){
    const curHref=existingImg.getAttribute('href')||existingImg.getAttribute('xlink:href')||'';
    const curPrimary=existingImg.getAttribute('data-portrait-primary')||existingImg.dataset?.portraitPrimary||'';
    if(!curHref.startsWith('data:')){
      const forceRemoteRelay=isRemote&&hasSharedPeerPortraitHelper()&&curPrimary!==url&&curHref!==url;
      if(!existingImg._portraitErrorBound||forceRemoteRelay||shouldRewriteTelemetryPortraitHref(curHref,baseName)){
        bindSvgPortrait(existingImg,url,fallbackUrl);
      }
    }
    existingImg.classList.add('mini-portrait');
    if(!grp.querySelector('.mini-initial')){
      const anchor=dotEl||ringEl;
      const cx=anchor?(parseFloat(anchor.getAttribute('cx'))||0)
        :((parseFloat(existingImg.getAttribute('x'))||0)+((parseFloat(existingImg.getAttribute('width'))||0)/2));
      const cy=anchor?(parseFloat(anchor.getAttribute('cy'))||0)
        :((parseFloat(existingImg.getAttribute('y'))||0)+((parseFloat(existingImg.getAttribute('height'))||0)/2));
      const fallback=svgEl('text',{
        class:'mini-initial',x:cx,y:cy,'text-anchor':'middle','dominant-baseline':'central',
      });
      fallback.textContent=initials(baseName);
      insertTelemetryChildBefore(existingImg.parentElement||grp,fallback,existingImg);
    }
    return;
  }
  // Upstream network_node.js draws non-scientist bot agents as bare `.dot` circles without `<image>`.
  const anchor=dotEl||ringEl;
  const cx=anchor?(parseFloat(anchor.getAttribute('cx'))||0):0;
  const cy=anchor?(parseFloat(anchor.getAttribute('cy'))||0):0;
  const ringR=ringEl?parseFloat(ringEl.getAttribute('r')):NaN;
  const dotR=dotEl?parseFloat(dotEl.getAttribute('r')):NaN;
  const pr=Number.isFinite(ringR)&&ringR>0
    ?Math.max(5,ringR-1.5)
    :(Number.isFinite(dotR)&&dotR>0?Math.max(4.5,dotR-1):Math.max(6,telemetrySim.nsize-2));
  const clipId=telemetryPortraitClipId(name);

  const parent=(dotEl&&dotEl.parentElement)||grp;
  const ref=(dotEl&&dotEl.nextElementSibling)
    ||grp.querySelector('.ring,.prole,.motion-ring')
    ||[...(parent.children||[])].find(el=>String(el.tagName||'').toLowerCase()==='text')
    ||null;
  if(!anchor){
    insertTelemetryChildBefore(parent,svgEl('circle',{
      class:'mini-portrait-fallback',cx,cy,r:pr,
    }),ref);
  }
  const fallback=svgEl('text',{
    class:'mini-initial',x:cx,y:cy,'text-anchor':'middle','dominant-baseline':'central',
  });
  fallback.textContent=initials(baseName);
  insertTelemetryChildBefore(parent,fallback,ref);

  if(url||fallbackUrl){
    const image=svgEl('image',{
      class:'mini-portrait pimg',
      x:cx-pr,y:cy-pr,width:pr*2,height:pr*2,
      'clip-path':`url(#${clipId})`,
      preserveAspectRatio:'xMidYMid slice',
      'aria-hidden':'true',
    });
    bindSvgPortrait(image,url,fallbackUrl);
    insertTelemetryChildBefore(parent,image,ref);
  }
}
function toTelemetryNodeRecord(agent,extra={}){
  const running=agent.running!==false;
  const role=roleOf(agent);
  const baseName=telemetryBaseName(extra,agent.name);
  const defaultAvatar=telemetryNodePortraitUrl({
    ...extra,
    isRemote:Boolean(extra.isRemote||agent.isLocal===false),
    displayName:extra.displayName||agent.name,
    _agent:agent,
  },agent.name);
  return {
    name:agent.name,
    running,
    present:true,
    retired:false,
    state:running?'run':'finished',
    actState:shownState(agent)||(running?'wait':'idle'),
    provider:agent.provider||'',
    locality:agent.locality||'',
    model:agent.model||'',
    model_raw:agent.model_raw||'',
    ctxUsed:graphContextPercent(agent),
    avatar:extra.avatar||agent.avatar||defaultAvatar||telemetryPortraitUrl(baseName),
    annot:agent.annot||(role?{role}:null),
    mail_status:agent.mail_status||null,
    mail_message:agent.mail_message||null,
    mail_reason:agent.mail_reason||null,
    provider_stall:agent.provider_stall||null,
    requested_name:agent.requested_name||null,
    _agent:agent,
    ...extra,
  };
}
function telemetryMachineTone(machine,remoteIndex){
  const token=String(machine?.tone_token||'');
  if(token==='local'||token==='peer-a'||token==='peer-b'||token==='peer-c'||token==='peer-d')return token;
  if(machine?.isLocal)return 'local';
  return ['peer-a','peer-b','peer-c','peer-d'][remoteIndex%4]||'peer-a';
}
let replay=null,replayGeneration=0;
function buildTelemetrySubgraph(core){
  const fixture=peerPreviewEnabled()?peerFixture():null;
  const rawSnapshot=fixture?(typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():fixture.visibleSnapshot()):null;
  if(fixture&&rawSnapshot&&mailEffects?.peerGraph){
    const localContext=collectPeerLocalContext({useNetworkSubset:false});
    const composed=mailEffects.peerGraph.composePeerGraphSnapshot(rawSnapshot,localContext,fixture);
    const peerMessages=rawSnapshot.synthetic===false?composed.messages:null;
    const peerRemoteMachines=rawSnapshot.synthetic===false?peerRemoteMachineIds(composed):null;
    const focus=replay?.wide()?null:peerGraphFocus(composed.agents||[]);
    const focusKey=focus?.party_key;
    const filtered=(focusKey&&typeof mailEffects.peerGraph.filterPeerGraphByDepth==='function')
      ?mailEffects.peerGraph.filterPeerGraphByDepth(composed,focusKey,miniNetworkDepth,fixture)
      :composed;
    const model=mailEffects.peerGraph.buildPeerGraphModel(filtered,fixture);
    const hasRemoteAgents=model.agents.some(a=>a&&a.isLocal===false);
    const machineMeta=new Map();
    let remoteIdx=0;
    for(const m of model.machines){
      const tone=telemetryMachineTone(m,m.isLocal?0:remoteIdx++);
      machineMeta.set(m.id,{machine:m,tone});
    }
    const localNodes=[];
    const localKeyToName=new Map();
    for(const agent of model.agents){
      if(!agent.isLocal)continue;
      localKeyToName.set(agent.party_key,agent.name);
      const meta=machineMeta.get(agent.machine_id);
      localNodes.push(toTelemetryNodeRecord(agent,{
        machineId:agent.machine_id,
        machineName:meta?.machine?.name||agent.machine_name||'',
        machineGlyph:meta?.machine?.emoji||agent.machine_emoji||'',
        machineTone:meta?.tone||'local',
        isRemote:false,
        displayName:agent.name,
        _machine:meta?.machine||null,
      }));
    }
    const localEdges=[];
    const localSpawn=[];
    for(const edge of model.edges){
      if(edge.crossMachine)continue;
      const srcName=localKeyToName.get(edge.parentKey||edge.a);
      const tgtName=localKeyToName.get(edge.childKey||edge.b);
      if(!srcName||!tgtName||srcName===tgtName)continue;
      if(edge.isSpawn)localSpawn.push({source:srcName,target:tgtName});
      if(edge.isLocalMail||edge.count>0){
        localEdges.push({source:srcName,target:tgtName,count:Math.max(1,Number(edge.count)||1)});
      }
    }
    if(!hasRemoteAgents){
      return {
        nodes:localNodes,
        edges:localEdges,
        spawn:localSpawn,
        focusLabel:focus?.name||'',
        peerActive:false,
        peerMessages,
        peerRemoteMachines,
        machineCount:1,
      };
    }
    const peerSnapForCore={...filtered,machines:model.machines,agents:model.agents,configured:filtered.configured!==false};
    const merged=typeof core.mergePeerSnapshot==='function'
      ?core.mergePeerSnapshot(localNodes,localEdges,localSpawn,peerSnapForCore)
      :null;
    if(merged&&merged.active&&Array.isArray(merged.nodes)){
      const byQualified=new Map(),byLocalName=new Map(),byPartyKey=new Map();
      for(const agent of model.agents){
        if(agent.party_key)byPartyKey.set(agent.party_key,agent);
        if(agent.qualified_name)byQualified.set(agent.qualified_name,agent);
        if(agent.isLocal&&agent.name)byLocalName.set(agent.name,agent);
      }
      const nodes=merged.nodes.map(node=>{
        // The network core's merged node may carry only the name, model and
        // context it needs for drawing. Resolve the full peer snapshot agent
        // by party key so the hover card reads the same detail the roster has.
        const nodeAgent=node._agent||null;
        const snapshotAgent=(node.party_key&&byPartyKey.get(node.party_key))
          ||byQualified.get(node.name)
          ||(!node.isRemote&&byLocalName.get(node.name))
          ||model.agents.find(a=>a.name===node.displayName&&a.machine_id===node.machineId)
          ||null;
        const agent=nodeAgent&&snapshotAgent?{...nodeAgent,...snapshotAgent}:(snapshotAgent||nodeAgent);
        const meta=agent?machineMeta.get(agent.machine_id):machineMeta.get(node.machineId);
        const displayName=node.displayName||agent?.name||node.name;
        const baseName=telemetryBaseName({displayName,_agent:agent},node.name);
        const isRemote=Boolean(node.isRemote||(agent&&agent.isLocal===false));
        const machineObj=meta?.machine||node._machine||null;
        const relayAvatar=isRemote&&hasSharedPeerPortraitHelper()
          ?telemetryNodePortraitUrl({...node,isRemote,displayName,_agent:agent,_machine:machineObj},node.name)
          :'';
        const avatar=isRemote&&hasSharedPeerPortraitHelper()
          ?(String(node.avatar||'').startsWith('/telemetry/peer-relay/')?node.avatar:(relayAvatar||node.avatar))
          :(shouldRewriteTelemetryPortraitHref(node.avatar,baseName)
            ?(agent?.avatar||telemetryPortraitUrl(baseName))
            :node.avatar);
        const record=agent?toTelemetryNodeRecord(agent):null;
        return {
          ...record,
          ...node,
          // Keep the roster observation even when the core supplied a stale gauge.
          ctxUsed:record?record.ctxUsed:node.ctxUsed,
          avatar,
          machineId:node.machineId||agent?.machine_id||'',
          machineName:node.machineName||meta?.machine?.name||agent?.machine_name||'',
          machineGlyph:meta?.machine?.emoji||agent?.machine_emoji||'',
          machineTone:node.machineTone||meta?.tone||(node.isRemote?'peer-a':'local'),
          isRemote,
          displayName,
          _agent:agent||node._agent||{name:displayName,isLocal:!node.isRemote},
          _machine:machineObj,
        };
      });
      return {
        nodes,
        edges:Array.isArray(merged.edges)?merged.edges:[],
        spawn:Array.isArray(merged.spawn)?merged.spawn:[],
        focusLabel:focus?.name||miniFocusName||'',
        peerActive:true,
        peerMessages,
        peerRemoteMachines,
        machineCount:model.machines.length,
      };
    }
    const keyToNodeName=new Map();
    const nodes=model.agents.map(agent=>{
      const meta=machineMeta.get(agent.machine_id);
      const isRemote=agent.isLocal===false;
      const nodeKey=(!isRemote&&!model.collidingNames.has(agent.name))
        ?agent.name
        :(isRemote?(agent.qualified_name||`${agent.name}@${meta?.machine?.slug||agent.machine_id}`):agent.name);
      keyToNodeName.set(agent.party_key,nodeKey);
      return toTelemetryNodeRecord(agent,{
        name:nodeKey,
        machineId:agent.machine_id,
        machineName:meta?.machine?.name||agent.machine_name||'',
        machineGlyph:meta?.machine?.emoji||agent.machine_emoji||'',
        machineTone:meta?.tone||(isRemote?'peer-a':'local'),
        isRemote,
        displayName:agent.name,
        _machine:meta?.machine||null,
      });
    });
    const edges=[],spawn=[];
    for(const edge of model.edges){
      const src=keyToNodeName.get(edge.isSpawn?(edge.parentKey||edge.a):edge.a);
      const tgt=keyToNodeName.get(edge.isSpawn?(edge.childKey||edge.b):edge.b);
      if(!src||!tgt||src===tgt)continue;
      if(edge.isSpawn)spawn.push({source:src,target:tgt});
      if(edge.count>0||edge.isLocalMail||(edge.crossMachine&&!edge.isSpawn)){
        edges.push({source:src,target:tgt,count:Math.max(1,Number(edge.count)||1)});
      }
    }
    return {
      nodes,edges,spawn,
      focusLabel:focus?.name||miniFocusName||'',
      peerActive:true,
      peerMessages,
      peerRemoteMachines,
      machineCount:model.machines.length,
    };
  }

  // Single-machine mode: reuse the exact shared BFS hop filter used by Focus mode.
  const agents=new Map(liveAgents.filter(agent=>agent?.name).map(agent=>[agent.name,agent]));
  const visibleActions=[];
  for(const agent of (OC.graphPendingAgents?OC.graphPendingAgents():[])){
    if(!agent||!agent.name)continue;
    if(!agents.has(agent.name))agents.set(agent.name,agent);
    if(miniMotion.nodes.has(agent.name)||telemetrySim.gmap.has(agent.name))visibleActions.push(agent.name);
  }
  const all=[...agents.values()];
  const subset=replay?.wide()?null:telemetryNetworkSubset(all,miniFocusName,miniNetworkDepth);
  if(subset){
    for(const name of visibleActions){
      if(!subset.distances.has(name)&&subset.byName.has(name))subset.distances.set(name,miniNetworkDepth+1);
    }
  }
  const filtered=subset
    ?[...subset.distances.keys()].map(name=>subset.byName.get(name)).filter(Boolean)
    :all;
  const filteredByName=new Map(filtered.map(agent=>[agent.name,agent]));
  const nodes=filtered.map(agent=>toTelemetryNodeRecord(agent));
  const spawn=[];
  const seenSpawn=new Set();
  for(const agent of filtered){
    const parent=parentNameOf(agent);
    if(!parent||parent===agent.name||!filteredByName.has(parent))continue;
    const pk=pairKey(parent,agent.name);
    if(seenSpawn.has(pk))continue;
    seenSpawn.add(pk);
    spawn.push({source:parent,target:agent.name});
  }
  const now=Date.now();
  const edgeMap=new Map();
  if(keepMailLinks){
    historyPairs.forEach(({a,b,count})=>{
      if(!filteredByName.has(a)||!filteredByName.has(b)||a===b)return;
      const pk=pairKey(a,b);
      edgeMap.set(pk,{source:a,target:b,count:Math.max(1,Number(count)||1)});
    });
  }
  commPairs.forEach(pair=>{
    if(now-pair.ts>=MAIL_EDGE_LIFETIME)return;
    if(!filteredByName.has(pair.a)||!filteredByName.has(pair.b)||pair.a===pair.b)return;
    const pk=pairKey(pair.a,pair.b);
    if(!edgeMap.has(pk))edgeMap.set(pk,{source:pair.a,target:pair.b,count:1});
  });
  return {
    nodes,
    edges:[...edgeMap.values()],
    spawn,
    focusLabel:subset?miniFocusName:'',
    peerActive:false,
    machineCount:1,
  };
}
const workingRingPictures=new Map();

function workingRingPicture(circle,style,radius,pad){
  const paint=['stroke','stroke-width','stroke-linecap','stroke-dasharray',
    'stroke-dashoffset','stroke-opacity','opacity','filter'].map(property=>[property,style.getPropertyValue(property)]);
  const pathLength=circle.getAttribute('pathLength')||'100';
  const key=JSON.stringify([radius,pad,pathLength,paint]);
  let source=workingRingPictures.get(key);
  if(!source){
    const side=2*pad;
    const art=svgEl('svg',{width:side,height:side,viewBox:`${-pad} ${-pad} ${side} ${side}`});
    const ink=svgEl('circle',{r:radius,pathLength,fill:'none'});
    for(const [property,value] of paint)ink.style.setProperty(property,value);
    art.appendChild(ink);
    // WebKit rasterizes the stationary SVG into the composited image layer.
    source='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(new XMLSerializer().serializeToString(art));
    workingRingPictures.set(key,source);
    if(workingRingPictures.size>64)workingRingPictures.delete(workingRingPictures.keys().next().value);
  }
  return {key,source};
}

function retimeWorkingRing(element,duration,delay){
  if(element.style.animationDuration===duration&&element.style.animationDelay===delay)return;
  const spinning=()=>element.getAnimations().find(animation=>animation.animationName===element.style.animationName);
  const animation=spinning();
  const time=animation?.currentTime,timing=animation?.effect.getTiming();
  element.style.animationDuration=duration;
  element.style.animationDelay=delay;
  if(Number.isFinite(time)&&timing?.duration>0){
    const updated=spinning(),next=updated?.effect.getTiming();
    if(next)updated.currentTime=next.delay+(time-timing.delay)*next.duration/timing.duration;
  }
}

function placeWorkingRing(entry,x,y,scale){
  const transform=`translate3d(${x}px,${y}px,0) scale(${scale})`;
  if(entry.transform!==transform){
    entry.transform=transform;
    entry.anchor.style.transform=transform;
  }
}

function positionTelemetryWorkingRings(){
  const sprites=miniMotion.ringSprites;
  if(!sprites?.size)return;
  // The telemetry SVG uses xMidYMid meet. Read its authored viewBox and the
  // transforms core.paint wrote, without resolving the rendered SVG layout.
  const box=miniSvg.viewBox.baseVal;
  const scale=Math.min(miniWidth/box.width,miniHeight/box.height);
  const x=(miniWidth-box.width*scale)/2-box.x*scale;
  const y=(miniHeight-box.height*scale)/2-box.y*scale;
  for(const [circle,entry] of sprites){
    const transforms=circle.parentNode?.transform?.baseVal;
    if(!transforms)continue;
    let matrix=new DOMMatrix();
    for(let i=0;i<transforms.numberOfItems;i++)matrix=matrix.multiply(transforms.getItem(i).matrix);
    placeWorkingRing(entry,x+scale*(matrix.a*entry.cx+matrix.c*entry.cy+matrix.e),
      y+scale*(matrix.b*entry.cx+matrix.d*entry.cy+matrix.f),scale*Math.hypot(matrix.a,matrix.b));
  }
}

function syncWorkingRingLayer(surface=miniMotion){
  const {target}=surface,mini=surface===miniMotion;
  const host=target.parentElement;
  const expanded=mini&&miniViewport.parentElement===planetSvg?.parentElement;
  const visible=(expanded||!target.hasAttribute('hidden'))&&(mini||planetarium.classList.contains('on'));
  const telemetry=mini&&telemetrySim.mounted;
  const animationName=telemetry?'motion-spin':'orrery-spin';
  const circles=visible&&!motionIsReduced()?[...target.querySelectorAll(telemetry
    ?'.node.act-work .motion-ring':'.orrery-agent.is-working .orrery-motion-ring')]:[];
  const sprites=surface.ringSprites??=new Map();
  // Read the SVG geometry before moving any of the HTML layers.
  const placements=[];
  const viewport=!mini&&circles.length?target.getBoundingClientRect():null;
  const bounds=viewport?host.getBoundingClientRect():null;
  const left=viewport?viewport.left-bounds.left-host.clientLeft:0;
  const top=viewport?viewport.top-bounds.top-host.clientTop:0;
  for(const circle of circles){
    const group=circle.parentNode,matrix=group?.getCTM?.();
    if(!matrix)continue;
    const css=getComputedStyle(circle);
    const radius=Number(circle.getAttribute('r'));
    // Keep the rotating picture square and its midpoint fixed in local space.
    // The separate anchor follows the SVG center and zoom at subpixel precision.
    const pad=Math.ceil(radius+(css.filter==='none'?3:45));
    const cx=Number(circle.getAttribute('cx')),cy=Number(circle.getAttribute('cy'));
    const x=matrix.a*cx+matrix.c*cy+matrix.e;
    const y=matrix.b*cx+matrix.d*cy+matrix.f;
    placements.push({circle,x,y,cx,cy,scale:Math.hypot(matrix.a,matrix.b),pad,opacity:group.style.opacity,
      duration:css.animationDuration,delay:css.animationDelay,...workingRingPicture(circle,css,radius,pad)});
  }
  const present=new Set(circles);
  for(const [circle,entry] of sprites){
    if(present.has(circle))continue;
    circle.removeAttribute('data-composited-motion');
    entry.anchor.remove();
    sprites.delete(circle);
  }
  if(!circles.length){
    surface.ringLayer?.remove();
    surface.ringLayer=null;
    return;
  }
  if(!surface.ringLayer){
    surface.ringLayer=document.createElement('div');
    surface.ringLayer.className='telemetry-ring-layer';
    surface.ringLayer.setAttribute('aria-hidden','true');
    host.appendChild(surface.ringLayer);
  }
  if(mini){
    // Use the SVG's scroll coordinates so native scrolling moves both layers together.
    const {style}=surface.ringLayer;
    if(style.width!==target.style.width)style.width=target.style.width;
    if(style.height!==target.style.height)style.height=target.style.height;
  }else if(viewport){
    const {style}=surface.ringLayer;
    style.left=`${left}px`;
    style.top=`${top}px`;
    style.width=`${viewport.width}px`;
    style.height=`${viewport.height}px`;
  }
  for(const {circle,x,y,cx,cy,scale,pad,opacity,duration,delay,key,source} of placements){
    let entry=sprites.get(circle);
    if(!entry){
      const element=document.createElement('img');
      element.alt='';
      element.className='telemetry-ring-sprite';
      element.style.animationName=animationName;
      element.hidden=true;
      const anchor=document.createElement('div');
      anchor.className='telemetry-ring-anchor';
      if(telemetry&&telemetrySim.drag?.moved&&!circle.closest('.node.hl'))anchor.classList.add('drag-muted');
      anchor.appendChild(element);
      entry={anchor,element,key:''};
      sprites.set(circle,entry);
      surface.ringLayer.appendChild(anchor);
    }
    const {anchor,element}=entry;
    entry.cx=cx;
    entry.cy=cy;
    placeWorkingRing(entry,x,y,scale);
    if(entry.pad!==pad){
      entry.pad=pad;
      element.style.left=element.style.top=`${-pad}px`;
      element.style.width=element.style.height=`${2*pad}px`;
    }
    if(anchor.style.opacity!==opacity)anchor.style.opacity=opacity;
    retimeWorkingRing(element,duration,delay);
    if(entry.key===key){
      if(!element.hidden&&!circle.hasAttribute('data-composited-motion'))circle.setAttribute('data-composited-motion','');
      continue;
    }
    entry.key=key;
    const next=new Image();
    next.src=source;
    next.decode().then(()=>{
      if(sprites.get(circle)!==entry||entry.key!==key)return;
      const animation=circle.getAnimations().find(animation=>animation.animationName===animationName);
      element.src=source;
      element.hidden=false;
      const replacement=element.getAnimations().find(animation=>animation.animationName===animationName);
      if(animation?.currentTime!=null&&replacement)replacement.currentTime=animation.currentTime;
      circle.setAttribute('data-composited-motion','');
    }).catch(()=>{
      if(sprites.get(circle)!==entry||entry.key!==key)return;
      element.hidden=true;
      circle.removeAttribute('data-composited-motion');
    });
  }
}

// The camera follows the layout until the person moves the camera or an agent.
// A size frame sets its own camera, which only has to reach the page.
function telemetryViewFollows(){
  return !telemetrySim.userAdjusted&&(!telemetrySim.arranged||Boolean(telemetrySim.sizeFrame));
}
function applyTelemetryViewBox(refit=false,moving=telemetrySim.rafId!==null,previousK=telemetrySim.view.k){
  const core=window.OrreryNetworkCore;
  if(refit&&!telemetrySim.sizeFrame&&core&&typeof core.fit==='function'&&telemetrySim.gmap.size){
    const full=miniViewport.parentElement===planetSvg?.parentElement;
    const fitted=core.fit(telemetrySim.gmap,{w:miniWidth,h:miniHeight},{
      // The rail caps medallion size for small rosters. The wider panel can
      // magnify the same graph with more room for captions.
      minK:0.22,maxK:full?2.5:0.8,pad:full?64:46,
    });
    if(fitted&&Number.isFinite(fitted.k)&&fitted.k>0){
      telemetrySim.view={k:fitted.k,vx:fitted.vx,vy:fitted.vy};
      telemetrySim.fitK=fitted.k;
    }
  }
  const {k,vx,vy}=telemetrySim.view;
  const safeK=Math.max(telemetrySim.sizeFrame?0:0.18,Math.min(4,Number(k)||1));
  telemetrySim.view.k=safeK;
  miniSvg.setAttribute('viewBox',
    `${vx.toFixed(2)} ${vy.toFixed(2)} ${(miniWidth/safeK).toFixed(2)} ${(miniHeight/safeK).toFixed(2)}`);
  miniSvg.style.width=miniWidth+'px';
  miniSvg.style.height=miniHeight+'px';
  miniOverflow=false;
  miniScroll.classList.remove('can-pan');
  miniScroll.removeAttribute('tabindex');
  miniDefaultZoom=1;
  miniMaxZoom=MINI_MAX_ZOOM;
  miniZoom=Math.max(1,Math.min(miniMaxZoom,safeK/Math.max(0.05,telemetrySim.fitK||1)));
  if(core?.carryCloudRasters){
    if(!moving)core.rasterizeClouds(telemetrySim.gEls,safeK);
    else if(safeK!==previousK)core.invalidateCloudRastersForZoom(telemetrySim.gEls,safeK);
  }
  scheduleArrivalPositions(miniMotion);
  positionTelemetryWorkingRings();
}
function zoomTelemetryView(factor,clientX,clientY){
  if(!telemetrySim.mounted)return;
  const bounds=miniSvg.getBoundingClientRect();
  const px=Number.isFinite(clientX)?clientX-bounds.left:bounds.width/2;
  const py=Number.isFinite(clientY)?clientY-bounds.top:bounds.height/2;
  const oldK=telemetrySim.view.k;
  const minK=Math.max(0.18,(telemetrySim.fitK||1)*0.6);
  // applyTelemetryViewBox draws at most 4. A larger scale here would move the place under the pointer.
  const maxK=Math.min(4,Math.max(2.5,(telemetrySim.fitK||1)*MINI_MAX_ZOOM));
  const nextK=Math.max(minK,Math.min(maxK,oldK*factor));
  if(Math.abs(nextK-oldK)<1e-4)return;
  const wx=telemetrySim.view.vx+px/oldK;
  const wy=telemetrySim.view.vy+py/oldK;
  telemetrySim.view.k=nextK;
  telemetrySim.view.vx=wx-px/nextK;
  telemetrySim.view.vy=wy-py/nextK;
  telemetrySim.sizeFrame=null;
  telemetrySim.userAdjusted=true;
  applyTelemetryViewBox(false,undefined,oldK);
  document.dispatchEvent(new CustomEvent('oc:mini-zoom',{detail:{zoom:miniZoom}}));
}
function clientToTelemetryWorld(clientX,clientY){
  const bounds=miniSvg.getBoundingClientRect();
  const k=telemetrySim.view.k||1;
  return {
    x:telemetrySim.view.vx+(clientX-bounds.left)/k,
    y:telemetrySim.view.vy+(clientY-bounds.top)/k,
  };
}
function activateTelemetryNode(name){
  const g=telemetrySim.gmap.get(name);
  if(!g)return;
  if(replay?.active())return replay.select(g);
  const agent=g._agent||{name:g.displayName||name,isLocal:!g.isRemote};
  if(g.isRemote||agent.isLocal===false){
    activatePeerAgent(agent,g._machine||null);
    return;
  }
  activateAgent(agent);
}
// Share the network stylesheet's focus state with mobile. The keyed groups
// survive graph refreshes, but links and detached labels can be replaced.
function refreshMiniSimilarity(drag=null){
  const sim=telemetrySim;
  if(!window.OrreryNetworkCore?.workSimilarity||replay?.active())return;
  const work=sim.work??=window.OrreryNetworkCore.workSimilarity();
  work.refresh(async()=>{
    const response=await fetch('/telemetry/graph?days=1&similarity=only',{cache:'no-store'});
    if(!response.ok)throw Error(response.status);
    return (await response.json()).similarity;
  },()=>{
    if(sim.mounted&&miniMode==='telemetry'&&sim.params.SIM){
      if(motionIsReduced()){syncTelemetryParams({wake:true});return;}
      sim.simCool=1;sim.settledFrames=0;scheduleTelemetryTick();
    }
  }).then(()=>{
    if(drag&&drag===sim.drag&&drag.moved&&sim.mounted){
      if(work.highlight(sim.gEls,drag.name,sim.params.SIM_SHOW,sim.params.SIM_MIN)){
        for(const {anchor} of miniMotion.ringSprites?.values()||[])anchor.classList.remove('drag-muted');
      }
    }
  });
}
function syncTelemetryDragFocus(name){
  if(name)refreshMiniSimilarity(telemetrySim.drag);
  else telemetrySim.work?.clear();
  const {edge,badge,node}=telemetrySim.gEls;
  const adjacent=new Set(name?[name]:[]);
  const incident=(s,t)=>Boolean(name)&&(s===name||t===name);
  for(const {ln,s,t} of edge){
    const connected=incident(s,t);
    ln.classList.toggle('hl',connected);
    if(connected)adjacent.add(s===name?t:s);
  }
  for(const {tx,s,t} of badge)tx.classList.toggle('hl',incident(s,t));
  for(const [key,{grp,lbl}] of node){
    grp.classList.toggle('hl',adjacent.has(key));
    lbl?.classList.toggle('hl',adjacent.has(key));
  }
  miniSvg.classList.toggle('focus',Boolean(name));
  // Working rings are composited outside the SVG.
  for(const [circle,{anchor}] of miniMotion.ringSprites||[]){
    anchor.classList.toggle('drag-muted',Boolean(name)&&!circle.closest('.node.hl'));
  }
}
function bindTelemetryInteractions(){
  if(telemetrySim.interactionsBound)return;
  telemetrySim.interactionsBound=true;
  miniSvg.addEventListener('wheel',event=>{
    if(miniMode!=='telemetry'||!telemetrySim.mounted)return;
    if(miniAppearancePanel?.contains(event.target))return;
    event.preventDefault();
    const units=event.deltaMode===1?16:event.deltaMode===2?miniHeight:1;
    const sensitivity=event.metaKey?.004:.0035;
    zoomTelemetryView(Math.exp(-event.deltaY*units*sensitivity),event.clientX,event.clientY);
  },{passive:false});
  miniSvg.addEventListener('pointerdown',event=>{
    if(miniMode!=='telemetry'||!telemetrySim.mounted)return;
    if(!event.isPrimary||event.button!==0)return;
    telemetrySim.suppressClick=false;
    const nodeEl=event.target.closest?.('.node');
    if(nodeEl&&nodeEl.dataset.telemetryNode){
      const name=nodeEl.dataset.telemetryNode;
      const g=telemetrySim.gmap.get(name);
      if(!g)return;
      telemetrySim.drag={
        id:event.pointerId,name,g,
        startX:event.clientX,startY:event.clientY,moved:false,
      };
      return;
    }
    telemetrySim.pan={
      id:event.pointerId,
      startX:event.clientX,startY:event.clientY,
      vx:telemetrySim.view.vx,vy:telemetrySim.view.vy,moved:false,
    };
  });
  miniSvg.addEventListener('pointermove',event=>{
    if(miniMode!=='telemetry'||!telemetrySim.mounted)return;
    if(telemetrySim.drag&&telemetrySim.drag.id===event.pointerId){
      const d=telemetrySim.drag;
      const dist=Math.hypot(event.clientX-d.startX,event.clientY-d.startY);
      if(!d.moved&&dist<4)return;
      if(!d.moved){
        d.moved=true;
        d.g.fixed=true;
        telemetrySim.arranged=true;
        syncTelemetryDragFocus(d.name);
        telemetrySim.suppressClick=true;
        // Capture only once this is a drag: capturing on pointerdown retargets
        // the following click to the SVG and the node never opens its pane.
        try{miniSvg.setPointerCapture?.(event.pointerId);}catch(_){}
      }
      const world=clientToTelemetryWorld(event.clientX,event.clientY);
      d.g.x=world.x;d.g.y=world.y;d.g.vx=0;d.g.vy=0;
      telemetrySim.simCool=1;
      telemetrySim.settledFrames=0;
      const core=window.OrreryNetworkCore;
      if(core&&telemetrySim.gEls)core.paint(telemetrySim.gmap,telemetrySim.gEls,telemetrySim.nsize,!motionIsReduced());
      scheduleArrivalPositions(miniMotion);
      positionTelemetryWorkingRings();
      scheduleTelemetryTick();
      return;
    }
    if(telemetrySim.pan&&telemetrySim.pan.id===event.pointerId){
      const p=telemetrySim.pan;
      const dx=event.clientX-p.startX,dy=event.clientY-p.startY;
      if(!p.moved&&dx*dx+dy*dy<9)return;
      if(!p.moved){
        p.moved=true;
        telemetrySim.sizeFrame=null;
        telemetrySim.userAdjusted=true;
        telemetrySim.suppressClick=true;
        miniSvg.classList.add('is-panning');
        try{miniSvg.setPointerCapture?.(event.pointerId);}catch(_){}
      }
      const k=telemetrySim.view.k||1;
      telemetrySim.view.vx=p.vx-dx/k;
      telemetrySim.view.vy=p.vy-dy/k;
      applyTelemetryViewBox(false);
    }
  });
  const finishPointer=event=>{
    if(telemetrySim.drag&&telemetrySim.drag.id===event.pointerId){
      const d=telemetrySim.drag;
      telemetrySim.drag=null;
      d.g.fixed=false;
      if(d.moved)syncTelemetryDragFocus(null);
      try{miniSvg.releasePointerCapture?.(event.pointerId);}catch(_){}
      if(d.moved){
        const core=window.OrreryNetworkCore;
        if(motionIsReduced()&&core?.carryCloudRasters)core.rasterizeClouds(telemetrySim.gEls,telemetrySim.view.k);
        scheduleTelemetryTick();
      }
    }
    if(telemetrySim.pan&&telemetrySim.pan.id===event.pointerId){
      telemetrySim.pan=null;
      miniSvg.classList.remove('is-panning');
      try{miniSvg.releasePointerCapture?.(event.pointerId);}catch(_){}
    }
  };
  miniSvg.addEventListener('pointerup',finishPointer);
  miniSvg.addEventListener('pointercancel',finishPointer);
  miniSvg.addEventListener('lostpointercapture',event=>{
    if(event.target===miniSvg)finishPointer(event);
  });
  miniSvg.addEventListener('dblclick',event=>{
    if(miniMode!=='telemetry'||!telemetrySim.mounted)return;
    if(event.target.closest?.('.node,.edge-hit'))return;
    telemetrySim.sizeFrame=null;
    telemetrySim.userAdjusted=telemetrySim.arranged=false;
    applyTelemetryViewBox(true);
  });
}
// The shared solver already separates labels. Give it the scaled caption
// height, then contain the result in the camera instead of fitting the camera.
function containPlanetariumNodes(sim,scale){
  const {vx,vy,k}=sim.view;
  const w=miniWidth/k,h=miniHeight/k;
  const top=Math.min(h/2,14*scale+4);
  const bottom=Math.max(top,h-34*scale-4);
  const slots=sim.sizeFrame.slots;
  const weight=Math.min(1,(1-sim.simCool)/0.7);
  for(const [name,g] of sim.gmap){
    if(g.fixed)continue;
    const side=Math.min(w/2,Math.max(14*scale,(g._labelWidth||0)/2)+4);
    const x=Math.max(vx+side,Math.min(vx+w-side,g.x));
    const y=Math.max(vy+top,Math.min(vy+bottom,g.y));
    g.vx+=0.38*(x-g.x);
    g.vy+=0.38*(y-g.y);
    const slot=slots?.get(name);
    g.x=slot?x+(slot.x-x)*weight:x;
    g.y=slot?y+(slot.y-y)*weight:y;
  }
}
// Check only the last step. A tight cluster can still touch even when the
// viewport has enough room. Use the spare space at the same zoom in that case.
function finishPlanetariumResize(sim,scale){
  if(!sim.sizeFrame.slots){
    const nodes=[...sim.gmap.values()].sort((a,b)=>a.x-b.x);
    const diameter=28*scale+1;
    const touching=nodes.some((a,i)=>{
      for(let j=i+1;j<nodes.length&&nodes[j].x-a.x<=diameter;j++){
        if(Math.hypot(nodes[j].x-a.x,nodes[j].y-a.y)<=diameter)return true;
      }
      return false;
    });
    if(!touching)return;
    resizePlanetariumFrame(sim.nsize,true);
  }
  for(const [name,g] of sim.gmap){
    const slot=sim.sizeFrame.slots.get(name);
    if(slot&&!g.fixed)Object.assign(g,slot,{vx:0,vy:0});
  }
}
function runTelemetryPhysicsStep(){
  const core=window.OrreryNetworkCore;
  if(!core||!telemetrySim.gEls)return 0;
  if(!telemetrySim.params)telemetrySim.params=resolveTelemetryNetParams(core);
  // A quick drag leaves the agent for a moment, which ends its hover freeze.
  const held=telemetrySim.drag?.moved?telemetrySim.drag.g
    :telemetrySim.hoveredNodeName?telemetrySim.gmap.get(telemetrySim.hoveredNodeName):null;
  const hx=held?held.x:0,hy=held?held.y:0;
  const roleScale=miniAppearance.showRoles?miniAppearance.roleSize/100:1;
  const nodeScale=telemetrySim.nsize/(core.defaults?.NSIZE||13);
  let spacing=Math.max(36,telemetrySim.nsize*3.1);
  if(roleScale>1){
    for(const node of telemetrySim.gmap.values()){
      if(!node.miniRoleWidth)continue;
      node._labelWidth=Math.max(node._labelWidth||0,node.miniRoleWidth*nodeScale);
      // Keep the full pill below the name clear of a neighbouring portrait.
      spacing=Math.max(spacing,(node.miniRoleBottom+16)*nodeScale);
    }
  }
  const frame=telemetrySim.sizeFrame;
  let params=telemetrySim.params;
  if(frame){
    spacing=Math.max(spacing,50*nodeScale);
    params={...params,KR:params.KR*Math.max(1,(telemetrySim.nsize/frame.baseSize)**2)};
  }
  if(params.SIM&&!replay?.active())telemetrySim.work?.pull(telemetrySim.gmap,params.SIM);
  const move=core.step(
    telemetrySim.gmap,telemetrySim.gedges,telemetrySim.gspawn,
    telemetrySim.simDims,params,telemetrySim.simCool,
  );
  const sep=typeof core.separateNodes==='function'
    ?core.separateNodes(telemetrySim.gmap,spacing):0;
  if(frame)containPlanetariumNodes(telemetrySim,nodeScale);
  if(held){
    held.x=hx;held.y=hy;held.vx=0;held.vy=0;
  }
  const delta=Math.max(Number(move)||0,Number(sep)||0);
  if(!telemetrySim.drag){
    // A bounded resize needs about half as many painted frames as a fresh layout.
    telemetrySim.simCool=Math.max(0.12,telemetrySim.simCool*(frame?0.95:0.975));
    if(frame?.slots&&telemetrySim.simCool<=0.3)telemetrySim.simCool=0.12;
    if(frame&&(delta<0.28||telemetrySim.simCool<=0.13)&&
       (telemetrySim.settledFrames>=3||motionIsReduced())){
      finishPlanetariumResize(telemetrySim,nodeScale);
    }
  }
  return delta;
}
function resizeTelemetryRolePills(){
  const scale=miniAppearance.roleSize/100;
  if(scale===1||!miniAppearance.showRoles)return;
  const measurements=[];
  for(const [name,{grp}] of telemetrySim.gEls.node){
    const pill=grp.querySelector('.annot-pill'),label=grp.querySelector('.annot-lab');
    if(!pill||!label)continue;
    // Measure attached SVG text so fallback fonts and wide glyphs fit the pill.
    const textWidth=label.dataset.roleText===undefined?label.getComputedTextLength():0;
    const width=Math.max(Number(pill.getAttribute('width')),textWidth+10*scale);
    measurements.push({name,pill,width});
  }
  for(const {name,pill,width} of measurements){
    pill.setAttribute('width',width);
    pill.setAttribute('x',-width/2);
    const node=telemetrySim.gmap.get(name);
    node.miniRoleWidth=width;
    node.miniRoleBottom=Number(pill.getAttribute('y'))+Number(pill.getAttribute('height'));
  }
}
function tickTelemetrySim(){
  telemetrySim.rafId=null;
  if(miniMode!=='telemetry'||!telemetrySim.mounted||document.hidden||!telemetryCoreAvailable()){
    stopTelemetrySim();
    return;
  }
  const core=window.OrreryNetworkCore;
  const delta=runTelemetryPhysicsStep();
  core.paint(telemetrySim.gmap,telemetrySim.gEls,telemetrySim.nsize,true);
  if(telemetryViewFollows()&&!telemetrySim.drag)applyTelemetryViewBox(true,true);
  else{
    scheduleArrivalPositions(miniMotion);
    positionTelemetryWorkingRings();
  }
  const settled=!telemetrySim.drag&&(delta<0.28||telemetrySim.simCool<=0.13);
  telemetrySim.settledFrames=settled?telemetrySim.settledFrames+1:0;
  if(telemetrySim.settledFrames>=4){
    stopTelemetrySim();
    if(core.carryCloudRasters)core.rasterizeClouds(telemetrySim.gEls,telemetrySim.view.k);
    return;
  }
  telemetrySim.rafId=requestAnimationFrame(tickTelemetrySim);
}
function scheduleTelemetryTick(){
  if(motionIsReduced()||document.hidden||!telemetrySim.mounted||miniMode!=='telemetry')return;
  if(telemetrySim.rafId===null)telemetrySim.rafId=requestAnimationFrame(tickTelemetrySim);
}
function mergeTelemetryNodeGroup(target,fresh){
  if(!target||!fresh||target===fresh)return target;
  // Keep the loaded portrait and the spinning ring on the same elements.
  // Detaching either one would restart the image decode and the CSS animation.
  const portrait=findTelemetryPortraitImage(target);
  const portraitHref=portrait?(portrait.getAttribute('href')||portrait.getAttribute('xlink:href')||''):'';
  const swapped=new Map();
  for(const [oldEl,newEl] of [
    [portrait,findTelemetryPortraitImage(fresh)],
    [target.querySelector('.motion-ring'),fresh.querySelector('.motion-ring')],
  ]){
    if(!oldEl||!newEl||oldEl.parentNode!==target||newEl.parentNode!==fresh)continue;
    for(const attr of [...newEl.attributes]){
      // network_node.js creates every portrait hidden until its own load event.
      // The kept image has already loaded and its href is usually unchanged, so
      // copying that style would hide it for good: nothing fires a second load
      // to reveal it and the initials would stay on screen.
      if(oldEl===portrait&&attr.name==='style')continue;
      if(oldEl.getAttribute(attr.name)!==attr.value)oldEl.setAttribute(attr.name,attr.value);
    }
    for(const attr of [...oldEl.attributes]){
      if(attr.name!=='data-composited-motion'&&!newEl.hasAttribute(attr.name))oldEl.removeAttribute(attr.name);
    }
    swapped.set(newEl,oldEl);
  }
  if(portrait){
    // A new href starts a new load; clear a previous failure so its load handler
    // can show the portrait again. An unchanged href keeps the current state.
    const nextHref=portrait.getAttribute('href')||portrait.getAttribute('xlink:href')||'';
    if(nextHref!==portraitHref){
      portrait.classList?.remove?.('failed');
      if(portrait.style)portrait.style.removeProperty('display');
    }
  }
  for(const attr of [...target.attributes]){
    if(!fresh.hasAttribute(attr.name))target.removeAttribute(attr.name);
  }
  for(const attr of [...fresh.attributes])target.setAttribute(attr.name,attr.value);
  if(fresh.style&&target.style)target.style.cssText=fresh.style.cssText;
  const desired=[...fresh.childNodes].map(child=>swapped.get(child)||child);
  const kept=new Set(swapped.values());
  for(const child of [...target.childNodes])if(!kept.has(child))child.remove();
  const before=new Map();
  let following=null;
  for(let i=desired.length-1;i>=0;i--){
    if(kept.has(desired[i]))following=desired[i];
    else before.set(desired[i],following);
  }
  for(const child of desired){
    if(kept.has(child))continue;
    target.insertBefore(child,before.get(child)||null);
  }
  return target;
}
function renderTelemetryMini({recenter=false}={}){
  const core=window.OrreryNetworkCore;
  const nodeLib=window.OrreryNetworkNode;
  if(!core||!nodeLib)return;
  bindTelemetryInteractions();
  if(miniSvg.classList.contains('peer-preview-graph')){
    if(miniSvg.contains(telemetrySim.remoteDockAnchor))hideRemoteTelemetryDock(true);
    clearPeerMiniState();
  }
  miniViewport.classList.remove('orrery-mode');
  const width=miniViewport.clientWidth||miniWidth,height=miniViewport.clientHeight||miniHeight;
  const resized=width!==miniWidth||height!==miniHeight;
  miniWidth=width;miniHeight=height;
  if(recenter||resized||!telemetrySim.mounted){
    telemetrySim.userAdjusted=telemetrySim.arranged=false;
    telemetrySim.sizeFrame=null;
  }

  const subgraph=replay?.graph()||buildTelemetrySubgraph(core);
  if(!replay?.active())replay?.project(subgraph);
  const base=core.defaults||{NSIZE:13,L:110,LWMUL:1,KR:2600,GR:.012,KS:.012};
  telemetrySim.params=resolveTelemetryNetParams(core);
  telemetrySim.nsize=telemetryNodeSize(telemetrySim.params,core);
  telemetrySim.lwMul=telemetryWidthMultiplier(telemetrySim.params,core);
  telemetrySim.simDims={w:Math.max(480,width*1.6),h:Math.max(340,height*1.6)};

  const prevMap=telemetrySim.gmap;
  const nextMap=new Map();
  const machineOrder=[];
  for(const n of subgraph.nodes){
    if(n.machineId&&!machineOrder.includes(n.machineId))machineOrder.push(n.machineId);
  }
  const cx=telemetrySim.simDims.w/2,cy=telemetrySim.simDims.h/2;
  subgraph.nodes.forEach((node,idx)=>{
    const prev=replay?.seed(node,nextMap,prevMap,cx,cy)??prevMap.get(node.name);
    let x,y,vx=0,vy=0,fixed=false,hoverPrevFixed;
    if(prev&&Number.isFinite(prev.x)&&Number.isFinite(prev.y)){
      x=prev.x;y=prev.y;vx=prev.vx||0;vy=prev.vy||0;fixed=Boolean(prev.fixed);
      hoverPrevFixed=prev._hoverPrevFixed;
    }else{
      const mIdx=node.machineId?Math.max(0,machineOrder.indexOf(node.machineId)):0;
      const mAngle=machineOrder.length>1?(mIdx*2*Math.PI/machineOrder.length):0;
      const mOff=machineOrder.length>1?95:0;
      const angle=(idx*2.399963229728653)+(mIdx*0.7);
      const radius=24+Math.sqrt(idx+1)*18;
      x=cx+Math.cos(mAngle)*mOff+Math.cos(angle)*radius;
      y=cy+Math.sin(mAngle)*mOff+Math.sin(angle)*radius;
    }
    const entry={...node,x,y,vx,vy,fixed};
    if(hoverPrevFixed!==undefined)entry._hoverPrevFixed=hoverPrevFixed;
    nextMap.set(node.name,entry);
  });

  const nextEdges=subgraph.edges.filter(e=>nextMap.has(e.source)&&nextMap.has(e.target));
  const nextSpawn=subgraph.spawn.filter(e=>nextMap.has(e.source)&&nextMap.has(e.target));
  const activeName=OC.activeAgent&&OC.activeAgent()||miniFocusName||'';
  const structureKey=JSON.stringify([
    [...nextMap.keys()].sort(),
    nextEdges.map(e=>`${e.source}->${e.target}`).sort(),
    nextSpawn.map(e=>`${e.source}->${e.target}`).sort(),
  ]);
  const edgeWeightKey=JSON.stringify(nextEdges.map(e=>`${e.source}->${e.target}:${e.count||0}`).sort());
  const machinesKey=JSON.stringify(typeof core.collectMachines==='function'?core.collectMachines(nextMap):null);
  const layoutKey=JSON.stringify([
    structureKey,edgeWeightKey,machinesKey,
    subgraph.focusLabel||'',miniNetworkDepth,width,height,
    telemetrySim.nsize,telemetrySim.lwMul,miniAppearance,
  ]);
  const renderKey=JSON.stringify([
    layoutKey,
    [...nextMap].map(([name,g])=>telemetryNodeSignature(name,g,activeName)),
    activeName,
  ]);
  // Nothing that can be seen changed: leave the mounted graph alone instead of
  // rebuilding the same elements.
  if(!recenter&&telemetrySim.mounted&&telemetrySim.gEls&&renderKey===telemetrySim.renderKey){
    playTelemetryPeerDeliveries(subgraph);
    return;
  }
  telemetrySim.renderKey=renderKey;
  const topologyChanged=structureKey!==telemetrySim.structureKey||recenter||!telemetrySim.mounted;
  const layoutUnchanged=!topologyChanged&&layoutKey===telemetrySim.layoutKey&&Boolean(telemetrySim.gEls?.node);
  telemetrySim.layoutKey=layoutKey;
  telemetrySim.gmap=nextMap;
  if(telemetrySim.params.SIM)refreshMiniSimilarity();
  if(topologyChanged&&telemetrySim.sizeFrame)resizePlanetariumFrame(telemetrySim.nsize);
  telemetrySim.gedges=nextEdges;
  telemetrySim.gspawn=nextSpawn;
  telemetrySim.structureKey=structureKey;
  telemetrySim.mounted=true;

  // Keep every node's <g> mounted. Only its contents are reconciled, so
  // listeners, hover state, the physics position, the portrait <image> and the
  // working ring's CSS animation survive a redraw. The rest of the graph is
  // assembled in a detached root and moved around the kept groups.
  const keptGroups=new Map(),keptLabels=new Map();
  for(const [name,g] of nextMap){
    const previous=telemetrySim.gEls?.node?.get(name);
    const grp=previous?.grp;
    if(!grp)continue;
    keptGroups.set(name,grp);
    if(grp.dataset?.telemetrySig!==telemetryNodeSignature(name,g,activeName))continue;
    if(previous.lbl)keptLabels.set(name,previous.lbl);
    else if(grp.__orreryLabel)keptLabels.set(name,grp.__orreryLabel);
  }
  const focusedAgent=miniAgentName(document.activeElement);
  const renderTelemetryNode=(name,g)=>{
      const kept=keptGroups.get(name);
      const sig=telemetryNodeSignature(name,g,activeName);
      if(kept&&kept.dataset?.telemetrySig===sig)return svgEl('g',{'data-telemetry-placeholder':'1'});
      const isRemote=Boolean(g.isRemote||g._agent?.isLocal===false);
      const tone=telemetryMachineTone(g._machine||{tone_token:g.machineTone,isLocal:!isRemote},0);
      const partyKey=g.party_key||g._agent?.party_key||'';
      const isSelected=telemetryNodeSelected(name,g,activeName,isRemote,partyKey);
      const baseName=telemetryBaseName(g,name);
      const desiredAvatar=telemetryNodePortraitUrl(g,name);
      if((isRemote&&hasSharedPeerPortraitHelper()&&!String(g.avatar||'').startsWith('/telemetry/peer-relay/'))||
         shouldRewriteTelemetryPortraitHref(g.avatar,baseName)){
        if(desiredAvatar)g.avatar=desiredAvatar;
        else if(!isRemote&&baseName)g.avatar=telemetryPortraitUrl(baseName);
      }
      const grp=nodeLib.render(name,g,{selected:isSelected});
      const label=[...grp.children].find(child=>child.__orreryName||
        child.localName==='text'&&child.textContent===name);
      label?.setAttribute('data-graph-node-name','');
      bindTelemetryNodeActions(grp,name);
      grp.dataset.telemetryNode=name;
      grp.dataset.agent=g.displayName||name;
      if(partyKey)grp.setAttribute('data-party-key',partyKey);
      ensureTelemetryPortrait(grp,g,name);
      if(isRemote){
        const agentObj=g._agent||g;
        const presenceUnknown=agentObj.presence_observed===false||agentObj.act_state==='unknown'||g.actState==='unknown';
        const isRunning=g.running!==false&&agentObj.running!==false;
        const actState=String(g.actState||agentObj.act_state||'');
        const isWorking=isRunning&&actState==='work'&&!presenceUnknown;
        grp.setAttribute('data-peer-remote','1');
        grp.setAttribute('data-peer-tone',tone);
        grp.classList.add('peer-agent',`tone-${tone}`,`peer-tone-${tone}`);
        if(isSelected)grp.classList.add('selnode','is-peer-selected');
        if(isWorking){
          grp.classList.add('run','act-work','working');
          if(!grp.querySelector('.motion-ring')){
            const ringEl=grp.querySelector('.ring');
            const rVal=ringEl?(parseFloat(ringEl.getAttribute('r'))||telemetrySim.nsize):telemetrySim.nsize;
            const cxVal=ringEl?(ringEl.getAttribute('cx')||'0'):'0';
            const cyVal=ringEl?(ringEl.getAttribute('cy')||'0'):'0';
            const motionCircle=svgEl('circle',{
              class:'motion-ring',
              cx:cxVal,
              cy:cyVal,
              r:String(rVal+2.7),
              pathLength:'100',
            });
            const ringParent=ringEl&&(ringEl.parentNode||ringEl.parentElement);
            if(ringParent)ringParent.insertBefore(motionCircle,ringEl.nextSibling??ringEl.nextElementSibling??null);
            else grp.appendChild(motionCircle);
          }
          paintDecodeRing(grp,agentObj,true);
        }
        const colorSpec=resolvePeerMachineStyleColor(g._machine||{color:g.machineColor},agentObj,tone);
        applyPeerColorVars(grp,colorSpec,{includeRingVars:true});
      }else{
        const agentObj=g._agent||g;
        const isRunning=g.running!==false&&agentObj.running!==false;
        const actState=String(g.actState||agentObj.act_state||'');
        const isWorking=isRunning&&actState==='work';
        applyLocalMultiMachineAttrs(grp,g._machine);
        paintDecodeRing(grp,agentObj,isWorking);
      }
      grp.setAttribute('role','button');
      grp.setAttribute('tabindex','0');
      grp.setAttribute('aria-label',`${replay?.active()?'Select':'Jump to'} ${g.displayName||name}${g.machineName?` on ${g.machineName}`:''}`);
      bindTelemetryHoverCard(grp,g,name,isRemote);
      if(g.displayName&&g.displayName!==name){
        const mainText=[...grp.children].find(el=>el.tagName&&el.tagName.toLowerCase()==='text'&&!el.getAttribute('class'));
        if(mainText&&mainText.textContent===name)mainText.textContent=g.displayName;
      }
      if(!miniAppearance.showRoles){
        grp.querySelectorAll('.annot-pill,.annot-lab').forEach(el=>el.remove());
      }else if(miniAppearance.roleSize!==100){
        const pill=grp.querySelector('.annot-pill'),label=grp.querySelector('.annot-lab');
        if(pill&&label){
          const scale=miniAppearance.roleSize/100;
          const top=Number(pill.getAttribute('y'));
          for(const attr of ['x','width','height','rx','ry']){
            if(pill.hasAttribute(attr))pill.setAttribute(attr,Number(pill.getAttribute(attr))*scale);
          }
          label.setAttribute('y',top+(Number(label.getAttribute('y'))-top)*scale);
        }
      }
      ensureTelemetryHitTarget(grp);
      if(isSelected)appendMiniSelectionMarkers(grp);
      if(kept){
        // The fresh label text is new; move it into a box of its own before the
        // rest of the medallion is reconciled, so the group itself stays put.
        const box=svgEl('g',{class:grp.getAttribute('class')||'node'});
        box.setAttribute('data-label-for',name);
        for(const child of [...grp.children]){
          if(child.__orreryName||child.__orreryNote)box.appendChild(child);
        }
        mergeTelemetryNodeGroup(kept,grp);
        kept.dataset.telemetrySig=sig;
        if(box.childNodes.length){
          kept.__orreryLabelsDetached=true;
          keptLabels.set(name,box);
        }
        return svgEl('g',{'data-telemetry-placeholder':'1'});
      }
      grp.dataset.telemetrySig=sig;
      return grp;
  };

  if(layoutUnchanged&&keptGroups.size===nextMap.size){
    let labelLayer=telemetrySim.gEls.labelLayer||null;
    for(const [name,g] of nextMap){
      const kept=keptGroups.get(name);
      const sig=telemetryNodeSignature(name,g,activeName);
      if(kept&&kept.dataset?.telemetrySig===sig)continue;
      const oldLbl=telemetrySim.gEls.node.get(name)?.lbl||kept.__orreryLabel||null;
      renderTelemetryNode(name,g);
      syncTelemetryPortraitClip(kept,name);
      const newLbl=keptLabels.get(name)||null;
      if(newLbl&&newLbl!==oldLbl){
        if(!labelLayer){
          labelLayer=svgEl('g',{class:'node-labels-layer'});
          telemetrySim.gEls.labelLayer=labelLayer;
          miniSvg.appendChild(labelLayer);
        }
        if(oldLbl&&oldLbl.parentNode===labelLayer)labelLayer.replaceChild(newLbl,oldLbl);
        else{
          if(oldLbl&&typeof oldLbl.remove==='function')oldLbl.remove();
          labelLayer.appendChild(newLbl);
        }
        const entry=telemetrySim.gEls.node.get(name);
        if(entry)entry.lbl=newLbl;
        kept.__orreryLabel=newLbl;
        newLbl.__orreryNodeName=name;
      }
    }
  }else{
  const scratch=svgEl('g');

  // A roster or history refresh must not erase comets and ripples in flight.
  const flights=preservedMailEffects(miniSvg);
  miniSvg.classList.remove('telemetry-network');
  miniSvg.classList.add('telemetry-physics');
  miniSvg.setAttribute('aria-label',subgraph.focusLabel
    ?`Planetarium view for ${subgraph.focusLabel}, ${miniNetworkDepth} hops`
    :'Planetarium physics graph');
  core.createDefs(scratch);
  const previous=telemetrySim.gEls;
  telemetrySim.gEls=core.buildElements(scratch,nextMap,nextEdges,nextSpawn,{
    widthMultiplier:telemetrySim.lwMul,
    render:renderTelemetryNode,
    onEdgeClick:ev=>{
      if(telemetrySim.suppressClick){telemetrySim.suppressClick=false;return;}
      const s=ev.currentTarget?.dataset?.s,t=ev.currentTarget?.dataset?.t;
      if(!s||!t)return;
      const fromG=telemetrySim.gmap.get(s),toG=telemetrySim.gmap.get(t);
      document.dispatchEvent(new CustomEvent('oc:filter-mail-pair',{
        detail:{a:fromG?.displayName||s,b:toG?.displayName||t},
      }));
    },
  });
  core.carryCloudRasters?.(previous,telemetrySim.gEls);
  // The kept groups are still mounted where they were. Swap the old layers for
  // the freshly built ones around them; the groups themselves are never moved.
  const keptSet=new Set(keptGroups.values());
  for(const [name,grp] of keptGroups){
    // A kept group is no longer re-appended above the label layer, so drop the
    // marker that would make the next paint lift the labels under it again.
    delete grp.__orreryAttention;
    const entry=telemetrySim.gEls.node.get(name)||{};
    entry.grp=grp;
    if(keptLabels.has(name))entry.lbl=keptLabels.get(name);
    telemetrySim.gEls.node.set(name,entry);
  }
  let labelLayer=telemetrySim.gEls.labelLayer||null;
  if(!labelLayer&&keptLabels.size){
    labelLayer=svgEl('g',{class:'node-labels-layer'});
    telemetrySim.gEls.labelLayer=labelLayer;
  }
  if(labelLayer){
    for(const [name,box] of keptLabels){
      labelLayer.appendChild(box);
      const entry=telemetrySim.gEls.node.get(name);
      if(entry)entry.lbl=box;
    }
  }
  for(const child of [...miniSvg.children]){
    if(keptSet.has(child)||child.matches('.orrery-comet-flight,.orrery-comet-ripple'))continue;
    child.remove();
  }
  const under=[],freshNodes=[],attention=[];
  for(const child of [...scratch.children]){
    if(child===labelLayer||child.dataset?.telemetryPlaceholder)continue;
    if(child.classList?.contains('node'))(child.__orreryAttention?attention:freshNodes).push(child);
    else under.push(child);
  }
  const keptChildren=[...miniSvg.children].filter(el=>keptSet.has(el));
  const firstKept=keptChildren[0]||null;
  const lastKept=keptChildren[keptChildren.length-1]||null;
  const nodeAnchor=lastKept?lastKept.nextSibling:null;
  for(const el of under)miniSvg.insertBefore(el,firstKept);
  for(const el of freshNodes)miniSvg.insertBefore(el,nodeAnchor);
  if(labelLayer)miniSvg.appendChild(labelLayer);
  attention.forEach(el=>miniSvg.appendChild(el));
  flights.forEach(flight=>miniSvg.appendChild(flight));
  for(const [name,entry] of telemetrySim.gEls.node){
    const box=entry?.lbl||null;
    if(!entry?.grp)continue;
    entry.grp.__orreryLabel=box;
    if(box)box.__orreryNodeName=name;
    syncTelemetryPortraitClip(entry.grp,name);
  }
  }

  const drag=telemetrySim.drag;
  if(drag){
    drag.g=nextMap.get(drag.name);
    if(!drag.g)telemetrySim.drag=null;
    if(drag.moved)syncTelemetryDragFocus(drag.g?drag.name:null);
  }

  // Sync miniMotion positions so external callers / comets can resolve node positions.
  miniMotion.nodes.clear();
  miniMotion.states.clear();
  miniPositions.clear();
  for(const [name,g] of nextMap){
    const entry={name,x:g.x,y:g.y,tx:g.x,ty:g.y,baseX:g.x,baseY:g.y,vx:0,vy:0,opacity:1,targetOpacity:1,removing:false,agent:g._agent||{name:g.displayName||name}};
    miniMotion.states.set(name,entry);
    miniPositions.set(name,entry);
    const el=telemetrySim.gEls?.node?.get(name)?.grp||keptGroups.get(name);
    if(el)miniMotion.nodes.set(name,el);
  }
  miniMotion.active=false;
  syncMotionLoop();
  OC.syncMiniAgentDetail?.(miniMotion.nodes,focusedAgent);
  if(telemetrySim.hoveredNodeName){
    const hg=nextMap.get(telemetrySim.hoveredNodeName);
    const hGrp=miniMotion.nodes.get(telemetrySim.hoveredNodeName);
    if(hg&&hGrp&&(hg.isRemote||hg._agent?.isLocal===false)&&isTelemetryHoverCardsEnabled()){
      showRemoteTelemetryDock(hGrp,hg,telemetrySim.hoveredNodeName);
    }else if(!hg){
      telemetrySim.hoveredNodeName='';
      hideRemoteTelemetryDock(true);
    }
  }

  if(topologyChanged){
    telemetrySim.simCool=1;
    telemetrySim.settledFrames=0;
    // A new layout is followed again, once the person has let go.
    telemetrySim.arranged=Boolean(telemetrySim.drag?.moved);
  }
  resizeTelemetryRolePills();
  const warmSteps=motionIsReduced()?80:(topologyChanged?18:0);
  for(let i=0;i<warmSteps;i++){
    const d=runTelemetryPhysicsStep();
    if(motionIsReduced()&&(d<0.28||telemetrySim.simCool<=0.13))break;
  }
  const moving=!motionIsReduced()&&(telemetrySim.rafId!==null||topologyChanged||telemetrySim.simCool>0.13);
  core.paint(telemetrySim.gmap,telemetrySim.gEls,telemetrySim.nsize,moving);
  applyTelemetryViewBox(telemetryViewFollows(),moving);
  syncWorkingRingLayer();
  if(motionIsReduced()){
    stopTelemetrySim();
  }else if(topologyChanged||telemetrySim.simCool>0.13){
    scheduleTelemetryTick();
  }
  replay?.paint();
  playTelemetryPeerDeliveries(subgraph);
}
function retimeMiniWorkingRings(){
  const now=performance.now();
  for(const name of miniRingPhases.keys()){
    const group=miniMotion.nodes.get(name);
    updateMiniRingPhase(miniRingPhases,name,group,now);
    const ring=group.querySelector('.orrery-motion-ring');
    // The SVG fallback starts again at the saved phase, while the sprite is retimed in place.
    if(!ring.hasAttribute('data-composited-motion'))ring.replaceWith(ring.cloneNode());
  }
  syncWorkingRingLayer();
}
// With one machine on screen the graph keeps its own layout, and gets the same
// machine cloud and name that the multi-machine graph draws.
function drawSoloMachineCloud(slot,defs,layout,dimensions){
  if(!peerPreviewEnabled())return;
  const fixture=peerFixture();
  const raw=typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():fixture.visibleSnapshot();
  if(!raw)return;
  const peerGraph=mailEffects.peerGraph;
  const machine=raw.machines?.find(m=>m?.isLocal&&m.shareable!==false);
  const nodes=[...miniMotion.states].filter(([,state])=>!state.removing)
    .map(([key,state])=>({key,x:state.baseX,y:state.baseY}));
  if(!machine||!nodes.length)return;
  const metrics={
    portraitRadius:12*dimensions.nodeScale,nodeAbove:dimensions.nodeAbove,
    captionTop:dimensions.captionTop,captionHeight:dimensions.captionHeight,
    captionWidth:dimensions.captionWidth,
  };
  const cloud=peerGraph.computeMachineCloud(machine,nodes,'soft-hull',{metrics,hullPad:11});
  peerGraph.placeCloudLabels([cloud],new Map(nodes.map(node=>[node.key,node])),[],{metrics,labelFontSize:9.5});
  // This graph is not refitted around the name, so keep the name inside it.
  const label=cloud.label;
  if(label){
    label.x=Math.max(4,Math.min(label.x,layout.width-label.width-4));
    label.y=Math.max(4,Math.min(label.y,layout.height-label.height-4));
  }
  const cloudLayer=svgEl('g',{class:'orrery-peer-cloud-layer'});
  drawPeerCloud(cloudLayer,cloud,null,defs,false);
  const labelLayer=svgEl('g',{class:'orrery-peer-label-layer'});
  drawPeerCloudLabel(labelLayer,cloud);
  slot.append(cloudLayer,labelLayer);
}
function renderMini({recenter=false}={}){
  if(paneWindow&&!paneMailRail?.classList.contains('mail-phone-open')&&!planetarium?.contains(miniViewport))return;
  scheduleArrivalPositions(miniMotion);
  if(miniMode!=='orrery'){
    delete miniSvg.dataset.lineage;
    delete miniMotion.lineageRenderSignature;
    syncMiniGraphHeight();
  }
  if(miniMode==='telemetry'){
    if(telemetryCoreAvailable()){
      renderTelemetryMini({recenter});
      return;
    }
    stopTelemetrySim({unmount:true});
    const coreCoolingDown=telemetryCoreState==='failed'&&Date.now()<telemetryCoreRetryAt;
    if(!coreCoolingDown){
      ensureTelemetryCore().then(ok=>{
        if(miniMode==='telemetry')renderMini({recenter:ok?true:recenter});
      });
    }
  }else{
    stopTelemetrySim({unmount:true});
  }
  if(miniMode==='orrery'){
    renderMiniLineage(recenter);
    return;
  }
  if(peerPreviewEnabled()&&renderPeerMini({recenter})){
    return;
  }
  if(miniSvg.classList.contains('peer-preview-graph'))clearPeerMiniState();
  const focusedEdge=focusedEdgeKey(miniSvg);
  const focusedAgent=miniAgentName(document.activeElement);
  miniViewport.classList.remove('orrery-mode');
  const width=miniViewport.clientWidth||miniWidth,height=miniViewport.clientHeight||miniHeight;
  const resized=width!==miniWidth||height!==miniHeight;
  miniWidth=width;miniHeight=height;
  const resetView=resized||recenter||!miniMotion.initialized;
  if(resetView)miniViewAdjusted=false;
  // Keep a restarting or exiting node through stale roster snapshots.
  const agents=new Map(liveAgents.filter(agent=>agent?.name).map(agent=>[agent.name,agent]));
  const visibleActions=[];
  for(const agent of OC.graphPendingAgents()){
    if(!agent)continue;
    if(!agents.has(agent.name))agents.set(agent.name,agent);
    if(miniMotion.nodes.has(agent.name))visibleActions.push(agent.name);
  }
  const {layout,dimensions,zoom}=fitMiniScene([...agents.values()],width,height,visibleActions);
  miniDefaultZoom=zoom;
  miniMaxZoom=Math.max(MINI_MAX_ZOOM,zoom*1.25);
  miniZoom=miniViewAdjusted?Math.min(miniMaxZoom,miniZoom):zoom;
  const flights=preservedMailEffects(miniSvg);
  miniSvg.replaceChildren();
  const previous=miniMotion.layoutDimensions;
  const geometryChanged=previous&&(previous.width!==layout.width||previous.height!==layout.height);
  prepareMotion(miniMotion,layout,resized||recenter||geometryChanged,dimensions);
  miniSvg.setAttribute('viewBox',`0 0 ${layout.width} ${layout.height}`);
  paintMiniZoom();
  miniSvg.classList.toggle('telemetry-network',Boolean(layout.networkFocus));
  miniSvg.setAttribute('aria-label',layout.networkFocus
    ?`Focus network for ${layout.networkFocus}, ${miniNetworkDepth} hops`
    :FOCUS_OVERVIEW_LABEL);
  const defs=svgEl('defs');
  miniSvg.appendChild(defs);
  const soloCloud=miniSvg.appendChild(svgEl('g',{class:'orrery-solo-cloud'}));
  miniSvg.appendChild(svgEl('g',{class:'orrery-history-layer'}));
  const spawnLayer=drawSpawnEdges(miniSvg,layout);
  miniSvg.appendChild(svgEl('g',{class:'orrery-comm-layer'}));
  const nodes=svgEl('g',{class:'orrery-node-layer'});
  let index=0;
  const ringTime=performance.now(),visibleRings=new Set();
  miniMotion.nodes.clear();
  miniMotion.states.forEach((state,name)=>{
    const group=drawMiniAgent(nodes,defs,{
      ...state,x:state.baseX,y:state.baseY,
    },index++,dimensions);
    if(!state.removing){
      updateMiniRingPhase(miniRingPhases,name,group,ringTime);
      if(group.classList.contains('is-working'))visibleRings.add(name);
    }
    miniMotion.nodes.set(name,group);
  });
  pruneMiniRingPhases(miniRingPhases,visibleRings);
  miniSvg.appendChild(nodes);
  drawSoloMachineCloud(soloCloud,defs,layout,dimensions);
  flights.forEach(flight=>miniSvg.appendChild(flight));
  miniMotion.spawnEdges=[...spawnLayer.querySelectorAll('.orrery-spawn-edge')];
  renderMailHistory();
  syncGraphSelection();
  refreshCommEdges();
  OC.syncMiniAgentDetail?.(miniMotion.nodes,focusedAgent);
  restoreEdgeFocus(miniSvg,focusedEdge);
  if(!layout.positions.has(miniHoveredAgent))miniHoveredAgent='';
  miniFocusedAgent=miniKeyboardAgentName(document.activeElement);
  syncMiniEdgeHighlight();
  if(!miniViewAdjusted&&(resetView||geometryChanged))centerMiniViewport();
  syncWorkingRingLayer();
  syncMotionLoop();
}
/* Both Lineage surfaces use the same layout and drawing. */
const LINEAGE_LABEL='Lineage of agents, with their parents above them';
// Keep Lineage-specific controls in a separate synced preference, so older
// Cockpit versions editing the shared mini appearance cannot erase them.
const LINEAGE_APPEARANCE_KEY='oc-mini-lineage-appearance-v1';
function readLineageAppearance(){
  if(typeof OrreryLineage==='undefined')return {shape:'curved',widthMode:'standard',width:1.5,backgroundOpacity:100};
  try{return OrreryLineage.normalizeAppearance(JSON.parse(localStorage.getItem(LINEAGE_APPEARANCE_KEY)));}
  catch(_){return OrreryLineage.normalizeAppearance(null);}
}
let lineageAppearance=readLineageAppearance();
function syncLineageAppearancePanel(){
  if(!miniAppearancePanel)return;
  for(const input of miniAppearancePanel.querySelectorAll('[data-lineage-appearance]')){
    const key=input.dataset.lineageAppearance;
    input.value=lineageAppearance[key];
    if(input.type==='range'){
      if(key==='width')input.disabled=lineageAppearance.widthMode!=='fixed';
      const text=`${lineageAppearance[key]}${key==='width'?' px':' %'}`;
      input.nextElementSibling.value=text;
      input.setAttribute('aria-valuetext',text);
    }
  }
}
function paintLineageAppearance(target){
  if(!target)return;
  target.dataset.lineageWidthMode=lineageAppearance.widthMode;
  target.style.setProperty('--lineage-link-width',`${lineageAppearance.width}px`);
  target.style.setProperty('--lineage-background-opacity',lineageAppearance.backgroundOpacity/100);
}
function applyLineageAppearance(saved,{persist=false}={}){
  const previous=lineageAppearance;
  lineageAppearance=OrreryLineage.normalizeAppearance(saved);
  if(persist){
    try{localStorage.setItem(LINEAGE_APPEARANCE_KEY,JSON.stringify(lineageAppearance));}catch(_){}
  }
  syncLineageAppearancePanel();
  paintLineageAppearance(miniSvg);
  paintLineageAppearance(planetSvg);
  // Changing opacity/width is CSS-only, including the cached background bitmap.
  // Changing shape invalidates both render signatures and reuses the Mail paths.
  if(previous.shape!==lineageAppearance.shape){
    if(miniMode==='orrery')renderMini();
    renderPlanetarium();
  }
}
let lineageMailLines=false;
function syncLineageMailSelection(target,group){
  const key=group?.dataset.partyKey||group?.dataset.agent;
  for(const edge of target.querySelectorAll('.lineage-mail-layer .orrery-mail-edge')){
    const {edgeFromKey,edgeToKey}=edge.dataset;
    edge.classList.toggle('is-selected-mail',Boolean(key)&&(key===edgeFromKey||key===edgeToKey));
  }
}
function lineageMailButton(mini){
  const mail=document.createElement('button');
  mail.type='button';
  mail.className=mini?'oc-btn oc-btn--standard mini-lineage-mail':'oc-btn oc-btn--s lineage-mail-toggle';
  mail.innerHTML=OrreryIcons.markup('mail');
  mail.title='Show Mail lines';
  mail.setAttribute('aria-label',mail.title);
  mail.setAttribute('aria-pressed',String(lineageMailLines));
  mail.addEventListener('click',()=>{
    lineageMailLines=!lineageMailLines;
    miniMailButton?.setAttribute('aria-pressed',String(lineageMailLines));
    planetarium?.querySelector('.lineage-mail-toggle')?.setAttribute('aria-pressed',String(lineageMailLines));
    if(mini)renderMini();
    else renderPlanetarium();
  });
  return mail;
}
const miniMailMenu=document.getElementById('gooWrap');
const miniMailButton=miniMailMenu?lineageMailButton(true):null;
miniMailMenu?.before(miniMailButton);

function lineageRoster(includeMail){
  const context=collectPeerLocalContext({includeLinks:includeMail});
  const fixture=peerFixture();
  const raw=peerPreviewEnabled()
    &&(typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():fixture.visibleSnapshot());
  if(raw){
    const snapshot=mailEffects.peerGraph.composePeerGraphSnapshot(raw,context,fixture);
    const model=mailEffects.peerGraph.buildPeerGraphModel(includeMail?snapshot:{...snapshot,messages:[]},fixture);
    return {
      multi:model.machines.length>1,
      all:model.agents,
      machines:model.machines,
      deliveries:snapshot.messages,
      remoteMachines:peerRemoteMachineIds(snapshot),
      agents:model.agents.map(agent=>({
        key:agent.party_key,name:agent.name,machine:agent.machine_id,source:agent,
      })),
      mail:model.edges.filter(edge=>!edge.isSpawn||edge.count>0)
        .map(edge=>({...edge,isSpawn:false})),
    };
  }
  const agents=context?context.agents:[];
  return {
    multi:false,
    all:agents,
    machines:[{id:'local',isLocal:true,aliases:agents.flatMap(a=>[a.machine_id,a.mail_instance_id])}],
    agents:agents.map(agent=>({
      key:agent.name,name:agent.name,machine:'local',source:agent,
    })),
    mail:(context?.mailEdges||[]).map(edge=>({
      ...edge,key:pairKey(edge.a,edge.b),isLocalOnly:true,
    })),
  };
}
function lineageMachineColor(machine,rasterTarget){
  const spec=machine.isLocal
    ?resolveMultiMachineLocalColorSpec(machine)
    :resolvePeerMachineStyleColor(machine,null,machine.tone_token||'peer-a');
  const color=spec?.hex||'var(--amber)';
  if(!rasterTarget||!/var\(|\b(currentColor|inherit|unset|revert)\b/i.test(color))return color;
  // The standalone SVG image cannot read the cockpit's CSS variables.
  const sample=svgEl('g',{fill:color});
  rasterTarget.appendChild(sample);
  const resolved=getComputedStyle(sample).fill;
  sample.remove();
  return resolved;
}
function lineageAgentDisplay(agent,multi){
  const working=agent.running!==false&&shownState(agent)==='work'&&agent.presence_observed!==false;
  const display=[
    agent.name,agent.running,agent.presence_observed,stateOf(agent),stateGlyph(agent),roleOf(agent),
    agent.provider,agent.locality,agent.program,agent.cmd,agent.model,agent.model_raw,
    agent.isLocal===false?'':OC.pendingAgentAction(agent.name),
    working?OC.decodeRingValues(agent.decode_tps):null,
  ];
  if(multi){
    display.push(
      agent.isLocal,agent.synthetic,agent.machine_id,agent.machine_name,agent.machine_slug,
      agent.peer_label,agent.qualified_name,agent.machine_pattern_id,agent.machine_color,
      agent.act_state==='unknown',agent.address_confirmation?.status,
      typeof agent.work_disp==='string'?agent.work_disp.trim():'',peerContextLabel(agent),
    );
  }
  return display;
}
function renderLineage(surface,roster,includeMail=false){
  const {target,nebula}=surface,mini=surface===miniMotion;
  paintLineageAppearance(target);
  const roleScale=mini?miniAppearance.roleSize/100:1;
  const machines=new Map(roster.machines.map(machine=>[machine.id,machine]));
  const colors=new Map(roster.machines.map(machine=>[machine.id,lineageMachineColor(machine,nebula?target:null)]));
  const byKey=new Map(roster.agents.map(item=>[item.key,item]));
  const parents=OrreryLineage.resolveParents(
    roster.agents,
    roster.machines.map(m=>({id:m.id,aliases:m.aliases||[m.mail_instance_id],
      labels:[m.id,m.mail_instance_id,m.peer_id,m.peer_label,m.slug,m.name]})),
    {
      stateOf:({source})=>source.parent_state,
      partyOf:({source})=>source.parent_party,
      addressOf:({source})=>source.isLocal===false||source.parent_state==='child'&&source.parent_agent
        ?source.parent_agent:parentNameOf(source),
    },
  );
  const ordered=[...roster.agents].sort((a,b)=>
    Number(Boolean(machines.get(b.machine)?.isLocal))-Number(Boolean(machines.get(a.machine)?.isLocal))
    ||a.name.localeCompare(b.name)).map(item=>item.key);
  const prefs=roster.multi?peerFixture().getPreferences():null;
  // Mini already shows the family curve. Don't paint a second line over it.
  const mail=mini?roster.mail.filter(({a,b})=>parents.get(a)!==b&&parents.get(b)!==a):roster.mail;
  // Poll payloads carry timestamps, raw context counts and Mail metadata that
  // can change without changing anything drawn in the dialog.
  const signature=JSON.stringify([
    window.AGENTSTACK_DSH_ENABLED,
    includeMail,lineageAppearance.shape,miniAppearance.showRoles,roleScale,document.documentElement.dataset.colorTheme,prefs?.localBadge,
    roster.machines.map(m=>[m.id,m.name,m.slug,m.isLocal,m.peer_label,m.tone_token,m.connection?.state,colors.get(m.id)]),
    ordered.map(key=>[key,parents.get(key),lineageAgentDisplay(byKey.get(key).source,roster.multi)]),
    mail.map(edge=>[edge.key,edge.count,edge.live,edge.crossMachine,edge.isLocalOnly,edge.remapped,
      edge.origPairs?.map(pair=>pair.key)]),
  ]);
  if(signature===surface.lineageRenderSignature)return;
  surface.lineageRenderSignature=signature;

  const focusedAgent=[...surface.nodes].find(([,group])=>group===document.activeElement)?.[0];
  const focusedEdge=focusedEdgeKey(target);
  const flights=preservedMailEffects(target);
  const names=roster.agents.map(item=>item.name);
  const shared=new Set(names.filter((name,i)=>names.indexOf(name)!==i));
  const displayName=item=>shared.has(item.name)
    ?`${item.name}@${machines.get(item.machine)?.slug||machines.get(item.machine)?.name||''}`:item.name;
  const nameSize=roster.multi?11.5:15;
  const seatScale=roster.multi?1.3:1.1;
  const captionWidth=roster.multi?130:152;
  const font=getComputedStyle(target).getPropertyValue('--rail-sans').trim()||'sans-serif';
  let nameWidth=captionWidth;
  if(miniCaptionMeasure){
    miniCaptionMeasure.font=`600 ${nameSize}px ${font}`;
    nameWidth=Math.max(0,...ordered.map(key=>miniCaptionMeasure.measureText(displayName(byKey.get(key))).width));
  }
  const slot=Math.min(176,Math.max(104,Math.ceil(Math.min(captionWidth,nameWidth)*seatScale)+12));
  if(target.contains(telemetrySim.remoteDockAnchor))hideRemoteTelemetryDock(true);
  if(nebula){
    for(const child of [...target.children]){
      if(child!==nebula.element)child.remove();
    }
  }else target.replaceChildren();
  const plan=OrreryLineage.layout(ordered,parents,{compact:mini,slot});
  const positions=new Map();
  plan.positions.forEach((spot,key)=>{
    const agent=byKey.get(key).source;
    positions.set(key,{
      x:spot.x,y:spot.y,agent,
      working:agent.running!==false&&shownState(agent)==='work'&&agent.presence_observed!==false&&
        (agent.isLocal===false||!OC.pendingAgentAction(agent.name)),
    });
  });
  const dims={...PLANET,width:plan.width,height:plan.height,nodeScale:1.3,showRoles:miniAppearance.showRoles};
  prepareMotion(surface,{width:plan.width,height:plan.height,positions,parentOf:parents},true,dims);
  surface.parentOf=parents;
  // A Mail event names a local agent; its seat is found by name and machine.
  surface.states.forEach((state,key)=>{state.machine=machines.get(byKey.get(key).machine);});
  target.setAttribute('viewBox',`0 0 ${plan.width} ${plan.height}`);
  target.classList.toggle('peer-preview-graph',roster.multi);

  const idPrefix=mini?'mini-lineage':'full-lineage';
  const defs=svgEl('defs'),ground=svgEl('g',{class:'lineage-ground'}),
    mailLayer=svgEl('g',{class:'lineage-mail-layer'}),links=svgEl('g',{class:'lineage-links'}),
    nodes=svgEl('g',{class:'orrery-node-layer'});
  const machineOf=key=>byKey.get(key).machine;
  const nebulaScene={width:plan.width,height:plan.height,positions:plan.positions,
    parents,machineOf,colors,idPrefix};
  if(nebula)nebula.update(nebulaScene);
  else{
    const background=svgEl('g',{class:'lineage-background','aria-hidden':'true'});
    ground.appendChild(background);
    OrreryLineage.drawNebula(svgEl,{...nebulaScene,defs,layer:background});
  }
  if(plan.dividerY!==null&&plan.roots.length){
    ground.appendChild(svgEl('line',{x1:40,x2:plan.width-40,y1:plan.dividerY,y2:plan.dividerY,stroke:'var(--hair)'}));
    const note=svgEl('text',{class:'lineage-loners',x:40,y:plan.dividerY+18,fill:'var(--ink-faint)','font-size':13});
    note.textContent='No parent or child';
    ground.appendChild(note);
  }
  OrreryLineage.drawLinks(svgEl,{layer:links,positions:plan.positions,parents,
    nameOf:key=>byKey.get(key).name,machineOf,shape:lineageAppearance.shape});
  if(includeMail)for(const edge of mail){
    const from=positions.get(edge.a),to=positions.get(edge.b);
    if(!from||!to)continue;
    const line=drawPeerMailEdge(mailLayer,edge,from,to,positions,dims,true);
    let d;
    if(parents.get(edge.b)===edge.a)d=OrreryLineage.linkPath(from,to,lineageAppearance.shape);
    else if(parents.get(edge.a)===edge.b)d=OrreryLineage.linkPath(to,from,lineageAppearance.shape);
    else d=OrreryLineage.mailPath(from,to);
    line.querySelectorAll('path').forEach(path=>path.setAttribute('d',d));
    line.querySelector('.orrery-mail-edge-core').style.stroke='var(--amber)';
  }

  surface.nodes.clear();
  surface.spawnEdges=[];
  surface.edgeOffsets=new Map();
  const ringTime=performance.now(),visibleRings=new Set();
  let index=0;
  surface.states.forEach((state,key)=>{
    const spot=plan.positions.get(key),item=byKey.get(key);
    // The seat scales the whole agent about its centre; motion owns the inner group.
    const scale=spot.scale*seatScale;
    const seat=svgEl('g',{class:'lineage-seat',
      transform:`translate(${spot.x} ${spot.y}) scale(${scale}) translate(${-spot.x} ${-spot.y})`});
    let group;
    if(roster.multi){
      const machine=machines.get(item.machine);
      group=drawPeerMiniAgent(seat,defs,{agent:item.source,machine,x:spot.x,y:spot.y,captionWidth:126},
        dims,prefs,roster.all,new Set(),true,index++,idPrefix);
      // Machines have no icon of their own: a shared name says where it runs.
      if(shared.has(item.name)){
        const caption=group.querySelector('.orrery-caption-name');
        if(caption)caption.textContent=displayName(item);
      }
    }else{
      group=drawPlanetAgent(seat,defs,{...state,x:spot.x,y:spot.y},index++,idPrefix,dims);
    }
    if(mini){
      group.classList.add('mini-agent');
      if(!roster.multi||item.source.isLocal!==false&&!item.source.synthetic)OC.bindMiniAgentDetail?.(group);
      updateMiniRingPhase(miniRingPhases,key,group,ringTime);
      if(group.classList.contains('is-working'))visibleRings.add(key);
    }
    const caption=group.querySelector('foreignObject');
    if(caption){
      const width=spot.loner?captionWidth:Math.min(captionWidth,(slot-12)/scale);
      caption.setAttribute('x',spot.x-width/2);
      caption.setAttribute('width',width);
      const roleHeight=roster.multi?13:15;
      caption.setAttribute('height',Math.max(38,(roster.multi?15:19)+roleHeight*roleScale));
      const name=caption.querySelector('.orrery-caption-name');
      if(name&&roster.multi){name.style.fontSize=nameSize+'px';name.style.lineHeight='15px';}
      const role=caption.querySelector('.orrery-caption-role');
      if(role&&roster.multi){
        role.style.fontSize='calc(9.5px * var(--mini-role-scale,1))';
        role.style.lineHeight='calc(13px * var(--mini-role-scale,1))';
      }
    }
    surface.nodes.set(key,group);
    nodes.appendChild(seat);
  });
  target.prepend(defs);
  target.append(ground,mailLayer,links,nodes,...flights);
  syncGraphSelection(surface);
  if(mini){
    pruneMiniRingPhases(miniRingPhases,visibleRings);
    OC.syncMiniAgentDetail?.(surface.nodes,focusedAgent);
  }
  if(focusedAgent)surface.nodes.get(focusedAgent)?.focus({preventScroll:true});
  restoreEdgeFocus(target,focusedEdge);
  syncMotionLoop();
  return {colors,machines:roster.multi?roster.machines:[]};
}

function renderMiniLineage(recenter){
  miniViewport.classList.add('orrery-mode');
  miniSvg.classList.remove('telemetry-network');
  miniSvg.dataset.lineage='1';
  miniSvg.setAttribute('aria-label',LINEAGE_LABEL);
  for(const key of ['peerCloudStyle','peerGraphMode','peerViewport'])delete miniSvg.dataset[key];
  peerLastLayout=null;
  const roster=lineageRoster(lineageMailLines);
  renderLineage(miniMotion,roster,lineageMailLines);
  syncMiniGraphHeight();
  const width=miniViewport.clientWidth||miniWidth,height=miniViewport.clientHeight||miniHeight;
  if(recenter||width!==miniWidth||height!==miniHeight){
    miniViewAdjusted=false;
    miniZoom=1;
  }
  miniWidth=width;miniHeight=height;
  if(roster.deliveries)playNewPeerDeliveries(roster.deliveries,peerFixture(),null,roster.remoteMachines);
  const scene=miniMotion.layoutDimensions;
  const fitScale=Math.min(width/scene.width,height/scene.height);
  miniDefaultZoom=1;miniMaxZoom=Math.max(MINI_MAX_ZOOM,.65/fitScale);
  paintMiniZoom();
  syncWorkingRingLayer();
}

function renderPlanetarium(){
  if(!planetarium?.classList.contains('on')||planetSvg.hasAttribute('hidden'))return;
  scheduleArrivalPositions(planetMotion);
  const result=renderLineage(planetMotion,lineageRoster(lineageMailLines),lineageMailLines);
  if(!result)return;
  syncWorkingRingLayer(planetMotion);
  const {colors,machines}=result;
  planetarium.querySelector('.lineage-legend').replaceChildren(
    ...machines.map(machine=>{
      const item=document.createElement('span'),dot=document.createElement('span');
      item.style.cssText='display:inline-flex;align-items:center;gap:6px;margin-right:14px';
      dot.style.cssText=`width:9px;height:9px;border-radius:50%;background:${colors.get(machine.id)}`;
      item.append(dot,String(machine.name||machine.slug||''));
      return item;
    }));
}

function ensurePlanetarium(){
  if(planetarium)return;
  planetarium=document.createElement('div');
  planetarium.className='overlay orrery-planetarium';
  planetarium.id='planetariumOverlay';
  planetarium.setAttribute('role','dialog');
  planetarium.setAttribute('aria-modal','true');
  planetarium.setAttribute('aria-labelledby','planetariumTitle');
  planetarium.setAttribute('aria-hidden','true');
  const panel=document.createElement('section');
  panel.className='planetarium-panel';
  const head=document.createElement('header');
  head.className='planetarium-head';
  const title=document.createElement('div');
  title.id='planetariumTitle';
  title.className='planetarium-title';
  title.textContent='Lineage';
  const legend=document.createElement('div');
  legend.className='lineage-legend';
  legend.style.cssText='font-size:12px;color:var(--ink-dim)';
  const mail=lineageMailButton(false);
  mail.style.marginLeft='auto';
  const close=document.createElement('button');
  close.type='button';
  close.className='oc-btn oc-btn--s lineage-close';
  close.innerHTML=OrreryIcons.markup('close');
  close.title='Close Lineage';
  close.setAttribute('aria-label',close.title);
  close.setAttribute('data-tour-keep-visible','');
  close.addEventListener('click',closePlanetarium);
  head.append(title,legend,mail,close);
  planetSvg=svgEl('svg',{
    class:'planetarium-svg',
    viewBox:`0 0 ${PLANET.width} ${PLANET.height}`,
    role:'group',
    'aria-label':LINEAGE_LABEL,
    'data-lineage':'1',
  });
  planetMotion=createMotionSurface(planetSvg,PLANET);
  planetMotion.nebula=OrreryLineage.createNebulaLayer(svgEl,planetSvg);
  planetSvg.appendChild(planetMotion.nebula.element);
  panel.append(head,planetSvg);
  new ResizeObserver(()=>syncWorkingRingLayer(planetMotion)).observe(planetSvg);
  planetarium.appendChild(panel);
  planetarium.addEventListener('mousedown',event=>{
    if(event.target===planetarium)closePlanetarium();
  });
  document.body.appendChild(planetarium);
}
function openPlanetarium(){
  if(window.OrreryLineage)openGraphDialog('Lineage');
}
function openFullGraph(){
  if(miniMode==='orrery')openPlanetarium();
  else openGraphDialog(miniMode==='network'?'Focus':'Planetarium',true);
}
function openGraphDialog(title,useMini=false){
  ensurePlanetarium();
  if(planetarium.classList.contains('on'))return;
  planetLastFocus=document.activeElement;
  planetarium.querySelector('.planetarium-title').textContent=title;
  planetarium.querySelector('.lineage-legend').hidden=useMini;
  planetarium.querySelector('.lineage-mail-toggle').hidden=useMini;
  const close=planetarium.querySelector('.lineage-close');
  close.title=`Close ${title}`;
  close.setAttribute('aria-label',close.title);
  planetSvg.toggleAttribute('hidden',useMini);
  if(useMini)planetSvg.after(miniViewport);
  planetarium.classList.add('on');
  planetarium.setAttribute('aria-hidden','false');
  document.dispatchEvent(new CustomEvent('oc:planetarium-opened'));
  if(useMini)renderMini({recenter:true});
  else renderPlanetarium();
  close.focus();
  if(useMini&&miniMode==='telemetry'){
    const generation=++replayGeneration;
    import('./planetarium_replay.js').then(({mount})=>{
      if(generation!==replayGeneration)return;
      replay=mount({panel:planetarium.querySelector('.planetarium-panel'),svg:miniSvg,
        sim:telemetrySim,local:()=>liveAgents,record:toTelemetryNodeRecord,
        reduced:motionIsReduced,
        ask:grp=>{
          drawStateGlyph(grp,{glyph:'?',glyphStartedAt:performance.now(),x:0,y:0},false);
          return grp.lastElementChild;
        },
        deliver:(e,hold)=>showMailDelivery(miniMotion,e.from,e.to,e,hold),
        clearMail:()=>{
          miniMotion.arrivals.clear();
          miniMotion.ripples.clear();
          miniSvg.querySelectorAll('.orrery-comet-flight,.orrery-comet-ripple').forEach(el=>el.remove());
        },
        dust:name=>{
          const group=telemetrySim.gEls?.node?.get(name)?.grp;
          if(group)window.OrreryExitDust?.play(group,miniSvg.closest('.mini-graph-scroll')||miniSvg);
        },
        refresh:(recenter=false)=>renderMini({recenter})});
      renderMini({recenter:true});
    }).catch(err=>console.warn('Planetarium replay unavailable',err));
  }
}
function closePlanetarium(){
  if(!planetarium||!planetarium.classList.contains('on'))return;
  ++replayGeneration;
  replay?.dispose();
  replay=null;
  if(planetarium.contains(telemetrySim.remoteDockAnchor))hideRemoteTelemetryDock(true);
  planetarium.classList.remove('on');
  planetarium.setAttribute('aria-hidden','true');
  syncWorkingRingLayer(planetMotion);
  if(planetSvg.hasAttribute('hidden')){
    miniGraphDivider.before(miniViewport);
    renderMini({recenter:true});
  }else{
    delete planetMotion.lineageRenderSignature;
    preservedMailEffects(planetSvg).forEach(effect=>effect.remove());
    planetMotion.arrivals.clear();
    planetMotion.active=false;planetMotion.initialized=false;
    planetMotion.states.clear();planetMotion.positions.clear();
    planetMotion.nodes.clear();planetMotion.spawnEdges=[];
    if(miniMode==='orrery')renderMini();
  }
  syncMotionLoop();
  const restoreTarget=planetLastFocus&&planetLastFocus.isConnected&&
    planetLastFocus!==document.body
    ?planetLastFocus:(document.getElementById('gooAnchor')||null);
  if(restoreTarget)restoreTarget.focus();
  document.dispatchEvent(new CustomEvent('oc:planetarium-closed'));
}

function recipientNames(message){
  const recipients=Array.isArray(message.recipients)?message.recipients:[];
  return [...new Set([message.recipient,...recipients].map(recipient=>
    typeof recipient==='string'?recipient:recipient?.name||recipient?.recipient).filter(Boolean))];
}
function senderName(message){
  return typeof message.sender==='string'
    ?message.sender:message.sender&&message.sender.name;
}
function timestampMs(value){
  if(typeof value==='number'&&Number.isFinite(value)){
    return value>1e12?value:value*1000;
  }
  if(typeof value==='string'&&value.trim()){
    const numeric=Number(value);
    if(Number.isFinite(numeric))return numeric>1e12?numeric:numeric*1000;
    const parsed=Date.parse(value);
    if(Number.isFinite(parsed))return parsed;
  }
  return null;
}
function observedMailTime(message,serverNowMs){
  const sentAt=timestampMs(message.ts||message.created_ts);
  if(sentAt===null)return Date.now();
  if(serverNowMs!==null){
    const age=Math.max(0,serverNowMs-sentAt);
    return Date.now()-age;
  }
  return Math.min(Date.now(),sentAt);
}
function pairKey(a,b){
  return a.localeCompare(b)<=0?`${a}\u001f${b}`:`${b}\u001f${a}`;
}
function rememberEdgeSubjects(messages){
  for(const message of messages||[]){
    const sender=senderName(message);
    if(typeof sender!=='string'||!sender)continue;
    const ts=timestampMs(message.ts||message.created_ts)??Date.now();
    const id=Number(message.id)||0;
    const subject=String(message.subject||'').trim()||'(No subject)';
    for(const recipient of recipientNames(message)){
      if(typeof recipient!=='string'||recipient===sender)continue;
      const key=pairKey(sender,recipient),prior=latestEdgeSubjects.get(key);
      if(prior&&(prior.ts>ts||prior.ts===ts&&prior.id>=id))continue;
      latestEdgeSubjects.delete(key);
      latestEdgeSubjects.set(key,{ts,id,subject});
    }
  }
  while(latestEdgeSubjects.size>512)latestEdgeSubjects.delete(latestEdgeSubjects.keys().next().value);
}
function loadEdgeSubjects(agent){
  if((edgeSubjectFetches.get(agent)||0)>Date.now())return;
  edgeSubjectFetches.delete(agent);
  edgeSubjectFetches.set(agent,Date.now()+30000);
  if(edgeSubjectFetches.size>64)edgeSubjectFetches.delete(edgeSubjectFetches.keys().next().value);
  const query=new URLSearchParams({limit:100,agent});
  fetch('/telemetry/mail/recent?'+query,{cache:'no-store'})
    .then(response=>response.ok?response.json():null)
    .then(data=>{
      if(!Array.isArray(data?.messages))return;
      rememberEdgeSubjects(data.messages);
      syncMiniEdgeSubject();
    }).catch(()=>{});
}
function syncMiniEdgeSubject(){
  if(!miniEdgeSubjectTip)return;
  const hover=miniEdgePointer&&document.elementFromPoint(miniEdgePointer.x,miniEdgePointer.y);
  const candidate=hover?.closest('.orrery-mail-edge')||
    (document.activeElement?.matches('.orrery-mail-edge:focus-visible')?document.activeElement:null);
  const edge=miniSvg.contains(candidate)?candidate:null;
  const isPeerEdge=Boolean(edge&&edge.dataset.edgeFromKey&&edge.dataset.edgeToKey);
  const key=edge?(isPeerEdge
    ?pairKey(edge.dataset.edgeFromKey,edge.dataset.edgeToKey)
    :pairKey(edge.dataset.edgeFrom,edge.dataset.edgeTo)):'';
  const subject=isPeerEdge?peerEdgeSubjects.get(key):latestEdgeSubjects.get(key)?.subject;
  if(key!==miniEdgeSubjectKey){
    miniEdgeSubjectKey=key;
    clearTimeout(miniEdgeSubjectTimer);
    if(edge&&!subject&&!isPeerEdge&&!peerPreviewEnabled()){
      const {edgeFrom,edgeTo}=edge.dataset;
      miniEdgeSubjectTimer=setTimeout(()=>{
        loadEdgeSubjects(edgeFrom);
        loadEdgeSubjects(edgeTo);
      },140);
    }
  }
  if(describedMiniEdge!==edge||!subject){
    describedMiniEdge?.removeAttribute('aria-describedby');
    describedMiniEdge=null;
  }
  miniEdgeSubjectTip.hidden=!subject;
  if(!subject)return;
  if(describedMiniEdge!==edge){
    edge.setAttribute('aria-describedby',miniEdgeSubjectTip.id);
    describedMiniEdge=edge;
  }
  if(miniEdgeSubjectTip.textContent!==subject)miniEdgeSubjectTip.textContent=subject;
  const bounds=miniViewport.getBoundingClientRect(),anchor=edge.getBoundingClientRect();
  const point=hover?.closest('.orrery-mail-edge')===edge?miniEdgePointer:
    {x:anchor.left+anchor.width/2,y:anchor.top+anchor.height/2};
  const w=miniEdgeSubjectTip.offsetWidth,h=miniEdgeSubjectTip.offsetHeight;
  const px=point.x-bounds.left,py=point.y-bounds.top;
  const positions=[[px+10,py-h-10],[px-w-10,py-h-10],[px+10,py+10],[px-w-10,py+10]]
    .map(([x,y])=>[Math.max(8,Math.min(bounds.width-w-8,x)),Math.max(8,Math.min(bounds.height-h-8,y))]);
  const nodes=[...miniMotion.nodes.values()].map(node=>node.getBoundingClientRect());
  const [x,y]=positions.find(([left,top])=>nodes.every(rect=>
    bounds.left+left+w<=rect.left||bounds.left+left>=rect.right||
    bounds.top+top+h<=rect.top||bounds.top+top>=rect.bottom))||positions[0];
  miniEdgeSubjectTip.style.left=x+'px';
  miniEdgeSubjectTip.style.top=y+'px';
}
function installMiniEdgeSubject(){
  miniEdgeSubjectTip=document.createElement('div');
  miniEdgeSubjectTip.className='mini-edge-subject';
  miniEdgeSubjectTip.id='miniEdgeSubject';
  miniEdgeSubjectTip.setAttribute('role','tooltip');
  miniEdgeSubjectTip.hidden=true;
  miniViewport.appendChild(miniEdgeSubjectTip);
  miniSvg.addEventListener('pointermove',event=>{
    miniEdgePointer=event.pointerType==='touch'?null:{x:event.clientX,y:event.clientY};
    syncMiniEdgeSubject();
  });
  miniSvg.addEventListener('pointerleave',()=>{
    miniEdgePointer=null;
    syncMiniEdgeSubject();
  });
  miniSvg.addEventListener('focusin',syncMiniEdgeSubject);
  miniSvg.addEventListener('focusout',()=>queueMicrotask(syncMiniEdgeSubject));
  miniScroll.addEventListener('scroll',syncMiniEdgeSubject,{passive:true});
}
function recordMessages(messages,serverNowMs=null){
  rememberEdgeSubjects(messages);
  const now=Date.now();
  (messages||[]).forEach(message=>{
    const from=senderName(message);
    if(!from)return;
    const sentAt=observedMailTime(message,serverNowMs);
    if(now-sentAt>=MAIL_EDGE_LIFETIME)return;
    recipientNames(message).forEach(to=>{
      if(!to||to===from)return;
      const key=pairKey(from,to);
      const previous=commPairs.get(key);
      if(!previous||sentAt>previous.ts){
        const ordered=from.localeCompare(to)<=0?[from,to]:[to,from];
        commPairs.set(key,{a:ordered[0],b:ordered[1],ts:sentAt});
      }
    });
  });
}
function renderMailHistory(){
  const layer=miniSvg.querySelector('.orrery-history-layer');
  const focused=focusedEdgeKey(layer);
  layer.replaceChildren();
  const spawn=new Map(miniMotion.spawnEdges.map(edge=>[pairKey(edge.dataset.parent,edge.dataset.child),edge]));
  spawn.forEach(edge=>edge.parentElement.style.removeProperty('--mini-edge-volume-width'));
  if(!keepMailLinks)return;
  historyPairs.forEach(({a,b,count})=>{
    if(!miniPositions.has(a)||!miniPositions.has(b))return;
    const existing=spawn.get(pairKey(a,b));
    if(existing){
      setMiniEdgeVolume(existing.parentElement,count);
      return;
    }
    appendMailEdge(layer,svgEl('path',{
      class:'orrery-history-edge','data-a':a,'data-b':b,
    }),a,b,true,count);
  });
  restoreEdgeFocus(layer,focused);
}
function syncMailHistory(){
  if(!keepMailLinks||document.hidden||!miniViewport.clientWidth||!miniViewport.clientHeight){
    clearTimeout(historyTimer);historyTimer=null;
    historyRequest?.abort();historyRequest=null;
    return;
  }
  if(historyRequest||historyTimer!==null)return;
  const request=new AbortController();
  historyRequest=request;
  // Match NETWORK's default node window. Its counts include all deliveries
  // between the returned agents, with no cutoff based on an edge's age.
  fetch('/telemetry/graph?days=1',{cache:'no-store',signal:request.signal})
    .then(response=>response.ok?response.json():null)
    .then(data=>{
      if(historyRequest!==request||data?.error||!Array.isArray(data?.edges))return;
      const pairs=new Map();
      for(const {source,target,count} of data.edges){
        if(typeof source!=='string'||typeof target!=='string'||!source||!target||source===target||
           !Number.isFinite(count)||count<=0)continue;
        const key=pairKey(source,target);
        const prior=pairs.get(key);
        if(prior)prior.count+=count;
        else {
          const [a,b]=source.localeCompare(target)<=0?[source,target]:[target,source];
          pairs.set(key,{a,b,count});
        }
      }
      if(pairs.size===historyPairs.size&&[...pairs].every(([key,pair])=>historyPairs.get(key)?.count===pair.count))return;
      historyPairs=pairs;
      if(miniMode!=='orrery'||lineageMailLines)renderMini();
      renderPlanetarium();
    }).catch(()=>{/* keep the last available history and the live Mail highlights */})
    .finally(()=>{
      if(historyRequest!==request)return;
      historyRequest=null;
      historyTimer=setTimeout(()=>{historyTimer=null;syncMailHistory();},MAIL_HISTORY_REFRESH);
    });
}
function commLayerOf(target){
  return [...target.children].find(child=>
    child.classList.contains('orrery-comm-layer'));
}
function segmentNearNode(from,to,node,radius){
  const dx=to.x-from.x,dy=to.y-from.y;
  const x=node.x-from.x,y=node.y-from.y;
  const t=Math.max(0,Math.min(1,(x*dx+y*dy)/(dx*dx+dy*dy||1)));
  return (x-dx*t)**2+(y-dy*t)**2<=radius*radius;
}
// Subtract the union of the circle/segment intersection intervals. All mini
// paths (including parallel offsets) remain straight, without a shared SVG
// mask that WebKit can fail to repaint. Planetarium curves are not clipped.
function buildSpatialIndex(positions){
  if(positions.size<24)return null;
  const nodes=[...positions.values()];
  if(nodes.some(node=>!Number.isFinite(node.x)||!Number.isFinite(node.y)))return null;
  nodes.sort((a,b)=>a.x-b.x);
  return (left,right,top,bottom)=>{
    let low=0,high=nodes.length;
    while(low<high){
      const mid=(low+high)>>>1;
      if(nodes[mid].x<left)low=mid+1;else high=mid;
    }
    const found=[];
    for(let i=low;i<nodes.length&&nodes[i].x<=right;i++){
      const node=nodes[i];
      if(node.y>=top&&node.y<=bottom)found.push(node);
    }
    return found;
  };
}
function makeEdgePathResolver(surface){
  const dimensions=surface.layoutDimensions||surface.dimensions;
  const positions=surface.positions;
  // Other portraits can occlude the path even when both endpoints stand still.
  const {width,height,large,nodeScale}=dimensions;
  const signature=JSON.stringify([width,height,large,nodeScale,
    [...positions].map(([name,node])=>[name,node.x,node.y])]);
  const previous=surface.edgePathCache;
  const unchanged=previous?.signature===signature;
  const paths=new Map();
  let spatial;
  surface.edgePathCache={signature,paths};
  return (from,to,offset={x:0,y:0})=>{
    const lineage=large&&isLineagePair(from.name,to.name);
    const key=JSON.stringify([from.name,to.name,offset.x,offset.y,lineage]);
    if(paths.has(key))return paths.get(key);
    let d;
    if(unchanged&&previous.paths.has(key))d=previous.paths.get(key);
    else{
      if(spatial===undefined)spatial=buildSpatialIndex(positions);
      const curve=commPathBetween(from,to,positions,dimensions,offset,spatial);
      d=large?curve.d:miniVisibleEdgePath(curve,positions,dimensions,spatial);
    }
    paths.set(key,d);
    return d;
  };
}
function clipMiniSegment(from,to,positions,radius,spatial=null){
  const dx=to.x-from.x,dy=to.y-from.y,length=Math.hypot(dx,dy);
  if(length<1e-6)return '';
  const ux=dx/length,uy=dy/length,hidden=[];
  const left=Math.min(from.x,to.x)-radius,right=Math.max(from.x,to.x)+radius;
  const top=Math.min(from.y,to.y)-radius,bottom=Math.max(from.y,to.y)+radius;
  for(const node of spatial?spatial(left,right,top,bottom):positions.values()){
    if(node.x<left||node.x>right||node.y<top||node.y>bottom)continue;
    const x=node.x-from.x,y=node.y-from.y;
    const perpendicular=x*uy-y*ux;
    if(Math.abs(perpendicular)>=radius)continue;
    const center=x*ux+y*uy;
    const half=Math.sqrt(Math.max(0,radius*radius-perpendicular*perpendicular));
    const start=Math.max(0,center-half),end=Math.min(length,center+half);
    if(end>start)hidden.push([start,end]);
  }
  hidden.sort((a,b)=>a[0]-b[0]);
  const point=t=>`${from.x+ux*t} ${from.y+uy*t}`;
  const paths=[];let cursor=0;
  for(const [start,end] of hidden){
    if(start>cursor+1e-6)paths.push(`M ${point(cursor)} L ${point(start)}`);
    cursor=Math.max(cursor,end);
  }
  if(length>cursor+1e-6)paths.push(`M ${point(cursor)} L ${point(length)}`);
  return paths.join(' ');
}
function miniEdgeRadius(dimensions){
  return MINI_PORTRAIT_CLEARANCE*dimensions.nodeScale;
}
function miniVisibleEdgePath(curve,positions,dimensions,spatial=null){
  return clipMiniSegment(curve.point(0),curve.point(1),positions,miniEdgeRadius(dimensions),spatial);
}
function commPathBetween(from,to,positions,dimensions,offset={x:0,y:0},spatial=null){
  const dx=to.x-from.x,dy=to.y-from.y;
  const straight={
    d:`M ${from.x+offset.x} ${from.y+offset.y} L ${to.x+offset.x} ${to.y+offset.y}`,
    point:t=>({x:from.x+offset.x+dx*t,y:from.y+offset.y+dy*t}),
  };
  const distance=Math.hypot(dx,dy);
  if(!dimensions.large||!distance||isLineagePair(from.name,to.name))return straight;
  // Clear the portrait's outer ring, with room for the edge stroke.
  const radius=32;
  const nodes=spatial?null:[...positions.values()].filter(node=>node!==from&&node!==to);
  // The expanded bounds contain every portrait that can hit a sampled chord.
  const candidates=(points,clearance)=>{
    if(!spatial)return nodes;
    const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
    return spatial(Math.min(...xs)-clearance,Math.max(...xs)+clearance,
      Math.min(...ys)-clearance,Math.max(...ys)+clearance).filter(node=>node!==from&&node!==to);
  };
  if(!candidates([from,to],radius).some(node=>segmentNearNode(from,to,node,radius)))return straight;

  // Start with a shallow detour on either side of the line. Use the same
  // side in both directions, so a highlighted reply retraces its Mail edge.
  const direction=dx<0||(dx===0&&dy<0)?-1:1;
  const nx=direction*dy/distance,ny=-direction*dx/distance;
  let best=straight,fewest=Infinity;
  for(const depth of [2.5,4,6]){
    for(const side of [1,-1]){
      const offset=depth*side*radius;
      const cx=Math.max(0,Math.min(dimensions.width,(from.x+to.x)/2+nx*offset));
      const cy=Math.max(0,Math.min(dimensions.height,(from.y+to.y)/2+ny*offset));
      const point=t=>{
        const mt=1-t;
        return {
          x:mt*mt*from.x+2*mt*t*cx+t*t*to.x,
          y:mt*mt*from.y+2*mt*t*cy+t*t*to.y,
        };
      };
      const curve={d:`M ${from.x} ${from.y} Q ${cx} ${cy} ${to.x} ${to.y}`,point};
      // Test the detour for other portraits as well. Twelve chords with one
      // extra unit of clearance cover the small gap between each chord and
      // the quadratic at these depths.
      const points=Array.from({length:13},(_,index)=>point(index/12));
      const hits=candidates(points,radius+1).filter(node=>points.some((end,index)=>index>0&&
        segmentNearNode(points[index-1],end,node,radius+1))).length;
      if(!hits)return curve;
      if(hits<fewest){best=curve;fewest=hits;}
    }
  }
  return best;
}
function resolveSurfaceNode(surface,name,partyObj){
  if(!surface)return null;
  const fixture=peerFixture();
  const key=partyObj&&fixture?fixture.partyKey(partyObj):'';
  if(key&&surface.states.has(key))return surface.states.get(key);
  if(name&&surface.states.has(name))return surface.states.get(name);
  const localKey=name&&mailEffects&&mailEffects.peerGraph?mailEffects.peerGraph.localPartyKey(name):'';
  if(localKey&&surface.states.has(localKey))return surface.states.get(localKey);
  return null;
}
function renderMailFocus(surface){
  const target=surface?.target;
  if(!target)return;
  if(surface===miniMotion&&(telemetrySim.mounted||miniMode==='orrery'))return;
  let layer=target.querySelector('.orrery-mail-focus');
  if(!activeMailRoute){
    layer?.remove();
    return;
  }
  const from=resolveSurfaceNode(surface,activeMailRoute.sender,activeMailRoute.senderParty);
  if(!layer){
    layer=svgEl('g',{class:'orrery-mail-focus','aria-hidden':'true'});
    target.insertBefore(layer,target.querySelector('.orrery-node-layer'));
  }
  layer.replaceChildren();
  if(!from||from.removing)return;
  const dimensions=surface.layoutDimensions||surface.dimensions;
  const recObjects=Array.isArray(activeMailRoute.recipientObjects)?activeMailRoute.recipientObjects:null;
  const recipients=activeMailRoute.recipients||[];
  for(let i=0;i<recipients.length;i++){
    const name=recipients[i];
    const to=resolveSurfaceNode(surface,name,recObjects&&recObjects[i]);
    if(!to||to.removing||to===from)continue;
    const offset=surface.edgeOffsets?.get(pairKey(from.name,to.name));
    const curve=commPathBetween(from,to,surface.positions,dimensions,offset);
    const distance=Math.hypot(to.x-from.x,to.y-from.y);
    const mini=surface===miniMotion;
    const radius=mini?miniEdgeRadius(dimensions):0;
    const tipClearance=mini?radius+dimensions.nodeScale:27;
    const t=Math.max(.45,1-tipClearance/Math.max(distance,1));
    const tip=curve.point(t),base=curve.point(t-.05);
    const angle=Math.atan2(tip.y-base.y,tip.x-base.x),length=dimensions.large?9:5;
    const wing=turn=>({x:tip.x-length*Math.cos(angle+turn),y:tip.y-length*Math.sin(angle+turn)});
    const left=wing(.58),right=wing(-.58);
    layer.append(
      svgEl('path',{d:mini?miniVisibleEdgePath(curve,surface.positions,dimensions):curve.d}),
      svgEl('path',{d:mini?
        [clipMiniSegment(left,tip,surface.positions,radius),clipMiniSegment(tip,right,surface.positions,radius)].join(' '):
        `M ${left.x} ${left.y} L ${tip.x} ${tip.y} L ${right.x} ${right.y}`})
    );
  }
}
document.addEventListener('oc:mail-route',event=>{
  activeMailRoute=event.detail;
  renderMailFocus(miniMotion);
  if(planetarium?.classList.contains('on'))renderMailFocus(planetMotion);
});
/* A spawn always carries its task message, so a parent and its child are a
   mail pair by definition. Drawing both a spawn line and a mail curve for
   them puts two lines where there is one relationship. Hand the mail to the
   line that is already there — brighten it — and draw separate Mail edges
   for pairs the lineage does not connect. */
function isLineagePair(a,b){
  const parent=(window.OC&&OC.lineageParent)||null;
  if(!parent)return false;
  return parent.get(a)===b||parent.get(b)===a;
}
function markLiveSpawnEdges(target,liveSet){
  if(!target)return;
  target.querySelectorAll('.orrery-spawn-edge').forEach(edge=>{
    edge.classList.toggle('mail-live',
      liveSet.has(pairKey(edge.dataset.parent,edge.dataset.child)));
  });
}
function renderCommLayer(target,positions,dimensions){
  const layer=target&&commLayerOf(target);
  if(!layer)return;
  const focused=focusedEdgeKey(layer);
  layer.replaceChildren();
  const now=Date.now();
  const liveLineage=new Set();
  const retained=new Map([...target.querySelectorAll('.orrery-history-edge')].map(edge=>
    [pairKey(edge.dataset.a,edge.dataset.b),edge]));
  const lineage=new Set(miniMotion.spawnEdges.map(edge=>pairKey(edge.dataset.parent,edge.dataset.child)));
  const activeHistory=new Set();
  commPairs.forEach(pair=>{
    const from=positions.get(pair.a),to=positions.get(pair.b);
    if(!from||!to)return;
    const life=1-(now-pair.ts)/MAIL_EDGE_LIFETIME;
    if(life<=0)return;
    const key=pairKey(pair.a,pair.b);
    if(lineage.has(key)){
      liveLineage.add(key);
      return;
    }
    const history=retained.get(key);
    if(history){
      activeHistory.add(history);
      history.dataset.life=life.toFixed(5);
      history.classList.add('mail-live');
      return;
    }
    const d=commPathBetween(from,to,positions,dimensions).d;
    appendMailEdge(layer,svgEl('path',{
      class:'orrery-comm-edge',
      d,fill:'none',
      'stroke-opacity':(.58*life).toFixed(3),
      'data-a':pair.a,'data-b':pair.b,'data-life':life.toFixed(5),
    }),pair.a,pair.b,true);
  });
  retained.forEach(edge=>{
    if(activeHistory.has(edge)||edge.dataset.life===undefined)return;
    delete edge.dataset.life;
    edge.classList.remove('mail-live');
  });
  markLiveSpawnEdges(target,liveLineage);
  restoreEdgeFocus(layer,focused);
}
function refreshCommEdges(){
  const now=Date.now();
  let layoutChanged=false;
  commPairs.forEach((pair,key)=>{
    const expired=now-pair.ts>=
      MAIL_EDGE_LIFETIME+COMM_PROMOTION_HYSTERESIS;
    const absentFromLive=liveAgents.length&&
      (!liveAgents.some(agent=>agent.name===pair.a)||!liveAgents.some(agent=>agent.name===pair.b));
    if(expired||absentFromLive){commPairs.delete(key);layoutChanged=true;}
  });
  if(miniMode==='orrery'||peerPreviewEnabled()||telemetrySim.mounted){
    scheduleCommRefresh();
    return layoutChanged;
  }
  renderCommLayer(miniSvg,miniPositions,miniMotion.layoutDimensions||MINI);
  miniMotion.edgeOffsets=miniParallelOffsets(miniMotion);
  updateSurfaceGeometry(miniMotion);
  syncMiniEdgeSubject();
  scheduleCommRefresh();
  return layoutChanged;
}
function scheduleCommRefresh(){
  if(commRefreshTimer!==null){
    clearTimeout(commRefreshTimer);commRefreshTimer=null;
  }
  const now=Date.now();
  let delay=Infinity;
  const peerOn=peerPreviewEnabled();
  commPairs.forEach(pair=>{
    const age=now-pair.ts;
    if(age<MAIL_EDGE_LIFETIME){
      delay=Math.min(delay,peerOn?Math.max(16,MAIL_EDGE_LIFETIME-age):Math.min(500,Math.max(16,MAIL_EDGE_LIFETIME-age)));
    }else if(age<MAIL_EDGE_LIFETIME+COMM_PROMOTION_HYSTERESIS){
      delay=Math.min(delay,Math.max(
        16,MAIL_EDGE_LIFETIME+COMM_PROMOTION_HYSTERESIS-age));
    }
  });
  if(!Number.isFinite(delay))return;
  commRefreshTimer=setTimeout(()=>{
    commRefreshTimer=null;
    const layoutChanged=refreshCommEdges();
    if(layoutChanged||peerPreviewEnabled()){renderMini();renderPlanetarium();}
  },delay);
}
async function seedRecentMail(){
  try{
    const data=await (await fetch(
      '/telemetry/mail/recent?limit=40',{cache:'no-store'})).json();
    if(data&&data.ok){
      recordMessages(data.messages,timestampMs(data.now));
      renderMini();
      renderPlanetarium();
    }
  }catch(error){/* live oc:mail still keeps the graph current */}
}

function telemetryNodeGroup(name){
  const key=String(name||'');
  if(!key)return null;
  const direct=miniMotion.nodes.get(key);
  if(direct)return direct;
  const entry=telemetrySim.gEls?.node?.get?.(key);
  if(entry?.grp)return entry.grp;
  for(const grp of miniSvg.querySelectorAll('[data-telemetry-node]')){
    if(grp.dataset.telemetryNode===key)return grp;
  }
  for(const grp of miniSvg.querySelectorAll('[data-agent]')){
    if(grp.dataset.agent===key)return grp;
  }
  return null;
}
function ensureTelemetryHitTarget(grp){
  if(!grp||grp.querySelector('.telemetry-hit'))return;
  const image=findTelemetryPortraitImage(grp);
  const ring=grp.querySelector('.ring');
  let radius=0;
  if(image){
    const width=Number(image.getAttribute('width'))||0;
    const height=Number(image.getAttribute('height'))||0;
    radius=Math.max(0,Math.min(width,height)/2);
  }
  if(!(radius>0)&&ring)radius=Number(ring.getAttribute('r'))||0;
  if(!(radius>0))radius=telemetrySim.nsize||13;
  grp.appendChild(svgEl('circle',{
    class:'telemetry-hit',cx:'0',cy:'0',r:String(radius),
    fill:'transparent','pointer-events':'all','aria-hidden':'true',
  }));
}
function bindTelemetryNodeActions(grp,name){
  grp.addEventListener('click',ev=>{
    if(telemetrySim.suppressClick){telemetrySim.suppressClick=false;return;}
    ev.stopPropagation();
    activateTelemetryNode(name);
  });
  grp.addEventListener('keydown',ev=>{
    if(ev.key==='Enter'||ev.key===' '){
      ev.preventDefault();
      activateTelemetryNode(name);
    }
  });
}
function telemetryNodeSelected(name,g,activeName,isRemote,partyKey){
  if(!isRemote)return (g.displayName||name)===activeName;
  if(activeName)return name===activeName||matchesRemoteStage(g._agent,activeName);
  return Boolean(peerSelectedPartyKey&&partyKey===peerSelectedPartyKey);
}
function telemetryNodeSignature(name,g,activeName){
  const isRemote=Boolean(g.isRemote||g._agent?.isLocal===false);
  const partyKey=g.party_key||g._agent?.party_key||'';
  const selected=telemetryNodeSelected(name,g,activeName,isRemote,partyKey);
  const agent=g._agent||g;
  return JSON.stringify([
    name,g.displayName||'',g.state||'',g.actState||'',g.running!==false,
    g.retired===true,g.present===false,roleOf(agent),
    g.mail_status||'',g.mail_message||'',g.mail_reason||'',
    g.provider_stall?JSON.stringify(g.provider_stall):'',
    g.provider||'',g.model||'',g.model_raw||'',g.requested_name||'',g.deg??'',
    window.AGENTSTACK_DSH_ENABLED,
    g.avatar||'',telemetryNodePortraitUrl(g,name)||'',
    Number.isFinite(Number(g.ctxUsed))?Math.round(Number(g.ctxUsed)):'',
    partyKey,g.machineId||'',g.machineName||'',g.machineGlyph||'',
    g.machineTone||'',g._machine?.color||'',g._machine?.tone_token||'',isRemote,selected,
    miniAppearance.showRoles,miniAppearance.roleSize,telemetrySim.nsize,!!replay?.active(),
    g.actState==='work'?OC.decodeRingValues(agent.decode_tps):null,
  ]);
}
function setArrivalAnchor(entry,group){
  const labelGroup=group?.__orreryLabel;
  if(entry.group!==group)entry.group?.classList.remove('graph-arrival-active');
  if(entry.labelGroup!==labelGroup)entry.labelGroup?.classList.remove('graph-arrival-active');
  group?.classList.toggle('graph-arrival-active',true);
  labelGroup?.classList.toggle('graph-arrival-active',true);
  entry.group=group;
  entry.labelGroup=labelGroup;
}
function measureArrivalCaptions(surface){
  if(!surface.arrivalCaptions.size)return [];
  const mini=surface===miniMotion;
  const host=mini?miniViewport:surface.target.parentElement;
  const bounds=(mini?miniScroll:surface.target).getBoundingClientRect();
  const hostBounds=host.getBoundingClientRect();
  const originX=hostBounds.left+host.clientLeft,originY=hostBounds.top+host.clientTop;
  const textScale=(parseFloat(getComputedStyle(host).getPropertyValue('--right-text-size'))||12)/12;
  const width=Math.min(MINI.captionWidth*MINI_MIN_FIT_SCALE*textScale,bounds.width);
  const height=9*MINI_MIN_FIT_SCALE*textScale;
  const placements=[];
  for(const [name,entry] of surface.arrivalCaptions){
    const group=mini?telemetryNodeGroup(name):surface.nodes.get(name);
    const label=group?.querySelector('.orrery-caption-name')||
      group?.__orreryLabel?.querySelector('[data-graph-node-name]')||
      group?.querySelector('[data-graph-node-name]');
    const rect=label?.getBoundingClientRect();
    const x=rect&&(rect.left+rect.right)/2;
    const visible=miniAppearance.showRoles&&width>0&&bounds.height>=height&&rect&&rect.height>0&&
      x>=bounds.left&&x<=bounds.right&&rect.bottom>=bounds.top&&rect.top<=bounds.bottom&&
      !group.querySelector('.orrery-caption-action');
    if(!visible){
      placements.push({entry,group:null});
      continue;
    }
    const left=Math.max(bounds.left,Math.min(x-width/2,bounds.right-width))-originX;
    const top=Math.max(bounds.top,Math.min(rect.bottom,bounds.bottom-height))-originY;
    placements.push({entry,group,left,top,width});
  }
  return placements;
}
function positionArrivalCaptions(){
  arrivalFrame=null;
  // Read every dirty surface before changing any caption or anchor.
  const placements=[...dirtyArrivalSurfaces].flatMap(measureArrivalCaptions);
  dirtyArrivalSurfaces.clear();
  for(const {entry,group,left,top,width} of placements){
    setArrivalAnchor(entry,group);
    entry.caption.toggleAttribute('hidden',!group);
    if(!group)continue;
    entry.caption.style.left=left+'px';
    entry.caption.style.top=top+'px';
    entry.caption.style.width=width+'px';
  }
}
function scheduleArrivalPositions(surface){
  if(!surface?.arrivalCaptions.size)return;
  dirtyArrivalSurfaces.add(surface);
  if(arrivalFrame===null)arrivalFrame=requestAnimationFrame(positionArrivalCaptions);
}
function updateArrivalCaption(surface,name,arrival){
  const captions=surface.arrivalCaptions;
  let entry=captions.get(name);
  if(!arrival){
    if(!entry)return;
    setArrivalAnchor(entry,null);
    entry.caption.remove();
    captions.delete(name);
    if(!captions.size)surface.arrivalLayer.remove();
    return;
  }
  if(!entry){
    const host=surface===miniMotion?miniViewport:surface.target.parentElement;
    if(!surface.arrivalLayer){
      const layer=document.createElement('div');
      layer.className='graph-arrivals';
      layer.setAttribute('aria-hidden','true');
      surface.arrivalLayer=layer;
    }
    if(!surface.arrivalLayer.isConnected)host.appendChild(surface.arrivalLayer);
    const caption=document.createElement('div');
    caption.className='orrery-caption orrery-caption-role orrery-caption-arrival graph-arrival-caption';
    caption.dataset.arrivalFor=name;
    caption.hidden=true;
    surface.arrivalLayer.appendChild(caption);
    entry={caption};
    captions.set(name,entry);
  }
  mailEffects.paintCaption(entry.caption,arrival);
  scheduleArrivalPositions(surface);
}
function peerPartyMachineId(party){
  if(!party||party.isLocal!==false)return '';
  return String(party.machine_id||party.mail_instance_id||party.party?.mail_instance_id||'');
}
function peerRemoteMachineIds(snapshot){
  const ids=new Set();
  for(const agent of snapshot?.agents||[]){
    if(!agent||agent.shareable===false)continue;
    const mid=peerPartyMachineId(agent);
    if(mid)ids.add(mid);
  }
  return ids;
}
function playTelemetryPeerDeliveries({peerMessages,peerRemoteMachines,nodes}){
  if(replay?.active())return;
  if(!peerMessages){
    resetPeerDeliveryTracking();
    return;
  }
  const nodeNamesByParty=new Map(nodes.map(node=>[node.party_key||node._agent?.party_key,node.name]));
  playNewPeerDeliveries(peerMessages,peerFixture(),nodeNamesByParty,peerRemoteMachines||null);
}
function playNewPeerDeliveries(messages,fixture,telemetryNodeNames=null,remoteMachines=null,{animate=true}={}){
  const previous=peerSeenDeliveredIds;
  const previousMachines=peerConnectedMachines;
  const historyMachines=peerMachinesWithHistory;
  const prevIdsByMachine=peerSeenIdsByMachine;
  const prevMaxTsByMachine=peerMaxTsByMachine;
  const nextHistoryMachines=historyMachines?new Set(historyMachines):new Set();
  const nextMaxTsByMachine=prevMaxTsByMachine?new Map(prevMaxTsByMachine):new Map();
  const currentIdsByMachine=new Map();
  const delivered=peerSeenDeliveredIds=new Set();
  const now=Date.now();
  if(remoteMachines)peerConnectedMachines=new Set(remoteMachines);
  const returning=mid=>Boolean(remoteMachines&&previousMachines&&historyMachines&&mid&&
    !previousMachines.has(mid)&&historyMachines.has(mid));
  const recordMachineId=(mid,id)=>{
    if(!mid)return;
    nextHistoryMachines.add(mid);
    let set=currentIdsByMachine.get(mid);
    if(!set)currentIdsByMachine.set(mid,set=new Set());
    set.add(id);
  };
  const bumpMaxTs=(mid,ts)=>{
    if(!mid||ts===null)return;
    const prev=nextMaxTsByMachine.get(mid);
    if(prev===undefined||ts>prev)nextMaxTsByMachine.set(mid,ts);
  };
  const isOlderThanMachineWindow=(mid,ts)=>{
    if(!mid||ts===null)return false;
    const prev=prevMaxTsByMachine?.get(mid);
    return prev!==undefined&&ts<prev-MAIL_EDGE_LIFETIME;
  };
  const wasSeenForMachine=(mid,id)=>Boolean(mid&&prevIdsByMachine?.get(mid)?.has(id));
  const isStaleFirstHistory=(mid,sentAt)=>Boolean(mid&&(!historyMachines||!historyMachines.has(mid))&&
    sentAt!==null&&(sentAt<peerPageStartedAt||now-sentAt>=MAIL_EDGE_LIFETIME));
  for(const msg of messages||[]){
    if(!fixture.countsInGraph(msg))continue;
    delivered.add(msg.id);
    const sentAt=timestampMs(msg.delivered_at||msg.ts||msg.created_ts||msg.created_at);
    const senderMid=peerPartyMachineId(msg.sender_party);
    recordMachineId(senderMid,msg.id);
    let seenForAnyMachine=wasSeenForMachine(senderMid,msg.id);
    let anyRemoteRec=false;
    for(const rec of msg.recipients||[]){
      const recMid=peerPartyMachineId(rec);
      recordMachineId(recMid,msg.id);
      if(recMid){
        anyRemoteRec=true;
        bumpMaxTs(recMid,sentAt);
      }
      if(wasSeenForMachine(recMid,msg.id))seenForAnyMachine=true;
    }
    if(!anyRemoteRec)bumpMaxTs(senderMid,sentAt);
    if(!animate||!previous||previous.has(msg.id)||seenForAnyMachine||document.hidden)continue;
    // Baseline when a machine with prior delivered history returns after being
    // absent, or when a machine's very first delivered snapshot carries rows
    // older than this page load / edge window. Messages without timestamps or
    // arriving after load still animate, and a history-bearing reconnect
    // suppresses new deliveries bundled in the same snapshot.
    if(returning(senderMid)||isStaleFirstHistory(senderMid,sentAt))continue;
    if(!anyRemoteRec&&isOlderThanMachineWindow(senderMid,sentAt))continue;
    // Telemetry already animates deliveries to local recipients from the local
    // Mail poll; animate local->remote and remote->remote deliveries here.
    const fromKey=fixture.partyKey(msg.sender_party||msg);
    for(const rec of msg.recipients||[]){
      const recMid=peerPartyMachineId(rec);
      if(returning(recMid)||isStaleFirstHistory(recMid,sentAt))continue;
      if(isOlderThanMachineWindow(recMid||senderMid,sentAt))continue;
      if(telemetryNodeNames&&rec.isLocal!==false)continue;
      const toKey=fixture.partyKey(rec.party||rec);
      for(const surface of motionSurfaces()){
        if(surface===miniMotion&&telemetryNodeNames){
          showMailDelivery(surface,telemetryNodeNames.get(fromKey),telemetryNodeNames.get(toKey),msg);
        }else showMailDelivery(surface,fromKey,toKey,msg);
      }
    }
  }
  const nextIdsByMachine=new Map();
  if(remoteMachines){
    for(const mid of remoteMachines){
      const current=currentIdsByMachine.get(mid);
      const prev=prevIdsByMachine?.get(mid);
      if(!current&&!prev)continue;
      // Retain previously seen IDs across full or partial message-list drops
      // while this machine remains connected; drop them once it disconnects.
      const merged=new Set(prev);
      if(current)for(const id of current)merged.add(id);
      const cap=Math.max(1000,current?current.size:0);
      if(current&&merged.size>cap){
        for(const id of merged){
          if(merged.size<=cap)break;
          if(!current.has(id))merged.delete(id);
        }
      }
      nextIdsByMachine.set(mid,merged);
    }
  }
  peerSeenIdsByMachine=nextIdsByMachine;
  peerMaxTsByMachine=nextMaxTsByMachine;
  peerMachinesWithHistory=nextHistoryMachines;
}
function drawnMailDeliveryPath(surface,fromName,toName){
  const {target,parentOf}=surface;
  const child=parentOf?.get(fromName)===toName?fromName:parentOf?.get(toName)===fromName?toName:null;
  if(child!==null){
    const path=target.querySelector(`.lineage-edge[data-child-key="${CSS.escape(child)}"]`);
    if(path)return {path,reverse:child===fromName};
  }
  const from=CSS.escape(fromName),to=CSS.escape(toName);
  const path=target.querySelector(`.orrery-mail-edge-core:is([data-a="${from}"][data-b="${to}"],`
    +`[data-a="${to}"][data-b="${from}"],[data-parent="${from}"][data-child="${to}"],`
    +`[data-parent="${to}"][data-child="${from}"])`);
  return path&&{path,reverse:(path.dataset.a??path.dataset.parent)!==fromName};
}
function showMailDelivery(surface,fromName,toName,message,replayHold){
  if(!replayHold&&replay?.active())return;
  const {target,positions,ripples,arrivals}=surface;
  const large=surface!==miniMotion;
  const telemetry=()=>surface===miniMotion&&telemetrySim.mounted;
  const node=name=>telemetry()
    ?telemetrySim.gmap.get(name):positions.get(name);
  const visible=()=>Boolean(replayHold)===Boolean(replay?.active())&&!target.hasAttribute('hidden')&&!document.hidden&&
    (!large||planetarium.classList.contains('on'));
  if(fromName===toName||!node(fromName)||!node(toName)||!visible())return;
  if(motionIsReduced()){
    arrivals.show(toName,message.subject,1,replayHold);
    return;
  }
  let route;
  // The layout coordinates can have very different viewBox scales.
  const scale=()=>MINI_MIN_FIT_SCALE/(target.getScreenCTM()?.a||1);
  return mailEffects.animateComet({
    target,fromName,toName,message,scale,node,pauseWithMini:!large,
    path:(from,to)=>{
      if(!telemetry()){
        // Keep the lookup result, including a miss, unless the selected edge was replaced.
        if(route===undefined||route&&!route.path.isConnected)route=drawnMailDeliveryPath(surface,fromName,toName);
        const length=route?.path.getTotalLength()||0;
        if(length>0)return {point:t=>route.path.getPointAtLength(length*(route.reverse?1-t:t))};
      }
      const offset=surface.edgeOffsets?.get(pairKey(fromName,toName));
      return commPathBetween(from,to,positions,MINI,offset);
    },
    visible,
    reduced:motionIsReduced,
    onArrival:()=>{
      ripples.get(toName)?.remove();
      const ring=mailEffects.playRipple({
        target,node:()=>node(toName),
        scale:()=>scale()*miniAppearance.nodeSize/100,
        visible,
        reduced:motionIsReduced,
        onEnd:()=>{
          if(ripples.get(toName)===ring)ripples.delete(toName);
        },
      });
      ripples.set(toName,ring);
      arrivals.show(toName,message.subject,1,replayHold);
    },
  });
}
function resolvePositionKey(positions,name,partyObj=null){
  if(!positions)return '';
  const fixture=peerFixture();
  const partyKey=partyObj&&fixture&&typeof fixture.partyKey==='function'?fixture.partyKey(partyObj):'';
  if(partyKey&&positions.has(partyKey))return partyKey;
  if(name&&positions.has(name))return name;
  const localKey=name&&mailEffects&&mailEffects.peerGraph?mailEffects.peerGraph.localPartyKey(name):'';
  if(localKey&&positions.has(localKey))return localKey;
  if(name&&peerPreviewEnabled()){
    for(const [key,pos] of positions){
      if(pos?.agent?.name===name&&pos?.machine?.isLocal)return key;
    }
  }
  return '';
}
function launchComet(message,toName){
  const fromName=senderName(message);
  if(!fromName||fromName===toName)return;
  const recipient=Array.isArray(message.recipients)&&message.recipients.find(rec=>
    (rec?.name||rec?.recipient||rec?.party?.name)===toName);
  const animations=[];
  for(const surface of motionSurfaces()){
    const from=resolvePositionKey(surface.positions,fromName,message.sender_party);
    const to=resolvePositionKey(surface.positions,toName,recipient?.party||recipient);
    const animation=showMailDelivery(surface,from,to,message);
    if(animation)animations.push(animation);
  }
  if(!animations.length)return;
  activeComets+=1;
  Promise.all(animations).finally(()=>{
    activeComets-=1;
    drainComets();
  });
}
function drainComets(){
  if(document.hidden||motionIsReduced()){queuedComets.length=0;return;}
  while(queuedComets.length&&activeComets<mailEffects.MAX_COMETS){
    const [message,recipient]=queuedComets.shift();
    launchComet(message,recipient);
  }
}
function receiveMail(messages){
  recordMessages(messages);
  renderMini();
  renderPlanetarium();
  if(document.hidden)return;
  if(motionIsReduced()){
    for(const message of messages||[]){
      for(const recipient of recipientNames(message))launchComet(message,recipient);
    }
    return;
  }
  (messages||[]).forEach(message=>{
    recipientNames(message).forEach(recipient=>queuedComets.push([message,recipient]));
  });
  if(queuedComets.length>MAX_QUEUED_COMETS)queuedComets.splice(0,queuedComets.length-MAX_QUEUED_COMETS);
  requestAnimationFrame(drainComets);
}

document.addEventListener('oc:agents',event=>{
  liveAgents=(event.detail&&event.detail.agents)||[];
  renderMini();
  renderPlanetarium();
});
document.addEventListener('oc:mail',event=>
  receiveMail(event.detail&&event.detail.messages));
document.addEventListener('oc:agent-action',renderMini);
document.addEventListener('oc:agent-exit-confirmed',event=>{
  const name=event.detail.name;
  miniRingPhases.delete(name);
  const node=miniMotion.nodes.get(name);
  if(!node)return;
  window.OrreryExitDust?.play(node,miniSvg.closest('.mini-graph-scroll')||miniSvg);
  miniMotion.states.delete(name);
  node.remove();
  scheduleArrivalPositions(miniMotion);
  syncWorkingRingLayer();
});
document.addEventListener('oc:stage-agent',event=>{
  const name=event.detail&&event.detail.name||'';
  const changed=name!==miniFocusName;
  miniFocusName=name;
  if(planetarium?.classList.contains('on')&&!planetSvg.hasAttribute('hidden'))syncGraphSelection(planetMotion);
  if(changed){
    if(miniMode==='network'||miniMode==='telemetry'){
      renderMini({recenter:true});
      return;
    }
    miniViewAdjusted=false;
    miniZoom=miniDefaultZoom;
    paintMiniZoom();
    centerMiniViewport();
    syncWorkingRingLayer();
  }
  syncGraphSelection();
});
document.addEventListener('oc:right-text-size',()=>{
  renderMini();
  scheduleArrivalPositions(planetMotion);
});
document.addEventListener('oc:peer-preview-changed',()=>{
  renderPlanetarium();
  renderMini({recenter:true});
  if(!peerPreviewEnabled()){
    resetPeerDeliveryTracking();
    syncMailHistory();
  }
});
document.addEventListener('oc:peer-preview-data',()=>{
  if(!peerPreviewEnabled())return;
  // Peer deliveries use the seats from this snapshot on both surfaces.
  renderPlanetarium();
  renderMini();
});
document.addEventListener('oc:mail-phone-sheet',event=>{
  if(event.detail&&event.detail.open&&peerPreviewEnabled()){
    requestAnimationFrame(()=>{renderMini({recenter:true});});
  }
});
document.addEventListener('oc:prefs-changed',event=>{
  const keys=event.detail&&event.detail.keys;
  if(keys&&keys.some(k=>String(k).startsWith('oc-settings-peer-'))){
    renderMini({recenter:true});
    renderPlanetarium();
  }
});
document.addEventListener('oc:telemetry-netparams',event=>{
  syncTelemetryParams({wake:true,params:event?.detail?.params||null});
  syncTelemetryPhysicsPanel({forceValues:Boolean(event?.detail?.reset)});
});
document.addEventListener('oc:telemetry-core-ready',()=>{
  syncTelemetryParams({wake:telemetrySim.mounted&&miniMode==='telemetry'});
  syncTelemetryPhysicsPanel();
});
window.addEventListener('storage',event=>{
  if(event&&(event.key===TELEMETRY_NETPARAMS_STORAGE_KEY||event.key===null)){
    syncTelemetryParams({wake:true});
  }
  if(event&&(!event.key||String(event.key).startsWith('oc-settings-peer-'))){
    renderMini({recenter:true});
    renderPlanetarium();
  }
});
window.addEventListener('resize',()=>{
  scheduleArrivalPositions(planetMotion);
  if(!peerPreviewEnabled())return;
  const narrow=isPeerNarrowViewport();
  if(narrow!==peerLastNarrow)renderMini({recenter:true});
});
document.addEventListener('oc:mini-view',event=>{
  const detail=event.detail||{};
  const oldMode=miniMode;
  miniMode=normalizeMiniMode(detail.mode);
  miniNetworkDepth=[1,2,3].includes(Number(detail.depth))?Number(detail.depth):2;
  keepMailLinks=detail.mailLinks!=='recent';
  if(oldMode==='telemetry'&&miniMode!=='telemetry')stopTelemetrySim({unmount:true});
  syncMiniAppearancePanel();
  renderMini({recenter:miniMode!==oldMode});
  syncMailHistory();
});
window.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&planetarium&&planetarium.classList.contains('on')){
    event.preventDefault();
    event.stopImmediatePropagation();
    if(!replay?.dismiss())closePlanetarium();
  }
},true);

/* The planetarium was only reachable from a bare ⤢ glyph tucked into the
   corner of the rail, which is not a legible way to say "show me the whole
   forest" — the lineage view is the thing people actually want back once a
   pane is open, and they could not find their way to it. Expose it so the
   header can offer it by name. */
window.OrreryRail={openFullGraph,openPlanetarium,closePlanetarium,
  planetariumOpen:()=>Boolean(planetarium&&planetarium.classList.contains('on')),
  setMiniExpanded,
  toggleMiniExpand:()=>setMiniExpanded(!miniExpanded),
  miniExpanded:()=>miniExpanded,
  zoomMiniIn:()=>telemetrySim.mounted?zoomTelemetryView(1.25):setMiniZoom(miniZoom*1.25),
  zoomMiniOut:()=>telemetrySim.mounted?zoomTelemetryView(1/1.25):setMiniZoom(miniZoom<=miniDefaultZoom+.001?1:miniZoom/1.25),
  miniZoom:()=>miniZoom,
  openMiniAppearance,closeMiniAppearance,
  miniAppearanceOpen:()=>Boolean(miniAppearancePanel?.matches(':popover-open')),
  miniAppearanceChanged,
  syncTelemetryPhysics:opts=>syncTelemetryPhysicsPanel(opts),
  miniZoomMax:()=>miniMaxZoom,
  telemetryState:()=>({
    active:telemetrySim.mounted,
    running:telemetrySim.rafId!==null,
    nodeCount:telemetrySim.gmap.size,
    edgeCount:telemetrySim.gedges.length,
    spawnCount:telemetrySim.gspawn.length,
    nodeNames:[...telemetrySim.gmap.keys()],
    simCool:telemetrySim.simCool,
    coreLoaded:telemetryCoreAvailable(),
    params:{...telemetrySim.params},
  }),
  ensureTelemetryCore:()=>ensureTelemetryCore(),
  telemetryParams:()=>({...telemetrySim.params}),
  setTelemetryParams:params=>{syncTelemetryParams({wake:true,params});return {...telemetrySim.params};},
  peerGraphState:()=>({
    enabled:peerPreviewEnabled(),
    mode:peerLastLayout?peerLastLayout.mode:null,
    cloudStyle:peerLastLayout?peerLastLayout.cloudStyle:null,
    viewport:peerLastLayout?(isPeerNarrowViewport()?'phone':'desktop'):null,
    machineCount:peerLastLayout?peerLastLayout.clouds.length:0,
    nodeCount:peerLastLayout?peerLastLayout.nodes.size:0,
    edgeCount:peerLastLayout?peerLastLayout.edges.length:0,
    selectedPartyKey:peerSelectedPartyKey||null,
    physicsMetrics:peerLastLayout?peerLastLayout.physicsMetrics:null,
  }),
};

recordMessages(OC.mailBacklog&&OC.mailBacklog());
miniSvg.addEventListener('pointerover',event=>{
  const name=miniAgentName(event.target);
  if(name===miniHoveredAgent)return;
  miniHoveredAgent=name;
  syncMiniEdgeHighlight();
});
miniSvg.addEventListener('pointerleave',()=>{
  miniHoveredAgent='';
  syncMiniEdgeHighlight();
});
miniSvg.addEventListener('focusin',event=>{
  miniFocusedAgent=miniKeyboardAgentName(event.target);
  syncMiniEdgeHighlight();
});
miniSvg.addEventListener('focusout',event=>{
  miniFocusedAgent=miniKeyboardAgentName(event.relatedTarget);
  syncMiniEdgeHighlight();
});
function syncVisibleWorkingRings(){
  syncWorkingRingLayer();
  if(planetMotion)syncWorkingRingLayer(planetMotion);
}
window.addEventListener('orrery-color-theme-change',syncVisibleWorkingRings);
window.addEventListener('orrery-color-theme-change',renderPlanetarium);
reducedMotion?.addEventListener?.('change',syncVisibleWorkingRings);
installMiniZoom();
if(!paneWindow)watchMiniExpanded();
installMiniAppearance();
installMiniEdgeSubject();
installMiniPan();
installMiniGraphDivider();
telemetrySim.params=resolveTelemetryNetParams();
if(!telemetryCoreAvailable())void ensureTelemetryCore();
renderMini();
miniScroll.addEventListener('scroll',()=>{
  scheduleArrivalPositions(miniMotion);
},{passive:true});
function watchMiniViewport(){
  new ResizeObserver(()=>{
    closeExpandedIfHidden();
    const width=miniViewport.clientWidth,height=miniViewport.clientHeight;
    if(width&&height&&(width!==miniWidth||height!==miniHeight))renderMini();
    scheduleArrivalPositions(miniMotion);
    syncMailHistory();
    if(miniAppearancePanel?.matches(':popover-open'))positionMiniAppearancePanel();
  }).observe(miniViewport);
}
if(paneWindow)document.addEventListener('oc:mail-phone-sheet',()=>{
  watchMiniExpanded();
  watchMiniViewport();
},{once:true});
else watchMiniViewport();
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)stopTelemetrySim();
  else if(miniMode==='telemetry'&&telemetrySim.mounted){
    const core=window.OrreryNetworkCore;
    if(telemetrySim.simCool>0.13&&!motionIsReduced())scheduleTelemetryTick();
    else if(core?.carryCloudRasters)core.rasterizeClouds(telemetrySim.gEls,telemetrySim.view.k);
  }
  syncMailHistory();
});
seedRecentMail();
})();
