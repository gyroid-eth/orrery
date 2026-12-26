"""Office projections keep the original recorded-file authority."""
import pytest
from test_conversation_show_files_pdf import PDF, chips, codex, work
import conversation_preview as preview
import orrery_backend as backend


@pytest.mark.parametrize('ext', ['docx', 'pptx'])
@pytest.mark.parametrize('outside', [False, True])
def test_office_projection(work, monkeypatch, ext, outside):
    path = (work.parent if outside else work) / ('sample.' + ext)
    path.write_bytes(b'PK\x03\x04first')
    store = preview.ReferenceStore()
    bound = codex(work, path)
    ref, = chips(bound, store)
    calls = []
    def convert(data, suffix):
        calls.append((data, suffix))
        return PDF + data
    monkeypatch.setattr(preview.office_preview, 'convert', convert)
    data = store.read(ref['id'], bound, local_recorded_pdf=True)
    token = data['media']
    grant = store.media_context(token)
    assert data['document_path'] == str(path) and data['kind'] == 'pdf'
    assert grant.path == path
    raw, current, original = backend._read_pdf_note_bytes(store, None, None, None, fixed=(token, grant))
    assert raw == PDF + path.read_bytes() and original == path
    phone, = chips(bound, store, local=False)
    mobile = store.read(phone['id'], bound, mobile=True)
    assert mobile['mime'] == 'application/pdf' and mobile['document_path'] == str(path)
    assert len(calls) == 1
    path.write_bytes(b'PK\x03\x04second')
    with pytest.raises(preview.PreviewUnavailable, match='preview_changed'):
        current()
    updated = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert len(calls) == 2 and updated['pdf_contents'] != data['pdf_contents']


@pytest.mark.parametrize('reason', ['office_missing', 'office_timeout', 'office_failed'])
def test_office_error_is_visible_and_retryable(work, monkeypatch, reason):
    path = work / 'sample.docx'
    path.write_bytes(b'PK\x03\x04office')
    store = preview.ReferenceStore()
    bound = codex(work, path)
    ref, = chips(bound, store)
    def fail(data, suffix):
        raise ValueError(reason)
    monkeypatch.setattr(preview.office_preview, 'convert', fail)
    with pytest.raises(preview.PreviewUnavailable, match=reason):
        store.read(ref['id'], bound, local_recorded_pdf=True)
    monkeypatch.setattr(preview.office_preview, 'convert', lambda *_: PDF)
    assert store.read(ref['id'], bound, local_recorded_pdf=True)['mime'] == 'application/pdf'
    path.write_bytes(bytes.fromhex('d0cf11e0a1b11ae1'))
    with pytest.raises(preview.PreviewUnavailable, match='office_locked'):
        store.read(ref['id'], bound, local_recorded_pdf=True)


def test_profile_reuse_and_single_recovery(monkeypatch):
    office = preview.office_preview
    seen = []
    def render(data, suffix, profile):
        seen.append(profile)
        if len(seen) == 3:
            raise ValueError('office_failed')
        return PDF
    monkeypatch.setattr(office, '_profile', None)
    monkeypatch.setattr(office, '_render', render)
    for _ in range(3):
        assert office.convert(b'fixture', '.docx') == PDF
    assert seen[0] == seen[1] == seen[2] != seen[3]
    assert not seen[0].exists()
    office._profile.cleanup()
