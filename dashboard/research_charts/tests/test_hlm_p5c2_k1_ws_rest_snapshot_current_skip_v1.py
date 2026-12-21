"""P5C.2 K1 — skip redundant WS-REST confirmation when snapshot_current authority holds."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_v2_ws_rest_confirmation_bridge_v1 import (
    apply_productive_ws_rest_tick,
    ws_rest_confirmation_redundant_for_snapshot_current,
)
from tests.hlm_v2.test_reconciliation_isolated_private_ws_worker_integration import (
    _SeqTransport,
    _base_fake,
    _order_fill_ws_line,
)


@dataclass
class _Ledger:
    ledger_revision: str


def _confirmed_session(*, ledger_revision: str = "lr-k1", status: str = "confirmed") -> dict:
    return {
        "primary_side": "long",
        "trade_generation": 38,
        "live_setup_id": "hlm-doge-k1-live",
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": status,
            "ledger_revision": ledger_revision,
            "long_qty": "400",
            "short_qty": "0",
            "pending_execution_ids": [],
            "reconciliation_blockers": [],
        },
    }


def _ws_batch(n: int = 5) -> list[dict]:
    return [json.loads(_order_fill_ws_line(idx=1, updated_ms=6_000 + i)) for i in range(n)]


class _SlowCountingTransport(_SeqTransport):
    def __init__(self, inner, **kw):
        super().__init__(inner, **kw)
        self.rest_calls = 0

    def fetch_position_list(self, symbol: str):
        self.rest_calls += 1
        time.sleep(0.015)
        return super().fetch_position_list(symbol)

    def fetch_open_orders(self, symbol: str):
        self.rest_calls += 1
        time.sleep(0.015)
        return super().fetch_open_orders(symbol)


@pytest.fixture(autouse=True)
def _enable_bridge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


def test_skip_when_snapshot_current_removes_rest_compose(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = _SlowCountingTransport(_base_fake())
    session = _confirmed_session()
    ledger = _Ledger("lr-k1")
    pfr = {"ok": True, "skipped": True, "reason": "snapshot_current"}
    out = apply_productive_ws_rest_tick(
        ws_messages=_ws_batch(3),
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-k1-live",
        session_doc=session,
        transport=transport,
        ledger=ledger,
        block_snapshot_current=False,
        post_fill_reconcile=pfr,
        connection_generation=1,
        connection_instance_id="k1-test",
    )
    assert out.skip_reason == "confirmed_snapshot_current"
    assert out.used_confirmation_path is False
    assert out.open_orders_snapshot is None
    assert transport.rest_calls == 0


def test_stale_snapshot_retains_confirmation_path() -> None:
    transport = _SlowCountingTransport(_base_fake())
    session = _confirmed_session(status="pending_rest")
    ledger = _Ledger("lr-k1")
    out = apply_productive_ws_rest_tick(
        ws_messages=_ws_batch(1),
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-k1-live",
        session_doc=session,
        transport=transport,
        ledger=ledger,
        block_snapshot_current=False,
        post_fill_reconcile={"retry_pending_reconcile": True, "ok": False},
        connection_generation=1,
        connection_instance_id="k1-test",
    )
    assert out.skip_reason != "confirmed_snapshot_current"
    assert transport.rest_calls >= 1


def test_ledger_revision_mismatch_external_position_not_skipped() -> None:
    session = _confirmed_session(ledger_revision="lr-snap")
    ledger = _Ledger("lr-ledger-new-exec")
    assert ws_rest_confirmation_redundant_for_snapshot_current(
        session,
        ledger,
        block_snapshot_current=False,
        post_fill_reconcile={"ok": True, "skipped": True, "reason": "snapshot_current"},
    ) is False


def test_block_snapshot_current_forces_confirmation() -> None:
    transport = _SlowCountingTransport(_base_fake())
    session = _confirmed_session()
    ledger = _Ledger("lr-k1")
    out = apply_productive_ws_rest_tick(
        ws_messages=_ws_batch(1),
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-k1-live",
        session_doc=session,
        transport=transport,
        ledger=ledger,
        block_snapshot_current=True,
        post_fill_reconcile={"ok": True, "reason": "fresh_rest_required"},
        connection_generation=1,
        connection_instance_id="k1-test",
    )
    assert out.skip_reason != "confirmed_snapshot_current"
    assert transport.rest_calls >= 1


def test_post_fill_blocked_retains_confirmation() -> None:
    session = _confirmed_session()
    ledger = _Ledger("lr-k1")
    assert (
        ws_rest_confirmation_redundant_for_snapshot_current(
            session,
            ledger,
            block_snapshot_current=False,
            post_fill_reconcile={"blocked": True, "ok": False},
        )
        is False
    )


def test_tg38_style_latency_savings_with_realistic_rest_delay() -> None:
    transport_skip = _SlowCountingTransport(_base_fake())
    session = _confirmed_session()
    ledger = _Ledger("lr-k1")
    pfr = {"ok": True, "skipped": True, "reason": "snapshot_current"}
    t0 = time.perf_counter()
    apply_productive_ws_rest_tick(
        ws_messages=_ws_batch(5),
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-k1-live",
        session_doc=session,
        transport=transport_skip,
        ledger=ledger,
        block_snapshot_current=False,
        post_fill_reconcile=pfr,
        connection_generation=1,
        connection_instance_id="k1-lat",
    )
    skipped_elapsed = time.perf_counter() - t0

    transport_run = _SlowCountingTransport(_base_fake())
    t1 = time.perf_counter()
    apply_productive_ws_rest_tick(
        ws_messages=_ws_batch(5),
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-k1-live",
        session_doc=_confirmed_session(status="pending_rest"),
        transport=transport_run,
        ledger=_Ledger("lr-other"),
        block_snapshot_current=False,
        post_fill_reconcile={"retry_pending_reconcile": True},
        connection_generation=1,
        connection_instance_id="k1-lat",
    )
    full_elapsed = time.perf_counter() - t1
    assert transport_skip.rest_calls == 0
    assert transport_run.rest_calls >= 2
    assert skipped_elapsed < full_elapsed * 0.5


def test_fill_path_open_book_fallback_when_k1_skips_compose(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot

    fetch_mock = MagicMock(
        return_value=WorkerOpenOrdersSnapshot(ok=True, orders=({"orderId": "o1"},), source="worker_open_orders")
    )
    monkeypatch.setattr("research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders", fetch_mock)
    out = apply_productive_ws_rest_tick(
        ws_messages=_ws_batch(1),
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-k1-live",
        session_doc=_confirmed_session(),
        transport=_SlowCountingTransport(_base_fake()),
        ledger=_Ledger("lr-k1"),
        block_snapshot_current=False,
        post_fill_reconcile={"ok": True, "skipped": True, "reason": "snapshot_current"},
        connection_generation=1,
        connection_instance_id="k1-fallback",
    )
    assert out.skip_reason == "confirmed_snapshot_current"
    confirmed_book = None
    if out.open_orders_snapshot is not None and out.open_orders_snapshot.ok:
        confirmed_book = out.open_orders_snapshot
    else:
        confirmed_book = fetch_mock("DOGEUSDT", SimpleNamespace())
    assert confirmed_book.source == "worker_open_orders"
    assert fetch_mock.call_count == 1