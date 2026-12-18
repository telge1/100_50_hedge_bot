"""HLM LIVE REAL execution (legacy import path; canonical body in ``hlm.execution``)."""

from __future__ import annotations

from hlm.execution.canonical_order_manager_bridge import load_canonical_order_manager
from hlm.execution.real_executor import HlmLiveRealExecutor
from hlm.execution.real_executor_helpers import (
    blocked_by_exchange_write_guard,
    canonical_place_unavailable_detail,
    is_gtc_limit_entry_body,
    is_hedge_conditional_body,
    submit_out_from_central_result,
    wait_for_order_terminal,
)
from hlm.reconciliation.order_terminal_polling import resolve_order_terminal
from hlm.safety.real_execution_gate import real_execution_armed

from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports

_wire_execution_runtime_ports()


def _load_order_manager():
    """Canonical BybitOrderManager + Manual Long Box credentials (599d08ef parity)."""
    return load_canonical_order_manager(require_credentials=True)


def _wait_for_order_terminal(
    order_manager,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    timeout: float = 8.0,
):
    return resolve_order_terminal(
        order_manager,
        symbol=symbol.upper(),
        order_id=order_id,
        order_link_id=order_link_id,
        timeout=timeout,
    )


_blocked_by_exchange_write_guard = blocked_by_exchange_write_guard
_submit_out_from_central_result = submit_out_from_central_result
_canonical_place_unavailable_detail = canonical_place_unavailable_detail
_is_hedge_conditional_body = is_hedge_conditional_body
_is_gtc_limit_entry_body = is_gtc_limit_entry_body

__all__ = [
    "HlmLiveRealExecutor",
    "_blocked_by_exchange_write_guard",
    "_canonical_place_unavailable_detail",
    "_load_order_manager",
    "_submit_out_from_central_result",
    "_wait_for_order_terminal",
    "blocked_by_exchange_write_guard",
    "canonical_place_unavailable_detail",
    "_is_gtc_limit_entry_body",
    "_is_hedge_conditional_body",
    "is_gtc_limit_entry_body",
    "is_hedge_conditional_body",
    "load_canonical_order_manager",
    "real_execution_armed",
    "resolve_order_terminal",
    "submit_out_from_central_result",
    "wait_for_order_terminal",
]