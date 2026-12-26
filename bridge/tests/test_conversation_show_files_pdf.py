"""A PDF shown with show_files opens from its own record, including absolute paths on confirmed success.

Synthetic Codex and Antigravity records; Claude has its own file because its
success is recorded later. Every check uses the public reader and store.
"""
import asyncio
import json

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

import conversation_history as history
import orrery_backend as backend
from conversation_preview import PreviewUnavailable, ReferenceStore
from test_conversation_providers import line, row
from test_conversation_shown_images import completed_call, legacy_completed_call

PDF = b'%PDF-1.4\n% synthetic media-grant fixture\n%%EOF\n'
AGY_ID = '12345678-1234-4321-8421-123456789abc'


def codex(work, path, record=completed_call):
    transcript = work / 'record.jsonl'
    transcript.write_bytes(line(dict(type='session_meta', payload=dict(cwd=str(work)))) + line(record([str(path)])))
    return dict(row(transcript, 'codex'), native_session_id='fixture-session')


def codex_legacy(work, path):
    return codex(work, path, legacy_completed_call)


def antigravity(work, path):
    transcript = work / f'antigravity-cli/brain/{AGY_ID}/.system_generated/logs/transcript.jsonl'
    transcript.parent.mkdir(parents=True)
    args = dict(ServerName='orrery-mail', ToolName='show_files', Arguments=dict(paths=[str(path)]))
    transcript.write_bytes(line(dict(
        step_index=0, source='MODEL', type='PLANNER_RESPONSE', status='DONE', created_at='2026-12-01T10:00:00Z',
        tool_calls=[dict(name='call_mcp_tool', args={key: json.dumps(value) for key, value in args.items()})])))
    return dict(row(transcript, 'antigravity', AGY_ID), history_workspace=str(work))


@pytest.fixture
def work(tmp_path):
    folder = tmp_path.resolve() / 'workspace'
    folder.mkdir()
    (folder / 'report.pdf').write_bytes(PDF)
    return folder


def chips(bound, store, local=True):
    with history.open_reader(bound) as reader:
        events = reader.read_page()['events']
        store.decorate_all(bound, reader, events, local_recorded_pdf=local)
    return [ref for event in events for ref in event.get('references', ())]


FORMS = [codex, codex_legacy, antigravity]


@pytest.mark.parametrize('form', FORMS)
def test_shown_pdf_opens_on_the_desktop_and_the_phone(work, form):
    pdf, store = work / 'report.pdf', ReferenceStore()
    bound = form(work, pdf)
    ref, = chips(bound, store)
    assert ref['label'] == pdf.name
    data = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert data['mime'] == 'application/pdf' and store.media_context(data['media']).path == pdf
    with pytest.raises(PreviewUnavailable):
        store.read(ref['id'], bound)
    phone, = chips(bound, store, local=False)
    assert store.read(phone['id'], bound, mobile=True)['kind'] == 'pdf'


@pytest.mark.parametrize('form', FORMS)
@pytest.mark.parametrize('case', ['outside', 'parent', 'symlink', 'missing', 'not-pdf', 'folder'])
def test_recorded_pdf_path_policy(work, form, case):
    outside = work.parent / 'outside.pdf'
    outside.write_bytes(PDF)
    path = work / f'{case}.pdf'
    if case == 'outside':
        path = outside
    elif case == 'parent':
        path = f'{work}/../outside.pdf'
    elif case == 'symlink':
        path.symlink_to(outside)
    elif case == 'not-pdf':
        path.write_bytes(b'<html>not a PDF</html>')
    elif case == 'folder':
        path.mkdir()
    store = ReferenceStore()
    bound = form(work, path)
    refs = chips(bound, store)
    if case == 'outside' and form is not antigravity:
        ref, = refs
        data = store.read(ref['id'], bound, local_recorded_pdf=True)
        assert store.media_context(data['media']).path == outside
        return
    if case in ('outside', 'parent', 'symlink'):
        assert refs == []
    for ref in refs:
        with pytest.raises(PreviewUnavailable):
            store.read(ref['id'], bound, local_recorded_pdf=True)


@pytest.mark.parametrize('form', FORMS)
@pytest.mark.parametrize('change', ['outside-symlink', 'not-pdf'])
def test_file_changed_after_the_chip_never_opens(work, form, change):
    pdf, store = work / 'report.pdf', ReferenceStore()
    bound = form(work, pdf)
    ref, = chips(bound, store)
    if change == 'outside-symlink':
        outside = work.parent / 'outside.pdf'
        outside.write_bytes(PDF)
        pdf.unlink()
        pdf.symlink_to(outside)
    else:
        pdf.write_bytes(b'<html>not a PDF</html>')
    with pytest.raises(PreviewUnavailable):
        store.read(ref['id'], bound, local_recorded_pdf=True)


def test_desktop_opens_a_pdf_larger_than_the_phone_limit(work):
    pdf, store = work / 'large.pdf', ReferenceStore()
    large = PDF + b' ' * (16 * 1024 * 1024)
    bound = codex(work, pdf)
    pdf.write_bytes(large)
    ref, = chips(bound, store)
    data = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert data['mime'] == 'application/pdf' and store.media_context(data['media']).path == pdf
    assert data['document_path'] == str(pdf)
    with pytest.raises(PreviewUnavailable, match='preview_too_large'):
        store.read(ref['id'], bound, mobile=True)


def test_document_path_only_for_allowed_pdf_and_image_previews(work, monkeypatch):
    import struct, zlib
    from pathlib import Path
    from conversation_preview import clicked_path

    def png_bytes():
        def chunk(tag, body):
            return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body))
        return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b'\0' + b'\xff' * 6 + b'\0' + b'\xff' * 6)) + chunk(b'IEND', b'')

    dir_a, dir_b = work / 'a', work / 'b'
    dir_a.mkdir(); dir_b.mkdir()
    pdf_a, pdf_b = dir_a / 'paper.pdf', dir_b / 'paper.pdf'
    img_a, img_b = dir_a / 'boat.png', dir_b / 'boat.png'
    pdf_a.write_bytes(PDF); pdf_b.write_bytes(PDF)
    img_a.write_bytes(png_bytes()); img_b.write_bytes(png_bytes())
    alias_img = work / 'alias.png'
    alias_img.symlink_to(img_b)
    vault = work / 'vault'
    (vault / '.obsidian').mkdir(parents=True)
    note = vault / 'note.md'
    note.write_text('![[boat.png]]\n[[paper.pdf]]\n', encoding='utf-8')
    (vault / 'boat.png').write_bytes(png_bytes())
    (vault / 'paper.pdf').write_bytes(PDF)
    video = work / 'clip.mp4'
    video.write_bytes(b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom')

    store = ReferenceStore(workspace_roots=[work])
    bound = codex(work, pdf_b)
    ref_pdf_b, = chips(bound, store)
    assert store.read(ref_pdf_b['id'], bound, local_recorded_pdf=True)['document_path'] == str(pdf_b)

    # Same basename in another folder reports its own full path.
    transcript = work / 'images.jsonl'
    transcript.write_text('\n'.join([
        json.dumps({'type': 'session_meta', 'payload': {'cwd': str(work)}}),
        json.dumps({'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'mcp__orrery_mail__show_files', 'arguments': json.dumps({'paths': [str(img_a), str(img_b)]})}}),
    ]) + '\n', encoding='utf-8')
    img_row = dict(name='Fixture', program='codex', history_binding='bound', transcript_path=str(transcript), native_session_id='img-session')
    with transcript.open('rb') as stream:
        line_offset = len(stream.readline())
        event = dict(id=str(line_offset), kind='tool', role='assistant', text='mcp__orrery_mail__show_files')
        store.decorate(img_row, stream, event)
    ref_a, ref_b = event['references']
    assert store.read(ref_a['id'], img_row)['document_path'] == str(img_a)
    assert store.read(ref_b['id'], img_row)['document_path'] == str(img_b)
    # Thumbnails never carry document_path.
    assert 'document_path' not in store.read(ref_b['id'], img_row, thumbnail=True)

    # Phone show_files PDF returns its full document_path (via read_video).
    phone_pdf = store.read(ref_pdf_b['id'], bound, mobile=True)
    assert phone_pdf['kind'] == 'pdf' and phone_pdf['document_path'] == str(pdf_b)
    # Stickers / Mail paths never carry document_path.
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: work))
    assert 'document_path' not in store.read_mail_path(str(pdf_b))
    assert 'document_path' not in store.read_mail_path(str(img_b))
    # Ended-agent sticker clicks (mobile=True, row=None) never carry document_path.
    assert 'document_path' not in clicked_path(str(pdf_b), store, row=None, mobile=True)
    assert 'document_path' not in clicked_path(str(img_b), store, row=None, mobile=True)
    # Outside a vault, phone clicked_path omits document_path for md, PDF, and image alike.
    outside_md = work / 'outside.md'
    outside_md.write_text('hi\n', encoding='utf-8')
    for target in (outside_md, pdf_b, img_b):
        assert 'document_path' not in clicked_path(str(target), store, row=bound, mobile=True), target
    # Inside a vault, phone clicked_path keeps image document_path, while PDF stays without it (sticker path).
    assert clicked_path(str(vault / 'boat.png'), store, row=bound, mobile=True)['document_path'] == str(vault / 'boat.png')
    assert 'document_path' not in clicked_path(str(vault / 'paper.pdf'), store, row=bound, mobile=True)
    # Symlink alias failing policy never carries document_path; direct desktop image does.
    assert 'document_path' not in clicked_path(str(alias_img), store)
    assert clicked_path(str(img_b), store)['document_path'] == str(img_b)
    # A video comment needs the path; sticker and Mail previews still omit it.
    assert store.grant_media(video, include_path=True)['document_path'] == str(video)
    assert 'document_path' not in store.grant_media(video)
    assert 'document_path' not in store.read_mail_path(str(video))
    assert 'document_path' not in clicked_path(str(video), store, row=None, mobile=True)
    # Linked PDF / image attachments from an open note carry document_path.
    note_log = work / 'note.jsonl'
    note_log.write_text('\n'.join([
        json.dumps({'type': 'session_meta', 'payload': {'cwd': str(work)}}),
        json.dumps({'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'mcp__orrery_mail__show_files', 'arguments': json.dumps({'paths': [str(note)]})}}),
    ]) + '\n', encoding='utf-8')
    note_md_row = dict(name='Fixture', program='codex', history_binding='bound', transcript_path=str(note_log), native_session_id='note-session')
    with note_log.open('rb') as stream:
        line_offset = len(stream.readline())
        note_event = dict(id=str(line_offset), kind='tool', role='assistant', text='mcp__orrery_mail__show_files')
        store.decorate(note_md_row, stream, note_event)
    note_ref, = note_event['references']
    note_token = store.read(note_ref['id'], note_md_row)['document']
    assert store.read_document_link(note_token, 'paper.pdf', wiki=True)['document_path'] == str(vault / 'paper.pdf')
    phone_note = store.read(note_ref['id'], note_md_row, mobile=True)['document']
    assert store.read_phone_attachment(phone_note, 'boat.png', wiki=True, kind='image', row=note_md_row)['document_path'] == str(vault / 'boat.png')
    assert store.read_phone_attachment(phone_note, 'paper.pdf', wiki=True, kind='pdf', row=note_md_row)['document_path'] == str(vault / 'paper.pdf')


@pytest.mark.parametrize('ext', ['pdf', 'docx', 'pptx'])
def test_routes_offer_and_serve_the_pdf_to_the_local_page_only(work, monkeypatch, ext):
    pdf, store = work / ('report.' + ext), ReferenceStore()
    if ext != 'pdf':
        pdf.write_bytes(b'PK\x03\x04fixture')
        monkeypatch.setattr('office_preview.convert', lambda data, suffix: PDF)
    bound = codex(work, pdf)
    active = bound

    async def roster(_request, name, *_args, **_options):
        assert name == bound['name']
        return active

    monkeypatch.setattr(backend, 'conversation_bound_row', roster)

    async def check():
        nonlocal active
        app = web.Application()
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app[backend.TMUX_BIN_KEY] = backend.LegacyTargetBoundary('tmux')
        app.router.add_get('/preview', backend.serve_conversation_preview)
        app.router.add_get('/media', backend.preview_markdown_media)
        async with TestClient(TestServer(app)) as client:
            own = f'127.0.0.1:{client.port}'
            page = {'Host': own, 'Origin': f'http://{own}', 'Sec-Fetch-Site': 'same-origin'}
            ref, = chips(bound, store)
            async with client.get('/preview', params=dict(ref=ref['id']), headers=page) as response:
                data = await response.json()
                assert (response.status, data.get('mime')) == (200, 'application/pdf')
            foreign = [dict(page, Host=f'localhost:{client.port}'), dict(page, Origin='https://example.invalid'),
                       dict(page, **{'Sec-Fetch-Site': 'cross-site'})]
            for headers in foreign:
                async with client.get('/preview', params=dict(ref=ref['id']), headers=headers) as response:
                    assert response.status != 200
                async with client.get('/media', params=dict(media=data['media']), headers=headers) as response:
                    assert response.status != 200
            async with client.get('/media', params=dict(media=data['media']), headers=page) as response:
                assert response.status == 200 and await response.read() == PDF
            async with client.get('/media', params=dict(media=data['media']), headers=dict(page, Range='bytes=0-4')) as response:
                assert response.status == 206 and await response.read() == PDF[:5]
            active = dict(bound, native_session_id='another-session')
            async with client.get('/media', params=dict(media=data['media']), headers=page) as response:
                assert response.status != 200

    asyncio.run(check())
