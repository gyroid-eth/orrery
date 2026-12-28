"""Prototype: Converse follows the center pane. The recipient of speech must never be wrong."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_gateway  # noqa: E402
import voice_names  # noqa: E402

# Replays what the page sent through the gateway's real turn logic.
GATEWAY = """
import json, sys
sys.path.insert(0, "bridge" if __import__("os").path.isdir("bridge") else ".")
from voice_gateway import Turns
log, texts = json.load(sys.stdin)
turns, events = Turns(), []
def advance():
    while (item := turns.advance()):
        if isinstance(item, dict):
            events.append(item)
        else:
            turns.resolve({"generation": turns.generation, "text": texts.pop(0)})
for entry in log:
    if isinstance(entry, int):
        turns.add(bool(entry), bytes(640))
        advance()
    elif entry.startswith("mark:"):
        turns.mark = int(entry[5:])
    elif entry in ("playback", "barge_in", "playback_end"):
        turns.reset()
    elif entry == "finish":
        turns.finish()
        advance()
print(json.dumps(events))
"""

HARNESS = """
const assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const [,scenario,stored,python,gateway]=process.argv;
const controls={};
const get=id=>controls[id]??={children:[],style:{},dataset:{},after(){},before(x){controls[x.id]=x},append(){},replaceChildren(){},
  focus(){},setAttribute(k,v){this[k]=v},toggleAttribute(k,on){this[k]=on},insertAdjacentHTML(){},
  querySelector:()=>null,querySelectorAll:()=>[],addEventListener(k,f){this['on'+k]=f},getBoundingClientRect:()=>({x:0,width:20}),getContext:()=>({clearRect(){}})};
let ws,now=100000;
global.window=global;
Object.defineProperty(performance,'now',{value:()=>now});
global.document={hidden:true,documentElement:{dataset:{}},getElementById:get,createElement:()=>({style:{},append(){},setAttribute(){},toggleAttribute(){}}),createTextNode:t=>t};
global.location={host:'fixture'};
const on={};
global.addEventListener=(type,run)=>{on[type]=run};
global.matchMedia=()=>({matches:true});
global.getComputedStyle=()=>({color:'white'});
const ticks=[],realInterval=setInterval;
global.setInterval=f=>{ticks.push(f);return ticks.length};
global.clearInterval=()=>{};
const toasts=[];
global.showToast=m=>toasts.push(m);
const notice=()=>get('promptVoiceRefusal').hidden===false?get('promptVoiceRefusalMsg').textContent:null;
const moved=(from,to)=>`Not sent. The recipient changed from ${from} to ${to}. To send to ${to}, click the text box, then press Enter.`;
const saved=new Map(Object.entries(JSON.parse(stored)));
global.localStorage={getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v)};
global.OrreryDemo={ready:Promise.resolve(),mask:s=>s};
global.loadCockpitAsset=async()=>{};
global.promptRecipients={names:[],hasRemote:()=>false};
global.promptRecipientRevision=0;
global.activeRemoteTab=()=>null;
global.promptBusy=false;
global.pendingAgentAction=global.inspectPrompt=()=>false;
global.readerApproval=global.readerReply=null;
global.composerVocabulary=()=>({program:'claude'});
global.STEER_PROGRAMS=new Set(['claude']);
global.nativeQueueText=()=>true;
const history=[];
global.promptInput={value:'',listeners:{},dispatchEvent(){},addEventListener(k,f){this.listeners[k]=f}};
global.promptFiles={entries:[]};
global.pushPromptHistory=t=>history.push(t);
const agents={},panes={};
for(const name of ['QuietCurie','SunnyEuler','BoldBohr']){
  agents[name]={running:true,program:'claude',provider:'anthropic',act_state:'wait'};
  panes[name]={session:name};
}
let front='QuietCurie';
global.activeSession=()=>front;
global.remoteTabs=new Map();
global.conversationAvatar=name=>({name,getBoundingClientRect:()=>({x:0,width:20})});
const jumps=[];
global.jumpToAgent=name=>{jumps.push(name);front=name};
global.captureComposerTarget=(id=front)=>panes[id]?{paneId:id,pane:panes[id],session:id,socket:1,incarnation:'i'}:null;
global.currentAgentNamed=name=>agents[name]??null;
global.sameSteerTarget=(a,b)=>Boolean(a&&b&&a.pane===b.pane&&a.session===b.session);
global.AudioContext=class{
  currentTime=1;destination={};
  audioWorklet={addModule:async()=>{}};
  createMediaStreamSource(){return {connect(){}}}
  async resume(){} async close(){}
};
let node;
global.AudioWorkletNode=class{constructor(){node=this}port={postMessage(){}};connect(){}disconnect(){}};
const track={stop(){},getSettings:()=>({echoCancellation:true})};
Object.defineProperty(global,'navigator',{value:{mediaDevices:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}}});
global.fetch=async()=>({ok:true,json:async()=>({ticket:'sample',finish:true})});
global.WebSocket=class{static OPEN=1;readyState=1;bufferedAmount=0;sent=[];constructor(){ws=this}
  send(s){this.sent.push(typeof s==='string'?s:new Uint8Array(s)[0])}close(){}};
const pages={};
global.OrreryConversationSource={Source:class{
  async read(name,{after}){
    if(!after)return {after:'c0',events:[]};
    const events=pages[name]?.shift();
    if(!events)await new Promise(r=>realTimeout(r,5));
    return {after:'c1',events:events??[]};
  }}};
const realTimeout=setTimeout;
global.setTimeout=(f,ms)=>realTimeout(f,ms>1000?ms:Math.min(ms,5));
const sent=[];
global.sendPreparedPrompt=async([record],text)=>{
  sent.push([record.name,record.target.session,text.split(' [Voice ')[0]]);
  if(answers[record.name]){
    pages[record.name]=[[{id:'u'+sent.length,kind:'text',role:'user',text},
      ...answers[record.name].map((text,i)=>({id:'a'+sent.length+i,kind:'text',role:'assistant',text}))]];
  }
  return [{status:outcome}];
};
let answers={},outcome='accepted';
const submitted=[];
global.sendPrompt=opts=>{submitted.push([front,promptInput.value]);promptInput.value=''};
require('./voice_ui.js');
const click=name=>get('voice'+name).onclick({stopPropagation(){}});
const settle=(ms=40)=>new Promise(r=>realTimeout(r,ms));
let generation=()=>ws.sent.filter(s=>['playback','barge_in','playback_end'].includes(s)).length;
const emit=event=>ws.onmessage({data:JSON.stringify(event)});
const frames=(n,voiced)=>{for(let i=0;i<n;i++){
  const pcm=new ArrayBuffer(641);new Uint8Array(pcm)[0]=voiced;
  node.port.onmessage({data:{pcm,level:0,generation:generation()}});now+=20;}};
const say=(n=30)=>frames(n,1),quiet=(n=80)=>frames(n,0);
let from=0;
const recognize=(...texts)=>{
  const log=ws.sent.slice(from).filter(s=>typeof s==='number'||/^(mark:|playback|barge_in|finish$)/.test(s));
  const prior=ws.sent.slice(0,from).filter(s=>typeof s!=='number'&&/^(mark:|playback|barge_in|finish$)/.test(s));
  from=ws.sent.length;
  const run=spawnSync(python,['-c',gateway],{input:JSON.stringify([[...prior,...log],texts]),encoding:'utf8'});
  assert.equal(run.status,0,run.stderr);
  return JSON.parse(run.stdout);
};
const spoken=()=>ws.sent.filter(s=>typeof s==='string'&&s.startsWith('tts:say:')).map(s=>s.slice(s.indexOf(':',8)+1));
const tick=()=>{now+=2000;ticks.forEach(f=>f())};
const finish=()=>{emit({tts:'end',generation:generation()});};
const enter=()=>sendPrompt({fromEnter:true});
(async()=>{
  get('voiceSetup').hidden=true;
  click('Start');
  await settle();
  emit({ready:'MLX'});
  click('Talk');
  emit({tts:'ready',epoch:generation()});
  const who=()=>sent.map(([name,session,text])=>{assert.equal(name,session);return [name,text]});
  %s
  process.exit(0);
})().catch(error=>{console.error(error);process.exit(1)});
"""

SCENARIOS = {
    "switched while talking": """
      say(20);front='SunnyEuler';say(20);quiet();
      recognize('Check the build').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','Check the build']]);
      assert.equal(get('voiceTo').title,'You are talking to SunnyEuler');
    """,
    "switched while waiting for the text": """
      say();quiet();const events=recognize('Check the build');
      front='SunnyEuler';quiet(5);
      events.forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','Check the build']]);
    """,
    "unfinished speech joined": """
      say();quiet(55);say();quiet();front='SunnyEuler';quiet(5);
      recognize('あとね、この','あとね、この画面').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','あとね、この画面']]);
    """,
    "unfinished speech is not joined across agents": """
      say();quiet(55);front='SunnyEuler';say();quiet();
      recognize('あとね、この','画面を見て').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','あとね、この'],['SunnyEuler','画面を見て']]);
    """,
    "switched after a short pause": """
      for(const [i,pause] of [15,30,45].entries()){
        front='QuietCurie';quiet(80);say();quiet(5);front='SunnyEuler';quiet(pause-5);say();quiet();
        recognize('One.','Two.').forEach(emit);await settle();
        // Agents are sent to independently, so only the pairs are fixed, not the order.
        assert.deepEqual(who().slice(2*i).sort(),[['QuietCurie','One.'],['SunnyEuler','Two.']]);
      }
    """,
    "click between two agents": """
      say();quiet(20);frames(3,1);front='SunnyEuler';quiet(10);say();quiet();
      recognize('One.','Two.').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','One.'],['SunnyEuler','Two.']]);
    """,
    "click without speech": """
      say();quiet(20);front='SunnyEuler';frames(3,1);quiet();
      recognize('One.').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','One.']]);
    """,
    "no real pause": """
      say();front='SunnyEuler';quiet(5);say();quiet();
      recognize('One.').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','One.']]);
    """,
    "pause without a switch": """
      say();quiet(45);say();quiet();
      recognize('One.').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','One.']]);
    """,
    "switched twice": """
      say();quiet(60);front='SunnyEuler';say();quiet(60);front='BoldBohr';say();quiet();
      front='QuietCurie';quiet(5);
      recognize('One.','Two.','Three.').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','One.'],['SunnyEuler','Two.'],['BoldBohr','Three.']]);
    """,
    "switched twice while talking": """
      say(20);front='SunnyEuler';say(5);front='BoldBohr';say(20);quiet();
      recognize('Check the build').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','Check the build']]);
    """,
    "click of the switch": """
      frames(3,1);quiet(8);front='SunnyEuler';say();quiet();
      recognize('Check the build').forEach(emit);await settle();
      assert.deepEqual(who(),[['SunnyEuler','Check the build']]);
    """,
    "no agent in front": """
      front='nobody';say();quiet();
      recognize('Keep this').forEach(emit);await settle();
      assert.deepEqual(who(),[]);assert.equal(promptInput.value,'Keep this');
      front='SunnyEuler';enter();
      assert.deepEqual([submitted,promptInput.value,notice()],[[],'Keep this',moved('nobody','SunnyEuler')]);
      front='nobody';enter();
      assert.deepEqual(submitted,[['nobody','Keep this']]);
      // The next pane has no agent either, and keeps its own words.
      front='another';say();quiet();
      recognize('And this').forEach(emit);await settle();enter();
      assert.deepEqual(submitted.at(-1),['another','And this']);
    """,
    "another conversation read at full width": """
      let covered=true;global.promptCovered=()=>covered;tick();say();quiet();
      recognize('Keep this').forEach(emit);await settle();
      assert.deepEqual(who(),[]);assert.equal(promptInput.value,'Keep this');
      covered=false;promptInput.value='';tick();say();quiet();recognize('Back again').forEach(emit);await settle();
      assert.deepEqual(who(),[['QuietCurie','Back again']]);
    """,
    "record opens before recognition finishes": """
      say();quiet();const events=recognize('Keep these words');
      global.promptCovered=()=>true;tick();events.forEach(emit);await settle();
      assert.deepEqual(who(),[]);assert.equal(promptInput.value,'Keep these words');
    """,
    "agent gone": """
      say();quiet();const events=recognize('Keep this');
      front='SunnyEuler';agents.QuietCurie.running=false;
      events.forEach(emit);await settle();
      assert.deepEqual(who(),[]);assert.equal(promptInput.value,'Keep this');
      // Tab reaches the editor without a click or an edit.
      enter();
      assert.deepEqual([submitted,promptInput.value,notice()],[[],'Keep this',moved('QuietCurie','SunnyEuler')]);
      say();quiet();recognize('Still here').forEach(emit);await settle();
      assert.deepEqual(who(),[['SunnyEuler','Still here']]);
    """,
    "refused send": """
      outcome='refused';say();quiet();recognize('Keep this').forEach(emit);await settle(80);
      assert.equal(promptInput.value,'Keep this');
      outcome='accepted';promptInput.value='';say();quiet();recognize('Again').forEach(emit);await settle();
      assert.deepEqual(who().at(-1),['QuietCurie','Again']);
    """,
}


def run(scenario, body, saved='{"oc-voice-follow-pane":"1"}'):
    result = subprocess.run(["node", "-e", HARNESS.replace("%s", body), scenario, saved, sys.executable, GATEWAY],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_speech_goes_to_the_pane_it_began_in(scenario):
    run(scenario, SCENARIOS[scenario])


TWO = """
  answers={QuietCurie:['Old part.','Build passed.'],SunnyEuler:['Tests passed.']};
  agents.QuietCurie.act_state='wait';
  say();quiet(60);front='SunnyEuler';say();quiet();
  const events=recognize('One.','Two.');
  emit({generation:generation(),hearing:1});
  events.forEach(emit);await settle();
  // Nobody starts to read while the person is still being heard.
  tick();assert.deepEqual(spoken(),[]);
  emit({generation:generation(),hearing:null});
  const mine=[];
  for(let i=0;i<6;i++){tick();await settle(5);finish();}
"""


CALL = """
    global.currentAgents=Object.entries(agents).map(([name,a])=>Object.assign(a,{name}));
    global.paneIdForSession=name=>name;
    const heard=(text,extra={})=>emit({generation:generation(),mark:1,text,heard_text:text,...extra});
    const hearAndSend=async(text,extra)=>{
      const submit=sendPreparedPrompt;
      const delivered=new Promise(resolve=>{
        global.sendPreparedPrompt=async(...args)=>{
          const result=await submit(...args);
          resolve(true);
          return result;
        };
      });
      heard(text,extra);
      assert.ok(await Promise.race([delivered,settle(1000)]),text);
      global.sendPreparedPrompt=submit;
    };
"""


@pytest.mark.parametrize("program", ["claude", "codex", "antigravity", "dsh", "hermes"])
def test_rest_and_change_recipient(program):
    run(program, CALL + """
      agents.SunnyEuler.program=scenario;
      global.composerVocabulary=name=>({program:agents[name].program});
      answers.QuietCurie=['Check later.'];
      say();quiet();recognize('Check the build').forEach(emit);
      heard('pause.');
      await settle(120);tick();
      heard('再開');heard('少し休んでから再開しよう');heard('resume');heard('Private words');
      assert.equal(get('voiceStatus').textContent,'Resting');
      assert.equal(promptInput.value,'');
      assert.deepEqual(history,[]);
      assert.deepEqual(spoken(),[]);
      const old=generation();
      heard('サニーオイラーさん、報告して。',{address_names:['SunnyEuler']});
      emit({generation:old,text:'late private words',mark:1});
      await settle(100);tick();
      assert.equal(front,'SunnyEuler');
      assert.deepEqual(who(),[['QuietCurie','Check the build'],['SunnyEuler','報告して。']]);
      assert.deepEqual(spoken(),[]);
      assert.ok(toasts.some(t=>t.includes('While resting')),toasts);
    """)


def test_old_recognizer_cannot_wake_or_redirect():
    run("old peer", CALL + """
      const legacy=text=>emit({generation:generation(),mark:1,text});
      heard('pause');
      legacy('SunnyEuler, hi');
      legacy('Orrery resume');
      heard('SunnyEuler, hi',{heard_text:'SunnyEular, hi'});
      assert.equal(get('voiceStatus').textContent,'Resting');
      assert.deepEqual([front,sent,promptInput.value],['QuietCurie',[],'']);
      heard('Orrery resume');
      await hearAndSend('SunnyEuler, hi',{heard_text:undefined});
      await hearAndSend('pause',{heard_text:undefined});
      assert.deepEqual(who(),[['QuietCurie','SunnyEuler, hi'],['QuietCurie','pause']]);
    """)


@pytest.mark.parametrize("follow", ["0", "1"])
def test_address_then_another_utterance(follow):
    run("two turns", CALL + """
      say();quiet();say();quiet();
      const events=recognize('QuietCurie, first','second');
      for(const event of events)emit({...event,heard_text:event.text});
      await settle(120);
      assert.deepEqual(who().map(([name])=>name).filter(name=>name!=='QuietCurie'),[]);
      assert.equal(who().map(([,text])=>text).join(' '),'first second');
      assert.deepEqual(toasts,[]);
      const old=generation();
      heard('SunnyEuler, third');
      emit({generation:old,mark:1,text:'late',heard_text:'late'});
      await settle(120);
      assert.deepEqual(who().at(-1),['SunnyEuler','third']);
      assert.ok(!sent.flat().includes('late'));
      assert.match(toasts.at(-1),/repeat/i);
    """, json.dumps({"oc-voice-follow-pane": follow}))


def test_everyday_speech_is_delivered():
    phrases = """
スクリーンショット撮って
ダッシュボード画面が重い
インストール、お願いします
リリースノート書いて
コンフリクト解消して
プルリクエスト全部見て
お疲れさん、次はどうする
たくさん、直す所があるね
皆さん、聞こえますか
Claude Code、最新にして
アプリケーション開いて
マイクロフォン切れてる
スクロール位置を戻して
アップデート、いつにする
データベース調べて
セキュリティ設定を見たい
プロジェクト一覧を見せて
ドキュメント書いたよ
バックアップ、終わった？
メモリ使用量はどう
山田さん、ありがとう
鈴木さん、今いいですか
店員さん、お願いします
お母さん、電話だよ
お父さん、明日は何時？
お客さん、もう来た？
みなさん、こんにちは
お医者さん、いましたか
本屋さん、どこにある？
学生さん、何人いる？
GitHub Actions, check the latest run
Google Chrome、開いて
Microsoft Teams, check notifications
Apple Music、止めて
Visual Studio、起動して
ChatGPT の話をしよう
OpenAI API の変更を教えて
Windows Terminal, show settings
Android Studio, build the app
Google Drive、同期した？
Ada Lovelace, who was she?
Alan Turing, tell me about him
Grace Hopper の経歴は？
Albert Einstein について調べて
ジョン・スミス、どんな人？
UnknownCurie, hi
オリーブメンデル、確認して
SunnyEuler に頼んで
サニーオイラーさんに聞いて
QuietCurie の回答を読んだ
少し休んでから再開しよう
今日はもう休んでいいよ
休んで、明日続けよう
休んでいる間に何があった？
一回休んでから考える
ゆっくり休んでね
ちゃんと休んでほしい
ここで休んでください
ポーズを取って
ポーズ、長すぎない？
Please pause the test
Pause the download
Can we resume tomorrow?
Let's pause here and review
When should I restart?
""".strip().splitlines()
    assert len(phrases) == 65
    cases = [(text, voice_names.address_names(text)) for text in phrases]
    run("ordinary", CALL + """
      const cases=""" + json.dumps(cases, ensure_ascii=False) + """;
      for(const [text,address_names] of cases){
        await hearAndSend(text,{address_names});
      }
      assert.equal(toasts.length,0);
      assert.deepEqual(who(),cases.map(([text])=>['QuietCurie',text]));
    """)


def test_names_in_ordinary_sentences():
    phrases = """
SunnyEuler is still running
SunnyEuler's test failed
SunnyEuler was here
SunnyEuler will check
SunnyEuler can help
SunnyEuler finished the job
SunnyEuler has three tasks
SunnyEuler looks busy
SunnyEuler just replied
SunnyEuler and I agree
SunnyEuler or QuietCurie?
SunnyEuler didn't answer
QuietCurie started first
QuietCurie needs more time
QuietCurie seems fine
QuietCurie sent a note
Web server is down
Web design is tricky
Web pages load slowly
Web requests failed
Web apps are fast
Web tools work here
We b, right?
We built a tool
SunnyEuler から連絡が来た
サニーオイラーさんから返事が来た
SunnyEuler って誰？
SunnyEuler だったよ
SunnyEuler と話した
SunnyEuler はまだ？
SunnyEuler が言ってたよ
SunnyEulerさんにも見せて
SunnyEulerさんの話です
SunnyEulerまで届いた？
SunnyEulerだと思う
SunnyEulerなら大丈夫
SunnyEuler確認して
サニーオイラーさん確認して
サニーオイラー直して
サニーオイラーって知ってる？
サニーオイラーより早い
サニーオイラーだね
サニーオイラーだけ残った
サニーオイラーから聞いた
サニーオイラーについて教えて
サニーオイラーで試した
サニーオイラーも来た
サニーオイラーへ伝えた
""".strip().splitlines()
    assert len(phrases) == 48
    cases = [(text, voice_names.address_names(text)) for text in phrases]
    run("mentions", CALL + """
      agents.Web={...agents.SunnyEuler,name:'Web'};
      panes.Web={session:'Web'};
      currentAgents.push(agents.Web);
      const cases=""" + json.dumps(cases, ensure_ascii=False) + """;
      for(const [text,address_names] of cases){
        await hearAndSend(text,{address_names});
      }
      assert.deepEqual(who(),cases.map(([text])=>['QuietCurie',text]));
      heard('休んで');
      for(const [text,address_names] of cases)heard(text,{address_names});
      emit({generation:generation(),hearing:1,sounds:'en'});
      assert.equal(get('voiceSounds').hidden,true);
      assert.equal(get('voiceTo')['data-on'],false);
      assert.equal(get('voiceStatus').textContent,'Resting');
      assert.deepEqual(toasts,[]);
      heard('オレリー再開');
      heard('SunnyEuler, check');
      await settle(100);
      assert.deepEqual(who().slice(cases.length),[['SunnyEuler','check']]);
    """)


def test_punctuation_after_name_is_not_a_message():
    run("punctuation", CALL + """
      for(const text of ['SunnyEuler, 。','SunnyEuler, !','SunnyEuler、 ！？…']){
        heard(text);
        await settle();
        assert.equal(front,'SunnyEuler');
        assert.equal(get('voiceStatus').textContent,'Listening');
        assert.deepEqual([sent,promptInput.value],[[],'']);
        assert.equal(toasts.length,1); // Only the first call changes recipients.
        assert.match(toasts[0],/repeat/i);
      }
    """)


def test_ja_wake_transcripts_and_ordinary_speech():
    run("wake words", CALL + """
      for(const text of ['ORRERY再会','ORRERY再開','ORRERY、再会','オレリー、再会',
                         'Orrery 再開。','オーレリー resume','Orrery saikai']){
        heard(text==='Orrery saikai'?'yasunde':'休んで');
        assert.equal(get('voiceStatus').textContent,'Resting');
        heard(text);
        assert.equal(get('voiceStatus').textContent,'Listening',text);
      }
      const ordinary=['ボス','坊主','再会','再開','resume','再会したい','また会おう',
        'オレリー','ORRERY','ORRERY再会の予定','ORRERY再開して','オレリー再開しよう',
        'ORRERY を再開','オレリーで再会','オレリー、再開の件','会話を再開',
        'Please resume','Orrery resume later','Can Orrery resume?','Orrery resumed'];
      for(const text of ordinary)await hearAndSend(text);
      assert.deepEqual(who(),ordinary.map(text=>['QuietCurie',text]));
      heard('休んで');
      for(const text of ordinary)heard(text);
      assert.equal(get('voiceStatus').textContent,'Resting');
      assert.match(get('voiceCaption').textContent,/Mic on.*Orrery saikai/);
      assert.deepEqual([front,sent.length,promptInput.value,toasts],['QuietCurie',ordinary.length,'',[]]);
    """, '{"oc-voice-language":"ja","oc-voice-follow-pane":"1"}')


def test_corrected_names_never_wake_a_resting_call():
    names = ["RedBell", "QuickPlanck"]
    pairs = [(raw, voice_names.correct(raw, names)[0]) for raw in ("Red Bull", "クイックプラン")]
    assert [name for _, name in pairs] == names
    run("near names", CALL + """
      for(const [raw,name] of """ + json.dumps(pairs, ensure_ascii=False) + """){
        currentAgents.push(agents[name]={...agents.QuietCurie,name});
        panes[name]={session:name};
        const previous=front;
        heard('休んで');
        heard(name,{heard_text:raw});
        heard('Private conversation');
        await settle();
        assert.equal(get('voiceStatus').textContent,'Resting');
        assert.deepEqual([front,sent,promptInput.value,toasts],[previous,[],'',[]]);
        heard('ORRERY再会');
        heard(name,{heard_text:raw});
        assert.equal(front,name);
        assert.equal(get('voiceTo').title,'You are talking to '+name);
        assert.match(toasts.pop(),/^Switched/);
        assert.deepEqual(sent,[]);
      }
    """)


def test_corrected_name_can_only_switch_without_a_message():
    run("corrected names", CALL + """
      for(const raw of ['サニオイラー','サニオイラーさん','サニオイラーさ','SunnyEular']){
        front='QuietCurie';tick();
        heard('SunnyEuler'+(raw.match(/さん?$/)?.[0]??''),{heard_text:raw});
        assert.equal(front,'SunnyEuler',raw);
        assert.equal(get('voiceStatus').textContent,'Listening');
      }
      front='QuietCurie';tick();
      heard('休んで');
      heard('SunnyEuler、確認して',{heard_text:'サニオイラー、確認して'});
      heard('SunnyEuler, hi',{heard_text:'SunnyEular, hi'});
      heard('SunnyEuler',{heard_text:undefined});
      heard('SunnyEulerさんから返事',{heard_text:'サニオイラーさんから返事'});
      assert.equal(get('voiceStatus').textContent,'Resting');
      heard('ORRERY再開');
      currentAgents.push({...agents.SunnyEuler});
      heard('SunnyEuler',{heard_text:'SunnyEular'});
      assert.deepEqual([front,sent,promptInput.value],['QuietCurie',[],'']);
    """)


def test_rest_transcription_variants():
    run("variants", CALL + """
      for(const text of ['オーレリー再開。','オレリー 再開','オレリ、再開！','Orrery, resume.']){
        heard('ポーズ。');
        heard('再開');
        assert.equal(get('voiceStatus').textContent,'Resting');
        assert.match(get('voiceCaption').textContent,/Mic on/);
        heard(text);
        assert.equal(get('voiceStatus').textContent,'Listening');
      }
      assert.deepEqual(sent,[]);
    """)


def test_thirty_spoken_names():
    roster = """SunnyEuler QuietCurie VioletKepler CopperMaxwell AshBell BlueBell AmberNoether
        OliveMendel RedPascal OrangeHooke PinkEinstein BlackFeynman PurpleDarwin BrownTesla
        WhiteGauss GreenBohr GoldFaraday GrayPlanck NavyNewton SilverPasteur CoralLinnaeus
        CrimsonArrhenius CyanLangmuir IndigoBoltzmann JadeOstwald RoseVesalius RubyGuericke
        SageFabre ScarletLeeuwenhoek TealTuring""".split()
    assert len(roster) == 30
    cases = []
    for name in roster:
        kana = voice_names.spoken(name)
        for form in (name, kana, kana + "さん", kana + "、確認して", name + ", hello",
                     kana + "さん確認して", kana + "確認して", name + " check"):
            cases.append([name, form, voice_names.address_names(form)])
    run("thirty", CALL + """
      const cases=""" + json.dumps(cases, ensure_ascii=False) + """;
      for(const [name] of cases){
        agents[name]={...agents.QuietCurie,name};
        panes[name]??={session:name};
      }
      global.currentAgents=Object.values(agents);
      for(const [name,text,address_names] of cases){
        front='BoldBohr';tick();
        const mark=Number(ws.sent.findLast(s=>String(s).startsWith('mark:')).slice(5));
        const count=sent.length;
        const ordinary=text.endsWith(' check')||text.endsWith('確認して')&&!text.includes('、');
        const body=ordinary?text:text.split(/[,、]/)[1]?.trim();
        if(body)await hearAndSend(text,{address_names,mark});
        else heard(text,{address_names,mark});
        assert.equal(front,ordinary?'BoldBohr':name,text);
        assert.deepEqual(who().slice(count),body?[[front,body]]:[],text);
        assert.deepEqual(toasts.splice(0),ordinary?[]:['Switched · Please repeat anything said during the switch'],text);
      }
    """)


def test_unopened_pane_keeps_recipient_and_rest():
    run("unopened", CALL + """
      delete panes.SunnyEuler;
      heard('SunnyEuler, check this');
      assert.equal(get('voiceCaption').textContent,'Not sent · Open SunnyEuler first');
      heard('pause');
      OrreryDemo.mask=text=>text.replace('SunnyEuler','Example');
      heard('SunnyEuler');
      assert.equal(toasts.at(-1),'Not sent · Open Example first');
      assert.equal(get('voiceStatus').textContent,'Resting');
      await settle();
      assert.deepEqual([front,sent,promptInput.value],['QuietCurie',[],'']);
    """)


def test_spoken_change_without_following():
    run("fixed", CALL + """
      promptRecipients.names=['QuietCurie'];
      heard('pause');heard('QuietCurie');
      assert.equal(get('voiceStatus').textContent,'Listening');
      heard('SunnyEuler, pinned');
      assert.equal(front,'QuietCurie');
      promptRecipients.names=[];
      heard('SunnyEuler, report');
      await settle(120);
      assert.deepEqual(who(),[['SunnyEuler','report']]);
      click('Dict');
      heard('pause');
      assert.equal(promptInput.value,'pause');
    """, '{"oc-voice-follow-pane":"0"}')


def test_spoken_peer_address():
    run("peer", CALL + """
      const agent={name:'FarFermi',running:true,isLocal:false,program:'claude',agent_id:9,peer_id:'peer',mail_instance_id:'a'};
      const tab={name:agent.name,machine:'peer',key:'FarFermi@peer',agent};
      global.peerLatestSnapshot={agents:[agent]};
      global.remoteTabForParty=()=>tab;
      global.peerAgentId=id=>id;
      global.voicePeerIdentity=()=>({mail_instance_id:'a',mail_agent_id:9});
      global.remoteVocabulary=()=>({program:'claude'});
      global.openRemoteAgentTab=()=>{remoteTabs.set(tab.key,tab);front=tab.key};
      global.activeRemoteTab=()=>remoteTabs.get(front);
      global.acquireRemoteTerminalSession=async()=>({cap:{steer:true}});
      const received=[];
      global.relayRemotePrompt=async(t,o)=>{
        received.push([t.key,o.draft.split(' [Voice ')[0],o.identity.mail_agent_id]);
        return {ok:true,bodyText:o.draft};
      };
      global.fetch=async()=>({ok:true,json:async()=>({ok:true,agent:'FarFermi',provider:'claude',events:[]})});
      heard('FarFermi, Hello.');
      await settle(120);
      assert.deepEqual(received,[[tab.key,'Hello.',9]]);
      heard('pause');
      heard('QuietCurie');
      assert.equal(front,'QuietCurie');
      assert.deepEqual(sent,[]);
    """)


def test_rejected_addresses_and_mentions():
    run("names", CALL + """
      currentAgents.push({name:'Web'});
      heard('Website status');
      await settle(100);
      assert.deepEqual(who(),[['QuietCurie','Website status']]);
      sent.length=0;
      for(const text of ['SunnyEuler','SunnyEuler, hi']){
        agents.SunnyEuler.running=false;
        const count=toasts.length;
        heard(text);
        assert.equal(toasts.length,count+1);
        assert.match(toasts.at(-1),/Not sent/);
      }
      agents.SunnyEuler.running=true;
      heard('SunnyEuler, hi',{heard_text:'SunnyEular, hi'});
      await settle(100);
      heard('ロイヤルオイラー、質問',{address_names:['QuietCurie','SunnyEuler']});
      assert.equal(front,'QuietCurie');
      heard('SunnyEuler に頼んで');
      await settle(100);
      assert.deepEqual(who(),[['QuietCurie','SunnyEuler, hi'],['QuietCurie','SunnyEuler に頼んで']]);
      heard('休んで');
      heard('SunnyEuler');
      assert.equal(front,'SunnyEuler');
      assert.equal(get('voiceStatus').textContent,'Listening');
    """)


def test_every_reply_is_read_with_the_name_of_its_agent():
    run("b", TWO + """
      // Replies of two agents may arrive in either order. Each change of agent is named.
      const all=spoken().join(' | ');
      assert.ok(['SunnyEuler. Tests passed. | QuietCurie. Old part. | Build passed.',
        'QuietCurie. Old part. | Build passed. | SunnyEuler. Tests passed.',
        'QuietCurie. Old part. | SunnyEuler. Tests passed. | QuietCurie. Build passed.'].includes(all),all);
    """)



FLOOR = """
      const to=()=>get('voiceTo').title.replace('You are talking to ',''),talking=()=>get('voiceTo')['data-on'];
      const now=()=>get('voiceNow').hidden?'':get('voiceNow').title.replace(' is speaking. Click to open','');
"""


def test_the_composer_names_both_sides():
    run("b", FLOOR + """
      quiet(1);
      assert.deepEqual([to(),now(),talking()],['QuietCurie','',false]);
      // The destination stays until the words that began in the old pane end.
      emit({generation:generation(),hearing:1});front='SunnyEuler';quiet(1);
      assert.deepEqual([to(),talking()],['QuietCurie',true]);
      emit({generation:generation(),hearing:null});quiet(1);
      assert.deepEqual([to(),talking()],['SunnyEuler',false]);
      front='QuietCurie';
    """ + TWO + """
      assert.equal(spoken().length,3);
      assert.deepEqual([to(),now()],['SunnyEuler','']);
    """)


def test_the_speaker_is_the_voice_being_read():
    run("b", FLOOR + """
      answers={QuietCurie:['Build passed.'],SunnyEuler:['Tests passed.']};
      say();quiet();front='SunnyEuler';say();quiet();
      recognize('Check the build','Check the tests').forEach(emit);await settle();
      const heard=[];
      for(let i=0;i<2;i++){
        tick();await settle(5);
        const text=spoken().at(-1);
        assert.ok(text.startsWith(now()+'. '),text+' / '+now());
        // The speaker changes nothing about where the words go.
        assert.deepEqual([to(),talking()],['SunnyEuler',false]);
        heard.push(now());
        if(i)get('voiceDock').onclick({target:null});else finish();
      }
      assert.deepEqual(heard.sort(),['QuietCurie','SunnyEuler']);
      // Interrupted: the voice is gone from the line at once.
      assert.equal(now(),'');
    """)



def test_dictation_can_take_over_while_a_reply_is_read():
    run("b", FLOOR + """
      answers={QuietCurie:['Build passed.']};
      say();quiet();recognize('Check the build').forEach(emit);await settle();
      tick();await settle(5);
      assert.equal(now(),'QuietCurie');
      click('Dict');
      assert.equal(get('voiceDict')['aria-pressed'],'true');
      assert.equal(get('voiceDock')['data-converse'],false);
    """)


@pytest.mark.parametrize("saved", ['{"oc-voice-language":"en"}', '{"oc-voice-language":"en","oc-voice-follow-pane":"0"}'])
def test_another_language_is_noted_once_and_never_switched(saved):
    run("language", """
      answers={QuietCurie:['Build passed.']};
      const shown=()=>get('voiceSounds').hidden===false&&get('voiceSoundsText').textContent;
      const languages=()=>ws.sent.filter(s=>/^language:/.test(s)).length,before=languages();
      const turn=async(text,note)=>{say();quiet();emit({generation:generation(),text,...marks(),...note});await settle(80);quiet();
        for(let i=0;i<4;i++){tick();await settle(5);finish();}};
      const marks=()=>{const m=ws.sent.filter(s=>/^mark:/.test(s)).at(-1);return m?{mark:+m.slice(5)}:{}};
      assert.ok(!shown());
      await turn('One',{sounds:'ja'});
      assert.equal(shown(),'日本語に聞こえます');
      assert.equal(get('voiceSoundsSwitch').textContent,'JA');
      assert.equal(get('voiceSoundsSwitch').hidden,false);
      // Only the reply is read. The next words take the notice away for good.
      assert.equal(spoken().length,1);assert.ok(spoken()[0].endsWith('Build passed.'));
      await turn('Two',{sounds:'ja'});
      assert.ok(!shown());assert.equal(get('voiceSoundsSwitch').hidden,true);
      assert.equal(spoken().length,2);assert.equal(languages(),before);
      emit({generation:generation(),text:'',unheard:true});
      assert.equal(get('voiceCaption').textContent,'Could not make that out. Please repeat.');
    """, saved)


def test_the_warning_switches_when_the_person_asks():
    run("language", """
      emit({generation:generation(),text:'',sounds:'ja'});
      get('voiceSoundsSwitch').onclick();
      assert.equal(ws.sent.at(-1),'language:ja');assert.equal(saved.get('oc-voice-language'),'ja');
      assert.equal(get('voiceSounds').hidden,true);
    """, '{"oc-voice-language":"en"}')


def test_turned_off_keeps_one_agent():
    run("off", """
      say();quiet();
      assert.ok(!ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')));
      front='SunnyEuler';say(1);
      assert.equal(get('voiceDict')['aria-pressed'],'true');
    """, '{"oc-voice-follow-pane":"0"}')


@pytest.mark.parametrize("follows", ["1", "0"])
def test_words_one_agent_refused_are_not_sent_to_another(follows):
    run("refused", """
      outcome='refused';say();quiet();recognize('Keep this').forEach(emit);await settle(80);
      assert.equal(promptInput.value,'Keep this');
      front='SunnyEuler';enter();
      assert.deepEqual([submitted,promptInput.value,notice()],[[],'Keep this',moved('QuietCurie','SunnyEuler')]);
      front='QuietCurie';enter();
      assert.deepEqual(submitted,[['QuietCurie','Keep this']]);
    """, '{"oc-voice-follow-pane":"%s"}' % follows)


DICTATION = """
      const text=value=>emit({generation:generation(),text:value}),end=()=>emit({generation:generation(),finished:true});
      const press=()=>{enter();end()},pointer=target=>on.pointerdown({target}),button={closest:()=>null};
      click('Dict');
"""
OLDER = """click('Close');global.fetch=async()=>({ok:true,json:async()=>({ticket:'sample'})});
      click('Start');await settle();emit({ready:'MLX'});click('Dict');"""


@pytest.mark.parametrize("words", [
    "promptBusy=true;say(10);promptBusy=false;",
    "promptFiles.pending=true;say(10);promptFiles.pending=false;",
    "say(10);text('Mine.');pointer(button);sendPrompt();end();submitted.length=0;now+=2000;say(10);",
    "pointer(button);say(10);",
    OLDER + "say(10);",
], ids=["during another send", "while a file is read", "after the send button", "right after a click", "older gateway"])
def test_dictated_words_stay_with_the_agent_they_were_said_to(words):
    run("dictation", DICTATION + words + """
      front='SunnyEuler';quiet();text('Yours.');press();
      assert.deepEqual([submitted,promptInput.value,notice()],[[],'Yours.',moved('QuietCurie','SunnyEuler')]);
      front='QuietCurie';press();
      assert.deepEqual(submitted,[['QuietCurie','Yours.']]);
    """)


@pytest.mark.parametrize("when", [0, 1, 2], ids=["before either text", "between texts", "after both texts"])
def test_two_late_sentences_keep_the_pane_where_both_were_spoken(when):
    run("late dictation", DICTATION + """
      say(30);quiet(55);say(12);quiet(70);
      const words=recognize('One.','Two.'),when=%d;
      words.slice(0,when).forEach(emit);front='SunnyEuler';
      words.slice(when).forEach(emit);press();
      assert.deepEqual([submitted,promptInput.value,history,notice()],
        [[],'One.Two.',[],moved('QuietCurie','SunnyEuler')]);
      front='QuietCurie';press();
      assert.deepEqual(submitted,[['QuietCurie','One.Two.']]);
    """ % when)


@pytest.mark.parametrize("send", ["enter();", "pointer(button);sendPrompt({fromSendButton:true});"], ids=["Enter", "send button"])
def test_words_spoken_while_the_previous_send_waits_keep_their_recipient(send):
    run("during finish", DICTATION + """
      say(30);quiet(5);%s
      say(12);quiet(60);
      const [first,done,next]=recognize('One.','Two.');
      emit(first);emit(done);
      assert.deepEqual([submitted,promptInput.value],[[['QuietCurie','One.']],'']);
      front='SunnyEuler';emit(next);press();
      assert.deepEqual([submitted,promptInput.value,notice()],
        [[['QuietCurie','One.']],'Two.',moved('QuietCurie','SunnyEuler')]);
      front='QuietCurie';press();
      assert.deepEqual(submitted,[['QuietCurie','One.'],['QuietCurie','Two.']]);
    """ % send)


def test_the_send_button_still_waits_for_words_spoken_before_the_click():
    run("before the button", DICTATION + """
      say(30);quiet(55);say(12);quiet(70);
      const [one,two]=recognize('One.','Two.');
      emit(one);pointer(button);sendPrompt({fromSendButton:true});
      assert.deepEqual([submitted,ws.sent.at(-1)],[[],'finish']);
      emit(two);end();
      assert.deepEqual(submitted,[['QuietCurie','One.Two.']]);
    """)


def test_a_sound_in_another_pane_just_before_late_words_does_not_choose_the_recipient():
    run("one recording", DICTATION + """
      say(30);quiet(72);front='SunnyEuler';say(7);quiet(10);
      front='QuietCurie';say(7);
      const [first]=recognize('First.');
      emit(first);say(7);quiet(60);from=0;
      // Replay the same frames, delivering only the second result this time.
      const [,late]=recognize('First.','Late.');
      emit(late);
      for(front of ['QuietCurie','SunnyEuler']){
        press();
        assert.deepEqual([submitted,promptInput.value,history],[[],'First.Late.',[]]);
        assert.ok(notice().includes('click the text box'));
      }
      front='QuietCurie';pointer(promptInput);press();
      assert.deepEqual(submitted,[['QuietCurie','First.Late.']]);
    """)


def test_a_late_second_sentence_goes_to_history_with_the_first():
    run("two then one", DICTATION + """
      say(30);quiet(55);say(12);quiet(70);front='SunnyEuler';say(12);quiet(60);
      recognize('One.','Two.','Three.').forEach(emit);press();
      assert.deepEqual([submitted,history,promptInput.value],[[['SunnyEuler','Three.']],['One.Two.'],'']);
    """)


def test_a_late_sentence_for_another_pane_cancels_the_waiting_send():
    run("changed while waiting", DICTATION + """
      say(30);quiet(55);front='SunnyEuler';say(12);quiet(60);
      front='QuietCurie';enter();recognize('One.','Two.').forEach(emit);
      assert.deepEqual([submitted,history,promptInput.value,notice()],
        [[],['One.'],'Two.',moved('SunnyEuler','QuietCurie')]);
      front='SunnyEuler';press();
      assert.deepEqual(submitted,[['SunnyEuler','Two.']]);
    """)


@pytest.mark.parametrize("choose", ["pointer(promptInput);", "promptInput.listeners.beforeinput();"], ids=["click", "edit"])
def test_choosing_a_pane_also_claims_the_words_still_to_come(choose):
    run("choose during recognition", DICTATION + """
      say(30);quiet(55);say(12);quiet(70);
      const [one,two]=recognize('One.','Two.');
      emit(one);front='SunnyEuler';%s
      emit(two);press();
      assert.deepEqual([submitted,history,notice()],[[['SunnyEuler','One.Two.']],[],null]);
    """ % choose)


@pytest.mark.parametrize("chosen", ["QuietCurie", "SunnyEuler"])
def test_late_words_without_a_clear_recipient_wait_for_a_choice(chosen):
    # A peer may not understand marks. Either sound could have been a noise.
    run("unmarked", DICTATION + """
      say(12);quiet(55);front='SunnyEuler';say(12);quiet(60);
      recognize('','Late.').forEach(emit);
      for(front of ['QuietCurie','SunnyEuler']){
        press();
        assert.deepEqual([submitted,promptInput.value,history],[[],'Late.',[]]);
        assert.equal(notice(),`Not sent. You switched agents after speaking. To send to ${front}, click the text box, then press Enter.`);
      }
      front='%s';pointer(promptInput);press();
      assert.deepEqual([submitted,notice()],[[[front,'Late.']],null]);
      assert.ok(!ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')));
    """ % chosen, '{"oc-voice-machine":"peer"}')


@pytest.mark.parametrize("older", [False, True], ids=["peer", "no finish"])
@pytest.mark.parametrize("send", ["enter();", "sendPrompt({fromSendButton:true});"], ids=["Enter", "button"])
def test_two_unmarked_sentences_keep_separate_drafts(older, send):
    run("separate late words", DICTATION + (OLDER if older else "") + """
      say(12);quiet(50);front='SunnyEuler';say(12);quiet(60);
      recognize('For A.','For B.').forEach(emit);
      assert.deepEqual([history,promptInput.value],[['For A.'],'For B.']);
      pointer(promptInput);%s
      assert.equal(ws.sent.includes('finish'),%s);
      if(ws.sent.includes('finish')){assert.deepEqual(submitted,[]);end();}
      assert.deepEqual(submitted,[['SunnyEuler','For B.']]);
      assert.ok(!ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')));
    """ % (send, json.dumps(not older)), '{"oc-voice-machine":"peer"}')


@pytest.mark.parametrize("keep", [
    "promptInput.listeners.beforeinput();promptInput.value+=' Edit.';",
    "promptFiles.entries.push({name:'sample.png'});",
    "promptFiles.pending=true;",
    "global.readerReply={hasReference:true};",
], ids=["edit", "attachment", "pending", "reference"])
def test_two_unmarked_results_leave_a_protected_draft_in_place(keep):
    run("protected late words", DICTATION + """
      say(12);quiet(55);front='SunnyEuler';say(12);quiet(60);
      const [one,two]=recognize('For A.','For B.');
      front='QuietCurie';emit(one);%s
      const before=promptInput.value,files=JSON.stringify([promptFiles,readerReply]);
      front='SunnyEuler';emit(two);enter();
      assert.deepEqual([history,submitted,promptInput.value],[[],[],before+'For B.']);
      assert.equal(JSON.stringify([promptFiles,readerReply]),files);
    """ % keep, '{"oc-voice-machine":"peer"}')


@pytest.mark.parametrize("words", ["'','Late.'", "'Late.',''"], ids=["noise first", "noise last"])
def test_one_unmarked_result_cannot_finish_a_send_to_either_possible_pane(words):
    run("noise during finish", DICTATION + """
      say(12);quiet(55);front='SunnyEuler';say(12);quiet(60);
      front='QuietCurie';enter();recognize(%s).forEach(emit);
      assert.deepEqual([history,submitted,promptInput.value],[[],[],'Late.']);
      front='SunnyEuler';enter();assert.deepEqual(submitted,[]);
      pointer(promptInput);front='QuietCurie';pointer(promptInput);
      front='SunnyEuler';enter();assert.deepEqual(submitted,[]);
      front='QuietCurie';press();
      assert.deepEqual(submitted,[['QuietCurie','Late.']]);
    """ % words, '{"oc-voice-machine":"peer"}')


def test_claiming_the_first_unmarked_result_does_not_join_two_panes():
    run("choose between results", DICTATION + """
      say(12);quiet(55);front='SunnyEuler';say(12);quiet(60);
      const [one,two]=recognize('For A.','For B.');
      emit(one);pointer(promptInput);enter();
      assert.deepEqual([submitted,ws.sent.at(-1)],[[],'finish']);
      emit(two);end();
      assert.deepEqual([history,submitted],[['For A.'],[['SunnyEuler','For B.']]]);
    """, '{"oc-voice-machine":"peer"}')


def test_a_late_end_of_hearing_does_not_discard_a_later_sentence():
    run("late end of hearing", DICTATION + """
      say(12);quiet(80);say(12);quiet(80);
      const [one,two]=recognize('One.','Two.');
      emit({generation:generation(),hearing:one.mark});emit(one);
      front='SunnyEuler';emit({generation:generation(),hearing:null});emit(two);press();
      assert.deepEqual([submitted,promptInput.value,history,notice()],
        [[],'One.Two.',[],moved('QuietCurie','SunnyEuler')]);
    """)


@pytest.mark.parametrize("finish", [False, True], ids=["cancel", "finish"])
def test_comment_voice_keeps_its_own_last_words_off_the_composer(finish):
    run("comment destination", """
      click('Close');promptInput.value='Draft.';
      const words=[],released=[],sink={canAccept:()=>true,insert:t=>words.push(t),onRelease:b=>released.push(b)};
      const voice=global.OrreryVoiceInput,finish=%s;
      assert.equal(voice.startComment(sink),true);await settle();emit({ready:'MLX'});
      say(12);quiet(55);front='SunnyEuler';say(12);quiet(60);
      assert.ok(!ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')));
      voice.releaseComment(sink,finish);
      assert.equal(ws.sent.includes('finish'),finish);
      emit({generation:0,text:'Last.'});emit({generation:0,finished:true});emit({generation:0,text:'Too late.'});
      assert.deepEqual([words,released],[finish?['Last.']:[],[!finish]]);
      assert.deepEqual([promptInput.value,history,submitted],['Draft.',[],[]]);
    """ % json.dumps(finish), "{}")


@pytest.mark.parametrize("older,early", [(False, False), (True, False), (False, True)],
                         ids=["peer", "no finish", "click between results"])
def test_unmarked_pair_after_a_spoken_draft_keeps_both_earlier_sentences_together(older, early):
    run("late continuation", DICTATION + (OLDER if older else "") + """
      say(12);quiet();recognize('First.').forEach(emit);
      assert.equal(promptInput.value,'First.');
      say(12);quiet(50);front='SunnyEuler';say(12);quiet(60);
      const [one,two]=recognize('More.','For B.'),early=%s;
      emit(one);
      if(early){pointer(promptInput);enter();}
      emit(two);
      const draft=promptInput.value;
      if(!early){pointer(promptInput);enter();}
      if(ws.sent.includes('finish'))end();
      assert.deepEqual([history,draft,submitted],[['First.More.'],'For B.',[['SunnyEuler','For B.']]]);
      assert.ok(!ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')));
    """ % json.dumps(early), '{"oc-voice-machine":"peer"}')


@pytest.mark.parametrize("protect", [
    "promptInput.listeners.beforeinput();promptInput.value+=' Edit.';",
    "promptFiles.entries.push({name:'sample.png'});",
    "promptFiles.pending=true;",
    "global.readerReply={hasReference:true};",
], ids=["edit", "attachment", "pending", "reference"])
def test_unmarked_pair_after_a_protected_draft_leaves_it_intact(protect):
    run("protected continuation", DICTATION + """
      say(12);quiet();recognize('First.').forEach(emit);%s
      const before=promptInput.value,files=JSON.stringify([promptFiles,readerReply]);
      say(12);quiet(50);front='SunnyEuler';say(12);quiet(60);
      recognize('More.','For B.').forEach(emit);press();
      assert.deepEqual([history,submitted,promptInput.value],[[],[],before+'More.For B.']);
      assert.equal(JSON.stringify([promptFiles,readerReply]),files);
    """ % protect, '{"oc-voice-machine":"peer"}')


@pytest.mark.parametrize("words", ["'','Late.'", "'Late.',''"], ids=["noise first", "noise last"])
def test_unmarked_pair_after_a_spoken_draft_with_only_one_result_still_waits(words):
    run("uncertain continuation", DICTATION + """
      say(12);quiet();recognize('First.').forEach(emit);
      say(12);quiet(50);front='SunnyEuler';say(12);quiet(60);
      recognize(%s).forEach(emit);
      for(front of ['QuietCurie','SunnyEuler']){
        press();
        assert.deepEqual([history,submitted,promptInput.value],[[],[],'First.Late.']);
        assert.ok(notice().includes('click the text box'));
      }
    """ % words, '{"oc-voice-machine":"peer"}')


@pytest.mark.parametrize("pause", [0, 50], ids=["no silence", "after silence"])
@pytest.mark.parametrize("sound", [
    "say(5);", "say(6);", "say(3);", "say(1);quiet(2);say(2);", "say(2);quiet(49);say(1);",
], ids=["five", "six", "three", "split", "before the next turn"])
def test_short_second_sentence_after_a_click_keeps_its_recipient(sound, pause):
    run("short answer", DICTATION + """
      say(12);enter();recognize('First.').forEach(emit);
      assert.deepEqual(submitted,[['QuietCurie','First.']]);
      quiet(%d);pointer(button);%s quiet();
      // Replay both turns, including the first mark and finish.
      from=0;
      const [,,answer]=recognize('First.','Yes.');
      emit(answer);press();
      assert.deepEqual([submitted,promptInput.value,notice()],
        [[['QuietCurie','First.'],['QuietCurie','Yes.']],'',null]);
    """ % (pause, sound))


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_a_short_answer_that_arrives_after_a_switch_stays_in_the_original_pane(machine):
    run("short answer after switching", DICTATION + """
      pointer(button);say(5);front='SunnyEuler';quiet();
      recognize('Yes.').forEach(emit);press();
      assert.deepEqual([submitted,promptInput.value,notice()],[[],'Yes.',moved('QuietCurie','SunnyEuler')]);
      front='QuietCurie';press();
      assert.deepEqual(submitted,[['QuietCurie','Yes.']]);
    """, json.dumps({"oc-voice-machine": machine}))


def test_a_finish_reply_does_not_clear_the_start_of_the_next_answer():
    run("during finish", DICTATION + """
      say(12);enter();pointer(button);say(2);recognize('First.').forEach(emit);
      say(1);quiet();from=0;
      const [,,answer]=recognize('First.','Yes.');
      emit(answer);press();
      assert.deepEqual(submitted,[['QuietCurie','First.'],['QuietCurie','Yes.']]);
    """)


def test_a_short_answer_after_a_full_pause_starts_a_new_draft():
    run("after a pause", DICTATION + """
      say(12);quiet(50);front='SunnyEuler';pointer(button);say(5);quiet();
      recognize('First.','Yes.').forEach(emit);press();
      assert.deepEqual([submitted,history],[[['SunnyEuler','Yes.']],['First.']]);
    """)


def test_two_noises_separated_by_a_full_pause_do_not_count_as_speech():
    run("two noises", DICTATION + """
      const start=ws.sent.length;
      pointer(button);say(2);quiet(50);say(1);quiet();
      assert.deepEqual(recognize(),[]);
      assert.ok(!ws.sent.slice(start).some(s=>typeof s==='string'&&s.startsWith('mark:')));
      promptInput.value='Typed.';enter();
      assert.deepEqual(submitted,[['QuietCurie','Typed.']]);
    """)


@pytest.mark.parametrize("first,second", [(2, 1), (5, 5), (5, 6)])
def test_short_sounds_in_two_panes_with_one_result_wait_for_a_choice(first, second):
    run("two possible recipients", DICTATION + """
      pointer(button);say(%d);quiet(5);front='SunnyEuler';say(%d);quiet();
      recognize('Yes.').forEach(emit);
      for(front of ['SunnyEuler','QuietCurie']){
        press();
        assert.deepEqual([submitted,promptInput.value],[[],'Yes.']);
        assert.ok(notice().includes('click the text box'));
      }
      pointer(promptInput);press();
      assert.deepEqual(submitted,[['QuietCurie','Yes.']]);
    """ % (first, second))


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_speech_in_the_same_pane_after_a_click_cannot_be_reassigned(machine):
    check_speech_after_a_click(machine, "say(5);")


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_split_speech_in_the_same_pane_after_a_click_cannot_be_reassigned(machine):
    check_speech_after_a_click(machine, "say(2);quiet(5);say(1);")


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
@pytest.mark.parametrize("sounds", [
    "front='SunnyEuler';say(6);quiet(5);front='QuietCurie';say(2);quiet(5);say(1);",
    "pointer(button);say(5);quiet(49);front='SunnyEuler';say(6);quiet(5);front='QuietCurie';say(2);quiet(5);say(1);",
    "pointer(button);say(5);quiet(49);say(2);quiet(5);front='SunnyEuler';say(6);quiet(5);front='QuietCurie';say(1);",
    "say(1);quiet(5);pointer(button);say(2);quiet(49);front='SunnyEuler';say(6);",
    "say(1);quiet(5);front='BoldBohr';say(2);quiet(5);front='SunnyEuler';say(6);",
], ids=["second pane in pieces", "back after the click", "count completed later", "noise before the click", "two other panes"])
def test_speech_in_pieces_in_another_pane_makes_the_recipient_unclear(sounds, machine):
    check_unclear_recipient(machine, sounds)


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
@pytest.mark.parametrize("sounds", [
    "pointer(button);quiet(49);say(5);pointer(button);front='SunnyEuler';quiet(49);say(20);",
    "say(20);quiet(10);pointer(button);say(3);front='SunnyEuler';quiet(4);say(20);",
    "say(20);quiet(10);pointer(button);say(3);front='SunnyEuler';say(20);",
    "pointer(button);say(5);quiet(30);front='SunnyEuler';quiet(19);" + "say(2);quiet(1);" * 3,
], ids=["an answer a second later", "a short gap after the switch", "no gap after the switch", "noise in the next pane"])
def test_a_sound_near_a_click_does_not_choose_the_recipient(sounds, machine):
    check_unclear_recipient(machine, sounds)


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_words_that_go_on_during_a_switch_do_not_stop_the_next_sentence(machine):
    run("still speaking", DICTATION + """
      say(30);pointer(button);front='SunnyEuler';say(5);quiet(2);say(5);quiet(60);say(20);quiet();
      recognize('Mine.','Yours.').forEach(emit);press();
      assert.deepEqual([submitted,history,notice()],[[['SunnyEuler','Yours.']],['Mine.'],null]);
    """, json.dumps({"oc-voice-machine": machine}))


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_the_sound_of_a_click_may_go_on_during_the_switch(machine):
    run("click during a switch", DICTATION + """
      pointer(button);say(3);front='SunnyEuler';say(2);quiet(49);say(20);quiet();
      recognize('Yours.').forEach(emit);press();
      assert.deepEqual([submitted,notice()],[[['SunnyEuler','Yours.']],null]);
    """, json.dumps({"oc-voice-machine": machine}))


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
@pytest.mark.parametrize("start", [
    DICTATION + "say(6);click('Close');now+=3000;click('Start');await settle();emit({ready:'MLX'});from=0;",
    "say(6);" + DICTATION,
], ids=["a new recording", "Dictation after Converse"])
def test_speech_before_a_restart_does_not_go_on_after_it(start, machine):
    run("speech before a restart", start + """
      pointer(button);say(2);front='SunnyEuler';quiet(4);say(20);quiet();
      recognize('Yours.').forEach(emit);front='QuietCurie';press();
      assert.deepEqual([submitted,promptInput.value,notice()],[[],'Yours.',moved('SunnyEuler','QuietCurie')]);
      front='SunnyEuler';press();
      assert.deepEqual(submitted,[['SunnyEuler','Yours.']]);
    """, json.dumps({"oc-voice-machine": machine}))


@pytest.mark.parametrize("texts", ["'','For the first pane.'", "'これの','For the first pane.'"],
                         ids=["no words", "unfinished"])
def test_an_earlier_sentence_with_the_same_mark_does_not_hide_the_change(texts):
    check_unclear_recipient("", "say(6);quiet(50);say(6);quiet(5);front='SunnyEuler';say(6);", texts)


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_a_brief_noise_before_the_switch_does_not_stop_the_next_words(machine):
    run("brief noise", DICTATION + """
      pointer(button);say(2);front='SunnyEuler';quiet(5);say(10);quiet();
      recognize('Yours.').forEach(emit);press();
      assert.deepEqual([submitted,notice()],[[['SunnyEuler','Yours.']],null]);
    """, json.dumps({"oc-voice-machine": machine}))


def test_a_click_in_the_text_box_also_covers_the_rest_of_the_sentence():
    run("choose while speaking", DICTATION + """
      say(6);front='SunnyEuler';pointer(promptInput);quiet(5);say(6);quiet();
      recognize('Yours.').forEach(emit);press();
      assert.deepEqual([submitted,notice()],[[['SunnyEuler','Yours.']],null]);
    """)


CLAIMED = DICTATION + """
      say(6);quiet();recognize('One.').forEach(emit);
      say(6);quiet(5);front='SunnyEuler';say(6);quiet();
      recognize('Two.').forEach(emit);pointer(promptInput);now+=2000;
"""


@pytest.mark.parametrize("machine", ["", "peer"], ids=["local", "peer"])
def test_a_draft_claimed_with_a_click_does_not_take_words_for_another_pane(machine):
    run("claimed draft", CLAIMED + """
      front='QuietCurie';say(6);quiet();recognize('For the first pane.').forEach(emit);
      front='SunnyEuler';press();
      assert.deepEqual([submitted,history,promptInput.value,notice()],
        [[],['One.Two.'],'For the first pane.',moved('QuietCurie','SunnyEuler')]);
      front='QuietCurie';press();
      assert.deepEqual(submitted,[['QuietCurie','For the first pane.']]);
    """, json.dumps({"oc-voice-machine": machine}))


def test_a_draft_claimed_with_a_click_still_takes_more_words_for_the_same_pane():
    run("more words for a claimed draft", CLAIMED + """
      say(6);quiet();recognize('Three.').forEach(emit);press();
      assert.deepEqual([submitted,history,notice()],[[['SunnyEuler','One.Two.Three.']],[],null]);
    """)


def check_speech_after_a_click(machine, again):
    check_unclear_recipient(machine, "pointer(button);say(5);quiet(49);" + again +
                            "front='SunnyEuler';quiet(49);say(6);")


def check_unclear_recipient(machine, sounds, texts="'For the first pane.'"):
    run("unclear recipient", DICTATION + """
      %s quiet();
      // Every pause is shorter than END. Turns returns a single result.
      const words=recognize(%s);
      assert.equal(words.length,1);
      assert.equal(words[0].mark!==undefined,%s);
      emit(words[0]);
      for(front of ['SunnyEuler','QuietCurie']){
        press();
        assert.deepEqual([submitted,promptInput.value],[[],'For the first pane.']);
        assert.ok(notice().includes('click the text box'));
      }
      pointer(promptInput);press();
      assert.deepEqual(submitted,[['QuietCurie','For the first pane.']]);
    """ % (sounds, texts, json.dumps(not machine)), json.dumps({"oc-voice-machine": machine}))


def test_the_sound_of_a_click_is_not_speech_to_an_agent():
    run("click", DICTATION + """
      pointer(button);say(5);quiet(5);front='SunnyEuler';now+=2000;say(10);text('Yours.');press();
      assert.deepEqual(submitted,[['SunnyEuler','Yours.']]);
    """)


def test_a_noise_on_an_older_gateway_does_not_stop_another_draft():
    """That gateway never says that a sound brought no words."""
    run("noise", DICTATION + OLDER + """
      say(10);front='SunnyEuler';promptInput.value='From the history';enter();
      assert.deepEqual(submitted,[['SunnyEuler','From the history']]);
    """)
def test_dictation_in_another_pane_moves_previous_spoken_draft_to_history():
    run("separate dictation drafts", """
      click('Dict');
      const dictate=(text)=>{say(10);quiet();emit({generation:generation(),text});emit({generation:generation(),finished:true});};
      dictate('For A.');
      assert.equal(promptInput.value,'For A.');
      dictate('More.');
      assert.deepEqual([promptInput.value,history],['For A.More.',[]]);
      front='SunnyEuler';
      dictate('For B.');
      assert.equal(promptInput.value,'For B.');
      assert.deepEqual(history,['For A.More.']);
      await settle();
      assert.equal(toasts.at(-1),'Previous draft saved · ↑ recalls it');
      assert.ok(!/QuietCurie|SunnyEuler/.test(toasts.at(-1)));
      enter();
      assert.deepEqual(submitted,[['SunnyEuler','For B.']]);
    """, "{}")


@pytest.mark.parametrize("reason", ["edited", "typed", "attached", "pending", "reference"])
def test_non_plain_draft_is_not_moved_by_dictation_in_another_pane(reason):
    setup = {
        "edited": "dictate('For A.');promptInput.value='For A. edit';promptInput.listeners.beforeinput();",
        "typed": "promptInput.value='Typed';",
        "attached": "dictate('For A.');promptFiles.entries.push({name:'a.png'});",
        "pending": "dictate('For A.');promptFiles.pending=true;",
        "reference": "dictate('For A.');global.readerReply={hasReference:true};",
    }[reason]
    block = "" if reason == "typed" else """
      enter();
      assert.deepEqual(submitted,[]);
      assert.equal(notice(),moved('QuietCurie','SunnyEuler'));
    """
    run("keep non-plain draft", """
      click('Dict');
      const dictate=(text)=>{say(10);quiet();emit({generation:generation(),text});emit({generation:generation(),finished:true});};
      %s
      front='SunnyEuler';
      dictate('For B.');
      assert.deepEqual(history,[]);
      assert.ok(promptInput.value.includes('%s'));
      assert.ok(promptInput.value.includes('For B.'));
      %s
    """ % (setup, "Typed" if reason == "typed" else "For A.", block), "{}")


def test_converse_returned_words_from_another_pane_move_previous_spoken_draft_to_history():
    run("separate converse drafts", """
      outcome='refused';
      say();quiet();recognize('Keep A').forEach(emit);await settle(80);
      assert.equal(promptInput.value,'Keep A');
      front='SunnyEuler';
      say();quiet();recognize('Keep B').forEach(emit);await settle(80);
      assert.equal(promptInput.value,'Keep B');
      assert.deepEqual(history,['Keep A']);
      assert.equal(toasts.at(-1),'Previous draft saved · ↑ recalls it');
      assert.ok(!/QuietCurie|SunnyEuler/.test(toasts.at(-1)));
      enter();
      assert.deepEqual(submitted,[['SunnyEuler','Keep B']]);
    """, "{}")


def test_converse_returned_words_do_not_move_hand_edited_draft():
    run("converse keeps edited draft", """
      outcome='refused';
      say();quiet();recognize('Keep A').forEach(emit);await settle(80);
      promptInput.value='Keep A edit';promptInput.listeners.beforeinput();
      front='SunnyEuler';
      say();quiet();recognize('Keep B').forEach(emit);await settle(80);
      assert.deepEqual(history,[]);
      assert.equal(promptInput.value,'Keep A edit Keep B');
      enter();
      assert.deepEqual([submitted,notice()],[[],moved('QuietCurie','SunnyEuler')]);
    """, "{}")


def test_typed_draft_extended_by_speech_is_not_moved_in_another_pane():
    run("typed plus speech stays", """
      const base=generation()+1;
      click('Dict');ws.sent.length=0;
      generation=()=>base+ws.sent.filter(s=>['playback','barge_in','playback_end'].includes(s)).length;
      const dictate=(text)=>{say(10);quiet();emit({generation:generation(),text});emit({generation:generation(),finished:true});};
      promptInput.value='Typed';
      dictate(' more.');
      assert.equal(promptInput.value,'Typed more.');
      front='SunnyEuler';
      dictate('For B.');
      assert.deepEqual(history,[]);
      assert.ok(promptInput.value.includes('Typed more.'));
      assert.ok(promptInput.value.includes('For B.'));
      enter();
      assert.deepEqual([submitted,notice()],[[],moved('QuietCurie','SunnyEuler')]);
    """, "{}")


def test_send_button_waiting_for_recognition_does_not_swap_and_send_another_draft():
    run("send button waits safely", """
      const base=generation()+1;
      click('Dict');ws.sent.length=0;
      generation=()=>base+ws.sent.filter(s=>['playback','barge_in','playback_end'].includes(s)).length;
      const dictate=(text)=>{say(10);quiet();emit({generation:generation(),text});emit({generation:generation(),finished:true});};
      dictate('For A.');
      front='SunnyEuler';
      say(10);
      sendPrompt();
      assert.equal(ws.sent.filter(s=>s==='finish').length,0);
      assert.equal(notice(),moved('QuietCurie','SunnyEuler'));
      emit({generation:generation(),text:'For B.'});
      emit({generation:generation(),finished:true});
      assert.deepEqual(submitted,[]);
      assert.equal(promptInput.value,'For B.');
      assert.deepEqual(history,['For A.']);
      assert.equal(notice(),null);
    """, "{}")


def test_single_agent_converse_keeps_words_it_cannot_send():
    run("single converse keeps words", """
      global.pendingAgentAction=()=>'Restarting';
      say();quiet();recognize('Do not lose me').forEach(emit);await settle(80);
      assert.equal(promptInput.value,'Do not lose me');
      assert.equal(get('voiceDict')['aria-pressed'],'true');
      front='SunnyEuler';enter();
      assert.deepEqual([submitted,notice()],[[],moved('QuietCurie','SunnyEuler')]);
    """, '{"oc-voice-follow-pane":"0"}')
    run("single converse saves words when editor busy", """
      promptInput.value='Existing';
      global.pendingAgentAction=()=>'Restarting';
      say();quiet();recognize('Do not lose me').forEach(emit);await settle(80);
      assert.equal(promptInput.value,'Existing');
      assert.deepEqual(history,['Do not lose me']);
      assert.equal(toasts.at(-1),'Unsent speech saved · ↑ recalls it');
    """, '{"oc-voice-follow-pane":"0"}')


@pytest.mark.parametrize("leave", ["click('Dict');", "click('Close');", "panes.QuietCurie=null;tick();"])
def test_words_waiting_for_the_agent_are_kept_when_the_call_ends(leave):
    run("waiting words", """
      agents.QuietCurie.act_state='work';global.STEER_PROGRAMS=new Set();
      say();quiet();recognize('Still waiting.').forEach(emit);await settle();
      assert.deepEqual([sent,promptInput.value],[[],'']);
      %s await settle();
      assert.deepEqual([sent,promptInput.value],[[],'Still waiting.']);
    """ % leave, '{"oc-voice-follow-pane":"0"}')


@pytest.mark.parametrize("status,kept", [
    ("refused", "On its way."), ("unsubmitted", "On its way."), ("accepted", ""), ("unknown", ""),
])
def test_words_refused_after_the_call_ended_are_kept(status, kept):
    run("refused late", """
      let answer;global.sendPreparedPrompt=()=>new Promise(done=>{answer=done});
      say();quiet();recognize('On its way.').forEach(emit);await settle(80);
      assert.ok(answer);panes.QuietCurie=null;tick();
      answer([{status:'%s'}]);await settle();
      assert.equal(promptInput.value,'%s');
    """ % (status, kept), '{"oc-voice-follow-pane":"0"}')


@pytest.mark.parametrize("files,editor,saved", [("[]", "", ["Far away."]), ("[{}]", "Far away.", [])])
def test_words_refused_late_by_another_computer_are_kept(files, editor, saved):
    run("refused late by another computer", """
      click('Dict');await settle();
      const tab={name:'FarFermi',machine:'peer',key:'FarFermi@peer',agent:{name:'FarFermi',running:true,program:'claude',agent_id:9,peer_id:'peer'}};
      global.peerAgentId=id=>id;global.voicePeerIdentity=()=>({mail_instance_id:'a'});
      global.remoteVocabulary=()=>({program:'claude'});
      global.activeRemoteTab=()=>tab;remoteTabs.set(tab.key,tab);front=tab.key;
      let answer;global.acquireRemoteTerminalSession=async()=>({cap:{steer:true}});
      global.relayRemotePrompt=()=>new Promise(done=>{answer=done});
      global.fetch=async()=>({ok:true,json:async()=>({ok:true,agent:'FarFermi',provider:'claude',events:[]})});
      click('Talk');emit({tts:'ready',epoch:generation()});await settle();
      emit({generation:generation(),text:'Far away.'});await settle(80);
      assert.ok(answer);promptFiles.entries=%s;click('Dict');
      answer({ok:false,committed:false});await settle();
      assert.deepEqual([promptInput.value,history],['%s',%s]);
    """ % (files, editor, saved), "{}")


SWITCH = """
      const switching=new Set(),busy={};
      global.keepsView=name=>switching.has(name);
      global.pendingAgentAction=name=>busy[name]||'';
      global.composerVocabulary=name=>({program:agents[name]?.program||''});
      global.STEER_PROGRAMS=new Set(['claude','codex','antigravity','dsh','hermes']);
      const delivered=[],original=sendPreparedPrompt;
      global.sendPreparedPrompt=(records,text)=>{
        delivered.push([records[0].target.incarnation,records[0].vocabulary.program,text.split(' [Voice ')[0]]);
        return original(records,text);
      };
      let opened=0;
      global.captureComposerTarget=(id=front)=>panes[id]?{paneId:id,pane:panes[id],session:id,socket:1,incarnation:'i'+opened}:null;
      const curie=agents.QuietCurie;
      Object.assign(curie,{mail_instance_id:'one',mail_agent_id:42});
      const talking=()=>get('voiceTalk')['aria-pressed']==='true';
      const speak=async words=>{say();quiet();recognize(words).forEach(emit);await settle(80);};
      const start=()=>{switching.add('QuietCurie');busy.QuietCurie='Restarting';};
      const close=()=>{curie.running=false;panes.QuietCurie=null;tick();quiet();};
      const open=changes=>{opened=1;panes.QuietCurie={session:'QuietCurie'};Object.assign(curie,{running:true},changes);
        switching.delete('QuietCurie');delete busy.QuietCurie;tick();quiet();emit({tts:'ready',epoch:generation()});};
      click('Dict');click('Talk');emit({tts:'ready',epoch:generation()});await settle();
"""


@pytest.mark.parametrize("follows", ["1", "0"])
@pytest.mark.parametrize("before,after", [
    ("claude", "codex"), ("codex", "antigravity"), ("antigravity", "dsh"), ("dsh", "hermes"), ("hermes", "claude"),
])
def test_a_call_goes_on_after_a_model_change(follows, before, after):
    run("model change", "agents.QuietCurie.program='%s';" % before + SWITCH + """
      await speak('Before.');
      assert.deepEqual(delivered,[['i0','%s','Before.']]);
      start();await speak('Meanwhile.');close();
      assert.equal(delivered.length,1);
      assert.equal(promptInput.value,'Meanwhile.');
      // The roster names the old model once more, and then the new one.
      open({});open({program:'%s',provider:'other'});
      assert.ok(talking());
      await speak('After.');
      assert.deepEqual(delivered.slice(1),[['i1','%s','After.']]);
      assert.equal(promptInput.value,'Meanwhile.');
    """ % (before, after, after), '{"oc-voice-follow-pane":"%s"}' % follows)


@pytest.mark.parametrize("reason,change", [
    ("another agent", "open({mail_agent_id:99});"),
    ("another computer's agent", "open({mail_instance_id:'two'});"),
    ("the change failed", "switching.clear();delete busy.QuietCurie;"),
    ("Exit", "switching.clear();busy.QuietCurie='Exiting';"),
    ("the person looks elsewhere", "front='SunnyEuler';open({});"),
    ("the person chose Dictation", "click('Dict');open({});"),
])
def test_a_call_returns_only_to_the_same_agent(reason, change):
    run(reason, SWITCH + """
      start();await speak('Keep me.');close();
      %s
      for(let i=0;i<3;i++){quiet();now+=6000;}
      assert.ok(!talking());
      assert.deepEqual([delivered,promptInput.value],[[],'Keep me.']);
    """ % change, '{"oc-voice-follow-pane":"0"}')


@pytest.mark.parametrize("before,meanwhile,after", [
    ("session.earphones=true", "session.earphones=false", "session.earphones=true"),
    ("", "session.paused=true", "session.paused=null"),
])
def test_a_call_waits_for_the_earphones_and_the_end_of_a_pause(before, meanwhile, after):
    run("no surprise from the speakers", """
      let session;const assign=Object.assign;
      Object.assign=(to,...more)=>{if(more[0]&&'talk' in more[0])session=to;return assign(to,...more)};
    """ + SWITCH + """
      %s;start();await speak('Meanwhile.');close();
      %s;open({});assert.ok(!talking());
      %s;quiet();assert.ok(talking());
    """ % (before, meanwhile, after), '{"oc-voice-follow-pane":"0"}')


def test_words_said_in_dictation_during_a_change_do_not_end_the_call():
    run("words after the call fell back", SWITCH + """
      start();await speak('First.');assert.ok(!talking());
      say();close();
      open({program:'codex'});
      // Still speaking when the change is over, with a pause for breath: nothing is cut off or sent.
      const asked=()=>ws.sent.filter(x=>x==='finish').length,before=asked();
      say();quiet(60);say(20);assert.equal(asked(),before);
      emit({generation:generation(),finished:true});quiet(5);  // The answer about the earlier words.
      assert.ok(!talking());
      quiet();quiet();assert.ok(!talking());  // The recognizer has not answered yet.
      recognize('Second.','Third.','Fourth.').forEach(emit);await settle();quiet(3);
      assert.ok(talking());
      assert.deepEqual([delivered,promptInput.value],[[],'First.Second.Third.Fourth.']);
      emit({tts:'ready',epoch:generation()});await speak('After.');
      assert.deepEqual(delivered,[['i1','codex','After.']]);
    """, '{"oc-voice-follow-pane":"0"}')


def test_dictation_chosen_after_speaking_during_a_change_stays():
    run("dictation stays", SWITCH + """
      start();await speak('First.');say();quiet();click('Dict');
      recognize('Second.').forEach(emit);await settle();open({});
      for(let i=0;i<4;i++){quiet();recognize().forEach(emit);await settle();}
      assert.ok(!talking());
      assert.deepEqual(delivered,[]);
    """, '{"oc-voice-follow-pane":"0"}')


def test_a_second_model_change_soon_after_the_first_has_its_own_time():
    run("two changes", SWITCH + """
      start();await speak('First.');close();open({});assert.ok(talking());
      now+=5000;start();await speak('Second.');close();now+=20000;open({});
      assert.ok(talking());
      assert.deepEqual([delivered,promptInput.value,history],[[],'First.',['Second.']]);
    """, '{"oc-voice-follow-pane":"0"}')


def test_a_plain_restart_still_ends_the_call():
    run("plain restart", SWITCH + """
      busy.QuietCurie='Restarting';await speak('Keep me.');open({});
      assert.ok(!talking());
      assert.deepEqual([delivered,promptInput.value],[[],'Keep me.']);
    """, '{"oc-voice-follow-pane":"0"}')


def test_words_waiting_for_an_agent_stay_with_it_when_another_pane_opens():
    run("waiting words", """
      agents.QuietCurie.act_state='work';global.STEER_PROGRAMS=new Set();
      say();quiet();recognize('For Curie.').forEach(emit);await settle();
      front='SunnyEuler';quiet();await settle();
      assert.equal(promptInput.value,'For Curie.');
      enter();
      assert.deepEqual([sent,submitted,notice()],[[],[],moved('QuietCurie','SunnyEuler')]);
    """, '{"oc-voice-follow-pane":"0"}')


def test_words_waiting_for_an_agent_on_another_computer_go_to_the_history():
    run("waiting words for another computer", """
      click('Dict');await settle();
      const tab={name:'FarFermi',machine:'peer',key:'FarFermi@peer',agent:{name:'FarFermi',running:true,program:'claude',agent_id:9,peer_id:'peer',act_state:'work'}};
      global.peerAgentId=id=>id;global.voicePeerIdentity=()=>({mail_instance_id:'a'});
      global.remoteVocabulary=()=>({program:'claude'});
      global.activeRemoteTab=()=>tab;remoteTabs.set(tab.key,tab);front=tab.key;
      click('Talk');emit({tts:'ready',epoch:generation()});await settle();
      global.promptBusy=true;emit({generation:generation(),text:'For the other computer.'});await settle();
      global.activeRemoteTab=()=>null;front='SunnyEuler';say(1);
      assert.deepEqual([promptInput.value,history],['',['For the other computer.']]);
    """, "{}")


def test_each_agent_gets_the_guidance_once():
    run("guidance", """
      const texts=[],send=sendPreparedPrompt;
      global.sendPreparedPrompt=(targets,text)=>{texts.push([targets[0].name,text.includes('Converse mode:')]);return send(targets,text)};
      say();quiet(60);front='SunnyEuler';say();quiet();
      recognize('One.','Two.').forEach(emit);await settle(80);
      say();quiet();recognize('Three.').forEach(emit);await settle(80);
      assert.deepEqual(texts.sort(),[['QuietCurie',true],['SunnyEuler',false],['SunnyEuler',true]]);
    """)


def test_an_agent_on_another_machine_is_not_followed():
    run("remote agent", """
      click('Dict');await settle();
      const tab={name:'FarFermi',machine:'peer',key:'FarFermi@peer',agent:{name:'FarFermi',running:true,program:'claude',agent_id:9,peer_id:'peer'}};
      global.peerAgentId=id=>id;global.voicePeerIdentity=()=>({mail_instance_id:'a'});
      global.activeRemoteTab=()=>tab;remoteTabs.set(tab.key,tab);
      click('Talk');emit({tts:'ready',epoch:generation()});await settle();
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
      const from=ws.sent.length;say();quiet();
      assert.ok(!ws.sent.slice(from).some(s=>typeof s==='string'&&s.startsWith('mark:')));
      assert.equal(get('voiceTo').title,'You are talking to FarFermi');
      // It keeps this agent, so another pane ends the conversation.
      global.activeRemoteTab=()=>null;front='SunnyEuler';say(1);
      assert.equal(get('voiceDict')['aria-pressed'],'true');
      // Picked as the recipient, it needs no pane of its own to get the words that came back.
      Object.assign(promptRecipients,{hasRemote:()=>true,selectedParties:()=>[{isLocal:false}]});
      global.remoteTabForParty=()=>tab;
      click('Talk');emit({tts:'ready',epoch:generation(),marks:true});await settle();
      promptFiles.choosing=true;emit({generation:generation(),text:'Keep this'});
      assert.equal(promptInput.value,'Keep this');enter();
      assert.deepEqual(submitted,[['SunnyEuler','Keep this']]);
    """, "{}")


def test_voice_on_another_machine_is_not_followed():
    run("remote voice", """
      assert.equal(get('voiceTalk')['aria-pressed'],'true');
      say();quiet();
      assert.ok(ws.sent.some(s=>typeof s==='number'));
      assert.ok(!ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')));
    """, '{"oc-voice-machine":"peer"}')


def test_gateway_adds_nothing_without_a_mark():
    turns = voice_gateway.Turns()
    for _ in range(30):
        turns.add(True, bytes(640))
    for _ in range(80):
        turns.add(False, bytes(640))
    assert turns.advance() and turns.hearing is None
    turns.resolve({"generation": 0, "text": "hello"})
    assert turns.advance() == {"generation": 0, "text": "hello"}


def speak(turns, *spans):
    """Feed numbered frames. Return the frames the recognizer got, turn by turn."""
    count, heard = 0, []
    for voiced, frames, mark in spans:
        turns.mark = mark
        for _ in range(frames):
            turns.add(voiced, count.to_bytes(4, "big") + bytes(636))
            count += 1
            while item := turns.advance():
                if not isinstance(item, dict):
                    pcm = item.partition(b"\n")[2]
                    heard.append([int.from_bytes(pcm[i:i + 4], "big") for i in range(0, len(pcm), 640)])
                    turns.resolve({"generation": 0, "text": "done"})
    return heard


@pytest.mark.parametrize("pause", [15, 30, 45])
def test_a_split_loses_no_sound(pause):
    first, second = speak(voice_gateway.Turns(), (True, 30, 1), (False, pause, 1), (True, 30, 2), (False, 80, 2))
    start = 30 + pause
    assert first == list(range(start - 10))
    # The second turn begins 0.2 s before its first sound and misses nothing.
    assert second[:41] == list(range(start - 10, start + 31))


@pytest.mark.parametrize("pause", [5, 15, 45, 60])
def test_the_same_recipient_splits_as_without_one(pause):
    spans = [(True, 30), (False, pause), (True, 2), (False, 8), (True, 30), (False, 80)]
    assert speak(voice_gateway.Turns(), *[(*s, None) for s in spans]) \
        == speak(voice_gateway.Turns(), *[(*s, 7) for s in spans])


@pytest.mark.parametrize("saved, follows", [
    ("{}", "true"), ('{"oc-voice-follow-pane":"0"}', "false"), ('{"oc-voice-follow-pane":"1"}', "true"),
    # Both plans of the trial version mean on and its empty value means off, until the person chooses.
    ('{"oc-voice-follow":"a"}', "true"), ('{"oc-voice-follow":"b"}', "true"), ('{"oc-voice-follow":""}', "false"),
    ('{"oc-voice-follow":"b","oc-voice-follow-pane":"0"}', "false"),
    ('{"oc-voice-follow":"","oc-voice-follow-pane":"1"}', "true"),
])
def test_following_is_a_setting(saved, follows):
    run("setting", """
      const toggle=get('voiceFollow');
      assert.equal(toggle.checked,%s);
      say();assert.equal(ws.sent.some(s=>typeof s==='string'&&s.startsWith('mark:')),toggle.checked);
      const talking=()=>get('voiceTalk')['aria-pressed'];
      assert.equal(talking(),'true');
      // Turning it off ends a conversation that follows the pane, and is saved.
      const followed=toggle.checked;
      toggle.checked=false;toggle.onchange();
      assert.deepEqual([talking(),saved.get('oc-voice-follow-pane')],[followed?'false':'true','0']);
    """ % follows, saved)


def test_covered_enter_never_holds_dictation():
    run("covered enter", DICTATION + """
      say(20);global.promptCovered=()=>true;enter();
      global.promptCovered=()=>false;text('Keep this.');end();await settle();
      assert.deepEqual([submitted,promptInput.value],[[],'Keep this.']);
    """)
