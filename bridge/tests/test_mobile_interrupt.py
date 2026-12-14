"""The phone stop button rides the verified pane composer, never a raw Escape."""
import asyncio
import contextlib
import shlex
import threading
import time
from types import SimpleNamespace

import pytest

from test_mobile_input import bridge_fixture, composer_replies

make_bridge = bridge_fixture


@pytest.mark.parametrize('suffix', [
    '',
    '\n• Queued follow-up inputs\n  ? 1 question\n    ⇧← to answer',
    '\n• Queued follow-up inputs\n  ↳ Check this\n    ⇧← edit last queued message',
    ' · Running hooks',
    '\n• Queued follow-up inputs\n  ? 12 questions\n    ⇧← to answer',
    '\n• Queued follow-up inputs\n  ? 1 question\n    shift+← to answer',
    '\n  └ Tip: Use /archive to archive the current session.\n• Queued follow-up inputs\n  ? 1 question\n    ⇧← to answer',
])
def test_confirmed_mobile_interrupt_writes_one_verified_escape(tmp_path, monkeypatch, suffix):
    async def scenario():
        bridge = make_bridge(tmp_path)
        rows = ('• Working (1s • esc to interrupt)' + suffix).splitlines()
        reply = composer_replies(bridge, monkeypatch, working=[*rows, ''])
        writes = []
        held = threading.Event()
        claimed = []
        escapes = asyncio.Event()

        @contextlib.contextmanager
        def admission(deadline):
            held.set()
            try:
                yield {'session': 'FixtureCurie', 'pane_id': '%3',
                       'incarnation': bridge._incarnation}
            finally:
                held.clear()

        async def writer(payload):
            writes.append(payload)
            if b'Escape' in payload:
                assert bridge._write_lock.locked(), 'the key shares the composer write lock'
                assert held.is_set(), 'target admission must cover the key write'
                escapes.set()
            reply(payload)

        bridge._write_master = writer

        def claim():
            claimed.append(True)
            return True

        task = asyncio.create_task(bridge.send_confirmed_interrupt(
            '%3', admission=admission, valid=lambda: True, claim=claim,
            deadline=time.monotonic() + 2))
        await asyncio.wait_for(escapes.wait(), 1)
        assert await task == 'accepted'
        assert len(claimed) == 1 and not held.is_set()
        assert [shlex.split(payload.decode()) for payload in writes
                if payload.startswith(b'send-keys')] == [['send-keys', '-t', '%3', 'Escape']]
        assert not any(payload.startswith(b'paste-buffer') for payload in writes)
        assert not bridge._pending_blocks and not bridge._write_lock.locked()

    asyncio.run(scenario())


@pytest.mark.parametrize('case', ['invalidated', 'expired'])
def test_confirmed_mobile_interrupt_never_writes_after_the_proof_is_lost(tmp_path, monkeypatch, case):
    async def scenario():
        bridge = make_bridge(tmp_path)
        reply = composer_replies(bridge, monkeypatch)
        writes = []
        valid = [True]

        @contextlib.contextmanager
        def admission(deadline):
            yield {'session': 'FixtureCurie', 'pane_id': '%3',
                   'incarnation': bridge._incarnation}

        async def writer(payload):
            writes.append(payload)
            if case == 'invalidated':
                valid[0] = False
            reply(payload)

        bridge._write_master = writer
        deadline = time.monotonic() + (-.1 if case == 'expired' else .3)
        assert await bridge.send_confirmed_interrupt(
            '%3', admission=admission, valid=lambda: valid[0],
            claim=lambda: True, deadline=deadline) == 'refused'
        assert not any(b'Escape' in payload for payload in writes)
        assert not bridge._pending_blocks and not bridge._write_lock.locked()

    asyncio.run(scenario())


def coordinator(tmp_path):
    import mobile_input as mobile
    bridge = bridge_fixture(tmp_path)
    calls = []

    async def interrupt(pane_id, **options):
        assert options['valid']() and options['claim']()
        with options['admission'](time.monotonic() + 1):
            calls.append(pane_id)
        return 'accepted'

    bridge.send_confirmed_interrupt = interrupt

    async def capture(*args, **kwargs):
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

    return mobile, calls, mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)


def test_interrupt_needs_the_preview_revision_and_sends_once(tmp_path):
    async def scenario():
        mobile, calls, c = coordinator(tmp_path)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid',
                 'reader_epoch': 'b' * 32}
        scope['epoch'] = (await c.request('capability', scope))['epoch']
        listed = await c.request('targets', dict(scope, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        preview = await c.request('preview', dict(scope, choice=choice))

        with pytest.raises(mobile.InputRefused):
            await c.request('interrupt', dict(scope, choice=choice, revision='d' * 64))
        assert calls == []

        result = await c.request('interrupt', dict(
            scope, choice=choice, revision=preview['target']['revision']))
        assert result['state'] == 'accepted'
        assert result['target']['choice'] == choice
        assert result['target']['revision'] == preview['target']['revision']
        assert calls == ['%3']
        c.close()

    asyncio.run(scenario())


@pytest.mark.parametrize('outcome,expected', [
    ('accepted', 'accepted'), ('refused', 'refused'), ('unknown', 'unknown'), ('sent', 'accepted')])
def test_interrupt_response_only_exposes_the_three_operator_states(tmp_path, outcome, expected):
    async def scenario():
        mobile, _, c = coordinator(tmp_path)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid',
                 'reader_epoch': 'b' * 32}
        scope['epoch'] = (await c.request('capability', scope))['epoch']
        listed = await c.request('targets', dict(scope, name='FixtureCurie'))
        choice = listed['targets'][0]['choice']
        preview = await c.request('preview', dict(scope, choice=choice))
        bridge = c.choices[choice]['bridge']

        async def interrupt(pane_id, **options):
            assert options['claim']()
            return outcome

        bridge.send_confirmed_interrupt = interrupt
        result = await c.request('interrupt', dict(
            scope, choice=choice, revision=preview['target']['revision']))
        assert result['state'] == expected
        c.close()

    asyncio.run(scenario())


@pytest.mark.parametrize('initially_running', [False, True])
def test_interrupt_refuses_idle_or_finished_turn(tmp_path, monkeypatch, initially_running):
    async def scenario():
        import pane_submission as submission
        from dataclasses import replace
        bridge = make_bridge(tmp_path)
        reply = composer_replies(bridge, monkeypatch)
        writes = []
        actual_frame = submission.frame
        captures = 0

        def frame(*args):
            nonlocal captures
            view = actual_frame(*args)
            captures += 1
            return replace(view, running=initially_running and captures == 1)

        monkeypatch.setattr(submission, 'frame', frame)

        @contextlib.contextmanager
        def admission(deadline):
            yield {'session': 'FixtureCurie', 'pane_id': '%3',
                   'incarnation': bridge._incarnation}

        async def writer(payload):
            writes.append(payload)
            reply(payload)

        bridge._write_master = writer
        result = await bridge.send_confirmed_interrupt(
            '%3', admission=admission, valid=lambda: True, claim=lambda: True,
            deadline=time.monotonic() + 2)
        assert result == 'refused'
        assert not any(b'Escape' in payload for payload in writes)

    asyncio.run(scenario())
