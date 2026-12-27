"""Scoped Markdown attachments, filesystem policy and native media responses."""
import asyncio
import os
from pathlib import Path
import sys
import unicodedata

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend as backend
import conversation_document_media as document_media
from conversation_preview import MAX_TEXT, PreviewUnavailable, ReferenceStore, clicked_path
from test_conversation_preview import call, preview, setup


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / 'vault'
    (root / '.obsidian').mkdir(parents=True)
    (root / 'notes').mkdir()
    (root / 'attachments').mkdir()
    note = root / 'notes' / 'note.md'
    note.write_text('# Example\n\n![[map.png]]', encoding='utf-8')
    return root, note


def test_wiki_prefers_the_note_folder_then_searches_by_nfc(vault):
    root, note = vault
    local = note.with_name('map.png')
    local.touch()
    (root / 'attachments' / local.name).touch()
    name = 'ガイド.png'
    (root / 'elsewhere').mkdir()
    actual = root / 'elsewhere' / name
    actual.touch()
    store = ReferenceStore(workspace_roots=[root])
    document = clicked_path(str(note), store)['document']
    assert store.document_media_path(document, 'map.png', wiki=True) == local
    assert store.document_media_path(document, unicodedata.normalize('NFC', name), wiki=True) == actual
    assert store.document_media_path(document, f'elsewhere/{name}', wiki=True).samefile(actual)
    with pytest.raises(PreviewUnavailable, match='preview_not_found'):
        store.document_media_path(document, 'missing.png', wiki=True)


@pytest.mark.parametrize('setting', ['./media', 'media'])
def test_configured_and_default_attachment_folders_need_no_index(vault, setting):
    root, note = vault
    (root / '.obsidian' / 'app.json').write_text('{"attachmentFolderPath": "'+setting+'"}')
    configured=(note.parent if setting.startswith('./') else root)/'media'
    configured.mkdir()
    file=configured/'chart.png'
    file.touch()
    (root/'attachments'/'chart.png').touch()
    fallback=root/'attachments'/'fallback.png'
    fallback.touch()
    store=ReferenceStore(workspace_roots=[root])
    document=clicked_path(str(note),store)['document']
    assert store.document_media_path(document,'chart.png',wiki=True)==file
    assert store.document_media_path(document,'fallback.png',wiki=True)==fallback
    assert not store.vault_files


def test_vault_index_is_shared_and_rebuilt_on_misses_after_an_interval(vault, monkeypatch):
    root,note=vault
    folder=root/'media'
    folder.mkdir()
    old=folder/'old.png'
    old.touch()
    walk=document_media.os.fwalk
    walks=[]
    def record(path, **options):
        walks.append(os.fstat(options['dir_fd']).st_ino)
        return walk(path, **options)
    monkeypatch.setattr(document_media.os,'fwalk',record)
    inode=root.stat().st_ino
    now=[0]
    store=ReferenceStore(workspace_roots=[root],clock=lambda:now[0])
    first=clicked_path(str(note),store)['document']
    second=clicked_path(str(note),store)['document']
    assert store.document_media_path(first,'old.png',wiki=True)==old
    now[0]=document_media.INDEX_REFRESH_SECONDS+1
    assert store.document_media_path(second,'old.png',wiki=True)==old
    assert walks==[inode]
    updated=folder/'updated.png'
    updated.touch()
    assert store.document_media_path(second,'updated.png',wiki=True)==updated
    for _ in range(2):
        with pytest.raises(PreviewUnavailable,match='preview_not_found'):
            store.document_media_path(second,'missing.png',wiki=True)
    assert walks==[inode,inode]


def test_wiki_resolution_does_not_list_directories_through_symlinks(vault,tmp_path,monkeypatch):
    root,note=vault
    outside=tmp_path/'outside';outside.mkdir()
    (outside/'undisclosed.md').write_text('# Outside')
    for folder in (note.parent,root):
        (folder/'shortcut').symlink_to(outside,target_is_directory=True)
    (root/'.obsidian'/'app.json').write_text('{"attachmentFolderPath":"./shortcut"}')
    outside_identity=outside.stat()
    listdir,scandir=os.listdir,os.scandir

    def guarded(read):
        def entries(path='.'):
            info=os.fstat(path) if isinstance(path,int) else os.stat(path)
            assert not os.path.samestat(info,outside_identity)
            return read(path)
        return entries

    monkeypatch.setattr(os,'listdir',guarded(listdir))
    monkeypatch.setattr(os,'scandir',guarded(scandir))
    store=ReferenceStore()
    token=clicked_path(str(note),store)['document']
    assert store.document_links(token,['shortcut/missing','undisclosed'])==[False,False]
    with pytest.raises(PreviewUnavailable,match='preview_not_found'):
        store.document_media_path(token,'absent.png',wiki=True)


def test_open_document_renews_after_quiet_reading(vault, tmp_path):
    root,note=vault
    movie=note.with_name('movie.mp4')
    movie.touch()
    now=[0]
    store=ReferenceStore(workspace_roots=[root],ttl=15,clock=lambda:now[0])
    document=clicked_path(str(note),store)['document']
    now[0]=12
    assert store.document_media_path(document,'movie.mp4',wiki=True)==movie
    now[0]=19
    assert store.document_media_path(document,'movie.mp4',wiki=True)==movie
    now[0]=50
    assert store.document_media_path(document,'movie.mp4',wiki=True)==movie
    outside=tmp_path/'outside.md'
    outside.touch()
    note.unlink()
    note.symlink_to(outside)
    now[0]=65
    with pytest.raises(PreviewUnavailable,match='reference_expired'):
        store.document_media_path(document,'movie.mp4',wiki=True)


def test_document_scope_handles_paths_without_extending_the_original_grants(vault, tmp_path):
    root, note = vault
    local = root / 'attachments' / 'chart one.png'
    local.touch()
    images = tmp_path / 'images'
    images.mkdir()
    external_image = images / 'allowed.png'
    external_image.touch()
    outside = tmp_path / 'outside.png'
    outside.touch()
    (note.parent / 'linked.png').symlink_to(outside)
    stranger = tmp_path / 'outside.md'
    stranger.write_text('Hello', encoding='utf-8')
    store = ReferenceStore(image_roots=[images])
    token = clicked_path(str(note), store)['document']
    assert store.document_context(clicked_path(str(stranger), store)['document']).root == tmp_path
    assert store.document_media_path(token, '../attachments/chart%20one.png', wiki=False) == local
    for target in (str(external_image), str(outside), '../../outside.png', 'linked.png', '//example.com/remote.png',
                   'https://example.com/remote.png', 'https%3A%2F%2Fexample.com/remote.png'):
        with pytest.raises(PreviewUnavailable, match='preview_path_denied'):
            store.document_media_path(token, target, wiki=False)
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        store.document_media_path('A'*32, '../attachments/chart%20one.png', wiki=False)


def test_recorded_document_uses_the_bound_workspace(vault):
    root, note = vault
    image = note.with_name('map.png')
    image.touch()
    store, row, event = setup(root, call('read_file', {'path': str(note)}))
    answer = preview(store, row, event)
    assert store.document_media_path(answer['document'], 'map.png', wiki=True) == image


def test_mail_previews_reuse_scoped_markdown_raster_and_pinned_media(tmp_path, monkeypatch):
    home=tmp_path/'home';home.mkdir()
    monkeypatch.setattr(Path,'home',classmethod(lambda _:home))
    runtime=home/'.agentstack'/'runtime';runtime.mkdir(parents=True)
    (tmp_path/'.git').mkdir();(tmp_path/'.git'/'HEAD').write_text('ref: refs/heads/main\n')
    task=runtime/'task';task.mkdir()
    notes=task/'notes';notes.mkdir()
    note=notes/'report.md';note.write_text('# Report\n\n![Chart](chart.png)')
    image=notes/'chart.png';Image.new('RGB',(7,4)).save(image)
    pdf=task/'paper.pdf';pdf.write_bytes(b'%PDF-1.4\nfixture')
    video=task/'record.mp4';video.write_bytes(b'0000ftypisom')
    secret=task/'.env';secret.write_text('IGNORED=fixture')
    plain=task/'readme.txt';plain.write_text('Plain text')
    large=task/'large.md';large.write_text('a'*(MAX_TEXT+1))
    outside=tmp_path/'outside.md';outside.write_text('# Outside')
    (runtime/'other.md').write_text('# Outside the task folder')
    (task/'sibling.md').write_text('# Outside the note folder')
    (task/'escape.md').symlink_to(outside)
    (task/'folder-link.md').symlink_to(notes, target_is_directory=True)
    now=[0]
    store=ReferenceStore(workspace_roots=[tmp_path],ttl=60,clock=lambda:now[0])

    async def check():
        app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
        app[backend.CONVERSATION_REFERENCES_KEY]=store
        app.router.add_post('/mail',backend.preview_mail_path)
        app.router.add_get('/media',backend.preview_markdown_media)
        async with TestClient(TestServer(app)) as client:
            async def preview(path):
                async with client.post('/mail',json={'path':str(path)}) as response:
                    return response.status,await response.json()
            status,answer=await preview(note)
            assert status==200 and answer['text'].startswith('# Report')
            document=answer['document']
            assert store.document_media_path(document,'chart.png',wiki=False)==image
            assert store.document_links(document,[{'target':'../sibling.md'},{'target':'../../other.md'}])==[False,False]
            assert (await preview(image))[1]['width']==7
            for unavailable,error in ((outside,'preview_outside_home'),(task/'folder-link.md','preview_path_denied'),
                                      (task/'escape.md','preview_path_denied'),(task,'preview_type_denied'),
                                      (secret,'preview_type_denied'),(plain,'preview_type_denied'),
                                      (large,'preview_text_too_large')):
                assert (await preview(unavailable))==(400,{'ok':False,'error':error})
            assert (await preview(video))[1]['mime']=='video/mp4'
            status,answer=await preview(pdf)
            assert status==200 and answer['mime']=='application/pdf'
            params={'media':answer['media']}
            async with client.get('/media',params=params,headers={'Range':'bytes=0-3'}) as response:
                assert response.status==206 and await response.read()==b'%PDF'
            pdf.write_bytes(b'%PDF-1.4\nreplacement')
            async with client.get('/media',params=params) as response:
                assert response.status==400 and (await response.json())['error']=='preview_changed'
            params={'media':(await preview(pdf))[1]['media']}
            now[0]=61
            async with client.head('/media',params=params) as response:
                assert response.headers['X-Orrery-Preview-Error']=='reference_expired'

    asyncio.run(check())


def test_mail_path_previews_home_runtime_without_workspace_configuration(tmp_path, monkeypatch):
    home=tmp_path/'home';home.mkdir();monkeypatch.setattr(Path,'home',classmethod(lambda _:home))
    runtime=home/'.agentstack'/'runtime';runtime.mkdir(parents=True)
    note=runtime/'readme.md';note.write_text('# Runtime')
    outside=tmp_path/'home-extra';outside.mkdir()
    image=outside/'image.png';Image.new('RGB',(4,4)).save(image)
    async def unexpected(*_):
        pytest.fail('Mail paths must not look up an agent or workspace')
    monkeypatch.setattr(backend,'conversation_bound_row',unexpected)

    async def check():
        app=web.Application()
        cockpit=backend.create_app(conversation_image_roots=[outside])
        app[backend.CONVERSATION_REFERENCES_KEY]=cockpit[backend.CONVERSATION_REFERENCES_KEY]
        app.router.add_post('/mail',backend.preview_mail_path)
        async with TestClient(TestServer(app)) as client:
            for path in (note,'~/.agentstack/runtime/readme.md'):
                async with client.post('/mail',json={'path':str(path)}) as response:
                    assert response.status==200 and (await response.json())['text']=='# Runtime'
            async with client.post('/mail',json={'path':str(image)}) as response:
                assert response.status==400 and (await response.json())['error']=='preview_outside_home'
            async with client.post('/mail',json={'path':str(note),'agent':'FixtureAgent'}) as response:
                assert response.status==400 and (await response.json())['error']=='invalid_query'

    asyncio.run(check())


def test_both_readers_keep_vault_links_inside_the_vault(vault, tmp_path):
    root, note = vault
    outside = tmp_path / 'other'
    outside.mkdir()
    foreign_note = outside / 'foreign.md'
    foreign_note.write_text('Outside the shared vault')
    foreign_image = outside / 'foreign.png'
    Image.new('RGB', (12, 8)).save(foreign_image)
    inside_image = note.with_name('map.png')
    Image.new('RGB', (12, 8)).save(inside_image)
    linked = note.with_name('linked.md')
    linked.symlink_to(foreign_note)
    next_note = note.with_name('next.md')
    next_note.write_text('# Next heading')

    store, row, event = setup(root, call('read_file', {'path': str(note)}), workspace_roots=[outside])
    ref = event['references'][0]['id']
    desktop = store.read(ref, row)['document']
    phone = store.read(ref, row, mobile=True)['document']
    targets = ['next', str(foreign_note), 'linked', {'target': '../../other/foreign.md'}]
    assert store.document_links(desktop, targets) == [True, False, False, False]
    assert store.document_links(phone, targets, mobile=True, row=row) == [True, False, False, False]
    assert store.read_document_link(phone, 'next', mobile=True, row=row)['document']
    assert store.read_phone_attachment(phone, 'map.png', wiki=True, kind='image', row=row)['width'] == 12
    with pytest.raises(PreviewUnavailable, match='preview_path_denied'):
        store.read_phone_attachment(phone, str(foreign_image), wiki=False, kind='image', row=row)
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        store.document_links(desktop, ['next'], mobile=True, row=row)
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        store.document_links(phone, ['next'], mobile=True, row=dict(row, name='OtherAgent'))
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        store.document_links(phone, ['next'])

    assert 'document' not in clicked_path(str(linked), store)


def test_phone_path_grant_requires_vault_and_current_binding(vault, monkeypatch):
    root, note = vault
    store = ReferenceStore()
    row = dict(name='SampleAgent', history_session_id='one')
    outside = root.parent / 'other.md'
    outside.write_text('Outside')
    assert 'document' not in clicked_path(str(outside), store, row=row)
    Image.new('RGB', (12, 8)).save(note.with_name('map.png'))
    note.with_name('next.md').write_text('# Next')

    async def roster(_request, name):
        assert name == row['name']
        return row

    monkeypatch.setattr(backend, 'conversation_bound_row', roster)

    async def check():
        app = web.Application()
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app.router.add_post('/path', backend.preview_clicked_path)
        app.router.add_post('/note', backend.preview_markdown_note)
        async with TestClient(TestServer(app)) as client:
            payload = dict(name=row['name'], path=str(note))
            async with client.post('/path?mobile=1', json=payload) as response:
                token = (await response.json())['document']
            with pytest.raises(PreviewUnavailable, match='reference_expired'):
                store.document_links(token, ['next'])
            links = dict(document=token, links=['next', str(outside)])
            async with client.post('/note?mobile=1', json=links) as response:
                assert (await response.json())['available'] == [True, False]
            image = dict(document=token, target='map.png', wiki=True, media='image')
            async with client.post('/note?mobile=1', json=image) as response:
                assert (await response.json())['width'] == 12
            row['history_session_id'] = 'two'
            async with client.post('/note?mobile=1', json=image) as response:
                assert (await response.json())['error'] == 'reference_expired'

    asyncio.run(check())


def test_phone_media_pins_the_file_and_both_grants_follow_conversation_binding(vault, monkeypatch):
    root, note = vault
    initial = root / 'attachments' / 'map.pdf'
    initial.write_bytes(b'%PDF-1.4\noriginal attachment')
    now = [0]
    store, row, event = setup(root, call('read_file', {'path': str(note)}), ttl=60, clock=lambda: now[0])
    document = store.read(event['references'][0]['id'], row, mobile=True)['document']
    active = row

    async def roster(_request, name):
        assert name == row['name']
        return active

    monkeypatch.setattr(backend, 'conversation_bound_row', roster)

    async def check():
        nonlocal active
        app=web.Application()
        app[backend.CONVERSATION_REFERENCES_KEY]=store
        app.router.add_get('/media',backend.preview_markdown_media)
        app.router.add_post('/note',backend.preview_markdown_note)
        async with TestClient(TestServer(app)) as client:
            request=dict(document=document, target='map.pdf', wiki=True, media='pdf')
            async with client.post('/note?mobile=1',json=request) as response:
                assert response.status==200
                media=(await response.json())['media']
            # A same-folder file outranks the original attachment for new requests.
            note.with_name('map.pdf').write_bytes(b'%PDF-1.4\npreferred new attachment')
            async with client.get('/media',params={'media':media},headers={'Range':'bytes=9-'}) as response:
                assert response.status==206 and await response.read()==b'original attachment'
            async with client.get('/media',params={'media':document}) as response:
                assert (await response.json())['error']=='reference_expired'

            active=dict(row,native_session_id='another-session')
            async with client.post('/note?mobile=1',json=dict(document=document,target='note')) as response:
                assert (await response.json())['error']=='reference_expired'
            async with client.get('/media',params={'media':media}) as response:
                assert (await response.json())['error']=='reference_expired'
            active=row

            replacement=initial.with_name('replacement.pdf')
            replacement.write_bytes(b'%PDF-1.4\nreplaced original attachment')
            replacement.replace(initial)
            async with client.get('/media',params={'media':media}) as response:
                assert (await response.json())['error']=='preview_changed'

            now[0] += 61
            async with client.post('/note?mobile=1',json=request) as response:
                assert (await response.json())['error']=='reference_expired'
            async with client.get('/media',params={'media':media}) as response:
                assert (await response.json())['error']=='reference_expired'

    asyncio.run(check())


@pytest.mark.parametrize(('extension', 'mime', 'header'), [
    ('mp4', 'video/mp4', b'\x00\x00\x00\x18ftypisom'),
    ('mov', 'video/quicktime', b'\x00\x00\x00\x18ftypqt  '),
    ('webm', 'video/webm', b'\x1a\x45\xdf\xa3\x42\x82\x84webm'),
    ('pdf', 'application/pdf', b'%PDF-1.4'),
])
def test_document_media_route_validates_and_streams_native_files(vault, extension, mime, header):
    root, note = vault
    now = [0]
    store = ReferenceStore(workspace_roots=[root],clock=lambda:now[0])
    native = f'sample.{extension}'
    contents = header + b'0123456789'
    (root / 'attachments' / native).write_bytes(contents)
    bad = f'invalid.{extension}'
    (root / 'attachments' / bad).write_bytes(b'<html>not a media file</html>')
    Image.new('RGB', (20, 30)).save(note.with_name('map.png'))

    async def check():
        app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app.router.add_post('/path', backend.preview_clicked_path)
        app.router.add_get('/media', backend.preview_markdown_media)
        async with TestClient(TestServer(app)) as client:
            async with client.post('/path', json={'path': str(note)}) as response:
                token = (await response.json())['document']
            params = {'document': token, 'target': native, 'wiki': '1'}
            async with client.head('/media', params=params) as response:
                assert response.status == 200 and response.content_type == mime
                assert response.headers['Accept-Ranges'] == 'bytes'
                assert await response.read() == b''
            now[0] = 1000   # A range request can resume after the first grant window.
            async with client.get('/media', params=params, headers={'Range':'bytes=2-9'}) as response:
                assert response.status == 206 and response.content_type == mime
                assert response.headers['Content-Range'] == f'bytes 2-9/{len(contents)}'
                assert response.headers['X-Content-Type-Options'] == 'nosniff'
                assert await response.read() == contents[2:10]
            async with client.get('/media', params=params, headers={'Range':'bytes=-4'}) as response:
                assert response.status == 206 and await response.read() == contents[-4:]
            async with client.get('/media', params=params, headers={'Range':'bytes=444-'}) as response:
                assert response.status == 416
            async with client.head('/media', params=dict(params, target=bad)) as response:
                assert response.status == 400 and response.headers['X-Orrery-Preview-Error'] == 'preview_type_denied'
            async with client.get('/media', params=dict(params, target='map.png')) as response:
                image = await response.json()
                assert (image['kind'], image['mime'], image['width'], image['height']) == ('image', 'image/png', 20, 30)

    asyncio.run(check())


def test_video_changed_during_pinned_read_does_not_send_new_bytes(tmp_path, monkeypatch):
    from aiohttp import ClientPayloadError

    path = tmp_path / 'example.mp4'
    contents = b'\0\0\0\x18ftypmp42' + bytes(512 * 1024)
    path.write_bytes(contents)
    store = ReferenceStore(workspace_roots=[tmp_path])
    media = store.grant_media(path)['media']
    pread = os.pread

    def change_on_second_chunk(fd, count, offset):
        if offset == 256 * 1024:
            path.write_bytes(contents + b'changed')
        return pread(fd, count, offset)

    async def check():
        app = web.Application()
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app.router.add_get('/media', backend.preview_markdown_media)
        async with TestClient(TestServer(app)) as client:
            monkeypatch.setattr(backend.os, 'pread', change_on_second_chunk)
            async with client.get('/media', params={'media': media}, headers={'Range': 'bytes=0-'}) as response:
                assert response.status == 206
                with pytest.raises(ClientPayloadError):
                    await response.read()
            async with client.get('/media', params={'media': media}, headers={'Range': 'bytes=1-'}) as response:
                assert response.status == 400 and response.headers['X-Orrery-Preview-Error'] == 'preview_changed'

    asyncio.run(check())


def test_mobile_clicked_pdf_streams_up_to_16mib_and_checks_binding(tmp_path):
    from conversation_preview import MAX_PDF

    pdf = tmp_path / 'report-2p.pdf'
    body = b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n'
    pdf.write_bytes(body + b'0' * (2_215_357 - len(body) - 7) + b'\n%%EOF\n')

    small_bin = tmp_path / 'small-bin.pdf'
    small_bin.write_bytes(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n%%EOF\n')

    too_big = tmp_path / 'huge.pdf'
    too_big.write_bytes(b'%PDF-1.4\n' + b'0' * (MAX_PDF - 8))

    video = tmp_path / 'clip.mp4'
    video.write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 32)

    alias = tmp_path / 'disguised.txt'
    alias.symlink_to(pdf)

    store, row, _ = setup(tmp_path, call('read_file', {'path': str(pdf)}))
    other_row = dict(row, name='Beta', native_session_id='other-session')

    result = clicked_path(str(pdf), store, row=row, mobile=True)
    assert result['kind'] == 'pdf' and result['mime'] == 'application/pdf' and result['label'] == 'report-2p.pdf'
    grant = store.open_phone_media(result['media'], row)
    assert grant.path == pdf.resolve()
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        store.open_phone_media(result['media'], other_row)

    assert clicked_path(str(small_bin), store, row=row, mobile=True)['kind'] == 'pdf'
    assert clicked_path(str(video), store, row=row, mobile=True)['kind'] == 'video'

    with pytest.raises(PreviewUnavailable, match='preview_too_large'):
        clicked_path(str(too_big), store, row=row, mobile=True)
    with pytest.raises(PreviewUnavailable, match='preview_type_denied'):
        clicked_path(str(alias), store, row=row, mobile=True)


def test_mobile_clicked_pdf_without_name_for_ended_sticker_enforces_limits(tmp_path):
    from conversation_preview import MAX_PDF

    pdf = tmp_path / 'ended.pdf'
    pdf_bytes = b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n' + b'0' * 1024 + b'\n%%EOF\n'
    pdf.write_bytes(pdf_bytes)

    too_big = tmp_path / 'huge-ended.pdf'
    too_big.write_bytes(b'%PDF-1.4\n' + b'0' * (MAX_PDF - 8))

    video = tmp_path / 'ended.mp4'
    video.write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 32)

    fake_pdf = tmp_path / 'fake.pdf'
    fake_pdf.write_bytes(b'<html>not a pdf</html>')

    alias = tmp_path / 'alias.txt'
    alias.symlink_to(pdf)

    note = tmp_path / 'note.txt'
    note.write_text('hello ended sticker', encoding='utf-8')

    store = ReferenceStore(workspace_roots=[tmp_path])

    async def check():
        app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app.router.add_post('/telemetry/conversation/path-image', backend.preview_clicked_path)
        app.router.add_get('/telemetry/conversation/markdown-media', backend.preview_markdown_media)
        async with TestClient(TestServer(app)) as client:
            # Valid PDF without name returns media grant and streams Range cleanly.
            async with client.post('/telemetry/conversation/path-image?mobile=1', json={'path': str(pdf)}) as r:
                assert r.status == 200
                data = await r.json()
                assert data['ok'] is True and data['kind'] == 'pdf' and data['mime'] == 'application/pdf'
                media = data['media']
            async with client.get('/telemetry/conversation/markdown-media', params={'media': media},
                                  headers={'Range': 'bytes=0-15'}) as r:
                assert r.status == 206 and r.content_type == 'application/pdf'
                assert await r.read() == pdf_bytes[:16]

            # Valid video without name also returns media grant.
            async with client.post('/telemetry/conversation/path-image?mobile=1', json={'path': str(video)}) as r:
                assert r.status == 200
                data = await r.json()
                assert data['ok'] is True and data['kind'] == 'video' and data['mime'] == 'video/mp4'

            # Text still works unchanged.
            async with client.post('/telemetry/conversation/path-image?mobile=1', json={'path': str(note)}) as r:
                assert r.status == 200
                data = await r.json()
                assert data['ok'] is True and data['kind'] == 'text' and data['text'] == 'hello ended sticker'

            # >16 MiB PDF stays denied even when origin is None.
            async with client.post('/telemetry/conversation/path-image?mobile=1', json={'path': str(too_big)}) as r:
                assert r.status == 400 and (await r.json())['error'] == 'preview_too_large'

            # Disguised / symlink mismatch stays denied.
            for bad in (fake_pdf, alias):
                async with client.post('/telemetry/conversation/path-image?mobile=1', json={'path': str(bad)}) as r:
                    assert r.status == 400 and (await r.json())['error'] == 'preview_type_denied'

            # Invalid payloads rejected with invalid_query.
            for bad_payload in ({'path': str(pdf), 'extra': 1}, {'name': 'bad!', 'path': str(pdf)}, {'name': 'Vega'}):
                async with client.post('/telemetry/conversation/path-image?mobile=1', json=bad_payload) as r:
                    assert r.status == 400 and (await r.json())['error'] == 'invalid_query'

    asyncio.run(check())


def test_mobile_show_files_pdf_chip_streams_and_checks_binding(tmp_path):
    from conversation_preview import MAX_PDF
    pdf = tmp_path / 'shown.pdf'
    pdf.write_bytes(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n' + b'x' * 600_000 + b'\n%%EOF\n')
    store, row, event = setup(tmp_path, call('mcp__orrery_mail__show_files', {'paths': [str(pdf)]}))
    ref = event['references'][0]['id']
    result = store.read(ref, row, mobile=True)
    assert result['kind'] == 'pdf' and result['mime'] == 'application/pdf' and result['label'] == 'shown.pdf'
    assert store.open_phone_media(result['media'], row).path == pdf.resolve()
    other_row = dict(row, name='Other')
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        store.open_phone_media(result['media'], other_row)
    with pytest.raises(PreviewUnavailable, match='preview_type_denied'):
        store.read(ref, row, mobile=True, thumbnail=True)
    # Desktop keeps rejecting show_files PDFs as preview_type_denied without reading them as text.
    with pytest.raises(PreviewUnavailable, match='preview_type_denied'):
        store.read(ref, row, mobile=False)

    pdf.write_bytes(b'%PDF-1.4\n' + b'0' * (MAX_PDF - 8))
    with pytest.raises(PreviewUnavailable, match='preview_too_large'):
        store.read(ref, row, mobile=True)
