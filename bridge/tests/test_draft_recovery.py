"""Confirm receipts come from the actual local/phone/remote submission paths."""
import contextlib
import json
import shlex

import pytest
import control_server as control
import pane_submission as submission
import test_prompt_readiness_retry as fixture

RULE = '─' * 100
LAYOUT = {
    'claude': ([RULE], '❯ ', [RULE]),
    'codex': ([], '› ', ['', '  GPT-6.2-Sol high · Context 32% left']),
    'hermes': ([' ☤ fixture-model │ 2K/20K', RULE], '❯ ', [RULE]),
    'dsh': ([RULE], '│ ❯ ', [RULE]),
    'agy': ([RULE], '> ', [RULE, 'Gemini 4 Argon · high']),
}


@pytest.mark.asyncio
@pytest.mark.parametrize('route', ['cockpit', 'mobile', 'remote'])
@pytest.mark.parametrize('editor', LAYOUT)
@pytest.mark.parametrize('long', [False, True])
@pytest.mark.parametrize('sent', [False, True])
async def test_leftover(monkeypatch, tmp_path, route, editor, long, sent):
    monkeypatch.setenv('AGENTSTACK_RUNTIME_DIR', str(tmp_path))
    text = 'Example' * (200 if long else 1)
    monkeypatch.setattr(fixture, 'TEXT', text)
    rig = fixture.ComposerFixture(monkeypatch, tmp_path, ['empty'])
    bridge = rig.bridge
    bridge._session_created = 123
    upper, glyph, lower = LAYOUT[editor]

    def current():
        row = len(upper)
        draft = text if rig.pasted else ''
        col = len(glyph+draft)
        state = f'4:100:%1:$1:@0:200:{row}:{col}:2000:24:0:0:0'
        meta = f'/tmp/fixture.sock\t100\t%1\t200\t{row}\t0\t{col}\t1\t{editor}\t0\t{state}'
        return meta, [*upper, glyph+draft, *lower]

    rig.current = current
    async def leave(data, *, before_first=None):
        if shlex.split(data.decode())[0] != 'if-shell':
            return await rig.write(data, before_first=before_first)
        if not sent:
            raise BlockingIOError()
        before_first()
        for _ in range(2):
            pending = bridge._pending_blocks.popleft()
            bridge._bounded_blocks.pop(pending)
            pending.set_result(control.CommandResult(ok=True, lines=[]))

    monkeypatch.setattr(bridge, '_write_master', leave)
    if route == 'cockpit':
        status, details = await rig.submit()
    else:
        @contextlib.contextmanager
        def admit(_):
            yield dict(session='Fixture', pane_id='%1', incarnation=bridge._incarnation)
        if route == 'remote':
            async def verify(_):
                pass
            admit.before_admission = verify
            admit.registration = {'mail_instance_id': 'abc', 'mail_agent_id': 1}
        details = {}
        status = await bridge.send_confirmed_input('%1', text, admission=admit,
            valid=lambda: True, claim=lambda: True, diagnostics=details)
    assert status != 'accepted' and rig.effects.count('paste-buffer') == 1, details
    path, = (tmp_path/'draft-recovery-v1').glob('*.json')
    row = json.loads(path.read_text())
    assert row['tries'] == int(sent) and bool(row['registration']) == (route == 'remote')
    receipt = submission._core.DraftReceipt(path, row)
    assert receipt.matches(submission.frame(*current(), '%1'))
    for changed in ('人'+text, text+'人'):
        meta, lines = current()
        lines[len(upper)] = glyph+changed
        assert not receipt.matches(submission.frame(meta, lines, '%1'))
