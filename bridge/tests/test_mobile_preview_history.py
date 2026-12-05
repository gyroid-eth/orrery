"""Phone terminal preview: viewport-sized tails and paged history."""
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


async def _post(session, origin, mobile, path, payload, *, preview=None):
    headers = {'Origin': origin, 'X-ORRERY-Mobile-Contract': mobile.CONTRACT,
               'Content-Type': 'application/json'}
    if preview is not None:
        headers['X-ORRERY-Mobile-Preview'] = preview
    async with session.post(origin + '/_mobile/terminal/' + path,
                            data=json.dumps(payload), headers=headers) as response:
        body = await response.read()
        return response.status, json.loads(body)


def test_bounded_capture_uses_before_as_a_history_row_offset(tmp_path, monkeypatch):
    async def scenario():
        import control_server
        bridge = bridge_fixture(tmp_path)
        monkeypatch.setattr(control_server, 'admit_command', lambda *a, **kw: None)
        writes = []
        bridge._abort_mobile_stream = lambda: None
        async def writer(payload):
            writes.append(payload)
        bridge._write_master = writer
        task = asyncio.create_task(bridge.capture_mobile_preview(
            '%3', 24, deadline=time.monotonic() + 1, max_lines=40, before=7))
        while not writes:
            await asyncio.sleep(0)
        assert f'-S {24 - 40 - 7}'.encode() in writes[0]
        assert f'-E {24 - 1 - 7}'.encode() in writes[0]
        bridge._handle_line('%begin 10 4 0')
        bridge._handle_line('earlier')
        bridge._handle_line('%end 10 4 0')
        assert (await task).lines == ['earlier']
    asyncio.run(scenario())


def test_preview_pages_earlier_rows_and_reports_the_top(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        calls = []
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            calls.append((max_lines, before))
            rows = [f'row{n}' for n in range(0, 50)]
            start = max(0, len(rows) - before - max_lines)
            end = len(rows) - before
            return SimpleNamespace(lines=rows[start:end])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                first = await _post(session, origin, mobile, 'preview',
                                    dict(scope, choice=choice, lines=20, before=0), preview='20/16384')
                assert first[0] == 200
                first = first[1]
                assert first['text'].splitlines() == [f'row{n}' for n in range(30, 50)]
                assert first['before'] == 20 and first['at_top'] is False

                earlier = await _post(session, origin, mobile, 'preview',
                                      dict(scope, choice=choice, lines=20, before=first['before']),
                                      preview='20/16384')
                assert earlier[0] == 200
                earlier = earlier[1]
                assert earlier['text'].splitlines() == [f'row{n}' for n in range(10, 30)]
                assert earlier['before'] == 40 and earlier['at_top'] is False

                oldest = await _post(session, origin, mobile, 'preview',
                                     dict(scope, choice=choice, lines=20, before=earlier['before']),
                                     preview='20/16384')
                assert oldest[0] == 200
                oldest = oldest[1]
                assert oldest['text'].splitlines() == [f'row{n}' for n in range(0, 10)]
                assert oldest['before'] == 50 and oldest['at_top'] is True
                assert calls == [(20, 0), (20, 20), (20, 40)]
    asyncio.run(scenario())


def test_preview_stops_before_prepending_when_the_pane_changes_mid_read(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            version = 1
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, version=self.version)
        resolver = Resolver()
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            if before:
                resolver.version = 2
                return SimpleNamespace(lines=['must not be prepended'])
            return SimpleNamespace(lines=['tail'])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(resolver, get_bridge, enabled=True)
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                _, first = await _post(session, origin, mobile, 'preview',
                                       dict(scope, choice=choice, before=0), preview='20/16384')
                status, refused = await _post(session, origin, mobile, 'preview',
                                              dict(scope, choice=choice, before=first['before']),
                                              preview='20/16384')
                assert status == 403 and refused['error'] == 'input_unavailable'
                assert coordinator.choices[choice]['proof']['version'] == 1
    asyncio.run(scenario())


@pytest.mark.parametrize('preview,lines,size', [
    ('20/16384', 20, 16384),
    ('200/16384', 200, 16384),
    (None, 20, 16384),
])
def test_preview_capacity_comes_from_the_header_and_stays_bounded(tmp_path, preview, lines, size):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        seen = []
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            seen.append(max_lines)
            return SimpleNamespace(lines=['row'])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                fields = dict(scope, choice=choice)
                if preview is None:
                    fields.update(lines=lines, bytes=size)
                status, value = await _post(session, origin, mobile, 'preview', fields,
                                            preview=preview)
                assert status == 200
                assert (value['max_lines'], value['max_bytes']) == (lines, size)
                assert seen == [lines]
    asyncio.run(scenario())


@pytest.mark.parametrize('preview,fields', [
    ('0/16384', {}),
    ('201/16384', {}),
    ('20/16385', {}),
    ('20/3', {}),
    ('20/16384/1', {}),
    ('20/16384', {'before': -1}),
    ('20/16384', {'before': 100001}),
    ('20/16384', {'lines': 0}),
    ('20/16384', {'lines': 201}),
    ('20/16384', {'bytes': 0}),
    ('20/16384', {'bytes': 3}),
    ('20/16384', {'bytes': 16385}),
    ('20/16384', {'history_size': -1}),
    ('20/16384', {'history_size': '10'}),
])
def test_preview_rejects_unbounded_capacity_or_history(tmp_path, preview, fields):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            return SimpleNamespace(lines=['row'])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                status, value = await _post(session, origin, mobile, 'preview',
                                            dict(scope, choice=choice, **fields), preview=preview)
                assert status == 403 and value['error'] in {'input_unavailable', 'input_request_denied'}
    asyncio.run(scenario())


def test_preview_before_beyond_history_clamps_like_tmux(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            # tmux clamps both ends to line 0; it does not return [].
            return SimpleNamespace(lines=['line1', 'line2'] if not before else ['line0'])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                _, first = await _post(session, origin, mobile, 'preview',
                                       dict(scope, choice=choice, lines=2, before=0),
                                       preview='20/16384')
                assert first['before'] == 2 and first['at_top'] is False
                status, oldest = await _post(session, origin, mobile, 'preview',
                                             dict(scope, choice=choice, lines=2, before=100),
                                             preview='20/16384')
                assert status == 200
                assert oldest['text'] == 'line0'
                assert oldest['before'] == 101 and oldest['at_top'] is True
    asyncio.run(scenario())


def test_preview_rows_counts_wrapped_wide_and_blank_rows():
    import mobile_input as mobile
    assert mobile.preview_rows([], 80) == 0
    assert mobile.preview_rows([''], 80) == 1
    assert mobile.preview_rows(['x' * 81], 80) == 2
    assert mobile.preview_rows(['界' * 41], 80) == 2
    assert mobile.preview_rows(['a', 'b'], 80) == 2


def test_preview_cursor_and_top_count_wrapped_screen_rows(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, width=5, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            if before:
                return SimpleNamespace(lines=['old'])
            return SimpleNamespace(lines=['a' * 10, 'b' * 10])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, lines=4, before=0))
        assert first['at_top'] is False
        assert first['before'] == 4
        older = await coordinator.request('preview', dict(base, choice=choice, lines=4,
                                                          before=first['before']))
        assert older['text'] == 'old'
        assert older['at_top'] is True
        coordinator.close()

    asyncio.run(scenario())


def test_preview_byte_truncation_keeps_at_top_false(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, width=80, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            return SimpleNamespace(lines=['界' * 40 for _ in range(199)])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, lines=200,
                                                          bytes=16384, before=0))
        lines = first['text'].splitlines()
        assert first['truncated'] is True
        assert first['at_top'] is False
        assert first['before'] == len(lines) < 199
        coordinator.close()
    asyncio.run(scenario())


def test_preview_rows_use_pane_cells_before_tab_and_mask():
    import mobile_input as mobile
    text, _, _, rows = mobile.preview_text(['\t' + 'x' * 800], max_lines=1,
                                           max_bytes=16384, width=80)
    assert text == 'x' * 800 and rows == [11]
    text, _, _, rows = mobile.preview_text(['token=x'], max_lines=1,
                                           max_bytes=16384, width=10)
    assert text == 'token=[redacted]' and rows == [1]


def test_preview_history_size_moves_cursor_for_new_output(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        bridge._pane_history_sizes['%3'] = 10
        calls = []
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, width=80, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            calls.append(before)
            return SimpleNamespace(lines=['r'] * 20)
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, lines=20, before=0))
        assert first['history_size'] == 10 and first['before'] == 20
        bridge._pane_history_sizes['%3'] = 12
        second = await coordinator.request('preview', dict(base, choice=choice, lines=20,
                                                           before=20, history_size=10))
        assert calls == [0, 22]
        assert second['history_size'] == 12 and second['before'] == 42
        bridge._pane_history_sizes['%3'] = 8
        third = await coordinator.request('preview', dict(base, choice=choice, lines=20,
                                                          before=20, history_size=12))
        assert calls[-1] == 16
        assert third['before'] == 36
        coordinator.close()
    asyncio.run(scenario())


def test_preview_duplicate_limit_header_is_denied(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            return SimpleNamespace(lines=['row'])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        from aiohttp import ClientSession
        async with _serve(mobile, coordinator) as origin:
            async with ClientSession() as session:
                scope = _scope(mobile)
                _, capability = await _post(session, origin, mobile, 'capability', scope)
                scope['epoch'] = capability['epoch']
                _, listed = await _post(session, origin, mobile, 'targets',
                                        dict(scope, name='FixtureCurie'))
                choice = listed['targets'][0]['choice']
                headers = [('Origin', origin), ('X-ORRERY-Mobile-Contract', mobile.CONTRACT),
                           ('Content-Type', 'application/json'),
                           ('X-ORRERY-Mobile-Preview', '20/16384'),
                           ('X-ORRERY-Mobile-Preview', '20/16384')]
                payload = dict(scope, choice=choice, before=0)
                async with session.post(origin + '/_mobile/terminal/preview',
                                        data=json.dumps(payload), headers=headers) as response:
                    assert response.status == 403
    asyncio.run(scenario())


def test_preview_tiny_budget_advances_when_no_row_fits(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, width=80, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            return SimpleNamespace(lines=['😀😀'])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, lines=1,
                                                          bytes=4, before=0))
        assert first['text'] == '' and first['truncated'] is True
        assert first['before'] == 1 and first['at_top'] is False
        coordinator.close()
    asyncio.run(scenario())


def test_preview_capture_accepts_wide_cjk_rows(tmp_path, monkeypatch):
    async def scenario():
        import control_server
        bridge = bridge_fixture(tmp_path)
        monkeypatch.setattr(control_server, 'admit_command', lambda *a, **kw: None)
        writes = []
        bridge._abort_mobile_stream = lambda: None
        async def writer(payload):
            writes.append(payload)
        bridge._write_master = writer
        task = asyncio.create_task(bridge.capture_mobile_preview(
            '%3', 24, deadline=time.monotonic() + 1, max_lines=200))
        while not writes:
            await asyncio.sleep(0)
        bridge._handle_line('%begin 10 4 0')
        for _ in range(200):
            bridge._handle_line('界' * 220)
        bridge._handle_line('%end 10 4 0')
        result = await task
        assert len(result.lines) == 200 and result.overflow is False
    asyncio.run(scenario())


def test_preview_json_truncation_keeps_at_top_false(tmp_path):
    import mobile_input as mobile

    async def scenario():
        bridge = bridge_fixture(tmp_path)
        class Resolver:
            def read(self, current, pane, deadline):
                return dict(session='FixtureCurie', pane_id=pane, incarnation=current._incarnation,
                            height=24, width=80, version=1)
        async def get_bridge(name):
            return bridge if name == bridge.config.session else None
        async def capture(pane, height, *, deadline, max_lines=40, before=0):
            return SimpleNamespace(lines=['"' * 80 for _ in range(199)])
        bridge.capture_mobile_preview = capture
        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        base = dict(contract=mobile.CONTRACT, owner='preview-fixture@example.invalid',
                    reader_epoch='a' * 32, epoch=coordinator.epoch)
        listed = await coordinator.request('targets', dict(base, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        first = await coordinator.request('preview', dict(base, choice=choice, lines=200,
                                                          bytes=16384, before=0))
        assert first['truncated'] is True
        assert first['at_top'] is False
        assert first['before'] == len(first['text'].splitlines()) < 199
        coordinator.close()
    asyncio.run(scenario())
