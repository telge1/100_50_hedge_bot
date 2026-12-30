import json

import pytest

from research_charts.hlm_v2_ws_rest_confirmation_bridge_v1 import (
    apply_productive_ws_rest_tick,
)

from tests.hlm_v2.test_central_reconciliation_ws_rest_integration import (
    _open_orders_for_idx,
)

from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _SeqTransport,
    _base_fake,
    _order_fill_ws_line,
)


@pytest.fixture(autouse=True)
def mock_guards(monkeypatch):
    monkeypatch.setenv(
        "HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "1"
    )
    monkeypatch.setenv(
        "HLM_FORBID_LIVE_EXCHANGE_WRITES", "1"
    )
    monkeypatch.setenv(
        "HLM_TEST_ALLOW_EXCHANGE_MOCK", "1"
    )


@pytest.mark.parametrize(
    "primary_side,idx",
    [("long", 1), ("short", 2)]
)
def test_current_rest_not_rejected_by_old_order(
    primary_side, idx
):
    msg = json.loads(
        _order_fill_ws_line(
            idx=idx,
            updated_ms=6000
        )
    )

    rows = msg["data"]

    if isinstance(rows, dict):
        rows = [rows]
        msg["data"] = rows

    for row in rows:
        row["orderId"] = "qa-order-no-longer-open"
        row["orderStatus"] = "Triggered"
        row["cumExecQty"] = "0"
        row["leavesQty"] = row.get("qty", "1")

    transport = _SeqTransport(
        _base_fake(),
        open_orders_seq=[
            _open_orders_for_idx(idx)
        ]
    )

    out = apply_productive_ws_rest_tick(
        ws_messages=[msg],
        symbol="DOGEUSDT",
        live_setup_id="qa-rest-truth-" + primary_side,
        session_doc={
            "primary_side": primary_side,
            "trade_generation": 126,
            "order_map": {},
        },
        transport=transport,
        connection_generation=1,
        connection_instance_id="qa-offline",
    )

    assert out.enabled is True
    assert out.used_confirmation_path is True
    assert out.evidence is not None
    assert out.evidence.status.value == "confirmed"
    assert out.evidence.trading_authorized is False
    assert out.evidence.rest_request_count == 1
    assert out.open_orders_snapshot is not None
    assert out.pa_updated is True


def test_position_execution_do_not_trigger_rest():
    out = apply_productive_ws_rest_tick(
        ws_messages=[
            {"topic": "position.linear"},
            {"topic": "execution.linear"},
        ],
        symbol="DOGEUSDT",
        live_setup_id="qa-no-redundant-rest",
        session_doc={
            "primary_side": "long",
            "trade_generation": 126,
        },
        transport=object(),
        connection_generation=1,
        connection_instance_id="qa-offline",
    )

    assert out.enabled is True
    assert out.used_confirmation_path is False
    assert out.skip_reason == "no_confirmation_topics"
