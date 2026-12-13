"""LIVE preview config update on drag end — no exchange, SIM ledger untouched."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_drawing_ref_v1 import resolve_preview_drag_target
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_REPLACING
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview, rebuild_order_preparation
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price
from .hlm_live_store_v1 import _utc, load_preview, save_preview

_REAL_PRESUBMIT_ACTIONS = frozenset({"re_hedge_50", "hedge_close_25"})


def _requires_presubmit_serialized_setup(preview: dict[str, Any], body: dict[str, Any]) -> bool:
    sym = str(preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "")
    if not sym or not sid:
        return False
    from .hlm_live_real_session_v1 import real_session_active

    if not real_session_active(sym, sid):
        return False
    ha = str(body.get("hedge_action") or "")
    return ha in _REAL_PRESUBMIT_ACTIONS


def _assert_presubmit_session_identity(
    sess_doc: dict[str, Any],
    preview: dict[str, Any],
    *,
    sym: str,
    sid: str,
) -> None:
    if str(sess_doc.get("symbol") or sym).upper() != sym.upper():
        raise HlmHedgeValidationError("symbol mismatch")
    if str(sess_doc.get("live_setup_id") or "") != sid:
        raise HlmHedgeValidationError("setup mismatch")
    gen = sess_doc.get("trade_generation")
    if gen is None:
        raise HlmHedgeValidationError("missing trade_generation")
    prev_gen = preview.get("trade_generation")
    if prev_gen is not None and int(prev_gen) != int(gen):
        raise HlmHedgeValidationError("stale trade_generation")


def _reassert_presubmit_eligibility(
    sess_doc: dict[str, Any],
    preview: dict[str, Any],
    *,
    hedge_action: str,
) -> None:
    from .hlm_live_preview_strategy_editable_v1 import assert_preview_strategy_editable_for_drag

    assert_preview_strategy_editable_for_drag(sess_doc, preview, hedge_action=hedge_action)


def preview_drag_update_price(
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
    *,
    preview_root,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = str(preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "")
    if _requires_presubmit_serialized_setup(preview, body):
        from .hlm_live_worker_queue_v1 import serialized_setup

        with serialized_setup(sym, sid, blocking=True):
            preview_locked = load_preview(sym, sid, root=preview_root)
            if not preview_locked:
                raise HlmHedgeValidationError("no live preview")
            return _preview_drag_update_price_unlocked(
                session,
                preview_locked,
                body,
                preview_root=preview_root,
                presubmit_serialized=True,
            )
    from .hlm_prepared_local_drawing_mutation_v1 import (
        prepared_local_price_persistence_eligible,
    )

    expected_rev = body.get("revision")
    if expected_rev is not None and int(expected_rev) != int(preview.get("revision") or 0):
        raise HlmHedgeValidationError("stale preview revision")
    drag_target = resolve_preview_drag_target(session, preview, body)
    kind = str(drag_target.get("kind") or "action_line")
    hedge_action = str(drag_target.get("hedge_action") or "")
    line_obj = drag_target.get("line") if kind != "initial_long_tp" else None
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

    sess_doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) or {}
    prepared_local, _pl_blockers = prepared_local_price_persistence_eligible(
        symbol=sym,
        live_setup_id=sid,
        preview=preview,
        line=line_obj if isinstance(line_obj, dict) else None,
        kind=kind,
        hedge_action=hedge_action,
        session_doc=sess_doc,
        workspace=session,
    )
    if prepared_local:
        from .hlm_live_worker_queue_v1 import serialized_setup

        with serialized_setup(sym, sid, blocking=True) as lock_acquired:
            if not lock_acquired:
                raise HlmHedgeValidationError("preview drag blocked: setup:serialization_busy")
            preview_locked = load_preview(sym, sid, root=preview_root)
            if not preview_locked:
                raise HlmHedgeValidationError("no live preview")
            return _preview_drag_update_price_unlocked(
                session,
                preview_locked,
                body,
                preview_root=preview_root,
                presubmit_serialized=False,
                prepared_local_persistence=True,
            )
    return _preview_drag_update_price_unlocked(
        session,
        preview,
        body,
        preview_root=preview_root,
        presubmit_serialized=False,
        prepared_local_persistence=False,
    )


def _preview_drag_update_price_unlocked(
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
    *,
    preview_root,
    presubmit_serialized: bool,
    prepared_local_persistence: bool = False,
) -> dict[str, Any]:
    sym = str(preview.get("symbol") or "").upper()
    req_sym = str(body.get("symbol") or sym).upper()
    if req_sym != sym:
        raise HlmHedgeValidationError("symbol mismatch")
    expected_rev = body.get("revision")
    if expected_rev is not None and int(expected_rev) != int(preview.get("revision") or 0):
        raise HlmHedgeValidationError("stale preview revision")

    target = resolve_preview_drag_target(session, preview, body)
    sim_id = str(target.get("sim_drawing_id") or "")
    kind = str(target.get("kind") or "action_line")
    hedge_action = str(target.get("hedge_action") or "")
    sid = str(preview.get("live_setup_id") or "")

    from .hlm_live_setup_reset_state_v1 import assert_preview_drag_reset_epoch

    assert_preview_drag_reset_epoch(body, symbol=sym, live_setup_id=sid)

    from .hlm_live_real_session_v1 import real_session_active

    real_active = bool(real_session_active(sym, sid))
    if presubmit_serialized:
        if hedge_action not in _REAL_PRESUBMIT_ACTIONS:
            raise HlmHedgeValidationError("preview_strategy_serialization_scope")
        from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

        sess_doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) or {}
        _assert_presubmit_session_identity(sess_doc, preview, sym=sym, sid=sid)
        _reassert_presubmit_eligibility(sess_doc, preview, hedge_action=hedge_action)

    raw = body.get("trigger_price") or body.get("price")
    if raw is None:
        raise HlmHedgeValidationError("trigger_price required")
    try:
        px_raw = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise HlmHedgeValidationError("invalid trigger_price") from exc
    if px_raw <= 0:
        raise HlmHedgeValidationError("trigger_price must be positive")

    px_ex = round_trade_price(sym, px_raw)
    direction = str(target.get("trigger_direction") or "down")

    if kind == "initial_long_tp":
        old_px = target.get("confirmed_price")
        line: dict[str, Any] | None = None
    else:
        line = target["line"]
        old_px = line.get("trigger_price_exchange") or line.get("trigger_price_raw")

    snap = exchange_snapshot_for_preview(preview, body)
    placeability: dict[str, Any] | None = None
    from .hlm_prepared_local_drawing_mutation_v1 import (
        assess_exchange_trigger_placeability,
        preview_drag_requires_exchange_trigger_guard,
    )

    requires_trigger_guard = preview_drag_requires_exchange_trigger_guard(
        workspace=session,
        preview=preview,
        body=body,
        target=target,
    )
    if not requires_trigger_guard and prepared_local_persistence:
        placeability = assess_exchange_trigger_placeability(
            trigger_price=px_ex,
            trigger_direction=direction,
            symbol=sym,
            preview=preview,
            body=body,
        )
        block = None
    else:
        prices = fetch_live_price_snapshot(sym)
        if snap.last_price is not None:
            prices.last_price = snap.last_price
        block = trigger_block_for_last_price(
            trigger_price=px_ex,
            trigger_direction=direction,
            trigger_by="LastPrice",
            prices=prices,
        )
    if block:
        return {
            "ok": False,
            **block,
            "symbol": sym,
            "live_line_ref": (line or {}).get("live_line_ref"),
            "sim_drawing_id": sim_id,
            "revert_price": old_px,
            "chart_rollback": True,
            "actual_exchange_writes": 0,
        }

    cr_plan: dict[str, Any]
    chart_sync: dict[str, Any] | None = None
    defer_chart_projection = bool(prepared_local_persistence and not real_active)

    if kind == "initial_long_tp":
        from .hlm_live_preview_sync_v1 import apply_initial_long_tp_drag_to_preview, sync_chart_hedge_hline_price

        old_dec = Decimal(str(old_px or "0"))
        updated_line = apply_initial_long_tp_drag_to_preview(preview, price_exchange=px_ex, price_raw=px_raw)
        cr_plan = {"ok": True, "skipped": True, "reason": "initial_long_tp_strategy_field"}
        if not defer_chart_projection:
            chart_sync = sync_chart_hedge_hline_price(session, drawing_id=sim_id, symbol=sym, price_exchange=px_ex)
        if real_session_active(sym, sid) and not preview.get("dynamic_exits_armed"):
            from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

            sess_doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) or {}
            if sess_doc.get("dynamic_exits_armed") or sess_doc.get("setup_completed"):
                cr_plan = {
                    "ok": False,
                    "blocked": True,
                    "reason": "initial_tp_ownership_retired",
                    "chart_rollback": True,
                    "revert_price": old_px,
                }
            elif sess_doc.get("real_session_active"):
                from .hlm_entry_amend_timing_v1 import entry_amend_timing_scope
                from .hlm_live_initial_long_tp_operator_amend_v1 import execute_initial_long_tp_operator_amend

                drag_id = str(body.get("drag_id") or body.get("overlay_id") or "") or None
                with entry_amend_timing_scope(drag_id=drag_id) as timing:
                    if body.get("client_dispatch_mono_ms") is not None:
                        timing.note_client_dispatch_mono_ms(float(body["client_dispatch_mono_ms"]))
                    timing.mark("backend_receive")
                    exit_out = execute_initial_long_tp_operator_amend(
                        symbol=sym,
                        live_setup_id=sid,
                        operator_price=px_ex,
                        preview=preview,
                        body=body,
                        timing=timing,
                        preview_root=preview_root,
                    )
                    exit_out["timing"] = timing.to_dict()
                cr_plan = {
                    "ok": bool(exit_out.get("ok")),
                    "reason": exit_out.get("reason"),
                    "initial_long_tp_operator": exit_out,
                    "actual_exchange_writes": int(exit_out.get("actual_exchange_writes") or 0),
                }
                if exit_out.get("skipped"):
                    cr_plan["skipped"] = True
                if not exit_out.get("ok"):
                    cr_plan["chart_rollback"] = True
                    cr_plan["revert_price"] = old_px
                elif not exit_out.get("skipped"):
                    apply_initial_long_tp_drag_to_preview(preview, price_exchange=px_ex, price_raw=px_raw)
        if cr_plan.get("chart_rollback"):
            return {
                "ok": False,
                "symbol": sym,
                "sim_drawing_id": sim_id,
                "revert_price": cr_plan.get("revert_price") or old_px,
                "chart_rollback": True,
                "reason": cr_plan.get("reason"),
                "cancel_replace_plan": cr_plan,
                "real_exit_drag": cr_plan.get("real_exit_drag"),
            }
    else:
        assert line is not None
        old_dec = Decimal(str(line.get("trigger_price_exchange") or line.get("trigger_price_raw") or "0"))
        line["trigger_price_raw"] = format(px_raw, "f")
        line["trigger_price_exchange"] = format(px_ex, "f")
        if real_session_active(sym, sid):
            line["exchange_status"] = EXECUTION_STATUS_REPLACING
        else:
            from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT

            line["exchange_status"] = EXECUTION_STATUS_DRAFT
        cr_plan = prepare_hedge_line_cancel_replace(
            preview=preview,
            line=line,
            old_trigger=old_dec,
            new_trigger=px_ex,
            snap=snap,
            existing_order=body.get("existing_order") if isinstance(body.get("existing_order"), dict) else None,
        )
        from .hlm_live_preview_sync_v1 import sync_chart_hedge_hline_price

        if not defer_chart_projection:
            chart_sync = sync_chart_hedge_hline_price(session, drawing_id=sim_id, symbol=sym, price_exchange=px_ex)
        updated_line = line

    preview["last_drag_at"] = _utc()
    preview["execution_locked"] = True
    preview["exchange_writes"] = 0
    preview["revision"] = int(preview.get("revision") or 0) + 1

    from .hlm_live_preview_sync_v1 import apply_sync_state, assess_preview_sync, rebuild_body_from_exchange_ref
    from .hlm_live_real_sync_isolation_v1 import assess_preview_sync_for_finalize
    from .hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session

    rb = dict(body or {})
    rb.update(rebuild_body_from_exchange_ref(preview))
    if prepared_local_persistence:
        rebuild_order_preparation(preview, body=rb, reuse_readiness=True)
        if session is not None:
            apply_sync_state(preview, assess_preview_sync_for_finalize(session, preview, symbol=sym))
        save_preview(
            preview,
            root=preview_root,
            expected_revision=int(preview.get("revision") or 1) - 1,
        )
        if defer_chart_projection:
            try:
                chart_sync = sync_chart_hedge_hline_price(
                    session, drawing_id=sim_id, symbol=sym, price_exchange=px_ex
                )
            except Exception as exc:
                chart_sync = {"ok": False, "error": str(exc)[:160], "projection_failed_after_persist": True}
    elif real_session_active(sym, sid):
        from .hlm_live_finalize_v1 import FINALIZE_FULL

        finalize_preview_from_session(session, preview, rb, FINALIZE_FULL, use_exchange_cache=False)
        save_preview(preview, root=preview_root)
    else:
        finalize_preview_from_session(session, preview, rb, FINALIZE_SYNC)
        apply_sync_state(preview, assess_preview_sync(session, preview, symbol=sym))
        save_preview(preview, root=preview_root)

    preview["last_drag_cr_plan"] = cr_plan
    preview["chart_line_unified"] = {
        "drawing_id": sim_id,
        "trigger_price_exchange": format(px_ex, "f"),
        "chart_sync": chart_sync,
        "sync_state": (preview.get("sync_state") or {}).get("status"),
        "hedge_action": str(target.get("hedge_action") or ""),
    }
    if presubmit_serialized:
        from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

        sess_doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) or {}
        _assert_presubmit_session_identity(sess_doc, preview, sym=sym, sid=sid)
        _reassert_presubmit_eligibility(sess_doc, preview, hedge_action=hedge_action)
    from .hlm_hedge_service_v1 import hlm_status
    from .hlm_live_service_v1 import validate_preview_doc

    validation = validate_preview_doc(preview, symbol=sym)
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview

    out = {
        "ok": True,
        "preview": preview,
        "validation": validation,
        "updated_line": updated_line,
        "cancel_replace_plan": cr_plan,
        "exchange_writes": 0,
        "actual_exchange_writes": 0,
        "chart_line_unified": preview["chart_line_unified"],
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=session),
        "sim_drawing_id": sim_id,
    }
    if prepared_local_persistence:
        out["prepared_local_price_persistence"] = True
        if placeability is not None:
            out["exchange_trigger_placeability"] = placeability
    if presubmit_serialized:
        out["authoritative_presubmit_preview_only"] = True
    try:
        ws_snap = session.snapshot()
        ws_snap["hlm"] = hlm_status(session, symbol=sym)
        out["workspace"] = ws_snap
    except Exception:
        pass
    return out