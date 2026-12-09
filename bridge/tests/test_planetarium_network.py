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
    return {}, None, {'/network/?embed=1&view=net': page}


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_goo_opens_telemetry_network_from_lineage(tour_browser):
    client, evaluate = tour_browser
    set_mode(evaluate, 'orrery')
    assert evaluate(OPEN) == {'network': False, 'own': False, 'src': None}
    evaluate("document.querySelectorAll('.flight-guide:not([hidden]) .flight-close').forEach(b=>b.click())")
    open_goo(evaluate)
    point = evaluate("""(()=>{
      const button=document.querySelector('#gooUI [aria-label="Telemetry"]');
      if(!button)return null;
      const {left,top,width,height}=button.getBoundingClientRect();
      return {x:left+width/2,y:top+height/2};
    })()""")
    assert point is not None, 'The normal graph menu must offer Telemetry'
    assert evaluate(f"document.elementFromPoint({point['x']},{point['y']})"
                    ".closest('.goo-bubble')?.getAttribute('aria-label')") == 'Telemetry'
    for event, buttons in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=event, button='left', buttons=buttons, clickCount=1, **point)
    assert wait(evaluate, "document.activeElement.id==='networkClose'")
    assert evaluate(OPEN) == {'network': True, 'own': False, 'src': '/network/?embed=1&view=net'}
    evaluate("document.getElementById('networkClose').click()")
    assert evaluate("document.activeElement.id") == 'gooAnchor'
    assert evaluate("OC.miniView().mode") == 'orrery'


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
