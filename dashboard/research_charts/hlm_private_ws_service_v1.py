"""Central private WebSocket ensure + REST sync (direction-neutral)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .hlm_autonomous_session_scan_v1 import iter_owned_real_sessions
from .hlm_private_ws_readiness_v1 import (
    assert_ready_for_primary_entry,
    mark_exchange_sync_complete,
    patch_readiness,
    readiness_from_status,
    readiness_public_snapshot,
)
from .hlm_worker_status_v1 import utc_now

logger = logging.getLogger(__name__)

_ENSURE_LOCK = threading.Lock()
_ENSURE_INFLIGHT: dict[str, Any] | None = None

WS_ENSURE_WAIT_SEC = float(__import__("os").environ.get("HLM_PRIVATE_WS_ENSURE_WAIT_SEC", "45"))


def _symbols_for_exchange_sync(extra_symbol: str | None = None) -> list[str]:
    symbols: list[str] = []
    seen: set[str] = set()
    for sym, _sid, _doc in iter_owned_real_sessions():
        if sym not in seen:
            seen.add(sym)
            symbols.append(sym)
    if extra_symbol:
        u = extra_symbol.strip().upper()
        if u and u not in seen:
            symbols.append(u)
    return symbols


def _run_rest_exchange_sync(*, connection_epoch: int, symbols: list[str]) -> dict[str, Any]:
    """Canonical REST positions + open orders per symbol (no WS overwrite of newer hints)."""
    from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders, fetch_positions

    try:
        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

        emit_ws_connection_event(
            "ws_rest_resync_started",
            payload={"connection_epoch": connection_epoch, "symbols": list(symbols)},
        )
    except Exception:
        pass
    if not symbols:
        mark_exchange_sync_complete(connection_epoch=connection_epoch, symbols=[])
        try:
            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

            emit_ws_connection_event(
                "ws_rest_resync_completed",
                payload={"connection_epoch": connection_epoch, "symbols": [], "ok": True, "skipped": "no_symbols"},
            )
        except Exception:
            pass
        return {"ok": True, "symbols": [], "skipped": "no_symbols"}

    errors: list[str] = []
    for sym in symbols:
        try:
            pos = fetch_positions(sym)
            if not pos.get("ok", True):
                errors.append(f"positions:{sym}")
            orders = fetch_open_orders(sym)
            if not orders.get("ok", True):
                errors.append(f"orders:{sym}")
        except HlmPrivateReadBlocked as exc:
            return {
                "ok": False,
                "blocked": True,
                "reason": "private_read_blocked",
                "detail": str(exc)[:200],
            }
        except Exception as exc:
            logger.warning("private ws REST sync %s: %s", sym, exc)
            errors.append(f"{sym}:{exc}"[:80])
    conflict = bool(errors)
    mark_exchange_sync_complete(connection_epoch=connection_epoch, symbols=symbols, conflict=conflict)
    try:
        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

        emit_ws_connection_event(
            "ws_rest_resync_completed",
            payload={
                "connection_epoch": connection_epoch,
                "symbols": list(symbols),
                "ok": not conflict,
                "errors": errors,
            },
        )
    except Exception:
        pass
    return {"ok": not conflict, "symbols": symbols, "errors": errors}


def on_private_ws_subscribed_sync(*, connection_epoch: int, symbol: str | None = None) -> dict[str, Any]:
    """REST reconciliation after WS subscribe (does not overwrite WS hints)."""
    symbols = _symbols_for_exchange_sync(symbol)
    return _run_rest_exchange_sync(connection_epoch=connection_epoch, symbols=symbols)


def request_private_ws_connection(*, reason: str = "ensure") -> None:
    from .hlm_autonomous_worker_v1 import request_autonomous_private_ws_start

    patch_readiness({"ensure_requested_at": utc_now(), "ensure_reason": reason[:120]})
    request_autonomous_private_ws_start(reason=reason)


def ensure_private_ws(
    *,
    symbol: str | None = None,
    wait_timeout_sec: float | None = None,
    reason: str = "panel_open",
) -> dict[str, Any]:
    """
    Idempotent: start worker if needed, request WS connect, optionally wait for READY.
  Queue concurrent callers on one inflight ensure.
    """
    from .hlm_autonomous_worker_v1 import start_autonomous_worker_background

    start_autonomous_worker_background()
    timeout = wait_timeout_sec if wait_timeout_sec is not None else WS_ENSURE_WAIT_SEC
    try:
        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

        emit_ws_connection_event(
            "ws_ensure_requested",
            payload={"reason": reason[:120], "symbol": (symbol or "").upper() or None},
        )
    except Exception:
        pass

    with _ENSURE_LOCK:
        global _ENSURE_INFLIGHT
        if _ENSURE_INFLIGHT and _ENSURE_INFLIGHT.get("done") is not True:
            inflight = _ENSURE_INFLIGHT
            try:
                from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                emit_ws_connection_event(
                    "ws_connection_reused",
                    payload={"kind": "ensure_inflight", "reason": reason[:120]},
                )
            except Exception:
                pass
        else:
            inflight = {"started_at": time.monotonic(), "done": False, "result": None}
            _ENSURE_INFLIGHT = inflight

            def _work() -> None:
                try:
                    request_private_ws_connection(reason=reason)
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        snap = readiness_from_status()
                        if snap.get("position_subscribed") and snap.get("order_subscribed") and snap.get("authenticated"):
                            epoch = int(snap.get("connection_epoch") or 0)
                            if not snap.get("exchange_synced"):
                                on_private_ws_subscribed_sync(connection_epoch=epoch, symbol=symbol)
                            break
                        time.sleep(0.2)
                    out = readiness_public_snapshot()
                    inflight["result"] = {**out, "ensured": True}
                except Exception as exc:
                    inflight["result"] = {"ok": False, "error": str(exc)[:200]}
                finally:
                    inflight["done"] = True

            threading.Thread(target=_work, name="hlm-private-ws-ensure", daemon=True).start()

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if inflight.get("done"):
            result = inflight.get("result") or readiness_public_snapshot()
            return {"ok": True, "ensured": True, **result}
        time.sleep(0.25)

    snap = readiness_public_snapshot()
    return {
        "ok": True,
        "ensured": False,
        "wait_timed_out": True,
        **snap,
    }


def private_ws_entry_gate() -> dict[str, Any]:
    return assert_ready_for_primary_entry()