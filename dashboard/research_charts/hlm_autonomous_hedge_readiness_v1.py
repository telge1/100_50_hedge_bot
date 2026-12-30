"""Observe-only hedge readiness after confirmed long exposure (P1HF-B, no submits)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_entry_preparation_v1 import hedge_auto_placement_allowed, is_entry_only_preview
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot, qty_step
from .hlm_live_qty_state_v1 import resolve_action_qty


def compute_hedge_readiness_observe(
    *,
    preview: dict[str, Any] | None,
    long_qty: Decimal,
    symbol: str,
    primary_side: str = "long",
) -> dict[str, Any]:
    """Diagnostic only — would hedge execution be allowed and at what size?"""
    sym = symbol.upper()
    is_short = primary_side == "short"
    primary_qty = long_qty
    actual_long_qty = Decimal("0") if is_short else primary_qty
    actual_short_qty = primary_qty if is_short else Decimal("0")
    from .hlm_hedge_execution_gate_v1 import hedge_execution_status

    out: dict[str, Any] = {
        "observe_only": True,
        "symbol": sym,
        ("confirmed_short_qty" if is_short else "confirmed_long_qty"): format(primary_qty, "f"),
        "hedge_execution_would_run": False,
        "hedge_auto_placement_allowed": False,
        "hedge_execution_gate": hedge_execution_status(),
        "entry_only": True,
        "action_lines_count": 0,
        "target_hedge_open_50_qty": None,
        "qty_rule": None,
        "instrument": {},
        "prepared_stop_market": None,
        "blockers": [],
        "p1hfg_plan": None,
    }
    if not preview:
        out["blockers"].append("missing_preview")
        return out
    out["entry_only"] = is_entry_only_preview(preview)
    lines = preview.get("action_lines") or []
    out["action_lines_count"] = len(lines)
    auto_ok = hedge_auto_placement_allowed(preview)
    out["hedge_auto_placement_allowed"] = auto_ok
    if out["entry_only"]:
        out["blockers"].append("entry_only_no_hedge")
        return out
    if not auto_ok:
        out["blockers"].append("hedge_not_configured")
        return out
    if primary_qty <= 0:
        out["blockers"].append("no_confirmed_short" if is_short else "no_confirmed_long")
        return out
    planned = Decimal(str((preview.get("strategy") or {}).get("planned_long_qty") or "0"))
    snap = LiveExchangeSnapshot(
        symbol=sym,
        data_source="AUTONOMOUS_OBSERVE",
        variant="A",
        long_qty=actual_long_qty,
        short_qty=actual_short_qty,
        long_avg=None,
        short_avg=None,
        planned_q0=planned,
        open_orders=[],
        adopt_existing_long=False,
    )
    qty_res = resolve_action_qty(
        hedge_action="hedge_open_50",
        trigger_direction="up" if is_short else "down",
        snap=snap,
        primary_side=primary_side,
    )
    step = qty_step(sym)
    out["instrument"] = {"qty_step": format(step, "f") if step else None}
    out["target_hedge_open_50_qty"] = format(qty_res.qty, "f") if qty_res.ok else None
    out["qty_rule"] = qty_res.rule
    if not qty_res.ok:
        out["blockers"].append(qty_res.error or "qty_resolution_failed")
        return out
    hedge_line = None
    for row in lines:
        if str(row.get("hedge_action") or "") == "hedge_open_50":
            hedge_line = row
            break
    if hedge_line:
        out["prepared_stop_market"] = {
            "kind": "conditional_buy_stop_market" if is_short else "conditional_sell_stop_market",
            "live_line_ref": hedge_line.get("live_line_ref"),
            "observe_only": True,
            "would_use_existing_prepare_api": True,
        }
    gate = out["hedge_execution_gate"]
    gate_open = bool(isinstance(gate, dict) and gate.get("hedge_execution_writes_allowed"))
    if not gate_open:
        out["blockers"].append("hedge_execution_gate_off")
    from .hlm_hedge_execution_v1 import plan_p1hfg_hedge_open

    out["p1hfg_plan"] = plan_p1hfg_hedge_open(preview=preview, long_qty=actual_long_qty, short_qty=actual_short_qty)
    out["hedge_execution_would_run"] = not out["blockers"] and auto_ok and qty_res.ok and gate_open
    return out