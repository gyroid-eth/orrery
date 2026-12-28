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

let managing=false;
const watching=new IntersectionObserver(entries=>{
 for(const e of entries)if(e.isIntersecting){
  watching.unobserve(e.target);act('check',e.target.dataset.id);
 }
});
function status(id,label){
 const host=state.hosts.find(h=>h.id===id);
 if(host&&label!=='Checking…')host.status=label;
 const el=$('status-'+id);
 if(!el||el.dataset.fixed)return;
 el.textContent=label;el.classList.toggle('ready',label==='Ready');
 el.parentElement.disabled=label==='Checking…';
}
function computers(s){
 const box=$('hosts'),tools=$('tools'),list=['list','switching','offline'].includes(s.step),hosts=s.hosts||[];
 const show=!typing&&s.step!=='connected'&&(list||hosts.length);
 watching.disconnect();box.hidden=!show;
 const main=box.parentElement;
 const a=s.anchor||{};
 document.documentElement.classList.toggle('light',a.theme?a.theme==='light':matchMedia('(prefers-color-scheme:light)').matches);
 document.body.classList.toggle('overlay',s.step==='list');
 if(list)main.setAttribute('aria-label','Switch computer');else main.removeAttribute('aria-label');
 main.style.setProperty('--right',(a.right??.37)*100+'vw');
 main.style.setProperty('--top',(a.top??.07)*100+'vh');
 tools.hidden=true;tools.replaceChildren();
 main.classList.toggle('choices',!!show);main.classList.toggle('list',list);
 if(!show)return;
 const pos=box.scrollTop;
 box.replaceChildren();
 if(!list){const title=document.createElement('h2');title.textContent='Switch computer';box.append(title);}
 const short=h=>h.address.split(/[.:]/)[0];
 const names=hosts.map(short);
 for(const h of hosts){
  const row=document.createElement('div'),button=document.createElement('button'),name=document.createElement('span');
  row.className='host';button.dataset.id=h.id;
  button.innerHTML='<svg viewBox="0 0 24 24" width="23" height="23" aria-hidden="true"><rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/></svg>';
  name.textContent=short(h);
  if(names.indexOf(short(h))!==names.lastIndexOf(short(h))||(!list&&short(h)===s.name.split('.')[0])){
   const address=document.createElement('small');address.textContent=h.address;name.append(address);
  }
  const hint=document.createElement('em');hint.id='status-'+h.id;hint.setAttribute('aria-live','polite');
  button.append(name,hint);button.onclick=()=>act('choose',String(h.id));
  row.append(button);box.append(row);
  if(list&&(h.current||h.id===s.target)){
   hint.dataset.fixed='1';
   if(s.step==='list'){
    row.classList.add('current');button.disabled=true;button.setAttribute('aria-current','true');
    hint.textContent='Connected';
   }else if(h.id!==s.target)hint.textContent='Previous';
   else if(s.step==='switching'){
    button.disabled=true;row.classList.add('busy');hint.textContent='Connecting…';
   }else hint.textContent='Retry';
  }else{
   status(h.id,h.status||'Checking…');
   if(!h.status)watching.observe(button);
  }
  if(s.step==='list'&&managing&&h.removable){
   const forget=document.createElement('button');forget.textContent='×';forget.setAttribute('aria-label','Forget '+name.textContent);
   forget.onclick=()=>{if(forget.textContent==='Forget')act('forget',String(h.id));else forget.textContent='Forget';};
   row.append(forget);
  }
 }
 if(s.step!=='start'&&s.step!=='switching'){
  const add=document.createElement('button');add.id='add';add.textContent='+  Add a computer';add.onclick=()=>act('add');
  if(!list)box.append(add);
  else{
   tools.hidden=false;tools.append(add);
   if(hosts.length===1)add.className='solo';
   else if(s.step==='list'){
    const manage=document.createElement('button');manage.id='manage';manage.textContent=managing?'Done':'···';
    manage.setAttribute('aria-label',managing?'Done':'Manage computers');
    manage.onclick=()=>{managing=!managing;draw();};tools.append(manage);
   }
  }
 }
 box.scrollTop=pos;
 box.querySelector('.busy')?.scrollIntoView({block:'nearest'});
}
document.body.addEventListener('click',e=>{if(e.target===document.body&&state.step==='list')act('back');});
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
 if(['list','switching','offline'].includes(s.step)){
  title='Switch computer';rows=[];go=other=null;
  if(s.step==='switching')other=['Cancel',()=>act('cancel')];
  if(s.step==='offline'){
   const [,line]=(WHY[on?s.why:'tailscale']||WHY.silent)(name);
   note=s.why==='cancelled'?'Connection cancelled.':line[1]+'. '+line[2];
   if(!on)go=fixTailscale();
  }
 }
 if(typing){title='Type the address';rows=[['now','It is in Cockpit','Open Settings, then Phone.',guide]];go=['Connect',submit];other=['Back',()=>{typing=false;state.note='';draw();}];}
 computers(s);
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
 status,
 show(next){if(next.step!==state?.step){typing=managing=false;}state=next;document.body.hidden=false;draw();},
 back(){if(scanning){stopScan();return true;}if(managing){managing=false;draw();return true;}if(typing){typing=false;state.note='';draw();return true;}return false;}};
act('ready');
})();
