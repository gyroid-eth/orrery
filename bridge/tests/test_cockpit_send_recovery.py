"""Send and Reader recovery ordering without a browser or a live terminal."""

import json
from pathlib import Path
import re
import subprocess

import pytest


BRIDGE = Path(__file__).resolve().parents[1]


def functions(*names, constants=()):
    page = (BRIDGE / 'cockpit.html').read_text()
    declarations = [re.search(rf'^const {name}=.*;$', page, re.M).group() for name in constants]
    bodies = [re.search(rf'^(?:async )?function {name}\([^\n]*\).*?^\}}',
                        page, re.M | re.S).group() for name in names]
    return '\n'.join(declarations + bodies)


def run_node(source):
    result = subprocess.run(['node', '-e', "const assert=require('node:assert/strict');\n" + source],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('same_session', [True, False])
def test_reset_keeps_reader_mounted_only_for_the_same_terminal(same_session):
    run_node(functions('closePane', 'closeSessionPanes', 'resetSession') + f"\nconst sameSession={str(same_session).lower()};\n" + r"""
    const none=()=>{}, readerOwner=Symbol('original reader');
    const pane=(id,owner)=>({session:'Fixture',meta:{paneId:id,sessionId:'$7',active:id==='%1'},
      readerOwner:owner,term:{dispose:none},host:{remove:none},tab:{remove:none},bottomJump:{remove:none}});
    const panes=new Map([['%1',pane('%1',Symbol())],['%2',pane('%2',readerOwner)]]);
    const originalPanes=[...panes.values()], forgotten=[];
    const readerApproval={forget:p=>forgotten.push(p)};
    const selectedPaneBySession=new Map([['Fixture','%2']]);
    const permissionRestarts=new Map(),sessionGroups=new Map([['Fixture',{sessionCreated:11}]]);
    const closedByBackend=new Set(),requestedSessions=new Set(['Fixture']),attachedSessions=new Set();
    const composerAttaching=new Map();
    let activeId='%2',splitVisible=false,focusedSplitSession=null,pendingJump=null,pendingStageSession=null;
    const paneWindowSelection=null,frames=[];
    const terminalHostResizeObserver={unobserve:none};
    const activeSession=()=>panes.get(activeId)?.session;
    const panesInSession=name=>[...panes.values()].filter(p=>p.session===name);
    const refreshSessionGroup=none,setGroupState=none;
    const ensureSessionGroup=name=>sessionGroups.get(name);
    function renderStage(){frames.push([activeId,panes.get(activeId)?.readerOwner]);}
    function focusStageFallback(){activeId=panes.keys().next().value??null;renderStage();}
    function focusSession(name){
      activeId=selectedPaneBySession.get(name)??[...panes.values()].find(p=>p.meta.active)?.meta.paneId;
      if(activeId)selectedPaneBySession.set(name,activeId);
      renderStage();
      return Boolean(activeId);
    }
    function createPane(session,meta,{render=true,readerOwner=Symbol()}={}){
      panes.set(meta.paneId,{...pane(meta.paneId,readerOwner),session,meta});
      if(render)renderStage();
    }
    const document={dispatchEvent:none};
    class CustomEvent {}
    resetSession({session:'Fixture',incarnation:'new',sessionCreated:sameSession?11:12,
      panes:['%1','%2'].map((paneId,i)=>({paneId,sessionId:'$7',active:i===0}))});
    assert.deepEqual(forgotten,originalPanes);
    assert.ok(frames.length);
    if(sameSession){
      assert.ok(frames.every(([id,owner])=>id==='%2'&&owner===readerOwner));
    }else assert.ok(frames.every(([id,owner])=>id&&owner&&owner!==readerOwner));
    """)


def test_reload_rejects_a_session_replaced_between_list_and_reset():
    run_node(functions('resetSession') + r"""
    const group={reloadRestore:{created:25,sessionId:'$2',reader:true}};
    const permissionRestarts=new Map(),selectedPaneBySession=new Map();
    const activeSession=()=>null,panesInSession=()=>[],ensureSessionGroup=()=>group;
    let activeId=null,splitVisible=false,focusedSplitSession=null;
    const detached=[];
    function detachSession(session,remember){detached.push([session,remember]);}
    function createPane(){assert.fail('a replacement should never be shown');}
    resetSession({session:'Fixture',sessionCreated:25,panes:[{paneId:'%6',sessionId:'$6'}]});
    resetSession({session:'Fixture',sessionCreated:26,panes:[{paneId:'%2',sessionId:'$2'}]});
    resetSession({session:'Fixture',sessionCreated:25,panes:[]});
    assert.deepEqual(detached,Array(3).fill(['Fixture',true]));
    assert.equal(group.reloadReaderOpen,undefined);
    """)


def test_quote_follows_same_pane_after_reattach_but_not_another_binding():
    run_node("const window={};\n" + (BRIDGE / 'conversation_reply.js').read_text() + r"""
    const none=()=>{};
    function node(){return {hidden:false,textContent:'',value:'',classList:{add:none,remove:none},
      style:{setProperty:none,removeProperty:none},append:none,prepend:none,replaceChildren:none,cloneNode:node,addEventListener:none,
      setAttribute:none,removeAttribute:none,closest(){return this;},
      getBoundingClientRect:()=>({height:10}),focus:none,setSelectionRange:none};}
    const document={createElement:node};
    class ResizeObserver {observe(){}}
    const host=node(),input=node(),errors=[],socket={};
    const previous={pane:{meta:{}},paneId:'%1',session:'Fixture',tmuxSessionId:'$1',tmuxSessionCreated:11,socket};
    const replacement={...previous,pane:{meta:{}}};
    let current=true;
    const reply=window.OrreryConversationReply.mount({host,input,getTarget:()=>previous,
      onError:text=>errors.push(text)});
    assert.ok(reply.add({agent:'Fixture',kind:'text',role:'assistant',eventId:'fixture',
      text:'Quoted line',isCurrent:()=>current}));
    const guard=reply.guard(['Fixture']);
    assert.equal(guard(replacement),true);
    assert.equal(errors.length,0);
    assert.equal(guard({...replacement,tmuxSessionId:'$2'}),false);
    assert.equal(guard({...replacement,tmuxSessionCreated:12}),false);
    assert.equal(guard({...replacement,paneId:'%2'}),false);
    assert.equal(guard({...replacement,socket:{}}),false);
    assert.equal(guard({...replacement,pane:{meta:{mail_agent_id:2}}}),false);
    current=false;
    assert.equal(guard(replacement),false);
    assert.equal(reply.hasReference,true);
    // An explicitly addressed peer may not have an open pane yet.
    assert.equal(reply.guard(['Other@node-b'])(null),true);
    assert.equal(reply.guard()({session:'Other'}),true);
    const staged=reply.guard(['Other@node-b']);
    reply.clear();
    assert.equal(staged(null),false);
    """)


def test_explicit_quote_checks_the_recipient_instead_of_the_focused_pane():
    run_node(functions('addresseesFor', 'withReference', 'sendPrompt') + r"""
    let addressedSend=null;const localTabKeyOf=party=>party.name;
    const heldPrompt=null;
    const none=()=>{}, promptBusy=false,unconfirmedSend=null,selectedSteerTarget=null,promptInput={value:'Draft'};
    const promptFiles={pending:false,entries:[]};
    const promptRecipients={names:['Fixture'],visibility:'hidden'},promptRecipientPins=new Map();
    const focused={session:'Other'},recipient={session:'Fixture'};
    const captureComposerTarget=()=>focused,namedComposerTarget=()=>recipient;
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,hideSendGuard=none,showToast=none;
    const readerReply={guard:()=>selected=>selected?.session==='Fixture',compose:()=>'> Quote\n\n'};
    const OrreryPromptRecipients={recipientPrefix:()=>''};
    let submitted=0;
    function sendPreparedPrompt(records,draft,compose,stillValid){
      assert.equal(records[0].target,recipient);
      assert.equal(compose(draft,records[0]),'> Quote\n\nDraft');
      assert.ok(stillValid({...recipient}));
      assert.equal(stillValid(focused),false);
      submitted++;
    }
    sendPrompt();
    assert.equal(submitted,1);
    """)


def test_late_ack_for_a_previous_quote_does_not_clear_the_current_draft():
    run_node(functions('clearDeliveredDraft') + r"""
    const none=()=>{}, promptInput={value:'Same text'};
    const promptFiles={entries:[],clear:none};
    let cleared=false;
    const readerReply={clear:()=>{cleared=true;}};
    const reportPromptOutcome=none,hideUnconfirmedSend=none,pushPromptHistory=none,saveDraft=none;
    assert.equal(clearDeliveredDraft('Fixture','Same text',()=>false),false);
    assert.equal(promptInput.value,'Same text');
    assert.equal(cleared,false);
    """)


@pytest.mark.parametrize('accepted', [True, False])
def test_reader_pending_receipt_shows_the_draft_once_and_only_acceptance_clears_it(accepted):
    check_send_receipt('accepted' if accepted else 'refused')


def test_accepted_receipt_clears_the_draft_when_the_empty_reader_mounts_during_send():
    check_send_receipt('accepted', late_reader_mount=True)


@pytest.mark.parametrize('status', ['refused', 'unknown'])
@pytest.mark.parametrize('changes', [[[]], [['Other']], [[], ['Fixture']]], ids=['clear', 'replace', 'reselect'])
def test_unconfirmed_receipt_keeps_recipient_edits_made_during_send(status, changes):
    check_send_receipt(status, recipient_edits=changes)


@pytest.mark.parametrize('status', ['accepted', 'refused', 'unknown'])
def test_converse_reads_the_reply_only_after_acceptance(status):
    check_send_receipt(status, converse=True)


@pytest.mark.parametrize('steer', [False, True], ids=['queue', 'steer'])
def test_attachment_loss_retries_queue_only(steer):
    check_send_receipt('refused' if steer else 'accepted', attachment_loss=True, steer=steer)


def test_promotion_requires_id_only_for_success():
    run_node(functions('queueOutcome') + r"""
    for(const state of ['unknown','drafted'])assert.equal(queueOutcome(state,undefined,'a'),'unknown');
    assert.equal(queueOutcome('refused',undefined,'a'),'refused');
    assert.equal(queueOutcome('accepted','a','a'),'accepted');
    assert.equal(queueOutcome('accepted','b','a'),'unknown');
    """)


def test_remote_steer_only_queues_after_matching_pre_paste_refusal():
    run_node(functions('nativeQueueText', 'remoteQueueRequest', 'withReference', 'relayRemotePrompt',
                       constants=('NATIVE_QUEUE_PROGRAMS','queuedAfterSteer')) + r"""
    const trackPrompt=()=>({cancel(){}}),remoteRelayErrorMessage=code=>code,showToast=()=>{};
    const session={mode:'mobile_input',epoch:'e',choice:'c',revision:'r'};
    const target={choice:'c',revision:'r'};
    const proof={epoch:'e',intent:'i',mode:'steer',target,state:'refused',error:'steer-unavailable'};
    (async()=>{
      for(const program of ['codex','hermes'])for(const change of [{},{error:'steer-turn-ended'},{state:'unknown'},{intent:'other'},{target:{...target,revision:'new'}},
                           {error:'steer-state-changed'},{error:'steer-draft-unconfirmed'}]){
        const calls=[];
        global.fetch=async(url,opts)=>{
          const op=url.split('/').pop();
          calls.push(op);
          if(op==='queue')assert.deepEqual(JSON.parse(opts.body),{action:'queue',choice:'c',revision:'r',epoch:'e',text:'Draft'});
          return {ok:true,json:async()=>op==='prepare'?{intent:'i'}:op==='commit'?{...proof,...change}:{epoch:'e',state:'accepted'}};
        };
        const result=await relayRemotePrompt({key:'Fixture',machine:'peer'},{
          draft:'Draft',wantsSteer:true,session,validateLines:false,vocabulary:{program},stillValid:()=>true});
        const safe=change.error==='steer-turn-ended'||program!=='hermes'&&Object.keys(change).length===0;
        assert.equal(result.ok,safe);
        assert.deepEqual(calls,safe?['prepare','commit','queue']:['prepare','commit']);
      }
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


@pytest.mark.parametrize(('status', 'state'), [
    (200, 'accepted'), (200, 'unknown'), (200, 'expired'), (200, 'drafted'), (503, 'unknown'), (503, 'refused'),
    (0, 'connection-lost'), (503, 'body-lost'),
])
def test_remote_send_keeps_the_draft_unless_the_peer_accepted_it(status, state):
    """HTTP 200 is not enough: only the receiver's accepted state is a send."""
    run_node(functions('nativeQueueText', 'remoteQueueRequest', 'withReference', 'relayRemotePrompt', 'sendRemoteTabPrompt',
                       constants=('NATIVE_QUEUE_PROGRAMS',)) + f"""
    const status={status},state={json.dumps(state)};
    """ + r"""
    const none=()=>{}, receipts=[], toasts=[], unconfirmed=[], refusals=[];
    const promptInput={value:'Draft',readOnly:false};
    const promptFiles={entries:[{name:'notes.txt',kind:'file'}],
      clear(){this.entries=[];}};
    let promptBusy=false,promptSteerPending=false,promptDraftRevision=0,readerReply=null;
    const activeRemoteSession='Alpha@host-b';
    const promptCard={refresh:none},promptRecipients={close:none},clip={disabled:false};
    const document={getElementById:()=>clip};
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,showSendGuard=none;
    const closeSlashMenu=none,hideRefusalNotice=none,hideUnconfirmedSend=none;
    const showToast=message=>toasts.push(message);
    const markUnconfirmedSend=(text,records)=>unconfirmed.push([text,records.map(record=>record.name)]);
    const setRemoteTabStatus=none,showRefusalNotice=(...args)=>refusals.push(args);
    const clearSentDraft=()=>{promptInput.value='';promptFiles.clear();};
    const conversationView={refresh:none};
    const refreshRemoteTerminal=none,REMOTE_RELAY_CODE_REASONS={};
    const programForRecord=()=>'claude-code';
    const acquireRemoteTerminalSession=async()=>({mode:'mobile_input',epoch:'e1',choice:'c1',revision:'r1'});
    const uploadRemoteAttachments=async()=>['./.orrery-input-files/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.txt'];
    const trackPrompt=()=>{const receipt={cancel(){this.cancelled=true;},publish(){}};receipts.push(receipt);return receipt;};
    const remoteRelayErrorMessage=code=>'remote:'+code;
    const fetch=async(url)=>{
      if(url.endsWith('/prepare'))return {ok:true,status:200,json:async()=>({intent:'i1',confirmation:'c1'})};
      assert.ok(url.endsWith('/commit'));
      if(state==='connection-lost')throw new TypeError('connection closed');
      if(state==='body-lost')return {ok:false,status,json:async()=>{throw new TypeError('body stream closed');}};
      const body=status===200?{ok:true,state,...(state==='drafted'?{error:'screen-changed-before-key'}:{})}:
        {error:'input_unavailable',state};
      return {ok:status===200,status,json:async()=>body};
    };
    (async()=>{
      const tab={key:'Alpha@host-b',name:'Alpha',machine:'host-b',machineName:'host-b',
        agent:{program:'claude-code'}};
      await sendRemoteTabPrompt(tab,{draft:'Draft',entries:promptFiles.entries,wantsSteer:false,
        documentQuote:null,bypassGuard:true});
      const accepted=state==='accepted';
      const uncertain=!accepted&&state!=='refused'&&state!=='expired';
      assert.equal(promptInput.value,accepted?'':'Draft');
      assert.equal(promptFiles.entries.length,accepted?0:1);
      assert.deepEqual(unconfirmed,uncertain?[['Draft',['Alpha@host-b']]]:[]);
      assert.equal(refusals.length,!accepted&&!uncertain?1:0);
      if(accepted)assert.equal(toasts.at(-1),'Sent to Alpha@host-b');
      else if(state==='drafted')assert.match(toasts.at(-1),/awaiting submission.*screen-changed-before-key/);
      else if(uncertain)assert.match(toasts.at(-1),/^Delivery unconfirmed for Alpha@host-b/);
      else assert.equal(toasts.at(-1),'remote:'+(state==='expired'?'expired':'input_unavailable'));
      assert.equal(Boolean(receipts[0].cancelled),!accepted);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


def test_expanded_steer_only_commits_matching_peer_review():
    run_node(functions('nativeQueueText', 'composedSteerText', 'withReference', 'relayRemotePrompt') + r"""
    const target={choice:'c',revision:'r'},session={...target,mode:'mobile_input',epoch:'e',cap:{steer:true}};
    const remoteTextRefusal=()=>'',trackPrompt=()=>({cancel(){}}),remoteRelayErrorMessage=()=> 'refused';
    const uploadRemoteAttachments=async()=>['./.orrery-input-files/fixture.txt'];
    (async()=>{
      for(const state of ['legacy','refused','accepted']){
        const calls=[];
        global.fetch=async(url,opts)=>{
          const op=url.split('/').pop(),body=JSON.parse(opts.body);
          calls.push(op);
          assert.equal(opts.headers['X-ORRERY-Mobile-Steer'],'2');
          const proof={epoch:'e',intent:'i',mode:'steer',target};
          if(op==='prepare'){
            assert.equal(body.text,'Read\n\n  資料\n\n./.orrery-input-files/fixture.txt');
            if(state==='legacy')return {ok:false,status:404,json:async()=>({})};
            return {ok:true,json:async()=>({...proof,state:'prepared',text:body.text,confirmation:'x'})};
          }
          return {ok:true,json:async()=>({...proof,state,error:'steer-unavailable'})};
        };
        const result=await relayRemotePrompt({key:'Example',machine:'peer'},{
          draft:'Read\r\n\r\n  資料',entries:[{}],wantsSteer:true,session,vocabulary:{program:'codex'},stillValid:()=>true});
        assert.deepEqual(calls,state==='legacy'?['prepare']:['prepare','commit']);
        assert.equal(result.ok,state==='accepted');
      }
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


def test_remote_attachment_terminates_claude_file_completion():
    run_node(functions('withReference', 'relayRemotePrompt') + r"""
    const image='/workspace/.orrery-input-images/a.png',file='./.orrery-input-files/b.txt';
    const uploadRemoteAttachments=async(tab,entries)=>entries;
    const remoteTextRefusal=()=>'',trackPrompt=()=>({publish(){},cancel(){}});
    let prepared;
    const fetch=async(url,options)=>{
      if(url.endsWith('/prepare'))prepared=JSON.parse(options.body).text;
      return {ok:true,status:200,json:async()=>({intent:'i',confirmation:'c',state:'accepted'})};
    };
    (async()=>{
      for(const [program,entries,expected] of [
        ['claude',[image],'Draft\n\n@'+image+' '],
        ['claude',[file],'Draft\n\n@'+file+' '],
        ['claude',[file,image],'Draft\n\n@'+file+'\n@'+image+' '],
        ['claude',[],'Draft'],
        ['codex',[file,image],'Draft\n\n'+file+'\n'+image],
      ]){
        prepared=null;
        await relayRemotePrompt({key:'Alpha',machine:'host'},{
          draft:'Draft',entries,vocabulary:{program},session:{mode:'mobile_input'},
        });
        assert.equal(prepared,expected);
      }
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


def test_remote_send_freezes_the_reference_before_terminal_lookup():
    run_node(functions('sendRemoteTabPrompt', 'withReference', 'sendLivePrompt', 'relayRemoteBatch',
                       'relayRemotePrompt', 'finishLiveSend', constants=('NATIVE_QUEUE_PROGRAMS',)) + r"""
    const none=()=>{},tab={key:'Alpha@host-b',name:'Alpha',machine:'host-b',agent:{}};
    const activeRemoteSession=tab.key,remoteTabForParty=()=>tab,programForRecord=()=>'codex';
    const document={getElementById:()=>({})},promptCard={refresh:none},promptRecipients={close:none,set:none};
    const promptInput={value:'Draft'},promptFiles={entries:[]};
    let promptDraftRevision=0;
    const composerVocabulary=()=>({}),remoteVocabulary=composerVocabulary,inspectPrompt=none,remoteTextRefusal=none;
    const closeSlashMenu=none,hideRefusalNotice=none,hideUnconfirmedSend=none,setRemoteTabStatus=none;
    const conversationView={refresh:none},refreshRemoteTerminal=none,trackPrompt=()=>({publish:none});
    let promptBusy=false,promptSteerPending=false,quote,notice;
    let readerReply={version:0,guard:()=>()=>true,compose:()=>quote};
    const clearSentDraft=()=>{promptInput.value=quote='';},showToast=text=>{notice=text;};
    const acquireRemoteTerminalSession=async()=>({mode:'mobile_input'});
    const sent=[];
    const fetch=async(url,options)=>{
      if(url.endsWith('/prepare')){sent.push(JSON.parse(options.body).text);return Response.json({intent:'i'});}
      return Response.json({state:'accepted'});
    };
    (async()=>{
      for(const addressed of [false,true])for(const [before,after] of [['A\n',''],['','B\n'],['A\n','B\n']]){
        quote=before;
        const args={draft:'Draft',entries:[]};
        const pending=addressed?sendLivePrompt({...args,remoteDraft:'Draft',remoteParties:[tab.agent]}):
          sendRemoteTabPrompt(tab,args);
        quote=after;readerReply.version++;
        await pending;
        assert.equal(sent.shift(),before+'Draft');
        assert.equal(quote,after);
        assert.equal(notice,'Sent to '+tab.key);
      }
      // Opening an empty Reader changes nothing. Entering the same text again is a new draft.
      for(const edited of [false,true]){
        promptInput.value='Draft';readerReply=null;
        const pending=sendLivePrompt({draft:'Draft',entries:[],remoteDraft:'Draft',remoteParties:[tab.agent]});
        readerReply={version:0};
        if(edited)promptDraftRevision++;
        await pending;
        assert.equal(promptInput.value,edited?'Draft':'');
      }
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


@pytest.mark.parametrize(('status', 'state', 'notice'), [
    (200, 'accepted', 'Interrupted'),
    (503, 'unknown', 'Could not confirm interruption'),
    (503, 'refused', 'Interrupt not sent'),
])
def test_remote_interrupt_uses_the_peer_outcome(status, state, notice):
    run_node(functions('sendInterrupt') + f"""
    const status={status},state={json.dumps(state)},notice={json.dumps(notice)};
    """ + r"""
    const tab={key:'Alpha@host-b',name:'Alpha',machine:'host-b'};
    const activeRemoteTab=()=>tab;
    const acquireRemoteTerminalSession=async()=>({mode:'direct'});
    const toasts=[];
    const showToast=(message,error)=>toasts.push([message,Boolean(error)]);
    const fetch=async(url,options)=>{
      assert.equal(url,'/telemetry/peer-relay/host-b/view/terminal/interrupt');
      assert.deepEqual(JSON.parse(options.body),{agent:'Alpha'});
      const body=status===200?{state}:{error:'input_unavailable',state};
      return {ok:status===200,status,json:async()=>body};
    };
    (async()=>{
      await sendInterrupt();
      assert.deepEqual(toasts,[[notice+' → '+tab.key,state!=='accepted']]);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


@pytest.mark.parametrize('remote_state', ['disconnected', 'unknown', 'refused', 'drafted'])
def test_live_send_keeps_unconfirmed_remote_draft_and_delivers_to_local_agent(remote_state):
    run_node(functions('nativeQueueText', 'remoteQueueRequest', 'withReference', 'sendLivePrompt', 'finishLiveSend',
                       'relayRemoteBatch', 'relayRemotePrompt', constants=('NATIVE_QUEUE_PROGRAMS',))
             + f"\nconst remoteState={json.dumps(remote_state)};\n" + r"""
    const watchLateDelivery=()=>{},snapshotDraft=()=>()=>true;
    const none=()=>{}, tab={key:'Alpha@host-b',name:'Alpha',machine:'host-b',agent:{name:'Alpha'}};
    const promptInput={value:'Draft',readOnly:false},promptDraftRevision=0;
    const toasts=[],unconfirmed=[],selections=[],keepAddressees=none;
    const promptRecipients={close:none,set:value=>selections.push(value)};
    const promptCard={refresh:none},clip={disabled:false},readerReply=null;
    const document={getElementById:()=>clip};
    const remoteTabForParty=()=>tab,remoteTextRefusal=()=>'';
    const closeSlashMenu=none,hideRefusalNotice=none,saveDraft=none;
    const acquireRemoteTerminalSession=async()=>({mode:'mobile_input',epoch:'e',choice:'c',revision:'r'});
    const sendPreparedPrompt=async()=>[{name:'Local',status:'accepted'}];
    const programForRecord=()=>'claude',trackPrompt=()=>({cancel:none});
    const remoteRelayErrorMessage=code=>code;
    let commits=0;
    const fetch=async(url)=>{
      if(url.endsWith('/prepare'))return {ok:true,status:200,json:async()=>({intent:'i',confirmation:'c'})};
      assert.ok(url.endsWith('/commit'));
      commits++;
      if(remoteState==='disconnected')throw new TypeError('connection closed');
      return {ok:true,status:200,json:async()=>({state:remoteState,
        ...(remoteState==='drafted'?{error:'screen-changed-before-key'}:{})})};
    };
    const markUnconfirmedSend=(draft,records)=>unconfirmed.push([draft,records.map(record=>record.name)]);
    const showToast=message=>toasts.push(message);
    let promptBusy=false,promptSteerPending=false;
    (async()=>{
      await sendLivePrompt({draft:'Draft',remoteDraft:'Draft',entries:[],documentQuote:null,
        remoteParties:[tab.agent],records:[{name:'Local'}],bypassGuard:true});
      assert.equal(commits,1);
      assert.deepEqual(unconfirmed,[['Draft',['Alpha@host-b']]]);
      assert.deepEqual(selections,[[tab.agent]]);
      assert.equal(promptInput.value,'Draft');
      assert.match(toasts.at(-1),/Sent to Local/);
      assert.match(toasts.at(-1),remoteState==='drafted'?/Draft awaiting submission in Alpha@host-b/:/Delivery unconfirmed for Alpha@host-b/);
      assert.doesNotMatch(toasts.at(-1),/Not sent to/);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


def check_send_receipt(status, *, late_reader_mount=False, recipient_edits=None, attachment_loss=False, steer=False,
                       converse=False):
    page = (BRIDGE / 'cockpit.html').read_text()
    recipients = re.search(r'^const promptRecipients=OrreryPromptRecipients.mount\(\{.*?^\}\);',
                           page, re.M | re.S).group()
    scenario = json.dumps(dict(status=status, lateReaderMount=late_reader_mount, recipientEdits=recipient_edits,
                               attachmentLoss=attachment_loss, steer=steer, converse=converse))
    run_node(functions('composedSteerText', 'nativeQueueText', 'trackPrompt', 'clearSentDraft', 'sameSteerTarget',
                       'sendPreparedPrompt', constants=('NATIVE_QUEUE_PROGRAMS',))
             + f"\nconst {{status,lateReaderMount,recipientEdits,attachmentLoss,steer,converse}}={scenario};\n" + r"""
    const none=()=>{}, flags=new Set(), events=[], clip={}, socket={}, keepAddressees=none;
    const target={session:'Fixture',paneId:'%1',pane:{meta:{sessionId:'$1'}},tmuxSessionId:'$1',
      incarnation:'old',socket};
    const composerSendMode='one-shot';
    let addressedSend=null,selectedSteerTarget=null;
    let promptAttemptSequence=0,promptSubmissionSequence=0,promptDraftRevision=0,promptBusy=false;
    let promptRecipientRevision=0,promptRecipientPins=new Map(),promptSteerPending=false;
    const bar={classList:{add:key=>flags.add(key),remove:key=>flags.delete(key)}};
    const promptInput={value:'Draft',closest:()=>bar,getBoundingClientRect:()=>({top:0,right:0,width:10})};
    function reply(version){return {version,clear(){if(this.version>0)this.version++;}};}
    let readerReply=lateReaderMount?null:reply(1);
    const promptFiles={entries:[],clear:none};
    const promptCard={refresh:none},recipientWrites=[];
    const OrreryPromptRecipients={mount({onChange}){
      let names=[];
      return {get names(){return names.slice();},close:none,set(next){
        recipientWrites.push(next);
        if(next.length===names.length&&next.every((name,i)=>name===names[i]))return;
        names=next;onChange();
      }};
    }};
    const recipientRefusal=none,currentAgentNamed=none,refreshComposerVocabulary=none;
    const conversationEvents={
      'oc:prompt-sending':detail=>detail.onPresented?.(),
      'oc:prompt-submitted':()=>assert.equal(promptInput.value,'')
    };
    const document={querySelector:none,getElementById:()=>clip,dispatchEvent:event=>{
      events.push(event.type);conversationEvents[event.type]?.(event.detail);
    }};
    class CustomEvent {constructor(type,{detail}){this.type=type;this.detail=detail;}}
    const beginBackendOperation=async()=>none,showToast=none,hideRefusalNotice=none,
      hideUnconfirmedSend=none,closeSlashMenu=none,pushPromptHistory=none,saveDraft=none,
      releaseComposerTarget=none,showRefusalNotice=none,logUnroutedPrompt=none,markUnconfirmedSend=none;
    const resolveComposerTarget=async()=>target,sameRecipient=()=>true,composerTargetPresent=()=>true;
    const availableSteerTarget=()=>target;
    const replacement={...target,pane:{meta:{sessionId:'$1'}},incarnation:'new'};
    let recoveries=0;
    const recoverComposerTarget=async()=>{recoveries++;return replacement;};
    const toastEl={classList:{add:none}};
    const activeSession=()=>target.session;
    const refusalLabel=()=> 'not sent';
    const readerApproval=null;
    class ComposerAttachError extends Error {}
    // Converse looks at the record before the send, and reads after it.
    const read=[];
    globalThis.OrreryVoices={typed:name=>{
      read.push([name,requests.length]);
      return converse?Promise.resolve(text=>{read.push([text,requests.length]);return taken=>read.push([taken,promptInput.value]);}):null;
    }};
    let finish;
    const requests=[];
    const requestComposerInput=(selected,message)=>new Promise(resolve=>{
      requests.push([selected,message.type]);finish=resolve;
    });
    """ + recipients + r"""
    (async()=>{
      const accepted=status==='accepted';
      if(recipientEdits)promptRecipients.set(['Fixture']);
      const done=sendPreparedPrompt([{name:'Fixture',vocabulary:{program:'agy'},draft:'Draft'}],
        'Draft',text=>text,()=>true,[],Boolean(recipientEdits),null,steer?target:null);
      await new Promise(setImmediate);
      assert.equal(promptInput.value,'Draft');
      assert.ok(flags.has('reader-send-pending'));
      if(lateReaderMount)readerReply=reply(0);
      for(const names of recipientEdits??[])promptRecipients.set(names);
      const writesBeforeAck=recipientWrites.length;
      if(attachmentLoss){
        finish({status:'refused',reason:'pane-not-attached'});
        await new Promise(setImmediate);
        assert.deepEqual(requests,steer?[[target,'steer-prompt']]:
          [[target,'submit-prompt'],[replacement,'submit-prompt']]);
        assert.equal(recoveries,steer?0:1);
      }
      if(!attachmentLoss||!steer)finish({status,reason:null});
      await done;
      assert.equal(flags.has('reader-send-pending'),false);
      assert.equal(promptInput.value,accepted?'':'Draft');
      assert.equal(readerReply.version,lateReaderMount?0:accepted?2:1);
      assert.ok(events.includes(accepted?'oc:prompt-submitted':'oc:prompt-send-cancelled'));
      assert.deepEqual(read,[['Fixture',0],...(converse?[['Draft',0],[accepted,accepted?'':'Draft']]:[])]);
      if(recipientEdits){
        assert.deepEqual(promptRecipients.names,recipientEdits.at(-1));
        assert.equal(recipientWrites.length,writesBeforeAck);
      }
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


@pytest.mark.parametrize('bypass_guard', [False, True], ids=['message', 'document-bypass'])
def test_remote_tab_reference_guard_runs_before_the_remote_send(bypass_guard):
    run_node(functions('sendRemoteTabPrompt') + f"\nconst bypassGuard={json.dumps(bypass_guard)};\n" + r"""
    const none=()=>{};
    const tab={key:'Alpha@host-b',name:'Alpha',machine:'host-b',
      replyTarget:{session:'Alpha@host-b',pane:{meta:{}},paneId:'remote:Alpha@host-b',socket:null,tmuxSessionId:''}};
    const remoteTabs=new Map([[tab.key,{replyTarget:tab.replyTarget}]]);
    const OrreryConversationDocument={formatQuote:()=>({prefix:'Quote'})};
    let sent=0,guardTarget=null;
    const readerReply={version:1,guard:()=>selected=>{guardTarget=selected;return false;},compose:()=>''};
    const promptInput={value:'Draft',readOnly:false};
    const promptFiles={entries:[]};
    const promptCard={refresh:none},promptRecipients={close:none},clip={disabled:false};
    const document={getElementById:()=>clip};
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,showSendGuard=none,showToast=none;
    const closeSlashMenu=none,hideRefusalNotice=none,hideUnconfirmedSend=none,showRefusalNotice=none;
    const promptDraftRevision=0;let promptBusy=false,promptSteerPending=false;
    const activeRemoteSession=tab.key;
    const relayRemotePrompt=async()=>{sent++;return {ok:false,message:'not sent'};};
    const setRemoteTabStatus=none,conversationView={refresh:none},remoteTerminalVisible=()=>false,pollRemoteTerminal=none;
    const clearSentDraft=none;
    (async()=>{
      const documentQuote=bypassGuard?{agent:'Fixture'}:null;
      await sendRemoteTabPrompt(tab,{draft:'Draft',entries:[],wantsSteer:false,documentQuote,bypassGuard});
      assert.equal(guardTarget,tab.replyTarget);
      assert.equal(sent,0);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


@pytest.mark.parametrize('bypass_guard', [False, True], ids=['message', 'document-bypass'])
def test_remote_only_live_send_reference_guard_runs_before_preflight(bypass_guard):
    run_node(functions('withReference', 'sendLivePrompt') + f"\nconst bypassGuard={json.dumps(bypass_guard)};\n" + r"""
    const none=()=>{};
    const party={name:'Alpha',isLocal:false,party_key:'v1:inst-b:3'};
    const tab={key:'Alpha@host-b',name:'Alpha',machine:'host-b',
      replyTarget:{session:'Alpha@host-b',pane:{meta:{}},paneId:'remote:Alpha@host-b',socket:null,tmuxSessionId:''}};
    const remoteTabs=new Map([[tab.key,{replyTarget:tab.replyTarget}]]);
    const OrreryConversationDocument={formatQuote:()=>({prefix:'Quote'})},remoteTextRefusal=()=>'';
    let relays=0,guardTarget=null;
    const remoteTabForParty=()=>tab;
    const readerReply={version:1,guard:()=>selected=>{guardTarget=selected;return false;},compose:()=>''};
    const promptInput={value:'Draft',readOnly:false};
    const promptCard={refresh:none},promptRecipients={close:none},clip={disabled:false};
    const document={getElementById:()=>clip};
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,showSendGuard=none,showToast=none;
    const closeSlashMenu=none,hideRefusalNotice=none;
    let promptBusy=false,promptSteerPending=false;
    const remoteVocabulary=()=>({});
    const relayRemoteBatch=async()=>{relays++;return [];},finishLiveSend=none,sendPreparedPrompt=async()=>[];
    (async()=>{
      const documentQuote=bypassGuard?{agent:'Fixture'}:null;
      await sendLivePrompt({draft:'Draft',remoteDraft:'Draft',entries:[],documentQuote,
        remoteParties:[party],records:[],bypassGuard});
      assert.equal(guardTarget,tab.replyTarget);
      assert.equal(relays,0);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


@pytest.mark.parametrize('draft', ['Same text', ''])
def test_unconfirmed_remote_draft_stops_before_the_remote_send_branch(draft):
    run_node(functions('markUnconfirmedSend', 'paintUnconfirmedSend', 'addresseesFor', 'withReference', 'sendPrompt') + f"\nconst draft={json.dumps(draft)};\n" + r"""
    let addressedSend=null;const localTabKeyOf=party=>party.name;
    const heldPrompt=null;
    const none=()=>{};
    let promptBusy=false;
    const promptInput={value:draft};
    const attachment={name:'notes.txt',kind:'file'};
    const promptFiles={pending:false,entries:[attachment]};
    const promptRecipients={selectedParties:()=>[],names:[],hasRemote:()=>false,visibility:'hidden'};
    const activeSession=()=>'Alpha@host-b',modelSwitch={holds:()=>false};
    globalThis.OrreryPeerFixture={isLiveMode:()=>false};
    let unconfirmedSend=null;
    const promptUnconfirmed={hidden:true,setAttribute:none},promptUnconfirmedMsg={},promptUnconfirmedAgain={},readerReply=null;
    const reportPromptOutcome=none;
    const toasts=[];
    const showToast=(message,error)=>{toasts.push([message,error]);};
    let sent=0;
    const sendRemoteTabPrompt=()=>{sent++;};
    const activeRemoteTab=()=>({key:'Alpha@host-b'});
    const selectedSteerTarget=null,availableSteerTarget=()=>null,promptCard={refresh:none};
    markUnconfirmedSend(draft,[{name:'Alpha@host-b'}],null,promptFiles.entries.slice());
    sendPrompt();
    assert.equal(sent,0);
    assert.equal(promptUnconfirmed.hidden,false);
    assert.ok(toasts.length&&toasts.at(-1)[0].includes('Delivery unconfirmed'));
    if(!draft){
      promptFiles.entries=[{...attachment}];
      sendPrompt();
      assert.equal(sent,1);
    }
    """)


@pytest.mark.parametrize('is_document', [True, False], ids=['document', 'message'])
def test_mixed_send_checks_all_recipients_for_quotes(is_document):
    run_node(functions('addresseesFor', 'withReference', 'sendPrompt') + f"\nconst isDocument={json.dumps(is_document)};\n" + r"""
    let addressedSend=null;const localTabKeyOf=party=>party.name;
    const heldPrompt=null;
    const none=()=>{},local={name:'Alpha',isLocal:true};
    const remotes=[{name:'Beta',isLocal:false},{name:'Gamma',isLocal:false}];
    const promptBusy=false,unconfirmedSend=null,selectedSteerTarget=null,promptInput={value:'Draft'};
    const promptFiles={pending:false,entries:[]};
    const promptRecipients={selectedParties:()=>[local,...remotes],names:['Alpha'],visibility:'hidden'};
    const promptRecipientPins=new Map();
    globalThis.OrreryPeerFixture={isLiveMode:()=>true};
    const remoteTabKeyOf=(party,machine=null)=>{
      assert.equal(machine,null);
      return party.name+'@host-b';
    };
    const target={session:'Alpha'},captureComposerTarget=()=>target,namedComposerTarget=()=>target;
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,hideSendGuard=none;
    const OrreryConversationDocument={formatQuote:()=>({prefix:'Quoted document'})};
    const OrreryPromptRecipients={recipientPrefix:()=>''};
    const checked=[];
    const readerReply={document:isDocument?{agent:'Alpha'}:null,compose:()=>'> Message reference',
      guard:names=>selected=>{
        checked.push(names);
        return selected===target&&(!isDocument||(names.length===1&&names[0]==='Alpha'));
      }};
    let sent=0;
    const sendLivePrompt=()=>{sent++;};
    sendPrompt();
    assert.deepEqual(checked,isDocument?[['Alpha','Beta@host-b','Gamma@host-b']]:[['Alpha']]);
    assert.equal(sent,isDocument?0:1);
    """)


def test_live_send_with_local_records_skips_the_remote_reference_recheck():
    run_node(functions('withReference', 'sendLivePrompt') + r"""
    const watchLateDelivery=()=>{},snapshotDraft=()=>()=>true;
    const none=()=>{};
    const partyA={name:'Alpha',isLocal:false},partyB={name:'Beta',isLocal:false};
    const tabA={key:'Alpha@host-b',name:'Alpha',machine:'host-b',
      replyTarget:{session:'Alpha@host-b',pane:{meta:{}},paneId:'remote:Alpha@host-b',socket:null,tmuxSessionId:''}};
    const tabB={key:'Beta@host-c',name:'Beta',machine:'host-c',
      replyTarget:{session:'Beta@host-c',pane:{meta:{}},paneId:'remote:Beta@host-c',socket:null,tmuxSessionId:''}};
    const remoteTabs=new Map([[tabA.key,{replyTarget:tabA.replyTarget}],[tabB.key,{replyTarget:tabB.replyTarget}]]);
    const remoteTabForParty=party=>party===partyA?tabA:tabB;
    let guardCalls=0,relays=0,localsSent=0,finished=0;
    const readerReply={version:1,guard:()=>selected=>{guardCalls++;return false;},compose:()=>''};
    const promptInput={value:'Draft',readOnly:false},promptDraftRevision=0;
    const promptCard={refresh:none},promptRecipients={close:none},clip={disabled:false};
    const document={getElementById:()=>clip};
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,showSendGuard=none,showToast=none;
    const closeSlashMenu=none,hideRefusalNotice=none,remoteVocabulary=()=>({}),remoteTextRefusal=()=>'';
    let promptBusy=false,promptSteerPending=false;
    const activeRemoteTab=()=>tabB,captureComposerTarget=()=>tabB.replyTarget;
    const relayRemoteBatch=async()=>{relays++;return [];};
    const finishLiveSend=()=>{finished++;};
    const sendPreparedPrompt=async()=>{localsSent++;return [{name:'Local',status:'accepted'}];};
    (async()=>{
      await sendLivePrompt({draft:'Draft',remoteDraft:'Draft',entries:[],documentQuote:null,
        remoteParties:[partyA,partyB],records:[{name:'Local'}]});
      assert.equal(guardCalls,0);
      assert.equal(relays,1);
      assert.equal(localsSent,1);
      assert.equal(finished,1);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


def test_live_send_to_multiple_remote_agents_checks_the_selected_reference_conversation():
    run_node(functions('withReference', 'sendLivePrompt') + r"""
    const none=()=>{};
    const partyA={name:'Alpha',isLocal:false},partyB={name:'Beta',isLocal:false};
    const tabA={key:'Alpha@host-b',name:'Alpha',machine:'host-b',
      replyTarget:{session:'Alpha@host-b',pane:{meta:{}},paneId:'remote:Alpha@host-b',socket:null,tmuxSessionId:''}};
    const tabB={key:'Beta@host-c',name:'Beta',machine:'host-c',
      replyTarget:{session:'Beta@host-c',pane:{meta:{}},paneId:'remote:Beta@host-c',socket:null,tmuxSessionId:''}};
    const remoteTabs=new Map([[tabA.key,{replyTarget:tabA.replyTarget}],[tabB.key,{replyTarget:tabB.replyTarget}]]);
    const remoteTabForParty=party=>party===partyA?tabA:tabB;
    let guardCalls=0,guardTarget=null,relays=0,finished=0;
    const readerReply={version:1,guard:()=>selected=>{guardCalls++;guardTarget=selected;return selected===tabB.replyTarget;},compose:()=>''};
    const promptInput={value:'Draft',readOnly:false},promptDraftRevision=0;
    const promptCard={refresh:none},promptRecipients={close:none},clip={disabled:false};
    const document={getElementById:()=>clip};
    const composerVocabulary=()=>({}),inspectPrompt=()=>null,showSendGuard=none,showToast=none;
    const closeSlashMenu=none,hideRefusalNotice=none,remoteVocabulary=()=>({}),remoteTextRefusal=()=>'';
    let promptBusy=false,promptSteerPending=false;
    const activeRemoteTab=()=>tabB,captureComposerTarget=()=>tabB.replyTarget;
    const relayRemoteBatch=async()=>{relays++;return [];};
    const finishLiveSend=()=>{finished++;};
    const sendPreparedPrompt=async()=>[];
    (async()=>{
      await sendLivePrompt({draft:'Draft',remoteDraft:'Draft',entries:[],documentQuote:null,
        remoteParties:[partyA,partyB],records:[]});
      assert.equal(guardCalls,1);
      assert.equal(guardTarget,tabB.replyTarget);
      assert.equal(relays,1);
      assert.equal(finished,1);
    })().catch(error=>{console.error(error);process.exitCode=1;});
    """)


