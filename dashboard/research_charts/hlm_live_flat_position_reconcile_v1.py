"""Legacy bridge — flat position lifecycle (modular owner: hlm.reconciliation.flat_position_lifecycle)."""

from __future__ import annotations

from hlm.reconciliation.flat_position_authority_gate import (
    ingest_position_authority_from_bundles as _ingest_position_authority_from_bundles,
    reconcile_position_authority_for_clean_start_gate,
)
from hlm.reconciliation.flat_position_lifecycle import (
    FLAT_OUTCOME,
    FLAT_RECONCILE_STATUS,
    _apply_flat_session_release,
    _entry_row,
    _readonly_history_order_manager,
    _resolve_position_authority,
    _session_backup_path,
    _terminalize_hedge_lifecycle_on_flat,
    _utc_stamp,
    assess_flat_release_eligibility,
    assess_owned_orders_flat_block,
    build_flat_reconcile_snapshot,
    can_skip_flat_reconcile_on_priority_confirmed_long,
    _maybe_release_symbol_guard,
    maybe_flat_reconcile_at_worker_tick,
    needs_flat_position_lifecycle_reconcile,
    needs_stale_flat_reconciled_snapshot_cleanup,
    positions_bundle_from_exchange_quantities,
    reconcile_flat_position_lifecycle_session,
    recover_flat_real_session_operator,
    recover_historical_session_retirement_operator,
    sanitize_obsolete_terminal_metadata_on_active_entry,
)

from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
from .hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

_wire_execution_runtime_ports()
_wire_reconciliation_runtime_ports()

__all__ = [
    "FLAT_OUTCOME",
    "FLAT_RECONCILE_STATUS",
    "_apply_flat_session_release",
    "_entry_row",
    "_readonly_history_order_manager",
    "_ingest_position_authority_from_bundles",
    "_resolve_position_authority",
    "_session_backup_path",
    "_terminalize_hedge_lifecycle_on_flat",
    "_utc_stamp",
    "assess_flat_release_eligibility",
    "assess_owned_orders_flat_block",
    "build_flat_reconcile_snapshot",
    "can_skip_flat_reconcile_on_priority_confirmed_long",
    "_maybe_release_symbol_guard",
    "maybe_flat_reconcile_at_worker_tick",
    "needs_flat_position_lifecycle_reconcile",
    "needs_stale_flat_reconciled_snapshot_cleanup",
    "positions_bundle_from_exchange_quantities",
    "reconcile_flat_position_lifecycle_session",
    "reconcile_position_authority_for_clean_start_gate",
    "recover_flat_real_session_operator",
    "recover_historical_session_retirement_operator",
    "sanitize_obsolete_terminal_metadata_on_active_entry",
]
