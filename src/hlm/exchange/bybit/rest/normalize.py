"""Normalization — behavioral parity with legacy ``599d08ef`` read parsers."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .models import InstrumentMeta, PositionLegSnapshot


def normalize_position_row(raw: dict[str, Any]) -> PositionLegSnapshot:
    """Mirror ``hlm_bybit_readonly_v1._normalize_position_row``."""
    size = Decimal(str(raw.get("size") or "0"))
    return PositionLegSnapshot(
        symbol=str(raw.get("symbol") or "").upper(),
        position_idx=int(raw.get("positionIdx") or 0),
        side=str(raw.get("side") or ""),
        size=format(size, "f"),
        avg_price=str(raw.get("avgPrice") or ""),
        mark_price=str(raw.get("markPrice") or ""),
        liq_price=str(raw.get("liqPrice") or ""),
        position_status=str(raw.get("positionStatus") or ""),
        is_reduce_only=bool(raw.get("isReduceOnly")),
        leverage=str(raw.get("leverage") or ""),
        seq=raw.get("seq"),
    )


def split_position_rows(
    rows: list[Any],
    *,
    symbol: str,
) -> tuple[tuple[PositionLegSnapshot, ...], tuple[PositionLegSnapshot, ...]]:
    """Mirror ``hlm_bybit_readonly_v1.fetch_positions`` leg split."""
    long_rows: list[PositionLegSnapshot] = []
    short_rows: list[PositionLegSnapshot] = []
    for row in rows or []:
        info = row.get("info") if isinstance(row, dict) and row.get("info") else row
        norm = normalize_position_row(info if isinstance(info, dict) else row if isinstance(row, dict) else {})
        idx = norm.position_idx
        if idx == 1:
            long_rows.append(norm)
        elif idx == 2:
            short_rows.append(norm)
    return tuple(long_rows), tuple(short_rows)


def normalize_instrument_from_list_item(item: dict[str, Any], *, symbol: str) -> InstrumentMeta | None:
    """Mirror ``hlm_instrument_precision_v1.fetch_linear_instrument_public`` row parse."""
    sym = str(symbol or "").strip().upper()
    pf = item.get("priceFilter") or {}
    lot = item.get("lotSizeFilter") or {}
    tick = pf.get("tickSize")
    if tick in (None, ""):
        return None
    min_notional = lot.get("minNotionalValue") or lot.get("minNotional")
    return InstrumentMeta(
        symbol=sym,
        price_scale=int(item.get("priceScale") or 0),
        tick_size=str(tick),
        min_price=str(pf.get("minPrice") or ""),
        max_price=str(pf.get("maxPrice") or ""),
        qty_step=str(lot.get("qtyStep") or ""),
        min_order_qty=str(lot.get("minOrderQty") or ""),
        min_notional_value=str(min_notional or ""),
        source="bybit_instruments_info_public",
    )


def normalize_instrument_from_public_api_payload(
    payload: dict[str, Any] | None,
    *,
    symbol: str,
) -> InstrumentMeta | None:
    if not payload or not isinstance(payload, dict):
        return None
    rc = payload.get("retCode")
    if rc is not None and rc != 0:
        return None
    if "price_scale" in payload and "result" not in payload:
        return InstrumentMeta(
            symbol=str(payload.get("symbol") or symbol).upper(),
            price_scale=int(payload.get("price_scale") or 0),
            tick_size=str(payload.get("tick_size") or ""),
            min_price=str(payload.get("min_price") or ""),
            max_price=str(payload.get("max_price") or ""),
            qty_step=str(payload.get("qty_step") or ""),
            min_order_qty=str(payload.get("min_order_qty") or ""),
            min_notional_value=str(payload.get("min_notional_value") or ""),
            source=str(payload.get("source") or "bybit_instruments_info_public"),
        )
    row = (payload.get("result") or {}).get("list") or []
    if not row:
        return None
    item = row[0]
    if not isinstance(item, dict):
        return None
    return normalize_instrument_from_list_item(item, symbol=symbol)