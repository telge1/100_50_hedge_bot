"""Open orders REST port — fail-closed, pagination, bridge."""

from __future__ import annotations

import json
import sys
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

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_v2_bybit_rest_bridge_v1 import (  # noqa: E402
    auth_probe_from_legacy_status,
    open_orders_dict_via_v2,
    v2_rest_port_enabled,
)


class _Auth:
    def __init__(self, status: PrivateReadAuthStatus) -> None:
        self._status = status

    def probe(self) -> PrivateReadAuthStatus:
        return self._status


def _auth_ok() -> _Auth:
    return _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )
    )


def _open_orders_envelope(fixture_name: str, *, pagination_complete: bool = True) -> TransportEnvelope:
    raw = json.loads((_FIX / fixture_name).read_text(encoding="utf-8"))
    if not pagination_complete:
        raw["pages"][0]["pagination_complete"] = False
    return TransportEnvelope(ok=True, payload=raw, source="fake")


def test_confirmed_empty_open_orders() -> None:
    transport = FakeBybitRestTransport(
        open_orders={
            "DOGEUSDT": TransportEnvelope(
                ok=True,
                payload={
                    "pages": [
                        {"order_filter": "Order", "rows": [], "pagination_complete": True},
                        {"order_filter": "StopOrder", "rows": [], "pagination_complete": True},
                    ]
                },
            )
        }
    )
    port = BybitRestSnapshotPort(transport)
    out = port.read_open_orders("DOGEUSDT", _auth_ok())
    assert out.ok
    assert out.confirmed_empty
    assert out.snapshot_complete


def test_auth_blocked_not_empty() -> None:
    transport = FakeBybitRestTransport(
        open_orders={"DOGEUSDT": _open_orders_envelope("open_order_pages_mixed.json")}
    )
    port = BybitRestSnapshotPort(transport)
    auth = _Auth(
        PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.BLOCKED,
            private_read_enabled=False,
            reason="blocked",
        )
    )
    out = port.read_open_orders("DOGEUSDT", auth)
    assert out.outcome == ExchangeReadOutcome.AUTH_BLOCKED
    assert not out.ok
    assert not out.confirmed_empty
    assert out.to_legacy_dict()["ok"] is False


def test_unavailable_not_confirmed_empty() -> None:
    transport = FakeBybitRestTransport(
        open_orders={"DOGEUSDT": TransportEnvelope(ok=False, message="transport_down")}
    )
    port = BybitRestSnapshotPort(transport)
    out = port.read_open_orders("DOGEUSDT", _auth_ok())
    assert out.outcome == ExchangeReadOutcome.UNAVAILABLE
    assert not out.confirmed_empty


def test_incomplete_pagination_not_authoritative() -> None:
    transport = FakeBybitRestTransport(
        open_orders={"DOGEUSDT": _open_orders_envelope("open_order_pages_mixed.json", pagination_complete=False)}
    )
    port = BybitRestSnapshotPort(transport)
    out = port.read_open_orders("DOGEUSDT", _auth_ok())
    assert out.outcome == ExchangeReadOutcome.INCOMPLETE_PAGINATION
    assert not out.ok
    assert not out.snapshot_complete
    assert not out.confirmed_empty


def test_mixed_open_orders_via_port() -> None:
    transport = FakeBybitRestTransport(
        open_orders={"DOGEUSDT": _open_orders_envelope("open_order_pages_mixed.json")}
    )
    port = BybitRestSnapshotPort(transport)
    out = port.read_open_orders("DOGEUSDT", _auth_ok())
    assert out.ok
    assert len(out.orders) == 3
    link_ids = {o.order_link_id for o in out.orders}
    assert "h:aaa:bbb" in link_ids


def test_bridge_open_orders_default_flag_off(monkeypatch) -> None:
    monkeypatch.delenv("HLM_V2_BYBIT_REST_PORT", raising=False)
    assert v2_rest_port_enabled() is False


def test_bridge_open_orders_via_v2(monkeypatch) -> None:
    monkeypatch.setenv("HLM_V2_BYBIT_REST_PORT", "1")
    transport = FakeBybitRestTransport(
        open_orders={"DOGEUSDT": _open_orders_envelope("open_order_pages_mixed.json")}
    )
    probe = auth_probe_from_legacy_status({"private_read_enabled": True, "order_execution_disabled": True})
    out = open_orders_dict_via_v2("DOGEUSDT", transport=transport, auth=probe)
    assert out["ok"] is True
    assert len(out["orders"]) == 3