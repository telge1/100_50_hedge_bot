"""Human-readable exchange blocker lines for LIVE preview UI (display only)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

_ACTION_LABELS: dict[str, str] = {
    "main_long_open": "Long Entry",
    "hedge_open_50": "Hedge Open",
    "hedge_close_25": "Hedge Close 25%",
    "re_hedge_50": "Re-Hedge 50%",
    "hedge_close_rest": "Hedge Close Rest",
    "emergency_exit": "Emergency Exit",
}


def _fmt_usdt(v: Decimal) -> str:
    return format(v.quantize(Decimal("0.01")), "f")


def min_notional_blocker_detail_lines(preview: dict[str, Any] | None) -> list[str]:
    """Lines for MIN_NOTIONAL_OR_QTY_RULES (start-gated actions with below_min_notional)."""
    if not preview:
        return []
    pre = preview.get("exchange_preflight") or {}
    ref_raw = pre.get("reference_price")
    min_notional_raw = pre.get("min_notional_value")
    if min_notional_raw is None:
        for row in pre.get("lifecycle_checks") or []:
            if row.get("min_notional_value"):
                min_notional_raw = row.get("min_notional_value")
                break
    try:
        ref = Decimal(str(ref_raw or "0"))
    except (InvalidOperation, ValueError):
        ref = Decimal("0")
    try:
        min_notional = Decimal(str(min_notional_raw or "5"))
    except (InvalidOperation, ValueError):
        min_notional = Decimal("5")

    sym = str(preview.get("symbol") or "").upper()
    coin = sym.replace("USDT", "") if sym.endswith("USDT") else sym or "COIN"

    lines: list[str] = []
    for row in pre.get("lifecycle_checks") or []:
        if not row.get("blocks_start"):
            continue
        blockers = list(row.get("blockers") or [])
        if "below_min_notional" not in blockers:
            continue
        action = str(row.get("action") or "")
        label = _ACTION_LABELS.get(action, action or "Order")
        qty_s = str(row.get("qty") or "0")
        try:
            qty = Decimal(qty_s)
            notional = qty * ref if ref > 0 else Decimal("0")
            notional_s = _fmt_usdt(notional)
        except (InvalidOperation, ValueError):
            notional_s = "—"
            qty_s = row.get("qty") or "—"
        lines.append(
            f"{label}: {qty_s} {coin} · Notional: {notional_s} USDT · Minimum: {_fmt_usdt(min_notional)} USDT"
        )

    min_q0 = pre.get("min_planned_long_qty")
    if min_q0 and lines:
        ref_s = format(ref, "f") if ref > 0 else str(ref_raw or "—")
        lines.append(
            f"Rechnerische Mindest-Long-Menge: {min_q0} {coin} bei aktuellem Referenzpreis ({ref_s})."
        )
    return lines


def exchange_blocker_detail_lines(
    preview: dict[str, Any] | None,
    exchange_blockers: list[str] | None,
) -> list[str]:
    blockers = list(exchange_blockers or [])
    if "MIN_NOTIONAL_OR_QTY_RULES" in blockers:
        return min_notional_blocker_detail_lines(preview)
    return []