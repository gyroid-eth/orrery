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
      const remote={model:document.getElementById('spawnModelLabel').textContent,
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
