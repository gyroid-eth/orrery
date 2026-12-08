"""Arc meters and the existing cockpit actions, using fixture data."""
import json
import re
import time

import pytest

from test_cockpit_tour import tour_browser


def show_usage(evaluate):
    providers = [
        dict(provider='claude', status='ok', windows=[
            dict(label='5h', remaining_percent=9), dict(label='Weekly', remaining_percent=82)]),
        dict(provider='codex', status='ok', windows=[dict(label='Weekly', remaining_percent=100)]),
        dict(provider='opencode-go', status='ok', windows=[
            dict(label='Daily', limit='Models', remaining_percent=45)]),
        dict(provider='dsh', status='ok', measurement_kind='balance',
             balance=dict(total_balance='7.24', is_available=True), windows=[]),
    ]
    evaluate("usageData={providers:" + json.dumps(providers) + "};renderUsagePill()")


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_header_arcs_keep_binding_percent_balance_and_hover(tour_browser, theme):
    _, evaluate = tour_browser
    evaluate("OrreryColorTheme.setPreference(" + json.dumps(theme) + ")")
    show_usage(evaluate)
    result = evaluate("""(()=>{
      const pill=document.getElementById('usageBtn');
      const color=name=>{const s=document.createElement('span');s.style.color=name;
        document.body.appendChild(s);const c=getComputedStyle(s).color;s.remove();return c;};
      return {theme:OrreryColorTheme.resolved,label:pill.getAttribute('aria-label'),
        providers:[...pill.querySelectorAll('.up-p')].map(slot=>{
          const arc=slot.querySelector('.up-meter-fill');
          return {name:slot.dataset.provider,value:slot.querySelector('b').textContent,
            amount:slot.style.getPropertyValue('--usage-left'),title:slot.title,
            stroke:arc&&getComputedStyle(arc).stroke};
        }), colors:[color('var(--theme-status-alert,#d2685e)'),color('var(--ln-local)'),color('var(--amber)')]};
    })()""")
    assert result['theme'] == theme
    assert result['label'] == 'Usage left. Claude 9%, Codex 100%, OpenCode Go 45%, DeepSeek $7'
    assert [(p['name'], p['value'], p['amount']) for p in result['providers']] == [
        ('claude', '9%', '9'), ('codex', '100%', '100'), ('opencode-go', '45%', '45'), ('dsh', '$7', '')]
    assert [p['stroke'] for p in result['providers']] == [*result['colors'], None]
    assert [p['title'] for p in result['providers']] == [
        'Claude 5h: 9% left', 'Codex Weekly: 100% left',
        'OpenCode Go Models · Daily: 45% left', 'DeepSeek: $7.24 · account available']


def test_header_controls_open_their_existing_surfaces(tour_browser):
    _, evaluate = tour_browser
    show_usage(evaluate)
    state = evaluate("""(()=>{
      const byId=id=>document.getElementById(id);
      const ids=['settingsBtn','networkBtn'];
      const labels=ids.map(id=>{const control=byId(id);return [control.title,control.getAttribute('aria-label'),
        !!control.querySelector('svg[aria-hidden="true"]'),control.textContent.trim()];});
      const shown=id=>[...byId(id).querySelectorAll('use')].filter(use=>getComputedStyle(use).display!=='none').map(use=>use.getAttribute('href'));
      const symbols={network:shown('networkBtn'),
        networkCircles:document.querySelector('#ico-a-network').querySelectorAll('circle').length};
      byId('settingsBtn').click();const settings=byId('settingsPopover').matches(':popover-open');
      byId('settingsPopover').hidePopover();
      OrreryRail.openPlanetarium();const planetarium=!!document.querySelector('#planetariumOverlay.on');
      OrreryRail.closePlanetarium();
      byId('networkBtn').click();const telemetry=byId('networkOverlay').classList.contains('on');
      byId('networkClose').click();
      usageHidden=new Set(['claude','codex','opencode-go','dsh']);renderUsagePill();renderUsagePopover();
      const fallback=byId('usageBtn').querySelector('.usage-fallback').getBoundingClientRect().width>0;
      byId('usageBtn').click();const usage=byId('usagePopover').matches(':popover-open');
      return {labels,symbols,settings,planetarium,telemetry,usage,fallback,clock:byId('clock').textContent};
    })()""")
    assert state['labels'] == [
        ['Settings', 'Open cockpit settings', True, ''],
        ['Telemetry', 'Open telemetry dashboard', True, '']]
    assert state['symbols'] == {'network': ['#ico-a-network'], 'networkCircles': 5}
    assert all(state[name] for name in ('settings', 'planetarium', 'telemetry', 'usage', 'fallback')), state
    assert re.fullmatch(r'\d{2}:\d{2}:\d{2}', state['clock'])


def test_network_button_opens_the_embedded_telemetry_in_network_view(tour_browser):
    _, evaluate = tour_browser
    query = evaluate("""(()=>{
      document.getElementById('networkBtn').click();
      const url = new URL(document.getElementById('networkFrame').getAttribute('src'), location.href);
      return Object.fromEntries(url.searchParams);
    })()""")
    assert query['embed'] == '1'
    assert query['view'] == 'net'


def _reload_with_telemetry_setting(client, evaluate, value):
    url = evaluate("location.href")
    evaluate("localStorage.setItem('oc-settings-telemetry'," + json.dumps(value) + ")")
    client.call('Page.navigate', url=url)
    for _ in range(120):
        try:
            if evaluate("document.readyState==='complete'&&Boolean(window.OrreryTour?.state&&"
                        "document.getElementById('telemetryEnabled'))"):
                return
        except Exception:  # the old execution context while the page navigates
            pass
        time.sleep(.1)
    pytest.fail('the cockpit did not finish reloading')


def test_telemetry_setting_can_turn_the_whole_screen_off_and_back_on(tour_browser):
    client, evaluate = tour_browser
    _reload_with_telemetry_setting(client, evaluate, '0')
    off = evaluate("""(()=>{
      const toggle=document.getElementById('telemetryEnabled');
      const button=document.getElementById('networkBtn');
      const frame=document.getElementById('networkFrame');
      const overlay=document.getElementById('networkOverlay');
      OrreryRail.openPlanetarium();
      const planet=document.querySelector('.planetarium-telemetry');
      const planetDisplay=planet?getComputedStyle(planet).display:'missing';
      OrreryRail.closePlanetarium();
      document.dispatchEvent(new CustomEvent('oc:open-telemetry'));
      return {
        checked:toggle.checked,
        hidden:button.hidden,disabled:button.disabled,
        display:getComputedStyle(button).display,planetDisplay,
        src:frame.getAttribute('src'),overlay:overlay.classList.contains('on'),
        row:toggle.closest('.settings-row').textContent,
        map:[...document.querySelectorAll('.flight-map-note')].map(n=>n.dataset.step),
        full:[...OrreryFullTour.checklist.el.querySelectorAll('.flight-steps li')].map(li=>li.dataset.step),
        fullMeta:OrreryFullTour.checklist.el.querySelector('.flight-meta span').textContent,
      };
    })()""")
    assert off['checked'] is False
    assert (off['hidden'], off['disabled'], off['display']) == (True, True, 'none')
    assert off['planetDisplay'] == 'none'
    assert off['src'] is None and off['overlay'] is False
    assert 'Telemetry screen' in off['row']
    assert 'telemetry' not in off['map']
    assert off['full'] == ['full-start', 'full-choose', 'full-talk', 'full-shiritori',
                           'full-split', 'full-drag', 'full-planetarium', 'full-usage']
    assert off['fullMeta'] == '8 steps · about 5 minutes'

    on = evaluate("""(()=>{
      const toggle=document.getElementById('telemetryEnabled');
      toggle.checked=true;toggle.dispatchEvent(new Event('change',{bubbles:true}));
      const button=document.getElementById('networkBtn'),frame=document.getElementById('networkFrame');
      document.getElementById('helpMapBtn').click();
      const map=[...document.querySelectorAll('.flight-map-note')].map(n=>n.dataset.step);
      document.querySelector('.flight-map-close').click();
      const full=[...OrreryFullTour.checklist.el.querySelectorAll('.flight-steps li')].map(li=>li.dataset.step);
      const fullMeta=OrreryFullTour.checklist.el.querySelector('.flight-meta span').textContent;
      button.click();
      const url=new URL(frame.getAttribute('src'),location.href);
      return {
        checked:toggle.checked,stored:localStorage.getItem('oc-settings-telemetry'),
        hidden:button.hidden,disabled:button.disabled,display:getComputedStyle(button).display,
        map,full,fullMeta,
        overlay:document.getElementById('networkOverlay').classList.contains('on'),
        embed:url.searchParams.get('embed'),view:url.searchParams.get('view'),
      };
    })()""")
    assert (on['checked'], on['stored']) == (True, '1')
    assert (on['hidden'], on['disabled']) == (False, False)
    assert on['display'] != 'none'
    assert 'telemetry' in on['map']
    assert on['full'][8:10] == ['full-telemetry', 'full-exit']
    assert len(on['full']) == 16
    assert on['fullMeta'] == '16 steps · about 10 minutes'
    assert on['overlay'] is True
    assert (on['embed'], on['view']) == ('1', 'net')

    discarded = evaluate("""(()=>{
      const toggle=document.getElementById('telemetryEnabled');
      toggle.checked=false;toggle.dispatchEvent(new Event('change',{bubbles:true}));
      const frame=document.getElementById('networkFrame');
      return {
        src:frame.getAttribute('src'),
        overlay:document.getElementById('networkOverlay').classList.contains('on'),
        url:(()=>{try{return frame.contentWindow.location.href}catch(error){return String(error);}})(),
      };
    })()""")
    assert discarded == {'src': None, 'overlay': False, 'url': 'about:blank'}

    reopened = evaluate("""(()=>{
      const toggle=document.getElementById('telemetryEnabled');
      toggle.checked=true;toggle.dispatchEvent(new Event('change',{bubbles:true}));
      document.getElementById('networkBtn').click();
      const frame=document.getElementById('networkFrame');
      const url=new URL(frame.getAttribute('src'),location.href);
      return {overlay:document.getElementById('networkOverlay').classList.contains('on'),
        embed:url.searchParams.get('embed'),view:url.searchParams.get('view')};
    })()""")
    assert reopened['overlay'] is True
    assert (reopened['embed'], reopened['view']) == ('1', 'net')



@pytest.mark.parametrize('width', [280, 390, 680, 900, 901, 1101, 1440])
def test_header_fits_with_four_providers_and_both_statuses(tour_browser, width):
    client, evaluate = tour_browser
    show_usage(evaluate)
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=844, deviceScaleFactor=1, mobile=False)
    result = evaluate("""(()=>{
      setLink('closed','disconnected');needChip.hidden=false;needCount.textContent='2';
      const header=document.querySelector('.cockpit-header'),r=header.getBoundingClientRect();
      const nodes=[...header.querySelectorAll('.brand,.topstat, .header-actions button, .usage-pill .up-p, .clock')]
        .filter(node=>!node.hidden);
      const boxes=nodes.map(node=>[node.id||node.className,node.getBoundingClientRect()]);
      const outside=boxes.filter(([,b])=>!b.width||!b.height||b.left<r.left||b.right>r.right||b.top<r.top||b.bottom>r.bottom)
        .map(([name])=>name);
      const conflicts=boxes.flatMap(([a,p],i)=>boxes.slice(i+1).filter(([,q])=>
        p.left<q.right&&p.right>q.left&&p.top<q.bottom&&p.bottom>q.top).map(([b])=>[a,b]));
      return {width:innerWidth,outside,conflicts};
    })()""")
    assert result == {'width': width, 'outside': [], 'conflicts': []}


def test_side_checklist_stays_below_both_header_rows(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=820, height=844, deviceScaleFactor=1, mobile=False)
    show_usage(evaluate)
    assert evaluate("""(()=>{
      const flight=OrreryTour.firstFlight;flight.reset();flight.show();
      return flight.el.getBoundingClientRect().top>=document.querySelector('.cockpit-header').getBoundingClientRect().bottom;
    })()""")
