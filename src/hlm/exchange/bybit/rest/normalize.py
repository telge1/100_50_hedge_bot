"""Normalization — behavioral parity with legacy ``599d08ef`` read parsers."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

from .models import InstrumentMeta, OpenOrderSnapshot, PositionLegSnapshot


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


def normalize_open_order_info(info: dict[str, Any]) -> OpenOrderSnapshot | None:
    """Mirror ``hlm_bybit_readonly_v1.fetch_open_orders`` row normalization."""
    if not isinstance(info, dict):
        return None
    trig_raw = info.get("triggerDirection")
    trigger_direction: int | None
    if trig_raw in (None, ""):
        trigger_direction = None
    else:
        try:
            trigger_direction = int(trig_raw)
        except (TypeError, ValueError):
            trigger_direction = None
    return OpenOrderSnapshot(
        order_id=str(info.get("orderId") or ""),
        order_link_id=str(info.get("orderLinkId") or ""),
        symbol=str(info.get("symbol") or "").upper(),
        side=str(info.get("side") or ""),
        position_idx=int(info.get("positionIdx") or 0),
        order_status=str(info.get("orderStatus") or ""),
        order_type=str(info.get("orderType") or ""),
        price=info.get("price"),
        trigger_price=str(info.get("triggerPrice") or ""),
        qty=str(info.get("qty") or ""),
        cum_exec_qty=str(info.get("cumExecQty") or ""),
        leaves_qty=str(info.get("leavesQty") or ""),
        updated_time=info.get("updatedTime"),
        create_time=info.get("createTime"),
        reduce_only=bool(info.get("reduceOnly")),
        stop_order_type=str(info.get("stopOrderType") or ""),
        trigger_direction=trigger_direction,
    )


def merge_open_order_items(
    *,
    symbol: str,
    order_filter_pages: list[tuple[str, list[Any]]],
) -> tuple[OpenOrderSnapshot, ...]:
    """Merge Order + StopOrder pages with legacy orderId de-duplication."""
    sym = symbol.strip().upper()
    rows: list[Any] = []
    seen_ids: set[str] = set()
    for _filter, part in order_filter_pages:
        for item in part or []:
            info = item.get("info") if isinstance(item, dict) and item.get("info") else item
            if not isinstance(info, dict):
                continue
            oid = str(info.get("orderId") or "")
            if oid and oid in seen_ids:
                continue
            if oid:
                seen_ids.add(oid)
            rows.append(item)
    orders: list[OpenOrderSnapshot] = []
    for item in rows:
        info = item.get("info") if isinstance(item, dict) and item.get("info") else item
        if not isinstance(info, dict):
            continue
        norm = normalize_open_order_info(info)
        if norm is None:
            continue
        if not norm.symbol:
            norm = replace(norm, symbol=sym)
        orders.append(norm)
    return tuple(orders)