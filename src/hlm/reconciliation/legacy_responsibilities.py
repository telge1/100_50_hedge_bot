"""Production reconciliation references (read-only registry)."""

ORDER_TERMINAL_LEGACY = "hlm.reconciliation.order_terminal_polling.resolve_order_terminal"
ENTRY_TERMINAL_LEGACY = "hlm.reconciliation.entry_terminal_classify.classify_entry_terminal"
POST_FILL_LEGACY = "hlm.reconciliation.post_fill_reconcile"
FLAT_RECONCILE_LEGACY = "hlm.reconciliation.flat_position_authority_gate"
POSITION_AUTHORITY_INTEGRATION_LEGACY = (
    "hlm.reconciliation.position_authority_integration"
)
ORDER_OWNERSHIP_LEGACY = "hlm_order_ownership_v1"
WORKER_EXEC_DEDUP_LEGACY = "hlm_worker_engine_v1"
EXECUTION_TRACE_LEGACY = "hlm_execution_trace_v1"

__all__ = [
    "ENTRY_TERMINAL_LEGACY",
    "EXECUTION_TRACE_LEGACY",
    "FLAT_RECONCILE_LEGACY",
    "ORDER_OWNERSHIP_LEGACY",
    "ORDER_TERMINAL_LEGACY",
    "POSITION_AUTHORITY_INTEGRATION_LEGACY",
    "POST_FILL_LEGACY",
    "WORKER_EXEC_DEDUP_LEGACY",
]