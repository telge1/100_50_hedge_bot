"""TG26 final gate — worker rehedge accounting + coordinator BE amendments (TG26-shaped mock)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from research_charts.hlm_coordinator_action_evidence_v1 import economics_action_blocked
from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED, reconcile_after_worker_fills
from research_charts.hlm_execution_accounting_gate_convergence_v1 import accounting_gate_blockers
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_FILLED
from research_charts.hlm_live_real_dynamic_be_authorization_v1 import dynamic_be_exit_worker_writes_authorized
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    arm_dynamic_exits_on_session,
    plan_real_dynamic_exit_sync,
    record_applied_exit_revision,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
    mark_re_hedge_50_execution_accounting_complete,
    record_execution_ws_fill_exchange_confirmation,
)
from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, apply_fill
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import InitialTpTransportOM

_SYM = "DOGEUSDT"
_BASE = "hlm-tg26-gate"
_LIVE = f"{_BASE}-live"
_TG = 26
_EXEC = "tg26-rehedge-exec-applied-once"
_RH_OID = "c27f6cbc-e72a-4212-97c4-0ed20f95e648"
_BE_LONG = "0.04860"
_BE_SHORT = "0.04858"
_BE_LONG_2 = "0.04865"
_BE_SHORT_2 = "0.04855"


def _tg26_executor(om: BeAmendOM) -> HlmLiveRealExecutor:
    ex = HlmLiveRealExecutor.__new__(HlmLiveRealExecutor)
    ex._om = om  # type: ignore[attr-defined]

    def _reconcile_positions(symbol: str) -> dict:
        sym = str(symbol).upper()
        long_rows = (
            [
                {
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": om._long_qty,
                    "avgPrice": "0.04991",
                    "takeProfit": om._long_tp,
                }
            ]
            if Decimal(str(om._long_qty or "0")) > 0
            else []
        )
        short_rows = (
            [
                {
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": om._short_qty,
                    "avgPrice": "0.04842",
                    "stopLoss": om._short_sl,
                }
            ]
            if Decimal(str(om._short_qty or "0")) > 0
            else []
        )
        return {"ok": True, "positions": {"symbol": sym, "long": long_rows, "short": short_rows}}

    ex.reconcile_positions = _reconcile_positions  # type: ignore[method-assign]
    return ex


class BeAmendOM(InitialTpTransportOM):
    """Mock OM: trading-stop on positions + separate long_tp / short_sl for reconcile."""

    def __init__(self) -> None:
        super().__init__()
        self._long_qty = "500"
        self._short_qty = "250"
        self._short_sl = _BE_SHORT

    def fetch_positions(self, symbol, category="linear"):
        payload = super().fetch_positions(symbol, category=category)
        if self._short_sl and payload.get("short"):
            for row in payload["short"]:
                row["stopLoss"] = self._short_sl
                if isinstance(row.get("info"), dict):
                    row["info"]["stopLoss"] = self._short_sl
        return payload


def _tg26_ledger(*, short_qty: str) -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.04991"),
        short_qty=Decimal(short_qty),
        short_avg=Decimal("0.04842") if Decimal(short_qty) > 0 else None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=9,
        ledger_revision="tg26-harness-ledger",
        data_source="TEST",
        accounting_status="ok",
    )


def _tg26_session_pre_accounting() -> dict:
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "trade_generation": _TG,
        "ledger_revision": "tg26-harness-ledger",
        "position_revision": "tg26-harness-pos",
        "long_qty": "500",
        "short_qty": "125",
        "long_avg": "0.04991",
        "short_avg": "0.04842",
        "fill_count": 9,
    }
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "hedge_close_25_fill_confirmed": True,
        "confirmed_position_snapshot": snap,
        "accounting": {"long_qty": "500", "short_qty": "125"},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "rehedge_state": REHEDGE_FILLED,
            "rehedge_order_id": _RH_OID,
        },
        "exit_legs": {
            "long_tp": {
                "exchange_confirmed_price": _BE_LONG,
                "confirmation_status": "exchange_confirmed",
                "position_idx": 1,
            },
            "short_sl": {
                "exchange_confirmed_price": _BE_SHORT,
                "confirmation_status": "exchange_confirmed",
                "position_idx": 2,
            },
        },
        "order_map": {
            "ll-5fd22c041bc1": {
                "order_id": _RH_OID,
                "hedge_action": "re_hedge_50",
                "confirmed_trigger_price": "0.05003",
                "exchange_status": "Filled",
            }
        },
    }


@pytest.fixture()
def tg26_gate_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield


def test_tg26_worker_rehedge_accounting_persisted_and_be_amendments(tg26_gate_env, monkeypatch):
    """TG26-shaped: rehedge fill ledger apply + accounting mark + both BE trading-stop amendments."""
    sess = _tg26_session_pre_accounting()
    save_real_session(sess)
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "strategy": {"exit_phase": "break_even", "initial_long_tp_price": "0.05019"},
    }

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _tg26_ledger(short_qty="125")
    st.mark_startup_authority_established(_TG)
    rh_fill = HlmSetupFill(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        execution_id=_EXEC,
        order_id=_RH_OID,
        order_link_id="rh-link-tg26",
        timestamp="2026-12-20T12:00:00Z",
        side="Sell",
        position_idx=2,
        action=RE_HEDGE_50,
        qty=Decimal("125"),
        fill_price=Decimal("0.03900"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="mock_ws",
    )
    assert apply_fill(st.accounting, rh_fill, seen=set()) is True
    st.fills.append(rh_fill)

    om = BeAmendOM()
    ex = _tg26_executor(om)
    om._short_qty = format(st.accounting.short_qty, "f")
    snap = dict(sess.get("confirmed_position_snapshot") or {})
    snap.update(
        {
            "short_qty": om._short_qty,
            "long_qty": format(st.accounting.long_qty, "f"),
            "ledger_revision": st.accounting.ledger_revision,
            "fill_count": st.accounting.fill_count,
        }
    )
    sess["confirmed_position_snapshot"] = snap
    sess["accounting"] = st.accounting.to_dict()
    save_real_session(sess)

    recon = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=[_EXEC],
        executor=ex,
    )
    assert recon.get("ok") is not False, recon

    record_execution_ws_fill_exchange_confirmation(
        sess,
        action=RE_HEDGE_50,
        order_id=_RH_OID,
        cum_exec_qty="125",
    )
    mark_re_hedge_50_execution_accounting_complete(sess)
    arm_dynamic_exits_on_session(sess, fills=list(st.fills))
    sess["accounting"] = st.accounting.to_dict()
    sess["confirmed_position_snapshot"] = {
        **(sess.get("confirmed_position_snapshot") or {}),
        "short_qty": format(st.accounting.short_qty, "f"),
        "ledger_revision": st.accounting.ledger_revision,
    }
    save_real_session(sess)

    loaded = load_real_session(_SYM, _LIVE) or {}
    assert loaded["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True
    assert "execution_accounting_pending" not in loaded
    assert Decimal(str((loaded.get("accounting") or {}).get("short_qty"))) == Decimal("250")
    assert not accounting_gate_blockers(loaded)
    dyn_blocked, dyn_reason = economics_action_blocked(loaded, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert not dyn_blocked, dyn_reason

    auth = dynamic_be_exit_worker_writes_authorized(
        session_doc=loaded,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=st.accounting,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    assert auth.get("authorized") is True, auth

    def _sync_at(long_tp: str, short_sl: str) -> None:
        nonlocal loaded
        loaded = load_real_session(_SYM, _LIVE) or loaded
        legs = dict(loaded.get("exit_legs") or {})
        loaded["manual_exit_overrides"] = {"long_tp": long_tp, "short_sl": short_sl}
        save_real_session(loaded)
        plan = plan_real_dynamic_exit_sync(
            symbol=_SYM,
            setup_id=_BASE,
            session_doc=loaded,
            preview=preview,
            ledger=st.accounting,
            position_snapshot=None,
            existing_legs=legs,
        )
        assert plan.get("ok"), plan
        posts_before = len(om.trading_stop_posts)
        out = sync_dynamic_exits_to_real_exchange(
            symbol=_SYM,
            setup_id=_BASE,
            accounting=st.accounting,
            position_snapshot=None,
            existing_legs=legs,
            live_setup_id=_LIVE,
            executor=ex,
            exit_levels=plan.get("exit_levels") or {},
            sync_plan=plan.get("sync_plan"),
            skip_automatic_sync=plan.get("skip_automatic_sync"),
            skip_reason=plan.get("skip_reason"),
            composite_exit_revision=plan.get("composite_exit_revision"),
            session_doc=loaded,
        )
        assert out.get("ok") is not False, out
        assert len(om.trading_stop_posts) > posts_before
        rev = plan.get("composite_exit_revision") or ""
        record_applied_exit_revision(loaded, rev)
        loaded["exit_legs"] = dict(out.get("exit_legs") or loaded.get("exit_legs") or {})
        save_real_session(loaded)
        om._long_tp = long_tp
        om._short_sl = short_sl

    _sync_at(_BE_LONG_2, _BE_SHORT)
    _sync_at(_BE_LONG_2, _BE_SHORT_2)

    assert len(om.trading_stop_posts) >= 2
    tps = [Decimal(str(p.get("takeProfit"))) for p in om.trading_stop_posts if p.get("takeProfit")]
    sls = [Decimal(str(p.get("stopLoss"))) for p in om.trading_stop_posts if p.get("stopLoss")]
    assert _BE_LONG_2 in [format(x, "f") for x in tps]
    assert _BE_SHORT_2 in [format(x, "f") for x in sls]

    final = load_real_session(_SYM, _LIVE) or {}
    assert final["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True
    assert Decimal(str(final["accounting"]["short_qty"])) == Decimal("250")