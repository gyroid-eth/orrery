"""Desktop PDF chip visibility: keep user-role attachments, hide agent show_files PDFs without pdf_location."""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_preview import call
from test_conversation_review_regressions import cockpit, stable_roster
from conversation_preview import ReferenceStore


def _make_attachment(workspace: Path, name: str, data: bytes) -> str:
    folder = workspace / '.orrery-input-files'
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    marker = folder / '.gitignore'
    marker.write_bytes(b'*\n')
    marker.chmod(0o600)
    digest = hashlib.sha256(name.encode()).hexdigest()[:32]
    path = folder / f'{digest}.pdf'
    path.write_bytes(data)
    path.chmod(0o600)
    label = folder / f'{digest}.pdf.label'
    label.write_text(name, encoding='utf-8')
    label.chmod(0o600)
    return f'./.orrery-input-files/{digest}.pdf'


def _decorate_event(workspace: Path, item: dict, event: dict) -> dict:
    transcript = workspace / 'bound.jsonl'
    header = {'type': 'session_meta', 'payload': {'cwd': str(workspace)}}
    first = (json.dumps(header) + '\n').encode()
    transcript.write_bytes(first + (json.dumps(item) + '\n').encode())
    row = dict(name='ReviewFixture', program='codex', history_binding='bound',
               transcript_path=str(transcript), native_session_id='fixture')
    store = ReferenceStore(workspace_roots=[workspace])
    decorated = dict(event, id=str(len(first)))
    with transcript.open('rb') as stream:
        store.decorate(row, stream, decorated)
    return decorated


def test_desktop_pdf_chips_match_event_role(cockpit, tmp_path):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js("currentAgents[0].parent_agent='ParentFixture';document.dispatchEvent(new Event('oc:agents'))")

    pdf_bytes = b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n%%EOF\n'
    human_rel = _make_attachment(tmp_path, 'human.pdf', pdf_bytes)
    parent_rel = _make_attachment(tmp_path, 'parent.pdf', pdf_bytes)
    shown_pdf = tmp_path / 'report.pdf'
    shown_pdf.write_bytes(pdf_bytes)
    shown_md = tmp_path / 'notes.md'
    shown_md.write_text('# Notes\n', encoding='utf-8')
    shown_853 = tmp_path / 'viewer.pdf'
    shown_853.write_bytes(pdf_bytes)

    human_text = f"Please check this PDF.\n\n{human_rel}"
    human_event = _decorate_event(
        tmp_path,
        {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': human_text}]}},
        {'kind': 'text', 'role': 'user', 'text': human_text, 'ts': '2026-12-25T10:00:00Z'},
    )
    human_event['id'] = 'human-pdf'

    parent_text = (
        'You are ReviewFixture. The parent agent is ParentFixture. '
        'The child name ReviewFixture is already reserved, so do not register under another name.\n\n'
        f"{parent_rel}"
    )
    parent_event = _decorate_event(
        tmp_path,
        {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': parent_text}]}},
        {'kind': 'text', 'role': 'user', 'text': parent_text, 'ts': '2026-12-25T10:00:02Z'},
    )
    parent_event['id'] = 'parent-pdf'

    agent_event = _decorate_event(
        tmp_path,
        call('mcp__orrery_mail__show_files', {'paths': [str(shown_pdf), str(shown_md)]}),
        {'kind': 'tool', 'role': 'assistant', 'text': 'mcp__orrery_mail__show_files', 'ts': '2026-12-25T10:00:04Z'},
    )
    agent_event['id'] = 'agent-pdf'

    agent_853_event = _decorate_event(
        tmp_path,
        call('mcp__orrery_mail__show_files', {'paths': [str(shown_853)]}),
        {'kind': 'tool', 'role': 'assistant', 'text': 'mcp__orrery_mail__show_files', 'ts': '2026-12-25T10:00:06Z'},
    )
    agent_853_event['id'] = 'agent-853'
    for ref in agent_853_event.get('references', []):
        ref['pdf_location'] = 'deadbeef'

    # Confirm real decorate_attachments() / decorate() emitted the references.
    assert any(r['label'].endswith('.pdf') for r in human_event.get('references', [])), human_event
    assert any(r['label'].endswith('.pdf') for r in parent_event.get('references', [])), parent_event
    assert any(r['label'] == 'report.pdf' for r in agent_event.get('references', [])), agent_event
    assert any(r['label'] == 'notes.md' for r in agent_event.get('references', [])), agent_event

    payload = json.dumps({
        'mode': 'cursor',
        'provider': 'claude',
        'has_older': False,
        'after': 'c:4',
        'events': [human_event, parent_event, agent_event, agent_853_event],
    })
    js(f"conversationView.close();OrreryConversationSource.Source.prototype.read=async()=>({payload});conversationView.open();")
    wait("document.querySelector('[data-event-id=agent-853]')!==null")

    assert js("document.querySelector('[data-event-id=human-pdf]').classList.contains('conversation-human')") is True
    assert js("document.querySelector('[data-event-id=parent-pdf]').classList.contains('conversation-human')") is False

    human_chips = js("[...document.querySelectorAll('[data-event-id=human-pdf] .conversation-file')].map(e=>e.textContent.trim())")
    parent_chips = js("[...document.querySelectorAll('[data-event-id=parent-pdf] .conversation-file')].map(e=>e.textContent.trim())")
    agent_chips = js("[...document.querySelectorAll('[data-event-id=agent-pdf] .conversation-file')].map(e=>e.textContent.trim())")
    agent_853_chips = js("[...document.querySelectorAll('[data-event-id=agent-853] .conversation-file')].map(e=>e.textContent.trim())")

    assert any(c.endswith('.pdf') for c in human_chips), human_chips
    assert any(c.endswith('.pdf') for c in parent_chips), parent_chips
    assert not any('report.pdf' in c for c in agent_chips), agent_chips
    assert any('notes.md' in c for c in agent_chips), agent_chips
    assert any('viewer.pdf' in c for c in agent_853_chips), agent_853_chips


def test_a_pdf_that_another_computers_agent_showed_opens(cockpit):
    js, wait, _, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js("""localStorage.removeItem('oc-term-default-view');
      const real=window.fetch;window.reads=[];
      window.fetch=async(url,options)=>{
        const start='/telemetry/peer-relay/peer-fixture/view/conversation';
        if(!String(url).startsWith(start))return real(url,options);
        const [path,query]=url.slice(start.length).split('?');reads.push([options?.method||'GET',path]);
        if(path==='/preview')return Response.json({ok:true,kind:'pdf',mime:'application/pdf',label:'report.pdf',media_ref:'4'.repeat(32)});
        if(path==='/document-media')return new Response(null,{headers:{'Content-Type':'application/pdf'}});
        return Response.json({ok:true,after:'1',before:null,has_older:false,events:[
          {id:'1',kind:'tool',role:'assistant',text:'mcp__orrery_mail__show_files',shown:true,
           files:[{label:'report.pdf',kind:'file',ref:'3'.repeat(32)},{label:'gone.pdf',kind:'file'}]}]});
      };
      OC.peer.openRemoteAgentTab({name:'RemoteFixture',program:'codex',history_binding:'bound'},{slug:'peer-fixture',name:'Peer Fixture'});""")
    wait("document.querySelector('[data-event-id=\"1\"] .conversation-file')!==null")
    assert js("[...document.querySelectorAll('[data-event-id=\"1\"] .conversation-file')].map(e=>e.lastChild.textContent)") == ['report.pdf']
    js("document.querySelector('[data-event-id=\"1\"] .conversation-file').click()")
    wait("document.querySelector('.conversation-preview iframe.conversation-markdown-pdf')?.src.endsWith('/document-media?name=RemoteFixture&ref='+'4'.repeat(32))")
    assert js("reads.filter(([,path])=>path)") == [['GET', '/preview'], ['HEAD', '/document-media']]
