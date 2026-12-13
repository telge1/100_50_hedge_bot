"""Debounced FULL exchange validation per symbol (background thread)."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from .hlm_live_finalize_v1 import FINALIZE_FULL, finalize_preview_from_session
from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview
from .hlm_live_preview_sync_v1 import merge_full_validate_diagnostics_onto_authoritative


def preview_root():
    return resolve_live_preview_dir()
from .hlm_perf_v1 import perf_log

_DEBOUNCE_SEC = 0.45

_lock = threading.Lock()
_timers: dict[str, threading.Timer] = {}
_slots: dict[str, dict[str, Any]] = {}


def _slot(sym: str) -> dict[str, Any]:
    sym = sym.upper()
    with _lock:
        if sym not in _slots:
            _slots[sym] = {
                "status": "idle",
                "last_error": None,
                "last_ok_at": None,
                "preview_revision": None,
                "request_id": None,
            }
        return _slots[sym]


def exchange_sync_status(symbol: str) -> dict[str, Any]:
    return dict(_slot(symbol))


def _persist_after_full_validate(
    sym: str,
    live_setup_id: str,
    preview: dict[str, Any],
    *,
    base_revision: int,
) -> None:
    """Revision-guarded persist; never overwrite a newer configured-price commit."""
    from .hlm_hedge_schema_v1 import HlmHedgeValidationError

    root = preview_root()
    try:
        save_preview(
            preview,
            root=root,
            expected_revision=base_revision,
            allow_unchanged_revision=True,
        )
        return
    except HlmHedgeValidationError:
        pass
    latest = load_preview(sym, live_setup_id, root=root)
    if not latest:
        return
    latest_rev = int(latest.get("revision") or 0)
    if latest_rev == base_revision:
        return
    merge_full_validate_diagnostics_onto_authoritative(stale_finalized=preview, authoritative=latest)
    try:
        save_preview(
            latest,
            root=root,
            expected_revision=latest_rev,
            allow_unchanged_revision=True,
        )
    except HlmHedgeValidationError:
        return


def start_real_sync_blockers(symbol: str) -> list[str]:
    st = _slot(symbol).get("status")
    if st == "running":
        return ["PREVIEW_EXCHANGE_SYNC_RUNNING"]
    if st == "error":
        return ["PREVIEW_EXCHANGE_SYNC_FAILED"]
    return []


def schedule_full_validate(
    symbol: str,
    *,
    live_setup_id: str,
    workspace_getter: Callable[[], Any | None],
    reason: str = "debounced",
) -> None:
    sym = symbol.upper()

    def _run() -> None:
        slot = _slot(sym)
        slot["status"] = "running"
        slot["last_error"] = None
        slot["reason"] = reason
        t0 = time.perf_counter()
        try:
            ws = workspace_getter()
            preview = load_preview(sym, live_setup_id, root=preview_root())
            if not preview:
                slot["status"] = "idle"
                return
            base_revision = int(preview.get("revision") or 0)
            out = finalize_preview_from_session(
                ws, preview, {"symbol": sym, "hedge_setup_id": live_setup_id}, FINALIZE_FULL, use_exchange_cache=True
            )
            _persist_after_full_validate(sym, live_setup_id, preview, base_revision=base_revision)
            slot["status"] = "ok"
            slot["last_ok_at"] = time.time()
            slot["preview_revision"] = out.get("preview_revision")
            slot["request_id"] = out.get("request_id")
            perf_log(
                "hlm.preview_synced",
                t0=t0,
                symbol=sym,
                reason=reason,
                preview_revision=out.get("preview_revision"),
            )
        except Exception as exc:
            slot["status"] = "error"
            slot["last_error"] = str(exc)[:200]
            perf_log("hlm.preview_sync_failed", t0=t0, symbol=sym, reason=reason, error=slot["last_error"])

    def _fire() -> None:
        threading.Thread(target=_run, daemon=True, name=f"hlm-sync-{sym}").start()

    with _lock:
        old = _timers.pop(sym, None)
        if old is not None:
            old.cancel()
        timer = threading.Timer(_DEBOUNCE_SEC, _fire)
        _timers[sym] = timer
        timer.daemon = True
        timer.start()
    _slot(sym)["status"] = "pending"


def run_full_validate_now(
    symbol: str,
    *,
    live_setup_id: str,
    workspace_getter: Callable[[], Any | None],
) -> dict[str, Any]:
    sym = symbol.upper()
    slot = _slot(sym)
    slot["status"] = "running"
    t0 = time.perf_counter()
    try:
        ws = workspace_getter()
        preview = load_preview(sym, live_setup_id, root=preview_root())
        if not preview:
            slot["status"] = "idle"
            return {"ok": False, "error": "no_preview"}
        base_revision = int(preview.get("revision") or 0)
        out = finalize_preview_from_session(
            ws, preview, {"symbol": sym, "hedge_setup_id": live_setup_id}, FINALIZE_FULL, use_exchange_cache=False
        )
        _persist_after_full_validate(sym, live_setup_id, preview, base_revision=base_revision)
        preview = load_preview(sym, live_setup_id, root=preview_root()) or preview
        slot.update(
            {
                "status": "ok",
                "last_ok_at": time.time(),
                "last_error": None,
                "preview_revision": out.get("preview_revision"),
                "request_id": out.get("request_id"),
            }
        )
        perf_log("hlm.preview_synced", t0=t0, symbol=sym, reason="immediate")
        return {"ok": True, "preview": preview, "finalize": out, "exchange_sync": exchange_sync_status(sym)}
    except Exception as exc:
        slot["status"] = "error"
        slot["last_error"] = str(exc)[:200]
        perf_log("hlm.preview_sync_failed", t0=t0, symbol=sym, error=slot["last_error"])
        return {"ok": False, "error": slot["last_error"], "exchange_sync": exchange_sync_status(sym)}

