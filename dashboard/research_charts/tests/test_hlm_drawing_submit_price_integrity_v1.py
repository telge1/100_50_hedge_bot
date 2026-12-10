"""Drawing vs submit price integrity — stale preview must not override live chart drawing."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_preview_sync_v1 import (
    apply_authoritative_trigger_to_action_line,
    resolve_authoritative_action_line_trigger,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def price_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield


def _snap() -> LiveExchangeSnapshot:
    return LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="TEST",
        variant="B",
        long_qty=Decimal("500"),
        short_qty=Decimal("250"),
        long_avg=Decimal("0.04927"),
        short_avg=Decimal("0.04922"),
        planned_q0=Decimal("500"),
        open_orders=[],
        last_price=Decimal("0.0491"),
        mark_price=Decimal("0.0491"),
    )


def _chart_session(drawing_id: str, price: float) -> SimpleNamespace:
    drawing = SimpleNamespace(drawing_id=drawing_id, price=price)

    class _Drawings:
        def get_drawing(self, did: str):
            if did != drawing_id:
                raise KeyError(did)
            return drawing

    return SimpleNamespace(drawings=_Drawings())


def test_incident_stale_preview_yields_chart_authority(price_env):
    """Post-deploy incident: preview 0.0492 vs chart 0.04938 — submit uses chart (tick-rounded)."""
    line = {
        "sim_drawing_id": "d-d980477f653a",
        "hedge_action": "hedge_close_25",
        "live_line_ref": "ll-tp-incident",
        "trigger_price_raw": "0.049203524747857524",
        "trigger_price_exchange": "0.0492",
        "trigger_direction": "up",
    }
    ws = _chart_session("d-d980477f653a", 0.04938)
    auth = resolve_authoritative_action_line_trigger(ws, symbol="DOGEUSDT", line=line)
    assert auth["preview_stale"] is True
    assert auth["source"] == "live_chart_drawing"
    assert auth["trigger_price_exchange"] == "0.04938"
    apply_authoritative_trigger_to_action_line(line, auth)
    assert line["trigger_price_exchange"] == "0.04938"
    assert line.get("authoritative_price_source") == "live_chart_drawing"


def test_tick_normalization_is_traceable(price_env):
    line = {
        "sim_drawing_id": "d-tick",
        "hedge_action": "hedge_close_25",
        "trigger_price_exchange": "0.0492",
        "trigger_price_raw": "0.0492044",
    }
    ws = _chart_session("d-tick", 0.04920444)
    auth = resolve_authoritative_action_line_trigger(ws, symbol="DOGEUSDT", line=line)
    assert auth["source"] == "live_chart_drawing"
    assert Decimal(auth["trigger_price_exchange"]) == Decimal("0.04920")


def test_partial_tp_submit_uses_chart_not_stale_preview(price_env, monkeypatch):
    captured: list[str] = []

    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: _snap(),
    )

    def _submit_tp(prep: dict):
        body = prep.get("body") or prep
        captured.append(str(body.get("takeProfit") or ""))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"order_id": "tp-test-oid"}}

    close_line = {
        "live_line_ref": "close-25",
        "sim_drawing_id": "d-tp-submit",
        "hedge_action": "hedge_close_25",
        "trigger_direction": "up",
        "trigger_price_raw": "0.04920352",
        "trigger_price_exchange": "0.0492",
    }
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 3,
        "live_setup_id": "hlm-dogeusdt-t-live",
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04922",
                "sim_drawing_id": "d-open",
            },
            close_line,
        ],
    }
    session_doc = {
        "order_map": {"hedge-50": {"order_id": "hedge-oid", "order_link_id": "lnk-h"}},
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "hedge_target_qty": "250",
        },
    }
    ws = _chart_session("d-tp-submit", 0.04938)
    acc = MagicMock(long_qty=Decimal("500"), short_qty=Decimal("250"))

    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=preview,
        session_doc=session_doc,
        accounting=acc,
        submit_tp_fn=_submit_tp,
        chart_session=ws,
    )
    assert out["actual_exchange_writes"] == 1
    assert captured == ["0.04938"]