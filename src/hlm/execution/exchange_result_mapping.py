"""Map order_engine.ExchangeCallResult → V2 transport response semantics."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .models import ExecutionOutcomePhase, TransportExchangeResponse

if TYPE_CHECKING:
    from order_engine.result import ExchangeCallResult


def map_exchange_call_result(result: ExchangeCallResult) -> TransportExchangeResponse:
    """
    Classify outcomes for Central Execution (Phase 3a.2).

    - dry_run: payload captured, no submission (not an exchange acknowledgement).
    - exchange_success: API accepted the mutation.
    - ret_code != 0 with response: exchange rejection before ambiguous recovery.
    - exchange_post_failed / missing raw after live attempt: unknown (REST confirm required).
    """
    if result.dry_run:
        return TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_ACCEPTED,
            ret_code=0,
            ret_msg="DRY_RUN",
            order_id=result.order_id,
            order_link_id=result.order_link_id,
            endpoint=result.endpoint,
            canonical_function=result.canonical_function,
            dry_run=True,
            extra={"request_body": result.request_body or {}},
        )
    if result.exchange_success:
        return TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_ACCEPTED,
            ret_code=result.ret_code,
            ret_msg=result.ret_msg,
            order_id=result.order_id,
            order_link_id=result.order_link_id,
            endpoint=result.endpoint,
            canonical_function=result.canonical_function,
            http_status=result.http_status,
            dry_run=False,
        )
    if result.error == "exchange_post_failed" or (result.raw is None and not result.dry_run):
        return TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_AMBIGUOUS,
            ret_code=result.ret_code,
            ret_msg=result.ret_msg or result.error,
            order_id=result.order_id,
            order_link_id=result.order_link_id,
            endpoint=result.endpoint,
            canonical_function=result.canonical_function,
            http_status=result.http_status,
            dry_run=False,
            extra={"recovery": "legacy_confirm_or_terminal_rest"},
        )
    if result.ret_code is not None and result.ret_code != 0:
        return TransportExchangeResponse(
            phase=ExecutionOutcomePhase.EXCHANGE_REJECTED,
            ret_code=result.ret_code,
            ret_msg=result.ret_msg,
            endpoint=result.endpoint,
            canonical_function=result.canonical_function,
            http_status=result.http_status,
            dry_run=False,
        )
    return TransportExchangeResponse(
        phase=ExecutionOutcomePhase.ACK_AMBIGUOUS,
        ret_code=result.ret_code,
        ret_msg=result.ret_msg,
        endpoint=result.endpoint,
        canonical_function=result.canonical_function,
        dry_run=False,
    )