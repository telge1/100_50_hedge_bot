"""P7 — parallel independent positions + open-orders reads (TG44 §6)."""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_DASH = _REPO / "dashboard"
_SRC = _REPO / "src"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from hlm.exchange.bybit.rest import (  # noqa: E402
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    ExchangeSnapshotRequest,
    FakeBybitRestTransport,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    SnapshotSection,
    TransportEnvelope,
    compose_exchange_snapshot,
)

_LAT_SEC = 0.12


class _Auth:
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )


@dataclass
class _LatencyCountingTransport:
    inner: FakeBybitRestTransport
    latency_sec: float = _LAT_SEC
    active: int = 0
    max_active: int = 0
    calls: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _mark(self, name: str) -> None:
        with self._lock:
            self.calls.append(name)
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            time.sleep(self.latency_sec)
        finally:
            with self._lock:
                self.active -= 1

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        return self.inner.fetch_linear_instruments_info(symbol)

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        return self.inner.fetch_linear_ticker_last_price(symbol)

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        self._mark("positions")
        return self.inner.fetch_position_list(symbol)

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        self._mark("open_orders")
        return self.inner.fetch_open_orders(symbol)

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        return self.inner.fetch_open_orders_page(scope_key)

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        return self.inner.fetch_wallet_balance(account_type)

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        return self.inner.fetch_order_history(scope_key)

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        return self.inner.fetch_execution_list(scope_key)


_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"


def _minimal_fake() -> FakeBybitRestTransport:
    import json

    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    open_payload = json.loads((_FIX / "open_order_pages_mixed.json").read_text(encoding="utf-8"))
    return FakeBybitRestTransport(
        positions={"DOGEUSDT": TransportEnvelope(ok=True, payload=rows)},
        open_orders={"DOGEUSDT": TransportEnvelope(ok=True, payload=open_payload)},
    )


def _positions_orders_request() -> ExchangeSnapshotRequest:
    return ExchangeSnapshotRequest(
        symbol="DOGEUSDT",
        requested_sections=frozenset({SnapshotSection.POSITIONS, SnapshotSection.OPEN_ORDERS}),
        required_sections=frozenset({SnapshotSection.POSITIONS, SnapshotSection.OPEN_ORDERS}),
    )


def _snapshot_signature(snap) -> tuple:
    pos = snap.positions
    oo = snap.open_orders
    return (
        pos.outcome if pos else None,
        len(pos.long_legs) if pos and pos.ok else -1,
        oo.outcome if oo else None,
        len(oo.orders) if oo and oo.ok else -1,
    )


def test_compose_parallel_reads_overlap_and_same_results():
    fake = _minimal_fake()
    transport = _LatencyCountingTransport(inner=fake)
    port = BybitRestSnapshotPort(transport)
    req = _positions_orders_request()
    auth = _Auth()

    started = time.monotonic()
    snap_parallel = compose_exchange_snapshot(port, req, auth, correlation_id="p7-parallel")
    parallel_wall_ms = (time.monotonic() - started) * 1000.0

    assert transport.calls.count("positions") == 1
    assert transport.calls.count("open_orders") == 1
    assert len(transport.calls) == 2
    assert transport.max_active >= 2, "independent reads must overlap in time"

    # Sequential baseline with identical per-call latency.
    seq_transport = _LatencyCountingTransport(inner=fake)
    seq_port = BybitRestSnapshotPort(seq_transport)

    def _sequential_compose():
        positions = seq_port.read_positions("DOGEUSDT", auth)
        open_orders = seq_port.read_open_orders("DOGEUSDT", auth)
        return positions, open_orders

    started_seq = time.monotonic()
    snap_seq_positions, snap_seq_orders = _sequential_compose()
    seq_wall_ms = (time.monotonic() - started_seq) * 1000.0
    assert snap_parallel.positions.outcome == snap_seq_positions.outcome == ExchangeReadOutcome.SUCCESS
    assert snap_parallel.open_orders.outcome == snap_seq_orders.outcome == ExchangeReadOutcome.SUCCESS
    assert snap_parallel.positions.ok and snap_parallel.open_orders.ok

    assert parallel_wall_ms < seq_wall_ms * 0.85, (
        f"expected measurable wall-time reduction: parallel={parallel_wall_ms:.1f}ms sequential={seq_wall_ms:.1f}ms"
    )


def test_compose_single_section_unchanged_call_pattern():
    fake = _minimal_fake()
    transport = _LatencyCountingTransport(inner=fake)
    port = BybitRestSnapshotPort(transport)
    auth = _Auth()
    req = ExchangeSnapshotRequest(
        symbol="DOGEUSDT",
        requested_sections=frozenset({SnapshotSection.POSITIONS}),
        required_sections=frozenset({SnapshotSection.POSITIONS}),
    )
    compose_exchange_snapshot(port, req, auth)
    assert transport.calls == ["positions"]


def test_compose_open_orders_failure_unchanged():
    fake = FakeBybitRestTransport(
        positions={"DOGEUSDT": TransportEnvelope(ok=True, payload={"long": [], "short": []})},
        open_orders={},
    )
    transport = _LatencyCountingTransport(inner=fake, latency_sec=0.01)
    port = BybitRestSnapshotPort(transport)
    auth = _Auth()
    snap = compose_exchange_snapshot(port, _positions_orders_request(), auth)
    assert snap.positions is not None and snap.positions.ok
    assert snap.open_orders is not None and not snap.open_orders.ok


def test_prefetch_exchange_snapshot_parallel_overlap(monkeypatch):
    from research_charts.hlm_live_orphan_entry_recovery_v1 import prefetch_exchange_snapshot

    lock = threading.Lock()
    active = 0
    max_active = 0
    calls: list[str] = []

    def _pos(sym: str) -> dict:
        nonlocal active, max_active
        with lock:
            calls.append("positions")
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(_LAT_SEC)
            return {
                "ok": True,
                "symbol": sym,
                "long": [{"positionIdx": 1, "size": "0"}],
                "short": [],
            }
        finally:
            with lock:
                active -= 1

    def _oo(sym: str) -> dict:
        nonlocal active, max_active
        with lock:
            calls.append("open_orders")
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(_LAT_SEC)
            return {"ok": True, "symbol": sym, "orders": []}
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _oo)

    started = time.monotonic()
    snap = prefetch_exchange_snapshot("DOGEUSDT", "doge-live", {"order_map": {}})
    wall_ms = (time.monotonic() - started) * 1000.0

    assert snap["ok"] is True
    assert snap["long_qty"] == 0.0
    assert calls.count("positions") == 1 and calls.count("open_orders") == 1
    assert max_active >= 2
    assert wall_ms < (_LAT_SEC * 2 * 1000.0) * 0.85

    seq_calls: list[str] = []

    def _pos_seq(sym: str) -> dict:
        seq_calls.append("positions")
        time.sleep(_LAT_SEC)
        return _pos(sym)

    def _oo_seq(sym: str) -> dict:
        seq_calls.append("open_orders")
        time.sleep(_LAT_SEC)
        return _oo(sym)

    started_seq = time.monotonic()
    _pos_seq("DOGEUSDT")
    _oo_seq("DOGEUSDT")
    seq_ms = (time.monotonic() - started_seq) * 1000.0
    assert wall_ms < seq_ms * 0.85