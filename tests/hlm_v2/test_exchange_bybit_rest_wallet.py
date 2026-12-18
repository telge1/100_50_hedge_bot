"""Wallet REST port — fail-closed, bridge, precision."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    FakeBybitRestTransport,
    MonetaryFieldState,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    TransportEnvelope,
    wallet_available_usdt_from_legacy_wallet,
)

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_v2_bybit_rest_bridge_v1 import (  # noqa: E402
    auth_probe_from_legacy_status,
    wallet_dict_via_v2,
)


class _Auth:
    def __init__(self, status: PrivateReadAuthStatus) -> None:
        self._status = status

    def probe(self) -> PrivateReadAuthStatus:
        return self._status


def _wallet_transport(fixture: str) -> FakeBybitRestTransport:
    payload = json.loads((_FIX / fixture).read_text(encoding="utf-8"))
    return FakeBybitRestTransport(
        wallet={"UNIFIED": TransportEnvelope(ok=True, payload=payload, source="fake")}
    )


def test_read_wallet_success() -> None:
    port = BybitRestSnapshotPort(_wallet_transport("wallet_unified_usdt.json"))
    out = port.read_wallet(
        _Auth(
            PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.AUTHENTICATED,
                private_read_enabled=True,
            )
        )
    )
    assert out.ok
    acct = out.primary_account
    assert acct is not None
    assert acct.total_available_balance.state == MonetaryFieldState.PRESENT
    assert acct.total_available_balance.value == Decimal("100000.25")
    legacy = out.to_legacy_dict()
    assert wallet_available_usdt_from_legacy_wallet(legacy) == "99000.00"


def test_auth_blocked_not_zero_wallet() -> None:
    port = BybitRestSnapshotPort(_wallet_transport("wallet_unified_usdt.json"))
    out = port.read_wallet(
        _Auth(
            PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.BLOCKED,
                private_read_enabled=False,
            )
        )
    )
    assert out.outcome == ExchangeReadOutcome.AUTH_BLOCKED
    assert out.to_legacy_dict()["ok"] is False


def test_empty_list_incomplete_not_confirmed_zero() -> None:
    transport = FakeBybitRestTransport(
        wallet={
            "UNIFIED": TransportEnvelope(
                ok=True,
                payload={"ok": True, "result": {"list": []}},
            )
        }
    )
    port = BybitRestSnapshotPort(transport)
    out = port.read_wallet(
        _Auth(
            PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.AUTHENTICATED,
                private_read_enabled=True,
            )
        )
    )
    assert out.outcome == ExchangeReadOutcome.INCOMPLETE_DATA
    assert not out.ok


def test_bridge_wallet_dict() -> None:
    probe = auth_probe_from_legacy_status({"private_read_enabled": True, "order_execution_disabled": True})
    out = wallet_dict_via_v2(
        transport=_wallet_transport("wallet_unified_usdt.json"),
        auth=probe,
    )
    assert out["ok"] is True
    assert out["order_writes_disabled"] is True