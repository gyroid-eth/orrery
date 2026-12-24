"""In Converse that follows the pane, words go out while any agent's reply is read aloud."""
import pytest

from test_voice_follow import run

# Three replies wait while the person talks. The page starts to read at the
# same moment as the new words are recognized.
BUSY = """
  answers={QuietCurie:['First.','Second.','Third.']};
  say();quiet();recognize('Go').forEach(emit);
  emit({generation:generation(),hearing:1});await settle();
  assert.deepEqual([sent.length,spoken()],[1,[]]);
  const speak=async name=>{
    answers={};front=name;say();quiet();
    const events=recognize('New words');
    events.forEach(emit);emit({generation:generation(),hearing:null});tick();await settle();
  };
"""


@pytest.mark.parametrize("name", ["SunnyEuler", "QuietCurie"])
def test_words_do_not_wait_for_replies_being_read(name):
    run("send", BUSY + """
      await speak('%s');
      assert.equal(spoken().length,1);
      assert.deepEqual(who().slice(1),[['%s','New words']]);
      // The replies are still read to the end, and nothing is sent twice.
      for(let i=0;i<4;i++){finish();tick();await settle(5);}
      assert.deepEqual([spoken().length,sent.length],[3,2]);
    """ % (name, name))


@pytest.mark.parametrize("front", ["true", "false"])
def test_a_refusal_during_work_is_tried_again_before_the_work_ends(front):
    run("refused", """
      agents.SunnyEuler.act_state='work';
      const tries=[];
      global.sendPreparedPrompt=async([record],text,a,b,c,d,e,steer)=>{
        tries.push([record.name,steer?'steer':'queue']);
        return [tries.length<2?{status:'refused',reason:'editor-not-ready'}:{status:'accepted'}];
      };
      front='SunnyEuler';say();quiet();const events=recognize('New words');
      if(!%s)front='QuietCurie';
      quiet(1);events.forEach(emit);await settle();
      for(let i=0;i<5;i++){now+=1000;await settle(10);}
      assert.deepEqual(tries.map(x=>x[0]),['SunnyEuler','SunnyEuler']);
      assert.deepEqual(tries[1],['SunnyEuler','queue']);
    """ % front)


@pytest.mark.parametrize("front", ["true", "false"])
@pytest.mark.parametrize("reason", ["steer-unavailable", "steer-state-changed"])
def test_busy_hermes_waits_for_idle_before_one_normal_send(front, reason):
    run("refused", """
      Object.assign(agents.SunnyEuler,{program:'hermes',act_state:'work'});
      global.composerVocabulary=name=>({program:agents[name].program});
      STEER_PROGRAMS.add('hermes');
      const normal=[];
      let attempts=0;
      global.sendPreparedPrompt=async([record],text,a,b,c,d,e,steer)=>{
        if(steer){
          attempts++;
          if(!%s){front='QuietCurie';quiet(1);}
          return [{status:'refused',reason:'%s'}];
        }
        normal.push([record.name,text.split(' [Voice ')[0]]);
        return [{status:'accepted'}];
      };
      front='SunnyEuler';say();quiet();recognize('New words').forEach(emit);await settle();
      for(let i=0;i<5;i++){now+=1000;await settle(10);}
      assert.equal(attempts,1);
      assert.deepEqual(normal,[]);
      agents.SunnyEuler.act_state='wait';
      for(let i=0;i<5;i++){now+=1000;await settle(10);}
      assert.deepEqual(normal,[['SunnyEuler','New words']]);
    """ % (front, reason))


def test_words_that_wait_are_visible_and_go_once_the_work_ends():
    run("wait", """
      const title=()=>get('voiceTo').title,marked=()=>get('voiceTo')['data-unsent'];
      // This terminal cannot take a turn while it works.
      global.composerVocabulary=()=>({program:'other'});
      agents.QuietCurie.act_state='work';
      say();quiet();recognize('New words').forEach(emit);await settle();
      assert.equal(marked(),false);
      tick();await settle();
      assert.deepEqual([title(),marked(),sent.length],['You are talking to QuietCurie. Waiting to send to QuietCurie',true,0]);
      agents.QuietCurie.act_state='wait';await settle();tick();
      assert.deepEqual([who(),marked()],[[['QuietCurie','New words']],false]);
    """)


def test_the_next_speakers_are_shown_while_one_is_read():
    run("faces", """
      answers={QuietCurie:['Build passed.'],SunnyEuler:['Tests passed.'],BoldBohr:['Docs done.']};
      // Without a measured width only the number of waiting agents fits.
      let next=[];get('voiceNext').replaceChildren=(...x)=>{next=x.map(y=>[y.textContent,y.title])};
      emit({generation:generation(),hearing:1});
      for(const name in answers){front=name;say();quiet();recognize('Go').forEach(emit);await settle();}
      emit({generation:generation(),hearing:null});tick();await settle(5);
      assert.deepEqual([get('voiceNow').value,next],['QuietCurie',[['+2','SunnyEuler speaks next, BoldBohr speaks next']]]);
      finish();tick();await settle(5);
      assert.deepEqual([get('voiceNow').value,next],['SunnyEuler',[['+1','BoldBohr speaks next']]]);
    """)


AWAITED = """
  let next=[];get('voiceNext').replaceChildren=(...x)=>{next=x.map(y=>y.title)};
  const ask=async name=>{front=name;say();quiet();recognize('Go').forEach(emit);await settle();};
  await ask('QuietCurie');agents.QuietCurie.act_state='work';await ask('SunnyEuler');tick();
  assert.deepEqual(next,['Waiting for QuietCurie to reply. Click to open','Waiting for SunnyEuler to reply. Click to open']);
"""


@pytest.mark.parametrize("end", [
    # A reply, a new question typed by the person, and an agent that stopped.
    "pages.SunnyEuler=[[asked,{id:'a',kind:'text',role:'assistant',text:'Done.'}]];",
    "pages.SunnyEuler=[[asked,{id:'b',kind:'text',role:'user',text:'typed'}]];",
    "agents.SunnyEuler.running=false;",
    # Idle for 30 seconds without a reply. The other one still works.
    "for(let i=0;i<16;i++)tick();",
])
def test_an_agent_is_awaited_until_it_replies_or_stops(end):
    run("awaited", """
      const texts={},plain=global.sendPreparedPrompt;
      global.sendPreparedPrompt=(records,text,...rest)=>{texts[records[0].name]=text;return plain(records,text,...rest)};
    """ + AWAITED + """
      const asked={id:'u',kind:'text',role:'user',text:texts.SunnyEuler};
      %s
      await settle();tick();await settle();
      // A narrow line names the rest in one title while somebody is read aloud.
      assert.match(next.join('|'),/^(Waiting for QuietCurie to reply. Click to open|QuietCurie has not replied yet)$/);
    """ % end)
