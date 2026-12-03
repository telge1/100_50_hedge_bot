from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass
class ExchangeCallResult:
    """Normalized wrapper — HTTP 200 alone is not success."""

    ok: bool
    exchange_success: bool
    http_status: int | None = None
    ret_code: int | None = None
    ret_msg: str | None = None
    endpoint: str = ""
    canonical_function: str = ""
    request_body: dict[str, Any] | None = None
    request_json: str = ""
    order_id: str | None = None
    order_link_id: str | None = None
    latency_ms: float | None = None
    raw: Any = None
    error: str | None = None
    dry_run: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "exchange_success": self.exchange_success,
            "http_status": self.http_status,
            "ret_code": self.ret_code,
            "ret_msg": self.ret_msg,
            "endpoint": self.endpoint,
            "canonical_function": self.canonical_function,
            "request_body": self.request_body,
            "request_json": self.request_json,
            "order_id": self.order_id,
            "order_link_id": self.order_link_id,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "dry_run": self.dry_run,
            **self.extra,
        }


def exchange_success(raw: Mapping[str, Any] | None) -> bool:
    return isinstance(raw, dict) and raw.get("retCode") == 0


def from_bybit_post(
    *,
    raw: Mapping[str, Any] | None,
    endpoint: str,
    canonical_function: str,
    request_body: dict[str, Any] | None,
    request_json: str,
    t0: float,
    om: Any,
) -> ExchangeCallResult:
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    err = getattr(om, "last_post_error", None) or {}
    http_status = err.get("http_status")
    if raw is None:
        return ExchangeCallResult(
            ok=False,
            exchange_success=False,
            http_status=http_status,
            ret_code=err.get("retCode"),
            ret_msg=err.get("retMsg") or err.get("error") or err.get("message"),
            endpoint=endpoint,
            canonical_function=canonical_function,
            request_body=request_body,
            request_json=request_json,
            latency_ms=latency_ms,
            error="exchange_post_failed",
        )
    success = exchange_success(raw)
    res = raw.get("result") or {}
    order_id = res.get("orderId") if isinstance(res, dict) else None
    return ExchangeCallResult(
        ok=success,
        exchange_success=success,
        http_status=200,
        ret_code=raw.get("retCode"),
        ret_msg=raw.get("retMsg"),
        endpoint=endpoint,
        canonical_function=canonical_function,
        request_body=request_body,
        request_json=request_json,
        order_id=str(order_id) if order_id else None,
        order_link_id=(request_body or {}).get("orderLinkId"),
        latency_ms=latency_ms,
        raw=raw,
    )


def dry_run_result(
    *,
    endpoint: str,
    canonical_function: str,
    request_body: dict[str, Any],
) -> ExchangeCallResult:
    return ExchangeCallResult(
        ok=True,
        exchange_success=False,
        dry_run=True,
        endpoint=endpoint,
        canonical_function=canonical_function,
        request_body=request_body,
        request_json=json.dumps(request_body, separators=(",", ":")),
        order_link_id=request_body.get("orderLinkId"),
        latency_ms=0.0,
        extra={"note": "DRY_RUN"},
    )