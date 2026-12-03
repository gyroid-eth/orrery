"""Mini Graph retains a working agent's rotation through SVG rebuilds."""
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def test_mini_phase_survives_rate_changes_and_cleans_up():
    source = (ROOT / 'orrery_view.js').read_text()
    helpers = source.split('function updateMiniRingPhase(', 1)[1].split('function renderMini(', 1)[0]
    script = '''function updateMiniRingPhase(''' + helpers + '''
const phases=new Map();
function group(spin,working=true){
  const properties={'--decode-spin':spin};
  return {classList:{contains:()=>working},style:{getPropertyValue:k=>properties[k],
    setProperty:(k,v)=>properties[k]=v},properties};
}
function draw(name,spin,time,working=true){
  const g=group(spin,working);updateMiniRingPhase(phases,name,g,time);
  return {delay:g.properties['--mini-working-ring-delay'],state:phases.get(name)||null};
}
const out=[];
out.push(draw('A','',1000));             // default 2800ms
out.push(draw('B','4.60s',1000));
out.push(draw('A','0.50s',1700));       // quarter turn, then a new duration
out.push(draw('A','2.80s',1950));       // another half turn at 500ms
out.push(draw('B','4.60s',2150));       // independent quarter turn
out.push(draw('A','2.80s',2050,false)); // stop clears state
out.push(draw('A','2.80s',2100));       // restart begins fresh
pruneMiniRingPhases(phases,new Set(['A']));
process.stdout.write(JSON.stringify({out,remaining:[...phases.keys()]}));
'''
    result = subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True, timeout=10)
    result = json.loads(result.stdout)
    out = result['out']
    assert out[0]['state']['durationMs'] == 2800
    assert float(out[2]['delay'].removesuffix('ms')) == -125
    assert out[2]['state']['phase'] == .25
    assert float(out[3]['delay'].removesuffix('ms')) == -2100
    assert out[3]['state']['phase'] == .75
    assert out[4]['state']['phase'] == .25
    assert out[5]['state'] is None
    assert out[6]['state']['phase'] == 0
    assert result['remaining'] == ['A']


def test_graph_uses_unmeasured_fallback_and_per_node_delay():
    css = (ROOT / 'orrery_view.css').read_text()
    source = (ROOT / 'orrery_view.js').read_text()
    assert 'animation-duration:var(--decode-spin,2.8s)' in css
    assert "miniSvg.style.setProperty('--mini-working-ring-delay'" not in source
    assert "group.style.setProperty('--mini-working-ring-delay'" in source
