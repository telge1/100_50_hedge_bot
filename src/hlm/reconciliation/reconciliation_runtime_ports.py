"""Injectable reconciliation hooks (session I/O, WS normalize, accounting gate, order lookup).

Dashboard shims wire production implementations on import; V2 bodies stay legacy-import-free.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

LoadRealSession = Callable[..., dict[str, Any] | None]
PersistRealSessionPatch = Callable[..., Any]
NormalizeWsPositionRow = Callable[..., dict[str, Any]]
TransientHintAccountingMismatch = Callable[..., bool]
ReconcileExecutionAccountingRecoveryGate = Callable[..., Any]
TraceExecution = Callable[..., None]
FindLimitOrder = Callable[..., Any]


@dataclass
class ReconciliationRuntimePorts:
    load_real_session: LoadRealSession | None = None
    persist_real_session_patch: PersistRealSessionPatch | None = None
    normalize_ws_position_row: NormalizeWsPositionRow | None = None
    transient_hint_accounting_mismatch: TransientHintAccountingMismatch | None = None
    reconcile_execution_accounting_recovery_gate: ReconcileExecutionAccountingRecoveryGate | None = None
    session_patch_unset: Any = None
    accounting_state_type: type[Any] | None = None
    trace_execution: TraceExecution | None = None
    find_limit_order: FindLimitOrder | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORTS = ReconciliationRuntimePorts()


def reconciliation_runtime_ports() -> ReconciliationRuntimePorts:
    return _PORTS


def install_reconciliation_runtime_ports(
    *,
    load_real_session: LoadRealSession | None = None,
    persist_real_session_patch: PersistRealSessionPatch | None = None,
    normalize_ws_position_row: NormalizeWsPositionRow | None = None,
    transient_hint_accounting_mismatch: TransientHintAccountingMismatch | None = None,
    reconcile_execution_accounting_recovery_gate: ReconcileExecutionAccountingRecoveryGate | None = None,
    session_patch_unset: Any = None,
    accounting_state_type: type[Any] | None = None,
    trace_execution: TraceExecution | None = None,
    find_limit_order: FindLimitOrder | None = None,
    **extras: Any,
) -> None:
    global _PORTS
    if load_real_session is not None:
        _PORTS.load_real_session = load_real_session
    if persist_real_session_patch is not None:
        _PORTS.persist_real_session_patch = persist_real_session_patch
    if normalize_ws_position_row is not None:
        _PORTS.normalize_ws_position_row = normalize_ws_position_row
    if transient_hint_accounting_mismatch is not None:
        _PORTS.transient_hint_accounting_mismatch = transient_hint_accounting_mismatch
    if reconcile_execution_accounting_recovery_gate is not None:
        _PORTS.reconcile_execution_accounting_recovery_gate = reconcile_execution_accounting_recovery_gate
    if session_patch_unset is not None:
        _PORTS.session_patch_unset = session_patch_unset
    if accounting_state_type is not None:
        _PORTS.accounting_state_type = accounting_state_type
    if trace_execution is not None:
        _PORTS.trace_execution = trace_execution
    if find_limit_order is not None:
        _PORTS.find_limit_order = find_limit_order
    _PORTS.extras.update(extras)


__all__ = [
    "FindLimitOrder",
    "ReconciliationRuntimePorts",
    "install_reconciliation_runtime_ports",
    "reconciliation_runtime_ports",
]