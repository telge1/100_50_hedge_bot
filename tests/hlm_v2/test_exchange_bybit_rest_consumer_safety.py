"""Phase 2a.8 — readiness consumer safety, transport, cache."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

_REPO = Path(__file__).resolve().parents[2]
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from research_charts.hlm_bybit_read_coalesce_v1 import clear_preview_read_cache  # noqa: E402
from research_charts.hlm_live_readiness_v1 import build_readiness  # noqa: E402
from research_charts.hlm_v2_bybit_legacy_read_transport_v1 import (  # noqa: E402
    LegacyReadonlyBybitTransport,
    LegacyReadonlyTransportDeps,
)
from research_charts.hlm_v2_exchange_bundle_cutover_v1 import fetch_exchange_bundle_v2  # noqa: E402

from hlm.exchange.bybit.rest import (  # noqa: E402
    ExchangeReadOutcome,
    ExchangeSnapshotRequest,
    FakeBybitRestTransport,
    OpenOrdersQueryScope,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    SnapshotSection,
    TransportEnvelope,
    consumer_safe_bundle_read_error,
    legacy_bundle_dict_from_composed,
)
from hlm.exchange.bybit.rest.models import (  # noqa: E402
    ComposedExchangeSnapshot,
    OpenOrdersReadResult,
    PositionsReadResult,
    SectionPresence,
)
from hlm.exchange.bybit.rest.snapshot_compose import compose_exchange_snapshot  # noqa: E402
from hlm.exchange.bybit.rest.port import BybitRestSnapshotPort  # noqa: E402


class _Auth:
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )


def _minimal_snap(**kwargs: object) -> ComposedExchangeSnapshot:
    base = dict(
        symbol="DOGEUSDT",
        request=ExchangeSnapshotRequest.legacy_preview_bundle("DOGEUSDT"),
        started_monotonic=1.0,
        completed_monotonic=2.0,
    )
    base.update(kwargs)
    return ComposedExchangeSnapshot(**base)


def test_failed_open_orders_sets_consumer_read_error() -> None:
    snap = _minimal_snap(
        positions=PositionsReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol="DOGEUSDT",
            long_legs=(),
            short_legs=(),
        ),
        open_orders=OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_PAGINATION,
            symbol="DOGEUSDT",
            message="open_orders_pagination_incomplete",
            scope=OpenOrdersQueryScope(symbol="DOGEUSDT"),
        ),
    )
    bundle = legacy_bundle_dict_from_composed(snap, authoritative=True)
    assert bundle["read_error"] is not None
    assert bundle["v2_authoritative"] is False
    readiness = build_readiness(
        symbol="DOGEUSDT",
        planned_long_qty=Decimal("100"),
        exchange_bundle=bundle,
    )
    assert readiness["data_source"] == "UNAVAILABLE"
    assert readiness["exchange_verification"] == "READ_FAILED"


def test_failed_positions_not_confirmed_flat_in_readiness() -> None:
    snap = _minimal_snap(
        positions=PositionsReadResult(
            outcome=ExchangeReadOutcome.UNAVAILABLE,
            symbol="DOGEUSDT",
            message="positions_down",
        ),
        open_orders=OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol="DOGEUSDT",
            orders=(),
            snapshot_complete=True,
            pagination_complete=True,
            scope=OpenOrdersQueryScope(symbol="DOGEUSDT"),
        ),
    )
    bundle = legacy_bundle_dict_from_composed(snap, authoritative=True)
    assert bundle["read_error"] is not None
    readiness = build_readiness(symbol="DOGEUSDT", planned_long_qty=Decimal("1"), exchange_bundle=bundle)
    assert readiness["exchange_verification"] == "READ_FAILED"


def test_legacy_off_bundle_gap_documented_via_direct_dict() -> None:
    """Shared build_readiness: ok=False open_orders without read_error → zero count (legacy gap)."""
    bundle = {
        "symbol": "DOGEUSDT",
        "read_error": None,
        "positions": {"ok": True, "long": [], "short": []},
        "open_orders": {"ok": False, "orders": [], "reason": "failed"},
        "wallet": {"ok": True, "result": {"list": [{"totalAvailableBalance": "100", "coin": []}]}},
        "instrument_meta": {"tick_size": "0.00001"},
        "reference_price": Decimal("1"),
    }
    readiness = build_readiness(symbol="DOGEUSDT", planned_long_qty=Decimal("1"), exchange_bundle=bundle)
    assert readiness.get("open_orders_count") == 0
    assert readiness.get("data_source") == "BYBIT_READONLY"


def test_wallet_readiness_legacy_or_zero_semantics() -> None:
    """Readiness uses ``totalAvailableBalance or '0'`` — documented shared consumer semantics."""
    bundle = {
        "symbol": "DOGEUSDT",
        "read_error": None,
        "positions": {"ok": True, "long": [], "short": []},
        "open_orders": {"ok": True, "orders": []},
        "wallet": {"ok": True, "result": {"list": [{}]}},
        "instrument_meta": {"tick_size": "0.00001"},
        "reference_price": Decimal("1"),
    }
    readiness = build_readiness(symbol="DOGEUSDT", planned_long_qty=Decimal("100"), exchange_bundle=bundle)
    assert readiness.get("margin_estimate", {}).get("available_usdt") == "0"
    assert readiness.get("margin_estimate", {}).get("margin_ok") is False


def test_legacy_transport_no_cursor_pagination_evidence() -> None:
    transport = LegacyReadonlyBybitTransport(
        LegacyReadonlyTransportDeps(
            fetch_positions=lambda _s: {"ok": True, "symbol": "X", "long": [], "short": []},
            fetch_open_orders=lambda _s: {"ok": True, "symbol": "X", "orders": []},
            fetch_wallet_balance=lambda: {"ok": True, "result": {"list": []}},
            get_instrument_meta=lambda _s: {"symbol": "X", "tick_size": "1"},
            fetch_linear_last_price_public=lambda _s: Decimal("1"),
        )
    )
    env = transport.fetch_open_orders_page("DOGEUSDT|Order|page2")
    assert not env.ok
    assert "not_configured" in (env.message or "")


def test_cache_symbol_isolation() -> None:
    counts: dict[str, int] = {"AAAUSDT": 0, "BBBUSDT": 0}

    def _make_deps(sym: str) -> LegacyReadonlyTransportDeps:
        def _pos(s: str) -> dict:
            counts[sym] += 1
            return {"ok": True, "symbol": s, "long": [], "short": []}

        return LegacyReadonlyTransportDeps(
            fetch_positions=_pos,
            fetch_open_orders=lambda _s: {"ok": True, "symbol": sym, "orders": []},
            fetch_wallet_balance=lambda: {"ok": True, "result": {"list": [{"totalAvailableBalance": "1", "coin": []}]}},
            get_instrument_meta=lambda _s: {"symbol": sym, "tick_size": "1", "source": "t"},
            fetch_linear_last_price_public=lambda _s: Decimal("1"),
        )

    clear_preview_read_cache()

    def _status() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    with patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.ro.private_read_status", _status):

        def _deps_factory() -> LegacyReadonlyTransportDeps:
            raise RuntimeError("deps_factory should not be used")

        with patch(
            "research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps",
            side_effect=lambda: _make_deps("AAAUSDT"),
        ):
            fetch_exchange_bundle_v2("AAAUSDT", use_cache=True)
        with patch(
            "research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps",
            side_effect=lambda: _make_deps("BBBUSDT"),
        ):
            fetch_exchange_bundle_v2("BBBUSDT", use_cache=True)
    assert counts["AAAUSDT"] == 1
    assert counts["BBBUSDT"] == 1


def test_coalesce_caches_read_error_bundle_without_extra_calls() -> None:
    counts = {"n": 0}

    def _pos(sym: str) -> dict:
        counts["n"] += 1
        return {"ok": True, "symbol": sym, "long": [], "short": []}

    deps = LegacyReadonlyTransportDeps(
        fetch_positions=_pos,
        fetch_open_orders=lambda _s: {"ok": True, "symbol": "DOGEUSDT", "orders": []},
        fetch_wallet_balance=lambda: {"ok": True, "result": {"list": [{"totalAvailableBalance": "1", "coin": []}]}},
        get_instrument_meta=lambda _s: {"symbol": "DOGEUSDT", "tick_size": "1", "source": "t"},
        fetch_linear_last_price_public=lambda _s: Decimal("1"),
    )

    clear_preview_read_cache()

    def _status() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    with (
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.default_legacy_readonly_deps", return_value=deps),
        patch("research_charts.hlm_v2_exchange_bundle_cutover_v1.ro.private_read_status", _status),
    ):
        first = fetch_exchange_bundle_v2("DOGEUSDT", use_cache=True)
        second = fetch_exchange_bundle_v2("DOGEUSDT", use_cache=True)
    assert counts["n"] == 1
    assert first.get("read_error") == second.get("read_error")