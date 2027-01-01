/* Continue an agent on another model. A choice waits above the draft and takes effect with the next message. */
(function(root){
  'use strict';
  const COMPANY={claude:'Anthropic',codex:'OpenAI',gemini:'Google',deepseek:'DeepSeek','opencode-go':'OpenCode'};
  const UNDO='<svg class="notice-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3"/></svg>';
  const ALERT='<svg class="notice-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/></svg>';
  const LOSS={no_approval:'No approval prompts',no_sandbox:'No sandbox'},RELOADED='oc-switch-reloaded';
  const doing=(agent,...states)=>agent?.running===true&&states.includes(agent.act_state);
  const limited=agent=>agent?.running===true&&agent.stall_reason_code==='usage_limit';
  const working=agent=>doing(agent,'work','ask','question')&&!limited(agent),asking=agent=>doing(agent,'ask','question')&&!limited(agent);
  const clock=since=>{const seconds=Math.floor((Date.now()-since)/1000);return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');};
  function sentence({kept,total,family,choice}){
    const place=family==='local'?'a local model':COMPANY[family]||choice.provider;
    const count=total===null?`Last ${kept} messages`:kept<total?`Last ${kept} of ${total} messages`:total===1?'1 message':`All ${total} messages`;
    return kept?`${count} ${kept===1&&(total===null||total===1)?'goes':'go'} to ${place}`:`Your next message goes to ${place}`;
  }
  /* active() is the shown agent's key; agentOf(key) its roster row; post(key,value) asks its machine. */
  function mount({host,input,active,agentOf,post,mark,open,track,restore,remember,onChange:changed,opening=()=>false,opened=()=>{}}){
    const switches=new Map(),ended=new Map(); // ended: when each switch was over, as an older roster answer still tells of it.
    const line=document.createElement('div');
    line.className='switch-line';line.hidden=true;line.setAttribute('role','status');host.prepend(line);
    let phases={},drawn='',timer=0;
    const part=(cls,text,title)=>{
      const node=document.createElement('span');node.className=cls;node.textContent=text;if(title)node.title=title;return node;
    };
    const button=(html,title,run)=>{
      const node=document.createElement('button');node.type='button';node.className='switch-action';
      node.innerHTML=html;node.title=title;node.setAttribute('aria-label',title);node.addEventListener('click',run);return node;
    };
    const change=({code,count})=>{
      if(LOSS[code])return part('switch-warning',LOSS[code],code==='no_approval'?'It acts without asking you first':'It can reach files outside its folder');
      return part('switch-kept',code==='reservations'?`Releases ${count} file reservation${count===1?'':'s'}`:'Fewer tools');
    };
    // It has switched, and the line stays until its terminal is there again.
    function settle(key){
      if(!switches.get(key)?.done||opening(key))return;
      switches.delete(key);changed();
    }
    function paint(){
      settle(active());
      const key=active(),state=switches.get(key),agent=agentOf(key),phase=phases[key];
      clearTimeout(timer);
      if(state?.text){restore(state.text,state.unconfirmed&&key);state.text='';}
      const parts=[];
      if(state?.stage==='switching'||!state&&phase){
        parts.push(part('switch-spin',''),part('switch-say',state?`Switching to ${state.label}, ${clock(state.since)}`:'Switching to another model'));
        if(state)timer=setTimeout(paint,1000);
      }else if(state?.stage==='failed'){
        parts.push(button(ALERT,'Dismiss',()=>drop(key)),part('switch-say',state.error));
      }else if(state){
        const who=part('switch-who','');who.append(mark(state.family),state.label);
        parts.push(part('switch-next','Next'),who);
        if(state.checking)parts.push(part('switch-say','…'));
        else{
          const text=sentence(state),wait=state.queued||working(agent);
          parts.push(part('switch-say',wait?`After this reply, ${text[0].toLowerCase()+text.slice(1)}`:text,
            state.queued||(state.total===null||state.kept<state.total?'The first message and the newest ones':'')),...state.changes.map(change));
        }
        parts.push(button(UNDO,'Keep '+state.from,()=>drop(key)));
      }else if(limited(agent)){
        const choose=button('Switch model','Switch model',()=>open(key,choose));
        choose.classList.add('switch-choose');
        parts.push(part('switch-say','Usage limit reached'),choose);
      }
      const next=JSON.stringify([key,parts.map(node=>node.outerHTML)]);
      line.hidden=!parts.length;
      if(next!==drawn&&!line.querySelector('[aria-expanded="true"]')){drawn=next;line.replaceChildren(...parts);}
    }
    function drop(key){
      const state=switches.get(key);if(!state||state.stage==='switching')return;
      switches.delete(key);
      if(state.queued)restore(state.queued);
      changed();input.focus({preventScroll:true});
    }
    async function choose(key,{value,label,family}){
      const state={stage:'next',choice:value,label,family,from:agentOf(key)?.model||'this model',checking:true};
      switches.set(key,state);changed();
      try{Object.assign(state,await post(key,{...value,check_only:true}),{checking:false});}
      catch(error){Object.assign(state,{stage:'failed',error:error.message});}
      if(switches.get(key)!==state)return;
      if(state.queued!==undefined){
        if(state.stage==='failed')Object.assign(state,{text:state.queued,queued:undefined});
        else if(!working(agentOf(key))){void start(key,state.queued);return;}
      }
      changed();
    }
    const switchValue=(state,text,seen)=>({...state.choice,seen,...(text?{message:text}:{})});
    async function start(key,text){
      const state=switches.get(key);
      Object.assign(state,{stage:'switching',since:Date.now(),queued:''});
      const receipt=text?track(key,text):null;
      // The machine compares seen with what is true now, and closes nothing when they differ.
      const go=seen=>post(key,switchValue(state,text,seen),state.label);
      state.sending=text;changed();
      try{
        const {changes=[]}=await go(state.seen).catch(error=>{if(error.seen)return go(error.seen);throw error;}); // Only the count grew.
        if(changes.some(item=>item.code==='message_unconfirmed'))throw Object.assign(new Error(`Now on ${state.label}, but your message may not have arrived. Check before sending it again.`),{unconfirmed:true});
        receipt?.publish(1);opened(key);
        ended.set(key,performance.now());delete phases[key];
        Object.assign(state,{done:true,sending:''});settle(key);
      }catch(error){
        receipt?.cancel();
        Object.assign(state,{stage:'failed',error:error.message,text,sending:'',unconfirmed:error.unconfirmed||error instanceof TypeError});
      }
      changed();
    }
    const pending=key=>{const state=switches.get(key);return state?.stage==='next'&&!state.checking&&!state.queued?state:null;};
    // A reload ends the wait. Each message comes back to its own agent, and only the person sends it again.
    root.addEventListener('pagehide',()=>{
      const kept=[...switches].map(([key,{queued,sending,text}])=>[key,queued||sending||text]).filter(([,text])=>text);
      try{sessionStorage.setItem(RELOADED,JSON.stringify(kept));}catch{/* storage unavailable */}
    });
    try{
      for(const [key,text] of JSON.parse(sessionStorage.getItem(RELOADED)||'[]'))
        switches.set(key,{stage:'failed',text,unconfirmed:true,error:'The page was reloaded before the switch ended. Check the agent before sending this again.'});
      sessionStorage.removeItem(RELOADED);
    }catch{/* storage unavailable */}
    return {
      paint,choose,
      next(key){
        const state=switches.get(key),stage=state?.stage;
        // The list can name the new model before the switch is over.
        const now=stage==='switching'&&(agentOf(key)?.model||'this model')!==state.from;
        return state&&stage!=='failed'&&!state.done&&!now?state.label:'';
      },
      // Without a new message it continues where it stopped.
      empty:key=>Boolean(pending(key))&&!working(agentOf(key)),
      // A message sent while it is closing or starting would be lost, so that stays in the draft too.
      holds:key=>switches.get(key)?.stage==='switching'||switches.get(key)?.stage==='next'&&!asking(agentOf(key)),
      switching:key=>switches.get(key)?.stage==='switching'||Boolean(phases[key]),
      busy:key=>switches.get(key)?.stage==='switching'||Boolean(switches.get(key)?.queued),
      send(key,text,canSend){
        const state=switches.get(key);
        if(!state||state.stage!=='next'||state.queued!==undefined)return false;
        if(canSend&&!canSend(switchValue(state,text,state.seen)))return false;
        if(text)remember(text);
        if(state.checking||working(agentOf(key))){state.queued=text;changed();}
        else void start(key,text);
        return true;
      },
      observe(progress,asked=Infinity){
        phases=Object.fromEntries(Object.entries(progress?.switching||{}).filter(([key])=>!(ended.get(key)>asked)));
        for(const key of [...switches.keys()])settle(key);
        for(const [key,state] of switches)if(state.stage==='next'&&!state.checking&&state.queued!==undefined&&agentOf(key)&&!working(agentOf(key)))void start(key,state.queued);
        paint();
      },
    };
  }
  root.OrreryModelSwitch=Object.freeze({mount});
})(typeof window==='undefined'?globalThis:window);
