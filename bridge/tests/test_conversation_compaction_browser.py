"""Real Reader rendering and automatic session rollover on a private HTTP fixture."""
import json
import time

import pytest

from test_conversation_review_regressions import cockpit, stable_roster
from test_conversation_compaction import claude, line, page, row


def prepare(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js('conversationView.close()')
    return js, wait, client


@pytest.mark.parametrize('delivery', ['initial', 'append', 'earlier'])
def test_compaction_is_one_expandable_system_row_beside_a_human_prompt(cockpit, tmp_path, delivery):
    path = tmp_path / 'fixture.jsonl'
    path.write_bytes(b''.join(line(record) for record in [
        claude('user', 'Generated compacted summary.', isCompactSummary=True),
        claude('user', '<local-command-caveat>Fixture native command</local-command-caveat>', isMeta=True),
        claude('user', '<command-name>/compact</command-name>\n<command-message>compact</command-message>'
                       '\n<command-args>Keep chart labels &lt;exact&gt;.</command-args>'),
        claude('user', '<local-command-stdout>\x1b[2mCompacted (ctrl+o to see full summary)\x1b[22m\n'
                       '\x1b[2mPreCompact [fixture hook] completed\x1b[22m</local-command-stdout>'),
        claude('user', 'Generated human request.'),
    ]))
    events = page(row(path, 'claude-code'))['events']
    first = {'initial': events, 'append': events[:1], 'earlier': events[1:]}[delivery]
    js, wait, client = prepare(cockpit)
    js('window.compactFirst=' + json.dumps(first) + ';window.compactAll=' + json.dumps(events) + ';' +
       """OrreryConversationSource.Source.prototype.read=async(name,options)=>({
         events:options.before?compactAll.slice(0,1):options.after?compactAll.slice(1):compactFirst,
         provider:'claude',before:'start',after:'end',has_older:!options.before
       });conversationView.open()""")
    wait(f"document.querySelectorAll('.conversation-event').length==={len(first)}")
    if delivery == 'append':
        js('conversationView.refresh()')
    elif delivery == 'earlier':
        js("document.querySelector('.conversation-older').click()")
    wait("document.querySelectorAll('.conversation-event').length===4")
    assert js("document.querySelectorAll('.conversation-event:not([hidden])').length") == 2
    assert js("document.querySelector('.conversation-system-toggle').textContent") == 'Context compacted'
    assert js("document.querySelector('.conversation-system-toggle .conversation-tool-arrow svg')!==null")
    assert js("document.querySelector('.conversation-system-toggle .conversation-tool-arrow').getAttribute('aria-hidden')") == 'true'
    assert js("[...document.querySelectorAll('.conversation-human')].map(e=>e.getAttribute('aria-label'))") == ['You']
    assert js("document.querySelector('.conversation-system-detail').hidden")
    assert js("document.querySelectorAll('.conversation-code').length") == 0
    js("document.querySelector('.conversation-system-toggle').focus()")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
    wait("!document.querySelector('.conversation-system-detail').hidden")
    assert js("document.querySelector('.conversation-system-detail').textContent") == (
        'Instructions: Keep chart labels <exact>.\n\nGenerated compacted summary.')
    js("document.querySelector('.conversation-system-toggle').click()")
    assert js("document.querySelector('.conversation-system-detail').hidden")
    assert js("packets.filter(p=>p.type==='input')") == []


def changed_source(js, *, repeated=False):
    js("""window.sessionReads=[];OrreryConversationSource.Source.prototype.read=async(name,options)=>{
      sessionReads.push({before:options.before??null,after:options.after??null,at:performance.now()});
      if(""" + ('true' if repeated else 'sessionReads.length===1') + """)throw Object.assign(new Error('changed'),{code:'history_changed'});
      return {events:[{id:'new-session',kind:'text',role:'user',text:'Fresh session body'}],before:'new-start',after:'new-end'};
    };conversationView.refresh();""")


def test_changed_session_clears_old_content_and_reloads_without_retry(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js);enable(count=2)
    changed_source(js)
    wait("document.querySelectorAll('.conversation-event').length===0")
    assert js("document.querySelector('.conversation-retry').hidden")
    assert js("document.querySelector('.conversation-empty').textContent") == 'New session'
    wait("document.querySelector('[data-event-id=new-session]')!==null")
    assert js("document.querySelectorAll('.conversation-event').length") == 1
    assert js("document.querySelector('.conversation-retry').hidden")
    calls = js('sessionReads')
    assert len(calls) == 2 and calls[1]['before'] is None and calls[1]['after'] is None


def test_repeated_changed_errors_get_one_short_retry_then_normal_poll(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js);enable(count=1)
    changed_source(js, repeated=True)
    wait('sessionReads.length===2')
    time.sleep(.8)
    assert js('sessionReads.length') == 2
    assert js("document.querySelector('.conversation-retry').hidden")
    wait('sessionReads.length===3')
    calls = js('sessionReads')
    assert calls[2]['at'] - calls[1]['at'] >= 3500


def test_closing_reader_cancels_pending_session_reload(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js);enable(count=1)
    changed_source(js, repeated=True)
    wait('sessionReads.length===1')
    js('conversationView.close()')
    time.sleep(.6)
    assert js('sessionReads.length') == 1


@pytest.mark.parametrize('code', ['record_too_large', 'provider_unavailable', 'dashboard_upgrade_required'])
def test_permanent_reader_errors_still_require_retry(cockpit, code):
    js, wait, client, _, enable = cockpit
    stable_roster(js);enable(count=1)
    js("window.permanentReads=0;OrreryConversationSource.Source.prototype.read=async()=>{permanentReads++;throw Object.assign(new Error('fixture permanent error'),{code:" + json.dumps(code) + "})};conversationView.refresh()")
    wait("!document.querySelector('.conversation-retry').hidden")
    time.sleep(.6)
    assert js('permanentReads') == 1


def test_claude_atomic_rewrite_resyncs_without_blackout_or_scroll_jump(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js(r"""conversationView.close();
      currentAgents[0].program='claude-code';currentAgents[0].provider='anthropic';
      const initial=Array.from({length:30},(_,i)=>({
        id:`${(i+1)*100}:0:0`,kind:'text',role:i%2?'assistant':'user',
        text:`Claude message ${i} `+'body '.repeat(12),
        ts:`2026-11-04T07:00:${String(i).padStart(2,'0')}.000Z`,
        cursor_before:`${'a'.repeat(24)}:${(i+1)*100}:0:0`,
        cursor_after:`${'a'.repeat(24)}:${(i+2)*100}:0:0`,
      }));
      const resynced=initial.map((e,i)=>({
        ...e,id:`${(i+1)*100+42}:0:0`,
        cursor_before:`${'b'.repeat(24)}:${(i+1)*100+42}:0:0`,
        cursor_after:`${'b'.repeat(24)}:${(i+2)*100+42}:0:0`,
      }));
      resynced.push({
        id:'3142:0:0',kind:'text',role:'assistant',text:'Appended after atomic rewrite',
        ts:'2026-11-04T07:01:00.000Z',
        cursor_before:`${'b'.repeat(24)}:3142:0:0`,cursor_after:`${'b'.repeat(24)}:3200:0:0`,
      });
      window.sawZeroRows=false;
      window.blackoutObserver=new MutationObserver(()=>{
        if(document.querySelectorAll('.conversation-event').length===0)window.sawZeroRows=true;
      });
      window.blackoutObserver.observe(document.querySelector('.conversation-events'),{childList:true});
      window.resyncCalls=[];
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        resyncCalls.push({after:options.after??null});
        if(!options.after&&resyncCalls.length===1){
          return {mode:'cursor',provider:'claude',binding_id:'c'.repeat(24),
            events:initial,before:initial[0].cursor_before,after:initial.at(-1).cursor_after,has_older:true};
        }
        if(options.after===initial.at(-1).cursor_after){
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        }
        return {mode:'cursor',provider:'claude',binding_id:'c'.repeat(24),
          events:resynced,before:resynced[0].cursor_before,after:resynced.at(-1).cursor_after,has_older:true};
      };
      conversationView.open();""")
    wait("document.querySelectorAll('.conversation-event').length===30")
    js("""window.readScroll=document.querySelector('.conversation-scroll');
      window.keptRow=document.querySelector('[data-event-id="1100:0:0"]');
      readScroll.scrollTop=keptRow.offsetTop-24;
      readScroll.dispatchEvent(new Event('scroll'));
      window.beforeTop=readScroll.scrollTop;
      window.sawZeroRows=false;
      conversationView.refresh();""")
    wait("document.querySelectorAll('.conversation-event').length===31")
    assert js("window.sawZeroRows") is False
    assert js("document.contains(window.keptRow)") is True
    assert js("window.keptRow.dataset.eventId") == "1142:0:0"
    assert abs(js("readScroll.scrollTop - window.beforeTop")) <= 1
    assert js("document.querySelector('.conversation-latest').getAttribute('aria-label')") == "Latest · 1 new messages"
    js("window.blackoutObserver.disconnect()")


def test_claude_session_switch_still_clears_old_content(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js("""conversationView.close();
      currentAgents[0].program='claude-code';currentAgents[0].provider='anthropic';
      window.switchPhase=0;
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        if(!options.after&&switchPhase===0){
          switchPhase=1;
          return {mode:'cursor',provider:'claude',binding_id:'a'.repeat(24),
            events:[{id:'100:0:0',kind:'text',role:'user',text:'Old Claude session',ts:'2026-11-04T07:00:00Z'}],
            before:'a'.repeat(24)+':100:0:0',after:'a'.repeat(24)+':200:0:0',has_older:false};
        }
        if(options.after){
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        }
        return {mode:'cursor',provider:'claude',binding_id:'b'.repeat(24),
          events:[{id:'0:0:0',kind:'text',role:'user',text:'New Claude session',ts:'2026-11-04T08:00:00Z'}],
          before:'b'.repeat(24)+':0:0:0',after:'b'.repeat(24)+':100:0:0',has_older:false};
      };
      conversationView.open();""")
    wait("document.querySelector('[data-event-id=\"100:0:0\"]')!==null")
    js("conversationView.refresh();")
    wait("document.querySelectorAll('.conversation-event').length===0")
    assert js("document.querySelector('.conversation-empty').textContent") == 'New session'
    wait("document.querySelector('[data-event-id=\"0:0:0\"]')!==null")
    assert js("document.querySelectorAll('.conversation-event').length") == 1


def test_claude_load_earlier_scrolled_up_atomic_rewrite_restores_anchor(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js(r"""conversationView.close();
      currentAgents[0].program='claude-code';currentAgents[0].provider='anthropic';
      const mk=(count,base,shift,cur,startTs)=>Array.from({length:count},(_,i)=>({
        id:`${base+i*10+shift}:0:0`,kind:'text',role:i%2?'assistant':'user',
        text:`Turn ${base+i*10} `+'body '.repeat(12),
        ts:`2026-11-04T07:${startTs}:${String(i).padStart(2,'0')}.000Z`,
        cursor_before:`${cur}:${base+i*10+shift}:0:0`,
        cursor_after:`${cur}:${base+(i+1)*10+shift}:0:0`,
      }));
      const olderInit=mk(30,1000,0,'a'.repeat(24),'00');
      const tailInit=mk(30,5000,0,'a'.repeat(24),'05');
      const olderNew=mk(30,1000,42,'b'.repeat(24),'00');
      const tailNew=mk(30,5000,42,'b'.repeat(24),'05');
      const binding='c'.repeat(24);
      window.phase=0;
      window.olderCalls=0;
      window.sawZeroRows=false;
      window.blackoutObserver=new MutationObserver(()=>{
        if(document.querySelectorAll('.conversation-event').length===0)window.sawZeroRows=true;
      });
      window.blackoutObserver.observe(document.querySelector('.conversation-events'),{childList:true});
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        if(options.before===tailInit[0].cursor_before){
          return {mode:'cursor',provider:'claude',binding_id:binding,events:olderInit,
            before:olderInit[0].cursor_before,after:olderInit.at(-1).cursor_after,has_older:false};
        }
        if(options.after===tailInit.at(-1).cursor_after){
          throw Object.assign(new Error('changed'),{code:'history_changed'});
        }
        if(options.before===tailNew[0].cursor_before){
          window.olderCalls++;
          return {mode:'cursor',provider:'claude',binding_id:binding,events:olderNew,
            before:olderNew[0].cursor_before,after:olderNew.at(-1).cursor_after,has_older:false};
        }
        if(window.phase===0){
          window.phase=1;
          return {mode:'cursor',provider:'claude',binding_id:binding,events:tailInit,
            before:tailInit[0].cursor_before,after:tailInit.at(-1).cursor_after,has_older:true};
        }
        return {mode:'cursor',provider:'claude',binding_id:binding,events:tailNew,
          before:tailNew[0].cursor_before,after:tailNew.at(-1).cursor_after,has_older:true};
      };
      conversationView.open();""")
    wait("document.querySelectorAll('.conversation-event').length===30")
    js("document.querySelector('.conversation-older').click()")
    wait("document.querySelectorAll('.conversation-event').length===60")
    js("""window.readScroll=document.querySelector('.conversation-scroll');
      window.keptOlder=document.querySelector('[data-event-id="1100:0:0"]');
      readScroll.scrollTop=keptOlder.offsetTop-24;
      readScroll.dispatchEvent(new Event('scroll'));
      window.beforeTop=readScroll.scrollTop;
      window.sawZeroRows=false;
      conversationView.refresh();""")
    wait("window.olderCalls===1 && window.keptOlder.dataset.eventId==='1142:0:0'")
    assert js("window.sawZeroRows") is False
    assert js("document.contains(window.keptOlder)") is True
    assert js("document.querySelectorAll('.conversation-event').length") == 60
    assert abs(js("readScroll.scrollTop - window.beforeTop")) <= 1
    js("window.blackoutObserver.disconnect()")
