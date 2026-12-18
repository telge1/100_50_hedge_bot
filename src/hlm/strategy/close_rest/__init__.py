"""Close Rest strategy calculator (I/O-free qty/offset/trigger math)."""

from .calculator import (
    CLOSE_REST_OFFSET_SEMANTICS_LEGACY,
    CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
    DEFAULT_CLOSE_REST_OFFSET_DISPLAY,
    assess_close_rest_qty_eligibility,
    canonical_close_rest_offset_display,
    compute_close_rest_order_qty,
    compute_close_rest_trigger,
    effective_close_rest_offset_raw,
    format_close_rest_trigger_price,
    migrate_close_rest_offset_legacy,
    parse_close_rest_offset_from_strategy,
    parse_close_rest_offset_percent,
    round_close_rest_trigger_price,
)
from .models import CloseRestOffsetParseInput, CloseRestQtyInput, CloseRestTriggerInput

__all__ = [
    "CLOSE_REST_OFFSET_SEMANTICS_LEGACY",
    "CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2",
    "DEFAULT_CLOSE_REST_OFFSET_DISPLAY",
    "CloseRestOffsetParseInput",
    "CloseRestQtyInput",
    "CloseRestTriggerInput",
    "assess_close_rest_qty_eligibility",
    "canonical_close_rest_offset_display",
    "compute_close_rest_order_qty",
    "compute_close_rest_trigger",
    "effective_close_rest_offset_raw",
    "format_close_rest_trigger_price",
    "migrate_close_rest_offset_legacy",
    "parse_close_rest_offset_from_strategy",
    "parse_close_rest_offset_percent",
    "round_close_rest_trigger_price",
]