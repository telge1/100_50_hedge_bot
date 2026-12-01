"""Combined break-even engine (Decimal, P5A accounting convention)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .hlm_position_model_v1 import HlmPositionSnapshot
from .hlm_setup_ledger_v1 import HlmAccountingState

_FC = Decimal("0.00055")
_ZERO = Decimal("0")
_EPS = Decimal("1e-12")


@dataclass(frozen=True)
class HlmCombinedBeResult:
    price: Decimal | None
    calculation_status: str
    accounting_status: str
    calculation_revision: str
    calculated_at: str
    fees_paid: Decimal | None
    fees_exit_at_be: Decimal | None
    realized_gross_pnl: Decimal | None
    funding_net: Decimal | None
    net_pnl_at_be: Decimal | None
    net_pnl_at_mark: Decimal | None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "price": format(self.price, "f") if self.price is not None else None,
            "calculation_status": self.calculation_status,
            "accounting_status": self.accounting_status,
            "calculation_revision": self.calculation_revision,
            "calculated_at": self.calculated_at,
            "fees_paid": format(self.fees_paid, "f") if self.fees_paid is not None else None,
            "fees_exit_at_be": format(self.fees_exit_at_be, "f") if self.fees_exit_at_be is not None else None,
            "realized_gross_pnl": (
                format(self.realized_gross_pnl, "f") if self.realized_gross_pnl is not None else None
            ),
            "funding_net": format(self.funding_net, "f") if self.funding_net is not None else None,
            "net_pnl_at_be": format(self.net_pnl_at_be, "f") if self.net_pnl_at_be is not None else None,
            "net_pnl_at_mark": format(self.net_pnl_at_mark, "f") if self.net_pnl_at_mark is not None else None,
            "reason": self.reason,
        }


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
    fee_close: Decimal = _FC,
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
    fee_close: Decimal = _FC,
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


def _calc_revision(acct: HlmAccountingState, snap: HlmPositionSnapshot | None) -> str:
    # Fill-driven inputs only. The position snapshot clock changes on every mark
    # refresh and must not reset manually placed TP/SL.
    del snap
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


def compute_combined_be(
    acct: HlmAccountingState,
    snapshot: HlmPositionSnapshot | None,
    *,
    calculated_at: str,
) -> HlmCombinedBeResult:
    if acct.accounting_status != "ok":
        return HlmCombinedBeResult(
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
    )
    rev = _calc_revision(acct, snapshot)
    if p_be is None:
        return HlmCombinedBeResult(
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
    )
    mark = snapshot.mark_price if snapshot else None
    net_mark = None
    if mark is not None:
        net_mark = net_pnl_at_price(
            mark,
            q_l=q_l,
            q_s=q_s,
            p_l=p_l,
            p_s=p_s,
            r_gross=acct.realized_gross_pnl,
            f_paid=acct.fees_paid,
            funding_net=acct.funding_net,
        )
    f_exit = (_FC * (q_l + q_s) * p_be).quantize(Decimal("0.00000001"))
    return HlmCombinedBeResult(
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