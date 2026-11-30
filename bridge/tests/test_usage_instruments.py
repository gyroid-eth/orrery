"""The usage popover as instruments: one row per provider, the closest window on the dial.

The header strip keeps its own contract (see test_antigravity_usage and
test_deepseek_usage); this file only pins the open ledger: which window owns the
dial, what a provider without a reading looks like, how a balance is drawn, and
how the arc moves when the numbers change.
"""
import json
import time

import pytest

from test_cockpit_tour import tour_browser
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
      dial:s.querySelector('.up-num').textContent,
      arc:s.querySelector('.up-arc')&&s.querySelector('.up-arc').style.getPropertyValue('--arc'),
      bind:s.querySelector('.up-bind')&&s.querySelector('.up-bind').textContent,
      when:s.querySelector('.up-when')&&s.querySelector('.up-when').textContent,
      bars:[...s.querySelectorAll('.up-bar-name')].map(e=>e.textContent),
      pcts:[...s.querySelectorAll('.up-bar-pct')].map(e=>e.textContent),
      notes:[...s.querySelectorAll('.up-empty')].map(e=>e.textContent),
      missing:s.classList.contains('up-missing'),
      tier:[...s.classList].find(c=>c.startsWith('tier-')),
      label:s.getAttribute('aria-label')
    }))""")


def test_the_closest_window_owns_the_dial_and_the_rest_keep_a_bar(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    got = rows(evaluate)
    assert [r['name'] for r in got] == ['Claude', 'Codex']
    assert (got[0]['name'], got[0]['dial'], got[0]['arc'], got[0]['bind']) == ('Claude', '12%', '12', '5h')
    assert (got[0]['bars'], got[0]['pcts']) == (['Weekly'], ['63%'])
    assert got[0]['missing'] is False and got[0]['tier'] == 'tier-low'
    assert got[0]['when'].startswith('in ')
    # Codex: the weekly window is closer than the five-hour one, so it leads.
    assert got[1]['dial'] == '41%' and got[1]['bind'] == 'Weekly'
    assert got[1]['bars'] == ['5h', 'Spark'] and got[1]['pcts'] == ['88%', '100%']
    assert got[1]['tier'] == 'tier-warn'
    # The row says which window it leads with, and nothing else.
    assert got[0]['label'].startswith('Claude, 5h at 12 percent left, resets in ')
    assert got[1]['label'].startswith('Codex, Weekly at 41 percent left, resets in ')


def test_a_window_nothing_has_drawn_on_says_untouched(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CODEX))
    got = rows(evaluate)
    assert got[0]['bars'] == ['5h', 'Spark']
    assert evaluate("""(()=>{const r=document.querySelectorAll('#usageDials .up-bar')[1];
      return {when:r.querySelector('.up-bar-when').textContent,
              pct:r.querySelector('.up-bar-pct').textContent,
              title:r.title};})()""") == {
        'when': 'untouched', 'pct': '100%',
        'title': 'Spark: untouched, Weekly at 100% left'}


@pytest.mark.parametrize('entry, reason, note', [
    (dict(provider='antigravity', status='unavailable', observed_at=1792370000,
          reason='telemetry_unavailable', buckets=[]),
     'telemetry is not answering', 'telemetry is not answering. Last read at 12:00.'),
    (dict(provider='claude', status='unavailable', reason='sign_in_required', buckets=[]),
     'sign in to Claude Code', 'sign in to Claude Code.'),
])
def test_a_provider_without_a_reading_shows_a_question_and_a_reason(tour_browser, entry, reason, note):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(entry))
    got = rows(evaluate)[0]
    assert got['missing'] is True and got['dial'] == '?' and got['arc'] is None
    assert got['bind'] == 'Not reported' and got['bars'] == []
    assert got['notes'] == [note]
    assert got['label'] == f'{got["name"]}, not reported. {reason}.'
    assert '%' not in evaluate("document.querySelector('#usageDials .up-prov').textContent")


def test_a_balance_uses_a_dollar_dial_and_the_amount(tour_browser):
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
        assert (got['name'], got['dial'], got['bind']) == ('DeepSeek', '$', None)
        assert got['notes'] == [note] and got['bars'] == []
        assert got['label'] == (f'DeepSeek, balance {amount}, account unavailable' if warn
                                else f'DeepSeek, balance {amount}')
        classes = evaluate("""(()=>{const a=document.querySelector('#usageDials .up-amount');
          return [a.textContent,a.classList.contains('up-balance-low'),
                  a.classList.contains('up-balance-warning')];})()""")
        assert classes == [amount, low, warn]


def test_arcs_sweep_on_open_and_move_on_change_unless_motion_is_reduced(tour_browser):
    client, evaluate = tour_browser

    def render(data, opening):
        evaluate("""(()=>{usageClock=()=> '12:00';usageData=DATA;renderUsagePopover(OPENING);})()"""
                 .replace('DATA', json.dumps(data)).replace('OPENING', 'true' if opening else 'false'))

    arc = """(()=>{const a=document.querySelector('#usageDials .up-arc');
      return [a.style.getPropertyValue('--arc'),getComputedStyle(a).transitionDuration];})()"""

    render(payload(CLAUDE), opening=True)
    assert evaluate(arc) == ['0', '0.55s']      # opens empty, with the ring in motion
    time.sleep(.2)
    assert evaluate(arc)[0] == '12'             # and lands on the reading

    moved = dict(CLAUDE, buckets=[{**CLAUDE['buckets'][0], 'remaining_percent': 25},
                                  CLAUDE['buckets'][1]])
    render(payload(moved), opening=False)
    assert evaluate(arc)[0] == '12'             # a poll moves the ring from where it was
    time.sleep(.2)
    assert evaluate(arc)[0] == '25'

    client.call('Emulation.setEmulatedMedia',
                features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    render(payload(CLAUDE), opening=True)
    assert evaluate(arc) == ['12', '0s']        # reduced motion: straight to the reading
    assert evaluate("document.querySelector('#usageDials .up-num').textContent") == '12%'
    client.call('Emulation.setEmulatedMedia', features=[])


def test_the_ledger_uses_no_shouted_labels_and_no_middot_sentences(tour_browser):
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    text = evaluate("""document.getElementById('usageDials').textContent
      + document.getElementById('usageKicker').textContent""")
    assert '·' not in text
    assert '→' not in text
    assert evaluate("""[...document.querySelectorAll('#usageDials .up-name,#usageDials .up-bind,#usageDials .up-when,#usageDials .up-bar-name,#usageDials .up-bar-pct,#usageDials .up-empty,#usageKicker')]
      .every(e=>getComputedStyle(e).textTransform==='none'
        && (getComputedStyle(e).letterSpacing==='normal'
            || parseFloat(getComputedStyle(e).letterSpacing)<=0.6))
      && [...document.querySelectorAll('#usageDials .up-num')].every(e=>getComputedStyle(e).textTransform==='none')""")

def test_small_labels_take_the_body_sans_and_tabular_digits(tour_browser):
    """The sheet reads as prose: only the two big readings keep the serif."""
    _, evaluate = tour_browser
    usage_dom(evaluate, payload(CLAUDE, CODEX))
    got = evaluate("""(()=>{
      const pick=s=>{const e=document.querySelector(s);if(!e)return null;
        const c=getComputedStyle(e);return {family:c.fontFamily,nums:c.fontVariantNumeric};};
      return {bind:pick('#usageDials .up-bind'),when:pick('#usageDials .up-when'),
        barName:pick('#usageDials .up-bar-name'),barWhen:pick('#usageDials .up-bar-when'),
        barPct:pick('#usageDials .up-bar-pct'),kicker:pick('#usageKicker'),
        foot:pick('#usageDials .up-foot'),name:pick('#usageDials .up-name'),
        num:pick('#usageDials .up-num')};
    })()""")
    labels = ('bind', 'when', 'barName', 'barWhen', 'barPct', 'kicker', 'foot')
    for key in labels:
        family = got[key]['family']
        assert 'IBM Plex Sans' in family, (key, family)
        assert 'Mono' not in family, (key, family)
    for key in ('when', 'barWhen', 'barPct', 'kicker', 'foot'):
        assert got[key]['nums'] == 'tabular-nums', (key, got[key]['nums'])
    # The provider name and the dial reading stay in the serif.
    assert 'Fraunces' in got['name']['family'] and 'Fraunces' in got['num']['family']
