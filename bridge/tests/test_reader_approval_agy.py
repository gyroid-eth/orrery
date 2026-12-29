"""Antigravity's screen authorizes a terminal link, without a response token."""
import asyncio
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import mobile_input as mobile
import orrery_backend as backend
from conversation_readers import agy_normalize
from question_screen import agy_approval_candidate
from reader_approval import parse_screen
from test_mobile_input import bridge_fixture, phone_approval_http


CASES = {case['id']: case['active'] for case in json.loads(
    (Path(__file__).parent / 'fixtures/agy_approval_captures.json').read_text())['cases']}
FOOTER_CUT = CASES['agy-command'].split('\n\n  ↑/↓ Navigate', 1)[0]
NARROW_STATUS_FOOTER = '\n'.join(row for row in CASES['agy-narrow-command'].splitlines()
                                 if not row.strip().startswith('↑/↓ Navigate'))
NARROW_FOOTER_CUT = NARROW_STATUS_FOOTER.rsplit('\n', 1)[0] + '\nesc to cancel'


@pytest.mark.parametrize('screen', [
    CASES['agy-command'], CASES['agy-narrow-command'], CASES['agy-command-status-footer'],
    CASES['agy-command'].replace(' · ctrl+g', ' ·\nctrl+g'),
    FOOTER_CUT, FOOTER_CUT + '\n  ↑/↓ Navigate · tab Amend',
    FOOTER_CUT.replace('Run this command?', 'Run this comm…'),
    FOOTER_CUT.split('Run this command?\n', 1)[1],
    NARROW_STATUS_FOOTER, NARROW_FOOTER_CUT,
    # Antigravity 1.6 counts the waiting conversations at the end of this row.
    CASES['agy-command-status-footer'].rstrip('\n') + ' · ⚑ 1 needs you · alt+[ agents',
    NARROW_FOOTER_CUT + '     ⚑ 1 needs you · alt+[ agents',
])
def test_recognizes_native_terminal_only_cues(screen):
    assert parse_screen(screen, 'agy', 'agy') is None
    assert agy_approval_candidate(screen)
    assert not agy_approval_candidate(screen + '\nReady.\n')


def test_stale_approval_above_a_new_numbered_menu_is_not_a_candidate():
    current = '\nWhich report?\n> 1. Summary\n  2. Detailed\nesc to cancel'
    assert not agy_approval_candidate(NARROW_FOOTER_CUT + current)


def test_antigravity_history_never_projects_an_actionable_pending_call():
    record = dict(step_index=2, type='PLANNER_RESPONSE', source='MODEL',
                  created_at='2026-12-01T01:00:00Z',
                  tool_calls=[dict(name='run_command', args={'command': 'printf fixture'})])
    assert not agy_normalize(dict(record, status='WAITING_FOR_APPROVAL'))
    _, event = agy_normalize(dict(record, status='DONE'))[0]
    assert event['step']['phase'] == 'complete'
    assert event['step']['status'] == 'observed'


async def preview_agy(tmp_path, monkeypatch, screen):
    name = 'SampleAgent'
    bridge = bridge_fixture(tmp_path, name)
    pane = '%3'

    class Resolver:
        def read(self, current, selected, deadline):
            assert current is bridge and selected == pane
            return {'session': name, 'pane_id': pane, 'incarnation': bridge._incarnation, 'height': 24}

        @contextlib.contextmanager
        def admission(self, row, deadline):
            yield row['proof']

    async def roster(request):
        return {'agents': [dict(name=name, program='antigravity-cli', provider='google', running=True)]}

    async def record(*args):
        pytest.fail('Antigravity must not consult a recorded-call resolver for authorization')

    async def capture(*args, **kwargs):
        return SimpleNamespace(lines=screen.splitlines())

    async def approval_capture(selected, **kwargs):
        assert selected == pane
        return dict(text=screen, command='agy', identity=['$2', pane, 11])

    async def no_keys(*args, **kwargs):
        pytest.fail('Terminal review must not send keys')

    async def get_bridge(selected):
        return bridge if selected == name else None

    monkeypatch.setattr(backend, 'conversation_live_agents', roster)
    monkeypatch.setattr(backend, 'approval_record', record)
    bridge.capture_mobile_preview = capture
    bridge.approval_capture_locked = approval_capture
    bridge.approval_keys_locked = no_keys
    approvals = backend.approval_coordinator(object(), bridge)
    coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True, approval_for=lambda _: approvals)
    scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
    async with phone_approval_http(coordinator) as request:
        scope['epoch'] = (await request('capability', scope))['epoch']
        target = (await request('targets', dict(scope, name=name)))['targets'][0]
        query = dict(scope, choice=target['choice'])
        preview = await request('preview', query)
        assert preview['target']['name'] == name
        assert preview['target']['pane_label'] == target['pane_label']
        assert preview['target']['revision']
        assert 'Run this command?' in preview['text']
        assert preview['approval']['state'] == 'terminal'
        assert preview['approval']['title'] == 'Run this command?'
        assert preview['approval']['body'] == ''
        assert 'token' not in preview['approval'] and 'choices' not in preview['approval']
        assert 'question' not in preview and not approvals.tokens
        forged = dict(query, revision=preview['target']['revision'], text='Yes',
                      question={'token': 'a' * 32, 'choice': 1})
        assert await request('prepare', forged, status=403) == {'error': 'input_unavailable'}
    coordinator.close()
    return preview


@pytest.mark.parametrize('screen', [
    CASES['agy-command'], CASES['agy-command-status-footer'],
    CASES['agy-command'].replace('> 1. Yes', '  1. Yes'),
    FOOTER_CUT, NARROW_FOOTER_CUT,
], ids=['complete', 'clipped', 'no-selection-marker', 'footer-cut', 'narrow-footer-cut'])
def test_normal_phone_preview_links_the_current_pane_without_enabling_approval(tmp_path, monkeypatch, screen):
    asyncio.run(preview_agy(tmp_path, monkeypatch, screen))
