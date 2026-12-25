"""A pinch on the Planetarium view moves the same camera as the wheel."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest


def test_pinch_and_wheel_share_the_planetarium_camera():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    source = (Path(__file__).parents[1] / "orrery_view.js").read_text(encoding="utf-8")
    functions = []
    for name in ("installMiniZoom", "setMiniZoom", "paintMiniZoom", "applyTelemetryViewBox",
                 "zoomTelemetryView", "clientToTelemetryWorld"):
        match = re.search(r"^function " + name + r"\(.*?^\}", source, re.M | re.S)
        assert match, name
        functions.append(match.group())
    script = r"""
const assert=require('node:assert/strict');
const MINI_MAX_ZOOM=4,miniAppearancePanel=null,miniMotion={};
let miniMode='telemetry',miniWidth=345,miniHeight=200,miniOverflow=false,miniViewAdjusted=false;
let miniZoom=1,miniDefaultZoom=1,miniMaxZoom=4,miniZoomControls=null;
const planetSvg=null,window={OrreryNetworkCore:{}},document={dispatchEvent(){}};
const scheduleArrivalPositions=()=>{},positionTelemetryWorkingRings=()=>{},syncWorkingRingLayer=()=>{};
const handlers={},box=[0,0,345,200];
const miniViewport={addEventListener:(type,run)=>{handlers[type]=run;}};
const miniScroll={scrollLeft:0,scrollTop:0,classList:{toggle(){},remove(){}},removeAttribute(){},
  getBoundingClientRect:()=>({left:1000,top:100,width:miniWidth,height:miniHeight})};
const miniSvg={style:{width:'345px',height:'200px'},
  setAttribute:(name,value)=>{if(name==='viewBox')box.splice(0,4,...value.split(' ').map(Number));},
  getBoundingClientRect:()=>({left:1000-miniScroll.scrollLeft,top:100-miniScroll.scrollTop,
    width:parseFloat(miniSvg.style.width),height:parseFloat(miniSvg.style.height)})};
const telemetrySim={mounted:true,rafId:null,view:{k:.5,vx:10,vy:20},fitK:.5,sizeFrame:null,
  gmap:new Map(),userAdjusted:false};
const near=(a,b,by=.1)=>assert.ok(Math.abs(a-b)<by,`${a} is not ${b}`);
// What is drawn on screen, whichever way the zoom was applied.
const scale=()=>miniSvg.getBoundingClientRect().width/box[2];
const drawn=(x,y)=>{const b=miniSvg.getBoundingClientRect();
  return {x:box[0]+(x-b.left)/scale(),y:box[1]+(y-b.top)/scale()};};
const X=1240,Y=170;
const fire=(type,scale)=>handlers[type]({target:miniSvg,scale,clientX:X,clientY:Y,preventDefault(){}});
const pinch=to=>{fire('gesturestart',1);for(let i=1;i<=20;i++)fire('gesturechange',1+(to-1)*i/20);fire('gestureend',to);};

installMiniZoom();
applyTelemetryViewBox();
const under=drawn(X,Y);
pinch(1.6);
near(scale(),.8,.001);
near(drawn(X,Y).x,under.x);near(drawn(X,Y).y,under.y);
// A dragged agent is placed with this conversion, so it must match the drawing.
near(clientToTelemetryWorld(X,Y).x,drawn(X,Y).x);
near(clientToTelemetryWorld(X,Y).y,drawn(X,Y).y);
// A redraw after an agent changes state keeps the zoom and the position.
applyTelemetryViewBox(!telemetrySim.userAdjusted);
near(scale(),.8,.001);near(drawn(X,Y).x,under.x);
// The next small scroll continues from there.
zoomTelemetryView(1.01,X,Y);
near(scale(),.808,.001);near(drawn(X,Y).x,under.x);near(drawn(X,Y).y,under.y);
pinch(.5);
near(scale(),.404,.001);near(drawn(X,Y).x,under.x);

// A large graph of a few agents starts near the largest scale. The place under the pointer stays there too.
for(const zoomIn of [()=>pinch(2),()=>{for(let i=0;i<20;i++)zoomTelemetryView(1.1,X,Y);}]){
  telemetrySim.view={k:2.5,vx:10,vy:20};telemetrySim.fitK=2.5;applyTelemetryViewBox();
  const held=drawn(X,Y);
  zoomIn();
  near(scale(),4,.001);near(drawn(X,Y).x,held.x);near(drawn(X,Y).y,held.y);
}

// The other views still zoom inside their scroll area.
miniMode='orrery';telemetrySim.mounted=false;miniZoom=1;paintMiniZoom();
pinch(2);
assert.equal(miniZoom,2);
assert.equal(miniSvg.style.width,'690px');
"""
    subprocess.run([node, "-e", "\n".join(functions) + script], check=True, timeout=15)
