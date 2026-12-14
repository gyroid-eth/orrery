"""Exercise the same event reducer used by the full-screen prototype."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node")
def test_replay_restores_topology_filters_and_ask_state_on_rewind():
    source = Path(__file__).parents[1] / "planetarium_replay.js"
    subprocess.run(["node", "--input-type=module", "-"], check=True, text=True,
                   input=source.read_text() + r"""
import assert from 'node:assert/strict';
const replay = timeline({
  range:{start_ts:10,end_ts:100},initial_state:{alive_agents:['Arc']},
  agents:{Arc:{inception_ts:5},Flux:{inception_ts:30}},
  events:[
    {ts:20,kind:'spawn',sender:'Arc',recipient:'Flux'},
    {ts:40,kind:'mail_sent',sender:'Arc',recipient:'Flux',subject:'Test'},
    {ts:42,kind:'mail_recv',sender:'Echo',recipient:'Flux'},
    {ts:45,kind:'ask_start',agent:'Flux'},
    {ts:48,kind:'ask_end',agent:'Flux'},
    {ts:50,kind:'retire',agent:'Flux'},
    {ts:55,kind:'exit',agent:'Arc'}
  ]
}, [{ts:40,kind:'mail_sent',from:'Arc',to:'Flux',subject:'Test'}],new Set(['Arc','Flux']));
assert.deepEqual([...replay.alive.keys()],['Arc']);
replay.advance(45,false);
assert.equal(replay.parents.size,1);
assert.equal(replay.links.size,2);
assert.equal(replay.links.get('Arc|Flux').count,1);
assert(replay.asks.has('Flux'));
replay.advance(55,false);
assert.deepEqual([...replay.alive.keys()],['Echo']);
assert.equal(replay.links.size,0);
assert.equal(replay.asks.size,0);
replay.advance(42,true);
assert.deepEqual([...replay.alive.keys()],['Arc','Flux']);
assert.equal(replay.current.ts,40);
assert.equal(replay.links.size,1);
replay.advance(11,true);
assert.equal(replay.alive.size,1);
assert.equal(replay.parents.size,0);
""")
