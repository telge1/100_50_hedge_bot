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


def get_order_observation(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("get_order_observation")(*args, **kwargs)


def observation_lifecycle_evidence(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("observation_lifecycle_evidence")(*args, **kwargs)


def emit_flat_reconcile_decision(*args: Any, **kwargs: Any) -> Any:
    fn = _PORTS.extras.get("emit_flat_reconcile_decision")
    if not callable(fn):
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def accounting_deficits_for_session(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("accounting_deficits_for_session")(*args, **kwargs)


def apply_exchange_flat_accounting_pending(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("apply_exchange_flat_accounting_pending")(*args, **kwargs)


def try_recover_session_accounting_deficits(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("try_recover_session_accounting_deficits")(*args, **kwargs)


def clear_obsolete_real_entry_fill_fields(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("clear_obsolete_real_entry_fill_fields")(*args, **kwargs)


def apply_central_state_snapshot_dual_write(*args: Any, **kwargs: Any) -> Any:
    fn = _PORTS.extras.get("apply_central_state_snapshot_dual_write")
    if not callable(fn):
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def retire_worker_trade_for_completed_session(*args: Any, **kwargs: Any) -> Any:
    fn = _PORTS.extras.get("retire_worker_trade_for_completed_session")
    if not callable(fn):
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def worker_accounting_safe_to_retire(*args: Any, **kwargs: Any) -> bool:
    fn = _PORTS.extras.get("worker_accounting_safe_to_retire")
    if not callable(fn):
        return False
    try:
        return bool(fn(*args, **kwargs))
    except Exception:
        return False


def run_long_exit_opening_cleanup_for_flat_session(*args: Any, **kwargs: Any) -> Any:
    fn = _PORTS.extras.get("run_long_exit_opening_cleanup_for_flat_session")
    if not callable(fn):
        return None
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def release_stale_real_hedge_drawings_for_preview(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("release_stale_real_hedge_drawings_for_preview")(*args, **kwargs)


def resolve_order_manager_for_accounting_recovery(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("resolve_order_manager_for_accounting_recovery")(*args, **kwargs)


def load_canonical_order_manager(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("load_canonical_order_manager")(*args, **kwargs)


def reconcile_historical_session_retirement(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("reconcile_historical_session_retirement")(*args, **kwargs)


def get_workspace(*args: Any, **kwargs: Any) -> Any:
    return _require_extra("get_workspace")(*args, **kwargs)


def hlm_worker_engine_type() -> type[Any]:
    return _require_extra("hlm_worker_engine_type")  # type: ignore[return-value]


def flat_accounting_recovery_pending_status() -> str:
    val = _PORTS.extras.get("flat_accounting_recovery_pending_status")
    if isinstance(val, str):
        return val
    if callable(val):
        return str(val())
    return "FLAT_EXCHANGE_FLAT_ACCOUNTING_RECOVERY_PENDING"


def execution_status_draft() -> str:
    val = _PORTS.extras.get("execution_status_draft")
    if isinstance(val, str):
        return val
    if callable(val):
        return str(val())
    return "draft"


__all__ = [
    "FindLimitOrder",
    "RECONCILIATION_PORT_MISSING_ACCOUNTING_GATE",
    "RECONCILIATION_PORT_MISSING_PERSIST",
    "RECONCILIATION_PORT_MISSING_SESSION_PATCH_UNSET",
    "RECONCILIATION_PORT_MISSING_TRANSIENT_HINT",
    "RECONCILIATION_PORT_MISSING_ACCOUNTING_STATE",
    "RECONCILIATION_PORT_MISSING_WS_NORMALIZE",
    "ReconciliationRuntimePorts",
    "accounting_deficits_for_session",
    "append_audit_event",
    "apply_central_state_snapshot_dual_write",
    "apply_exchange_flat_accounting_pending",
    "clear_obsolete_real_entry_fill_fields",
    "emit_flat_reconcile_decision",
    "execution_status_draft",
    "flat_accounting_recovery_pending_status",
    "get_order_observation",
    "get_workspace",
    "hlm_worker_engine_type",
    "install_reconciliation_runtime_ports",
    "load_canonical_order_manager",
    "load_preview",
    "matching_setup_open_orders",
    "observation_lifecycle_evidence",
    "pending_entry_session_active",
    "reconcile_historical_session_retirement",
    "release_stale_real_hedge_drawings_for_preview",
    "resolve_order_manager_for_accounting_recovery",
    "retire_worker_trade_for_completed_session",
    "run_long_exit_opening_cleanup_for_flat_session",
    "try_recover_session_accounting_deficits",
    "worker_accounting_safe_to_retire",
    "prefetch_exchange_snapshot",
    "reconciliation_runtime_ports",
    "reconciliation_runtime_ports_ready",
    "resolve_live_preview_dir",
    "save_preview",
    "write_guard_symbol",
]