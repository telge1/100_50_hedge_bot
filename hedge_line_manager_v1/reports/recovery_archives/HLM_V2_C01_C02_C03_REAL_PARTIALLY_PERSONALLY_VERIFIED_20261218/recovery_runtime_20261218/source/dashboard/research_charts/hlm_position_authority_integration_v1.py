"""P2B — wire Position Authority into productive reconcile paths (legacy import path)."""

from __future__ import annotations

from hlm.reconciliation.position_authority_integration import (  # noqa: F401
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    attach_position_authority,
    authority_scope_from_session,
    block_worker_dependent_position_evidence,
    merge_pa_persist_failure_block_onto_disk_doc,
    persist_authoritative_position_authority,
    resolve_trade_generation_for_live_setup,
    session_patch_from_position_authority,
    update_position_authority_from_hints,
    update_position_authority_from_reconcile,
    ws_position_hint_from_normalized_row,
    ws_position_hint_from_probe,
    ws_position_leg_hint,
)

from .hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

_wire_reconciliation_runtime_ports()

__all__ = [
    "accounting_hint_from_values",
    "apply_authoritative_position_authority_to_session",
    "attach_position_authority",
    "authority_scope_from_session",
    "block_worker_dependent_position_evidence",
    "merge_pa_persist_failure_block_onto_disk_doc",
    "persist_authoritative_position_authority",
    "resolve_trade_generation_for_live_setup",
    "session_patch_from_position_authority",
    "update_position_authority_from_hints",
    "update_position_authority_from_reconcile",
    "ws_position_hint_from_normalized_row",
    "ws_position_hint_from_probe",
    "ws_position_leg_hint",
]