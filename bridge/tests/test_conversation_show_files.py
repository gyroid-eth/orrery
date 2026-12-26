"""ORRERY Mail's show_files call becomes preview chips, in each harness's recorded form."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from conversation_artifacts import extract_artifacts  # noqa: E402
from conversation_readers import artifact_item  # noqa: E402
from test_conversation_preview import call, setup  # noqa: E402
from test_conversation_providers import history  # noqa: E402

PATHS = ['docs/report.md', 'figure.png']


def claude(name='mcp__orrery-mail__show_files', value=None):
    item = {'message': {'content': [{'type': 'tool_use', 'name': name, 'input': value or {'paths': PATHS}}]}}
    return extract_artifacts(artifact_item(item, 'claude', 0))


# The recorded names follow each harness's own naming code:
# - dsh (@deepseek-ai/dsh-mcp-client 0.2.1-rc.2, publicToolName): mcp__<server>__<tool>,
#   with characters outside [A-Za-z0-9_-] replaced, so ORRERY's server "orrery-mail"
#   keeps its hyphen: mcp__orrery-mail__show_files.
# - Hermes (tools/mcp_tool_schema.py, mcp_prefixed_tool_name): the server is cut to
#   [A-Za-z0-9_], so mcp__orrery_mail__show_files.
# - Codex: the recorded exec calls tools.mcp__orrery_mail__<tool>(...).
def dsh(name='mcp__orrery-mail__show_files', value=None):
    item = {'type': 'tool/call', 'data': {'name': name, 'arguments': value or {'paths': PATHS}}}
    return extract_artifacts(artifact_item(item, 'dsh', 0))


def hermes(name='mcp__orrery_mail__show_files', value=None):
    item = {'tool_calls': [{'function': {'name': name, 'arguments': json.dumps(value or {'paths': PATHS})}}]}
    return extract_artifacts(artifact_item(item, 'hermes', 1))


def codex_function(name='mcp__orrery_mail__show_files', value=None):
    return extract_artifacts(call(name, value or {'paths': PATHS}))


def codex_exec(name='mcp__orrery_mail__show_files', value=None):
    return extract_artifacts(call('exec', input='await tools.' + name + '(' + json.dumps(value or {'paths': PATHS}) + ');'))


FORMS = [claude, dsh, hermes, codex_function, codex_exec]


@pytest.mark.parametrize('form', FORMS, ids=lambda form: form.__name__)
def test_each_recorded_form_names_the_paths(form):
    assert form()['paths'] == PATHS
    assert form()['shown_paths'] == ([] if form is codex_exec else PATHS)


@pytest.mark.parametrize('form', FORMS, ids=lambda form: form.__name__)
def test_bound_agentstack_alias_names_the_same_paths(form):
    result = form(name='mcp__agentstack__show_files')
    assert result['paths'] == PATHS
    assert result['shown_paths'] == ([] if form is codex_exec else PATHS)


@pytest.mark.parametrize('form', FORMS, ids=lambda form: form.__name__)
@pytest.mark.parametrize('name', ['mcp__other__show_files', 'show_files', 'mcp__orrery-mail__show_filesx',
                                  'mcp__orrery_mail__send_message', 'mcp__agentstack_other__show_files',
                                  'mcp__agentstack__show_filesx', 'mcp__agentstack__send_message'])
def test_another_tool_or_server_grants_nothing(form, name):
    assert form(name=name)['paths'] == []


@pytest.mark.parametrize('value', [{'paths': 'docs/report.md'}, {'paths': [7, None]}, {'path': 'a.md'},
                                   {'paths': ['https://example.com/x.png', '~/a.md', 'a\nb']}])
def test_malformed_paths_grant_nothing(value):
    assert claude(value=value)['paths'] == []


def test_at_most_24_paths():
    assert len(claude(value={'paths': [f'f{n}.md' for n in range(40)]})['paths']) == 24


def test_a_shown_absolute_text_file_opens_on_desktop_and_phone(tmp_path):
    (tmp_path / 'report.md').write_text('# Report\n')
    outside = tmp_path.parent / (tmp_path.name + '-outside.md')
    outside.write_text('# Elsewhere\n')
    store, row, event = setup(tmp_path, call('mcp__orrery_mail__show_files', {'paths': ['report.md', str(outside)]}))
    assert [ref['label'] for ref in event['references']] == ['report.md', outside.name]
    assert store.read(event['references'][0]['id'], row)['text'] == '# Report\n'
    ref = event['references'][1]['id']
    for mobile in (False, True):
        assert store.read(ref, row, mobile=mobile)['text'] == '# Elsewhere\n'


@pytest.mark.parametrize('name', ['Read', 'SendUserFile', 'exec'])
def test_other_calls_do_not_grant_external_text(tmp_path, name):
    outside = tmp_path.parent / (tmp_path.name + '-outside.md')
    outside.write_text('# Elsewhere\n')
    if name == 'exec':
        item = call(name, input='await tools.mcp__orrery_mail__show_files('
                    + json.dumps({'paths': [str(outside)]}) + ');')
    else:
        item = call(name, {'file_path': str(outside), 'files': [str(outside)]})
    _, _, event = setup(tmp_path, item)
    assert not event.get('references')


def test_show_files_keeps_symlink_type_and_permission_checks(tmp_path, monkeypatch):
    outside = tmp_path.parent / (tmp_path.name + '-outside.md')
    outside.write_text('# Elsewhere\n')
    link = tmp_path / 'link.md'
    link.symlink_to(outside)
    unsupported = tmp_path / 'program.bin'
    unsupported.write_bytes(b'\x00')
    _, _, rejected = setup(tmp_path, call('mcp__orrery_mail__show_files',
                                         {'paths': list(map(str, [link, unsupported]))}))
    assert not rejected.get('references')

    store, row, event = setup(tmp_path, call('mcp__orrery_mail__show_files', {'paths': [str(outside)]}))
    original_open = os.open

    def open_with_denial(path, *args, **kwargs):
        if path == outside.name and kwargs.get('dir_fd') is not None:
            raise PermissionError(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(os, 'open', open_with_denial)
    with pytest.raises(ValueError, match='preview_permission_denied'):
        store.read(event['references'][0]['id'], row, mobile=True)

SID = '12345678-1234-4321-8421-123456789abc'
STAMP = '2026-11-04T07:00:00Z'
TOOL = 'mcp__orrery-mail__show_files'
ERROR_BODY = "Tool 'show_files' does not accept 2 of the supplied argument(s)"


def _failed_show_files_fixture(provider, tmp_path, outcomes, ext='md'):
    import sqlite3
    import zstandard
    from test_conversation_providers import claude, dsh, line, make_db, row
    from test_conversation_shown_images import completed_call

    work = tmp_path / 'work'
    work.mkdir()
    labels = [f'report{index+1}.{ext}' for index in range(len(outcomes))]
    paths = []
    for label in labels:
        path = (work if ext == 'md' else tmp_path) / label
        path.write_bytes({'md': b'# report', 'pdf': b'%PDF-1.4\n%%EOF\n'}.get(ext, b'PK\x03\x04office'))
        paths.append(path)

    if provider == 'claude':
        transcript = tmp_path / 'fixture.jsonl'
        records = [claude('user', 'Show the reports.', cwd=str(work))]
        for index, (path, failed) in enumerate(zip(paths, outcomes)):
            records.append(claude('assistant', [dict(type='tool_use', id='call%d' % index, name=TOOL,
                                                     input={'paths': [str(path)]})]))
            records.append(claude('user', [dict(type='tool_result', tool_use_id='call%d' % index,
                                                is_error=failed, content=ERROR_BODY if failed else 'ok')]))
        transcript.write_bytes(b''.join(map(line, records)))
        bound = row(transcript, 'claude-code')
    elif provider == 'dsh':
        transcript = tmp_path / 'fixture.jsonl.zstd'
        records = [dict(type='session', version=4, id='fixture-session', cwd=str(work))]
        seq = 1
        for index, (path, failed) in enumerate(zip(paths, outcomes)):
            records.append(dsh('tool/call', dict(name=TOOL, callId='call%d' % index,
                                                 arguments=json.dumps({'paths': [str(path)]})), seq))
            seq += 1
            records.append(dsh('tool/result', dict(message=dict(role='tool', toolCallId='call%d' % index,
                                                                 content=ERROR_BODY if failed else 'ok',
                                                                 isError=failed)), seq))
            seq += 1
        compressor = zstandard.ZstdCompressor()
        transcript.write_bytes(b''.join(compressor.compress(line(record)) for record in records))
        bound = row(transcript, 'dsh')
    elif provider == 'hermes':
        transcript = tmp_path / 'state.db'
        con = make_db(transcript)
        con.execute('UPDATE sessions SET cwd=?', (str(work),))
        for index, (path, failed) in enumerate(zip(paths, outcomes)):
            calls = [dict(id='call%d' % index, type='function',
                          function=dict(name=TOOL, arguments=json.dumps({'paths': [str(path)]})))]
            con.execute("INSERT INTO messages(id,session_id,role,tool_calls,timestamp) "
                        "VALUES(?, 'fixture-session', 'assistant', ?, ?)",
                        (index * 2 + 1, json.dumps(calls), index * 2 + 1))
            content = ERROR_BODY if failed else json.dumps({'present': [str(path)]})
            con.execute("INSERT INTO messages(id,session_id,role,tool_call_id,tool_name,content,timestamp) "
                        "VALUES(?, 'fixture-session', 'tool', ?, ?, ?, ?)",
                        (index * 2 + 2, 'call%d' % index, TOOL, content, index * 2 + 2))
        con.commit(); con.close()
        bound = row(transcript, 'hermes')
    elif provider == 'codex':
        transcript = tmp_path / 'reach.jsonl'
        records = [dict(type='session_meta', payload=dict(cwd=str(work)))]
        for index, (path, failed) in enumerate(zip(paths, outcomes)):
            item = completed_call([str(path)])
            item['payload']['item']['id'] = 'call%d' % index
            if failed:
                item['payload']['item']['result'] = {'content': [{'type': 'text', 'text': ERROR_BODY}]}
            records.append(item)
        transcript.write_bytes(b''.join(map(line, records)))
        bound = dict(row(transcript, 'codex'), native_session_id='fixture-session')
    elif provider == 'antigravity':
        transcript = (tmp_path / 'antigravity-cli/brain' / SID / '.system_generated/logs/transcript.jsonl')
        transcript.parent.mkdir(parents=True)
        def step(index, kind, source, content=None, **fields):
            return dict(step_index=index, type=kind, source=source, status='DONE',
                        created_at=STAMP, content=content, **fields)
        records = [step(0, 'USER_INPUT', 'USER_EXPLICIT', '<USER_REQUEST>\nShow the reports.\n</USER_REQUEST>')]
        for index, (path, failed) in enumerate(zip(paths, outcomes)):
            records.append(step(1 + index * 2, 'PLANNER_RESPONSE', 'MODEL', tool_calls=[
                dict(name='call_mcp_tool', args={'Arguments': {'paths': [str(path)]},
                                                 'ServerName': 'orrery-mail', 'ToolName': 'show_files'})]))
            body = ERROR_BODY if failed else json.dumps({'present': [str(path)]})
            records.append(step(2 + index * 2, 'GENERIC', 'MODEL',
                                'Created At: %s\nCompleted At: %s\n%s' % (STAMP, STAMP, body)))
        transcript.write_bytes(b''.join(map(line, records)))
        bound = dict(row(transcript, 'antigravity-cli'), history_session_id=SID)
    else:
        raise AssertionError(provider)
    return bound


@pytest.mark.parametrize('provider', ['claude', 'dsh', 'hermes', 'codex', 'antigravity'])
@pytest.mark.parametrize(('outcomes', 'expected'), [
    ((True, False), ['report2.md']),
    ((True,), []),
], ids=['failed-then-success', 'failed-only'])
def test_failed_show_files_call_has_no_reference(provider, outcomes, expected, tmp_path):
    from conversation_preview import ReferenceStore
    bound = _failed_show_files_fixture(provider, tmp_path, outcomes)
    store = ReferenceStore()
    with history.open_reader(bound) as reader:
        events = reader.read_page(limit=200)['events']
        store.decorate_all(bound, reader, events)
    labels = [ref['label'] for event in events for ref in event.get('references', [])
              if event.get('kind') == 'tool']
    assert labels == expected


@pytest.mark.parametrize('provider', ['dsh', 'hermes'])
@pytest.mark.parametrize('ext', ['pdf', 'docx', 'pptx'])
@pytest.mark.parametrize('split', [False, True])
def test_desktop_pdf_needs_matching_success(provider, ext, split, tmp_path, monkeypatch):
    import conversation_preview as preview
    monkeypatch.setattr(preview.office_preview, 'convert', lambda *_: b'%PDF-1.4\n%%EOF\n')
    bound = _failed_show_files_fixture(provider, tmp_path, [True, False], ext)
    store = preview.ReferenceStore()
    with history.open_reader(bound) as reader:
        events = reader.read_page(limit=200)['events']
        for page in ([[e] for e in events] if split else [events]):
            store.decorate_all(bound, reader, page, local_recorded_pdf=True)
    (event, ref), = [(e, r) for e in events for r in e.get('references', ())]
    assert event['kind'] == 'tool_result' and ref['label'] == f'report2.{ext}'
    assert ref['pdf_pin_key'] and ref['pdf_location']
    with history.open_reader(bound) as reader:
        phone = reader.read_page(limit=200)['events']
        store.decorate_all(bound, reader, phone, local_recorded_pdf=False)
    assert ref['id'] in [r['id'] for e in phone for r in e.get('references', ())]
    data = store.read(ref['id'], bound, local_recorded_pdf=True)
    assert store.media_context(data['media']).path == tmp_path / ref['label']
    if provider == 'hermes':
        import sqlite3
        with sqlite3.connect(bound['transcript_path']) as db:
            db.execute('UPDATE messages SET content=? WHERE id=4', (ERROR_BODY,))
        with pytest.raises(preview.PreviewUnavailable):
            store.read(ref['id'], bound, local_recorded_pdf=True)
