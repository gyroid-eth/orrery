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
  giveBack();
 }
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
   if(hidden.call(document)||needTap&&!navigator.userActivation?.isActive)throw new DOMException('Open the app to talk','NotAllowedError');
   const track=(await open(constraints)).getAudioTracks()[0];
   if(mic)drop();
   mic=track;needTap=false;
   // A phone call or another app takes the microphone. Only a touch
   // takes it back.
   mic.onended=mic.onmute=()=>{needTap=true;drop()};
   timer=setInterval(check,500);
  }
  const track=mic.clone(),stop=track.stop.bind(track);
  track.stop=()=>{stop();setTimeout(check)};
  given.push(track);
  return new MediaStream([track]);
 };
 window.addEventListener('pagehide',drop);
})();
