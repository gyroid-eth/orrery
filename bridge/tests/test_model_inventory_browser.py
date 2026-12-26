"""Run with an isolated fake telemetry and ORRERY_TEST_CDP_URL."""
import asyncio
import os

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from test_machine_resources_browser import FakeTelemetry, cockpit_origin, open_resources
from test_model_load import open_list


@pytest.mark.parametrize('peer,width', [(False, 640), (True, 320)])
def test_inventory_missing_load_reason(cockpit_origin, peer, width):
    _, page, url = cockpit_origin
    page.resize(width, 600)
    if peer:
        init = page.page.call('Page.addScriptToEvaluateOnNewDocument', source="""
          window.OrreryDemoBootstrap={on:true,words:[],identity:{users:['Fixture'],hosts:[]}};
        """)
    try:
        page.open(url + ('?demo=1' if peer else '?demo=0'), "document.readyState==='complete' && typeof localInventory !== 'undefined'")
    finally:
        if peer:
            page.page.call('Page.removeScriptToEvaluateOnNewDocument', identifier=init['identifier'])
    if peer:
        page.wait("document.documentElement.dataset.demo==='on'")
    page.js("""(() => {
      const models = ['manual_load_unsupported', '/private/path', undefined].map((no_action_reason,i) =>
        ({id:'Fixture-'+i, phase:'idle', users:[], no_action_reason}));
      models.push({id:'Available',phase:'idle',users:[],review:{operation:'load'}});
      const inventory = [{provider:'shop',url_index:0,models}];
      const panel=document.createElement('section');
      panel.className='machine-resources-popover';
      panel.popover='manual';
      document.body.append(panel);
      panel.innerHTML = localInventory.render({key:location.search==='?demo=1'?'peer':'',
        name:'Fixture',inventory:{inventory}});
      panel.showPopover();
    })()""")
    page.js("document.fonts.ready.then(()=>true)")
    point = page.js("""(() => {const el=document.querySelector('[popover=manual] details[data-idle] summary');
        const r=el.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
        return {x,y,hit:document.elementFromPoint(x,y)?.tagName}})()""")
    assert point.pop('hit') == 'SUMMARY', point
    for kind in ('mousePressed', 'mouseReleased'):
        page.page.call('Input.dispatchMouseEvent', type=kind, button='left', clickCount=1, **point)
    page.wait("document.querySelector('[popover=manual] details[data-idle]').open")
    rows = page.js("[...document.querySelectorAll('[popover=manual] .inventory-row')].map(r=>r.innerText)")
    assert 'Manual load unsupported' in rows[0]
    assert all(row.endswith('Not loaded') for row in rows[1:3])
    assert '/private' not in ''.join(rows)
    assert 'Not loaded' in rows[3] and 'Load' in rows[3]
    assert page.js("[...document.querySelectorAll('.inventory-row')].every(r=>r.scrollWidth<=r.clientWidth)")


def press(page, selector):
    page.js(f"document.querySelector('{selector}').scrollIntoView({{block:'center'}})")
    left, top, right, bottom = page.rect(selector)
    for kind in ('mousePressed', 'mouseReleased'):
        page.page.call('Input.dispatchMouseEvent', type=kind, button='left', clickCount=1,
                       x=(left+right)/2, y=(top+bottom)/2)


def test_inventory(tmp_path, monkeypatch):
    endpoint = os.environ.get('ORRERY_TEST_CDP_URL')
    if not endpoint:
        pytest.skip('set ORRERY_TEST_CDP_URL to an isolated test browser')
    from tools.docs_media.browser import camera
    monkeypatch.setenv('HOME', str(tmp_path))
    import orrery_backend as backend
    count = 0
    asks = []
    changed = False

    writes = []
    peer_writes = []
    peer_control_status = 202
    peer_inventory_status = 200
    peer_controls = False
    controls = False
    lost = False
    peers = FakeTelemetry()
    peer_reads = []
    async def fake(request):
        if request.path == '/api/peer-snapshot':
            snapshot = peers.peer_snapshot()
            snapshot['machines'] = snapshot['machines'][:2]
            return web.json_response(snapshot)
        if request.path.startswith('/api/peer-relay/'):
            slug = request.path.split('/')[3]
            if request.path.endswith('/model-control') and request.method == 'POST':
                peer_writes.append((slug, await request.json()))
                if peer_control_status == 202:
                    return web.json_response(dict(message='Checking'), status=202)
                if peer_control_status == 404:
                    return web.json_response(dict(ok=False, error='machine_resources_unsupported'), status=404)
                return web.json_response(dict(ok=False, error='peer_relay_unavailable'), status=peer_control_status)
            if request.path.endswith('/view/spawn'):
                catalog = dict(configurable=True, launch_choices=1, directories=[dict(path='/workspace')],
                    models=[dict(provider='shop', provider_label='Workshop', locality='local', model=name,
                                 url_index=i, harnesses=[dict(id='dsh', default=True)]) for i,name in
                            enumerate(['juniper','harbor','sable'])])
                if slug != 'legacy':
                    catalog['model_inventory'] = True
                return web.json_response(catalog)
            if request.path.endswith('/machine-resources'):
                return web.json_response(dict(peers.peer_resources(), model_inventory=True))
            if request.path.endswith('/model-inventory'):
                peer_reads.append(slug)
                if peer_inventory_status != 200:
                    return web.json_response(dict(ok=False, error='peer_relay_unavailable'), status=peer_inventory_status)
                models = [dict(id='juniper', url_index=0, phase='ready', slots=[0],
                               users=[dict(name='Orion' if slug=='fixture-route' else 'Late', state='working')]),
                          dict(id='harbor', url_index=1, phase='loading', slots=[1], users=[]),
                          dict(id='sable', url_index=2, phase='idle', users=[])]
                if peer_controls:
                    models[0]['review'] = dict(operation='unload', drops=['juniper'], blocked='Agent working or activity unknown.')
                    models[2]['review'] = dict(operation='load', drops=['juniper'], token='b'*64)
                gpus = [dict(label='Atlas 24',used=18432,total=24576,util=61),
                        dict(label='Comet 24',used=12288,total=24576,util=35)]
                return web.json_response(dict(inventory=[
                    dict(provider='shop',label='Workshop',url_index=0,models=models,gpus=gpus),
                    *([dict(provider='shop',label='Workshop',url_index=1,models=[
                        dict(id='sable',url_index=1,phase='idle',users=[],
                             review=dict(operation='load',drops=[],token='c'*64))])] if peer_controls else []),
                    dict(provider='desk',label='Studio',url_index=0,users_unknown=True,
                         models=[dict(id='cedar',phase='idle',users=[])],
                         gpus=[dict(g,used=512,util=0) for g in gpus])]))
        if request.path == '/api/model-control' and request.method == 'POST':
            writes.append(await request.json())
            return web.json_response(dict(message='Checking'), status=202)
        if request.path == '/api/version':
            return web.json_response(dict(api=77, machine_resources=True))
        if request.path == '/api/machine-resources':
            return web.json_response(dict(FakeTelemetry().resources(), model_inventory=bool(count)))
        if request.path == '/api/model-load':
            asks.append(count)
            if controls:
                models = [
                    dict(id='Juniper-30B-Instruct-Long-Context',phase='ready',
                         users=[dict(name='NovaExplorer',state='working')], slots=[0,1],
                         review=dict(operation='unload',drops=['Juniper-30B-Instruct-Long-Context'],blocked='Agent working.',restore=True)),
                    dict(id='Oak',phase='ready',users=[dict(name='Pine',state='waiting')], slots=[2]),
                    dict(id='Sable',phase='idle',users=[],review=dict(operation='load',drops=['Oak'],
                         previous=36,restore=True,token='a'*64))]
                if peer_controls:
                    models[2]['review'].update(drops=None, drops_unknown=True, inflight_unknown=True, waiting=['Pine'])
                job = dict(phase='load',model='Sable',message='Loading',elapsed=12) if writes and not lost else None
                if job:
                    pending = [dict(id=m['id'],phase='unknown',users=[]) for m in models]
                    pending[-1].update(phase='loading',elapsed=12)
                    return web.json_response(dict(inventory=[dict(provider='Studio',url_index=0,models=pending,
                        unavailable=True,users_unknown=True,gpus=[dict(label='Atlas 24',used=10240,total=24576,util=24)])],job=job))
                return web.json_response(dict(inventory=[dict(provider='Studio',url_index=0,models=models,
                                                              gpus=[dict(used=18432,total=24576,util=61),
                                                                    dict(used=8192,total=12288,util=37)],
                                                              users_unknown=True,inflight=0)],job=job))
            models = [dict(id='juniper', phase='ready', users=[dict(name='Nova', state='working')]),
                      dict(id='harbor', phase='loading', elapsed=32, estimate=60, users=[]),
                      dict(id='sable', phase='idle', users=[]),
                      dict(id='very-long-model-'*8, phase='unknown', users=[])]
            if changed:
                models[0].update(phase='idle', users=[])
            return web.json_response(dict(loads=[], inventory=[
                dict(provider='shop',url_index=i,models=models,users_unknown=changed,
                     gpus=[dict(used=1536,total=8192,util=23)]) for i in range(count)]))
        return web.json_response(dict(agents=[], messages=[], prefs={}, providers=[]))

    def visit(url, cdp):
        nonlocal count, changed, controls, lost, peer_controls, peer_control_status, peer_inventory_status
        with camera(cdp, (1090, 770)) as page:
            page.page.call('Network.setBlockedURLs', urls=['*/telemetry/usage*','*/api/quotas*'])
            for count, label in [(0,'before'), (1,'one'), (4,'four')]:
                if count == 4:
                    page.resize(535,720)
                open_resources(page, url)
                page.wait("document.querySelectorAll('.inventory-row').length===" + str(count*4))
                if not count:
                    assert not asks
                else:
                    assert page.js("document.querySelector('.inventory-row').textContent.includes('Nova')")
                    assert page.js("machineResourcesReading.scrollWidth<=machineResourcesReading.clientWidth")
                    assert page.js("machineResourcesReading.innerText.includes('1.5 / 8.0 GiB')")
                    assert page.js("!!machineResourcesReading.querySelector('.load-orbit')")
                    assert page.js("!machineResourcesReading.innerText.includes('sable')")
                if count == 4:
                    page.js("document.documentElement.dataset.colorTheme='light';Object.entries(OrreryThemeCore.deriveWarmPaperLightTheme().cssVariables).forEach(([k,v])=>document.documentElement.style.setProperty(k,v))")
                page.click('#machineResourcesBtn')
                page.page.call('Page.navigate', url='about:blank')
                page.wait("location.href==='about:blank'")
            page.resize(1100,780)
            page.open(url, "typeof openSpawnModal==='function' && document.readyState==='complete'")
            open_list(page.js, page.wait, [('juniper','loaded'),('harbor','available'),('sable','unloaded')])
            page.js("selFamily='local';renderProviderTabs();toggleSpawnSheet(spawnModelSheet,spawnModelButton)")
            page.wait("document.querySelector('#modelChoices .inventory-state')?.textContent.includes('Nova')")
            assert page.js("document.querySelector('#modelChoices .load-orbit')?.dataset.orbit==='known'")
            assert page.js("modelChoices.innerText.split('Not loaded').length===2")
            page.js("spawnModelSearch.value='j';spawnModelSearch.dispatchEvent(new Event('input'))")
            assert page.js("modelChoices.innerText.includes('Nova · working')")
            changed = True
            page.wait("modelChoices.innerText.includes('Users unknown') && !modelChoices.innerText.includes('Nova')")
            assert page.js("modelChoices.innerText.includes('Not loaded')")
            page.js("dismissSpawnSheet()")
            # Without a controller, remember a load seen since the last catalog refresh.
            page.js("""spawnModelSearch.value='sable';renderLocalModels();
              window.legacyLoads=[{provider:'shop',url_index:0,id:'sable',phase:'loading'}];
              const realFetch=window.fetch;
              window.fetch=(url,...args)=>url==='/telemetry/model-load'
                ? Promise.resolve(new Response(JSON.stringify({loads:legacyLoads}))) : realFetch(url,...args);
              toggleSpawnSheet(spawnModelSheet,spawnModelButton)""")
            page.wait("modelChoices.innerText.includes('Loading')")
            page.js("legacyLoads=[];spawnLoads.open()")
            page.wait("!modelChoices.innerText.includes('Loading')")
            page.js("dismissSpawnSheet();toggleSpawnSheet(spawnModelSheet,spawnModelButton)")
            page.wait("modelChoices.innerText.includes('sable')")
            assert not page.js("modelChoices.innerText.includes('Not loaded')")

            page.resize(1200,800)
            page.js("""dismissSpawnSheet();
              spawnMachines=['','slow','fixture-route','legacy'].map(slug=>({slug,usable:true,
                isLocal:!slug,name:slug==='fixture-route'?'Fixture Pine':slug||'This machine'}));
              const beforePeer=window.fetch;
              window.fetch=async(u,...a)=>{
                const response=await beforePeer(u,...a);
                if(String(u).endsWith('/slow/api/model-inventory'))
                  await new Promise(resolve=>window.releaseSlow=resolve);
                return response;
              }""")
            def select_peer(slug):
                page.js(f"chooseSpawnMachine('{slug}')")
                page.wait("spawnRemoteCatalog?.models.length===3")
                page.js("toggleSpawnSheet(spawnModelSheet,spawnModelButton)")
            select_peer('slow')
            page.wait("!!window.releaseSlow")
            select_peer('fixture-route')
            page.wait("modelChoices.innerText.includes('Orion')")
            page.js("releaseSlow()")
            page.js("new Promise(resolve=>setTimeout(()=>resolve(true),100))")
            assert page.js("modelChoices.innerText.includes('Orion') && !modelChoices.innerText.includes('Late')")
            page.js("spawnModelSearch.value='jun';spawnModelSearch.dispatchEvent(new Event('input'))")
            assert page.js("modelChoices.innerText.includes('Orion') && !modelChoices.innerText.includes('harbor')")
            select_peer('legacy')
            assert page.js("!modelChoices.querySelector('[data-load],.inventory-state')")
            assert peer_reads == ['slow','fixture-route']
            peers.peers = True
            count = 0
            open_resources(page,url)
            page.wait("machineResourcesReading.querySelectorAll('.inventory-gpu').length===4")
            assert page.js("""[...machineResourcesReading.querySelectorAll('.inventory-row,.inventory-gpu')]
                .filter(el=>el.getClientRects().length).every(el=>el.getBoundingClientRect().top>=
                  machineResourcesReading.getBoundingClientRect().top && el.getBoundingClientRect().bottom<=
                  machineResourcesReading.getBoundingClientRect().bottom) &&
                machineResourcesReading.innerText.indexOf('Orion')>=0 &&
                machineResourcesReading.innerText.indexOf('Orion')<machineResourcesReading.innerText.indexOf('CPU')""")
            assert page.js("""(()=>{
                const heading=machineResourcesReading.querySelector('.inventory-server h2');
                const gpu=machineResourcesReading.querySelector('.inventory-row .inventory-gpu');
                return heading.innerText==='Workshop' && heading.title.includes('via Fixture Pine') &&
                  heading.getAttribute('aria-label')===heading.title && !!heading.querySelector('use') &&
                  gpu.innerText.includes('61%') && gpu.innerText.includes('18.0 / 24.0 GiB') &&
                  gpu.lastElementChild.textContent==='61%' &&
                  gpu.querySelector('.machine-resources-meter + span').textContent==='18.0 / 24.0 GiB' &&
                  !!machineResourcesReading.querySelector('.inventory-row .load-orbit') &&
                  machineResourcesReading.querySelectorAll('.inventory-device').length===2;
            })()""")
            page.js("document.documentElement.dataset.colorTheme='light';Object.entries(OrreryThemeCore.deriveWarmPaperLightTheme().cssVariables).forEach(([k,v])=>document.documentElement.style.setProperty(k,v))")
            assert page.js("""(()=>{
                const render=inventory=>localInventory.render({key:'peer',name:'Fixture Pine',inventory});
                const sameModel=[
                  {provider:'shop',url_index:0,label:'Workshop',models:[{id:'iris',phase:'idle',users:[],slots:[]}]},
                  {provider:'desk',url_index:0,label:'Studio',models:[{id:'iris',phase:'ready',users:[],slots:[]}]}];
                return render({failed:true}).includes('Fixture Pine · Local models unknown') &&
                  render({job:{phase:'done',model:'iris',message:'Unloaded · verified'}})
                    .includes('Fixture Pine · iris · Unloaded · verified') &&
                  render({inventory:sameModel,job:{phase:'done',model:'iris',server:['desk',0],message:'Unloaded · verified'}})
                    .includes('Studio · iris · Unloaded · verified');
            })()""")
            # Consecutive op ignores previous finished job; server.url_index match ignores model.url_index collision.
            assert page.js("""(()=>{
                const s0={provider:'shop',url_index:0,label:'One',models:[{id:'oak',url_index:0,phase:'idle',users:[],slots:[]}]};
                const s1={provider:'shop',url_index:1,label:'Two',models:[{id:'oak',url_index:0,phase:'ready',users:[{name:'Pine',state:'waiting'}],slots:[]}]};
                const html=localInventory.render({key:'',name:'local',submitting:true,
                  op:{provider:'shop',url_index:1,model:'oak',operation:'unload',label:'Two',idle:new Set()},
                  inventory:{inventory:[s0,s1],job:{phase:'done',model:'oak',server:['shop',0],elapsed:35,message:'Done'}}});
                const [first,second]=html.split('<section ').slice(1);
                return !first.includes('Checking activity') && second.includes('Checking activity') &&
                  second.includes('Pine · waiting') && !html.includes('35s');
            })()""")
            # Remote peer control: review shows remote agent, confirm posts through peer relay,
            # old peer (404) and dropped relay (503) do not retry.
            peer_controls = True
            page.page.call('Page.navigate', url='about:blank')
            page.wait("location.href==='about:blank'")
            open_resources(page, url)
            page.wait("!!document.querySelector('[data-model-machine] [data-model-review]')")
            for number in (2, 1):
                section = f'.inventory-server:nth-of-type({number})'
                press(page, section+' details > summary')
                press(page, section+' details [data-model-review]')
                page.wait("!!document.querySelector('.inventory-review')")
                place = f'Workshop · {number} · via Fixture Pine'
                assert page.js(f"document.querySelector('{section} h2').title") == 'Local model server · '+place
                assert page.js("document.querySelector('.inventory-review strong').textContent") == f'Load sable on {place}?'
                if number == 2:
                    press(page, '[data-model-back]')
            page.js("window.oldReview=document.querySelector('.inventory-review')")
            page.wait("!oldReview.isConnected && !!document.querySelector('.inventory-review')", timeout=12)
            assert page.js("document.querySelector('.inventory-review strong').textContent") == f'Load sable on {place}?'
            assert page.js("document.querySelector('.inventory-review').innerText.includes('Orion')")
            peer_control_status = 404
            press(page, '[data-model-confirm]')
            page.wait("machineResourcesStatus.textContent.includes('Workshop · Model control is unavailable on that computer.')")
            assert peer_writes == [('fixture-route', dict(token='b'*64))] and not writes
            peer_control_status = 503
            page.click('details[data-idle] [data-model-review]')
            page.wait("!!document.querySelector('[data-model-confirm]')")
            page.click('[data-model-confirm]')
            page.wait("machineResourcesStatus.textContent.includes('Workshop · Request unconfirmed.')")
            assert len(peer_writes) == 2 and not writes
            peer_control_status = 202
            peer_inventory_status = 503
            page.click('details[data-idle] [data-model-review]')
            page.wait("!!document.querySelector('[data-model-confirm]')")
            page.click('[data-model-confirm]')
            page.wait("machineResourcesStatus.textContent.includes('Workshop · Result unconfirmed. Check server status.')")
            assert len(peer_writes) == 3 and not writes
            peer_inventory_status = 200
            peer_controls = False
            peers.peers = False
            count = 1
            controls = True
            page.page.call('Page.navigate', url='about:blank')
            page.wait("location.href==='about:blank'")
            open_resources(page, url)
            page.wait("!!document.querySelector('[data-model-review]')")
            page.resize(360,800)
            page.wait("machineResourcesReading.clientWidth<360")
            assert page.js("""(()=>{
                const [first,second]=machineResourcesReading.querySelectorAll('.inventory-row');
                return first.querySelectorAll('.inventory-gpu').length===2 &&
                  first.querySelector('.inventory-gpu').lastElementChild.textContent==='61%' &&
                  second.querySelector('.inventory-gpu').innerText.includes('—') &&
                  first.innerText.includes('NovaExplorer') && first.innerText.includes('Long-Context') &&
                  first.querySelector('button').getBoundingClientRect().left >=
                    first.querySelector('strong').getBoundingClientRect().right &&
                  machineResourcesReading.scrollWidth<=machineResourcesReading.clientWidth;
            })()""")
            press(page, '[data-model-review]')
            page.wait("!!document.querySelector('.inventory-review')")
            assert page.js("document.querySelector('.inventory-review strong').textContent") == 'Unload Juniper-30B-Instruct-Long-Context on Studio?'
            assert not page.js("!!document.querySelector('[data-model-confirm]')")
            page.click('[data-model-back]')
            page.click('details[data-idle] > summary')
            page.click('details[data-idle] [data-model-review]')
            page.wait("!!document.querySelector('[data-model-confirm]')")
            text = page.js("document.querySelector('.inventory-review').innerText")
            assert all(v in text for v in ['Oak','Pine','waiting','36s','Restore','Users unknown','may reload'])
            assert page.js("!!document.querySelector('.inventory-row + .inventory-review') && machineResourcesReading.scrollWidth<=machineResourcesReading.clientWidth")
            page.resize(1200,800)
            page.wait("machineResourcesReading.clientWidth>500")
            page.js("document.querySelector('[data-model-confirm]').click();document.querySelector('[data-model-confirm]')?.click()")
            page.wait("machineResourcesReading.innerText.includes('12s')")
            assert writes == [dict(token='a'*64)]
            assert not page.js("!!document.querySelector('[data-model-review]')")
            assert page.js("""(()=>{
                const rows=machineResourcesReading.querySelectorAll('.inventory-row');
                return rows.length===3 && rows[0].innerText.includes('Sable') &&
                  rows[0].innerText.includes('Loading 12s') && !!rows[0].querySelector('.load-orbit') &&
                  rows[1].innerText.includes('Unknown') && rows[2].innerText.includes('Unknown') &&
                  machineResourcesReading.innerText.includes('Status unavailable') &&
                  !machineResourcesReading.innerText.includes('Ready');
            })()""")
            lost = True
            page.wait("machineResourcesStatus.textContent.includes('unconfirmed')", timeout=12)
            page.wait("!!document.querySelector('[data-model-review]')")
            lost = False
            page.wait("machineResourcesReading.innerText.includes('12s') && machineResourcesStatus.hidden", timeout=12)
            lost = True
            assert len(writes) == 1

            # Notification settlement: 1 failed read does not end the op; wrong job is unconfirmed;
            # closing the popover still notifies once and stops polling; background toast waits for focus.
            notify_results = page.js("""(async()=>{
                const origFetch=window.fetch, origToast=window.showToast;
                const origSet=window.setTimeout, origFocus=document.hasFocus;
                const inv=(job)=>({inventory:[{provider:'shop',url_index:0,label:'Studio',
                  models:[{id:'sable',url_index:0,phase:'idle',users:[],slots:[],review:{operation:'load',token:'t'}}]}],job});
                const run=async(steps,closeAfter,blur)=>{
                  const toasts=[]; let reads=0, idx=0, afterClose=0;
                  window.showToast=(m,e)=>toasts.push([m,!!e]);
                  window.fetch=async(u,opts)=>{
                    if(u==='/api/model-control') return new Response('{}',{status:202});
                    if(u==='/telemetry/model-load'){
                      if(closeAfter && !machineResourcesPopover.matches(':popover-open')) afterClose++;
                      reads++;
                      const v=steps[Math.min(idx++,steps.length-1)];
                      if(v==='err') return new Response('{}',{status:503});
                      return new Response(JSON.stringify(inv(v)),{status:200,headers:{'Content-Type':'application/json'}});
                    }
                    return origFetch(u,opts);
                  };
                  window.setTimeout=(fn,ms)=>origSet(fn,ms===5000?25:ms);
                  const wait=ms=>new Promise(r=>origSet(r,ms));
                  try{
                    if(machineResourcesPopover.matches(':popover-open')) machineResourcesPopover.hidePopover();
                    await wait(30);
                    machineResourcesBtn.click();
                    for(let i=0;i<40 && !document.querySelector('details[data-idle]');i++) await wait(20);
                    document.querySelector('details[data-idle] > summary').click();
                    document.querySelector('details[data-idle] [data-model-review]').click();
                    for(let i=0;i<40 && !document.querySelector('[data-model-confirm]');i++) await wait(20);
                    if(blur) document.hasFocus=()=>false;
                    document.querySelector('[data-model-confirm]').click();
                    if(closeAfter) machineResourcesPopover.hidePopover();
                    await wait(160);
                    const beforeFocus=toasts.slice();
                    const snap=reads;
                    await wait(100);
                    const stopped=reads===snap;
                    if(blur){document.hasFocus=origFocus;window.dispatchEvent(new Event('focus'));}
                    return {toasts,beforeFocus,stopped,afterClose};
                  }finally{
                    window.fetch=origFetch;window.showToast=origToast;
                    window.setTimeout=origSet;document.hasFocus=origFocus;
                    if(machineResourcesPopover.matches(':popover-open')) machineResourcesPopover.hidePopover();
                  }
                };
                const retry=await run([null,'err',{phase:'done',model:'sable',server:['shop',0],message:'Ready'}],false,false);
                const wrong=await run([null,{phase:'done',model:'other',server:['shop',0],message:'Ready'}],false,false);
                const closed=await run([null,{phase:'load',model:'sable',server:['shop',0],message:'Loading'},
                  {phase:'load',model:'sable',server:['shop',0],message:'Loading'},
                  {phase:'done',model:'sable',server:['shop',0],message:'Ready'}],true,true);
                // Previous done job arriving while POST is still waiting for 202 must not notify.
                let releasePost, preToasts=[];
                const origF=window.fetch, origT=window.showToast, origS=window.setTimeout;
                const doneInv={inventory:[{provider:'shop',url_index:0,label:'Studio',
                  models:[{id:'sable',url_index:0,phase:'idle',users:[],slots:[],review:{operation:'load',token:'t'}}]}],
                  job:{phase:'done',model:'sable',server:['shop',0],message:'Ready'}};
                let preReads=0;
                window.showToast=(m,e)=>preToasts.push([m,!!e]);
                window.fetch=async(u,o)=>{
                  if(u==='/api/model-control') return new Promise(r=>{releasePost=()=>r(new Response('{}',{status:202}));});
                  if(u==='/telemetry/model-load'){preReads++;return new Response(JSON.stringify(doneInv),{status:200,headers:{'Content-Type':'application/json'}});}
                  return origF(u,o);
                };
                window.setTimeout=(fn,ms)=>origS(fn,ms===5000?25:ms);
                const w=ms=>new Promise(r=>origS(r,ms));
                let before202, after202;
                try{
                  machineResourcesBtn.click();
                  for(let i=0;i<40 && !document.querySelector('details[data-idle]');i++) await w(20);
                  document.querySelector('details[data-idle] > summary').click();
                  document.querySelector('details[data-idle] [data-model-review]').click();
                  for(let i=0;i<40 && !document.querySelector('[data-model-confirm]');i++) await w(20);
                  const snap=preReads;
                  document.querySelector('[data-model-confirm]').click();
                  await w(80);
                  const activeShown=machineResourcesReading.innerText.includes('Checking activity');
                  before202={reads:preReads-snap,toasts:preToasts.slice(),activeShown};
                  releasePost();
                  await w(100);
                  after202=preToasts.slice();
                }finally{
                  window.fetch=origF;window.showToast=origT;window.setTimeout=origS;
                  if(machineResourcesPopover.matches(':popover-open')) machineResourcesPopover.hidePopover();
                }
                return {retry,wrong,closed,before202,after202};
            })()""")
            assert len(notify_results['retry']['toasts']) == 1 and 'sable is ready' in notify_results['retry']['toasts'][0][0]
            assert len(notify_results['wrong']['toasts']) == 1 and 'unconfirmed' in notify_results['wrong']['toasts'][0][0].lower()
            assert notify_results['closed']['beforeFocus'] == [] and notify_results['closed']['afterClose'] >= 1
            assert len(notify_results['closed']['toasts']) == 1 and 'sable is ready' in notify_results['closed']['toasts'][0][0]
            assert notify_results['closed']['stopped']
            assert notify_results['before202']['reads'] == 0 and notify_results['before202']['toasts'] == [] and notify_results['before202']['activeShown']
            assert len(notify_results['after202']) == 1 and 'sable is ready' in notify_results['after202'][0][0]

            # Use the embedded Demo identity, without syncing a preference.
            page.page.call('Page.addScriptToEvaluateOnNewDocument', source="""
                window.OrreryDemoBootstrap={on:true,identity:{hosts:['fixture-host']},
                    words:['Studio','NovaExplorer','Sable']};
            """)
            page.page.call('Page.navigate', url='about:blank')
            page.wait("location.href==='about:blank'")
            open_resources(page, url)
            page.wait("OrreryDemo.on && OrreryDemo.known && !!document.querySelector('[data-model-review]')")
            page.click('details[data-idle] > summary')
            page.click('details[data-idle] [data-model-review]')
            page.wait("!!document.querySelector('[data-model-confirm]')")
            assert page.js("""!(/Studio|NovaExplorer|Sable/.test(machineResourcesReading.innerText)) &&
                !document.querySelector('.inventory-heading h2').title.includes('Studio')""")
            assert page.js("""document.querySelector('.inventory-review strong').textContent ===
                'Load '+OrreryDemo.mask('Sable')+' on '+document.querySelector('.inventory-heading strong').textContent+'?'""")
            assert len(writes) == 1
            # Direct server review with unknown inflight & unknown drops warns clearly and masks in Demo.
            peer_controls = True
            page.page.call('Page.navigate', url='about:blank')
            page.wait("location.href==='about:blank'")
            open_resources(page, url)
            page.wait("OrreryDemo.on && OrreryDemo.known && !!document.querySelector('[data-model-review]')")
            page.click('details[data-idle] > summary')
            page.click('details[data-idle] [data-model-review]')
            page.wait("!!document.querySelector('[data-model-confirm]')")
            review_text = page.js("document.querySelector('.inventory-review').innerText")
            assert 'does not report active requests' in review_text
            assert 'Any loaded model on this server may be unloaded.' in review_text
            assert 'waiting' in review_text
            peer_controls = False

    async def run(cdp):
        upstream = web.Application()
        upstream.router.add_route('*','/{tail:.*}',fake)
        async with TestServer(upstream) as stub:
            monkeypatch.setattr(backend, 'DASHBOARD_URL', str(stub.make_url('/')).rstrip('/'))
            app = backend.create_app(tmux_bin='/bin/false')
            async with TestServer(app) as host:
                await asyncio.to_thread(visit, str(host.make_url('/cockpit.html')), cdp)

    asyncio.run(run(endpoint))
