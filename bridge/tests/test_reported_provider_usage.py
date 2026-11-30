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


def test_a_reported_provider_is_forwarded_only_while_telemetry_reports_it():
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


def test_a_reported_provider_keeps_last_windows_as_stale_when_dashboard_fails():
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
    }))()""") == {"title": name + " · 7d: 42% left", "images": ["assets/openai.svg"],
                   "executed": False}
