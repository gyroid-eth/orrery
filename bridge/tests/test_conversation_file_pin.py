"""One local file bookmark matches a newly authorized item, never just its name."""
import asyncio
import re
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import conversation_history as history
import orrery_backend as backend
import test_conversation_claude_pdf as claude
from conversation_preview import PreviewUnavailable, ReferenceStore
from test_conversation_input_images import codex as user_message, png, url
from test_conversation_markdown_references import codex_history, codex_message, markdown
from test_conversation_pdf_chips_browser import _make_attachment
from test_conversation_providers import line, row
from test_conversation_show_files_pdf import FORMS, PDF, work
from test_conversation_shown_images import completed_call, native_delivery


def read(bound, store, local=True, **cursor):
    with history.open_reader(bound) as reader:
        page = reader.read_page(**cursor)
        scope = store.decorate_all(bound, reader, page['events'], local_recorded_pdf=local)
    return scope, page['events']


def key(ref):
    assert re.fullmatch('[0-9a-f]{64}', ref.get('file_pin_key', '')), 'Cannot match the file after reload'
    return ref['file_pin_key']


@pytest.mark.parametrize('form', FORMS)
def test_pdf_after_relaunch_uses_a_fresh_grant(work, form):
    bound = form(work, work / 'report.pdf')
    store = ReferenceStore()
    scope, events = read(bound, store)
    ref, = events[0]['references']
    refreshed = dict(bound, created=99, history_receipt_ts='2026-12-24T01:00:00Z')
    other = ReferenceStore()
    again, fresh = read(refreshed, other)
    item, = fresh[0]['references']
    assert item['id'] != ref['id']
    assert key(item) == key(ref) and scope == again
    with pytest.raises(PreviewUnavailable):
        other.read(ref['id'], refreshed, local_recorded_pdf=True)
    assert other.read(item['id'], refreshed, local_recorded_pdf=True)['kind'] == 'pdf'


@pytest.mark.parametrize('form', ['claude', 'dsh', 'hermes', 'codex'])
def test_image_remains_the_same_record_on_a_fresh_read(tmp_path, form):
    image = tmp_path / 'chart.png'
    image.write_bytes(png())
    _, bound, _ = native_delivery(tmp_path, [str(image)], form)
    scope, events = read(bound, ReferenceStore())
    restarted = dict(bound, history_receipt_ts='2026-12-25T00:00:00Z')
    new_store = ReferenceStore()
    new_scope, fresh = read(restarted, new_store)
    with pytest.raises(PreviewUnavailable, match='reference_expired'):
        new_store.read_image_bytes(events[-1]['references'][0]['id'], restarted)
    assert new_store.read_image_bytes(fresh[-1]['references'][0]['id'], restarted) == image.read_bytes()
    assert scope == new_scope
    assert key(events[-1]['references'][0]) == key(fresh[-1]['references'][0])
    original = events[-1]['references'][0]['image_origin']
    assert re.fullmatch('[a-f0-9]{64}', original)
    assert original == fresh[-1]['references'][0]['image_origin']
    public, relayed = read(bound, ReferenceStore(), local=False)
    remote = relayed[-1]['references'][0]
    assert public is None and 'file_pin_key' not in remote
    assert remote['image_origin'] == original
    for change in (dict(created=999), dict(mail_instance_id='different')):
        _, replaced = read(dict(bound, **change), ReferenceStore())
        assert original != replaced[-1]['references'][0]['image_origin']


def test_claude_success_on_an_older_page_is_required(tmp_path):
    log, pdf = tmp_path / 'session.jsonl', tmp_path / 'paper.pdf'
    pdf.write_bytes(PDF)
    bound = row(log, 'claude-code')
    claude.write(log, claude.request(tmp_path), claude.call(pdf), claude.result())
    _, events = read(bound, ReferenceStore())
    original, = claude.chips(events)
    with log.open('ab') as stream:
        stream.write(line(claude.claude('assistant', 'Later.')) * 301)
    _, older = read(bound, ReferenceStore(), after=events[-1]['cursor_before'], limit=1)
    found, = claude.chips(older)
    assert key(found) == key(original)
    claude.write(log, claude.request(tmp_path), claude.call(pdf), claude.result(is_error=True))
    assert not claude.chips(read(bound, ReferenceStore())[1])


def test_file_formats_have_distinct_recorded_items(tmp_path):
    names = ['plot.png', 'clip.mp4', 'notes.md', 'data.csv', 'draw.py', 'read.txt',
             'page.html', 'report.pdf', 'slides.pptx', 'plan.docx', 'sheet.xlsx', 'part.stl']
    for name in names:
        (tmp_path / name).write_bytes(b'fixture')
    bound = codex_history(tmp_path, completed_call([str(tmp_path / name) for name in names]))
    _, events = read(bound, ReferenceStore())
    refs = events[0]['references']
    assert {ref['label'] for ref in refs} == set(names)
    assert len({key(ref) for ref in refs}) == len(names)


def test_inline_and_embedded_images_but_no_plain_document_link(tmp_path):
    image = tmp_path / 'chart.png'
    image.write_bytes(png())
    bound = codex_history(tmp_path, codex_message(markdown(image)), codex_message('[Note](note.md)'),
                          user_message([dict(type='input_text', text='Image'), dict(type='input_image', image_url=url())]))
    store = ReferenceStore()
    _, (reply, link, human) = read(bound, store)
    inline, = reply['markdown_images']
    embedded, = human['references']
    assert not link.get('references') and not link.get('markdown_images')
    assert key(inline) != key(embedded)
    for ref in (inline, embedded):
        assert store.read(ref['id'], bound)['kind'] == 'image'


def test_replaced_upload_never_matches_a_new_grant(tmp_path):
    relative = _make_attachment(tmp_path, 'paper.pdf', PDF)
    bound = codex_history(tmp_path, user_message([dict(type='input_text', text='Read this.\n\n' + relative)]))
    store = ReferenceStore()
    _, events = read(bound, store)
    old, = events[0]['references']
    (tmp_path / relative).write_bytes(PDF + b'changed')
    with pytest.raises(PreviewUnavailable):
        store.read(old['id'], bound)
    _, newer = read(bound, ReferenceStore())
    assert key(old) != key(newer[0]['references'][0])


def test_only_the_local_page_can_remember_the_same_file(tmp_path, monkeypatch):
    paths = [tmp_path / folder / 'notes.md' for folder in ('a', 'b')]
    for path in paths:
        path.parent.mkdir()
        path.write_text('# First')
    bound = codex_history(tmp_path, completed_call(list(map(str, paths))))
    store = ReferenceStore()

    async def roster(*args, **kwargs):
        return bound

    monkeypatch.setattr(backend, 'conversation_bound_row', roster)

    async def check():
        app = web.Application()
        app[backend.CONVERSATION_REFERENCES_KEY] = store
        app[backend.TMUX_BIN_KEY] = backend.LegacyTargetBoundary('tmux')
        app.router.add_get('/conversation', backend.serve_conversation)
        async with TestClient(TestServer(app)) as client:
            page = {'Origin': str(client.make_url('/').origin()), 'Sec-Fetch-Site': 'same-origin'}

            async def fetch(headers, **query):
                response = await client.get('/conversation', params={'agent': bound['name'], **query}, headers=headers)
                body = await response.json()
                assert response.status == 200, body
                return body

            other = await fetch({'Sec-Fetch-Site': 'cross-site'})
            assert 'file_pin_scope' not in other
            assert all('file_pin_key' not in item for item in other['events'][0]['references'])
            parents = other['events'][0]['references']
            assert all(re.fullmatch('[0-9a-f]{64}', item['image_origin']) for item in parents)
            assert parents[0]['image_origin'] != parents[1]['image_origin']
            initial = await fetch(page)
            event, = initial['events']
            first, second = event['references']
            assert key(first) != key(second)
            scope = initial['file_pin_scope']
            paths[1].write_text('# Edited')
            log = Path(bound['transcript_path'])
            with log.open('ab') as stream:
                stream.write(line(codex_message('Later')) * 301)
            assert event['id'] not in [item['id'] for item in (await fetch(page))['events']]
            older = await fetch(page, after=event['cursor_before'], limit=1)
            matched, = [item for item in older['events'][0]['references'] if key(item) == key(second)]
            assert store.read(matched['id'], bound)['text'] == '# Edited'
            log.write_bytes(log.read_bytes().replace(b'exec-fixture-call', b'exec-another-call'))
            changed = await fetch(page, after=event['cursor_before'], limit=1)
            assert key(changed['events'][0]['references'][1]) != key(second)
            bound['project_key'] = 'other-project'
            assert (await fetch(page))['file_pin_scope'] != scope
            del bound['project_key']
            bound['history_session_id'] = 'second-session'
            assert (await fetch(page))['file_pin_scope'] != scope

    asyncio.run(check())
