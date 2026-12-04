"""Order amend — legacy vendor had amend_order_direct; canonical OM uses raw _post."""

from __future__ import annotations

import json
import time
from typing import Any

from .canonical import BybitOrderManager
from .payload_builders import amend_order_body
from .result import ExchangeCallResult, dry_run_result, from_bybit_post


def amend_order(
    om: BybitOrderManager,
    *,
    symbol: str,
    order_id: str,
    price: str | None = None,
    qty: str | None = None,
    trigger_price: str | None = None,
    dry_run: bool = True,
) -> ExchangeCallResult:
    body = amend_order_body(
        symbol=symbol, order_id=order_id, price=price, qty=qty, trigger_price=trigger_price
    )
    fn = "BybitOrderManager._post → /v5/order/amend"
    if dry_run:
        return dry_run_result(endpoint="/v5/order/amend", canonical_function=fn, request_body=body)
    t0 = time.perf_counter()
    raw = om._post("/v5/order/amend", json.dumps(body))
    return from_bybit_post(
        raw=raw,
        endpoint="/v5/order/amend",
        canonical_function=fn,
        request_body=body,
        request_json=json.dumps(body, separators=(",", ":")),
        t0=t0,
        om=om,
    )