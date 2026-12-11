"""The right-pane graph grows in place; its key is now in the Goo menu."""
import pytest

from test_cockpit_tour import tour_browser
from test_demo_mode_browser import CHROME, SHARED_CDP, browser
from test_demo_mode_browser import wait as wait_for_solo
from test_goo_menu import click_bubble, wait


needs_solo_browser = pytest.mark.skipif(not (CHROME or SHARED_CDP), reason='no Chromium for solo window tests')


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


def test_expanded_network_keeps_nodes_and_names_separate_on_mail_arrival(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=1280, height=800, deviceScaleFactor=1, mobile=False)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    result = evaluate("""(async()=>{
      document.querySelectorAll('.flight-close').forEach(node=>node.click());
      await document.fonts.ready;
      const names=['Pilot','Atlas','Beacon','Scout','Vega','Nova','Relay','Zenith','Mosaic'];
      const roles=['Lead','Implementation','Independent audit','Analysis and verification'];
      currentAgents=names.map((name,i)=>({name,category:'agent',program:'codex',provider:'openai',
        running:true,act_state:'work',annot:{role:roles[i%4]}}));
      const parents={Atlas:'Pilot',Beacon:'Pilot',Scout:'Pilot',Vega:'Atlas',
        Nova:'Beacon',Relay:'Scout',Mosaic:'Beacon'};
      OC.lineageParent.clear();
      Object.entries(parents).forEach(([child,parent])=>OC.lineageParent.set(child,parent));
      setMailPaneWidth(250,mailPaneBounds());
      setMiniViewMode('network');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      handleSessions([{session:'Pilot',windows:1}]);
      resetSession({session:'Pilot',panes:[{paneId:'%1',windowId:'@1',sessionId:'$1',
        windowIndex:'0',paneIndex:'0',width:100,height:30,active:true,windowName:'fixture',currentCommand:'codex'}]});
      focusSession('Pilot');
      OrreryRail.setMiniExpanded(true);
      const frame=()=>new Promise(requestAnimationFrame);
      await frame();await frame();
      OrreryRail.zoomMiniIn();
      const zoom=OrreryRail.miniZoom();
      const svg=document.getElementById('orrery');
      const nodes=()=>[...svg.querySelectorAll('.mini-agent')];
      const overlaps=()=>{
        const boxes=nodes().filter(node=>Number(node.style.opacity)>.15).flatMap(node=>
          [...node.querySelectorAll('.orrery-hit,.orrery-caption-name,.orrery-caption-role')].map(part=>{
            const rect=part.getBoundingClientRect();
            if(part.classList.contains('orrery-hit'))return {name:node.dataset.agent,rect};
            const range=document.createRange();
            range.selectNodeContents(part);
            const text=range.getBoundingClientRect();
            return {name:node.dataset.agent,rect:{left:Math.max(rect.left,text.left),
              right:Math.min(rect.right,text.right),top:text.top,bottom:text.bottom}};
          }));
        return boxes.flatMap(({name,rect},i)=>boxes.slice(i+1).filter(other=>other.name!==name&&
          Math.min(rect.right,other.rect.right)-Math.max(rect.left,other.rect.left)>1&&
          Math.min(rect.bottom,other.rect.bottom)-Math.max(rect.top,other.rect.top)>1
        ).map(other=>[name,other.name]));
      };
      const before={count:nodes().length,overlaps:overlaps()};
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:names.slice(1).map((name,i)=>({
        id:i+1,sender:i%3===2?'Atlas':'Pilot',recipient:name,subject:'Sync',
      }))}}));
      let collisions=[];
      for(let i=0;i<30&&!collisions.length;i++){
        await frame();
        collisions=overlaps();
      }
      return {before,collisions,count:nodes().length,expanded:OrreryRail.miniExpanded(),
        focus:OC.activeAgent(),network:svg.classList.contains('telemetry-network'),
        zoomPreserved:zoom>1&&OrreryRail.miniZoom()===zoom,
        lineage:svg.querySelectorAll('.orrery-spawn-edge').length,
        mail:svg.querySelectorAll('.orrery-comm-edge').length};
    })()""")
    assert result == {'before': {'count': 8, 'overlaps': []}, 'collisions': [],
                      'count': 9, 'expanded': True, 'focus': 'Pilot', 'network': True, 'zoomPreserved': True,
                      'lineage': 7, 'mail': 6}


def test_report_pane_keeps_hierarchy_nodes_and_labels_separate(tour_browser):
    """Issue #386: a report can add an independent agent while the Reader is
    open. In Hierarchy mode that node used to animate in through the existing
    nodes and labels; the settled seating must be applied at once."""
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=1280, height=800,
                deviceScaleFactor=1, mobile=False)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    result = evaluate("""(async()=>{
      document.querySelectorAll('.flight-close').forEach(node=>node.click());
      await document.fonts.ready;
      const frame=()=>new Promise(requestAnimationFrame);
      const settle=async count=>{for(let i=0;i<count;i++)await frame();};
      const names=['Pilot','Atlas','Beacon','Scout','Vega','Nova','Relay','Zenith','Mosaic'];
      const roles=['Lead','Implementation','Independent audit','Analysis and verification'];
      currentAgents=names.map((name,i)=>({name,category:'agent',program:'codex',provider:'openai',
        running:true,act_state:'work',annot:{role:roles[i%4]}}));
      const parents={Atlas:'Pilot',Beacon:'Pilot',Scout:'Pilot',Vega:'Atlas',
        Nova:'Beacon',Relay:'Scout',Mosaic:'Beacon'};
      OC.lineageParent.clear();
      Object.entries(parents).forEach(([child,parent])=>OC.lineageParent.set(child,parent));
      setMailPaneWidth(250,mailPaneBounds());
      setMiniViewMode('orrery');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      handleSessions([{session:'Pilot',windows:1}]);
      resetSession({session:'Pilot',panes:[{paneId:'%1',windowId:'@1',sessionId:'$1',
        windowIndex:'0',paneIndex:'0',width:100,height:30,active:true,windowName:'fixture',currentCommand:'codex'}]});
      focusSession('Pilot');
      await settle(20);
      await conversationView.open('Pilot');
      await settle(8);
      const svg=document.getElementById('orrery');
      // A node with no inline opacity is fully visible; only fading exits hide.
      const visible=node=>node.style.opacity===''||Number(node.style.opacity)>.15;
      const overlaps=()=>{
        const boxes=[...svg.querySelectorAll('.mini-agent')].filter(visible).flatMap(node=>
          [...node.querySelectorAll('.orrery-hit,.orrery-caption-name,.orrery-caption-role')].map(part=>{
            const rect=part.getBoundingClientRect();
            if(part.classList.contains('orrery-hit'))return {name:node.dataset.agent,rect};
            const range=document.createRange();
            range.selectNodeContents(part);
            const text=range.getBoundingClientRect();
            return {name:node.dataset.agent,rect:{left:Math.max(rect.left,text.left),
              right:Math.min(rect.right,text.right),top:text.top,bottom:text.bottom}};
          }));
        return boxes.flatMap(({name,rect},i)=>boxes.slice(i+1).filter(other=>other.name!==name&&
          Math.min(rect.right,other.rect.right)-Math.max(rect.left,other.rect.left)>1&&
          Math.min(rect.bottom,other.rect.bottom)-Math.max(rect.top,other.rect.top)>1
        ).map(other=>[name,other.name]));
      };
      const before={count:svg.querySelectorAll('.mini-agent').length,overlaps:overlaps(),
        reader:document.querySelector('.screen').classList.contains('conversation-open')};
      // The report arrives from an independent agent while the Reader is open.
      currentAgents.push({name:'Independent',category:'agent',program:'codex',provider:'openai',
        running:true,act_state:'work',annot:{role:'Independent audit'}});
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[
        {id:386,sender:'Independent',recipient:'Pilot',subject:'Audit report',
         body_md:'Body',ts:Date.now()/1000}]}}));
      const collisions=[];
      for(let i=0;i<30&&!collisions.length;i++){
        await frame();
        collisions.push(...overlaps());
      }
      const after={count:svg.querySelectorAll('.mini-agent').length,overlaps:overlaps(),
        lineage:svg.querySelectorAll('.lineage-edge').length,
        mail:svg.querySelectorAll('.orrery-mail-edge').length,
        selected:[...svg.querySelectorAll('.mini-selection-ring')].map(ring=>ring.parentElement.dataset.agent)};
      setMailPaneWidth(380,mailPaneBounds());
      OrreryRail.setMiniExpanded(true);
      await settle(12);
      const expanded={overlaps:overlaps(),expanded:OrreryRail.miniExpanded()};
      OrreryRail.setMiniExpanded(false);
      setMailPaneWidth(250,mailPaneBounds());
      await settle(12);
      const restored={overlaps:overlaps(),expanded:OrreryRail.miniExpanded()};
      return {before,after,collisions,expanded,restored};
    })()""")
    assert result['before']['reader'] is True
    assert result['before']['count'] == 9
    assert result['before']['overlaps'] == []
    assert result['collisions'] == []
    assert result['after']['count'] == 10
    assert result['after']['overlaps'] == []
    assert result['after']['lineage'] == 7
    assert result['after']['mail'] == 0
    assert result['after']['selected'] == ['Pilot']
    assert result['expanded'] == {'overlaps': [], 'expanded': True}
    assert result['restored'] == {'overlaps': [], 'expanded': False}


def test_full_screen_lineage_updates_as_agents_join_and_leave(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      document.querySelectorAll('.flight-close').forEach(node=>node.click());
      const names=['Pilot','Atlas','Beacon','Scout'];
      currentAgents=names.map((name,i)=>({name,category:'agent',program:'codex',provider:'openai',
        running:true,act_state:'work',annot:{role:['Lead','Implementation','Audit','Analysis'][i%4]}}));
      OC.lineageParent.clear();
      OC.lineageParent.set('Atlas','Pilot');
      OC.lineageParent.set('Beacon','Pilot');
      OC.lineageParent.set('Scout','Atlas');
      const publish=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      publish();
      setMiniViewMode('orrery');
      OrreryRail.openFullGraph();
      const overlay=document.getElementById('planetariumOverlay');
      const read=()=>({
        nodes:[...overlay.querySelectorAll('.planet-agent')].map(node=>node.dataset.agent).sort(),
        links:[...overlay.querySelectorAll('.lineage-edge')].map(edge=>edge.dataset.child).sort(),
      });
      const before=read();
      currentAgents.push({name:'Independent',category:'agent',program:'codex',provider:'openai',
        running:true,act_state:'work',annot:{role:'Independent audit'}});
      publish();
      const joined=read();
      currentAgents=currentAgents.filter(agent=>agent.name!=='Independent');
      publish();
      return {before,joined,left:read()};
    })()""")
    before = {'nodes': ['Atlas', 'Beacon', 'Pilot', 'Scout'], 'links': ['Atlas', 'Beacon', 'Scout']}
    assert result['before'] == result['left'] == before
    assert result['joined'] == {**before, 'nodes': sorted([*before['nodes'], 'Independent'])}


@needs_solo_browser
def test_solo_full_screen_focus_keeps_updating_after_the_mail_sheet_closes():
    with browser() as (go, evaluate):
        evaluate.client.call('Emulation.setDeviceMetricsOverride', width=850, height=800,
                             deviceScaleFactor=1, mobile=False)
        go('solo=1&session=SoloFixture&peer_preview=1')
        assert wait_for_solo(evaluate, "Boolean(window.OrreryRail && document.querySelector('.mail-phone-launcher:not([hidden])'))")
        evaluate("""(() => {
          window.publishSoloAgents = names => {
            currentAgents = names.map(name => ({
              name, category:'agent', program:'codex', provider:'openai', running:true, act_state:'wait',
            }));
            document.dispatchEvent(new CustomEvent('oc:agents', {detail:{agents:currentAgents}}));
          };
          publishSoloAgents(['SoloFixture', 'LeavingFixture']);
          OC.setMiniView('network');
          document.querySelector('.mail-phone-launcher').click();
          OrreryRail.openFullGraph();
        })()""")
        assert wait_for_solo(evaluate, """Boolean(document.querySelector(
          '#planetariumOverlay.on #orrery [data-agent="LeavingFixture"]'))""")
        assert evaluate("document.querySelector('#planetariumOverlay .planetarium-title').textContent") == 'Focus'

        evaluate.client.call('Emulation.setDeviceMetricsOverride', width=1120, height=800,
                             deviceScaleFactor=1, mobile=False)
        assert wait_for_solo(evaluate, """innerWidth === 1120 &&
          !document.getElementById('mailRail').classList.contains('mail-phone-open')""")
        assert evaluate("Boolean(document.querySelector('#planetariumOverlay.on #miniGraphViewport'))")
        evaluate("publishSoloAgents(['SoloFixture', 'JoinedFixture'])")
        assert wait_for_solo(evaluate, """Boolean(document.querySelector(
          '#planetariumOverlay.on #orrery [data-agent="JoinedFixture"]')) &&
          !document.querySelector('#planetariumOverlay.on #orrery [data-agent="LeavingFixture"]')""")


@needs_solo_browser
def test_opening_solo_mail_from_a_party_renders_the_list_once():
    with browser() as (go, evaluate):
        evaluate.client.call('Emulation.setDeviceMetricsOverride', width=850, height=800,
                             deviceScaleFactor=1, mobile=False)
        go('solo=1&session=SoloFixture&peer_preview=1')
        assert wait_for_solo(evaluate, "Boolean(window.OrreryMail && document.querySelector('.mail-phone-launcher:not([hidden])'))")
        result = evaluate("""(() => {
          let renders = 0;
          document.addEventListener('oc:mail-state', event => {
            if ('filterActive' in event.detail) renders++;
          });
          document.dispatchEvent(new CustomEvent('oc:peer-open-mail',
            {detail:{party:{name:'PartyFixture'}}}));
          const isOpen = () => document.getElementById('mailRail').classList.contains('mail-phone-open');
          const party = {renders, open:isOpen(), filter:OrreryMail.state().activeFilter};
          document.querySelector('.mail-phone-close').click();
          renders = 0;
          document.querySelector('.mail-phone-launcher').click();
          return {party, launcher:{renders, open:isOpen()}};
        })()""")
        assert result['party'] == {'renders': 1, 'open': True, 'filter': 'PartyFixture'}
        assert result['launcher'] == {'renders': 1, 'open': True}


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
