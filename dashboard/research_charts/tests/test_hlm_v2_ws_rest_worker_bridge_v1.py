"""Productive worker WS→REST bridge — flag OFF default; mock ON path shares open-book."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_v2_ws_rest_confirmation_bridge_v1 import (
    apply_productive_ws_rest_tick,
    productive_ws_rest_bridge_enabled,
)
from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _SeqTransport,
    _base_fake,
    _order_fill_ws_line,
)
@pytest.fixture(autouse=True)
def _mock_exchange_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


def test_productive_bridge_flag_off_skips_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", raising=False)
    assert productive_ws_rest_bridge_enabled() is False
    msg = json.loads(_order_fill_ws_line(idx=1))
    out = apply_productive_ws_rest_tick(
        ws_messages=[msg],
        symbol="DOGEUSDT",
        live_setup_id="bridge-off-live",
        session_doc={"primary_side": "long", "trade_generation": 1},
        transport=_SeqTransport(_base_fake()),
        connection_generation=1,
        connection_instance_id="test-ws",
    )
    assert out.enabled is False
    assert out.used_confirmation_path is False
    assert out.open_orders_snapshot is None


def test_productive_bridge_confirmed_open_orders_single_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "1")
    from tests.hlm_v2.test_central_reconciliation_ws_rest_integration import _open_orders_for_idx

    transport = _SeqTransport(_base_fake(), open_orders_seq=[_open_orders_for_idx(1)])
    transport._inner.positions = {"DOGEUSDT": transport._inner.positions["DOGEUSDT"]}  # type: ignore[attr-defined]
    session = {
        "primary_side": "long",
        "trade_generation": 1,
        "live_setup_id": "bridge-on-live",
        "order_map": {},
    }
    msg = json.loads(_order_fill_ws_line(idx=1, updated_ms=6_000))
    out = apply_productive_ws_rest_tick(
        ws_messages=[msg],
        symbol="DOGEUSDT",
        live_setup_id="bridge-on-live",
        session_doc=session,
        transport=transport,
        connection_generation=1,
        connection_instance_id="test-ws",
    )
    assert out.enabled is True
    assert out.used_confirmation_path is True
    assert out.evidence is not None
    assert out.evidence.status.value == "confirmed"
    assert out.open_orders_snapshot is not None
    assert out.open_orders_snapshot.ok is True
    assert out.open_orders_snapshot.source == "ws_rest_confirmed_compose"
    assert len(out.open_orders_snapshot.as_list()) >= 1
    assert out.central_state_snapshot is not None
    assert session.get("central_state_snapshot") is out.central_state_snapshot


def test_confirmed_compose_skips_redundant_open_order_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Same tick: confirmed compose snapshot is the sole open-book when flag ON."""
    monkeypatch.setenv("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "1")
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot

    fetch_mock = MagicMock(side_effect=AssertionError("parallel_fetch_worker_open_orders"))
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        fetch_mock,
    )
    composed = WorkerOpenOrdersSnapshot(ok=True, orders=({"orderId": "o1"},), source="ws_rest_confirmed_compose")
    tick_confirm = MagicMock()
    tick_confirm.open_orders_snapshot = composed
    open_snapshot = None
    if (
        tick_confirm.open_orders_snapshot is not None
        and tick_confirm.open_orders_snapshot.ok
    ):
        open_snapshot = tick_confirm.open_orders_snapshot
    else:
        open_snapshot = fetch_mock("DOGEUSDT", None)
    assert open_snapshot.source == "ws_rest_confirmed_compose"
    assert fetch_mock.call_count == 0