"""Scoped Markdown attachments, filesystem policy and native media responses."""
import asyncio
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
from conversation_preview import PreviewUnavailable, ReferenceStore, clicked_path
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
    walk=document_media.os.walk
    walks=[]
    def record(path):
        walks.append(path)
        return walk(path)
    monkeypatch.setattr(document_media.os,'walk',record)
    now=[0]
    store=ReferenceStore(workspace_roots=[root],clock=lambda:now[0])
    first=clicked_path(str(note),store)['document']
    second=clicked_path(str(note),store)['document']
    assert store.document_media_path(first,'old.png',wiki=True)==old
    now[0]=document_media.INDEX_REFRESH_SECONDS+1
    assert store.document_media_path(second,'old.png',wiki=True)==old
    assert walks==[root]
    updated=folder/'updated.png'
    updated.touch()
    assert store.document_media_path(second,'updated.png',wiki=True)==updated
    for _ in range(2):
        with pytest.raises(PreviewUnavailable,match='preview_not_found'):
            store.document_media_path(second,'missing.png',wiki=True)
    assert walks==[root,root]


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
    store = ReferenceStore(document_root=root, image_roots=[images])
    token = clicked_path(str(note), store)['document']
    assert 'document' not in clicked_path(str(stranger), store)
    assert store.document_media_path(token, '../attachments/chart%20one.png', wiki=False) == local
    assert store.document_media_path(token, str(external_image), wiki=False) == external_image
    for target in (str(outside), '../../outside.png', 'linked.png', '//example.com/remote.png',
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


def test_phone_document_navigation_is_limited_to_the_configured_vault(vault, tmp_path):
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

    store, row, event = setup(root, call('read_file', {'path': str(note)}),
                              document_root=root, workspace_roots=[outside])
    ref = event['references'][0]['id']
    desktop = store.read(ref, row)['document']
    phone = store.read(ref, row, mobile=True)['document']
    assert store.document_links(desktop, [str(foreign_note)]) == [True]
    assert store.document_links(phone, ['next', str(foreign_note), 'linked'], mobile=True, row=row) == [True, False, False]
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

    store, row, event = setup(outside, call('read_file', {'path': str(foreign_note)}), document_root=root)
    single = store.read(event['references'][0]['id'], row, mobile=True)
    assert single['text'] == 'Outside the shared vault'
    assert 'document' not in single


def test_phone_media_pins_the_file_and_both_grants_follow_conversation_binding(vault, monkeypatch):
    root, note = vault
    initial = root / 'attachments' / 'map.pdf'
    initial.write_bytes(b'%PDF-1.4\noriginal attachment')
    now = [0]
    store, row, event = setup(root, call('read_file', {'path': str(note)}),
                              document_root=root, ttl=60, clock=lambda: now[0])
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
