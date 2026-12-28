"""Exercise roster restarts in the browser against a disposable HTTP API."""

import asyncio
import json
import os
from pathlib import Path
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bridge"))
from session_actions import SessionActions
from tools.theme_axis_browser_test import _WebSocket


def agent(name, category='agent', **options):
    return {'name': name, 'category': category, 'running': category == 'agent',
            'task': 'Preview task', 'act_state': 'wait', **options}


CHILD = dict(harness_kind='codex', parent_state='child', history_binding='bound',
             computer_use='off', browser_use=False)
SID = '01234567-1234-1234-1234-012345678901'
ACTIVE_SID = '11234567-1234-1234-1234-012345678901'
ACTIVE = agent('CopperFixture', **CHILD, created=123456, history_session_id=ACTIVE_SID,
               resume_capability='not_required')
HUSK = ACTIVE | {'category': 'finished', 'running': False, 'resume_capability': 'ready'}
EXITED = HUSK | {'category': 'gone', 'created': 0}
STOPPED = agent('QuartzFixture', 'finished', **CHILD, history_session_id=SID, resume_capability='ready')
RESUME_COMPUTER = {'computer_use': {'value': 'off', 'can_change': True, 'action': 'resume'}}
RESUMABLE = agent('SlateFixture', 'gone', **CHILD, retired=False, history_session_id=SID, resume_capability='ready',
                  permission_controls=RESUME_COMPUTER)
RETIRED_CHILD = RESUMABLE | {'name': 'RetiredFixture', 'category': 'retired', 'retired': True,
                             'harness_kind': 'dsh', 'parent_agent': ACTIVE['name']}
RETIRED_BY_CATEGORY = agent('ArchiveFixture', 'retired', permission_controls=RESUME_COMPUTER)
RETIRED_BY_FLAG = agent('RetiredFlagFixture', 'finished', retired=True)
FINISHED_APP = agent('DesktopFixture', 'finished', surface='codex-app')
PERSISTENT = agent('BeaconFixture', **CHILD, lifecycle='persistent')
CONVERSATION = agent('AmberFixture', mail_status='unavailable', browser_use=True, computer_use='off')
TOP_SID = '21234567-1234-1234-1234-012345678901'
TOP_RESUMABLE_SID = '31234567-1234-1234-1234-012345678901'
TOP = ACTIVE | {'name': 'IndigoFixture', 'parent_state': 'top', 'history_session_id': TOP_SID,
                'permission_resume_supported': True}
TOP_EXITED = TOP | {'category': 'gone', 'running': False, 'created': 0, 'resume_capability': 'ready'}
TOP_RESUMABLE = TOP_EXITED | {'name': 'JadeFixture', 'history_session_id': TOP_RESUMABLE_SID}
TOP_DIRECT = TOP | {'name': 'OpalFixture', 'permission_resume_supported': False,
                    'permission_resume_reason': 'No saved launch settings; use Resume'}


@pytest.fixture
def roster(request, monkeypatch):
    cdp = os.environ.get('ORRERY_CDP_URL')
    if not cdp:
        pytest.skip('set ORRERY_CDP_URL to an existing test browser')
    monkeypatch.setattr('session_actions.WAIT_SECONDS', 1.2)
    monkeypatch.setattr('session_actions.WAIT_STEP', 0.035)
    live = [ACTIVE, PERSISTENT, CONVERSATION, TOP, TOP_DIRECT]
    state = {'trace': [], 'checks': [], 'stop_checks': [], 'failures': {}, 'retired': [],
             'finished_shell_present': True,
             'api': getattr(request, 'param', 45)}
    history = [STOPPED, RESUMABLE, TOP_RESUMABLE, RETIRED_CHILD, RETIRED_BY_CATEGORY, RETIRED_BY_FLAG, FINISHED_APP]

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / 'bridge'), **kwargs)

        def log_message(self, *_):
            pass

        def answer(self, data, status=200):
            raw = json.dumps(data).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = urlsplit(self.path)
            if path.path == '/telemetry/agents':
                if path.query != 'scope=live':
                    if self.headers.get('X-Fixture-Stop-Check') == '1':
                        row = state['stop_checks'].pop(0) if state['stop_checks'] else EXITED
                        state['trace'].append(('history', row['category']))
                        self.answer({'agents': [row, *history]})
                        return
                    rows = history if state['finished_shell_present'] else [
                        row for row in history if row['name'] != STOPPED['name']
                    ]
                    asked = parse_qs(path.query).get('name')
                    state.setdefault('reads', []).append(asked[0] if asked else 'everyone')
                    if asked and state.get('one_agent_fails'):
                        self.answer({'error': 'dashboard slow'}, 502)
                        return
                    self.answer({'agents': [row for row in [*live, *rows] if not asked or row['name'] == asked[0]]})
                    return
                status, rows = state['checks'].pop(0) if state['checks'] else (200, live)
                state['trace'].append(('roster', status, [row['category'] for row in rows]))
                self.answer({'agents': rows, 'retired': state['retired']} if status == 200 else
                            {'error': 'dashboard slow' if status == 502 else 'busy'}, status)
            elif path.path == '/api/version':
                self.answer({'api': state['api']})
            elif path.path.startswith(('/api/', '/telemetry/')):
                self.answer({'prefs': {}, 'messages': [], 'spawn': []})
            else:
                super().do_GET()

        def dashboard_write(self, path, body):
            state['trace'].append((path, body))
            action = '/api/jump:check' if body.get('check_only') else path
            error = state['failures'].get((action, body['session']))
            if error:
                details = error if isinstance(error, dict) else {'error': error}
                return {'ok': False, **details}
            if body.get('check_only'):
                return {'ok': True, 'action': 'validated'}
            if path == '/api/jump' and 'permission' in body:
                return {'ok': True, 'action': 'resumed', 'tools_changed': True,
                        'warning': state.get('permission_warning')}
            return {'ok': True}

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path != '/telemetry/session-action':
                answer = self.dashboard_write(self.path, body)
                if self.path == '/api/exit' and state.get('bulk_confirmed'):
                    answer['stopped'] = True
                self.answer(answer, 200 if answer['ok'] else 409)
                return

            exited = False

            async def dashboard(path, payload=None, *, timeout):
                nonlocal exited
                if path == '/api/version':
                    return {'api': state['api']}
                if path == '/api/agents?name=' + body['session']:
                    if not body['expected']['running'] and not exited:
                        overrides = state.get('history_view_overrides', {})
                        return {'agents': live + [{**row, **overrides.get(row['name'], {})} for row in history]}
                    status, rows = state['checks'].pop(0) if state['checks'] else (200, live)
                    state['trace'].append(('roster', status, [row['category'] for row in rows]))
                    if status != 200:
                        raise TimeoutError
                    if exited and not any(row['name'] == body['session'] for row in rows):
                        stopped = state['stop_checks'].pop(0) if state['stop_checks'] else EXITED
                        state['trace'].append(('history', stopped['category']))
                        rows = [stopped, *history]
                    return {'agents': rows}
                answer = self.dashboard_write(path, payload)
                if path == '/api/exit' and answer['ok']:
                    exited = True
                return answer

            result = asyncio.run(SessionActions(dashboard).run(body['session'], body['action'], body['value'],
                                 api=body['api'], desktop_expected=body['expected']))
            self.answer(result, 200 if result['ok'] else 409)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request = urllib.request.Request(cdp + '/json/new?about:blank', method='PUT')
    with urllib.request.urlopen(request) as response:
        tab = json.load(response)
    client = _WebSocket(tab['webSocketDebuggerUrl'])
    client.call('Page.enable')
    client.call('Runtime.enable')
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setDeviceMetricsOverride', width=1200, height=800, deviceScaleFactor=1, mobile=False)
    client.call('Page.addScriptToEvaluateOnNewDocument', source="""
        localStorage.setItem('oc-first-flight-v1', JSON.stringify({seen:true,open:false}));
    """)

    def js(expression):
        result = client.call('Runtime.evaluate', expression=expression, returnByValue=True, awaitPromise=True)
        assert not result.get('exceptionDetails'), result.get('exceptionDetails')
        return result.get('result', {}).get('value')

    def wait(expression):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if js(expression):
                return
            time.sleep(.03)
        raise AssertionError(expression)

    js.client = client

    try:
        client.call('Page.navigate', url=f'http://127.0.0.1:{server.server_port}/cockpit.html')
        wait("typeof tiles!=='undefined'&&tiles.has('CopperFixture')")
        assert not js("tiles.has('QuartzFixture')")
        # Keep the incidental roster poll out of the trace. Reboot's reads carry an abort signal.
        js("""const fixtureFetch=window.fetch;
            window.fetch=(url,options)=>{
                if(url==='/telemetry/agents?scope=live'&&!options?.signal&&!window.fixturePollsAnswer)return new Promise(()=>{});
                if(url==='/telemetry/agents'&&options?.signal&&permissionChangeBusy){
                    options={...options,headers:{'X-Fixture-Stop-Check':'1'}};
                }
                return fixtureFetch(url,options);
            };
            rosterSelectBtn.click();""")
        wait("tiles.has('QuartzFixture')")
        js('loadPermissionApi()')
        state['trace'].clear()
        yield js, wait, state
    finally:
        urllib.request.urlopen(cdp + '/json/close/' + tab['id']).close()
        client.socket.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def jump(name):
    return '/api/jump', {'session': name, 'open_terminal': False, 'open': False}


@pytest.fixture
def historical_permission_roster(roster):
    """Give the permission controls historical rows independently of Select."""
    js, _, _ = roster
    rows = json.dumps([RESUMABLE, TOP_RESUMABLE])
    js(f"setRosterSelectMode(false);for(const row of {rows}){{currentAgents.push(row);tileFor(row)}}")
    return roster


@pytest.mark.parametrize('roster', [55], indirect=True)
def test_select_shows_only_agents_with_bulk_checkboxes(roster):
    js, wait, _ = roster
    history = json.dumps([row['name'] for row in (
        RESUMABLE, TOP_RESUMABLE, RETIRED_CHILD, RETIRED_BY_CATEGORY, RETIRED_BY_FLAG, FINISHED_APP,
    )])
    no_history = f"{history}.every(name=>!tiles.has(name))"

    js('rosterSelectBtn.click()')
    assert js(f"!rosterSelectMode&&tiles.has('CopperFixture')&&tiles.has('BeaconFixture')&&{no_history}")
    js('rosterSelectBtn.click()')
    wait("rosterSelectMode&&tiles.has('QuartzFixture')")
    assert not js("tiles.has('SlateFixture')")
    assert js(no_history)
    assert js("tiles.has('BeaconFixture')")
    assert js("[...tiles.values()].every(tile=>tile.getAttribute('aria-disabled')==='false')")
    assert js("getComputedStyle(tiles.get('QuartzFixture').querySelector('.bulk-check')).opacity==='1'")


def test_filter_selection_accumulates_message_recipients(roster):
    js, _, _ = roster
    js("""handleSessions(['CopperFixture','IndigoFixture']);rosterSelectBtn.click();rosterSearchBtn.click();
        rosterFilter.value='Copper';rosterFilter.dispatchEvent(new Event('input'));rosterSelectBtn.click()""")
    assert js("rosterFilter.offsetWidth>0&&rosterFilter.value==='Copper'&&tiles.get('IndigoFixture').classList.contains('filtered-out')")
    js("tiles.get('CopperFixture').click();rosterSearchBtn.click();rosterSearchBtn.click()")
    js("rosterFilter.value='Indigo';rosterFilter.dispatchEvent(new Event('input'));tiles.get('IndigoFixture').click()")
    js("rosterBulkMessage.click()")
    assert js("promptRecipients.names") == ['CopperFixture','IndigoFixture']


def test_filtered_out_targets_are_visible_and_removable_before_confirmation(roster):
    js, _, state = roster
    js("""tiles.get('CopperFixture').click();rosterSearchBtn.click();
        rosterFilter.value='Indigo';rosterFilter.dispatchEvent(new Event('input'));
        tiles.get('IndigoFixture').click();rosterBulkExit.click()""")
    assert js("tiles.get('CopperFixture').classList.contains('filtered-out')")
    assert js("Array.from(rosterBulkTargets.children,b=>b.offsetWidth&&b.textContent)") == ['CopperFixture','IndigoFixture']
    js("rosterBulkTargets.firstChild.click()")
    assert js("!bulkActionArmed&&rosterBulkTargets.textContent==='IndigoFixture'")
    assert state['trace'] == []


def test_persistent_recipients_are_message_only(roster):
    js, _, state = roster
    js("handleSessions(['BeaconFixture','CopperFixture']);tiles.get('BeaconFixture').click()")
    assert js("rosterBulkExit.disabled&&rosterBulkReboot.disabled&&!rosterBulkMessage.disabled")
    js("tiles.get('CopperFixture').click()")
    assert js("rosterBulkTargets.textContent.includes('Message only')")
    for button in ('rosterBulkExit','rosterBulkReboot'):
        js(button+".click()")
        assert js("rosterBulkTargets.textContent") == 'CopperFixture'
        js("rosterBulkMessage.click()")
        assert js("!bulkActionArmed&&rosterSelectMode&&rosterBulkTargets.textContent.includes('BeaconFixture')")
    js("rosterBulkMessage.click()")
    assert js("promptRecipients.names") == ['BeaconFixture','CopperFixture']
    assert state['trace'] == []


def test_bulk_confirmation_checks_session_and_stop_mode(roster):
    js, _, state = roster
    js("toggleBulkAgent('CopperFixture');rosterBulkExit.click()")
    js("currentAgentNamed('CopperFixture').created++;rosterBulkExit.click()")
    assert js("bulkActionArmed==='exit'&&!bulkActionBusy")
    js("""Object.assign(currentAgentNamed('CopperFixture'),{act_state:'work',exit_after_turn:true,exit_stop_now:true});
          rosterBulkExit.click()""")
    assert js("bulkActionArmed==='exit'&&!bulkActionBusy&&rosterBulkExitLabel.textContent.includes('stop now')")
    assert state['trace'] == []


def test_a_picked_box_stands_out_in_the_light_theme(roster):
    """An unpicked box had the dark theme's fill, so it looked like the picked one."""
    js, _, _ = roster
    js("OrreryColorTheme.setPreference('light');"
       "document.head.insertAdjacentHTML('beforeend','<style>.bulk-check{transition:none!important}</style>')")
    fill = """name=>{const box=tiles.get(name).querySelector('.bulk-check');
        const channels=getComputedStyle(box).backgroundColor.match(/[\\d.]+/g).map(Number);
        return Math.min(...channels.slice(0,3))}"""
    assert js(f"({fill})('CopperFixture')") > 200
    js("tiles.get('CopperFixture').click()")
    assert js("tiles.get('CopperFixture').classList.contains('bulk-selected')")
    assert js(f"({fill})('CopperFixture')") < 100
    assert js(f"({fill})('QuartzFixture')") > 200


def test_history_read_from_search_cannot_join_selection_without_a_session(roster):
    """A past row from 7d may be read, but selection keeps only live shells.

    The fixture starts in selection mode. Tell the page that only
    CopperFixture has a tmux session, read the 7d history (where the stopped
    QuartzFixture appears), then open selection again: the history row must not
    become a checkable bulk target.
    """
    js, wait, _ = roster
    js("setRosterSelectMode(false); handleSessions(['CopperFixture'])")
    js("toggleRosterSearch(true)")
    js("document.querySelector('#rosterPeriods [data-period=\"7d\"]').click()")
    wait("document.querySelectorAll('#rosterPast .agent.past').length>=1")
    assert js("Boolean(document.querySelector('#rosterPast .agent.past[data-past-name=\"QuartzFixture\"]'))")

    js("rosterSelectBtn.click()")
    wait("rosterSelectMode&&tiles.has('CopperFixture')")
    assert not js("tiles.has('QuartzFixture')")
    assert not js("bulkSelectedAgents.has('QuartzFixture')")


def test_finished_shell_is_removed_from_selection_when_its_session_closes(roster):
    js, _, _ = roster
    js("""handleSessions(['CopperFixture','QuartzFixture']);
          tiles.get('QuartzFixture').click()""")
    assert js("bulkSelectedAgents.has('QuartzFixture')")
    js("handleSessions(['CopperFixture'])")
    assert js("rosterSelectMode&&!tiles.has('QuartzFixture')&&!bulkSelectedAgents.has('QuartzFixture')")


def test_select_removes_a_finished_agent_retired_during_selection(roster):
    js, _, state = roster
    state['retired'] = ['QuartzFixture']
    js('window.fetch=fixtureFetch;pollAgents()')
    assert js("rosterSelectMode&&tiles.has('CopperFixture')&&!tiles.has('QuartzFixture')")


def test_confirmed_reboot_checks_exit_then_resumes_each_agent_in_order(roster):
    js, wait, state = roster
    state['bulk_confirmed'] = True
    js("tiles.get('CopperFixture').click();tiles.get('QuartzFixture').click();rosterBulkReboot.click()")
    assert js("rosterBulkReboot.getAttribute('aria-label')") == 'Confirm Reboot (2)'
    assert state['trace'] == []

    js("rosterBulkReboot.click()")
    wait("!rosterSelectMode")
    assert state['trace'] == [
        ('/api/exit', {'session': 'CopperFixture'}),
        jump('CopperFixture'), jump('QuartzFixture'),
    ]
    assert js("toastEl.textContent") == 'Reboot · 2 succeeded'
    assert not js("tiles.has('QuartzFixture')")


def test_protection_and_action_specific_confirmation(roster):
    js, wait, state = roster
    js("toggleBulkAgent('BeaconFixture')")
    assert js("rosterBulkExit.disabled&&rosterBulkReboot.disabled")

    js("tiles.get('QuartzFixture').click();rosterBulkExit.click();rosterBulkReboot.click()")
    assert js("rosterBulkReboot.getAttribute('aria-label')") == 'Confirm Reboot (1)'
    assert state['trace'] == []
    js("rosterBulkReboot.click()")
    wait("!rosterSelectMode")
    assert state['trace'] == [jump('QuartzFixture')]


def test_a_timeout_and_resume_failure_each_get_a_line_and_do_not_stop_the_queue(roster):
    js, wait, state = roster
    state['failures'][('/api/jump', 'QuartzFixture')] = 'Resume unavailable\nCheck session history'
    js("tiles.get('CopperFixture').click();tiles.get('QuartzFixture').click();"
       "rosterBulkReboot.click();rosterBulkReboot.click()")
    wait("!rosterSelectMode")
    assert state['trace'][0] == ('/api/exit', {'session': 'CopperFixture'})
    assert state['trace'][-1] == jump('QuartzFixture')
    assert state['trace'][1:] == [jump('QuartzFixture')]
    assert js("toastEl.textContent").splitlines() == [
        'Reboot · 0 succeeded · 2 failed',
        'CopperFixture: Exit was sent, but the stop could not be confirmed. The agent may already be stopped. If it is, use Resume to continue.',
        'QuartzFixture: Resume unavailable Check session history',
    ]


def open_permissions(js, name, selector):
    js(f"showAgentDetail(tiles.get({json.dumps(name)}));agentDetail.querySelector({json.dumps(selector)}).click()")


def assert_read_only_permissions(js, name, reason):
    js(f"showAgentDetail(tiles.get({json.dumps(name)}))")
    assert js("agentDetail.querySelector('[data-browser],[data-computer]')===null")
    assert reason in js("agentDetail.innerText")
    assert not js("permissionConfirm.open")


def permission_jump(name='SlateFixture', sid=SID, **permission):
    return '/api/jump', {'session': name, 'open': False, 'open_terminal': False,
                         'permission': {'history_session_id': sid, **permission}}


def test_permission_resume_sends_only_one_change_from_the_keyboard(historical_permission_roster):
    js, wait, state = historical_permission_roster
    js("tiles.get('SlateFixture').focus()")
    assert js("""(()=>{
      const button=agentDetail.querySelector('[data-browser]');
      const box=button.getBoundingClientRect();
      return button.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2));
    })()""")
    # Natural tab order reaches the permission buttons from the roster tile.
    for _ in range(10):
        js.client.call('Input.dispatchKeyEvent', type='keyDown', key='Tab', code='Tab', windowsVirtualKeyCode=9)
        js.client.call('Input.dispatchKeyEvent', type='keyUp', key='Tab', code='Tab', windowsVirtualKeyCode=9)
        if js("document.activeElement.matches('[data-browser]')"):
            break
    assert js("document.activeElement.matches('[data-browser]')")
    js.client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
    js.client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
    assert js('permissionConfirm.open')
    assert 'same conversation' in js('permissionConfirm.textContent')
    assert js('permissionComputer.disabled')
    assert state['trace'] == []
    js("permissionApply.click()")
    wait("toastEl.textContent.startsWith('Resume accepted')")
    assert state['trace'] == [permission_jump(browser_use=True)]


def test_cancel_and_disabled_permissions_send_no_actions(historical_permission_roster):
    js, wait, state = historical_permission_roster
    assert_read_only_permissions(js, 'BeaconFixture', 'Persistent agent')
    open_permissions(js, 'SlateFixture', '[data-computer="control"]')
    assert js("document.activeElement.value") == 'cancel'
    js.client.call('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
    js.client.call('Input.dispatchKeyEvent', type='keyUp', key='Escape', code='Escape', windowsVirtualKeyCode=27)
    wait('!permissionConfirm.open&&!pendingPermissionChange')
    assert js('!rosterSelectMode')
    assert state['trace'] == []


def test_finished_husk_and_conversation_only_controls_are_disabled(roster):
    js, wait, state = roster
    for name, reason in [('QuartzFixture', 'Exit this agent first'),
                         ('AmberFixture', 'Conversation-only resume has no saved permissions')]:
        assert_read_only_permissions(js, name, reason)
    assert state['trace'] == []


def test_stopped_agent_view_resumes_directly_and_reports_api_refusal(historical_permission_roster):
    js, wait, state = historical_permission_roster
    state['failures'][('/api/jump', 'SlateFixture')] = 'Screen relay unavailable'
    open_permissions(js, 'SlateFixture', '[data-computer="view"]')
    assert js('permissionApply.textContent') == 'Resume'
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('Screen relay unavailable')")
    assert state['trace'] == [permission_jump(computer_use='view')]


@pytest.mark.parametrize('roster', [44], indirect=True)
def test_older_telemetry_does_not_offer_historical_permission_targets(roster):
    js, wait, state = roster
    assert js('permissionApi===44')
    assert not js("tiles.has('SlateFixture')")
    assert state['trace'] == []


def test_unknown_browser_requires_an_explicit_choice(historical_permission_roster):
    js, wait, state = historical_permission_roster
    state['history_view_overrides'] = {'SlateFixture':{'browser_use':None}}
    js("currentAgentNamed('SlateFixture').browser_use=null")
    open_permissions(js, 'SlateFixture', '[data-browser]')
    js('permissionApply.click()')
    assert js("permissionConfirm.open&&permissionBrowser.value===''&&!permissionBrowser.validity.valid")
    assert state['trace'] == []
    js("permissionBrowser.value='on';permissionApply.click()")
    wait("toastEl.textContent.startsWith('Resume accepted')")
    assert state['trace'] == [permission_jump(browser_use=True)]


def test_permission_confirmation_rechecks_a_new_live_row(historical_permission_roster):
    js, wait, state = historical_permission_roster
    open_permissions(js, 'SlateFixture', '[data-computer="control"]')
    js("currentAgents=currentAgents.map(a=>a.name==='SlateFixture'?{...a,category:'agent',running:true}:a);")
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('The agent changed')")
    assert state['trace'] == []


def test_permission_confirmation_checks_the_current_api_generation(historical_permission_roster):
    js, wait, state = historical_permission_roster
    open_permissions(js, 'SlateFixture', '[data-computer="control"]')
    state['api'] = 44
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('Requires Telemetry API 45')")
    assert state['trace'] == []


def test_permission_restarts_only_after_the_same_conversation_is_stopped(roster):
    js, wait, state = roster
    state['checks'] = [(200, [ACTIVE]), (503, []), (200, []), (200, [])]
    state['stop_checks'] = [HUSK, EXITED]
    open_permissions(js, 'CopperFixture', '[data-computer="view"]')
    assert js('permissionApply.textContent') == 'Restart'
    assert 'Any work in progress will be interrupted.' in js('permissionConfirm.textContent')
    assert state['trace'] == []

    js('permissionApply.click()')
    wait("toastEl.textContent.startsWith('Resume accepted')")
    assert state['trace'] == [
        ('roster', 200, ['agent']),
        ('/api/exit', {'session': 'CopperFixture'}),
        ('roster', 503, []), ('roster', 200, []), ('history', 'finished'),
        ('roster', 200, []), ('history', 'gone'),
        permission_jump('CopperFixture', ACTIVE_SID, computer_use='view'),
    ]


def test_permission_restart_checks_current_conversation_before_exit(roster):
    js, wait, state = roster
    state['checks'] = [(200, [ACTIVE | {'history_session_id': SID}])]
    open_permissions(js, 'CopperFixture', '[data-browser]')
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('The agent changed')")
    assert state['trace'] == [('roster', 200, ['agent'])]


@pytest.mark.parametrize(('status','rows','expected'), [
    (502, [], 'Could not verify the session in Telemetry'),
    (200, [TOP, TOP_DIRECT], 'The session could not be found in Telemetry'),
])
def test_permission_restart_distinguishes_http_failure_from_missing_agent(roster, status, rows, expected):
    js, wait, state = roster
    state['checks'] = [(status, rows), (status, rows)]
    open_permissions(js, 'CopperFixture', '[data-browser]')
    js('permissionApply.click()')
    wait(f"toastEl.textContent.includes({json.dumps(expected)})")
    assert state['trace'] == [('roster', status, [row['category'] for row in rows])] * 2


def test_permission_restart_retries_a_timed_out_roster_before_sending_exit(roster):
    js, wait, state = roster
    state['checks'] = [(502, []), (200, [ACTIVE]), (200, [])]
    state['stop_checks'] = [EXITED]
    open_permissions(js, 'CopperFixture', '[data-computer="view"]')
    js('permissionApply.click()')
    wait("toastEl.textContent.startsWith('Resume accepted')")
    assert state['trace'] == [
        ('roster', 502, []),
        ('roster', 200, ['agent']),
        ('/api/exit', {'session': 'CopperFixture'}),
        ('roster', 200, []),
        ('history', 'gone'),
        permission_jump('CopperFixture', ACTIVE_SID, computer_use='view'),
    ]


def test_failed_permission_exit_never_resumes(roster):
    js, wait, state = roster
    state['checks'] = [(200, [ACTIVE])]
    state['failures'][('/api/exit', 'CopperFixture')] = 'Exit command refused'
    open_permissions(js, 'CopperFixture', '[data-browser]')
    js('permissionApply.click()')
    wait("toastEl.textContent.startsWith('Exit request failed')")
    assert 'Exit command refused' in js('toastEl.textContent')
    assert state['trace'] == [('roster', 200, ['agent']), ('/api/exit', {'session': 'CopperFixture'})]


def test_permission_exit_timeout_displays_progress_and_never_resumes(roster):
    js, wait, state = roster
    open_permissions(js, 'CopperFixture', '[data-browser]')
    js('permissionApply.click()')
    wait("permissionChangeBusy&&pendingAgentAction('CopperFixture')==='Restarting'")
    assert js('rosterBulkReboot.disabled')
    wait("toastEl.textContent.includes('the stop could not be confirmed')")
    assert not js('permissionChangeBusy')
    assert all(entry[0] == 'roster' for entry in state['trace'][2:])


def test_permission_resume_rejection_reports_the_stop_and_recovery(roster):
    js, wait, state = roster
    state['checks'] = [(200, [ACTIVE]), (200, [])]
    state['failures'][('/api/jump', 'CopperFixture')] = 'Screen relay unavailable'
    open_permissions(js, 'CopperFixture', '[data-computer="view"]')
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('Screen relay unavailable')")
    assert js('toastEl.textContent').splitlines() == [
        'CopperFixture stopped. Resume failed · Screen relay unavailable',
        'Use Resume in Network if the agent is stopped.',
    ]
    assert state['trace'][-1] == permission_jump('CopperFixture', ACTIVE_SID, computer_use='view')


def test_permission_restart_does_not_resume_a_replacement_conversation(roster):
    js, wait, state = roster
    state['checks'] = [(200, [ACTIVE]), (200, [])]
    state['stop_checks'] = [EXITED | {'history_session_id': SID}]
    open_permissions(js, 'CopperFixture', '[data-browser]')
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('The session changed while waiting for Exit')")
    assert state['trace'][-1] == ('history', 'gone')
    assert not any(path == '/api/jump' for path, *_ in state['trace'])


def test_older_api_keeps_standalone_permissions_disabled(roster):
    js, wait, state = roster
    assert_read_only_permissions(js, 'IndigoFixture', 'Standalone agent')
    assert not js("tiles.has('JadeFixture')")
    assert state['trace'] == []

    state['api'] = 46
    js("permissionApiCheckedAt=-Infinity;showAgentDetail(tiles.get('IndigoFixture'))")
    wait("agentDetail.querySelector('[data-browser]')?.disabled===false")
    assert state['trace'] == []


@pytest.mark.parametrize('roster', [46], indirect=True)
def test_api46_enables_stopped_standalone_and_shows_direct_launch_reason(historical_permission_roster):
    js, wait, state = historical_permission_roster
    assert_read_only_permissions(js, 'OpalFixture', 'No saved launch settings; use Resume')
    open_permissions(js, 'JadeFixture', '[data-browser]')
    assert js('permissionApply.textContent') == 'Resume'
    js('permissionApply.click()')
    wait("toastEl.textContent.startsWith('Resume accepted')")
    assert state['trace'] == [permission_jump('JadeFixture', TOP_RESUMABLE_SID, browser_use=True)]


@pytest.mark.parametrize('roster', [46], indirect=True)
@pytest.mark.parametrize(('active', 'stopped'), [(ACTIVE, EXITED), (TOP, TOP_EXITED)], ids=['child', 'standalone'])
def test_api46_validates_restart_and_sends_the_same_conversation_to_exit(roster, active, stopped):
    js, wait, state = roster
    name, sid = active['name'], active['history_session_id']
    state['checks'] = [(200, [active]), (200, [])]
    state['stop_checks'] = [stopped]
    open_permissions(js, name, '[data-browser]')
    js('permissionApply.click()')
    wait("toastEl.textContent.startsWith('Resume accepted')")
    path, jump = permission_jump(name, sid, browser_use=True)
    assert state['trace'] == [
        ('roster', 200, ['agent']),
        (path, jump | {'check_only': True}),
        ('/api/exit', {'session': name, 'history_session_id': sid}),
        ('roster', 200, []), ('history', 'gone'), (path, jump),
    ]


@pytest.mark.parametrize('roster', [63], indirect=True)
@pytest.mark.parametrize('both', [False, True])
def test_desktop_permission_dialog_applies_the_selected_changes_in_one_restart(roster, both):
    js, wait, state = roster
    options = {
        'computer_use': {'value': 'off', 'can_change': True},
        'browser_use': {'value': False, 'mode': 'off', 'options': ['off', 'temporary'], 'can_change': True},
    }
    active = ACTIVE | {'permission_batch': True, 'session_action_revision': 'b'*64,
                       'permission_controls': {key: setting | {'action': 'restart'} for key, setting in options.items()}}
    stopped = EXITED | {'permission_batch': True,
                        'permission_controls': {key: setting | {'action': 'resume'} for key, setting in options.items()}}
    js(f"Object.assign(currentAgentNamed('CopperFixture'),{json.dumps(active)})")
    state['checks'] = [(200, [active]), (200, [])]
    state['stop_checks'] = [stopped]
    open_permissions(js, 'CopperFixture', '[data-computer="view"]')
    assert js("permissionConfirm.open && permissionComputer.value==='view' && permissionBrowser.value==='off'")
    assert js("!permissionBrowser.querySelector('option[value=personal]')")
    if both:
        js("permissionBrowser.value='temporary';permissionBrowser.dispatchEvent(new Event('change',{bubbles:true}))")
    assert state['trace'] == []
    js("permissionApply.click()")
    wait("toastEl.textContent.startsWith('Resume accepted')")
    changes = {'computer_use': 'view', **({'browser_mode': 'temporary'} if both else {})}
    path, jump = permission_jump('CopperFixture', ACTIVE_SID, **changes)
    assert [item for item in state['trace'] if item[0] in {'/api/jump', '/api/exit'}] == [
        (path, jump | {'check_only': True, 'expected_start': 'b'*64}),
        ('/api/exit', {'session': 'CopperFixture', 'history_session_id': ACTIVE_SID, 'expected_start': 'b'*64}),
        (path, jump | {'expected_start': 'stopped'}),
    ]


@pytest.mark.parametrize('roster', [54], indirect=True)
@pytest.mark.parametrize('mode', ['temporary', 'personal'])
def test_api54_browser_mode_restart_validates_and_resumes_the_same_conversation(roster, mode):
    js, wait, state = roster
    browser = {'value': False, 'mode': 'off', 'options': ['off', 'temporary', 'personal'], 'can_change': True}
    controls = {'browser_use': browser | {'action': 'restart'}}
    active = ACTIVE | {'permission_controls': controls}
    stopped = EXITED | {'permission_controls': {'browser_use': browser | {'action': 'resume'}}}
    state['checks'] = [(200, [active]), (200, [])]
    state['stop_checks'] = [stopped]
    if mode == 'personal':
        state['permission_warning'] = 'In Chrome, choose Allow when “Allow remote debugging?” appears.'
    js(f"currentAgentNamed('CopperFixture').permission_controls={json.dumps(controls)}")
    open_permissions(js, 'CopperFixture', '[data-browser="off"]')
    assert not js('permissionConfirm.open')
    assert js("Array.from(agentDetail.querySelectorAll('[data-browser]'),button=>button.dataset.browser)") == [
        'off', 'temporary', 'personal',
    ]
    open_permissions(js, 'CopperFixture', f'[data-browser="{mode}"]')
    assert js("permissionApply.textContent") == "Restart"
    assert js(f"permissionBrowser.validity.valid&&permissionBrowser.value==={mode!r}")
    js("permissionApply.click()")
    wait("toastEl.textContent.startsWith('Resume accepted')")
    if mode == 'personal':
        assert state['permission_warning'] in js('toastEl.textContent')
        assert js("toastEl.classList.contains('multiline')")
    path, jump = permission_jump('CopperFixture', ACTIVE_SID, browser_mode=mode)
    assert state['trace'] == [
        ('roster', 200, ['agent']),
        (path, jump | {'check_only': True}),
        ('/api/exit', {'session': 'CopperFixture', 'history_session_id': ACTIVE_SID}),
        ('roster', 200, []), ('history', 'gone'), (path, jump),
    ]


@pytest.mark.parametrize('roster', [55], indirect=True)
@pytest.mark.parametrize('mini_mode', ['orrery', 'network'])
@pytest.mark.parametrize(('close_order', 'stay'), [
    ('status', True), ('list', False), ('pane', True), ('manual', False),
])
def test_permission_restart_reattaches_the_open_tab_to_the_new_pane(roster, close_order, stay, mini_mode):
    js, wait, state = roster
    controls = {'computer_use': {'value': 'off', 'can_change': True, 'action': 'restart'}}
    active = ACTIVE | {'permission_controls': controls, 'annot': {'role': 'Fixture reviewer'}}
    stopped = EXITED | {'permission_controls': {'computer_use': controls['computer_use'] | {'action': 'resume'}}}
    state['checks'] = [(200, [active]), (200, [])]
    state['stop_checks'] = [stopped]
    js(f"setMiniViewMode({json.dumps(mini_mode)})")
    js(f"currentAgentNamed('CopperFixture').permission_controls={json.dumps(controls)}")
    js("""currentAgentNamed('CopperFixture').annot={role:'Fixture reviewer'};

      window.graphAction=()=>document.querySelector('#orrery [data-agent=CopperFixture] .orrery-caption-role');
    """)
    js("""
      socket=null;clearTimeout(reconnectTimer);
      window.sentFrames=[];send=frame=>{sentFrames.push(frame);return true;};
      handle({type:'sessions',sessions:['CopperFixture','IndigoFixture']});
      handle({type:'reset',session:'CopperFixture',incarnation:'old',panes:[
        {paneId:'%141',width:80,height:24,currentCommand:'codex',active:true}]});
      handle({type:'reset',session:'IndigoFixture',incarnation:'other',panes:[
        {paneId:'%142',width:80,height:24,currentCommand:'zsh',active:true}]});
      setActive('%141');
      window.originalGroup=sessionGroups.get('CopperFixture').el;
      window.originalTile=tiles.get('CopperFixture');
      window.displayRestartRoster=rows=>{window.restartRosterRows=rows;return pollAgents();};
      const beforeRestartFetch=window.fetch;
      window.fetch=async (url,opts)=>{
        if(url==='/telemetry/agents?scope=live'&&!opts?.signal&&window.restartRosterRows){
          return new Response(JSON.stringify({agents:restartRosterRows}));
        }
        const reply=await beforeRestartFetch(url,opts);
        if(url==='/telemetry/session-action'){
          await new Promise(resolve=>{window.allowRestartJump=resolve;});
        }
        return reply;
      };
    """)
    open_permissions(js, 'CopperFixture', '[data-computer="view"]')
    js('permissionApply.click()')
    wait("typeof allowRestartJump==='function'")
    assert js("sessionGroups.get('CopperFixture').state.textContent==='Restarting'")
    assert js("stageEl.querySelector('.terminal-action-notice').ariaLabel==='Restarting CopperFixture…'")
    assert js("graphAction().textContent==='Restarting…'")
    letters = "tiles.get('CopperFixture').querySelectorAll('.cname > span')"
    assert js(f"getComputedStyle({letters}[0]).animationDuration") == '1.6s'
    assert js(f"getComputedStyle({letters}[1]).animationDelay") == '0.07s'
    js.client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    assert js(f"getComputedStyle({letters}[0]).animationName") == 'none'
    assert js("getComputedStyle(graphAction().firstElementChild).animationName==='none'")
    js.client.call('Emulation.setEmulatedMedia', features=[])
    if close_order == 'list':
        js("handle({type:'sessions',sessions:['IndigoFixture']})")
    elif close_order in ('pane', 'manual'):
        js("handle({type:'close',session:'CopperFixture',paneId:'%141'})")
    js("handle({type:'status',state:'closed',session:'CopperFixture',sessionGone:true,incarnation:'old'})")
    assert js("sessionGroups.get('CopperFixture').el===originalGroup && activeId===null && !panes.has('%141')")
    assert js("stageEl.querySelector('.terminal-action-notice')?.ariaLabel==='Restarting CopperFixture…'")
    js("window.restartLiveFixture=liveRosterAgents;"
       "displayRestartRoster(liveRosterAgents.filter(a=>a.name!=='CopperFixture'))")
    js("showAgentDetail(tiles.get('CopperFixture'))")
    assert js("tiles.get('CopperFixture')===originalTile && originalTile.isConnected")
    assert js("originalTile.querySelector('.roster-model').textContent==='Restarting…'")
    assert js("agentDetail.querySelector('.agent-detail-pending-action').textContent==='Restarting'")
    assert js("graphAction().textContent==='Restarting…'")
    if not stay:
        js("setActive('%142')")
        if mini_mode == 'network':
            assert js("document.getElementById('orrery').getAttribute('aria-label').startsWith('Focus network for IndigoFixture,')")
            assert js("graphAction().textContent==='Restarting…'")
    if close_order == 'manual':
        js("sessionGroups.get('CopperFixture').detach.click()")
    js('allowRestartJump()')
    wait("toastEl.textContent.startsWith('Resume accepted')")
    js("handle({type:'sessions',sessions:['CopperFixture','IndigoFixture']})")
    if close_order == 'manual':
        assert js("!sessionGroups.has('CopperFixture') && activeId==='%142'")
        assert js("!sentFrames.some(frame=>frame.type==='attach'&&frame.session==='CopperFixture')")
        assert js("tiles.get('CopperFixture')===originalTile&&pendingAgentAction('CopperFixture')==='Restarting'")
        js("displayRestartRoster(restartLiveFixture)")
        assert js("tiles.get('CopperFixture')===originalTile&&!pendingAgentAction('CopperFixture')")
        return
    wait("sentFrames.some(frame=>frame.type==='attach'&&frame.session==='CopperFixture')")
    js("""
      handle({type:'reset',session:'CopperFixture',incarnation:'old',panes:[
        {paneId:'%141',width:80,height:24,currentCommand:'codex',active:true}]});
      handle({type:'status',state:'closed',session:'CopperFixture',sessionGone:true,incarnation:'old'});
    """)
    assert js("!panes.has('%141') && sessionGroups.get('CopperFixture').el===originalGroup")
    wait("requestedSessions.has('CopperFixture')")
    if not stay:
        js.client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
        js("displayRestartRoster(restartLiveFixture)")
        assert js("sessionGroups.get('CopperFixture').state.textContent==='Restarting'")
    js("""
      handle({type:'reset',session:'CopperFixture',incarnation:'new',panes:[
        {paneId:'%143',width:80,height:24,currentCommand:'codex',active:true}]});
      handle({type:'output',session:'CopperFixture',paneId:'%143',snapshot:true,data:'› '});
      handle({type:'status',state:'closed',session:'CopperFixture',sessionGone:true,incarnation:'old'});
    """)
    if stay:
        wait("!hostSnapshotPending(panes.get('%143').host)")
        assert js("tiles.get('CopperFixture')===originalTile && originalTile.isConnected")
        assert js("sessionGroups.get('CopperFixture').el===originalGroup && pendingAgentAction('CopperFixture')==='Restarting'")
        assert js("stageEl.querySelector('.terminal-action-notice')?.ariaLabel==='Restarting CopperFixture…'")
        js("displayRestartRoster(restartLiveFixture)")
    wait("!permissionRestarts.has('CopperFixture')")
    assert js("tiles.get('CopperFixture')===originalTile && sessionGroups.get('CopperFixture').el===originalGroup && panes.has('%143')")
    assert js('activeId') == ('%143' if stay else '%142')
    assert js("!stageEl.querySelector('.terminal-action-notice')&&!tiles.get('CopperFixture').querySelector('.terminal-action-wave')")
    if mini_mode == 'network' and not stay:
        wait("!graphAction()")
        js("setActive('%143')")
    assert js("graphAction().textContent==='Fixture reviewer'")


def test_confirmed_bulk_exit_marks_each_agent_until_disappearance_or_failure(roster):
    js, wait, state = roster
    state['failures'][('/api/exit', 'IndigoFixture')] = 'Exit was refused'
    js("""
      socket=null;clearTimeout(reconnectTimer);
      send=()=>true;
      handle({type:'sessions',sessions:['CopperFixture','IndigoFixture']});
      handle({type:'reset',session:'CopperFixture',incarnation:'old',panes:[
       {paneId:'%141',width:80,height:24,currentCommand:'codex',active:true}]});
      setActive('%141');
      const exitFetch=window.fetch;
      window.fetch=async (url,opts)=>{
        if(url==='/api/exit'){
          const target=JSON.parse(opts.body).session;
          if(target==='CopperFixture')await new Promise(resolve=>{window.allowBulkExit=resolve;});
          if(target==='IndigoFixture')await new Promise(resolve=>{window.allowRefusedExit=resolve;});
        }
        return exitFetch(url,opts);
      };
      tiles.get('CopperFixture').click();tiles.get('IndigoFixture').click();rosterBulkExit.click();
    """)
    assert js("pendingAgentExits.size") == 0
    js("rosterBulkExit.click()")
    wait("typeof allowBulkExit==='function'&&typeof allowRefusedExit==='function'")
    assert js("Array.from(pendingAgentExits.keys())") == ['CopperFixture', 'IndigoFixture']
    assert js("stageEl.querySelector('.terminal-action-notice').ariaLabel") == 'Exiting CopperFixture…'
    assert js("tiles.get('IndigoFixture').querySelector('.cname.terminal-action-wave').textContent") == 'Exiting IndigoFixture…'
    js("allowRefusedExit();allowBulkExit()")
    wait("toastEl.textContent.includes('Exit was refused')")
    assert js("Array.from(pendingAgentExits.keys())") == ['CopperFixture']
    assert js("!tiles.get('IndigoFixture').querySelector('.terminal-action-wave')")
    js("""
      const rosterFetch=window.fetch;
      window.fetch=(url,opts)=>url==='/telemetry/agents?scope=live'?
        Promise.resolve(new Response(JSON.stringify({agents:liveRosterAgents.filter(a=>a.name!=='CopperFixture')}))):
        rosterFetch(url,opts);
      pollAgents();
    """)
    wait("!tiles.has('CopperFixture')")
    assert js("pendingAgentExits.size===0&&!stageEl.querySelector('.terminal-action-notice')")


def test_accepted_bulk_exit_waiting_for_a_slow_roster_does_not_show_failure(roster):
    js, wait, state = roster
    js("""
      const schedule = window.setTimeout;
      window.setTimeout = (callback, delay, ...args) => {
        if (delay === 30000 && pendingAgentExits.get('CopperFixture')?.accepted) {
          window.expireExitConfirmation = callback;
          window.setTimeout = schedule;
        }
        return schedule(callback, delay, ...args);
      };
      tiles.get('CopperFixture').click();rosterBulkExit.click();rosterBulkExit.click();
    """)
    wait("!rosterSelectMode&&typeof expireExitConfirmation==='function'")
    summary = js('toastEl.textContent')

    state['checks'] = [(502, [])]
    assert js('window.fetch=fixtureFetch;pollAgents()') is False
    assert js("rosterTag.textContent==='dashboard slow'&&tiles.has('CopperFixture')")

    js('expireExitConfirmation()')
    assert js('toastEl.textContent') == 'Exit accepted for CopperFixture · Still waiting for roster confirmation'
    assert js("!toastEl.classList.contains('error')&&!pendingAgentExits.has('CopperFixture')")
    assert summary == 'BULK EXIT · 1 accepted'

    state['checks'] = [(200, [TOP])]
    js('pollAgents()')
    assert js("!tiles.has('CopperFixture')&&!toastEl.classList.contains('error')")


def test_bulk_exit_keeps_both_dust_sources_until_the_finished_shell_disappears(roster):
    js, wait, state = roster
    js.client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'},
    ])
    js("""
      Object.defineProperty(document,'hidden',{value:false});

      setMiniViewMode('orrery');
      const nextFrame=window.requestAnimationFrame;
      window.requestAnimationFrame=callback=>callback.name==='animateDust'?0:nextFrame(callback);
      window.fixturePollsAnswer=true;
      tiles.get('QuartzFixture').click();rosterBulkExit.click();rosterBulkExit.click();
    """)
    wait("!rosterSelectMode&&pendingAgentExits.get('QuartzFixture')?.accepted")
    js('pollAgents()')
    assert js("""pendingAgentAction('QuartzFixture')==='Exiting'&&tiles.has('QuartzFixture')&&
      !!document.querySelector('#orrery [data-agent=QuartzFixture]')&&!document.querySelector('canvas.exit-dust')""")

    state['finished_shell_present'] = False
    state['one_agent_fails'] = True  # No answer is not a closed terminal.
    js('pollAgents()')
    assert js("pendingAgentExits.has('QuartzFixture')&&tiles.has('QuartzFixture')")

    state['one_agent_fails'] = False
    state['reads'].clear()
    js('pollAgents()')
    assert set(state['reads']) == {'QuartzFixture'}
    assert js("""!pendingAgentExits.has('QuartzFixture')&&!tiles.has('QuartzFixture')&&
      !document.querySelector('#orrery [data-agent=QuartzFixture]')""")
    assert js("""[...document.querySelectorAll('canvas.exit-dust')].map(
      canvas=>canvas.getBoundingClientRect().right<innerWidth/2)""") == [True, False]


@pytest.mark.parametrize("response", ['refused', 'cancelled', 'accepted'])
def test_embedded_exit_updates_the_parent_without_consuming_its_response(roster, response):
    js, wait, _state = roster
    js("""
      window.exitFrame=new EventTarget();exitFrame.location=location;
      window.frameExit=observeNetworkExits(exitFrame,()=>new Promise(resolve=>{window.resolveFrameExit=resolve;}));
      window.exitResult=frameExit('/api/exit',{method:'POST',body:JSON.stringify({session:'CopperFixture'})})
        .then(r=>r.json());
      true;
    """)
    assert js("pendingAgentAction('CopperFixture')") == 'Exiting'
    wait("typeof resolveFrameExit==='function'")
    if response == 'cancelled':
        js("exitFrame.dispatchEvent(new Event('pagehide'))")
        assert js("toastEl.textContent.includes('The request was cancelled')")
    ok = response != 'refused'
    payload = {'ok': ok} if ok else {'ok': False, 'error': 'Shell rejected Exit'}
    js(f"resolveFrameExit(new Response({json.dumps(json.dumps(payload))},{{status:{200 if ok else 400}}}))")
    assert js("exitResult") == payload
    if response == 'accepted':
        assert js("pendingAgentAction('CopperFixture')") == 'Exiting'
    else:
        assert js("!pendingAgentAction('CopperFixture')")
        if response == 'refused':
            assert js("toastEl.textContent.includes('Shell rejected Exit')")


@pytest.mark.parametrize(('depart_first', 'reduced', 'accepted'), [
    (True, False, True), (False, False, True), (False, True, True), (True, False, False),
])
@pytest.mark.parametrize('mini_mode', ['orrery', 'network'])
def test_exit_dust_waits_for_success_and_departure_and_releases_the_tab(
    roster, depart_first, reduced, accepted, mini_mode,
):
    js, wait, _state = roster
    js.client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce' if reduced else 'no-preference'},
    ])
    js(f"setMiniViewMode({json.dumps(mini_mode)})")
    js("""
      setRosterSelectMode(false);
      Object.defineProperty(document,'hidden',{value:false});
      setMailPaneWidth(380,mailPaneBounds());
      localStorage.setItem('oc-mini-graph-height','352');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-graph-height']}}));

      socket=null;clearTimeout(reconnectTimer);send=()=>true;
      handle({type:'sessions',sessions:['CopperFixture','IndigoFixture']});
      handle({type:'reset',session:'CopperFixture',incarnation:'old',panes:[
        {paneId:'%141',width:80,height:24,currentCommand:'codex',active:true}]});
      handle({type:'reset',session:'IndigoFixture',incarnation:'other',panes:[
        {paneId:'%142',width:80,height:24,currentCommand:'zsh',active:true}]});
      setActive('%141');selectAgent('CopperFixture');
      window.exitFrame=new EventTarget();exitFrame.location=location;
      const frameExit=observeNetworkExits(exitFrame,()=>new Promise(resolve=>{window.resolveExit=resolve;}));
      frameExit('/api/exit',{method:'POST',body:JSON.stringify({session:'CopperFixture'})});
      const originalDustFetch=window.fetch;
      window.exitFixtureDeparted=false;
      window.fetch=(url,opts)=>url==='/telemetry/agents?scope=live'?
        Promise.resolve(new Response(JSON.stringify({
          agents:liveRosterAgents.filter(a=>!exitFixtureDeparted||a.name!=='CopperFixture'),
        }))):
        originalDustFetch(url,opts);
      const previousFrame=window.requestAnimationFrame;
      window.requestAnimationFrame=callback=>{
        if(callback.name==='animateDust'){window.advanceDust=callback;return 0;}
        return previousFrame(callback);
      };
      true;
    """)
    assert js("document.querySelector('#orrery [data-agent=CopperFixture] .orrery-caption-action').textContent==='Exiting…'")
    if mini_mode == 'network':
        js("setActive('%142')")
        assert js("document.getElementById('orrery').getAttribute('aria-label').startsWith('Focus network for IndigoFixture,')")
        assert js("document.querySelector('#orrery [data-agent=CopperFixture] .orrery-caption-action').textContent==='Exiting…'")
    if depart_first:
        js("""
          exitFixtureDeparted=true;
          handle({type:'status',state:'closed',session:'CopperFixture',sessionGone:true,incarnation:'old'});
          pollAgents();
        """)
        wait("pendingAgentExits.get('CopperFixture').departed")
        assert js("tiles.has('CopperFixture')&&sessionGroups.has('CopperFixture')")
    assert js("!document.querySelector('canvas.exit-dust')")
    assert js("document.getElementById('orrery').clientWidth>0")
    body = {"ok": True} if accepted else {"ok": False, "error": "Exit refused"}
    js(f"resolveExit(new Response({json.dumps(json.dumps(body))},{{status:{200 if accepted else 400}}}))")
    if not depart_first:
        wait("pendingAgentExits.get('CopperFixture')?.accepted")
        assert js("tiles.has('CopperFixture')&&sessionGroups.has('CopperFixture')&&!document.querySelector('canvas.exit-dust')")
        js("exitFixtureDeparted=true;pollAgents()")
    wait("!pendingAgentExits.has('CopperFixture')&&!tiles.has('CopperFixture')")
    if not accepted:
        assert js("toastEl.textContent.includes('Exit refused')&&!document.querySelector('canvas.exit-dust')")
        assert js("!document.querySelector('#orrery [data-agent=CopperFixture] .orrery-caption-action')")
        return
    assert js("!sessionGroups.has('CopperFixture') && activeId==='%142'")
    assert js("!document.querySelector('#orrery [data-agent=CopperFixture]')")
    assert js("document.querySelectorAll('canvas.exit-dust').length") == (0 if reduced else 3)
    if not reduced:
        assert js("Array.from(document.querySelectorAll('canvas.exit-dust')).every(canvas=>canvas.getAttribute('aria-hidden')==='true')")
        js("advanceDust(performance.now()+2000)")
        assert js("!document.querySelector('canvas.exit-dust')")


@pytest.mark.parametrize('roster', [55], indirect=True)
def test_direct_launch_confirms_adoption_and_allows_stopped_shell(roster):
    js, wait, state = roster
    computer = {'value': 'off', 'can_change': True, 'action': 'restart'}
    active = TOP_DIRECT | {'permission_managed_launch': True, 'permission_controls': {'computer_use': computer}}
    stopped = active | {'category': 'finished', 'running': False,
                       'permission_controls': {'computer_use': computer | {'action': 'resume'}}}
    name = active['name']
    js(f"Object.assign(currentAgentNamed({json.dumps(name)}),{json.dumps(active)})")
    state['checks'] = [(200, [active]), (200, [])]
    state['stop_checks'] = [stopped]
    open_permissions(js, name, '[data-computer="view"]')
    assert 'managed launch' in js('permissionConfirm.textContent')
    assert state['trace'] == []
    js('permissionApply.click()')
    wait("toastEl.textContent.startsWith('Resume accepted')")
    path, jump = permission_jump(name, TOP_SID, computer_use='view', adopt=True)
    assert state['trace'] == [
        ('roster', 200, ['agent']), (path, jump | {'check_only': True}),
        ('/api/exit', {'session': name, 'history_session_id': TOP_SID}),
        ('roster', 200, []), ('history', 'finished'), (path, jump),
    ]


@pytest.mark.parametrize('roster', [46], indirect=True)
def test_api46_preflight_failure_leaves_the_standalone_running(roster):
    js, wait, state = roster
    state['checks'] = [(200, [TOP])]
    state['failures'][('/api/jump:check', 'IndigoFixture')] = 'Saved settings could not be restored'
    open_permissions(js, 'IndigoFixture', '[data-browser]')
    js('permissionApply.click()')
    wait("toastEl.textContent.includes('Saved settings could not be restored')")
    path, jump = permission_jump('IndigoFixture', TOP_SID, browser_use=True)
    assert state['trace'] == [('roster', 200, ['agent']), (path, jump | {'check_only': True})]


@pytest.mark.parametrize('roster', [46], indirect=True)
@pytest.mark.parametrize('active', [True, False], ids=['restart', 'resume'])
def test_api46_pending_codex_resume_displays_the_api_instructions(historical_permission_roster, active):
    js, wait, state = historical_permission_roster
    target = TOP if active else TOP_RESUMABLE
    name, sid = target['name'], target['history_session_id']
    if active:
        state['checks'] = [(200, [TOP]), (200, [])]
        state['stop_checks'] = [TOP_EXITED]
    error = 'Could not confirm Codex resumed or stopped; check its session'
    state['failures'][('/api/jump', name)] = {'error': error, 'resume_confirmation_pending': True}
    open_permissions(js, name, '[data-browser]')
    js('permissionApply.click()')
    wait("!permissionChangeBusy&&toastEl.textContent.includes('check its session')")
    assert js('toastEl.textContent') == f'{name} · {error}'
    assert state['trace'][-1] == permission_jump(name, sid, browser_use=True)


@pytest.mark.parametrize("order", ["close-before-roster", "roster-before-close"])
def test_phone_restart_progress_keeps_the_desktop_row_and_tab_while_the_roster_is_empty(roster, order):
    js, wait, _state = roster
    js("""
      socket=null;clearTimeout(reconnectTimer);
      window.sentFrames=[];send=frame=>{sentFrames.push(frame);return true;};
      handle({type:'sessions',sessions:['CopperFixture']});
      handle({type:'reset',session:'CopperFixture',incarnation:'old',panes:[
        {paneId:'%141',width:80,height:24,currentCommand:'codex',active:true}]});
      setActive('%141');
      window.originalGroup=sessionGroups.get('CopperFixture').el;
      window.originalTile=tiles.get('CopperFixture');
      window.originalAgent=currentAgentNamed('CopperFixture');
      window.currentSessionFixture={agents:[]};
      const oldFetch=window.fetch;
      window.fetch=(url,opts)=>url==='/telemetry/agents?scope=live'
        ?Promise.resolve(new Response(JSON.stringify(currentSessionFixture)))
        :oldFetch(url,opts);
      handle({type:'session-action-restart',state:'starting',session:'CopperFixture',operation:'phone-restart'});
    """)
    assert js("pendingAgentAction('CopperFixture')==='Restarting'")
    close = "handle({type:'status',state:'closed',session:'CopperFixture',sessionGone:true,incarnation:'old'})"
    roster_progress = """
      currentSessionFixture.session_actions={active:{CopperFixture:'restarting'},outcomes:{}};
      pollAgents();
    """
    if order == "close-before-roster":
        js(close)
        js("pollAgents()")  # Older HTTP response with no progress cannot drop the socket announcement.
        js(roster_progress)
    else:
        js(roster_progress)
        js(close)
    assert js("tiles.get('CopperFixture')===originalTile && sessionGroups.get('CopperFixture').el===originalGroup")
    if order == "close-before-roster":
        js("""handle({type:'session-action-restart',state:'finished',session:'CopperFixture',
                       operation:'phone-restart',result:'restarted'})""")
    else:
        js("""
          currentSessionFixture.session_actions={
            active:{},outcomes:{CopperFixture:{phase:'restarting',operation:'phone-restart',result:'restarted'}}};
          pollAgents();
        """)
    wait("permissionRestarts.get('CopperFixture')?.accepted===true")
    wait("sentFrames.some(frame=>frame.type==='attach'&&frame.session==='CopperFixture')")
    js("""
      handle({type:'reset',session:'CopperFixture',incarnation:'new',panes:[
        {paneId:'%143',width:80,height:24,currentCommand:'codex',active:true}]});
      handle({type:'output',session:'CopperFixture',paneId:'%143',snapshot:true,data:'› '});
      currentSessionFixture.agents=[originalAgent];
      currentSessionFixture.session_actions={active:{},outcomes:{}};
      pollAgents();
    """)
    wait("!permissionRestarts.has('CopperFixture')&&activeId==='%143'")
    assert js("tiles.get('CopperFixture')===originalTile && sessionGroups.get('CopperFixture').el===originalGroup")


@pytest.mark.parametrize('roster', [55], indirect=True)
def test_off_choice_opens_an_enabled_restart_without_a_change(roster):
    js, wait, state = roster
    js("Object.assign(currentAgentNamed('CopperFixture'),{permission_controls:"
       "{computer_use:{value:'off',can_change:true,action:'restart'}}});"
       "showAgentDetail(tiles.get('CopperFixture'));"
       "agentDetail.querySelector('[data-computer=off]').click()")
    assert js("permissionConfirm.open && !permissionApply.disabled")
    assert js("permissionConfirm.textContent").find('its current permissions') >= 0


@pytest.mark.parametrize('width', [1200, 760])
def test_confirm_exit_keeps_the_button_box(roster, width):
    js, _, _ = roster
    js.client.call('Emulation.setDeviceMetricsOverride', width=width, height=800,
                   deviceScaleFactor=1, mobile=False)
    js("tiles.get('CopperFixture').click()")
    # Compare inside the action row: a focus scroll must not look like a move.
    box = """(()=>{const r=rosterBulkExit.getBoundingClientRect();
      const a=rosterBulkExit.parentElement.getBoundingClientRect();
      return {left:r.left-a.left,top:r.top-a.top,width:r.width,height:r.height,
        actionsHeight:a.height};})()"""
    before = js(box)
    center = js("""(()=>{const r=rosterBulkExit.getBoundingClientRect();
      return [r.left+r.width/2,r.top+r.height/2];})()""")
    js('rosterBulkExit.click()')
    assert js('rosterBulkExit.textContent') == 'Confirm Exit (1)'
    after = js(box)
    # Browser layout can leave a sub-pixel wobble; the old bug moved the
    # button by a whole row (19 px down, 87 px left).
    assert all(abs(after[key] - before[key]) <= 0.5 for key in before), (width, before, after)
    assert js(f"rosterBulkExit.contains(document.elementFromPoint({center[0]},{center[1]}))")


MAIL_INSTANCE = '3f2b8c1a-9d4e-4b7a-8c5f-2a6d9e0b1c7d'


def add_mail_identity(js, name='CopperFixture'):
    js(f"Object.assign(currentAgentNamed({json.dumps(name)}),"
       f"{{mail_instance_id:{json.dumps(MAIL_INSTANCE)},mail_agent_id:17}})")


def test_roster_exit_sends_the_hyphenated_mail_identity(roster):
    js, wait, state = roster
    add_mail_identity(js)
    js("tiles.get('CopperFixture').click();rosterBulkExit.click();rosterBulkExit.click()")
    wait("!rosterSelectMode")
    assert state['trace'] == [('/api/exit', {
        'session': 'CopperFixture', 'mail_instance_id': MAIL_INSTANCE, 'mail_agent_id': 17})]


def test_embedded_exit_merges_the_hyphenated_mail_identity(roster):
    js, wait, _ = roster
    add_mail_identity(js)
    js("""
      window.exitFrame=new EventTarget();exitFrame.location=location;
      window.embeddedExitBody=null;
      window.embeddedExit=observeNetworkExits(exitFrame,(input,options)=>{
        window.embeddedExitBody=JSON.parse(options.body);
        return Promise.resolve(new Response(JSON.stringify({ok:true}),{status:200}));
      });
      window.embeddedExit('/api/exit',{method:'POST',body:JSON.stringify({session:'CopperFixture'})});
      true;
    """)
    wait("embeddedExitBody")
    assert js("embeddedExitBody") == {
        'session': 'CopperFixture', 'mail_instance_id': MAIL_INSTANCE, 'mail_agent_id': 17}
