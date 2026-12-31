"""Measure the toolbar against real roster rows in the isolated cockpit."""
import json

import pytest

from test_cockpit_tour import tour_browser


@pytest.fixture
def long_roster():
    agents = [dict(name=f'River{i}', category='agent', running=True, act_state='wait')
              for i in range(36)]
    response = ('application/json', json.dumps(dict(agents=agents)).encode())
    return {}, b'{}', {'/telemetry/agents?scope=live': response}


@pytest.mark.parametrize('tour_browser', ['long_roster'], indirect=True)
@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_roster_toolbar(tour_browser, theme):
    _, js = tour_browser
    js(f"OrreryColorTheme.setPreference('{theme}')")
    assert js("""new Promise(resolve=>{
      const end=performance.now()+3000;
      function ready(){
        if(tiles.size===36 || performance.now()>end)resolve(tiles.size===36);
        else setTimeout(ready,30);
      }
      ready();
    })""")
    measure = """new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>{
      const rect=s=>document.querySelector(s).getBoundingClientRect();
      const x=s=>rect(s).x+rect(s).width/2, y=s=>rect(s).y+rect(s).height/2;
      const group='#rosterGrouping svg', find='#rosterSearchBtn svg', select='#rosterSelectBtn svg';
      const add='#newAgentBtn', plus='#newAgentBtn path';
      const row='.agent:not(.filtered-out)';
      resolve([x(group)-x(row+' .face'), x(add)-x(row+' .pin-toggle'),
        x(find)-x(group)-36, x(select)-x(find)-36,
        x(plus)-x(add), y(plus)-y(add), rect(add).width-32, rect(add).height-32]);
    })))"""
    assert js("newAgentBtn.querySelector('path').getAttribute('d')") == 'M12 5v14M5 12h14'
    assert js(measure) == pytest.approx([0]*8, abs=.5)
    assert js("""(()=>{
      const css=getComputedStyle(newAgentBtn);
      return css.borderRadius==='50%' && [css.borderTopColor,css.backgroundColor]
        .every(color=>color!=='rgba(0, 0, 0, 0)');
    })()""")
    js("document.querySelector('.grid').style.setProperty('--roster-width','220px')")
    assert js("rosterCol.offsetWidth") == 220
    assert js(measure) == pytest.approx([0]*8, abs=.5)
    js("rosterSearchBtn.click()")
    assert js("""document.activeElement===rosterFilter && rosterFilter.offsetWidth>=70 &&
      rosterFilter.getBoundingClientRect().right<=rosterSelectBtn.getBoundingClientRect().left &&
      rosterFilter.getBoundingClientRect().top<rosterCloseBtn.getBoundingClientRect().bottom""")
    js("rosterSelectBtn.click()")
    assert js("rosterSelectMode && rosterFilter.offsetWidth>0 && rosterHead.scrollWidth<=rosterHead.clientWidth")
    js("rosterSearchBtn.click()")
    assert js("rosterSelectMode && rosterFilter.hidden && !rosterCloseBtn.hidden")
    js("rosterCloseBtn.click();rosterEl.scrollTop=400")
    assert js("rosterEl.scrollTop>0")
    assert js(measure) == pytest.approx([0]*8, abs=.5)
    # Remove overflow without changing the rail width. A classic scrollbar
    # gives its space back to the pin, and the launch button must follow it.
    js("rosterFilter.value='River12';applyRosterFilter()")
    assert js("rosterEl.scrollHeight===rosterEl.clientHeight")
    assert js(measure) == pytest.approx([0]*8, abs=.5)
