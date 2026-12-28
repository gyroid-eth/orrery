"""Files chosen on a sticker reach its sender on another computer, or the sticker says why not."""

import ast
import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import sqlite3

from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

import mobile_input
import orrery_backend as backend
import test_prompt_submission_e2e as editors
import test_sticker_recipient as recipient

INSTANCE = 'abcdef0123456789abcdef0123456789'
# The cockpit's own functions, with its server as both computers.
SCRIPT = r"""
const [origin,contract,program,text,files,twist]=process.argv.slice(1).map(v=>JSON.parse(v));
const window=globalThis,calls=[],document={hidden:false};
const programForRecord=()=>program,stickerTrace=()=>{},matching=true;
let present=true;
const trackPrompt=()=>({publish(){},cancel(){}}),NATIVE_QUEUE_PROGRAMS=new Set(),showToast=()=>{};
const validMailInstanceId=()=>true,peerAgentId=Number;
class FileReader{readAsDataURL(file){file.arrayBuffer().then(b=>{
  this.result='data:;base64,'+Buffer.from(b).toString('base64');this.onload();},()=>this.onerror());}}
const agent={name:'Fixture',agent_id:2,mail_instance_id:'INSTANCE'};
const peerStickerRoute=()=>present?{identity:'same agent',tab:{key:'Fixture@lab',name:'Fixture',machine:'lab',machineName:'lab',agent}}:null;
const matchesPeerTarget=()=>true,stickerRecords=new Map();
const scope={contract,owner:'fixture@example.invalid',reader_epoch:'1'.repeat(32)};
const real=globalThis.fetch;
globalThis.fetch=async(url,options={})=>{
  const op=url.split('/').pop();calls.push(op);
  const headers={...options.headers,'Content-Type':'application/json',Origin:origin};
  if(!url.includes('/view/terminal'))return real(origin+url,{...options,headers});
  if(twist==='gone'&&op==='prepare')present=false;
  if(twist==='slow'&&op==='file')await new Promise((_,no)=>options.signal.addEventListener('abort',()=>no(options.signal.reason)));
  if(twist==='large'&&op==='file')return Response.json({error:'payload_too_large'},{status:413});
  if(twist==='old'&&op==='file')return Response.json({error:'not_found'},{status:404});
  if(twist==='lost'&&op==='commit'){await real(origin+'/_mobile/terminal/commit',{...options,headers:{...headers,'X-ORRERY-Mobile-Contract':contract},
    body:JSON.stringify({...scope,...JSON.parse(options.body)})});throw TypeError('connection lost');}
  const response=await real(origin+'/_mobile/terminal/'+(op==='terminal'?'capability':op),{...options,method:'POST',
    headers:{...headers,'X-ORRERY-Mobile-Contract':contract},body:JSON.stringify({...scope,...JSON.parse(options.body??'{}')})});
  // The relay between the computers passes a refused upload on as 503, with its reason.
  return ['file','image'].includes(op)&&response.status===403?Response.json(await response.json(),{status:503}):response;
};
"""


def cockpit_source(slow=False):
    page = recipient.COCKPIT.read_text(encoding='utf-8')
    names = ('validStickerFiles', 'peerStickerPin', 'sendPeerSticker', 'peerStickerEntries', 'deliverPeerSticker',
             'macStickerBindings', 'macPeerStickerReply', 'readRemoteEntryBase64', 'acquireRemoteTerminalSession',
             'previewRemoteTerminalSession', 'uploadRemoteAttachments', 'remoteAttachmentRefusal', 'remoteRelayErrorMessage',
             'withReference', 'relayRemotePrompt', 'remoteTextRefusal',
             'forgetSticker')
    parts = [re.search(rf'^(?:async )?function {name}\(.*?^}}', page, re.M | re.S)[0] for name in names]
    limits = re.search(r'^const PEER_STICKER_FILES_MS=.*$', page, re.M)[0]
    if slow:
        limits = re.sub(r'FILES_MS=\d+', 'FILES_MS=600', limits)
    reasons = re.search(r'^const REMOTE_RELAY_CODE_REASONS=.*?^};', page, re.M | re.S)[0]
    attachments = (recipient.COCKPIT.with_name('prompt_attachments.js')).read_text(encoding='utf-8')
    return '\n'.join([SCRIPT.replace('INSTANCE', INSTANCE), attachments, limits, reasons, *parts, r"""
const disk=new Map(),localStorage={getItem:k=>disk.get(k)??null,setItem:(k,v)=>disk.set(k,v)};
const awake=setInterval(()=>{},50); // As a page, wait for the time limit.
(async()=>{
  const record={requestId:'one',verifiedPeer:true,peerSender:'Fixture@lab',senderId:2,question:'Which?'};
  stickerRecords.set('one',record);
  const ask={requestId:'one',peerSender:'Fixture@lab',question:'Which?'};
  record.peerPin=peerStickerPin(record.peerSender,2);
  const ready=await macPeerStickerReply(ask);calls.length=0;
  stickerRecords.clear(); // The Mac helper retained the pin, text and files.
  const answer=()=>macPeerStickerReply({...ask,pin:ready.pin,text,files});
  // Either one may finish its check first. The other must wait its turn.
  const both=(await Promise.all([answer(),answer()])).sort((a,b)=>(a.status==='busy')-(b.status==='busy'));
  console.log(JSON.stringify({ready:ready.attachments,first:both[0],second:both[1].status,again:(await answer()).status,calls}));clearInterval(awake);
})();"""])


def chosen(path):
    return dict(path=str(path), sourceVersion=backend.attachment_source_version(os.stat(path)))


def transcript(root, harness):
    """The conversation that ties a fixture agent to its folder, as each harness records it."""
    session = '12345678-1234-4321-8421-123456789abc'
    folder = root / 'record'
    row = dict(program=harness, history_session_id=session)
    if harness == 'agy':
        folder = folder / 'antigravity-cli/brain' / session / '.system_generated/logs'
        row.update(program='antigravity-cli', history_workspace=str(root))
    path = folder / {'hermes': 'state.db', 'agy': 'transcript.jsonl'}.get(harness, 'session.jsonl')
    folder.mkdir(parents=True)
    if harness == 'hermes':
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE sessions(id TEXT PRIMARY KEY,source TEXT,cwd TEXT)')
            db.execute('CREATE TABLE messages(id INTEGER PRIMARY KEY,session_id TEXT)')
            db.execute('INSERT INTO sessions VALUES(?,?,?)', (session, 'cli', str(root)))
    else:
        path.write_text(json.dumps({
            'codex': dict(type='session_meta', payload=dict(cwd=str(root))),
            'claude': dict(type='user', sessionId=session, cwd=str(root), message=dict(role='user', content='Hello')),
            'dsh': dict(type='session', version=4, id=session, cwd=str(root)),
        }.get(harness, {})) + '\n')
    return dict(row, transcript_path=str(path))


def binding_fields():
    """What telemetry really answers about one agent's conversation."""
    tree = ast.parse((recipient.telemetry_root() / 'dashboard/server.py').read_text(encoding='utf-8'))
    return next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'HISTORY_BINDING_FIELDS')


@contextlib.asynccontextmanager
async def dashboard(monkeypatch, root, harness, twist):
    row = dict(transcript(root, harness), name='Fixture', running=True, retired=False, retired_but_alive=False,
               category='live', created=1, observation=dict(state='observed'), mail_linked=True,
               mail_instance_id=INSTANCE, mail_agent_id=2, history_receipt_ts='2026-12-25T00:00:00Z',
               history_binding='unconfirmed' if twist == 'unbound' else 'bound')

    async def version(_):
        return web.json_response(dict(api=60, scope_mode='instance', mail_instance_id=INSTANCE))

    async def agents(_):
        return web.json_response(dict(scope='live', scope_mode='instance', mail_instance_id=INSTANCE, agents=[row]))

    async def binding(_):
        answer = {key: row.get(key) for key in binding_fields()}
        if twist == 'other':
            answer.update(mail_instance_id=INSTANCE, mail_agent_id=3)
        if twist == 'replaced':  # Another agent takes the name while the folder is looked up.
            row['mail_agent_id'] = 3
        return web.json_response(dict(ok=True, agent=answer))
    app = web.Application()
    app.router.add_get('/api/version', version)
    app.router.add_get('/api/agents', agents)
    app.router.add_get('/api/agents/Fixture/history-binding', binding)
    async with TestServer(app, host='127.0.0.1') as server:
        monkeypatch.setattr(backend, 'DASHBOARD_URL', str(server.make_url('/')).rstrip('/'))
        yield


async def reply(monkeypatch, harness, text, files, twist=''):
    async with recipient.sending_computer(monkeypatch, harness) as computer, \
            dashboard(monkeypatch, computer.root, harness, twist), computer.cockpit() as cockpit:
        # Typing several lines into each harness has its own tests. Keep the words given to its terminal.
        entered = []

        async def typed(_, words, *, valid, claim, **__):
            assert valid() and claim()
            entered.append(words)
            return 'accepted'
        monkeypatch.setattr(cockpit.bridge(), 'send_confirmed_input', typed)
        origin = str(cockpit.origin).rstrip('/')
        arguments = (origin, mobile_input.CONTRACT, harness, text, files, twist)
        node = await asyncio.create_subprocess_exec(
            'node', '-e', cockpit_source(twist == 'slow'), *map(json.dumps, arguments),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, error = await asyncio.wait_for(node.communicate(), 25)
        assert node.returncode == 0, error.decode()
        saved = {path.name: path.read_bytes() for path in computer.root.glob('.orrery-input-*/[!.]*')}
        return json.loads(out), entered, saved


@pytest.mark.asyncio
@pytest.mark.parametrize('harness', editors.COMMANDS)
async def test_the_file_arrives_once_in_the_form_each_harness_reads(monkeypatch, tmp_path, harness):
    note = tmp_path / '会議 メモ.md'
    note.write_text('fixture words')
    result, entered, saved = await reply(monkeypatch, harness, 'Use this.', [chosen(note)])
    assert (result['ready'], result['first'], result['second'], result['again']) == (
        '1', dict(status='accepted'), 'busy', 'unavailable')
    (name, raw), (label, shown) = sorted(saved.items())
    mark, end = ('@', ' ') if harness == 'claude' else ('', '')  # The space closes Claude's file list.
    message, = entered
    assert raw == b'fixture words' and name.endswith('.md')
    assert label == name + '.label' and shown.decode() == note.name
    words, path = message.rsplit('\n\n', 1)
    assert words == '[Sticker] Which?\n\nUse this.'
    assert re.fullmatch(rf'{mark}/\S+/\.orrery-input-files/{name}{end}', path)


@pytest.mark.asyncio
async def test_files_alone_are_an_answer(monkeypatch, tmp_path):
    from PIL import Image
    picture, note = tmp_path / 'one.png', tmp_path / 'two.csv'
    Image.new('RGB', (4, 4)).save(picture)
    note.write_text('a,b')
    result, entered, saved = await reply(monkeypatch, 'codex', '', [chosen(picture), chosen(note)])
    assert result['first'] == dict(status='accepted') and len(saved) == 4  # Each with its own name beside it.
    assert re.fullmatch(r'\[Sticker\] Which\?\n\n/\S+/\.orrery-input-images/\S+\.png\n/\S+/\.orrery-input-files/\S+\.csv', entered[0])


@pytest.mark.asyncio
@pytest.mark.parametrize('twist,status,reason', [
    ('gone', 'refused', 'Peer target changed.'),
    ('large', 'refused', 'note.txt is too large. Files for another computer must be under 9 MiB.'),
    ('old', 'refused', 'Remote agent Fixture is unavailable on lab.'),
    ('unbound', 'refused', 'note.txt: The agent’s folder on lab is unavailable. Reopen the agent and try again.'),
    ('other', 'refused', 'note.txt: The agent’s folder on lab is unavailable. Reopen the agent and try again.'),
    ('replaced', 'refused', 'Remote relay on lab refused: the remote terminal could not accept input.'),
    ('slow', 'refused', 'The files took too long. Nothing was sent.'),
    ('empty', 'refused', 'note.txt is empty.'),
    ('edited', 'refused', 'note.txt could not be read. Attach it again.'),
    ('huge', 'refused', 'note.txt is too large. Files for another computer must be under 9 MiB.'),
    ('invalid', 'invalid', None),
])
async def test_a_refusal_says_why_and_nothing_arrives(monkeypatch, tmp_path, twist, status, reason):
    note = tmp_path / 'note.txt'
    note.write_bytes(b'' if twist == 'empty' else b'0' * (10 * 1024 * 1024) if twist == 'huge' else b'words')
    files = [chosen(note)]
    if twist == 'edited':
        note.write_text('other words')
    if twist == 'invalid':
        files = [dict(path='relative', sourceVersion='1:2:3:4:5')]
    result, entered, saved = await reply(monkeypatch, 'claude', 'Use this.', files, twist)
    assert (result['first']['status'], result['first'].get('reason')) == (status, reason)
    assert not entered and (twist == 'gone' or not saved) and 'commit' not in result['calls']


@pytest.mark.asyncio
async def test_a_lost_receipt_is_unknown_and_never_sent_again(monkeypatch, tmp_path):
    note = tmp_path / 'note.txt'
    note.write_text('words')
    result, entered, _ = await reply(monkeypatch, 'claude', 'Use this.', [chosen(note)], 'lost')
    assert result['first'] == dict(status='unknown') and result['again'] == 'unavailable' and len(entered) == 1


@pytest.mark.asyncio
async def test_only_a_chosen_regular_file_is_read(tmp_path):
    from aiohttp.test_utils import TestClient
    note, link = tmp_path / 'note.txt', tmp_path / 'link.txt'
    note.write_text('words')
    link.symlink_to(note)
    app = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
    app.router.add_post('/file', backend.serve_sticker_reply_file)
    async with TestClient(TestServer(app)) as client:
        async def read(body, **headers):
            async with client.post('/file', json=body, headers=headers) as response:
                return response.status, await response.read()
        good = chosen(note)
        assert await read(good) == (200, b'words')
        assert (await read(good, Origin='https://example.invalid'))[0] == 403
        for path in (link, tmp_path, tmp_path / 'missing'):
            assert (await read(dict(good, path=str(path))))[0] == 422
        for bad in (dict(good, sourceVersion='x'), dict(good, path='note.txt'), dict(good, path=f'{tmp_path}/../x'),
                    dict(good, more=1), [], dict(path=good['path'])):
            assert (await read(bad))[0] == 400
        assert (await read(dict(good, sourceVersion='1:2:3:4:5')))[0] == 422


def test_the_reason_for_a_refused_upload_is_shown():
    import subprocess
    page = recipient.COCKPIT.read_text(encoding='utf-8')
    parts = [re.search(r'^const REMOTE_RELAY_CODE_REASONS=.*?^};', page, re.M | re.S)[0]]
    parts += [re.search(rf'^(?:async )?function {name}\(.*?^}}', page, re.M | re.S)[0]
              for name in ('remoteRelayErrorMessage', 'remoteAttachmentRefusal', 'uploadRemoteAttachments')]
    script = '\n'.join(parts) + r"""
const readRemoteEntryBase64=async()=>'AA==';let answer;
globalThis.fetch=async()=>Response.json(answer,{status:503});
(async()=>{
  const told=[];
  for(const [kind,error] of JSON.parse(process.argv[1])){
    answer=error?{error}:null;
    await uploadRemoteAttachments({name:'Fixture',machine:'lab'},[{file:{},kind,name:'one.png'}],{mode:'mobile_input'})
      .catch(e=>told.push(e.message));
  }
  console.log(JSON.stringify(told));
})();"""
    codes = [('image', 'image_too_large'), ('image', 'image_format_unsupported'), ('image', 'image_workspace_unavailable'),
             ('file', 'file_save_failed'), ('file', 'file_strange'), ('image', 'mobile_relay_unavailable'), ('image', None)]
    done = subprocess.run(['node', '-e', script, json.dumps(codes)], capture_output=True, text=True, timeout=10)
    assert done.returncode == 0, done.stderr
    offline = 'Remote relay on lab is unavailable (offline or disabled).'
    assert json.loads(done.stdout) == [
        'one.png: Choose a file under 9 MiB.', 'one.png: Export it as a single-frame PNG, JPEG or WebP.',
        'one.png: The agent’s folder on lab is unavailable. Reopen the agent and try again.',
        'one.png: lab could not save it. Check its disk space and permissions.',
        'Remote relay error (file_strange).', offline, offline]
