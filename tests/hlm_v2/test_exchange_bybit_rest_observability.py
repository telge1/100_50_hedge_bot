"""REST adapter structured observability — routing and redaction."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import pytest

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    FakeBybitRestTransport,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    TransportEnvelope,
)
from hlm.observability import ComponentId, configure_observability, shutdown_observability

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"


class _Auth:
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )


@pytest.fixture
def obs_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()


def test_rest_adapter_log_routing_no_credentials(obs_env, caplog) -> None:
    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        instruments={
            "DOGEUSDT": TransportEnvelope(
                ok=True,
                payload={"retCode": 0, "result": {"list": [item]}},
            )
        }
    )
    caplog.set_level(logging.INFO, logger="hlm.obs.rest_adapter")
    port = BybitRestSnapshotPort(transport)
    port.read_instrument_meta("DOGEUSDT")
    time.sleep(0.05)
    rest_path = obs_env.log_path_for(ComponentId.REST_ADAPTER)
    assert rest_path.is_file()
    text = rest_path.read_text(encoding="utf-8")
    assert "rest_read_instrument_meta" in text
    assert "BYBIT_API" not in text
    assert "secret" not in text.lower()


def test_open_orders_observability_routing(obs_env) -> None:
    class _Auth:
        def probe(self) -> PrivateReadAuthStatus:
            return PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.AUTHENTICATED,
                private_read_enabled=True,
            )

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
    port.read_open_orders("DOGEUSDT", _Auth())
    time.sleep(0.05)
    rest_path = obs_env.log_path_for(ComponentId.REST_ADAPTER)
    assert "rest_read_open_orders" in rest_path.read_text(encoding="utf-8")


def test_wallet_observability_no_balance_values(obs_env) -> None:
    payload = json.loads((_FIX / "wallet_unified_usdt.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        wallet={"UNIFIED": TransportEnvelope(ok=True, payload=payload)}
    )
    port = BybitRestSnapshotPort(transport)
    port.read_wallet(_Auth())
    time.sleep(0.05)
    text = obs_env.log_path_for(ComponentId.REST_ADAPTER).read_text(encoding="utf-8")
    assert "rest_read_wallet" in text
    assert "100000.25" not in text
    assert "99000" not in text


def test_execution_history_observability_routing(obs_env) -> None:
    from hlm.exchange.bybit.rest import HistoryQueryScope, history_scope_key

    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1")
    payload = json.loads((_FIX / "execution_fills_multi.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        execution_list={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )
    port = BybitRestSnapshotPort(transport)
    port.read_execution_history(_Auth(), scope)
    time.sleep(0.05)
    text = obs_env.log_path_for(ComponentId.REST_ADAPTER).read_text(encoding="utf-8")
    assert "rest_read_execution_history" in text
    assert "page_count" in text


def test_history_observability_routing(obs_env) -> None:
    from hlm.exchange.bybit.rest import HistoryQueryScope, history_scope_key

    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1")
    payload = json.loads((_FIX / "order_history_partial.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        order_history={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )
    port = BybitRestSnapshotPort(transport)
    port.read_order_history(_Auth(), scope)
    time.sleep(0.05)
    text = obs_env.log_path_for(ComponentId.REST_ADAPTER).read_text(encoding="utf-8")
    assert "rest_read_order_history" in text
    assert "ord-partial-1" not in text