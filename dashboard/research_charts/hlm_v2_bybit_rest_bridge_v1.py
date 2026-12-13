"""Opt-in bridge from legacy callers to the V2 read-only REST snapshot port."""

from __future__ import annotations

import os
from typing import Any

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    HistoryQueryScope,
    PrivateReadAuthProbe,
    PrivateReadAuthStatus,
    ReadonlyBybitRestTransport,
)


def v2_rest_port_enabled() -> bool:
    """Explicit dev flag — default off preserves legacy production paths."""
    return os.environ.get("HLM_V2_BYBIT_REST_PORT", "").strip() == "1"


def build_v2_snapshot_port(transport: ReadonlyBybitRestTransport) -> BybitRestSnapshotPort:
    return BybitRestSnapshotPort(transport)


def instrument_meta_dict_via_v2(
    symbol: str,
    *,
    transport: ReadonlyBybitRestTransport,
) -> dict[str, Any] | None:
    """V2 path — requires injectable transport (tests / controlled dev harness)."""
    port = BybitRestSnapshotPort(transport)
    result = port.read_instrument_meta(symbol)
    if not result.ok or result.meta is None:
        return None
    return result.meta.to_legacy_dict()


def positions_dict_via_v2(
    symbol: str,
    *,
    transport: ReadonlyBybitRestTransport,
    auth: PrivateReadAuthProbe,
) -> dict[str, Any]:
    port = BybitRestSnapshotPort(transport)
    result = port.read_positions(symbol, auth)
    return result.to_legacy_positions_dict()


def open_orders_dict_via_v2(
    symbol: str,
    *,
    transport: ReadonlyBybitRestTransport,
    auth: PrivateReadAuthProbe,
) -> dict[str, Any]:
    port = BybitRestSnapshotPort(transport)
    result = port.read_open_orders(symbol, auth)
    return result.to_legacy_dict()


def wallet_dict_via_v2(
    *,
    transport: ReadonlyBybitRestTransport,
    auth: PrivateReadAuthProbe,
    account_type: str = "UNIFIED",
) -> dict[str, Any]:
    port = BybitRestSnapshotPort(transport)
    result = port.read_wallet(auth, account_type=account_type)
    return result.to_legacy_dict()


def order_history_dict_via_v2(
    *,
    transport: ReadonlyBybitRestTransport,
    auth: PrivateReadAuthProbe,
    scope: HistoryQueryScope,
) -> dict[str, Any]:
    port = BybitRestSnapshotPort(transport)
    result = port.read_order_history(auth, scope)
    return result.to_legacy_dict()


class _StaticAuthProbe:
    def __init__(self, status: PrivateReadAuthStatus) -> None:
        self._status = status

    def probe(self) -> PrivateReadAuthStatus:
        return self._status


def auth_probe_from_legacy_status(payload: dict[str, Any]) -> PrivateReadAuthProbe:
    from hlm.exchange.bybit.rest import auth_status_from_legacy_dict

    return _StaticAuthProbe(auth_status_from_legacy_dict(payload))