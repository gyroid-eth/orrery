// Runs before the page. During Converse, and only then, the page keeps seeing
// itself as visible, so its own voice code goes on while the app is hidden.
(()=>{
 'use strict';
 if(!navigator.mediaDevices?.getUserMedia||!window.webkit?.messageHandlers?.orrery)return;
 const HOLD=120000;  // The page itself asks for a tap after two minutes away.
 const tell=word=>window.webkit.messageHandlers.orrery.postMessage(word);
 const getter=name=>Object.getOwnPropertyDescriptor(Document.prototype,name).get;
 const hidden=getter('hidden'),visibility=getter('visibilityState');
 const open=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
 let mic=null,given=[],timer=0,heldSince=0,asked=false,lent=false,needTap=false,seen=hidden.call(document);

 const now=()=>hidden.call(document)&&!lent;
 Object.defineProperty(document,'hidden',{configurable:true,get:now});
 Object.defineProperty(document,'visibilityState',{configurable:true,
  get:()=>lent?'visible':visibility.call(document)});
 window.addEventListener('visibilitychange',event=>{
  if(now()===seen)event.stopImmediatePropagation();
  else seen=now();
 },true);

 // What the page's voice controls show. An unknown page never gets the background.
 function talk(){
  const dock=document.querySelector('.voice-dock:not([hidden])');
  return {converse:!!document.querySelector('.voice-modes [title=Converse][aria-pressed=true]'),
   paused:dock?.dataset.state==='Paused'};
 }
 function giveBack(){
  if(!asked)return;
  asked=lent=false;
  void tell('end').catch(()=>{});
  if(now()!==seen)document.dispatchEvent(new Event('visibilitychange',{bubbles:true}));
 }
 function drop(){
  clearInterval(timer);
  const old=mic;mic=null;heldSince=0;
  if(old){old.onended=old.onmute=null;old.stop()}
  for(const track of given.splice(0)){
   if(track.readyState!=='live')continue;
   track.stop();
   // stop() doesn't emit ended. Let Reader release its socket and pause.
   track.dispatchEvent(new Event('ended'));
  }
  giveBack();
 }
 function interrupted(){needTap=true;drop()}
 // Transient activation from starting the call can outlast an interruption.
 window.addEventListener('click',event=>{
  if(!needTap||!event.isTrusted||hidden.call(document))return;
  const button=event.target.closest?.('.voice-mic button, .voice-dock button');
  if(['Call','Continue call','Dictation'].includes(button?.title))needTap=false;
 },true);
 function check(){
  if(!mic)return;
  const {converse,paused}=talk();
  given=given.filter(track=>track.readyState==='live');
  if(given.length)heldSince=0;
  else{
   // A short reconnect keeps the microphone: iOS may refuse to open it again
   // from the background. Every other stop gives it back at once.
   heldSince||=Date.now();
   if(!converse||!paused||Date.now()-heldSince>HOLD){
    needTap=converse&&paused;  // Away too long. Only a touch opens it again.
    return drop();
   }
  }
  if(!converse)return giveBack();
  if(asked)return;
  asked=true;
  tell('start').then(ok=>{if(asked)lent=ok===true},()=>{});
 }
 navigator.mediaDevices.getUserMedia=async constraints=>{
  if(!constraints?.audio||constraints.video)return open(constraints);
  if(mic?.readyState!=='live'){
   if(hidden.call(document)||needTap)throw new DOMException('Open the app to talk','NotAllowedError');
   const track=(await open(constraints)).getAudioTracks()[0];
   if(mic)drop();
   mic=track;needTap=false;
   // A phone call or another app takes the microphone. Only a touch
   // takes it back.
   mic.onended=mic.onmute=interrupted;
   timer=setInterval(check,500);
  }
  const track=mic.clone(),stop=track.stop.bind(track);
  track.addEventListener('mute',()=>{if(track.readyState==='live')interrupted()});
  track.stop=()=>{stop();setTimeout(check)};
  given.push(track);
  return new MediaStream([track]);
 };
 window.addEventListener('pagehide',drop);
})();
