"""Production reconciliation references (read-only registry)."""

ORDER_TERMINAL_LEGACY = "hlm_live_order_terminal_v1.resolve_order_terminal"
ENTRY_TERMINAL_LEGACY = "hlm_live_entry_terminal_reconcile_v1.classify_entry_terminal"
POST_FILL_LEGACY = "hlm_central_post_fill_reconcile_v1"
FLAT_RECONCILE_LEGACY = "hlm_live_flat_position_reconcile_v1"
ORDER_OWNERSHIP_LEGACY = "hlm_order_ownership_v1"
WORKER_EXEC_DEDUP_LEGACY = "hlm_worker_engine_v1"
EXECUTION_TRACE_LEGACY = "hlm_execution_trace_v1"

__all__ = [
    "ENTRY_TERMINAL_LEGACY",
    "EXECUTION_TRACE_LEGACY",
    "FLAT_RECONCILE_LEGACY",
    "ORDER_OWNERSHIP_LEGACY",
    "ORDER_TERMINAL_LEGACY",
    "POST_FILL_LEGACY",
    "WORKER_EXEC_DEDUP_LEGACY",
]