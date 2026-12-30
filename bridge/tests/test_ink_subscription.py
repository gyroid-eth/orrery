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


@pytest.mark.parametrize('other,phone,shared', [('Beta',False,False), ('Alpha',True,True), (None,False,True)])
def test_same_path_respects_composer(tmp_path, monkeypatch, other, phone, shared):
    path = tmp_path/'same.png'
    Image.new('RGB', (40, 40)).save(path)
    target = dict(path=str(path), version=hashlib.sha256(path.read_bytes()).hexdigest())
    async def bound(request, name):
        return dict(name=name, program='codex', native_session_id='session-'+name)
    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    app = web.Application()
    store = app[backend.CONVERSATION_REFERENCES_KEY] = backend.ReferenceStore()
    app.router.add_post('/ink', backend.preview_ink)

    async def exercise():
        async with TestServer(app) as server, ClientSession() as http:
            async def post(key, action, mobile=False, **fields):
                headers = {} if mobile else {'Origin':str(server.make_url('/')).rstrip('/'), 'Sec-Fetch-Site':'same-origin'}
                async with http.post(server.make_url('/ink?mobile=1' if mobile else '/ink'), headers=headers,
                                     json=dict(key=key, client=key, action=action, **fields)) as response:
                    result = await response.json()
                    assert result['ok']
                    return result
            a,b = secrets.token_hex(24),secrets.token_hex(24)
            await post(a,'join',session='Alpha' if other else None,target=target)
            owner = dict(name=other) if phone else dict(session=other)
            joined = await post(b,'join',phone,target=target,**owner)
            assert bool(joined['others']) == shared
            await post(a,'push',delta=[[1]])
            assert bool(store.ink_peers[b].pending) == shared
            if shared:
                assert json.loads((await post(b,'wait',phone,**owner))['events'][0])[2] == [[1]]
            await post(a,'leave')
            await post(b,'leave',phone,**owner)
    asyncio.run(exercise())


@pytest.mark.parametrize('scenario', ['close','late','concurrent','lost','discard','exception','unknown','inflight',
                                      'http-capability','http-queue-status','http-promote','ws-queue-status','ws-promote',
                                      'http-queue','ws-queue'])
def test_shared_draft_transfer(tmp_path, scenario, monkeypatch):
    import base64
    doc = tmp_path/'sample.png'
    Image.new('RGB', (20, 20)).save(doc)
    target = dict(path=str(doc), version=hashlib.sha256(doc.read_bytes()).hexdigest())
    app = web.Application()
    store = app[backend.CONVERSATION_REFERENCES_KEY] = backend.ReferenceStore()
    app.router.add_post('/ink', backend.preview_ink)
    a,b,uid = [secrets.token_hex(24) for _ in range(3)]
    stroke = [uid, 1, dict(type=0,w=4,color='#123456',alpha=50), base64.b64encode(bytes(16)).decode()]
    if scenario.startswith(('http-', 'ws-')):
        from unittest.mock import AsyncMock
        import mobile_input
        transport, action = scenario.split('-', 1)
        write = AsyncMock(return_value='accepted')

        class Coordinator:
            async def request(self, operation, payload, *, ink):
                return dict(state=await store.ink_writer(ink, None, write)())

        mobile_input.install_routes(app, Coordinator())

    async def run():
        async with TestServer(app) as server, ClientSession() as http:
            keys = {}
            async def post(device, action, **fields):
                if action == 'join':
                    keys[device] = secrets.token_hex(24)
                headers = {'Origin':str(server.make_url('/')).rstrip('/'), 'Sec-Fetch-Site':'same-origin'}
                body = dict(key=keys[device], client=device, device=device, action=action, **fields)
                async with http.post(server.make_url('/ink'), headers=headers, json=body) as response:
                    result = await response.json()
                    assert result['ok']
                    return result

            await post(a,'join',target=target)
            if scenario!='late':
                await post(b,'join',target=target)
            await post(a,'push',delta=[stroke])
            if scenario=='late':
                await post(a,'leave')
                assert (await post(b,'join',target=target))['draft']==[stroke]
            else:
                assert json.loads((await post(b,'wait'))['events'][0])==['draft',[stroke]]
                if scenario=='close':
                    await post(a,'leave')

            async def claim(device):
                return (await post(device,'claim',ids=[uid]))['taken']

            if scenario.startswith(('http-', 'ws-')):
                ticket = await claim(b)
                assert ticket
                if transport == 'http':
                    headers = {'Origin':str(server.make_url('/')).rstrip('/'),
                               'X-ORRERY-Mobile-Contract':mobile_input.CONTRACT, 'X-ORRERY-Ink-Ticket':ticket}
                    async with http.post(server.make_url('/_mobile/terminal/queue'), headers=headers,
                                         json=dict(action=action)) as response:
                        assert response.status == (200 if action == 'queue' else 403)
                else:
                    from types import SimpleNamespace
                    peer = AsyncMock()
                    bridge = SimpleNamespace(config=SimpleNamespace(session=None), clients={peer},
                                             _closed=False, _incarnation='fixture', submit_prompt=write)
                    manager = backend.SessionBridgeManager('tmux', tmp_path, ink_store=store)
                    state = SimpleNamespace(bridge=bridge)
                    manager._find_attached_pane = lambda *_: state
                    await manager.handle_message(peer, set(), dict(type='submit-prompt', mode=action, paneId='%1',
                        session=None, incarnation='fixture', inputAck='1:1', data='draft', inkTicket=ticket))
                    assert peer.send_json.await_args.args[0]['status'] == ('accepted' if action == 'queue' else 'refused')
                if action == 'queue':
                    assert (await post(a,'join',target=target))['draft'] == [[uid]]
                    write.assert_awaited_once()
                else:
                    assert (await post(b,'join',target=target))['draft'] == [stroke]
                    write.assert_not_awaited()
            elif scenario=='concurrent':
                first, second = await asyncio.gather(claim(a),claim(b))
                writes=[]
                async def deliver():
                    await asyncio.sleep(.01)
                    writes.append(True)
                    return 'accepted'
                results = await asyncio.gather(*(store.ink_writer(k,None,deliver)() for k in (first,second,await claim(a))))
                assert sorted(results)==['accepted','refused','refused'] and len(writes)==1
            elif scenario=='exception':
                async def refuse():raise backend.TargetRefused('TMUX_SOCKET_CHANGED')
                with pytest.raises(backend.TargetRefused):
                    await store.ink_writer(await claim(b),None,refuse)()
                assert await claim(a)
                assert (await post(a,'discard',ids=[uid]))['taken']
            elif scenario in ('unknown','inflight'):
                loop=asyncio.get_running_loop()
                later=loop.call_later
                expiry=[]
                def capture(delay,fn,*args,**kw):
                    if delay==60:expiry.append(lambda:fn(*args))
                    return later(delay,fn,*args,**kw)
                monkeypatch.setattr(loop,'call_later',capture)
                async def uncertain():
                    if scenario=='inflight':
                        expiry[0]()
                        assert not await claim(a)
                    return 'unknown'
                ticket=await claim(b)
                assert await store.ink_writer(ticket,None,uncertain)()=='unknown'
                if scenario=='unknown':
                    assert not await claim(a)
                    expiry[0]()
                assert ticket not in store.ink_tickets
                assert (await post(a,'discard',ids=[uid]))['taken']
            elif scenario=='discard':
                await post(b,'discard',ids=[uid])
                assert (await post(b,'join',target=target))['draft']==[stroke]
                await post(a,'discard',ids=[uid])
                assert not await claim(b)
            else:
                ticket=await claim(b)
                assert ticket and await claim(a)  # no dispatch on preview or cancellation
                assert not (await post(b,'claim',session='Other',ids=[uid]))['taken']
                assert not (await post(a,'discard',session='Other',ids=[uid]))['taken']
                calls=[]
                async def send():
                    calls.append(True)
                    return 'accepted'
                if scenario=='lost':
                    async def refuse():return 'refused'
                    assert await store.ink_writer(ticket,None,refuse)()=='refused'
                    assert await claim(a)
                    await store.ink_writer(ticket,None,send)()  # drop the receipt
                assert await store.ink_writer(ticket,None,send)()=='accepted'
                assert len(calls)==1
                assert (await post(a,'join',target=target))['draft']==[[uid]]
                await post(a,'push',delta=[stroke])
                assert not await claim(a)
                assert (await post(b,'join',target=target))['draft']==[[uid]]
                assert await store.ink_writer(ticket,None,send)('different')=='refused'
            for peer in list(store.ink_peers.values()):
                peer.close()
    asyncio.run(run())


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


def test_slow_binding_and_one_outage_do_not_block_ink(tmp_path, monkeypatch):
    path = tmp_path / 'map.png'
    Image.new('RGB', (40, 40)).save(path)
    store, row, event = setup(tmp_path, call('mcp__orrery_mail__show_files', {'paths':[path.name]}))
    target = dict(ref=event['references'][0]['id'], version=hashlib.sha256(path.read_bytes()).hexdigest())
    app = web.Application()
    app[backend.CONVERSATION_REFERENCES_KEY] = store
    app.router.add_post('/ink', backend.preview_ink)
    monkeypatch.setattr(backend.InkPeer, 'refresh_seconds', .1)

    async def exercise():
        started, failed, recovered = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def bound(request, name):
            if request.query_string == 'mobile=1' and len(store.ink_peers) == 2:
                if not started.is_set():
                    started.set()
                    await asyncio.sleep(5)
                    failed.set()
                    raise backend.HistoryUnavailable('dashboard_unavailable')
                recovered.set()
            return row
        monkeypatch.setattr(backend, 'conversation_bound_row', bound)
        async with TestServer(app) as server, ClientSession() as http:
            a, b = secrets.token_hex(24), secrets.token_hex(24)
            async def post(key, action, **extra):
                mobile = key == a
                headers = {} if mobile else {'Origin':str(server.make_url('/')).rstrip('/'), 'Sec-Fetch-Site':'same-origin'}
                payload = dict(key=key, client=key, action=action, **extra)
                if mobile:
                    payload['name'] = row['name']
                async with http.post(server.make_url('/ink?mobile=1' if mobile else '/ink'),
                                     headers=headers, json=payload) as reply:
                    return await reply.json()
            for key in (a,b):
                assert (await post(key, 'join', target=target))['ok']
            await post(a,'wait')
            async def deliver(sender, reader):
                assert (await post(sender,'push',delta=[[1]]))['ok']
                assert [json.loads(e)[0] for e in (await post(reader,'wait'))['events']] == ['ink']
            for stage in (started, failed, recovered):
                await asyncio.wait_for(stage.wait(), 6)
                for sender, reader in ((a,b),(b,a)):
                    await asyncio.wait_for(deliver(sender,reader), .5)
            assert len(store.ink_peers) == 2
            row['native_session_id'] = 'changed'
            # Either subscription may receive the other's departure first.
            await asyncio.wait_for(asyncio.gather(*(p.monitor for p in store.ink_peers.values()),
                                                  return_exceptions=True), 1)
            assert not store.ink_peers
    asyncio.run(exercise())
