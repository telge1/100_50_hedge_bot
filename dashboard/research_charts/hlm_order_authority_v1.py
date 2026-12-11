"""P6-WS-2 — central exchange order observations (lifecycle evidence, not execution ledger)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_ws_order_normalize_v1 import TERMINAL_ORDER_STATUSES, normalize_ws_order_row

SOURCE_WS = "ws_order_linear"

_ORDER_OBSERVATIONS: dict[str, dict[str, Any]] = {}


def _store_key(symbol: str, order_id: str) -> str:
    return f"{symbol.upper()}:{order_id}"


def clear_order_authority_store() -> None:
    _ORDER_OBSERVATIONS.clear()


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def _obs_freshness(obs: dict[str, Any], row: dict[str, Any]) -> bool:
    prev_ms = int(obs.get("updated_time_ms") or 0)
    new_ms = int(row.get("updated_time_ms") or 0)
    if new_ms and prev_ms and new_ms < prev_ms:
        return False
    return True


def _terminal_regression_blocked(obs: dict[str, Any] | None, new_status: str) -> bool:
    if not obs:
        return False
    prev = str(obs.get("order_status") or "")
    if prev in TERMINAL_ORDER_STATUSES and new_status and new_status != prev:
        return True
    return False


def ingest_ws_order_row(
    raw: dict[str, Any],
    *,
    connection_epoch: int | None = None,
    received_timestamp: float | None = None,
) -> dict[str, Any]:
    norm = normalize_ws_order_row(raw)
    if not norm.get("ok"):
        try:
            from .hlm_execution_trace_obs_v1 import REASON_PARSER_REJECTED, emit_processing_outcome

            emit_processing_outcome(
                reason=REASON_PARSER_REJECTED,
                payload={"detail": norm},
                symbol=str((raw or {}).get("symbol") or "") or None,
            )
        except Exception:
            pass
        return {"ok": False, **norm}
    row = dict(norm["row"])
    key = _store_key(row["symbol"], row["order_id"])
    prev = _ORDER_OBSERVATIONS.get(key)
    recv = float(received_timestamp if received_timestamp is not None else time.time())
    if prev and not _obs_freshness(prev, row):
        out = {
            "ok": True,
            "skipped": "stale_updated_time",
            "order_id": row["order_id"],
            "symbol": row["symbol"],
            "observation": dict(prev),
        }
        _obs_order_authority(out, prev=prev, incoming=row)
        return out
    if _terminal_regression_blocked(prev, row.get("order_status") or ""):
        out = {
            "ok": True,
            "skipped": "terminal_state_regression",
            "order_id": row["order_id"],
            "symbol": row["symbol"],
            "observation": dict(prev),
        }
        _obs_order_authority(out, prev=prev, incoming=row)
        return out
    prev_cum = _dec((prev or {}).get("cum_exec_qty"))
    new_cum = _dec(row.get("cum_exec_qty"))
    duplicate_filled = False
    if (
        prev
        and str(prev.get("order_status") or "") == "Filled"
        and row.get("order_status") == "Filled"
        and prev_cum is not None
        and new_cum is not None
        and prev_cum == new_cum
    ):
        duplicate_filled = True
    obs = {
        **row,
        "source": SOURCE_WS,
        "received_timestamp": recv,
        "connection_epoch": connection_epoch,
        "duplicate_filled_message": duplicate_filled,
        "last_cum_exec_qty": row.get("cum_exec_qty"),
    }
    if prev and prev_cum is not None and new_cum is not None and new_cum < prev_cum:
        obs["cum_exec_regression"] = True
        obs["cum_exec_qty"] = format(prev_cum, "f")
    _ORDER_OBSERVATIONS[key] = obs
    out = {"ok": True, "observation": dict(obs), "duplicate_filled_message": duplicate_filled}
    _obs_order_authority(out, prev=prev, incoming=row)
    return out


def _obs_order_authority(result: dict[str, Any], *, prev: dict[str, Any] | None, incoming: dict[str, Any]) -> None:
    try:
        from .hlm_execution_trace_obs_v1 import (
            REASON_AUTHORITY_REJECTED,
            REASON_DUPLICATE,
            REASON_STALE,
            emit_debug_event,
            emit_processing_outcome,
        )
        from .hlm_execution_trace_v1 import bind_trace_context

        skip = str(result.get("skipped") or "")
        bind_trace_context(
            symbol=str(result.get("symbol") or incoming.get("symbol") or "") or None,
            order_id=str(result.get("order_id") or incoming.get("order_id") or "") or None,
            order_link_id=str((incoming.get("order_link_id") or (prev or {}).get("order_link_id") or "") or None),
            physical_position_idx=incoming.get("position_idx"),
        )
        emit_debug_event(
            "order_authority_decision",
            payload={
                "skipped": skip or None,
                "duplicate_filled_message": result.get("duplicate_filled_message"),
                "order_id": incoming.get("order_id") or result.get("order_id"),
                "order_link_id": incoming.get("order_link_id"),
                "physical_position_idx": incoming.get("position_idx"),
                "previous_status": (prev or {}).get("order_status"),
                "incoming_status": incoming.get("order_status"),
                "qty": incoming.get("qty"),
                "cum_exec_qty": incoming.get("cum_exec_qty"),
                "leaves_qty": incoming.get("leaves_qty"),
                "previous_trigger_price": (prev or {}).get("trigger_price"),
                "incoming_trigger_price": incoming.get("trigger_price"),
                "lifecycle": observation_lifecycle_evidence(result.get("observation") or incoming),
            },
            symbol=str(result.get("symbol") or "") or None,
        )
        if skip == "stale_updated_time":
            emit_processing_outcome(reason=REASON_STALE, payload={"skipped": skip}, symbol=str(result.get("symbol") or "") or None)
        elif skip == "terminal_state_regression":
            emit_processing_outcome(
                reason=REASON_AUTHORITY_REJECTED,
                payload={"skipped": skip},
                symbol=str(result.get("symbol") or "") or None,
            )
        elif result.get("duplicate_filled_message"):
            emit_processing_outcome(reason=REASON_DUPLICATE, payload={"duplicate_filled_message": True}, symbol=str(result.get("symbol") or "") or None)
    except Exception:
        pass


def get_order_observation(*, symbol: str, order_id: str) -> dict[str, Any] | None:
    return _ORDER_OBSERVATIONS.get(_store_key(symbol, order_id))


def observation_lifecycle_evidence(obs: dict[str, Any]) -> dict[str, Any]:
    status = str(obs.get("order_status") or "")
    qty = _dec(obs.get("qty"))
    cum = _dec(obs.get("cum_exec_qty")) or Decimal("0")
    leaves = _dec(obs.get("leaves_qty"))
    return {
        "order_id": obs.get("order_id"),
        "order_link_id": obs.get("order_link_id"),
        "order_status": status,
        "is_terminal": status in TERMINAL_ORDER_STATUSES,
        "is_filled": status == "Filled",
        "is_untriggered": status == "Untriggered",
        "is_triggered": status == "Triggered",
        "original_qty": format(qty, "f") if qty is not None else None,
        "cum_exec_qty": format(cum, "f"),
        "leaves_qty": format(leaves, "f") if leaves is not None else None,
        "trigger_price": obs.get("trigger_price"),
        "updated_time_ms": obs.get("updated_time_ms"),
        "position_idx": obs.get("position_idx"),
        "side": obs.get("side"),
    }