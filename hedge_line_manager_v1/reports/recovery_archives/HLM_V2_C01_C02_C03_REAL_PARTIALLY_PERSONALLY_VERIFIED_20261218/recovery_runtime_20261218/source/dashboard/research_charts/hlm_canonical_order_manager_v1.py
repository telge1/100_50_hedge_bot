"""HLM REAL execution — canonical BybitOrderManager factory (legacy import path)."""

from __future__ import annotations

from hlm.execution.canonical_order_manager_bridge import (
    audit_order_manager_capabilities,
    load_canonical_order_manager,
    load_canonical_order_manager_stub,
)

from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports

_wire_execution_runtime_ports()

# Legacy symbol-guard helpers remain on disk for preflight callers.
from .hlm_canonical_order_manager_symbol_guard_v1 import symbol_guard_audit, symbol_guard_path_configured  # noqa: E402

__all__ = [
    "audit_order_manager_capabilities",
    "load_canonical_order_manager",
    "load_canonical_order_manager_stub",
    "symbol_guard_audit",
    "symbol_guard_path_configured",
]