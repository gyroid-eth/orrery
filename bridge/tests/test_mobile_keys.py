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
