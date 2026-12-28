"""Exercise the bundled Android setup menu without a phone or a relay."""
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from cdp_client import _MiniCDP

ASSETS = Path(__file__).resolve().parents[2] / 'app/android/assets'


@pytest.fixture
def menu():
    url = os.getenv('ORRERY_CDP_URL')
    if not url:
        pytest.skip('needs the isolated test browser')
    with urlopen(Request(url + '/json/new?about:blank', method='PUT')) as response:
        tab = json.load(response)
    c = _MiniCDP(tab['webSocketDebuggerUrl'])
    try:
        c.call('Emulation.setDeviceMetricsOverride', width=412, height=915, deviceScaleFactor=1, mobile=True)
        c.call('Page.setDocumentContent', frameId=c.call('Page.getFrameTree')['frameTree']['frame']['id'],
               html=(ASSETS/'setup.html').read_text().replace('<script src="setup.js"></script>', ''))
        c.eval("window.calls=[];window.app={act:(...args)=>calls.push(args)};")
        c.eval((ASSETS/'setup.js').read_text())
        yield c
    finally:
        c.close()
        urlopen(url + '/json/close/' + tab['id']).close()


def tap(client, selector):
    x, y = client.eval("""(()=>{const r=document.querySelector(%s).getBoundingClientRect();
        return [r.x+r.width/2,r.y+r.height/2]})()""" % json.dumps(selector))
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)


def test_switch_menu(menu):
    client, menu = menu, menu.eval
    menu("""window.view={step:'list',name:'studio',tailscale:'on',hosts:[
      {id:0,address:'studio.test',current:true},{id:1,address:'desk.one.test',removable:true},
      {id:2,address:'desk.two.test',removable:true,status:'No reply'}]};
      setup.show(view)""")
    assert menu("document.body.innerText.includes('Connected')")
    assert menu("document.querySelectorAll('.host small').length") == 2
    assert menu("document.querySelector('[data-id=\"1\"]').disabled")
    tap(client, '[data-id="1"]')
    assert not menu("calls.some(([op])=>op==='choose')")
    menu("setup.status(1,'Ready')")
    tap(client, '[data-id="1"]')
    assert menu("calls.at(-1)") == ['choose', '1']
    menu("setup.show({...view,step:'switching',target:1})")
    assert menu("document.body.innerText.includes('Connecting…') && !document.querySelector('#orbit').getClientRects().length")
    tap(client, '#other')
    assert menu("calls.at(-1)[0]") == 'cancel'
    menu("setup.show({...view,step:'offline',target:1,why:'silent'})")
    assert menu("document.querySelector('#note').innerText.includes('No answer')")
    assert menu("document.querySelector('#status-1').innerText") == 'Retry'
    tap(client, '[data-id="0"]')
    assert menu("calls.at(-1)") == ['choose', '0']
    menu("setup.show({...view,hosts:view.hosts.slice(0,1)})")
    tap(client, '#add')
    assert menu("calls.at(-1)[0]") == 'add'


def test_long_menu_only_checks_visible_rows_and_keeps_add_in_reach(menu):
    client, menu = menu, menu.eval
    menu("""setup.show({step:'list',tailscale:'on',name:'Computer 1',
      anchor:{top:.07,right:.38,theme:'light'},
      hosts:Array.from({length:30},(_,id)=>({id,current:id===0,removable:id>0,address:'Computer '+(id+1)}))})""")
    menu("""new Promise(resolve=>{
        const original=app.act;
        app.act=(...args)=>{original(...args);if(args[0]==='check')resolve(true)};
        if(calls.some(([op])=>op==='check'))resolve(true);
        setTimeout(()=>resolve(false),2000);
    })""")
    assert menu("document.documentElement.classList.contains('light')")
    assert menu("document.querySelector('#hosts').scrollHeight>innerHeight")
    assert menu("document.querySelector('#add').getBoundingClientRect().bottom<=innerHeight")
    assert menu("calls.some(([op])=>op==='check') && calls.every(([op,id])=>op!=='check'||(id!=='0'&&id!=='29'))")
    tap(client, '#manage')
    client.call('Emulation.setDeviceMetricsOverride', width=915, height=412, deviceScaleFactor=1, mobile=True)
    menu("document.body.style.fontSize='24px'")
    assert menu("document.querySelector('[aria-label^=Forget]').getBoundingClientRect().width>=48")
    assert menu("document.querySelector('#hosts').clientHeight>=120 && document.body.scrollWidth<=innerWidth")
    assert menu("document.querySelector('#add').getBoundingClientRect().bottom<=innerHeight")
    assert menu("!document.querySelector('.current [aria-label^=Forget]')")
    menu("const forget=document.querySelector('[aria-label^=Forget]');forget.click();forget.click()")
    assert menu("calls.at(-1)") == ['forget', '1']
    menu("document.body.click()")
    assert menu("calls.at(-1)[0]") == 'back'
