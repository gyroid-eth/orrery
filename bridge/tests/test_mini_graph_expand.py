"""The right-pane graph grows in place, not into a body-level dialog."""
from test_cockpit_tour import tour_browser


def test_mini_graph_expands_in_the_mail_pane_and_returns(tour_browser):
    _, evaluate = tour_browser
    state = evaluate("""(()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').removeAttribute('hidden');
      const filter=document.getElementById('mailFilterBtn');
      filter.dataset.filtered='1';
      const view=document.getElementById('mailViewBtn');
      view.setAttribute('aria-pressed','true');
      const button=document.getElementById('miniGraphExpand');
      const before={filtered:filter.hasAttribute('data-filtered'),view:view.getAttribute('aria-pressed'),
        nodes:document.querySelectorAll('#orrery .orrery-agent').length,
        rect:document.getElementById('miniGraphViewport').getBoundingClientRect().toJSON()};
      button.click();
      return {before,button:button.id};
    })()""")
    assert state['button'] == 'miniGraphExpand'
    opened = evaluate("""(()=>{
      const v=document.getElementById('miniGraphViewport'),b=document.getElementById('miniGraphExpand');
      return {expanded:v.classList.contains('is-expanded'),parent:v.parentElement.id,
        backdrop:!!document.querySelector('.mini-graph-backdrop'),aria:b.getAttribute('aria-expanded'),
        label:b.title,ariaLabel:b.getAttribute('aria-label'),
        icon:[...b.querySelectorAll('use')].filter(u=>getComputedStyle(u).display!=='none').map(u=>u.getAttribute('href')),
        planetarium:!!document.querySelector('#planetariumOverlay.on'),
        filtered:document.getElementById('mailFilterBtn').hasAttribute('data-filtered'),
        view:document.getElementById('mailViewBtn').getAttribute('aria-pressed'),
        nodes:document.querySelectorAll('#orrery .orrery-agent').length,
        dialog:v.getAttribute('role')==='dialog'||v.hasAttribute('aria-modal'),
        inert:document.body.inert===true,
        rect:v.getBoundingClientRect().toJSON()};
    })()""")
    assert opened['expanded'] and opened['parent'] == 'mailRail'
    assert not opened['backdrop']
    assert (opened['aria'], opened['label'], opened['ariaLabel']) == ('true', 'Collapse graph', 'Collapse graph')
    assert opened['icon'] == ['#ico-b-collapse']
    assert not opened['planetarium']
    assert opened['rect']['height'] > state['before']['rect']['height'] * 3
    assert (opened['filtered'], opened['view'], opened['nodes']) == (
        state['before']['filtered'], state['before']['view'], state['before']['nodes'])
    assert not opened['dialog'] and not opened['inert']

    closed = evaluate("""(()=>{
      document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
      const v=document.getElementById('miniGraphViewport'),b=document.getElementById('miniGraphExpand');
      return {expanded:v.classList.contains('is-expanded'),aria:b.getAttribute('aria-expanded'),
        label:b.title,icon:[...b.querySelectorAll('use')].filter(u=>getComputedStyle(u).display!=='none').map(u=>u.getAttribute('href'))};
    })()""")
    assert not closed['expanded']
    assert (closed['aria'], closed['label']) == ('false', 'Expand graph')
    assert closed['icon'] == ['#ico-b-expand']

    evaluate("document.getElementById('miniGraphExpand').click()")
    same = evaluate("""(()=>{
      document.getElementById('miniGraphExpand').click();
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert same is False


def test_expanded_graph_closes_when_the_graph_or_pane_goes_away(tour_browser):
    _, evaluate = tour_browser
    evaluate("""(()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').removeAttribute('hidden');
      document.getElementById('miniGraphExpand').click();
      return true;
    })()""")
    hidden = evaluate("""(async()=>{
      document.getElementById('orrery').setAttribute('hidden','');
      await new Promise(resolve=>setTimeout(resolve,30));
      const open=document.getElementById('miniGraphViewport').classList.contains('is-expanded');
      document.getElementById('orrery').removeAttribute('hidden');
      return open;
    })()""")
    assert hidden is False

    evaluate("document.getElementById('miniGraphExpand').click()")
    pane = evaluate("""(async()=>{
      document.getElementById('mailRail').style.display='none';
      await new Promise(resolve=>setTimeout(resolve,30));
      const open=document.getElementById('miniGraphViewport').classList.contains('is-expanded');
      document.getElementById('mailRail').style.display='';
      return open;
    })()""")
    assert pane is False

    evaluate("document.getElementById('miniGraphExpand').click()")
    stage = evaluate("""(()=>{
      document.dispatchEvent(new CustomEvent('oc:stage-agent',{detail:{name:'FixtureAgent'}}));
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert stage is False

    evaluate("document.getElementById('miniGraphExpand').click()")
    settings = evaluate("""(async()=>{
      document.getElementById('settingsBtn').click();
      await new Promise(resolve=>setTimeout(resolve,30));
      const open=document.getElementById('miniGraphViewport').classList.contains('is-expanded');
      document.getElementById('settingsPopover').hidePopover();
      return open;
    })()""")
    assert settings is False


def test_expanded_graph_settings_open_below_the_gear(tour_browser):
    _, evaluate = tour_browser
    opened = evaluate("""(async()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').removeAttribute('hidden');
      document.getElementById('miniGraphExpand').click();
      const gear=document.querySelector('.mini-graph-appearance-trigger');
      gear.click();
      await new Promise(resolve=>setTimeout(resolve,30));
      const panel=document.getElementById('miniGraphAppearance');
      const r=panel.getBoundingClientRect(),g=gear.getBoundingClientRect();
      return {expanded:document.getElementById('miniGraphViewport').classList.contains('is-expanded'),
        open:panel.matches(':popover-open'),top:r.top,height:r.height,bottom:r.bottom,
        viewport:innerHeight,gearBottom:g.bottom,right:r.right,gearRight:g.right};
    })()""")
    assert opened['expanded'] is True
    assert opened['open']
    assert opened['top'] >= opened['gearBottom']
    assert opened['bottom'] <= opened['viewport']
    assert opened['height'] >= 120


def test_expanded_graph_shows_hover_and_f2_detail_above_it(tour_browser):
    _, evaluate = tour_browser
    evaluate("""(async()=>{
      try{OrreryTour.firstFlight.close();}catch(_){}
      const agents=[{name:'FixtureAgent',program:'codex',provider:'openai',running:true,act_state:'wait'}];
      currentAgents=agents;liveRosterAgents=agents;
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents}}));
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').hidden=false;
      await new Promise(resolve=>setTimeout(resolve,30));
      document.getElementById('miniGraphExpand').click();
      return true;
    })()""")
    hover = evaluate("""(async()=>{
      const node=document.querySelector('#orrery .orrery-agent');
      node.dispatchEvent(new MouseEvent('mouseenter',{bubbles:false}));
      await new Promise(resolve=>setTimeout(resolve,60));
      const detail=document.getElementById('agentDetail'),r=detail.getBoundingClientRect();
      const hit=document.elementFromPoint(r.left+r.width/2,r.top+20);
      return {hidden:detail.hidden,position:getComputedStyle(detail).position,
        z:Number(getComputedStyle(detail).zIndex),rect:r.toJSON(),
        overGraph:hit&&hit.closest('#agentDetail')!==null};
    })()""")
    assert not hover['hidden']
    assert hover['position'] == 'absolute'
    assert hover['z'] >= 6
    assert hover['rect']['height'] > 40
    assert hover['overGraph']

    f2 = evaluate("""(async()=>{
      const node=document.querySelector('#orrery .orrery-agent');
      node.dispatchEvent(new KeyboardEvent('keydown',{key:'F2',bubbles:true,cancelable:true}));
      await new Promise(resolve=>setTimeout(resolve,30));
      const detail=document.getElementById('agentDetail');
      return {hidden:detail.hidden,focusInside:detail.contains(document.activeElement)};
    })()""")
    assert not f2['hidden']
    assert f2['focusInside']


def test_narrow_layout_closes_the_expanded_graph(tour_browser):
    client, evaluate = tour_browser
    evaluate("""(()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').hidden=false;
      document.getElementById('miniGraphExpand').click();
      return true;
    })()""")
    client.call('Emulation.setDeviceMetricsOverride', width=900, height=1000, deviceScaleFactor=1, mobile=False)
    closed = evaluate("""(async()=>{
      await new Promise(resolve=>setTimeout(resolve,80));
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert closed is False
    client.call('Emulation.setDeviceMetricsOverride', width=1600, height=1000, deviceScaleFactor=1, mobile=False)
