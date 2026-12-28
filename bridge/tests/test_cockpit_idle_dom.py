"""A roster poll that finds nothing new leaves the DOM alone (2026-11-16).

Every 3 s the cockpit repainted every roster tile, about 600 DOM writes for 20
agents even when no row had changed, which
kept style and layout work running in an idle tab. These run the real cockpit
against a disposable fake dashboard and count DOM mutations around one poll.

Needs ORRERY_CDP_URL (an existing test browser). Run from bridge/:
``ORRERY_CDP_URL=http://127.0.0.1:9250 python -m pytest tests/test_cockpit_idle_dom.py``.
"""

import copy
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
from tools.theme_axis_browser_test import _WebSocket
from page_reload import reload_page

CDP = os.environ.get('ORRERY_CDP_URL')
NAMES = ['AlphaNode', 'BetaNode', 'GammaNode', 'DeltaNode', 'EpsilonNode', 'ZetaNode']
AGENTS = [{
    'name': name, 'task': 'Fixture task ' + name, 'running': True, 'category': 'agent',
    'provider': 'anthropic' if i % 2 else 'openai', 'model': 'fixture-model', 'ctx_window': '200k',
    'ctx_used': 10 + i * 5, 'act_state': 'work' if i < 2 else 'wait', 'live': 'step %d' % i,
} for i, name in enumerate(NAMES)]


@pytest.fixture
def cockpit():
    if not CDP:
        pytest.skip('set ORRERY_CDP_URL to an existing test browser')
    state = {'agents': copy.deepcopy(AGENTS), 'peer_snapshot': None,
             'past_agents': None, 'role_requests': []}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT / 'bridge'), **kwargs)
        def log_message(self, *_):
            pass
        def answer(self, data):
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/api/version':
                self.answer({'api': 38})
            elif path == '/telemetry/agents':
                days = parse_qs(urlsplit(self.path).query).get('days')
                agents = state['past_agents'] if days and state['past_agents'] is not None else state['agents']
                self.answer({'agents': agents})
            elif path == '/telemetry/peer-snapshot' and state['peer_snapshot']:
                self.answer(state['peer_snapshot'])
            elif path.startswith(('/api/', '/telemetry/')):
                self.answer({'agents': [], 'prefs': {}, 'messages': [], 'spawn': []})
            elif path.startswith('/cockpit-assets/'):
                self.path = '/assets/' + path.rsplit('/', 1)[1]
                super().do_GET()
            else:
                super().do_GET()
        def do_POST(self):
            if self.path != '/telemetry/peer-relay/wsl-peer/api/agent-role':
                self.send_error(404)
                return
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            state['role_requests'].append(payload)
            peer = next(a for a in state['peer_snapshot']['agents']
                        if a['name'] == payload['name'] and a['machine_id'] == 'peer-wsl')
            peer['annot'] = {'role': payload['role']} if payload['role'] else {}
            self.answer({'ok': True, 'annot': peer['annot']} if payload['role'] else {'ok': True, 'removed': 1})

    class AssetServer(ThreadingHTTPServer):
        # The cockpit opens concurrent connections for its static assets.
        request_queue_size = 32

    server = AssetServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    tab = json.load(urllib.request.urlopen(urllib.request.Request(CDP + '/json/new?about:blank', method='PUT')))
    client = _WebSocket(tab['webSocketDebuggerUrl'])
    client.call('Page.enable')
    client.call('Runtime.enable')
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setDeviceMetricsOverride', width=1600, height=1000, deviceScaleFactor=1, mobile=False)
    setup_script = client.call('Page.addScriptToEvaluateOnNewDocument',
                              source="localStorage.clear();localStorage.setItem('oc-term-conversation-enabled','0');")

    def js(expression):
        result = client.call('Runtime.evaluate', expression=expression, returnByValue=True, awaitPromise=True)
        assert not result.get('exceptionDetails'), result.get('exceptionDetails')
        return result.get('result', {}).get('value')
    def wait(expression):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if js(expression):
                return
            time.sleep(.05)
        raise AssertionError(expression)
    js.client = client
    try:
        client.call('Page.navigate', url=f'http://127.0.0.1:{server.server_port}/cockpit.html')
        wait(f"typeof currentAgents!=='undefined'&&currentAgents.length=={len(NAMES)}")
        client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=setup_script['identifier'])
        # the poll timers must not add writes of their own while a poll is measured
        js("""clearTimeout(reconnectTimer);scheduleReconnect=()=>{};send=()=>true;""")
        yield js, wait, state
    finally:
        urllib.request.urlopen(CDP + '/json/close/' + tab['id']).close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# one poll, with the writes it made to the roster and to the rail's orrery counted
POLL = """(async()=>{
  const seen={roster:[],orrery:[]};
  const watch=(key,node)=>{const o=new MutationObserver(r=>seen[key].push(...r));
    o.observe(node,{subtree:true,childList:true,attributes:true,characterData:true});return o;};
  const a=watch('roster',document.getElementById('roster')),b=watch('orrery',document.getElementById('orrery'));
  await pollAgents();await new Promise(r=>setTimeout(r,60));
  seen.roster.push(...a.takeRecords());seen.orrery.push(...b.takeRecords());a.disconnect();b.disconnect();
  return {roster:seen.roster.length,orrery:seen.orrery.length,
    rosterTiles:[...new Set(seen.roster.map(r=>(r.target.closest&&r.target.closest('.agent')||r.target.parentElement.closest('.agent')||{dataset:{}}).dataset.agent))]};
})()"""

def peer_roster(state):
    machines = [
        {'id': 'peer-pro', 'name': 'pro', 'slug': 'pro', 'isLocal': True},
        {'id': 'peer-wsl', 'name': 'wsl', 'slug': 'wsl', 'peer_id': 'wsl-peer', 'isLocal': False},
        {'id': 'peer-air', 'name': 'air', 'slug': 'air', 'peer_id': 'air-peer', 'isLocal': False},
    ]

    def remote(name, agent_id, machine, *, parent=None, legacy=None):
        row = {'name': name, 'agent_id': agent_id, 'machine_id': machine, 'running': True,
               'act_state': 'wait', 'annot': {'role': 'Original role'}}
        if parent:
            row.update(parent_state='child', parent_agent=legacy, parent_party=parent)
        elif legacy:
            row.update(parent_state='child', parent_agent=legacy)
        return row

    def parent(name, machine):
        return {'name': name, 'machine_id': machine}

    state['agents'][1].update(
        parent_state='child', parent_agent='LegacyOnWsl@wsl',
        parent_party=parent('LegacyOnWsl', 'peer-wsl'))
    state['peer_snapshot'] = {
        'configured': True, 'machines': machines, 'messages': [],
        'agents': [
            remote('ChildOnWsl', 12, 'peer-wsl', parent=parent('AlphaNode', 'peer-pro'),
                   legacy='AlphaNode@pro'),
            remote('GrandchildOnAir', 31, 'peer-air', parent=parent('ChildOnWsl', 'peer-wsl'),
                   legacy='ChildOnWsl@wsl'),
            remote('OrphanOnWsl', 13, 'peer-wsl', parent=parent('ChildOnWsl', 'missing-peer'),
                   legacy='ChildOnWsl'),
            remote('ChildOnWsl', 32, 'peer-air'),
            remote('LegacyOnWsl', 14, 'peer-wsl', legacy='ChildOnWsl'),
        ],
    }


def peer_search_snapshot(*agents):
    return {
        'configured': True, 'messages': [],
        'machines': [
            {'id': 'peer-pro', 'name': 'pro', 'slug': 'pro', 'isLocal': True},
            {'id': 'peer-wsl', 'name': 'wsl', 'slug': 'wsl', 'peer_id': 'wsl-peer', 'isLocal': False},
            {'id': 'peer-air', 'name': 'air', 'slug': 'air', 'peer_id': 'air-peer', 'isLocal': False},
        ],
        'agents': list(agents),
    }


def test_parent_name_controls_fit_on_hover(cockpit):
    js, wait, state = cockpit
    peer_roster(state)
    js('Promise.all([pollAgents(),pollPeerSnapshot()])')
    js("document.querySelector('[data-roster-grouping=machine]').click()")
    # Check the nested remote parent before collapsing its local ancestor.
    for selector in ('.peer-agent', ':not(.peer-agent)'):
        js(f"window.parentRow=()=>document.querySelector('#roster > .agent{selector}')")
        for expanded in ('true', 'false'):
            assert js("parentRow().querySelector('.roster-fold').ariaExpanded") == expanded
            if expanded == 'false':
                assert js("Number(parentRow().querySelector('.roster-fold-count').textContent)") > 0
            for width, size in ((320, 13), (260, 18)):
                rect = js(f"""(() => {{
                  document.querySelector('.grid').style.setProperty('--roster-width','{width}px');
                  const row=parentRow();
                  row.style.setProperty('--left-text-size','{size}px');
                  row.querySelector('.cname').textContent='LongRunningWorkerGroupWithChildren';
                  return row.getBoundingClientRect().toJSON();
                }})()""")
                js.client.call('Input.dispatchMouseEvent', type='mouseMoved',
                               x=rect['left'] + 30, y=rect['top'] + 20)
                wait("parentRow().matches(':hover')")
                boxes = js("""['cname','roster-fold','name-copy','roster-edit-toggle','pin-toggle']
                  .map(key=>parentRow().querySelector('.'+key).getBoundingClientRect().toJSON())""")
                edge = rect['left']
                for box in boxes:
                    assert edge <= box['left'] < box['right'] <= rect['right'], boxes
                    assert rect['top'] <= box['top'] < box['bottom'] <= rect['bottom']
                    edge = box['right']
            if expanded == 'true':
                js("parentRow().querySelector('.roster-fold').click()")


def test_agents_switch_remembers_machine_and_orders_cross_machine_teams(cockpit):
    js, wait, state = cockpit
    peer_roster(state)
    js('Promise.all([pollAgents(),pollPeerSnapshot()])')
    wait("document.querySelectorAll('[data-peer-machine-group]').length === 2")
    assert js("document.querySelector('[data-roster-grouping=machine]').dataset.icon") == 'monitor'
    assert js("document.querySelector('[data-roster-grouping=machine] use[data-family=a]').getAttribute('href')") == '#ico-a-monitor'
    assert js("document.querySelector('[data-roster-grouping=machine]').ariaLabel") == \
        'Grouped by machine. Switch to grouping by team.'
    assert js("document.querySelector('[data-roster-grouping=machine]').title") == \
        'Grouped by machine. Switch to grouping by team.'
    assert js("localStorage.getItem('oc-settings-roster-grouping')") is None
    assert js("document.querySelectorAll('#roster > [data-peer-team-row]').length") == 0

    js("document.querySelector('[data-roster-grouping=machine]').click()")
    assert js("document.querySelector('[data-roster-grouping=team]').dataset.icon") == 'users'
    assert js("document.querySelector('[data-roster-grouping=team] use[data-family=a]').getAttribute('href')") == '#ico-a-users'
    assert js("document.querySelector('[data-roster-grouping=team]').ariaLabel") == \
        'Grouped by team. Switch to grouping by machine.'
    assert js("document.querySelector('[data-roster-grouping=team]').title") == \
        'Grouped by team. Switch to grouping by machine.'
    assert js("localStorage.getItem('oc-settings-roster-grouping')") == 'team'
    assert js("document.querySelectorAll('[data-peer-machine-group]').length") == 0
    rows = js("""Array.from(document.querySelectorAll('#roster > .agent'), row=>[
      row.querySelector('.cname').textContent, row.querySelector('.peer-machine-tag').textContent,
      Number(row.dataset.rosterDepth),
    ])""")
    assert ['AlphaNode', 'pro', 0] in rows
    i = rows.index(['AlphaNode', 'pro', 0])
    assert rows[i:i + 5] == [
        ['AlphaNode', 'pro', 0], ['ChildOnWsl', 'wsl', 1], ['LegacyOnWsl', 'wsl', 2],
        ['BetaNode', 'pro', 3], ['GrandchildOnAir', 'air', 2],
    ]
    assert ['OrphanOnWsl', 'wsl', 0] in rows
    assert ['ChildOnWsl', 'air', 0] in rows

    js("""document.querySelector('.agent[data-agent=AlphaNode] .roster-fold').click()""")
    assert js("document.querySelector('[data-peer-party-key=\"v1:peer-air:31\"]').classList.contains('folded-out')")
    assert not js("document.querySelector('[data-peer-party-key=\"v1:peer-air:32\"]').classList.contains('folded-out')")
    js("""document.querySelector('.agent[data-agent=AlphaNode] .roster-fold').click()""")

    reload_page(js.client, "document.querySelectorAll('#roster > [data-peer-team-row]').length === 5")
    assert js("document.querySelector('[data-roster-grouping=team]').dataset.icon") == 'users'
    assert js("document.querySelector('[data-roster-grouping=team]').ariaLabel") == \
        'Grouped by team. Switch to grouping by machine.'

    js("document.querySelector('[data-roster-grouping=team]').click()")
    assert js("localStorage.getItem('oc-settings-roster-grouping')") == 'machine'
    assert js("document.querySelector('[data-roster-grouping=machine]').dataset.icon") == 'monitor'
    assert js("document.querySelector('[data-roster-grouping=machine]').ariaLabel") == \
        'Grouped by machine. Switch to grouping by team.'
    assert js("document.querySelectorAll('[data-peer-machine-group]').length") == 2
    assert js("document.querySelectorAll('.peer-machine-tag').length") == 0
    assert js("document.querySelector('.agent[data-agent=BetaNode]').dataset.rosterDepth") == '0'


def test_remote_roster_copies_address_and_edits_only_role(cockpit):
    js, wait, state = cockpit
    peer_roster(state)
    js('pollPeerSnapshot()')
    selector = '[data-peer-party-key="v1:peer-wsl:12"]'
    wait(f"document.querySelector({json.dumps(selector)})")
    js("document.querySelector('[data-peer-machine-toggle=\"peer-wsl\"]').click()")
    js(f"window.remoteSelector={json.dumps(selector)}")
    assert js("""(() => {
      const row=document.querySelector(remoteSelector);
      return !row.querySelector('[data-peer-action]') &&
        row.querySelector('.name-copy').ariaLabel==='Copy name ChildOnWsl@wsl' &&
        row.querySelector('.roster-edit-toggle').ariaLabel.startsWith('Edit role for ');
    })()""")
    js("""Object.defineProperty(navigator,'clipboard',{configurable:true,
      value:{writeText:async value=>{window.copiedRosterName=value;}}});
      document.querySelector(remoteSelector+' .name-copy').click();""")
    wait("window.copiedRosterName==='ChildOnWsl@wsl'")

    assert js("peerRosterAgent('v1:peer-wsl:12')?.name") == 'ChildOnWsl'
    for role, label in [('Reviewed remotely', 'Reviewed remotely'), ('', None)]:
        assert js("""(() => {
          const button=document.querySelector(remoteSelector+' .roster-edit-toggle');
          button.click();
          return document.querySelector('.roster-edit-role')?.value ?? null;
        })()""") is not None
        assert js("document.querySelector('.roster-edit-task-field').hidden")
        js(f"""document.querySelector('.roster-edit-role').value={json.dumps(role)};
          document.querySelector('.roster-edit').requestSubmit();""")
        wait("!document.querySelector('.roster-edit')")
        assert state['role_requests'][-1] == {'name': 'ChildOnWsl', 'role': role}
        assert js("document.querySelector(remoteSelector+' .roster-role')?.textContent ?? null") == label


def settle(js):
    js("pollAgents()")           # the first poll after load may still paint late things
    time.sleep(.3)
    js("pollAgents()")
    # until the rail's nodes have finished fading in and stopped moving
    js("""(async()=>{let last=Date.now();const start=last;
      const o=new MutationObserver(()=>{last=Date.now();});
      o.observe(document.getElementById('orrery'),{subtree:true,childList:true,attributes:true});
      while(Date.now()-last<700&&Date.now()-start<8000)await new Promise(r=>setTimeout(r,100));
      o.disconnect();return 1;})()""")


def test_an_unchanged_roster_writes_nothing_to_the_roster(cockpit):
    js, wait, state = cockpit
    settle(js)
    r = js(POLL)
    assert r['roster'] == 0, r


def test_a_changed_row_repaints_only_that_tile(cockpit):
    js, wait, state = cockpit
    settle(js)
    js("window.capturedTile=tiles.get('DeltaNode')")
    state['agents'][3]['ctx_used'] = 77
    js(POLL)
    assert js("tiles.get('DeltaNode')===capturedTile")
    assert js("capturedTile.querySelector('.statetext')") is None
    assert js("capturedTile.querySelector('.roster-model').textContent") == 'fixture-model'
    assert js("""(()=>{
      const context=capturedTile.querySelector('.roster-context'),meter=context.firstElementChild;
      return [context.hidden,context.getAttribute('aria-valuenow'),meter.classList.contains('hot'),
        meter.firstElementChild.style.width,context.lastElementChild.textContent];
    })()""") == [False, '77', True, '77%', '77%']
    assert js("rosterEl.querySelector('.agent').dataset.agent") == 'DeltaNode'
    state['agents'][4]['act_state'] = 'work'
    js(POLL)
    assert js("tiles.get('EpsilonNode').classList.contains('working')") is True
    assert js("document.querySelectorAll('#orrery .mini-agent.is-working').length") == 3
    state['agents'][4]['act_state'] = 'wait'
    js(POLL)
    assert js("tiles.get('EpsilonNode').classList.contains('working')") is False
    assert js("document.querySelectorAll('#orrery .mini-agent.is-working').length") == 2


def test_classes_the_poll_does_not_own_survive_it(cockpit):
    js, wait, state = cockpit
    settle(js)
    js("pinnedAgents.add('BetaNode');pollAgents()")
    time.sleep(.3)
    js("pollAgents()")
    assert js("tiles.get('BetaNode').classList.contains('pinned')") is True
    js("pinnedAgents.delete('BetaNode');pollAgents()")
    time.sleep(.3)
    js("pollAgents()")
    assert js("tiles.get('BetaNode').classList.contains('pinned')") is False
    assert js("tiles.get('AlphaNode').classList.contains('working')") is True


def test_running_agent_with_missing_activity_has_unknown_graph_label(cockpit):
    js, wait, state = cockpit
    state['agents'][1]['act_state'] = None
    reload_page(js.client, """Boolean(document.querySelector('#orrery [data-agent="BetaNode"]:not(.is-working)'))""")
    assert js("""(()=>{
      const node=document.querySelector('#orrery [data-agent="BetaNode"]');
      return [node.getAttribute('aria-label').split(', ').at(-1),
        tiles.get('BetaNode').classList.contains('working')];
    })()""") == ['activity unknown', False]


def test_local_and_remote_lists_show_act_disp(cockpit):
    """Telemetry sends act_state wait and act_disp work for a Codex whose screen
    it cannot read while the terminal title shows a turn. Older versions send
    only act_state."""
    js, wait, state = cockpit
    js("setMiniViewMode('orrery')")
    state['agents'][2]['act_disp'] = 'work'
    state['agents'][3]['act_disp'] = 'wait'
    remote = dict(machine_id='peer-wsl', running=True, act_state='wait')
    state['peer_snapshot'] = peer_search_snapshot(
        dict(remote, name='UnreadOnWsl', agent_id=12, act_disp='work'),
        dict(remote, name='RestingOnWsl', agent_id=13, act_disp='wait'),
        dict(remote, name='OlderOnWsl', agent_id=14))
    js("Promise.all([pollAgents(),pollPeerSnapshot()])")
    names = ['GammaNode', 'DeltaNode', 'EpsilonNode', 'UnreadOnWsl', 'RestingOnWsl', 'OlderOnWsl']
    row = "[...rosterEl.querySelectorAll('.agent')].find(el=>el.querySelector('.cname').textContent===%s)"
    node = "document.querySelector('#orrery [data-agent=\"%s\"]')"
    for name in names:
        wait(f"Boolean({row % json.dumps(name)}&&{node % name})")
    shown = {name: js(f"""[{row % json.dumps(name)}.classList.contains('working'),
        {node % name}.classList.contains('is-working')]""") for name in names}
    assert shown == {name: [name in ('GammaNode', 'UnreadOnWsl')] * 2 for name in names}
    assert js("""['GammaNode','DeltaNode','EpsilonNode'].map(name=>[
      tiles.get(name).querySelector('.agent-status').getAttribute('aria-label'),
      paletteCatalog(currentAgents,[]).find(item=>item.name===name).state])""") == [
        ['Working', 'work'], ['Waiting', 'wait'], ['Waiting', 'wait']]


def test_a_folded_row_marks_a_child_shown_as_working(cockpit):
    js, wait, state = cockpit
    state['agents'][0]['act_state'] = 'wait'
    state['agents'][2].update(parent_state='child', parent_agent='AlphaNode', act_disp='work')
    js("pollAgents()")
    js("tiles.get('AlphaNode').querySelector('.roster-fold').click()")
    assert js("tiles.get('AlphaNode').hasAttribute('data-folded-working')") is True


def test_a_mail_event_draws_a_line_between_the_two_agents(cockpit):
    js, wait, state = cockpit
    settle(js)
    assert js("document.querySelectorAll('#orrery .orrery-comm-edge').length") == 0
    js("""document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id:1,
      sender:'AlphaNode',recipients:[{name:'BetaNode',kind:'to'}],ts:Math.floor(Date.now()/1000),subject:'x'}]}}))""")
    wait("document.querySelectorAll('#orrery .orrery-comm-edge').length>0")


def test_roster_keeps_descendants_together_and_orders_siblings_by_activity(cockpit):
    js, wait, state = cockpit
    js("""(()=>{
      const parent = (name) => currentAgents.find(a=>a.name===name);
      parent('BetaNode').parent_agent='AlphaNode';
      parent('BetaNode').parent_state='child';
      parent('GammaNode').parent_agent='AlphaNode';
      parent('GammaNode').parent_state='child';
      parent('DeltaNode').parent_agent='GammaNode';
      parent('DeltaNode').parent_state='child';
      lastActivity.AlphaNode=10;
      lastActivity.BetaNode=20;
      lastActivity.GammaNode=30;
    })()""")
    rows = js("""(()=>{
      reorderRoster(currentAgents);
      return [...rosterEl.querySelectorAll('.agent')].slice(0,4)
        .map(el=>[el.dataset.agent,Number(el.dataset.rosterDepth)]);
    })()""")
    assert rows == [['AlphaNode',0],['GammaNode',1],['DeltaNode',2],['BetaNode',1]]
    assert js("""(()=>{
      currentAgents.find(a=>a.name==='AlphaNode').parent_state='child';
      currentAgents.find(a=>a.name==='AlphaNode').parent_agent='DeltaNode';
      reorderRoster(currentAgents);
      return new Set([...rosterEl.querySelectorAll('.agent')].map(el=>el.dataset.agent)).size;
    })()""") == len(NAMES)


def test_folded_descendants_are_counted_and_revealed_for_search_or_select(cockpit):
    js, _, state = cockpit
    js.client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    state['agents'][0]['act_state'] = 'wait'
    state['agents'][2].update(parent_state='child', parent_agent='AlphaNode', act_state='work')
    state['agents'][3].update(parent_state='child', parent_agent='GammaNode')
    js("""pollAgents()""")
    js("""window.ringStyle=(name)=>getComputedStyle(tiles.get(name).querySelector('.roster-motion-ring'));""")
    assert js("ringStyle('GammaNode').animationName") == 'spin'
    js("""window.fold=tiles.get('AlphaNode').querySelector('.roster-fold');
      fold.focus();fold.click()""")
    assert js("fold.getAttribute('aria-expanded')") == 'false'
    assert js("fold.textContent.trim()") == '2'
    assert js("document.activeElement===fold")
    assert js("JSON.parse(localStorage.getItem('oc-roster-folds'))") == ['AlphaNode']
    assert js("tiles.get('DeltaNode').getClientRects().length") == 0
    assert js("tiles.get('AlphaNode').hasAttribute('data-folded-working')")
    assert js("ringStyle('AlphaNode').animationName") == 'spin'
    assert js("ringStyle('AlphaNode').animationPlayState") == 'running'
    js.client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    assert js("ringStyle('AlphaNode').animationPlayState") == 'paused'
    assert js("ringStyle('AlphaNode').borderTopColor !== 'rgba(0, 0, 0, 0)'")
    js.client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    assert js("ringStyle('AlphaNode').animationPlayState") == 'running'
    js("showAgentDetail(tiles.get('AlphaNode'))")
    assert js("agentDetail.querySelector('.agent-detail-children').textContent") == 'GammaNode, DeltaNode'
    assert js(POLL)['roster'] == 0

    state['agents'][3]['act_state'] = 'ask'
    js("pollAgents()")
    assert js("fold.dataset.activity") == 'input'
    assert 'need input' in js("fold.getAttribute('aria-label')")
    js("rosterFilter.value='delta';applyRosterFilter(true)")
    assert js("tiles.get('DeltaNode').getClientRects().length") == 1
    assert js("rosterEl.querySelectorAll('.agent:not(.filtered-out)').length") == 1
    js("rosterFilter.value='';applyRosterFilter(true)")
    assert js("tiles.get('DeltaNode').getClientRects().length") == 0

    js("setRosterSelectMode(true);tiles.get('DeltaNode').click()")
    assert js("tiles.get('DeltaNode').getClientRects().length") == 1
    assert js("bulkSelectedAgents.has('DeltaNode')&&(!rosterBulkReboot.disabled)")
    js("setRosterSelectMode(false)")
    assert js("tiles.get('DeltaNode').getClientRects().length") == 0
    js("fold.click()")
    assert js("fold.getAttribute('aria-expanded')") == 'true'
    assert js("ringStyle('AlphaNode').animationName") == 'none'
    assert js("tiles.get('DeltaNode').getClientRects().length") == 1


def test_search_matches_live_model_fields_and_provider(cockpit):
    js, wait, state = cockpit
    state['agents'][0].update(model='Neon', model_id='fixture-astra', model_raw='deepseek-v1',
                              provider='gemini', program='codex')
    js('pollAgents()')
    js('toggleRosterSearch(true)')
    for query in (' NEON ', 'astra', 'deepseek', 'gemini', 'codex'):
        js(f"rosterFilter.value={json.dumps(query)};rosterFilter.dispatchEvent(new Event('input'))")
        assert js("[...tiles].filter(([,el])=>!el.classList.contains('filtered-out')).map(([name])=>name)") == ['AlphaNode']


def test_reenabling_peer_preview_restores_unchanged_machines(cockpit):
    js, wait, state = cockpit
    peer_roster(state)
    js('pollPeerSnapshot()')
    wait('peerStyleLoaded && !peerSnapshotPending')
    groups = "[...rosterEl.querySelectorAll('[data-peer-machine-group]')].map(el=>el.dataset.peerMachineId)"
    initial = js(groups)
    assert len(initial) == 2
    # While visible, polling the same response should still skip parsing.
    assert js("""(async () => {
        const previous = peerLatestSnapshot;
        await pollPeerSnapshot();
        return previous === peerLatestSnapshot;
    })()""")
    js("document.getElementById('peerPreviewToggle').click()")
    assert js(groups) == []
    js("document.getElementById('peerPreviewToggle').click()")
    wait('!peerSnapshotPending')
    assert js(groups) == initial


def test_search_filters_peer_machines_and_keeps_past_before_them(cockpit):
    js, wait, state = cockpit
    state['past_agents'] = [{
        'name': 'ArchivedRun', 'category': 'finished', 'running': False,
        'program': 'claude-code', 'model': 'fixture-model',
        'resume_capability': 'ready', 'observed_active': 1765000000,
    }]
    state['peer_snapshot'] = {
        'configured': True, 'messages': [],
        'machines': [
            {'id': 'peer-pro', 'name': 'pro', 'slug': 'pro', 'isLocal': True},
            {'id': 'peer-wsl', 'name': 'wsl', 'slug': 'wsl', 'peer_id': 'wsl-peer', 'isLocal': False},
            {'id': 'peer-air', 'name': 'air', 'slug': 'air', 'peer_id': 'air-peer', 'isLocal': False},
        ],
        'agents': [
            {'name': 'NeedleOnWsl', 'agent_id': '201', 'machine_id': 'peer-wsl',
             'running': True, 'act_state': 'wait', 'annot': {'role': 'Verifier'},
             'address_confirmation': {'status': 'confirmed'}},
            {'name': 'OtherOnAir', 'agent_id': '202', 'machine_id': 'peer-air',
             'running': True, 'act_state': 'wait', 'annot': {'role': 'Archivist'},
             'address_confirmation': {'status': 'confirmed'}},
        ],
    }
    js('Promise.all([pollAgents(),pollPeerSnapshot()])')
    wait("document.querySelectorAll('[data-peer-machine-group]').length === 2")
    order = """[...rosterEl.children].map(el=>el.id||el.getAttribute('data-peer-machine-id')
      ||el.getAttribute('data-agent')||'?')"""
    initial = js(order)
    assert initial[-1] == 'rosterPast'
    assert initial[-3:] == ['peer-wsl', 'peer-air', 'rosterPast']

    js("toggleRosterSearch(true);setPastPeriod('7d')")
    wait("!rosterPast.hidden && Boolean(rosterPast.querySelector('.agent.past'))")
    js("rosterFilter.value='Needle';applyRosterFilter(true)")
    assert js("rosterEl.querySelectorAll(':scope > [data-peer-machine-group=\\\"1\\\"]').length") == 1
    assert js("document.querySelector('[data-peer-machine-group]').dataset.peerMachineId") == 'peer-wsl'
    assert js("document.querySelectorAll('#roster [data-peer-remote=\\\"1\\\"]').length") == 1
    assert js("Boolean(document.querySelector('[data-peer-party-key=\\\"v1:peer-wsl:201\\\"]'))")
    assert js("!document.querySelector('[data-peer-party-key=\\\"v1:peer-air:202\\\"]')")
    assert js("rosterPast.nextElementSibling === document.querySelector('[data-peer-machine-group]')")
    assert js("""(() => {const prev=rosterPast.previousElementSibling;
      return Boolean(prev&&prev.classList.contains('agent')&&!prev.hasAttribute('data-peer-remote'));})()""")

    js("rosterFilter.value='';applyRosterFilter(true)")
    assert js("document.querySelectorAll('[data-peer-machine-group]').length") == 2
    assert js(order) == initial
    assert js("rosterEl.lastElementChild === rosterPast")


def test_peer_only_search_does_not_report_no_matching_agents(cockpit):
    js, wait, state = cockpit
    state['peer_snapshot'] = peer_search_snapshot(
        {'name': 'NeedleOnWsl', 'agent_id': '201', 'machine_id': 'peer-wsl',
         'running': True, 'act_state': 'wait', 'annot': {'role': 'Verifier'},
         'address_confirmation': {'status': 'confirmed'}},
    )
    js('Promise.all([pollAgents(),pollPeerSnapshot()])')
    wait("document.querySelectorAll('[data-peer-machine-group]').length === 2")
    js("toggleRosterSearch(true)")
    js("rosterFilter.value='Needle';applyRosterFilter(true)")
    assert js("rosterFilterStatus.hidden") is True
    assert js("Boolean(document.querySelector('[data-peer-party-key=\"v1:peer-wsl:201\"]'))")

    js("setRosterGrouping('team')")
    assert js("document.querySelectorAll('[data-peer-team-row]').length") == 1
    assert js("rosterFilterStatus.hidden") is True
    assert not js("document.querySelector('[data-peer-party-key=\"v1:peer-wsl:201\"]').classList.contains('filtered-out')")

    js("rosterFilter.value='nobody-here';applyRosterFilter(true)")
    assert js("rosterFilterStatus.hidden") is False


def test_search_poll_keeps_past_in_place_and_resume_focused(cockpit):
    js, wait, state = cockpit
    state['past_agents'] = [{
        'name': 'ArchivedRun', 'category': 'finished', 'running': False,
        'program': 'claude-code', 'model': 'fixture-model',
        'resume_capability': 'ready', 'observed_active': 1765000000,
    }]
    state['peer_snapshot'] = peer_search_snapshot(
        {'name': 'RunnerOnWsl', 'agent_id': '201', 'machine_id': 'peer-wsl',
         'running': True, 'act_state': 'wait', 'annot': {'role': 'Verifier'},
         'address_confirmation': {'status': 'confirmed'}},
    )
    js('Promise.all([pollAgents(),pollPeerSnapshot()])')
    wait("document.querySelectorAll('[data-peer-machine-group]').length === 2")

    js("toggleRosterSearch(true);setPastPeriod('7d')")
    wait("!rosterPast.hidden && Boolean(rosterPast.querySelector('.agent.past'))")
    js("rosterFilter.value='Run';applyRosterFilter(true)")
    assert js("Boolean(rosterPast.querySelector('.agent.past'))")
    js("rosterPast.querySelector('.agent.past').click()")
    wait("Boolean(document.activeElement?.classList.contains('past-resume'))")

    js("Promise.all([pollAgents(),pollPeerSnapshot()])")
    assert js("document.activeElement === document.querySelector('.past-resume')")
    assert js("!rosterPast.hidden")
    assert js("rosterPast.nextElementSibling?.dataset.peerMachineId") == 'peer-wsl'


def test_selected_peer_row_keeps_its_mark_while_typing_search(cockpit):
    js, wait, state = cockpit
    state['peer_snapshot'] = peer_search_snapshot(
        {'name': 'NeedleOnWsl', 'agent_id': '201', 'machine_id': 'peer-wsl',
         'running': True, 'act_state': 'wait', 'annot': {'role': 'Verifier'},
         'address_confirmation': {'status': 'confirmed'}},
    )
    js('Promise.all([pollAgents(),pollPeerSnapshot()])')
    wait("document.querySelectorAll('[data-peer-machine-group]').length === 2")
    selector = '[data-peer-party-key="v1:peer-wsl:201"]'
    js("selectedRemotePartyKey='v1:peer-wsl:201';syncRemoteRosterSelection()")
    assert js(f"document.querySelector({json.dumps(selector)}).classList.contains('sel')")

    js("toggleRosterSearch(true)")
    js("rosterFilter.value='Needle';applyRosterFilter(true)")
    assert js(f"document.querySelector({json.dumps(selector)}).classList.contains('sel')")
    js("rosterFilter.value='Need';applyRosterFilter(true)")
    assert js(f"document.querySelector({json.dumps(selector)}).classList.contains('sel')")
    js("rosterFilter.value='';applyRosterFilter(true)")
    assert js(f"document.querySelector({json.dumps(selector)}).classList.contains('sel')")
