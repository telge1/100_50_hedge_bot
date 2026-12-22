"""Shared HLM dashboard state SSE transport (confirmed authoritative state)."""

from __future__ import annotations

import json
import queue

from research_charts.hlm_dashboard_state_events_v1 import (
    SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1,
    build_confirmed_dashboard_state_payload,
    publish_confirmed_hlm_dashboard_state,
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
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: {"ok": True, "symbol": "DOGEUSDT", "session": {"state_revision": 1}},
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