"""REAL BE exit overlay + confirmed leg persistence (trade generation 9 scenario, mocked transport)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from order_engine.canonical import BybitOrderManager

from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays, handle_exit_chart_event
from research_charts.hlm_live_real_exit_leg_v1 import (
    leg_is_exchange_confirmed,
    merge_worker_exit_legs,
)
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    plan_real_dynamic_exit_sync,
    should_skip_automatic_exit_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_status_v1 import enrich_hlm_status_from_real_session
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_SETUP = "hlm-dogeusdt-tg9"
_LIVE = f"{_SETUP}-live"


@pytest.fixture
def tg9_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_DEV_SIM_MODE", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.delenv("HLM_MOCK_EXECUTION", raising=False)
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    import research_charts.hlm_instrument_precision_v1 as inst

    inst._INSTRUMENT_CACHE["DOGEUSDT"] = {
        "symbol": "DOGEUSDT",
        "tick_size": "0.00001",
        "qty_step": "1",
        "min_notional": "5",
    }
    import research_charts.hlm_setup_registry_v1 as reg

    data = {_SYM: _SETUP}
    reg._registry_path().write_text(json.dumps(data), encoding="utf-8")
    yield


def _tg9_ledger() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.04842"),
        short_qty=Decimal("250"),
        short_avg=Decimal("0.04842"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.02000351"),
        funding_net=Decimal("0"),
        fill_count=9,
        ledger_revision="tg9-ledger-rev",
        data_source="WORKER",
        accounting_status="ok",
    )


def _tg9_session(*, exit_legs: dict | None = None) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 9,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": 9,
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.04842",
            "short_avg": "0.04842",
            "fees_paid": "0.02000351",
            "realized_gross_pnl": "0",
            "funding_net": "0",
            "ledger_revision": "tg9-ledger-rev",
            "position_revision": "tg9-pos-rev",
            "fill_count": 9,
        },
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "250", "hedge_state": "HEDGE_FILLED"},
        "exit_legs": dict(exit_legs or {}),
    }


class _Tg9OM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self.tp_long = "0.04860"
        self.sl_short = "0.04858"
        self.posts: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.posts.append(data)
            idx = int(data.get("positionIdx") or 0)
            if idx == 1 and data.get("takeProfit"):
                self.tp_long = str(data["takeProfit"])
            if idx == 2 and data.get("stopLoss"):
                self.sl_short = str(data["stopLoss"])
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol).upper()
        return [
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": "500",
                    "avgPrice": "0.04842",
                    "takeProfit": self.tp_long,
                    "side": "Buy",
                }
            },
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": "250",
                    "avgPrice": "0.04842",
                    "stopLoss": self.sl_short,
                    "side": "Sell",
                }
            },
        ]

    def fetch_positions_direct(self, symbol, timeout=5):
        return self.fetch_positions(symbol)

    def fetch_open_orders(self, symbol, category="linear"):
        return []

    def fetch_open_orders_direct(self, symbol, order_filter="Order", timeout=5):
        return []


def _executor(om: _Tg9OM):
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    return HlmLiveRealExecutor(order_manager=om)


def test_tg9_sync_persists_both_confirmed_legs(tg9_env):
    session = _tg9_session()
    ledger = _tg9_ledger()
    save_real_session(session)
    preview = {"strategy": {"entry_type": "Market", "planned_long_qty": "500"}}
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    om = _Tg9OM()
    ex = _executor(om)

    def _reconcile(*, symbol: str, **_: object) -> dict:
        sym = str(symbol).upper()
        return {"ok": True, "positions": {"symbol": sym, "long": om.fetch_positions(sym)[:1], "short": om.fetch_positions(sym)[1:]}}

    ex.reconcile_positions = _reconcile  # type: ignore[method-assign]
    with patch("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", return_value=True), patch(
        "research_charts.hlm_live_real_execution_v1.real_execution_armed",
        return_value=True,
    ), patch(
        "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
        return_value={"authorized": True, "enforcement": "off", "gate": {}},
    ), patch(
        "research_charts.hlm_exit_execution_gate_v1.assert_exit_exchange_writes_forbidden",
        lambda: None,
    ), patch(
        "research_charts.hlm_live_p6_real_gate_v1.assert_p6_exchange_writes_forbidden",
        lambda: None,
    ), patch(
        "research_charts.hlm_exchange_write_guard_v1.assert_hlm_exchange_write_allowed",
        lambda **k: None,
    ):
        out = sync_dynamic_exits_to_real_exchange(
            symbol=_SYM,
            setup_id=_SETUP,
            accounting=prep["accounting"],
            position_snapshot=None,
            existing_legs={},
            live_setup_id=_LIVE,
            executor=ex,
            exit_levels=prep.get("exit_levels"),
            sync_plan=prep.get("sync_plan"),
            skip_automatic_sync=prep.get("skip_automatic_sync"),
            skip_reason=prep.get("skip_reason"),
            composite_exit_revision=prep.get("composite_exit_revision"),
            session_doc=session,
            open_orders=[],
            open_orders_snapshot_ok=True,
            preview=preview,
        )
    assert out.get("ok")
    assert len(om.posts) == 2
    merged = merge_worker_exit_legs(
        {},
        out,
        symbol=_SYM,
        session_doc=session,
        accounting=prep["accounting"],
        exit_levels=prep.get("exit_levels"),
        composite_exit_revision=prep.get("composite_exit_revision"),
        executor=ex,
    )
    save_real_session({**session, "exit_legs": merged})
    loaded = load_real_session(_SYM, _LIVE) or {}
    legs = loaded.get("exit_legs") or {}
    sync = prep.get("sync_plan") or {}
    dl007 = (sync.get("approved_decisions") or {}).get("DL-007") or {}
    long_want = str(dl007.get("long_tp_price"))
    short_want = str(dl007.get("short_sl_price"))
    assert leg_is_exchange_confirmed(legs.get("long_tp"))
    assert leg_is_exchange_confirmed(legs.get("short_sl"))
    assert Decimal(str(legs["long_tp"]["confirmed_price"])) == Decimal(long_want)
    assert Decimal(str(legs["short_sl"]["confirmed_price"])) == Decimal(short_want)


def test_tg9_chart_and_status_payloads(tg9_env, monkeypatch):
    session = _tg9_session(
        exit_legs={
            "long_tp": {
                "confirmed_price": "0.04860",
                "exchange_confirmed_price": "0.04860",
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
                "position_idx": 1,
            },
            "short_sl": {
                "confirmed_price": "0.04858",
                "exchange_confirmed_price": "0.04858",
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
                "position_idx": 2,
            },
        }
    )
    save_real_session(session)
    ws = SimpleNamespace(symbol=_SYM, snapshot=lambda: {"overlays": []})
    monkeypatch.setattr(
        "research_charts.hlm_hedge_service_v1.hlm_status",
        lambda *a, **k: {"hedge_setup_id": _SETUP, "symbol": _SYM, "mode": "REAL_ACTIVE"},
    )
    overlays = append_hlm_exit_overlays([], _SYM, ws)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind"): o for o in overlays}
    assert "combined_be" in kinds
    assert kinds["long_tp"]["price"] == pytest.approx(0.04860)
    assert kinds["short_sl"]["price"] == pytest.approx(0.04858)
    assert kinds["long_tp"]["metadata"]["draggable"] is True
    assert kinds["short_sl"]["metadata"]["draggable"] is True
    assert kinds["long_tp"]["id"] == overlay_id(_SETUP, "long_tp")
    assert kinds["short_sl"]["id"] == overlay_id(_SETUP, "short_sl")
    assert "short_entry_real" in kinds
    short_row = kinds["short_entry_real"]
    assert short_row["metadata"]["position_qty"] == "250"
    assert short_row["axis_price_label"] == "0.04842"

    from research_charts.hlm_combined_be_v1 import compute_combined_be

    expected_be = compute_combined_be(_tg9_ledger(), None, calculated_at="real").to_dict()["price"]
    status = enrich_hlm_status_from_real_session(
        {"symbol": _SYM, "hedge_setup_id": _SETUP, "position": {}, "pnl": {}},
        _SYM,
        session,
        lines=[],
    )
    assert status["combined_be"]["price"] == expected_be
    assert status["pnl"]["break_even"] == expected_be
    assert status["exit_levels"]["long_tp_price"] == "0.04860"
    assert status["exit_orders"]["legs"]["short_sl"]["confirmed_price"] == "0.04858"


def test_independent_native_exit_drag_paths(tg9_env):
    from research_charts.hlm_exit_trading_stop_v1 import (
        build_e1_full_long_tp_trading_stop,
        build_e2_full_short_sl_trading_stop,
    )

    om = _Tg9OM()
    ex = _executor(om)
    with patch("research_charts.hlm_live_real_execution_v1.real_execution_armed", return_value=True), patch(
        "research_charts.hlm_exit_execution_gate_v1.assert_exit_exchange_writes_forbidden",
        lambda: None,
    ), patch(
        "research_charts.hlm_exchange_write_guard_v1.assert_hlm_exchange_write_allowed",
        lambda **k: None,
    ), patch(
        "research_charts.hlm_live_p6_real_gate_v1.assert_p6_exchange_writes_forbidden",
        lambda: None,
    ), patch(
        "hlm.execution.real_executor_helpers.blocked_by_exchange_write_guard",
        return_value=None,
    ):
        long_prep = build_e1_full_long_tp_trading_stop(
            symbol=_SYM, setup_id=_SETUP, take_profit=Decimal("0.04865")
        )
        long_out = ex.submit_trading_stop_prep(long_prep, symbol=_SYM, setup_id=_SETUP)
        assert long_out.get("ok")
        assert om.posts[-1]["positionIdx"] == 1
        assert om.tp_long == "0.04865"
        assert om.sl_short == "0.04858"
        short_prep = build_e2_full_short_sl_trading_stop(
            symbol=_SYM,
            setup_id=_SETUP,
            short_qty=Decimal("250"),
            stop_loss=Decimal("0.04855"),
        )
        short_out = ex.submit_trading_stop_prep(short_prep, symbol=_SYM, setup_id=_SETUP)
        assert short_out.get("ok")
        assert om.posts[-1]["positionIdx"] == 2
        assert om.tp_long == "0.04865"
        assert om.sl_short == "0.04855"


def test_manual_overrides_survive_worker_refresh_plan(tg9_env):
    ledger = _tg9_ledger()
    session = _tg9_session(
        exit_legs={
            "long_tp": {
                "confirmed_price": "0.04865",
                "exchange_confirmed_price": "0.04865",
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
            },
            "short_sl": {
                "confirmed_price": "0.04855",
                "exchange_confirmed_price": "0.04855",
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
            },
        }
    )
    session["manual_exit_overrides"] = {"long_tp": "0.04865", "short_sl": "0.04855"}
    preview = {"strategy": {"entry_type": "Market"}}
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=session["exit_legs"],
    )
    from research_charts.hlm_combined_be_v1 import compute_combined_be

    be = compute_combined_be(ledger, None, calculated_at="real")
    prep["composite_exit_revision"]
    session["applied_exit_revision"] = prep["composite_exit_revision"]
    skip, _ = should_skip_automatic_exit_sync(
        session_doc=session,
        accounting=ledger,
        be=be,
        exit_levels=prep.get("exit_levels") or {},
        sync_plan=prep.get("sync_plan") or {},
        existing_legs=session["exit_legs"],
    )
    assert skip is True
    assert prep["exit_levels"]["long_tp_price"] == "0.04865"
    assert prep["exit_levels"]["short_sl_price"] == "0.04855"


def test_unconfirmed_targets_not_draggable_overlays(tg9_env, monkeypatch):
    session = _tg9_session(exit_legs={"long_tp": {"confirmation_status": "api_ack_pending_rest"}})
    save_real_session(session)
    ws = SimpleNamespace(symbol=_SYM, snapshot=lambda: {"overlays": []})
    monkeypatch.setattr(
        "research_charts.hlm_hedge_service_v1.hlm_status",
        lambda *a, **k: {"hedge_setup_id": _SETUP, "symbol": _SYM},
    )
    overlays = append_hlm_exit_overlays([], _SYM, ws)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in overlays}
    assert "long_tp" not in kinds
    assert "combined_be" in kinds


def test_short_flat_removes_short_overlays(tg9_env, monkeypatch):
    session = _tg9_session(
        exit_legs={
            "long_tp": {
                "confirmed_price": "0.04860",
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
            }
        }
    )
    session["confirmed_position_snapshot"]["short_qty"] = "0"
    session["hedge_lifecycle_p1hfg"]["hedge_cum_filled_qty"] = "0"
    save_real_session(session)
    ws = SimpleNamespace(symbol=_SYM, snapshot=lambda: {"overlays": []})
    monkeypatch.setattr(
        "research_charts.hlm_hedge_service_v1.hlm_status",
        lambda *a, **k: {"hedge_setup_id": _SETUP, "symbol": _SYM},
    )
    overlays = append_hlm_exit_overlays([], _SYM, ws)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in overlays}
    assert "short_sl" not in kinds
    assert "short_entry_real" not in kinds
    assert "long_tp" in kinds