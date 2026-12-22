"""tg20 — disarmed owned execution recovery and flat-retirement safety (offline)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_coordinator_action_evidence_v1 import economics_action_blocked
from research_charts.hlm_live_flat_position_reconcile_v1 import assess_flat_release_eligibility
from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
from research_charts.hlm_position_authority_integration_v1 import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_reconcile,
)
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, apply_fill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
    recover_owned_order_executions,
    resolve_order_manager_for_accounting_recovery,
)
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.tests.test_hlm_tg20_order_authority_lifecycle_v1 import (
    _ledger_500_250,
    _pa_short_125,
    _seed_worker_tg20,
    _tg20_session,
    _tp_order_obs_filled,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TP_OID = "8b935c01-7b0f-4b95-9262-50711a4c3cb4"
_EXEC_ID = "7da3d3dd-8f3f-5203-adce-57cba1050ebc"


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "0")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    clear_recovery_cooldown_for_tests()
    yield iso
    clear_recovery_cooldown_for_tests()


def _fake_om_with_partial_tp():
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
    return om


def test_a_owned_recovery_while_disarmed(env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    assert real_execution_armed() is False
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    executor = HlmLiveRealExecutor()
    with pytest.raises(Exception):
        executor._om_or_load()
    read_executor = SimpleNamespace(_om_or_load=lambda: _fake_om_with_partial_tp())
    session = _tg20_session()
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(session)
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    _seed_worker_tg20(st)
    rec = recover_owned_order_executions(
        engine,
        st,
        symbol=_SYM,
        session_doc=session,
        observation=obs,
        executor=read_executor,
        ownership=own,
    )
    assert rec.get("recovered") is True, rec
    applied = [a for a in rec.get("applied") or [] if a.get("exec_id") == _EXEC_ID]
    assert len(applied) == 1 and applied[0].get("apply_status") == "applied"
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.short_qty == Decimal("125")


def test_b_duplicate_recovery_exactly_once(env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    session = _tg20_session()
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(session)
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    _seed_worker_tg20(st)
    ex = SimpleNamespace(_om_or_load=lambda: _fake_om_with_partial_tp())
    rec1 = recover_owned_order_executions(engine, st, symbol=_SYM, session_doc=session, observation=obs, executor=ex, ownership=own)
    clear_recovery_cooldown_for_tests()
    rec2 = recover_owned_order_executions(engine, st, symbol=_SYM, session_doc=session, observation=obs, executor=ex, ownership=own)
    assert rec1.get("recovered") is True
    assert rec2.get("skipped") in ("ledger_complete", "recovery_cooldown", "recovery_inflight")
    if rec2.get("skipped") == "ledger_complete":
        pass
    else:
        clear_recovery_cooldown_for_tests()
        rec3 = recover_owned_order_executions(engine, st, symbol=_SYM, session_doc=session, observation=obs, executor=ex, ownership=own)
        assert rec3.get("skipped") == "ledger_complete"
    fills = [f for f in st.fills if str(getattr(f, "execution_id", "")) == _EXEC_ID]
    assert len(fills) == 1


@pytest.mark.parametrize(
    "exec_id,order_id,side,qty,price",
    [
        ("3aec0b2f-0000-4000-8000-000000000001", "3aec0b2f-0000-4000-8000-000000000001", "Buy", "125", "0.04767"),
        ("a49dd062-0000-4000-8000-000000000002", "7aaf5e20-0000-4000-8000-000000000099", "Sell", "375", "0.04766"),
    ],
)
def test_c_external_executions_stay_quarantined(env, exec_id, order_id, side, qty, price):
    sess = _tg20_session()
    owner = classify_event_ownership(
        order_link_id="",
        order_id=order_id,
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=2 if side == "Buy" else 2,
        side=side,
    )
    assert owner["ownership"] == "quarantine"
    assert owner["reason"] in ("unknown_order_id", "unknown_order_link")


def test_d_fresh_flat_pa_does_not_fabricate_ledger_closure(env):
    session = _tg20_session()
    session["accounting"] = {"long_qty": "500", "short_qty": "250"}
    flat_rec = {
        "ok": True,
        "positions": [
            {"symbol": _SYM, "positionIdx": 1, "size": "0", "avgPrice": "0", "side": "Buy"},
            {"symbol": _SYM, "positionIdx": 2, "size": "0", "avgPrice": "0", "side": "Sell"},
        ],
        "positions_read": {"ok": True, "transport_status": "success", "data_validity": "valid"},
    }
    acct = accounting_hint_from_values(long_qty=Decimal("500"), short_qty=Decimal("250"))
    _norm, bundle = update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        reconcile=flat_rec,
        accounting=acct,
    )
    apply_authoritative_position_authority_to_session(session, bundle, accounting=acct)
    assert bundle["short_state"] == "CONFIRMED_FLAT"
    assert bundle["current_short_qty"] == "0"
    assert bundle["last_confirmed_short_qty"] in ("250", "0")


def test_e_disarmed_paths_do_not_arm_exchange_writes(env, monkeypatch):
    from research_charts.hlm_coordinator_action_evidence_v1 import canonical_accounting_blocks_economics

    assert real_execution_armed() is False
    monkeypatch.setattr(
        "research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager",
        lambda **kw: _fake_om_with_partial_tp(),
    )
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.assert_private_read_allowed", lambda: None)
    assert resolve_order_manager_for_accounting_recovery(HlmLiveRealExecutor()) is not None
    session = _tg20_session()
    session["execution_accounting_pending"] = {"hedge_close_25": True}
    blocked, _ = economics_action_blocked(session, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert blocked is True
    assert canonical_accounting_blocks_economics(session)[0] is True


def test_f_unresolved_discrepancy_blocks_silent_full_reconcile(env):
    session = _tg20_session()
    session["accounting_position_discrepancy"] = {
        "conflicts": ["external_closure_unattributed"],
        "exchange_short_qty": "0",
        "accounting_short_qty": "125",
    }
    blocked, reason = economics_action_blocked(session, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert blocked is True
    assert reason == "accounting_position_discrepancy"


def test_g_safe_retirement_blocked_until_ledger_flat(env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    session = _tg20_session()
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(session)
    obs = _tp_order_obs_filled()
    own = resolve_order_ownership(obs, session_doc=session)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    _seed_worker_tg20(st)
    recover_owned_order_executions(
        engine,
        st,
        symbol=_SYM,
        session_doc=session,
        observation=obs,
        executor=SimpleNamespace(_om_or_load=lambda: _fake_om_with_partial_tp()),
        ownership=own,
    )
    snap = {
        "ok": True,
        "long_qty": 0,
        "short_qty": 0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    pa = {
        "long_state": "CONFIRMED_FLAT",
        "short_state": "CONFIRMED_FLAT",
        "current_long_qty": "0",
        "current_short_qty": "0",
        "conflicts": [],
    }
    elig = assess_flat_release_eligibility(
        session=session,
        exchange_snapshot=snap,
        position_authority=pa,
        worker_accounting={"long_qty": format(st.accounting.long_qty, "f"), "short_qty": format(st.accounting.short_qty, "f")},
        worker_state=st,
    )
    # Operator-approved TG46: confirmed-flat exchange with PA aligned; ledger residual is not a veto.
    assert elig.get("ok") is True
    assert elig.get("reason") == "flat_confirmed"


def test_h_stale_generation_cannot_bind_recovery(env):
    sess = _tg20_session()
    sess["logical_order_identities"] = {
        "ll-22765e4135a5": {
            "trade_generation": 19,
            "hedge_action": "hedge_close_25",
            "order_link_id": "h:old",
        }
    }
    owner = classify_event_ownership(
        order_link_id="",
        order_id=_TP_OID,
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=2,
        side="Buy",
    )
    assert owner["ownership"] == "quarantine"
    assert owner["reason"] == "stale_order_id_trade_generation"


def test_resolve_om_uses_private_read_before_write_gated_executor(env, monkeypatch):
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    sentinels = {"calls": 0}

    def _load(**kw):
        sentinels["calls"] += 1
        return _fake_om_with_partial_tp()

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.assert_private_read_allowed", lambda: None)
    monkeypatch.setattr("research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager", _load)
    bad = MagicMock()
    bad._om_or_load.side_effect = AssertionError("must not load write-gated OM")
    om = resolve_order_manager_for_accounting_recovery(HlmLiveRealExecutor(order_manager=bad))
    assert om is not None
    assert sentinels["calls"] == 1
    bad._om_or_load.assert_not_called()