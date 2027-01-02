"""The desktop rail uses the existing Worktrees frame only while selected."""
import pytest

from test_cockpit_tour import tour_browser
from test_goo_menu import wait


@pytest.fixture
def rail_page():
    frame = b"""<!doctype html><title>Worktrees</title><script>
      window.events=[];
      window.pauseWorktrees=()=>window.pausedWhileVisible=!!frameElement.clientHeight;
      addEventListener('message', e=>{
        events.push(e.data.type);
        if(e.data.type==='orrery-worktrees-roster')window.roster=e.data;
      });
      parent.postMessage({type:'orrery-worktrees-ready',version:2},location.origin);
    </script>"""
    return {'oc-first-flight-v1': '{"seen":true}'}, None, {
        '/network/worktrees.html?embed=1&rail=1': ('text/html', frame),
        '/network/worktrees.html?embed=1': ('text/html', frame),
        '/telemetry/agents?scope=live': ('application/json',
            b'{"worktrees_mail_v1":true,"agents":[]}')
    }


@pytest.mark.parametrize('tour_browser', ['rail_page'], indirect=True)
def test_rail_lazy_pause_and_keyboard(tour_browser):
    client, js = tour_browser
    assert wait(js, "!railTabs.hidden")
    assert js("[railMail,railWork].every(t=>t.title && t.querySelector('svg[aria-hidden=true]'))")
    js("railMail.lastElementChild.hidden=false;railMail.lastElementChild.textContent='12'")
    names = [n['name']['value'] for n in client.call('Accessibility.getFullAXTree')['nodes']
             if n.get('role', {}).get('value') == 'tab' and 'name' in n]
    assert 'Mail 12' in names and 'Worktrees' in names, names
    js("railMail.lastElementChild.hidden=true;railMail.lastElementChild.textContent=''")
    assert js("railJobs.hidden && !railJobs.firstChild && mail.clientHeight>0")
    js("""liveRosterAgents=[{running:true,open_stickers:{count:2}}];
        document.dispatchEvent(new Event('oc:peer-preview-data'));
        railMail.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}))""")
    assert wait(js, "railJobs.firstChild?.hidden===false")
    assert js("""window.frameTab=railJobs.firstChild.contentWindow;
        !railJobs.hidden && !mail.clientHeight && !railWork.querySelector('span')
        && railWork.getAttribute('aria-selected')==='true'""")
    js("document.querySelector('.mail-attention-badge').click()")
    assert wait(js, "railJobs.hidden && frameTab.events.includes('net-pause')")
    assert js("frameTab.pausedWhileVisible")
    js("railWork.click()")
    assert wait(js, "frameTab.events.includes('net-resume')")
    js("OrreryMail.openFilterPanel()")
    assert js("railJobs.hidden && mail.clientHeight>0")
    js("railWork.click(); OrreryMail.toggleOrder()")
    assert js("railJobs.hidden && localStorage.getItem('oc-mail-rail-worktrees')==='0'")
    js("OrreryMail.worktreesAvailable(false)")
    assert js("railTabs.hidden && !railJobs.firstChild && mail.clientHeight>0")


@pytest.mark.parametrize('tour_browser', ['rail_page'], indirect=True)
def test_arrivals_and_saved_tab(tour_browser):
    _, js = tour_browser
    assert wait(js, "!railTabs.hidden && performance.getEntriesByType('resource').some("
                    "r=>r.name.includes('/telemetry/mail/recent'))")
    assert js("!railWork.querySelector('span')")
    js("""railWork.click();
        const mailArrival=()=>document.dispatchEvent(new CustomEvent('oc:mail',
          {detail:{messages:[{id:12,sender:'Fixture',subject:'First'}]}}));
        mailArrival();mailArrival()""")
    assert js("railMail.lastElementChild.textContent==='1' && !railJobs.hidden")
    assert js("localStorage.getItem('oc-mail-rail-worktrees')==='1'")
    js("railMail.click()")
    assert js("railMail.lastElementChild.hidden && mail.innerText.includes('First')")
    js("railWork.click();OrreryMail.worktreesAvailable(false)")
    assert js("railTabs.hidden && railJobs.hidden && mail.clientHeight>0")
    js("OrreryMail.worktreesAvailable(true)")
    assert wait(js, "railJobs.firstChild?.hidden===false")


@pytest.mark.parametrize('tour_browser', ['rail_page'], indirect=True)
def test_only_current_roster_opens_reader_in_place(tour_browser):
    _, js = tour_browser
    assert wait(js, "!railTabs.hidden")
    js("""liveRosterAgents=[{name:'Fixture',created:1,running:true,session_action_revision:'first'}];
        railWork.click();window.child=railJobs.firstChild.contentWindow;void 0""")
    assert wait(js, "child.roster?.agents[0]?.name==='Fixture'")
    js("""window.jumps=[];
        jumpToSessionTarget=(n,options)=>jumps.push([n,options.reader]);
        const openJob=()=>dispatchEvent(new MessageEvent('message',{origin:location.origin,
          source:child,data:{type:'orrery-jump',name:'Fixture',machine:'',generation:child.roster.generation}}));
        liveRosterAgents[0].session_action_revision='next';openJob()""")
    assert js("jumps.length===0")
    js("document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:liveRosterAgents}}))")
    assert wait(js, "child.roster.generation>1")
    assert js("openJob();!railJobs.hidden && jumps") == [['Fixture', True]]


@pytest.mark.parametrize('tour_browser', ['rail_page'], indirect=True)
def test_peer_reconnect_and_mail_filter(tour_browser):
    _, js = tour_browser
    assert wait(js, "!railTabs.hidden")
    js("""window.OrreryPeerFixture={...OrreryPeerFixture,isEnabled:()=>true};
        const snapshot=(...ids)=>document.dispatchEvent(new CustomEvent('oc:peer-preview-data',
          {detail:{snapshot:{agents:[],messages:ids.map(id=>({id,sender:'Example',subject:'Update'}))}}}));
        snapshot(10);
        document.dispatchEvent(new CustomEvent('oc:filter-mail-pair',{detail:{a:'Example',b:'Fixture'}}))""")
    assert js("OrreryMail.state().activePair")
    js("railWork.click();snapshot();snapshot(10)")
    assert js("railMail.lastElementChild.hidden")
    js("snapshot(10,11);snapshot();snapshot(10,11)")
    assert js("railMail.lastElementChild.textContent==='1'")
    js("railMail.click()")
    assert js("OrreryMail.state().activePair")


@pytest.fixture
def masked_rail(rail_page):
    storage, prefs, responses = rail_page
    storage['orrery.demo-mode.v1'] = '1'
    responses['/telemetry/identity'] = ('application/json', b'{"users":["Fixture"]}')
    return storage, prefs, responses


@pytest.mark.parametrize('tour_browser', ['masked_rail'], indirect=True)
def test_demo_mail_and_worktrees_keep_their_controls(tour_browser):
    _, js = tour_browser
    assert wait(js, "!railTabs.hidden && document.documentElement.dataset.demo==='on'")
    js("""window.railState=(on,work)=>{
          OrreryDemo.refresh({on,identity:{users:['viewer'],hosts:[]},words:['Orchid']});
          const root=work?railJobs.firstChild.contentDocument.body:mail;
          return JSON.stringify([root.innerText,[...root.querySelectorAll('button,img,.initials,[role=button]')]
            .map(e=>[e.title,e.ariaLabel,e.checkVisibility({opacityProperty:true,visibilityProperty:true}),
              !!e.disabled,getComputedStyle(e).pointerEvents])]);
        };
        document.dispatchEvent(new CustomEvent('oc:mail',
          {detail:{messages:[{id:12,sender:'Fixture',subject:'Orchid report'}]}}))""")
    for work in ('false', 'true'):
        if work == 'true':
            js("railWork.click()")
            # The blank page before the real one is observed too.
            assert wait(js, """(()=>{const doc=railJobs.firstChild?.contentDocument;
                return !!doc?.__orreryDemoObserved&&doc.URL.includes('worktrees.html')&&doc.readyState==='complete'})()""")
            js("""const job=railJobs.firstChild.contentDocument.createElement('button');
                job.textContent='Orchid tree';railJobs.firstChild.contentDocument.body.append(job)""")
        before = js(f"railState(false,{work})")
        assert 'Orchid' in before
        assert js(f"railState(true,{work})") == before.replace('Orchid', '******')
        assert js(f"railState(false,{work})") == before


@pytest.mark.parametrize('tour_browser', ['masked_rail'], indirect=True)
def test_pause_masks_and_ignores_covered_frame(tour_browser):
    _, js = tour_browser
    assert wait(js, "!railTabs.hidden && document.documentElement.dataset.demo==='on'")
    js("""liveRosterAgents=[{name:'Fixture',created:1,running:true,session_action_revision:'first'}];
        railWork.click();window.railFrame=railJobs.firstChild;void 0""")
    observed = "railFrame.contentDocument.__orreryDemoObserved"
    assert wait(js, observed + " && railFrame.contentWindow.roster?.agents.length===1")
    js("railMail.click()")
    assert js("railFrame.hidden && !railFrame.__orreryDemoFrame && !" + observed)
    js("railWork.click()")
    assert js(observed + " && !railFrame.hidden")
    js("openNetwork('worktrees')")
    assert wait(js, "!!networkFrame.contentWindow.roster")
    assert js("railFrame.hidden && !" + observed)
    js("""window.jumps=[];
        jumpToSessionTarget=jumpToAgent=n=>jumps.push(n);
        const child=railFrame.contentWindow;
        dispatchEvent(new MessageEvent('message',{origin:location.origin,source:child,
          data:{type:'orrery-jump',name:'Fixture',machine:'',generation:child.roster.generation}}))""")
    assert js("!jumps.length && networkOverlay.classList.contains('on')")
    js("networkClose.click()")
    assert js(observed + " && !railFrame.hidden")
    js("OrreryRail.openFullGraph()")
    assert js("railFrame.hidden && !" + observed)
    js("OrreryRail.closePlanetarium()")
    assert js(observed + " && !railFrame.hidden")


def test_legacy_roster_has_no_rail(tour_browser):
    _, js = tour_browser
    assert js("railTabs.hidden && railJobs.hidden && !railJobs.firstChild && mail.clientHeight>0")
