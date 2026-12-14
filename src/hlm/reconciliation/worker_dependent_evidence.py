"""Fail-closed worker dependent position evidence (no post_fill / PA integration cycle)."""

from __future__ import annotations

import time as _time
from typing import Any

from hlm.observability import ComponentId, log_decision

CONFIRMED_POSITION_SNAPSHOT_SCHEMA = "hlm_confirmed_position_snapshot_v1"
CONFIRMED_POSITION_STATUS_STALE = "stale"


def block_worker_dependent_position_evidence(
    session_doc: dict[str, Any],
    *,
    reason: str = "position_authority_session_persist_failed",
) -> None:
    """Invalidate session PA/snapshot — dependent worker economics require fresh REST reconcile."""
    session_doc.pop("position_authority", None)
    session_doc.pop("accounting_position_discrepancy", None)
    session_doc.pop("execution_accounting_recovery_recommended", None)
    prev = dict(session_doc.get("confirmed_position_snapshot") or {})
    blockers = list(prev.get("reconciliation_blockers") or [])
    if reason not in blockers:
        blockers.append(reason)
    session_doc["confirmed_position_snapshot"] = {
        **prev,
        "schema": CONFIRMED_POSITION_SNAPSHOT_SCHEMA,
        "status": CONFIRMED_POSITION_STATUS_STALE,
        "reconciliation_blockers": blockers,
        "invalidated_at": _time.time(),
    }
    log_decision(
        ComponentId.RECONCILIATION,
        event_name="position_authority_persist_blocked_dependent",
        message="Dependent position evidence blocked after PA persist failure",
        decision="block",
        inputs={"reason": reason, "blockers": blockers},
    )