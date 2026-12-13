"""P11C — Idempotent deferred hedge-line activation after confirmed fills (REAL + mock)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_targets_v1 import initial_hedge_qty
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot, qty_step
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview, rebuild_order_preparation
from .hlm_live_order_state_matrix_v1 import BLOCKED, classify_line_state
from .hlm_live_qty_state_v1 import resolve_action_qty

LIVE_ENTRY_REF = "live-entry"
_SKIP_AUTO_ACTIONS = frozenset({"main_long_open", "emergency_exit", "combined_tp", "initial_long_tp"})


def _line_by_ref(preview: dict[str, Any], ref: str) -> dict[str, Any] | None:
    for row in preview.get("action_lines") or []:
        if str(row.get("live_line_ref") or "") == ref:
            return row
    return None


def _prep_by_ref(prepared: list[dict[str, Any]], ref: str) -> dict[str, Any] | None:
    for row in prepared or []:
        if str(row.get("live_line_ref") or "") == ref:
            return row
    return None


def should_auto_submit_line(
    *,
    line: dict[str, Any],
    matrix_row: dict[str, Any],
    prep: dict[str, Any] | None,
    order_map: dict[str, Any],
    disabled_refs: set[str],
    entry_cancelled: bool,
    snap: LiveExchangeSnapshot | None = None,
    preview: dict[str, Any] | None = None,
) -> bool:
    ref = str(line.get("live_line_ref") or "")
    action = str(line.get("hedge_action") or "")
    if not ref or action in _SKIP_AUTO_ACTIONS:
        return False
    try:
        from .hlm_hedge_execution_scope_v1 import hedge_deferred_line_action_allowed

        if not hedge_deferred_line_action_allowed(action):
            return False
    except Exception:
        pass
    if ref in disabled_refs:
        return False
    if ref in order_map:
        return False
    if entry_cancelled and ref == LIVE_ENTRY_REF:
        return False
    if not prep or not prep.get("ok"):
        return False
    if matrix_row.get("exchange_placeable") is False or prep.get("exchange_placeable") is False:
        return False
    state = str(matrix_row.get("state") or "")
    if state == BLOCKED:
        return False
    qty = matrix_row.get("qty_resolution") or prep.get("qty_resolution") or {}
    if isinstance(qty, dict) and qty.get("ok") is False:
        return False
    if action in ("hedge_open_50", "hedge_close_25"):
        try:
            from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed

            if hedge_execution_writes_allowed():
                return False
        except Exception:
            pass
    if action == "re_hedge_50" and snap is not None:
        half = initial_hedge_qty(snap.planned_q0, step=qty_step(snap.symbol))
        if snap.short_qty <= 0 and not snap.hedge_close_25_fill_confirmed:
            return False
        if snap.short_qty >= half:
            return False
        has_close_rest = any(
            str(l.get("hedge_action") or "") == "hedge_close_rest" for l in (preview or {}).get("action_lines") or []
        )
        if (
            has_close_rest
            and snap.hedge_close_25_fill_confirmed
            and Decimal("0") < snap.short_qty < half
        ):
            crest = resolve_action_qty(
                hedge_action="hedge_close_rest",
                trigger_direction="up",
                snap=snap,
            )
            if crest.ok:
                return False
    return state in ("DEFERRED", "PREPARED", "ELIGIBLE")


def plan_deferred_submissions(
    *,
    preview: dict[str, Any],
    rebuild_body: dict[str, Any] | None,
    order_map: dict[str, Any],
    disabled_refs: set[str] | None,
    entry_cancelled: bool = False,
) -> dict[str, Any]:
    """Reconcile preview prep matrix; return refs eligible for submit (no exchange I/O)."""
    disabled = set(disabled_refs or [])
    doc_disabled = preview.get("disabled_line_refs") or []
    disabled |= {str(x) for x in doc_disabled}
    rebuild_order_preparation(preview, body=rebuild_body or {})
    snap = exchange_snapshot_for_preview(preview, rebuild_body)
    prepared = list(preview.get("prepared_orders") or [])
    matrix = list(preview.get("order_state_matrix") or [])
    by_ref = {str(r.get("live_line_ref") or ""): r for r in matrix}
    pending: list[dict[str, Any]] = []
    for line in preview.get("action_lines") or []:
        ref = str(line.get("live_line_ref") or "")
        if not ref:
            continue
        prep = _prep_by_ref(prepared, ref)
        row = by_ref.get(ref) or classify_line_state(
            line=line,
            preview=preview,
            snap=snap,
            prepare_result=prep or {"ok": False},
        )
        if should_auto_submit_line(
            line=line,
            matrix_row=row,
            prep=prep,
            order_map=order_map,
            disabled_refs=disabled,
            entry_cancelled=entry_cancelled,
            snap=snap,
            preview=preview,
        ):
            pending.append({"live_line_ref": ref, "hedge_action": line.get("hedge_action"), "prepare": prep, "state": row.get("state")})
    return {
        "ok": True,
        "pending": pending,
        "pending_count": len(pending),
        "preview_revision": preview.get("revision"),
    }


def run_deferred_submissions_mock(
    *,
    preview: dict[str, Any],
    book: Any,
    rebuild_body: dict[str, Any] | None,
    order_map: dict[str, Any],
    disabled_refs: set[str] | None,
    entry_cancelled: bool,
) -> dict[str, Any]:
    """Mock book submit — no Bybit writes (actual_exchange_writes stays 0)."""

    def submit_fn(ref: str, _body: dict[str, Any]) -> dict[str, Any]:
        prep = _prep_by_ref(list(preview.get("prepared_orders") or []), ref)
        line = _line_by_ref(preview, ref)
        if not prep or not line:
            return {"ok": False, "error": "missing_prepare", "actual_exchange_writes": 0}
        row = book.place_prepared(prep, hedge_action=str(line.get("hedge_action") or ""))
        return {**row, "actual_exchange_writes": 0}

    return run_deferred_submissions(
        preview=preview,
        rebuild_body=rebuild_body,
        order_map=order_map,
        disabled_refs=disabled_refs,
        entry_cancelled=entry_cancelled,
        submit_fn=submit_fn,
    )


def run_deferred_submissions(
    *,
    preview: dict[str, Any],
    rebuild_body: dict[str, Any] | None,
    order_map: dict[str, Any],
    disabled_refs: set[str] | None,
    entry_cancelled: bool,
    submit_fn: Callable[[str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Execute submit_fn(live_line_ref, body) for each newly eligible line."""
    plan = plan_deferred_submissions(
        preview=preview,
        rebuild_body=rebuild_body,
        order_map=order_map,
        disabled_refs=disabled_refs,
        entry_cancelled=entry_cancelled,
    )
    placed: list[dict[str, Any]] = []
    writes = 0
    for item in plan.get("pending") or []:
        ref = str(item.get("live_line_ref") or "")
        if not ref or ref in order_map:
            continue
        out = submit_fn(ref, rebuild_body or {})
        writes += int(out.get("actual_exchange_writes") or 0)
        placed.append({"live_line_ref": ref, "result": out})
        if out.get("ok") or out.get("confirm") or (out.get("confirm") or {}).get("order_id"):
            oid = (out.get("confirm") or {}).get("order_id") or out.get("order_id")
            link = out.get("order_link_id")
            if oid or link:
                order_map[ref] = {"order_id": str(oid or ""), "order_link_id": str(link or "")}
    return {
        **plan,
        "placed": placed,
        "actual_exchange_writes": writes,
    }