/* Keep the catalog default separate from an explicit detent, even when they
   share a position. That distinction is required by some launch routes. */
window.EffortSlider={
  mount(host,{levels,value,fallback,onChange,onCommit,disabled=false,reason='',compact=false,named=false,
    label='Effort',name='spawnEffort',resetLabel='Use default effort'}){
    host.replaceChildren();
    const choices=[...new Set((levels||[]).filter(v=>typeof v==='string'&&v))];
    if(!choices.length)return;
    const element=(tag,className)=>{
      const node=document.createElement(tag);
      node.className=className;
      return node;
    };
    const position=index=>choices.length===1?50:index/(choices.length-1)*100;
    let selected=choices.includes(value)?value:null;
    const defaultIndex=choices.indexOf(fallback);
    const control=element('div','effort-control'+(compact?' effort-compact':'')),track=element('div','effort-orbit');
    const input=element('input','effort-range'),output=element('span','effort-value');
    input.type='range';input.name=name;input.min=0;input.max=choices.length-1;input.step=1;
    input.setAttribute('aria-label',label);
    output.setAttribute('aria-hidden','true');
    const reset=element('button','effort-reset');reset.type='button';
    reset.title=resetLabel;reset.setAttribute('aria-label',reset.title);
    reset.innerHTML='<svg class="spawn-icon" aria-hidden="true"><use href="#spawn-icon-reset"/></svg>';
    const ticks=choices.map((_,index)=>{
      const tick=element('span','effort-stop');
      tick.style.setProperty('--effort-pos',position(index)+'%');
      return tick;
    });
    const thumb=element('span','effort-thumb');
    track.append(element('span','effort-track'),element('span','effort-progress'),...ticks,thumb,output,input);
    control.append(track,reset);
    const compactWord=compact||named?element('span','effort-compact-word'):null;
    if(compactWord){control.append(compactWord);}
    host.append(control);
    function paint(){
      const index=selected===null?defaultIndex:choices.indexOf(selected);
      input.value=index<0?Math.floor(choices.length/2):index;
      input.setAttribute('aria-valuetext',selected===null?(fallback?'Default ('+fallback+')':'Default'):selected);
      output.textContent=input.getAttribute('aria-valuetext');
      if(compactWord)compactWord.textContent=named?output.textContent:selected===null?'default':selected;
      track.style.setProperty('--effort-pos',(index<0&&!named?50:position(Number(input.value)))+'%');
      track.style.setProperty('--effort-fill',(index<0?0:position(index))+'%');
      ticks.forEach((tick,i)=>tick.classList.toggle('on',i<=index));
      reset.disabled=selected===null||disabled;
    }
    function choose(){
      const next=choices[Number(input.value)];
      if(selected===next)return;
      selected=next;paint();onChange(selected);
      if(!matchMedia('(prefers-reduced-motion: reduce)').matches){
        const spring=getComputedStyle(host).getPropertyValue('--spawn-spring').trim();
        thumb.getAnimations().forEach(animation=>animation.cancel());
        thumb.animate([{scale:'1.25'},{scale:'1'}],{duration:380,easing:spring||'ease-out'});
      }
    }
    input.addEventListener('input',choose);
    input.addEventListener('change',()=>{
      if(control.hasAttribute('data-effort-cancelled'))return;
      if(onCommit)onCommit(selected);
    });
    // A model update must not replace the range under a held pointer; the
    // card keeps this marker until the native pointerup/cancel.
    const dragging=value=>control.toggleAttribute('data-effort-dragging',value);
    const release=()=>{
      dragging(false);
      document.removeEventListener('pointerup',release);
      document.removeEventListener('pointercancel',release);
    };
    input.addEventListener('pointerdown',()=>{
      dragging(true);
      document.addEventListener('pointerup',release);
      document.addEventListener('pointercancel',release);
    });
    input.addEventListener('pointerup',()=>{
      release();
      if(control.hasAttribute('data-effort-cancelled'))return;
      if(selected===null){choose();if(onCommit)onCommit(selected);}
    });
    input.addEventListener('pointercancel',release);
    // A click or Enter on the current default detent changes the UI to an
    // explicit value without a native change event; commit that once.
    input.addEventListener('keydown',event=>{
      if(control.hasAttribute('data-effort-cancelled'))return;
      if(selected===null&&['Enter',' '].includes(event.key)&&!event.metaKey&&!event.ctrlKey){
        event.preventDefault();choose();if(onCommit)onCommit(selected);
      }
    });
    reset.addEventListener('click',()=>{
      if(control.hasAttribute('data-effort-cancelled'))return;
      selected=null;paint();onChange(null);if(onCommit)onCommit(null);
      input.focus({preventScroll:true});
    });
    function setValue(next){selected=choices.includes(next)?next:null;paint();}
    function setDisabled(next,why){
      disabled=next===true;reason=typeof why==='string'?why:'';
      input.disabled=disabled;control.classList.toggle('is-disabled',disabled);
      control.title=reason;reset.disabled=disabled||selected===null;paint();
    }
    if(disabled)setDisabled(true,reason);
    paint();
    return {setValue,setDisabled,get value(){return selected;}};
  },
};
