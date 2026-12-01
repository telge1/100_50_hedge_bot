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


def validate_preview_doc(preview: dict[str, Any] | None) -> dict[str, Any]:
    if not preview:
        return {"valid": False, "reasons": ["no_preview"], "ready_for_start": False}
    reasons: list[str] = []
    sym = str(preview.get("symbol") or "")
    if not sym:
        reasons.append("missing_symbol")
    strat = preview.get("strategy") or {}
    try:
        q = Decimal(str(strat.get("planned_long_qty") or "0"))
        if q <= 0:
            reasons.append("invalid_planned_long_qty")
    except (InvalidOperation, ValueError):
        reasons.append("invalid_planned_long_qty")
    lines = preview.get("action_lines") or []
    if not lines:
        reasons.append("no_action_lines")
    for line in lines:
        if not line.get("live_line_ref") or not line.get("sim_drawing_id"):
            reasons.append("incomplete_line_ref")
            break
    if preview.get("status") != "PREVIEW":
        reasons.append("status_not_preview")
    if not preview.get("execution_locked"):
        reasons.append("execution_not_locked")
    blockers = list(preview.get("safety_blockers") or [])
    valid = not reasons and preview.get("live_armed") is False
    return {
        "valid": valid,
        "reasons": reasons,
        "safety_blockers": blockers,
        "ready_for_start": False,
        "execution_locked": True,
        "live_armed": False,
        "readiness": preview.get("readiness"),
        "dynamic_exit_rules": DYNAMIC_EXIT_RULES,
    }


def live_prepare(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    assert_live_execution_locked()
    root = preview_root()
    return prepare_live_preview(session, body, preview_root=root)


def live_get(body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    if preview and not preview.get("prepared_orders"):
        rebuild_order_preparation(preview, body={})
        save_preview(preview, root=preview_root())
    validation = validate_preview_doc(preview)
    return {
        "ok": True,
        "symbol": sym,
        "live_setup_id": sid,
        "preview": preview,
        "validation": validation,
        "dynamic_exit_rules": DYNAMIC_EXIT_RULES,
    }


def live_validate(body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    validation = validate_preview_doc(preview)
    return {"ok": True, "symbol": sym, "live_setup_id": sid, **validation}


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
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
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


def live_drag(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    if not preview:
        raise HlmHedgeValidationError("no live preview")
    return preview_drag_update_price(session, preview, body, preview_root=preview_root())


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
    from .hlm_live_p6_real_gate_v1 import start_real_blocked_payload
    from .hlm_live_real_bridge_v1 import HlmLiveRealBridge

    require_live_preview_enabled()
    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    preview = load_preview(sym, sid, root=preview_root())
    validation = validate_preview_doc(preview)
    plan = None
    if preview and validation.get("valid"):
        plan = HlmLiveRealBridge(symbol=sym, live_setup_id=sid, preview=preview).plan_start(body)
    try:
        assert_live_execution_locked()
    except HlmLiveExecutionForbidden as exc:
        return start_real_blocked_payload(
            symbol=sym, setup_id=sid, preview_valid=validation["valid"], plan=plan
        ) | {"gate_error": str(exc)}
    return start_real_blocked_payload(
        symbol=sym, setup_id=sid, preview_valid=validation["valid"], plan=plan
    )


def live_status_payload() -> dict[str, Any]:
    from .hlm_live_gate_v1 import mock_execution_enabled
    from .hlm_live_p6_real_gate_v1 import real_execution_armed, real_user_armed, real_writes_enabled

    return {
        "ok": True,
        "live_preview_enabled": live_preview_enabled(),
        "mock_execution_enabled": mock_execution_enabled(),
        "execution_locked": True,
        "live_armed": False,
        "real_user_armed": real_user_armed(),
        "real_writes_enabled": real_writes_enabled(),
        "real_execution_armed": real_execution_armed(),
        "exchange_writes": 0,
        "actual_exchange_writes": 0,
    }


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
    return sess.fill_order(str(body.get("order_id") or ""), price=body.get("fill_price"))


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