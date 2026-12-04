"""Surface worker / P1HFG execution faults in hlm_worker/status.json (operator visibility)."""

from __future__ import annotations

from typing import Any

from .hlm_worker_status_v1 import load_worker_status, save_worker_status, utc_now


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
    cur = load_worker_status()
    patch: dict[str, Any] = {
        "setup_state": {sid: {"execution_fault": None, "hlm_execution_status": "OK"}},
    }
    last = cur.get("last_execution_fault")
    if isinstance(last, dict) and str(last.get("live_setup_id") or "") == sid:
        patch["last_execution_fault"] = None
    patch["hlm_execution_status"] = _aggregate_execution_status(cur, sid, cleared=True)
    save_worker_status(patch)


# Unique signature from test_hlm_p1hfld_real_hedge_dispatch_v1.test_execution_fault_recorded_on_p1hfg_crash
_P1HFLD_REGRESSION_TEST_FAULT = {
    "stage": "process_p1hfg_tick",
    "error_type": "RuntimeError",
    "message": "boom",
}


def is_p1hfld_regression_test_fault(payload: dict[str, Any] | None) -> bool:
    if not payload or not isinstance(payload, dict):
        return False
    return (
        str(payload.get("stage") or "") == _P1HFLD_REGRESSION_TEST_FAULT["stage"]
        and str(payload.get("error_type") or "") == _P1HFLD_REGRESSION_TEST_FAULT["error_type"]
        and str(payload.get("message") or "") == _P1HFLD_REGRESSION_TEST_FAULT["message"]
    )


def _aggregate_execution_status(cur: dict[str, Any], sid: str, *, cleared: bool) -> str:
    states = dict(cur.get("setup_state") or {})
    if cleared:
        row = dict(states.get(sid) or {})
        row["hlm_execution_status"] = "OK"
        row["execution_fault"] = None
        states[sid] = row
    for _k, row in states.items():
        if not isinstance(row, dict):
            continue
        if row.get("execution_fault") or str(row.get("hlm_execution_status") or "") == "FAULT":
            return "FAULT"
    return "OK"


def clear_stale_p1hfld_regression_test_fault(
    *,
    live_setup_id: str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Remove only the known P1HFL-D pytest fault (RuntimeError: boom); fail closed otherwise."""
    from .hlm_worker_status_v1 import load_worker_status

    sid = str(live_setup_id)
    cur = load_worker_status()
    setup_row = (cur.get("setup_state") or {}).get(sid) or {}
    setup_fault = setup_row.get("execution_fault") if isinstance(setup_row, dict) else None
    last_fault = cur.get("last_execution_fault")

    if not is_p1hfld_regression_test_fault(setup_fault):
        return {
            "ok": False,
            "reason": "setup_fault_missing_or_not_test_signature",
            "setup_fault": setup_fault,
        }
    if isinstance(last_fault, dict) and str(last_fault.get("live_setup_id") or "") == sid:
        if not is_p1hfld_regression_test_fault(last_fault):
            return {"ok": False, "reason": "last_execution_fault_differs", "last_execution_fault": last_fault}

    out = {
        "ok": True,
        "dry_run": dry_run,
        "live_setup_id": sid,
        "cleared": _P1HFLD_REGRESSION_TEST_FAULT,
        "setup_fault_at": (setup_fault or {}).get("at"),
    }
    if dry_run:
        return out
    clear_worker_execution_fault(live_setup_id=sid)
    return out