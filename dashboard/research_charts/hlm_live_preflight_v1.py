"""Read-only Bybit preflight for REAL readiness (no position opens)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_bybit_readonly_v1 import (
    HlmPrivateReadBlocked,
    fetch_open_orders,
    fetch_positions,
    fetch_wallet_balance,
    private_read_status,
)
from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from .hlm_hedge_targets_v1 import initial_hedge_qty, partial_close_25_qty
from .hlm_instrument_precision_v1 import get_instrument_meta
from .hlm_live_exchange_snapshot_v1 import fixture_snapshot
from .hlm_live_qty_state_v1 import resolve_action_qty
from .hlm_live_v1_policy_v1 import v1_user_policy_enabled


def notional_reference_price_from_preview(
    preview: dict[str, Any] | None,
    *,
    configured_actions: set[str] | None = None,
) -> Decimal | None:
    """Notional reference from chart/preview triggers only (no public ticker)."""
    if not preview:
        return None
    cfg = configured_actions
    if cfg is None:
        from .hlm_live_notional_phase_v1 import configured_hedge_actions_from_preview

        cfg = configured_hedge_actions_from_preview(preview)
    priority = ("hedge_open_50", "hedge_close_25", "re_hedge_50", "hedge_close_rest")
    lines = preview.get("action_lines") or []
    for action in priority:
        if cfg is not None and action not in cfg:
            continue
        for row in lines:
            if str(row.get("hedge_action") or "") != action:
                continue
            raw = row.get("trigger_price_exchange") or row.get("trigger_price_raw")
            if raw is None:
                continue
            try:
                px = Decimal(str(raw))
                if px > 0:
                    return px
            except Exception:
                continue
    strat = preview.get("strategy") or {}
    limit_raw = strat.get("limit_price")
    if limit_raw is not None:
        try:
            lp = Decimal(str(limit_raw))
            if lp > 0:
                return lp
        except Exception:
            pass
    return None


def _instrument_rules(meta: dict[str, Any]) -> tuple[Decimal, Decimal, Decimal] | None:
    try:
        step = Decimal(str(meta.get("qty_step") or "0"))
        min_q = Decimal(str(meta.get("min_order_qty") or step or "0"))
        min_notional = Decimal(str(meta.get("min_notional_value") or "0"))
        if step <= 0 or min_q <= 0:
            return None
        return step, min_q, min_notional
    except Exception:
        return None


def _validate_order_qty(
    *,
    qty: Decimal,
    ref_price: Decimal,
    min_q: Decimal,
    min_notional: Decimal,
    is_opening: bool,
    max_reduce_qty: Decimal | None,
) -> list[str]:
    blockers: list[str] = []
    if qty <= 0:
        blockers.append("qty_zero")
    if qty < min_q:
        blockers.append("below_min_order_qty")
    if is_opening and min_notional > 0 and ref_price > 0:
        if qty * ref_price < min_notional:
            blockers.append("below_min_notional")
    if not is_opening and max_reduce_qty is not None and qty > max_reduce_qty:
        blockers.append("exceeds_remaining_position")
    return blockers


def _check_action(
    *,
    hedge_action: str,
    direction: str,
    snap,
    ref_price: Decimal,
    min_q: Decimal,
    min_notional: Decimal,
    is_opening: bool,
    max_reduce_qty: Decimal | None,
) -> dict[str, Any]:
    res = resolve_action_qty(hedge_action=hedge_action, trigger_direction=direction, snap=snap)
    rule_blockers: list[str] = []
    if res.ok:
        rule_blockers = _validate_order_qty(
            qty=res.qty,
            ref_price=ref_price,
            min_q=min_q,
            min_notional=min_notional,
            is_opening=is_opening,
            max_reduce_qty=max_reduce_qty,
        )
    return {
        "action": hedge_action,
        "direction": direction,
        "resolve_ok": res.ok,
        "qty": format(res.qty, "f"),
        "rule": res.rule,
        "resolve_error": res.error,
        "exchange_ok": res.ok and not rule_blockers,
        "blockers": (list(res.blockers or []) if res.blockers else []) + rule_blockers,
    }


def analyze_planned_q0_hedge_actions(
    symbol: str,
    q0: Decimal,
    *,
    ref_price: Decimal,
    meta: dict[str, Any],
    variant: str = "B",
    for_min_q_search: bool = False,
    configured_actions: set[str] | None = None,
) -> dict[str, Any]:
    from .hlm_live_notional_phase_v1 import (
        emergency_exit_classification_note,
        re_hedge_notional_detail,
        start_gated_hedge_actions,
    )
    rules = _instrument_rules(meta)
    if rules is None:
        return {"ok": False, "q0": format(q0, "f"), "error": "invalid_instrument_rules"}
    step, min_q, min_notional = rules
    half = initial_hedge_qty(q0, step=step)
    part = partial_close_25_qty(q0, step=step)
    short_after_close_25 = half - part

    checks: list[dict[str, Any]] = []
    checks.append(
        _check_action(
            hedge_action="main_long_open",
            direction=DIRECTION_DOWN,
            snap=fixture_snapshot(symbol=symbol, planned_q0=q0, variant=variant, long_qty=Decimal("0"), short_qty=Decimal("0")),
            ref_price=ref_price,
            min_q=min_q,
            min_notional=min_notional,
            is_opening=True,
            max_reduce_qty=None,
        )
    )
    snap_long = fixture_snapshot(symbol=symbol, planned_q0=q0, variant=variant, long_qty=q0, short_qty=Decimal("0"))
    checks.append(
        _check_action(
            hedge_action="hedge_open_50",
            direction=DIRECTION_DOWN,
            snap=snap_long,
            ref_price=ref_price,
            min_q=min_q,
            min_notional=min_notional,
            is_opening=True,
            max_reduce_qty=None,
        )
    )
    snap_hedged = fixture_snapshot(symbol=symbol, planned_q0=q0, variant=variant, long_qty=q0, short_qty=half)
    checks.append(
        _check_action(
            hedge_action="hedge_close_25",
            direction=DIRECTION_DOWN,
            snap=snap_hedged,
            ref_price=ref_price,
            min_q=min_q,
            min_notional=min_notional,
            is_opening=False,
            max_reduce_qty=half,
        )
    )
    snap_after_close = fixture_snapshot(
        symbol=symbol,
        planned_q0=q0,
        variant=variant,
        long_qty=q0,
        short_qty=short_after_close_25,
        hedge_close_25_fill_confirmed=True,
    )
    checks.append(
        _check_action(
            hedge_action="re_hedge_50",
            direction=DIRECTION_DOWN,
            snap=snap_after_close,
            ref_price=ref_price,
            min_q=min_q,
            min_notional=min_notional,
            is_opening=True,
            max_reduce_qty=None,
        )
    )
    if v1_user_policy_enabled():
        checks.append(
            _check_action(
                hedge_action="hedge_close_rest",
                direction=DIRECTION_UP,
                snap=snap_after_close,
                ref_price=ref_price,
                min_q=min_q,
                min_notional=min_notional,
                is_opening=False,
                max_reduce_qty=short_after_close_25,
            )
        )
    elif not for_min_q_search:
        checks.append(
            {
                "action": "hedge_close_rest",
                "exchange_ok": False,
                "blockers": ["v1_user_policy_disabled"],
                "note": "enable HLM_LIVE_V1_POLICY=1 for close_rest",
            }
        )
    checks.append(
        _check_action(
            hedge_action="emergency_exit",
            direction=DIRECTION_UP,
            snap=snap_long,
            ref_price=ref_price,
            min_q=min_q,
            min_notional=min_notional,
            is_opening=True,
            max_reduce_qty=None,
        )
    )

    def _counts_for_ok(c: dict[str, Any]) -> bool:
        if c.get("action") == "hedge_close_rest" and not v1_user_policy_enabled():
            return True
        return bool(c.get("exchange_ok"))

    start_gated: set[str] | None
    if configured_actions is None:
        start_gated = {str(c.get("action") or "") for c in checks if c.get("action")}
    else:
        start_gated = start_gated_hedge_actions(configured_actions)

    for c in checks:
        act = str(c.get("action") or "")
        c["configured"] = configured_actions is None or act in configured_actions
        c["blocks_start"] = act in start_gated
        c["lifecycle_only"] = not c["blocks_start"]

    start_checks = [c for c in checks if c.get("blocks_start")]
    lifecycle_ok = all(_counts_for_ok(c) for c in checks)
    start_ok = all(_counts_for_ok(c) for c in start_checks) if start_checks else lifecycle_ok

    re_hedge_check = next((c for c in checks if c.get("action") == "re_hedge_50"), None)
    re_hedge_detail: dict[str, Any] | None = None
    re_hedge_hypothetical: dict[str, Any] | None = None
    if re_hedge_check is not None:
        if re_hedge_check.get("configured"):
            if not re_hedge_check.get("exchange_ok") and "below_min_notional" in (re_hedge_check.get("blockers") or []):
                re_hedge_detail = re_hedge_notional_detail(
                    symbol=symbol, q0=q0, ref_price=ref_price, meta=meta, check=re_hedge_check
                )
        elif not re_hedge_check.get("exchange_ok"):
            re_hedge_hypothetical = {
                **re_hedge_notional_detail(
                    symbol=symbol, q0=q0, ref_price=ref_price, meta=meta, check=re_hedge_check
                ),
                "hypothetical": True,
                "blocks_start": False,
            }

    return {
        "ok": start_ok,
        "exchange_rules_ok": start_ok,
        "lifecycle_ok": lifecycle_ok,
        "q0": format(q0, "f"),
        "ref_price": format(ref_price, "f"),
        "hedge_50_qty": format(half, "f"),
        "close_25_qty": format(part, "f"),
        "short_after_close_25": format(short_after_close_25, "f"),
        "min_notional_value": format(min_notional, "f"),
        "checks": checks,
        "start_gated_actions": sorted(start_gated or []),
        "configured_actions": sorted(configured_actions) if configured_actions is not None else None,
        "re_hedge_notional_detail": re_hedge_detail,
        "re_hedge_hypothetical": re_hedge_hypothetical,
        "emergency_exit_note": emergency_exit_classification_note(),
    }


def _min_planned_qty_for_hedge_actions(
    symbol: str,
    *,
    ref_price: Decimal,
    variant: str = "B",
    start_configured: set[str] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    meta = get_instrument_meta(sym, allow_fetch=True)
    if not meta:
        return {"ok": False, "error": "instrument_meta_missing", "symbol": sym}
    rules = _instrument_rules(meta)
    if rules is None:
        return {"ok": False, "error": "invalid_instrument_rules", "symbol": sym, "meta": meta}
    step, min_q, min_notional = rules
    if ref_price <= 0:
        return {"ok": False, "error": "reference_price_missing", "symbol": sym}

    default_start = {"hedge_open_50", "hedge_close_25", "hedge_close_rest"}
    cfg = start_configured if start_configured is not None else default_start
    q = max(min_q, step)
    while q <= Decimal("1000000"):
        analysis = analyze_planned_q0_hedge_actions(
            sym,
            q,
            ref_price=ref_price,
            meta=meta,
            variant=variant,
            for_min_q_search=True,
            configured_actions=cfg,
        )
        if analysis.get("ok"):
            return {
                "ok": True,
                "min_planned_long_qty": format(q, "f"),
                "hedge_50_qty": analysis["hedge_50_qty"],
                "close_25_qty": analysis["close_25_qty"],
                "ref_price": format(ref_price, "f"),
                "min_notional_value": format(min_notional, "f"),
                "qty_step": format(step, "f"),
                "min_order_qty": format(min_q, "f"),
                "instrument_source": meta.get("source"),
            }
        q += step
    return {"ok": False, "error": "could_not_satisfy_min_actions", "ref_price": format(ref_price, "f")}


def _min_q0_for_re_hedge_notional(symbol: str, *, ref_price: Decimal, variant: str = "B") -> dict[str, Any]:
    """Min Q0 when re_hedge_50 is on the chart (opening notional on incremental short)."""
    sym = symbol.upper()
    meta = get_instrument_meta(sym, allow_fetch=True)
    if not meta:
        return {"ok": False, "error": "instrument_meta_missing", "symbol": sym}
    rules = _instrument_rules(meta)
    if rules is None:
        return {"ok": False, "error": "invalid_instrument_rules", "symbol": sym}
    step, min_q, min_notional = rules
    if ref_price <= 0:
        return {"ok": False, "error": "reference_price_missing", "symbol": sym}
    cfg = {"hedge_open_50", "hedge_close_25", "re_hedge_50"}
    q = max(min_q, step)
    while q <= Decimal("1000000"):
        analysis = analyze_planned_q0_hedge_actions(
            sym,
            q,
            ref_price=ref_price,
            meta=meta,
            variant=variant,
            for_min_q_search=True,
            configured_actions=cfg,
        )
        rh = next((c for c in analysis.get("checks") or [] if c.get("action") == "re_hedge_50"), None)
        if analysis.get("ok") and rh and rh.get("exchange_ok"):
            return {
                "ok": True,
                "min_planned_long_qty_with_re_hedge": format(q, "f"),
                "re_hedge_qty": rh.get("qty"),
                "ref_price": format(ref_price, "f"),
                "min_notional_value": format(min_notional, "f"),
            }
        q += step
    return {"ok": False, "error": "re_hedge_min_q0_not_found", "ref_price": format(ref_price, "f")}


def _wallet_available_usdt(wallet: dict[str, Any] | None) -> str | None:
    if not isinstance(wallet, dict) or not wallet.get("ok"):
        return None
    try:
        payload = wallet.get("result") if wallet.get("result") is not None else wallet
        lst = (payload or {}).get("list") or []
        if not lst:
            return None
        coins = lst[0].get("coin") or []
        for c in coins:
            if str(c.get("coin") or "").upper() == "USDT":
                avail = c.get("availableToWithdraw") or c.get("availableBalance") or c.get("walletBalance")
                if avail not in (None, ""):
                    return str(avail)
        total = lst[0].get("totalAvailableBalance")
        if total not in (None, ""):
            return str(total)
    except Exception:
        return None
    return None


def build_real_preflight(
    *,
    symbol: str,
    planned_long_qty: str | None = None,
    exchange_bundle: dict[str, Any] | None = None,
    configured_hedge_actions: set[str] | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    meta: dict[str, Any] | None = None
    ref_price: Decimal | None = None
    if exchange_bundle is not None:
        meta = exchange_bundle.get("instrument_meta")
        ref = exchange_bundle.get("reference_price")
        if ref is not None:
            try:
                ref_price = Decimal(str(ref))
            except Exception:
                ref_price = None
    if meta is None:
        meta = get_instrument_meta(sym, allow_fetch=exchange_bundle is None)
    if ref_price is None:
        ref_price = notional_reference_price_from_preview(preview, configured_actions=configured_hedge_actions)
    out: dict[str, Any] = {
        "ok": True,
        "symbol": sym,
        "read_only": True,
        "actual_exchange_writes": 0,
        "private_read": None,
        "positions": None,
        "open_orders": None,
        "wallet": None,
        "instrument": meta,
        "reference_price": format(ref_price, "f") if ref_price else None,
        "min_qty_analysis": None,
        "q0_scenarios": [],
        "blockers": [],
    }
    if not meta:
        out["blockers"].append("instrument:meta_missing")
    elif ref_price is None:
        out["min_qty_analysis"] = {
            "ok": False,
            "skipped": True,
            "reason": "notional_reference_unavailable",
            "symbol": sym,
        }
    else:
        out["min_qty_analysis"] = _min_planned_qty_for_hedge_actions(
            sym, ref_price=ref_price, start_configured=configured_hedge_actions
        )
        for q0_s in ("170", "340", "400"):
            try:
                q0 = Decimal(q0_s)
                out["q0_scenarios"].append(
                    analyze_planned_q0_hedge_actions(sym, q0, ref_price=ref_price, meta=meta)
                )
            except Exception as exc:
                out["q0_scenarios"].append({"q0": q0_s, "ok": False, "error": str(exc)})
    try:
        out["private_read"] = private_read_status()
    except HlmPrivateReadBlocked as exc:
        out["blockers"].append(f"private_read:{exc}")
    if exchange_bundle is not None:
        out["positions"] = exchange_bundle.get("positions")
        out["open_orders"] = exchange_bundle.get("open_orders")
        out["wallet"] = exchange_bundle.get("wallet")
        out["available_margin_usdt"] = _wallet_available_usdt(out["wallet"])
    else:
        try:
            out["positions"] = fetch_positions(sym)
        except HlmPrivateReadBlocked:
            pass
        try:
            out["open_orders"] = fetch_open_orders(sym)
        except HlmPrivateReadBlocked:
            pass
        try:
            out["wallet"] = fetch_wallet_balance()
            out["available_margin_usdt"] = _wallet_available_usdt(out["wallet"])
        except HlmPrivateReadBlocked:
            pass
    if isinstance(out.get("open_orders"), dict) and out["open_orders"].get("ok"):
        orders = out["open_orders"].get("orders") or []
        out["open_orders_count"] = len(orders)
    long_on_exchange: Decimal | None = None
    short_on_exchange: Decimal | None = None
    if isinstance(out.get("positions"), dict) and out["positions"].get("ok"):
        for row in out["positions"].get("long") or []:
            sz = Decimal(str(row.get("size") or "0"))
            if sz > 0:
                long_on_exchange = sz
        for row in out["positions"].get("short") or []:
            sz = Decimal(str(row.get("size") or "0"))
            if sz > 0:
                short_on_exchange = sz
    out["existing_long"] = format(long_on_exchange, "f") if long_on_exchange is not None else None
    out["existing_short"] = format(short_on_exchange, "f") if short_on_exchange is not None else None
    out["position_conflict"] = bool(
        (long_on_exchange and long_on_exchange > 0) or (short_on_exchange and short_on_exchange > 0)
    )
    if long_on_exchange is not None:
        out["adopt_variant_b_available"] = True
        min_a = out.get("min_qty_analysis") or {}
        if min_a.get("ok"):
            out["adopt_qty_ok"] = long_on_exchange >= Decimal(str(min_a.get("min_planned_long_qty") or "0"))
    if planned_long_qty:
        try:
            pq = Decimal(str(planned_long_qty))
            if pq > 0 and meta and ref_price:
                out["planned_qty_checks"] = analyze_planned_q0_hedge_actions(
                    sym,
                    pq,
                    ref_price=ref_price,
                    meta=meta,
                    configured_actions=configured_hedge_actions,
                )
                if configured_hedge_actions and "re_hedge_50" in configured_hedge_actions and ref_price:
                    out["re_hedge_min_q0"] = _min_q0_for_re_hedge_notional(sym, ref_price=ref_price)
        except Exception as exc:
            out["blockers"].append(f"planned_qty:{exc}")
    min_analysis = out.get("min_qty_analysis") or {}
    min_ok = min_analysis.get("ok") is True or min_analysis.get("skipped") is True
    out["ok"] = (
        not out["blockers"]
        and min_ok
        and bool((out.get("private_read") or {}).get("private_read_enabled"))
    )
    out["real_readiness"] = {
        "exchange_writes": 0,
        "private_authenticated": bool((out.get("private_read") or {}).get("private_read_enabled")),
        "requires_explicit_real_arm": True,
    }
    return out