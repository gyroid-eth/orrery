/* Selected destinations and recipient visibility for composer messages.
 *
 * The composer keeps local terminal recipients exactly as before. When the
 * synthetic multi-machine preview is enabled, the same picker also offers
 * remote parties from OrreryPeerFixture. Identity is always the typed
 * (mail_instance_id, agent_id) party key, so two agents that share a name on
 * different machines remain distinct through filtering, selection, draft
 * restore and the send guard.
 */
(function(root){
  'use strict';
  const rowHeight=40,padding=4,limit=6;
  const visibilityLabels={visible:'Visible recipients',hidden:'Hidden recipients'};
  const MACHINE_FIELDS=['party','party_key','mail_instance_id','agent_id','machine_id','machine_name',
    'machine_slug','machine_glyph','machine_glyph_id','machine_emoji','machine_pattern_id','isLocal','shareable',
    'directory_stale','address_confirmation','qualified_name'];
  const PEER_STYLES_ID='promptPeerRecipientStyles';
  function recipientPrefix(mode,names,recipient,draft,deliveryPending=false){
    if(mode!=='visible'||/^\s*\//u.test(draft))return '';
    const others=names.filter(name=>name!==recipient);
    return others.length?`Also ${deliveryPending?'addressed':'sent'} to ${others.join(', ')}. You can contact each other via ORRERY Mail.\n\n`:'';
  }
  function queryAt(text,start,end){
    if(start!==end)return null;
    const match=/(?:^|\s)@([\p{L}\p{N}_-]*)$/u.exec(text.slice(0,start));
    if(!match)return null;
    const tail=/^[^\s@]*/u.exec(text.slice(start))[0];
    const complete=match[1]+tail;
    if(!/^[\p{L}\p{N}_-]*$/u.test(complete))return null;
    return {start:start-match[1].length-1,end:start+tail.length,word:match[1].toLowerCase()};
  }
  function matches(name,role,word){
    const words=value=>value.replace(/([a-z0-9])([A-Z])/g,'$1 $2').split(/[\s_-]+/);
    return [name,role,...words(name),...words(role)].some(part=>part.toLowerCase().startsWith(word));
  }
  const element=(tag,cls)=>{
    const node=document.createElement(tag);node.className=cls;return node;
  };

  function fixtureEnabled(fixture){
    try{return Boolean(fixture&&typeof fixture.isEnabled==='function'&&fixture.isEnabled());}
    catch(_){return false;}
  }
  function fixturePreferences(fixture){
    try{return fixture&&typeof fixture.getPreferences==='function'?fixture.getPreferences():null;}
    catch(_){return null;}
  }
  function localMachineDisplayName(fallback){
    const oc=root&&root.OC;
    if(oc&&oc.peer&&typeof oc.peer.localMachineName==='function'){
      try{
        const name=oc.peer.localMachineName(fallback);
        if(name)return String(name);
      }catch(_){/* fall through */}
    }
    return fallback;
  }
  function normalizeLocalDisplay(agent){
    if(!agent||typeof agent!=='object'||agent.isLocal===false)return agent;
    const localName=localMachineDisplayName(agent.machine_name||'Studio');
    if(!localName||localName===agent.machine_name)return agent;
    const slug=localName==='This machine'?'this-machine':(agent.machine_slug||localName.toLowerCase());
    return {...agent,machine_name:localName,machine_slug:slug,
      qualified_name:agent.name?agent.name+'@'+slug:agent.qualified_name};
  }
  function partyKeyOf(agent,fixture){
    if(!agent||typeof agent!=='object')return '';
    if(fixture&&typeof fixture.partyKey==='function'){
      try{const key=fixture.partyKey(agent);if(key)return key;}catch(_){/* fall through */}
    }
    if(typeof agent.party_key==='string'&&agent.party_key)return agent.party_key;
    const party=agent.party&&typeof agent.party==='object'?agent.party:agent;
    const instance=party.mail_instance_id||party.instance_id||agent.mail_instance_id||agent.machine_id||'';
    const id=party.agent_id!=null?party.agent_id:(agent.mail_agent_id!=null?agent.mail_agent_id:'');
    if(instance&&id!=='')return 'v1:'+instance+':'+id;
    return agent.name?'local:'+agent.name:'';
  }
  function cloneParty(agent){
    const copy={};
    if(!agent||typeof agent!=='object')return copy;
    for(const key of Object.keys(agent)){
      const value=agent[key];
      if(value===undefined)continue;
      try{copy[key]=JSON.parse(JSON.stringify(value));}catch(_){copy[key]=value;}
    }
    return copy;
  }
  function recipientNotices(agent,options){
    const opts=options||{};
    const notices=[];
    if(!agent||agent.isLocal!==false)return notices;
    const status=agent.address_confirmation&&agent.address_confirmation.status;
    if(status==='pending')notices.push({code:'address_pending',symbol:'!',text:'Address pending',
      aria:'Address confirmation pending'});
    else if(status==='expired')notices.push({code:'address_expired',symbol:'\u00d7',text:'Address expired',
      aria:'Address confirmation expired'});
    else if(status==='confirmed'&&opts.includeConfirmed)notices.push({code:'address_confirmed',symbol:'\u2713',
      text:'Address confirmed',aria:'Address confirmed'});
    if(agent.directory_stale)notices.push({code:'directory_stale',symbol:'~',text:'Directory stale',
      aria:'Machine directory is stale'});
    return notices;
  }
  function noticeText(agent,options){
    return recipientNotices(agent,options).map(notice=>notice.symbol+' '+notice.text).join(' \u00b7 ');
  }
  function peerSendRefusal(detail){
    const data=detail&&typeof detail==='object'?detail:{};
    const recipients=Array.isArray(data.recipients)?data.recipients:[];
    if(!recipients.length)return 'Remote Mail requires a recipient. Draft kept.';
    if(recipients.length>1){
      const hasRemote=recipients.some(recipient=>recipient&&recipient.isLocal===false);
      const hasLocal=recipients.some(recipient=>recipient&&recipient.isLocal!==false);
      if(hasRemote&&hasLocal)return 'Remote Mail cannot mix local and remote recipients. Draft kept.';
      return 'Remote Mail currently requires a single remote recipient. Draft kept.';
    }
    const recipient=recipients[0];
    if(!recipient||recipient.isLocal!==false)return 'Remote Mail requires a remote recipient. Draft kept.';
    if(recipient.shareable===false)return 'This machine is private and cannot receive Mail. Draft kept.';
    if(data.attachments&&data.attachments.length)
      return 'Attachments are not supported for remote Mail. Draft kept.';
    if(data.documentQuote)return 'Document quotes are limited to local sessions. Draft kept.';
    if(/^\s*\//.test(String(data.text||'')))return 'Slash commands are limited to local sessions. Draft kept.';
    const status=recipient.address_confirmation&&recipient.address_confirmation.status;
    if(status==='pending')return 'Waiting for address confirmation and receive approval. Draft kept.';
    if(status==='expired')return 'Address confirmation expired. Reconfirm before sending. Draft kept.';
    return '';
  }

  /* Build the picker model shared by local agents and the synthetic peers.
   * When the preview is off (or absent) the original local list is returned
   * untouched, which keeps the normal composer path unchanged. */
  function buildCandidates(localAgents,fixture){
    const agents=Array.isArray(localAgents)?localAgents.filter(Boolean):[];
    if(!fixtureEnabled(fixture))return agents.slice();
    let snapshot=null;
    try{snapshot=typeof fixture.peekSnapshot==='function'?fixture.peekSnapshot():(typeof fixture.visibleSnapshot==='function'?fixture.visibleSnapshot():null);}catch(_){snapshot=null;}
    const peerAgents=snapshot&&Array.isArray(snapshot.agents)?snapshot.agents:[];
    const machines=snapshot&&Array.isArray(snapshot.machines)?snapshot.machines:[];
    const localMachine=machines.find(machine=>machine&&machine.isLocal)||null;
    const prefs=fixturePreferences(fixture)||{};
    function enrichLocal(agent){
      const copy={};for(const key of Object.keys(agent))copy[key]=agent[key];
      const key=partyKeyOf(agent,fixture);
      const meta=peerAgents.find(peer=>peer&&peer.isLocal&&partyKeyOf(peer,fixture)===key)||
        peerAgents.find(peer=>peer&&peer.isLocal&&peer.name===agent.name);
      if(meta){
        for(const field of MACHINE_FIELDS){
          if(copy[field]==null&&meta[field]!=null)copy[field]=meta[field];
        }
      }else if(localMachine){
        if(copy.machine_id==null)copy.machine_id=localMachine.id;
        if(copy.machine_name==null)copy.machine_name=localMachine.name;
        if(copy.machine_slug==null)copy.machine_slug=localMachine.slug;
        if(copy.machine_glyph==null)copy.machine_glyph=localMachine.glyph;
        if(copy.machine_glyph_id==null)copy.machine_glyph_id=localMachine.glyph_id;
        if(copy.machine_emoji==null)copy.machine_emoji=localMachine.emoji||'';
        if(copy.machine_pattern_id==null)copy.machine_pattern_id=localMachine.pattern_id;
        if(copy.address_confirmation==null)copy.address_confirmation={status:'local',confirmation_id:null,
          expires_at:null,receive_approved:true,wake_approved:true};
      }
      if(copy.party==null&&copy.mail_instance_id&&copy.mail_agent_id!=null)
        copy.party={v:1,mail_instance_id:String(copy.mail_instance_id),agent_id:String(copy.mail_agent_id)};
      if(copy.party_key==null)copy.party_key=partyKeyOf(copy,fixture);
      copy.isLocal=true;
      copy.shareable=agent.shareable!==false;
      const displayLocal=localMachineDisplayName(copy.machine_name||(localMachine&&localMachine.name)||'Studio');
      if(displayLocal&&displayLocal!==copy.machine_name){
        const displaySlug=displayLocal==='This machine'?'this-machine':(copy.machine_slug||displayLocal.toLowerCase());
        copy.machine_name=displayLocal;
        copy.machine_slug=displaySlug;
        if(copy.name)copy.qualified_name=copy.name+'@'+displaySlug;
      }
      return copy;
    }
    const locals=agents.map(enrichLocal);
    const remotes=peerAgents.filter(agent=>agent&&agent.isLocal===false&&agent.shareable!==false)
      .map(agent=>{const copy={};for(const key of Object.keys(agent))copy[key]=agent[key];return copy;});
    const merged=[],seen=new Set();
    for(const agent of [...locals,...remotes]){
      if(!agent||!agent.name||agent.shareable===false)continue;
      const key=partyKeyOf(agent,fixture);
      if(!key||seen.has(key))continue;
      seen.add(key);merged.push(agent);
    }
    return merged.map(agent=>{
      const key=partyKeyOf(agent,fixture);
      if(key&&agent.party_key!==key)agent.party_key=key;
      if(fixture&&typeof fixture.formatRecipientLabel==='function'){
        try{
          Object.defineProperty(agent,'recipientLabel',{value:fixture.formatRecipientLabel(agent,
            {agents:merged,localBadge:prefs.localBadge}),enumerable:false,configurable:true});
        }catch(_){/* non-essential presentation metadata */}
      }
      return agent;
    });
  }

  function ensureStyles(doc){
    if(!doc||!doc.getElementById||doc.getElementById(PEER_STYLES_ID))return;
    const style=doc.createElement('style');
    style.id=PEER_STYLES_ID;
    style.textContent=`
      .prompt-mention-label{display:flex;flex-direction:column;min-width:0;gap:1px;line-height:1.12}
      .prompt-mention-label .prompt-mention-name{display:block;min-width:0}
      .prompt-mention-machine{display:inline-block;max-width:100%;font:600 10px var(--rail-sans);
        color:var(--ink-dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
        border:1px solid color-mix(in srgb,var(--ink) 28%,transparent);border-radius:999px;
        padding:0 4px;line-height:14px;flex:none}
      .prompt-mention-machine[hidden]{display:none}
      .prompt-mention-machine[data-mention-style="name-suffix"]{border-radius:3px;border-style:dashed}
      .prompt-mention-machine[data-mention-style="grouped-by-machine"]{border-radius:3px;border-style:double}
      .prompt-mention-meta{display:flex;flex-direction:column;min-width:0;gap:1px;line-height:1.12}
      .prompt-mention-status{display:block;min-width:0;font:600 10px var(--rail-sans);color:var(--ink-dim);
        white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
      .prompt-mention-status[hidden]{display:none}
      .prompt-mention-row[data-remote="1"] .prompt-mention-name{font-weight:600}
      .prompt-party-list{display:flex;flex-wrap:wrap;align-items:center;gap:2px 7px;min-width:0;
        flex:1 1 auto;max-width:100%}
      .prompt-party-list[hidden]{display:none}
      .prompt-party-chip{display:flex;align-items:baseline;gap:4px;min-width:0;max-width:100%}
      .prompt-party-name{font:600 12px var(--rail-sans);min-width:0;overflow-wrap:anywhere;word-break:break-word}
      .prompt-party-machine{flex:none;font:600 10px var(--rail-sans);color:var(--ink-dim);
        border:1px solid color-mix(in srgb,var(--ink) 30%,transparent);border-radius:999px;
        padding:0 4px;line-height:15px;white-space:nowrap}
      .prompt-party-address{flex:none;font:600 10px var(--rail-sans);color:var(--ink-dim);white-space:nowrap}
      .prompt-peer-notice{display:flex;align-items:center;gap:4px;min-width:0;max-width:100%;
        font:500 11px var(--rail-sans);color:var(--ink-dim);overflow-wrap:anywhere}
      .prompt-peer-notice[hidden]{display:none}
      .prompt-peer-confirm{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;
        margin-top:6px;padding:7px 9px;border:1px dashed var(--amber);border-radius:9px;
        background:var(--panel-2,var(--prompt-soft));color:var(--ink);font:500 12px/1.35 var(--rail-sans)}
      .prompt-peer-confirm[hidden]{display:none}
      .prompt-peer-confirm-copy{display:flex;flex-wrap:wrap;align-items:baseline;gap:3px 6px;
        flex:1 1 180px;min-width:0;overflow-wrap:anywhere}
      .prompt-peer-confirm-title{font-weight:600;color:var(--ink)}
      .prompt-peer-confirm-target{display:inline-flex;align-items:baseline;gap:4px;font-weight:600;color:var(--ink)}
      .prompt-peer-confirm-machine{font:600 10.5px var(--rail-sans);color:var(--ink-dim);
        border:1px solid color-mix(in srgb,var(--ink) 30%,transparent);border-radius:999px;padding:0 5px;line-height:16px}
      .prompt-peer-confirm-status{font:500 11px var(--rail-sans);color:var(--ink-dim)}
      .prompt-peer-confirm-actions{display:inline-flex;align-items:center;gap:5px;flex:none;margin-left:auto}
      .prompt-peer-confirm-btn{display:inline-flex;align-items:center;justify-content:center;
        min-width:28px;min-height:28px;padding:0 6px}
      .prompt-peer-confirm-btn .oc-icon{width:14px;height:14px}
      .prompt-chosen.has-remote{max-width:100%;flex-wrap:wrap;row-gap:3px}
      .prompt-chosen.has-remote .prompt-target{display:none}
      @media(max-width:480px){
        .prompt-chosen.has-remote{flex:1 1 100%;max-width:100%;flex-wrap:wrap}
        .prompt-chosen.has-remote .prompt-faces{order:1}
        .prompt-chosen.has-remote .prompt-remove-recipient{order:2;margin-left:auto}
        .prompt-chosen.has-remote .prompt-visibility{order:2}
        .prompt-chosen.has-remote .prompt-party-list{order:3;flex:1 1 100%;width:100%;max-width:100%}
        .prompt-chosen.has-remote .prompt-peer-notice{order:4;flex:1 1 100%}
        .prompt-party-chip{flex:1 1 100%;flex-wrap:wrap}
        .prompt-party-name{overflow-wrap:anywhere;flex:1 1 auto;min-width:9ch}
        .prompt-party-machine,.prompt-party-address{font-size:10px}
        .prompt-peer-confirm-actions{margin-left:0}
      }
    `;
    (doc.head||doc.documentElement).append(style);
  }

  function extractReplyContext(party,options){
    const raw=options&&options.replyContext?options.replyContext:(party&&party.replyContext?party.replyContext:party);
    if(!raw||typeof raw!=='object')return null;
    const threadKey=raw.thread_key&&typeof raw.thread_key==='object'?cloneParty(raw.thread_key):null;
    const replyTo=raw.reply_to!=null&&String(raw.reply_to).trim()?String(raw.reply_to).trim():null;
    const subject=raw.subject!=null&&String(raw.subject).trim()?String(raw.subject).trim():null;
    const senderParty=raw.sender_party&&typeof raw.sender_party==='object'
      ?normalizeLocalDisplay(cloneParty(raw.sender_party)):null;
    if(!threadKey&&!replyTo&&!subject&&!senderParty)return null;
    return {thread_key:threadKey,reply_to:replyTo,subject,sender_party:senderParty};
  }

  function mount({input,meta,portrait,getAgents,getRole,getRefusal,getProvider,onChange,onText,initialVisibility,onVisibilityChange,getPeerFixture,onConfirmRemoteSend,onRemoteCleared,getDraftState,onRemoteRefused}){
    const picker=element('div','prompt-mentions'),band=element('div','prompt-mention-band');
    picker.id='promptMentions';picker.setAttribute('role','listbox');picker.setAttribute('aria-label','Choose a recipient');
    band.setAttribute('aria-hidden','true');picker.append(band);document.body.append(picker);
    input.setAttribute('aria-controls',picker.id);
    input.setAttribute('aria-autocomplete','list');
    input.setAttribute('aria-expanded','false');
    const chosen=element('span','prompt-chosen'),faces=element('span','prompt-faces');
    const partyList=element('span','prompt-party-list');
    const count=element('span','prompt-target'),remove=element('button','prompt-remove-recipient');
    const peerNotice=element('span','prompt-peer-notice');
    peerNotice.setAttribute('role','status');peerNotice.setAttribute('aria-live','polite');peerNotice.hidden=true;
    partyList.hidden=true;
    remove.type='button';remove.textContent='\u00d7';remove.title='Clear recipients';remove.setAttribute('aria-label',remove.title);
    const visibilityControl=element('span','prompt-visibility');
    const visibilityButton=element('button','prompt-visibility-trigger');
    const visibilityMenu=element('span','prompt-visibility-menu');
    visibilityButton.type='button';visibilityButton.setAttribute('aria-haspopup','menu');
    visibilityButton.setAttribute('aria-expanded','false');visibilityButton.setAttribute('aria-controls','promptVisibilityMenu');
    visibilityMenu.id='promptVisibilityMenu';visibilityMenu.hidden=true;
    visibilityMenu.setAttribute('role','menu');visibilityMenu.setAttribute('aria-label','Recipient visibility');
    let visibility=initialVisibility==='hidden'?'hidden':'visible';
    const choices=Object.entries(visibilityLabels).map(([mode,label])=>{
      const button=element('button','prompt-visibility-option');
      button.type='button';button.tabIndex=-1;button.textContent=label;
      button.title=label+(mode==='visible'?' (To/Cc)':' (Bcc)');
      button.setAttribute('aria-label',button.title);
      button.setAttribute('role','menuitemradio');
      button.addEventListener('click',()=>{
        visibility=mode;paintVisibility();closeVisibility(true);onVisibilityChange();
      });
      visibilityMenu.append(button);
      return [mode,button];
    });
    function paintVisibility(){
      const selected=choices.find(([mode])=>mode===visibility)[1];
      visibilityButton.textContent=visibilityLabels[visibility]+' \u2304';
      visibilityButton.title=selected.title;
      visibilityButton.setAttribute('aria-label',selected.title);
      for(const [mode,button] of choices)button.setAttribute('aria-checked',String(mode===visibility));
    }
    function openVisibility(){
      visibilityMenu.hidden=false;visibilityButton.setAttribute('aria-expanded','true');
      choices.find(([mode])=>mode===visibility)[1].focus({preventScroll:true});
    }
    function closeVisibility(focus=false){
      if(visibilityMenu.hidden)return;
      visibilityMenu.hidden=true;visibilityButton.setAttribute('aria-expanded','false');
      if(focus)visibilityButton.focus({preventScroll:true});
    }
    visibilityButton.addEventListener('click',()=>visibilityMenu.hidden?openVisibility():closeVisibility(true));
    visibilityControl.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&!visibilityMenu.hidden){
        event.preventDefault();event.stopPropagation();closeVisibility(true);
      }
      if(event.key!=='ArrowDown'&&event.key!=='ArrowUp')return;
      event.preventDefault();
      if(visibilityMenu.hidden){openVisibility();return;}
      const current=choices.findIndex(([,button])=>button===document.activeElement);
      const step=event.key==='ArrowDown'?1:-1;
      choices[(current+step+choices.length)%choices.length][1].focus({preventScroll:true});
    });
    visibilityControl.append(visibilityButton,visibilityMenu);visibilityControl.hidden=true;paintVisibility();
    chosen.append(faces,partyList,count,peerNotice,visibilityControl,remove);meta.after(chosen);chosen.hidden=true;
    const peerConfirm=element('div','prompt-peer-confirm');
    peerConfirm.setAttribute('role','group');
    peerConfirm.setAttribute('aria-label','Confirm remote Mail send');
    peerConfirm.hidden=true;
    const peerConfirmCopy=element('span','prompt-peer-confirm-copy');
    const peerConfirmActions=element('span','prompt-peer-confirm-actions');
    const peerConfirmOk=element('button','oc-btn oc-btn--primary oc-btn--s prompt-peer-confirm-btn');
    peerConfirmOk.type='button';
    peerConfirmOk.dataset.peerSendConfirm='confirm';
    const peerConfirmCancel=element('button','oc-btn oc-btn--quiet oc-btn--s prompt-peer-confirm-btn');
    peerConfirmCancel.type='button';
    peerConfirmCancel.dataset.peerSendConfirm='cancel';
    peerConfirmCancel.title='Cancel remote Mail send';
    peerConfirmCancel.setAttribute('aria-label','Cancel remote Mail send and keep draft');
    peerConfirmCancel.setAttribute('data-touch-hint','Keep draft without sending');
    const okIcon=root.OrreryIcons&&typeof root.OrreryIcons.markup==='function'?root.OrreryIcons.markup('select'):'';
    const cancelIcon=root.OrreryIcons&&typeof root.OrreryIcons.markup==='function'?root.OrreryIcons.markup('close'):'';
    if(okIcon)peerConfirmOk.innerHTML=okIcon;else peerConfirmOk.textContent='\u2713';
    if(cancelIcon)peerConfirmCancel.innerHTML=cancelIcon;else peerConfirmCancel.textContent='\u00d7';
    peerConfirmActions.append(peerConfirmOk,peerConfirmCancel);
    peerConfirm.append(peerConfirmCopy,peerConfirmActions);
    const footerHost=meta.closest&&meta.closest('.prompt-footer');
    if(footerHost)footerHost.after(peerConfirm);else chosen.after(peerConfirm);
    ensureStyles(document);
    const media=root.matchMedia('(prefers-reduced-motion: reduce)');
    const allowed=()=>!media.matches&&!document.hidden;
    const state=(value,stiffness,damping)=>({value,target:value,velocity:0,stiffness,damping});
    const height=state(0,260,24),opacity=state(0,420,32),x=state(0,900,50),y=state(0,900,50);
    const lead=state(0,620,36),trail=state(0,190,19),chip=state(1,520,16);
    const rows=new Map();
    let entries=[],selected=[],current=null,index=-1,frame=0,last=0,serial=0,removing=false;
    let replyContext=null,pendingConfirm=null,confirmTextSnapshot=null;
    const fixture=()=>typeof getPeerFixture==='function'?getPeerFixture():null;
    const clamp=value=>Math.max(0,Math.min(1,value));
    const more=part=>Math.abs(part.value-part.target)>.04||Math.abs(part.velocity)>.08;
    const step=(part,elapsed)=>{
      if(!allowed()||!more(part)){part.value=part.target;part.velocity=0;return;}
      const integrate=root.OrreryConversationMotion?.stepSpring||root.OrreryPromptSpring.step;
      integrate(part,part.target,part.stiffness,part.damping,elapsed);
    };
    function paint(){
      picker.hidden=!current&&height.value<=.04;
      picker.style.height=Math.max(0,height.value)+'px';
      picker.style.opacity=clamp(opacity.value);
      picker.style.transform=`translate(${x.value}px,${y.value}px)`;
      band.hidden=index<0;
      const top=Math.min(lead.value,trail.value);
      band.style.transform=`translateY(${top}px)`;
      band.style.height=(rowHeight+Math.abs(lead.value-trail.value))+'px';
      for(const [key,row] of rows){
        if(!row.opacity.target&&row.opacity.value<.02){row.node.remove();rows.delete(key);continue;}
        row.node.style.opacity=clamp(row.opacity.value);
        row.node.style.transform=`translateY(${row.top.value}px)`;
      }
      chosen.style.transform=`scale(${Math.max(0,chip.value)})`;
      if(removing&&chip.value<=.04){chosen.hidden=true;removing=false;}
    }
    function tick(now){
      frame=0;
      const elapsed=last?(now-last)/1000:1/60;last=now;
      const states=[height,opacity,x,y,lead,trail,chip,...[...rows.values()].flatMap(row=>[row.top,row.opacity])];
      states.forEach(part=>step(part,elapsed));
      paint();
      if(allowed()&&states.some(more))frame=requestAnimationFrame(tick);
    }
    function draw(){
      if(!allowed()){cancelAnimationFrame(frame);last=0;tick(0);}
      else if(!frame){last=0;frame=requestAnimationFrame(tick);}
    }
    function place(fresh=false){
      if(!current)return;
      const box=input.getBoundingClientRect(),style=getComputedStyle(input);
      const mirror=element('div','prompt-caret-measure');
      Object.assign(mirror.style,{left:box.x+'px',top:box.y+'px',width:input.clientWidth+'px',font:style.font,padding:style.padding});
      const mark=document.createElement('span');mark.textContent='@';
      mirror.append(input.value.slice(0,current.start),mark);document.body.append(mirror);
      const at=mark.getBoundingClientRect();mirror.remove();
      const view=root.visualViewport;
      const left=view?.offsetLeft||0,top=view?.offsetTop||0;
      const width=Math.min(320,(view?.width||innerWidth)-16);
      const bottom=top+(view?.height||innerHeight);
      const below=at.bottom-input.scrollTop+6;
      picker.style.width=width+'px';
      x.target=Math.max(left+8,Math.min(at.x-input.scrollLeft,left+(view?.width||innerWidth)-width-8));
      y.target=below+height.target<=bottom-8?below:Math.max(top+8,at.top-input.scrollTop-height.target-6);
      if(fresh){x.value=x.target;y.value=y.target;}
    }
    function participantKey(agent){return partyKeyOf(agent,fixture())||agent?.name||'';}
    function labelFor(agent,all){
      const resolved=normalizeLocalDisplay(agent);
      const fx=fixture(),enabled=fixtureEnabled(fx);
      if(enabled&&typeof fx.formatRecipientLabel==='function'){
        try{
          const label=fx.formatRecipientLabel(resolved,{agents:all||entries,localBadge:fixturePreferences(fx)?.localBadge});
          return label;
        }catch(_){/* fall back to the local label below */}
      }
      const remote=resolved&&resolved.isLocal===false;
      const machineName=String(resolved?.machine_name||(remote?'Remote':'This machine'));
      const glyphId=String(resolved?.machine_glyph_id||'').toLowerCase();
      const glyph=String(resolved?.machine_emoji||(glyphId==='emoji'?resolved?.machine_glyph:'')||'');
      return {name:String(resolved?.name||''),machineName,machineSlug:String(resolved?.machine_slug||machineName.toLowerCase()),
        glyph,glyphId:String(resolved?.machine_glyph_id||''),qualified:String(resolved?.name||'')+'@'+
        String(resolved?.machine_slug||machineName.toLowerCase()),showMachine:remote,
        display:(remote&&glyph?glyph+' ':'')+String(resolved?.name||''),ariaLabel:String(resolved?.name||'')+' on '+machineName,
        collision:false,isRemote:remote};
    }
    function makeRow(agent,key){
      const node=element('div','prompt-mention-row'),face=portrait(agent.name);
      const label=element('span','prompt-mention-label');
      const name=element('span','prompt-mention-name'),machine=element('span','prompt-mention-machine');
      const metaBox=element('span','prompt-mention-meta');
      const role=element('span','prompt-mention-role'),status=element('span','prompt-mention-status');
      const logo=element('img','prompt-mention-logo');
      logo.alt='';
      label.append(name,machine);metaBox.append(role,status);
      node.id='promptMention-'+(++serial);node.setAttribute('role','option');
      node.dataset.partyKey=key;
      node.append(face,label,metaBox,logo);
      node.addEventListener('pointerdown',event=>event.preventDefault());
      node.addEventListener('click',()=>choose(entries.findIndex(item=>participantKey(item)===key)));
      picker.append(node);
      return {node,name,machine,role,status,logo,top:state(0,260,24),opacity:state(0,420,32)};
    }
    function paintRow(agent,row){
      const fx=fixture(),enabled=fixtureEnabled(fx);
      const prefs=enabled?fixturePreferences(fx)||{}:{};
      const style=prefs.mentionStyle||'glyph-and-name';
      const label=labelFor(agent,entries);
      const remote=agent&&agent.isLocal===false;
      row.name.textContent=style==='name-suffix'&&label.showMachine?label.name+'@'+label.machineSlug:label.name;
      row.machine.textContent=label.showMachine?(label.glyph?label.glyph+' ':'')+label.machineName:'';
      row.machine.hidden=!label.showMachine;
      row.machine.dataset.mentionStyle=style;
      const notices=recipientNotices(agent);
      row.status.textContent=notices.map(notice=>notice.symbol+' '+notice.text).join(' \u00b7 ');
      row.status.hidden=!notices.length;
      const role=getRole(agent);
      row.role.textContent=role;
      const reason=enabled&&remote?'':getRefusal(agent);
      row.node.dataset.remote=remote?'1':'0';
      row.node.dataset.mentionStyle=style;
      row.node.dataset.machine=label.machineName;
      if(enabled||remote){
        const statusAria=notices.map(notice=>notice.aria).join(', ');
        row.node.setAttribute('aria-label',[label.ariaLabel,role,statusAria].filter(Boolean).join(', '));
        row.node.title=reason||[label.display,role,statusAria].filter(Boolean).join(' \u00b7 ');
      }else{
        row.node.title=reason||[agent.name,role].filter(Boolean).join(' \u00b7 ');
      }
      row.node.setAttribute('aria-disabled',String(Boolean(reason)));
      const provider=getProvider(agent);
      row.logo.hidden=!provider;
      if(provider&&row.logo.getAttribute('src')!==provider.src)row.logo.src=provider.src;
      row.logo.title=provider?.label||'';
    }
    function select(next){
      const prev=lead.target;
      index=next;
      const position=next<0?0:padding+next*rowHeight;
      lead.target=trail.target=position;
      if(position<prev){lead.stiffness=190;lead.damping=19;trail.stiffness=620;trail.damping=36;}
      else{lead.stiffness=620;lead.damping=36;trail.stiffness=190;trail.damping=19;}
      entries.forEach((entry,i)=>{
        const row=rows.get(participantKey(entry));
        if(row)row.node.setAttribute('aria-selected',String(i===index));
      });
      const active=entries[index];
      if(active){
        const row=rows.get(participantKey(active));
        if(row)input.setAttribute('aria-activedescendant',row.node.id);
      }else input.removeAttribute('aria-activedescendant');
      draw();
    }
    function close(){
      if(!current)return;
      current=null;entries=[];height.target=opacity.target=0;
      for(const row of rows.values()){row.opacity.target=0;row.node.setAttribute('aria-hidden','true');row.node.setAttribute('aria-selected','false');}
      picker.inert=true;input.setAttribute('aria-expanded','false');select(-1);
    }
    function update(){
      const query=document.activeElement===input&&queryAt(input.value,input.selectionStart,input.selectionEnd);
      if(!query){close();return false;}
      const fx=fixture(),enabled=fixtureEnabled(fx);
      const all=buildCandidates(getAgents(),fx);
      const options=all.filter(agent=>agent.name&&matches(agent.name,
        [getRole(agent),agent.machine_name||''].filter(Boolean).join(' '),query.word))
        .sort((a,b)=>{
          const refusal=Number(Boolean(enabled&&a.isLocal===false?'':getRefusal(a))) -
            Number(Boolean(enabled&&b.isLocal===false?'':getRefusal(b)));
          if(refusal)return refusal;
          if(!enabled)return 0;
          const local=Number(a.isLocal===false)-Number(b.isLocal===false);
          if(local)return local;
          return String(a.machine_name||'').localeCompare(String(b.machine_name||''))||
            String(a.name||'').localeCompare(String(b.name||''));
        })
        .slice(0,limit);
      if(!options.length){close();return false;}
      const fresh=!current,prior=entries[index]?participantKey(entries[index]):'';
      current=query;entries=options;
      const visible=new Set(entries.map(participantKey));
      for(const [key,row] of rows){
        if(visible.has(key))continue;
        row.opacity.target=0;row.top.target=Math.max(0,row.top.target-rowHeight/2);
        row.node.setAttribute('aria-hidden','true');row.node.setAttribute('aria-selected','false');
      }
      entries.forEach((agent,i)=>{
        const key=participantKey(agent);
        let row=rows.get(key);
        if(!row){row=makeRow(agent,key);rows.set(key,row);row.top.value=padding+rowHeight*i;}
        paintRow(agent,row);
        row.node.removeAttribute('aria-hidden');
        row.top.target=padding+rowHeight*i;row.opacity.target=1;
      });
      height.target=entries.length*rowHeight+padding*2;opacity.target=1;
      picker.hidden=false;picker.inert=false;input.setAttribute('aria-expanded','true');place(fresh);
      const selectedIndex=entries.findIndex(entry=>participantKey(entry)===prior&&
        !(enabled&&entry.isLocal===false?'':getRefusal(entry)));
      select(selectedIndex<0?entries.findIndex(entry=>!(enabled&&entry.isLocal===false?'':getRefusal(entry))):selectedIndex);
      return true;
    }
    function renderConfirmBar(){
      if(!pendingConfirm||!fixtureEnabled(fixture())){
        pendingConfirm=null;
        confirmTextSnapshot=null;
        peerConfirm.hidden=true;
        peerConfirmCopy.replaceChildren();
        return;
      }
      const recipient=pendingConfirm.recipient;
      const label=labelFor(recipient,[recipient]);
      const status=noticeText(recipient,{includeConfirmed:true})||'\u2713 Address confirmed';
      const title=element('span','prompt-peer-confirm-title');
      title.textContent=pendingConfirm.replyContext&&pendingConfirm.replyContext.reply_to
        ?'Confirm remote reply:':'Confirm remote Mail:';
      const target=element('span','prompt-peer-confirm-target');
      target.textContent=label.name;
      const machine=element('span','prompt-peer-confirm-machine');
      machine.textContent=(label.glyph?label.glyph+' ':'')+label.machineName;
      const statusEl=element('span','prompt-peer-confirm-status');
      statusEl.textContent=status;
      peerConfirmCopy.replaceChildren(title,target,machine,statusEl);
      if(pendingConfirm.replyContext&&pendingConfirm.replyContext.subject){
        const subj=element('span','prompt-peer-confirm-status');
        subj.textContent='\u00b7 '+pendingConfirm.replyContext.subject;
        peerConfirmCopy.append(subj);
      }
      const confirmLabel='Confirm sending remote Mail to '+label.display;
      peerConfirmOk.title='Confirm remote Mail send';
      peerConfirmOk.setAttribute('aria-label',confirmLabel+' ('+status+')');
      peerConfirmOk.setAttribute('data-touch-hint','Queue remote Mail for '+label.machineName);
      peerConfirm.hidden=false;
    }
    function clearPendingConfirm(){
      if(!pendingConfirm&&peerConfirm.hidden)return;
      pendingConfirm=null;
      confirmTextSnapshot=null;
      renderConfirmBar();
    }
    function refreshSelected(){
      if(!fixtureEnabled(fixture())){
        const hadRemote=selected.some(agent=>agent&&agent.isLocal===false);
        const hadPeerMeta=Boolean(hadRemote||replyContext||pendingConfirm||!peerNotice.hidden);
        const next=hadRemote?[]:selected.filter(agent=>agent&&agent.isLocal!==false);
        replyContext=null;
        pendingConfirm=null;
        confirmTextSnapshot=null;
        peerNotice.hidden=true;
        peerNotice.textContent='';
        renderConfirmBar();
        close();
        if(hadRemote||next.length!==selected.length){
          selected=next;
        }
        return hadPeerMeta&&hadRemote;
      }
      const all=buildCandidates(getAgents(),fixture());
      selected=selected.map(item=>{
        const key=participantKey(item);
        const isRemote=Boolean(item&&item.isLocal===false);
        const fresh=all.find(candidate=>participantKey(candidate)===key&&Boolean(candidate.isLocal===false)===isRemote)||
          (!isRemote&&item&&key==='local:'+item.name?all.find(candidate=>candidate&&candidate.isLocal!==false&&candidate.name===item.name):null);
        return fresh?{...fresh,party_key:fresh.party_key||item.party_key}:normalizeLocalDisplay(item);
      });
      if(replyContext&&replyContext.sender_party){
        replyContext={...replyContext,sender_party:normalizeLocalDisplay(replyContext.sender_party)};
      }
      return false;
    }
    function paintSelected(){
      const enabled=fixtureEnabled(fixture());
      const all=buildCandidates(getAgents(),fixture());
      const labels=selected.map(agent=>labelFor(agent,all.concat(selected)));
      const anyRemote=enabled&&selected.some(agent=>agent&&agent.isLocal===false);
      const nameList=selected.map(agent=>agent?.name||'').filter(Boolean);
      const label=nameList.length>1?`${nameList.length} agents`:nameList[0]||'';
      if(nameList.length){
        faces.replaceChildren(...nameList.slice(0,3).map(portrait));
        count.textContent=label;
        chosen.title=anyRemote?selected.map((agent,i)=>{
          const status=noticeText(agent,{includeConfirmed:true});
          return labels[i].display+(status?' \u2014 '+status:'');
        }).join('; '):nameList.join(', ');
        chosen.hidden=false;removing=false;
        chip.value=.6;chip.velocity=0;chip.target=1;
      }else if(!enabled){
        removing=false;chip.value=0;chip.velocity=0;chip.target=0;chosen.hidden=true;
      }else{removing=true;chip.target=0;}
      partyList.replaceChildren(...selected.map((agent,i)=>{
        const chipNode=element('span','prompt-party-chip');
        chipNode.dataset.partyKey=participantKey(agent);
        const name=element('span','prompt-party-name');name.textContent=agent.name||'';
        const machine=element('span','prompt-party-machine');
        machine.textContent=labels[i].showMachine||anyRemote?(labels[i].glyph?labels[i].glyph+' ':'')+labels[i].machineName:'';
        machine.hidden=!(labels[i].showMachine||anyRemote);
        const address=element('span','prompt-party-address');
        const confirmed=agent.isLocal===false?noticeText(agent,{includeConfirmed:true}):'';
        address.textContent=confirmed;
        address.hidden=!confirmed;
        chipNode.append(name,machine,address);
        chipNode.title=[labels[i].display,confirmed].filter(Boolean).join(' \u00b7 ');
        return chipNode;
      }));
      partyList.hidden=!anyRemote;
      count.hidden=anyRemote;
      chosen.classList.toggle('has-remote',anyRemote);
      peerNotice.hidden=true;peerNotice.textContent='';
      if(!anyRemote){replyContext=null;clearPendingConfirm();}
      visibilityControl.hidden=nameList.length<2;
      if(visibilityControl.hidden)closeVisibility();
      if(!nameList.length){visibility='visible';paintVisibility();}
      meta.hidden=nameList.length>0;
      onChange();draw();
    }
    function set(next,options){
      const preserveReply=Boolean(options&&options.preserveReplyContext);
      const fx=fixture(),enabled=fixtureEnabled(fx);
      const all=buildCandidates(getAgents(),fx);
      const previous=new Map(selected.map(item=>[participantKey(item),item]));
      const incoming=Array.isArray(next)?next:[];
      const resolved=[];
      for(const item of incoming){
        if(item&&typeof item==='object'){
          const wantsRemote=item.isLocal===false;
          if(wantsRemote&&!enabled)continue;
          const key=participantKey(item);
          const existing=previous.get(key);
          if(existing&&Boolean(existing.isLocal===false)===wantsRemote){resolved.push(existing);continue;}
          const candidate=all.find(entry=>participantKey(entry)===key&&Boolean(entry.isLocal===false)===wantsRemote);
          const copy={};for(const field of Object.keys(item))copy[field]=item[field];
          if(candidate)for(const field of Object.keys(candidate))if(copy[field]==null)copy[field]=candidate[field];
          if(copy.party_key==null)copy.party_key=key;
          copy.isLocal=wantsRemote?false:true;
          resolved.push(wantsRemote?copy:normalizeLocalDisplay(copy));
          continue;
        }
        const name=String(item||'');
        if(!name)continue;
        const existing=[...previous.values()].find(agent=>agent&&agent.isLocal!==false&&agent.name===name);
        if(existing){resolved.push(existing);continue;}
        const candidate=all.find(agent=>agent&&agent.isLocal!==false&&agent.name===name);
        resolved.push(candidate||{name,party_key:'local:'+name,isLocal:true,shareable:true});
      }
      const unique=[],seen=new Set();
      for(const agent of resolved){
        const key=participantKey(agent);
        if(seen.has(key))continue;
        seen.add(key);unique.push(agent);
      }
      clearPendingConfirm();
      if(!preserveReply)replyContext=null;
      const same=unique.length===selected.length&&unique.every((agent,i)=>
        participantKey(agent)===participantKey(selected[i]));
      if(same){
        if(preserveReply)onChange();
        return;
      }
      selected=unique;
      paintSelected();
    }
    function choose(i){
      const agent=entries[i];
      if(!current||!agent)return false;
      const enabled=fixtureEnabled(fixture());
      if(!(enabled&&agent.isLocal===false)&&getRefusal(agent))return false;
      input.setRangeText('',current.start,current.end,'end');
      set([...selected,agent]);close();onText();return true;
    }
    function handleKey(event){
      if(current){
        if(event.key==='Escape'){event.preventDefault();close();return true;}
        if(event.key==='ArrowUp'||event.key==='ArrowDown'){
          event.preventDefault();
          const enabled=fixtureEnabled(fixture());
          const eligible=entries.map((agent,i)=>(enabled&&agent.isLocal===false?'':getRefusal(agent))?-1:i).filter(i=>i>=0);
          if(eligible.length){
            const direction=event.key==='ArrowDown'?1:-1;
            select(eligible[(eligible.indexOf(index)+direction+eligible.length)%eligible.length]);
          }
          return true;
        }
        if((event.key==='Enter'&&!event.shiftKey)||event.key==='Tab'){
          if(event.key==='Tab'&&index<0){close();return false;}
          event.preventDefault();choose(index);return true;
        }
      }
      if(pendingConfirm&&event.key==='Escape'){
        event.preventDefault();
        clearPendingConfirm();
        input.focus({preventScroll:true});
        return true;
      }
      if(!visibilityMenu.hidden&&event.key==='Escape'){
        event.preventDefault();
        closeVisibility(true);
        return true;
      }
      if(event.key==='Backspace'&&selected.length&&input.selectionStart===0&&input.selectionEnd===0){
        event.preventDefault();set(selected.slice(0,-1));return true;
      }
      return false;
    }
    function showPeerNotice(message){
      peerNotice.textContent=String(message||'');
      peerNotice.hidden=!peerNotice.textContent;
      if(peerNotice.textContent)chosen.hidden=false;
    }
    function guardPeerSend(event){
      if(!fixtureEnabled(fixture()))return;
      const detail=event.detail||{};
      const reason=peerSendRefusal(detail);
      if(reason){
        event.preventDefault();
        clearPendingConfirm();
        showPeerNotice(reason);
        return;
      }
      const recipients=Array.isArray(detail.recipients)?detail.recipients:[];
      if(!detail.confirmed){
        event.preventDefault();
        peerNotice.hidden=true;peerNotice.textContent='';
        confirmTextSnapshot=String(input.value||'');
        pendingConfirm={
          recipient:cloneParty(recipients[0]),
          recipients:recipients.map(cloneParty),
          text:String(detail.text||''),
          attachments:Array.isArray(detail.attachments)?detail.attachments.slice():[],
          documentQuote:detail.documentQuote||null,
          replyContext:detail.replyContext?cloneParty(detail.replyContext):(replyContext?cloneParty(replyContext):null),
        };
        renderConfirmBar();
        peerConfirmOk.focus({preventScroll:true});
        return;
      }
      clearPendingConfirm();
      showPeerNotice('Sending remote Mail to '+recipients.map(recipient=>{
        const label=labelFor(recipient,recipients);
        return label.display+' ('+noticeText(recipient,{includeConfirmed:true})+')';
      }).join(', '));
    }
    peerConfirmOk.addEventListener('click',()=>{
      if(!pendingConfirm)return;
      const payload=pendingConfirm;
      const liveText=String(input.value||'');
      const liveRecipients=selected.map(cloneParty);
      const liveState=typeof getDraftState==='function'?getDraftState()||{}:{};
      const liveAttachments=Array.isArray(liveState.attachments)?liveState.attachments.slice():payload.attachments;
      const liveQuote=Object.hasOwn(liveState,'documentQuote')?liveState.documentQuote:payload.documentQuote;
      const liveDetail={
        recipients:liveRecipients,
        text:liveText,
        attachments:liveAttachments,
        documentQuote:liveQuote,
        replyContext:replyContext?cloneParty(replyContext):null,
        confirmed:true,
      };
      const refusal=peerSendRefusal(liveDetail);
      if(refusal){
        clearPendingConfirm();
        showPeerNotice(refusal);
        if(typeof onRemoteRefused==='function')onRemoteRefused(refusal);
        return;
      }
      if(!liveText.trim()){
        const reason='Remote Mail requires message text. Draft kept.';
        clearPendingConfirm();
        showPeerNotice(reason);
        if(typeof onRemoteRefused==='function')onRemoteRefused(reason);
        return;
      }
      const sameTarget=payload.recipients.length===liveRecipients.length&&
        payload.recipients.every((item,i)=>participantKey(item)===participantKey(liveRecipients[i]));
      if(liveText!==payload.text||!sameTarget){
        const reason='Draft changed. Review and confirm again.';
        clearPendingConfirm();
        showPeerNotice(reason);
        if(typeof onRemoteRefused==='function')onRemoteRefused(reason);
        return;
      }
      clearPendingConfirm();
      if(typeof onConfirmRemoteSend==='function'){
        onConfirmRemoteSend(liveDetail);
      }else{
        document.dispatchEvent(new CustomEvent('oc:peer-send-confirmed',{detail:liveDetail}));
      }
    });
    peerConfirmCancel.addEventListener('click',()=>{
      clearPendingConfirm();
      input.focus({preventScroll:true});
    });
    peerConfirm.addEventListener('keydown',event=>{
      if(event.key==='Escape'){
        event.preventDefault();
        event.stopPropagation();
        clearPendingConfirm();
        input.focus({preventScroll:true});
      }
    });
    remove.addEventListener('click',()=>{set([]);input.focus({preventScroll:true});});
    input.addEventListener('input',clearPendingConfirm);
    input.addEventListener('change',()=>{
      if(pendingConfirm&&String(input.value||'')===confirmTextSnapshot)return;
      clearPendingConfirm();
    });
    input.addEventListener('blur',close);
    input.addEventListener('click',update);
    input.addEventListener('scroll',()=>{if(current){place();draw();}});
    root.addEventListener('resize',()=>{if(current){place();draw();}});
    const reposition=()=>{if(current){place();draw();}};
    root.visualViewport?.addEventListener('resize',reposition);
    root.visualViewport?.addEventListener('scroll',reposition);
    new ResizeObserver(reposition).observe(input.closest('.promptbar'),{box:'border-box'});
    media.addEventListener('change',draw);
    document.addEventListener('visibilitychange',draw);
    document.addEventListener('oc:peer-send-draft',guardPeerSend,true);
    document.addEventListener('pointerdown',event=>{
      if(event.target!==input&&!picker.contains(event.target))close();
      if(!visibilityControl.contains(event.target))closeVisibility();
    });
    document.addEventListener('focusin',event=>{if(!visibilityControl.contains(event.target))closeVisibility();});
    picker.hidden=true;picker.inert=true;
    let lastLocalMachineName=localMachineDisplayName('Studio');
    function handlePreviewChanged(){
      lastLocalMachineName=localMachineDisplayName('Studio');
      const clearedRemote=refreshSelected();
      if(clearedRemote&&typeof onRemoteCleared==='function')onRemoteCleared();
      paintSelected();
      if(current)update();
    }
    function handleAgentsChanged(){
      if(!fixtureEnabled(fixture()))return;
      const nextLocal=localMachineDisplayName('Studio');
      const machineChanged=nextLocal!==lastLocalMachineName;
      lastLocalMachineName=nextLocal;
      if(!machineChanged&&!current)return;
      if(machineChanged){
        refreshSelected();
        if(selected.length)paintSelected();
        if(pendingConfirm)renderConfirmBar();
      }
      if(current)update();
    }
    document.addEventListener('oc:peer-preview-changed',handlePreviewChanged);
    document.addEventListener('oc:agents',handleAgentsChanged);
    return {update,close:()=>{close();closeVisibility();},handleKey,set,setParty:(party,options)=>{
      const all=buildCandidates(getAgents(),fixture());
      const key=partyKeyOf(party,fixture());
      let candidate=all.find(entry=>participantKey(entry)===key);
      if(!candidate&&party&&typeof party==='object'){
        const copy={};for(const field of Object.keys(party))copy[field]=party[field];
        if(copy.party_key==null)copy.party_key=key;
        copy.isLocal=copy.isLocal===false?false:true;
        candidate=copy.isLocal===false?copy:normalizeLocalDisplay(copy);
      }
      if(!candidate||!candidate.name||candidate.shareable===false)return false;
      replyContext=extractReplyContext(party,options);
      set([candidate],{preserveReplyContext:true});return true;
    },hasRemote:()=>selected.some(agent=>agent&&agent.isLocal===false),
      selectedParties:()=>selected.map(cloneParty),
      getReplyContext:()=>replyContext?cloneParty(replyContext):null,
      setReplyContext:ctx=>{clearPendingConfirm();replyContext=extractReplyContext(ctx);onChange();},
      clearPendingConfirm,
      get names(){return selected.map(agent=>agent?.name||'').filter(Boolean);},
      get visibility(){return visibility;}};
  }
  root.OrreryPromptRecipients=Object.freeze({mount,queryAt,matches,recipientPrefix,partyKeyOf,
    recipientNotices,noticeText,peerSendRefusal,buildCandidates});
})(window);
