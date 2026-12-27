(function(root){
  'use strict';
  const PAUSE=220,EASE='cubic-bezier(.22,1,.36,1)';
  const icon=(name,path)=>name&&root.OrreryIcons?.markup(name)||'<svg class="oc-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+path+'"/></svg>';
  const ICONS={search:'m21 21-4.3-4.3M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0',up:'m6 15 6-6 6 6',down:'m6 9 6 6 6-6',right:'m9 6 6 6-6 6',close:'M6 6l12 12M18 6 6 18',all:'M4 6h16M4 12h16M4 18h10',you:'M12 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M5.5 19.5a6.5 6.5 0 0 1 13 0'};
  const icons={search:icon('search',ICONS.search),up:icon('chevron-up',ICONS.up),down:icon('chevron-down',ICONS.down),right:icon('chevron-right',ICONS.right),close:icon('close',ICONS.close),all:icon('',ICONS.all),you:icon('',ICONS.you)};
  // conversation_find.py folds the same way.
  const fold=text=>text.normalize('NFKC').split(/\s+/u).filter(Boolean).join(' ').toLowerCase();
  // Marks are drawn over the text, so the rows and what Demo hides in them stay as they are.
  const painted={};
  function highlight(name){
    if(!root.CSS?.highlights||!root.Highlight)return null;
    if(!painted[name]){painted[name]=new root.Highlight();root.CSS.highlights.set(name,painted[name]);}
    return painted[name];
  }
  function ranges(element,words){
    const walker=document.createTreeWalker(element,NodeFilter.SHOW_TEXT,{acceptNode:node=>
      node.parentElement.closest('.conversation-byline,.conversation-speaker,button:not(.conversation-find-hit)')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT});
    let text='',space=false;const at=[],found=[];
    while(walker.nextNode()){
      const node=walker.currentNode;
      for(const part of node.data.matchAll(/\s+|.[\u3099\u309a\uff9e\uff9f]?/gsu)){
        const piece=/^\s/u.test(part[0])?' ':part[0].normalize('NFKC').toLowerCase();
        if(piece===' '&&space)continue;
        space=piece===' ';
        for(let n=0;n<piece.length;n++)at.push([node,part.index,part.index+part[0].length]);
        text+=piece;
      }
    }
    for(let from=0;(from=text.indexOf(words,from))>=0;from+=words.length){
      const range=document.createRange(),first=at[from],last=at[from+words.length-1];
      range.setStart(first[0],first[1]);range.setEnd(last[0],last[2]);found.push(range);
    }
    return found;
  }
  // Mask with the server's extra context before cutting either end. A
  // location label can be shorter than its source, even before the match.
  function excerpt(line,words){
    const {text,ranges}=root.OrreryDemo?.project?.(line)??{text:line,ranges:[]};
    const at=Math.max(0,line.toLowerCase().indexOf(words));
    const chars=Array.from(line),start=Math.max(0,Array.from(line.slice(0,at)).length-26);
    const offset=(count,end)=>{
      const index=chars.slice(0,count).join('').length;
      let delta=0;
      for(const span of ranges){
        if(index<=span.from)break;
        if(index<span.to)return end?span.end:span.start;
        delta=span.end-span.to;
      }
      return index+delta;
    };
    return (start?'…':'')+text.slice(offset(start,false),offset(start+240,true))+(chars.length>start+240?'…':'');
  }
  function time(ts,day=false){
    const date=new Date(ts);if(!ts||!Number.isFinite(date.getTime()))return '';
    const two=value=>String(value).padStart(2,'0'),year=date.getFullYear();
    return (year===new Date().getFullYear()?'':year+'/')+two(date.getMonth()+1)+'/'+two(date.getDate())+(day?'':' '+two(date.getHours())+':'+two(date.getMinutes()));
  }
  /* The field over a conversation. Typing folds the conversation to the
     messages that have the words; choosing one opens it in its own place. */
  function mount({touch=false,key=child=>child.dataset.eventId,thread,rows,scroll,agent,search,searchAll=null,here=()=>'',openHit=null,leave=null,row,reveal,place,restore,renderAvatar}){
    const button=(name,label)=>'<button class="oc-btn oc-btn--quiet oc-btn--s conversation-find-'+name+'" type="button" title="'+label+'" aria-label="'+label+'">'+icons[name==='open'?'search':name]+'</button>';
    const box=document.createElement('div');box.className='conversation-find';box.setAttribute('role','search');
    box.innerHTML=button('open','Find in conversation')+'<input type="text" aria-label="Find in conversation" autocomplete="off" spellcheck="false" maxlength="200" hidden>'+
      '<span class="conversation-find-count" role="status" hidden></span>'+button('all','All matches')+button('up','Previous match')+button('down','Next match')+button('close','Close');
    const get=name=>box.querySelector('.conversation-find-'+name),input=box.querySelector('input');
    const list=document.createElement('div');list.className='conversation-find-list';list.hidden=true;
    const ticks=document.createElement('div');ticks.className='conversation-find-ticks';ticks.setAttribute('aria-hidden','true');
    thread.append(list,ticks);
    let open=false,words='',view='talk',hits=[],current=null,origin=null,result=null,wide=null,timer=0,request=null,mine=[],chosen=0;
    const still=()=>root.matchMedia('(prefers-reduced-motion:reduce)').matches;
    const move=(element,frames,duration,delay=0)=>{if(!still())element.animate(frames,{duration,delay,easing:EASE,fill:'backwards'});};
    function clearMarks(){for(const [name,range] of mine)highlight(name)?.delete(range);mine=[];ticks.replaceChildren();}
    function paint(){
      clearMarks();
      const last=result?.before||result?.blocked,index=hits.findIndex(hit=>hit.id===current?.id);
      get('count').textContent=!result?'':view==='talk'&&index>=0?(hits.length-index)+'/'+hits.length+(last?'+':''):hits.length+(last?'+':'');
      for(const name of ['all','up','down'])get(name).hidden=!open||view!=='talk'||!current;
      if(!open||!words)return;
      const mark=(element,name)=>{for(const range of ranges(element,words)){highlight(name)?.add(range);mine.push([name,range]);}};
      if(view==='list'){for(const element of list.querySelectorAll('p'))mark(element,'conversation-find');return;}
      const drawn=[],height=scroll.scrollHeight,top=scroll.getBoundingClientRect().top-scroll.scrollTop;
      for(const hit of hits){
        const element=row(hit.id);if(!element)continue;
        mark(element,hit===current?'conversation-find-current':'conversation-find');
        const tick=document.createElement('i');tick.classList.toggle('current',hit===current);
        tick.style.top=(element.getBoundingClientRect().top-top)/height*100+'%';drawn.push(tick);
      }
      ticks.append(...drawn);
    }
    function select(index,shown=true){
      const all=[...list.querySelectorAll('.conversation-find-hit')];if(!all.length)return;
      chosen=(index+all.length)%all.length;
      all.forEach((element,n)=>element.classList.toggle('selected',n===chosen));
      if(shown)all[chosen].scrollIntoView({block:'nearest'});
    }
    function hitRow(hit){
      const element=document.createElement('button');element.type='button';element.className='conversation-find-hit';element.dataset.id=hit.id;
      const by=document.createElement('span'),name=document.createElement('b'),when=document.createElement('time'),text=document.createElement('p');
      by.className='conversation-find-by';
      const own=hit.role==='user'&&!hit.sender,speaker=hit.sender||hit.agent||agent();
      const face=own?document.createElement('span'):renderAvatar?.(speaker,'',null);
      if(own){face.className='conversation-find-you';face.innerHTML=icons.you;}
      if(face)by.append(face);
      name.textContent=own?'You':speaker;by.append(name);
      const about=[hit.to?.length&&'to '+hit.to.join(', '),hit.agent&&!hit.live&&'ended',hit.agent&&hit.machine].filter(Boolean).join(' · ');
      if(about){const small=document.createElement('small');small.textContent=about;by.append(small);}
      if(hit.agent){
        element.classList.toggle('ended',!hit.live);element.disabled=!hit.live&&!hit.record;
        if(element.disabled)element.title='This compressed conversation cannot be opened here.';
      }
      when.textContent=time(hit.ts);by.append(when);text.textContent=excerpt(hit.excerpt,words);element.append(by,text);
      element.addEventListener('click',()=>void (hit.agent?openHit(hit,words):choose(hit,element)));
      return element;
    }
    function action(label,symbol,run){
      const element=document.createElement('button');element.type='button';element.className='conversation-find-more';
      element.innerHTML=symbol+'<span></span>';element.querySelector('span').textContent=label;element.addEventListener('click',run);
      return element;
    }
    function summary(){
      const back=time(result.since,true),count=result.read.toLocaleString();
      if(result.error)return ['Not searched',result.error];
      if(result.blocked)return ['No matches yet','Read back to '+back+'. Older messages could not be read.'];
      if(result.before)return ['No matches yet','Read back to '+back+'. Older messages were not read.'];
      if(result.limited)return ['No matches yet','Only the latest '+count+' messages can be searched here.'];
      return ['No matches','All '+count+' messages were read'];
    }
    // The other agents, below the matches of this conversation.
    function drawWide(){
      list.append(...wide.hits.map(hitRow));
      const plural=(count,text)=>count+(count===1?' conversation ':' conversations ')+text;
      const lines=[wide.error&&'The other agents were not searched. '+wide.error,
        !wide.error&&wide.next&&'Read back to '+time(wide.back,true)+'. Older conversations were not read.',
        !wide.error&&!wide.next&&!wide.hits.length&&'No matches in the other agents',
        wide.unnamed&&plural(wide.unnamed,'without an agent name '+(wide.unnamed===1?'was':'were')+' not searched'),
        wide.unread&&plural(wide.unread,'could not be read'),...(wide.missing||[])].filter(Boolean);
      for(const line of lines){const note=document.createElement('small');note.className='conversation-find-aside';note.textContent=line;list.append(note);}
      if(wide.next)list.append(action('Keep looking in all agents',icons.up,()=>void widen(wide.next)));
      else if(wide.error)list.append(action('Search all agents',icons.search,()=>void widen()));
    }
    async function widen(next=null){
      stopLooking();const own=request=new AbortController();box.dataset.busy='';
      let page;
      try{page=await searchAll({words,...(next&&{next})},{signal:own.signal});}
      catch(error){if(own.signal.aborted)return;page={hits:[],next,back:wide?.back,error:error.message};}
      if(request!==own||!open)return;
      stopLooking();
      const prefix=here(),name=prefix?agent().split('@')[0]:agent();
      const others=page.hits.filter(hit=>!(hit.live&&(hit.prefix||'')===prefix&&hit.agent===name)),keep=list.scrollTop,first=list.querySelectorAll('.conversation-find-hit').length;
      const was=next&&wide;
      wide={...page,hits:[...(was?.hits||[]),...others],missing:[...(was?.missing||[]),...(page.missing||[])],unnamed:(was?.unnamed||0)+(page.unnamed||0),unread:(was?.unread||0)+(page.unread||0)};
      drawList(false);list.scrollTop=keep;select(first);
      [...list.children].slice(first,first+20).forEach((element,n)=>move(element,[{transform:'translateY(14px)',opacity:0},{transform:'none',opacity:1}],300,n*22));
    }
    function drawList(moving=true){
      const from=moving&&view==='talk'?new Map([...rows.children].map(child=>[key(child),child.getBoundingClientRect().top])):null;
      const [title,detail]=summary(),partial=result.before||result.blocked||result.limited||result.error;
      view='list';list.hidden=false;list.replaceChildren(...hits.map(hitRow));
      if(!hits.length||partial){
        const note=document.createElement('div'),small=document.createElement('small');note.className='conversation-find-note';
        if(!hits.length){const strong=document.createElement('b');strong.textContent=title;note.append(strong);}
        small.textContent=detail;note.append(small);list.append(note);
      }
      if(result.before&&!result.blocked)list.append(action('Keep looking',icons.up,()=>void look(result.before)));
      if(wide)drawWide();
      else if(searchAll){const more=action('Search all agents',icons.search,()=>void widen());more.insertAdjacentHTML('beforeend',icons.right);list.append(more);}
      select(Math.max(0,hits.findIndex(hit=>hit.id===current?.id)),Boolean(current));paint();
      if(from)[...list.children].forEach((element,n)=>{
        const old=from.get(element.dataset.id),shift=old===undefined?14:Math.max(-260,Math.min(260,old-element.getBoundingClientRect().top))||14;
        if(n<20)move(element,[{transform:'translateY('+shift+'px)',opacity:0},{transform:'none',opacity:1}],340,n*22);
      });
    }
    function stopLooking(){clearTimeout(timer);timer=0;request?.abort();request=null;delete box.dataset.busy;}
    async function look(before=null,draw=true){
      stopLooking();const own=request=new AbortController(),asked=words;box.dataset.busy='';
      let page;
      try{page=await search({words:asked,...(before&&{before})},{signal:own.signal});}
      catch(error){if(own.signal.aborted)return;page={hits:[],read:0,before:null,since:null,error:error.message};}
      if(request!==own||!open)return;
      stopLooking();
      if(before){
        const keep=scrollTop();hits=[...hits,...page.hits];
        result=page.error?{...result,blocked:true}:{...page,read:result.read+page.read,since:page.since||result.since,limited:page.limited||result.limited};
        if(draw){drawList();list.scrollTop=keep;}
      }else{hits=page.hits;result=page;wide=current=null;origin||=place();if(draw){drawList();list.scrollTop=0;}}
      return true;
    }
    // Opens the message that a search of all agents found, in the conversation it belongs to.
    // The phone's one Reader shows the other conversation itself; `back` puts this one again.
    function enter(asked,back){
      const saved={hits,result,wide,words,origin,top:list.scrollTop,chosen,value:input.value};
      leave=()=>{
        leave=null;stopLooking();({hits,result,wide,words,origin}=saved);current=null;input.value=saved.value;back();
        drawList(false);list.scrollTop=saved.top;select(saved.chosen,false);
      };
      // Clearing the words later stays in the conversation that is open then.
      const mine=leave;list.hidden=true;return follow(asked).then(()=>{if(leave===mine)origin=null;});
    }
    async function follow(asked){
      const at=Date.parse(asked.ts),core=fold(asked.excerpt).replace(/^…|…$/gu,''),near=hit=>Math.abs(Date.parse(hit.ts)-at)<1500;
      stopLooking();show();input.value=asked.words;words=fold(asked.words);
      for(let before=null;await look(before,false);before=result.before){
        const same=hits.filter(near),hit=same.find(hit=>fold(hit.excerpt).includes(core)||core.includes(fold(hit.excerpt).replace(/^…|…$/gu,'')))||same[0];if(hit)return choose(hit);
        if(!result.before||result.blocked||Date.parse(result.since)<at-1500)return drawList();
      }
    }
    const scrollTop=()=>list.scrollTop;
    function typed(){
      const next=fold(input.value);if(next===words)return;
      stopLooking();words=next;
      if(words){timer=setTimeout(()=>void look(),PAUSE);return;}
      hits=[];result=wide=current=null;unfold();
    }
    // Back to where the person was reading before the first word.
    function unfold(){
      const back=view==='list'&&origin;origin=null;view='talk';list.hidden=true;list.replaceChildren();paint();
      if(back)void restore(back);
    }
    async function choose(hit,element=null){
      const from=element?.getBoundingClientRect().top;current=hit;origin||=place();if(touch)input.blur();else input.focus({preventScroll:true});
      let expandedNote=false;
      const noteTarget=row=>{
        const box=row.querySelector('.sent-notes');
        if(!box?.setExpanded)return row;
        const match=ranges(box,words)[0];
        if(!match?.startContainer.parentElement.closest('.sent-extra'))return row;
        box.setExpanded(true);
        expandedNote=true;
        return match;
      };
      const target=await reveal(hit,{flash:true,travel:!element&&!still(),noteTarget});
      if(!open||current!==hit)return;
      if(!target){current=null;result={...result,error:'This message could not be opened.'};drawList();return;}
      view='talk';list.hidden=true;list.replaceChildren();paint();
      // Moving an expanded row during layout shifts the saved reading position.
      if(element&&!expandedNote){
        const distance=from-target.getBoundingClientRect().top;let past=false;
        for(const child of rows.children){
          if(child===target){past=true;move(child,[{transform:'translateY('+distance+'px)'},{transform:'none'}],360);continue;}
          const box=child.getBoundingClientRect();if(child.hidden||box.bottom<-200||box.top>root.innerHeight+200)continue;
          move(child,[{transform:'translateY('+((past?22:-22)+distance*.35)+'px)',opacity:0},{transform:'none',opacity:1}],300,50);
        }
      }
    }
    // Newest first in the list; older is up in the conversation.
    function step(delta){
      if(!hits.length)return;
      const index=hits.findIndex(hit=>hit.id===current?.id);
      void choose(hits[(index+delta+hits.length)%hits.length]);
    }
    function show(){
      open=true;box.classList.add('open');input.hidden=get('count').hidden=get('close').hidden=false;paint();
      input.focus({preventScroll:true});input.select();
    }
    function close({focus=true}={}){
      if(!open)return;
      if(leave&&focus)return leave();
      if(leave&&openHit)leave();
      stopLooking();open=false;words='';hits=[];result=wide=null;input.value='';box.classList.remove('open');
      input.hidden=get('count').hidden=get('close').hidden=true;
      // A person who opened a message goes on reading there.
      current=null;unfold();if(focus)scroll.focus({preventScroll:true});
    }
    function escape(){
      if(!open)return false;
      if(leave){leave();return true;}
      if(view==='talk'&&current)drawList();else close();
      return true;
    }
    get('open').addEventListener('click',show);get('close').addEventListener('click',()=>close());
    get('all').addEventListener('click',()=>{if(leave)return leave();if(!touch)input.focus({preventScroll:true});drawList();});
    get('up').addEventListener('click',()=>step(1));get('down').addEventListener('click',()=>step(-1));
    // A Japanese conversion is searched once, when it is settled.
    // Phone keyboards also compose plain English words, until a space.
    input.addEventListener('input',event=>{if(!event.isComposing||touch&&/^[\x00-\x7f]*$/.test(input.value))typed();});
    input.addEventListener('compositionend',typed);
    box.addEventListener('keydown',event=>{
      if(event.isComposing||event.keyCode===229)return;
      if(event.key==='Escape'){event.preventDefault();event.stopPropagation();escape();return;}
      if(event.target!==input||!['ArrowUp','ArrowDown','Enter'].includes(event.key))return;
      event.preventDefault();
      if(view==='list'){
        if(event.key!=='Enter')select(chosen+(event.key==='ArrowDown'?1:-1));
        else (list.querySelector('.conversation-find-hit.selected')||list.querySelector('.conversation-find-more'))?.click();
      }else if(current)step(event.key==='ArrowDown'||event.shiftKey?-1:1);
    });
    for(const type of ['pointerdown','mousedown'])box.addEventListener(type,event=>event.stopPropagation());
    for(const name of ['all','up','down','close'])get(name).hidden=true;
    return Object.freeze({box,show,close,escape,follow,enter,paint:()=>{if(open&&view==='talk')paint();},
      get open(){return open;},dispose(){stopLooking();clearMarks();box.remove();}});
  }
  // This computer and the others at once. `ask(prefix, body, signal)` searches one of them.
  const REFUSED={mail_only:'It is connected as Mail only.',not_found:'Update ORRERY there to search it.',peer_relay_unavailable:'It could not be reached.'};
  async function everywhere({words,next=null,machines,ask,signal}){
    const places=next||[{prefix:'',machine:''},...machines],answers=await Promise.all(places.map(async place=>{
      if(place.offline)return {place,refused:REFUSED.peer_relay_unavailable};
      try{return {place,page:await ask(place.prefix,{words,...(place.next&&{next:place.next})},signal)};}
      catch(error){if(signal.aborted)throw error;if(places.length===1&&!next)throw error;return {place,refused:REFUSED[error.code]||(error.code?error.message:'It could not be searched.')};}
    }));
    const pages=answers.filter(answer=>answer.page),sum=key=>pages.reduce((total,{page})=>total+(page[key]||0),0);
    const left=pages.filter(({page})=>page.next);
    return {
      hits:pages.flatMap(({place,page})=>page.hits.map(hit=>({...hit,prefix:place.prefix,machine:place.machine,ts:new Date(hit.ts*1000).toISOString(),
        role:hit.kind==='agent'?'assistant':'user',...(hit.kind==='mail'&&{sender:'Mail'}),...(hit.kind!=='agent'&&{to:[hit.agent]})})))
        .sort((a,b)=>b.ts.localeCompare(a.ts)),
      next:left.length?left.map(({place,page})=>({...place,next:page.next})):null,back:left.length?Math.max(...left.map(({page})=>page.back*1000)):null,
      unnamed:sum('unnamed'),unread:sum('unread'),
      missing:answers.filter(answer=>answer.refused).map(({place,refused})=>(place.machine||'This computer')+' was not searched. '+refused)};
  }
  root.OrreryConversationFind=Object.freeze({mount,everywhere,fold,ranges,excerpt});
})(window);
