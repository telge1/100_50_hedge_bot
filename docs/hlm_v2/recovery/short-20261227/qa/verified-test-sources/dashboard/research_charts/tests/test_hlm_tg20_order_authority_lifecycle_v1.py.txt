"""tg20 — Order Authority partial TP fill independent of execution ledger."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_central_state_snapshot_v1 import (
    S7_PARTIAL_TP_COMPLETE,
    S9_EXIT_RECONCILIATION,
    derive_hlm_main_state,
    partial_tp_accounting_complete,
    partial_tp_exchange_fill_confirmed,
)
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_combined_be_v1 import compute_combined_be
from research_charts.hlm_coordinator_action_evidence_v1 import (
    coordinator_action_evidence_matrix,
    coordinator_exposure_qtys,
    economics_action_blocked,
)
from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, apply_merged_to_ledger
from research_charts.hlm_exit_decisions_v1 import dl007_be_tick_exit_prices
from research_charts.hlm_fast_execution_v1 import classify_raw_execution
from research_charts.hlm_live_real_projection_v1 import build_canonical_real_projection
from research_charts.hlm_order_authority_integration_v1 import (
    apply_owned_order_to_session,
    resolve_order_ownership,
)
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_position_authority_integration_v1 import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_reconcile,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, apply_fill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC, ACTION_HEDGE_CLOSE_REST, evaluate_trade_coordinator
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    accounting_deficit_for_owned_order,
    clear_recovery_cooldown_for_tests,
    recover_owned_order_executions,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TP_OID = "8b935c01-7b0f-4b95-9262-50711a4c3cb4"
_TP_REF = "ll-22765e4135a5"
_EXEC_ID = "7da3d3dd-8f3f-5203-adce-57cba1050ebc"


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    yield iso
    clear_recovery_cooldown_for_tests()


def _tg20_session() -> dict:
    s = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 20,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
    }
    s["hedge_lifecycle_p1hfg"] = {
        "hedge_state": "HEDGE_FILLED",
        "tp_state": "TP_ACTIVE",
        "first_tp_done": True,
        "rehedge_state": None,
        "close_rest_state": None,
        "close_rest_done": False,
    }
    _tp_row = {
        "order_id": _TP_OID,
        "hedge_action": "hedge_close_25",
        "partial_tp_qty": "125",
    }
    omap = dict(s.get("order_map") or {})
    omap[_TP_REF] = {**(omap.get(_TP_REF) or {}), **_tp_row}
    s["order_map"] = omap
    s.pop("hedge_close_25_fill_confirmed", None)
    s.pop("exchange_lifecycle_confirmations", None)
    s.pop("execution_accounting_pending", None)
    return s


def _ledger_500_250():
    state = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    seen: set[str] = set()
    for row in (
        {
            "execution_id": "cbeb11af-8ae5-55b0-a275-71088ab81f93",
            "order_id": "cde9365b-0280-4e9f-ad66-1132dd5c6c58",
            "action": MAIN_LONG_OPEN,
            "side": "Buy",
            "position_idx": 1,
            "qty": Decimal("500"),
            "fill_price": Decimal("0.04768"),
            "fee": Decimal("0.009834"),
        },
        {
            "execution_id": "5a4261c4-91c4-52ea-b1b9-a8781df913f3",
            "order_id": "c2d068f5-8665-4c80-b0ff-882c93f088d0",
            "action": HEDGE_OPEN_50,
            "side": "Sell",
            "position_idx": 2,
            "qty": Decimal("250"),
            "fill_price": Decimal("0.04768"),
            "fee": Decimal("0.009834"),
        },
    ):
        apply_fill(
            state,
            HlmSetupFill(
                hedge_setup_id=_SETUP,
                symbol=_SYM,
                execution_id=row["execution_id"],
                order_id=row["order_id"],
                order_link_id=None,
                timestamp="2026-12-12T09:29:40Z",
                side=row["side"],
                position_idx=row["position_idx"],
                action=row["action"],
                qty=row["qty"],
                fill_price=row["fill_price"],
                fee=row.get("fee", Decimal("0")),
                fee_currency="USDT",
                data_source="WORKER",
            ),
            seen=seen,
        )
    return state


def _pa_short_125(session: dict) -> None:
    acct = accounting_hint_from_values(long_qty=Decimal("500"), short_qty=Decimal("250"))
    _, bundle = update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        reconcile={
            "ok": True,
            "positions": [
                {"symbol": _SYM, "positionIdx": 1, "size": "500", "avgPrice": "0.04768", "side": "Buy"},
                {"symbol": _SYM, "positionIdx": 2, "size": "125", "avgPrice": "0.04768", "side": "Sell"},
            ],
            "positions_read": {"ok": True, "transport_status": "success", "data_validity": "valid"},
        },
        accounting=acct,
    )
    apply_authoritative_position_authority_to_session(session, bundle, accounting=acct)


def _tp_order_obs_filled():
    return ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": _TP_OID,
            "orderLinkId": "",
            "orderStatus": "Filled",
            "cumExecQty": "125",
            "qty": "125",
            "leavesQty": "0",
            "avgPrice": "0.04767",
            "side": "Buy",
            "positionIdx": 2,
            "updatedTime": "1797069327000",
        }
    )["observation"]


def test_tg20_oa_filled_pa_125_ledger_pending(env):
    session = _tg20_session()
    ledger = _ledger_500_250()
    session["accounting"] = {"long_qty": str(ledger.long_qty), "short_qty": str(ledger.short_qty)}
    session["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "long_qty": "500",
        "short_qty": "250",
    }
    _pa_short_125(session)
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    assert own["ownership"] == "owned"
    assert own["action"] == HEDGE_CLOSE_25
    apply_owned_order_to_session(session, observation=obs, ownership=own)
    assert partial_tp_exchange_fill_confirmed(session_doc=session, lifecycle=session["hedge_lifecycle_p1hfg"])
    assert not partial_tp_accounting_complete(session)
    assert session["hedge_lifecycle_p1hfg"]["tp_state"] == "TP_FILLED"
    assert session["execution_accounting_pending"]["hedge_close_25"] is True
    assert session.get("hedge_close_25_fill_confirmed") is not True
    long_q, short_q = coordinator_exposure_qtys(session)
    assert long_q == Decimal("500") and short_q == Decimal("125")
    proj = build_canonical_real_projection(session, symbol=_SYM)
    assert proj["physical_short"]["quantity"] == "125"
    main = derive_hlm_main_state(session, open_orders=[])
    assert main.get("main_state") == S7_PARTIAL_TP_COMPLETE
    coord = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        open_orders=[],
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_HEDGE_CLOSE_REST in allowed
    dyn_blocked, _ = economics_action_blocked(session, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert dyn_blocked is True
    assert ledger.short_qty == Decimal("250")


def test_tg20_stale_flat_reconciled_entry_status_derives_s9(env):
    """Terminal flat-reconciled entry status must not masquerade as mid-trade partial TP (tg15 class)."""
    session = _tg20_session()
    session["entry_submit_status"] = FLAT_RECONCILE_STATUS
    ledger = _ledger_500_250()
    session["accounting"] = {"long_qty": str(ledger.long_qty), "short_qty": str(ledger.short_qty)}
    session["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "long_qty": "500",
        "short_qty": "250",
    }
    _pa_short_125(session)
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    apply_owned_order_to_session(session, observation=obs, ownership=own)
    main = derive_hlm_main_state(session, open_orders=[])
    assert main.get("main_state") == S9_EXIT_RECONCILIATION
    assert S7_PARTIAL_TP_COMPLETE not in (main.get("reasons") or [])


def _seed_worker_tg20(st) -> None:
    ledger = _ledger_500_250()
    st.accounting = ledger
    st.fills = []
    for row in (
        {
            "execution_id": "cbeb11af-8ae5-55b0-a275-71088ab81f93",
            "order_id": "cde9365b-0280-4e9f-ad66-1132dd5c6c58",
            "action": MAIN_LONG_OPEN,
            "side": "Buy",
            "position_idx": 1,
            "qty": Decimal("500"),
            "fill_price": Decimal("0.04768"),
            "fee": Decimal("0.009834"),
        },
        {
            "execution_id": "5a4261c4-91c4-52ea-b1b9-a8781df913f3",
            "order_id": "c2d068f5-8665-4c80-b0ff-882c93f088d0",
            "action": HEDGE_OPEN_50,
            "side": "Sell",
            "position_idx": 2,
            "qty": Decimal("250"),
            "fill_price": Decimal("0.04768"),
            "fee": Decimal("0.009834"),
        },
    ):
        st.fills.append(
            HlmSetupFill(
                hedge_setup_id=_SETUP,
                symbol=_SYM,
                execution_id=row["execution_id"],
                order_id=row["order_id"],
                order_link_id=None,
                timestamp="2026-12-12T09:29:40Z",
                side=row["side"],
                position_idx=row["position_idx"],
                action=row["action"],
                qty=row["qty"],
                fill_price=row["fill_price"],
                fee=row.get("fee", Decimal("0")),
                fee_currency="USDT",
                data_source="WORKER",
            )
        )


def test_tg20_targeted_rest_recovery_then_be_targets(env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod
    from research_charts.hlm_live_real_store_v1 import save_real_session

    reg_mod._save({_SYM: _SETUP})
    session = _tg20_session()
    save_real_session(session)
    ledger = _ledger_500_250()
    session["accounting"] = {"long_qty": str(ledger.long_qty), "short_qty": str(ledger.short_qty)}
    _pa_short_125(session)
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    apply_owned_order_to_session(session, observation=obs, ownership=own)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    _seed_worker_tg20(st)
    assert st.accounting.short_qty == Decimal("250")
    deficit = accounting_deficit_for_owned_order(observation=obs, worker_state=st, session_doc=session)
    assert deficit.get("needs_recovery") is True
    assert deficit.get("deficit_qty") == "125"
    from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM

    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": _EXEC_ID,
            "orderId": _TP_OID,
            "orderLinkId": "",
            "execType": "Trade",
            "execQty": "125",
            "execPrice": "0.04767",
            "execFee": "0.00327732",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 2,
        }
    )
    rec = recover_owned_order_executions(
        engine,
        st,
        symbol=_SYM,
        session_doc=session,
        observation=obs,
        executor=SimpleNamespace(_om_or_load=lambda: om),
        ownership=own,
    )
    assert rec.get("recovered") is True, rec
    assert st.accounting.short_qty == Decimal("125"), rec
    applied_once = [a for a in rec.get("applied") or [] if a.get("exec_id") == _EXEC_ID]
    assert len(applied_once) == 1
    assert applied_once[0].get("apply_status") == "applied"
    session["hedge_close_25_fill_confirmed"] = True
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import mark_hedge_close_25_execution_accounting_complete

    mark_hedge_close_25_execution_accounting_complete(session)
    session["accounting"] = {"long_qty": "500", "short_qty": "125"}
    session.pop("accounting_position_discrepancy", None)
    session.pop("execution_accounting_recovery_recommended", None)
    be = compute_combined_be(st.accounting, None, calculated_at="tg20-restored")
    assert be.price is not None
    assert st.accounting.long_qty == Decimal("500")
    assert abs(be.price - Decimal("0.04778156")) < Decimal("0.0000002")
    dl007 = dl007_be_tick_exit_prices(_SYM, be.price, {"symbol": _SYM})
    assert dl007.get("ok")
    assert dl007["center_be_tradeable"] == "0.04778"
    dyn_blocked, _ = economics_action_blocked(session, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert dyn_blocked is False


def test_duplicate_order_ws_does_not_duplicate_lifecycle(env):
    session = _tg20_session()
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    first = apply_owned_order_to_session(session, observation=obs, ownership=own)
    assert first.get("exchange_lifecycle", {}).get("exchange_fill_confirmed") is True
    dup_obs = dict(obs)
    dup_obs["duplicate_filled_message"] = True
    second = apply_owned_order_to_session(session, observation=dup_obs, ownership=own)
    assert second.get("exchange_lifecycle", {}).get("skipped") == "duplicate_filled_message"
    elc = session["exchange_lifecycle_confirmations"]["hedge_close_25"]
    assert elc["cum_exec_qty"] == "125"


def test_coordinator_evidence_matrix_exported():
    matrix = coordinator_action_evidence_matrix()
    assert matrix["DYNAMIC_BE_EXIT_SYNC"]["canonical_accounting"] == "required_no_pending_deficit"
    assert "partial_tp_gate" in matrix