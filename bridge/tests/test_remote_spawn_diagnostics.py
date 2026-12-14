"""Remote launch errors remain distinct without exposing backend error text."""
import json
import subprocess
from pathlib import Path


def test_remote_spawn_catalog_problem():
    html = (Path(__file__).resolve().parents[1] / 'cockpit.html').read_text()
    code = html.split('function remoteSpawnCatalogProblem(', 1)[1].split('async function loadRemoteSpawnCatalog(', 1)[0]
    script = 'function remoteSpawnCatalogProblem(' + code + """
    const errors = ['mobile_relay_unavailable','launch_disabled','peer_relay_unavailable',
      'dashboard_unavailable','launch_unavailable','request_denied','private detail'];
    const problems=errors.map(error=>remoteSpawnCatalogProblem({ok:false,status:503},{error}));
    const catalogs=[null,{models:[],directories:[]},{models:[{}],directories:[]},
      {models:[{}],directories:[{}]}];
    console.log(JSON.stringify([...problems,...catalogs.map(data=>remoteSpawnCatalogProblem({ok:true},data))]));
    """
    got = json.loads(subprocess.check_output(['node', '-e', script], text=True))
    assert 'relay is not configured or running' in got[0]
    assert 'disabled' in got[1]
    assert 'peer relay' in got[2]
    assert 'dashboard' in got[3]
    assert 'Cockpit backend' in got[4]
    assert 'denied' in got[5]
    assert 'HTTP 503' in got[6] and 'private detail' not in got[6]
    assert 'Invalid remote launch catalog' in got[7]
    assert 'No launchable models' in got[8]
    assert 'No launch folders' in got[9]
    assert got[10] == ''
