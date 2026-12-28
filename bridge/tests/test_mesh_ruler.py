import base64
import io
import math
import os
import re
from pathlib import Path

import pytest
from PIL import Image
from test_mesh_preview import cockpit, open_mesh, raised_ring, _drag


def begin(cockpit, tmp_path, width, content=None):
    js, wait, client, *_ = cockpit
    client.call("Emulation.setDeviceMetricsOverride", width=width, height=810,
                deviceScaleFactor=1, mobile=width == 374)
    open_mesh(cockpit, tmp_path, 'boss.obj', content or raised_ring())
    js.press('.conversation-preview-add-mesh-note')
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    wait("document.querySelector('.mesh-views').inert")
    x,y,s=js("""(()=>{const r=document.querySelector('.conversation-preview-content canvas')
        .getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2,Math.min(r.width,r.height)]})()""")
    return js,wait,client,x,y,s


def detail(js):
    return js("""(()=>{const r=document.querySelector('.mesh-section-view').getBoundingClientRect();
        return [r.x+r.width/2,r.y+r.height/2,Math.min(r.width,r.height)]})()""")


def capture(client, kind):
    path=os.getenv('MESH_SCREEN_'+kind)
    if path:
        Path(path).write_bytes(base64.b64decode(client.call('Page.captureScreenshot')['data']))


@pytest.mark.parametrize('width,cockpit', [(1600,False),(374,'reply-demo')], indirect=['cockpit'])
def test_distance(cockpit,tmp_path,width):
    js,wait,client,x,y,s=begin(cockpit,tmp_path,width)
    js.press('.mesh-aim')
    def tap(k):
        _drag(client,x+k*s,y,x+k*s,y)
    tap(.12)
    wait("document.querySelector('.mesh-pin')?.textContent==='A'")
    js.press('[aria-label="Restart measurement"]')
    wait("!document.querySelector('.mesh-pin')")
    tap(-.12)
    wait("!!document.querySelector('.mesh-pin')")
    client.call('Emulation.setTouchEmulationEnabled',enabled=True)
    for d in (18,25,33,40,0):
        client.call('Input.dispatchTouchEvent',type='touchStart' if d==18 else 'touchMove' if d else 'touchEnd',
                    touchPoints=[dict(x=x+i*d,y=y,id=i+1) for i in (-1,1)] if d else [])
    assert js("document.querySelector('.mesh-pin')?.textContent==='A'&&!document.querySelector('.mesh-distance')")
    js.press('.mesh-more')
    js.press('[aria-label="View from +X"]')
    js.press('.mesh-more')
    js.press('[aria-label="View from −Z"]')
    wait("document.querySelector('.mesh-pin')?.title.includes('Behind')")
    tap(.12)
    wait("!document.querySelector('.mesh-comment').hidden")
    assert js("document.querySelector('.conversation-pdf-region-editor').hidden")
    js.press('.mesh-comment')
    wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText',text='Increase spacing')
    js.press('.conversation-pdf-region-add')
    wait("document.querySelectorAll('.mesh-pin').length===2")
    js.press('.mesh-more')
    js.press('[aria-label="View from +X"]')
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    wait("document.querySelector('[title=\"Behind · Note 1B\"]')!==null")
    _drag(client,x,y+.22*s,x+36,y+.22*s+18)
    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
    assert js("""(()=>{
      const [a,b]=[...document.querySelectorAll('.mesh-pin')].map(p=>p.getBoundingClientRect());
      const l=document.querySelector('.mesh-distance').getBoundingClientRect();
      return Math.abs(l.x+l.width/2-(a.x+b.x+22)/2)<2&&Math.abs(l.y+l.height/2-(a.y+b.y+22)/2)<2;
    })()""")
    assert js("""(()=>{
      const label=document.querySelector('.mesh-distance').nextElementSibling;
      const l=label.getBoundingClientRect();
      return label.textContent.length<=6&&[...document.querySelectorAll('.mesh-pin')].every(p=>{
        const b=p.getBoundingClientRect();
        return b.right<=l.left||b.left>=l.right||b.bottom<=l.top||b.top>=l.bottom;
      });
    })()""")
    capture(client,'DISTANCE')
    js.press('#promptInput')
    client.call('Input.insertText',text='Check this')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    m=re.search(r'Model XYZ A \((.*?)\), B \((.*?)\).*?≈ ([\d.]+) · no units',text)
    assert 'no units specified' in text
    assert m,text
    a,b=[list(map(float,v.split(','))) for v in m.groups()[:2]]
    assert a[2]==4 and b[2]==2
    assert math.dist(a,b)==pytest.approx(float(m[3]),abs=.0001)
    assert 'Increase spacing' in text and js('meshUploads.length')==1


def plate(inner=4):
    lines=[]
    for i in range(64):
        x,y=math.cos(i*math.pi/32),math.sin(i*math.pi/32)
        for z in (0,4):
            for r in (inner,14/max(abs(x),abs(y))):
                lines.append(f'v {r*x} {r*y} {z}')
    for i in range(0,256,4):
        j=(i+4)%256
        for a,b in ((1,2),(2,4),(4,3),(3,1)):
            lines.append(f'f {i+a} {i+b} {j+b} {j+a}')
    return ('\n'.join(lines)+'\n').encode()


@pytest.mark.parametrize('width',[1600,374])
def test_bore(cockpit,tmp_path,width):
    js,wait,client,x,y,s=begin(cockpit,tmp_path,width,plate())
    wait("!!document.querySelector('.mesh-hole')")
    js.press('.mesh-hole')
    wait("!!document.querySelector('.conversation-preview polygon')")
    assert js("document.querySelector('.conversation-pdf-region-editor').hidden")
    js.press('.mesh-comment')
    wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText',text='Keep center, enlarge to 9 mm')
    js.press('.conversation-pdf-region-add')
    wait("document.querySelector('.conversation-pdf-region-editor').hidden")
    js.press('.mesh-more')
    js.press('.conversation-mesh-fit')
    _drag(client,x,y+.23*s,x+12,y+.23*s)
    assert 'no units' in js("document.querySelector('.mesh-scan').getAttribute('aria-label')")
    capture(client,'BORE')
    js.press('#promptInput')
    client.call('Input.insertText',text='Apply')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    match=re.search(r'center \((.*?)\), axis Z, diameter ≈ ([\d.]+)',text)
    assert 'no units specified' in text
    assert match,text
    assert math.dist(list(map(float,match[1].split(','))),[0,0,4])<.0001
    assert float(match[2])==pytest.approx(8,abs=.0001)
    assert 'enlarge to 9 mm' in text and js('meshUploads.length')==1


@pytest.mark.parametrize('width,axis',[(1600,'X'),(374,'X'),(374,'Y')])
def test_section(cockpit,tmp_path,width,axis):
    js,wait,client,x,y,s=begin(cockpit,tmp_path,width,plate())
    _drag(client,x,y,x+40,y-40)
    js("""window.viewMatrix=()=>{
      const gl=document.querySelector('.mesh-view canvas').getContext('webgl2'),p=gl.getParameter(gl.CURRENT_PROGRAM);
      return Array.from(gl.getUniform(p,gl.getUniformLocation(p,'view')));
    }""")
    orientation=js("new Promise(r=>requestAnimationFrame(()=>r(viewMatrix())))")
    js.press('.mesh-slice')
    wait("!document.querySelector('.mesh-section-view').hidden&&document.querySelector('.mesh-section-view').getAttribute('aria-busy')==='false'")
    # The worker can finish before the height control slides into place.
    wait("document.querySelector('.mesh-level').getAnimations().length===0")
    assert js("document.querySelector('.mesh-level').getBoundingClientRect().bottom<=document.querySelector('.mesh-context').getBoundingClientRect().top")
    x,y,s=detail(js)
    _drag(client,x,y,x,y)
    assert js("document.querySelector('.conversation-pdf-region-editor').hidden")
    assert js("!document.querySelector('.toast.on')&&document.querySelector('.conversation-preview-content').textContent.includes('Tap filled material')")
    js.press('[aria-label="Change section axis"]')
    wait("document.querySelector('.mesh-level input').title==='X = 0'")
    if axis=='Y':
        js.press('[aria-label="Change section axis"]')
        wait("document.querySelector('.mesh-level input').title==='Y = 0'")
    js.press('[aria-label="Section position"]')
    for kind in ('keyDown','keyUp'):
        client.call('Input.dispatchKeyEvent',type=kind,key='ArrowRight',code='ArrowRight',windowsVirtualKeyCode=39)
    val=js("Number(document.querySelector('.conversation-preview-content input[type=range]').value)")
    assert 0<abs(val)<15
    wait("document.querySelector('.mesh-section-view').getAttribute('aria-busy')==='false'")
    u=x+.19*s
    _drag(client,u,y,u,y)
    wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText',text='Widen this web')
    js.press('.conversation-pdf-region-add')
    wait("document.querySelector('.conversation-pdf-region-editor').hidden")
    capture(client,'SECTION')
    _drag(client,x,y+.15*s,x+15,y+.15*s)
    js.press('[aria-label="Return to original 3D view"]')
    wait("document.querySelector('.mesh-section-view').hidden")
    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
    assert js("viewMatrix()")==orientation
    js.press('.pin-file .pin-preview')
    wait("!document.querySelector('.mesh-section-view').hidden&&document.querySelector('.mesh-section-view').getAttribute('aria-busy')==='false'")
    js.press('.conversation-pdf-region-cancel-note')
    js.press('#promptInput')
    client.call('Input.insertText',text='Apply section change')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    m=re.search(r'Section plane '+axis+r' = ([^,]+), model XYZ \((.*?)\)',text)
    assert ('Looking from -Y, +X right, +Z up.' if axis=='Y' else 'Looking from +X, +Y right, +Z up.') in text
    image=Image.open(io.BytesIO(base64.b64decode(js('meshUploads[0].data')))).convert('RGB')
    w,h=image.size
    panels=[(0,0,w,h*43//100),(0,h*43//100,w,h)] if width==374 else [(0,0,w*44//100,h),(w*44//100,0,w,h)]
    for panel in panels:
        assert (255,181,72) in image.crop(panel).getdata()
    assert 'no units specified' in text
    assert m,text
    px,py,pz=map(float,m[2].split(','))
    assert float(m[1])==pytest.approx(14*val/100)
    normal,right=(px,py) if axis=='X' else (py,px)
    assert normal==pytest.approx(float(m[1]),abs=.00001)
    tolerance=math.sqrt(396)/(.44*s)*2
    assert right==pytest.approx(.19*math.sqrt(396)/.44,abs=tolerance)
    assert pz==pytest.approx(2,abs=tolerance)
    assert 'Widen this web' in text


@pytest.mark.parametrize('section,first',[(True,False),(False,False),(True,True)])
def test_ink_keeps_the_measured_view(cockpit,tmp_path,section,first):
    from test_conversation_ink_browser import settled,take
    js,wait,client,*_=begin(cockpit,tmp_path,1440,plate())
    js("window.q=s=>document.querySelector(s)")
    if section:
        js.press('.mesh-slice')
        wait("q('.mesh-section-view').getAttribute('aria-busy')==='false'")
    else:
        wait("!!q('.mesh-hole')")

    def write():
        take(js,wait)
        wait("!!q('.conversation-ink-layer.drawing')?.offsetWidth")
        x,y,w,h=js("""(()=>{const r=q('.conversation-ink-layer').getBoundingClientRect();
            return [r.x,r.y,r.width,r.height]})()""")
        _drag(client,x+.35*w,y+.3*h,x+.55*w,y+.3*h)

    # Same camera, different measurements. The first note must stay unmarked.
    write()
    wait("!!q('.pin-file .pin-preview')")
    settled(wait)
    js.press('[data-ink=bead]')
    settled(wait)
    js.press('[data-ink=Select]')
    if first:
        js.press('.mesh-aim')
        x,y,s=detail(js)
        _drag(client,x+.28*s,y,x+.28*s,y)
    else:
        js.press('.mesh-span' if section else '.mesh-hole')
    mark="q('.mesh-pin')" if first else "q('.mesh-distance + span')"
    wait("!!"+mark)
    label=js(mark+".textContent")
    write()
    wait("document.querySelectorAll('.pin-file .pin-preview').length===2")
    js.press('.conversation-preview-add-mesh-note')
    wait("!q('.mesh-sketch')&&!!"+mark)
    assert js(mark+".textContent")==label
    assert js("!q('.mesh-section-view').hidden")==section
    js.press('[aria-label="Clear measurement"]')
    wait("!"+mark)
    js("document.querySelectorAll('.pin-file .pin-preview')[1].click()")
    wait("!!q('.mesh-sketch img')")
    js.press('.conversation-preview-add-mesh-note')
    wait("!q('.mesh-sketch')&&!!"+mark)
    assert js(mark+".textContent")==label
    js.press('#promptInput')
    client.call('Input.insertText',text='Check both')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    if first:
        assert len(re.findall(r'Model XYZ A \([\d.-]+, [\d.-]+, 2\) · second point not set',text))==1
        assert 'distance ≈' not in text
    else:
        assert text.count('X span ≈' if section else 'Circular rim fit')==1
    assert js('meshUploads.length')==2
    for index in range(2):
        raw=base64.b64decode(js(f'meshUploads[{index}].data'))
        png=Image.open(io.BytesIO(raw)).convert('RGB')
        # A/B badges in the detail pane (exclude the section overview).
        pane=png.crop((png.width//2 if section else 0,0,png.width,png.height))
        assert ((255,181,72) in pane.getdata())==bool(index)


def test_scan_and_slice(cockpit,tmp_path):
    js,wait,client=open_mesh(cockpit,tmp_path,'plate.obj',plate())
    js.press('.conversation-preview-fullscreen')
    wait("!!document.querySelector('.conversation-pdf-full:popover-open .mesh-hole')")
    js.press('.mesh-hole')
    wait("!!document.querySelector('.mesh-distance')")
    assert js("document.querySelector('.mesh-distance + span').textContent")=='Ø 8'
    capture(client,'SCAN')
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    wait("document.querySelector('.mesh-views').inert")
    x,y,s=js("""(()=>{const r=document.querySelector('.conversation-preview canvas').getBoundingClientRect();
        return [r.x+r.width/2,r.y+r.height/2,Math.min(r.width,r.height)]})()""")
    def pick(scale):
        u=x+scale*.44*s/math.sqrt(396)
        _drag(client,u,y,u,y)
    js.press('[aria-label="Clear measurement"]')
    pick(0)
    wait("!!document.querySelector('.mesh-distance')")
    assert js("document.querySelector('.mesh-distance + span').textContent")=='Ø 8'
    js.press('.mesh-aim')
    pick(-10)
    wait("!!document.querySelector('.mesh-pin')")
    pick(10)
    wait("!!document.querySelector('.mesh-distance')")
    capture(client,'POINTS')
    js.press('.mesh-slice')
    wait("document.querySelector('.mesh-section-view').getAttribute('aria-busy')==='false'")
    x,y,s=detail(js)
    js.press('.mesh-aim')
    pick(4)
    wait("!!document.querySelector('.mesh-pin')")
    pick(14)
    wait("!!document.querySelector('.mesh-distance')")
    assert float(js("document.querySelector('.mesh-distance + span').textContent"))==pytest.approx(10,abs=.02)
    assert js("document.querySelector('.conversation-pdf-region-editor').hidden")
    capture(client,'SLICE')
    before=js("document.querySelector('.mesh-section-view').toDataURL()")
    a,b=js("(()=>{const r=document.querySelector('.mesh-context').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
    js("window.oldOrbit=document.querySelector('.mesh-context').toDataURL();true")
    _drag(client,a,b,a+25,b+13)
    wait("document.querySelector('.mesh-context').toDataURL()!==oldOrbit")
    assert js("document.querySelector('.mesh-section-view').toDataURL()")==before
    js.press('.mesh-comment')
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    text=js("pinDeck.reader.notes[0].text")
    assert 'Slice Z = 2' in text and 'Model XYZ A' in text and 'Straight-line distance' in text


def open_section(cockpit,tmp_path,content):
    js,wait,client,x,y,s=begin(cockpit,tmp_path,1600,content)
    js.press('.mesh-slice')
    js('''window.cut=document.querySelector('.mesh-section-view');
        window.slider=document.querySelector('[aria-label="Section position"]');
        window.statusLine=cut.parentNode.querySelector('span[role=status]')''')
    wait("!cut.hidden&&cut.getAttribute('aria-busy')!=='true'&&cut.width>0")
    return js,wait,client,*detail(js)


@pytest.mark.parametrize('width',[330,1440])
def test_thin_wall(cockpit,tmp_path,width):
    js,wait,client=open_mesh(cockpit,tmp_path,'wall.obj',plate(11.9))
    js.press('.conversation-preview-fullscreen')
    wait("!!document.querySelector('.conversation-pdf-full:popover-open .mesh-slice')")
    js(f"document.querySelector('.conversation-pdf-full').style.setProperty('width','{width}px','important')")
    js.press('.mesh-slice')
    wait("document.querySelector('.mesh-section-view').getAttribute('aria-busy')==='false'")
    x,y,s=detail(js)
    js.press('.mesh-aim')
    for radius in (11.9,14):
        u=x+radius*.44*s/math.sqrt(396)
        _drag(client,u,y,u,y)
        wait("!!document.querySelector('.mesh-pin')")
    wait("!!document.querySelector('.mesh-distance')")
    assert float(js("document.querySelector('.mesh-distance + span').textContent"))==pytest.approx(2.1,abs=.01)
    assert js("""(()=>{
      const [a,b]=[...document.querySelectorAll('.mesh-pin')].map(p=>p.getBoundingClientRect());
      const line=document.querySelector('.mesh-distance').getBoundingClientRect();
      return a.right<line.left&&line.right<b.left;
    })()""")
    capture(client,'THIN'+str(width))
    js.press('.mesh-comment')
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
    assert 'Slice Z = 2' in js('pinDeck.reader.notes[0].text')


def test_broken_inner_wall(cockpit,tmp_path):
    # Keep half the first quad along the inside of the hole.
    data=plate().replace(b'f 3 1 5 7',b'f 3 5 7')
    assert data!=plate()
    js,wait,client,x,y,s=open_section(cockpit,tmp_path,data)
    assert js('''(()=>{
      const ctx=cut.getContext('2d');
      const pixel=(x,y)=>ctx.getImageData(x,y,1,1).data.join(',');
      return pixel(cut.width/2,cut.height/2)===pixel(1,1)
          &&pixel(cut.width/2+cut.height*.16,cut.height/2)===pixel(1,1);
    })()''')
    for px in [x,x+.17*s]:
        _drag(client,px,y,px,y)
        assert js("!document.querySelector('.mesh-pin')&&document.querySelector('.conversation-pdf-region-editor').hidden")
    assert js("statusLine.textContent.includes('Open contour')")


def test_section_drag(cockpit,tmp_path):
    js,wait,client,x,y,s=open_section(cockpit,tmp_path,plate())
    u,v,w=js("(()=>{const r=slider.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2,r.width]})()")
    js('''window.slices=0;
        const post=Worker.prototype.postMessage;
        Worker.prototype.postMessage=function(msg,...args){
          if(msg.slicePlane)slices++;
          return post.call(this,msg,...args);
        }''')
    client.call('Input.dispatchMouseEvent',type='mousePressed',button='left',buttons=1,x=u,y=v,clickCount=1)
    for i in range(1,5):
        client.call('Input.dispatchMouseEvent',type='mouseMoved',button='left',buttons=1,x=u+w*i/16,y=v)
    assert js("Number(slider.value)>0&&slices>0&&slices<=5")
    # A concurrent finger must not create a note against the previous cut.
    client.call('Emulation.setTouchEmulationEnabled',enabled=True)
    client.call('Input.dispatchTouchEvent',type='touchStart',touchPoints=[dict(id=1,x=x+.18*s,y=y)])
    client.call('Input.dispatchTouchEvent',type='touchEnd',touchPoints=[])
    assert js("document.querySelector('.conversation-pdf-region-editor').hidden")
    client.call('Input.dispatchMouseEvent',type='mouseReleased',button='left',buttons=0,x=u+w/4,y=v,clickCount=1)
    wait("cut.getAttribute('aria-busy')==='false'&&slices>0")
    assert js("Math.abs(Number(slider.title.slice(4))-(2+Number(slider.value)*.02))<1e-6")
    _drag(client,x+.17*s,y,x+.17*s,y)
    wait("!document.querySelector('.conversation-pdf-region-editor').hidden")
