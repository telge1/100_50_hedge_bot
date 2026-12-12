"""Close Rest panel/chart visibility projection (deferred vs exchange-confirmed)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    CLOSE_REST_REJECTED,
    CLOSE_REST_SUBMITTING,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    CLOSE_REST_UNKNOWN,
    TP_FILLED,
    merge_lifecycle,
)
from .hlm_hedge_schema_v1 import (
    EXECUTION_STATUS_ACTIVE,
    EXECUTION_STATUS_DRAFT,
    EXECUTION_STATUS_FILLED,
    EXECUTION_STATUS_REPLACING,
)
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from .hlm_live_price_snapshot_v1 import LivePriceSnapshot, fetch_live_price_snapshot


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _partial_tp_ready(*, session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    if lifecycle.get("first_tp_done"):
        return True
    if session_doc.get("hedge_close_25_fill_confirmed") and lifecycle.get("tp_ack"):
        return True
    return str(lifecycle.get("tp_state") or "") == TP_FILLED


def build_close_rest_visibility(
    *,
    session_doc: dict[str, Any] | None,
    short_qty: Decimal | str | float | int | None = None,
    price_snapshot: LivePriceSnapshot | None = None,
    symbol: str | None = None,
) -> dict[str, Any]:
    doc = session_doc or {}
    lifecycle = merge_lifecycle(doc)
    sym = str(symbol or doc.get("symbol") or "").upper()
    state = str(lifecycle.get("close_rest_state") or "")
    done = bool(lifecycle.get("close_rest_done"))
    omap = dict(doc.get("order_map") or {})
    mapped = dict(omap.get(CLOSE_REST_AUTO_LINE_REF) or {})
    oid = str(mapped.get("order_id") or lifecycle.get("close_rest_order_id") or "").strip()
    desired_trigger = lifecycle.get("close_rest_submitted_trigger")
    confirmed_trigger = mapped.get("confirmed_trigger_price") or (
        desired_trigger if oid else None
    )
    qty = mapped.get("close_rest_qty") or lifecycle.get("close_rest_submitted_qty")
    defer_reason = None
    if state == CLOSE_REST_TRIGGER_ALREADY_CROSSED:
        defer_reason = lifecycle.get("close_rest_deferred_abort_reason") or CLOSE_REST_TRIGGER_ALREADY_CROSSED
    if defer_reason is None and CLOSE_REST_TRIGGER_ALREADY_CROSSED in (lifecycle.get("blockers") or []):
        defer_reason = CLOSE_REST_TRIGGER_ALREADY_CROSSED

    partial_ready = _partial_tp_ready(session_doc=doc, lifecycle=lifecycle)
    phase = "idle"
    if done or state in (CLOSE_REST_FILLED, CLOSE_REST_CANCELLED, CLOSE_REST_REJECTED):
        phase = "terminal"
    elif state == CLOSE_REST_TRIGGER_ALREADY_CROSSED or (
        defer_reason == CLOSE_REST_TRIGGER_ALREADY_CROSSED and not oid
    ):
        phase = "deferred"
    elif state == CLOSE_REST_SUBMITTING:
        phase = "submitting"
    elif state == CLOSE_REST_ACTIVE or (oid and state not in (CLOSE_REST_UNKNOWN,)):
        phase = "active"
    elif state == CLOSE_REST_UNKNOWN:
        phase = "unknown"
    elif state == CLOSE_REST_REJECTED:
        phase = "rejected"
    elif not partial_ready:
        phase = "waiting_partial_tp"
    elif desired_trigger and not oid:
        phase = "eligible_pending_submit"

    prices = price_snapshot
    if prices is None and sym:
        try:
            prices = fetch_live_price_snapshot(sym)
        except Exception:
            prices = None
    last_fresh = prices.fresh_last_price() if prices else None
    last_any = prices.last_price if prices else None
    price_evidence = {
        "last_price": format(last_any, "f") if last_any is not None else None,
        "last_price_fresh": format(last_fresh, "f") if last_fresh is not None else None,
        "source": getattr(prices, "source", None) if prices else None,
        "age_sec": round(prices.age_sec, 3) if prices else None,
        "max_age_sec": getattr(prices, "max_age_sec", None) if prices else None,
    }

    sq = _dec(short_qty)
    if sq <= 0 and qty not in (None, ""):
        try:
            sq = _dec(qty)
        except Exception:
            pass

    return {
        "phase": phase,
        "lifecycle_state": state or None,
        "done": done,
        "partial_tp_ready": partial_ready,
        "desired_trigger_price": str(desired_trigger) if desired_trigger not in (None, "") else None,
        "confirmed_trigger_price": str(confirmed_trigger) if confirmed_trigger not in (None, "") else None,
        "remaining_short_qty": format(sq, "f") if sq > 0 else (str(qty) if qty not in (None, "") else None),
        "exchange_order_id": oid or None,
        "order_link_id": mapped.get("order_link_id") or lifecycle.get("close_rest_order_link_id"),
        "defer_reason": defer_reason,
        "deferred_at_ms": doc.get("close_rest_deferred_at_ms"),
        "close_rest_manual_trigger": bool(lifecycle.get("close_rest_manual_trigger")),
        "price_evidence": price_evidence,
        "exchange_confirmed_active": bool(oid) and phase == "active",
        "no_exchange_order": not bool(oid),
    }


def apply_close_rest_projection_to_action_line(
    row: dict[str, Any],
    visibility: dict[str, Any],
) -> dict[str, Any]:
    if str(row.get("hedge_action") or "") != "hedge_close_rest":
        return row
    out = dict(row)
    ref = str(out.get("live_line_ref") or CLOSE_REST_AUTO_LINE_REF)
    if ref != CLOSE_REST_AUTO_LINE_REF and not out.get("live_line_ref"):
        out["live_line_ref"] = CLOSE_REST_AUTO_LINE_REF
    phase = str(visibility.get("phase") or "idle")
    oid = visibility.get("exchange_order_id")
    desired = visibility.get("desired_trigger_price")
    confirmed = visibility.get("confirmed_trigger_price")

    if phase == "terminal":
        out["armed"] = False
        out.pop("exchange_order_id", None)
        out["close_rest_terminal"] = True
        out["execution_status"] = EXECUTION_STATUS_FILLED if visibility.get("lifecycle_state") == CLOSE_REST_FILLED else EXECUTION_STATUS_DRAFT
        return out

    if phase == "deferred":
        if desired:
            out["trigger_price_exchange"] = desired
            out["trigger_price_raw"] = desired
        out["execution_status"] = EXECUTION_STATUS_DRAFT
        out["close_rest_deferred"] = True
        out["close_rest_defer_reason"] = visibility.get("defer_reason")
        out["armed"] = False
        out.pop("exchange_order_id", None)
        out.pop("exchange_status", None)
        meta = dict(out.get("close_rest_visibility") or {})
        meta.update({"phase": phase, **{k: visibility.get(k) for k in ("price_evidence", "remaining_short_qty")}})
        out["close_rest_visibility"] = meta
        return out

    exchange_confirmed = bool(visibility.get("exchange_confirmed_active"))

    if phase == "submitting" or (oid and not exchange_confirmed and phase != "terminal"):
        trig = confirmed or desired
        if trig:
            out["trigger_price_exchange"] = trig
            out["trigger_price_raw"] = trig
        if oid:
            out["exchange_order_id"] = oid
        else:
            out.pop("exchange_order_id", None)
        out["execution_status"] = EXECUTION_STATUS_REPLACING
        out["close_rest_submit_pending"] = True
        out["armed"] = False
        out["close_rest_deferred"] = False
        out.pop("close_rest_defer_reason", None)
        meta = dict(out.get("close_rest_visibility") or {})
        meta.update({"phase": phase, "exchange_confirmed_active": False})
        out["close_rest_visibility"] = meta
        return out

    if phase == "active" and exchange_confirmed and oid:
        trig = confirmed or desired
        if trig:
            out["trigger_price_exchange"] = trig
            out["trigger_price_raw"] = trig
            out["exchange_trigger_price"] = trig
        out["exchange_order_id"] = oid
        out["execution_status"] = EXECUTION_STATUS_ACTIVE
        out["armed"] = True
        out["close_rest_deferred"] = False
        out.pop("close_rest_submit_pending", None)
        return out

    if desired and phase in ("eligible_pending_submit", "waiting_partial_tp", "idle"):
        out["trigger_price_exchange"] = desired
        out["trigger_price_raw"] = desired
        out["execution_status"] = EXECUTION_STATUS_DRAFT
        out["armed"] = False
        out.pop("exchange_order_id", None)
    return out


def enrich_action_lines_close_rest_projection(
    lines: list[dict[str, Any]],
    *,
    session_doc: dict[str, Any] | None,
    symbol: str,
    short_qty: Decimal | str | float | int | None = None,
) -> list[dict[str, Any]]:
    if not session_doc:
        return list(lines)
    vis = build_close_rest_visibility(session_doc=session_doc, short_qty=short_qty, symbol=symbol)
    out: list[dict[str, Any]] = []
    touched = False
    for line in lines:
        if str(line.get("hedge_action") or "") == "hedge_close_rest":
            out.append(apply_close_rest_projection_to_action_line(dict(line), vis))
            touched = True
        else:
            out.append(dict(line))
    if not touched and vis.get("phase") in ("deferred", "active", "submitting", "eligible_pending_submit"):
        row = apply_close_rest_projection_to_action_line(
            {
                "hedge_action": "hedge_close_rest",
                "live_line_ref": CLOSE_REST_AUTO_LINE_REF,
                "trigger_direction": "up",
            },
            vis,
        )
        if vis.get("desired_trigger_price") or vis.get("confirmed_trigger_price"):
            out.append(row)
    return out