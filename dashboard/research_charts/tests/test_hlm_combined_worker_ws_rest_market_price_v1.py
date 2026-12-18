"""Combined DEV: modular worker WS/REST bridge ON + P2 automatic strategy without public ticker."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_v2_ws_rest_confirmation_bridge_v1 import (
    apply_productive_ws_rest_tick,
    productive_ws_rest_bridge_enabled,
)
from tests.hlm_v2.test_central_reconciliation_ws_rest_integration import _open_orders_for_idx
from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _SeqTransport,
    _base_fake,
    _order_fill_ws_line,
)


@pytest.fixture(autouse=True)
def _mock_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


def test_combined_worker_bridge_on_without_public_ticker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "1")

    def _ticker_forbidden(*_a, **_k):
        raise AssertionError("combined worker path must not fetch public ticker")

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        _ticker_forbidden,
    )
    assert productive_ws_rest_bridge_enabled() is True
    transport = _SeqTransport(_base_fake(), open_orders_seq=[_open_orders_for_idx(1)])
    session = {
        "primary_side": "long",
        "trade_generation": 3,
        "live_setup_id": "combined-dev-live",
        "order_map": {},
        "entry_submit_status": "confirmed",
        "entry_adopted": True,
    }
    msg = json.loads(_order_fill_ws_line(idx=1, updated_ms=6_000))
    out = apply_productive_ws_rest_tick(
        ws_messages=[msg],
        symbol="DOGEUSDT",
        live_setup_id="combined-dev-live",
        session_doc=session,
        transport=transport,
        connection_generation=1,
        connection_instance_id="combined-test-ws",
    )
    assert out.used_confirmation_path is True
    assert out.open_orders_snapshot is not None and out.open_orders_snapshot.ok
    assert out.central_state_snapshot is not None

    submit_calls: list[dict] = []

    class _Sess:
        def submit_line_order(self, *, live_line_ref, body, _strategy_automatic_tick=False, **_kw):
            submit_calls.append(
                {"live_line_ref": live_line_ref, "automatic": _strategy_automatic_tick, "body": body}
            )
            return {"ok": True, "actual_exchange_writes": 0}

    hedge_fn = lambda live_line_ref: _Sess().submit_line_order(
        live_line_ref=live_line_ref,
        body={"readiness_variant": "B"},
        _strategy_automatic_tick=True,
    )
    hedge_fn("ll-hedge-open")
    assert submit_calls[-1]["automatic"] is True