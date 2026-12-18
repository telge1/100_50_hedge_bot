"""Automatic chart-line projections from confirmed fills (harness)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from hlm.core.direction.profile import DirectionProfile
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.execution.integrated_trading_pipeline import IntegratedExecutionAttempt
from hlm.execution.trading_calculator_enrich import CalculatorEnrichment, enrich_intent
from hlm.observability import ComponentId, log_decision
from hlm.strategy.rehedge import RequiredRehedgeQtyInput, compute_required_rehedge_qty

from .commands import ChartLineWriteCommand, ChartLineWriteKind
from .constants import (
    HEDGE_ACTION_HEDGE_CLOSE_REST,
    HEDGE_ACTION_HEDGE_OPEN_50,
    HEDGE_ACTION_RE_HEDGE_50,
)
from .exchange_projection import ChartPricePrecision
from .exchange_state import HarnessExchangeOrderBook
from .execution_sync import ChartLineExecutionSynchronizer
from .integrated_harness import IntegratedChartLineHarness, hedge_fill_price_for_binding
from .lifecycle_events import ConfirmedFillEvent, ConfirmedFillKind
from .models import ChartSessionScope
from .reset import CentralChartLineManagerReset

_QTY_STEP = Decimal("1")


@dataclass
class LifecycleSyncOutcome:
    applied: bool
    blockers: tuple[str, ...] = ()
    projections: tuple[str, ...] = ()
    execution_attempts: tuple[IntegratedExecutionAttempt, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AutomaticChartLifecycleSynchronizer:
    harness: IntegratedChartLineHarness = field(default_factory=IntegratedChartLineHarness)
    execution_sync: ChartLineExecutionSynchronizer = field(default_factory=ChartLineExecutionSynchronizer)
    exchange_book: HarnessExchangeOrderBook = field(default_factory=HarnessExchangeOrderBook)

    def __post_init__(self) -> None:
        if self.execution_sync.writer is not self.harness.line_writer:
            self.execution_sync.writer = self.harness.line_writer

    def on_confirmed_fill(
        self,
        event: ConfirmedFillEvent,
        *,
        scope: ChartSessionScope,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
        precision: ChartPricePrecision,
    ) -> LifecycleSyncOutcome:
        if str(event.live_setup_id) != scope.live_setup_id:
            return LifecycleSyncOutcome(applied=False, blockers=("fill_live_setup_mismatch",))
        if str(event.trade_generation) != str(scope.trade_generation):
            return LifecycleSyncOutcome(applied=False, blockers=("fill_trade_generation_mismatch",))
        if event.kind == ConfirmedFillKind.HEDGE_OPEN_FILL:
            return self._hedge_open_fill(event, scope=scope, preview=preview, session_doc=session_doc, profile=profile, precision=precision)
        if event.kind == ConfirmedFillKind.PARTIAL_TP_FILL:
            return self._lifecycle_only(event, session_doc=session_doc, patch={"tp_state": "TP_FILLED", "first_tp_done": True}, tag="partial_tp")
        if event.kind == ConfirmedFillKind.CLOSE_REST_FILL:
            return self._close_rest_fill(
                event,
                scope=scope,
                preview=preview,
                session_doc=session_doc,
                state_view=state_view,
                profile=profile,
            )
        if event.kind == ConfirmedFillKind.RE_HEDGE_FILL:
            return self._lifecycle_only(
                event,
                session_doc=session_doc,
                patch={"rehedge_state": "REHEDGE_FILLED"},
                tag="re_hedge_fill",
            )
        if event.kind == ConfirmedFillKind.DYNAMIC_BE_RECALC:
            return self._dynamic_be(event, scope=scope, preview=preview, session_doc=session_doc, state_view=state_view, profile=profile)
        if event.kind == ConfirmedFillKind.PRIMARY_ENTRY_FILL:
            return self._lifecycle_only(event, session_doc=session_doc, patch={"entry_fill_confirmed": True}, tag="primary_fill")
        if event.kind == ConfirmedFillKind.FINAL_EXIT_FILL:
            return self._lifecycle_only(event, session_doc=session_doc, patch={"final_exit_confirmed": True}, tag="final_exit")
        return LifecycleSyncOutcome(applied=False, blockers=("unknown_fill_kind",))

    def _lifecycle_only(
        self,
        event: ConfirmedFillEvent,
        *,
        session_doc: dict[str, Any],
        patch: dict[str, Any],
        tag: str,
    ) -> LifecycleSyncOutcome:
        out = self.harness.line_writer.apply(
            ChartLineWriteCommand(
                kind=ChartLineWriteKind.UPDATE_LIFECYCLE_PROJECTION,
                scope=ChartSessionScope(
                    symbol=session_doc.get("symbol", "DOGEUSDT"),
                    live_setup_id=event.live_setup_id,
                    trade_generation=event.trade_generation,
                    primary_side=session_doc.get("primary_side", "long"),
                ),
                lifecycle_patch=patch,
                internal_projection=True,
            ),
            preview={"symbol": session_doc.get("symbol", "DOGEUSDT"), "live_setup_id": event.live_setup_id, "revision": 1},
            session_doc=session_doc,
        )
        self._log_fill(event, tag, out.ok)
        return LifecycleSyncOutcome(applied=out.ok, projections=(tag,), blockers=out.blockers)

    def _hedge_open_fill(
        self,
        event: ConfirmedFillEvent,
        *,
        scope: ChartSessionScope,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        profile: DirectionProfile,
        precision: ChartPricePrecision,
    ) -> LifecycleSyncOutcome:
        px = event.executed_price or hedge_fill_price_for_binding(session_doc, preview)
        if not px:
            return LifecycleSyncOutcome(applied=False, blockers=("hedge_fill_price_missing",))
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc["hedge_fill_price"] = px
        lc["hedge_state"] = "HEDGE_FILLED"
        session_doc["hedge_lifecycle_p1hfg"] = lc
        offset = event.signed_close_rest_offset_pct
        if not offset:
            return LifecycleSyncOutcome(applied=False, blockers=("close_rest_offset_required",))
        cr_row = self._line_row(preview, HEDGE_ACTION_HEDGE_CLOSE_REST)
        if cr_row and self._operator_newer_than_fill(cr_row, event):
            self._log_fill(event, "hedge_open_skip_cr_operator_newer", True)
            return LifecycleSyncOutcome(applied=True, projections=("hedge_open_fill",), blockers=())
        proj = self.harness.project_close_rest_after_hedge_fill(
            scope=scope,
            preview=preview,
            session_doc=session_doc,
            hedge_executed_price=px,
            signed_offset_pct=offset,
            precision=precision,
            profile=profile,
        )
        if event.order_id and event.live_line_ref:
            self.harness.line_writer.apply(
                ChartLineWriteCommand(
                    kind=ChartLineWriteKind.BIND_CONFIRMED_ORDER,
                    scope=scope,
                    live_line_ref=event.live_line_ref,
                    hedge_action=HEDGE_ACTION_HEDGE_OPEN_50,
                    order_id=event.order_id,
                    order_link_id=event.order_link_id,
                    internal_projection=True,
                ),
                preview=preview,
                session_doc=session_doc,
            )
            self.exchange_book.upsert(
                event.order_id,
                qty=event.executed_qty,
                trigger_price=px,
                order_link_id=event.order_link_id,
                live_line_ref=event.live_line_ref,
            )
        self._log_fill(event, "hedge_open_fill", proj["write"].ok)
        return LifecycleSyncOutcome(
            applied=proj["write"].ok,
            projections=("hedge_open_fill", "close_rest_calculated"),
            details={"close_rest_exchange": proj["calculator"].get("trigger_price_exchange")},
        )

    def _close_rest_fill(
        self,
        event: ConfirmedFillEvent,
        *,
        scope: ChartSessionScope,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
    ) -> LifecycleSyncOutcome:
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc["close_rest_state"] = "CLOSE_REST_FILLED"
        lc["close_rest_done"] = True
        session_doc["hedge_lifecycle_p1hfg"] = lc
        attempts: list[IntegratedExecutionAttempt] = []
        rh_ref = self._line_ref(preview, HEDGE_ACTION_RE_HEDGE_50)
        omap = dict(session_doc.get("order_map") or {})
        binding = dict(omap.get(rh_ref) or {}) if rh_ref else {}
        oid = str(binding.get("order_id") or lc.get("rehedge_order_id") or "")
        link = str(binding.get("order_link_id") or rh_ref or "")
        if oid and rh_ref:
            acct = dict(session_doc.get("accounting") or {})
            long_q = Decimal(str(acct.get("long_qty") or "0"))
            short_q = Decimal(str(acct.get("short_qty") or "0"))
            req = compute_required_rehedge_qty(
                RequiredRehedgeQtyInput(
                    long_qty=long_q,
                    short_qty=short_q,
                    pending_other_open=Decimal("0"),
                    qty_step=_QTY_STEP,
                    primary_side=profile.primary_position_side,
                )
            )
            new_qty = format(req.get("qty") or Decimal("0"), "f")
            row = self._line_row(preview, HEDGE_ACTION_RE_HEDGE_50)
            trigger = str((row or {}).get("trigger_price_exchange") or (row or {}).get("operator_requested_price") or "")
            before = self.exchange_book.get(oid)
            old_qty = str((before or {}).get("qty") or "125")
            if new_qty != old_qty and new_qty != "0":
                op_key = (
                    f"{scope.live_setup_id}:tg{scope.trade_generation}:"
                    f"REHEDGE_QTY_AMEND:{rh_ref}:fill{event.fill_seq}"
                )
                enrichment = CalculatorEnrichment(
                    calculator_refs=("compute_required_rehedge_qty",),
                    qty=new_qty,
                    trigger_price=trigger or None,
                    order_link_id=rh_ref,
                )
                if self.execution_sync.pipeline:
                    attempt = self._dispatch_qty_amend(
                        amend_action="REHEDGE_QTY_AMEND",
                        operation_key=op_key,
                        order_id=oid,
                        order_link_id=link,
                        live_line_ref=rh_ref,
                        state_view=state_view,
                        profile=profile,
                        session_doc=session_doc,
                        preview=preview,
                        enrichment=enrichment,
                    )
                    attempts.append(attempt)
                    self.exchange_book.apply_amend(oid, qty=new_qty)
                    if row is not None:
                        row["projected_qty"] = new_qty
                        assert str(row.get("trigger_price_exchange") or row.get("operator_requested_price") or "") == trigger or not trigger
        self._log_fill(event, "close_rest_fill", True)
        return LifecycleSyncOutcome(
            applied=True,
            projections=("close_rest_fill", "rehedge_qty_amend"),
            execution_attempts=tuple(attempts),
        )

    def _dynamic_be(
        self,
        event: ConfirmedFillEvent,
        *,
        scope: ChartSessionScope,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
    ) -> LifecycleSyncOutcome:
        attempts: list[IntegratedExecutionAttempt] = []
        if self.harness.trading_pipeline or self.execution_sync.pipeline:
            pipe = self.harness.trading_pipeline or self.execution_sync.pipeline
            from hlm.core.models.session import TradingSessionView

            out = pipe.run_tick(
                state_view=state_view,
                session=TradingSessionView.from_mapping(session_doc),
                profile=profile,
                preview=preview,
            )
            if out:
                attempts.extend(a for a in out.attempts if a.transport_kind == "trading_stop")
        self._log_fill(event, "dynamic_be", True)
        return LifecycleSyncOutcome(applied=True, projections=("dynamic_be_recalc",), execution_attempts=tuple(attempts))

    def _dispatch_qty_amend(
        self,
        *,
        amend_action: str,
        operation_key: str,
        order_id: str,
        order_link_id: str,
        live_line_ref: str,
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
        session_doc: dict[str, Any],
        preview: dict[str, Any],
        enrichment: CalculatorEnrichment,
    ) -> IntegratedExecutionAttempt:
        pipe = self.execution_sync.pipeline
        if pipe is None:
            return IntegratedExecutionAttempt(
                operation_key=operation_key,
                action=amend_action,
                enrichment=enrichment,
                transport_kind=None,
                skipped_reason="execution_port_not_configured",
            )
        return pipe.dispatch_chart_line_amend_with_enrichment(
            amend_action=amend_action,
            operation_key=operation_key,
            order_id=order_id,
            order_link_id=order_link_id,
            live_line_ref=live_line_ref,
            state_view=state_view,
            profile=profile,
            session_doc=session_doc,
            preview=preview,
            enrichment=enrichment,
        )

    def apply_stale_fill_after_reset(
        self,
        event: ConfirmedFillEvent,
        *,
        scope: ChartSessionScope,
        preview: dict[str, Any] | None,
        reset_watermark: int,
    ) -> str | None:
        reset = CentralChartLineManagerReset()
        if preview is None:
            return "stale_fill_preview_missing"
        return reset.reject_stale_preview_rehydrate(
            scope=scope,
            current_watermark=reset_watermark,
            incoming_preview={
                "live_setup_id": event.live_setup_id,
                "revision": int(preview.get("revision") or 0),
                "action_lines": preview.get("action_lines") or [],
            },
        )

    @staticmethod
    def _line_row(preview: dict[str, Any], hedge_action: str) -> dict[str, Any] | None:
        for row in preview.get("action_lines") or []:
            if str(row.get("hedge_action") or "") == hedge_action:
                return row
        return None

    @staticmethod
    def _line_ref(preview: dict[str, Any], hedge_action: str) -> str | None:
        row = AutomaticChartLifecycleSynchronizer._line_row(preview, hedge_action)
        return str(row.get("live_line_ref") or "").strip() or None if row else None

    @staticmethod
    def _operator_newer_than_fill(row: dict[str, Any], event: ConfirmedFillEvent) -> bool:
        return int(row.get("operator_edit_seq") or 0) > event.fill_seq

    def _log_fill(self, event: ConfirmedFillEvent, tag: str, ok: bool) -> None:
        log_decision(
            ComponentId.CHART,
            event_name="chart_lifecycle_fill_projection",
            message=tag,
            decision="ok" if ok else "blocked",
            inputs={
                "kind": event.kind.value,
                "correlation_id": event.correlation_id,
                "trade_generation": str(event.trade_generation),
                "live_setup_id": event.live_setup_id,
            },
            result={"tag": tag},
        )