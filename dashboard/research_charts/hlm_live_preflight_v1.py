"""Read-only Bybit preflight for REAL readiness (no position opens)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders, fetch_positions, private_read_status
from .hlm_hedge_targets_v1 import initial_hedge_qty, partial_close_25_qty
from .hlm_instrument_precision_v1 import get_instrument_meta
from .hlm_live_qty_state_v1 import resolve_action_qty
from .hlm_live_exchange_snapshot_v1 import fixture_snapshot


def _min_planned_qty_for_hedge_actions(symbol: str, *, variant: str = "B") -> dict[str, Any]:
    meta = get_instrument_meta(symbol.upper(), allow_fetch=False)
    step = Decimal(str((meta or {}).get("qty_step") or "1"))
    min_q = Decimal(str((meta or {}).get("min_order_qty") or step))
    q = max(min_q, step)
    while q <= Decimal("1000000000"):
        snap = fixture_snapshot(symbol=symbol, planned_q0=q, variant=variant, long_qty=q, short_qty=Decimal("0"))
        h50 = resolve_action_qty(hedge_action="hedge_open_50", trigger_direction="down", snap=snap)
        h25 = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="down", snap=snap)
        half = initial_hedge_qty(q, step=step)
        part = partial_close_25_qty(q, step=step)
        if h50.ok and h25.ok and half >= min_q and part >= min_q:
            return {
                "ok": True,
                "min_planned_long_qty": format(q, "f"),
                "hedge_50_qty": format(half, "f"),
                "close_25_qty": format(part, "f"),
                "qty_step": format(step, "f"),
                "min_order_qty": format(min_q, "f"),
            }
        q += step
    return {"ok": False, "error": "could_not_satisfy_min_actions"}


def build_real_preflight(*, symbol: str, planned_long_qty: str | None = None) -> dict[str, Any]:
    sym = symbol.upper()
    out: dict[str, Any] = {
        "ok": True,
        "symbol": sym,
        "read_only": True,
        "actual_exchange_writes": 0,
        "private_read": None,
        "positions": None,
        "open_orders": None,
        "min_qty_analysis": _min_planned_qty_for_hedge_actions(symbol),
        "blockers": [],
    }
    try:
        out["private_read"] = private_read_status()
    except HlmPrivateReadBlocked as exc:
        out["blockers"].append(f"private_read:{exc}")
    try:
        out["positions"] = fetch_positions(sym)
    except HlmPrivateReadBlocked:
        pass
    try:
        out["open_orders"] = fetch_open_orders(sym)
    except HlmPrivateReadBlocked:
        pass
    long_on_exchange: Decimal | None = None
    if isinstance(out.get("positions"), dict) and out["positions"].get("ok"):
        for row in out["positions"].get("long") or []:
            sz = Decimal(str(row.get("size") or "0"))
            if sz > 0:
                long_on_exchange = sz
    if long_on_exchange is not None:
        out["existing_long"] = format(long_on_exchange, "f")
        out["adopt_variant_b_available"] = True
        min_a = out.get("min_qty_analysis") or {}
        if min_a.get("ok"):
            out["adopt_qty_ok"] = long_on_exchange >= Decimal(str(min_a.get("min_planned_long_qty") or "0"))
    if planned_long_qty:
        try:
            pq = Decimal(str(planned_long_qty))
            if pq > 0:
                snap = fixture_snapshot(symbol=symbol, planned_q0=pq, variant="B", long_qty=pq, short_qty=Decimal("0"))
                r = resolve_action_qty(hedge_action="hedge_open_50", trigger_direction="down", snap=snap)
                out["planned_qty_checks"] = {"hedge_open_50_ok": r.ok, "hedge_open_50_qty": format(r.qty, "f"), "rule": r.rule}
                half = Decimal(str(out.get("min_qty_analysis", {}).get("hedge_50_qty") or "0"))
                emer = half * 2
                out["margin_notes"] = {
                    "planned_long_qty": format(pq, "f"),
                    "normal_hedge_50_qty": format(half, "f"),
                    "emergency_hedge_estimate_qty": format(emer, "f"),
                    "hint": "verify wallet margin manually before REAL START",
                }
        except Exception as exc:
            out["blockers"].append(f"planned_qty:{exc}")
    out["ok"] = not out["blockers"] or out["private_read"] is not None
    return out