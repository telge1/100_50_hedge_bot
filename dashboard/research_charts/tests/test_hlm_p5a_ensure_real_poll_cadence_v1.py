"""P5A — ensureRealPoll cadence constants (static verification, no browser)."""

from __future__ import annotations

import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[3]
_JS = _REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"


def _ensure_real_poll_block() -> str:
    text = _JS.read_text(encoding="utf-8")
    m = re.search(r"function ensureRealPoll\(sym\) \{([\s\S]*?)\n  \}\n\n  function renderMockConfirmedOrders", text)
    assert m, "ensureRealPoll block not found"
    return m.group(1)


def test_p5a_light_interval_ms():
    block = _ensure_real_poll_block()
    assert re.search(r"},\s*1000\s*\);", block), "light poll interval must be 1000 ms"


def test_p5a_full_state_divisor_40():
    block = _ensure_real_poll_block()
    assert "_realPollTick % 40 === 0" in block
    assert "_realPollTick % 8 === 0" not in block


def test_p5a_pending_bind_divisor_15():
    block = _ensure_real_poll_block()
    assert "_realPollTick % 15 === 0" in block
    assert "_realPollTick % 3 === 0" not in block


def test_p5a_worker_interval_unchanged_20s():
    block = _ensure_real_poll_block()
    assert re.search(r"worker_tick:\s*false", block)
    assert re.search(r"},\s*20000\s*\);", block)


def test_p5a_modelled_request_cadence_wall_clock():
    """Light tick 1s; full/pending divisors preserve prior 40s / 15s wall-clock schedules."""
    light_ms = 1000
    full_div, pending_div, worker_ms = 40, 15, 20_000
    assert light_ms * full_div == 40_000
    assert light_ms * pending_div == 15_000
    assert worker_ms == 20_000
    # Per 60s REAL-active: ~59 light + 1 scheduled full (40s) + 3 periodic full refreshes (20s, no HTTP worker_tick).
    ticks_per_min = 60_000 // light_ms
    light_only_per_min = ticks_per_min - ticks_per_min // full_div
    periodic_full_per_min = 60_000 // worker_ms
    http_worker_tick_per_min = 0
    assert light_only_per_min == 59
    assert periodic_full_per_min == 3
    assert http_worker_tick_per_min == 0


def test_refresh_coalescing_unchanged():
    text = _JS.read_text(encoding="utf-8")
    assert "if (_realStateInFlight) return _realStateInFlight;" in text
    assert "skip_reason: \"coalesced_pending\"" in text


def test_tg53_idempotent_poll_symbol_and_coordination():
    block = _ensure_real_poll_block()
    text = _JS.read_text(encoding="utf-8")
    assert "_realPollSymbol" in text
    assert "__HLM_ENTRY_COORDINATION_ACTIVE === true" in block
    assert "if (_realPollTimer && _realPollSymbol === s)" in block
    assert "ensureRealPoll(focusSymbol());" in text
    assert "isRealStartRequestInFlight(s)" in block
    assert "armRealStartRequestInFlight(sym, startCorr)" in text
    assert "realStartResponseCorrelationMatches(sym, startCorr)" in text
    assert "clearRealStartRequestInFlight(sym, startCorr)" in text