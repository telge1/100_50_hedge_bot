"""Worker dependent paths block when PA session persist fails (Phase 5b.8c)."""

from __future__ import annotations

from hlm.reconciliation.worker_dependent_evidence import (
    CONFIRMED_POSITION_STATUS_STALE,
    block_worker_dependent_position_evidence,
)
from hlm.reconciliation.post_fill_reconcile import dependent_position_writes_blocked


def test_block_worker_dependent_position_evidence_sets_stale_snapshot() -> None:
    session = {
        "symbol": "DOGEUSDT",
        "position_authority": {"freshness": "hint_only"},
        "confirmed_position_snapshot": {"status": "confirmed", "long_qty": "1"},
    }
    block_worker_dependent_position_evidence(session)
    assert "position_authority" not in session
    snap = session["confirmed_position_snapshot"]
    assert snap["status"] == CONFIRMED_POSITION_STATUS_STALE
    assert "position_authority_session_persist_failed" in snap.get("reconciliation_blockers", [])
    assert dependent_position_writes_blocked(session)