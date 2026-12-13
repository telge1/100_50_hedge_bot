"""P1E — LIGHT / SYNC / FULL preview finalization."""

from __future__ import annotations

from typing import Any, Literal

from .hlm_live_store_v1 import _utc
from .hlm_perf_v1 import perf_begin, perf_log, perf_set_finalize_mode, perf_set_symbol, perf_span

FinalizeMode = Literal["light", "sync", "full"]
FINALIZE_LIGHT: FinalizeMode = "light"
FINALIZE_SYNC: FinalizeMode = "sync"
FINALIZE_FULL: FinalizeMode = "full"


def parse_finalize_mode(raw: str | None, *, default: FinalizeMode = FINALIZE_LIGHT) -> FinalizeMode:
    v = (raw or default).strip().lower()
    if v in (FINALIZE_LIGHT, FINALIZE_SYNC, FINALIZE_FULL):
        return v  # type: ignore[return-value]
    return default


def _apply_blockers(preview: dict[str, Any]) -> None:
    from .hlm_live_readiness_v1 import compute_preview_blockers

    blk = compute_preview_blockers(preview)
    preview["safety_blockers"] = blk["safety_blockers"]
    preview["exchange_blockers"] = blk["exchange_blockers"]
    preview["policy_blockers"] = blk["policy_blockers"]
    preview["real_arm_blockers"] = blk["real_arm_blockers"]
    preview["readiness_notes"] = blk["notes"]


def finalize_preview_from_session(
    session: Any | None,
    preview: dict[str, Any],
    body: dict[str, Any] | None,
    mode: FinalizeMode = FINALIZE_FULL,
    *,
    use_exchange_cache: bool = True,
    rebind_chart_lines: bool | None = None,
) -> dict[str, Any]:
    """Finalize preview; exchange reads only in FULL mode."""
    from .hlm_live_preview_sync_v1 import apply_sync_state, assess_preview_sync, rebuild_body_from_exchange_ref
    from .hlm_live_order_prepare_v1 import rebuild_order_preparation
    from .hlm_live_readiness_v1 import refresh_preview_exchange_state

    sym = str(preview.get("symbol") or "").upper()
    from .hlm_live_real_sync_isolation_v1 import (
        active_real_sync_locked,
        assess_preview_sync_for_finalize,
        finalize_mode_under_active_real,
        preparation_chart_rebind_forbidden,
    )

    locked = active_real_sync_locked(preview, symbol=sym)
    mode = finalize_mode_under_active_real(mode, locked=locked)  # type: ignore[assignment]
    if rebind_chart_lines is None:
        rebind_chart_lines = mode in (FINALIZE_SYNC, FINALIZE_FULL)
    if preparation_chart_rebind_forbidden(preview, symbol=sym):
        rebind_chart_lines = False
    if rebind_chart_lines:
        from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
        from .hlm_prepared_local_drawing_mutation_v1 import prepared_local_configured_price_authority_active

        sid = str(preview.get("live_setup_id") or "")
        doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) if sid else {}
        if prepared_local_configured_price_authority_active(preview, session_doc=doc):
            rebind_chart_lines = False
    rid = preview.get("perf_request_id") or perf_begin(symbol=sym)
    preview["perf_request_id"] = rid
    perf_set_symbol(sym)
    perf_set_finalize_mode(mode)
    rev = int(preview.get("revision") or 0)
    t_all = perf_span("hlm.finalize", mode=mode, preview_revision=rev)

    with t_all:
        if mode == FINALIZE_LIGHT:
            if session is not None:
                apply_sync_state(preview, assess_preview_sync_for_finalize(session, preview, symbol=sym))
            else:
                preview.setdefault("sync_state", {"status": "SYNCED", "reasons": [], "checked_at": _utc()})
            _apply_blockers(preview)
            perf_log("hlm.finalize", ms=0, mode=mode, preview_revision=rev, bybit_skipped=True)
            return {"mode": mode, "request_id": rid, "preview_revision": rev}

        if session is not None:
            if rebind_chart_lines:
                from .hlm_live_preview_sync_v1 import rebind_preview_action_lines_from_chart

                rebind_preview_action_lines_from_chart(session, preview, symbol=sym)
            apply_sync_state(preview, assess_preview_sync_for_finalize(session, preview, symbol=sym))

        rb = dict(body or {})
        rb.update(rebuild_body_from_exchange_ref(preview))

        if mode == FINALIZE_SYNC:
            with perf_span("hlm.reprepare", mode=mode):
                rebuild_order_preparation(preview, body=rb, reuse_readiness=True)
            preview.setdefault("exchange_sync", {})
            es = dict(preview.get("exchange_sync") or {})
            es["status"] = es.get("status") or "light_ok"
            es["last_sync_finalize"] = FINALIZE_SYNC
            es["checked_at"] = _utc()
            preview["exchange_sync"] = es
            _apply_blockers(preview)
            return {"mode": mode, "request_id": rid, "preview_revision": rev}

        with perf_span("hlm.readiness", mode=mode):
            refresh_preview_exchange_state(preview, use_exchange_cache=use_exchange_cache, fresh_for_real=False)
        with perf_span("hlm.reprepare", mode=mode):
            rebuild_order_preparation(preview, body=rb, reuse_readiness=True)
        if session is not None:
            if rebind_chart_lines:
                from .hlm_live_preview_sync_v1 import rebind_preview_action_lines_from_chart

                rebind_preview_action_lines_from_chart(session, preview, symbol=sym)
            apply_sync_state(preview, assess_preview_sync_for_finalize(session, preview, symbol=sym))
        _apply_blockers(preview)
        preview["exchange_sync"] = {
            "status": "ok",
            "last_sync_finalize": FINALIZE_FULL,
            "checked_at": _utc(),
            "request_id": rid,
        }
        from .hlm_bybit_read_coalesce_v1 import clear_preview_read_cache

        clear_preview_read_cache()
        return {"mode": mode, "request_id": rid, "preview_revision": rev}