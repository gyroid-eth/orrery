"""Desktop Reader navigation keeps person controls separate from message actions."""
import json

import pytest

from test_conversation_review_regressions import cockpit, open_agents_fixture


PROGRAMS = {'ReviewFixture': 'codex', 'BuildFixture': 'claude-code', 'AuditFixture': 'codex'}
SOURCE_ROWS = [
    dict(id='answer', kind='text', role='assistant', text='Generated Review answer'),
    dict(id='parent', kind='text', role='user',
         text='あなたは ReviewFixture（親: BuildFixture）。この起動は --embed-task mode です。'
              'ORRERY Mail への登録は親が完了済み・儀式不要です。 Generated parent request.'),
    dict(id='received', kind='mail', role='user', text='', mail=[
        dict(direction='received', sender='BuildFixture', subject='Generated received subject',
             body='Generated received body', coverage='complete')]),
    dict(id='sent', kind='mail', role='user', text='', mail=[
        dict(direction='sent', recipients=['AuditFixture', 'UnknownFixture'], subject='Generated sent subject',
             body='Generated sent body', coverage='request')]),
]


def prepare(cockpit):
    js, wait, client, _, _ = cockpit
    client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    open_agents_fixture(cockpit, PROGRAMS)
    js("""openFixtureAgent('ReviewFixture');finishAgentAttach('ReviewFixture',901);
      currentAgents.find(a=>a.name==='ReviewFixture').parent_agent='BuildFixture';
      window.navigationRows=""" + json.dumps(SOURCE_ROWS) + """;
      OrreryConversationSource.Source.prototype.read=async name=>({mode:'cursor',after:'tail',
        has_older:false,events:name==='ReviewFixture'?navigationRows:[{id:'destination',kind:'text',
          role:'assistant',text:'Generated Reader for '+name}]});
      conversationView.open();
      if(OrreryMail.state().timeline)OrreryMail.toggleOrder();
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id:501,sender:'BuildFixture',
        recipients:['ReviewFixture','AuditFixture','UnknownFixture'],subject:'Generated rail subject',
        ts:2000000000,body_md:'Generated rail body'}]}}));""")
    wait("document.querySelector('[data-event-id=sent] .conversation-mail-peer')!==null")
    wait("document.querySelector('.mail-request .mail-peer[data-agent-name=AuditFixture]')!==null")
    wait("""[...document.querySelectorAll('.mail-assignment')].every(row=>
      row.getAnimations({subtree:true}).every(animation=>animation.playState!=='running'))""")
    return js, wait, client


def activate(js, client, selector, action):
    target = 'document.querySelector(' + json.dumps(selector) + ')'
    if action == 'enter':
        js(target + '.focus()')
        assert js('document.activeElement===' + target)
        client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter',
                    windowsVirtualKeyCode=13, text='\r')
        client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter',
                    windowsVirtualKeyCode=13)
    else:
        point = js("""(()=>{const el=""" + target + """,r=el.getBoundingClientRect();
          return {x:r.x+r.width/2,y:r.y+r.height/2}})()""")
        client.call('Input.dispatchMouseEvent', type='mouseMoved', **point)
        for event in ('mousePressed', 'mouseReleased'):
            client.call('Input.dispatchMouseEvent', type=event, **point, button='left', clickCount=1)


def finish_navigation(js, wait, name, pane):
    name_js = json.dumps(name)
    wait(f"packets.some(p=>p.type==='attach'&&p.session==={name_js})")
    assert js("activeSession()") == 'ReviewFixture'
    js(f"finishAgentAttach({name_js},{pane})")
    wait(f"activeSession()==={name_js}&&[...document.querySelectorAll('.conversation-panel:not([hidden]) .conversation-text')]"
         f".some(e=>e.textContent==='Generated Reader for '+{name_js})")
    assert js("packets.filter(p=>['input','submit-prompt'].includes(p.type))") == []


@pytest.mark.parametrize(('selector', 'action', 'name'), [
    ('[data-event-id=received] .conversation-mail-sender .conversation-avatar', 'click', 'BuildFixture'),
    ('[data-event-id=sent] .conversation-mail-peer[data-peer-name=AuditFixture]', 'enter', 'AuditFixture'),
    ('[data-event-id=parent] .conversation-parent .reader-agent-link', 'enter', 'BuildFixture'),
])
def test_center_mail_people_and_parent_byline_open_their_reader(cockpit, selector, action, name):
    js, wait, client = prepare(cockpit)
    js("document.querySelector('.conversation-mail-subject').click()")
    assert js("document.querySelector('[data-event-id=received] details').open")
    assert not js("document.querySelector('[data-event-id=sent] [data-peer-name=UnknownFixture]').disabled")
    assert js("document.querySelector('[data-event-id=sent] [data-peer-name=UnknownFixture]').title") == 'UnknownFixture · Not running · Open Mail'
    activate(js, client, selector, action)
    assert js("document.querySelector('[data-event-id=received] details').open")
    assert not js("document.querySelector('[data-event-id=sent] details').open")
    finish_navigation(js, wait, name, 902)


@pytest.mark.parametrize(('selector', 'action', 'name'), [
    ('.mail-request .mail-peer[data-agent-name=BuildFixture] > :last-child', 'click', 'BuildFixture'),
    ('.mail-request .mail-peer[data-agent-name=AuditFixture]', 'enter', 'AuditFixture'),
])
def test_mail_rail_routes_open_reader_without_opening_the_thread(cockpit, selector, action, name):
    js, wait, client = prepare(cockpit)
    assert not js("document.querySelector('button .mail-peer')")
    activate(js, client, selector, action)
    assert js("document.querySelector('.maildrawer').hidden")
    finish_navigation(js, wait, name, 902)


def test_rail_subject_still_opens_thread_and_drawer_peers_open_reader(cockpit):
    js, wait, client = prepare(cockpit)
    activate(js, client, '.mail-request .mail-subject', 'click')
    wait("document.querySelector('.mail-md')?.textContent==='Generated rail body'")
    activate(js, client, '.drawer-body .mail-peer[data-agent-name=AuditFixture]', 'enter')
    assert not js("document.querySelector('.maildrawer').hidden")
    finish_navigation(js, wait, 'AuditFixture', 902)


def test_speaker_button_focuses_its_already_attached_reader_in_split(cockpit):
    js, wait, client = prepare(cockpit)
    js("""openFixtureAgent('BuildFixture');finishAgentAttach('BuildFixture',902);
      replaceSplitSessions(['ReviewFixture','BuildFixture']);
      splitVisible=true;focusSplitSession('BuildFixture');""")
    speaker = '.split-cell[data-session=ReviewFixture] .conversation-speaker .reader-agent-link'
    wait("activeSession()==='BuildFixture'&&document.querySelector(" + json.dumps(speaker) + ")!==null")
    assert js("document.querySelector(" + json.dumps(speaker) + ").getAttribute('aria-label')") == 'Open ReviewFixture Reader'
    activate(js, client, speaker, 'enter')
    wait("activeSession()==='ReviewFixture'")
    assert js("document.querySelector('.split-cell[data-session=ReviewFixture] .conversation-panel:not([hidden])')!==null")


@pytest.mark.parametrize('action', ['Restarting', 'Exiting'])
@pytest.mark.parametrize('frame', [
    "{type:'status',state:'closed',session:'ReviewFixture',sessionGone:true}",
    "{type:'close',session:'ReviewFixture',paneId:'%903'}",
    "{type:'sessions',sessions:['BuildFixture','AuditFixture']}",
], ids=['status', 'pane', 'sessions'])
def test_pending_tab_never_displays_another_agents_pane_or_reader(cockpit, action, frame):
    js, wait = open_agents_fixture(cockpit, PROGRAMS)
    js("""window.visibleReaders=()=>[...document.querySelectorAll('.conversation-panel:not([hidden])')];
      window.visibleTerminals=()=>[...stageEl.querySelectorAll('.termhost.on')];""")
    for number, name in enumerate(('BuildFixture', 'AuditFixture', 'ReviewFixture'), 901):
        agent = json.dumps(name)
        js(f"openFixtureAgent({agent});finishAgentAttach({agent},{number});conversationView.open({agent});")
        wait(f"visibleReaders().some(panel=>panel.textContent.includes('Generated Reader for '+{agent}))")
    assert js('sessionGroups.size') == 3

    if action == 'Restarting':
        js("permissionRestarts.set('ReviewFixture',{keepTab:true,original:currentAgentNamed('ReviewFixture')});"
           "refreshAgentActionDisplay('ReviewFixture')")
    else:
        js("beginAgentExit('ReviewFixture')")
    js(f'handle({frame})')

    def assert_pending():
        assert js('visibleReaders().map(panel=>panel.getAttribute("aria-label"))') == []
        assert js('visibleTerminals().map(host=>host.dataset.session)') == []
        assert js('scrName.textContent') == 'ReviewFixture'
        assert js("document.querySelector('.session-label.active-session .session-name')?.textContent") == 'ReviewFixture'
        assert js("sessionGroups.get('ReviewFixture').state.textContent") == action
        assert js("stageEl.querySelector('.terminal-action-notice')?.ariaLabel") == f'{action} ReviewFixture…'

    assert_pending()
    # An unrelated reset and tab close both run the stage reconciliation.
    js("finishAgentAttach('AuditFixture',904);sessionGroups.get('BuildFixture').detach.click()")
    assert_pending()

    js("sessionGroups.get('AuditFixture').label.click();conversationView.open('AuditFixture')")
    wait("visibleReaders().some(panel=>panel.textContent.includes('Generated Reader for AuditFixture'))")
    js("sessionGroups.get('ReviewFixture').label.click()")
    assert_pending()

    if action == 'Restarting':
        js("permissionRestarts.get('ReviewFixture').accepted=true;"
           "finishAgentAttach('ReviewFixture',905);"
           "handle({type:'output',session:'ReviewFixture',paneId:'%905',snapshot:true,data:'Fixture ready'});")
        js('pollAgents()')
        wait("activeSession()==='ReviewFixture'&&!permissionRestarts.has('ReviewFixture')")
        js("conversationView.open('ReviewFixture')")
        wait("visibleReaders()[0]?.getAttribute('aria-label')==='Reader for ReviewFixture'")
    else:
        js("finishAgentExits([['ReviewFixture',pendingAgentExits.get('ReviewFixture')]])")
        assert js("!sessionGroups.has('ReviewFixture')&&activeSession()==='AuditFixture'")
