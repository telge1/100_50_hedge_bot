"""P1HFG trade-coordinator shadow attach and legacy action inference."""

from __future__ import annotations

from typing import Any

from .coordinator_evaluate import (
    ACTION_CLOSE_REST_CANCEL,
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_CLOSE_REST,
    ACTION_HEDGE_OPEN_50,
    ACTION_OPENING_HEDGE_CANCEL,
    ACTION_REHEDGE_QTY_AMEND,
    ACTION_RE_HEDGE_50,
    ACTION_WAIT,
    _dec,
    trade_coordinator_shadow_enabled,
)
from .coordinator_runtime_ports import coordinator_runtime_ports


def infer_legacy_primary_action_from_p1hfg_out(out: dict[str, Any]) -> str:
    if not out:
        return ACTION_WAIT
    hc = out.get("hedge_cancel") or {}
    if hc.get("pending_count") and out.get("reason") == "no_confirmed_long":
        if not hc.get("blocked"):
            return ACTION_OPENING_HEDGE_CANCEL
    if int((hc or {}).get("actual_exchange_writes") or 0) > 0:
        return ACTION_OPENING_HEDGE_CANCEL
    if out.get("hedge_events"):
        return ACTION_HEDGE_OPEN_50
    for ev in out.get("tp_events") or []:
        if isinstance(ev, dict) and (ev.get("rehedge_state") or "rehedge" in str(ev.get("reason") or "").lower()):
            return ACTION_RE_HEDGE_50
    if out.get("tp_events"):
        return ACTION_HEDGE_CLOSE_25
    cr = out.get("close_rest") or {}
    if cr and not cr.get("skipped") and int(cr.get("actual_exchange_writes") or 0) > 0:
        return ACTION_HEDGE_CLOSE_REST
    rc = out.get("rehedge_coordination") or {}
    if int(rc.get("actual_exchange_writes") or 0) > 0:
        if rc.get("close_rest_cancel"):
            return ACTION_CLOSE_REST_CANCEL
        if rc.get("rehedge_qty_amend"):
            return ACTION_REHEDGE_QTY_AMEND
        return ACTION_RE_HEDGE_50
    if out.get("reason") == "no_confirmed_long":
        return ACTION_OPENING_HEDGE_CANCEL
    return ACTION_WAIT


def compare_coordinator_shadow(
    *,
    coordinator: dict[str, Any],
    legacy_primary_action: str,
) -> dict[str, Any]:
    primary = coordinator.get("primary_next_action") or ACTION_WAIT
    allowed = {row.get("action") for row in coordinator.get("allowed_actions") or []}
    mismatch = False
    reasons: list[str] = []
    if legacy_primary_action == ACTION_WAIT and primary == ACTION_WAIT:
        aligned = True
    elif legacy_primary_action == primary:
        aligned = True
    elif legacy_primary_action in allowed:
        aligned = True
        reasons.append("legacy_allowed_but_not_primary")
    else:
        aligned = False
        mismatch = True
        reasons.append(f"legacy={legacy_primary_action}_coordinator_primary={primary}")
    return {
        "aligned": aligned,
        "mismatch": mismatch,
        "legacy_primary_action": legacy_primary_action,
        "coordinator_primary_action": primary,
        "coordinator_allowed": sorted(allowed),
        "reasons": reasons,
    }


def run_trade_coordinator_shadow_for_p1hfg(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: Any | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    legacy_out: dict[str, Any],
    evaluate_trade_coordinator: Any,
) -> dict[str, Any] | None:
    if not trade_coordinator_shadow_enabled():
        return None
    long_q = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    short_q = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=long_q,
        accounting_short=short_q,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path="process_p1hfg_tick",
    )
    legacy_action = infer_legacy_primary_action_from_p1hfg_out(legacy_out)
    comparison = compare_coordinator_shadow(coordinator=coord, legacy_primary_action=legacy_action)
    payload = {**coord, "shadow_comparison": comparison, "legacy_out_reason": legacy_out.get("reason")}
    trace_hook = coordinator_runtime_ports().trace_trade_coordinator_shadow
    if trace_hook is not None:
        try:
            trace_hook(
                symbol=symbol,
                live_setup_id=live_setup_id,
                payload=payload,
            )
        except Exception:
            pass
    legacy_out["trade_coordinator_shadow"] = payload
    return payload