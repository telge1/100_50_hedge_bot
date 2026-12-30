"""E4 — dynamic Combined BE exit synchronization (prepare only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_emergency_v1 import plan_emergency_hedge
from .hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from .hlm_exit_decisions_v1 import (
    dl007_be_tick_exit_prices,
    dl007_profile_exit_level_prices,
    plan_dl006_profitable_full_close,
)
from hlm.core.direction.profile import DirectionProfile, LONG_PRIMARY_PROFILE

from .hlm_exit_trading_stop_v1 import (
    build_dynamic_hedge_sl_trading_stop,
    build_dynamic_primary_tp_trading_stop,
    build_e2_full_short_sl_trading_stop,
    build_full_primary_tp_trading_stop,
)
from .hlm_position_model_v1 import HlmPositionSnapshot
from .hlm_setup_ledger_v1 import HlmAccountingState


def _dec(x: Any) -> Decimal:
    return Decimal(str(x or "0"))


def _prepare_dynamic_exit_leg(
    *,
    leg: str,
    default: Decimal,
    sym: str,
    setup_id: str,
    long_q: Decimal,
    short_q: Decimal,
    profile: DirectionProfile,
    exit_levels: dict[str, Any] | None,
    legs_store: dict[str, Any],
    manual_drag_leg: str | None,
    manual_drag_price: Decimal | None,
) -> dict[str, Any]:
    price_key = profile.dynamic_exit_price_key_for_leg(leg)

    def _target() -> Decimal:
        if manual_drag_leg == leg and manual_drag_price is not None:
            return manual_drag_price
        ex = (exit_levels or {}).get(price_key)
        if ex is not None and str(ex) != "":
            return Decimal(str(ex))
        return default

    tp_price = _target()
    prev = legs_store.get(leg) or {}
    oid = prev.get("order_id")
    if oid and prev.get("confirmed_price") == format(tp_price, "f"):
        if leg == profile.dynamic_primary_tp_exit_leg_key:
            return build_dynamic_primary_tp_trading_stop(
                symbol=sym, setup_id=setup_id, take_profit=tp_price, profile=profile
            )
        return build_dynamic_hedge_sl_trading_stop(
            symbol=sym,
            setup_id=setup_id,
            stop_loss=tp_price,
            profile=profile,
            long_qty=long_q,
            short_qty=short_q,
        )
    if oid:
        ctx = CancelReplaceContext(
            leg=leg,  # type: ignore[arg-type]
            symbol=sym,
            setup_id=setup_id,
            target_price=tp_price,
            long_qty=long_q,
            short_qty=short_q,
            existing_order_id=str(oid),
            order_link_id=prev.get("order_link_id"),
            order_status=prev.get("sync_status"),
            ws_confirmed=bool(prev.get("ws_confirmed")) if leg != "short_sl" else False,
        )
        return run_cancel_replace_prepare(ctx)
    if leg == profile.dynamic_primary_tp_exit_leg_key:
        return build_dynamic_primary_tp_trading_stop(
            symbol=sym, setup_id=setup_id, take_profit=tp_price, profile=profile
        )
    return build_dynamic_hedge_sl_trading_stop(
        symbol=sym,
        setup_id=setup_id,
        stop_loss=tp_price,
        profile=profile,
        long_qty=long_q,
        short_qty=short_q,
    )


def plan_dynamic_be_exit_sync(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState | None,
    position_snapshot: HlmPositionSnapshot | None,
    calculated_at: str,
    exit_levels: dict[str, Any] | None,
    existing_legs: dict[str, Any] | None,
    manual_drag_leg: str | None = None,
    manual_drag_price: Decimal | None = None,
    profile: DirectionProfile | None = None,
) -> dict[str, Any]:
    """Worker/dashboard unified E4 prepare — no exchange submit."""
    prof = profile or LONG_PRIMARY_PROFILE
    sym = symbol.upper()
    out: dict[str, Any] = {
        "symbol": sym,
        "setup_id": setup_id,
        "order_execution_disabled": True,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }
    if accounting is None:
        out["status"] = "BLOCKED"
        out["reason"] = "missing_ledger"
        return out

    long_q = accounting.long_qty
    short_q = accounting.short_qty
    emergency = plan_emergency_hedge(
        symbol=sym,
        hedge_setup_id=setup_id,
        long_qty=long_q,
        short_qty=short_q,
    )
    if emergency.lock_active:
        out["status"] = "BLOCKED"
        out["reason"] = "emergency_lock_100_100"
        out["emergency"] = emergency.to_dict()
        return out

    be = compute_combined_be(accounting, position_snapshot, calculated_at=calculated_at)
    out["combined_be"] = be.to_dict()
    if be.calculation_status != "ok" or be.price is None:
        out["status"] = "BLOCKED"
        out["reason"] = f"be_{be.calculation_status}"
        return out

    status_stub = {"symbol": sym, "hedge_setup_id": setup_id, "accounting": accounting.to_dict(), "exit_levels": exit_levels or {}}
    dl007 = dl007_be_tick_exit_prices(sym, be.price, status_stub)
    if not dl007.get("ok"):
        out["status"] = "BLOCKED"
        out["reason"] = dl007.get("error") or "be_not_tradeable"
        out["dl007"] = dl007
        return out

    tradeable = Decimal(str(dl007["center_be_tradeable"]))
    mark = position_snapshot.mark_price if position_snapshot is not None else None
    dl006 = plan_dl006_profitable_full_close(
        symbol=sym,
        setup_id=setup_id,
        accounting=accounting,
        combined_be_price=tradeable,
        mark_price=mark,
    )
    out["approved_decisions"] = {"DL-006": dl006, "DL-007": dl007}
    if dl006.get("status") == "ARMED":
        out["status"] = "PREPARED_DL006_FULL_CLOSE"
        out["reason"] = "dl006_profitable_be_breached"
        out["legs"] = {}
        return out

    profile_prices = dl007_profile_exit_level_prices(dl007, prof)
    default_tp = Decimal(str(dl007["long_tp_price"]))
    default_sl = Decimal(str(dl007["short_sl_price"]))
    tp_leg = prof.dynamic_primary_tp_exit_leg_key
    sl_leg = prof.dynamic_hedge_sl_exit_leg_key
    primary_q = short_q if prof.is_short_primary() else long_q
    hedge_q = long_q if prof.is_short_primary() else short_q

    legs: dict[str, Any] = {}
    legs_store = existing_legs or {}

    if primary_q > 0:
        legs[tp_leg] = _prepare_dynamic_exit_leg(
            leg=tp_leg,
            default=default_tp,
            sym=sym,
            setup_id=setup_id,
            long_q=long_q,
            short_q=short_q,
            profile=prof,
            exit_levels=exit_levels,
            legs_store=legs_store,
            manual_drag_leg=manual_drag_leg,
            manual_drag_price=manual_drag_price,
        )

    if hedge_q > 0:
        legs[sl_leg] = _prepare_dynamic_exit_leg(
            leg=sl_leg,
            default=default_sl,
            sym=sym,
            setup_id=setup_id,
            long_q=long_q,
            short_q=short_q,
            profile=prof,
            exit_levels=exit_levels,
            legs_store=legs_store,
            manual_drag_leg=manual_drag_leg,
            manual_drag_price=manual_drag_price,
        )
    elif sl_leg == "short_sl":
        legs["short_sl"] = build_e2_full_short_sl_trading_stop(
            symbol=sym, setup_id=setup_id, short_qty=Decimal("0"), stop_loss=tradeable
        )

    out["status"] = "PREPARED"
    out["tradeable_be_price"] = format(tradeable, "f")
    out.update(profile_prices)
    if prof.is_long_primary():
        out["long_tp_price"] = profile_prices.get("long_tp_price")
        out["short_sl_price"] = profile_prices.get("short_sl_price")
    else:
        out["short_tp_price"] = profile_prices.get("short_tp_price")
        out["long_sl_price"] = profile_prices.get("long_sl_price")
        out["long_tp_price"] = None
        out["short_sl_price"] = None
    out["legs"] = legs
    return out


def _initial_primary_tp_exit_price_key(profile: DirectionProfile) -> str:
    leg = profile.initial_tp_exit_leg_key
    return "long_tp_price" if leg == "long_tp" else "short_tp_price"


def plan_initial_primary_tp_exit_sync(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState | None,
    exit_levels: dict[str, Any] | None,
    existing_legs: dict[str, Any] | None,
    manual_drag_leg: str | None = None,
    manual_drag_price: Decimal | None = None,
    profile: DirectionProfile,
) -> dict[str, Any]:
    """Pre-hedge initial Full primary TP — no Combined BE gate."""
    sym = symbol.upper()
    leg_key = profile.initial_tp_exit_leg_key
    exit_price_key = _initial_primary_tp_exit_price_key(profile)
    out: dict[str, Any] = {
        "symbol": sym,
        "setup_id": setup_id,
        "order_execution_disabled": True,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }
    if accounting is None or (accounting.short_qty if profile.is_short_primary() else accounting.long_qty) <= 0:
        out["status"] = "BLOCKED"
        out["reason"] = "no_short_position" if profile.is_short_primary() else "no_long_position"
        return out
    primary_qty = accounting.short_qty if profile.is_short_primary() else accounting.long_qty
    hedge_qty = accounting.long_qty if profile.is_short_primary() else accounting.short_qty
    if hedge_qty > 0:
        out["status"] = "BLOCKED"
        out["reason"] = "hedge_already_filled"
        return out
    raw_tp = (exit_levels or {}).get(exit_price_key)
    if raw_tp in (None, ""):
        out["status"] = "BLOCKED"
        out["reason"] = (
            "missing_initial_short_tp_price" if profile.is_short_primary() else "missing_initial_long_tp_price"
        )
        return out
    if manual_drag_leg == leg_key and manual_drag_price is not None:
        tp_price = manual_drag_price
    else:
        tp_price = Decimal(str(raw_tp))
    legs: dict[str, Any] = {}
    prev = (existing_legs or {}).get(leg_key) or {}
    oid = prev.get("order_id")
    if oid and prev.get("confirmed_price") == format(tp_price, "f"):
        legs[leg_key] = build_full_primary_tp_trading_stop(
            symbol=sym, setup_id=setup_id, take_profit=tp_price, profile=profile
        )
    elif oid:
        ctx = CancelReplaceContext(
            leg=leg_key,
            symbol=sym,
            setup_id=setup_id,
            target_price=tp_price,
            long_qty=accounting.long_qty,
            short_qty=accounting.short_qty,
            existing_order_id=str(oid),
            order_link_id=prev.get("order_link_id"),
            order_status=prev.get("sync_status"),
            ws_confirmed=bool(prev.get("ws_confirmed")),
        )
        legs[leg_key] = run_cancel_replace_prepare(ctx)
    else:
        legs[leg_key] = build_full_primary_tp_trading_stop(
            symbol=sym, setup_id=setup_id, take_profit=tp_price, profile=profile
        )
    out["status"] = "PREPARED"
    if profile.is_long_primary():
        out["long_tp_price"] = format(tp_price, "f")
        out["short_sl_price"] = None
    else:
        out["short_tp_price"] = format(tp_price, "f")
        out["long_tp_price"] = None
        out["short_sl_price"] = None
    out["legs"] = legs
    out["exit_phase"] = "initial"
    return out


def plan_initial_long_tp_exit_sync(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState | None,
    exit_levels: dict[str, Any] | None,
    existing_legs: dict[str, Any] | None,
    manual_drag_leg: str | None = None,
    manual_drag_price: Decimal | None = None,
) -> dict[str, Any]:
    """Pre-hedge initial Full Long TP — no Combined BE gate."""
    return plan_initial_primary_tp_exit_sync(
        symbol=symbol,
        setup_id=setup_id,
        accounting=accounting,
        exit_levels=exit_levels,
        existing_legs=existing_legs,
        manual_drag_leg=manual_drag_leg,
        manual_drag_price=manual_drag_price,
        profile=LONG_PRIMARY_PROFILE,
    )


def plan_worker_exit_sync_from_state(
    *,
    symbol: str,
    setup_id: str,
    accounting_dict: dict[str, Any],
    combined_be_dict: dict[str, Any] | None,
    calculated_at: str,
    existing_legs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .hlm_setup_ledger_v1 import HlmAccountingState

    acct = HlmAccountingState(
        hedge_setup_id=setup_id,
        symbol=symbol.upper(),
        original_main_position_qty=_dec(accounting_dict.get("original_main_position_qty"))
        if accounting_dict.get("original_main_position_qty")
        else None,
        long_qty=_dec(accounting_dict.get("long_qty")),
        long_avg=Decimal(str(accounting_dict["long_avg"])) if accounting_dict.get("long_avg") else None,
        short_qty=_dec(accounting_dict.get("short_qty")),
        short_avg=Decimal(str(accounting_dict["short_avg"])) if accounting_dict.get("short_avg") else None,
        realized_gross_pnl=_dec(accounting_dict.get("realized_gross_pnl")),
        fees_paid=_dec(accounting_dict.get("fees_paid")),
        funding_net=_dec(accounting_dict.get("funding_net")),
        fill_count=int(accounting_dict.get("fill_count") or 0),
        ledger_revision=str(accounting_dict.get("ledger_revision") or ""),
        data_source=str(accounting_dict.get("data_source") or "WORKER"),
        accounting_status=str(accounting_dict.get("accounting_status") or "ok"),
    )
    return plan_dynamic_be_exit_sync(
        symbol=symbol,
        setup_id=setup_id,
        accounting=acct,
        position_snapshot=None,
        calculated_at=calculated_at,
        exit_levels={
            "long_tp_price": combined_be_dict.get("price") if combined_be_dict else None,
            "short_sl_price": combined_be_dict.get("price") if combined_be_dict else None,
        },
        existing_legs=existing_legs or {},
    )