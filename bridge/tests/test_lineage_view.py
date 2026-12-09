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


def test_browser_lineage_screen_across_machines(browser_harness):
    cdp, base_url = browser_harness
    cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=820, deviceScaleFactor=1, mobile=False)
    _navigate_and_ready(cdp, f"{base_url}/cockpit.html")
    result = cdp.eval(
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
          window.OrreryPeerFixture.setLiveSnapshot({
            synthetic: false,
            machines: [machine('inst-mac', 'Mac', true, '#f2b65a'), machine('inst-wsl', 'WSL', false, '#68b6d6')],
            agents: [
              agent('inst-mac', '1', 'Lead', true, {}),
              agent('inst-mac', '2', 'Check', true, { parent_party: { name: 'Port', machine_id: 'inst-wsl' } }),
              agent('inst-wsl', '3', 'Port', false, { parent_agent: 'Lead@mac',
                parent_party: { name: 'Lead', machine_id: 'inst-mac' } }),
            ],
            messages: [],
          });
          window.OrreryPeerFixture.setEnabled(true);
          document.dispatchEvent(new CustomEvent('oc:mini-view', { detail: { mode: 'orrery', depth: 2 } }));
          document.dispatchEvent(new CustomEvent('oc:agents', { detail: { agents: live } }));
          document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
            { id: 1, sender: 'Lead', recipients: ['Check'], subject: 'Status', ts: Date.now() / 1000 },
          ] } }));
          window.OrreryRail.openPlanetarium();
          await frame();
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
          const buttons = [...screen.querySelectorAll('.planetarium-head button')].map(b => b.title);
          const name = [toggle.title, toggle.getAttribute('aria-label'), toggle.textContent.trim()];
          toggle.click();
          await frame();
          const mailOn = read().mail;
          window.OrreryRail.closePlanetarium();
          window.OrreryPeerFixture.setEnabled(false);
          return { first, name, mailOn, buttons };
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
    assert result["buttons"] == ["Show Mail lines"]
