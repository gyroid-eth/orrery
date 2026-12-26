"""Recorded references only; no provider files, browser path grants or OS reveal."""
import base64
import io
import json
import os
import random
import sys
import tempfile
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conversation_artifacts import extract_artifacts
from conversation_images import remember_saved
from conversation_preview import MAX_HTML, MAX_IMAGE, MOBILE_IMAGE_BYTES, MOBILE_IMAGE_PIXELS, ReferenceStore, PreviewUnavailable


def call(name, arguments=None, input=None):
    return dict(type='response_item', payload=dict(type='custom_tool_call' if input is not None else 'function_call',
        name=name, arguments=json.dumps(arguments), input=input))


def setup(tmp_path, item, **options):
    transcript=tmp_path/'bound.jsonl'
    header=dict(type='session_meta',payload=dict(cwd=str(tmp_path)))
    first=(json.dumps(header)+'\n').encode()
    transcript.write_bytes(first+(json.dumps(item)+'\n').encode())
    row=dict(name='FixtureAgent',program='codex',history_binding='bound',transcript_path=str(transcript),native_session_id='fixture')
    store=ReferenceStore(**options)
    with transcript.open('rb') as stream:
        event={'id':str(len(first))}
        store.decorate(row,stream,event)
    return store,row,event


def preview(store,row,event,index=0):
    return store.read(event['references'][index]['id'],row)


def test_os_tmp_image_alias_gets_a_reference(tmp_path):
    """OS の /tmp 別名だけを許可し、固定した記録から画像を読める。"""
    with tempfile.TemporaryDirectory(dir='/tmp') as folder:
        image=Path(folder)/'shown.png'
        Image.new('RGB',(12,9)).save(image)
        item=dict(type='event_msg',payload=dict(type='item_completed',item=dict(
            type='McpToolCall',server='orrery-mail',tool='show_files',status='completed',
            arguments={'paths':[str(image)]})))
        store,row,event=setup(tmp_path,item)
        assert event['references'][0]['kind']=='image'
        assert preview(store,row,event)['kind']=='image'


@pytest.mark.parametrize('tool',['mcp__orrery_mail__show_files','Read'])
def test_only_a_previewable_note_says_where_it_is(tmp_path,tool):
    for name in ('note.md','plot.py'):(tmp_path/name).write_text('x',encoding='utf-8')
    for name,where in (('note.md',str(tmp_path/'note.md')),('plot.py',None)):
        arguments={'paths':[name]} if tool!='Read' else {'file_path':str(tmp_path/name)}
        _,_,event=setup(tmp_path,call(tool,arguments))
        assert [ref.get('file') for ref in event['references']]==[where]


def test_user_symlink_under_tmp_is_still_denied(tmp_path):
    """OS の別名の先にある利用者の symlink は許可しない。"""
    with tempfile.TemporaryDirectory(dir='/tmp') as folder:
        root=Path(folder);image=root/'image.png';Image.new('RGB',(12,9)).save(image)
        link=root/'user-link.png';link.symlink_to(image.resolve())
        item=dict(type='event_msg',payload=dict(type='item_completed',item=dict(
            type='McpToolCall',server='orrery-mail',tool='show_files',status='completed',
            arguments={'paths':[str(link)]})))
        store,row,event=setup(tmp_path,item)
        assert not event.get('references')
        with pytest.raises(PreviewUnavailable):store.policy(str(link),tmp_path,shown=True)


def test_structured_paths_and_recorded_diff_never_parse_shell_or_free_text():
    patch='*** Begin Patch\n*** Update File: src/main.py\n@@\n-old\n+new\n*** End Patch'
    result=extract_artifacts(call('apply_patch',input=patch))
    assert result['paths']==['src/main.py']
    assert '-old\n+new' in result['diff']
    assert result['diff_status']=='Recorded edit request · outcome unconfirmed'
    assert extract_artifacts(call('exec_command',{'cmd':'cat /tmp/not-a-reference'}))['paths']==[]
    assert extract_artifacts(dict(type='response_item',payload=dict(type='message',role='assistant',content='open /tmp/a')))['paths']==[]


def test_static_exec_wrapper_supports_literals_without_evaluating_javascript():
    patch='*** Begin Patch\n*** Add File: a.txt\n+hello\n*** End Patch'
    js='await tools.apply_patch('+json.dumps(patch)+'); await tools.view_image({path:"images/plot.png"});'
    result=extract_artifacts(call('functions.exec',input=js))
    assert result['paths']==['a.txt','images/plot.png']
    assert extract_artifacts(call('functions.exec',input='"tools.view_image({path:\"fake\"})"; tools.view_image({path:computed});'))['paths']==[]
    assert extract_artifacts(call('functions.exec',input='tools.view_image({path:`${evil()}`})'))['paths']==[]
    assert extract_artifacts(call('functions.exec',input='other.tools.view_image({path:"fake"});'))['paths']==[]
    assert extract_artifacts(call('functions.exec',input='nottools.view_image({path:"fake"});'))['paths']==[]
    assert extract_artifacts(call('functions.exec',input='const regex=/tools.view_image({path:"fake"})/;'))['paths']==[]


def test_reference_is_opaque_bound_and_rechecks_original_record(tmp_path):
    (tmp_path/'a.txt').write_text('current text')
    store,row,event=setup(tmp_path,call('read_file',{'path':'a.txt'}))
    assert 'a.txt' not in event['references'][0]['id']
    assert event['references'][0]['label']=='a.txt'
    assert preview(store,row,event)['text']=='current text'
    with pytest.raises(PreviewUnavailable): store.read('a.txt',row)
    with pytest.raises(PreviewUnavailable): store.read(event['references'][0]['id'],dict(row,native_session_id='other'))
    transcript=Path(row['transcript_path'])
    transcript.write_bytes(transcript.read_bytes().replace(b'a.txt',b'b.txt'))
    with pytest.raises(PreviewUnavailable): preview(store,row,event)


def test_html_reference_has_separate_desktop_path_and_mobile_body(tmp_path):
    path = tmp_path / ('x' * 170 + '.HTML')
    body = '<!doctype html><!--' + 'x' * (3584 * 1024) + '-->'
    path.write_text(body, encoding='utf-8')
    store, row, event = setup(tmp_path, call('read_file', {'path': path.name}))
    reference = event['references'][0]
    assert reference['format'] == 'html'
    assert len(reference['html_location']) == 64
    assert 'file' not in reference
    with pytest.raises(PreviewUnavailable, match='preview_text_too_large'):
        store.read(reference['id'], row)
    result = store.read(reference['id'], row, mobile=True, html=True)
    assert (result['kind'], result['mime'], result['text']) == ('html', 'text/html', body)

    path.write_bytes(b'x' * (MAX_HTML + 1))
    assert store.read(reference['id'], row, reveal=True, html=True) == path
    with pytest.raises(PreviewUnavailable, match='preview_too_large'):
        store.read(reference['id'], row, mobile=True, html=True)

    note = tmp_path / 'note.txt'
    note.write_text('ordinary text')
    store, row, event = setup(tmp_path, call('read_file', {'path': note.name}))
    with pytest.raises(PreviewUnavailable, match='preview_type_denied'):
        store.read(event['references'][0]['id'], row, mobile=True, html=True)


@pytest.mark.parametrize('name',['auth.json','token.txt','api_key.md','secrets/config.txt','credentials.yaml','private/notes.txt'])
def test_secret_like_names_are_previewed(tmp_path,name):
    # The owner decides; names alone never hide a recorded workspace file.
    path=tmp_path/name;path.parent.mkdir(exist_ok=True);path.write_text('fixture body')
    store,row,event=setup(tmp_path,call('read_file',{'path':name}))
    assert event['references'][0]['label']==Path(name).name
    assert preview(store,row,event)['text']=='fixture body'


def test_containment_symlinks_hardlinks_fifo_and_late_swaps(tmp_path):
    root=tmp_path/'workspace';root.mkdir()
    outside=tmp_path/'outside.txt';outside.write_text('OUTSIDE')
    for name in ['../outside.txt',str(outside),'https://example.test/a.png']:
        store,row,event=setup(root,call('read_file',{'path':name}))
        assert not event.get('references')
    (root/'a.txt').write_text('safe')
    store,row,event=setup(root,call('read_file',{'path':'a.txt'}))
    (root/'a.txt').unlink();(root/'a.txt').symlink_to(outside)
    with pytest.raises(PreviewUnavailable): preview(store,row,event)
    (root/'a.txt').unlink();os.link(outside,root/'a.txt')
    with pytest.raises(PreviewUnavailable): preview(store,row,event)
    (root/'a.txt').unlink();os.mkfifo(root/'a.txt')
    with pytest.raises(PreviewUnavailable): preview(store,row,event)


def test_text_limit_mime_verbatim_text_and_recorded_diff_not_disk(tmp_path):
    (tmp_path/'a.txt').write_text('sk-proj-'+'x'*40+'\ncurrent disk')
    patch='*** Begin Patch\n*** Update File: a.txt\n@@\n-old recorded\n+new recorded\n*** End Patch'
    item=call('apply_patch',input=patch)
    store,row,event=setup(tmp_path,item)
    assert '-old recorded\n+new recorded' in event['diff']
    assert 'current disk' not in event['diff']
    result=preview(store,row,event)
    assert result['text']=='sk-proj-'+'x'*40+'\ncurrent disk'
    (tmp_path/'a.txt').write_text('x'*(128*1024+1))
    with pytest.raises(PreviewUnavailable): preview(store,row,event)
    (tmp_path/'a.txt').write_bytes(b'\x89PNG\x00not text')
    with pytest.raises(PreviewUnavailable): preview(store,row,event)


def test_raster_reencoded_and_explicit_image_root_is_not_text_grant(tmp_path):
    workspace=tmp_path/'work';workspace.mkdir()
    images=tmp_path/'images';images.mkdir()
    target=images/'plot.png';Image.new('RGB',(12,9),'teal').save(target)
    store,row,event=setup(workspace,call('view_image',{'path':str(target)}),image_roots=[str(images)])
    result=preview(store,row,event)
    assert result['mime']=='image/png' and result['width']==12 and result['height']==9
    assert Image.open(io.BytesIO(base64.b64decode(result['data']))).size==(12,9)
    target.write_text('<svg onload="evil()"/>')
    with pytest.raises(PreviewUnavailable): preview(store,row,event)
    (images/'file.txt').write_text('not granted')
    store,row,event=setup(workspace,call('read_file',{'path':str(images/'file.txt')}),image_roots=[str(images)])
    assert not event.get('references')


def test_phone_sized_jpeg_previews_fit_both_readers(tmp_path):
    size=(4096,2304)
    path=tmp_path/'photo.jpg'
    photo=Image.frombytes('RGB',size,random.Random(42).randbytes(3*size[0]*size[1]))
    exif=Image.Exif()
    exif[270]='fixture metadata'
    photo.save(path,quality=20,exif=exif)
    assert path.stat().st_size<2*1024*1024
    remember_saved(path)
    store=ReferenceStore()
    desktop=store.read_input(dict(kind='saved',path=str(path)),None)
    mobile=store.read_file(path,mobile=True)
    for preview,limit in [(desktop,MAX_IMAGE),(mobile,MOBILE_IMAGE_BYTES)]:
        data=base64.b64decode(preview['data'])
        assert len(data)<=limit
        with Image.open(io.BytesIO(data)) as decoded:
            assert decoded.format=='PNG' and not decoded.info
            assert decoded.size==(preview['width'],preview['height'])
            assert decoded.width<size[0] and decoded.height<size[1]
    assert mobile['width']*mobile['height']<=MOBILE_IMAGE_PIXELS


def test_thumbnail_checks_source_pixel_limit_before_resizing():
    store=ReferenceStore(max_pixels=16_000_000)
    for size in [(4000,4000),(4000,4001)]:
        source=io.BytesIO()
        Image.new('RGB',size).save(source,format='PNG')
        if size==(4000,4000):
            result=store.raster(source.getvalue(),thumbnail=True)
            assert Image.open(io.BytesIO(base64.b64decode(result['data']))).size==(200,200)
        else:
            with pytest.raises(PreviewUnavailable,match='preview_too_large'):
                store.raster(source.getvalue(),thumbnail=True)


def test_oversized_pixels_and_bounded_reference_store(tmp_path):
    Image.new('RGB',(100,100)).save(tmp_path/'plot.png')
    store,row,event=setup(tmp_path,call('view_image',{'path':'plot.png'}),max_pixels=99)
    with pytest.raises(PreviewUnavailable): preview(store,row,event)
    store,row,event=setup(tmp_path,call('view_image',{'path':'plot.png'}),max_refs=1)
    assert preview(store,row,event)['kind']=='image'
    first=event['references'][0]['id']
    store.refs['newer']=dict(key='newer');store.by_key['newer']='newer';store.prune()
    assert list(store.refs)==['newer'] and store.by_key=={'newer':'newer'} and first not in store.refs
    with pytest.raises(PreviewUnavailable): preview(store,row,event)


def test_remote_html_stays_inert_and_secret_named_diff_is_shown_verbatim(tmp_path):
    patch='*** Begin Patch\n*** Add File: .env\n+NOTE=visible\n+api_key=hidden\n*** End Patch'
    result=extract_artifacts(call('apply_patch',input=patch))
    assert result['paths']==['.env'] and '+NOTE=visible' in result['diff'] and '+api_key=hidden' in result['diff']
    store,row,event=setup(tmp_path,call('view_image',{'path':'https://example.test/image.png'}))
    assert not event.get('references')


def test_diff_budget_and_absolute_display_labels_are_bounded():
    patch='*** Begin Patch\n*** Update File: /Users/example/project/a.py\n@@\n-old\n+new\n'+' context\n'*10000+'*** End Patch'
    result=extract_artifacts(call('apply_patch',input=patch))
    assert result['paths']==['/Users/example/project/a.py']
    assert '/Users/' not in result['diff']
    assert len(result['diff'])<=48*1024
    deletion=extract_artifacts(call('apply_patch',input='*** Begin Patch\n*** Delete File: a.txt\n*** End Patch'))
    assert '+++ /dev/null' in deletion['diff'] and 'original content unavailable' in deletion['diff']


def test_directory_symlink_swap_and_changed_file_during_read_fail_closed(tmp_path,monkeypatch):
    folder=tmp_path/'folder';folder.mkdir();(folder/'a.txt').write_text('safe')
    store,row,event=setup(tmp_path,call('read_file',{'path':'folder/a.txt'}))
    outside=tmp_path/'outside';outside.mkdir();(outside/'a.txt').write_text('other')
    folder.rename(tmp_path/'old');folder.symlink_to(outside,target_is_directory=True)
    with pytest.raises(PreviewUnavailable):preview(store,row,event)
    folder.unlink();(tmp_path/'old').rename(folder)
    original=os.read
    def read_then_swap(fd,size):
        data=original(fd,size)
        (folder/'a.txt').unlink();(folder/'a.txt').write_text('swapped')
        return data
    monkeypatch.setattr(os,'read',read_then_swap)
    with pytest.raises(PreviewUnavailable):preview(store,row,event)


def test_reference_cap_and_record_inode_replacement(tmp_path):
    (tmp_path/'a.txt').write_text('a');(tmp_path/'b.txt').write_text('b')
    js='tools.read_file({path:"a.txt"});tools.read_file({path:"b.txt"});'
    store,row,event=setup(tmp_path,call('functions.exec',input=js),max_refs=1)
    assert len(store.refs)==1
    with pytest.raises(PreviewUnavailable):preview(store,row,event,0)
    assert preview(store,row,event,1)['text']=='b'
    transcript=Path(row['transcript_path']);data=transcript.read_bytes()
    transcript.rename(tmp_path/'old.jsonl');transcript.write_bytes(data)
    with pytest.raises(PreviewUnavailable):preview(store,row,event,1)


def test_relative_reference_cannot_move_when_workspace_header_changes(tmp_path):
    one=tmp_path/'one';two=tmp_path/'two';one.mkdir();two.mkdir()
    (one/'a.txt').write_text('first');(two/'a.txt').write_text('other')
    store,row,event=setup(one,call('read_file',{'path':'a.txt'}))
    transcript=Path(row['transcript_path'])
    original=transcript.read_bytes()
    transcript.write_bytes(original.replace(str(one).encode(),str(two).encode()))
    with pytest.raises(PreviewUnavailable):preview(store,row,event)


def test_api_accepts_only_server_ids_and_rechecks_live_binding(tmp_path,monkeypatch):
    import asyncio
    from aiohttp import ClientSession,web
    import orrery_backend as backend
    from test_conversation_history import start
    async def main():
        (tmp_path/'a.txt').write_text('safe fixture')
        store,row,event=setup(tmp_path,call('read_file',{'path':'a.txt'}))
        async def agents(request):return web.json_response({'agents':[row]})
        upstream=web.Application();upstream.router.add_get('/api/agents',agents)
        runner,origin=await start(upstream);monkeypatch.setattr(backend,'DASHBOARD_URL',origin)
        app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
        app[backend.HTTP_SESSION_KEY]=ClientSession();app[backend.TMUX_BIN_KEY]=object()
        app[backend.CONVERSATION_REFERENCES_KEY]=store
        app.router.add_get('/telemetry/conversation',backend.serve_conversation)
        app.router.add_get('/telemetry/conversation/preview',backend.serve_conversation_preview)
        app.router.add_post('/telemetry/conversation/reveal',backend.reveal_conversation_reference)
        server,url=await start(app)
        revealed=[];monkeypatch.setattr(backend,'reveal_in_finder',lambda path:revealed.append(str(path)) or 'file')
        try:
            async with ClientSession() as client:
                async with client.get(url+'/telemetry/conversation?agent=FixtureAgent') as response:
                    page=await response.json();assert response.status==200
                ref=page['events'][0]['references'][0]['id']
                for query in ['path=a.txt','ref='+ref+'&path=a.txt','ref='+ref+'&ref='+ref]:
                    async with client.get(url+'/telemetry/conversation/preview?'+query) as response:assert response.status==400
                async with client.get(url+'/telemetry/conversation/preview?ref='+ref) as response:
                    data=await response.json();assert response.status==200 and data['text']=='safe fixture'
                    assert response.headers['Cache-Control']=='no-store'
                assert not revealed
                async with client.post(url+'/telemetry/conversation/reveal',json={'ref':ref}) as response:assert response.status==200
                assert revealed==[str(tmp_path/'a.txt')]
                async with client.post(url+'/telemetry/conversation/reveal',json={'ref':ref,'path':'a.txt'}) as response:assert response.status==400
                row['native_session_id']='replaced'
                async with client.get(url+'/telemetry/conversation/preview?ref='+ref) as response:
                    data=await response.json();assert response.status==400 and 'safe fixture' not in str(data)
                row['native_session_id']='fixture'
                original=store.read
                def rebind_during_read(*args,**kwargs):
                    result=original(*args,**kwargs);row['native_session_id']='changed-mid-read';return result
                monkeypatch.setattr(store,'read',rebind_during_read)
                async with client.get(url+'/telemetry/conversation/preview?ref='+ref) as response:
                    data=await response.json();assert response.status==400 and 'safe fixture' not in str(data)
                async with client.get(url+'/telemetry/conversation/preview?ref='+ref,headers={'Origin':'https://example.test'}) as response:assert response.status==403
        finally:
            await server.cleanup();await app[backend.HTTP_SESSION_KEY].close();await runner.cleanup()
    asyncio.run(main())


def test_thumbnail_uses_the_same_reference_and_binding_as_full_preview(tmp_path,monkeypatch):
    """縮小も同じ記録の許可を使い、path や別会話への切替えで取得できない。"""
    import asyncio
    from aiohttp import ClientSession,web
    import orrery_backend as backend
    from test_conversation_history import start
    Image.new('RGB',(800,500),'#548eae').save(tmp_path/'figure.png')
    store,row,event=setup(tmp_path,call('mcp__orrery_mail__show_files',{'paths':['figure.png']}))
    async def main():
        async def agents(request):return web.json_response({'agents':[row]})
        upstream=web.Application();upstream.router.add_get('/api/agents',agents)
        runner,origin=await start(upstream);monkeypatch.setattr(backend,'DASHBOARD_URL',origin)
        app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
        app[backend.HTTP_SESSION_KEY]=ClientSession();app[backend.TMUX_BIN_KEY]=object()
        app[backend.CONVERSATION_REFERENCES_KEY]=store
        app.router.add_get('/telemetry/conversation/preview',backend.serve_conversation_preview)
        server,url=await start(app)
        ref=event['references'][0]['id'];query='/telemetry/conversation/preview?ref='+ref
        try:
            async with ClientSession() as client:
                for suffix,size,dimensions in [
                    ('&thumbnail=1',(320,200),(800,500)), ('',(800,500),(800,500)),
                    ('&mobile=1&thumbnail=1',(320,200),(320,200)),
                ]:
                    async with client.get(url+query+suffix) as response:
                        data=await response.json();assert response.status==200
                        assert response.headers['Cache-Control']=='no-store'
                        assert (data['width'],data['height'])==dimensions
                        assert Image.open(io.BytesIO(base64.b64decode(data['data']))).size==size
                for suffix in ['&thumbnail=2','&thumbnail=1&thumbnail=1','&thumbnail=1&path=figure.png',
                               '&mobile=0','&mobile=1&mobile=1']:
                    async with client.get(url+query+suffix) as response:assert response.status==400
                row['native_session_id']='replaced'
                async with client.get(url+query+'&thumbnail=1') as response:
                    data=await response.json();assert response.status==400 and 'data' not in data
        finally:
            await server.cleanup();await app[backend.HTTP_SESSION_KEY].close();await runner.cleanup()
    asyncio.run(main())


@pytest.mark.parametrize('suffix,header,mime',[
    ('mp4',b'\0\0\0\x18ftypisom','video/mp4'),
    ('mov',b'\0\0\0\x18ftypqt  ','video/quicktime'),
    ('webm',b'\x1a\x45\xdf\xa3\x42\x82\x84webm','video/webm'),
])
def test_shown_video_uses_verified_media_grant(tmp_path,suffix,header,mime):
    path=tmp_path/('clip.'+suffix)
    path.write_bytes(header)
    store,row,event=setup(tmp_path,call('mcp__orrery_mail__show_files',{'paths':[path.name]}))
    for mobile in (False,True):
        result=store.read(event['references'][0]['id'],row,mobile=mobile)
        assert result['kind']=='video' and result['mime']==mime and 'data' not in result
        grant=store.media_context(result['media'])
        assert grant.path==path and (grant.origin is not None)==mobile
        if mobile:store.open_phone_media(result['media'],row)
    path.write_bytes(b'not video')
    with pytest.raises(PreviewUnavailable):preview(store,row,event)


def test_gif_playback_strips_metadata_and_keeps_timing(tmp_path):
    path=tmp_path/'animation.gif'
    Image.new('RGB',(12,8),'red').save(path,save_all=True,loop=0,duration=[100,200],
        append_images=[Image.new('RGB',(12,8),'blue')],comment=b'private')
    store,row,event=setup(tmp_path,call('mcp__orrery_mail__show_files',{'paths':[path.name]}))
    for mobile in (False,True):
        result=store.read(event['references'][0]['id'],row,mobile=mobile)
        assert result['mime']=='image/png'
        with Image.open(io.BytesIO(base64.b64decode(result['data']))) as gif:
            assert gif.n_frames==2 and gif.info['loop']==0 and 'comment' not in gif.info
            assert gif.info['duration']==100
            gif.seek(1)
            assert gif.info['duration']==200


def test_reader_video_requires_pinned_record_and_workspace(tmp_path):
    from test_conversation_markdown_references import codex_history, codex_message, history_with_images
    from conversation_preview import MAX_VIDEO
    root=tmp_path/'project';root.mkdir()
    path=root/'clip.mp4';path.write_bytes(b'\0\0\0\x18ftypisom')
    link=root/'alias.mp4';link.symlink_to(path)
    outside=tmp_path/'other.mp4';outside.write_bytes(path.read_bytes())
    row=codex_history(root,codex_message(f'![movie](<{path}>)\n{link}\n{outside}'))
    store=ReferenceStore()
    event,=history_with_images(row,store)
    ref,=event['references']
    assert ref['target']==str(path)
    assert store.read(ref['id'],row,mobile=True)['kind']=='video'
    with pytest.raises(PreviewUnavailable):store.read(ref['id'],row,thumbnail=True)
    with path.open('ab') as file:file.truncate(MAX_VIDEO+1)
    with pytest.raises(PreviewUnavailable,match='preview_too_large'):store.read(ref['id'],row)
    path.unlink();path.symlink_to(outside)
    with pytest.raises(PreviewUnavailable):store.read(ref['id'],row)


def test_eight_video_paths_do_not_displace_a_reader_image(tmp_path):
    from test_conversation_markdown_references import codex_history, codex_message, history_with_images
    clips=[tmp_path/f'clip-{i}.mp4' for i in range(8)]
    for path in clips:path.write_bytes(b'\0\0\0\x18ftypisom')
    chart=tmp_path/'chart.png'
    Image.new('RGB',(3,2)).save(chart)
    row=codex_history(tmp_path,codex_message('\n'.join(map(str,[*clips,chart]))))
    store=ReferenceStore()
    event,=history_with_images(row,store)
    assert len(event['references'])==8
    item,=event['markdown_images']
    assert item['target']==str(chart)
    assert store.read(item['id'],row)['mime']=='image/png'


def test_static_4k_gif_uses_normal_image_budget(tmp_path):
    path=tmp_path/'still.gif'
    size=(3840,2160)
    still=Image.new('P',size,0)
    still.save(path)
    store=ReferenceStore()
    result=store.read_file(path)
    assert result['mime']=='image/png' and (result['width'],result['height'])==size
    still.save(path,save_all=True,append_images=[Image.new('P',size,1)],duration=100)
    result=store.read_file(path)
    assert result['width']*result['height']*2<=16_000_000


def test_phone_animation_on_both_readers(tmp_path):
    path=tmp_path/'ui.gif'
    frames=[Image.new('RGB',(390,844),(i*8,0,0)) for i in range(31)]
    frames[0].save(path,save_all=True,append_images=frames[1:],duration=80,loop=0)
    for mobile in (False,True):
        result=ReferenceStore().read_file(path,mobile=mobile)
        with Image.open(io.BytesIO(base64.b64decode(result['data']))) as image:
            assert image.size==(390,844) and image.n_frames==31


def test_animation_retries_over_budget(tmp_path,monkeypatch):
    path=tmp_path/'noise.gif'
    random_bytes=random.Random(42).randbytes
    frames=[Image.frombytes('L',(256,256),random_bytes(65536)) for _ in range(4)]
    frames[0].save(path,save_all=True,append_images=frames[1:],duration=120,loop=0)
    monkeypatch.setattr('conversation_preview.MOBILE_IMAGE_BYTES',65536)
    data=base64.b64decode(ReferenceStore().read_file(path,mobile=True)['data'])
    assert len(data)<=65536
    with Image.open(io.BytesIO(data)) as image:
        assert image.width<256 and image.n_frames==4 and image.info['duration']==120


def animation_facts(data):
    with Image.open(io.BytesIO(data)) as image:
        total=0
        for index in range(image.n_frames):
            image.seek(index)
            total+=image.info['duration']
        return image.size,image.n_frames,round(total)


@pytest.mark.parametrize('mobile',[False,True])
def test_screen_recording_over_the_pixel_limit_plays_at_a_readable_size(mobile):
    path=Path(__file__).resolve().parents[2]/'docs/images/guides/switch-model.gif'
    assert animation_facts(path.read_bytes())==((1088,680),96,20200)
    data=base64.b64decode(ReferenceStore().read_file(path,mobile=mobile)['data'])
    (width,height),frames,total=animation_facts(data)
    assert width>=700 and total==20200
    # The phone relay refuses more than this.
    assert len(data)<=MOBILE_IMAGE_BYTES and 24<=frames and frames*width*height<=16_000_000


def recording(count,*,clear=False):
    """Noisy enough to need a retry, in a few colors like a screen."""
    rng=random.Random(7)
    frames=[]
    for _ in range(count):
        frame=Image.frombytes('P',(200,100),bytes(rng.choices(range(4),k=20000)))
        frame.putpalette([0,0,0,250,250,250,200,60,40,40,90,200])
        if clear:frame.info['transparency']=2
        frames.append(frame)
    source=io.BytesIO()
    options={'transparency':2,'disposal':2} if clear else {}
    frames[0].save(source,'GIF',save_all=True,append_images=frames[1:],duration=120,loop=0,**options)
    return source.getvalue()


@pytest.mark.parametrize('limit,frames',[(170_000,20),(85_000,10)])
def test_animation_over_the_byte_limit_keeps_its_size_and_length(monkeypatch,limit,frames):
    monkeypatch.setattr('conversation_preview.MOBILE_IMAGE_BYTES',limit)
    data=base64.b64decode(ReferenceStore().raster(recording(20),mobile=True)['data'])
    assert len(data)<=limit
    assert animation_facts(data)==((200,100),frames,2400)


def test_transparent_animation_over_the_byte_limit_stays_transparent(monkeypatch):
    monkeypatch.setattr('conversation_preview.MOBILE_IMAGE_BYTES',60_000)
    data=base64.b64decode(ReferenceStore().raster(recording(10,clear=True),mobile=True)['data'])
    assert len(data)<=60_000
    with Image.open(io.BytesIO(data)) as image:
        assert image.n_frames==10 and image.convert('RGBA').getextrema()[3][0]<255


def test_large_markdown_image_scales_before_delivery(tmp_path):
    path=tmp_path/'large.png'
    Image.new('L',(4001,4000)).save(path,compress_level=0)
    assert path.stat().st_size>MAX_IMAGE
    store=ReferenceStore()
    assert store.markdown_image_path(str(path))==path
    for mobile,limit in [(False,16_000_000),(True,MOBILE_IMAGE_PIXELS)]:
        result=store.read_file(path,mobile=mobile)
        assert result['width']*result['height']<=limit
    with path.open('ab') as file:file.truncate(32*1024*1024+1)
    for read,value in [(store.read_file,path),(store.markdown_image_path,str(path))]:
        with pytest.raises(PreviewUnavailable,match='preview_too_large'):read(value)


def hostile_gif(case):
    # A complete 1x1 GIF with a two-colour table and a 3-bit LZW stream.
    header=b'GIF89a\x01\0\x01\0\x80\0\0'+bytes.fromhex('000000ffffff')
    frame=bytes.fromhex('2c0000000001000100000202440100')
    if case=='screen':return b'GIF89a'+b'\xff'*4+b'\0\0\0;'
    if case=='outside':return header+frame[:1]+b'\x01'+frame[2:]+b';'
    if case=='frames':return header+frame*30_000+b';'
    if case=='lzw':return header+frame[:-3]+b'\xff\xfe\0;'
    if case=='loop':
        forever=b'!\xff\x0bNETSCAPE2.0\x03\x01\0\0\0'
        immediate=bytes.fromhex('21f9040000000000')
        return header+forever+immediate+frame+immediate+frame[:-3]+b'\x4c\x01\0;'
    if case=='area':
        # Tiny deltas still require 257 full 1000x1000 composited canvases.
        return header[:6]+bytes.fromhex('e803e803')+header[10:]+frame*257+b';'
    if case=='canvas':
        # Two 6000x6000 canvases: few frames, but each one is held in full.
        return header[:6]+bytes.fromhex('70177017')+header[10:]+frame*2+b';'
    raise AssertionError(case)


@pytest.mark.parametrize('case',['screen','frames','lzw','loop','area','canvas','outside'])
def test_hostile_gif_refused_before_rgba(case):
    import subprocess
    # Isolate the decoder so a regression cannot hang the entire suite.
    script="""
import sys
from PIL import Image
from conversation_preview import PreviewUnavailable, ReferenceStore
def unexpected_conversion(*args,**kwargs):
    raise AssertionError('GIF reached pixel conversion')
Image.Image.convert=unexpected_conversion
try:
    ReferenceStore().raster(sys.stdin.buffer.read())
except PreviewUnavailable as error:
    print(error)
else:
    raise AssertionError('unsafe GIF accepted')
"""
    run=subprocess.run([sys.executable,'-c',script],cwd=Path(__file__).resolve().parents[1],
                       input=hostile_gif(case),stdout=subprocess.PIPE,timeout=3,check=True)
    expected=b'preview_too_large' if case in ('screen','frames','area','canvas') else b'preview_type_denied'
    assert run.stdout.strip()==expected


def test_thumbnail_slot_shared_across_stores_and_released_on_error(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    import conversation_preview as preview
    entered=Event()
    resume=Event()
    original=ReferenceStore._raster
    def blocked(self,data,thumbnail,mobile):
        assert thumbnail
        if data==b'bad':
            entered.set()
            assert resume.wait(5)
        return original(self,data,thumbnail,mobile)
    monkeypatch.setattr(ReferenceStore,'_raster',blocked)
    source=io.BytesIO()
    Image.new('RGB',(640,480)).save(source,'JPEG')
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(ReferenceStore().raster,b'bad',thumbnail=True)
        assert entered.wait(5)
        second=pool.submit(ReferenceStore().raster,source.getvalue(),thumbnail=True)
        try:
            assert not preview._RASTER_SLOT.acquire(blocking=False)
            assert not second.done()
        finally:
            resume.set()
        with pytest.raises(PreviewUnavailable):first.result(timeout=5)
        assert second.result(timeout=5)['width']==640


@pytest.mark.parametrize('size',[(8000,8000),(16384,1)])
def test_input_boundary_and_thumbnail_metadata(size):
    from PIL.PngImagePlugin import PngInfo
    metadata=PngInfo()
    metadata.add_text('comment','private text')
    source=io.BytesIO()
    Image.new('1',size).save(source,'PNG',pnginfo=metadata,icc_profile=b'private profile')
    result=ReferenceStore().raster(source.getvalue(),thumbnail=True)
    with Image.open(io.BytesIO(base64.b64decode(result['data']))) as decoded:
        assert not decoded.info
        assert decoded.width<=320 and decoded.height<=200


def test_merged_animation_delay_overflow_is_a_preview_error(monkeypatch):
    frames=[Image.new('RGB',(64,64),color) for color in ('black','black','white')]
    frames[1].putpixel((0,0),(255,255,255))
    source=io.BytesIO()
    frames[0].save(source,'GIF',save_all=True,append_images=frames[1:],duration=60000)
    monkeypatch.setattr('conversation_preview.MAX_IMAGE_PIXELS',3)
    with pytest.raises(PreviewUnavailable,match='preview_type_denied'):
        ReferenceStore().raster(source.getvalue())


def test_animation_rejects_when_retry_still_too_large(monkeypatch):
    source=io.BytesIO()
    Image.new('RGB',(16,16)).save(source,'GIF',save_all=True,
        append_images=[Image.new('RGB',(16,16),'white')],duration=100)
    monkeypatch.setattr('conversation_preview.MOBILE_IMAGE_BYTES',128)
    with pytest.raises(PreviewUnavailable,match='preview_too_large'):
        ReferenceStore().raster(source.getvalue(),mobile=True)
