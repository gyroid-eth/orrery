"""Phone terminal preview: legacy tail and stable paging snapshots."""
import asyncio
import contextlib
import json
import time
from types import SimpleNamespace

import pytest

from test_mobile_input import bridge_fixture


def _scope(mobile, epoch=None):
    value = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                 reader_epoch='a' * 32)
    if epoch is not None:
        value['epoch'] = epoch
    return value


@contextlib.asynccontextmanager
async def _serve(mobile, coordinator):
    from aiohttp import web
    app = web.Application()
    mobile.install_routes(app, coordinator)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, '127.0.0.1', 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        yield f'http://127.0.0.1:{port}'
    finally:
        await runner.cleanup()


async def _post(session, origin, mobile, path, payload, *, preview=None, extra_headers=()):
    headers = [('Origin', origin), ('X-ORRERY-Mobile-Contract', mobile.CONTRACT),
               ('Content-Type', 'application/json'), *extra_headers]
    if preview is not None:
        headers.append(('X-ORRERY-Mobile-Preview', preview))
    async with session.post(origin + '/_mobile/terminal/' + path,
                            data=json.dumps(payload), headers=headers) as response:
        body = await response.read()
        return response.status, json.loads(body)


class _Resolver:
    def __init__(self, **facts):
        self.version = 1
        self.facts = dict(height=24, width=80, version=self.version, **facts)

    def read(self, current, pane, deadline):
        return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                    **self.facts)


def _coordinator(mobile, bridge, resolver):
    async def get_bridge(name):
        return bridge if name == bridge.config.session else None
    return mobile.InputCoordinator(resolver, get_bridge, enabled=True)


def _apply_tail(bridge, lines, calls=None):
    async def capture(pane, height, *, deadline, max_lines=40):
        if calls is not None:
            calls.append(max_lines)
        return SimpleNamespace(lines=list(lines))
    bridge.capture_mobile_preview = capture


def _apply_snapshot(bridge, lines, calls=None):
    async def capture(pane, *, deadline):
        if calls is not None:
            calls.append(pane)
        return SimpleNamespace(lines=list(lines))
    bridge.capture_mobile_snapshot = capture


def test_snapshot_capture_reads_from_history_start(tmp_path, monkeypatch):
    async def scenario():
        import control_server
        bridge = bridge_fixture(tmp_path)
        monkeypatch.setattr(control_server, 'admit_command', lambda *a, **kw: None)
        writes = []
        bridge._abort_mobile_stream = lambda: None
        async def writer(payload):
            writes.append(payload)
        bridge._write_master = writer
        task = asyncio.create_task(bridge.capture_mobile_snapshot(
            '%3', deadline=time.monotonic() + 1))
        while not writes:
            await asyncio.sleep(0)
        assert b'capture-pane' in writes[0] and b'-S -' in writes[0]
        bridge._handle_line('%begin 10 4 0')
        bridge._handle_line('history')
        bridge._handle_line('%end 10 4 0')
        assert (await task).lines == ['history']
    asyncio.run(scenario())


def test_tail_keeps_legacy_suffix_and_reports_history(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        calls = []
        _apply_tail(bridge, ['x' * 8000], calls)
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        bridge._pane_history_sizes['%3'] = 0
        tail = await coordinator.request('preview', dict(base, choice=choice, lines=40, bytes=6144))
        assert tail['history'] is False
        assert 'snapshot' not in tail and 'offset' not in tail
        assert tail['truncated'] is True
        assert len(tail['text'].encode('utf-8')) == 6144
        assert tail['text'].endswith('x' * 100)
        bridge._pane_history_sizes['%3'] = 1
        tail = await coordinator.request('preview', dict(base, choice=choice, lines=40, bytes=6144))
        assert tail['history'] is True
        # A relay that sends only the legacy body keeps its old reply shape.
        plain = await coordinator.request('preview', dict(base, choice=choice))
        assert 'history' not in plain
        assert calls == [40, 40, 40]
        coordinator.close()
    asyncio.run(scenario())


def test_snapshot_pages_adjacent_lines_and_survives_new_output(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        source = [f'line{n}' for n in range(100)]
        calls = []
        _apply_snapshot(bridge, source, calls)
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, offset=10, lines=10))
        assert first['text'].splitlines() == [f'line{n}' for n in range(80, 90)]
        assert first['offset'] == 20 and first['at_top'] is False and first['clipped'] is False
        snapshot = first['snapshot']
        # New output, clear-history or a full history limit must not move the
        # page: it comes from the copy taken at the first press.
        source[:] = [f'new{n}' for n in range(50)]
        second = await coordinator.request('preview', dict(base, choice=choice,
                                                           snapshot=snapshot, offset=20, lines=10))
        assert second['snapshot'] == snapshot
        assert second['text'].splitlines() == [f'line{n}' for n in range(70, 80)]
        assert second['offset'] == 30
        source.clear()
        third = await coordinator.request('preview', dict(base, choice=choice,
                                                          snapshot=snapshot, offset=30, lines=10))
        assert third['text'].splitlines() == [f'line{n}' for n in range(60, 70)]
        assert third['offset'] == 40
        assert calls == ['%3']
        coordinator.close()
    asyncio.run(scenario())


def test_unknown_snapshot_rebuilds_at_offset_zero(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        source = [f'line{n}' for n in range(100)]
        calls = []
        _apply_snapshot(bridge, source, calls)
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, offset=10, lines=10))
        old = first['snapshot']
        rebuilt = await coordinator.request('preview', dict(base, choice=choice, snapshot='0' * 32,
                                                            offset=50, lines=10))
        assert rebuilt['snapshot'] != old
        assert rebuilt['text'].splitlines() == [f'line{n}' for n in range(90, 100)]
        assert rebuilt['offset'] == 10 and rebuilt['at_top'] is False
        assert calls == ['%3', '%3']
        coordinator.close()
    asyncio.run(scenario())


def test_snapshot_reports_at_top_and_clipped(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        calls = []
        _apply_snapshot(bridge, [f'line{n}' for n in range(30)], calls)
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        page = await coordinator.request('preview', dict(base, choice=choice, offset=25, lines=10))
        assert page['text'].splitlines() == [f'line{n}' for n in range(0, 5)]
        assert page['offset'] == 30 and page['at_top'] is True
        assert page['clipped'] is False
        coordinator.close()
    asyncio.run(scenario())


def test_snapshot_drops_oldest_lines_when_over_the_copy_limit(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        lines = [f'{n:04d}' + 'x' * 996 for n in range(400)]
        calls = []
        _apply_snapshot(bridge, lines, calls)
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        page = await coordinator.request('preview', dict(base, choice=choice, offset=0, lines=10))
        assert page['clipped'] is True
        stored = coordinator.choices[choice]['snapshot']['lines']
        assert len(stored) < 400 and stored[0] != '0000' + 'x' * 996
        coordinator.close()
    asyncio.run(scenario())


def test_snapshot_single_long_line_returns_a_nonempty_tail(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        calls = []
        _apply_snapshot(bridge, ['x' * 20000], calls)
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        page = await coordinator.request('preview', dict(base, choice=choice, offset=0,
                                                          lines=10, bytes=4096))
        assert page['text'] == 'x' * 4096
        assert page['truncated'] is True and page['offset'] == 1 and page['at_top'] is True
        assert page['clipped'] is False
        coordinator.close()
    asyncio.run(scenario())


def test_snapshot_rejects_a_changed_pane_mid_paging(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        resolver = _Resolver()
        _apply_snapshot(bridge, [f'line{n}' for n in range(20)])
        coordinator = _coordinator(mobile, bridge, resolver)
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, offset=5, lines=5))
        resolver.facts["version"] = 2
        with pytest.raises(mobile.InputRefused):
            await coordinator.request('preview', dict(base, choice=choice,
                                                       snapshot=first['snapshot'], offset=10, lines=5))
        coordinator.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('fields', [
    {'offset': -1},
    {'offset': 1.5},
    {'offset': 1000001},
    {'snapshot': 'x'},
    {'snapshot': 'g' * 32},
    {'bytes': 3},
])
def test_preview_rejects_invalid_snapshot_offset_or_bytes(tmp_path, fields):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        _apply_snapshot(bridge, ['row'])
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        with pytest.raises(mobile.InputRefused):
            await coordinator.request('preview', dict(base, choice=choice, **fields))
        coordinator.close()
    asyncio.run(scenario())


def test_preview_rejects_duplicate_limit_header(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        _apply_tail(bridge, ['row'])
        coordinator = _coordinator(mobile, bridge, _Resolver())
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                status, _ = await _post(session, origin, mobile, 'preview',
                                        dict(scope, choice=choice, offset=0),
                                        extra_headers=(('X-ORRERY-Mobile-Preview', '20/16384'),
                                                       ('X-ORRERY-Mobile-Preview', '20/16384')))
                assert status == 403
    asyncio.run(scenario())


def test_tail_and_page_shapes_are_distinct(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        _apply_tail(bridge, ['tail'])
        _apply_snapshot(bridge, ['old'])
        coordinator = _coordinator(mobile, bridge, _Resolver())
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        tail = await coordinator.request('preview', dict(base, choice=choice, lines=40, bytes=6144))
        page = await coordinator.request('preview', dict(base, choice=choice, offset=1, lines=1))
        assert 'history' in tail and 'snapshot' not in tail and 'offset' not in tail
        assert {'snapshot', 'offset', 'at_top', 'clipped'} <= set(page)
        assert 'history' not in page and 'before' not in page and 'history_size' not in page
        coordinator.close()
    asyncio.run(scenario())
