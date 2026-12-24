"""SHORT TG60 reduced parity — synthetic observation mapping for bound exit legs.

Direction-dependent side / stopOrderType in `_observation_for_bound_exit_leg`
(`hlm_flat_accounting_recovery_v1`):

- long_tp: Sell / TakeProfit
- short_sl: Buy / StopLoss
- short_tp: Buy / TakeProfit
- long_sl: Sell / StopLoss

Persisted order-authority rows keep priority over the synthetic mapping.
"""

from __future__ import annotations

import pytest

from research_charts import hlm_flat_accounting_recovery_v1 as flat


@pytest.fixture
def synth_capture(monkeypatch):
    captured: list[dict] = []

    def _fake_ingest(row: dict) -> dict:
        captured.append(dict(row))
        return {"observation": dict(row)}

    monkeypatch.setattr(flat, "get_order_observation", lambda **kw: None)
    monkeypatch.setattr(flat, "ingest_ws_order_row", _fake_ingest)
    return captured


def _row() -> dict:
    return {
        "order_id": "oid-exit-1",
        "position_idx": 1,
        "qty": "125",
        "ws_order_status": "Filled",
        "ws_cum_exec_qty": "125",
        "ws_trigger_price": "0.04820",
        "ws_updated_time_ms": "1700000000000",
    }


@pytest.mark.parametrize(
    "leg_key,expected_side,expected_stop",
    [
        ("long_tp", "Sell", "TakeProfit"),
        ("short_tp", "Buy", "TakeProfit"),
        ("short_sl", "Buy", "StopLoss"),
        ("long_sl", "Sell", "StopLoss"),
    ],
)
def test_bound_exit_leg_synthetic_side_stop_and_authority_priority(
    synth_capture, leg_key, expected_side, expected_stop
):
    obs = flat._observation_for_bound_exit_leg({}, symbol="DOGEUSDT", leg_key=leg_key, row=_row())
    assert synth_capture, "synthetic observation must be ingested"
    assert synth_capture[-1]["side"] == expected_side
    assert synth_capture[-1]["stopOrderType"] == expected_stop
    assert obs["side"] == expected_side
    assert obs["stopOrderType"] == expected_stop

    authority_row = {
        "orderId": "oid-exit-1",
        "side": "AUTHORITY-SIDE-UNTOUCHED",
        "stopOrderType": "AUTHORITY-STOP-UNTOUCHED",
        "orderStatus": "Filled",
    }
    session = {"order_authority": {"by_order_id": {"oid-exit-1": authority_row}}}
    before = len(synth_capture)
    obs_auth = flat._observation_for_bound_exit_leg(
        session, symbol="DOGEUSDT", leg_key=leg_key, row=_row()
    )
    assert obs_auth == authority_row
    assert len(synth_capture) == before
