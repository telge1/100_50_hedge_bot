"""
Authoritative legacy responsibilities for idempotency, ownership, and post-ack recovery.

Phase 3a.1 does **not** introduce a competing execution ledger. Future adapters delegate here.
"""

from __future__ import annotations

# Documented owner modules (dashboard/research_charts) — reference only, no imports.

ORDER_LINK_OWNERSHIP = "hlm.execution.order_ownership"
"""Setup-scoped orderLinkId validation (foreign link block, compact digest tags)."""

REAL_EXECUTOR = "hlm.execution.real_executor.HlmLiveRealExecutor"
"""Authoritative submit/amend/cancel; post-ack confirm + terminal wait."""

CENTRAL_OPS_BRIDGE = "hlm.execution.canonical_order_ops_bridge"
"""Maps prepare bodies → order_engine.CentralOrderOperations (same as Order Lab)."""

CANONICAL_ORDER_MANAGER = "hlm_canonical_order_manager_v1"
"""Loads pools BybitOrderManager — sole OM factory for REAL."""

EXECUTION_TRACE = "hlm_execution_trace_v1"
"""Canonical JSONL audit when HLM_EXECUTION_TRACE_MODE is enabled."""

TERMINAL_AND_CONFIRM_MODULES = (
    "hlm.reconciliation.order_terminal_polling.resolve_order_terminal",
    "hlm.execution.order_confirm.entry_create.confirm_entry_limit_create",
    "hlm.execution.order_confirm.hedge_create.confirm_hedge_stop_market_create",
    "hlm.execution.order_confirm.entry_amend.confirm_entry_limit_amend",
    "hlm.execution.order_confirm.hedge_trigger_amend.confirm_hedge_conditional_trigger_amend",
    "hlm.execution.order_confirm.rehedge_qty_amend.confirm_hedge_conditional_qty_amend",
    "hlm.execution.long_exit_recovery.recover_long_exit_evidence_for_hlm_executor",
)
"""REST reconciliation after transport ack — fills and terminal state live here, not in V2 port ack."""

IDEMPOTENCY_NOTE = (
    "Duplicate submit prevention remains coordinator + order_map + setup-scoped link IDs; "
    "ambiguous transport responses use legacy terminal/confirm polling, not a second ledger."
)