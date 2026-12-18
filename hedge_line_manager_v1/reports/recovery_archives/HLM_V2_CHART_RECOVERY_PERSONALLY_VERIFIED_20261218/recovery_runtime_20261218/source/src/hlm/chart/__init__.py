"""Central Chart Line Manager foundation + harness write integration (Phase 4a.1–4a.2)."""

from .close_rest_binding import close_rest_trigger_from_executed_hedge, verify_close_rest_pre_rounding
from .commands import ChartLineWriteCommand, ChartLineWriteKind, ChartLineWriteOutcome
from .constants import ChartLineKind, HEDGE_ACTION_HEDGE_CLOSE_REST, HEDGE_ACTION_HEDGE_OPEN_50
from .contracts import mirrored_line_contracts
from .exchange_projection import ChartPricePrecision
from .foundation import CentralChartLineManagerFoundation, ChartLineFoundationRequest
from .exchange_state import HarnessExchangeOrderBook
from .execution_sync import ChartLineExecutionSynchronizer
from .lifecycle_events import ConfirmedFillEvent, ConfirmedFillKind
from .lifecycle_sync import AutomaticChartLifecycleSynchronizer, LifecycleSyncOutcome
from .integrated_harness import IntegratedChartLineHarness
from .reset import CentralChartLineManagerReset, ChartResetRequest, ChartResetOutcome
from .models import ChartLineFoundationOutcome, ChartLineRecord, ChartSessionScope, OrderMapBinding
from .preview_projection import binding_for_line_ref, chart_lines_from_preview
from .writer import CentralChartLineManagerWriter

__all__ = [
    "CentralChartLineManagerFoundation",
    "CentralChartLineManagerWriter",
    "ChartLineFoundationOutcome",
    "ChartLineFoundationRequest",
    "ChartLineKind",
    "ChartLineRecord",
    "ChartLineWriteCommand",
    "ChartLineWriteKind",
    "ChartLineWriteOutcome",
    "ChartPricePrecision",
    "ChartSessionScope",
    "HEDGE_ACTION_HEDGE_CLOSE_REST",
    "HEDGE_ACTION_HEDGE_OPEN_50",
    "AutomaticChartLifecycleSynchronizer",
    "ChartLineExecutionSynchronizer",
    "ConfirmedFillEvent",
    "ConfirmedFillKind",
    "HarnessExchangeOrderBook",
    "LifecycleSyncOutcome",
    "CentralChartLineManagerReset",
    "ChartResetOutcome",
    "ChartResetRequest",
    "IntegratedChartLineHarness",
    "OrderMapBinding",
    "binding_for_line_ref",
    "chart_lines_from_preview",
    "close_rest_trigger_from_executed_hedge",
    "mirrored_line_contracts",
    "verify_close_rest_pre_rounding",
]