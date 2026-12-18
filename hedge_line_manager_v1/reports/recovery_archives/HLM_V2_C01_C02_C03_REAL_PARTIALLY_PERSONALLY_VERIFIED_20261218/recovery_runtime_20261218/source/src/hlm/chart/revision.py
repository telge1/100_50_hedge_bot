"""Preview revision and session scope guards."""

from __future__ import annotations

from typing import Any, Mapping

from .models import ChartSessionScope


def parse_preview_revision(preview: Mapping[str, Any] | None) -> int | None:
    if preview is None:
        return None
    raw = preview.get("revision")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def check_preview_revision(
    *,
    expected_revision: int | None,
    preview: Mapping[str, Any] | None,
) -> tuple[bool, str | None]:
    """Reject stale client revision when ``expected_revision`` is set."""
    if expected_revision is None:
        return True, None
    current = parse_preview_revision(preview)
    if current is None:
        return False, "preview_revision_missing"
    if current < expected_revision:
        return False, "preview_revision_stale"
    if current > expected_revision:
        return False, "preview_revision_ahead_of_client"
    return True, None


def collect_scope_alignment_blockers(
    *,
    scope: ChartSessionScope,
    preview: Mapping[str, Any] | None,
    session_doc: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    blockers: list[str] = []
    if preview is None:
        blockers.append("preview_missing")
        return tuple(blockers)
    prev_sym = str(preview.get("symbol") or "").strip().upper()
    if prev_sym and prev_sym != scope.normalized_symbol():
        blockers.append("preview_symbol_mismatch")
    prev_live = str(preview.get("live_setup_id") or "").strip()
    if prev_live and prev_live != scope.live_setup_id:
        blockers.append("preview_live_setup_mismatch")
    if session_doc is not None:
        sess_sym = str(session_doc.get("symbol") or "").strip().upper()
        if sess_sym and sess_sym != scope.normalized_symbol():
            blockers.append("session_symbol_mismatch")
        sess_live = str(session_doc.get("live_setup_id") or "").strip()
        if sess_live and sess_live != scope.live_setup_id:
            blockers.append("session_live_setup_mismatch")
        sess_tg = session_doc.get("trade_generation")
        if sess_tg is not None and str(sess_tg) != str(scope.trade_generation):
            blockers.append("session_trade_generation_mismatch")
    return tuple(blockers)