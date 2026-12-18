"""Authoritative legacy guard modules — mirrored by AuthorizationContext injection."""

EXCHANGE_WRITE_GUARD = "hlm_exchange_write_guard_v1"
REAL_P6_GATE = "hlm_live_p6_real_gate_v1"
TRADE_COORDINATOR = "hlm_trade_coordinator_v1.require_coordinator_write_authorization"
ORDER_OWNERSHIP = "hlm_order_ownership_v1.order_belongs_to_setup"
EXECUTION_TRACE = "hlm_execution_trace_v1"