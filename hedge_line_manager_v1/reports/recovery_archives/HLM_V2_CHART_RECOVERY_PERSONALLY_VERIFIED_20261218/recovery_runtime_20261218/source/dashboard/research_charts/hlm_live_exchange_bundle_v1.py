"""Single exchange read bundle for one FULL preview validation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_bybit_read_coalesce_v1 import coalesced_read
from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders, fetch_positions, fetch_wallet_balance
from .hlm_instrument_precision_v1 import fetch_linear_last_price_public, get_instrument_meta


def fetch_exchange_bundle(symbol: str, *, use_cache: bool = True) -> dict[str, Any]:
    sym = symbol.upper()
    from .hlm_v2_bybit_rest_bridge_v1 import v2_rest_port_enabled

    if v2_rest_port_enabled():
        from .hlm_v2_exchange_bundle_cutover_v1 import fetch_exchange_bundle_v2

        return fetch_exchange_bundle_v2(sym, use_cache=use_cache)

    def _positions() -> dict[str, Any]:
        return fetch_positions(sym)

    def _orders() -> dict[str, Any]:
        return fetch_open_orders(sym)

    def _wallet() -> dict[str, Any]:
        return fetch_wallet_balance()

    def _meta() -> dict[str, Any] | None:
        return get_instrument_meta(sym, allow_fetch=True)

    def _mark() -> Decimal | None:
        return fetch_linear_last_price_public(sym)

    positions: dict[str, Any] | None = None
    orders: dict[str, Any] | None = None
    wallet: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    ref_price: Decimal | None = None
    read_error: str | None = None

    try:
        positions = coalesced_read(f"positions:{sym}", _positions, use_cache=use_cache)
        orders = coalesced_read(f"open_orders:{sym}", _orders, use_cache=use_cache)
        wallet = coalesced_read(f"wallet:{sym}", _wallet, use_cache=use_cache)
        meta = coalesced_read(f"instrument:{sym}", _meta, use_cache=use_cache)
        ref_price = coalesced_read(f"mark:{sym}", _mark, use_cache=use_cache)
    except HlmPrivateReadBlocked as exc:
        read_error = str(exc)[:200]
    except Exception as exc:
        read_error = str(exc)[:200]

    return {
        "symbol": sym,
        "positions": positions,
        "open_orders": orders,
        "wallet": wallet,
        "instrument_meta": meta,
        "reference_price": ref_price,
        "read_error": read_error,
        "cache_eligible": use_cache,
        "exchange_bundle_path": "legacy_coalesced",
    }