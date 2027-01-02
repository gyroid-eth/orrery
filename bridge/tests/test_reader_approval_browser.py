"""Real cockpit + WS + private tmux approval fixture, using an existing CDP."""
import asyncio
import base64
import json
import os
from pathlib import Path
import threading
import time
import urllib.request

import pytest
from aiohttp import web, ClientSession

from approval_fixture import fake_pane
from test_reader_approval import (BYPASS, TRUST, MCP, READ, COMMAND, CHOICE2, DSH_APPROVAL, HERMES_COMMAND, HERMES_JA_APPROVAL,
                                  HERMES_REASON, hermes_approval)
from test_reader_approval_folded import FOLDED, COMMAND as FOLDED_COMMAND, REAL_TEXT, REAL_COMMAND, claude, ready_record, write_reader

FIXTURES = Path(__file__).parent / 'fixtures'


def fixture(name):
    return (FIXTURES / name).read_text()
from test_conversation_review_regressions import CDP, wait_reading_layout
from tools.theme_axis_browser_test import _WebSocket
import orrery_backend as backend


DSH_QUESTION = '''    ─────────────▾  📋 Question 1/1   ─────────────
    ◈ Reports
    Which report?
    ❯○ Summary
       Use the short report.
     ○ Detailed
       Use the complete report.
     ✎ Custom answer： Type directly…
    ↑/↓ select · Ctrl+V paste · Type text to attach an answer · Enter submit · Esc
    cancel · Ctrl+K to fold / click the header
   108/131k 0.1%
   esc to interrupt'''


@pytest.fixture
def approval_browser(fake_pane,tmp_path,monkeypatch,request):
    unconfirmed = getattr(request, 'param', None) == 'unconfirmed'
    if not CDP:pytest.skip('set ORRERY_CDP_URL to an existing browser')
    loop=asyncio.new_event_loop();ready=threading.Event();state={}
    async def start():
        manager=backend.SessionBridgeManager(str(fake_pane.wrapper),history_dir=tmp_path/'history')
        await manager._ensure_bridge('ApprovalFixture')
        state['loop'] = loop
        app=web.Application();app[backend.BRIDGE_MANAGER_KEY]=manager;app[backend.TMUX_BIN_KEY]=str(fake_pane.wrapper)
        app.router.add_get('/ws',backend.websocket_handler)
        app[backend.HTTP_SESSION_KEY]=ClientSession()
        async def api(request):
            path=request.path
            if getattr(fake_pane, 'dashboard', None):
                if path in ('/telemetry/agents', '/api/agents'):
                    async with app[backend.HTTP_SESSION_KEY].get(fake_pane.dashboard+'/api/agents?scope=live') as res:
                        return web.json_response(await res.json())
                if path == '/telemetry/conversation':
                    response = await backend.serve_conversation(request)
                    state['history_error'] = json.loads(response.body).get('error')
                    return response
                return web.json_response(dict(agents=[],prefs={}))
            harness=await fake_pane.harness(fake_pane.pane)
            provider = {'claude': 'anthropic', 'agy': 'google'}.get(harness, 'openai')
            agent=dict(name='ApprovalFixture',program=harness,provider=provider,running=True,act_state='ask',history_binding='bound')
            if unconfirmed:
                agent['history_binding']='unbound'
                if path=='/telemetry/conversation':
                    return web.json_response(dict(ok=False,error='history_unconfirmed'),status=409)
            if path in ('/telemetry/agents','/api/agents'):return web.json_response(dict(agents=state.get('agents_override',[agent])))
            if path=='/telemetry/conversation':return web.json_response(dict(ok=True,agent='ApprovalFixture',provider='codex',mode='cursor',events=[dict(id=str(i),kind='text',role='assistant',text='A recorded explanation. '*20) for i in range(30)],after='tail'))
            if path=='/telemetry/host-platform':return web.json_response(dict(platform='macos'))
            return web.json_response(dict(agents=[],prefs={}))
        app.router.add_route('*','/telemetry/{tail:.*}',api)
        app.router.add_get('/api/agents',api)
        for path in backend.PUBLIC_FILES:app.router.add_get(path,backend.serve_public_file)
        runner=web.AppRunner(app);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start()
        state.update(manager=manager,runner=runner,url='http://127.0.0.1:'+str(site._server.sockets[0].getsockname()[1]))
    def thread_main():
        asyncio.set_event_loop(loop)
        try:loop.run_until_complete(start())
        except BaseException as exc:state['error']=exc
        ready.set();loop.run_forever()
    thread=threading.Thread(target=thread_main,daemon=True);thread.start();assert ready.wait(10)
    if 'error' in state:raise state['error']
    monkeypatch.setattr(backend,'DASHBOARD_URL',getattr(fake_pane,'dashboard',state['url']))
    tab=json.load(urllib.request.urlopen(urllib.request.Request(CDP+'/json/new?about:blank',method='PUT')))
    client=_WebSocket(tab['webSocketDebuggerUrl']);client.call('Page.enable');client.call('Runtime.enable')
    client.call('Emulation.setDeviceMetricsOverride',width=1440,height=1000,deviceScaleFactor=1,mobile=False)
    client.call('Emulation.setFocusEmulationEnabled',enabled=True)
    client.call('Page.addScriptToEvaluateOnNewDocument',source="localStorage.clear();localStorage.setItem('oc-first-flight-v1',JSON.stringify({seen:true,open:false}));")
    def js(expression):
        result=client.call('Runtime.evaluate',expression=expression,returnByValue=True,awaitPromise=True)
        assert not result.get('exceptionDetails'),result.get('exceptionDetails')
        return result.get('result',{}).get('value')
    def wait(expression, *, settled=None):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            if js(expression) and (settled is None or settled()):return
            time.sleep(.03)
        raise AssertionError((expression,js("document.querySelector('.reader-approval')?.outerHTML"),fake_pane.capture(),fake_pane.keys.read_text() if fake_pane.keys.exists() else 'no keys',js('window.approvalTrace'),[getattr(s.bridge,'_approval_coordinator',None).screens for s in state['manager'].states.values()]))
    try:
        demo = getattr(request, 'param', None) == 'demo'
        if demo:
            client.call('Page.addScriptToEvaluateOnNewDocument',
                        source="window.OrreryDemoBootstrap={on:true,identity:{users:['FixtureMask']},words:[]}")
        client.call('Page.navigate',url=state['url']+'/cockpit.html')
        wait("typeof readerApproval!=='undefined'&&readerApproval!==null&&availableSessions.has('ApprovalFixture')")
        if demo:
            assert js("document.documentElement.dataset.demo==='on'")
        js("manualOverride.add('ApprovalFixture');requestAttach('ApprovalFixture',true)")
        wait('panes.size===1')
        js("window.approvalTrace=[];window.tracedHandle=handle;handle=msg=>{if(msg.type==='approval')approvalTrace.push(msg);tracedHandle(msg)}")
        js("conversationView.open()")
        wait("document.querySelector('.conversation-panel:not([hidden])')!==null")
        wait("document.querySelector('.reader-approval:not([hidden])')!==null")
        if not getattr(fake_pane,'dashboard',None) and not unconfirmed:
            wait("document.querySelectorAll('.conversation-event').length===30")
            wait_reading_layout(js)
        yield js,wait,client,fake_pane,state
    finally:
        client.socket.close()
        urllib.request.urlopen(CDP+'/json/close/'+tab['id']).close()
        async def stop():
            await state['runner'].cleanup();await state['manager'].close()
            await state['runner'].app[backend.HTTP_SESSION_KEY].close()
        asyncio.run_coroutine_threadsafe(stop(),loop).result(10)
        loop.call_soon_threadsafe(loop.stop);thread.join(5);loop.close()


def enter(client):
    client.call('Input.dispatchKeyEvent',type='keyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13,text='\r')
    client.call('Input.dispatchKeyEvent',type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13)


def test_antigravity_approval_opens_current_terminal_without_choices(approval_browser):
    js, wait, _, pane, _ = approval_browser
    captures = json.loads(fixture('agy_approval_captures.json'))['cases']
    screen = next(case['active'] for case in captures if case['id'] == 'agy-command-status-footer')
    pane.change(screen)
    wait("document.querySelector('.reader-approval-kind').textContent==='Antigravity · Permission'")
    assert js("document.querySelector('.reader-approval-main-title').textContent").startswith('Approval needs terminal review')
    assert js("document.querySelectorAll('.reader-approval-choice').length") == 0
    assert js("approvalTrace.at(-1).state==='terminal'&&!approvalTrace.at(-1).token")
    assert js("approvalTrace.at(-1).paneId") == pane.pane
    js("document.querySelector('.reader-approval-terminal').click()")
    wait("document.querySelector('.reader-approval').hidden&&!document.querySelector('.conversation-panel:not([hidden])')")
    assert 'Run this command?' in pane.capture()
    assert not pane.keys.exists()


@pytest.mark.parametrize('approval_browser', ['normal', 'demo'], indirect=True)
def test_reader_startup_confirmation_chain(approval_browser):
    js,wait,client,pane,_ = approval_browser
    pane.consent(BYPASS, TRUST)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Awaiting confirmation'")
    wait("document.querySelectorAll('.reader-approval-choice:enabled').length===2")
    assert js("getComputedStyle(document.querySelector('.reader-approval-lead')).whiteSpace") == 'pre-wrap'
    assert 'all responsibility' in js("document.querySelector('.reader-approval-lead').textContent")
    assert not pane.keys.exists()
    if folder := os.environ.get('ORRERY_SHOT_DIR'):
        shot = client.call('Page.captureScreenshot', format='png', captureBeyondViewport=False)
        (Path(folder)/'reader.png').write_bytes(base64.b64decode(shot['data']))
    for label in ('Yes, I accept', 'Yes, I trust this folder'):
        wait(f"document.querySelectorAll('.reader-approval-choice:enabled .reader-approval-choice-copy')[1]?.textContent==='{label}'")
        js("document.querySelectorAll('.reader-approval-choice')[1].click()")
    # The bridge can acknowledge the keys before the CLI draws its next frame.
    wait("approvalTrace.filter(m=>m.state==='sent').length===2",
         settled=lambda: 'Starting original task' in pane.capture())


@pytest.mark.parametrize('changed', [False, True])
def test_startup_confirmation_redraw_during_click(approval_browser, changed):
    js,wait,client,pane,_ = approval_browser
    pane.consent(TRUST)
    wait("document.querySelectorAll('.reader-approval-choice:enabled')[1]?.title==='Yes, I trust this folder'")
    x,y=js("""(()=>{
        window.pressed=document.querySelectorAll('.reader-approval-choice')[1];
        const box=pressed.getBoundingClientRect();
        window.answers=0;const originalSend=send;
        send=m=>{if(m.type==='approval-answer')answers++;return originalSend(m)};
        window.originalHandle=handle;
        handle=m=>{if(m.type==='approval')window.heldCheck=m;else originalHandle(m)};
        return [box.x+box.width/2,box.y+box.height/2];
    })()""")
    client.call('Input.dispatchMouseEvent',type='mousePressed',x=x,y=y,button='left',clickCount=1)
    # A blank line changes the terminal frame, but not the parsed question.
    pane.consent('\n'+(TRUST.replace('/fixture/workspace','/fixture/other') if changed else TRUST))
    wait("window.heldCheck?.state==='ready'")
    assert js("heldCheck.token!==approvalTrace.at(-1).token") is changed
    assert js("pressed.isConnected&&!pressed.disabled") is not changed
    client.call('Input.dispatchMouseEvent',type='mouseReleased',x=x,y=y,button='left',clickCount=1)
    js("handle=originalHandle;handle(heldCheck)")
    assert js("answers") == (0 if changed else 1)
    if changed:
        wait("document.querySelector('.reader-approval-lead').textContent.includes('/fixture/other')")
        assert not pane.keys.exists()
    else:
        wait("approvalTrace.some(m=>m.state==='sent')",settled=lambda:'Starting original task' in pane.capture())
        assert b''.join(bytes(json.loads(line)) for line in pane.keys.read_text().splitlines())==b'\x1b[B\r'


@pytest.mark.parametrize('approval_browser', ['unconfirmed'], indirect=True)
def test_history_error_only_hidden_during_startup(approval_browser):
    js,wait,_,pane,_ = approval_browser
    failed = """[...document.querySelectorAll('.conversation-status-label')].some(e=>e.textContent==='Read failed')
        && !document.querySelector('.conversation-retry').hidden"""
    wait(failed)
    pane.consent(BYPASS)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Awaiting confirmation'")
    assert js("document.querySelector('.conversation-retry').hidden && document.querySelector('.conversation-empty').hidden")
    assert not js(failed)
    pane.change(MCP)
    wait(failed)


def test_reader_declining_startup_closes_without_starting(approval_browser):
    js, wait, _, pane, _ = approval_browser
    pane.consent(BYPASS)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Awaiting confirmation'")
    wait("document.querySelectorAll('.reader-approval-choice:enabled').length===2")
    js("document.querySelector('.reader-approval-choice').click()")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not pane.result.exists():
        time.sleep(.025)
    assert json.loads(pane.result.read_text()) == dict(selected=1,key='\r')
    while time.monotonic() < deadline:
        try:
            os.kill(pane.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(.025)
    pytest.fail('Declining left the synthetic CLI running')


def test_numbered_choice_dialog_opens_with_buttons_and_answers(approval_browser):
    """A 2-choice artifact dialog is one click away from the waiting pane."""
    js,wait,client,pane,_=approval_browser
    pane.change(CHOICE2)
    wait("document.querySelector('.reader-approval-title').textContent.includes('Fixture artifact')")
    # Opening the agent is enough: the bar is already expanded with the rows.
    wait("document.querySelectorAll('.reader-approval-choice').length===2")
    assert js("document.querySelector('.reader-approval-toggle').getAttribute('aria-expanded')")=='true'
    assert js("document.querySelector('.reader-approval-main-title').textContent")=='Waiting for your answer'
    assert js("[...document.querySelectorAll('.reader-approval-choice-copy')].map(e=>e.textContent)")==['Yes','No']
    assert js("[...document.querySelectorAll('.reader-approval-choice kbd')].map(e=>e.textContent)")==['1','2']
    assert js("getComputedStyle(document.querySelector('.reader-approval-lead')).whiteSpace") == 'normal'
    assert js("document.querySelector('.reader-approval-lead').textContent").startswith('This artifact was created outside your organization.')
    js("document.querySelectorAll('.reader-approval-choice')[1].click()")
    wait("document.querySelector('.reader-approval').textContent.includes('Response sent')")
    deadline=time.monotonic()+5
    while time.monotonic()<deadline and not pane.result.exists():time.sleep(.025)
    assert json.loads(pane.result.read_text())==dict(selected=2,key='\r')


@pytest.mark.parametrize('choice', [1, 4])
@pytest.mark.parametrize('locale', ['en', 'ja'])
def test_hermes_classic_shares_the_desktop_approval_band(approval_browser, choice, locale):
    js, wait, client, pane, _ = approval_browser
    screen, title, labels = ((HERMES_JA_APPROVAL, '危険なコマンド', ['今回のみ許可', '拒否']) if locale == 'ja'
                             else (hermes_approval(), 'Dangerous Command', ['Allow once', 'Deny']))
    pane.change(screen, stay=True)
    wait("document.querySelector('.reader-approval-kind').textContent==='Hermes · Command'")
    assert js("document.querySelector('.reader-approval-main-title').textContent") == 'Approval needed'
    assert js("document.querySelector('.reader-approval-title').textContent") == title
    assert js("document.querySelector('.reader-approval-full').textContent") == HERMES_COMMAND
    assert js("document.querySelector('.reader-approval-reason').textContent") == HERMES_REASON
    assert js("[...document.querySelectorAll('.reader-approval-choice-copy')].map(e=>e.textContent)") == labels
    root = client.call('DOM.getDocument')['root']['nodeId']
    for row_id, label in zip((1, 4), labels):
        selector = f'.reader-approval-choice[data-choice="{row_id}"]'
        node_id = client.call('DOM.querySelector', nodeId=root, selector=selector)['nodeId']
        node, = client.call('Accessibility.getPartialAXTree', nodeId=node_id, fetchRelatives=False)['nodes']
        assert node['role']['value'] == 'button' and node['name']['value'] == label
    js(f"document.querySelector('.reader-approval-choice[data-choice=\"{choice}\"]').click()")
    wait("document.querySelector('.reader-approval').textContent.includes('Response sent')")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not pane.result.exists():
        time.sleep(.025)
    assert json.loads(pane.result.read_text()) == {'selected': choice, 'key': '\r'}
    assert js("document.querySelectorAll('.reader-approval-choice').length") == 0


@pytest.mark.parametrize('screen', [hermes_approval(), HERMES_JA_APPROVAL], ids=['en', 'ja'])
def test_hermes_classic_clipped_desktop_approval_points_to_terminal(approval_browser, screen):
    js, wait, _, pane, _ = approval_browser
    pane.change('\n'.join(screen.splitlines()[-5:]))
    wait("document.querySelector('.reader-approval').textContent.includes('Approval needs terminal review')")
    assert js("!document.querySelector('.reader-approval-terminal').hidden")
    assert js("document.querySelectorAll('.reader-approval-choice').length") == 0
    assert not pane.keys.exists()


@pytest.mark.parametrize('screen', [DSH_APPROVAL, DSH_APPROVAL.splitlines()[0]], ids=['full', 'header-only'])
def test_dsh_execution_approval_offers_only_the_attached_terminal(approval_browser, screen):
    js, wait, _, pane, state = approval_browser
    state['agents_override'] = [dict(name='ApprovalFixture', program='dsh', provider='deepseek',
                                     running=True, act_state='ask', history_binding='bound')]
    pane.change(screen, stay=True)
    wait("document.querySelector('.reader-approval-kind').textContent==='dsh · Permission'")
    wait("!document.querySelector('.reader-approval-terminal').hidden")
    assert js("document.querySelectorAll('.reader-approval-choice').length") == 0
    js("document.querySelector('.reader-approval-terminal').click()")
    wait("!document.querySelector('.conversation-panel:not([hidden])')")
    assert not pane.keys.exists()


@pytest.mark.parametrize('harness,original', [
    ('hermes', hermes_approval()), ('hermes', HERMES_JA_APPROVAL), ('codex', COMMAND),
], ids=['hermes-en', 'hermes-ja', 'codex'])
def test_stale_reader_command_cannot_confirm_the_replacement(approval_browser, harness, original):
    js, wait, _, pane, _ = approval_browser
    marker = 'printf replacement-fixture' if harness == 'hermes' else 'Read a different fixture'
    changed = (original.replace(HERMES_COMMAND.ljust(len(marker)), marker, 1) if harness == 'hermes'
               else COMMAND.replace('Read a generated fixture', marker))
    pane.change(original)
    expected = 'Hermes · Command' if harness == 'hermes' else 'Codex · Local environment'
    wait(f"document.querySelector('.reader-approval-kind').textContent==={json.dumps(expected)}")
    js("if(!document.querySelector('.reader-approval-choice'))document.querySelector('.reader-approval-toggle').click()")
    wait("!!document.querySelector('.reader-approval-choice[data-choice=\"1\"]')")
    js("window.heldApproval=[];window.realHandle=handle;"
       "handle=msg=>msg.type==='output'||msg.type==='approval'&&msg.state==='ready'"
       "?heldApproval.push(msg):realHandle(msg)")
    pane.change(changed)
    deadline = time.monotonic() + 5
    while marker not in pane.capture():
        assert time.monotonic() < deadline
        time.sleep(.02)
    js("document.querySelector('.reader-approval-choice[data-choice=\"1\"]').click()")
    message = ('Approval needs terminal review' if harness == 'hermes' else 'Approval changed')
    wait(f"document.querySelector('.reader-approval').textContent.includes({json.dumps(message)})")
    assert not pane.keys.exists()
    assert js("document.querySelectorAll('.reader-approval-choice').length") == 0


@pytest.mark.parametrize('text,kind,choice,labels,receipt', [
    (COMMAND, 'Codex · Local environment', 1, ['Yes, proceed (y)',
        "Yes, and don't ask again for commands that start with `/bin/bash ~/fixture/run.sh` (p)",
        'No, and tell Codex what to do differently (esc)'], {'selected': 1, 'key': 'y'}),
    (COMMAND, 'Codex · Local environment', 2, None, {'selected': 1, 'key': 'p'}),
    (COMMAND, 'Codex · Local environment', 3, None, {'selected': 1, 'key': '\x1b'}),
    (MCP, 'Codex · MCP tool', 1, ['Allow', 'Allow for this session', 'Always allow', 'Cancel'],
     {'selected': 1, 'key': '\r'}),
    (MCP, 'Codex · MCP tool', 2, None, {'selected': 2, 'key': '\r'}),
    (MCP, 'Codex · MCP tool', 3, None, {'selected': 3, 'key': '\r'}),
    (MCP, 'Codex · MCP tool', 4, None, {'selected': 4, 'key': '\r'}),
])
def test_desktop_codex_approval_uses_exact_pane_choices(approval_browser, text, kind, choice, labels, receipt):
    js, wait, _, pane, _ = approval_browser
    # The browser fixture opens with MCP ready. Use a distinct argument and
    # wait for it so a click never races the old card's first token.
    if text == MCP:
        pane.change(text.replace('message_id: 9', 'message_id: 17'), stay=True)
        wait("document.querySelector('.reader-approval-full').textContent.includes('message_id: 17')")
    else:
        pane.change(text, stay=True)
    wait(f"document.querySelector('.reader-approval-kind').textContent==={json.dumps(kind)}")
    js("if(!document.querySelector('.reader-approval-choice'))document.querySelector('.reader-approval-toggle').click()")
    wait(f"!!document.querySelector('.reader-approval-choice[data-choice=\"{choice}\"]')")
    if labels is not None:
        assert js("[...document.querySelectorAll('.reader-approval-choice')].map(e=>e.title)") == labels
        keyboard = ['Y', 'P', 'Esc'] if text == COMMAND else ['1', '2', '3', '4']
        assert js("[...document.querySelectorAll('.reader-approval-choice kbd')].map(e=>e.textContent)") == keyboard
    js(f"document.querySelector('.reader-approval-choice[data-choice=\"{choice}\"]').click()")
    wait("document.querySelector('.reader-approval').textContent.includes('Response sent')")
    deadline = time.monotonic() + 5
    while not pane.result.exists():
        assert time.monotonic() < deadline
        time.sleep(.02)
    assert json.loads(pane.result.read_text()) == receipt
    received = b''.join(bytes(json.loads(line)) for line in pane.keys.read_text().splitlines())
    if text == COMMAND:
        assert received == receipt['key'].encode()
    else:
        assert received.count(b'\r') == 1
    assert js("document.querySelectorAll('.reader-approval-choice').length") == 0


@pytest.mark.parametrize('changed', [False, True])
@pytest.mark.parametrize('reply_first', [False, True])
def test_permission_redraw_during_click(approval_browser, changed, reply_first):
    js,wait,client,pane,_=approval_browser
    # The initial ready can precede tracing. Press a request shown after tracing starts.
    request=MCP.replace('message_id: 9','message_id: 17')
    pane.change(request)
    wait("document.querySelector('.reader-approval-full').textContent.includes('message_id: 17')")
    js("document.querySelector('.reader-approval-toggle').click()")
    wait("!!document.querySelector('.reader-approval-choice.is-once:enabled')")
    x,y=js("""(()=>{
        window.pressed=document.querySelector('.reader-approval-choice.is-once');
        const box=pressed.getBoundingClientRect();
        window.answers=0;const originalSend=send;
        send=m=>{if(m.type==='approval-answer')answers++;return originalSend(m)};
        window.originalHandle=handle;
        handle=m=>{if(m.type==='approval'&&m.state==='ready')window.heldCheck=m;else originalHandle(m)};
        return [box.x+box.width/2,box.y+box.height/2];
    })()""")
    client.call('Input.dispatchMouseEvent',type='mousePressed',x=x,y=y,button='left',clickCount=1)
    pane.change(MCP if changed else request)
    wait("!!window.heldCheck")
    assert js("heldCheck.token!==approvalTrace.at(-1).token") is changed
    if reply_first:
        js("handle=originalHandle;handle(heldCheck)")
        assert js("pressed.isConnected&&!pressed.disabled") is not changed
    client.call('Input.dispatchMouseEvent',type='mouseReleased',x=x,y=y,button='left',clickCount=1)
    if not reply_first:
        js("handle=originalHandle;handle(heldCheck)")
    assert js("answers")== (0 if changed and reply_first else 1)
    if changed:
        if not reply_first:
            wait("approvalTrace.some(m=>m.state==='refused'&&m.message.includes('already answered or changed'))")
        assert not pane.keys.exists()
    else:
        wait("approvalTrace.some(m=>m.state==='sent')",settled=pane.result.exists)
        assert json.loads(pane.result.read_text())==dict(selected=1,key='\r')


def test_two_enters_allow_once_and_keep_focus(approval_browser):
    js,wait,client,pane,_=approval_browser
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    js("document.querySelector('.reader-approval-toggle').focus()")
    enter(client)
    wait("document.activeElement.matches('.reader-approval-choice.is-once')")
    assert js('document.activeElement.dataset.choice')=='1'
    assert not pane.keys.exists()
    enter(client)
    wait("document.querySelector('.reader-approval').textContent.includes('Prompt closed')")
    assert json.loads(pane.result.read_text())==dict(selected=1,key='\r')
    js("queueStageFit(activeId)")
    js("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert js("document.activeElement.closest('.reader-approval')!==null")
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    client.call('Input.dispatchKeyEvent',type='keyDown',key='q',text='q')
    client.call('Input.dispatchKeyEvent',type='keyUp',key='q')
    raw=b''.join(bytes(json.loads(line)) for line in pane.keys.read_text().splitlines())
    assert b'q' not in raw


def test_claude_once_is_four_and_stale_click_sends_nothing(approval_browser):
    js,wait,client,pane,state=approval_browser
    pane.change(READ)
    wait("document.querySelector('.reader-approval-summary').textContent.startsWith('Read ·')")
    js("document.querySelector('.reader-approval-toggle').click()")
    assert js('document.activeElement.dataset.choice')=='4'
    # Change the private TUI after rendering, without letting the browser consume output.
    js("window.heldApproval=[];window.realHandle=handle;handle=msg=>msg.type==='output'||msg.type==='approval'&&msg.state==='ready'?heldApproval.push(msg):realHandle(msg)")
    pane.change(READ.replace('PUBLIC.json','OTHER.json'))
    deadline=time.monotonic()+5
    while time.monotonic()<deadline and 'OTHER.json' not in pane.capture():time.sleep(.02)
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent.includes('Approval changed')")
    assert not pane.keys.exists()
    assert js("document.querySelector('.reader-approval-toggle').getAttribute('aria-expanded')")=='false'
    js("handle=realHandle;heldApproval.forEach(handle)")
    wait("document.querySelector('.reader-approval-summary').textContent.includes('OTHER.json')")
    js("document.querySelector('.reader-approval-toggle').click()")
    # Opened while the card was re-checking, so no choice has focus yet.
    wait("(b=>b&&!b.disabled&&(b.focus(),document.activeElement===b))(document.querySelector('.reader-approval-choice.is-once'))")
    enter(client)
    wait("document.querySelector('.reader-approval').textContent.includes('Prompt closed')")
    assert json.loads(pane.result.read_text())['selected']==4


@pytest.mark.parametrize('theme',['dark','light'])
def test_terminal_only_and_reader_position(approval_browser,theme):
    js,wait,client,pane,_=approval_browser
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    wait_reading_layout(js)
    js("window.readScroll=document.querySelector('.conversation-panel:not([hidden]) .conversation-scroll');readScroll.dispatchEvent(new WheelEvent('wheel',{deltaY:-100}));readScroll.scrollTop=100;readScroll.dispatchEvent(new Event('scroll'));window.beforeReadTop=readScroll.scrollTop")
    js("document.querySelector('.reader-approval-toggle').click()")
    assert abs(js('readScroll.scrollTop-beforeReadTop'))<=1
    pane.change(MCP.replace('message_id: 9','message_id: …'))
    wait("document.querySelector('.reader-approval-terminal:not([hidden])')!==null")
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    assert abs(js('readScroll.scrollTop-beforeReadTop'))<=1
    js("document.querySelector('.reader-approval-terminal').click()")
    wait("document.querySelector('.reader-approval').hidden")
    assert not pane.keys.exists()


def test_identical_next_prompt_can_be_answered_again(approval_browser):
    js,wait,client,pane,_=approval_browser
    js("document.querySelector('.reader-approval-toggle').click()")
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Prompt closed'")
    first=pane.keys.read_text()
    pane.change(MCP)
    wait("document.querySelector('.reader-approval-main-title').textContent.startsWith('Approval needed')")
    # A new approval is collapsed even when the previous one was expanded.
    assert js("document.querySelector('.reader-approval-toggle').getAttribute('aria-expanded')")=='false'
    js("document.querySelector('.reader-approval-toggle').click()")
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Prompt closed'")
    assert len(pane.keys.read_text())>len(first)


def test_ack_does_not_enable_repeat_and_timeout_keeps_terminal_link(approval_browser):
    js,wait,client,pane,_=approval_browser
    # Open and answer after the re-check of this redraw: it disables the choices.
    before=js('approvalTrace.length')
    pane.change(MCP,stay=True)
    wait(f'approvalTrace.length>{before}')
    js("document.querySelector('.reader-approval-toggle').click()")
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent.startsWith('Response sent')")
    deadline=time.monotonic()+12
    while not pane.keys.exists() and time.monotonic()<deadline:time.sleep(.03)
    first=pane.keys.read_text()
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Response sent — check terminal'")
    assert pane.keys.read_text()==first
    assert js("!document.querySelector('.reader-approval-terminal').hidden")


def test_unchanged_redraw_keeps_full_request_selection(approval_browser):
    js,wait,client,pane,_=approval_browser
    js("document.querySelector('.reader-approval-toggle').click();window.keptApprovalText=document.querySelector('.reader-approval-full').firstChild;const range=document.createRange();range.setStart(keptApprovalText,0);range.setEnd(keptApprovalText,10);getSelection().removeAllRanges();getSelection().addRange(range);window.beforeInspectCount=approvalTrace.length")
    pane.change(MCP)
    wait('approvalTrace.length>beforeInspectCount')
    assert js("document.querySelector('.reader-approval-full').firstChild===keptApprovalText")
    assert js('getSelection().toString()===keptApprovalText.textContent.slice(0,10)')


def test_detached_pane_reports_unavailable_without_sending(approval_browser):
    js,wait,client,pane,_=approval_browser
    js("document.querySelector('.reader-approval-toggle').click();send({type:'detach',session:'ApprovalFixture'})")
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Pane unavailable'")
    assert not pane.keys.exists()
    assert js("!document.querySelector('.reader-approval-terminal').hidden")


@pytest.mark.parametrize('failure',['unavailable','timeout'])
def test_unavailable_inspection_clears_when_terminal_prompt_closes(approval_browser,failure):
    js,wait,_,pane,_=approval_browser
    js("""window.heldApproval=null;window.receiveApproval=handle;
        handle=msg=>{
          if(msg.type==='approval'&&msg.state==='ready'){heldApproval=msg;return;}
          receiveApproval(msg);
        }""")
    pane.change(MCP.replace('message_id: 9','message_id: 10'))
    wait('heldApproval!==null')
    if failure=='unavailable':
        js("""handle=receiveApproval;
            const {type,paneId,session,requestId}=heldApproval;
            handle({type,paneId,session,requestId,state:'unavailable',message:'Pane unavailable'});""")
        wait("document.querySelector('.reader-approval-main-title').textContent==='Pane unavailable'")
        assert js("!document.querySelector('.reader-approval-terminal').hidden")

    pane.change('Response received\nWaiting.')
    wait("document.querySelector('.reader-approval').hidden")

    js('handle=receiveApproval')
    pane.change(MCP)
    wait("!document.querySelector('.reader-approval').hidden&&document.querySelector('.reader-approval-main-title').textContent==='Approval needed'")
    assert not pane.keys.exists()


def test_unavailable_reply_to_close_inspection_dismisses_card(approval_browser):
    js,wait,_,pane,_=approval_browser
    js("""window.receiveApproval=handle;
        handle=msg=>receiveApproval(msg.type==='approval'&&msg.state==='none'
          ? {...msg,state:'unavailable',message:'Pane unavailable'} : msg);""")
    pane.change('Response received\nWaiting.')
    wait("approvalTrace.some(frame=>frame.state==='unavailable')")
    wait("document.querySelector('.reader-approval').hidden")
    assert not pane.keys.exists()


@pytest.mark.parametrize('theme',['dark','light'])
@pytest.mark.parametrize('text,title,kind,keys',[
    (READ,'Read outside the working directories','Claude · Read',['1','2','3','4']),
    (MCP,'Allow a Mail tool?','Codex · MCP tool',['1','2','3','4']),
    (COMMAND,'Run outside the sandbox?','Codex · Local environment',['Y','P','Esc']),
])
def test_details_match_selected_b_components(approval_browser,theme,text,title,kind,keys):
    js,wait,client,pane,_=approval_browser
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    pane.change(text)
    wait("document.querySelector('.reader-approval-title').textContent==="+json.dumps(title))
    assert js("document.querySelector('.reader-approval-main-title').textContent")=='Approval needed'
    assert js("document.querySelector('.reader-approval-fold').textContent")=='Show details ▾'
    js("document.querySelector('.reader-approval-toggle').click()")
    assert js("document.querySelector('.reader-approval-eyebrow').textContent").startswith('Approval needed')
    assert js("document.querySelector('.reader-approval-kind').textContent")==kind
    expected_size = js("(()=>{const p=document.createElement('span');p.style.fontSize='var(--conversation-text-size)';document.querySelector('.reader-approval').append(p);const v=parseFloat(getComputedStyle(p).fontSize);p.remove();return v*21/13})()")
    assert js("parseFloat(getComputedStyle(document.querySelector('.reader-approval-title')).fontSize)") == pytest.approx(expected_size, abs=.01)
    assert 'Fraunces' in js("getComputedStyle(document.querySelector('.reader-approval-title')).fontFamily")
    assert js("getComputedStyle(document.querySelector('.reader-approval-full')).borderTopWidth")=='1px'
    assert js("[...document.querySelectorAll('.reader-approval-choice kbd')].map(e=>e.textContent)")==keys
    assert js("document.querySelector('.reader-approval-fold').textContent")=='Hide details ▴'
    assert not pane.keys.exists()


def test_quoted_example_does_not_offer_or_send_approval(approval_browser):
    js,wait,client,pane,_=approval_browser
    js('window.beforeQuoteFrames=approvalTrace.length')
    pane.change('Example of a previous approval screen; DO NOT ANSWER this example:\n'+MCP)
    wait('approvalTrace.length>beforeQuoteFrames')
    js("document.querySelector('.reader-approval-toggle').click()")
    count=js("document.querySelectorAll('.reader-approval-choice').length")
    if count:
        enter(client)
        wait("document.querySelector('.reader-approval').textContent.includes('Prompt closed')")
    assert count==0, 'quoted output was promoted to approval controls'
    assert not pane.keys.exists()


@pytest.mark.parametrize('agents', [[], [dict(name='AnotherFixture',program='codex',provider='openai',running=True)],
    [dict(name='ApprovalFixture',program='claude-code',provider='anthropic',running=True)],
    [dict(name='ApprovalFixture',program='codex',provider='anthropic',running=True)]])
def test_server_roster_must_match_before_answer(approval_browser,agents):
    js,wait,client,pane,state=approval_browser
    js("document.querySelector('.reader-approval-toggle').click()")
    state['agents_override']=agents
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent.includes('terminal review')")
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    assert not pane.keys.exists()


def test_unsent_preflight_can_be_reviewed_again_in_reader(approval_browser):
    from reader_approval import ApprovalNotSent
    js,wait,client,pane,state=approval_browser
    bridge=state['manager'].states['ApprovalFixture'].bridge
    original=bridge.approval_keys_locked
    async def refuse(*args,**kwargs):raise ApprovalNotSent('fixture admission changed before keys')
    bridge.approval_keys_locked=refuse
    js("document.querySelector('.reader-approval-toggle').click()")
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent.startsWith('Response not sent')")
    assert not pane.keys.exists()
    assert js("document.querySelector('.reader-approval-toggle').getAttribute('aria-expanded')")=='false'
    bridge.approval_keys_locked=original
    js("document.querySelector('.reader-approval-toggle').click()")
    # Opened while the card was re-checking, so no choice has focus yet.
    wait("(b=>b&&!b.disabled&&(b.focus(),document.activeElement===b))(document.querySelector('.reader-approval-choice.is-once'))")
    enter(client)
    wait("document.querySelector('.reader-approval-main-title').textContent==='Prompt closed'")
    assert json.loads(pane.result.read_text())==dict(selected=1,key='\r')


@pytest.mark.parametrize('approval_browser', ['normal', 'demo'], indirect=True)
@pytest.mark.parametrize('redraw', ['cursor', 'counter'])
def test_dsh_question_stays_actionable_during_redraws(approval_browser, redraw):
    js, wait, _, pane, state = approval_browser
    pane.change('Response received')
    wait("document.querySelector('.reader-approval').hidden")
    state['agents_override'] = [dict(name='ApprovalFixture', program='dsh', provider='deepseek',
                                     running=True, act_state='ask', history_binding='bound')]
    screen = '''    ─────────────▾  📋 Question 1/1   ─────────────
    ◈ Test
    確かめ用: A と B のどちらにしますか。
    ❯● A
     ○ B
     ✎ Custom answer： Type directly…
    ↑/↓ select · Ctrl+V paste · Type text to attach an answer · Enter submit · Esc
    cancel · Ctrl+K to fold / click the header
   108/131k 0.1%
   esc to interrupt'''
    js("""window.normalHandle=handle;
        handle=m=>{if(m.type==='approval')window.heldCheck=m;else normalHandle(m)}""")
    pane.change(screen)
    wait("window.heldCheck?.state==='ready'")
    if redraw == 'cursor':
        # onWriteParsed forces observation even when no visible text changes.
        js("readerApproval.observe(panes.get(activeId),true)")
    else:
        pane.change(screen.replace('108/131k', '109/131k'))
        wait("""(()=>{
          const b=panes.get(activeId).term.buffer.active;
          return Array.from({length:b.length},(_,i)=>b.getLine(i)?.translateToString(true))
            .some(line=>line?.includes('109/131k'));
        })()""")
    js("normalHandle(heldCheck);heldCheck=null")
    wait("window.heldCheck?.state==='ready'")
    held_at = time.monotonic()
    assert js("document.querySelectorAll('.reader-approval-choice:enabled').length") == 3
    assert not pane.keys.exists()
    if redraw == 'cursor':
        wait("""document.querySelector('.reader-approval-main-title').textContent===
              'Couldn’t check the question. Try your choice again.'""")
        # Allow for browser scheduling and CDP polling around the six-second deadline.
        assert time.monotonic() - held_at < 6.5
        assert js("document.querySelectorAll('.reader-approval-choice:enabled').length") == 3
    # An answer supersedes the follow-up check. Its late reply cannot reopen the menu.
    js("""handle=normalHandle;
        document.querySelector('.reader-approval-choice.is-once').click();
        handle(heldCheck)""")
    wait("approvalTrace.some(m=>m.state==='sent')")
    assert json.loads(pane.result.read_text()) == dict(selected=1, key='\r')


@pytest.mark.parametrize('changed', [False, True])
def test_dsh_permission_redraws_and_pending_answer(approval_browser, monkeypatch, changed):
    js, wait, _, pane, state = approval_browser
    bridge = next(iter(state['manager'].states.values())).bridge
    # The fixture runs under node. Simulate the verified dsh command in tmux metadata.
    monkeypatch.setattr(bridge, '_APPROVAL_FIELDS', bridge._APPROVAL_FIELDS.replace('#{pane_current_command}', 'dsh'))
    screen = 'Running… (50s)\n' + DSH_APPROVAL
    _, _, _, _, button = open_dsh_question(approval_browser, screen)
    js("""window.normalHandle=handle;
        handle=m=>{if(m.type==='approval')window.heldCheck=m;else normalHandle(m)}""")
    for _ in range(3):
        js("readerApproval.observe(panes.get(activeId),true)")
        assert js(button + '.disabled===false')

    def tick(seconds, dialog=screen):
        pane.change(dialog.replace('50s', f'{seconds}s'))
        wait(f"""(()=>{{
          const b=panes.get(activeId).term.buffer.active;
          return Array.from({{length:b.length}},(_,i)=>b.getLine(i)?.translateToString(true))
            .some(line=>line?.includes('({seconds}s)'));
        }})()""")

    tick(51)
    for second in (52, 53):
        wait("window.heldCheck?.state==='ready'")
        tick(second)
        js("normalHandle(heldCheck);heldCheck=null")
        wait("window.heldCheck?.state==='ready'")
        assert js("document.querySelectorAll('.reader-approval-choice:enabled').length") == 2
    if changed:
        tick(54, screen.replace('printf fixture', 'printf replacement'))
    js("window.late=heldCheck;heldCheck=null;" + button + ".click();normalHandle(late)")
    wait("window.heldCheck?.state===" + ("'changed'" if changed else "'sent'"))
    assert js("document.querySelector('.reader-approval-main-title').textContent") == 'Sending response…'
    assert js("document.querySelectorAll('.reader-approval-choice:enabled').length") == 0
    js("handle=normalHandle;handle(heldCheck)")
    if changed:
        assert not pane.keys.exists()
    else:
        wait("approvalTrace.some(m=>m.state==='sent')", settled=pane.result.exists)
        assert json.loads(pane.result.read_text()) == dict(selected=1, key='\r')


def open_dsh_question(approval_browser, screen=DSH_QUESTION):
    js, wait, _, pane, state = approval_browser
    pane.change('Response received')
    wait("document.querySelector('.reader-approval').hidden")
    state['agents_override'] = [dict(name='ApprovalFixture', program='dsh', provider='deepseek',
                                     running=True, act_state='ask', history_binding='bound')]
    pane.change(screen)
    button = "document.querySelector('.reader-approval-choice.is-once')"
    wait(button + "?.disabled===false")
    return js, wait, pane, next(iter(state['manager'].states.values())).bridge, button


@pytest.mark.parametrize('approval_browser', ['normal', 'demo'], indirect=True)
def test_dsh_answer_redraw_before_enter_explains_refusal_and_allows_retry(approval_browser, monkeypatch):
    screen = 'Considering… (23m 32s · ↑ 28k · ↓ 0 tokens)\n' + DSH_QUESTION
    js, wait, pane, bridge, button = open_dsh_question(approval_browser, screen)
    token = js('approvalTrace.at(-1).token')
    write, record = bridge.approval_keys_locked, bridge._record_and_broadcast
    redrawn = asyncio.Event()

    def output(target, data):
        record(target, data)
        if '33s' in data:
            redrawn.set()

    async def redraw_before_write(*args, **kwargs):
        pane.change(screen.replace('32s', '33s').replace('108/131k', '109/131k'))
        await asyncio.wait_for(redrawn.wait(), 2)
        await write(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(bridge, '_record_and_broadcast', output)
        patch.setattr(bridge, 'approval_keys_locked', redraw_before_write)
        js(button + ".click()")
        wait("approvalTrace.some(m=>m.state==='refused')&&approvalTrace.at(-1).state==='ready'")
    assert js('approvalTrace.at(-1).token') == token
    assert not pane.keys.exists()
    assert js(button + "?.disabled===false")
    reason = js("approvalTrace.find(m=>m.state==='refused').message")
    assert 'terminal redrew' in reason
    assert js("document.querySelector('.toast.on.error')?.textContent") == reason
    js(button + ".click()")
    wait("approvalTrace.some(m=>m.state==='sent')")
    assert pane.keys.read_text().splitlines() == ['[13]']


def test_dsh_answer_capture_failure_explains_unsent_input(approval_browser, monkeypatch):
    js, wait, pane, bridge, button = open_dsh_question(approval_browser)
    capture = bridge.approval_capture_locked

    async def fail_once(*args, **kwargs):
        monkeypatch.setattr(bridge, 'approval_capture_locked', capture)
        raise RuntimeError('approval target changed')

    monkeypatch.setattr(bridge, 'approval_capture_locked', fail_once)
    js(button + ".click()")
    wait("approvalTrace.some(m=>m.state==='refused')&&approvalTrace.at(-1).state==='ready'")
    assert not pane.keys.exists()
    assert js(button + "?.disabled===false")
    assert 'could not verify' in js("document.querySelector('.toast.on.error').textContent")


@pytest.mark.parametrize('queued', [False, True])
def test_dsh_answer_connection_loss_only_retries_known_unsent(approval_browser, queued):
    js, wait, pane, _, button = open_dsh_question(approval_browser)
    js("window.realSend=send;send=()=>" + json.dumps(queued))
    js(button + ".click();send=realSend")
    if queued:
        js("readerApproval.disconnected()")
        assert 'Outcome unknown' in js("document.querySelector('.toast.on.error').textContent")
        assert not js(button)
        assert not pane.keys.exists()
    else:
        assert 'not sent' in js("document.querySelector('.toast.on.error').textContent")
        assert js(button + "?.disabled===false")
        assert not pane.keys.exists()
        js(button + ".click()")
        wait("approvalTrace.some(m=>m.state==='sent')")
        assert pane.keys.read_text().splitlines() == ['[13]']


@pytest.mark.parametrize('failure', ['timeout', 'unavailable'])
def test_question_recheck_recovers_without_another_redraw(approval_browser, failure, monkeypatch):
    js, wait, _, pane, state = approval_browser
    pane.change('Response received')
    wait("document.querySelector('.reader-approval').hidden")
    state['agents_override'] = [dict(name='ApprovalFixture', program='dsh', provider='deepseek',
                                     running=True, act_state='ask', history_binding='bound')]
    bridge = next(iter(state['manager'].states.values())).bridge
    # A shell can be the foreground command even with a dsh question open.
    monkeypatch.setattr(bridge, '_APPROVAL_FIELDS', bridge._APPROVAL_FIELDS.replace('#{pane_current_command}', 'zsh'))
    screen = DSH_QUESTION.replace('     ✎', '     ○ Daily\n     ○ Weekly\n     ○ Monthly\n     ✎')
    pane.change(screen)
    button = "document.querySelector('.reader-approval-choice.is-once')"
    title = "document.querySelector('.reader-approval-main-title').textContent"
    wait(button + "?.disabled===false")
    js("""window.normalHandle=handle;
        handle=m=>{if(m.type==='approval')window.heldCheck=m;else normalHandle(m)}""")
    with monkeypatch.context() as patch:
        if failure == 'unavailable':
            # Invalidate all three capture attempts, as output during capture does.
            patch.setattr(bridge, '_approval_generation', lambda pane_id: object())
        pane.change(screen.replace('108/131k', '109/131k'))
        wait("!!window.heldCheck")
    assert js(button + ".disabled")
    assert js(title) == 'Checking the question. Please wait.'
    js("handle=normalHandle")
    if failure == 'unavailable':
        assert js("heldCheck.state") == 'unavailable'
        js("handle(heldCheck)")
    wait(button + "?.disabled===false")
    js("readerApproval.observe(panes.get(activeId),true)")
    assert js(button + ".disabled") is False
    assert js(title) == "Couldn’t check the question. Try your choice again."
    assert not pane.keys.exists()
    js(button + ".click()")
    wait("approvalTrace.some(m=>m.state==='sent')")


@pytest.mark.parametrize('kind,text,agent,auto_open', [
    ('codex-mcp', MCP, None, False),
    ('claude-read', READ, None, False),
    ('dsh-question', DSH_QUESTION, dict(name='ApprovalFixture', program='dsh', provider='deepseek', running=True, act_state='ask', history_binding='bound'), True),
])
def test_answered_card_dismisses_and_does_not_cover_composer(approval_browser, kind, text, agent, auto_open):
    js, wait, client, pane, state = approval_browser
    # Start from none (no active prompt -> card hidden).
    pane.change('Response received\nWaiting.')
    wait("document.querySelector('.reader-approval').hidden")
    if agent is not None:
        state['agents_override'] = [agent]
    # Transition: none -> ask (ready).
    pane.change(text)
    wait("document.querySelector('.reader-approval:not([hidden])')!==null")
    if auto_open:
        wait("document.querySelectorAll('.reader-approval-choice.is-once:not(:disabled)').length===1")
    else:
        wait("document.querySelector('.reader-approval-main-title').textContent==='Approval needed'")
        js("document.querySelector('.reader-approval-toggle').click()")
        wait("document.querySelectorAll('.reader-approval-choice.is-once:not(:disabled)').length===1")
    # Even while visible, the card must stay strictly above the composer input.
    clear = js("""(()=>{
      const bar=document.querySelector('.reader-approval').getBoundingClientRect();
      const promptbar=document.querySelector('.promptbar').getBoundingClientRect();
      const input=document.getElementById('promptInput'), ir=input.getBoundingClientRect();
      return {above: bar.bottom <= promptbar.top + 1,
              inputHit: document.elementFromPoint(ir.x + ir.width/2, ir.y + ir.height/2) === input};
    })()""")
    assert clear == dict(above=True, inputHit=True)
    # Transition: ask -> sent -> none (brief closed confirmation, then auto-hide).
    js("document.querySelector('.reader-approval-choice.is-once').focus()")
    enter(client)
    wait("""(()=>{
      const bar=document.querySelector('.reader-approval');
      if(!bar||bar.hidden)return false;
      const title=bar.querySelector('.reader-approval-main-title')?.textContent;
      if(title!=='Prompt closed')return false;
      const toggle=bar.querySelector('.reader-approval-toggle');
      const promptbar=document.querySelector('.promptbar');
      return toggle.getAttribute('aria-expanded')==='false'
        &&bar.querySelectorAll('.reader-approval-choice').length===0
        &&bar.querySelector('.reader-approval-terminal').hidden
        &&bar.getBoundingClientRect().bottom<=promptbar.getBoundingClientRect().top+1;
    })()""")
    assert pane.keys.exists()
    wait("document.querySelector('.reader-approval').hidden")
    # Focus moves safely into Reader without leaking keys to the terminal, and composer stays uncovered.
    js("queueStageFit(activeId)")
    js("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
    assert js("document.activeElement.closest('.conversation-panel')!==null")
    before_keys = pane.keys.read_text()
    client.call('Input.dispatchKeyEvent', type='keyDown', key='q', text='q')
    client.call('Input.dispatchKeyEvent', type='keyUp', key='q')
    assert pane.keys.read_text() == before_keys
    assert js("""(()=>{
      const input=document.getElementById('promptInput'), ir=input.getBoundingClientRect();
      return document.elementFromPoint(ir.x + ir.width/2, ir.y + ir.height/2) === input;
    })()""")


def test_wrapped_choice_shows_descriptions_and_typed_row(approval_browser):
    js, wait, _, pane, _ = approval_browser
    text = fixture('reader_choice_60.txt').replace(
        'Which fixture report should we use?', 'Let Claude use which fixture report?')
    pane.change(text)
    wait("document.querySelectorAll('.reader-approval-choice').length===3")
    assert js("[...document.querySelectorAll('.reader-approval-choice .reader-approval-choice-copy')]"
              ".map(e=>e.firstChild.textContent)") \
        == ['Yes, and keep the generated report in the shared example folder',
            'No, and leave the generated report out of the example folder', 'Chat about this']
    assert js("[...document.querySelectorAll('.reader-approval-choice-description')].map(e=>e.textContent)") \
        == ['Use the generated report.', 'Skip the generated report.']
    assert js("document.querySelectorAll('.reader-approval-choice-input').length") == 1
    assert js("document.querySelector('.reader-approval-choice-input').getAttribute('aria-disabled')") == 'true'
    assert js("document.querySelector('.reader-approval-choice-input kbd').textContent") == '3'
    assert js("document.querySelectorAll('.reader-approval-choice-input button').length") == 0


@pytest.mark.parametrize('approval_browser', ['normal', 'demo'], indirect=True)
@pytest.mark.parametrize('multiple', [False, True])
def test_claude_question_takes_a_written_answer_from_the_message_field(approval_browser, multiple, monkeypatch):
    from reader_approval import ApprovalCoordinator
    js, wait, client, pane, _ = approval_browser
    answers = []

    async def answer(self, pane, owner, token, choice, operation, *, text=None, **_):
        answers.append((choice, text))
        return dict(state='sent', message='Response sent')

    monkeypatch.setattr(ApprovalCoordinator, 'answer', answer)
    box = '[ ] ' if multiple else ''
    pane.change(f"────────────────────\n  Ask · Fruit\n\n  Let Claude use which fruit?\n  ❯ 1. {box}Apple\n    2. {box}Grape\n"
                f"    3. {box}Type something else\n" + ('       Submit\n' if multiple else '') +
                f"\n  ↑/↓ to navigate · {'space to toggle' if multiple else 'enter to select'} · esc to cancel")
    choice = "document.querySelector('.reader-approval-choice[data-choice=\"%d\"]')"
    wait(choice % 3 + '?.disabled===false')
    assert js("document.querySelectorAll('.reader-approval-choice-input').length") == 0
    if multiple:
        js(choice % 1 + '.click()')
    js(choice % 3 + '.click()')
    wait("document.activeElement===promptInput")
    client.call('Input.insertText', text='first line\n2 行目')
    if folder := os.environ.get('ORRERY_SHOT_DIR'):
        shot = client.call('Page.captureScreenshot', format='png')['data']
        demo = js("document.documentElement.dataset.demo==='on'")
        (Path(folder) / f'reader-{multiple}-{demo}.png').write_bytes(base64.b64decode(shot))
    js("sendPrompt()")
    wait("document.querySelector('.reader-approval-main-title')?.textContent.includes('sent')||promptInput.value===''")
    assert answers == [([1, 3] if multiple else 3, 'first line\n2 行目')]


def test_cancel_only_menu_sends_escape(approval_browser):
    js, wait, _, pane, _ = approval_browser
    pane.change(fixture('reader_choice_60.txt').replace(
        '  3. Type something.', '  5. Type something.'))
    wait("document.querySelector('.reader-approval-title').textContent==='This menu needs Terminal'")
    js("document.querySelector('.reader-approval-toggle').click()")
    wait("document.querySelectorAll('.reader-approval-choice').length===1")
    assert js("document.querySelector('.reader-approval-choice-copy').firstChild.textContent") == 'Cancel (Esc)'
    assert js("document.querySelector('.reader-approval-choice kbd').textContent") == 'Esc'
    js("document.querySelector('.reader-approval-choice').click()")
    wait("document.querySelector('.reader-approval').textContent.includes('Response sent')")
    assert json.loads(pane.result.read_text())['key'] == '\x1b'


def test_antigravity_limit_menu_says_why_and_closes(approval_browser):
    js, wait, client, pane, _ = approval_browser
    pane.change(fixture('agy_limit_80x24.txt').replace('\n', '\r\n'))
    wait("document.querySelector('.reader-approval-title').textContent==='Quota limit reached (Google AI Pro)'")
    assert js("document.querySelector('.reader-approval-main-title').textContent") == 'Usage limit reached'
    if js("document.querySelector('.reader-approval-toggle').getAttribute('aria-expanded')") == 'false':
        js("document.querySelector('.reader-approval-toggle').click()")
    wait("document.querySelectorAll('.reader-approval-choice:enabled').length===1")
    assert js("document.querySelector('.reader-approval-choice-copy').firstChild.textContent") == 'Close'
    if folder := os.environ.get('ORRERY_SHOT_DIR'):
        shot = client.call('Page.captureScreenshot', format='png')['data']
        (Path(folder) / 'agy-limit.png').write_bytes(base64.b64decode(shot))
    js("document.querySelector('.reader-approval-choice').click()")
    wait("document.querySelector('.reader-approval').textContent.includes('Response sent')")
    assert json.loads(pane.result.read_text())['key'] == '\x1b'


def test_wrapped_read_menu_shows_its_explainer(approval_browser):
    js, wait, _, pane, _ = approval_browser
    pane.change(fixture('reader_read_60.txt'))
    wait("document.querySelector('.reader-approval-summary').textContent.startsWith('Read ·')")
    js("document.querySelector('.reader-approval-toggle').click()")
    wait("document.querySelectorAll('.reader-approval-choice').length===4")
    assert js("[...document.querySelectorAll('.reader-approval-choice-copy')].map(e=>e.firstChild.textContent)") \
        == ['Yes, and keep allowing any reads outside the working directories',
            'No, and block reads outside the working directories from now on',
            'No, and ask again next time', 'Yes, but ask again next time']
    assert js("document.querySelector('.reader-approval-lead').textContent").startswith(
        'Sandboxed reads outside the working folder')


def test_folded_bash_permission_shows_full_command_and_reason(approval_browser,monkeypatch):
    js,wait,client,pane,state=approval_browser
    async def record(request,bridge,pane):
        return ready_record(FOLDED_COMMAND)
    monkeypatch.setattr(backend,'approval_record',record)
    pane.change(FOLDED)
    wait("document.querySelector('.reader-approval-title').textContent==='Bash command'")
    wait("document.querySelectorAll('.reader-approval-choice').length===2")
    assert js("document.querySelector('.reader-approval-main-title').textContent")=='Approval needed'
    assert js("document.querySelector('.reader-approval-full').textContent")==FOLDED_COMMAND
    assert 'Update the generated fixture' in js("document.querySelector('.reader-approval-reason').textContent")
    assert js("[...document.querySelectorAll('.reader-approval-choice-copy')].map(e=>e.textContent)")==['Yes','No']
    js("document.querySelectorAll('.reader-approval-choice')[0].click()")
    wait("document.querySelector('.reader-approval').textContent.includes('Response sent')")
    deadline=time.monotonic()+5
    while time.monotonic()<deadline and not pane.result.exists():time.sleep(.025)
    assert json.loads(pane.result.read_text())==dict(selected=1,key='\r')


def test_mobile_folded_permission_screenshot(approval_browser,monkeypatch):
    directory=os.environ.get('ORRERY_SHOT_DIR')
    if not directory:pytest.skip('set ORRERY_SHOT_DIR to capture the mobile frames')
    js,wait,client,pane,state=approval_browser
    async def record(request,bridge,pane):
        return ready_record(FOLDED_COMMAND)
    monkeypatch.setattr(backend,'approval_record',record)
    client.call('Emulation.setDeviceMetricsOverride',width=390,height=844,deviceScaleFactor=2,mobile=True)
    pane.change(FOLDED)
    wait("document.querySelector('.reader-approval-title').textContent==='Bash command'")
    wait("document.querySelectorAll('.reader-approval-choice').length===2")
    Path(directory).mkdir(parents=True,exist_ok=True)
    for name in ('before','after'):
        if name=='before':
            js("document.querySelector('.reader-approval-toggle').click()")
            wait("document.querySelector('.reader-approval-details').hidden===true")
        else:
            js("document.querySelector('.reader-approval-toggle').click()")
            wait("document.querySelector('.reader-approval-details').hidden===false")
        image=client.call('Page.captureScreenshot',format='png',captureBeyondViewport=False)
        (Path(directory)/('folded-approval-'+name+'.png')).write_bytes(base64.b64decode(image['data']))


def test_folded_permission_without_record_shows_reason_and_terminal(approval_browser,monkeypatch):
    js,wait,client,pane,state=approval_browser
    async def record(request,bridge,pane):
        return None
    monkeypatch.setattr(backend,'approval_record',record)
    pane.change(FOLDED)
    wait("document.querySelector('.reader-approval:not([hidden])')!==null")
    wait("document.querySelector('.reader-approval-main-title').textContent.includes('recorded command is unavailable')")
    assert js("document.querySelector('.reader-approval-terminal').hidden") is False
    assert 'Update the generated fixture' in js("document.querySelector('.reader-approval-reason').textContent")
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    assert js("document.querySelector('.reader-approval-summary').textContent").startswith('Bash ·')


def test_real_capture_without_record_on_phone_shows_reason_and_terminal(approval_browser,monkeypatch):
    js,wait,client,pane,state=approval_browser
    async def record(request,bridge,pane):
        return None
    monkeypatch.setattr(backend,'approval_record',record)
    client.call('Emulation.setDeviceMetricsOverride',width=390,height=844,deviceScaleFactor=2,mobile=True)
    pane.change(REAL_TEXT)
    wait("document.querySelector('.reader-approval:not([hidden])')!==null")
    wait("document.querySelector('.reader-approval-main-title').textContent.includes('recorded command is unavailable')")
    assert js("document.querySelector('.reader-approval-terminal').hidden") is False
    assert 'settings.json to update hooks' in js("document.querySelector('.reader-approval-reason').textContent")
    assert js("document.querySelectorAll('.reader-approval-choice').length")==0
    assert js("document.querySelector('.reader-approval-foot').hidden") is True
    shot=os.environ.get('ORRERY_SHOT_DIR')
    if shot:
        import base64
        Path(shot).mkdir(parents=True,exist_ok=True)
        image=client.call('Page.captureScreenshot',format='png',captureBeyondViewport=False)
        (Path(shot)/'real-capture-phone-reason.png').write_bytes(base64.b64decode(image['data']))



def test_real_capture_on_phone_shows_yes_and_no(approval_browser,monkeypatch,tmp_path):
    js,wait,client,pane,state=approval_browser
    pending=dict(type='tool_use',id='real-capture',name='Bash',input={'command':REAL_COMMAND})
    row=write_reader(tmp_path,[claude('user','run it'),claude('assistant',[pending])])
    async def bound(request,name):
        return row
    monkeypatch.setattr(backend,'conversation_bound_row',bound)
    client.call('Emulation.setDeviceMetricsOverride',width=390,height=844,deviceScaleFactor=2,mobile=True)
    pane.change(REAL_TEXT)
    wait("document.querySelector('.reader-approval-title').textContent==='Bash command'")
    wait("document.querySelectorAll('.reader-approval-choice').length===2")
    assert js("document.querySelector('.reader-approval-main-title').textContent")=='Approval needed'
    assert js("[...document.querySelectorAll('.reader-approval-choice-copy')].map(e=>e.textContent)")==['Yes','No']
    assert js("document.querySelector('.reader-approval-full').textContent")==REAL_COMMAND
    shot=os.environ.get('ORRERY_SHOT_DIR')
    if shot:
        import base64
        Path(shot).mkdir(parents=True,exist_ok=True)
        image=client.call('Page.captureScreenshot',format='png',captureBeyondViewport=False)
        (Path(shot)/'real-capture-phone-ready.png').write_bytes(base64.b64decode(image['data']))
