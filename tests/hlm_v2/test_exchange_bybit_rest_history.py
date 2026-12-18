"""Order and execution history REST port."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    FakeBybitRestTransport,
    HistoryQueryScope,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    TransportEnvelope,
    history_scope_key,
)

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_v2_bybit_rest_bridge_v1 import (  # noqa: E402
    auth_probe_from_legacy_status,
    order_history_dict_via_v2,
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


def test_execution_history_partial_fills() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1", limit=100)
    payload = json.loads((_FIX / "execution_fills_multi.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        execution_list={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )
    out = BybitRestSnapshotPort(transport).read_execution_history(_auth_ok(), scope)
    assert out.ok
    assert len(out.executions) == 2
    assert out.executions[0].execution_id == "exec-001"
    assert out.executions[1].exec_fee == Decimal("0.0005")
    assert out.executions[1].fee_currency == "BTC"


def test_execution_incomplete_pagination_not_empty_proof() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1")
    payload = json.loads((_FIX / "execution_fills_multi.json").read_text(encoding="utf-8"))
    payload["pagination_complete"] = False
    payload["nextPageCursor"] = "more"
    transport = FakeBybitRestTransport(
        execution_list={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )
    out = BybitRestSnapshotPort(transport).read_execution_history(_auth_ok(), scope)
    assert out.outcome == ExchangeReadOutcome.INCOMPLETE_PAGINATION
    assert not out.ok
    assert not out.confirmed_empty_in_scope


def test_order_history_auth_blocked() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="x")
    transport = FakeBybitRestTransport()
    out = BybitRestSnapshotPort(transport).read_order_history(
        _Auth(
            PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.BLOCKED,
                private_read_enabled=False,
            )
        ),
        scope,
    )
    assert out.outcome == ExchangeReadOutcome.AUTH_BLOCKED
    assert out.to_legacy_dict()["ok"] is False


def test_bridge_order_history() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1")
    payload = json.loads((_FIX / "order_history_partial.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        order_history={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )
    probe = auth_probe_from_legacy_status({"private_read_enabled": True, "order_execution_disabled": True})
    out = order_history_dict_via_v2(transport=transport, auth=probe, scope=scope)
    assert out["ok"] is True
    assert len(out["orders"]) == 1