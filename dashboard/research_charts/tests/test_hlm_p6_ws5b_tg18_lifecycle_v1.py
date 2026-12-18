"""P6-WS-5B — tg18-inspired entry recovery, coordinator, initial TP, S9."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_central_state_snapshot_v1 import S9_EXIT_RECONCILIATION, derive_hlm_main_state
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_initial_tp_authorization_v1 import (
    initial_long_tp_worker_writes_authorized,
)
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile, read_position_authority_bundle
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC, evaluate_trade_coordinator
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import recover_owned_order_executions

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    base = "hlm-dogeusdt-ws5b-tg18"
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    clear_position_authority_store()
    clear_order_authority_store()
    yield base
    clear_position_authority_store()
    clear_order_authority_store()


def _tg18_session(base: str) -> dict:
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=52)
    hedge_link = setup_order_link_id(base, "hedge-open-50", generation=52)
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "entry_order_link_generation": 52,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-oid-tg18", "order_link_id": link},
            "ll-hedge-1": {"order_id": "hedge-oid", "order_link_id": hedge_link, "hedge_action": "hedge_open_50"},
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "hedge-oid",
            "hedge_order_link_id": hedge_link,
        },
    }


def _ledger(long_qty: str = "500") -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id="hlm-dogeusdt-ws5b-tg18",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal(long_qty),
        long_qty=Decimal(long_qty),
        long_avg=Decimal("0.04711"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.05"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="tg18-fixture",
        data_source="test",
        accounting_status="ok",
    )


def test_tg18_entry_recovery_then_not_s9_initial_tp_authorized(env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_real_initial_tp_authorization_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    base = env
    sess = _tg18_session(base)
    sid = sess["live_setup_id"]
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    save_real_session(sess)
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-tg18",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000001000",
            "positionIdx": 1,
        }
    )
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-oid",
            "orderLinkId": sess["order_map"]["ll-hedge-1"]["order_link_id"],
            "orderStatus": "Untriggered",
            "cumExecQty": "0",
            "triggerPrice": "0.046",
            "updatedTime": "1700000001000",
            "positionIdx": 2,
        }
    )
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sid,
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
    sess["position_authority"] = read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sid, trade_generation=18
    )
    sess["confirmed_position_snapshot"] = {
        "status": "confirmed",
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "long_qty": "500",
        "short_qty": "0",
        "long_avg": "0.04711",
    }
    om = P5IncidentFakeOM()
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-tg18",
            "orderLinkId": link,
            "execId": "tg18-ws5b-exec",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": "0.04711",
            "execFee": "0.05",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )

    class _Exec:
        def _om_or_load(self):
            return om

    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "entry-oid-tg18",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
        }
    )["observation"]
    own = resolve_order_ownership(obs, session_doc=sess)
    rec = recover_owned_order_executions(
        engine, st, symbol="DOGEUSDT", session_doc=sess, observation=obs, executor=_Exec(), ownership=own
    )
    assert st.accounting.long_qty == Decimal("500")
    msg = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "tg18-ws5b-exec",
                "orderId": "entry-oid-tg18",
                "orderLinkId": link,
                "execType": "Trade",
                "execQty": "500",
                "execPrice": "0.04711",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            }
        ],
    }
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "duplicate"
    sess["accounting"] = {"long_qty": "500", "short_qty": "0"}
    state = derive_hlm_main_state(sess)
    assert state["main_state"] != S9_EXIT_RECONCILIATION
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "action_lines": [],
        "strategy": {"planned_long_qty": "500"},
    }
    persist_initial_long_tp(hedge_setup_id=base, symbol="DOGEUSDT", price=Decimal("0.055"))
    preview["strategy"]["initial_long_tp_price"] = "0.055"
    preview["strategy"]["exit_phase"] = "initial"
    ledger = _ledger()
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id=sid,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {a["action"] for a in coord.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed
    auth = initial_long_tp_worker_writes_authorized(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id=sid,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=base,
    )
    assert auth.get("authorized"), auth
    assert rec.get("recovered")


def test_native_hedge_amend_preflight_requires_confirmed_hedge(env, monkeypatch):
    from decimal import Decimal as D

    import time

    from research_charts.hlm_live_hedge_stop_amend_v1 import hedge_stop_amend_preflight
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_hedge_stop_amend_v1.fetch_live_price_snapshot",
        lambda sym, **kw: LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=D("0.04548"),
            mark_price=D("0.04548"),
            source="test",
            fetched_at=time.time(),
            max_age_sec=30.0,
        ),
    )

    base = env
    sess = _tg18_session(base)
    line = {
        "live_line_ref": "ll-hedge-1",
        "hedge_action": "hedge_open_50",
        "exchange_status": "ACTIVE",
        "trigger_price_exchange": "0.046",
    }
    out = hedge_stop_amend_preflight(
        symbol="DOGEUSDT",
        session=sess,
        line=line,
        live_line_ref="ll-hedge-1",
        new_trigger_raw=Decimal("0.045"),
    )
    assert out.get("ok") is True