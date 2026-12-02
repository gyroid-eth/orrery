"""The right-pane graph grows in place; its key is now in the Goo menu."""
from test_cockpit_tour import tour_browser
from test_goo_menu import click_bubble, wait


def test_mini_graph_expands_in_the_mail_pane_and_returns(tour_browser):
    _, evaluate = tour_browser
    state = evaluate("""(()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').removeAttribute('hidden');
      const before={nodes:document.querySelectorAll('#orrery .orrery-agent').length,
        rect:document.getElementById('miniGraphViewport').getBoundingClientRect().toJSON()};
      OrreryRail.toggleMiniExpand();
      return before;
    })()""")
    opened = evaluate("""(()=>{
      const v=document.getElementById('miniGraphViewport');
      return {expanded:v.classList.contains('is-expanded'),parent:v.parentElement.id,
        backdrop:!!document.querySelector('.mini-graph-backdrop'),
        planetarium:!!document.querySelector('#planetariumOverlay.on'),
        nodes:document.querySelectorAll('#orrery .orrery-agent').length,
        dialog:v.getAttribute('role')==='dialog'||v.hasAttribute('aria-modal'),
        inert:document.body.inert===true,
        rect:v.getBoundingClientRect().toJSON()};
    })()""")
    assert opened['expanded'] and opened['parent'] == 'mailRail'
    assert not opened['backdrop']
    assert not opened['planetarium']
    assert opened['rect']['height'] > state['rect']['height'] * 3
    assert opened['nodes'] == state['nodes']
    assert not opened['dialog'] and not opened['inert']

    closed = evaluate("""(()=>{
      document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert closed is False

    assert evaluate("""(()=>{
      OrreryRail.toggleMiniExpand();
      OrreryRail.toggleMiniExpand();
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""") is False


def test_expanded_graph_closes_when_the_graph_or_pane_goes_away(tour_browser):
    _, evaluate = tour_browser
    evaluate("""(()=>{
      document.getElementById('miniGraphViewport').hidden=false;
      document.getElementById('orrery').removeAttribute('hidden');
      OrreryRail.setMiniExpanded(false);
      OrreryRail.toggleMiniExpand();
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

    evaluate("OrreryRail.toggleMiniExpand()")
    pane = evaluate("""(async()=>{
      document.getElementById('mailRail').style.display='none';
      await new Promise(resolve=>setTimeout(resolve,30));
      const open=document.getElementById('miniGraphViewport').classList.contains('is-expanded');
      document.getElementById('mailRail').style.display='';
      return open;
    })()""")
    assert pane is False

    evaluate("OrreryRail.toggleMiniExpand()")
    stage = evaluate("""(()=>{
      document.dispatchEvent(new CustomEvent('oc:stage-agent',{detail:{name:'FixtureAgent'}}));
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert stage is False

    evaluate("OrreryRail.toggleMiniExpand()")
    settings = evaluate("""(async()=>{
      document.getElementById('settingsBtn').click();
      await new Promise(resolve=>setTimeout(resolve,30));
      const open=document.getElementById('miniGraphViewport').classList.contains('is-expanded');
      document.getElementById('settingsPopover').hidePopover();
      return open;
    })()""")
    assert settings is False


def test_goo_gear_opens_the_settings_by_the_origin(tour_browser):
    _, evaluate = tour_browser
    assert wait(evaluate, "Boolean(window.OrreryGoo && document.getElementById('miniGraphAppearance'))")
    evaluate('OrreryGoo.open()')
    assert click_bubble(evaluate, 'Graph settings')
    # Goo dispatches the action on its frame-driven animation clock.
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    opened = evaluate("""(()=>{
      const anchor=document.getElementById('gooAnchor').getBoundingClientRect();
      const panel=document.getElementById('miniGraphAppearance');
      const r=panel.getBoundingClientRect();
      return {open:panel.matches(':popover-open'),top:r.top,height:r.height,bottom:r.bottom,
        viewport:innerHeight,anchorBottom:anchor.bottom,right:r.right,anchorRight:anchor.right};
    })()""")
    assert opened['open']
    assert opened['top'] >= opened['anchorBottom']
    assert abs(opened['right'] - opened['anchorRight']) <= 2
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
      OrreryRail.setMiniExpanded(true);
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
      OrreryRail.setMiniExpanded(true);
      return true;
    })()""")
    client.call('Emulation.setDeviceMetricsOverride', width=900, height=1000, deviceScaleFactor=1, mobile=False)
    closed = evaluate("""(async()=>{
      await new Promise(resolve=>setTimeout(resolve,80));
      return document.getElementById('miniGraphViewport').classList.contains('is-expanded');
    })()""")
    assert closed is False
    client.call('Emulation.setDeviceMetricsOverride', width=1600, height=1000, deviceScaleFactor=1, mobile=False)
