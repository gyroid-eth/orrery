// Fakes around the real reader_voice.js: page visibility, microphone, sound, socket, Reader.
const T={hidden:false,opens:0,masters:[],sockets:[],sent:[],seen:[],identity:'A',target:{id:'A'},drafts:[]};
const define=(name,get)=>Object.defineProperty(Document.prototype,name,{configurable:true,get});
define('hidden',()=>T.hidden);define('visibilityState',()=>T.hidden?'hidden':'visible');
const quiet=new AudioContext();
const devices=navigator.mediaDevices||{};
if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{value:devices});
devices.getUserMedia=async()=>{
 T.opens++;const stream=quiet.createMediaStreamDestination().stream;
 T.masters.push(stream.getAudioTracks()[0]);return stream;
};
window.AudioContext=class{state='running';currentTime=0;destination={};audioWorklet={addModule:async()=>{}};
 async resume(){}async close(){this.state='closed'}createMediaStreamSource(){return{connect(){},disconnect(){}}}};
window.AudioWorkletNode=class{constructor(context){this.context=context;T.node=this;this.port={postMessage:m=>{this.last=m}}}connect(){}disconnect(){}};
window.WebSocket=class{static OPEN=1;readyState=1;bufferedAmount=0;out=[];
 constructor(){T.sockets.push(this);setTimeout(()=>{if(T.offline)return this.lose();this.onopen?.();this.say({ready:true})},20)}
 say(event){this.onmessage?.({data:JSON.stringify(event)})}
 send(data){this.out.push(data);if(data==='tts:on')setTimeout(()=>this.say({tts:'ready'}),20)}
 lose(){this.readyState=3;this.onclose?.()}
 close(){this.readyState=3}};
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function until(what,test,ms=20000){for(const end=Date.now()+ms;!test();await wait(50))if(Date.now()>end)throw Error('timeout: '+what)}
function is(what,value){if(!value)throw Error(what)}
const hide=value=>{T.hidden=value;document.dispatchEvent(new Event('visibilitychange',{bubbles:true}))};
const press=label=>document.querySelector('[aria-label="'+label+'"]').click();
const state=()=>document.querySelector('.voice-mic').dataset.state;
const live=()=>T.masters.filter(t=>t.readyState==='live').length;
const socket=()=>T.sockets.at(-1);
const speak=()=>{const before=socket().out.length;
 T.node.port.onmessage({data:{generation:T.node.last.generation,pcm:new Uint8Array([1,2]).buffer,level:.1}});return socket().out.length>before};
const words=text=>socket().say({generation:T.node.last.generation,text});
async function begin(converse=true){
 document.addEventListener('visibilitychange',()=>T.seen.push(document.hidden));
 const panel=document.body.appendChild(document.createElement('div')),row=document.body.appendChild(document.createElement('div'));
 OrreryReaderVoice.create({target:()=>T.target,identity:()=>T.identity,ready:()=>true,working:()=>false,canSteer:()=>false,
  historyAt:()=>null,reply:()=>null,playback(){},speaker:()=>({name:'Test',remote:false}),draft:t=>T.drafts.push(t),
  send:async body=>{T.sent.push([T.identity,body]);return{}}}).mount(panel,row);
 press(converse?'Call':'Dictation');await until('ready',()=>state()==='Ready'&&T.sockets.length);
 if(!converse)return wait(1200);
 await until('converse',()=>state()==='Ready'&&socket().out.includes('tts:on'));
 await wait(1500);
}
const over=async(ms=20000)=>{await until('microphone back',()=>!live(),ms);await until('page told',()=>document.hidden===T.hidden)};
const tests={
 async continues(){await begin();hide(true);is('page sees visible',!document.hidden&&document.visibilityState==='visible');
  await wait(1500);is('no event reached the page',!T.seen.length);is('mic live',live()===1);is('sound goes out',speak());
  words('hello');await until('sent',()=>T.sent.length);is('to A',T.sent[0].join()==='A,hello');
  hide(false);is('return is silent',!T.seen.length);is('one mic',T.opens===1);press('End call');await over(2000)},
 async endedWhileHidden(){await begin();hide(true);press('End call');await over(2000);
  is('really hidden again',document.hidden&&document.visibilityState==='hidden');is('page told once',T.seen.join()==='true');
  hide(false);is('and visible again',T.seen.join()==='true,false')},
 async endedWhileVisible(){await begin();press('End call');await over(2000);hide(true);is('hidden is real',document.hidden&&T.seen.join()==='true')},
 async secondTalk(){await begin();press('End call');await over(2000);press('Dictation');await until('again',()=>state()==='Ready'&&live()===1);
  hide(true);is('dictation gets nothing',document.hidden);await over()},
 async dictation(){await begin(false);hide(true);is('hidden is real',document.hidden);await over()},
 async reconnects(){await begin();hide(true);const first=T.masters[0];socket().lose();is('paused',state()==='Paused');
  await until('back',()=>T.sockets.length===2&&state()==='Ready');is('same open microphone',T.opens===1&&first.readyState==='live');
  is('sound goes out',speak());words('again');await until('sent',()=>T.sent.length);is('still to A',T.sent[0].join()==='A,again');
  press('End call');await over(2000)},
 async otherAgent(){await begin();hide(true);T.identity='B';T.target={id:'B'};socket().lose();await over();
  is('nothing sent',!T.sent.length);is('no new socket',T.sockets.length===1)},
 async switchedWhileHidden(){await begin();hide(true);T.identity='B';T.target={id:'B'};words('secret');await over();is('nothing sent',!T.sent.length)},
 async longLoss(){await begin();hide(true);T.offline=true;socket().lose();await over();T.offline=false;
  is('hidden is real',document.hidden);hide(false);await wait(2500);is('no microphone without a touch',T.opens===1&&!live());
  is('asks for a tap',!!document.querySelector('[aria-label="Continue voice"]'))},
 async refused(){await begin();hide(true);is('hidden is real',document.hidden);await over()},
 async cloneMute(){T.cloneFirst=true;await tests.foregroundMute()},
 async foregroundMute(){
  const clones=[],clone=MediaStreamTrack.prototype.clone;
  MediaStreamTrack.prototype.clone=function(){const t=clone.call(this);clones.push(t);return t};
  await begin();
  is('page has a live clone',clones.length===1&&clones[0].readyState==='live');
  (T.cloneFirst?clones[0]:T.masters[0]).dispatchEvent(new Event('mute'));
  is('all tracks stopped',!live()&&clones.every(t=>t.readyState==='ended'));
  clones[0].dispatchEvent(new Event('unmute'));
  await until('waiting for touch',()=>document.querySelector('[aria-label="Continue call"]'));
  press('Continue call'); // A synthetic click must not authorize a new capture.
  await wait(1000);
  is('no automatic capture',T.opens===1&&!live());
 },
 async phoneCall(){await begin();hide(true);T.masters[0].dispatchEvent(new Event('mute'));await over();
  await wait(2500);is('not taken back',T.opens===1);hide(false);await wait(2500);is('nor in front without a touch',T.opens===1&&!live())},
 async stopButton(){await begin();hide(true)},
 async control(){await begin();hide(true);is('without the bridge the page pauses',state()==='Paused')},
};
