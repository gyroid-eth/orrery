"""Desktop New agent can launch on another connected machine.

The remote catalog, folders, launch and status all travel through the peer
relay's mobile ``view/spawn`` family. The default stays on this machine; the
chooser only appears when a second machine is configured.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from test_cockpit_tour import tour_browser  # noqa: F401


def test_machine_choice_uses_the_remote_catalog_and_opens_the_agent(tour_browser):
    client, evaluate = tour_browser
    result = evaluate(r'''(async()=>{
      const state={posts:[],opened:[],gets:[],statusCalls:0};
      const localCatalog={providers:[{id:'claude',label:'Claude',program:'claude-code',locality:'cloud',
        models:[{id:'local-model',default:true,harnesses:[{id:'claude-code',available:true,default:true}]}]}],
        naming:{scientists:['Tesla'],adjectives:['Bold'],taken:[]},dirs:[{path:'/local/work',label:'work'}]};
      const remoteCatalog={catalog:'a'.repeat(32),configurable:true,
        models:[{model:'gemini-3.8-flash',provider:'gemini',provider_label:'Antigravity',locality:'local',default:true,
          harnesses:[{id:'antigravity',key:'antigravity',label:'Antigravity',default:true,
            efforts:['low','medium','high'],default_effort:'high',effort_required:true}]}],
        directories:[{path:'/remote/work',label:'Remote work'},{path:'/remote/work/projects',label:'projects'}]};
      const machines=[
        {id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,shareable:true,color:'#f2b65a',glyph:'◆',glyph_id:'diamond'},
        {id:'inst-b',name:'Beta',slug:'beta',peer_label:'beta',isLocal:false,shareable:true,
          color:'#68b6d6',glyph:'▲',glyph_id:'triangle',connection:{state:'connected'}},
        {id:'inst-c',name:'Gamma',slug:'gamma',peer_label:'gamma',isLocal:false,shareable:true,
          color:'#b48ef0',glyph_id:'emoji',emoji:'⚙',connection:{state:'offline',label:'Offline'}}];
      peerLatestSnapshot={configured:true,machines,agents:[],messages:[]};
      peerSnapshotConfigState='configured';
      const reply=data=>({ok:true,status:200,json:async()=>data});
      window.fetch=async(url,options={})=>{
        state.gets.push(url);
        if(url==='/telemetry/spawn-catalog')return reply(localCatalog);
        if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/local/work',home:'/home/u',dirs:[]});
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method!=='POST')return reply(remoteCatalog);
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method==='POST'){
          state.posts.push(JSON.parse(options.body));
          return reply({state:'launching',name:'RemoteCurie'});
        }
        if(url.startsWith('/telemetry/peer-relay/beta/view/spawn/status')){
          state.statusCalls=(state.statusCalls||0)+1;
          if(state.statusCalls===1)throw new Error('status network drop');
          return reply({state:'ready',name:'RemoteCurie'});
        }
        throw new Error('unexpected '+url);
      };
      openRemoteAgentTab=(agent,machine)=>{state.opened.push([agent.name,machine.slug]);};
      openSpawnModal();
      await new Promise(resolve=>setTimeout(resolve,120));
      const button=document.getElementById('spawnMachineButton');
      const before={visible:!button.hidden,title:button.title,label:button.textContent.trim(),
        checked:document.querySelector('#spawnMachineMenu [aria-checked=true]')?.dataset.machineSlug,
        rows:document.querySelectorAll('#spawnMachineMenu button').length,
        gammaDisabled:document.querySelector('#spawnMachineMenu [data-machine-slug=gamma]').getAttribute('aria-disabled'),
        shapes:['◆','▲','●','■','⬢'].some(glyph=>document.getElementById('spawnMachineMenu').textContent.includes(glyph)),
        emoji:document.querySelector('#spawnMachineMenu [data-machine-slug=gamma]').textContent.includes('⚙')};
      button.click();
      await new Promise(resolve=>setTimeout(resolve,50));
      const menuStyle={display:getComputedStyle(document.querySelector('#spawnMachineMenu button')).display,
        dotWidth:document.querySelector('#spawnMachineMenu .spawn-machine-dot').getBoundingClientRect().width,
        alphaNameLeft:document.querySelector('#spawnMachineMenu [data-machine-slug=""] .spawn-machine-name').getBoundingClientRect().left,
        gammaNameLeft:document.querySelector('#spawnMachineMenu [data-machine-slug=gamma] .spawn-machine-name').getBoundingClientRect().left};
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(resolve=>setTimeout(resolve,120));
      spawnModelButton.click();
      const remote={focused:document.activeElement===modelChoices.querySelector('input:checked'),
        model:document.getElementById('spawnModelLabel').textContent,
        folder:document.getElementById('spawnDirSelected').textContent,
        tools:document.getElementById('spawnTools').hidden,
        providers:document.getElementById('providerTabs').hidden,
        nameChip:document.getElementById('spawnNameButton').hidden,
        launch:document.getElementById('spawnSubmit').disabled,
        effort:effortChoices.querySelector('input')?.getAttribute('aria-valuetext'),
        gets:state.gets.filter(url=>url.includes('/view/spawn'))};
      const task=document.getElementById('spawnTask');
      task.value='Check the remote workspace.';task.dispatchEvent(new Event('input'));
      const ready=document.getElementById('spawnSubmit').disabled;
      effortChoices.querySelector('input').value=0;effortChoices.querySelector('input').dispatchEvent(new Event('input'));
      await submitSpawn(new Event('submit',{cancelable:true}));
      const posted=state.posts[0]||null;
      return {before,menuStyle,remote,ready,statusGets:state.gets.filter(url=>url.includes('/view/spawn/status')),
        posted,opened:state.opened,open:spawnOverlay.classList.contains('on')};
    })()''')
    assert result['before']['visible']
    assert result['before']['title'] == 'Machine: Alpha'
    assert result['before']['checked'] == ''
    assert result['before']['rows'] == 3
    assert result['before']['gammaDisabled'] == 'true'
    assert result['before']['shapes'] is False
    assert result['before']['emoji'] is True
    assert result['menuStyle']['display'] == 'grid'
    assert result['menuStyle']['dotWidth'] > 0
    assert abs(result['menuStyle']['alphaNameLeft'] - result['menuStyle']['gammaNameLeft']) < 0.5
    assert result['remote']['model'].startswith('gemini-3.8-flash')
    assert result['remote']['folder'] == 'work'
    assert result['remote']['tools'] is True
    assert result['remote']['providers'] is True
    assert result['remote']['focused']
    assert result['remote']['launch'] is True
    assert result['remote']['effort'] == 'high'
    assert result['ready'] is False
    assert result['remote']['gets'] == ['/telemetry/peer-relay/beta/view/spawn']
    assert len(result['statusGets']) == 2 and result['statusGets'][0].startswith(
        '/telemetry/peer-relay/beta/view/spawn/status?receipt=')
    posted = result['posted']
    assert posted['catalog'] == 'a' * 32
    assert posted['model'] == 0 and posted['directory'] == 0 and posted['harness'] == 'antigravity'
    assert posted['effort'] == 'low' and posted['role'] == ''
    assert posted['computer'] is False and posted['browser'] is False
    assert 'name' not in posted and 'tools' not in posted
    assert result['opened'] == [['RemoteCurie', 'beta']]
    assert result['open'] is False

    shot = os.environ.get('ORRERY_SPAWN_SHOT')
    if shot:
        # Two synthetic machines: the chooser, then the remote form.
        evaluate('''(async()=>{
          document.querySelector('.flight-guide .flight-close')?.click();
          toastEl.className='toast';
          openSpawnModal();await new Promise(r=>setTimeout(r,120));
          const task=document.getElementById('spawnTask');
          task.value='Check the remote workspace.';task.dispatchEvent(new Event('input'));
          document.getElementById('spawnMachineButton').click();
          await new Promise(r=>setTimeout(r,80));return true;})()''')
        captured = client.call('Page.captureScreenshot', format='png', captureBeyondViewport=False)
        target = Path(shot)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(captured['data']))
        menu_target = target.with_name(target.stem + '-menu' + target.suffix)
        menu_target.write_bytes(target.read_bytes())
        # Keep the form shot as the selected machine, not the open menu.
        evaluate('''(async()=>{
          document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
          await new Promise(r=>setTimeout(r,120));return true;})()''')
        captured = client.call('Page.captureScreenshot', format='png', captureBeyondViewport=False)
        target.write_bytes(base64.b64decode(captured['data']))

    assert evaluate('''(async()=>{
      peerLatestSnapshot={configured:true,machines:[{id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,
        shareable:true,color:'#f2b65a'}],agents:[],messages:[]};
      spawnMachines=[];spawnMachineSlug='';await loadSpawnMachines();
      return document.getElementById('spawnMachineButton').hidden;
    })()''')


def test_remote_round_trip_restores_local_payload_and_draft(tour_browser):
    """Returning to this machine launches exactly what the local form had,
    and a task typed while the other machine was selected survives a close."""
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{
      const state={posts:[],opened:[]};
      const localCatalog={providers:[{id:'claude',label:'Claude',program:'claude-code',locality:'cloud',
        models:[{id:'local-model',default:true,harnesses:[{id:'claude-code',available:true,default:true}]}]}],
        naming:{scientists:['Tesla'],adjectives:['Bold'],taken:[]},dirs:[{path:'/local/work',label:'work'}]};
      const remoteCatalog={catalog:'b'.repeat(32),configurable:true,
        models:[{model:'remote-mini',provider:'beta-gpu',provider_label:'Beta connection',locality:'local',default:true,
          harnesses:[{id:'hermes',key:'hermes',label:'Hermes',default:true,efforts:['low','high'],default_effort:'high'}]}],
        directories:[{path:'/remote/work',label:'Remote work'}]};
      peerLatestSnapshot={configured:true,machines:[
        {id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,shareable:true,color:'#f2b65a'},
        {id:'inst-b',name:'Beta',slug:'beta',peer_label:'beta',isLocal:false,shareable:true,color:'#68b6d6',
          connection:{state:'connected'}}],agents:[],messages:[]};
      peerSnapshotConfigState='configured';
      const reply=data=>({ok:true,status:200,json:async()=>data});
      window.fetch=async(url,options={})=>{
        if(url==='/telemetry/spawn-catalog')return reply(localCatalog);
        if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/local/work',home:'/home/u',dirs:[]});
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method!=='POST')return reply(remoteCatalog);
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method==='POST'){
          state.posts.push(JSON.parse(options.body));return reply({state:'ready',name:'RemoteCurie'});
        }
        throw new Error('unexpected '+url);
      };
      openRemoteAgentTab=(agent,machine)=>state.opened.push([agent.name,machine.slug]);
      openSpawnModal();await new Promise(r=>setTimeout(r,150));
      spawnTask.value='Local task';spawnTask.dispatchEvent(new Event('input'));
      const before=spawnPayloadFromForm();
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(r=>setTimeout(r,150));
      const remoteDir=spawnDirPath;
      spawnTask.value='Remote task';spawnTask.dispatchEvent(new Event('input'));
      const remoteDiscardHidden=spawnDiscardDraft.hidden;
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=""]').click();
      await new Promise(r=>setTimeout(r,250));
      const after=spawnPayloadFromForm();
      const strip=payload=>{const copy={...payload};delete copy.task;return JSON.stringify(copy);};
      closeSpawnModal();
      const draft=JSON.parse(readSpawnDraft());
      openSpawnModal();await new Promise(r=>setTimeout(r,250));
      const reopened={task:spawnTask.value,machine:spawnMachineSlug,dir:spawnDirPath,
        discardHidden:spawnDiscardDraft.hidden};
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(r=>setTimeout(r,150));
      spawnTask.value='Done task';spawnTask.dispatchEvent(new Event('input'));
      await submitSpawn(new Event('submit',{cancelable:true}));
      return {before,after,beforeBody:strip(before),afterBody:strip(after),remoteDir,remoteDiscardHidden,draft,reopened,
        cleared:readSpawnDraft(),opened:state.opened,open:spawnOverlay.classList.contains('on')};
    })()''')
    assert result['remoteDir'] == '/remote/work'
    assert result['remoteDiscardHidden'] is True
    assert result['before']['dir'] == '/local/work'
    assert result['after']['dir'] == '/local/work'
    assert result['beforeBody'] == result['afterBody']
    assert result['draft']['task'] == 'Remote task'
    assert result['draft']['dir'] == '/local/work'
    assert result['reopened']['task'] == 'Remote task'
    assert result['reopened']['machine'] == ''
    assert result['reopened']['dir'] == '/local/work'
    assert result['cleared'] is None
    assert result['opened'] == [['RemoteCurie', 'beta']]
    assert result['open'] is False


def test_remote_completion_keeps_a_reopened_form_open(tour_browser):
    """A launch that finishes after the modal was closed and reopened must not
    close the new form; the same form revision guard as a local launch."""
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{
      const state={opened:[]};
      const localCatalog={providers:[{id:'claude',label:'Claude',program:'claude-code',locality:'cloud',
        models:[{id:'local-model',default:true,harnesses:[{id:'claude-code',available:true,default:true}]}]}],
        naming:{scientists:['Tesla'],adjectives:['Bold'],taken:[]},dirs:[{path:'/local/work',label:'work'}]};
      const remoteCatalog={catalog:'c'.repeat(32),configurable:true,
        models:[{model:'remote-mini',provider:'beta-gpu',provider_label:'Beta connection',locality:'local',default:true,
          harnesses:[{id:'hermes',key:'hermes',label:'Hermes',default:true,efforts:['low'],default_effort:'low'}]}],
        directories:[{path:'/remote/work',label:'Remote work'}]};
      peerLatestSnapshot={configured:true,machines:[
        {id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,shareable:true,color:'#f2b65a'},
        {id:'inst-b',name:'Beta',slug:'beta',peer_label:'beta',isLocal:false,shareable:true,color:'#68b6d6',
          connection:{state:'connected'}}],agents:[],messages:[]};
      const reply=data=>({ok:true,status:200,json:async()=>data});
      window.fetch=async(url,options={})=>{
        if(url==='/telemetry/spawn-catalog')return reply(localCatalog);
        if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/local/work',home:'/home/u',dirs:[]});
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method!=='POST')return reply(remoteCatalog);
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method==='POST')return reply({state:'launching',name:'RemoteCurie'});
        if(url.startsWith('/telemetry/peer-relay/beta/view/spawn/status'))return reply({state:'ready',name:'RemoteCurie'});
        throw new Error('unexpected '+url);
      };
      openRemoteAgentTab=(agent,machine)=>state.opened.push([agent.name,machine.slug]);
      openSpawnModal();await new Promise(r=>setTimeout(r,150));
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(r=>setTimeout(r,150));
      spawnTask.value='Remote launch';spawnTask.dispatchEvent(new Event('input'));
      const running=submitSpawn(new Event('submit',{cancelable:true}));
      await new Promise(r=>setTimeout(r,60));
      closeSpawnModal();
      openSpawnModal();
      await new Promise(r=>setTimeout(r,150));
      const during={open:spawnOverlay.classList.contains('on'),task:spawnTask.value,machine:spawnMachineSlug};
      await running;
      await new Promise(r=>setTimeout(r,120));
      return {during,after:{open:spawnOverlay.classList.contains('on'),opened:state.opened,
        task:spawnTask.value,draft:readSpawnDraft()}};
    })()''')
    assert result['during']['open'] is True
    assert result['during']['task'] == 'Remote launch'
    assert result['during']['machine'] == ''
    assert result['after']['open'] is True
    assert result['after']['opened'] == [['RemoteCurie', 'beta']]


def test_returning_to_this_machine_and_reopening_restore_the_provider_tabs(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{
      const localCatalog={providers:[{id:'claude',label:'Claude',program:'claude-code',locality:'cloud',
        models:[{id:'local-model',default:true,harnesses:[{id:'claude-code',available:true,default:true}]}]}],
        naming:{scientists:['Tesla'],adjectives:['Bold'],taken:[]},dirs:[{path:'/local/work',label:'work'}]};
      const remoteCatalog={catalog:'d'.repeat(32),configurable:true,
        models:[{model:'remote-mini',provider:'beta-gpu',provider_label:'Beta connection',locality:'local',default:true,
          harnesses:[{id:'hermes',key:'hermes',label:'Hermes',default:true}]}],
        directories:[{path:'/remote/work',label:'Remote work'}]};
      peerLatestSnapshot={configured:true,machines:[
        {id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,shareable:true,color:'#f2b65a'},
        {id:'inst-b',name:'Beta',slug:'beta',peer_label:'beta',isLocal:false,shareable:true,color:'#68b6d6',
          connection:{state:'connected'}}],agents:[],messages:[]};
      peerSnapshotConfigState='configured';
      const reply=data=>({ok:true,status:200,json:async()=>data});
      window.fetch=async(url,options={})=>{
        if(url==='/telemetry/spawn-catalog')return reply(localCatalog);
        if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/local/work',home:'/home/u',dirs:[]});
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method!=='POST')return reply(remoteCatalog);
        throw new Error('unexpected '+url);
      };
      const tabHidden=()=>document.getElementById('providerTabs').hidden;
      openSpawnModal();await new Promise(r=>setTimeout(r,150));
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(r=>setTimeout(r,150));
      const remoteHidden=tabHidden();
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=""]').click();
      await new Promise(r=>setTimeout(r,250));
      const localHidden=tabHidden();
      const localButtons=document.querySelectorAll('#providerTabs button').length;
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(r=>setTimeout(r,150));
      closeSpawnModal();
      openSpawnModal();await new Promise(r=>setTimeout(r,150));
      const reopenedHidden=tabHidden();
      return {remoteHidden,localHidden,localButtons,reopenedHidden};
    })()''')
    assert result['remoteHidden'] is True
    assert result['localHidden'] is False
    assert result['localButtons'] > 0
    assert result['reopenedHidden'] is False


def test_machine_menu_does_not_switch_while_a_remote_launch_is_pending(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{
      const localCatalog={providers:[{id:'claude',label:'Claude',program:'claude-code',locality:'cloud',
        models:[{id:'local-model',default:true,harnesses:[{id:'claude-code',available:true,default:true}]}]}],
        naming:{scientists:['Tesla'],adjectives:['Bold'],taken:[]},dirs:[{path:'/local/work',label:'work'}]};
      const remoteCatalog={catalog:'e'.repeat(32),configurable:true,
        models:[{model:'remote-mini',provider:'beta-gpu',provider_label:'Beta connection',locality:'local',default:true,
          harnesses:[{id:'hermes',key:'hermes',label:'Hermes',default:true}]}],
        directories:[{path:'/remote/work',label:'Remote work'}]};
      peerLatestSnapshot={configured:true,machines:[
        {id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,shareable:true,color:'#f2b65a'},
        {id:'inst-b',name:'Beta',slug:'beta',peer_label:'beta',isLocal:false,shareable:true,color:'#68b6d6',
          connection:{state:'connected'}}],agents:[],messages:[]};
      peerSnapshotConfigState='configured';
      let releaseStatus=null;
      const reply=data=>({ok:true,status:200,json:async()=>data});
      window.fetch=async(url,options={})=>{
        if(url==='/telemetry/spawn-catalog')return reply(localCatalog);
        if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/local/work',home:'/home/u',dirs:[]});
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method!=='POST')return reply(remoteCatalog);
        if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method==='POST')return reply({state:'launching',name:'RemoteCurie'});
        if(url.startsWith('/telemetry/peer-relay/beta/view/spawn/status')){
          return new Promise(resolve=>{releaseStatus=()=>resolve(reply({state:'ready',name:'RemoteCurie'}));});
        }
        throw new Error('unexpected '+url);
      };
      openSpawnModal();await new Promise(r=>setTimeout(r,150));
      document.getElementById('spawnMachineButton').click();
      document.querySelector('#spawnMachineMenu [data-machine-slug=beta]').click();
      await new Promise(r=>setTimeout(r,150));
      spawnTask.value='Remote launch';spawnTask.dispatchEvent(new Event('input'));
      const running=submitSpawn(new Event('submit',{cancelable:true}));
      for(let i=0;i<100&&!releaseStatus;i++)await new Promise(r=>setTimeout(r,30));
      const busy=spawnFormIsBusy();
      document.getElementById('spawnMachineButton').click();
      const local=document.querySelector('#spawnMachineMenu [data-machine-slug=""]');
      if(local)local.click();
      await new Promise(r=>setTimeout(r,80));
      const during={busy,slug:spawnMachineSlug,label:document.getElementById('spawnMachineLabel').textContent};
      if(releaseStatus)releaseStatus();else throw new Error('status was not requested');
      await running;
      return during;
    })()''')
    assert result['busy'] is True
    assert result['slug'] == 'beta'
    assert result['label'] == 'Beta'


# What a current peer relay publishes: three harnesses, Temporary Chrome
# missing with its reason, and Codex without My Browser or ego lite.
CHOICES_SETUP = r'''
  const state={posts:[],opened:[],refuse:null};
  const localCatalog={providers:[{id:'claude',label:'Claude',program:'claude-code',locality:'cloud',
    models:[{id:'local-model',default:true,harnesses:[{id:'claude-code',available:true,default:true}]}]}],
    naming:{scientists:['Tesla'],adjectives:['Bold'],taken:[]},dirs:[{path:'/local/work',label:'work'}]};
  const temporary='Install Node.js and npx to use Temporary Chrome.';
  const remoteCatalog={catalog:'f'.repeat(32),configurable:true,launch_choices:1,
    naming:{scientists:['Curie','Hopper'],adjectives:['Bold','Quiet']},
    browser_ego_profiles:{public:true,login:false,login_count:2},
    models:[{model:'inkling-2-mini',provider:'strata-epyc',provider_label:'Beta connection',locality:'local',default:true,
      harnesses:[
        {id:'claude-code',key:'claude-code',label:'Claude Code',default:true,efforts:[],default_effort:null,
          effort_required:false,computer_modes:['off','view','control'],browser_modes:['off','personal','ego'],
          browser_temporary_reason:temporary,personal_browser:{id:'chrome',state:'ready',reason:'',unavailable:false}},
        {id:'codex-cli',key:'codex',label:'Codex',efforts:['low','high'],default_effort:'high',effort_required:false,
          computer_modes:['off','view','control'],browser_modes:['off','personal'],browser_temporary_reason:temporary,
          browser_ego_reason:'ego lite for Codex needs a sandbox.',
          personal_browser:{id:'chrome',state:'stopped',reason:'Start Google Chrome.',unavailable:true}},
        {id:'hermes',key:'hermes',label:'Hermes',efforts:[],default_effort:null,effort_required:false,
          computer_modes:['off','view','control'],browser_modes:['off'],browser_temporary_reason:temporary}]}],
    directories:[{path:'/remote/work',label:'Remote work'}]};
  peerLatestSnapshot={configured:true,machines:[
    {id:'inst-a',name:'Alpha',slug:'alpha',isLocal:true,shareable:true,color:'#f2b65a'},
    {id:'inst-b',name:'Beta',slug:'beta',peer_label:'beta',isLocal:false,shareable:true,color:'#68b6d6',
      connection:{state:'connected'}}],agents:[],messages:[]};
  peerSnapshotConfigState='configured';
  const reply=(data,status=200)=>({ok:status<400,status,json:async()=>data});
  window.fetch=async(url,options={})=>{
    if(url==='/telemetry/spawn-catalog')return reply(localCatalog);
    if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/local/work',home:'/home/u',dirs:[]});
    if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method!=='POST')return reply(remoteCatalog);
    if(url==='/telemetry/peer-relay/beta/view/spawn'&&options.method==='POST'){
      state.posts.push(JSON.parse(options.body));
      return state.refuse?reply({error:'invalid_launch',reason:state.refuse},400):reply({state:'ready',name:'BoldCurie'});
    }
    throw new Error('unexpected '+url);
  };
  openRemoteAgentTab=(agent,machine)=>state.opened.push([agent.name,machine.slug]);
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  const chooseMachine=async slug=>{
    document.getElementById('spawnMachineButton').click();
    document.querySelector(`#spawnMachineMenu [data-machine-slug="${slug}"]`).click();
    await wait(200);
  };
  const browserMenu=()=>Object.fromEntries(spawnBrowserChoices.map(([mode,button])=>
    [mode,{hidden:button.hidden,disabled:button.disabled,title:button.title,
      note:button.querySelector('.spawn-mode-why')?.textContent??''}]));
  const tools=()=>({hidden:spawnTools.hidden,computerHidden:spawnComputerUse.hidden,browserHidden:spawnBrowserUse.hidden,
    computer:spawnComputerUse.dataset.computerMode??spawnComputerUse.getAttribute('aria-checked'),
    browser:spawnBrowserUse.dataset.browserMode??spawnBrowserUse.getAttribute('aria-checked'),
    browserTitle:spawnBrowserUse.title});
  const harnesses=()=>({hidden:spawnHarnessBar.hidden||spawnHarnesses.hidden,
    labels:[...spawnHarnesses.querySelectorAll('button')].map(b=>b.textContent),
    pressed:spawnHarnesses.querySelector('[aria-pressed=true]')?.dataset.harness||null});
'''


def test_late_local_catalog_keeps_remote_picker(tour_browser):
    _, evaluate = tour_browser
    assert evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      let finish;
      const pending=new Promise(resolve=>{finish=resolve;});
      loadSpawnCatalog=()=>pending;
      openSpawnModal();
      spawnCatalog={providers:[{id:'connection',locality:'local',models:[{id:'local-only'}]}]};
      selFamily='local';renderProviderTabs();
      await chooseMachine('beta');
      const row=modelChoices.querySelector('input:checked');
      finish();await pending;
      return [row?.isConnected,modelChoices.querySelector('.model-choice-name')?.textContent];
    })()''') == [True, 'inkling-2-mini']


def test_remote_catalog_ignores_stale_success_and_failure_after_return(tour_browser):
    _, evaluate = tour_browser
    assert evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      openSpawnModal();await loadSpawnCatalog();
      const requests=[],loads=[],load=loadRemoteSpawnCatalog,original=window.fetch;
      window.fetch=(url,options)=>url.endsWith('/view/spawn')?
        new Promise((resolve,reject)=>requests.push({resolve,reject})):original(url,options);
      loadRemoteSpawnCatalog=()=>loads.push(load());
      for(const slug of ['beta','gamma','beta','gamma','beta'])chooseSpawnMachine(slug);
      requests[4].resolve(reply(remoteCatalog));await loads[4];
      const row=modelChoices.querySelector('input:checked');
      requests[0].resolve(reply({...remoteCatalog,models:[{...remoteCatalog.models[0],model:'obsolete'}]}));
      requests[2].reject(new Error('obsolete'));
      for(const i of [1,3])requests[i].resolve(reply(remoteCatalog));
      await Promise.all(loads);
      return [row?.isConnected,remoteSpawnModel()?.model,spawnProblem];
    })()''') == [True, 'inkling-2-mini', '']


def test_remote_picker_families_search_and_catalog_identity(tour_browser):
    client, evaluate = tour_browser
    evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      document.querySelectorAll('.flight-close').forEach(e=>e.click());
      const models=['claude','codex','gemini','opencode-go','deepseek','connection'].flatMap(provider=>
        Array.from({length:provider==='codex'?8:provider==='connection'?2:1},(_,index)=>({
          provider,provider_label:provider,model:provider==='connection'?'glm-5.3-flash':provider+'-test-'+index,
          ...(provider==='connection'?{locality:'local',url_index:index,url_key:'key-'+index}:{}),
          harnesses:remoteCatalog.models[0].harnesses})));
      remoteCatalog.models=models;
      localCatalog.providers=[...new Set(models.map(m=>m.provider))].map(id=>({
        id,locality:id==='connection'?'local':'cloud',dynamic_models:id==='connection',
        models:models.filter(m=>m.provider===id).map(m=>({...m,id:m.model,
          harnesses:m.harnesses.map(h=>({...h,available:true}))}))}));
      window.showPicker=async remote=>{
        if(remote){dismissSpawnSheet();await chooseMachine('beta');}
        spawnModelButton.click();
        providerTabs.querySelector('[data-family=codex]').click();
        spawnModelSearch.focus();
      };
      window.postedModels=state.posts;
      openSpawnModal();await wait(200);await showPicker(false);
    })()''')
    for target in ('local', 'remote'):
        if target == 'remote':
            evaluate('showPicker(true)')
        if folder := os.environ.get('ORRERY_PICKER_SHOTS'):
            evaluate('new Promise(resolve=>setTimeout(resolve,650))')
            shot = client.call('Page.captureScreenshot', format='png')
            (Path(folder) / f'{target}.png').write_bytes(base64.b64decode(shot['data']))
    client.call('Emulation.setDeviceMetricsOverride', width=740, height=800, deviceScaleFactor=1, mobile=False)
    result = evaluate(r'''(async()=>{
      window.dispatchEvent(new Event('resize'));
      const box=spawnModelSheet.getBoundingClientRect();
      const fits=box.width>0&&box.left>=0&&box.right<=innerWidth&&box.bottom<=innerHeight;
      const tabs=[...providerTabs.querySelectorAll('button')].map(b=>b.dataset.family);
      const click=id=>providerTabs.querySelector('[data-family="'+id+'"]').click();
      const search=value=>{spawnModelSearch.value=value;spawnModelSearch.dispatchEvent(new Event('input'));};
      const rows=tabs.map(id=>{
        click(id);
        return [id,modelChoices.querySelectorAll('input').length,!spawnModelSearchField.hidden,
          spawnModelMark.querySelector('img').getAttribute('src').split('/').pop(),
          modelChoices.querySelectorAll('.model-choice-note').length];
      });
      click('opencode-go');
      document.documentElement.dataset.colorTheme='light';
      const light=getComputedStyle(spawnModelMark.querySelector('img')).content.includes('opencode-go-light.svg');
      document.documentElement.dataset.colorTheme='dark';
      click('codex');search('missing');
      const empty=modelChoices.textContent;
      search('test-7');
      spawnModelSearch.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}));
      const selected=spawnRemoteModel;
      click('local');search('URL 2');
      spawnModelSearch.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown'}));
      const focused=document.activeElement.value;
      document.activeElement.click();
      const key=remoteSpawnModel().url_key;
      spawnTask.value='Test';await submitRemoteSpawn();
      return {rows,empty,selected,focused,key,index:postedModels[0].model,light,fits};
    })()''')
    assert result == dict(rows=[
        ['claude', 1, False, 'anthropic.svg', 0],
        ['codex', 8, True, 'openai.svg', 0],
        ['gemini', 1, False, 'google.svg', 0],
        ['opencode-go', 1, False, 'opencode-go-dark.svg', 0],
        ['deepseek', 1, False, 'deepseek.svg', 0],
        ['local', 2, True, 'glm.svg', 2],
    ], empty='No models found. Try another name.', selected=8, focused='13', key='key-1',
        index=13, light=True, fits=True)


def test_remote_form_offers_that_machines_harnesses_tools_and_names(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      openSpawnModal();await wait(150);
      await chooseMachine('beta');
      if(providerTabs.hidden||providerTabs.querySelectorAll('button').length!==1||
         !providerTabs.querySelector('[data-family=local]'))throw Error('Expected only the local family');
      const claude={harnesses:harnesses(),tools:tools(),menu:browserMenu(),nameChip:spawnNameButton.hidden,
        strip:[...agentStrip.querySelectorAll('[data-scientist]')].map(b=>b.dataset.scientist)};
      spawnHarnesses.querySelector('[data-harness="codex-cli"]').click();await wait(50);
      const codex={harnesses:harnesses(),tools:tools(),menu:browserMenu(),effort:spawnRemoteEffort,
        chip:spawnModelButton.title};
      spawnHarnesses.querySelector('[data-harness="claude-code"]').click();await wait(50);
      spawnComputerUse.click();await wait(30);
      [...spawnComputerMenu.querySelectorAll('button')].find(b=>b.textContent==='View').click();
      spawnBrowserUse.click();await wait(30);
      spawnBrowserChoices.find(([mode])=>mode==='ego')[1].click();await wait(30);
      const egoBlocked={disabled:spawnSubmit.disabled,status:spawnStatus.textContent};
      spawnEgoAuth.querySelector('[data-ego-auth=login]').click();await wait(30);
      const loginBlocked=spawnStatus.textContent;
      spawnEgoAuth.querySelector('[data-ego-auth=public]').click();await wait(30);
      if(spawnBrowserMenu.matches(':popover-open'))spawnBrowserMenu.hidePopover();
      agentStrip.querySelector('[data-scientist=Curie]').click();await wait(30);
      spawnAdjective.value='Bold';spawnAdjective.dispatchEvent(new Event('input'));
      spawnRole.value='Reviewer';spawnRole.dispatchEvent(new Event('input'));
      spawnTask.value='Check the remote browser.';spawnTask.dispatchEvent(new Event('input'));
      const ready=spawnSubmit.disabled;
      await submitSpawn(new Event('submit',{cancelable:true}));
      return {claude,codex,egoBlocked,loginBlocked,ready,posted:state.posts[0]||null,opened:state.opened};
    })()''')
    claude, codex = result['claude'], result['codex']
    assert claude['harnesses'] == {'hidden': False, 'labels': ['Claude Code', 'Codex', 'Hermes'], 'pressed': 'claude-code'}
    assert claude['tools']['hidden'] is False
    assert claude['tools']['computer'] == 'control' and claude['tools']['browser'] == 'personal'
    temporary = 'Install Node.js and npx to use Temporary Chrome.'
    assert claude['menu']['temporary'] == {'hidden': False, 'disabled': True, 'title': temporary, 'note': temporary}
    assert claude['menu']['ego']['hidden'] is False and claude['menu']['ego']['disabled'] is False
    assert claude['menu']['personal']['disabled'] is False and claude['menu']['personal']['note'] == ''
    assert claude['nameChip'] is False and claude['strip'] == ['Curie', 'Hopper']
    assert codex['harnesses']['pressed'] == 'codex-cli' and codex['effort'] == 'high'
    assert 'Codex' in codex['chip']
    assert codex['tools']['browser'] == 'off'
    assert codex['menu']['personal'] == {'hidden': False, 'disabled': True, 'title': 'Start Google Chrome.',
                                     'note': 'Start Google Chrome.'}
    assert codex['menu']['ego'] == {'hidden': False, 'disabled': True, 'title': 'ego lite for Codex needs a sandbox.',
                                'note': 'ego lite for Codex needs a sandbox.'}
    assert codex['menu']['temporary']['title'] == temporary
    assert result['egoBlocked'] == {'disabled': True, 'status': 'Choose No sign-in or Sign in for ego lite.'}
    assert result['loginBlocked'] == 'Sign in needs exactly one ego lite login profile on that machine.'
    assert result['ready'] is False
    posted = result['posted']
    assert posted['harness'] == 'claude-code' and posted['computer'] == 'view'
    assert posted['browser_mode'] == 'ego' and posted['browser_auth'] == 'public' and 'browser' not in posted
    assert posted['name'] == 'BoldCurie' and posted['role'] == 'Reviewer'
    assert result['opened'] == [['BoldCurie', 'beta']]


def test_remote_temporary_label_comes_from_the_selected_harness(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      localCatalog.browser={temporary_browser_name:'Brave'};
      const remote=remoteCatalog.models[0].harnesses[0];
      remote.browser_modes.push('temporary');
      remote.temporary_browser_name='Edge';
      delete remote.browser_temporary_reason;
      openSpawnModal();await wait(150);
      await chooseMachine('beta');
      spawnBrowserUse.click();await wait(30);
      const choice=spawnBrowserChoices.find(([mode])=>mode==='temporary')[1];
      const label=choice.textContent;
      choice.click();
      return {label,title:spawnBrowserUse.title,mode:spawnBrowserUse.dataset.browserMode};
    })()''')
    assert result['label'] == 'Temporary Edge'
    assert result['title'].startswith('Browser: Temporary Edge')
    assert result['mode'] == 'temporary'


def test_remote_refusal_reason_stays_in_the_form(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      state.refuse='My Browser: Start Google Chrome.';
      openSpawnModal();await wait(150);
      await chooseMachine('beta');
      spawnTask.value='Use my browser.';spawnTask.dispatchEvent(new Event('input'));
      await submitSpawn(new Event('submit',{cancelable:true}));
      return {status:spawnStatus.textContent,hidden:spawnStatus.hidden,open:spawnOverlay.classList.contains('on'),
        disabled:spawnSubmit.disabled,posted:state.posts.length,opened:state.opened.length};
    })()''')
    assert result == {'status': 'My Browser: Start Google Chrome.', 'hidden': False, 'open': True,
                      'disabled': False, 'posted': 1, 'opened': 0}


def test_remote_choices_leave_the_local_form_unchanged(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r'''(async()=>{''' + CHOICES_SETUP + r'''
      openSpawnModal();await wait(150);
      spawnTask.value='Local task';spawnTask.dispatchEvent(new Event('input'));
      // Move this machine's tools off their defaults so a reset would show.
      spawnComputerUse.click();spawnBrowserUse.click();await wait(30);
      const before={payload:spawnPayloadFromForm(),tools:tools(),harnesses:harnesses(),nameChip:spawnNameButton.hidden,
        strip:[...agentStrip.querySelectorAll('[data-scientist]')].map(b=>b.dataset.scientist)};
      const localSelection=JSON.parse(JSON.stringify(spawnDraftSelection()));
      await chooseMachine('beta');
      spawnHarnesses.querySelector('[data-harness="hermes"]').click();await wait(30);
      spawnComputerUse.click();await wait(30);
      [...spawnComputerMenu.querySelectorAll('button')].find(b=>b.textContent==='Off').click();
      const remoteDraft=JSON.parse(readSpawnDraft()).selection;
      await chooseMachine('');
      await wait(150);
      const after={payload:spawnPayloadFromForm(),tools:tools(),harnesses:harnesses(),nameChip:spawnNameButton.hidden,
        strip:[...agentStrip.querySelectorAll('[data-scientist]')].map(b=>b.dataset.scientist)};
      const notes=spawnBrowserMenu.querySelectorAll('.spawn-mode-why').length;
      return {before,after,remoteDraft,localSelection,notes};
    })()''')
    assert result['after'] == result['before']
    assert result['notes'] == 0
    assert result['before']['strip'] == ['Tesla']
    assert result['before']['tools']['hidden'] is False
    assert result['before']['tools']['computer'] == 'false' and result['before']['tools']['browser'] == 'false'
    # The draft written while the other machine was selected keeps this machine's tools.
    assert result['remoteDraft'] == result['localSelection']
    assert result['localSelection']['provider'] == 'claude' and result['localSelection']['tools'] is not None


def test_remote_tool_choices_stay_on_one_machine(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const route=id=>({id,key:id,computer_modes:['off','view','control'],browser_modes:['off','ego']});
      const catalog={configurable:true,launch_choices:1,browser_ego_profiles:{public:true},
        models:['one','two'].map(model=>({model,harnesses:[route('dsh'),route('hermes')]}))};
      loadRemoteSpawnCatalog=async()=>{};
      const select=slug=>{
        chooseSpawnMachine(slug);
        spawnRemoteCatalog=catalog;renderSpawnTools();
      };
      select('first');
      spawnComputerChosen=spawnBrowserChosen=true;
      spawnComputerMode='view';spawnBrowserMode='ego';spawnBrowserAuth='public';
      spawnRemoteModel=1;renderSpawnTools();
      const model=remoteSpawnToolChoices();
      spawnRemoteRoute='hermes';renderSpawnTools();
      const harness=remoteSpawnToolChoices();
      select('second');
      return [model,harness,remoteSpawnToolChoices(),spawnBrowserProfile,spawnBrowserAuth];
    })()""")
    expected = dict(computer="view", browser_mode="ego", browser_auth="public")
    assert result == [expected, expected, dict(computer="off", browser_mode="off"), "", ""]
