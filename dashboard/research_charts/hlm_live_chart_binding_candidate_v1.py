"""Eligible preview / order_map row for automatic REAL chart binding (TG40-A)."""

from __future__ import annotations

from typing import Any

from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_PARTIAL_TP

_ARCHIVED_PARTIAL_TP_STATUS = frozenset({"FILLED", "SIM_FILLED", "CANCELLED", "REJECTED"})


def is_archived_partial_tp_order_map_row(row: dict[str, Any] | None) -> bool:
    """Filled / retired partial-TP order_map row — not a bind target for new exchange orders."""
    if not row or not isinstance(row, dict):
        return False
    action = str(row.get("hedge_action") or "")
    kind = str(row.get("chart_kind") or "")
    if action != "hedge_close_25" and kind != KIND_HEDGE_CLOSE_PARTIAL_TP:
        return False
    oid = str(row.get("order_id") or "").strip()
    if oid:
        return False
    ex = str(row.get("exchange_status") or row.get("execution_status") or "").upper()
    if ex in _ARCHIVED_PARTIAL_TP_STATUS:
        return True
    if str(row.get("prior_order_id") or "").strip():
        return True
    return False


def _preview_line_for_ref(preview: dict[str, Any] | None, ref: str) -> dict[str, Any] | None:
    for line in (preview or {}).get("action_lines") or []:
        if not isinstance(line, dict):
            continue
        if str(line.get("live_line_ref") or "") == ref:
            return dict(line)
    return None


def _partial_tp_lines(preview: dict[str, Any] | None) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    fallback_idx = 0
    for line in (preview or {}).get("action_lines") or []:
        if not isinstance(line, dict):
            continue
        if str(line.get("hedge_action") or "") != "hedge_close_25":
            continue
        ref = str(line.get("live_line_ref") or "").strip()
        if not ref:
            fallback_idx += 1
            ref = f"__unnamed_hedge_close_25_{fallback_idx}"
        out.append((ref, dict(line)))
    return out


def resolve_chart_binding_candidate(
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    *,
    bind_kind: str,
    leg: str | None = None,
    live_line_ref_hint: str | None = None,
) -> tuple[str | None, dict[str, Any] | None]:
    """
    bind_kind:
      - partial_tp — active hedge_close_25 chart line only (never archived partial-TP row).
      - native_exit — no hedge_close_25 / partial-TP row (native full TP/SL uses exit_legs + overlays).
    """
    kind = str(bind_kind or "").strip().lower()
    omap = dict((session_doc or {}).get("order_map") or {})
    hint = str(live_line_ref_hint or "").strip()

    if kind == "native_exit":
        return None, None

    if kind != "partial_tp":
        return None, None

    partial_lines = _partial_tp_lines(preview)

    if len(partial_lines) > 1:
        if not hint:
            return None, None

        matches = [
            line for ref, line in partial_lines
            if ref == hint
        ]

        if len(matches) != 1:
            return None, None

        line = matches[0]

        if line.get("hedge_fill_demoted") or line.get("hedge_cancel_demoted"):
            return None, None

        if is_archived_partial_tp_order_map_row(omap.get(hint)):
            return None, None

        return hint, line

    candidates: list[tuple[str, dict[str, Any]]] = []
    if hint:
        row = omap.get(hint)
        row_d = dict(row) if isinstance(row, dict) else {}
        line = _preview_line_for_ref(preview, hint)
        if line is None:
            hedge_close_lines = [
                dict(ln)
                for ln in (preview or {}).get("action_lines") or []
                if isinstance(ln, dict) and str(ln.get("hedge_action") or "") == "hedge_close_25"
            ]
            if len(hedge_close_lines) == 1:
                line = hedge_close_lines[0]
        if line and not is_archived_partial_tp_order_map_row(row_d):
            bound_line = dict(line)
            bound_line.setdefault("live_line_ref", hint)
            return hint, bound_line

    for ref, line in _partial_tp_lines(preview):
        row = omap.get(ref)
        row_d = dict(row) if isinstance(row, dict) else {}
        if is_archived_partial_tp_order_map_row(row_d):
            continue
        if line.get("hedge_fill_demoted") or line.get("hedge_cancel_demoted"):
            continue
        candidates.append((ref, line))

    if not candidates:
        return None, None

    active_bound: list[tuple[str, dict[str, Any]]] = []
    for ref, line in candidates:
        row = omap.get(ref)
        if isinstance(row, dict) and str(row.get("order_id") or "").strip():
            active_bound.append((ref, line))
    if active_bound:
        active_bound.sort(key=lambda x: x[0])
        ref, line = active_bound[0]
        return ref, line

    candidates.sort(key=lambda x: x[0])
    ref, line = candidates[-1]
    return ref, line