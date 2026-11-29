"""Native step details retain the same record-bound grants as commands and diffs."""
from contextlib import closing
import json

import pytest

from conversation_preview import PreviewUnavailable, ReferenceStore
from test_conversation_antigravity import SID, step
from test_conversation_providers import claude, dsh, history, line, make_db, row
from test_conversation_steps import native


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
            (3,'write_file',{'path':'draft.md','content':'password=EDIT_SECRET\nrecorded edit','internal':'hidden'},
             {'bytes_written':13, 'internal':'hidden'}),
        ]:
            calls=[dict(id=f'call{i}',function=dict(name=name,arguments=json.dumps(arguments)))]
            db.execute("INSERT INTO messages(id,session_id,role,tool_calls,timestamp) "
                       "VALUES(?,'fixture-session','assistant',?,?)",(i,json.dumps(calls),i))
            db.execute("INSERT INTO messages(id,session_id,role,tool_call_id,tool_name,content,timestamp) "
                       "VALUES(?,'fixture-session','tool',?,?,?,?)",(i+1,f'call{i}',name,json.dumps(output),i+1))
    bound=row(path,'hermes')
    store=ReferenceStore()
    with history.open_reader(bound) as reader:
        events=[event for event in reader.read_page()['events'] if event['step']['phase']=='result']
        store.decorate_all(bound,reader,events)
    shell, edit=(event['step']['detail_ref'] for event in events)
    assert store.read_step_command(shell,bound)['output']=='ready'
    result=store.read_step_command(edit,bound)
    assert result['kind']=='tool'
    assert json.loads(result['input']) == {'path':'draft.md','content':'password=[redacted]\nrecorded edit'}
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


@pytest.mark.parametrize('program', ['claude-code','codex','dsh','hermes','antigravity'])
@pytest.mark.parametrize('category', ['read','mcp','web'])
def test_recorded_read_mcp_and_web_details(tmp_path, program, category):
    path=tmp_path/'session.jsonl'
    tools={
        'claude-code':('Read','mcp__fixture__probe','WebSearch'),
        'codex':('read_file','probe','web_search'),
        'dsh':('read','mcp__fixture__probe','web_search'),
        'hermes':('read_file','mcp__fixture__probe','web_extract'),
        'antigravity':('read_file','mcp_fixture_probe','search_web'),
    }
    name=tools[program][('read','mcp','web').index(category)]
    field = 'file_path' if category == 'read' else 'query'
    arguments={field:'example input', 'registration_token':'PRIVATE_OWNER_VALUE',
               'internal_note':'NOT_A_DISPLAY_FIELD'}
    result_text = 'recorded result\nAuthorization: Bearer RESULT_SECRET'
    content=[dict(type='text',text=result_text), dict(type='image',data='NOT_TEXT_OUTPUT')]
    if program=='claude-code':
        path.write_bytes(line(claude('assistant', [dict(type='tool_use',id='call',name=name,input=arguments)]))
            +line(claude('user',[dict(type='tool_result',tool_use_id='call',content=content)])))
    elif program=='codex':
        call=native('WebSearch',query='example input',results=[result_text]) if category=='web' else native(
            'McpToolCall',tool=name,arguments=arguments,result={'content':content})
        path.write_bytes(line(dict(type='session_meta',payload={'cwd':str(tmp_path)}))+line(call))
    elif program=='dsh':
        path.write_bytes(line(dict(type='session',version=4,id='fixture-session',cwd=str(tmp_path)))
            +line(dsh('tool/call',dict(callId='call',name=name,arguments=arguments),seq=1))
            +line(dsh('tool/result',dict(message=dict(toolCallId='call',content=content)),seq=2)))
    elif program=='hermes':
        path=tmp_path/'state.db'
        with closing(make_db(path)) as db, db:
            function = (dict(name='tool_call', arguments=json.dumps({'calls':[{'name':name,'arguments':arguments}]}))
                        if category=='mcp' else dict(name=name, arguments=json.dumps(arguments)))
            calls=[dict(id='call',function=function)]
            db.execute("INSERT INTO messages(id,session_id,role,tool_calls,timestamp) "
                       "VALUES(1,'fixture-session','assistant',?,1)",(json.dumps(calls),))
            db.execute("INSERT INTO messages(id,session_id,role,tool_call_id,tool_name,content,timestamp) "
                       "VALUES(2,'fixture-session','tool','call',?,?,2)",(name,result_text))
    else:
        path=tmp_path/'antigravity-cli'/'brain'/SID/'.system_generated/logs/transcript.jsonl'
        path.parent.mkdir(parents=True)
        path.write_bytes(line(step(0,'PLANNER_RESPONSE','MODEL',tool_calls=[dict(name=name,args=arguments)])))
    bound=row(path,program)
    if program=='antigravity':
        bound.update(history_session_id=SID,history_workspace=str(tmp_path))
    store=ReferenceStore()
    with history.open_reader(bound) as reader:
        events=reader.read_page()['events']
        store.decorate_all(bound,reader,events)
    detail,=(event['step'] for event in events if event.get('step',{}).get('detail_kind')=='tool')
    assert 'PRIVATE_OWNER_VALUE' not in json.dumps(events)
    response=store.read_step_command(detail['detail_ref'],bound)
    assert response['kind']=='tool' and 'example input' in response['input']
    assert 'PRIVATE_OWNER_VALUE' not in response['input']
    if category in ('read','web'):
        assert 'NOT_A_DISPLAY_FIELD' not in response['input']
    if program=='antigravity':
        assert response['output'] is None
    else:
        assert 'recorded result' in response['output']
        assert 'RESULT_SECRET' not in response['output']
        assert '[redacted]' in response['output']
        assert 'NOT_TEXT_OUTPUT' not in response['output']


@pytest.mark.parametrize('compressed', [False, True])
@pytest.mark.parametrize('result_id', ['shell', None])
def test_dsh_detail_across_large_page_gap_or_missing_result_id(tmp_path, result_id, compressed):
    records = [
        dict(type='session', version=4, id='fixture-session', cwd=str(tmp_path)),
        dsh('tool/call', dict(callId='shell', name='bash', arguments={'command':'echo public'}), seq=1),
        *(dsh('assistant/message', dict(message=dict(content=[dict(type='text', text='filler')])), seq=i)
          for i in range(2, 203)),
        dsh('tool/result', dict(message=dict(toolCallId=result_id,
            content=[dict(type='text', text='recorded output')]), meta=dict(exit_code=7)), seq=203),
    ]
    if compressed:
        import zstandard
        path = tmp_path / 'session.jsonl.zstd'
        pack = zstandard.ZstdCompressor()
        path.write_bytes(pack.compress(b''.join(map(line,records[:100])))
                         +pack.compress(b''.join(map(line,records[100:]))))
    else:
        path = tmp_path / 'session.jsonl'
        path.write_bytes(b''.join(map(line,records)))
    source, store = row(path, 'dsh'), ReferenceStore()
    with history.open_reader(source) as reader:
        recent = reader.read_page(limit=200)
        assert not any(event.get('step',{}).get('phase')=='call' for event in recent['events'])
        store.decorate_all(source,reader,recent['events'])
        older = reader.read_page(before=recent['before'], limit=200)
        store.decorate_all(source,reader,older['events'])
    call = next(event['step'] for event in older['events'] if event.get('step',{}).get('phase')=='call')
    assert store.read_step_command(call['detail_ref'],source)['output_recorded'] is False
    if result_id:
        result = recent['events'][-1]['step']
        assert store.read_step_command(result['detail_ref'],source) == dict(
            ok=True, kind='command', command='echo public', output='recorded output',
            exit_code=7, truncated=False)
    else:
        assert 'detail_ref' not in recent['events'][-1].get('step',{})


@pytest.mark.parametrize(('size','body_omitted'), [(80_000, False), (280_000, True)])
def test_hermes_long_structured_result_keeps_exit_code_and_truncation(tmp_path, size, body_omitted):
    path=tmp_path/'state.db'
    with closing(make_db(path)) as db, db:
        calls=[dict(id='shell',function=dict(name='terminal',arguments={'command':'printf public'}))]
        db.execute("INSERT INTO messages(id,session_id,role,tool_calls,timestamp) "
                   "VALUES(1,'fixture-session','assistant',?,1)",(json.dumps(calls),))
        output=json.dumps({'output':'prefix '+ 'x'*size, 'exit_code':23})
        db.execute("INSERT INTO messages(id,session_id,role,tool_call_id,tool_name,content,timestamp) "
                   "VALUES(2,'fixture-session','tool','shell','terminal',?,2)",(output,))
    source, store=row(path,'hermes'), ReferenceStore()
    with history.open_reader(source) as reader:
        result=reader.read_page()['events'][-1]
        store.decorate_all(source,reader,[result])
    response=store.read_step_command(result['step']['detail_ref'],source)
    assert response['exit_code']==23 and response['truncated'] is True
    assert response['output']=='' if body_omitted else response['output'].startswith('prefix ')
