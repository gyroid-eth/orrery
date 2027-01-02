"""In Converse, a message sent by hand gets its reply read aloud, like speech."""
import pytest

from test_voice_follow import run

FOLLOW = {"follows the pane": '{"oc-voice-follow-pane":"1"}', "one agent": '{"oc-voice-follow-pane":"0"}'}
BY_HAND = """
  const program='%s',steps=%s;
  global.composerVocabulary=()=>({program});
  for(const name in agents)Object.assign(agents[name],{program});
  click('Dict');click('Talk');emit({tts:'ready',epoch:generation()});from=ws.sent.length;
  const read=OrreryConversationSource.Source.prototype.read;
  OrreryConversationSource.Source.prototype.read=async function(...x){return {provider:program,...await read.apply(this,x)}};
  let serial=0;
  const asked=[],submit=global.sendPreparedPrompt;
  global.sendPreparedPrompt=(records,text,...rest)=>{asked.push(text);return submit(records,text,...rest)};
  const event=(role,text,extra={})=>({id:'e'+(++serial),kind:'text',role,text,...extra});
  // A provider with turns records the start before the words, and the end after the last reply.
  const turn=(text,...replies)=>{
    const id='t'+(++serial),mark=phase=>({id:id+phase,kind:'system',step_turn:{phase,id}});
    return [...(steps?[mark('start')]:[]),event('user',text),...replies.map(x=>event('assistant',x)),...(steps?[mark('end')]:[])];
  };
  const page=(...events)=>(pages[front]??=[]).push(events.flat());
  const byHand=async text=>{const read=await OrreryVoices.typed(front);assert.ok(read);read(text)(true)};
  const hear=async(rounds=8)=>{for(let i=0;i<rounds;i++){tick();await settle(8);if(spoken().length>heard){heard++;finish();}}};
  let heard=0;
  const replies=()=>spoken().map(text=>text.replace('QuietCurie. ',''));
  const talk=async text=>{say();quiet();recognize(text).forEach(emit);await settle()};
"""
PROGRAMS = [(p, s) for p in ["claude", "codex", "antigravity", "dsh", "hermes"] for s in ["true", "false"]]


def by_hand(body, saved=FOLLOW["follows the pane"], program="claude", steps="false"):
    run("by hand", BY_HAND % (program, steps) + body, saved)


def test_codex_skill_by_hand_reads_the_reply():
    by_hand("""
      require('./conversation_markdown.js');
      await byHand('/log 引数');
      page(turn('$log 引数','Saved.'));
      await hear();
      assert.deepEqual(replies(),['Saved.']);
    """, program="codex", steps="true")


@pytest.mark.parametrize("program,steps", PROGRAMS)
@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_the_reply_is_read_and_the_conversation_goes_on(saved, program, steps):
    by_hand("""
      await byHand('Look at this\\n\\n./a.png ');
      assert.equal(get('voiceStatus').textContent,'Thinking');
      page(turn((program==='claude'||program==='dsh'?'[Image #1] ':'')+'Look at this\\n\\n./a.png','It is a cat.'));
      await hear();
      assert.deepEqual(replies(),['It is a cat.']);
      assert.equal(get('voiceStatus').textContent,'Listening');
      answers={QuietCurie:['It is black.']};await talk('Which colour?');await hear();
      assert.deepEqual(replies(),['It is a cat.','It is black.']);
      assert.deepEqual(who(),[['QuietCurie','Which colour?']]);
    """, saved, program, steps)


@pytest.mark.parametrize("program,steps", PROGRAMS)
@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_earlier_replies_are_read_to_the_end_first(saved, program, steps):
    by_hand("""
      // The spoken question is still without an answer.
      say();quiet();recognize('Check the build').forEach(emit);await settle();
      await byHand('Look at this');await byHand('And this');
      const [spokenAsk]=asked;
      page(turn(spokenAsk,'First.','Second.'));page(turn('Look at this','A cat.'),turn('And this','A dog.'));
      await hear(10);
      assert.deepEqual(replies(),['First.','Second.','A cat.','A dog.']);
      // The answer is being read when the message goes.
      say();quiet();recognize('Again').forEach(emit);
      page([]);await settle();page(turn(asked[1],'Third.'));tick();await settle(8);tick();await settle(8);
      assert.equal(replies().at(-1),'Third.');
      await byHand('Look at this');page(turn('Look at this','A bird.'));
      await settle(20);assert.equal(replies().at(-1),'Third.');assert.equal(ws.sent.at(-1).startsWith?.('tts:say'),true);
      await hear(6);
      assert.deepEqual(replies().slice(4),['Third.','A bird.']);
    """, saved, program, steps)


@pytest.mark.parametrize("program,steps", PROGRAMS)
@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_messages_the_agent_takes_as_one_get_their_reply_read_once(saved, program, steps):
    by_hand("""
      const alone=async()=>{for(let i=0;i<60;i++){tick();await settle(4);}};
      await byHand('Look at this');await byHand('And at that');
      page(turn('Look at this\\nAnd at that','Both.'));await hear();
      await byHand('OK');
      page(turn('OK\\n\\nA notice','Fine.'));await hear();
      // Speech and a message sent by hand.
      say();quiet();recognize('How is it?').forEach(emit);await settle();
      await byHand('Look here');
      page(turn(asked[0]+'\\nLook here','Good.'));await hear();
      assert.deepEqual(replies(),['Both.','Fine.','Good.']);
      await alone();assert.equal(get('voiceStatus').textContent,'Listening');
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
      // A short text inside another one is not the message.
      await byHand('OK');page(turn('It is OK now','Not this.'));await hear();
      assert.deepEqual(replies(),['Both.','Fine.','Good.']);
    """, saved, program, steps)


@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_the_record_can_be_ahead_of_the_terminal(saved):
    by_hand("""
      say();quiet();recognize('How is it?').forEach(emit);await settle();
      page(event('user',asked[0]),event('assistant','Good.'));await hear(3);
      const sent=(await OrreryVoices.typed(front))('Look at this');
      page(turn('Look at this','A cat.'));await hear();sent(true);await hear();
      assert.deepEqual(replies(),['Good.','A cat.']);
      // Refused: the same words from another device are not read.
      (await OrreryVoices.typed(front))('Once more')(false);
      page(turn('Once more','Quiet.'));await hear();
      assert.deepEqual(replies(),['Good.','A cat.']);
    """, saved)


@pytest.mark.parametrize("program,steps", PROGRAMS)
@pytest.mark.parametrize("saved", FOLLOW.values(), ids=FOLLOW)
def test_a_message_from_someone_else_can_come_first(saved, program, steps):
    by_hand("""
      await byHand('Look at this');
      page(turn('From elsewhere','Quiet.'));await settle();tick();
      page(turn('Look at this','A cat.'));await hear();
      assert.deepEqual(replies(),['A cat.']);
      // The same while an earlier reply is still being read.
      say();quiet();recognize('How is it?').forEach(emit);await settle();
      page(turn(asked[0],'Good.'));tick();await settle(8);tick();await settle(8);
      assert.equal(replies().at(-1),'Good.');
      await byHand('And this');
      page(turn('Elsewhere again','Quiet.'));await settle();page(turn('And this','A dog.'));await hear(10);
      assert.deepEqual(replies(),['A cat.','Good.','A dog.']);
    """, saved, program, steps)


def test_only_the_agent_of_the_conversation_and_only_in_converse():
    by_hand("""
      assert.equal(OrreryVoices.typed('SunnyEuler'),null);
      // A message from another device is not read.
      page(turn('From elsewhere','Quiet.'));await hear(3);assert.deepEqual(replies(),[]);
      click('Dict');assert.equal(OrreryVoices.typed('QuietCurie'),null);
      click('Close');assert.equal(OrreryVoices.typed('QuietCurie'),null);
    """)


def test_a_message_without_a_reply_does_not_hold_the_reader():
    by_hand("""
      await byHand('/clear');page([]);await settle();
      for(let i=0;i<100;i++){tick();await settle(6);}
      assert.equal(get('voiceStatus').textContent,'Listening');
      answers={QuietCurie:['Still here.']};await talk('Hello');await hear();
      assert.deepEqual(replies(),['Still here.']);
    """)


def test_the_cleared_recipient_does_not_end_the_conversation():
    by_hand("""
      promptRecipientRevision++;say(1);
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
      front='SunnyEuler';say(1);
      assert.equal(get('voiceTalk')['aria-pressed'],'false');
    """, FOLLOW["one agent"])
