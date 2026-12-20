"""TG26-B — Re-Hedge execution WS accounting completion (mirror partial TP lifecycle)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_coordinator_action_evidence_v1 import canonical_accounting_blocks_economics, economics_action_blocked
from research_charts.hlm_execution_accounting_gate_convergence_v1 import accounting_gate_blockers
from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
    mark_re_hedge_50_execution_accounting_complete,
    record_execution_ws_fill_exchange_confirmation,
)
from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC
from research_charts.hlm_central_post_fill_reconcile_v1 import collect_newly_applied_execution_ids


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)


_TG26_EXEC_ID = "tg26-rehedge-exec-applied-once"
_TG26_ORDER_ID = "c27f6cbc-e72a-4212-97c4-0ed20f95e648"


def _tg26_session_after_fill() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 26,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": "REHEDGE_FILLED",
            "rehedge_submitted_trigger": "0.05003",
        },
        "order_map": {
            "ll-5fd22c041bc1": {
                "order_id": _TG26_ORDER_ID,
                "hedge_action": "re_hedge_50",
                "confirmed_trigger_price": "0.05003",
                "exchange_status": "Filled",
            }
        },
    }


def test_tg26_shaped_execution_ws_then_mark_clears_accounting_gate():
    """Mirror worker bridge: record exchange fill, then mark after ledger apply."""
    sess = _tg26_session_after_fill()
    record_execution_ws_fill_exchange_confirmation(
        sess,
        action=RE_HEDGE_50,
        order_id=_TG26_ORDER_ID,
        cum_exec_qty="125",
    )
    assert sess["execution_accounting_pending"] == {"re_hedge_50": True}
    elc = sess["exchange_lifecycle_confirmations"]["re_hedge_50"]
    assert elc["exchange_fill_confirmed"] is True
    assert elc["accounting_complete"] is False
    assert elc["source"] == "execution_ws"

    mark_re_hedge_50_execution_accounting_complete(sess)

    assert "execution_accounting_pending" not in sess
    assert sess["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True
    blocked, reason = canonical_accounting_blocks_economics(sess)
    assert not blocked, reason
    dyn_blocked, dyn_reason = economics_action_blocked(sess, ACTION_DYNAMIC_BE_EXIT_SYNC)
    assert not dyn_blocked, dyn_reason
    assert not accounting_gate_blockers(sess)


def test_unaccounted_rehedge_fill_remains_blocked_without_mark():
    sess = _tg26_session_after_fill()
    record_execution_ws_fill_exchange_confirmation(
        sess,
        action=RE_HEDGE_50,
        order_id=_TG26_ORDER_ID,
        cum_exec_qty="125",
    )
    blocked, _ = canonical_accounting_blocks_economics(sess)
    assert blocked
    assert sess["execution_accounting_pending"]["re_hedge_50"] is True
    assert "execution_accounting_pending:re_hedge_50" in accounting_gate_blockers(sess)


def test_collect_newly_applied_skips_duplicate_and_stale():
    """Only applied==applied exec ids complete accounting in worker bridge."""
    rows = [
        {"applied": "applied", "exec_id": _TG26_EXEC_ID},
        {"applied": "duplicate_execution", "exec_id": "dup-exec"},
        {"applied": "stale_trade_generation", "exec_id": "stale-exec"},
    ]
    assert collect_newly_applied_execution_ids(rows) == [_TG26_EXEC_ID]


def test_mark_is_idempotent_after_prior_complete():
    sess = _tg26_session_after_fill()
    record_execution_ws_fill_exchange_confirmation(sess, action=RE_HEDGE_50, order_id=_TG26_ORDER_ID, cum_exec_qty="125")
    mark_re_hedge_50_execution_accounting_complete(sess)
    mark_re_hedge_50_execution_accounting_complete(sess)
    assert "execution_accounting_pending" not in sess
    assert sess["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True