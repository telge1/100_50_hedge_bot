"""HLM hedge conditional order parameter preparation (prepare_only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_adapter_prepare_v1 import prepare_full_long_tp_market
from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden
from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from .hlm_instrument_precision_v1 import get_instrument_meta, round_trade_price
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_order_link_v1 import hedge_line_order_link_id, preparation_idempotency_key
from .hlm_live_qty_state_v1 import QtyResolution, resolve_action_qty
from .hlm_central_order_engine_v1 import (
    build_long_stop_market_conditional,
    build_short_stop_market_conditional,
    central_engine_metadata,
)
from .hlm_direction_config_v1 import primary_side_from_preview
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_price_snapshot_v1 import (
    PREVIEW_LAST_PRICE_MAX_AGE_SEC,
    REAL_CR_LAST_PRICE_MAX_AGE_SEC,
    fetch_live_price_snapshot,
)
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price


def _bybit_trigger_direction(trigger_direction: str) -> int:
    """Schema down=falling→2, up=rising→1 (P1 audit S03)."""
    return 2 if trigger_direction == DIRECTION_DOWN else 1


def _format_entry_qty(qty: Decimal) -> str:
    import sys
    from pathlib import Path

    _repo = Path(__file__).resolve().parents[2]
    _src = _repo / "src"
    if _src.is_dir():
        s = str(_src)
        if s not in sys.path:
            sys.path.insert(0, s)
    from hlm.strategy.entry import format_entry_order_qty

    return format_entry_order_qty(qty)


def _validate_trigger(symbol: str, price: Decimal) -> tuple[str | None, str | None]:
    import sys
    from pathlib import Path

    _repo = Path(__file__).resolve().parents[2]
    _src = _repo / "src"
    if _src.is_dir():
        s = str(_src)
        if s not in sys.path:
            sys.path.insert(0, s)

    from hlm.strategy.entry import EntryLimitPriceInput, compute_entry_limit_price

    meta = get_instrument_meta(symbol, allow_fetch=False)
    if not meta:
        try:
            px = round_trade_price(symbol, price)
        except ValueError as exc:
            return None, str(exc)
        if px <= 0:
            return None, "invalid_trigger"
        return format(px, "f"), None
    tick = Decimal(str(meta["tick_size"]))
    dec = int(meta.get("price_scale") if meta.get("price_scale") is not None else 8)
    px, err = compute_entry_limit_price(
        EntryLimitPriceInput(raw_limit_price=Decimal(str(price)), tick_size=tick, price_decimal_places=dec)
    )
    if err:
        if err == "invalid_trigger":
            return None, "invalid_trigger"
        return None, str(err)
    return px, None


def prepare_main_long_open(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    entry_type: str,
    qty: Decimal,
    limit_price: Decimal | None,
    order_link_generation: int = 1,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = symbol.upper()
    meta = get_instrument_meta(sym, allow_fetch=False)
    if not meta:
        return {"ok": False, "prepare_only": True, "error": "missing_instrument_meta", "action": "main_long_open"}
    et = str(entry_type or "Market").strip()
    body: dict[str, Any] = {
        "category": "linear",
        "symbol": sym,
        "side": "Buy",
        "positionIdx": 1,
        "orderType": et,
        "qty": _format_entry_qty(qty),
        "reduceOnly": False,
        "closeOnTrigger": False,
    }
    if et == "Limit":
        if limit_price is None:
            return {"ok": False, "prepare_only": True, "error": "limit_price_required", "action": "main_long_open"}
        px, err = _validate_trigger(sym, limit_price)
        if err:
            return {"ok": False, "prepare_only": True, "error": err, "action": "main_long_open"}
        body["price"] = px
        body["timeInForce"] = "GTC"
    gen = max(1, int(order_link_generation or 1))
    link = hedge_line_order_link_id(
        live_setup_id, live_line_ref, generation=gen, hedge_action="main_long_open"
    )
    return {
        "ok": True,
        "prepare_only": True,
        "action": "main_long_open",
        "endpoint": "POST /v5/order/create",
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": "order_controller / exchange_adapter (orders_hlm_dev)",
    }


def prepare_main_short_open(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    entry_type: str,
    qty: Decimal,
    limit_price: Decimal | None,
    order_link_generation: int = 1,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = symbol.upper()
    meta = get_instrument_meta(sym, allow_fetch=False)
    if not meta:
        return {"ok": False, "prepare_only": True, "error": "missing_instrument_meta", "action": "main_short_open"}
    et = str(entry_type or "Market").strip()
    body: dict[str, Any] = {
        "category": "linear",
        "symbol": sym,
        "side": "Sell",
        "positionIdx": 2,
        "orderType": et,
        "qty": _format_entry_qty(qty),
        "reduceOnly": False,
        "closeOnTrigger": False,
    }
    if et == "Limit":
        if limit_price is None:
            return {"ok": False, "prepare_only": True, "error": "limit_price_required", "action": "main_short_open"}
        px, err = _validate_trigger(sym, limit_price)
        if err:
            return {"ok": False, "prepare_only": True, "error": err, "action": "main_short_open"}
        body["price"] = px
        body["timeInForce"] = "GTC"
    gen = max(1, int(order_link_generation or 1))
    link = hedge_line_order_link_id(
        live_setup_id, live_line_ref, generation=gen, hedge_action="main_short_open"
    )
    return {
        "ok": True,
        "prepare_only": True,
        "action": "main_short_open",
        "endpoint": "POST /v5/order/create",
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": "order_controller / exchange_adapter (orders_hlm_dev)",
    }


def prepare_buy_stop_market_conditional(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    hedge_action: str,
    trigger_price: Decimal,
    trigger_direction: str,
    qty: Decimal,
    order_link_generation: int | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = symbol.upper()
    px, err = _validate_trigger(sym, trigger_price)
    if err:
        return {
            "ok": False,
            "prepare_only": True,
            "error": err,
            "action": hedge_action,
            "kind": "conditional_buy_stop_market",
        }
    if qty <= 0:
        return {"ok": False, "prepare_only": True, "error": "qty_zero", "action": hedge_action}
    if session_doc is not None and hedge_action in ("hedge_open_50", "re_hedge_50"):
        from .hlm_logical_order_link_v1 import build_hedge_action_order_link_id

        link = build_hedge_action_order_link_id(
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            hedge_action=hedge_action,
            session_doc=session_doc,
        )
    else:
        gen = max(1, int(order_link_generation or 1))
        link = hedge_line_order_link_id(
            live_setup_id, live_line_ref, generation=gen, hedge_action=hedge_action
        )
    trig_dir = _bybit_trigger_direction(trigger_direction)
    body = build_long_stop_market_conditional(
        symbol=sym,
        qty=qty,
        trigger_price=Decimal(px),
        trigger_direction=trig_dir,
        trigger_by="LastPrice",
        order_link_id=link,
        position_idx=1,
    )
    meta = central_engine_metadata()
    return {
        "ok": True,
        "prepare_only": True,
        "action": hedge_action,
        "kind": "conditional_buy_stop_market",
        "endpoint": "POST /v5/order/create",
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": meta["canonical_op"],
        "central_order_engine": meta,
    }


def prepare_sell_stop_market_conditional(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    hedge_action: str,
    trigger_price: Decimal,
    trigger_direction: str,
    qty: Decimal,
    order_link_generation: int | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = symbol.upper()
    px, err = _validate_trigger(sym, trigger_price)
    if err:
        return {
            "ok": False,
            "prepare_only": True,
            "error": err,
            "action": hedge_action,
            "kind": "conditional_sell_stop_market",
        }
    if qty <= 0:
        return {"ok": False, "prepare_only": True, "error": "qty_zero", "action": hedge_action}
    if session_doc is not None and hedge_action in ("hedge_open_50", "re_hedge_50"):
        from .hlm_logical_order_link_v1 import build_hedge_action_order_link_id

        link = build_hedge_action_order_link_id(
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            hedge_action=hedge_action,
            session_doc=session_doc,
        )
    else:
        gen = max(1, int(order_link_generation or 1))
        link = hedge_line_order_link_id(
            live_setup_id, live_line_ref, generation=gen, hedge_action=hedge_action
        )
    trig_dir = _bybit_trigger_direction(trigger_direction)
    body = build_short_stop_market_conditional(
        symbol=sym,
        qty=qty,
        trigger_price=Decimal(px),
        trigger_direction=trig_dir,
        trigger_by="LastPrice",
        order_link_id=link,
        position_idx=2,
    )
    meta = central_engine_metadata()
    return {
        "ok": True,
        "prepare_only": True,
        "action": hedge_action,
        "kind": "conditional_sell_stop_market",
        "endpoint": "POST /v5/order/create",
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": meta["canonical_op"],
        "central_order_engine": meta,
    }


def prepare_partial_short_close(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    hedge_action: str,
    trigger_direction: str,
    trigger_price: Decimal,
    qty: Decimal,
) -> dict[str, Any]:
    """Partial Short TP (down) or SL (up) via trading-stop — shape pending verification."""
    assert_exit_exchange_writes_forbidden()
    assert_live_execution_locked()
    sym = symbol.upper()
    px, err = _validate_trigger(sym, trigger_price)
    if err:
        return {"ok": False, "prepare_only": True, "error": err, "action": hedge_action}
    if qty <= 0:
        return {"ok": False, "prepare_only": True, "error": "qty_zero", "action": hedge_action}
    if trigger_direction == DIRECTION_DOWN:
        leg = "short_partial_tp"
        body = {
            "category": "linear",
            "symbol": sym,
            "positionIdx": 2,
            "tpslMode": "Partial",
            "takeProfit": px,
            "tpSize": format(qty, "f"),
            "tpOrderType": "Market",
            "tpTriggerBy": "LastPrice",
        }
        endpoint = "POST /v5/position/trading-stop"
    elif trigger_direction == DIRECTION_UP:
        leg = "short_partial_sl"
        body = {
            "category": "linear",
            "symbol": sym,
            "positionIdx": 2,
            "tpslMode": "Partial",
            "stopLoss": px,
            "slSize": format(qty, "f"),
            "slOrderType": "Market",
            "slTriggerBy": "LastPrice",
        }
        endpoint = "POST /v5/position/trading-stop"
    else:
        return {"ok": False, "prepare_only": True, "error": "invalid_trigger_direction", "action": hedge_action}
    link = hedge_line_order_link_id(
        live_setup_id, live_line_ref, hedge_action=hedge_action
    )
    return {
        "ok": True,
        "prepare_only": True,
        "action": hedge_action,
        "leg": leg,
        "endpoint": endpoint,
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": "BybitOrderManager.set_tp_short / set_sl_short (Partial)",
        "safety_blockers": ["F0F", "MASTER_PLAN_PARTIAL_TP_SL"],
    }


def prepare_partial_long_close(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    hedge_action: str,
    trigger_direction: str,
    trigger_price: Decimal,
    qty: Decimal,
) -> dict[str, Any]:
    """Partial LONG hedge TP (up) or SL (down) via trading-stop — SHORT-primary mirror."""
    assert_exit_exchange_writes_forbidden()
    assert_live_execution_locked()
    sym = symbol.upper()
    px, err = _validate_trigger(sym, trigger_price)
    if err:
        return {"ok": False, "prepare_only": True, "error": err, "action": hedge_action}
    if qty <= 0:
        return {"ok": False, "prepare_only": True, "error": "qty_zero", "action": hedge_action}
    if trigger_direction == DIRECTION_UP:
        leg = "long_partial_tp"
        body = {
            "category": "linear",
            "symbol": sym,
            "positionIdx": 1,
            "tpslMode": "Partial",
            "takeProfit": px,
            "tpSize": format(qty, "f"),
            "tpOrderType": "Market",
            "tpTriggerBy": "LastPrice",
        }
        endpoint = "POST /v5/position/trading-stop"
    elif trigger_direction == DIRECTION_DOWN:
        leg = "long_partial_sl"
        body = {
            "category": "linear",
            "symbol": sym,
            "positionIdx": 1,
            "tpslMode": "Partial",
            "stopLoss": px,
            "slSize": format(qty, "f"),
            "slOrderType": "Market",
            "slTriggerBy": "LastPrice",
        }
        endpoint = "POST /v5/position/trading-stop"
    else:
        return {"ok": False, "prepare_only": True, "error": "invalid_trigger_direction", "action": hedge_action}
    link = hedge_line_order_link_id(live_setup_id, live_line_ref, hedge_action=hedge_action)
    return {
        "ok": True,
        "prepare_only": True,
        "action": hedge_action,
        "leg": leg,
        "endpoint": endpoint,
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": "BybitOrderManager.set_tp_long / set_sl_long (Partial)",
        "safety_blockers": ["F0F", "MASTER_PLAN_PARTIAL_TP_SL"],
    }


def prepare_long_hedge_sell_stop_close(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    hedge_action: str,
    trigger_direction: str,
    trigger_price: Decimal,
    qty: Decimal,
) -> dict[str, Any]:
    """Close remaining LONG hedge (SHORT-primary close rest) — sell stop idx 1."""
    assert_live_execution_locked()
    sym = symbol.upper()
    px, err = _validate_trigger(sym, trigger_price)
    if err:
        return {"ok": False, "prepare_only": True, "error": err, "action": hedge_action}
    if qty <= 0:
        return {"ok": False, "prepare_only": True, "error": "qty_zero", "action": hedge_action}
    trig_dir = _bybit_trigger_direction(trigger_direction)
    link = hedge_line_order_link_id(live_setup_id, live_line_ref, hedge_action=hedge_action)
    body = build_short_stop_market_conditional(
        symbol=sym,
        qty=qty,
        trigger_price=Decimal(px),
        trigger_direction=trig_dir,
        trigger_by="LastPrice",
        order_link_id=link,
        position_idx=1,
    )
    body["side"] = "Sell"
    body["reduceOnly"] = True
    body["qty"] = format(qty, "f")
    body["triggerPrice"] = px
    meta = central_engine_metadata()
    return {
        "ok": True,
        "prepare_only": True,
        "action": hedge_action,
        "kind": "conditional_sell_stop_market_close_long_hedge",
        "endpoint": "POST /v5/order/create",
        "order_link_id": link,
        "idempotency_key": preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        ),
        "body": body,
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
        "canonical_om_ref": meta["canonical_op"],
        "central_order_engine": meta,
    }


def prepare_line_order(
    *,
    line: dict[str, Any],
    preview: dict[str, Any],
    snap: LiveExchangeSnapshot,
    session_doc: dict[str, Any] | None = None,
    strategy_automatic_tick: bool = False,
) -> dict[str, Any]:
    assert_live_execution_locked()
    action = str(line.get("hedge_action") or "")
    direction = str(line.get("trigger_direction") or DIRECTION_DOWN)
    sym = str(preview.get("symbol") or snap.symbol).upper()
    live_setup_id = str(preview.get("live_setup_id") or "")
    live_line_ref = str(line.get("live_line_ref") or "")
    revision = int(preview.get("revision") or 0)
    strat = preview.get("strategy") or {}
    try:
        trigger = Decimal(str(line.get("trigger_price_exchange") or "0"))
    except Exception:
        return {"ok": False, "prepare_only": True, "error": "missing_trigger", "action": action}

    qty_res = resolve_action_qty(
        hedge_action=action,
        trigger_direction=direction,
        snap=snap,
        primary_side=primary_side_from_preview(preview),
    )
    if not qty_res.ok:
        return {
            "ok": False,
            "prepare_only": True,
            "action": action,
            "error": qty_res.error,
            "qty_resolution": qty_res.to_dict(),
            "safety_blockers": qty_res.blockers or [],
        }

    if action == "main_long_open":
        return prepare_main_long_open(
            symbol=sym,
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            revision=revision,
            entry_type=str(strat.get("entry_type") or "Market"),
            qty=qty_res.qty,
            limit_price=Decimal(str(strat.get("limit_price"))) if strat.get("limit_price") else None,
        )
    if action == "main_short_open":
        return prepare_main_short_open(
            symbol=sym,
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            revision=revision,
            entry_type=str(strat.get("entry_type") or "Market"),
            qty=qty_res.qty,
            limit_price=Decimal(str(strat.get("limit_price"))) if strat.get("limit_price") else None,
        )
    short_primary = primary_side_from_preview(preview) == "short"
    if action in ("hedge_open_50", "re_hedge_50"):
        from .hlm_live_notional_phase_v1 import opening_notional_blockers

        meta = get_instrument_meta(sym, allow_fetch=True)
        nb = opening_notional_blockers(symbol=sym, qty=qty_res.qty, ref_price=trigger, meta=meta)
        if nb:
            return {
                "ok": False,
                "prepare_only": True,
                "action": action,
                "error": "runtime_notional_validation",
                "safety_blockers": (
                    ["RE_HEDGE_BELOW_MIN_NOTIONAL"] if action == "re_hedge_50" else ["below_min_notional"]
                ),
                "rule_blockers": nb,
                "qty_resolution": qty_res.to_dict(),
                "runtime_validation": {
                    "qty": format(qty_res.qty, "f"),
                    "reference_price": format(trigger, "f"),
                    "notional_usdt": format(qty_res.qty * trigger, "f"),
                },
            }
        if not strategy_automatic_tick:
            max_age = REAL_CR_LAST_PRICE_MAX_AGE_SEC if real_execution_armed() else PREVIEW_LAST_PRICE_MAX_AGE_SEC
            prices = fetch_live_price_snapshot(sym, order_manager=None, max_age_sec=max_age)
            if snap.last_price is not None:
                prices.last_price = snap.last_price
            if snap.mark_price is not None:
                prices.mark_price = snap.mark_price
            block = trigger_block_for_last_price(
                trigger_price=trigger,
                trigger_direction=direction,
                trigger_by="LastPrice",
                prices=prices,
            )
            if block:
                kind = "conditional_buy_stop_market" if short_primary else "conditional_sell_stop_market"
                return {**block, "action": action, "kind": kind}
        if short_primary:
            return prepare_buy_stop_market_conditional(
                symbol=sym,
                live_setup_id=live_setup_id,
                live_line_ref=live_line_ref,
                revision=revision,
                hedge_action=action,
                trigger_price=trigger,
                trigger_direction=direction,
                qty=qty_res.qty,
                session_doc=session_doc,
            )
        return prepare_sell_stop_market_conditional(
            symbol=sym,
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            revision=revision,
            hedge_action=action,
            trigger_price=trigger,
            trigger_direction=direction,
            qty=qty_res.qty,
            session_doc=session_doc,
        )
    if action == "hedge_close_25":
        prep_fn = prepare_partial_long_close if short_primary else prepare_partial_short_close
        out = prep_fn(
            symbol=sym,
            live_setup_id=live_setup_id,
            live_line_ref=live_line_ref,
            revision=revision,
            hedge_action=action,
            trigger_direction=direction,
            trigger_price=trigger,
            qty=qty_res.qty,
        )
        out["qty_resolution"] = qty_res.to_dict()
        return out
    if action == "combined_tp":
        out = prepare_full_long_tp_market(
            symbol=sym,
            setup_id=live_setup_id.replace("-live", ""),
            qty=qty_res.qty,
            trigger_price=trigger,
        )
        out["action"] = action
        out["live_line_ref"] = live_line_ref
        out["idempotency_key"] = preparation_idempotency_key(
            live_setup_id=live_setup_id, live_line_ref=live_line_ref, revision=revision
        )
        out["qty_resolution"] = qty_res.to_dict()
        return out
    if action == "hedge_close_rest":
        if not qty_res.ok:
            return {
                "ok": False,
                "prepare_only": True,
                "action": action,
                "error": qty_res.error or "blocked",
                "qty_resolution": qty_res.to_dict(),
                "safety_blockers": qty_res.blockers or [],
            }
        if short_primary:
            out = prepare_long_hedge_sell_stop_close(
                symbol=sym,
                live_setup_id=live_setup_id,
                live_line_ref=live_line_ref,
                revision=revision,
                hedge_action=action,
                trigger_direction=direction,
                trigger_price=trigger,
                qty=qty_res.qty,
            )
        else:
            out = prepare_partial_short_close(
                symbol=sym,
                live_setup_id=live_setup_id,
                live_line_ref=live_line_ref,
                revision=revision,
                hedge_action=action,
                trigger_direction=direction,
                trigger_price=trigger,
                qty=qty_res.qty,
            )
        out["qty_resolution"] = qty_res.to_dict()
        return out
    if action == "emergency_exit":
        return {
            "ok": False,
            "prepare_only": True,
            "action": action,
            "error": qty_res.error or "blocked",
            "qty_resolution": qty_res.to_dict(),
            "safety_blockers": qty_res.blockers or [],
        }
    return {"ok": False, "prepare_only": True, "action": action, "error": "unsupported_action"}