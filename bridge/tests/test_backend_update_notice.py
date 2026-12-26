import base64
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from test_conversation_pdf_edit import EDITOR, pdf_edit  # noqa: F401
from test_prompt_composer import cockpit, terminal  # noqa: F401


def test_backend_update_waits_once_reports_failure_and_reconnects():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required to exercise the cockpit script")
    html = Path(__file__).resolve().parents[1] / "cockpit.html"
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(process.argv[1], 'utf8');
const reload = html.slice(html.indexOf('function reloadCockpit(){'),html.indexOf('function noteBackendBoot'));
const start = html.indexOf('const backendUpdate=document.');
const script = html.slice(start, html.indexOf('async function openExternalUrl',start));
const text={}, button={addEventListener(){}};
const notice={dataset:{},querySelector(tag){return tag==='span'?text:button;}};
const store=new Map();
const restartCalls=[];
const reloadEvents=[];
const commit='b'.repeat(40);
const stale={state:'stale',boot:'1-7',running_commit:'a'.repeat(40),installed_commit:commit};
const current={state:'current',boot:'2-8',running_commit:commit,installed_commit:commit};
const rolledBack={...current,running_commit:stale.running_commit,installed_commit:stale.running_commit};
let phase='checkout', status=stale, reloads=0, hide;
const context={
  document:{getElementById:()=>notice,querySelector:()=>null,querySelectorAll:()=>[],addEventListener(){},dispatchEvent(event){reloadEvents.push(event.type);}},
  Event,location:{reload(){reloads++;}},
  saveBackendTabs(){reloadEvents.push('save tabs');},
  sessionStorage:{getItem:key=>store.get(key)??null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)},
  setTimeout(fn){hide=fn;return 1;},clearTimeout(){},
  backendRestarting:false,promptBusy:true,bulkActionBusy:null,permissionChangeBusy:false,
  pendingAgentExits:new Map(),
  appInvoke:()=>async (name,args)=>{
    if(name==='check_backend_version')return status;
    assert.equal(name,'restart_cockpit_backend');
    restartCalls.push(JSON.parse(JSON.stringify(args)));
    if(phase==='checkout')return {state:'busy',operations:['checkout','batch send']};
    if(phase==='failed')throw new Error('The updated backend did not become ready.');
    if(phase==='stale-boot')return {...current,boot:stale.boot};
    if(phase==='rollback')return rolledBack;
    if(phase==='up-to-date')return {...rolledBack,boot:stale.boot,restarted:false};
    return current;
  }
};
(async()=>{
  vm.createContext(context);
  vm.runInContext(reload+script,context);
  await context.checkBackendUpdate();
  assert.equal(restartCalls.length,0);
  context.promptBusy=false;
  context.pendingAgentExits.set('session',true);
  await context.checkBackendUpdate();
  assert.equal(restartCalls.length,0);
  context.pendingAgentExits.clear();
  await context.checkBackendUpdate();
  assert.equal(notice.dataset.state,'waiting');
  assert.match(text.textContent,/checkout/);
  phase='failed';
  await context.checkBackendUpdate();
  assert.deepEqual(restartCalls.at(-1).waited,['send','exit','checkout','batch send']);
  assert.equal(notice.dataset.state,'failed');
  assert.equal(text.title,'The updated backend did not become ready.');
  assert.equal(button.hidden,false);
  await context.checkBackendUpdate();
  assert.equal(restartCalls.length,2);
  assert.equal(reloads,0);
  phase='stale-boot';
  await context.requestBackendUpdate(stale,false);
  assert.equal(notice.dataset.state,'failed');
  assert.match(text.textContent,/Could not confirm/);
  assert.equal(reloads,0);
  phase='rollback';
  await context.requestBackendUpdate(stale,false);
  assert.equal(restartCalls.at(-1).automatic,false);
  assert.equal(reloads,1);
  assert.deepEqual(reloadEvents,['save tabs','oc:backend-reload']);
  status=rolledBack;
  await context.checkBackendUpdate();
  assert.equal(notice.dataset.state,'success');
  assert.equal(text.textContent,'Backend updated to aaaaaaaa');
  assert.equal(button.hidden,true);
  hide();
  assert.equal(notice.hidden,true);
  phase='up-to-date';
  await context.requestBackendUpdate(stale,false);
  assert.equal(notice.dataset.state,'success');
  assert.equal(text.textContent,'Backend is up to date');
  assert.equal(button.hidden,true);
  assert.equal(reloads,1);
  hide();
  assert.equal(notice.hidden,true);
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
    result = subprocess.run([node, "-e", script, str(html)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_reload_restores_only_matching_open_tabs_in_session_list_order():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required to exercise the cockpit script")
    html = Path(__file__).resolve().parents[1] / "cockpit.html"
    script = r"""
const assert = require('node:assert/strict');
const html = require('node:fs').readFileSync(process.argv[1], 'utf8');
const slice=(start,end)=>html.slice(html.indexOf(start),html.indexOf(end,html.indexOf(start)));
let deepLinkSession='', soloSession=null, selected='Child', paneScope='ws://example/ws';
const manualDetached=new Set(['Closed']),paneWindows=new Map([['Popped',{}]]);
const sessionGroups=new Map(),availableSessions=new Map(),requests=[],store=new Map();
const conversationView={openState:name=>name==='Child'};
const activeSession=()=>selected;
const queueTabOverflow=()=>{};
const tabsEl={children:[],appendChild(el){
  this.children=this.children.filter(child=>child!==el);
  this.children.push(el);
}};
const sessionStorage={getItem:key=>store.get(key)??null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
function group(session,sessionId,sessionCreated=17){
  const el={dataset:{session}};tabsEl.appendChild(el);
  sessionGroups.set(session,{sessionId,sessionCreated,el});
}
function requestAttach(session,priority,reference){
  requests.push([session,priority,reference]);group(session,undefined);return true;
}
eval(slice('const backendTabStateKey=', 'function reloadCockpit()')+
     slice('function readBackendUpdateState(', 'function showBackendUpdate(')+
     slice('function sortSessionGroups(', 'function currentSplitPreset(')+`
  group('Child','$1');
  group('Closed','$5');
  group('Reused','$2');
  group('Popped','$6');
  group('Parent','$8');
  saveBackendTabs();
  const preview=sessionStorage.getItem(backendTabStateKey);
  assert.deepEqual(JSON.parse(preview).tabs.map(tab=>[tab.session,tab.reader]),
    [['Child',true],['Reused',false],['Parent',false]]);
  sessionGroups.clear();tabsEl.children=[];
  availableSessions.set('Parent',{created:0,mail_instance_id:'fixture',mail_agent_id:42});
  availableSessions.set('Reused',{created:18});
  availableSessions.set('Child',{created:17});
  availableSessions.set('NeverOpened',{created:17});
  restoreBackendTabs(true);
  assert.deepEqual(requests,[['Child',false,{}],['Parent',false,{mail_instance_id:'fixture',mail_agent_id:42}]]);
  assert.equal(sessionGroups.get('Child').reloadRestore.reader,true);
  assert.equal(sessionGroups.get('Parent').reloadRestore.reader,false);
  sortSessionGroups(['Parent','Reused','Child']);
  assert.deepEqual(tabsEl.children.map(el=>el.dataset.session),['Parent','Child']);
  sortSessionGroups(['Child','Reused','Parent']);
  assert.deepEqual(tabsEl.children.map(el=>el.dataset.session),['Child','Parent']);
  assert.equal(sessionStorage.getItem(backendTabStateKey),null);
  restoreBackendTabs();
  assert.equal(requests.length,2);

  sessionStorage.setItem(backendTabStateKey,preview);
  deepLinkSession='Reused';
  restoreBackendTabs(true);
  assert.equal(requests.length,2);
  assert.equal(sessionStorage.getItem(backendTabStateKey),null);
  sessionStorage.setItem(backendTabStateKey,preview);
  deepLinkSession='';paneScope='ws://different/ws';
  restoreBackendTabs(true);
  assert.equal(requests.length,2);
  assert.equal(sessionStorage.getItem(backendTabStateKey),null);

  paneScope='ws://example/ws';
  const expired=JSON.parse(preview);
  expired.savedAt=Date.now()-60_000;
  sessionStorage.setItem(backendTabStateKey,JSON.stringify(expired));
  restoreBackendTabs(true);
  assert.equal(requests.length,2);
  assert.equal(sessionStorage.getItem(backendTabStateKey),null);
`);
"""
    result = subprocess.run([node, "-e", script, str(html)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("case", ["late", "expired", "reused", "selection", "manual_selection"])
def test_reload_checks_missing_tabs_on_later_session_lists(case):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required to exercise the cockpit script")
    html = Path(__file__).resolve().parents[1] / "cockpit.html"
    script = r"""
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(process.argv[1],'utf8');
const scenario=process.argv[2];
const bothSaved=scenario==='selection'||scenario==='manual_selection';
const slice=(start,end)=>html.slice(html.indexOf(start),html.indexOf(end,html.indexOf(start)));
let now=100_000;
const Date={now:()=>now};
const paneScope='ws://example/ws',soloSession=null,deepLinkSession='';
const parent={session:'Parent',created:17},child={session:'Child',created:18};
const tabs=[{...child,sessionId:'$8',reader:true}];
if(bothSaved)tabs.push({...parent,sessionId:'$7',reader:false});
const store=new Map([['oc-backend-tabs-v1',JSON.stringify({scope:paneScope,active:'Child',savedAt:now,tabs})]]);
let reads=0;
const sessionStorage={getItem:key=>{reads++;return store.get(key)??null;},removeItem:key=>store.delete(key)};
const availableSessions=new Map(),sessionGroups=new Map(),manualDetached=new Set();
const permissionRestarts=new Map(),selectedPaneBySession=new Map(),composerAttaching=new Map(),pendingAgentExits=new Map();
const requestedSessions=new Set(),attachedSessions=new Set(),closedByBackend=new Set();
const requests=[],notices={},stageEmpty={},readers=new Map();
let haveSessionList=false,activeId=null,pendingJump=null,pendingStageSession=null,selectedAgent=null;
const splitVisible=false,focusedSplitSession=null,paneWindowSelection=null;
const splitSessions=[],finishedSelectAgents=[],MAX_ATTACHED_SESSIONS=12;
const paletteOverlay={classList:{contains:()=>false}};
const activeSession=()=>activeId;
const noop=()=>{};
const noteStartupBackendReady=noop,queueTabOverflow=noop,refreshSessionGroup=noop;
const setGroupState=noop,closeSessionPanes=noop,createPane=noop,renderStage=noop;
const pruneSplitSessions=noop,restoreClosedSessions=noop,applyAutoClaims=noop;
const occupiedSessions=()=>new Set([...requestedSessions,...attachedSessions]);
const attachmentPlan=()=>({detach:[]});
const panesInSession=()=>[],stageEmptyHtml=()=>'';
const document={getElementById:()=>notices,dispatchEvent:noop};
const CustomEvent=class {};
const tabsEl={children:[],appendChild(el){
  this.children=this.children.filter(child=>child!==el);
  this.children.push(el);
}};
function ensureSessionGroup(session){
  if(!sessionGroups.has(session)){
    const el={dataset:{session}};
    sessionGroups.set(session,{el});
    tabsEl.appendChild(el);
  }
  return sessionGroups.get(session);
}
function requestAttach(session){
  assert.ok(availableSessions.has(session));
  assert.ok(!requests.includes(session),'duplicate attach for '+session);
  requests.push(session);
  requestedSessions.add(session);
  ensureSessionGroup(session);
  return true;
}
function focusSession(session){
  activeId=session;
  const group=sessionGroups.get(session);
  readers.set(session,group.reloadReaderOpen);
  delete group.reloadReaderOpen;
  return true;
}
eval(slice('const backendTabStateKey=', 'function reloadCockpit()')+
     slice('function normalizedSessionNames(', 'function activePaneIdFor(')+
     slice('function readBackendUpdateState(', 'function showBackendUpdate(')+
     slice('function sortSessionGroups(', 'function currentSplitPreset(')+
     slice('function resetSession(', '/* ── AUTO claim')+
     'function receive(msg){switch(msg.type){'+slice('case "sessions":{','case "reset":resetSession')+'}}'+`
  const list=(...sessions)=>receive({type:'sessions',sessions});
  list(parent);
  assert.equal(store.size,0);
  assert.deepEqual(requests,bothSaved?['Parent']:[]);
  if(bothSaved){
    resetSession({session:'Parent',sessionCreated:17,panes:[{paneId:'%7',sessionId:'$7'}]});
    assert.equal(activeId,'Parent');
    assert.equal(readers.get('Parent'),false);
    if(scenario==='manual_selection')selectedAgent='Parent';
  }
  if(scenario==='expired')now+=61_000;
  if(scenario==='reused')list(parent,{...child,created:19});
  list(parent,child);
  const restored=scenario==='late'||bothSaved;
  assert.deepEqual(requests,bothSaved?['Parent','Child']:restored?['Child']:[]);
  if(restored){
    resetSession({session:'Child',sessionCreated:18,panes:[{paneId:'%8',sessionId:'$8'}]});
    if(scenario==='manual_selection'){
      assert.equal(activeId,'Parent');
      focusSession('Child');
    }
    assert.equal(activeId,'Child');
    assert.equal(readers.get('Child'),true);
    assert.deepEqual(tabsEl.children.map(el=>el.dataset.session),bothSaved?['Parent','Child']:['Child']);
  }
  list(child,parent);
  if(bothSaved)assert.deepEqual(tabsEl.children.map(el=>el.dataset.session),['Child','Parent']);
  assert.deepEqual(requests,bothSaved?['Parent','Child']:restored?['Child']:[]);
  assert.equal(reads,1);
`);
"""
    result = subprocess.run([node, "-e", script, str(html), case], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def wait_for_reload(js):
    """A check can meet the page being replaced; the browser then answers with an error, not a value."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            if js("window.samePage===undefined&&document.readyState==='complete'"):
                return
        except RuntimeError as error:
            assert 'navigated' in str(error), error
        time.sleep(.03)
    raise AssertionError('the page did not reload')


@pytest.mark.parametrize('kept, words', [
    ("promptFiles.add([new File(['a,b'],'result.csv',{type:'text/csv'})])", 'attachment'),
    ("""readerReply.add({agent:'ReviewFixture',role:'user',eventId:'old',
        text:'Earlier message',isCurrent:()=>true})""", 'quote'),
])
def test_an_attachment_or_quote_holds_the_reload_until_it_is_gone(cockpit, kept, words):
    js, wait, client = terminal(cockpit)
    wait('readerReply!==null')
    js("window.samePage=true;promptInput.value='Please check';saveDraft();noteBackendBoot('boot-1')")
    js(kept)
    js("noteBackendBoot('boot-2');noteBackendBoot('boot-2')")
    time.sleep(.3)
    assert js('window.samePage===true')
    assert js("[backendUpdate.hidden,backendUpdate.dataset.state,backendUpdateText.textContent]") == [
        False, 'waiting', f'Cockpit updated · reloads after you send or remove the {words}']
    if shots := os.environ.get('ORRERY_SHOTS'):
        shot = client.call('Page.captureScreenshot', format='png')
        Path(shots, f'reload-held-{words}.png').write_bytes(base64.b64decode(shot['data']))
    js("promptFiles.clear();readerReply.clear();noteBackendBoot('boot-2')")
    wait_for_reload(js)


def test_a_pdf_note_being_written_holds_the_reload_until_it_is_gone(pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    comment = f"{EDITOR}.querySelector('textarea')"
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{comment}.value='Half written'")
    js("window.samePage=true;noteBackendBoot('boot-1');noteBackendBoot('boot-2');noteBackendBoot('boot-2')")
    time.sleep(.3)
    assert js('window.samePage===true')
    assert js(f"{comment}.value") == 'Half written'
    assert js("[backendUpdate.hidden,backendUpdate.dataset.state,backendUpdateText.textContent]") == [
        False, 'waiting', 'Cockpit updated · reloads after you send or remove the PDF note']
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click();noteBackendBoot('boot-2')")
    wait_for_reload(js)


def test_a_pdf_note_put_away_with_its_pdf_holds_the_reload_too(pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('textarea').value='Half written'")
    js("document.querySelector('.conversation-preview-close').click();"
       "window.samePage=true;noteBackendBoot('boot-1');noteBackendBoot('boot-2');noteBackendBoot('boot-2')")
    time.sleep(.3)
    assert js("[window.samePage,backendUpdate.dataset.state,backendUpdateText.textContent]") == [
        True, 'waiting', 'Cockpit updated · reloads after you send or remove the PDF note in paper.pdf']
    # A long name is cut short; it does not make the page wider than the window.
    js("showBackendUpdate('waiting','paper-'.repeat(200))")
    assert js('document.documentElement.scrollWidth<=innerWidth')
    # Opening that PDF again brings the note back; cancelling it lets the page reload.
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-pdf-region-editor')?.hidden===false")
    assert js(f"{EDITOR}.querySelector('textarea').value") == 'Half written'
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click();noteBackendBoot('boot-2')")
    wait_for_reload(js)


def test_a_text_draft_alone_reloads_at_once(cockpit):
    js, *_ = terminal(cockpit)
    js("window.samePage=true;promptInput.value='Text only';saveDraft();noteBackendBoot('boot-1');noteBackendBoot('boot-2')")
    wait_for_reload(js)
