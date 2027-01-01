"""Selection follows the actual center pane, independently of roster selection.

DOM regressions use the shared CDP browser and an isolated static server;
no production backend, tmux, or real agent is involved.
"""
import json
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
import time

import pytest

from test_cockpit_tour import tour_browser

BRIDGE = Path(__file__).resolve().parents[1]
SELECTED = "[...document.querySelectorAll('#orrery .mini-selection-ring')].map(e=>e.parentElement.dataset.agent)"
WORKING_SPRITES = r"""
const workingSprites = () => [...document.querySelectorAll(
  '#miniGraphViewport .telemetry-ring-sprite[src]:not([hidden])')];
const center = element => {
  const {left, top, width, height} = element.getBoundingClientRect();
  return [left + width / 2, top + height / 2];
};
const workingSprite = arc => {
  if (!arc.hasAttribute('data-composited-motion')) return null;
  const [x, y] = center(arc);
  return workingSprites().find(sprite => {
    const [cx, cy] = center(sprite);
    return sprite.complete && sprite.naturalWidth > 0 && Math.hypot(cx - x, cy - y) < 0.5;
  });
};
const nextFrame = () => new Promise(requestAnimationFrame);
const waitFor = async predicate => {
  for (let frame = 0; frame < 60; frame++) {
    const result = predicate();
    if (result) return result;
    await nextFrame();
  }
  throw new Error('Working ring did not reach its expected state');
};
"""


def _set_mini_appearance(evaluate, values):
    """Pin the appearance a test measures instead of inheriting the current defaults."""
    evaluate("""(() => {
      const values = %s;
      for (const [name, value] of Object.entries(values)) {
        const input = document.querySelector(`#miniGraphAppearance input[data-appearance="${name}"]`);
        if (!input) continue;
        if (input.type === 'checkbox') input.checked = Boolean(value);
        else input.value = String(value);
        input.dispatchEvent(new Event('input', {bubbles: true}));
      }
    })()""" % json.dumps(values))


def _reset_mini_appearance(evaluate):
    evaluate("document.querySelector('.mini-appearance-reset').click()")


@pytest.fixture
def mini_browser(tour_browser):
    client, evaluate = tour_browser
    for _ in range(100):
        if evaluate("Boolean(window.OrreryRail&&document.querySelector('#mail .mailview-list'))"):
            break
        time.sleep(.02)
    else:
        pytest.fail('mini graph and mail view did not mount')
    evaluate("""(()=>{
      // The second CDP worker can foreground another tab during a history poll.
      Object.defineProperty(document,'hidden',{value:false});
      document.querySelectorAll('.flight-close').forEach(e=>e.click());
      localStorage.setItem('oc-mini-mail-graph','1');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-mail-graph']}}));
      setMiniViewMode('orrery');
      const names=['Pilot','Helper','Watcher'];
      currentAgents=names.map(name=>({name,category:'agent',running:true,
        act_state:'work',provider:'openai',model:'sol'}));
      OC.lineageParent.clear();OC.lineageParent.set('Helper','Pilot');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      handleSessions(names.map(session=>({session,windows:1})));
      ['Pilot','Helper'].forEach((session,i)=>resetSession({session,panes:[{
        paneId:'%'+(i+1),windowId:'@'+(i+1),sessionId:'$'+(i+1),
        windowIndex:'0',paneIndex:'0',width:100,height:30,active:true,
        windowName:'fixture',currentCommand:'codex'}]}));
      focusSession('Pilot');
    })()""")
    yield client, evaluate


def test_lineage_appearance_previews_and_syncs_both_surfaces(mini_browser):
    _, evaluate = mini_browser
    result = evaluate("""(async()=>{
      const key='oc-mini-lineage-appearance-v1';
      const graph=document.getElementById('orrery');
      currentAgents=['Pilot','Helper','Watcher'].map(name=>({name,running:true,category:'agent',
        act_state:'wait',provider:'openai',parent_state:name==='Pilot'?'top':'child',
        parent_agent:name==='Pilot'?null:'Pilot'}));
      OC.lineageParent.clear();
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      setMiniViewMode('orrery');
      OrreryRail.openPlanetarium();
      const full=document.querySelector('.planetarium-svg');
      const panel=document.getElementById('miniGraphAppearance');
      const fields=[...panel.querySelectorAll('[data-lineage-appearance]')];
      const change=(id,value,type='input')=>{
        const el=document.getElementById(id);el.value=value;
        el.dispatchEvent(new Event(type,{bubbles:true}));
      };
      const read=()=>[graph,full].map(svg=>{
        const path=svg.querySelector('.lineage-edge[data-child="Helper"]');
        return {d:path.getAttribute('d'),width:getComputedStyle(path).strokeWidth,
          vector:getComputedStyle(path).vectorEffect,bg:getComputedStyle(svg.querySelector('.lineage-background')).opacity};
      });
      const defaults=read(),defaultDisabled=document.getElementById('miniLineageWidth').disabled;
      change('miniLineageShape','rounded','change');
      const rounded=read();
      const old=graph.querySelector('.lineage-seat');
      change('miniLineageWidthMode','fixed','change');
      change('miniLineageWidth','2.4');
      change('miniLineageBackgroundOpacity','35');
      const changed=read(),saved=JSON.parse(localStorage.getItem(key));
      const sameNode=old===graph.querySelector('.lineage-seat');
      localStorage.setItem(key,JSON.stringify({shape:'curved',widthMode:'fixed',width:3.1,backgroundOpacity:0}));
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:[key]}}));
      const synced=read(),values=fields.map(el=>el.value);
      panel.querySelector('.mini-appearance-reset').click();
      const reset=read();
      const resetSaved=JSON.parse(localStorage.getItem(key));
      const resetDisabled=document.getElementById('miniLineageWidth').disabled;
      OrreryRail.closeMiniAppearance();
      setMiniViewMode('network');
      const hidden=fields.every(el=>el.closest('[data-mini-modes]').hidden);
      return {defaults,defaultDisabled,rounded,changed,saved,sameNode,synced,values,reset,resetSaved,resetDisabled,hidden,
        syncedKey:OrreryPrefs.synced(key)};
    })()""")
    for row in result['defaults']:
        assert 'C' in row['d'] and 'Q' not in row['d']
        assert row['width'] == '3.4px' and row['vector'] == 'none' and row['bg'] == '1'
    assert all('Q' in row['d'] for row in result['rounded'])
    assert all(row['width'] == '2.4px' and row['vector'] == 'non-scaling-stroke' and row['bg'] == '0.35' for row in result['changed'])
    assert result['sameNode']
    assert result['saved'] == {'shape':'rounded','widthMode':'fixed','width':2.4,'backgroundOpacity':35}
    assert all('C' in row['d'] and row['width']=='3.1px' and row['bg']=='0' for row in result['synced'])
    assert result['values'] == ['curved','fixed','3.1','0']
    assert result['reset'] == result['defaults']
    assert result['resetSaved'] == {'shape':'curved','widthMode':'standard','width':1.5,'backgroundOpacity':100}
    assert result['defaultDisabled'] and result['resetDisabled']
    assert result['hidden'] and result['syncedKey']


def test_selection_moves_synchronously_without_rebuilding_working_nodes(mini_browser):
    _, evaluate = mini_browser
    result = evaluate("""(()=>{
      const selected=()=>SELECTED;
      const before=selected();
      const node=document.querySelector('#orrery [data-agent="Pilot"]');
      const arc=node.querySelector('.orrery-motion-ring');
      focusSession('Helper');
      const after=selected();
      return {before,after,active:OC.activeAgent(),
        sameNode:node===document.querySelector('#orrery [data-agent="Pilot"]'),
        sameArc:arc===node.querySelector('.orrery-motion-ring')};
    })()""".replace('SELECTED', SELECTED))
    assert result == {'before': ['Pilot'], 'after': ['Helper'], 'active': 'Helper',
                      'sameNode': True, 'sameArc': True}


def test_split_uses_the_focused_pane_and_clears_for_a_pending_cell(mini_browser):
    _, evaluate = mini_browser
    assert evaluate("""(()=>{
      const selected=()=>SELECTED;
      replaceSplitSessions(['Pilot','Helper','Watcher']);
      focusSplitSession('Pilot');const first=selected();
      focusSplitSession('Helper');const second=selected();
      focusSplitSession('Watcher');
      return {first,second,pending:selected(),active:OC.activeAgent()};
    })()""".replace('SELECTED', SELECTED)) == {
        'first': ['Pilot'], 'second': ['Helper'], 'pending': [], 'active': None}


def test_removing_the_last_center_pane_clears_selection(mini_browser):
    _, evaluate = mini_browser
    assert evaluate("""(()=>{
      // The current window-popout path removes center panes this way.
      takeSessionOut('Helper');takeSessionOut('Pilot');
      registerPaneWindow('Pilot',{kind:'window',win:null});
      return {selected:SELECTED,active:OC.activeAgent()};
    })()""".replace('SELECTED', SELECTED)) == {'selected': [], 'active': None}


def test_terminal_less_roster_selection_does_not_keep_the_old_ring(mini_browser):
    _, evaluate = mini_browser
    assert evaluate("""(()=>{
      currentAgents.push({name:'Desktop',cmd:'codex-app',category:'agent',running:true});
      jumpToAgent('Desktop');
      return {selected:SELECTED,active:OC.activeAgent(),name:scrName.textContent};
    })()""".replace('SELECTED', SELECTED)) == {
        'selected': [], 'active': None, 'name': 'Desktop'}


def test_roster_refresh_preserves_the_actual_center_selection(mini_browser):
    _, evaluate = mini_browser
    assert evaluate("""(()=>{
      focusSession('Helper');selectAgent('Watcher');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      return {selected:SELECTED,active:OC.activeAgent(),roster:selectedAgent};
    })()""".replace('SELECTED', SELECTED)) == {
        'selected': ['Helper'], 'active': 'Helper', 'roster': 'Watcher'}


def test_separate_window_selection_clears_the_center_ring_and_local_focus_restores_it(mini_browser):
    _, evaluate = mini_browser
    assert evaluate("""(()=>{
      takeSessionOut('Helper');
      registerPaneWindow('Helper',{kind:'window',win:{closed:false,focus(){}}});
      jumpToAgent('Helper');
      const external={selected:SELECTED,active:OC.activeAgent(),roster:selectedAgent,
        visible:document.querySelectorAll('#termstage .termhost.on').length};
      focusSession('Pilot');
      return {external,restored:SELECTED,active:OC.activeAgent()};
    })()""".replace('SELECTED', SELECTED)) == {
        'external': {'selected': [], 'active': None, 'roster': 'Helper', 'visible': 0},
        'restored': ['Pilot'], 'active': 'Pilot'}


def test_focus_and_full_lineage_follow_selection(mini_browser):
    _, evaluate = mini_browser
    assert evaluate("""(()=>{
      setMiniViewMode('network');const network=SELECTED;
      OrreryRail.openPlanetarium();
      const rings=()=>[...document.querySelectorAll('#planetariumOverlay .mini-selection-ring')]
        .map(ring=>ring.parentElement.dataset.agent);
      const planet=rings();
      focusSession('Helper');
      const nextPlanet=rings(),nextNetwork=SELECTED;
      OrreryRail.closePlanetarium();setMiniViewMode('orrery');
      return {network,planet,nextNetwork,nextPlanet,orrery:SELECTED};
    })()""".replace('SELECTED', SELECTED)) == {
        'network': ['Pilot'], 'planet': ['Pilot'], 'nextNetwork': ['Helper'],
        'nextPlanet': ['Helper'], 'orrery': ['Helper']}


def test_lineage_surfaces_match_and_exclude_regular_mail_edges(mini_browser):
    _, evaluate = mini_browser
    result = evaluate("""(()=>{
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{
        id:991,sender:'Pilot',recipients:['Watcher'],subject:'Fixture mail'
      }]}}));
      setMiniViewMode('network');
      const focusMail=Boolean(document.querySelector('#orrery .orrery-mail-edge[data-edge-to=Watcher]'));
      setMiniViewMode('orrery');
      OrreryRail.openFullGraph();
      const read=svg=>({
        nodes:[...svg.querySelectorAll('.lineage-seat [data-agent]')].map(node=>node.dataset.agent),
        edges:[...svg.querySelectorAll('.lineage-edge')].map(edge=>[edge.dataset.parent,edge.dataset.child]),
        height:svg.viewBox.baseVal.height,
        mail:svg.querySelectorAll('.orrery-mail-edge').length
      });
      return {focusMail,mini:read(document.getElementById('orrery')),
        full:read(document.querySelector('#planetariumOverlay .planetarium-svg'))};
    })()""")
    assert result['focusMail']
    assert result['mini'].pop('height') < result['full'].pop('height')
    assert result['mini'] == result['full']
    assert len(result['mini']['nodes']) == 3
    assert len(result['mini']['edges']) == 1
    assert result['mini']['edges'][0] == ['Pilot', 'Helper']
    assert result['mini']['mail'] == 0


def test_mini_lineage_mail_shares_toggle_and_tracks_selection_without_rebuilding(mini_browser):
    _, evaluate = mini_browser
    result = evaluate("""(()=>{
      const button=document.querySelector('.mini-lineage-mail');
      const svg=document.getElementById('orrery');
      const paths=()=>[...svg.querySelectorAll('.lineage-mail-layer .orrery-mail-edge-core')];
      const selected=()=>paths().filter(e=>e.parentNode.classList.contains('is-selected-mail'))
        .map(e=>[e.dataset.a,e.dataset.b].sort());
      const send=(id,sender,recipient)=>document.dispatchEvent(new CustomEvent('oc:mail',{
        detail:{messages:[{id,sender,recipients:[recipient],subject:'Review'}]}}));
      send(901,'Pilot','Helper');
      send(902,'Pilot','Watcher');
      const before=paths().length;
      button.click();
      send(903,'Helper','Watcher');
      const edges=paths(),first=selected();
      const styles=edges.map(e=>{
        const style=getComputedStyle(e);
        return [style.strokeWidth,style.strokeOpacity];
      }).sort();
      focusSession('Helper');
      const next=selected(),same=paths().every((e,i)=>edges[i]===e);
      OrreryRail.openFullGraph();
      const full=document.querySelector('.lineage-mail-toggle');
      const shared=full.getAttribute('aria-pressed');
      full.click();
      OrreryRail.closePlanetarium();
      const after=paths().length;
      setMiniViewMode('network');
      return {before,first,next,styles,same,shared,after,count:edges.length,
        arcs:edges.every(e=>e.getAttribute('d').includes('Q')),
        off:button.getAttribute('aria-pressed'),hidden:!button.getClientRects().length};
    })()""")
    assert result == {
        'before': 0, 'first': [['Pilot', 'Watcher']], 'next': [['Helper', 'Watcher']],
        'styles': [['1.6px', '1'], ['1px', '0.38']], 'same': True, 'shared': 'true',
        'after': 0, 'count': 2, 'arcs': True, 'off': 'false', 'hidden': True,
    }


def test_lineage_delivers_mail_effects_on_both_surfaces(mini_browser):
    _, evaluate = mini_browser
    result = evaluate("""(async()=>{
      const children=Array.from({length:10},(_,i)=>({name:'Leaf '+String(i+1).padStart(2,'0'),
        category:'agent',running:true,provider:'openai',act_state:'wait'}));
      children.forEach(agent=>OC.lineageParent.set(agent.name,'Pilot'));
      currentAgents=[...currentAgents,...children];
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryRail.openFullGraph();
      const graphs=[document.getElementById('orrery'),
        document.querySelector('#planetariumOverlay .planetarium-svg')];
      const hosts=[document.getElementById('miniGraphViewport'),graphs[1].parentElement];
      const effects=graphs.map(()=>({flight:false,ripple:false,arrival:false,readable:false}));
      const subject='【確認依頼】観測データの集計結果と報告書の修正点をまとめました。提出予定日までに添付資料の内容をご確認ください';
      const mail=(id,recipient,subject)=>document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{
        id,sender:'Pilot',recipients:[recipient],subject,body_md:'Other text'
      }]}}));
      mail(992,'Leaf 10','最初の件名');
      setTimeout(()=>mail(993,'Leaf 10',subject),120);
      setTimeout(()=>mail(994,'Leaf 09','隣の受け手への件名'),240);
      const deadline=performance.now()+3000;
      do{
        await new Promise(resolve=>requestAnimationFrame(resolve));
        graphs.forEach((graph,i)=>{
          const result=effects[i];
          result.flight||=Boolean(graph.querySelector('.orrery-comet-flight[transform]'));
          const hit=graph.querySelector('[data-agent="Leaf 10"] .orrery-hit');
          result.ripple||=[...graph.querySelectorAll('.orrery-comet-ripple[cx]')].some(ring=>
            ring.getAttribute('cx')===hit.getAttribute('cx')&&ring.getAttribute('cy')===hit.getAttribute('cy'));
          const host=hosts[i];
          const box=host.querySelector('[data-arrival-for="Leaf 10"]');
          if(!box)return;
          const label=box.querySelector('.orrery-arrival-subject');
          result.arrival||=label.textContent===subject&&box.querySelector('.orrery-arrival-count')?.textContent==='+1';
          const bounds=graph.getBoundingClientRect(),rect=box.getBoundingClientRect();
          const px=parseFloat(getComputedStyle(label).fontSize);
          const name=graph.querySelector('[data-agent="Leaf 10"] .orrery-caption-name').getBoundingClientRect();
          result.readable||=!box.closest('svg')&&Math.abs(px-8.25)<.1&&rect.left>=bounds.left-1&&
            rect.right<=bounds.right+1&&Math.abs(rect.top-name.bottom)<1&&
            getComputedStyle(box).backgroundColor==='rgba(0, 0, 0, 0)';
        });
      }while(performance.now()<deadline&&!effects.every(effect=>Object.values(effect).every(Boolean)));
      return {effects,mailEdges:graphs.map(graph=>graph.querySelectorAll('.orrery-mail-edge').length)};
    })()""")
    assert result == {
        'effects': [{'flight': True, 'ripple': True, 'arrival': True, 'readable': True}] * 2,
        'mailEdges': [0, 0],
    }


@pytest.fixture
def serve_cockpit_assets(monkeypatch):
    original = SimpleHTTPRequestHandler.translate_path
    def translate(handler, path):
        return original(handler, path.replace('/cockpit-assets/', '/assets/', 1))
    monkeypatch.setattr(SimpleHTTPRequestHandler, 'translate_path', translate)


def test_open_code_go_badge_wins_over_native_harness_in_graphs_and_lists(serve_cockpit_assets, mini_browser):
    _, evaluate = mini_browser
    result = evaluate("""(async()=>{
      const names=['Pilot','Helper'];
      liveRosterAgents=currentAgents.map((agent,index)=>index<2?{...agent,provider:'opencode-go',
        program:index?'hermes':'dsh',model:index?'gpt-6-luna':'deepseek-v4.1-flash'}:agent);
      renderRoster();
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryRail.openPlanetarium();
      await new Promise(resolve=>setTimeout(resolve,120));
      const href=(base,name)=>document.querySelector(base+' [data-agent="'+name+'"] .mini-provider-logo')?.getAttribute('href');
      return names.map(name=>[
        href('#orrery',name),href('.planetarium-svg',name),
        tiles.get(name).querySelector('.provider-badge img').getAttribute('src'),
        conversationAvatar(name).querySelector('img.opencode-brand').getAttribute('src'),
      ]);
    })()""")
    assert result == [['cockpit-assets/opencode-go-dark.svg'] * 4] * 2


@pytest.fixture
def pilot_portrait():
    # The shared browser server returns 404 for unstubbed Telemetry routes.
    # Give both avatars a valid response so image-error timing cannot change src.
    return {}, None, {
        '/telemetry/portrait?v=4&name=Pilot&hi=1': ('image/png', (BRIDGE / 'assets/hermes.png').read_bytes()),
    }


def test_mini_node_under_stationary_mouse_waits_for_motion(mini_browser):
    client, evaluate = mini_browser
    evaluate("""Promise.all(document.getElementById('miniGraphViewport').getAnimations()
      .map(animation=>animation.finished))""")
    point = evaluate("""(()=>{
      window.movingNode=document.querySelector('#orrery [data-agent="Pilot"]');
      const b=movingNode.querySelector('.orrery-hit').getBoundingClientRect();
      movingNode.style.translate='0 -500px';
      movingNode.addEventListener('mouseenter',()=>window.nodeEntered=true);
      return {x:Math.round(b.x+b.width/2),y:Math.round(b.y+b.height/2)};
    })()""")
    client.call('Input.dispatchMouseEvent', type='mouseMoved', **point)
    assert evaluate('agentDetail.hidden && !window.nodeEntered')
    evaluate("""movingNode.style.translate='';
      new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))""")
    client.call('Input.dispatchMouseEvent', type='mouseMoved', **point)
    assert evaluate('window.nodeEntered && movingNode.matches(":hover")')
    assert evaluate('agentDetail.hidden')
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=point['x']+1, y=point['y'])
    assert evaluate('detailAnchor===movingNode && !agentDetail.hidden')
    client.call('Input.dispatchMouseEvent', type='mousePressed', button='left', clickCount=1, **point)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', button='left', clickCount=1, **point)
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=8, y=8)
    client.call('Page.bringToFront')
    client.call('Emulation.setFocusEmulationEnabled', enabled=False)
    evaluate("""movingNode.focus();hideAgentDetail(movingNode,true);
      movingNode.addEventListener('focus',()=>window.nodeRefocused=true)""")

    # A CDP tab switch can return before the renderer receives focus or blur.
    def wait_for_focus_change(target, event, condition):
        assert evaluate(f"""new Promise(resolve=>{{
          const ready=()=>({condition});
          if(ready())return resolve(true);
          const timer=setTimeout(()=>resolve(false),3000);
          {target}.addEventListener('{event}',()=>{{
            clearTimeout(timer);
            resolve(ready());
          }},{{once:true}});
        }})"""), condition

    other = client.call('Target.createTarget', url='about:blank')
    try:
        client.call('Target.activateTarget', targetId=other['targetId'])
        wait_for_focus_change('window', 'blur', '!document.hasFocus()')
        client.call('Page.bringToFront')
        wait_for_focus_change('movingNode', 'focus',
                              'document.hasFocus() && window.nodeRefocused && document.activeElement===movingNode')
        assert evaluate('agentDetail.hidden')
    finally:
        client.call('Target.closeTarget', targetId=other['targetId'])


@pytest.mark.parametrize('tour_browser', ['pilot_portrait'], indirect=True)
def test_mini_node_hover_reuses_the_roster_card_permissions_and_portrait(mini_browser):
    client, evaluate = mini_browser
    evaluate("""Promise.all(document.getElementById('miniGraphViewport').getAnimations()
      .map(animation=>animation.finished))""")
    before = evaluate("""(()=>{
      const agent=currentAgentNamed('Pilot');
      Object.assign(agent,{model_id:'fixture-model',harness_kind:'codex',provider:'openai',cwd:'/fixture/release',
        annot:{role:'Release review'},permission_controls:{
          computer_use:{value:'view',can_change:true,action:'restart'},
          browser_use:{value:true,mode:'temporary',options:['off','temporary','personal'],
            can_change:true,action:'restart'}}});
      permissionApi=55;permissionApiCheckedAt=performance.now();
      tileFor(agent);tiles.get('Pilot').dispatchEvent(new MouseEvent('mouseenter'));
      const graph=document.getElementById('miniGraphViewport');
      OrreryRail.zoomMiniIn();
      const node=graph.querySelector('[data-agent="Pilot"]');
      node.scrollIntoView({block:'nearest',inline:'nearest'});
      window.fixtureDetail=agentDetail;
      window.fixtureControls=()=>[...agentDetail.querySelectorAll('[data-browser],[data-computer]')].map(button=>button.outerHTML);
      window.fixturePortrait=root=>[...root.querySelectorAll('.face img,.provider-logo')].map(img=>img.getAttribute('src'));
      const {x,y,width,height}=node.querySelector('.orrery-hit').getBoundingClientRect();
      return {card:agentDetail.innerHTML,graph:graph.getBoundingClientRect().toJSON(),
        controls:fixtureControls(),portrait:fixturePortrait(tiles.get('Pilot').querySelector('.medal')),
        zoomed:graph.querySelector('svg.miniorrery').clientHeight>graph.clientHeight,
        x:x+width/2,y:y+height/2};
    })()""")
    assert before['zoomed']
    for text in ('Pilot', 'fixture-model', 'Codex', 'Release review', '/fixture/release',
                 'data-computer="view"', '>Temp</button>'):
        assert text in before['card']
    assert len(before['portrait']) == 2 and all(before['portrait'])
    assert len(before['controls']) == 6
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=before['x'], y=before['y'])
    after = evaluate("""(()=>{
      const graph=document.getElementById('miniGraphViewport');
      const card=agentDetail.getBoundingClientRect();
      return {same:agentDetail===window.fixtureDetail,visible:!agentDetail.hidden,
        card:agentDetail.innerText,graph:graph.getBoundingClientRect().toJSON(),
        labels:[...agentDetail.querySelectorAll('.agent-detail-dock-label')].map(label=>label.textContent),
        controls:fixtureControls(),portrait:fixturePortrait(agentDetail.querySelector('.agent-detail-dock-portrait')),
        portraitWidth:agentDetail.querySelector('.agent-detail-dock-portrait .medal').getBoundingClientRect().width,
        below:card.top>=graph.getBoundingClientRect().bottom,
        docked:agentDetail.previousElementSibling.id==='mailGraphDivider',
        point:{x:card.left+card.width/2,y:card.top+card.height/2}};
    })()""")
    assert after == {**after, 'same': True, 'visible': True, 'graph': before['graph'], 'below': True,
                     'docked': True, 'controls': before['controls'], 'portrait': before['portrait'], 'portraitWidth': 34,
                     'labels': ['Model', 'Harness', 'Folder', 'Computer', 'Browser']}
    assert all(value in after['card'] for value in ('Pilot', 'fixture-model', 'Codex',
                                                    'Release review', '/fixture/release'))
    client.call('Input.dispatchMouseEvent', type='mouseMoved', **after['point'])
    assert evaluate("""(async()=>{
      await new Promise(resolve=>setTimeout(resolve,200));
      return !agentDetail.hidden&&agentDetail.matches(':hover');
    })()""")
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=500, y=100)
    assert evaluate("""(async()=>{
      await new Promise(resolve=>setTimeout(resolve,200));return agentDetail.hidden;
    })()""")


@pytest.mark.parametrize('rail_width, card_width', [(320, 287), (700, 390)])
def test_mini_node_card_width_is_capped(mini_browser, rail_width, card_width):
    _, evaluate = mini_browser
    card = evaluate("""(()=>{
      mailRail.parentElement.style.setProperty('--mail-width', '%dpx');
      document.querySelector('#orrery [data-agent="Pilot"]').focus();
      return {docked:agentDetail.hasAttribute('data-mini-dock'),
        width:agentDetail.getBoundingClientRect().width};
    })()""" % rail_width)
    assert card == {'docked': True, 'width': card_width}


def test_mini_node_keyboard_opens_shared_permissions_across_redraws(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    assert evaluate("""(async()=>{
      Object.assign(currentAgentNamed('Helper'),{harness_kind:'codex',permission_controls:{
        browser_use:{value:true,mode:'temporary',options:['off','temporary','personal'],
          can_change:true,action:'restart'}}});
      permissionApi=55;permissionApiCheckedAt=performance.now();
      const graph=document.getElementById('orrery');
      const node=()=>graph.querySelector('[data-agent="Helper"]');
      const key=(target,key)=>target.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}));
      const draw=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const first=node();first.focus();
      const shown=!agentDetail.hidden;
      draw();
      const restored=node()===first&&document.activeElement===node();
      key(node(),'F2');
      const opened=document.activeElement.matches('[data-browser="off"]');
      const personal=()=>agentDetail.querySelector('[data-browser="personal"]');
      personal().focus();
      currentAgentNamed('Helper').annot={role:'Release review'};
      draw();
      const button=personal();
      const retained=document.activeElement===button&&detailAnchor===node();
      button.click();
      const permission=permissionConfirm.open&&pendingPermissionChange.agent.name==='Helper'&&
        permissionBrowser.value==='personal'&&[...permissionBrowser.options].map(option=>option.value).join(',')===',off,personal';
      permissionConfirm.querySelector('[value="cancel"]').click();
      await new Promise(resolve=>setTimeout(resolve,0));
      button.focus();key(button,'Escape');
      draw();
      const dismissed=agentDetail.hidden&&document.activeElement===node();
      return {restored,opened,retained,permission,dismissed,shown};
    })()""") == dict(restored=True, opened=True, retained=True, permission=True, dismissed=True, shown=True)


def test_mini_hover_card_follows_the_node_and_card_not_the_graph_background(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    blank = evaluate("""(()=>{
      const viewport=document.getElementById('miniGraphViewport');
      const b=viewport.getBoundingClientRect();
      for(let y=b.top+32;y<b.bottom-4;y+=12){
        for(let x=b.left+12;x<b.right-12;x+=12){
          const hit=document.elementFromPoint(x,y);
          if(viewport.contains(hit)&&!hit.closest('.mini-agent,.orrery-mail-edge,.orrery-expand')){
            return {x,y};
          }
        }
      }
    })()""")
    assert blank
    visible_name = "agentDetail.hidden?null:agentDetail.querySelector('.agent-detail-name').textContent"
    highlight = "document.getElementById('orrery').classList.contains('has-node-edge-highlight')"

    def center(selector, part=None):
        return evaluate(f"""(()=>{{
          const element=document.querySelector({json.dumps(selector)});
          const sample={json.dumps(part)};
          const r=(sample?element.querySelector(sample):element).getBoundingClientRect();
          const x=r.x+r.width/2,y=r.y+r.height/2;
          return element.contains(document.elementFromPoint(x,y))?{{x,y}}:null;
        }})()""")

    def node(name):
        return center(f'#orrery [data-agent="{name}"]', '.orrery-hit')

    def move(point):
        assert point
        client.call('Input.dispatchMouseEvent', type='mouseMoved', **point)

    def name_after_grace():
        return evaluate(f"(async()=>{{await new Promise(resolve=>setTimeout(resolve,220));return {visible_name};}})()")

    move(node('Pilot'))
    assert evaluate(visible_name) == 'Pilot'
    assert evaluate(highlight)
    move(blank)
    assert evaluate(visible_name) == 'Pilot'
    assert name_after_grace() is None
    assert not evaluate(highlight)

    move(node('Pilot'))
    assert evaluate(visible_name) == 'Pilot'
    card = center('#agentDetail')
    move(blank)
    move(card)
    assert evaluate("agentDetail.matches(':hover')"), card
    assert name_after_grace() == 'Pilot'
    move(blank)
    assert name_after_grace() is None

    move(node('Pilot'))
    move(node('Helper'))
    assert name_after_grace() == 'Helper'

    client.call('Input.dispatchMouseEvent', type='mousePressed', button='left', clickCount=1, **node('Helper'))
    assert evaluate("document.activeElement.matches('.mini-agent:not(:focus-visible)')")
    move(blank)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', button='left', clickCount=1, **blank)
    assert name_after_grace() is None
    assert not evaluate(highlight)

    for event in ('keyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=event, key='Tab', code='Tab', windowsVirtualKeyCode=9)
    evaluate("document.querySelector('#orrery [data-agent=Pilot]').focus()")
    move(node('Helper'))
    assert name_after_grace() == 'Pilot'
    move(blank)
    assert name_after_grace() == 'Pilot'
    assert evaluate(highlight)
    evaluate("document.getElementById('mailGraphDivider').focus()")
    assert name_after_grace() is None
    assert not evaluate(highlight)


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('reduced', [False, True])
def test_theme_static_ring_and_working_arc_coexist(mini_browser, theme, reduced):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce' if reduced else 'no-preference'}])
    evaluate('OrreryColorTheme.setPreference(' + json.dumps(theme) + ')')
    _set_mini_appearance(evaluate, {'nodeSize': 100})
    result = evaluate(r"""(async()=>{
      WORKING_SPRITES
      const group=document.querySelector('#orrery [data-agent="Pilot"]');
      const ring=group.querySelector('.mini-selection-ring'),arc=group.querySelector('.orrery-motion-ring');
      if(!ring)return null;
      let animation=null;
      if(REDUCED){
        await waitFor(()=>workingSprites().length===0);
      }else{
        const sprite=await waitFor(()=>workingSprite(arc));
        animation=await waitFor(()=>sprite.getAnimations().find(a=>a.animationName==='orrery-spin'
          &&a.playState==='running'&&a.currentTime!==null));
        const time=animation.currentTime,transform=getComputedStyle(sprite).transform;
        await waitFor(()=>animation.currentTime>time&&getComputedStyle(sprite).transform!==transform);
      }
      const style=getComputedStyle(ring),arcStyle=getComputedStyle(arc);
      return {selected:SELECTED,working:group.classList.contains('is-working'),
        stroke:style.stroke,width:style.strokeWidth,animation:style.animationName,
        animations:ring.getAnimations().length,radius:Number(ring.getAttribute('r')),
        arcRadius:Number(arc.getAttribute('r')),arcWidth:arcStyle.strokeWidth,
        arcAnimation:arcStyle.animationName,arcVisibility:arcStyle.visibility,
        arcDash:arcStyle.strokeDasharray.split(/[\s,]+/).map(parseFloat),
        spriteAnimation:animation?.animationName??null,hit:style.pointerEvents};
    })()""".replace('WORKING_SPRITES', WORKING_SPRITES)
        .replace('REDUCED', json.dumps(reduced)).replace('SELECTED', SELECTED))
    assert result is not None
    assert result == {
        'selected': ['Pilot'], 'working': True,
        'stroke': 'rgb(236, 229, 214)' if theme == 'dark' else 'rgb(172, 117, 0)',
        'width': '0.75px', 'animation': 'none', 'animations': 0, 'radius': 41,
        'arcRadius': 33, 'arcWidth': '1.6px',
        'arcAnimation': 'none', 'arcVisibility': 'visible' if reduced else 'hidden',
        'arcDash': [2, 3] if reduced else [30, 70],
        'spriteAnimation': None if reduced else 'orrery-spin', 'hit': 'none'}
    _reset_mini_appearance(evaluate)


@pytest.mark.parametrize('mode', ['orrery', 'network'])
def test_working_ring_tracks_native_scroll_before_the_scroll_event(mini_browser, mode):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'},
    ])
    result = evaluate("""(async()=>{
      WORKING_SPRITES
      setMiniViewMode(MODE);
      OrreryRail.zoomMiniIn();
      OrreryRail.zoomMiniIn();
      const svg=document.getElementById('orrery'),scroll=svg.parentElement;
      const arc=svg.querySelector('[data-agent="Pilot"] .orrery-motion-ring');
      scroll.scrollTo(0,0);
      const sprite=await waitFor(()=>workingSprite(arc));
      scroll.scrollTo(43,49);
      const pan=[scroll.scrollLeft,scroll.scrollTop];
      const aligned=workingSprite(arc)===sprite;
      await nextFrame();
      return {pan,aligned,alignedAfterFrame:workingSprite(arc)===sprite};
    })()""".replace('WORKING_SPRITES', WORKING_SPRITES).replace('MODE', json.dumps(mode)))
    assert all(offset > 0 for offset in result['pan']), result
    assert result['aligned'] and result['alignedAfterFrame'], result


@pytest.mark.parametrize('mode', ['orrery', 'network'])
def test_working_arcs_keep_turning_through_roster_redraws(mini_browser, mode):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'},
    ])
    result = evaluate("""(async()=>{
      WORKING_SPRITES
      syncPageHidden();
      const names=['Pilot','Helper','Watcher','Scout','Relay','Local'];
      const providers=['anthropic','openai','google','deepseek','strata','local'];
      currentAgents=names.map((name,i)=>({name,provider:providers[i],running:true,act_state:'work'}));
      names.slice(1).forEach(name=>OC.lineageParent.set(name,'Pilot'));
      const redraw=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const arc=name=>document.querySelector('#orrery [data-agent="'+name+'"] .orrery-motion-ring');
      const waitForSprites=()=>waitFor(()=>names.every(name=>workingSprite(arc(name))));
      const sample=name=>{
        const source=arc(name),sprite=workingSprite(source),ring=sprite||source;
        const css=getComputedStyle(ring),matrix=new DOMMatrixReadOnly(css.transform);
        const animation=sprite?.getAnimations().find(a=>a.animationName==='orrery-spin');
        // Ignore real elapsed time spent decoding the image after each simulated redraw.
        const iteration=animation?.currentTime/animation?.effect.getTiming().duration||0;
        return {name:css.animationName,play:css.animationPlayState,opacity:css.opacity,sprite:!!sprite,
          angle:Math.atan2(matrix.b,matrix.a)*180/Math.PI-iteration*36000};
      };
      let time=225;
      Object.defineProperty(performance,'now',{value:()=>time,configurable:true});
      try{
        setMiniViewMode(MODE);
        redraw();
        await waitForSprites();
        const first=names.map(sample);
        time=675;currentAgents[0].decode_tps=256;redraw();
        await waitForSprites();
        const second=names.map(sample);
        document.documentElement.classList.add('page-hidden');
        const paused=sample('Pilot').play;
        document.documentElement.classList.remove('page-hidden');
        const resumed=sample('Pilot').play;
        currentAgents[0].act_state='wait';
        currentAgents[1].running=false;
        redraw();
        await waitFor(()=>workingSprites().length===names.length-2);
        const stopped=names.slice(0,2).map(sample);
        return {network:document.getElementById('orrery').classList.contains('telemetry-network'),
          first,second,paused,resumed,stopped};
      }finally{delete performance.now;}
    })()""".replace('WORKING_SPRITES', WORKING_SPRITES).replace('MODE', json.dumps(mode)))
    assert result['network'] == (mode == 'network')
    for first, second in zip(result['first'], result['second']):
        assert first['sprite'] and second['sprite']
        assert first['name'] == second['name'] == 'orrery-spin'
        assert first['play'] == second['play'] == 'running'
        assert (second['angle'] - first['angle']) % 360 == pytest.approx(450 * .48 / 2800 * 360, abs=4)
    assert result['paused'] == 'paused' and result['resumed'] == 'running'
    assert [(item['name'], item['opacity'], item['sprite']) for item in result['stopped']] == [('none', '0', False)] * 2


def test_attention_glyph_phase_survives_redraw_and_restarts_for_new_attention(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'},
    ])
    result = evaluate("""(()=>{
      syncPageHidden();
      currentAgents[0].act_state='ask';
      currentAgents[1].act_state='question';
      const redraw=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const sample=name=>{
        const text=document.querySelector('#orrery [data-agent="'+name+'"] .orrery-state-glyph text');
        if(!text)return null;
        const timing=text.getAnimations()[0].effect.getTiming();
        return [text.textContent,timing.delay,timing.duration];
      };
      let time=1000;
      Object.defineProperty(performance,'now',{value:()=>time,configurable:true});
      try{
        redraw();
        const first=['Pilot','Helper'].map(sample);
        time+=530;currentAgents[0].annot={role:'Fixture role'};redraw();
        const refreshed=['Pilot','Helper'].map(sample);
        time+=200;
        currentAgents[0].act_state='question';currentAgents[1].act_state='wait';
        redraw();
        const changed=['Pilot','Helper'].map(sample);
        time+=200;currentAgents[1].act_state='question';redraw();
        return {first,refreshed,changed,renewed:['Pilot','Helper'].map(sample)};
      }finally{delete performance.now;}
    })()""")
    assert result == {
        'first': [['!', 0, 1250], ['?', 0, 1600]],
        'refreshed': [['!', -530, 1250], ['?', -530, 1600]],
        'changed': [['?', 0, 1600], None],
        'renewed': [['?', -200, 1600], ['?', 0, 1600]],
    }


@pytest.mark.parametrize('shape', ['chain', 'fan-left', 'fan-right'])
@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_deep_and_wide_layouts_keep_the_whole_selected_ring_visible(mini_browser, shape, theme):
    client, evaluate = mini_browser
    # Settle the layout immediately; this does not change node coordinates.
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    evaluate('OrreryColorTheme.setPreference(' + json.dumps(theme) + ')')
    result = evaluate("""(()=>{
      const shape=SHAPE;
      const names=shape==='chain'?['Pilot','StepTwo','StepThree','StepFour','Helper']:
        ['Pilot','Helper',...Array.from({length:10},(_,i)=>(shape==='fan-left'?'Z':'A')+i)];
      currentAgents=names.map(name=>({name,category:'agent',running:true,
        act_state:'work',provider:'openai',model:'sol'}));
      OC.lineageParent.clear();
      names.slice(1).forEach((name,i)=>OC.lineageParent.set(name,shape==='chain'?names[i]:'Pilot'));
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      focusSession('Helper');
      const svg=document.getElementById('orrery'),ring=svg.querySelector('.mini-selection-ring');
      const matrix=ring.getScreenCTM(),radius=Number(ring.getAttribute('r'))+
        parseFloat(getComputedStyle(ring).strokeWidth)/2;
      const center=new DOMPoint(Number(ring.getAttribute('cx')),Number(ring.getAttribute('cy'))).matrixTransform(matrix);
      const bounds={left:center.x-radius*matrix.a,right:center.x+radius*matrix.a,
        top:center.y-radius*matrix.d,bottom:center.y+radius*matrix.d};
      const rect=e=>{const r=e.getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom};};
      return {bounds,viewport:rect(svg.parentElement),rail:rect(svg.closest('.col')),
        centered:['cx','cy'].every(key=>ring.getAttribute(key)===ring.parentElement.querySelector('.orrery-hit').getAttribute(key)),
        workRadius:Number(ring.parentElement.querySelector('.orrery-motion-ring').getAttribute('r'))};
    })()""".replace('SHAPE', json.dumps(shape)))
    for clip in ['viewport', 'rail']:
        for side in ['left', 'top']:
            assert result['bounds'][side] >= result[clip][side], (shape, theme, clip, result)
        for side in ['right', 'bottom']:
            assert result['bounds'][side] <= result[clip][side], (shape, theme, clip, result)
    assert result['workRadius'] == 33
    assert result['centered']


def test_orrery_model_labels_keep_the_raw_id_instead_of_shortening_it(mini_browser):
    _,evaluate=mini_browser
    result=evaluate("""(()=>{
      currentAgents[0].model='Friendly display';currentAgents[0].model_raw='gpt-fixture-long-model-id';
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryRail.openPlanetarium();
      return {mini:document.querySelector('#orrery [data-agent=Pilot]').getAttribute('aria-label'),
        planet:document.querySelector('.planetarium-svg [data-agent=Pilot]').getAttribute('aria-label')};
    })()""")
    assert 'gpt-fixture-long-model-id' in result['mini'] and 'gpt-fixture-long-model-id' in result['planet']
    assert 'Friendly display' not in str(result)


@pytest.mark.parametrize('mode', ['orrery', 'network'])
def test_graph_captions_fit_dense_layout_and_keep_the_full_name(mini_browser, mode):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    result = evaluate("""(()=>{
      const longName='ASyntheticAgentWithAnEspeciallyLongName';
      const names=['Pilot',longName,...Array.from({length:14},(_,i)=>'FixtureAgent'+i)];
      currentAgents=names.map((name,i)=>({name,category:'agent',running:true,act_state:'work',
        provider:'openai',annot:i===0?{}:{role:'Fixture release review'}}));
      OC.lineageParent.clear();
      names.slice(1).forEach(name=>OC.lineageParent.set(name,'Pilot'));
      setMiniViewMode(MODE);
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryRail.openPlanetarium();
      const overlaps=(a,b)=>a.x<b.x+b.width-.1&&b.x<a.x+a.width-.1&&
        a.y<b.y+b.height-.1&&b.y<a.y+a.height-.1;
      return ['#orrery','.planetarium-svg'].map(selector=>{
        const svg=document.querySelector(selector),view=svg.viewBox.baseVal;
        const nodes=[...svg.querySelectorAll('.orrery-agent')];
        const boxes=nodes.map(node=>({caption:node.querySelector('foreignObject').getBBox(),
          portrait:node.querySelector('.orrery-hit').getBBox()}));
        const long=nodes.find(node=>node.dataset.agent===longName);
        const name=long.querySelector('.orrery-caption-name');
        const bounds=box=>box.x>=view.x&&box.y>=view.y&&box.x+box.width<=view.x+view.width+.1&&
          box.y+box.height<=view.y+view.height+.1;
        return {count:boxes.length,clear:boxes.every(({caption,portrait},i)=>bounds(caption)&&
          caption.y>portrait.y+portrait.height&&boxes.every((other,j)=>i===j||
            (!overlaps(caption,other.caption)&&!overlaps(caption,other.portrait)))),
          ellipsis:getComputedStyle(name).textOverflow==='ellipsis'&&name.scrollWidth>name.clientWidth,
          full:long.getAttribute('aria-label').includes(longName)&&
            (selector==='#orrery'?long.getAttribute('aria-controls')==='agentDetail':
              long.querySelector(':scope > title').textContent.includes(longName)),
          role:long.querySelector('.orrery-caption-role')?.textContent??null,
          noRole:!nodes.find(node=>node.dataset.agent==='Pilot').querySelector('.orrery-caption-role')};
      });
    })()""".replace('MODE', json.dumps(mode)))
    expected = dict(count=16, clear=True, ellipsis=True, full=True, noRole=True)
    assert {key: result[0][key] for key in expected} == expected
    assert result[0]['role'] == 'Fixture release review'
    assert result[1] == dict(expected, role='Fixture release review')


def test_mini_mail_edges_stay_straight_and_clear_portraits_without_masks(mini_browser):
    client, evaluate = mini_browser
    _set_mini_appearance(evaluate, {'nodeSize': 135, 'nameSize': 11, 'roleSize': 100, 'ringGap': 0})
    evaluate("setMiniViewMode('network')")
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    result = evaluate("""(()=>{
      OC.lineageParent.clear();
      currentAgents=['Alpha','Middle','Zulu'].map(name=>({name,provider:'openai'}));
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const messages=['Middle','Zulu'].map(recipient=>({sender:'Alpha',recipient}));
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages}}));
      OrreryRail.openPlanetarium();
      const route=sender=>document.dispatchEvent(new CustomEvent('oc:mail-route',
        {detail:{sender,recipients:[sender==='Alpha'?'Zulu':'Alpha']}}));
      route('Alpha');
      const graphs=['#orrery'].map(selector=>{
        const svg=document.querySelector(selector);
        const portrait=svg.querySelector('[data-agent=Middle] .orrery-hit');
        const x=Number(portrait.getAttribute('cx')),y=Number(portrait.getAttribute('cy'));
        const edge=name=>svg.querySelector('.orrery-comm-edge[data-a=Alpha][data-b='+name+']');
        const clear=edge('Middle').getAttribute('d'),blocked=edge('Zulu');
        const focus=()=>svg.querySelector('.orrery-mail-focus path');
        const length=blocked.getTotalLength();
        const clearance=Math.min(...Array.from({length:101},(_,i)=>{
          const p=blocked.getPointAtLength(length*i/100);
          return Math.hypot(x-p.x,y-p.y);
        }));
        const samples=path=>[.1,.3,.7,.9].map(t=>path.getPointAtLength(t*path.getTotalLength()));
        return {clear:clear.includes(' L '),bent:blocked.getAttribute('d').includes(' Q '),
          maskFree:!blocked.closest('[mask]')&&!focus().closest('[mask]'),
          selectedMatches:focus().getAttribute('d')===blocked.getAttribute('d'),
          clearance,points:samples(blocked),focus,samplePath:samples};
      });
      route('Zulu');
      return graphs.map(({focus,samplePath,points,...rest})=>{
        const reverse=samplePath(focus()).reverse();
        return {...rest,reverseMatches:points.every((p,i)=>Math.hypot(p.x-reverse[i].x,p.y-reverse[i].y)<.05)};
      });
    })()""")
    mini, = result
    # The Lineage full screen keeps no standing Mail lines until asked.
    assert evaluate("document.querySelectorAll('.planetarium-svg .orrery-comm-edge').length") == 0
    for graph in result:
        assert graph['clear'], graph
        assert graph['selectedMatches'] and graph['reverseMatches'], graph
    assert mini['maskFree'] and not mini['bent'] and mini['clearance'] >= 16.9, mini


@pytest.mark.parametrize('scale', [70, 100, 160])
def test_mini_edge_clearance_tracks_node_size_and_preserves_node_clicks(mini_browser, scale):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    result = evaluate("""(()=>{
      setMailPaneWidth(380,mailPaneBounds());
      localStorage.setItem('oc-mini-graph-height','352');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-graph-height']}}));
      OC.lineageParent.clear();OC.lineageParent.set('Helper','Pilot');
      currentAgents=['Pilot','Helper','Watcher'].map(name=>({name,provider:'openai'}));
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      setMiniViewMode('network');
      const input=document.querySelector('#miniGraphAppearance [data-appearance=nodeSize]');
      input.value=SCALE;input.dispatchEvent(new Event('input',{bubbles:true}));
      // Redraw repeatedly, and inspect the actual hit-test result, not just the DOM.
      for(let i=0;i<3;i++)document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const svg=document.getElementById('orrery'),edge=svg.querySelector('.orrery-spawn-edge');
      const nodes=['Pilot','Helper'].map(name=>svg.querySelector('[data-agent='+name+'] .orrery-hit'));
      const center=node=>({x:Number(node.getAttribute('cx')),y:Number(node.getAttribute('cy'))});
      const a=edge.getPointAtLength(0),b=edge.getPointAtLength(edge.getTotalLength());
      const [p,q]=nodes.map(center);
      const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
      window.nodeClicks=[];window.edgeClicks=[];
      document.addEventListener('oc:filter-agent',e=>nodeClicks.push(e.detail.agent));
      document.addEventListener('oc:filter-mail-pair',e=>edgeClicks.push(e.detail));
      const point=new DOMPoint(q.x,q.y).matrixTransform(nodes[1].getScreenCTM());
      return {from:distance(p,a),to:distance(q,b),point:{x:point.x,y:point.y},
        hit:document.elementFromPoint(point.x,point.y)?.closest('.mini-agent')?.dataset.agent,
        samePaths:new Set([...edge.parentElement.querySelectorAll('path')].map(e=>e.getAttribute('d'))).size===1,
        maskFree:!edge.closest('[mask]')&&!svg.querySelector('#mini-edge-cutouts')};
    })()""".replace('SCALE',str(scale)))
    assert result['from'] == pytest.approx(17*scale/100, abs=.02), result
    assert result['to'] == pytest.approx(17*scale/100, abs=.02), result
    assert result['samePaths'] and result['maskFree'] and result['hit'] == 'Helper', result
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent',type=kind,button='left',clickCount=1,**result['point'])
    assert evaluate("nodeClicks.length>0&&nodeClicks.every(name=>name==='Helper')&&edgeClicks.length===0")
    assert evaluate('OC.activeAgent()') == 'Helper'


def test_selected_parent_child_mail_overlays_the_spawn_line(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    result = evaluate("""(()=>{
      const peers=Array.from('ABCDEFGH',letter=>'Peer'+letter);
      OC.lineageParent.clear();
      peers.forEach(name=>OC.lineageParent.set(name,'Pilot'));
      currentAgents=['Pilot',...peers].map(name=>({name,provider:'openai'}));
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      setMiniViewMode('network');
      const show=(sender,recipient)=>document.dispatchEvent(new CustomEvent('oc:mail-route',
        {detail:{sender,recipients:[recipient]}}));
      show('PeerG','Pilot');
      const svg=document.getElementById('orrery');
      const spawn=svg.querySelector('.orrery-spawn-edge[data-parent=Pilot][data-child=PeerG]');
      const path=svg.querySelector('.orrery-mail-focus path');
      return [0,.25,.5,.75,1].every(t=>{
        const a=path.getPointAtLength(t*path.getTotalLength());
        const b=spawn.getPointAtLength((1-t)*spawn.getTotalLength());
        return Math.hypot(a.x-b.x,a.y-b.y)<.1;
      });
    })()""")
    assert result is True


def test_mini_graph_keeps_mail_pairs_by_default_and_can_use_only_recent_links(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    assert evaluate("document.getElementById('miniMailLinks').value") == 'keep'
    retained = evaluate("""(async()=>{
      const settings=document.getElementById('miniMailLinks'),graph=document.getElementById('orrery');
      window.setMailLinks=value=>{settings.value=value;settings.dispatchEvent(new Event('change'));};
      window.mailLinksState=()=>{
        const history=graph.querySelector('.orrery-history-edge[data-a=Pilot][data-b=Watcher]');
        return {watcher:!!graph.querySelector('[data-agent=Watcher]'),
          countWidth:history?getComputedStyle(history.previousElementSibling).strokeWidth:null,
          live:!!graph.querySelector('.orrery-comm-edge[data-a=Pilot][data-b=Watcher]')};
      };
      setMailLinks('recent');
      const fetchOriginal=window.fetch;
      window.fetch=(url,...args)=>url==='/telemetry/graph?days=1'
        ? Promise.resolve(new Response(JSON.stringify({edges:[
            {source:'Pilot',target:'Watcher',kind:'to',count:2,last_ts:1},
            {source:'Watcher',target:'Pilot',kind:'cc',count:3,last_ts:2},
          ]})))
        : fetchOriginal(url,...args);
      setMiniViewMode('network');
      setMiniNetworkDepth(1);
      localStorage.removeItem('oc-mini-mail-links');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-mail-links']}}));
      for(let i=0;i<60&&!mailLinksState().watcher;i++)await new Promise(resolve=>setTimeout(resolve,20));
      return mailLinksState();
    })()""")
    assert retained == {'watcher': True, 'countWidth': '4.58px', 'live': False}
    assert evaluate("setMailLinks('recent');mailLinksState()") == {
        'watcher': False, 'countWidth': None, 'live': False}
    assert evaluate("localStorage.getItem('oc-mini-mail-links')") == 'recent'
    assert evaluate("""document.dispatchEvent(new CustomEvent('oc:mail',
      {detail:{messages:[{sender:'Pilot',recipient:'Watcher',ts:Date.now()}]}}));mailLinksState()""") == {
        'watcher': True, 'countWidth': None, 'live': True}
    assert evaluate("""const realNow=Date.now;Date.now=()=>realNow()+91000;
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      mailLinksState()""") == {'watcher': False, 'countWidth': None, 'live': False}
    assert evaluate("setMailLinks('keep');mailLinksState()") == retained


def test_graph_edge_mouse_and_keyboard_filter_mail_both_ways(mini_browser):
    client, evaluate = mini_browser
    evaluate("setMiniViewMode('network')")
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    point = evaluate("""(async()=>{
      localStorage.setItem('oc-mini-graph-height','352');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-graph-height']}}));
      const settings=document.getElementById('miniMailLinks');
      const setMailLinks=value=>{settings.value=value;settings.dispatchEvent(new Event('change'));};
      setMailLinks('recent');
      const originalFetch=window.fetch;
      window.loadedPairAgents=[];
      const item=(id,sender,recipients,subject)=>({id,sender,recipients,subject,ts:Date.now()/1000-200+id-301,
        thread_id:'shared-thread'});
      const first=item(301,'Helper',['Watcher','Pilot'],'First direction');
      const reverse=item(302,'Watcher',['Helper'],'Reverse direction');
      const unrelated=item(303,'Pilot',['Helper','Watcher'],'Two recipients, different sender');
      const copy=item(304,'Helper',[{name:'Watcher',kind:'cc'},'Pilot'],'Copied to Watcher');
      window.fetch=(url,...args)=>{
        if(url==='/telemetry/graph?days=1')return Promise.resolve(new Response(JSON.stringify({edges:[
          {source:'Helper',target:'Watcher',count:3}
        ]})));
        if(typeof url==='string'&&url.startsWith('/telemetry/mail/recent?limit=100&agent=')){
          const agent=new URL(url,location.href).searchParams.get('agent');
          loadedPairAgents.push(agent);
          return Promise.resolve(new Response(JSON.stringify({messages:agent==='Watcher'?[reverse]:[first,copy]})));
        }
        return originalFetch(url,...args);
      };
      window.edgeMail=messages=>document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages}}));
      edgeMail([first,unrelated,{id:305,sender:'Pilot',recipient:'Watcher',subject:'Recent',ts:Date.now()/1000}]);
      window.edgeChip=()=>document.querySelector('.mail-clear-filter span').textContent;
      window.edgeContents=()=>document.querySelector('#mail .mailcards').textContent;
      const graph=document.getElementById('orrery');
      setMailLinks('keep');
      for(let i=0;i<60&&!graph.querySelector('.orrery-history-edge');i++)await new Promise(r=>setTimeout(r,20));
      const edge=graph.querySelector('.orrery-history-edge');
      const length=edge.getTotalLength();
      const matrix=edge.getScreenCTM();
      for(const t of [.5,.4,.6,.3,.7]){
        const p=edge.getPointAtLength(length*t).matrixTransform(matrix);
        const q=edge.getPointAtLength(length*t+1).matrixTransform(matrix);
        const step=Math.hypot(q.x-p.x,q.y-p.y);
        for(const side of [0,-2,2,-5,5]){
          const x=Math.round(p.x-(q.y-p.y)*side/step),y=Math.round(p.y+(q.x-p.x)*side/step);
          const hit=document.elementFromPoint(x,y);
          if(hit?.parentElement===edge.parentElement&&hit.classList.contains('orrery-mail-edge-hit'))return {x,y};
        }
      }
      return null;
    })()""")
    assert point is not None
    xy = point
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=510, y=75)
    client.call('Input.dispatchMouseEvent', type='mouseMoved', **xy)
    for _ in range(20):
        opacity = evaluate("getComputedStyle(document.querySelector('.orrery-history-edge')).strokeOpacity")
        if opacity == '0.98':
            break
        time.sleep(.025)
    assert opacity == '0.98'
    client.call('Input.dispatchMouseEvent', type='mousePressed', button='left', clickCount=1, **xy)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', button='left', clickCount=1, **xy)
    assert evaluate("edgeChip()") == 'Helper ↔ Watcher'
    assert evaluate("loadedPairAgents.slice().sort()") == ['Helper', 'Watcher']
    contents = evaluate("""(async()=>{
      const complete=()=>['First direction','Reverse direction','Copied to Watcher'].every(s=>edgeContents().includes(s));
      for(let i=0;i<60&&!complete();i++)await new Promise(r=>setTimeout(r,20));
      return edgeContents();
    })()""")
    assert all(subject in contents for subject in ('First direction', 'Reverse direction', 'Copied to Watcher')), contents
    assert 'Two recipients, different sender' not in contents
    evaluate("document.dispatchEvent(new CustomEvent('oc:focus-agent',{detail:{name:'Pilot'}}))")
    assert evaluate("edgeChip()") == 'Helper ↔ Watcher'
    evaluate("document.querySelector('.mail-clear-filter').click()")
    assert evaluate("document.querySelector('.mail-filter-summary').hidden&&edgeContents().includes('Two recipients, different sender')")

    for kind, pair in [('spawn', 'Helper ↔ Pilot'), ('comm', 'Pilot ↔ Watcher')]:
        evaluate(f"""document.querySelector('#orrery .orrery-{kind}-edge').parentElement.focus();
          document.dispatchEvent(new CustomEvent('oc:agents',{{detail:{{agents:currentAgents}}}}))""")
        assert evaluate(f"Boolean(document.activeElement.querySelector('.orrery-{kind}-edge'))")
        client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13)
        client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
        assert evaluate('edgeChip()') == pair


def test_hover_shows_latest_pair_subject_without_filtering_mail(mini_browser):
    client, evaluate = mini_browser
    evaluate("setMiniViewMode('network')")
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    evaluate("document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}))")
    point = evaluate("""(()=>{
      const original=window.fetch;
      const ts=Date.now()/1000-600;
      window.fetch=(url,...args)=>{
        if(typeof url==='string'&&url.startsWith('/telemetry/mail/recent?limit=100&agent=')){
          return Promise.resolve(new Response(JSON.stringify({messages:[
            {id:111,ts,sender:'Pilot',recipient:'Helper',subject:'Earlier'},
            {id:113,ts,sender:'Helper',recipients:['Pilot','Watcher'],subject:'Latest <review>'},
            {id:112,ts,sender:'Pilot',recipient:'Helper',subject:'Still earlier'},
          ]})));
        }
        return original(url,...args);
      };
      const edge=document.querySelector('#orrery .orrery-spawn-edge');
      const hit=edge.parentElement;
      for(const ratio of [.5,.4,.6,.3,.7,.8,.9,.95,.2,.1]){
        const point=edge.getPointAtLength(edge.getTotalLength()*ratio).matrixTransform(edge.getScreenCTM());
        if(document.elementFromPoint(point.x,point.y)?.closest('.orrery-mail-edge')===hit){
          return {x:point.x,y:point.y};
        }
      }
      return null;
    })()""")
    assert point is not None
    client.call('Input.dispatchMouseEvent', type='mouseMoved', **point)
    for _ in range(40):
        subject = evaluate("document.querySelector('#miniEdgeSubject:not([hidden])')?.textContent")
        if subject:
            break
        time.sleep(.025)
    assert subject == 'Latest <review>'
    assert evaluate("!document.querySelector('#miniEdgeSubject').children.length")
    assert evaluate("document.querySelector('.mail-filter-summary').hidden")
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=540, y=80)
    assert evaluate("document.getElementById('miniEdgeSubject').hidden")


def test_hover_and_focus_emphasize_only_incident_mini_edges_and_merge_mail_pairs(mini_browser):
    client, evaluate = mini_browser
    evaluate("setMiniViewMode('network')")
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    point = evaluate("""(async()=>{
      const settings=document.getElementById('miniMailLinks');
      settings.value='recent';settings.dispatchEvent(new Event('change'));
      const originalFetch=window.fetch;
      window.fetch=(url,...args)=>url==='/telemetry/graph?days=1'?
        Promise.resolve(new Response(JSON.stringify({edges:[
          {source:'Pilot',target:'Helper',count:400},{source:'Pilot',target:'Watcher',count:700},
          {source:'Helper',target:'Watcher',count:2}
        ]}))):originalFetch(url,...args);
      settings.value='keep';settings.dispatchEvent(new Event('change'));
      const svg=document.getElementById('orrery');
      for(let i=0;i<60&&!svg.querySelector('.orrery-history-edge');i++)await new Promise(r=>setTimeout(r,20));
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{sender:'Pilot',recipient:'Watcher'}]}}));
      window.edgeHighlight=()=>{
        const edges=[...svg.querySelectorAll('.orrery-mail-edge')];
        return {count:edges.length,incident:edges.filter(el=>el.classList.contains('is-incident')).length,
          active:svg.classList.contains('has-node-edge-highlight'),straight:edges.every(el=>{
            const paths=[...el.querySelectorAll('path')].map(path=>path.getAttribute('d'));
            return paths[0].includes(' L ')&&new Set(paths).size===1;
          }),
          merged:!!svg.querySelector('.orrery-history-edge.mail-live')&&
            !svg.querySelector('.orrery-history-edge[data-a=Helper][data-b=Pilot]'),
          fade:getComputedStyle(edges[0].querySelector('.orrery-mail-edge-core')).transitionDuration};
      };
      const helper=svg.querySelector('[data-agent=Helper] .orrery-hit').getBoundingClientRect();
      return {x:helper.left+helper.width/2,y:helper.top+helper.height/2};
    })()""")
    assert evaluate("""(()=>{
      const graph=document.getElementById('orrery');
      return ['.orrery-spawn-edge','.orrery-history-edge.mail-live'].map(selector=>{
        const edge=graph.querySelector(selector),halo=edge.previousElementSibling;
        return [getComputedStyle(edge).strokeWidth,getComputedStyle(halo).strokeWidth];
      });
    })()""") == [['0.5px', '7px'], ['0.5px', '7px']]
    expected = {'count': 3, 'incident': 2, 'active': True, 'straight': True, 'merged': True, 'fade': '0.16s'}
    client.call('Input.dispatchMouseEvent', type='mouseMoved', **point)
    assert evaluate('edgeHighlight()') == expected
    for _ in range(20):
        floor = evaluate("getComputedStyle(document.querySelector('.orrery-mail-edge:not(.is-incident) .orrery-mail-edge-core')).strokeOpacity")
        if floor == '0.56':
            break
        time.sleep(.025)
    assert floor == '0.56'
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=20, y=100)
    assert not evaluate('edgeHighlight().active')
    evaluate("document.querySelector('#orrery [data-agent=Helper]').focus()")
    assert evaluate('edgeHighlight()') == expected
    evaluate("document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}))")
    assert evaluate('document.activeElement.dataset.agent') == 'Helper'
    assert evaluate('edgeHighlight()') == expected
    evaluate('document.activeElement.blur()')
    assert not evaluate('edgeHighlight().active')


def test_mini_appearance_panel_previews_and_persists_controls_outside_the_graph(mini_browser):
    client, evaluate = mini_browser
    evaluate("setMiniViewMode('network')")
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    evaluate("""(()=>{
      currentAgentNamed('Pilot').annot={role:'Fixture reviewer'};
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      window.graphAppearance=()=>{
        const graph=document.getElementById('orrery'),panel=document.getElementById('miniGraphAppearance');
        const pilot=graph.querySelector('[data-agent=Pilot]'),edge=graph.querySelector('.orrery-mail-edge-core');
        const b=graph.parentElement.getBoundingClientRect(),p=panel.getBoundingClientRect();
        return {open:panel.matches(':popover-open'),outside:!graph.contains(panel),
          core:getComputedStyle(edge).strokeWidth,
          portrait:pilot.querySelector('.mini-portrait-fallback').getBoundingClientRect().width,
          font:getComputedStyle(pilot.querySelector('.orrery-caption-name')).fontSize,
          role:!!pilot.querySelector('.orrery-caption-role')};
      };
      window.changedGraphAppearance=(field,value)=>{
        const input=document.querySelector('#miniGraphAppearance [data-appearance='+field+']');
        if(input.type==='checkbox')input.checked=value;
        else input.value=value;
        input.dispatchEvent(new Event('input',{bubbles:true}));
      };
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
    })()""")
    before = evaluate('graphAppearance()')
    assert before['open'] and before['outside'] and before['role']
    assert before['core'] == '0.5px' and before['font'] == '11px'
    evaluate("""changedGraphAppearance('coreWidth',1.4);changedGraphAppearance('haloWidth',5);
      changedGraphAppearance('haloOpacity',22);changedGraphAppearance('opacityFloor',61);
      changedGraphAppearance('nodeSize',150);changedGraphAppearance('nameSize',12);
      changedGraphAppearance('ringGap',12);changedGraphAppearance('showRoles',false);""")
    after = evaluate('graphAppearance()')
    assert after['open'] and after['outside'] and not after['role']
    assert after['core'] == '1.4px' and after['font'] == '12px' and after['portrait'] > before['portrait']
    expected = {'coreWidth': 1.4, 'haloWidth': 5, 'haloOpacity': 22, 'opacityFloor': 61,
                'nodeSize': 150, 'nameSize': 12, 'roleSize': 90, 'ringGap': 12, 'showRoles': False,
                'workingRingSpeed': 48, 'workingRingOpacity': 90, 'workingRingWidth': 1.6}
    assert evaluate("JSON.parse(localStorage.getItem('oc-mini-appearance-v1'))") == expected
    assert evaluate("OrreryPrefs.synced('oc-mini-appearance-v1')")

    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, x=510, y=72, button='left', clickCount=1)
    assert not evaluate('graphAppearance().open')
    evaluate("OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'))")
    assert evaluate('graphAppearance().open')
    evaluate("OrreryRail.closeMiniAppearance()")
    assert not evaluate('graphAppearance().open')

    evaluate('window.beforeAppearanceReload=true')
    client.call('Page.reload', ignoreCache=True)
    for _ in range(100):
        try:
            if evaluate("!window.beforeAppearanceReload&&Boolean(document.getElementById('miniGraphAppearance'))"):
                break
        except RuntimeError as error:
            if 'Inspected target navigated or closed' not in str(error):
                raise
        time.sleep(.025)
    else:
        pytest.fail('Mini Graph appearance panel did not mount again')
    assert evaluate("JSON.parse(localStorage.getItem('oc-mini-appearance-v1'))") == expected
    assert evaluate("document.querySelector('#miniGraphAppearance [data-appearance=showRoles]').checked") is False
    evaluate("OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'))")
    evaluate("document.querySelector('.mini-appearance-reset').click()")
    assert evaluate("JSON.parse(localStorage.getItem('oc-mini-appearance-v1'))") == {
        'coreWidth': 0.5, 'haloWidth': 7, 'haloOpacity': 26, 'opacityFloor': 56,
        'nodeSize': 95, 'nameSize': 11, 'roleSize': 90, 'ringGap': 0, 'showRoles': True,
        'workingRingSpeed': 48, 'workingRingOpacity': 90, 'workingRingWidth': 1.6}


def test_mini_graph_returns_to_fit_after_agent_selection_changes(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    _set_mini_appearance(evaluate, {
        'haloWidth': 7, 'haloOpacity': 12, 'coreWidth': 1, 'opacityFloor': 50,
        'nodeSize': 100, 'nameSize': 9, 'roleSize': 100, 'ringGap': 4,
    })
    evaluate("""(()=>{
      setMailPaneWidth(380,mailPaneBounds());
      window.setGraphHeight=height=>{
        localStorage.setItem('oc-mini-graph-height',String(height));
        document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-graph-height']}}));
      };
      setGraphHeight(352);
      const names=['Pilot','Helper',...Array.from({length:14},(_,i)=>'Peer'+i)];
      currentAgents=names.map(name=>({name,provider:'openai',annot:{role:'Fixture reviewer'}}));
      OC.lineageParent.clear();
      names.slice(1).forEach(name=>OC.lineageParent.set(name,'Pilot'));
      window.refreshMini=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      refreshMini();
      setMiniViewMode('network');setMiniNetworkDepth(1);focusSession('Helper');
      const svg=document.getElementById('orrery'),scroll=svg.parentElement;
      window.miniFit=()=>{
        const nodes=[...svg.querySelectorAll('.mini-agent')],b=scroll.getBoundingClientRect();
        const visible=nodes.filter(node=>{const r=node.getBoundingClientRect();return r.left>=b.left-.1&&
          r.right<=b.right+.1&&r.top>=b.top-.1&&r.bottom<=b.bottom+.1;});
        const textSize=selector=>parseFloat(getComputedStyle(nodes[0].querySelector(selector)).fontSize)*svg.getScreenCTM().a;
        return {focus:OC.activeAgent(),network:svg.classList.contains('telemetry-network'),count:nodes.length,
          visible:visible.length,name:textSize('.orrery-caption-name'),role:textSize('.orrery-caption-role'),
          scale:svg.clientWidth/scroll.clientWidth,pan:[scroll.scrollLeft,scroll.scrollTop]};
      };
      window.zoomMini=()=>OrreryRail.zoomMiniIn();
      zoomMini();zoomMini();scroll.scrollTop=24;
    })()""")
    zoomed = evaluate('miniFit()')
    assert zoomed['focus'] == 'Helper' and zoomed['scale'] > 1 and zoomed['pan'][1] == 24
    evaluate("focusSession('Helper');refreshMini()")
    assert evaluate('miniFit()') == zoomed

    point = evaluate("""(()=>{
      const hit=document.querySelector('#orrery [data-agent=Pilot] .orrery-hit');
      hit.scrollIntoView({block:'nearest',inline:'nearest'});
      const r=hit.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};
    })()""")
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, button='left', clickCount=1, **point)
    fitted = evaluate('miniFit()')
    assert fitted['focus'] == 'Pilot' and fitted['network'] and fitted['visible'] == fitted['count'] == 16, fitted
    assert fitted['scale'] == 1 and fitted['pan'] == [0, 0], fitted
    assert fitted['name'] >= 9.85 and fitted['role'] >= 8.2, fitted

    resized = evaluate("""(async()=>{
      zoomMini();setGraphHeight(400);
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      return miniFit();
    })()""")
    assert resized['focus'] == 'Pilot' and resized['visible'] == resized['count'] == 16, resized
    assert resized['scale'] == 1 and resized['pan'] == [0, 0], resized

    evaluate("zoomMini();replaceSplitSessions(['Helper','Watcher']);focusSplitSession('Watcher')")
    overview = evaluate('miniFit()')
    assert overview['focus'] is None and not overview['network'], overview
    assert overview['visible'] == overview['count'] == 16, overview
    assert overview['scale'] == 1 and overview['pan'] == [0, 0], overview
    _reset_mini_appearance(evaluate)


@pytest.mark.parametrize('count', [16, 24])
def test_focus_graph_fits_every_agent_then_zooms_and_fits_again_after_resize(mini_browser, count):
    client, evaluate = mini_browser
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    point = evaluate("""(()=>{
      setMailPaneWidth(380,mailPaneBounds());
      window.setGraphHeight=height=>{
        localStorage.setItem('oc-mini-graph-height',String(height));
        document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-graph-height']}}));
      };
      setGraphHeight(352);
      setMiniViewMode('network');
      const svg=document.getElementById('orrery'),scroll=svg.parentElement;
      const names=['Pilot','Helper',...Array.from({length:COUNT-2},(_,i)=>'FixtureAgent'+i)];
      currentAgents=names.map(name=>({name,provider:'openai',annot:{role:'Fixture reviewer'}}));
      names.slice(1).forEach(name=>OC.lineageParent.set(name,'Pilot'));
      window.refreshMini=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      refreshMini();
      window.miniFitStats=()=>{
        const nodes=[...svg.querySelectorAll('.mini-agent')],name=nodes[0].querySelector('.orrery-caption-name');
        const inside=el=>{
          const r=el.getBoundingClientRect(),b=scroll.getBoundingClientRect();
          return r.left>=b.left-.1&&r.right<=b.right+.1&&r.top>=b.top-.1&&r.bottom<=b.bottom+.1;
        };
        return {count:nodes.length,all:nodes.every(inside),nameSize:parseFloat(getComputedStyle(name).fontSize)*svg.getScreenCTM().a,
          completeNames:nodes.every(node=>{
            const label=node.querySelector('.orrery-caption-name');return label.scrollWidth<=label.clientWidth;
          }),roles:svg.querySelectorAll('.orrery-caption-role').length,
          zoom:svg.clientWidth/scroll.clientWidth,pan:[scroll.scrollLeft,scroll.scrollTop],
          scrollbar:getComputedStyle(scroll).scrollbarWidth,
          gutter:[scroll.offsetWidth-scroll.clientWidth,scroll.offsetHeight-scroll.clientHeight],
          overflow:[scroll.scrollWidth-scroll.clientWidth,scroll.scrollHeight-scroll.clientHeight],
          height:scroll.clientHeight};
      };
      const b=scroll.getBoundingClientRect();
      return {x:Math.round(b.left+b.width/2),y:Math.round(b.top+b.height/2)};
    })()""".replace('COUNT', str(count)))
    initial = evaluate('miniFitStats()')
    assert initial['count'] == initial['roles'] == count, initial
    assert initial['completeNames'] and initial['nameSize'] >= 9.85, initial

    def fit_all():
        evaluate("OrreryRail.zoomMiniOut()")
        fitted = evaluate('miniFitStats()')
        assert fitted['zoom'] == 1 and fitted['all'] and fitted['overflow'] == [0, 0], fitted

    fit_all()

    def wheel(delta, modifiers=0):
        client.call('Input.dispatchMouseEvent', type='mouseWheel', deltaX=0, deltaY=delta,
                    modifiers=modifiers, **point)

    def wait_for_stats(predicate):
        # CDP can return before Chromium applies the input.
        deadline = time.monotonic() + 2
        while True:
            stats = evaluate('miniFitStats()')
            if predicate(stats) or time.monotonic() >= deadline:
                return stats
            time.sleep(.03)

    wheel(-160, 2)
    zoomed = wait_for_stats(lambda stats: stats['zoom'] > 1.2)
    assert zoomed['zoom'] > 1.2, zoomed
    assert zoomed['scrollbar'] == 'none' and zoomed['gutter'] == [0, 0], zoomed
    assert min(zoomed['overflow']) > 0
    wheel(70)
    panned = wait_for_stats(lambda stats: stats['pan'][1] > zoomed['pan'][1])
    assert panned['pan'][1] > zoomed['pan'][1] and panned['zoom'] == zoomed['zoom'], panned
    evaluate('refreshMini()')
    assert evaluate('miniFitStats().pan') == panned['pan']
    assert evaluate("""(()=>{
      const scroll=document.querySelector('.mini-graph-scroll');
      scroll.focus();
      return scroll.tabIndex===0&&scroll===document.activeElement;
    })()""")
    for event_type in ('rawKeyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=event_type, key='ArrowRight', code='ArrowRight',
                    windowsVirtualKeyCode=39)
    right = wait_for_stats(lambda stats: stats['pan'][0] > panned['pan'][0])
    assert right['pan'][0] > panned['pan'][0], right
    wheel(1000, 4)
    fitted = wait_for_stats(lambda stats: stats['zoom'] == 1)
    assert fitted['all'] and fitted['zoom'] == 1, fitted
    wheel(-140, 4)
    zoomed = wait_for_stats(lambda stats: stats['zoom'] > 1.2)
    assert zoomed['zoom'] > 1.2, zoomed
    previous = evaluate("document.getElementById('orrery').getAttribute('viewBox')")
    evaluate('setGraphHeight(304)')
    for _ in range(20):
        resized = evaluate('miniFitStats()')
        if evaluate("document.getElementById('orrery').getAttribute('viewBox')") != previous:
            break
        time.sleep(.03)
    assert resized['height'] == 304 and resized['count'] == resized['roles'] == count, resized
    assert resized['completeNames'] and resized['nameSize'] >= 9.85, resized
    fit_all()


def test_zoomed_mini_graph_drags_from_background_without_stealing_node_or_edge_clicks(mini_browser):
    client, evaluate = mini_browser
    evaluate("setMiniViewMode('network')")
    client.call('Emulation.setFocusEmulationEnabled', enabled=True)
    evaluate("""(()=>{
      const viewport=document.getElementById('miniGraphViewport'),scroll=viewport.firstElementChild;
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[
        {sender:'Pilot',recipient:'Watcher'},{sender:'Helper',recipient:'Watcher'},
      ]}}));
      window.panClicks=[];
      for(const kind of ['oc:filter-agent','oc:filter-mail-pair']){
        document.addEventListener(kind,()=>panClicks.push(kind));
      }
      window.dragState=()=>({pan:[scroll.scrollLeft,scroll.scrollTop],
        cursor:getComputedStyle(scroll).cursor,clicks:panClicks.slice()});
      window.dragPoint=selector=>{
        const b=scroll.getBoundingClientRect();
        for(let y=b.top+(selector?8:42);y<b.bottom-8;y+=4){
          for(let x=b.left+(selector?8:50);x<b.right-8;x+=4){
            const hit=document.elementFromPoint(x,y);
            if(scroll.contains(hit)&&(selector?hit.closest(selector):!hit.closest('.mini-agent,.orrery-mail-edge'))){
              return {x,y};
            }
          }
        }
      };
    })()""")

    def drag(selector=None):
        start = evaluate(f'dragPoint({json.dumps(selector)})')
        assert start, selector
        end = evaluate('dragPoint(null)') if selector else {'x': start['x'] - 31, 'y': start['y'] - 25}
        assert end
        client.call('Input.dispatchMouseEvent', type='mousePressed', **start, button='left', buttons=1, clickCount=1)
        client.call('Input.dispatchMouseEvent', type='mouseMoved', **end, button='left', buttons=1)
        moving = evaluate('dragState()')
        client.call('Input.dispatchMouseEvent', type='mouseReleased', **end, button='left', clickCount=1)
        return moving, evaluate('dragState()')

    evaluate("OrreryRail.zoomMiniOut()")
    unzoomed, _ = drag()
    assert unzoomed['pan'] == [0, 0] and unzoomed['cursor'] != 'grabbing'

    evaluate("OrreryRail.zoomMiniIn()")
    before = evaluate('dragState()')
    moving, released = drag()
    assert before['cursor'] == released['cursor'] == 'grab'
    assert moving['cursor'] == 'grabbing' and moving['pan'] == released['pan']
    assert released['pan'] == [before['pan'][0] + 31, before['pan'][1] + 25]
    assert released['clicks'] == []
    for selector in ('.mini-agent', '.orrery-mail-edge'):
        moving, ended = drag(selector)
        assert moving['pan'] == ended['pan'] == released['pan']
        assert moving['cursor'] == 'grab'

    for selector, kind in (('.orrery-mail-edge', 'oc:filter-mail-pair'), ('.mini-agent', 'oc:filter-agent')):
        point = evaluate(f'dragPoint({json.dumps(selector)})')
        client.call('Input.dispatchMouseEvent', type='mousePressed', **point, button='left', clickCount=1)
        client.call('Input.dispatchMouseEvent', type='mouseReleased', **point, button='left', clickCount=1)
        assert kind in evaluate('dragState().clicks')


def test_dense_network_centers_focus_and_puts_frequent_mail_on_the_inner_ring(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    result = evaluate("""(async()=>{
      setMailPaneWidth(380,mailPaneBounds());
      localStorage.setItem('oc-mini-graph-height','352');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-graph-height']}}));
      const settings=document.getElementById('miniMailLinks');
      settings.value='recent';settings.dispatchEvent(new Event('change'));
      const peers=Array.from({length:15},(_,i)=>'Peer'+String(i).padStart(2,'0'));
      currentAgents=['Pilot',...peers].map(name=>({name,provider:'openai'}));
      OC.lineageParent.clear();
      peers.forEach(name=>OC.lineageParent.set(name,'Pilot'));
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const originalFetch=window.fetch;
      window.fetch=(url,...args)=>url==='/telemetry/graph?days=1'?
        Promise.resolve(new Response(JSON.stringify({edges:[{source:'Pilot',target:'Peer14',count:50}]}))):
        originalFetch(url,...args);
      setMiniViewMode('network');
      settings.value='keep';settings.dispatchEvent(new Event('change'));
      const svg=document.getElementById('orrery');
      const hit=name=>svg.querySelector(`[data-agent="${name}"] .orrery-hit`);
      const center=name=>{
        const el=hit(name);
        return [Number(el.getAttribute('cx')),Number(el.getAttribute('cy'))];
      };
      const radius=name=>{
        const [x,y]=center('Pilot');
        const [px,py]=center(name);
        return Math.hypot(px-x,py-y);
      };
      for(let i=0;i<60&&radius('Peer14')>=radius('Peer10');i++)await new Promise(r=>setTimeout(r,20));
      const [x,y]=center('Pilot'),box=svg.viewBox.baseVal;
      const out=()=>OrreryRail.zoomMiniOut(),into=()=>OrreryRail.zoomMiniIn();
      const scale=()=>hit('Pilot').getScreenCTM().a;
      const normal=scale();into();const enlarged=scale();out();
      return {centered:Math.abs(x-box.width/2)<.01&&Math.abs(y-box.height/2)<.01,
        normal,enlarged,restored:scale(),inner:radius('Peer14'),outer:radius('Peer10')};
    })()""")
    assert result['centered'], result
    assert result['inner'] < result['outer'], result
    assert result['enlarged'] > result['normal'] == result['restored'], result


def graph_resize_metrics(evaluate):
    return evaluate("""(()=>{
      const graph=document.getElementById('orrery'),divider=document.getElementById('mailGraphDivider');
      const portrait=graph.querySelector('.orrery-hit');
      return {height:document.getElementById('miniGraphViewport').clientHeight,viewBox:graph.getAttribute('viewBox'),
        portrait:portrait?.getBoundingClientRect().width||0,
        mail:document.getElementById('mail').clientHeight,
        min:Number(divider.getAttribute('aria-valuemin')),max:Number(divider.getAttribute('aria-valuemax')),
        now:Number(divider.getAttribute('aria-valuenow'))};
    })()""")


def test_mail_graph_divider_drag_reflows_the_live_svg_and_double_click_resets(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    before = graph_resize_metrics(evaluate)
    assert before['height'] < 200
    evaluate("setMiniViewMode('network')")
    assert graph_resize_metrics(evaluate)['height'] == 200
    evaluate("setMiniViewMode('orrery')")
    assert graph_resize_metrics(evaluate)['height'] == before['height']
    target = before['height'] + 120
    x, y = evaluate("""(()=>{
      const r=document.getElementById('mailGraphDivider').getBoundingClientRect();
      return [r.x+r.width/2,r.y+r.height/2];
    })()""")
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y,
                button='left', buttons=1, clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y+120, button='left', buttons=1)
    for _ in range(100):
        during = graph_resize_metrics(evaluate)
        if during['height'] == target:
            break
        time.sleep(.025)
    else:
        pytest.fail(f'Graph did not reflow during drag: {before} → {during}')
    assert during['portrait'] >= before['portrait']
    assert during['viewBox'] == before['viewBox']
    assert during['mail'] == before['mail'] - 120
    assert evaluate("localStorage.getItem('oc-mini-graph-height')") is None
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=y+120,
                button='left', clickCount=1)
    assert evaluate("localStorage.getItem('oc-mini-graph-height')") == str(target)
    evaluate("setMiniViewMode('network')")
    assert graph_resize_metrics(evaluate)['height'] == target
    evaluate("setMiniViewMode('orrery')")
    assert graph_resize_metrics(evaluate)['height'] == target
    assert evaluate("document.activeElement.id") == 'mailGraphDivider'
    assert evaluate(SELECTED) == ['Pilot']

    for click_count in (1, 2):
        client.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y+120,
                    button='left', buttons=1, clickCount=click_count)
        client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=y+120,
                    button='left', clickCount=click_count)
    assert graph_resize_metrics(evaluate)['height'] == before['height']
    assert evaluate("localStorage.getItem('oc-mini-graph-height')") is None
    assert evaluate("""(()=>{
      return getComputedStyle(document.getElementById('mailGraphDivider')).display;
    })()""") != 'none'


def test_mail_graph_keyboard_clamps_and_restores_height_after_reload(mini_browser):
    client, evaluate = mini_browser
    client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    evaluate("document.getElementById('mailGraphDivider').focus()")

    def key(name, code, modifiers=0):
        for event in ('keyDown', 'keyUp'):
            client.call('Input.dispatchKeyEvent', type=event, key=name,
                        windowsVirtualKeyCode=code, modifiers=modifiers)

    key('Home', 36)
    smallest = graph_resize_metrics(evaluate)
    assert smallest['height'] == smallest['min'] == smallest['now'] == 120
    key('ArrowDown', 40, modifiers=8)
    assert graph_resize_metrics(evaluate)['height'] == 184
    key('End', 35)
    largest = graph_resize_metrics(evaluate)
    assert largest['height'] == largest['max'] == largest['now'] == 520
    key('ArrowUp', 38)
    assert graph_resize_metrics(evaluate)['height'] == 496
    assert evaluate("localStorage.getItem('oc-mini-graph-height')") == '496'
    evaluate('window.graphResizeBeforeReload=true')
    client.call('Page.reload', ignoreCache=True)
    for _ in range(100):
        try:
            if evaluate("!window.graphResizeBeforeReload&&document.getElementById('miniGraphViewport')?.clientHeight===496"):
                break
        except RuntimeError as error:
            if 'Inspected target navigated or closed' not in str(error):
                raise
        time.sleep(.025)
    else:
        pytest.fail('Saved Mail graph height did not restore')
    assert graph_resize_metrics(evaluate)['height'] == 496
    client.call('Emulation.setDeviceMetricsOverride', width=1600, height=460,
                deviceScaleFactor=1, mobile=False)
    for _ in range(100):
        compact = graph_resize_metrics(evaluate)
        if compact['height'] < 496:
            break
        time.sleep(.025)
    else:
        pytest.fail('Mail graph height did not clamp to the shorter viewport')
    assert compact['height'] == compact['max'] == compact['now']
    assert compact['mail'] >= 140
    assert evaluate("localStorage.getItem('oc-mini-graph-height')") == '496'
    evaluate("setMiniViewMode('network');document.getElementById('mailGraphDivider').focus()")
    key('Enter', 13)
    assert graph_resize_metrics(evaluate)['height'] == min(compact['max'], 200)
    assert evaluate("localStorage.getItem('oc-mini-graph-height')") is None


def test_expanded_graph_hover_card_docks_inside_the_pane(mini_browser):
    _, evaluate = mini_browser
    state = evaluate("""(async()=>{
      tileFor(currentAgentNamed('Pilot'));
      const tile=tiles.get('Pilot');
      tile.dispatchEvent(new MouseEvent('mouseenter',{bubbles:true}));
      await new Promise(resolve=>setTimeout(resolve,180));
      const roster={left:agentDetail.style.left,top:agentDetail.style.top,hidden:agentDetail.hidden};
      OrreryRail.setMiniExpanded(true);
      await new Promise(resolve=>setTimeout(resolve,220));
      document.querySelector('#orrery [data-agent=Pilot]').dispatchEvent(
        new MouseEvent('mouseenter',{bubbles:true}));
      await new Promise(resolve=>setTimeout(resolve,180));
      const card=agentDetail.getBoundingClientRect();
      const pane=document.getElementById('mailRail').getBoundingClientRect();
      return {roster,dock:agentDetail.hasAttribute('data-mini-dock'),
        left:card.left,right:card.right,top:card.top,bottom:card.bottom,
        pane:{left:pane.left,right:pane.right,bottom:pane.bottom}};
    })()""")
    assert state['roster']['left'], state
    assert state['roster']['hidden'] is False, state
    assert state['dock'] is True, state
    assert state['left'] <= state['pane']['left'] + 20, state
    assert state['right'] <= state['pane']['right'] - 10, state
    assert state['bottom'] >= state['pane']['bottom'] - 24, state
    assert state['bottom'] <= state['pane']['bottom'] - 8, state
    evaluate("OrreryRail.setMiniExpanded(false)")
