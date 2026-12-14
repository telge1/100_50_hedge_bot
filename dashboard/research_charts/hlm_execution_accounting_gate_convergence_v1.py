"""Canonical clearing of execution_accounting_recovery_recommended (legacy import path)."""

from __future__ import annotations

from typing import Any

from hlm.accounting.gate_convergence import (
    accounting_gate_blockers as _accounting_gate_blockers,
    reconcile_execution_accounting_recovery_gate as _reconcile_gate,
    transient_hint_accounting_mismatch,
)
from hlm.persistence.session_patch import SESSION_PATCH_UNSET


def _accounting_deficits_hook():
    try:
        from .hlm_flat_accounting_recovery_v1 import accounting_deficits_for_session

        return accounting_deficits_for_session
    except Exception:
        return None


def accounting_gate_blockers(
    session_doc: dict[str, Any],
    *,
    worker_state: Any | None = None,
    symbol: str | None = None,
) -> list[str]:
    return _accounting_gate_blockers(
        session_doc,
        worker_state=worker_state,
        symbol=symbol,
        accounting_deficits_for_session=_accounting_deficits_hook(),
    )


def reconcile_execution_accounting_recovery_gate(
    session_doc: dict[str, Any],
    *,
    worker_state: Any | None = None,
    symbol: str | None = None,
) -> dict[str, Any]:
    return _reconcile_gate(
        session_doc,
        worker_state=worker_state,
        symbol=symbol,
        accounting_deficits_for_session=_accounting_deficits_hook(),
    )


__all__ = [
    "SESSION_PATCH_UNSET",
    "accounting_gate_blockers",
    "reconcile_execution_accounting_recovery_gate",
    "transient_hint_accounting_mismatch",
]