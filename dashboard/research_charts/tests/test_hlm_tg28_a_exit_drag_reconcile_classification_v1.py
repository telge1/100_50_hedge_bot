"""TG28-A — reconcile_positions must classify REST list rows like Position Authority."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from research_charts.hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
from research_charts.hlm_live_real_emergency_v1 import _qtys_from_reconcile
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "tg28_position_list_20261220T130603751Z.json"
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.delenv("HLM_EXIT_LIVE_ARMED", raising=False)
    yield


def _tg28_rows() -> list[dict]:
    data = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    return list(data["list"])


class _Tg28ListOM:
    """Production-shaped OM: fetch_positions_read_result returns Bybit list rows."""

    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def fetch_positions_read_result(self, *, symbol: str, category: str = "linear") -> dict:
        return {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "positions": list(self._rows),
            "reason": None,
        }


def test_tg28_fixture_matches_pa_normalize(env):
    rows = _tg28_rows()
    assert len(rows) == 2
    rec = {"ok": True, "positions": rows}
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert norm["ok"] is True
    assert norm["long_qty"] == Decimal("500")
    assert norm["short_qty"] == Decimal("250")
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        trade_generation=28,
        reconcile=rec,
    )
    assert Decimal(str(bundle["current_long_qty"])) == Decimal("500")
    assert Decimal(str(bundle["current_short_qty"])) == Decimal("250")


def test_reconcile_positions_classifies_tg28_list_like_pa(env):
    rows = _tg28_rows()
    ex = HlmLiveRealExecutor(order_manager=_Tg28ListOM(rows))
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    assert rec.get("ok") is True
    positions = rec.get("positions")
    assert isinstance(positions, dict) and positions.get("ok") is True
    assert len(positions.get("long") or []) == 1
    assert len(positions.get("short") or []) == 1
    long_q, short_q = _qtys_from_reconcile(rec, symbol="DOGEUSDT")
    assert long_q == Decimal("500")
    assert short_q == Decimal("250")


def test_short_sl_prepare_not_blocked_on_tg28_qtys(env):
    rows = _tg28_rows()
    ex = HlmLiveRealExecutor(order_manager=_Tg28ListOM(rows))
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    long_q, short_q = _qtys_from_reconcile(rec, symbol="DOGEUSDT")
    e2 = build_e2_full_short_sl_trading_stop(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        short_qty=short_q,
        stop_loss=Decimal("0.05032"),
    )
    assert e2.get("ok") is True
    assert e2.get("skip") is not True
    assert e2["body"]["positionIdx"] == 2
    ctx = CancelReplaceContext(
        leg="short_sl",
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        target_price=Decimal("0.05032"),
        long_qty=long_q,
        short_qty=short_q,
        existing_order_id=None,
        order_link_id="h:bb600d70:test:sl",
        order_status=None,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out.get("status") != "BLOCKED" or out.get("context", {}).get("blocked_reason") != "short_size_zero"


def test_long_tp_prepare_uses_confirmed_long_qty(env):
    rows = _tg28_rows()
    ex = HlmLiveRealExecutor(order_manager=_Tg28ListOM(rows))
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    long_q, short_q = _qtys_from_reconcile(rec, symbol="DOGEUSDT")
    e1 = build_e1_full_long_tp_trading_stop(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        take_profit=Decimal("0.05031"),
    )
    assert e1.get("ok") is True
    assert e1["body"]["takeProfit"] == "0.05031"
    assert long_q > 0


def test_genuine_short_zero_still_blocks_short_sl(env):
    rows = [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "500", "side": "Buy", "avgPrice": "0.05"}]
    ex = HlmLiveRealExecutor(order_manager=_Tg28ListOM(rows))
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    _long_q, short_q = _qtys_from_reconcile(rec, symbol="DOGEUSDT")
    assert short_q == 0
    skip = build_e2_full_short_sl_trading_stop(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        short_qty=short_q,
        stop_loss=Decimal("0.05"),
    )
    assert skip.get("skip") is True
    assert skip.get("error") == "short_size_zero"
    ctx = CancelReplaceContext(
        leg="short_sl",
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        target_price=Decimal("0.05"),
        long_qty=Decimal("500"),
        short_qty=short_q,
        existing_order_id=None,
        order_link_id="h:bb600d70:test:sl",
        order_status=None,
    )
    out = run_cancel_replace_prepare(ctx)
    assert out["status"] == "BLOCKED"
    assert out.get("context", {}).get("blocked_reason") == "short_size_zero"


def test_normalize_failure_fail_closed_not_flat(env):
    om = MagicMock()
    om.fetch_positions_read_result.return_value = {
        "ok": True,
        "transport_status": "success",
        "data_validity": "valid",
        "positions": [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "not-numeric"}],
    }
    ex = HlmLiveRealExecutor(order_manager=om)
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    assert rec.get("ok") is False
    assert rec.get("positions") is None