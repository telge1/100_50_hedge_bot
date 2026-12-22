"""TG44 — DYNAMIC_BE_EXIT_SYNC pending intent finalization + worker readiness visibility."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_central_state_snapshot_v1 import TERMINAL_PENDING_INTENT_STATUSES, normalize_pending_intent
from research_charts.hlm_live_real_dynamic_be_authorization_v1 import (
    dynamic_be_exit_sync_confirm_evidence_complete,
    try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed,
)
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC
from research_charts.hlm_worker_setup_readiness_v1 import publish_worker_setup_readiness_from_session
from research_charts.hlm_worker_status_v1 import load_worker_status
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")


def _leg(*, key: str, price: str, rev: str, tg: int = 44, confirmed_at: float | None = None) -> dict:
    return {
        "leg": key,
        "exit_phase_owner": "dynamic",
        "trade_generation": tg,
        "requested_normalized_price": price,
        "exchange_confirmed_price": price,
        "confirmed_price": price,
        "confirmation_status": "exchange_confirmed",
        "applied_exit_revision": rev,
        "confirmed_at": confirmed_at if confirmed_at is not None else time.time(),
    }


def _session(*, legs: dict | None = None, pi_status: str = "acked") -> dict:
    started = time.time() - 1.0
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 44,
        "pending_intent": {
            "schema": "p3_pending_intent_v1",
            "action": ACTION_DYNAMIC_BE_EXIT_SYNC,
            "action_id": "tc-DYNAMIC_BE_EXIT_SYNC-test",
            "status": pi_status,
            "started_at": started,
            "outcome": "exchange_ack",
        },
        "exit_legs": legs or {},
    }


def test_ack_only_without_leg_confirm_evidence_stays_open():
    sess = _session(legs={})
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False
    assert try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
    ) is None
    assert normalize_pending_intent(sess["pending_intent"])["status"] == "acked"


def test_both_legs_confirmed_finalize_to_completed():
    rev = "rev-tg44-be-sync-1"
    now = time.time()
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04813", rev=rev, confirmed_at=now),
            "short_sl": _leg(key="short_sl", price="0.04813", rev=rev, confirmed_at=now),
        }
    )
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is True
    out = try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    assert out is not None
    assert out["status"] == "completed"
    assert out["outcome"] == "exit_sync_confirmed"


def test_one_leg_confirmed_does_not_finalize():
    rev = "rev-partial"
    sess = _session(legs={"long_tp": _leg(key="long_tp", price="0.04813", rev=rev)})
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_stale_leg_generation_blocks_finalize():
    rev = "rev-wrong-gen"
    now = time.time()
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04813", rev=rev, tg=43, confirmed_at=now),
            "short_sl": _leg(key="short_sl", price="0.04813", rev=rev, confirmed_at=now),
        }
    )
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_stale_leg_timestamp_before_intent_start_blocks_finalize():
    rev = "rev-stale-ts"
    started = float(_session()["pending_intent"]["started_at"])
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04810", rev=rev, confirmed_at=started - 5),
            "short_sl": _leg(key="short_sl", price="0.04810", rev=rev, confirmed_at=started - 5),
        }
    )
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_finalize_idempotent_when_already_completed():
    rev = "rev-idem"
    now = time.time()
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04813", rev=rev, confirmed_at=now),
            "short_sl": _leg(key="short_sl", price="0.04813", rev=rev, confirmed_at=now),
        },
        pi_status="acked",
    )
    try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    pi1 = normalize_pending_intent(sess["pending_intent"])
    again = try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    assert pi1["status"] == "completed"
    assert again is None or normalize_pending_intent(sess["pending_intent"])["status"] == "completed"


def test_worker_readiness_unresolved_intent_informational_only_not_recovery():
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04813", rev="r1"),
            "short_sl": _leg(key="short_sl", price="0.04813", rev="r1"),
        }
    )
    publish_worker_setup_readiness_from_session(
        session_doc=sess,
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    st = load_worker_status()
    row = (st.get("setup_state") or {}).get("hlm-dogeusdt-baee881d-live") or {}
    assert row.get("hlm_execution_status") == "OK"
    assert "unresolved_pending_intent" in (row.get("readiness_conflicts") or [])


def test_worker_readiness_accounting_conflict_surfaces_recovery_pending():
    sess = _session(legs={})
    sess["accounting_recovery_remaining_deficits"] = ["long_qty"]
    publish_worker_setup_readiness_from_session(
        session_doc=sess,
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    row = (load_worker_status().get("setup_state") or {}).get("hlm-dogeusdt-baee881d-live") or {}
    assert row.get("hlm_execution_status") == "RECOVERY_PENDING"
    assert "accounting_residual_deficits" in (row.get("readiness_conflicts") or [])


def test_confirm_evidence_missing_confirmed_at_blocks():
    rev = "rev-no-ts"
    leg = _leg(key="long_tp", price="0.04813", rev=rev)
    leg.pop("confirmed_at", None)
    sess = _session(
        legs={
            "long_tp": leg,
            "short_sl": _leg(key="short_sl", price="0.04813", rev=rev),
        }
    )
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_confirm_evidence_missing_requested_normalized_blocks_even_with_confirmed_price():
    rev = "rev-no-req"
    leg = _leg(key="long_tp", price="0.04813", rev=rev)
    leg.pop("requested_normalized_price", None)
    sess = _session(
        legs={
            "long_tp": leg,
            "short_sl": _leg(key="short_sl", price="0.04813", rev=rev),
        }
    )
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_confirm_evidence_missing_revision_blocks():
    now = time.time()
    leg_a = _leg(key="long_tp", price="0.04813", rev="rev-a", confirmed_at=now)
    leg_b = _leg(key="short_sl", price="0.04813", rev="", confirmed_at=now)
    leg_b.pop("applied_exit_revision", None)
    sess = _session(legs={"long_tp": leg_a, "short_sl": leg_b})
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_confirm_evidence_mismatched_revision_blocks():
    now = time.time()
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04813", rev="rev-a", confirmed_at=now),
            "short_sl": _leg(key="short_sl", price="0.04813", rev="rev-b", confirmed_at=now),
        }
    )
    assert dynamic_be_exit_sync_confirm_evidence_complete(sess) is False


def test_build_exit_leg_record_exchange_confirmed_provides_gate_fields(monkeypatch):
    from research_charts import hlm_live_real_exit_leg_v1 as leg_mod

    def _confirmed(*_a, **_k):
        return "0.04813", "exchange_confirmed", {"requested_normalized_price": "0.04813"}

    monkeypatch.setattr(leg_mod, "reconcile_trading_stop_price", _confirmed)
    sess = {
        "symbol": "DOGEUSDT",
        "trade_generation": 44,
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "dynamic_exits_armed": True,
    }
    row = leg_mod.build_exit_leg_record(
        leg="long_tp",
        symbol="DOGEUSDT",
        session_doc=sess,
        prep={"body": {"takeProfit": "0.04813"}},
        submit={"ok": True, "exchange_success": True, "confirm": {"ok": True}},
        existing=None,
        want_price="0.04813",
        exit_revision="rev-writer-1",
        executor=object(),
    )
    assert row.get("requested_normalized_price")
    assert float(row.get("confirmed_at") or 0) > 0
    assert str(row.get("applied_exit_revision") or "") == "rev-writer-1"
    assert row.get("confirmation_status") == "exchange_confirmed"
    assert row.get("exchange_confirmed_price")


def test_worker_readiness_fault_setup_not_overwritten():
    from research_charts.hlm_worker_status_v1 import save_worker_status

    sid = "hlm-dogeusdt-baee881d-live"
    save_worker_status(
        {
            "setup_state": {
                sid: {
                    "hlm_execution_status": "FAULT",
                    "execution_fault": True,
                }
            },
            "hlm_execution_status": "FAULT",
        }
    )
    sess = _session(legs={})
    sess["accounting_recovery_remaining_deficits"] = ["long_qty"]
    out = publish_worker_setup_readiness_from_session(session_doc=sess, live_setup_id=sid)
    assert out.get("skipped") is True
    assert out.get("reason") == "execution_fault_active"
    row = (load_worker_status().get("setup_state") or {}).get(sid) or {}
    assert row.get("hlm_execution_status") == "FAULT"


def test_worker_readiness_ok_after_intent_completed():
    rev = "rev-ok"
    now = time.time()
    sess = _session(
        legs={
            "long_tp": _leg(key="long_tp", price="0.04813", rev=rev, confirmed_at=now),
            "short_sl": _leg(key="short_sl", price="0.04813", rev=rev, confirmed_at=now),
        }
    )
    try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    pi = normalize_pending_intent(sess["pending_intent"])
    assert str(pi.get("status") or "").lower() in TERMINAL_PENDING_INTENT_STATUSES
    publish_worker_setup_readiness_from_session(
        session_doc=sess,
        live_setup_id="hlm-dogeusdt-baee881d-live",
    )
    row = (load_worker_status().get("setup_state") or {}).get("hlm-dogeusdt-baee881d-live") or {}
    assert row.get("hlm_execution_status") == "OK"