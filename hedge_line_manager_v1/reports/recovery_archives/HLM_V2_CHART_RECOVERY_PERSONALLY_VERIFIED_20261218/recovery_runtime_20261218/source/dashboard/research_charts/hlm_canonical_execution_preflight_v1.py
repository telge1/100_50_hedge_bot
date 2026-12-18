"""Preflight: canonical order manager class + required methods (no exchange writes)."""

from __future__ import annotations

from typing import Any

from .hlm_canonical_order_manager_v1 import (
    audit_order_manager_capabilities,
    load_canonical_order_manager_stub,
    symbol_guard_audit,
)


def build_canonical_execution_preflight() -> dict[str, Any]:
    om = load_canonical_order_manager_stub()
    caps = audit_order_manager_capabilities(om)
    guard = symbol_guard_audit()
    blockers: list[str] = []
    if not caps.get("is_canonical_class"):
        blockers.append("CANONICAL_ORDER_MANAGER_CLASS_MISMATCH")
    if caps.get("missing_required_methods"):
        blockers.append("CANONICAL_ORDER_MANAGER_METHODS_MISSING")
    if guard.get("require_env") and not guard.get("ok"):
        blockers.append("HLM_SYMBOL_GUARD_PATH_MISSING")
    return {
        "ok": not blockers,
        "capabilities": caps,
        "guard": guard,
        "blockers": blockers,
        "actual_exchange_writes": 0,
    }