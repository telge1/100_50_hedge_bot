"""Surface worker / P1HFG execution faults in hlm_worker/status.json (operator visibility)."""

from __future__ import annotations

from typing import Any

from .hlm_worker_status_v1 import save_worker_status, utc_now


def record_worker_execution_fault(
    *,
    symbol: str,
    live_setup_id: str,
    stage: str,
    error_type: str,
    message: str,
    extra: dict[str, Any] | None = None,
) -> None:
    sym = symbol.upper()
    sid = str(live_setup_id)
    payload: dict[str, Any] = {
        "at": utc_now(),
        "symbol": sym,
        "live_setup_id": sid,
        "stage": stage,
        "error_type": error_type,
        "message": message[:500],
    }
    if extra:
        payload.update(extra)
    setup_patch = {sid: {"execution_fault": payload, "hlm_execution_status": "FAULT"}}
    save_worker_status(
        {
            "last_execution_fault": payload,
            "hlm_execution_status": "FAULT",
            "setup_state": setup_patch,
        }
    )


def clear_worker_execution_fault(*, live_setup_id: str) -> None:
    sid = str(live_setup_id)
    save_worker_status(
        {
            "hlm_execution_status": "OK",
            "setup_state": {sid: {"execution_fault": None, "hlm_execution_status": "OK"}},
        }
    )