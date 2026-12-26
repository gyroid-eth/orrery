import asyncio
import base64, json, re, subprocess
from pathlib import Path
from types import SimpleNamespace
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import orrery_backend as backend

def test_generated_hundred_notes_file_is_saved_exactly(monkeypatch, tmp_path):
    asyncio.run(_check_generated_hundred_notes(monkeypatch, tmp_path))


async def _check_generated_hundred_notes(monkeypatch, tmp_path):
    workspace=tmp_path/'working folder'
    workspace.mkdir()
    state=SimpleNamespace(bridge=SimpleNamespace(_incarnation='a'*32))
    monkeypatch.setattr(backend,'composer_pane_state',lambda app,name,pane: state if (name,pane)==('Fixture','%40') else None)
    async def cwd(app,name,pane):
        assert (name,pane)==('Fixture','%40')
        return workspace
    monkeypatch.setattr(backend,'pane_probe_cwd',cwd)
    q=[dict(agent='Fixture',path='report.pdf',heading=f'PDF page hint {(i%3)+1} · TeX location unverified',text=f' 引用{i}: 日本語\n👋 |  ',comment=f' コメント{i}: 修正\n  ') for i in range(100)]
    script='require("./conversation_document_quote.js"); const d=JSON.parse(process.argv[1]);process.stdout.write(global.OrreryDocumentQuote.formatDesktopNoteBundle(d,"").text);'
    raw=subprocess.check_output(['node','-e',script,json.dumps(dict(agent='Fixture',quotes=q),ensure_ascii=False)],cwd=Path(__file__).resolve().parents[1])
    decoded=raw.decode('utf-8')
    assert [json.loads(l[len('Quote: '):]) for l in decoded.splitlines() if l.startswith('Quote: ')]==[n['text'] for n in q]
    assert [json.loads(l[len('Instruction: '):]) for l in decoded.splitlines() if l.startswith('Instruction: ')]==[n['comment'] for n in q]
    app=web.Application(middlewares=[backend.own_page_only,backend.json_writes_only])
    app.router.add_post('/telemetry/prompt-attachment',backend.serve_prompt_attachment)
    async with TestClient(TestServer(app)) as client:
        body=dict(session='Fixture',paneId='%40',incarnation='a'*32,kind='file',format='txt',label='orrery-document-notes.txt',data=base64.b64encode(raw).decode('ascii'))
        wrong=await client.post('/telemetry/prompt-attachment',json={**body,'incarnation':'b'*32})
        assert wrong.status==409
        assert not (workspace/'.orrery-input-files').exists()
        response=await client.post('/telemetry/prompt-attachment',json=body)
        data=await response.json()
        assert response.status==200,data
        assert re.fullmatch(r'\./\.orrery-input-files/[a-f0-9]{32}\.txt',data['path'])
        saved=workspace/data['path']
        assert saved.read_bytes()==raw
        assert saved.stat().st_mode&0o777==0o600
        assert len(list(saved.parent.glob('*.txt')))==1
