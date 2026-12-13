"""State-dependent quantities for LIVE order preparation (canonical Q0 rules)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from .hlm_live_v1_policy_v1 import v1_user_policy_enabled
from .hlm_hedge_targets_v1 import (
    initial_hedge_qty,
    partial_close_25_qty,
    re_hedge_target_qty,
    round_qty,
)
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot, qty_step


@dataclass
class QtyResolution:
    ok: bool
    qty: Decimal
    rule: str
    error: str | None = None
    blockers: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "qty": format(self.qty, "f"),
            "rule": self.rule,
            "error": self.error,
            "blockers": list(self.blockers or []),
        }


def _effective_q0(snap: LiveExchangeSnapshot) -> Decimal:
    """P1C: adopted / Variant-B exchange long overrides SIM planned Q0 for hedge sizing."""
    if snap.adopt_existing_long and snap.long_qty > 0:
        return snap.long_qty
    return snap.planned_q0


def resolve_action_qty(
    *,
    hedge_action: str,
    trigger_direction: str,
    snap: LiveExchangeSnapshot,
    primary_side: str | None = None,
) -> QtyResolution:
    step = qty_step(snap.symbol)
    q0 = snap.planned_q0
    q0_eff = _effective_q0(snap)
    short = snap.effective_short_qty
    long = snap.long_qty

    side = str(primary_side or "long").strip().lower()
    if hedge_action == "main_long_open":
        from hlm.strategy.entry import EntryQtyResolveInput, resolve_main_long_open_qty

        res = resolve_main_long_open_qty(
            EntryQtyResolveInput(
                planned_q0=q0,
                long_qty=long,
                short_qty=short,
                variant=str(snap.variant or ""),
                adopt_existing_long=bool(snap.adopt_existing_long),
                qty_step=step,
            )
        )
        return QtyResolution(
            bool(res.get("ok")),
            res.get("qty") or Decimal("0"),
            str(res.get("rule") or ""),
            error=res.get("error"),
        )

    if hedge_action == "main_short_open":
        from hlm.strategy.entry import EntryQtyResolveInput, resolve_main_short_open_qty

        res = resolve_main_short_open_qty(
            EntryQtyResolveInput(
                planned_q0=q0,
                long_qty=long,
                short_qty=short,
                variant=str(snap.variant or ""),
                adopt_existing_long=bool(snap.adopt_existing_long),
                qty_step=step,
                primary_side=side,
            )
        )
        return QtyResolution(
            bool(res.get("ok")),
            res.get("qty") or Decimal("0"),
            str(res.get("rule") or ""),
            error=res.get("error"),
        )

    if q0 <= 0:
        return QtyResolution(False, Decimal("0"), "missing_q0", error="planned_q0_required")

    if hedge_action == "hedge_open_50":
        from .hlm_hedge_lifecycle_v1 import net_initial_hedge_open_qty

        plan = net_initial_hedge_open_qty(
            long_qty=long,
            short_qty=short,
            snap=snap,
            order_map={},
            step=step,
            primary_side=side,
        )
        if not plan.get("ok"):
            return QtyResolution(
                False,
                Decimal("0"),
                "hedge_open",
                error=str(plan.get("error") or "hedge_open_blocked"),
                blockers=list(plan.get("blockers") or []),
            )
        need = plan["qty"]
        primary_qty = short if side == "short" else long
        cap = initial_hedge_qty(primary_qty, step=step)
        if need > cap:
            return QtyResolution(False, need, "hedge_open", error="exceeds_max_hedge", blockers=["MAX_HEDGE_50"])
        rule = str(plan.get("rule") or "0.5*confirmed_primary-net")
        return QtyResolution(True, need, rule)

    hedge_leg = long if side == "short" else short
    primary_confirmed = short if side == "short" else long

    if hedge_action == "re_hedge_50":
        if side == "short":
            if short <= 0:
                return QtyResolution(False, Decimal("0"), "re_hedge", error="no_confirmed_short_primary")
        else:
            if long <= 0:
                return QtyResolution(False, Decimal("0"), "re_hedge", error="no_long")
        need = re_hedge_target_qty(q0, hedge_leg, step=step)
        if need <= 0:
            return QtyResolution(
                False,
                Decimal("0"),
                "re_hedge",
                error="hedge_at_or_above_target_50",
                blockers=["NO_ADDITIONAL_NORMAL_HEDGE"],
            )
        rule = "max(0,0.5*q0-long)" if side == "short" else "max(0,0.5*q0-short)"
        return QtyResolution(True, need, rule)

    if hedge_action == "hedge_close_25":
        need = partial_close_25_qty(q0, step=step)
        half = initial_hedge_qty(q0, step=step)
        reuse_after_fill = bool(snap.hedge_close_25_fill_confirmed)
        reuse_dir = DIRECTION_UP if side == "short" else DIRECTION_DOWN
        if reuse_after_fill:
            if hedge_leg <= 0:
                return QtyResolution(False, Decimal("0"), "close_25", error="no_remaining_hedge_leg")
            if trigger_direction != reuse_dir:
                return QtyResolution(
                    False,
                    Decimal("0"),
                    "close_25",
                    error="partial_tp_reuse_requires_mirrored_trigger",
                )
            capped = need if need > 0 else hedge_leg
            qty = round_qty(min(capped, hedge_leg), step=step)
            if qty <= 0:
                return QtyResolution(False, Decimal("0"), "close_25", error="below_qty_step")
            if qty > hedge_leg:
                return QtyResolution(False, qty, "close_25", error="insufficient_hedge_leg")
            return QtyResolution(True, qty, "min(0.25*q0,remaining_hedge)", blockers=["F0F"])
        if primary_confirmed <= 0:
            return QtyResolution(False, need, "close_25", error="no_confirmed_primary")
        if hedge_leg < half:
            return QtyResolution(False, need, "close_25", error="close_25_requires_full_50_hedge")
        if hedge_leg < need:
            return QtyResolution(False, need, "close_25", error="insufficient_hedge_leg")
        first_dir = DIRECTION_UP if side == "short" else DIRECTION_DOWN
        if trigger_direction != first_dir:
            return QtyResolution(False, need, "close_25", error="partial_tp_requires_strategy_trigger")
        return QtyResolution(True, need, "0.25*q0", blockers=["F0F"])

    if hedge_action == "hedge_close_rest":
        if not v1_user_policy_enabled():
            return QtyResolution(
                False,
                Decimal("0"),
                "close_rest",
                error="KI-003_blocked",
                blockers=["KI-003"],
            )
        half = initial_hedge_qty(q0, step=step)
        if hedge_leg <= 0:
            return QtyResolution(False, Decimal("0"), "close_rest", error="no_hedge_leg")
        if hedge_leg >= half:
            return QtyResolution(False, Decimal("0"), "close_rest", error="first_close_25_required")
        if not snap.hedge_close_25_fill_confirmed:
            return QtyResolution(False, Decimal("0"), "close_rest", error="first_close_25_required")
        rest_dir = DIRECTION_DOWN if side == "short" else DIRECTION_UP
        if trigger_direction != rest_dir:
            return QtyResolution(False, Decimal("0"), "close_rest", error="close_rest_requires_mirrored_trigger")
        return QtyResolution(True, round_qty(hedge_leg, step=step), "remaining_hedge_leg", blockers=["F0F"])

    if hedge_action == "combined_tp":
        if long <= 0:
            return QtyResolution(False, Decimal("0"), "combined_tp", error="no_long")
        return QtyResolution(True, round_qty(long, step=step), "long_qty")

    if hedge_action == "emergency_exit":
        gap = long - short
        if gap <= 0:
            return QtyResolution(False, Decimal("0"), "emergency", error="no_gap", blockers=["G-phase"])
        return QtyResolution(True, round_qty(gap, step=step), "long-short", blockers=["G-phase"])

    return QtyResolution(False, Decimal("0"), "unknown", error=f"unsupported_action:{hedge_action}")