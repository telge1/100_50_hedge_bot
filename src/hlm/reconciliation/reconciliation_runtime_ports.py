"""Injectable reconciliation hooks (session I/O, WS normalize, accounting gate, order lookup).

Dashboard shims wire production implementations on import; V2 bodies stay legacy-import-free.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

RECONCILIATION_PORT_MISSING_PERSIST = "reconciliation_runtime_port_missing:persist_real_session_patch"
RECONCILIATION_PORT_MISSING_SESSION_PATCH_UNSET = "reconciliation_runtime_port_missing:session_patch_unset"
RECONCILIATION_PORT_MISSING_WS_NORMALIZE = "reconciliation_runtime_port_missing:normalize_ws_position_row"
RECONCILIATION_PORT_MISSING_ACCOUNTING_GATE = (
    "reconciliation_runtime_port_missing:reconcile_execution_accounting_recovery_gate"
)
RECONCILIATION_PORT_MISSING_TRANSIENT_HINT = (
    "reconciliation_runtime_port_missing:transient_hint_accounting_mismatch"
)
RECONCILIATION_PORT_MISSING_ACCOUNTING_STATE = "reconciliation_runtime_port_missing:accounting_state_type"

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


def reconciliation_runtime_ports_ready() -> bool:
    p = _PORTS
    return all(
        (
            p.load_real_session is not None,
            p.persist_real_session_patch is not None,
            p.normalize_ws_position_row is not None,
            p.transient_hint_accounting_mismatch is not None,
            p.reconcile_execution_accounting_recovery_gate is not None,
            p.session_patch_unset is not None,
        )
    )


def _require_extra(name: str) -> Any:
    fn = _PORTS.extras.get(name)
    if fn is None:
        raise RuntimeError(f"reconciliation_runtime_port_missing:{name}")
    return fn


def matching_setup_open_orders(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("matching_setup_open_orders")(*args, **kwargs)


def save_preview(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("save_preview")(*args, **kwargs)


def load_preview(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("load_preview")(*args, **kwargs)


def resolve_live_preview_dir(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("resolve_live_preview_dir")(*args, **kwargs)


def prefetch_exchange_snapshot(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("prefetch_exchange_snapshot")(*args, **kwargs)


def append_audit_event(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("append_audit_event")(*args, **kwargs)


def write_guard_symbol(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("write_guard_symbol")(*args, **kwargs)


def pending_entry_session_active(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("pending_entry_session_active")(*args, **kwargs)


__all__ = [
    "FindLimitOrder",
    "RECONCILIATION_PORT_MISSING_ACCOUNTING_GATE",
    "RECONCILIATION_PORT_MISSING_PERSIST",
    "RECONCILIATION_PORT_MISSING_SESSION_PATCH_UNSET",
    "RECONCILIATION_PORT_MISSING_TRANSIENT_HINT",
    "RECONCILIATION_PORT_MISSING_ACCOUNTING_STATE",
    "RECONCILIATION_PORT_MISSING_WS_NORMALIZE",
    "ReconciliationRuntimePorts",
    "append_audit_event",
    "install_reconciliation_runtime_ports",
    "load_preview",
    "matching_setup_open_orders",
    "pending_entry_session_active",
    "prefetch_exchange_snapshot",
    "reconciliation_runtime_ports",
    "reconciliation_runtime_ports_ready",
    "resolve_live_preview_dir",
    "save_preview",
    "write_guard_symbol",
]