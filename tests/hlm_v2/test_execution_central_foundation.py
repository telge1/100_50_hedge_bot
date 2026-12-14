"""Phase 3a.1 central execution foundation — fake transport, LONG/SHORT primary."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from hlm.core.direction import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE, profile_for_primary_side
from hlm.core.direction.models import PrimarySide
from hlm.execution import (
    AUTH_REAL_NOT_ARMED,
    AUTH_SHORT_PRIMARY_BLOCKED,
    AmendOrderRequest,
    CancelOrderRequest,
    CentralExecutionPort,
    CreateOrderRequest,
    ExecutionOutcomePhase,
    OperationIdentity,
    TransportExchangeResponse,
    build_amend_price,
    build_cancel,
    build_hedge_reduce_only_close,
    build_hedge_stop_market_open,
    build_primary_market_open,
)
from hlm.execution.authorization import AUTH_COORDINATOR
from hlm.safety import AuthorizationContext, CentralSafetyPolicy, ExecutionAuthorizationCredential

_LOOSE_POLICY = CentralSafetyPolicy(
    session_binding_required=False,
    ownership_check_required_when_link_present=False,
    exchange_evidence_required_for_risk_increasing=False,
)


def _authorized(*, short_primary: bool = False) -> AuthorizationContext:
    return AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=True,
        short_primary_real_permitted=short_primary,
    )


def _identity() -> OperationIdentity:
    return OperationIdentity.new(setup_id="setup-test", trade_generation=1, order_link_id="h:abc:g1")


def _port(transport: ScriptingFakeTransport) -> CentralExecutionPort:
    return CentralExecutionPort(transport, safety_policy=_LOOSE_POLICY)


def _credential(
    profile,
    ident: OperationIdentity,
    *,
    kind: str,
    symbol: str,
    ctx: AuthorizationContext | None = None,
) -> ExecutionAuthorizationCredential:
    context = ctx or _authorized(short_primary=profile.is_short_primary())
    return ExecutionAuthorizationCredential.for_operation(
        context,
        operation_id=ident.operation_id,
        correlation_id=ident.correlation_id,
        symbol=symbol,
        profile=profile,
        operation_kind=kind,
        setup_id=ident.setup_id or "",
        trade_generation=ident.trade_generation or 0,
    )


@dataclass
class ScriptingFakeTransport:
    create_response: TransportExchangeResponse | None = None
    amend_response: TransportExchangeResponse | None = None
    cancel_response: TransportExchangeResponse | None = None
    create_calls: list[CreateOrderRequest] = field(default_factory=list)
    amend_calls: list[AmendOrderRequest] = field(default_factory=list)
    cancel_calls: list[CancelOrderRequest] = field(default_factory=list)
    raise_on_create: Exception | None = None

    def create_order(self, request: CreateOrderRequest) -> TransportExchangeResponse:
        self.create_calls.append(request)
        if self.raise_on_create:
            raise self.raise_on_create
        assert self.create_response is not None
        return self.create_response

    def amend_order(self, request: AmendOrderRequest) -> TransportExchangeResponse:
        self.amend_calls.append(request)
        assert self.amend_response is not None
        return self.amend_response

    def cancel_order(self, request: CancelOrderRequest) -> TransportExchangeResponse:
        self.cancel_calls.append(request)
        assert self.cancel_response is not None
        return self.cancel_response


def _ack(*, order_id: str = "oid-1") -> TransportExchangeResponse:
    return TransportExchangeResponse(
        phase=ExecutionOutcomePhase.ACK_ACCEPTED,
        ret_code=0,
        ret_msg="OK",
        order_id=order_id,
        endpoint="POST /v5/order/create",
        canonical_function="fake.create",
    )


@pytest.mark.parametrize(
    "side,expected_idx,expected_open_side",
    [
        (PrimarySide.LONG, 1, "Buy"),
        (PrimarySide.SHORT, 2, "Sell"),
    ],
)
def test_primary_market_open_both_directions(side, expected_idx, expected_open_side) -> None:
    profile = profile_for_primary_side(side)
    ident = _identity()
    req = build_primary_market_open(profile, symbol="DOGEUSDT", qty="100", identity=ident)
    assert req.position_idx == expected_idx
    assert req.side == expected_open_side
    transport = ScriptingFakeTransport(create_response=_ack(order_id="p-open"))
    port = _port(transport)
    result = port.create_order(
        req,
        credential=_credential(profile, ident, kind="create", symbol="DOGEUSDT", ctx=_authorized(short_primary=side == PrimarySide.SHORT)),
    )
    assert result.ok
    assert result.exchange_acknowledged
    assert not result.fill_confirmed
    assert result.order_id == "p-open"
    assert len(transport.create_calls) == 1


@pytest.mark.parametrize("side", [PrimarySide.LONG, PrimarySide.SHORT])
def test_hedge_stop_market_open(side) -> None:
    profile = profile_for_primary_side(side)
    ident = _identity()
    req = build_hedge_stop_market_open(
        profile,
        symbol="DOGEUSDT",
        qty="50",
        trigger_price="0.12",
        identity=ident,
    )
    assert req.side == profile.hedge_open_side
    assert req.position_idx == profile.hedge_position_idx
    assert req.trigger_price == "0.12"
    assert req.trigger_direction in (1, 2)
    transport = ScriptingFakeTransport(create_response=_ack(order_id="h-hedge"))
    port = _port(transport)
    auth = _authorized(short_primary=side == PrimarySide.SHORT)
    result = port.create_order(req, credential=_credential(profile, ident, kind="create", symbol="DOGEUSDT", ctx=auth))
    assert result.ok
    assert transport.create_calls[0].reduce_only is False


def test_hedge_reduce_only_close_long_primary() -> None:
    ident = _identity()
    req = build_hedge_reduce_only_close(
        LONG_PRIMARY_PROFILE,
        symbol="DOGEUSDT",
        qty="25",
        trigger_price="0.11",
        identity=ident,
    )
    assert req.reduce_only is True
    assert req.side == "Buy"
    assert req.position_idx == 2
    transport = ScriptingFakeTransport(create_response=_ack())
    result = _port(transport).create_order(
        req, credential=_credential(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="DOGEUSDT")
    )
    assert result.ok


@pytest.mark.parametrize("side", [PrimarySide.LONG, PrimarySide.SHORT])
def test_amend_existing_order_identity(side) -> None:
    profile = profile_for_primary_side(side)
    ident = _identity()
    req = build_amend_price(
        profile,
        symbol="DOGEUSDT",
        order_id="existing-order-id",
        price="0.105",
        identity=ident,
    )
    transport = ScriptingFakeTransport(
        amend_response=TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_ACCEPTED,
            ret_code=0,
            order_id="existing-order-id",
            endpoint="POST /v5/order/amend",
            canonical_function="fake.amend",
        )
    )
    result = _port(transport).amend_order(
        req,
        credential=_credential(profile, ident, kind="amend", symbol="DOGEUSDT", ctx=_authorized(short_primary=side == PrimarySide.SHORT)),
    )
    assert result.ok
    assert transport.amend_calls[0].order_id == "existing-order-id"


def test_cancel_order() -> None:
    ident = _identity()
    req = build_cancel(
        LONG_PRIMARY_PROFILE,
        symbol="DOGEUSDT",
        order_id="cancel-me",
        identity=ident,
        order_link_id=ident.order_link_id,
    )
    transport = ScriptingFakeTransport(
        cancel_response=TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_ACCEPTED,
            ret_code=0,
            order_id="cancel-me",
            endpoint="POST /v5/order/cancel",
            canonical_function="fake.cancel",
        )
    )
    result = _port(transport).cancel_order(
        req, credential=_credential(LONG_PRIMARY_PROFILE, ident, kind="cancel", symbol="DOGEUSDT")
    )
    assert result.ok
    assert not result.fill_confirmed


def test_rejected_authorization_blocks_transport() -> None:
    ident = _identity()
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident)
    transport = ScriptingFakeTransport(create_response=_ack())
    port = _port(transport)
    result = port.create_order(
        req,
        credential=_credential(
            LONG_PRIMARY_PROFILE,
            ident,
            kind="create",
            symbol="X",
            ctx=AuthorizationContext(
                coordinator_trading_authorized=False,
                exchange_writes_allowed=True,
                real_execution_armed=True,
            ),
        ),
    )
    assert result.phase == ExecutionOutcomePhase.AUTHORIZATION_REJECTED
    assert result.authorization_rejection == AUTH_COORDINATOR
    assert not transport.create_calls


def test_short_primary_real_blocked() -> None:
    ident = _identity()
    req = build_primary_market_open(SHORT_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident)
    transport = ScriptingFakeTransport(create_response=_ack())
    result = _port(transport).create_order(
        req,
        credential=_credential(SHORT_PRIMARY_PROFILE, ident, kind="create", symbol="X", ctx=_authorized(short_primary=False)),
    )
    assert result.authorization_rejection == AUTH_SHORT_PRIMARY_BLOCKED
    assert not transport.create_calls


def test_real_not_armed_rejected() -> None:
    ident = _identity()
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident)
    transport = ScriptingFakeTransport(create_response=_ack())
    auth = AuthorizationContext(
        coordinator_trading_authorized=True,
        exchange_writes_allowed=True,
        real_execution_armed=False,
    )
    result = _port(transport).create_order(
        req, credential=_credential(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="X", ctx=auth)
    )
    assert result.authorization_rejection == AUTH_REAL_NOT_ARMED


def test_exchange_error_not_acknowledged() -> None:
    ident = _identity()
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident)
    transport = ScriptingFakeTransport(
        create_response=TransportExchangeResponse(
            phase=ExecutionOutcomePhase.EXCHANGE_REJECTED,
            ret_code=10001,
            ret_msg="insufficient balance",
        )
    )
    result = _port(transport).create_order(
        req, credential=_credential(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="X")
    )
    assert not result.ok
    assert not result.exchange_acknowledged
    assert result.ret_code == 10001


def test_ambiguous_outcome_not_ok() -> None:
    ident = _identity()
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident)
    transport = ScriptingFakeTransport(
        create_response=TransportExchangeResponse(
            phase=ExecutionOutcomePhase.ACK_AMBIGUOUS,
            ret_code=None,
            ret_msg="timeout",
        )
    )
    result = _port(transport).create_order(
        req, credential=_credential(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="X")
    )
    assert result.phase == ExecutionOutcomePhase.ACK_AMBIGUOUS
    assert not result.exchange_acknowledged


def test_transport_exception_fail_closed() -> None:
    ident = _identity()
    req = build_primary_market_open(LONG_PRIMARY_PROFILE, symbol="X", qty="1", identity=ident)
    transport = ScriptingFakeTransport(create_response=_ack(), raise_on_create=RuntimeError("network down"))
    result = _port(transport).create_order(
        req, credential=_credential(LONG_PRIMARY_PROFILE, ident, kind="create", symbol="X")
    )
    assert result.phase == ExecutionOutcomePhase.TRANSPORT_REJECTED
    assert not result.exchange_acknowledged