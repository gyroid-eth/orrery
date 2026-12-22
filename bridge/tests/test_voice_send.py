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
    """ % (name, name), "b")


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
    """ % front, "b")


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
    """, "b")


def test_the_next_speakers_are_shown_while_one_is_read():
    run("faces", """
      answers={QuietCurie:['Build passed.'],SunnyEuler:['Tests passed.'],BoldBohr:['Docs done.']};
      // Without a measured width only the number of waiting agents fits.
      let next=[];get('voiceNext').replaceChildren=(...x)=>{next=x.map(y=>[y.textContent,y.title])};
      emit({generation:generation(),hearing:1});
      for(const name in answers){front=name;say();quiet();recognize('Go').forEach(emit);await settle();}
      emit({generation:generation(),hearing:null});tick();await settle(5);
      assert.deepEqual([get('voiceNow').value,next],['QuietCurie',[['+2','SunnyEuler, BoldBohr']]]);
      finish();tick();await settle(5);
      assert.deepEqual([get('voiceNow').value,next],['SunnyEuler',[['+1','BoldBohr']]]);
    """, "b")
