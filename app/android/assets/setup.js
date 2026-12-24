/* The first screen, and the screen for a computer that does not answer. Setup.java tells it what is true:
   {step: 'start' | 'connecting' | 'failed' | 'connected', tailscale: 'missing' | 'off' | 'on', name, why, note} */
(()=>{'use strict';
const $=id=>document.getElementById(id);
const MARKS={ok:'M5 12.5l4.5 4.5L19 7.5',bad:'M7 7l10 10M17 7L7 17',now:'M19 12a7 7 0 1 1-14 0a7 7 0 1 1 14 0'};
let state=null,typing=false,stream=null,scanning=0;
const act=(what,value='')=>window.app.act(what,value);
const guide=['guide','How to set up your computer'];

function row(kind,name,help,link){
 const e=document.createElement('div');e.className='row '+kind;
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS('http://www.w3.org/2000/svg','path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');path.setAttribute('d',MARKS[kind]||MARKS.now);svg.append(path);
 const words=document.createElement('div'),b=document.createElement('b');b.textContent=name;words.append(b);
 if(help){const s=document.createElement('span');s.textContent=help;words.append(s);}
 if(link){const a=document.createElement('button');a.type='button';a.className='link';a.textContent=link[1];a.onclick=()=>act(link[0]);words.append(a);}
 e.append(svg,words);return e;
}
const TAILSCALE={missing:['Get Tailscale','It is the private link to your computer.'],off:['Turn on Tailscale','It is the private link to your computer.']};
const fixTailscale=()=>[state.tailscale==='missing'?'Get Tailscale':'Open Tailscale',()=>act('tailscale')];
const scan=['Scan code',startScan],type=['Type the address',()=>{typing=true;draw();$('address').focus();}];
const again=['Try again',()=>act('again')],another=['Scan another code',startScan];

/** why: what the person can do about it, one cause at a time. */
const WHY={
 tailscale:name=>['Can’t reach '+name,['bad','Tailscale is off on this phone','Turn it on. This screen goes on by itself.']],
 name:name=>['Can’t find '+name,['bad','Not in this phone’s Tailscale','Sign in to Tailscale with the same account as the computer, or scan the code again.']],
 silent:name=>[name+' isn’t answering',['bad','No answer from the computer','Wake it, and check that Tailscale is on there.']],
 access:name=>[name+' isn’t sharing',['bad','Phone access is off','In Cockpit, open Settings, then Phone, and turn it on.']],
 owner:name=>[name+' didn’t let this phone in',['bad','Another Tailscale account','Sign in to Tailscale with the owner’s account shown in Cockpit, Settings, Phone.']],
 secure:name=>['Can’t trust '+name,['bad','The secure connection failed','Check the phone’s date, and that HTTPS certificates are on in Tailscale.']],
 other:name=>['That isn’t ORRERY',['bad','Something else answered','Scan the code shown in Cockpit: Settings, Phone.']],
 crash:name=>['The page stopped',['bad','The conversation ended','The page stopped answering, so the microphone was released.']],
};

function draw(){
 const s=state,name=s.name||'your computer',short=name.split('.')[0],to=name===short?' ':'\n',on=s.tailscale==='on';
 let link='off',title,rows,go,other=null,note=s.note||'';
 const ts=on?['ok','Tailscale is on']:['now',...TAILSCALE[s.tailscale]];
 if(s.step==='connecting'){link='net';title='Connecting to'+to+name;rows=[ts,['now',short,'The first time can take a few seconds.']];go=null;other=['Cancel',()=>act('cancel')];}
 else if(s.step==='connected'){link='on';title='Connected to'+to+name;rows=[ts,['ok',short,'Your agents are ready.']];
  note=note||'Get a notification when an agent needs your reply.';
  go=s.note?['Show my agents',()=>act('done')]:['Turn on notifications',()=>act('notify')];other=s.note?null:['Not now',()=>act('done')];}
 else if(s.step==='failed'){const why=WHY[!on&&s.why!=='crash'?'tailscale':s.why]||WHY.silent,[head,line]=why(name);
  link=on?'cut':'off';title=head;rows=on?[ts,line]:[line];go=on||s.why==='crash'?again:fixTailscale();other=another;}
 else if(!on){title='Connect to your computer';rows=[ts,['later','Your computer','Next: scan its code.']];go=fixTailscale();other=['What is Tailscale?',()=>act('about')];}
 else{link='net';title='Scan your computer’s code';rows=[ts,['now','Your computer','In Cockpit, open Settings, then Phone.',guide]];go=scan;other=type;}
 if(typing){title='Type the address';rows=[['now','It is in Cockpit','Open Settings, then Phone.',guide]];go=['Connect',submit];other=['Back',()=>{typing=false;state.note='';draw();}];}
 // All of a new address is shown, on its own line. A long one breaks at its dots.
 $('orbit').dataset.link=link;$('title').replaceChildren(...title.split(/(?=\.)/).flatMap(part=>[document.createElement('wbr'),part]));$('rows').replaceChildren(...rows.map(r=>row(...r)));
 $('note').textContent=note;$('form').hidden=!typing;
 for(const [id,b]of[['go',go],['other',other]]){$(id).hidden=!b;if(b){$(id).textContent=b[0];$(id).onclick=b[1];}}
}
function submit(){act('address',$('address').value.trim());}
$('form').onsubmit=e=>{e.preventDefault();submit();};

/* The WebView reads codes itself. The first time, the phone fetches that part, which can take a minute. */
async function startScan(){
 if(scanning)return;const mine=scanning=Date.now();
 try{
  if(!window.BarcodeDetector)throw Error();
  const reader=new BarcodeDetector({formats:['qr_code']});
  const got=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'}});
  if(scanning!==mine){got.getTracks().forEach(t=>t.stop());return;}
  stream=got;const video=document.querySelector('#scan video');video.srcObject=got;$('scan').hidden=false;
  $('scan-note').textContent='Point at the code in Cockpit: Settings, Phone.';await video.play();
  for(;scanning===mine;await new Promise(r=>setTimeout(r,200))){
   const codes=await reader.detect(video).catch(()=>[]);
   if(scanning!==mine)return;
   if(codes.length){if(app.act('code',codes[0].rawValue)==='ok'){stopScan();return;}$('scan-note').textContent='That isn’t an ORRERY code. It is in Cockpit: Settings, Phone.';}
   else if(Date.now()-mine>8000)$('scan-note').textContent='Still looking. The first scan can take a minute to get ready.';
  }
 }catch(_){if(scanning===mine){stopScan();typing=true;state.note='The camera isn’t available. You can type the address.';draw();}}
}
function stopScan(){scanning=0;stream?.getTracks().forEach(t=>t.stop());stream=null;$('scan').hidden=true;}
$('scan-close').onclick=stopScan;$('scan-type').onclick=()=>{stopScan();type[1]();};
document.addEventListener('visibilitychange',()=>{if(document.hidden&&stream)stopScan();});

window.setup={
 show(next){if(next.step!==state?.step){typing=false;}state=next;draw();},
 back(){if(scanning){stopScan();return true;}if(typing){typing=false;state.note='';draw();return true;}return false;}};
act('ready');
})();
