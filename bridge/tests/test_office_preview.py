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


@pytest.mark.parametrize('standard,installed', [(True, True), (False, True), (False, False)])
def test_windows_office_location(tmp_path, monkeypatch, standard, installed):
    import base64
    from pathlib import Path
    office = preview.office_preview
    original = Path.is_file
    def exists(path):
        if path.name == 'soffice.com':
            return standard
        return path.name == 'powershell.exe' or original(path)
    monkeypatch.setattr(Path, 'is_file', exists)
    monkeypatch.setattr(office.shutil, 'which', lambda _: None)
    paths = []
    def translate(args, **kw):
        paths.append(Path(args[-1]))
        return args[-1]
    monkeypatch.setattr(office.subprocess, 'check_output', translate)
    def run(args, **kw):
        script = base64.b64decode(args[-1]).decode('utf-16-le')
        assert ('InstallPath' in script) == (not standard)
        assert 'Start-Process -FilePath $exe' in script
        if not installed:
            return 127
        (paths[0] / 'out/input.pdf').write_bytes(PDF)
        return 0
    monkeypatch.setattr(office.subprocess, 'call', run)
    if installed:
        assert office._render(b'fixture', '.docx', tmp_path) == PDF
    else:
        with pytest.raises(ValueError, match='office_missing'):
            office._render(b'fixture', '.docx', tmp_path)
