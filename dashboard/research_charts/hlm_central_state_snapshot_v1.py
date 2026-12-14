"""P3 — central HLM state snapshot (S0–S10); authoritative body in ``hlm.core.state_machine``."""

from __future__ import annotations

from hlm.positions.constants import CONFIRMED_FLAT

from hlm.core.state_machine.constants import ALL_MAIN_STATES
from hlm.core.state_machine.constants import (
    S0_IDLE,
    S1_PREPARED,
    S2_ENTRY_PENDING,
    S3_LONG_CONFIRMED,
    S3_SHORT_CONFIRMED,
    S4_HEDGE_PENDING,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
    S10_COMPLETED,
)
from hlm.core.state_machine.snapshot_derive import (
    ALL_POSITIONS_CONFIRMED_FLAT,
    LONG_CONFIRMED_FLAT,
    PENDING_INTENT_SCHEMA,
    SCHEMA_VERSION,
    SHORT_CONFIRMED_FLAT,
    TERMINAL_PENDING_INTENT_STATUSES,
    apply_central_state_snapshot_dual_write,
    build_central_state_snapshot,
    build_order_substates,
    classify_flat_evidence,
    derive_hlm_main_state,
    derive_legacy_main_state_hint,
    dual_write_trace_payload,
    evaluate_s10_completed_eligibility,
    normalize_pending_intent,
    partial_tp_accounting_complete,
    partial_tp_ack_without_fill,
    partial_tp_exchange_fill_confirmed,
    partial_tp_fill_confirmed,
    partial_tp_order_bound,
)
from hlm.core.state_machine.snapshot_derive import (
    _unresolved_pending_intent as _unresolved_pending_intent,
)

__all__ = [
    "ALL_MAIN_STATES",
    "ALL_POSITIONS_CONFIRMED_FLAT",
    "CONFIRMED_FLAT",
    "LONG_CONFIRMED_FLAT",
    "PENDING_INTENT_SCHEMA",
    "SCHEMA_VERSION",
    "SHORT_CONFIRMED_FLAT",
    "S0_IDLE",
    "S10_COMPLETED",
    "S1_PREPARED",
    "S2_ENTRY_PENDING",
    "S3_LONG_CONFIRMED",
    "S3_SHORT_CONFIRMED",
    "S4_HEDGE_PENDING",
    "S5_HEDGE_CONFIRMED",
    "S6_PARTIAL_TP_PENDING",
    "S7_PARTIAL_TP_COMPLETE",
    "S8_HEDGE_CYCLE_ACTIVE",
    "S9_EXIT_RECONCILIATION",
    "apply_central_state_snapshot_dual_write",
    "build_central_state_snapshot",
    "build_order_substates",
    "classify_flat_evidence",
    "derive_hlm_main_state",
    "derive_legacy_main_state_hint",
    "dual_write_trace_payload",
    "evaluate_s10_completed_eligibility",
    "normalize_pending_intent",
    "partial_tp_accounting_complete",
    "partial_tp_ack_without_fill",
    "partial_tp_exchange_fill_confirmed",
    "partial_tp_fill_confirmed",
    "partial_tp_order_bound",
    "TERMINAL_PENDING_INTENT_STATUSES",
    "_unresolved_pending_intent",
]