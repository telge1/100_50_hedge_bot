"""Approved E-phase exit decisions (DL-006 / DL-007 / DL-008) — prepare-only."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from .hlm_emergency_v1 import HlmEmergencyMode
from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden
from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
from .hlm_expected_exit_pnl_v1 import expected_net_pnl_at_exits
from .hlm_instrument_precision_v1 import get_instrument_meta, round_trade_price, tick_size_decimal
from .hlm_order_ownership_v1 import setup_order_link_id
from .hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, RE_HEDGE_50
from .hlm_setup_ledger_v1 import HlmAccountingState
from hlm.core.direction.profile import DirectionProfile, LONG_PRIMARY_PROFILE

_PARTIAL_HEDGE_ACTIONS = frozenset({HEDGE_CLOSE_25, HEDGE_OPEN_50, RE_HEDGE_50})

_ZERO = Decimal("0")


def dl007_be_tick_exit_prices(
    symbol: str,
    be_math: Decimal,
    status_stub: dict[str, Any],
) -> dict[str, Any]:
    """DL-007 — Long TP and Short SL share the same tradeable combined-BE center price."""
    from .hlm_exit_orders_v1 import tradeable_shared_be_price

    sym = symbol.upper()
    center = tradeable_shared_be_price(sym, be_math, status_stub)
    tick = tick_size_decimal(sym)
    if center is None:
        return {"ok": False, "decision_id": "DL-007", "error": "be_not_tradeable"}
    if tick is None or tick <= 0:
        return {"ok": False, "decision_id": "DL-007", "error": "missing_tick_size"}
    try:
        long_tp = round_trade_price(sym, center)
        short_sl = round_trade_price(sym, center)
    except ValueError as exc:
        return {"ok": False, "decision_id": "DL-007", "error": str(exc)}
    return {
        "ok": True,
        "decision_id": "DL-007",
        "center_be_tradeable": format(center, "f"),
        "mathematical_be": format(be_math, "f"),
        "tick_size": format(tick, "f"),
        "long_tp_price": format(long_tp, "f"),
        "short_sl_price": format(short_sl, "f"),
    }


def dl007_profile_exit_level_prices(
    dl007: dict[str, Any],
    profile: DirectionProfile,
) -> dict[str, str]:
    """Map shared DL-007 center onto profile dynamic exit-level price keys."""
    if not dl007.get("ok"):
        return {}
    center_tp = str(dl007["long_tp_price"])
    center_sl = str(dl007["short_sl_price"])
    tp_leg = profile.dynamic_primary_tp_exit_leg_key
    sl_leg = profile.dynamic_hedge_sl_exit_leg_key
    return {
        profile.dynamic_exit_price_key_for_leg(tp_leg): center_tp,
        profile.dynamic_exit_price_key_for_leg(sl_leg): center_sl,
    }


def _mark_breached_combined_be(mark: Decimal, be: Decimal) -> bool:
    return mark >= be


def plan_dl006_profitable_full_close(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState,
    combined_be_price: Decimal,
    mark_price: Decimal | None,
) -> dict[str, Any]:
    """DL-006 — BE already crossed and expected net after close fees >= 0 → both reduce-only market (prepare)."""
    assert_exit_exchange_writes_forbidden()
    sym = symbol.upper()
    base: dict[str, Any] = {
        "decision_id": "DL-006",
        "prepare_only": True,
        "order_execution_disabled": True,
        "status": "NOT_ARMED",
    }
    if str(accounting.accounting_status) != "ok":
        base["reason"] = "missing_or_invalid_accounting"
        base["status"] = "BLOCKED"
        return base
    if mark_price is None or mark_price <= 0:
        base["reason"] = "no_mark_price"
        return base
    if not _mark_breached_combined_be(mark_price, combined_be_price):
        base["reason"] = "combined_be_not_breached"
        return base
    q_l = accounting.long_qty
    q_s = accounting.short_qty
    p_l = accounting.long_avg
    p_s = accounting.short_avg
    _, _, _, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=mark_price,
        short_exit=mark_price if q_s > 0 else None,
        r_gross=accounting.realized_gross_pnl,
        f_paid=accounting.fees_paid,
        funding_net=accounting.funding_net,
    )
    base["expected_net_at_mark"] = format(net, "f")
    if net < _ZERO:
        base["reason"] = "expected_net_negative_after_fees"
        return base
    plans: list[dict[str, Any]] = []
    if q_l > 0:
        plans.append(
            {
                "leg": "long_close",
                "side": "Sell",
                "positionIdx": 1,
                "orderType": "Market",
                "reduceOnly": True,
                "qty": format(q_l, "f"),
                "order_link_id": setup_order_link_id(setup_id, "dl006-long-close"),
            }
        )
    if q_s > 0:
        plans.append(
            {
                "leg": "short_close",
                "side": "Buy",
                "positionIdx": 2,
                "orderType": "Market",
                "reduceOnly": True,
                "qty": format(q_s, "f"),
                "order_link_id": setup_order_link_id(setup_id, "dl006-short-close"),
            }
        )
    base["status"] = "ARMED"
    base["action"] = "full_market_close_both"
    base["close_plans"] = plans
    base["exchange_verification"] = "EXCHANGE_VERIFICATION_PENDING"
    return base


def plan_dl007_remainder_close(
    *,
    symbol: str,
    setup_id: str,
    closed_leg: Literal["long_tp", "short_sl", "short_tp"],
    remaining_leg: Literal["long", "short"],
    remaining_qty: Decimal,
    last_fill_action: str,
    ws_confirmed_final: bool,
    prior_close_order_id: str | None = None,
) -> dict[str, Any]:
    """DL-007 — After confirmed final exit on one side, reduce-only market for remainder (not partial hedge)."""
    assert_exit_exchange_writes_forbidden()
    out: dict[str, Any] = {
        "decision_id": "DL-007",
        "prepare_only": True,
        "order_execution_disabled": True,
        "status": "NOT_ARMED",
    }
    if last_fill_action in _PARTIAL_HEDGE_ACTIONS:
        out["reason"] = "partial_hedge_close_not_final"
        return out
    if not ws_confirmed_final:
        out["reason"] = "final_exit_not_ws_confirmed"
        return out
    if remaining_qty <= 0:
        out["reason"] = "no_remaining_position"
        return out
    if prior_close_order_id:
        out["reason"] = "duplicate_close_blocked"
        out["status"] = "BLOCKED"
        return out
    side = "Sell" if remaining_leg == "long" else "Buy"
    idx = 1 if remaining_leg == "long" else 2
    tag = "remainder-long" if remaining_leg == "long" else "remainder-short"
    out["status"] = "ARMED"
    out["triggered_by_leg"] = closed_leg
    out["close_plan"] = {
        "leg": f"{remaining_leg}_remainder",
        "side": side,
        "positionIdx": idx,
        "orderType": "Market",
        "reduceOnly": True,
        "qty": format(remaining_qty, "f"),
        "order_link_id": setup_order_link_id(setup_id, tag),
    }
    out["exchange_verification"] = "EXCHANGE_VERIFICATION_PENDING"
    return out


def plan_dl008_cancel_replace_recovery(
    *,
    symbol: str,
    setup_id: str,
    leg: Literal["long_tp", "short_sl"],
    prior_protection: dict[str, Any] | None,
    cancel_succeeded: bool | None,
    replace_rejected: bool,
    replace_ok: bool,
    exchange_status_unknown: bool,
    long_qty: Decimal,
    short_qty: Decimal,
) -> dict[str, Any]:
    """DL-008 — failed C&R: reconcile, restore prior protection prepare, else critical (no auto emergency)."""
    assert_exit_exchange_writes_forbidden()
    sym = symbol.upper()
    out: dict[str, Any] = {
        "decision_id": "DL-008",
        "prepare_only": True,
        "leg": leg,
        "symbol": sym,
        "setup_id": setup_id,
        "phase": "reconcile",
        "auto_emergency_execute": False,
        "emergency_user_release_required": True,
    }
    steps = ["reconcile_positions_and_open_orders"]

    if exchange_status_unknown or cancel_succeeded is None:
        out["status"] = "CRITICAL_SAFETY"
        out["safety_mode"] = HlmEmergencyMode.FAILED_UNKNOWN.value
        out["phase"] = "critical_unknown_exchange_status"
        out["steps"] = steps + ["halt_new_replace", "require_manual_emergency_review"]
        return out

    if not cancel_succeeded:
        out["status"] = "CRITICAL_SAFETY"
        out["phase"] = "cancel_not_confirmed"
        out["steps"] = steps + ["require_manual_emergency_review"]
        return out

    steps.append("cancel_confirmed")

    if replace_ok and not replace_rejected:
        out["status"] = "RECOVERED"
        out["phase"] = "replace_ok"
        out["steps"] = steps
        return out

    if replace_rejected or not replace_ok:
        steps.append("replace_rejected_attempt_restore")
        prior_price = prior_protection.get("confirmed_price") if prior_protection else None
        if prior_price and leg == "long_tp" and long_qty > 0:
            restore = build_e1_full_long_tp_trading_stop(
                symbol=sym, setup_id=setup_id, take_profit=Decimal(str(prior_price))
            )
            if restore.get("ok"):
                out["status"] = "RESTORE_PREPARED"
                out["phase"] = "restore_prior_protection"
                out["restore_plan"] = restore
                out["steps"] = steps + ["verify_ws_after_restore_prepare"]
                return out
        if prior_price and leg == "short_sl" and short_qty > 0:
            restore = build_e2_full_short_sl_trading_stop(
                symbol=sym,
                setup_id=setup_id,
                short_qty=short_qty,
                stop_loss=Decimal(str(prior_price)),
            )
            if restore.get("ok"):
                out["status"] = "RESTORE_PREPARED"
                out["phase"] = "restore_prior_protection"
                out["restore_plan"] = restore
                out["steps"] = steps + ["verify_ws_after_restore_prepare"]
                return out

    out["status"] = "CRITICAL_SAFETY"
    out["phase"] = "restore_impossible"
    out["steps"] = steps + ["emergency_attention_required", "no_automatic_emergency_orders"]
    return out


def be_between_ticks(symbol: str, be_math: Decimal) -> dict[str, Any]:
    """Helper: mathematical BE between two adjacent ticks (for tests / UI hints)."""
    meta = get_instrument_meta(symbol, allow_fetch=False)
    if not meta:
        return {"ok": False, "error": "no_meta"}
    tick = Decimal(str(meta["tick_size"]))
    low = (be_math // tick) * tick
    high = low + tick
    on_tick = be_math == round_trade_price(symbol, be_math)
    return {
        "ok": True,
        "tick_size": format(tick, "f"),
        "lower_tick": format(low, "f"),
        "upper_tick": format(high, "f"),
        "on_tick_boundary": on_tick,
        "between_ticks": low < be_math < high and not on_tick,
    }