"""REAL initial long TP lifecycle — mocked transport, canonical OM + executor."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from order_engine.canonical import BybitOrderManager
from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    arm_dynamic_exits_on_session,
    composite_initial_long_tp_revision,
    plan_real_initial_long_tp_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_live_real_initial_tp_authorization_v1 import (
    initial_long_tp_setup_completion_authorized,
    initial_long_tp_worker_writes_authorized,
)
from research_charts.hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC, evaluate_trade_coordinator

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TP0 = "0.07000"
_TP1 = "0.07100"


class InitialTpTransportOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self.trading_stop_posts: list[dict] = []
        self.cancel_posts: list[dict] = []
        self._long_tp = ""
        self._long_qty = "500"
        self._short_qty = "0"

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.trading_stop_posts.append(data)
            if data.get("takeProfit"):
                self._long_tp = str(data["takeProfit"])
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        if "/order/cancel" in path:
            self.cancel_posts.append(data)
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_open_orders(self, symbol, category="linear"):
        if self._short_qty == "0" and self.cancel_posts:
            return []
        return [
            {
                "orderId": "hedge-open-1",
                "orderLinkId": f"{_SETUP}:hedge-open-50",
                "symbol": _SYM,
                "side": "Sell",
                "reduceOnly": False,
                "orderStatus": "New",
            }
        ]

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol).upper()
        long_rows = []
        if Decimal(self._long_qty) > 0:
            long_rows.append(
                {
                    "info": {
                        "symbol": sym,
                        "positionIdx": 1,
                        "size": self._long_qty,
                        "avgPrice": "0.06",
                        "side": "Buy",
                        "takeProfit": self._long_tp,
                    },
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": self._long_qty,
                    "avgPrice": "0.06",
                    "side": "Buy",
                    "takeProfit": self._long_tp,
                }
            )
        short_rows = []
        if Decimal(self._short_qty) > 0:
            short_rows.append(
                {
                    "info": {
                        "symbol": sym,
                        "positionIdx": 2,
                        "size": self._short_qty,
                        "avgPrice": "0.058",
                        "side": "Sell",
                        "stopLoss": "0.055",
                    },
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": self._short_qty,
                    "avgPrice": "0.058",
                    "side": "Sell",
                    "stopLoss": "0.055",
                }
            )
        return long_rows + short_rows


@pytest.fixture
def init_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    yield


def _ledger(*, long: str = "500", short: str = "0") -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal(long) if Decimal(long) > 0 else None,
        long_qty=Decimal(long),
        long_avg=Decimal("0.06") if Decimal(long) > 0 else None,
        short_qty=Decimal(short),
        short_avg=Decimal("0.058") if Decimal(short) > 0 else None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="led-rev-initial-1",
        data_source="TEST",
        accounting_status="ok",
    )


def _session(ledger: HlmAccountingState, **extra) -> dict:
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "ledger_revision": ledger.ledger_revision,
        "long_qty": format(ledger.long_qty, "f"),
        "short_qty": format(ledger.short_qty, "f"),
        "long_avg": "0.06",
        "short_avg": "0.058" if ledger.short_qty > 0 else None,
        "position_revision": "posrev-init-1",
    }
    base = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 3,
        "real_session_active": True,
        "dynamic_exits_armed": False,
        "confirmed_position_snapshot": snap,
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
        "entry_submit_status": "ORDER_CONFIRMED",
        "accounting": {
            "long_qty": format(ledger.long_qty, "f"),
            "short_qty": format(ledger.short_qty, "f"),
        },
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE if ledger.long_qty > 0 else CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": format(ledger.long_qty, "f"),
            "observed_rest_short_qty": format(ledger.short_qty, "f"),
            "snapshot_timestamp": time.time(),
        },
        **extra,
    }
    return base


def _preview() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "hedge_setup_id": _SETUP,
        "strategy": {"initial_long_tp_price": _TP0, "exit_phase": "initial"},
    }


def _executor(om: InitialTpTransportOM) -> HlmLiveRealExecutor:
    ex = HlmLiveRealExecutor.__new__(HlmLiveRealExecutor)
    ex._om = om  # type: ignore[attr-defined]

    def _reconcile_positions(symbol: str) -> dict:
        sym = str(symbol).upper()
        return {
            "ok": True,
            "positions": {
                "symbol": sym,
                "long": [
                    {
                        "symbol": sym,
                        "positionIdx": 1,
                        "size": om._long_qty,
                        "avgPrice": "0.06",
                        "takeProfit": om._long_tp,
                    }
                ]
                if Decimal(om._long_qty) > 0
                else [],
                "short": [],
            },
        }

    ex.reconcile_positions = _reconcile_positions  # type: ignore[method-assign]
    return ex


def test_scenario_a_initial_tp_placement(init_env):
    ledger = _ledger()
    session = _session(ledger)
    preview = _preview()
    coord = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {a["action"] for a in coord.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed
    auth = initial_long_tp_worker_writes_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=_SETUP,
    )
    assert auth.get("authorized")
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep.get("ok")
    om = InitialTpTransportOM()
    ex = _executor(om)
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep["exit_levels"],
        sync_plan=prep["sync_plan"],
        composite_exit_revision=prep["composite_exit_revision"],
        session_doc=session,
    )
    assert out.get("actual_exchange_writes") == 1
    assert len(om.trading_stop_posts) == 1
    body = om.trading_stop_posts[0]
    assert body["positionIdx"] == 1
    assert body["tpslMode"] == "Full"
    assert Decimal(str(body["takeProfit"])) == Decimal(_TP0)
    leg = (out.get("legs") or {}).get("long_tp") or {}
    assert leg.get("exit_phase_owner") == "initial"
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session={**session, "exit_legs": out["legs"]})
    kinds = [str((o.get("metadata") or {}).get("hlm_exit_kind") or "") for o in overlays]
    assert kinds.count("long_tp") == 1
    assert "combined_be" not in kinds


def test_scenario_b_amend_and_no_duplicate_submit(init_env):
    ledger = _ledger()
    session = _session(ledger)
    preview = _preview()
    om = InitialTpTransportOM()
    ex = _executor(om)
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep["exit_levels"],
        sync_plan=prep["sync_plan"],
        composite_exit_revision=prep["composite_exit_revision"],
        session_doc=session,
    )
    legs = {"long_tp": {"confirmed_price": _TP0, "exchange_confirmed_price": _TP0, "confirmation_status": "exchange_confirmed"}}
    session["exit_legs"] = legs
    session["applied_exit_revision"] = prep["composite_exit_revision"]
    drag = ex.execute_exit_drag(
        symbol=_SYM,
        setup_id=_SETUP,
        leg="long_tp",
        new_price=Decimal(_TP1),
        long_qty=ledger.long_qty,
        short_qty=Decimal("0"),
    )
    assert drag.get("ok") or drag.get("exchange_success")
    assert len(om.trading_stop_posts) == 2
    assert Decimal(str(om.trading_stop_posts[-1]["takeProfit"])) == Decimal(_TP1)
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    session["applied_exit_revision"] = composite_initial_long_tp_revision(
        session_doc=session,
        exit_levels={"exit_phase": "initial", "long_tp_price": _TP1},
    )
    legs2 = {
        "long_tp": {
            "confirmed_price": _TP1,
            "exchange_confirmed_price": _TP1,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    prep2 = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview={**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}},
        ledger=ledger,
        position_snapshot=None,
        existing_legs=legs2,
    )
    assert prep2.get("skip_automatic_sync")
    session["applied_exit_revision"] = prep2["composite_exit_revision"]
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs=legs2,
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep2["exit_levels"],
        sync_plan=prep2["sync_plan"],
        skip_automatic_sync=prep2.get("skip_automatic_sync"),
        skip_reason=prep2.get("skip_reason"),
        composite_exit_revision=prep2.get("composite_exit_revision"),
        session_doc=session,
    )
    assert len(om.trading_stop_posts) == 2


def test_scenario_c_initial_tp_wins_cancels_hedge(init_env, monkeypatch):
    ledger = _ledger(long="0", short="0")
    session = _session(ledger, entry_submit_status="ENTRY_POSITION_FLAT_RECONCILED")
    preview = _preview()
    om = InitialTpTransportOM()
    om._long_qty = "0"
    ex = _executor(om)
    auth = initial_long_tp_setup_completion_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=_SETUP,
    )
    assert auth.get("authorized")
    comp = reconcile_initial_long_tp_setup_completion(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        executor=ex,
        session_doc=session,
        ws_confirmed_final=True,
    )
    assert comp.get("setup_completed")
    assert comp.get("opening_hedge_cleanup") is not None


def test_scenario_d_hedge_fill_transitions_to_dynamic_be(init_env):
    ledger = _ledger(short="250")
    session = _session(ledger, dynamic_exits_armed=False)
    session["exit_legs"] = {
        "long_tp": {
            "confirmed_price": _TP0,
            "exchange_confirmed_price": _TP0,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    preview = _preview()
    arm_dynamic_exits_on_session(session, fills=[SimpleNamespace(action=HEDGE_OPEN_50)])
    assert session.get("dynamic_exits_armed")
    from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync

    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=session["exit_legs"],
    )
    assert prep.get("ok")
    assert str((prep.get("exit_levels") or {}).get("exit_phase")) == "dynamic"


def test_scenario_g_limit_entry_no_tp_before_fill(init_env):
    ledger = _ledger(long="0")
    session = _session(ledger)
    preview = _preview()
    auth = initial_long_tp_worker_writes_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=_SETUP,
    )
    assert not auth.get("authorized")
    ledger2 = _ledger(long="500")
    session2 = _session(ledger2)
    auth2 = initial_long_tp_worker_writes_authorized(
        session_doc=session2,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger2,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=_SETUP,
    )
    assert auth2.get("authorized")