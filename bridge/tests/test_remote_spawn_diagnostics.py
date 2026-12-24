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


def test_remote_spawn_prefers_bounded_plain_text_reason():
    html = (Path(__file__).resolve().parents[1] / 'cockpit.html').read_text()
    code = html.split('function remoteSpawnCatalogProblem(', 1)[1].split('async function loadRemoteSpawnCatalog(', 1)[0]
    script = 'function remoteSpawnCatalogProblem(' + code + """
    const long = 'x'.repeat(300);
    console.log(JSON.stringify([
      remoteSpawnCatalogProblem({ok:false,status:503},{error:'launch_disabled',reason:'Check the destination Telemetry version and Settings > Phone access.'}),
      remoteSpawnCatalogProblem({ok:false,status:503},{error:'launch_disabled',reason:'   '}),
      remoteSpawnCatalogProblem({ok:false,status:503},{error:'launch_disabled',reason:{nested:true}}),
      remoteSpawnCatalogProblem({ok:false,status:503},{error:'launch_disabled',reason:'  <b>Line 1</b>\\n  line 2  '}),
      remoteSpawnCatalogProblem({ok:false,status:503},{error:'launch_unavailable',reason:long}),
    ]));
    """
    got = json.loads(subprocess.check_output(['node', '-e', script], text=True))
    assert got[0] == 'Check the destination Telemetry version and Settings > Phone access.'
    assert got[1] == 'Send from phone is disabled or that machine is running an outdated version of Telemetry.'
    assert got[2] == 'Send from phone is disabled or that machine is running an outdated version of Telemetry.'
    assert got[3] == '<b>Line 1</b> line 2'
    assert got[4] == 'x' * 240
    assert 'spawnStatus.textContent=message' in html
    assert "typeof result?.reason==='string'?result.reason.replace(/\\s+/gu,' ').trim().slice(0,240):''" in html
