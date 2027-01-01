/* Presentation and candidate detection only; the bridge owns approval parsing. */
(function(root){
  'use strict';
  // These cues come from the terminal. The bridge checks the actual question.
  const LOCALIZED_QUESTION_HINTS=[' が入力を求めています','📋 提问 · 第 '];
  const CLOSED_DISMISS_MS=1800;
  function mount({screen,getPane,getPanes,send,openTerminal,focusPrompt,onWaitingChange,onStartupChange,closeDelayMs=CLOSED_DISMISS_MS}){
    const rows=new Map(),waits=new Map(),waitCounts=new Map();
    let sequence=0,painted=null,waitingChangeQueued=false;
    // A session can have several panes. An approval takes priority over a question.
    function setWait(row,wait=null){
      if(row.wait===wait)return;
      const session=row.pane.session,counts=waitCounts.get(session)||{ask:0,question:0};
      if(row.wait)counts[row.wait]--;
      if(wait)counts[wait]++;
      row.wait=wait;
      const next=counts.ask?'ask':counts.question?'question':null;
      if(next)waitCounts.set(session,counts);else waitCounts.delete(session);
      if(next===(waits.get(session)||null))return;
      if(next)waits.set(session,next);else waits.delete(session);
      if(onWaitingChange&&!waitingChangeQueued){
        waitingChangeQueued=true;
        queueMicrotask(()=>{waitingChangeQueued=false;onWaitingChange();});
      }
    }
    const bar=document.createElement('section');bar.className='reader-approval';bar.hidden=true;bar.tabIndex=-1;
    bar.setAttribute('aria-label','Approval');
    const toggle=document.createElement('button');toggle.type='button';toggle.className='reader-approval-toggle';
    toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-live','polite');
    const details=document.createElement('div');details.className='reader-approval-details';details.hidden=true;
    details.id='reader-approval-details';toggle.setAttribute('aria-controls',details.id);
    const mainCopy=document.createElement('span');mainCopy.className='reader-approval-main-copy';
    const mainTitle=document.createElement('strong');mainTitle.className='reader-approval-main-title';
    const summary=document.createElement('span');summary.className='reader-approval-summary';
    const fold=document.createElement('span');fold.className='reader-approval-fold';
    mainCopy.append(mainTitle,summary);toggle.append(mainCopy,fold);
    const eyebrow=document.createElement('div');eyebrow.className='reader-approval-eyebrow';
    const dot=document.createElement('span');dot.className='reader-approval-dot';dot.setAttribute('aria-hidden','true');
    const eyebrowLabel=document.createElement('span'),kindLabel=document.createElement('span');kindLabel.className='reader-approval-kind';
    eyebrow.append(dot,eyebrowLabel,kindLabel);
    const title=document.createElement('h2');title.className='reader-approval-title';
    const lead=document.createElement('p');lead.className='reader-approval-lead';
    const label=document.createElement('div');label.className='reader-approval-label';
    const reason=document.createElement('p');reason.className='reader-approval-reason';
    const fullLabel=document.createElement('div');fullLabel.className='reader-approval-label';
    const full=document.createElement('pre');full.className='reader-approval-full';
    const after=document.createElement('p');after.className='reader-approval-question';
    const foot=document.createElement('p');foot.className='reader-approval-foot';
    const setText=(node,value)=>{value=value||'';if(node.textContent!==value)node.textContent=value;node.hidden=!value;};
    // These are presentation fields of an already validated bridge response.
    // No text here authorizes a choice or supplies keys.
    function requestCopy(data){
      const lines=(data.body||'').split('\n');
      if(data.startup)return {kind:data.harness==='codex'?'Codex':'Claude',title:lines[0],
        summary:lines[0],lead:lines.slice(1).join('\n')};
      if(data.kind==='question')return {kind:({hermes:'Hermes',codex:'Codex',dsh:'dsh',agy:'Antigravity',claude:'Claude'}[data.harness]||'')+' · Question',title:data.body,
        summary:data.body,lead:data.context||'',after:data.mode==='other'?'Write your answer in the message field.':''};
      if(data.kind==='read')return {kind:'Claude · Read',title:lines[0],target:lines[1],after:lines[2],
        lead:data.context||'',summary:'Read · '+(lines[1]||'').slice(5,-1).split(/[\\/]/).pop()};
      if(data.menu==='rate-reminder')return {kind:'Codex · Menu',title:data.title,summary:data.title,
        lead:'Close to keep the current model and future reminders.'};
      if(data.menu==='usage-limit')return {kind:'Antigravity · Menu',title:data.body,summary:data.body,
        lead:'Close this menu, then send your message. If the limit has not reset yet, the menu opens again.'};
      if(data.kind==='cancel')return {kind:'Menu · terminal',title:'This menu needs Terminal',lead:data.body||'',
        summary:'Menu · cancel only',after:'Only cancel is available here.'};
      if(data.kind==='permission'&&data.harness==='dsh')return {kind:'dsh · Permission',title:data.title,
        label:data.reason?'Reason':'',reason:data.reason||'',fullLabel:data.body?'Command':'',
        target:data.body||'',summary:data.summary||data.title};
      if(data.kind==='permission'&&data.harness==='agy')return {kind:'Antigravity · Permission',
        title:data.title||'Run this command?',summary:'Antigravity · Command'};
      if(data.kind==='permission')return {kind:(data.harness==='hermes'?'Hermes':'Claude')+' · '+(data.tool||'Permission'),
        title:data.title||'Command',lead:(data.harness==='hermes'?'Hermes':'Claude Code')+' needs approval for this request.',
        label:data.reason?'Reason':'',reason:data.reason||'',fullLabel:data.body?'Command':'',target:data.body||'',
        after:data.prompt||(data.harness==='hermes'?'':'Do you want to proceed?'),
        summary:data.summary||((data.tool||'Permission')+' · recorded request')};
      if(data.kind==='mcp'&&data.harness==='agy')return {kind:'Antigravity · MCP tool',title:data.title,
        lead:'Answers for this call only. To remember an answer, use Terminal.',label:'Tool',target:data.body,
        summary:'MCP tool · '+data.body};
      if(data.kind==='mcp')return {kind:'Codex · MCP tool',title:lines[0]?.startsWith('Allow the orrery-mail ')?'Allow a Mail tool?':'Allow a tool?',
        lead:lines[0],label:'Arguments',target:lines.slice(1).join('\n'),summary:'MCP tool · '+(data.summary||'').split('(')[0]};
      if(data.kind==='command'&&data.harness==='agy')return {kind:'Antigravity · Command',title:data.title,
        label:'Command',target:data.body,summary:data.body};
      if(data.kind==='command')return {kind:'Codex · Local environment',title:'Run outside the sandbox?',lead:lines[0],
        label:'Reason',reason:lines[2]?.slice(8),target:lines[3],summary:'Command · '+(lines[3]||'').split(/[\\/]/).pop()};
      return {kind:'Request incomplete',title:'Review this request in Terminal',summary:'Complete request unavailable',
        lead:'The complete request and its choices are not available here.'};
    }
    const choices=document.createElement('div');choices.className='reader-approval-choices';
    const status=document.createElement('div');status.className='reader-approval-status';status.setAttribute('role','status');
    const terminal=document.createElement('button');terminal.type='button';terminal.className='oc-btn oc-btn--quiet oc-btn--s oc-btn--auto oc-btn--text reader-approval-terminal';terminal.textContent='Open terminal to review';
    terminal.onclick=()=>openTerminal();
    details.append(eyebrow,title,lead,label,reason,fullLabel,full,after,choices,foot);bar.append(details,toggle,status,terminal);screen.append(bar);
    // These controls own their keys and must never focus the terminal beneath.
    for(const kind of ['pointerdown','mousedown','keydown','keyup'])bar.addEventListener(kind,event=>event.stopPropagation());
    function active(){return getPane();}
    // Requests whose choices have been shown, opened by the card or the operator.
    const shownRequests=new Set();
    // What the operator reads before answering. Focus and clicks hold only for this.
    const contentKey=data=>JSON.stringify([data.token,data.kind,data.title,data.body,data.question,
      (data.choices||[]).map(choice=>[choice.id,choice.label,choice.description])]);
    // The same question under a new token. Wrapping may differ after a resize.
    const questionKey=data=>JSON.stringify([data.harness,data.mode,data.multiple,data.context,data.position,data.count,
      contentKey({...data,token:0}),(data.choices||[]).map(choice=>choice.checked)]).replace(/(?:\\)+n|\s/g,'');
    // A click on the card itself drops the remembered choice.
    bar.addEventListener('pointerdown',event=>{
      const row=active()&&rows.get(active());
      if(row&&!event.target.closest('[data-choice]'))row.focus=null;
    },true);
    function record(p){
      let row=rows.get(p);
      if(!row){row={pane:p,state:'none',wait:null,open:false,seen:'',candidate:false,pending:null,dirty:false,data:{},timer:null,closeTimer:null};rows.set(p,row);}
      return row;
    }
    function clearCloseTimer(row){
      if(row.closeTimer){clearTimeout(row.closeTimer);row.closeTimer=null;}
    }
    function dismiss(row){
      clearCloseTimer(row);
      row.state='none';row.open=false;row.data={};row.selection=new Set();
    }
    function dismissUnavailable(row){
      if(row.state==='unavailable'&&!row.candidate)dismiss(row);
    }
    function visible(p){
      if(!p)return false;
      const cell=p.host.closest('.split-cell');
      return (cell||screen).classList.contains('conversation-open');
    }
    function focusBar(){bar.focus({preventScroll:true});}
    const selection=row=>[...(row.selection||[])].sort((a,b)=>a-b);
    const blockingRequest=row=>row.pending?.background?null:row.pending;
    function paint(){
      const p=active(),row=p&&rows.get(p);
      const hadFocus=bar.contains(document.activeElement);
      bar.hidden=!row||row.state==='none'||!visible(p);
      onStartupChange?.(!bar.hidden&&row.data?.startup&&['ready','sending'].includes(row.state)?p.session:null);
      if(bar.hidden){
        painted=null;
        if(hadFocus&&visible(p)){
          const scope=p.host.closest('.split-cell')||screen;
          scope.querySelector('.conversation-panel:not([hidden]) .conversation-scroll')?.focus({preventScroll:true});
        }
        return;
      }
      const pending=blockingRequest(row);
      const data=row.data,signature=[row,row.state,row.open,data.token,data.message,data.logWarning,row.notice,pending?.id,selection(row).join(',')];
      if(painted&&signature.every((v,i)=>v===painted[i]))return;
      // Remember only a choice the operator had focused on this card. The bar
      // itself holds focus while a re-check disables the choices.
      const focused=document.activeElement;
      if(!hadFocus||painted?.[0]!==row)row.focus=null;
      else if(focused!==bar)row.focus=focused.dataset.choice?{choice:focused.dataset.choice,content:row.shown}:null;
      painted=signature;
      const content=row.shown=contentKey(data);
      if(row.focus&&row.focus.content!==content)row.focus=null;
      // Showing the choices uses up the one default focus of this request,
      // even while a re-check keeps them disabled.
      if(row.open&&row.state==='ready')shownRequests.add(content);
      const unchanged=()=>{
        if(contentKey(row.data)===content)return true;
        root.showToast?.('The approval changed. Review it again.',true);
        return false;
      };
      const copy=requestCopy(data);
      const waiting=data.startup?'Awaiting confirmation':data.kind==='question'?'Waiting for your answer':
        ['usage-limit','rate-reminder'].includes(data.menu)?data.title:'Approval needed';
      const summaryTitle=data.kind==='question'&&pending?'Checking the question. Please wait.':row.notice||waiting;
      setText(mainTitle,row.state==='ready'?summaryTitle:row.state==='sending'?'Sending response…':data.message||'Approval needs terminal review');
      setText(summary,copy.summary);
      setText(fold,row.open?'Hide details ▴':'Show details ▾');
      toggle.title=[mainTitle.textContent,data.summary||copy.summary].filter(Boolean).join(' · ');toggle.setAttribute('aria-expanded',String(row.open));
      details.hidden=!row.open;
      setText(eyebrowLabel,row.state==='ready'?waiting:row.state==='sending'?'Response pending':row.state==='sent'||row.state==='closed'?'Response sent':'Terminal review');
      lead.classList.toggle('reader-approval-startup',Boolean(data.startup));
      setText(kindLabel,copy.kind);setText(title,copy.title);setText(lead,copy.lead);
      setText(label,copy.label);setText(reason,copy.reason);setText(fullLabel,copy.fullLabel);setText(full,copy.target);setText(after,copy.after);
      setText(foot,data.kind&&data.kind!=='permission'&&row.state!=='ready'?data.message:'');
      choices.replaceChildren();
      if(row.open&&row.state==='ready'&&data.mode!=='other')for(const choice of data.choices||[]){
        const key=document.createElement('kbd');key.setAttribute('aria-hidden','true');
        const codexCommand=data.kind==='command'&&data.harness!=='agy';
        key.textContent=codexCommand?['Y','P','Esc'][choice.id-1]:data.kind==='cancel'?'Esc':String(choice.id);
        const choiceCopy=document.createElement('span');choiceCopy.className='reader-approval-choice-copy';
        choiceCopy.textContent=codexCommand?choice.label.replace(/ \(y\)$| \(p\)$| \(esc\)$/,''):choice.label;
        if(choice.description){
          const description=document.createElement('span');description.className='reader-approval-choice-description';
          description.textContent=choice.description;choiceCopy.append(description);
        }
        if(choice.input){
          const typed=document.createElement('div');typed.className='reader-approval-choice-input';typed.setAttribute('aria-disabled','true');
          const hint=document.createElement('span');hint.className='reader-approval-choice-hint';hint.textContent='Needs typed input';
          typed.append(key,choiceCopy,hint);typed.title=choice.description||choice.label;choices.append(typed);continue;
        }
        const button=document.createElement('button');button.type='button';
        button.append(key,choiceCopy);button.title=choice.description||choice.label;
        button.className='oc-btn oc-btn--standard oc-btn--s oc-btn--auto oc-btn--text reader-approval-choice';button.dataset.choice=String(choice.id);
        if(choice.id===data.default){
          button.classList.add('is-once');
          if(data.kind!=='question'&&!['hermes','dsh'].includes(data.harness))button.setAttribute('aria-label',choice.label+' · Allow once');
        }
        button.disabled=Boolean(pending);
        if(data.multiple){
          const on=row.selection.has(choice.id);
          button.setAttribute('aria-pressed',String(on));key.textContent=on?'✓':'○';
          button.onclick=()=>{
            if(!unchanged())return;
            if(on)row.selection.delete(choice.id);else row.selection.add(choice.id);
            paint();if(choice.other&&!on)focusPrompt?.();
          };
        }else button.onclick=()=>{
          if(!unchanged())return;
          if(choice.other)focusPrompt?.();
          else{row.focusAfterSend=Boolean(choice.tell);answer(row,choice.id);}
        };
        choices.append(button);
      }
      if(row.open&&row.state==='ready'&&data.multiple&&data.mode==='choice'){
        const submit=document.createElement('button');submit.type='button';submit.className='oc-btn oc-btn--primary oc-btn--s oc-btn--auto oc-btn--text reader-approval-choice';
        const other=data.choices.find(choice=>choice.other);
        submit.textContent='Submit choices';submit.disabled=Boolean(pending)||!row.selection.size||row.selection.has(other?.id);
        submit.onclick=()=>{if(unchanged())answer(row,selection(row));};choices.append(submit);
      }
      status.textContent=data.logWarning?'Response log could not be saved.':'';
      terminal.hidden=row.state==='ready'||row.state==='sending'||row.state==='closed';
      if(hadFocus){
        // A redraw never moves focus to a choice the operator did not have.
        const target=row.open&&row.state==='ready'&&!pending&&row.focus?choices.querySelector('[data-choice="'+row.focus.choice+'"]'):null;
        if(target)target.focus({preventScroll:true});else focusBar();
      }
    }
    toggle.onclick=()=>{
      const row=active()&&rows.get(active());if(!row)return;
      const first=!shownRequests.has(contentKey(row.data));
      row.open=!row.open;paint();
      if(row.open&&row.state==='refused'&&row.data.retryable)transmit(row,{type:'approval-inspect'});
      // The default choice gets focus once, when the operator first opens it.
      const once=first&&row.open&&row.state==='ready'?choices.querySelector('.is-once:not(:disabled)'):null;
      if(once)once.focus({preventScroll:true});
      else toggle.focus({preventScroll:true});
    };
    function recoverCheck(row){
      if(row.pending?.type!=='approval-inspect'||row.state!=='ready'||row.data.kind!=='question'||!row.candidate)return false;
      // Keep the original token. The bridge revalidates the live question on
      // every answer. Never retry a possibly delivered answer automatically.
      clearTimeout(row.timer);row.pending=null;row.dirty=false;
      row.notice='Couldn’t check the question. Try your choice again.';
      paint();settleHeld(row);return true;
    }
    // A written answer waits for the check and goes only to the question it was written for.
    function settleHeld(row){
      const held=row.held;
      if(!held||row.pending)return;
      if((['unavailable','changed','none'].includes(row.state)||(row.state==='terminal'&&!row.data.kind))&&held.checks-->0){
        transmit(row,{type:'approval-inspect'});return;
      }
      row.held=null;
      if(row.state!=='ready'||row.data.draft_empty===false||questionKey(row.data)!==held.key){held.resolve('refused');return;}
      answer(row,held.choice,held.text,result=>{
        // The bridge reports "changed" only before any key is written.
        if(result==='refused'&&row.state==='changed')row.held=held;else held.resolve(result);
      });
    }
    const dshQuestion=row=>row.data.kind==='question'&&row.data.harness==='dsh';
    function transmit(row,payload,resolve,background=false){
      // Keep the pressed choice through inspection. A new token replaces it
      // on receipt. If click wins, the bridge still checks the original token.
      if(payload.type==='approval-inspect'&&row.state==='ready'&&!row.data.startup&&
          active()===row.pane&&choices.querySelector('button:active'))background=true;
      const id='approval-'+(++sequence);row.pending={id,type:payload.type,resolve,background};paint();
      const failed=(unsent=false)=>{
        if(recoverCheck(row))return;
        if(unsent&&payload.type==='approval-answer'&&dshQuestion(row)){
          // send() returned false before socket.send. The original token
          // still has to pass the bridge checks on a manual retry.
          clearTimeout(row.timer);row.pending=null;row.state='ready';
          row.notice='Response not sent — reconnect and try again.';
          root.showToast?.(row.notice,true);
          resolve?.('refused');paint();return;
        }
        clearCloseTimer(row);
        row.pending=null;row.state=payload.type==='approval-answer'?'unknown':'unavailable';
        setWait(row);
        row.data={...row.data,message:payload.type==='approval-answer'?'Outcome unknown — check terminal':'Pane unavailable'};
        if(row.state==='unknown'&&dshQuestion(row))root.showToast?.(row.data.message,true);
        dismissUnavailable(row);
        resolve?.('unknown');paint();settleHeld(row);
      };
      try{
        const queued=send({...payload,paneId:row.pane.meta.paneId,session:row.pane.session,requestId:id});
        if(!queued){failed(queued===false);return;}
      }catch{failed();return;}
      clearTimeout(row.timer);
      row.timer=setTimeout(()=>{if(row.pending?.id===id)failed();},6000);
    }
    function answer(row,choice,text,resolve){
      if(row.state!=='ready'||blockingRequest(row)||row.held||active()!==row.pane){
        if(active()!==row.pane){
          refresh();
          root.showToast?.('The active agent changed. Open the original question to answer.',true);
        }
        resolve?.('refused');return;
      }
      clearCloseTimer(row);
      row.state='sending';
      if(row.data.kind!=='question')setWait(row);
      paint();focusBar();
      transmit(row,{type:'approval-answer',token:row.data.token,choice,operation:root.crypto.randomUUID(),
        ...(text===undefined?{}:{text})},resolve);
    }
    function question(target){
      const p=active(),row=p&&rows.get(p);
      return row?.data.kind==='question'&&p.meta.paneId===target.paneId&&p.session===target.session
        &&!['none','closed'].includes(row.state)?row:null;
    }
    // Taken at Enter: a check may replace the question while the send is prepared.
    function asked(){
      const p=active(),row=p&&question({paneId:p.meta.paneId,session:p.session});
      if(!row||row.state==='sent')return null;
      const choice=row.data.mode==='other'?0:row.data.choices?.find(option=>option.other)?.id;
      return {row,paneId:p.meta.paneId,session:p.session,key:choice!==undefined&&row.data.draft_empty!==false&&questionKey(row.data),
        choice:row.data.multiple&&choice!==0?[...new Set([...selection(row),choice])].sort((a,b)=>a-b):choice};
    }
    function answerDraft(from,text){
      const row=from?.row;
      if(!from?.key||rows.get(active())!==row||row.held||row.pending?.type==='approval-answer')return Promise.resolve('refused');
      return new Promise(resolve=>{row.held={...from,text,resolve,checks:2};settleHeld(row);});
    }
    function observe(p,force=false,followUp=false){
      if(!p||!p.term||!p.host?.isConnected)return;
      const row=record(p);
      if(p.host.dataset.snapshot==='pending')return;
      const buffer=p.term.buffer.active,lines=[];
      for(let i=buffer.baseY;i<Math.min(buffer.length,buffer.baseY+p.term.rows);i++)lines.push(buffer.getLine(i)?.translateToString(true)||'');
      const text=lines.join('\n');
      // onWriteParsed also fires for cursor-only output. Rechecking an
      // unchanged menu on each write can keep its choices disabled.
      const readyMenu=row.state==='ready'&&(row.data.kind==='question'||
        (row.data.kind==='permission'&&row.data.harness==='dsh'));
      if(row.seen===text&&(!force||readyMenu))return;
      row.seen=text;
      row.candidate=/Allow the |Would you like to run|Read outside|Allow this read outside|Do you want to proceed\?|Allow for this session|Yes, proceed|Yes, but ask again|keep allowing any reads| needs your input|to submit answer|tab to add notes \| enter to|tab or esc to clear notes \| enter to|📋 Question /.test(text)||
        /Navigate · enter Select · esc Skip|space Toggle · enter Submit · esc Skip|enter Submit · esc Back/i.test(text)||
        /Yes, I accept|Yes, I trust this folder|Yes, use my browser/.test(text)||
        /(?:^|\n) {0,6}[›❯>] ?[1-9]\. \S/.test(text)||
        text.includes('Run this command?')||
        (/↑\/↓ (?:to select, Enter to confirm|で選択、Enter で確定)/.test(text)&&/(?:^|\n) *⚠\uFE0F? +❯(?:\n|$)/.test(text))||
        /─{3,} (?:Awaiting approval|⏳ 等待审批) · |Allow this operation\?|要允许这次操作吗？|Esc (?:reject|拒绝)/.test(text)||
        LOCALIZED_QUESTION_HINTS.some(hint=>text.includes(hint));
      // The bridge can see a startup menu before xterm paints it. Keep a
      // pressed button only when the whole display matches that ready menu.
      const sameStartup=readyMenu&&row.data.startup&&
        lines.map(line=>line.trim()).filter(Boolean).join('\n')===[
          row.data.body,...row.data.choices.map(c=>(c.id===row.data.selected?'❯ ':'')+c.label),row.data.control
        ].join('\n');
      if(row.pending){
        // A different frame must block the old choices even mid-inspection.
        if(row.pending.background&&row.data.startup&&!sameStartup){row.pending.background=false;paint();}
        row.dirty=true;return;
      }
      if(!row.candidate){
        dismissUnavailable(row);
        if(!['none','closed'].includes(row.state))transmit(row,{type:'approval-inspect'});
        paint();return;
      }
      // A redraw during every inspect can otherwise renew the disabled state
      // indefinitely. An answer supersedes this follow-up by request ID and
      // the bridge checks the token against the live menu before input.
      const background=sameStartup||(followUp&&readyMenu&&row.data.harness==='dsh');
      transmit(row,{type:'approval-inspect'},undefined,background);
    }
    function receive(message){
      if(message.type!=='approval')return;
      const p=[...getPanes()].find(p=>p.meta.paneId===message.paneId&&p.session===message.session);
      const row=p&&rows.get(p);
      if(!row||row.pending?.id!==message.requestId)return;
      if(message.state==='unavailable'&&recoverCheck(row))return;
      row.notice='';
      const {type,resolve}=row.pending;
      const recheckQuestion=type==='approval-answer'&&message.state==='refused'&&row.data.kind==='question';
      const dshAnswer=type==='approval-answer'&&dshQuestion(row);
      if(dshAnswer&&message.state!=='sent')root.showToast?.(message.message||'Outcome unknown — check terminal',true);
      clearTimeout(row.timer);row.pending=null;
      const previous=row.state;
      if(message.state==='ready'&&message.token!==row.data.token){
        row.open=message.kind==='question'||message.kind==='permission';row.data={};
        row.selection=new Set((message.choices||[]).filter(choice=>choice.checked).map(choice=>choice.id));
      }
      row.state=message.state==='none'&&['sent','closed'].includes(previous)?'closed':message.state==='none'&&previous==='unknown'?'unknown':message.state;
      if(row.state==='terminal'&&message.kind==='permission')row.open=true;
      if(row.state!=='closed')clearCloseTimer(row);
      if(['none','terminal','unavailable','changed'].includes(row.state))row.data={};
      row.data={...row.data,...message};
      if(!recheckQuestion){
        const hasMenu=row.state==='ready'||(row.state==='terminal'&&message.menu===true);
        setWait(row,hasMenu?(message.kind==='question'?'question':'ask'):null);
      }
      resolve?.(message.state==='sent'?'accepted':message.state==='unknown'?'unknown':'refused');
      if(row.state==='unknown'&&message.state==='none')row.data.message='Outcome unknown — check terminal';
      if(row.state==='none'){row.open=false;row.selection=new Set();}
      if((row.state==='sent'||row.state==='closed')&&previous!==row.state)row.open=false;
      if(message.state==='changed'){row.open=false;row.seen='';}
      // A refused write can leave the same token valid. Keep the choices
      // expanded so the existing inspection can restore them for a manual retry.
      if(message.state==='refused'&&message.retryable&&!dshAnswer)row.open=false;
      dismissUnavailable(row);
      paint();
      if(row.state==='sent'){
        if(row.focusAfterSend){row.focusAfterSend=false;focusPrompt?.();}
        row.timer=setTimeout(()=>{
          if(row.state!=='sent')return;
          row.data={...row.data,message:'Response sent — check terminal'};paint();
        },5000);
      }else if(row.state==='closed'&&!row.closeTimer){
        row.closeTimer=setTimeout(()=>{if(row.state==='closed'){dismiss(row);paint();}},closeDelayMs);
      }
      settleHeld(row);
      // Check the current screen before changing the wait after a refused question answer.
      if(row.dirty||message.state==='changed'||recheckQuestion){
        // A redraw seen during the request has not been inspected yet.
        row.dirty=false;row.seen=null;observe(p,true,true);
      }
    }
    function forget(p){
      const row=rows.get(p);
      if(!row)return;
      clearTimeout(row.timer);clearCloseTimer(row);row.pending?.resolve?.('unknown');row.held?.resolve('refused');
      setWait(row);rows.delete(p);paint();
    }
    function refresh(){paint();observe(active());}
    function disconnected(){
      for(const row of rows.values()){
        if(row.state==='sending'&&dshQuestion(row))root.showToast?.('Connection lost. Outcome unknown — check terminal',true);
        clearTimeout(row.timer);clearCloseTimer(row);row.pending?.resolve?.('unknown');row.pending=null;
        row.held?.resolve('refused');row.held=null;
        setWait(row);
        if(row.state==='none'||row.state==='closed'){row.state='none';row.open=false;row.data={};row.selection=new Set();continue;}
        row.state=row.state==='sending'?'unknown':'unavailable';
        row.data={...row.data,message:row.state==='unknown'?'Outcome unknown — check terminal':'Pane unavailable'};
        dismissUnavailable(row);
      }
      paint();
    }
    document.addEventListener('oc:focus-agent',refresh);
    document.addEventListener('oc:agents',refresh);
    const observer=new MutationObserver(records=>{
      if(records.some(r=>r.target.matches?.('.screen,.split-cell,.conversation-panel')))refresh();
    });
    observer.observe(screen,{attributes:true,subtree:true,attributeFilter:['class','hidden']});
    for(const p of getPanes())observe(p);
    return Object.freeze({observe,receive,forget,refresh,disconnected,question,asked,answerDraft,waiting:()=>waits});
  }
  root.OrreryReaderApproval=Object.freeze({mount});
})(window);
