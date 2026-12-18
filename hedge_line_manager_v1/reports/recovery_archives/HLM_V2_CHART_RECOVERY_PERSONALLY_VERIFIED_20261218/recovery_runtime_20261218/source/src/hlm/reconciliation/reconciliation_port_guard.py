"""Fail-closed reconciliation runtime port checks."""

from __future__ import annotations

from .reconciliation_runtime_ports import (
    RECONCILIATION_PORT_MISSING_ACCOUNTING_GATE,
    RECONCILIATION_PORT_MISSING_PERSIST,
    RECONCILIATION_PORT_MISSING_SESSION_PATCH_UNSET,
    RECONCILIATION_PORT_MISSING_TRANSIENT_HINT,
    RECONCILIATION_PORT_MISSING_ACCOUNTING_STATE,
    RECONCILIATION_PORT_MISSING_WS_NORMALIZE,
    reconciliation_runtime_ports,
    reconciliation_runtime_ports_ready,
)


class ReconciliationRuntimePortMissingError(RuntimeError):
    """Required reconciliation hook is not wired."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _require(attr: str, code: str) -> None:
    if getattr(reconciliation_runtime_ports(), attr) is None:
        raise ReconciliationRuntimePortMissingError(code)


def require_ws_position_normalize_port() -> None:
    _require("normalize_ws_position_row", RECONCILIATION_PORT_MISSING_WS_NORMALIZE)


def require_session_apply_ports() -> None:
    _require("transient_hint_accounting_mismatch", RECONCILIATION_PORT_MISSING_TRANSIENT_HINT)
    _require(
        "reconcile_execution_accounting_recovery_gate",
        RECONCILIATION_PORT_MISSING_ACCOUNTING_GATE,
    )


def require_session_patch_unset_port() -> None:
    _require("session_patch_unset", RECONCILIATION_PORT_MISSING_SESSION_PATCH_UNSET)


def require_persist_real_session_port() -> None:
    _require("persist_real_session_patch", RECONCILIATION_PORT_MISSING_PERSIST)


def require_productive_reconciliation_ports() -> None:
    """Session apply, WS normalize, persist, and post-fill accounting hooks."""
    if not reconciliation_runtime_ports_ready():
        p = reconciliation_runtime_ports()
        checks = (
            ("normalize_ws_position_row", RECONCILIATION_PORT_MISSING_WS_NORMALIZE),
            ("transient_hint_accounting_mismatch", RECONCILIATION_PORT_MISSING_TRANSIENT_HINT),
            (
                "reconcile_execution_accounting_recovery_gate",
                RECONCILIATION_PORT_MISSING_ACCOUNTING_GATE,
            ),
            ("session_patch_unset", RECONCILIATION_PORT_MISSING_SESSION_PATCH_UNSET),
            ("persist_real_session_patch", RECONCILIATION_PORT_MISSING_PERSIST),
        )
        for attr, code in checks:
            if getattr(p, attr) is None:
                raise ReconciliationRuntimePortMissingError(code)
    _require("accounting_state_type", RECONCILIATION_PORT_MISSING_ACCOUNTING_STATE)


__all__ = [
    "ReconciliationRuntimePortMissingError",
    "require_persist_real_session_port",
    "require_productive_reconciliation_ports",
    "require_session_apply_ports",
    "require_session_patch_unset_port",
    "require_ws_position_normalize_port",
]