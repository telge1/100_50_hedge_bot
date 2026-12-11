"""Telemetry-unit tests for native amend lock wait. No execution-path changes."""

from __future__ import annotations

import time

from research_charts.hlm_autonomous_fill_timing_v1 import AutonomousFillTiming
from research_charts.hlm_entry_amend_timing_v1 import EntryAmendTiming, entry_amend_timing_scope
from research_charts.hlm_entry_cancel_timing_v1 import EntryCancelTiming
from research_charts.hlm_http_request_timing_v1 import HttpRequestTiming
from research_charts.hlm_live_worker_queue_v1 import serialized_setup


def _scripted_monotonic(monkeypatch, values: list[float]):
    seq = list(values)

    def _fake() -> float:
        if seq:
            return seq.pop(0)
        return values[-1]

    monkeypatch.setattr(time, "monotonic", _fake)


def test_simulated_2500_ms_lock_wait_is_reported_as_2500(monkeypatch):
    """Mandatory: 2500 ms wait must not be rescaled to 2_500_000 ms."""
    _scripted_monotonic(monkeypatch, [100.0, 100.0, 102.5, 102.5])
    with entry_amend_timing_scope(drag_id="telemetry-2500") as timing:
        with serialized_setup("DOGEUSDT", "hlm-telemetry-2500-live", blocking=True):
            pass
        payload = timing.to_dict()
    assert payload["setup_lock_wait_ms"] == 2500.0
    assert payload["setup_lock_wait_ms"] != 2_500_000
    assert "setup_lock_wait_ms" not in payload["marks_ms"]
    assert payload["marks_ms"]["lock_acquired"] == 2500.0


def test_lock_wait_side_field_zero_fractional_and_large():
    cases = (0.0, 0.25, 2500.0, 9_876_543.21)
    for wait_ms in cases:
        amend = EntryAmendTiming(drag_id="units")
        cancel = EntryCancelTiming(correlation_id="units")
        http = HttpRequestTiming(endpoint="/telemetry", correlation_id="units")
        amend.note_setup_lock_wait_ms(wait_ms)
        cancel.note_setup_lock_wait_ms(wait_ms)
        http.note_serialized_setup_lock_wait_ms(wait_ms)
        assert amend.to_dict()["setup_lock_wait_ms"] == wait_ms
        assert cancel.to_dict()["setup_lock_wait_ms"] == wait_ms
        assert http.to_dict()["serialized_setup_lock_wait_ms"] == wait_ms
        assert "setup_lock_wait_ms" not in amend.to_dict()["marks_ms"]
        assert "serialized_setup_lock_wait_ms" not in http.to_dict()["marks_ms"]


def test_second_based_marks_still_scale_to_milliseconds():
    amend = EntryAmendTiming(drag_id="seconds")
    amend.marks["pre_amend"] = 1.25
    payload = amend.to_dict()
    assert payload["marks_ms"]["pre_amend"] == 1250.0
    assert payload["spans_ms"]["span_pre_amend_ms"] == 1250.0


def test_client_dispatch_clock_is_not_a_server_duration():
    amend = EntryAmendTiming(drag_id="client-clock")
    amend.marks["lock_acquired"] = 0.4
    amend.note_setup_lock_wait_ms(2500.0)
    amend.note_client_dispatch_mono_ms(8_200_123.456)
    payload = amend.to_dict()
    assert payload["frontend_dispatch_client_ms"] == 8_200_123.456
    assert payload["setup_lock_wait_ms"] == 2500.0
    assert "frontend_dispatch_client_ms" not in payload["marks_ms"]
    assert "setup_lock_wait_ms" not in payload["marks_ms"]
    assert payload["marks_ms"]["lock_acquired"] == 400.0
    assert payload["spans_ms"]["span_lock_acquired_ms"] == 400.0


def test_worker_setup_lock_hold_ms_is_not_rescaled():
    timing = AutonomousFillTiming(
        correlation_id="hold",
        symbol="DOGEUSDT",
        live_setup_id="hlm-hold",
    )
    timing.marks_ms["setup_lock_acquired"] = 0.0
    timing.marks_ms["setup_lock_released"] = 11402.95
    timing.meta["setup_lock_hold_ms"] = round(
        timing.marks_ms["setup_lock_released"] - timing.marks_ms["setup_lock_acquired"],
        2,
    )
    payload = timing.to_audit_payload()
    assert payload["meta"]["setup_lock_hold_ms"] == 11402.95
    assert payload["marks_ms"]["setup_lock_released"] == 11402.95
