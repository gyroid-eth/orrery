"""The right-pane Goo menu replaces the scattered header and graph keys."""
import time

import pytest

from page_reload import reload_page
from test_cockpit_tour import tour_browser


def wait(evaluate, expression, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if evaluate(expression):
            return True
        time.sleep(.04)
    return False


def open_goo(evaluate):
    evaluate("document.getElementById('gooAnchor').click()")
    assert wait(evaluate, """document.getElementById('gooAnchor').getAttribute('aria-expanded')==='true' &&
      !document.getElementById('gooUI').getAnimations({subtree:true}).some(
        animation=>animation.pending||animation.playState==='running')""")


def bubble_offsets(evaluate):
    return evaluate("""(()=>{
      const a=gooAnchor.getBoundingClientRect();
      return Object.fromEntries([...gooUI.querySelectorAll('.goo-bubble.is-present')].map(b=>{
        const r=b.getBoundingClientRect();
        return [b.dataset.goo,[Math.round((r.left+r.right-a.left-a.right)/2),
                               Math.round((r.top+r.bottom-a.top-a.bottom)/2)]];
      }));
    })()""")


def click_bubble(evaluate, prefix):
    return evaluate(
        "(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
        ".find(x=>x.getAttribute('aria-label').startsWith(" + repr(prefix) + "));"
        "if(!b)return false;b.click();return true;})()")


def test_one_origin_and_no_old_controls(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const ids=['planetariumBtn','mailViewBtn','mailGraphBtn','mailFilterBtn',
        'miniGraphExpand'];
      return {
        header:[...document.querySelectorAll('.header-actions .oc-btn')].map(b=>b.id),
        old:ids.filter(id=>document.getElementById(id)),
        tools:document.querySelectorAll('.mini-graph-tools').length,
        bubbles:document.querySelectorAll('#gooUI .goo-bubble:not([hidden])').length,
        anchor:document.getElementById('gooAnchor').getBoundingClientRect().width,
        menuInert:document.getElementById('gooUI').inert,
        countHidden:document.getElementById('gooCount').hidden,
        groups:[...document.querySelectorAll('#gooUI .goo-bubble:not([hidden])')].map(b=>b.getAttribute('role')),
      };
    })()""")
    assert result['header'] == ['settingsBtn']
    assert result['old'] == []
    assert result['tools'] == 0
    assert result['bubbles'] == 10
    assert 33.5 <= result['anchor'] <= 34.5
    assert result['menuInert'] is True
    assert result['countHidden'] is True
    assert result['groups'].count('menuitemcheckbox') == 2


def test_click_opens_a_fan_inside_the_mail_pane(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    assert evaluate("""(()=>{
      const button=document.querySelector('#gooUI [data-goo="worktrees"]');
      return [button.title,button.dataset.icon,button.querySelectorAll('svg circle').length];
    })()""") == ['Worktrees', 'git-branch', 3]
    state = evaluate("""(()=>{
      const pane=document.getElementById('mailRail').getBoundingClientRect();
      const head=document.querySelector('.mail-head').getBoundingClientRect();
      const anchor=document.getElementById('gooAnchor');
      const items=[...document.querySelectorAll('.goo-bubble:not([hidden])')].map(b=>{
        const r=b.getBoundingClientRect();
        return {name:b.getAttribute('aria-label'),left:r.left,right:r.right,top:r.top,bottom:r.bottom};
      });
      return {expanded:anchor.getAttribute('aria-expanded'),inert:document.getElementById('gooUI').inert,
        hidden:document.getElementById('gooUI').getAttribute('aria-hidden'),
        pane:{left:pane.left,right:pane.right,top:pane.top,bottom:pane.bottom},items};
    })()""")
    assert state['expanded'] == 'true'
    assert state['inert'] is False and state['hidden'] == 'false'
    assert len(state['items']) == 10
    assert len({item['name'] for item in state['items']}) == 10
    for item in state['items']:
        assert state['pane']['left'] - 1 <= item['left'] <= state['pane']['right'] + 1
        assert item['right'] <= state['pane']['right'] + 1
        assert item['top'] >= state['pane']['top'] - 1
        assert item['bottom'] <= state['pane']['bottom']


def test_keyboard_opens_moves_and_returns_to_the_origin(tour_browser):
    _, evaluate = tour_browser
    evaluate("document.getElementById('gooAnchor').focus()")
    evaluate("""document.getElementById('gooAnchor').dispatchEvent(
      new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}))""")
    assert wait(evaluate, "document.activeElement.getAttribute('aria-label')==='Full screen · Planetarium'")
    assert evaluate("document.getElementById('gooAnchor').getAttribute('aria-expanded')") == 'true'
    evaluate("""document.activeElement.dispatchEvent(
      new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))""")
    assert evaluate("document.activeElement.getAttribute('aria-label')") == 'Expand graph in Mail pane'
    evaluate("""document.dispatchEvent(
      new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))""")
    assert wait(evaluate, "document.activeElement.id==='gooAnchor'")
    assert evaluate("document.getElementById('gooAnchor').getAttribute('aria-expanded')") == 'false'


def test_expand_and_view_are_real_states_on_the_closed_origin(tour_browser):
    _, evaluate = tour_browser
    evaluate("OC.setMiniView('telemetry')")
    open_goo(evaluate)
    click_bubble(evaluate, 'Expand graph')
    assert wait(evaluate, "document.getElementById('miniGraphViewport').classList.contains('is-expanded')")
    assert wait(evaluate, "document.getElementById('gooAnchor').getAttribute('aria-expanded')==='false'")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    open_goo(evaluate)
    expanded = evaluate("""(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(x=>x.getAttribute('aria-label')==='Expand graph in Mail pane');
      return {checked:b.getAttribute('aria-checked'),icon:b.getAttribute('data-icon'),title:OrreryTooltip.resolveLabel(b)};})()""")
    assert expanded == {'checked': 'true', 'icon': 'collapse', 'title': 'Collapse graph in Mail pane'}
    click_bubble(evaluate, 'Expand graph')
    assert wait(evaluate, "!document.getElementById('miniGraphViewport').classList.contains('is-expanded')")
    assert evaluate("document.getElementById('gooCount').hidden") is True
    assert evaluate("document.querySelector('.goo-toast use').getAttribute('href')") == '#ico-a-collapse'

    evaluate("OC.setMiniView('network')")
    open_goo(evaluate)
    click_bubble(evaluate, 'Mini graph:')
    assert wait(evaluate, "document.querySelector('[data-goo=view-focus]').matches(':focus')")
    assert wait(evaluate, "!gooUI.getAnimations({subtree:true}).length")
    assert bubble_offsets(evaluate) == {'view-lineage': [-46, 0], 'view-focus': [-90, 0],
                                        'view-planetarium': [-134, 0]}
    choices = evaluate("""[...document.querySelectorAll('#gooUI [role=menuitemradio]:not([hidden])')].map(b=>[
      OrreryTooltip.resolveLabel(b),b.getAttribute('aria-label'),b.getAttribute('data-icon'),b.getAttribute('aria-checked'),
      b.classList.contains('is-on'),b.textContent.trim()])""")
    assert choices == [
        ['Lineage', 'Lineage', 'lineage', 'false', False, ''],
        ['Focus', 'Focus', 'focus-neighbors', 'true', True, ''],
        ['Planetarium', 'Planetarium', 'ringed-planet', 'false', False, ''],
    ]
    evaluate("document.querySelector('[data-goo=view-lineage]').click()")
    assert wait(evaluate, "OC.miniView().mode==='orrery'")
    assert wait(evaluate, "!document.querySelector('#gooWrap').classList.contains('is-open')")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    evaluate("OC.setMiniView('telemetry')")
    assert wait(evaluate, "document.getElementById('gooCount').hidden")


def test_filter_panel_opens_from_the_menu_and_sets_the_badge(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Filter mail')
    assert wait(evaluate, "!document.getElementById('mailFilters').hidden")
    assert wait(evaluate, "document.getElementById('gooAnchor').getAttribute('aria-expanded')==='false'")
    assert evaluate("document.activeElement.closest('#mailFilters')!==null")
    evaluate("""[...document.querySelectorAll('#mailFilters button')]
      .find(b=>b.textContent==='Awaiting a reply').click()""")
    assert wait(evaluate, "OrreryMail.state().waitingOnly===true")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    assert evaluate("document.getElementById('mailFilters').hidden") is True
    assert evaluate("document.querySelector('.mail-filter-summary').hidden") is False
    evaluate("document.querySelector('.mail-clear-filter').click()")
    assert wait(evaluate, "OrreryMail.state().filterActive===false")
    assert evaluate("document.getElementById('gooCount').hidden") is True


def test_gear_opens_the_existing_mini_graph_settings_by_the_origin(tour_browser):
    _, evaluate = tour_browser
    evaluate("OC.setMiniView('network')")
    open_goo(evaluate)
    click_bubble(evaluate, 'Graph settings')
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    assert wait(evaluate, "document.getElementById('gooAnchor').getAttribute('aria-expanded')==='false'")
    geometry = evaluate("""(()=>{
      const a=document.getElementById('gooAnchor').getBoundingClientRect();
      const p=document.getElementById('miniGraphAppearance').getBoundingClientRect();
      return {right:p.right,anchorRight:a.right,top:p.top,anchorBottom:a.bottom,
        label:document.getElementById('miniGraphAppearance').getAttribute('aria-label')};
    })()""")
    assert abs(geometry['right'] - geometry['anchorRight']) <= 2
    assert geometry['top'] >= geometry['anchorBottom']
    assert geometry['label'] == 'Mini graph settings'
    assert evaluate("document.activeElement.matches('#miniGraphAppearance input[type=range]')") is True
    evaluate("""(()=>{const input=document.querySelector(
      '#miniGraphAppearance input[data-appearance="haloWidth"]');
      input.value='10';input.dispatchEvent(new Event('input',{bubbles:true}));})()""")
    assert wait(evaluate, "document.getElementById('gooCount').textContent==='2'")
    assert evaluate("OrreryRail.miniAppearanceChanged()") is True
    evaluate("document.querySelector('.mini-appearance-reset').click()")
    assert wait(evaluate, "OrreryRail.miniAppearanceChanged()===false")
    assert wait(evaluate, "document.getElementById('gooCount').textContent==='1'")  # the non-default view
    evaluate("OC.setMiniView('telemetry')")
    assert wait(evaluate, "document.getElementById('gooCount').hidden")
    evaluate("document.getElementById('miniGraphAppearance').hidePopover()")
    assert wait(evaluate, "!document.getElementById('miniGraphAppearance').matches(':popover-open')")



def test_gear_keyboard_focus_and_escape_return_to_the_origin(tour_browser):
    client, evaluate = tour_browser
    evaluate("OC.setMiniView('network')")
    open_goo(evaluate)
    evaluate("""(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(x=>x.getAttribute('aria-label')==='Graph settings');b.focus();b.click();})()""")
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    assert wait(evaluate, "document.activeElement.matches('#miniGraphAppearance input[type=range]')")
    for kind in ('keyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape',
                    windowsVirtualKeyCode=27)
    assert wait(evaluate, "!document.getElementById('miniGraphAppearance').matches(':popover-open')")
    assert wait(evaluate, "document.activeElement.id==='gooAnchor'")


def test_gear_opens_when_a_selected_mail_route_hides_the_graph(tour_browser):
    _, evaluate = tour_browser
    evaluate("OC.setMiniView('network')")
    open_goo(evaluate)
    evaluate("document.getElementById('orrery').setAttribute('hidden','')")
    evaluate("document.dispatchEvent(new CustomEvent('oc:mail-state'))")
    assert evaluate("document.getElementById('orrery').hasAttribute('hidden')") is True
    route = evaluate("(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
                     ".find(x=>x.getAttribute('aria-label').startsWith('Hide mini graph'));"
                     "return {disabled:b.getAttribute('aria-disabled'),title:b.title,"
                     "opacity:parseFloat(getComputedStyle(b).opacity)};})()")
    assert route['disabled'] == 'true'
    assert 'Mail route' in route['title']
    assert route['opacity'] == pytest.approx(.34, abs=.03)
    assert evaluate("[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
                     ".find(x=>x.getAttribute('aria-label')==='Graph settings')"
                     ".getAttribute('aria-disabled')") == 'false'
    assert click_bubble(evaluate, 'Graph settings')
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    geometry = evaluate("""(()=>{const p=document.getElementById('miniGraphAppearance')
      .getBoundingClientRect();return {w:p.width,h:p.height,left:p.left,top:p.top};})()""")
    assert geometry['w'] > 200 and geometry['h'] > 100
    assert geometry['left'] >= 0 and geometry['top'] >= 0
    evaluate("document.getElementById('miniGraphAppearance').hidePopover()")
    evaluate("document.getElementById('orrery').removeAttribute('hidden')")


def test_planetarium_opens_from_goo_and_marks_the_tour_step(tour_browser):
    _, evaluate = tour_browser
    evaluate("OC.setMiniView('orrery')")
    open_goo(evaluate)
    evaluate("window.__gooTour=[];document.addEventListener('oc:tour-action',"
             "e=>window.__gooTour.push(e.detail.id),{once:true})")
    assert click_bubble(evaluate, 'Full screen · Lineage')
    assert wait(evaluate, "document.querySelector('#planetariumOverlay.on')!==null", 8)
    assert wait(evaluate, "window.__gooTour.includes('planetarium')", 8)
    evaluate("window.OrreryRail.closePlanetarium()")


def test_mail_order_and_zoom_are_folded_into_the_menu(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Group by recipient')
    assert wait(evaluate, "OrreryMail.state().timeline===false")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    open_goo(evaluate)
    order = evaluate("""(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(x=>x.getAttribute('aria-label')==='Group by recipient');
      return {checked:b.getAttribute('aria-checked'),icon:b.getAttribute('data-icon'),label:b.getAttribute('aria-label')};})()""")
    assert order == {'checked': 'true', 'icon': 'users', 'label': 'Group by recipient'}
    assert click_bubble(evaluate, 'Group by recipient')
    assert wait(evaluate, "OrreryMail.state().timeline===true")
    assert evaluate("document.querySelector('.goo-toast use').getAttribute('href')") == '#ico-a-timeline'
    assert wait(evaluate, "document.getElementById('gooCount').hidden")

    open_goo(evaluate)
    click_bubble(evaluate, 'Zoom in')
    assert wait(evaluate, "OrreryRail.miniZoom()>1")
    assert evaluate("document.getElementById('gooCount').hidden") is True
    assert evaluate("OrreryGoo.state()['active']") == 0
    assert evaluate("OrreryGoo.isOpen() && document.querySelector('#gooWrap.is-zoom')!==null")
    assert evaluate("""[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(x=>x.getAttribute('aria-label').startsWith('Zoom in')).classList.contains('is-on')""") is True
    click_bubble(evaluate, 'Zoom out')
    assert wait(evaluate, "OrreryRail.miniZoom()===1")
    assert evaluate("document.getElementById('gooCount').hidden") is True


@pytest.mark.parametrize('wait_for_tip', [False, True])
def test_anchor_tip_does_not_cover_open_menu(tour_browser, wait_for_tip):
    client, evaluate = tour_browser
    evaluate("document.querySelectorAll('.flight-guide,.flight-ring,.flight-here').forEach(e=>{e.hidden=true})")
    label = evaluate("gooAnchor.getAttribute('aria-label')")
    assert label.startswith('Graph and mail tools')
    # Exercise the delegated tooltip listener without starting the wrap's
    # independent 350 ms pointerenter timer.
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=50, y=50)
    over = "gooAnchor.dispatchEvent(new PointerEvent('pointerover',{bubbles:true,pointerType:'mouse'}));"
    out = "gooAnchor.dispatchEvent(new PointerEvent('pointerout',{bubbles:true,pointerType:'mouse'}));"
    click = "gooAnchor.dispatchEvent(new MouseEvent('click',{bubbles:true,detail:1}))"

    visible = """(()=>{const tip=OrreryTooltip.element();
      return !!tip && getComputedStyle(tip).visibility==='visible' && +getComputedStyle(tip).opacity>0})()"""
    if wait_for_tip:
        evaluate(over)
        assert wait(evaluate, visible + " && gooAnchor.hasAttribute('aria-describedby')")
        evaluate(click)
    else:
        evaluate(over + click)
    assert evaluate("OrreryGoo.isOpen()")
    immediate = evaluate(visible)
    time.sleep(.45)
    state = evaluate("""(()=>{
      const tip=OrreryTooltip.element().getBoundingClientRect(),missed=[],covered=[];
      const buttons=[...document.querySelectorAll('#gooUI .goo-bubble.is-present')];
      for(const b of buttons){
        const r=b.getBoundingClientRect();
        if(!b.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)))missed.push(b.dataset.goo);
        if(r.right>tip.left && r.left<tip.right && r.top<tip.bottom && r.bottom>tip.top)covered.push(b.dataset.goo);
      }
      return {count:buttons.length,missed,covered};
    })()""")
    assert state['count'] == 10 and not state['missed'], state
    assert not evaluate(visible) and not immediate, state
    assert evaluate("!gooAnchor.title && gooAnchor.getAttribute('aria-label')") == label
    evaluate(out + over)
    time.sleep(.25)
    assert not evaluate(visible)
    evaluate(click)
    assert evaluate("!OrreryGoo.isOpen()")
    evaluate(out + over)
    assert wait(evaluate, visible + " && gooAnchor.hasAttribute('aria-describedby')", .5)
    assert evaluate("gooAnchor.getAttribute('aria-label')") == label


def test_hover_waits_350ms_and_leaving_closes(tour_browser):
    _, evaluate = tour_browser
    evaluate("""document.getElementById('gooWrap').dispatchEvent(
      new PointerEvent('pointerenter',{pointerType:'mouse'}))""")
    time.sleep(.2)
    assert evaluate("OrreryGoo.isOpen()") is False
    assert wait(evaluate, "OrreryGoo.isOpen()", 1.5)
    evaluate("""document.getElementById('gooWrap').dispatchEvent(
      new PointerEvent('pointerleave',{pointerType:'mouse'}))""")
    assert wait(evaluate, "!OrreryGoo.isOpen()", 1.5)


def test_light_and_narrow_keep_the_fan_in_the_pane(tour_browser):
    client, evaluate = tour_browser
    evaluate("OrreryColorTheme.setPreference('light')")
    assert evaluate("document.documentElement.dataset.colorTheme") == 'light'
    evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px');"
             "window.dispatchEvent(new Event('resize'));true")
    assert wait(evaluate, "Math.abs(document.getElementById('mailRail').getBoundingClientRect().width-260)<2")
    open_goo(evaluate)
    state = evaluate("""(()=>{
      const pane=document.getElementById('mailRail').getBoundingClientRect();
      const items=[...document.querySelectorAll('.goo-bubble:not([hidden])')].map(b=>b.getBoundingClientRect());
      const background=getComputedStyle(document.querySelector('.goo-bubble')).backgroundColor;
      return {pane:{left:pane.left,right:pane.right,bottom:pane.bottom},background,
        inside:items.every(r=>r.left>=pane.left-1&&r.right<=pane.right+1&&r.top>=0&&r.bottom<=pane.bottom),
        anchor:document.getElementById('gooAnchor').getBoundingClientRect().width};
    })()""")
    assert state['inside'] is True
    assert 33.5 <= state['anchor'] <= 34.7
    assert state['background'] != 'rgba(0, 0, 0, 0)'


def _shape(evaluate):
    return evaluate("""(()=>{
      const s=getComputedStyle(document.querySelector('#gooUI .goo-bubble'));
      const r=document.querySelector('#gooUI .goo-bubble').getBoundingClientRect();
      return {w:r.width,h:r.height,radius:s.borderTopLeftRadius,
        border:[s.borderTopWidth,s.borderRightWidth,s.borderBottomWidth,s.borderLeftWidth],
        shadow:s.boxShadow};
    })()""")


def test_bubbles_are_circles_with_a_visible_focus_ring(tour_browser):
    """The standalone circles keep their geometry and keyboard focus ring."""
    client, evaluate = tour_browser
    evaluate("OrreryGoo.open()")
    assert wait(evaluate, "!document.getElementById('gooUI').getAnimations({subtree:true}).length")
    base = _shape(evaluate)
    assert base['w'] == base['h'] == 38
    assert base['radius'] == '50%'
    assert base['border'] == ['0px'] * 4
    assert base['shadow'] != 'none'

    client.call('DOM.enable')
    client.call('CSS.enable')
    root = client.call('DOM.getDocument')['root']['nodeId']
    node = client.call('DOM.querySelector', nodeId=root,
                       selector='#gooUI .goo-bubble')['nodeId']
    try:
        client.call('CSS.forcePseudoState', nodeId=node, forcedPseudoClasses=['hover'])
        time.sleep(.2)
        hover = _shape(evaluate)
        assert hover['radius'] == base['radius']
        assert hover['border'] == ['0px'] * 4
        assert 'inset' in hover['shadow']

        client.call('CSS.forcePseudoState', nodeId=node,
                    forcedPseudoClasses=['hover', 'focus', 'focus-visible'])
        time.sleep(.2)
        focus = _shape(evaluate)
        assert focus['radius'] == base['radius']
        assert focus['border'] == ['0px'] * 4
        assert focus['shadow'] != 'none'
        spread = float(focus['shadow'].rsplit(' ', 1)[-1].removesuffix('px'))
        assert spread == pytest.approx(2, abs=.05)
    finally:
        client.call('CSS.forcePseudoState', nodeId=node, forcedPseudoClasses=[])
    evaluate("""(()=>{const b=document.querySelector('#gooUI .goo-bubble');
      b.classList.add('is-on');b.setAttribute('aria-checked','true');})()""")
    time.sleep(.2)
    checked = _shape(evaluate)
    assert checked['radius'] == base['radius']
    assert checked['border'] == ['0px'] * 4
    assert checked['shadow'] == base['shadow']



def test_saved_hidden_graph_starts_hidden_and_can_be_shown(tour_browser):
    client, evaluate = tour_browser
    client.call('Page.addScriptToEvaluateOnNewDocument',
                source="localStorage.setItem('oc-mini-mail-graph','0')")
    reload_page(client, 'window.OrreryGoo&&window.OrreryMail')
    assert wait(evaluate, "document.getElementById('orrery').hasAttribute('hidden')")
    open_goo(evaluate)
    assert evaluate("""[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(b=>b.getAttribute('aria-label')==='Show mini graph')
      .getAttribute('aria-disabled')""") == 'false'
    assert click_bubble(evaluate, 'Show mini graph')
    assert wait(evaluate, "!document.getElementById('orrery').hasAttribute('hidden')")
    assert evaluate("localStorage.getItem('oc-mini-mail-graph')") == '1'
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Hide mini graph')
    assert wait(evaluate, "document.getElementById('orrery').hasAttribute('hidden')")
    assert evaluate("localStorage.getItem('oc-mini-mail-graph')") == '0'


def test_graph_preference_syncs_from_another_window(tour_browser):
    _, evaluate = tour_browser
    assert evaluate("document.getElementById('orrery').hasAttribute('hidden')") is False
    evaluate("""localStorage.setItem('oc-mini-mail-graph','0');
      window.dispatchEvent(new StorageEvent('storage',
        {key:'oc-mini-mail-graph',newValue:'0'}))""")
    assert wait(evaluate, "document.getElementById('orrery').hasAttribute('hidden')")
    evaluate("""localStorage.setItem('oc-mini-mail-graph','1');
      window.dispatchEvent(new StorageEvent('storage',
        {key:'oc-mini-mail-graph',newValue:'1'}))""")
    assert wait(evaluate, "!document.getElementById('orrery').hasAttribute('hidden')")


def test_hidden_graph_disables_the_graph_keys_but_not_planetarium_or_filter(tour_browser):
    _, evaluate = tour_browser
    evaluate("""localStorage.setItem('oc-mini-mail-graph','0');
      window.dispatchEvent(new StorageEvent('storage',
        {key:'oc-mini-mail-graph',newValue:'0'}))""")
    assert wait(evaluate, "document.getElementById('orrery').hasAttribute('hidden')")
    open_goo(evaluate)
    state = evaluate("""(()=>{const by=label=>[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(b=>b.getAttribute('aria-label').startsWith(label));
      return ['Expand graph','Graph settings','Zoom out','Zoom in','Full screen','Filter mail']
        .map(label=>({label,disabled:by(label).getAttribute('aria-disabled')}));})()""")
    assert {item['label']: item['disabled'] for item in state} == {
        'Expand graph': 'true', 'Graph settings': 'true', 'Zoom out': 'true',
        'Zoom in': 'true', 'Full screen': 'false', 'Filter mail': 'false'}
    opacity = evaluate("(()=>{const by=label=>[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
                       ".find(b=>b.getAttribute('aria-label').startsWith(label));"
                       "return ['Expand graph','Graph settings','Zoom out','Zoom in',"
                       "'Full screen','Filter mail'].map(label=>[label,"
                       "parseFloat(getComputedStyle(by(label)).opacity)]);})()")
    for label, value in opacity:
        assert value == pytest.approx(
            .34 if label not in ('Full screen', 'Filter mail') else 1, abs=.03), (label, value)
    assert click_bubble(evaluate, 'Expand graph')
    time.sleep(.5)
    assert evaluate("!document.getElementById('miniGraphViewport').classList.contains('is-expanded')")
    assert evaluate("document.getElementById('gooCount').hidden") is True


@pytest.mark.parametrize('narrow', [False, True])
def test_bubble_clearance(tour_browser, narrow):
    _, evaluate = tour_browser
    if narrow:
        evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px');"
                 "window.dispatchEvent(new Event('resize'));true")
        assert wait(evaluate, "Math.abs(mailRail.getBoundingClientRect().width-260)<2")
    for count in (0, 12):
        evaluate("""(()=>{
          const badge=document.querySelector('.mail-attention-badge');
          badge.hidden=false;
          badge.querySelector('.mail-attention-count').textContent='%d';
        })()""" % count)
        open_goo(evaluate)
        assert bubble_offsets(evaluate) == {
            'planetarium': [10, 116], 'expand': [-28, 113], 'graph': [-63, 97],
            'appearance': [-91, 71], 'zoom-in': [-110, 38], 'zoom-out': [-116, 0],
            'view': [7, 74], 'order': [-32, 67], 'filter': [-63, 39], 'worktrees': [-74, 0],
        }
        state = evaluate("""(()=>{
          const badge=document.querySelector('.mail-attention-badge');
          badge.focus();
          const rect=e=>e.getBoundingClientRect();
          const items=[...document.querySelectorAll('.goo-bubble.is-present')].map(rect);
          const pane=rect(document.getElementById('mailRail'));
          return {count:items.length, badgeWidth:rect(badge).width,
            hidden:getComputedStyle(badge).visibility==='hidden'&&
              getComputedStyle(badge).pointerEvents==='none'&&document.activeElement!==badge,
            inside:items.every(r=>r.left>=pane.left&&r.right<=pane.right&&r.top>=pane.top&&r.bottom<=pane.bottom)};
        })()""")
        assert state['badgeWidth'] > 0
        assert state['count'] == 10 and state['inside']
        assert state['hidden']
        evaluate("gooAnchor.click()")
        assert evaluate("""(()=>{
          const badge=document.querySelector('.mail-attention-badge');
          badge.focus();
          return getComputedStyle(badge).visibility==='visible'&&
            getComputedStyle(badge).pointerEvents!=='none'&&document.activeElement===badge;
        })()""")


def test_ten_bubbles_stay_inside_a_260px_short_pane(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=1200, height=520,
                deviceScaleFactor=1, mobile=False)
    time.sleep(.3)
    evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px');"
             "window.dispatchEvent(new Event('resize'));true")
    time.sleep(.3)
    open_goo(evaluate)
    state = evaluate("""(()=>{
      const pane=document.getElementById('mailRail').getBoundingClientRect();
      const bubbles=[...document.querySelectorAll('.goo-bubble:not([hidden])')];
      const items=bubbles.map(b=>b.getBoundingClientRect());
      const pairs=[];
      items.forEach((a,i)=>items.slice(i+1).forEach((b,j)=>{
        const k=i+1+j;
        const dx=(a.left+a.right-b.left-b.right)/2;
        const dy=(a.top+a.bottom-b.top-b.bottom)/2;
        if(Math.hypot(dx,dy)<(a.width+b.width)/2-1)pairs.push([i,k]);
      }));
      const overlap=pairs.length>0;
      return {pane:{left:pane.left,right:pane.right,top:pane.top,bottom:pane.bottom},
        count:items.length,overlap,pairs,
        inside:items.every(r=>r.left>=pane.left-1&&r.right<=pane.right+1&&
          r.top>=pane.top-1&&r.bottom<=pane.bottom+1)};
    })()""")
    assert state['count'] == 10
    assert state['overlap'] is False, state
    assert state['inside'] is True, state


def test_disabled_opacity_updates_while_the_menu_stays_open(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)

    def opacity(label):
        return evaluate("(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
                        ".find(x=>x.getAttribute('aria-label').startsWith(%r));"
                        "return parseFloat(getComputedStyle(b).opacity);})()" % label)

    assert opacity('Expand graph') == pytest.approx(1, abs=.03)
    assert opacity('Zoom out') == pytest.approx(.34, abs=.03)
    evaluate("OrreryMail.toggleGraph()")
    assert wait(evaluate, "document.getElementById('orrery').hasAttribute('hidden')")
    assert wait(evaluate, "(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
                          ".find(x=>x.getAttribute('aria-label').startsWith('Expand graph'));"
                          "return parseFloat(getComputedStyle(b).opacity)<.4;})()")
    evaluate("OrreryMail.toggleGraph()")
    assert wait(evaluate, "!document.getElementById('orrery').hasAttribute('hidden')")
    assert wait(evaluate, "(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]"
                          ".find(x=>x.getAttribute('aria-label').startsWith('Expand graph'));"
                          "return parseFloat(getComputedStyle(b).opacity)>.95;})()")


def test_fan_stays_within_130px_of_the_origin(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    distances = evaluate("""(()=>{const a=document.getElementById('gooAnchor')
      .getBoundingClientRect(),ox=(a.left+a.right)/2,oy=(a.top+a.bottom)/2;
      return Object.fromEntries([...document.querySelectorAll('.goo-bubble:not([hidden])')].map(b=>{
        const r=b.getBoundingClientRect();
        return [b.dataset.goo,Math.hypot((r.left+r.right)/2-ox,(r.top+r.bottom)/2-oy)];
      }));})()""")
    assert distances and max(distances.values()) <= 130, distances
    assert min(distances.values()) >= 40, distances


def test_arrow_keys_walk_the_bubbles_in_order(tour_browser):
    _, evaluate = tour_browser
    evaluate("document.getElementById('gooAnchor').focus()")
    evaluate("document.getElementById('gooAnchor').dispatchEvent("
             "new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}))")
    assert wait(evaluate, "document.activeElement.getAttribute('aria-label')==='Full screen · Planetarium'")
    expected = ['Expand graph', 'Hide mini graph', 'Graph settings', 'Zoom in',
                'Zoom out', 'Mini graph:', 'Group by recipient',
                'Filter mail', 'Worktrees', 'Full screen · Planetarium']
    for label in expected:
        evaluate("document.activeElement.dispatchEvent("
                 "new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))")
        assert wait(evaluate, "document.activeElement.getAttribute('aria-label')"
                              ".startsWith(%r)" % label), label


def test_zoom_keys_keep_the_menu_open_for_repeat_presses(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Zoom in')
    assert wait(evaluate, "OrreryRail.miniZoom()>1.2")
    assert click_bubble(evaluate, 'Zoom in')
    assert wait(evaluate, "OrreryRail.miniZoom()>1.5")
    assert evaluate("OrreryGoo.isOpen()") is True
    assert wait(evaluate, """(()=>{const a=document.getElementById('gooAnchor').getBoundingClientRect(),
      ox=(a.left+a.right)/2,oy=(a.top+a.bottom)/2;
      const r=document.querySelector('.goo-bubble[aria-label^="Zoom in"]').getBoundingClientRect();
      return Math.hypot((r.left+r.right)/2-ox,(r.top+r.bottom)/2-oy)<47.5;})()""")
    time.sleep(.8)
    state = evaluate("""(()=>{const a=document.getElementById('gooAnchor').getBoundingClientRect(),
      ox=(a.left+a.right)/2,oy=(a.top+a.bottom)/2;
      const items=[...document.querySelectorAll('.goo-bubble:not([hidden])')].map(b=>{
        const r=b.getBoundingClientRect();
        return {label:b.getAttribute('aria-label'),opacity:parseFloat(getComputedStyle(b).opacity),
          distance:Math.hypot((r.left+r.right)/2-ox,(r.top+r.bottom)/2-oy)};
      });
      return {items,veil:getComputedStyle(document.getElementById('mailRail'),'::after').opacity,
        toast:document.getElementById('gooAnchor').classList.contains('toasting'),
        width:a.width,live:document.querySelector('.sr-only').textContent};})()""")
    by = {item['label'].split(',')[0]: item for item in state['items']}
    assert by['Zoom in']['distance'] == pytest.approx(46, abs=2)
    assert by['Zoom out']['distance'] == pytest.approx(90, abs=2)
    assert by['Full screen · Planetarium']['opacity'] < .05
    assert state['veil'] == '0'
    assert state['toast'] is False and state['width'] < 40
    assert 'Zoom' in state['live']

    evaluate("document.getElementById('miniGraphViewport').dispatchEvent("
             "new PointerEvent('pointerdown',{bubbles:true}))")
    assert evaluate("OrreryGoo.isOpen()") is True
    evaluate("document.querySelector('.goo-bubble[aria-label^=\"Zoom in\"]').focus()")
    evaluate("document.activeElement.dispatchEvent("
             "new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))")
    assert evaluate("document.activeElement.getAttribute('aria-label')"
                     ".startsWith('Zoom out')") is True
    evaluate("document.activeElement.dispatchEvent("
             "new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))")
    assert evaluate("document.activeElement.getAttribute('aria-label')"
                     ".startsWith('Zoom in')") is True
    evaluate("document.dispatchEvent("
             "new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
    assert wait(evaluate, "!OrreryGoo.isOpen()")
    evaluate("document.getElementById('gooAnchor').click()")
    assert wait(evaluate, "OrreryGoo.isOpen()")
    assert evaluate("document.querySelectorAll('.goo-bubble:not([hidden])').length") == 10


def test_gear_panel_sits_below_the_visible_graph(tour_browser):
    _, evaluate = tour_browser
    evaluate("OC.setMiniView('network')")
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Graph settings')
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    normal = evaluate("""(()=>{const p=document.getElementById('miniGraphAppearance')
      .getBoundingClientRect(),g=document.getElementById('miniGraphViewport')
      .getBoundingClientRect();return {top:p.top,bottom:p.bottom,height:p.height,graphBottom:g.bottom,
      viewport:innerHeight};})()""")
    assert normal['top'] >= normal['graphBottom'] - 1, normal
    assert normal['bottom'] <= normal['viewport'] + 1, normal
    evaluate("document.getElementById('miniGraphAppearance').hidePopover()")
    evaluate("OrreryRail.setMiniExpanded(true)")
    time.sleep(.2)
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Graph settings')
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    expanded = evaluate("""(()=>{const p=document.getElementById('miniGraphAppearance')
      .getBoundingClientRect();return {top:p.top,bottom:p.bottom,height:p.height,
      viewport:innerHeight};})()""")
    assert expanded['bottom'] <= expanded['viewport'] + 1, expanded
    assert expanded['height'] >= 160, expanded
    evaluate("OrreryRail.setMiniExpanded(false)")


def test_zoom_mode_stays_compact_in_a_260px_pane(tour_browser):
    _, evaluate = tour_browser
    evaluate("document.querySelector('.grid').style.setProperty('--mail-track','260px');"
             "window.dispatchEvent(new Event('resize'));true")
    time.sleep(.4)
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Zoom in')
    assert wait(evaluate, "OrreryRail.miniZoom()>1.2")
    assert wait(evaluate, """(()=>{const b=[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(x=>x.getAttribute('aria-label')==='Full screen · Planetarium');
      return parseFloat(getComputedStyle(b).opacity)<.05;})()""")
    assert wait(evaluate, """(()=>{const a=document.getElementById('gooAnchor').getBoundingClientRect(),
      ox=(a.left+a.right)/2,oy=(a.top+a.bottom)/2;
      const r=document.querySelector('.goo-bubble[aria-label^="Zoom in"]').getBoundingClientRect();
      return Math.hypot((r.left+r.right)/2-ox,(r.top+r.bottom)/2-oy)<48;})()""")
    time.sleep(.8)
    state = evaluate("""(()=>{const a=document.getElementById('gooAnchor').getBoundingClientRect(),
      ox=(a.left+a.right)/2,oy=(a.top+a.bottom)/2;
      const by=label=>[...document.querySelectorAll('.goo-bubble:not([hidden])')]
        .find(b=>b.getAttribute('aria-label').startsWith(label));
      const dist=b=>{const r=b.getBoundingClientRect();
        return Math.hypot((r.left+r.right)/2-ox,(r.top+r.bottom)/2-oy);};
      return {other:parseFloat(getComputedStyle(by('Full screen')).opacity),
        zoom:dist(by('Zoom in')),zoomClass:document.getElementById('gooWrap').classList.contains('is-zoom'),
        open:OrreryGoo.isOpen(),transform:by('Zoom in').style.transform};})()""")
    assert state['other'] < .05, state
    assert state['zoom'] == pytest.approx(46, abs=2), state
    assert bubble_offsets(evaluate) == {'zoom-in': [-46, 0], 'zoom-out': [-90, 0]}


def test_real_mouse_graph_input_does_not_close_the_zoom_row(tour_browser):
    client, evaluate = tour_browser
    open_goo(evaluate)
    evaluate("document.querySelectorAll('.flight-guide,.flight-ring,.flight-here')"
             ".forEach(e=>{e.hidden=true;})")
    time.sleep(.2)
    evaluate("document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:"
             "[{name:'FixtureNode',provider:'openai',running:true,act_state:'work'}]}}))")
    time.sleep(.2)

    def point(selector, fx=.5, fy=.5):
        return evaluate("(()=>{const r=document.querySelector(%r).getBoundingClientRect();"
                        "return {x:r.left+r.width*%s,y:r.top+r.height*%s};})()"
                        % (selector, fx, fy))

    def press(point, kind='mousePressed'):
        client.call('Input.dispatchMouseEvent', type=kind, x=point['x'], y=point['y'],
                    button='left', buttons=1, clickCount=1)

    def release(point):
        client.call('Input.dispatchMouseEvent', type='mouseReleased', x=point['x'],
                    y=point['y'], button='left', buttons=0, clickCount=1)

    plus = point('.goo-bubble[aria-label^="Zoom in"]')
    hit = evaluate("(()=>{const e=document.elementFromPoint(%s,%s);"
                   "const b=e&&e.closest('.goo-bubble');return b?b.outerHTML:'';})()"
                   % (plus['x'], plus['y']))
    assert 'goo-bubble' in hit, hit
    press(plus); release(plus)
    assert wait(evaluate, "OrreryRail.miniZoom()>1.2")
    first = evaluate("OrreryRail.miniZoom()")
    graph = point('#miniGraphViewport', .2, .8)
    press(graph)
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=graph['x']+30,
                y=graph['y']-20, button='left', buttons=1)
    release({'x': graph['x']+30, 'y': graph['y']-20})
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=700, y=420)
    time.sleep(1.0)
    assert evaluate("OrreryGoo.isOpen()") is True
    assert evaluate("""(()=>{const p=[...document.querySelectorAll('.goo-bubble:not([hidden])')]
      .find(b=>b.getAttribute('aria-label')==='Full screen · Planetarium');
      return parseFloat(getComputedStyle(p).opacity)<.05;})()""") is True
    plus = point('.goo-bubble[aria-label^="Zoom in"]')
    press(plus); release(plus)
    assert wait(evaluate, "OrreryRail.miniZoom()>1.2*%s" % first)

    node = point('#orrery [data-agent=FixtureNode] .orrery-hit')
    press(node); release(node)
    assert evaluate("OrreryGoo.isOpen()") is True
    outside = point('.screen')
    press(outside); release(outside)
    assert wait(evaluate, "!OrreryGoo.isOpen()")

    open_goo(evaluate)
    evaluate("document.querySelector('.goo-bubble[aria-label^=\"Zoom in\"]').focus()")
    for _ in range(2):
        client.call('Input.dispatchKeyEvent', type='keyDown', key='Tab', code='Tab',
                    windowsVirtualKeyCode=9)
        client.call('Input.dispatchKeyEvent', type='keyUp', key='Tab', code='Tab',
                    windowsVirtualKeyCode=9)
    assert wait(evaluate, "!OrreryGoo.isOpen()")
