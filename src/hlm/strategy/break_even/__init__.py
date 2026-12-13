"""Dynamic combined break-even calculator (I/O-free)."""

from .calculator import (
    calculation_revision,
    combined_be_price,
    compute_combined_break_even,
    net_pnl_at_price,
)
from .models import (
    DEFAULT_FEE_CLOSE,
    BreakEvenAccountingInput,
    CombinedBreakEvenResult,
    HlmCombinedBeResult,
)

__all__ = [
    "DEFAULT_FEE_CLOSE",
    "BreakEvenAccountingInput",
    "CombinedBreakEvenResult",
    "HlmCombinedBeResult",
    "calculation_revision",
    "combined_be_price",
    "compute_combined_break_even",
    "net_pnl_at_price",
]