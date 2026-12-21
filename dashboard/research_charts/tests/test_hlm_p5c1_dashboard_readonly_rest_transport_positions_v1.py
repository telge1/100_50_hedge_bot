"""P5C.1 — DashboardReadonlyRestTransport positions payload matches REST port parser contract."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    TransportEnvelope,
)
from research_charts.hlm_v2_bybit_legacy_read_transport_v1 import (
    LegacyReadonlyBybitTransport,
    LegacyReadonlyTransportDeps,
)
from research_charts.hlm_v2_ws_rest_confirmation_bridge_v1 import DashboardReadonlyRestTransport


class _Auth:
    def __init__(self) -> None:
        self._status = PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )

    def probe(self) -> PrivateReadAuthStatus:
        return self._status


def _long_short_bundle(*, long_size: str = "400", short_size: str = "0") -> dict:
    rows_long = []
    if Decimal(long_size) > 0:
        rows_long = [
            {
                "symbol": "DOGEUSDT",
                "positionIdx": 1,
                "size": long_size,
                "side": "Buy",
                "avgPrice": "0.05589",
            }
        ]
    rows_short = []
    if Decimal(short_size) > 0:
        rows_short = [
            {
                "symbol": "DOGEUSDT",
                "positionIdx": 2,
                "size": short_size,
                "side": "Sell",
                "avgPrice": "0.05570",
            }
        ]
    return {
        "ok": True,
        "long": rows_long,
        "short": rows_short,
        "source": "test_executor_positions",
    }


def _parse_via_dashboard(bundle: dict) -> tuple[object, TransportEnvelope]:
    executor = MagicMock()
    executor.fetch_positions.return_value = bundle
    transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=executor)
    env = transport.fetch_position_list("DOGEUSDT")
    port = BybitRestSnapshotPort(transport)
    return port.read_positions("DOGEUSDT", _Auth()), env


def _parse_via_legacy(bundle: dict):
    fetch_positions = MagicMock(return_value=bundle)
    deps = LegacyReadonlyTransportDeps(
        fetch_positions=fetch_positions,
        fetch_open_orders=lambda _s: {"ok": True, "list": []},
        get_instrument_meta=lambda _s: {"priceScale": 5},
        fetch_linear_last_price_public=lambda _s: None,
        fetch_wallet_balance=lambda: {"ok": True},
    )
    transport = LegacyReadonlyBybitTransport(deps)
    port = BybitRestSnapshotPort(transport)
    return port.read_positions("DOGEUSDT", _Auth())


def test_long_short_positions_match_legacy_parser_quantities() -> None:
    bundle = _long_short_bundle(long_size="400", short_size="250")
    dash_out, env = _parse_via_dashboard(bundle)
    legacy_out = _parse_via_legacy(bundle)
    assert dash_out.ok and legacy_out.ok
    assert len(dash_out.long_legs) == len(legacy_out.long_legs) == 1
    assert len(dash_out.short_legs) == len(legacy_out.short_legs) == 1
    assert Decimal(dash_out.long_legs[0].size) == Decimal(legacy_out.long_legs[0].size) == Decimal("400")
    assert Decimal(dash_out.short_legs[0].size) == Decimal(legacy_out.short_legs[0].size) == Decimal("250")
    assert "long" in (env.payload or {})
    assert "short" in (env.payload or {})
    assert "result" not in (env.payload or {})


def test_confirmed_flat_positions() -> None:
    bundle = _long_short_bundle(long_size="0", short_size="0")
    out, _env = _parse_via_dashboard(bundle)
    assert out.ok
    assert out.confirmed_flat
    assert len(out.long_legs) == 0
    assert len(out.short_legs) == 0


def test_transport_failure_rejected() -> None:
    executor = MagicMock()
    executor.fetch_positions.side_effect = RuntimeError("exchange_down")
    transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=executor)
    env = transport.fetch_position_list("DOGEUSDT")
    assert env.ok is False
    port = BybitRestSnapshotPort(transport)
    out = port.read_positions("DOGEUSDT", _Auth())
    assert not out.ok
    assert out.outcome == ExchangeReadOutcome.UNAVAILABLE


def test_invalid_bundle_not_ok_rejected() -> None:
    executor = MagicMock()
    executor.fetch_positions.return_value = {"ok": False, "error": "read_failed"}
    transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=executor)
    env = transport.fetch_position_list("DOGEUSDT")
    assert env.ok is False
    port = BybitRestSnapshotPort(transport)
    out = port.read_positions("DOGEUSDT", _Auth())
    assert not out.ok


def test_missing_long_short_keys_not_false_flat() -> None:
    bundle = {"ok": True, "source": "broken_producer"}
    executor = MagicMock()
    executor.fetch_positions.return_value = bundle
    transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=executor)
    env = transport.fetch_position_list("DOGEUSDT")
    assert env.ok is False
    port = BybitRestSnapshotPort(transport)
    out = port.read_positions("DOGEUSDT", _Auth())
    assert not out.ok
    assert not out.confirmed_flat


def test_none_or_non_dict_legs_rejected_not_false_flat() -> None:
    for bundle in (
        {"ok": True, "long": None, "short": [], "source": "x"},
        {"ok": True, "long": [], "short": None, "source": "x"},
        {"ok": True, "long": ["junk"], "short": [], "source": "x"},
        {"ok": True, "long": [], "short": [42], "source": "x"},
    ):
        executor = MagicMock()
        executor.fetch_positions.return_value = bundle
        transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=executor)
        env = transport.fetch_position_list("DOGEUSDT")
        assert env.ok is False, bundle
        out = BybitRestSnapshotPort(transport).read_positions("DOGEUSDT", _Auth())
        assert not out.ok
        assert not out.confirmed_flat


def test_malformed_size_rejected_not_false_flat() -> None:
    bundle = {
        "ok": True,
        "long": [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "abc", "side": "Buy"}],
        "short": [],
        "source": "x",
    }
    executor = MagicMock()
    executor.fetch_positions.return_value = bundle
    transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=executor)
    env = transport.fetch_position_list("DOGEUSDT")
    assert env.ok is False
    out = BybitRestSnapshotPort(transport).read_positions("DOGEUSDT", _Auth())
    assert not out.ok
    assert not out.confirmed_flat


def test_result_list_envelope_would_be_invalid_payload() -> None:
    """Regression guard: raw Bybit list envelope is not the parser contract."""
    port = BybitRestSnapshotPort(
        DashboardReadonlyRestTransport(symbol="DOGEUSDT", executor=MagicMock())
    )

    class _ListOnlyTransport:
        def fetch_position_list(self, symbol: str) -> TransportEnvelope:
            return TransportEnvelope(
                ok=True,
                payload={"retCode": 0, "result": {"list": [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "1"}]}},
            )

    port._transport = _ListOnlyTransport()  # type: ignore[attr-defined]
    out = port.read_positions("DOGEUSDT", _Auth())
    assert out.outcome == ExchangeReadOutcome.INVALID_PAYLOAD
    assert not out.ok