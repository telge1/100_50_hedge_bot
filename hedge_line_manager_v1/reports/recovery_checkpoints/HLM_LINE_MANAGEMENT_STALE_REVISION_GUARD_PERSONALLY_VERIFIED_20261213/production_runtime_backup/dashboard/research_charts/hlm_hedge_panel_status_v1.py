"""P1HF-H — human-readable hedge execution panel status (no false success)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_execution_gate_v1 import hedge_execution_status
from .hlm_hedge_lifecycle_v1 import (
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PENDING_TRIGGER,
    HEDGE_PREPARED,
    HEDGE_REJECTED,
    HEDGE_SUBMITTING,
    HEDGE_TRIGGER_ALREADY_CROSSED,
    HEDGE_UNKNOWN,
    TP_ACTIVE,
    TP_FILLED,
    TP_REJECTED,
    TP_SUBMITTING,
    TP_UNKNOWN,
    merge_lifecycle,
)

_PANEL_LABELS: dict[str, str] = {
    "hedge_execution_disabled": "Hedge Execution deaktiviert",
    "hedge_waiting_long_fill": "Hedge wartet auf Long Fill",
    "hedge_prepared": "Hedge vorbereitet",
    "hedge_conditional_active": "Hedge Conditional auf Bybit aktiv",
    "hedge_submitting": "Hedge wird gesendet",
    "hedge_partially_filled": "Hedge teilweise gefüllt",
    "hedge_filled": "Hedge gefüllt",
    "hedge_trigger_crossed": "Hedge Trigger bereits überschritten",
    "hedge_min_qty_blocked": "Hedge-Mindestmenge nicht erreicht",
    "hedge_exchange_unknown": "Unklarer Exchange-Zustand (Hedge)",
    "partial_tp_active": "Partial TP aktiv",
    "partial_tp_filled": "Partial TP ausgeführt",
    "partial_tp_pending_ack": "Partial TP gesendet — Exchange-Bestätigung ausstehend",
    "partial_tp_unknown": "Unklarer Exchange-Zustand (TP)",
    "short_without_long": "SHORT_WITHOUT_LONG — kritisch",
    "long_flat_hedge_race": "Long flat / Hedge-Race — Opening Writes blockiert",
    "rehedge_active": "Re-Hedge Conditional aktiv",
    "rehedge_qty_amend_pending": "Re-Hedge Qty-Amend ausstehend",
    "rehedge_qty_amend_unknown": "Re-Hedge Qty-Amend unklar",
    "over_hedge": "Überabsicherung — Eröffnungen blockiert",
    "hedge_rejected": "Hedge Open abgelehnt — Exchange-Fehler",
    "initial_tp_pending": "Initial Long TP ausstehend",
    "initial_tp_active": "Initial Long TP auf Bybit aktiv",
    "initial_tp_rejected": "Initial Long TP abgelehnt",
    "required_order_missing": "Erforderliche Order fehlt / fehlgeschlagen",
    "close_rest_waiting_partial_tp": "Close Rest wartet auf Partial TP",
    "close_rest_deferred": "Close Rest zurückgestellt (keine Exchange-Order)",
    "close_rest_submitting": "Close Rest wird gesendet",
    "close_rest_active": "Close Rest Conditional auf Bybit aktiv",
    "close_rest_filled": "Close Rest ausgeführt",
    "close_rest_cancelled": "Close Rest storniert",
    "close_rest_rejected": "Close Rest abgelehnt",
    "close_rest_unknown": "Unklarer Exchange-Zustand (Close Rest)",
}


def build_close_rest_trading_box_card(
    *,
    session_doc: dict[str, Any] | None,
    short_qty: Decimal | str | float | int | None = None,
    symbol: str | None = None,
) -> dict[str, Any] | None:
    """Fourth Trading Box row — trigger, qty, German lifecycle label."""
    from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility

    doc = session_doc or {}
    sym = str(symbol or doc.get("symbol") or "").upper()
    vis = build_close_rest_visibility(session_doc=doc, short_qty=short_qty, symbol=sym or None)
    phase = str(vis.get("phase") or "idle")
    if phase == "idle" and not vis.get("partial_tp_ready"):
        return None
    trig = vis.get("desired_trigger_price") or vis.get("confirmed_trigger_price")
    qty = vis.get("remaining_short_qty")
    from .hlm_direction_config_v1 import is_short_primary_doc

    up_dir = not is_short_primary_doc(doc)
    defer = vis.get("defer_reason")
    st = str(vis.get("lifecycle_state") or "")
    status_key = "hidden"
    if phase == "waiting_partial_tp" or (not vis.get("partial_tp_ready") and phase == "idle"):
        status_key = "waiting_partial_tp"
        label = "Wartet auf Partial TP"
    elif phase == "deferred" or defer == "CLOSE_REST_TRIGGER_ALREADY_CROSSED":
        status_key = "deferred_crossed"
        if up_dir:
            label = "Nicht platziert – Marktpreis bereits über Trigger"
        else:
            label = "Nicht platziert – Marktpreis bereits unter Trigger"
    elif phase == "submitting" or (vis.get("exchange_order_id") and not vis.get("exchange_confirmed_active")):
        status_key = "submitting"
        label = "Wird platziert"
    elif phase == "active" and vis.get("exchange_confirmed_active"):
        status_key = "active"
        label = "Aktiv"
    elif phase == "terminal" and st == "CLOSE_REST_FILLED":
        status_key = "filled"
        label = "Gefüllt"
    elif phase == "terminal" and st == "CLOSE_REST_CANCELLED":
        status_key = "cancelled"
        label = "Storniert"
    elif phase in ("rejected", "unknown") or st in ("CLOSE_REST_REJECTED", "CLOSE_REST_UNKNOWN"):
        status_key = "error"
        label = "Fehler"
    elif phase == "eligible_pending_submit" and trig:
        status_key = "eligible"
        label = "Wird platziert"
    else:
        label = _PANEL_LABELS.get("close_rest_deferred", "Close Rest")
    reason = defer or (vis.get("price_evidence") or {}).get("error")
    return {
        "visible": phase not in ("idle",) or vis.get("partial_tp_ready"),
        "trigger_price": trig,
        "remaining_qty": qty,
        "status_key": status_key,
        "status_label_de": label,
        "defer_reason": reason,
        "phase": phase,
        "exchange_confirmed_active": bool(vis.get("exchange_confirmed_active")),
        "manual_trigger": bool(vis.get("close_rest_manual_trigger")),
    }


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def build_hedge_panel_status(
    *,
    session_doc: dict[str, Any] | None,
    long_qty: Decimal | str | float | int | None = None,
    short_qty: Decimal | str | float | int | None = None,
    hedge_configured: bool = True,
    entry_only: bool = False,
) -> dict[str, Any]:
    gate = hedge_execution_status()
    lifecycle = merge_lifecycle(session_doc)
    lq = _dec(long_qty)
    sq = _dec(short_qty)
    blockers = list(lifecycle.get("blockers") or [])
    crit = lifecycle.get("critical") or {}
    flags: list[str] = []
    primary = "hedge_prepared"
    severity = "info"
    exchange_confirmed_hedge = lifecycle.get("hedge_state") in (
        HEDGE_PENDING_TRIGGER,
        HEDGE_PARTIALLY_FILLED,
        HEDGE_FILLED,
    )
    tp_state = str(lifecycle.get("tp_state") or "")
    exchange_confirmed_tp = tp_state == TP_FILLED or (
        bool(lifecycle.get("first_tp_done")) and tp_state == TP_ACTIVE
    )

    if not gate.get("hedge_execution_enabled"):
        primary = "hedge_execution_disabled"
        flags.append("gate_off")
    if primary == "hedge_execution_disabled":
        pass
    elif entry_only or not hedge_configured:
        primary = "hedge_prepared"
        flags.append("no_hedge_setup")
    elif crit.get("code") == "OVER_HEDGE":
        primary = "over_hedge"
        severity = "critical"
    elif crit.get("code") == "SHORT_WITHOUT_LONG":
        primary = "short_without_long"
        severity = "critical"
    elif lifecycle.get("long_flat_hedge_race"):
        primary = "long_flat_hedge_race"
        severity = "critical"
    elif lifecycle.get("hedge_state") == HEDGE_TRIGGER_ALREADY_CROSSED:
        primary = "hedge_trigger_crossed"
        severity = "warning"
    elif lifecycle.get("hedge_state") == HEDGE_REJECTED and lq > 0:
        primary = "hedge_rejected"
        severity = "warning"
    elif lq > 0 and hedge_configured and lifecycle.get("hedge_state") in (HEDGE_PREPARED, HEDGE_SUBMITTING, None, ""):
        init_legs = dict((session_doc or {}).get("exit_legs") or {})
        long_tp = dict(init_legs.get("long_tp") or {})
        if long_tp.get("confirmed_price") or long_tp.get("order_id"):
            primary = "initial_tp_active"
        elif lifecycle.get("hedge_state") != HEDGE_REJECTED:
            primary = "initial_tp_pending"
    elif lq <= 0 and hedge_configured:
        primary = "hedge_waiting_long_fill"
    elif lifecycle.get("hedge_state") == HEDGE_UNKNOWN:
        primary = "hedge_exchange_unknown"
        severity = "warning"
    elif lifecycle.get("tp_state") == TP_UNKNOWN:
        primary = "partial_tp_unknown"
        severity = "warning"
    elif lifecycle.get("tp_state") == TP_SUBMITTING and not lifecycle.get("tp_ack"):
        primary = "partial_tp_pending_ack"
        severity = "warning"
    elif lifecycle.get("rehedge_qty_amend_state") == "REHEDGE_QTY_AMEND_UNKNOWN":
        primary = "rehedge_qty_amend_unknown"
        severity = "warning"
    elif lifecycle.get("rehedge_qty_amend_state") == "REHEDGE_QTY_AMEND_SUBMITTING":
        primary = "rehedge_qty_amend_pending"
        severity = "warning"
    elif str(lifecycle.get("rehedge_state") or "") == "REHEDGE_ACTIVE":
        primary = "rehedge_active"
    elif lifecycle.get("tp_state") == TP_FILLED:
        primary = "partial_tp_filled"
        try:
            from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility

            cr_vis = build_close_rest_visibility(session_doc=session_doc, short_qty=sq, symbol=str((session_doc or {}).get("symbol") or ""))
            cr_phase = str(cr_vis.get("phase") or "idle")
            if cr_phase == "deferred":
                primary = "close_rest_deferred"
                severity = "warning"
            elif cr_phase == "submitting":
                primary = "close_rest_submitting"
            elif cr_phase == "active":
                primary = "close_rest_active"
            elif cr_phase == "terminal":
                st_cr = str(cr_vis.get("lifecycle_state") or "")
                if st_cr == "CLOSE_REST_FILLED":
                    primary = "close_rest_filled"
                elif st_cr == "CLOSE_REST_CANCELLED":
                    primary = "close_rest_cancelled"
                elif st_cr == "CLOSE_REST_REJECTED":
                    primary = "close_rest_rejected"
            elif cr_phase == "unknown":
                primary = "close_rest_unknown"
                severity = "warning"
            elif cr_phase == "rejected":
                primary = "close_rest_rejected"
                severity = "warning"
            elif cr_phase == "waiting_partial_tp" and hedge_configured and lq > 0:
                primary = "close_rest_waiting_partial_tp"
        except Exception:
            pass
    elif lifecycle.get("tp_state") == TP_ACTIVE and lifecycle.get("tp_ack"):
        primary = "partial_tp_active"
    elif lifecycle.get("hedge_state") in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED):
        primary = "hedge_filled" if lifecycle.get("hedge_state") == HEDGE_FILLED else "hedge_partially_filled"
    elif lifecycle.get("hedge_state") == HEDGE_PENDING_TRIGGER:
        primary = "hedge_conditional_active"
    elif lifecycle.get("hedge_state") == HEDGE_SUBMITTING:
        primary = "hedge_submitting"
    elif any(b in blockers for b in ("below_min_notional", "below_qty_step", "MIN_QTY")):
        primary = "hedge_min_qty_blocked"
        severity = "warning"

    if lifecycle.get("tp_state") == TP_REJECTED:
        if primary not in ("hedge_rejected", "partial_tp_unknown"):
            primary = "initial_tp_rejected"
        severity = "warning"
    if lifecycle.get("hedge_state") == HEDGE_REJECTED:
        severity = "warning"

    execution_blockers: list[str] = []
    if lq > 0 and hedge_configured and lifecycle.get("hedge_state") == HEDGE_REJECTED:
        execution_blockers.append("hedge_open_rejected")
    if lq > 0 and hedge_configured and lifecycle.get("hedge_state") in (
        HEDGE_PREPARED,
        HEDGE_REJECTED,
        HEDGE_SUBMITTING,
        None,
        "",
    ):
        init_legs = dict((session_doc or {}).get("exit_legs") or {})
        if not dict(init_legs.get("long_tp") or {}).get("confirmed_price"):
            execution_blockers.append("initial_long_tp_missing")

    out: dict[str, Any] = {
        "primary_key": primary,
        "primary_label": _PANEL_LABELS.get(primary, primary),
        "severity": severity,
        "flags": flags,
        "hedge_state": lifecycle.get("hedge_state"),
        "tp_state": lifecycle.get("tp_state"),
        "hedge_cancel_state": lifecycle.get("hedge_cancel_state"),
        "blockers": blockers,
        "critical": crit or None,
        "gate": gate,
        "long_qty": format(lq, "f"),
        "short_qty": format(sq, "f"),
        "rehedge_state": lifecycle.get("rehedge_state"),
        "rehedge_submitted_qty": lifecycle.get("rehedge_submitted_qty"),
        "rehedge_submitted_trigger": lifecycle.get("rehedge_submitted_trigger"),
        "rehedge_qty_amend_state": lifecycle.get("rehedge_qty_amend_state"),
        "execution_blockers": execution_blockers,
        "hedge_rejection_hint": lifecycle.get("hedge_reject_reason") or (
            "exchange_rejected" if lifecycle.get("hedge_state") == HEDGE_REJECTED else None
        ),
        "initial_long_tp_sync_state": (
            "confirmed"
            if dict(((session_doc or {}).get("exit_legs") or {}).get("long_tp") or {}).get("confirmed_price")
            else "pending"
        ),
        "exchange_confirmed": {
            "hedge_order_ack": exchange_confirmed_hedge,
            "partial_tp_ack": exchange_confirmed_tp,
            "rehedge_order_ack": str(lifecycle.get("rehedge_state") or "") == "REHEDGE_ACTIVE",
            "close_rest_order_ack": False,
            "show_success_only_when_confirmed": True,
        },
        "labels": dict(_PANEL_LABELS),
    }
    try:
        from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility

        cr_vis = build_close_rest_visibility(
            session_doc=session_doc,
            short_qty=sq,
            symbol=str((session_doc or {}).get("symbol") or ""),
        )
        out["close_rest_visibility"] = cr_vis
        out["exchange_confirmed"]["close_rest_order_ack"] = bool(cr_vis.get("exchange_confirmed_active"))
        out["close_rest_trading_box"] = build_close_rest_trading_box_card(
            session_doc=session_doc,
            short_qty=sq,
            symbol=str((session_doc or {}).get("symbol") or ""),
        )
    except Exception:
        pass
    return out