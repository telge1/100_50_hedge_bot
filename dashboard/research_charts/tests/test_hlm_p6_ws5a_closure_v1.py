"""P6-WS-5A — lifecycle accounting and projection closure."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_central_state_snapshot_v1 import S9_EXIT_RECONCILIATION, derive_hlm_main_state
from research_charts.hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    maybe_finalize_flat_accounting_recovery_at_worker_tick,
    session_accounting_recovery_pending,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
    ledger_exec_qty_for_order,
    reconcile_recovery_exec_state,
    recover_owned_order_executions,
)

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM


def _flat_snap():
    return {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }


def _session(**kw):
    base = "hlm-dogeusdt-ws5a"
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=1)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "entry-oid-ws5a",
                "order_link_id": link,
            },
        },
    }
    sess.update(kw)
    return sess


def _seed_flat_authority(sess, *, direction: str = "long-primary"):
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": []},
            "positions_read": {"ok": True},
        },
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": "hlm-dogeusdt-ws5a"})
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    yield
    clear_recovery_cooldown_for_tests()


def test_flat_complete_accounting_normal_retirement(env):
    sess = _session()
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    _seed_flat_authority(sess)
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderLinkId": sess["order_map"][LIVE_ENTRY_REF]["order_link_id"],
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-ws5a")
    st.recorded_trade_generation = 18
    st.fills.append(
        HlmSetupFill(
            hedge_setup_id="hlm-dogeusdt-ws5a",
            symbol="DOGEUSDT",
            execution_id="e-complete",
            order_id="entry-oid-ws5a",
            order_link_id=link,
            timestamp="1",
            side="Buy",
            position_idx=1,
            action="main_long_open",
            qty=Decimal("500"),
            fill_price=Decimal("0.047"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="test",
        )
    )
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("released")
    assert not out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before + 1
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS


def test_flat_deficit_defers_generation_archival(env):
    sess = _session()
    _seed_flat_authority(sess)
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderLinkId": sess["order_map"][LIVE_ENTRY_REF]["order_link_id"],
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-ws5a")
    st.recorded_trade_generation = 18
    tg_before = sess["trade_generation"]
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("released")
    assert out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before
    assert LIVE_ENTRY_REF in sess["order_map"]
    assert sess["entry_submit_status"] == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    assert session_accounting_recovery_pending(sess)


def _flat_accounting_pending_session(env) -> tuple[dict, str, int]:
    from research_charts.hlm_live_real_store_v1 import save_real_session

    sess = _session()
    _seed_flat_authority(sess)
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    save_real_session(sess)
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-ws5a")
    st.recorded_trade_generation = 18
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("accounting_recovery_pending")
    assert session_accounting_recovery_pending(sess)
    tg_before = int(sess["trade_generation"])
    return sess, link, tg_before


def test_finalize_incomplete_rest_recovery_stays_pending(env):
    from research_charts.hlm_live_real_store_v1 import load_real_session

    sess, _link, tg_before = _flat_accounting_pending_session(env)

    class _Exec:
        def _om_or_load(self):
            return P5IncidentFakeOM()

    fin = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        executor=_Exec(),
        session_doc=sess,
    )
    assert fin
    assert not fin.get("finalized")
    assert fin.get("accounting_recovery_pending") is True
    sess = load_real_session("DOGEUSDT", sess["live_setup_id"]) or sess
    assert session_accounting_recovery_pending(sess)
    assert sess["trade_generation"] == tg_before
    assert sess["entry_submit_status"] == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS


def test_finalize_complete_rest_recovery_permits_retirement(env):
    from research_charts.hlm_live_real_store_v1 import load_real_session
    from research_charts.hlm_setup_actions_v1 import MAIN_LONG_CLOSE, MAIN_LONG_OPEN
    from research_charts.hlm_setup_ledger_v1 import replay_ledger

    sess, link, tg_before = _flat_accounting_pending_session(env)
    base = "hlm-dogeusdt-ws5a"
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=base,
            symbol="DOGEUSDT",
            execution_id="ws5a-entry",
            order_id="entry-oid-ws5a",
            order_link_id=link,
            timestamp="1",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.04711"),
            fee=Decimal("0.05"),
            fee_currency="USDT",
            data_source="test",
        ),
        HlmSetupFill(
            hedge_setup_id=base,
            symbol="DOGEUSDT",
            execution_id="ws5a-close",
            order_id="entry-oid-ws5a-close",
            order_link_id="",
            timestamp="2",
            side="Sell",
            position_idx=1,
            action=MAIN_LONG_CLOSE,
            qty=Decimal("500"),
            fill_price=Decimal("0.04711"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="test",
        ),
    ]
    st.accounting = replay_ledger(st.fills, hedge_setup_id=base, symbol="DOGEUSDT", data_source="test")
    engine._persist_fills(st)

    class _Exec:
        def _om_or_load(self):
            return P5IncidentFakeOM()

    sess = load_real_session("DOGEUSDT", sess["live_setup_id"]) or sess
    fin = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        executor=_Exec(),
        session_doc=sess,
    )
    assert fin and fin.get("finalized")
    assert fin.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    sess = load_real_session("DOGEUSDT", sess["live_setup_id"]) or sess
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert sess["trade_generation"] == tg_before + 1
    assert not session_accounting_recovery_pending(sess)


def test_entry_start_blocked_while_accounting_pending(env):
    sess = _session(
        real_session_active=False,
        entry_submit_status=FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
        accounting_recovery_pending={"trade_generation": 18},
    )
    block = assess_entry_start_dedup(sess, setup_id="hlm-dogeusdt-ws5a", open_orders=[])
    assert block.get("blocked")
    assert block.get("reason") == "accounting_recovery_pending"


def test_s9_cleared_when_long_authority_active_not_false_flat(env):
    sess = _session()
    sess["hedge_lifecycle_p1hfg"] = {"hedge_state": "HEDGE_FILLED", "hedge_cum_filled_qty": "250"}
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {
                "long": [{"size": "500", "avgPrice": "0.047", "positionIdx": 1}],
                "short": [{"size": "250", "avgPrice": "0.048", "positionIdx": 2}],
            },
            "positions_read": {"ok": True},
        },
    )
    from research_charts.hlm_position_authority_v1 import read_position_authority_bundle

    sess["position_authority"] = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    sess["accounting"] = {"long_qty": "500", "short_qty": "250"}
    state = derive_hlm_main_state(sess)
    assert state["main_state"] != S9_EXIT_RECONCILIATION


def test_short_primary_flat_accounting_pending_same_contract(env):
    sess = _session()
    _seed_flat_authority(sess)
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderStatus": "Filled",
            "cumExecQty": "300",
            "positionIdx": 2,
            "side": "Sell",
            "updatedTime": "1",
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-ws5a")
    st.recorded_trade_generation = 18
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
    )
    assert out.get("accounting_recovery_pending")
    assert sess["entry_submit_status"] == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS


def test_partial_tp_overlay_uses_order_authority_trigger(env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_amend_gate_v1.partial_tp_native_amend_enabled",
        lambda: True,
    )
    sess = _session()
    sess["hedge_lifecycle_p1hfg"] = {
        "tp_ack": True,
        "tp_state": "TP_ACTIVE",
        "tp_order_id": "tp-oid",
    }
    sess["order_map"]["ll-tp"] = {
        "order_id": "tp-oid",
        "chart_kind": "hedge_close_partial_tp",
        "hedge_action": "hedge_close_25",
        "confirmed_trigger_price": "0.040",
    }
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "tp-oid",
            "orderStatus": "Untriggered",
            "triggerPrice": "0.045",
            "qty": "125",
            "cumExecQty": "0",
            "updatedTime": "1",
        }
    )
    preview = {
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "ll-tp",
                "trigger_price_exchange": "0.040",
            }
        ]
    }
    row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-ws5a-live",
        session=sess,
        preview=preview,
    )
    assert row is not None
    assert row["price"] == pytest.approx(0.045)


def test_refresh_overlay_restores_entry_when_session_active(env):
    sess = _session()
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {
                "long": [{"size": "500", "avgPrice": "0.04711", "positionIdx": 1}],
                "short": [],
            },
            "positions_read": {"ok": True},
        },
    )
    ov = build_real_market_entry_fill_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-ws5a",
        session=sess,
        preview={"strategy": {"entry_type": "Market"}},
    )
    assert ov is not None
    assert ov.get("axis_price_label") == "0.04711"
    sess["real_session_active"] = False
    sess["trade_generation"] = 99
    assert build_real_market_entry_fill_overlay(symbol="DOGEUSDT", setup_id="hlm-dogeusdt-ws5a", session=sess, preview={}) is None


def test_dedupe_marker_without_fill_allows_single_apply(env):
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-ws5a")
    st.dedupe_store().mark("marker-only-exec")
    reconcile_recovery_exec_state(st, "marker-only-exec")
    assert not st.dedupe_store().seen("marker-only-exec")


def test_fill_without_dedupe_marker_recovers_once(env):
    from research_charts.hlm_live_real_store_v1 import save_real_session

    sess = _session()
    save_real_session(sess)
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1",
        }
    )
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderLinkId": link,
            "execId": "fill-no-marker",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.047",
            "execFee": "0",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )

    class _Exec:
        def _om_or_load(self):
            return om

    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-dogeusdt-ws5a")
    st.recorded_trade_generation = 18
    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-ws5a",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
        }
    )["observation"]
    own = resolve_order_ownership(obs, session_doc=sess)
    rec = recover_owned_order_executions(
        engine, st, symbol="DOGEUSDT", session_doc=sess, observation=obs, executor=_Exec(), ownership=own
    )
    assert ledger_exec_qty_for_order(st, "entry-oid-ws5a") == Decimal("500")
    rec2 = recover_owned_order_executions(
        engine, st, symbol="DOGEUSDT", session_doc=sess, observation=obs, executor=_Exec(), ownership=own
    )
    assert ledger_exec_qty_for_order(st, "entry-oid-ws5a") == Decimal("500")
    assert rec.get("recovered") or rec2.get("skipped")