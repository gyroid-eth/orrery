/* Gives the page the three browser parts a WebView lacks, so that its own bell works as in Chrome.
   Push.java does the work. Answers come back through window.__orreryPush.done(). */
(()=>{'use strict';
if(window.__orreryPush)return;
const waits=new Map();let count=0;
const call=(what,value='')=>window.prompt('orrery:'+what,value)||'';
const later=(what,value='')=>new Promise((yes,no)=>{const id=String(++count);waits.set(id,{yes,no});call(what,JSON.stringify({id,value}));});
const bytes=b=>btoa(String.fromCharCode(...new Uint8Array(b.buffer||b))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const wrap=text=>{const value=JSON.parse(text);return {endpoint:value.endpoint,toJSON:()=>value,unsubscribe:()=>{call('unsubscribe');return Promise.resolve(true);}};};
const manager={
 getSubscription:async()=>{const text=call('subscription');return text?wrap(text):null;},
 subscribe:async o=>wrap(await later('subscribe',typeof o.applicationServerKey==='string'?o.applicationServerKey:bytes(o.applicationServerKey)))};
const registration={pushManager:manager,scope:location.origin+'/'};
class Notification{static get permission(){return call('permission');}static requestPermission(){return later('ask');}}
const define=(on,name,value)=>Object.defineProperty(on,name,{value,configurable:true});
define(window,'PushManager',class PushManager{});define(window,'Notification',Notification);
define(navigator,'serviceWorker',{register:async()=>registration,getRegistration:async()=>registration,ready:Promise.resolve(registration)});
async function post(what,value){
 const r=await fetch('/view/push'+(what?'/'+what:''),{credentials:'same-origin',cache:'no-store',...(what?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)}:{})});
 const v=await r.json();if(!r.ok)throw Error(v.error);return v;
}
/* "Turn on notifications" of the first screen: questions and approvals of every agent. The bell has the rest. */
async function enable(){
 let now=await post('');
 // The computer may still be fetching its notification part, and then its reader restarts once.
 for(let i=0;i<90&&now.reason==='push_preparing';i++){
  if(!i)call('enabled','preparing');
  await new Promise(r=>setTimeout(r,2000));now=await post('').catch(()=>now);
 }
 if(!now.available)return 'unavailable';
 let agent;
 for(let i=0;i<40&&!agent;i++){agent=window.OrreryMobileIdentity?.roster()?.find(a=>!a.retired&&!a.isRemote)?.name;if(!agent)await new Promise(r=>setTimeout(r,500));}
 if(!agent)return 'empty';
 const had=await manager.getSubscription();
 if(had&&(await post('status',{subscription:had.toJSON(),agent})).enabled)return 'on';
 const sub=await manager.subscribe({applicationServerKey:(await post('key',{})).key});
 await post('save',{subscription:sub.toJSON(),agent,reply_needed:true,finished:false,previews:false});
 return 'on';
}
window.__orreryPush={
 done(id,value,error){const w=waits.get(id);waits.delete(id);if(error)w?.no(Error(error));else w?.yes(value);},
 enable:()=>enable().catch(()=>'failed').then(result=>call('enabled',result))};
})();
