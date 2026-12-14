"""Dashboard shims must wire reconciliation and execution runtime ports (no silent bypass)."""

from __future__ import annotations

from hlm.execution.execution_runtime_ports import execution_runtime_ports
from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports_ready


def test_reconciliation_runtime_ports_ready_after_dashboard_shim_import() -> None:
    from research_charts.hlm_position_authority_integration_v1 import (  # noqa: F401
        update_position_authority_from_reconcile,
    )

    assert reconciliation_runtime_ports_ready()


def test_execution_runtime_ports_wired_after_hedge_shim_import() -> None:
    from research_charts.hlm_hedge_cancel_position_confirm_v1 import (  # noqa: F401
        resolve_long_position_for_hedge_tick,
    )

    ports = execution_runtime_ports()
    assert ports.plan_open_hedge_cancels is not None
    assert ports.live_entry_ref is not None
    assert ports.sanitize_exchange_error is not None
    assert resolve_long_position_for_hedge_tick is not None