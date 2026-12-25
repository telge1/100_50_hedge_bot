"""Option 1 — REST-confirmed market entry execution recovery into worker ledger."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import (
    try_recover_live_entry_executions_after_rest_confirm,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_central_post_fill_reconcile_v1 import dependent_position_writes_blocked
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, RE_HEDGE_50
from research_charts.hlm_trade_coordinator_v1 import ACTION_RE_HEDGE_50, evaluate_trade_coordinator
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
)
from research_charts.hlm_live_hedge_stop_amend_v1 import hedge_stop_amend_preflight

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    base = "hlm-dogeusdt-opt1-entry"
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    yield {"base": base, "iso": iso}
    clear_recovery_cooldown_for_tests()


def _session(base: str, *, tg: int, oid: str, link: str, cum: str = "500") -> dict:
    sid = f"{base}-live"
    hedge_link = setup_order_link_id(base, "hedge-open-50", generation=tg)
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": tg,
        "entry_order_link_generation": tg,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": oid,
                "order_link_id": link,
                "trade_generation": tg,
                "cum_exec_qty": cum,
                "exchange_status": "Filled",
            },
            "ll-hedge-1": {
                "order_id": "hedge-oid",
                "order_link_id": hedge_link,
                "hedge_action": "hedge_open_50",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "hedge-oid",
            "hedge_order_link_id": hedge_link,
        },
    }


def _recover_entry(env, sess: dict, om: P5IncidentFakeOM, *, exec_rows: list[dict]) -> tuple[dict, HlmWorkerEngine, Any]:
    base = env["base"]
    oid = sess["order_map"][LIVE_ENTRY_REF]["order_id"]
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    for row in exec_rows:
        om.add_simulated_execution({**row, "symbol": "DOGEUSDT", "orderId": oid, "orderLinkId": link})
    save_real_session(sess)
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": oid,
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": sess["order_map"][LIVE_ENTRY_REF].get("cum_exec_qty", "500"),
            "updatedTime": "1700000001000",
            "positionIdx": 1,
        }
    )
    out = try_recover_live_entry_executions_after_rest_confirm(
        symbol="DOGEUSDT",
        hedge_setup_id=base,
        session=sess,
        executor=SimpleNamespace(_om=om, _om_or_load=lambda: om),
        rest_confirm={"filled_during_create": True, "cumExecQty": sess["order_map"][LIVE_ENTRY_REF].get("cum_exec_qty")},
    )
    from research_charts.hlm_live_real_worker_bridge_v1 import get_engine

    engine = get_engine(symbol="DOGEUSDT", setup_id=sess["live_setup_id"])
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = sess["trade_generation"]
    return out, engine, st


def test_market_entry_no_ws_execution_rest_recovery_ledger_500(env):
    base = env["base"]
    tg = 21
    link = setup_order_link_id(base, "live-entry", generation=tg)
    oid = "entry-opt1-oid"
    sess = _session(base, tg=tg, oid=oid, link=link)
    om = P5IncidentFakeOM()
    out, engine, st = _recover_entry(
        env,
        sess,
        om,
        exec_rows=[
            {
                "execId": f"{oid}-exec",
                "execType": "Trade",
                "execQty": "500",
                "execPrice": "0.04711",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            }
        ],
    )
    rec = out.get("entry_execution_recovery") or {}
    assert rec.get("recovered") is True, out
    assert st.accounting.long_qty == Decimal("500")


def test_delayed_ws_execution_no_double_booking(env):
    base = env["base"]
    tg = 22
    link = setup_order_link_id(base, "live-entry", generation=tg)
    oid = "entry-opt1-dedupe"
    sess = _session(base, tg=tg, oid=oid, link=link)
    om = P5IncidentFakeOM()
    out, engine, st = _recover_entry(
        env,
        sess,
        om,
        exec_rows=[
            {
                "execId": f"{oid}-exec",
                "execType": "Trade",
                "execQty": "500",
                "execPrice": "0.04711",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            }
        ],
    )
    assert st.accounting.long_qty == Decimal("500")
    rows = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": "DOGEUSDT",
                    "execId": f"{oid}-exec",
                    "orderId": oid,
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
    )
    assert rows[0].get("applied") == "duplicate"
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.fill_count == 1


def test_partial_fills_sum_to_ledger(env):
    base = env["base"]
    tg = 23
    link = setup_order_link_id(base, "live-entry", generation=tg)
    oid = "entry-opt1-partial"
    sess = _session(base, tg=tg, oid=oid, link=link, cum="500")
    sess["order_map"][LIVE_ENTRY_REF]["exchange_status"] = "PartiallyFilled"
    om = P5IncidentFakeOM()
    _, engine, st = _recover_entry(
        env,
        sess,
        om,
        exec_rows=[
            {
                "execId": f"{oid}-p1",
                "execType": "Trade",
                "execQty": "200",
                "execPrice": "0.047",
                "execFee": "0.02",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            },
            {
                "execId": f"{oid}-p2",
                "execType": "Trade",
                "execQty": "300",
                "execPrice": "0.0472",
                "execFee": "0.03",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            },
        ],
    )
    assert st.accounting.long_qty == Decimal("500")


def test_hedge_fill_enables_initial_tp_and_rehedge_line_draggable(env):
    base = env["base"]
    tg = 24
    sid = f"{base}-live"
    link = setup_order_link_id(base, "live-entry", generation=tg)
    oid = "entry-opt1-hedge-auth"
    sess = _session(base, tg=tg, oid=oid, link=link)
    from research_charts.hlm_logical_order_link_v1 import (
        apply_order_link_to_prepared_order,
    )

    hedge_link = apply_order_link_to_prepared_order(
        {},
        live_setup_id=sid,
        live_line_ref="ll-hedge-1",
        hedge_action="hedge_open_50",
        session_doc=sess,
    )
    sess["order_map"]["ll-hedge-1"]["order_link_id"] = hedge_link
    om = P5IncidentFakeOM()
    _, engine, st = _recover_entry(
        env,
        sess,
        om,
        exec_rows=[
            {
                "execId": f"{oid}-exec",
                "execType": "Trade",
                "execQty": "500",
                "execPrice": "0.04711",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            }
        ],
    )
    assert st.accounting.long_qty == Decimal("500")
    om.add_simulated_execution(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-oid",
            "orderLinkId": hedge_link,
            "execId": "hedge-exec-opt1",
            "execType": "Trade",
            "execQty": "250",
            "execPrice": "0.046",
            "execFee": "0.03",
            "feeCurrency": "USDT",
            "side": "Sell",
            "positionIdx": 2,
        }
    )
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-oid",
            "orderLinkId": hedge_link,
            "orderStatus": "Filled",
            "cumExecQty": "250",
            "updatedTime": "1700000002000",
            "positionIdx": 2,
        }
    )
    from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
    from research_charts.hlm_worker_execution_accounting_recovery_v1 import recover_owned_order_executions

    hobs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-oid",
            "orderLinkId": hedge_link,
            "orderStatus": "Filled",
            "cumExecQty": "250",
        }
    )["observation"]
    recover_owned_order_executions(
        engine,
        st,
        symbol="DOGEUSDT",
        session_doc=sess,
        observation=hobs,
        executor=SimpleNamespace(_om=om, _om_or_load=lambda: om),
        ownership=resolve_order_ownership(hobs, session_doc=sess),
    )
    assert st.accounting.short_qty == Decimal("250")
    from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile

    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=tg,
        reconcile={
            "ok": True,
            "positions": {
                "long": [{"size": "500", "avgPrice": "0.04711", "positionIdx": 1}],
                "short": [{"size": "250", "avgPrice": "0.046", "positionIdx": 2}],
            },
            "positions_read": {"ok": True},
        },
    )
    sess["confirmed_position_snapshot"] = {
        "status": "confirmed",
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "long_qty": "500",
        "short_qty": "250",
        "long_avg": "0.04711",
        "short_avg": "0.046",
    }
    sess["hedge_lifecycle_p1hfg"]["hedge_state"] = "HEDGE_FILLED"
    sess["hedge_lifecycle_p1hfg"]["hedge_cum_filled_qty"] = "250"
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "action_lines": [{"live_line_ref": "ll-hedge-1", "hedge_action": "hedge_open_50"}],
        "strategy": {"planned_long_qty": "500", "exit_phase": "hedged"},
    }
    assert dependent_position_writes_blocked(sess) is False
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id=sid,
        accounting_long=st.accounting.long_qty,
        accounting_short=st.accounting.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {a["action"] for a in coord.get("allowed_actions") or []}
    assert HEDGE_CLOSE_25 in allowed or RE_HEDGE_50 in allowed or ACTION_RE_HEDGE_50 in allowed, coord
    amend = hedge_stop_amend_preflight(
        symbol="DOGEUSDT",
        session=sess,
        line={
            "live_line_ref": "ll-hedge-1",
            "hedge_action": "hedge_open_50",
            "exchange_status": "ACTIVE",
            "trigger_price_exchange": "0.046",
        },
        live_line_ref="ll-hedge-1",
        new_trigger_raw=Decimal("0.045"),
    )
    assert amend.get("ok") is True