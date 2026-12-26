/* The card owns its presentation. Delivery, drafts and terminal focus remain
   with the cockpit because they bind to a particular live pane. */
(function(root){
  'use strict';
  function mount({input,button,getDestination,submit,interrupt,onHeightSettled}){
    const host=input.closest('.promptbar'),screen=host.closest('.screen');
    const card=input.closest('.prompt-card');
    const arrow=button.querySelector('.prompt-arrow');
    const square=button.querySelector('.prompt-square');
    const reduced=root.matchMedia('(prefers-reduced-motion: reduce)');
    const field={value:32,target:32,velocity:0,stiffness:420,damping:34};
    const glyph={value:0,target:0,velocity:0,stiffness:520,damping:30};
    const springs=[field,glyph];
    let frame=0,last=0,stopping=false,width=0,hostHeight=0,resizing=false;
    let lastMeasureValue=null,lastMeasureWidth=-1,maxHeight=280;
    let measureFrame=0;
    let lastHeight='',lastOverflow='',lastArrow='',lastSquare='';
    const moving=()=>!document.hidden&&!reduced.matches;
    const unsettled=state=>Math.abs(state.value-state.target)>.04||Math.abs(state.velocity)>.06;
    function paint(){
      const h=Math.min(maxHeight,Math.max(32,field.value))+'px';
      if(h!==lastHeight){input.style.height=h;lastHeight=h;}
      const ov=field.target===maxHeight?'auto':'hidden';
      if(ov!==lastOverflow){input.style.overflowY=ov;lastOverflow=ov;}
      const progress=Math.max(0,Math.min(1.15,glyph.value));
      const a=`rotate(${progress*90}deg) scale(${Math.max(0,1-progress)})`;
      if(a!==lastArrow){arrow.style.transform=a;lastArrow=a;}
      const s=`scale(${progress})`;
      if(s!==lastSquare){square.style.transform=s;lastSquare=s;}
    }
    function trackHeight(){
      const active=moving()&&unsettled(field);
      if(active===resizing)return;
      resizing=active;
      if(!active)onHeightSettled();
    }
    function snap(){
      for(const state of springs){state.value=state.target;state.velocity=0;}
      paint();trackHeight();
    }
    function tick(now){
      const elapsed=last?(now-last)/1000:1/60;
      last=now;
      const step=root.OrreryConversationMotion?.stepSpring||root.OrreryPromptSpring.step;
      for(const state of springs)step(state,state.target,state.stiffness,state.damping,elapsed);
      if(springs.some(unsettled)){paint();trackHeight();frame=requestAnimationFrame(tick);}
      else{frame=0;snap();}
    }
    function animate(){
      if(!moving()){
        cancelAnimationFrame(frame);frame=0;snap();
      }else{
        trackHeight();
        if(!frame&&springs.some(unsettled)){last=0;frame=requestAnimationFrame(tick);}
      }
    }
    function requestMeasure(){
      if(!measureFrame)measureFrame=requestAnimationFrame(measureHeight);
    }
    function measureHeight(){
      measureFrame=0;
      const value=input.value;
      // Keep the cap in whole pixels, like scrollHeight, even on a height-only resize.
      const limit=Math.max(32,Math.min(280,Math.floor(root.innerHeight*35/100)));
      if(value===lastMeasureValue&&width===lastMeasureWidth&&limit===maxHeight)return;
      maxHeight=limit;
      lastMeasureValue=value;
      lastMeasureWidth=width;
      const atMinimum=field.target===32&&lastHeight==='32px';
      let height;
      if(atMinimum){
        // Hidden overflow keeps the usable width the same as at 0px.
        height=input.scrollHeight;
        if(height<=32)return;
      }else if(field.target===maxHeight&&lastHeight===maxHeight+'px'&&input.scrollHeight>maxHeight)return;
      const scroll=input.scrollTop;
      if(!atMinimum){
        input.style.height='0px';
        lastHeight='0px';
        height=input.scrollHeight;
      }
      field.target=Math.min(maxHeight,Math.max(32,height));
      paint();
      input.scrollTop=scroll;
      animate();
    }
    function refresh(){
      const {label,working,sendTitle,hasFiles=false,hasDocumentNotes=false,explicit=false,pending=false,count=0,continuing=false}=getDestination();
      const drafted=Boolean(input.value.trim())||hasFiles||hasDocumentNotes||continuing;
      stopping=Boolean(working&&!drafted&&!explicit&&!pending);
      const placeholder=continuing?'Continue':label?`Message ${label}`:'Write a message';
      if(input.placeholder!==placeholder)input.placeholder=placeholder;
      const title=stopping?'Stop agent (Esc)':count>1?`Send to ${count} agents`:sendTitle||'Send message';
      // The tooltip parks the native title in data-tip while the pointer is over Send.
      if((button.dataset?.tip||button.title)!==title){
        if(button.hasAttribute('aria-describedby'))root.OrreryTooltip?.hide();
        if(button.hasAttribute('data-tip'))button.removeAttribute('data-tip');
        button.title=title;button.setAttribute('aria-label',title);
      }
      const disabled=pending||!stopping&&!drafted;
      if(button.disabled!==disabled)button.disabled=disabled;
      if(button.hasAttribute('data-ready')!==!disabled)button.toggleAttribute('data-ready',!disabled);
      if(button.hasAttribute('data-draft')!==drafted)button.toggleAttribute('data-draft',drafted);
      glyph.target=stopping?1:0;
      if(input.value!==lastMeasureValue||width!==lastMeasureWidth){
        // A burst of edits needs only one height measurement on the next frame.
        requestMeasure();
      }else{
        paint();
      }
      animate();
    }
    button.addEventListener('click',()=>stopping?interrupt():submit());
    reduced.addEventListener('change',animate);
    document.addEventListener('visibilitychange',animate);
    new ResizeObserver(()=>{
      const height=Math.ceil(host.getBoundingClientRect().height);
      const next=card.clientWidth;
      if(height&&height!==hostHeight){
        hostHeight=height;
        screen.style.setProperty('--prompt-height',height+'px');
      }
      if(next!==width){width=next;refresh();}
    }).observe(host,{box:"border-box"});
    refresh();snap();
    return {refresh,requestMeasure,get resizing(){return resizing;}};
  }
  root.OrreryPromptComposer=Object.freeze({mount});
})(window);
