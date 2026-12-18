"""Legacy bridge — default off, V2 path uses injectable transport."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_v2_bybit_rest_bridge_v1 import (  # noqa: E402
    auth_probe_from_legacy_status,
    instrument_meta_dict_via_v2,
    positions_dict_via_v2,
    v2_rest_port_enabled,
)
from hlm.exchange.bybit.rest import FakeBybitRestTransport, TransportEnvelope  # noqa: E402

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"


def test_v2_port_flag_default_off(monkeypatch) -> None:
    monkeypatch.delenv("HLM_V2_BYBIT_REST_PORT", raising=False)
    assert v2_rest_port_enabled() is False


def test_v2_port_flag_explicit_on(monkeypatch) -> None:
    monkeypatch.setenv("HLM_V2_BYBIT_REST_PORT", "1")
    assert v2_rest_port_enabled() is True


def test_bridge_instrument_dict_matches_v2_normalize(monkeypatch) -> None:
    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        instruments={
            "DOGEUSDT": TransportEnvelope(
                ok=True,
                payload={"retCode": 0, "result": {"list": [item]}},
            )
        }
    )
    meta = instrument_meta_dict_via_v2("DOGEUSDT", transport=transport)
    assert meta is not None
    assert meta["tick_size"] == "0.00001"
    assert meta["source"] == "bybit_instruments_info_public"


def test_bridge_positions_auth_blocked(monkeypatch) -> None:
    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    transport = FakeBybitRestTransport(
        positions={"DOGEUSDT": TransportEnvelope(ok=True, payload=rows)}
    )
    probe = auth_probe_from_legacy_status(
        {"private_read_enabled": False, "reason": "blocked", "order_execution_disabled": True}
    )
    out = positions_dict_via_v2("DOGEUSDT", transport=transport, auth=probe)
    assert out["ok"] is False