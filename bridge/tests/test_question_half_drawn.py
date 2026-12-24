"""A frame read while the question is being drawn does not make its answer expire."""
import asyncio
from types import SimpleNamespace

import pytest

import mobile_input as mobile
from reader_approval import ApprovalCoordinator
from test_reader_approval import Bridge
from test_reader_question_check import OTHER, QUESTIONS

HALF = 'Would you like to run'


@pytest.mark.parametrize('harness', list(QUESTIONS))
@pytest.mark.parametrize('case', ['desktop-check', 'phone-check', 'at-send', 'after-review', 'replaced', 'closed', 'asked-again', 'left-behind'])
def test_a_phone_answer_survives_a_half_drawn_frame_but_not_another_question(tmp_path, monkeypatch, harness, case):
    async def run():
        bridge, screen, answers, half = Bridge(tmp_path), QUESTIONS[harness], [], []
        pane = next(iter(bridge.panes))
        bridge.screen = screen
        bridge.config.session = 'FixtureCurie'
        bridge.panes = {pane: SimpleNamespace(window_index=0, pane_index=0, height=24)}
        capture = ApprovalCoordinator._capture

        async def once_half(self, pane):
            snapshot = await capture(self, pane)
            return dict(snapshot, text=half.pop()) if half else snapshot

        async def keys(self, pane, snapshot, question, choice, keys, raw, valid, *, check=None):
            answers.append((question['body'], choice, raw.decode()))

        async def resolved(_):
            return harness

        async def preview(*_, **__):
            return SimpleNamespace(lines=bridge.screen.splitlines())

        async def ordinary(*_, **__):
            pytest.fail('the answer reached the ordinary composer')

        async def get_bridge(_):
            return bridge

        monkeypatch.setattr(ApprovalCoordinator, '_capture', once_half)
        monkeypatch.setattr(ApprovalCoordinator, '_question_keys', keys)
        bridge.capture_mobile_preview, bridge.send_confirmed_input = preview, ordinary
        approval = ApprovalCoordinator(bridge, harness_resolver=resolved)

        class Resolver:
            def read(self, *_):
                return dict(pane_id=pane, height=24)

        phone = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True, approval_for=lambda _: approval)
        scope = dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='b' * 32)
        scope['epoch'] = (await phone.request('capability', scope))['epoch']
        target = (await phone.request('targets', dict(scope, name='FixtureCurie')))['targets'][0]
        shown = await phone.request('preview', dict(scope, choice=target['choice']))

        async def disturb():
            if case in ('desktop-check', 'after-review'):
                half.append(HALF)
                assert (await approval.inspect(pane, object()))['state'] == 'terminal'
                assert (await approval.inspect(pane, object()))['state'] == 'ready'
            elif case == 'phone-check':
                half.append(HALF)
                nonlocal shown
                previous, shown = shown, await phone.request('preview', dict(scope, choice=target['choice']))
                assert shown['question'] == previous['question']
            elif case == 'left-behind':
                # The question closed, but a numbered line someone sent still looks like a menu.
                bridge.screen = 'Response received\n❯ 1. Update the note'
                seen = ['question' in await phone.request('preview', dict(scope, choice=target['choice']))
                        for _ in range(3)]
                assert seen == [True, False, False]
            elif case == 'replaced':
                bridge.screen = screen.replace('Which report?', 'Which place?')
            elif case in ('closed', 'asked-again'):
                bridge.screen = 'Response received'
                assert (await approval.inspect(pane, object()))['state'] == 'none'
                if case == 'asked-again':
                    bridge.screen = screen

        if case != 'after-review':
            await disturb()
        if case == 'left-behind':
            # An ordinary message is accepted again.
            assert (await phone.request('prepare', dict(scope, choice=target['choice'], text='my own words',
                                                        revision=shown['target']['revision'])))['state'] == 'prepared'
            phone.close()
            return
        prepared = await phone.request('prepare', dict(
            scope, choice=target['choice'], revision=shown['target']['revision'], text='my own words',
            question=dict(token=shown['question']['token'], choice=OTHER[harness])))
        if case == 'after-review':
            await disturb()
        if case == 'at-send':
            half.append(HALF)
        state = (await phone.request('commit', dict(scope, intent=prepared['intent'],
                                                    confirmation=prepared['confirmation'])))['state']
        phone.close()
        kept = case in ('desktop-check', 'phone-check', 'at-send', 'after-review')
        assert answers == ([('Which report?', OTHER[harness], 'my own words')] if kept else [])
        assert state == ('accepted' if kept else 'refused')
    asyncio.run(run())
