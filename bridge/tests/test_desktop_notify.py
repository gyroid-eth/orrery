"""Drive the desktop notification controller without contacting live services."""
import asyncio
import json
from pathlib import Path
import subprocess

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer
import pytest

from desktop_notify_preview import preview_html

HTML = (Path(__file__).resolve().parents[1] / 'cockpit.html').read_text()
CONTROLLER = ('const desktopNotifySettings=' +
              HTML.split('const desktopNotifySettings=', 1)[1].split('function agentDetailHTML(', 1)[0])
VERSION_LOADER = ('function loadPermissionApi(' +
                  HTML.split('function loadPermissionApi(', 1)[1].split('const permissionConfirm=', 1)[0])


def run_js(body, fixture='', *, real_version_loader=False):
    setup = ''
    if real_version_loader:
        setup = ('let permissionApi=null,permissionApiRequest=null,permissionApiCheckedAt=-Infinity;\n'
                 + VERSION_LOADER)
    elif fixture:
        setup = """
        let permissionApi=68;
        const loadPermissionApi=async()=>permissionApi;
        updateDesktopNotifyGeneration('f'.repeat(32));
        """
    script = "const assert=require('node:assert/strict');\n" + fixture + CONTROLLER + setup + body
    run_node(script)


def run_node(script):
    result = subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


NATIVE = """
const sent=[],writes=[];
let allowed=false,prompts=0;
const desktop={label:'main'};
const notification={
  async isPermissionGranted(){return allowed;},
  async requestPermission(){prompts++;return allowed?'granted':'denied';},
  sendNotification(options){sent.push(options);}
};
global.window={__TAURI__:{notification,window:{getCurrentWindow:()=>desktop}},
  localStorage:{getItem:()=> '31',setItem:(key,value)=>writes.push([key,value])}};
const detailAnchor=null;
"""


def test_plain_browser_has_no_desktop_controls_or_api_poll():
    run_js("""
    global.fetch=()=>assert.fail('unexpected request');
    (async()=>{
      assert.equal(agentDetailNotify({desktopNotify:true,name:'FixtureAgent'}),'');
      await startDesktopNotify();
      await pollDesktopNotify();
      await loadDesktopNotify('FixtureAgent');
      global.window={__TAURI__:{notification:{sendNotification(){},isPermissionGranted(){}},
        window:{getCurrentWindow(){throw Error('No native webview');}}}};
      assert.equal(agentDetailNotify({desktopNotify:true,name:'FixtureAgent'}),'');
      await pollDesktopNotify();
    })().catch(error=>{console.error(error);process.exitCode=1});
    """)


def test_denied_permission_does_not_save_and_off_still_works():
    run_js("""
    const requests=[];
    global.fetch=async(url,options)=>{
      requests.push([url,options.body]);
      return {ok:true,json:async()=>({ok:true,reply:false,finished:true})};
    };
    (async()=>{
      const name='FixtureAgent';
      await loadDesktopNotify(name);
      assert.match(agentDetailNotify({name,desktopNotify:true}), /data-desktop-notify="finished" aria-label="Work finished" aria-pressed="true"/);
      await saveDesktopNotify(name,'reply');
      assert.equal(requests.length,1);
      assert.equal(prompts,1);
      assert.match(agentDetailNotify({name,desktopNotify:true}), /OS notifications blocked/);
      await saveDesktopNotify(name,'finished');
      assert.deepEqual(JSON.parse(requests[1][1]),{agent:name,reply:false,finished:false});
      desktop.label='pane-fixture';
      assert.equal(agentDetailNotify({name,desktopNotify:true}),'');
      await pollDesktopNotify();
      assert.equal(requests.length,2);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_epoch_reset_and_numeric_ids_prevent_replay_and_collisions():
    run_js("""
    const a='a'.repeat(32),b='b'.repeat(32);
    const event={seq:1,agent:'FixtureAgent',kind:'reply',state:'question'};
    const batches=[
      {epoch:a,after:0},
      {epoch:a,after:1,events:[event,event]},
      {epoch:b,after:0,events:[event]},
      {epoch:b,after:1,events:[event]},
      {epoch:b,after:2,events:[{...event,seq:2}]},
      {epoch:b,after:3,events:[{...event,seq:3}]},
    ];
    const urls=[];
    global.fetch=async url=>{
      urls.push(url);
      return {ok:true,json:async()=>({ok:true,...batches.shift()})};
    };
    (async()=>{
      allowed=true;
      for(let i=0;i<4;i++)await pollDesktopNotify();
      allowed=false;
      await pollDesktopNotify();
      allowed=true;
      window.OrreryDemo={on:true,mask:text=>text.replace('Fixture','*')};
      await pollDesktopNotify();
      assert.deepEqual(sent.map(n=>n.id),[32,33,34]);
      assert.equal(sent[2].body,'*Agent'); // Demo hides the chosen words only.
      assert.deepEqual(writes.map(([,id])=>id),['32','33','34']);
      assert.equal(prompts,0);
      assert.match(urls[3], /epoch=b{32}&after=0$/);
      assert.deepEqual(sent[0].extra,{agent:'FixtureAgent'});
      assert.equal(sent[0].body,'FixtureAgent');
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_registered_click_opens_only_a_known_agent():
    run_js("""
    const actions=[];
    desktop.unminimize=async()=>actions.push('unminimize');
    desktop.show=async()=>actions.push('show');
    desktop.setFocus=async()=>actions.push('focus');
    let click;
    notification.onAction=async callback=>{click=callback;};
    global.fetch=async()=>({ok:true,json:async()=>({ok:true,epoch:'a'.repeat(32),after:0})});
    global.setInterval=()=>{};
    const currentAgentNamed=name=>name==='FixtureAgent';
    const jumpToAgent=name=>actions.push(name);
    (async()=>{
      await startDesktopNotify();
      await click({notification:{extra:{agent:'MissingAgent'}}});
      assert.deepEqual(actions,[]);
      await click({notification:{extra:{agent:'FixtureAgent'}}});
      assert.deepEqual(actions,['unminimize','show','focus','FixtureAgent']);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_desktop_granted_saves_subscription_and_points_to_os_settings():
    run_js("""
    const requests=[];
    global.fetch=async(url,options)=>{
      requests.push([url,options.body]);
      return {ok:true,json:async()=>({ok:true,reply:Boolean(options.body),finished:false})};
    };
    (async()=>{
      allowed=true;
      const name='FixtureAgent';
      await loadDesktopNotify(name);
      assert.match(agentDetailNotify({name,desktopNotify:true}),/check your OS notification settings/);
      await saveDesktopNotify(name,'reply');
      assert.equal(prompts,0);
      assert.deepEqual(JSON.parse(requests[1][1]),{agent:name,reply:true,finished:false});
      assert.equal(desktopNotifySettings.get(name).reply,true);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_uses_abort_controller_when_abort_signal_timeout_is_missing():
    run_js("""
    global.AbortSignal=undefined;
    const timers=new Map(),cleared=[];
    let serial=0;
    global.setTimeout=(callback,ms)=>{
      assert.equal(ms,5000);
      timers.set(++serial,callback);
      return serial;
    };
    global.clearTimeout=id=>{cleared.push(id);timers.delete(id);};
    (async()=>{
      global.fetch=async(_url,{signal})=>{
        assert.equal(signal.aborted,false);
        return {ok:true,json:async()=>({ok:true})};
      };
      assert.deepEqual(await desktopNotifyRequest(),{ok:true});
      assert.deepEqual(cleared,[1]);
      global.fetch=async(_url,{signal})=>{
        timers.get(2)();
        assert.equal(signal.aborted,true);
        throw Error('deadline');
      };
      await assert.rejects(desktopNotifyRequest(),/deadline/);
      assert.deepEqual(cleared,[1,2]);
      assert.equal(timers.size,0);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_delivers_server_events_despite_a_cached_off_switch():
    run_js("""
    const epoch='a'.repeat(32),name='FixtureAgent';
    const replies=[
      {epoch,after:9},
      {epoch,after:11,events:[
        {seq:10,agent:name,kind:'reply',state:'ask'},
        {seq:11,agent:name,kind:'finished',state:'wait'}
      ]}
    ];
    global.fetch=async()=>({ok:true,json:async()=>({ok:true,...replies.shift()})});
    (async()=>{
      allowed=true;
      desktopNotifySettings.set(name,{at:1234,ready:true,reply:false,finished:false});
      await pollDesktopNotify();
      await pollDesktopNotify();
      assert.deepEqual(sent.map(item=>item.title),['Approval requested','Work finished']);
      assert.equal(desktopNotifyCursor.after,11);
      assert.equal(desktopNotifySettings.get(name).at,-Infinity);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_old_telemetry_skips_every_notification_poll_until_supported():
    run_js("""
    let interval;
    global.setInterval=(callback,ms)=>{assert.equal(ms,5000);interval=callback;};
    const requests=[];
    global.fetch=async(url)=>{
      requests.push(url);
      return {ok:true,json:async()=>({ok:true,epoch:'a'.repeat(32),after:55})};
    };
    (async()=>{
      permissionApi=67;
      updateDesktopNotifyGeneration(null);
      const name='FixtureAgent';
      await startDesktopNotify();
      for(let i=0;i<5;i++)await interval();
      await loadDesktopNotify(name);
      await saveDesktopNotify(name,'reply');
      assert.deepEqual(requests,[]);
      const card=agentDetailNotify({name,desktopNotify:true});
      assert.equal(card,'');
      permissionApi=68;
      updateDesktopNotifyGeneration('f'.repeat(32));
      await interval();
      assert.deepEqual(requests,['/api/desktop-notify']);
      assert.equal(desktopNotifyCursor.after,55);
      permissionApi=null;
      await interval();
      assert.equal(desktopNotifyCursor.after,55);
      assert.equal(requests.length,1);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE)


def test_api_68_without_notification_capability_sends_no_requests_and_recovers_on_upgrade():
    run_js("""
    let interval,now=0,version={api:68};
    global.performance={now:()=>now};
    global.setInterval=(callback,ms)=>{assert.equal(ms,5000);interval=callback;};
    const requests=[];
    global.fetch=async url=>{
      requests.push(url);
      if(url==='/api/version')return {ok:true,json:async()=>version};
      if(!version.desktop_notify_generation)return {ok:false,status:404};
      return {ok:true,json:async()=>({ok:true,epoch:'a'.repeat(32),after:23})};
    };
    (async()=>{
      const name='FixtureAgent';
      await startDesktopNotify();
      await new Promise(setImmediate); // The initial poll is started in the background.
      for(let i=0;i<3;i++){now+=5000;await interval();}
      await loadDesktopNotify(name);
      await saveDesktopNotify(name,'reply');
      assert.deepEqual(requests,['/api/version']);
      const card=agentDetailNotify({name,desktopNotify:true});
      assert.equal(card,'');
      version={api:68,desktop_notify_generation:'a'.repeat(32)};
      now+=30000;
      await interval();
      assert.deepEqual(requests,['/api/version','/api/version','/api/desktop-notify']);
      assert.equal(desktopNotifyCursor.after,23);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE, real_version_loader=True)


@pytest.mark.parametrize('version,has_controls', [
    ({'api': 68}, False),
    ({'api': 68, 'desktop_notify_generation': 'a' * 32}, True),
])
def test_notify_section_is_present_only_when_version_has_a_generation(version, has_controls):
    payload = json.dumps(version)
    run_js(f"""
    const version={payload};
    global.fetch=async url=>{{
      assert.equal(url,'/api/version');
      return {{ok:true,json:async()=>version}};
    }};
    (async()=>{{
      await loadPermissionApi(true);
      const card=agentDetailNotify({{name:'FixtureAgent',desktopNotify:true}});
      if({str(has_controls).lower()}){{
        assert.match(card,/data-desktop-notify="reply"/);
        assert.doesNotMatch(card,/Update Telemetry/);
      }}else{{
        assert.equal(card,'');
      }}
    }})().catch(error=>{{console.error(error);process.exitCode=1}});
    """, NATIVE, real_version_loader=True)


@pytest.mark.parametrize('missing_route', ['settings', 'events'])
def test_not_found_suppression_survives_missing_metadata_until_generation_changes(missing_route):
    run_js('const missingRoute=' + json.dumps(missing_route) + ';\n' + """
    let now=0,version={api:68,desktop_notify_generation:'a'.repeat(32)};
    global.performance={now:()=>now};
    const requests=[];
    global.fetch=async url=>{
      if(url==='/api/version')return {ok:true,json:async()=>version};
      requests.push(url);
      if(version.desktop_notify_generation==='a'.repeat(32)
          && (missingRoute==='settings'||url.includes('/events?')))return {status:404,ok:false};
      return {ok:true,json:async()=>({ok:true,epoch:'e'.repeat(32),after:5})};
    };
    (async()=>{
      const name='FixtureAgent';
      await pollDesktopNotify();
      if(missingRoute==='events')await pollDesktopNotify();
      const count=missingRoute==='events'?2:1;
      assert.equal(requests.length,count);
      for(let i=0;i<3;i++){now+=5000;await pollDesktopNotify();}
      now+=30000;
      await pollDesktopNotify(); // Re-reading the same version leaves the 404 latched.
      await loadDesktopNotify(name);
      assert.equal(requests.length,count);
      assert.match(agentDetailNotify({name,desktopNotify:true}),/Update Telemetry to enable notifications/);
      const sameGeneration=version;
      for(const missing of [{api:68},{api:68,desktop_notify_generation:null},{api:68,desktop_notify_generation:''}]){
        version=missing;
        now+=30000;
        await pollDesktopNotify();
        assert.equal(requests.length,count);
        version=sameGeneration;
        now+=30000;
        await pollDesktopNotify();
        assert.equal(requests.length,count,'A missing marker must not let the same generation retry');
      }
      version={api:68,desktop_notify_generation:'b'.repeat(32)};
      now+=30000;
      await pollDesktopNotify();
      assert.equal(requests.length,count+1);
      assert.equal(requests.at(-1),'/api/desktop-notify');
      assert.equal(desktopNotifyCursor.after,5);
    })().catch(error=>{console.error(error);process.exitCode=1});
    """, NATIVE, real_version_loader=True)


@pytest.mark.parametrize(('method', 'path'), [
    ('GET', '/api/desktop-notify'),
    ('GET', '/api/desktop-notify/events?after=0'),
    ('POST', '/api/desktop-notify'),
    ('GET', '/network/api/desktop-notify'),
])
@pytest.mark.parametrize(('case', 'expected'), [
    ('same-origin', 200), ('no-browser-headers', 200), ('same-site', 403),
    ('cross-site', 403), ('none', 403), ('different-port', 403),
    ('different-host', 403), ('duplicate-site', 403),
])
def test_bridge_requires_same_origin_before_relaying_notification_requests(monkeypatch, method, path, case, expected):
    import orrery_backend as backend

    calls = []

    async def main():
        async def endpoint(request):
            calls.append((request.method, request.path))
            return web.json_response({'ok': True})

        upstream = web.Application()
        upstream.router.add_route('*', '/api/{tail:.*}', endpoint)
        async with TestServer(upstream, host='127.0.0.1') as source, ClientSession() as relay:
            monkeypatch.setattr(backend, 'DASHBOARD_URL', str(source.make_url('/').origin()))
            bridge = web.Application(middlewares=[backend.own_page_only, backend.json_writes_only])
            bridge[backend.HTTP_SESSION_KEY] = relay
            bridge.router.add_route('*', '/api/{tail:.*}', backend.proxy_dashboard_passthrough)
            bridge.router.add_route('*', '/network/{tail:.*}', backend.proxy_dashboard_passthrough)
            async with TestClient(TestServer(bridge, host='127.0.0.1')) as client:
                origin = str(client.make_url('/').origin())
                headers = {
                    'same-origin': [('Sec-Fetch-Site', 'same-origin'), ('Origin', origin)],
                    'no-browser-headers': [],
                    'same-site': [('Sec-Fetch-Site', 'same-site')],
                    'cross-site': [('Sec-Fetch-Site', 'cross-site'), ('Sec-Fetch-Mode', 'navigate')],
                    'none': [('Sec-Fetch-Site', 'none')],
                    'different-port': [('Origin', str(source.make_url('/').origin()))],
                    'different-host': [('Origin', origin.replace('127.0.0.1', 'localhost'))],
                    'duplicate-site': [('Sec-Fetch-Site', 'same-origin'), ('Sec-Fetch-Site', 'same-site')],
                }[case]
                async with client.request(method, path, headers=headers,
                                          json={} if method == 'POST' else None) as response:
                    assert response.status == expected
                    assert (await response.json())['ok'] is (expected == 200)
        if expected == 200:
            assert calls == [(method, path.removeprefix('/network').split('?')[0])]
        else:
            assert calls == []

    asyncio.run(main())


@pytest.mark.parametrize(('light', 'blocked'), [(False, False), (True, False), (False, True)],
                         ids=['dark', 'light', 'permission-denied'])
def test_preview_renders_and_operates_notification_switches(light, blocked):
    html = preview_html(light=light, blocked=blocked).decode()
    script = html.split('<script>', 1)[1].split('</script>', 1)[0]
    variant = json.dumps({'light': light, 'blocked': blocked})
    run_node('const variant=' + variant + ';\nconst preview=' + json.dumps(script) + ';\n' + r"""
    const assert=require('node:assert/strict'),vm=require('node:vm');
    const card={dataset:{agent:'FixtureAgent'},isConnected:true,innerHTML:''};
    const dock={innerHTML:''};
    const styles=new Map();
    const root={dataset:{},style:{setProperty:(key,value)=>styles.set(key,value)}};
    let onClick;
    const main={addEventListener(type,callback){assert.equal(type,'click');onClick=callback;}};
    const elements={'#fixture':card,'#dock':dock,main};
    const document={documentElement:root,querySelector:selector=>elements[selector]};
    const sandbox={document,AbortSignal,AbortController,setTimeout,clearTimeout};
    sandbox.window=sandbox;
    vm.runInNewContext(preview,sandbox);

    const settle=()=>new Promise(setImmediate);
    function checkSwitch(layout,key,pressed){
      const button=layout.innerHTML.match(new RegExp('<button[^>]*data-desktop-notify="'+key+'"[^>]*>'))?.[0];
      assert.ok(button,'Expected the '+key+' switch in the preview');
      assert.ok(button.includes('aria-pressed="'+pressed+'"'),button);
      assert.match(button,/aria-disabled="false"/);
    }
    async function click(layout,key){
      onClick({target:{closest(selector){
        assert.equal(selector,'[data-desktop-notify]');
        assert.ok(layout.innerHTML.includes('data-desktop-notify="'+key+'"'));
        return {dataset:{desktopNotify:key}};
      }}});
      await settle();
    }
    (async()=>{
      await settle();
      assert.equal(root.dataset.colorTheme,variant.light?'light':undefined);
      assert.equal(styles.size>0,variant.light);
      for(const layout of [card,dock]){
        assert.doesNotMatch(layout.innerHTML,/Update Telemetry/);
        assert.match(layout.innerHTML,/check your OS notification settings/);
        checkSwitch(layout,'reply',false);
        checkSwitch(layout,'finished',true);
        if(variant.blocked)assert.match(layout.innerHTML,/OS notifications blocked/);
      }
      await click(card,'reply');
      await click(dock,'finished');
      for(const layout of [card,dock]){
        checkSwitch(layout,'reply',!variant.blocked);
        checkSwitch(layout,'finished',false);
      }
    })().catch(error=>{console.error(error);process.exitCode=1});
    """)


def test_main_window_disables_background_throttling():
    path = Path(__file__).resolve().parents[2] / 'app/src-tauri/tauri.conf.json'
    windows = json.loads(path.read_text())['app']['windows']
    main, = [window for window in windows if window['label'] == 'main']
    assert main['backgroundThrottling'] == 'disabled'
