"""Files chosen on a sticker reach its sender on another computer, or the sticker says why not."""

import asyncio
import json
import os
from pathlib import Path
import re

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
const remoteRelayErrorMessage=code=>'Remote relay refused: '+code+'.';
const validMailInstanceId=()=>true,peerAgentId=Number;
class FileReader{readAsDataURL(file){file.arrayBuffer().then(b=>{
  this.result='data:;base64,'+Buffer.from(b).toString('base64');this.onload();},()=>this.onerror());}}
const agent={name:'Fixture',agent_id:2,mail_instance_id:'INSTANCE'};
const peerStickerRoute=()=>present?{identity:'same agent',tab:{key:'Fixture@lab',name:'Fixture',machine:'lab',agent}}:null;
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
  return response;
};
"""


def cockpit_source(slow=False):
    page = recipient.COCKPIT.read_text(encoding='utf-8')
    names = ('validStickerFiles', 'peerStickerPin', 'sendPeerSticker', 'peerStickerEntries', 'deliverPeerSticker',
             'macPeerStickerReply', 'readRemoteEntryBase64', 'acquireRemoteTerminalSession',
             'previewRemoteTerminalSession', 'uploadRemoteAttachments', 'relayRemotePrompt', 'remoteTextRefusal',
             'forgetSticker')
    parts = [re.search(rf'^(?:async )?function {name}\(.*?^}}', page, re.M | re.S)[0] for name in names[:-1]]
    limits = re.search(r'^const PEER_STICKER_FILES_MS=.*$', page, re.M)[0]
    if slow:
        limits = re.sub(r'FILES_MS=\d+', 'FILES_MS=600', limits)
    attachments = (recipient.COCKPIT.with_name('prompt_attachments.js')).read_text(encoding='utf-8')
    return '\n'.join([SCRIPT.replace('INSTANCE', INSTANCE), attachments, limits, *parts, r"""
const forgetSticker=id=>stickerRecords.delete(id);
const awake=setInterval(()=>{},50); // As a page, wait for the time limit.
(async()=>{
  const record={requestId:'one',verifiedPeer:true,peerSender:'Fixture@lab',senderId:2,question:'Which?'};
  stickerRecords.set('one',record);
  const ask={requestId:'one',peerSender:'Fixture@lab',question:'Which?'};
  record.peerPin=peerStickerPin(record.peerSender,2);
  const ready=await macPeerStickerReply(ask);calls.length=0;
  const answer=()=>macPeerStickerReply({...ask,pin:ready.pin,text,files});
  const both=await Promise.all([answer(),answer()]);
  console.log(JSON.stringify({ready:ready.attachments,first:both[0],second:both[1].status,again:(await answer()).status,calls}));clearInterval(awake);
})();"""])


def chosen(path):
    return dict(path=str(path), sourceVersion=backend.attachment_source_version(os.stat(path)))


async def reply(monkeypatch, harness, text, files, twist=''):
    async with recipient.sending_computer(monkeypatch, harness) as computer, computer.cockpit() as cockpit:
        async def verified(*_):
            return True

        async def instance():
            return INSTANCE

        async def workspace(_):
            return computer.root
        cockpit.coordinator.image_workspace = workspace
        cockpit.coordinator.verify_instance_target = verified
        # Typing several lines into each harness has its own tests. Keep the words given to its terminal.
        entered = []

        async def typed(_, words, *, valid, claim, **__):
            assert valid() and claim()
            entered.append(words)
            return 'accepted'
        monkeypatch.setattr(cockpit.bridge(), 'send_confirmed_input', typed)
        cockpit.coordinator.instance_identity = instance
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
    ('large', 'refused', 'note.txt exceeds the remote upload size limit (12 MiB).'),
    ('old', 'refused', 'Remote relay refused: not_found.'),
    ('slow', 'refused', 'The files took too long. Nothing was sent.'),
    ('empty', 'refused', 'note.txt is empty.'),
    ('edited', 'refused', 'note.txt could not be read. Attach it again.'),
    ('huge', 'refused', 'note.txt exceeds the remote upload size limit (12 MiB).'),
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
    result, entered, _ = await reply(monkeypatch, 'claude', 'Use this.', files, twist)
    assert (result['first']['status'], result['first'].get('reason')) == (status, reason)
    assert not entered and 'commit' not in result['calls']


@pytest.mark.asyncio
async def test_a_lost_receipt_is_unknown_and_never_sent_again(monkeypatch, tmp_path):
    note = tmp_path / 'note.txt'
    note.write_text('words')
    result, entered, _ = await reply(monkeypatch, 'claude', 'Use this.', [chosen(note)], 'lost')
    assert result['first'] == dict(status='unknown') and result['again'] == 'unavailable' and len(entered) == 1


@pytest.mark.asyncio
async def test_only_a_chosen_regular_file_is_read(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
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
