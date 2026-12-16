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

EXCHANGE_FOLLOWUP_LIGHT_REFRESH = "light_refresh"
EXCHANGE_FOLLOWUP_CANONICAL_FULL = "canonical_full"

_TRANSIENT_EXCHANGE_BLOCKERS = frozenset({"PREVIEW_EXCHANGE_SYNC_RUNNING"})
_DISARMED_GEOMETRY_BLOCKER_EXCLUSIONS = frozenset(
    {
        "REAL_EXECUTION_NOT_ARMED",
        "LIVE_NOT_ARMED",
        "PREVIEW_NOT_LIVE_ARMED",
    }
)


def effective_disarmed_for_preview_geometry(
    *,
    sym: str,
    sid: str,
    preview: dict[str, Any],
) -> bool:
    """Prepared-local DISARMED: no REAL/pending session and no armed REAL execution path."""
    from .hlm_live_p6_real_gate_v1 import real_execution_armed
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_session_v1 import real_session_active
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

    sym_u = sym.upper()
    live_sid = str(preview.get("live_setup_id") or sid or "").strip()
    if not live_sid or live_sid != str(sid).strip():
        return False
    if str(preview.get("symbol") or "").upper() not in ("", sym_u):
        if str(preview.get("symbol") or "").upper() != sym_u:
            return False
    if not str(preview.get("preview_id") or "").strip():
        return False
    if real_session_active(sym_u, live_sid):
        return False
    exec_doc = load_real_session(sym_u, live_sid, root=resolve_real_exec_dir()) or {}
    if pending_entry_session_active(exec_doc):
        return False
    if bool(exec_doc.get("real_session_active")):
        return False
    if real_execution_armed() and bool(preview.get("live_armed")):
        return False
    return True


def assess_drag_exchange_followup(
    *,
    preview: dict[str, Any],
    session: Any,
    sym: str,
    sid: str,
    finalize_mode: str,
    target_kind: str,
    presubmit_serialized: bool,
) -> str:
    """Fail-closed: only explicit light_refresh authorizes client geometry-only follow-up."""
    from hlm.preview import SYNC_SYNCED

    from .hlm_live_finalize_v1 import FINALIZE_SYNC
    from .hlm_live_preview_sync_v1 import assess_preview_sync
    from .hlm_live_real_start_state_v1 import assess_pre_start_configuration_sync, pre_start_configuration_active
    from .hlm_live_service_v1 import validate_preview_doc
    from .hlm_live_sync_coordinator_v1 import exchange_sync_status

    sym_u = sym.upper()
    if not effective_disarmed_for_preview_geometry(sym=sym_u, sid=sid, preview=preview):
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL
    if presubmit_serialized:
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL
    if finalize_mode != FINALIZE_SYNC:
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL
    if target_kind != "action_line":
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    sync_st = str((preview.get("sync_state") or {}).get("status") or "")
    if sync_st != SYNC_SYNCED:
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    assess = assess_preview_sync(session, preview, symbol=sym_u)
    if assess.get("status") != SYNC_SYNCED:
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    if pre_start_configuration_active(preview, symbol=sym_u):
        pre = assess_pre_start_configuration_sync(session, preview, symbol=sym_u)
        if pre.get("status") != SYNC_SYNCED:
            return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    slot = exchange_sync_status(sym_u)
    if slot.get("status") == "error":
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    validation = validate_preview_doc(preview, symbol=sym_u)
    if not validation.get("entry_valid"):
        return EXCHANGE_FOLLOWUP_CANONICAL_FULL
    for key in ("entry_reasons", "display_reasons"):
        reasons = validation.get(key) or []
        for r in reasons:
            rs = str(r)
            if "real_trade_qty_missing" in rs or "invalid_planned_long_qty" in rs:
                return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    disarmed_geom = effective_disarmed_for_preview_geometry(sym=sym_u, sid=sid, preview=preview)

    for blk_key in ("exchange_blockers", "policy_blockers", "real_arm_blockers", "safety_blockers"):
        blockers = [str(b) for b in (validation.get(blk_key) or preview.get(blk_key) or [])]
        persistent = [b for b in blockers if b and b not in _TRANSIENT_EXCHANGE_BLOCKERS]
        if disarmed_geom:
            persistent = [b for b in persistent if b not in _DISARMED_GEOMETRY_BLOCKER_EXCLUSIONS]
        if persistent:
            return EXCHANGE_FOLLOWUP_CANONICAL_FULL

    return EXCHANGE_FOLLOWUP_LIGHT_REFRESH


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


def _disarmed_idempotent_drag_noop_response(
    *,
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
    sym: str,
    sid: str,
    sim_id: str,
    line: dict[str, Any],
    target: dict[str, Any],
    finalize_mode: str,
) -> dict[str, Any]:
    import copy

    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview
    from .hlm_live_finalize_v1 import FINALIZE_SYNC
    from .hlm_live_service_v1 import validate_preview_doc
    from .hlm_hedge_service_v1 import hlm_status

    kind = str(target.get("kind") or "action_line")
    assess_preview = copy.deepcopy(preview)
    validation = validate_preview_doc(assess_preview, symbol=sym)
    finalize_mode_used = finalize_mode or FINALIZE_SYNC
    out: dict[str, Any] = {
        "ok": True,
        "idempotent": True,
        "idempotent_reason": "disarmed_unchanged_authoritative_price",
        "preview": preview,
        "validation": validation,
        "updated_line": line,
        "cancel_replace_plan": {"ok": True, "skipped": True, "reason": "idempotent_noop"},
        "exchange_writes": 0,
        "actual_exchange_writes": 0,
        "sim_drawing_id": sim_id,
        "finalize_mode": finalize_mode_used,
        "exchange_followup": assess_drag_exchange_followup(
            preview=assess_preview,
            session=session,
            sym=sym,
            sid=sid,
            finalize_mode=finalize_mode_used,
            target_kind=kind,
            presubmit_serialized=False,
        ),
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=session),
    }
    from .hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    attach_trading_box_v2_payload(out, preview=preview)
    try:
        ws_snap = session.snapshot()
        ws_snap["hlm"] = hlm_status(session, symbol=sym)
        out["workspace"] = ws_snap
    except Exception:
        pass
    return out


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
    return _preview_drag_update_price_unlocked(
        session,
        preview,
        body,
        preview_root=preview_root,
        presubmit_serialized=False,
    )


def _preview_drag_update_price_unlocked(
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
    *,
    preview_root,
    presubmit_serialized: bool,
) -> dict[str, Any]:
    v2_drag: dict[str, Any] | None = None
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

    from .hlm_live_real_session_v1 import real_session_active

    real_active = bool(real_session_active(sym, sid))
    from .hlm_live_setup_reset_state_v1 import (
        assert_preview_drag_reset_epoch,
        prepared_local_reset_epoch_guard_active,
    )

    if prepared_local_reset_epoch_guard_active(sym, sid):
        assert_preview_drag_reset_epoch(body, symbol=sym, live_setup_id=sid)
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

    if kind != "initial_long_tp" and line is not None:
        auth_old = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
        if auth_old is not None:
            from .hlm_live_chart_preview_stale_geometry_guard_v1 import (
                assess_stale_chart_drag_commit,
                workspace_drawing_exchange_price,
            )

            drag_start_raw = body.get("chart_drag_start_price")
            drag_start = None
            if drag_start_raw not in (None, ""):
                try:
                    drag_start = Decimal(str(drag_start_raw))
                except (InvalidOperation, ValueError):
                    drag_start = None
            draw_px = workspace_drawing_exchange_price(session, drawing_id=sim_id, symbol=sym)
            block = assess_stale_chart_drag_commit(
                symbol=sym,
                authoritative_preview_exchange=Decimal(str(auth_old)),
                request_exchange=px_ex,
                workspace_drawing_exchange=draw_px,
                chart_drag_start_exchange=drag_start,
            )
            if block:
                from .hlm_live_chart_sync_obs_v1 import obs_stale_chart_drag_blocked

                obs_stale_chart_drag_blocked(
                    symbol=sym,
                    hedge_action=hedge_action,
                    sim_drawing_id=sim_id,
                    live_line_ref=str(line.get("live_line_ref") or ""),
                    preview_revision=int(preview.get("revision") or 0),
                    **block,
                )
                return {
                    "ok": False,
                    "symbol": sym,
                    "sim_drawing_id": sim_id,
                    "chart_rollback": True,
                    "preview_revision": int(preview.get("revision") or 0),
                    **block,
                }

    snap = exchange_snapshot_for_preview(preview, body)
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

    if (
        kind != "initial_long_tp"
        and line is not None
        and not presubmit_serialized
        and not real_active
        and effective_disarmed_for_preview_geometry(sym=sym, sid=sid, preview=preview)
    ):
        auth_tick = round_trade_price(sym, Decimal(str(old_px or "0")))
        if px_ex == auth_tick:
            from .hlm_live_finalize_v1 import FINALIZE_SYNC as _FINALIZE_SYNC

            return _disarmed_idempotent_drag_noop_response(
                session=session,
                preview=preview,
                body=body,
                sym=sym,
                sid=sid,
                sim_id=sim_id,
                line=line,
                target=target,
                finalize_mode=_FINALIZE_SYNC,
            )

    cr_plan: dict[str, Any]

    if kind == "initial_long_tp":
        from .hlm_live_preview_sync_v1 import apply_initial_long_tp_drag_to_preview, sync_chart_hedge_hline_price

        old_dec = Decimal(str(old_px or "0"))
        updated_line = apply_initial_long_tp_drag_to_preview(preview, price_exchange=px_ex, price_raw=px_raw)
        cr_plan = {"ok": True, "skipped": True, "reason": "initial_long_tp_strategy_field"}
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
        from .hlm_v2_chart_line_dashboard_integration_v1 import (
            legacy_preview_line_writes_suppressed,
            try_v2_operator_action_line_drag,
        )

        v2_drag = try_v2_operator_action_line_drag(
            preview=preview,
            line=line,
            body=body,
            sym=sym,
            real_active=real_active,
            presubmit_serialized=presubmit_serialized,
        )
        if v2_drag is not None:
            if not v2_drag.get("ok"):
                return {
                    "ok": False,
                    "symbol": sym,
                    "error": "v2_chart_line_drag_blocked",
                    "blockers": v2_drag.get("blockers"),
                    "chart_rollback": True,
                    "revert_price": old_px,
                    "actual_exchange_writes": 0,
                }
        elif not legacy_preview_line_writes_suppressed():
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

        chart_sync = sync_chart_hedge_hline_price(session, drawing_id=sim_id, symbol=sym, price_exchange=px_ex)
        updated_line = line

    preview["last_drag_at"] = _utc()
    preview["execution_locked"] = True
    preview["exchange_writes"] = 0
    if not (v2_drag and v2_drag.get("ok")):
        preview["revision"] = int(preview.get("revision") or 0) + 1

    from .hlm_live_preview_sync_v1 import apply_sync_state, assess_preview_sync, rebuild_body_from_exchange_ref
    from .hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session

    rb = dict(body or {})
    rb.update(rebuild_body_from_exchange_ref(preview))
    finalize_mode_used = FINALIZE_SYNC
    if real_session_active(sym, sid):
        from .hlm_live_finalize_v1 import FINALIZE_FULL

        finalize_mode_used = FINALIZE_FULL
        finalize_preview_from_session(session, preview, rb, FINALIZE_FULL, use_exchange_cache=False)
    else:
        finalize_preview_from_session(session, preview, rb, FINALIZE_SYNC)
        apply_sync_state(preview, assess_preview_sync(session, preview, symbol=sym))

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
    save_preview(preview, root=preview_root)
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
        "exchange_followup": assess_drag_exchange_followup(
            preview=preview,
            session=session,
            sym=sym,
            sid=sid,
            finalize_mode=finalize_mode_used,
            target_kind=kind,
            presubmit_serialized=presubmit_serialized,
        ),
        "finalize_mode": finalize_mode_used,
    }
    if v2_drag and v2_drag.get("ok"):
        out["chart_line_writer_v2"] = v2_drag
    from .hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    attach_trading_box_v2_payload(out, preview=preview)
    if presubmit_serialized:
        out["authoritative_presubmit_preview_only"] = True
    try:
        ws_snap = session.snapshot()
        ws_snap["hlm"] = hlm_status(session, symbol=sym)
        out["workspace"] = ws_snap
    except Exception:
        pass
    return out