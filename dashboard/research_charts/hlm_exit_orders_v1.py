"""HLM-P7A: exit line ↔ dry-run position TP/SL (price_tick + instrument cache)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_exit_order_dry_v1 import HlmExitOrderDryBook, dry_book
from .hlm_exit_order_store_v1 import ExitLegOrderRecord, load_leg_record, save_leg_record
from .hlm_expected_exit_pnl_v1 import expected_net_pnl_at_exits
from .hlm_instrument_precision_v1 import format_trade_price, get_instrument_meta, round_trade_price


def exit_orders_enabled() -> bool:
    """P7A: dry-run exit orders in HLM dev mode only (no live writes)."""
    if not hlm_dev.dev_mode_enabled():
        return False
    import os

    return os.environ.get("HLM_EXIT_ORDERS_DRY", "1").strip() != "0"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _qty_long(status: dict[str, Any]) -> Decimal:
    acct = status.get("accounting") or {}
    q = acct.get("long_qty")
    if q is not None:
        try:
            return Decimal(str(q))
        except Exception:
            pass
    pos = status.get("position") or {}
    try:
        return Decimal(str(pos.get("long_size") or "0"))
    except Exception:
        return Decimal("0")


def _qty_short(status: dict[str, Any]) -> Decimal:
    acct = status.get("accounting") or {}
    q = acct.get("short_qty")
    if q is not None:
        try:
            return Decimal(str(q))
        except Exception:
            pass
    pos = status.get("position") or {}
    try:
        return Decimal(str(pos.get("short_size") or "0"))
    except Exception:
        return Decimal("0")


def tradeable_shared_be_price(symbol: str, be: Decimal, status: dict[str, Any]) -> Decimal | None:
    """Round BE to tick; nudge one tick if expected net at equal exits would be < 0."""
    try:
        rounded = round_trade_price(symbol, be)
    except ValueError:
        return None
    ex = status.get("exit_levels") or {}
    acct = status.get("accounting") or {}
    if str(acct.get("accounting_status") or "") != "ok":
        return rounded
    q_l = Decimal(str(acct.get("long_qty") or "0"))
    q_s = Decimal(str(acct.get("short_qty") or "0"))
    if q_l <= 0:
        return rounded
    p_l = Decimal(str(acct.get("long_avg") or "0"))
    p_s = Decimal(str(acct.get("short_avg") or "0")) if q_s > 0 else None
    r_gross = Decimal(str(acct.get("realized_gross_pnl") or "0"))
    f_paid = Decimal(str(acct.get("fees_paid") or "0"))
    funding = Decimal(str(acct.get("funding_net") or "0"))
    _, _, _, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s if q_s > 0 else Decimal("0"),
        p_l=p_l,
        p_s=p_s,
        long_exit=rounded,
        short_exit=rounded if q_s > 0 else None,
        r_gross=r_gross,
        f_paid=f_paid,
        funding_net=funding,
    )
    if net >= Decimal("-0.00000001"):
        return rounded
    meta = get_instrument_meta(symbol)
    if not meta:
        return rounded
    tick = Decimal(str(meta["tick_size"]))
    best_price = rounded
    best_net = net

    for candidate in (rounded - tick, rounded + tick):
        if candidate <= 0:
            continue
        _, _, _, candidate_net = expected_net_pnl_at_exits(
            q_l=q_l,
            q_s=q_s,
            p_l=p_l,
            p_s=p_s,
            long_exit=candidate,
            short_exit=candidate if q_s > 0 else None,
            r_gross=r_gross,
            f_paid=f_paid,
            funding_net=funding,
        )
        if candidate_net > best_net:
            best_price = candidate
            best_net = candidate_net

    return best_price


def _sync_one_leg(
    *,
    book: HlmExitOrderDryBook,
    setup_id: str,
    symbol: str,
    leg: str,
    position_idx: int,
    trigger: Decimal | None,
    qty: Decimal,
) -> ExitLegOrderRecord:
    sym = symbol.upper()
    if trigger is None or qty <= 0:
        book.cancel_leg(sym, setup_id, leg)  # type: ignore[arg-type]
        rec = ExitLegOrderRecord(
            hedge_setup_id=setup_id,
            symbol=sym,
            leg=leg,
            sync_status="INACTIVE",
            order_id=None,
            confirmed_price=None,
            qty=None,
            position_idx=position_idx,
            last_error=None,
            last_action="CANCEL",
            updated_at=_utc_now(),
        )
        save_leg_record(rec)
        return rec
    try:
        px = round_trade_price(sym, trigger)
    except ValueError as exc:
        rec = ExitLegOrderRecord(
            hedge_setup_id=setup_id,
            symbol=sym,
            leg=leg,
            sync_status="INVALID",
            position_idx=position_idx,
            last_error=str(exc),
            last_action=None,
            updated_at=_utc_now(),
        )
        save_leg_record(rec)
        return rec
    out = book.place_or_replace(
        symbol=sym,
        setup_id=setup_id,
        leg=leg,  # type: ignore[arg-type]
        position_idx=position_idx,
        trigger_price=float(px),
        qty=float(qty),
    )
    if not out.get("ok"):
        rec = ExitLegOrderRecord(
            hedge_setup_id=setup_id,
            symbol=sym,
            leg=leg,
            sync_status="REJECTED",
            position_idx=position_idx,
            last_error=str(out.get("error") or "rejected"),
            last_action=str(out.get("action") or ""),
            updated_at=_utc_now(),
        )
        save_leg_record(rec)
        return rec
    confirmed = format_trade_price(sym, out["confirmed_price"]) or str(out["confirmed_price"])
    rec = ExitLegOrderRecord(
        hedge_setup_id=setup_id,
        symbol=sym,
        leg=leg,
        sync_status="SYNCED",
        order_id=str(out.get("order_id") or ""),
        confirmed_price=confirmed,
        qty=format(qty, "f"),
        position_idx=position_idx,
        last_error=None,
        last_action=str(out.get("action") or ""),
        updated_at=_utc_now(),
    )
    save_leg_record(rec)
    return rec


def sync_exit_orders(
    status: dict[str, Any],
    *,
    book: HlmExitOrderDryBook | None = None,
    legs: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Ensure dry-run TP/SL match exit_levels; return exit_orders block."""
    if not exit_orders_enabled():
        return {"mode": "DISABLED", "execution": "SIMULATION_ONLY"}
    setup = str(status.get("hedge_setup_id") or "")
    sym = str(status.get("symbol") or "").upper()
    if not setup or not sym:
        return {"mode": "DRY_RUN", "error": "missing_setup", "execution": "SIMULATION"}
    ex = status.get("exit_levels") or {}
    if str(ex.get("exit_status") or "") != "SIMULATION":
        return {"mode": "DRY_RUN", "execution": "WAITING", "reason": "exit_levels_unavailable"}
    bk = book or dry_book()
    q_l = _qty_long(status)
    q_s = _qty_short(status)
    long_tp = Decimal(str(ex["long_tp_price"])) if ex.get("long_tp_price") else None
    short_sl = Decimal(str(ex["short_sl_price"])) if ex.get("short_sl_price") else None
    want = legs or ("long_tp", "short_sl")
    records: dict[str, Any] = {}
    if "long_tp" in want:
        records["long_tp"] = _sync_one_leg(
            book=bk,
            setup_id=setup,
            symbol=sym,
            leg="long_tp",
            position_idx=1,
            trigger=long_tp,
            qty=q_l,
        ).to_dict()
    if "short_sl" in want:
        if q_s > 0 and short_sl is not None:
            records["short_sl"] = _sync_one_leg(
                book=bk,
                setup_id=setup,
                symbol=sym,
                leg="short_sl",
                position_idx=2,
                trigger=short_sl,
                qty=q_s,
            ).to_dict()
        else:
            bk.cancel_leg(sym, setup, "short_sl")
            records["short_sl"] = ExitLegOrderRecord(
                hedge_setup_id=setup,
                symbol=sym,
                leg="short_sl",
                sync_status="INACTIVE",
                position_idx=2,
                last_action="CANCEL",
                updated_at=_utc_now(),
            ).to_dict()
    return {
        "mode": "DRY_RUN",
        "execution": "SIMULATION",
        "position_source": "SIMULATION",
        "hedge_execution_status": "DRY_RUN_OK",
        "safety_status": "SANDBOX",
        "legs": records,
    }


def apply_confirmed_prices_to_exit_levels(status: dict[str, Any], exit_orders: dict[str, Any]) -> dict[str, Any]:
    """Panel/chart use confirmed dry-run prices when synced."""
    from .hlm_exit_state_v1 import distance_pct

    out = dict(status)
    ex = dict(out.get("exit_levels") or {})
    legs = (exit_orders or {}).get("legs") or {}
    be_p = (out.get("combined_be") or {}).get("price")
    be_d = Decimal(str(be_p)) if be_p else None
    for leg in ("long_tp", "short_sl"):
        row = legs.get(leg) or {}
        if row.get("sync_status") == "SYNCED" and row.get("confirmed_price"):
            if leg == "long_tp":
                ex["long_tp_price"] = row["confirmed_price"]
            else:
                ex["short_sl_price"] = row["confirmed_price"]
    if be_d is not None:
        if ex.get("long_tp_price"):
            pct = distance_pct(Decimal(str(ex["long_tp_price"])), be_d)
            ex["long_tp_distance_pct"] = format(pct, "f") if pct is not None else None
        if ex.get("short_sl_price"):
            pct = distance_pct(Decimal(str(ex["short_sl_price"])), be_d)
            ex["short_sl_distance_pct"] = format(pct, "f") if pct is not None else None
    out["exit_levels"] = ex
    return out


def enrich_status_with_exit_orders(status: dict[str, Any], *, legs: tuple[str, ...] | None = None) -> dict[str, Any]:
    out = dict(status)
    block = sync_exit_orders(out, legs=legs)
    out["exit_orders"] = block
    out = apply_confirmed_prices_to_exit_levels(out, block)
    setup = str(out.get("hedge_setup_id") or "")
    sym = str(out.get("symbol") or "").upper()
    ex = out.get("exit_levels") or {}
    q_l = _qty_long(out)
    q_s = _qty_short(out)
    if setup and sym and ex.get("long_tp_price"):
        from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync, plan_worker_exit_sync_from_state

        acct_raw = out.get("accounting") or {}
        legs_store = {leg: ((block.get("legs") or {}).get(leg) or {}) for leg in ("long_tp", "short_sl")}
        if acct_raw.get("accounting_status") == "ok":
            be_dict = out.get("combined_be") or {"price": ex.get("long_tp_price")}
            out["exit_exchange_prepare"] = plan_worker_exit_sync_from_state(
                symbol=sym,
                setup_id=setup,
                accounting_dict=acct_raw,
                combined_be_dict=be_dict,
                calculated_at=_utc_now(),
                existing_legs=legs_store,
            )
        else:
            out["exit_exchange_prepare"] = plan_dynamic_be_exit_sync(
                symbol=sym,
                setup_id=setup,
                accounting=None,
                position_snapshot=None,
                calculated_at=_utc_now(),
                exit_levels=dict(ex),
                existing_legs=legs_store,
            )
    from .hlm_expected_exit_pnl_v1 import enrich_status_with_expected_exit_pnl

    return enrich_status_with_expected_exit_pnl(out)


def bootstrap_be_exit_prices(status: dict[str, Any]) -> tuple[Decimal | None, Decimal | None]:
    be = (status.get("combined_be") or {}).get("price")
    sym = str(status.get("symbol") or "").upper()
    if not be or not sym:
        return None, None
    from .hlm_exit_decisions_v1 import dl007_be_tick_exit_prices

    be_d = Decimal(str(be))
    dl007 = dl007_be_tick_exit_prices(sym, be_d, status)
    if not dl007.get("ok"):
        tradeable = tradeable_shared_be_price(sym, be_d, status)
        return tradeable, tradeable
    return Decimal(str(dl007["long_tp_price"])), Decimal(str(dl007["short_sl_price"]))