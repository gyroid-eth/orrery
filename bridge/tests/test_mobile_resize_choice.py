"""A phone that never sends its size keeps its pane when the terminal is resized elsewhere."""
import asyncio
from types import SimpleNamespace

import pytest

import mobile_input as mobile
from test_mobile_input import bridge_fixture


@pytest.mark.parametrize('change', ['width', 'height', 'process', 'session'])
def test_only_a_resize_keeps_the_choice(tmp_path, change):
    async def run():
        bridge = bridge_fixture(tmp_path)
        proof = dict(session='FixtureCurie', session_id='$2', pane_id='%3', incarnation=bridge._incarnation,
                     pane_pid=10, pane_birth='first', height=24, width=80)

        class Resolver:
            def read(self, *_):
                return dict(proof)

        async def capture(*_, **__):
            return SimpleNamespace(lines=['ready'])

        async def get_bridge(_):
            return bridge

        bridge.capture_mobile_preview = capture
        phone = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True)
        scope = dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='b' * 32)
        scope['epoch'] = (await phone.request('capability', scope))['epoch']
        choice = (await phone.request('targets', dict(scope, name='FixtureCurie')))['targets'][0]['choice']
        first = (await phone.request('preview', dict(scope, choice=choice)))['target']
        proof.update({'width': dict(width=120), 'height': dict(height=30), 'process': dict(pane_birth='second'),
                      'session': dict(session_id='$3')}[change])
        # Input checked against the old screen is refused in every case.
        with pytest.raises(mobile.InputRefused, match='input_target_changed'):
            await phone.request('prepare', dict(scope, choice=choice, revision=first['revision'], text='words'))
        if change in ('process', 'session'):
            with pytest.raises(mobile.InputRefused, match='input_target_changed'):
                await phone.request('preview', dict(scope, choice=choice))
        else:
            second = (await phone.request('preview', dict(scope, choice=choice)))['target']
            assert second['choice'] == choice and second['revision'] != first['revision']
            prepared = await phone.request('prepare', dict(scope, choice=choice, revision=second['revision'], text='words'))
            assert prepared['state'] == 'prepared'
        phone.close()
    asyncio.run(run())
