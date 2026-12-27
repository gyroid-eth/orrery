"""Providers Telemetry reports reach the cockpit without a second probe.

A provider Telemetry stops reporting is absent from the response, so the
cockpit draws no row for it.
"""
import json

import pytest

from test_cockpit_tour import tour_browser
from test_deepseek_usage import QUOTAS, Dashboard, balance_entry, get_usage, request_for, usage_dom

EXTRA_WINDOWS = {
    "provider": "opencode-go", "status": "ok", "observed_at": 1792370000,
    "buckets": [
        {"id": "models-5h", "label": "opencode-go · 5h", "remaining_percent": 100,
         "window_seconds": 18000, "resets_at": 1792388000},
        {"id": "models-weekly", "label": "opencode-go · 7d", "remaining_percent": 82.2,
         "window_seconds": 604800, "resets_at": 1792832964},
        {"id": "other-weekly", "label": "Other models · 7d", "remaining_percent": 100,
         "window_seconds": 604800, "resets_at": 1793296417},
        {"id": "named-weekly", "label": "Named model · 7d", "remaining_percent": 69.9,
         "window_seconds": 604800, "resets_at": 1792954509},
    ],
}


@pytest.mark.parametrize('provider', ['codex', 'codex:研究'])
@pytest.mark.parametrize('reason', ['login_changed', 'refresh_in_progress', 'no_rate_limit_windows'])
def test_codex_login_change_clears_even_the_outage_fallback(provider, reason):
    row = dict(QUOTAS[1], provider=provider, account_name='研究')
    dashboard = Dashboard(dict(providers=[row]))
    request = request_for(dashboard)
    assert get_usage(request)[-1]['windows']
    request.query = {'refresh': '1'}
    dashboard.payload = None
    old = get_usage(request)[-1]
    assert old['status'] == 'stale' and old['windows']
    dashboard.payload = dict(providers=[dict(row, status='unavailable', reason=reason, buckets=[])])
    cleared = get_usage(request)[-1]
    assert cleared['status'] == 'unavailable' and not cleared['windows']
    dashboard.payload = None
    assert not get_usage(request)[-1]['windows']


def test_codex_homes_do_not_borrow_other_logins_or_extra_windows(tour_browser):
    _, evaluate = tour_browser
    primary = dict(QUOTAS[1], account_name='仕事')
    label = '研究 "A"'
    extra = dict(primary, provider='codex:'+label, account_name=label, buckets=[
        dict(id='main', label='Codex · 5h', remaining_percent=74),
        dict(id='spark', label='Spark · 5h', remaining_percent=1)])
    dashboard = Dashboard(dict(providers=[primary, extra]))
    request = request_for(dashboard)
    providers = get_usage(request)
    assert [p.get('account_name') for p in providers] == [None, '仕事', label]
    assert [w['extra'] for w in providers[-1]['windows']] == [False, True]
    usage_dom(evaluate, dict(providers=providers))
    assert evaluate("""(()=>{
      renderUsageSettings();
      const slots=[...document.querySelectorAll('#usageBtn .up-p')].slice(1);
      const names=[...document.querySelectorAll('#usageDials .up-name')].slice(1).map(e=>e.textContent);
      [...document.querySelectorAll('#usageProviderRows input')].at(-1).click();
      return [names,slots.map(s=>[s.querySelector('b').textContent,s.hidden])];
    })()""") == [['Codex · 仕事', 'Codex · '+label], [['47%', False], ['74%', True]]]
    request.query = {'refresh':'1'}
    dashboard.payload = dict(providers=[dict(primary, account_name='別', status='unavailable',
                                            buckets=[], reason='provider_read_failed')])
    providers = get_usage(request)
    assert len(providers) == 2 and not providers[-1]['windows']
    usage_dom(evaluate, dict(providers=providers))
    assert evaluate("document.querySelectorAll('#usageBtn .up-p').length") == 2


def test_refresh_only_replaces_the_updating_account(tour_browser):
    _, evaluate = tour_browser
    row = dict(QUOTAS[1], provider='codex:研究', account_name='研究')
    dashboard = Dashboard(dict(providers=QUOTAS+[row]))
    request = request_for(dashboard)
    usage_dom(evaluate, dict(providers=get_usage(request)))
    dashboard.payload = dict(providers=QUOTAS+[dict(row, status='unavailable', reason='refresh_in_progress', buckets=[])])
    request.query = {'refresh':'1'}
    usage_dom(evaluate, dict(providers=get_usage(request)))
    assert evaluate("[...document.querySelectorAll('#usageBtn .up-p b')].map(b=>b.textContent)") == ['64%', '47%', 'Updating']
    assert evaluate("document.querySelector('#usageDials .up-missing .up-empty').textContent.startsWith('Updating')")


def test_a_reported_provider_is_forwarded_only_while_telemetry_reports_it(monkeypatch):
    import orrery_backend as ob

    monkeypatch.setattr(ob.time, "time", lambda: EXTRA_WINDOWS["observed_at"])
    dashboard = Dashboard({"providers": QUOTAS + [EXTRA_WINDOWS]})
    request = request_for(dashboard)
    providers = get_usage(request)
    assert [p["provider"] for p in providers] == ["claude", "codex", "opencode-go"]
    assert [w["limit"] for w in providers[-1]["windows"]] == [
        "", "", "Other models", "Named model"
    ]
    assert [w["extra"] for w in providers[-1]["windows"]] == [False, False, True, True]
    assert get_usage(request) == providers
    assert len(dashboard.urls) == 1

    dashboard.payload = {"providers": QUOTAS}
    request.query = {"refresh": "1"}
    assert [p["provider"] for p in get_usage(request)] == ["claude", "codex"]


def test_a_reported_provider_keeps_last_windows_as_stale_when_dashboard_fails(monkeypatch):
    import orrery_backend as ob

    monkeypatch.setattr(ob.time, "time", lambda: EXTRA_WINDOWS["observed_at"])
    dashboard = Dashboard({"providers": QUOTAS + [EXTRA_WINDOWS]})
    request = request_for(dashboard)
    good = get_usage(request)[-1]
    dashboard.payload = None
    request.query = {"refresh": "1"}
    failed = get_usage(request)[-1]
    assert failed["provider"] == "opencode-go"
    assert failed["status"] == "stale"
    assert failed["reason"] == "telemetry_unavailable"
    assert failed["windows"] == good["windows"]
    assert failed["observed_at"] == good["observed_at"]
    assert len(dashboard.urls) == 2
    assert all(url.endswith("/api/quotas") for url in dashboard.urls)


def test_usage_response_preserves_per_window_freshness_through_cache_and_reset(monkeypatch):
    import orrery_backend as ob

    clock = [250]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    current = dict(id="five_hour", label="5h", remaining_percent=86, value_status="current",
                   observed_at=200, resets_at=300)
    previous = dict(id="model-fable", label="Fable", remaining_percent=60, value_status="previous",
                    observed_at=100)
    unknown = dict(id="model-opus", label="Opus", value_status="unknown", observed_at=80)
    legacy = dict(id="weekly", label="7d", remaining_percent=90)
    claude = dict(provider="claude", status="ok", observed_at=200, buckets=[current, previous, unknown, legacy])
    dashboard = Dashboard({"providers": [claude, QUOTAS[1]]})
    request = request_for(dashboard)

    good = get_usage(request)[0]
    assert good["status"] == "ok" and good["observed_at"] == 200
    assert [(w.get("value_status"), w.get("observed_at"), w["remaining_percent"]) for w in good["windows"]] == [
        ("current", 200, 86), ("previous", 100, 60), ("unknown", 80, None), (None, None, 90),
    ]
    assert get_usage(request)[0] == good

    request.query = {"refresh": "1"}
    dashboard.payload = None
    offline = get_usage(request)[0]
    assert offline["status"] == "stale" and offline["windows"] == good["windows"]

    # The retained reading expired at reset without another provider observation.
    expired = dict(current, value_status="unknown")
    del expired["remaining_percent"]
    clock[0] = 301
    dashboard.payload = {"providers": [dict(claude, status="stale", buckets=[expired, previous, unknown]), QUOTAS[1]]}
    after_reset = get_usage(request)[0]
    assert after_reset["observed_at"] == 200 and after_reset["status"] == "stale"
    assert [(w["id"], w["value_status"], w["remaining_percent"]) for w in after_reset["windows"]] == [
        ("five_hour", "unknown", None), ("model-fable", "previous", 60), ("model-opus", "unknown", None),
    ]
    dashboard.payload = None
    assert get_usage(request)[0]["windows"] == after_reset["windows"]


@pytest.mark.parametrize("after_reset", ["unknown", "outdated", "offline", "pending", "pending_older"])
def test_normal_usage_request_rechecks_a_warm_cache_after_reset(monkeypatch, after_reset):
    import orrery_backend as ob

    clock = [199]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    current = dict(id="five_hour", label="5h", remaining_percent=86, value_status="current",
                   observed_at=190, resets_at=200)
    weekly = dict(current, id="weekly", label="7d", remaining_percent=63, resets_at=300)
    claude = dict(provider="claude", status="ok", observed_at=190, buckets=[current, weekly])
    dashboard = Dashboard({"providers": [claude, QUOTAS[1]]})
    request = request_for(dashboard)

    before = get_usage(request)[0]
    assert before["windows"][0]["remaining_percent"] == 86
    assert get_usage(request)[0] == before and len(dashboard.urls) == 1

    clock[0] = 201
    if after_reset == "unknown":
        dashboard.payload = {"providers": [
            dict(claude, buckets=[dict(current, remaining_percent=None, value_status="unknown"), weekly]),
            QUOTAS[1],
        ]}
    elif after_reset == "offline":
        dashboard.payload = None
    elif after_reset in ("pending", "pending_older"):
        dashboard.payload = {"providers": [dict(claude, status="stale", reason="window_reset_pending",
            observed_at=189 if after_reset == "pending_older" else 190), QUOTAS[1]]}

    updated = get_usage(request)[0]
    assert len(dashboard.urls) == 2
    assert updated["observed_at"] == 190 and updated["windows"][1] == before["windows"][1]
    if after_reset == "offline":
        assert updated["status"] == "stale" and updated["windows"][0] == before["windows"][0]
    else:
        assert updated["windows"][0] == dict(before["windows"][0], value_status="unknown", remaining_percent=None)
    if after_reset.startswith("pending"):
        assert updated["status"] == "stale" and updated["reason"] == "window_reset_pending"
    assert get_usage(request)[0] == updated and len(dashboard.urls) == 2


def test_a_normal_poll_rechecks_an_outage_fallback_at_its_reset(monkeypatch):
    import orrery_backend as ob

    clock = [198]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    current = dict(id="five_hour", label="5h", remaining_percent=86, value_status="current",
                   observed_at=190, resets_at=200)
    weekly = dict(current, id="weekly", label="7d", remaining_percent=63, resets_at=300)
    claude = dict(provider="claude", status="ok", observed_at=190, buckets=[current, weekly])
    dashboard = Dashboard({"providers": [claude, QUOTAS[1]]})
    request = request_for(dashboard)
    before = get_usage(request)[0]

    clock[0] = 199
    request.query = {"refresh": "1"}
    dashboard.payload = None
    offline = get_usage(request)[0]
    assert offline["status"] == "stale" and offline["reason"] == "telemetry_unavailable"
    assert offline["windows"] == before["windows"]
    request.query = {}
    assert get_usage(request)[0] == offline and len(dashboard.urls) == 2

    clock[0] = 200
    reset = dict(current, remaining_percent=100, observed_at=200, resets_at=400)
    dashboard.payload = {"providers": [dict(claude, observed_at=200, buckets=[reset, weekly]), QUOTAS[1]]}
    recovered = get_usage(request)[0]
    assert recovered["status"] == "ok" and recovered["observed_at"] == 200
    assert recovered["windows"][0] == dict(before["windows"][0], observed_at=200, resets_at=400, remaining_percent=100)
    assert recovered["windows"][1] == before["windows"][1]
    assert get_usage(request)[0] == recovered and len(dashboard.urls) == 3


@pytest.mark.parametrize("status", ["stale", "ok"])
@pytest.mark.parametrize("offline_at_reset", [False, True], ids=["online", "offline"])
def test_previous_window_is_rechecked_at_reset_within_ttl(monkeypatch, status, offline_at_reset):
    import orrery_backend as ob

    clock = [199]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    previous = dict(id="five_hour", label="5h", remaining_percent=86, value_status="previous",
                    observed_at=190, resets_at=200)
    weekly = dict(id="weekly", label="7d", remaining_percent=63, value_status="current",
                  observed_at=190, resets_at=400)
    other_windows = [weekly] if status == "ok" else []
    claude = dict(provider="claude", status=status, observed_at=190, buckets=[previous, *other_windows])
    dashboard = Dashboard({"providers": [claude, QUOTAS[1]]})
    request = request_for(dashboard)
    before = get_usage(request)[0]
    assert before["status"] == status
    assert before["windows"][0]["value_status"] == "previous"
    assert before["windows"][0]["remaining_percent"] == 86
    assert get_usage(request)[0] == before and len(dashboard.urls) == 1

    unknown = dict(previous, remaining_percent=None, value_status="unknown")
    after_reset = {"providers": [dict(claude, buckets=[unknown, *other_windows]), QUOTAS[1]]}
    clock[0] = 200
    dashboard.payload = None if offline_at_reset else after_reset

    updated = get_usage(request)[0]
    assert len(dashboard.urls) == 2
    assert updated["observed_at"] == before["observed_at"]
    assert updated["windows"][1:] == before["windows"][1:]
    expired = dict(before["windows"][0], value_status="unknown", remaining_percent=None)
    if offline_at_reset:
        assert updated["status"] == "stale" and updated["windows"] == before["windows"]
    else:
        assert updated["status"] == status and updated["windows"][0] == expired

    dashboard.payload = after_reset
    clock[0] = 201
    assert get_usage(request)[0] == updated and len(dashboard.urls) == 2
    clock[0] = 259
    assert get_usage(request)[0] == updated and len(dashboard.urls) == 2
    clock[0] = 260
    recovered = get_usage(request)[0]
    assert len(dashboard.urls) == 3
    assert recovered["status"] == status and recovered["windows"][0] == expired
    assert recovered["windows"][1:] == before["windows"][1:]


@pytest.mark.parametrize("status", ["stale", "ok"])
@pytest.mark.parametrize("delivery", ["in-flight", "upstream-cache"])
def test_expired_previous_window_from_a_successful_read_is_hidden_and_rechecked(
        monkeypatch, status, delivery):
    import orrery_backend as ob

    clock = [199]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    previous = dict(id="five_hour", label="5h", remaining_percent=86, value_status="previous",
                    observed_at=190, resets_at=200)
    weekly = dict(id="weekly", label="7d", remaining_percent=63, value_status="current",
                  observed_at=199, resets_at=400)
    other_windows = [weekly] if status == "ok" else []
    claude = dict(provider="claude", status=status, observed_at=199, checked_at=199,
                  buckets=[previous, *other_windows])
    dashboard = Dashboard({"ts": 199, "providers": [claude, QUOTAS[1]]})
    request = request_for(dashboard)
    if delivery == "in-flight":
        clock[0] = 199.99

        async def receive(**_):
            clock[0] = 200.01
            return dashboard.payload

        with monkeypatch.context() as delayed:
            delayed.setattr(dashboard, "json", receive)
            expired = get_usage(request)[0]
        reads = 1
    else:
        assert get_usage(request)[0]["windows"][0]["remaining_percent"] == 86
        # Telemetry serves its cached snapshot even though it has a new response timestamp.
        clock[0] = 200
        dashboard.payload["ts"] = 200
        expired = get_usage(request)[0]
        reads = 2

    assert len(dashboard.urls) == reads
    assert expired["status"] == status
    first, *rest = expired["windows"]
    assert (first["value_status"], first["remaining_percent"], first["observed_at"]) == ("unknown", None, 190)
    assert [(w["value_status"], w["remaining_percent"]) for w in rest] == (
        [("current", 63)] if status == "ok" else []
    )
    for at in (201, 217, 229):
        clock[0] = at
        assert get_usage(request)[0] == expired and len(dashboard.urls) == reads

    clock[0] = 230
    authoritative = dict(previous, value_status="unknown", remaining_percent=None, observed_at=230)
    dashboard.payload = {"ts": 230, "providers": [
        dict(claude, checked_at=230, observed_at=230, buckets=[authoritative, *other_windows]), QUOTAS[1],
    ]}
    refreshed = get_usage(request)[0]
    assert len(dashboard.urls) == reads + 1
    assert refreshed["windows"][0] == dict(first, observed_at=230)
    assert refreshed["windows"][1:] == rest
    assert get_usage(request)[0] == refreshed and len(dashboard.urls) == reads + 1


def test_transport_error_after_reset_pending_preserves_the_other_window(monkeypatch):
    import orrery_backend as ob

    clock = [200]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    unknown = dict(id="five_hour", label="5h", remaining_percent=None, value_status="unknown",
                   observed_at=190, resets_at=200)
    weekly = dict(id="weekly", label="7d", remaining_percent=63, value_status="current",
                  observed_at=190, resets_at=240)
    pending = dict(provider="claude", status="stale", observed_at=190,
                   reason="window_reset_pending", buckets=[unknown, weekly])
    dashboard = Dashboard({"providers": [pending, QUOTAS[1]]})
    request = request_for(dashboard)
    before = get_usage(request)[0]
    assert before["reason"] == "window_reset_pending"
    assert before["windows"][1]["remaining_percent"] == 63

    clock[0] = 240
    dashboard.payload = None
    fallback = get_usage(request)[0]
    assert len(dashboard.urls) == 2
    assert fallback["status"] == "stale" and fallback["reason"] == "telemetry_unavailable"
    assert fallback["windows"] == before["windows"]
    clock[0] = 241
    assert get_usage(request)[0] == fallback and len(dashboard.urls) == 2


@pytest.mark.parametrize("provider", ["claude", "codex", "opencode-go"])
@pytest.mark.parametrize("recovery", ["refresh", "ttl"])
def test_failed_refresh_stays_stale_until_a_successful_read(monkeypatch, provider, recovery):
    import orrery_backend as ob

    clock = [1000.0]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    entries = QUOTAS + [EXTRA_WINDOWS]
    dashboard = Dashboard({"providers": entries})
    request = request_for(dashboard)

    def read_provider():
        return next(p for p in get_usage(request) if p["provider"] == provider)

    good = read_provider()
    assert good["status"] == "ok"
    assert read_provider() == good
    assert len(dashboard.urls) == 1

    clock[0] += 1  # force a read while the successful cache is still within TTL
    dashboard.payload = None
    request.query = {"refresh": "1"}
    failed = read_provider()
    assert failed["status"] == "stale"
    assert failed["reason"] == "telemetry_unavailable"
    assert failed["windows"] == good["windows"]
    assert failed["observed_at"] == good["observed_at"]
    assert len(dashboard.urls) == 2

    request.query = {}
    assert read_provider() == failed
    assert len(dashboard.urls) == 2

    dashboard.payload = {"providers": [
        {**entry, "observed_at": entry["observed_at"] + 10,
         "buckets": [{**bucket, "remaining_percent": 23} for bucket in entry["buckets"]]}
        for entry in entries
    ]}
    if recovery == "refresh":
        request.query = {"refresh": "1"}
    else:
        clock[0] += 60  # a normal request retries at the cache TTL boundary
    recovered = read_provider()
    assert recovered["status"] == "ok"
    assert recovered["reason"] == ""
    assert recovered["observed_at"] == good["observed_at"] + 10
    assert all(w["remaining_percent"] == 23 for w in recovered["windows"])
    assert len(dashboard.urls) == 3
    request.query = {}
    assert read_provider() == recovered
    assert len(dashboard.urls) == 3


@pytest.mark.parametrize("payload, reason", [
    (None, "telemetry_unavailable"),
    ({"providers": []}, "provider_not_reported"),
])
def test_cold_failure_retries_on_the_next_normal_request(monkeypatch, payload, reason):
    import orrery_backend as ob

    clock = [1000.0]
    monkeypatch.setattr(ob.time, "time", lambda: clock[0])
    dashboard = Dashboard(payload)
    request = request_for(dashboard)
    failed = get_usage(request)
    assert [p["provider"] for p in failed] == ["claude", "codex"]
    assert all(p["status"] == "unavailable" and p["reason"] == reason for p in failed)
    assert len(dashboard.urls) == 1

    clock[0] += 1  # retry before the TTL when there was no old observation
    dashboard.payload = {"providers": QUOTAS}
    recovered = get_usage(request)
    assert all(p["status"] == "ok" and p["reason"] == "" for p in recovered)
    assert [p["observed_at"] for p in recovered] == [e["observed_at"] for e in QUOTAS]
    assert all(p["windows"] for p in recovered)
    assert len(dashboard.urls) == 2
    assert get_usage(request) == recovered
    assert len(dashboard.urls) == 2


def test_an_unavailable_reported_provider_does_not_invent_windows():
    entry = {"provider": "opencode-go", "status": "unavailable",
             "reason": "sign_in_required", "buckets": []}
    providers = get_usage(request_for(Dashboard({"providers": QUOTAS + [entry]})))
    assert providers[-1]["provider"] == "opencode-go"
    assert providers[-1]["status"] == "unavailable"
    assert providers[-1]["reason"] == "sign_in_required"
    assert providers[-1]["windows"] == []
    assert providers[-1]["observed_at"] is None


def test_an_unreported_provider_has_no_row(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    providers = [up.provider_from_quota_payload(e).to_json() for e in QUOTAS + [balance_entry()]]
    usage_dom(evaluate, {"providers": providers})
    assert evaluate("""document.querySelector('#usageBtn [data-provider="antigravity"]')===null
      && [...document.querySelectorAll('#usageDials .up-head .up-name')]
        .map(e=>e.textContent).join(',')==='Claude,Codex,DeepSeek'""")


def test_extra_windows_do_not_become_the_binding_dial(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    windows = up.provider_from_quota_payload(EXTRA_WINDOWS).to_json()["windows"]
    expression = """(()=>{
      const windows=WINDOWS;
      const named=windows.find(w=>w.limit==='Named model');
      named.remaining_percent=1;
      const before=JSON.stringify(windows);
      const go=usageBinding({provider:'opencode-go',windows});
      const codex=usageBinding({provider:'codex',windows:[
        {id:'main',remaining_percent:90,extra:false},
        {id:'spark',remaining_percent:1,extra:true}]});
      return {go:go.id,codex:codex.id,unchanged:JSON.stringify(windows)===before};
    })()""".replace('WINDOWS', json.dumps(windows))
    assert evaluate(expression) == {"go": "models-weekly", "codex": "main", "unchanged": True}


def test_a_reported_window_label_is_rendered_as_text(tour_browser):
    import usage_probe as up
    _, evaluate = tour_browser
    name = '<img src=x onerror="window.__usageInjected=true">'
    entry = {"provider": "codex", "status": "ok", "buckets": [
        {"id": "named", "label": name + " · 7d", "remaining_percent": 42}]}
    usage_dom(evaluate, {"providers": [up.provider_from_quota_payload(entry).to_json()]})
    assert evaluate("""(()=>({
      title:document.querySelector('#usageDials .up-dial').title,
      images:[...document.querySelectorAll('#usageDials img')].map(e=>e.getAttribute('src')),
      executed:window.__usageInjected===true
    }))()""") == {"title": name + " · 7d: 42% left", "images": ["cockpit-assets/openai.svg"],
                   "executed": False}


def test_quota_read_does_not_inherit_the_short_shared_dashboard_timeout(monkeypatch):
    """A slow quota refresh must not discard successful providers on a cold read."""
    import asyncio
    import time
    from aiohttp import ClientSession, ClientTimeout, web
    import orrery_backend as ob

    async def scenario():
        calls = 0

        async def quotas(_request):
            nonlocal calls
            calls += 1
            # Longer than the shared session timeout but within quota budget.
            await asyncio.sleep(0.15)
            now = int(time.time())
            return web.json_response({"providers": [
                dict(entry, observed_at=now) for entry in QUOTAS
            ]})

        async def ordinary(_request):
            await asyncio.sleep(0.15)
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_get("/api/quotas", quotas)
        app.router.add_get("/api/ordinary", ordinary)
        runner = web.AppRunner(app)
        await runner.setup()
        try:
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
            monkeypatch.setattr(ob, "DASHBOARD_URL", url)
            async with ClientSession(timeout=ClientTimeout(total=0.05)) as session:
                request = request_for(session)
                payload = json.loads((await ob.serve_usage(request)).body)
                assert [(p["provider"], p["status"]) for p in payload["providers"]] == [
                    ("claude", "ok"), ("codex", "ok"),
                ]
                assert calls == 1
                with pytest.raises(asyncio.TimeoutError):
                    await session.get(url + "/api/ordinary")
                assert session.timeout.total == 0.05
        finally:
            await runner.cleanup()

    assert ob.QUOTA_REQUEST_TIMEOUT_SECONDS >= 20
    asyncio.run(scenario())
