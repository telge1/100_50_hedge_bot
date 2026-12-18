"""Post-fill REST reconcile retry delay (Bybit position lag accommodation)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from hlm.reconciliation import post_fill_reconcile as pfr
from hlm.reconciliation.post_fill_reconcile import (
    STATUS_MISMATCH,
    _POST_FILL_REST_RETRY_DELAY_SEC,
    reconcile_after_worker_fills,
)


@pytest.fixture
def recon_retry_env(tmp_path, monkeypatch):
    from research_charts.hlm_position_authority_v1 import clear_position_authority_store
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    _wire_reconciliation_runtime_ports()
    yield


@pytest.fixture
def sleep_spy(monkeypatch):
    calls: list[float] = []

    def _record(delay: float = _POST_FILL_REST_RETRY_DELAY_SEC) -> None:
        calls.append(delay)

    monkeypatch.setattr(pfr, "_sleep_retry_delay", _record)
    return calls


def _ledger(*, long_qty: str = "200", short_qty: str = "0"):
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    return HlmAccountingState(
        hedge_setup_id="base",
        symbol="DOGEUSDT",
        original_main_position_qty=None,
        long_qty=Decimal(long_qty),
        long_avg=Decimal("0.1") if Decimal(long_qty) > 0 else None,
        short_qty=Decimal(short_qty),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=0,
        ledger_revision="rev-retry",
        data_source="worker_test",
        accounting_status="ok",
    )


def _executor_qty_sequence(
    long_qty_per_attempt: list[str],
    *,
    short_qty: str = "0",
) -> MagicMock:
    """Each REST attempt uses the next long size (stale REST lags ledger)."""
    call = {"n": 0}

    def _reconcile_positions(**kwargs):
        idx = min(call["n"], len(long_qty_per_attempt) - 1)
        call["n"] += 1
        long_qty = long_qty_per_attempt[idx]
        sym = "DOGEUSDT"
        long_rows = (
            [
                {
                    "symbol": sym,
                    "positionIdx": 1,
                    "side": "Buy",
                    "size": long_qty,
                    "avgPrice": "0.1",
                }
            ]
            if Decimal(long_qty) > 0
            else []
        )
        short_rows = (
            [
                {
                    "symbol": sym,
                    "positionIdx": 2,
                    "side": "Sell",
                    "size": short_qty,
                    "avgPrice": "0.1",
                }
            ]
            if Decimal(short_qty) > 0
            else []
        )
        return {
            "ok": True,
            "positions": {"symbol": sym, "long": long_rows, "short": short_rows},
            "positions_read": {
                "observation_timestamp": 1735689600.0,
                "received_timestamp": 1735689600.0,
            },
        }

    ex = MagicMock()
    ex.reconcile_positions.side_effect = _reconcile_positions
    return ex


def _session() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-retry-live",
        "trade_generation": 1,
    }


def test_success_first_attempt_zero_sleeps(recon_retry_env, sleep_spy) -> None:
    ex = _executor_qty_sequence(["200"])
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert out.get("confirmed") is True
    assert ex.reconcile_positions.call_count == 1
    assert sleep_spy == []


def test_stale_then_valid_one_sleep(recon_retry_env, sleep_spy) -> None:
    ex = _executor_qty_sequence(["0", "200"])
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert out.get("confirmed") is True
    assert ex.reconcile_positions.call_count == 2
    assert len(sleep_spy) == 1
    assert sleep_spy[0] == pytest.approx(_POST_FILL_REST_RETRY_DELAY_SEC)


def test_two_stale_then_valid_two_sleeps(recon_retry_env, sleep_spy) -> None:
    ex = _executor_qty_sequence(["0", "0", "200"])
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert out.get("confirmed") is True
    assert ex.reconcile_positions.call_count == 3
    assert len(sleep_spy) == 2
    assert all(d == pytest.approx(_POST_FILL_REST_RETRY_DELAY_SEC) for d in sleep_spy)


def test_three_stale_mismatch_two_sleeps_fail_closed(recon_retry_env, sleep_spy) -> None:
    ex = _executor_qty_sequence(["0", "0", "0"])
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert out.get("blocked") is True
    assert out.get("reason") == "rest_ledger_qty_mismatch"
    assert session["confirmed_position_snapshot"]["status"] == STATUS_MISMATCH
    assert ex.reconcile_positions.call_count == 3
    assert len(sleep_spy) == 2


def test_transport_failures_two_sleeps_before_exhaustion(recon_retry_env, sleep_spy) -> None:
    ex = MagicMock()
    ex.reconcile_positions.side_effect = RuntimeError("transport_down")
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert out.get("blocked") is True
    assert ex.reconcile_positions.call_count == 3
    assert len(sleep_spy) == 2
    assert "reconcile_exception" in str(out.get("blockers", [out.get("reason")])[0])


def test_no_fourth_reconcile_attempt(recon_retry_env, sleep_spy, monkeypatch) -> None:
    ex = MagicMock()
    ex.reconcile_positions.side_effect = RuntimeError("transport_down")
    session = _session()
    reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
        max_attempts=3,
    )
    assert ex.reconcile_positions.call_count == 3
    assert len(sleep_spy) == 2


def test_no_sleep_after_final_exhaustion(recon_retry_env, sleep_spy) -> None:
    ex = MagicMock()
    ex.reconcile_positions.side_effect = RuntimeError("transport_down")
    session = _session()
    reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert ex.reconcile_positions.call_count == 3
    assert len(sleep_spy) == 2


def test_normalize_failure_retries_with_sleep(recon_retry_env, sleep_spy, monkeypatch) -> None:
    real = pfr.update_position_authority_from_reconcile
    n = {"i": 0}

    def _flaky(**kw):
        n["i"] += 1
        if n["i"] < 2:
            return {"ok": False, "reason": "normalize_failed"}, {}
        return real(**kw)

    monkeypatch.setattr(pfr, "update_position_authority_from_reconcile", _flaky)
    ex = _executor_qty_sequence(["200", "200"])
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["e1"],
        executor=ex,
    )
    assert out.get("confirmed") is True
    assert ex.reconcile_positions.call_count == 2
    assert len(sleep_spy) == 1


def test_no_ledger_priority_path_zero_sleeps(recon_retry_env, sleep_spy) -> None:
    session = _session()
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-retry-live",
        session_doc=session,
        ledger=None,
        applied_execution_ids=["e1"],
        executor=MagicMock(),
    )
    assert out.get("reason") == "no_ledger"
    assert sleep_spy == []