"""Phase 2a.6 — central exchange snapshot composition."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    ExchangeSnapshotRequest,
    FakeBybitRestTransport,
    HistoryQueryScope,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    SectionPresence,
    SnapshotSection,
    TransportEnvelope,
    compose_exchange_snapshot,
)

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_v2_bybit_rest_bridge_v1 import (  # noqa: E402
    auth_probe_from_legacy_status,
    exchange_bundle_dict_via_v2,
)


class _Auth:
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )


@dataclass
class _CountingTransport:
    inner: FakeBybitRestTransport
    calls: list[str] = field(default_factory=list)

    def _mark(self, name: str) -> None:
        self.calls.append(name)

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        self._mark("instrument")
        return self.inner.fetch_linear_instruments_info(symbol)

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        self._mark("ticker")
        return self.inner.fetch_linear_ticker_last_price(symbol)

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        self._mark("positions")
        return self.inner.fetch_position_list(symbol)

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        self._mark("open_orders")
        return self.inner.fetch_open_orders(symbol)

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        self._mark("open_orders_page")
        return self.inner.fetch_open_orders_page(scope_key)

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        self._mark("wallet")
        return self.inner.fetch_wallet_balance(account_type)

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        self._mark("order_history")
        return self.inner.fetch_order_history(scope_key)

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        self._mark("execution_list")
        return self.inner.fetch_execution_list(scope_key)


def _full_fake_transport() -> FakeBybitRestTransport:
    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    wallet = json.loads((_FIX / "wallet_unified_usdt.json").read_text(encoding="utf-8"))
    open_payload = json.loads((_FIX / "open_order_pages_mixed.json").read_text(encoding="utf-8"))
    return FakeBybitRestTransport(
        instruments={"DOGEUSDT": TransportEnvelope(ok=True, payload={"retCode": 0, "result": {"list": [item]}})},
        tickers={"DOGEUSDT": TransportEnvelope(ok=True, payload={"lastPrice": "0.10100"})},
        positions={"DOGEUSDT": TransportEnvelope(ok=True, payload=rows)},
        open_orders={"DOGEUSDT": TransportEnvelope(ok=True, payload=open_payload)},
        wallet={"UNIFIED": TransportEnvelope(ok=True, payload=wallet)},
    )


def test_public_only_snapshot_request_count() -> None:
    fake = _full_fake_transport()
    transport = _CountingTransport(fake)
    port = BybitRestSnapshotPort(transport)  # type: ignore[arg-type]
    req = ExchangeSnapshotRequest(
        symbol="DOGEUSDT",
        requested_sections=frozenset({SnapshotSection.INSTRUMENT, SnapshotSection.REFERENCE_PRICE}),
    )
    snap = compose_exchange_snapshot(port, req, auth=None, correlation_id="cid-public-1")
    assert snap.required_data_complete
    assert "positions" not in transport.calls
    assert "wallet" not in transport.calls
    assert snap.order_history is None
    assert snap.execution_history is None


def test_legacy_preview_bundle_sections() -> None:
    fake = _full_fake_transport()
    transport = _CountingTransport(fake)
    port = BybitRestSnapshotPort(transport)  # type: ignore[arg-type]
    req = ExchangeSnapshotRequest.legacy_preview_bundle("DOGEUSDT")
    snap = compose_exchange_snapshot(port, req, _Auth())
    assert snap.instrument is not None and snap.instrument.ok
    assert snap.positions is not None and snap.positions.ok
    assert snap.open_orders is not None and snap.open_orders.ok
    assert snap.wallet is not None and snap.wallet.ok
    assert snap.reference_price is not None and snap.reference_price.ok
    assert snap.required_data_complete
    assert set(transport.calls) == {"instrument", "ticker", "positions", "open_orders", "wallet"}


def test_required_positions_failure_blocks_completeness() -> None:
    fake = _full_fake_transport()
    fake.positions["DOGEUSDT"] = TransportEnvelope(ok=False, message="down")
    port = BybitRestSnapshotPort(fake)
    req = ExchangeSnapshotRequest.legacy_preview_bundle("DOGEUSDT")
    snap = compose_exchange_snapshot(port, req, _Auth())
    assert not snap.required_data_complete
    assert snap.instrument is not None and snap.instrument.ok


def test_confirmed_flat_distinct_from_unavailable() -> None:
    fake = FakeBybitRestTransport(
        instruments=_full_fake_transport().instruments,
        positions={"DOGEUSDT": TransportEnvelope(ok=True, payload={"long": [], "short": []})},
    )
    port = BybitRestSnapshotPort(fake)
    req = ExchangeSnapshotRequest(
        symbol="DOGEUSDT",
        requested_sections=frozenset({SnapshotSection.POSITIONS}),
        required_sections=frozenset({SnapshotSection.POSITIONS}),
    )
    snap = compose_exchange_snapshot(port, req, _Auth())
    assert snap.positions is not None
    assert snap.positions.confirmed_flat
    assert snap.section_presence(SnapshotSection.POSITIONS) == SectionPresence.EMPTY_CONFIRMED


def test_history_not_fetched_without_request() -> None:
    transport = _CountingTransport(_full_fake_transport())
    port = BybitRestSnapshotPort(transport)  # type: ignore[arg-type]
    compose_exchange_snapshot(port, ExchangeSnapshotRequest.legacy_preview_bundle("DOGEUSDT"), _Auth())
    assert "order_history" not in transport.calls
    assert "execution_list" not in transport.calls


def test_execution_conflict_surfaces_in_compose() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="o1")
    from hlm.exchange.bybit.rest import history_scope_key

    rows = [
        {"execId": "e1", "orderId": "o1", "symbol": "DOGEUSDT", "execPrice": "1", "execQty": "1"},
        {"execId": "e1", "orderId": "o1", "symbol": "DOGEUSDT", "execPrice": "2", "execQty": "1"},
    ]
    fake = FakeBybitRestTransport(
        execution_list={
            history_scope_key(scope): TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": rows, "pagination_complete": True},
            )
        }
    )
    port = BybitRestSnapshotPort(fake)
    req = ExchangeSnapshotRequest(
        symbol="DOGEUSDT",
        requested_sections=frozenset({SnapshotSection.EXECUTION_HISTORY}),
        execution_history_scope=scope,
    )
    snap = compose_exchange_snapshot(port, req, _Auth())
    assert snap.execution_history is not None
    assert snap.section_presence(SnapshotSection.EXECUTION_HISTORY) == SectionPresence.CONFLICT


def test_open_order_conflict_not_authoritative_complete() -> None:
    sym = "DOGEUSDT"
    payload = {
        "pages": [
            {
                "order_filter": "Order",
                "pagination_complete": True,
                "rows": [
                    {
                        "info": {
                            "orderId": "dup-1",
                            "symbol": sym,
                            "orderStatus": "New",
                            "updatedTime": "1",
                            "qty": "10",
                            "leavesQty": "10",
                        }
                    }
                ],
            },
            {
                "order_filter": "StopOrder",
                "pagination_complete": True,
                "rows": [
                    {
                        "info": {
                            "orderId": "dup-1",
                            "symbol": sym,
                            "orderStatus": "Filled",
                            "updatedTime": "2",
                            "qty": "10",
                            "leavesQty": "0",
                        }
                    }
                ],
            },
        ]
    }
    fake = FakeBybitRestTransport(open_orders={"DOGEUSDT": TransportEnvelope(ok=True, payload=payload)})
    port = BybitRestSnapshotPort(fake)
    req = ExchangeSnapshotRequest.legacy_preview_bundle(sym)
    snap = compose_exchange_snapshot(port, req, _Auth())
    assert snap.open_orders is not None
    assert snap.open_orders.outcome == ExchangeReadOutcome.DATA_CONFLICT
    assert not snap.required_data_complete


def test_bridge_bundle_fail_closed_on_incomplete(monkeypatch) -> None:
    monkeypatch.setenv("HLM_V2_BYBIT_REST_PORT", "1")
    fake = _full_fake_transport()
    fake.positions["DOGEUSDT"] = TransportEnvelope(ok=False, message="fail")
    probe = auth_probe_from_legacy_status({"private_read_enabled": True, "order_execution_disabled": True})
    out = exchange_bundle_dict_via_v2("DOGEUSDT", transport=fake, auth=probe, authoritative=True)
    assert out["v2_authoritative"] is False
    assert out["read_error"] is not None


def test_legacy_bundle_equivalence_fields() -> None:
    """Compare normalized fields to inline legacy bundle oracle (same fake payloads)."""
    fake = _full_fake_transport()
    port = BybitRestSnapshotPort(fake)
    snap = compose_exchange_snapshot(port, ExchangeSnapshotRequest.legacy_preview_bundle("DOGEUSDT"), _Auth())
    from hlm.exchange.bybit.rest import legacy_bundle_dict_from_composed

    v2 = legacy_bundle_dict_from_composed(snap, authoritative=False)
    assert v2["symbol"] == "DOGEUSDT"
    assert v2["positions"]["ok"] is True
    assert len(v2["open_orders"]["orders"]) == 3
    assert v2["instrument_meta"]["tick_size"] == "0.00001"
    assert v2["reference_price"] == Decimal("0.10100")


def test_compose_observability_routing(tmp_path, monkeypatch) -> None:
    from hlm.observability import ComponentId, configure_observability, shutdown_observability

    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)
    port = BybitRestSnapshotPort(_full_fake_transport())
    compose_exchange_snapshot(
        port,
        ExchangeSnapshotRequest.legacy_preview_bundle("DOGEUSDT"),
        _Auth(),
        correlation_id="cid-compose",
    )
    time.sleep(0.05)
    text = cfg.log_path_for(ComponentId.REST_ADAPTER).read_text(encoding="utf-8")
    assert "rest_compose_exchange_snapshot" in text
    shutdown_observability()