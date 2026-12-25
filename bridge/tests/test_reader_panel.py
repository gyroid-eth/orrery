"""Reader controls stay with their pane; notices and navigation stay usable."""
import json
import time

import pytest
from test_conversation_review_regressions import cockpit, stable_roster, wait_reading_layout
from test_split_pane_headers import setup


def open_remote_in_the_shipped_view(js):
    """Nobody has chosen a view: a remote agent opens in the full width Reader by itself."""
    js("localStorage.removeItem('oc-term-default-view')")


def opened(cockpit):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=80)
    return js, wait, client


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_reader_header_icons_toggle_and_full_width(cockpit, theme):
    js, wait, client = opened(cockpit)
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    assert js('document.querySelector("#conversationToggle svg")!==null')
    assert js('document.getElementById("conversationToggle").getAttribute("aria-pressed")') == 'true'
    assert js('document.getElementById("conversationToggle").getAttribute("aria-label")') == 'Close Reader'
    assert js('document.querySelectorAll(".conversation-panel .conversation-head").length') == 0
    assert js('document.querySelector(".conversation-toolbar").hidden')
    assert js('document.querySelector(".scr-head .conversation-expand:not([hidden])")!==null')
    js('document.querySelector(".scr-head .conversation-expand").click()')
    assert js('document.querySelector(".screen").classList.contains("conversation-full")')
    assert js('document.querySelector(".scr-head .conversation-expand").getAttribute("aria-pressed")') == 'true'
    assert js('document.querySelector(".scr-head .conversation-expand").getAttribute("aria-label")') == 'Restore side panel'
    focus = js("""(async()=>{
      const el=document.querySelector('.scr-head .conversation-expand');
      const snap=()=>{const s=getComputedStyle(el);return {outlineStyle:s.outlineStyle,outlineWidth:parseFloat(s.outlineWidth),outlineColor:s.outlineColor,boxShadow:s.boxShadow};};
      const settle=()=>Promise.all(el.getAnimations().map(a=>a.finished.catch(()=>{})));
      el.blur();await settle();const before=snap();
      el.focus();await settle();const after=snap();
      return {active:document.activeElement===el,before,after};
    })()""")
    before, after = focus['before'], focus['after']
    outline_changed = (
        after['outlineStyle'] != 'none'
        and after['outlineWidth'] >= 1
        and (
            after['outlineStyle'] != before['outlineStyle']
            or after['outlineWidth'] != before['outlineWidth']
            or after['outlineColor'] != before['outlineColor']
        )
    )
    shadow_changed = after['boxShadow'] != before['boxShadow'] and after['boxShadow'] != 'none'
    assert focus['active'] and (outline_changed or shadow_changed), focus
    js('queueStageFit(activeId)')
    time.sleep(.2)
    assert js('document.activeElement.classList.contains("conversation-expand")')
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', text='\r', windowsVirtualKeyCode=13)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', windowsVirtualKeyCode=13)
    assert not js('document.querySelector(".screen").classList.contains("conversation-full")')
    js('document.getElementById("conversationToggle").focus()')
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', text='\r', windowsVirtualKeyCode=13)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', windowsVirtualKeyCode=13)
    assert js('document.querySelector(".conversation-panel").hidden')
    assert js('document.querySelector(".scr-head .conversation-expand").hidden')
    assert js('document.getElementById("conversationToggle").getAttribute("aria-label")') == 'Reader'
    assert js('document.querySelector("#panePopout svg")!==null&&document.querySelector("#paneReturn svg")!==null')


def test_latest_shows_only_when_reading_earlier_and_keeps_the_tail_clear(cockpit):
    js, wait, client = opened(cockpit)
    wait('document.querySelector(".conversation-bottom").hidden')
    js('''{const s=document.querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop=0;s.dispatchEvent(new Event('scroll'));}''')
    wait('!document.querySelector(".conversation-bottom").hidden')
    assert js("parseFloat(getComputedStyle(document.querySelector('.conversation-scroll')).paddingRight)") == 28
    assert js("parseFloat(getComputedStyle(document.querySelector('.conversation-scroll')).paddingBottom)") >= 42
    assert js("getComputedStyle(document.querySelector('.conversation-latest')).backgroundColor") == js("getComputedStyle(document.querySelector('.conversation-panel')).backgroundColor")
    assert js('document.querySelector(".conversation-latest").getAttribute("aria-label").startsWith("Latest")')
    js('document.querySelector(".conversation-latest").focus()')
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', text='\r', windowsVirtualKeyCode=13)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', windowsVirtualKeyCode=13)
    wait('document.querySelector(".conversation-bottom").hidden')
    assert js('document.activeElement.classList.contains("conversation-scroll")')


@pytest.mark.parametrize('code', ['history_unconfirmed', 'provider_unavailable'])
def test_status_and_retry_stay_available(cockpit, code):
    js, wait, client = opened(cockpit)
    js('window.readerError='+json.dumps(code)+''';conversationView.close();
      OrreryConversationSource.Source.prototype.read=async()=>{
        if(readerError)throw Object.assign(new Error('Generated read failure'),{code:readerError});
        return {events:[{id:'retry-row',kind:'text',role:'assistant',text:'Recovered'}],after:'one',before:'zero',has_older:true};
      };conversationView.open()''')
    wait('!document.querySelector(".conversation-retry").hidden')
    assert js('document.querySelector(".scr-head .conversation-toolbar")!==null')
    assert js('!document.querySelector(".conversation-toolbar").hidden')
    js('readerError=null;document.querySelector(".conversation-retry").click()')
    wait('document.querySelector("[data-event-id=retry-row]")!==null')
    assert js('document.querySelector(".conversation-toolbar").hidden')
    assert js('!document.querySelector(".conversation-older").hidden')


@pytest.mark.parametrize(('code', 'relay_reason', 'roster_binding', 'roster_reason', 'expected_reason'), [
    ('history_unconfirmed', 'hook_not_observed', 'unconfirmed', 'awaiting_hook', 'hook_not_observed'),
    ('history_unconfirmed', '', 'unconfirmed', 'hook_not_observed', 'hook_not_observed'),
    ('history_stale', '', 'unconfirmed', 'hook_not_observed', ''),
], ids=['relay-reason', 'roster-reason', 'mismatched-roster'])
def test_remote_reader_uses_local_binding_guidance(cockpit, code, relay_reason, roster_binding,
                                                  roster_reason, expected_reason):
    js, wait, _ = opened(cockpit)
    open_remote_in_the_shipped_view(js)
    payload = json.dumps(dict(ok=False, error=code, reason_code=relay_reason))
    agent = json.dumps(dict(name='RemoteFixture', program='codex', history_binding=roster_binding,
                            history_binding_reason_code=roster_reason))
    js(f"""(() => {{
      const fetchLocal = window.fetch.bind(window);
      window.fetch = (url, options) => {{
        if (url === '/telemetry/peer-relay/peer-fixture/view/conversation?name=RemoteFixture') {{
          return Promise.resolve(Response.json({payload}));
        }}
        return fetchLocal(url, options);
      }};
      OC.peer.openRemoteAgentTab({agent}, {{slug:'peer-fixture', name:'Peer Fixture'}});
    }})()""")
    wait('document.querySelector(".scr-head .conversation-retry:not([hidden])") !== null')
    expected_payload = json.dumps(dict(error=code, reason_code=expected_reason))
    expected = js(f"OrreryConversationSource.bindingMessage({expected_payload})")
    body = js('document.querySelector(".screen .conversation-panel:not([hidden]) .conversation-empty").textContent')
    assert body == expected


@pytest.mark.parametrize('cockpit', [False, 'reply-demo'], indirect=True, ids=['normal', 'demo'])
@pytest.mark.parametrize('act_state', ['wait', 'work'])
def test_unread_failure_hides_activity_and_keeps_error_during_retry(cockpit, act_state):
    js, wait, _ = opened(cockpit)
    open_remote_in_the_shipped_view(js)
    payload = json.dumps(dict(ok=False, error='history_unconfirmed', reason_code='hook_not_observed'))
    agent = json.dumps(dict(name='RemoteFixture', program='codex', running=True, act_state=act_state,
                            history_binding='unconfirmed', history_binding_reason_code='hook_not_observed'))
    js(f"""(() => {{
      const fetchLocal = window.fetch.bind(window);
      window.retryFetchCount = 0;
      window.finishRetry = null;
      window.fetch = (url, options) => {{
        if (url === '/telemetry/peer-relay/peer-fixture/view/conversation?name=RemoteFixture') {{
          window.retryFetchCount += 1;
          if (window.retryFetchCount === 1) {{
            return Promise.resolve(Response.json({payload}));
          }}
          return new Promise(resolve => {{
            window.finishRetry = () => resolve(Response.json({{
              ok: true, agent: 'RemoteFixture',
              events: [{{id: 'recovered-1', kind: 'text', role: 'assistant', text: 'Recovered reply'}}],
              after: 'recovered-1', before: null, has_older: false
            }}));
          }});
        }}
        return fetchLocal(url, options);
      }};
      OC.peer.openRemoteAgentTab({agent}, {{slug:'peer-fixture', name:'Peer Fixture'}});
    }})()""")
    wait('document.querySelector(".scr-head .conversation-retry:not([hidden])") !== null')
    expected = js("OrreryConversationSource.bindingMessage({error:'history_unconfirmed', reason_code:'hook_not_observed'})")
    empty_sel = '.screen .conversation-panel:not([hidden]) .conversation-empty'
    activity_sel = '.screen .conversation-panel:not([hidden]) .conversation-activity'
    assert js(f'document.querySelector({json.dumps(activity_sel)}).hidden') is True
    assert js(f'document.querySelector({json.dumps(empty_sel)}).hidden') is False
    assert js(f'document.querySelector({json.dumps(empty_sel)}).textContent') == expected

    js('void conversationView.refresh()')
    wait('window.retryFetchCount === 2 && typeof window.finishRetry === "function"')
    assert js(f'document.querySelector({json.dumps(empty_sel)}).hidden') is False
    assert js(f'document.querySelector({json.dumps(empty_sel)}).textContent') == expected
    assert js(f'document.querySelector({json.dumps(activity_sel)}).hidden') is True

    js('window.finishRetry()')
    wait('document.querySelector("[data-event-id=recovered-1]") !== null')
    assert js(f'document.querySelector({json.dumps(empty_sel)}).hidden') is True
    assert js(f'document.querySelector({json.dumps(activity_sel)}).hidden') is False
    expected_label = 'Working' if act_state == 'work' else 'Idle'
    assert js(f'document.querySelector({json.dumps(activity_sel)} + " .conversation-activity-label")?.textContent || document.querySelector(".screen .conversation-panel:not([hidden]) .conversation-activity-label").textContent') == expected_label


def test_split_reader_icons_and_expansion_belong_to_the_owner(cockpit):
    js, wait, client = setup(cockpit, 2)
    assert js('document.querySelectorAll(".split-history-toggle svg").length') == 2
    js('document.querySelector(".split-cell[data-session=ReviewFixture] .split-history-toggle").click()')
    wait('document.querySelector(".split-cell[data-session=ReviewFixture] .conversation-event")!==null')
    assert js('document.querySelector(".split-cell[data-session=ReviewFixture] .split-cell-actions .conversation-expand:not([hidden])")!==null')
    js('document.querySelector(".split-cell[data-session=ReviewFixture] .conversation-expand").click()')
    assert js('document.querySelector(".split-cell[data-session=ReviewFixture]").classList.contains("conversation-full")')
    assert not js('document.querySelector(".split-cell[data-session=OtherFixture]").classList.contains("conversation-full")')
    assert js('document.querySelectorAll(".split-pane-window svg").length') == 2


def pause_at_reader_limit(js, wait):
    for n in range(2, 5):
        js("document.querySelector('.conversation-scroll').scrollTop=1e9;conversationView.refresh()")
        wait("document.querySelectorAll('.conversation-event').length==="+str(n*200))
    js("document.querySelector('.conversation-scroll').dispatchEvent(new WheelEvent('wheel'));document.querySelector('.conversation-scroll').scrollTop=110;conversationView.refresh()")
    wait("document.querySelector('.conversation-latest').getAttribute('aria-label').includes('resume')")


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('mode', ['fresh_tail', 'cursor'])
def test_initial_long_reader_stops_at_the_tail_without_latest(cockpit, theme, mode):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(mode=mode, count=200)
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    wait_reading_layout(js)
    assert js("(()=>{const s=document.querySelector('.conversation-scroll');return s.scrollHeight-s.clientHeight-s.scrollTop<1})()")
    assert js("document.querySelector('.conversation-bottom').hidden")


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('notice', ['fresh', 'error', 'paused'])
def test_mode_and_temporary_notices_have_their_own_positions(cockpit, theme, notice):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(mode='fresh_tail' if notice == 'fresh' else 'cursor', count=200)
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    if notice == 'paused':
        pause_at_reader_limit(js, wait)
        assert js("document.querySelector('.conversation-scroll').scrollTop") == 110
    elif notice == 'error':
        js("OrreryConversationSource.Source.prototype.read=async()=>{throw new Error('Generated read failure')};conversationView.refresh()")
        wait("!document.querySelector('.conversation-retry').hidden")
    else:
        wait("document.querySelector('.conversation-mode').title.includes('Fresh')")
        assert js("document.querySelector('.conversation-toolbar').hidden")
        assert js("(()=>{const s=document.querySelector('.conversation-scroll');return s.scrollHeight-s.clientHeight-s.scrollTop<1})()")
        js("document.querySelector('.conversation-scroll').dispatchEvent(new WheelEvent('wheel'));document.querySelector('.conversation-scroll').scrollTop=0")
        assert js("document.querySelector('.conversation-mode').closest('.scr-head')!==null")
        return
    assert js("document.querySelector('.conversation-scroll').scrollTop>100")
    assert js("""(()=>{const s=document.querySelector('.scr-head').getBoundingClientRect(),t=document.querySelector('.conversation-toolbar').getBoundingClientRect();return t.height>0&&t.top>=s.top&&t.bottom<=s.bottom})()""")
    if notice != 'paused':
        assert js("(()=>{const s=document.querySelector('.conversation-scroll');return s.scrollHeight-s.clientHeight-s.scrollTop<1})()")
    if notice == 'error':
        assert js("""(()=>{const b=document.querySelector('.conversation-retry'),r=b.getBoundingClientRect();return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()""")


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_paused_latest_enter_keeps_focus_in_the_reader_after_fit(cockpit, theme):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=200)
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    pause_at_reader_limit(js, wait)
    js("document.querySelector('.conversation-latest').focus();packets.length=0")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', text='\r', windowsVirtualKeyCode=13)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', windowsVirtualKeyCode=13)
    wait("document.querySelectorAll('.conversation-event').length===200")
    assert js("document.activeElement.classList.contains('conversation-scroll')")
    js('queueStageFit(activeId)')
    time.sleep(.2)
    assert js("document.activeElement.classList.contains('conversation-scroll')")
    assert js("packets.filter(p=>['input','codex-page'].includes(p.type))") == []


def line_top(js):
    return js("""(()=>{const s=document.querySelector('.conversation-scroll'),r=document.createRange();r.setStart(readerAnchorNode,11);r.setEnd(readerAnchorNode,12);return {id:readerAnchorId,top:r.getBoundingClientRect().top-s.getBoundingClientRect().top}})()""")


def fail_read(js, wait, message='Generated read failure'):
    js('window.readerFailure='+json.dumps(message)+';OrreryConversationSource.Source.prototype.read=async()=>{throw new Error(readerFailure)};conversationView.refresh()')
    wait("!document.querySelector('.conversation-retry').hidden")


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('transition', ['show', 'older'])
@pytest.mark.parametrize('message', ['Generated read failure', 'Generated read failure with more context. '*10], ids=['short', 'long'])
def test_notice_transition_preserves_the_same_read_character(cockpit, theme, transition, message):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=80)
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    wait_reading_layout(js)
    js("""window.readerAnchorText=document.querySelectorAll('.conversation-text')[20];window.readerAnchorNode=readerAnchorText.firstChild;window.readerAnchorId=readerAnchorText.closest('.conversation-event').dataset.eventId;const s=document.querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop+=readerAnchorText.getBoundingClientRect().top-s.getBoundingClientRect().top-30;s.dispatchEvent(new Event('scroll'));""")
    if transition != 'show':
        fail_read(js, wait, message)
    before = line_top(js)
    if transition == 'show':
        fail_read(js, wait, message)
    else:
        js("OrreryConversationSource.Source.prototype.read=async()=>({events:Array.from({length:40},(_,i)=>({id:'older-'+i,kind:'text',role:'assistant',text:'Earlier generated message '+i})),mode:'cursor',before:'older-start',after:'older-end',has_older:true});document.querySelector('.conversation-older').click()")
        wait("document.querySelectorAll('.conversation-event').length===120")
        wait("document.querySelector('.conversation-toolbar').hidden")
    time.sleep(.15)
    after = line_top(js)
    assert after['id'] == before['id']
    assert abs(after['top']-before['top']) <= 1, (before, after)


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_short_long_hidden_notice_keeps_text_position_and_retry_visible(cockpit, theme):
    js, wait, client, requests, enable = cockpit
    stable_roster(js)
    enable(count=80)
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    wait_reading_layout(js)
    js("""window.readerAnchorText=document.querySelectorAll('.conversation-text')[20];window.readerAnchorNode=readerAnchorText.firstChild;window.readerAnchorId=readerAnchorText.closest('.conversation-event').dataset.eventId;const s=document.querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop+=readerAnchorText.getBoundingClientRect().top-s.getBoundingClientRect().top-30;s.dispatchEvent(new Event('scroll'));""")
    before = line_top(js)
    for message in ['Generated read failure', 'Generated read failure with more context. '*10]:
        fail_read(js, wait, message)
        assert abs(line_top(js)['top']-before['top']) <= 1
        assert js("document.querySelector('.scr-head').getBoundingClientRect().height") == 40
        assert js("document.querySelector('.conversation-toolbar .conversation-status').title") == message
        assert js("""(()=>{const b=document.querySelector('.conversation-retry'),r=b.getBoundingClientRect();return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()""")


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('width', [1600, 390])
def test_notice_load_earlier_is_clickable_at_the_top(cockpit, theme, width):
    js, wait, client, requests, enable = cockpit
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=1000, deviceScaleFactor=1, mobile=False)
    stable_roster(js)
    enable(count=80)
    js(r"""conversationView.close();OrreryConversationSource.Source.prototype.read=async()=>({events:Array.from({length:80},(_,i)=>({id:'paragraph-'+i,kind:'text',role:'assistant',text:'Generated paragraph '+i+'.\n\nThis text stays in the same position when a notice appears or disappears.'})),mode:'cursor',before:'first',after:'last',has_older:true});conversationView.open()""")
    wait("document.querySelector('[data-event-id=paragraph-0]')!==null")
    js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
    wait_reading_layout(js)
    js("""window.readerAnchorText=document.querySelector('.conversation-text');window.readerAnchorNode=document.createTreeWalker(readerAnchorText,NodeFilter.SHOW_TEXT).nextNode();window.readerAnchorId=readerAnchorText.closest('.conversation-event').dataset.eventId;const s=document.querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop=0;s.dispatchEvent(new Event('scroll'));""")
    before = line_top(js)
    js("document.querySelector('.conversation-older').focus()")
    fail_read(js, wait, 'Generated read failure with more context. '*10)
    assert js("document.querySelector('.conversation-panel').contains(document.activeElement)")
    assert abs(line_top(js)['top']-before['top']) <= 1
    assert js("getComputedStyle(document.querySelector('.conversation-older')).visibility") == 'visible'
    bounds = js("""(()=>{const b=document.querySelector('.conversation-older'),r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,hit:b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),label:b.getAttribute('aria-label')}})()""")
    assert bounds['hit'] and bounds['label'] == 'Load earlier'
    js("OrreryConversationSource.Source.prototype.read=async()=>({events:Array.from({length:40},(_,i)=>({id:'older-'+i,kind:'text',role:'assistant',text:'Earlier generated message '+i})),mode:'cursor',before:'older-start',after:'older-end',has_older:true})")
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=bounds['x'], y=bounds['y'], button='left', clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=bounds['x'], y=bounds['y'], button='left', clickCount=1)
    wait("document.querySelectorAll('.conversation-event').length===120")
    wait("document.querySelector('.conversation-toolbar').hidden")
    wait_reading_layout(js)
    assert js("getComputedStyle(document.querySelector('.conversation-older')).visibility") == 'visible'
    assert js("document.activeElement.classList.contains('conversation-scroll')")


@pytest.mark.parametrize('layout', ['single', 'split'])
def test_roster_update_keeps_focus_on_full_width(cockpit, layout):
    if layout == 'single':
        js, wait, client = opened(cockpit)
    else:
        js, wait, client = setup(cockpit, 2)
        js("document.querySelector('.split-cell[data-session=OtherFixture] .split-history-toggle').click()")
        wait("document.querySelector('.split-cell .conversation-expand:not([hidden])')!==null")
    js("document.querySelector('.conversation-expand:not([hidden])').focus()")
    assert js('document.activeElement.classList.contains("conversation-expand")')
    js("document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}))")
    assert js('document.activeElement.classList.contains("conversation-expand")')
