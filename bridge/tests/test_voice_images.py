"""In Converse, attached images go with the words, and words said while choosing one do not go."""
import pytest

from test_voice_by_hand import FOLLOW, PROGRAMS, by_hand

IMAGES = """
  let failing='';
  const uploads=[],toasts=[];
  global.showToast=text=>toasts.push(text);
  global.promptFiles={entries:[],choosing:false,pending:false,clear(){this.entries=[]},
    drop(sent){this.entries=this.entries.filter(entry=>!sent.includes(entry))}};
  const attach=(...names)=>{promptFiles.entries=names.map(name=>({name}))};
  // The composer reads the sent text first, then the text that Reader shows.
  global.sendPreparedPrompt=async(records,draft,compose,guard,entries,explicit,quote,steer,options)=>{
    const [record]=records;
    if(!guard(record.target))return [{status:'refused',reason:null}];
    if(failing)return [{status:'refused',reason:null,problem:failing}];
    uploads.push(entries.map(entry=>entry.name));
    const files=entries.map(entry=>'@./'+entry.name).join('\\n')+(entries.length&&program==='claude'?' ':'');
    const text=compose([draft,files].filter(Boolean).join('\\n\\n'),record);compose(draft,record);
    asked.push(text);sent.push([record.name,record.target.session,draft.split(' [Voice ')[0]]);
    if(outcome==='accepted'&&answers[record.name])page(turn(text.trim(),...answers[record.name]));
    return [{status:outcome,steer:Boolean(steer)}];
  };
"""


def images(body, *args):
    by_hand(IMAGES + body, *args)


@pytest.mark.parametrize("program,steps", PROGRAMS)
@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_words_take_the_attached_images_and_the_reply_is_read(saved, program, steps):
    images("""
      answers={QuietCurie:['It is a cat.']};
      attach('a.png','b.png');await talk('What is this?');await hear();
      assert.deepEqual([who(),uploads],[[['QuietCurie','What is this?']],[['a.png','b.png']]]);
      assert.match(asked[0],/^What is this\\? \\[Voice .+\\]\\n\\n@\\.\\/a\\.png\\n@\\.\\/b\\.png ?$/);
      assert.deepEqual(replies(),['It is a cat.']);assert.equal(promptFiles.entries.length,0);
      await talk('And now?');await hear();
      assert.deepEqual(uploads,[['a.png','b.png'],[]]);
    """, saved, program, steps)


@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_words_said_while_choosing_stay_in_the_editor(saved):
    images("""
      emit({tts:'ready',epoch:generation(),marks:true});
      promptFiles.choosing=true;say();quiet();say();quiet();
      const late=recognize('Talk nearby','More of it');
      promptFiles.choosing=false;attach('a.png');quiet(3);
      for(const event of late){emit(event);await settle();}
      assert.deepEqual(who(),[]);assert.equal(promptInput.value,'Talk nearby More of it');
      assert.equal(promptFiles.entries.length,1);
      // The next words join the draft that the image belongs to.
      await talk('Look at this');
      assert.deepEqual(who(),[]);assert.equal(promptInput.value,'Talk nearby More of it Look at this');
      promptInput.value='';await talk('Look at this');
      assert.deepEqual([who(),uploads],[[['QuietCurie','Look at this']],[['a.png']]]);
      promptFiles.choosing=true;say();quiet();recognize('Nearby').forEach(emit);await settle();
      assert.equal(who().length,1);assert.equal(promptInput.value,'Nearby');
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
    """, saved)


@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_words_said_while_choosing_are_not_sent_to_another_agent(saved):
    images("""
      emit({tts:'ready',epoch:generation(),marks:true});
      promptFiles.choosing=true;await talk('Talk nearby');promptFiles.choosing=false;
      front='SunnyEuler';enter();
      assert.deepEqual([submitted,promptInput.value,toasts.at(-1)],[[],'Talk nearby','Not sent · Recipient changed']);
      front='QuietCurie';enter();
      assert.deepEqual(submitted,[['QuietCurie','Talk nearby']]);
    """, saved)


@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_words_wait_for_the_choice_and_for_the_end_of_the_work(saved):
    images("""
      agents.QuietCurie.act_state='work';attach('a.png');
      say();quiet();recognize('Look at this').forEach(emit);await settle(60);
      assert.deepEqual(who(),[]);
      attach('b.png');agents.QuietCurie.act_state='wait';promptFiles.choosing=true;await settle(60);
      assert.deepEqual(who(),[]);
      promptFiles.choosing=false;await settle(60);
      assert.deepEqual([who(),uploads],[[['QuietCurie','Look at this']],[['b.png']]]);
    """, saved)


@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_nothing_is_lost_when_an_image_cannot_be_saved(saved):
    images("""
      attach('a.png');failing='a.png: The image could not be decoded.';await talk('Look at this');
      assert.equal(promptInput.value,'Look at this');assert.equal(promptFiles.entries.length,1);
      assert.ok(toasts.includes(failing));
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
      failing='';outcome='unknown';promptInput.value='';await talk('Look at this');
      assert.equal(uploads.length,1);assert.equal(promptFiles.entries.length,1);
    """, saved)


@pytest.mark.parametrize("late", ["false", "true"], ids=["waiting for the work", "not recognized yet"])
def test_images_do_not_go_to_another_agent_after_a_switch(late):
    images("""
      const late=%s;
      attach('a.png');if(!late)agents.QuietCurie.act_state='work';
      say();quiet();const events=recognize('What is this?');
      if(!late){events.forEach(emit);await settle(60);}
      front='SunnyEuler';quiet(5);tick();
      if(late)events.forEach(emit);
      await settle(60);agents.QuietCurie.act_state='wait';await settle(60);
      assert.deepEqual(who(),[]);
      assert.equal(promptInput.value,'What is this?');assert.equal(promptFiles.entries.length,1);
      await talk('Check the build');
      assert.deepEqual(who(),[]);assert.equal(promptFiles.entries.length,1);
      // Without images, words still reach the agent that they were said to.
      promptFiles.clear();promptInput.value='';
      say();quiet();const more=recognize('Run it');front='BoldBohr';quiet(5);
      more.forEach(emit);await settle();
      assert.deepEqual(who(),[['SunnyEuler','Run it']]);
    """ % late)


def test_images_go_only_to_the_agent_in_front():
    images("""
      say();quiet();const events=recognize('Check the build');
      front='SunnyEuler';quiet(5);attach('a.png');
      events.forEach(emit);await settle();
      assert.deepEqual([who(),uploads],[[['QuietCurie','Check the build']],[[]]]);
      assert.equal(promptFiles.entries.length,1);
    """)
