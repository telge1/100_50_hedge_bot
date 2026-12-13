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