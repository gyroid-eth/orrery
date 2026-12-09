"""The graph menu's full-screen item: Planetarium (the network) or Lineage."""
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
  return [b.getAttribute('aria-label'),b.title||b.dataset.tip||b.getAttribute('aria-label'),b.dataset.name,
    OrreryGoo.state().items.find(i=>i.id==='planetarium').name];})()"""


def item_is(evaluate, name):
    assert wait(evaluate, f"OrreryGoo.state().items.find(i=>i.id==='planetarium').name==='{name}'")
    assert evaluate(ITEM) == [name] * 4


@pytest.fixture
def dashboard_page():
    page = ('text/html; charset=utf-8', b'<!doctype html><title>network</title>')
    return {}, None, {'/network/?embed=1&view=net': page}


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
@pytest.mark.parametrize('mode', ['network', 'telemetry'])
def test_focus_and_planetarium_views_open_the_network(tour_browser, mode):
    _, evaluate = tour_browser
    set_mode(evaluate, mode)
    item_is(evaluate, 'Planetarium')
    assert evaluate(OPEN) == {'network': False, 'own': False, 'src': None}
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Planetarium')
    assert wait(evaluate, "document.getElementById('networkOverlay').classList.contains('on')", 8)
    # Focus moves into the screen, so the menu's tooltip does not stay over it.
    assert wait(evaluate, "document.activeElement.id==='networkOverlay'")
    state = evaluate(OPEN)
    assert not state['own']
    assert state['src'] == '/network/?embed=1&view=net'


@pytest.mark.parametrize('tour_browser', ['dashboard_page'], indirect=True)
def test_closing_pauses_and_reopening_resumes_the_same_document(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'network')
    evaluate("OrreryRail.openFullGraph()")
    first = evaluate(OPEN)['src']
    # Let the first document finish before spying on its window.
    assert wait(evaluate, "document.getElementById('networkFrame').contentDocument?.readyState==='complete'"
                          "&&document.getElementById('networkFrame').contentWindow.location.pathname.startsWith('/network')", 8)
    evaluate(SPY)
    evaluate("document.getElementById('networkClose').click()")
    assert evaluate(SENT) == ['net-pause']
    evaluate("OrreryRail.openFullGraph()")
    assert evaluate(SENT) == ['net-pause', 'net-resume']
    assert evaluate(OPEN)['src'] == first


def test_closing_marks_the_planetarium_tour_step_once(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'network')
    count = evaluate("""(()=>{let n=0;
      document.addEventListener('oc:planetarium-closed',()=>n++);
      OrreryRail.openFullGraph();closeNetwork();closeNetwork();return n;})()""")
    assert count == 1


def test_lineage_keeps_the_cockpit_map(tour_browser):
    _, evaluate = tour_browser
    set_mode(evaluate, 'orrery')
    item_is(evaluate, 'Lineage')
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Lineage')
    assert wait(evaluate, "document.querySelector('#planetariumOverlay.on')!==null", 8)
    assert evaluate(OPEN) == {'network': False, 'own': True, 'src': None}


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
