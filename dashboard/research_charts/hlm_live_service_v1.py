"""HLM LIVE-P2 preview service (transfer, validate, discard, locked start)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_live_gate_v1 import (
    HlmLiveExecutionForbidden,
    HlmLivePreviewDisabled,
    assert_live_execution_locked,
    live_preview_enabled,
    require_live_preview_enabled,
    start_blocked_payload,
)
from .hlm_live_order_plan_v1 import build_order_plan_rows
from .hlm_live_preview_drag_v1 import preview_drag_update_price
from .hlm_live_readiness_v1 import build_readiness
from .hlm_live_store_v1 import (
    delete_preview,
    live_setup_id_from_hedge,
    load_preview,
    resolve_live_preview_dir,
    save_preview,
)
from .hlm_live_rules_v1 import DYNAMIC_EXIT_RULES
from .hlm_live_order_prepare_v1 import rebuild_order_preparation
from .hlm_live_transfer_v1 import prepare_live_preview
from .hlm_setup_registry_v1 import setup_id_for_symbol


def preview_root() -> Path:
    return resolve_live_preview_dir()


def resolve_live_setup_id(body: dict[str, Any], symbol: str) -> str:
    raw = str(body.get("hedge_setup_id") or body.get("live_setup_id") or setup_id_for_symbol(symbol) or "")
    raw = raw.replace("-live", "").strip()
    if not raw:
        raw = f"hlm-{symbol.lower()}"
    return live_setup_id_from_hedge(raw)


def validate_preview_doc(preview: dict[str, Any] | None, *, symbol: str | None = None) -> dict[str, Any]:
    from .hlm_live_entry_preparation_v1 import (
        is_entry_only_preview,
        preparation_mode_from_preview,
        validate_entry_config,
        validate_hedge_config,
        validation_labels,
    )

    if not preview:
        return {"valid": False, "reasons": ["no_preview"], "ready_for_start": False}
    from .hlm_direction_config_v1 import apply_direction_metadata_to_preview, primary_side_from_preview

    if not preview.get("primary_side"):
        apply_direction_metadata_to_preview(preview, primary_side_from_preview(preview))
    entry_valid, entry_reasons = validate_entry_config(preview)
    hedge_valid, hedge_reasons = validate_hedge_config(
        preview,
        require_full_hedge_strategy_legs=True,
    )
    reasons = list(entry_reasons)
    if not is_entry_only_preview(preview):
        reasons.extend(hedge_reasons)
    structural_valid = entry_valid and hedge_valid
    exchange_blockers = list(preview.get("exchange_blockers") or [])
    policy_blockers = list(preview.get("policy_blockers") or [])
    real_arm_blockers = list(preview.get("real_arm_blockers") or [])
    safety_blockers = list(preview.get("safety_blockers") or [])
    from .hlm_live_p6_real_gate_v1 import real_execution_armed
    from .hlm_live_sync_coordinator_v1 import start_real_sync_blockers

    sym_u = str(symbol or preview.get("symbol") or "").upper()
    for blk in start_real_sync_blockers(sym_u):
        if blk not in exchange_blockers:
            exchange_blockers.append(blk)
    try:
        from .hlm_live_pending_entry_v1 import pending_entry_session_active
        from .hlm_live_real_store_v1 import load_real_session

        sid = str(preview.get("live_setup_id") or "")
        if sym_u and sid:
            pend_doc = load_real_session(sym_u, sid)
            if pending_entry_session_active(pend_doc):
                if "PENDING_ENTRY_SESSION_ACTIVE" not in exchange_blockers:
                    exchange_blockers.append("PENDING_ENTRY_SESSION_ACTIVE")
    except Exception:
        pass

    sync_st = (preview.get("sync_state") or {}).get("status")
    if sync_st == "STALE":
        if "PREVIEW_SIM_SYNC_STALE" not in exchange_blockers:
            exchange_blockers = list(exchange_blockers) + ["PREVIEW_SIM_SYNC_STALE"]
    elif sync_st in (None, "") and preview.get("action_lines") and not is_entry_only_preview(preview):
        if "PREVIEW_SIM_SYNC_UNCHECKED" not in exchange_blockers:
            exchange_blockers = list(exchange_blockers) + ["PREVIEW_SIM_SYNC_UNCHECKED"]

    entry_ready = (
        entry_valid
        and sync_st == "SYNCED"
        and not exchange_blockers
        and not policy_blockers
        and real_execution_armed()
    )
    ready_for_start = entry_ready and (hedge_valid or is_entry_only_preview(preview))
    from .hlm_direction_config_v1 import SHORT_PRIMARY_NOT_IMPLEMENTED, primary_side_from_preview

    if SHORT_PRIMARY_NOT_IMPLEMENTED in exchange_blockers or primary_side_from_preview(preview) == "short":
        ready_for_start = False
    labels = validation_labels()
    display_reasons = [labels.get(r, r) for r in entry_reasons + ([] if is_entry_only_preview(preview) else hedge_reasons)]
    from .hlm_live_blocker_display_v1 import exchange_blocker_detail_lines

    exchange_blocker_details = exchange_blocker_detail_lines(preview, exchange_blockers)
    return {
        "valid": structural_valid,
        "structural_valid": structural_valid,
        "entry_valid": entry_valid,
        "hedge_valid": hedge_valid,
        "entry_only": is_entry_only_preview(preview),
        "preparation_mode": preparation_mode_from_preview(preview),
        "entry_reasons": entry_reasons,
        "hedge_reasons": hedge_reasons,
        "reasons": reasons,
        "display_reasons": display_reasons,
        "entry_ready": entry_ready,
        "safety_blockers": safety_blockers,
        "exchange_blockers": exchange_blockers,
        "exchange_blocker_details": exchange_blocker_details,
        "policy_blockers": policy_blockers,
        "real_arm_blockers": real_arm_blockers,
        "ready_for_start": ready_for_start,
        "execution_locked": bool(preview.get("execution_locked")),
        "live_armed": bool(preview.get("live_armed")),
        "readiness": preview.get("readiness"),
        "exchange_preflight": preview.get("exchange_preflight"),
        "dynamic_exit_rules": DYNAMIC_EXIT_RULES,
    }


def _finalize_preview_from_session(
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any] | None,
    *,
    mode: str = "full",
    use_exchange_cache: bool = True,
    fresh_for_real: bool = False,
    rebind_chart_lines: bool | None = None,
) -> dict[str, Any]:
    from .hlm_live_finalize_v1 import FINALIZE_FULL, finalize_preview_from_session, parse_finalize_mode

    m = parse_finalize_mode(mode, default=FINALIZE_FULL)
    return finalize_preview_from_session(
        session,
        preview,
        body,
        m,  # type: ignore[arg-type]
        use_exchange_cache=use_exchange_cache and not fresh_for_real,
        rebind_chart_lines=rebind_chart_lines,
    )


def _live_prepare_out(
    session: Any,
    preview: dict[str, Any],
    *,
    idempotent: bool,
) -> dict[str, Any]:
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview
    from .hlm_live_setup_reset_state_v1 import (
        live_setup_reset_authority_payload,
        stamp_setup_reset_epoch_on_preview,
    )

    sym = str(preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "")
    if sym and sid:
        stamp_setup_reset_epoch_on_preview(preview, symbol=sym, live_setup_id=sid)

    validation = validate_preview_doc(preview)
    out = {
        "ok": True,
        "idempotent": idempotent,
        "preview": preview,
        "validation": validation,
        "ready_for_start": validation.get("ready_for_start"),
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=session),
    }
    from .hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview

    attach_trading_box_v2_payload(
        out,
        preview=preview,
        session_doc=_load_real_session_doc_for_preview(preview, symbol=sym) if sym else None,
    )
    if sym and sid:
        out["setup_reset_epoch"] = preview.get("setup_reset_epoch")
        out["live_setup_reset_authority"] = live_setup_reset_authority_payload(sym, sid)
    return out


def live_prepare(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    assert_live_execution_locked()
    root = preview_root()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    existing = load_preview(sym, sid, root=root) if sym else None
    from .hlm_live_preview_sync_v1 import live_prepare_requires_full_transfer

    force_full = live_prepare_requires_full_transfer(session, existing, body, symbol=sym)
    from .hlm_live_real_sync_isolation_v1 import active_real_sync_locked, preparation_chart_rebind_forbidden

    def _apply_direction_prepare(preview: dict[str, Any]) -> None:
        from .hlm_direction_config_v1 import (
            apply_direction_metadata_to_preview,
            direction_change_forbidden,
            parse_requested_primary_side,
        )
        from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

        exec_doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) or {}
        imm = direction_change_forbidden(preview, body, session_doc=exec_doc)
        if imm:
            raise HlmHedgeValidationError(imm)
        side, errs = parse_requested_primary_side(body, existing=preview)
        if errs:
            raise HlmHedgeValidationError(errs[0])
        apply_direction_metadata_to_preview(preview, side)

    if existing and preparation_chart_rebind_forbidden(existing, symbol=sym):
        if force_full or body.get("force_refresh"):
            out = _live_prepare_out(session, existing, idempotent=True)
            out["real_sync_isolated"] = True
            out["prepare_blocked"] = "active_real_session"
            return out
        preview = existing
        from .hlm_live_preview_sync_v1 import apply_prepare_strategy_to_preview

        _apply_direction_prepare(preview)
        strategy_changed = apply_prepare_strategy_to_preview(preview, body, session=session)
        if strategy_changed:
            _finalize_preview_from_session(session, preview, body, mode="light")
            save_preview(preview, root=root)
        return _live_prepare_out(session, preview, idempotent=not strategy_changed)

    # Scalar trading-box edits: patch strategy + rebind (no full SIM transfer).
    if existing and not force_full:
        from .hlm_live_preview_sync_v1 import (
            apply_prepare_strategy_to_preview,
            rebind_preview_action_lines_from_chart,
        )

        preview = existing
        _apply_direction_prepare(preview)
        strategy_changed = apply_prepare_strategy_to_preview(preview, body, session=session)
        lines_changed = rebind_preview_action_lines_from_chart(session, preview, symbol=sym)
        if strategy_changed or lines_changed:
            _finalize_preview_from_session(session, preview, body, mode="full")
            save_preview(preview, root=root)
        return _live_prepare_out(session, preview, idempotent=not (strategy_changed or lines_changed))

    transfer_body = dict(body)
    if force_full:
        transfer_body["force_refresh"] = True
    out = prepare_live_preview(session, transfer_body, preview_root=root)
    preview = out.get("preview")
    if preview:
        from .hlm_live_preview_sync_v1 import apply_prepare_strategy_to_preview, rebind_preview_action_lines_from_chart

        strategy_changed = apply_prepare_strategy_to_preview(preview, body, session=session)
        lines_changed = rebind_preview_action_lines_from_chart(session, preview, symbol=str(preview.get("symbol") or ""))
        if strategy_changed or lines_changed:
            _finalize_preview_from_session(session, preview, body, mode="full")
            save_preview(preview, root=root)
            out["idempotent"] = False
        merged = _live_prepare_out(session, preview, idempotent=bool(out.get("idempotent")))
        out.update(merged)
    return out


def _attach_initial_long_tp_chart_projection(
    out: dict[str, Any],
    *,
    sym: str,
    sid: str,
    doc: dict[str, Any] | None,
    preview_for_bind: dict[str, Any] | None,
    real_session_active_fn: Any,
) -> None:
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_exit_status_v1 import project_initial_long_tp_chart_for_real_state

    if not doc:
        return
    if not real_session_active_fn(sym, sid) and not pending_entry_session_active(doc):
        return
    ws = _workspace_session_or_none()
    out["initial_long_tp_chart"] = project_initial_long_tp_chart_for_real_state(
        doc,
        symbol=sym,
        live_setup_id=sid,
        workspace_session=ws,
        preview=preview_for_bind,
    )


def _attach_preview_strategy_editable_projection(
    out: dict[str, Any],
    *,
    sym: str,
    sid: str,
    doc: dict[str, Any] | None,
    preview_for_bind: dict[str, Any] | None,
    real_session_active_fn: Any,
) -> None:
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_preview_strategy_editable_v1 import build_preview_strategy_editable_payload

    if not doc:
        return
    if not real_session_active_fn(sym, sid) and not pending_entry_session_active(doc):
        return
    out["preview_strategy_editable"] = build_preview_strategy_editable_payload(
        doc,
        preview_for_bind,
        symbol=sym,
        live_setup_id=sid,
    )


def _workspace_session_or_none() -> Any | None:
    try:
        from .workspace_session import get_workspace

        return get_workspace()
    except Exception:
        return None


def live_get(body: dict[str, Any], session: Any | None = None) -> dict[str, Any]:
    from .hlm_live_finalize_v1 import FINALIZE_LIGHT, parse_finalize_mode
    from .hlm_live_sync_coordinator_v1 import exchange_sync_status

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    sid = resolve_live_setup_id(body, sym)
    mode = parse_finalize_mode(str(body.get("finalize") or body.get("finalize_mode") or ""), default=FINALIZE_LIGHT)
    preview = load_preview(sym, sid, root=preview_root())
    ws = session if session is not None else _workspace_session_or_none()
    finalize_out: dict[str, Any] | None = None
    if preview:
        finalize_out = _finalize_preview_from_session(ws, preview, body, mode=mode)
        if mode != FINALIZE_LIGHT:
            save_preview(preview, root=preview_root())
    validation = validate_preview_doc(preview, symbol=sym)
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview

    payload = {
        "ok": True,
        "symbol": sym,
        "live_setup_id": sid,
        "preview": preview,
        "validation": validation,
        "finalize_mode": mode,
        "finalize": finalize_out,
        "exchange_sync": exchange_sync_status(sym),
        "preview_revision": int((preview or {}).get("revision") or 0),
        "dynamic_exit_rules": DYNAMIC_EXIT_RULES,
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=ws),
    }
    from .hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview

    attach_trading_box_v2_payload(
        payload,
        preview=preview,
        session_doc=_load_real_session_doc_for_preview(preview, symbol=sym) if preview and sym else None,
    )
    return payload


def live_close_rest_trigger_preview(body: dict[str, Any]) -> dict[str, Any]:
    """Tick-rounded Close Rest trigger from hedge open + % — same math as preview (no exchange)."""
    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    open_raw = body.get("hedge_open_price")
    if open_raw in (None, ""):
        raise HlmHedgeValidationError("hedge_open_price required")
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status

    off = close_rest_offset_status(
        symbol=sym,
        offset_raw=body.get("close_rest_offset_pct"),
        hedge_open_price=str(open_raw),
    )
    return {"ok": True, "symbol": sym, "close_rest_offset": off}


def live_validate(body: dict[str, Any], session: Any | None = None) -> dict[str, Any]:
    from .hlm_live_finalize_v1 import FINALIZE_FULL, FINALIZE_LIGHT
    from .hlm_live_real_sync_isolation_v1 import active_real_sync_locked

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    if preview:
        ws = session if session is not None else _workspace_session_or_none()
        locked = active_real_sync_locked(preview, symbol=sym)
        fin_mode = FINALIZE_LIGHT if locked else FINALIZE_FULL
        _finalize_preview_from_session(
            ws,
            preview,
            body,
            mode=fin_mode,
            fresh_for_real=not locked,
        )
        save_preview(preview, root=preview_root())
    validation = validate_preview_doc(preview, symbol=sym)
    ws = session if session is not None else _workspace_session_or_none()
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview

    return {
        "ok": True,
        "symbol": sym,
        "live_setup_id": sid,
        "preview": preview,
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=ws),
        **validation,
    }


def live_preview_sync(body: dict[str, Any], session: Any | None = None) -> dict[str, Any]:
    """FULL exchange validation (debounce target / explicit sync)."""
    from .hlm_live_finalize_v1 import FINALIZE_FULL
    from .hlm_live_sync_coordinator_v1 import exchange_sync_status, run_full_validate_now

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    sid = resolve_live_setup_id(body, sym)
    ws = session if session is not None else _workspace_session_or_none()

    def _ws() -> Any | None:
        return ws

    out = run_full_validate_now(sym, live_setup_id=sid, workspace_getter=_ws)
    preview = out.get("preview")
    validation = validate_preview_doc(preview, symbol=sym) if preview else validate_preview_doc(None)
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview

    payload = {
        "ok": bool(out.get("ok")),
        "symbol": sym,
        "live_setup_id": sid,
        "preview": preview,
        "validation": validation,
        "finalize_mode": FINALIZE_FULL,
        "exchange_sync": exchange_sync_status(sym),
        "error": out.get("error"),
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=ws),
    }
    from .hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview

    attach_trading_box_v2_payload(
        payload,
        preview=preview,
        session_doc=_load_real_session_doc_for_preview(preview, symbol=sym) if preview and sym else None,
    )
    return payload


def live_update(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    assert_live_execution_locked()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    if not preview:
        raise HlmHedgeValidationError("no live preview — prepare first")
    strat = dict(preview.get("strategy") or {})
    if "planned_long_qty" in body:
        try:
            q = Decimal(str(body["planned_long_qty"]))
        except (InvalidOperation, ValueError) as exc:
            raise HlmHedgeValidationError("invalid planned_long_qty") from exc
        if q <= 0:
            raise HlmHedgeValidationError("planned_long_qty must be positive")
        strat["planned_long_qty"] = format(q, "f")
    if "entry_type" in body:
        strat["entry_type"] = str(body["entry_type"])
    if "limit_price" in body:
        strat["limit_price"] = body.get("limit_price")
    if "close_rest_offset_pct" in body:
        raw_off = body.get("close_rest_offset_pct")
        if raw_off is None or str(raw_off).strip() == "":
            strat.pop("close_rest_offset_pct", None)
        else:
            from .hlm_live_close_rest_offset_v1 import (
                CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
                canonical_close_rest_offset_display,
                migrate_close_rest_offset_legacy,
                parse_close_rest_offset_percent,
            )

            effective_raw, _sem, _did = migrate_close_rest_offset_legacy(
                str(raw_off).strip(),
                strat.get("close_rest_offset_pct_semantics"),
            )
            parsed = parse_close_rest_offset_percent(effective_raw)
            if parsed.get("ok"):
                strat["close_rest_offset_pct"] = canonical_close_rest_offset_display(parsed["signed_percent"])
                strat["close_rest_offset_pct_semantics"] = CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
            else:
                strat["close_rest_offset_pct"] = str(raw_off).strip()
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
    from .hlm_live_gate_v1 import mock_execution_enabled
    from .hlm_live_mock_session_v1 import mock_session_active, open_mock_session
    from .hlm_live_real_session_v1 import real_session_active, HlmLiveRealSession

    if "limit_price" in body and str(strat.get("entry_type") or "Market") == "Limit":
        from .hlm_live_pending_entry_v1 import pending_entry_session_active
        from .hlm_live_real_store_v1 import load_real_session

        entry_cr = None
        sess_doc = load_real_session(sym, sid) or {}
        if real_session_active(sym, sid) or pending_entry_session_active(sess_doc):
            sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
            entry_cr = sess.execute_main_entry_price_update(new_limit_price=str(body.get("limit_price") or ""))
        elif mock_execution_enabled() and mock_session_active(sym, sid):
            entry_cr = open_mock_session(sym, sid).execute_main_entry_price_update(
                new_limit_price=str(body.get("limit_price") or "")
            )
        if entry_cr is not None:
            save_preview(preview, root=preview_root())
            return {"ok": True, "preview": preview, "validation": validate_preview_doc(preview), "entry_replace": entry_cr}
    preview["readiness"] = build_readiness(
        symbol=sym,
        planned_long_qty=Decimal(strat["planned_long_qty"]),
        variant=str(body.get("readiness_variant") or (preview.get("readiness") or {}).get("variant") or "A"),
    )
    preview["order_plan"] = build_order_plan_rows(
        action_lines=list(preview.get("action_lines") or []),
        planned_long_qty=Decimal(strat["planned_long_qty"]),
    )
    preview["dynamic_exit_rules"] = DYNAMIC_EXIT_RULES
    save_preview(preview, root=preview_root())
    return {"ok": True, "preview": preview, "validation": validate_preview_doc(preview)}


def live_discard(body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    deleted = delete_preview(sym, sid, root=preview_root())
    return {"ok": True, "discarded": deleted, "symbol": sym, "live_setup_id": sid}


def live_safe_reset_setup(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    from .hlm_safe_reset_setup_v1 import safe_reset_setup

    return safe_reset_setup(session, body)


def _is_initial_long_tp_preview_drag_out(out: dict[str, Any]) -> bool:
    clu = out.get("chart_line_unified") or {}
    if str(clu.get("hedge_action") or "") == "initial_long_tp":
        return True
    cr = out.get("cancel_replace_plan") or {}
    if cr.get("initial_long_tp_operator") is not None:
        return True
    if str(cr.get("reason") or "") == "initial_long_tp_strategy_field":
        return True
    return False


def live_drag(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_p6_real_gate_v1 import real_execution_armed
    from .hlm_live_real_exit_status_v1 import map_initial_long_tp_cancel_replace_plan
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    if not preview:
        raise HlmHedgeValidationError("no live preview")
    out = preview_drag_update_price(session, preview, body, preview_root=preview_root())
    if out.get("authoritative_presubmit_preview_only") is True:
        out.setdefault("actual_exchange_writes", 0)
        return out
    if not out.get("ok"):
        out.setdefault("actual_exchange_writes", 0)
        return out
    if real_execution_armed() and real_session_active(sym, sid):
        if _is_initial_long_tp_preview_drag_out(out):
            cr_plan = out.get("cancel_replace_plan") or {}
            out["real_cancel_replace"] = map_initial_long_tp_cancel_replace_plan(cr_plan)
            out["actual_exchange_writes"] = int(out["real_cancel_replace"].get("actual_exchange_writes") or 0)
            return out
        line = out.get("updated_line") or {}
        sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
        cr = sess.execute_hedge_line_cr(
            line_ref=str(line.get("live_line_ref") or "") or None,
            sim_drawing_id=str(line.get("sim_drawing_id") or "") or None,
            new_trigger=str(line.get("trigger_price_exchange") or body.get("trigger_price") or ""),
            existing_order_id=str(body.get("order_id") or "") or None,
            body=body,
        )
        out["real_cancel_replace"] = cr
        out["actual_exchange_writes"] = int(cr.get("actual_exchange_writes") or 0)
    return out


def live_reprepare_orders(body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    assert_live_execution_locked()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    if not preview:
        raise HlmHedgeValidationError("no live preview — prepare first")
    out = rebuild_order_preparation(preview, body=body)
    save_preview(preview, root=preview_root())
    return {"ok": True, "preview": preview, **out}


def live_start(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_start_timing_v1 import current_start_timing, live_start_timing_scope

    corr = body.get("correlation_id")
    with live_start_timing_scope(correlation_id=str(corr) if corr else None):
        return _live_start_impl(body)


def _live_start_impl(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_p6_real_gate_v1 import (
        real_execution_armed,
        start_real_blocked_payload,
        start_real_success_payload,
    )
    from .hlm_live_real_bridge_v1 import HlmLiveRealBridge
    from .hlm_live_real_session_v1 import HlmLiveRealSession
    from .hlm_live_start_timing_v1 import current_start_timing

    st = current_start_timing()
    if st:
        st.mark("endpoint_entry")

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    ws = _workspace_session_or_none()
    if preview and ws is not None:
        from .hlm_live_finalize_v1 import FINALIZE_SYNC

        sync_ok = (preview.get("sync_state") or {}).get("status") == "SYNCED"
        fast = sync_ok and bool(body.get("user_confirmed_real_start")) and not body.get("force_full_readiness")
        fin_mode = FINALIZE_SYNC if fast else "full"
        _finalize_preview_from_session(
            ws,
            preview,
            body,
            mode=fin_mode,
            fresh_for_real=not fast,
            rebind_chart_lines=False,
            use_exchange_cache=fast,
        )
        save_preview(preview, root=preview_root())
    if st:
        st.mark("preview_finalize")
    validation = validate_preview_doc(preview)
    if st:
        st.mark("preview_validation")
    from .hlm_direction_config_v1 import SHORT_PRIMARY_NOT_IMPLEMENTED, primary_side_from_preview

    if preview and (
        primary_side_from_preview(preview) == "short" or SHORT_PRIMARY_NOT_IMPLEMENTED in list(validation.get("exchange_blockers") or [])
    ):
        return start_real_blocked_payload(
            symbol=sym, setup_id=sid, preview_valid=bool(validation.get("structural_valid")), plan=None
        ) | {
            "reason": SHORT_PRIMARY_NOT_IMPLEMENTED,
            "validation": validation,
            "actual_exchange_writes": 0,
        }
    if preview and (preview.get("sync_state") or {}).get("status") != "SYNCED":
        validation = {**validation, "ready_for_start": False}
    plan = None
    if preview and validation.get("valid") and validation.get("ready_for_start"):
        plan = HlmLiveRealBridge(symbol=sym, live_setup_id=sid, preview=preview).plan_start(body)
    try:
        assert_live_execution_locked()
    except HlmLiveExecutionForbidden as exc:
        return start_real_blocked_payload(
            symbol=sym, setup_id=sid, preview_valid=validation["valid"], plan=plan
        ) | {"gate_error": str(exc)}
    from .hlm_live_entry_preparation_v1 import entry_only_start_confirmed, is_entry_only_preview

    if preview and is_entry_only_preview(preview) and not entry_only_start_confirmed(body):
        return start_real_blocked_payload(
            symbol=sym, setup_id=sid, preview_valid=bool(validation.get("entry_valid")), plan=plan
        ) | {
            "reason": "entry_only_hedge_confirm_required",
            "validation": validation,
            "sync_state": (preview or {}).get("sync_state"),
        }
    if not validation.get("ready_for_start"):
        return start_real_blocked_payload(
            symbol=sym, setup_id=sid, preview_valid=bool(validation.get("valid")), plan=plan
        ) | {
            "reason": "preview_not_ready_for_start",
            "validation": validation,
            "sync_state": (preview or {}).get("sync_state"),
        }
    if real_execution_armed() and validation.get("ready_for_start"):
        sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
        session_out = sess.execute_start(body=body)
        if st:
            st.mark("coordination_update")
            st.mark("http_response_ready")
        from .hlm_execution_timing_audit_v1 import append_execution_timing_audit

        append_execution_timing_audit(
            symbol=sym,
            live_setup_id=sid,
            operation="live_start",
            extra={
                "ok": bool(session_out.get("ok")),
                "actual_exchange_writes": int(session_out.get("actual_exchange_writes") or 0),
                "entry_submit_status": session_out.get("entry_submit_status"),
            },
        )
        if session_out.get("ok"):
            return start_real_success_payload(symbol=sym, setup_id=sid, session=session_out)
        return {
            **start_real_blocked_payload(symbol=sym, setup_id=sid, preview_valid=True, plan=plan),
            "real_start_error": session_out,
            "reason": session_out.get("reason"),
            "execution_stage": session_out.get("execution_stage"),
            "actual_exchange_writes": int(session_out.get("actual_exchange_writes") or 0),
        }
    return start_real_blocked_payload(
        symbol=sym, setup_id=sid, preview_valid=validation["valid"], plan=plan
    )


def live_status_payload() -> dict[str, Any]:
    from .hlm_canonical_execution_preflight_v1 import build_canonical_execution_preflight
    from .hlm_hedge_execution_gate_v1 import hedge_execution_status
    from .hlm_live_gate_v1 import mock_execution_enabled
    from .hlm_live_p6_real_gate_v1 import real_execution_armed, real_user_armed, real_writes_enabled

    real_start_allowed = live_preview_enabled() and real_execution_armed()
    canon = build_canonical_execution_preflight()
    return {
        "ok": True,
        "live_preview_enabled": live_preview_enabled(),
        "mock_execution_enabled": mock_execution_enabled(),
        "execution_locked": not real_start_allowed,
        "live_armed": real_start_allowed,
        "real_user_armed": real_user_armed(),
        "real_writes_enabled": real_writes_enabled(),
        "real_execution_armed": real_execution_armed(),
        "real_start_allowed": real_start_allowed,
        "hedge_execution_gate": hedge_execution_status(),
        "exchange_writes": 0,
        "actual_exchange_writes": 0,
        "status_tag": "HLM_P1HA_TERMINAL_ENTRY_CANCEL_RECONCILIATION_PASS",
        "canonical_execution_preflight": canon,
    }


def live_real_line_submit(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_real_session_v1 import HlmLiveRealSession

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    ref = str(body.get("live_line_ref") or "")
    if not ref:
        raise HlmHedgeValidationError("live_line_ref required")
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    return sess.submit_line_order(live_line_ref=ref, body=body)


def live_real_line_cancel(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_real_session_v1 import HlmLiveRealSession

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    ref = str(body.get("live_line_ref") or "")
    if not ref:
        raise HlmHedgeValidationError("live_line_ref required")
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    out = sess.cancel_line_order(live_line_ref=ref)
    from .hlm_execution_timing_audit_v1 import append_execution_timing_audit

    append_execution_timing_audit(
        symbol=sym,
        live_setup_id=sid,
        operation="live_real_line_cancel",
        extra={
            "ok": bool((out or {}).get("ok")),
            "released": bool((out or {}).get("released")),
            "actual_exchange_writes": int((out or {}).get("actual_exchange_writes") or 0),
        },
    )
    from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

    publish_after_live_real_handler_success(sym, sid, reason="live_real_line_cancel", result=out)
    return out


def _live_real_state_light(sym: str, sid: str, *, pending_bind: bool = False) -> dict[str, Any]:
    from .hlm_live_entry_coordination_v1 import build_entry_coordination_state
    from .hlm_live_real_session_v1 import real_session_active
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_pending_entry_v1 import (
        pending_entry_display_payload,
        pending_entry_session_active,
        sync_pending_entry_order_binding,
    )

    doc = load_real_session(sym, sid)
    preview_for_bind = None
    try:
        from .hlm_live_store_v1 import load_preview

        preview_for_bind = load_preview(sym, sid, root=preview_root())
    except Exception:
        preview_for_bind = None
    open_rows: list[dict[str, Any]] = []
    if pending_bind and doc and pending_entry_session_active(doc):
        try:
            from .hlm_bybit_readonly_v1 import fetch_open_orders

            bundle = fetch_open_orders(sym)
            if isinstance(bundle, dict) and bundle.get("ok"):
                open_rows = list(bundle.get("orders") or [])
                sync_pending_entry_order_binding(
                    doc,
                    symbol=sym,
                    live_setup_id=sid,
                    open_orders=open_rows,
                    preview=preview_for_bind,
                )
        except Exception:
            pass
    from .hlm_live_pending_entry_v1 import hlm_symbol_session_owned

    pending = pending_entry_session_active(doc)
    out: dict[str, Any] = {
        "ok": True,
        "symbol": sym,
        "live_setup_id": sid,
        "real_session_active": real_session_active(sym, sid),
        "actual_exchange_writes": 0,
        "light": True,
        "state_mode": "light",
        "exchange_snapshot_stale": True,
        "pending_entry_session_active": pending,
        "hlm_session_owned": hlm_symbol_session_owned(doc),
        "entry_coordination": build_entry_coordination_state(doc),
    }
    if doc:
        out["session"] = doc
        out["pending_entry_display"] = pending_entry_display_payload(
            doc,
            preview=preview_for_bind,
            open_orders=open_rows or None,
            symbol=sym,
            live_setup_id=sid,
        )
        try:
            from .hlm_hedge_panel_status_v1 import build_hedge_panel_status
            from .hlm_live_entry_preparation_v1 import hedge_auto_placement_allowed, is_entry_only_preview
            from .hlm_live_real_projection_v1 import build_canonical_real_projection
            from decimal import Decimal

            _proj = build_canonical_real_projection(doc, symbol=sym, preview=preview_for_bind)
            out["canonical_projection"] = _proj
            _lq = _sq = None
            pl = _proj.get("physical_long") or {}
            ps = _proj.get("physical_short") or {}
            if pl.get("quantity") not in (None, "", "—"):
                try:
                    _lq = Decimal(str(pl["quantity"]))
                except Exception:
                    _lq = None
            if ps.get("quantity") not in (None, "", "—"):
                try:
                    _sq = Decimal(str(ps["quantity"]))
                except Exception:
                    _sq = None
            panel_st = build_hedge_panel_status(
                session_doc=doc,
                long_qty=_lq,
                short_qty=_sq,
                hedge_configured=hedge_auto_placement_allowed(preview_for_bind or {}),
                entry_only=is_entry_only_preview(preview_for_bind or {}),
            )
            if doc.get("real_session_active"):
                try:
                    from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility
                    from .hlm_trading_box_v2_authority_v1 import close_rest_trading_box_panel

                    cr_vis = build_close_rest_visibility(
                        session_doc=doc,
                        short_qty=_sq,
                        symbol=sym,
                    )
                    panel_st["close_rest_trading_box"] = close_rest_trading_box_panel(cr_vis)
                except Exception:
                    pass
            out["hedge_panel_status"] = panel_st
        except Exception:
            pass
        _attach_initial_long_tp_chart_projection(
            out,
            sym=sym,
            sid=sid,
            doc=doc,
            preview_for_bind=preview_for_bind,
            real_session_active_fn=real_session_active,
        )
        _attach_preview_strategy_editable_projection(
            out,
            sym=sym,
            sid=sid,
            doc=doc,
            preview_for_bind=preview_for_bind,
            real_session_active_fn=real_session_active,
        )
    ws_light = _workspace_session_or_none()
    if ws_light is not None and doc and not real_session_active(sym, sid):
        from .hlm_live_drawing_ownership_release_v1 import maybe_repair_stale_real_hedge_drawings_light

        try:
            repair_light = maybe_repair_stale_real_hedge_drawings_light(
                ws_light,
                symbol=sym,
                live_setup_id=sid,
                session=dict(doc),
                preview=preview_for_bind,
                executor=None,
                operator="hlm_live_real_state_light",
            )
            if repair_light:
                out["stale_real_drawing_repair"] = repair_light
        except Exception:
            pass
    from .hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    attach_trading_box_v2_payload(out, preview=preview_for_bind, session_doc=doc)
    return out


def live_real_state(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_bybit_readonly_v1 import fetch_open_orders, fetch_positions
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from .hlm_live_state_coalesce_v1 import begin_full_state, end_full_state, full_state_inflight

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    from .hlm_live_entry_coordination_v1 import build_entry_coordination_state

    want_full = bool(
        body.get("full_state")
        or body.get("reconcile")
        or body.get("state_mode") == "full"
    )
    want_light = bool(
        body.get("light_amend_refresh")
        or body.get("ui_poll")
        or body.get("state_mode") == "light"
        or not want_full
    )
    if want_light and not want_full:
        return _live_real_state_light(
            sym,
            sid,
            pending_bind=bool(body.get("pending_bind")),
        )
    if full_state_inflight(sym, sid):
        light = _live_real_state_light(sym, sid)
        light["full_state_inflight"] = True
        light["exchange_snapshot_stale"] = True
        return light
    if not begin_full_state(sym, sid):
        light = _live_real_state_light(sym, sid)
        light["full_state_inflight"] = True
        return light
    try:
        return _live_real_state_full(
            body,
            sym=sym,
            sid=sid,
            fetch_open_orders=fetch_open_orders,
            fetch_positions=fetch_positions,
            load_real_session=load_real_session,
            real_session_active=real_session_active,
            build_entry_coordination_state=build_entry_coordination_state,
            process_real_worker_tick=process_real_worker_tick,
            HlmLiveRealSession=HlmLiveRealSession,
        )
    finally:
        end_full_state(sym, sid)


def _live_real_state_full(
    body: dict[str, Any],
    *,
    sym: str,
    sid: str,
    fetch_open_orders: Any,
    fetch_positions: Any,
    load_real_session: Any,
    real_session_active: Any,
    build_entry_coordination_state: Any,
    process_real_worker_tick: Any,
    HlmLiveRealSession: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ok": True,
        "symbol": sym,
        "live_setup_id": sid,
        "real_session_active": real_session_active(sym, sid),
        "actual_exchange_writes": 0,
        "state_mode": "full",
        "exchange_snapshot_stale": False,
    }
    try:
        out["positions"] = fetch_positions(sym)
    except Exception:
        pass
    open_orders_bundle: dict[str, Any] | None = None
    try:
        open_orders_bundle = fetch_open_orders(sym)
        out["open_orders"] = open_orders_bundle
    except Exception:
        pass
    from .hlm_live_entry_terminal_reconcile_v1 import needs_entry_lifecycle_reconcile, reconcile_entry_lifecycle_session
    from .hlm_live_pending_entry_v1 import pending_entry_session_active, reconcile_pending_entry_session
    open_rows = list((open_orders_bundle or {}).get("orders") or []) if isinstance(open_orders_bundle, dict) else []

    doc = load_real_session(sym, sid)
    preview_for_bind = None
    try:
        from .hlm_live_store_v1 import load_preview

        preview_for_bind = load_preview(sym, sid, root=preview_root())
    except Exception:
        preview_for_bind = None
    if doc:
        from .hlm_live_pending_entry_v1 import (
            pending_entry_display_payload,
            sync_pending_entry_order_binding,
        )

        if pending_entry_session_active(doc):
            out["entry_order_bind"] = sync_pending_entry_order_binding(
                doc,
                symbol=sym,
                live_setup_id=sid,
                open_orders=open_rows,
                preview=preview_for_bind,
            )
        out["session"] = doc
        out["confirmed_orders"] = list((doc.get("order_map") or {}).values())
        out["exit_legs"] = doc.get("exit_legs") or {}
        out["pending_entry_display"] = pending_entry_display_payload(
            doc,
            preview=preview_for_bind,
            open_orders=open_rows,
            symbol=sym,
            live_setup_id=sid,
        )
    from .hlm_live_pending_entry_v1 import hlm_symbol_session_owned

    pending = pending_entry_session_active(doc)
    out["pending_entry_session_active"] = pending
    out["hlm_session_owned"] = hlm_symbol_session_owned(doc)
    from .hlm_live_flat_position_reconcile_v1 import (
        needs_flat_position_lifecycle_reconcile,
        reconcile_flat_position_lifecycle_session,
    )

    run_reconcile = body.get("worker_tick") is not False and doc and (
        pending or needs_entry_lifecycle_reconcile(doc)
    )
    run_flat = (
        body.get("worker_tick") is not False
        and doc
        and needs_flat_position_lifecycle_reconcile(doc)
    )
    ws_for_reconcile = _workspace_session_or_none()
    if run_flat:
        from .hlm_live_real_worker_bridge_v1 import get_engine

        sess_flat = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
        _flat_base = sid.replace("-live", "")
        _flat_engine = get_engine(symbol=sym, setup_id=sid)
        _flat_worker_state = _flat_engine.ensure_setup(sym, _flat_base)
        _flat_engine._load_fills(_flat_worker_state)
        _session_tg = int(doc.get("trade_generation") or 1)
        if (
            _flat_worker_state.recorded_trade_generation is not None
            and int(_flat_worker_state.recorded_trade_generation) != _session_tg
        ):
            out["flat_position_reconcile"] = {
                "ok": False,
                "blocked": True,
                "reason": "worker_session_trade_generation_mismatch",
                "session_trade_generation": _session_tg,
                "worker_recorded_trade_generation": int(_flat_worker_state.recorded_trade_generation),
            }
        else:
            out["flat_position_reconcile"] = reconcile_flat_position_lifecycle_session(
                symbol=sym,
                live_setup_id=sid,
                session=dict(doc),
                executor=sess_flat.executor,
                preview=sess_flat.preview,
                preview_root=preview_root(),
                persist_preview=True,
                operator="hlm_live_real_state",
                positions_bundle=out.get("positions") if isinstance(out.get("positions"), dict) else None,
                open_orders_bundle=open_orders_bundle,
                strict_entry_fill_proof=False,
                workspace=ws_for_reconcile,
                worker_state=_flat_worker_state,
            )
        doc = load_real_session(sym, sid)
        out["real_session_active"] = real_session_active(sym, sid)
        out["hlm_session_owned"] = hlm_symbol_session_owned(doc)
        if doc:
            out["session"] = doc
        flat_rec = out.get("flat_position_reconcile")
        if isinstance(flat_rec, dict) and flat_rec.get("released") and doc:
            from .hlm_dashboard_state_events_v1 import publish_confirmed_hlm_dashboard_state_after_persist

            publish_confirmed_hlm_dashboard_state_after_persist(
                sym,
                sid,
                reason="live_real_state_flat_position_released",
                session_doc=doc,
                persist_succeeded=True,
            )
    if body.get("worker_tick") is not False and doc and not real_session_active(sym, sid) and ws_for_reconcile is not None:
        from .hlm_live_drawing_ownership_release_v1 import maybe_repair_stale_real_hedge_drawings
        from .hlm_live_flat_position_reconcile_v1 import build_flat_reconcile_snapshot

        open_rows = []
        if isinstance(open_orders_bundle, dict) and open_orders_bundle.get("ok"):
            open_rows = list(open_orders_bundle.get("orders") or [])
        preview_for_repair = preview_for_bind
        if preview_for_repair is None:
            from .hlm_live_store_v1 import load_preview as _load_preview_for_repair

            preview_for_repair = _load_preview_for_repair(sym, sid, root=preview_root())
        snap_repair = build_flat_reconcile_snapshot(
            symbol=sym,
            live_setup_id=sid,
            session=dict(doc),
            positions_bundle=out.get("positions") if isinstance(out.get("positions"), dict) else None,
            open_orders_bundle=open_orders_bundle if isinstance(open_orders_bundle, dict) else None,
        )
        repair = maybe_repair_stale_real_hedge_drawings(
            ws_for_reconcile,
            symbol=sym,
            live_setup_id=sid,
            session=dict(doc),
            preview=preview_for_repair,
            exchange_snapshot=snap_repair,
            open_orders=open_rows,
            executor=HlmLiveRealSession.open(sym, sid, preview_root=preview_root()).executor,
            operator="hlm_live_real_state",
        )
        if repair:
            out["stale_real_drawing_repair"] = repair
    if run_reconcile:
        sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
        if needs_entry_lifecycle_reconcile(doc):
            out["entry_lifecycle_reconcile"] = reconcile_entry_lifecycle_session(
                symbol=sym,
                live_setup_id=sid,
                session=dict(doc),
                executor=sess.executor,
                preview=sess.preview,
                preview_root=preview_root(),
                persist_preview=True,
                operator="hlm_live_real_state",
            )
            doc = load_real_session(sym, sid)
        elif pending:
            out["pending_entry_reconcile"] = reconcile_pending_entry_session(
                symbol=sym,
                live_setup_id=sid,
                doc=dict(doc or {}),
                executor=sess.executor,
                preview=sess.preview,
                preview_root=preview_root(),
                persist_preview=True,
            )
            doc = load_real_session(sym, sid)
        pending = pending_entry_session_active(doc)
        out["pending_entry_session_active"] = pending
        out["real_session_active"] = real_session_active(sym, sid)
        out["hlm_session_owned"] = hlm_symbol_session_owned(doc)
        if doc:
            out["session"] = doc
    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

    doc_worker = load_real_session(sym, sid) or doc
    run_worker_tick = bool(
        doc_worker
        and body.get("worker_tick") is not False
        and (real_session_active(sym, sid) or session_accounting_recovery_pending(doc_worker))
    )
    if run_worker_tick:
        from .hlm_live_worker_queue_v1 import serialized_setup

        with serialized_setup(sym, sid, blocking=True) as lock_acquired:
            if not lock_acquired:
                out["worker_tick"] = {
                    "ok": True,
                    "reconcile_deferred": "setup_lock_busy",
                    "actual_exchange_writes": 0,
                }
                out["worker_tick_deferred"] = True
            else:
                tick = process_real_worker_tick(
                    symbol=sym,
                    live_setup_id=sid,
                    setup_id=sid,
                    executor=HlmLiveRealSession.open(sym, sid, preview_root=preview_root()).executor,
                    open_orders=open_rows,
                )
                out["worker_tick"] = tick
                out["combined_be"] = tick.get("combined_be")
                out["accounting"] = tick.get("accounting")
                out["actual_exchange_writes"] = int(tick.get("actual_exchange_writes") or 0)
    doc_final = load_real_session(sym, sid)
    out["entry_coordination"] = build_entry_coordination_state(doc_final)
    if doc_final and "session" not in out:
        out["session"] = doc_final
    preview_final = preview_for_bind
    if preview_final is None:
        try:
            from .hlm_live_store_v1 import load_preview as _load_preview_final

            preview_final = _load_preview_final(sym, sid, root=preview_root())
        except Exception:
            preview_final = None
    _attach_initial_long_tp_chart_projection(
        out,
        sym=sym,
        sid=sid,
        doc=doc_final,
        preview_for_bind=preview_final,
        real_session_active_fn=real_session_active,
    )
    _attach_preview_strategy_editable_projection(
        out,
        sym=sym,
        sid=sid,
        doc=doc_final,
        preview_for_bind=preview_final,
        real_session_active_fn=real_session_active,
    )
    return out


def live_real_chart_assign(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_real_chart_sync_v1 import real_chart_assign
    from .hlm_live_sync_coordinator_v1 import exchange_sync_status

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    out = real_chart_assign(session, body, preview_root=preview_root())
    if sym:
        out["exchange_sync"] = exchange_sync_status(sym)
    from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

    publish_after_live_real_handler_success(sym, sid, reason="live_real_chart_assign", result=out)
    return out


def live_real_entry_amend(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_entry_amend_timing_v1 import entry_amend_timing_scope
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
    from .hlm_live_real_store_v1 import load_real_session

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    doc = load_real_session(sym, sid) or {}
    if not real_session_active(sym, sid) and not pending_entry_session_active(doc):
        return {"ok": False, "reason": "no_entry_ownership", "actual_exchange_writes": 0}
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    drag_id = str(body.get("drag_id") or body.get("overlay_id") or "") or None
    with entry_amend_timing_scope(drag_id=drag_id) as timing:
        if body.get("client_dispatch_mono_ms") is not None:
            timing.note_client_dispatch_mono_ms(float(body["client_dispatch_mono_ms"]))
        out = sess.execute_main_entry_limit_amend(
            new_limit_price=str(body.get("limit_price") or body.get("price") or ""),
            user_confirmed_immediate=bool(body.get("user_confirmed_immediate")),
        )
        if isinstance(out, dict) and "timing" not in out:
            out["timing"] = timing.to_dict()
        from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

        publish_after_live_real_handler_success(sym, sid, reason="live_real_entry_amend", result=out)
        return out


def live_real_hedge_stop_amend(body: dict[str, Any]) -> dict[str, Any]:
    """Chart drag release for REAL hedge stop — native trigger amend (flag) or legacy CR only."""
    from .hlm_cols_v1_feature_flags_v1 import hedge_stop_native_amend_enabled
    from .hlm_entry_amend_timing_v1 import entry_amend_timing_scope
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_drawing_ref_v1 import resolve_preview_line

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    if not real_session_active(sym, sid):
        return {"ok": False, "reason": "no_real_session", "actual_exchange_writes": 0}
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    live_ref = str(body.get("live_line_ref") or "")
    sim_id = str(body.get("sim_drawing_id") or "")
    if not live_ref:
        line = resolve_preview_line(sess.preview, live_line_ref=None, sim_drawing_id=sim_id or None)
        live_ref = str(line.get("live_line_ref") or "")
        sim_id = str(line.get("sim_drawing_id") or sim_id)
    drag_id = str(body.get("drag_id") or body.get("overlay_id") or "") or None
    with entry_amend_timing_scope(drag_id=drag_id) as timing:
        if body.get("client_dispatch_mono_ms") is not None:
            timing.note_client_dispatch_mono_ms(float(body["client_dispatch_mono_ms"]))
        new_tr = str(body.get("trigger_price") or body.get("price") or "")
        line = resolve_preview_line(sess.preview, live_line_ref=live_ref, sim_drawing_id=sim_id or None)
        mapped_oid = str(body.get("order_id") or "") or None
        if hedge_stop_native_amend_enabled():
            out = sess.execute_hedge_line_native_trigger_amend(
                line_ref=live_ref or str(line.get("live_line_ref") or ""),
                line=line,
                new_trigger=new_tr,
                existing_order_id=mapped_oid,
            )
        else:
            out = sess.execute_hedge_line_cr(
                line_ref=live_ref or None,
                sim_drawing_id=sim_id or None,
                new_trigger=new_tr,
                existing_order_id=mapped_oid,
                body=body,
            )
        if isinstance(out, dict) and "timing" not in out:
            out["timing"] = timing.to_dict()
        doc = load_real_session(sym, sid) or {}
        from .hlm_live_hedge_stop_amend_v1 import confirmed_hedge_trigger_revert

        line = resolve_preview_line(sess.preview, live_line_ref=live_ref, sim_drawing_id=None)
        rev = confirmed_hedge_trigger_revert(doc, line, live_ref)
        if not out.get("ok") and rev:
            out.setdefault("chart_rollback", True)
            out.setdefault("revert_price", rev)
        from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

        publish_after_live_real_handler_success(sym, sid, reason="live_real_hedge_stop_amend", result=out)
        return out


def live_real_partial_tp_amend(body: dict[str, Any]) -> dict[str, Any]:
    """Chart drag release for REAL partial TP — native trigger amend (gated, default off)."""
    from .hlm_entry_amend_timing_v1 import entry_amend_timing_scope
    from .hlm_live_drawing_ref_v1 import resolve_preview_line
    from .hlm_live_partial_tp_amend_preflight_v1 import confirmed_partial_tp_trigger_revert
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
    from .hlm_live_real_store_v1 import load_real_session

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    if not real_session_active(sym, sid):
        return {"ok": False, "reason": "no_real_session", "actual_exchange_writes": 0}
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    live_ref = str(body.get("live_line_ref") or "")
    sim_id = str(body.get("sim_drawing_id") or "")
    if not live_ref:
        line = resolve_preview_line(sess.preview, live_line_ref=None, sim_drawing_id=sim_id or None)
        live_ref = str(line.get("live_line_ref") or "")
        sim_id = str(line.get("sim_drawing_id") or sim_id)
    drag_id = str(body.get("drag_id") or body.get("overlay_id") or "") or None
    with entry_amend_timing_scope(drag_id=drag_id) as timing:
        if body.get("client_dispatch_mono_ms") is not None:
            timing.note_client_dispatch_mono_ms(float(body["client_dispatch_mono_ms"]))
        new_tr = str(body.get("trigger_price") or body.get("price") or "")
        line = resolve_preview_line(sess.preview, live_line_ref=live_ref, sim_drawing_id=sim_id or None)
        mapped_oid = str(body.get("order_id") or "") or None
        out = sess.execute_partial_tp_line_native_trigger_amend(
            line_ref=live_ref or str(line.get("live_line_ref") or ""),
            line=line,
            new_trigger=new_tr,
            existing_order_id=mapped_oid,
        )
        if isinstance(out, dict) and "timing" not in out:
            out["timing"] = timing.to_dict()
        doc = load_real_session(sym, sid) or {}
        rev = confirmed_partial_tp_trigger_revert(doc, line, live_ref)
        if not out.get("ok") and rev:
            out.setdefault("chart_rollback", True)
            out.setdefault("revert_price", rev)
        from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

        publish_after_live_real_handler_success(sym, sid, reason="live_real_partial_tp_amend", result=out)
        return out


def live_real_rehedge_amend(body: dict[str, Any]) -> dict[str, Any]:
    """Chart drag release for REAL Re-Hedge — native trigger amend (gated, default off)."""
    from .hlm_entry_amend_timing_v1 import entry_amend_timing_scope
    from .hlm_live_rehedge_amend_preflight_v1 import confirmed_rehedge_trigger_revert
    from .hlm_live_rehedge_validation_v1 import find_rehedge_preview_line
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    if not real_session_active(sym, sid):
        return {"ok": False, "reason": "no_real_session", "actual_exchange_writes": 0}
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    preview_doc = load_preview(sym, sid, root=resolve_live_preview_dir())
    live_ref = str(body.get("live_line_ref") or "")
    line = find_rehedge_preview_line(preview_doc) or {}
    if live_ref:
        line = dict(line)
        line["live_line_ref"] = live_ref
    drag_id = str(body.get("drag_id") or body.get("overlay_id") or "") or None
    with entry_amend_timing_scope(drag_id=drag_id) as timing:
        if body.get("client_dispatch_mono_ms") is not None:
            timing.note_client_dispatch_mono_ms(float(body["client_dispatch_mono_ms"]))
        new_tr = str(body.get("trigger_price") or body.get("price") or "")
        doc = load_real_session(sym, sid) or {}
        mapped_oid = str(body.get("order_id") or "") or None
        out = sess.execute_rehedge_line_native_trigger_amend(
            line_ref=live_ref or str(line.get("live_line_ref") or ""),
            line=line,
            new_trigger=new_tr,
            existing_order_id=mapped_oid,
        )
        if isinstance(out, dict) and "timing" not in out:
            out["timing"] = timing.to_dict()
        rev = confirmed_rehedge_trigger_revert(doc, line, live_ref or str(line.get("live_line_ref") or ""))
        if not out.get("ok") and rev:
            out.setdefault("chart_rollback", True)
            out.setdefault("revert_price", rev)
        from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

        publish_after_live_real_handler_success(sym, sid, reason="live_real_rehedge_amend", result=out)
        return out


def live_real_close_rest_amend(body: dict[str, Any]) -> dict[str, Any]:
    """Chart drag release for REAL Close Rest — native trigger amend (gated, default off)."""
    from .hlm_entry_amend_timing_v1 import entry_amend_timing_scope
    from .hlm_live_close_rest_amend_preflight_v1 import (
        confirmed_close_rest_trigger_revert,
        synthetic_close_rest_line,
    )
    from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
    from .hlm_live_real_store_v1 import load_real_session

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    if not real_session_active(sym, sid):
        return {"ok": False, "reason": "no_real_session", "actual_exchange_writes": 0}
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    live_ref = str(body.get("live_line_ref") or CLOSE_REST_AUTO_LINE_REF)
    drag_id = str(body.get("drag_id") or body.get("overlay_id") or "") or None
    with entry_amend_timing_scope(drag_id=drag_id) as timing:
        if body.get("client_dispatch_mono_ms") is not None:
            timing.note_client_dispatch_mono_ms(float(body["client_dispatch_mono_ms"]))
        new_tr = str(body.get("trigger_price") or body.get("price") or "")
        doc = load_real_session(sym, sid) or {}
        line = synthetic_close_rest_line(doc, live_ref)
        mapped_oid = str(body.get("order_id") or "") or None
        out = sess.execute_close_rest_line_native_trigger_amend(
            line_ref=live_ref,
            line=line,
            new_trigger=new_tr,
            existing_order_id=mapped_oid,
        )
        if isinstance(out, dict) and "timing" not in out:
            out["timing"] = timing.to_dict()
        rev = confirmed_close_rest_trigger_revert(doc, line, live_ref)
        if not out.get("ok") and rev:
            out.setdefault("chart_rollback", True)
            out.setdefault("revert_price", rev)
        from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

        publish_after_live_real_handler_success(sym, sid, reason="live_real_close_rest_amend", result=out)
        return out


def live_real_exit_drag(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    leg = str(body.get("leg") or "")
    if leg not in ("long_tp", "short_sl"):
        raise HlmHedgeValidationError("invalid exit leg")
    if not real_session_active(sym, sid):
        return {"ok": False, "reason": "no_real_session", "actual_exchange_writes": 0}
    sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root())
    out = sess.execute_exit_drag(leg=leg, new_price=str(body.get("price") or body.get("trigger_price") or ""))
    from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

    publish_after_live_real_handler_success(sym, sid, reason="live_real_exit_drag", result=out)
    return out


def live_real_chart_clear(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_real_chart_sync_v1 import real_chart_clear

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    out = real_chart_clear(body, preview_root=preview_root())
    from .hlm_dashboard_state_events_v1 import publish_after_live_real_handler_success

    publish_after_live_real_handler_success(sym, sid, reason="live_real_chart_clear", result=out)
    return out


def live_real_audit_tail(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_real_audit_v1 import audit_log_path

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    path = audit_log_path(symbol=sym, live_setup_id=sid)
    lines: list[str] = []
    if path.is_file():
        try:
            text = path.read_text(encoding="utf-8")
            lines = [ln for ln in text.strip().split("\n") if ln][-int(body.get("tail") or 50) :]
        except OSError:
            pass
    return {"ok": True, "symbol": sym, "live_setup_id": sid, "path": str(path), "events": lines}


def live_real_preflight(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_preflight_v1 import build_real_preflight
    from .hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden

    require_live_preview_enabled()
    assert_p6_exchange_writes_forbidden()
    sym = str(body.get("symbol") or "").upper()
    return build_real_preflight(symbol=sym, planned_long_qty=body.get("planned_long_qty"))


def live_mock_start(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    assert_live_execution_locked()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    return sess.start_mock(body=body)


def live_mock_fill(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    assert_live_execution_locked()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    if body.get("mock_long_tp_fill"):
        return sess.fill_long_tp_trading_stop(price=str(body.get("fill_price") or ""))
    return sess.fill_order(
        str(body.get("order_id") or ""),
        price=body.get("fill_price"),
        qty=body.get("fill_qty"),
    )


def live_mock_drag_cr(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    assert_live_execution_locked()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    return sess.execute_hedge_line_cr(
        line_ref=str(body.get("live_line_ref") or "") or None,
        sim_drawing_id=str(body.get("sim_drawing_id") or "") or None,
        new_trigger=str(body.get("trigger_price") or ""),
        existing_order_id=str(body.get("order_id") or "") or None,
    )


def live_mock_exit_drag(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    assert_live_execution_locked()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    return sess.execute_exit_line_cr(
        leg=str(body.get("leg") or ""),
        new_price=str(body.get("price") or body.get("trigger_price") or ""),
        manual=body.get("manual", True) is not False,
    )


def live_mock_pause(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    return open_mock_session(sym, sid).pause_mock_worker()


def live_mock_resume(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    return open_mock_session(sym, sid).resume_mock_worker()


def live_mock_state(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_execution_store_v1 import load_session, resolve_mock_exec_dir
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    orders: list[dict[str, Any]] = []
    for oid, row in (sess.book.orders or {}).items():
        body_row = row.get("body") if isinstance(row.get("body"), dict) else {}
        orders.append(
            {
                "order_id": oid,
                "status": row.get("status"),
                "hedge_action": row.get("hedge_action"),
                "side": row.get("side"),
                "qty": row.get("qty") or body_row.get("qty"),
                "price": body_row.get("triggerPrice") or body_row.get("price"),
                "order_link_id": row.get("ws_order_link_id"),
            }
        )
    return {
        "ok": True,
        "mock_armed": True,
        "execution_locked": True,
        "session": load_session(sym, sid, root=resolve_mock_exec_dir()),
        "preview": load_preview(sym, sid, root=preview_root()),
        "book": sess.book.snapshot(),
        "mock_orders": orders,
        "trading_stops": {
            k: v for k, v in sess.book.trading_stops.items() if v.get("status") == "Active"
        },
        "emergency_lock": sess.emergency_lock,
        "mock_write_count": sess.book.mock_write_count,
        "actual_exchange_writes": 0,
    }


def live_mock_line_add(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    return sess.add_action_line(
        hedge_action=str(body.get("hedge_action") or ""),
        trigger_price=str(body.get("trigger_price") or ""),
        trigger_direction=str(body.get("trigger_direction") or "down"),
    )


def live_mock_line_delete(body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_live_gate_v1 import require_mock_execution_enabled
    from .hlm_live_mock_session_v1 import open_mock_session

    require_live_preview_enabled()
    require_mock_execution_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    sess = open_mock_session(sym, sid)
    return sess.delete_action_line(
        live_line_ref=str(body.get("live_line_ref") or ""),
        order_id=str(body.get("order_id") or "") or None,
    )