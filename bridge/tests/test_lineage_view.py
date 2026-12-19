"""Lineage: one parent/child tree even when a family crosses machines."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test_peer_graph import _navigate_and_ready, browser_harness  # noqa: F401

BRIDGE = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")

# A WSL child of a Mac agent that has its own child back on the Mac.
CROSS_FAMILY = """
const machines=[{id:'m',labels:['mac','Mac']},{id:'w',labels:['wsl','WSL']}];
const agent=(name,machine,address,party)=>({key:machine+':'+name,name,machine,address,party});
const agents=[
  agent('Lead','m',''),
  agent('Port','w','Lead@mac'),
  agent('Check','m','Port@wsl'),
  agent('Bot','m',''),
];
"""


def run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    source = f"const L=require({json.dumps(str(BRIDGE / 'lineage_view.js'))});\n"
    result = subprocess.run([NODE, "-e", source + script], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_lineage_appearance_defaults_and_normalization():
    data = run_node("""
    console.log(JSON.stringify({
      defaults:L.normalizeAppearance(null),
      valid:L.normalizeAppearance({shape:'rounded',widthMode:'fixed',width:2.34,backgroundOpacity:42.7}),
      invalid:L.normalizeAppearance({shape:'unknown',width:-7,backgroundOpacity:999}),
      malformed:L.normalizeAppearance({width:'4',backgroundOpacity:null}),
      explicitStandard:L.normalizeAppearance({widthMode:'standard',width:2.8}),
    }));
    """)
    defaults = {'shape': 'curved', 'widthMode': 'standard', 'width': 1.5, 'backgroundOpacity': 100}
    assert data['defaults'] == data['malformed'] == defaults
    assert data['valid'] == {'shape': 'rounded', 'widthMode': 'fixed', 'width': 2.3, 'backgroundOpacity': 43}
    assert data['invalid'] == {'shape': 'curved', 'widthMode': 'standard', 'width': .5, 'backgroundOpacity': 100}
    assert data['explicitStandard'] == {**defaults, 'width': 2.8}


def test_lineage_link_shapes_keep_the_same_endpoints_and_orthogonal_branch():
    data = run_node("""
    const a={x:100,y:20},b={x:40,y:206},c={x:160,y:206};
    console.log(JSON.stringify({
      defaultPath:L.linkPath(a,b),left:L.linkPath(a,b,'orthogonal'),right:L.linkPath(a,c,'orthogonal'),
      rounded:L.linkPath(a,b,'rounded'),curved:L.linkPath(a,b,'curved'),
      vertical:L.linkPath(a,{x:100,y:206},'orthogonal'),
    }));
    """)
    assert data['left'] == 'M100,100 L100,135 L40,135 L40,170'
    assert data['right'] == 'M100,100 L100,135 L160,135 L160,170'
    assert data['rounded'] == 'M100,100 L100,123 Q100,135 88,135 L52,135 Q40,135 40,147 L40,170'
    assert data['curved'] == data['defaultPath'] == 'M100,100 C100,135 40,135 40,170'
    assert data['vertical'] == 'M100,100 L100,170'


def test_mini_mail_selection_uses_party_keys_and_clears_without_a_pane():
    source = (BRIDGE / "orrery_view.js").read_text()
    start = source.index("function syncLineageMailSelection(")
    end = source.index("\n}", start) + 2
    assert run_node(source[start:end] + """
    const edges=['local:Lead','remote:Lead','Lead'].map(edgeFromKey=>({
      dataset:{edgeFromKey,edgeToKey:'Other'},
      classList:{toggle(name,value){this.selected=value;}},
    }));
    const target={querySelectorAll:()=>edges};
    const read=group=>{
      syncLineageMailSelection(target,group);
      return edges.map(edge=>edge.classList.selected);
    };
    console.log(JSON.stringify([
      read({dataset:{agent:'Lead',partyKey:'remote:Lead'}}),
      read({dataset:{agent:'Lead'}}),read(null),
    ]));
    """) == [[False, True, False], [False, False, True], [False, False, False]]


def test_family_across_machines_is_one_tree_with_children_below():
    data = run_node(CROSS_FAMILY + """
    const parents=L.resolveParents(agents,machines,{addressOf:a=>a.address,partyOf:a=>a.party});
    const plan=L.layout(agents.map(a=>a.key),parents);
    console.log(JSON.stringify({
      parents:[...parents],roots:plan.roots,loners:plan.loners,
      y:Object.fromEntries([...plan.positions].map(([k,p])=>[k,p.y])),
    }));
    """)
    assert data["parents"] == [["w:Port", "m:Lead"], ["m:Check", "w:Port"]]
    assert data["roots"] == ["m:Lead"]
    assert data["loners"] == ["m:Bot"]
    y = data["y"]
    assert y["m:Lead"] < y["w:Port"] < y["m:Check"] < y["m:Bot"]


def test_resolved_party_wins_and_unknown_parents_draw_nothing():
    data = run_node(CROSS_FAMILY + """
    const rows=[
      agent('Lead','m',''),
      agent('Lead','w',''),
      // Telemetry's resolved party decides which same-named agent it was.
      agent('Child','m','Lead',{name:'Lead',machine_id:'w'}),
      agent('Offscreen','m','Lead',{name:'Lead',machine_id:'gone'}),
      agent('Elsewhere','m','Lead@nowhere'),
      agent('Gone','m','Missing@wsl'),
      agent('Loop','m','Back'),
      agent('Back','m','Loop'),
    ];
    const parents=L.resolveParents(rows,machines,{addressOf:a=>a.address,partyOf:a=>a.party});
    console.log(JSON.stringify([...parents]));
    """)
    assert data == [["m:Child", "w:Lead"], ["m:Loop", "m:Back"]]


def test_layout_keeps_agents_apart_and_wraps_many_families():
    data = run_node("""
    const keys=[],parents=new Map();
    for(let f=0;f<6;f++){
      keys.push('root'+f);
      for(let c=0;c<3;c++){keys.push(f+'-'+c);parents.set(f+'-'+c,'root'+f);}
    }
    for(let i=0;i<14;i++)keys.push('lone'+i);
    const plan=L.layout(keys,parents);
    console.log(JSON.stringify({width:plan.width,height:plan.height,
      spots:[...plan.positions.values()]}));
    """)
    spots = data["spots"]
    for i, a in enumerate(spots):
        assert 0 < a["x"] < data["width"] and 0 < a["y"] < data["height"]
        for b in spots[i + 1:]:
            assert abs(a["x"] - b["x"]) >= 130 or abs(a["y"] - b["y"]) >= 100
    assert data["width"] <= 1600


def test_compact_layout_preserves_tree_spacing():
    data = run_node("""
    const children=Array.from({length:10},(_,i)=>'leaf'+i);
    const keys=['root','second','sapling',...children,'solo1','solo2','solo3','solo4'];
    const parents=new Map([...children.map(key=>[key,'root']),['sapling','second']]);
    const read=plan=>({width:plan.width,height:plan.height,divider:plan.dividerY,
      y:Object.fromEntries([...plan.positions].map(([key,spot])=>[key,spot.y])),
      x:Object.fromEntries([...plan.positions].map(([key,spot])=>[key,spot.x]))});
    console.log(JSON.stringify({full:read(L.layout(keys,parents)),
      compact:read(L.layout(keys,parents,{compact:true,slot:104}))}));
    """)
    full, compact = data["full"], data["compact"]
    assert full["height"] == 878
    assert compact["height"] < full["height"]
    full_y, compact_y = full["y"], compact["y"]
    assert compact["width"] < full["width"]
    assert [compact["x"][f"leaf{i}"] - compact["x"]["leaf0"] for i in range(10)] == [104 * i for i in range(10)]
    assert compact["x"]["root"] == compact["width"] / 2
    assert {compact_y[f"leaf{i}"] for i in range(10)} == {compact_y["root"] + 186}
    assert compact_y["sapling"] - compact_y["second"] == full_y["sapling"] - full_y["second"] == 186
    assert compact_y["second"] - compact_y["leaf0"] == full_y["second"] - full_y["leaf0"]
    assert compact_y["root"] < full_y["root"]
    assert 0 < compact["divider"] - compact_y["sapling"] < full["divider"] - full_y["sapling"]
    assert compact["divider"] < compact_y["solo1"]
    assert 88 <= compact["height"] - compact_y["solo1"] < full["height"] - full_y["solo1"]


def test_agents_without_a_family_sit_far_enough_apart_for_their_captions():
    # A loner's caption box is 164 wide before the loner scale (measured on the
    # Lineage full screen); neighbours closer than that overlapped by ~3px.
    data = run_node("""
    const keys=[];
    for(let i=0;i<9;i++)keys.push('lone'+i);
    const plan=L.layout(keys,new Map());
    console.log(JSON.stringify({scale:[...plan.positions.values()][0].scale,
      spots:[...plan.positions.values()].map(p=>({x:p.x,y:p.y,loner:p.loner}))}));
    """)
    caption = 164 * data["scale"]
    row = [spot["x"] for spot in data["spots"] if spot["y"] == data["spots"][0]["y"]]
    assert len(row) >= 3 and all(spot["loner"] for spot in data["spots"])
    gaps = [b - a for a, b in zip(row, row[1:])]
    assert min(gaps) >= caption + 4, (min(gaps), caption)


@pytest.fixture
def lineage_screen(browser_harness):
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")
    cdp.eval(
        """(async () => {
          const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          // The static test server has no Telemetry: keep the cockpit's own
          // snapshot poll from clearing the one this test supplies.
          const realFetch = window.fetch;
          window.fetch = (url, init) => String(url).includes('peer-snapshot')
            ? new Promise(() => {}) : realFetch(url, init);
          await new Promise(r => setTimeout(r, 500));
          const machine = (id, name, isLocal, color) => ({
            id, mail_instance_id: id, peer_id: name.toLowerCase(), name, slug: name.toLowerCase(),
            color, isLocal, shareable: true, tone_token: isLocal ? 'local' : 'peer-a',
          });
          const agent = (id, aid, name, isLocal, extra) => ({
            name, machine_id: id, mail_instance_id: id, agent_id: aid, party_key: `v1:${id}:${aid}`,
            party: { v: 1, mail_instance_id: id, agent_id: aid }, isLocal, shareable: true,
            synthetic: false, running: true, act_state: 'wait', provider: 'anthropic',
            model: 'claude-opus-5-5', program: 'claude-code', ...extra,
          });
          const live = [
            { name: 'Lead', running: true, provider: 'anthropic', program: 'claude-code' },
            { name: 'Check', running: true, provider: 'anthropic', program: 'claude-code',
              parent_agent: 'Port@wsl', parent_state: 'child' },
          ];
          const snapshot = {
            synthetic: false,
            machines: [machine('inst-mac', 'Mac', true, '#f2b65a'), machine('inst-wsl', 'WSL', false, '#68b6d6')],
            agents: [
              agent('inst-mac', '1', 'Lead', true, {}),
              agent('inst-mac', '2', 'Check', true, { parent_party: { name: 'Port', machine_id: 'inst-wsl' } }),
              agent('inst-wsl', '3', 'Port', false, { parent_agent: 'Lead@mac',
                parent_party: { name: 'Lead', machine_id: 'inst-mac' } }),
            ],
            messages: [],
          };
          window.lineageTest = { live, snapshot, agent, frame };
          window.OrreryPeerFixture.setLiveSnapshot(snapshot);
          window.OrreryPeerFixture.setEnabled(true);
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'orrery', depth: 2 } }));
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
          window.OrreryRail.openPlanetarium();
          await frame();
        })()"""
    )
    yield cdp
    cdp.eval("window.OrreryRail.closePlanetarium(); window.OrreryPeerFixture.setEnabled(false)")


def test_browser_lineage_screen_across_machines(lineage_screen):
    result = lineage_screen.eval(
        """(() => {
          const screen = document.getElementById('planetariumOverlay');
          const toggle = screen.querySelector('.lineage-mail-toggle');
          const read = () => ({
            title: screen.querySelector('.planetarium-title').textContent,
            links: [...screen.querySelectorAll('.lineage-edge')]
              .map(e => `${e.dataset.parent}>${e.dataset.child}:${e.dataset.crossMachine}`).sort(),
            clouds: [...new Set([...screen.querySelectorAll('.lineage-cloud circle')]
              .map(e => e.getAttribute('fill')))].sort(),
            providers: screen.querySelectorAll('g[data-agent] .mini-provider-badge').length,
            legend: [...screen.querySelectorAll('.lineage-legend > span')].map(e => e.textContent),
            mail: screen.querySelectorAll('.lineage-mail-layer .orrery-mail-edge').length,
          });
          const first = read();
          const name = [toggle.title, toggle.getAttribute('aria-label'), toggle.textContent.trim()];
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
            { id: 1, sender: 'Lead', recipients: ['Check'], subject: 'Status', ts: Date.now() / 1000 },
          ] } }));
          toggle.click();
          return { first, name, mailOn: read().mail };
        })()"""
    )
    assert result["first"] == {
        "title": "Lineage",
        "links": ["Lead>Port:1", "Port>Check:1"],
        "clouds": ["#68b6d6", "#f2b65a"],
        "providers": 3,
        "legend": ["Mac", "WSL"],
        "mail": 0,
    }
    assert result["name"] == ["Show Mail lines", "Show Mail lines", ""]
    assert result["mailOn"] == 1


def test_browser_lineage_uses_local_agent_parent_resolution(lineage_screen):
    links = lineage_screen.eval(
        """(() => {
          const { live, snapshot, agent } = window.lineageTest;
          const localPort = agent('inst-mac', '4', 'Port', true, {});
          snapshot.machines[1].mail_instance_id = 'mail-wsl';
          const check = snapshot.agents.find(a => a.name === 'Check');
          check.parent_party = { name: 'Port', machine_id: 'inst-mac' };
          const lead = snapshot.agents.find(a => a.name === 'Lead');
          lead.parent_party = { name: 'Port', machine_id: 'inst-mac' };
          snapshot.agents.push(localPort);
          window.OrreryPeerFixture.setLiveSnapshot(snapshot);
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: [
            { ...live[0], parent_state: 'top', parent_agent: 'Port', parent_party: lead.parent_party },
            { ...live[1], parent_agent: 'Port', parent_party: { name: 'Port', machine_id: 'mail-wsl' } },
            localPort,
          ] } }));
          return [...document.querySelectorAll('#planetariumOverlay .lineage-edge')]
            .map(e => `${e.dataset.parent}>${e.dataset.child}:${e.dataset.crossMachine}`).sort();
        })()"""
    )
    assert links == ["Lead>Port:1", "Port>Check:1"]


def test_browser_lineage_keeps_focus_during_activity_and_mail_updates(lineage_screen):
    result = lineage_screen.eval(
        """(() => {
          const { live, snapshot } = window.lineageTest;
          const node = () => document.querySelector('#planetariumOverlay [data-agent="Check"]');
          // The context tooltip still rounds to the same percentage on the next poll.
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live.map(a => ({
            ...a, last_activity: Date.now(), ctx_used: 84, ctx_window: 200000,
          })) } }));
          const focused = node();
          focused.focus();
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live.map(a => ({
            ...a, last_activity: Date.now() + 1, ctx_used: 84.1, ctx_window: 200000,
          })) } }));
          const activity = node() === focused && document.activeElement === focused;
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
            { id: 2, sender: 'Lead', recipients: ['Check'], subject: 'Update', ts: Date.now() / 1000 },
          ] } }));
          const localMail = node() === focused && document.activeElement === focused;
          snapshot.messages.push({
            id: 'peer-update', shareable: true, delivery_state: 'delivered',
            sender_party: snapshot.agents[2], recipients: [snapshot.agents[1]],
          });
          window.OrreryPeerFixture.setLiveSnapshot(snapshot);
          const peerMail = node() === focused && document.activeElement === focused;
          return { activity, localMail, peerMail, tooltip: node().querySelector('title').textContent };
        })()"""
    )
    assert result["activity"] and result["localMail"] and result["peerMail"]
    assert "ctx 84%" in result["tooltip"]


def test_browser_lineage_close_button_supports_keyboard_and_click(lineage_screen):
    cdp = lineage_screen
    cdp.eval("window.OrreryRail.closePlanetarium(); document.getElementById('gooAnchor').focus();"
             "window.OrreryRail.openPlanetarium(); window.lineageTest.frame()")
    button = '#planetariumOverlay button[aria-label="Close Lineage"]'
    markup = cdp.eval(f"document.querySelector({json.dumps(button)})?.innerHTML")
    assert markup == cdp.eval("OrreryIcons.markup('close')")
    cdp.call("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", modifiers=8, windowsVirtualKeyCode=9)
    cdp.call("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", modifiers=8, windowsVirtualKeyCode=9)
    assert cdp.eval("document.activeElement.matches('.lineage-mail-toggle')")
    cdp.call("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9)
    cdp.call("Input.dispatchKeyEvent", type="keyUp", key="Tab", code="Tab", windowsVirtualKeyCode=9)
    assert cdp.eval(f"document.activeElement.matches({json.dumps(button)})")
    cdp.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", text="\r", windowsVirtualKeyCode=13)
    cdp.call("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
    assert cdp.eval("!OrreryRail.planetariumOpen() && document.activeElement.id === 'gooAnchor'")
    cdp.call("Emulation.setDeviceMetricsOverride", width=390, height=820, deviceScaleFactor=1, mobile=True)
    cdp.eval("OrreryRail.openPlanetarium(); window.lineageTest.frame()")
    point = cdp.eval(f"""(() => {{
      const rect = document.querySelector({json.dumps(button)}).getBoundingClientRect();
      return {{ x: Math.round(rect.x + rect.width / 2), y: Math.round(rect.y + rect.height / 2) }};
    }})()""")
    cdp.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=[point])
    cdp.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
    cdp.eval("window.lineageTest.frame()")
    assert cdp.eval("!OrreryRail.planetariumOpen()")


@pytest.mark.parametrize("existing_peer", [True, False])
def test_browser_lineage_animates_first_delivery_to_new_agent(lineage_screen, existing_peer):
    if not existing_peer:
        lineage_screen.eval("""(() => {
          const { snapshot } = window.lineageTest;
          OrreryPeerFixture.setLiveSnapshot({
            ...snapshot, machines: snapshot.machines.filter(m => m.isLocal),
            agents: snapshot.agents.filter(a => a.isLocal),
          });
        })()""")
    arrival = lineage_screen.eval(
        """(() => {
          const { snapshot, agent } = window.lineageTest;
          const newcomer = agent('inst-wsl', '4', 'Newcomer', false, {});
          snapshot.agents.push(newcomer);
          snapshot.messages.push({
            id: 'first-delivery', subject: 'New arrival', shareable: true, delivery_state: 'delivered',
            sender_party: snapshot.agents[0], recipients: [newcomer],
          });
          const flightFrames=[];
          const raf=window.requestAnimationFrame;
          window.requestAnimationFrame=callback=>{
            if(callback.name==='animateFlight'){flightFrames.push(callback);return 0;}
            return raf(callback);
          };
          try{
            OrreryPeerFixture.setLiveSnapshot(snapshot);
            flightFrames.splice(0).forEach(callback=>callback(10000));
            flightFrames.splice(0).forEach(callback=>callback(11700));
            return document.querySelector('#planetariumOverlay .graph-arrival-caption')?.textContent;
          }finally{window.requestAnimationFrame=raf;}
        })()"""
    )
    assert arrival == "New arrival"
