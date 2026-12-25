"""Dragging an agent or the background of the Planetarium view."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest


def run(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    source = (Path(__file__).parents[1] / "orrery_view.js").read_text(encoding="utf-8")
    functions = []
    for name in ("bindTelemetryInteractions", "freezeTelemetryHoveredNode", "unfreezeTelemetryHoveredNode",
                 "runTelemetryPhysicsStep", "containPlanetariumNodes", "tickTelemetrySim", "scheduleTelemetryTick", "stopTelemetrySim",
                 "telemetryViewFollows", "applyTelemetryViewBox", "clientToTelemetryWorld"):
        match = re.search(r"^function " + name + r"\(.*?^\}", source, re.M | re.S)
        # A page without this helper still runs the drag below.
        assert match or name == "telemetryViewFollows", name
        functions.append(match.group() if match else "")
    edge_click = re.search(r"onEdgeClick:(ev=>\{.*?^    \}),", source, re.M | re.S)
    assert edge_click
    functions.append("const edgeClick=" + edge_click.group(1) + ";")
    subprocess.run([node, "-e", "\n".join(functions) + PAGE + script], check=True, timeout=15)


PAGE = r"""
const assert=require('node:assert/strict');
const MINI_MAX_ZOOM=4,miniMode='telemetry',opened=[],miniWidth=345,miniHeight=200,miniMotion={},planetSvg=null;
let miniZoom=1,miniDefaultZoom=1,miniMaxZoom=4,miniOverflow=false,box='';
const miniAppearance={showRoles:false},document={hidden:false,dispatchEvent:event=>opened.push(event.detail)},miniViewport={parentElement:{}};
const miniScroll={classList:{remove(){}},removeAttribute(){}};
const motionIsReduced=()=>false,telemetryCoreAvailable=()=>true,resolveTelemetryNetParams=()=>({});
const scheduleArrivalPositions=()=>{},positionTelemetryWorkingRings=()=>{},syncTelemetryDragFocus=()=>{};
const handlers={},frames=[];
const requestAnimationFrame=run=>frames.push(run),cancelAnimationFrame=()=>{};
const miniSvg={style:{},classList:{add(){},remove(){}},setAttribute:(name,value)=>{box=value;},addEventListener:(type,run)=>{handlers[type]=run;},
  getBoundingClientRect:()=>({left:0,top:0,width:miniWidth,height:miniHeight})};
let fits=0;
// The layout pulls every agent that is not held to the left.
const window={OrreryNetworkCore:{defaults:{NSIZE:13},paint(){},fit(){fits++;return {vx:-40*fits,vy:0,k:1};},
  step(map){for(const g of map.values())if(!g.fixed)g.x-=5;return 5;}}};
const held={x:50,y:60,vx:0,vy:0,fixed:false},other={x:300,y:60,vx:0,vy:0,fixed:false};
const telemetrySim={mounted:true,interactionsBound:false,rafId:null,gmap:new Map([['Held',held],['Other',other]]),
  gEls:{},gedges:[],gspawn:[],params:{},nsize:13,simDims:{},simCool:1,settledFrames:0,drag:null,pan:null,
  hoveredNodeName:'',view:{k:1,vx:0,vy:0},fitK:1,userAdjusted:false,arranged:false,sizeFrame:null};
const frame=count=>{for(let i=0;i<count;i++)frames.shift()?.();};
const agent={dataset:{telemetryNode:'Held'},closest(selector){return selector==='.node'?this:null;}};
const line={dataset:{s:'Held',t:'Other'},closest(selector){return selector.includes('.edge-hit')?this:null;}};
let target=agent;
const send=(type,x,y)=>handlers[type]({target,isPrimary:true,button:0,pointerId:1,clientX:x,clientY:y});
bindTelemetryInteractions();
"""


def test_dragged_agent_stays_with_the_pointer_and_the_camera_stays_put():
    run(r"""
freezeTelemetryHoveredNode('Held');
send('pointerdown',50,60);
send('pointermove',90,70);
// The pointer outruns the agent, which the page reports as leaving it.
unfreezeTelemetryHoveredNode('Held');
send('pointermove',150,90);
frame(20);
assert.deepEqual([held.x,held.y],[150,90]);
assert.ok(other.x<250);
send('pointerup',150,90);
frame(20);
assert.ok(held.x<150,'the layout moves the agent again after it is let go');
assert.equal(fits,0);
assert.deepEqual(telemetrySim.view,{k:1,vx:0,vy:0});
// The size slider moves the camera itself, and that still reaches the page.
telemetrySim.sizeFrame={slots:null,k:1,baseSize:13};
telemetrySim.view={k:.5,vx:0,vy:0};
telemetrySim.simCool=1;telemetrySim.settledFrames=0;
scheduleTelemetryTick();frame(1);
assert.equal(box,'0.00 0.00 690.00 400.00');
assert.equal(fits,0);
// A double-click on the background still fits the graph, and it is followed again.
handlers.dblclick({target:{closest:()=>null}});
assert.equal(fits,1);
frame(1);
assert.equal(fits,2);
""")


def test_a_line_opens_its_mail_when_pressed_and_moves_the_graph_when_dragged():
    run(r"""
target=line;
send('pointerdown',100,50);
send('pointermove',101,51);
send('pointerup',101,51);
edgeClick({currentTarget:line});
assert.deepEqual(opened,[{a:'Held',b:'Other'}]);
assert.deepEqual(telemetrySim.view,{k:1,vx:0,vy:0});
send('pointerdown',100,50);
send('pointermove',140,65);
send('pointerup',140,65);
edgeClick({currentTarget:line});
assert.equal(opened.length,1,'the click that ends a drag opens nothing');
assert.deepEqual(telemetrySim.view,{k:1,vx:-40,vy:-15});
send('pointerdown',100,50);
send('pointerup',100,50);
edgeClick({currentTarget:line});
assert.equal(opened.length,2);
""")
