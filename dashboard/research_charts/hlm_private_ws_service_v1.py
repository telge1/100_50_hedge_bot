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
_OVERFLOW_LOCK = threading.Lock()
_OVERFLOW_RUNNING = False
_OVERFLOW_PENDING_GEN = 0

WS_ENSURE_WAIT_SEC = float(__import__("os").environ.get("HLM_PRIVATE_WS_ENSURE_WAIT_SEC", "45"))


def _readiness_overall(snap: dict[str, Any]) -> str:
    pr = snap.get("private_ws_readiness")
    if isinstance(pr, dict) and pr.get("overall"):
        return str(pr.get("overall"))
    if snap.get("overall"):
        return str(snap.get("overall"))
    return "NOT_READY"


def _readiness_dict(snap: dict[str, Any]) -> dict[str, Any]:
    pr = snap.get("private_ws_readiness")
    return dict(pr) if isinstance(pr, dict) else dict(snap)


def _format_ensure_response(
    snap: dict[str, Any],
    *,
    ensured: bool,
    wait_timed_out: bool = False,
    ensure_accepted: bool = True,
    error: str | None = None,
) -> dict[str, Any]:
    pr = _readiness_dict(snap)
    overall = _readiness_overall(snap)
    ready = overall == "READY"
    out: dict[str, Any] = {
        "ok": error is None,
        "ensure_accepted": ensure_accepted,
        "ready": ready,
        "overall": overall,
        "ensured": ensured and ready,
        "private_ws_readiness": pr,
        "execution_subscription": snap.get("execution_subscription")
        or {
            "execution_fast_linear": pr.get("execution_fast_subscribed"),
            "execution_linear": pr.get("execution_full_subscribed"),
        },
    }
    if wait_timed_out:
        out["wait_timed_out"] = True
    if error:
        out["error"] = error
    return out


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


def schedule_message_queue_overflow_recovery(
    *,
    overflow_generation: int,
    symbols: list[str] | None = None,
) -> None:
    """One recovery pump. A newer overflow while running is folded into the next loop, not a second worker."""
    gen = int(overflow_generation)
    with _OVERFLOW_LOCK:
        global _OVERFLOW_RUNNING, _OVERFLOW_PENDING_GEN
        _OVERFLOW_PENDING_GEN = max(int(_OVERFLOW_PENDING_GEN or 0), gen)
        if _OVERFLOW_RUNNING:
            return
        _OVERFLOW_RUNNING = True

    def _work() -> None:
        global _OVERFLOW_RUNNING, _OVERFLOW_PENDING_GEN
        try:
            while True:
                with _OVERFLOW_LOCK:
                    g = int(_OVERFLOW_PENDING_GEN or 0)
                recover_after_message_queue_overflow(overflow_generation=g, symbols=symbols)
                with _OVERFLOW_LOCK:
                    if int(_OVERFLOW_PENDING_GEN or 0) > g:
                        continue
                    _OVERFLOW_RUNNING = False
                    return
        except Exception:
            logger.warning("message queue overflow recovery failed", exc_info=True)
            with _OVERFLOW_LOCK:
                _OVERFLOW_RUNNING = False

    threading.Thread(target=_work, name="hlm-ws-overflow-resync", daemon=True).start()


def recover_after_message_queue_overflow(
    *,
    overflow_generation: int,
    symbols: list[str] | None = None,
) -> dict[str, Any]:
    """Canonical REST positions/orders + owned execution recovery. Does not restore READY if a newer overflow landed."""
    from .hlm_private_ws_readiness_v1 import readiness_from_status
    from .hlm_worker_status_v1 import utc_now

    snap = readiness_from_status()
    current = int(snap.get("message_queue_overflow_generation") or 0)
    gen = int(overflow_generation)
    epoch = int(snap.get("connection_epoch") or 0)
    if current != gen:
        return {"ok": False, "skipped": "stale_overflow_generation", "generation": gen, "current": current}
    target = list(symbols or []) or _symbols_for_exchange_sync()
    sync = _run_rest_exchange_sync_for_overflow(connection_epoch=epoch, symbols=target, overflow_generation=gen)
    if not sync.get("ok"):
        return {"ok": False, "sync": sync, "overflow_generation": gen, "at": utc_now()}
    session_out = _recover_owned_sessions_after_overflow(fetched=sync.get("fetched") or {})
    snap2 = readiness_from_status()
    if int(snap2.get("message_queue_overflow_generation") or 0) != gen:
        return {
            "ok": False,
            "skipped": "newer_overflow_during_recovery",
            "generation": gen,
            "current": snap2.get("message_queue_overflow_generation"),
            "session_recovery": session_out,
        }
    from .hlm_private_ws_readiness_v1 import mark_exchange_sync_complete

    ready = mark_exchange_sync_complete(
        connection_epoch=epoch,
        symbols=target,
        conflict=bool(session_out.get("conflict")),
        overflow_generation=gen,
    )
    try:
        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

        emit_ws_connection_event(
            "ws_rest_resync_completed",
            payload={
                "reason": "message_queue_overflow",
                "overflow_generation": gen,
                "ok": not ready.get("message_queue_overflow_unresolved"),
                "symbols": target,
            },
        )
    except Exception:
        pass
    return {"ok": not ready.get("message_queue_overflow_unresolved"), "readiness": ready, "session_recovery": session_out}


def _run_rest_exchange_sync_for_overflow(
    *,
    connection_epoch: int,
    symbols: list[str],
    overflow_generation: int,
) -> dict[str, Any]:
    """Same canonical REST reads as subscribe sync, but never lets a stale complete clear overflow."""
    from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders, fetch_positions

    fetched: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    if not symbols:
        return {"ok": True, "symbols": [], "fetched": fetched, "overflow_generation": overflow_generation}
    for sym in symbols:
        try:
            pos = fetch_positions(sym)
            orders = fetch_open_orders(sym)
            fetched[sym] = {"positions": pos, "orders": orders}
            if not pos.get("ok", True):
                errors.append(f"positions:{sym}")
            if not orders.get("ok", True):
                errors.append(f"orders:{sym}")
        except HlmPrivateReadBlocked as exc:
            return {"ok": False, "blocked": True, "reason": "private_read_blocked", "detail": str(exc)[:200]}
        except Exception as exc:
            logger.warning("overflow REST sync %s: %s", sym, exc)
            errors.append(f"{sym}:{exc}"[:80])
    return {
        "ok": not errors,
        "symbols": symbols,
        "fetched": fetched,
        "errors": errors,
        "overflow_generation": overflow_generation,
        "connection_epoch": connection_epoch,
    }


def _recover_owned_sessions_after_overflow(*, fetched: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from .hlm_autonomous_session_scan_v1 import iter_owned_real_sessions
    from .hlm_flat_accounting_recovery_v1 import accounting_deficits_for_session, try_recover_session_accounting_deficits
    from .hlm_live_worker_queue_v1 import serialized_setup
    from .hlm_order_authority_v1 import ingest_ws_order_row
    from .hlm_position_authority_integration_v1 import update_position_authority_from_reconcile
    from .hlm_worker_engine_v1 import HlmWorkerEngine

    engine = HlmWorkerEngine()
    recovered: list[dict[str, Any]] = []
    conflict = False
    for sym, live_sid, doc in iter_owned_real_sessions():
        bundle = fetched.get(sym.upper()) or fetched.get(sym) or {}
        pos = dict(bundle.get("positions") or {})
        orders = dict(bundle.get("orders") or {})
        try:
            with serialized_setup(sym, live_sid, blocking=True) as acquired:
                if not acquired:
                    conflict = True
                    recovered.append({"symbol": sym, "live_setup_id": live_sid, "ok": False, "error": "setup_lock_busy"})
                    continue
                reconcile = {
                    "ok": bool(pos.get("ok", True)),
                    "positions": {"long": pos.get("long") or [], "short": pos.get("short") or []},
                    "positions_read": {"ok": bool(pos.get("ok", True))},
                }
                update_position_authority_from_reconcile(
                    symbol=sym,
                    live_setup_id=live_sid,
                    trade_generation=doc.get("trade_generation"),
                    reconcile=reconcile,
                )
                executor = None
                try:
                    from .hlm_live_real_session_v1 import HlmLiveRealSession
                    from .hlm_live_store_v1 import resolve_live_preview_dir

                    live_sess = HlmLiveRealSession.open(sym, live_sid, preview_root=resolve_live_preview_dir())
                    executor = live_sess.executor
                except Exception:
                    executor = None
                for row in orders.get("orders") or []:
                    if isinstance(row, dict):
                        ingest_ws_order_row(row)
                base = str(live_sid).replace("-live", "")
                st = engine.ensure_setup(sym, base)
                if doc.get("trade_generation") is not None:
                    st.recorded_trade_generation = int(doc["trade_generation"])
                rec = try_recover_session_accounting_deficits(
                    engine, st, doc, symbol=sym, executor=executor
                )
                remaining = rec.get("remaining_deficits") or accounting_deficits_for_session(doc, st, symbol=sym)
                if remaining:
                    conflict = True
                recovered.append(
                    {
                        "symbol": sym,
                        "live_setup_id": live_sid,
                        "ok": not remaining,
                        "remaining_deficits": remaining,
                        **rec,
                    }
                )
        except Exception as exc:
            conflict = True
            logger.warning("overflow session recovery %s %s: %s", sym, live_sid, exc)
            recovered.append({"symbol": sym, "live_setup_id": live_sid, "ok": False, "error": str(exc)[:200]})
    return {"ok": not conflict, "conflict": conflict, "recovered": recovered}


def request_private_ws_connection(*, reason: str = "ensure") -> None:
    from .hlm_autonomous_worker_v1 import request_autonomous_private_ws_start
    from .hlm_private_ws_readiness_v1 import detach_stale_legacy_ws_connection_evidence

    detach_stale_legacy_ws_connection_evidence()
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
                        snap = readiness_public_snapshot()
                        pr = _readiness_dict(snap)
                        if _readiness_overall(snap) == "READY":
                            break
                        if (
                            pr.get("authenticated")
                            and pr.get("position_subscribed")
                            and pr.get("order_subscribed")
                            and pr.get("heartbeat_ok")
                        ):
                            epoch = int(pr.get("connection_epoch") or 0)
                            if epoch > 0 and not pr.get("exchange_synced"):
                                on_private_ws_subscribed_sync(connection_epoch=epoch, symbol=symbol)
                        time.sleep(0.2)
                    out = readiness_public_snapshot()
                    inflight["result"] = _format_ensure_response(out, ensured=True)
                except Exception as exc:
                    inflight["result"] = _format_ensure_response(
                        readiness_public_snapshot(),
                        ensured=False,
                        ensure_accepted=False,
                        error=str(exc)[:200],
                    )
                finally:
                    inflight["done"] = True

            threading.Thread(target=_work, name="hlm-private-ws-ensure", daemon=True).start()

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if inflight.get("done"):
            result = inflight.get("result")
            if isinstance(result, dict) and "ready" in result:
                return result
            return _format_ensure_response(result or readiness_public_snapshot(), ensured=True)
        time.sleep(0.25)

    snap = readiness_public_snapshot()
    return _format_ensure_response(snap, ensured=False, wait_timed_out=True)


def private_ws_entry_gate() -> dict[str, Any]:
    return assert_ready_for_primary_entry()