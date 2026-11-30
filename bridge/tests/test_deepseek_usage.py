"""USAGE has no balance row until telemetry explicitly returns one.

All observations are synthetic. These tests never read credentials or contact
providers; the DOM fixture uses the shared CDP browser and a static checkout.
"""
import json
from pathlib import Path

import pytest

from test_cockpit_tour import tour_browser

FIXTURE = Path(__file__).parent / 'fixtures' / 'usage_without_deepseek.json'
QUOTAS = [
    dict(provider='claude', status='ok', observed_at=1792370000,
         buckets=[dict(id='five_hour', label='5h', remaining_percent=64,
                       window_seconds=18000, resets_at=None)]),
    dict(provider='codex', status='ok', observed_at=1792370000,
         buckets=[dict(id='weekly', label='codex · 7d', remaining_percent=47,
                       window_seconds=604800, resets_at=None)]),
]


def usage_dom(evaluate, payload):
    """Render both views and read them once the arc sweep and the counting stop."""
    return evaluate("""(async()=>{
      // Fix local clock formatting, so the byte comparison is portable.
      usageClock=()=> '12:00';
      usageData=PAYLOAD;
      renderUsagePill();renderUsagePopover();
      await new Promise(r=>setTimeout(r,700));
      return {pill:document.getElementById('usageBtn').outerHTML,
        kicker:document.getElementById('usageKicker').textContent,
        body:document.getElementById('usageDials').innerHTML};
    })()""".replace('PAYLOAD', json.dumps(payload)))


def test_absent_balance_preserves_existing_api_and_dom(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    payload = dict(ts=1792370000, providers=[up.provider_from_quota_payload(e).to_json() for e in QUOTAS])
    assert dict(payload=payload, dom=usage_dom(evaluate, payload)) == json.loads(FIXTURE.read_text())


def balance_entry(total='12.3400', available=True, status='ok'):
    return dict(provider='dsh', measurement_kind='balance', status=status,
                observed_at=1792370000, buckets=[],
                balance=dict(currency='USD', total_balance=total, is_available=available)
                if status == 'ok' else None,
                **({} if status == 'ok' else dict(reason='balance_key_unavailable')))


def test_balance_projection_preserves_decimal_text_zero_missing_usd_and_failure():
    import usage_probe as up
    for total, available in [('12.3400', True), ('0.0000', False), (None, True)]:
        wire = up.provider_from_quota_payload(balance_entry(total, available)).to_json()
        assert wire['measurement_kind'] == 'balance'
        assert wire['balance'] == dict(currency='USD', total_balance=total, is_available=available)
        assert wire['status'] == 'ok' and wire['windows'] == []
        assert wire['observed_at'] == 1792370000
    failed = up.provider_from_quota_payload(balance_entry(status='unavailable'))
    assert failed.to_json()['balance'] is None
    assert failed.status == 'unavailable' and failed.reason == 'balance_key_unavailable'


def test_balance_read_failure_never_reuses_a_previous_success_as_current():
    import usage_probe as up
    cache = up.UsageCache()
    good = up.provider_from_quota_payload(balance_entry())
    cache.put(good, 1000)
    absent_dashboard = cache.last('dsh')
    assert absent_dashboard.status == 'stale' and absent_dashboard.balance == good.balance
    assert absent_dashboard.observed_at == good.observed_at
    failed = cache.put(up.provider_from_quota_payload(balance_entry(status='unavailable')), 1001)
    assert failed.status == 'unavailable' and failed.balance is None
    assert cache.last('dsh') == failed


class Dashboard:
    def __init__(self, payload):
        self.payload = payload
        self.urls = []

    def get(self, url):
        import orrery_backend as ob
        self.urls.append(url)
        if self.payload is None:
            raise ob.ClientError('fixture offline')
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    status = 200

    async def json(self, **kwargs):
        return self.payload


def request_for(dashboard):
    from types import SimpleNamespace
    import usage_probe as up
    import orrery_backend as ob
    return SimpleNamespace(app={ob.HTTP_SESSION_KEY: dashboard, ob.USAGE_CACHE_KEY: up.UsageCache(),
                                ob.USAGE_LOCKS_KEY: {}}, query={})


def get_usage(request):
    import asyncio
    import orrery_backend as ob
    return json.loads(asyncio.run(ob.serve_usage(request)).body)['providers']


def test_existing_backend_endpoint_is_unchanged_without_opt_in_and_uses_one_cache():
    dashboard = Dashboard(dict(providers=QUOTAS))
    request = request_for(dashboard)
    before = json.loads(FIXTURE.read_text())['payload']['providers']
    assert get_usage(request) == before
    assert get_usage(request) == before
    assert len(dashboard.urls) == 1 and dashboard.urls[0].endswith('/api/quotas')


def test_go_usage_reaches_the_header_beside_deepseek_balance(tour_browser):
    go = dict(provider='opencode-go', status='ok', observed_at=1792370000, buckets=[
        dict(id='rolling', label='5h', remaining_percent=70),
        dict(id='weekly', label='Weekly', remaining_percent=50),
        dict(id='monthly', label='Monthly', remaining_percent=25),
    ])
    dashboard = Dashboard(dict(providers=QUOTAS + [balance_entry(), go]))
    providers = get_usage(request_for(dashboard))
    assert [provider['provider'] for provider in providers][-2:] == ['opencode-go', 'dsh']
    _, evaluate = tour_browser
    usage_dom(evaluate, dict(ts=1792370000, providers=[p for p in providers if p['provider'] != 'opencode-go']))
    dom = usage_dom(evaluate, dict(ts=1792370000, providers=providers))
    assert evaluate("""(()=>{
      const go=document.querySelector('#usageBtn [data-provider="opencode-go"]');
      return [go.querySelector('b').textContent,go.querySelector('.up-meter')!==null,go.title];
    })()""") == ['25%', True, 'OpenCode Go Monthly: 25% left']
    assert dom['pill'].index('data-provider="opencode-go"') < dom['pill'].index('data-provider="dsh"')
    assert 'OpenCode Go' in dom['body']
    # The closest window owns the dial; the others keep a bar each, in words.
    assert 'Monthly' in dom['body'] and '5h' in dom['body'] and 'Weekly' in dom['body']
    assert 'up-num\">25<i>%</i>' in dom['body']


def test_optional_balance_survives_one_omission_and_disappears_after_confirmed_opt_out(caplog):
    dashboard = Dashboard(dict(providers=QUOTAS + [balance_entry()]))
    request = request_for(dashboard)
    assert get_usage(request)[-1]['balance']['total_balance'] == '12.3400'
    assert get_usage(request)[-1]['provider'] == 'dsh'
    assert len(dashboard.urls) == 1
    dashboard.payload = dict(providers=QUOTAS)
    request.query = dict(refresh='1')
    missing = get_usage(request)[-1]
    assert missing['provider'] == 'dsh' and missing['status'] == 'stale'
    assert missing['reason'] == 'provider_not_reported'
    assert missing['balance']['total_balance'] == '12.3400'
    assert missing['observed_at'] == balance_entry()['observed_at']
    assert 'omitted DeepSeek' in caplog.text
    request.query = {}
    assert get_usage(request)[-1] == missing
    assert len(dashboard.urls) == 2
    request.query = dict(refresh='1')
    assert [p['provider'] for p in get_usage(request)] == ['claude', 'codex']
    request.query = {}
    assert [p['provider'] for p in get_usage(request)] == ['claude', 'codex']
    assert len(dashboard.urls) == 3


@pytest.mark.parametrize('failure, diagnostic', [
    ('read', 'read failed (ClientError)'),
    ('http', 'returned HTTP 503'),
    ('payload', 'returned an invalid provider list'),
])
def test_dashboard_failure_keeps_a_dated_stale_balance_until_recovery(failure, diagnostic, caplog):
    import orrery_backend as ob
    dashboard = Dashboard(dict(providers=QUOTAS + [balance_entry()]))
    request = request_for(dashboard)
    good = get_usage(request)[-1]
    if failure == 'read':
        dashboard.payload = None
    elif failure == 'http':
        dashboard.status = 503
    else:
        dashboard.payload = {'providers': None}
    request.query = dict(refresh='1')
    stale = get_usage(request)[-1]
    assert stale == {**good, 'status': 'stale', 'reason': 'telemetry_unavailable'}
    assert diagnostic in caplog.text
    request.query = {}
    assert get_usage(request)[-1] == stale
    assert len(dashboard.urls) == 2
    dashboard.status = 200
    dashboard.payload = dict(providers=QUOTAS + [{**balance_entry('7.44'), 'observed_at': good['observed_at'] + 60}])
    request.query = dict(refresh='1')
    current = get_usage(request)[-1]
    assert current['status'] == 'ok' and current['balance']['total_balance'] == '7.44'
    assert current['observed_at'] == good['observed_at'] + 60
    assert all(url == ob.DASHBOARD_URL + '/api/quotas' for url in dashboard.urls)


def test_reappearance_resets_single_omission_and_explicit_unavailable_clears_balance():
    dashboard = Dashboard(dict(providers=QUOTAS + [balance_entry()]))
    request = request_for(dashboard)
    request.query = dict(refresh='1')
    assert get_usage(request)[-1]['status'] == 'ok'
    for _ in range(2):
        dashboard.payload = dict(providers=QUOTAS)
        assert get_usage(request)[-1]['status'] == 'stale'
        dashboard.payload = dict(providers=QUOTAS + [balance_entry()])
        assert get_usage(request)[-1]['status'] == 'ok'
    dashboard.payload = dict(providers=QUOTAS + [balance_entry(status='unavailable')])
    failed = get_usage(request)[-1]
    assert failed['status'] == 'unavailable' and failed['balance'] is None
    assert failed['reason'] == 'balance_key_unavailable'
    dashboard.payload = None
    assert get_usage(request)[-1] == failed


def test_balance_dom_uses_currency_not_percentage_and_renders_unknown(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    old = [up.provider_from_quota_payload(e).to_json() for e in QUOTAS]
    for entry, amount, note in [
        (balance_entry(), '$12.34', 'Account available'),
        (balance_entry('0.0000', False), '$0.00', 'Account unavailable'),
        (balance_entry(None), 'No USD balance', 'Account available'),
        (balance_entry(status='unavailable'), '$?', 'Balance unavailable'),
    ]:
        result = usage_dom(evaluate, dict(providers=old + [up.provider_from_quota_payload(entry).to_json()]))
        last = evaluate("""(()=>{const s=document.querySelector('#usageDials .up-prov:last-of-type');return {
          text:s.textContent,dials:s.querySelectorAll('.up-dial').length,
          mark:!!s.querySelector('.up-dial-mark'),ring:!!s.querySelector('.up-ring'),
          slug:s.querySelector('.up-dial-mark img')&&s.querySelector('.up-dial-mark img').src.split('/').pop(),
          warning:!!s.querySelector('.up-balance-warning'),
          pill:document.querySelector('#usageBtn [data-provider="dsh"]').textContent};})()""")
        assert amount in last['text'] and note in last['text']
        # A balance has no denominator, so no ring and no "$" glyph: just the mark.
        assert last['dials'] == 1 and last['mark'] and not last['ring']
        assert last['slug'] == 'deepseek.svg' and '%' not in last['text']
        assert last['warning'] == (entry.get('balance') is not None and not entry['balance']['is_available'])
        assert 'cockpit-assets/deepseek.svg' in result['body']
    # Removing the optional API row also removes the dynamic pill slot.
    assert usage_dom(evaluate, dict(providers=old)) == json.loads(FIXTURE.read_text())['dom']


def test_failed_cockpit_poll_shows_balance_with_original_observation_as_stale(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    providers = [up.provider_from_quota_payload(e).to_json() for e in QUOTAS + [balance_entry()]]
    usage_dom(evaluate, dict(providers=providers))
    after = evaluate("""(async()=>{
      const saved=fetch;fetch=async()=>{throw Error('fixture offline')};
      try{await pollUsage(false);return usageData.providers;}finally{fetch=saved;}
    })()""")
    assert after[:2] == providers[:2]
    assert after[-1] == {**providers[-1], 'status': 'stale', 'reason': 'telemetry_unavailable'}
    result = evaluate("""(()=>{
      renderUsagePopover();
      const row=document.querySelector('#usageDials .up-prov:last-of-type');
      const pill=document.getElementById('usageBtn');
      const slot=pill.querySelector('[data-provider="dsh"]');
      return {text:row.textContent,mark:!!row.querySelector('.up-name.stale'),name:row.ariaLabel,
        asof:[...row.querySelectorAll('.up-asof')].map(e=>e.textContent),
        pill:slot.querySelector('b').textContent,title:slot.title,description:pill.ariaLabel};
    })()""")
    assert '$12.34' in result['text'] and 'as of 12:00' in result['text']
    assert 'Last read at' not in result['text']
    assert result['mark'] and result['name'] == 'DeepSeek, balance $12.34'
    assert result['asof'] == ['as of 12:00']
    assert result['pill'] == '$12'
    assert '$12.34' in result['title'] and 'stale · observed ' in result['title'] and '12:00' in result['title']
    assert 'DeepSeek $12 (stale · observed ' in result['description']


def test_usd_display_truncates_header_to_dollars_and_ledger_to_cents(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    for raw, whole, cents in [('12.349', '12', '12.34'), ('12.3400', '12', '12.34'),
                              ('0.009', '0', '0.00'), ('0.99', '0', '0.99'),
                              ('12', '12', '12.00'), ('1.999', '1', '1.99')]:
        wire = up.provider_from_quota_payload(balance_entry(raw)).to_json()
        usage_dom(evaluate, dict(providers=[wire]))
        result = evaluate("""(()=>({
          header:document.querySelector('#usageBtn [data-provider="dsh"] b').textContent,
          amount:document.querySelector('#usageDials .up-amount').textContent,
          raw:usageData.providers[0].balance.total_balance
        }))()""")
        assert result == dict(header='$'+whole, amount='$'+cents, raw=raw)
        cache = up.UsageCache()
        cache.put(up.provider_from_quota_payload(balance_entry(raw)), 1000)
        assert cache.get('dsh', 1001).balance['total_balance'] == raw


def test_usage_settings_hide_both_views_persist_and_default_new_providers_on(tour_browser):
    import time
    import usage_probe as up
    client, evaluate = tour_browser
    payload = dict(providers=[up.provider_from_quota_payload(e).to_json()
                              for e in QUOTAS + [balance_entry()]])
    usage_dom(evaluate, payload)
    result = evaluate("""(()=>{
      renderUsageSettings();
      const toggle=p=>{
        const cb=document.querySelector('#usageProviderRows input[data-provider="'+p+'"]');
        cb.click();
      };
      toggle('dsh');toggle('claude');
      return {
        hidden:[...document.querySelectorAll('#usageBtn .up-p[hidden]')].map(e=>e.dataset.provider),
        names:[...document.querySelectorAll('#usageDials .up-head .up-name')].map(e=>e.textContent),
        saved:JSON.parse(localStorage.getItem(USAGE_PREF_KEY)),
        switches:[...document.querySelectorAll('#usageProviderRows input')].map(e=>[e.dataset.provider,e.checked])
      };
    })()""")
    assert set(result['hidden']) == {'dsh', 'claude'}
    assert result['names'] == ['Codex']
    assert set(result['saved']) == {'dsh', 'claude'}
    assert result['switches'] == [['claude', False], ['codex', True], ['dsh', False]]

    evaluate('window.__usageReloadMarker=true')
    client.call('Page.reload')
    for _ in range(100):
        if evaluate("!window.__usageReloadMarker && document.readyState==='complete' && typeof renderUsageSettings==='function' && !!window.OrreryTour"):
            break
        time.sleep(.1)
    else:
        raise AssertionError('cockpit did not reload')
    usage_dom(evaluate, payload)
    result = evaluate("""(()=>{
      renderUsageSettings();
      const retained=!document.querySelector('#usageProviderRows input[data-provider="dsh"]').checked;
      usageData.providers.push({provider:'future',status:'unavailable',windows:[],reason:'fixture'});
      renderUsagePill();renderUsagePopover();renderUsageSettings();
      const added=document.querySelector('#usageProviderRows input[data-provider="future"]').checked;
      const hiddenSlot=document.querySelector('#usageBtn [data-provider="dsh"]');
      const hiddenStyle=getComputedStyle(hiddenSlot).display;
      document.querySelector('#usageProviderRows input[data-provider="dsh"]').click();
      return {retained,added,hiddenStyle,shown:!hiddenSlot.hidden,
        body:document.getElementById('usageDials').textContent};
    })()""")
    assert result['retained'] and result['added'] and result['shown']
    assert result['hiddenStyle'] == 'none'
    assert 'DeepSeek' in result['body'] and '$12.34' in result['body']


def test_usage_settings_can_restore_all_hidden_providers(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    usage_dom(evaluate, dict(providers=[up.provider_from_quota_payload(e).to_json()
                                       for e in QUOTAS + [balance_entry()]]))
    result = evaluate("""(()=>{
      renderUsageSettings();
      document.querySelectorAll('#usageProviderRows input').forEach(cb=>cb.click());
      const empty=document.getElementById('usageDials').textContent;
      const hidden=[...document.querySelectorAll('#usageBtn .up-p')].every(e=>getComputedStyle(e).display==='none');
      const stillAvailable=document.querySelectorAll('#usageProviderRows input').length;
      document.querySelector('#usageProviderRows input[data-provider="dsh"]').click();
      return {empty,hidden,stillAvailable,restored:document.getElementById('usageDials').textContent};
    })()""")
    assert result['hidden'] and result['stillAvailable'] == 3
    assert 'All providers are hidden' in result['empty']
    assert 'DeepSeek' in result['restored']


def test_balance_alert_boundary_matches_existing_quota_alert_color(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    for entry, low in [(balance_entry('4.99'), True), (balance_entry('5.00'), False),
                       (balance_entry('4.999999999999999999'), True),
                       (balance_entry(status='unavailable'), False)]:
        wire = up.provider_from_quota_payload(entry).to_json()
        usage_dom(evaluate, dict(providers=[wire]))
        result = evaluate("""(()=>{
          const slot=document.querySelector('#usageBtn [data-provider="dsh"]');
          const amount=document.querySelector('#usageDials .up-balance-low');
          const probe=document.createElement('span');
          probe.style.color='var(--theme-status-alert,#d2685e)';document.body.appendChild(probe);
          const alert=getComputedStyle(probe).color;probe.remove();
          return {low:slot.classList.contains('low'),row:!!amount,
            pillColor:getComputedStyle(slot.querySelector('b')).color,
            rowColor:amount&&getComputedStyle(amount).color,alert};
        })()""")
        assert result['low'] == result['row'] == low
        if low:
            assert result['pillColor'] == result['rowColor'] == result['alert']
