"""The usage popover as instruments: one row per provider, the closest window on the dial.

The header strip keeps its own contract (see test_reported_provider_usage and
test_deepseek_usage); this file only pins the open ledger: which window owns the
dial, that every window also gets a bar, what a provider without a reading looks
like, how a balance is drawn, and how the arc moves when the numbers change.
"""
import json
import time

import pytest

from test_cockpit_tour import BRIDGE, node, tour_browser
from test_deepseek_usage import usage_dom

CLAUDE = dict(provider='claude', status='ok', observed_at=1792370000, buckets=[
    dict(id='five_hour', label='5h', remaining_percent=12, window_seconds=18000,
         resets_at=1792372820),
    dict(id='weekly', label='Weekly', remaining_percent=63, window_seconds=604800,
         resets_at=1792656800)])
CODEX = dict(provider='codex', status='ok', observed_at=1792370000, buckets=[
    dict(id='weekly', label='Weekly', remaining_percent=41, window_seconds=604800,
         resets_at=1792450000),
    dict(id='five_hour', label='5h', remaining_percent=88, window_seconds=18000,
         resets_at=1792375000),
    dict(id='spark', label='Spark · Weekly', remaining_percent=100, window_seconds=604800,
         resets_at=1792900000)])


def payload(*entries):
    import usage_probe as up
    return dict(ts=1792370000, providers=[up.provider_from_quota_payload(e).to_json() for e in entries])


def rows(evaluate):
    return evaluate("""[...document.querySelectorAll('#usageDials .up-prov')].map(s=>({
      name:s.querySelector('.up-name').textContent,
      dial:s.querySelector('.up-num')?s.querySelector('.up-num').textContent:null,
      emptyDial:!!s.querySelector('.up-dial-empty'),
      arc:s.querySelector('.up-arc')&&s.querySelector('.up-arc').style.getPropertyValue('--arc'),
      asof:[...s.querySelectorAll('.up-asof')].map(e=>e.textContent),
      bars:[...s.querySelectorAll('.up-bar-name')].map(e=>e.textContent),
      pcts:[...s.querySelectorAll('.up-bar-pct')].map(e=>e.textContent),
      whens:[...s.querySelectorAll('.up-bar-when')].map(e=>e.textContent),
      notes:[...s.querySelectorAll('.up-empty')].map(e=>e.textContent),
      missing:s.classList.contains('up-missing'),
      tier:[...s.classList].find(c=>c.startsWith('tier-')),
      label:s.getAttribute('aria-label')
    }))""")


def usage_node(script):
    html = (BRIDGE / 'cockpit.html').read_text(encoding='utf-8')
    start = html.index('const USAGE_WARN=')
    end = html.index("document.getElementById('settingsPopover').addEventListener", start)
    return node("const window={addEventListener(){},matchMedia:()=>({matches:true})};\n" + html[start:end] + script)


@pytest.mark.parametrize('older_stage', ['response', 'json', 'error'])
def test_usage_poll_shares_an_inflight_read_and_releases_after_failure(older_stage):
    result = usage_node('const olderStage=' + json.dumps(older_stage) + ';' + """
      const pending=[], paints=[],spawnSwitch=null;
      global.fetch=(url)=>new Promise((resolve,reject)=>pending.push({url,resolve,reject}));
      const document={getElementById:()=>({matches:()=>true})};
      renderUsageSettings=()=>{};
      renderUsagePill=()=>paints.push(usageData.providers[0].windows[0].remaining_percent);
      renderUsagePopover=()=>{};
      const snapshot=(status,remaining)=>({providers:[{provider:'claude',observed_at:190,windows:[{
        value_status:status,remaining_percent:remaining,observed_at:190,resets_at:200}]}]});
      const reply=data=>({ok:true,json:async()=>data});
      (async()=>{
        const before=snapshot('current',86);
        usageData=before;
        const older=pollUsage(false);
        let finishJson;
        if(olderStage==='json'){
          const body=new Promise(resolve=>{finishJson=resolve;});
          pending[0].resolve({ok:true,json:()=>body});
          await Promise.resolve();
        }
        pollUsage(true);
        if(pending.length!==1)throw Error('duplicate request');
        if(olderStage==='error')pending[0].reject(new Error('old request failed'));
        if(olderStage==='response')pending[0].resolve(reply(before));
        if(olderStage==='json')finishJson(before);
        await older;
        const newer=pollUsage(true);
        pending[1].resolve(reply(snapshot('unknown',null)));
        await newer;
        console.log(JSON.stringify({urls:pending.map(p=>p.url),paints,window:usageData.providers[0].windows[0]}));
      })();
    """)
    assert result == {
        'urls': ['/telemetry/usage', '/telemetry/usage?refresh=1'],
        'paints': [86, None],
        'window': {'value_status': 'unknown', 'remaining_percent': None, 'observed_at': 190, 'resets_at': 200},
    }


def test_switch_choice_marks_previous_usage():
    html = (BRIDGE / 'cockpit.html').read_text()
    start = html.index('function paintSwitchPermissions(')
    permissions = html[start:html.index('\n}', start) + 2]
    assert usage_node(permissions + html[html.index('function paintSwitchChoice()'):html.index('function switchAgentFamily(')] + """
      const spawnSwitch=null;
      const foot={firstElementChild:{},lastElementChild:{}},document={getElementById:()=>foot};
      const selFamily='codex',spawnRemoteMode=()=>false,switchChoice=()=>null;
      console.log(JSON.stringify(['current','previous','stale'].map(kind=>{
        usageData={providers:[{provider:'codex',status:kind==='stale'?'stale':'ok',
          windows:[{remaining_percent:79,value_status:kind==='previous'?'previous':'current'}]}]};
        paintSwitchChoice();return foot.firstElementChild.textContent;
      })));
    """) == ['79% left', '79% left · Prev', '79% left · Prev']


def test_refreshing_codex_retries_once_only_on_visible_page():
    result = usage_node("""
      const timers=[],paints=[],spawnSwitch=null;
      const document={hidden:false,getElementById:()=>({matches:()=>false})};
      global.setTimeout=fn=>timers.push(fn);
      renderUsageSettings=()=>{};
      renderUsagePill=()=>{};
      global.fetch=async url=>{
        paints.push(url);
        return {ok:true,json:async()=>({providers:[
          {provider:'codex:研究',status:'unavailable',reason:'refresh_in_progress',windows:[]}]})};
      };
      (async()=>{
        await pollUsage(false);
        await timers.shift()();
        if(timers.length)throw Error('repeated retry');
        await pollUsage(false);
        document.hidden=true;
        await timers.shift()();
        console.log(JSON.stringify(paints));
      })();
    """)
    assert result == ['/telemetry/usage', '/telemetry/usage?refresh=1', '/telemetry/usage']


def test_stale_provider_marks_all_known_detail_rows_previous_without_countdowns():
    result = usage_node("""
      class Element {
        constructor(){
          this.children=[];this.parts=new Map();this.attrs={};this.childrenClasses=new Set();
          this.classList={add:c=>this.childrenClasses.add(c),toggle:(c,on)=>{
            if(on)this.childrenClasses.add(c);else this.childrenClasses.delete(c);
          }};
          this.style={setProperty(){}};
        }
        get childElementCount(){return this.children.length;}
        appendChild(el){this.children.push(el);}
        append(...els){this.children.push(...els);}
        prepend(el){this.children.unshift(el);}
        querySelector(name){
          if(!this.parts.has(name))this.parts.set(name,new Element());
          return this.parts.get(name);
        }
        setAttribute(name,value){this.attrs[name]=value;}
      }
      const document={createElement:()=>new Element()};
      Date.now=()=>201000;
      const current={id:'five_hour',label:'5h',remaining_percent:86,window_seconds:18000,
        value_status:'current',observed_at:190,resets_at:200};
      const future={id:'weekly',label:'7d',remaining_percent:63,window_seconds:604800,resets_at:240};
      const unknown={id:'unknown',label:'Other',value_status:'unknown',resets_at:170};
      const extra={id:'extra',label:'7d',extra:true,limit:'Other models',remaining_percent:100,resets_at:240};
      function read(status){
        const row=usageProviderRow({provider:'claude',status,observed_at:190,windows:[current,future,unknown,extra]});
        const [dial,body]=row.children;
        return {dial:dial.title,label:row.attrs['aria-label'],bars:body.children[1].children.map(bar=>({
          value:bar.querySelector('.up-bar-pct').textContent,when:bar.querySelector('.up-bar-when').textContent,
          title:bar.title,style:bar.className
        }))};
      }
      console.log(JSON.stringify({fallback:read('stale'),live:read('ok'),atReset:usageUntil(201)}));
    """)
    fallback, live = result['fallback'], result['live']
    assert [(r['value'], r['when']) for r in fallback['bars']] == [
        ('86%', 'Previous'), ('63%', 'Previous'), ('—', 'Unknown'), ('100%', 'Previous'),
    ]
    assert all('up-previous' in r['style'] and 'previous value' in r['title']
               for r in fallback['bars'] if r['when'] == 'Previous')
    assert 'previous value' in fallback['dial'] and 'previous value' in fallback['label']
    assert all('reset' not in part for part in [fallback['dial'], fallback['label'],
                                                *(r['title'] for r in fallback['bars'])])
    assert live['bars'][0]['when'] == '' and 'reset' not in live['bars'][0]['title']
    assert live['bars'][1]['when'] == '1m' and 'resets in 1m' in live['label']
    assert result['atReset'] == ''


def test_the_closest_window_owns_the_dial_and_every_window_gets_a_bar(tour_browser):
    _, evaluate = tour_browser
    evaluate(f"Date.now=()=>{CLAUDE['observed_at'] * 1000}")
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    got = rows(evaluate)
    assert [r['name'] for r in got] == ['Claude', 'Codex']
    assert (got[0]['name'], got[0]['dial'], got[0]['arc']) == ('Claude', '12%', '12')
    # The dial's own window is a bar too, in its place on the window axis.
    assert (got[0]['bars'], got[0]['pcts']) == (['5h', 'Weekly'], ['12%', '63%'])
    # 12% left is low even when the consumption pace is healthy.
    assert got[0]['missing'] is False and got[0]['tier'] == 'tier-low'
    # Codex: the weekly window is closer than the five-hour one, so it leads.
    assert got[1]['dial'] == '41%'
    assert got[1]['bars'] == ['5h', 'Weekly', 'Spark'] and got[1]['pcts'] == ['88%', '41%', '100%']
    # 41% left is warn even when well ahead of pace.
    assert got[1]['tier'] == 'tier-warn'
    # The row says which window it leads with, and nothing else.
    assert got[0]['label'].startswith('Claude, 5h at 12 percent left, resets in ')
    assert got[1]['label'].startswith('Codex, Weekly at 41 percent left, resets in ')


def test_a_fresh_reading_does_not_say_when_it_was_read(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    assert [r['asof'] for r in rows(evaluate)] == [[], []]


@pytest.mark.parametrize('theme,width', [('dark', 1280), ('light', 390)])
def test_mixed_freshness_prefers_current_and_marks_historical_windows(tour_browser, theme, width):
    client, evaluate = tour_browser
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=860, deviceScaleFactor=1, mobile=False)
    # The dial counts up from its last value; read the value, not a frame of it.
    client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
    evaluate(f"OrreryColorTheme.setPreference({json.dumps(theme)})")
    usage_dom(evaluate, payload(dict(provider='claude', status='ok', observed_at=200, buckets=[
        dict(id='five_hour', label='5h', remaining_percent=86, value_status='current', observed_at=200),
        dict(id='model-fable', label='Fable', remaining_percent=60, value_status='previous', observed_at=100,
             resets_at=150),
        dict(id='model-opus', label='Opus', remaining_percent=0, value_status='unknown', observed_at=80),
        dict(id='weekly', label='7d', remaining_percent=90),
    ])))

    got = evaluate("""(()=>{
      const pop=document.getElementById('usagePopover');pop.showPopover();
      usageClock=ts=>'time-'+ts;
      renderUsagePill();renderUsagePopover();
      const slot=document.querySelector('#usageBtn [data-provider="claude"]');
      const bars=[...pop.querySelectorAll('.up-bar')];
      const flags=bars.map(row=>row.querySelector('.up-bar-when'));
      const reading={theme:OrreryColorTheme.resolved, pill:slot.textContent, pillTitle:slot.title,
        dial:pop.querySelector('.up-num').textContent, dialTitle:pop.querySelector('.up-dial').title,
        bars:bars.map(row=>[row.querySelector('.up-bar-name').textContent,
          row.querySelector('.up-bar-pct').textContent, row.querySelector('.up-bar-when').textContent,
          !!row.querySelector('.up-bar-meter b')]), previousTitle:bars[1].title, unknownTitle:bars[2].title,
        fits:flags.every(flag=>flag.scrollWidth<=flag.clientWidth),
        neutral:getComputedStyle(bars[1].querySelector('b')).backgroundColor!==
          getComputedStyle(bars[0].querySelector('b')).backgroundColor};
      const fable=usageData.providers.find(p=>p.provider==='claude').windows.find(w=>w.id==='model-fable');
      fable.value_status='current';fable.remaining_percent=8;
      renderUsagePill();renderUsagePopover();
      reading.fableCurrent=[slot.querySelector('b').textContent,slot.title,pop.querySelector('.up-num').textContent];
      pop.hidePopover();return reading;
    })()""")
    assert got['fableCurrent'][0] == '86%' and 'Fable' not in got['fableCurrent'][1]
    assert got['fableCurrent'][2] == '8%'
    assert got['theme'] == theme and got['fits'] and got['neutral']
    assert got['pill'] == got['dial'] == '86%'
    assert got['bars'] == [['5h', '86%', '', True], ['Fable', '60%', 'Previous', True],
                           ['Opus', '—', 'Unknown', False], ['7d', '90%', '', True]]
    assert 'time-200' in got['dialTitle'] and 'previous value' not in got['dialTitle']
    assert 'previous value' in got['previousTitle'] and 'time-100' in got['previousTitle']
    assert 'reset' not in got['previousTitle'] and '0%' not in got['unknownTitle']
    assert 'current value unknown' in got['unknownTitle'] and 'time-80' in got['unknownTitle']
    assert got['previousTitle'] not in got['pillTitle'] and got['unknownTitle'] in got['pillTitle']


def test_only_previous_and_only_unknown_windows_are_distinct(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(
        dict(provider='claude', status='ok', observed_at=200, buckets=[
            dict(id='five_hour', label='5h', remaining_percent=10, value_status='previous', observed_at=100)]),
        dict(provider='codex', status='stale', observed_at=80, buckets=[
            dict(id='weekly', label='7d', value_status='unknown', observed_at=80)]),
    ))
    got = rows(evaluate)
    assert (got[0]['dial'], got[0]['whens'], got[0]['arc']) == ('10%', ['Previous'], '10')
    assert 'previous value' in got[0]['label']
    assert (got[1]['dial'], got[1]['pcts'], got[1]['whens'], got[1]['arc']) == ('?', ['—'], ['Unknown'], None)
    assert got[1]['label'] == 'Codex, current value unknown'
    assert evaluate("""[...document.querySelectorAll('#usageBtn .up-p')].map(e=>e.textContent)""") == ['10%Prev', '—']
    assert 'Claude 10%, previous value' in evaluate("document.querySelector('#usageBtn').ariaLabel")
    assert 'Codex current value unknown' in evaluate("document.querySelector('#usageBtn').ariaLabel")


def test_a_stale_reading_names_the_minute_in_words(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(dict(CLAUDE, status='stale'), CODEX))
    got = rows(evaluate)
    assert got[0]['asof'] == ['as of 12:00'] and got[1]['asof'] == []
    assert got[0]['whens'] == ['Previous', 'Previous']
    assert evaluate("""(()=>{const n=document.querySelector('#usageDials .up-name');
      return {text:n.textContent,mark:getComputedStyle(n,'::after').content};})()""") == {
        'text': 'Claude', 'mark': 'none'}
    assert got[0]['label'].endswith('last read 12:00')

    # The cached balance keeps its observation; the ledger says the minute too.
    usage_dom(evaluate, dict(providers=[dict(
        provider='dsh', measurement_kind='balance', status='stale', observed_at=1792370000,
        windows=[], reason='telemetry_unavailable',
        balance=dict(currency='USD', total_balance='12.3400', is_available=True))]))
    balance = rows(evaluate)[0]
    assert balance['asof'] == ['as of 12:00'] and balance['notes'] == ['Account available.']


def test_a_window_nothing_has_drawn_on_says_untouched(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CODEX))
    got = rows(evaluate)
    assert got[0]['bars'] == ['5h', 'Weekly', 'Spark']
    assert evaluate("""(()=>{const r=document.querySelectorAll('#usageDials .up-bar')[2];
      const w=r.querySelector('.up-bar-when');
      return {when:w.textContent,wtitle:w.title,pct:r.querySelector('.up-bar-pct').textContent,
              title:r.title};})()""") == {
        'when': '—', 'wtitle': 'untouched', 'pct': '100%',
        'title': 'Spark: untouched, Weekly at 100% left'}


@pytest.mark.parametrize('entry, reason, note', [
    (dict(provider='antigravity', status='unavailable', observed_at=1792370000,
          reason='telemetry_unavailable', buckets=[]),
     'telemetry is not answering', 'telemetry is not answering. Last read at 12:00.'),
    (dict(provider='claude', status='unavailable', reason='sign_in_required', buckets=[]),
     'Claude credentials not found', 'Claude credentials not found. This does not mean you are signed out. Check claude auth status; if signed in, run Claude Code normally (e.g. /usage), and sign in only if the CLI asks.'),
    (dict(provider='claude', status='unavailable', reason='account_auth_rejected', buckets=[]),
     'Claude usage credentials rejected', 'Claude usage credentials rejected. This does not mean you are signed out. Check claude auth status; if signed in, run Claude Code normally (e.g. /usage), and sign in only if the CLI asks.'),
])
def test_a_provider_without_a_reading_shows_a_question_and_a_reason(tour_browser, entry, reason, note):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(entry))
    got = rows(evaluate)[0]
    assert got['missing'] is True and got['dial'] == '?' and got['arc'] is None
    assert got['bars'] == [] and got['asof'] == []
    assert got['notes'] == [note]
    assert got['label'] == f'{got["name"]}, not reported. {reason}.'
    assert '%' not in evaluate("document.querySelector('#usageDials .up-prov').textContent")


def test_a_balance_leaves_the_dial_slot_empty_and_shows_the_amount(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    for balance, amount, note, low, warn in [
        (dict(currency='USD', total_balance='12.3400', is_available=True),
         '$12.34', 'Account available.', False, False),
        (dict(currency='USD', total_balance='4.99', is_available=True),
         '$4.99', 'Account available.', True, False),
        (dict(currency='USD', total_balance='0.0000', is_available=False),
         '$0.00', 'Account unavailable.', True, True),
    ]:
        entry = dict(provider='dsh', measurement_kind='balance', status='ok',
                     observed_at=1792370000, buckets=[], balance=balance)
        usage_dom(evaluate, dict(providers=[up.provider_from_quota_payload(entry).to_json()]))
        got = rows(evaluate)[0]
        # A balance has no denominator: the dial slot is empty, and the name's
        # own mark is the only logo on the row.
        assert (got['name'], got['dial'], got['arc'], got['emptyDial']) == ('DeepSeek', None, None, True)
        assert evaluate("""(()=>{const d=document.querySelector('#usageDials .up-prov .up-dial');
          return {empty:d.classList.contains('up-dial-empty'), ring:!!d.querySelector('.up-ring'),
                  logo:!!d.querySelector('img'),
                  logos:document.querySelectorAll('#usageDials .up-prov .up-logo').length};})()""") == {
            'empty': True, 'ring': False, 'logo': False, 'logos': 1}
        assert got['notes'] == [note] and got['bars'] == []
        assert got['label'] == (f'DeepSeek, balance {amount}, account unavailable' if warn
                                else f'DeepSeek, balance {amount}')
        classes = evaluate("""(()=>{const a=document.querySelector('#usageDials .up-amount');
          return [a.textContent,a.classList.contains('up-balance-low'),
                  a.classList.contains('up-balance-warning')];})()""")
        assert classes == [amount, low, warn]
    assert 'Account balances are in dollars' in evaluate(
        "document.getElementById('usageKicker').title")


def test_arcs_sweep_on_open_and_move_on_change_unless_motion_is_reduced(tour_browser):
    client, evaluate = tour_browser

    def render(data, opening):
        # Read the arc in the same task as the render: the two rAF ticks that
        # start the sweep must not race the next CDP round trip.
        return evaluate("""(()=>{usageClock=()=> '12:00';usageData=DATA;renderUsagePopover(OPENING);
          return document.querySelector('#usageDials .up-arc').style.getPropertyValue('--arc');})()"""
                        .replace('DATA', json.dumps(data)).replace('OPENING', 'true' if opening else 'false'))

    arc = """(()=>{const a=document.querySelector('#usageDials .up-arc');
      return [a.style.getPropertyValue('--arc'),getComputedStyle(a).transitionDuration];})()"""

    assert render(payload(CLAUDE), opening=True) == '0'   # opens empty
    assert evaluate(arc) == ['0', '0.55s']                # with the ring in motion
    time.sleep(.2)
    assert evaluate(arc)[0] == '12'                       # and lands on the reading

    moved = dict(CLAUDE, buckets=[{**CLAUDE['buckets'][0], 'remaining_percent': 25},
                                  CLAUDE['buckets'][1]])
    assert render(payload(moved), opening=False) == '12'  # a poll moves it from where it was
    time.sleep(.2)
    assert evaluate(arc)[0] == '25'

    client.call('Emulation.setEmulatedMedia',
                features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    assert render(payload(CLAUDE), opening=True) == '12'  # reduced motion: straight there
    assert evaluate(arc) == ['12', '0s']
    assert evaluate("document.querySelector('#usageDials .up-num').textContent") == '12%'
    client.call('Emulation.setEmulatedMedia', features=[])


def test_the_ledger_uses_no_shouted_labels_and_no_middot_sentences(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    text = evaluate("""document.getElementById('usageDials').textContent
      + document.getElementById('usageKicker').textContent""")
    assert '·' not in text
    assert '→' not in text
    assert evaluate("""[...document.querySelectorAll('#usageDials .up-name,#usageDials .up-asof,#usageDials .up-bar-name,#usageDials .up-bar-when,#usageDials .up-bar-pct,#usageDials .up-empty,#usageKicker')]
      .every(e=>getComputedStyle(e).textTransform==='none'
        && (getComputedStyle(e).letterSpacing==='normal'
            || parseFloat(getComputedStyle(e).letterSpacing)<=0.6))
      && [...document.querySelectorAll('#usageDials .up-num')].every(e=>getComputedStyle(e).textTransform==='none')""")

def test_the_bar_row_is_one_fixed_line_across_providers(tour_browser):
    _, evaluate = tour_browser
    now = int(time.time())
    left = dict(provider='claude', status='ok', observed_at=now, buckets=[
        dict(id='five_hour', label='5h', remaining_percent=8, window_seconds=18000,
             resets_at=now + 4 * 3600 + 49 * 60),
        dict(id='weekly', label='Weekly', remaining_percent=42, window_seconds=604800,
             resets_at=now + 3 * 86400 + 15 * 3600)])
    right = dict(provider='codex', status='ok', observed_at=now, buckets=[
        dict(id='weekly', label='Weekly', remaining_percent=63, window_seconds=604800,
             resets_at=now + 6 * 86400 + 22 * 3600),
        dict(id='five_hour', label='5h', remaining_percent=97, window_seconds=18000,
             resets_at=now + 2 * 3600 + 28 * 60)])
    usage_dom(evaluate, payload(left, right))
    got = evaluate("""(()=>{
      const pop=document.getElementById('usagePopover');pop.showPopover();
      const box=e=>{const r=e.getBoundingClientRect();return {left:r.left,right:r.right,width:r.width};};
      const rows=[...document.querySelectorAll('#usageDials .up-bar')].map(r=>({
        name:r.querySelector('.up-bar-name').textContent,
        pct:r.querySelector('.up-bar-pct').textContent,
        when:r.querySelector('.up-bar-when').textContent,
        meter:box(r.querySelector('.up-bar-meter')),pctBox:box(r.querySelector('.up-bar-pct')),
        color:getComputedStyle(r.querySelector('.up-bar-meter b')).backgroundColor,
        tier:[...r.classList].find(c=>c.startsWith('tier-'))}));
      const result={rows,kicker:document.querySelector('#usageKicker').textContent,
        title:document.querySelector('#usageKicker').title,
        foot:document.querySelectorAll('#usageDials .up-foot').length,
        digits:[...document.querySelectorAll('#usageDials .up-bar-pct')].map(e=>e.textContent),
        width:document.querySelector('#usageDials .up-bar-meter').getBoundingClientRect().width};
      pop.hidePopover();
      return result;})()""")
    rows = got['rows']
    # name | bar | % | until, on one set of columns for every provider
    assert len({round(r['meter']['left']) for r in rows}) == 1
    assert len({round(r['pctBox']['right']) for r in rows}) == 1
    assert all(r['meter']['width'] > 110 for r in rows)
    # One countdown form everywhere: "4h 49m" / "3d 15h", never "in ..."
    assert [r['when'][:3] for r in rows] == ['4h ', '3d ', '2h ', '6d ']
    assert all(not r['when'].startswith('in ') for r in rows)
    # Bars wear the remaining-quota tiers, not the pace tiers.
    assert [r['tier'] for r in rows] == ['tier-low', 'tier-warn', 'tier-ok', 'tier-ok']
    assert len({r['color'] for r in rows}) == 3
    # The prose that explained the sheet is gone; the kicker keeps the read time.
    assert got['kicker'] == 'Read at 12:00.' and got['foot'] == 0
    assert 'Read-only, refreshed every minute.' in got['title']
    assert 'Claude: OAuth usage endpoint. Codex: app server.' in got['title']


def test_small_labels_take_the_body_sans_and_tabular_digits(tour_browser):
    """The sheet reads as prose: only the two big readings keep the serif."""
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    got = evaluate("""(()=>{
      const pick=s=>{const e=document.querySelector(s);if(!e)return null;
        const c=getComputedStyle(e);return {family:c.fontFamily,nums:c.fontVariantNumeric};};
      return {asof:pick('#usageDials .up-asof'),
        barName:pick('#usageDials .up-bar-name'),barWhen:pick('#usageDials .up-bar-when'),
        barPct:pick('#usageDials .up-bar-pct'),kicker:pick('#usageKicker'),
        name:pick('#usageDials .up-name'),num:pick('#usageDials .up-num')};
    })()""")
    labels = ('barName', 'barWhen', 'barPct', 'kicker')
    for key in labels:
        family = got[key]['family']
        assert 'IBM Plex Sans' in family, (key, family)
        assert 'Mono' not in family, (key, family)
    for key in ('barWhen', 'barPct', 'kicker'):
        assert got[key]['nums'] == 'tabular-nums', (key, got[key]['nums'])
    # The provider name and the dial reading stay in the serif.
    assert 'Fraunces' in got['name']['family'] and 'Fraunces' in got['num']['family']


def test_header_tail_only_marks_current_shortfalls_of_at_least_three_points():
    result = usage_node("""
      Date.now=()=>1000000;
      let markup='';
      const meter={insertAdjacentHTML(_,html){markup=html;}};
      const slot={querySelector(sel){
        return sel==='.up-meter'?meter:markup?{remove(){markup='';}}:null;
      }};
      function paint(left,seconds=50,status='current',stale=false){
        const w={remaining_percent:left,window_seconds:100,resets_at:1000+seconds,value_status:status};
        return paintUsagePaceTail(slot,w,stale);
      }
      const first=paint(47),tail=markup;
      const cleared=paint(47.01)===''&&!markup;
      const quiet=[paint(60),paint(50),paint(null),paint(1,50,'unknown'),
        paint(1,50,'previous'),paint(1,50,'current',true),paint(0,0.1),paint(0,0),
        paint(100,99.9),paintUsagePaceTail(slot,null,false)];
      console.log(JSON.stringify({first,tail,cleared,quiet,reset:paint(95,99.9)}));
    """)
    assert result['first'] == ', -3% vs pace'
    assert 'stroke-dasharray="3 100"' in result['tail']
    assert 'rotate(180 14 14)' in result['tail']
    assert result['cleared']
    assert result['quiet'] == [''] * 10
    assert result['reset'] == ', -5% vs pace'


def test_header_pace_tail_tracks_the_current_reading_and_accessible_text(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const pill=document.getElementById('usageBtn');
      const w={label:'5h',remaining_percent:25,window_seconds:18000,resets_at:Date.now()/1000+9000};
      const provider={provider:'claude',status:'ok',windows:[w]};
      usageData={providers:[provider]};
      const read=()=>{
        renderUsagePill();
        const slot=pill.querySelector('[data-provider="claude"]');
        return [slot.querySelectorAll('.up-pace-tail').length,slot.title.includes('-25% vs pace'),
          pill.getAttribute('aria-label').includes('-25% vs pace')];
      };
      const current=read(),again=read();
      provider.status='stale';
      const stale=read();
      provider.status='ok';
      w.remaining_percent=80;
      return [current,again,stale,read()];
    })()""")
    assert result == [[1, True, True]] * 2 + [[0, False, False]] * 2


def test_pace_calculation_spans_thresholds_and_caret_dom():
    result = usage_node("""
      class Element {
        constructor(){
          this.children=[];this.parts=new Map();this.attrs={};this.childrenClasses=new Set();
          this.className='';this.innerHTML='';this.textContent='';
          this.classList={add:c=>this.childrenClasses.add(c),toggle:(c,on)=>{
            if(on)this.childrenClasses.add(c);else this.childrenClasses.delete(c);
          }};
          this.style={setProperty(){}};
        }
        get childElementCount(){return this.children.length;}
        appendChild(el){this.children.push(el);}
        append(...els){this.children.push(...els);}
        prepend(el){this.children.unshift(el);}
        querySelector(name){
          if(!this.parts.has(name))this.parts.set(name,new Element());
          return this.parts.get(name);
        }
        setAttribute(name,value){this.attrs[name]=value;}
      }
      const document={createElement:()=>new Element()};
      const NOW=1000000;
      Date.now=()=>NOW*1000;

      // Span priority: explicit window_seconds overrides label fallback; fallbacks cover 5h/7d/Weekly/Fable/Monthly.
      const spans={
        real:usageWindowSpanSeconds({id:'five_hour',label:'5h',window_seconds:14400}),
        fiveH:usageWindowSpanSeconds({id:'a',label:'5h'}),
        sevenD:usageWindowSpanSeconds({id:'b',label:'7d'}),
        weekly:usageWindowSpanSeconds({id:'c',label:'Weekly'}),
        fable:usageWindowSpanSeconds({id:'d',label:'Fable'}),
        monthly:usageWindowSpanSeconds({id:'e',label:'Monthly'}),
        unknown:usageWindowSpanSeconds({id:'custom',label:'Custom'})
      };

      // Pace calculation & clamping (remaining > span clamps to 100%).
      const clamped=usageWindowPace({id:'five_hour',label:'5h',remaining_percent:70,resets_at:NOW+20000},false);
      const realSpan=usageWindowPace({id:'custom',label:'5h',remaining_percent:70,window_seconds:10000,resets_at:NOW+5000},false);
      const fallbackWeekly=usageWindowPace({id:'w',label:'Weekly',remaining_percent:49,resets_at:NOW+86*3600},false);
      const fallbackFable=usageWindowPace({id:'f',label:'Fable',remaining_percent:100,resets_at:NOW+86*3600},false);
      const fallbackMonthly=usageWindowPace({id:'m',label:'Monthly',remaining_percent:71,resets_at:NOW+557*3600},false);
      const noReset=usageWindowPace({id:'five_hour',label:'5h',remaining_percent:10},false);
      const expired=usageWindowPace({id:'five_hour',label:'5h',remaining_percent:10,resets_at:NOW},false);
      const prev=usageWindowPace({id:'five_hour',label:'5h',remaining_percent:10,value_status:'previous',resets_at:NOW+9000},false);

      // Exact 3-tier delta boundaries: > -5 (ok), -15 < delta <= -5 (warn), <= -15 (low).
      const tiers=[
        usagePaceTier(-4.9),usagePaceTier(-5),usagePaceTier(-14.9),usagePaceTier(-15),
        usagePaceTier(12),usagePaceTier(-18)
      ];
      const negZeroSummary=usagePaceSummary({pacePct:50.3,delta:-0.3,tier:'ok'});

      // DOM structure: known reset renders carets + pace title; unknown reset omits carets + preserves static tier.
      function inspectRow(prov){
        const sec=usageProviderRow(prov);
        const [dial,body]=sec.children;
        const bars=body.children[1].children.map(bar=>{
          const meter=bar.querySelector('.up-bar-meter');
          const mark=meter.children.find(c=>c.className==='up-bar-mark')||null;
          return {
            cls:bar.className,
            title:bar.title,
            pct:bar.querySelector('.up-bar-pct').textContent,
            markStyle:mark?mark.style.left:null,
            markSvg:mark?mark.innerHTML:null
          };
        });
        return {
          secClasses:[...sec.childrenClasses],
          dialTitle:dial.title,
          dialHtml:dial.innerHTML,
          bars
        };
      }

      const known=inspectRow({
        provider:'claude',status:'ok',observed_at:NOW,
        windows:[
          {id:'five_hour',label:'5h',remaining_percent:70,resets_at:NOW+123*60},
          {id:'weekly',label:'Weekly',remaining_percent:40,resets_at:NOW+302400},
          {id:'fable',label:'Fable',remaining_percent:20,resets_at:NOW+302400}
        ]
      });
      const unknown=inspectRow({
        provider:'claude',status:'ok',observed_at:NOW,
        windows:[
          {id:'five_hour',label:'5h',remaining_percent:10},
          {id:'weekly',label:'Weekly',remaining_percent:40}
        ]
      });
      console.log(JSON.stringify({
        spans,clamped,realSpan,fallbackWeekly,fallbackFable,fallbackMonthly,
        noReset,expired,prev,tiers,negZeroSummary,known,unknown
      }));
    """)
    assert result['spans'] == {
        'real': 14400, 'fiveH': 18000, 'sevenD': 604800,
        'weekly': 604800, 'fable': 604800, 'monthly': 2592000, 'unknown': None,
    }
    assert result['clamped']['pacePct'] == 100
    assert result['realSpan'] == {'pacePct': 50, 'delta': 20, 'tier': 'ok'}
    assert round(result['fallbackWeekly']['pacePct'], 2) == 51.19
    assert result['fallbackWeekly']['tier'] == 'ok'
    assert round(result['fallbackFable']['pacePct'], 2) == 51.19
    assert round(result['fallbackMonthly']['pacePct'], 2) == 77.36
    assert result['fallbackMonthly']['tier'] == 'warn'
    assert result['noReset'] is None and result['expired'] is None and result['prev'] is None
    assert result['tiers'] == ['ok', 'warn', 'warn', 'low', 'ok', 'low']
    assert result['negZeroSummary'] == '+0% vs pace'

    known = result['known']
    # Binding window is Fable (20% left vs 50% pace => -30% => tier-low).
    assert 'tier-low' in known['secClasses']
    assert '-30% vs pace' in known['dialTitle']
    assert 'class="up-dial-mark"' in known['dialHtml']
    assert 'translate(27.00 -1.20) rotate(360.00)' not in known['dialHtml']  # 50% is bottom (6 o'clock): (-1.20, 27.00)
    assert 'translate(-1.20 27.00) rotate(270.00)' in known['dialHtml']
    assert 'rgb(var(--theme-ink-rgb) / .5)' in known['dialHtml']
    assert [b['markStyle'] for b in known['bars']] == ['calc(41% - 3px)', 'calc(50% - 3px)', 'calc(50% - 3px)']
    assert all('width="6" height="4"' in b['markSvg'] and 'rgb(var(--theme-ink-rgb) / .5)' in b['markSvg']
               for b in known['bars'])
    assert 'tier-ok' in known['bars'][0]['cls'] and 'up-pace-over' not in known['bars'][0]['cls']
    assert 'tier-warn' in known['bars'][1]['cls'] and 'up-pace-over' not in known['bars'][1]['cls']
    assert 'tier-low' in known['bars'][2]['cls'] and 'up-pace-over' not in known['bars'][2]['cls']
    assert '+29% vs pace' in known['bars'][0]['title']
    assert '-10% vs pace' in known['bars'][1]['title']
    assert '-30% vs pace' in known['bars'][2]['title']

    unknown = result['unknown']
    # Unknown reset time: no carets, no pace summary, existing static tiers preserved (10% => tier-low, 40% => tier-warn).
    assert 'tier-low' in unknown['secClasses']
    assert 'vs pace' not in unknown['dialTitle']
    assert 'up-dial-mark' not in unknown['dialHtml']
    assert all(b['markStyle'] is None for b in unknown['bars'])
    assert all('up-pace-over' not in b['cls'] and 'vs pace' not in b['title'] for b in unknown['bars'])
    assert 'tier-low' in unknown['bars'][0]['cls'] and 'tier-warn' in unknown['bars'][1]['cls']


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_usage_pace_carets_and_three_tier_colors_in_browser(tour_browser, theme):
    _, evaluate = tour_browser
    now = 1792370000
    evaluate(f"Date.now=()=>{now * 1000};OrreryColorTheme.setPreference({json.dumps(theme)})")
    # Build providers where the quota tier and pace tier can disagree, plus a missing reset:
    # - claude: 5h at 62% with 9000s/18000s (pace 50%, delta +12% => ok); 7d at 40% with 302400s/604800s (pace 50%, delta -10% => warn)
    #   binding = 7d (40% => amber in every reading)
    # - codex: 5h at 32% with 9000s/18000s (pace 50%, delta -18% => low pace), but quota is amber
    # - opencode-go: Monthly without window_seconds, unknown reset time at 10% (keeps static tier-low, no carets)
    data = {
        'ts': now,
        'providers': [
            {
                'provider': 'claude', 'status': 'ok', 'observed_at': now,
                'windows': [
                    {'id': 'five_hour', 'label': '5h', 'remaining_percent': 62,
                     'window_seconds': 18000, 'resets_at': now + 9000, 'extra': False, 'limit': ''},
                    {'id': 'weekly', 'label': 'Weekly', 'remaining_percent': 40,
                     'window_seconds': 604800, 'resets_at': now + 302400, 'extra': False, 'limit': ''},
                ],
            },
            {
                'provider': 'codex', 'status': 'ok', 'observed_at': now,
                'windows': [
                    {'id': 'five_hour', 'label': '5h', 'remaining_percent': 32,
                     'window_seconds': 18000, 'resets_at': now + 9000, 'extra': False, 'limit': ''},
                ],
            },
            {
                'provider': 'opencode-go', 'status': 'ok', 'observed_at': now,
                'windows': [
                    {'id': 'monthly', 'label': 'Monthly', 'remaining_percent': 10,
                     'window_seconds': None, 'resets_at': None, 'extra': False, 'limit': ''},
                ],
            },
        ],
    }
    usage_dom(evaluate, data)
    got = evaluate("""(()=>{
      const pop=document.getElementById('usagePopover');pop.showPopover();
      const cs=e=>getComputedStyle(e);
      const box=e=>{if(!e)return null;const r=e.getBoundingClientRect();
        return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width,height:r.height};};
      const ink=cs(pop).color;
      const provs=[...document.querySelectorAll('#usageDials .up-prov')].map((p,i)=>({
        name:p.querySelector('.up-name').textContent,
        headerStroke:cs(document.querySelector('#usageBtn [data-provider="'+['claude','codex','opencode-go'][i]+'"] .up-meter-fill')).stroke,
        headerColor:cs(document.querySelector('#usageBtn [data-provider="'+['claude','codex','opencode-go'][i]+'"] b')).color,
        tier:[...p.classList].find(c=>c.startsWith('tier-')),
        dialTitle:p.querySelector('.up-dial').title,
        ringOverflow:cs(p.querySelector('.up-ring')).overflow,
        arcStroke:cs(p.querySelector('.up-arc')).stroke,
        numColor:cs(p.querySelector('.up-num')).color,
        dialCaret:!!p.querySelector('.up-dial-mark'),
        dialCaretTransform:p.querySelector('.up-dial-mark')?.getAttribute('transform')||null,
        dialCaretBox:box(p.querySelector('.up-dial-mark')),
        ringBox:box(p.querySelector('.up-ring')),
        bars:[...p.querySelectorAll('.up-bar')].map(b=>({
          tier:[...b.classList].find(c=>c.startsWith('tier-')),
          title:b.title,
          meterHeight:b.querySelector('.up-bar-meter').getBoundingClientRect().height,
          meterOverflow:cs(b.querySelector('.up-bar-meter')).overflow,
          fillBg:cs(b.querySelector('.up-bar-meter b')).backgroundColor,
          pctColor:cs(b.querySelector('.up-bar-pct')).color,
          caret:!!b.querySelector('.up-bar-mark'),
          caretBox:box(b.querySelector('.up-bar-mark svg')),
          meterBox:box(b.querySelector('.up-bar-meter'))
        }))
      }));
      const visibleText=document.getElementById('usageDials').textContent;
      pop.hidePopover();
      return {
        ink,
        provs,
        visibleText
      };
    })()""")

    provs = got['provs']
    claude, codex, opencode = provs
    # Visible DOM text never displays the pace delta or "vs pace".
    assert 'vs pace' not in got['visibleText']
    assert '+12' not in got['visibleText'] and '-10' not in got['visibleText'] and '-18' not in got['visibleText']

    # Claude: 5h (+12% ok), Weekly (-10% warn, binding).
    assert claude['tier'] == 'tier-warn'
    assert '-10% vs pace' in claude['dialTitle']
    assert claude['ringOverflow'] == 'visible'
    assert claude['dialCaret'] is True
    assert claude['dialCaretBox']['bottom'] > claude['ringBox']['bottom']
    assert claude['bars'][0]['tier'] == 'tier-ok' and '+12% vs pace' in claude['bars'][0]['title']
    assert claude['bars'][1]['tier'] == 'tier-warn' and '-10% vs pace' in claude['bars'][1]['title']

    # Codex: 5h (32% left = warn), despite pace being low.
    assert codex['tier'] == 'tier-warn'
    assert '-18% vs pace' in codex['dialTitle']
    assert codex['dialCaret'] is True
    assert codex['bars'][0]['tier'] == 'tier-warn' and '-18% vs pace' in codex['bars'][0]['title']

    # OpenCode Go: unknown reset time => no carets, no pace title, existing static tier-low preserved.
    assert opencode['tier'] == 'tier-low'
    assert 'vs pace' not in opencode['dialTitle']
    assert opencode['dialCaret'] is False
    assert opencode['bars'][0]['caret'] is False
    assert 'vs pace' not in opencode['bars'][0]['title']

    # Bar height stays 3px, meter isn't clipping caret, and caret sits 2px above the 6x4 bar center.
    for prov in (claude, codex):
        for bar in prov['bars']:
            assert bar['meterHeight'] == 3
            assert bar['meterOverflow'] != 'hidden'
            assert bar['caret'] is True
            assert round(bar['caretBox']['width']) == 6
            assert round(bar['caretBox']['height']) == 4
            assert abs((bar['meterBox']['top'] - bar['caretBox']['bottom']) - 2) <= 0.5

    # Header and gauges share the quota color. Detail numbers use the text color.
    ok_fill = claude['bars'][0]['fillBg']
    warn_fill = claude['bars'][1]['fillBg']
    low_fill = opencode['bars'][0]['fillBg']
    assert len({ok_fill, warn_fill, low_fill}) == 3
    assert codex['bars'][0]['fillBg'] == warn_fill
    for prov, binding in ((claude, 1), (codex, 0), (opencode, 0)):
        assert (prov['headerStroke'] == prov['headerColor'] == prov['arcStroke']
                == prov['bars'][binding]['fillBg'])
        assert all(b['pctColor'] == prov['numColor'] == got['ink'] for b in prov['bars'])


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_remaining_color_boundaries_and_stale_readings_match_header(tour_browser, theme):
    _, evaluate = tour_browser
    evaluate(f"OrreryColorTheme.setPreference({json.dumps(theme)})")
    got = evaluate("""(()=>{
      const cs=e=>getComputedStyle(e);
      const probe=document.createElement('span');document.body.appendChild(probe);
      const color=name=>{probe.style.color=name;return cs(probe).color;};
      const expected=['var(--theme-status-alert,#d2685e)','var(--amber)','var(--ln-local)','var(--ink-dim)'].map(color);
      const ink=color('var(--ink)');
      probe.remove();
      const states=[[0,0],[20,0],[21,1],[50,1],[51,2],[100,2],[10,3,'previous'],[80,3,'stale'],[null,3,'unknown']];
      return states.map(([pct,tier,kind])=>{
        const window={id:'five_hour',label:'5h',remaining_percent:pct,
          value_status:kind==='previous'?'previous':kind==='unknown'?'unknown':'current'};
        usageData={providers:[{provider:'claude',status:kind==='stale'?'stale':'ok',windows:[window]}]};
        renderUsagePill();renderUsagePopover();
        const slot=document.querySelector('#usageBtn [data-provider="claude"]');
        const dial=document.querySelector('#usageDials .up-dial');
        const bar=document.querySelector('#usageDials .up-bar');
        const colors=[cs(slot.querySelector('b')).color];
        const digits=cs(bar.querySelector('.up-bar-pct')).color===ink &&
          cs(dial.querySelector('.up-num')).color===(pct===null?expected[3]:ink);
        if(pct!==null)colors.push(cs(slot.querySelector('.up-meter-fill')).stroke,
          cs(dial.querySelector('.up-arc')).stroke,cs(bar.querySelector('.up-bar-meter b')).backgroundColor);
        return {pct,kind:kind||'current',matches:digits&&colors.every(c=>c===expected[tier])};
      });
    })()""")
    assert all(row['matches'] for row in got), got
