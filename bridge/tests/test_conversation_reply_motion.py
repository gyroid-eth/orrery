"""Recorded reply arrivals and clipboard feedback in the real Reader."""
import json

import pytest

from test_conversation_review_regressions import cockpit
from test_reader_live_text import MORE, SEED, frame, open_fixture, write_frame


WORD = '.conversation-reply-word'
REPLY = 'The chart has **clear axis labels** now. Open [the notes](https://example.com) or run `render`. The vector export remains sharp at small sizes.'
CODE = 'render --format svg'


def dom_row(id):
    return f"document.querySelector('[data-event-id={id}]')"


def prepare(cockpit, mode='cursor'):
    js, wait, client, *_ = cockpit
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'no-preference'}])
    open_fixture(cockpit, 'codex', 'openai', mode, count=1)
    js(f"""conversationView.close();
      window.replyMode={json.dumps(mode)};
      window.tailRows=[{{id:'initial',kind:'text',role:'assistant',text:'Older recorded answer.',ts:new Date().toISOString()}}];
      window.replyPage=[];
      window.earlierPage=[];
      window.failRead=false;
      window.makeReply=(id,text,ts=new Date().toISOString())=>({{id,kind:'text',role:'assistant',text,ts}});
      OrreryConversationSource.Source.prototype.read=async(name,options)=>{{
        if(failRead)throw Error('Fixture connection lost');
        const events=options.before?earlierPage:options.after?
          replyMode==='cursor'?replyPage:tailRows.concat(replyPage):tailRows;
        return {{mode:replyMode,events,before:'first',after:'last',has_older:!options.before}};
      }};
      conversationView.open();
      window.startedAnimations=[];
      const animate=Element.prototype.animate;
      Element.prototype.animate=function(...args){{
        const effect=animate.apply(this,args);
        if(this.matches('{WORD}')){{effect.orreryStarted=document.timeline.currentTime;startedAnimations.push(effect);}}
        return effect;
      }};
    """)
    wait(f"Boolean({dom_row('initial')})")
    return js, wait, client


@pytest.mark.parametrize('mode', ['cursor', 'snapshot', 'fresh_tail'])
def test_entire_reply_animates_in_order_with_inline_markdown(cockpit, mode):
    js, wait, _ = prepare(cockpit, mode)
    assert js(f"{dom_row('initial')}.querySelector('{WORD}')===null")
    js(f"""replyPage=[makeReply('stale','An old answer','2020-01-01T00:00:00Z'),
      {{...makeReply('update','A thought update'),variant:'update'}},
      makeReply('answer',{json.dumps(REPLY)}),
      {{...makeReply('user','A user message'),role:'user'}}];
      conversationView.refresh()""")
    wait(f"Boolean({dom_row('answer')})")
    cues = js(f"[...{dom_row('answer')}.querySelectorAll('{WORD}')].map(node=>node.textContent)")
    assert cues == 'The chart has clear axis labels now. Open the notes or run render . The vector export remains sharp at small sizes.'.split()
    wait(f"startedAnimations.length==={len(cues)}")
    assert js("startedAnimations.map(a=>a.effect.target.textContent)") == cues
    # The line above is the reading order. A slow frame may start up to 8 words
    # together, so the gap between two words is not fixed.
    frames = js("startedAnimations.map(a=>a.orreryStarted)")
    assert max(frames.count(frame) for frame in frames) <= 8
    assert js("startedAnimations.every(a=>a.effect.getTiming().duration===430)")
    assert js("startedAnimations[0].effect.getKeyframes()[0].transform") == 'translateY(6px)'
    assert js(f"{dom_row('answer')}.querySelector('strong').textContent") == 'clear axis labels'
    assert js(f"{dom_row('answer')}.querySelector('a').textContent") == 'the notes'
    assert js(f"{dom_row('answer')}.querySelector('code').textContent") == 'render'
    assert js(f"{dom_row('answer')}.querySelector('.conversation-text').textContent.endsWith('The vector export remains sharp at small sizes.')")
    assert js(f"[{dom_row('stale')},{dom_row('update')},{dom_row('user')}].every(row=>!row.querySelector('{WORD}'))")
    js('conversationView.refresh()')
    assert js('startedAnimations.length') == len(cues)


def test_long_reply_starts_at_top_and_reads_wrapped_table_across_columns(cockpit):
    js, wait, _ = prepare(cockpit)
    paragraph = 'First paragraph extends through several lines of the Reader. ' * 8
    other = 'The next paragraph starts after the first one has finished. ' * 5
    body = (paragraph + '\n\n' + other +
            '\n\n- ListItemFirst checks the source.\n- ListItemSecond checks the export.'
            '\n\n| LeftHead | RightHead |\n| --- | --- |\n'
            '| LeftFirst LeftSecond LeftThird LeftLast | RightFirst RightSecond RightThird RightLast |')
    js("""
      const css=document.createElement('style');
      css.textContent='.conversation-scroll{max-height:280px}.conversation-table table{min-width:0;width:30ch;table-layout:fixed}.conversation-table td{vertical-align:top}';
      document.head.append(css);
      window.firstReveal=null;
      const base=Element.prototype.animate;
      Element.prototype.animate=function(...args){
        if(this.matches('.conversation-reply-word')&&!firstReveal){
          const scroll=this.closest('.conversation-scroll').getBoundingClientRect(), box=this.getBoundingClientRect();
          firstReveal={word:this.textContent,inView:box.bottom>scroll.top&&box.top<scroll.bottom,
            laterOpacity:getComputedStyle(this.closest('.conversation-text').querySelector('table .conversation-reply-word')).opacity};
        }
        return base.apply(this,args);
      };
    """)
    js(f"replyPage=[makeReply('long',{json.dumps(body)})];conversationView.refresh()")
    wait("Boolean(firstReveal)")
    assert js('firstReveal') == dict(word='First', inView=True, laterOpacity='0')
    wait("startedAnimations.some(a=>a.effect.target.textContent==='RightLast')")
    words = js("startedAnimations.map(a=>a.effect.target.textContent)")
    assert words.index('First') < words.index('The') < words.index('ListItemFirst') < words.index('ListItemSecond') < words.index('LeftHead')
    assert words.index('LeftFirst') < words.index('RightFirst') < words.index('LeftLast') < words.index('RightLast')


def test_recorded_reply_catches_up_after_slow_frames_with_a_bounded_batch(cockpit):
    js, wait, _ = prepare(cockpit)
    words = [f'word{i}' for i in range(83)]
    js("""
      const requestFrame=window.requestAnimationFrame;
      window.revealFrame=null;
      window.requestAnimationFrame=callback=>{
        if(callback.name!=='revealNext')return requestFrame(callback);
        revealFrame=callback;return -1;
      };
      window.stepReveal=now=>{
        const start=startedAnimations.length,callback=revealFrame;
        revealFrame=null;callback(now);
        return startedAnimations.length-start;
      };
    """)
    js(f"replyPage=[makeReply('low-fps',{json.dumps(' '.join(words))})];conversationView.refresh()")
    wait("Boolean(revealFrame)")
    assert js("[1000,1080,1160,2000,2010].map(stepReveal)") == [1, 8, 8, 8, 2]
    assert js("""
      for(let time=2090;revealFrame&&time<4000;time+=80)stepReveal(time);
      startedAnimations.map(animation=>animation.effect.target.textContent)
    """) == words


@pytest.mark.parametrize('program,provider,mode', [
    ('claude-code','claude','cursor'), ('dsh','dsh','cursor'), ('hermes','hermes','snapshot'),
    ('antigravity','antigravity','cursor'),
])
def test_ordered_reply_uses_the_shared_reader_for_each_transcript(cockpit, program, provider, mode):
    js, wait, _ = prepare(cockpit, mode)
    js(f"""conversationView.close();
      currentAgents[0].program={json.dumps(program)};
      const read=OrreryConversationSource.Source.prototype.read;
      OrreryConversationSource.Source.prototype.read=async function(...args){{
        return {{...(await read.apply(this,args)),provider:{json.dumps(provider)}}};
      }};
      conversationView.open();""")
    wait(f"Boolean({dom_row('initial')})")
    reply = 'First word.\n\nNext paragraph.'
    js(f"replyPage=[makeReply('provider-reply',{json.dumps(reply)})];conversationView.refresh()")
    wait('startedAnimations.length===4')
    assert js("startedAnimations.map(a=>a.effect.target.textContent)")==['First','word.','Next','paragraph.']


def test_older_pages_reconnect_and_reader_visibility_do_not_replay_replies(cockpit):
    js, wait, client = prepare(cockpit)
    js("earlierPage=[makeReply('earlier','Earlier recorded message')];document.querySelector('.conversation-older').click()")
    wait(f"Boolean({dom_row('earlier')})")
    js("""document.dispatchEvent(new Event('oc:reader-connection'));
      replyPage=[makeReply('reconnect','Reply while disconnected')];conversationView.refresh()""")
    wait(f"Boolean({dom_row('reconnect')})")
    js("""Object.defineProperty(document,'hidden',{configurable:true,value:true});
      document.dispatchEvent(new Event('visibilitychange'));
      replyPage=[makeReply('hidden','Reply while hidden')];conversationView.refresh()""")
    wait(f"Boolean({dom_row('hidden')})")
    js("""delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));
      replyPage=[makeReply('return','Reply from before restoring the tab')];conversationView.refresh()""")
    wait(f"Boolean({dom_row('return')})")
    assert js('startedAnimations.length') == 0
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'reduce'}])
    js("replyPage=[makeReply('reduced','Reply with reduced motion')];conversationView.refresh()")
    wait(f"Boolean({dom_row('reduced')})")
    assert js(f"{dom_row('reduced')}.querySelector('{WORD}')===null")
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'no-preference'}])
    js("replyPage=[makeReply('next','A freshly delivered reply')];conversationView.refresh()")
    wait(f"Boolean({dom_row('next')})")
    wait('startedAnimations.length > 0')
    js("""Object.defineProperty(document,'hidden',{configurable:true,value:true});
      document.dispatchEvent(new Event('visibilitychange'))""")
    assert js("startedAnimations.every(effect=>effect.playState==='idle')")


def test_snapshot_without_a_known_tail_does_not_animate_a_reloaded_window(cockpit):
    js, wait, _ = prepare(cockpit, 'snapshot')
    js("tailRows=[];replyPage=[makeReply('replacement','Refreshed snapshot')];conversationView.refresh()")
    wait(f"Boolean({dom_row('replacement')})")
    assert js('startedAnimations.length') == 0
    js("replyPage.push(makeReply('new','Genuinely new reply'));conversationView.refresh()")
    wait(f"Boolean({dom_row('new')})")
    wait('startedAnimations.length === 3')


def test_new_reply_below_the_reading_position_stays_static(cockpit):
    js, wait, _ = prepare(cockpit)
    js("""earlierPage=Array.from({length:36},(_,i)=>makeReply('older-'+i,'Previously recorded reply '+i));
      document.querySelector('.conversation-older').click()""")
    wait(f"Boolean({dom_row('older-35')})")
    js("""window.readingScroll=document.querySelector('.conversation-scroll');
      readingScroll.scrollTop=0;
      replyPage=[makeReply('below','A freshly arrived reply below the viewport')];
      conversationView.refresh()""")
    wait(f"Boolean({dom_row('below')})")
    assert js('startedAnimations.length') == 0
    assert js('readingScroll.scrollTop') == 0


@pytest.mark.parametrize('live_visible', [False, True])
def test_recent_confirmation_of_live_text_skips_second_reveal(cockpit, live_visible):
    js, wait, *_ = cockpit
    open_fixture(cockpit, 'codex', 'openai', 'cursor', count=1)
    write_frame(js, frame('codex', SEED), snapshot=True)
    write_frame(js, frame('codex', MORE))
    assert js("Boolean(document.querySelector('.conversation-live'))")
    wait("""[...document.querySelectorAll('.conversation-stream-word')].every(word=>
      word.getAnimations().every(animation=>!animation.pending&&animation.currentTime>=animation.effect.getTiming().delay))""")
    if not live_visible:
        js('readerActivity.disconnected()')
        assert js("!document.querySelector('.conversation-live')")
    js(f"""recorded={{id:'confirmed',kind:'text',role:'assistant',text:{json.dumps(MORE)},ts:new Date().toISOString()}};
       conversationView.refresh()""")
    wait(f"Boolean({dom_row('confirmed')})")
    assert js(f"{dom_row('confirmed')}.querySelector('{WORD}')===null")


def test_confirmation_replays_only_terminal_words_that_had_not_started(cockpit):
    js, wait, *_ = cockpit
    open_fixture(cockpit, 'codex', 'openai', 'cursor', count=1)
    js("""const normalAnimation=Element.prototype.animate;
      Element.prototype.animate=function(...args){
        const effect=normalAnimation.apply(this,args);
        if(this.matches('.conversation-stream-word'))effect.updatePlaybackRate(.01);
        return effect;
      };""")
    write_frame(js, frame('codex', SEED), snapshot=True)
    write_frame(js, frame('codex', MORE))
    js("""const pending=[...document.querySelectorAll('.conversation-stream-word')];
      for(const word of pending.slice(1)){
        const slide=word.getAnimations()[0];
        if(slide)slide.currentTime=0;
      }
      pending[0].getAnimations()[0]?.finish();""")
    js(f"""recorded={{id:'unseen-tail',kind:'text',role:'assistant',text:{json.dumps(MORE)},ts:new Date().toISOString()}};
      conversationView.refresh();""")
    wait(f"Boolean({dom_row('unseen-tail')})")
    assert js(f"[...{dom_row('unseen-tail')}.querySelectorAll('{WORD}')].map(node=>node.textContent)") == MORE.split()[1:]


@pytest.mark.parametrize('mode', ['cursor', 'snapshot', 'fresh_tail'])
def test_finished_record_reveals_unseen_suffix_after_the_terminal_row_disappears(cockpit, mode):
    js, wait, *_ = cockpit
    open_fixture(cockpit, 'claude-code', 'anthropic', mode, count=1)
    write_frame(js, frame('claude-code', SEED), snapshot=True)
    write_frame(js, frame('claude-code', MORE))
    assert js("Boolean(document.querySelector('.conversation-live'))")
    wait("""[...document.querySelectorAll('.conversation-stream-word')].every(word=>
      word.getAnimations().every(animation=>!animation.pending&&animation.currentTime>=animation.effect.getTiming().delay))""")
    # The native ready screen removes the public live candidate before a
    # later History poll supplies the complete, wrapped authoritative record.
    js("readerActivity.disconnected();window.oldRow=document.querySelector('[data-event-id=history-0]')")
    assert not js("document.querySelector('.conversation-live')!==null")
    js("""window.oldRowRemovals=0;
      new MutationObserver(records=>{for(const m of records)if([...m.removedNodes].includes(oldRow))oldRowRemovals++;})
        .observe(oldRow.parentElement,{childList:true});
    """)
    copy = MORE + '\n\nUse a vector export for the next report.'
    js(f"""recorded={{id:'confirmed',kind:'text',role:'assistant',text:{json.dumps(copy)},ts:new Date().toISOString()}};
      conversationView.refresh()""")
    wait(f"Boolean({dom_row('confirmed')})")
    assert js("oldRowRemovals") == 0
    assert js(f"[...{dom_row('confirmed')}.querySelectorAll('{WORD}')].map(word=>word.textContent)") == (
        'Use a vector export for the next report.'.split())


def test_all_new_short_replies_in_a_single_poll_are_eligible(cockpit):
    js, wait, _ = prepare(cockpit)
    js("""replyPage=Array.from({length:5},(_,i)=>makeReply('batch-'+i,'A short reply '+i));
      conversationView.refresh()""")
    wait(f"Boolean({dom_row('batch-4')})")
    wait("startedAnimations.length === 20")
    assert js("startedAnimations.filter((a,i)=>i%4===3).map(a=>a.effect.target.textContent)") == list('01234')


@pytest.mark.parametrize('mode', ['snapshot', 'fresh_tail'])
def test_sliding_snapshot_keeps_the_selected_text_node_and_its_position(cockpit, mode):
    js, wait, _ = prepare(cockpit, mode)
    js("""tailRows=Array.from({length:32},(_,i)=>makeReply('row-'+i,'Recorded passage '+i));
      conversationView.refresh()""")
    wait("!!document.querySelector('[data-event-id=row-31]')")
    js("""window.selectedRow=document.querySelector('[data-event-id=row-10]');
      const scroll=document.querySelector('.conversation-scroll');scroll.dispatchEvent(new WheelEvent('wheel'));
      selectedRow.scrollIntoView({block:'center'});scroll.dispatchEvent(new Event('scroll'));
      const range=document.createRange();range.selectNodeContents(selectedRow.querySelector('.conversation-text'));
      getSelection().removeAllRanges();getSelection().addRange(range);
      window.selectedNode=getSelection().anchorNode;window.selectedTop=selectedRow.getBoundingClientRect().top;
      tailRows.shift();replyPage=[makeReply('later','A new recorded reply.')];conversationView.refresh();
    """)
    wait("!!document.querySelector('[data-event-id=later]')")
    assert js("selectedRow.isConnected&&getSelection().anchorNode===selectedNode")
    assert js("getSelection().toString()") == 'Recorded passage 10'
    assert abs(js("selectedRow.getBoundingClientRect().top-selectedTop")) < 2


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_demo_projects_recorded_words_and_clipboard_feedback_before_motion(cockpit):
    js, wait, _ = prepare(cockpit)
    wait("document.documentElement.dataset.demo==='on'")
    js("""(()=>{window.maskedFrames=[];
      const animate=Element.prototype.animate;
      Element.prototype.animate=function(...args){
        if(this.className==='conversation-reply-word'){
          maskedFrames.push({word:this.textContent,body:this.closest('.conversation-text')?.textContent});
        }
        return animate.apply(this,args);
      };})()
    """)
    copy = 'Review by Fixture Person at https://example.test/private. See /fixture/private/report.md for the chart.'
    fenced = copy+'\n\n```sh\ncheck /fixture/private/report.md\n```'
    js(f"""replyPage=[makeReply('masked',{json.dumps(fenced)})];
       conversationView.refresh()""")
    wait(f"Boolean({dom_row('masked')})")
    wait("maskedFrames.some(frame=>frame.word.includes('*'))")
    values=js("maskedFrames")
    assert values and any('*' in frame['word'] for frame in values)
    assert all(not any(secret in frame['body'] for secret in ('Fixture Person','example.test','/fixture/')) for frame in values)
    assert '[path]' in values[0]['body'] and '[URL]' in values[0]['body']
    js(f"""window.safeCopy={dom_row('masked')}.querySelector('.conversation-code-copy');
      Object.defineProperty(navigator,'clipboard',{{configurable:true,value:{{writeText:async value=>window.copyValue=value}}}});
      safeCopy.click();
    """)
    wait("safeCopy.parentElement.dataset.result==='copied'")
    assert js("copyValue") == 'check /fixture/private/report.md\n'
    assert js("safeCopy.parentElement.getAnimations({subtree:true}).length") == 4


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_demo_applies_complete_and_partial_masks_before_terminal_words(cockpit):
    js, wait, *_ = cockpit
    open_fixture(cockpit, 'codex', 'openai', 'cursor', count=1)
    wait("document.documentElement.dataset.demo==='on'")
    js("""window.liveCues=[];
      const animate=Element.prototype.animate;
      Element.prototype.animate=function(...args){
        if(this.className==='conversation-stream-word')liveCues.push(this.textContent);
        return animate.apply(this,args);
      };
    """)
    seed = 'Review the chart with Fixt'
    partial = seed + 'ure Per'
    complete = partial + 'son in /fixture/private/chart.md'
    write_frame(js, frame('codex', seed), snapshot=True)
    write_frame(js, frame('codex', partial))
    assert js("document.querySelector('.conversation-live').textContent.includes('***********')")
    write_frame(js, frame('codex', complete))
    assert js("document.querySelector('.conversation-live .conversation-text').textContent") == (
        'Review the chart with ************** in [path]')
    cues = js("liveCues")
    assert cues and all(not any(token in cue for token in ('Fixt','Per','/fixture/')) for cue in cues)
    js("""const body=document.querySelector('.conversation-live .conversation-text'),range=document.createRange();
       range.selectNodeContents(body);getSelection().removeAllRanges();getSelection().addRange(range);
       window.visibleSelection=getSelection().toString();
       const event=new ClipboardEvent('copy',{clipboardData:new DataTransfer(),cancelable:true,bubbles:true});
       body.dispatchEvent(event);window.liveCopy=event.clipboardData.getData('text/plain');
    """)
    assert js("liveCopy") == complete, js("visibleSelection")


def test_clipboard_feedback_follows_success_failure_and_reduced_motion(cockpit):
    js, wait, client = prepare(cockpit)
    fenced = f'Check the chart.\n\n```sh\n{CODE}\n```'
    js(f"replyPage=[makeReply('code',{json.dumps(fenced)})];conversationView.refresh()")
    wait(f"Boolean({dom_row('code')})")
    js(f"""window.copyButton={dom_row('code')}.querySelector('.conversation-code-copy');
      window.copyWrap=copyButton.parentElement;
      window.copyMotion=()=>copyWrap.querySelector('.conversation-code-copy-face').getAnimations({{subtree:true}});
      Object.defineProperty(navigator,'clipboard',{{configurable:true,value:{{writeText:text=>{{
        window.copiedCode=text;return new Promise(resolve=>window.completeCopy=resolve);
      }}}}}});
      copyButton.focus();copyButton.click();
    """)
    assert js('copiedCode') == CODE+'\n'
    assert js("copyWrap.dataset.result") == ''
    js('completeCopy()')
    wait("copyWrap.dataset.result==='copied'")
    assert js("copyMotion().map(a=>a.effect.getTiming().duration)") == [580] * 4
    assert js("copyWrap.querySelector('[role=status]').textContent") == 'Copied'
    assert js("document.activeElement===copyButton")
    wait("copyWrap.dataset.result===''")
    assert js("copyMotion().length") == 4
    js("Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw Error('Denied')}}});copyButton.click()")
    wait("copyWrap.dataset.result==='failed'")
    assert js("copyMotion().length") == 0
    assert js("copyWrap.querySelector('[role=status]').textContent") == 'Copy unavailable'
    wait("copyWrap.dataset.result===''")
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'reduce'}])
    js("Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{}}});copyButton.click()")
    wait("copyWrap.dataset.result==='copied'")
    assert js("copyMotion().length") == 0


def test_split_reader_animates_only_focused_pane_and_skips_unfocused_panes(cockpit):
    js, wait, client, *_ = cockpit
    client.call('Emulation.setEmulatedMedia', features=[{'name':'prefers-reduced-motion','value':'no-preference'}])
    open_fixture(cockpit, 'codex', 'openai', 'cursor', count=1)
    js("""(() => {
      const baseAgent = currentAgents[0];
      const second = { ...baseAgent, name: 'BetaSplit', history_session_id: 'sess-beta' };
      currentAgents = [baseAgent, second];
      window.splitPair = [baseAgent.name, second.name];
      window.splitPages = {
        [baseAgent.name]: [{id:'a-init',kind:'text',role:'assistant',text:'Initial focused.',ts:new Date().toISOString()}],
        [second.name]: [{id:'b-init',kind:'text',role:'assistant',text:'Initial unfocused.',ts:new Date().toISOString()}],
      };
      window.splitNext = { [baseAgent.name]: [], [second.name]: [] };
      OrreryConversationSource.Source.prototype.read = async (name, options) => ({
        agent: name, provider: 'codex', mode: 'cursor',
        events: options.after ? (splitNext[name] || []) : (splitPages[name] || []),
        before: 'f:0', after: options.after ? 'f:2' : 'f:1', has_older: false,
      });
      createPane(second.name, { paneId: '%2', windowId: '@2', windowName: second.name, title: second.name, active: true, width: 80, height: 24 });
      replaceSplitSessions(splitPair);
      splitVisible = true;
      focusedSplitSession = splitPair[0];
      renderStage();
      // Open Reader on both split cells if not already open
      document.querySelectorAll('.split-cell .split-history-toggle').forEach(btn => {
        if (btn.getAttribute('aria-expanded') !== 'true') btn.click();
      });
      focusSplitSession(splitPair[0]);
      return true;
    })()""")
    wait("document.querySelectorAll('.split-cell .conversation-panel:not([hidden])').length===2")
    wait("Boolean(document.querySelector('[data-event-id=\"b-init\"]'))")
    js("""(() => {
      window.splitAnimsByCell = {};
      const base = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        const eff = base.apply(this, args);
        if (this.matches('.conversation-reply-word')) {
          const cell = this.closest('.split-cell');
          const key = cell?.dataset?.session || 'unknown';
          (window.splitAnimsByCell[key] ||= []).push(this.textContent);
        }
        return eff;
      };
      const ts = new Date().toISOString();
      splitNext[splitPair[0]] = [{id:'a-new',kind:'text',role:'assistant',text:'Focused pane reveals words.',ts}];
      splitNext[splitPair[1]] = [{id:'b-new',kind:'text',role:'assistant',text:'Unfocused pane renders immediately.',ts}];
      // Trigger both panes to poll newer via visibilitychange + refresh
      conversationView.refresh();
      document.dispatchEvent(new Event('visibilitychange'));
      return true;
    })()""")
    wait("Boolean(document.querySelector('[data-event-id=\"a-new\"]'))&&Boolean(document.querySelector('[data-event-id=\"b-new\"]'))")
    wait("(window.splitAnimsByCell[splitPair[0]]||[]).length>=4")
    res = js("""(() => ({
      focusedWords: document.querySelectorAll('[data-event-id="a-new"] .conversation-reply-word').length,
      focusedAnims: (window.splitAnimsByCell[splitPair[0]] || []).length,
      unfocusedWords: document.querySelectorAll('[data-event-id="b-new"] .conversation-reply-word').length,
      unfocusedAnims: (window.splitAnimsByCell[splitPair[1]] || []).length,
      unfocusedText: document.querySelector('[data-event-id="b-new"] .conversation-text')?.textContent || '',
    }))()""")
    assert res['focusedWords'] == 4 and res['focusedAnims'] == 4, res
    assert res['unfocusedWords'] == 0 and res['unfocusedAnims'] == 0, res
    assert res['unfocusedText'] == 'Unfocused pane renders immediately.', res


def test_reader_full_pauses_covered_termhost_without_resize_and_shows_latest_output_on_reveal(cockpit):
    js, wait, *_ = cockpit
    js("localStorage.setItem('oc-term-default-view','reader-full')")
    open_fixture(cockpit, 'codex', 'openai', 'cursor', count=1)
    js("""(() => {
      const p = panes.get(activeId);
      window.__resizeSent = 0;
      const origSend = send;
      send = payload => { if (payload && payload.type === 'resize') window.__resizeSent++; return origSend(payload); };
      window.__boxBefore = { w: p.host.clientWidth, h: p.host.clientHeight };
      return true;
    })()""")
    covered = js("""(() => {
      const p = panes.get(activeId);
      const cs = getComputedStyle(p.host);
      return {
        visibility: cs.visibility,
        renderPaused: Boolean(p._renderPaused),
        cursorBlink: p.term.options.cursorBlink,
        w: p.host.clientWidth,
        h: p.host.clientHeight,
      };
    })()""")
    assert covered['visibility'] == 'hidden', covered
    assert covered['renderPaused'] is True, covered
    assert covered['cursorBlink'] is False, covered
    assert covered['w'] > 0 and covered['h'] > 0, covered

    # Stream multiple chunks while fully covered by Reader: buffer updates, DOM repaint stays paused
    js("""(() => {
      const p = panes.get(activeId);
      for (let i = 1; i <= 5; i++) {
        writePaneOutput(p, { data: 'BACKGROUND_LINE_' + i + '\\r\\n' });
      }
      return true;
    })()""")
    wait("""(() => {
      const p = panes.get(activeId);
      const buf = p.term.buffer.active;
      let text = '';
      for (let i = 0; i < buf.length; i++) text += (buf.getLine(i)?.translateToString(true) || '') + '\\n';
      return text.includes('BACKGROUND_LINE_5');
    })()""")
    while_covered = js("""(() => {
      const p = panes.get(activeId);
      const rowsText = [...p.host.querySelectorAll('.xterm-rows > div')].map(d => d.textContent).join('\\n');
      return {
        resizeSent: window.__resizeSent,
        domHasLine5WhileCovered: rowsText.includes('BACKGROUND_LINE_5'),
        needsFullRefresh: Boolean(p._renderNeedsFullRefresh),
      };
    })()""")
    assert while_covered == {
        'resizeSent': 0,
        'domHasLine5WhileCovered': False,
        'needsFullRefresh': True,
    }, while_covered

    # Switch back to Terminal: no resize, latest line immediately visible in buffer & DOM
    js("conversationView.close()")
    wait("""(() => {
      const p = panes.get(activeId);
      const rowsText = [...p.host.querySelectorAll('.xterm-rows > div')].map(d => d.textContent).join('\\n');
      return rowsText.includes('BACKGROUND_LINE_5');
    })()""")
    after = js("""(() => {
      const p = panes.get(activeId);
      const cs = getComputedStyle(p.host);
      const rowsText = [...p.host.querySelectorAll('.xterm-rows > div')].map(d => d.textContent).join('\\n');
      return {
        visibility: cs.visibility,
        renderPaused: Boolean(p._renderPaused),
        cursorBlink: p.term.options.cursorBlink,
        w: p.host.clientWidth,
        h: p.host.clientHeight,
        resizeSent: window.__resizeSent,
        sameBox: p.host.clientWidth === window.__boxBefore.w && p.host.clientHeight === window.__boxBefore.h,
        hasLatestRow: rowsText.includes('BACKGROUND_LINE_5'),
      };
    })()""")
    assert after == {
        'visibility': 'visible',
        'renderPaused': False,
        'cursorBlink': True,
        'w': covered['w'],
        'h': covered['h'],
        'resizeSent': 0,
        'sameBox': True,
        'hasLatestRow': True,
    }, after


def test_word_transform_preserves_exact_line_wrapping_across_widths(cockpit):
    js, wait, _ = prepare(cockpit)
    mixed_reply = (
        "日本語の説明文と English words が混在する返信です。"
        "長いURL https://example.com/very/long/path/with/many/segments/alpha/beta/gamma/delta/epsilon/zeta/eta/theta?mode=split&check=wrap "
        "の後ろにも日本語の続きと `inline_code_token` および trailing English text を入れて折り返しを比較します。"
    )
    js("""(() => {
      window.sawAnimatingInlineBlock = false;
      const origAnimate = Element.prototype.animate;
      Element.prototype.animate = function(...args) {
        if (this.matches('.conversation-reply-word') && this.hasAttribute('data-reply-animating')) {
          if (getComputedStyle(this).display === 'inline-block') window.sawAnimatingInlineBlock = true;
        }
        return origAnimate.apply(this, args);
      };
      window.visualLines = el => {
        const lines = [];
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        const range = document.createRange();
        let curTop = null, curText = '';
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          const text = node.data;
          for (let i = 0; i < text.length; i++) {
            const ch = text[i];
            if (ch === '\\n') {
              lines.push(curText); curText = ''; curTop = null; continue;
            }
            range.setStart(node, i); range.setEnd(node, i + 1);
            const rect = range.getClientRects()[0];
            if (!rect || (!rect.width && !rect.height)) continue;
            if (curTop === null) { curTop = rect.top; curText = ch; }
            else if (Math.abs(rect.top - curTop) > 4) { lines.push(curText); curText = ch; curTop = rect.top; }
            else { curText += ch; }
          }
        }
        if (curText) lines.push(curText);
        return lines;
      };
      return true;
    })()""")
    # Render baseline (initial history -> un-animated pure inline text) and animated reply with identical text
    js(f"""(() => {{
      replyPage = [
        makeReply('wrap-base', {json.dumps(mixed_reply)}, '2020-01-01T00:00:00Z'),
      ];
      conversationView.refresh();
      return true;
    }})()""")
    wait(f"Boolean({dom_row('wrap-base')})")
    js(f"""(() => {{
      replyPage = [
        makeReply('wrap-base', {json.dumps(mixed_reply)}, '2020-01-01T00:00:00Z'),
        makeReply('wrap-anim', {json.dumps(mixed_reply)}),
      ];
      conversationView.refresh();
      return true;
    }})()""")
    wait(f"Boolean({dom_row('wrap-anim')})")
    wait(f"startedAnimations.length > 0 && {dom_row('wrap-anim')}.querySelectorAll('.conversation-reply-word').length > 0")
    # Wait until every reveal animation finishes and data-reply-animating is cleared
    wait(f"""(() => {{
      const row = {dom_row('wrap-anim')};
      if (!row) return false;
      const words = [...row.querySelectorAll('.conversation-reply-word')];
      return words.length > 0
        && !row.querySelector('[data-reply-queued]')
        && !row.querySelector('[data-reply-animating]')
        && words.every(w => w.getAnimations().length === 0);
    }})()""")
    assert js("window.sawAnimatingInlineBlock") is True
    assert js("startedAnimations[0].effect.getKeyframes()[0].transform") == 'translateY(6px)'

    for width in (330, 600, 1000):
        res = js(f"""(() => {{
          const panel = document.querySelector('.conversation-panel');
          panel.style.width = '{width}px';
          panel.style.maxWidth = '{width}px';
          const baseEl = {dom_row('wrap-base')}.querySelector('.conversation-text');
          const animEl = {dom_row('wrap-anim')}.querySelector('.conversation-text');
          const norm = lines => lines.map(line => line.trimEnd());
          const baseLines = norm(window.visualLines(baseEl));
          const animLines = norm(window.visualLines(animEl));
          // Also check what permanent inline-block would produce at this width
          const words = [...animEl.querySelectorAll('.conversation-reply-word')];
          words.forEach(w => {{ w.style.display = 'inline-block'; }});
          const permInlineBlockLines = norm(window.visualLines(animEl));
          words.forEach(w => {{ w.style.display = ''; }});
          const restoredLines = norm(window.visualLines(animEl));
          return {{
            width: {width},
            remainingAnimating: animEl.querySelectorAll('[data-reply-animating]').length,
            baseLines,
            animLines,
            permInlineBlockDiffers: JSON.stringify(permInlineBlockLines) !== JSON.stringify(baseLines),
            restoredLines,
          }};
        }})()""")
        assert res['remainingAnimating'] == 0, res
        assert len(res['baseLines']) >= 1, res
        assert res['animLines'] == res['baseLines'], (
            f"Line wrap mismatch at {width}px:\nbase={res['baseLines']}\nanim={res['animLines']}"
        )
        assert res['restoredLines'] == res['baseLines'], res
        if width == 330:
            # Verify our fixture actually exercises a case where permanent inline-block would break wrapping
            assert res['permInlineBlockDiffers'] is True, res
