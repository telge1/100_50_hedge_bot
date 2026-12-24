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
        self._short_tp = ""
        self._long_sl = ""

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
                    "size": "500",
                    "avgPrice": "0.046",
                    "takeProfit": self._short_tp,
                    "side": "Sell",
                }
            },
            {
                "info": {
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": "250",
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