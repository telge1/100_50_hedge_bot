"""Phase 2b.6 — isolated private WS / REST worker integration path."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict, deque
from pathlib import Path

import pytest

from hlm.exchange.bybit.rest import FakeBybitRestTransport, SnapshotComposeRestRecoveryPort, TransportEnvelope
from hlm.exchange.bybit.websocket.private import (
    FakePrivateWebSocketConnection,
    FakePrivateWebSocketTransport,
    RestRecoveryRequest,
    RestRecoveryScope,
    V2_HLM_SUBSCRIPTION_TOPICS,
)
from hlm.reconciliation import (
    IsolatedPrivateWsRestWorkerHarness,
    WsRestConfirmationStatus,
    isolated_private_ws_worker_enabled,
)

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_SYM = "DOGEUSDT"


async def _noop_sleep(_: float) -> None:
    await asyncio.sleep(0)


class _Signer:
    def build_auth_message(self) -> dict:
        return {"op": "auth", "args": ["k", 1, "s"]}


class _SeqTransport:
    """Delegate to fake transport with per-method response sequences."""

    def __init__(self, inner: FakeBybitRestTransport, open_orders_seq: list[TransportEnvelope] | None = None) -> None:
        self._inner = inner
        self._oo_seq = open_orders_seq or []
        self._oo_i = 0

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        return self._inner.fetch_linear_instruments_info(symbol)

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        return self._inner.fetch_linear_ticker_last_price(symbol)

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        return self._inner.fetch_position_list(symbol)

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        if self._oo_seq:
            env = self._oo_seq[min(self._oo_i, len(self._oo_seq) - 1)]
            self._oo_i += 1
            return env
        return self._inner.fetch_open_orders(symbol)

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        return self._inner.fetch_open_orders_page(scope_key)

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        return self._inner.fetch_wallet_balance(account_type)

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        return self._inner.fetch_order_history(scope_key)

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        return self._inner.fetch_execution_list(scope_key)


def _base_fake() -> FakeBybitRestTransport:
    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    open_payload = json.loads((_FIX / "open_order_pages_mixed.json").read_text(encoding="utf-8"))
    return FakeBybitRestTransport(
        instruments={"DOGEUSDT": TransportEnvelope(ok=True, payload={"retCode": 0, "result": {"list": [item]}})},
        tickers={"DOGEUSDT": TransportEnvelope(ok=True, payload={"lastPrice": "0.10100"})},
        positions={"DOGEUSDT": TransportEnvelope(ok=True, payload=rows, extra={"exchange_time_ms": 1798560007000})},
        open_orders={"DOGEUSDT": TransportEnvelope(ok=True, payload=open_payload, extra={"exchange_time_ms": 1798560007000})},
    )


def _order_fill_ws_line(*, idx: int = 2, updated_ms: int = 6_000) -> str:
    payload = {
        "id": "ws-order-1",
        "topic": "order.linear",
        "creationTime": 1798560000000 + 5_500,
        "data": [
            {
                "category": "linear",
                "symbol": _SYM,
                "orderId": "rest-order-1",
                "orderLinkId": "h:hedge",
                "positionIdx": idx,
                "side": "Sell" if idx == 2 else "Buy",
                "orderStatus": "Filled",
                "orderType": "Market",
                "qty": "250",
                "cumExecQty": "250",
                "leavesQty": "0",
                "avgPrice": "0.1",
                "price": "0",
                "createdTime": "1798560005000",
                "updatedTime": str(1798560000000 + updated_ms),
            }
        ],
    }
    return json.dumps(payload)


def _open_orders_with_filled(updated_ms: int = 6_000) -> TransportEnvelope:
    body = {
        "pages": [
            {
                "order_filter": "Order",
                "pagination_complete": True,
                "rows": [
                    {
                        "info": {
                            "symbol": _SYM,
                            "orderId": "rest-order-1",
                            "orderLinkId": "h:hedge",
                            "positionIdx": 2,
                            "side": "Sell",
                            "orderStatus": "Filled",
                            "orderType": "Market",
                            "qty": "250",
                            "cumExecQty": "250",
                            "leavesQty": "0",
                            "updatedTime": str(1798560000000 + updated_ms),
                            "createTime": "1798560005000",
                            "price": "0.1",
                            "triggerPrice": "",
                            "reduceOnly": False,
                            "stopOrderType": "",
                        }
                    }
                ],
            },
            {
                "order_filter": "StopOrder",
                "pagination_complete": True,
                "rows": [],
            },
        ]
    }
    return TransportEnvelope(ok=True, payload=body, extra={"exchange_time_ms": 1798560000000 + updated_ms})


def _handshake_transport(*extra: str) -> FakePrivateWebSocketTransport:
    inbound = deque(
        [
            json.dumps({"op": "auth", "success": True}),
            json.dumps({"op": "subscribe", "success": True, "args": list(V2_HLM_SUBSCRIPTION_TOPICS)}),
            *extra,
        ]
    )
    return FakePrivateWebSocketTransport(
        connection=FakePrivateWebSocketConnection(inbound=inbound, fail_recv_after=len(inbound) + 2)
    )


def test_isolated_worker_default_off() -> None:
    assert isolated_private_ws_worker_enabled() is False


def test_snapshot_recovery_port_uses_compose_not_stub() -> None:
    async def _run() -> None:
        port = SnapshotComposeRestRecoveryPort(transport=_base_fake())
        req = RestRecoveryRequest(
            correlation_id="c1",
            connection_instance_id="i",
            connection_generation=1,
            symbols=(_SYM,),
            scopes=frozenset({RestRecoveryScope.POSITIONS, RestRecoveryScope.OPEN_ORDERS}),
            force_fresh=True,
        )
        result = await port.run_recovery(req)
        assert result.compose_call_count == 1
        assert result.ok
        assert result.semantic_ok is None

    asyncio.run(_run())


@pytest.mark.parametrize("primary_side,position_idx", [("long", 1), ("short", 2)])
def test_integrated_path_ws_to_rest_evidence(primary_side: str, position_idx: int) -> None:
    async def _run() -> None:
        from hlm.exchange.bybit.websocket.private import notification_from_normalized, normalize_private_ws_message

        transport = _SeqTransport(_base_fake(), open_orders_seq=[_open_orders_with_filled()])
        harness = IsolatedPrivateWsRestWorkerHarness(
            transport=transport,  # type: ignore[arg-type]
            symbols=(_SYM,),
            primary_side=primary_side,
            enabled=True,
            async_sleep=_noop_sleep,
        )
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=position_idx)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        note = notification_from_normalized(norm)
        adapter = harness._confirmation_stack(1)
        await adapter.deliver(note)
        assert harness._recovery_port is not None
        assert len(harness._recovery_port.calls) >= 1
        assert harness.receipt.evidence
        last = harness.receipt.evidence[-1]
        assert last.status == WsRestConfirmationStatus.CONFIRMED
        assert last.primary_side == primary_side
        assert last.semantic_ok is True

    asyncio.run(_run())


def test_semantic_rejects_missing_order_without_position_support() -> None:
    from hlm.exchange.bybit.rest.confirmation_semantics import evaluate_semantic_confirmation
    from hlm.exchange.bybit.rest import BybitRestSnapshotPort, ExchangeSnapshotRequest, SnapshotSection
    from hlm.exchange.bybit.rest.snapshot_compose import compose_exchange_snapshot
    from hlm.exchange.bybit.websocket.private.recovery_boundary import RestConfirmationSemanticHint

    fake = _base_fake()
    fake.open_orders["DOGEUSDT"] = TransportEnvelope(ok=True, payload={"pages": [{"rows": []}]})
    port = BybitRestSnapshotPort(fake)
    snap = compose_exchange_snapshot(
        port,
        ExchangeSnapshotRequest(
            symbol=_SYM,
            requested_sections=frozenset({SnapshotSection.POSITIONS, SnapshotSection.OPEN_ORDERS}),
            required_sections=frozenset({SnapshotSection.POSITIONS, SnapshotSection.OPEN_ORDERS}),
        ),
        auth=None,
    )
    hint = RestConfirmationSemanticHint(
        symbol=_SYM,
        kind="order_fill",
        order_id="rest-order-1",
        min_cum_exec_qty="250",
        expected_order_status="Filled",
        position_idx=2,
        min_position_size="9999",
    )
    ok, reason = evaluate_semantic_confirmation(hint, snap)
    assert ok is False
    assert reason == "order_missing_and_position_unchanged"


def test_rest_lag_retries_until_fresh_observation() -> None:
    async def _run() -> None:
        from hlm.reconciliation.ws_rest_confirmation import (
            WsRestConfirmationCoordinator,
            WsRestConfirmationPolicy,
            WsRestConfirmationSession,
        )
        from hlm.exchange.bybit.websocket.private import notification_from_normalized, normalize_private_ws_message

        base = _base_fake()
        stale_body = _open_orders_with_filled(updated_ms=4_000).payload
        fresh_body = _open_orders_with_filled(updated_ms=6_500).payload
        stale = TransportEnvelope(ok=True, payload=stale_body, extra={"exchange_time_ms": 1798560004000})
        fresh = TransportEnvelope(ok=True, payload=fresh_body, extra={"exchange_time_ms": 1798560006500})
        recovery = SnapshotComposeRestRecoveryPort(transport=_SeqTransport(base, [stale, fresh]))  # type: ignore[arg-type]
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line()),
            connection_instance_id="i",
            connection_generation=3,
            active_connection_generation=3,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        note = notification_from_normalized(norm)
        coord = WsRestConfirmationCoordinator(
            recovery_port=recovery,
            session=WsRestConfirmationSession("i", 3, "long", (_SYM,)),
            policy=WsRestConfirmationPolicy(max_attempts=2),
            async_sleep=_noop_sleep,
        )
        ev = await coord.confirm_notification(note)
        assert ev.rest_request_count == 2
        assert ev.status == WsRestConfirmationStatus.CONFIRMED

    asyncio.run(_run())