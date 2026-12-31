"""Isolated pasted-room persistence, authorization and delivery."""
import asyncio
import base64
import hashlib
import io
import json
import secrets
import stat
import struct

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from PIL import Image
import pytest

import orrery_backend as backend
import pasted_image_store as paste


def uid():
    return secrets.token_hex(24)


def picture():
    out = io.BytesIO()
    Image.new('RGB',(36,24),'red').save(out,'PNG')
    data = out.getvalue()
    return dict(id=uid(),rev=0,sha256=hashlib.sha256(data).hexdigest(),
                mime='image/png',data=base64.b64encode(data).decode())


def notes():
    raw = base64.b64encode(struct.pack('<ff',12,10)).decode()
    return [dict(id=uid(),box=[0,0,10000,10000],comment='Here',
                 lines=[[uid(),1,dict(type=0,color='#ff8800',w=3,alpha=100),raw]])]


def test_private_ledger(tmp_path,monkeypatch):
    store, room, device = paste.Store(tmp_path),'a'*64,uid()
    def put(body):
        return store.run(room,'put',body=body,device=device,image=paste.inspect_image(body))['item']
    raw = picture()
    item = put(raw)
    folder = store.root/room
    path = folder/(raw['id']+'.blob')
    assert stat.S_IMODE(folder.stat().st_mode)==0o700
    assert stat.S_IMODE(path.stat().st_mode)==stat.S_IMODE((folder/'index.json').stat().st_mode)==0o600
    assert put(raw)==item
    for _ in range(4):
        put(picture())
    with pytest.raises(paste.Refusal,match='room_limit'):
        put(picture())
    with pytest.raises(paste.Refusal,match='store_limit'):
        monkeypatch.setattr(paste,'LIMIT',1)
        new = picture()
        store.run('b'*64,'put',body=new,device=device,image=paste.inspect_image(new))
    p = dict(id=item['id'],rev=1)
    with monkeypatch.context() as m:
        m.setattr(paste.os,'replace',lambda *_: (_ for _ in ()).throw(OSError()))
        with pytest.raises(OSError):
            store.run(room,'remove',body={**p,'confirmed':True},device=device)
    assert path.exists() and not list(folder.glob('.stage-*'))
    store.run(room,'busy',body=[p],ticket=uid())
    orphan = folder/(uid()+'.blob')
    orphan.touch(mode=0o600)
    restarted = paste.Store(tmp_path)
    assert restarted.run(room)['live'][p['id']]['item']['state']=='unknown'
    assert not orphan.exists()
    monkeypatch.setattr(paste.time,'time',lambda:item['expires']+60)
    state = restarted.run(room)
    assert len(state['live'])==1
    subscription = paste.Subscription(room,(),state)
    assert len(state['dead'])==4
    monkeypatch.setattr(paste.time,'time',lambda:item['expires']+61+paste.DAY)
    assert subscription.expired() and len(restarted.run(room)['dead'])==4
    monkeypatch.setattr(paste.time,'time',lambda:item['expires']+3700+paste.DAY)
    assert not restarted.run(room)['dead']
    assert path.exists()
    path.unlink()
    path.symlink_to(folder/'index.json')
    with pytest.raises(paste.Refusal):
        store.run(room)
    with pytest.raises(paste.Refusal):
        linked=tmp_path/'alias'
        linked.symlink_to(tmp_path/'runtime')
        paste.Store(linked).run(room)


@pytest.mark.parametrize('outcome',['accepted','refused','unknown','drafted'])
@pytest.mark.parametrize('mode',['instance','project'])
def test_paste_http(tmp_path,monkeypatch,outcome,mode):
    row=dict(name='Fixture',mail_instance_id='a'*32,mail_agent_id=4,project_key='fixture',
             history_binding='bound',running=True,history_session_id='rec',transcript_path='record',
             program='codex',created=1,session_action_revision='c'*64)
    payload=dict(scope='live',scope_mode=mode,agents=[row])
    if mode=='instance':
        del row['project_key']
        payload['mail_instance_id']='aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
    else:
        payload['project_key']='fixture'
    async def api(request):
        return 83
    monkeypatch.setattr(backend,'conversation_api_version',api)
    async def roster(request,*,not_before):
        assert not_before is not None
        return payload
    monkeypatch.setattr(backend,'conversation_live_agents',roster)
    app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
    store=app[backend.CONVERSATION_REFERENCES_KEY]=backend.ReferenceStore()
    store.paste_broker=paste.Broker(paste.Store(tmp_path))
    base='/telemetry/conversation/'
    app.router.add_post(base+'ink',backend.preview_ink)
    app.router.add_post(base+'pasted-image',backend.pasted_request)

    async def exercise():
        async with TestServer(app) as server, ClientSession() as http:
            configs=[dict(key=uid(),device=uid(),session='Fixture'),dict(key=uid(),device=uid(),name='Fixture')]
            async def post(i,action,status=200,headers=None,**fields):
                h={'Accept':'application/json'}
                if not i:
                    h['Origin']=str(server.make_url('/')).rstrip('/')
                h.update(headers or {})
                path=base+('pasted-image' if action in ('put','get','remove') else 'ink')
                async with http.post(server.make_url(path+('?mobile=1' if i else '')),headers=h,
                                     json=dict(configs[i],action=action,**fields)) as reply:
                    data=await reply.json()
                    assert reply.status==status and reply.headers['Cache-Control']=='no-store',data
                    assert data['ok']==(status==200)
                    return data
            target=dict(pasted=1,mail_instance_id='a'*32,mail_agent_id=4)
            payload['scope_mode']='unknown'
            await post(0,'join',403,client=uid(),target=target)
            payload['scope_mode']=mode
            await post(0,'join',403,client=uid(),target=dict(target,mail_instance_id='b'*32))
            if mode=='instance':
                row['mail_instance_id']='b'*32
                await post(0,'join',403,client=uid(),target=dict(target,mail_instance_id='b'*32))
                row['mail_instance_id']='a'*32
            else:
                row['project_key']='other'
                await post(0,'join',403,client=uid(),target=target)
                del row['project_key']
            for i in range(2):
                data=await post(i,'join',client=uid(),target=target)
                assert data['seq']==0 and data['items']==[]
                configs[i]['room']=data['room']
            assert configs[0]['room']==configs[1]['room']
            raw=picture()
            await post(0,'put',403,{'Origin':'https://example.invalid'},**raw)
            await post(1,'put',403,{'Cookie':'fixture=1'},**raw)
            await post(0,'put',400,extra=None,**raw)
            await post(0,'put',422,**{**raw,'sha256':'0'*64})
            await post(0,'put',**raw)
            event=json.loads((await post(1,'wait'))['events'][0])
            assert event[:3]==['paste',1,'set'] and event[3]['width']==36
            p=dict(id=raw['id'],rev=1)
            assert (await post(1,'get',**p))['data']==raw['data']
            await post(1,'remove',403,id=raw['id'],rev=0,confirmed=False)
            old=await post(0,'claim',ids=[],pastes=[p])
            await post(1,'push',delta=dict(**p,notes=notes()))
            await post(0,'remove',409,confirmed=True,**p)
            await post(0,'claim',409,ids=[],pastes=[p])
            p['rev']=2
            await post(0,'remove',409,confirmed=False,**p)
            events=(await post(0,'wait'))['events']
            assert [json.loads(e)[1] for e in events]==[1,2]
            count=0
            async def write():
                nonlocal count
                count+=1
                await asyncio.sleep(.02)
                return outcome
            def writer(ticket):
                return store.ink_writer(ticket['taken'],'Fixture',write)()
            assert await writer(old)=='refused' and count==0
            stale=await post(0,'claim',ids=[],pastes=[p])
            row['session_action_revision']='e'*64
            assert await writer(stale)=='refused' and count==0
            await post(0,'get',403,**p)
            row['session_action_revision']='c'*64
            field='mail_instance_id' if mode=='instance' else 'project_key'
            top=payload.pop(field)
            await post(0,'get',403,**p)
            payload[field]='b'*32
            await post(0,'get',403,**p)
            payload[field]=top
            payload['scope_mode']='unknown'
            await post(0,'get',403,**p)
            payload['scope_mode']=mode
            if mode=='instance':
                payload['scope']='all'
                await post(0,'get',403,**p)
                payload['scope']='live'
                payload.update(scope_mode='project',project_key='a'*32)
                await post(0,'get',403,**p)
                payload['scope_mode']=mode
                del payload['project_key']
            a,b=[await post(i,'claim',ids=[],pastes=[p]) for i in range(2)]
            results=await asyncio.gather(writer(a),writer(b))
            assert count==1 and sorted(results)==sorted([outcome,'refused'])
            if outcome=='accepted':
                assert (await post(0,'get',409,**p))['error']=='already_sent'
                assert json.loads((await post(1,'wait'))['events'][-1])[3]['reason']=='sent'
            elif outcome=='refused':
                await post(0,'remove',confirmed=True,**p)
            else:
                assert (await post(1,'claim',409,ids=[],pastes=[p]))['error']=='busy'
            cancel=picture()
            await post(0,'remove',id=cancel['id'],rev=0,confirmed=False)
            await post(0,'put',410,**cancel)
            # A late registration must not resurrect a cancelled attachment.
            if outcome=='accepted':
                zero=picture()
                await post(0,'put',**zero)
                batch=[dict(id=zero['id'],rev=1)]
                claim=await post(1,'claim',ids=[],pastes=batch)
                assert await writer(claim)=='accepted' and count==2
                await post(0,'claim',409,ids=[],pastes=batch)
            await post(0,'leave')
            row['created']=2
            await post(1,'wait',403)
    asyncio.run(exercise())


def test_no_peer_paste_routes():
    for routes in (backend.PEER_RELAY_GET_TAILS,backend.PEER_RELAY_POST_TAILS):
        assert not any(path.endswith(('/pasted-image','/ink')) for path in routes)


def test_required_types_and_notes():
    target=dict(pasted=1,mail_instance_id='a'*32,mail_agent_id=1)
    body=dict(action='join',session='Fixture',key=uid(),client=uid(),device=uid(),target=target)
    assert paste.validate(body,False,False)=='Fixture'
    for change in [dict(key='A'*48),dict(target=dict(target,pasted=True)),dict(name='Fixture'),
                   dict(target=dict(target,mail_agent_id=False)),dict(client=None)]:
        with pytest.raises(paste.Refusal):
            paste.validate(dict(body,**change),False,False)
    for change in [dict(box=[1,1,1,1]),dict(comment='字'*6000),dict(box=[1,2,3,4])]:
        with pytest.raises(paste.Refusal):
            paste.check_notes([dict(notes()[0],**change)])
    with pytest.raises(paste.Refusal):
        json.loads('{"id":1,"id":2}',object_pairs_hook=paste.unique)


def test_broker_posts_the_committed_snapshot_without_rescanning(tmp_path,monkeypatch):
    store,room=paste.Store(tmp_path),'a'*64
    broker=paste.Broker(store)
    sub=paste.Subscription(room,(),store.run(room))
    broker.clients[uid()]=sub
    scans=[]
    load=store.load
    def counted(folder):
        scans.append(folder)
        return load(folder)
    monkeypatch.setattr(store,'load',counted)
    raw=picture()
    result=asyncio.run(broker.change(room,'put',device=uid(),body=raw,image=paste.inspect_image(raw)))
    assert json.loads(sub.drain()['events'][0])==['paste',1,'set',result['item']]
    assert len(scans)==1
