"""Exercise the actual iframe and local Git routes against a synthetic dashboard."""
import asyncio

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

import orrery_backend as backend


def test_worktrees_only_from_direct_local_page(monkeypatch):
    path = '/api/worktrees'
    detail = path + '/detail'
    key = 'ab12' * 8
    opt_in = 'X-Orrery-Worktrees'
    calls = []

    async def dashboard(request):
        calls.append((request.path_qs, request.headers.getall(opt_in, []), request.headers.get('Cookie')))
        return web.Response(text='fixture', headers={'Cache-Control': 'public'})

    async def run():
        app = web.Application()
        app.router.add_get('/{tail:.*}', dashboard)
        async with TestServer(app) as source, ClientSession() as session:
            upstream = str(source.make_url('/').origin())
            monkeypatch.setattr(backend, 'DASHBOARD_URL', upstream)
            bridge = backend.create_app()
            bridge.cleanup_ctx.clear()
            bridge[backend.HTTP_SESSION_KEY] = session
            async with TestClient(TestServer(bridge)) as client:
                origin = str(client.make_url('/').origin())
                headers = {opt_in: '1', 'Origin': origin, 'Referer': origin + '/network/', 'Cookie': 'fixture=1'}
                for url in (path, detail + '?id=' + key):
                    async with client.get(url, headers=headers) as response:
                        assert response.status == 200 and await response.text() == 'fixture'
                        assert response.headers['Cache-Control'] == 'no-store'
                        assert calls.pop() == (url, ['1'], None)
                    for extra in ({opt_in: '0'}, {'Origin': upstream}, {'Referer': upstream + '/'},
                                  {'Sec-Fetch-Site': 'same-site'}, {'X-Forwarded-For': '127.0.0.1'}):
                        assert (await client.get(url, headers=headers | extra)).status == 403
                    assert (await client.get(url, headers={'X-Orrery-Unpushed-Work': '1'})).status == 403
                    assert (await client.get(url, headers=[(opt_in, '1')] * 2)).status == 403
                    assert (await client.get('/network' + url, headers=headers)).status == 403
                    assert (await client.post(url, json={}, headers=headers)).status == 405
                    assert (await client.head(url, headers=headers)).status == 405
                for query in ('', '?path=x', '?id=../x', '?id=' + key.upper(), '?id=' + key[:-1],
                              '?id=' + key + '0', '?id=' + key + '&id=' + key, '?id=' + key + '&path=x'):
                    assert (await client.get(detail + query, headers=headers)).status == 400
                assert (await client.get(path + '?id=' + key, headers=headers)).status == 400
                assert (await client.get('/network/worktrees.js')).status == 200
                assert calls.pop() == ('/worktrees.js', [], None)
                monkeypatch.setattr(backend, 'DASHBOARD_URL', upstream.replace('http:', 'https:'))
                assert (await client.get(path, headers=headers)).status == 403
                assert not calls

    asyncio.run(run())
