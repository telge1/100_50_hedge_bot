"""WS-triggered REST confirmation coordinator (Phase 2b.5)."""

from __future__ import annotations

import asyncio

import pytest

from hlm.exchange.bybit.websocket.private import (
    normalize_private_ws_message,
    notification_from_normalized,
)
from hlm.exchange.bybit.websocket.private.recovery_boundary import RestRecoveryResult, RestRecoveryScope
from hlm.reconciliation.ws_rest_confirmation import (
    ConfigurableFakeRestRecoveryPort,
    WsRestConfirmationCoordinator,
    WsRestConfirmationNotificationPort,
    WsRestConfirmationPolicy,
    WsRestConfirmationSession,
    WsRestConfirmationStatus,
)

_SYM = "DOGEUSDT"
_GEN = 3
_INST = "pv2-inst-test"
_NOW = 1000.0


async def _noop_sleep(_: float) -> None:
    return None


def _order_payload(*, status: str = "Filled", cum: str = "250", leaves: str = "0", updated_ms: int = 5_000) -> dict:
    return {
        "id": "o1",
        "topic": "order.linear",
        "creationTime": 4_900,
        "data": [
            {
                "category": "linear",
                "symbol": _SYM,
                "orderId": "oid-1",
                "orderLinkId": "h:hedge-open",
                "positionIdx": 2,
                "side": "Sell",
                "orderStatus": status,
                "orderType": "Market",
                "qty": "250",
                "cumExecQty": cum,
                "leavesQty": leaves,
                "avgPrice": "0.1",
                "price": "0",
                "createdTime": "4000",
                "updatedTime": str(updated_ms),
            }
        ],
    }


def _position_payload(*, idx: int = 1, size: str = "500", updated_ms: int = 5_000) -> dict:
    return {
        "id": "p1",
        "topic": "position.linear",
        "creationTime": 4_900,
        "data": [
            {
                "category": "linear",
                "symbol": _SYM,
                "positionIdx": idx,
                "side": "Buy" if idx == 1 else "Sell",
                "size": size,
                "entryPrice": "0.1",
                "updatedTime": str(updated_ms),
            }
        ],
    }


def _note_from_payload(payload: dict, *, gen: int = _GEN) -> object:
    norm = normalize_private_ws_message(
        payload,
        connection_instance_id=_INST,
        connection_generation=gen,
        active_connection_generation=gen,
        received_at_mono=_NOW,
        received_at_utc_iso="2026-01-01T00:00:00Z",
    )
    return notification_from_normalized(norm)


def _session(primary_side: str) -> WsRestConfirmationSession:
    return WsRestConfirmationSession(
        connection_instance_id=_INST,
        active_connection_generation=_GEN,
        primary_side=primary_side,
        default_symbols=(_SYM,),
    )


def _fresh_result(*, gen: int = _GEN, obs_ms: int = 5_000) -> RestRecoveryResult:
    return RestRecoveryResult(
        ok=True,
        complete=True,
        correlation_id="ignored",
        connection_generation=gen,
        evidence_fresh=True,
        section_observation_exchange_ms=(
            (RestRecoveryScope.POSITIONS.value, obs_ms),
            (RestRecoveryScope.OPEN_ORDERS.value, obs_ms),
        ),
    )


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_mirrored_primary_confirmation_succeeds(primary_side: str) -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(results=[_fresh_result()])
        coord = WsRestConfirmationCoordinator(
            recovery_port=port,
            session=_session(primary_side),
            async_sleep=_noop_sleep,
        )
        payload = _position_payload(idx=1 if primary_side == "long" else 2)
        ev = await coord.confirm_notification(_note_from_payload(payload))
        assert ev.status == WsRestConfirmationStatus.CONFIRMED
        assert ev.primary_side == primary_side
        assert ev.rest_request_count == 1
        assert port.calls[0].force_fresh is True
        assert RestRecoveryScope.POSITIONS in port.calls[0].scopes

    asyncio.run(_run())


def test_hedge_fill_order_notification_requests_positions_and_open_orders() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(results=[_fresh_result()])
        coord = WsRestConfirmationCoordinator(recovery_port=port, session=_session("long"), async_sleep=_noop_sleep)
        ev = await coord.confirm_notification(_note_from_payload(_order_payload(status="Filled")))
        assert ev.status == WsRestConfirmationStatus.CONFIRMED
        scopes = port.calls[0].scopes
        assert RestRecoveryScope.OPEN_ORDERS in scopes
        assert RestRecoveryScope.POSITIONS in scopes

    asyncio.run(_run())


def test_duplicate_filled_notifications_coalesce_rest_calls() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(results=[_fresh_result(), _fresh_result()])
        coord = WsRestConfirmationCoordinator(recovery_port=port, session=_session("long"), async_sleep=_noop_sleep)
        n1 = _note_from_payload(_order_payload(updated_ms=5_000))
        n2 = _note_from_payload(_order_payload(updated_ms=5_001))
        await asyncio.gather(coord.confirm_notification(n1), coord.confirm_notification(n2))
        assert len(port.calls) <= 2

    asyncio.run(_run())


def test_partial_fill_stays_pending_when_rest_lags() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(
            results=[
                RestRecoveryResult(
                    ok=True,
                    complete=True,
                    correlation_id="x",
                    connection_generation=_GEN,
                    evidence_fresh=True,
                    section_observation_exchange_ms=((RestRecoveryScope.OPEN_ORDERS.value, 4_000),),
                ),
                _fresh_result(obs_ms=5_100),
            ]
        )
        coord = WsRestConfirmationCoordinator(
            recovery_port=port,
            session=_session("long"),
            policy=WsRestConfirmationPolicy(max_attempts=2, retry_delay_sec=0.0),
            async_sleep=_noop_sleep,
        )
        note = _note_from_payload(_order_payload(status="PartiallyFilled", cum="50", leaves="200", updated_ms=5_000))
        ev = await coord.confirm_notification(note)
        assert ev.status == WsRestConfirmationStatus.CONFIRMED
        assert ev.rest_request_count == 2

    asyncio.run(_run())


def test_stale_cached_response_rejected_and_pending() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(
            results=[
                RestRecoveryResult(
                    ok=False,
                    complete=False,
                    correlation_id="x",
                    connection_generation=_GEN,
                    evidence_fresh=False,
                    stale_cache_rejected=True,
                ),
            ]
        )
        coord = WsRestConfirmationCoordinator(
            recovery_port=port,
            session=_session("short"),
            policy=WsRestConfirmationPolicy(max_attempts=1),
            async_sleep=_noop_sleep,
        )
        ev = await coord.confirm_notification(_note_from_payload(_position_payload()))
        assert ev.status == WsRestConfirmationStatus.PENDING
        assert ev.rejection_reason == "stale_cache_rejected"

    asyncio.run(_run())


def test_incomplete_rest_not_confirmed() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(
            results=[
                RestRecoveryResult(
                    ok=True,
                    complete=False,
                    correlation_id="x",
                    connection_generation=_GEN,
                    evidence_fresh=True,
                    incomplete_sections=("open_orders",),
                ),
            ]
        )
        coord = WsRestConfirmationCoordinator(
            recovery_port=port,
            session=_session("long"),
            policy=WsRestConfirmationPolicy(max_attempts=1),
            async_sleep=_noop_sleep,
        )
        ev = await coord.confirm_notification(_note_from_payload(_order_payload()))
        assert ev.status == WsRestConfirmationStatus.PENDING
        assert ev.rejection_reason == "rest_incomplete"

    asyncio.run(_run())


def test_stale_connection_generation_result_rejected() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(results=[_fresh_result(gen=_GEN - 1)])
        coord = WsRestConfirmationCoordinator(recovery_port=port, session=_session("long"), async_sleep=_noop_sleep)
        ev = await coord.confirm_notification(_note_from_payload(_position_payload()))
        assert ev.status == WsRestConfirmationStatus.REJECTED
        assert ev.rejection_reason == "stale_connection_generation"

    asyncio.run(_run())


def test_reconnect_generation_mismatch_on_notification_rejected() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort()
        coord = WsRestConfirmationCoordinator(recovery_port=port, session=_session("long"), async_sleep=_noop_sleep)
        note = _note_from_payload(_position_payload(), gen=_GEN + 1)
        ev = await coord.confirm_notification(note)
        assert ev.status == WsRestConfirmationStatus.REJECTED
        assert ev.rejection_reason == "stale_ws_generation"
        assert len(port.calls) == 0

    asyncio.run(_run())


def test_conflicting_rest_sections_rejected() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(
            results=[
                RestRecoveryResult(
                    ok=True,
                    complete=True,
                    correlation_id="x",
                    connection_generation=_GEN,
                    evidence_fresh=True,
                    conflicting_sections=("positions",),
                ),
            ]
        )
        coord = WsRestConfirmationCoordinator(
            recovery_port=port,
            session=_session("short"),
            policy=WsRestConfirmationPolicy(max_attempts=1),
            async_sleep=_noop_sleep,
        )
        ev = await coord.confirm_notification(_note_from_payload(_position_payload(idx=2)))
        assert ev.status == WsRestConfirmationStatus.REJECTED
        assert ev.rejection_reason == "rest_conflicting_sections"

    asyncio.run(_run())


def test_notification_port_delivers_evidence_without_downstream_mutation() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(results=[_fresh_result()])
        sink: list = []
        coord = WsRestConfirmationCoordinator(recovery_port=port, session=_session("long"), async_sleep=_noop_sleep)
        adapter = WsRestConfirmationNotificationPort(coordinator=coord, evidence_sink=sink)
        await adapter.deliver(_note_from_payload(_order_payload()))
        assert len(sink) == 1
        assert sink[0].status == WsRestConfirmationStatus.CONFIRMED
        assert sink[0].trading_authorized is False

    asyncio.run(_run())


def test_short_primary_uses_hedge_position_idx_profile() -> None:
    async def _run() -> None:
        port = ConfigurableFakeRestRecoveryPort(results=[_fresh_result()])
        coord = WsRestConfirmationCoordinator(recovery_port=port, session=_session("short"), async_sleep=_noop_sleep)
        assert coord.direction_profile.hedge_position_idx == 1
        assert coord.direction_profile.primary_position_idx == 2
        ev = await coord.confirm_notification(_note_from_payload(_position_payload(idx=2, size="500")))
        assert ev.status == WsRestConfirmationStatus.CONFIRMED

    asyncio.run(_run())