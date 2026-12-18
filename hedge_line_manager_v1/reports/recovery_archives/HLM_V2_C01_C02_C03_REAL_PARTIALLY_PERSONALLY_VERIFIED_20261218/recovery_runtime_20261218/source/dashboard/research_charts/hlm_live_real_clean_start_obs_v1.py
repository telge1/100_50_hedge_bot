"""Structured observability for REAL clean-start and worker recovery (fail-soft)."""

from __future__ import annotations

from typing import Any, Mapping

from hlm.observability import ComponentId, log_decision


def _emit(
    component: ComponentId,
    *,
    event_name: str,
    decision: str,
    message: str,
    rejection_reason: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    result: Mapping[str, Any] | None = None,
    level: str = "INFO",
) -> None:
    try:
        log_decision(
            component,
            event_name=event_name,
            message=message,
            decision=decision,
            rejection_reason=rejection_reason,
            inputs=inputs,
            result=result,
            level=level,
        )
    except Exception:
        pass


def obs_preflight_anchor_captured(**fields: Any) -> None:
    _emit(
        ComponentId.SAFETY,
        event_name="clean_start_preflight_anchor_captured",
        decision="capture",
        message="Clean-start preflight execution baseline captured",
        inputs=fields,
    )


def obs_concurrent_execution_evidence(**fields: Any) -> None:
    _emit(
        ComponentId.SAFETY,
        event_name="clean_start_concurrent_execution_evidence",
        decision="block",
        message="Concurrent execution evidence detected before clean-start persist",
        rejection_reason=str(fields.get("reason") or ""),
        inputs=fields,
        level="WARNING",
    )


def obs_clean_start_persist(decision: str, **fields: Any) -> None:
    _emit(
        ComponentId.PERSISTENCE,
        event_name="clean_start_persist",
        decision=decision,
        message="Automatic clean-start session persist",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level="WARNING" if decision == "block" else "INFO",
    )


def obs_recovery_marker_created(**fields: Any) -> None:
    _emit(
        ComponentId.PERSISTENCE,
        event_name="clean_start_recovery_marker_created",
        decision="pending",
        message="Durable worker-sync recovery marker committed",
        inputs=fields,
    )


def obs_worker_sync_started(**fields: Any) -> None:
    _emit(
        ComponentId.ACCOUNTING,
        event_name="clean_start_worker_sync_started",
        decision="start",
        message="Worker trade-generation synchronization started",
        inputs=fields,
    )


def obs_worker_sync_finished(decision: str, **fields: Any) -> None:
    _emit(
        ComponentId.ACCOUNTING,
        event_name="clean_start_worker_sync_finished",
        decision=decision,
        message="Worker trade-generation synchronization finished",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level="WARNING" if decision == "block" else "INFO",
    )


def obs_ledger_retirement(decision: str, **fields: Any) -> None:
    _emit(
        ComponentId.ACCOUNTING,
        event_name="clean_start_ledger_retirement",
        decision=decision,
        message="Worker ledger retirement for clean start",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level="WARNING" if decision == "block" else "INFO",
    )


def obs_recovery_resumed(**fields: Any) -> None:
    _emit(
        ComponentId.SAFETY,
        event_name="clean_start_recovery_resumed",
        decision="resume",
        message="Clean-start worker recovery resumed",
        inputs=fields,
    )


def obs_exit_reset_started(**fields: Any) -> None:
    _emit(
        ComponentId.PREVIEW,
        event_name="clean_start_exit_reset_started",
        decision="start",
        message="Automatic clean-start exit-state reset started",
        inputs=fields,
    )


def obs_exit_reset_finished(decision: str, **fields: Any) -> None:
    level = "ERROR" if decision == "block" else "INFO"
    _emit(
        ComponentId.PREVIEW,
        event_name="clean_start_exit_reset_finished",
        decision=decision,
        message="Automatic clean-start exit-state reset finished",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level=level,
    )


def obs_preview_exit_init(decision: str, **fields: Any) -> None:
    _emit(
        ComponentId.PREVIEW,
        event_name="clean_start_preview_exit_init",
        decision=decision,
        message="Preview and exit-state initialization after worker sync",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level="WARNING" if decision == "block" else "INFO",
    )


def obs_recovery_marker_cleared(**fields: Any) -> None:
    _emit(
        ComponentId.PERSISTENCE,
        event_name="clean_start_recovery_marker_cleared",
        decision="clear",
        message="Worker-sync recovery marker cleared after verified completion",
        inputs=fields,
    )


def obs_entry_dispatch(decision: str, **fields: Any) -> None:
    _emit(
        ComponentId.ORDER_EXECUTION,
        event_name="clean_start_entry_dispatch",
        decision=decision,
        message="REAL entry dispatch gate after clean-start chain",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level="WARNING" if decision == "block" else "INFO",
    )


def obs_baseline_revalidation(decision: str, **fields: Any) -> None:
    _emit(
        ComponentId.RECONCILIATION,
        event_name="clean_start_baseline_revalidation",
        decision=decision,
        message="Revalidate session disk against durable execution baseline",
        rejection_reason=str(fields.get("reason") or "") or None,
        inputs=fields,
        level="WARNING" if decision == "block" else "INFO",
    )