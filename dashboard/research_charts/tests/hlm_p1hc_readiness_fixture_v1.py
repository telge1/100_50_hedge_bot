"""Shared P1HC test doubles for exchange preflight private-read (pytest only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

DOGE_INSTRUMENT_META: dict[str, Any] = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
    "min_notional_value": "5",
}

STABLE_REF_PRICE = Decimal("0.05537")


def explicit_private_read_success() -> dict[str, Any]:
    """Simulates successful private-read gate for positive readiness scenarios."""
    return {
        "private_read_enabled": True,
        "hlm_dev_mode": True,
        "pools_root": "pytest-fixture",
        "order_execution_disabled": True,
        "fixture": "explicit_private_read_success",
    }


def stable_doge_exchange_bundle() -> dict[str, Any]:
    """Deterministic read bundle: no network, flat book, stable reference price."""
    return {
        "symbol": "DOGEUSDT",
        "positions": {"ok": True, "long": [], "short": []},
        "open_orders": {"ok": True, "orders": []},
        "wallet": {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableToWithdraw": "1000"}]}]}},
        "instrument_meta": dict(DOGE_INSTRUMENT_META),
        "reference_price": STABLE_REF_PRICE,
        "read_error": None,
        "cache_eligible": False,
    }


def patch_p1hc_stable_preflight_boundary(monkeypatch: Any) -> None:
    """Isolate validate-time exchange reads (private-auth stub applied separately)."""
    bundle = stable_doge_exchange_bundle()

    monkeypatch.setattr(
        "research_charts.hlm_live_exchange_bundle_v1.fetch_exchange_bundle",
        lambda symbol, use_cache=True: dict(bundle, symbol=str(symbol).upper()),
    )
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        lambda sym: STABLE_REF_PRICE,
    )


def explicit_private_read_failure(*, reason: str = "test_fixture:explicit_private_read_failure") -> dict[str, Any]:
    """Simulates failed private-read gate for negative readiness scenarios."""
    return {
        "private_read_enabled": False,
        "reason": reason,
        "order_execution_disabled": True,
        "fixture": "explicit_private_read_failure",
    }