/* Shared Mail effects for the cockpit mini graph and the Phone access graph. */
(function(root){
'use strict';
const MINI_COMET_TRAVEL_MS=1700;
const MINI_RIPPLE_MS=550;
const MINI_ARRIVAL_SUBJECT_MS=2000;
const MAX_COMETS=6;
let cometId=0;
function svgEl(tag,attributes={}){
  const element=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attributes))element.setAttribute(key,value);
  return element;
}
function subjectLabel(subject){
  const characters=[...String(subject||'')];
  return characters.length<=40
    ?characters.join('')
    :characters.slice(0,39).join('')+'…';
}
function paintCaption(caption,arrival){
  const text=document.createElement('span');
  text.className='orrery-arrival-subject';
  text.textContent=arrival.subject;
  caption.replaceChildren(text);
  if(arrival.count>1){
    const count=document.createElement('span');
    count.className='orrery-arrival-count';
    count.textContent='+'+(arrival.count-1);
    caption.appendChild(count);
  }
  const delay=`${arrival.started-performance.now()}ms`;
  for(const part of caption.children)part.style.animationDelay=delay;
}
function createArrivals(paint){
  const arrivals=new Map();
  function clear(){
    for(const [recipient,arrival] of arrivals){
      clearTimeout(arrival.timeout);
      paint(recipient,null);
    }
    arrivals.clear();
  }
  function show(recipient,subject,count=1){
    const previous=arrivals.get(recipient);
    clearTimeout(previous?.timeout);
    const arrival={
      subject:String(subject||'').trim()||'(No subject)',
      count:(previous?.count||0)+count,
      started:performance.now(),
    };
    arrivals.set(recipient,arrival);
    paint(recipient,arrival);
    arrival.timeout=setTimeout(()=>{
      arrivals.delete(recipient);
      paint(recipient,null);
    },MINI_ARRIVAL_SUBJECT_MS);
  }
  return {get:recipient=>arrivals.get(recipient),show,clear};
}
function playRipple({target,node:findNode,scale,visible,reduced,onEnd}){
  const ring=svgEl('circle',{class:'orrery-comet-ripple','aria-hidden':'true',opacity:0});
  target.appendChild(ring);
  let started=null;
  function animateRipple(now){
    const node=findNode();
    if(started===null)started=now;
    const elapsed=now-started;
    if(!ring.isConnected||!node||node.removing||elapsed>=MINI_RIPPLE_MS||
       !visible()||reduced()){
      ring.remove();
      onEnd?.();
      return;
    }
    const progress=elapsed/MINI_RIPPLE_MS;
    ring.setAttribute('cx',node.x);
    ring.setAttribute('cy',node.y);
    ring.setAttribute('r',(13+13*progress)*scale());
    ring.style.opacity=String(.85*(1-progress));
    requestAnimationFrame(animateRipple);
  }
  requestAnimationFrame(animateRipple);
  return ring;
}
function animateComet({target,node,fromName,toName,message,large=false,path,visible,reduced,onFrame,onArrival}){
  const important=/^(high|urgent)$/i.test(message.importance||'');
  const flight=svgEl('g',{
    class:'orrery-comet-flight'+(important?' important':''),
  });
  const tail=svgEl('ellipse',{class:'orrery-comet-tail',cx:large?-16:-7,cy:0,
    rx:large?20:9,ry:large?3.2:1.45});
  const halo=svgEl('circle',{class:'orrery-comet-halo',cx:0,cy:0,r:large?10:4.8});
  const head=svgEl('circle',{class:'orrery-comet',cx:0,cy:0,r:large?(important?6:4.5):(important?2.9:2.1)});
  if(!large){
    const id='mini-comet-tail-'+(++cometId);
    const gradient=svgEl('linearGradient',{id});
    gradient.append(
      svgEl('stop',{offset:0,'stop-color':'var(--amber)','stop-opacity':0}),
      svgEl('stop',{offset:1,'stop-color':'var(--amber)'}),
    );
    const defs=svgEl('defs');
    defs.appendChild(gradient);
    flight.appendChild(defs);
    tail.style.fill=`url(#${id})`;
  }
  flight.append(tail,halo,head);
  if(large){
    const label=svgEl('text',{
      class:'orrery-comet-label',x:10,y:-8,
    });
    /* textContent is the escape boundary for untrusted mail subjects. */
    label.textContent=subjectLabel(message.subject);
    flight.appendChild(label);
  }
  target.appendChild(flight);
  const duration=large?700:MINI_COMET_TRAVEL_MS;
  return new Promise(resolve=>{
    let started=null;
    function finish(){flight.remove();resolve();}
    function animateFlight(now){
      const from=node(fromName),to=node(toName);
      if(!flight.isConnected||!visible()||reduced()||
         !from||from.removing||!to||to.removing){finish();return;}
      if(started===null)started=now;
      const progress=Math.min(1,(now-started)/duration);
      const eased=progress<.5
        ?4*progress*progress*progress
        :1-Math.pow(-2*progress+2,3)/2;
      const curve=path(from,to);
      const point=curve.point(eased);
      const envelope=cometEnvelope(progress);
      const ahead=curve.point(Math.min(1,eased+.01)),behind=curve.point(Math.max(0,eased-.01));
      const angle=Math.atan2(ahead.y-behind.y,ahead.x-behind.x)*180/Math.PI;
      flight.setAttribute('transform',`translate(${point.x} ${point.y}) scale(${envelope.scale})`);
      flight.style.opacity=String(envelope.opacity);
      tail.setAttribute('transform',`rotate(${angle})`);
      tail.style.opacity=String(envelope.tailOpacity);
      onFrame?.(point);
      if(progress<1)requestAnimationFrame(animateFlight);
      else{
        if(!large)onArrival?.();
        finish();
      }
    }
    requestAnimationFrame(animateFlight);
  });
}
function cometEnvelope(t){
  t=Math.max(0,Math.min(1,t));
  const smooth=x=>x*x*(3-2*x);
  const opacity=smooth(Math.min(1,t/.15))*(1-smooth(Math.max(0,(t-.82)/.18)));
  return {opacity,scale:t<=.5?1+.6*smooth(t/.5):1.6-.8*smooth((t-.5)/.5),
    tailOpacity:opacity*(.2+.8*Math.sin(Math.PI*t))};
}
root.OrreryMailGraphEffects={animateComet,playRipple,paintCaption,createArrivals,MAX_COMETS};
})(typeof window==='object'?window:globalThis);
