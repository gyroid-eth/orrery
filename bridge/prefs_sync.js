/* Shared cockpit preferences.
 *
 * Every WebView has its own localStorage: the ORRERY.app window, each Chrome
 * tab, a Safari window. A setting changed in one of them (mini view, terminal
 * font, colour theme …) used to stay there, so the app and the browser drifted
 * apart and looked like different products. This script keeps a whitelist of
 * preference keys in the backend (~/.orrery/prefs.json) and mirrors them into
 * localStorage before any other script reads them, so the rest of the cockpit
 * keeps using localStorage as before.
 *
 *   load   : GET /telemetry/prefs (synchronous, same origin) → localStorage
 *   change : Storage.setItem / removeItem on a synced key → debounced PUT
 *   others : GET every few seconds; a key that changed elsewhere is written
 *            to localStorage and announced as `oc:prefs-changed` so the live
 *            appliers (mini view, theme, font) can pick it up without a reload
 *   retry  : a change stays listed in localStorage until the backend has it;
 *            until then no GET overwrites it, and each poll sends it again
 *
 * Drafts, histories and caches are deliberately not synced: they are per
 * window by nature. The backend enforces the same whitelist.
 */
(function(){
  'use strict';
  var ENDPOINT='/telemetry/prefs';
  var POLL_MS=4000;
  var SYNC_RE=/^(oc-(term-|mini-|split-|pinned-|settings-)|oc-mail-(view|layout-v1)$|oc-voice-(language|scientists|own)$|orrery\.(color-theme|spawn-advanced)|orrery\.demo\.shared\.v1$|agentstack\.theme-profile\.v1\.state$|agentdash\.(netparams|netctl|holdMs))/;
  var HISTORY_RE=/history/i;
  /* A local migration marker, not a user preference: each WebView migrates
     its own localStorage once, so the server-side marker must not suppress it. */
  var MINI_DEFAULTS_MARKER='oc-mini-defaults-migrated';
  function synced(key){
    return typeof key==='string'&&SYNC_RE.test(key)&&!HISTORY_RE.test(key)&&key!==MINI_DEFAULTS_MARKER;
  }

  var store;
  try{store=window.localStorage;store.getItem('oc-prefs-probe');}catch(_){return;} /* storage blocked: nothing to sync */
  var rawSet=Storage.prototype.setItem,rawRemove=Storage.prototype.removeItem;
  var UNSENT='oc-prefs-unsent';
  var DEMO='orrery.demo.shared.v1';
  var rev=null,flushTimer=null,applying=false,inflight=Promise.resolve(null);
  function unsent(){
    try{var keys=JSON.parse(store.getItem(UNSENT)||'[]');return Array.isArray(keys)?keys.filter(k=>k!==DEMO&&synced(k)):[];}catch(_){return [];}
  }
  function setUnsent(keys){
    try{if(keys.length)rawSet.call(store,UNSENT,JSON.stringify(keys));else rawRemove.call(store,UNSENT);}catch(_){/* storage full */}
  }

  function request(method,body,sync,done){
    var xhr=new XMLHttpRequest();
    xhr.open(method,ENDPOINT,!sync);
    if(!sync){xhr.timeout=3000;xhr.onerror=xhr.ontimeout=function(){if(done)done(null);};}
    xhr.setRequestHeader('Accept','application/json');
    if(body!==undefined)xhr.setRequestHeader('Content-Type','application/json');
    xhr.onreadystatechange=function(){
      if(xhr.readyState!==4)return;
      var data=null;
      if(xhr.status>=200&&xhr.status<300){try{data=JSON.parse(xhr.responseText);}catch(_){data=null;}}
      if(done)done(data);
    };
    try{xhr.send(body===undefined?null:JSON.stringify(body));}catch(_){if(done)done(null);}
    return xhr;
  }

  function applyRemote(data,announce){
    if(!data||typeof data.prefs!=='object'||data.prefs===null)return;
    var changed=[],waiting=unsent();
    applying=true;
    try{
      Object.keys(data.prefs).forEach(function(key){
        if(!synced(key)||waiting.indexOf(key)>=0)return;
        var value=data.prefs[key];
        if(typeof value!=='string')return;
        if(store.getItem(key)!==value){rawSet.call(store,key,value);changed.push(key);}
      });
      /* Named by the backend, never guessed from a missing key: a lost prefs
         file must not reset every window. */
      (Array.isArray(data.removed)?data.removed:[]).forEach(function(key){
        if(!synced(key)||waiting.indexOf(key)>=0||store.getItem(key)===null)return;
        rawRemove.call(store,key);changed.push(key);
      });
    }finally{applying=false;}
    rev=data.rev;
    if(announce&&changed.length){
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:changed}}));
      if(changed.some(function(key){return key.indexOf('oc-settings-peer-')===0;})){
        var fx=window.OrreryPeerFixture;
        var prefs=fx&&typeof fx.getPreferences==='function'?fx.getPreferences():null;
        document.dispatchEvent(new CustomEvent('oc:peer-preview-changed',{
          detail:{
            enabled:Boolean(prefs?prefs.enabled:store.getItem('oc-settings-peer-preview')==='1'),
            prefs:prefs,
            keys:changed,
            source:'prefs_sync',
          },
        }));
      }
    }
  }

  function flush(){
    if(flushTimer)clearTimeout(flushTimer);
    flushTimer=null;
    if(!unsent().length)return inflight;
    inflight=inflight.then(function(last){return new Promise(function(resolve){
      var set={},remove=[],sent={};
      unsent().forEach(function(key){
        var value=sent[key]=store.getItem(key);
        if(value===null)remove.push(key);else set[key]=value;
      });
      if(!Object.keys(sent).length)return resolve(last); // the save before this one took them all
      request('PUT',{set:set,remove:remove},false,function(data){
        if(data){
          rev=data.rev;
          // A value changed while this was on its way is still unsent.
          setUnsent(unsent().filter(function(key){return !(key in sent)||store.getItem(key)!==sent[key];}));
        }
        resolve(data);
      });
    });});
    return inflight;
  }
  function queue(key){
    if(applying||key===DEMO||!synced(key))return;
    var keys=unsent();
    if(keys.indexOf(key)<0)setUnsent(keys.concat(key));
    if(flushTimer)clearTimeout(flushTimer);
    flushTimer=setTimeout(flush,250);
  }

  Storage.prototype.setItem=function(key,value){
    rawSet.call(this,key,value);
    if(this===store)queue(key);
  };
  Storage.prototype.removeItem=function(key){
    rawRemove.call(this,key);
    if(this===store)queue(key);
  };

  /* Hydrate before the rest of the page runs. A synchronous same-origin GET
     of a few hundred bytes costs less than a frame; without it every reader
     would need to become asynchronous. */
  request('GET',undefined,true,function(data){applyRemote(data,false);});
  // The backend migrates shared state once. Also upgrade windows that opened
  // without a preference service. Never send a local migration as a change.
  if(store.getItem('oc-mail-layout-v1')!=='1'){
    rawSet.call(store,'oc-mail-view','timeline');
    rawSet.call(store,'oc-mini-mail-graph','1');
    rawSet.call(store,'oc-mail-layout-v1','1');
  }
  if(store.getItem('oc-mini-network-default-v1')!=='1'){
    /* The old orrery->network rewrite is retired. The migration below moves
       the old network default to Telemetry once; Hierarchy choices are kept. */
    rawSet.call(store,'oc-mini-network-default-v1','1');
  }
  /* The mini map's tuned defaults changed in two steps. Runs after the
     synchronous prefs hydrate above, so restored old values are migrated here
     and cannot overwrite the new defaults. Local-only migration: never echo it
     to prefs. */
  function migrateSavedDefaults(key,oldDefaults,newDefaults){
    var raw=store.getItem(key);
    if(raw===null)return;
    var saved;
    try{saved=JSON.parse(raw);}catch(_){return;}
    if(!saved||typeof saved!=='object'||Array.isArray(saved))return;
    var changed=false;
    Object.keys(oldDefaults).forEach(function(name){
      if(!Object.prototype.hasOwnProperty.call(saved,name)||typeof saved[name]==='boolean')return;
      var value=Number(saved[name]);
      if(Number.isFinite(value)&&value===oldDefaults[name]){saved[name]=newDefaults[name];changed=true;}
    });
    if(changed)rawSet.call(store,key,JSON.stringify(saved));
  }
  var OLDER_MINI_DEFAULTS={
    appearance:{haloWidth:7,haloOpacity:12,coreWidth:1,opacityFloor:50,nodeSize:100,nameSize:9,ringGap:4},
    physics:{NSIZE:13,L:110,LWMUL:1,KR:2600,GR:.012,KS:.012,FRAME:.25,
      MGAP:72,MREPEL:.008,MCOHESION:.14,XLEN:1.6,XSPRING:.25},
  };
  var MINI_DEFAULTS_2026_12_07={
    appearance:{haloWidth:7,haloOpacity:26,coreWidth:.5,opacityFloor:56,nodeSize:135,nameSize:11,
      roleSize:100,ringGap:0,workingRingSpeed:65},
    physics:{NSIZE:18,L:205,LWMUL:.9,KR:8000,GR:.043,KS:0,FRAME:.3,
      MGAP:0,MREPEL:0,MCOHESION:.02,XLEN:1.3,XSPRING:.15},
  };
  var MINI_DEFAULTS_2026_12_10={
    appearance:{haloWidth:7,haloOpacity:26,coreWidth:.5,opacityFloor:56,nodeSize:95,nameSize:11,
      roleSize:90,ringGap:0,workingRingSpeed:48},
    physics:{NSIZE:19,L:215,LWMUL:.9,KR:8200,GR:.031,KS:.055,FRAME:1.3,
      MGAP:140,MREPEL:.01,MCOHESION:.23,XLEN:2.4,XSPRING:.4},
  };
  if(store.getItem(MINI_DEFAULTS_MARKER)!=='2026-12-10'){
    if(store.getItem(MINI_DEFAULTS_MARKER)!=='2026-12-07'){
      migrateSavedDefaults('oc-mini-appearance-v1',
        OLDER_MINI_DEFAULTS.appearance,MINI_DEFAULTS_2026_12_07.appearance);
      migrateSavedDefaults('oc-telemetry-netparams',
        OLDER_MINI_DEFAULTS.physics,MINI_DEFAULTS_2026_12_07.physics);
      if(store.getItem('oc-mini-view')==='network')rawSet.call(store,'oc-mini-view','telemetry');
    }
    migrateSavedDefaults('oc-mini-appearance-v1',
      MINI_DEFAULTS_2026_12_07.appearance,MINI_DEFAULTS_2026_12_10.appearance);
    migrateSavedDefaults('oc-telemetry-netparams',
      MINI_DEFAULTS_2026_12_07.physics,MINI_DEFAULTS_2026_12_10.physics);
    rawSet.call(store,MINI_DEFAULTS_MARKER,'2026-12-10');
  }

  flush(); // what the last page could not send
  function poll(){
    if(document.hidden)return;
    if(!flushTimer)flush();
    request('GET',undefined,false,function(data){
      if(!data||data.rev===rev)return;
      applyRemote(data,true);
    });
  }
  setInterval(poll,POLL_MS);
  document.addEventListener('visibilitychange',function(){if(!document.hidden)poll();});
  // Never replay an old Demo switch on startup or after a failed save.
  var demoSave=Promise.resolve();
  function saveDemo(change){
    demoSave=demoSave.then(async()=>{
      if(!('on' in change)){
        const current=await new Promise(done=>request('GET',undefined,false,done));
        if(!current?.prefs)return false;
        const raw=current.prefs[DEMO];
        if(raw===undefined)return true;
        const state=JSON.parse(raw);
        if(state?.version!==1||typeof state.on!=='boolean')return false;
        if(!state.on)return true;
        change={...state,...change};
      }
      const encoded=JSON.stringify(change);
      const saved=await new Promise(done=>request('PUT',{set:{[DEMO]:encoded}},false,done));
      return saved?.prefs?.[DEMO]===encoded;
    }).catch(()=>false);
    return demoSave;
  }
  window.OrreryPrefs=Object.freeze({synced:synced,flush:flush,saveDemo:saveDemo,get rev(){return rev;}});
})();
