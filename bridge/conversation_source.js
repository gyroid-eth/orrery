/* Data boundary for the read-only conversation view. No terminal operations. */
(function(root){
  'use strict';
  const MESSAGES={
    claude_next_phase:'Claude history is unavailable through this protected fresh projection.',
    provider_unavailable:'This provider has no supported conversation reader.',
    dashboard_upgrade_required:'Update ORRERY Telemetry to read this agent\'s history.',
    find_busy:'Another search is running. Try again in a moment.',
    find_stopped:'The search took too long.',
    find_unavailable:'orrery-find is not installed on this computer.',
    history_stale:'Previous conversation · this record predates the current launch. Its contents are hidden.',
    dsh_decoder_unavailable:'dsh is unsupported on this cockpit: install the pinned zstandard dependency.',
    history_format_unsupported:'This native history format is not supported.',
    history_pending:'The provider has not completed its conversation header yet.',
    history_unconfirmed:'This agent has no confirmed conversation binding yet.',
    agent_unavailable:'This agent is no longer available in the live roster.',
    history_changed:'The conversation changed. Reopen Reader to read the current session.',
    history_unreadable:'The bound conversation file cannot be read.',
    record_too_large:'A provider record exceeds the reader byte limit. Retry to resume from the latest messages.',
    history_unavailable:'The provider history is unavailable.',
    history_slow:'The computer is busy. Retry in a moment.',
    dashboard_unavailable:'The telemetry dashboard could not answer. Retry in a moment.',
    reference_expired:'This reference expired or its conversation changed. Reload Reader and select it again.',
    preview_path_denied:'This file is outside the permitted preview folders.',
    preview_outside_home:'This file is outside your home folder.',
    preview_permission_denied:'OS permissions do not allow reading this file.',
    office_missing:'Install LibreOffice on the computer that holds this file.',
    office_timeout:'Conversion timed out. Open LibreOffice once on that computer, then try again.',
    office_locked:'Save a copy without a password to preview this file.',
    office_failed:'LibreOffice could not convert this file. Check that it opens without a password.',
    office_pending:'Preparing PDF with LibreOffice…',
    preview_type_denied:'This file type cannot be previewed safely.',
    mesh_step:'STEP preview unavailable. Export as STL.',
    preview_too_large:'This file exceeds the preview size or pixel limit.',
    preview_text_too_large:'This file exceeds the 131,072-character preview limit.',
    preview_not_text:'This file is binary or is not UTF-8 text.',
    preview_changed:'The file changed during this read. Select it again.',
    preview_not_found:'Not found',
    preview_unavailable:'This file could not be opened.',
  };
  const REASONS=Object.create(null);
  function reasons(codes,text){for(const code of codes.split(' '))REASONS[code]=text;}
  reasons('receipt_unavailable receipt_missing binding_missing','This launch has no saved history link; open a newly launched child to read its history.');
  reasons('awaiting_hook launch_transition','This child is still preparing its history link; leave it running and retry shortly.');
  reasons('hook_not_observed','Codex has not recorded this run; enable the ORRERY plugin, review its hooks in /hooks, then start a new Codex process.');
  reasons('receipt_predates_session','Previous conversation · this recording belongs to an earlier launch; open Reader for a newly launched child instead.');
  reasons('no_transcript native_session_missing','The provider has not saved a usable conversation yet; retry after its first message or use a newly launched child.');
  reasons('invalid_binding identity_mismatch id_mismatch session_mismatch launch_mismatch ambiguous_binding session_conflict unsupported_source','This recording cannot be matched safely to the selected child; open a newly launched child instead.');
  reasons('artifact_changed','The saved recording changed; close and reopen Reader or use a newly launched child if it remains unavailable.');
  reasons('invalid_receipt','This launch has an invalid saved history link; start a new child to create a verified recording.');
  reasons('history_unavailable','The saved conversation is unavailable; retry after startup or use a newly launched child.');
  reasons('registration_missing','This child is no longer registered; refresh the roster or open a newly launched child.');
  reasons('write_failed','The child could not save its history link; check that its recording folder is writable, then start a new child.');
  reasons('disabled','This provider has history recording disabled; enable its recording setting and start a new child.');
  reasons('protected_history_required fresh_history_provider_unavailable','This runtime cannot expose this provider history yet; use a supported Codex conversation until telemetry adds support.');
  function bindingMessage(payload){
    const own=(values,key)=>Object.prototype.hasOwnProperty.call(values,key)?values[key]:null;
    if(!['history_unconfirmed','history_stale'].includes(payload.error))return own(MESSAGES,payload.error)||'Reader could not be loaded.';
    return own(REASONS,payload.reason_code)||(payload.error==='history_stale'?REASONS.receipt_predates_session:
      'Reader has no verified recording for this launch; retry after startup or use a newly launched child.');
  }
  function bindingIdentity(current={}){
    const nativeClaude=['claude','claude-code'].includes(current.program)&&current.history_binding==='bound'&&
      current.history_session_id&&current.transcript_path&&
      Number.isFinite(current.created)&&current.created>0&&current.created<2**53&&
      typeof current.history_receipt_ts==='string'&&current.history_receipt_ts.trim().length>0;
    return JSON.stringify(['name','program','provider','history_binding','transcript_path','native_session_id',
      'history_session_id','created','mail_instance_id','mail_agent_id','terminalPaneId']
      .map(key=>current[key]??null).concat([nativeClaude?['verified-launch']:['receipt',current.history_receipt_ts??null]]));
  }
  class Source {
    static async preview(fetchResponse,signal,mesh){
      const until=Date.now()+100000;
      let response,payload;
      do{
        response=await fetchResponse();
        if(response.ok&&mesh)return response.arrayBuffer();
        payload=await response.json();
        if(payload.error!=='office_pending'||signal?.aborted)break;
        await new Promise(resolve=>setTimeout(resolve,400));
      }while(Date.now()<until);
      if(!response.ok||payload.ok!==true){const error=new Error(MESSAGES[payload.error]||'Preview is unavailable.');error.code=payload.error;throw error;}
      return payload;
    }
    constructor(fetcher=root.fetch.bind(root)){this.fetcher=fetcher;}
    async read(agent,{before=null,after=null,signal,wait=0,reader=null,limit=null}={}){
      const query=new URLSearchParams({agent});
      if(before!==null)query.set('before',before);
      // Events per page; the server takes 1..200 and defaults to 80.
      if(Number.isInteger(limit)&&limit>=1&&limit<=200)query.set('limit',String(limit));
      if(after!==null)query.set('after',after);
      // The server holds a poll of an unchanged record for up to `wait` s.
      if(after!==null&&Number.isInteger(wait)&&wait>0){
        query.set('wait',String(Math.min(wait,25)));
        // This reader's id: its next held poll takes over this one's slot.
        if(typeof reader==='string'&&/^[A-Za-z0-9_-]{16,64}$/.test(reader))query.set('reader',reader);
      }
      const response=await this.fetcher('/telemetry/conversation?'+query,{cache:'no-store',signal});
      const payload=await response.json();
      if(!response.ok||payload.ok!==true){
        const error=new Error(bindingMessage(payload));
        error.code=payload.error;error.reasonCode=payload.reason_code;throw error;
      }
      if(payload.agent!==agent||!Array.isArray(payload.events))throw new Error('Invalid conversation response.');
      return payload;
    }
    // To show a PDF in the file manager, `ref` can also be the note and link that opened it.
    async reference(ref,{signal,reveal=false,thumbnail=false,mesh}={}){
      const options={cache:'no-store',signal};
      const query=new URLSearchParams({ref});if(thumbnail)query.set('thumbnail','1');
      if(mesh)query.set('mesh',mesh);
      let url='/telemetry/conversation/preview?'+query;
      if(reveal){url='/telemetry/conversation/reveal';Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(typeof ref==='string'?{ref}:{note:ref})});}
      return Source.preview(()=>this.fetcher(url,options),signal,mesh);
    }
    stepDiff(ref,options){return this.stepReference('diff',ref,'Diff is unavailable.',options);}
    stepCommand(ref,options){return this.stepReference('detail',ref,'Command details are unavailable.',options);}
    async stepReference(endpoint,ref,message,{signal}={}){
      const response=await this.fetcher('/telemetry/conversation/'+endpoint+'?'+new URLSearchParams({ref}),
        {cache:'no-store',signal});
      const payload=await response.json();
      if(!response.ok||payload.ok!==true)throw new Error(MESSAGES[payload.error]||message);
      return payload;
    }
    async pathRequest(url,body,{signal,background=false}={}){
      const response=await this.fetcher(url,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(body),cache:'no-store',signal,...(background&&{backgroundPreview:true})});
      const payload=await response.json().catch(error=>{error.status=response.status;throw error;});
      if(!response.ok||payload.ok!==true){const error=new Error(MESSAGES[payload.error]||payload.error||'Path is unavailable.');error.code=payload.error;error.status=response.status;throw error;}
      return payload;
    }
    // Every recorded conversation of this computer, or of the one behind a relay.
    findAll(prefix,query,signal){return this.pathRequest(prefix?prefix+'/view/find':'/telemetry/conversation/find-all',query,{signal});}
    find(agent,query,options){return this.pathRequest('/telemetry/conversation/find',{agent,...query},options);}
    async probePaths(texts,options){return (await this.pathRequest('/telemetry/conversation/path-probe',options?.vault?{texts,vault:true}:{texts},options)).paths;}
    pathPreview(path,options){return this.pathRequest('/telemetry/conversation/path-image',{path,...options?.click},options);}
    imageRegion(body,options){return this.pathRequest('/telemetry/conversation/image-region',body,options);}
    mailPathPreview(path,options){return this.pathRequest('/telemetry/conversation/mail-path',{path},options);}
    async documentMedia({document,target,wiki,media},{signal,metadata=false,background=false}={}){
      const url='/telemetry/conversation/markdown-media?'+new URLSearchParams(media?{media}:{document,target,wiki:wiki?'1':'0'});
      const response=await this.fetcher(url,{cache:'no-store',signal,method:metadata?'HEAD':'GET',
        ...(background&&{backgroundPreview:true})});
      if(!response.ok){
        const code=response.headers.get('X-Orrery-Preview-Error');
        throw new Error(MESSAGES[code]||'Preview unavailable');
      }
      if(metadata)return {url,mime:response.headers.get('Content-Type')};
      return response.json();
    }
    documentLinks(document,links,options){
      return this.pathRequest('/telemetry/conversation/markdown-note',{document,links},{...options,background:true});
    }
    documentNote({document,target,wiki},options){
      return this.pathRequest('/telemetry/conversation/markdown-note',wiki===false?{document,target,wiki}:{document,target},options);
    }
    revealPath(path,options){return this.pathRequest('/telemetry/reveal-path',{path,literal:true},options);}
  }
  root.OrreryConversationSource=Object.freeze({Source,MESSAGES,REASONS,bindingMessage,bindingIdentity});
  if(typeof module!=='undefined')module.exports={Source,MESSAGES,REASONS,bindingMessage,bindingIdentity};
})(typeof window==='undefined'?globalThis:window);
