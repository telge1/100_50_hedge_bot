"""Pure Re-Hedge (F4) and dynamic opening quantity math — I/O-free."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.strategy.hedge.calculator import initial_hedge_qty, round_qty

from .models import InitialRehedgeQtyInput, RequiredRehedgeQtyInput, RehedgeTargetInput

_Q = Decimal


def _to_decimal(x: Decimal | str | float | int) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def re_hedge_target_qty(
    original_long_qty: Decimal,
    current_short_qty: Decimal,
    *,
    step: Decimal | None = None,
) -> Decimal:
    """F4 — max(0, 0.5*primary_Q0 - hedge_leg_qty) for either primary bias."""
    target = _Q("0.5") * _to_decimal(original_long_qty) - _to_decimal(current_short_qty)
    if target <= 0:
        return Decimal("0")
    return round_qty(target, step=step)


def compute_re_hedge_target_qty(inp: RehedgeTargetInput) -> Decimal:
    return re_hedge_target_qty(
        inp.original_long_qty,
        inp.current_short_qty,
        step=inp.qty_step,
    )


def compute_initial_rehedge_qty(inp: InitialRehedgeQtyInput) -> dict[str, Any]:
    """max(0, 0.5*primary - (hedge_leg - pending_partial_tp)), rounded — same contract as legacy live module."""
    step = inp.qty_step
    side = str(inp.primary_side or "long").strip().lower()
    pending_tp = _to_decimal(inp.pending_partial_tp)
    long_qty = _to_decimal(inp.long_qty)
    short_qty = _to_decimal(inp.short_qty)

    if side == "short":
        if short_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_short_primary", "rule": "initial_rehedge"}
        target = initial_hedge_qty(short_qty, step=step)
        projected_hedge = long_qty - pending_tp
        if projected_hedge < 0:
            projected_hedge = Decimal("0")
        need = target - projected_hedge
        rule = "max(0,0.5*short-(long-pending_partial_tp))"
        projected_label = "projected_long"
    else:
        if long_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_long", "rule": "initial_rehedge"}
        target = initial_hedge_qty(long_qty, step=step)
        projected_hedge = short_qty - pending_tp
        if projected_hedge < 0:
            projected_hedge = Decimal("0")
        need = target - projected_hedge
        rule = "max(0,0.5*long-(short-pending_partial_tp))"
        projected_label = "projected_short"

    if need <= 0:
        return {
            "ok": False,
            "qty": Decimal("0"),
            "error": "rehedge_target_satisfied",
            "target": target,
            projected_label: projected_hedge,
            "rule": rule,
        }
    qty = round_qty(need, step=step)
    if qty <= 0:
        return {"ok": False, "qty": Decimal("0"), "error": "below_qty_step", "target": target}
    out: dict[str, Any] = {
        "ok": True,
        "qty": qty,
        "target": target,
        "pending_partial_tp": pending_tp,
        "rule": rule,
    }
    out[projected_label] = projected_hedge
    return out


def compute_required_rehedge_qty(inp: RequiredRehedgeQtyInput) -> dict[str, Any]:
    """max(0, 0.5*primary - hedge_leg - pending_other_open), rounded — qty-amend path."""
    step = inp.qty_step
    side = str(inp.primary_side or "long").strip().lower()
    pending_other = _to_decimal(inp.pending_other_open)
    long_qty = _to_decimal(inp.long_qty)
    short_qty = _to_decimal(inp.short_qty)

    if side == "short":
        if short_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_short_primary"}
        target = initial_hedge_qty(short_qty, step=step)
        covered = long_qty + pending_other
        rule = "max(0,0.5*short-long-pending_open_excl_self)"
    else:
        if long_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_long"}
        target = initial_hedge_qty(long_qty, step=step)
        covered = short_qty + pending_other
        rule = "max(0,0.5*long-short-pending_open_excl_self)"

    need = target - covered
    if need <= 0:
        return {
            "ok": False,
            "qty": Decimal("0"),
            "error": "rehedge_target_satisfied",
            "target": target,
            "covered": covered,
        }
    qty = round_qty(need, step=step)
    if qty <= 0:
        return {"ok": False, "qty": Decimal("0"), "error": "below_qty_step"}
    return {
        "ok": True,
        "qty": qty,
        "target": target,
        "covered": covered,
        "pending_other_open": pending_other,
        "rule": rule,
    }