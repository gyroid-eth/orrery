"""Claude harness records are distinct from human prompts."""
from test_conversation_providers import claude, line, page, row

NOTICE = ('<task-notification><task-id>generated-task</task-id><tool-use-id>generated-call</tool-use-id>'
          '<output-file>/fixture/output.txt</output-file><status>completed</status>'
          '<summary>Background command "check" completed (exit code 0)</summary></task-notification>')


def test_harness_notification_has_a_compact_system_projection(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    path.write_bytes(line(claude('user', NOTICE, promptSource='system', origin={'kind': 'task-notification'})))
    event = page(row(path, 'claude-code'))['events'][0]
    assert event['role'] == 'system'
    assert event['kind'] == 'system'
    assert event['text'] == 'Background task completed · check'
    assert event['system_detail'] == 'Background command "check" completed (exit code 0)\nStatus: completed\nOutput: /fixture/output.txt'
    assert 'generated-task' not in str(event) and 'generated-call' not in str(event)


HAND_BACK = '<agent-message from="fixture">\n[Subagent hand-back]\nGenerated result\n</agent-message>'


def test_peer_hand_back_never_enters_queue_or_history(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    records = queued_records(HAND_BACK)
    records[-1]['attachment'].update(commandMode='prompt', isMeta=True, origin={'kind': 'peer'})
    path.write_bytes(line(claude('user', 'Start')))
    for record in records:
        with path.open('ab') as stream:
            stream.write(line(record))
        result = page(row(path, 'claude-code'))
        assert not result.get('queue_events')
        assert [e['text'] for e in result['events']] == ['Start']
    with path.open('ab') as stream:
        stream.write(line(claude('assistant', 'Done')))
    assert [e['text'] for e in page(row(path, 'claude-code'))['events']] == ['Start', 'Done']


def test_human_origin_wins_over_a_tag_and_plain_user_is_unchanged(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    path.write_bytes(line(claude('user', NOTICE, origin={'kind': 'human'})) + line(claude('user', '**literal**')))
    events = page(row(path, 'claude-code'))['events']
    assert [e['role'] for e in events] == ['user', 'user']
    assert [e['text'] for e in events] == [NOTICE, '**literal**']


def test_older_notification_without_origin_and_system_reminder(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    path.write_bytes(line(claude('user', NOTICE)) + line(claude('user', '<system-reminder>Generated reminder</system-reminder>')))
    events = page(row(path, 'claude-code'))['events']
    assert [e['role'] for e in events] == ['system', 'system']
    assert events[1]['text'] == 'System notice'
    assert events[1]['system_detail'] == 'Generated reminder'


def queued_records(text, *, human=False):
    mode, origin = ('prompt', 'human') if human else ('task-notification', 'task-notification')
    base = dict(sessionId='fixture-session', timestamp='2026-11-04T07:00:00Z')
    receipt = dict(base, type='queue-operation', content=text)
    return [dict(receipt, operation='enqueue'),
            dict(receipt, operation='remove', reason='absorbed_mid_turn',
                 deliveryId='delivery', commandUuid='source'),
            dict(base, type='attachment', attachment=dict(
                type='queued_command', commandMode=mode, origin=dict(kind=origin),
                prompt=text, delivery_id='delivery', source_uuid='source'))]


def test_mid_turn_notice_has_one_canonical_event_and_a_replaceable_receipt(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    records = queued_records(NOTICE)
    path.write_bytes(line(claude('assistant', '')) + b''.join(map(line, records)))
    result = page(row(path, 'claude-code'))
    event, = result['events']
    receipt, = result['queue_events']
    assert receipt['queue_fallback'] and event['queue_attachment']
    assert receipt['queue_delivery'] == event['queue_delivery']
    for item in (event, receipt):
        assert item['kind'] == item['role'] == 'system'
        assert item['text'] == 'Background task completed · check'
        assert 'Status: completed' in item['system_detail']
        assert '<task-notification>' not in str(item)
    assert page(row(path, 'claude-code'), after=receipt['cursor_after'])['events'] == [event]


def test_failed_notice_and_human_literals_while_working(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    failed = NOTICE.replace('completed', 'failed')
    path.write_bytes(line(claude('assistant', '')) + b''.join(map(line, queued_records(failed))))
    result = page(row(path, 'claude-code'))
    for item in result['events'] + result['queue_events']:
        assert item['task_failed'] and item['text'] == 'Background task failed · check'
    for text in ('Continue please', '<task-notification> is a tag', NOTICE, HAND_BACK):
        records = queued_records(text, human=True)
        for record in records[:2]:
            record['origin'] = dict(kind='human')
        path.write_bytes(line(claude('assistant', '')) + b''.join(map(line, records)))
        result = page(row(path, 'claude-code'))
        event, = result['events']
        enqueue, receipt = result['queue_events']
        assert enqueue['kind'] == 'queue_enqueue'
        assert receipt['role'] == event['role'] == 'user'
        assert receipt['text'] == event['text'] == text
        assert receipt['queue_delivery'] == event['queue_delivery']


def test_unmarked_queue_keeps_questions_about_hand_backs(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    for text in ('Explain ' + HAND_BACK, HAND_BACK + ' Why?', HAND_BACK.replace('[Subagent hand-back]', 'Example')):
        path.write_bytes(line(claude('assistant', '')) + b''.join(map(line, queued_records(text, human=True))))
        result = page(row(path, 'claude-code'))
        enqueue, receipt = result['queue_events']
        event, = result['events']
        assert enqueue['text'] == receipt['text'] == event['text'] == text
        assert receipt['queue_delivery'] == event['queue_delivery']
