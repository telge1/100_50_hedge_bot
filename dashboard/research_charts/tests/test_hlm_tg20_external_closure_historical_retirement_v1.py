"""tg20 — attributed external closure and historical session retirement (offline, disarmed)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_historical_session_retirement_v1 import (
    HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS,
    reconcile_historical_session_retirement,
)
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS, assess_flat_release_eligibility
from research_charts.hlm_live_real_clean_start_v1 import assess_automatic_clean_start_before_real_trade
from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
    recover_owned_order_executions,
)
from research_charts.hlm_order_authority_v1 import clear_order_authority_store
from research_charts.hlm_worker_external_position_closure_v1 import (
    EXTERNAL_CLOSURE_DATA_SOURCE,
    clear_external_closure_test_state,
    recover_attributed_external_position_closures,
)
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.tests.test_hlm_tg20_order_authority_lifecycle_v1 import (
    _seed_worker_tg20,
    _tg20_session,
    _tp_order_obs_filled,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TP_OID = "8b935c01-7b0f-4b95-9262-50711a4c3cb4"
_EXEC_TP = "7da3d3dd-8f3f-5203-adce-57cba1050ebc"
_CROSS_LOCK_EXEC = "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7"
_OID_CROSS_SHORT = "3aec0b2f-e8a9-4edb-b8da-5fe6b1c71ed7"
_OID_CROSS_LONG = "2377f99b-c84c-4677-838f-32be23f9290e"
_EXT_LONG_REST = "a49dd062-1e08-5a6d-9ee2-e97200e25261"
_OID_LONG_REST = "7aaf5e20-c6bb-47e5-adb1-7c528288febf"


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "0")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    clear_order_authority_store()
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()
    yield iso
    clear_order_authority_store()
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def _tg20_external_attributions():
    return [
        {
            "trade_generation": 20,
            "order_id": _OID_CROSS_SHORT,
            "exec_id": _CROSS_LOCK_EXEC,
            "classification": "cross_lock_physical_leg",
            "cross_lock_pair_order_id": _OID_CROSS_LONG,
            "position_idx": 2,
            "operator": "test_fixture",
        },
        {
            "trade_generation": 20,
            "order_id": _OID_CROSS_LONG,
            "exec_id": _CROSS_LOCK_EXEC,
            "classification": "cross_lock_physical_leg",
            "cross_lock_pair_order_id": _OID_CROSS_SHORT,
            "position_idx": 1,
            "operator": "test_fixture",
        },
        {
            "trade_generation": 20,
            "order_id": _OID_LONG_REST,
            "exec_id": _EXT_LONG_REST,
            "classification": "external_manual_close",
            "position_idx": 1,
            "operator": "test_fixture",
        },
    ]


def _fake_om_tg20_full():
    from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM

    om = P5IncidentFakeOM()
    rows = (
        {
            "symbol": _SYM,
            "execId": _EXEC_TP,
            "orderId": _TP_OID,
            "execType": "Trade",
            "execQty": "125",
            "execPrice": "0.04767",
            "execFee": "0.00327732",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 2,
        },
        {
            "symbol": _SYM,
            "execId": _CROSS_LOCK_EXEC,
            "orderId": _OID_CROSS_SHORT,
            "createType": "CreateByCloseAllCrossLocked_PassThrough",
            "execType": "Trade",
            "execQty": "125",
            "execPrice": "0.04767",
            "execFee": "0.00327732",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 2,
        },
        {
            "symbol": _SYM,
            "execId": _CROSS_LOCK_EXEC,
            "orderId": _OID_CROSS_LONG,
            "createType": "CreateByCloseAllCrossLocked_PassThrough",
            "execType": "Trade",
            "execQty": "125",
            "execPrice": "0.04767",
            "execFee": "0.00327732",
            "feeCurrency": "USDT",
            "side": "Sell",
            "positionIdx": 1,
        },
        {
            "symbol": _SYM,
            "execId": _EXT_LONG_REST,
            "orderId": _OID_LONG_REST,
            "execType": "Trade",
            "execQty": "375",
            "execPrice": "0.04766",
            "execFee": "0.0098235",
            "feeCurrency": "USDT",
            "side": "Sell",
            "positionIdx": 1,
        },
    )
    for row in rows:
        om.add_simulated_execution(row)
    return om


def _flat_snap():
    return {
        "ok": True,
        "long_qty": 0,
        "short_qty": 0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }


def _flat_positions_bundle():
    return {
        "ok": True,
        "positions": [
            {"symbol": _SYM, "positionIdx": 1, "size": "0", "avgPrice": "0", "side": "Buy"},
            {"symbol": _SYM, "positionIdx": 2, "size": "0", "avgPrice": "0", "side": "Sell"},
        ],
        "positions_read": {"ok": True, "transport_status": "success", "data_validity": "valid"},
    }


def _recover_owned_and_external(env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod
    from research_charts.hlm_live_real_store_v1 import save_real_session

    reg_mod._save({_SYM: _SETUP})
    session = _tg20_session()
    session["entry_submit_status"] = "ORDER_CONFIRMED"
    session["attributed_external_closures"] = _tg20_external_attributions()
    session.pop("position_authority", None)
    session.pop("confirmed_position_snapshot", None)
    session["hedge_lifecycle_p1hfg"] = {
        "hedge_state": None,
        "tp_state": None,
        "first_tp_done": True,
        "close_rest_done": False,
    }
    save_real_session(session)
    obs = _tp_order_obs_filled()
    from research_charts.hlm_order_authority_v1 import ingest_ws_order_row

    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": _TP_OID,
            "orderStatus": "Filled",
            "cumExecQty": "125",
            "qty": "125",
            "leavesQty": "0",
            "side": "Buy",
            "positionIdx": 2,
            "updatedTime": "1797069327000",
        }
    )
    own = resolve_order_ownership(obs, session_doc=session)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    _seed_worker_tg20(st)
    from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook

    st.merge_book = ExecutionMergeBook()
    try:
        st.dedupe_store()._seen.clear()
        st.dedupe_store().save()
    except Exception:
        pass
    engine._persist_fills(st)
    ex = SimpleNamespace(_om_or_load=lambda: _fake_om_tg20_full())
    recover_owned_order_executions(
        engine, st, symbol=_SYM, session_doc=session, observation=obs, executor=ex, ownership=own
    )
    ext = recover_attributed_external_position_closures(engine, st, session, symbol=_SYM, executor=ex)
    return session, engine, st, ex, ext


def test_a_owned_then_external_ledger_flat_disarmed(env, monkeypatch):
    assert real_execution_armed() is False
    session, _engine, st, _ex, ext = _recover_owned_and_external(env, monkeypatch)
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")
    assert ext.get("ledger_flat") is True
    ext_fills = [f for f in st.fills if getattr(f, "data_source", "") == EXTERNAL_CLOSURE_DATA_SOURCE]
    assert len(ext_fills) == 3
    own = resolve_order_ownership(
        {"order_id": _TP_OID, "symbol": _SYM},
        session_doc=session,
    )
    assert own.get("ownership") == "owned"


def test_b_external_not_hlm_owned_without_attribution(env):
    sess = _tg20_session()
    owner = classify_event_ownership(
        order_link_id="",
        order_id=_OID_LONG_REST,
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=1,
        side="Sell",
    )
    assert owner["ownership"] == "quarantine"


def test_c_physical_flat_independent_of_incomplete_economics(env, monkeypatch):
    session, _e, st, _ex, _ext = _recover_owned_and_external(env, monkeypatch)
    session["accounting_position_discrepancy"] = {"conflicts": ["fee_reconcile_tbd"]}
    snap = _flat_snap()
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
        worker_accounting={"long_qty": "0", "short_qty": "0"},
        worker_state=st,
    )
    assert elig.get("ok") is True
    assert session["accounting_position_discrepancy"]["conflicts"]


def test_d_retirement_blocked_with_open_orders(env, monkeypatch):
    session, engine, st, ex, _ = _recover_owned_and_external(env, monkeypatch)
    from research_charts.hlm_historical_session_retirement_v1 import assess_historical_session_retirement

    bad_snap = {**_flat_snap(), "open_orders_total": 1}
    assessment = assess_historical_session_retirement(
        session=session,
        exchange_snapshot=bad_snap,
        worker_state=st,
        position_authority={
            "long_state": "CONFIRMED_FLAT",
            "short_state": "CONFIRMED_FLAT",
            "current_long_qty": "0",
            "current_short_qty": "0",
            "conflicts": [],
        },
    )
    assert assessment.get("ok") is False
    assert assessment.get("reason") == "open_orders_remain"


def test_e_authorized_incomplete_retirement_preserves_discrepancy(env, monkeypatch):
    session, engine, st, ex, _ = _recover_owned_and_external(env, monkeypatch)
    assert st.accounting.long_qty == Decimal("0") and st.accounting.short_qty == Decimal("0")
    session["operator_historical_retirement_authorization"] = {
        "trade_generation": 20,
        "operator": "operator_test",
        "acknowledge_incomplete_accounting": True,
        "reason": "residual_fee_gap",
    }
    session["accounting_position_discrepancy"] = {"conflicts": ["fee_reconcile_tbd"]}
    session["historical_accounting_incomplete"] = False
    out = reconcile_historical_session_retirement(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=session,
        executor=ex,
        exchange_snapshot=_flat_snap(),
        positions_bundle=_flat_positions_bundle(),
        worker_state=st,
    )
    assert out.get("released") is True
    assert out.get("mode") in ("canonical_flat_release", "flat_release_with_documented_gaps")
    arch_path = out.get("archive_path")
    assert arch_path
    import json
    from pathlib import Path

    arch = json.loads(Path(arch_path).read_text(encoding="utf-8"))
    assert arch.get("accounting_position_discrepancy") or session.get("accounting_position_discrepancy")
    if out.get("mode") == "flat_release_with_documented_gaps":
        assert session.get("historical_accounting_incomplete") is True
    assert session.get("entry_submit_status") == FLAT_RECONCILE_STATUS


def test_f_canonical_retirement_full_tg20(env, monkeypatch):
    session, engine, st, ex, _ = _recover_owned_and_external(env, monkeypatch)
    out = reconcile_historical_session_retirement(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=session,
        executor=ex,
        exchange_snapshot=_flat_snap(),
        positions_bundle=_flat_positions_bundle(),
        worker_state=st,
    )
    assert out.get("released") is True
    assert out.get("mode") in ("canonical_flat_release", "flat_release_with_documented_gaps")
    assert int(session.get("trade_generation") or 0) == 21
    assert session.get("real_session_active") is False


def test_g_clean_start_after_retirement(env, monkeypatch):
    session, engine, st, ex, _ = _recover_owned_and_external(env, monkeypatch)
    reconcile_historical_session_retirement(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=session,
        executor=ex,
        exchange_snapshot=_flat_snap(),
        positions_bundle=_flat_positions_bundle(),
        worker_state=st,
    )
    gate = assess_automatic_clean_start_before_real_trade(
        session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("ok") is True


def test_h_operator_incomplete_when_ledger_residual(env, monkeypatch):
    from research_charts import hlm_setup_registry_v1 as reg_mod
    from research_charts.hlm_live_real_store_v1 import save_real_session

    reg_mod._save({_SYM: _SETUP})
    session = _tg20_session()
    session["entry_submit_status"] = "ORDER_CONFIRMED"
    session["attributed_external_closures"] = [_tg20_external_attributions()[0]]
    session.pop("position_authority", None)
    session["hedge_lifecycle_p1hfg"] = {"hedge_state": None, "tp_state": None}
    save_real_session(session)
    obs = _tp_order_obs_filled()
    from research_charts.hlm_order_authority_v1 import ingest_ws_order_row

    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": _TP_OID,
            "orderStatus": "Filled",
            "cumExecQty": "125",
            "qty": "125",
            "leavesQty": "0",
            "side": "Buy",
            "positionIdx": 2,
            "updatedTime": "1797069327000",
        }
    )
    own = resolve_order_ownership(obs, session_doc=session)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = 20
    _seed_worker_tg20(st)
    ex = SimpleNamespace(_om_or_load=lambda: _fake_om_tg20_full())
    recover_owned_order_executions(engine, st, symbol=_SYM, session_doc=session, observation=obs, executor=ex, ownership=own)
    ext = recover_attributed_external_position_closures(engine, st, session, symbol=_SYM, executor=ex)
    assert ext.get("ledger_flat") is False
    assert st.accounting.short_qty == Decimal("0")
    assert st.accounting.long_qty == Decimal("500")
    session["operator_historical_retirement_authorization"] = {
        "trade_generation": 20,
        "operator": "operator_test",
        "acknowledge_incomplete_accounting": True,
    }
    out = reconcile_historical_session_retirement(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=session,
        executor=ex,
        exchange_snapshot=_flat_snap(),
        positions_bundle=_flat_positions_bundle(),
        worker_state=st,
    )
    assert out.get("mode") == "operator_authorized_incomplete"
    assert session.get("entry_submit_status") == HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS
    assert session.get("historical_accounting_incomplete") is True
    gate = assess_automatic_clean_start_before_real_trade(
        session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("ok") is True