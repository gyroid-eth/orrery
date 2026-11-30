/* Settings -> Protected folders.
 *
 * The ledger belongs to Telemetry: GET/POST /telemetry/protected-roots run its
 * `agentstack-protected-roots` command, which is the only validating writer.
 * This panel lists what that command reports, and adds or removes one folder
 * through it; it never reads or writes protected-roots.json itself.
 *
 * A change is read by the reservation hook on its next call, so the panel says
 * that no agent restarts. When the command is absent, or the ledger is invalid,
 * the fields stay disabled and the command's own words say why.
 *
 * Every value is put in with textContent; nothing here builds HTML from data.
 */
(function(){
  'use strict';
  var ENDPOINT='/telemetry/protected-roots';
  var list=document.getElementById('protectedFoldersList');
  var stateLine=document.getElementById('protectedFoldersState');
  var note=document.getElementById('protectedFoldersNote');
  var input=document.getElementById('protectedFoldersPath');
  var addButton=document.getElementById('protectedFoldersAdd');
  var checkButton=document.getElementById('protectedFoldersCheck');
  var refreshButton=document.getElementById('protectedFoldersRefresh');
  var result=document.getElementById('protectedFoldersResult');
  var popover=document.getElementById('settingsPopover');
  if(!list||!input||!addButton||!checkButton||!refreshButton)return;
  var state=null,busy=false,message='';

  function el(tag,cls,content){var e=document.createElement(tag);if(cls)e.className=cls;if(content!=null)e.textContent=content;return e;}
  function text(code){return code==='telemetry_missing'
    ? 'agentstack-protected-roots was not found, so folders cannot be changed here.'
    : 'Protected folders are unavailable right now.';}
  function editable(){return !!(state&&state.editable);}
  function path(){return input.value.trim();}
  function say(words){result.textContent=words||'';result.hidden=!words;}

  async function call(method,body,action){
    var init={method:method,headers:{'Accept':'application/json'},cache:'no-store'};
    if(body){init.headers['Content-Type']='application/json';init.body=JSON.stringify(body);}
    try{
      var response=await fetch(ENDPOINT+(action?'/'+action:''),init);
      var value=await response.json();
      return value&&typeof value==='object'?value:{ok:false,error:'unavailable'};
    }catch(_){return {ok:false,error:'unavailable'};}
  }

  function row(entry){
    var line=el('div','protected-folder');
    var value=el('span','protected-folder-path',entry.path);
    value.setAttribute('dir','ltr');
    var remove=el('button','oc-btn oc-btn--quiet oc-btn--s');
    remove.type='button';
    remove.dataset.icon='minus';
    remove.title='Stop protecting '+entry.path;
    remove.setAttribute('aria-label','Stop protecting '+entry.path);
    remove.disabled=busy||!editable();
    remove.addEventListener('click',function(){
      if(busy||!editable())return;
      change('remove',{path:entry.path});
    });
    line.append(value,remove);
    return line;
  }

  function render(){
    list.replaceChildren();
    if(!state){
      stateLine.textContent='Checking…';
      if(note)note.textContent='';
      input.disabled=true;addButton.disabled=true;checkButton.disabled=true;
      return;
    }
    var roots=Array.isArray(state.roots)?state.roots:[];
    stateLine.textContent='State: '+(state.state||'unknown');
    if(!state.available){
      if(note)note.textContent=text(state.reason);
    }else if(!state.editable){
      if(note)note.textContent=state.message||'The ledger could not be read, so editing is off.';
    }else if(note){
      note.textContent='Changes apply on the next tool call; agents do not restart.';
    }
    if(!roots.length){
      if(state.available&&state.state!=='invalid'){
        list.append(el('div','settings-help',
          state.state==='unmigrated'?'No folders are protected yet.':'No folders are protected.'));
      }
    }else{
      roots.forEach(function(entry){list.append(row(entry));});
    }
    input.disabled=busy||!editable();
    addButton.disabled=busy||!editable();
    checkButton.disabled=busy||!editable();
    if(window.OrreryButtonLanguage&&window.OrreryButtonLanguage.upgrade)window.OrreryButtonLanguage.upgrade(list);
  }

  async function refresh(){
    busy=true;say('');render();
    var value=await call('GET');
    busy=false;
    if(value.ok){state=value;}
    else{message=value.message||text(value.error);state={ok:true,available:true,editable:false,state:'invalid',reason:value.error||'unavailable',message:message,roots:[]};}
    render();
  }

  async function change(action,body){
    busy=true;say('');render();
    var value=await call('POST',body,action);
    busy=false;
    if(value.ok){
      state=value;message='';
      if(action==='check'){
        if(value.match){
          say('Already inside '+value.match+'.'+(value.reservation_key?' Reservation key: '+value.reservation_key:''));
        }else{
          say('Not protected yet. Add this folder to protect it.');
        }
      }else if(action==='add'){
        say(value.changed?'Added '+value.normalized_path+'.':'Already protected.');
        if(Array.isArray(value.warnings)&&value.warnings.indexOf('BROAD_ROOT')>=0){
          say(result.textContent+' This folder covers everything under it.');
        }
        if(value.changed)input.value='';
      }else{
        say(value.changed?'Removed.':'Not in the list.');
      }
    }else{
      message=value.message||text(value.error);
      say(message);
      if(!state)state={ok:true,available:true,editable:false,state:'invalid',
        reason:value.error||'unavailable',message:message,roots:[]};
    }
    render();
  }

  function act(action){
    var value=path();
    if(!value||busy||!editable())return;
    change(action,{path:value});
  }

  addButton.addEventListener('click',function(){act('add');});
  checkButton.addEventListener('click',function(){act('check');});
  refreshButton.addEventListener('click',function(){if(!busy)refresh();});
  input.addEventListener('keydown',function(event){
    if(event.key==='Enter'){event.preventDefault();act('add');}
  });
  if(popover)popover.addEventListener('toggle',function(event){
    if(event.newState==='open'){message='';say('');refresh();}
  });
  window.OrreryProtectedFolders=Object.freeze({refresh:refresh});
})();
