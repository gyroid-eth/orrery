"""The full-screen menu item opens the current graph."""
import pytest

from test_cockpit_tour import tour_browser
from test_goo_menu import click_bubble, open_goo, wait

OPEN = """(()=>{
  const on=id=>Boolean(document.getElementById(id)?.classList.contains('on'));
  return {network:on('networkOverlay'),own:on('planetariumOverlay'),
    src:document.getElementById('networkFrame').getAttribute('src')};
})()"""

# Record what the cockpit posts into the embedded page.
SPY = """(()=>{window.__sent=[];
  document.getElementById('networkFrame').contentWindow.postMessage=
    message=>window.__sent.push(message);})()"""
SENT = "window.__sent.filter(m=>/^net-/.test(m.type)).map(m=>m.name?m.type+':'+m.name:m.type)"


def set_mode(evaluate, mode):
    evaluate(f"OC.setMiniView('{mode}')")
    assert wait(evaluate, f"OC.miniView().mode==='{mode}'")


# The item's name, as the menu, the help map and OrreryGoo show it.
ITEM = """(()=>{const b=document.querySelector('.goo-bubble[data-goo="planetarium"]');
  return [b.getAttribute('aria-label'),OrreryTooltip.resolveLabel(b),b.dataset.name,
    OrreryGoo.state().items.find(i=>i.id==='planetarium').name,b.getAttribute('data-icon'),
    b.querySelector('use').getAttribute('href')];})()"""


def item_is(evaluate, name):
    assert wait(evaluate, "OrreryGoo.state().items.find(i=>i.id==='planetarium').name==='Full screen'")
    assert evaluate(ITEM) == [f'Full screen · {name}'] * 2 + ['Full screen'] * 2 + ['fullscreen', '#ico-a-fullscreen']


@pytest.fixture
def dashboard_page():
    page = ('text/html; charset=utf-8', b'<!doctype html><title>network</title>')
    graph = ('text/html; charset=utf-8', b"""<!doctype html><title>graph</title>
      <script src="/telemetry_light.js"></script><input value="FixtureMask">
      <script>
        window.disposeWorktrees=()=>parent.disposed=(parent.disposed||0)+1;
        addEventListener('message',e=>{
          if(e.data.type==='orrery-worktrees-roster')window.roster=e.data;
        });
        parent.postMessage({type:'orrery-worktrees-ready',version:2},location.origin);
      </script>""")
    return {'oc-first-flight-v1': '{"seen":true}'}, None, {'/network/?embed=1&view=net': page, '/network/worktrees.html?embed=1': graph}


def test_graph_menu_has_no_telemetry_shortcut(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'orrery')
    open_goo(evaluate)
    assert evaluate("""!document.querySelector('#gooUI [data-goo="telemetry"]')""")
    assert evaluate("OrreryGoo.state().items.every(item=>item.id!=='telemetry')")
    assert evaluate(OPEN) == {'network': False, 'own': False, 'src': None}


@pytest.mark.parametrize(('mode', 'name', 'close'), [
    ('network', 'Focus', "document.querySelector('.lineage-close').click()"),
    ('telemetry', 'Planetarium', "window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))"),
])
def test_focus_and_planetarium_expand_the_same_graph(tour_browser, mode, name, close):
    _, evaluate = tour_browser
    set_mode(evaluate, mode)
    item_is(evaluate, name)
    assert evaluate(OPEN) == {'network': False, 'own': False, 'src': None}
    mini_width = evaluate("window.testMini=document.getElementById('orrery');testMini.clientWidth")
    open_goo(evaluate)
    evaluate("document.querySelector('[data-goo=planetarium]').click()")
    assert wait(evaluate, "document.querySelector('#planetariumOverlay.on #orrery')===testMini", 8)
    assert evaluate(OPEN) == {'network': False, 'own': True, 'src': None}
    assert evaluate("testMini.clientWidth") > mini_width
    assert evaluate("document.activeElement.getAttribute('aria-label')") == f'Close {name}'
    evaluate(close)
    assert wait(evaluate, "document.querySelector('#mailRail #orrery')===testMini")
    assert evaluate(OPEN) == {'network': False, 'own': False, 'src': None}
    assert evaluate("OC.miniView().mode") == mode


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_closing_pauses_and_reopening_resumes_the_same_document(tour_browser):
    _, evaluate = tour_browser
    evaluate("openNetwork()")
    first = evaluate(OPEN)['src']
    # Let the first document finish before spying on its window.
    assert wait(evaluate, "document.getElementById('networkFrame').contentDocument?.readyState==='complete'"
                          "&&document.getElementById('networkFrame').contentWindow.location.pathname.startsWith('/network')", 8)
    evaluate(SPY)
    evaluate("document.getElementById('networkClose').click()")
    assert evaluate(SENT) == ['net-pause']
    evaluate("openNetwork()")
    assert evaluate(SENT) == ['net-pause', 'net-resume']
    assert evaluate(OPEN)['src'] == first
    assert evaluate("__sent.find(m=>m.type==='net-resume').view") == 'net'


def test_closing_marks_the_planetarium_tour_step_once(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'network')
    count = evaluate("""(()=>{let n=0;
      document.addEventListener('oc:planetarium-closed',()=>n++);
      OrreryRail.openFullGraph();OrreryRail.closePlanetarium();OrreryRail.closePlanetarium();return n;})()""")
    assert count == 1


def test_lineage_keeps_the_cockpit_map(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'orrery')
    item_is(evaluate, 'Lineage')
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Full screen · Lineage')
    assert wait(evaluate, "document.querySelector('#planetariumOverlay.on')!==null", 8)
    assert evaluate(OPEN) == {'network': False, 'own': True, 'src': None}


def test_full_screen_tooltip_updates_while_open(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'orrery')
    open_goo(evaluate)
    evaluate("OrreryTooltip.show(document.querySelector('[data-goo=planetarium]'))")
    tooltip = "OrreryTooltip.element().querySelector('.orrery-tip-text').textContent"
    assert wait(evaluate, f"{tooltip}==='Full screen · Lineage'")
    set_mode(evaluate, 'network')
    assert wait(evaluate, f"{tooltip}==='Full screen · Focus'")
    item_is(evaluate, 'Focus')


def test_an_unanswered_dashboard_says_so_and_the_next_open_retries(tour_browser):
    # The static test server has no /network/, as with ORRERY Telemetry down.
    _, evaluate = tour_browser
    evaluate("openNetwork()")
    assert wait(evaluate, "!document.getElementById('networkOffline').hidden", 8)
    assert evaluate("""[document.getElementById('networkFrame').hidden,
      document.getElementById('networkFrame').getAttribute('src'),
      document.getElementById('networkOffline').getBoundingClientRect().height>0]""") == [True, None, True]
    assert evaluate("""(()=>{closeNetwork();openNetwork();
      return [document.getElementById('networkOffline').hidden,
        document.getElementById('networkFrame').getAttribute('src')];})()""") == [True, '/network/?embed=1&view=net']


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_worktrees_entry_theme_and_frame_actions(tour_browser):
    client, evaluate = tour_browser
    evaluate("OrreryColorTheme.setPreference('light')")
    evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px')")
    assert wait(evaluate, "Math.abs(mailRail.getBoundingClientRect().width-260)<2")
    ax, ay = evaluate("""(()=>{const r=gooAnchor.getBoundingClientRect();
      return [r.x+r.width/2,r.y+r.height/2]})()""")
    for action in ('mouseMoved', 'mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=action, x=ax, y=ay, button='left', clickCount=1)
    assert wait(evaluate, "gooAnchor.getAttribute('aria-expanded')==='true' && !gooUI.getAnimations({subtree:true}).length")
    x, y = evaluate("""(()=>{const r=document.querySelector('[data-goo=worktrees]').getBoundingClientRect();
      return [r.x+r.width/2,r.y+r.height/2]})()""")
    assert evaluate(f"document.elementFromPoint({x},{y}).closest('.goo-bubble')?.dataset.goo") == 'worktrees'
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=(ax+x)/2, y=(ay+y)/2)
    for action in ('mouseMoved', 'mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=action, x=x, y=y, button='left', clickCount=1)
    assert wait(evaluate, "networkFrame.contentDocument?.title==='graph' && !networkFrame.hidden")
    assert evaluate(OPEN) == {'network': True, 'own': False, 'src': '/network/worktrees.html?embed=1'}
    assert evaluate("""[networkTitle.textContent,document.querySelector('.network-note').hidden,
      networkClose.getAttribute('aria-label'),document.activeElement.id]""") == ['Graph', True, 'Close Graph', 'networkClose']
    light = "networkFrame.contentDocument.documentElement.dataset.colorTheme==='light'"
    assert wait(evaluate, light)
    evaluate("OrreryColorTheme.setPreference('dark')")
    assert wait(evaluate, f'!({light})')
    evaluate("""window.actions=[];
      document.addEventListener('oc:telemetry-return',e=>actions.push('return '+e.detail.name));
      jumpToAgent=name=>actions.push('jump '+name);
      window.signal=(type,extra={},origin=location.origin,source=networkFrame.contentWindow)=>
        dispatchEvent(new MessageEvent('message',{origin,source,data:{type,...extra}}));
      window.firstFrame=networkFrame;window.firstWindow=networkFrame.contentWindow;
      signal('orrery-network-close',{},'https://example.invalid');
      signal('orrery-network-close',{},location.origin,window)""")
    assert evaluate(OPEN)['network'] and evaluate('actions') == []
    evaluate("signal('orrery-network-close')")
    assert evaluate("!firstFrame.isConnected && disposed===1 && document.activeElement===gooAnchor")
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Worktrees')
    assert wait(evaluate, "!!networkFrame.contentWindow.roster")
    evaluate("""signal('orrery-network-close',{},location.origin,firstWindow);
      liveRosterAgents=[{name:'Fixture',created:1,running:true,act_state:'work',annot:{role:'Test'},
        mail_instance_id:'local',mail_agent_id:1,session_action_revision:'a'.repeat(64),token:'private'}];
      window.refreshRoster=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:liveRosterAgents}}));
      refreshRoster()""")
    assert wait(evaluate, "networkFrame.contentWindow.roster?.agents[0]?.state==='work'")
    assert evaluate("networkFrame.contentWindow.roster.agents") == [
        {'name': 'Fixture', 'machine': '', 'state': 'work', 'role': 'Test'}]
    evaluate("""window.target={name:'Fixture',machine:'',generation:networkFrame.contentWindow.roster.generation};
      signal('orrery-jump',{...target,machine:'other'});
      liveRosterAgents[0].created=2;
      signal('orrery-jump',target);
      liveRosterAgents[0].act_state='wait';refreshRoster()""")
    assert wait(evaluate, "networkFrame.contentWindow.roster?.agents[0]?.state==='wait'")
    evaluate("signal('orrery-jump',target)")
    assert evaluate(OPEN)['network'] and evaluate('actions') == []
    # A replacement can retain its name, creation time and Mail identity.
    evaluate("""target.generation=networkFrame.contentWindow.roster.generation;
      liveRosterAgents[0].session_action_revision='b'.repeat(64);
      signal('orrery-jump',target);refreshRoster()""")
    assert evaluate(OPEN)['network'] and evaluate('actions') == []
    assert wait(evaluate, "networkFrame.contentWindow.roster.generation!==target.generation")
    evaluate("""signal('orrery-jump',target);target.generation=networkFrame.contentWindow.roster.generation;
      delete liveRosterAgents[0].session_action_revision;refreshRoster()""")
    assert wait(evaluate, "networkFrame.contentWindow.roster.generation!==target.generation")
    evaluate("target.generation=networkFrame.contentWindow.roster.generation;signal('orrery-jump',target)")
    assert evaluate(OPEN)['network'] and evaluate('actions') == []
    evaluate("liveRosterAgents[0].session_action_revision='b'.repeat(64);refreshRoster()")
    assert wait(evaluate, "networkFrame.contentWindow.roster.generation!==target.generation")
    evaluate("signal('orrery-jump',{...target,generation:networkFrame.contentWindow.roster.generation})")
    assert evaluate('actions') == ['return Fixture', 'jump Fixture']
    assert not evaluate(OPEN)['network'] and evaluate("document.activeElement.id") != 'gooAnchor'
    assert evaluate("disposed===2 && !worktreesSession")
    evaluate("openNetwork()")
    assert wait(evaluate, "networkFrame.contentDocument?.title==='network'")
    assert evaluate("networkTitle.textContent==='Planetarium'&&!document.querySelector('.network-note').hidden")
    evaluate("networkClose.click()")
    assert evaluate("document.activeElement.id") == 'gooAnchor'


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_worktrees_peer_jump_never_substitutes_local(tour_browser):
    _, evaluate = tour_browser
    evaluate("openNetwork('worktrees')")
    assert wait(evaluate, "!!networkFrame.contentWindow.roster")
    evaluate("""window.jumps=[];
      jumpToAgent=name=>jumps.push(name);
      openRemoteAgentTab=(agent,machine)=>jumps.push(agent.name+'@'+machine.slug);
      liveRosterAgents=[{name:'Fixture',running:true,created:1}];
      peerLatestSnapshot={configured:true,machines:[{peer_id:'node-b',slug:'node-b',isLocal:false,
        mail_instance_id:'b',connection:{state:'connected',directory_stale:false}}],
        agents:[{name:'Fixture',peer_id:'node-b',mail_instance_id:'b',agent_id:2,isLocal:false,running:true}]};
      peerSnapshotPending=0;peerSnapshotCurrent=true;
      window.OrreryPeerFixture={...OrreryPeerFixture,isEnabled:()=>true};
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:liveRosterAgents}}))""")
    assert wait(evaluate, "networkFrame.contentWindow.roster.agents.length===2")
    evaluate("""window.peerJump=()=>dispatchEvent(new MessageEvent('message',{
      origin:location.origin,source:networkFrame.contentWindow,data:{type:'orrery-jump',
      name:'Fixture',machine:'node-b',generation:networkFrame.contentWindow.roster.generation}}));
      peerLatestSnapshot.machines[0].connection.directory_stale=true;peerJump()""")
    assert evaluate("!jumps.length && !!worktreesSession")
    evaluate("peerLatestSnapshot.machines[0].connection.directory_stale=false;peerJump()")
    assert evaluate("jumps") == ['Fixture@node-b']
    assert evaluate("!worktreesSession && disposed===1")


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_worktrees_disposes_before_native_graph_or_close(tour_browser):
    _, evaluate = tour_browser
    assert evaluate("!document.querySelector('iframe[src*=worktrees]')")
    for i, action in enumerate(("networkClose.click()",
                                "networkOverlay.dispatchEvent(new MouseEvent('mousedown'))",
                                """networkFrame.contentWindow.eval(
                                  "parent.postMessage({type:'orrery-worktrees-orbit'},location.origin)")"""), 1):
        evaluate("openNetwork('worktrees');window.opened=networkFrame")
        assert wait(evaluate, "!!opened.contentWindow.roster")
        evaluate(action)
        assert wait(evaluate, f"!opened.isConnected && disposed==={i} && !worktreesSession")
    assert wait(evaluate, "document.getElementById('planetariumOverlay').classList.contains('on')")
    assert evaluate(OPEN) == {'network': False, 'own': True, 'src': None}


def test_worktrees_missing_page_requires_update(tour_browser):
    _, evaluate = tour_browser
    evaluate("openNetwork('worktrees')")
    assert wait(evaluate, "!networkOffline.hidden && !worktreesSession")
    assert evaluate("networkOffline.textContent.includes('Update ORRERY Telemetry')")
    assert evaluate(OPEN)['src'] is None
    evaluate("networkClose.click()")
    assert evaluate("document.activeElement===gooAnchor")


@pytest.fixture
def old_dashboard(dashboard_page):
    dashboard_page[2]['/network/worktrees.html?embed=1'] = (
        'text/html', b'<title>old</title><script>parent.postMessage({type:"orrery-worktrees-ready",version:1},location.origin)</script>')
    return dashboard_page


@pytest.mark.parametrize('tour_browser', ['old_dashboard'], indirect=True)
def test_worktrees_waits_for_v2_and_cancels_previous_open(tour_browser):
    _, evaluate = tour_browser
    evaluate("""openNetwork('worktrees');window.oldFrame=networkFrame;closeNetwork();
      openNetwork('worktrees')""")
    assert wait(evaluate, "networkFrame.contentDocument?.title==='old'")
    assert evaluate("!oldFrame.isConnected && networkFrame.hidden && networkOffline.hidden")
    assert wait(evaluate, "!networkOffline.hidden && !worktreesSession", 10)
    assert evaluate(OPEN)['src'] is None
    evaluate("networkClose.click()")
    assert evaluate("document.activeElement===gooAnchor")


@pytest.fixture
def masked_dashboard(dashboard_page):
    storage, prefs, responses = dashboard_page
    storage['orrery.demo-mode.v1'] = '1'
    responses['/telemetry/identity'] = ('application/json', b'{"users":["FixtureMask"]}')
    return storage, prefs, responses


@pytest.mark.parametrize('tour_browser', ['masked_dashboard'], indirect=True)
def test_keyboard_worktrees_and_escape_in_masked_frame(tour_browser):
    client, evaluate = tour_browser
    assert wait(evaluate, "document.documentElement.dataset.demo==='on'")
    evaluate("gooAnchor.focus()")

    def key(name, code):
        for event in ('keyDown', 'keyUp'):
            client.call('Input.dispatchKeyEvent', type=event, key=name, code=name, windowsVirtualKeyCode=code,
                        text='\r' if event == 'keyDown' and name == 'Enter' else '')

    key('ArrowUp', 38)
    assert wait(evaluate, "document.activeElement.dataset.goo==='worktrees'")
    evaluate("""window.frameWatches=new Set();
      const schedule=requestAnimationFrame.bind(window),cancel=cancelAnimationFrame.bind(window);
      window.requestAnimationFrame=fn=>{
        if(fn.name!=='watch')return schedule(fn);
        const id=schedule(t=>{frameWatches.delete(id);fn(t)});
        frameWatches.add(id);return id;
      };
      window.cancelAnimationFrame=id=>{frameWatches.delete(id);cancel(id)}""")
    key('Enter', 13)
    assert wait(evaluate, "networkFrame.contentDocument?.title==='graph' && networkFrame.contentDocument.__orreryDemoObserved"), evaluate(OPEN)
    assert evaluate("document.activeElement.id") == 'networkClose'
    assert evaluate("frameWatches.size===1")
    evaluate("window.removed=networkFrame;window.maskedDoc=removed.contentDocument")
    key('Escape', 27)
    assert wait(evaluate, "!networkOverlay.classList.contains('on')&&document.activeElement===gooAnchor")
    assert evaluate("!removed.isConnected && !removed.__orreryDemoFrame && !maskedDoc.__orreryDemoObserved")
    assert evaluate("new Promise(resolve=>requestAnimationFrame(()=>resolve(frameWatches.size)))") == 0


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_parent_escape_ignores_ime_and_accepts_keycode_27(tour_browser):
    _, evaluate = tour_browser
    evaluate("openNetwork('worktrees')")
    for fields in ("key:'Escape',keyCode:229", "key:'Escape',keyCode:27,isComposing:true"):
        evaluate(f"window.dispatchEvent(new KeyboardEvent('keydown',{{{fields}}}))")
        assert evaluate(OPEN)['network']
    evaluate("window.dispatchEvent(new KeyboardEvent('keydown',{keyCode:27}))")
    assert not evaluate(OPEN)['network']
    assert evaluate("document.activeElement.id") == 'gooAnchor'
