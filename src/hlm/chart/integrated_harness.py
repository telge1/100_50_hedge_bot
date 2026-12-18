"""Isolated harness: chart line writes + trading pipeline (no direct exchange egress)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from hlm.core.direction.profile import DirectionProfile
from hlm.core.models.session import TradingSessionView
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.execution.integrated_trading_pipeline import IntegratedTradingExecutionOutcome, IntegratedTradingExecutionPipeline

from .close_rest_binding import close_rest_trigger_from_executed_hedge
from .commands import ChartLineWriteCommand, ChartLineWriteKind
from .constants import HEDGE_ACTION_HEDGE_CLOSE_REST, HEDGE_ACTION_HEDGE_OPEN_50
from .contracts import mirrored_line_contracts
from .exchange_projection import ChartPricePrecision
from .models import ChartSessionScope
from .writer import CentralChartLineManagerWriter


@dataclass
class IntegratedChartLineHarness:
    """Apply line mutations then delegate execution to ``IntegratedTradingExecutionPipeline``."""

    line_writer: CentralChartLineManagerWriter = field(default_factory=CentralChartLineManagerWriter)
    trading_pipeline: IntegratedTradingExecutionPipeline | None = None

    def project_close_rest_after_hedge_fill(
        self,
        *,
        scope: ChartSessionScope,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        hedge_executed_price: str,
        signed_offset_pct: str,
        precision: ChartPricePrecision,
        profile: DirectionProfile,
        expected_preview_revision: int | None = None,
    ) -> dict[str, Any]:
        cr_spec = next(s for s in mirrored_line_contracts(profile) if s.hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST)
        cmd = ChartLineWriteCommand(
            kind=ChartLineWriteKind.UPDATE_CALCULATED_LINE,
            scope=scope,
            expected_preview_revision=None,
            hedge_action=HEDGE_ACTION_HEDGE_CLOSE_REST,
            trigger_direction=cr_spec.trigger_direction,
            hedge_executed_price=hedge_executed_price,
            close_rest_signed_offset_pct=signed_offset_pct,
            precision=precision,
            internal_projection=True,
        )
        out = self.line_writer.apply(cmd, preview=preview, session_doc=session_doc)
        calc = close_rest_trigger_from_executed_hedge(
            hedge_executed_price=hedge_executed_price,
            signed_offset_pct=signed_offset_pct,
            precision=precision,
        )
        return {"write": out, "calculator": calc}

    def run_trading_tick(
        self,
        *,
        state_view: CentralTradingStateView,
        session: TradingSessionView,
        profile: DirectionProfile,
        preview: Mapping[str, Any] | None,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> IntegratedTradingExecutionOutcome | None:
        if self.trading_pipeline is None:
            return None
        return self.trading_pipeline.run_tick(
            state_view=state_view,
            session=session,
            profile=profile,
            preview=preview,
            open_orders=open_orders,
        )

def hedge_fill_price_for_binding(session_doc: Mapping[str, Any], preview: Mapping[str, Any]) -> str | None:
    """Prefer session-confirmed hedge fill, else preview hedge open line exchange price."""
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    for key in ("hedge_avg_entry_price", "hedge_fill_price", "confirmed_hedge_entry_price"):
        val = lc.get(key)
        if val not in (None, ""):
            return str(val)
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == HEDGE_ACTION_HEDGE_OPEN_50:
            px = row.get("trigger_price_exchange") or row.get("trigger_price_raw")
            if px not in (None, ""):
                return str(px)
    return None