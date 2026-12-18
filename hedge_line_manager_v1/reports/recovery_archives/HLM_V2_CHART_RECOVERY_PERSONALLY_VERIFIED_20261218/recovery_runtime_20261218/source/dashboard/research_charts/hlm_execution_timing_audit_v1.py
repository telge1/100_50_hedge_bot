"""Persist execution + HTTP timing blocks on the REAL audit trail (no secrets)."""

from __future__ import annotations

from typing import Any

from .hlm_entry_amend_timing_v1 import current_timing as current_amend_timing  # noqa: F401
from .hlm_live_start_timing_v1 import current_start_timing
from .hlm_entry_cancel_timing_v1 import current_cancel_timing
from .hlm_http_request_timing_v1 import current_http_timing
from .hlm_live_real_audit_v1 import append_audit_event


def _scrub(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in payload.items():
        if v is None:
            continue
        lk = str(k).lower()
        if any(x in lk for x in ("api_key", "api_secret", "passphrase", "password", "token")):
            continue
        out[k] = v
    return out


def collect_active_timing(*, operation: str) -> dict[str, Any]:
    row: dict[str, Any] = {"operation": operation}
    ht = current_http_timing()
    if ht is not None:
        row["http_request_timing"] = ht.to_dict()
    ct = current_cancel_timing()
    if ct is not None:
        row["entry_cancel_timing"] = ct.to_dict()
    at = current_amend_timing()
    if at is not None:
        row["entry_amend_timing"] = at.to_dict()
    st = current_start_timing()
    if st is not None:
        row["live_start_timing"] = st.to_dict()
    return row


def append_execution_timing_audit(
    *,
    symbol: str,
    live_setup_id: str,
    operation: str,
    extra: dict[str, Any] | None = None,
) -> None:
    payload = collect_active_timing(operation=operation)
    if extra:
        payload.update(extra)
    append_audit_event(
        symbol=symbol,
        live_setup_id=live_setup_id,
        event_type="execution_timing",
        payload=_scrub(payload),
    )