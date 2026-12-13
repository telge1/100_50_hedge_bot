"""Open-order normalization oracle vs legacy ``fetch_open_orders`` merge logic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from hlm.exchange.bybit.rest.normalize import merge_open_order_items

_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"


def _legacy_fetch_open_orders_oracle(
    symbol: str,
    order_filter_pages: list[tuple[str, list[Any]]],
) -> dict[str, Any]:
    """Inlined from ``hlm_bybit_readonly_v1.fetch_open_orders`` (normalization only)."""
    sym = symbol.strip().upper()
    rows: list[Any] = []
    seen_ids: set[str] = set()
    for _order_filter, part in order_filter_pages:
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
    orders = []
    for item in rows:
        info = item.get("info") if isinstance(item, dict) and item.get("info") else item
        if not isinstance(info, dict):
            continue
        orders.append(
            {
                "orderId": str(info.get("orderId") or ""),
                "orderLinkId": str(info.get("orderLinkId") or ""),
                "symbol": str(info.get("symbol") or "").upper(),
                "side": str(info.get("side") or ""),
                "positionIdx": int(info.get("positionIdx") or 0),
                "orderStatus": str(info.get("orderStatus") or ""),
                "orderType": str(info.get("orderType") or ""),
                "price": info.get("price"),
                "triggerPrice": str(info.get("triggerPrice") or ""),
                "qty": str(info.get("qty") or ""),
                "cumExecQty": str(info.get("cumExecQty") or ""),
                "leavesQty": str(info.get("leavesQty") or ""),
                "updatedTime": info.get("updatedTime"),
                "createTime": info.get("createTime"),
                "reduceOnly": bool(info.get("reduceOnly")),
                "stopOrderType": str(info.get("stopOrderType") or ""),
            }
        )
    return {"ok": True, "symbol": sym, "orders": orders, "order_writes_disabled": True}


def _pages_from_fixture(name: str) -> list[tuple[str, list[Any]]]:
    payload = json.loads((_FIX / name).read_text(encoding="utf-8"))
    out: list[tuple[str, list[Any]]] = []
    for page in payload["pages"]:
        out.append((str(page["order_filter"]), list(page.get("rows") or [])))
    return out


def test_mixed_orders_equivalent_to_legacy_oracle() -> None:
    pages = _pages_from_fixture("open_order_pages_mixed.json")
    legacy = _legacy_fetch_open_orders_oracle("DOGEUSDT", pages)
    v2 = [o.to_legacy_dict() for o in merge_open_order_items(symbol="DOGEUSDT", order_filter_pages=pages)]
    assert len(v2) == 3
    for leg_row, v2_row in zip(legacy["orders"], v2, strict=True):
        assert leg_row == {k: v for k, v in v2_row.items() if k in leg_row}


def test_duplicate_order_id_deduped() -> None:
    dup_row = {
        "info": {
            "orderId": "dup-1",
            "orderLinkId": "a",
            "symbol": "DOGEUSDT",
            "side": "Buy",
            "positionIdx": 1,
            "orderStatus": "New",
            "orderType": "Limit",
            "price": "1",
            "triggerPrice": "",
            "qty": "1",
            "cumExecQty": "0",
            "leavesQty": "1",
            "reduceOnly": False,
            "stopOrderType": "",
        }
    }
    pages = [("Order", [dup_row, dup_row]), ("StopOrder", [])]
    legacy = _legacy_fetch_open_orders_oracle("DOGEUSDT", pages)
    v2 = merge_open_order_items(symbol="DOGEUSDT", order_filter_pages=pages)
    assert len(legacy["orders"]) == 1
    assert len(v2) == 1