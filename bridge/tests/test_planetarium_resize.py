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
                 "containPlanetariumNodes", "runTelemetryPhysicsStep"):
        match = re.search(r"^function " + name + r"\(.*?^\}", source, re.M | re.S)
        assert match, name
        functions.append(match.group())
    script = r"""
const assert=require('node:assert/strict');
const miniWidth=1410,miniHeight=815,miniAppearance={showRoles:false};
const planetSvg={parentElement:{}},miniViewport={parentElement:{}};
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
// The rail and an untouched full graph keep the original fit and physics.
resizePlanetariumFrame(19);
assert.equal(s.sizeFrame,null);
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
// An over-capacity zoom-out keeps the center, and reversing restores the zoom.
for(let i=2;i<160;i++)s.gmap.set(i,{});
resizePlanetariumFrame(28);
const area=160*Math.PI*(14*2.154*s.view.k)**2;
assert.ok(Math.abs(area-miniWidth*miniHeight)<1e-6);
assert.ok(s.view.k<original.k);
assert.ok(Math.abs(s.view.vx+miniWidth/(2*s.view.k)-20-miniWidth/3.4)<1e-8);
resize(19);
assert.deepEqual(s.view,original);
"""
    subprocess.run([node, "-e", "\n".join(functions) + script], check=True, timeout=15)
