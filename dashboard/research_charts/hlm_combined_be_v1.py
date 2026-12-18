"""Combined break-even engine (Decimal, P5A accounting convention).

Authoritative implementation: ``hlm.strategy.break_even`` (Phase 1b.1 bridge).
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

# Private re-exports for legacy internal callers (e.g. hlm_expected_exit_pnl_v1).
_ZERO = Decimal("0")
_EPS = Decimal("1e-12")

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
if _SRC.is_dir():
    _src = str(_SRC)
    if _src not in sys.path:
        sys.path.insert(0, _src)

from hlm.strategy.break_even import (  # noqa: E402
    BreakEvenAccountingInput,
    CombinedBreakEvenResult as HlmCombinedBeResult,
    DEFAULT_FEE_CLOSE as _FC,
    combined_be_price,
    compute_combined_break_even,
    net_pnl_at_price,
)

if TYPE_CHECKING:
    from .hlm_position_model_v1 import HlmPositionSnapshot
    from .hlm_setup_ledger_v1 import HlmAccountingState


def _accounting_input(acct: HlmAccountingState) -> BreakEvenAccountingInput:
    return BreakEvenAccountingInput(
        accounting_status=acct.accounting_status,
        long_qty=acct.long_qty,
        long_avg=acct.long_avg,
        short_qty=acct.short_qty,
        short_avg=acct.short_avg,
        realized_gross_pnl=acct.realized_gross_pnl,
        fees_paid=acct.fees_paid,
        funding_net=acct.funding_net,
        ledger_revision=acct.ledger_revision,
    )


def compute_combined_be(
    acct: HlmAccountingState,
    snapshot: HlmPositionSnapshot | None,
    *,
    calculated_at: str,
) -> HlmCombinedBeResult:
    mark = snapshot.mark_price if snapshot else None
    return compute_combined_break_even(
        _accounting_input(acct),
        mark_price=mark,
        calculated_at=calculated_at,
    )


# Re-export primitives for existing import sites.
__all__ = [
    "HlmCombinedBeResult",
    "combined_be_price",
    "compute_combined_be",
    "net_pnl_at_price",
]