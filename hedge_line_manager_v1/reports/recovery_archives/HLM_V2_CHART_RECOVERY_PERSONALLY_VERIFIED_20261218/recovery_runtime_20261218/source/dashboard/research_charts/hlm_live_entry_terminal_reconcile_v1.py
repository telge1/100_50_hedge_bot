"""Legacy bridge — entry terminal REST reconcile (modular owner: hlm.reconciliation.entry_terminal_reconcile)."""

from __future__ import annotations

from hlm.reconciliation.entry_terminal_classify import classify_entry_terminal
from hlm.reconciliation.entry_terminal_reconcile import (
    EntryTerminalOutcome,
    _maybe_release_symbol_guard,
    _parse_hist_info,
    atomic_release_mapped_entry,
    fetch_entry_history_row,
    needs_entry_lifecycle_reconcile,
    reconcile_entry_lifecycle_session,
    recover_terminal_cancelled_entry_operator,
    resolve_entry_order_link_generation,
)

from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
from .hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

_wire_execution_runtime_ports()
_wire_reconciliation_runtime_ports()

__all__ = [
    "EntryTerminalOutcome",
    "_maybe_release_symbol_guard",
    "_parse_hist_info",
    "atomic_release_mapped_entry",
    "classify_entry_terminal",
    "fetch_entry_history_row",
    "needs_entry_lifecycle_reconcile",
    "reconcile_entry_lifecycle_session",
    "recover_terminal_cancelled_entry_operator",
    "resolve_entry_order_link_generation",
]
