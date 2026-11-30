"""The right-pane Goo menu replaces the scattered header and graph keys."""
import time

import pytest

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
    assert wait(evaluate,
                "[...document.querySelectorAll('.goo-bubble')].every(b=>"
                "parseFloat(getComputedStyle(b).opacity)>.95)")
    time.sleep(.6)  # let the out-spring settle (it overshoots on purpose)


def click_bubble(evaluate, prefix):
    return evaluate(
        "(()=>{const b=[...document.querySelectorAll('.goo-bubble')]"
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
        bubbles:document.querySelectorAll('#gooUI .goo-bubble').length,
        anchor:document.getElementById('gooAnchor').getBoundingClientRect().width,
        menuInert:document.getElementById('gooUI').inert,
        countHidden:document.getElementById('gooCount').hidden,
        groups:[...document.querySelectorAll('#gooUI .goo-bubble')].map(b=>b.getAttribute('role')),
      };
    })()""")
    assert result['header'] == ['settingsBtn', 'networkBtn']
    assert result['old'] == []
    assert result['tools'] == 0
    assert result['bubbles'] == 8
    assert 33.5 <= result['anchor'] <= 34.5
    assert result['menuInert'] is True
    assert result['countHidden'] is True
    assert result['groups'].count('menuitemcheckbox') == 3


def test_click_opens_a_fan_inside_the_mail_pane(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    state = evaluate("""(()=>{
      const pane=document.getElementById('mailRail').getBoundingClientRect();
      const head=document.querySelector('.mail-head').getBoundingClientRect();
      const anchor=document.getElementById('gooAnchor');
      const items=[...document.querySelectorAll('.goo-bubble')].map(b=>{
        const r=b.getBoundingClientRect();
        return {name:b.getAttribute('aria-label'),left:r.left,right:r.right,top:r.top,bottom:r.bottom};
      });
      return {expanded:anchor.getAttribute('aria-expanded'),inert:document.getElementById('gooUI').inert,
        hidden:document.getElementById('gooUI').getAttribute('aria-hidden'),
        pane:{left:pane.left,right:pane.right,bottom:pane.bottom},headBottom:head.bottom,items};
    })()""")
    assert state['expanded'] == 'true'
    assert state['inert'] is False and state['hidden'] == 'false'
    assert len(state['items']) == 8
    assert len({item['name'] for item in state['items']}) == 8
    for item in state['items']:
        assert state['pane']['left'] - 1 <= item['left'] <= state['pane']['right'] + 1
        assert item['right'] <= state['pane']['right'] + 1
        assert item['top'] >= state['headBottom'] - 1
        assert item['bottom'] <= state['pane']['bottom']


def test_keyboard_opens_moves_and_returns_to_the_origin(tour_browser):
    _, evaluate = tour_browser
    evaluate("document.getElementById('gooAnchor').focus()")
    evaluate("""document.getElementById('gooAnchor').dispatchEvent(
      new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}))""")
    assert wait(evaluate, "document.activeElement.getAttribute('aria-label')==='Planetarium'")
    assert evaluate("document.getElementById('gooAnchor').getAttribute('aria-expanded')") == 'true'
    evaluate("""document.activeElement.dispatchEvent(
      new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}))""")
    assert evaluate("document.activeElement.getAttribute('aria-label')").startswith('Mini graph:')
    evaluate("""document.dispatchEvent(
      new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))""")
    assert wait(evaluate, "document.activeElement.id==='gooAnchor'")
    assert evaluate("document.getElementById('gooAnchor').getAttribute('aria-expanded')") == 'false'


def test_expand_and_view_are_real_states_on_the_closed_origin(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    click_bubble(evaluate, 'Expand graph')
    assert wait(evaluate, "document.getElementById('miniGraphViewport').classList.contains('is-expanded')")
    assert wait(evaluate, "document.getElementById('gooAnchor').getAttribute('aria-expanded')==='false'")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    open_goo(evaluate)
    expanded = evaluate("""(()=>{const b=[...document.querySelectorAll('.goo-bubble')]
      .find(x=>x.getAttribute('aria-label')==='Collapse graph');
      return {checked:b.getAttribute('aria-checked'),icon:b.getAttribute('data-icon')};})()""")
    assert expanded == {'checked': 'true', 'icon': 'collapse'}
    click_bubble(evaluate, 'Collapse graph')
    assert wait(evaluate, "!document.getElementById('miniGraphViewport').classList.contains('is-expanded')")
    assert evaluate("document.getElementById('gooCount').hidden") is True

    open_goo(evaluate)
    click_bubble(evaluate, 'Mini graph:')
    assert wait(evaluate, "OC.miniView().mode==='orrery'")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    evaluate("OC.setMiniView('network')")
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
    evaluate("""(()=>{const input=document.querySelector(
      '#miniGraphAppearance input[data-appearance="haloWidth"]');
      input.value='10';input.dispatchEvent(new Event('input',{bubbles:true}));})()""")
    assert wait(evaluate, "document.getElementById('gooCount').textContent==='1'")
    assert evaluate("OrreryRail.miniAppearanceChanged()") is True
    evaluate("document.querySelector('.mini-appearance-reset').click()")
    assert wait(evaluate, "OrreryRail.miniAppearanceChanged()===false")
    assert evaluate("document.getElementById('gooCount').hidden") is True
    evaluate("document.getElementById('miniGraphAppearance').hidePopover()")
    assert wait(evaluate, "!document.getElementById('miniGraphAppearance').matches(':popover-open')")


def test_mail_order_and_zoom_are_folded_into_the_menu(tour_browser):
    _, evaluate = tour_browser
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Mail order:')
    assert wait(evaluate, "OrreryMail.state().timeline===false")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    open_goo(evaluate)
    order = evaluate("""(()=>{const b=[...document.querySelectorAll('.goo-bubble')]
      .find(x=>x.getAttribute('aria-label').startsWith('Mail order:'));
      return {checked:b.getAttribute('aria-checked'),icon:b.getAttribute('data-icon')};})()""")
    assert order == {'checked': 'true', 'icon': 'users'}
    evaluate("OrreryMail.toggleOrder()")
    assert wait(evaluate, "document.getElementById('gooCount').hidden")

    open_goo(evaluate)
    click_bubble(evaluate, 'Zoom in')
    assert wait(evaluate, "OrreryRail.miniZoom()>1")
    assert evaluate("document.getElementById('gooCount').textContent") == '1'
    open_goo(evaluate)
    assert evaluate("""[...document.querySelectorAll('.goo-bubble')]
      .find(x=>x.getAttribute('aria-label').startsWith('Zoom in')).classList.contains('is-on')""") is True
    click_bubble(evaluate, 'Zoom out')
    assert wait(evaluate, "OrreryRail.miniZoom()===1")
    assert evaluate("document.getElementById('gooCount').hidden") is True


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
    time.sleep(.2)
    open_goo(evaluate)
    state = evaluate("""(()=>{
      const pane=document.getElementById('mailRail').getBoundingClientRect();
      const items=[...document.querySelectorAll('.goo-bubble')].map(b=>b.getBoundingClientRect());
      const blob=getComputedStyle(document.querySelector('.goo-blob')).backgroundColor;
      return {pane:{left:pane.left,right:pane.right,bottom:pane.bottom},blob,
        inside:items.every(r=>r.left>=pane.left-1&&r.right<=pane.right+1&&r.top>=0&&r.bottom<=pane.bottom),
        anchor:document.getElementById('gooAnchor').getBoundingClientRect().width};
    })()""")
    assert state['inside'] is True
    assert 33.5 <= state['anchor'] <= 34.7
    assert state['blob'] != 'rgba(0, 0, 0, 0)'


def _shape(evaluate):
    return evaluate("""(()=>{
      const s=getComputedStyle(document.querySelector('#gooUI .goo-bubble'));
      const r=document.querySelector('#gooUI .goo-bubble').getBoundingClientRect();
      return {w:r.width,h:r.height,radius:s.borderTopLeftRadius,
        border:[s.borderTopWidth,s.borderRightWidth,s.borderBottomWidth,s.borderLeftWidth],
        shadow:s.boxShadow};
    })()""")


def test_droplets_are_circles_without_the_button_frame(tour_browser):
    """#345's shared key surface must not paint a square frame over a droplet."""
    client, evaluate = tour_browser
    open_goo(evaluate)
    base = _shape(evaluate)
    assert abs(base['w'] - base['h']) < .6
    assert base['radius'] in ('50%', f"{base['w'] / 2:.2f}px")
    assert base['border'] == ['0px'] * 4
    assert base['shadow'] == 'none'
    blobs = evaluate("""(()=>[...document.querySelectorAll('#gooLayer .goo-blob')]
      .map(b=>getComputedStyle(b).borderRadius))()""")
    assert blobs.count('50%') == 8 and blobs.count('999px') == 1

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
        assert hover['shadow'] == 'none'

        client.call('CSS.forcePseudoState', nodeId=node,
                    forcedPseudoClasses=['hover', 'focus', 'focus-visible'])
        time.sleep(.2)
        focus = _shape(evaluate)
        assert focus['radius'] == base['radius']
        assert focus['border'] == ['0px'] * 4
        assert focus['shadow'] != 'none' and '2px' in focus['shadow']
    finally:
        client.call('CSS.forcePseudoState', nodeId=node, forcedPseudoClasses=[])
    evaluate("""(()=>{const b=document.querySelector('#gooUI .goo-bubble');
      b.classList.add('is-on');b.setAttribute('aria-checked','true');})()""")
    time.sleep(.2)
    checked = _shape(evaluate)
    assert checked['radius'] == base['radius']
    assert checked['border'] == ['0px'] * 4
    assert checked['shadow'] == 'none'

