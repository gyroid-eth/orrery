"""Converse when the earphones go: nothing comes out of the speakers, and the call goes on where it was."""
import subprocess
import sys
from pathlib import Path

import pytest

from test_voice_follow import GATEWAY, HARNESS

AUDIO = r"""
const [SPEAKERS,EARS,SCREEN]=[['50.ispk.bltn',false],['60..blue',true],['70..hdmi',false]];
let where=EARS,asked=0,broken=0,wake=()=>{},microphones=0,denied=false;
const contexts=[],sources=[],streams=[];
Object.assign(AudioContext.prototype,{
  async suspend(){this.state='suspended'},async resume(){this.state='running';contexts.push('resume')},
  async decodeAudioData(){return {sampleRate:16000,length:0,getChannelData:()=>[]}},
  createBufferSource(){const source={connect(){},start(){this.started=true},stop(){this.stopped=true}};sources.push(source);return source},
  createMediaStreamSource(stream){streams.push(stream);context=this;return {connect(){},disconnect(){this.cut=true}}},
});
let context;
navigator.mediaDevices.getUserMedia=async()=>{
  if(denied)throw Object.assign(Error('fixture'),{name:'NotAllowedError'});
  microphones++;
  const track={enabled:true,readyState:'live',stop(){this.readyState='ended'},getSettings:()=>({echoCancellation:true})};
  return {track,getTracks:()=>[track],getAudioTracks:()=>[track]};
};
const plainFetch=fetch;
global.fetch=async(url,options)=>{
  if(!url.startsWith('/voice/output'))return plainFetch(url,options);
  asked++;
  if(system==='old')return {ok:false,status:404};
  if(system==='other')return {ok:true,json:async()=>({output:null,earphones:false})};
  const output=new URL(url,'http://fixture').searchParams.get('now');
  while(where[0]===output){await new Promise(done=>{wake=done});options.signal.throwIfAborted()}
  if(broken){const status=broken;broken=0;if(status===500)return {ok:false,status};throw TypeError('Failed to fetch')}
  return {ok:true,status:200,json:async()=>({output:where[0],earphones:where[1]})};
};
const play=async place=>{where=place;wake();await settle()};
const seen=()=>[get('voiceStatus').textContent,get('voiceCaption').textContent];
const PAUSED=['Paused','Headset disconnected. Click to continue'];
const speak=async()=>{
  const data=new ArrayBuffer(8);new DataView(data).setUint32(0,generation());
  ws.onmessage({data});await settle();
};
const reply=async(...texts)=>{
  answers={QuietCurie:texts};say();quiet();recognize('Check the build').forEach(emit);await settle(120);
};
"""


def run(body, system="mac"):
    script = HARNESS.replace("require('./voice_ui.js');", f"const system='{system}';" + AUDIO + "require('./voice_ui.js');")
    script = script.replace("const settle=", "var settle=").replace("%s", "await settle();" + body)
    result = subprocess.run(["node", "-e", script, "earphones", "{}", sys.executable, GATEWAY],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


def test_the_reply_stops_where_it_is_and_goes_on_after_a_press():
    run("""
      await reply('First.','Second.');await speak();
      assert.equal(seen()[0],'Speaking');
      const sentBefore=ws.sent.length,[source]=sources.slice(-1);
      await play(SPEAKERS);
      assert.deepEqual(seen(),PAUSED);
      assert.equal(context.state,'suspended');assert.equal(streams[0].track.enabled,false);
      // The call, the sentence and the line of replies are kept. Nothing starts by itself.
      assert.equal(source.stopped,undefined);assert.equal(ws.sent.length,sentBefore);
      assert.equal(get('voiceDock').hidden,false);assert.equal(get('voicePlay').hidden,false);
      await play(EARS);
      assert.deepEqual(seen(),PAUSED);assert.equal(context.state,'suspended');
      click('Play');await settle();
      assert.deepEqual([seen()[0],context.state,streams[0].track.enabled],['Speaking','running',true]);
      assert.equal(get('voicePlay').hidden,true);assert.equal(microphones,1);
      source.onended();emit({tts:'end',generation:generation()});await settle();
      assert.equal(spoken().at(-1),'Second.');
    """)


def test_plugging_in_or_choosing_another_speaker_stops_nothing():
    run("""
      const goesOn=async place=>{await play(place);assert.equal(seen()[0],'Speaking');assert.equal(context.state,'running')};
      await play(SPEAKERS);click('Play');await settle();
      await reply('First.');await speak();
      for(const place of [SCREEN,SPEAKERS,EARS,['50.hdpn.bltn',true]])await goesOn(place);
      await play(SCREEN);
      assert.deepEqual(seen(),PAUSED);
    """)


def test_commands_in_flight_at_disconnect_never_become_messages():
    run("""
      global.currentAgents=[{name:'SunnyEuler'}];
      await play(SPEAKERS);
      for(const text of ['休んで','SunnyEuler, delete temp branch','Orrery resume','Regular words']){
        emit({generation:generation(),text,heard_text:text,mark:1});
        await settle(80);
      }
      assert.deepEqual(seen(),PAUSED);
      assert.deepEqual(sent,[['QuietCurie','QuietCurie','Regular words']]);
      assert.equal(promptInput.value,'');
    """)


def test_headphones_take_priority_over_rest():
    run("""
      const heard=text=>emit({text,heard_text:text,generation:generation(),mark:1});
      heard('pause');
      await play(SPEAKERS);
      heard('Orrery resume');
      assert.deepEqual(seen(),PAUSED);
      click('Play');await settle();
      assert.equal(seen()[0],'Resting');
      heard('オレリー再開');
      assert.equal(seen()[0],'Listening');
      assert.deepEqual(sent,[]);
    """)


def test_it_also_stops_between_replies_and_what_comes_meanwhile_waits():
    run("""
      await play(SPEAKERS);
      assert.deepEqual(seen(),PAUSED);
      await reply('Later.');await speak();
      assert.deepEqual([seen(),context.state],[PAUSED,'suspended']);
      get('voiceDock').onclick({target:null});await settle();
      assert.deepEqual([seen()[0],context.state],['Speaking','running']);
    """)


@pytest.mark.parametrize("first", ("microphone", "output"))
def test_the_microphone_of_the_earphones_is_replaced_on_the_press(first):
    end = "const {track}=streams[0];track.readyState='ended';track.onended();"
    steps = [end, "await play(SPEAKERS);"]
    run("".join(steps if first == "microphone" else steps[::-1]) + """
      assert.deepEqual(seen(),PAUSED);assert.equal(get('voiceDock').hidden,false);assert.equal(microphones,1);
      click('Play');await settle();
      assert.equal(microphones,2);assert.equal(streams.length,2);
      assert.equal(seen()[0],'Listening');assert.equal(streams[1].track.enabled,true);
      say();quiet();recognize('Still here').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','Still here']]);
    """)


def test_a_microphone_that_does_not_open_again_ends_the_call():
    run("""
      const {track}=streams[0];track.readyState='ended';track.onended();await play(SPEAKERS);
      denied=true;click('Play');await settle();
      assert.equal(get('voiceDock').hidden,true);assert.equal(toasts.at(-1),'Microphone unavailable');
    """)


def test_a_lost_microphone_without_earphones_closes_as_before():
    run("""
      await play(SPEAKERS);click('Play');await settle();
      const {track}=streams[0];track.readyState='ended';track.onended();
      assert.equal(get('voiceDock').hidden,true);assert.equal(toasts.at(-1),'Microphone disconnected');
    """)


def test_dictation_has_no_voice_to_stop():
    run("""
      click('Dict');await play(SPEAKERS);
      assert.deepEqual([seen()[0],context.state],['Listening','running']);
    """)


def test_a_paused_call_can_be_closed():
    run("""
      await play(SPEAKERS);click('Close');await settle();
      assert.equal(get('voiceDock').hidden,true);assert.equal(seen()[0],'');
    """)


@pytest.mark.parametrize("failure", (1, 500))
def test_a_change_during_a_lost_answer_still_counts(failure):
    run(f"broken={failure};" + """
      where=SPEAKERS;wake();await settle(1200);
      assert.equal(broken,0);assert.deepEqual(seen(),PAUSED);
    """)


@pytest.mark.parametrize("system", ("other", "old"))
def test_other_systems_are_asked_once_and_stay_as_they_were(system):
    run("""
      await reply('First.');await speak();await play(SPEAKERS);await settle(1200);
      assert.equal(asked,1);assert.equal(seen()[0],'Speaking');
      const {track}=streams[0];track.onended();
      assert.equal(get('voiceDock').hidden,true);assert.equal(toasts.at(-1),'Microphone disconnected');
    """, system)
