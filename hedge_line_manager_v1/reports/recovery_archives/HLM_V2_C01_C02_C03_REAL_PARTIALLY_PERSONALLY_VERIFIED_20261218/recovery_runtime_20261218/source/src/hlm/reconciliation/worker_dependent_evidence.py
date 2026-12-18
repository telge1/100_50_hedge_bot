"""Fail-closed worker dependent position evidence (no post_fill / PA integration cycle)."""

from __future__ import annotations

import time as _time
from typing import Any

from hlm.observability import ComponentId, log_decision
from hlm.persistence.session_patch import merge_session_doc_patch

CONFIRMED_POSITION_SNAPSHOT_SCHEMA = "hlm_confirmed_position_snapshot_v1"
CONFIRMED_POSITION_STATUS_STALE = "stale"
PA_PERSIST_FAILURE_REASON = "position_authority_session_persist_failed"


def _generation_matches(session_doc: dict[str, Any], snap: dict[str, Any]) -> bool:
    sess_gen = session_doc.get("trade_generation")
    snap_gen = snap.get("trade_generation")
    if sess_gen is None and snap_gen is None:
        return True
    if sess_gen is None or snap_gen is None:
        return False
    return str(sess_gen) == str(snap_gen)


def _safe_state_revision(doc: dict[str, Any] | None) -> int:
    if not isinstance(doc, dict):
        return 0
    raw = doc.get("state_revision")
    try:
        return int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        return 0


def safe_rest_confirmation_seq(doc: dict[str, Any] | None) -> int:
    """Monotonic REST publish identity from on-disk or in-memory confirmed snapshot."""
    if not isinstance(doc, dict):
        return 0
    snap = doc.get("confirmed_position_snapshot")
    if not isinstance(snap, dict):
        return 0
    raw = snap.get("rest_confirmation_seq")
    try:
        return int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        return 0


def pa_persist_failure_row_applies_to_session(
    row: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
) -> bool:
    if not row.get("position_authority_persist_failed"):
        return False
    sym = str(row.get("symbol") or "").upper()
    if sym != str(symbol).upper():
        return False
    if str(row.get("live_setup_id") or "") != str(live_setup_id):
        return False
    sess_gen = session_doc.get("trade_generation")
    row_gen = row.get("trade_generation")
    if sess_gen is not None:
        if row_gen is None:
            return False
        if str(sess_gen) != str(row_gen):
            return False
    return True


def _stale_snapshot_from_prev(
    prev: dict[str, Any],
    *,
    session_doc: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    stale_snap = dict(prev)
    stale_snap.pop("position_authority", None)
    blockers = list(stale_snap.get("reconciliation_blockers") or [])
    if reason not in blockers:
        blockers.append(reason)
    if session_doc.get("trade_generation") is not None:
        stale_snap.setdefault("trade_generation", session_doc.get("trade_generation"))
    return {
        **stale_snap,
        "schema": CONFIRMED_POSITION_SNAPSHOT_SCHEMA,
        "status": CONFIRMED_POSITION_STATUS_STALE,
        "reconciliation_blockers": blockers,
        "invalidated_at": _time.time(),
    }


def block_worker_dependent_position_evidence(
    session_doc: dict[str, Any],
    *,
    reason: str = PA_PERSIST_FAILURE_REASON,
) -> None:
    """Invalidate in-memory PA/snapshot for dependent economics; keep accounting discrepancy fields."""
    session_doc.pop("position_authority", None)
    prev = dict(session_doc.get("confirmed_position_snapshot") or {})
    if prev and not _generation_matches(session_doc, prev):
        if session_doc.get("trade_generation") is not None and prev.get("trade_generation") is None:
            prev = {}
        else:
            log_decision(
                ComponentId.RECONCILIATION,
                event_name="position_authority_persist_blocked_dependent_skipped_snapshot",
                message="Skipped stale snapshot mutation for mismatched trade_generation",
                decision="skip",
                inputs={
                    "reason": reason,
                    "session_trade_generation": session_doc.get("trade_generation"),
                    "snapshot_trade_generation": prev.get("trade_generation"),
                },
            )
            return
    session_doc["confirmed_position_snapshot"] = _stale_snapshot_from_prev(
        prev,
        session_doc=session_doc,
        reason=reason,
    )
    blockers = list(session_doc["confirmed_position_snapshot"].get("reconciliation_blockers") or [])
    log_decision(
        ComponentId.RECONCILIATION,
        event_name="position_authority_persist_blocked_dependent",
        message="Dependent position evidence blocked after PA persist failure",
        decision="block",
        inputs={"reason": reason, "blockers": blockers},
    )


def disk_has_authoritative_recovery_after_baseline(
    disk_doc: dict[str, Any],
    *,
    baseline_confirmation_seq: int,
    baseline_revision: int | None = None,
    reason: str = PA_PERSIST_FAILURE_REASON,
) -> bool:
    """True only when REST confirmation identity advanced past pre-failure baseline."""
    del baseline_revision  # legacy witness only; not used for recovery
    snap = disk_doc.get("confirmed_position_snapshot")
    if not isinstance(snap, dict) or str(snap.get("status") or "") != "confirmed":
        return False
    snap_gen = snap.get("trade_generation")
    disk_gen = disk_doc.get("trade_generation")
    if disk_gen is not None and snap_gen is not None and str(disk_gen) != str(snap_gen):
        return False
    blockers = list(snap.get("reconciliation_blockers") or [])
    if reason in blockers:
        return False
    disk_seq = safe_rest_confirmation_seq(disk_doc)
    return disk_seq > int(baseline_confirmation_seq or 0)


def merge_pa_persist_failure_block_onto_disk_doc(
    disk_doc: dict[str, Any],
    *,
    session_doc: dict[str, Any],
    session_patch_unset: Any,
    reason: str = PA_PERSIST_FAILURE_REASON,
    pre_failure_baseline_revision: int | None = None,
    pre_failure_baseline_confirmation_seq: int | None = None,
    protected_disk_revision: int | None = None,
) -> bool:
    """Apply PA-failure block onto latest on-disk session without clobbering newer generations."""
    baseline_seq = int(
        pre_failure_baseline_confirmation_seq
        if pre_failure_baseline_confirmation_seq is not None
        else 0
    )
    del pre_failure_baseline_revision, protected_disk_revision
    sess_gen = session_doc.get("trade_generation")
    disk_gen = disk_doc.get("trade_generation")
    if sess_gen is not None and disk_gen is not None and str(sess_gen) != str(disk_gen):
        return False
    if sess_gen is not None and disk_gen is None:
        return False
    if disk_has_authoritative_recovery_after_baseline(
        disk_doc,
        baseline_confirmation_seq=baseline_seq,
        reason=reason,
    ):
        return False
    merge_session_doc_patch(disk_doc, {"position_authority": session_patch_unset})
    snap = disk_doc.get("confirmed_position_snapshot")
    prev = dict(snap) if isinstance(snap, dict) else {}
    if prev and not _generation_matches(session_doc, prev):
        if session_doc.get("trade_generation") is not None and prev.get("trade_generation") is None:
            prev = {}
        else:
            return False
    disk_doc["confirmed_position_snapshot"] = _stale_snapshot_from_prev(
        prev,
        session_doc=session_doc,
        reason=reason,
    )
    blockers = list(disk_doc["confirmed_position_snapshot"].get("reconciliation_blockers") or [])
    return reason in blockers


def worker_setup_pa_persist_latched(
    worker_state: Any,
    *,
    trade_generation: Any,
) -> bool:
    latch_gen = getattr(worker_state, "pa_persist_economics_latched_generation", None)
    if latch_gen is None:
        return False
    if trade_generation is None:
        return True
    return str(latch_gen) == str(trade_generation)


def pa_economics_recovery_session_patch(session_doc: dict[str, Any]) -> dict[str, Any]:
    """Narrow durable recovery write after fresh REST confirmation (no full sess_doc overwrite)."""
    patch: dict[str, Any] = {}
    snap = session_doc.get("confirmed_position_snapshot")
    if isinstance(snap, dict):
        patch["confirmed_position_snapshot"] = dict(snap)
    if "position_authority" in session_doc:
        patch["position_authority"] = session_doc.get("position_authority")
    return patch


def set_worker_setup_pa_persist_latch(
    worker_state: Any,
    *,
    trade_generation: Any,
) -> None:
    worker_state.pa_persist_economics_latched_generation = trade_generation


def clear_worker_setup_pa_persist_latch(worker_state: Any) -> None:
    worker_state.pa_persist_economics_latched_generation = None