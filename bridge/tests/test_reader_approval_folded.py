"""Folded Claude Bash dialogs are completed only from the real record."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from reader_approval import ApprovalCoordinator, parse_permission_screen, permission_matches

RULE = '-' * 64
HEAD = ["cat > /tmp/work/apply.sh <<'EOF'", 'set -e', 'mkdir -p /tmp/work/out']
HIDDEN = ['echo line%d' % number for number in range(1, 17)]
TAIL = ['EOF', "timeout 40 ssh -o BatchMode=yes host 'bash -l -s' < /tmp/work/apply.sh 2>&1 | grep -v '^\\*\\*'", 'echo done']
COMMAND = '\n'.join(HEAD + HIDDEN + TAIL)
WRAPPED_TAIL = ['EOF', "timeout 40 ssh -o BatchMode=yes host 'bash -l -s' <", "/tmp/work/apply.sh 2>&1 | grep -v '^\\*\\*'", 'echo done']


def screen(*, folded=True, hook=True, command=None):
    command = command or (HEAD + ['...'] + TAIL)
    rows = [' Bash command', RULE]
    for line in command:
        if line.startswith('timeout 40') and ' /tmp/work/apply.sh' in line:
            head, rest = line.split(' /tmp/work/apply.sh', 1)
            rows += [' | ' + head, ' | /tmp/work/apply.sh' + rest]
        else:
            rows.append(' | ' + line)
    rows.append(RULE)
    if hook:
        rows += [' | Hook PreToolUse:Bash requires confirmation for this command:',
                 ' | Update the generated fixture.……確認が要ります。',
                 ' [settings] settings.json to update hooks']
        rows.append('')
    rows += [' Do you want to proceed?', ' ❯ 1. Yes', '   2. No']
    if folded:
        rows.append(' ↑ 16 more lines')
    rows.append(' Esc to cancel · Tab to amend')
    return '\n'.join(rows)


FOLDED = screen()
COMPLETE = screen(folded=False).replace(' | ...\n', '')


class Bridge:
    def __init__(self, text=FOLDED, record=None, history_dir=None):
        self.config = SimpleNamespace(session='Fixture', session_created=1, history_dir=history_dir)
        self._incarnation = 'bridge-one'
        self._write_lock = asyncio.Lock()
        self._closed = False
        self.master_fd = 1
        self.panes = {'%1': True}
        self.screen = text
        self.command = 'claude'
        self.record = record
        self.writes = []
        self.calls = 0

    async def approval_capture_locked(self, pane):
        return {'text': self.screen, 'command': self.command,
                'identity': ['$1', '%1', '123', '80', '24', '0', '1']}

    async def approval_keys_locked(self, pane, keys, proof=None):
        self.writes.append(keys)

    async def resolver(self, pane, partial):
        self.calls += 1
        return self.record


def ready_record(body=COMMAND):
    return dict(state='ready', name='Bash', body=body, summary='Bash · cat >', digest='raw-digest')


def inspect(record, text=FOLDED):
    async def run():
        bridge = Bridge(text=text, record=record)
        return bridge, await ApprovalCoordinator(bridge, record_resolver=bridge.resolver).inspect('%1', 'peer')
    return asyncio.run(run())


CLAUDE_HINT = 'tab to amend · esc to cancel'
REPORT_HINT = 'tab to amend · ctrl+x r to report unwanted prompt · esc to cancel'
LABELS = ['Yes', 'Yes, and always allow access to /fixture/workspace from this project',
          'Yes, and switch to auto mode · auto mode handles these prompts for you', 'No']
BASH_MENU = '\n'.join(['─' * 100, ' Bash command', ' Create a fixture and list the directory', '',
                       '╌' * 100, ' touch fixture.txt && ls', '╌' * 100, '', ' Do you want to proceed?',
                       ' ❯ 1. Yes', '   2. ' + LABELS[1], '   3. ' + LABELS[2], '   4. No', ''])


@pytest.mark.parametrize('folded,footer', [(False, CLAUDE_HINT), (True, REPORT_HINT)])
@pytest.mark.parametrize('choice', [1, 2, 3, 4])
def test_claude_bash_approval_with_cancel_last(tmp_path, folded, footer, choice):
    async def run():
        if folded:
            menu = FOLDED.replace('   2. No', '   2. ' + LABELS[1] + '\n   3. ' + LABELS[2] + '\n   4. No')
            text = menu.replace('Esc to cancel · Tab to amend', footer)
            record = ready_record()
        else:
            text = BASH_MENU + '\n ' + footer
            record = dict(ready_record('touch fixture.txt && ls'), description='Create a fixture and list the directory')
        bridge = Bridge(text, record, tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        assert view['state'] == 'ready' and view['kind'] == 'permission'
        assert view['folded'] is folded and view['body'] == record['body']
        assert [item['label'] for item in view['choices']] == LABELS
        result = await coordinator.answer('%1', 'peer', view['token'], choice, 'bash-answer')
        assert result['state'] == 'sent'
        assert bridge.writes == [['Down'] * (choice - 1) + ['Enter']]
    asyncio.run(run())


CAUTION = ["Claude Code can't be sure it read this command the way the shell will, so it can't rule out a dangerous removal.",
           "Read the command, and don't go ahead if you can't tell what it does."]
COUNTDOWN = '⚠ Claude Code will automatically block this request in %s, to avoid holding up an unattended session'
NOTED_COMMAND = 'for x in ${(f)files}; do\n  echo "== $x"\ndone'


def noted(*notes):
    """Claude Code 2.1.358 prints its own notes between the command and the prompt."""
    rows = ['─' * 100, ' Bash command', ' List the fixture files', '', '╌' * 100]
    rows += [' │ ' + row for row in NOTED_COMMAND.splitlines()] + [' │', '╌' * 100, '', *notes, '']
    return '\n'.join(rows + [' Do you want to proceed?', ' ❯ 1. Yes', '   2. No', '', ' ' + CLAUDE_HINT])


def test_claude_notes_below_the_command_are_shown_and_answered(tmp_path):
    caution = [' │ ' + row for row in CAUTION]
    async def run():
        bridge = Bridge(noted(*caution, ' ' + COUNTDOWN % '1:57'),
                        dict(ready_record(NOTED_COMMAND), description='List the fixture files'), tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        assert view['state'] == 'ready' and view['body'] == NOTED_COMMAND
        assert view['reason'] == ' '.join(CAUTION) + '\n' + (COUNTDOWN % '').replace(' in ,', ',')
        # Only the time left changed: the shown request can still be answered.
        bridge.screen = noted(*caution, ' ' + COUNTDOWN % '0:58')
        result = await coordinator.answer('%1', 'peer', view['token'], 2, 'noted-answer')
        assert result['state'] == 'sent' and bridge.writes == [['Down', 'Enter']]
    asyncio.run(run())


@pytest.mark.parametrize('before,after', [((), CAUTION), (CAUTION, ()), (CAUTION, (*CAUTION, COUNTDOWN % '1:57'))])
def test_a_note_that_comes_or_goes_needs_a_new_look(tmp_path, before, after):
    async def run():
        bridge = Bridge(noted(*before), dict(ready_record(NOTED_COMMAND), description='List the fixture files'), tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        bridge.screen = noted(*after)
        result = await coordinator.answer('%1', 'peer', view['token'], 2, 'noted-answer')
        assert view['state'] == 'ready' and result['state'] == 'changed' and bridge.writes == []
        shown = await coordinator.inspect('%1', 'peer')
        assert shown['state'] == 'ready' and shown['token'] != view['token'] and shown['reason'] != view['reason']
    asyncio.run(run())


@pytest.mark.parametrize('notes,ready', [
    ([' │ ' + row for row in CAUTION], True),
    ([' ' + COUNTDOWN % '2:00'], True),
    ([' ' + COUNTDOWN % '0:00'], True),
    ([' ' + COUNTDOWN % '9:99'], False),
    ([' ' + COUNTDOWN % 'a moment'], False),
    ([' │ ' + CAUTION[0]], False),
    ([' │ ' + row for row in CAUTION] + [' │ …'], False),
    ([' ' + COUNTDOWN % '1:57', ' ...'], False),
    ([' │ ' + row for row in CAUTION] + [' │ rm -rf fixture'], False),
    ([' ' + COUNTDOWN % '1:57', ' echo later'], False),
])
def test_only_complete_known_notes_leave_the_command(notes, ready):
    record = dict(ready_record(NOTED_COMMAND), description='List the fixture files')
    assert inspect(record, noted(*notes))[1]['state'] == ('ready' if ready else 'terminal')


@pytest.mark.parametrize('footer', [
    'tab to amend', 'tab to amend · unknown · esc to cancel',
    'Esc to cancel · Tab to amend · Tab to amend', 'esc to cancel · Esc to cancel',
    'One-time Yes only: places not shown · ' + CLAUDE_HINT,
    'Example: ' + CLAUDE_HINT, CLAUDE_HINT + '\n Response received',
])
def test_claude_bash_needs_a_complete_known_footer(footer):
    assert parse_permission_screen(BASH_MENU + '\n ' + footer, 'claude', 'claude') is None


def test_folded_shape_has_hidden_middle_hook_and_wrapped_tail():
    value = parse_permission_screen(FOLDED, 'claude', 'claude')
    assert value['folded'] is True and value['tool'] == 'Bash'
    assert value['hook'].endswith('確認が要ります。')
    assert value['visible'][:3] == HEAD and value['visible'][-4:] == [
        'EOF', "timeout 40 ssh -o BatchMode=yes host 'bash -l -s' <",
        "/tmp/work/apply.sh 2>&1 | grep -v '^\\*\\*'", 'echo done']
    assert value['visible'][3] == 'EOF'  # the middle 16 lines and the '...' row are absent


def test_matching_record_shows_full_command_and_hook_reason():
    bridge, view = inspect(ready_record())
    assert view['state'] == 'ready' and view['kind'] == 'permission'
    assert view['body'] == COMMAND and view['reason'] == 'Update the generated fixture.……確認が要ります。'
    assert [choice['label'] for choice in view['choices']] == ['Yes', 'No']
    assert bridge.calls == 1


@pytest.mark.parametrize('record,message', [
    (None, 'unavailable'),
    ({'state': 'multiple'}, 'more than one'),
    ({'state': 'none'}, 'no pending'),
    (ready_record('echo pre\n' + COMMAND), 'does not match'),
    (ready_record(COMMAND + '\necho post'), 'does not match'),
    (ready_record(COMMAND.replace('echo done', 'echo changed')), 'does not match'),
])
def test_uncertain_or_unpinned_record_keeps_buttons_disabled(record, message):
    bridge, view = inspect(record)
    assert view['state'] == 'terminal' and message in view['message']
    assert not view.get('token') and not view.get('choices')


def test_wrapped_tail_is_joined_before_anchoring():
    value = parse_permission_screen(FOLDED, 'claude', 'claude')
    assert permission_matches(value, ready_record())
    assert not permission_matches(value, ready_record(COMMAND.replace("grep -v '^\\*\\*'", "grep -v '^#'")))


def test_quoted_complete_dialog_is_not_an_approval():
    assert parse_permission_screen('Example of a previous approval screen:\n' + COMPLETE, 'claude', 'claude') is None


def test_complete_dialog_requires_a_matching_record():
    bridge, view = inspect(None, text=COMPLETE)
    assert view['state'] == 'terminal' and 'unavailable' in view['message']
    bridge, view = inspect(ready_record(COMMAND), text=COMPLETE)
    assert view['state'] == 'ready' and view['body'] == COMMAND
    assert view['reason'] == 'Update the generated fixture.……確認が要ります。'


@pytest.mark.parametrize('text', ['Example of a previous approval screen:\n\n' + COMPLETE, COMPLETE])
def test_quoted_complete_frame_is_not_an_approval(text):
    for record in (None, ready_record('echo different')):
        bridge, view = inspect(record, text=text)
        assert view['state'] == 'terminal' and not view.get('token') and not view.get('choices')
        assert not bridge.writes


def test_tag_like_and_hook_like_command_lines_are_kept():
    command = ['[ -f /tmp/work/out ] && echo ready', 'echo done']
    text = screen(folded=False, hook=False, command=command)
    value = parse_permission_screen(text, 'claude', 'claude')
    assert value['visible'] == command and value['hook'] is None


def test_answer_sends_menu_keys_and_logs_only_the_digest(tmp_path):
    async def run():
        bridge = Bridge(record=ready_record(), history_dir=tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        result = await coordinator.answer('%1', 'peer', view['token'], 2, 'folded-answer')
        assert result['state'] == 'sent' and bridge.writes == [['Down', 'Enter']]
        row = json.loads((tmp_path / 'approval-actions.jsonl').read_text().splitlines()[-1])
        assert row['record_digest'] == 'raw-digest' and 'echo line1' not in json.dumps(row)
    asyncio.run(run())


def test_same_command_with_a_new_record_is_a_new_approval(tmp_path):
    async def run():
        bridge = Bridge(record=ready_record(), history_dir=tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        first = await coordinator.inspect('%1', 'peer')
        assert (await coordinator.answer('%1', 'peer', first['token'], 1, 'first'))['state'] == 'sent'
        bridge.record = dict(ready_record(), digest='second-digest')
        next_ = await coordinator.inspect('%1', 'peer')
        assert next_['state'] == 'ready' and next_['token'] != first['token']
    asyncio.run(run())


def test_changed_record_after_inspect_is_not_answered(tmp_path):
    async def run():
        bridge = Bridge(record=ready_record(), history_dir=tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        bridge.record = ready_record('echo different')
        result = await coordinator.answer('%1', 'peer', view['token'], 1, 'changed-record')
        assert result['state'] == 'changed' and not bridge.writes
    asyncio.run(run())


def write_reader(tmp_path, records):
    path = tmp_path / 'fixture.jsonl'
    path.write_text('\n'.join(json.dumps(record) for record in records) + '\n')
    return dict(name='Fixture', program='claude-code', history_binding='bound',
                transcript_path=str(path), native_session_id=None,
                history_session_id='fixture-session', created=None,
                mail_instance_id=None, mail_agent_id=None)


def claude(role, content):
    return dict(type=role, sessionId='fixture-session', timestamp='2026-11-04T07:00:00Z',
                message=dict(role=role, content=content))


def test_real_reader_supplies_the_pending_bash_call(tmp_path, monkeypatch):
    import orrery_backend as backend
    old = dict(type='assistant', id='old', name='Bash', input={'command': 'echo old'})
    old_result = dict(type='tool_result', tool_use_id='old', content='ok')
    pending = dict(type='tool_use', id='new', name='Bash', input={'command': COMMAND})
    row = write_reader(tmp_path, [claude('user', 'run it'),
                                  claude('assistant', [old]),
                                  claude('user', [old_result]),
                                  claude('assistant', [pending])])

    async def bound(request, name):
        return row

    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    bridge = SimpleNamespace(config=SimpleNamespace(session='Fixture'),
                             panes={'%3': SimpleNamespace(pane_id='%3', window_index=0, pane_index=0)})
    value = asyncio.run(backend.approval_record(object(), bridge, '%3'))
    assert value['state'] == 'ready' and value['name'] == 'Bash'
    assert value['body'] == COMMAND and len(value['digest']) == 64


def test_record_resolver_rejects_a_non_primary_pane(tmp_path):
    import orrery_backend as backend

    async def bound(request, name):
        raise AssertionError('a non-primary pane must not read the record')

    bridge = SimpleNamespace(config=SimpleNamespace(session='Fixture'),
                             panes={'%3': SimpleNamespace(pane_id='%3', window_index=0, pane_index=0),
                                    '%4': SimpleNamespace(pane_id='%4', window_index=1, pane_index=0)})
    assert asyncio.run(backend.approval_record(object(), bridge, '%4')) is None


FIXTURES = __import__('pathlib').Path(__file__).parent / 'fixtures'
REAL_TEXT = (FIXTURES / 'reader_folded_real.txt').read_text()
REAL_COMMAND = '\n'.join(
    ['echo "folded approval sample, line %02d"' % number for number in range(1, 25)]
    + ['echo "this is only text and nothing is copied: cp ~/.claude/settings.json"'])


@pytest.mark.parametrize('text', [REAL_TEXT, (FIXTURES / 'reader_folded_real.ansi').read_text()])
def test_real_capture_is_a_headerless_suffix_with_a_wrapped_hook(text):
    value = parse_permission_screen(text, 'claude', 'claude')
    assert value['folded'] is True and value['header'] is False
    assert value['visible'][0] == 'echo "folded approval sample, line 09"'
    assert value['visible'][-1] == REAL_COMMAND.splitlines()[-1]
    assert len(value['visible']) == 17
    assert value['hook'].endswith('settings.json to update hooks')
    assert 'Hook PreToolUse' not in value['hook']
    assert [choice['label'] for choice in value['choices']] == ['Yes', 'No']


def test_real_capture_matches_the_25_line_record():
    bridge, view = inspect(ready_record(REAL_COMMAND), text=REAL_TEXT)
    assert view['state'] == 'ready' and view['body'] == REAL_COMMAND
    assert bridge.calls == 1


def test_real_capture_record_one_line_off_or_missing_keeps_buttons_disabled():
    changed = REAL_COMMAND.replace('line 09', 'line 99')
    for record, message in [(ready_record(changed), 'does not match'),
                            (ready_record('echo pre\n' + REAL_COMMAND), 'does not match'),
                            (None, 'unavailable')]:
        bridge, view = inspect(record, text=REAL_TEXT)
        assert view['state'] == 'terminal' and message in view['message']
        assert view['reason'] and 'settings.json to update hooks' in view['reason']
        assert not view.get('token') and not view.get('choices')


def test_real_capture_with_the_real_reader_shows_yes_and_no(tmp_path, monkeypatch):
    import orrery_backend as backend
    pending = dict(type='tool_use', id='real-capture', name='Bash', input={'command': REAL_COMMAND})
    row = write_reader(tmp_path, [claude('user', 'run it'), claude('assistant', [pending])])

    async def bound(request, name):
        return row

    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    bridge = Bridge(text=REAL_TEXT)
    bridge.panes = {'%1': SimpleNamespace(pane_id='%1', window_index=0, pane_index=0)}

    async def resolver(pane, partial):
        return await backend.approval_record(object(), bridge, pane)

    async def run():
        view = await ApprovalCoordinator(bridge, record_resolver=resolver).inspect('%1', 'peer')
        assert view['state'] == 'ready' and view['body'] == REAL_COMMAND
        assert [choice['label'] for choice in view['choices']] == ['Yes', 'No']
    asyncio.run(run())


def test_parallel_calls_use_the_one_without_a_result(tmp_path, monkeypatch):
    import orrery_backend as backend
    calls = [dict(type='tool_use', id='done', name='Bash', input={'command': 'echo done'}),
             dict(type='tool_use', id='waiting', name='Bash', input={'command': 'echo waiting'})]
    result = dict(type='tool_result', tool_use_id='done', content='ok')
    row = write_reader(tmp_path, [claude('user', 'run both'), claude('assistant', calls),
                                  claude('user', [result])])

    async def bound(request, name):
        return row

    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    bridge = SimpleNamespace(config=SimpleNamespace(session='Fixture'),
                             panes={'%3': SimpleNamespace(pane_id='%3', window_index=0, pane_index=0)})
    value = asyncio.run(backend.approval_record(object(), bridge, '%3'))
    assert value['state'] == 'ready' and value['body'] == 'echo waiting'


def test_two_parallel_calls_without_results_are_multiple(tmp_path, monkeypatch):
    import orrery_backend as backend
    calls = [dict(type='tool_use', id='a', name='Bash', input={'command': 'echo a'}),
             dict(type='tool_use', id='b', name='Bash', input={'command': 'echo b'})]
    row = write_reader(tmp_path, [claude('user', 'run both'), claude('assistant', calls)])

    async def bound(request, name):
        return row

    monkeypatch.setattr(backend, 'conversation_bound_row', bound)
    bridge = SimpleNamespace(config=SimpleNamespace(session='Fixture'),
                             panes={'%3': SimpleNamespace(pane_id='%3', window_index=0, pane_index=0)})
    assert asyncio.run(backend.approval_record(object(), bridge, '%3')) == {'state': 'multiple'}


def test_replayed_and_second_call_tokens_do_not_send(tmp_path):
    async def run():
        bridge = Bridge(record=ready_record(), history_dir=tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        first = await coordinator.inspect('%1', 'peer')
        assert (await coordinator.answer('%1', 'peer', first['token'], 1, 'first'))['state'] == 'sent'
        assert (await coordinator.answer('%1', 'peer', first['token'], 1, 'replay'))['state'] == 'refused'
        bridge.record = dict(ready_record(), digest='second')
        next_ = await coordinator.inspect('%1', 'peer')
        assert next_['state'] == 'ready' and next_['token'] != first['token']
        assert (await coordinator.answer('%1', 'peer', first['token'], 1, 'second-call'))['state'] == 'refused'
        assert bridge.writes == [['Enter']]
    asyncio.run(run())


def test_screen_change_before_answer_sends_nothing(tmp_path):
    async def run():
        bridge = Bridge(record=ready_record(), history_dir=tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        bridge.screen = bridge.screen.replace('❯ 1. Yes', '  1. Yes').replace('   2. No', '❯ 2. No')
        result = await coordinator.answer('%1', 'peer', view['token'], 1, 'changed-screen')
        assert result['state'] in ('changed', 'refused') and not bridge.writes
    asyncio.run(run())


def test_real_permission_answer_sends_tell_choice_keys(tmp_path):
    text = FOLDED.replace(' ❯ 1. Yes\n   2. No', ' ❯ 1. Yes\n   2. No\n   3. No, and tell Claude what to do differently')
    async def run():
        bridge = Bridge(text=text, record=ready_record(), history_dir=tmp_path)
        coordinator = ApprovalCoordinator(bridge, record_resolver=bridge.resolver)
        view = await coordinator.inspect('%1', 'peer')
        assert view['state'] == 'ready' and len(view['choices']) == 3
        assert (await coordinator.answer('%1', 'peer', view['token'], 3, 'with-text',
                                         text='please change'))['state'] == 'refused'
        assert not bridge.writes
        result = await coordinator.answer('%1', 'peer', view['token'], 3, 'tell-claude')
        assert result['state'] == 'sent'
        assert bridge.writes == [['Down', 'Down', 'Enter']]
    asyncio.run(run())
