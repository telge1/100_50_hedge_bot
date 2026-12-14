"""Wire execution runtime ports for dashboard legacy import paths."""

from __future__ import annotations

from hlm.execution.execution_runtime_ports import install_execution_runtime_ports


def _wire_execution_runtime_ports() -> None:
    from .hlm_execution_trace_v1 import trace_position_cancel_assessment
    from .hlm_hedge_open_cancel_v1 import plan_open_hedge_cancels
    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from .hlm_live_entry_submit_v1 import sanitize_exchange_error
    from .hlm_direction_config_v1 import (
        DEFAULT_PRIMARY_SIDE,
        direction_profile_for_side,
        normalize_primary_side,
        primary_side_from_preview,
    )

    install_execution_runtime_ports(
        sanitize_exchange_error=sanitize_exchange_error,
        plan_open_hedge_cancels=plan_open_hedge_cancels,
        live_entry_ref=LIVE_ENTRY_REF,
        trace_position_cancel_assessment=trace_position_cancel_assessment,
        normalize_primary_side=normalize_primary_side,
        direction_profile_for_side=direction_profile_for_side,
        default_primary_side=DEFAULT_PRIMARY_SIDE,
        primary_side_from_preview=primary_side_from_preview,
    )


__all__ = ["_wire_execution_runtime_ports"]