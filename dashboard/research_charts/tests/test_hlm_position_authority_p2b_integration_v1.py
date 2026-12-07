"""P2B — central Position Authority via productive paths (fake exchange transport)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_hedge_cancel_position_confirm_v1 import resolve_long_position_for_hedge_tick
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    READ_FAILED,
    clear_position_authority_store,
)
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def _row(idx: int, size: str, symbol: str = "DOGEUSDT"):
    return {"symbol": symbol, "positionIdx": idx, "size": size, "side": "Buy" if idx == 1 else "Sell"}


def _ok_list(*rows):
    return {"ok": True, "positions": list(rows), "positions_read": {"ok": True, "transport_status": "success"}}


def test_entry_fill_authority_on_early_long_active(env):
    ex = MagicMock()
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert out["state"] == "CONFIRMED_LONG_ACTIVE"
    assert "position_authority" in out
    ex.reconcile_positions.assert_not_called()


def test_periodic_rest_probe_long_500(env):
    ex = MagicMock()
    ex.reconcile_positions.return_value = _ok_list(_row(1, "500"))
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert Decimal(out["position_authority"]["current_long_qty"]) == Decimal("500")
    assert ex.reconcile_positions.call_count == 1


def test_rest_error_after_prior_long_500(env):
    from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile

    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
        snapshot_timestamp=100.0,
    )
    ex = MagicMock()
    ex.reconcile_positions.return_value = {"ok": False, "positions": None, "reason": "http_error"}
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert out["position_authority"]["long_state"] in (READ_FAILED, "STALE")
    assert Decimal(out["position_authority"]["last_confirmed_long_qty"]) == Decimal("500")


def test_accounting_zero_rest_long_500_conflict(env):
    ex = MagicMock()
    ex.reconcile_positions.return_value = _ok_list(_row(1, "500"))
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert Decimal(out["position_authority"]["current_long_qty"]) == Decimal("500")
    assert "accounting_long_mismatch" in out["position_authority"]["conflicts"]


def test_long_hint_without_short_quantity(env):
    def _hint(**_kw):
        return {"long_qty": "300", "source": "worker_probe"}

    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=_hint,
        executor=None,
    )
    assert out["position_authority"]["current_short_qty"] is None
    assert Decimal(out["position_authority"]["current_long_qty"]) == Decimal("300")


def test_wrong_symbol_rows_not_flat(env):
    rec = {"ok": True, "positions": [_row(1, "500", symbol="BTCUSDT")]}
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert norm["ok"] is False
    assert norm["reason"] == "wrong_symbol_rows"


def test_invalid_dict_position_bundle(env):
    rec = {"ok": True, "positions": {"ok": True, "long": None, "short": []}}
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert norm["ok"] is False
    assert norm["reason"] == "long_null"


def test_out_of_order_rest_responses(env):
    from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile

    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "500")),
        observation_timestamp=2000.0,
    )
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=1,
        reconcile=_ok_list(_row(1, "100")),
        observation_timestamp=1000.0,
    )
    assert bundle["reason"] == "rest_snapshot_timestamp_regression"
    assert Decimal(bundle["last_confirmed_long_qty"]) == Decimal("500")


def test_parallel_rest_request_local_outcome(env):
    om = BybitOrderManager(api_key="k", secret_key="s", base_url="https://api-testnet.bybit.com")
    om.last_get_outcome = {
        "path": "/v5/market/time",
        "ok": True,
        "http_status": 200,
        "ret_code": 0,
    }

    def _positions_get_with_outcome(path, params, timeout=10, **kwargs):
        return None, {
            "path": path,
            "ok": False,
            "error_kind": "http_error",
            "http_status": 503,
            "ret_code": None,
            "message": "busy",
        }

    om._get_with_outcome = _positions_get_with_outcome  # type: ignore[method-assign]
    read = om.fetch_positions_read_result(symbol="DOGEUSDT")
    assert read["ok"] is False
    assert read["reason"] == "http_error"
    assert read["positions"] is None


def test_generation_isolation_worker_path(env, monkeypatch):
    ex = MagicMock()
    ex.reconcile_positions.return_value = _ok_list(_row(1, "500"))
    resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 2, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=MagicMock(),
    )
    ex2 = MagicMock()
    ex2.reconcile_positions.return_value = {"ok": False, "positions": None}
    out = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 2, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex2,
    )
    assert out["position_authority"]["last_confirmed_long_qty"] is None


def test_worker_engine_ws_position_authority(env):
    from research_charts.hlm_live_real_worker_bridge_v1 import ingest_real_worker_messages
    from research_charts.hlm_setup_registry_v1 import _registry_path

    _registry_path().write_text('{"DOGEUSDT": "doge-live"}', encoding="utf-8")

    rows = ingest_real_worker_messages(
        [{"topic": "position", "data": [_row(1, "250")]}],
        symbol="DOGEUSDT",
        setup_id="doge-live",
    )
    assert rows
    assert Decimal(rows[-1]["position_authority"]["current_long_qty"]) == Decimal("250")
    assert rows[-1]["position_authority"]["long_state"] == CONFIRMED_ACTIVE


def test_priority_ws_no_extra_rest_for_early_long(env, monkeypatch):
    """Fast path: positive long hint must not trigger reconcile_positions in hedge resolve."""
    calls = {"n": 0}

    def _reconcile(**_kw):
        calls["n"] += 1
        return _ok_list(_row(1, "999"))

    ex = MagicMock()
    ex.reconcile_positions.side_effect = _reconcile
    resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "s-live", "trade_generation": 1, "order_map": {}},
        preview={},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=lambda **k: {"long_qty": "400", "source": "priority_ws"},
        executor=ex,
    )
    assert calls["n"] == 0