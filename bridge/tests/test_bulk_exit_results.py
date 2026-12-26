"""Bulk Exit in the real cockpit, with a disposable roster and synthetic answers."""
from tests.test_roster_bulk_reboot import roster  # noqa: F401


def press(js, element):
    x, y = js(f"""(()=>{{
      const node={element};node.scrollIntoView({{block:'nearest'}});
      const r=node.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;
      if(!node.contains(document.elementFromPoint(x,y)))throw Error('Control covered: '+node.outerHTML.slice(0,120));
      return [x,y];
    }})()""")
    for kind in ('mousePressed', 'mouseReleased'):
        js.client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)


def select(js, *names):
    for name in names:
        press(js, f"tiles.get('{name}')")
    press(js, 'rosterBulkExit')
    press(js, 'rosterBulkExit')


def test_all_accepted_needs_no_list(roster):
    js, wait, _ = roster
    select(js, 'CopperFixture', 'IndigoFixture')
    wait("!rosterSelectMode&&pendingAgentExits.size===2")
    assert js("!bulkExitResults.open&&rosterExitResultsBtn.hidden")


def test_refused_shell_still_opens_after_select_closes(roster):
    js, wait, state = roster
    state['failures'][('/api/exit', 'QuartzFixture')] = 'Close the remaining shell from its terminal.'
    select(js, 'QuartzFixture')
    wait("bulkExitResults.open&&!currentAgentNamed('QuartzFixture')")
    js("window.opened=[];jumpToAgent=name=>opened.push(name)")
    press(js, "bulkExitResultsList.querySelector('button')")
    wait("opened.length===1||toastEl.textContent.includes('session changed')")
    assert js("opened") == ['QuartzFixture']
    assert state['reads'].count('QuartzFixture') == 1
    state['finished_shell_present'] = False
    press(js, 'rosterExitResultsBtn')
    press(js, "bulkExitResultsList.querySelector('button')")
    wait("toastEl.textContent.includes('session changed')")
    assert js("opened") == ['QuartzFixture']


def test_history_binding_while_waiting_does_not_skip_fourth_exit(roster):
    js, wait, state = roster
    js("""
      const sendExit=window.fetch;
      window.fetch=async(url,opts)=>{
        if(url==='/api/exit'&&JSON.parse(opts.body).session!=='AmberFixture')
          await new Promise(resolve=>releases.push(resolve));
        return sendExit(url,opts);
      };
      window.releases=[];
    """)
    select(js, 'CopperFixture', 'IndigoFixture', 'OpalFixture', 'AmberFixture')
    wait("releases.length===3")
    js("currentAgentNamed('AmberFixture').history_session_id='new';releases.forEach(done=>done())")
    wait("!rosterSelectMode")
    assert len([1 for path, _ in state['trace'] if path == '/api/exit']) == 4


def test_open_after_compaction_and_first_mail_binding(roster):
    js, wait, state = roster
    state['failures'][('/api/exit', 'CopperFixture')] = 'Draft still open'
    select(js, 'CopperFixture')
    wait("bulkExitResults.open")
    js("""window.opened=[];jumpToAgent=name=>opened.push(name);
        Object.assign(currentAgentNamed('CopperFixture'),{history_session_id:'new',mail_agent_id:7})""")
    press(js, "bulkExitResultsList.querySelector('button')")
    assert js("opened") == ['CopperFixture']


def test_mixed_results_follow_the_same_launch_only(roster):
    js, wait, _ = roster
    js("""
      window.people=['codex','claude','dsh','hermes','antigravity'].map((harness_kind,i)=>({
        name:['Copper','Indigo','Amber','Quartz','Silver'][i],running:true,category:'agent',
        harness_kind,program:harness_kind,created:120+i,act_state:i===3?'work':'wait'}));
      const originalFetch=window.fetch, schedule=window.setTimeout;
      window.setTimeout=(fn,ms,...args)=>{
        if(ms===30000&&pendingAgentExits.get('Indigo')?.accepted&&!window.expire)window.expire=fn;
        return schedule(fn,ms,...args);
      };
      window.fetch=async(url,opts)=>{
        if(url==='/telemetry/agents?scope=live')return Response.json({agents:people});
        if(url==='/api/exit'){
          const name=JSON.parse(opts.body).session;
          return name==='Silver'?Response.json({ok:false,error:'Draft still open'},{status:409})
            :Response.json({ok:true,booked:name==='Quartz'});
        }
        return originalFetch(url,opts);
      };
      window.statuses=()=>Array.from(bulkExitResultsList.querySelectorAll('span'),s=>s.textContent);
      pollAgents()
    """)
    wait("tiles.has('Silver')")
    select(js, 'Copper', 'Indigo', 'Amber', 'Quartz', 'Silver')
    wait("bulkExitResults.open")
    assert js("statuses()") == ['Accepted · awaiting roster']*3 + [
        'Closes when the work is done', 'Exit not confirmed']
    assert js("bulkExitResultsList.querySelector('p').textContent") == 'Draft still open'
    press(js, "bulkExitResults.querySelector('form button')")
    js("people.shift();people[1].created++;pollAgents()")
    js("expire()")
    press(js, "rosterExitResultsBtn")
    assert js("statuses().slice(0,3)") == [
        'Exited', 'Accepted · stop not confirmed', 'Stop not confirmed · session changed']
    js("window.opened=[];jumpToAgent=name=>opened.push(name)")
    press(js, "bulkExitResultsList.querySelector('button')")
    assert js("opened") == ['Silver']
    js("people.at(-1).created++;pollAgents()")
    press(js, "rosterExitResultsBtn")
    press(js, "bulkExitResultsList.querySelector('button')")
    assert js("!bulkExitResults.open&&opened.length===1&&toastEl.textContent.includes('session changed')")


def test_demo_can_change_while_peer_and_local_refusals_are_open(roster):
    js, wait, state = roster
    state['failures'][('/api/exit', 'CopperFixture')] = 'Draft awaiting approval'
    js.client.call('Page.addScriptToEvaluateOnNewDocument', source="""
        window.OrreryDemoBootstrap={on:true,identity:{users:['ExampleUser']},words:['CopperFixture','Cloud','Sky','Draft']};
    """)
    js.client.call('Page.reload')
    wait("window.OrreryDemo?.known&&typeof tiles!=='undefined'&&tiles.has('CopperFixture')")
    press(js, 'rosterSelectBtn')
    wait("tiles.has('QuartzFixture')")
    js("""
      window.far={name:'Cloud',machine_slug:'Sky',party_key:'remote',isLocal:false,running:true,created:42};
      peerRosterAgent=key=>key==='remote'?far:null;
      bulkSelectedPeers.set('remote',far);
      exitPeerAgent=async()=>{throw Error('Draft waiting')};
      window.opened=[];openRemoteAgentTab=agent=>opened.push(agent.name);
    """)
    select(js, 'CopperFixture')
    wait("bulkExitResults.open")
    assert js("bulkExitResultsList.children.length") == 2
    assert js("!/Cloud|Sky|CopperFixture|Draft/.test(bulkExitResultsList.textContent)")
    js("OrreryDemo.refresh({on:false})")
    assert js("Array.from(bulkExitResultsList.querySelectorAll('strong,p'),e=>e.textContent)") == [
        'CopperFixture', 'Draft awaiting approval', 'Cloud@Sky', 'Draft waiting']
    js("OrreryDemo.refresh({on:true,identity:{users:['ExampleUser']},words:['Cloud','Draft']})")
    assert js("!/Cloud|Draft/.test(bulkExitResultsList.textContent)")
    press(js, "bulkExitResultsList.lastChild.querySelector('button')")
    assert js("opened") == ['Cloud']
    js("far.created++")
    press(js, 'rosterExitResultsBtn')
    press(js, "bulkExitResultsList.lastChild.querySelector('button')")
    assert js("!bulkExitResults.open&&opened.length===1&&toastEl.textContent.includes('session changed')")
