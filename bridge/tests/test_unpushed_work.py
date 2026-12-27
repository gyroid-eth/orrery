"""One on-demand local Git snapshot. Only synthetic Dashboard and roster data."""
import asyncio

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from test_cockpit_tour import tour_browser
from test_mini_orrery_selection import mini_browser


def test_only_direct_local_card_reads_reach_dashboard(monkeypatch):
    import orrery_backend as backend

    path = '/api/unpushed-work?name=Pilot'
    opt_in = 'X-Orrery-Unpushed-Work'
    calls = []

    async def dashboard(request):
        calls.append((request.path_qs, request.headers.getall(opt_in, []), request.headers.get('Cookie')))
        if request.query.get('name') == 'Helper':
            raise web.HTTPFound(path)
        return web.json_response({'ok': True})

    async def run():
        app = web.Application()
        app.router.add_get('/api/unpushed-work', dashboard)
        async with TestServer(app, host='127.0.0.1') as source, ClientSession() as session:
            monkeypatch.setattr(backend, 'DASHBOARD_URL', str(source.make_url('/').origin()))
            bridge = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
            bridge[backend.HTTP_SESSION_KEY] = session
            for prefix in ('/api/', '/network/'):
                bridge.router.add_route('*', prefix + '{tail:.*}', backend.proxy_dashboard_passthrough)
            async with TestClient(TestServer(bridge, host='127.0.0.1')) as client:
                origin = str(client.make_url('/').origin())
                headers = {opt_in: '1', 'Origin': origin, 'Referer': origin + '/cockpit.html', 'Cookie': 'fixture=1'}
                async with client.get(path, headers=headers) as result:
                    assert result.status == 200 and result.headers['Cache-Control'] == 'no-store'
                    assert calls == [(path, ['1'], None)]
                async with client.get(path.replace('Pilot', 'Helper'), headers=headers, allow_redirects=False) as result:
                    assert result.status == 302
                assert (await client.get(path)).status == 403
                assert (await client.get('/network' + path, headers=headers)).status == 403
                for extra in ({'Sec-Fetch-Site': 'same-site'}, {'Referer': backend.DASHBOARD_URL + '/'},
                              {'X-Forwarded-For': '127.0.0.1'}, {'Origin': backend.DASHBOARD_URL}):
                    assert (await client.get(path, headers=headers | extra)).status == 403
                assert (await client.get(path, headers=[(opt_in, '1')] * 2)).status == 403
                assert (await client.post(path, json={}, headers=headers)).status == 405
                for query in ('&name=Helper', '&path=fixture', '@peer'):
                    assert (await client.get(path + query, headers=headers)).status == 400
                monkeypatch.setattr(backend, 'DASHBOARD_URL', backend.DASHBOARD_URL.replace('http:', 'https:'))
                assert (await client.get(path, headers=headers)).status == 403
        assert len(calls) == 2

    asyncio.run(run())


@pytest.fixture
def work_card(mini_browser):
    _, evaluate = mini_browser
    evaluate("""(() => {
      const original = window.fetch;
      window.checks = [];
      window.fetch = (url, options) => {
        if (!String(url).startsWith('/api/unpushed-work')) return original(url, options);
        return new Promise(reply => checks.push({url, options, at:performance.now(), reply}));
      };
      window.place = {folder:'garden',repository:null,state:'git',unpushed:0,uncommitted:false,
        shared_with:[],shared_more:0};
      window.snapshot = {ok:true,name:'Pilot',known:true,source:'file_reservations',
        checked_at:'2026-01-01T12:00:00Z',places:[place],more:0,unchecked:false};
      window.workText = () => agentDetail.querySelector('.agent-detail-work')?.innerText || '';
      window.wait = (ms=350) => new Promise(resolve => setTimeout(resolve, ms));
      window.answer = async (data=snapshot, status=200, request=checks.at(-1)) => {
        if (!request) return workText();
        const response = new Response(typeof data==='string' ? data : JSON.stringify(data), {status});
        // A timer may fire before Response.json() has read the body.
        const read = response.json.bind(response);
        const consumed = new Promise(resolve => { response.json = () => read().finally(resolve); });
        request.reply(response);
        if (response.ok) await Promise.race([consumed, wait(1000)]);
        await wait(0);
        return workText();
      };
      permissionApi=55;permissionApiCheckedAt=performance.now();
      currentAgents.forEach(tileFor);
      window.pilot = tiles.get('Pilot');
      window.helper = tiles.get('Helper');
    })()""")
    return evaluate


def test_open_once_and_keep_focus_through_redraw_and_mini_escape(work_card):
    result = work_card("""(async () => {
      pilot.dispatchEvent(new MouseEvent('mouseenter'));
      pilot.dispatchEvent(new MouseEvent('mouseleave'));
      await wait();
      const passed = checks.length;
      const start = performance.now();
      pilot.focus();
      showAgentDetail(pilot);
      await wait();
      const first = checks[0];
      const text = await answer();
      currentAgentNamed('Pilot').annot = {role:'Review'};
      showAgentDetail(pilot);
      await wait();
      const stable = workText() === text && document.activeElement === pilot;
      const opened = checks.length;
      hideAgentDetail(pilot);
      const node = () => document.querySelector('#orrery [data-agent="Helper"]');
      const draw = () => document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const key = (el, key) => el.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}));
      node().focus(); key(node(),'F2');
      const control = document.activeElement;
      draw();
      await wait();
      draw();
      const mini = await answer({...snapshot,name:'Helper',places:[{...place,unpushed:2,uncommitted:true}]});
      draw();
      await wait();
      const kept = document.activeElement === control && agentDetail.hasAttribute('data-mini-dock') &&
        detailAnchor === node() && workText() === mini;
      key(document.activeElement,'Escape');
      return {passed,opened,text,stable,delayed:first?.at-start>=295,mini,kept,
        paths:checks.map(c=>c.url),opted:checks.every(c=>c.options.headers['X-Orrery-Unpushed-Work']==='1'),
        closed:agentDetail.hidden && !workText() && document.activeElement===node()};
    })()""")
    assert result['passed'] == 0 and result['opened'] == 1 and result['delayed']
    assert result['paths'] == ['/api/unpushed-work?name=Pilot', '/api/unpushed-work?name=Helper']
    assert '0 unpushed · No changes' in result['text'] and result['stable']
    assert '2 unpushed · Uncommitted changes' in result['mini']
    assert result['opted'] and result['kept'] and result['closed']


def test_discard_closed_replaced_and_reused_names_and_skip_peer_and_demo(work_card):
    result = work_card("""(async () => {
      pilot.focus(); await wait();
      const old = checks.at(-1);
      hideAgentDetail(pilot); showAgentDetail(pilot); await wait();
      await answer({...snapshot,places:[{...place,unpushed:2}]});
      const current = await answer(snapshot,200,old);
      hideAgentDetail(pilot); showAgentDetail(pilot);
      const fresh = !workText();
      await wait();
      const reused = checks.at(-1);
      currentAgentNamed('Pilot').mail_agent_id = 123;
      showAgentDetail(pilot); await wait();
      const changed = await answer(snapshot,200,reused);
      hideAgentDetail(pilot); showAgentDetail(pilot); await wait();
      const switched = checks.at(-1);
      helper.focus(); await answer(snapshot,200,switched);
      const clean = !workText();
      hideAgentDetail(helper);
      OrreryDemo.on = true; showAgentDetail(helper); await wait();
      hideAgentDetail(helper); OrreryDemo.on = false;
      helper.__ocPeerDetail = {...agentDetailModel(currentAgentNamed('Helper'),'',[],55),raw:{}};
      showAgentDetail(helper); await wait();
      return {current,fresh,changed,clean,aborted:[old,reused,switched].every(c=>c?.options.signal.aborted),
        names:checks.map(c=>c.url.split('=')[1])};
    })()""")
    assert result['names'] == ['Pilot'] * 4
    assert '2 unpushed' in result['current'] and result['fresh'] and not result['changed']
    assert result['aborted'] and result['clean']


def test_partial_unknown_unsupported_and_failed_checks(work_card):
    work_card("pilot.focus()")
    text = work_card("""(async () => {
      await wait();
      return answer({...snapshot,unchecked:true,more:2,places:[
        {...place,folder:'<garden>',repository:'one',uncommitted:null,shared_with:['A','B','C'],shared_more:1},
        {...place,folder:'<garden>',repository:'two',state:'unavailable',unpushed:null,uncommitted:true},
        {...place,state:'no_remote',unpushed:null},
        {...place,state:'no_remote_refs',unpushed:null,uncommitted:null},
        {...place,state:'not_git',unpushed:null,uncommitted:null}]});
    })()""")
    for value in ('<garden> (one)', '0 unpushed · Changes unknown', 'Also reserved by A, B, C +1',
                  '<garden> (two)', 'Unpushed count unknown · Uncommitted changes', 'No remote · No changes',
                  'No remote-tracking refs · Changes unknown', 'Outside Git', '2 more places',
                  'Some reservations could not be checked'):
        assert value in text
    assert not work_card("Boolean(agentDetail.querySelector('garden'))")
    later = work_card("""(async () => {
      const texts = [];
      for (const [status,body] of [[200,{...snapshot,known:false,places:[]}],[403,'denied'],[404,'old'],
          [503,'busy'],[200,'invalid'],[200,{...snapshot,name:'Other'}]]) {
        hideAgentDetail(pilot); showAgentDetail(pilot); await wait();
        texts.push(await answer(body,status));
      }
      return texts;
    })()""")
    assert 'Unknown' in later[0] and '0 unpushed' not in later[0]
    assert later[1:3] == ['', '']
    assert all('Could not check' in text and 'garden' not in text for text in later[3:])
