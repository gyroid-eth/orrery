"""The file of a sticker from another computer, on the real cockpit page."""
import base64
import hashlib
import json
import os
from pathlib import Path

from test_conversation_review_regressions import cockpit, open_agents_fixture  # noqa: F401

ORIGIN = 'lab-instance'
LEDGER = hashlib.sha256(ORIGIN.encode()).hexdigest()[:32]
REQUEST = {'peerSender': 'Example@Lab', 'attachment': json.dumps(
    {'key': {'origin_instance': ORIGIN, 'sender_id': 7, 'request_id': 'one'}, 'revision': 9007199254740993},
    separators=(',', ':'))}
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='


def test_the_relay_offers_one_sticker_and_no_answer():
    import orrery_backend as backend
    assert 'view/stickers' in backend.PEER_RELAY_GET_TAILS
    assert not any('sticker' in tail for tail in backend.PEER_RELAY_POST_TAILS)


def test_a_peer_stickers_file(cockpit):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {'Example': 'codex'})
    js("""window.reads=[];window.windowEvents=[];
      window.__TAURI__={window:{getCurrentWindow:()=>({unminimize(){},show:()=>windowEvents.push('show'),setFocus(){}})}};
      window.row={origin_instance:%s,revision:1,name:'Example',file:{label:'plan.md',ref:'3'.repeat(32)}};
      window.list=()=>Response.json({items:[row]});
      window.preview=()=>Response.json({ok:true,kind:'text',mime:'text/plain',label:'plan.md',text:'# Next step'});
      const real=window.fetch;
      window.fetch=async(url,...rest)=>{
        if(!String(url).startsWith('/telemetry/peer-relay/lab/'))return real(url,...rest);
        reads.push(url);return url.includes('/view/stickers?')?list():preview();
      };
      window.ask=async open=>{reads.length=0;return peerStickerFile({...%s,open});};
    """ % (json.dumps(LEDGER), json.dumps(REQUEST)))

    def ask(open_, setup=''):
        return js('(async()=>{%s;return ask(%s)})()' % (setup, json.dumps(open_)))

    # The card opens: the name alone. No precision is lost in the number.
    assert ask(False) == {'status': 'here', 'name': 'plan.md'}
    assert js('reads') == ['/telemetry/peer-relay/lab/view/stickers?before=9007199254740994']
    # A press: the content, as a document, in front.
    assert ask(True) == {'status': 'opened'}
    assert js('reads.length') == 2 and js('reads[1]').endswith('?name=Example&ref=' + '3' * 32)
    assert js("document.querySelector('.mail-file-panel .conversation-preview-markdown h1')?.textContent") == 'Next step'
    assert js("document.querySelector('.mail-file-panel .conversation-preview-title')?.textContent") == 'plan.md'
    assert js("!document.querySelector('.mail-file-panel .conversation-preview-notice').textContent") is True
    assert js("!document.querySelector('.mail-file-panel .conversation-reveal')") is True
    assert js('windowEvents') == ['show']
    ask(True, "const whole=preview;preview=()=>whole().json().then(data=>Response.json({...data,truncated:true}))")
    assert js("document.querySelector('.mail-file-panel .conversation-preview-notice').textContent") == 'Showing the start of the file.'
    # A picture replaces it.
    assert ask(True, "row.file.label='chart.png';preview=()=>Response.json({ok:true,kind:'image',width:1,height:1,data:%s})"
               % json.dumps(PNG)) == {'status': 'opened'}
    wait("document.querySelector('.mail-file-panel .conversation-preview-image')?.naturalWidth===1")
    assert ask(True, "preview=()=>Response.json({ok:true,kind:'pdf',media_ref:'4'.repeat(32)})") == {
        'status': 'failed', 'reason': 'Can’t preview this file type'}
    if SHOT := os.environ.get('SHOT'):
        ask(True, "row.file.label='plan.md';preview=()=>Response.json({ok:true,kind:'text',label:'plan.md',text:'# Next step\\n\\n- One\\n- Two'})")
        Path(SHOT, 'peer-file.png').write_bytes(base64.b64decode(cockpit[2].call('Page.captureScreenshot')['data']))

    for code, reason in [('preview_not_found', 'File not found'), ('preview_too_large', 'File too large'),
                         ('preview_not_text', 'Can’t preview this file type'),
                         ('preview_expired', 'No longer available'), ('other', 'Couldn’t open the file')]:
        assert ask(True, "preview=()=>Response.json({ok:false,error:%s})" % json.dumps(code)) == {
            'status': 'failed', 'reason': reason}
    # Answered, without a file, of another agent or of another ledger: no button, and a late press says so.
    for change in ("list=()=>Response.json({items:[]})", "list=()=>Response.json({items:[{...row,file:null}]})",
                   "list=()=>Response.json({items:[{...row,name:'Other'}]})",
                   "list=()=>Response.json({items:[{...row,origin_instance:'0'.repeat(32)}]})"):
        assert ask(False, change)['status'] == 'none'
        assert ask(True) == {'status': 'failed', 'reason': 'No longer available'}
        assert js('reads.length') == 1
    for code, status, reason in [('peer_relay_unavailable', 503, 'Computer offline'),
                                 ('mobile_relay_unavailable', 503, 'Phone access is off there')]:
        assert ask(False, "list=()=>Response.json({ok:false,error:%s},{status:%d})" % (json.dumps(code), status)) == {
            'status': 'offline'}
        assert ask(True) == {'status': 'failed', 'reason': reason}
    # An older dashboard, or a computer joined as Mail only.
    for code in ('request_denied', 'mail_only', 'not_found'):
        assert ask(False, "list=()=>Response.json({ok:false,error:%s},{status:403})" % json.dumps(code))['status'] == 'none'
    assert ask(False, "list=()=>{throw new TypeError('offline')}") == {'status': 'offline'}
