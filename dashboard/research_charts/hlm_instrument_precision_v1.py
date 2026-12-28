"""Cached Bybit linear instrument metadata + tick rounding (public API only)."""

from __future__ import annotations

import sys
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any

_INSTRUMENT_CACHE: dict[str, dict[str, Any]] = {}


def _price_tick():
    from . import hlm_dev_runtime_v1 as hlm_dev

    return hlm_dev.canonical_price_tick_module()


def fetch_linear_instrument_public(symbol: str, *, base_url: str = "https://api.bybit.com") -> dict[str, Any] | None:
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    try:
        import requests

        url = f"{base_url.rstrip('/')}/v5/market/instruments-info?category=linear&symbol={sym}"
        data = requests.get(url, timeout=10).json()
        if data.get("retCode") != 0:
            return None
        row = (data.get("result") or {}).get("list") or []
        if not row:
            return None
        item = row[0]
        pf = item.get("priceFilter") or {}
        lot = item.get("lotSizeFilter") or {}
        tick = pf.get("tickSize")
        if tick in (None, ""):
            return None
        min_notional = lot.get("minNotionalValue") or lot.get("minNotional")
        return {
            "symbol": sym,
            "price_scale": int(item.get("priceScale") or 0),
            "tick_size": str(tick),
            "min_price": str(pf.get("minPrice") or ""),
            "max_price": str(pf.get("maxPrice") or ""),
            "qty_step": str(lot.get("qtyStep") or ""),
            "min_order_qty": str(lot.get("minOrderQty") or ""),
            "min_notional_value": str(min_notional or ""),
            "source": "bybit_instruments_info_public",
        }
    except Exception:
        return None


def fetch_linear_last_price_public(symbol: str, *, base_url: str = "https://api.bybit.com") -> Decimal | None:
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    try:
        import requests

        url = f"{base_url.rstrip('/')}/v5/market/tickers"
        resp = requests.get(url, params={"category": "linear", "symbol": sym}, timeout=(2, 8))
        data = resp.json()
        if data.get("retCode") != 0:
            return None
        lst = (data.get("result") or {}).get("list") or []
        if not lst:
            return None
        lp = lst[0].get("lastPrice")
        if lp in (None, ""):
            return None
        return Decimal(str(lp))
    except Exception:
        return None


def get_instrument_meta(symbol: str, *, allow_fetch: bool = True) -> dict[str, Any] | None:
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    if sym in _INSTRUMENT_CACHE:
        return dict(_INSTRUMENT_CACHE[sym])
    if not allow_fetch:
        return None
    meta = fetch_linear_instrument_public(sym)
    if meta:
        _INSTRUMENT_CACHE[sym] = meta
    return dict(meta) if meta else None


def clear_instrument_cache_for_tests() -> None:
    _INSTRUMENT_CACHE.clear()


def prime_instrument_cache(symbol: str, meta: dict[str, Any]) -> None:
    sym = str(symbol or "").strip().upper()
    _INSTRUMENT_CACHE[sym] = dict(meta)


def tick_size_decimal(symbol: str) -> Decimal | None:
    meta = get_instrument_meta(symbol, allow_fetch=False) or get_instrument_meta(symbol)
    if not meta:
        return None
    try:
        return Decimal(str(meta["tick_size"]))
    except Exception:
        return None


def round_trade_price(symbol: str, price: Decimal | float | str) -> Decimal:
    """Round to exchange tick; raises if instrument meta missing (no silent fallback)."""
    meta = get_instrument_meta(symbol)
    if not meta:
        raise ValueError("instrument_meta_missing")
    tick = Decimal(str(meta["tick_size"]))
    px = Decimal(str(price))
    if px.is_nan():
        raise ValueError("invalid_price")
    if px.is_infinite():
        raise OverflowError("invalid_price")
    if tick <= 0:
        return Decimal(str(round(float(px), 6)))
    stepped = (
        (px / tick).to_integral_value(
            rounding=ROUND_HALF_EVEN
        ) * tick
    )
    return stepped


def format_trade_price(symbol: str, price: Decimal | float | str | None) -> str | None:
    if price is None or price == "":
        return None
    meta = get_instrument_meta(symbol)
    if not meta:
        raise ValueError("instrument_meta_missing")
    tick = Decimal(str(meta["tick_size"]))
    try:
        px = Decimal(str(price))
    except ArithmeticError as exc:
        raise ValueError("invalid_price") from exc
    if tick <= 0 or not px.is_finite():
        dec = _price_tick().tick_decimal_places(float(tick))
        return format(float(price), f".{dec}f")
    dec = max(0, -tick.normalize().as_tuple().exponent)
    return format(px, f".{dec}f")


def format_be_display_price(symbol: str, price: Decimal | float | str | None) -> str | None:
    """Combined BE: show more precision than tick, still readable."""
    if price is None or price == "":
        return None
    meta = get_instrument_meta(symbol, allow_fetch=False) or get_instrument_meta(symbol)
    if not meta:
        p = Decimal(str(price))
        return format(p, "f")
    pxt = _price_tick()
    dec = max(8, pxt.tick_decimal_places(float(meta["tick_size"])) + 2)
    n = Decimal(str(price))
    return format(n.quantize(Decimal(10) ** -dec), f".{dec}f")


def instrument_for_status(symbol: str) -> dict[str, Any]:
    meta = get_instrument_meta(symbol)
    if not meta:
        return {"symbol": str(symbol or "").upper(), "status": "missing"}
    return {"status": "ok", **meta}