"""Phase 3b.2 — WS REST confirmation → CentralPositionAuthority (isolated harness)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.exchange.bybit.rest import FakeBybitRestTransport, SnapshotComposeRestRecoveryPort, TransportEnvelope
from hlm.positions import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CentralPositionAuthority,
    EvidenceScope,
    STALE,
    is_rest_confirmed_flat,
)
from hlm.reconciliation import (
    IsolatedPrivateWsRestWorkerHarness,
    WsRestConfirmationStatus,
    ingest_ws_rest_confirmation_evidence,
)
from hlm.reconciliation.position_authority_bridge import IsolatedPositionConsumerView
from hlm.exchange.bybit.websocket.private import notification_from_normalized, normalize_private_ws_message

from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _base_fake,
    _handshake_transport,
    _noop_sleep,
    _open_orders_with_filled,
    _order_fill_ws_line,
    _SeqTransport,
)

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_SYM = "DOGEUSDT"


def _leg_row(idx: int, size: str) -> dict:
    template = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    base = next(r for r in template if int(r["positionIdx"]) == idx)
    row = dict(base)
    row["size"] = size
    return row


def _fake_positions(long_size: str, short_size: str = "0") -> FakeBybitRestTransport:
    rows: list[dict] = []
    if Decimal(long_size) > 0:
        rows.append(_leg_row(1, long_size))
    if Decimal(short_size) > 0:
        rows.append(_leg_row(2, short_size))
    fake = _base_fake()
    fake.positions[_SYM] = TransportEnvelope(ok=True, payload=rows, extra={"exchange_time_ms": 1798560007000})
    return fake


@pytest.fixture
def authority() -> CentralPositionAuthority:
    pa = CentralPositionAuthority()
    pa.clear()
    yield pa
    pa.clear()


async def _confirm_fill(
    authority: CentralPositionAuthority,
    *,
    primary_side: str,
    position_idx: int,
    long_size: str,
    short_size: str = "0",
    trade_generation: int | str = 1,
    live_setup_id: str = "isolated-hlm-live",
) -> tuple[IsolatedPrivateWsRestWorkerHarness, IsolatedPositionConsumerView]:
    transport = _SeqTransport(
        _fake_positions(long_size, short_size),
        open_orders_seq=[_open_orders_with_filled()],
    )
    harness = IsolatedPrivateWsRestWorkerHarness(
        transport=transport,  # type: ignore[arg-type]
        symbols=(_SYM,),
        primary_side=primary_side,
        enabled=True,
        async_sleep=_noop_sleep,
        position_authority=authority,
        trade_generation=trade_generation,
        live_setup_id=live_setup_id,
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
    view = harness.latest_consumer_snapshot()
    assert view is not None
    assert harness.receipt.evidence[-1].status == WsRestConfirmationStatus.CONFIRMED
    return harness, view


def test_integrated_path_fake_ws_to_authority(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        _, view = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500", short_size="250")
        assert Decimal(view.long_qty or "0") == Decimal("500")
        assert Decimal(view.short_qty or "0") == Decimal("250")
        assert view.long_state == CONFIRMED_ACTIVE
        assert view.evidence_usable

    asyncio.run(_run())


@pytest.mark.parametrize("primary_side,idx", [("long", 1), ("short", 2)])
def test_mirrored_primary_confirmed(authority: CentralPositionAuthority, primary_side: str, idx: int) -> None:
    async def _run() -> None:
        if primary_side == "long":
            _, view = await _confirm_fill(authority, primary_side="long", position_idx=idx, long_size="500", short_size="250")
            assert Decimal(view.long_qty or "0") == Decimal("500")
        else:
            _, view = await _confirm_fill(authority, primary_side="short", position_idx=idx, long_size="200", short_size="400")
            assert Decimal(view.short_qty or "0") == Decimal("400")

    asyncio.run(_run())


def test_initial_hedge_filled_then_partial_reduction(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500", short_size="250")
        harness, view = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500", short_size="150")
        assert Decimal(view.short_qty or "0") == Decimal("150")

    asyncio.run(_run())


def test_rehedge_increase_hedge_leg(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500", short_size="150")
        _, view = await _confirm_fill(authority, primary_side="long", position_idx=2, long_size="500", short_size="300")
        assert Decimal(view.short_qty or "0") == Decimal("300")

    asyncio.run(_run())


def test_confirmed_flat(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500")
        _, view = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="0", short_size="0")
        assert view.long_state == CONFIRMED_FLAT
        assert view.short_state == CONFIRMED_FLAT
        assert is_rest_confirmed_flat(view.bundle, leg="long")

    asyncio.run(_run())


def test_rest_failure_after_confirmed_primary_does_not_flatten(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        harness, _ = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500")
        scope = harness.evidence_scope(symbol=_SYM)
        ev = harness.receipt.evidence[-1]
        port = harness._recovery_port
        assert port is not None
        from hlm.exchange.bybit.rest.snapshot_compose import compose_exchange_snapshot
        from hlm.exchange.bybit.rest import BybitRestSnapshotPort, ExchangeSnapshotRequest, SnapshotSection
        from hlm.exchange.bybit.websocket.private.recovery_boundary import RestRecoveryRequest, RestRecoveryScope

        fail_fake = _fake_positions("500")
        fail_fake.positions[_SYM] = TransportEnvelope(ok=False, message="http_error")
        snap_port = BybitRestSnapshotPort(fail_fake)
        req = ExchangeSnapshotRequest(
            symbol=_SYM,
            requested_sections=frozenset({SnapshotSection.POSITIONS}),
            required_sections=frozenset({SnapshotSection.POSITIONS}),
        )
        snap = compose_exchange_snapshot(snap_port, req, port.auth, correlation_id="fail-corr")
        rest_req = RestRecoveryRequest(
            correlation_id="fail-corr",
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            symbols=(_SYM,),
            scopes=frozenset({RestRecoveryScope.POSITIONS}),
            force_fresh=True,
        )
        port.compose_snapshots.append((rest_req, snap))
        failed_ev = replace(ev, confirmation_correlation_id="fail-corr")
        result = ingest_ws_rest_confirmation_evidence(
            authority=authority,
            scope=scope,
            evidence=failed_ev,
            recovery_port=port,
            active_connection_generation=1,
            primary_side="long",
        )
        assert result.ingest_bundle is not None
        assert result.ingest_bundle["long_state"] == STALE
        stored = authority.read_bundle(scope)
        assert stored is not None and Decimal(stored["current_long_qty"]) == Decimal("500")

    asyncio.run(_run())


def test_stale_flat_evidence_cannot_overwrite_confirmed_primary(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        harness, _ = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500")
        scope = harness.evidence_scope(symbol=_SYM)
        evidence = harness.receipt.evidence[-1]
        port = harness._recovery_port
        assert port is not None
        flat_fake = _fake_positions("0", "0")
        harness.transport = flat_fake  # type: ignore[assignment]
        norm = normalize_private_ws_message(
            json.loads(_order_fill_ws_line(idx=1, updated_ms=1_000)),
            connection_instance_id=harness.connection_instance_id,
            connection_generation=1,
            active_connection_generation=1,
            received_at_mono=3.0,
            received_at_utc_iso="t3",
        )
        await harness._confirmation_stack(1).deliver(notification_from_normalized(norm))
        ingest = ingest_ws_rest_confirmation_evidence(
            authority=authority,
            scope=scope,
            evidence=harness.receipt.evidence[-1],
            recovery_port=port,
            active_connection_generation=1,
            primary_side="long",
            observation_revision_override=1.0,
        )
        stored = authority.read_bundle(scope)
        assert stored is not None
        assert Decimal(stored["current_long_qty"]) == Decimal("500")
        if ingest.ingest_bundle and ingest.ingest_bundle.get("reason") == "rest_snapshot_timestamp_regression":
            assert ingest.ingest_bundle["current_long_qty"] == "500" or Decimal(
                str(ingest.ingest_bundle.get("last_confirmed_long_qty"))
            ) == Decimal("500")

    asyncio.run(_run())


def test_stale_connection_generation_skipped(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        harness, _ = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500")
        ev = harness.receipt.evidence[-1]
        scope = harness.evidence_scope(symbol=_SYM)
        result = ingest_ws_rest_confirmation_evidence(
            authority=authority,
            scope=scope,
            evidence=ev,
            recovery_port=harness._recovery_port,
            active_connection_generation=ev.connection_generation + 1,
            primary_side="long",
        )
        assert result.ingested is False
        assert result.skip_reason == "stale_connection_generation"

    asyncio.run(_run())


def test_tg25_shaped_scope_isolation(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        gen25 = EvidenceScope(symbol=_SYM, live_setup_id="p5-coord-live", trade_generation=25)
        pa25 = authority
        await _confirm_fill(
            pa25,
            primary_side="long",
            position_idx=1,
            long_size="500",
            trade_generation=25,
            live_setup_id="p5-coord-live",
        )
        gen24_scope = EvidenceScope(symbol=_SYM, live_setup_id="p5-coord-live", trade_generation=24)
        assert authority.read_bundle(gen24_scope) is None
        stored = authority.read_bundle(gen25)
        assert stored is not None and Decimal(stored["current_long_qty"]) == Decimal("500")

    asyncio.run(_run())


def test_equal_timestamp_second_update_applies(authority: CentralPositionAuthority) -> None:
    async def _run() -> None:
        harness, _ = await _confirm_fill(authority, primary_side="long", position_idx=1, long_size="500", short_size="250")
        scope = harness.evidence_scope(symbol=_SYM)
        stored = authority.read_bundle(scope)
        assert stored is not None
        obs = float(stored["snapshot_timestamp"])
        ev = harness.receipt.evidence[-1]
        port = harness._recovery_port
        assert port is not None
        from hlm.exchange.bybit.rest.snapshot_compose import compose_exchange_snapshot
        from hlm.exchange.bybit.rest import BybitRestSnapshotPort, ExchangeSnapshotRequest, SnapshotSection
        from hlm.exchange.bybit.websocket.private.recovery_boundary import RestRecoveryRequest, RestRecoveryScope

        snap_port = BybitRestSnapshotPort(_fake_positions("500", "200"))
        corr = "equal-ts-corr"
        snap = compose_exchange_snapshot(
            snap_port,
            ExchangeSnapshotRequest(
                symbol=_SYM,
                requested_sections=frozenset({SnapshotSection.POSITIONS}),
                required_sections=frozenset({SnapshotSection.POSITIONS}),
            ),
            port.auth,
            correlation_id=corr,
        )
        port.compose_snapshots.append(
            (
                RestRecoveryRequest(
                    correlation_id=corr,
                    connection_instance_id=harness.connection_instance_id,
                    connection_generation=1,
                    symbols=(_SYM,),
                    scopes=frozenset({RestRecoveryScope.POSITIONS}),
                    force_fresh=True,
                ),
                snap,
            )
        )
        ev2 = replace(harness.receipt.evidence[-1], confirmation_correlation_id=corr)
        ingest_ws_rest_confirmation_evidence(
            authority=authority,
            scope=scope,
            evidence=ev2,
            recovery_port=port,
            active_connection_generation=1,
            primary_side="long",
            observation_revision_override=obs,
        )
        view = authority.read_bundle(scope)
        assert view is not None
        assert Decimal(view["current_short_qty"]) == Decimal("200")

    asyncio.run(_run())