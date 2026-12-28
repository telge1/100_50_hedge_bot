"""Shared HLM dashboard state SSE transport (confirmed authoritative state)."""

from __future__ import annotations

import json
import queue

from research_charts.hlm_dashboard_state_events_v1 import (
    SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1,
    build_confirmed_dashboard_state_payload,
    confirmed_content_fingerprint_from_session,
    publish_confirmed_hlm_dashboard_state,
    publish_confirmed_hlm_dashboard_state_after_persist,
    register_dashboard_state_events_client,
    unregister_dashboard_state_events_client,
)


def test_publish_fan_out_all_clients(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: {
            "ok": True,
            "symbol": "DOGEUSDT",
            "session": {"trade_generation": 46, "state_revision": 100},
        },
    )
    q1 = register_dashboard_state_events_client()
    q2 = register_dashboard_state_events_client()
    try:
        event = publish_confirmed_hlm_dashboard_state(
            "DOGEUSDT",
            "hlm-doge-test-live",
            reason="post_fill_snapshot_confirmed",
            trade_generation=46,
            state_revision=100,
        )
        assert event is not None
        assert event["schema"] == SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1
        raw1 = q1.get_nowait()
        raw2 = q2.get_nowait()
        assert json.loads(raw1)["seq"] == json.loads(raw2)["seq"]
    finally:
        unregister_dashboard_state_events_client(q1)
        unregister_dashboard_state_events_client(q2)


def test_slow_client_drops_without_blocking(monkeypatch):
    seq = {"i": 0}

    def _payload(_sym, _sid):
        seq["i"] += 1
        return {
            "ok": True,
            "symbol": "DOGEUSDT",
            "session": {
                "state_revision": seq["i"],
                "order_map": {f"ll-{seq['i']}": {"chart_kind": "hedge_open_real", "confirmed_trigger_price": str(seq["i"])}},
            },
        }

    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        _payload,
    )
    q = register_dashboard_state_events_client()
    try:
        for _ in range(70):
            publish_confirmed_hlm_dashboard_state(
                "DOGEUSDT",
                "hlm-doge-test-live",
                reason="post_fill_snapshot_confirmed",
            )
        last = None
        while True:
            try:
                last = q.get_nowait()
            except queue.Empty:
                break
        assert last is not None
        ev = json.loads(last)
        assert ev["schema"] == SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1
    finally:
        unregister_dashboard_state_events_client(q)


def test_build_payload_uses_light_state_builder(monkeypatch):
    calls: list[tuple[str, str]] = []

    def _fake_light(sym, sid, *, pending_bind=False):
        calls.append((sym, sid))
        return {
            "ok": True,
            "canonical_projection": {
                "primary_position_idx": 1,
                "primary_entry": {
                    "avg_entry_price": "0.05",
                    "quantity": "500",
                    "resolution": "confirmed",
                },
                "physical_long": {"quantity": "500", "avg_entry_price": "0.05", "resolution": "confirmed"},
            },
        }

    monkeypatch.setattr("research_charts.hlm_live_service_v1._live_real_state_light", _fake_light)
    out = build_confirmed_dashboard_state_payload("dogeusdt", "hlm-x-live")
    assert calls == [("DOGEUSDT", "hlm-x-live")]
    assert out.get("position") is not None
    assert out["position"].get("primary_entry_avg") == "0.05"


def test_unchanged_fingerprint_skips_second_publish(monkeypatch):
    body = {
        "ok": True,
        "symbol": "DOGEUSDT",
        "session": {
            "trade_generation": 9,
            "order_map": {"ho": {"chart_kind": "hedge_open_real", "confirmed_trigger_price": "0.04"}},
        },
    }
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: dict(body),
    )
    q = register_dashboard_state_events_client()
    try:
        first = publish_confirmed_hlm_dashboard_state(
            "DOGEUSDT",
            "hlm-doge-test-live",
            reason="worker_tail_persist",
        )
        assert first is not None
        second = publish_confirmed_hlm_dashboard_state(
            "DOGEUSDT",
            "hlm-doge-test-live",
            reason="worker_tail_persist",
        )
        assert second is None
        assert q.qsize() == 1
    finally:
        unregister_dashboard_state_events_client(q)


def test_after_persist_pre_check_skips_unchanged_session(monkeypatch):
    sess = {
        "trade_generation": 3,
        "order_map": {"x": {"chart_kind": "hedge_close_25_real", "confirmed_trigger_price": "0.05"}},
    }
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: {"ok": True, "session": sess},
    )
    q = register_dashboard_state_events_client()
    try:
        publish_confirmed_hlm_dashboard_state_after_persist(
            "DOGEUSDT",
            "hlm-doge-test-live",
            reason="worker_exit_legs_persist",
            session_doc=sess,
        )
        publish_confirmed_hlm_dashboard_state_after_persist(
            "DOGEUSDT",
            "hlm-doge-test-live",
            reason="worker_exit_legs_persist",
            session_doc=sess,
        )
        assert q.qsize() == 1
    finally:
        unregister_dashboard_state_events_client(q)


def test_fingerprint_ignores_revision_only_change():
    a = {"order_map": {"k": {"chart_kind": "hedge_open_real", "confirmed_trigger_price": "1"}}, "state_revision": 1}
    b = dict(a)
    b["state_revision"] = 99
    assert confirmed_content_fingerprint_from_session(a) == confirmed_content_fingerprint_from_session(b)


def test_publish_emits_sse_latency_trace_events(monkeypatch):
    emitted: list[tuple[str, dict]] = []

    def _capture(**kwargs):
        emitted.append((str(kwargs.get("event_type") or ""), dict(kwargs.get("payload") or {})))

    monkeypatch.setattr(
        "research_charts.hlm_execution_trace_v1.trace_emit",
        lambda **kw: (_capture(**kw) or None),
    )
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: {
            "ok": True,
            "symbol": "DOGEUSDT",
            "session": {"trade_generation": 48, "state_revision": 14001},
        },
    )
    q = register_dashboard_state_events_client()
    try:
        event = publish_confirmed_hlm_dashboard_state(
            "DOGEUSDT",
            "hlm-doge-test-live",
            reason="post_fill_snapshot_confirmed",
            trade_generation=48,
            state_revision=14001,
        )
        assert event is not None
        assert event.get("pushed_at") is not None
        types = [t for t, _ in emitted]
        assert types.count("sse_build") == 1
        assert types.count("sse_publish") == 1
        build_payload = next(p for t, p in emitted if t == "sse_build")
        pub_payload = next(p for t, p in emitted if t == "sse_publish")
        assert build_payload.get("seq") == event["seq"]
        assert pub_payload.get("seq") == event["seq"]
        assert pub_payload.get("pushed_at") == event["pushed_at"]
        assert "enqueue_duration_ms" in pub_payload
        assert q.qsize() == 1
    finally:
        unregister_dashboard_state_events_client(q)


def test_unchanged_fingerprint_skips_sse_latency_trace(monkeypatch):
    emitted: list[str] = []

    monkeypatch.setattr(
        "research_charts.hlm_execution_trace_v1.trace_emit",
        lambda **kw: emitted.append(str(kw.get("event_type") or "")),
    )
    body = {
        "ok": True,
        "session": {
            "trade_generation": 9,
            "order_map": {"ho": {"chart_kind": "hedge_open_real", "confirmed_trigger_price": "0.04"}},
        },
    }
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: dict(body),
    )
    q = register_dashboard_state_events_client()
    sid = "hlm-doge-sse-latency-trace-skip-live"
    try:
        publish_confirmed_hlm_dashboard_state("DOGEUSDT", sid, reason="worker_tail_persist")
        publish_confirmed_hlm_dashboard_state("DOGEUSDT", sid, reason="worker_tail_persist")
        assert "sse_build" in emitted
        assert emitted.count("sse_build") == 1
        assert emitted.count("sse_publish") == 1
    finally:
        unregister_dashboard_state_events_client(q)