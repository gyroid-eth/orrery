"""Ended local/remote Mail peer names open Mail instead of silently doing nothing."""
import json

from test_conversation_review_regressions import cockpit, open_agents_fixture


def _setup(cockpit):
    js, wait = open_agents_fixture(cockpit, {"LiveLocal": "codex"})
    events = [
        dict(
            id="m-local-ended",
            kind="mail",
            role="user",
            text="",
            ts="2026-12-22T05:00:00Z",
            mail=[dict(direction="received", sender="EndedLocal", recipients=["LiveLocal"],
                       subject="Local finished note", importance="normal", coverage="complete",
                       body="Hello from ended local.")],
        ),
        dict(
            id="m-remote-ended",
            kind="mail",
            role="user",
            text="",
            ts="2026-12-22T05:01:00Z",
            mail=[dict(direction="received", sender="EndedRemote@wsl", recipients=["LiveLocal"],
                       subject="Remote finished note", importance="normal", coverage="complete",
                       body="Hello from ended remote.")],
        ),
    ]
    js("""
      window.mailFetches=[];
      window.navCalls=[];
      window.origFetch=window.fetch;
      window.fetch=(url,opts)=>{
        const s=String(url);
        if(s.startsWith('/telemetry/mail/recent?')){
          mailFetches.push(s);
          const q=new URL(s,location.origin).searchParams.get('agent');
          const rows=q==='EndedLocal'
            ?[{id:901,ts:1790000001,sender:'EndedLocal',recipients:[{name:'LiveLocal',kind:'to'}],
               subject:'Local finished note',excerpt:'Hello from ended local.',importance:'normal',thread_id:'t-local',body_md:'Hello from ended local.'}]
            :q==='EndedRemote@wsl'
            ?[{id:902,ts:1790000002,sender:'EndedRemote@wsl',recipients:[{name:'LiveLocal',kind:'to'}],
               subject:'Remote finished note',excerpt:'Hello from ended remote.',importance:'normal',thread_id:'t-remote',body_md:'Hello from ended remote.'}]
            :[];
          return Promise.resolve(new Response(JSON.stringify({ok:true,now:1790000100,messages:rows}),{headers:{'Content-Type':'application/json'}}));
        }
        return origFetch(url,opts);
      };
      window.OrreryPeerFixture={
        isEnabled:()=>true,
        getPreferences:()=>({}),
        getSnapshot:()=>({
          machines:[
            {id:'inst-mac',name:'mac',slug:'mac',glyph:'◆',tone_token:'local',isLocal:true},
            {id:'inst-wsl',name:'wsl',slug:'wsl',glyph:'▲',tone_token:'peer-a',isLocal:false},
          ],
          agents:[
            {name:'LiveRemote',machine_id:'inst-wsl',machine_slug:'wsl',isLocal:false,party_key:'v1:inst-wsl:7'},
          ],
          messages:[],
        }),
        peekSnapshot(){return this.getSnapshot();},
        isRemoteParty:p=>Boolean(p&&p.isLocal===false),
        partyKey:p=>p?.party_key||'',
      };
      jumpToSessionTarget=(name,opts)=>navCalls.push(['local',name,Boolean(opts?.reader)]);
      openRemoteAgentTab=agent=>{navCalls.push(['remote',agent?.name]);return true;};
      OrreryConversationSource.Source.prototype.read=async()=>({
        mode:'cursor',after:'end',events:""" + json.dumps(events) + """
      });
      openFixtureAgent('LiveLocal');finishAgentAttach('LiveLocal',1);conversationView.open();
    """)
    wait("document.querySelectorAll('.conversation-mail-sender').length>=2")
    js("window.navCalls=[]")
    return js, wait


def test_ended_local_and_remote_mail_links_open_mail_and_keep_live_behavior(cockpit):
    js, wait = _setup(cockpit)

    # 1. Ended local agent
    local_info = js("""(()=>{
      const b=document.querySelector('[data-event-id="m-local-ended"] .conversation-mail-sender');
      return {disabled:b.disabled,title:b.title,aria:b.getAttribute('aria-label')};
    })()""")
    assert local_info == {
        "disabled": False,
        "title": "EndedLocal · Not running · Open Mail",
        "aria": "EndedLocal · Not running · Open Mail",
    }
    js("document.querySelector('[data-event-id=\"m-local-ended\"] .conversation-mail-sender').click()")
    wait("document.querySelector('#mail').textContent.includes('Local finished note')")
    assert any("agent=EndedLocal" in u for u in js("mailFetches"))
    assert js("navCalls") == []

    # 2. Ended remote agent (Name@wsl)
    remote_info = js("""(()=>{
      const b=document.querySelector('[data-event-id="m-remote-ended"] .conversation-mail-sender');
      return {disabled:b.disabled,title:b.title,aria:b.getAttribute('aria-label')};
    })()""")
    assert remote_info == {
        "disabled": False,
        "title": "EndedRemote@wsl · Not running · Open Mail",
        "aria": "EndedRemote@wsl · Not running · Open Mail",
    }
    js("document.querySelector('[data-event-id=\"m-remote-ended\"] .conversation-mail-sender').click()")
    wait("document.querySelector('#mail').textContent.includes('Remote finished note')")
    assert any("agent=EndedRemote%40wsl" in u for u in js("mailFetches"))
    assert js("navCalls") == []

    # 3. Live remote counterpart still opens its remote pane (unchanged)
    live_remote = js("""(()=>{
      const b=document.createElement('button');
      configureReaderAgentButton(b,'LiveRemote@wsl');
      b.click();
      return {disabled:b.disabled,title:b.title,aria:b.getAttribute('aria-label')};
    })()""")
    assert live_remote == {
        "disabled": False,
        "title": "LiveRemote@wsl · Open pane",
        "aria": "LiveRemote@wsl · Open pane",
    }
    assert js("navCalls") == [["remote", "LiveRemote"]]

    # 4. Running local agent without Reader/terminal omits "Not running"
    no_term = js("""(()=>{
      const orig=agentHasNoTerminal;
      agentHasNoTerminal=n=>n==='LiveLocal'||orig(n);
      const b=document.createElement('button');
      configureReaderAgentButton(b,'LiveLocal');
      agentHasNoTerminal=orig;
      return {disabled:b.disabled,title:b.title,aria:b.getAttribute('aria-label')};
    })()""")
    assert no_term == {
        "disabled": False,
        "title": "LiveLocal · Open Mail",
        "aria": "LiveLocal · Open Mail",
    }

    # 5. Live local agent with Reader disabled also omits "Not running"
    reader_off = js("""(()=>{
      localStorage.setItem('oc-term-conversation-enabled','0');
      const b=document.createElement('button');
      configureReaderAgentButton(b,'LiveLocal');
      localStorage.removeItem('oc-term-conversation-enabled');
      return {disabled:b.disabled,title:b.title,aria:b.getAttribute('aria-label')};
    })()""")
    assert reader_off == {
        "disabled": False,
        "title": "LiveLocal · Open Mail",
        "aria": "LiveLocal · Open Mail",
    }


def test_solo_has_no_mail_fallback(cockpit):
    js, wait, client, _, _ = cockpit
    client.call('Page.navigate', url=js("location.origin+'/cockpit.html?solo=1&session=Example'"))
    wait("typeof configureReaderAgentButton==='function'&&soloSession==='Example'")
    assert js("""(()=>{
        const b=document.createElement('button');
        configureReaderAgentButton(b,'EndedLocal');
        return b.disabled&&!b.onclick&&!b.title.includes('Open Mail');
    })()""")


def test_disconnected_peer_does_not_claim_agent_ended(cockpit):
    js, _ = _setup(cockpit)
    assert js("""(()=>{
        const snap=OrreryPeerFixture.getSnapshot();
        snap.machines[1].connection={state:'unreachable'};
        OrreryPeerFixture.peekSnapshot=()=>snap;
        const b=document.createElement('button');
        configureReaderAgentButton(b,'EndedRemote@wsl');
        return [b.disabled,b.title,b.getAttribute('aria-label')];
    })()""") == [False, 'EndedRemote@wsl · Open Mail', 'EndedRemote@wsl · Open Mail']
