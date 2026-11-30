"""Projected net P&L at user-set Long TP / Short SL (Decimal, P5A fee model)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import _FC, _ZERO
_D2 = Decimal("0.01")
_D4 = Decimal("0.0001")
_D8 = Decimal("0.00000001")


def _dec(v: Any) -> Decimal | None:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def exit_closing_fees(
    *,
    q_l: Decimal,
    q_s: Decimal,
    long_exit: Decimal,
    short_exit: Decimal | None,
    fee_close: Decimal = _FC,
) -> Decimal:
    long_term = q_l * long_exit if q_l > 0 else _ZERO
    short_term = _ZERO
    if q_s > 0 and short_exit is not None:
        short_term = q_s * short_exit
    return (fee_close * (long_term + short_term)).quantize(_D8)


def leg_exit_pnls(
    *,
    q_l: Decimal,
    q_s: Decimal,
    p_l: Decimal | None,
    p_s: Decimal | None,
    long_exit: Decimal,
    short_exit: Decimal | None,
) -> tuple[Decimal, Decimal]:
    long_pnl = _ZERO
    if q_l > 0 and p_l is not None:
        long_pnl = q_l * (long_exit - p_l)
    short_pnl = _ZERO
    if q_s > 0 and p_s is not None and short_exit is not None:
        short_pnl = q_s * (p_s - short_exit)
    return long_pnl.quantize(_D8), short_pnl.quantize(_D8)


def expected_net_pnl_at_exits(
    *,
    q_l: Decimal,
    q_s: Decimal,
    p_l: Decimal | None,
    p_s: Decimal | None,
    long_exit: Decimal,
    short_exit: Decimal | None,
    r_gross: Decimal,
    f_paid: Decimal,
    funding_net: Decimal,
    fee_close: Decimal = _FC,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    long_pnl, short_pnl = leg_exit_pnls(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=long_exit,
        short_exit=short_exit,
    )
    f_exit = exit_closing_fees(
        q_l=q_l, q_s=q_s, long_exit=long_exit, short_exit=short_exit, fee_close=fee_close
    )
    net = (r_gross + long_pnl + short_pnl - f_paid - f_exit + funding_net).quantize(_D8)
    return long_pnl, short_pnl, f_exit, net


def expected_net_pct_of_long_notional(net: Decimal, q_l: Decimal, p_l: Decimal | None) -> Decimal | None:
    if q_l <= 0 or p_l is None or p_l <= 0:
        return None
    base = q_l * p_l
    if base <= 0:
        return None
    return ((net / base) * Decimal("100")).quantize(_D2)


def enrich_status_with_expected_exit_pnl(status: dict[str, Any]) -> dict[str, Any]:
    """Attach pnl.expected_exit_* from accounting + exit_levels (no exchange calls)."""
    out = dict(status)
    ex = out.get("exit_levels") or {}
    acct_raw = out.get("accounting") or {}
    be = out.get("combined_be") or {}
    if str(ex.get("exit_status") or "") == "unavailable" or str(be.get("calculation_status") or "") != "ok":
        return out

    long_tp = _dec(ex.get("long_tp_price"))
    if long_tp is None:
        return out

    short_sl = _dec(ex.get("short_sl_price"))
    if str(acct_raw.get("accounting_status") or "") != "ok":
        return out
    q_l = _dec(acct_raw.get("long_qty")) or _ZERO
    q_s = _dec(acct_raw.get("short_qty")) or _ZERO
    p_l = _dec(acct_raw.get("long_avg"))
    p_s = _dec(acct_raw.get("short_avg"))
    r_gross = _dec(acct_raw.get("realized_gross_pnl")) or _ZERO
    f_paid = _dec(acct_raw.get("fees_paid")) or _ZERO
    funding_net = _dec(acct_raw.get("funding_net")) or _ZERO

    long_pnl, short_pnl, f_exit, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=long_tp,
        short_exit=short_sl,
        r_gross=r_gross,
        f_paid=f_paid,
        funding_net=funding_net,
    )
    f_total = (f_paid + f_exit).quantize(_D8)
    pct = expected_net_pct_of_long_notional(net, q_l, p_l)

    pnl = dict(out.get("pnl") or {})
    block = {
        "disclaimer": "SIMULATION",
        "long_exit_pnl": format(long_pnl, "f"),
        "short_exit_pnl": format(short_pnl, "f"),
        "fees_paid": format(f_paid, "f"),
        "fees_exit_expected": format(f_exit, "f"),
        "fees_total": format(f_total, "f"),
        "expected_net_pnl": format(net, "f"),
        "expected_net_pct_long_notional": format(pct, "f") if pct is not None else None,
        "pct_basis_label": "long_entry_notional",
    }
    pnl["expected_exit"] = block
    out["pnl"] = pnl
    return out