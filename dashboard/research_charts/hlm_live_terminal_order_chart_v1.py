"""Chart projection: hide REAL/SIM execution lines after confirmed terminal lifecycle."""

from __future__ import annotations

from typing import Any

from hlm.core.state_machine.lifecycle_merge import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_SUBMITTING,
    CLOSE_REST_UNKNOWN,
    TERMINAL_CLOSE_REST,
    TERMINAL_HEDGE,
    TERMINAL_TP,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PENDING_TRIGGER,
    HEDGE_SUBMITTING,
    HEDGE_UNKNOWN,
    REHEDGE_ACTIVE,
    REHEDGE_SUBMITTING,
    REHEDGE_UNKNOWN,
    TP_ACTIVE,
    TP_SUBMITTING,
    TP_UNKNOWN,
)

from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed

_POSITION_REFERENCE_KINDS = frozenset(
    {
        "short_entry_real",
        "long_entry_real",
    }
)
_PENDING_ENTRY_ORDER_KINDS = frozenset({"long_limit_real"})
_EXECUTION_ORDER_KINDS = frozenset(
    {
        "hedge_open_real",
        "hedge_close_25_real",
        "re_hedge_real",
        "hedge_close_rest_real",
    }
)

_REHEDGE_TERMINAL = frozenset({"REHEDGE_FILLED", "REHEDGE_REJECTED", "REHEDGE_TRIGGER_ALREADY_CROSSED"})
_HEDGE_OPEN_ACTIVE = frozenset(
    {HEDGE_PENDING_TRIGGER, HEDGE_SUBMITTING, HEDGE_UNKNOWN, HEDGE_PARTIALLY_FILLED}
)
_REHEDGE_ACTIVE = frozenset({REHEDGE_ACTIVE, REHEDGE_SUBMITTING, REHEDGE_UNKNOWN})
_CLOSE_REST_ACTIVE = frozenset({CLOSE_REST_ACTIVE, CLOSE_REST_SUBMITTING, CLOSE_REST_UNKNOWN})


def partial_tp_drawing_retired(
    session: dict[str, Any] | None,
    *,
    meta: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> bool:
    """Presentation-only: hide confirmed filled partial-TP chart line (SIM or promoted REAL)."""
    if not session or not session.get("real_session_active"):
        return False
    if partial_tp_order_display_active(session):
        return False
    from hlm.core.state_machine.snapshot_derive import (
        partial_tp_fill_confirmed,
        partial_tp_order_bound,
    )

    lifecycle = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if not partial_tp_fill_confirmed(session_doc=session, lifecycle=lifecycle):
        return False
    if partial_tp_order_bound(session, preview=preview):
        return False
    if meta is not None:
        ex = str(meta.get("execution_status") or meta.get("exchange_status") or "").upper()
        if ex in ("FILLED", "SIM_FILLED"):
            return True
    if str(lifecycle.get("tp_state") or "") in TERMINAL_TP:
        return True
    return False


def partial_tp_order_display_active(
    session: dict[str, Any],
    *,
    order_display: dict[str, Any] | None = None,
) -> bool:
    """True while the current partial-TP order should remain visible (includes UNRESOLVED)."""
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    tp_state = str(lc.get("tp_state") or "")
    if order_display and order_display.get("is_terminal"):
        return False
    if tp_state in TERMINAL_TP:
        return False
    if tp_state in (TP_ACTIVE, TP_SUBMITTING, "TP_PARTIALLY_FILLED"):
        return True
    if tp_state == TP_UNKNOWN:
        return bool(lc.get("tp_ack") or lc.get("tp_order_id"))
    if lc.get("tp_ack") and tp_state not in TERMINAL_TP:
        return True
    return False


def hedge_open_order_display_active(
    session: dict[str, Any],
    *,
    order_display: dict[str, Any] | None = None,
    execution_status: str | None = None,
) -> bool:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("hedge_state") or "")
    if state in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED):
        return False
    if state in TERMINAL_HEDGE:
        return False
    if execution_status in ("FILLED", "CANCELLED", "CANCELLING", "ERROR"):
        return False
    if order_display and order_display.get("is_terminal"):
        return False
    if state in _HEDGE_OPEN_ACTIVE:
        return True
    return bool(lc.get("hedge_order_id"))


def rehedge_order_display_active(session: dict[str, Any]) -> bool:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("rehedge_state") or "")
    if state in _REHEDGE_TERMINAL:
        return False
    if state in _REHEDGE_ACTIVE:
        return True
    return bool(lc.get("rehedge_order_id")) and state not in _REHEDGE_TERMINAL


def close_rest_order_display_active(session: dict[str, Any]) -> bool:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("close_rest_state") or "")
    if state in TERMINAL_CLOSE_REST:
        return False
    if state in _CLOSE_REST_ACTIVE:
        return True
    if lc.get("close_rest_done"):
        return False
    return False


def overlay_is_pending_limit_entry_order(overlay: dict[str, Any]) -> bool:
    """Pending main entry limit orders — not exchange-confirmed position references."""
    if not isinstance(overlay, dict):
        return False
    meta = overlay.get("metadata") or {}
    kind = str(meta.get("hlm_exit_kind") or "")
    if kind in _PENDING_ENTRY_ORDER_KINDS:
        return bool(meta.get("pending_entry") is not False or meta.get("limit_qty"))
    return False


def overlay_is_confirmed_position_reference(overlay: dict[str, Any]) -> bool:
    """Exchange-confirmed position lines — never retired by execution-order lifecycle."""
    if not isinstance(overlay, dict):
        return False
    meta = overlay.get("metadata") or {}
    if overlay_is_pending_limit_entry_order(overlay):
        return False
    if str(meta.get("representation") or "") == "position_reference":
        return True
    kind = str(meta.get("hlm_exit_kind") or "")
    if kind in _POSITION_REFERENCE_KINDS and meta.get("position_qty") not in (None, ""):
        return True
    if meta.get("position_qty") not in (None, "") and meta.get("draggable") is False and not meta.get("drag_handler"):
        if kind in ("short_entry_real", "long_entry_real"):
            return True
    return False


def real_execution_overlay_terminal(overlay: dict[str, Any], session: dict[str, Any]) -> bool:
    """True when a REAL execution-order overlay should be hidden (not position references)."""
    if overlay_is_confirmed_position_reference(overlay):
        return False
    meta = overlay.get("metadata") or {}
    kind = str(meta.get("hlm_exit_kind") or "")
    action = str(meta.get("hedge_action") or "")
    exec_st = str(meta.get("execution_status") or "")
    if exec_st in ("FILLED", "CANCELLED", "CANCELLING"):
        return True
    if kind == "hedge_open_real" or action == "hedge_open_50":
        return not hedge_open_order_display_active(session, execution_status=exec_st)
    if kind == "hedge_close_25_real" or action == "hedge_close_25":
        ref = str(meta.get("live_line_ref") or "")
        oid = str(meta.get("order_id") or meta.get("exchange_order_id") or "")
        if ref and oid:
            mapped = (session.get("order_map") or {}).get(ref) or {}
            if str(mapped.get("order_id") or "") != oid:
                return True
            status = str(
                mapped.get("exchange_status")
                or mapped.get("order_status")
                or ""
            ).upper()
            return status in (
                "FILLED", "CANCELLED", "CANCELED",
                "REJECTED", "DEACTIVATED", "PARTIALLYFILLEDCANCELED",
            )
        return not partial_tp_order_display_active(session)
    if kind == "re_hedge_real" or action == "re_hedge_50":
        return not rehedge_order_display_active(session)
    if "close_rest" in kind or action == "hedge_close_rest":
        return not close_rest_order_display_active(session)
    return False


def initial_long_tp_drawing_retired(
    session: dict[str, Any], *, profile: Any | None = None
) -> bool:
    """Authoritative cancellation or confirmed dynamic replacement — not armed flag alone."""
    if profile is None:
        from hlm.core.direction.profile import LONG_PRIMARY_PROFILE

        profile = LONG_PRIMARY_PROFILE
    tp = dict((session.get("exit_legs") or {}).get(profile.initial_tp_exit_leg_key) or {})
    if leg_is_exchange_confirmed(tp) and str(tp.get("exit_phase_owner") or "") == "dynamic":
        return True
    status = str(tp.get("confirmation_status") or tp.get("sync_status") or "").lower()
    if status in ("cancelled", "canceled", "exchange_cancelled", "obsolete_cancelled"):
        return True
    for row in (session.get("order_map") or {}).values():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != profile.initial_tp_hedge_action:
            continue
        row_st = str(row.get("confirmation_status") or row.get("order_status") or "").lower()
        if row_st in ("cancelled", "canceled", "deactivated"):
            return True
    return False


def strip_terminal_hedge_action_overlays(
    overlays: list[dict[str, Any]],
    *,
    hedge_action: str,
    hedge_setup_id: str,
    keep_kinds: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Remove REAL/SIM execution-order hlines after terminal lifecycle; preserve position references."""
    action = str(hedge_action or "").strip()
    if not action:
        return overlays
    sid = str(hedge_setup_id or "").replace("-live", "")
    keep = keep_kinds or frozenset()
    out: list[dict[str, Any]] = []
    for o in overlays:
        if not isinstance(o, dict):
            out.append(o)
            continue
        if overlay_is_confirmed_position_reference(o):
            out.append(o)
            continue
        meta = o.get("metadata") or {}
        kind = str(meta.get("hlm_exit_kind") or "")
        if kind in keep:
            out.append(o)
            continue
        if kind in ("combined_be", "long_tp", "short_sl"):
            out.append(o)
            continue
        if str(meta.get("hedge_action") or "") == action:
            continue
        if kind and action == "hedge_close_25" and "partial" in kind:
            continue
        if kind and action == "hedge_open_50" and kind == "hedge_open_real":
            continue
        if kind and action == "re_hedge_50" and kind == "re_hedge_real":
            continue
        if kind and action == "hedge_close_rest" and "close_rest" in kind:
            continue
        oid = str(o.get("id") or "")
        if sid and oid.startswith(f"hlm-exit:{sid}:"):
            tail = oid.split(":", 2)[-1]
            if action == "hedge_close_25" and "partial" in tail:
                continue
            if action == "hedge_open_50" and tail == "hedge_open_real":
                continue
            if action == "re_hedge_50" and tail == "re_hedge_real":
                continue
            if action == "hedge_close_rest" and "close_rest" in tail:
                continue
        out.append(o)
    return out