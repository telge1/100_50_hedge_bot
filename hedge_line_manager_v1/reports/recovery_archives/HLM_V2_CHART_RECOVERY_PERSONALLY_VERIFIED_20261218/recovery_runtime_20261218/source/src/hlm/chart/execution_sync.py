"""Chart line edits ↔ trading execution (isolated harness)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from hlm.core.direction.profile import DirectionProfile
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.execution.integrated_trading_pipeline import IntegratedExecutionAttempt, IntegratedTradingExecutionPipeline
from hlm.execution.models import ExecutionOutcomePhase
from hlm.execution.trading_calculator_enrich import CalculatorEnrichment
from hlm.observability import ComponentId, log_decision

from .amend_routing import amend_action_for_hedge_line, cancel_action_for_hedge_line
from .commands import ChartLineWriteCommand, ChartLineWriteKind, ChartLineWriteOutcome
from .order_price_sync import (
    bind_confirmed_price_to_order_map,
    mark_cancel_ambiguous,
    reject_stale_confirmation,
)
from .writer import CentralChartLineManagerWriter


@dataclass
class ChartLineExecutionSynchronizer:
    writer: CentralChartLineManagerWriter = field(default_factory=CentralChartLineManagerWriter)
    pipeline: IntegratedTradingExecutionPipeline | None = None

    def sync_operator_price_edit(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
    ) -> tuple[ChartLineWriteOutcome, IntegratedExecutionAttempt | None]:
        write_out = self.writer.apply(command, preview=preview, session_doc=session_doc)
        if not write_out.ok or self.pipeline is None:
            return write_out, None
        ref = write_out.live_line_ref or command.live_line_ref or ""
        row = next((r for r in preview.get("action_lines") or [] if str(r.get("live_line_ref")) == ref), None)
        if row is None:
            return write_out, None
        hedge_action = str(row.get("hedge_action") or "")
        amend_action = amend_action_for_hedge_line(hedge_action)
        if not amend_action:
            return write_out, None
        omap = dict(session_doc.get("order_map") or {})
        binding = dict(omap.get(ref) or {})
        order_id = str(binding.get("order_id") or "").strip()
        if not order_id:
            return write_out, None
        if binding.get("pending_amend_ambiguous"):
            return write_out, IntegratedExecutionAttempt(
                operation_key=f"blocked:{ref}",
                action=amend_action or "",
                enrichment=CalculatorEnrichment(calculator_refs=()),
                transport_kind=None,
                skipped_reason="ambiguous_outcome_requires_rest_reconciliation",
            )
        edit_seq = int(row.get("operator_edit_seq") or 0)
        binding["pending_operator_edit_seq"] = edit_seq
        omap[ref] = binding
        session_doc["order_map"] = omap
        op_key = (
            f"{state_view.live_setup_id}:tg{state_view.trade_generation}:"
            f"{amend_action}:{ref}:seq{edit_seq}"
        )
        attempt = self.pipeline.dispatch_chart_line_amend(
            amend_action=amend_action,
            operation_key=op_key,
            order_id=order_id,
            order_link_id=str(binding.get("order_link_id") or ref),
            live_line_ref=ref,
            state_view=state_view,
            profile=profile,
            session_doc=session_doc,
            preview=preview,
        )
        if attempt.result and attempt.result.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS:
            binding["pending_amend_ambiguous"] = True
            omap[ref] = binding
            session_doc["order_map"] = omap
        log_decision(
            ComponentId.CHART,
            event_name="chart_line_execution_sync_amend",
            message="Chart line amend dispatched",
            decision="ok" if attempt.transport_kind else "skipped",
            inputs={"hedge_action": hedge_action, "amend_action": amend_action, "live_line_ref": ref},
            result={"transport": attempt.transport_kind, "skip": attempt.skipped_reason},
        )
        return write_out, attempt

    def sync_remove_line(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
    ) -> tuple[ChartLineWriteOutcome, IntegratedExecutionAttempt | None]:
        write_out = self.writer.apply(command, preview=preview, session_doc=session_doc)
        if not write_out.ok or not write_out.requires_exchange_cancel or self.pipeline is None:
            return write_out, None
        ref = write_out.live_line_ref or ""
        pending = dict((session_doc.get("chart_line_pending_removals") or {}).get(ref) or {})
        hedge_action = str(pending.get("hedge_action") or "")
        cancel_action = cancel_action_for_hedge_line(hedge_action) or "CLOSE_REST_CANCEL"
        op_key = f"{state_view.live_setup_id}:tg{state_view.trade_generation}:{cancel_action}:{ref}:remove"
        enrichment = CalculatorEnrichment(calculator_refs=(), order_link_id=ref)
        attempt = self.pipeline.dispatch_chart_line_cancel(
            cancel_action=cancel_action,
            operation_key=op_key,
            order_id=write_out.bound_order_id or "",
            order_link_id=ref,
            state_view=state_view,
            profile=profile,
            enrichment=enrichment,
        )
        return write_out, attempt

    def apply_rest_order_confirmation(
        self,
        *,
        live_line_ref: str,
        confirmed_price: str,
        operator_edit_seq: int,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
    ) -> bool:
        row = next(
            (r for r in preview.get("action_lines") or [] if str(r.get("live_line_ref")) == live_line_ref),
            None,
        )
        if row is None:
            return False
        line_seq = int(row.get("operator_edit_seq") or 0)
        if reject_stale_confirmation(
            line_operator_edit_seq=line_seq,
            confirmation_operator_edit_seq=operator_edit_seq,
        ):
            return False
        omap = dict(session_doc.get("order_map") or {})
        entry = dict(omap.get(live_line_ref) or {})
        rev = int(preview.get("revision") or 0)
        applied = bind_confirmed_price_to_order_map(
            entry,
            confirmed_price=confirmed_price,
            operator_edit_seq=operator_edit_seq,
            preview_revision=rev,
        )
        if applied:
            omap[live_line_ref] = entry
            session_doc["order_map"] = omap
        return applied

    def finalize_cancel_terminal(
        self,
        *,
        live_line_ref: str,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
    ) -> None:
        pending = dict(session_doc.get("chart_line_pending_removals") or {})
        pending.pop(live_line_ref, None)
        session_doc["chart_line_pending_removals"] = pending
        lines = [r for r in preview.get("action_lines") or [] if str(r.get("live_line_ref")) != live_line_ref]
        preview["action_lines"] = lines
        preview["revision"] = int(preview.get("revision") or 0) + 1
        omap = dict(session_doc.get("order_map") or {})
        omap.pop(live_line_ref, None)
        session_doc["order_map"] = omap