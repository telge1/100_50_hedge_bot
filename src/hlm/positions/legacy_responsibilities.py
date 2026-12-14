"""Reference registry — production position authority remains legacy until cutover."""

from __future__ import annotations

CONFIRMED_STORE_LEGACY = "hlm_position_authority_v1._CONFIRMED_STORE"
INTEGRATION_WIRES = "hlm_position_authority_integration_v1"
CONTRACT_PROBES = "hlm_position_authority_contract_v1"
NORMALIZE_RECONCILE = "hlm_reconcile_positions_normalize_v1"
WORKER_ENGINE_LEDGER = "hlm_worker_engine_v1"
EXECUTION_TRACE_DECISIONS = "hlm_execution_trace_v1.trace_position_authority_decision"

__all__ = [
    "CONFIRMED_STORE_LEGACY",
    "CONTRACT_PROBES",
    "EXECUTION_TRACE_DECISIONS",
    "INTEGRATION_WIRES",
    "NORMALIZE_RECONCILE",
    "WORKER_ENGINE_LEDGER",
]