"""Only synthetic recorded files. No live conversations or terminals."""
import base64
import json
import io
import re
import math
from PIL import Image
import struct
import subprocess
from pathlib import Path

import pytest
from test_conversation_preview import call, setup, PreviewUnavailable
from test_conversation_review_regressions import cockpit, stable_roster
from test_conversation_image_region_browser import _drag
from page_reload import reload_page

OBJ=b'v -5 -5 2\nv 5 -5 2\nv 5 5 2\nv -5 5 2\nf -4 -3 -2 -1\n'
STL=b'solid'.ljust(80)+struct.pack('<I',2)+b''.join(
    struct.pack('<12fH',0,0,1,*triangle,0) for triangle in [
        (-5,-5,2,5,-5,2,5,5,2),(-5,-5,2,5,5,2,-5,5,2)])
ASCII=b'solid p\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid p'

def raised_ring():
    # Two concentric steps above a plate make coplanar diagonals and
    # discontinuities easy to distinguish in the top view.
    lines=OBJ.decode().splitlines()
    count=64
    for radius,z in [(3,2),(3,4),(1,4),(1,2)]:
        for j in range(count):
            angle=math.tau*j/count
            lines.append(f'v {radius*math.cos(angle)} {radius*math.sin(angle)} {z}')
    for ring in range(3):
        for j in range(count):
            a=5+ring*count+j
            b=5+ring*count+(j+1)%count
            lines.append(f'f {a} {b} {b+count} {a+count}')
    return '\n'.join(lines).encode()

def record(tmp_path,name,content):
    path=tmp_path/name
    if content is not None:
        path.write_bytes(content)
    store,row,_=setup(tmp_path,call('mcp__orrery_mail__show_files',{'paths':[name]}))
    with Path(row['transcript_path']).open('rb') as stream:
        event={'id':str(len(stream.readline()))}
        store.decorate(row,stream,event,local_recorded_pdf=True)
    return store,row,event['references'][0]

def test_mesh_response(tmp_path,monkeypatch):
    import asyncio
    import orrery_backend as backend
    from aiohttp.test_utils import make_mocked_request
    from aiohttp import web
    store,row,ref=record(tmp_path,'part.obj',OBJ)
    app=web.Application()
    app[backend.CONVERSATION_REFERENCES_KEY]=store

    async def bound(request,name):
        assert name==row['name']
        return row

    monkeypatch.setattr(backend,'conversation_bound_row',bound)
    def get(extra=''):
        request=make_mocked_request('GET','/telemetry/conversation/preview?ref='+ref['id']+extra,app=app)
        return asyncio.run(backend.serve_conversation_preview(request))
    mobile=json.loads(get('&mobile=1').body)
    assert mobile['kind']=='mesh' and base64.b64decode(mobile['data'])==OBJ
    meta=json.loads(get().body)
    assert meta['kind']=='mesh' and meta['document_path']==str(tmp_path/'part.obj')
    query='&mesh='+meta['mesh_version']
    response=get(query)
    assert response.content_type=='application/octet-stream' and response.body==OBJ
    for invalid in [query+query,query+'&mobile=1',query+'&thumbnail=1','&mesh=1']:
        assert get(invalid).status==400
    (tmp_path/'part.obj').write_bytes(OBJ+b'# changed')
    assert json.loads(get(query).body)['error']=='preview_changed'

def test_mesh_limits(tmp_path):
    store,row,ref=record(tmp_path,'part.stl',STL)
    version=store.read(ref['id'],row)['mesh_version']
    path=tmp_path/'part.stl'
    with path.open('wb') as f:
        f.truncate(4*1024*1024+1)
    with pytest.raises(PreviewUnavailable,match='preview_too_large'):
        store.read(ref['id'],row,mobile=True)
    path.write_bytes(ASCII)
    with pytest.raises(PreviewUnavailable,match='preview_changed'):
        store.read(ref['id'],row,mesh=version)
    with path.open('wb') as f:
        f.truncate(80*1024*1024+1)
    with pytest.raises(PreviewUnavailable,match='preview_too_large'):
        store.read(ref['id'],row)
    store,row,ref=record(tmp_path,'part.step',b'')
    with pytest.raises(PreviewUnavailable,match='mesh_step'):
        store.read(ref['id'],row)

@pytest.mark.parametrize('fmt,content,expected',[
    ('stl',STL,18),('stl',ASCII,9),('obj',OBJ,18),('stl',STL[:-1],'Invalid mesh.'),
    ('obj',OBJ+b'f 1 2 8','Invalid mesh.'),('obj',OBJ+b'f 1 2 4 3','Unsupported OBJ face. Export as triangles.'),
    ('obj',OBJ.replace(b'5 5 2',b'5 5 3',1),'Unsupported OBJ face. Export as triangles.'),
    ('obj',OBJ+b'f 1 2 3 4\n'*20,378),
    ('obj',OBJ.replace(b'f -4 -3 -2 -1',b'f -4//1 -3//2 -2//2 -1//1'),18),
    ('obj',OBJ+b'f 1/ 2 3','Invalid mesh.'),('obj',raised_ring(),3474),
    ('obj',b'v 200000001 0 0\nv 200000002 0 0\nv 200000001 0 1\nf 1 2 3',9),
    ('stl',ASCII.replace(b'1 0 0',b'nan 0 0'),'Invalid mesh.')])
def test_mesh_worker(fmt,content,expected):
    script=Path(__file__).parents[1]/'conversation_mesh_worker.js'
    code="""global.self={postMessage:m=>console.log(JSON.stringify(m.error||m.vertices.length))};
    require(process.argv[1]); self.onmessage({data:{buffer:Uint8Array.from(Buffer.from(process.argv[2],'base64')).buffer,format:process.argv[3]}})"""
    assert json.loads(subprocess.check_output(['node','-e',code,str(script),base64.b64encode(content),fmt]))==expected


@pytest.mark.parametrize('data',[
    # FreeCAD-style indexed normals and a degenerate seam triangle.
    OBJ.split(b'f ')[0]+b'vn 0 0 1\nf 1//1 1//1 2//1\nf 1//1 2//1 3//1 4//1',
    # Blender-style RGB vertices, texture coordinates, loose edges and points.
    b'o Plate\nv 0 0 0 1 0 0\nv 1 0 0 0 1 0\nv 1 1 0 0 0 1\nv 0 1 0 1 1 1\n'
    b'vt 0 0\nl 1 2\np 3\nf 1/1/ 2/1/ 3/1/ 4/1/',
    # Rhino-style homogeneous vertices with six-place coordinate rounding.
    b'v 0 0 1 1\nv .1 0 1 1\nv .1 .1 1.000001 1\nv 0 .1 1 1\nf 1 2 3 4',
])
def test_cad_exports(data):
    test_mesh_worker('obj',data,18)


@pytest.mark.parametrize('tip,x',[(50,2),(1,95)])
def test_thin_triangle_pick(tip,x):
    script=Path(__file__).parents[1]/'conversation_mesh_worker.js'
    code="""const ctx={self:{}};
    require('node:vm').runInNewContext(require('node:fs').readFileSync(process.argv[1],'utf8'),ctx);
    const vertices=[[0,0,0],[100,0,10],[+process.argv[2],.005,4]];
    const view=[1,0,0,0,-1,0,0,0,1];
    console.log(JSON.stringify(ctx.surfacePoint(100+Number(process.argv[3]),99.95,vertices.flat(),view,1,100,100)));
    """
    u,v,z=json.loads(subprocess.check_output(['node','-e',code,str(script),str(tip),str(x)]))
    assert math.hypot(u-x,v+.05)<1
    assert (u,v,z)==pytest.approx((x,0,x/10))


def test_box_over_a_hole_uses_the_closest_edge_inside_the_box():
    script=Path(__file__).parents[1]/'conversation_mesh_worker.js'
    code="""const ctx={self:{}};
    require('node:vm').runInNewContext(require('node:fs').readFileSync(process.argv[1],'utf8'),ctx);
    const pick=vertices=>ctx.surfacePoint(0,0,vertices.flat(),[1,0,0,0,-1,0,0,0,1],1,0,0,[-3,-2,3,2]);
    console.log(JSON.stringify([pick([[2,-4,1],[2,4,3],[5,0,0]]),pick([[4,0,1],[5,2,3],[5,-1,0]])]));
    """
    assert json.loads(subprocess.check_output(['node','-e',code,str(script)]))==[[2,0,2],None]


def test_obj_cylinder_caps():
    n=48
    lines=[f'v {math.cos(math.tau*i/n):.6f} {math.sin(math.tau*i/n):.6f} {z}'
           for z in (0,1) for i in range(n)]
    for i in range(n):
        a,b=i+1,(i+1)%n+1
        lines.append(f'f {a} {b} {b+n} {a+n}')
    lines.append('f '+' '.join(map(str,range(n,0,-1))))
    lines.append('f '+' '.join(map(str,range(n+1,2*n+1))))
    test_mesh_worker('obj','\n'.join(lines).encode(),9*(2*n+2*(n-2)))


def test_obj_concave_face():
    data=b'v 0 0 0\nv 2 0 0\nv 2 1 0\nv 1 1 0\nv 1 2 0\nv 0 2 0\nf 1 2 3 4 5 6'
    test_mesh_worker('obj',data,'Unsupported OBJ face. Export as triangles.')


def test_worker_buffer_and_stl_limit():
    worker=Path(__file__).parents[1]/'conversation_mesh_worker.js'
    code=r"""global.self={postMessage:m=>console.log(m.error||m.vertices.buffer.byteLength)};
    require(process.argv[1]);
    const buffer=new TextEncoder().encode('# notes\n'.repeat(50000)+'v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3').buffer;
    self.onmessage({data:{format:'obj',buffer}});
    const big=new ArrayBuffer(84+50*1600001),view=new DataView(big);
    view.setUint32(80,1600001,true);
    DataView.prototype.getFloat32=()=>{throw Error('should fail before reading triangles')};
    self.onmessage({data:{format:'stl',buffer:big}})"""
    assert subprocess.check_output(['node','-e',code,str(worker)]).splitlines()==[b'36',b'Mesh too large.']


def synthetic_pointer(js):
    js("""(()=>{
      const canvas=document.querySelector('.conversation-preview canvas');
      canvas.setPointerCapture=()=>{};
      window.pointer=(type,x,y,buttons=1)=>{
        const r=canvas.getBoundingClientRect();
        canvas.dispatchEvent(new PointerEvent(type,{bubbles:true,buttons,pointerId:42,isPrimary:true,
          clientX:r.left+r.width/2+x,clientY:r.top+r.height/2+y}));
      };
      window.settled=()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(draws))));
    })()""")

def test_release_without_capture(cockpit,tmp_path):
    js,wait,_=open_mesh(cockpit,tmp_path,'part.obj',OBJ)
    synthetic_pointer(js)
    js("pointer('pointerdown',0,0);pointer('pointermove',30,15);pointer('pointerup',30,15,0)")
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    before=js("settled()")
    assert js("pointer('pointermove',-20,10,0);settled()")==before
    wait("document.querySelector('.mesh-views').inert")

def test_capture_lost_before_release(cockpit,tmp_path):
    js,wait,_=open_mesh(cockpit,tmp_path,'part.obj',OBJ)
    js.press('.conversation-preview-add-mesh-note')
    js.press('.conversation-mesh-mode')
    synthetic_pointer(js)
    js("settled()")
    js("""pointer('pointerdown',-20,-20);pointer('pointermove',20,20);
          pointer('lostpointercapture',20,20,0);pointer('pointerup',20,20,0)""")
    wait("!!document.querySelector('.conversation-pdf-region-editor:not([hidden])')")
    wait("!!document.querySelector('.mesh-pin')")
    assert js("pinDeck.reader.notes[0].heading.startsWith('3D area')")

def test_pending_snapshot_and_gpu_error(cockpit,tmp_path):
    js,wait,client=open_mesh(cockpit,tmp_path,'part.obj',OBJ)
    js.press('.conversation-preview-add-mesh-note')
    synthetic_pointer(js)
    js("settled()")
    js("pointer('pointerdown',0,0);pointer('pointerup',0,0,0)")
    wait("!!document.querySelector('.conversation-pdf-region-editor:not([hidden])')")
    client.call('Input.insertText',text='Original')
    js.press('.conversation-pdf-region-add')
    js("""const toBlob=HTMLCanvasElement.prototype.toBlob;
          HTMLCanvasElement.prototype.toBlob=function(callback){
            toBlob.call(this,blob=>{window.late=()=>callback(blob)});
          };
          pointer('pointerdown',30,20);pointer('pointerup',30,20,0)""")
    wait("typeof late==='function'")
    js.press('.mesh-pin')
    js("late();settled()")
    assert js("pinDeck.reader.notes.length")==1
    assert js("document.querySelector('.conversation-pdf-region-editor textarea').value")=='Original'
    js.press('.conversation-pdf-region-cancel-note')
    js("""WebGL2RenderingContext.prototype.drawArrays=()=>{throw Error('Draw failed')};
        pointer('pointerdown',30,20);pointer('pointerup',30,20,0)""")
    wait("document.querySelector('.conversation-preview-content').textContent==='Draw failed'")
    assert js("!document.querySelector('.conversation-preview-add-mesh-note,.conversation-mesh-mode')")


def test_remote_mesh_notice(cockpit):
    js,wait,_,_,enable=cockpit
    stable_roster(js)
    enable(count=1)
    js("""conversationView.close();
        OrreryConversationSource.Source.prototype.read=async()=>({
          ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
          events:[{id:'model',kind:'text',role:'assistant',text:'File',
            references:[{id:'a'.repeat(32),label:'part.stl',kind:'file',remote:true}]}]});
        conversationView.open()""")
    wait("!!document.querySelector('.conversation-file')")
    js.press('.conversation-file')
    wait("document.querySelector('.conversation-preview-content')?.textContent==='3D preview is only available for files on this computer.'")


def test_mesh_after_reload(cockpit,tmp_path):
    js,wait,client=open_mesh(cockpit,tmp_path,'part.obj',OBJ)
    old=js('meshFixture.ref.id')
    js.press('.conversation-preview-add-mesh-note')
    synthetic_pointer(js)
    js("settled()")
    js("pointer('pointerdown',0,0);pointer('pointerup',0,0,0)")
    wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText',text='Remember this')
    js.press('.conversation-pdf-region-add')
    js.press('.conversation-preview-close')
    wait("""(async()=>{
        const db=await new Promise(done=>{const r=indexedDB.open('orrery.desktop.pins.v1');r.onsuccess=()=>done(r.result)});
        const rows=await new Promise(done=>{const r=db.transaction('drafts').objectStore('drafts').getAll();r.onsuccess=()=>done(r.result)});
        db.close();return rows.some(r=>r.notes?.[0]?.comment==='Remember this')&&rows.some(r=>r.mesh&&r.blob?.size);
    })()""")
    client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
    js("sessionStorage.clear()")
    reload_page(client,"typeof pinIdentity==='function'&&!window.meshFixture")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    open_mesh(cockpit,tmp_path,'part.obj',None)
    assert js('meshFixture.ref.id')!=old
    wait("!!document.querySelector('.mesh-pin')")
    js.press('.conversation-preview-close')
    js.press('#promptInput')
    client.call('Input.insertText',text='Reloaded')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    assert 'Remember this' in text and 'Model XYZ (' in text and 'Reloaded' in text
    assert js('meshUploads.length')==1


def test_mesh_depth_and_fullscreen(cockpit,tmp_path):
    js,wait,client=open_mesh(cockpit,tmp_path,'ring.obj',raised_ring())
    js("WebGL2RenderingContext.prototype.readPixels=(...args)=>args[6].fill(0)")
    js.press('.conversation-preview-fullscreen')
    wait("!!document.querySelector('.conversation-pdf-full:popover-open')")
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    js("""new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))""")
    assert js("document.querySelector('.mesh-views').inert")
    x,y,size=js("""(()=>{const b=document.querySelector('.conversation-preview canvas').getBoundingClientRect();
        return [b.x+b.width/2,b.y+b.height/2,Math.min(b.width,b.height)]})()""")
    raw=base64.b64decode(client.call('Page.captureScreenshot')['data'])
    image=Image.open(io.BytesIO(raw)).convert('RGB')
    step=.44*size/math.sqrt(51)
    line=[image.getpixel((round(x+i),round(y)))[0] for i in range(round(4*step))]
    assert min(line[round(step)-3:round(step)+4])<.8*line[0]
    assert min(line[round(2*step)-3:round(2*step)+4])>.9*line[round(2*step)]
    js.press('.conversation-preview-close')
    wait("!!document.querySelector('.conversation-preview:not([hidden]) canvas')&&!document.querySelector('.conversation-pdf-full')")
    js.press('.conversation-preview-add-mesh-note')
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    x,y=js("""(()=>{const b=document.querySelector('.conversation-preview canvas').getBoundingClientRect();
        return [b.x+b.width/2+.12*Math.min(b.width,b.height),b.y+b.height/2]})()""")
    _drag(client,x,y,x,y)
    wait("!!document.querySelector('.mesh-pin')")
    assert not js("document.querySelector('.mesh-pin').getAttribute('aria-label').startsWith('Behind')")
    client.call('Input.insertText',text='Check this rim')
    js.press('.conversation-pdf-region-add')
    js.press('.mesh-more')
    js.press('.conversation-mesh-fit')
    wait("document.querySelector('.mesh-views').inert")
    js.press('.mesh-more')
    js.press('[aria-label="View from −Z"]')
    wait("document.querySelector('.mesh-pin')?.getAttribute('aria-label').startsWith('Behind')")
    synthetic_pointer(js)
    js("pointer('pointerdown',0,0);pointer('pointermove',0,320);settled()")
    assert js("document.querySelector('.mesh-pin').getAttribute('aria-label').startsWith('Behind')")
    js("pointer('pointerup',0,320,0)")
    wait("document.querySelector('.mesh-pin')?.getAttribute('aria-label').startsWith('Note')")
    js.press('.mesh-more')
    js.press('.conversation-mesh-fit')
    wait("document.querySelector('.mesh-views').inert")
    js.press('.mesh-more')
    js.press('[aria-label="View from −Z"]')
    wait("document.querySelector('.mesh-pin')?.getAttribute('aria-label').startsWith('Behind')")
    js.press('.mesh-pin')
    wait("document.querySelector('.mesh-pin')?.getAttribute('aria-label').startsWith('Note')")
    assert js("document.querySelector('.conversation-pdf-region-editor textarea').value")=='Check this rim'

def open_mesh(cockpit,tmp_path,name,content,program='codex'):
    store,row,ref=record(tmp_path,name,content)
    meta=store.read(ref['id'],row)
    payload=store.read(ref['id'],row,mesh=meta['mesh_version'])
    js,wait,client,_,enable=cockpit
    client.call("Page.bringToFront")
    stable_roster(js)
    enable(count=1)
    js('conversationView.close()')
    js(f"currentAgents[0].program='{program}'")
    js('window.meshFixture='+json.dumps(dict(ref=ref,meta=dict(meta,ok=True),content=base64.b64encode(payload).decode())))
    js("""(()=>{
      Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
      pinDeck.refresh();
      const prior=window.fetch;
      window.meshUploads=[];
      window.fetch=(url,opts)=>{
        if(String(url).includes('/telemetry/prompt-attachment')){
          meshUploads.push(JSON.parse(opts.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+String(meshUploads.length).repeat(32)+'.png'}));
        }
        return prior(url,opts);
      };
      const proto=OrreryConversationSource.Source.prototype,{ref,meta,content}=meshFixture;
      proto.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
        events:[{id:'model',kind:'text',role:'assistant',text:'show_files',references:[ref]}]});
      const read=proto.reference;
      proto.reference=function(id,opts){
        return read.call({fetcher:async url=>{
          const q=new URL(url,location.href).searchParams;
          if(q.get('ref')!==ref.id)throw Error('Wrong file');
          if(!q.has('mesh'))return Response.json(meta);
          if(q.get('mesh')!==meta.mesh_version)throw Error('Wrong version');
          return new Response(Uint8Array.from(atob(content),c=>c.charCodeAt(0)));
        }},id,opts);
      };
      const gl=WebGL2RenderingContext.prototype,draw=gl.drawArrays;
      window.draws=0;
      gl.drawArrays=function(...args){if(this.canvas.closest('.conversation-preview'))draws++;return draw.apply(this,args)};
      conversationView.open();
    })()""")
    wait("pinDeck.enabled()&&!!document.querySelector('.conversation-file')")
    js("document.querySelector('.conversation-file').click()")
    wait("!!document.querySelector('.conversation-preview-content canvas')||/unavailable|Invalid|failed|unsupported/i.test(document.querySelector('.conversation-preview-content')?.textContent)")
    if js("document.querySelector('.conversation-preview-content').textContent==='WebGL 2 unavailable.'"):
        pytest.skip("WebGL 2 unavailable in this browser")
    assert js("!!document.querySelector('.conversation-preview-content canvas')"),js("document.querySelector('.conversation-preview-content').textContent")
    wait('draws>0')
    return js,wait,client


@pytest.mark.parametrize('program,name,content',[
    ('codex','part.stl',STL),('claude-code','part.obj',OBJ),('antigravity-cli','part.stl',ASCII),
    ('dsh','part.obj',OBJ),('hermes','part.stl',STL)])
def test_mesh_notes(cockpit,tmp_path,program,name,content):
    js,wait,client=open_mesh(cockpit,tmp_path,name,content,program)
    js.press('.conversation-preview-add-mesh-note')
    wait("pinDeck.enabled()&&document.querySelector('.conversation-preview').hasAttribute('data-image-edit')")
    js("window.meshCanvas=document.querySelector('.conversation-preview-content canvas')")
    def box():
        return js("""(async()=>{await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          const b=meshCanvas.getBoundingClientRect();return [b.left+b.width/2,b.top+b.height/2,Math.min(b.width,b.height)]})()""")
    def add(label):
        wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
        client.call('Input.insertText',text=label)
        js.press('.conversation-pdf-region-add')
        wait("document.querySelector('.conversation-pdf-region-editor').hidden")
    x,y,size=box()
    _drag(client,x,y,x+30,y+20)
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    wait("document.querySelector('.mesh-views').inert")
    x,y,size=box()
    x-=.11*size
    if content==ASCII:
        y+=.11*size
    _drag(client,x,y,x,y)
    add('Round here')
    wait("document.querySelectorAll('.mesh-pin').length===1")
    js.press('.conversation-mesh-mode')
    x,y,size=box()
    _drag(client,x-.04*size,y+.04*size,x+.15*size,y+.19*size)
    add('Lower this')
    wait("document.querySelectorAll('.mesh-pin').length===2")
    assert js("[...document.querySelectorAll('.mesh-pin')].map(p=>p.textContent)")==['1','2']
    js.press('.mesh-more')
    js.press('[aria-label="View from +X"]')
    wait("document.querySelector('.mesh-views').inert")
    js.press('.pin-file .pin-preview')
    wait("document.querySelector('.conversation-pdf-region-editor textarea').value==='Round here'")
    js.press('.conversation-pdf-region-cancel-note')
    js.press('#promptInput')
    client.call('Input.insertText',text='Both changes')
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    for label in ['Both changes',str(tmp_path/name),'Round here','Lower this','no units','+Z side, +X to the right']:
        assert label in text,text
    assert text.count('[image:')==2
    assert js('meshUploads.length')==2
    xyz=re.findall(r'Model XYZ \(([^)]+)\)',text)
    assert len(xyz)==2
    for i,coords in enumerate(xyz):
        x,y,z=map(float,coords.split(','))
        raw=base64.b64decode(js(f'meshUploads[{i}].data'))
        image=Image.open(io.BytesIO(raw)).convert('RGB')
        # Independent projection of the coordinates as delivered, back onto the PNG.
        if content==ASCII:
            assert z==0
            x,y,r=x-.5,y-.5,math.sqrt(.5)
        else:
            assert z==2
            r=math.sqrt(50)
        k=.44*min(image.size)/r
        u,v=round(image.width/2+x*k),round(image.height/2-y*k)
        assert (255,181,72) in image.crop((u-2,v-2,u+3,v+3)).getdata()

@pytest.mark.parametrize('name,content',[('part.stl',STL),('part.obj',OBJ)])
def test_mesh_view(cockpit,tmp_path,name,content):
    js,wait,client=open_mesh(cockpit,tmp_path,name,content)
    js("window.meshCanvas=document.querySelector('.conversation-preview-content canvas')")
    assert js("[...document.querySelectorAll('.mesh-span')].map(b=>b.textContent)")==['X 10','Y 10','Z 0']
    x,y=js("(()=>{const r=meshCanvas.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
    n=js("draws")
    _drag(client,x,y,x+30,y+25)
    wait(f'draws>{n}')
    before=js("draws")
    js.press('.mesh-more')
    assert js("document.querySelectorAll('.mesh-views button').length")==8
    js.press('.mesh-more')
    assert js("document.querySelector('.mesh-views').inert")
    assert js("draws")==before
    js.press('.mesh-more')
    js.press('[aria-label="View from +Z"]')
    js.press('.mesh-more')
    js.press('[aria-label="Wireframe"]')
    assert js("document.querySelector('[aria-label=\"Wireframe\"]').getAttribute('aria-pressed')==='true'")
    assert js("(async()=>{const tick=()=>new Promise(requestAnimationFrame);await tick();await tick();const n=draws;await tick();await tick();return draws===n})()")
    js("document.querySelector('.conversation-preview-close').click()")
    wait("meshCanvas.getContext('webgl2').isContextLost()")
