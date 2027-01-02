"""The mobile key operation sends only a fixed, verified tmux key."""
import asyncio
import contextlib
import time
from types import SimpleNamespace

import pytest

from test_mobile_input import bridge_fixture


def coordinator(tmp_path):
    import mobile_input as mobile
    bridge = bridge_fixture(tmp_path)
    writes = []

    async def writer(payload):
        writes.append(payload)
        for future in list(bridge._pending_blocks):
            if not future.done():
                future.set_result(SimpleNamespace(ok=True))

    bridge._write_master = writer

    async def capture(*a, **kw):
        return SimpleNamespace(lines=['terminal line'])

    bridge.capture_mobile_preview = capture
    async def observe(args, **kwargs):
        return ['terminal line'], bridge._approval_generation('%3')
    bridge._approval_command_locked = observe

    class Resolver:
        def read(self, b, p, deadline):
            assert b is bridge and p == '%3'
            return {'session': 'FixtureCurie', 'pane_id': '%3',
                    'incarnation': bridge._incarnation, 'height': 24}

        @contextlib.contextmanager
        def admission(self, row, deadline):
            assert self.read(row['bridge'], row['pane_id'], deadline) == row['proof']
            yield row['proof']

    async def get_bridge(name):
        return bridge if name == 'FixtureCurie' else None

    return mobile, bridge, writes, mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)


def test_keys_sends_whitelisted_tmux_name(tmp_path):
    async def scenario():
        mobile, bridge, writes, c = coordinator(tmp_path)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        cap = await c.request('capability', scope)
        scope['epoch'] = cap['epoch']
        listed = await c.request('targets', dict(scope, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        preview = await c.request('preview', dict(scope, choice=choice))
        result = await c.request('keys', dict(scope, choice=choice,
                                              revision=preview['target']['revision'], key='enter'))
        assert result['state'] == 'accepted' and result['key'] == 'enter'
        assert len(writes) == 1 and b'send-keys' in writes[0] and b'Enter' in writes[0]
        assert b'\r' not in writes[0] and b'\x1b' not in writes[0]
        c.close()

    asyncio.run(scenario())


@pytest.mark.asyncio
@pytest.mark.parametrize('selected', ['/logout','/login','/new','/quit','/exit','/clear'])
@pytest.mark.parametrize('exact', [True,False])
async def test_enter_checks_visible_command(tmp_path, selected, exact):
    mobile, bridge, writes, c = coordinator(tmp_path)
    scope = dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='b'*32)
    scope['epoch'] = (await c.request('capability', scope))['epoch']
    choice = (await c.request('targets', dict(scope, name='FixtureCurie')))['targets'][0]['choice']
    preview = await c.request('preview', dict(scope, choice=choice))
    draft = selected if exact else selected[:4] if selected.startswith('/log') else selected[:-1]
    async def observe(args, **kwargs):
        if args[0]=='capture-pane':
            return [f'\x1b[1;7m› {selected}  Account or session\x1b[0m', '', '› '+draft], bridge._approval_generation('%3')
        return [f'/tmp/fixture.sock\t100\t%3\t200\t2\t0\t{len(draft)+2}\t1\tcodex']
    bridge._approval_command_locked = observe
    payload = dict(scope,choice=choice,revision=preview['target']['revision'],key='enter')
    if exact:
        assert (await c.request('keys',payload))['state']=='accepted'
        assert len(writes)==1 and b'Enter' in writes[0]
    else:
        with pytest.raises(mobile.InputRefused,match='input_command_mismatch'):
            await c.request('keys',payload)
        assert not writes
    c.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('output', ['https://example.invalid/issues/new', '  /new  example in output'])
async def test_enter_ignores_redrawing_output_with_command_paths(tmp_path, output):
    mobile, bridge, writes, c = coordinator(tmp_path)
    async def observe(args, **kwargs):
        if args[0]=='capture-pane':
            return [output, '/new_dir', '› ok'], (0, 0)
        bridge._approval_revisions['%3'] = 1
        return ['/tmp/fixture.sock\t100\t%3\t200\t2\t0\t4\t1\tcodex']
    bridge._approval_command_locked = observe
    assert not await mobile._unsafe_enter(bridge, '%3')
    c.close()


def test_unknown_key_is_refused_before_any_write(tmp_path):
    async def scenario():
        mobile, bridge, writes, c = coordinator(tmp_path)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        cap = await c.request('capability', scope)
        scope['epoch'] = cap['epoch']
        listed = await c.request('targets', dict(scope, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        preview = await c.request('preview', dict(scope, choice=choice))
        with pytest.raises(mobile.InputRefused):
            await c.request('keys', dict(scope, choice=choice,
                                         revision=preview['target']['revision'], key='C-c'))
        assert not writes
        c.close()

    asyncio.run(scenario())


def test_key_names_match_the_telemetry_contract():
    import ast
    import os
    import re
    from pathlib import Path
    import mobile_input as mobile

    root = os.environ.get('ORRERY_TELEMETRY_ROOT')
    if not root:
        pytest.skip('ORRERY_TELEMETRY_ROOT points at the telemetry checkout')
    source = (Path(root) / 'dashboard/mobile_input.py').read_text()
    match = re.search(r'^KEYS=(\{[^}]*\})', source, re.MULTILINE)
    assert match, 'telemetry KEYS declaration is missing'
    assert set(ast.literal_eval(match[1])) == set(mobile.KEYS) | set(mobile.WHEEL_KEYS)
