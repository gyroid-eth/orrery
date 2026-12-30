import base64
import errno
import io
import os
import random
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image
import pytest

import orrery_backend as backend
import time


def home_workspace(monkeypatch, tmp_path):
    """A fake $HOME well below ``/`` (>= 3 parts); the real home is untouched."""
    home = tmp_path / 'home'
    home.mkdir()
    home = home.resolve()
    monkeypatch.setattr(Path, 'home', lambda: home)
    return home


def attachment_app(references):
    app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
    app[backend.CONVERSATION_REFERENCES_KEY] = references
    app.router.add_post('/telemetry/prompt-attachment', backend.serve_prompt_attachment)
    return app


def png_base64():
    pixels = io.BytesIO()
    Image.new('RGB', (2, 2), 'navy').save(pixels, format='PNG')
    return base64.b64encode(pixels.getvalue()).decode()


@pytest.mark.asyncio
@pytest.mark.parametrize('kind,format,label', [
    ('image', None, '元の名前.png'),
    ('file', 'mov', 'Screen recording 1.02.mov'),
    ('file', 'zip', 'Archive.zip'),
    ('file', '', 'README'),
])
@pytest.mark.parametrize('path_backed', [False, True])
async def test_attachment_is_written_to_the_selected_workspace(monkeypatch, tmp_path, kind, format, label, path_backed):
    workspace = tmp_path / 'working folder'
    workspace.mkdir()
    incarnation = 'a' * 32
    state = SimpleNamespace(bridge=SimpleNamespace(_incarnation=incarnation))
    monkeypatch.setattr(backend, 'composer_pane_state', lambda app, name, pane: state)

    async def cwd(app, name, pane):
        assert (name, pane) == ('Fixture', '%40')
        return workspace

    monkeypatch.setattr(backend, 'pane_probe_cwd', cwd)
    app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
    app.router.add_post('/telemetry/prompt-attachment', backend.serve_prompt_attachment)
    async with TestClient(TestServer(app)) as client:
        body = dict(session='Fixture', paneId='%40', incarnation=incarnation, kind=kind)
        if kind == 'image':
            pixels = io.BytesIO()
            Image.new('RGB', (2, 2), 'navy').save(pixels, format='PNG')
            data = pixels.getvalue()
        else:
            body['format'] = format
            data = b'\x00\xfffixture\n'
        if path_backed:
            source = tmp_path / label
            source.write_bytes(data)
            body.update(kind='path', sourcePath=str(source))
            body.pop('format', None)
            body['sourceVersion'] = backend.attachment_source_version(source.stat())
            changed = await client.post('/telemetry/prompt-attachment', json={**body, 'sourceVersion': '1:2:3:4:5'})
            assert changed.status == 422
            assert (await changed.json())['error'] == 'attachment_source_unreadable'
        else:
            body['data'] = base64.b64encode(data).decode()
        body['label'] = label
        missing = await client.post('/telemetry/prompt-attachment', json={**body, 'incarnation': 'b' * 32})
        assert missing.status == 409
        overridden = await client.post('/telemetry/prompt-attachment', json={**body, 'destination': '/tmp'})
        assert overridden.status == 400
        response = await client.post('/telemetry/prompt-attachment', json=body)
        result = await response.json()
        assert response.status == 200, result
        assert result['path'].startswith('./.orrery-input-')
        saved = workspace / result['path']
        assert saved.stat().st_mode & 0o777 == 0o600
        assert (saved.parent / '.gitignore').read_text() == '*\n'
        assert saved.with_name(saved.name+'.label').read_text() == body['label']
        if kind == 'image':
            with Image.open(saved) as picture:
                assert picture.size == (2, 2)
                assert picture.getpixel((0, 0)) == (0, 0, 128)
        else:
            assert saved.suffix == ('.' + format if format else '')
            assert saved.read_bytes() == data


@pytest.mark.parametrize('change', ['metadata', 'equal', 'overwrite', 'replace', 'delete'])
def test_sticker_source_version(tmp_path, change, caplog):
    source = tmp_path / 'chosen.txt'
    source.write_bytes(b'first')
    if change == 'metadata':
        os.utime(source, (1, 1))
    selected = source.stat()
    version = backend.attachment_source_version(selected)

    def at_a_later_ctime(edit):
        # Linux moves this stamp in steps (1 ms or more), so one edit can keep it.
        deadline = time.monotonic() + 3.0
        while True:
            edit()
            if source.stat().st_ctime_ns > selected.st_ctime_ns:
                return
            if time.monotonic() >= deadline:
                pytest.fail("Fixture ctime did not advance within 3 seconds")
            time.sleep(0.005)

    if change in ('metadata', 'equal'):
        if change == 'equal':
            # Model a screenshot selected at exactly its last write timestamp.
            seconds, nanos = divmod(selected.st_mtime_ns, 1_000_000_000)
            version = f'{selected.st_dev}:{selected.st_ino}:{selected.st_size}:{seconds}:{nanos}'
        at_a_later_ctime(lambda: source.chmod(0o600))
        assert source.stat().st_mtime_ns == selected.st_mtime_ns
        assert backend.attachment_source_version(source.stat()) != version
        assert backend.read_attachment_source(source, version) == b'first'
        return
    if change == 'overwrite':
        at_a_later_ctime(lambda: source.write_bytes(b'other'))
        stamp = selected.st_ctime_ns + 1_000_000_000
        os.utime(source, ns=(stamp, stamp))
    elif change == 'replace':
        source.rename(tmp_path / 'original')
        source.write_bytes(b'other')
    else:
        source.unlink()
    with pytest.raises(ValueError, match='attachment_source_unreadable'):
        backend.read_attachment_source(source, version)
    if change != 'delete':
        assert ('mtime' if change == 'overwrite' else 'ino') in caplog.text


def test_sticker_exact_version_allows_future_mtime(tmp_path):
    source = tmp_path / 'future.txt'
    source.write_bytes(b'first')
    future = source.stat().st_ctime_ns + 86_400_000_000_000
    os.utime(source, ns=(future, future))
    selected = source.stat()
    assert selected.st_mtime_ns > selected.st_ctime_ns
    assert backend.read_attachment_source(source, backend.attachment_source_version(selected)) == b'first'


def test_sticker_rejects_future_selection_after_same_size_write(tmp_path, caplog):
    source = tmp_path / 'chosen.txt'
    source.write_bytes(b'first')
    selected = source.stat()
    source.write_bytes(b'other')
    now = source.stat()
    seconds = max(now.st_ctime_ns, now.st_mtime_ns) // 1_000_000_000 + 1
    version = f'{selected.st_dev}:{selected.st_ino}:{selected.st_size}:{seconds}:0'
    with pytest.raises(ValueError, match='attachment_source_unreadable'):
        backend.read_attachment_source(source, version)
    assert 'mismatch: ctime' in caplog.text


@pytest.mark.parametrize('replacement', ['file', 'parent', 'content'])
def test_sticker_rejects_replaced_source_before_staging(tmp_path, replacement):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    parent = tmp_path / 'chosen'
    parent.mkdir()
    source = parent / 'note.txt'
    source.write_bytes(b'first')
    version = backend.attachment_source_version(source.stat())
    if replacement == 'file':
        source.rename(parent / 'saved.txt')
    elif replacement == 'parent':
        parent.rename(tmp_path / 'saved')
        parent.mkdir()
    source.write_bytes(b'other data' if replacement == 'content' else b'other')
    with pytest.raises(ValueError, match='attachment_source_unreadable'):
        backend.stage_prompt_attachment_path(workspace, str(source), source_version=version)
    assert not list(workspace.iterdir())


def test_only_a_regular_file_over_the_limit_gets_its_original_path(tmp_path, monkeypatch):
    import mobile_file

    limit = 64
    monkeypatch.setattr(mobile_file, 'MAX_FILE_BYTES', limit)
    source = tmp_path / 'Fixture.zip'
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    source.write_bytes(b'x' * limit)
    saved = backend.stage_prompt_attachment_path(workspace, str(source))
    assert (workspace / saved).read_bytes() == b'x' * limit
    source.write_bytes(b'x' * (limit + 1))
    assert backend.stage_prompt_attachment_path(workspace, str(source)) is None

    link = tmp_path / 'link.zip'
    link.symlink_to(source)
    for path in (link, tmp_path / 'missing.zip', workspace):
        with pytest.raises(ValueError, match='attachment_source_unreadable'):
            backend.stage_prompt_attachment_path(workspace, str(path))


@pytest.mark.asyncio
async def test_selected_image_bytes_save_even_when_the_desktop_path_cannot_be_read(monkeypatch, tmp_path, caplog):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    folder = workspace / '.orrery-input-images'
    folder.mkdir()
    for index in range(50):
        (folder / f'{index:032x}.png').write_bytes(b'previous image')
    source = tmp_path / 'Desktop' / 'Screenshot.png'
    original_open = backend.os.open

    def protected_open(path, *args, **kwargs):
        if str(path) == str(source):
            raise PermissionError(errno.EPERM, 'Protected folder')
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(backend.os, 'open', protected_open)
    state = SimpleNamespace(bridge=SimpleNamespace(_incarnation='a' * 32))
    monkeypatch.setattr(backend, 'composer_pane_state', lambda *args: state)

    async def cwd(*args):
        return workspace

    monkeypatch.setattr(backend, 'pane_probe_cwd', cwd)
    app = web.Application()
    app.router.add_post('/telemetry/prompt-attachment', backend.serve_prompt_attachment)
    raw = io.BytesIO()
    size = (2000, 1800)
    Image.frombytes('RGB', size, random.Random(1).randbytes(size[0] * size[1] * 3)).save(raw, format='PNG')
    assert raw.tell() > 10 * 1024**2
    common = {'session': 'Fixture', 'paneId': '%40', 'incarnation': 'a' * 32, 'label': source.name}
    async with TestClient(TestServer(app)) as client:
        denied = await client.post('/telemetry/prompt-attachment',
                                   json={**common, 'kind': 'path', 'sourcePath': str(source)})
        assert denied.status == 422
        assert (await denied.json())['error'] == 'attachment_source_unreadable'
        assert 'reason=attachment_source_unreadable status=422 errno=1' in caplog.text
        assert str(source) not in caplog.text
        saved = await client.post('/telemetry/prompt-attachment',
                                  json={**common, 'kind': 'image', 'data': base64.b64encode(raw.getvalue()).decode()})
        assert saved.status == 200
        destination = workspace / (await saved.json())['path']
        with Image.open(destination) as image:
            assert image.size == size
        assert len(list(folder.glob('*.png'))) == 51


@pytest.mark.asyncio
async def test_clipboard_snapshot_is_loopback_scoped_and_cannot_accept_paths(monkeypatch):
    calls = []

    async def read(*, snapshot):
        assert snapshot is True
        calls.append(snapshot)
        return {'attachments': [{'name': 'file.md', 'data': 'IyBEcmFmdA=='}]}

    monkeypatch.setattr(backend, 'host_kind', lambda: 'wsl')
    monkeypatch.setattr(backend, 'read_windows_clipboard', read)
    app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
    app.router.add_post('/telemetry/clipboard/attachments', backend.serve_clipboard_attachments)
    async with TestClient(TestServer(app)) as client:
        foreign = await client.post('/telemetry/clipboard/attachments', json={},
                                    headers={'Origin': 'https://elsewhere.invalid'})
        assert foreign.status == 403
        forged = await client.post('/telemetry/clipboard/attachments', json={'path': '/private/file.md'})
        assert forged.status == 400
        result = await client.post('/telemetry/clipboard/attachments', json={})
        assert result.status == 200
        assert result.headers['Cache-Control'] == 'no-store'
        assert (await result.json())['attachments'] == [{'name': 'file.md', 'data': 'IyBEcmFmdA=='}]
        assert calls == [True]


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['image', 'file', 'path'])
async def test_attachment_stages_inside_a_home_workspace(monkeypatch, tmp_path, kind):
    home = home_workspace(monkeypatch, tmp_path)
    incarnation = 'a' * 32
    state = SimpleNamespace(bridge=SimpleNamespace(_incarnation=incarnation))
    monkeypatch.setattr(backend, 'composer_pane_state', lambda *args: state)

    async def cwd(*args):
        return home

    monkeypatch.setattr(backend, 'pane_probe_cwd', cwd)
    references = backend.ReferenceStore()
    body = dict(session='Fixture', paneId='%40', incarnation=incarnation, kind=kind)
    if kind == 'image':
        body['data'] = png_base64()
    elif kind == 'file':
        body.update(format='txt', data=base64.b64encode(b'notes\n').decode())
    else:
        source = tmp_path / 'Screenshot.png'
        source.write_bytes(base64.b64decode(png_base64()))
        body.update(sourcePath=str(source))
    async with TestClient(TestServer(attachment_app(references))) as client:
        response = await client.post('/telemetry/prompt-attachment', json=body)
        result = await response.json()
        assert response.status == 200, result
    folder = '.orrery-input-files' if kind == 'file' else '.orrery-input-images'
    saved = home / result['path']
    assert saved.parent == home / folder
    assert saved.stat().st_mode & 0o777 == 0o600
    assert (saved.parent / '.gitignore').read_text() == '*\n'
    # Staging must never leave a marker (or anything else) directly in $HOME.
    assert not (home / '.gitignore').exists()
    assert list(home.iterdir()) == [home / folder]
    assert references.uploads[('Fixture', result['path'].removeprefix('./'))] == saved
    if kind == 'file':
        assert saved.read_bytes() == b'notes\n'


@pytest.mark.asyncio
@pytest.mark.parametrize('broad', ['/', '/tmp', '/Users', '/private', '/usr'])
async def test_attachment_workspace_still_rejects_broad_roots(monkeypatch, tmp_path, broad):
    home = home_workspace(monkeypatch, tmp_path)
    state = SimpleNamespace(bridge=SimpleNamespace(_incarnation='a' * 32))
    monkeypatch.setattr(backend, 'composer_pane_state', lambda *args: state)

    async def cwd(*args):
        return Path(broad)

    monkeypatch.setattr(backend, 'pane_probe_cwd', cwd)
    body = dict(session='Fixture', paneId='%40', incarnation='a' * 32, kind='image',
                data=png_base64())
    async with TestClient(TestServer(attachment_app(backend.ReferenceStore()))) as client:
        response = await client.post('/telemetry/prompt-attachment', json=body)
        assert response.status == 409
        assert (await response.json())['error'] == 'attachment_workspace_unavailable'
    assert not (home / '.orrery-input-images').exists()


def test_attachment_root_admits_home_but_general_previews_keep_it_denied(monkeypatch, tmp_path):
    from conversation_preview import BROAD_ROOTS, PreviewUnavailable, ReferenceStore, attachment_root_path, root_path

    home = home_workspace(monkeypatch, tmp_path)
    assert root_path(str(home)) is None
    assert attachment_root_path(str(home)) == home
    for broad in BROAD_ROOTS:
        try:
            exists = broad.is_dir()
        except OSError:
            exists = False
        if exists:
            assert attachment_root_path(str(broad)) is None
    secret = home / 'secret.txt'
    secret.write_text('private')
    with pytest.raises(PreviewUnavailable) as denied:
        ReferenceStore().policy(str(secret), None)
    assert str(denied.value) == 'preview_path_denied'
