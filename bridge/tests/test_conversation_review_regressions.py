"""Review regressions against the real cockpit and an explicitly supplied CDP.

No browser is launched; no live dashboard, provider, terminal or credentials are
used. Run serially with ORRERY_CDP_URL=http://127.0.0.1:9250.
"""
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(os.environ.get("ORRERY_CONVERSATION_TEST_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT))
from page_reload import reload_page
from tools.theme_axis_browser_test import _WebSocket

CDP = os.environ.get("ORRERY_CDP_URL")


def wait_reading_layout(js, timeout=1):
    """Bound renderer completion; CDP transport latency is measured separately."""
    started=time.monotonic()
    result=js("""new Promise(resolve=>{
      const started=performance.now(),limit="""+str(timeout*1000)+""";
      const active=()=>[...document.querySelectorAll('.conversation-panel')].filter(p=>!p.hidden&&p.isConnected);
      const check=()=>{
        const panels=active(),pending=panels.some(p=>p.dataset.conversationLayout==='pending');
        if(!pending)return resolve({ok:true,wait:performance.now()-started,durations:panels.map(p=>Number(p.dataset.conversationLayoutMs||0))});
        if(performance.now()-started>=limit)return resolve({ok:false,wait:performance.now()-started});
        setTimeout(check,10);
      };
      requestAnimationFrame(()=>requestAnimationFrame(check));
    })""")
    if os.environ.get('ORRERY_LAYOUT_TIMINGS'):
        with Path(os.environ['ORRERY_LAYOUT_TIMINGS']).open('a') as output:
            output.write(json.dumps({'case':os.environ.get('PYTEST_CURRENT_TEST'),'result':result,'cdp_wall_ms':(time.monotonic()-started)*1000})+'\n')
    assert result['ok'], ('reading restoration exceeded 1s in renderer',result)
    assert result['wait']<timeout*1000, result
    assert all(value<timeout*1000 for value in result['durations']),result
    print('reading-layout-complete',result,'CDP-wall-ms',round((time.monotonic()-started)*1000,1))


@pytest.fixture
def cockpit(request):
    if not CDP:
        pytest.skip("set ORRERY_CDP_URL to an existing private/shared CDP browser")
    preference = getattr(request, 'param', False)
    requests = []
    demo_prefs = {'orrery.demo-mode.v1': '1', 'orrery.demo-mask-locations.v1': '1',
                  'orrery.demo-mask-words.v1': json.dumps(['Fixture Person'])}
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / "bridge"), **kwargs)
        def log_message(self, *_):
            pass
        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            requests.append(path)
            if path.startswith('/cockpit-assets/'):
                self.path = '/assets/' + path.rsplit('/', 1)[-1]
                return super().do_GET()
            if path.startswith('/telemetry/static/') and path.endswith('.js'):
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path.startswith(("/telemetry/", "/api/")):
                status, data = (200, {"agents": [], "prefs": {}})
                if path == '/telemetry/conversation' and callable(preference):
                    status, data = preference(parse_qs(url.query))
                if preference == 'reply-demo':
                    if path == '/telemetry/prefs':
                        data = {'rev': 1, 'prefs': demo_prefs}
                    if path == '/telemetry/identity':
                        data = {'users': ['fixture-user'], 'hosts': ['fixture-host']}
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                super().do_GET()
        def do_POST(self):
            if not hasattr(preference, 'upload') or not self.path.endswith(('/prompt-attachment','/terminal/image','/terminal/file')):
                # A test may serve its own POST route on the base class.
                route = getattr(super(), 'do_POST', None)
                return route() if route else self.send_error(404)
            size = int(self.headers['Content-Length'])
            body = self.rfile.read(size)
            if len(body) != size:
                return
            status, data = preference.upload(self.path, json.loads(body))
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())
        def do_PUT(self):
            output = {'prefs': {}}
            if preference == 'reply-demo':
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                demo_prefs.update(payload.get('set', {}))
                output = {'rev': 1, 'prefs': demo_prefs}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(output).encode())
    class AssetServer(ThreadingHTTPServer):
        # The cockpit loads scripts, styles and fonts concurrently.
        request_queue_size = 32

    server = AssetServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    tab = json.load(urllib.request.urlopen(urllib.request.Request(CDP + "/json/new?about:blank", method="PUT")))
    client = _WebSocket(tab["webSocketDebuggerUrl"])
    client.call("Page.enable")
    client.call("Runtime.enable")
    client.call("Emulation.setFocusEmulationEnabled", enabled=True)
    client.call("Network.enable")
    client.call("Network.setCacheDisabled", cacheDisabled=True)
    mobile = preference is True
    client.call("Emulation.setDeviceMetricsOverride", width=390 if mobile else 1600, height=844 if mobile else 1000, deviceScaleFactor=1, mobile=mobile)
    bootstrap = "localStorage.clear();localStorage.setItem('oc-first-flight-v1',JSON.stringify({seen:true,open:false}));"
    # A Reader test opens the Reader itself, so an agent starts on its terminal here.
    # 'shipped-default' leaves the setting alone and shows what a new user sees.
    if preference != 'shipped-default':
        bootstrap += "localStorage.setItem('oc-term-default-view','terminal');"
    if preference == 'disabled':
        bootstrap += "localStorage.setItem('oc-term-conversation-enabled','0');"
    if preference == 'reply-demo':
        bootstrap += f"Object.entries({json.dumps(demo_prefs)}).forEach(([k,v])=>localStorage.setItem(k,v));"
    # Also runs in iframes (the PDF preview), which share this storage: clear it from the top page only.
    bootstrap = "if(window===window.top){" + bootstrap + "}"
    storage_bootstrap = client.call("Page.addScriptToEvaluateOnNewDocument", source=bootstrap)
    def js(expression):
        result = client.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        assert not result.get("exceptionDetails"), result.get("exceptionDetails")
        return result.get("result", {}).get("value")
    def wait(expression):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                if js(expression):
                    return
            except RuntimeError as error:  # a reload is still replacing the page
                if 'Inspected target navigated or closed' not in str(error):
                    raise
            time.sleep(.03)
        raise AssertionError(expression)
    def press(selector='#promptSend'):
        x,y=js(f"""(async()=>{{const b=document.querySelector({json.dumps(selector)});
          b.scrollIntoView({{block:'nearest',behavior:'instant'}});
          await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))));
          const r=b.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}})()""")
        assert js(f"!!document.elementFromPoint({x},{y})?.closest({json.dumps(selector)})"),selector
        for event in ('mousePressed','mouseReleased'):
            client.call('Input.dispatchMouseEvent',type=event,x=x,y=y,button='left',clickCount=1)
    js.press = press
    # Tests with their own fetch routes can serve upload requests from the same routes.
    def route_uploads():
        js("""window.XMLHttpRequest=class{
          upload={};headers={};
          open(method,url){this.method=method;this.url=url}
          setRequestHeader(k,v){this.headers[k]=v}
          abort(){this.onabort()}
          async send(body){
            try{
              const response=await fetch(this.url,{method:this.method,headers:this.headers,body});
              this.status=response.status;this.responseText=await response.text();
            }catch{this.onerror();return}
            this.onload();
          }
        };void 0""")
    js.route_uploads = route_uploads
    js.storage_bootstrap = storage_bootstrap["identifier"]
    try:
        client.call("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/cockpit.html")
        wait("document.readyState!=='loading'&&typeof conversationView!=='undefined'&&typeof createPane==='function'")
        # HTTP-only fixture: keep a generated paste/Enter on the same socket.
        # Explicit connection-loss regressions still replace socket themselves.
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
        def enable(*, claimed=False, mode="cursor", count=80, text_size=120):
            js("conversationEnabled.checked=true;conversationEnabled.dispatchEvent(new Event('change'))")
            wait("typeof OrreryConversationSource!=='undefined'&&typeof OrreryConversation!=='undefined'")
            js("""window.packets=[];window.send=p=>{packets.push(p);
              if(p.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'}));
              return true};
              currentAgents=[{name:'ReviewFixture',program:'codex',provider:'openai',history_binding:'bound',transcript_path:'/fixture/one.jsonl'}];
              createPane('ReviewFixture',{paneId:'%901',windowId:'@901',width:80,height:20,alternateOn:true,mouseTracking:false});
              setActive('%901');window.pageNumber=0;
            """)
            if claimed:
                js("claimedSessions.add('ReviewFixture')")
            js(f"""OrreryConversationSource.Source.prototype.read=async()=>{{
              const n=++pageNumber;
              return {{ok:true,agent:'ReviewFixture',mode:{json.dumps(mode)},events:Array.from({{length:{count}}},(_,i)=>({{
                id:String(n*1000+i),kind:'text',role:'assistant',text:'x'.repeat({text_size}),
                cursor_before:'file:'+String(n*1000+i),cursor_after:'file:'+String(n*1000+i+1)
              }})),before:'file:'+String(n*1000),after:'file:'+String(n*1000+{count}),has_older:true,has_newer:false}};
            }};""")
            time.sleep(.12)
            js("packets.length=0;conversationView.open()")
            wait("document.querySelectorAll('.conversation-event').length>0")
        yield js, wait, client, requests, enable
    finally:
        urllib.request.urlopen(CDP + "/json/close/" + tab["id"]).close()
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize('cockpit', ['disabled'], indirect=True)
def test_disabled_does_not_fetch_conversation_assets(cockpit):
    js, wait, client, requests, enable = cockpit
    assert js("localStorage.getItem('oc-term-conversation-enabled')") == '0'
    assert js('conversationEnabled.checked') is False
    js('conversationView.open()')
    assert not [path for path in requests if path.startswith("/conversation_")]


@pytest.mark.parametrize('width', [1600, 390])
def test_load_earlier_keeps_same_character_after_layout(cockpit, width):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=1000,
                deviceScaleFactor=1, mobile=False)
    enable(count=1)
    js(r"""conversationView.close();
      window.initialRows=Array.from({length:80},(_,i)=>({id:'row-'+i,kind:'text',role:'assistant',
        text:'Reader fixture paragraph '+(i+1)+'.\n\nThis text stays in the same position when a notice appears or disappears. Earlier messages can still be loaded.',
        cursor_before:'file:'+i,cursor_after:'file:'+(i+1)}));
      OrreryConversationSource.Source.prototype.read=async(name,options)=>({events:options.after?[]:initialRows,
        mode:'cursor',before:'first',after:'last',has_older:true});
      conversationView.open();""")
    wait("document.querySelectorAll('.conversation-event').length===80")
    wait_reading_layout(js)
    js("""window.readScroll=document.querySelector('.conversation-scroll');
      window.readCharacter=document.createRange();
      const node=document.createTreeWalker(document.querySelector('[data-event-id=row-0] .conversation-text'),NodeFilter.SHOW_TEXT).nextNode();
      readCharacter.setStart(node,11);readCharacter.setEnd(node,12);
      window.characterTop=()=>readCharacter.getBoundingClientRect().top-readScroll.getBoundingClientRect().top;
      readScroll.dispatchEvent(new WheelEvent('wheel'));readScroll.scrollTop=0;
      readScroll.dispatchEvent(new Event('scroll'));""")
    wait_reading_layout(js)
    before = js('characterTop()')
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
      events:Array.from({length:40},(_,i)=>({id:'older-'+i,kind:'text',role:'assistant',text:'Earlier generated message '+i})),
      mode:'cursor',before:'older-start',after:'older-end',has_older:true});""")
    button = js("""(()=>{const r=document.querySelector('.conversation-older').getBoundingClientRect();
      return {x:r.x+r.width/2,y:r.y+r.height/2}})()""")
    for event_type in ['mousePressed', 'mouseReleased']:
        client.call('Input.dispatchMouseEvent', type=event_type, **button,
                    button='left', clickCount=1)
    wait("document.querySelectorAll('.conversation-event').length===120")
    immediate = js('characterTop()')
    wait_reading_layout(js)
    settled = js('characterTop()')
    print('Load earlier same character:', width, before, immediate, settled)
    assert abs(immediate-before) <= 1, (before, immediate)
    assert abs(settled-before) <= 1, (before, settled)


def test_reader_keys_and_automatic_fit_do_not_focus_or_type_into_terminal(cockpit):
    js, wait, client, requests, enable = cockpit
    enable()
    js("document.querySelector('.conversation-scroll').focus();packets.length=0")
    for key, code, modifiers in [("ArrowDown", 40, 4), ("ArrowUp", 38, 0), ("PageDown", 34, 0)]:
        client.call("Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code, modifiers=modifiers)
        client.call("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code, modifiers=0)
    js("focusTerminalPreservingScroll(panes.get('%901'));queueStageFit('%901')")
    time.sleep(.1)
    assert js("Boolean(document.activeElement.closest('.conversation-panel'))")
    assert js("packets.filter(p=>['input','codex-page'].includes(p.type))") == []


def test_follow_grid_is_not_resized_by_open_close_or_disable(cockpit):
    js, wait, client, requests, enable = cockpit
    enable()
    time.sleep(.1)
    assert js("packets.filter(p=>p.type==='resize')") == []
    js("packets.length=0;conversationView.close()")
    time.sleep(.1)
    assert js("packets.filter(p=>p.type==='resize')") == []
    js("conversationView.open()")
    wait("document.querySelectorAll('.conversation-event').length>0")
    js("packets.length=0;conversationEnabled.checked=false;conversationEnabled.dispatchEvent(new Event('change'))")
    time.sleep(.1)
    assert js("packets.filter(p=>p.type==='resize')") == []


def test_same_name_provider_and_binding_changes_clear_previous_records(cockpit):
    js, wait, client, requests, enable = cockpit
    enable()
    js("OrreryConversationSource.Source.prototype.read=()=>new Promise(()=>{});currentAgents[0].transcript_path='/fixture/two.jsonl';document.dispatchEvent(new Event('oc:agents'))")
    assert js("document.querySelectorAll('.conversation-event').length") == 0
    js("currentAgents[0].program='claude-code';document.dispatchEvent(new Event('oc:agents'))")
    assert js("document.querySelectorAll('.conversation-event').length") == 0
    assert js("document.querySelector('.conversation-panel').getAttribute('aria-label').includes('ReviewFixture')")


def retry_backend(query):
    if 'after' in query or 'before' in query:
        return 413, {'ok': False, 'error': 'record_too_large'}
    return 200, {
        'ok': True, 'agent': query['agent'][0], 'mode': 'cursor', 'after': 'latest',
        'events': [{'id': 'recovered', 'kind': 'text', 'role': 'assistant', 'text': 'Latest readable message'}],
    }


@pytest.mark.parametrize('cockpit', [retry_backend], indirect=True)
def test_retry_reads_latest_http_page_without_the_failed_cursor(cockpit):
    js, wait, _, _, enable = cockpit
    stable_roster(js)
    wait("typeof OrreryConversationSource!=='undefined'")
    js('window.originalRead=OrreryConversationSource.Source.prototype.read')
    enable(count=1)
    js('OrreryConversationSource.Source.prototype.read=originalRead;conversationView.refresh()')
    wait("!document.querySelector('.conversation-retry').hidden")
    assert js("document.querySelector('.conversation-status-label').textContent") == 'Read failed'
    assert js("document.querySelector('[data-event-id=\"1000\"]')!==null")
    js("document.querySelector('.conversation-retry').click()")
    wait("document.querySelector('[data-event-id=recovered]')!==null")
    assert js("document.querySelectorAll('.conversation-event').length") == 1
    assert js("document.querySelector('.conversation-retry').hidden")


def test_fresh_is_a_bounded_snapshot_and_legacy_retention_has_a_byte_cap(cockpit):
    js, wait, client, requests, enable = cockpit
    enable(mode="fresh_tail", count=200)
    for _ in range(5):
        js("conversationView.refresh()")
        time.sleep(.03)
    assert js("document.querySelectorAll('.conversation-event').length") <= 200
    js("conversationView.close()")
    js("""OrreryConversationSource.Source.prototype.read=async()=>{
      const n=++pageNumber;return {ok:true,agent:'ReviewFixture',mode:'cursor',
      events:Array.from({length:80},(_,i)=>({id:String(n*1000+i),kind:'text',role:'assistant',text:'x'.repeat(40000),
        cursor_before:'file:'+String(n*1000+i),cursor_after:'file:'+String(n*1000+i+1)})),
      before:'file:'+String(n*1000),after:'file:'+String(n*1000+80),has_older:true,has_newer:false};};
      conversationView.open();""")
    wait("document.querySelectorAll('.conversation-event').length>0")
    for _ in range(4):
        js("document.querySelector('.conversation-scroll').scrollTop=1e9;conversationView.refresh()")
        time.sleep(.03)
    assert js("document.querySelectorAll('.conversation-event').length") <= 400
    assert js("[...document.querySelectorAll('.conversation-text')].reduce((n,e)=>n+new TextEncoder().encode(e.textContent).length,0)") <= 2*1024*1024


def test_legacy_limit_pauses_updates_while_reading_and_latest_reloads(cockpit):
    js, wait, client, requests, enable = cockpit
    enable(mode="cursor", count=200)
    # Fill the 800-event window with 200-event pages read at the bottom.
    for n in range(2, 5):
        js("document.querySelector('.conversation-scroll').scrollTop=1e9;conversationView.refresh()")
        wait("document.querySelectorAll('.conversation-event').length===" + str(n * 200))
    # A person scrolls up: the wheel ends the restore that is still pending.
    js("""(()=>{const s=document.querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));
      s.scrollTop=110;s.dispatchEvent(new Event('scroll'));conversationView.refresh()})()""")
    wait("document.querySelector('.conversation-latest').getAttribute('aria-label').includes('resume')")
    assert js("document.querySelectorAll('.conversation-event').length") == 800
    assert js("document.querySelector('.conversation-scroll').scrollTop") == 110
    js("document.querySelector('.conversation-latest').click()")
    wait("document.querySelectorAll('.conversation-event').length===200")
    assert not js("document.querySelector('.conversation-latest').getAttribute('aria-label').includes('resume')")


@pytest.mark.parametrize('gap', [0, 20, 45])
def test_following_the_newest_reply_survives_growth_while_a_layout_is_pending(cockpit, gap):
    # Growth after the Reader pinned the tail must not be read as a person's new position.
    js, wait, client, requests, enable = cockpit
    enable(mode='cursor', count=80, text_size=400)
    js("""window.followed=document.querySelector('.conversation-scroll');followed.scrollTop=1e9;
      followed.dispatchEvent(new Event('scroll'))""")
    time.sleep(.4)
    left = js("""(async()=>{const row=[...followed.querySelectorAll('.conversation-event')].at(-1);
      const grow=height=>{const part=document.createElement('div');part.style.height=height+'px';row.append(part);};
      const sleep=ms=>new Promise(done=>setTimeout(done,ms)),frame=()=>new Promise(requestAnimationFrame);
      for(let i=0;i<6;i++){grow(120);await frame();followed.scrollTop=followed.scrollHeight;grow(400);await sleep(""" + str(gap) + """);}
      await sleep(500);return followed.scrollHeight-followed.clientHeight-followed.scrollTop})()""")
    assert left < 45, left


def test_auto_reload_after_history_change_resets_retention_accounting(cockpit):
 js,wait,client,requests,enable=cockpit
 enable(mode='cursor',count=80,text_size=40000)
 before=js("document.querySelectorAll('.conversation-event').length")
 js("""window.changedOnce=false;OrreryConversationSource.Source.prototype.read=async()=>{
   if(!changedOnce){changedOnce=true;const e=new Error('changed');e.code='history_changed';throw e}
   return {mode:'cursor',events:[{id:'retry',kind:'text',role:'assistant',text:'x'.repeat(40000),cursor_before:'file:0',cursor_after:'file:1'}],before:'file:0',after:'file:1',has_older:false};
 };conversationView.refresh();""")
 wait("document.querySelectorAll('.conversation-event').length===0")
 assert js("document.querySelector('.conversation-retry').hidden")
 cleared=js("document.querySelectorAll('.conversation-event').length")
 wait("document.querySelector('[data-event-id=retry]')!==null")
 loaded=js("document.querySelectorAll('.conversation-event').length")
 print(json.dumps(dict(before_error=before,after_error=cleared,after_successful_retry=loaded,status=js("document.querySelector('.conversation-toolbar .conversation-status').textContent"))))
 assert loaded==1


def test_recorded_chips_open_inert_split_preview_without_resizing(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(mode='cursor',count=2)
    js("""window.previewRequests=[];OrreryConversationSource.Source.prototype.reference=async(ref,options)=>{
      previewRequests.push({ref,reveal:!!options.reveal});return {ok:true,kind:'text',text:'<img src=https://example.test/never>\\ncurrent file'};};
      OrreryConversationSource.Source.prototype.read=async()=>({mode:'cursor',events:[{id:'artifacts',kind:'tool',role:'assistant',text:'functions.exec',
        references:[{id:'A'.repeat(32),label:'sample.txt',kind:'file'}],diff:'--- a/sample.txt\\n+++ b/sample.txt\\n@@\\n-old\\n+new',
        diff_status:'Recorded edit request · outcome unconfirmed'}],before:'file:0',after:'file:1',has_older:false});
      conversationView.close();conversationView.open();packets.length=0;""")
    wait("document.querySelector('.conversation-file')!==null")
    js("document.querySelector('.conversation-file').click()")
    wait("document.querySelector('.conversation-preview-text')!==null")
    assert js("document.querySelector('.screen').classList.contains('conversation-full')")
    assert js("document.querySelector('.conversation-preview-text').textContent.startsWith('<img')")
    assert js("document.querySelectorAll('.conversation-preview-content img').length")==0
    assert js("previewRequests")==[dict(ref='A'*32,reveal=False)]
    assert js("document.querySelectorAll('.conversation-diff-add').length")==1
    assert js("document.querySelector('.conversation-diff-summary').textContent").endswith('unconfirmed')
    js("document.querySelector('.conversation-reveal').click()")
    wait("previewRequests.length===2")
    assert js("previewRequests[1].reveal")
    js("document.querySelector('.conversation-preview-close').click();document.querySelector('.conversation-expand').click();conversationView.close()")
    assert not js("packets.some(p=>p.type==='resize'||p.type==='input')")


def test_preview_request_cancels_and_cannot_restore_after_close(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(count=1)
    js("""window.previewSignal=null;window.finishPreview=null;
      OrreryConversationSource.Source.prototype.reference=(ref,options)=>{previewSignal=options.signal;return new Promise(resolve=>finishPreview=resolve)};
      OrreryConversationSource.Source.prototype.read=async()=>({events:[{id:'ref',kind:'tool',role:'assistant',text:'view_image',references:[{id:'B'.repeat(32),label:'plot.png',kind:'image'}]}],has_older:false});
      conversationView.close();conversationView.open();""")
    wait("document.querySelector('.conversation-file')!==null")
    js("document.querySelector('.conversation-file').click();conversationView.close()")
    assert js("previewSignal.aborted")
    js("finishPreview({kind:'text',text:'STALE_CONTENT'})")
    time.sleep(.1)
    assert js("document.querySelector('.conversation-preview').hidden")
    assert not js("document.querySelector('.conversation-panel').textContent.includes('STALE_CONTENT')")


@pytest.mark.parametrize('change', ['rewrite', 'window-drop'])
def test_snapshot_change_keeps_open_preview(cockpit, change):
    js, wait, _, _, enable = cockpit
    enable(count=1)
    js("""window.previewRows=Array.from({length:200},(_,i)=>({
        id:'snapshot-'+i,kind:'text',role:'assistant',text:'Snapshot row '+i
      }));
      previewRows.at(-1).references=[{id:'A'.repeat(32),label:'sample.txt',kind:'file'}];
      OrreryConversationSource.Source.prototype.read=async()=>({
        mode:'fresh_tail',events:previewRows.slice(-200),has_older:false
      });
      OrreryConversationSource.Source.prototype.reference=async()=>({ok:true,kind:'text',text:'Generated preview'});
      conversationView.close();conversationView.open();""")
    wait("!!document.querySelector('.conversation-file')")
    js("document.querySelector('.conversation-file').click()")
    wait("document.querySelector('.conversation-preview-text')?.textContent==='Generated preview'")
    js("window.openPreviewText=document.querySelector('.conversation-preview-text')")
    first = "document.querySelector('[data-event-id=snapshot-0]')"
    if change == 'rewrite':
        js("previewRows[0]={...previewRows[0],text:'Rewritten snapshot row'};conversationView.refresh()")
        wait(first + "?.textContent.includes('Rewritten snapshot row')")
    else:
        js("""previewRows.push({id:'snapshot-200',kind:'text',role:'assistant',text:'New snapshot row'});
          conversationView.refresh()""")
        wait("!!document.querySelector('[data-event-id=snapshot-200]')")
        assert not js(first)
    assert not js("document.querySelector('.conversation-preview').hidden")
    assert js("document.querySelector('.conversation-preview-text')===openPreviewText")


@pytest.mark.parametrize('cockpit',[False,True],indirect=True,ids=['desktop','phone'])
def test_full_history_keeps_original_composer_usable_and_guarded(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(claimed=True,count=6)
    js("document.querySelector('.conversation-expand').click();packets.length=0")
    hit=js("""(()=>{const input=document.getElementById('promptInput'),r=input.getBoundingClientRect();
      const panel=document.querySelector('.conversation-panel').getBoundingClientRect();
      return {visible:r.width>50&&r.left>=0&&r.right<=(visualViewport?.width||innerWidth)&&r.bottom<=(visualViewport?.height||innerHeight),
        hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===input,
        separate:panel.bottom<=document.querySelector('.promptbar').getBoundingClientRect().top+1,
        count:document.querySelectorAll('#promptInput').length};})()""")
    assert hit==dict(visible=True,hit=True,separate=True,count=1)
    # Reading/selection keys remain inert. Only the existing composer's
    # explicit send path may write to the selected pane.
    js("document.querySelector('.conversation-scroll').focus()")
    client.call('Input.dispatchKeyEvent',type='keyDown',key='Enter',windowsVirtualKeyCode=13)
    client.call('Input.dispatchKeyEvent',type='keyUp',key='Enter',windowsVirtualKeyCode=13)
    assert not js("packets.some(p=>p.type==='input')")
    js("promptInput.focus();promptInput.value='/logout';promptInput.dispatchEvent(new Event('input'));promptSend.click()")
    assert js("!sendGuard.hidden")
    assert not js("packets.some(p=>p.type==='input')")
    # IME confirmation must not submit; Shift+Enter remains a newline.
    js("sendGuardCancel.click();promptInput.value='fixture prompt';promptInput.focus();promptInput.dispatchEvent(new CompositionEvent('compositionstart'))")
    client.call('Input.dispatchKeyEvent',type='keyDown',key='Enter',windowsVirtualKeyCode=13)
    assert not js("packets.some(p=>p.type==='input')")
    js("promptInput.dispatchEvent(new CompositionEvent('compositionend'))")
    time.sleep(.1)
    client.call('Input.dispatchKeyEvent',type='keyDown',key='Enter',windowsVirtualKeyCode=13,modifiers=8)
    assert not js("packets.some(p=>p.type==='input')")
    js("promptInput.value='fixture prompt';promptInput.dispatchEvent(new Event('input'));promptSend.click()")
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>[p.paneId,p.data])")==[['%901','fixture prompt']]
    assert js("document.querySelector('.screen').classList.contains('conversation-full')")
    assert not js("packets.some(p=>p.type==='resize')")
    assert js("promptInput.value")==''
    assert js("""(()=>{const r=document.querySelector('.conversation-panel').getBoundingClientRect(),v=visualViewport;
      return r.height>200&&r.top>=v.offsetTop&&r.bottom<=v.offsetTop+v.height-80;})()""")
    if js('visualViewport.width<600'):
        client.call('Emulation.setDeviceMetricsOverride',width=390,height=600,deviceScaleFactor=1,mobile=True)
        wait("document.querySelector('.screen').style.getPropertyValue('--conversation-viewport-height')==='600px'")
        assert js("""(()=>{const p=document.querySelector('.conversation-panel').getBoundingClientRect(),r=promptInput.getBoundingClientRect();
          return p.top>=0&&p.height>150&&r.bottom<=visualViewport.height;})()""")


@pytest.mark.parametrize('cockpit',[False,True],indirect=True,ids=['desktop','phone'])
def test_header_and_history_use_one_control_style_and_settings_keep_actions(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(claimed=True,count=3)
    assert js("[...document.querySelectorAll('.scr-head button')].filter(e=>!e.hidden&&getComputedStyle(e).display!=='none').map(e=>e.id||(e.matches('.conversation-find-open')?'find':e.matches('.conversation-expand')&&'expand'))")==['find','conversationToggle','expand','panePopout']
    assert js("claimToggle.closest('#settingsPopover')!==null&&ghosttyAction.closest('#settingsPopover')!==null")
    assert not js("claimToggle.hidden||ghosttyAction.hidden")
    # Dialog remains a keyboard destination when a fit/poll occurs.
    js("paintClaimToggle(panes.get('%901').meta);document.querySelector('#settingsPopover').showPopover();"
       "document.querySelector('.settings-rail-item[data-block=\"terminal\"]')?.click();claimToggle.focus();packets.length=0")
    assert js('document.activeElement===claimToggle')
    client.call('Input.dispatchKeyEvent',type='keyDown',key=' ',code='Space',text=' ',windowsVirtualKeyCode=32)
    client.call('Input.dispatchKeyEvent',type='keyUp',key=' ',code='Space',windowsVirtualKeyCode=32)
    wait("claimToggle.getAttribute('aria-pressed')==='false'")
    js("focusTerminalPreservingScroll(panes.get('%901'))")
    assert js("document.activeElement===claimToggle")
    assert js("packets.filter(p=>p.type==='release')")==[dict(type='release',paneId='%901')]
    assert not js("packets.some(p=>p.type==='input')")
    js("""window.settingsOpens=[];window.settingsFetch=window.fetch;
      window.fetch=async(url,options)=>url==='/telemetry/open-ghostty'?
        (settingsOpens.push({url,body:JSON.parse(options.body)}),{ok:true,json:async()=>({ok:true,already:true})}):settingsFetch(url,options);
      ghosttyAction.click();""")
    wait("settingsOpens.length===1&&!ghosttyAction.disabled")
    assert js('settingsOpens')==[dict(url='/telemetry/open-ghostty',body=dict(session='ReviewFixture'))]
    js('window.fetch=settingsFetch')
    js("document.querySelector('#settingsPopover').hidePopover()")
    for theme in ['dark','light']:
        js("document.documentElement.setAttribute('data-color-theme',"+json.dumps(theme)+")")
        styles=js("""(()=>{const selectors=['#conversationToggle','#panePopout','.conversation-expand','.conversation-latest'];
          return selectors.map(selector=>{const s=getComputedStyle(document.querySelector(selector));return {
            padding:s.padding,borderRadius:s.borderRadius,font:s.font,height:s.height,borderWidth:s.borderWidth};});})()""")
        assert all(style==styles[0] for style in styles)
    js("document.querySelector('.conversation-expand').focus()")
    assert js("(()=>{const s=getComputedStyle(document.activeElement);return s.outlineStyle!=='none'||s.boxShadow!=='none'})()")


@pytest.mark.parametrize('cockpit',[False,True],indirect=True,ids=['desktop','phone'])
def test_pane_status_is_noninteractive_text_separate_from_buttons(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(count=2)
    for active,label in [(True,'active'),(False,'live')]:
        js('paintHead({...panes.get("%901").meta,active:'+json.dumps(active)+'});window.statusLogo=scrName.closest(".pane-heading").querySelector(".pane-avatar")')
        assert js("statusLogo.getAttribute('role')")=='img'
        assert js("statusLogo.getAttribute('aria-label')").endswith(label)
        assert js('statusLogo.title')==js("statusLogo.getAttribute('aria-label')")
        assert js("!statusLogo.closest('button')&&!statusLogo.classList.contains('cockpit-control')&&statusLogo.tabIndex===-1")
        assert js("getComputedStyle(statusLogo).cursor") in ['auto','default']
        assert js('scrBadge.getBoundingClientRect().width')==0
        js("document.querySelector('.conversation-scroll').focus();statusLogo.focus()")
        assert not js('document.activeElement===statusLogo')
    for action,label in [('paintPendingSession("ReviewFixture")','connecting'),('resetHead()','offline')]:
        js(action)
        state=js("""(()=>{const e=scrBadge,s=getComputedStyle(e);return {
          role:e.getAttribute('role'),atomic:e.getAttribute('aria-atomic'),label:e.getAttribute('aria-label'),text:e.textContent,
          buttonClass:e.classList.contains('cockpit-control'),border:s.borderTopWidth,background:s.backgroundColor,cursor:s.cursor,tabIndex:e.tabIndex,
          visible:e.getBoundingClientRect().width>0,leftOfAction:e.getBoundingClientRect().right<document.getElementById('conversationToggle').getBoundingClientRect().left,
          nextToIdentity:scrName.closest('.pane-heading').nextElementSibling===e};})()""")
        assert state==dict(role='status',atomic='true',label=label,text=label,buttonClass=False,border='0px',background='rgba(0, 0, 0, 0)',cursor='default',tabIndex=-1,visible=True,leftOfAction=True,nextToIdentity=True)
        before=js("getComputedStyle(scrBadge).color+getComputedStyle(scrBadge).backgroundColor+getComputedStyle(scrBadge).borderTopWidth")
        rect=js("(()=>{const r=scrBadge.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
        client.call('Input.dispatchMouseEvent',type='mouseMoved',**rect)
        assert js("getComputedStyle(scrBadge).color+getComputedStyle(scrBadge).backgroundColor+getComputedStyle(scrBadge).borderTopWidth")==before
        js("document.querySelector('.conversation-scroll').focus();scrBadge.focus()")
        assert not js('document.activeElement===scrBadge')


def test_provider_labels_snapshot_rewrite_and_native_binding_changes_clear(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(mode='snapshot',count=1)
    js("""OrreryConversationSource.Source.prototype.read=async()=>({ok:true,agent:'ReviewFixture',provider:'hermes',mode:'snapshot',events:[{id:'same',kind:'text',role:'assistant',text:'first'}],after:'snapshot',notice:'Active segment'});conversationView.refresh()""")
    wait("document.querySelector('.conversation-text').textContent==='first'")
    assert js("document.querySelector('.conversation-speaker-name').textContent")== 'ReviewFixture'
    assert '(Hermes)' in js("document.querySelector('.conversation-role').ariaLabel")
    js("""OrreryConversationSource.Source.prototype.read=async()=>({ok:true,agent:'ReviewFixture',provider:'hermes',mode:'snapshot',events:[{id:'same',kind:'text',role:'assistant',text:'rewritten'}],after:'snapshot'});conversationView.refresh()""")
    wait("document.querySelector('.conversation-text').textContent==='rewritten'")
    js("OrreryConversationSource.Source.prototype.read=()=>new Promise(()=>{});currentAgents[0].history_session_id='changed';document.dispatchEvent(new Event('oc:agents'))")
    assert js("document.querySelectorAll('.conversation-event').length")==0
    for program,label in [('claude-code','Claude'),('dsh','dsh')]:
        js("OrreryConversationSource.Source.prototype.read=async()=>({events:[{id:'x',kind:'text',role:'assistant',text:'visible'}]});currentAgents[0].program="+json.dumps(program)+";document.dispatchEvent(new Event('oc:agents'))")
        wait("document.querySelector('.conversation-event')!==null")
        assert js("document.querySelector('.conversation-speaker-name').textContent")=='ReviewFixture'
        assert '('+label+')' in js("document.querySelector('.conversation-role').ariaLabel")
        js("OrreryConversationSource.Source.prototype.read=()=>new Promise(()=>{});currentAgents[0].history_session_id=String(Date.now());document.dispatchEvent(new Event('oc:agents'))")
        assert js("document.querySelectorAll('.conversation-event').length")==0


@pytest.mark.parametrize('changed', ['history_session_id', 'transcript_path', 'created'])
def test_claude_work_and_record_nodes_survive_receipt_refresh(cockpit, changed):
    from test_reader_live_text import frame, write_frame
    js,wait,_,_,enable=cockpit
    stable_roster(js);enable(count=1)
    js("""conversationView.close();
      Object.assign(currentAgents[0],{program:'claude-code',provider:'anthropic',running:true,act_state:'work',
        history_session_id:'fixture-native',history_receipt_ts:'first',created:100});
      window.calls=[];
      OrreryConversationSource.Source.prototype.read=async(name,{after=null}={})=>{
        calls.push(after);
        return {provider:'claude',mode:'cursor',events:after?[]:[
          {id:'earlier',role:'assistant',kind:'text',text:'Earlier reply in the record.'}],after:'tail'};
      };
      conversationView.open();
    """)
    wait("Boolean(document.querySelector('[data-event-id=earlier]'))")
    write_frame(js,frame('claude-code','The original labels are readable.'),snapshot=True)
    write_frame(js,frame('claude-code','The original labels are readable. The export is sharp.'))
    js("""window.oldMessage=document.querySelector('[data-event-id=earlier]');
      window.liveMessage=document.querySelector('.conversation-live');
      window.receiptLiveID=readerActivity.current(panes.get('%901')).reader_live_text?.id;
      currentAgents[0].history_receipt_ts='refreshed';document.dispatchEvent(new Event('oc:agents'));
      conversationView.refresh();
    """)
    assert js("""oldMessage.isConnected&&liveMessage?.isConnected&&receiptLiveID&&
      readerActivity.current(panes.get('%901')).reader_live_text?.id===receiptLiveID""")
    assert js("calls[0]===null&&calls.slice(1).every(cursor=>cursor==='tail')")
    js("OrreryConversationSource.Source.prototype.read=()=>new Promise(()=>{});"
       f"currentAgents[0][{json.dumps(changed)}]='changed';document.dispatchEvent(new Event('oc:agents'))")
    assert js("!oldMessage.isConnected && !liveMessage.isConnected")


def test_stale_removes_previous_body_and_explains_previous_conversation(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(count=2)
    js("OrreryConversationSource.Source.prototype.read=async()=>{const e=new Error('Previous conversation · fixture reason');e.code='history_stale';throw e};conversationView.refresh()")
    wait("document.querySelectorAll('.conversation-event').length===0")
    assert js("document.querySelector('.conversation-empty').textContent.includes('Previous conversation')")
    assert js("document.querySelector('.conversation-toolbar .conversation-status').textContent.includes('fixture reason')")


@pytest.mark.parametrize('count',[2,4],ids=['two-split','four-split'])
def test_split_history_is_per_cell_and_focus_keeps_existing_prompt_route(cockpit,count):
    js,wait,client,requests,enable=cockpit
    client.call('Emulation.setFocusEmulationEnabled',enabled=True)
    enable(claimed=True,count=3);js("document.querySelector('.conversation-expand').click();conversationView.close()")
    assert not js("document.querySelector('.screen').classList.contains('conversation-full')")
    names=['ReviewFixture']+[f'ReviewCell{i}' for i in range(1,count)]
    js("""window.splitNames="""+json.dumps(names)+""";
      for(let i=1;i<splitNames.length;i++){
        const name=splitNames[i];currentAgents.push({name,program:'codex',history_binding:'bound'});
        createPane(name,{paneId:'%'+String(901+i),windowId:'@'+String(901+i),width:80,height:20,alternateOn:true,mouseTracking:false});
        claimedSessions.add(name);
      }
      OrreryConversationSource.Source.prototype.read=async(name)=>({agent:name,provider:'codex',mode:'cursor',events:[
        {id:'one',kind:'text',role:'assistant',text:'History for '+name},
        {id:'file',kind:'tool',role:'assistant',text:'Read',references:[{id:'B'.repeat(32),label:'example.txt',kind:'file'}]}
      ],has_older:false});
      OrreryConversationSource.Source.prototype.reference=async()=>({kind:'text',text:'Generated preview'});
      replaceSplitSessions(splitNames);splitVisible=true;focusSplitSession(splitNames[0]);
    """)
    wait(f"document.querySelectorAll('.split-cell').length==={count}")
    wait("stageFitFrame===null")
    time.sleep(.15)
    assert js("document.querySelectorAll('.split-cell .split-history-toggle').length")==count
    js("window.splitBefore=[...document.querySelectorAll('.split-cell .termhost.on')].map(e=>({w:e.clientWidth,h:e.clientHeight}));packets.length=0;document.querySelector('.split-cell .split-history-toggle').click()")
    wait("document.querySelector('.split-cell .conversation-event')!==null")
    js("{const button=document.querySelector('.split-cell .conversation-expand');if(button.getAttribute('aria-pressed')!=='true')button.click()}")
    assert js("""(()=>{const cell=document.querySelector('.split-cell'),panel=cell.querySelector('.conversation-panel'),a=cell.getBoundingClientRect(),b=panel.getBoundingClientRect();
      return b.left>=a.left&&b.right<=a.right&&b.top>=a.top&&b.bottom<=a.bottom&&b.width>a.width-4})()""")
    js("document.querySelectorAll('.split-cell .split-history-toggle')[1].click()")
    wait("document.querySelectorAll('.split-cell .conversation-panel:not([hidden])').length===2")
    assert js('promptTarget.textContent')==names[1]
    assert js('activeId')=='%902'
    js("document.querySelector('.split-cell .conversation-scroll').focus()")
    assert js('promptTarget.textContent')==names[0],js("({id:activeId,focus:document.activeElement.outerHTML,panels:[...document.querySelectorAll('.split-cell .conversation-panel')].map(e=>({id:e.id,hidden:e.hidden,owner:e.parentElement.dataset.session}))})")
    client.call('Input.dispatchKeyEvent',type='keyDown',key='ArrowUp',windowsVirtualKeyCode=38)
    client.call('Input.dispatchKeyEvent',type='keyUp',key='ArrowUp',windowsVirtualKeyCode=38)
    assert not js("packets.some(p=>p.type==='input')")
    js("promptInput.focus();promptInput.value='split fixture prompt';promptInput.dispatchEvent(new Event('input'));promptSend.click()")
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)")==['%901']
    js("document.querySelector('.split-cell .split-history-toggle').click();document.querySelectorAll('.split-cell')[1].querySelector('.conversation-file').click()")
    wait("document.querySelectorAll('.split-cell')[1].querySelector('.conversation-preview-text')!==null")
    assert js('promptTarget.textContent')==names[1]
    assert js("document.querySelector('.screen').classList.contains('conversation-open')")==False
    assert js("document.querySelectorAll('.split-cell .conversation-panel:not([hidden])').length")==1
    assert js("""(()=>{const cell=document.querySelectorAll('.split-cell')[1],p=cell.querySelector('.conversation-preview'),r=p.getBoundingClientRect(),c=cell.getBoundingClientRect();
      return r.left>=c.left&&r.right<=c.right&&r.top>=c.top&&r.bottom<=c.bottom&&getComputedStyle(cell.querySelector('.conversation-thread')).display==='none'})()""")
    js("document.querySelectorAll('.split-cell')[1].querySelector('.conversation-preview-close').click()")
    assert js("document.activeElement===document.querySelectorAll('.split-cell')[1].querySelector('.conversation-scroll')")
    assert js("[...document.querySelectorAll('.split-cell .termhost.on')].map(e=>({w:e.clientWidth,h:e.clientHeight}))")==js('splitBefore')
    assert not js("packets.some(p=>p.type==='resize')")


def test_disabling_split_readers_aborts_each_request_and_removes_local_controls(cockpit):
    js,wait,client,requests,enable=cockpit
    enable(count=1);js('conversationView.close()')
    js("""currentAgents.push({name:'OtherCell',program:'codex'});
      createPane('OtherCell',{paneId:'%902',windowId:'@902',width:80,height:20});
      window.pendingHistory=[];
      OrreryConversationSource.Source.prototype.read=(name,options)=>new Promise(resolve=>pendingHistory.push({name,signal:options.signal,resolve}));
      replaceSplitSessions(['ReviewFixture','OtherCell']);splitVisible=true;focusSplitSession('ReviewFixture');
      document.querySelectorAll('.split-history-toggle').forEach(button=>button.click());
    """)
    assert js('pendingHistory.length')==2
    js("conversationEnabled.checked=false;conversationEnabled.dispatchEvent(new Event('change'))")
    assert js('pendingHistory.every(request=>request.signal.aborted)')
    assert js("document.querySelectorAll('.split-history-toggle,.split-cell .conversation-panel,.split-cell.conversation-cell').length")==0
    js("pendingHistory.forEach(request=>request.resolve({events:[{id:'stale',kind:'text',role:'assistant',text:'STALE_SPLIT_BODY'}]}))")
    time.sleep(.05)
    assert not js("document.querySelector('.screen').textContent.includes('STALE_SPLIT_BODY')")
    assert js('conversationToggle.hidden')


@pytest.mark.parametrize('mode', ['cursor', 'snapshot'])
def test_submitted_prompt_resumes_following_from_older_position(cockpit, mode):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(mode=mode)
    js("document.querySelector('.conversation-expand').click()")
    time.sleep(.2)
    js("document.querySelector('.conversation-scroll').scrollTop=120")
    assert js("(()=>{const s=document.querySelector('.conversation-scroll');return s.scrollHeight-s.clientHeight-s.scrollTop>45})()")
    js("promptInput.value='Generated prompt for follow regression';sendPrompt()")
    wait("packets.some(p=>p.type==='submit-prompt')")
    wait("pageNumber>=2")
    assert js("(()=>{const s=document.querySelector('.conversation-scroll');return s.scrollHeight-s.clientHeight-s.scrollTop<45})()")
    assert js("document.querySelector('.conversation-latest').getAttribute('aria-label')") == 'Latest'


def test_submitted_prompt_resumes_reader_paused_at_retention_limit(cockpit):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=180, text_size=12000)
    time.sleep(.2)
    js("document.querySelector('.conversation-scroll').scrollTop=120;conversationView.refresh()")
    wait("document.querySelector('.conversation-latest').getAttribute('aria-label').includes('resume')")
    old_page = js('pageNumber')
    js("promptInput.value='Generated prompt after reader limit';sendPrompt()")
    wait("packets.some(p=>p.type==='submit-prompt')")
    wait('pageNumber>'+str(old_page))
    assert js("document.querySelector('.conversation-latest').getAttribute('aria-label')") == 'Latest'
    assert js("document.querySelectorAll('.conversation-event').length>0")
    assert js("(()=>{const s=document.querySelector('.conversation-scroll');return s.scrollHeight-s.clientHeight-s.scrollTop<45})()")


def test_other_pane_and_guarded_prompt_preserve_reader_position(cockpit):
    js, wait, client, requests, enable = cockpit
    enable()
    wait_reading_layout(js)
    js("document.querySelector('.conversation-scroll').dispatchEvent(new WheelEvent('wheel'));document.querySelector('.conversation-scroll').scrollTop=120;document.dispatchEvent(new CustomEvent('oc:prompt-submitted',{detail:{name:'AnotherFixture'}}));promptInput.value='/logout';sendPrompt()")
    time.sleep(.4)
    assert js("document.querySelector('.conversation-scroll').scrollTop") == 120
    assert js("packets.filter(p=>p.type==='input')") == []
    assert js('pageNumber') == 1


def stable_roster(js):
    # Retain the generated binding during the 3s cockpit roster poll; otherwise
    # an empty HTTP fixture resets history and falsely masks follow regressions.
    js("""window.originalFetch=window.fetch;window.fetch=(url,...args)=>String(url).startsWith('/telemetry/agents')
      ?Promise.resolve(new Response(JSON.stringify({agents:currentAgents.map(a=>({...a,running:true}))}),{headers:{'Content-Type':'application/json'}}))
      :originalFetch(url,...args)""")


def open_agents_fixture(cockpit, programs, *, reader_enabled=True, unavailable=False):
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    roster = [dict(name=name, program=program, running=True, history_binding='bound',
                   transcript_path='/fixture/agent.jsonl') for name, program in programs.items()]
    # A roster request started before stable_roster can still return an empty list.
    js("""window.packets=[];window.send=packet=>{packets.push(packet);
              if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'}));
              return true};
      rosterAnnotationEpoch++;
      liveRosterAgents=""" + json.dumps(roster) + """;
      renderRoster();handleSessions(liveRosterAgents.map(agent=>agent.name));
      window.finishAgentAttach=(name,number)=>{
        handle({type:'reset',session:name,panes:[{paneId:'%'+number,windowId:'@'+number,width:90,height:30}]});
      };
      window.openFixtureAgent=(name,split=false)=>{
        rosterEl.querySelector('[data-agent="'+name+'"]').dispatchEvent(new MouseEvent('click',{bubbles:true,ctrlKey:split}));
      };""")
    if reader_enabled:
        assert js('conversationView.ready().then(Boolean)')
        js("""window.readerOpens=[];OrreryConversationSource.Source.prototype.read=async name=>{
          readerOpens.push(name);
          if(""" + str(unavailable).lower() + """)throw Object.assign(new Error('History requires a newer Telemetry.'),{code:'dashboard_upgrade_required'});
          return {mode:'cursor',after:'fixture:1',events:[{id:'1',kind:'text',role:'assistant',text:'Generated Reader for '+name}]};
        };""")
    return js, wait


@pytest.mark.parametrize('cockpit,view', [
    ('shipped-default', 'terminal'), ('shipped-default', 'reader'), ('shipped-default', 'reader-full'),
], ids=['terminal', 'reader', 'reader-full'], indirect=['cockpit'])
def test_default_view_setting_is_saved_and_restored(cockpit, view):
    js, wait, client, _, _ = cockpit
    assert js("localStorage.getItem('oc-term-default-view')") is None
    assert js("agentDefaultView.value") == 'reader-full'
    assert js("OrreryPrefs.synced('oc-term-default-view')")
    if view == 'reader-full':
        # Already selected, so move away first: the change below must be what saves it.
        js("localStorage.setItem('oc-term-default-view','reader');document.dispatchEvent(new Event('oc:prefs-changed'))")
        assert js('agentDefaultView.value') == 'reader'
    select_default_view(js, view)
    assert js("localStorage.getItem('oc-term-default-view')") == view
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    # The bare <select> already says 'terminal', so wait for the whole page.
    reload_page(client, "agentDefaultView.value===" + json.dumps(view))
    js("localStorage.setItem('oc-term-default-view','unknown');document.dispatchEvent(new Event('oc:prefs-changed'))")
    assert js('agentDefaultView.value') == 'reader-full'


def select_default_view(js, view):
    js('agentDefaultView.value=' + json.dumps(view) + ";agentDefaultView.dispatchEvent(new Event('change'))")


# Nobody has chosen a view: the shipped default must behave as full width does.
DEFAULT_VIEWS = pytest.mark.parametrize('cockpit,view', [
    (False, 'terminal'), (False, 'reader'), (False, 'reader-full'), ('shipped-default', None),
], ids=['terminal', 'reader', 'reader-full', 'never-chosen'], indirect=['cockpit'])


@DEFAULT_VIEWS
def test_default_view_applies_to_single_agent_and_keeps_manual_toggle(cockpit, view):
    js, wait = open_agents_fixture(cockpit, {'FirstFixture': 'codex'})
    if view is None:
        assert js("localStorage.getItem('oc-term-default-view')") is None
        view = 'reader-full'
    else:
        select_default_view(js, view)
    js("openFixtureAgent('FirstFixture');finishAgentAttach('FirstFixture',901)")
    panel = 'document.querySelector(".screen > .conversation-panel")'
    wait(f'!!{panel}')
    assert js(panel + '.hidden') == (view == 'terminal')
    assert js('!!document.querySelector(".screen.conversation-full")') == (view == 'reader-full')
    if view == 'terminal':
        assert js('readerOpens') == []
        js('conversationToggle.click()')
    wait(f'{panel}.textContent.includes("Generated Reader for FirstFixture")')
    expand = 'document.querySelector(".scr-head .conversation-expand")'
    full = view == 'reader-full'
    assert js(expand + '.getAttribute("aria-pressed")') == str(full).lower()
    js(expand + '.click()')
    assert js('!!document.querySelector(".screen.conversation-full")') == (not full)
    js(expand + '.click()')
    assert js('promptInput.getBoundingClientRect().height>0 && promptTarget.textContent==="FirstFixture"')
    if full:
        assert js(f'{panel}.getBoundingClientRect().bottom<=promptInput.getBoundingClientRect().top')
    js("promptInput.value='Generated prompt from Reader';sendPrompt()")
    wait("packets.filter(p=>p.type==='submit-prompt'&&p.paneId==='%901').length===1")
    assert js("(()=>{const count=readerOpens.length;conversationToggle.click();renderStage();return readerOpens.length===count;})()")
    assert js(panel + '.hidden')


@DEFAULT_VIEWS
def test_default_view_opens_split_cells_without_moving_the_focus(cockpit, view):
    js, wait = open_agents_fixture(cockpit, {'FirstFixture': 'codex', 'SecondFixture': 'claude-code'})
    if view is None:
        assert js("localStorage.getItem('oc-term-default-view')") is None
        view = 'reader-full'
    else:
        select_default_view(js, view)
    js("""openFixtureAgent('FirstFixture',true);openFixtureAgent('SecondFixture',true);
      finishAgentAttach('SecondFixture',902);promptInput.focus();finishAgentAttach('FirstFixture',901);""")
    wait('document.querySelectorAll(".split-cell > .conversation-panel").length===2')
    assert js('activeSession()') == 'SecondFixture'
    assert js('document.activeElement===promptInput')
    assert js('!document.querySelector(".screen.conversation-full")')
    if view == 'terminal':
        assert js('readerOpens') == []
        assert js('document.querySelectorAll(".split-cell > .conversation-panel[hidden]").length') == 2
        return
    wait('document.querySelectorAll(".split-cell .conversation-panel:not([hidden]) .conversation-event").length===2')
    assert sorted(js('readerOpens')) == ['FirstFixture', 'SecondFixture']
    assert js('document.querySelectorAll(".split-cell.conversation-full").length') == (2 if view == 'reader-full' else 0)
    assert js("""[...document.querySelectorAll('.split-cell > .conversation-panel')].map(panel=>
      Math.abs(panel.offsetWidth-panel.parentElement.clientWidth)<=1)""") == [view == 'reader-full'] * 2
    js('document.querySelector(".split-cell[data-session=FirstFixture] .split-history-toggle").click();renderStage()')
    assert js('document.querySelector(".split-cell[data-session=FirstFixture] .conversation-panel").hidden')
    assert not js('document.querySelector(".split-cell[data-session=SecondFixture] .conversation-panel").hidden')


@pytest.mark.parametrize('cockpit', ['disabled'], indirect=True)
@pytest.mark.parametrize('view', ['reader', 'reader-full'])
def test_default_reader_respects_reader_off(cockpit, view):
    js, wait = open_agents_fixture(cockpit, {'FirstFixture': 'codex'}, reader_enabled=False)
    select_default_view(js, view)
    js("openFixtureAgent('FirstFixture');finishAgentAttach('FirstFixture',901)")
    wait('activeSession()==="FirstFixture"')
    assert js('!conversationEnabled.checked&&conversationToggle.hidden&&!document.querySelector(".conversation-panel")')
    assert not any(route.startswith('/conversation_view.') for route in cockpit[3])


@pytest.mark.parametrize('program,attempts', [('shell', 0), ('claude-code', 1)])
@pytest.mark.parametrize('view', ['reader', 'reader-full'])
def test_default_reader_falls_back_to_terminal_when_reader_is_unavailable(cockpit, program, attempts, view):
    js, wait = open_agents_fixture(cockpit, {'FirstFixture': program}, unavailable=True)
    select_default_view(js, view)
    js("openFixtureAgent('FirstFixture');finishAgentAttach('FirstFixture',901)")
    wait('activeSession()==="FirstFixture" && document.querySelector(".screen > .conversation-panel")?.hidden')
    assert js('!document.querySelector(".screen.conversation-open, .screen.conversation-full")')
    assert len(js('readerOpens')) == attempts
    js('renderStage()')
    assert js('document.querySelector(".screen > .conversation-panel").hidden')
    assert len(js('readerOpens')) == attempts


def test_default_reader_full_closes_preview_when_restoring_side_panel(cockpit):
    js, wait = open_agents_fixture(cockpit, {'FirstFixture': 'codex'})
    select_default_view(js, 'reader-full')
    js("""OrreryConversationSource.Source.prototype.read=async()=>({mode:'cursor',after:'fixture:1',events:[
      {id:'file-event',kind:'text',role:'assistant',text:'Generated Reader',references:[{id:'A'.repeat(32),label:'notes.txt',kind:'file'}]}]});
      OrreryConversationSource.Source.prototype.reference=async()=>({kind:'text',text:'Generated preview'});
      openFixtureAgent('FirstFixture');finishAgentAttach('FirstFixture',901);""")
    wait('!!document.querySelector(".screen.conversation-full .conversation-file")')
    js('document.querySelector(".conversation-file").click()')
    wait('!!document.querySelector(".conversation-preview-text")')
    js('document.querySelector(".scr-head .conversation-expand").click()')
    assert js('!!document.querySelector(".screen.conversation-open:not(.conversation-full)")')
    assert js('document.querySelector(".conversation-preview").hidden')


def test_prompt_enter_keeps_original_target_after_focus_moves(cockpit):
    js, wait, client, requests, enable = cockpit
    enable()
    js("createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});setActive('%901');packets.length=0;promptInput.value='Generated target regression';sendPrompt();setActive('%902')")
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)") == ['%901']


@pytest.mark.parametrize('change', ['removed', 'replaced', 'session', 'connection'])
def test_prompt_enter_cancels_when_original_target_changes(cockpit, change):
    js, wait, client, requests, enable = cockpit
    enable()
    action = {'removed':"panes.delete('%901')", 'replaced':"panes.set('%901',{...panes.get('%901')})",
              'session':"panes.get('%901').session='ReplacementFixture'", 'connection':"socket=null"}[change]
    js("packets.length=0;promptInput.value='Generated cancelled regression';sendPrompt();"+action)
    time.sleep(.4)
    assert js("packets.filter(p=>p.type==='submit-prompt').length") == 0
    assert js("promptInput.value") == 'Generated cancelled regression'


@pytest.mark.parametrize('reject', [False, True])
def test_deferred_image_paste_stages_without_sending_when_focus_moves(cockpit, reject):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable()
    # A native clipboard hint can have no browser File. The current contract
    # stages the asynchronous snapshot in the draft, not in either terminal.
    js("""(()=>{createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});setActive('%901');
      hostPlatform={...hostPlatform,host:'mac',file_paste:true};window.clipboardReads=[];window.attachmentUploads=[];
      const originalFetch=window.fetch;
      window.fetch=(url,options)=>{
        const path=new URL(url,location.href).pathname;
        if(path==='/telemetry/clipboard/attachments'){
          clipboardReads.push([options.method,options.body]);
          return new Promise((resolve,reject)=>{window.resolveClipboard=resolve;window.rejectClipboard=reject});
        }
        if(path==='/telemetry/prompt-attachment'){
          attachmentUploads.push(path);return Promise.reject(new Error('unexpected upload'));
        }
        return originalFetch(url,options);
      };
      promptInput.value='Generated clipboard draft';promptInput.dispatchEvent(new Event('input'));
      packets.length=0;handleComposerPaste({clipboardData:{types:['Files'],items:[{kind:'file',type:'image/png',getAsFile:()=>null}],files:[],getData:()=>''},preventDefault(){}});
      setActive('%902');})()""")
    wait("promptFiles.pending&&typeof resolveClipboard==='function'")
    assert js('clipboardReads') == [['POST', '{}']]
    assert js('activeSession()') == 'OtherFixture'
    js('void sendPrompt()')
    assert js("packets.filter(p=>['input','submit-prompt'].includes(p.type))") == []
    assert js('attachmentUploads') == []
    if reject:
        js("rejectClipboard(new Error('generated'))")
    else:
        js("""resolveClipboard(Response.json({attachments:[{name:'Fixture.png',type:'image/png',
          data:'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX1sAAAAASUVORK5CYII='}]}))""")
    wait('!promptFiles.pending')
    assert js('activeSession()') == 'OtherFixture'
    assert js('promptInput.value') == 'Generated clipboard draft'
    assert js('promptFiles.entries.map(entry=>entry.name)') == ([] if reject else ['Fixture.png'])
    if reject:
        assert 'Could not read clipboard attachments.' in js("document.getElementById('toast').textContent")
    else:
        assert js("document.querySelector('.prompt-file-name').textContent") == 'Fixture.png'
        assert js('promptFiles.entries[0].file.size') > 0
    assert js('attachmentUploads') == []
    assert js("packets.filter(p=>['input','submit-prompt'].includes(p.type))") == []


def test_submitted_prompt_returns_from_preview_to_history(cockpit):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable()
    js("""conversationView.close();OrreryConversationSource.Source.prototype.reference=async()=>({kind:'text',text:'Generated preview'});
      OrreryConversationSource.Source.prototype.read=async()=>({events:[{id:'file-event',kind:'text',role:'assistant',text:'Generated event',references:[{id:'A'.repeat(32),label:'example.py',kind:'file'}]}],before:null,after:'fixture:1',has_older:false});
      conversationView.open();""")
    wait("document.querySelector('.conversation-file')!==null")
    js("document.querySelector('.conversation-file').click()")
    wait("document.querySelector('.conversation-preview-text')!==null")
    js("promptInput.value='Generated prompt from preview';sendPrompt()")
    wait("document.querySelector('.conversation-preview').hidden")
    assert not js("document.querySelector('.conversation-body').classList.contains('conversation-has-preview')")


def test_submit_in_split_follows_only_original_history_after_focus_moves(cockpit):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=80,text_size=400)
    js("""conversationView.close();currentAgents.push({name:'OtherFixture',program:'codex',history_binding:'bound'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      OrreryConversationSource.Source.prototype.read=async name=>({agent:name,mode:'cursor',events:Array.from({length:80},(_,i)=>({id:name+i,kind:'text',role:'assistant',text:'Generated split paragraph. '.repeat(20)})),before:null,after:'fixture:1',has_older:false});
      replaceSplitSessions(['ReviewFixture','OtherFixture']);splitVisible=true;focusSplitSession('ReviewFixture');""")
    wait("document.querySelectorAll('.split-history-toggle').length===2")
    js("document.querySelectorAll('.split-history-toggle').forEach(button=>button.click())")
    wait("[...document.querySelectorAll('.split-cell')].every(cell=>cell.querySelectorAll('.conversation-event').length===80)")
    time.sleep(.2)
    js("""document.querySelectorAll('.split-cell .conversation-scroll').forEach(s=>{
        s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop=120;s.dispatchEvent(new Event('scroll'));
      });
      focusSplitSession('ReviewFixture');packets.length=0;promptInput.value='Generated split send';sendPrompt();
      document.querySelectorAll('.split-cell .conversation-scroll')[1].dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));""")
    assert js('activeSession()') == 'OtherFixture'
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>[p.paneId,p.data])") == [['%901', 'Generated split send']]
    assert js("packets.filter(p=>p.type==='input')") == []
    assert js("(()=>{const s=document.querySelectorAll('.split-cell .conversation-scroll')[0];return s.scrollHeight-s.clientHeight-s.scrollTop<45})()")
    assert js("document.querySelectorAll('.split-cell .conversation-scroll')[1].scrollTop") == 120


def test_submit_while_older_request_pending_must_not_repause(cockpit):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=80, text_size=1000)
    # Fill the existing 800-event window using ordinary 80-event responses.
    for n in range(2, 11):
        js('conversationView.refresh()')
        wait('pageNumber===' + str(n))
        wait('document.querySelectorAll(".conversation-event").length===' + str(n * 80))
    js("""window.afterSubmitReads=0;
      OrreryConversationSource.Source.prototype.read=(name,options)=>{
        if(options.before)return new Promise(resolve=>window.resolveOlder=resolve);
        afterSubmitReads++;
        return Promise.resolve({events:[{id:'submitted',kind:'text',role:'user',text:'Submitted prompt'}],after:'new-tail',has_older:true});
      };
      document.querySelector('.conversation-scroll').scrollTop=120;
      document.querySelector('.conversation-older').click();
      promptInput.value='Generated send during older read';sendPrompt();
    """)
    wait("packets.some(p=>p.type==='submit-prompt')")
    # A slow older response arrives after submission and causes retention trim.
    # It is the record's start, so this Load earlier reads no further page.
    js("""resolveOlder({events:Array.from({length:80},(_,i)=>({id:'old-'+i,kind:'text',role:'assistant',text:'old'.repeat(300),cursor_before:'old:'+i,cursor_after:'old:'+(i+1)})),before:'older-start',after:'older-end',has_older:false});""")
    time.sleep(.2)
    observed = js("""({latest:document.querySelector('.conversation-latest').getAttribute('aria-label'),
      status:document.querySelector('.conversation-toolbar .conversation-status').textContent,
      count:document.querySelectorAll('.conversation-event').length,afterSubmitReads,
      submittedVisible:document.querySelector('.conversation-events').textContent.includes('Submitted prompt')})""")
    assert 'resume' not in observed['latest'], observed
    assert observed['afterSubmitReads'] > 0, observed
