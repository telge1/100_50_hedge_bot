"""REAL Long Limit entry chart overlay (draggable, orderId-bound)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_amend_v1 import resolve_entry_open_order
from .hlm_live_order_terminal_v1 import _norm_status
from .hlm_live_pending_entry_v1 import pending_entry_session_active


def _coin_label(symbol: str) -> str:
    sym = str(symbol or "").upper()
    if sym.endswith("USDT"):
        return sym[:-4]
    return sym


def _entry_fill_price_from_session(session: dict[str, Any]) -> str | None:
    from .hlm_live_entry_fill_authority_v1 import authoritative_long_entry_fill_price

    return authoritative_long_entry_fill_price(session)


def build_real_market_entry_fill_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not session or not session.get("real_session_active"):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_market',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: not session or not session.get('real_session_active')",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    strat = (preview or {}).get("strategy") or {}
    if str(strat.get("entry_type") or "Market").lower() != "market":
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_market',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: str(strat.get('entry_type') or 'Market').lower() != 'market'",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    px = _entry_fill_price_from_session(session)
    if not px:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_market',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: not px',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    try:
        lpx = float(px)
    except (TypeError, ValueError):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_market',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'exception_handler',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    if lpx <= 0:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_market',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: lpx <= 0',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    from .hlm_live_real_projection_v1 import build_canonical_real_projection

    proj = build_canonical_real_projection(session, symbol=symbol, preview=preview)
    primary = proj.get("primary_entry") or {}
    if str(primary.get("position_idx")) == "2":
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_market',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: str(primary.get('position_idx')) == '2'",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    qty = primary.get("quantity") if primary.get("resolution") == "confirmed" else None
    if qty in (None, ""):
        qty = strat.get("planned_long_qty") or "0"
    sid = setup_id.replace("-live", "")
    coin = _coin_label(symbol)
    row = {
        "id": overlay_id(sid, "long_market_fill_real"),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": lpx,
        "label_text": f"LONG ENTRY | {qty} {coin}",
        "axis_price_label": str(px),
        "style": {"color": "#2e7d32", "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": "long_market_fill_real",
            "hedge_action": "main_long_open",
            "hedge_setup_id": sid,
            "live_line_ref": LIVE_ENTRY_REF,
            "representation": "position_reference",
            "position_qty": str(qty),
            "locked": True,
            "draggable": False,
            "limit_price": str(px),
            "execution_status": "FILLED",
            "pending_entry": False,
            "not_live_filled": False,
            "hit_test": False,
            "drag_handler": None,
        },
        "visible": True,
    }
    try:
        from .hlm_execution_trace_obs_v1 import emit_chart_projection

        live_sid = setup_id if str(setup_id).endswith("-live") else f"{setup_id}-live"
        emit_chart_projection(
            kind="overlay",
            symbol=symbol.upper(),
            live_setup_id=live_sid,
            payload={
                "overlay_kind": "entry_fill",
                "rendered_price": row.get("price"),
                "trade_generation": session.get("trade_generation"),
                "restore_source": "browser_session_refresh",
            },
        )
    except Exception:
        pass
    try:
        from hlm.observability import ComponentId, log_decision
        log_decision(
            ComponentId.CHART,
            event_name='real_entry_overlay_decision',
            message='real entry overlay decision',
            decision="rendered",
            inputs={
                        "symbol": symbol,
                        "live_setup_id": setup_id,
                        "overlay_kind": 'long_market',
                        "trade_generation":
                            (session or {}).get("trade_generation"),
                        "primary_side":
                            (session or {}).get("primary_side"),
                    },
            result={
                        "branch": 'function_return',
                        "real_session_active":
                            (session or {}).get("real_session_active"),
                        "entry_submit_status":
                            (session or {}).get("entry_submit_status"),
                        "confirmed_position_status":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("status"),
                        "confirmed_long_qty":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("long_qty"),
                        "confirmed_short_qty":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("short_qty"),
                        "resolved_price": str(locals().get("px")),
                        "resolved_quantity": str(locals().get("qty")),
                        "draggable": locals().get("draggable"),
                        "order_id": locals().get("oid"),
                        "pending": locals().get("pending"),
                        "order_open": locals().get("order_open"),
                    },
        )
    except Exception:
        pass
    return row


def build_real_limit_entry_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not session or session.get("entry_cancelled"):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: not session or session.get('entry_cancelled')",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    strat = (preview or {}).get("strategy") or {}
    if str(strat.get("entry_type") or "Market").lower() != "limit":
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: str(strat.get('entry_type') or 'Market').lower() != 'limit'",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    pending = pending_entry_session_active(session)
    has_map = bool((session.get("order_map") or {}).get(LIVE_ENTRY_REF))
    if not pending and not has_map:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: not pending and (not has_map)',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None

    open_row = resolve_entry_open_order(
        symbol=symbol, setup_id=setup_id, session=session, open_orders=open_orders
    )
    if session.get("entry_submit_status") == "ORDER_CONFIRMED" and not open_row:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: session.get('entry_submit_status') == 'ORDER_CONFIRMED' and (not open_row)",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None

    px = None
    qty = strat.get("planned_long_qty") or "0"
    oid = None
    if open_row:
        px = open_row.get("price")
        qty = open_row.get("leavesQty") or open_row.get("qty") or qty
        oid = open_row.get("orderId")
    if px is None:
        px = session.get("entry_limit_price_exchange") or strat.get("limit_price")
    if px is None and pending:
        px = strat.get("limit_price")
    if not px:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: not px',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    try:
        lpx = float(px)
    except (TypeError, ValueError):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'exception_handler',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    if lpx <= 0:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'long_limit',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: lpx <= 0',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None

    sid = setup_id.replace("-live", "")
    coin = _coin_label(symbol)
    if session.get("entry_cancel_inflight"):
        amend_state = "CANCELLING"
    elif session.get("entry_amend_inflight"):
        amend_state = "AMENDING"
    else:
        amend_state = "OPEN"
    leaves = Decimal("0")
    order_open = False
    if open_row:
        leaves = Decimal(str(open_row.get("leavesQty") or open_row.get("qty") or "0"))
        st = _norm_status(str(open_row.get("orderStatus") or ""))
        order_open = st != "filled" and leaves > 0
    draggable = (
        bool(pending)
        and bool(open_row)
        and order_open
        and not session.get("entry_amend_inflight")
        and not session.get("entry_cancel_inflight")
        and pending_entry_session_active(session)
    )
    label = f"LONG LIMIT | {qty} {coin}"

    map_row = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    gen = session.get("entry_order_link_generation")
    link = str(map_row.get("order_link_id") or (open_row or {}).get("orderLinkId") or "")
    if session.get("entry_submit_inflight") and not open_row:
        draggable = False
        amend_state = "SUBMITTING"
    try:
        from hlm.observability import ComponentId, log_decision
        log_decision(
            ComponentId.CHART,
            event_name='real_entry_overlay_decision',
            message='real entry overlay decision',
            decision="rendered",
            inputs={
                        "symbol": symbol,
                        "live_setup_id": setup_id,
                        "overlay_kind": 'long_limit',
                        "trade_generation":
                            (session or {}).get("trade_generation"),
                        "primary_side":
                            (session or {}).get("primary_side"),
                    },
            result={
                        "branch": 'function_return',
                        "real_session_active":
                            (session or {}).get("real_session_active"),
                        "entry_submit_status":
                            (session or {}).get("entry_submit_status"),
                        "confirmed_position_status":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("status"),
                        "confirmed_long_qty":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("long_qty"),
                        "confirmed_short_qty":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("short_qty"),
                        "resolved_price": str(locals().get("px")),
                        "resolved_quantity": str(locals().get("qty")),
                        "draggable": locals().get("draggable"),
                        "order_id": locals().get("oid"),
                        "pending": locals().get("pending"),
                        "order_open": locals().get("order_open"),
                    },
        )
    except Exception:
        pass
    return {
        "id": overlay_id(sid, "long_limit_real"),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": lpx,
        "label_text": label,
        "axis_price_label": str(px),
        "style": {"color": "#2e7d32", "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": "long_limit_real",
            "hedge_action": "main_long_open",
            "hedge_setup_id": sid,
            "live_line_ref": LIVE_ENTRY_REF,
            "locked": not draggable,
            "draggable": draggable,
            "exchange_order_id": str(oid or map_row.get("order_id") or ""),
            "order_id": str(oid or map_row.get("order_id") or ""),
            "order_link_id": link or None,
            "limit_qty": str(qty),
            "leaves_qty": str(leaves or qty),
            "limit_price": str(px),
            "entry_order_link_generation": gen,
            "execution_status": amend_state,
            "pending_entry": pending,
            "not_live_filled": False,
            "hit_test": draggable,
            "drag_handler": "long_limit_real" if draggable else None,
        },
        "visible": True,
    }


def append_real_limit_entry_overlay(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
    workspace: Any,
) -> list[dict[str, Any]]:
    from .hlm_live_gate_v1 import live_preview_enabled
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    if not live_preview_enabled():
        return overlays
    sym = str(symbol or "").upper()
    setup = setup_id_for_symbol(sym)
    if not setup:
        return overlays
    live_setup_id = f"{setup}-live"
    sess = load_real_session(sym, live_setup_id)
    if not sess:
        return overlays
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
    open_orders: list[dict[str, Any]] = []
    try:
        from .hlm_bybit_readonly_v1 import fetch_open_orders

        bundle = fetch_open_orders(sym)
        if isinstance(bundle, dict) and bundle.get("ok"):
            open_orders = list(bundle.get("orders") or [])
    except Exception:
        pass
    from .hlm_live_pending_entry_v1 import pending_entry_session_active, sync_pending_entry_order_binding

    if pending_entry_session_active(sess):
        sync_pending_entry_order_binding(
            sess,
            symbol=sym,
            live_setup_id=live_setup_id,
            open_orders=open_orders,
            preview=preview,
        )
    from .hlm_entry_overlay_exclusivity_v1 import strip_conflicting_entry_overlays

    out = strip_conflicting_entry_overlays(
        overlays,
        hedge_setup_id=setup,
        session=sess,
        open_orders=open_orders,
    )
    row = build_real_limit_entry_overlay(
        symbol=sym,
        setup_id=live_setup_id,
        session=sess,
        open_orders=open_orders,
        preview=preview,
    )
    market_fill = build_real_market_entry_fill_overlay(
        symbol=sym,
        setup_id=live_setup_id,
        session=sess,
        preview=preview,
    )
    if market_fill:
        mf_id = str(market_fill.get("id") or "")
        out = [o for o in out if str(o.get("id") or "") != mf_id]
        out.append(market_fill)
    if not row:
        return out
    rid = str(row.get("id") or "")
    out = [o for o in out if str(o.get("id") or "") != rid]
    prepared_id = overlay_id(setup, "long_limit_prepared")
    out = [o for o in out if str(o.get("id") or "") != prepared_id]
    out = [
        o
        for o in out
        if str((o.get("metadata") or {}).get("hlm_exit_kind") or "") != "long_limit_prepared"
        or not pending_entry_session_active(sess)
    ]
    out.append(row)
    try:
        from .hlm_execution_trace_obs_v1 import emit_chart_projection

        emit_chart_projection(
            kind="overlay",
            symbol=sym,
            live_setup_id=live_setup_id,
            payload={
                "overlay_kind": "entry_limit",
                "rendered_price": row.get("price"),
                "order_id": (row.get("metadata") or {}).get("order_id"),
                "trade_generation": sess.get("trade_generation"),
                "restore_source": "browser_session_refresh",
            },
        )
        if market_fill:
            emit_chart_projection(
                kind="overlay",
                symbol=sym,
                live_setup_id=live_setup_id,
                payload={
                    "overlay_kind": "entry_fill",
                    "rendered_price": market_fill.get("price"),
                    "trade_generation": sess.get("trade_generation"),
                    "restore_source": "browser_session_refresh",
                },
            )
    except Exception:
        pass
    return out


def build_live_preview_prepared_limit_overlay(
    *,
    symbol: str,
    setup_id: str,
    preview: dict[str, Any],
) -> dict[str, Any] | None:
    """Green draggable prepared LONG limit from LIVE preview only (no SIM lab)."""
    if str(preview.get("status") or "") != "PREVIEW":
        return None
    strat = preview.get("strategy") or {}
    if str(strat.get("entry_type") or "Market").lower() != "limit":
        return None
    px = strat.get("limit_price")
    if px in (None, ""):
        return None
    try:
        lpx = float(px)
    except (TypeError, ValueError):
        return None
    if lpx <= 0:
        return None
    qty = str(strat.get("planned_long_qty") or "")
    sid = setup_id.replace("-live", "")
    coin = _coin_label(symbol)
    return {
        "id": overlay_id(sid, "long_limit_prepared_real"),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": lpx,
        "label_text": f"LONG LIMIT (LIVE PREPARED) · {qty} @ {px}",
        "axis_price_label": str(px),
        "style": {"color": "#2e7d32", "width": 2, "line_style": "dashed", "opacity": 0.98},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": "long_limit_prepared_real",
            "hedge_action": "main_long_open",
            "hedge_setup_id": sid,
            "live_line_ref": LIVE_ENTRY_REF,
            "locked": False,
            "draggable": True,
            "simulation_only": False,
            "prepared_entry": True,
            "hit_test": True,
            "drag_handler": "long_limit_prepared_real",
            "execution_status": "PREVIEW_PREPARED",
            "not_live_filled": True,
            "limit_price_source": str(strat.get("limit_price_source") or "real_operator"),
        },
        "visible": True,
    }


def append_live_preview_prepared_limit_overlay(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
    workspace: Any,
) -> list[dict[str, Any]]:
    from .hlm_live_gate_v1 import live_preview_enabled
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import load_preview, live_setup_id_from_hedge, resolve_live_preview_dir
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    if not live_preview_enabled():
        return overlays
    sym = str(symbol or "").upper()
    setup = setup_id_for_symbol(sym)
    if not setup:
        return overlays
    live_setup_id = live_setup_id_from_hedge(setup)
    sess = load_real_session(sym, live_setup_id) or {}
    if sess.get("real_session_active") or pending_entry_session_active(sess):
        return overlays
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
    if not preview:
        return overlays
    row = build_live_preview_prepared_limit_overlay(
        symbol=sym,
        setup_id=live_setup_id,
        preview=preview,
    )
    if not row:
        return overlays
    rid = str(row.get("id") or "")
    out = [o for o in overlays if str(o.get("id") or "") != rid]
    out = [
        o
        for o in out
        if str((o.get("metadata") or {}).get("hlm_exit_kind") or "") != "long_limit_prepared_real"
    ]
    out.append(row)
    return out