"""Persist resolved partial TP order id into order_map (same contract as hedge bind)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_PARTIAL_TP


def fetch_open_order_rows(executor: Any | None, *, symbol: str) -> list[dict[str, Any]]:
    if executor is None:
        return []
    try:
        rec = executor.reconcile_positions(symbol=symbol)
    except Exception:
        rec = None
    try:
        om = executor._om_or_load()
        return list(om.fetch_open_orders(symbol.upper(), category="linear") or [])
    except Exception:
        return []


_PARTIAL_TP_BIND_POLL_TIMEOUT_S = 1.5
_PARTIAL_TP_BIND_POLL_INTERVAL_S = 0.12

_PARTIAL_TP_LC_PERSIST_KEYS = (
    "tp_order_id",
    "tp_order_link_id",
    "tp_state",
    "tp_ack",
    "first_tp_done",
    "tp_submitted_qty",
    "blockers",
)


def _expected_partial_tp_exchange_leg(
    *,
    preview: dict[str, Any] | None,
    session_doc: dict[str, Any] | None,
    expected_side: str | None = None,
    expected_position_idx: int | None = None,
    submit_prep: dict[str, Any] | None = None,
) -> tuple[str, int]:
    if expected_side is not None and expected_position_idx is not None:
        return str(expected_side), int(expected_position_idx)
    prep_body = submit_prep.get("body") if isinstance((submit_prep or {}).get("body"), dict) else {}
    if isinstance(submit_prep, dict) and prep_body.get("positionIdx") is not None:
        return str(prep_body.get("side") or "Buy"), int(prep_body["positionIdx"])
    leg = str((submit_prep or {}).get("leg") or "")
    if leg == "long_partial_tp":
        return "Sell", 1
    if leg == "short_partial_tp":
        return "Buy", 2
    from .hlm_direction_config_v1 import primary_side_from_preview

    merged: dict[str, Any] = {}
    if session_doc:
        merged.update(session_doc)
    if preview:
        merged.update(preview)
    if primary_side_from_preview(merged) == "short":
        return "Sell", 1
    return "Buy", 2


def _persist_authoritative_partial_tp_binding(
    session_doc: dict[str, Any],
    *,
    live_line_ref: str,
    primary_tp: bool = True,
) -> dict[str, Any]:
    """Durable order_map + partial-TP lifecycle fields after confirmed bind (read-modify-write)."""
    sym = str(session_doc.get("symbol") or "").upper()
    sid = str(session_doc.get("live_setup_id") or "")
    ref = str(live_line_ref or "").strip()
    if not sym or not sid or not ref:
        return {"ok": False, "persisted": False, "reason": "missing_session_identity"}
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    row = omap.get(ref)
    if not isinstance(row, dict):
        return {"ok": False, "persisted": False, "reason": "missing_order_map_row"}
    oid = str(row.get("order_id") or "").strip()
    if not oid:
        return {"ok": False, "persisted": False, "reason": "missing_confirmed_order_id"}
    lc_src = session_doc.get("hedge_lifecycle_p1hfg")
    lc_src = lc_src if isinstance(lc_src, dict) else {}
    lc_patch = {k: lc_src[k] for k in _PARTIAL_TP_LC_PERSIST_KEYS if k in lc_src}
    row_snapshot = dict(row)

    def mutator(doc: dict[str, Any]) -> None:
        from .hlm_live_real_store_v1 import merge_session_doc_patch

        merge_session_doc_patch(doc, {"order_map": {ref: row_snapshot}})
        if primary_tp and lc_patch:
            existing_lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
            existing_lc.update(lc_patch)
            doc["hedge_lifecycle_p1hfg"] = existing_lc

    try:
        from .hlm_live_real_store_v1 import HlmSessionRevisionStaleError, mutate_real_session

        mutate_real_session(sym, sid, mutator)
    except HlmSessionRevisionStaleError as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "session_revision_stale",
            "error": str(exc),
            "live_line_ref": ref,
            "order_id": oid,
        }
    except Exception as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "persist_failed",
            "error": type(exc).__name__,
            "live_line_ref": ref,
            "order_id": oid,
        }
    return {"ok": True, "persisted": True, "live_line_ref": ref, "order_id": oid}


def _apply_partial_tp_bind(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    line: dict[str, Any],
    resolved: dict[str, Any],
    workspace: Any | None = None,
    primary_tp: bool = True,
) -> dict[str, Any]:
    from .hlm_live_chart_binding_candidate_v1 import resolve_chart_binding_candidate
    from .hlm_live_partial_tp_order_resolve_v1 import partial_tp_resolve_rejected_order_ids

    oid = str(resolved.get("order_id") or "").strip()
    if oid and oid in partial_tp_resolve_rejected_order_ids(session_doc):
        return {
            **resolved,
            "bound": False,
            "reason": "order_id_not_partial_tp",
        }

    cand_ref, cand_line = resolve_chart_binding_candidate(
        session_doc,
        preview,
        bind_kind="partial_tp",
        live_line_ref_hint=live_line_ref,
    )
    if not cand_ref or not cand_line:
        return {
            **resolved,
            "bound": False,
            "reason": "no_eligible_partial_tp_chart_candidate",
        }
    live_line_ref = cand_ref
    caller_line = line
    drawing_id = str(caller_line.get("sim_drawing_id") or "")
    if drawing_id and drawing_id == str(cand_line.get("sim_drawing_id") or ""):
        line = caller_line
        line.setdefault("live_line_ref", live_line_ref)
    else:
        line = cand_line
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    omap = dict(session_doc.get("order_map") or {})
    omap[live_line_ref] = {
        "order_id": oid,
        "order_link_id": resolved.get("order_link_id"),
        "confirmed_trigger_price": resolved.get("trigger_price"),
        "hedge_action": str(line.get("hedge_action") or "hedge_close_25"),
        "drawing_id": str(line.get("sim_drawing_id") or ""),
        "generation": gen,
        "chart_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
        "partial_tp_qty": resolved.get("qty"),
        "partial_tp_primary": primary_tp,
        "trade_generation": session_doc.get("trade_generation"),
        "live_setup_id": session_doc.get("live_setup_id"),
    }
    session_doc["order_map"] = omap
    if primary_tp:
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc["tp_order_id"] = oid
        if resolved.get("order_link_id"):
            lc["tp_order_link_id"] = resolved["order_link_id"]
        from .hlm_hedge_lifecycle_v1 import TP_ACTIVE

        lc["tp_state"] = TP_ACTIVE
        lc["tp_ack"] = True
        if not lc.get("first_tp_done"):
            lc["first_tp_done"] = True
        lc.pop("partial_tp_order_unresolved", None)
        blockers = [str(x) for x in (lc.get("blockers") or []) if str(x) != "partial_tp_order_not_found"]
        lc["blockers"] = blockers
        session_doc["hedge_lifecycle_p1hfg"] = lc
    drawing_sync: dict[str, Any] = {"ok": False, "skipped": "no_preview_line"}
    dup_purge: dict[str, Any] = {"ok": False, "skipped": "no_workspace"}
    demote: dict[str, Any] = {"ok": False, "skipped": "not_called"}
    if preview and line:
        from .hlm_live_real_chart_order_adapter_v1 import (
            demote_filled_hedge_open_chart_binding,
            remove_duplicate_draft_hedge_drawings,
            sync_automatic_real_chart_binding,
        )

        drawing_sync = sync_automatic_real_chart_binding(
            preview=preview,
            line=line,
            resolved=resolved,
            workspace=workspace,
            hlm_exit_kind=KIND_HEDGE_CLOSE_PARTIAL_TP,
        )
        sim_id = str(line.get("sim_drawing_id") or "")
        sym = str(session_doc.get("symbol") or line.get("symbol") or preview.get("symbol") or "").upper()
        ws_dup = workspace
        if ws_dup is None:
            from .hlm_live_real_chart_order_adapter_v1 import resolve_chart_workspace

            ws_dup = resolve_chart_workspace()
        assigned_tp_refs = {
            str(row.get("live_line_ref"))
            for row in (preview.get("action_lines") or [])
            if isinstance(row, dict)
            and row.get("hedge_action") == "hedge_close_25"
            and row.get("live_line_ref")
            and not row.get("hedge_fill_demoted")
            and not row.get("hedge_cancel_demoted")
        }

        if primary_tp and len(assigned_tp_refs) <= 1:
            dup_purge = remove_duplicate_draft_hedge_drawings(
                ws_dup,
                symbol=sym,
                bound_drawing_id=sim_id,
                hedge_action=str(line.get("hedge_action") or "hedge_close_25"),
            )
        else:
            dup_purge = {
                "ok": True,
                "skipped": "independent_partial_tp_lines",
            }
        demote = demote_filled_hedge_open_chart_binding(
            session_doc=session_doc,
            preview=preview,
            workspace=workspace,
        )
        preview["revision"] = int(preview.get("revision") or 0) + 1
        try:
            from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

            sid = str(session_doc.get("live_setup_id") or preview.get("live_setup_id") or "")
            if sym and sid:
                save_preview(preview, root=resolve_live_preview_dir())
        except Exception:
            pass
    persist_out = _persist_authoritative_partial_tp_binding(
        session_doc,
        live_line_ref=live_line_ref,
        primary_tp=primary_tp,
    )
    return {
        **resolved,
        "bound": True,
        "live_line_ref": live_line_ref,
        "drawing_sync": drawing_sync,
        "duplicate_draft_purge": dup_purge,
        "hedge_open_demote": demote,
        "authoritative_binding_persist": persist_out,
    }


def _resolve_partial_tp_with_optional_poll(
    *,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None,
    expected_qty: Decimal,
    expected_trigger: Decimal,
    expected_side: str,
    expected_position_idx: int,
    poll_for_delayed_row: bool,
    session_doc: dict[str, Any] | None = None,
    live_line_ref: str | None = None,
) -> dict[str, Any]:
    from .hlm_live_partial_tp_order_resolve_v1 import resolve_new_partial_tp_order

    sym = symbol.upper()
    if open_orders_before is None:
        before = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    else:
        before = list(open_orders_before)

    def _attempt() -> dict[str, Any]:
        after = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
        return resolve_new_partial_tp_order(
            symbol=sym,
            open_orders_before=before,
            open_orders_after=after,
            expected_qty=expected_qty,
            expected_trigger=expected_trigger,
            expected_side=expected_side,
            expected_position_idx=expected_position_idx,
            session_doc=session_doc,
            live_line_ref=live_line_ref,
        )

    resolved = _attempt()
    if resolved.get("ok") or resolved.get("reason") == "partial_tp_order_ambiguous" or not poll_for_delayed_row:
        return resolved

    deadline = time.perf_counter() + _PARTIAL_TP_BIND_POLL_TIMEOUT_S
    while time.perf_counter() < deadline:
        time.sleep(_PARTIAL_TP_BIND_POLL_INTERVAL_S)
        resolved = _attempt()
        if resolved.get("ok") or resolved.get("reason") == "partial_tp_order_ambiguous":
            return resolved
    return resolved


def bind_partial_tp_after_create(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    line: dict[str, Any],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None = None,
    workspace: Any | None = None,
    expected_side: str | None = None,
    expected_position_idx: int | None = None,
    submit_prep: dict[str, Any] | None = None,
    primary_tp: bool = True,
) -> dict[str, Any]:
    exp_side, exp_idx = _expected_partial_tp_exchange_leg(
        preview=preview,
        session_doc=session_doc,
        expected_side=expected_side,
        expected_position_idx=expected_position_idx,
        submit_prep=submit_prep,
    )
    resolved = _resolve_partial_tp_with_optional_poll(
        executor=executor,
        symbol=symbol,
        open_orders_before=open_orders_before,
        expected_qty=expected_qty,
        expected_trigger=expected_trigger,
        expected_side=exp_side,
        expected_position_idx=exp_idx,
        poll_for_delayed_row=True,
        session_doc=session_doc,
        live_line_ref=live_line_ref,
    )
    if not resolved.get("ok") and not primary_tp:
        return {**resolved, "bound": False}

    if not resolved.get("ok"):
        from .hlm_live_partial_tp_order_resolve_v1 import resolve_partial_tp_singleton_relaxed

        after = fetch_open_order_rows(executor, symbol=symbol.upper()) if executor is not None else []
        relaxed = resolve_partial_tp_singleton_relaxed(
            symbol=symbol,
            open_orders_after=after,
            expected_qty=expected_qty,
            expected_side=exp_side,
            expected_position_idx=exp_idx,
            session_doc=session_doc,
            live_line_ref=live_line_ref,
        )
        if relaxed.get("ok"):
            resolved = relaxed
        else:
            lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
            reason = str(resolved.get("reason") or "partial_tp_order_unresolved")
            if reason not in (lc.get("blockers") or []):
                lc.setdefault("blockers", []).append(reason)
            session_doc["hedge_lifecycle_p1hfg"] = lc
            return {**resolved, "bound": False}

    ws = workspace
    if ws is None:
        try:
            from .hlm_live_real_chart_order_adapter_v1 import resolve_chart_workspace

            ws = resolve_chart_workspace()
        except Exception:
            ws = None
    return _apply_partial_tp_bind(
        session_doc=session_doc,
        preview=preview,
        live_line_ref=live_line_ref,
        line=line,
        resolved=resolved,
        workspace=ws,
        primary_tp=primary_tp,
    )


def reconcile_partial_tp_chart_bind_if_needed(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    close_line: dict[str, Any] | None,
    executor: Any | None,
    symbol: str,
    expected_qty: Decimal | None = None,
    expected_trigger: Decimal | None = None,
) -> dict[str, Any] | None:
    """Retry bind when TP was acked on exchange but chart order_map is still empty (no trading-stop resubmit)."""
    from .hlm_central_state_snapshot_v1 import partial_tp_order_bound

    if partial_tp_order_bound(session_doc, preview=preview):
        return None
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    if not lc.get("tp_ack") and str(lc.get("tp_state") or "") not in ("TP_ACTIVE", "TP_SUBMITTING"):
        return None
    if not close_line or executor is None:
        return None
    from .hlm_live_chart_binding_candidate_v1 import resolve_chart_binding_candidate

    cand_ref, cand_line = resolve_chart_binding_candidate(
        session_doc,
        preview,
        bind_kind="partial_tp",
        live_line_ref_hint=str(close_line.get("live_line_ref") or "") if close_line else None,
    )
    if not cand_ref or not cand_line:
        return None
    close_line = cand_line
    ref = cand_ref
    qty = expected_qty
    if qty is None:
        try:
            qty = Decimal(str(lc.get("tp_submitted_qty") or "0"))
        except Exception:
            qty = Decimal("0")
    trig = expected_trigger
    if trig is None:
        try:
            trig = Decimal(str(close_line.get("trigger_price_exchange") or "0"))
        except Exception:
            trig = Decimal("0")
    if qty <= 0 or trig <= 0:
        return None
    return bind_partial_tp_after_create(
        session_doc=session_doc,
        preview=preview,
        live_line_ref=ref,
        line=close_line,
        expected_qty=qty,
        expected_trigger=trig,
        executor=executor,
        symbol=symbol,
        open_orders_before=[],
    )


def _row_trigger_price(symbol: str, row: dict[str, Any]) -> str | None:
    from .hlm_instrument_precision_v1 import round_trade_price

    raw = row.get("triggerPrice") or row.get("trigger_price")
    if raw in (None, ""):
        return None
    try:
        return format(round_trade_price(symbol.upper(), Decimal(str(raw))), "f")
    except Exception:
        return None


def sync_bound_partial_tp_trigger_from_exchange(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    line: dict[str, Any] | None,
    executor: Any | None,
    symbol: str,
) -> dict[str, Any]:
    """Refresh chart/session trigger from open-order row (e.g. external Bybit amend on bound partial TP)."""
    sym = symbol.upper()
    ref = str(live_line_ref or "")
    omap = dict(session_doc.get("order_map") or {})
    mapped = dict(omap.get(ref) or {})
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    partial_refs = {
        str(row.get("live_line_ref"))
        for row in (preview or {}).get("action_lines") or []
        if isinstance(row, dict)
        and row.get("hedge_action") == "hedge_close_25"
        and row.get("live_line_ref")
    }

    owned_sibling = any(
        str(other_ref) != ref
        and isinstance(other_row, dict)
        and other_row.get("hedge_action") == "hedge_close_25"
        and other_row.get("order_id")
        for other_ref, other_row in omap.items()
    )

    oid = str(mapped.get("order_id") or "").strip()

    if not oid and len(partial_refs) <= 1 and not owned_sibling:
        oid = str(lc.get("tp_order_id") or "").strip()
    if not oid or executor is None:
        return {"ok": False, "skipped": "no_bound_partial_tp"}
    for row in fetch_open_order_rows(executor, symbol=sym):
        if str(row.get("orderId") or row.get("order_id") or "") != oid:
            continue
        px = _row_trigger_price(sym, row)
        if not px:
            return {"ok": False, "skipped": "no_trigger_on_row", "order_id": oid}
        if str(mapped.get("confirmed_trigger_price") or "") == px and line and str(
            line.get("exchange_trigger_price") or line.get("trigger_price_exchange") or ""
        ) == px:
            return {"ok": True, "skipped": "unchanged", "order_id": oid, "trigger_price_exchange": px}
        mapped["confirmed_trigger_price"] = px
        omap[ref] = mapped
        session_doc["order_map"] = omap
        if line is not None:
            line["exchange_trigger_price"] = px
            line["trigger_price_exchange"] = px
            line["trigger_price_raw"] = px
            line["exchange_order_id"] = oid
            line["exchange_status"] = EXECUTION_STATUS_ACTIVE
        if preview is not None:
            preview["revision"] = int(preview.get("revision") or 0) + 1
            try:
                from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

                save_preview(preview, root=resolve_live_preview_dir())
            except Exception:
                pass
        return {"ok": True, "order_id": oid, "trigger_price_exchange": px, "source": "open_orders"}
    return {"ok": False, "skipped": "order_not_in_open_book", "order_id": oid}