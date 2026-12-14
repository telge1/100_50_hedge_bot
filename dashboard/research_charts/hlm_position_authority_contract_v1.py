"""Strategy adapter onto canonical Position Authority (legacy import path)."""

from __future__ import annotations

from hlm.execution.hedge_position_confirm import (  # noqa: F401
    resolve_long_position_for_hedge_tick,
    resolve_short_position_for_hedge_tick,
)
from hlm.execution.primary_hedge_position_contract import (  # noqa: F401
    SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED,
    resolve_primary_position_for_hedge_tick,
)

from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports

_wire_execution_runtime_ports()

__all__ = [
    "SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED",
    "resolve_long_position_for_hedge_tick",
    "resolve_primary_position_for_hedge_tick",
    "resolve_short_position_for_hedge_tick",
]