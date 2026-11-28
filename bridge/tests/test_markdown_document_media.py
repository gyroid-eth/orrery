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
    actual = root / 'attachments' / name
    actual.touch()
    store = ReferenceStore(workspace_roots=[root])
    document = clicked_path(str(note), store)['document']
    assert store.document_media_path(document, 'map.png', wiki=True) == local
    assert store.document_media_path(document, unicodedata.normalize('NFC', name), wiki=True) == actual
    assert store.document_media_path(document, f'attachments/{name}', wiki=True) == actual
    with pytest.raises(PreviewUnavailable, match='preview_not_found'):
        store.document_media_path(document, 'missing.png', wiki=True)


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


@pytest.mark.parametrize(('extension', 'mime', 'header'), [
    ('mp4', 'video/mp4', b'\x00\x00\x00\x18ftypisom'),
    ('mov', 'video/quicktime', b'\x00\x00\x00\x18ftypqt  '),
    ('webm', 'video/webm', b'\x1a\x45\xdf\xa3\x42\x82\x84webm'),
    ('pdf', 'application/pdf', b'%PDF-1.4'),
])
def test_document_media_route_validates_and_streams_native_files(vault, extension, mime, header):
    root, note = vault
    store = ReferenceStore(workspace_roots=[root])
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
