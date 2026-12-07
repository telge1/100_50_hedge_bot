"""Strict positions read for HLM — transport-aware, backward-compatible OM bridge."""

from __future__ import annotations

import time
from typing import Any

try:
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
except ImportError:  # pragma: no cover
    BybitOrderManager = object  # type: ignore[misc, assignment]


def _om_overrides(method_name: str, om: Any) -> bool:
    method = getattr(type(om), method_name, None)
    base = getattr(BybitOrderManager, method_name, None)
    return method is not None and method is not base


def read_positions_for_symbol(
    om: Any,
    *,
    symbol: str,
    category: str = "linear",
) -> dict[str, Any]:
    """
    Read positions without treating transport failure as flat.

    Test/double OMs that override ``fetch_positions`` keep legacy behaviour (no live ``_get``).
    Canonical ``BybitOrderManager`` uses ``fetch_positions_read_result``.
    """
    sym = symbol.strip().upper()
    recv = time.time()

    if _om_overrides("fetch_positions", om):
        try:
            raw = om.fetch_positions(symbol=sym, category=category)
        except Exception as exc:
            return {
                "ok": False,
                "transport_status": "connection_error",
                "data_validity": "unknown",
                "positions": None,
                "reason": "fetch_positions_exception",
                "message": str(exc)[:200],
                "received_timestamp": recv,
            }
        if isinstance(raw, dict):
            return {
                "ok": True,
                "transport_status": "success",
                "data_validity": "valid",
                "positions": raw,
                "reason": None,
                "received_timestamp": recv,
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
        if outcome and not outcome.get("ok"):
            kind = str(outcome.get("error_kind") or "read_failed")
            return {
                "ok": False,
                "transport_status": kind,
                "data_validity": "unknown",
                "positions": None,
                "reason": kind,
                "http_status": outcome.get("http_status"),
                "ret_code": outcome.get("ret_code"),
                "message": outcome.get("message"),
                "received_timestamp": recv,
            }
        return {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "positions": raw,
            "reason": None,
            "received_timestamp": recv,
        }

    if hasattr(om, "fetch_positions_read_result"):
        out = om.fetch_positions_read_result(symbol=sym, category=category)
        if isinstance(out, dict):
            out.setdefault("received_timestamp", recv)
            return out

    if _om_overrides("fetch_positions_direct", om):
        try:
            raw = om.fetch_positions_direct(sym, 5)
        except TypeError:
            raw = om.fetch_positions_direct(symbol=sym, timeout=5)
        except Exception as exc:
            return {
                "ok": False,
                "transport_status": "connection_error",
                "data_validity": "unknown",
                "positions": None,
                "reason": "fetch_positions_direct_exception",
                "message": str(exc)[:200],
                "received_timestamp": recv,
            }
        if raw is None:
            return {
                "ok": False,
                "transport_status": "read_failed",
                "data_validity": "unknown",
                "positions": None,
                "reason": "fetch_positions_direct_none",
                "received_timestamp": recv,
            }
        return {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "positions": list(raw),
            "reason": None,
            "received_timestamp": recv,
        }

    try:
        lst = om.fetch_positions(symbol=sym, category=category)
    except Exception as exc:
        return {
            "ok": False,
            "transport_status": "connection_error",
            "data_validity": "unknown",
            "positions": None,
            "reason": "fetch_positions_exception",
            "message": str(exc)[:200],
            "received_timestamp": recv,
        }
    outcome = dict(getattr(om, "last_get_outcome", None) or {})
    if outcome and not outcome.get("ok"):
        kind = str(outcome.get("error_kind") or "read_failed")
        return {
            "ok": False,
            "transport_status": kind,
            "data_validity": "unknown",
            "positions": None,
            "reason": kind,
            "http_status": outcome.get("http_status"),
            "ret_code": outcome.get("ret_code"),
            "message": outcome.get("message"),
            "received_timestamp": recv,
        }
    if not isinstance(lst, list):
        return {
            "ok": False,
            "transport_status": "success",
            "data_validity": "invalid_shape",
            "positions": None,
            "reason": "fetch_positions_not_list",
            "received_timestamp": recv,
        }
    return {
        "ok": True,
        "transport_status": "success",
        "data_validity": "valid",
        "positions": lst,
        "reason": None,
        "received_timestamp": recv,
    }