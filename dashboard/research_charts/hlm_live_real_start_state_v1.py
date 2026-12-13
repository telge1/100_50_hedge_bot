"""REAL START pre-start preview/chart consistency (no SIM fingerprint dependency)."""

from __future__ import annotations

from typing import Any

from .hlm_live_preview_sync_v1 import (
    SYNC_STALE,
    SYNC_SYNCED,
    _load_real_session_doc_for_preview,
    _utc,
    build_action_lines_from_chart,
    chart_hline_in_preview_action_lines,
    preview_action_line_fingerprint,
)
from .hlm_live_real_sync_isolation_v1 import active_real_sync_locked


def pre_start_configuration_active(
    preview: dict[str, Any] | None,
    *,
    symbol: str,
    session_doc: dict[str, Any] | None = None,
) -> bool:
    """True when validating a new REAL start (not pending/active REAL execution)."""
    return not active_real_sync_locked(preview, symbol=symbol, session_doc=session_doc)


def _session_doc(preview: dict[str, Any] | None, *, symbol: str) -> dict[str, Any] | None:
    return _load_real_session_doc_for_preview(preview, symbol=symbol)


def clear_stale_pre_start_line_metadata(
    line: dict[str, Any],
    *,
    session_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    """Drop historical exchange bindings on preview lines when no REAL session owns them."""
    row = dict(line)
    if session_doc and (
        session_doc.get("real_session_active")
        or session_doc.get("pending_entry_session_active")
    ):
        return row
    oid = str(row.get("exchange_order_id") or "").strip()
    if oid and session_doc and (session_doc.get("order_map") or {}).get(str(row.get("live_line_ref") or "")):
        mapped = (session_doc.get("order_map") or {}).get(str(row.get("live_line_ref") or "")) or {}
        if str((mapped or {}).get("order_id") or "") == oid and session_doc.get("real_session_active"):
            return row
    row.pop("hedge_fill_demoted", None)
    if str(row.get("exchange_status") or "").upper() in ("FILLED", "ACTIVE", "REPLACING"):
        row.pop("exchange_status", None)
        row.pop("exchange_order_id", None)
        row.pop("exchange_trigger_price", None)
    row.pop("armed", None)
    return row


def archive_obsolete_pre_start_action_lines(
    preview: dict[str, Any],
    *,
    session_doc: dict[str, Any] | None,
    canonical_lines: list[dict[str, Any]],
) -> bool:
    """Move preview-only stale rows to archived_action_lines; keep canonical chart-backed set."""
    sym = str(preview.get("symbol") or "").upper()
    canon_ids = {str(ln.get("sim_drawing_id") or "") for ln in canonical_lines if str(ln.get("sim_drawing_id") or "")}
    canon_refs = {str(ln.get("live_line_ref") or "") for ln in canonical_lines if str(ln.get("live_line_ref") or "")}
    kept: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = list(preview.get("archived_action_lines") or [])
    changed = False
    for raw in list(preview.get("action_lines") or []):
        if not isinstance(raw, dict):
            continue
        line = clear_stale_pre_start_line_metadata(raw, session_doc=session_doc)
        sid = str(line.get("sim_drawing_id") or "")
        ref = str(line.get("live_line_ref") or "")
        on_chart = sid in canon_ids or (ref and ref in canon_refs)
        obsolete = bool(line.get("hedge_fill_demoted")) or str(line.get("exchange_status") or "").upper() == "FILLED"
        if on_chart and not obsolete:
            kept.append(line)
            continue
        if sid in canon_ids:
            kept.append(line)
            continue
        tagged = dict(line)
        tagged["pre_start_archived_at"] = _utc()
        tagged["pre_start_archive_reason"] = "obsolete_pre_start_binding"
        archived.append(tagged)
        changed = True
    if not changed and kept == list(preview.get("action_lines") or []):
        return False
    preview["action_lines"] = kept
    preview["archived_action_lines"] = archived[-40:]
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    _trace_archive(sym, preview, archived_count=len(archived), active_count=len(kept))
    return True


def _trace_archive(symbol: str, preview: dict[str, Any], **detail: Any) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(
            stage="worker",
            event_type="pre_start_action_lines_archived",
            payload=detail,
            symbol=symbol,
            live_setup_id=str(preview.get("live_setup_id") or "") or None,
        )
    except Exception:
        pass


def collect_pre_start_chart_hedge_hlines(session: Any, *, symbol: str, preview: dict[str, Any] | None) -> list[dict[str, Any]]:
    from .hlm_live_transfer_v1 import collect_sim_hlines
    from .hlm_live_preview_sync_v1 import _active_hedge_setup_id

    sym = symbol.upper()
    setup = _active_hedge_setup_id(preview, symbol=sym)
    rows = collect_sim_hlines(session, sym, active_setup_id=setup)
    return [r for r in rows if chart_hline_in_preview_action_lines(str(r.get("hedge_action") or ""))]


def detect_pre_start_drawing_conflicts(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str,
) -> list[str]:
    """Actionable blockers for ambiguous pre-start chart topology (no auto-pick)."""
    reasons: list[str] = []
    sym = symbol.upper()
    chart_rows = collect_pre_start_chart_hedge_hlines(session, symbol=sym, preview=preview)
    by_action: dict[str, list[dict[str, Any]]] = {}
    for row in chart_rows:
        by_action.setdefault(str(row.get("hedge_action") or ""), []).append(row)
    for action, rows in by_action.items():
        if len(rows) <= 1:
            continue
        if action == "hedge_close_25":
            continue
        if action == "re_hedge_50" and any(bool(r.get("hlm_repeat_pair")) for r in rows):
            continue
        ids = sorted(str(r.get("sim_drawing_id") or "") for r in rows if r.get("sim_drawing_id"))
        reasons.append(f"REAL_DRAFT_CONFLICT:{action}:{'|'.join(ids)}")
    preview_ids = {
        str(ln.get("sim_drawing_id") or "")
        for ln in (preview.get("action_lines") or [])
        if str(ln.get("hedge_action") or "") == "hedge_open_50"
    }
    chart_open = by_action.get("hedge_open_50") or []
    if len(chart_open) > 1:
        ids = sorted(str(r.get("sim_drawing_id") or "") for r in chart_open if r.get("sim_drawing_id"))
        reasons.append(f"REAL_HEDGE_OPEN_MULTIPLE_DRAFT:{'|'.join(ids)}")
    for row in chart_open:
        sid = str(row.get("sim_drawing_id") or "")
        if sid and sid not in preview_ids:
            bound_elsewhere = any(
                str(ln.get("sim_drawing_id") or "") == sid for ln in (preview.get("action_lines") or [])
            )
            if not bound_elsewhere:
                reasons.append(f"REAL_ORPHAN_HEDGE_OPEN_ON_CHART:{sid}")
    return reasons


def f0f_repeat_pair_required(
    preview: dict[str, Any],
    session: Any,
    *,
    symbol: str,
    session_doc: dict[str, Any] | None = None,
) -> bool:
    """True when multiple chart-backed Partial TP lines lack an explicit repeat-pair marker."""
    sym = symbol.upper()
    lines = active_pre_start_action_lines(preview, session_doc=session_doc)
    if session is None:
        try:
            from .workspace_session import get_workspace

            session = get_workspace()
        except Exception:
            session = None
    chart_ids = {
        str(r.get("sim_drawing_id") or "")
        for r in collect_pre_start_chart_hedge_hlines(session, symbol=sym, preview=preview)
        if str(r.get("sim_drawing_id") or "")
    } if session is not None else set()
    close25: list[dict[str, Any]] = []
    for ln in lines:
        if str(ln.get("hedge_action") or "") != "hedge_close_25":
            continue
        sid = str(ln.get("sim_drawing_id") or "")
        if sid and sid not in chart_ids:
            continue
        close25.append(ln)
    return len(close25) > 1 and not any(bool(ln.get("hlm_repeat_pair")) for ln in close25[1:])


def active_pre_start_action_lines(
    preview: dict[str, Any],
    *,
    session_doc: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in preview.get("action_lines") or []:
        if not isinstance(raw, dict):
            continue
        line = clear_stale_pre_start_line_metadata(raw, session_doc=session_doc)
        if line.get("hedge_fill_demoted"):
            continue
        if str(line.get("exchange_status") or "").upper() == "FILLED":
            continue
        out.append(line)
    return out


def assess_pre_start_configuration_sync(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str,
) -> dict[str, Any]:
    sym = symbol.upper()
    sess = _session_doc(preview, symbol=sym)
    from .hlm_prepared_local_drawing_mutation_v1 import prepared_local_configured_price_authority_active

    if prepared_local_configured_price_authority_active(preview, session_doc=sess):
        prev_fp = preview_action_line_fingerprint(preview)
        reasons = list(detect_pre_start_drawing_conflicts(session, preview, symbol=sym))
        status = SYNC_SYNCED if not reasons else SYNC_STALE
        return {
            "status": status,
            "reasons": reasons,
            "checked_at": _utc(),
            "sim_fingerprint": prev_fp,
            "preview_fingerprint": prev_fp,
            "missing_sim_drawing_ids": [],
            "chart_only_sim_drawing_ids": [],
            "pre_start_real_sync": True,
            "prepared_local_configured_price_authority": True,
        }
    canon = build_action_lines_from_chart(session, symbol=sym, existing_preview=preview)
    archive_obsolete_pre_start_action_lines(preview, session_doc=sess, canonical_lines=canon)
    from .hlm_live_preview_sync_v1 import rebind_preview_action_lines_from_chart

    rebind_preview_action_lines_from_chart(session, preview, symbol=sym)
    canon = build_action_lines_from_chart(session, symbol=sym, existing_preview=preview)
    prev_fp = preview_action_line_fingerprint(preview)
    canon_fp = preview_action_line_fingerprint({"action_lines": canon, "symbol": sym})
    reasons: list[str] = []
    if prev_fp != canon_fp:
        reasons.append("real_pre_start_configuration_mismatch")
        prev_ids = {r["sim_drawing_id"] for r in prev_fp if r.get("sim_drawing_id")}
        canon_ids = {r["sim_drawing_id"] for r in canon_fp if r.get("sim_drawing_id")}
        missing = sorted(prev_ids - canon_ids)
        extra = sorted(canon_ids - prev_ids)
        if missing:
            reasons.append("preview_line_not_on_chart")
        if extra:
            reasons.append("chart_line_not_in_preview")
    reasons.extend(detect_pre_start_drawing_conflicts(session, preview, symbol=sym))
    status = SYNC_SYNCED if not reasons else SYNC_STALE
    return {
        "status": status,
        "reasons": reasons,
        "checked_at": _utc(),
        "sim_fingerprint": canon_fp,
        "preview_fingerprint": prev_fp,
        "missing_sim_drawing_ids": [],
        "chart_only_sim_drawing_ids": [],
        "pre_start_real_sync": True,
    }


def normalize_pre_start_preview_before_rebind(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str,
) -> bool:
    sym = symbol.upper()
    if not pre_start_configuration_active(preview, symbol=sym):
        return False
    sess = _session_doc(preview, symbol=sym)
    canon = build_action_lines_from_chart(session, symbol=sym, existing_preview=preview)
    changed = archive_obsolete_pre_start_action_lines(preview, session_doc=sess, canonical_lines=canon)
    conflicts = detect_pre_start_drawing_conflicts(session, preview, symbol=sym)
    preview["pre_start_validation_hints"] = conflicts
    return changed


def complete_pre_start_trade_lifecycle(
    preview: dict[str, Any] | None,
    session_doc: dict[str, Any] | None,
    *,
    symbol: str,
    session: Any | None = None,
) -> bool:
    """After both-flat REAL trade: bump generation and strip stale pre-start bindings."""
    if not preview:
        return False
    sym = str(symbol or preview.get("symbol") or "").upper()
    if session_doc and (session_doc.get("real_session_active") or session_doc.get("pending_entry_session_active")):
        return False
    raw_gen = preview.get("trade_generation")
    if raw_gen is None and session_doc:
        raw_gen = session_doc.get("trade_generation")
    gen = int(raw_gen or 0)
    preview["trade_generation"] = gen + 1
    changed = False
    cleaned: list[dict[str, Any]] = []
    for raw in list(preview.get("action_lines") or []):
        if not isinstance(raw, dict):
            continue
        line = clear_stale_pre_start_line_metadata(raw, session_doc=None)
        if line != raw:
            changed = True
        cleaned.append(line)
    preview["action_lines"] = cleaned
    if session is not None:
        canon = build_action_lines_from_chart(session, symbol=sym, existing_preview=preview)
        if archive_obsolete_pre_start_action_lines(preview, session_doc=None, canonical_lines=canon):
            changed = True
    if changed:
        preview["revision"] = int(preview.get("revision") or 0) + 1
        preview["exchange_writes"] = 0
        preview.setdefault("sync_state", {})
        preview["sync_state"] = {"status": SYNC_SYNCED, "reasons": [], "checked_at": _utc()}
        preview.pop("pre_start_validation_hints", None)
    return changed