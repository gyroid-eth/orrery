"""Pane-scoped mobile terminal: private control fixtures, no live tmux/agents."""
import asyncio
from collections import deque
import contextlib
import importlib
import importlib.util
import json
import fcntl
import threading
import os
import shlex
from pathlib import Path
import sys
import time
from uuid import uuid4
from types import SimpleNamespace

import pytest

BRIDGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BRIDGE))
from control_server import ControlConfig, TmuxControlBridge, PaneInfo


def test_fresh_target_instance_id_validation():
    import mobile_input as mobile

    async def scenario():
        seen=[]
        async def lookup(name,ref):
            seen.append(ref)
            return None

        coordinator=mobile.InputCoordinator(SimpleNamespace(fresh=True),lookup,enabled=True)
        payload=dict(contract=mobile.CONTRACT,owner='fixture',reader_epoch='a'*32,
                     epoch=coordinator.epoch,name='Example',mail_agent_id=3)
        instance="abcdef01-2345-4678-9abc-def012345678"
        for invalid in ['peer-wsl',instance.upper(),instance[:-1],instance+'0','legacy']:
            with pytest.raises(mobile.InputRefused,match='input_target_invalid'):
                await coordinator.request('targets',dict(payload,mail_instance_id=invalid))
        with pytest.raises(mobile.InputRefused,match='input_target_unavailable'):
            await coordinator.request('targets',dict(payload,mail_instance_id=instance))
        assert seen==[dict(mail_instance_id=instance,mail_agent_id=3)]

    asyncio.run(scenario())



def bridge_fixture(tmp_path, name='FixtureCurie'):
    bridge=TmuxControlBridge(ControlConfig('127.0.0.1',0,name,'tmux',history_dir=tmp_path))
    bridge.master_fd=99  # Synthetic writer owns no actual host descriptor.
    bridge.panes={'%3':PaneInfo('%3','@1','$2','0','0',80,24,True,'Main','fixture')}
    async def history(pane, *, deadline):return None
    bridge.read_mobile_history_size=history
    return bridge


@pytest.mark.parametrize('max_lines', [40, 120, 200])
@pytest.mark.parametrize('case',['accepted','overflow','timeout','ack_error'])
def test_bounded_capture_uses_real_parser_and_keeps_next_ack_aligned(tmp_path,monkeypatch,case,max_lines):
    async def scenario():
        bridge=bridge_fixture(tmp_path)
        assert hasattr(bridge,'capture_mobile_preview'),'bounded pane capture is absent'
        import control_server
        monkeypatch.setattr(control_server,'admit_command',lambda *a,**kw:None)
        writes=[];aborts=[]
        bridge._abort_mobile_stream=lambda:aborts.append(True)
        async def writer(payload):writes.append(payload)
        bridge._write_master=writer
        async def no_history(*a,**kw):raise AssertionError('recorder/history capture must not be used')
        bridge.capture_pane=no_history
        task=asyncio.create_task(bridge.capture_mobile_preview('%3',24,deadline=time.monotonic()+(.05 if case=='timeout' else 1), max_lines=max_lines))
        while not writes:await asyncio.sleep(0)
        assert b'capture-pane' in writes[0] and f'-S {24-max_lines}'.encode() in writes[0] and b'-E 23' in writes[0]
        if case=='timeout':
            with pytest.raises(Exception):await task
            assert aborts==[True]
            return
        bridge._handle_line('%begin 10 4 0')
        if case=='overflow':
            import mobile_input as mobile
            for _ in range(mobile.MAX_PREVIEW_CAPTURE_BYTES//20000+2):bridge._handle_line('x'*20000)
            assert sum(len(x) for x in bridge._current_block)<=mobile.MAX_PREVIEW_CAPTURE_BYTES
        else:
            bridge._handle_line('literal <img src=x onerror=alert(1)>')
            bridge._handle_line('%end this is pane text, not a matching terminator')
        bridge._handle_line('%error 10 4 0' if case=='ack_error' else '%end 10 4 0')
        if case in {'overflow','ack_error'}:
            with pytest.raises(Exception):await task
        else:
            result=await task
            assert result.lines==['literal <img src=x onerror=alert(1)>','%end this is pane text, not a matching terminator']
        assert not bridge._pending_blocks and not aborts
        next_future=asyncio.get_running_loop().create_future();bridge._pending_blocks.append(next_future)
        bridge._handle_line('%begin 11 5 0');bridge._handle_line('next');bridge._handle_line('%end 11 5 0')
        assert (await next_future).lines==['next']
    asyncio.run(scenario())



def test_terminal_literal_filter_and_serialized_cap_are_separate():
    assert (BRIDGE/'mobile_input.py').is_file(),'mobile pane primitives are absent'
    mobile=importlib.import_module('mobile_input')
    text,shortened,removed=mobile.terminal_text(['\x1b[31mred\x1b[0m\x1b]0;bad\x07\u202eevil','<script>literal</script>'])
    assert text=='redevil\n<script>literal</script>' and removed and not shortened
    text,shortened,removed=mobile.terminal_text(['界'*6000]*50)
    assert len(text.encode())<=6144 and len(text.splitlines())<=40 and shortened
    with pytest.raises(mobile.InputRefused):mobile.encode_json({'text':'"'*16384})
    assert len(mobile.encode_json({'text':'"'*4096}))<=16384


def test_preview_change_discards_body_and_prepared_send_is_once(tmp_path):
    assert (BRIDGE/'mobile_input.py').is_file(),'mobile pane coordinator is absent'
    mobile=importlib.import_module('mobile_input')
    async def scenario():
        bridge=bridge_fixture(tmp_path);facts={'version':1};sent=[]
        class Resolver:
            def read(self,b,p,deadline):
                assert b is bridge and p=='%3'
                return {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation,'version':facts['version'],'height':24}
            @contextlib.contextmanager
            def admission(self,row,deadline):
                assert self.read(row['bridge'],row['pane_id'],deadline)==row['proof']
                yield row['proof']
        async def capture(*a,**kw):
            if facts.get('swap'):facts['version']+=1
            return SimpleNamespace(lines=['hello <script>literal</script>'])
        bridge.capture_mobile_preview=capture
        async def send(p,text,**kw):
            if not kw['valid']() or not kw['claim']():return 'refused'
            with kw['admission'](time.monotonic()+1):pass
            sent.append((p,text));await asyncio.sleep(0);return 'accepted'
        bridge.send_confirmed_input=send
        async def get_bridge(name):return bridge if name=='FixtureCurie' else None
        c=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True)
        scope={'contract':mobile.CONTRACT,'owner':'fixture@example.invalid','reader_epoch':'b'*32}
        cap=await c.request('capability',scope);scope['epoch']=cap['epoch']
        listed=await c.request('targets',dict(scope,name='FixtureCurie'))
        assert len(listed['targets'])==1
        choice=listed['targets'][0]['choice']
        preview=await c.request('preview',dict(scope,choice=choice))
        assert preview['text']=='hello <script>literal</script>'
        prepared=await c.request('prepare',dict(scope,choice=choice,revision=preview['target']['revision'],text='hello'))
        commit=dict(scope,intent=prepared['intent'],confirmation=prepared['confirmation'])
        a,b=await asyncio.gather(c.request('commit',commit),c.request('commit',commit))
        assert a['state']=='accepted' and b['state'] in {'pending','accepted'} and sent==[('%3','hello')]
        assert c.intents[prepared['intent']]['text'] is None
        facts['swap']=True
        with pytest.raises(mobile.InputRefused):await c.request('preview',dict(scope,choice=choice))
        with pytest.raises(mobile.InputRefused):await c.request('preview',dict(scope,choice=choice,reader_epoch='c'*32))
        c.close()
    asyncio.run(scenario())



@pytest.mark.parametrize('other',[False,True,'multiple'])
def test_mobile_question_uses_verified_preview_and_confirmed_answer(tmp_path,other):
    import mobile_input as mobile
    from test_reader_approval import hermes_question

    async def scenario():
        bridge=bridge_fixture(tmp_path)
        proof={'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation,'height':24}
        class Resolver:
            def read(self,b,p,deadline):
                assert b is bridge and p=='%3'
                return proof

        token='q'*32
        question=dict(state='ready',kind='question',harness='hermes',token=token,mode='choice',
            body='Which report?',choices=[dict(id=1,label='Summary'),dict(id=2,label='Other',other=True)],draft_empty=True,multiple=False)
        if other=='multiple':
            question.update(multiple=True,choices=[dict(id=1,label='Summary',checked=False),
                dict(id=2,label='Detailed',checked=False),dict(id=3,label='Other',other=True,checked=False)])
        calls=[]
        class Approval:
            async def inspect(self,pane,owner):
                calls.append(('inspect',owner))
                return question
            async def answer(self,pane,owner,provided,choice,operation,*,text,check,claim,valid):
                assert pane=='%3' and owner is calls[0][1] and provided==token and await check()
                assert claim() and valid()
                calls.append((choice,text))
                return {'state':'sent'}

        async def capture(*args,**kwargs):return SimpleNamespace(lines=hermes_question().splitlines())
        async def get_bridge(name):return bridge if name=='FixtureCurie' else None
        async def wrong_route(*args,**kwargs):pytest.fail('question passed to the ordinary composer')
        bridge.capture_mobile_preview=capture
        bridge.send_confirmed_input=wrong_route
        coordinator=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True,approval_for=lambda _:Approval())
        scope={'contract':mobile.CONTRACT,'owner':'fixture@example.invalid','reader_epoch':'b'*32}
        scope['epoch']=(await coordinator.request('capability',scope))['epoch']
        target=(await coordinator.request('targets',dict(scope,name='FixtureCurie')))['targets'][0]
        preview=await coordinator.request('preview',dict(scope,choice=target['choice']))
        assert preview['question']['body']=='Which report?'
        args=dict(scope,choice=target['choice'],revision=preview['target']['revision'],
                  text='Summary · Detailed' if other=='multiple' else 'Custom answer' if other else 'Summary')
        with pytest.raises(mobile.InputRefused):
            await coordinator.request('prepare',args)
        selected=[1,2] if other=='multiple' else 2 if other else 1
        prepared=await coordinator.request('prepare',dict(args,question={'token':token,'choice':selected}))
        commit=dict(scope,intent=prepared['intent'],confirmation=prepared['confirmation'])
        assert (await coordinator.request('commit',commit))['state']=='accepted'
        assert (await coordinator.request('commit',commit))['state']=='accepted'
        assert calls[1:]==[(selected,'Custom answer' if other is True else None)]
        coordinator.close()
    asyncio.run(scenario())



@contextlib.asynccontextmanager
async def phone_approval_http(coordinator):
    from aiohttp import ClientSession, web
    from mobile_input import CONTRACT, install_routes
    app = web.Application()
    install_routes(app, coordinator)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, '127.0.0.1', 0)
    await site.start()
    origin = f'http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}'
    headers = {'Origin': origin, 'Content-Type': 'application/json',
               'X-ORRERY-Mobile-Contract': CONTRACT}
    try:
        async with ClientSession() as client:
            async def request(operation, payload, *, status=200):
                async with client.post(f'{origin}/_mobile/terminal/{operation}',
                                       json=payload, headers=headers) as response:
                    reply = await response.json()
                    assert response.status == status, reply
                    return reply
            yield request
    finally:
        await runner.cleanup()


@pytest.mark.parametrize('kind,selected,keys,case', [
    ('command', 1, ['y'], 'confirmed'),
    ('command', 2, ['p'], 'confirmed'),
    ('command', 3, ['Escape'], 'confirmed'),
    ('mcp', 1, ['Enter'], 'confirmed'),
    ('mcp', 2, ['Down', 'Enter'], 'confirmed'),
    ('mcp', 3, ['Down', 'Down', 'Enter'], 'confirmed'),
    ('mcp', 4, ['Down', 'Down', 'Down', 'Enter'], 'confirmed'),
    *((kind, 1, [], case) for kind in ('command', 'mcp')
      for case in ('stale_card', 'changed_after_prepare', 'terminal_only')),
])
def test_mobile_codex_approval_reuses_the_desktop_coordinator(tmp_path, kind, selected, keys, case):
    import mobile_input as mobile
    from reader_approval import ApprovalCoordinator
    from test_reader_approval import COMMAND, MCP

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        screen = COMMAND if kind == 'command' else MCP
        changed = (screen.replace('Read a generated fixture', 'Read a different fixture')
                   if kind == 'command' else screen.replace('message_id: 9', 'message_id: 10'))
        if case == 'terminal_only':
            screen = (screen.replace('/bin/bash ~/fixture/run.sh', '/bin/bash /fixture/' + 'a' * 401)
                      if kind == 'command' else screen.replace('message_id: 9', 'token: "fixture-private-value"'))
        pane = '%3'
        proof = dict(session='FixtureCurie', pane_id=pane, incarnation=bridge._incarnation, height=24)
        writes = []

        class Resolver:
            def read(self, candidate, pane_id, deadline):
                assert candidate is bridge and pane_id == pane
                return proof

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=screen.splitlines())

        async def capture_approval(pane_id, *, styled=False):
            assert pane_id == pane
            return dict(text=screen, command='codex', identity=proof)

        async def write_approval(pane_id, batch, *, proof=None, authorize=None):
            assert pane_id == pane
            if authorize is not None:
                assert authorize()
            writes.append(batch)

        async def wrong_route(*args, **kwargs):
            pytest.fail('approval reached the ordinary composer')

        async def get_bridge(name):
            return bridge if name == 'FixtureCurie' else None

        bridge.capture_mobile_preview = capture
        bridge.approval_capture_locked = capture_approval
        bridge.approval_keys_locked = write_approval
        bridge.send_confirmed_input = wrong_route
        approval = ApprovalCoordinator(bridge)
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True, approval_for=lambda _: approval)
        async with phone_approval_http(coordinator) as request:
            scope = dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='b' * 32)
            scope['epoch'] = (await request('capability', scope))['epoch']
            target = (await request('targets', dict(scope, name='FixtureCurie')))['targets'][0]
            preview_request = dict(scope, choice=target['choice'])
            preview = await request('preview', preview_request)
            card = preview['approval']
            assert 'question' not in preview
            if case == 'terminal_only':
                assert card['state'] == 'terminal'
                assert 'choices' not in card and 'token' not in card
                assert 'fixture-private-value' not in json.dumps(preview)
                assert not writes
                return

            assert card['state'] == 'ready' and card['default'] == 1
            assert set(card) == {'state', 'title', 'body', 'reason', 'token', 'choices', 'selected', 'default'}
            body_lines = screen.splitlines()[:4] if kind == 'command' else screen.splitlines()[1:3]
            assert card['body'] == '\n'.join(body_lines)
            from reader_approval import COMMAND_CHOICES, MCP_CHOICES
            choice_labels = list(COMMAND_CHOICES if kind == 'command' else MCP_CHOICES)
            if kind == 'command':
                choice_labels[1] = screen.splitlines()[5].strip()[3:]
            assert [choice['label'] for choice in card['choices']] == choice_labels
            assert preview['target']['name'] == 'FixtureCurie'
            assert preview['target']['pane_label'] == 'Window 0 · pane 0'
            label = choice_labels[selected - 1]
            review = dict(preview_request, revision=preview['target']['revision'], text=label)
            assert await request('prepare', review, status=403) == {'error': 'input_unavailable'}
            review['question'] = dict(token=card['token'], choice=selected)
            assert not writes
            if case == 'stale_card':
                screen = changed
                newer = await request('preview', preview_request)
                assert newer['approval']['token'] != card['token']
                assert await request('prepare', review, status=403) == {'error': 'input_unavailable'}
                assert not writes
                return

            wrong_label = dict(review, text='a choice from another card')
            assert await request('prepare', wrong_label, status=403) == {'error': 'input_unavailable'}
            prepared = await request('prepare', review)
            assert prepared['state'] == 'prepared' and prepared['text'] == label
            assert not writes
            confirm = dict(scope, intent=prepared['intent'], confirmation=prepared['confirmation'])
            if case == 'changed_after_prepare':
                screen = changed
                outcome = 'refused'
            else:
                outcome = 'accepted'
            assert (await request('commit', confirm))['state'] == outcome
            assert (await request('commit', confirm))['state'] == outcome
            assert writes == ([keys] if outcome == 'accepted' else [])
    asyncio.run(scenario())



def test_alternating_agent_catalogs_preserve_both_pane_inputs_and_images(tmp_path):
    pytest.importorskip('PIL')
    import mobile_input as mobile
    from test_mobile_image import picture

    async def scenario():
        names=('FixtureCurie','FixtureNoether')
        roots={name:tmp_path/name for name in names}
        bridges={}
        sent=[]
        now=100.0

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=['fixture output'])

        def sender(name):
            async def send(pane,text,**options):
                assert pane=='%3' and options['valid']() and options['claim']()
                with options['admission'](time.monotonic()+1):
                    sent.append((name,text))
                return 'accepted'
            return send

        for name,root in roots.items():
            root.mkdir()
            bridge=bridge_fixture(root,name)
            bridge.capture_mobile_preview=capture
            bridge.send_confirmed_input=sender(name)
            bridges[name]=bridge

        class Resolver:
            def read(self,bridge,pane,deadline):
                return dict(session=bridge.config.session,pane_id=pane,incarnation=bridge._incarnation,height=24)

            @contextlib.contextmanager
            def admission(self,row,deadline):
                yield self.read(row['bridge'],row['pane_id'],deadline)

        async def get_bridge(name):
            return bridges.get(name)

        async def image_workspace(row):
            return roots[row['name']]

        coordinator=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True,clock=lambda:now,image_workspace=image_workspace)
        scope=dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='a'*32,epoch=coordinator.epoch)

        async def select(name):
            catalog=await coordinator.request('targets',dict(scope,name=name))
            return catalog['targets'][0]['choice']

        async def preview(choice):
            return (await coordinator.request('preview',dict(scope,choice=choice)))['target']

        try:
            old_first=await select(names[0])
            await preview(old_first)
            second=await select(names[1])
            await preview(second)
            first=await select(names[0])
            old_first_target=await preview(old_first)
            second_target=await preview(second)
            first_target=await preview(first)
            renewed_second_target=await preview(await select(names[1]))
            assert await preview(second)==second_target
            drafts=[]
            for target in (old_first_target,second_target,first_target,renewed_second_target):
                verified=dict(scope,choice=target['choice'],revision=target['revision'])
                image=await coordinator.request('image',dict(verified,image=picture()))
                assert Path(image['path']).parent==roots[target['name']]/'.orrery-input-images'
                assert Path(image['path']).is_file()
                assert not sent
                text=f"Review [image: '{image['path']}']"
                prepared=await coordinator.request('prepare',dict(verified,text=text))
                drafts.append((target['name'],text,prepared))
            for name,text,prepared in drafts:
                commit=dict(scope,intent=prepared['intent'],confirmation=prepared['confirmation'])
                assert (await coordinator.request('commit',commit))['state']=='accepted'
                assert (await coordinator.request('commit',commit))['state']=='accepted'
            assert sent==[(name,text) for name,text,_ in drafts]
            now+=31
            for choice in (old_first,second,first,renewed_second_target['choice']):
                with pytest.raises(mobile.InputRefused,match='input_choice_unavailable'):
                    await preview(choice)
            assert not coordinator.choices
        finally:
            coordinator.close()

    asyncio.run(scenario())



make_bridge=bridge_fixture

def composer_replies(bridge, monkeypatch, *, pane='%3', preview='', working=()):
    """Respond to control requests with an empty, pasted, or submitted editor."""
    import pane_submission as submission
    from control_server import CommandResult

    monkeypatch.setattr(submission, 'try_lock', lambda view: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    draft = ''
    staged = ''

    def reply(data, *, ok=True):
        nonlocal draft, staged, working
        args = shlex.split(data.decode())
        verb = args[0]
        lines = []
        if ok and verb == 'display-message':
            lines = [f'/private/fixture/tmux.sock\t42\t{pane}\t43\t{len(working)}\t0\t{2 + len(draft)}\t1\tcodex']
        elif ok and verb == 'capture-pane':
            lines = ([*working,
                      f'› {draft}', '', 'gpt-fixture default · Context 100% left']
                     if '-e' in args else [preview])
        elif ok and verb == 'load-buffer':
            staged = Path(args[-1]).read_text()
        elif ok and verb == 'paste-buffer':
            draft = staged
        elif ok and verb == 'send-keys' and args[-1] == 'C-m':
            draft = ''
        elif ok and verb == 'send-keys' and args[-1] == 'Escape':
            working = ()
        future = bridge._pending_blocks.popleft()
        if future is not None:
            bridge._bounded_blocks.pop(future, None)
            future.set_result(CommandResult(ok, lines))
    return reply


@pytest.mark.parametrize('case',['accepted','replaced','cancelled','expired','claim_lost','partial','ack_timeout','ack_error'])
def test_confirmed_mobile_submit_holds_admission_only_through_effect_write(tmp_path,monkeypatch,case):
    async def scenario():
        bridge=make_bridge(tmp_path)
        reply=composer_replies(bridge,monkeypatch)
        writes=[]; effects=[]; claimed=[]; held=threading.Event(); valid=[True]; aborted=[]
        paste_written=asyncio.Event()
        @contextlib.contextmanager
        def admission(deadline):
            if case=='replaced':raise RuntimeError('replaced')
            held.set()
            try:
                yield {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation}
            finally:held.clear()
        async def writer(payload, *, before_first=None):
            if before_first is not None:
                before_first()
            writes.append(payload)
            verb=shlex.split(payload.decode())[0]
            if verb in {'paste-buffer','send-keys'}:
                assert held.is_set()
                effects.append(payload)
            if verb=='paste-buffer':
                paste_written.set()
                if case=='partial':raise OSError('synthetic partial stream')
                if case in {'accepted','ack_timeout','ack_error'}:return
            reply(payload)
        bridge._write_master=writer
        def abort():
            aborted.append(True)
            bridge.master_fd=None
            bridge._pending_blocks.clear()
        bridge._abort_mobile_stream=abort
        def claim():
            claimed.append(True)
            return case!='claim_lost'
        if case=='cancelled':valid[0]=False
        deadline=time.monotonic()+(-.1 if case=='expired' else .2 if case=='ack_timeout' else 2)
        task=asyncio.create_task(bridge.send_confirmed_input('%3','hello',admission=admission,
            valid=lambda:valid[0],claim=claim,deadline=deadline))
        try:
            if case in {'accepted','ack_error'}:
                await asyncio.wait_for(paste_written.wait(),1)
                for _ in range(100):
                    if not held.is_set():break
                    await asyncio.sleep(.001)
                assert not held.is_set() and not task.done() and bridge._write_lock.locked()
                reply(effects[0],ok=case=='accepted')
            outcome=await task
            assert outcome==('accepted' if case=='accepted' else 'unknown' if case in {'partial','ack_timeout','ack_error'} else 'refused')
            assert not held.is_set() and not bridge._write_lock.locked()
            if case in {'replaced','cancelled','expired'}:assert writes==[]
            if case in {'replaced','cancelled','expired','claim_lost'}:assert effects==[]
            else:assert len(claimed)==1 and effects[0].startswith(b'paste-buffer')
            if case=='accepted':
                assert len(effects)==2 and shlex.split(effects[-1].decode())[-1]=='C-m'
                first=writes.index(effects[0])
                last=writes.index(effects[-1])
                assert any(frame.startswith(b'capture-pane') for frame in writes[first+1:last])
            if case in {'partial','ack_timeout'}:assert aborted==[True] and len(effects)==1
        finally:
            if not task.done():task.cancel();await task
    asyncio.run(scenario())



def test_cancel_while_proof_worker_waits_never_dispatches_later(tmp_path):
    async def scenario():
        bridge=make_bridge(tmp_path)
        assert hasattr(bridge,'send_confirmed_input'), 'finite confirmed-input batch is absent'
        ready=threading.Event(); release=threading.Event(); closed=threading.Event(); writes=[]
        @contextlib.contextmanager
        def admission(deadline):
            ready.set(); release.wait(1)
            try: yield {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation}
            finally: closed.set()
        async def writer(payload): writes.append(payload)
        bridge._write_master=writer
        task=asyncio.create_task(bridge.send_confirmed_input('%3','hello',admission=admission,
            valid=lambda:True,claim=lambda:True,deadline=time.monotonic()+2))
        while not ready.is_set(): await asyncio.sleep(.001)
        task.cancel(); release.set()
        assert await task=='refused'
        assert closed.is_set() and writes==[] and not bridge._write_lock.locked()
    asyncio.run(scenario())


@pytest.mark.parametrize('case',['valid','origin_missing','origin_other','origin_duplicate','host_other',
    'contract_missing','method_override','duplicate_field','wrong_method','encoded_path'])
def test_finite_loopback_http_adapter_refuses_before_coordinator(case):
    import json
    import mobile_input as mobile
    from aiohttp import ClientSession,web
    from yarl import URL
    assert hasattr(mobile,'install_routes'), 'finite loopback HTTP adapter is absent'
    async def scenario():
        calls=[]
        class Coordinator:
            async def request(self,operation,payload):
                calls.append((operation,payload))
                return dict(contract=mobile.CONTRACT,enabled=False)
        app=web.Application(); mobile.install_routes(app,Coordinator())
        runner=web.AppRunner(app,access_log=None); await runner.setup()
        site=web.TCPSite(runner,'127.0.0.1',0); await site.start()
        port=site._server.sockets[0].getsockname()[1]
        try:
            headers=[('Origin',f'http://127.0.0.1:{port}'),('X-ORRERY-Mobile-Contract',mobile.CONTRACT),
                     ('Content-Type','application/json')]
            if case=='origin_missing': headers=[h for h in headers if h[0]!='Origin']
            elif case=='origin_other': headers[0]=('Origin','https://other.example.invalid')
            elif case=='origin_duplicate': headers.append(headers[0])
            elif case=='host_other': headers.append(('Host','other.example.invalid'))
            elif case=='contract_missing': headers=[h for h in headers if h[0]!='X-ORRERY-Mobile-Contract']
            elif case=='method_override': headers.append(('X-HTTP-Method-Override','POST'))
            body=json.dumps({'contract':mobile.CONTRACT,'owner':'fixture@example.invalid','reader_epoch':'a'*32}).encode()
            if case=='duplicate_field': body=b'{"contract":"a","contract":"b"}'
            path='/_mobile/terminal/capability' if case!='encoded_path' else '/_mobile/terminal/%63apability'
            async with ClientSession() as client:
                async with client.request('GET' if case=='wrong_method' else 'POST',URL(f'http://127.0.0.1:{port}'+path,encoded=True),
                                          data=body,headers=headers) as response:
                    assert response.status==(200 if case=='valid' else 400 if case=='duplicate_field' else 403)
                    assert response.headers['Cache-Control']=='no-store'
                    await response.read()
            assert len(calls)==(1 if case=='valid' else 0)
        finally: await runner.cleanup()
    asyncio.run(scenario())


@pytest.mark.parametrize('text',['\r','a\nb','a\tb','a\x00b','a\x1bb','a\x85b','a\u2028b','a\u202eb','x'*4097,'é'*2049,'\ud800'])
def test_invalid_text_has_no_repair_or_truncation(text):
    import mobile_input as mobile
    with pytest.raises(mobile.InputRefused): mobile.validate_text(text)

def test_exact_utf8_and_escaped_envelope_limits_are_distinct():
    import json
    import mobile_input as mobile
    text='é'*2048
    assert mobile.validate_text(text)==text.encode('utf-8')
    data=json.dumps(dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='a'*32,
        epoch='b'*32,name='FixtureCurie',revision='c'*64,text=text)).encode()
    assert 4096<len(data)<=mobile.MAX_JSON_BYTES
    assert mobile.decode_json(data)['text']==text

@pytest.mark.parametrize('failure',['cancel','write_error','deadline','zero_write'])
def test_partial_real_control_sink_is_quarantined_without_compensation(tmp_path,monkeypatch,failure):
    async def scenario():
        bridge=make_bridge(tmp_path);read_fd,write_fd=os.pipe();bridge.master_fd=write_fd
        reply=composer_replies(bridge,monkeypatch)
        closed=[];bridge._schedule_closed=lambda:closed.append(True)
        held=threading.Event();observed=[]
        @contextlib.contextmanager
        def admission(deadline):
            held.set()
            try:yield {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation}
            finally:held.clear()
        original=bridge._write_master
        if failure=='zero_write':
            real_write=os.write
            def zero(fd,data):return 0 if fd==write_fd else real_write(fd,data)
            monkeypatch.setattr(os,'write',zero)

        async def writer(data):
            if not data.startswith(b'paste-buffer'):
                reply(data)
                return
            assert held.is_set()
            observed.append(data)
            await original(data[:12])
            if failure=='cancel':raise asyncio.CancelledError
            if failure=='write_error':raise OSError('fixture-write-error')
            await asyncio.sleep(1)
        bridge._write_master=writer
        try:
            outcome=await bridge.send_confirmed_input('%3','hello',admission=admission,
                valid=lambda:True,claim=lambda:True,deadline=time.monotonic()+.2)
            assert outcome=='unknown' and not held.is_set() and not bridge._write_lock.locked()
            assert bridge.master_fd is None and closed==[True] and not bridge._pending_blocks
            assert os.read(read_fd,4096)==(b'' if failure=='zero_write' else observed[0][:12])
            with pytest.raises(OSError):os.fstat(write_fd)
        finally:
            os.close(read_fd)
            if bridge.master_fd is not None:os.close(bridge.master_fd)
    asyncio.run(scenario())



@pytest.mark.parametrize('reason',['cancelled','target_changed','draft_changed'])
def test_mobile_paste_does_not_enter_after_confirmation_is_lost(tmp_path,monkeypatch,reason):
    async def scenario():
        from control_server import CommandResult

        bridge=make_bridge(tmp_path);writes=[];valid=[True];changed=False
        reply=composer_replies(bridge,monkeypatch)
        @contextlib.contextmanager
        def admission(deadline):
            if changed and reason=='target_changed':raise RuntimeError('replaced')
            yield {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation}
        async def writer(data):
            nonlocal changed
            writes.append(data)
            if changed and reason=='draft_changed' and data.startswith(b'capture-pane'):
                future=bridge._pending_blocks.popleft()
                bridge._bounded_blocks.pop(future)
                future.set_result(CommandResult(True,['› someone else typed here']))
                return
            reply(data)
            if data.startswith(b'paste-buffer'):
                changed=True
                if reason=='cancelled':valid[0]=False
        bridge._write_master=writer
        assert await bridge.send_confirmed_input('%3','hello',admission=admission,
            valid=lambda:valid[0],claim=lambda:True,deadline=time.monotonic()+.5)=='unknown'
        assert changed and not any(data.startswith(b'send-keys') for data in writes)
        assert not bridge._pending_blocks and bridge.master_fd==99 and not bridge._write_lock.locked()
    asyncio.run(scenario())



@pytest.mark.parametrize('reason',['cancel','disable','expire'])
def test_input_invalidated_while_pc_owns_write_lock_never_reaches_admission(tmp_path,reason):
    async def scenario():
        bridge=make_bridge(tmp_path);writes=[];proof_calls=[];valid=[True]
        @contextlib.contextmanager
        def admission(deadline):
            proof_calls.append(True)
            yield {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation}
        async def writer(data):writes.append(data)
        bridge._write_master=writer
        await bridge._write_lock.acquire()  # An existing PC intent owns it.
        task=asyncio.create_task(bridge.send_confirmed_input('%3','hello',admission=admission,
            valid=lambda:valid[0],claim=lambda:True,deadline=time.monotonic()+(.03 if reason=='expire' else 1)))
        await asyncio.sleep(0)
        if reason=='cancel':task.cancel()
        elif reason=='disable':valid[0]=False
        if reason=='expire':await asyncio.sleep(.05)
        bridge._write_lock.release()
        assert await task=='refused'
        assert writes==proof_calls==[] and not bridge._write_lock.locked()
    asyncio.run(scenario())


def test_pc_input_cannot_interleave_between_mobile_paste_and_enter(tmp_path,monkeypatch):
    import control_server
    async def scenario():
        bridge=make_bridge(tmp_path);writes=[];pc_task=[];held=threading.Event()
        reply=composer_replies(bridge,monkeypatch)
        @contextlib.contextmanager
        def admission(deadline):
            held.set()
            try:yield {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation}
            finally:held.clear()
        monkeypatch.setattr(control_server,'admit_command',lambda *args,**kwargs:None)
        async def writer(data, *, before_first=None):
            if before_first is not None:
                before_first()
            if data.startswith(b'paste-buffer'):
                assert held.is_set()
                writes.append('paste')
                pc_task.append(asyncio.create_task(bridge.send_input('%3','PC')))
            elif data.endswith(b'C-m\n'):
                assert held.is_set()
                writes.append('Enter')
            elif b'50 43' in data:
                assert not held.is_set()
                writes.append('PC')
            reply(data)
        bridge._write_master=writer
        assert await bridge.send_confirmed_input('%3','mobile',admission=admission,
            valid=lambda:True,claim=lambda:True,deadline=time.monotonic()+2)=='accepted'
        await pc_task[0]
        assert writes==['paste','Enter','PC']
        assert not bridge._pending_blocks and not bridge._write_lock.locked()
    asyncio.run(scenario())



@pytest.mark.parametrize('case',['valid','helper_missing','wrong_uid','process_unknown','boot_changed','socket_changed','global','session_changed','bridge_changed'])
def test_real_shared_pane_selector_and_kernel_identity_fail_closed(tmp_path,case):
    import runpy
    import mobile_input as mobile
    from test_runtime_target import telemetry_root
    telemetry=telemetry_root()
    shared=runpy.run_path(str(telemetry/'bin/lib/runtime_tmux.py'))
    bridge=bridge_fixture(tmp_path);calls=[];observed={}
    class Transport:
        path=tmp_path/'fixture.sock'
        def public(self):return {'transport':'legacy-default','socket_path':str(self.path),'argv':['fixture-tmux','-S',str(self.path)],'server_pid':44}
        def command(self,*args,**kwargs):
            calls.append(args)
            assert args[:4]==('display-message','-p','-t','%3')
            if case=='bridge_changed' and len(calls)==3:bridge._incarnation='changed'
            session='WrongSession' if case=='session_changed' else 'FixtureCurie'
            return SimpleNamespace(returncode=0,stdout=f'$2\t{session}\t%3\t55\n')
    transport=Transport();original=shared['legacy_admission']
    def admitted(*args,**kwargs):
        # Exercise the real exclusive-selector contract and membership re-read.
        assert kwargs.get('session') is None and kwargs.get('pane')=='%3'
        def global_proofs(*a,**kw):
            if case=='global':raise shared['TargetError']('GLOBAL_TARGET_OWNERSHIP_UNKNOWN')
            return []
        return original(*args,**kwargs,api={'process_start':lambda *a,**kw:'fixture-start'},proof_reader=global_proofs)
    socket_checks=[]
    def socket_identity(path):
        socket_checks.append(path)
        return (1,2+int(case=='socket_changed' and len(socket_checks)>1),os.getuid())
    shared['legacy_admission']=admitted;shared['validate_socket']=socket_identity
    boundary=SimpleNamespace(shared=None if case=='helper_missing' else shared,transport=transport,home=tmp_path,pin=transport.public())
    class Observer:
        def process(self,pid):
            observed[pid]=observed.get(pid,0)+1
            if case=='process_unknown':return None
            return {'pid':pid,'ppid':1,'uid':os.getuid()+int(case=='wrong_uid'),'comm':'fixture',
                    'birth':'fixture:boot:'+str(observed[pid] if case=='boot_changed' else 1)}
    resolver=mobile.PaneResolver(boundary,Observer())
    if case=='valid':
        proof=resolver.read(bridge,'%3',time.monotonic()+1)
        assert proof['pane_id']=='%3' and proof['session_id']=='$2' and proof['height']==24
        assert len(calls)==4 and observed=={44:2,55:2}
    else:
        with pytest.raises(Exception):resolver.read(bridge,'%3',time.monotonic()+1)
        if case=='helper_missing':assert not calls and not observed


def test_bounded_parser_drops_one_overlong_line_before_newline_without_moving_ack(tmp_path,monkeypatch):
    async def scenario():
        bridge=bridge_fixture(tmp_path);future=asyncio.get_running_loop().create_future()
        bridge._pending_blocks.append(future);bridge._bounded_blocks[future]=65536
        chunks=deque([b'%begin 1 2 0\n']+[b'x'*8192]*10+[b'\n%end 1 2 0\n'])
        def read(fd,amount):
            if chunks:return chunks.popleft()
            raise BlockingIOError
        monkeypatch.setattr(os,'read',read)
        bridge._read_ready()
        assert not future.done()
        bridge._read_ready()
        result=await asyncio.wait_for(future, timeout=1)
        assert result.ok and result.overflow and result.lines==[]
        assert bridge._buffer==b'' and not bridge._pending_blocks and not bridge._bounded_blocks
    asyncio.run(scenario())



@pytest.mark.parametrize('case',['cancel','expiry','wrong_scope','wrong_confirmation','disable','revision','rate','capacity','retention'])
def test_pane_confirmation_boundaries_and_memory_limits(tmp_path,case):
    import mobile_input as mobile
    async def scenario():
        bridge=bridge_fixture(tmp_path);clock=[100.0];sent=[]
        class Resolver:
            def read(self,b,p,deadline):return {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation,'height':24}
            @contextlib.contextmanager
            def admission(self,row,deadline):yield self.read(bridge,'%3',deadline)
        async def capture(*args,**kw):return SimpleNamespace(lines=['fixture only'])
        bridge.capture_mobile_preview=capture
        async def send(p,text,**kw):
            if not kw['valid']() or not kw['claim']():return 'refused'
            sent.append(text);return 'accepted'
        bridge.send_confirmed_input=send
        async def get_bridge(name):return bridge
        coordinator=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True,clock=lambda:clock[0])
        base=dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='b'*32,epoch=coordinator.epoch)
        listed=await coordinator.request('targets',dict(base,name='FixtureCurie'));choice=listed['targets'][0]['choice']
        preview=await coordinator.request('preview',dict(base,choice=choice))
        async def prepare():return await coordinator.request('prepare',dict(base,choice=choice,revision=preview['target']['revision'],text='hello'))
        async def commit(row,**overrides):return await coordinator.request('commit',dict(base,intent=row['intent'],confirmation=row['confirmation'],**overrides))
        try:
            if case=='rate':
                outcomes=[(await commit(await prepare()))['state'] for _ in range(7)]
                assert outcomes==['accepted']*6+['refused'] and len(sent)==6
                return
            if case=='capacity':
                rows=[await prepare() for _ in range(16)]
                with pytest.raises(mobile.InputRefused):await prepare()
                coordinator.close()
                assert all(r['text'] is None and r['descriptor'] is None for r in coordinator.intents.values())
                return
            if case=='revision':
                with pytest.raises(mobile.InputRefused):await coordinator.request('prepare',dict(base,choice=choice,revision='f'*64,text='hello'))
                return
            row=await prepare()
            if case=='cancel':await coordinator.request('cancel',dict(base,intent=row['intent']))
            elif case=='expiry':clock[0]+=31
            elif case=='disable':coordinator.enabled=False
            elif case=='wrong_scope':
                with pytest.raises(mobile.InputRefused):await commit(row,reader_epoch='c'*32)
                assert not sent;return
            elif case=='wrong_confirmation':
                value=dict(base,intent=row['intent'],confirmation='c'*64)
                with pytest.raises(mobile.InputRefused):await coordinator.request('commit',value)
                assert not sent;return
            if case=='retention':
                assert (await commit(row))['state']=='accepted';clock[0]+=601
                await coordinator.request('capability',{k:v for k,v in base.items() if k!='epoch'})
                assert not coordinator.intents and not coordinator.choices and not coordinator.rates
                return
            assert (await commit(row))['state']=={'cancel':'cancelled','expiry':'expired','disable':'refused'}[case]
            assert not sent and coordinator.intents[row['intent']]['text'] is None
        finally:coordinator.close()
    asyncio.run(scenario())



def test_unterminated_capture_quarantines_private_stream_and_rejects_next_command(tmp_path,monkeypatch):
    import control_server
    async def scenario():
        bridge=bridge_fixture(tmp_path);read_fd,write_fd=os.pipe();bridge.master_fd=write_fd;closed=[]
        bridge._schedule_closed=lambda:closed.append(True)
        monkeypatch.setattr(control_server,'admit_command',lambda *a,**kw:None)
        try:
            with pytest.raises(Exception):await bridge.capture_mobile_preview('%3',24,deadline=time.monotonic()+.04)
            assert closed==[True] and bridge.master_fd is None and not bridge._pending_blocks and not bridge._bounded_blocks
            data=os.read(read_fd,4096);assert b'capture-pane' in data
            with pytest.raises(RuntimeError):await bridge.send_command(['display-message','-p','literal'])
            assert os.read(read_fd,4096)==b''
        finally:
            os.close(read_fd)
            if bridge.master_fd is not None:os.close(bridge.master_fd)
    asyncio.run(scenario())



@pytest.mark.parametrize('source,expected',[('hello\x1b]secret\x1bXhidden\x07world','helloworld'),('hello\x1b]unterminated\nprivate','hello'),('a\x1b(0b','ab'),('a\x9b31mb\x9b0mc','abc'),('a\x90hidden\x9cb','ab')])
def test_preview_strips_complete_and_unterminated_controls(source,expected):
    import mobile_input as mobile
    text,truncated,removed=mobile.terminal_text([source])
    assert text==expected and removed and not truncated


@pytest.mark.parametrize('case',['valid','sysctl_refused','short_uuid','bad_uuid','short_proc','wrong_pid','bad_usec','stopped'])
def test_kernel_birth_abi_with_injected_native_calls_only(monkeypatch,case):
    import ctypes as c
    import mobile_input as mobile
    calls=[];boot=b'12345678-1234-1234-1234-123456789abc'
    class Function:
        def __init__(self,fn):self.fn=fn;self.argtypes=None;self.restype=None
        def __call__(self,*args):return self.fn(*args)
    def sysctl(name,buffer,size,old,new):
        calls.append('sysctl');assert name==b'kern.bootsessionuuid'
        if case=='sysctl_refused':return -1
        value=b'not-a-uuid' if case=='bad_uuid' else boot
        c.memmove(buffer,value+b'\0',len(value)+1);size._obj.value=36 if case=='short_uuid' else 37;return 0
    def proc(pid,flavor,arg,buffer,size):
        calls.append('proc');info=buffer._obj
        assert flavor==3 and arg==0 and size==136 and type(info).sec.offset==120 and type(info).usec.offset==128
        info.pid=pid+int(case=='wrong_pid');info.ppid=1;info.uid=os.getuid();info.status=4 if case=='stopped' else 2
        info.sec=123;info.usec=1000000 if case=='bad_usec' else 456;info.comm=b'fixture'
        return size-1 if case=='short_proc' else size
    system=SimpleNamespace(sysctlbyname=Function(sysctl));library=SimpleNamespace(proc_pidinfo=Function(proc))
    def load(path,**kwargs):
        assert kwargs=={'use_errno':True}
        if path=='/usr/lib/libSystem.B.dylib':return system
        assert path=='/usr/lib/libproc.dylib';return library
    monkeypatch.setattr(c,'CDLL',load)
    monkeypatch.setattr(mobile.sys,'platform','darwin')
    result=mobile.OSObserver().process(9876)
    if case=='valid':
        assert result['pid']==9876 and result['birth']=='darwin:'+boot.decode()+':123:456'
        assert system.sysctlbyname.restype is c.c_int and library.proc_pidinfo.restype is c.c_int
    else:assert result is None
    if case in {'sysctl_refused','short_uuid','bad_uuid'}:assert calls==['sysctl']


@pytest.mark.parametrize('case',[
    'pidpath_ok',
    'pidpath_ok_bad_utf8_name',
    'enoent_default',
    'enoent_unlinked_agy',
    'enoent_unlinked_agy_empty_name',
    'enoent_unlinked_agy_bad_name',
    'enoent_unlinked_agy_bad_utf8_name',
    'enoent_unlinked_non_agy',
    'eperm',
    'esrch',
    'no_errno',
])
def test_darwin_terminal_executable_handles_enoent_and_fails_closed(monkeypatch,case):
    import ctypes as c
    import errno
    import mobile_input as mobile

    boot=b'12345678-1234-1234-1234-123456789abc'
    calls=[]
    allow_unlinked=case!='enoent_default'
    comm=b'vim' if case=='enoent_unlinked_non_agy' else b'agy'
    name=(b'\xe3\x81' if case in {'pidpath_ok_bad_utf8_name','enoent_unlinked_agy_bad_utf8_name'}
          else b'' if case=='enoent_unlinked_agy_empty_name'
          else b'vim' if case in {'enoent_unlinked_agy_bad_name','enoent_unlinked_non_agy'}
          else b'agy')

    class Function:
        def __init__(self,fn):self.fn=fn;self.argtypes=None;self.restype=None
        def __call__(self,*args):return self.fn(*args)

    def sysctlbyname(name,buffer,size,old,new):
        assert name==b'kern.bootsessionuuid'
        c.memmove(buffer,boot+b'\0',len(boot)+1);size._obj.value=37;return 0

    def proc_pidinfo(pid,flavor,arg,buffer,size):
        info=buffer._obj
        info.pid=pid;info.ppid=1;info.uid=os.getuid();info.status=2
        info.pgid=9800;info.tdev=42;info.tpgid=9800;info.sec=123;info.usec=456
        info.comm=comm;info.name=name
        return size

    def proc_pidpath(pid,buffer,size):
        calls.append('proc_pidpath')
        if case in {'pidpath_ok','pidpath_ok_bad_utf8_name'}:
            c.memmove(buffer,b'/opt/bin/agy\0',13);return 12
        if case=='eperm':c.set_errno(errno.EPERM);return 0
        if case=='esrch':c.set_errno(errno.ESRCH);return 0
        if case=='no_errno':c.set_errno(0);return 0
        c.set_errno(errno.ENOENT);return 0

    system=SimpleNamespace(sysctlbyname=Function(sysctlbyname))
    library=SimpleNamespace(proc_pidinfo=Function(proc_pidinfo),proc_pidpath=Function(proc_pidpath))
    def load(path,**kwargs):
        assert kwargs=={'use_errno':True}
        return system if path=='/usr/lib/libSystem.B.dylib' else library

    monkeypatch.setattr(c,'CDLL',load)
    monkeypatch.setattr(mobile.sys,'platform','darwin')
    result=mobile.OSObserver().process(9876,terminal=True,allow_unlinked_agy=allow_unlinked)
    assert calls==['proc_pidpath']
    if case in {'pidpath_ok','pidpath_ok_bad_utf8_name','enoent_unlinked_agy','enoent_unlinked_agy_empty_name'}:
        expected='/opt/bin/agy' if case.startswith('pidpath_ok') else ''
        assert result is not None
        assert result['executable']==expected and 'name' not in result
        assert result['comm']=='agy'
        assert result['group']==9800 and result['tty']==42 and result['foreground']==9800
    else:
        assert result is None


def test_preview_single_inflight_and_expired_choice_never_prepares(tmp_path):
    import mobile_input as mobile
    async def scenario():
        bridge=bridge_fixture(tmp_path);entered=threading.Event();release=threading.Event();clock=[100.0]
        class Resolver:
            def read(self,b,p,deadline):
                entered.set();release.wait(1)
                return {'session':'FixtureCurie','pane_id':'%3','incarnation':bridge._incarnation,'height':24}
        async def capture(*a,**kw):return SimpleNamespace(lines=['fixture'])
        bridge.capture_mobile_preview=capture
        async def get_bridge(name):return bridge
        coordinator=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True,clock=lambda:clock[0])
        base=dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='b'*32,epoch=coordinator.epoch)
        listed=await coordinator.request('targets',dict(base,name='FixtureCurie'));choice=listed['targets'][0]['choice']
        task=asyncio.create_task(coordinator.request('preview',dict(base,choice=choice)))
        while not entered.is_set():await asyncio.sleep(.001)
        with pytest.raises(mobile.InputRefused,match='preview_busy'):await coordinator.request('preview',dict(base,choice=choice))
        clock[0]+=31;release.set()
        with pytest.raises(mobile.InputRefused):await task
        assert not coordinator.previews and not coordinator.intents
        coordinator.close()
    asyncio.run(scenario())



def test_catalog_size_is_serialized_and_no_more_than_128_handles(tmp_path):
    import mobile_input as mobile
    async def scenario():
        bridge=bridge_fixture(tmp_path);bridge.panes={f'%{i}':PaneInfo(f'%{i}','@1','$2','0',str(i),80,24,True,'Fixture','fixture') for i in range(200)}
        async def get_bridge(name):return bridge
        coordinator=mobile.InputCoordinator(None,get_bridge,enabled=True)
        base=dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='b'*32,epoch=coordinator.epoch)
        result=await coordinator.request('targets',dict(base,name='FixtureCurie'))
        assert result['truncated'] is True and 1<=len(result['targets'])<=128
        assert (await coordinator.request('targets',dict(base,name='FixtureCurie')))==result
        assert len(mobile.encode_json(result))<=16384 and len(coordinator.choices)==len(result['targets'])
        coordinator.close();assert not coordinator.choices
    asyncio.run(scenario())



@pytest.mark.parametrize('enabled',[False,True])
def test_real_create_app_routes_existing_manager_only_without_starting_recorders(tmp_path,monkeypatch,enabled):
    import json
    import orrery_backend as ob
    import mobile_input as mobile
    from aiohttp import ClientSession,web
    class Boundary:
        shared=None;transport=None;home=tmp_path
    monkeypatch.setattr(ob,'LegacyTargetBoundary',Boundary)
    async def scenario():
        bridge=bridge_fixture(tmp_path)
        app=ob.create_app(Boundary(),mobile_input_enabled=enabled)
        # Product startup would attach to tmux. This HTTP fixture intentionally
        # supplies the already-managed state and never starts those resources.
        app.cleanup_ctx.clear();app[ob.BRIDGE_MANAGER_KEY]=SimpleNamespace(states={'FixtureCurie':SimpleNamespace(bridge=bridge)})
        runner=web.AppRunner(app,access_log=None);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start();port=site._server.sockets[0].getsockname()[1]
        try:
            headers={'Origin':f'http://127.0.0.1:{port}','Content-Type':'application/json','X-ORRERY-Mobile-Contract':mobile.CONTRACT}
            payload=dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='a'*32)
            async with ClientSession() as client:
                async with client.post(f'http://127.0.0.1:{port}/_mobile/terminal/capability',data=json.dumps(payload),headers=headers) as response:
                    assert response.status==200;cap=await response.json();assert cap['enabled'] is enabled and cap['api']==31
                payload.update(epoch=cap['epoch'],name='FixtureCurie')
                async with client.post(f'http://127.0.0.1:{port}/_mobile/terminal/targets',data=json.dumps(payload),headers=headers) as response:
                    assert response.status==(200 if enabled else 403)
                    if enabled:assert (await response.json())['targets'][0]['name']=='FixtureCurie'
                payload['name']='UnknownAlias'
                async with client.post(f'http://127.0.0.1:{port}/_mobile/terminal/targets',data=json.dumps(payload),headers=headers) as response:assert response.status==403
        finally:await runner.cleanup()
    asyncio.run(scenario())



@pytest.mark.parametrize('case',['accepted','partial','current','kernel-birth','wrong-ref','disabled'])
def test_fresh_r4_real_create_app_relay_choice_and_once_ack_keep_identity(tmp_path,monkeypatch,case):
    """Actual host/ORM + HTTP relay/coordinator/batch; synthetic kernel/PTY only."""
    import orrery_backend as ob
    import mobile_input as mobile
    from aiohttp import web
    from dashboard import mobile_relay as relay
    from dashboard.mobile_input import InputClient
    import http.client
    spec=importlib.util.spec_from_file_location('cockpit_fresh_r4_fixture',BRIDGE/'tests/test_fresh_targets.py')
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    async def scenario():
        async with fixture.private_targets(tmp_path,monkeypatch) as (_,people,_,_,root,first,_,_):
            writes=[];fixture.install_synthetic_control(monkeypatch,writes)
            manager=ob.SessionBridgeManager(root,history_dir=tmp_path/'history')
            state=await manager._ensure_bridge('Alpha');bridge=state.bridge
            initial=(await asyncio.to_thread(root.resolve,'Alpha')).proof
            facts={'birth':'one'};frames=[]
            class Observer:
                def process(self,pid):return dict(pid=pid,ppid=1,uid=os.getuid(),birth=f'kernel:{pid}:'+facts['birth'])
            original=mobile.PaneResolver;resolvers=[]
            class Resolver(original):
                def __init__(self,boundary):
                    super().__init__(boundary,Observer())
                    identity=tuple(initial['route']['socket_identity'])
                    class Transport:
                        def __init__(self,path,**kwargs):self.identity=identity;self.path=path
                        def command(self,*args,**kwargs):
                            assert args==('display-message','-p','#{pid}')
                            return SimpleNamespace(returncode=0,stdout='44\n')
                    self.fresh_shared['Transport']=Transport
                    self.fresh_shared['validate_socket']=lambda path:identity
                    resolvers.append(self)
            monkeypatch.setattr(mobile,'PaneResolver',Resolver)
            reply=composer_replies(bridge,monkeypatch,pane='%2',preview='fresh selected output')
            async def writer(raw, *, before_first=None):
                if raw.startswith(b'send-keys'):
                    assert before_first is not None
                if before_first is not None:
                    before_first()
                frames.append(raw)
                if case=='partial' and raw.startswith(b'paste-buffer'):raise OSError('synthetic partial PTY')
                reply(raw)
            bridge._write_master=writer
            bridge._abort_mobile_stream=lambda:None  # Synthetic fd99 is never an OS descriptor.
            app=ob.create_app(root,mobile_input_enabled=case!='disabled')
            app.cleanup_ctx.clear();app[ob.BRIDGE_MANAGER_KEY]=manager
            runner=web.AppRunner(app,access_log=None);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start()
            port=site._server.sockets[0].getsockname()[1]
            client=InputClient(port,'fixture@example.invalid')
            server=relay.make_server(relay.Config('fixture@example.invalid','https://fixture.example.ts.net',
                input_enabled=True,phone_policy_reviewed=True),store=SimpleNamespace(),mail_store=SimpleNamespace(close=lambda:None),input_client=client,test_port=0)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            def phone(operation=None,payload=None):
                connection=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=10)
                headers={'Host':'fixture.example.ts.net','Tailscale-User-Login':'fixture@example.invalid'}
                if operation:headers.update(Origin='https://fixture.example.ts.net',**{'Content-Type':'application/json'})
                try:
                    connection.request('POST' if operation else 'GET','/view/terminal'+('/'+operation if operation else ''),
                        body=json.dumps(payload).encode() if operation else None,headers=headers)
                    response=connection.getresponse();return response.status,json.loads(response.read())
                finally:connection.close()
            try:
                status,cap=await asyncio.to_thread(phone)
                assert status==200 and (cap['api'],cap['supported'])==(34,'fresh-managed-pane')
                assert cap['enabled'] is (case!='disabled')
                ref=dict(mail_instance_id=root.instance,mail_agent_id=people[0]['agent_id'])
                selector=dict(epoch=cap['epoch'],name='Alpha',**ref)
                if case=='wrong-ref':selector['mail_agent_id']=people[1]['agent_id']
                status,listed=await asyncio.to_thread(phone,'targets',selector)
                if case in {'disabled','wrong-ref'}:
                    assert status==503 and frames==[];return
                assert status==200 and len(listed['targets'])==1
                choice=listed['targets'][0];assert all(choice[k]==v for k,v in ref.items())
                proof=await asyncio.to_thread(resolvers[0].read,bridge,'%2',time.monotonic()+3)
                assert all(proof[k]==v for k,v in ref.items())
                status,preview=await asyncio.to_thread(phone,'preview',dict(epoch=cap['epoch'],choice=choice['choice']))
                assert status==200 and preview['text']=='fresh selected output'
                assert all(preview['target'][k]==v for k,v in ref.items())
                if case=='accepted':
                    # A restarted relay gets a new reader scope. The cockpit
                    # epoch is unchanged, but its old choices are unavailable.
                    server.mobile_input=InputClient(port,'fixture@example.invalid')
                    status,reconnected=await asyncio.to_thread(phone)
                    assert status==200 and reconnected==cap
                    old=choice['choice']
                    status,_=await asyncio.to_thread(phone,'preview',dict(epoch=cap['epoch'],choice=old))
                    assert status==503
                    status,listed=await asyncio.to_thread(phone,'targets',selector)
                    assert status==200 and len(listed['targets'])==1
                    choice=listed['targets'][0]
                    assert choice['choice']!=old
                    status,preview=await asyncio.to_thread(phone,'preview',dict(epoch=cap['epoch'],choice=choice['choice']))
                    assert status==200 and all(preview['target'][k]==v for k,v in ref.items())
                status,prepared=await asyncio.to_thread(phone,'prepare',dict(epoch=cap['epoch'],choice=choice['choice'],
                    revision=preview['target']['revision'],text='literal fresh input'))
                assert status==200 and all(prepared['target'][k]==v for k,v in ref.items())
                if case=='current':fixture.helpers.replace(first[0].parent.parent/'current.json',dict(launch_id=str(uuid4())))
                if case=='kernel-birth':facts['birth']='changed'
                before=len(frames)
                commit=dict(epoch=cap['epoch'],intent=prepared['intent'],confirmation=prepared['confirmation'])
                status,result=await asyncio.to_thread(phone,'commit',commit)
                assert status==200 and result['state']==('accepted' if case=='accepted' else 'unknown' if case=='partial' else 'refused')
                assert all(result['target'][k]==v for k,v in ref.items())
                sent=frames[before:]
                effects=[shlex.split(frame.decode()) for frame in sent if frame.startswith((b'paste-buffer', b'send-keys'))]
                assert [args[0] for args in effects]==(
                    ['paste-buffer','send-keys'] if case=='accepted' else ['paste-buffer'] if case=='partial' else [])
                assert all(args[args.index('-t')+1]=='%2' for args in effects)
                if case=='accepted':assert effects[-1][-1]=='C-m'
                assert (await asyncio.to_thread(phone,'commit',commit))[1]==result
                assert (await asyncio.to_thread(phone,'status',dict(epoch=cap['epoch'],intent=prepared['intent'])))[1]==result
                assert frames[before:]==sent
                assert not any(word in json.dumps(result) for word in ('registration_token','context_digest','socket_path'))
                with pytest.raises(mobile.InputRefused):
                    mobile.PaneResolver(root).read(bridge,'%9',time.monotonic()+1)
            finally:
                await asyncio.to_thread(server.shutdown);server.server_close();worker.join(3);assert not worker.is_alive()
                await runner.cleanup();await manager.close()
    asyncio.run(scenario())



@pytest.mark.skipif(os.environ.get('ORRERY_EXTERNAL_FRESH_R4')!='1',reason='Parent-only private ps/tmux R4 acceptance')
@pytest.mark.parametrize('provider',['claude','codex'])
def test_external_fresh_r4_preview_and_confirmed_ack_on_private_control(tmp_path,monkeypatch,provider):
    """Reuse A's private native/control lifecycle; add the actual R4 OS boundary."""
    import orrery_backend as ob
    import mobile_input as mobile
    spec=importlib.util.spec_from_file_location('cockpit_external_r4_fixture',BRIDGE/'tests/test_fresh_targets.py')
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    original=ob.SessionBridgeManager.attach
    async def attach(manager,*args,**kwargs):
        result=await original(manager,*args,**kwargs)
        import control_server as control
        import runtime_target
        diagnostics=[];diagnostic_lock=threading.Lock();started=time.monotonic();active_deadline=[None]
        codes={'preview_unavailable','input_target_changed','input_process_unavailable',
            'FRESH_TMUX_TARGET_CHANGED','FRESH_HOST_UNAVAILABLE','FRESH_TARGET_UNAVAILABLE',
            'FRESH_TMUX_TARGET_ENDED','FRESH_TARGET_HAS_NO_PANE','INSTANCE_MISMATCH'}
        def record(stage,event,error=None,deadline=None):
            now=time.monotonic();deadline=active_deadline[0] if deadline is None else deadline
            row=dict(stage=stage,event=event,elapsed=now-started,
                remaining=None if deadline is None else deadline-now)
            if error is not None:
                row['exception_type']=type(error).__name__
                if isinstance(error,(mobile.InputRefused,runtime_target.TargetRefused)) and str(error) in codes:
                    row['code']=str(error)
            with diagnostic_lock:
                if len(diagnostics)<128:diagnostics.append(row)
                (tmp_path/'preview-diagnostic.json').write_text(json.dumps(diagnostics,indent=2))
        original_command=control.admit_command
        def diagnostic_command(*a,**kw):
            record('admit_command','begin')
            try:value=original_command(*a,**kw)
            except BaseException as error:record('admit_command','error',error);raise
            record('admit_command','end');return value
        diagnostic_command.benchmark_original=original_command
        monkeypatch.setattr(control,'admit_command',diagnostic_command)
        original_deadline=mobile._deadline
        @contextlib.asynccontextmanager
        async def diagnostic_deadline(deadline):
            async with original_deadline(deadline):
                try:yield
                except BaseException as error:
                    record('deadline_body','error',error,deadline);raise
        monkeypatch.setattr(mobile,'_deadline',diagnostic_deadline)
        for state in manager.states.values():
            bridge=state.bridge
            def instrument(bridge):
                original_capture=bridge.capture_mobile_preview;original_writer=bridge._write_master
                target=bridge.config.tmux_bin;original_admit=target.admit
                def diagnostic_admit(*a,**kw):
                    record('target_admit','begin')
                    try:value=original_admit(*a,**kw)
                    except BaseException as error:record('target_admit','error',error);raise
                    record('target_admit','end');return value
                async def capture(*a,**kw):
                    active_deadline[0]=kw['deadline'];record('capture','begin')
                    try:value=await original_capture(*a,**kw)
                    except BaseException as error:record('capture','error',error);raise
                    record('capture','end');return value
                async def writer(*a,**kw):
                    record('pty_writer','begin')
                    try:value=await original_writer(*a,**kw)
                    except BaseException as error:record('pty_writer','error',error);raise
                    record('pty_writer','end');return value
                monkeypatch.setattr(target,'admit',diagnostic_admit)
                monkeypatch.setattr(bridge,'capture_mobile_preview',capture)
                monkeypatch.setattr(bridge,'_write_master',writer)
            instrument(bridge)
        async def get_bridge(name,ref):
            target=await asyncio.to_thread(manager.tmux_bin.resolve,name,ref)
            state=manager.states.get(target.key)
            return state.bridge if state is not None and not state.bridge._closed else None
        c=mobile.InputCoordinator(mobile.PaneResolver(manager.tmux_bin),get_bridge,enabled=True)
        original_read=c.resolver.read
        def diagnostic_read(*a,**kw):
            active_deadline[0]=a[2];record('resolver_read','begin')
            try:value=original_read(*a,**kw)
            except BaseException as error:record('resolver_read','error',error);raise
            record('resolver_read','end');return value
        monkeypatch.setattr(c.resolver,'read',diagnostic_read)
        scope=dict(contract=mobile.CONTRACT,owner='fixture@example.invalid',reader_epoch='9'*32)
        try:
            cap=await c.request('capability',scope);scope['epoch']=cap['epoch']
            assert (cap['api'],cap['supported'])==(34,'fresh-managed-pane')
            listed=await c.request('targets',dict(scope,name='Alpha'))
            assert len(listed['targets'])==1
            chosen=listed['targets'][0];ref={k:chosen[k] for k in ('mail_instance_id','mail_agent_id')}
            preview=await c.request('preview',dict(scope,choice=chosen['choice']))
            assert all(preview['target'][k]==v for k,v in ref.items())
            prepared=await c.request('prepare',dict(scope,choice=chosen['choice'],revision=preview['target']['revision'],text='r4-confirmed-fixture'))
            commit=dict(scope,intent=prepared['intent'],confirmation=prepared['confirmation'])
            accepted=await c.request('commit',commit)
            assert accepted['state']=='accepted' and all(accepted['target'][k]==v for k,v in ref.items())
            assert await c.request('commit',commit)==accepted
            assert await c.request('status',dict(scope,intent=prepared['intent']))==accepted
            # Keep A's later distinct input assertion independent: its fixture
            # waits for a new file, not for this R4 input's earlier receipt.
            received=tmp_path/'received.jsonl';deadline=time.monotonic()+5
            while not received.exists() or 'r4-confirmed-fixture' not in received.read_text():
                assert time.monotonic()<deadline;await asyncio.sleep(.05)
            received.unlink()
            (tmp_path/'external-r4-proof.json').write_text(json.dumps(dict(provider=provider,**ref,preview=True,
                accepted=True,repeated_commit_same_receipt=True,max_preview_bytes=6144,synthetic_provider=True)))
        finally:c.close()
        return result
    attach.benchmark_original=original
    monkeypatch.setattr(ob.SessionBridgeManager,'attach',attach)
    fixture.test_external_control_bridge_and_same_native_resume_gate(tmp_path,monkeypatch,provider)


@pytest.mark.parametrize('expanded', [False, True])
@pytest.mark.parametrize('kind', ['japanese', 'quotes'])
def test_http_preview_negotiates_capacity_and_stays_within_json_budget(tmp_path, expanded, kind):
    import mobile_input as mobile
    from aiohttp import ClientSession, web
    async def scenario():
        bridge=bridge_fixture(tmp_path); captures=[]
        class Resolver:
            def read(self,b,p,deadline): return {'height':24, 'pane_id':p}
        async def get_bridge(name): return bridge
        async def capture(pane,height,**kw):
            captures.append(kw.get('max_lines',40))
            line='界'*33 if kind=='japanese' else '"'*102
            return SimpleNamespace(lines=[line]*120)
        bridge.capture_mobile_preview=capture
        coordinator=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True)
        app=web.Application(); mobile.install_routes(app,coordinator)
        runner=web.AppRunner(app,access_log=None); await runner.setup()
        site=web.TCPSite(runner,'127.0.0.1',0); await site.start()
        port=site._server.sockets[0].getsockname()[1]
        scope=dict(contract=mobile.CONTRACT,owner='owner@example.test',reader_epoch='a'*32)
        headers={'Origin':f'http://127.0.0.1:{port}', 'X-ORRERY-Mobile-Contract':mobile.CONTRACT, 'Content-Type':'application/json'}
        async def post(client,op,**fields):
            async with client.post(f'http://127.0.0.1:{port}/_mobile/terminal/'+op,data=json.dumps(dict(scope,**fields)),headers={**headers,**({'X-ORRERY-Mobile-Preview':'120/12288'} if expanded and op=='preview' else {})}) as response:
                data=await response.read(); assert response.status==200; assert len(data)<=16384
                return json.loads(data)
        try:
            async with ClientSession() as client:
                scope['epoch']=(await post(client,'capability'))['epoch']
                choice=(await post(client,'targets',name='FixtureCurie'))['targets'][0]['choice']
                value=await post(client,'preview',choice=choice)
                assert (value['max_lines'],value['max_bytes'])==((120,12288) if expanded else (40,6144))
                assert captures==[120 if expanded else 40]
                assert len(value['text'].splitlines())>(40 if expanded else 0)
                if expanded and kind=='japanese': assert len(value['text'].splitlines())==120
                if expanded and kind=='quotes': assert value['truncated'] is True
        finally: await runner.cleanup()
    asyncio.run(scenario())



@pytest.mark.parametrize('change_on_refresh', [False, True])
def test_permission_preview_and_commit_use_the_question_answer_path(tmp_path, change_on_refresh):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        facts = {'version': 1}
        sent = []
        inspecting = asyncio.Event()
        resume_inspection = asyncio.Event()

        class Resolver:
            def read(self, b, p, deadline):
                return {'session': 'FixtureCurie', 'pane_id': '%3',
                        'incarnation': bridge._incarnation, 'version': facts['version'], 'height': 24}

            @contextlib.contextmanager
            def admission(self, row, deadline):
                yield row['proof']

        class Permission:
            state = 'ready'
            pause = False
            token = 'a' * 32

            async def inspect(self, *_):
                if self.pause:
                    inspecting.set()
                    await resume_inspection.wait()
                return dict(state=self.state, kind='permission', token=self.token,
                            title='Bash command', body='echo approved', reason='hook reason',
                            choices=[dict(id=1, label='Yes'), dict(id=2, label='No')],
                            selected=1, default=1, message='')

            async def answer(self, pane, owner, token, choice, operation, *, text=None, **kwargs):
                sent.append((choice, text))
                return {'state': 'sent'}

        async def capture(*a, **kw):
            return SimpleNamespace(lines=['Do you want to proceed?', ' ❯ 1. Yes', '   2. No'])
        async def get_bridge(name): return bridge if name == 'FixtureCurie' else None
        bridge.capture_mobile_preview = capture
        permission = Permission()
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True,
                                              approval_for=lambda _: permission)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        scope['epoch'] = (await coordinator.request('capability', scope))['epoch']
        target = (await coordinator.request('targets', dict(scope, name='FixtureCurie')))['targets'][0]
        preview = await coordinator.request('preview', dict(scope, choice=target['choice']))
        assert preview['approval']['state'] == 'ready'
        assert preview['approval']['body'] == 'echo approved' and preview['approval']['reason'] == 'hook reason'
        assert 'question' not in preview
        review = dict(
            scope, choice=target['choice'], revision=preview['target']['revision'], text='Yes',
            question={'token': preview['approval']['token'], 'choice': 1})
        permission.pause = True
        refresh = asyncio.create_task(coordinator.request('preview', dict(scope, choice=target['choice'])))
        await asyncio.wait_for(inspecting.wait(), 1)
        prepare_read = asyncio.Event()
        read = coordinator._read

        async def observe_read(*args):
            proof = await read(*args)
            prepare_read.set()
            return proof

        coordinator._read = observe_read
        preparation = asyncio.create_task(coordinator.request('prepare', review))
        await asyncio.wait_for(prepare_read.wait(), 1)
        if change_on_refresh:
            permission.token = 'b' * 32
        resume_inspection.set()
        refreshed = await refresh
        if change_on_refresh:
            with pytest.raises(mobile.InputRefused, match='input_target_changed'):
                await preparation
            review['question'] = {'token': refreshed['approval']['token'], 'choice': 1}
            prepared = await coordinator.request('prepare', review)
        else:
            prepared = await preparation
        assert sent == []
        commit = dict(scope, intent=prepared['intent'], confirmation=prepared['confirmation'])
        assert (await coordinator.request('commit', commit))['state'] == 'accepted'
        assert sent == [(1, None)]
        permission.state = 'terminal'
        preview = await coordinator.request('preview', dict(scope, choice=target['choice']))
        assert preview['approval']['state'] == 'terminal' and preview['approval']['reason'] == 'hook reason'
        assert 'token' not in preview['approval']
        coordinator.close()

    asyncio.run(scenario())



@pytest.mark.parametrize('case', ['allow', 'deny', 'clipped', 'changed', 'stale_card', 'masked'])
@pytest.mark.parametrize('locale', ['en', 'ja'])
def test_hermes_classic_permission_uses_phone_preview_and_confirmation(tmp_path, case, locale):
    import mobile_input as mobile
    from test_reader_approval import (HERMES_COMMAND, HERMES_JA_APPROVAL, HERMES_REASON,
                                      hermes_approval, hermes_coordinator)

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        original = HERMES_JA_APPROVAL if locale == 'ja' else hermes_approval()
        current = original
        replacement_reason = 'A different synthetic reason.'
        if case == 'clipped':
            current = '\n'.join(current.splitlines()[-5:])
        if case == 'masked':
            masked_command = 'echo token: "fixture-private-value"'
            current = original.replace(HERMES_COMMAND.ljust(len(masked_command)), masked_command, 1)
        sent = []

        class Resolver:
            def read(self, bridge, pane, deadline):
                return {'session': 'FixtureCurie', 'pane_id': pane,
                        'incarnation': bridge._incarnation, 'height': 24}

            @contextlib.contextmanager
            def admission(self, row, deadline):
                yield row['proof']

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=current.splitlines())

        async def screen(pane, *, styled=False):
            assert styled
            return dict(text=current, command='python3', identity=['FixtureCurie', pane])

        async def keys(pane, value, *, proof=None, authorize=None):
            if authorize is not None:
                assert authorize()
            sent.append(value)

        async def get_bridge(name):
            return bridge if name == 'FixtureCurie' else None

        bridge.capture_mobile_preview = capture
        bridge.approval_capture_locked = screen
        bridge.approval_keys_locked = keys
        approval = hermes_coordinator(bridge)
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True, approval_for=lambda _: approval)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        async with phone_approval_http(coordinator) as request:
            scope['epoch'] = (await request('capability', scope))['epoch']
            target = (await request('targets', dict(scope, name='FixtureCurie')))['targets'][0]
            preview_query = dict(scope, choice=target['choice'])
            preview = await request('preview', preview_query)
            view = preview['approval']
            assert 'question' not in preview and not sent
            if case in {'clipped', 'masked'}:
                assert view['state'] == 'terminal' and 'token' not in view
                assert 'fixture-private-value' not in json.dumps(preview)
                return
            title, labels = (('危険なコマンド', ['今回のみ許可', '拒否']) if locale == 'ja'
                             else ('Dangerous Command', ['Allow once', 'Deny']))
            assert view['state'] == 'ready' and view['title'] == title
            assert view['body'] == HERMES_COMMAND and view['reason'] == HERMES_REASON
            assert [(row['id'], row['label']) for row in view['choices']] == list(zip((1, 4), labels))
            choice = view['choices'][-1 if case == 'deny' else 0]
            assert preview['target']['name'] == 'FixtureCurie'
            review = dict(preview_query, revision=preview['target']['revision'], text=choice['label'],
                          question={'token': view['token'], 'choice': choice['id']})
            if case == 'stale_card':
                current = original.replace(HERMES_REASON, replacement_reason.ljust(len(HERMES_REASON)), 1)
                replacement = await request('preview', preview_query)
                assert replacement['approval']['token'] != view['token']
                assert await request('prepare', review, status=403) == {'error': 'input_unavailable'}
                assert not sent
                return
            prepared = await request('prepare', review)
            assert not sent
            if case == 'changed':
                current = original.replace(HERMES_REASON, replacement_reason.ljust(len(HERMES_REASON)), 1)
            commit = dict(scope, intent=prepared['intent'], confirmation=prepared['confirmation'])
            assert await request('commit', dict(commit, owner='different@example.invalid'), status=403) == {
                'error': 'input_unavailable'}
            first = await request('commit', commit)
            again = await request('commit', commit)
            assert first['state'] == again['state'] == ('refused' if case == 'changed' else 'accepted')
            if case == 'changed':
                assert not sent
                preview = await request('preview', preview_query)
                assert preview['approval']['state'] == 'terminal' and 'token' not in preview['approval']
            else:
                assert sent == [(['Down'] * 3 if case == 'deny' else []) + ['Enter']]
    asyncio.run(scenario())



@pytest.mark.parametrize('composer_index,clipped', [(0, False), (1, False), (1, True)],
                         ids=['expand-button', 'no-expand-button', 'clipped-bottom'])
def test_dsh_phone_preview_clears_after_native_approval_closes(tmp_path, composer_index, clipped):
    import mobile_input as mobile
    from reader_approval import ApprovalCoordinator
    from test_reader_approval import DSH_APPROVAL, DSH_COMPOSERS

    async def scenario():
        bridge=bridge_fixture(tmp_path)
        # The header survives the viewport, with the command and choices cut off.
        screen=DSH_APPROVAL.split('    Allow this operation with')[0]+'      printf …'

        class Resolver:
            def read(self, b, p, deadline):
                return {'session':'FixtureCurie','pane_id':p,'incarnation':b._incarnation,'height':24}

        async def capture_preview(*args, **kwargs):
            return SimpleNamespace(lines=screen.splitlines())

        async def capture_approval(pane):
            return dict(text=screen, command='node', identity=['$2', pane])

        async def get_bridge(name):
            return bridge if name=='FixtureCurie' else None

        async def harness(pane):
            return 'dsh'

        bridge.capture_mobile_preview=capture_preview
        bridge.approval_capture_locked=capture_approval
        approval=ApprovalCoordinator(bridge,harness_resolver=harness)
        coordinator=mobile.InputCoordinator(Resolver(),get_bridge,enabled=True,approval_for=lambda _:approval)
        try:
            scope={'contract':mobile.CONTRACT,'owner':'fixture@example.invalid','reader_epoch':'b'*32}
            scope['epoch']=(await coordinator.request('capability',scope))['epoch']
            target=(await coordinator.request('targets',dict(scope,name='FixtureCurie')))['targets'][0]
            preview=await coordinator.request('preview',dict(scope,choice=target['choice']))
            assert preview['approval']==dict(state='terminal',title='dsh approval',body='',reason='',
                                              message='Approval needs terminal review')
            assert 'question' not in preview
            with pytest.raises(mobile.InputRefused,match='input_target_changed'):
                await coordinator.request('prepare',dict(scope,choice=target['choice'],
                    revision=preview['target']['revision'],text='Yes, allow once',
                    question={'token':'a'*32,'choice':1}))
            assert not coordinator.intents and not approval.tokens

            # The update keeps the raw terminal preview and clears the card.
            composer = DSH_COMPOSERS[composer_index]
            if clipped:
                composer = composer.rsplit('\n', 1)[0]
            screen=DSH_APPROVAL+'\n'+composer
            closed=await coordinator.request('preview',dict(scope,choice=target['choice']))
            assert 'approval' not in closed and 'question' not in closed
            assert '⌸ ❯' in closed['text']
            assert not coordinator.intents and not approval.tokens
        finally:
            coordinator.close()

    asyncio.run(scenario())



@pytest.mark.parametrize('harness,body,reason,state,message', [
    ('claude', 'x' * 8193, 'hook', 'terminal', 'too long'),
    ('hermes', 'printf fixture', 'x' * 4096, 'ready', ''),
    ('hermes', 'printf fixture', 'x' * 4097, 'terminal', 'complete request'),
    ('hermes', 'printf fixture', '🚀' * 4096, 'terminal', 'complete request'),
    ('hermes', 'printf fixture', '🚀' * 4097, 'terminal', 'complete request'),
], ids=['overlong-body', 'reason-fits', 'overlong-reason', 'four-byte-4096', 'four-byte-4097'])
def test_mobile_approval_requires_complete_body_and_reason(tmp_path, harness, body, reason, state, message):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, b, p, deadline):
                return {'session': 'FixtureCurie', 'pane_id': '%3',
                        'incarnation': bridge._incarnation, 'height': 24}
            @contextlib.contextmanager
            def admission(self, row, deadline): yield row['proof']
        class Permission:
            async def inspect(self, *_):
                return dict(state='ready', kind='permission', harness=harness, token='a' * 32, title='Fixture command',
                            body=body, reason=reason, choices=[dict(id=1, label='Yes')],
                            selected=1, default=1)
            async def answer(self, *a, **kw): raise AssertionError('must not answer')
        async def capture(*a, **kw): return SimpleNamespace(lines=['Do you want to proceed?', ' ❯ 1. Yes'])
        async def get_bridge(name): return bridge if name == 'FixtureCurie' else None
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True,
                                              approval_for=lambda _: Permission())
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        scope['epoch'] = (await coordinator.request('capability', scope))['epoch']
        target = (await coordinator.request('targets', dict(scope, name='FixtureCurie')))['targets'][0]
        query = dict(scope, choice=target['choice'])
        preview = await coordinator.request('preview', query)
        card = preview['approval']
        assert card['state'] == state and 'question' not in preview
        if len(reason.encode('utf-8')) >= mobile.MAX_JSON_BYTES:
            clipped = card['reason'].removesuffix('…')
            assert 0 < len(clipped) < 4096 and reason.startswith(clipped)
            assert card['reason'] == clipped + '…'
            assert len(mobile.encode_json(preview)) <= mobile.MAX_JSON_BYTES
        else:
            assert card['reason'] == reason[:4096]
        if state == 'terminal':
            assert message in card['message']
            assert 'token' not in card and 'choices' not in card
            with pytest.raises(mobile.InputRefused):
                await coordinator.request('prepare', dict(query, revision=preview['target']['revision'],
                    text='Yes', question={'token': 'a' * 32, 'choice': 1}))
        else:
            assert card['token'] == 'a' * 32
            assert card['body'] == body
        coordinator.close()
    asyncio.run(scenario())



def test_steer_mobile_http_capability_pins_review_mode_and_commits_once(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    import mobile_input as mobile

    async def scenario():
        agent = 'FixtureAgent'
        bridge = bridge_fixture(tmp_path, name=agent)
        proof = {'session': agent, 'pane_id': '%3', 'incarnation': bridge._incarnation, 'height': 24}
        entered, acknowledge = asyncio.Event(), asyncio.Event()
        calls = []

        class Resolver:
            def read(self, *_):
                return proof

            @contextlib.contextmanager
            def admission(self, descriptor, deadline):
                assert descriptor['proof'] == proof
                yield proof

        async def get_bridge(name):
            return bridge if name == agent else None

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=['Fixture editor'])

        async def send(pane, text, *, admission, valid, claim, deadline, mode, diagnostics):
            assert valid() and claim()
            with admission(deadline):
                calls.append((pane, text, mode))
            entered.set()
            await acknowledge.wait()
            return 'accepted'

        bridge.capture_mobile_preview = capture
        bridge.send_confirmed_input = send
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        app = web.Application()
        mobile.install_routes(app, coordinator)
        scope = dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='b' * 32)

        async with TestClient(TestServer(app, host='127.0.0.1')) as client:
            headers = {'Origin': f'http://127.0.0.1:{client.server.port}', 'Content-Type': 'application/json',
                       'X-ORRERY-Mobile-Contract': mobile.CONTRACT}

            async def request(operation, fields=None, *, feature=None, status=200):
                extra = {'X-ORRERY-Mobile-Steer': feature} if feature is not None else {}
                body = json.dumps(dict(scope, **(fields or {})))
                async with client.post(f'/_mobile/terminal/{operation}', data=body, headers={**headers, **extra}) as response:
                    assert response.status == status, await response.text()
                    return await response.json()

            legacy = await request('capability')
            assert 'steer' not in legacy
            await request('capability', feature='0', status=403)
            feature = await request('capability', feature='1')
            assert feature == {**legacy, 'steer': True}
            scope['epoch'] = feature['epoch']
            listed = await request('targets', {'name': agent})
            choice = listed['targets'][0]['choice']
            preview = await request('preview', {'choice': choice})
            plain = dict(choice=choice, revision=preview['target']['revision'], text='Check timeout first')
            old = await request('prepare', plain)
            assert 'mode' not in old
            await request('cancel', {'intent': old['intent']})

            steer = {**plain, 'mode': 'steer'}
            await request('prepare', steer, status=403)
            await request('prepare', dict(steer, text='/steer already wrapped'), feature='1', status=403)
            await request('prepare', dict(steer, question={}), feature='1', status=403)
            await request('prepare', dict(steer, mode='sendNow'), feature='1', status=403)
            prepared = await request('prepare', steer, feature='1')
            assert prepared['mode'] == 'steer' and prepared['text'] == plain['text']
            commit = {key: prepared[key] for key in ('intent', 'confirmation')}
            await request('commit', commit, status=403)
            await request('commit', dict(commit, mode='steer'), feature='1', status=403)
            send_task = asyncio.create_task(request('commit', commit, feature='1'))
            await asyncio.wait_for(entered.wait(), 1)
            duplicate = await request('commit', commit, feature='1')
            assert duplicate['state'] == 'pending' and duplicate['mode'] == 'steer'
            acknowledge.set()
            accepted = await send_task
            assert accepted['state'] == 'accepted' and accepted['mode'] == 'steer'
            assert await request('commit', commit, feature='1') == accepted
            assert calls == [('%3', plain['text'], 'steer')]

    asyncio.run(scenario())



def test_newline_is_allowed_only_for_body_text():
    import mobile_input as mobile
    assert mobile.validate_text('a\nb', allow_newline=True) == b'a\nb'
    with pytest.raises(mobile.InputRefused):
        mobile.validate_text('a\nb')
    for text in ('a\rb', 'a\tb', 'a\x00b', 'a\x1bb', 'a\x85b', 'a\u2028b', 'a\u202eb', '\ud800'):
        with pytest.raises(mobile.InputRefused):
            mobile.validate_text(text, allow_newline=True)


def test_prepare_allows_newline_for_a_body_but_not_for_steer(tmp_path):
    import importlib
    import contextlib
    import asyncio
    import time
    from types import SimpleNamespace
    mobile = importlib.import_module('mobile_input')

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        sent = []

        class Resolver:
            def read(self, b, p, deadline):
                assert b is bridge and p == '%3'
                return {'session': 'FixtureCurie', 'pane_id': '%3', 'incarnation': bridge._incarnation, 'height': 24}

            @contextlib.contextmanager
            def admission(self, row, deadline):
                assert self.read(row['bridge'], row['pane_id'], deadline) == row['proof']
                yield row['proof']

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=['❯ '])

        async def send(p, text, **kwargs):
            if not kwargs['valid']() or not kwargs['claim']():
                return 'refused'
            with kwargs['admission'](time.monotonic() + 1):
                pass
            sent.append((p, text))
            return 'accepted'

        async def get_bridge(name):
            return bridge if name == 'FixtureCurie' else None

        bridge.capture_mobile_preview = capture
        bridge.send_confirmed_input = send
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        scope['epoch'] = (await coordinator.request('capability', scope))['epoch']
        target = (await coordinator.request('targets', dict(scope, name='FixtureCurie')))['targets'][0]
        preview = await coordinator.request('preview', dict(scope, choice=target['choice']))
        args = dict(scope, choice=target['choice'], revision=preview['target']['revision'])
        with pytest.raises(mobile.InputRefused):
            await coordinator.request('prepare', dict(args, text='one\ntwo', mode='steer'))
        prepared = await coordinator.request('prepare', dict(args, text='one\ntwo'))
        commit = dict(scope, intent=prepared['intent'], confirmation=prepared['confirmation'])
        assert (await coordinator.request('commit', commit))['state'] == 'accepted'
        assert sent == [('%3', 'one\ntwo')]
        coordinator.close()

    asyncio.run(scenario())



@pytest.mark.parametrize('case', [
    'accepted-claude',
    'accepted-codex',
    'accepted-dsh',
    'accepted-hermes',
    'accepted-agy',
    'legacy-multipane-without-ref',
    'targets-missing-header',
    'targets-project-scope',
    'targets-wrong-agent-id',
    'targets-wrong-instance-id',
    'targets-duplicate-name',
    'targets-not-running',
    'targets-retired-but-alive',
    'targets-mail-linked-false',
    'targets-mail-linked-missing',
    'targets-observation-unobserved',
    'targets-observation-missing',
    'targets-agents-scope-mismatch',
    'targets-agents-scope-mode-missing',
    'targets-agents-instance-missing',
    'targets-multipane-ambiguous',
    'preview-multipane-drift',
    'preview-reregistered-drift',
    'prepare-multipane-drift',
    'prepare-reregistered-drift',
    'commit-reregistered-drift',
    'commit-project-scope-drift',
    'commit-multipane-drift',
    'commit-mid-send-multipane-drift',
    'commit-pane-birth-drift',
])
def test_legacy_instance_identity_end_to_end_and_fail_closed(tmp_path, monkeypatch, case):
    import orrery_backend as ob
    import mobile_input as mobile
    from aiohttp import ClientSession, web

    class Boundary:
        shared = None
        transport = None
        home = tmp_path

    monkeypatch.setattr(ob, 'LegacyTargetBoundary', Boundary)

    instance = '01234567-89ab-cdef-0123-456789abcdef'
    harness_map = {
        'claude': ('claude-code', 'anthropic'),
        'codex': ('codex', 'openai'),
        'dsh': ('dsh', 'dsh'),
        'hermes': ('hermes', 'hermes'),
        'agy': ('agy', 'google'),
    }
    harness_key = case.split('-', 1)[1] if case.startswith('accepted-') else 'codex'
    program, provider = harness_map[harness_key]

    async def scenario():
        bridge = bridge_fixture(tmp_path, name='FixtureAgent')
        facts = {'birth': 'one'}
        sent = []
        agent_row = {
            'name': 'FixtureAgent',
            'running': case != 'targets-not-running',
            'retired': False,
            'retired_but_alive': case == 'targets-retired-but-alive',
            'observation': {'state': 'unknown' if case == 'targets-observation-unobserved' else 'observed'},
            'category': 'agent',
            'program': program,
            'provider': provider,
            'mail_linked': False if case == 'targets-mail-linked-false' else True,
            'mail_instance_id': instance,
            'mail_agent_id': 17,
        }
        if case == 'targets-mail-linked-missing':
            agent_row.pop('mail_linked')
        if case == 'targets-observation-missing':
            agent_row.pop('observation')
        telemetry_state = {
            'scope': 'history' if case == 'targets-agents-scope-mismatch' else 'live',
            'scope_mode': (
                None if case == 'targets-agents-scope-mode-missing'
                else 'project' if case == 'targets-project-scope' else 'instance'
            ),
            'mail_instance_id': None if case == 'targets-agents-instance-missing' else instance,
            'agents': [agent_row],
        }
        if case == 'targets-duplicate-name':
            telemetry_state['agents'].append(dict(agent_row, mail_agent_id=18))

        class Resolver:
            def __init__(self, boundary):
                self.fresh = False

            def read(self, b, p, deadline, *, single_pane=False):
                assert b is bridge and p in bridge.panes and single_pane is (case != 'legacy-multipane-without-ref')
                return {
                    'session': 'FixtureAgent',
                    'pane_id': p,
                    'incarnation': bridge._incarnation,
                    'birth': facts['birth'],
                    'height': 24,
                }

            @contextlib.contextmanager
            def admission(self, row, deadline):
                if self.read(row['bridge'], row['pane_id'], deadline, single_pane=row.get('ref') is not None) != row['proof']:
                    raise mobile.InputRefused('input_target_changed')
                yield row['proof']

        monkeypatch.setattr(mobile, 'PaneResolver', Resolver)

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=['❯ '])

        async def send(pane, text, *, admission, valid, claim, deadline, submit_deadline=None, mode=None, diagnostics=None):
            if not valid():
                if diagnostics is not None:
                    diagnostics['reason'] = 'input_target_changed'
                return 'refused'
            with admission(deadline):
                if case == 'commit-mid-send-multipane-drift':
                    bridge.panes['%4'] = PaneInfo('%4', '@1', '$2', '0', '1', 80, 24, False, 'Split', 'fixture')
                if not valid() or not claim():
                    if diagnostics is not None:
                        diagnostics['reason'] = 'input_target_changed'
                    return 'refused'
                sent.append((pane, text))
            return 'accepted'

        bridge.capture_mobile_preview = capture
        bridge.send_confirmed_input = send

        dash_app = web.Application()
        relay_seen = []
        version_calls = 0
        agents_calls = 0

        async def version_handler(request):
            nonlocal version_calls
            version_calls += 1
            if case == 'targets-project-scope':
                return web.json_response({'api': 75, 'scope_mode': 'project'})
            return web.json_response({'api': 75, 'scope_mode': 'instance', 'mail_instance_id': instance})

        async def agents_handler(request):
            nonlocal agents_calls
            agents_calls += 1
            assert request.query.get('scope') == 'live'
            body = {'agents': telemetry_state['agents']}
            if telemetry_state.get('scope') is not None:
                body['scope'] = telemetry_state['scope']
            if telemetry_state.get('scope_mode') is not None:
                body['scope_mode'] = telemetry_state['scope_mode']
            if telemetry_state.get('mail_instance_id') is not None:
                body['mail_instance_id'] = telemetry_state['mail_instance_id']
            return web.json_response(body)

        async def peer_relay_handler(request):
            relay_seen.append(request.headers.get('X-ORRERY-Mobile-Instance-Identity'))
            return web.json_response({'ok': True})

        dash_app.router.add_get('/api/version', version_handler)
        dash_app.router.add_get('/api/agents', agents_handler)
        dash_app.router.add_get('/api/peer-relay/{machine}/{tail:.+}', peer_relay_handler)

        dash_runner = web.AppRunner(dash_app, access_log=None)
        await dash_runner.setup()
        dash_site = web.TCPSite(dash_runner, '127.0.0.1', 0)
        await dash_site.start()
        dash_port = dash_site._server.sockets[0].getsockname()[1]
        monkeypatch.setattr(ob, 'DASHBOARD_URL', f'http://127.0.0.1:{dash_port}')

        app = ob.create_app(Boundary(), mobile_input_enabled=True)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        app[ob.BRIDGE_MANAGER_KEY] = SimpleNamespace(states={'FixtureAgent': SimpleNamespace(bridge=bridge)})

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]

        try:
            async with ClientSession() as client:
                base_headers = {
                    'Origin': f'http://127.0.0.1:{port}',
                    'Content-Type': 'application/json',
                    'X-ORRERY-Mobile-Contract': mobile.CONTRACT,
                }
                scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}

                async def post(op, fields=None, *, identity_hdr='1'):
                    hdrs = dict(base_headers)
                    if identity_hdr is not None:
                        hdrs['X-ORRERY-Mobile-Instance-Identity'] = identity_hdr
                    async with client.post(
                        f'http://127.0.0.1:{port}/_mobile/terminal/{op}',
                        data=json.dumps(dict(scope, **(fields or {}))),
                        headers=hdrs,
                    ) as resp:
                        return resp.status, await resp.json()

                # proxy_peer_relay forwards X-ORRERY-Mobile-Instance-Identity.
                async with client.get(
                    f'http://127.0.0.1:{port}/telemetry/peer-relay/peer/view/terminal',
                    headers={'X-ORRERY-Mobile-Instance-Identity': '1'},
                ) as resp:
                    assert resp.status == 200
                    assert relay_seen == ['1']

                # Capability without opt-in header preserves exact legacy shape.
                st, plain_cap = await post('capability', identity_hdr=None)
                assert st == 200 and plain_cap['api'] == 31 and plain_cap['supported'] == 'legacy-managed-pane'
                assert 'instance_identity' not in plain_cap

                # Invalid opt-in header is denied.
                st, _ = await post('capability', identity_hdr='0')
                assert st == 403
                st, _ = await post('session', {'action': 'view', 'name': 'FixtureAgent', 'epoch': plain_cap['epoch']}, identity_hdr='1')
                assert st == 403

                # Capability with opt-in header declares instance_identity only when Telemetry is instance-scoped.
                st, cap = await post('capability', identity_hdr='1')
                assert st == 200 and cap['api'] == 31 and cap['supported'] == 'legacy-managed-pane'
                if case == 'targets-project-scope':
                    assert 'instance_identity' not in cap
                else:
                    assert cap.get('instance_identity') is True
                assert version_calls == 1

                scope['epoch'] = cap['epoch']
                ref = {'mail_instance_id': instance, 'mail_agent_id': 17}

                if case == 'legacy-multipane-without-ref':
                    bridge.panes['%4'] = PaneInfo('%4', '@1', '$2', '0', '1', 80, 24, False, 'Split', 'fixture')
                    st, listed = await post('targets', {'name': 'FixtureAgent'}, identity_hdr=None)
                    assert st == 200 and len(listed['targets']) == 2
                    assert all('mail_instance_id' not in t and 'mail_agent_id' not in t for t in listed['targets'])
                    choice = listed['targets'][0]['choice']
                    st, preview = await post('preview', {'choice': choice}, identity_hdr=None)
                    assert st == 200
                    st, prepared = await post('prepare', {'choice': choice, 'revision': preview['target']['revision'], 'text': 'hello'}, identity_hdr=None)
                    assert st == 200
                    st, committed = await post('commit', {'intent': prepared['intent'], 'confirmation': prepared['confirmation']}, identity_hdr=None)
                    assert st == 200 and committed['state'] == 'accepted' and sent == [('%3', 'hello')]
                    assert version_calls == 1 and agents_calls == 0
                    return

                if case == 'targets-multipane-ambiguous':
                    bridge.panes['%4'] = PaneInfo('%4', '@1', '$2', '0', '1', 80, 24, False, 'Split', 'fixture')

                req_ref = dict(ref)
                if case == 'targets-wrong-agent-id':
                    req_ref['mail_agent_id'] = 99
                elif case == 'targets-wrong-instance-id':
                    req_ref['mail_instance_id'] = 'f' * 32

                st, listed = await post(
                    'targets',
                    {'name': 'FixtureAgent', **req_ref},
                    identity_hdr=None if case == 'targets-missing-header' else '1',
                )
                if case.startswith('targets-'):
                    assert st == 403 and sent == []
                    return

                assert st == 200 and listed['truncated'] is False and len(listed['targets']) == 1
                target = listed['targets'][0]
                assert target['mail_instance_id'] == instance and target['mail_agent_id'] == 17
                choice = target['choice']

                if case == 'preview-multipane-drift':
                    bridge.panes['%4'] = PaneInfo('%4', '@1', '$2', '0', '1', 80, 24, False, 'Split', 'fixture')
                elif case == 'preview-reregistered-drift':
                    agent_row['mail_agent_id'] = 18

                st, preview = await post('preview', {'choice': choice})
                if case.startswith('preview-'):
                    assert st == 403 and sent == []
                    return
                assert st == 200
                assert preview['target']['mail_instance_id'] == instance and preview['target']['mail_agent_id'] == 17

                if case == 'prepare-multipane-drift':
                    bridge.panes['%4'] = PaneInfo('%4', '@1', '$2', '0', '1', 80, 24, False, 'Split', 'fixture')
                elif case == 'prepare-reregistered-drift':
                    agent_row['mail_agent_id'] = 18

                st, prepared = await post('prepare', {'choice': choice, 'revision': preview['target']['revision'], 'text': 'hello'})
                if case.startswith('prepare-'):
                    assert st == 403 and sent == []
                    return
                assert st == 200 and prepared['state'] == 'prepared'
                assert prepared['target']['mail_instance_id'] == instance and prepared['target']['mail_agent_id'] == 17

                if case == 'commit-reregistered-drift':
                    agent_row['mail_agent_id'] = 18
                elif case == 'commit-project-scope-drift':
                    telemetry_state['scope_mode'] = 'project'
                elif case == 'commit-multipane-drift':
                    bridge.panes['%4'] = PaneInfo('%4', '@1', '$2', '0', '1', 80, 24, False, 'Split', 'fixture')
                elif case == 'commit-pane-birth-drift':
                    facts['birth'] = 'two'

                st, committed = await post('commit', {'intent': prepared['intent'], 'confirmation': prepared['confirmation']})
                assert st == 200
                # Verification after capability uses /api/agents?scope=live directly without /api/version.
                assert version_calls == 1 and agents_calls >= 5
                if case.startswith('commit-'):
                    assert committed['state'] == 'refused' and sent == []
                else:
                    assert committed['state'] == 'accepted' and sent == [('%3', 'hello')]
                    assert committed['target']['mail_instance_id'] == instance and committed['target']['mail_agent_id'] == 17
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await runner.cleanup()
            await dash_runner.cleanup()

    asyncio.run(scenario())


@pytest.mark.parametrize('case', [
    'commit-lock-wait-reregistered',
    'commit-post-paste-pre-enter-reregistered',
    'commit-post-paste-pre-enter-project-scope',
    'keys-pre-effect-reregistered',
    'interrupt-pre-effect-reregistered',
    'queue-post-paste-pre-submit-scope-drift',
])
def test_legacy_instance_mid_effect_drift_uses_async_recheck_before_proof(tmp_path, monkeypatch, case):
    import orrery_backend as ob
    import mobile_input as mobile
    import pane_submission as submission
    from aiohttp import ClientSession, web

    class Boundary:
        shared = None
        transport = None
        home = tmp_path

    monkeypatch.setattr(ob, 'LegacyTargetBoundary', Boundary)

    instance = '01234567-89ab-cdef-0123-456789abcdef'

    async def scenario():
        bridge = bridge_fixture(tmp_path, name='FixtureAgent')
        if case == 'queue-post-paste-pre-submit-scope-drift':
            from control_server import CommandResult
            draft_state = {'draft': '', 'staged': ''}
            monkeypatch.setattr(submission, 'try_lock', lambda view: os.open(os.devnull, os.O_RDONLY))
            monkeypatch.setattr(bridge, '_read_ready', lambda: None)

            def reply(data):
                args = shlex.split(data.decode())
                verb = args[0]
                lines = []
                if verb == 'display-message':
                    d = draft_state['draft']
                    col = 2 + len(d)
                    lines = [f'/private/fixture/tmux.sock\t42\t%3\t43\t1\t0\t{col}\t1\tcodex\t0\t1:42:%3:$1:@1:43:1:{col}:80:24:0:0:0\t']
                elif verb == 'capture-pane':
                    lines = (['• Working (1s • esc to interrupt)', f'› {draft_state["draft"]}', '', 'gpt-fixture default · Context 100% left']
                             if '-e' in args else ['❯ '])
                elif verb == 'load-buffer':
                    draft_state['staged'] = Path(args[-1]).read_text()
                elif verb == 'paste-buffer':
                    draft_state['draft'] = draft_state['staged']
                future = bridge._pending_blocks.popleft()
                if future is not None:
                    bridge._bounded_blocks.pop(future, None)
                    future.set_result(CommandResult(True, lines))
        else:
            working = ('• Working (1s • esc to interrupt)',) if case == 'interrupt-pre-effect-reregistered' else ()
            reply = composer_replies(bridge, monkeypatch, preview='❯ ', working=working)
        writes = []
        events = []

        agent_row = {
            'name': 'FixtureAgent',
            'running': True,
            'retired': False,
            'retired_but_alive': False,
            'observation': {'state': 'observed'},
            'category': 'agent',
            'program': 'codex',
            'provider': 'openai',
            'mail_linked': True,
            'mail_instance_id': instance,
            'mail_agent_id': 17,
        }
        telemetry_state = {
            'scope': 'live',
            'scope_mode': 'instance',
            'mail_instance_id': instance,
            'agents': [agent_row],
            'agents_calls': 0,
        }

        lock_waits = [0]
        if case == 'commit-lock-wait-reregistered':
            real_try_lock = submission.try_lock

            def delayed_lock(view):
                lock_waits[0] += 1
                if lock_waits[0] == 1:
                    agent_row['mail_agent_id'] = 18
                    return None
                return real_try_lock(view)

            monkeypatch.setattr(submission, 'try_lock', delayed_lock)

        class Resolver:
            def __init__(self, boundary):
                self.fresh = False

            def read(self, b, p, deadline, *, single_pane=False):
                assert b is bridge and p == '%3' and single_pane is True
                return {
                    'session': 'FixtureAgent',
                    'pane_id': '%3',
                    'incarnation': bridge._incarnation,
                    'birth': 'one',
                    'height': 24,
                }

            @contextlib.contextmanager
            def admission(self, row, deadline):
                events.append('admission')
                if self.read(row['bridge'], row['pane_id'], deadline, single_pane=row.get('ref') is not None) != row['proof']:
                    raise mobile.InputRefused('input_target_changed')
                yield row['proof']

        monkeypatch.setattr(mobile, 'PaneResolver', Resolver)

        async def writer(payload, *, before_first=None):
            if before_first is not None:
                before_first()
            writes.append(payload)
            reply(payload)
            if payload.startswith(b'paste-buffer'):
                if case == 'commit-post-paste-pre-enter-reregistered':
                    agent_row['mail_agent_id'] = 18
                elif case in {'commit-post-paste-pre-enter-project-scope', 'queue-post-paste-pre-submit-scope-drift'}:
                    telemetry_state['scope_mode'] = 'project'

        bridge._write_master = writer

        dash_app = web.Application()

        async def version_handler(request):
            return web.json_response({'api': 75, 'scope_mode': 'instance', 'mail_instance_id': instance})

        async def agents_handler(request):
            telemetry_state['agents_calls'] += 1
            events.append('agents')
            # For keys: targets(1), preview(2,3), handler-precheck(4) succeed; call 5 is inside confirmed_key _held_admission.
            # For interrupt: targets(1), preview(2,3), handler-precheck(4), initial-capture(5) succeed; call 6 is right before Escape write.
            if case == 'keys-pre-effect-reregistered' and telemetry_state['agents_calls'] >= 5:
                agent_row['mail_agent_id'] = 18
            elif case == 'interrupt-pre-effect-reregistered' and telemetry_state['agents_calls'] >= 6:
                agent_row['mail_agent_id'] = 18
            return web.json_response({
                'scope': telemetry_state['scope'],
                'scope_mode': telemetry_state['scope_mode'],
                'mail_instance_id': telemetry_state['mail_instance_id'],
                'agents': telemetry_state['agents'],
            })

        dash_app.router.add_get('/api/version', version_handler)
        dash_app.router.add_get('/api/agents', agents_handler)
        dash_runner = web.AppRunner(dash_app, access_log=None)
        await dash_runner.setup()
        dash_site = web.TCPSite(dash_runner, '127.0.0.1', 0)
        await dash_site.start()
        dash_port = dash_site._server.sockets[0].getsockname()[1]
        monkeypatch.setattr(ob, 'DASHBOARD_URL', f'http://127.0.0.1:{dash_port}')

        app = ob.create_app(Boundary(), mobile_input_enabled=True)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        app[ob.BRIDGE_MANAGER_KEY] = SimpleNamespace(states={'FixtureAgent': SimpleNamespace(bridge=bridge)})

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]

        try:
            async with ClientSession() as client:
                scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}

                async def post(op, fields=None, *, receipt=False):
                    hdrs = {
                        'Origin': f'http://127.0.0.1:{port}',
                        'Content-Type': 'application/json',
                        'X-ORRERY-Mobile-Contract': mobile.CONTRACT,
                        'X-ORRERY-Mobile-Instance-Identity': '1',
                    }
                    if receipt:
                        hdrs[mobile.RECEIPT_HEADER] = '1'
                    async with client.post(
                        f'http://127.0.0.1:{port}/_mobile/terminal/{op}',
                        data=json.dumps(dict(scope, **(fields or {}))),
                        headers=hdrs,
                    ) as resp:
                        return resp.status, await resp.json()

                st, cap = await post('capability')
                assert st == 200 and cap.get('instance_identity') is True
                scope['epoch'] = cap['epoch']
                st, listed = await post('targets', {'name': 'FixtureAgent', 'mail_instance_id': instance, 'mail_agent_id': 17})
                assert st == 200
                choice = listed['targets'][0]['choice']
                st, preview = await post('preview', {'choice': choice})
                assert st == 200
                rev = preview['target']['revision']

                if case == 'keys-pre-effect-reregistered':
                    st, result = await post('keys', {'choice': choice, 'revision': rev, 'key': 'enter'})
                    assert st == 200 and result['state'] == 'refused'
                    assert telemetry_state['agents_calls'] == 5
                    assert events == ['agents'] * 5
                    assert not any(w.startswith(b'send-keys') for w in writes)
                    return

                if case == 'interrupt-pre-effect-reregistered':
                    st, result = await post('interrupt', {'choice': choice, 'revision': rev})
                    assert st == 200 and result['state'] == 'refused'
                    assert telemetry_state['agents_calls'] >= 6 and events[-1] == 'agents'
                    assert events.count('admission') >= 1
                    assert not any(w.startswith(b'send-keys') for w in writes)
                    return

                if case == 'queue-post-paste-pre-submit-scope-drift':
                    st, result = await post('queue', {'action': 'queue', 'choice': choice, 'revision': rev, 'text': 'hello'})
                    assert st == 200 and result['state'] == 'unknown'
                    assert events[-1] == 'agents'
                    assert any(w.startswith(b'paste-buffer') for w in writes)
                    assert not any(w.startswith(b'send-keys') for w in writes)
                    return

                st, prepared = await post('prepare', {'choice': choice, 'revision': rev, 'text': 'hello'})
                assert st == 200
                st, committed = await post('commit', {'intent': prepared['intent'], 'confirmation': prepared['confirmation']}, receipt=True)
                assert st == 200
                assert not any(w.startswith(b'send-keys') for w in writes)
                if case == 'commit-lock-wait-reregistered':
                    assert lock_waits[0] >= 1 and events[-1] == 'agents'
                    assert committed['state'] == 'refused' and committed['error'] == 'input_target_changed'
                    assert not any(w.startswith(b'paste-buffer') for w in writes)
                else:
                    # Async registration verification always precedes synchronous pane admission.
                    first_admission = events.index('admission')
                    assert events[first_admission - 1] == 'agents' and events[-1] == 'agents'
                    assert any(w.startswith(b'paste-buffer') for w in writes)
                    assert committed['state'] == 'unknown' and committed['error'] == 'input_target_changed'
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await runner.cleanup()
            await dash_runner.cleanup()

    asyncio.run(scenario())


def test_legacy_strict_admission_queries_live_session_panes(tmp_path):
    import runpy
    import mobile_input as mobile

    telemetry_root = os.environ.get('ORRERY_TEST_TELEMETRY_ROOT')
    if not telemetry_root:
        pytest.skip('ORRERY_TEST_TELEMETRY_ROOT points at the telemetry checkout')
    telemetry = Path(telemetry_root).resolve()
    shared = runpy.run_path(str(telemetry / 'bin/lib/runtime_tmux.py'))
    bridge = bridge_fixture(tmp_path, name='FixtureAgent')
    bridge.panes['%3'] = PaneInfo('%3', '@1', '$2', '0', '0', 80, 24, True, 'Main', 'fixture')

    class Transport:
        path = tmp_path / 'fixture.sock'

        def public(self):
            return {
                'transport': 'legacy-default',
                'socket_path': str(self.path),
                'argv': ['fixture-tmux', '-S', str(self.path)],
                'server_pid': 44,
            }

        def command(self, *args, **kwargs):
            if args[:4] == ('list-panes', '-s', '-t', '=FixtureAgent'):
                return SimpleNamespace(
                    returncode=0,
                    stdout='$2\tFixtureAgent\t%3\t55\n$2\tFixtureAgent\t%4\t56\n',
                )
            assert args[:4] == ('display-message', '-p', '-t', '%3')
            return SimpleNamespace(returncode=0, stdout='$2\tFixtureAgent\t%3\t55\n')

    transport = Transport()
    original = shared['legacy_admission']

    def admitted(*args, **kwargs):
        return original(
            *args,
            **kwargs,
            api={'process_start': lambda *a, **kw: 'fixture-start'},
            proof_reader=lambda *a, **kw: [],
        )

    shared['legacy_admission'] = admitted
    shared['validate_socket'] = lambda path: (1, 2, os.getuid())
    boundary = SimpleNamespace(shared=shared, transport=transport, home=tmp_path, pin=transport.public())

    class Observer:
        def process(self, pid):
            return {'pid': pid, 'ppid': 1, 'uid': os.getuid(), 'comm': 'fixture', 'birth': 'fixture:boot:1'}

    resolver = mobile.PaneResolver(boundary, Observer())
    # Default read keeps pane selector so non-strict legacy sessions allow multiple panes.
    proof = resolver.read(bridge, '%3', time.monotonic() + 1)
    assert proof['pane_id'] == '%3'

    # Strict legacy admission checks session pane count directly even before bridge.panes refreshes.
    assert len(bridge.panes) == 1
    with pytest.raises(mobile.InputRefused, match='input_target_unavailable'):
        with resolver.admission({'bridge': bridge, 'pane_id': '%3', 'proof': proof, 'ref': {'mail_instance_id': 'a' * 32, 'mail_agent_id': 17}}, time.monotonic() + 1):
            pass


@pytest.mark.parametrize('case', [
    'other-accepted',
    'other-post-paste-reregistered',
    'multiple-after-select-scope-drift',
])
def test_legacy_instance_question_rechecks_before_every_subsequent_batch(tmp_path, monkeypatch, case):
    import orrery_backend as ob
    import mobile_input as mobile
    from aiohttp import ClientSession, web
    from reader_approval import ApprovalCoordinator
    from test_reader_approval import hermes_question

    class Boundary:
        shared = None
        transport = None
        home = tmp_path

    monkeypatch.setattr(ob, 'LegacyTargetBoundary', Boundary)
    instance = '01234567-89ab-cdef-0123-456789abcdef'

    def dsh_multiple(*, summary_checked=False, detailed_checked=True):
        s_mark = '◉' if summary_checked else '○'
        d_mark = '◉' if detailed_checked else '○'
        return (
            '    ─────────────▾  📋 Question 1/1   ─────────────\n'
            '    ◈ Reports\n'
            '    Which report?\n'
            f'    ❯{s_mark} Summary\n'
            '       Use the short report.\n'
            f'     {d_mark} Detailed\n'
            '       Use the complete report.\n'
            '     ✎ Custom answer： Type directly…\n'
            '    ↑/↓ select · Space multi-select · Ctrl+V paste · Type text to attach an answer · Enter submit · Esc\n'
            '    cancel · Ctrl+K to fold / click the header\n'
            '   108/131k 0.1%\n'
            '   esc to interrupt'
        )

    async def scenario():
        bridge = bridge_fixture(tmp_path, name='FixtureAgent')
        screen = {'text': dsh_multiple() if case == 'multiple-after-select-scope-drift' else hermes_question()}
        writes = []

        agent_row = {
            'name': 'FixtureAgent',
            'running': True,
            'retired': False,
            'retired_but_alive': False,
            'observation': {'state': 'observed'},
            'category': 'agent',
            'program': 'dsh' if case == 'multiple-after-select-scope-drift' else 'hermes',
            'provider': 'dsh' if case == 'multiple-after-select-scope-drift' else 'hermes',
            'mail_linked': True,
            'mail_instance_id': instance,
            'mail_agent_id': 17,
        }
        telemetry_state = {
            'scope': 'live',
            'scope_mode': 'instance',
            'mail_instance_id': instance,
            'agents': [agent_row],
        }

        class Resolver:
            def __init__(self, boundary):
                self.fresh = False

            def read(self, b, p, deadline, *, single_pane=False):
                assert b is bridge and p == '%3' and single_pane is True
                return {
                    'session': 'FixtureAgent',
                    'pane_id': '%3',
                    'incarnation': bridge._incarnation,
                    'birth': 'one',
                    'height': 24,
                }

        monkeypatch.setattr(mobile, 'PaneResolver', Resolver)

        async def preview_capture(*args, **kwargs):
            return SimpleNamespace(lines=screen['text'].splitlines())

        async def approval_capture(pane, *, styled=False):
            return {'identity': ('/tmp/fixture.sock', 42, '%3', 43), 'text': screen['text'], 'command': 'zsh'}

        async def approval_keys(pane, keys, *, proof=None, redraw=None):
            writes.append(keys)
            if case == 'multiple-after-select-scope-drift':
                if keys != ['Enter']:
                    screen['text'] = dsh_multiple(summary_checked=True, detailed_checked=False)
                    telemetry_state['scope_mode'] = 'project'
            else:
                if keys == ['4']:
                    screen['text'] = hermes_question(other=True, draft='\x1b[0;3mtype your answer here and press Enter\x1b[0m')
                elif keys and keys[0] == '-H':
                    screen['text'] = hermes_question(other=True, draft='custom answer')
                    if case == 'other-post-paste-reregistered':
                        agent_row['mail_agent_id'] = 18

        bridge.capture_mobile_preview = preview_capture
        bridge.approval_capture_locked = approval_capture
        bridge.approval_keys_locked = approval_keys
        bridge.approval_command_locked = lambda pane: asyncio.sleep(0, result='zsh')
        approvals = ApprovalCoordinator(bridge, harness_resolver=lambda pane: asyncio.sleep(0, result=agent_row['program']))

        dash_app = web.Application()

        async def version_handler(request):
            return web.json_response({'api': 75, 'scope_mode': 'instance', 'mail_instance_id': instance})

        async def agents_handler(request):
            return web.json_response({
                'scope': telemetry_state['scope'],
                'scope_mode': telemetry_state['scope_mode'],
                'mail_instance_id': telemetry_state['mail_instance_id'],
                'agents': telemetry_state['agents'],
            })

        dash_app.router.add_get('/api/version', version_handler)
        dash_app.router.add_get('/api/agents', agents_handler)
        dash_runner = web.AppRunner(dash_app, access_log=None)
        await dash_runner.setup()
        dash_site = web.TCPSite(dash_runner, '127.0.0.1', 0)
        await dash_site.start()
        monkeypatch.setattr(ob, 'DASHBOARD_URL', f'http://127.0.0.1:{dash_site._server.sockets[0].getsockname()[1]}')

        monkeypatch.setattr(ob, 'approval_coordinator', lambda req, b: approvals)
        app = ob.create_app(Boundary(), mobile_input_enabled=True)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        app[ob.BRIDGE_MANAGER_KEY] = SimpleNamespace(states={'FixtureAgent': SimpleNamespace(bridge=bridge)})

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]

        try:
            async with ClientSession() as client:
                scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}

                async def post(op, fields=None):
                    hdrs = {
                        'Origin': f'http://127.0.0.1:{port}',
                        'Content-Type': 'application/json',
                        'X-ORRERY-Mobile-Contract': mobile.CONTRACT,
                        'X-ORRERY-Mobile-Instance-Identity': '1',
                    }
                    if op in mobile.RECEIPT_OPERATIONS:
                        hdrs[mobile.RECEIPT_HEADER] = '1'
                    async with client.post(
                        f'http://127.0.0.1:{port}/_mobile/terminal/{op}',
                        data=json.dumps(dict(scope, **(fields or {}))),
                        headers=hdrs,
                    ) as resp:
                        return resp.status, await resp.json()

                st, cap = await post('capability')
                assert st == 200 and cap.get('instance_identity') is True
                scope['epoch'] = cap['epoch']
                st, listed = await post('targets', {'name': 'FixtureAgent', 'mail_instance_id': instance, 'mail_agent_id': 17})
                assert st == 200
                choice = listed['targets'][0]['choice']
                st, preview = await post('preview', {'choice': choice})
                assert st == 200 and 'question' in preview
                q_token = preview['question']['token']
                if case == 'multiple-after-select-scope-drift':
                    prep_fields = {'choice': choice, 'revision': preview['target']['revision'], 'text': 'Summary', 'question': {'token': q_token, 'choice': [1]}}
                else:
                    prep_fields = {'choice': choice, 'revision': preview['target']['revision'], 'text': 'custom answer', 'question': {'token': q_token, 'choice': 4}}
                st, prepared = await post('prepare', prep_fields)
                assert st == 200
                st, committed = await post('commit', {'intent': prepared['intent'], 'confirmation': prepared['confirmation']})
                assert st == 200
                if case == 'other-accepted':
                    assert committed['state'] == 'accepted'
                    assert [w[0] for w in writes] == ['4', '-H', 'Enter']
                elif case == 'other-post-paste-reregistered':
                    assert committed['state'] == 'unknown' and committed['error'] == 'input_target_changed'
                    assert [w[0] for w in writes] == ['4', '-H']
                    assert ['Enter'] not in writes
                else:
                    assert committed['state'] == 'unknown' and committed['error'] == 'input_target_changed'
                    assert len(writes) == 1 and ['Enter'] not in writes
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await runner.cleanup()
            await dash_runner.cleanup()

    asyncio.run(scenario())


@pytest.mark.parametrize('case', [
    'output-before-paste-reregistered',
    'screen-changed-before-key-reregistered',
])
def test_legacy_instance_redraw_retry_stops_safely_on_redraw_with_drift(tmp_path, monkeypatch, case):
    import orrery_backend as ob
    import mobile_input as mobile
    import pane_submission as submission
    from aiohttp import ClientSession, web

    class Boundary:
        shared = None
        transport = None
        home = tmp_path

    monkeypatch.setattr(ob, 'LegacyTargetBoundary', Boundary)
    instance = '01234567-89ab-cdef-0123-456789abcdef'

    async def scenario():
        bridge = bridge_fixture(tmp_path, name='FixtureAgent')
        reply = composer_replies(bridge, monkeypatch, preview='❯ ')
        writes = []
        agent_row = {
            'name': 'FixtureAgent',
            'running': True,
            'retired': False,
            'retired_but_alive': False,
            'observation': {'state': 'observed'},
            'category': 'agent',
            'program': 'codex',
            'provider': 'openai',
            'mail_linked': True,
            'mail_instance_id': instance,
            'mail_agent_id': 17,
        }
        telemetry_state = {
            'scope': 'live',
            'scope_mode': 'instance',
            'mail_instance_id': instance,
            'agents': [agent_row],
            'agents_calls': 0,
        }

        gen_state = {'layout': 0, 'output': 0, 'hook_on_key': False}
        monkeypatch.setattr(bridge, '_approval_generation', lambda pane: (gen_state['layout'], gen_state['output'], 0))

        if case == 'output-before-paste-reregistered':
            real_try_lock = submission.try_lock
            lock_calls = [0]

            def delayed_lock(view):
                lock_calls[0] += 1
                return None if lock_calls[0] == 1 else real_try_lock(view)

            monkeypatch.setattr(submission, 'try_lock', delayed_lock)

            def read_ready():
                # Advance output generation just before before_paste checks draft_revision.
                if lock_calls[0] >= 2 and gen_state['output'] == 0:
                    gen_state['output'] = 1
                    agent_row['mail_agent_id'] = 18

            monkeypatch.setattr(bridge, '_read_ready', read_ready)
        else:
            def read_ready():
                if gen_state['hook_on_key']:
                    gen_state['output'] = 1
                    agent_row['mail_agent_id'] = 18

            monkeypatch.setattr(bridge, '_read_ready', read_ready)

        admission_calls = [0]

        class Resolver:
            def __init__(self, boundary):
                self.fresh = False

            def read(self, b, p, deadline, *, single_pane=False):
                assert b is bridge and p == '%3' and single_pane is True
                return {
                    'session': 'FixtureAgent',
                    'pane_id': '%3',
                    'incarnation': bridge._incarnation,
                    'birth': 'one',
                    'height': 24,
                }

            @contextlib.contextmanager
            def admission(self, row, deadline):
                admission_calls[0] += 1
                yield row['proof']

        monkeypatch.setattr(mobile, 'PaneResolver', Resolver)

        async def writer(payload, *, before_first=None):
            if before_first is not None:
                before_first()
            writes.append(payload)
            reply(payload)
            if case == 'screen-changed-before-key-reregistered' and payload.startswith(b'paste-buffer'):
                gen_state['hook_on_key'] = True

        bridge._write_master = writer

        dash_app = web.Application()

        async def version_handler(request):
            return web.json_response({'api': 75, 'scope_mode': 'instance', 'mail_instance_id': instance})

        async def agents_handler(request):
            telemetry_state['agents_calls'] += 1
            return web.json_response({
                'scope': telemetry_state['scope'],
                'scope_mode': telemetry_state['scope_mode'],
                'mail_instance_id': telemetry_state['mail_instance_id'],
                'agents': telemetry_state['agents'],
            })

        dash_app.router.add_get('/api/version', version_handler)
        dash_app.router.add_get('/api/agents', agents_handler)
        dash_runner = web.AppRunner(dash_app, access_log=None)
        await dash_runner.setup()
        dash_site = web.TCPSite(dash_runner, '127.0.0.1', 0)
        await dash_site.start()
        monkeypatch.setattr(ob, 'DASHBOARD_URL', f'http://127.0.0.1:{dash_site._server.sockets[0].getsockname()[1]}')

        app = ob.create_app(Boundary(), mobile_input_enabled=True)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        app[ob.BRIDGE_MANAGER_KEY] = SimpleNamespace(states={'FixtureAgent': SimpleNamespace(bridge=bridge)})

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, '127.0.0.1', 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]

        try:
            async with ClientSession() as client:
                scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}

                async def post(op, fields=None):
                    hdrs = {
                        'Origin': f'http://127.0.0.1:{port}',
                        'Content-Type': 'application/json',
                        'X-ORRERY-Mobile-Contract': mobile.CONTRACT,
                        'X-ORRERY-Mobile-Instance-Identity': '1',
                    }
                    if op in mobile.RECEIPT_OPERATIONS:
                        hdrs[mobile.RECEIPT_HEADER] = '1'
                    async with client.post(
                        f'http://127.0.0.1:{port}/_mobile/terminal/{op}',
                        data=json.dumps(dict(scope, **(fields or {}))),
                        headers=hdrs,
                    ) as resp:
                        return resp.status, await resp.json()

                st, cap = await post('capability')
                assert st == 200 and cap.get('instance_identity') is True
                scope['epoch'] = cap['epoch']
                st, listed = await post('targets', {'name': 'FixtureAgent', 'mail_instance_id': instance, 'mail_agent_id': 17})
                assert st == 200
                choice = listed['targets'][0]['choice']
                st, preview = await post('preview', {'choice': choice})
                assert st == 200
                st, prepared = await post('prepare', {'choice': choice, 'revision': preview['target']['revision'], 'text': 'hello'})
                assert st == 200
                before_agents = telemetry_state['agents_calls']
                st, committed = await post('commit', {'intent': prepared['intent'], 'confirmation': prepared['confirmation']})
                assert st == 200
                assert not any(w.startswith(b'send-keys') for w in writes)
                if case == 'output-before-paste-reregistered':
                    assert not any(w.startswith(b'paste-buffer') for w in writes)
                    assert committed['state'] == 'refused' and committed['error'] == 'editor-changed'
                    # Initial capture (1) + pre-paste (1); no extra retry admission.
                    assert admission_calls[0] == 2 and telemetry_state['agents_calls'] - before_agents == 3
                else:
                    assert any(w.startswith(b'paste-buffer') for w in writes)
                    assert committed['state'] == 'unknown' and committed['error'] == 'screen-changed-before-key'
                    # Initial capture (1) + paste (1) + Enter attempt (1); no in-admission retry_submit_key.
                    assert admission_calls[0] == 3 and telemetry_state['agents_calls'] - before_agents == 4
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await runner.cleanup()
            await dash_runner.cleanup()

    asyncio.run(scenario())


def test_fresh_capability_unchanged_even_with_instance_identity_header():
    import mobile_input as mobile

    async def scenario():
        async def get_bridge(name, ref=None):
            return None

        async def instance_identity():
            return '01234567-89ab-cdef-0123-456789abcdef'

        coordinator = mobile.InputCoordinator(
            SimpleNamespace(fresh=True),
            get_bridge,
            enabled=True,
            instance_identity=instance_identity,
        )
        cap = await coordinator.request(
            'capability',
            dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='a' * 32),
            instance_identity_capability=True,
        )
        assert cap['api'] == 34 and cap['supported'] == 'fresh-managed-pane'
        assert 'instance_identity' not in cap

    asyncio.run(scenario())
