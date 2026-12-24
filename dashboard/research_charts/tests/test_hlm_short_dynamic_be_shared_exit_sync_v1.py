"""SHORT-primary shared dynamic BE REAL sync (mock transport, full production chain)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import patch

import pytest

from research_charts.hlm_exit_state_v1 import HlmExitLevelState, save_exit_state
from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    arm_dynamic_exits_on_session,
    direction_profile_for_real,
    plan_real_dynamic_exit_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed, merge_worker_exit_legs
from research_charts.hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_service_v1 import live_real_exit_drag
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from hlm.core.direction.profile import SHORT_PRIMARY_PROFILE

_SYM = "DOGEUSDT"
_SETUP = "hlm-short-dbe"
_LIVE = f"{_SETUP}-live"


class _ShortDynamicBeOM:
    def __init__(self) -> None:
        self.posts: list[dict] = []
        self.market_closes: list[dict] = []
        self.qty_short = "500"
        self.qty_long = "250"
        self._short_tp = ""
        self._long_sl = ""

    def place_reduce_market_order(self, *, symbol, side, qty, position_idx, order_link_id=None):
        self.market_closes.append(
            {
                "symbol": str(symbol).upper(),
                "side": side,
                "qty": str(qty),
                "positionIdx": int(position_idx),
                "orderLinkId": order_link_id,
                "reduceOnly": True,
            }
        )
        return {
            "retCode": 0,
            "retMsg": "OK",
            "result": {"orderId": f"mock-{len(self.market_closes)}", "orderLinkId": order_link_id},
        }

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.posts.append(data)
            idx = int(data.get("positionIdx") or 0)
            if idx == 2 and data.get("takeProfit"):
                self._short_tp = str(data["takeProfit"])
            if idx == 1 and data.get("stopLoss"):
                self._long_sl = str(data["stopLoss"])
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol).upper()
        return [
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": self.qty_short,
                    "avgPrice": "0.046",
                    "takeProfit": self._short_tp,
                    "side": "Sell",
                }
            },
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": self.qty_long,
                    "avgPrice": "0.046",
                    "stopLoss": self._long_sl,
                    "side": "Buy",
                }
            },
        ]

    def fetch_positions_direct(self, symbol, timeout=5):
        return self.fetch_positions(symbol)

    def fetch_open_orders(self, symbol, category="linear"):
        return []

    def fetch_open_orders_direct(self, symbol, order_filter="Order", timeout=5):
        return []

    def set_full_position_trading_stop(
        self,
        *,
        symbol: str,
        position_idx: int,
        take_profit=None,
        stop_loss=None,
        trigger_by: str = "LastPrice",
    ):
        import json as _json

        body = {
            "category": "linear",
            "symbol": str(symbol).upper(),
            "positionIdx": int(position_idx),
            "tpslMode": "Full",
        }
        if take_profit not in (None, ""):
            body["takeProfit"] = str(take_profit)
        if stop_loss not in (None, ""):
            body["stopLoss"] = str(stop_loss)
        return self._post("/v5/position/trading-stop", _json.dumps(body))


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_DEV_SIM_MODE", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    import research_charts.hlm_setup_registry_v1 as reg
    import research_charts.hlm_instrument_precision_v1 as inst

    reg._registry_path().write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    inst._INSTRUMENT_CACHE[_SYM] = {
        "symbol": _SYM,
        "tick_size": "0.00001",
        "qty_step": "1",
        "min_notional": "5",
    }
    yield


def _ledger_hedged() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("250"),
        long_avg=Decimal("0.046"),
        short_qty=Decimal("500"),
        short_avg=Decimal("0.046"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.02"),
        funding_net=Decimal("0"),
        fill_count=8,
        ledger_revision="short-dbe-rev",
        data_source="WORKER",
        accounting_status="ok",
    )


def _session_pre_arm() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "primary_side": "short",
        "trade_generation": 8,
        "real_session_active": True,
        "dynamic_exits_armed": False,
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 8,
            "long_qty": "250",
            "short_qty": "500",
            "long_avg": "0.046",
            "short_avg": "0.046",
            "ledger_revision": "short-dbe-rev",
            "position_revision": "short-dbe-pos",
            "fill_count": 8,
        },
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "250", "hedge_state": "HEDGE_FILLED"},
        "exit_legs": {},
    }


def _executor(om: _ShortDynamicBeOM):
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    return HlmLiveRealExecutor(order_manager=om)


class SimpleFill:
    action = "HEDGE_OPEN_50"


def _armed_session() -> dict:
    s = _session_pre_arm()
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            long_tp_price=None,
            short_sl_price=None,
            applied_revision=None,
            short_tp_price=Decimal("0.04700"),
            long_sl_price=None,
            dynamic_exits_armed=True,
        )
    )
    arm_dynamic_exits_on_session(s, fills=[SimpleFill()])
    return s


def test_no_dynamic_be_plan_before_hedge_arm(env):
    ledger = _ledger_hedged()
    ledger_pre = HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("0"),
        long_avg=None,
        short_qty=Decimal("500"),
        short_avg=Decimal("0.046"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.01"),
        funding_net=Decimal("0"),
        fill_count=3,
        ledger_revision="pre-hedge",
        data_source="WORKER",
        accounting_status="ok",
    )
    plan = plan_dynamic_be_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger_pre,
        position_snapshot=None,
        calculated_at="real",
        exit_levels={"exit_phase": "dynamic"},
        existing_legs={},
        profile=SHORT_PRIMARY_PROFILE,
    )
    assert plan.get("status") == "PREPARED"
    assert "short_tp" in (plan.get("legs") or {})
    assert "long_sl" not in (plan.get("legs") or {})


def test_short_dynamic_be_sync_both_legs_exchange_confirmed(env):
    session = _armed_session()
    save_real_session(session)
    ledger = _ledger_hedged()
    preview = {"strategy": {"primary_side": "short", "entry_type": "Market"}}
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep.get("ok")
    profile = direction_profile_for_real(session, preview)
    assert profile.is_short_primary()
    om = _ShortDynamicBeOM()
    ex = _executor(om)

    def _reconcile(*, symbol: str, **_: object) -> dict:
        sym = str(symbol).upper()
        return {
            "ok": True,
            "positions": {"symbol": sym, "long": om.fetch_positions(sym)[1:2], "short": om.fetch_positions(sym)[:1]},
        }

    ex.reconcile_positions = _reconcile  # type: ignore[method-assign]
    patches = (
        patch("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", return_value=True),
        patch("research_charts.hlm_live_real_execution_v1.real_execution_armed", return_value=True),
        patch(
            "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
            return_value={"authorized": True, "enforcement": "off"},
        ),
        patch("research_charts.hlm_exit_execution_gate_v1.assert_exit_exchange_writes_forbidden", lambda: None),
        patch("research_charts.hlm_live_p6_real_gate_v1.assert_p6_exchange_writes_forbidden", lambda: None),
        patch("research_charts.hlm_exchange_write_guard_v1.assert_hlm_exchange_write_allowed", lambda **k: None),
    )
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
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
    tp_idx = [p for p in om.posts if p.get("takeProfit")]
    sl_idx = [p for p in om.posts if p.get("stopLoss")]
    assert len(tp_idx) == 1 and int(tp_idx[0]["positionIdx"]) == 2
    assert len(sl_idx) == 1 and int(sl_idx[0]["positionIdx"]) == 1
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
    save_real_session({**session, "exit_legs": merged, "dynamic_exits_armed": True})
    loaded = load_real_session(_SYM, _LIVE) or {}
    legs = loaded.get("exit_legs") or {}
    assert leg_is_exchange_confirmed(legs.get("short_tp"))
    assert leg_is_exchange_confirmed(legs.get("long_sl"))


def test_short_overlay_kinds_and_service_drag_allowlist(env, monkeypatch):
    session = _armed_session()
    session["exit_legs"] = {
        "short_tp": {
            "confirmed_price": "0.04550",
            "exchange_confirmed_price": "0.04550",
            "confirmation_status": "exchange_confirmed",
            "ws_confirmed": True,
            "position_idx": 2,
        },
        "long_sl": {
            "confirmed_price": "0.04540",
            "exchange_confirmed_price": "0.04540",
            "confirmation_status": "exchange_confirmed",
            "ws_confirmed": True,
            "position_idx": 1,
        },
    }
    save_real_session(session)
    rows = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=session)
    kinds = {(r.get("metadata") or {}).get("hlm_exit_kind") for r in rows}
    assert "short_tp" in kinds
    assert "long_sl" in kinds
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda *a, **k: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1.require_live_preview_enabled",
        lambda: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: type(
            "S",
            (),
            {
                "execute_exit_drag": lambda self, **kw: {
                    "ok": True,
                    "leg": kw.get("leg"),
                    "actual_exchange_writes": 0,
                }
            },
        )(),
    )
    out_tp = live_real_exit_drag({"symbol": _SYM, "live_setup_id": _LIVE, "leg": "short_tp", "price": "0.04560"})
    out_sl = live_real_exit_drag({"symbol": _SYM, "live_setup_id": _LIVE, "leg": "long_sl", "price": "0.04530"})
    assert out_tp.get("ok") and out_tp.get("leg") == "short_tp"
    assert out_sl.get("ok") and out_sl.get("leg") == "long_sl"
    from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

    with pytest.raises(HlmHedgeValidationError):
        live_real_exit_drag({"symbol": _SYM, "live_setup_id": _LIVE, "leg": "long_tp", "price": "1"})


def test_short_dynamic_be_chart_dispatch_static_chain():
    from pathlib import Path

    dash = Path(__file__).resolve().parents[2]
    chart = (dash / "static/research_trp/chart.js").read_text(encoding="utf-8")
    rc = (dash / "static/js/research/research_charts.js").read_text(encoding="utf-8")
    assert 'row.kind === "short_tp"' in chart
    assert 'row.kind === "long_sl"' in chart
    assert 'indexOf(":short_tp")' in rc
    assert 'exitKind = "short_tp"' in rc
    assert 'exitKind = "long_sl"' in rc
    assert "REAL SHORT TP" in rc
    assert "REAL LONG SL" in rc


def test_short_exit_overlay_ids_parse_for_chart_dispatch():
    from research_charts.hlm_exit_overlays_v1 import overlay_id
    from research_charts.hlm_exit_service_v1 import _parse_exit_overlay_id

    assert _parse_exit_overlay_id(overlay_id(_SETUP, "short_tp")) == (_SETUP, "short_tp")
    assert _parse_exit_overlay_id(overlay_id(_SETUP, "long_sl")) == (_SETUP, "long_sl")


def test_short_exit_handle_exit_chart_event_real_drag_and_rollback(env, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch

    from research_charts.hlm_exit_overlays_v1 import overlay_id
    from research_charts.hlm_exit_service_v1 import handle_exit_chart_event
    from research_charts.hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            long_tp_price=None,
            short_sl_price=None,
            short_tp_price=Decimal("0.04550"),
            long_sl_price=Decimal("0.04540"),
            applied_revision="rev-1",
            dynamic_exits_armed=True,
        )
    )
    session = _armed_session()
    session["exit_legs"] = {
        "short_tp": {
            "confirmed_price": "0.04550",
            "exchange_confirmed_price": "0.04550",
            "confirmation_status": "exchange_confirmed",
        },
        "long_sl": {
            "confirmed_price": "0.04540",
            "exchange_confirmed_price": "0.04540",
            "confirmation_status": "exchange_confirmed",
        },
    }
    save_real_session(session)
    st = {
        "symbol": _SYM,
        "hedge_setup_id": _SETUP,
        "combined_be": {"price": "0.04545", "calculation_status": "ok"},
    }
    monkeypatch.setattr("research_charts.hlm_hedge_service_v1.hlm_status", lambda *a, **k: st)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.hlm_dev.sim_mode_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1._short_open", lambda status: True)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1._be_unavailable", lambda status: False)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.exit_orders_enabled", lambda: False)
    monkeypatch.setattr(
        "research_charts.hlm_exit_service_v1.sync_exit_levels",
        lambda status: {**status, "exit_levels": dict(status.get("exit_levels") or {})},
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.real_session_active", lambda *a, **k: True)
    ws = SimpleNamespace(symbol=_SYM)
    ws.snapshot = lambda: {"symbol": _SYM}
    drag_calls: list[dict] = []

    def _fake_drag(body: dict) -> dict:
        drag_calls.append(dict(body))
        leg = str(body.get("leg") or "")
        if leg == "short_tp":
            return {
                "ok": False,
                "exchange_succeeded": False,
                "error": "exchange_rejected",
                "revert_price": "0.04550",
            }
        return {"ok": True, "exchange_succeeded": True, "leg": leg}

    with patch("research_charts.hlm_live_service_v1.live_real_exit_drag", side_effect=_fake_drag):
        out = handle_exit_chart_event(
            ws,
            {
                "type": "drag",
                "overlay_id": overlay_id(_SETUP, "short_tp"),
                "price": "0.04560",
                "symbol": _SYM,
            },
        )
    assert out.get("success") is False
    assert out.get("chart_rollback") is True
    assert out.get("revert_price") == "0.04550"
    state = load_exit_state(_SETUP, symbol=_SYM)
    assert state is not None
    assert format(state.short_tp_price, "f") in ("0.04550", "0.0455")
    assert drag_calls[0]["leg"] == "short_tp"
    assert Decimal(str(drag_calls[0]["price"])) == Decimal("0.04560")

    with patch("research_charts.hlm_live_service_v1.live_real_exit_drag", side_effect=_fake_drag):
        ok_out = handle_exit_chart_event(
            ws,
            {
                "type": "drag",
                "overlay_id": overlay_id(_SETUP, "long_sl"),
                "price": "0.04530",
                "symbol": _SYM,
            },
        )
    assert ok_out.get("success") is True
    state2 = load_exit_state(_SETUP, symbol=_SYM)
    assert state2 is not None
    assert state2.long_sl_price == Decimal("0.04530")
    assert state2.short_tp_price == Decimal("0.04550")

# ---------------------------------------------------------------------------
# Category B — binding functional acceptance (§5.14): only exchange transport
# mocked; production authorization/coordinator/write-boundary/reconciliation/
# fill-evidence/closure/cleanup execute. No safety-gate patches.
# ---------------------------------------------------------------------------


@pytest.fixture
def env_b(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    # Enforcement AFTER isolation (isolation resets it to 0).
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.delenv("HLM_DIAGNOSTIC_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    import research_charts.hlm_setup_registry_v1 as reg
    import research_charts.hlm_instrument_precision_v1 as inst

    reg._registry_path().write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    inst._INSTRUMENT_CACHE[_SYM] = {
        "symbol": _SYM,
        "tick_size": "0.00001",
        "qty_step": "1",
        "min_notional": "5",
    }
    yield


def _pa_b(*, long_qty: str, short_qty: str, gen: int = 8) -> dict:
    from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import with_positions_read_for_tests

    long_rows = (
        [{"info": {"symbol": _SYM, "positionIdx": 1, "size": long_qty, "avgPrice": "0.046", "side": "Buy"}}]
        if Decimal(long_qty) > 0
        else []
    )
    short_rows = (
        [{"info": {"symbol": _SYM, "positionIdx": 2, "size": short_qty, "avgPrice": "0.046", "side": "Sell"}}]
        if Decimal(short_qty) > 0
        else []
    )
    reconcile = with_positions_read_for_tests(
        {"ok": True, "positions": {"ok": True, "long": long_rows, "short": short_rows}}
    )
    return ingest_rest_reconcile(
        symbol=_SYM, live_setup_id=_LIVE, trade_generation=gen, reconcile=reconcile
    )


def _legs_b(tp_leg: str, sl_leg: str, *, tp_px: str, sl_px: str, gen: int = 8) -> dict:
    def _row(leg: str, px: str, idx: int) -> dict:
        return {
            "leg": leg,
            "exchange_confirmed_price": px,
            "confirmed_price": px,
            "confirmation_status": "exchange_confirmed",
            "ws_confirmed": True,
            "position_idx": idx,
            "trade_generation": gen,
            "live_setup_id": _LIVE,
            # §5.16: legs are native-bound (production bind output shape).
            "order_id": f"b-{leg}-order",
            "native_order_bound": True,
            "native_exit_bind_pending": False,
        }

    return {tp_leg: _row(tp_leg, tp_px, 2 if tp_leg == "short_tp" else 1), sl_leg: _row(sl_leg, sl_px, 1 if sl_leg == "long_sl" else 2)}


def _session_b_short(*, long_qty: str, short_qty: str, legs: dict) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "primary_side": "short",
        "trade_generation": 8,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "position_authority": _pa_b(long_qty=long_qty, short_qty=short_qty),
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 8,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "ledger_revision": "short-dbe-rev",
            "position_revision": "short-dbe-pos",
            "fill_count": 8,
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "250",
            "first_tp_done": True,
        },
        "exit_legs": legs,
    }


def _bfill(eid: str, oid: str, side: str, idx: int, action: str, qty: str):
    from research_charts.hlm_setup_ledger_v1 import HlmSetupFill

    return HlmSetupFill(
        hedge_setup_id=_SETUP, symbol=_SYM, execution_id=eid, order_id=oid,
        order_link_id=None, timestamp="1", side=side, position_idx=idx,
        action=action, qty=Decimal(qty), fill_price=Decimal("0.046"),
        fee=Decimal("0"), fee_currency="USDT", data_source="WORKER",
    )


def _ledger_b(*, long_qty: str, short_qty: str) -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal(long_qty),
        long_avg=Decimal("0.046") if Decimal(long_qty) > 0 else None,
        short_qty=Decimal(short_qty),
        short_avg=Decimal("0.046") if Decimal(short_qty) > 0 else None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.02"),
        funding_net=Decimal("0"),
        fill_count=9,
        ledger_revision="short-dbe-rev",
        data_source="WORKER",
        accounting_status="ok",
    )


def test_b_short_tp_fill_dl007_closes_only_long_hedge(env_b):
    from decimal import Decimal as _Dec

    from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick
    from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
    from research_charts.hlm_long_exit_evidence_v1 import (
        clear_long_exit_evidence_store,
        record_ws_long_entry_fill,
        record_ws_long_exit_fill,
    )

    clear_long_exit_evidence_store()
    om = _ShortDynamicBeOM()
    ex = _executor(om)
    legs = _legs_b("short_tp", "long_sl", tp_px="0.04550", sl_px="0.04530")
    session = _session_b_short(long_qty="250", short_qty="0", legs=legs)
    bind_manual_override_meta(session, leg="short_tp", price="0.04560")
    ledger = _ledger_b(long_qty="250", short_qty="0")
    preview = {"primary_side": "short", "live_setup_id": _LIVE, "strategy": {"primary_side": "short"}}
    fills_b = [
        _bfill("b-exec-open", "b-open-order", "Sell", 2, "MAIN_SHORT_OPEN", "500"),
        _bfill("b-exec-hedge-open", "b-hedge-order", "Buy", 1, "HEDGE_OPEN_50", "250"),
        _bfill("b-exec-tp-1", "b-short_tp-order", "Buy", 2, "MAIN_SHORT_CLOSE", "500"),
    ]
    out = process_full_trade_be_closure_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_SETUP,
        session_doc=session,
        ledger=ledger,
        executor=ex,
        preview=preview,
        open_orders=[],
        open_orders_snapshot_ok=True,
        applied_execution_ids=["b-exec-tp-1"],
        applied_fill_orders=[("b-exec-tp-1", "b-short_tp-order")],
        ledger_fills=fills_b,
    )
    assert out.get("closure_scenario") == "short_exit_long_remainder"
    plan = out.get("dl007_plan") or {}
    assert plan.get("status") == "ARMED", out
    close_plan = plan.get("close_plan") or {}
    assert close_plan.get("leg") == "long_remainder"
    assert int(close_plan.get("positionIdx") or 0) == 1
    assert str(close_plan.get("qty")) == "250"
    assert len(om.market_closes) == 1
    close = om.market_closes[0]
    assert close["side"] == "Sell" and close["positionIdx"] == 1 and close["reduceOnly"] is True
    assert close["qty"] == "250.0"
    assert out.get("setup_completed") is False
    # Confirmed TP leg + manual override preserved by closure (no primary close).
    assert (session.get("exit_legs") or {}).get("short_tp")
    assert (session.get("manual_exit_overrides") or {}).get("short_tp") == "0.04560"
    assert all(c["positionIdx"] == 1 for c in om.market_closes)

    # DL007 fill applied -> both flat. Record production fill evidence, then
    # terminal cleanup executes through the same production tick.
    record_ws_long_entry_fill(
        symbol=_SYM, live_setup_id=_LIVE, trade_generation=8,
        exec_id="b-exec-hedge-open", entry_qty=_Dec("250"),
    )
    record_ws_long_exit_fill(
        symbol=_SYM, live_setup_id=_LIVE, trade_generation=8,
        exec_id="b-exec-dl007-1", exit_qty=_Dec("250"), long_qty_before=_Dec("250"),
    )
    session["position_authority"] = _pa_b(long_qty="0", short_qty="0")
    session["confirmed_position_snapshot"] = {
        "status": "confirmed", "trade_generation": 8,
        "long_qty": "0", "short_qty": "0",
        "ledger_revision": "short-dbe-rev", "position_revision": "short-dbe-pos2",
        "fill_count": 10,
    }
    fills_b = fills_b + [
        _bfill("b-exec-dl007-1", "mock-1", "Sell", 1, "HEDGE_FINAL_CLOSE", "250"),
    ]
    out2 = process_full_trade_be_closure_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_SETUP,
        session_doc=session,
        ledger=_ledger_b(long_qty="0", short_qty="0"),
        executor=ex,
        preview=preview,
        open_orders=[],
        open_orders_snapshot_ok=True,
        applied_execution_ids=["b-exec-dl007-1"],
        applied_fill_orders=[("b-exec-dl007-1", "mock-1")],
        ledger_fills=fills_b,
    )
    assert out2.get("closure_scenario") == "both_flat"
    assert out2.get("exit_bindings_cleared") is True
    assert not (session.get("exit_legs") or {})
    assert len(om.market_closes) == 1  # no further exchange writes


def test_b_short_hedge_sl_fill_preserves_primary_and_tp(env_b):
    from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick
    from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta

    om = _ShortDynamicBeOM()
    ex = _executor(om)
    legs = _legs_b("short_tp", "long_sl", tp_px="0.04550", sl_px="0.04530")
    session = _session_b_short(long_qty="0", short_qty="500", legs=legs)
    bind_manual_override_meta(session, leg="short_tp", price="0.04560")
    fills_b = [
        _bfill("b-exec-open", "b-open-order", "Sell", 2, "MAIN_SHORT_OPEN", "500"),
        _bfill("b-exec-hedge-open", "b-hedge-order", "Buy", 1, "HEDGE_OPEN_50", "250"),
        _bfill("b-exec-sl-1", "b-long_sl-order", "Sell", 1, "HEDGE_FINAL_CLOSE", "250"),
    ]
    out = process_full_trade_be_closure_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_SETUP,
        session_doc=session,
        ledger=_ledger_b(long_qty="0", short_qty="500"),
        executor=ex,
        preview={"primary_side": "short", "live_setup_id": _LIVE},
        open_orders=[],
        open_orders_snapshot_ok=True,
        applied_execution_ids=["b-exec-sl-1"],
        applied_fill_orders=[("b-exec-sl-1", "b-long_sl-order")],
        ledger_fills=fills_b,
    )
    assert out.get("closure_scenario") == "long_exit_short_remainder"
    assert out.get("reason") == "long_sl_filled_short_tp_preserved"
    assert out.get("long_sl_cleared") is True
    legs_after = session.get("exit_legs") or {}
    assert "long_sl" not in legs_after
    assert legs_after.get("short_tp", {}).get("confirmed_price") == "0.04560"
    assert (session.get("manual_exit_overrides") or {}).get("short_tp") == "0.04560"
    assert session.get("opening_writes_blocked") is True
    assert om.market_closes == [] and om.posts == []
    # Repeat tick: retained primary/TP/override still intact, no writes.
    process_full_trade_be_closure_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_SETUP,
        session_doc=session,
        ledger=_ledger_b(long_qty="0", short_qty="500"),
        executor=ex,
        preview={"primary_side": "short", "live_setup_id": _LIVE},
        open_orders=[],
        open_orders_snapshot_ok=True,
        applied_execution_ids=[],
    )
    assert (session.get("exit_legs") or {}).get("short_tp")
    assert (session.get("manual_exit_overrides") or {}).get("short_tp") == "0.04560"
    assert om.market_closes == []


def test_b_long_parity_terminal_directions(env_b):
    from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick
    from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta

    om = _ShortDynamicBeOM()
    ex = _executor(om)
    # LONG primary TP fill -> DL007 closes only SHORT hedge remainder.
    session_long = _session_b_short(long_qty="0", short_qty="250", legs=_legs_b("long_tp", "short_sl", tp_px="0.04700", sl_px="0.04530"))
    session_long["primary_side"] = "long"
    session_long["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1", "hedge_state": "HEDGE_FILLED",
        "hedge_cum_filled_qty": "250", "first_tp_done": True,
    }
    fills_long = [
        _bfill("b-exec-lopen", "b-lopen-order", "Buy", 1, "MAIN_LONG_OPEN", "500"),
        _bfill("b-exec-lhedge", "b-lhedge-order", "Sell", 2, "HEDGE_OPEN_50", "250"),
        _bfill("b-exec-long-tp-1", "b-long_tp-order", "Sell", 1, "MAIN_LONG_CLOSE", "500"),
    ]
    out = process_full_trade_be_closure_tick(
        symbol=_SYM, live_setup_id=_LIVE, setup_id=_SETUP,
        session_doc=session_long, ledger=_ledger_b(long_qty="0", short_qty="250"),
        executor=ex, preview={"primary_side": "long", "live_setup_id": _LIVE},
        open_orders=[], open_orders_snapshot_ok=True,
        applied_execution_ids=["b-exec-long-tp-1"],
        applied_fill_orders=[("b-exec-long-tp-1", "b-long_tp-order")],
        ledger_fills=fills_long,
    )
    assert ((out.get("dl007_plan") or {}).get("close_plan") or {}).get("leg") == "short_remainder"
    assert int(((out.get("dl007_plan") or {}).get("close_plan") or {}).get("positionIdx") or 0) == 2
    assert om.market_closes and om.market_closes[-1]["side"] == "Buy" and om.market_closes[-1]["positionIdx"] == 2

    # LONG hedge SL fill -> only short_sl retired, long_tp + override preserved.
    session_long2 = _session_b_short(long_qty="500", short_qty="0", legs=_legs_b("long_tp", "short_sl", tp_px="0.04700", sl_px="0.04530"))
    session_long2["primary_side"] = "long"
    bind_manual_override_meta(session_long2, leg="long_tp", price="0.04710")
    closes_before = len(om.market_closes)
    fills_long2 = [
        _bfill("b-exec-lopen", "b-lopen-order", "Buy", 1, "MAIN_LONG_OPEN", "500"),
        _bfill("b-exec-lhedge", "b-lhedge-order", "Sell", 2, "HEDGE_OPEN_50", "250"),
        _bfill("b-exec-long-sl-1", "b-short_sl-order", "Buy", 2, "HEDGE_FINAL_CLOSE", "250"),
    ]
    out2 = process_full_trade_be_closure_tick(
        symbol=_SYM, live_setup_id=_LIVE, setup_id=_SETUP,
        session_doc=session_long2, ledger=_ledger_b(long_qty="500", short_qty="0"),
        executor=ex, preview={"primary_side": "long", "live_setup_id": _LIVE},
        open_orders=[], open_orders_snapshot_ok=True,
        applied_execution_ids=["b-exec-long-sl-1"],
        applied_fill_orders=[("b-exec-long-sl-1", "b-short_sl-order")],
        ledger_fills=fills_long2,
    )
    assert out2.get("reason") == "short_sl_filled_long_tp_preserved"
    assert "short_sl" not in (session_long2.get("exit_legs") or {})
    assert (session_long2.get("exit_legs") or {}).get("long_tp", {}).get("confirmed_price") == "0.04710"
    assert (session_long2.get("manual_exit_overrides") or {}).get("long_tp") == "0.04710"
    assert len(om.market_closes) == closes_before


def test_b_two_rehedge_cycles_unique_links_one_replan_per_fill(env_b):
    from types import SimpleNamespace

    from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync as _plan_dyn
    from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
    from research_charts.hlm_live_real_exit_lifecycle_v1 import record_applied_exit_revision

    preview = {
        "primary_side": "short",
        "action_lines": [
            {"hedge_action": "hedge_close_25", "live_line_ref": "tp1", "trigger_price_exchange": "0.04400", "trigger_direction": "up"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04500", "trigger_direction": "up"},
        ],
    }
    captured: list[dict] = []

    def _submit(prep):
        captured.append(prep)
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": f"rh-{len(captured)}"}}

    def _doc(tp_ref: str, cum: str) -> dict:
        return {
            "symbol": _SYM,
            "live_setup_id": "hlm-doge-live",
            "primary_side": "short",
            "real_session_active": True,
            "accounting": {"long_qty": "200", "short_qty": "400"},
            "order_map": {tp_ref: {"hedge_action": "hedge_close_25", "order_id": f"pt-{tp_ref}", "partial_tp_qty": "100"}},
            "hedge_lifecycle_p1hfg": {
                "hedge_cum_filled_qty": cum,
                "hedge_state": "HEDGE_FILLED",
                "first_tp_done": False,
                "tp_state": "TP_ACTIVE",
                "tp_ack": True,
                "tp_submitted_qty": "100",
                "tp_order_id": f"pt-{tp_ref}",
            },
        }

    acc = SimpleNamespace(long_qty=Decimal("200"), short_qty=Decimal("400"))
    doc1 = _doc("tp1", "200")
    out1 = process_automatic_rehedge_v1(
        symbol=_SYM, live_setup_id="hlm-doge-live", session_doc=doc1,
        preview=preview, accounting=acc, executor=None, submit_rehedge_fn=_submit,
    )
    assert out1.get("skipped") is False, out1
    assert captured and captured[-1]["body"]["qty"] == "100"
    link1 = str(captured[-1].get("order_link_id") or (captured[-1].get("body") or {}).get("orderLinkId") or "")

    # Retry with identical state: no second prep (stable identity, no duplicate).
    out1r = process_automatic_rehedge_v1(
        symbol=_SYM, live_setup_id="hlm-doge-live", session_doc=doc1,
        preview=preview, accounting=acc, executor=None, submit_rehedge_fn=_submit,
    )
    assert len(captured) == 1, out1r

    # Second cycle on the SAME session: cycle-1 rehedge fill confirmed
    # (production pending-intent finalization), cum qty grows, next partial
    # TP acked/bound -> production plans cycle 2.
    from hlm.core.trading_manager.coordinator_pending_intent import finalize_pending_intent_on_fill_confirmed

    fin = finalize_pending_intent_on_fill_confirmed(
        session_doc=doc1, symbol=_SYM, live_setup_id="hlm-doge-live",
        action="RE_HEDGE_50", order_id="rh-1",
        order_link_id=link1 or None,
    )
    assert fin is not None
    doc1["preview_revision"] = 2
    doc1["order_map"] = {"tp2": {"hedge_action": "hedge_close_25", "order_id": "pt-tp2", "partial_tp_qty": "100"}}
    lc1 = doc1["hedge_lifecycle_p1hfg"]
    lc1["hedge_cum_filled_qty"] = "300"
    lc1["tp_order_id"] = "pt-tp2"
    lc1["tp_ack"] = True
    lc1["tp_submitted_qty"] = "100"
    lc1["first_tp_done"] = False
    # Fill transition (production coordination tick outcome on rehedge fill:
    # REHEDGE_ACTIVE -> REHEDGE_FILLED + rehedge_cycle_gen += 1), then the
    # next partial TP ack opens a fresh cycle (state idle again).
    lc1["rehedge_cycle_gen"] = int(lc1.get("rehedge_cycle_gen") or 0) + 1
    lc1["rehedge_state"] = ""
    from research_charts.hlm_hedge_lifecycle_v1 import persist_lifecycle

    persist_lifecycle(doc1, lc1)
    preview2 = {
        "primary_side": "short",
        "action_lines": [
            {"hedge_action": "hedge_close_25", "live_line_ref": "tp2", "trigger_price_exchange": "0.04400", "trigger_direction": "up"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04500", "trigger_direction": "up"},
        ],
    }
    out2 = process_automatic_rehedge_v1(
        symbol=_SYM, live_setup_id="hlm-doge-live", session_doc=doc1,
        preview=preview2, accounting=acc, executor=None, submit_rehedge_fn=_submit,
    )
    assert out2.get("skipped") is False, out2
    assert len(captured) == 2
    link2 = str(captured[-1].get("order_link_id") or (captured[-1].get("body") or {}).get("orderLinkId") or "")
    assert link1 and link2 and link1 != link2, (link1, link2)

    # Exactly one BE replan per relevant fill: identical inputs -> identical
    # composite revision (no spurious replan); fill-changed ledger -> new revision.
    session_b = _armed_session()
    legs = _legs_b("short_tp", "long_sl", tp_px="0.04550", sl_px="0.04530")
    prep1 = plan_real_dynamic_exit_sync(
        symbol=_SYM, setup_id=_SETUP, session_doc=session_b, preview={"primary_side": "short"},
        ledger=_ledger_hedged(), position_snapshot=None, existing_legs=legs,
    )
    assert prep1.get("ok")
    prep1b = plan_real_dynamic_exit_sync(
        symbol=_SYM, setup_id=_SETUP, session_doc=session_b, preview={"primary_side": "short"},
        ledger=_ledger_hedged(), position_snapshot=None, existing_legs=legs,
    )
    assert prep1b.get("composite_exit_revision") == prep1.get("composite_exit_revision")
    # Relevant fill: quantities + ledger/position revisions advance.
    session_b2 = {
        **session_b,
        "confirmed_position_snapshot": {
            **session_b["confirmed_position_snapshot"],
            "long_qty": "350",
            "ledger_revision": "short-dbe-rev2",
            "position_revision": "short-dbe-pos2",
            "fill_count": 10,
        },
    }
    from dataclasses import replace as _dc_replace

    ledger2 = _dc_replace(_ledger_b(long_qty="350", short_qty="500"), ledger_revision="short-dbe-rev2", fill_count=10)
    prep2 = plan_real_dynamic_exit_sync(
        symbol=_SYM, setup_id=_SETUP, session_doc=session_b2, preview={"primary_side": "short"},
        ledger=ledger2, position_snapshot=None, existing_legs=legs,
    )
    assert prep2.get("ok")
    assert prep2.get("composite_exit_revision") != prep1.get("composite_exit_revision")


def test_b_terminal_evidence_negatives(env_b):
    """§5.16: flatness/alone, foreign pairs and partial TP fills never dispatch."""
    from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick

    om = _ShortDynamicBeOM()
    ex = _executor(om)
    legs = _legs_b("short_tp", "long_sl", tp_px="0.04550", sl_px="0.04530")

    # Hedge-SL flatness without a booked fill for the bound long_sl order:
    # binding and TP/override must be preserved.
    session = _session_b_short(long_qty="0", short_qty="500", legs=dict(legs))
    out = process_full_trade_be_closure_tick(
        symbol=_SYM, live_setup_id=_LIVE, setup_id=_SETUP, session_doc=session,
        ledger=_ledger_b(long_qty="0", short_qty="500"), executor=ex,
        preview={"primary_side": "short", "live_setup_id": _LIVE},
        open_orders=[], open_orders_snapshot_ok=True,
        applied_execution_ids=["foreign-exec"],
        applied_fill_orders=[("foreign-exec", "foreign-order")],
        ledger_fills=[_bfill("foreign-exec", "foreign-order", "Sell", 1, "HEDGE_FINAL_CLOSE", "250")],
    )
    assert out.get("skipped") is True
    assert "long_sl" in (session.get("exit_legs") or {})
    assert (session.get("exit_legs") or {}).get("short_tp")

    # Partial primary-TP fill under a flat snapshot is not a terminal exit:
    # DL007 must not arm on the remaining hedge.
    session2 = _session_b_short(long_qty="250", short_qty="0", legs=dict(legs))
    fills_partial = [
        _bfill("b-exec-open", "b-open-order", "Sell", 2, "MAIN_SHORT_OPEN", "500"),
        _bfill("b-exec-hedge-open", "b-hedge-order", "Buy", 1, "HEDGE_OPEN_50", "250"),
        _bfill("b-exec-tp-partial", "b-short_tp-order", "Buy", 2, "MAIN_SHORT_CLOSE", "250"),
    ]
    out2 = process_full_trade_be_closure_tick(
        symbol=_SYM, live_setup_id=_LIVE, setup_id=_SETUP, session_doc=session2,
        ledger=_ledger_b(long_qty="250", short_qty="0"), executor=ex,
        preview={"primary_side": "short", "live_setup_id": _LIVE},
        open_orders=[], open_orders_snapshot_ok=True,
        applied_execution_ids=["b-exec-tp-partial"],
        applied_fill_orders=[("b-exec-tp-partial", "b-short_tp-order")],
        ledger_fills=fills_partial,
    )
    assert out2.get("primary_tp_evidence") == "partial_leg_fill"
    assert ((out2.get("dl007_plan") or {}).get("status") != "ARMED")
    assert om.market_closes == []
