"""First-flight persistence, success-only hooks, and shared help-map state.

Node cases need no browser. The DOM case connects to an existing CDP browser
when ORRERY_TEST_CDP_URL is set; it never launches Chrome or a real agent.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')


def node(script):
    if not NODE:
        pytest.skip('node not installed')
    result = subprocess.run([NODE, '-'], input=script, text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def state(script):
    return node(f"const tour=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});"
                "let value=null;const storage={getItem:()=>value,setItem:(key,v)=>{value=v;}};" + script)


def test_first_visit_close_and_reopen_preserve_progress():
    assert state("""
      let s=tour.createState(storage);const first=s.open;s.mark('start');s.close();
      s=tour.createState(storage);const closed=!s.open;s.show();
      console.log(JSON.stringify({first,closed,done:[...s.done],current:s.current.id}));
    """) == {'first': True, 'closed': True, 'done': ['start'], 'current': 'choose'}


def test_out_of_order_actions_idempotence_and_restart():
    assert state("""
      const s=tour.createState(storage);s.mark('mail');s.mark('mail');s.mark('invalid');
      const before=[...s.done];tour.STEPS.forEach(step=>s.mark(step.id));
      const complete=s.current===null&&s.done.size===12;s.reset();
      console.log(JSON.stringify({before,complete,empty:s.done.size===0,open:s.open}));
    """) == {'before': ['mail'], 'complete': True, 'empty': True, 'open': True}


def test_storage_denial_and_corrupt_or_unknown_values():
    assert state("""
      value='{bad';const corrupt=tour.createState(storage).open;
      value=JSON.stringify({seen:true,open:false,done:['talk','injected','talk']});
      const s=tour.createState(storage);s.mark('mail');const closed=[...s.done];
      const blocked=tour.createState({getItem(){throw Error('blocked');},setItem(){throw Error('quota');}});
      blocked.mark('choose');console.log(JSON.stringify({corrupt,closed,blocked:[...blocked.done]}));
    """) == {'corrupt': True, 'closed': ['talk'], 'blocked': ['choose']}


def test_choosing_a_step_makes_it_current_without_completing_it():
    assert state("""
      let s=tour.createState(storage);const log=[];const now=()=>s.current&&s.current.id;
      log.push(s.goTo('select-recipients'),now(),[...s.done]);
      log.push(s.mark('select-recipients'),now());
      log.push(s.goTo('choose'),now());
      s=tour.createState(storage);log.push(now());
      log.push(s.goTo('select-recipients'),s.goTo('choose'),s.goTo('nowhere'));
      log.push(s.goTo('start'),now());
      s.reset();log.push(now(),JSON.parse(value).focus);
      console.log(JSON.stringify(log));
    """) == [True, 'select-recipients', [], # ahead: current, still not done
             True, 'send-selected',         # done: on to the next open step after it
             True, 'choose',                # back to a skipped step
             'choose',                      # remembered
             False, False, False,           # a done step, the current one, an unknown one
             True, 'start',                 # the first open step clears the choice
             'start', None]                 # restart forgets it


def test_marking_another_step_keeps_the_chosen_one_and_the_last_step_ends_the_tour():
    assert state("""
      const s=tour.createState(storage);s.goTo('send-selected');s.mark('start');
      const kept=s.current.id;s.mark('send-selected');const after=s.current.id;
      tour.STEPS.forEach(step=>s.mark(step.id));
      console.log(JSON.stringify({kept,after,end:s.current}));
    """) == {'kept': 'send-selected', 'after': 'mail', 'end': None}


def test_skipped_steps_are_saved_apart_from_done_and_can_be_restored():
    assert state("""
      let s=tour.createState(storage);
      s.mark('start');const skipped=s.skip(['mail','node-size','injected']);
      const current=s.current.id,active=s.activeCount,saved=JSON.parse(value).skipped;
      s=tour.createState(storage);
      const reloaded=[...s.skipped],stillCurrent=s.current.id;
      const doneMark=s.mark('mail');
      s.restore(['node-size']);
      const afterRestore=[...s.skipped],restoredCurrent=s.current.id;
      const doneSkip=s.skip(['start']);
      console.log(JSON.stringify({skipped,current,active,saved,reloaded,stillCurrent,
        doneMark,afterRestore,restoredCurrent,doneSkip,done:[...s.done]}));
    """) == {'skipped': True, 'current': 'choose', 'active': 10,
             'saved': ['mail', 'node-size'], 'reloaded': ['mail', 'node-size'],
             'stillCurrent': 'choose', 'doneMark': False, 'afterRestore': ['mail'],
             'restoredCurrent': 'choose', 'doneSkip': False, 'done': ['start']}


def test_a_skipped_step_is_not_current_and_a_done_one_cannot_be_skipped():
    assert state("""
      const s=tour.createState(storage);s.skip(['start']);
      const first=s.current.id;const go=s.goTo('start');const mark=s.mark('start');
      s.skip(['choose']);const then=s.current.id;const restore=s.restore();
      console.log(JSON.stringify({first,go,mark,then,restore,current:s.current.id,
        skipped:s.skipped.size,count:s.activeCount}));
    """) == {'first': 'choose', 'go': False, 'mark': False, 'then': 'talk',
             'restore': True, 'current': 'start', 'skipped': 0, 'count': 12}


def test_multi_send_completes_only_when_every_intended_recipient_accepted():
    assert node(f"""const t=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});
      console.log(JSON.stringify([
        t.multiSendDone(2,['A','B']),t.multiSendDone(2,['A']),t.multiSendDone(3,['A','B']),
        t.multiSendDone(1,['A']),t.multiSendDone(2,[]),t.multiSendDone(2,['A','B','C']),
        t.multiSendDone('2',['A','B'])]));""") == [True, False, False, False, False, False, False]


def test_delegate_prompt_follows_the_parent_cli_and_is_the_only_replaceable_draft():
    assert node(f"""const t=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});
      const claude=t.DELEGATE_PROMPT,codex=t.getDelegatePrompt('codex');
      console.log(JSON.stringify({{claude,codex,
        codexSkill:codex.startsWith('$delegate ')&&!codex.includes('/delegate'),
        replaceable:[claude,codex,'custom draft',claude+' edited'].map(t.isDelegatePrompt),
        defaultSame:t.getDelegatePrompt('claude')===claude&&t.getDelegatePrompt(null)===claude}}));""") == {
        'claude': '/delegate Start exactly one child agent to review the latest change in this workspace, then send me a short review over ORRERY Mail. Use one child only and wait for its report.',
        'codex': '$delegate Start exactly one child agent to review the latest change in this workspace, then send me a short review over ORRERY Mail. Use one child only and wait for its report.',
        'codexSkill': True, 'replaceable': [True, True, False, False], 'defaultSame': True}


def test_a_mail_comet_is_a_message_between_the_exercise_parent_and_child():
    assert node(f"""const t=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});
      const check=(messages,after=0)=>t.createCometTracker('P','C',after).add(messages);
      console.log(JSON.stringify([
        check([{{id:1,sender:'P',recipient:'C'}}]),
        check([{{id:2,sender:'C',recipient:'P'}}]),
        check([{{id:3,sender:'C',recipients:[{{name:'P'}}]}}]),
        check([{{id:4,sender:'C',recipient:'Other'}}]),
        check([{{id:5,sender:'P',recipient:'C'}}],5),
        check([{{id:6,sender:'P',recipient:'C',body:'ready'}}])]));""") == [True, True, True, False, False, True]


def test_a_saved_choice_that_is_done_or_unknown_is_dropped():
    assert state("""
      value=JSON.stringify({seen:true,open:true,done:['mail'],focus:'mail'});
      const a=tour.createState(storage).current.id;
      value=JSON.stringify({seen:true,open:true,done:[],focus:'injected'});
      const b=tour.createState(storage).current.id;
      console.log(JSON.stringify({a,b}));
    """) == {'a': 'start', 'b': 'start'}


def test_here_tag_goes_below_above_or_beside_and_never_over_the_panel():
    """The HERE tag beside the tour's ring: below first, then above, right,
    left; inside the view and clear of the panel, or not shown at all."""
    assert node(f"""const t=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});
      const size={{w:60,h:20}},view={{w:1000,h:600}};
      const r=(l,tp,rr,b)=>({{l,t:tp,r:rr,b}});
      console.log(JSON.stringify([
        t.placeHereTag(r(100,100,200,140),size,view),
        t.placeHereTag(r(100,560,200,590),size,view),
        t.placeHereTag(r(100,100,200,140),size,view,[r(80,140,300,600)]),
        t.placeHereTag(r(100,100,200,140),size,view,[r(80,140,300,600),r(80,0,300,100)]),
        t.placeHereTag(r(0,0,1000,600),size,view),
        t.placeHereTag(r(900,10,990,30),size,view).x+size.w<=view.w-6]));""") == [
        {'x': 120, 'y': 148, 'side': 'below'},
        {'x': 120, 'y': 532, 'side': 'above'},
        {'x': 120, 'y': 72, 'side': 'above'},
        {'x': 208, 'y': 110, 'side': 'right'},
        None,
        True]


def test_here_tag_skips_a_side_that_would_cover_something():
    """A spot that would cover a control, the brand, the clock or a terminal
    is skipped like one off the view; with every side covered only the ring
    shows."""
    assert node(f"""const t=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});
      const size={{w:60,h:20}},view={{w:1000,h:600}};
      const r=(l,tp,rr,b)=>({{l,t:tp,r:rr,b}});
      const below=box=>box.t>=140;
      console.log(JSON.stringify([
        t.placeHereTag(r(100,100,200,140),size,view,[],8,6,below),
        t.placeHereTag(r(100,100,200,140),size,view,[],8,6,()=>true)]));""") == [
        {'x': 120, 'y': 72, 'side': 'above'},
        None]


def test_here_tag_repositions_without_rewriting_an_unchanged_label():
    source = (BRIDGE / 'cockpit_tour.js').read_text(encoding='utf-8')
    placement = source[source.index('  function showLayer(el){'):source.index('  // The control can move')]
    result = node(f"const {{placeHereTag}}=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});" + r"""
const KEEP_CLEAR='button';
const root={innerWidth:240,innerHeight:160},state={};
const writes=[];
function watch(values){
  return new Proxy(values,{set(target,key,value){writes.push(key);target[key]=value;return true;}});
}
let text='',hidden=true,left=80,belowBlocked=false,targetCovered=false;
const here={
  style:watch({visibility:''}),dataset:watch({}),open:false,
  get textContent(){return text;},set textContent(value){writes.push('text');text=value;},
  get hidden(){return hidden;},set hidden(value){writes.push('hidden');hidden=value;},
  get offsetWidth(){return text.startsWith('▲')?60:64;},offsetHeight:20,
  matches(){return this.open;},showPopover(){writes.push('show');this.open=true;},
  hidePopover(){writes.push('hide');this.open=false;}
};
const ring={style:{},dataset:{}},el={hidden:true},destroyed=false;
const highlight={isConnected:true,contains(){return false;},closest(){return null;},
  getBoundingClientRect(){return {left,right:left+30,top:60,bottom:80,width:30,height:20};}};
const cover={closest(selector){return selector===KEEP_CLEAR?this:null;}};
const doc={elementFromPoint(x,y){
  if(x===left+15&&y===70)return targetCovered?cover:highlight;
  return belowBlocked&&y>=88?cover:null;
}};
""" + placement + r"""
function step(){
  writes.length=0;
  placeRing();
  return {writes:[...writes],text,side:here.dataset.side,x:here.style.left,hidden};
}
const initial=step(),unchanged=step();
left+=20;
const moved=step();
belowBlocked=true;
const alternate=step(),unchangedAlternate=step();
targetCovered=true;
const covered=step();
targetCovered=false;
const restored=step();
console.log(JSON.stringify({initial,unchanged,moved,alternate,unchangedAlternate,covered,restored}));
""")
    initial = result['initial']
    assert not initial['hidden'] and (initial['side'], initial['text']) == ('below', '▲ HERE')
    assert result['unchanged'] == {**initial, 'writes': []}
    moved = result['moved']
    assert moved['writes'] == ['left'] and moved['x'] != initial['x']
    alternate = result['alternate']
    assert not alternate['hidden'] and (alternate['side'], alternate['text']) == ('above', '▼ HERE')
    assert result['unchangedAlternate'] == {**alternate, 'writes': []}
    assert result['covered']['hidden'] and 'hide' in result['covered']['writes']
    assert not result['restored']['hidden'] and 'show' in result['restored']['writes']


def test_help_map_toggle_does_not_reset_or_dismiss_checklist():
    assert state("""
      const s=tour.createState(storage);s.mark('start');s.toggleMap();const shown=s.map;
      s.hideMap();const restored=s.open&&!s.map&&s.done.has('start');
      s.close();s.toggleMap();s.toggleMap();console.log(JSON.stringify({shown,restored,closed:!s.open}));
    """) == {'shown': True, 'restored': True, 'closed': True}


def test_any_tour_keeps_its_own_steps_key_and_fold():
    assert state("""
      const steps=[{id:'a',title:'A',copy:'a'},{id:'b',title:'B',copy:'b'}];
      const s=tour.createState(storage,{steps,key:'oc-other',autoOpen:false});
      const closed=!s.open;s.show();s.mark('a');s.mark('start');s.fold();
      const again=tour.createState(storage,{steps,key:'oc-other',autoOpen:false});
      console.log(JSON.stringify({closed,open:again.open,folded:again.folded,done:[...again.done],current:again.current.id,
        saved:Object.keys(JSON.parse(value))}));
    """) == {'closed': True, 'open': True, 'folded': True, 'done': ['a'], 'current': 'b',
             'saved': ['seen', 'open', 'folded', 'done', 'focus']}


def prompt(connected=True, pane=True, text='Hello', guarded=False, restarting=False, *, from_enter, status='accepted'):
    source = (BRIDGE / 'cockpit.html').read_text()
    send_defaults = '\n'.join(re.search(rf'^(?:const|let) {name}=.*;$', source, re.M).group()
                              for name in ('NATIVE_QUEUE_PROGRAMS', 'composerSendMode', 'PROMPT_DRAFT_KEY'))
    # sendPrompt fixes its target pane when it starts; take those helpers as they are.
    fn = re.search(r'function captureComposerTarget\([^)]*\)\{.*?(?=\n(?:async )?function sendInterrupt)', source, re.S).group()
    pending_action = re.search(r'function pendingAgentAction\(session\)\{.*?\n\}', source, re.S).group()
    operation_guard = re.search(
        r'let backendGuardSupported;\nasync function beginBackendOperation\(kind\)\{.*?\n\}',
        source, re.S,
    ).group()
    # Load the same browser script that supplies recipientPrefix to sendPrompt.
    return node("globalThis.window={};"
                f"require({json.dumps(str(BRIDGE / 'prompt_recipients.js'))});"
                "const {OrreryPromptRecipients}=window;"
                # This prompt runs before the Reader's optional approval UI is mounted.
                "const readerApproval=null;"
                # Recipient keys, used for the note on a retried send.
                "globalThis.localTabKeyOf=party=>party?.name;globalThis.remoteTabKeyOf=party=>party?.name;"
                "const events=[];const activeId='pane',soloSession=null;let packet;"
                "const WebSocket={OPEN:1};"
                f"const socket={{readyState:{1 if connected else 3}}};"
                "const attachedSessions=new Set(['Test']),hostSnapshotPending=()=>false,currentAgentNamed=()=>null;"
                "const sessionStorage={setItem(){},removeItem(){}};"
                f"const promptInput={{value:{json.dumps(text)},"
                "closest(){return null;},getBoundingClientRect(){return {top:0,right:120,width:120};}};"
                f"const panes=new Map({json.dumps([['pane', {'session': 'Test', 'meta': {}}]] if pane else [])});"
                "function activeSession(){return panes.get(activeId)?.session??null;}"
                "const sessionGroups=new Map(),promptRecipientPins=new Map();"
                f"const permissionRestarts=new Map({json.dumps([['Test', {}]] if restarting else [])});"
                "const pendingAgentExits=new Map(),OrreryDemo={mask:text=>text};"
                "const promptFiles={entries:[],clear(){}};"
                "const promptRecipients={names:[],visibility:'visible',hasRemote:()=>false,close(){},set(){}};"
                "const modelSwitch={holds:()=>false};"
                "const promptCard={refresh(){}};const targetProgram=()=> 'claude';"
                "function activeRemoteTab(){return null;}"
                # The composer's notice elements: sendPrompt reads them on every send.
                "const noticeEl=()=>({hidden:true,title:'',textContent:'',setAttribute(){},removeAttribute(){}});"
                "const promptUnconfirmed=noticeEl(),promptUnconfirmedMsg=noticeEl();"
                "const promptUnconfirmedAgain=noticeEl(),promptUnconfirmedDismiss=noticeEl();"
                "const promptRefusal=noticeEl(),promptRefusalText=noticeEl();"
                "const promptSteerFallback=noticeEl(),promptSteerFallbackMsg=noticeEl();"
                "const promptSteerFallbackSend=noticeEl(),promptSteerFallbackDismiss=noticeEl();"
                "function composerVocabulary(){return {program:'claude'};}"
                # Only the tour step counts here; the receipt events are for the Reader.
                "const document={getElementById:()=>({getClientRects:()=>[]}),addEventListener(){},"
                "dispatchEvent:e=>{if(e.type==='oc:tour-action')events.push(e.detail.id);}};"
                "class CustomEvent{constructor(type,v){this.type=type;this.detail=v.detail;}}"
                "function send(p){if(socket.readyState!==WebSocket.OPEN)return false;packet=p;return true;}"
                f"function inspectPrompt(){{return {'{}' if guarded else 'null'};}}"
                "function showToast(){}function showSendGuard(){}function hideSendGuard(){}"
                "function pushPromptHistory(){}function saveDraft(){}function closeSlashMenu(){}const toastEl={classList:{add(){}}};"
                # An older backend reports health without an operation lease.
                "const backendRestarting=false;"
                "async function fetch(path){"
                "if(path!=='/telemetry/health')throw Error(path);"
                "return {json:async()=>({backend:'ok'})};}"
                + send_defaults + '\n' + operation_guard + pending_action + fn
                + f""";(async()=>{{
                  const sending=sendPrompt({{fromEnter:{json.dumps(from_enter)}}});
                  await new Promise(setImmediate);
                  const beforeAck={{events:[...events],value:promptInput.value}};
                  if(packet)receiveComposerAck({{id:packet.inputAck,paneId:packet.paneId,status:{json.dumps(status)}}});
                  await sending;
                  await new Promise(setImmediate);
                  console.log(JSON.stringify({{events,beforeAck,value:promptInput.value}}));
                }})();""")


@pytest.mark.parametrize('from_enter', [False, True], ids=['send-button', 'enter'])
def test_talk_completes_only_for_a_sent_nonempty_unguarded_prompt(from_enter):
    assert prompt(from_enter=from_enter) == {
        'events': ['talk'], 'beforeAck': {'events': [], 'value': '' if from_enter else 'Hello'}, 'value': '',
    }
    for options in ({'restarting': True}, {'connected': False}, {'pane': False},
                    {'text': '   '}, {'guarded': True}, {'status': 'refused'}):
        result = prompt(from_enter=from_enter, **options)
        assert result['events'] == [], options
        assert result['value'] == options.get('text', 'Hello'), options


def test_pending_spawn_wait_resolves_for_ready_and_rejects_for_failure():
    source = (BRIDGE / 'cockpit.html').read_text()
    # The poller calls the same failure formatter as the initial launch request.
    watch = re.search(
        r'function spawnFailureReason\([^)]*\)\{.*?(?=\nfunction spawnTarget\b)', source, re.S
    ).group()
    for verdict in ('ready', 'failed'):
        actual = node("function setTimeout(fn){fn();}"
                      f"async function fetch(){{return {{json:async()=>({{ok:true,state:'{verdict}'}})}};}}"
                      + watch + ";watchSpawnLaunch('Test').then(()=>console.log(JSON.stringify('ready')),"
                      "e=>console.log(JSON.stringify(e.message)));")
        assert actual == ('ready' if verdict == 'ready' else 'The launcher failed')


@pytest.mark.parametrize(('retention_flag', 'warning'), [
    ('registration_retained', 'Its registration remains; check the agent list before retrying.'),
    ('cleanup_incomplete', 'Cleanup did not finish; check the agent list before retrying.'),
])
def test_spawn_failure_prefers_the_display_record_and_shows_retention(retention_flag, warning):
    source = (BRIDGE / 'cockpit.html').read_text()
    formatter = re.search(r'function spawnFailureReason\([^)]*\)\{.*?(?=\nasync function watchSpawnLaunch)',
                          source, re.S).group()
    result = {'error': '/fixture/private/error', 'failure': {
        'stage': 'workspace', 'code': 'workspace', 'text': 'The working folder check failed.',
        retention_flag: True,
    }}
    assert node(formatter + f"console.log(JSON.stringify(spawnFailureReason({json.dumps(result)})));") == (
        f'Working folder: The working folder check failed. {warning}')


@pytest.fixture
def tour_browser(request):
    """Connect to an existing CDP browser; serve only this isolated checkout."""
    import contextlib
    import sys
    import threading
    import time
    import urllib.request
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    endpoint = os.environ.get('ORRERY_TEST_CDP_URL')
    if not endpoint:
        pytest.skip('set ORRERY_TEST_CDP_URL to an existing CDP browser '
                    '(or run scripts/test-browser.sh start and export its output)')
    sys.path.insert(0, str(BRIDGE.parent))
    from tools.theme_axis_browser_test import _WebSocket

    startup_fixture = getattr(request, 'param', None)
    local_storage, prefs_body, *responses = request.getfixturevalue(startup_fixture) if startup_fixture else ({}, None)
    fixture_responses = dict(responses[0]) if responses else {}
    if prefs_body is not None:
        fixture_responses['/telemetry/prefs'] = ('application/json', prefs_body)

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(BRIDGE), **kwargs)

        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path in fixture_responses:
                content_type, body = fixture_responses[self.path]
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith(('/telemetry/', '/ws', '/api/')):
                self.send_error(404)
                return
            if self.path.startswith('/tour-late-fixture.html'):
                # tour.html plus a page script that mounts its tour on DOMContentLoaded,
                # as a later tour's own script may; built here, never written to the checkout.
                late = ("<script>document.addEventListener('DOMContentLoaded',()=>OrreryTour.mountChecklist("
                        "{id:'late',title:'Current title',storageKey:'oc-test-late',"
                        "steps:[{id:'new',title:'Current step',copy:'From the page script.'}]}));</script></body>")
                body = (BRIDGE / 'tour.html').read_text().replace('</body>', late).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    class AssetServer(ThreadingHTTPServer):
        # Chrome loads many scripts, styles and fonts concurrently on this origin.
        request_queue_size = 32

    server = AssetServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    new_tab = urllib.request.Request(endpoint + '/json/new?about:blank', method='PUT')
    tab = json.load(urllib.request.urlopen(new_tab, timeout=5))
    client = _WebSocket(tab['webSocketDebuggerUrl'])
    try:
        client.call('Page.enable')
        client.call('Runtime.enable')
        client.call('Emulation.setDeviceMetricsOverride', width=1600, height=1000, deviceScaleFactor=1, mobile=False)
        # The cockpit pauses its animations while the window is unfocused;
        # a background CDP tab has no focus unless it is emulated.
        client.call('Emulation.setFocusEmulationEnabled', enabled=True)
        if local_storage:
            client.call('Network.enable')
            client.call('Network.setCacheDisabled', cacheDisabled=True)
            client.call('Page.addScriptToEvaluateOnNewDocument',
                        source="if(window===window.top){localStorage.clear();"
                               f"Object.entries({json.dumps(local_storage)}).forEach("
                               "([key,value])=>localStorage.setItem(key,value));}")
        client.call('Page.navigate', url=f'http://127.0.0.1:{server.server_port}/cockpit.html')

        def evaluate(expression):
            result = client.call('Runtime.evaluate', expression=expression, awaitPromise=True, returnByValue=True)
            assert 'exceptionDetails' not in result, result
            return result.get('result', {}).get('value')

        for _ in range(100):
            # The tour can mount before the cockpit's final inline script runs.
            if evaluate("document.readyState !== 'loading' && Boolean(window.OrreryTour && OrreryTour.state)"):
                break
            time.sleep(.1)
        else:
            pytest.fail('tour did not mount')
        # Tests that open another page or window need the served address and the browser.
        evaluate.base = f'http://127.0.0.1:{server.server_port}'
        evaluate.endpoint = endpoint
        yield client, evaluate
    finally:
        with contextlib.suppress(OSError):
            urllib.request.urlopen(endpoint + '/json/close/' + tab['id'], timeout=5)
        server.shutdown()
        server.server_close()


def test_dom_map_escape_and_settings_reopen_keep_progress(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const flight=OrreryTour.firstFlight;
      flight.reset();
      const start=()=>flight.el.querySelector('li[data-step="start"]');
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'start'}}));
      const checked=start().classList.contains('done');
      document.querySelector('.flight-guide .flight-close').click();
      const closed=document.querySelector('.flight-guide').hidden;
      document.getElementById('firstFlightBtn').click();
      document.getElementById('helpMapBtn').click();
      const shown=!document.querySelector('.flight-map').hidden&&document.querySelector('.flight-guide').hidden;
      document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
      return {checked,closed,shown,restored:!document.querySelector('.flight-guide').hidden,
        retained:start().classList.contains('done'),
        mapClosed:document.querySelector('.flight-map').hidden};
    })()""")
    assert all(result.values()), result


MAP_LAYOUT = """new Promise(resolve=>{
  if(document.querySelector('.flight-map').hidden)document.getElementById('helpMapBtn').click();
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    const map=document.querySelector('.flight-map');
    const notes=[...document.querySelectorAll('.flight-map-note')];
    const boxes=[...notes,document.querySelector('.flight-map-title')].map(el=>el.getBoundingClientRect());
    const overlap=boxes.some((a,i)=>boxes.slice(i+1).some(b=>a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top));
    const leaders=[...document.querySelectorAll('.flight-map-leader')].map(path=>{
      const step=OrreryTour.MAP_NOTES.find(s=>s.id===path.dataset.step);
      const r=document.querySelector(step.target).getBoundingClientRect();
      const n=document.querySelector('.flight-map-note[data-step="'+step.id+'"]').getBoundingClientRect();
      const pts=path.getAttribute('d').match(/-?[0-9.]+/g).map(Number);
      // The path starts on its control and its last point sits beside its own note.
      const [x0,y0]=pts;const end=path.getPointAtLength(path.getTotalLength());
      return {id:step.id,
        fromTarget:x0>=r.left-6&&x0<=r.right+6&&y0>=r.top-6&&y0<=r.bottom+6,
        toNote:end.y>=n.top&&end.y<=n.bottom&&Math.min(Math.abs(end.x-n.left),Math.abs(end.x-n.right))<=14};
    });
    // Leaders are runs of horizontal and vertical segments; no two leaders may
    // cross or run along each other.
    const segments=[...document.querySelectorAll('.flight-map-leader')].map(path=>{
      const parts=path.getAttribute('d').match(/[MHV][^MHV]*/g);let x=0,y=0;const out=[];
      parts.forEach(part=>{const n=part.slice(1).split(',').map(Number);
        if(part[0]==='M'){x=n[0];y=n[1];}
        else if(part[0]==='H'){out.push([x,y,n[0],y]);x=n[0];}
        else{out.push([x,y,x,n[0]]);y=n[0];}});
      return out;
    });
    const within=(a,lo,hi)=>a>Math.min(lo,hi)+.5&&a<Math.max(lo,hi)-.5;
    const meets=(a,b)=>{
      const ah=a[1]===a[3],bh=b[1]===b[3];
      if(ah&&!bh)return within(b[0],a[0],a[2])&&within(a[1],b[1],b[3]);
      if(!ah&&bh)return within(a[0],b[0],b[2])&&within(b[1],a[1],a[3]);
      if(ah&&bh)return Math.abs(a[1]-b[1])<1.5&&Math.min(Math.max(a[0],a[2]),Math.max(b[0],b[2]))-Math.max(Math.min(a[0],a[2]),Math.min(b[0],b[2]))>.5;
      return Math.abs(a[0]-b[0])<1.5&&Math.min(Math.max(a[1],a[3]),Math.max(b[1],b[3]))-Math.max(Math.min(a[1],a[3]),Math.min(b[1],b[3]))>.5;
    };
    const crossings=[];
    segments.forEach((one,i)=>segments.slice(i+1).forEach((other,j)=>{
      if(one.some(a=>other.some(b=>meets(a,b))))crossings.push([leaders[i].id,leaders[i+1+j].id]);
    }));
    resolve({count:notes.length,compact:map.classList.contains('compact'),overlap,leaders,crossings,
      scale:map.dataset.scale||'0',
      smallest:Math.min(...notes.map(n=>parseFloat(getComputedStyle(n.querySelector('p')).fontSize))),
      frames:document.querySelectorAll('.flight-map-frame').length,
      within:boxes.every(r=>r.left>=0&&r.right<=innerWidth),
      vertically:map.classList.contains('compact')||boxes.every(r=>r.top>=0&&r.bottom<=innerHeight),
      copy:notes.every(n=>n.querySelector('p').textContent===OrreryTour.MAP_NOTES.find(s=>s.id===n.dataset.step).copy)});
  }));
})"""


# The map chooses its scale from the measured control and note positions.
# Check the readability floor and the geometry at each window size.
@pytest.mark.parametrize('width,height,min_text', [
    (1920, 1080, 12), (1600, 1000, 12), (1440, 900, 12),
    (1400, 860, 10.5), (1280, 800, 10.5), (1200, 680, 9)])
def test_dom_map_annotates_every_control_with_a_leader(tour_browser, width, height, min_text):
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
    result = evaluate(MAP_LAYOUT)
    assert result['compact'] is False, result
    assert result['smallest'] >= min_text, result
    assert (result['count'], result['frames'], result['overlap'], result['within'], result['vertically'], result['copy']) == (8, 8, False, True, True, True)
    assert sorted(l['id'] for l in result['leaders']) == sorted(['start', 'select', 'choose', 'talk', 'mail', 'crew', 'usage', 'settings'])
    assert all(l['fromTarget'] and l['toNote'] for l in result['leaders']), result['leaders']
    assert result['crossings'] == [], result['crossings']


def test_dom_map_opens_the_goo_menu_and_lists_every_item(tour_browser):
    """The map opens the menu, numbers its droplets and names them in the
    key from the same ACTIONS entries; closing restores the prior menu state."""
    _, evaluate = tour_browser
    evaluate("""(()=>{
      const map=document.querySelector('.flight-map');
      if(!map.hidden)document.querySelector('.flight-map-close').click();
      OrreryGoo.close();
      document.getElementById('helpMapBtn').click();
    })()""")
    result = evaluate("""new Promise(resolve=>setTimeout(()=>{
      const items=OrreryGoo.state().items;
      const rows=[...document.querySelectorAll('.flight-goo-key-row')];
      const badges=[...document.querySelectorAll('.flight-goo-badge')];
      const buttons=[...document.querySelectorAll('#gooUI .goo-bubble')];
      const numbered=badges.map(badge=>{
        const br=badge.getBoundingClientRect();
        const best=buttons.map((btn,i)=>{
          const r=btn.getBoundingClientRect();
          const overlap=Math.max(0,Math.min(br.right,r.right)-Math.max(br.left,r.left))*
            Math.max(0,Math.min(br.bottom,r.bottom)-Math.max(br.top,r.top));
          return {i,overlap};
        }).sort((a,b)=>b.overlap-a.overlap)[0];
        return {index:Number(badge.dataset.index),id:badge.dataset.gooId,best:best.i,
          own:buttons.findIndex(btn=>btn.dataset.goo===badge.dataset.gooId),overlap:best.overlap};
      });
      resolve({
        menuOpen:OrreryGoo.isOpen(),
        badges:badges.length,
        rows:rows.length,
        numbered,
        key:rows.map(row=>({id:row.dataset.gooId,
          num:row.querySelector('.flight-goo-key-num').textContent,
          name:row.querySelector('.flight-goo-key-name').textContent})),
        items:items.map(item=>({id:item.id,name:item.name})),
      });
    },800))""")
    assert result['menuOpen'] is True, result
    assert (result['badges'], result['rows']) == (10, 10), result
    assert {'id': 'worktrees', 'name': 'Worktrees'} in result['items'], result
    assert [{'id': row['id'], 'name': row['name']} for row in result['key']] == result['items'], result
    assert [row['num'] for row in result['key']] == [str(i) for i in range(1, 11)], result
    assert all(entry['best'] == entry['own'] and entry['index'] == entry['own'] + 1
               and entry['overlap'] > 0 for entry in result['numbered']), result

    evaluate("document.querySelector('.flight-map-close').click()")
    assert evaluate("OrreryGoo.isOpen()") is False
    evaluate("OrreryGoo.open();document.getElementById('helpMapBtn').click()")
    assert evaluate("OrreryGoo.isOpen()") is True
    evaluate("document.querySelector('.flight-map-close').click()")
    assert evaluate("OrreryGoo.isOpen()") is True
    evaluate("OrreryGoo.close()")


def test_dom_map_never_draws_crossing_leaders_while_the_window_changes(tour_browser):
    """Check all labelled sizes and the compact legend across window changes.

    At 1160px the old wrapped Settings label exposed crossing leader tracks.
    Keep that width and its neighbours in the sweep as the header evolves.
    """
    client, evaluate = tour_browser
    seen, bad = set(), []

    def check(width, height):
        client.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
        result = evaluate("window.dispatchEvent(new Event('resize'));" + MAP_LAYOUT)
        seen.add('legend' if result['compact'] else 'scale' + result['scale'])
        ok = not result['crossings'] and (result['compact'] or (
            not result['overlap'] and result['within'] and result['vertically']
            and all(l['fromTarget'] and l['toNote'] for l in result['leaders'])))
        if not ok:
            bad.append((width, height, result))

    for width in range(1120, 1441, 40):
        for height in (660, 720, 800, 880, 940):
            check(width, height)
    # The taller composer reaches the smallest labelled scale below the sweep.
    check(1200, 640)
    # Also exercise the map after expanding the mini graph.
    evaluate("document.getElementById('helpMapBtn').click()")
    check(1200, 600)
    assert bad == []
    assert seen >= {'scale0', 'scale1', 'scale2', 'scale3', 'legend'}, seen


def test_crossing_leaders_are_told_apart_from_meeting_ones():
    assert node(f"""const t=require({json.dumps(str(BRIDGE / 'cockpit_tour.js'))});
      console.log(JSON.stringify([
        t.leadersCross(['M10,0V50H100','M0,20H150']),
        t.leadersCross(['M10,0V50H100','M110,20H150']),
        t.leadersCross(['M10,10H100','M50,10H150']),
        t.leadersCross(['M10,10H100','M100,10V50'])]));""") == [True, False, True, False]


@pytest.mark.parametrize('width,height', [(1100, 700), (980, 800), (420, 800)])
def test_dom_map_falls_back_to_a_legend_when_leaders_do_not_fit(tour_browser, width, height):
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
    result = evaluate(MAP_LAYOUT)
    assert (result['compact'], result['count'], result['leaders'], result['overlap'], result['within'], result['copy']) == (True, 8, [], False, True, True)
    # The legend keeps the full-size notes: no step is left set from the attempts.
    assert result['scale'] == '0'


def test_dom_map_click_anywhere_closes_but_legend_scrolls(tour_browser):
    client, evaluate = tour_browser
    evaluate(MAP_LAYOUT)
    closed_by_veil = evaluate("""(()=>{
      document.querySelector('.flight-map').dispatchEvent(new MouseEvent('click',{bubbles:true}));
      return document.querySelector('.flight-map').hidden;
    })()""")
    client.call('Emulation.setDeviceMetricsOverride', width=420, height=800, deviceScaleFactor=1, mobile=False)
    evaluate(MAP_LAYOUT)
    legend = evaluate("""(()=>{
      document.querySelector('.flight-map-note').click();
      const kept=!document.querySelector('.flight-map').hidden;
      document.querySelector('.flight-map-close').click();
      return {kept,closed:document.querySelector('.flight-map').hidden,
        focus:document.activeElement===document.getElementById('settingsBtn')};
    })()""")
    assert closed_by_veil is True
    assert legend == {'kept': True, 'closed': True, 'focus': True}






def test_dom_checklist_folds_to_a_band_that_follows_progress(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const flight=OrreryTour.firstFlight,el=flight.el;flight.reset();
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'start'}}));
      el.querySelector('.flight-fold').click();
      const band=el.querySelector('.flight-band');
      const folded={folded:el.classList.contains('folded'),panel:getComputedStyle(el.querySelector('.flight-panel')).display,
        text:band.textContent,height:Math.round(el.getBoundingClientRect().height)};
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'choose'}}));
      const next=band.querySelector('.flight-item').textContent;
      band.click();
      return {...folded,next,unfolded:!el.classList.contains('folded'),saved:JSON.parse(localStorage.getItem(OrreryTour.KEY)).folded};
    })()""")
    assert result == {'folded': True, 'panel': 'none', 'text': 'Choose an agent' + 'now' + '1 / 12', 'height': 44,
                      'next': 'Send a prompt', 'unfolded': True, 'saved': False}


def test_dom_a_step_is_chosen_by_click_or_key_and_only_actions_complete_it(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const flight=OrreryTour.firstFlight,el=flight.el;flight.reset();
      const line=id=>el.querySelector('li[data-step="'+id+'"] .flight-line');
      const current=()=>el.querySelector('li[aria-current="step"]').dataset.step;
      line('mail').click();
      const clicked={current:current(),done:OrreryTour.state.done.size,
        targeted:document.querySelector('#mail').classList.contains('flight-target'),
        band:el.querySelector('.flight-band .flight-item').textContent};
      line('choose').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
      const keyed=current();
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'start'}}));
      const doneLine=line('start');
      return {clicked,keyed,doneTab:doneLine.tabIndex,doneDisabled:doneLine.getAttribute('aria-disabled'),
        openTab:line('talk').tabIndex,openLabel:line('talk').getAttribute('aria-label'),
        currentDisabled:line('choose').getAttribute('aria-disabled')};
    })()""")
    assert result == {
        'clicked': {'current': 'mail', 'done': 0, 'targeted': True, 'band': 'Read Mail'},
        'keyed': 'choose', 'doneTab': -1, 'doneDisabled': 'true',
        'openTab': 0, 'openLabel': 'Go to step: Send a prompt', 'currentDisabled': 'true'}


HERE_ARROWS = {'below': '▲ HERE', 'above': '▼ HERE', 'right': '◀ HERE', 'left': 'HERE ▶'}

RING_STATE = """(()=>{
  const ring=document.querySelector('.flight-ring:not([hidden])'),here=document.querySelector('.flight-here:not([hidden])');
  if(!ring)return {ring:false,here:!!here};
  const rect=el=>{const r=el.getBoundingClientRect();return {l:r.left,t:r.top,r:r.right,b:r.bottom};};
  // The ring stays inside the window: compare with the control's visible part.
  const target=document.querySelector('.flight-target'),g=rect(ring),c=rect(target);
  const t={l:Math.max(2,c.l),t:Math.max(2,c.t),r:Math.min(innerWidth-2,c.r),b:Math.min(innerHeight-2,c.b)};
  // The panel's words and buttons; its empty top strip may hold the tag.
  const panels=[...document.querySelectorAll('.flight-guide:not([hidden]) .flight-panel :is(h2,button,.flight-meta,li)')]
    .filter(e=>e.getBoundingClientRect().width>0).map(rect);
  const h=here&&rect(here);
  const cx=(g.l+g.r)/2,cy=(g.t+g.b)/2;
  const side=h&&[
    ['above', h.b<=g.t&&h.l<=cx&&cx<=h.r],
    ['below', h.t>=g.b&&h.l<=cx&&cx<=h.r],
    ['right', h.l>=g.r&&h.t<=cy&&cy<=h.b],
    ['left', h.r<=g.l&&h.t<=cy&&cy<=h.b],
  ].find(([,aligned])=>aligned)?.[0];
  const overlaps=p=>p.r>p.l&&p.b>p.t&&h.l<p.r&&h.r>p.l&&h.t<p.b&&h.b>p.t;
  const controls=[...document.querySelectorAll('.col.roster :is(button,input,[role="button"])')];
  return {ring:true,target:target.id||target.className,
    around:g.l<=t.l&&g.t<=t.t&&g.r>=t.r&&g.b>=t.b,
    colour:getComputedStyle(ring).borderTopColor,
    pulse:getComputedStyle(ring,'::after').animationName,
    here:!!here,label:here&&here.textContent,hereSide:side||null,
    hereOnScreen:!h||(h.l>=0&&h.t>=0&&h.r<=innerWidth&&h.b<=innerHeight),
    hereClearOfPanel:!h||!panels.some(overlaps),
    hereClearOfControls:!h||!controls.map(rect).some(overlaps)};
})()"""


RING_STATE_AFTER_SCROLL = (
    "(async()=>{document.dispatchEvent(new Event('scroll'));"
    "await new Promise(resolve=>requestAnimationFrame(resolve));"
    "return " + RING_STATE + ";})()"
)


def test_dom_the_next_control_gets_a_cyan_ring_and_a_here_tag(tour_browser):
    client, evaluate = tour_browser
    evaluate("document.documentElement.dataset.colorTheme='dark';OrreryTour.firstFlight.reset();OrreryTour.firstFlight.show()")
    shown = evaluate(RING_STATE)
    assert all(shown.get(key) for key in ('ring', 'around', 'here', 'hereOnScreen', 'hereClearOfPanel', 'hereClearOfControls')), shown
    assert (shown['target'], shown['colour'], shown['pulse']) == ('newAgentBtn', 'rgb(63, 210, 230)', 'flight-ring-pulse'), shown
    assert (shown['hereSide'], shown['label']) == ('below', HERE_ARROWS['below']), shown
    # Light theme: a darker cyan that holds on paper.
    light = evaluate("document.documentElement.dataset.colorTheme='light';" + RING_STATE)
    evaluate("delete document.documentElement.dataset.colorTheme")
    assert light['colour'] == 'rgb(10, 143, 163)'
    # Reduced motion: the ring stays, without the pulse.
    client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    try:
        still = evaluate(RING_STATE)
    finally:
        client.call('Emulation.setEmulatedMedia', features=[])
    assert (still['ring'], still['pulse']) == (True, 'none')
    # Search hides New Agent. A visible roster row moves its label aside.
    searching = evaluate("document.getElementById('rosterSearchBtn').click();" + RING_STATE_AFTER_SCROLL)
    assert searching == {'ring': False, 'here': False}
    roster = evaluate(
        "toggleRosterSearch(false);tileFor({name:'FixtureAgent',running:true,act_state:'wait',annot:{role:'Review'}});"
        + RING_STATE_AFTER_SCROLL
    )
    assert all(roster.get(key) for key in ('ring', 'around', 'here', 'hereOnScreen', 'hereClearOfPanel', 'hereClearOfControls')), roster
    assert roster['target'] == 'newAgentBtn' and roster['hereSide'] in ('above', 'right', 'left'), roster
    assert roster['label'] == HERE_ARROWS[roster['hereSide']], roster


def test_dom_the_here_arrow_always_matches_the_side_it_is_on(tour_browser):
    """Review of #26: the tag was placed by its empty size ("below", ▲), moved
    above once measured with its text, and kept ▲ until the next check. A
    checklist whose panel sits just below and right of NEW AGENT shows it at
    once."""
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=document.getElementById('newAgentBtn').getBoundingClientRect();
      localStorage.setItem('oc-review-pointer-pos',JSON.stringify({left:(t.left+t.right)/2+22,top:t.bottom+12}));
      const qa=OrreryTour.mountChecklist({id:'qa-pointer',title:'QA',storageKey:'oc-review-pointer',autoOpen:true,
        steps:[{id:'start',title:'Start',target:'#newAgentBtn',copy:'Test'}]});
      const ring=document.querySelector('.flight-ring:not([hidden])').getBoundingClientRect();
      const here=[...document.querySelectorAll('.flight-here:not([hidden])')].pop(),b=here.getBoundingClientRect();
      const actual=b.bottom<=ring.top?'above':b.top>=ring.bottom?'below':b.left>=ring.right?'right':'left';
      const out={label:here.textContent,side:here.dataset.side,actual};
      qa.destroy();localStorage.removeItem('oc-review-pointer-pos');localStorage.removeItem('oc-review-pointer');
      return out;
    })()""")
    assert result['side'] == result['actual'], result
    assert result['label'] == HERE_ARROWS[result['actual']], result


def test_dom_the_ring_leaves_a_covered_or_folded_control(tour_browser):
    _, evaluate = tour_browser
    evaluate("OrreryTour.firstFlight.reset();OrreryTour.firstFlight.show()")
    covered = evaluate("openSpawnModal();" + RING_STATE_AFTER_SCROLL)
    evaluate("closeSpawnModal(true)")
    folded = evaluate("OrreryTour.firstFlight.el.querySelector('.flight-fold').click();" + RING_STATE)
    evaluate("OrreryTour.firstFlight.el.querySelector('.flight-band').click()")
    assert covered == {'ring': False, 'here': False}
    assert folded == {'ring': False, 'here': False}


def test_dom_a_control_under_the_tour_panel_keeps_its_ring(tour_browser):
    # ORRERY Mail sits under the panel; the panel is the tour's, not a dialog.
    _, evaluate = tour_browser
    state = evaluate("(()=>{const f=OrreryTour.firstFlight;f.reset();f.show();f.state.goTo('mail');f.show();})();" + RING_STATE)
    assert (state['ring'], state['target'], state['around'], state['hereClearOfPanel']) == (True, 'mail', True, True)


def test_dom_a_control_under_the_tour_panel_gets_no_here_tag(tour_browser):
    # The recording showed the tag for ORRERY Mail on the terminal's input line.
    _, evaluate = tour_browser
    state = evaluate("(()=>{const f=OrreryTour.firstFlight;f.reset();f.show();f.state.goTo('mail');f.show();})();" + RING_STATE)
    assert (state['ring'], state['here']) == (True, False)


@pytest.mark.parametrize('step', ['full-planetarium', 'full-telemetry', 'full-split', 'full-usage'])
def test_dom_the_here_tag_covers_no_control_brand_clock_or_terminal(tour_browser, step):
    # The recording showed it on the brand, the clock and the next button.
    _, evaluate = tour_browser
    covered = evaluate("""(()=>{OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=OrreryFullTour.checklist;t.state.reset();t.show();t.state.goTo(%s);t.show();
      const here=document.querySelector('.flight-here:not([hidden])');
      if(!here)return [];
      const b=here.getBoundingClientRect(),hits=new Set();
      for(const x of [b.left+2,(b.left+b.right)/2,b.right-2])for(const y of [b.top+2,(b.top+b.bottom)/2,b.bottom-2]){
        const e=document.elementFromPoint(x,y);
        const c=e&&e.closest('button,a[href],input,textarea,select,[role="button"],.brand,.clock,.topstat,.termhost');
        if(c)hits.add(c.id||c.className);
      }
      return [...hits];})()""" % json.dumps(step))
    assert covered == []


def test_dom_a_small_header_button_still_gets_its_tag(tour_browser):
    # Its neighbours are buttons and the clock, and below it is the panel:
    # the tag goes in the panel's empty top strip, clear of its words.
    import time
    _, evaluate = tour_browser
    evaluate("""(()=>{OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=OrreryFullTour.checklist;t.state.reset();t.show();t.state.goTo('full-planetarium');t.show();})();""")
    # The mail-pane origin sits under the checklist, so the panel folds once
    # its 500ms check notices; wait for that before reading the tag.
    for _ in range(30):
        state = evaluate(RING_STATE)
        if state.get('here'):
            break
        time.sleep(.1)
    assert (state['target'], state['here'], state['label'], state['hereClearOfPanel']) == ('gooAnchor', True, '▲ HERE', True)


def test_dom_the_shiritori_step_rings_where_the_prompt_is_sent(tour_browser):
    # ORRERY Mail lies under the panel; the step's action is sending the prompt.
    _, evaluate = tour_browser
    state = evaluate("""(()=>{OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=OrreryFullTour.checklist;t.state.reset();t.show();t.state.goTo('full-shiritori');t.show();})();""" + RING_STATE)
    assert (state['ring'], state['target'], state['around']) == (True, 'promptInput', True)


def _wait_dodge(evaluate, tour, want, seconds=3):
    import time
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if evaluate(f"{tour}.dodging") is want:
            return True
        time.sleep(.1)
    return False


def test_dom_the_panel_folds_out_of_the_way_of_a_control_under_it(tour_browser):
    # First flight's ORRERY Mail lies under the panel: it folds to its band, the
    # ring stays on ORRERY Mail, and nothing is saved as folded.
    _, evaluate = tour_browser
    evaluate("(()=>{const f=OrreryTour.firstFlight;f.reset();f.show();f.state.goTo('mail');f.show();})()")
    assert _wait_dodge(evaluate, 'OrreryTour.firstFlight', True)
    state = evaluate("""(()=>{const f=OrreryTour.firstFlight,ring=document.querySelector('.flight-ring:not([hidden])');
      return {folded:f.el.classList.contains('folded'),saved:f.state.folded,ring:!!ring,
        target:document.querySelector('.flight-target')?.id};})()""")
    assert state == {'folded': True, 'saved': False, 'ring': True, 'target': 'mail'}
    # Opening the band by hand wins until the cover ends.
    evaluate("OrreryTour.firstFlight.el.querySelector('.flight-band').click()")
    assert _wait_dodge(evaluate, 'OrreryTour.firstFlight', False)
    import time
    time.sleep(1)
    assert evaluate("OrreryTour.firstFlight.el.classList.contains('folded')") is False
    # Another step: the panel stays open.
    evaluate("(()=>{const f=OrreryTour.firstFlight;f.state.goTo('talk');f.show();})()")
    time.sleep(1)
    assert evaluate("OrreryTour.firstFlight.dodging") is False


# At the docked x the 12-step checklist is tall enough to cover ORRERY Mail,
# so the top spot folds; clear of it (left) the panel opens.
@pytest.mark.parametrize('spot,opens', [((69, 160), True), (None, False), ((1300, 800), False)],
                         ids=['left', 'top-over-mail', 'bottom-right'])
def test_dom_a_folded_band_dragged_is_judged_where_it_would_open(tour_browser, spot, opens):
    # Review of #29: dragged clear, the band stayed folded because the check
    # kept the panel's old place, then its docked height. 'top' keeps the
    # docked x at the top edge; bottom-right still lies over ORRERY Mail.
    _, evaluate = tour_browser
    evaluate("(()=>{const f=OrreryTour.firstFlight;f.reset();f.show();f.state.goTo('mail');f.show();})()")
    assert _wait_dodge(evaluate, 'OrreryTour.firstFlight', True)
    left, top = spot or (evaluate("OrreryTour.firstFlight.el.getBoundingClientRect().left"), 0)
    # Where a drag leaves it: the saved spot, applied as the drag does.
    evaluate("""(()=>{localStorage.setItem('oc-first-flight-v1-pos',JSON.stringify({left:%s,top:%s}));
      OrreryTour.firstFlight.render();})()""" % (json.dumps(left), json.dumps(top)))
    placed = evaluate("OrreryTour.firstFlight.el.classList.contains('placed')")
    if opens:
        settled = _wait_dodge(evaluate, 'OrreryTour.firstFlight', False)
    else:
        import time
        time.sleep(1.5)
        settled = evaluate("OrreryTour.firstFlight.dodging") is True
    evaluate("localStorage.removeItem('oc-first-flight-v1-pos');OrreryTour.firstFlight.render()")
    assert placed and settled


def test_dom_a_band_held_mid_drag_stays_where_it_is_taken(tour_browser):
    # Review of #29: held still for a second mid-drag, the band jumped back to
    # its saved place, and that place was saved again on release.
    import time
    client, evaluate = tour_browser
    evaluate("(()=>{localStorage.removeItem('oc-first-flight-v1-pos');const f=OrreryTour.firstFlight;f.reset();f.show();f.state.goTo('mail');f.show();})()")
    assert _wait_dodge(evaluate, 'OrreryTour.firstFlight', True)
    band = evaluate("(()=>{const r=OrreryTour.firstFlight.el.querySelector('.flight-band').getBoundingClientRect();return {x:r.left+40,y:r.top+r.height/2};})()")
    mouse = lambda kind, x, y: client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left',
                                          buttons=1 if kind != 'mouseReleased' else 0, clickCount=1)
    mouse('mousePressed', band['x'], band['y'])
    for i in range(1, 21):
        mouse('mouseMoved', band['x'] + (100 - band['x']) * i / 20, band['y'] + (170 - band['y']) * i / 20)
    time.sleep(1.5)
    held = evaluate("(()=>{const r=OrreryTour.firstFlight.el.getBoundingClientRect();return {l:Math.round(r.left),t:Math.round(r.top)};})()")
    mouse('mouseReleased', 100, 170)
    reopened = _wait_dodge(evaluate, 'OrreryTour.firstFlight', False)
    saved = evaluate("JSON.parse(localStorage.getItem('oc-first-flight-v1-pos'))")
    evaluate("localStorage.removeItem('oc-first-flight-v1-pos');OrreryTour.firstFlight.render()")
    assert abs(held['l'] - (100 - 40)) <= 2, held
    assert reopened and abs(saved['left'] - held['l']) <= 2 and abs(saved['top'] - held['t']) <= 2, (saved, held)


def test_dom_the_panel_folds_for_a_marked_control_and_a_reported_drawer(tour_browser):
    _, evaluate = tour_browser
    evaluate("""(()=>{OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=OrreryFullTour.checklist;t.state.reset();t.show();t.state.goTo('full-start');t.show();
      const b=t.el.getBoundingClientRect(),d=document.createElement('button');d.id='qa-keep';d.dataset.tourKeepVisible='';
      Object.assign(d.style,{position:'fixed',left:(b.left+20)+'px',top:(b.top+20)+'px',width:'30px',height:'30px'});
      document.body.appendChild(d);})()""")
    assert _wait_dodge(evaluate, 'OrreryFullTour.checklist', True)
    evaluate("document.getElementById('qa-keep').remove()")
    assert _wait_dodge(evaluate, 'OrreryFullTour.checklist', False)
    # A drawer the embedded Telemetry reports (page coordinates here).
    evaluate("""(()=>{const t=OrreryFullTour.checklist,b=t.el.getBoundingClientRect();
      t.setCover([{l:b.left-100,t:b.top+40,r:b.right,b:b.bottom}]);})()""")
    assert evaluate("OrreryFullTour.checklist.dodging") is True
    evaluate("OrreryFullTour.checklist.setCover([])")
    assert evaluate("OrreryFullTour.checklist.dodging") is False


def test_dom_a_target_that_fills_the_window_gets_no_ring(tour_browser):
    # The Telemetry steps point at the whole overlay: nothing to ring.
    _, evaluate = tour_browser
    state = evaluate("""(()=>{OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=OrreryFullTour.checklist;t.state.reset();t.show();t.state.goTo('full-exit');t.show();
      openNetwork();t.show();})();""" + RING_STATE)
    evaluate("closeNetwork()")
    assert state == {'ring': False, 'here': False}


def test_dom_the_full_tour_points_the_same_way(tour_browser):
    _, evaluate = tour_browser
    state = evaluate("""(()=>{OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      const t=OrreryFullTour.checklist;t.state.reset();t.show();t.state.goTo('full-planetarium');t.show();})();""" + RING_STATE)
    assert (state['ring'], state['target'], state['around'], state['hereOnScreen'], state['hereClearOfPanel']) == (
        True, 'gooAnchor', True, True, True)


def test_dom_tour_actions_are_scoped_to_their_tour(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      OrreryTour.firstFlight.reset();
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'start',tour:'full-tour'}}));
      const foreign=OrreryTour.state.done.has('start');
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'start',tour:'first-flight'}}));
      return {foreign,own:OrreryTour.state.done.has('start')};
    })()""")
    assert result == {'foreign': False, 'own': True}


def test_dom_checklist_drags_inside_the_window_and_remembers_the_spot(tour_browser):
    client, evaluate = tour_browser
    evaluate("localStorage.removeItem(OrreryTour.KEY+'-pos');OrreryTour.firstFlight.reset();OrreryTour.firstFlight.fold()")
    band = evaluate("(()=>{const r=document.querySelector('.flight-band').getBoundingClientRect();return {x:r.left+40,y:r.top+20};})()")
    mouse = lambda kind, x, y: client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left',
                                           buttons=0 if kind == 'mouseReleased' else 1, clickCount=1)
    mouse('mousePressed', band['x'], band['y'])
    for step in range(1, 9):
        mouse('mouseMoved', band['x'] - 70 * step, band['y'] - 50 * step)
    mouse('mouseReleased', band['x'] - 560, band['y'] - 400)
    moved = evaluate("""(()=>{const el=OrreryTour.firstFlight.el,r=el.getBoundingClientRect();
      return {placed:el.classList.contains('placed'),folded:el.classList.contains('folded'),
        saved:JSON.parse(localStorage.getItem(OrreryTour.KEY+'-pos')),left:Math.round(r.left),top:Math.round(r.top)};})()""")
    assert moved['placed'] and moved['folded'], moved  # a drag is not a click on the band
    assert (moved['left'], moved['top']) == (round(moved['saved']['left']), round(moved['saved']['top']))
    # A spot outside a smaller window is pulled back in; a narrow window uses the default place.
    client.call('Emulation.setDeviceMetricsOverride', width=760, height=500, deviceScaleFactor=1, mobile=False)
    evaluate("localStorage.setItem(OrreryTour.KEY+'-pos',JSON.stringify({left:1500,top:900}));OrreryTour.firstFlight.render()")
    pulled = evaluate("(()=>{const r=OrreryTour.firstFlight.el.getBoundingClientRect();return r.right<=innerWidth&&r.bottom<=innerHeight&&r.left>=0;})()")
    client.call('Emulation.setDeviceMetricsOverride', width=420, height=800, deviceScaleFactor=1, mobile=False)
    evaluate("OrreryTour.firstFlight.render()")
    narrow = evaluate("(()=>{const el=OrreryTour.firstFlight.el,r=el.getBoundingClientRect();return {placed:el.classList.contains('placed'),left:r.left,right:r.right===innerWidth};})()")
    assert pulled is True
    assert narrow == {'placed': False, 'left': 0, 'right': True}


def test_dom_checklist_pops_out_to_its_own_window_and_comes_back(tour_browser):
    import time
    import urllib.request
    client, evaluate = tour_browser
    # A popup needs a user gesture, as it would from a real press of the button.
    client.call('Runtime.evaluate', expression="OrreryTour.firstFlight.reset();document.querySelector('.flight-popout').click()",
                userGesture=True)
    popup = None
    for _ in range(50):
        targets = json.load(urllib.request.urlopen(evaluate.endpoint + '/json', timeout=5))
        popup = next((t for t in targets if t.get('url', '').startswith(evaluate.base) and 'tour=first-flight' in t['url']), None)
        if popup:
            break
        time.sleep(.1)
    assert popup, 'no tour window opened'
    try:
        from tools.theme_axis_browser_test import _WebSocket
        other = _WebSocket(popup['webSocketDebuggerUrl'])
        other.call('Runtime.enable')

        def in_popup(expression):
            return other.call('Runtime.evaluate', expression=expression, returnByValue=True)['result'].get('value')
        for _ in range(100):
            if in_popup("Boolean(window.OrreryTour&&OrreryTour.state)"):
                break
            time.sleep(.1)
        for _ in range(40):
            if evaluate("OrreryTour.firstFlight.el.hidden"):
                break
            time.sleep(.1)
        assert evaluate("OrreryTour.firstFlight.el.hidden") is True
        evaluate("document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'start'}}))")
        for _ in range(30):
            if in_popup("OrreryTour.state.done.has('start')"):
                break
            time.sleep(.1)
        alone = in_popup("""JSON.stringify({synced:OrreryTour.state.done.has('start'),
          shown:[...document.body.children].filter(e=>getComputedStyle(e).display!=='none').map(e=>e.className),
          map:!!document.querySelector('.flight-map'),popout:document.querySelector('.flight-popout').hidden})""")
        assert json.loads(alone) == {'synced': True, 'shown': ['flight-guide solo'], 'map': False, 'popout': True}
    finally:
        urllib.request.urlopen(evaluate.endpoint + '/json/close/' + popup['id'], timeout=5)
    for _ in range(40):
        if evaluate("!OrreryTour.firstFlight.el.hidden"):
            break
        time.sleep(.1)
    assert evaluate("!OrreryTour.firstFlight.el.hidden") is True


def test_dom_another_tours_window_leaves_the_first_flight_out(tour_browser):
    import time
    client, evaluate = tour_browser
    client.call('Page.navigate', url=evaluate.base + '/tour.html?tour=review-later-tour')
    for _ in range(100):
        if evaluate("Boolean(window.OrreryTour&&OrreryTour.mountChecklist&&document.readyState==='complete')"):
            break
        time.sleep(.1)
    result = evaluate("""(()=>{
      const before=document.querySelectorAll('.flight-guide').length;
      const later=OrreryTour.mountChecklist({id:'review-later-tour',title:'Later tour',storageKey:'oc-test-review-later-tour',
        steps:[{id:'exit',title:'Exit an agent',copy:'Use EXIT in the deck.'}]});
      let seen=null;later.onChange(()=>{seen=later.state.current&&later.state.current.id;});later.show();
      return {before,solo:later.el.classList.contains('solo'),visible:!later.el.hidden,seen};
    })()""")
    assert result == {'before': 0, 'solo': True, 'visible': True, 'seen': 'exit'}


def test_dom_tour_window_runs_no_cockpit_behind_the_checklist(tour_browser):
    """Review of #14: a hidden cockpit in the tour window answered Cmd+K, Enter."""
    import time
    client, evaluate = tour_browser
    client.call('Page.navigate', url=evaluate.base + '/tour.html?tour=first-flight')
    for _ in range(100):
        if evaluate("Boolean(window.OrreryTour&&OrreryTour.state)"):
            break
        time.sleep(.1)
    for key, modifiers in [('k', 4), ('Enter', 0), ('Escape', 0)]:
        client.call('Input.dispatchKeyEvent', type='keyDown', key=key, modifiers=modifiers)
        client.call('Input.dispatchKeyEvent', type='keyUp', key=key, modifiers=modifiers)
    result = evaluate("""JSON.stringify({
      cockpit:['jumpToAgent','sendPrompt','pollMail','startPoll'].filter(name=>name in window),
      elements:[...document.body.children].filter(e=>e.tagName!=='SCRIPT'&&e.id!=='oc-icon-sprite').map(e=>e.className),
      palette:!!document.getElementById('paletteOverlay'),
      shown:!OrreryTour.firstFlight.el.hidden,solo:OrreryTour.firstFlight.solo})""")
    assert json.loads(result) == {'cockpit': [], 'elements': ['flight-guide solo'], 'palette': False,
                                  'shown': True, 'solo': True}


def test_tour_page_keeps_the_cockpit_dark_palette():
    root = re.search(r':root\{(.*?)\n  \}', (BRIDGE / 'cockpit.html').read_text(), re.S).group(1)
    tour = re.search(r':root\{(.*?)\n  \}', (BRIDGE / 'tour.html').read_text(), re.S).group(1)
    token = lambda css: dict((k.strip(), v.split('/*')[0].strip()) for k, v in re.findall(r'(--[\w-]+):([^;]+);', css))
    cockpit, page = token(root), token(tour)
    assert page and all(cockpit.get(name) == value for name, value in page.items()), \
        {name: (value, cockpit.get(name)) for name, value in page.items() if cockpit.get(name) != value}


def test_cockpit_with_a_tour_query_is_still_the_cockpit():
    assert 'tour-window' not in (BRIDGE / 'cockpit.html').read_text()


def _popup_for(evaluate, tour):
    import time
    import urllib.request
    for _ in range(50):
        targets = json.load(urllib.request.urlopen(evaluate.endpoint + '/json', timeout=5))
        found = next((t for t in targets if t.get('url', '').startswith(evaluate.base + '/tour.html') and 'tour=' + tour in t['url']), None)
        if found:
            return found
        time.sleep(.1)
    return None


def test_dom_any_tour_pops_out_through_its_stored_definition(tour_browser):
    """Review of #14: a tour other than the first flight opened a blank window.
    Only the cockpit page is driven here; the tour window is read, never injected."""
    import time
    import urllib.request
    client, evaluate = tour_browser
    evaluate("""(()=>{
      const tour=OrreryTour.mountChecklist({id:'review-extended',title:'Review tour',storageKey:'oc-test-review-tour',autoOpen:true,
        steps:[{id:'one',title:'First thing',copy:'Do the first thing.'},{id:'two',title:'Second thing',copy:'Then this.'}]});
      tour.reset();
    })()""")
    client.call('Runtime.evaluate', userGesture=True,
                expression="OrreryTour.getChecklist('review-extended').el.querySelector('.flight-popout').click()")
    popup = _popup_for(evaluate, 'review-extended')
    assert popup, 'no tour window opened'
    try:
        from tools.theme_axis_browser_test import _WebSocket
        other = _WebSocket(popup['webSocketDebuggerUrl'])
        other.call('Runtime.enable')

        def read():
            value = other.call('Runtime.evaluate', returnByValue=True, expression="""JSON.stringify((()=>{
              const el=document.querySelector('.flight-guide[data-tour="review-extended"]');
              return el&&{solo:el.classList.contains('solo'),hidden:el.hidden,title:el.querySelector('h2').textContent,
                items:[...el.querySelectorAll('.flight-steps .flight-item')].map(n=>n.textContent),
                done:[...el.querySelectorAll('.flight-steps li.done')].map(n=>n.dataset.step)};
            })())""")['result'].get('value')
            return json.loads(value) if value else None
        for _ in range(60):
            if read():
                break
            time.sleep(.1)
        assert read() == {'solo': True, 'hidden': False, 'title': 'Review tour',
                          'items': ['First thing', 'Second thing'], 'done': []}
        for _ in range(30):
            if evaluate("OrreryTour.getChecklist('review-extended').el.hidden"):
                break
            time.sleep(.1)
        assert evaluate("OrreryTour.getChecklist('review-extended').el.hidden") is True
        evaluate("document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'one',tour:'review-extended'}}))")
        for _ in range(30):
            if read()['done'] == ['one']:
                break
            time.sleep(.1)
        assert read()['done'] == ['one']
    finally:
        urllib.request.urlopen(evaluate.endpoint + '/json/close/' + popup['id'], timeout=5)


def test_dom_tour_window_without_a_definition_says_so(tour_browser):
    import time
    client, evaluate = tour_browser
    evaluate("localStorage.removeItem('oc-tour-definition:nowhere')")
    client.call('Page.navigate', url=evaluate.base + '/tour.html?tour=nowhere')
    for _ in range(100):
        if evaluate("document.readyState==='complete'&&Boolean(window.OrreryTour)"):
            break
        time.sleep(.1)
    time.sleep(.2)
    assert evaluate("""JSON.stringify({guides:document.querySelectorAll('.flight-guide').length,
      note:(document.querySelector('.flight-missing')||{}).textContent||null})""") == json.dumps(
        {'guides': 0, 'note': 'This tour is not available here. Close this window and open it again from the cockpit.'},
        separators=(',', ':'))


def test_dom_mounting_a_tour_twice_returns_the_first(tour_browser):
    _, evaluate = tour_browser
    assert evaluate("""(()=>{
      const def={id:'twice',title:'Twice',storageKey:'oc-test-twice',steps:[{id:'a',title:'A',copy:'a'}]};
      const a=OrreryTour.mountChecklist(def),b=OrreryTour.mountChecklist({...def,title:'Other'});
      return a===b&&OrreryTour.getChecklist('twice')===a&&document.querySelectorAll('[data-tour="twice"]').length===1;
    })()""") is True


def test_dom_tour_page_script_wins_over_the_stored_definition(tour_browser):
    """Review of #14 (P3): the stored-definition fallback must not pre-empt a page
    script that mounts its tour on DOMContentLoaded, nor keep an older definition."""
    import time
    client, evaluate = tour_browser
    evaluate("""localStorage.setItem('oc-tour-definition:late',JSON.stringify({id:'late',title:'Old title',
      storageKey:'oc-test-late',steps:[{id:'old',title:'Old step',copy:'Saved earlier.'}]}))""")
    client.call('Page.navigate', url=evaluate.base + '/tour-late-fixture.html?tour=late')
    for _ in range(100):
        if evaluate("document.readyState==='complete'&&Boolean(window.OrreryTour&&OrreryTour.getChecklist('late'))"):
            break
        time.sleep(.1)
    time.sleep(.2)
    shown = """JSON.stringify([...document.querySelectorAll('.flight-guide')].map(el=>({
      title:el.querySelector('h2').textContent,items:[...el.querySelectorAll('.flight-steps .flight-item')].map(n=>n.textContent)})))"""
    assert json.loads(evaluate(shown)) == [{'title': 'Current title', 'items': ['Current step']}]
    # A page script that only arrives after the fallback still replaces it.
    client.call('Page.navigate', url=evaluate.base + '/tour.html?tour=late')
    for _ in range(100):
        if evaluate("document.readyState==='complete'&&Boolean(window.OrreryTour&&OrreryTour.getChecklist('late'))"):
            break
        time.sleep(.1)
    fallback = json.loads(evaluate(shown))
    evaluate("""OrreryTour.mountChecklist({id:'late',title:'Current title',storageKey:'oc-test-late',
      steps:[{id:'new',title:'Current step',copy:'From the page script.'}]})""")
    assert fallback == [{'title': 'Old title', 'items': ['Old step']}]
    assert json.loads(evaluate(shown)) == [{'title': 'Current title', 'items': ['Current step']}]


FAKE_APP = """(()=>{
  // The desktop app's bridge, as far as the checklist uses it. Knobs set the timing
  // of the review cases: how long listen takes, whether it fails, and when the
  // native window closes relative to open_tour_window.
  window.appCalls=[];window.appClosed=null;window.appKnobs={listenMs:0,listenFails:false,closeAfterMs:null,closeDuringOpen:false,windowExists:true,existsMs:0};
  const closeNotice={payload:{tour:'first-flight',url:location.origin+'/tour.html?tour=first-flight'}};
  let handler=null;
  const emit=()=>{if(handler)handler(closeNotice);};
  window.appEmitClose=emit;
  window.__TAURI__={core:{invoke:(name,args)=>{appCalls.push([name,args]);
      if(!window.appHasTourWindows)return Promise.reject('Command '+name+' not found');
      if(name==='open_tour_window'&&appKnobs.closeDuringOpen)emit();
      if(name==='open_tour_window'&&appKnobs.closeAfterMs!==null)setTimeout(emit,appKnobs.closeAfterMs);
      if(name==='tour_window_exists'){const answer=appKnobs.windowExists;return new Promise(r=>setTimeout(()=>r(answer),appKnobs.existsMs));}
      return Promise.resolve();}},
    event:{listen:(name,fn)=>new Promise((resolve,reject)=>setTimeout(()=>{
      if(appKnobs.listenFails)return reject('no event permission');
      if(name==='orrery://pane-window-closed'){handler=fn;appClosed=fn;}
      resolve(()=>{});},appKnobs.listenMs))}};
})()"""


def test_dom_older_app_without_tour_windows_keeps_the_panel(tour_browser):
    _, evaluate = tour_browser
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=false;
      const flight=OrreryTour.firstFlight;flight.reset();
      const offered=!flight.el.querySelector('.flight-popout').hidden;
      flight.el.querySelector('.flight-popout').click();
      await new Promise(resolve=>setTimeout(resolve,50));
      return {offered,calls:appCalls.map(c=>c[0]),panel:!flight.el.hidden,
        stillOffered:!flight.el.querySelector('.flight-popout').hidden};
    })()""")
    assert result == {'offered': True, 'calls': ['open_tour_window'], 'panel': True, 'stillOffered': False}


def test_dom_app_opens_a_tour_window_and_takes_the_panel_back_when_it_closes(tour_browser):
    _, evaluate = tour_browser
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=true;
      const flight=OrreryTour.firstFlight;flight.reset();
      flight.el.querySelector('.flight-popout').click();
      await new Promise(resolve=>setTimeout(resolve,50));
      const [name,args]=appCalls[0];
      const opened={name,tour:args.tour,size:[args.width,args.height],hidden:flight.el.hidden};
      appClosed({payload:{tour:'first-flight',url:location.origin+'/tour.html?tour=first-flight&ws=ws://elsewhere/ws'}});
      const otherBackend=flight.el.hidden;
      appClosed({payload:{tour:'full-tour',url:location.origin+'/tour.html?tour=full-tour'}});
      const otherTour=flight.el.hidden;
      appClosed({payload:{tour:'first-flight',url:location.origin+'/tour.html?tour=first-flight'}});
      return {...opened,otherBackend,otherTour,back:!flight.el.hidden};
    })()""")
    assert result == {'name': 'open_tour_window', 'tour': 'first-flight', 'size': [360, result['size'][1]],
                      'hidden': True, 'otherBackend': True, 'otherTour': True, 'back': True}


def test_dom_app_tour_window_closes_through_the_app(tour_browser):
    import time
    client, evaluate = tour_browser
    client.call('Page.navigate', url=evaluate.base + '/tour.html?tour=first-flight')
    for _ in range(100):
        if evaluate("document.readyState==='complete'&&Boolean(window.OrreryTour&&OrreryTour.firstFlight)"):
            break
        time.sleep(.1)
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=true;
      OrreryTour.firstFlight.el.querySelector('.flight-close').click();
      await new Promise(resolve=>setTimeout(resolve,50));
      return JSON.stringify(appCalls);
    })()""")
    assert json.loads(result) == [['close_tour_window', {'tour': 'first-flight'}]]


@pytest.mark.parametrize('case', [
    {'listenMs': 40, 'closeAfterMs': 5},      # review of #15: closed before the subscription was ready
    {'listenMs': 0, 'closeDuringOpen': True},  # closed before open_tour_window resolved
])
def test_dom_app_window_closing_early_still_brings_the_panel_back(tour_browser, case):
    _, evaluate = tour_browser
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=true;Object.assign(appKnobs,%s);
      const flight=OrreryTour.firstFlight;flight.reset();
      flight.el.querySelector('.flight-popout').click();
      await new Promise(resolve=>setTimeout(resolve,150));
      return {opened:appCalls.some(c=>c[0]==='open_tour_window'),panel:!flight.el.hidden};
    })()""" % json.dumps(case))
    assert result == {'opened': True, 'panel': True}


def test_dom_app_without_a_close_subscription_does_not_open(tour_browser):
    _, evaluate = tour_browser
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=true;appKnobs.listenFails=true;
      const flight=OrreryTour.firstFlight;flight.reset();
      flight.el.querySelector('.flight-popout').click();
      await new Promise(resolve=>setTimeout(resolve,50));
      return {calls:appCalls.map(c=>c[0]),panel:!flight.el.hidden,offered:!flight.el.querySelector('.flight-popout').hidden};
    })()""")
    assert result == {'calls': [], 'panel': True, 'offered': False}


def test_dom_app_window_gone_without_a_notice_is_noticed(tour_browser):
    _, evaluate = tour_browser
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=true;
      const flight=OrreryTour.firstFlight;flight.reset();
      flight.el.querySelector('.flight-popout').click();
      await new Promise(resolve=>setTimeout(resolve,50));
      const out=flight.el.hidden;
      appKnobs.windowExists=false; // the window went away and no notice came
      await new Promise(resolve=>setTimeout(resolve,2300));
      return {out,asked:appCalls.filter(c=>c[0]==='tour_window_exists').length>0,panel:!flight.el.hidden};
    })()""")
    assert result == {'out': True, 'asked': True, 'panel': True}


def test_dom_stale_window_answer_does_not_undo_a_reopened_window(tour_browser):
    """Review of #15 (P3): a slow "no window" answer from before a reopen."""
    _, evaluate = tour_browser
    evaluate(FAKE_APP)
    result = evaluate("""(async()=>{
      window.appHasTourWindows=true;
      const flight=OrreryTour.firstFlight,wait=ms=>new Promise(r=>setTimeout(r,ms));flight.reset();
      flight.el.querySelector('.flight-popout').click();
      await wait(50);
      appKnobs.windowExists=false;appKnobs.existsMs=600;   // the next check answers late, about the old window
      await wait(2100);
      appEmitClose();appKnobs.windowExists=true;          // closed, then opened again before that answer
      flight.el.querySelector('.flight-popout').click();
      await wait(100);
      const reopened=flight.el.hidden;
      await wait(700);                                     // the stale "no window" answer has arrived
      return {reopened,stillOut:flight.el.hidden};
    })()""")
    assert result == {'reopened': True, 'stillOut': True}



def test_dom_skip_exercise_marks_rows_skipped_and_puts_them_back(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const t=OrreryTour.mountChecklist({id:'qa-skip',title:'QA skip',storageKey:'oc-qa-skip',autoOpen:true,
        steps:[{id:'a',title:'A',copy:'a'},{id:'b',title:'B',copy:'b'},{id:'c',title:'C',copy:'c'}],
        skippable:{ids:['b'],tooltip:'Skip B.',includeTooltip:'Restore B.'}});
      t.mark('a');
      const button=t.el.querySelector('.flight-skip');
      const offered=!button.hidden&&button.textContent;
      button.click();
      const b=t.el.querySelector('[data-step="b"]');
      const skipped={row:b.classList.contains('skipped'),response:b.querySelector('.flight-response').textContent,
        label:b.querySelector('.flight-line').getAttribute('aria-label'),tab:b.querySelector('.flight-line').tabIndex,
        current:t.state.current.id,count:t.el.querySelector('.flight-meta .flight-count').textContent,
        status:t.el.querySelector('.flight-status').textContent,saved:JSON.parse(localStorage.getItem('oc-qa-skip')).skipped,
        button:button.textContent};
      button.click();
      const restored={current:t.state.current.id,skipped:t.state.skipped.size,
        status:t.el.querySelector('.flight-status').textContent,button:button.textContent};
      t.destroy();localStorage.removeItem('oc-qa-skip');
      return {offered,skipped,restored};
    })()""")
    assert result == {
        'offered': 'Skip exercise',
        'skipped': {'row': True, 'response': 'skipped', 'label': 'B, skipped', 'tab': -1,
                    'current': 'c', 'count': '1 / 2',
                    'status': '1 of 2 done (1 skipped). Next: C.', 'saved': ['b'],
                    'button': 'Include exercise'},
        'restored': {'current': 'b', 'skipped': 0,
                     'status': '1 of 3 done. Next: B.', 'button': 'Skip exercise'}}


def test_dom_the_ring_pulses_twice_and_restarts_on_the_next_step(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;f.reset();f.show();
      const ring=document.querySelector('.flight-ring:not([hidden])');
      const first=ring.dataset.step;
      const iteration=getComputedStyle(ring,'::after').animationIterationCount;
      const running=ring.getAnimations?ring.getAnimations({subtree:true}).length:1;
      f.state.goTo('talk');f.render();
      const second=ring.dataset.step;
      const restarted=ring.getAnimations?ring.getAnimations({subtree:true}).length:1;
      return {first,second,iteration,running,restarted,pulse:ring.classList.contains('pulse')};
    })()""")
    assert (result['first'], result['second']) == ('start', 'talk'), result
    assert result['iteration'] == '2' and result['pulse'], result
    assert result['running'] >= 1 and result['restarted'] >= 1, result


def test_dom_select_recipients_and_multi_send_complete_their_steps(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;f.reset();f.show();
      document.dispatchEvent(new CustomEvent('oc:tour-action',{detail:{id:'select-recipients',names:['A','B']}}));
      const selected=f.state.done.has('select-recipients');
      document.dispatchEvent(new CustomEvent('oc:multi-send',{detail:{selected:2,sent:['A']}}));
      const partial=f.state.done.has('send-selected');
      document.dispatchEvent(new CustomEvent('oc:multi-send',{detail:{selected:2,sent:['A','B']}}));
      return {selected,partial,complete:f.state.done.has('send-selected')};
    })()""")
    assert result == {'selected': True, 'partial': False, 'complete': True}


def test_cockpit_reports_two_recipients_and_a_full_multi_send():
    source = (BRIDGE / 'cockpit.html').read_text()
    assert "detail:{id:'select-recipients',names:promptRecipients.names}" in source
    assert "detail:{selected:records.length,sent:sent.map(result=>result.name)}" in source


def test_dom_mini_graph_view_and_node_size_complete_their_steps(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;f.reset();f.show();
      ['start','choose','talk','delegate','mail-comet'].forEach(id=>f.mark(id));
      OC.setMiniView('network');
      const view=f.state.done.has('graph-views');
      const slider=document.getElementById('miniAppearance-nodeSize');
      slider.value=String(Number(slider.value)+5);
      slider.dispatchEvent(new Event('input',{bubbles:true}));
      return {view,size:f.state.done.has('node-size'),
        current:f.state.current&&f.state.current.id};
    })()""")
    assert result == {'view': True, 'size': True, 'current': 'select-recipients'}


def test_dom_the_child_exercise_runs_from_delegate_to_mail_to_exit_to_resume(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight,parent='AmberCurie',childName='ReviewChild';
      localStorage.removeItem('oc-first-flight-exercise-v1');
      f.reset();f.show();
      ['start','choose','talk'].forEach(id=>f.mark(id));
      const atDelegate=f.state.current.id;
      document.dispatchEvent(new CustomEvent('oc:prompt-submitted',
        {detail:{name:parent,text:OrreryTour.DELEGATE_PROMPT}}));
      const created=Math.floor(Date.now()/1000);
      currentAgents.push({name:childName,program:'claude-code',running:true,parent_agent:parent,created});
      lineageParent.set(childName,parent);
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const delegated=f.state.done.has('delegate'),afterDelegate=f.state.current.id;
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[
        {id:987654,sender:childName,recipient:parent,body:'The review is ready.'}]}}));
      const comet=f.state.done.has('mail-comet'),afterComet=f.state.current.id;
      f.state.goTo('exit-child');f.render();
      currentAgents=currentAgents.filter(agent=>agent.name!==childName);
      document.dispatchEvent(new CustomEvent('oc:agent-exit-confirmed',{detail:{name:childName}}));
      const exited=f.state.done.has('exit-child'),afterExit=f.state.current.id;
      currentAgents.push({name:childName,program:'claude-code',running:true,parent_agent:parent,created});
      document.dispatchEvent(new CustomEvent('oc:agent-resume-accepted',{detail:{name:childName}}));
      const resumed=f.state.done.has('resume-child');
      const saved=JSON.parse(localStorage.getItem('oc-first-flight-exercise-v1'));
      currentAgents=currentAgents.filter(agent=>agent.name!==childName);
      lineageParent.delete(childName);
      localStorage.removeItem('oc-first-flight-exercise-v1');
      return {atDelegate,delegated,afterDelegate,comet,afterComet,exited,afterExit,resumed,
        saved:{parent:saved.parent,child:saved.child,exited:saved.exited,resumed:saved.resumed}};
    })()""")
    assert result == {'atDelegate': 'delegate', 'delegated': True, 'afterDelegate': 'mail-comet',
                      'comet': True, 'afterComet': 'graph-views', 'exited': True,
                      'afterExit': 'resume-child', 'resumed': True,
                      'saved': {'parent': 'AmberCurie', 'child': 'ReviewChild',
                                'exited': 'ReviewChild', 'resumed': 'ReviewChild'}}


def test_dom_the_delegate_prompt_button_follows_the_active_agent_cli(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;localStorage.removeItem('oc-first-flight-exercise-v1');
      currentAgents=[{name:'AmberCurie',program:'claude-code'},
        {name:'PatientFaraday',program:'codex-cli'}];
      f.reset();f.show();['start','choose','talk'].forEach(id=>f.mark(id));
      const button=f.el.querySelector('[data-step="delegate"] .flight-read');
      activeId='parent';panes.set('parent',{session:'AmberCurie'});
      promptInput.value='';button.click();
      const claude=promptInput.value;
      activeId='child';panes.set('child',{session:'PatientFaraday'});
      promptInput.value='';button.click();
      const codex=promptInput.value;
      promptInput.value='my unsent draft';button.click();
      const preserved=promptInput.value;
      promptInput.value='';localStorage.removeItem('oc-first-flight-exercise-v1');
      return {claude,codex,preserved,label:button.textContent,
        claudeExpected:OrreryTour.DELEGATE_PROMPT,codexExpected:OrreryTour.getDelegatePrompt('codex')};
    })()""")
    assert result == {'claude': result['claudeExpected'], 'codex': result['codexExpected'],
                      'preserved': 'my unsent draft', 'label': 'Use delegate prompt',
                      'claudeExpected': result['claudeExpected'],
                      'codexExpected': result['codexExpected']}
    assert result['claude'].startswith('/delegate ') and result['codex'].startswith('$delegate ')


def test_dom_skip_and_include_follow_the_real_messageable_agents(tour_browser):
    """Skip appears for the multi-send pair only when Select/Message could not
    use two agents; once skipped, Include stays available even after a second
    agent arrives."""
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;localStorage.removeItem('oc-first-flight-exercise-v1');
      f.reset();
      currentAgents=[{name:'Alpha',program:'claude-code',running:true,category:'agent'}];
      availableSessions.clear();
      f.render();
      const button=f.el.querySelector('.flight-skip');
      const offeredOne=!button.hidden,titleOne=button.title;
      button.click();
      const skippedOne=[...f.state.skipped];
      currentAgents=[{name:'Alpha',program:'claude-code',running:true,category:'agent'},
        {name:'Beta',program:'codex-cli',running:true,category:'agent'}];
      availableSessions.set('Alpha',{});availableSessions.set('Beta',{});
      f.render();
      const two=OC.messageableCount(),offeredRestore=!button.hidden,
        restoreLabel=button.textContent,titleRestore=button.title;
      button.click();
      return {offeredOne,titleOne,skippedOne,two,offeredRestore,restoreLabel,
        titleRestore,restored:[...f.state.skipped]};
    })()""")
    assert result['offeredOne'] and result['offeredRestore'], result
    assert '08–09' in result['titleOne'], result
    assert {'delegate', 'mail-comet', 'select-recipients', 'send-selected',
            'exit-child', 'resume-child'} <= set(result['skippedOne']), result
    assert (result['two'], result['restoreLabel'], result['restored']) == (2, 'Include exercise', []), result
    assert '08–09' not in result['titleRestore'], result


def test_dom_node_size_points_at_the_view_choice_while_telemetry_hides_it(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(async()=>{
      const f=OrreryTour.firstFlight;f.reset();f.show();
      ['start','choose','talk','delegate','mail-comet','graph-views'].forEach(id=>f.mark(id));
      OC.setMiniView('telemetry');
      f.state.goTo('node-size');f.render();
      const closed=document.querySelector('.flight-target')&&document.querySelector('.flight-target').id;
      // The real sheet event, not a hand-made render, repaints the ring.
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
      await new Promise(resolve=>requestAnimationFrame(()=>setTimeout(resolve,0)));
      const telemetry=document.querySelector('.flight-target')&&document.querySelector('.flight-target').id;
      OC.setMiniView('network');
      const focus=document.querySelector('.flight-target')&&document.querySelector('.flight-target').id;
      OrreryRail.closeMiniAppearance?.();
      await new Promise(resolve=>requestAnimationFrame(()=>setTimeout(resolve,0)));
      const reopened=document.querySelector('.flight-target')&&document.querySelector('.flight-target').id;
      return {closed,telemetry,focus,reopened};
    })()""")
    assert result == {'closed': 'gooAnchor', 'telemetry': 'miniViewNetwork',
                      'focus': 'miniAppearance-nodeSize', 'reopened': 'gooAnchor'}, result


def test_dom_a_reload_keeps_waiting_for_the_delegated_child(tour_browser):
    import time
    client, evaluate = tour_browser
    armed = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;localStorage.removeItem('oc-first-flight-exercise-v1');
      f.reset();f.show();['start','choose','talk'].forEach(id=>f.mark(id));
      document.dispatchEvent(new CustomEvent('oc:prompt-submitted',
        {detail:{name:'AmberCurie',text:OrreryTour.DELEGATE_PROMPT}}));
      return JSON.parse(localStorage.getItem('oc-first-flight-exercise-v1'));
    })()""")
    assert armed['delegate']['parent'] == 'AmberCurie', armed
    # Restart forgets the wait along with the run.
    cleared = evaluate("""(()=>{document.querySelector('.flight-restart').click();
      return JSON.parse(localStorage.getItem('oc-first-flight-exercise-v1'));})()""")
    assert 'delegate' not in cleared, cleared
    evaluate("""(()=>{const f=OrreryTour.firstFlight;
      ['start','choose','talk'].forEach(id=>f.mark(id));
      document.dispatchEvent(new CustomEvent('oc:prompt-submitted',
        {detail:{name:'AmberCurie',text:OrreryTour.DELEGATE_PROMPT}}));})()""")
    client.call('Page.reload')
    for _ in range(100):
        if evaluate("document.readyState==='complete'&&Boolean(window.OrreryTour?.firstFlight?.state)"):
            break
        time.sleep(.1)
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight,at=f.state.current&&f.state.current.id;
      const saved=JSON.parse(localStorage.getItem('oc-first-flight-exercise-v1'));
      const created=Math.floor(Date.now()/1000);
      currentAgents.push({name:'AfterReloadChild',program:'claude-code',running:true,
        parent_agent:'AmberCurie',created});
      lineageParent.set('AfterReloadChild','AmberCurie');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const done=f.state.done.has('delegate'),after=f.state.current&&f.state.current.id;
      currentAgents=currentAgents.filter(agent=>agent.name!=='AfterReloadChild');
      lineageParent.delete('AfterReloadChild');
      localStorage.removeItem('oc-first-flight-exercise-v1');
      return {at,savedArm:!!saved.delegate,done,after};
    })()""")
    assert result == {'at': 'delegate', 'savedArm': True, 'done': True,
                      'after': 'mail-comet'}, result


def test_dom_focusing_a_running_child_does_not_complete_resume(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const f=OrreryTour.firstFlight;localStorage.removeItem('oc-first-flight-exercise-v1');
      f.reset();f.show();
      ['start','choose','talk','delegate','mail-comet','graph-views','node-size',
       'select-recipients','send-selected','mail'].forEach(id=>f.mark(id));
      f.state.goTo('exit-child');f.render();
      f.state.goTo('resume-child');f.render();
      currentAgents.push({name:'RunningChild',program:'claude-code',running:true});
      document.dispatchEvent(new CustomEvent('oc:focus-agent',{detail:{name:'RunningChild'}}));
      const afterFocus=f.state.done.has('resume-child');
      document.dispatchEvent(new CustomEvent('oc:agent-resume-accepted',{detail:{name:'RunningChild'}}));
      document.dispatchEvent(new CustomEvent('oc:focus-agent',{detail:{name:'RunningChild'}}));
      const afterAccepted=f.state.done.has('resume-child');
      currentAgents=currentAgents.filter(agent=>agent.name!=='RunningChild');
      localStorage.removeItem('oc-first-flight-exercise-v1');
      return {at:'resume-child',afterFocus,afterAccepted,exitDone:f.state.done.has('exit-child')};
    })()""")
    assert result == {'at': 'resume-child', 'afterFocus': False,
                      'afterAccepted': True, 'exitDone': False}, result


def test_dom_a_detached_tour_window_offers_no_skip(tour_browser):
    import time
    client, evaluate = tour_browser
    client.call('Page.navigate', url=evaluate.base + '/tour.html?tour=first-flight')
    for _ in range(100):
        if evaluate('Boolean(window.OrreryTour?.firstFlight?.solo)'):
            break
        time.sleep(.1)
    result = evaluate("""JSON.stringify({
      solo:OrreryTour.firstFlight.solo,
      hidden:OrreryTour.firstFlight.el.querySelector('.flight-skip').hidden,
      oc:typeof OC})""")
    assert json.loads(result) == {'solo': True, 'hidden': True, 'oc': 'undefined'}
