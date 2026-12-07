"""P2A Position Authority + REST data integrity (isolated fakes)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    READ_FAILED,
    STALE,
    clear_position_authority_store,
    ingest_rest_reconcile,
)
from research_charts.hlm_reconcile_positions_probe_v1 import probe_quantities_from_reconcile
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def _ok_rec_list(*rows: dict) -> dict:
    return {"ok": True, "positions": list(rows), "positions_read": {"ok": True, "transport_status": "success"}}


def _row(idx: int, size: str, sym: str = "DOGEUSDT") -> dict:
    return {"symbol": sym, "positionIdx": idx, "size": size, "avgPrice": "0.1", "side": "Buy" if idx == 1 else "Sell"}


def test_a_rest_long_500_short_0(env):
    rec = _ok_rec_list(_row(1, "500"))
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert norm["ok"] is True
    assert norm["long_qty"] == Decimal("500")
    assert norm["short_qty"] == Decimal("0")
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
    )
    assert bundle["long_state"] == CONFIRMED_ACTIVE
    assert bundle["short_state"] == CONFIRMED_FLAT
    assert Decimal(bundle["current_long_qty"]) == Decimal("500")


def test_b_rest_long_500_short_250(env):
    rec = _ok_rec_list(_row(1, "500"), _row(2, "250"))
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
    )
    assert Decimal(bundle["current_long_qty"]) == Decimal("500")
    assert Decimal(bundle["current_short_qty"]) == Decimal("250")


def test_c_http_503_after_confirmed_long(env):
    rec_ok = _ok_rec_list(_row(1, "500"))
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec_ok,
    )
    rec_fail = {
        "ok": False,
        "reason": "http_error",
        "positions": None,
        "positions_read": {"ok": False, "transport_status": "http_error"},
    }
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec_fail,
    )
    assert Decimal(bundle["last_confirmed_long_qty"]) == Decimal("500")
    assert bundle["current_long_qty"] is None
    assert bundle["long_state"] == STALE
    assert bundle["freshness"] == "stale"


def test_d_retcode_error(env):
    rec = {
        "ok": False,
        "positions": None,
        "positions_read": {"ok": False, "transport_status": "retcode_error", "ret_code": 10001},
    }
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert norm["ok"] is False


def test_e_timeout_read(env):
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager

    om = BybitOrderManager(api_key="k", secret_key="s", base_url="https://api-testnet.bybit.com")
    om._session = MagicMock()
    om._session.get.side_effect = __import__("requests").exceptions.Timeout("t")
    read = om.fetch_positions_read_result(symbol="DOGEUSDT")
    assert read["ok"] is False
    assert read["transport_status"] == "timeout"
    assert read["positions"] is None


def test_f_invalid_position_fields(env):
    rec = {"ok": True, "positions": [{"symbol": "DOGEUSDT", "positionIdx": "x", "size": "1"}]}
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager

    om = BybitOrderManager(api_key="k", secret_key="s", base_url="https://api-testnet.bybit.com")
    outcome = {"ok": True, "path": "/v5/position/list", "http_status": 200, "ret_code": 0}
    om._get_with_outcome = MagicMock(  # type: ignore[method-assign]
        return_value=({"retCode": 0, "result": {"list": rec["positions"]}}, dict(outcome))
    )
    om.last_get_outcome = dict(outcome)
    read = om.fetch_positions_read_result(symbol="DOGEUSDT")
    assert read["ok"] is False
    assert read["data_validity"] == "invalid_fields"


def test_g_successful_flat_read(env):
    rec = _ok_rec_list()
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
    )
    assert bundle["long_state"] == CONFIRMED_FLAT
    assert bundle["short_state"] == CONFIRMED_FLAT


def test_h_long_0_short_125(env):
    rec = _ok_rec_list(_row(2, "125"))
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
    )
    assert Decimal(bundle["current_short_qty"]) == Decimal("125")
    assert bundle["long_state"] == CONFIRMED_FLAT


def test_i_accounting_zero_with_confirmed_long(env):
    rec = _ok_rec_list(_row(1, "500"))
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
        accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert Decimal(bundle["current_long_qty"]) == Decimal("500")
    assert "accounting_long_mismatch" in bundle["conflicts"]


def test_j_stale_ws_hint(env):
    rec = _ok_rec_list(_row(1, "500"))
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=rec,
        ws_position_hint={"long_qty": "400", "timestamp": 1.0},
        max_ws_age_sec=1.0,
    )
    assert "ws_position_hint_stale_ignored" in bundle["evidence"]


def test_k_worker_probe_list_shape(env):
    rec = _ok_rec_list(_row(1, "500"))
    probe = probe_quantities_from_reconcile(rec, symbol="DOGEUSDT")
    assert probe["ok"] is True
    assert probe["long_qty"] == Decimal("500")
    assert probe["positions_shape"] == "list"


def test_l_recovery_after_read_failed(env):
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=_ok_rec_list(_row(1, "500")),
    )
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile={"ok": False, "positions": None, "positions_read": {"ok": False}},
    )
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile=_ok_rec_list(_row(1, "500")),
    )
    assert bundle["long_state"] == CONFIRMED_ACTIVE
    assert bundle["freshness"] == "fresh"


def test_m_read_failed_no_confirmed_flat(env):
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        reconcile={"ok": False, "positions": None, "reason": "http_error"},
    )
    assert bundle["long_state"] == READ_FAILED
    assert bundle["long_state"] != CONFIRMED_FLAT


def test_n_legacy_fetch_positions_empty_on_failure(env):
    from research_charts.tests.test_hlm_execution_trace_root_cause_v1 import _RestFailOM

    om = _RestFailOM()
    assert om.fetch_positions("DOGEUSDT") == []


def test_reconcile_executor_fail_closed(env):
    from research_charts.tests.test_hlm_execution_trace_root_cause_v1 import _RestFailOM

    ex = HlmLiveRealExecutor(order_manager=_RestFailOM())
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    assert rec.get("ok") is False
    assert rec.get("positions") is None