"""CLOSE_REST_CANCEL pending-intent finalization from cancel_results (Correction 3)."""

from __future__ import annotations

import pytest

from hlm.core.state_machine.snapshot_derive import PENDING_INTENT_SCHEMA
from hlm.core.trading_manager.coordinator_pending_intent import finalize_pending_intent_from_submit_out
from research_charts.hlm_trade_coordinator_v1 import ACTION_CLOSE_REST_CANCEL


@pytest.fixture
def coord_env(monkeypatch, tmp_path):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    yield


def _doc_with_pending(*, status: str = "pending") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": 3,
        "pending_intent": {
            "schema": PENDING_INTENT_SCHEMA,
            "action": ACTION_CLOSE_REST_CANCEL,
            "action_id": "tc-CLOSE_REST_CANCEL-test",
            "status": status,
        },
    }


def test_terminal_cancel_results_finalize_completed(coord_env):
    doc = _doc_with_pending()
    pi = finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        action=ACTION_CLOSE_REST_CANCEL,
        submit_out={
            "ok": True,
            "cancel_results": [{"ok": True, "terminal_confirmed": True}],
        },
        action_id="tc-CLOSE_REST_CANCEL-test",
    )
    assert pi is not None
    assert pi.get("status") == "completed"
    assert pi.get("outcome") == "cancel_confirmed"


def test_unconfirmed_cancel_does_not_complete(coord_env):
    doc = _doc_with_pending()
    pi = finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        action=ACTION_CLOSE_REST_CANCEL,
        submit_out={
            "ok": True,
            "cancel_results": [{"ok": True, "terminal_confirmed": False}],
        },
        action_id="tc-CLOSE_REST_CANCEL-test",
    )
    assert pi is not None
    assert pi.get("status") == "acked"
    assert pi.get("outcome") == "exchange_ack"