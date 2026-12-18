"""Backward-compatible re-exports — use hlm_live_real_chart_order_adapter_v1."""

from __future__ import annotations

from typing import Any

from .hlm_live_real_chart_order_adapter_v1 import (
    KIND_HEDGE_STOP_MARKET,
    bind_chart_line_to_exchange,
    reconcile_ambiguous_chart_binding,
    resolve_submit_order_id,
    resolve_submit_order_link,
)

bind_hedge_line_to_exchange = bind_chart_line_to_exchange


def mark_prepared_order_exchange_active(*args, **kwargs):
    from .hlm_live_real_chart_order_adapter_v1 import mark_prepared_order_exchange_active as _mark

    return _mark(*args, **kwargs)


def reconcile_ambiguous_hedge_binding(
    order_manager: Any,
    session_doc: dict[str, Any],
    preview: dict[str, Any],
    *,
    live_line_ref: str,
    line: dict[str, Any],
    prep: dict[str, Any],
    workspace: Any | None = None,
) -> dict[str, Any]:
    return reconcile_ambiguous_chart_binding(
        order_manager,
        session_doc,
        preview,
        live_line_ref=live_line_ref,
        line=line,
        prep=prep,
        workspace=workspace,
        chart_kind=KIND_HEDGE_STOP_MARKET,
    )