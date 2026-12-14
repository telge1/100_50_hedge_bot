"""Central execution port — authorization gate + transport delegate + observability."""

from __future__ import annotations

from hlm.observability import ComponentId, log_decision, observability_context_scope
from hlm.observability.models import ObservabilityContext

from hlm.safety import (
    CentralSafetyPolicy,
    evaluate_central_execution_safety,
    ExecutionAuthorizationCredential,
)
from hlm.safety.request_builders import (
    safety_request_from_amend,
    safety_request_from_cancel,
    safety_request_from_create,
)

from hlm.safety.evaluate import OrderIdOwnershipCheck
from .submission_guard import InFlightOperationGuard
from .session import ExecutionSessionBinding, OrderLinkOwnershipCheck
from .models import (
    AmendOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    ExecutionOperationResult,
    ExecutionOutcomePhase,
    OperationKind,
    TradingStopRequest,
    TransportExchangeResponse,
)
from .transport import ExecutionTransportPort


def _map_transport_response(
    *,
    kind: OperationKind,
    response: TransportExchangeResponse,
    identity,
    auth_rejection: str | None = None,
) -> ExecutionOperationResult:
    if auth_rejection:
        return ExecutionOperationResult(
            kind=kind,
            phase=ExecutionOutcomePhase.AUTHORIZATION_REJECTED,
            identity=identity,
            exchange_acknowledged=False,
            fill_confirmed=False,
            order_id=None,
            order_link_id=identity.order_link_id,
            authorization_rejection=auth_rejection,
        )
    ack = response.phase == ExecutionOutcomePhase.ACK_ACCEPTED and (response.ret_code == 0 or response.ret_code is None)
    if response.dry_run or response.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS:
        ack = False
    return ExecutionOperationResult(
        kind=kind,
        phase=response.phase,
        identity=identity,
        exchange_acknowledged=ack,
        fill_confirmed=False,
        order_id=response.order_id,
        order_link_id=response.order_link_id or identity.order_link_id,
        ret_code=response.ret_code,
        ret_msg=response.ret_msg,
        endpoint=response.endpoint,
        canonical_function=response.canonical_function,
        dry_run=response.dry_run,
    )


class CentralExecutionPort:
    """Single typed write interface for LONG and SHORT primary profiles."""

    def __init__(
        self,
        transport: ExecutionTransportPort,
        *,
        session: ExecutionSessionBinding | None = None,
        order_link_belongs_to_setup: OrderLinkOwnershipCheck | None = None,
        safety_policy: CentralSafetyPolicy | None = None,
        submission_guard: InFlightOperationGuard | None = None,
        order_id_belongs_to_setup: OrderIdOwnershipCheck | None = None,
    ) -> None:
        self._transport = transport
        self._session = session
        self._order_link_belongs = order_link_belongs_to_setup
        self._order_id_belongs = order_id_belongs_to_setup
        self._safety_policy = safety_policy or CentralSafetyPolicy()
        self._submission_guard = submission_guard if submission_guard is not None else InFlightOperationGuard()

    def create_order(
        self,
        request: CreateOrderRequest,
        *,
        credential: ExecutionAuthorizationCredential,
    ) -> ExecutionOperationResult:
        return self._execute(
            OperationKind.CREATE,
            safety_request=safety_request_from_create(request),
            credential=credential,
            identity=request.identity,
            invoke=lambda: self._transport.create_order(request),
            payload_summary={
                "symbol": request.symbol,
                "side": request.side,
                "position_idx": request.position_idx,
                "reduce_only": request.reduce_only,
                "order_type": request.order_type.value,
            },
        )

    def amend_order(
        self,
        request: AmendOrderRequest,
        *,
        credential: ExecutionAuthorizationCredential,
    ) -> ExecutionOperationResult:
        return self._execute(
            OperationKind.AMEND,
            safety_request=safety_request_from_amend(request),
            credential=credential,
            identity=request.identity,
            invoke=lambda: self._transport.amend_order(request),
            payload_summary={
                "symbol": request.symbol,
                "order_id": request.order_id,
                "has_price": request.price is not None,
                "has_qty": request.qty is not None,
                "has_trigger": request.trigger_price is not None,
            },
        )

    def cancel_order(
        self,
        request: CancelOrderRequest,
        *,
        credential: ExecutionAuthorizationCredential,
    ) -> ExecutionOperationResult:
        return self._execute(
            OperationKind.CANCEL,
            safety_request=safety_request_from_cancel(request),
            credential=credential,
            identity=request.identity,
            invoke=lambda: self._transport.cancel_order(request),
            payload_summary={
                "symbol": request.symbol,
                "order_id": request.order_id,
                "order_link_id": request.order_link_id,
            },
        )

    def set_trading_stop(
        self,
        request: TradingStopRequest,
        *,
        credential: ExecutionAuthorizationCredential,
    ) -> ExecutionOperationResult:
        from hlm.safety.request_builders import safety_request_from_trading_stop

        return self._execute(
            OperationKind.TRADING_STOP,
            safety_request=safety_request_from_trading_stop(request),
            credential=credential,
            identity=request.identity,
            invoke=lambda: self._transport.set_trading_stop(request),
            payload_summary={
                "symbol": request.symbol,
                "position_idx": request.position_idx,
                "has_tp": request.take_profit is not None,
                "has_sl": request.stop_loss is not None,
            },
        )

    def _execute(
        self,
        kind: OperationKind,
        *,
        safety_request,
        credential: ExecutionAuthorizationCredential,
        identity,
        invoke,
        payload_summary: dict,
    ) -> ExecutionOperationResult:
        ctx = ObservabilityContext(
            correlation_id=identity.correlation_id,
            trade_generation=identity.trade_generation,
            live_setup_id=identity.setup_id,
            execution_id=identity.operation_id,
        )
        with observability_context_scope(ctx):
            return self._execute_scoped(
                kind,
                safety_request=safety_request,
                credential=credential,
                identity=identity,
                invoke=invoke,
                payload_summary=payload_summary,
            )

    def _execute_scoped(
        self,
        kind: OperationKind,
        *,
        safety_request,
        credential: ExecutionAuthorizationCredential,
        identity,
        invoke,
        payload_summary: dict,
    ) -> ExecutionOperationResult:
        rejection = evaluate_central_execution_safety(
            safety_request,
            credential,
            policy=self._safety_policy,
            session=self._session,
            order_link_belongs_to_setup=self._order_link_belongs,
            order_id_belongs_to_setup=self._order_id_belongs,
        )
        log_decision(
            ComponentId.ORDER_EXECUTION,
            event_name="execution_authorization",
            message="central safety authorization gate",
            decision="rejected" if rejection else "allowed",
            rejection_reason=rejection,
            inputs={
                "kind": kind.value,
                "profile": safety_request.profile.name,
                **payload_summary,
            },
        )
        if rejection:
            log_decision(
                ComponentId.EXECUTION_TRACE_BRIDGE,
                event_name="execution_trace_bridge_note",
                message="transport skipped; legacy hlm_execution_trace_v1 remains canonical audit",
                decision="skipped_transport",
                inputs={"correlation_id": identity.correlation_id},
            )
            return _map_transport_response(kind=kind, response=_dummy_rejected(), identity=identity, auth_rejection=rejection)
        dup = self._submission_guard.try_begin(identity.operation_id)
        if dup:
            return _map_transport_response(kind=kind, response=_dummy_rejected(), identity=identity, auth_rejection=dup)
        try:
            raw = invoke()
        except Exception as exc:  # transport failure — no exchange call completed
            log_decision(
                ComponentId.ORDER_EXECUTION,
                event_name=f"execution_{kind.value}",
                message="execution transport raised",
                decision="transport_rejected",
                rejection_reason=type(exc).__name__,
                inputs={"correlation_id": identity.correlation_id},
            )
            result = ExecutionOperationResult(
                kind=kind,
                phase=ExecutionOutcomePhase.TRANSPORT_REJECTED,
                identity=identity,
                exchange_acknowledged=False,
                fill_confirmed=False,
                order_id=None,
                order_link_id=identity.order_link_id,
                ret_msg=str(exc),
            )
            self._submission_guard.complete(identity.operation_id, result)
            return result
        result = _map_transport_response(kind=kind, response=raw, identity=identity)
        self._submission_guard.complete(identity.operation_id, result)
        log_decision(
            ComponentId.ORDER_EXECUTION,
            event_name=f"execution_{kind.value}",
            message="central execution transport result",
            decision=result.phase.value,
            result={
                "exchange_acknowledged": result.exchange_acknowledged,
                "fill_confirmed": result.fill_confirmed,
                "order_id": result.order_id,
                "ret_code": result.ret_code,
            },
        )
        return result


def _dummy_rejected() -> TransportExchangeResponse:
    return TransportExchangeResponse(phase=ExecutionOutcomePhase.AUTHORIZATION_REJECTED)