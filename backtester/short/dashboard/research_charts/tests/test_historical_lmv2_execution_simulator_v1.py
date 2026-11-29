"""Phase 6G — execution simulator unit tests (synthetic actions only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from research_charts.oa_import import ensure_oa_on_path

ensure_oa_on_path()

from orderbook_analyse.a_plus_nested_ask_pool_edge_short_v1.historical_lmv2_execution_simulator_v1 import (
    CandleBar,
    ExecutionSimulatorError,
    HistoricalLmv2ExecutionSimulatorV1,
    SyntheticTestActionIntent,
    SyntheticTestActionKind,
    validate_candle_series,
)


def _bar(h: int, m: int, o: float, hi: float, lo: float, c: float) -> CandleBar:
    ot = datetime(2026, 9, 1, h, m, tzinfo=timezone.utc)
    dc = ot + timedelta(minutes=15)
    return CandleBar(
        candle_open_utc=ot.strftime("%Y-%m-%dT%H:%M:%SZ"),
        decision_close=dc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        open=o,
        high=hi,
        low=lo,
        close=c,
    )


def _intent(kind, qty, dc, aid):
    return SyntheticTestActionIntent(
        action_id=aid,
        kind=kind,
        quantity=qty,
        signaled_at_decision_close=dc,
    )


def test_long_win_exact_fees():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.11, 0.1, 0.11), _bar(11, 45, 0.11, 0.11, 0.11, 0.11)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o1")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c1")],
        },
    )
    assert out["realized_gross_pnl_usdt"] == pytest.approx(0.1)
    assert out["open_fees_usdt"] == pytest.approx(0.00055)
    assert out["close_fees_usdt"] == pytest.approx(0.000605)
    assert out["net_realized_pnl_usdt"] == pytest.approx(0.098845)


def test_long_loss():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.09, 0.09, 0.09), _bar(11, 45, 0.09, 0.09, 0.09, 0.09)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o1")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c1")],
        },
    )
    assert out["realized_gross_pnl_usdt"] == pytest.approx(-0.1)
    assert out["net_realized_pnl_usdt"] < 0


def test_short_win_exact_fees():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.09, 0.09, 0.09), _bar(11, 45, 0.09, 0.09, 0.09, 0.09)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_SHORT, 10, bars[0].decision_close, "o1")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c1")],
        },
    )
    assert out["realized_gross_pnl_usdt"] == pytest.approx(0.1)
    assert out["open_fees_usdt"] == pytest.approx(0.00055)
    assert out["close_fees_usdt"] == pytest.approx(0.000495)
    assert out["net_realized_pnl_usdt"] == pytest.approx(0.098955)


def test_short_loss():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.11, 0.11, 0.11), _bar(11, 45, 0.11, 0.11, 0.11, 0.11)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_SHORT, 10, bars[0].decision_close, "o1")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c1")],
        },
    )
    assert out["realized_gross_pnl_usdt"] == pytest.approx(-0.1)


def test_flat_no_trades():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.1, 0.1, 0.1)]
    out = sim.run_candle_walk(bars, {})
    assert out["net_realized_pnl_usdt"] == 0.0
    assert out["position_side"] == "FLAT"


def test_round_trip_fee_011_pct():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    px = 0.2
    bars = [_bar(11, 15, px, px, px, px), _bar(11, 30, px, px, px, px), _bar(11, 45, px, px, px, px)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 100, bars[0].decision_close, "o")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 100, bars[1].decision_close, "c")],
        },
    )
    notional = 100 * px
    expected_fees = notional * 0.00055 * 2
    assert out["open_fees_usdt"] + out["close_fees_usdt"] == pytest.approx(expected_fees)
    assert expected_fees / notional == pytest.approx(0.0011)


def test_different_notionals_fees_on_fills():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.2, 0.2, 0.2, 0.2), _bar(11, 45, 0.2, 0.2, 0.2, 0.2)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c")],
        },
    )
    assert out["open_fees_usdt"] == pytest.approx(10 * 0.2 * 0.00055)
    assert out["close_fees_usdt"] == pytest.approx(10 * 0.2 * 0.00055)


def test_double_open_rejected():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.1, 0.1, 0.1)]
    with pytest.raises(ExecutionSimulatorError) as exc:
        sim.run_candle_walk(
            bars,
            {
                bars[0].decision_close: [
                    _intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o1"),
                    _intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o2"),
                ],
            },
        )
    assert exc.value.code == "POSITION_ALREADY_OPEN"


def test_close_without_position():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.1, 0.1, 0.1)]
    with pytest.raises(ExecutionSimulatorError) as exc:
        sim.run_candle_walk(
            bars,
            {bars[0].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[0].decision_close, "c1")]},
        )
    assert exc.value.code == "NO_POSITION"


def test_invalid_quantity():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.1, 0.1, 0.1)]
    with pytest.raises(ExecutionSimulatorError):
        sim.run_candle_walk(
            bars,
            {bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 0, bars[0].decision_close, "o")]},
        )


def test_no_fill_on_signal_bar_open():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1)]
    sim.queue_intent_at_close(_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o"))
    sim._record_equity(bars[0])
    assert sim.state.position_side.name == "FLAT"
    assert sim.state.pending


def test_fill_next_bar_open():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.1, 0.1, 0.1)]
    out = sim.run_candle_walk(bars, {bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o")]})
    assert out["position_side"] == "LONG"
    assert out["fills"][0]["executed_at_candle_open"] == bars[1].candle_open_utc


def test_candle_gap_fail_closed():
    b1 = _bar(11, 15, 0.1, 0.1, 0.1, 0.1)
    b2 = _bar(11, 45, 0.1, 0.1, 0.1, 0.1)
    with pytest.raises(ExecutionSimulatorError) as exc:
        validate_candle_series([b1, b2])
    assert exc.value.code == "CANDLE_GAP"


def test_missing_next_bar_pending():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1)]
    out = sim.run_candle_walk(bars, {bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o")]})
    assert out["pending_intents"] == 1
    assert out["position_side"] == "FLAT"


def test_open_position_end_not_closed():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.1, 0.1, 0.1)]
    out = sim.run_candle_walk(bars, {bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o")]})
    assert out["position_side"] == "LONG"
    assert out["unrealized_pnl_usdt"] == pytest.approx(0.0)


def test_ledger_hash_deterministic():
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.11, 0.1, 0.11), _bar(11, 45, 0.11, 0.11, 0.11, 0.11)]
    intents = {
        bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o")],
        bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c")],
    }
    h1 = HistoricalLmv2ExecutionSimulatorV1().run_candle_walk(bars, intents)["ledger_hash"]
    h2 = HistoricalLmv2ExecutionSimulatorV1().run_candle_walk(bars, intents)["ledger_hash"]
    assert h1 == h2


def test_fees_once_per_side():
    sim = HistoricalLmv2ExecutionSimulatorV1()
    bars = [_bar(11, 15, 0.1, 0.1, 0.1, 0.1), _bar(11, 30, 0.1, 0.11, 0.1, 0.11), _bar(11, 45, 0.11, 0.11, 0.11, 0.11)]
    out = sim.run_candle_walk(
        bars,
        {
            bars[0].decision_close: [_intent(SyntheticTestActionKind.OPEN_LONG, 10, bars[0].decision_close, "o")],
            bars[1].decision_close: [_intent(SyntheticTestActionKind.CLOSE, 10, bars[1].decision_close, "c")],
        },
    )
    assert len([f for f in out["fills"] if f["ledger_event"] == "OPEN"]) == 1
    assert len([f for f in out["fills"] if f["ledger_event"] == "CLOSE"]) == 1
