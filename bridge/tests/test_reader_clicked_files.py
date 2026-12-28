"""Local Reader links: no file chip or file read until the operator clicks."""
import asyncio
import base64
import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

import orrery_backend as backend
from conversation_preview import ReferenceStore, PreviewUnavailable, clicked_path, MAX_MESH
from test_conversation_antigravity import SID, step
from test_conversation_providers import claude, dsh, line, make_db, page, row
from test_conversation_show_files_pdf import PDF
from test_mesh_preview import STL
from test_workbook import example
from test_conversation_pdf_edit import pdf_edit, add_note
from test_conversation_review_regressions import cockpit
from test_conversation_image_region_browser import _add_note, _drag
from test_markdown_edit import select, add_quote


def press_path(js,client,selector,*,line_index=0):
    """The bounding box of a wrapped link can have its centre between lines."""
    point=js(f"""(async()=>{{
      const link=document.querySelector({json.dumps(selector)});
      link.scrollIntoView({{block:'nearest',behavior:'instant'}});
      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
      const rects=Array.from(link.getClientRects()).filter(r=>r.width&&r.height);
      const r={line_index}===0?rects[0]:rects.find(r=>r.top>=rects[0].bottom);
      if(!r)return null;
      const x=r.left+r.width/2,y=r.top+r.height/2;
      return link.contains(document.elementFromPoint(x,y))?[x,y]:null;
    }})()""")
    assert point,(selector,line_index)
    for event in ('mousePressed','mouseReleased'):
        client.call('Input.dispatchMouseEvent',type=event,x=point[0],y=point[1],button='left',clickCount=1)


@pytest.mark.parametrize('shared',[True,False])
def test_shown_pdf_from_mail_body(pdf_edit,tmp_path,monkeypatch,shared):
    js,wait,client,*_=pdf_edit
    path=tmp_path/'shown.pdf'
    path.write_bytes(PDF)
    log=tmp_path/'messages.jsonl'
    text=f'ORRERY Mail notification: message #1 from ParentFixture [normal]: Paper. Body (complete; no inbox fetch needed): See {path}'
    log.write_bytes(line(dict(type='response_item',payload=dict(type='message',role='user',
                         content=[dict(type='input_text',text=text)]))))
    bound=dict(row(log,'codex'),name='ReviewFixture',native_session_id='fixture-session')
    event=page(bound)['events'][0]
    assert event['kind']=='mail' and str(path) not in event['text']
    async def roster(request,name):
        return bound
    monkeypatch.setattr(backend,'conversation_bound_row',roster)
    async def reply():
        app=web.Application()
        app[backend.CONVERSATION_REFERENCES_KEY]=ReferenceStore()
        app[backend.TMUX_BIN_KEY]=backend.LegacyTargetBoundary('tmux')
        app.router.add_post('/click',backend.preview_clicked_path)
        async with TestClient(TestServer(app)) as client:
            headers={'Origin':f'http://127.0.0.1:{client.port}','Sec-Fetch-Site':'same-origin'}
            body=dict(path=str(path))
            if hasattr(ReferenceStore,'clicked_reference'):
                body.update(agent=bound['name'],event=event['id'])
            return await (await client.post('/click',json=body,headers=headers)).json()
    result=asyncio.run(reply())
    assert result.get('location')==backend.location_of(path)['location'],result
    monkeypatch.setenv('HOME',str(tmp_path))
    checked=ReferenceStore().read_mail_path(str(path))
    js('window.mailFile='+json.dumps(dict(event=event,result=result,path=str(path),shared=shared,checked=checked)))
    js("""(()=>{
      document.querySelector('.conversation-preview-close').click();conversationView.close();
      const s=OrreryConversationSource.Source.prototype,{event,result,path}=mailFile;
      const chip={id:'a'.repeat(32),label:'shown.pdf',kind:'file',pdf_location:result.location};
      s.read=async agent=>({agent,mode:'cursor',before:'start',after:'end',events:[
        {id:'shown',kind:'tool',role:'assistant',text:'Paper',references:mailFile.shared?[chip]:[]},event]});
      s.mailPathPreview=async value=>{mailFile.request=value;return {...mailFile.checked,media:'m'.repeat(32)}};
      s.probePaths=async texts=>texts.map(t=>t===path?{shown:path,path}:null);
      s.pathPreview=async value=>value===path?result:null;
      conversationView.open();
    })()""")
    wait("!!document.querySelector('.conversation-mail')")
    js("document.querySelector('.conversation-mail').open=true")
    wait("!!document.querySelector('.conversation-mail a[data-local-path]')")
    press_path(js,client,'.conversation-mail a[data-local-path]')
    wait("!!document.querySelector('.conversation-preview iframe')")
    if shared:
        assert js("document.querySelector('.conversation-file').getAttribute('aria-pressed')")=='true'
    else:
        assert js("mailFile.request")==str(path)


def test_message_path_spelling(tmp_path,monkeypatch):
    monkeypatch.setenv('HOME',str(tmp_path))
    path=tmp_path/'a (paper).pdf'
    path.write_bytes(PDF)
    bound=message(tmp_path/'work','Read (~/./a (paper).pdf).')
    assert ReferenceStore().clicked_reference(bound,page(bound)['events'][0]['id'],str(path))['id']


def message(work, text, provider='codex'):
    work.mkdir()
    log=work/'conversation.jsonl'
    if provider=='codex':
        log.write_bytes(line(dict(type='session_meta',payload=dict(cwd=str(work))))+
                        line(dict(type='response_item',payload=dict(type='message',role='assistant',
                                  content=[dict(type='output_text',text=text)]))))
        return dict(row(log,provider),native_session_id='fixture-session')
    if provider=='claude':
        log.write_bytes(line(claude('assistant',[dict(type='text',text=text)],cwd=str(work))))
    elif provider=='antigravity':
        log=work/'antigravity-cli/brain'/SID/'.system_generated/logs/transcript.jsonl'
        log.parent.mkdir(parents=True)
        log.write_bytes(line(step(0,'PLANNER_RESPONSE','MODEL',text)))
        return dict(row(log,provider,SID),history_workspace=str(work))
    elif provider=='dsh':
        import zstandard
        log=work/'session.v4.jsonl.zstd'
        log.write_bytes(zstandard.ZstdCompressor().compress(
            line(dict(type='session',version=4,id='fixture-session',cwd=str(work)))+
            line(dsh('assistant/message',dict(message=dict(role='assistant',content=[dict(type='text',text=text)]))))))
    else:
        log=work/'state.db'
        db=make_db(log)
        db.execute("INSERT INTO messages(id,session_id,role,content,timestamp) VALUES(1,'fixture-session','assistant',?,1793775600)",(text,))
        db.commit()
        db.close()
    return row(log,provider)


@pytest.mark.parametrize('provider',['codex','claude','antigravity','dsh','hermes'])
def test_clicked_pdf_is_bound_to_its_message(tmp_path,provider):
    path=tmp_path/'a paper.pdf'
    bound=message(tmp_path/'work',f'Read <{path}> here.',provider)
    event=page(bound)['events'][0]
    store=ReferenceStore()
    assert not event.get('references')
    path.write_bytes(PDF)
    ref=store.clicked_reference(bound,event['id'],str(path))['id']
    assert not store.document_media
    result=store.read(ref,bound,local_recorded_pdf=True)
    assert result['document_path']==str(path)
    store.media_context(result['media']).origin.verify(bound)
    with pytest.raises(PreviewUnavailable):
        store.read(ref,dict(bound,name='Other'),local_recorded_pdf=True)
    with pytest.raises(PreviewUnavailable):
        store.read(ref,bound,mobile=True)


@pytest.mark.parametrize('suffix,kind,content',[
    ('xlsx','workbook',example(result='4')),('mp4','video',b'\0\0\0\x18ftypisom'),
    ('docx','pdf',b'PK\x03\x04doc'),('pptx','pdf',b'PK\x03\x04slides'),
])
def test_clicked_office_and_video(tmp_path,monkeypatch,suffix,kind,content):
    monkeypatch.setattr('office_preview.convert',lambda data,extension:PDF)
    path=tmp_path/('report.'+suffix)
    path.write_bytes(content)
    bound=message(tmp_path/'work',str(path))
    store=ReferenceStore()
    ref=store.clicked_reference(bound,page(bound)['events'][0]['id'],str(path))
    result=store.read(ref['id'],bound,local_recorded_pdf=True)
    assert (result['kind'],result['document_path'])==(kind,str(path))


def test_click_requires_filename_in_message(tmp_path):
    path=tmp_path/'piece.stl'
    path.write_bytes(STL)
    bound=message(tmp_path/'work',str(tmp_path/'another.stl'))
    with pytest.raises(PreviewUnavailable,match='reference_expired'):
        ReferenceStore().clicked_reference(bound,page(bound)['events'][0]['id'],str(path))


def test_click_rechecks_files_and_record(tmp_path):
    path=tmp_path/'piece.stl'
    link=tmp_path/'alias.stl'
    link.symlink_to(path)
    path.write_bytes(STL)
    bound=message(tmp_path/'work',f'See {path} {link} {tmp_path}/.env {tmp_path}/a.stp')
    store=ReferenceStore()
    event=page(bound)['events'][0]['id']
    for refused in [link,tmp_path/'.env',tmp_path/'unmentioned.pdf']:
        with pytest.raises(PreviewUnavailable):
            store.clicked_reference(bound,event,str(refused))
    (tmp_path/'a.stp').touch()
    step_ref=store.clicked_reference(bound,event,str(tmp_path/'a.stp'))
    with pytest.raises(PreviewUnavailable,match='mesh_step'):
        store.read(step_ref['id'],bound,local_recorded_pdf=True)
    ref=store.clicked_reference(bound,event,str(path))['id']
    def read(**kw):
        return store.read(ref,bound,local_recorded_pdf=True,**kw)
    assert read(mesh=read()['mesh_version'])==STL
    with path.open('wb') as handle:
        handle.truncate(MAX_MESH+1)
    with pytest.raises(PreviewUnavailable,match='preview_too_large'):
        read()
    link.unlink()
    link.write_bytes(STL)
    path.unlink()
    path.symlink_to(link)
    with pytest.raises(PreviewUnavailable):
        read()
    path.unlink()
    path.write_bytes(STL)
    Path(bound['transcript_path']).write_bytes(b'{}\n')
    with pytest.raises(PreviewUnavailable):
        read()


def test_mobile_click_requires_matching_message_and_stays_read_only(tmp_path,monkeypatch):
    path=tmp_path/'report.pdf'
    path.write_bytes(PDF)
    html=tmp_path/'deck.html'
    html.write_text('<main>Slide</main>')
    mesh=tmp_path/'shape.stl'
    mesh.write_bytes(STL)
    bound=message(tmp_path/'work',f'{path} {html} {mesh} /tmp/settings.py')
    other=dict(message(tmp_path/'else','A different conversation'),name='Other')
    async def roster(request,name):
        return other if name=='Other' else bound
    monkeypatch.setattr(backend,'conversation_bound_row',roster)
    async def check():
        app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
        app[backend.CONVERSATION_REFERENCES_KEY]=ReferenceStore()
        app[backend.TMUX_BIN_KEY]=backend.LegacyTargetBoundary('tmux')
        app.router.add_post('/click',backend.preview_clicked_path)
        app.router.add_post('/html',backend.conversation_html)
        app.router.add_get('/preview',backend.serve_conversation_preview)
        async with TestClient(TestServer(app)) as client:
            body=dict(name=bound['name'],event=page(bound)['events'][0]['id'],path=str(path))
            url='/click?mobile=1'
            for bad in [dict(body,name='Other'),dict(body,path='/tmp/settings.py'),
                        dict(body,path=str(tmp_path/'missing.pdf')),dict(body,event='0')]:
                assert (await client.post(url,json=bad)).status==400
            assert (await client.post(url,json=body,headers={'Origin':f'http://127.0.0.1:{client.port}'})).status>=400
            for file,kind in [(path,'pdf'),(mesh,'mesh'),(html,'html')]:
                result=await (await client.post(url,json=dict(body,path=str(file)))).json()
                assert set(result)=={'ok','ref'},result
                query=dict(ref=result['ref'])
                assert (await client.get('/preview',params=query)).status==400
                if kind=='html':
                    assert (await client.post('/html',json=query)).status==200
                    assert (await client.post('/html',json=dict(query,edit={}))).status==400
                    query['html']='1'
                data=await (await client.get('/preview',params=dict(query,mobile='1'))).json()
                assert data.get('kind')==kind,data
    asyncio.run(check())


def test_only_local_reader_can_issue_file_reference(tmp_path,monkeypatch):
    path=tmp_path/'report.pdf'
    path.write_bytes(PDF)
    shortcut=tmp_path/'shortcut.pdf'
    shortcut.symlink_to(path)
    bound=message(tmp_path/'work',f'{path} or {shortcut}')
    async def roster(request,name):
        assert name==bound['name']
        return bound
    monkeypatch.setattr(backend,'conversation_bound_row',roster)
    async def check():
        app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
        app[backend.CONVERSATION_REFERENCES_KEY]=ReferenceStore()
        app[backend.TMUX_BIN_KEY]=backend.LegacyTargetBoundary('tmux')
        app.router.add_post('/click',backend.preview_clicked_path)
        app.router.add_post('/html',backend.conversation_html)
        app.router.add_get('/preview',backend.serve_conversation_preview)
        async with TestClient(TestServer(app)) as client:
            local={'Origin':f'http://127.0.0.1:{client.port}','Sec-Fetch-Site':'same-origin'}
            body=dict(path=str(path),event=page(bound)['events'][0]['id'],agent=bound['name'])
            for route,headers in [('/click?mobile=1',local),('/click',{'Origin':'https://example.invalid'})]:
                assert (await client.post(route,json=body,headers=headers)).status>=400
            result=await (await client.post('/click',json=body,headers=local)).json()
            ref=result['reference']['id']
            data=await (await client.get('/preview',params={'ref':ref},headers=local)).json()
            assert data['kind']=='pdf' and data['document_path']==str(path)
            # Without a fresh grant the Reader can still match an existing chip.
            for denied in [dict(body,path=str(shortcut)),dict(body,event='0')]:
                answer=await (await client.post('/click',json=denied,headers=local)).json()
                assert answer==dict(ok=True,kind='pdf',location=data['location'])
            html=tmp_path/'slides.html'
            html.write_text('<main>Slide</main>')
            alias=tmp_path/'shortcut.html'
            alias.symlink_to(html)
            for payload,expected in [(dict(path=str(html)),200),(dict(path=str(alias)),200),
                                     (dict(path=str(html),edit={}),400)]:
                assert (await client.post('/html',json=payload,headers=local)).status==expected
    asyncio.run(check())


@pytest.mark.parametrize('suffix,line_index',[('pdf',0),('md',0),('png',0),('stl',0),('pdf',1)],
                         ids=['pdf','md','png','stl','pdf-second-line'])
def test_body_path_notes(pdf_edit,tmp_path,suffix,line_index):
    """Real Reader and store, isolated transport and synthetic PDF pages."""
    js,wait,client,drag,_=pdf_edit
    path=tmp_path/('outside.'+suffix)
    if line_index:
        path=tmp_path/('wrapped-'*16)/path.name
        path.parent.mkdir()
    if suffix=='png':
        Image.new('RGB',(500,300),'blue').save(path)
    else:
        path.write_bytes({'md':b'# Report\n\nReview these results.', 'pdf':PDF, 'stl':STL}[suffix])
    bound=message(tmp_path/'work','See '+str(path))
    event=page(bound)['events'][0]
    store=ReferenceStore()
    fixture=dict(path=str(path),event=event)
    if suffix in ('pdf','stl'):
        ref=store.clicked_reference(bound,event['id'],str(path))
        data=store.read(ref['id'],bound,local_recorded_pdf=True)
        fixture.update(ref=ref,data=data)
        if suffix=='stl':
            raw=store.read(ref['id'],bound,local_recorded_pdf=True,mesh=data['mesh_version'])
            fixture['bytes']=base64.b64encode(raw).decode()
    else:
        fixture['data']=clicked_path(str(path),store)
    js("window.fixture="+json.dumps(fixture))
    js("""(()=>{
      document.querySelector('.conversation-preview-close').click();
      conversationView.close();
      const s=OrreryConversationSource.Source.prototype,request=s.pathRequest;
      const {path,event,data,ref,bytes}=fixture;
      window.clicks=[];
      s.read=async agent=>({agent,mode:'cursor',before:'start',after:'end',events:[event]});
      s.probePaths=async texts=>texts.map(t=>t===path?{shown:path,path}:null);
      s.pathRequest=async(url,body,opts)=>{
        if(url==='/telemetry/conversation/path-image'){
          clicks.push(body);
          return ref?{ok:true,reference:ref}:data;
        }
        if(body.media===data.media)body={...body,media:'m'.repeat(32)};
        return request(url,body,opts);
      };
      s.reference=async(id,opts)=>id!==ref.id?null:opts?.mesh?
        Uint8Array.from(atob(bytes),c=>c.charCodeAt(0)).buffer:data;
      s.documentMedia=async({media})=>({url:'/telemetry/conversation/markdown-media?media='+media,mime:data.mime});
      s.imageRegion=async body=>({ok:body.path===path&&body.image_version===data.image_version});
      conversationView.open();
    })()""")
    link='.conversation-event a[data-local-path]'
    wait(f"!!document.querySelector('{link}')")
    assert js('clicks')==[]
    press_path(js,client,link,line_index=line_index)
    wait('clicks.length>0')
    expected=dict(path=str(path))
    if suffix in ('pdf','stl'):
        expected.update(agent='ReviewFixture',event=event['id'])
    assert js('clicks')==[expected]
    if suffix=='pdf':
        js.press('.conversation-preview-add-pdf-note')
        wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth>0")
        drag(1,(1000,1000),(4000,3100))
        wait("document.querySelector('.conversation-pdf-region-editor textarea')!==null")
        add_note(js,wait,'Check this area',1)
    elif suffix=='md':
        js.press('.conversation-preview-edit-markdown')
        select(js,'Review these results.')
        add_quote(js,wait,'Check these results')
    elif suffix=='png':
        js.press('.conversation-preview-add-image-note')
        wait("!!document.querySelector('.conversation-preview[data-image-edit]')")
        _add_note(js,wait,client)
    else:
        wait("!!document.querySelector('.conversation-preview-add-mesh-note')")
        js.press('.conversation-preview-add-mesh-note')
        js.press('.mesh-more')
        js.press('[aria-label="View from +Z"]')
        x,y=js("""(()=>{const b=document.querySelector('.conversation-preview canvas').getBoundingClientRect();
          return [b.left+b.width/2-.11*Math.min(b.width,b.height),b.top+b.height/2]})()""")
        _drag(client,x,y,x,y)
        wait("document.activeElement===document.querySelector('.conversation-pdf-region-editor textarea')")
        client.call('Input.insertText',text='Check the surface')
        js.press('.conversation-pdf-region-add')
        wait("!!document.querySelector('.mesh-pin')")
    wait("document.querySelectorAll('.pin-line').length===1")
