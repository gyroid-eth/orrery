"""Reader geometry must resize only terminals owned by this cockpit."""
import asyncio
import os
import pty
import runpy
import subprocess
import time

import pytest

from test_conversation_review_regressions import cockpit, open_agents_fixture, stable_roster
from test_split_pane_headers import setup
from test_runtime_target import endpoint, deploy


@pytest.mark.parametrize('cockpit', ['shipped-default'], indirect=True)
def test_full_reader_switch_leaves_the_destination_terminal_covered(cockpit):
    js, wait = open_agents_fixture(cockpit, {'FirstFixture': 'codex', 'SecondFixture': 'codex'})
    for n, name in enumerate(['FirstFixture', 'SecondFixture'], 1):
        js(f"openFixtureAgent('{name}');finishAgentAttach('{name}',{n})")
        wait(f"document.querySelector('.screen.conversation-full > .conversation-panel')?.textContent.includes('{name}')")
    result = js("""(()=>{
      const pane=panes.get('%1'),refresh=pane.term.refresh;
      let paints=0;
      pane.term.refresh=function(...args){
        if(pane.host.classList.contains('on'))paints++;
        return refresh.apply(this,args);
      };
      try{
        openFixtureAgent('FirstFixture');
        const switched={session:activeSession(),paused:pane._renderPaused,paints};
        conversationView.close();
        return {switched,visible:!pane._renderPaused&&paints>switched.paints};
      }finally{pane.term.refresh=refresh;}
    })()""")
    assert result['switched'] == {'session':'FirstFixture', 'paused':True, 'paints':0}
    assert result['visible']


def prepare(cockpit, split, claimed=True):
    js, wait, client, _, enable = cockpit
    # Use the side panel and whole-pixel cells for exact grid comparisons.
    js("""localStorage.setItem('oc-term-default-view','reader');
      terminalFontRange.value='15';terminalFontRange.dispatchEvent(new Event('change'));
      document.fonts.load('15px "IBM Plex Mono"').then(()=>true)""")
    if split:
        setup(cockpit, 2)
        js("focusSplitSession('ReviewFixture')")
    else:
        stable_roster(js)
        enable(claimed=claimed, count=1)
        js('conversationView.close()')
    if claimed:
        js("for(const p of panes.values()){claimedSessions.add(p.session);p.host.classList.remove('follow')}queueStageFit()")
    # These panes have no backend to send their attach snapshots.
    js("for(const p of panes.values())endPaneSnapshot(p)")
    time.sleep(.2)
    js("""window.fitTarget=panes.get(paneIdForSession('ReviewFixture'));
      window.fitOwner=fitTarget.host.closest('.split-cell')||document.querySelector('.screen');
      window.fitMetrics=()=>{
        const host=fitTarget.host.getBoundingClientRect(),screen=fitTarget.host.querySelector('.xterm-screen').getBoundingClientRect();
        const reader=fitOwner.querySelector('.conversation-panel:not([hidden])')?.getBoundingClientRect();
        return {width:host.width,right:host.right,screenRight:screen.right,readerLeft:reader?.left,
          cols:fitTarget.term.cols,rows:fitTarget.term.rows,
          others:[...panes.values()].filter(p=>p!==fitTarget).map(p=>p.term.cols)};
      };packets.length=0;""")
    return js, wait, client


def open_reader(js, split, wait):
    js("fitOwner.querySelector('.split-history-toggle').click()" if split else 'conversationView.open()')
    wait('fitOwner.classList.contains("conversation-open")')
    # Reader layout and the ResizeObserver's debounced terminal fit settle in
    # separate frames. Observe the resulting grid instead of sampling 200ms
    # later, which can still be before the fit on a background CDP page.
    if js('sessionClaimed(claimedSessions,fitTarget.session)&&!isPaneCoveredByReader(fitTarget)&&fitMetrics().right<=fitMetrics().readerLeft+1'):
        wait('fitMetrics().screenRight<=fitMetrics().readerLeft+1')
    else:
        time.sleep(.2)


def assert_half(js, closed, *, same_neighbors=True):
    opened = js('fitMetrics()')
    assert opened['right'] <= opened['readerLeft'] + 1, opened
    assert opened['screenRight'] <= opened['readerLeft'] + 1, opened
    assert 10 < opened['cols'] < closed['cols'], (closed, opened)
    if same_neighbors:
        assert opened['others'] == closed['others']
    assert js('packets.some(p=>p.type==="resize"&&p.paneId===fitTarget.meta.paneId&&p.cols===fitTarget.term.cols)')
    return opened


@pytest.mark.parametrize('split', [False, True])
def test_half_reader_fits_claimed_terminal_and_restores_without_resize_loop(cockpit, split):
    js, wait, client = prepare(cockpit, split)
    closed = js('fitMetrics()')
    # Short history lines avoid reflow, so a changed viewport means lost scroll.
    js("new Promise(resolve=>fitTarget.term.write(('history line\\r\\n').repeat(100),resolve))")
    js("fitTarget.term.scrollLines(-12);window.fitScroll=fitTarget.term.buffer.active.viewportY;promptInput.value='unsent draft';promptInput.focus()")
    for _ in range(3):
        open_reader(js, split, wait)
        assert_half(js, closed)
        assert js('fitTarget.term.buffer.active.viewportY===fitScroll')
        js("fitOwner.querySelector('.conversation-scroll').focus();packets.length=0")
        time.sleep(.25)
        assert js("document.activeElement.classList.contains('conversation-scroll')")
        assert js("packets.filter(p=>p.type==='resize')") == []
        js('conversationView.close()')
        wait('fitTarget.term.cols===' + str(closed['cols']))
        assert js('fitMetrics().others') == closed['others']
    assert js('promptInput.value') == 'unsent draft'
    assert js("packets.filter(p=>['input','claim','release'].includes(p.type))") == []
    js('fitTarget.term.focus()')
    client.call('Input.insertText', text='typed')
    wait("packets.some(p=>p.type==='input'&&p.data==='typed')")


@pytest.mark.parametrize('split', [False, True])
def test_full_reader_and_viewport_resize_keep_valid_terminal_grid(cockpit, split):
    js, wait, client = prepare(cockpit, split)
    closed = js('fitMetrics()')
    open_reader(js, split, wait)
    half = assert_half(js, closed)
    js("packets.length=0;fitOwner.querySelector('.conversation-expand').click()")
    wait('fitOwner.classList.contains("conversation-full")')
    time.sleep(.2)
    # A covered terminal keeps its last visible grid; fitting the full owner
    # while hidden would make output reflow against a layout the user cannot see.
    assert js('fitTarget.term.cols') == half['cols']
    assert js("packets.filter(p=>p.type==='resize')") == []
    js("fitOwner.querySelector('.conversation-expand').click()")
    wait('fitTarget.term.cols===' + str(half['cols']))
    client.call('Emulation.setDeviceMetricsOverride', width=1500, height=900, deviceScaleFactor=1, mobile=False)
    time.sleep(.3)
    resized = assert_half(js, closed, same_neighbors=False)
    assert resized['cols'] < half['cols']
    js('conversationView.close()')
    wait('fitTarget.term.cols>' + str(resized['cols']))


@pytest.mark.parametrize('split,width', [(False, 900), (True, 390)])
def test_overlay_reader_does_not_fit_hidden_terminal_to_zero(cockpit, split, width):
    js, wait, client = prepare(cockpit, split)
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=844, deviceScaleFactor=1, mobile=False)
    time.sleep(.3)
    cols = js('fitTarget.term.cols')
    open_reader(js, split, wait)
    assert js('fitTarget.term.cols') == cols
    assert cols > 10


@pytest.mark.parametrize('claimed,scroll', [
    pytest.param(False, 'bottom', id='follow-bottom'),
    pytest.param(False, 'outer-after-close', id='follow-new-outer-scroll-after-close'),
    pytest.param(False, 'snapshot-after-close', id='follow-new-snapshot-after-close'),
    pytest.param(False, 'snapshot-pending', id='follow-snapshot-pending-at-close'),
    pytest.param(True, 'bottom', id='claimed-bottom'),
    pytest.param(False, 'scrollback', id='follow-scrollback'),
    pytest.param(True, 'scrollback', id='claimed-scrollback'),
    pytest.param(False, 'returned', id='follow-back-to-bottom'),
    pytest.param(False, 'keyboard-returned', id='follow-back-to-bottom-with-page-down'),
])
def test_close_full_reader_preserves_terminal_scroll_after_live_output(cockpit, claimed, scroll):
    js, wait, client = prepare(cockpit, split=False, claimed=claimed)
    returns_to_bottom = scroll in ('returned', 'keyboard-returned')
    height, rows = (1100, 24) if returns_to_bottom else (844, 120)
    client.call('Emulation.setDeviceMetricsOverride', width=390, height=height, deviceScaleFactor=1, mobile=False)
    js(r"""window.fitViewport=fitTarget.host.querySelector('.xterm-viewport');
      window.fitPosition=()=>{const host=fitTarget.host,b=fitTarget.term.buffer.active;return {
        row:b.viewportY,base:b.baseY,viewportGap:viewportDistanceFromBottom(fitViewport),
        hostGap:host.scrollHeight-host.clientHeight-host.scrollTop,
      }};
      window.fitOutput=data=>{writePaneOutput(fitTarget,{data});return new Promise(resolve=>fitTarget.term.write('',resolve));};
      updatePane('ReviewFixture',{...fitTarget.meta,height:%d,alternateOn:false});
      endPaneSnapshot(fitTarget);
      fitOutput(Array.from({length:180},(_,i)=>'initial history '+i+'\r\n').join(''))""" % rows)
    wait('fitPosition().row===fitPosition().base&&fitPosition().viewportGap<=2')
    if scroll not in ('bottom', 'outer-after-close', 'snapshot-after-close', 'snapshot-pending'):
        assert js("""jumpConversationEvent({agent:fitTarget.session,event:{text:'initial history 30'},
          context:{terminalPaneId:fitTarget.meta.paneId}}).state""") == 'unique'
        wait('fitTarget._readerScrolled&&fitPosition().row<fitPosition().base')
    if returns_to_bottom:
        # Only xterm's viewport can scroll before the Reader opens.
        assert js('fitTarget.host.scrollHeight===fitTarget.host.clientHeight')
        assert js('fitTarget._followStick') is False
    if scroll == 'returned':
        # Drag the native thumb to the end of the track. A lone synthetic
        # mouseup never starts a hold, so it cannot finish a reader gesture.
        wait('fitPosition().viewportGap>2')
        x, y, bottom = js("""(() => {
          const v=fitViewport,r=v.getBoundingClientRect();
          return [r.right-(v.offsetWidth-v.clientWidth)/2,
            r.top+(v.scrollTop+v.clientHeight/2)*v.clientHeight/v.scrollHeight,r.bottom-1];
        })()""")
        client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y)
        client.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
        for step in range(1, 9):
            client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x,
                        y=y+(bottom-y)*step/8, button='left', buttons=1)
        client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x, y=bottom, button='left', clickCount=1)
        wait('!fitTarget._readerScrolled&&fitTarget._followStick===true&&fitPosition().row===fitPosition().base&&fitPosition().viewportGap<=2')
    elif scroll == 'keyboard-returned':
        js('fitTarget.term.focus()')
        assert js("document.activeElement===fitTarget.term.textarea")
        position = js('fitPosition()')
        for _ in range(1 + (position['base'] - position['row']) // (rows - 1)):
            for kind in ('keyDown', 'keyUp'):
                client.call('Input.dispatchKeyEvent', type=kind, key='PageDown', code='PageDown',
                            windowsVirtualKeyCode=34, modifiers=8)
        # The key handler samples reading intent in the next animation frame.
        # Require that sample, not only the synchronous xterm row change.
        wait('!fitTarget._readerScrolled&&fitTarget._followStick===true&&fitPosition().row===fitPosition().base&&fitPosition().viewportGap<=2')
    initial = js('fitPosition()')
    js('conversationView.open()')
    js("if(!fitOwner.classList.contains('conversation-full'))fitOwner.querySelector('.conversation-expand').click()")
    wait('document.querySelector(".screen").classList.contains("conversation-full")')
    assert js('getComputedStyle(stageEl).visibility') == 'hidden'
    before = js('fitPosition().base')
    js(r"fitOutput('hidden output\r\n'.repeat(90)+'new prompt')")
    assert js('fitPosition().base') > before
    client.call('Emulation.setDeviceMetricsOverride', width=390,
                height=500 if returns_to_bottom else 650, deviceScaleFactor=1, mobile=False)
    assert js('conversationToggle.getAttribute("aria-label")') == 'Close Reader'
    if scroll == 'outer-after-close':
        # The close was admitted at the prompt. A new outer-host gesture before
        # the deferred reveal callback must win even if xterm remains at bottom.
        assert js('fitTarget._followStick!==false&&!fitTarget._readerScrolled')
        js("""conversationToggle.click();
          fitTarget.host.dispatchEvent(new WheelEvent('wheel',{bubbles:true,deltaY:-100}));
          fitTarget.host.scrollTop=0;""")
    elif scroll in ('snapshot-after-close', 'snapshot-pending'):
        assert js('fitTarget._followStick!==false&&!fitTarget._readerScrolled')
        # A completed replacement replay must not admit the old deferred
        # reveal operation. The replay itself owns the new landing.
        pending_at_close = str(scroll == 'snapshot-pending').lower()
        js("""window.fitRevealCalls=0;
          const original=jumpPaneToBottom;
          jumpPaneToBottom=(...args)=>{fitRevealCalls++;return original(...args)};
          if (%s) beginPaneSnapshot(fitTarget,{timeout:false});
          conversationToggle.click();
          if (!%s) beginPaneSnapshot(fitTarget,{timeout:false});
          endPaneSnapshot(fitTarget);""" % (pending_at_close, pending_at_close))
    else:
        js('conversationToggle.click()')
    wait('!document.querySelector(".screen").classList.contains("conversation-open")')
    time.sleep(.25)
    position = js('fitPosition()')
    if scroll in ('snapshot-after-close', 'snapshot-pending'):
        assert js('fitRevealCalls') == 0, "obsolete reveal callback ran across a snapshot"
        return
    if scroll == 'scrollback':
        # Resizing a claimed terminal can move the row index. The reader must
        # still be at least as far behind the live prompt as before.
        assert position['base'] - position['row'] >= initial['base'] - initial['row'], position
        assert position['viewportGap'] > 2, position
        return
    if returns_to_bottom:
        assert js('fitTarget.host.scrollHeight-fitTarget.host.clientHeight>2')
    if scroll == 'outer-after-close':
        assert position['row'] == position['base'], position
        assert position['hostGap'] > 2, position
        return
    assert position['row'] == position['base'], position
    assert position['viewportGap'] <= 2, position
    assert position['hostGap'] <= 2, position


@pytest.mark.parametrize('split', [False, True])
def test_follow_reader_never_resizes_external_terminal_grid(cockpit, split):
    js, wait, client = prepare(cockpit, split, claimed=False)
    closed = js('fitMetrics()')
    open_reader(js, split, wait)
    js('conversationView.close()')
    time.sleep(.2)
    assert js('fitTarget.term.cols') == closed['cols']
    assert js("packets.filter(p=>['resize','claim','release'].includes(p.type))") == []


@pytest.mark.parametrize('split', [False, True])
def test_claim_and_release_while_reader_is_open(cockpit, split):
    js, wait, client = prepare(cockpit, split, claimed=False)
    followed = js('fitMetrics()')
    open_reader(js, split, wait)
    js('toggleActivePaneClaim()')
    wait('!fitTarget.host.classList.contains("follow")')
    time.sleep(.2)
    assert_half(js, followed)
    js('toggleActivePaneClaim()')
    wait('fitTarget.host.classList.contains("follow")')
    time.sleep(.2)
    assert js('fitTarget.term.cols') == followed['cols']
    assert js('fitMetrics().width') == followed['width']
    assert js("packets.some(p=>p.type==='release'&&p.paneId===fitTarget.meta.paneId)")


@pytest.mark.parametrize('split', [False, True])
def test_rapid_reader_toggles_send_only_the_settled_grid(cockpit, split):
    js, wait, client = prepare(cockpit, split)
    closed = js('fitMetrics()')
    js("""new Promise(async resolve=>{
      packets.length=0;
      for(let n=0;n<11;n++){
        if(n%2)conversationView.close();
        else if(fitOwner.classList.contains('split-cell'))fitOwner.querySelector('.split-history-toggle').click();
        else conversationView.open();
        await new Promise(r=>setTimeout(r,25));
      }
      setTimeout(resolve,200);
    })""")
    assert_half(js, closed)
    assert js("packets.filter(p=>p.type==='resize'&&p.paneId===fitTarget.meta.paneId).length") == 1


@pytest.mark.parametrize('split', [False, True])
def test_mail_divider_drags_and_refits_only_after_release(cockpit, split):
    js, wait, client = prepare(cockpit, split)
    js("""window.mailSize=()=>mailRail.getBoundingClientRect().width;
      window.splitTracks=stageEl.style.gridTemplateColumns;
      window.originalMailSize=mailSize();""")
    before = js('fitMetrics()')
    x, y = js("""(()=>{
      const r=mailDivider.getBoundingClientRect();return [r.left+r.width/2,r.top+120];
    })()""")
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x-120, y=y, button='left', buttons=1)
    wait('mailSize()>=originalMailSize+119')
    time.sleep(.2)
    assert js("packets.filter(p=>p.type==='resize')") == []
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x-120, y=y, button='left', clickCount=1)
    wait(f'fitTarget.term.cols<{before["cols"]}')
    assert js("document.activeElement===mailDivider&&stageEl.style.gridTemplateColumns===splitTracks")
    assert js("packets.filter(p=>p.type==='resize').length") == (2 if split else 1)
    if split:
        assert js('fitMetrics().others[0]') < before['others'][0]
    assert float(js("localStorage.getItem('oc-mail-pane-ratio')")) > 0
    for click_count in (1, 2):
        client.call('Input.dispatchMouseEvent', type='mousePressed', x=x-120, y=y,
                    button='left', buttons=1, clickCount=click_count)
        client.call('Input.dispatchMouseEvent', type='mouseReleased', x=x-120, y=y,
                    button='left', clickCount=click_count)
    wait(f'fitTarget.term.cols==={before["cols"]}')
    assert js('mailSize()===originalMailSize')
    assert js("localStorage.getItem('oc-mail-pane-ratio')") is None


def test_mail_divider_keyboard_clamps_and_restores_saved_ratio(cockpit):
    js, wait, client = prepare(cockpit, split=False)
    js("mailDivider.focus()")
    def key(name, code):
        client.call('Input.dispatchKeyEvent', type='keyDown', key=name, windowsVirtualKeyCode=code)
        client.call('Input.dispatchKeyEvent', type='keyUp', key=name, windowsVirtualKeyCode=code)
    key('Home', 36)
    assert js("mailRail.getBoundingClientRect().width") == 260
    key('End', 35)
    assert js("cockpitGrid.querySelector('.col.term').getBoundingClientRect().width") == pytest.approx(360, abs=.05)
    assert js("mailDivider.getAttribute('aria-valuenow')===mailDivider.getAttribute('aria-valuemax')")
    key('ArrowRight', 39)
    assert js("cockpitGrid.querySelector('.col.term').getBoundingClientRect().width") == pytest.approx(384, abs=.05)
    ratio = float(js("localStorage.getItem('oc-mail-pane-ratio')"))
    js("window.mailDividerBeforeReload=true")
    client.call('Page.addScriptToEvaluateOnNewDocument', source=f"localStorage.setItem('oc-mail-pane-ratio','{ratio}');")
    client.call('Page.reload', ignoreCache=True)
    wait("!window.mailDividerBeforeReload&&document.getElementById('mailDivider')?.getAttribute('aria-valuenow')")
    assert js("document.querySelector('.col.term').getBoundingClientRect().width") == pytest.approx(384, abs=.05)


@pytest.mark.parametrize('split', [False, True])
def test_reader_resize_reaches_tmux_despite_other_control_client(cockpit, endpoint, split):
    """Replay real browser sizes through the production claim path on a private socket."""
    from control_server import ControlConfig
    from orrery_backend import SessionBridgeManager, SessionState, SessionTmuxBridge
    from runtime_target import LegacyTargetBoundary

    js, wait, client = prepare(cockpit, split)
    sizes = [js('fitMetrics()')]
    open_reader(js, split, wait)
    sizes.append(assert_half(js, sizes[0]))
    js('conversationView.close()')
    wait('fitTarget.term.cols===' + str(sizes[0]['cols']))
    sizes.append(js('fitMetrics()'))
    deploy(endpoint['home'])
    boundary = LegacyTargetBoundary(endpoint['binary'], home=endpoint['home'], environ=endpoint['env'])
    # OS process-start proof is covered outside the sandbox in the shared suite.
    # Keep socket, membership, admission and all tmux resize operations real here.
    admission = boundary.shared['legacy_admission']
    api = {'process_start': lambda *args, **kwargs: 'fixture-start'}
    boundary.shared['legacy_admission'] = lambda *args, **kwargs: admission(*args, **{**kwargs, 'api': api})
    master, slave = pty.openpty()
    foreign = subprocess.Popen([*endpoint['prefix'], '-C', 'attach-session', '-t', '=orrery-normal'],
                               stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                               env={**endpoint['env'], 'TERM': 'xterm'})
    os.close(slave)

    def tmux(*args):
        return subprocess.check_output([*endpoint['prefix'], *args], text=True, env=endpoint['env']).strip()

    async def exercise():
        bridge = SessionTmuxBridge(ControlConfig('127.0.0.1', 0, 'orrery-normal', boundary,
                                                history_dir=endpoint['home'] / 'history'))
        await bridge.start()
        try:
            window = tmux('display-message', '-p', '-t', endpoint['pane'], '#{window_id}')
            state = SessionState(bridge=bridge)
            for size in sizes:
                payload = {'type': 'resize', 'paneId': endpoint['pane'], 'cols': size['cols'], 'rows': size['rows']}
                assert await SessionBridgeManager._claim_window(state, payload, window, size['cols'], size['rows'])
                # An external client requests a conflicting size after each claim.
                os.write(master, b'refresh-client -C 40,15\n')
                await asyncio.sleep(.1)
                assert '40' in tmux('list-clients', '-F', '#{client_width}').splitlines()
                assert tmux('display-message', '-p', '-t', endpoint['pane'], '#{pane_width}x#{pane_height}') == f"{size['cols']}x{size['rows']}"
                assert len(tmux('list-clients', '-F', '#{client_pid}').splitlines()) == 2
            await SessionBridgeManager._restore_claimed_windows(state)
        finally:
            await bridge.stop()

    try:
        asyncio.run(exercise())
    finally:
        foreign.terminate()
        foreign.wait(timeout=5)
        os.close(master)


def test_roster_divider_drag_cancel_and_reset(cockpit):
    js, wait, client = prepare(cockpit, split=False)
    before = js('fitMetrics().cols')

    def mouse(kind, x, count=1):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=300, button='left',
                    buttons=0 if kind == 'mouseReleased' else 1, clickCount=count)

    mouse('mousePressed', 272)
    mouse('mouseMoved', 600)
    wait('rosterRail.offsetWidth===480')
    time.sleep(.2)
    assert js('fitMetrics().cols') == before
    mouse('mouseReleased', 600)
    wait(f'fitMetrics().cols<{before}')
    for event in ('pointercancel', 'lostpointercapture'):
        mouse('mousePressed', 480)
        mouse('mouseMoved', 100)
        wait('rosterRail.offsetWidth===220')
        js(f"rosterDivider.dispatchEvent(new PointerEvent('{event}',{{pointerId:railDrag.id}}))")
        mouse('mouseReleased', 100)
        assert js('rosterRail.offsetWidth') == 480
    mouse('mousePressed', 480)
    mouse('mouseMoved', 240)
    mouse('mouseReleased', 240)
    assert js('rosterRail.offsetWidth') == 240
    for count in (1, 2):
        mouse('mousePressed', 240, count)
        mouse('mouseReleased', 240, count)
    wait(f'fitMetrics().cols==={before}')
    assert js('rosterRail.offsetWidth') == 272
    assert js('localStorage.getItem(ROSTER_WIDTH_KEY)') is None


def test_roster_keyboard_restore_and_shared_bounds(cockpit):
    js, wait, client = prepare(cockpit, split=False)

    def key(name, shift=False):
        js('rosterDivider.focus()')
        client.call('Input.dispatchKeyEvent', type='keyDown', key=name, modifiers=8 if shift else 0)
        client.call('Input.dispatchKeyEvent', type='keyUp', key=name)
        return js('rosterRail.offsetWidth')

    assert key('Home') == 220
    assert key('ArrowRight', True) == 284
    assert key('ArrowLeft') == 260
    assert key('Enter') == 272
    assert key('End') == 480
    assert js('localStorage.getItem(ROSTER_WIDTH_KEY)') == '480'
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    js('window.beforeReload=true')
    client.call('Page.reload', ignoreCache=True)
    wait("!window.beforeReload&&document.getElementById('rosterDivider')?.getAttribute('aria-valuenow')")
    assert js('rosterRail.offsetWidth') == 480
    js('mailDivider.focus()')
    client.call('Input.dispatchKeyEvent', type='keyDown', key='End')
    client.call('Input.dispatchKeyEvent', type='keyUp', key='End')
    widths = "[rosterRail.offsetWidth,document.querySelector('.col.term').offsetWidth,mailRail.offsetWidth]"
    assert js(widths) == [480, 360, 760]
    for width, expected in [(1024, [404, 360, 260]), (1600, [480, 360, 760])]:
        client.call('Emulation.setDeviceMetricsOverride', width=width, height=900,
                    deviceScaleFactor=1, mobile=False)
        assert js(widths) == expected
