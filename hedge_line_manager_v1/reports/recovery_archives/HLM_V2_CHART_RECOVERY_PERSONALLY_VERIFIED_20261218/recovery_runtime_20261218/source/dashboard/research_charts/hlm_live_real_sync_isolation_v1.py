"""P2 — isolate active REAL execution sync from SIM/chart preparation rebuild."""

from __future__ import annotations

from typing import Any

from .hlm_live_preview_sync_v1 import SYNC_SYNCED, SYNC_STALE, _load_real_session_doc_for_preview, assess_preview_sync


def active_real_sync_locked(
    preview: dict[str, Any] | None,
    *,
    symbol: str | None = None,
    session_doc: dict[str, Any] | None = None,
) -> bool:
    """True when pending entry or active REAL session owns the exchange binding lane."""
    if preview is None and session_doc is None:
        return False
    sess = session_doc
    if sess is None and preview is not None:
        sym = str(symbol or preview.get("symbol") or "").upper()
        sess = _load_real_session_doc_for_preview(preview, symbol=sym)
    if not sess:
        return bool((preview or {}).get("pending_entry_session_active") or (preview or {}).get("real_session_active"))
    if sess.get("pending_entry_session_active"):
        return True
    if sess.get("real_session_active"):
        return True
    if str(sess.get("entry_submit_status") or "") in (
        "EXCHANGE_ACCEPTED",
        "ORDER_CONFIRMED",
        "UNKNOWN_RECONCILIATION_REQUIRED",
    ):
        return bool((sess.get("order_map") or {}).get("live-entry") or sess.get("order_map"))
    return False


def bound_sim_drawing_ids_for_active_real(
    preview: dict[str, Any] | None,
    *,
    session_doc: dict[str, Any] | None = None,
) -> set[str]:
    out: set[str] = set()
    sess = session_doc or {}
    omap = dict(sess.get("order_map") or {})
    for _ref, mapped in omap.items():
        if not isinstance(mapped, dict):
            continue
        if not str(mapped.get("order_id") or "").strip():
            continue
        did = str(mapped.get("drawing_id") or "").strip()
        if did:
            out.add(did)
    for row in (preview or {}).get("action_lines") or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("exchange_order_id") or "").strip():
            did = str(row.get("sim_drawing_id") or "").strip()
            if did:
                out.add(did)
    return out


def assess_preview_sync_for_finalize(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str,
) -> dict[str, Any]:
    """assess_preview_sync with active-REAL binding tolerance (no global blocker bypass)."""
    base = assess_preview_sync(session, preview, symbol=symbol)
    if not active_real_sync_locked(preview, symbol=symbol):
        return base
    sess = _load_real_session_doc_for_preview(preview, symbol=symbol) or {}
    bound = bound_sim_drawing_ids_for_active_real(preview, session_doc=sess)
    if not bound:
        return base
    missing = [str(d) for d in (base.get("missing_sim_drawing_ids") or []) if str(d)]
    missing_unbound = [d for d in missing if d not in bound]
    reasons = list(base.get("reasons") or [])
    if missing and not missing_unbound:
        reasons = [r for r in reasons if r != "sim_drawing_id_absent_on_chart"]
    reasons = [
        r
        for r in reasons
        if not (r.startswith("trigger_price_mismatch:") and bound)
    ]
    status = SYNC_SYNCED if not reasons else SYNC_STALE
    out = dict(base)
    out["status"] = status
    out["reasons"] = reasons
    out["missing_sim_drawing_ids"] = missing_unbound
    out["active_real_sync_isolated"] = True
    return out


def preparation_chart_rebind_forbidden(preview: dict[str, Any] | None, *, symbol: str) -> bool:
    return active_real_sync_locked(preview, symbol=symbol)


def finalize_mode_under_active_real(mode: str, *, locked: bool) -> str:
    if not locked:
        return mode
    if mode in ("full", "sync"):
        return "light"
    return mode