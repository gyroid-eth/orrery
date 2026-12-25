"""A reply that the Reader cuts says so, whichever harness recorded it. Synthetic records only."""

import pytest

from test_conversation_providers import claude, dsh, line, make_db, page, row
from test_conversation_antigravity import SID
from conversation_history import MAX_TEXT

TIME = '2026-11-04T07:00:00Z'


def recorded(tmp_path, provider, parts):
    """One reply as this harness writes it; only some of them keep a reply in parts."""
    text, blocks = '\n'.join(parts), [dict(type='text', text=part) for part in parts]
    if provider == 'hermes':
        path = tmp_path / 'state.db'
        con = make_db(path)
        con.execute("INSERT INTO messages(id,session_id,role,content,timestamp) VALUES(1,'fixture-session','assistant',?,1)", (text,))
        con.commit()
        con.close()
        return row(path, 'hermes')
    if provider == 'antigravity-cli':
        path = tmp_path.resolve() / 'antigravity-cli/brain' / SID / '.system_generated/logs/transcript.jsonl'
        path.parent.mkdir(parents=True)
        path.write_bytes(line(dict(step_index=0, type='PLANNER_RESPONSE', source='MODEL', status='DONE', created_at=TIME, content=text)))
        return row(path, provider, SID)
    path = tmp_path / 'fixture.jsonl'
    header, item = {
        'claude-code': (b'', claude('assistant', blocks)),
        'codex': (line(dict(type='session_meta', payload=dict(id='fixture-session'))),
                  dict(timestamp=TIME, type='response_item', payload=dict(
                      type='message', role='assistant', content=[dict(part, type='output_text') for part in blocks]))),
        'dsh': (line(dict(type='session', version=4, id='fixture-session')),
                dsh('assistant/message', dict(message=dict(role='assistant', content=blocks)))),
    }[provider]
    path.write_bytes(header + line(item))
    return row(path, provider)


@pytest.mark.parametrize('provider', ['claude-code', 'codex', 'antigravity-cli', 'dsh', 'hermes'])
@pytest.mark.parametrize('length,cut', [(MAX_TEXT, False), (MAX_TEXT + 1, True), (MAX_TEXT + 5000, True)])
def test_a_reply_over_the_limit_is_marked_as_cut(tmp_path, provider, length, cut):
    event, = page(recorded(tmp_path, provider, ['x' * length]))['events']
    assert (event['role'], len(event['text']), event['truncated']) == ('assistant', MAX_TEXT, cut)


@pytest.mark.parametrize('provider', ['codex', 'dsh'])
def test_a_reply_in_many_parts_keeps_them_all(tmp_path, provider):
    parts = [f'part {index}' for index in range(80)]
    event, = page(recorded(tmp_path, provider, parts))['events']
    assert (event['text'], event['truncated']) == ('\n'.join(parts), False)


def test_a_long_message_to_dsh_is_marked_too(tmp_path):
    path = tmp_path / 'fixture.jsonl'
    path.write_bytes(line(dict(type='session', version=4, id='fixture-session')) + line(dsh('user/message', dict(
        role='user', source=dict(kind='user'), content=[dict(type='text', text='x' * (MAX_TEXT + 1))]))))
    event, = page(row(path, 'dsh'))['events']
    assert (event['role'], len(event['text']), event['truncated']) == ('user', MAX_TEXT, True)
