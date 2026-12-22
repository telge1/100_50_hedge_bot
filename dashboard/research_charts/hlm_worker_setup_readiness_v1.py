"""Publish per-setup worker readiness from session accounting / pending-intent state."""

from __future__ import annotations

from typing import Any

from .hlm_central_state_snapshot_v1 import TERMINAL_PENDING_INTENT_STATUSES, normalize_pending_intent
from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending
from .hlm_worker_status_v1 import load_worker_status, save_worker_status


def _accounting_recovery_conflicts(session_doc: dict[str, Any] | None) -> list[str]:
    sess = session_doc or {}
    conflicts: list[str] = []
    if session_accounting_recovery_pending(sess):
        conflicts.append("accounting_recovery_pending")
    pending_exec = sess.get("execution_accounting_pending") or {}
    if isinstance(pending_exec, dict) and any(bool(v) for v in pending_exec.values()):
        conflicts.append("execution_accounting_pending")
    deficits = sess.get("accounting_recovery_remaining_deficits")
    if isinstance(deficits, list) and deficits:
        conflicts.append("accounting_residual_deficits")
    return conflicts


def _readiness_conflicts(session_doc: dict[str, Any] | None) -> list[str]:
    sess = session_doc or {}
    conflicts = list(_accounting_recovery_conflicts(sess))
    pi = normalize_pending_intent(sess.get("pending_intent"))
    if pi and str(pi.get("status") or "").lower() not in TERMINAL_PENDING_INTENT_STATUSES:
        conflicts.append("unresolved_pending_intent")
    return conflicts


def publish_worker_setup_readiness_from_session(
    *,
    session_doc: dict[str, Any] | None,
    live_setup_id: str,
) -> dict[str, Any]:
    """Mirror session recovery / pending state into worker status (non-FAULT setups only)."""
    sid = str(live_setup_id or "")
    if not sid:
        return {"skipped": True, "reason": "no_live_setup_id"}
    cur = load_worker_status()
    setup_row = dict((cur.get("setup_state") or {}).get(sid) or {})
    if str(setup_row.get("hlm_execution_status") or "") == "FAULT" or setup_row.get("execution_fault"):
        return {"skipped": True, "reason": "execution_fault_active"}
    conflicts = _readiness_conflicts(session_doc)
    accounting_conflicts = _accounting_recovery_conflicts(session_doc)
    status = "RECOVERY_PENDING" if accounting_conflicts else "OK"
    patch = {
        "setup_state": {
            sid: {
                "hlm_execution_status": status,
                "readiness_conflicts": conflicts or None,
            }
        }
    }
    if status == "RECOVERY_PENDING":
        patch["hlm_execution_status"] = "RECOVERY_PENDING"
    elif str(cur.get("hlm_execution_status") or "") != "FAULT":
        patch["hlm_execution_status"] = "OK"
    save_worker_status(patch)
    return {"hlm_execution_status": status, "readiness_conflicts": conflicts}