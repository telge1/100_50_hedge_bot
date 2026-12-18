"""Worker dependent paths block when PA session persist fails (Phase 5b.8c)."""

from __future__ import annotations

from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from hlm.reconciliation.worker_dependent_evidence import (
    CONFIRMED_POSITION_STATUS_STALE,
    block_worker_dependent_position_evidence,
    merge_pa_persist_failure_block_onto_disk_doc,
)
from hlm.reconciliation.post_fill_reconcile import dependent_position_writes_blocked


def test_block_worker_dependent_position_evidence_sets_stale_snapshot() -> None:
    session = {
        "symbol": "DOGEUSDT",
        "trade_generation": 3,
        "position_authority": {"freshness": "hint_only"},
        "accounting_position_discrepancy": {"conflicts": ["accounting_long_mismatch"]},
        "execution_accounting_recovery_recommended": True,
        "confirmed_position_snapshot": {"status": "confirmed", "long_qty": "1", "trade_generation": 3},
    }
    block_worker_dependent_position_evidence(session)
    assert "position_authority" not in session
    assert session.get("accounting_position_discrepancy") is not None
    assert session.get("execution_accounting_recovery_recommended") is True
    snap = session["confirmed_position_snapshot"]
    assert snap["status"] == CONFIRMED_POSITION_STATUS_STALE
    assert "position_authority_session_persist_failed" in snap.get("reconciliation_blockers", [])
    assert dependent_position_writes_blocked(session)


def test_merge_block_skips_newer_disk_generation() -> None:
    disk = {
        "trade_generation": 5,
        "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        "accounting_position_discrepancy": {"conflicts": ["accounting_long_mismatch"]},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 5,
            "long_qty": "200",
        },
    }
    session = {"trade_generation": 3}
    merge_pa_persist_failure_block_onto_disk_doc(
        disk,
        session_doc=session,
        session_patch_unset=SESSION_PATCH_UNSET,
    )
    assert disk["position_authority"]["current_long_qty"] == "200"
    assert disk["confirmed_position_snapshot"]["status"] == "confirmed"
    assert disk.get("accounting_position_discrepancy") is not None


def test_block_marks_stale_when_snapshot_missing() -> None:
    session = {
        "trade_generation": 2,
        "position_authority": {"freshness": "fresh"},
    }
    block_worker_dependent_position_evidence(session)
    snap = session["confirmed_position_snapshot"]
    assert snap["status"] == CONFIRMED_POSITION_STATUS_STALE
    assert "position_authority_session_persist_failed" in snap.get("reconciliation_blockers", [])


def test_merge_block_same_revision_confirmed_marks_stale() -> None:
    disk = {
        "state_revision": 5,
        "trade_generation": 2,
        "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "long_qty": "200",
        },
    }
    session = {"trade_generation": 2}
    applied = merge_pa_persist_failure_block_onto_disk_doc(
        disk,
        session_doc=session,
        session_patch_unset=SESSION_PATCH_UNSET,
        pre_failure_baseline_revision=5,
    )
    assert applied is True
    assert disk["confirmed_position_snapshot"]["status"] == "stale"
    assert "position_authority_session_persist_failed" in disk["confirmed_position_snapshot"]["reconciliation_blockers"]


def test_merge_block_marks_stale_when_disk_snapshot_missing() -> None:
    from hlm.persistence.session_patch import SESSION_PATCH_UNSET

    disk = {"trade_generation": 2, "position_authority": {"freshness": "fresh"}}
    session = {"trade_generation": 2}
    merge_pa_persist_failure_block_onto_disk_doc(
        disk,
        session_doc=session,
        session_patch_unset=SESSION_PATCH_UNSET,
    )
    assert "position_authority" not in disk
    assert disk["confirmed_position_snapshot"]["status"] == CONFIRMED_POSITION_STATUS_STALE


def test_block_skips_snapshot_when_generation_moved_in_memory() -> None:
    session = {
        "trade_generation": 4,
        "position_authority": {"freshness": "fresh"},
        "confirmed_position_snapshot": {"status": "confirmed", "trade_generation": 3, "long_qty": "1"},
    }
    block_worker_dependent_position_evidence(session)
    assert "position_authority" not in session
    assert session["confirmed_position_snapshot"]["status"] == "confirmed"