"""Use only the file returned by the dashboard for the pending sticker."""
import asyncio
import json

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer
import pytest

import conversation_preview as preview
import orrery_backend as backend
from test_conversation_show_files_pdf import PDF
from test_workbook import example


@pytest.mark.parametrize('ext,kind', [('obj','mesh'), ('stl','mesh'), ('xlsx','workbook'),
                                      ('docx','pdf'), ('pptx','pdf')])
def test_mobile_sticker_document(tmp_path, monkeypatch, ext, kind):
    file = tmp_path / ('book.' + ext)
    data = example(result='4') if ext == 'xlsx' else b'PK\x03\x04sample'
    file.write_bytes(data)
    monkeypatch.setattr(preview.office_preview, 'convert', lambda *_: PDF)
    key = 'a'*32
    proof = 'b'*32+'.r.1234567890.'+'c'*64+'.'+'d'*64
    grant = dict(sticker=key, proof=proof)
    pending = {key: str(file)}

    async def lookup(request):
        if request.headers.get('X-Orrery-Stickers') != proof:
            return web.json_response({}, status=403)
        body = await request.read()
        assert body == json.dumps(dict(action='file', key=key), separators=(',', ':')).encode()
        return web.json_response({'file': pending.get(key)})

    async def check():
        dashboard = web.Application()
        dashboard.router.add_post('/api/mobile-stickers', lookup)
        app = web.Application()
        app.router.add_post('/path', backend.preview_clicked_path)
        store = app[backend.CONVERSATION_REFERENCES_KEY] = preview.ReferenceStore()
        async with TestServer(dashboard) as server, ClientSession() as http:
            monkeypatch.setattr(backend, 'DASHBOARD_URL', str(server.make_url('/')).rstrip('/'))
            app[backend.HTTP_SESSION_KEY] = http
            async with TestClient(TestServer(app)) as client:
                async def read(payload, **headers):
                    response = await client.post('/path?mobile=1', json=payload, headers=headers)
                    return await response.json()
                assert not (await read(dict(grant, path=str(file))))['ok']
                assert not (await read(grant, Origin='null'))['ok']
                assert not (await read(dict(grant, proof='0'*32+proof[32:])))['ok']
                result = await read(grant)
                assert result['ok'] and result['kind'] == kind
                if kind == 'pdf':
                    assert store.media_context(result['media']).projection is not None
                # The old relay's path-only request cannot grant a new document type.
                legacy = await read({'path': str(file)})
                assert not legacy['ok'] or legacy['kind'] == 'text'
                pending.clear()
                assert (await read(grant))['error'] == 'reference_expired'

    asyncio.run(check())
