"""P6-WS-5B — rehedge projection, refresh restoration, accounting-recovery pending."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay
from research_charts.hlm_live_real_projection_v1 import build_canonical_real_projection, project_hedge_order_for_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    clear_position_authority_store()
    clear_order_authority_store()
    yield
    clear_position_authority_store()
    clear_order_authority_store()


def test_rehedge_confirmed_not_planned_preview_status(env):
    base = "hlm-rehedge-ws5b"
    sid = f"{base}-live"
    hedge_link = setup_order_link_id(base, "re-hedge-50", generation=2)
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 3,
        "real_session_active": True,
        "order_map": {
            "ll-rh": {
                "order_id": "rh-oid",
                "order_link_id": hedge_link,
                "hedge_action": "re_hedge_50",
                "confirmed_trigger_price": "0.044",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "rh-oid",
        },
    }
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "rh-oid",
            "orderLinkId": hedge_link,
            "orderStatus": "Untriggered",
            "triggerPrice": "0.0445",
            "qty": "125",
            "cumExecQty": "0",
            "updatedTime": "1",
            "positionIdx": 2,
        }
    )
    preview = {
        "action_lines": [
            {
                "hedge_action": "re_hedge_50",
                "live_line_ref": "ll-rh",
                "trigger_price_exchange": "0.043",
                "exchange_status": "PLANNED",
            }
        ]
    }
    ov = build_real_hedge_open_overlay(symbol="DOGEUSDT", setup_id=sid, session=sess, preview=preview)
    assert ov is not None
    assert ov["price"] == pytest.approx(0.0445)
    assert ov["metadata"]["execution_status"] == "Untriggered"
    proj = project_hedge_order_for_session(sess, symbol="DOGEUSDT")
    assert proj and proj.get("confirmed_trigger_price") == "0.0445"
    panel = build_canonical_real_projection(sess, symbol="DOGEUSDT", preview=preview)
    assert panel.get("hedge_order", {}).get("confirmed_trigger_price") == "0.0445"


def test_refresh_active_session_entry_overlay_stale_generation_rejected(env):
    base = "hlm-refresh-ws5b"
    sid = f"{base}-live"
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 5,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "e1"}},
    }
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=5,
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": "100", "avgPrice": "0.05", "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )
    ov = build_real_market_entry_fill_overlay(
        symbol="DOGEUSDT", setup_id=base, session=sess, preview={"strategy": {"entry_type": "Market"}}
    )
    assert ov is not None
    sess["real_session_active"] = False
    sess["trade_generation"] = 99
    assert (
        build_real_market_entry_fill_overlay(
            symbol="DOGEUSDT", setup_id=base, session=sess, preview={"strategy": {"entry_type": "Market"}}
        )
        is None
    )


def test_draft_preview_prepare_writes_zero_exchange(monkeypatch, env, tmp_path):
    from research_charts.hlm_live_transfer_v1 import prepare_live_preview
    from research_charts.workspace_session import get_workspace, reset_workspace_for_tests

    reset_workspace_for_tests()
    ws = get_workspace()
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.rebuild_order_preparation",
        lambda doc, body: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_transfer_v1.save_preview",
        lambda *a, **k: None,
    )
    out = prepare_live_preview(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "100",
            "entry_type": "Limit",
            "limit_price": "0.05",
        },
        preview_root=tmp_path / "previews",
    )
    assert int(out.get("actual_exchange_writes") or 0) == 0


def test_accounting_pending_blocks_start_documents_operator_flat_recovery(env):
    from research_charts.hlm_live_flat_position_reconcile_v1 import recover_flat_real_session_operator

    base = "hlm-acct-pending"
    sid = f"{base}-live"
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": 18,
        "real_session_active": False,
        "entry_submit_status": FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
        "accounting_recovery_pending": {"trade_generation": 18, "exchange_snapshot": {"long_qty": 0, "short_qty": 0}},
        "order_map": {LIVE_ENTRY_REF: {"order_id": "e-pend"}},
    }
    block = assess_entry_start_dedup(sess, setup_id=base, open_orders=[])
    assert block.get("blocked") and block.get("reason") == "accounting_recovery_pending"
    out = recover_flat_real_session_operator(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        operator="test_operator",
        reason="ws5b_documentation",
        exchange_snapshot={
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        },
    )
    assert "recovery_reason" in out


def test_delayed_execution_stale_trade_generation_not_applied(env, monkeypatch):
    base = "hlm-gen-guard"
    link = setup_order_link_id(base, "live-entry", generation=1)
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": base})
    from research_charts.hlm_live_real_store_v1 import save_real_session

    sid = f"{base}-live"
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "trade_generation": 19,
            "entry_order_link_generation": 1,
            "real_session_active": True,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-g", "order_link_id": link}},
        }
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", base)
    st.recorded_trade_generation = 18
    msg = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "exec-stale-gen",
                "orderId": "oid-g",
                "orderLinkId": link,
                "execType": "Trade",
                "execQty": "500",
                "execPrice": "0.047",
                "execFee": "0.05",
                "feeCurrency": "USDT",
                "side": "Buy",
                "positionIdx": 1,
            }
        ],
    }
    rows = engine.ingest_ws_message(msg)
    assert rows[0].get("applied") == "stale_trade_generation"
    assert st.accounting.long_qty == Decimal("0")