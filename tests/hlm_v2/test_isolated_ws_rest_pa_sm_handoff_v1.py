"""Isolated WS → REST confirm → PA overlay → State Machine open-order handoff."""

from __future__ import annotations

import asyncio
import copy
import json

import pytest

from hlm.core.direction.profile import profile_for_side
from hlm.core.state_machine.constants import S3_LONG_CONFIRMED, S3_SHORT_CONFIRMED
from hlm.exchange.bybit.websocket.private import notification_from_normalized, normalize_private_ws_message
from hlm.positions import CentralPositionAuthority
from hlm.positions.constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from hlm.reconciliation import (
    IsolatedPrivateWsRestWorkerHarness,
    IntegratedCentralStateComposeRequest,
    IntegratedCentralStateComposer,
    WsRestConfirmationStatus,
    isolated_private_ws_worker_enabled,
)
from tests.hlm_v2.test_central_reconciliation_ws_rest_integration import (
    _open_orders_for_idx,
    _order_fill_ws_line,
)
from tests.hlm_v2.test_central_state_machine_foundation import _long_base, _short_base
from tests.hlm_v2.test_position_authority_ws_rest_integration import _fake_positions
from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _SeqTransport,
    _noop_sleep,
)

_SYM = "DOGEUSDT"
_LIVE = "isolated-hlm-live"
_TG = 1
_ORDER_ID = "rest-order-1"


class _CaptureComposer(IntegratedCentralStateComposer):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list[IntegratedCentralStateComposeRequest] = []

    def compose(self, request: IntegratedCentralStateComposeRequest):
        self.requests.append(request)
        return super().compose(request)


def test_isolated_worker_feature_flag_remains_off() -> None:
    assert isolated_private_ws_worker_enabled() is False


def test_handoff_requires_authoritative_session_context() -> None:
    async def _run() -> None:
        transport = _SeqTransport(_fake_positions("500", "0"), open_orders_seq=[_open_orders_for_idx(1)])
        authority = CentralPositionAuthority()
        authority.clear()
        harness = IsolatedPrivateWsRestWorkerHarness(
            transport=transport,  # type: ignore[arg-type]
            symbols=(_SYM,),
            primary_side="long",
            enabled=True,
            async_sleep=_noop_sleep,
            live_setup_id=_LIVE,
            trade_generation=_TG,
            position_authority=authority,
        )
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=1)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))
        assert harness.receipt.evidence[-1].status == WsRestConfirmationStatus.CONFIRMED
        assert harness.receipt.consumer_snapshots
        assert harness.receipt.integrated_state_snapshots == []
        authority.clear()

    asyncio.run(_run())


@pytest.mark.parametrize(
    "primary_side,position_idx,long_size,short_size,base_fn,expected_state",
    [
        ("long", 1, "500", "0", _long_base, S3_LONG_CONFIRMED),
        ("short", 2, "0", "500", _short_base, S3_SHORT_CONFIRMED),
    ],
)
def test_confirmed_orders_and_positions_reach_state_machine(
    primary_side: str,
    position_idx: int,
    long_size: str,
    short_size: str,
    base_fn,
    expected_state: str,
) -> None:
    session_holder = base_fn(live_setup_id=_LIVE, trade_generation=_TG, state_revision=4)
    composer = _CaptureComposer()
    authority = CentralPositionAuthority()
    authority.clear()

    async def _run() -> None:
        transport = _SeqTransport(
            _fake_positions(long_size, short_size),
            open_orders_seq=[_open_orders_for_idx(position_idx)],
        )
        harness = IsolatedPrivateWsRestWorkerHarness(
            transport=transport,  # type: ignore[arg-type]
            symbols=(_SYM,),
            primary_side=primary_side,
            enabled=True,
            async_sleep=_noop_sleep,
            live_setup_id=_LIVE,
            trade_generation=_TG,
            position_authority=authority,
            direction_profile=profile_for_side(primary_side),
            central_state_composer=composer,
            integrated_state_context=lambda _ev: (
                copy.deepcopy(session_holder),
                int(session_holder["state_revision"]),
            ),
        )
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=position_idx)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=1.0,
            received_at_utc_iso="t",
        )
        await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))

        assert harness.receipt.evidence[-1].status == WsRestConfirmationStatus.CONFIRMED
        view = harness.latest_consumer_snapshot()
        assert view is not None
        if primary_side == "long":
            assert view.long_state == CONFIRMED_ACTIVE
            assert view.short_state == CONFIRMED_FLAT
            assert view.long_qty == long_size
        else:
            assert view.short_state == CONFIRMED_ACTIVE
            assert view.long_state == CONFIRMED_FLAT
            assert view.short_qty == short_size

        assert composer.requests
        req = composer.requests[-1]
        assert req.open_orders is not None
        assert req.open_orders
        assert req.open_orders[0]["orderId"] == _ORDER_ID
        assert int(req.open_orders[0]["positionIdx"]) == position_idx
        assert req.open_orders[0]["orderStatus"] == "Filled"
        assert req.position_view is view
        assert req.session_doc["live_setup_id"] == _LIVE
        assert req.session_doc["trade_generation"] == _TG

        assert harness.receipt.integrated_state_snapshots
        snap = harness.receipt.integrated_state_snapshots[-1]
        assert snap.main_state == expected_state
        assert snap.trading_authorization_eligible is False
        overlay = snap.outcome.snapshot.flat_evidence
        assert overlay is not None

    asyncio.run(_run())
    authority.clear()
