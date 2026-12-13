"""Bybit REST snapshot port — transport, auth, and fail-closed semantics."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    FakeBybitRestTransport,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    TransportEnvelope,
)

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"


class _Auth:
    def __init__(self, status: PrivateReadAuthStatus) -> None:
        self._status = status

    def probe(self) -> PrivateReadAuthStatus:
        return self._status


def _fake_transport(*, positions_rows: list | None = None, instrument_ok: bool = True) -> FakeBybitRestTransport:
    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport()
    if instrument_ok:
        transport.instruments["DOGEUSDT"] = TransportEnvelope(
            ok=True,
            payload={"retCode": 0, "result": {"list": [item]}},
            source="fake",
        )
    else:
        transport.instruments["DOGEUSDT"] = TransportEnvelope(
            ok=False,
            ret_code=10001,
            message="instrument_error",
            source="fake",
        )
    transport.tickers["DOGEUSDT"] = TransportEnvelope(
        ok=True,
        payload={"retCode": 0, "result": {"list": [{"lastPrice": "0.10100"}]}},
        source="fake",
    )
    if positions_rows is not None:
        transport.positions["DOGEUSDT"] = TransportEnvelope(ok=True, payload=positions_rows, source="fake")
    return transport


def test_read_positions_long_short() -> None:
    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    port = BybitRestSnapshotPort(_fake_transport(positions_rows=rows))
    auth = _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )
    )
    out = port.read_positions("DOGEUSDT", auth)
    assert out.ok
    assert len(out.long_legs) == 1
    assert len(out.short_legs) == 1
    assert Decimal(out.long_legs[0].size) == Decimal("400")


def test_confirmed_flat_positions() -> None:
    port = BybitRestSnapshotPort(_fake_transport(positions_rows=[]))
    auth = _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )
    )
    out = port.read_positions("DOGEUSDT", auth)
    assert out.ok
    assert out.confirmed_flat


def test_auth_blocked_not_flat() -> None:
    port = BybitRestSnapshotPort(_fake_transport(positions_rows=[]))
    auth = _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.BLOCKED,
            private_read_enabled=False,
            reason="private read requires HLM_PRIVATE_READ_ENABLED=1",
        )
    )
    out = port.read_positions("DOGEUSDT", auth)
    assert out.outcome == ExchangeReadOutcome.AUTH_BLOCKED
    assert not out.ok
    assert not out.confirmed_flat
    legacy = out.to_legacy_positions_dict()
    assert legacy["ok"] is False


def test_unavailable_positions_not_zero_confirmation() -> None:
    transport = _fake_transport()
    port = BybitRestSnapshotPort(transport)
    auth = _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )
    )
    out = port.read_positions("DOGEUSDT", auth)
    assert out.outcome == ExchangeReadOutcome.UNAVAILABLE
    assert not out.ok
    assert not out.confirmed_flat


def test_exchange_error_instrument() -> None:
    port = BybitRestSnapshotPort(_fake_transport(positions_rows=[], instrument_ok=False))
    out = port.read_instrument_meta("DOGEUSDT")
    assert out.outcome == ExchangeReadOutcome.EXCHANGE_ERROR
    assert out.meta is None


def test_exchange_snapshot_bundle() -> None:
    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    port = BybitRestSnapshotPort(_fake_transport(positions_rows=rows))
    auth = _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )
    )
    snap = port.read_exchange_snapshot("DOGEUSDT", auth)
    assert snap.instrument_available
    assert snap.positions_available
    assert snap.reference_price == Decimal("0.10100")