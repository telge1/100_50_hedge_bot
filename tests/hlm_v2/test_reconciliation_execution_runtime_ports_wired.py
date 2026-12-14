"""Dashboard shims must wire reconciliation and execution runtime ports (no silent bypass)."""

from __future__ import annotations

from hlm.execution.execution_runtime_ports import execution_runtime_ports, execution_runtime_ports_ready
from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports_ready
from hlm.reconciliation.reconciliation_port_guard import (
    ReconciliationRuntimePortMissingError,
    require_ws_position_normalize_port,
)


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
    assert execution_runtime_ports_ready()
    assert resolve_long_position_for_hedge_tick is not None


def test_ws_normalize_port_missing_raises() -> None:
    from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports

    rec = reconciliation_runtime_ports()
    saved_norm = rec.normalize_ws_position_row
    rec.normalize_ws_position_row = None
    try:
        require_ws_position_normalize_port()
        raised = False
    except ReconciliationRuntimePortMissingError:
        raised = True
    finally:
        rec.normalize_ws_position_row = saved_norm
    assert raised