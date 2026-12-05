"""Cycle rejection must preserve the original ordered parent selection."""
from pathlib import Path
import subprocess


SOURCE = Path(__file__).resolve().parents[1] / 'orrery_view.js'


def test_forest_matches_ordered_cycle_oracle():
    source = SOURCE.read_text(encoding='utf-8')
    start = source.index('function buildForest(live){')
    end = source.index('\n}\n', start) + 3
    script = source[start:end] + r'''
const assert=require('node:assert/strict');
const OC={lineageParent:new Map()};
function oracle(live){
  const byName=new Map();
  for(const a of live)if(a&&a.name&&!byName.has(a.name))byName.set(a.name,a);
  const names=[...byName.keys()].sort((a,b)=>a.localeCompare(b));
  const parentOf=new Map();
  for(const child of names){
    const parent=OC.lineageParent.get(child);
    if(!parent||parent===child||!byName.has(parent))continue;
    let cursor=parent;
    while(parentOf.has(cursor))cursor=parentOf.get(cursor);
    if(cursor!==child)parentOf.set(child,parent);
  }
  const children=new Map(names.map(name=>[name,[]]));
  parentOf.forEach((parent,child)=>children.get(parent).push(child));
  children.forEach(items=>items.sort((a,b)=>a.localeCompare(b)));
  const roots=names.filter(name=>!parentOf.has(name));
  return {byName,parentOf,children,trees:roots.filter(name=>children.get(name).length),
    singletons:roots.filter(name=>!children.get(name).length)};
}
function ordered(f){return [[...f.byName],[...f.parentOf],[...f.children],f.trees,f.singletons];}
function verify(live,entries){
  OC.lineageParent=new Map(entries);
  const actual=buildForest(live);
  assert.deepEqual(ordered(actual),ordered(oracle(live)));
  return actual;
}
const fixture=['D','B','C','A','E','F'].map(name=>({name}));
fixture.push(null,{}, {name:'A',duplicate:true});
const f=verify(fixture,[['A','B'],['B','C'],['C','A'],['D','D'],['E','missing']]);
assert.deepEqual([...f.parentOf],[['A','B'],['B','C']]);
assert.deepEqual(f.trees,['C']);
assert.deepEqual(f.singletons,['D','E','F']);
assert.equal(f.byName.get('A').duplicate,undefined);
let seed=314159;
function random(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed/4294967296*n);}
for(let trial=0;trial<120;trial++){
  const n=1+random(200),names=Array.from({length:n},(_,i)=>`A${String(i).padStart(4,'0')}`);
  const live=names.map(name=>({name})).reverse();
  const entries=names.map(name=>[name,names[random(n+2)]||'missing']);
  verify(live,entries);
}
for(const kind of ['chain','cycle','star','forest']){
  const n=512,names=Array.from({length:n},(_,i)=>`N${String(i).padStart(4,'0')}`);
  const entries=names.map((name,i)=>[name,names[kind==='chain'?i-1:kind==='cycle'?(i+n-1)%n:kind==='star'?0:Math.floor(i/8)*8]]);
  verify(names.map(name=>({name})),entries);
}
'''
    subprocess.run(['node', '-e', script], check=True, capture_output=True, text=True, timeout=20)
