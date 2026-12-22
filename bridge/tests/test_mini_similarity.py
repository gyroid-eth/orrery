"""Mini graph similarity with synthetic data and a legacy core."""
import json
import subprocess
import sys
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))
import orrery_backend as backend  # noqa: E402


def test_similarity_proxy():
    assert "similarity" in backend.PROXY_ROUTES["/telemetry/graph"][1]
    response = {"nodes": [{"name": "A"}, {"name": "B", "program": backend.SELFTEST_PROGRAM}],
                "similarity": {"eligible": ["A", "B", "C@east"],
                               "pairs": [["A", "B", .3], ["A", "C@east", .2]]}}
    filtered = json.loads(backend.hide_selftest_nodes(json.dumps(response).encode()))
    assert filtered["similarity"] == {"eligible": ["A", "C@east"], "pairs": [["A", "C@east", .2]]}


def test_settings_and_late_drag_response():
    source = (BRIDGE / "orrery_view.js").read_text()

    def function(name):
        start = source.index("function " + name + "(")
        return source[start:source.index("\n}", start) + 2]

    subprocess.run(["node", "-e", function("panelPhysicsParameters") + "\n" +
                    function("refreshMiniSimilarity") + r"""
const assert=require('node:assert/strict'),OC={telemetryPhysicsParameters:()=>[]};
const window={OrreryNetworkCore:{}},replay=null,miniMode='telemetry';
assert.deepEqual(panelPhysicsParameters(),[]);
let calls=0,shows=0;
const fetch=async path=>{
  calls++;assert.equal(path,"/telemetry/graph?days=1&similarity=only");
  return {ok:true,json:async()=>({similarity:{pairs:[]}})};
};
window.OrreryNetworkCore.workSimilarity=()=>({
  refresh:async(load,done)=>{await load();done()},
  highlight:()=>{shows++}
});
assert.deepEqual(panelPhysicsParameters().map(p=>p.default),[0,0,.1]);
const drag={moved:true,name:'A'},telemetrySim={params:{SIM:0},mounted:true,drag};
refreshMiniSimilarity(drag);
telemetrySim.drag=null;
setImmediate(()=>{assert.equal(calls,1);assert.equal(shows,0)});
"""], check=True)
