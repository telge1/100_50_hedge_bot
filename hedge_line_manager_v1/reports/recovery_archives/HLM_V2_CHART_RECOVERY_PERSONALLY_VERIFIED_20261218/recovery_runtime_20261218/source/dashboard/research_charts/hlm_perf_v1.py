"""Structured HLM performance spans (no secrets)."""

from __future__ import annotations

import contextvars
import logging
import time
import uuid
from typing import Any

logger = logging.getLogger(__name__)

_ctx_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("hlm_perf_request_id", default=None)
_ctx_symbol: contextvars.ContextVar[str | None] = contextvars.ContextVar("hlm_perf_symbol", default=None)
_bybit_calls: contextvars.ContextVar[int] = contextvars.ContextVar("hlm_bybit_calls", default=0)
_finalize_mode: contextvars.ContextVar[str | None] = contextvars.ContextVar("hlm_finalize_mode", default=None)


def perf_begin(*, symbol: str | None = None, request_id: str | None = None) -> str:
    rid = request_id or str(uuid.uuid4())[:12]
    _ctx_request_id.set(rid)
    _ctx_symbol.set((symbol or "").upper() or None)
    _bybit_calls.set(0)
    return rid


def perf_set_symbol(symbol: str | None) -> None:
    _ctx_symbol.set((symbol or "").upper() or None)


def perf_set_finalize_mode(mode: str | None) -> None:
    _finalize_mode.set((mode or "").lower() or None)


def perf_bybit_inc(*, kind: str = "rest", endpoint: str = "") -> None:
    _bybit_calls.set(_bybit_calls.get() + 1)
    logger.debug(
        "hlm.bybit.read request_id=%s symbol=%s kind=%s endpoint=%s",
        _ctx_request_id.get(),
        _ctx_symbol.get(),
        kind,
        endpoint,
    )


def perf_bybit_calls() -> int:
    return _bybit_calls.get()


def perf_log(span: str, *, ms: float | None = None, t0: float | None = None, **extra: Any) -> None:
    if t0 is not None:
        ms = (time.perf_counter() - t0) * 1000.0
    payload: dict[str, Any] = {
        "span": span,
        "request_id": _ctx_request_id.get(),
        "symbol": _ctx_symbol.get(),
        "ms": round(float(ms or 0.0), 2),
        "bybit_rest_calls": _bybit_calls.get(),
        "finalize_mode": _finalize_mode.get(),
    }
    for k, v in extra.items():
        if v is not None:
            payload[k] = v
    logger.info("hlm.perf %s", payload)


class perf_span:
    def __init__(self, name: str, **extra: Any) -> None:
        self.name = name
        self.extra = extra
        self.t0: float | None = None

    def __enter__(self) -> perf_span:
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        perf_log(self.name, t0=self.t0, **self.extra)