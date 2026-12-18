"""P2A integrity review — strict validation, unknown qty, generation isolation."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    READ_FAILED,
    STALE,
    clear_position_authority_store,
    ingest_rest_reconcile,
)
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def _ok_list(*rows):
    return {"ok": True, "positions": list(rows), "positions_read": {"ok": True, "transport_status": "success"}}


def _row(idx: int, size: str):
    return {"symbol": "DOGEUSDT", "positionIdx": idx, "size": size, "side": "Buy" if idx == 1 else "Sell"}


def _om_with_result(result_body: dict) -> BybitOrderManager:
    om = BybitOrderManager(api_key="k", secret_key="s", base_url="https://api-testnet.bybit.com")
    outcome = {"ok": True, "path": "/v5/position/list", "http_status": 200, "ret_code": 0}

    def _fake_get_with_outcome(path, params, timeout=10, **kwargs):
        return {"retCode": 0, "result": result_body}, dict(outcome)

    om._get_with_outcome = _fake_get_with_outcome  # type: ignore[method-assign]
    om.last_get_outcome = dict(outcome)
    return om


@pytest.mark.parametrize(
    "result_body,reason",
    [
        ({}, "list_missing"),
        ({"list": None}, "list_null"),
        ({"list": {}}, "list_not_array"),
        ({"list": ""}, "list_not_array"),
        ({"list": [{"positionIdx": 1, "symbol": "DOGEUSDT"}]}, "size_missing"),
    ],
)
def test_strict_read_invalid_list_shapes(env, result_body, reason):
    om = _om_with_result(result_body)
    read = om.fetch_positions_read_result(symbol="DOGEUSDT")
    assert read["ok"] is False
    assert read["reason"] == reason
    assert read["positions"] is None


def test_strict_read_empty_list_ok(env):
    om = _om_with_result({"list": []})
    read = om.fetch_positions_read_result(symbol="DOGEUSDT")
    assert read["ok"] is True
    assert read["positions"] == []


def test_invalid_fields_never_flat(env):
    rec = {"ok": True, "positions": [_row(1, "not-a-number")]}
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert norm["ok"] is False
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=rec,
    )
    assert bundle["current_long_qty"] is None
    assert bundle["long_state"] == READ_FAILED


def test_read_failed_without_history_unknown_qty(env):
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile={"ok": False, "positions": None, "reason": "http_error"},
    )
    assert bundle["current_long_qty"] is None
    assert bundle["current_short_qty"] is None
    assert bundle["last_confirmed_long_qty"] is None


def test_read_failed_preserves_confirmed_timestamp(env):
    ts1 = 1000.0
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
        snapshot_timestamp=ts1,
    )
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile={"ok": False, "positions": None},
        snapshot_timestamp=9999.0,
    )
    assert bundle["last_confirmed_snapshot_timestamp"] == ts1
    assert bundle["snapshot_timestamp"] == ts1
    assert bundle["failed_read_timestamp"] is not None


def test_generation_isolation(env):
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
    )
    b2 = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=2,
        reconcile={"ok": False, "positions": None},
    )
    assert b2["last_confirmed_long_qty"] is None
    assert b2["current_long_qty"] is None


def test_stale_ws_does_not_stale_rest(env):
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
        ws_position_hint={"long_qty": "400", "timestamp": 1.0},
        max_ws_age_sec=1.0,
    )
    assert bundle["long_state"] == CONFIRMED_ACTIVE
    assert "ws_position_hint_stale_ignored" in bundle["evidence"]


def test_accounting_zero_valid_rest_long_500(env):
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
        accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert Decimal(bundle["current_long_qty"]) == Decimal("500")
    assert bundle["long_state"] == CONFIRMED_ACTIVE
    assert "accounting_long_mismatch" in bundle["conflicts"]


def test_long_conflict_short_independent(env):
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500"), _row(2, "100")),
        ws_position_hint={"long_qty": "400", "timestamp": time.time()},
    )
    from research_charts.hlm_position_authority_v1 import CONFLICTING

    assert bundle["long_state"] == CONFLICTING
    assert bundle["short_state"] == CONFIRMED_ACTIVE


def test_older_rest_snapshot_rejected(env):
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
        snapshot_timestamp=2000.0,
    )
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "100")),
        snapshot_timestamp=1000.0,
    )
    assert bundle["reason"] == "rest_snapshot_timestamp_regression"
    assert Decimal(bundle["last_confirmed_long_qty"]) == Decimal("500")


def test_rest_observed_flat_not_exit_authority(env):
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(),
    )
    assert bundle["long_rest_observed_flat"] is True
    assert bundle["long_exit_authoritative"] is False
    assert bundle["long_state"] == CONFIRMED_FLAT


def test_resolve_long_wires_position_authority(env):
    from research_charts.hlm_hedge_cancel_position_confirm_v1 import resolve_long_position_for_hedge_tick

    ex = MagicMock()
    ex.reconcile_positions.return_value = _ok_list(_row(1, "400"))
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 3, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert "position_authority" in out
    assert Decimal(out["position_authority"]["current_long_qty"]) == Decimal("400")