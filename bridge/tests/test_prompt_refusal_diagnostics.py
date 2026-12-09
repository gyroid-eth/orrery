import json
from types import SimpleNamespace

import pytest

import orrery_backend as backend


PRIVATE_TEXT = 'private prompt /Users/example/private-draft'
INPUT_STATE = {
    'draft': 'unavailable',
    'editor': 'claude',
    'waiting': False,
    'selected': False,
    'redrawing': True,
    'bracketed': True,
    'pane_in_mode': False,
    'cursor_row': 18,
    'cursor_column': 2,
    'screen_rows': 24,
}


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['editor-not-ready', 'editor-not-empty', 'editor-changed'])
async def test_prompt_refusal_logs_input_state_without_exposing_it_in_receipt(tmp_path, capsys, reason):
    replies = []

    async def reply(value):
        replies.append(value)

    async def refuse(pane, text, *, diagnostics=None, valid=None):
        assert valid()
        assert pane == '%1' and text == PRIVATE_TEXT
        diagnostics.update(reason=reason, input_state={
            **INPUT_STATE, 'screen': PRIVATE_TEXT, 'path': PRIVATE_TEXT,
        })
        return 'refused'

    peer = SimpleNamespace(send_json=reply)
    manager = backend.SessionBridgeManager('tmux', history_dir=tmp_path)
    manager.states['Fixture'] = SimpleNamespace(bridge=SimpleNamespace(
        panes={'%1': object()}, submit_prompt=refuse, _closed=False,
        clients=(peer,), _incarnation='a' * 32,
        config=SimpleNamespace(session='Fixture', tmux_bin='tmux'),
    ))
    await manager.handle_message(peer, {'Fixture'}, {
        'type': 'submit-prompt', 'session': 'Fixture', 'paneId': '%1',
        'incarnation': 'a' * 32, 'inputAck': '1:5', 'data': PRIVATE_TEXT,
    })

    output = capsys.readouterr()
    assert not output.out and PRIVATE_TEXT not in output.err
    record = json.loads(output.err.removeprefix('[orrery action] '))
    record.pop('timestamp')
    assert record == {
        'operation': 'submit-prompt', 'recipient': 'Fixture', 'status': 'refused',
        'confirmed': False, 'reason': reason, 'input_state': INPUT_STATE,
    }
    assert replies == [{
        'type': 'input-ack', 'id': '1:5', 'paneId': '%1',
        'status': 'refused', 'reason': reason,
    }]


@pytest.mark.parametrize('input_state', [
    None,
    PRIVATE_TEXT,
    [PRIVATE_TEXT],
    {
        'draft': PRIVATE_TEXT, 'editor': PRIVATE_TEXT,
        'waiting': 1, 'selected': PRIVATE_TEXT, 'redrawing': None,
        'bracketed': PRIVATE_TEXT, 'cursor_row': 1.5,
        'cursor_column': True, 'screen_rows': -1, 'screen': PRIVATE_TEXT,
    },
])
def test_invalid_input_diagnostics_preserve_legacy_log_without_private_text(capsys, input_state):
    backend.log_agent_action('submit-prompt', 'Fixture', 'refused', 'editor-not-ready',
                             input_state=input_state)
    output = capsys.readouterr()
    assert not output.out and PRIVATE_TEXT not in output.err
    record = json.loads(output.err.removeprefix('[orrery action] '))
    record.pop('timestamp')
    assert record == {
        'operation': 'submit-prompt', 'recipient': 'Fixture', 'status': 'refused',
        'confirmed': False, 'reason': 'editor-not-ready',
    }


def test_input_diagnostics_keep_unknown_editor_and_paste_mode_as_null(capsys):
    backend.log_agent_action('submit-prompt', 'Fixture', 'refused', 'editor-not-ready',
                             input_state={
                                 'draft': 'empty', 'editor': None, 'bracketed': None,
                                 'cursor_row': 0, 'cursor_column': 0, 'screen_rows': 0,
                                 'selected': {'text': PRIVATE_TEXT},
                             })
    output = capsys.readouterr()
    assert PRIVATE_TEXT not in output.err
    assert json.loads(output.err.removeprefix('[orrery action] '))['input_state'] == {
        'draft': 'empty', 'editor': None, 'bracketed': None,
        'cursor_row': 0, 'cursor_column': 0, 'screen_rows': 0,
    }
