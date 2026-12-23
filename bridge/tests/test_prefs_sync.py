"""Settings that could not be saved, and settings put back to the default."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))

import orrery_backend as ob

NODE = shutil.which('node')
KEY = 'oc-term-font-size'
HARNESS = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const source=fs.readFileSync(process.argv[1],'utf8');
let up=true,hold=null,puts=0;
let file={},gone=[],rev=1;
// The backend's answer: test_the_file_remembers_what_was_removed covers the real one.
const server=body=>{
  if(body){
    rev++;Object.assign(file,body.set);
    for(const k of body.remove||[])if(k in file){delete file[k];gone.push(k);}
    gone=gone.filter(k=>!(k in file));
  }
  return {rev,prefs:{...file},removed:[...gone]};
};
// One page load. The storage outlives it, as in a browser.
function open(map){
  const timers=[];let poll;const events=[];
  function Storage(){}
  Storage.prototype.getItem=function(k){return map.has(k)?map.get(k):null;};
  Storage.prototype.setItem=function(k,v){map.set(k,String(v));};
  Storage.prototype.removeItem=function(k){map.delete(k);};
  const store=new Storage();
  function XHR(){}
  XHR.prototype.open=function(m){this.m=m;};XHR.prototype.setRequestHeader=()=>{};
  XHR.prototype.send=function(body){
    if(this.m==='PUT')puts++;
    const answer=()=>{this.readyState=4;this.status=up?200:503;this.responseText=up?JSON.stringify(server(body?JSON.parse(body):null)):'';this.onreadystatechange();};
    if(this.m==='PUT'&&hold)hold.push(answer);else answer();
  };
  const document={hidden:false,addEventListener(){},dispatchEvent(e){events.push(...(e.detail.keys||[]));}};
  const window={localStorage:store};
  const box={window,document,Storage,XMLHttpRequest:XHR,CustomEvent:function(t,o){this.detail=o.detail;},console,
    setTimeout:f=>{timers.push(f);return timers.length;},clearTimeout(i){if(i)timers[i-1]=null;},setInterval(f){poll=f;}};
  vm.createContext(box);vm.runInContext(source,box);
  const settle=()=>new Promise(r=>setImmediate(r));
  return {store,events,flush:window.OrreryPrefs.flush,async tick(){for(const f of timers.splice(0))f?.();await settle();poll();await settle();}};
}
const K='oc-term-font-size',A=new Map(),B=new Map();
(async()=>{
__CASE__
})().catch(e=>{console.error(e);process.exit(1);});
"""
def run(case):
    if not NODE:
        pytest.skip('node is not installed')
    result = subprocess.run([NODE, '-e', HARNESS.replace('__CASE__', case), str(BRIDGE / 'prefs_sync.js')],
                            text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_a_change_the_backend_missed_survives_a_reload_and_is_sent_again():
    run("""
let a=open(A);a.store.setItem(K,'12');await a.tick();
up=false;a.store.setItem(K,'16');await a.tick();          // the save fails during a restart
up=true;a=open(A);assert.equal(a.store.getItem(K),'16');  // the page reloads itself
await a.tick();assert.equal(server().prefs[K],'16');
a.store.setItem(K,'18');a=open(A);                        // reloaded before the save left
assert.equal(a.store.getItem(K),'18');await a.tick();assert.equal(server().prefs[K],'18');
const sent=puts;await a.tick();await a.tick();assert.equal(puts,sent); // nothing left to send
""")


def test_a_failed_save_is_sent_again_without_a_reload():
    run("""
const a=open(A);up=false;a.store.setItem(K,'16');await a.tick();
up=true;await a.tick();assert.equal(server().prefs[K],'16');
""")


def test_a_newer_choice_made_during_a_save_is_kept():
    run("""
const a=open(A);hold=[];a.store.setItem(K,'16');await a.tick();
a.store.setItem(K,'20');const first=hold;hold=null;first.forEach(f=>f());await a.tick();
assert.equal(a.store.getItem(K),'20');assert.equal(server().prefs[K],'20');
// Two saves in a row: both callers hear that the settings are stored.
a.store.setItem(K,'22');const both=[a.flush(),a.flush()];
assert.ok((await both[0]).rev&&(await both[1]).rev);
""")


def test_back_to_the_default_reaches_other_windows():
    run("""
const a=open(A);let b=open(B);a.store.setItem(K,'16');await a.tick();await b.tick();
assert.equal(b.store.getItem(K),'16');
a.store.removeItem(K);await a.tick();await b.tick();
assert.equal(b.store.getItem(K),null);assert.deepEqual(b.events.filter(k=>k===K),[K,K]);
// A window that was closed meanwhile learns it when it opens.
B.set(K,'16');b=open(B);assert.equal(b.store.getItem(K),null);
// Chosen again, it is a normal setting again.
b.store.setItem(K,'18');await b.tick();await a.tick();
assert.equal(a.store.getItem(K),'18');assert.deepEqual(server().removed,[]);
""")


def test_a_lost_prefs_file_resets_no_window():
    run("""
const a=open(A);a.store.setItem(K,'16');await a.tick();
file={};gone=[];rev++;await a.tick();
assert.equal(open(A).store.getItem(K),'16');
server({set:{'oc-mini-view':'network'}});await a.tick();
assert.equal(open(A).store.getItem(K),'16');
""")


def test_the_file_remembers_what_was_removed(tmp_path):
    path = tmp_path / 'prefs.json'
    ob.write_prefs({KEY: '16', 'oc-mini-view': 'network'}, path)
    ob.write_prefs({'oc-mini-view': 'network'}, path)
    ob.write_prefs({'oc-mini-view': 'orrery'}, path)
    assert json.loads(ob.prefs_response(path).text)['removed'] == [KEY]
    ob.write_prefs({KEY: '18', 'oc-mini-view': 'orrery'}, path)
    assert ob.read_removed_prefs(path) == []
    # An unreadable file names nothing, so no window drops a setting.
    path.write_text('{not json')
    ob.write_prefs({'oc-mini-view': 'orrery'}, path)
    assert ob.read_removed_prefs(path) == []
