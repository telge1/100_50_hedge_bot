"""Pure combined break-even calculator (Decimal, P5A accounting convention)."""

from __future__ import annotations

import hashlib
from decimal import Decimal

from .models import BreakEvenAccountingInput, CombinedBreakEvenResult, DEFAULT_FEE_CLOSE

_ZERO = Decimal("0")
_EPS = Decimal("1e-12")


def net_pnl_at_price(
    price: Decimal,
    *,
    q_l: Decimal,
    q_s: Decimal,
    p_l: Decimal | None,
    p_s: Decimal | None,
    r_gross: Decimal,
    f_paid: Decimal,
    funding_net: Decimal,
    fee_close: Decimal = DEFAULT_FEE_CLOSE,
) -> Decimal:
    long_pnl = _ZERO
    if q_l > 0 and p_l is not None:
        long_pnl = q_l * (price - p_l)
    short_pnl = _ZERO
    if q_s > 0 and p_s is not None:
        short_pnl = q_s * (p_s - price)
    f_future = fee_close * (q_l + q_s) * price
    return (r_gross + long_pnl + short_pnl - f_paid - f_future + funding_net).quantize(Decimal("0.00000001"))


def combined_be_price(
    *,
    q_l: Decimal,
    q_s: Decimal,
    p_l: Decimal | None,
    p_s: Decimal | None,
    r_gross: Decimal,
    f_paid: Decimal,
    funding_net: Decimal,
    fee_close: Decimal = DEFAULT_FEE_CLOSE,
) -> tuple[Decimal | None, str | None]:
    if q_l <= 0 and q_s <= 0:
        return None, "no_open_positions"
    if q_l > 0 and p_l is None:
        return None, "missing_long_avg"
    ps_term = (q_s * p_s) if q_s > 0 and p_s is not None else _ZERO
    if q_s > 0 and p_s is None:
        return None, "missing_short_avg"
    num = (q_l * (p_l or _ZERO)) - ps_term - r_gross + f_paid - funding_net
    den = q_l - q_s - fee_close * (q_l + q_s)
    if abs(den) <= _EPS:
        return None, "denominator_near_zero"
    p_be = (num / den).quantize(Decimal("0.00000001"))
    if p_be <= 0:
        return None, "non_positive_be"
    return p_be, None


def _fmt_rev(value: Decimal | None) -> str:
    if value is None:
        return ""
    return format(value, "f")


def calculation_revision(acct: BreakEvenAccountingInput) -> str:
    """Fill-driven revision hash (mark snapshot must not affect BE price)."""
    h = hashlib.sha256()
    h.update(acct.ledger_revision.encode())
    h.update(_fmt_rev(acct.long_qty).encode())
    h.update(_fmt_rev(acct.short_qty).encode())
    h.update(_fmt_rev(acct.long_avg).encode())
    h.update(_fmt_rev(acct.short_avg).encode())
    h.update(_fmt_rev(acct.realized_gross_pnl).encode())
    h.update(_fmt_rev(acct.fees_paid).encode())
    h.update(_fmt_rev(acct.funding_net).encode())
    return h.hexdigest()[:20]


def compute_combined_break_even(
    acct: BreakEvenAccountingInput,
    *,
    mark_price: Decimal | None,
    calculated_at: str,
    fee_close: Decimal = DEFAULT_FEE_CLOSE,
) -> CombinedBreakEvenResult:
    if acct.accounting_status != "ok":
        return CombinedBreakEvenResult(
            price=None,
            calculation_status="unavailable",
            accounting_status=acct.accounting_status,
            calculation_revision="",
            calculated_at=calculated_at,
            fees_paid=None,
            fees_exit_at_be=None,
            realized_gross_pnl=None,
            funding_net=None,
            net_pnl_at_be=None,
            net_pnl_at_mark=None,
            reason="accounting_unavailable",
        )
    q_l = acct.long_qty
    q_s = acct.short_qty
    p_l = acct.long_avg
    p_s = acct.short_avg
    p_be, err = combined_be_price(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        r_gross=acct.realized_gross_pnl,
        f_paid=acct.fees_paid,
        funding_net=acct.funding_net,
        fee_close=fee_close,
    )
    rev = calculation_revision(acct)
    if p_be is None:
        return CombinedBreakEvenResult(
            price=None,
            calculation_status="unavailable",
            accounting_status="ok",
            calculation_revision=rev,
            calculated_at=calculated_at,
            fees_paid=acct.fees_paid,
            fees_exit_at_be=None,
            realized_gross_pnl=acct.realized_gross_pnl,
            funding_net=acct.funding_net,
            net_pnl_at_be=None,
            net_pnl_at_mark=None,
            reason=err,
        )
    net_be = net_pnl_at_price(
        p_be,
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        r_gross=acct.realized_gross_pnl,
        f_paid=acct.fees_paid,
        funding_net=acct.funding_net,
        fee_close=fee_close,
    )
    net_mark = None
    if mark_price is not None:
        net_mark = net_pnl_at_price(
            mark_price,
            q_l=q_l,
            q_s=q_s,
            p_l=p_l,
            p_s=p_s,
            r_gross=acct.realized_gross_pnl,
            f_paid=acct.fees_paid,
            funding_net=acct.funding_net,
            fee_close=fee_close,
        )
    f_exit = (fee_close * (q_l + q_s) * p_be).quantize(Decimal("0.00000001"))
    return CombinedBreakEvenResult(
        price=p_be,
        calculation_status="ok",
        accounting_status="ok",
        calculation_revision=rev,
        calculated_at=calculated_at,
        fees_paid=acct.fees_paid,
        fees_exit_at_be=f_exit,
        realized_gross_pnl=acct.realized_gross_pnl,
        funding_net=acct.funding_net,
        net_pnl_at_be=net_be,
        net_pnl_at_mark=net_mark,
        reason=None,
    )