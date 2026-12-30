"""Exercise the actual iframe and local Git routes against a synthetic dashboard."""
import asyncio

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer
from yarl import URL

import orrery_backend as backend


def test_worktrees_only_from_direct_local_page(monkeypatch):
    path = '/api/worktrees'
    detail = path + '/detail'
    history = path + '/history'
    peers = path + '/peers'
    status = 200
    key = 'ab12' * 8
    opt_in = 'X-Orrery-Worktrees'
    calls = []

    async def dashboard(request):
        calls.append((request.path_qs, request.headers.getall(opt_in, []), request.headers.get('Cookie')))
        if status == 307:
            raise web.HTTPTemporaryRedirect(location='/unexpected')
        return web.Response(text='fixture', status=status, headers={'Cache-Control': 'public'})

    async def run():
        nonlocal status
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
                repo = 'repo=' + key
                cursor = 'cdef' * 8
                suffixes = ('', '&before=' + cursor, '&page=' + cursor, '&entry=' + cursor)
                pages = [history + '?' + repo + suffix for suffix in suffixes]
                peer_pages = [peers] + [peers + '?' + repo + suffix for suffix in suffixes]
                reads = [path + '/inventory', path + '/revision', peers + '/revision']
                for url in (path, detail + '?id=' + key, *pages, *peer_pages, *reads):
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
                assert (await client.get(history, headers=headers)).status == 400
                for query in ('repo=', 'repo=' + key.upper(), 'repo=' + key[:-1], repo + '0',
                              'repo=' + 'g' * 32, 'repo=%61' + key[1:], '%72epo=' + key,
                              repo + '&' + repo, repo + '&limit=1', repo + '&page=', repo + '&',
                              'before=' + cursor + '&' + repo, repo + '&entry=' + cursor.upper(),
                              repo + '&before=' + cursor[1:], repo + '&page=' + cursor + '0',
                              repo + '&page=' + cursor + '&entry=' + cursor,
                              repo + '&before=' + cursor + '&before=' + cursor):
                    for endpoint in (history, peers):
                        url = URL(endpoint + '?' + query, encoded=True)
                        assert (await client.get(url, headers=headers)).status == 400
                for alias in ('/api/worktrees/%68istory', history + '/', '/api/worktrees//history',
                              '/api/worktrees/%70eers', peers + '/', '/api/worktrees//peers'):
                    url = URL(alias + '?' + repo, encoded=True)
                    assert (await client.get(url, headers=headers)).status == 403
                for url in reads:
                    assert (await client.get(url + '?' + repo, headers=headers)).status == 400
                    assert (await client.get(url + '/', headers=headers)).status == 403
                    alias = URL(url.replace('/worktrees/', '/%77orktrees/'), encoded=True)
                    assert (await client.get(alias, headers=headers)).status == 403
                for export in (path + '/export', '/network' + path + '/export', path + '/%65xport',
                               path + '/export/revision', '/network' + path + '/export/revision'):
                    for suffix in ('', '?' + repo):
                        url = URL(export + suffix, encoded=True)
                        assert (await client.get(url, headers=headers)).status == 403
                assert not calls
                for status in (400, 403, 404, 409, 503, 307):
                    for url in (pages[0], *peer_pages, *reads):
                        async with client.get(url, headers=headers, allow_redirects=False) as res:
                            assert res.status == (502 if status == 307 else status)
                            assert 'Location' not in res.headers
                            assert res.headers['Cache-Control'] == 'no-store'
                            assert calls.pop() == (url, ['1'], None)
                status = 200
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


def test_worktree_title_is_a_fixed_local_post(monkeypatch):
    path = '/api/worktrees/title'
    opt_in = 'X-Orrery-Worktrees'
    calls = []
    status = 200

    async def dashboard(request):
        calls.append((request.method, request.path_qs, await request.json(), request.headers))
        if status == 307:
            raise web.HTTPTemporaryRedirect(location='/unexpected')
        return web.json_response({'status': status}, status=status, headers={'Cache-Control': 'public'})

    async def run():
        nonlocal status
        app = web.Application()
        app.router.add_route('*', '/{tail:.*}', dashboard)
        async with TestServer(app) as source, ClientSession() as session:
            upstream = str(source.make_url('/').origin())
            monkeypatch.setattr(backend, 'DASHBOARD_URL', upstream)
            bridge = backend.create_app()
            bridge.cleanup_ctx.clear()
            bridge[backend.HTTP_SESSION_KEY] = session
            async with TestClient(TestServer(bridge)) as client:
                origin = str(client.make_url('/').origin())
                headers = {opt_in: '1', 'Origin': origin, 'Cookie': 'fixture=1', 'Authorization': 'fixture'}
                body = {'id': 'ab12' * 8, 'revision': 'cd34' * 8, 'title': 'New title'}
                for status in (200, 400, 403, 404, 409, 503, 307):
                    async with client.post(path, json=body, headers=headers, allow_redirects=False) as res:
                        assert res.status == (502 if status == 307 else status)
                        assert res.headers['Cache-Control'] == 'no-store'
                        if status != 307:
                            assert await res.json() == {'status': status}
                    method, url, payload, sent = calls.pop()
                    assert (method, url, payload) == ('POST', path, body)
                    assert sent.getall(opt_in) == ['1'] and sent['Content-Type'] == 'application/json'
                    assert not any(name in sent for name in headers if name != opt_in)
                assert (await client.get(path, headers=headers)).status == 405
                for denied in ({opt_in: '1'}, {'Origin': origin}, headers | {'Origin': upstream},
                               headers | {'Forwarded': 'for=127.0.0.1'}, headers | {'X-Forwarded-Host': 'localhost'},
                               [*headers.items(), (opt_in, '1')], [*headers.items(), ('Origin', origin)]):
                    assert (await client.post(path, json=body, headers=denied)).status == 403
                for alias in ('/network' + path, path + '/', '/api/worktrees//title',
                              URL('/api/worktrees/%74itle', encoded=True)):
                    assert (await client.post(alias, json=body, headers=headers)).status == 403
                assert (await client.post(path + '?id=x', json=body, headers=headers)).status == 400
                assert (await client.post(path, data='{}', headers=headers)).status == 415
                for chunked in (None, True):
                    res = await client.post(path, json={'title': 'x' * 4096}, headers=headers, chunked=chunked)
                    assert res.status == 413
                assert not calls

    asyncio.run(run())
