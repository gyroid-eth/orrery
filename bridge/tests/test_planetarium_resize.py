"""Exercise the actual camera and physics functions without a browser."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest


def test_planetarium_resize():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    source = (Path(__file__).parents[1] / "orrery_view.js").read_text(encoding="utf-8")
    functions = []
    for name in ("resizePlanetariumFrame", "syncTelemetryParams", "applyTelemetryViewBox",
                 "containPlanetariumNodes", "finishPlanetariumResize",
                 "runTelemetryPhysicsStep"):
        match = re.search(r"^function " + name + r"\(.*?^\}", source, re.M | re.S)
        assert match, name
        functions.append(match.group())
    script = r"""
const assert=require('node:assert/strict');
let miniWidth=460,miniHeight=200,planetSvg=null;
const miniAppearance={showRoles:false},miniViewport={parentElement:{}};
const miniScroll={classList:{remove(){}},removeAttribute(){}};
const miniSvg={style:{},setAttribute(){}},miniMotion={},MINI_MAX_ZOOM=4;
function scheduleArrivalPositions(){}
function positionTelemetryWorkingRings(){}
let fits=0,repulsion,spacing;
const window={OrreryNetworkCore:{
  defaults:{NSIZE:13},
  fit(){fits++;return {vx:20,vy:10,k:1.7}},
  step(map,edges,spawn,dims,params){repulsion=params.KR;return 1},
  separateNodes(map,d){spacing=d;return 1}
}};
const g={x:-200,y:900,vx:0,vy:0,_labelWidth:120};
const fixed={...g,fixed:true};
const telemetrySim={view:{k:1,vx:0,vy:0},params:{KR:8200},nsize:28,simCool:1,
  gmap:new Map([['a',g],['b',fixed]]),gEls:{},sizeFrame:null};
const s=telemetrySim;
const miniMode='telemetry';
const resolveTelemetryNetParams=(core,p)=>p,telemetryNodeSize=p=>p.NSIZE;
const telemetryWidthMultiplier=()=>1,motionIsReduced=()=>false;
function scheduleTelemetryTick(){}
function resize(NSIZE){
  syncTelemetryParams({wake:true,params:{NSIZE,KR:8200}});
}
s.mounted=true;s.lwMul=1;
// The rail must work before the full graph has even been opened. Repeated
// fits and changes to a roster that still fits must preserve the slider zoom.
const rail={k:0.39,vx:-193,vy:-95};
s.view={...rail};
s.gmap=new Map();
for(let i=0;i<20;i++)s.gmap.set(i,{_labelWidth:76});
s.nsize=19;
resize(19);
assert.equal(s.sizeFrame,null);
resize(28);
for(const count of [21,20,19,20]){
  if(s.gmap.size<count)s.gmap.set(count-1,{_labelWidth:110});
  else s.gmap.delete(count);
  resizePlanetariumFrame(28);
  applyTelemetryViewBox(true);
  assert.deepEqual(s.view,rail);
  assert.equal(fits,0);
}
// Opening a different surface clears the size frame and restores normal fit.
s.sizeFrame=null;
s.gmap=new Map([['a',g],['b',fixed]]);
miniWidth=1410;miniHeight=815;
planetSvg={parentElement:{}};
miniViewport.parentElement=planetSvg.parentElement;
applyTelemetryViewBox(true);
runTelemetryPhysicsStep();
assert.equal(fits,1);
assert.equal(spacing,28*3.1);
assert.equal(repulsion,8200);
assert.equal(g.x,-200);
const original={...s.view};
resize(28);
assert.equal(s.sizeFrame,null);
s.nsize=19;
resize(28);
applyTelemetryViewBox(true);
assert.equal(fits,1);
assert.deepEqual(s.view,original);
runTelemetryPhysicsStep();
assert.ok(spacing>28*3.1);
assert.ok(repulsion>8200);
assert.equal(s.params.KR,8200);
assert.ok(g.x>=20+60 && g.y<10+miniHeight/1.7-28);
assert.ok(g.vx>0 && g.vy<0);
assert.equal(fixed.x,-200);
// A residual contact uses spare space without shrinking the camera.
fixed.fixed=false;
Object.assign(fixed,{x:g.x,y:g.y});
finishPlanetariumResize(s,28/13);
assert.deepEqual(s.view,original);
assert.ok(Math.hypot(g.x-fixed.x,g.y-fixed.y)>28*2.154);
// An over-capacity zoom-out must fit both the rings and the captions.
s.gmap.clear();
for(let i=0;i<160;i++)s.gmap.set(i,{x:i%8,y:i%5,vx:0,vy:0,_labelWidth:90});
s.nsize=19;
resize(28);
assert.ok(s.view.k<original.k);
assert.ok(Math.abs(s.view.vx+miniWidth/(2*s.view.k)-20-miniWidth/3.4)<1e-8);
for(let i=0;i<43;i++)runTelemetryPhysicsStep();
const nodes=[...s.gmap.values()];
const width=90*28/19,height=48*28/13;
for(const a of nodes){
  assert.ok(a.x-width/2>=s.view.vx && a.x+width/2<=s.view.vx+miniWidth/s.view.k);
  assert.ok(a.y-14*2.154>=s.view.vy && a.y+34*2.154<=s.view.vy+miniHeight/s.view.k);
  for(const b of nodes){
    if(a!==b)assert.ok(Math.abs(a.x-b.x)>width || Math.abs(a.y-b.y)>height);
  }
}
// Removing agents restores the original camera without leaving stale targets.
s.gmap=new Map([['a',g],['b',fixed]]);
resizePlanetariumFrame(28);
assert.equal(s.sizeFrame.slots,null);
assert.deepEqual(s.view,original);
"""
    subprocess.run([node, "-e", "\n".join(functions) + script], check=True, timeout=15)
