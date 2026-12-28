"""Local ephemeral broker; no live files, providers or listening production port."""
import asyncio
import hashlib
import json
import secrets

from aiohttp import web
from aiohttp.test_utils import TestServer
from aiohttp import ClientSession
from PIL import Image
import pytest

import orrery_backend as backend
from test_conversation_preview import setup, call


@pytest.mark.parametrize('kind', ['png', 'pdf'])
def test_only_the_same_file_and_version_share(tmp_path, kind):
    doc = tmp_path / ('map.' + kind)
    Image.new('RGB', (80, 40), 'white').save(doc)
    copy = tmp_path / ('other.' + kind)
    copy.write_bytes(doc.read_bytes())
    version = hashlib.sha256(doc.read_bytes()).hexdigest()
    store = backend.ReferenceStore()
    app = web.Application()
    app[backend.CONVERSATION_REFERENCES_KEY] = store
    app.router.add_post('/ink', backend.preview_ink)

    def target(path):
        if kind == 'png':
            return dict(path=str(path), version=version)
        return dict(media=store.grant_media(path)['media'], version=version)

    async def exercise():
        async with TestServer(app) as server, ClientSession() as http:
            async def post(key, action, **fields):
                headers = {'Origin':str(server.make_url('/')).rstrip('/'), 'Sec-Fetch-Site':'same-origin'}
                async with http.post(server.make_url('/ink'), headers=headers,
                                     json=dict(key=key, action=action, client=key, **fields)) as reply:
                    return await reply.json()

            first, second, third = [secrets.token_hex(24) for _ in range(3)]
            assert not (await post(first, 'join', target={**target(doc),'version':'0'*64}))['ok']
            assert (await post(first, 'join', target=target(doc)))['others'] == []
            assert (await post(third, 'join', target=target(copy)))['others'] == []
            assert len((await post(second, 'join', target=target(doc)))['others']) == 1
            assert json.loads((await post(first, 'wait'))['events'][0])[0] == 'join'
            for sender, reader in ((first,second), (second,first)):
                assert (await post(sender, 'push', delta=[[1]]))['ok']
                assert json.loads((await post(reader, 'wait'))['events'][0])[2] == [[1]]
            assert not store.ink_peers[third].pending
            doc.write_bytes(b'changed')
            assert not (await post(first, 'push', delta=[[2]]))['ok']
            for key in (first,second,third):
                await post(key,'leave')
            assert not store.ink_peers

    asyncio.run(exercise())


def test_record_must_still_authorize_delivery(tmp_path, monkeypatch):
    path = tmp_path / 'map.png'
    Image.new('RGB', (40, 40)).save(path)
    store, row, event = setup(tmp_path, call('mcp__orrery_mail__show_files', {'paths':[path.name]}))

    async def bound(request, name):
        return row

    monkeypatch.setattr(backend, 'conversation_bound_row', bound)

    async def exercise():
        target = dict(ref=event['references'][0]['id'], version=hashlib.sha256(path.read_bytes()).hexdigest())
        _, check = await backend.ink_room(None, store, target, None)
        await check(None)
        (tmp_path/'bound.jsonl').write_text('{}\n')
        with pytest.raises(ValueError):
            await check(None)

    asyncio.run(exercise())
