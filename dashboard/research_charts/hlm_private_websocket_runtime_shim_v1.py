"""Wire private WebSocket runtime ports for dashboard legacy import paths."""

from __future__ import annotations

from hlm.exchange.bybit.websocket.private.runtime_ports import install_private_websocket_runtime_ports


def _wire_private_websocket_runtime_ports() -> None:
    from .hlm_execution_trace_v1 import trace_accounting_flow, trace_emit
    from .hlm_fast_execution_v1 import ingest_ws_message
    from .hlm_ws_execution_telemetry_v1 import record_match_result
    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from .hlm_worker_ownership_v1 import classify_event_ownership, resolve_action_for_link
    from hlm.execution.order_ownership import order_belongs_to_setup, resolve_tag_for_order_link

    install_private_websocket_runtime_ports(
        ingest_ws_message=ingest_ws_message,
        trace_accounting_flow=trace_accounting_flow,
        trace_emit=trace_emit,
        record_match_result=record_match_result,
        resolve_action_for_link=resolve_action_for_link,
        classify_event_ownership=classify_event_ownership,
        order_belongs_to_setup=order_belongs_to_setup,
        resolve_tag_for_order_link=resolve_tag_for_order_link,
        live_entry_ref=lambda: LIVE_ENTRY_REF,
    )


__all__ = ["_wire_private_websocket_runtime_ports"]