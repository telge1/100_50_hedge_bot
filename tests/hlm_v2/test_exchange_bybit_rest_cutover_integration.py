"""Phase 2a.7 — isolated bundle cutover, transport, coalesce, equivalence."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch

import pytest

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from research_charts.hlm_bybit_read_coalesce_v1 import clear_preview_read_cache  # noqa: E402
from research_charts.hlm_live_exchange_bundle_v1 import fetch_exchange_bundle  # noqa: E402
from research_charts.hlm_v2_bybit_legacy_read_transport_v1 import (  # noqa: E402
    LegacyReadonlyBybitTransport,
    LegacyReadonlyTransportDeps,
)
from research_charts.hlm_v2_exchange_bundle_cutover_v1 import fetch_exchange_bundle_v2  # noqa: E402
from hlm.exchange.bybit.rest import (  # noqa: E402
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    ExchangeSnapshotRequest,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    compose_exchange_snapshot,
)
from hlm.observability import ComponentId, configure_observability, shutdown_observability  # noqa: E402


@dataclass
class _CallCounts:
    positions: int = 0
    open_orders: int = 0
    wallet: int = 0
    meta: int = 0
    mark: int = 0


def _fixture_deps(counts: _CallCounts) -> LegacyReadonlyTransportDeps:
    item = json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))
    rows = json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))
    wallet = json.loads((_FIX / "wallet_unified_usdt.json").read_text(encoding="utf-8"))
    open_payload = json.loads((_FIX / "open_order_pages_mixed.json").read_text(encoding="utf-8"))
    orders: list[dict] = []
    for page in open_payload.get("pages") or []:
        for row in page.get("rows") or []:
            info = row.get("info") if isinstance(row, dict) else row
            if isinstance(info, dict):
                orders.append(info)

    meta = {
        "symbol": "DOGEUSDT",
        "price_scale": int(item.get("priceScale") or 0),
        "tick_size": str((item.get("priceFilter") or {}).get("tickSize")),
        "min_price": str((item.get("priceFilter") or {}).get("minPrice") or ""),
        "max_price": str((item.get("priceFilter") or {}).get("maxPrice") or ""),
        "qty_step": str((item.get("lotSizeFilter") or {}).get("qtyStep") or ""),
        "min_order_qty": str((item.get("lotSizeFilter") or {}).get("minOrderQty") or ""),
        "min_notional_value": str((item.get("lotSizeFilter") or {}).get("minNotionalValue") or ""),
        "source": "bybit_instruments_info_public",
    }

    def _positions(sym: str) -> dict:
        counts.positions += 1
        return {"ok": True, "symbol": sym, "long": rows, "short": [], "source": "bybit_position_list"}

    def _orders(sym: str) -> dict:
        counts.open_orders += 1
        return {"ok": True, "symbol": sym, "orders": orders}

    def _wallet() -> dict:
        counts.wallet += 1
        return wallet

    def _meta(sym: str, **_: object) -> dict:
        counts.meta += 1
        return meta

    def _mark(sym: str) -> Decimal | None:
        counts.mark += 1
        return Decimal("0.10100")

    return LegacyReadonlyTransportDeps(
        fetch_positions=_positions,
        fetch_open_orders=_orders,
        fetch_wallet_balance=_wallet,
        get_instrument_meta=_meta,
        fetch_linear_last_price_public=_mark,
    )


def test_feature_flag_off_uses_legacy_path(monkeypatch) -> None:
    monkeypatch.delenv("HLM_V2_BYBIT_REST_PORT", raising=False)
    counts = _CallCounts()
    deps = _fixture_deps(counts)
    clear_preview_read_cache()
    with (
        patch("research_charts.hlm_live_exchange_bundle_v1.fetch_positions", side_effect=deps.fetch_positions),
        patch("research_charts.hlm_live_exchange_bundle_v1.fetch_open_orders", side_effect=deps.fetch_open_orders),
        patch("research_charts.hlm_live_exchange_bundle_v1.fetch_wallet_balance", side_effect=deps.fetch_wallet_balance),
        patch("research_charts.hlm_live_exchange_bundle_v1.get_instrument_meta", side_effect=deps.get_instrument_meta),
        patch(
            "research_charts.hlm_live_exchange_bundle_v1.fetch_linear_last_price_public",
            side_effect=deps.fetch_linear_last_price_public,
        ),
    ):
        out = fetch_exchange_bundle("DOGEUSDT", use_cache=False)
    assert out.get("exchange_bundle_path") == "legacy_coalesced"
    assert counts.positions == 1
    assert counts.open_orders == 1


def test_feature_flag_on_routes_v2_composed(monkeypatch) -> None:
    monkeypatch.setenv("HLM_V2_BYBIT_REST_PORT", "1")
    counts = _CallCounts()
    deps = _fixture_deps(counts)
    clear_preview_read_cache()

    def _status() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    with (
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps", return_value=deps),
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.ro.private_read_status", _status),
    ):
        out = fetch_exchange_bundle("DOGEUSDT", use_cache=False)
    assert out.get("exchange_bundle_path") == "v2_rest_composed"
    assert counts.positions == 1
    assert out["v2_authoritative"] is True
    assert out["positions"]["ok"] is True


def test_legacy_vs_v2_bundle_equivalence(monkeypatch) -> None:
    monkeypatch.delenv("HLM_V2_BYBIT_REST_PORT", raising=False)
    counts_off = _CallCounts()
    deps_off = _fixture_deps(counts_off)
    clear_preview_read_cache()

    def _status() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    patches_off = (
        patch("research_charts.hlm_live_exchange_bundle_v1.fetch_positions", side_effect=deps_off.fetch_positions),
        patch("research_charts.hlm_live_exchange_bundle_v1.fetch_open_orders", side_effect=deps_off.fetch_open_orders),
        patch("research_charts.hlm_live_exchange_bundle_v1.fetch_wallet_balance", side_effect=deps_off.fetch_wallet_balance),
        patch("research_charts.hlm_live_exchange_bundle_v1.get_instrument_meta", side_effect=deps_off.get_instrument_meta),
        patch(
            "research_charts.hlm_live_exchange_bundle_v1.fetch_linear_last_price_public",
            side_effect=deps_off.fetch_linear_last_price_public,
        ),
    )
    with ExitStack() as stack:
        for p in patches_off:
            stack.enter_context(p)
        legacy = fetch_exchange_bundle("DOGEUSDT", use_cache=False)

    counts_on = _CallCounts()
    deps_on = _fixture_deps(counts_on)
    clear_preview_read_cache()
    monkeypatch.setenv("HLM_V2_BYBIT_REST_PORT", "1")
    with (
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps", return_value=deps_on),
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.ro.private_read_status", _status),
    ):
        v2 = fetch_exchange_bundle("DOGEUSDT", use_cache=False)

    assert legacy["positions"]["ok"] == v2["positions"]["ok"]
    assert len(legacy["open_orders"]["orders"]) == len(v2["open_orders"]["orders"])
    assert legacy["instrument_meta"]["tick_size"] == v2["instrument_meta"]["tick_size"]
    assert legacy["reference_price"] == v2["reference_price"]
    assert counts_off.positions == counts_on.positions == 1


def test_v2_coalesce_single_owner(monkeypatch) -> None:
    counts = _CallCounts()
    deps = _fixture_deps(counts)

    def _status() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    clear_preview_read_cache()
    with (
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps", return_value=deps),
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.ro.private_read_status", _status),
    ):
        fetch_exchange_bundle_v2("DOGEUSDT", use_cache=True)
        fetch_exchange_bundle_v2("DOGEUSDT", use_cache=True)
    assert counts.positions == 1


def test_malformed_position_not_confirmed_flat() -> None:
    from hlm.exchange.bybit.rest import FakeBybitRestTransport, TransportEnvelope

    fake = FakeBybitRestTransport(
        positions={
            "DOGEUSDT": TransportEnvelope(
                ok=True,
                payload=[{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "not-a-decimal"}],
            )
        }
    )
    port = BybitRestSnapshotPort(fake)

    class _Auth:
        def probe(self) -> PrivateReadAuthStatus:
            return PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.AUTHENTICATED,
                private_read_enabled=True,
            )

    out = port.read_positions("DOGEUSDT", _Auth())
    assert not out.confirmed_flat
    assert out.outcome == ExchangeReadOutcome.INVALID_PAYLOAD


def test_cutover_observability(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)
    counts = _CallCounts()
    deps = _fixture_deps(counts)

    def _status() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    clear_preview_read_cache()
    with (
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps", return_value=deps),
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.ro.private_read_status", _status),
    ):
        fetch_exchange_bundle_v2("DOGEUSDT", use_cache=False, correlation_id="cid-cutover-7")
    time.sleep(0.05)
    text = cfg.log_path_for(ComponentId.REST_ADAPTER).read_text(encoding="utf-8")
    assert "rest_compose_exchange_snapshot" in text
    shutdown_observability()