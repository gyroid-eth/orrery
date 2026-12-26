"""Claude's direct show_files PDF opens only after its own successful result.

Synthetic records only. Every check goes through the public flow:
history.open_reader -> ReferenceStore.decorate_all -> ReferenceStore.read.
"""
import pytest

import conversation_history as history
from conversation_preview import PreviewUnavailable, RecordedDesktopPdfOrigin, ReferenceStore
from test_conversation_providers import claude, line, page, row


TOOL = 'mcp__orrery-mail__show_files'
PDF = b'%PDF-1.4\n% synthetic media-grant fixture\n%%EOF\n'


@pytest.fixture
def fixture(tmp_path):
    cwd = tmp_path.resolve() / 'workspace'
    cwd.mkdir()
    pdf = cwd / 'report.pdf'
    pdf.write_bytes(PDF)
    transcript = cwd / 'record.jsonl'
    return transcript, row(transcript, 'claude-code'), pdf


def request(cwd):
    return claude('user', 'Show the fixture.', cwd=str(cwd))


def call(path, name=TOOL):
    return claude('assistant', [dict(type='tool_use', id='toolu_fixture', name=name,
                                     input=dict(paths=[str(path)]))])


def result(call_id='toolu_fixture', content='Shown.', **flags):
    return claude('user', [dict(type='tool_result', tool_use_id=call_id, content=content, **flags)])


def write(transcript, *records):
    transcript.write_bytes(b''.join(map(line, records)))


def decorate(store, bound, *, local=True, **cursor):
    with history.open_reader(bound) as reader:
        loaded = reader.read_page(**cursor)
        store.decorate_all(bound, reader, loaded['events'], local_recorded_pdf=local)
    return loaded['events']


def chips(events):
    """PDF chips on any event, so that a stray one on the call side is seen too."""
    return [ref for event in events for ref in event.get('references', ())
            if ref['label'].endswith('.pdf')]


def issued(transcript, bound, pdf):
    write(transcript, request(pdf.parent), call(pdf), result())
    store = ReferenceStore()
    ref, = chips(decorate(store, bound))
    return store, ref['id']


@pytest.mark.parametrize('flags', [{}, {'is_error': False}], ids=['no-flag', 'is-error-false'])
def test_successful_call_opens_as_a_recorded_desktop_pdf(fixture, flags):
    transcript, bound, pdf = fixture
    write(transcript, request(pdf.parent), call(pdf), result(**flags))
    store = ReferenceStore()
    events = decorate(store, bound)
    # One chip per call, on the result row only.
    ref, = chips(events)
    assert [event['kind'] for event in events if chips([event])] == ['tool_result']
    assert ref['label'] == pdf.name
    # Later conversation records do not expire the grant.
    with transcript.open('ab') as stream:
        stream.write(line(claude('assistant', [dict(type='text', text='Done.')])))
    data = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert (data['kind'], data['mime']) == ('pdf', 'application/pdf')
    grant = store.media_context(data['media'])
    assert grant.path == pdf
    assert type(grant.origin) is RecordedDesktopPdfOrigin


DENIED = {
    'no-result': lambda pdf: [call(pdf)],
    'is-error': lambda pdf: [call(pdf), result(is_error=True)],
    'other-id': lambda pdf: [call(pdf), result('toolu_other')],
    'other-server': lambda pdf: [call(pdf, 'mcp__unrelated__show_files'), result()],
    'other-tool': lambda pdf: [call(pdf, 'mcp__orrery-mail__show_file'), result()],
    'written-in-text': lambda pdf: [
        claude('assistant', [dict(type='text', text=f'{TOOL}({{"paths": ["{pdf}"]}})')]), result()],
    'path-only-in-result': lambda pdf: [
        call(pdf.parent / 'notes.md'), result(content=f'Shown: {pdf}')],
}


@pytest.mark.parametrize('records', DENIED.values(), ids=DENIED)
def test_unconfirmed_or_foreign_calls_get_no_pdf_chip(fixture, records):
    transcript, bound, pdf = fixture
    (pdf.parent / 'notes.md').write_text('# Synthetic notes\n')
    write(transcript, request(pdf.parent), *records(pdf))
    assert chips(decorate(ReferenceStore(), bound)) == []


@pytest.mark.parametrize('failed', [False, True])
def test_outside_pdf_requires_success(fixture, failed):
    transcript, bound, pdf = fixture
    outside = pdf.parent.parent / 'outside.pdf'
    outside.write_bytes(PDF)
    write(transcript, request(pdf.parent), call(outside), result(is_error=failed))
    store = ReferenceStore()
    refs = chips(decorate(store, bound))
    if failed:
        assert not refs
        return
    ref, = refs
    data = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert store.media_context(data['media']).path == outside


def test_the_phone_gets_one_chip_on_the_call(fixture):
    transcript, bound, pdf = fixture
    write(transcript, request(pdf.parent), call(pdf), result())
    store = ReferenceStore()
    ref, = chips(decorate(store, bound, local=False))
    assert 'pdf_pin_key' not in ref
    assert store.read(ref['id'], bound, mobile=True)['kind'] == 'pdf'


@pytest.mark.parametrize('options', [
    dict(local_recorded_pdf=False),
    dict(local_recorded_pdf=True, thumbnail=True),
    dict(local_recorded_pdf=True, html=True),
], ids=['not-local', 'thumbnail', 'html'])
def test_issued_chip_refuses_other_kinds_of_read(fixture, options):
    store, ref = issued(*fixture)
    with pytest.raises(PreviewUnavailable):
        store.read(ref, fixture[1], **options)


def test_result_arriving_on_a_later_poll(fixture):
    transcript, bound, pdf = fixture
    write(transcript, request(pdf.parent), call(pdf))
    store = ReferenceStore()
    with history.open_reader(bound) as reader:
        first = reader.read_page()
        store.decorate_all(bound, reader, first['events'], local_recorded_pdf=True)
    assert chips(first['events']) == []
    with transcript.open('ab') as stream:
        stream.write(line(result()))
    later = decorate(store, bound, after=first['after'])
    assert [event['kind'] for event in later] == ['tool_result']
    ref, = chips(later)
    assert store.read(ref['id'], bound, local_recorded_pdf=True)['kind'] == 'pdf'


@pytest.mark.parametrize('failed', [False, True], ids=['success', 'is-error'])
def test_call_and_result_on_separate_history_pages(fixture, failed):
    transcript, bound, pdf = fixture
    write(transcript, request(pdf.parent), call(pdf), result(is_error=failed))
    newest = page(bound, limit=1)
    cursors = [dict(limit=1), dict(limit=1, before=newest['events'][0]['cursor_before'])]
    store = ReferenceStore()
    pages = [decorate(store, bound, **cursor) for cursor in cursors]
    assert [[event['kind'] for event in events] for events in pages] == [['tool_result'], ['tool']]
    newest_page, older_page = pages
    assert chips(older_page) == []
    if failed:
        assert chips(newest_page) == []
        return
    ref, = chips(newest_page)
    assert store.read(ref['id'], bound, local_recorded_pdf=True)['kind'] == 'pdf'


def fail_result(transcript, pdf):
    write(transcript, request(pdf.parent), call(pdf), result(is_error=True))


def drop_result(transcript, pdf):
    write(transcript, request(pdf.parent), call(pdf))


def change_result_id(transcript, pdf):
    write(transcript, request(pdf.parent), call(pdf), result('toolu_other'))


def change_call(transcript, pdf):
    write(transcript, request(pdf.parent), call(pdf.parent / 'other.pdf'), result())


def remove_pdf(transcript, pdf):
    pdf.unlink()


def link_pdf(transcript, pdf):
    target = pdf.parent / 'other.pdf'
    target.write_bytes(PDF)
    pdf.unlink()
    pdf.symlink_to(target)


def replace_pdf_content(transcript, pdf):
    pdf.write_bytes(b'synthetic text, no longer a PDF\n')


@pytest.mark.parametrize('change', [fail_result, drop_result, change_result_id, change_call,
                                    remove_pdf, link_pdf, replace_pdf_content])
def test_click_rechecks_the_transcript_and_the_file(fixture, change):
    transcript, bound, pdf = fixture
    store, ref = issued(transcript, bound, pdf)
    change(transcript, pdf)
    with pytest.raises(PreviewUnavailable):
        store.read(ref, bound, local_recorded_pdf=True)
