"""Isolated harness: trading manager intents → calculators → safety → execution port."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from hlm.core.direction.profile import DirectionProfile
from hlm.core.models.session import TradingSessionView
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.core.trading_manager import CentralTradingManagerEvaluator, TradingDecisionRequest
from hlm.core.trading_manager.intents import TradingActionIntent
from .trading_calculator_enrich import CalculatorEnrichment, enrich_intent
from hlm.observability import ComponentId, log_decision
from hlm.safety import CentralSafetyPolicy, ExecutionAuthorizationCredential
from hlm.safety.credential_factory import credential_for_safety_request
from hlm.safety.models import AuthorizationContext
from hlm.safety.request_builders import (
    safety_request_from_amend,
    safety_request_from_cancel,
    safety_request_from_create,
)

from .direction_mapping import (
    build_amend_price,
    build_cancel,
    build_hedge_reduce_only_close,
    build_hedge_stop_market_open,
    build_primary_market_open,
    build_rehedge_trigger_amend,
)
from .models import (
    AmendOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    ExecutionOperationResult,
    ExecutionOutcomePhase,
    OperationIdentity,
    TradingStopRequest,
)
from .port import CentralExecutionPort
from .session import ExecutionSessionBinding
from hlm.safety.rejection_codes import AUTH_AMBIGUOUS_BLOCKS_RESUBMIT

_CREATE_ACTIONS = frozenset(
    {
        "MAIN_LONG_OPEN",
        "MAIN_SHORT_OPEN",
        "HEDGE_OPEN_50",
        "HEDGE_CLOSE_25",
        "RE_HEDGE_50",
        "HEDGE_CLOSE_REST",
    }
)
_AMEND_ACTIONS = frozenset(
    {"REHEDGE_QTY_AMEND", "CLOSE_REST_QTY_AMEND", "ORDER_TRIGGER_AMEND", "ENTRY_LIMIT_AMEND"}
)
_CANCEL_ACTIONS = frozenset({"CLOSE_REST_CANCEL", "OPENING_HEDGE_CANCEL"})
_TRADING_STOP_ACTIONS = frozenset({"DYNAMIC_BE_EXIT_SYNC"})


@dataclass(frozen=True, slots=True)
class IntegratedExecutionAttempt:
    operation_key: str
    action: str
    enrichment: CalculatorEnrichment
    transport_kind: str | None
    result: ExecutionOperationResult | None = None
    skipped_reason: str | None = None


@dataclass(frozen=True, slots=True)
class IntegratedTradingExecutionOutcome:
    decision_primary: str
    attempts: tuple[IntegratedExecutionAttempt, ...]
    executed_operation_keys: frozenset[str] = frozenset()
    calculator_invocations: tuple[str, ...] = ()


@dataclass
class IntegratedTradingExecutionPipeline:
    """Fake-exchange harness only — all creates/amends/cancels via ``CentralExecutionPort``."""

    trading_manager: CentralTradingManagerEvaluator = field(default_factory=CentralTradingManagerEvaluator)
    execution_port: CentralExecutionPort | None = None
    authorization_context: AuthorizationContext | None = None
    session_binding: ExecutionSessionBinding | None = None
    prior_executed_operation_keys: frozenset[str] = frozenset()
    pending_ambiguous_operation_keys: frozenset[str] = frozenset()

    def authorize_operations_after_reconciliation(self, operation_keys: frozenset[str]) -> None:
        """REST reconciliation confirmed outcome — close ambiguous state without resubmit."""
        pending = set(self.pending_ambiguous_operation_keys) - set(operation_keys)
        executed = set(self.prior_executed_operation_keys) | set(operation_keys)
        self.pending_ambiguous_operation_keys = frozenset(pending)
        self.prior_executed_operation_keys = frozenset(executed)

    def run_tick(
        self,
        *,
        state_view: CentralTradingStateView,
        session: TradingSessionView,
        profile: DirectionProfile,
        preview: Mapping[str, Any] | None = None,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> IntegratedTradingExecutionOutcome:
        if not state_view.decision_evidence_ready:
            return IntegratedTradingExecutionOutcome(
                decision_primary="WAIT",
                attempts=(),
                executed_operation_keys=self.prior_executed_operation_keys,
            )
        decision = self.trading_manager.decide(
            TradingDecisionRequest(
                state_view=state_view,
                session=session,
                direction_profile=profile,
                preview=preview,
                open_orders=open_orders,
                prior_operation_keys=self.prior_executed_operation_keys
                | self.pending_ambiguous_operation_keys,
            )
        )
        session_doc = session.legacy_mutable_copy()
        attempts: list[IntegratedExecutionAttempt] = []
        calc_refs: list[str] = []
        executed = set(self.prior_executed_operation_keys)

        for intent in decision.intents:
            enrichment = enrich_intent(
                intent,
                profile=profile,
                session_doc=session_doc,
                preview=preview,
            )
            calc_refs.extend(enrichment.calculator_refs)
            if enrichment.execution_blocked:
                attempts.append(
                    IntegratedExecutionAttempt(
                        operation_key=intent.operation_key,
                        action=intent.action,
                        enrichment=enrichment,
                        transport_kind=None,
                        skipped_reason=enrichment.block_reason,
                    )
                )
                continue
            if intent.operation_key in executed:
                attempts.append(
                    IntegratedExecutionAttempt(
                        operation_key=intent.operation_key,
                        action=intent.action,
                        enrichment=enrichment,
                        transport_kind=None,
                        skipped_reason="duplicate_logical_operation",
                    )
                )
                continue
            if intent.operation_key in self.pending_ambiguous_operation_keys:
                attempts.append(
                    IntegratedExecutionAttempt(
                        operation_key=intent.operation_key,
                        action=intent.action,
                        enrichment=enrichment,
                        transport_kind=None,
                        skipped_reason=AUTH_AMBIGUOUS_BLOCKS_RESUBMIT,
                    )
                )
                continue
            port = self.execution_port
            ctx = self.authorization_context
            if port is None or ctx is None:
                attempts.append(
                    IntegratedExecutionAttempt(
                        operation_key=intent.operation_key,
                        action=intent.action,
                        enrichment=enrichment,
                        transport_kind=None,
                        skipped_reason="execution_port_not_configured",
                    )
                )
                continue
            result, kind, skip = self._dispatch_intent(
                intent.action,
                operation_key=intent.operation_key,
                enrichment=enrichment,
                profile=profile,
                session_doc=session_doc,
                state_view=state_view,
                ctx=ctx,
                port=port,
            )
            attempts.append(
                IntegratedExecutionAttempt(
                    operation_key=intent.operation_key,
                    action=intent.action,
                    enrichment=enrichment,
                    transport_kind=kind,
                    result=result,
                    skipped_reason=skip,
                )
            )
            if result is not None and not result.authorization_rejection:
                if result.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS:
                    pending_ambiguous = set(self.pending_ambiguous_operation_keys)
                    pending_ambiguous.add(intent.operation_key)
                    self.pending_ambiguous_operation_keys = frozenset(pending_ambiguous)
                elif result.exchange_acknowledged or result.dry_run:
                    executed.add(intent.operation_key)
                    if intent.operation_key in self.pending_ambiguous_operation_keys:
                        pending_ambiguous = set(self.pending_ambiguous_operation_keys)
                        pending_ambiguous.discard(intent.operation_key)
                        self.pending_ambiguous_operation_keys = frozenset(pending_ambiguous)

        log_decision(
            ComponentId.TRADING_MANAGER,
            event_name="integrated_trading_pipeline_tick",
            message="Integrated trading pipeline completed",
            decision=decision.primary_action,
            inputs={"attempts": len(attempts)},
            result={"executed_keys": len(executed)},
        )
        executed_frozen = frozenset(executed)
        self.prior_executed_operation_keys = executed_frozen
        return IntegratedTradingExecutionOutcome(
            decision_primary=decision.primary_action,
            attempts=tuple(attempts),
            executed_operation_keys=executed_frozen,
            calculator_invocations=tuple(calc_refs),
        )

    def _dispatch_intent(
        self,
        action: str,
        *,
        operation_key: str,
        enrichment: CalculatorEnrichment,
        profile: DirectionProfile,
        session_doc: Mapping[str, Any],
        state_view: CentralTradingStateView,
        ctx: AuthorizationContext,
        port: CentralExecutionPort,
    ) -> tuple[ExecutionOperationResult | None, str | None, str | None]:
        sym = state_view.symbol.upper()
        ident = OperationIdentity.new(
            setup_id=state_view.live_setup_id,
            trade_generation=int(state_view.trade_generation) if str(state_view.trade_generation).isdigit() else None,
            order_link_id=enrichment.order_link_id,
            correlation_id=f"{state_view.correlation_id}:{operation_key}",
        )
        qty = enrichment.qty or "0"
        trig = enrichment.trigger_price or "0"

        if action in _CREATE_ACTIONS:
            req = self._build_create(action, profile, sym, qty, trig, ident, enrichment)
            if req is None:
                return None, None, "unsupported_create_action"
            cred = credential_for_safety_request(ctx, safety_request_from_create(req))
            return port.create_order(req, credential=cred), "create", None

        if action in _AMEND_ACTIONS:
            lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
            omap = dict(session_doc.get("order_map") or {})
            if action == "REHEDGE_QTY_AMEND":
                oid = str(lc.get("rehedge_order_id") or "")
                if not oid:
                    return None, None, "rehedge_amend_missing_order_id"
                req = build_rehedge_trigger_amend(
                    profile,
                    symbol=sym,
                    order_id=oid,
                    trigger_price=enrichment.trigger_price,
                    qty=qty if qty != "0" else None,
                    identity=ident,
                    order_link_id=enrichment.order_link_id,
                )
            elif action == "CLOSE_REST_QTY_AMEND":
                oid = str(lc.get("close_rest_order_id") or "")
                if not oid:
                    return None, None, "close_rest_amend_missing_order_id"
                req = build_rehedge_trigger_amend(
                    profile,
                    symbol=sym,
                    order_id=oid,
                    trigger_price=enrichment.trigger_price,
                    qty=qty if qty != "0" else None,
                    identity=ident,
                    order_link_id=enrichment.order_link_id,
                )
            elif action == "ORDER_TRIGGER_AMEND":
                hedge = dict(omap.get("hedge-50") or {})
                oid = str(hedge.get("order_id") or lc.get("hedge_order_id") or "")
                if not oid:
                    return None, None, "order_trigger_amend_missing_order_id"
                req = build_rehedge_trigger_amend(
                    profile,
                    symbol=sym,
                    order_id=oid,
                    trigger_price=enrichment.trigger_price,
                    identity=ident,
                    order_link_id=enrichment.order_link_id,
                )
            else:
                entry = dict(omap.get("live-entry") or omap.get("primary_entry") or {})
                oid = str(entry.get("order_id") or "")
                if not oid or not enrichment.limit_price:
                    return None, None, "entry_limit_amend_missing_order_or_price"
                req = build_amend_price(
                    profile,
                    symbol=sym,
                    order_id=oid,
                    price=enrichment.limit_price,
                    identity=ident,
                    order_link_id=enrichment.order_link_id,
                )
            cred = credential_for_safety_request(ctx, safety_request_from_amend(req))
            return port.amend_order(req, credential=cred), "amend", None

        if action in _TRADING_STOP_ACTIONS:
            return self._dispatch_dynamic_be_trading_stops(
                enrichment=enrichment,
                profile=profile,
                session_doc=session_doc,
                state_view=state_view,
                ctx=ctx,
                port=port,
                ident=ident,
            )

        if action in _CANCEL_ACTIONS:
            oid = self._cancel_order_id(action, session_doc)
            req = build_cancel(profile, symbol=sym, order_id=oid, identity=ident, order_link_id=enrichment.order_link_id)
            cred = credential_for_safety_request(ctx, safety_request_from_cancel(req))
            return port.cancel_order(req, credential=cred), "cancel", None

        return None, None, "no_transport_mapping"

    def _build_create(
        self,
        action: str,
        profile: DirectionProfile,
        sym: str,
        qty: str,
        trig: str,
        ident: OperationIdentity,
        enrichment: CalculatorEnrichment,
    ) -> CreateOrderRequest | None:
        link = enrichment.order_link_id
        if action in ("MAIN_LONG_OPEN", "MAIN_SHORT_OPEN"):
            return build_primary_market_open(
                profile,
                symbol=sym,
                qty=qty,
                identity=ident,
                order_link_id=link,
                exchange_evidence_confirmed=True,
            )
        if action == "HEDGE_OPEN_50":
            return build_hedge_stop_market_open(
                profile,
                symbol=sym,
                qty=qty,
                trigger_price=trig,
                identity=ident,
                order_link_id=link,
                exchange_evidence_confirmed=True,
            )
        if action in ("HEDGE_CLOSE_25", "HEDGE_CLOSE_REST"):
            return build_hedge_reduce_only_close(
                profile,
                symbol=sym,
                qty=qty,
                trigger_price=trig,
                identity=ident,
                order_link_id=link,
            )
        if action == "RE_HEDGE_50":
            return build_hedge_stop_market_open(
                profile,
                symbol=sym,
                qty=qty,
                trigger_price=trig,
                identity=ident,
                order_link_id=link,
                exchange_evidence_confirmed=True,
            )
        return None

    def _dispatch_dynamic_be_trading_stops(
        self,
        *,
        enrichment: CalculatorEnrichment,
        profile: DirectionProfile,
        session_doc: Mapping[str, Any],
        state_view: CentralTradingStateView,
        ctx: AuthorizationContext,
        port: CentralExecutionPort,
        ident: OperationIdentity,
    ) -> tuple[ExecutionOperationResult | None, str | None, str | None]:
        sym = state_view.symbol.upper()
        details = enrichment.details or {}
        long_tp = str(details.get("long_tp_price") or "")
        short_sl = str(details.get("short_sl_price") or "")
        acct = dict(session_doc.get("accounting") or {})
        long_q = float(acct.get("long_qty") or 0)
        short_q = float(acct.get("short_qty") or 0)
        last: ExecutionOperationResult | None = None
        from hlm.safety.request_builders import safety_request_from_trading_stop

        if long_q > 0 and long_tp:
            long_ident = OperationIdentity.new(
                setup_id=ident.setup_id,
                trade_generation=ident.trade_generation,
                order_link_id=ident.order_link_id,
                correlation_id=f"{ident.correlation_id}:be-long-tp",
            )
            req = TradingStopRequest(
                symbol=sym,
                position_idx=1,
                identity=long_ident,
                direction_profile=profile,
                take_profit=long_tp,
            )
            cred = credential_for_safety_request(ctx, safety_request_from_trading_stop(req))
            last = port.set_trading_stop(req, credential=cred)
        if short_q > 0 and short_sl:
            short_ident = OperationIdentity.new(
                setup_id=ident.setup_id,
                trade_generation=ident.trade_generation,
                order_link_id=ident.order_link_id,
                correlation_id=f"{ident.correlation_id}:be-short-sl",
            )
            req = TradingStopRequest(
                symbol=sym,
                position_idx=profile.hedge_position_idx,
                identity=short_ident,
                direction_profile=profile,
                stop_loss=short_sl,
            )
            cred = credential_for_safety_request(ctx, safety_request_from_trading_stop(req))
            last = port.set_trading_stop(req, credential=cred)
        if last is None:
            return None, None, "dynamic_be_no_trading_stop_legs"
        return last, "trading_stop", None

    def dispatch_chart_line_amend_with_enrichment(
        self,
        *,
        amend_action: str,
        operation_key: str,
        order_id: str,
        order_link_id: str,
        live_line_ref: str,
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
        session_doc: Mapping[str, Any],
        preview: Mapping[str, Any] | None,
        enrichment: CalculatorEnrichment,
    ) -> IntegratedExecutionAttempt:
        return self._dispatch_chart_line_amend_core(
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

    def dispatch_chart_line_amend(
        self,
        *,
        amend_action: str,
        operation_key: str,
        order_id: str,
        order_link_id: str,
        live_line_ref: str,
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
        session_doc: Mapping[str, Any],
        preview: Mapping[str, Any] | None,
    ) -> IntegratedExecutionAttempt:
        intent = TradingActionIntent(
            action=amend_action,
            action_id=f"chart-amend-{live_line_ref}",
            reason="chart_line_operator_edit",
            strategy_family="chart",
            operation_key=operation_key,
        )
        enrichment = enrich_intent(intent, profile=profile, session_doc=dict(session_doc), preview=preview)
        return self._dispatch_chart_line_amend_core(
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

    def _dispatch_chart_line_amend_core(
        self,
        *,
        amend_action: str,
        operation_key: str,
        order_id: str,
        order_link_id: str,
        live_line_ref: str,
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
        session_doc: Mapping[str, Any],
        preview: Mapping[str, Any] | None,
        enrichment: CalculatorEnrichment,
    ) -> IntegratedExecutionAttempt:
        if operation_key in self.prior_executed_operation_keys:
            return IntegratedExecutionAttempt(
                operation_key=operation_key,
                action=amend_action,
                enrichment=enrichment,
                transport_kind=None,
                skipped_reason="duplicate_logical_operation",
            )
        if operation_key in self.pending_ambiguous_operation_keys:
            return IntegratedExecutionAttempt(
                operation_key=operation_key,
                action=amend_action,
                enrichment=enrichment,
                transport_kind=None,
                skipped_reason=AUTH_AMBIGUOUS_BLOCKS_RESUBMIT,
            )
        ctx = self.authorization_context
        port = self.execution_port
        if ctx is None or port is None:
            return IntegratedExecutionAttempt(
                operation_key=operation_key,
                action=amend_action,
                enrichment=enrichment,
                transport_kind=None,
                skipped_reason="execution_port_not_configured",
            )
        if amend_action == "INITIAL_LONG_TP_TRADING_STOP":
            primary_tp = enrichment.trigger_price or enrichment.limit_price
            if not primary_tp and preview is not None:
                for row in preview.get("action_lines") or []:
                    if str(row.get("live_line_ref") or "") == live_line_ref:
                        primary_tp = str(row.get("trigger_price_exchange") or row.get("trigger_price_raw") or "").strip() or None
                        break
            if not primary_tp:
                return IntegratedExecutionAttempt(
                    operation_key=operation_key,
                    action=amend_action,
                    enrichment=enrichment,
                    transport_kind=None,
                    skipped_reason="initial_long_tp_price_missing",
                )
            ident = OperationIdentity.new(
                setup_id=state_view.live_setup_id,
                trade_generation=int(state_view.trade_generation)
                if str(state_view.trade_generation).isdigit()
                else None,
                order_link_id=order_link_id,
                correlation_id=f"{state_view.correlation_id}:{operation_key}",
            )
            from hlm.safety.request_builders import safety_request_from_trading_stop

            req = TradingStopRequest(
                symbol=state_view.symbol.upper(),
                position_idx=profile.primary_position_idx,
                identity=ident,
                direction_profile=profile,
                take_profit=primary_tp,
            )
            cred = credential_for_safety_request(ctx, safety_request_from_trading_stop(req))
            result = port.set_trading_stop(req, credential=cred)
            return IntegratedExecutionAttempt(
                operation_key=operation_key,
                action=amend_action,
                enrichment=enrichment,
                transport_kind="trading_stop",
                result=result,
            )
        # Chart-driven amend uses explicit exchange order id (not legacy omap aliases).
        session_with_oid = dict(session_doc)
        lc = dict(session_with_oid.get("hedge_lifecycle_p1hfg") or {})
        omap = dict(session_with_oid.get("order_map") or {})
        omap[live_line_ref] = {**(omap.get(live_line_ref) or {}), "order_id": order_id}
        if amend_action in ("REHEDGE_QTY_AMEND", "ORDER_TRIGGER_AMEND"):
            lc["rehedge_order_id" if amend_action == "REHEDGE_QTY_AMEND" else "hedge_order_id"] = order_id
        if amend_action == "CLOSE_REST_QTY_AMEND":
            lc["close_rest_order_id"] = order_id
        session_with_oid["hedge_lifecycle_p1hfg"] = lc
        session_with_oid["order_map"] = omap
        if amend_action == "ENTRY_LIMIT_AMEND":
            omap["live-entry"] = {"order_id": order_id, "live_line_ref": live_line_ref}
            omap["primary_entry"] = omap["live-entry"]
            session_with_oid["order_map"] = omap
        result, kind, skip = self._dispatch_intent(
            amend_action,
            operation_key=operation_key,
            enrichment=enrichment,
            profile=profile,
            session_doc=session_with_oid,
            state_view=state_view,
            ctx=ctx,
            port=port,
        )
        attempt = IntegratedExecutionAttempt(
            operation_key=operation_key,
            action=amend_action,
            enrichment=enrichment,
            transport_kind=kind,
            result=result,
            skipped_reason=skip,
        )
        if result is not None and result.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS:
            pending = set(self.pending_ambiguous_operation_keys)
            pending.add(operation_key)
            self.pending_ambiguous_operation_keys = frozenset(pending)
        elif result is not None and (result.exchange_acknowledged or result.dry_run):
            executed = set(self.prior_executed_operation_keys)
            executed.add(operation_key)
            self.prior_executed_operation_keys = frozenset(executed)
        return attempt

    def dispatch_chart_line_cancel(
        self,
        *,
        cancel_action: str,
        operation_key: str,
        order_id: str,
        order_link_id: str,
        state_view: CentralTradingStateView,
        profile: DirectionProfile,
        enrichment: CalculatorEnrichment,
    ) -> IntegratedExecutionAttempt:
        ctx = self.authorization_context
        port = self.execution_port
        if ctx is None or port is None or not order_id:
            return IntegratedExecutionAttempt(
                operation_key=operation_key,
                action=cancel_action,
                enrichment=enrichment,
                transport_kind=None,
                skipped_reason="execution_port_not_configured",
            )
        sym = state_view.symbol.upper()
        ident = OperationIdentity.new(
            setup_id=state_view.live_setup_id,
            trade_generation=int(state_view.trade_generation) if str(state_view.trade_generation).isdigit() else None,
            order_link_id=order_link_id,
            correlation_id=f"{state_view.correlation_id}:{operation_key}",
        )
        req = build_cancel(profile, symbol=sym, order_id=order_id, identity=ident, order_link_id=order_link_id)
        cred = credential_for_safety_request(ctx, safety_request_from_cancel(req))
        result = port.cancel_order(req, credential=cred)
        return IntegratedExecutionAttempt(
            operation_key=operation_key,
            action=cancel_action,
            enrichment=enrichment,
            transport_kind="cancel",
            result=result,
        )

    @staticmethod
    def _cancel_order_id(action: str, session_doc: Mapping[str, Any]) -> str | None:
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        if action == "CLOSE_REST_CANCEL":
            return str(lc.get("close_rest_order_id") or "") or None
        return None
