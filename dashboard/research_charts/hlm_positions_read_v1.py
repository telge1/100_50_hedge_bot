"""Strict positions read for HLM — transport-aware, backward-compatible OM bridge."""

from __future__ import annotations

import time
from typing import Any

try:
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
except ImportError:  # pragma: no cover
    BybitOrderManager = object  # type: ignore[misc, assignment]

_POSITION_LIST_PATH = "/v5/position/list"


def _om_overrides(method_name: str, om: Any) -> bool:
    method = getattr(type(om), method_name, None)
    base = getattr(BybitOrderManager, method_name, None)
    return method is not None and method is not base


def _fail(
    *,
    transport_status: str,
    reason: str,
    recv: float,
    message: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "ok": False,
        "transport_status": transport_status,
        "data_validity": "unknown",
        "positions": None,
        "reason": reason,
        "message": message,
        "received_timestamp": recv,
        **extra,
    }


def read_positions_for_symbol(
    om: Any,
    *,
    symbol: str,
    category: str = "linear",
) -> dict[str, Any]:
    """
    Production path: ``fetch_positions_read_result`` on canonical OM.

    Isolated tests set ``hlm_test_positions_double`` and override ``fetch_positions`` /
    ``fetch_positions_direct`` — method override alone is not treated as a test double.
    """
    sym = symbol.strip().upper()
    recv = time.time()
    test_double = bool(getattr(om, "hlm_test_positions_double", False))

    if test_double and _om_overrides("fetch_positions", om):
        return _read_from_test_double_fetch_positions(om, sym=sym, category=category, recv=recv)

    if hasattr(om, "fetch_positions_read_result"):
        out = om.fetch_positions_read_result(symbol=sym, category=category)
        if isinstance(out, dict):
            out.setdefault("received_timestamp", recv)
            return out
        return _fail(transport_status="read_failed", reason="read_result_invalid", recv=recv)

    if test_double and _om_overrides("fetch_positions_direct", om):
        return _read_from_fetch_positions_direct(om, sym=sym, recv=recv)

    return _fail(transport_status="read_failed", reason="strict_read_unavailable", recv=recv)


def _read_from_test_double_fetch_positions(
    om: Any,
    *,
    sym: str,
    category: str,
    recv: float,
) -> dict[str, Any]:
    try:
        raw = om.fetch_positions(symbol=sym, category=category)
    except Exception as exc:
        return _fail(transport_status="connection_error", reason="fetch_positions_exception", recv=recv, message=str(exc)[:200])
    if isinstance(raw, dict):
        return {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "positions": raw,
            "reason": None,
            "received_timestamp": recv,
            "read_contract": "test_double_dict",
        }
    if not isinstance(raw, list):
        return {
            "ok": False,
            "transport_status": "success",
            "data_validity": "invalid_shape",
            "positions": None,
            "reason": "fetch_positions_not_list",
            "received_timestamp": recv,
        }
    outcome = dict(getattr(om, "last_get_outcome", None) or {})
    if outcome.get("path") and outcome.get("path") != _POSITION_LIST_PATH:
        return _fail(transport_status="outcome_path_mismatch", reason="last_get_outcome_path_mismatch", recv=recv)
    if outcome and not outcome.get("ok"):
        kind = str(outcome.get("error_kind") or "read_failed")
        return _fail(
            transport_status=kind,
            reason=kind,
            recv=recv,
            http_status=outcome.get("http_status"),
            ret_code=outcome.get("ret_code"),
            message=outcome.get("message"),
        )
    return {
        "ok": True,
        "transport_status": "success",
        "data_validity": "valid",
        "positions": raw,
        "reason": None,
        "received_timestamp": recv,
        "read_contract": "test_double_list",
    }


def _read_from_fetch_positions_direct(om: Any, *, sym: str, recv: float) -> dict[str, Any]:
    try:
        raw = om.fetch_positions_direct(sym, 5)
    except TypeError:
        raw = om.fetch_positions_direct(symbol=sym, timeout=5)
    except Exception as exc:
        return _fail(transport_status="connection_error", reason="fetch_positions_direct_exception", recv=recv, message=str(exc)[:200])
    if raw is None:
        return _fail(transport_status="read_failed", reason="fetch_positions_direct_none", recv=recv)
    return {
        "ok": True,
        "transport_status": "success",
        "data_validity": "valid",
        "positions": list(raw),
        "reason": None,
        "received_timestamp": recv,
        "read_contract": "test_double_direct",
    }