"""Recorded notification/send projection, generated native formats only."""
import json,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import conversation_history as history
from conversation_mail import received,received_queued
from test_conversation_providers import claude,dsh,line,row,make_db

NOTICE='ORRERY Mail notification: message from ParentFixture [high]: Review ready. Body (complete; no inbox fetch needed): Generated full message\nSecond line.'
PREVIEW='ORRERY Mail notification: message from ParentFixture [normal]: Short preview. Body preview: Generated excerpt ... Fetch inbox to read the rest.'
ID_NOTICE='ORRERY Mail notification: message #44060 from ParentFixture [high]: Review ready. Body (complete; no inbox fetch needed): Generated full message\nSecond line.'
ID_PREVIEW='ORRERY Mail notification: message #44061 from ParentFixture [normal]: Short preview. Body preview: Generated excerpt ... Fetch inbox to read the rest.'
ID_FETCH='ORRERY Mail notification: message #44062 from ParentFixture [normal]: No body. Please call fetch_inbox to read it.'
ARGS=dict(to=['ParentFixture'],subject='Generated report',body_md='Generated outgoing body',importance='normal',registration_token='HIDDEN_TOKEN',auth=dict(token='HIDDEN_AUTH'))
TOOL='mcp__orrery_mail__send_message'

def native(tmp_path,p,text=NOTICE,args=None,tool=TOOL):
    path=tmp_path/('state.db' if p=='hermes' else 'fixture.jsonl')
    if p=='codex':
        payload=dict(type='function_call',name=tool,arguments=json.dumps(args)) if args is not None else dict(type='message',role='user',content=[dict(type='input_text',text=text)])
        path.write_bytes(line(dict(type='response_item',payload=payload)));r=row(path,'codex')
    elif p=='claude':
        path.write_bytes(line(claude('assistant',[dict(type='tool_use',id='fixture',name=tool,input=args)]) if args is not None else claude('user',text)));r=row(path,'claude-code')
    elif p=='dsh':
        event=dsh('tool/call',dict(name=tool,arguments=json.dumps(args))) if args is not None else dsh('user/message',dict(source=dict(kind='user'),content=[dict(type='text',text=text)]))
        path.write_bytes(line(dict(type='session',version=4,id='fixture-session'))+line(event));r=row(path,'dsh')
    else:
        db=make_db(path)
        calls=json.dumps([dict(function=dict(name=tool,arguments=json.dumps(args)))]) if args is not None else None
        db.execute('INSERT INTO messages(session_id,role,content,tool_calls,timestamp) VALUES(?,?,?,?,?)',('fixture-session','assistant' if args is not None else 'user','' if args is not None else text,calls,1793775600));db.commit();db.close();r=row(path,'hermes')
    with history.open_reader(r) as reader:return reader.read_page()['events']

@pytest.mark.parametrize('provider',['codex','claude','dsh','hermes'])
@pytest.mark.parametrize('text,coverage,message_id',[
    (NOTICE,'complete',None),
    (PREVIEW,'preview',None),
    (ID_NOTICE,'complete',44060),
    (ID_PREVIEW,'preview',44061),
    (ID_FETCH,'unavailable',44062),
    ('ORRERY Mail notification: message from ParentFixture [normal]: No body. Please call fetch_inbox to read it.','unavailable',None),
    pytest.param(
        'ORRERY Mail notification: message #44063 from ParentFixture [normal]: Short preview. '
        'Body preview: Generated excerpt ... Call the ORRERY Mail fetch_inbox tool to read the rest.',
        'preview',44063,id='named-tool-preview-with-ellipsis',
    ),
    pytest.param(
        'ORRERY Mail notification: message from ParentFixture [normal]: Short preview. '
        'Body preview: Generated excerpt Call the ORRERY Mail fetch_inbox tool to read the rest.',
        'preview',None,id='named-tool-preview',
    ),
    pytest.param(
        'ORRERY Mail notification: message #44064 from ParentFixture [normal]: '
        'No body. Please call the ORRERY Mail fetch_inbox tool to read it.',
        'unavailable',44064,id='named-tool-without-body',
    ),
])
def test_recorded_notification_is_mail_with_coverage(tmp_path,provider,text,coverage,message_id):
    event=native(tmp_path,provider,text)[0]
    assert event['kind']=='mail'
    assert event['mail'][0]['direction']=='received'
    assert event['mail'][0]['sender']=='ParentFixture'
    assert event['mail'][0]['coverage']==coverage
    assert event['mail'][0]['message_id']==message_id
    assert 'fetch_inbox' not in event['mail'][0]['body']
    if coverage=='preview':
        assert event['mail'][0]['body']=='Generated excerpt'
    elif coverage=='unavailable':
        assert event['mail'][0]['body']==''

# Telemetry's Mail watcher ends the first notice after a resume with this, for the agent.
RESUMED=' [ORRERY: you were closed and resumed. Your file reservations have ended; reserve files again before you edit.]'
ONE_LINE=ID_NOTICE.replace('\n',' ⏎ ')+' '
each_coverage=pytest.mark.parametrize('text',[ONE_LINE,ID_PREVIEW,ID_FETCH],ids=['complete','preview','no-body'])

@pytest.mark.parametrize('provider',['codex','claude','dsh','hermes'])
@each_coverage
def test_the_sentence_added_after_a_resume_does_not_change_the_card(tmp_path,provider,text):
    shown=[]
    for name,notice in (('plain',text),('resumed',text+RESUMED)):
        (tmp_path/name).mkdir()
        event=native(tmp_path/name,provider,notice)[0]
        shown.append((event['kind'],event['text'],event.get('mail')))
    assert shown[0]==shown[1] and shown[0][0]=='mail'

@each_coverage
def test_padding_or_typed_text_after_that_sentence_is_read_as_before(text):
    event=dict(kind='text',role='user')
    for pad in ('',' '*40):
        assert received(dict(event,text=text+RESUMED+pad))==received(dict(event,text=text+pad))
        typed=pad+'\nTyped by a person'
        plain=received_queued(dict(event,text=text+typed))
        assert received_queued(dict(event,text=text+RESUMED+typed))==plain and plain['mail']

def test_a_quote_of_that_sentence_stays_visible():
    quote=dict(kind='text',role='user',text='The log says'+RESUMED)
    assert received(quote)==quote and received_queued(quote)==quote
    assert RESUMED in received(dict(quote,text=ONE_LINE+RESUMED+' twice'))['mail'][0]['body']

@pytest.mark.parametrize('provider',['codex','claude','dsh','hermes'])
def test_send_is_mail_allowlist_not_raw_arguments_or_confirmation(tmp_path,provider):
    event=native(tmp_path,provider,args=ARGS)[0]
    assert event['kind']=='mail'
    assert event['mail'][0]['direction']=='sent'
    assert event['mail'][0]['coverage']=='request'
    assert event['mail'][0]['recipients']==['ParentFixture']
    assert event['mail'][0]['subject']=='Generated report'
    assert event['mail'][0]['body']=='Generated outgoing body'
    assert 'HIDDEN' not in json.dumps(event)

@pytest.mark.parametrize('provider',['codex','claude','dsh','hermes'])
def test_ordinary_quoted_notification_and_unrelated_send_stay_ordinary(tmp_path,provider):
    assert native(tmp_path,provider,'Please discuss this example:\n'+NOTICE)[0]['kind']=='text'
    path=tmp_path/'other';path.mkdir()
    assert native(path,provider,args=ARGS,tool='mcp__another_service__send_message')[0]['kind']=='tool'


def test_codex_static_exec_mail_projection_rejects_quoted_and_computed_calls(tmp_path):
    code='await tools.mcp__orrery_mail__send_message('+json.dumps(ARGS)+');'
    def read(text):
        return history.codex_event(line(dict(type='response_item',payload=dict(type='custom_tool_call',name='functions.exec',input=text))),0)
    result=read(code)
    assert result['kind']=='tool' and result['mail'][0]['subject']=='Generated report'
    assert read(json.dumps(dict(code=code)))['mail'][0]['subject']=='Generated report'
    assert read(json.dumps(code))['kind']=='tool'
    assert read('await tools.mcp__orrery_mail__send_message(dynamicArgs)')['kind']=='tool'


def test_mail_projection_shows_body_verbatim_caps_and_never_exports_auth_or_results():
    from conversation_mail import sent,received,MAX_BODY
    event=dict(id='fixture',kind='tool',role='assistant',text=TOOL)
    value=dict(ARGS,importance=[],body_md='api_key=fixture-secret\n'+'z'*(MAX_BODY+100))
    result=sent(event,TOOL,value)
    mail=result['mail'][0]
    assert mail['importance']=='normal' and mail['truncated'] and len(mail['body'])<=MAX_BODY
    assert mail['body'].startswith('api_key=fixture-secret\n') and 'HIDDEN_' not in json.dumps(result)
    assert sent(event,['invalid'],value)==event
    assert sent(event,TOOL,[])==event
    user=dict(id='n',kind='text',role='user',text=NOTICE.replace('Generated full message','password=fixture-secret'))
    assert 'password=fixture-secret' in json.dumps(received(user))


def test_mail_static_batch_is_bounded_and_quoted_tool_text_is_not_a_send():
    from conversation_mail import sent,MAX_ITEMS,MAX_TOTAL
    event=dict(id='fixture',kind='tool',role='assistant',text='functions.exec')
    args=dict(ARGS,body_md='x'*16384)
    code=';'.join('await tools.mcp__orrery_mail__send_message('+json.dumps(args)+')' for _ in range(10))
    result=sent(event,'functions.exec',code)
    assert 0<len(result['mail'])<=MAX_ITEMS
    assert sum(len(item['body']) for item in result['mail'])<=MAX_TOTAL
    assert sent(event,'functions.exec','// '+code)==event


def test_complete_recorded_body_keeps_full_text_within_existing_reader_limit(tmp_path):
    body='Generated long body. '*1500+'END_FULL_MAIL'
    event=native(tmp_path,'codex',NOTICE.split('Generated full message')[0]+body)[0]
    assert event['mail'][0]['body']==body and not event['mail'][0]['truncated']

@pytest.mark.parametrize('tool',['mcp__agentstack__send_message','mcp_agentstack_send_message'])
def test_bound_proxy_aliases_inside_static_exec_preserve_tool_projection(tool):
    from conversation_mail import sent
    event=dict(id='fixture',kind='tool',role='assistant',text='functions.exec')
    code='await tools.'+tool+'('+json.dumps(ARGS)+');'
    result=sent(event,'functions.exec',code)
    assert result['kind']=='tool' and result['text']=='functions.exec'
    assert result['mail'][0]['subject']==ARGS['subject']
    assert 'HIDDEN_' not in json.dumps(result)


@pytest.mark.parametrize('raw_id,expected', [
    ('1', 1),
    ('44060', 44060),
    ('9'*18, 999999999999999999),
    ('9'*19, None),
    ('0', None),
    ('00044060', None),
    ('9'*5000, None),
])
def test_message_ids_are_bounded_before_int_conversion(raw_id, expected):
    from conversation_mail import received
    text = ('ORRERY Mail notification: message #'+raw_id+' from ParentFixture [normal]: '
            'Subject. Body preview: Short ... Fetch inbox to read the rest.')
    result = received(dict(id='fixture', kind='text', role='user', text=text))
    assert result['kind'] == 'mail'
    assert result['mail'][0]['message_id'] == expected
    assert result['mail'][0]['subject'] == 'Subject'


def test_a_huge_id_does_not_break_the_native_codex_projection(tmp_path):
    from conversation_history import codex_event
    text = ('ORRERY Mail notification: message #'+'9'*5000+' from ParentFixture [normal]: '
            'Subject. Body preview: Short ... Fetch inbox to read the rest.')
    raw = line(dict(type='response_item', payload=dict(
        type='message', role='user', content=[dict(type='input_text', text=text)])))
    event = codex_event(raw, 0)
    assert event['kind'] == 'mail'
    assert event['mail'][0]['message_id'] is None


@pytest.mark.parametrize('provider', ['codex', 'claude', 'dsh', 'hermes'])
def test_cross_machine_notification_with_id_and_machine_parses_as_mail(tmp_path, provider):
    from conversation_mail import received_queued, sent
    text = ('ORRERY Mail notification: message #12345 from AlphaAgent@node-b [high]: '
            'Cross-node review. Body (complete; no inbox fetch needed): Full remote message.')
    event = native(tmp_path, provider, text)[0]
    assert event['kind'] == 'mail'
    mail = event['mail'][0]
    assert mail['direction'] == 'received'
    assert mail['sender'] == 'AlphaAgent@node-b'
    assert mail['message_id'] == 12345
    assert mail['importance'] == 'high'
    assert mail['coverage'] == 'complete'
    assert mail['body'] == 'Full remote message.'

    queued = received_queued(dict(id='q-remote', kind='text', role='user', text=text))
    assert queued['kind'] == 'mail'
    assert queued['mail'][0]['sender'] == 'AlphaAgent@node-b'
    assert queued['mail'][0]['message_id'] == 12345

    queued_prefix = received_queued(dict(id='q-prefix', kind='text', role='user', text='Draft reply\n' + text))
    assert queued_prefix['queued_notice']['mail']['sender'] == 'AlphaAgent@node-b'
    assert queued_prefix['queued_notice']['mail']['message_id'] == 12345

    preview = ('ORRERY Mail notification: message #12346 from AlphaAgent@node-b [normal]: '
               'Short subject. Body preview: Excerpt ... Fetch inbox to read the rest.\nAcknowledged.')
    queued_reply = received_queued(dict(id='q-reply', kind='text', role='user', text=preview))
    assert queued_reply['kind'] == 'text'
    assert queued_reply['text'] == 'Acknowledged.'
    assert queued_reply['mail'][0]['sender'] == 'AlphaAgent@node-b'
    assert queued_reply['mail'][0]['message_id'] == 12346

    outgoing = sent(dict(id='s-remote', kind='tool', role='assistant', text=TOOL),
                    TOOL, dict(ARGS, to=['BetaAgent@node-b', 'LocalPeer']))
    assert outgoing['mail'][0]['recipients'] == ['BetaAgent@node-b', 'LocalPeer']


@pytest.mark.parametrize('bad_sender', ['AlphaAgent@', '@node-b', 'AlphaAgent@bad/host', 'AlphaAgent@' + 'a' * 65])
def test_cross_machine_sender_rejects_malformed_machine_suffix(bad_sender):
    from conversation_mail import received
    text = f'ORRERY Mail notification: message #12347 from {bad_sender} [normal]: Subject. Body (complete; no inbox fetch needed): Body.'
    result = received(dict(id='bad', kind='text', role='user', text=text))
    assert result['kind'] == 'text'


@pytest.mark.parametrize('text', [
    'ORRERY Mail notification: message from AlphaAgent [normal]: Ping. Body (complete; no inbox fetch needed): Hello.',
    'ORRERY Mail notification: message #12345 from AlphaAgent@node-b [high]: Ping. Body (complete; no inbox fetch needed): Hello.',
])
def test_pane_submission_recognizes_plain_and_id_mail_notifications(text):
    import pane_submission as submission
    for editor in ('agy', 'codex', 'dsh'):
        view = submission.Frame(Path('/tmp/fixture.sock'), 100, '%1', 200,
                                draft=text, waiting=False, scrolled=False, editor=editor)
        assert len(submission._notice_paste_digest(view, text)) == 32
        assert submission.same_notice(view, text)
    plain_view = submission.Frame(Path('/tmp/fixture.sock'), 100, '%1', 200,
                                  draft='Unrelated prompt', waiting=False, scrolled=False, editor='codex')
    assert submission._notice_paste_digest(plain_view, 'Unrelated prompt') == b''
    assert not submission.same_notice(plain_view, text)


def test_conversation_mail_js_renders_machine_badges_matching_cloud_tokens():
    import shutil, subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    bridge = Path(__file__).resolve().parents[1]
    mail_js = bridge / 'conversation_mail.js'
    cockpit_html = (bridge / 'cockpit.html').read_text(encoding='utf-8')
    for token in (
        '.conversation-mail-machine{',
        '.conversation-mail-machine.tone-local{',
        '.conversation-mail-machine.tone-peer-a{',
        '.conversation-mail-machine.tone-peer-b{',
        '.conversation-mail-machine.tone-peer-c{',
        'html[data-color-theme="light"] .conversation-mail-machine{',
        'html[data-color-theme="light"] .conversation-mail-machine.tone-peer-a{',
    ):
        assert token in cockpit_html

    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    class NodeStub {{
      constructor(tag, text = '') {{
        this.tagName = tag;
        this.children = [];
        this.dataset = {{}};
        this.attributes = {{}};
        this.style = {{ setProperty() {{}} }};
        this.hidden = false;
        this.title = '';
        this._className = '';
        this._text = text;
        this.classList = {{
          _set: new Set(),
          add: (...cs) => cs.forEach(c => this.classList._set.add(c)),
          remove: (...cs) => cs.forEach(c => this.classList._set.delete(c)),
          toggle: (c, f) => (f === undefined ? !this.classList._set.has(c) : f) ? this.classList._set.add(c) : this.classList._set.delete(c),
          contains: c => this.classList._set.has(c),
        }};
      }}
      get className() {{ return [...this.classList._set].join(' '); }}
      set className(v) {{ this.classList._set = new Set(String(v || '').split(/\\s+/).filter(Boolean)); }}
      get textContent() {{
        return this.children.length ? this.children.map(c => c.textContent).join('') : this._text;
      }}
      set textContent(v) {{ this.children = []; this._text = String(v ?? ''); }}
      setAttribute(k, v) {{ this.attributes[k] = String(v); }}
      getAttribute(k) {{ return this.attributes[k] ?? null; }}
      append(...nodes) {{ for (const n of nodes) this.appendChild(n); }}
      appendChild(n) {{
        const node = typeof n === 'string' ? new NodeStub('#text', n) : n;
        this.children.push(node);
        return node;
      }}
      prepend(n) {{ this.children.unshift(n); }}
      remove() {{}}
      addEventListener() {{}}
      matches() {{ return false; }}
      closest() {{ return null; }}
      getClientRects() {{ return []; }}
      querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }}
      querySelectorAll(sel) {{
        const cls = sel.startsWith('.') ? sel.slice(1) : null;
        const out = [];
        const walk = node => {{
          for (const ch of node.children) {{
            if (cls && ch.classList.contains(cls)) out.push(ch);
            walk(ch);
          }}
        }};
        walk(this);
        return out;
      }}
    }}
    const document = {{
      createElement: tag => new NodeStub(tag),
      createTextNode: text => new NodeStub('#text', text),
    }};
    const window = {{
      document,
      OrreryPeerFixture: {{
        getSnapshot: () => ({{
          machines: [
            {{ id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '\\u25C6', tone_token: 'local', isLocal: true }},
            {{ id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '\\u25B2', tone_token: 'peer-a', isLocal: false }},
            {{ id: 'inst-c', name: 'node-c', slug: 'node-c', glyph: '\\u25CF', tone_token: 'peer-b', isLocal: false }},
          ],
        }}),
      }},
    }};
    const sandbox = {{ window, document, Date, Number, Array, Set, Map, JSON, String, Boolean, Math, parseFloat: Number.parseFloat, encodeURIComponent }};
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync({json.dumps(str(mail_js))}, 'utf8'), sandbox);

    const receivedHost = new NodeStub('article');
    sandbox.window.OrreryConversationMail.render(
      {{ ts: '2026-12-07T02:00:00Z', mail: [{{ direction: 'received', sender: 'AlphaAgent@node-b', recipients: [], subject: 'Inbound', importance: 'high', coverage: 'complete', body: 'Hi' }}] }},
      receivedHost,
      {{ name: 'LocalAgent' }}
    );
    const sentHost = new NodeStub('article');
    sandbox.window.OrreryConversationMail.render(
      {{ ts: '2026-12-07T02:01:00Z', mail: [{{ direction: 'sent', sender: '', recipients: ['BetaAgent@node-c', 'GammaAgent@node-a', 'LocalPeer'], subject: 'Outbound', importance: 'normal', coverage: 'request', body: 'Bye' }}] }},
      sentHost,
      {{ name: 'LocalAgent' }}
    );

    sandbox.window.OrreryPeerFixture = undefined;
    const fallbackHost = new NodeStub('article');
    sandbox.window.OrreryConversationMail.render(
      {{ ts: '2026-12-07T02:02:00Z', mail: [{{ direction: 'received', sender: 'DeltaAgent@node-z', recipients: [], subject: 'Fallback', importance: 'normal', coverage: 'complete', body: 'Hey' }}] }},
      fallbackHost,
      {{ name: 'LocalAgent' }}
    );

    const summarize = host => host.querySelectorAll('.conversation-mail-peer').map(p => ({{
      peerName: p.dataset.peerName,
      peerRemote: p.dataset.peerRemote || null,
      displayName: p.querySelector('.conversation-mail-peer-name').textContent,
      badge: p.querySelector('.conversation-mail-machine') ? {{
        text: p.querySelector('.conversation-mail-machine').textContent,
        glyph: p.querySelector('.conversation-mail-machine-glyph')?.textContent ?? null,
        machine: p.querySelector('.conversation-mail-machine-name').textContent,
        tone: p.querySelector('.conversation-mail-machine').dataset.tone,
        classes: p.querySelector('.conversation-mail-machine').className,
      }} : null,
    }}));

    console.log(JSON.stringify({{
      received: summarize(receivedHost),
      sent: summarize(sentHost),
      fallback: summarize(fallbackHost),
    }}));
    """
    res = subprocess.run([node, '-e', script], text=True, capture_output=True, timeout=20)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)

    assert data['received'] == [
        {'peerName': 'AlphaAgent@node-b', 'peerRemote': '1', 'displayName': 'AlphaAgent',
         'badge': {'text': 'node-b', 'glyph': None, 'machine': 'node-b', 'tone': 'tone-peer-a', 'classes': 'conversation-mail-machine tone-peer-a'}},
        {'peerName': 'LocalAgent', 'peerRemote': None, 'displayName': 'LocalAgent', 'badge': None},
    ]
    assert data['sent'] == [
        {'peerName': 'LocalAgent', 'peerRemote': None, 'displayName': 'LocalAgent', 'badge': None},
        {'peerName': 'BetaAgent@node-c', 'peerRemote': '1', 'displayName': 'BetaAgent',
         'badge': {'text': 'node-c', 'glyph': None, 'machine': 'node-c', 'tone': 'tone-peer-b', 'classes': 'conversation-mail-machine tone-peer-b'}},
        {'peerName': 'GammaAgent@node-a', 'peerRemote': None, 'displayName': 'GammaAgent',
         'badge': {'text': 'node-a', 'glyph': None, 'machine': 'node-a', 'tone': 'tone-local', 'classes': 'conversation-mail-machine tone-local'}},
        {'peerName': 'LocalPeer', 'peerRemote': None, 'displayName': 'LocalPeer', 'badge': None},
    ]
    assert data['fallback'][0] == {
        'peerName': 'DeltaAgent@node-z', 'peerRemote': '1', 'displayName': 'DeltaAgent',
        'badge': {'text': 'node-z', 'glyph': None, 'machine': 'node-z', 'tone': 'tone-peer-a', 'classes': 'conversation-mail-machine tone-peer-a'},
    }
    assert data['fallback'][1]['badge'] is None


def test_remote_mail_peer_button_has_no_box_border_or_gray_fill(tmp_path):
    import re, shutil, subprocess
    bridge = Path(__file__).resolve().parents[1]
    cockpit_html = (bridge / 'cockpit.html').read_text(encoding='utf-8')
    assert 'button.conversation-mail-peer' in cockpit_html
    assert 'button.conversation-mail-peer:disabled' in cockpit_html
    assert 'button.conversation-mail-peer[data-peer-remote="1"]' in cockpit_html
    assert 'html[data-color-theme="light"] button.conversation-mail-peer[data-peer-remote="1"]' in cockpit_html

    chromium = shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
    if not chromium:
        pytest.skip('chromium not installed')

    style_match = re.search(r'<style>(.*?)</style>', cockpit_html, re.S)
    assert style_match, 'inline <style> missing from cockpit.html'
    view_css = (bridge / 'conversation_view.css').read_text(encoding='utf-8')
    mail_js = (bridge / 'conversation_mail.js').read_text(encoding='utf-8')
    fn_start = cockpit_html.index('function configureReaderAgentButton(')
    fn_end = cockpit_html.index('function paintSplitRoles(', fn_start)
    configure_fn = cockpit_html[fn_start:fn_end]

    html_doc = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>{style_match.group(1)}</style>
<style>{view_css}</style>
</head>
<body>
<div id="host" class="conversation-panel"></div>
<pre id="out"></pre>
<script>
const soloSession = '';
const currentAgents = [{{ name: 'LocalPeer', running: true }}];
const currentAgentNamed = name => currentAgents.find(a => a.name === name) || null;
const agentHasNoTerminal = () => false;
const selectAgent = () => {{}};
const activeSession = () => '';
const conversationView = {{ open() {{}} }};
const jumpToSessionTarget = () => {{}};
// No peer agent matches these names, so they keep the unlinked remote style.
const peerAgentForDisplayName = () => null;
const currentPeerSnapshotForPortrait = () => window.OrreryPeerFixture.getSnapshot();
const findMachineInSnapshot = (snap, slug) => snap.machines.find(m => m.slug === slug);
const remoteMachineRecordFor = () => ({{offline: false}});
{configure_fn}
window.OrreryPeerFixture = {{
  getSnapshot: () => ({{
    machines: [
      {{ id: 'inst-a', name: 'node-a', slug: 'node-a', glyph: '\\u25C6', tone_token: 'local', isLocal: true }},
      {{ id: 'inst-b', name: 'node-b', slug: 'node-b', glyph: '\\u25B2', tone_token: 'peer-a', isLocal: false }},
    ],
  }}),
}};
{mail_js}
const host = document.getElementById('host');
const article = document.createElement('article');
window.OrreryConversationMail.render(
  {{
    ts: '2026-12-07T02:00:00Z',
    mail: [
      {{ direction: 'received', sender: 'RemoteSender@node-b', recipients: [], subject: 'Remote inbound', importance: 'normal', coverage: 'complete', body: 'Hello' }},
      {{ direction: 'sent', sender: '', recipients: ['RemotePeer@node-b', 'LocalPeer'], subject: 'Remote outbound', importance: 'normal', coverage: 'request', body: 'World' }},
    ],
  }},
  article,
  {{ name: 'LocalPeer', configureAgentButton: configureReaderAgentButton }}
);
host.appendChild(article);

const inspect = theme => {{
  if (theme === 'light') document.documentElement.setAttribute('data-color-theme', 'light');
  else document.documentElement.removeAttribute('data-color-theme');
  const remoteSender = host.querySelector('.conversation-mail-sender[data-peer-remote="1"]');
  const remoteRecip = host.querySelector('.conversation-mail-recipients [data-peer-remote="1"]');
  const localSender = host.querySelectorAll('.conversation-mail-sender')[1];
  const localRecip = host.querySelector('.conversation-mail-recipients .conversation-mail-peer:not([data-peer-remote])');
  const pill = remoteRecip.querySelector('.conversation-mail-machine');
  const pick = el => {{
    const cs = getComputedStyle(el);
    return {{
      tag: el.tagName,
      disabled: el.disabled,
      hasReaderClass: el.classList.contains('reader-agent-link'),
      appearance: cs.appearance,
      bg: cs.backgroundColor,
      borderWidth: cs.borderTopWidth,
      borderStyle: cs.borderTopStyle,
      paddingTop: cs.paddingTop,
      paddingLeft: cs.paddingLeft,
      marginTop: cs.marginTop,
      opacity: cs.opacity,
      cursor: cs.cursor,
      fontWeight: cs.fontWeight,
      fontSize: cs.fontSize,
      color: cs.color,
    }};
  }};
  const pillCs = getComputedStyle(pill);
  return {{
    remoteSender: pick(remoteSender),
    localSender: pick(localSender),
    remoteRecip: pick(remoteRecip),
    localRecip: pick(localRecip),
    pill: {{ bg: pillCs.backgroundColor, borderWidth: pillCs.borderTopWidth, color: pillCs.color }},
  }};
}};

document.getElementById('out').textContent = JSON.stringify({{
  dark: inspect('dark'),
  light: inspect('light'),
}});
</script>
</body>
</html>"""
    html_file = tmp_path / 'mail_peer_style_check.html'
    html_file.write_text(html_doc, encoding='utf-8')
    res = subprocess.run(
        [chromium, '--headless=new', '--use-mock-keychain', '--password-store=basic',
         '--disable-gpu', '--no-sandbox', '--dump-dom', html_file.as_uri()],
        text=True, capture_output=True, timeout=20,
    )
    assert res.returncode == 0, res.stderr
    out_match = re.search(r'<pre id="out">(.*?)</pre>', res.stdout, re.S)
    assert out_match, res.stdout
    results = json.loads(out_match.group(1))
    for theme_name in ('dark', 'light'):
        view = results[theme_name]
        for key in ('remoteSender', 'remoteRecip'):
            btn = view[key]
            assert btn['tag'] == 'BUTTON', (theme_name, key, btn)
            assert btn['disabled'] is False and btn['hasReaderClass'] is True, (theme_name, key, btn)
            assert btn['appearance'] == 'none', (theme_name, key, btn)
            assert btn['bg'] == 'rgba(0, 0, 0, 0)', (theme_name, key, btn)
            assert btn['borderWidth'] == '0px' and btn['borderStyle'] == 'none', (theme_name, key, btn)
            assert btn['paddingTop'] == '0px' and btn['paddingLeft'] == '0px' and btn['marginTop'] == '0px', (theme_name, key, btn)
            assert btn['opacity'] == '1' and btn['cursor'] == 'pointer', (theme_name, key, btn)
        assert view['remoteSender']['fontWeight'] == view['localSender']['fontWeight'], (theme_name, view)
        assert view['remoteSender']['fontSize'] == view['localSender']['fontSize'], (theme_name, view)
        assert view['remoteSender']['color'] == view['localSender']['color'], (theme_name, view)
        assert view['localRecip']['hasReaderClass'] is True and view['localRecip']['cursor'] == 'pointer', (theme_name, view)
        assert view['pill']['bg'] != 'rgba(0, 0, 0, 0)' and view['pill']['borderWidth'] != '0px', (theme_name, view['pill'])
