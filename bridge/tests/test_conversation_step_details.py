"""Native step details retain the same record-bound grants as commands and diffs."""
from contextlib import closing
import json

import pytest

from conversation_preview import PreviewUnavailable, ReferenceStore
from test_conversation_antigravity import SID, step
from test_conversation_providers import dsh, history, line, make_db, row


@pytest.mark.parametrize('separate', [False, True])
def test_dsh_shell_and_edit_details(tmp_path, separate):
    path = tmp_path / 'session.jsonl'
    path.write_bytes(b''.join(map(line, [
        dict(type='session', version=4, id='fixture-session', cwd=str(tmp_path)),
        dsh('tool/call', dict(callId='shell', name='bash', arguments='{"command":"printf ready"}'), seq=1),
        dsh('tool/result', dict(message=dict(toolCallId='shell', isError=False,
            content=[dict(type='text', text='ready')])), seq=2),
        dsh('tool/call', dict(callId='edit', name='edit', arguments={'file_path':'draft.md'}), seq=3),
        dsh('tool/result', dict(message=dict(toolCallId='edit', isError=False),
            meta=dict(diffs=[dict(path='draft.md', oldText='before', newText='after')])), seq=4),
    ])))
    bound = row(path, 'dsh')
    store = ReferenceStore()
    with history.open_reader(bound) as reader:
        results = [event for event in reader.read_page()['events'] if event['step']['phase']=='result']
        if separate:
            store.decorate_all(bound, reader, results)
        else:
            events=reader.read_page()['events']
            store.decorate_all(bound, reader, events)
            results=[event for event in events if event['step']['phase']=='result']
    shell, edit = (event['step'] for event in results)
    assert shell['detail_kind']=='command'
    response=store.read_step_command(shell['detail_ref'],bound)
    assert response['command']=='printf ready' and response['output']=='ready'
    assert edit['diff_stat']=={'added':1,'removed':1,'new_file':False}
    assert [line['text'] for line in store.read_step_diff(edit['diff_ref'],bound)['hunks'][0]['lines']]==['before','after']
    with pytest.raises(PreviewUnavailable,match='reference_expired'):
        store.read_step_command(shell['detail_ref'],dict(bound,name='OtherAgent'))


def test_hermes_shell_and_edit_keep_the_paired_result(tmp_path):
    path=tmp_path/'state.db'
    with closing(make_db(path)) as db, db:
        for i, name, arguments, output in [
            (1,'terminal',{'command':'printf ready'},{'output':'ready','exit_code':0}),
            (3,'write_file',{'path':'draft.md','content':'recorded edit'},{'bytes_written':13}),
        ]:
            calls=[dict(id=f'call{i}',function=dict(name=name,arguments=json.dumps(arguments)))]
            db.execute("INSERT INTO messages(id,session_id,role,tool_calls,timestamp) "
                       "VALUES(?,'fixture-session','assistant',?,?)",(i,json.dumps(calls),i))
            db.execute("INSERT INTO messages(id,session_id,role,tool_call_id,tool_name,content,timestamp) "
                       "VALUES(?,'fixture-session','tool',?,?,?,?)",(i+1,f'call{i}',name,json.dumps(output),i+1))
    bound=row(path,'hermes')
    store=ReferenceStore()
    with history.open_reader(bound) as reader:
        events=reader.read_page()['events']
        store.decorate_all(bound,reader,events)
    shell, edit=(event['step']['detail_ref'] for event in events if event['step']['phase']=='result')
    assert store.read_step_command(shell,bound)['output']=='ready'
    result=store.read_step_command(edit,bound)
    assert result['kind']=='tool'
    assert json.loads(result['input'])['content']=='recorded edit'
    assert json.loads(result['output'])=={'bytes_written':13}


def test_antigravity_details_keep_the_input_without_attaching_an_unlinked_output(tmp_path):
    path=tmp_path/'antigravity-cli'/'brain'/SID/'.system_generated/logs/transcript.jsonl'
    path.parent.mkdir(parents=True)
    path.write_bytes(line(step(0,'PLANNER_RESPONSE','MODEL',tool_calls=[
        dict(name='run_command',args={'CommandLine':'printf ready'}),
        dict(name='write_file',args={'Path':'draft.md','Content':'recorded edit'}),
    ]))+line(step(1,'GENERIC','MODEL','Created At: t\nCompleted At: t\nUnlinked output')))
    bound=dict(row(path,'antigravity',SID),history_workspace=str(tmp_path))
    store=ReferenceStore()
    with history.open_reader(bound) as reader:
        events=reader.read_page()['events']
        store.decorate_all(bound,reader,events)
    shell, edit=(event['step']['detail_ref'] for event in events if 'step' in event)
    command=store.read_step_command(shell,bound)
    assert command['command']=='printf ready' and command['output_recorded'] is False
    result=store.read_step_command(edit,bound)
    assert json.loads(result['input'])['Content']=='recorded edit' and result['output'] is None
