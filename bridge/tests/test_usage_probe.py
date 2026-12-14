"""Parser and cache contracts for the USAGE ledger (bridge/usage_probe.py).

Run from bridge/: ``python -m pytest tests/test_usage_probe.py``.
Fixtures are synthetic; no account values, no credentials.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

import usage_probe as up  # noqa: E402


CLAUDE_BODY = {
    "five_hour": {"utilization": 8.0, "resets_at": "2026-01-01T05:00:00Z"},
    "seven_day": {"utilization": 34.5, "resets_at": "2026-01-04T00:00:00+00:00"},
    "seven_day_opus": {"utilization": None},
    "limits": [
        {"kind": "weekly_scoped", "scope": {"model": {"display_name": "Fable"}},
         "percent": 63, "resets_at": "2026-01-04T00:00:00Z"},
        {"kind": "weekly_scoped", "scope": {"model": {"display_name": "Fable"}}, "percent": 1},
        {"kind": "monthly", "scope": {"model": {"display_name": "Other"}}, "percent": 5},
        {"kind": "weekly_scoped", "scope": {}, "percent": 5},
    ],
}


def test_claude_windows_follow_the_body_and_keep_model_scoped_names():
    snap = up.parse_claude_usage(CLAUDE_BODY, observed_at=100)
    assert snap.status == "ok" and snap.provider == "claude"
    assert [(w.id, w.label, w.remaining_percent, w.extra) for w in snap.windows] == [
        ("five_hour", "5h", 92.0, False),
        ("seven_day", "7d", 65.5, False),
        ("model:fable", "Fable", 37.0, False),
    ]
    assert snap.windows[0].resets_at == 1767243600
    assert snap.windows[2].window_seconds == 7 * 86400


def test_claude_reports_unavailable_instead_of_inventing_windows():
    snap = up.parse_claude_usage({"five_hour": {"utilization": "n/a"}}, observed_at=1)
    assert snap.status == "unavailable" and snap.reason == "no_windows_returned"
    assert snap.windows == ()


def test_claude_clamps_overuse_to_zero_remaining():
    snap = up.parse_claude_usage({"five_hour": {"utilization": 130}}, observed_at=1)
    assert snap.windows[0].remaining_percent == 0.0


CODEX_BODY = {
    "rateLimits": {"limitId": "codex", "limitName": None,
                   "primary": {"usedPercent": 10, "windowDurationMins": 10080, "resetsAt": 1789859084},
                   "secondary": None},
    "rateLimitsByLimitId": {
        "codex_bengalfox": {"limitId": "codex_bengalfox", "limitName": "Spark",
                            "primary": {"usedPercent": 0, "windowDurationMins": 300, "resetsAt": 1789380520},
                            "secondary": {"usedPercent": 25.5, "windowDurationMins": 10080, "resetsAt": True}},
        "broken": {"limitId": "broken", "primary": {"usedPercent": 1, "windowDurationMins": "300"}},
    },
}


def test_codex_labels_come_from_window_duration_and_extras_are_marked():
    snap = up.parse_codex_rate_limits(CODEX_BODY, observed_at=5)
    assert snap.status == "ok"
    assert [(w.id, w.label, w.remaining_percent, w.extra, w.limit, w.resets_at) for w in snap.windows] == [
        ("codex-10080m", "7d", 90.0, False, "", 1789859084),
        ("codex_bengalfox-300m", "5h", 100.0, True, "Spark", 1789380520),
        ("codex_bengalfox-10080m", "7d", 74.5, True, "Spark", None),
    ]


def test_codex_without_any_valid_window_is_unavailable():
    snap = up.parse_codex_rate_limits({"rateLimits": {"primary": {"usedPercent": 3}}}, observed_at=5)
    assert snap.status == "unavailable" and snap.reason == "no_windows_returned"


def test_duration_labels():
    assert [up._duration_label(m) for m in (300, 1440, 10080, 20160, 90)] == ["5h", "1d", "7d", "2w", "90m"]


def test_cache_keeps_the_last_good_snapshot_as_stale_on_failure():
    cache = up.UsageCache(ttl_seconds=60)
    good = up.parse_codex_rate_limits(CODEX_BODY, observed_at=5)
    assert cache.put(good, now=100) is good
    assert cache.get("codex", now=150) is good
    assert cache.get("codex", now=161) is None
    failed = up.ProviderUsage("codex", "unavailable", None, reason="probe_failed")
    kept = cache.put(failed, now=200)
    assert kept.status == "stale" and kept.windows == good.windows
    assert kept.observed_at == 5 and kept.reason == "probe_failed"
    # a failure with nothing to fall back on is reported as-is
    first = up.ProviderUsage("claude", "unavailable", None, reason="sign_in_required")
    assert cache.put(first, now=200) is first


def test_to_json_is_plain_data():
    snap = up.parse_claude_usage(CLAUDE_BODY, observed_at=100).to_json()
    assert snap["provider"] == "claude" and isinstance(snap["windows"], list)
    assert set(snap["windows"][0]) == {"id", "label", "remaining_percent", "window_seconds", "resets_at", "extra", "limit"}


def test_cache_honours_a_back_off_and_keeps_the_stale_snapshot_meanwhile():
    cache = up.UsageCache(ttl_seconds=60)
    good = up.parse_claude_usage(CLAUDE_BODY, observed_at=5)
    cache.put(good, now=100)
    limited = up.ProviderUsage("claude", "unavailable", None, reason="rate_limited", retry_after_seconds=300)
    kept = cache.put(limited, now=200)
    assert kept.status == "stale" and kept.reason == "rate_limited" and kept.windows == good.windows
    # well past the TTL but inside the back-off: still served from cache, no probe
    assert cache.get("claude", now=450) is kept
    assert cache.get("claude", now=501) is None
    # a second failure keeps the stale windows rather than dropping to unavailable
    again = cache.put(up.ProviderUsage("claude", "unavailable", None, reason="probe_failed"), now=502)
    assert again.status == "stale" and again.windows == good.windows


def test_newer_stale_dashboard_observation_replaces_pre_reset_usage():
    cache = up.UsageCache(ttl_seconds=60)
    before = up.ProviderUsage("claude", "stale", 1000, (
        up.UsageWindow("seven_day", "7d", 27.0, 604800, 1100),
    ), reason="account_refresh_scheduled")
    after = up.ProviderUsage("claude", "stale", 1200, (
        up.UsageWindow("seven_day", "7d", 100.0, 604800, 7200),
    ), reason="account_refresh_scheduled")

    cache.put(before, now=1000)
    assert cache.put(after, now=1200) is after
    assert cache.get("claude", now=1201).windows[0].remaining_percent == 100.0
    assert cache.put(before, now=1261).windows == after.windows

    failure = up.ProviderUsage("claude", "unavailable", None, reason="probe_failed")
    retained = cache.put(failure, now=1322)
    assert retained.status == "stale" and retained.windows == after.windows


def test_cache_hides_only_expired_current_values_when_backoff_prevents_a_read():
    cache = up.UsageCache(ttl_seconds=60)
    windows = (
        up.UsageWindow("5h", "5h", 86, 18000, 200, value_status="current", observed_at=190),
        up.UsageWindow("7d", "7d", 63, 604800, 200),
        up.UsageWindow("extra", "Extra", 55, None, 150, value_status="previous", observed_at=140),
        up.UsageWindow("future", "Future", 42, None, 250, value_status="current", observed_at=190),
    )
    snapshot = up.ProviderUsage("claude", "ok", 190, windows, retry_after_seconds=10)
    cache.put(snapshot, now=199)
    assert cache.get("claude", now=199) is snapshot

    expired = cache.get("claude", now=200)
    assert [(w.value_status, w.remaining_percent, w.observed_at) for w in expired.windows[:2]] == [
        ("unknown", None, 190), ("unknown", None, 190),
    ]
    assert expired.windows[2:] == windows[2:]
    assert cache.get("claude", now=209) is None


# --- reading the dashboard instead of the provider endpoints ---------------

def _quota_entry(provider, buckets, **kwargs):
    entry = {"provider": provider, "status": "ok", "observed_at": 1000, "buckets": buckets}
    entry.update(kwargs)
    return entry


def test_quota_buckets_become_windows_with_the_extra_grouping_intact():
    entry = _quota_entry("codex", [
        {"id": "codex", "label": "codex · 7d", "remaining_percent": 54.0,
         "window_seconds": 604800, "resets_at": 9000},
        {"id": "spark-5h", "label": "GPT-5.3-Codex-Spark · 5h", "remaining_percent": 100.0,
         "window_seconds": 18000, "resets_at": 1200},
    ])

    usage = up.provider_from_quota_payload(entry)

    assert usage.status == "ok"
    assert [(w.label, w.extra, w.limit) for w in usage.windows] == [
        ("7d", False, ""),
        ("5h", True, "GPT-5.3-Codex-Spark"),
    ]


def test_a_window_whose_current_value_is_unknown_draws_no_ring():
    """Legacy Telemetry does not label a missing number as an unknown window."""
    entry = _quota_entry("claude", [
        {"id": "five_hour", "label": "5h", "remaining_percent": 95.0,
         "window_seconds": 18000, "resets_at": 1200},
        {"id": "model-fable", "label": "Fable", "window_seconds": 604800, "resets_at": 9000},
    ])

    usage = up.provider_from_quota_payload(entry)

    assert [w.id for w in usage.windows] == ["five_hour"]


def test_quota_windows_preserve_freshness_and_never_invent_unknown_values():
    entry = _quota_entry("claude", [
        dict(id="five_hour", label="5h", remaining_percent=86, value_status="current", observed_at=200),
        dict(id="model-fable", label="Fable", remaining_percent=60, value_status="previous", observed_at=100),
        dict(id="model-opus", label="Opus", value_status="unknown", observed_at=80),
        dict(id="unknown-number", label="Other", remaining_percent=99, value_status="unknown"),
        dict(id="unreadable", label="Unreadable", value_status="current", remaining_percent=float("nan")),
        dict(id="legacy", label="7d", remaining_percent=75),
        dict(id="legacy-dated", label="Dated", remaining_percent=90, observed_at=0),
    ], observed_at=200)

    wire = up.provider_from_quota_payload(entry).to_json()
    assert wire["observed_at"] == 200 and wire["status"] == "ok"
    assert [(w["id"], w.get("value_status"), w.get("observed_at"), w["remaining_percent"])
            for w in wire["windows"]] == [
        ("five_hour", "current", 200, 86), ("model-fable", "previous", 100, 60),
        ("model-opus", "unknown", 80, None), ("unknown-number", "unknown", None, None),
        ("unreadable", "unknown", None, None), ("legacy", None, None, 75),
        ("legacy-dated", None, 0, 90),
    ]
    assert {"value_status", "observed_at"}.isdisjoint(wire["windows"][-2])
    assert "value_status" not in wire["windows"][-1]


def test_a_provider_with_nothing_to_show_keeps_its_reason():
    entry = _quota_entry("claude", [], status="unavailable", reason="sign_in_required")

    usage = up.provider_from_quota_payload(entry)

    assert usage.status == "unavailable"
    assert usage.reason == "sign_in_required"


def test_the_last_observation_survives_the_dashboard_going_away():
    cache = up.UsageCache()
    live = up.ProviderUsage("claude", "ok", 1000, (up.UsageWindow(
        "five_hour", "5h", 95.0, 18000, 1200),))
    cache.put(live, 1000.0)

    kept = cache.last("claude")

    assert kept is not None
    assert kept.status == "stale", "an old number must not read as current"
    assert kept.observed_at == 1000
    assert [w.id for w in kept.windows] == ["five_hour"]
    assert kept.reason == "telemetry_unavailable"


def test_nothing_was_ever_observed_and_nothing_is_invented():
    assert up.UsageCache().last("claude") is None


@pytest.mark.parametrize("reason", [
    "sign_in_required", "account_auth_rejected", "account_identity_changed",
    "credential_changed_unverified", "fallback_credential_changed_unverified",
    "account_usage_disabled", "fallback_account_usage_disabled",
])
@pytest.mark.parametrize("before_status", ["ok", "stale"])
def test_claude_identity_boundary_never_resurrects_cached_windows(reason, before_status):
    cache = up.UsageCache()
    good = up.ProviderUsage("claude", before_status, 100, (
        up.UsageWindow("model-fable", "Fable", 87.0, 604800, 9000),
    ))
    cache.put(good, now=100, telemetry_checked_at=100)
    denied = up.provider_from_quota_payload(_quota_entry(
        "claude", [], status="unavailable", reason=reason, observed_at=200))
    assert cache.put(denied, now=200, telemetry_checked_at=200) == denied
    assert cache.get("claude", now=201) == denied
    assert cache.last("claude") == denied
    failure = up.ProviderUsage("claude", "unavailable", None, reason="telemetry_unavailable")
    assert cache.put(failure, now=300).windows == ()
    recovered = up.parse_claude_usage(CLAUDE_BODY, observed_at=400)
    assert cache.put(recovered, now=400, telemetry_checked_at=400).windows == recovered.windows


def test_claude_unverified_replacement_observation_never_merges_old_windows():
    cache = up.UsageCache()
    old = up.ProviderUsage("claude", "ok", 100, (
        up.UsageWindow("model-fable", "Fable", 87.0, 604800, 9000),
    ))
    new = up.ProviderUsage("claude", "stale", 95, (
        up.UsageWindow("five_hour", "5h", 65.0, 18000, 9000),
    ), reason="fallback_credential_changed_unverified")
    cache.put(old, now=100)
    assert cache.put(new, now=200).windows == new.windows
    assert cache.last("claude").windows == new.windows


@pytest.mark.parametrize("reason", ["sign_in_required", "account_auth_rejected", "account_identity_changed"])
def test_claude_hard_identity_boundary_discards_even_inconsistent_wire_windows(reason):
    entry = _quota_entry("claude", [{"id": "five_hour", "label": "5h", "remaining_percent": 87}],
                         status="unavailable", reason=reason)
    usage = up.provider_from_quota_payload(entry)
    assert usage.status == "unavailable"
    assert usage.windows == ()
    assert usage.reason == reason


def test_claude_probe_distinguishes_missing_from_rejected_credentials(monkeypatch):
    monkeypatch.setattr(up, "claude_access_token", lambda: None)
    assert up.probe_claude(now=100).reason == "sign_in_required"
    monkeypatch.setattr(up, "claude_access_token", lambda: "synthetic-fixture")
    def reject(*args):
        raise up._AuthRequired()
    monkeypatch.setattr(up, "_claude_fetch", reject)
    assert up.probe_claude(now=100).reason == "account_auth_rejected"


def test_malformed_quota_reason_does_not_raise():
    usage = up.provider_from_quota_payload(_quota_entry(
        "claude", [], status="unavailable", reason=["unexpected"]))
    assert usage.status == "unavailable" and usage.windows == ()
