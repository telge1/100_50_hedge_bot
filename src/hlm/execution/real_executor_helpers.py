"""REAL executor helpers — submit outcomes, guards, terminal wait (599d08ef parity)."""

from __future__ import annotations

from typing import Any

from hlm.safety.exchange_write_guard import HlmExchangeWriteForbidden, assert_hlm_exchange_write_allowed
from order_engine.result import ExchangeCallResult

from .canonical_order_ops_bridge import exchange_error_from_result
from hlm.execution.order_confirm.hedge_create import (
    _is_hedge_stop_market_body,
    confirm_hedge_stop_market_create,
)
from hlm.execution.order_confirm.entry_create import confirm_entry_limit_create
from hlm.reconciliation.order_terminal_polling import resolve_order_terminal
from .execution_runtime_ports import execution_runtime_ports
from .real_executor_ports import _extra, audit_order_manager_capabilities, optional_extra


def load_order_manager_for_executor():
    """Canonical OM for REAL executor paths (credential scope via runtime ports)."""
    return _extra("load_canonical_order_manager")(require_credentials=True)


def is_hedge_conditional_body(body: dict[str, Any] | None) -> bool:
    return bool(_is_hedge_stop_market_body(body))


def is_gtc_limit_entry_body(body: dict[str, Any] | None) -> bool:
    if not body:
        return False
    if bool(body.get("reduceOnly")):
        return False
    if body.get("triggerPrice") is not None or body.get("trigger_price") is not None:
        return False
    return str(body.get("orderType") or "").strip().lower() == "limit"


def submit_out_from_central_result(
    result: ExchangeCallResult,
    *,
    om: Any,
    symbol: str,
    order_link_id: str | None,
    fallback_request_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    current_start_timing = optional_extra("current_start_timing")
    timing = current_start_timing() if current_start_timing else None

    oid = result.order_id
    req_body = dict(fallback_request_body or {})
    confirm: dict[str, Any] = {}
    if result.exchange_success:
        if timing:
            timing.mark("create_ack")
            timing.note_rest_write(1)
        if is_gtc_limit_entry_body(req_body):
            if timing:
                timing.mark("order_confirm_begin")
            confirm = confirm_entry_limit_create(
                om,
                symbol=symbol,
                order_id=str(oid) if oid else None,
                order_link_id=order_link_id,
                expected_price=str(req_body.get("price") or ""),
                expected_qty=str(req_body.get("qty") or "") or None,
                expected_side=str(req_body.get("side") or "Buy"),
                expected_position_idx=int(req_body.get("positionIdx") or req_body.get("position_idx") or 1),
            )
            if timing:
                timing.mark("order_confirm_end")
        elif is_hedge_conditional_body(req_body):
            if timing:
                timing.mark("conditional_confirm_begin")
            confirm = confirm_hedge_stop_market_create(
                om,
                symbol=symbol,
                order_id=str(oid) if oid else None,
                order_link_id=order_link_id,
                expected_trigger=str(req_body.get("triggerPrice") or ""),
                expected_qty=str(req_body.get("qty") or "") or None,
                expected_side=str(req_body.get("side") or "") or None,
                expected_position_idx=int(req_body.get("positionIdx") or req_body.get("position_idx") or 0) or None,
                expected_reduce_only=req_body.get("reduceOnly") in (True, "true", "True", 1),
            )
            if timing:
                timing.mark("conditional_confirm_end")
        else:
            if timing:
                timing.mark("terminal_wait_begin")
            confirm = wait_for_order_terminal(
                om,
                symbol=symbol,
                order_id=str(oid) if oid else None,
                order_link_id=order_link_id,
            )
            if timing:
                timing.mark("terminal_wait_end")
    writes = 1 if result.exchange_success else 0
    ok_submit = bool(result.exchange_success) and (
        confirm.get("ok") or (confirm.get("create_confirmed") and confirm.get("conditional_confirmed"))
    )
    if result.exchange_success and not ok_submit and writes > 0 and not is_hedge_conditional_body(req_body):
        ok_submit = True
    out: dict[str, Any] = {
        "ok": ok_submit,
        "placed": result.raw,
        "confirm": confirm,
        "request_body": result.request_body or fallback_request_body,
        "request_json": result.request_json,
        "actual_exchange_writes": writes,
        "central_ops": result.to_dict(),
        "engine": "order_engine.CentralOrderOperations",
        "canonical_function": result.canonical_function,
        "exchange_success": result.exchange_success,
        "ret_code": result.ret_code,
        "ret_msg": result.ret_msg,
        "order_id": oid,
    }
    err = exchange_error_from_result(result)
    if err and writes <= 0:
        out["exchange_error"] = err
    elif not result.exchange_success:
        out["exchange_error"] = err or {"message": "exchange_create_failed"}
    return out


def canonical_place_unavailable_detail(om: Any) -> dict[str, Any]:
    caps = audit_order_manager_capabilities(om)
    return {
        "ok": False,
        "error": "canonical_place_unavailable",
        "reason": "canonical_place_unavailable",
        "manager_class": caps.get("manager_class"),
        "missing_required_methods": caps.get("missing_required_methods"),
        "is_legacy_vendor_class": caps.get("is_legacy_vendor_class"),
        "canonical_class_expected": caps.get("canonical_class_expected"),
        "actual_exchange_writes": 0,
    }


def blocked_by_exchange_write_guard(operation: str) -> dict[str, Any] | None:
    try:
        assert_hlm_exchange_write_allowed(operation=operation)
    except HlmExchangeWriteForbidden as exc:
        return {
            "ok": False,
            "blocked": True,
            "reason": "exchange_write_guard",
            "guard_message": str(exc),
            "actual_exchange_writes": 0,
        }
    return None


def wait_for_order_terminal(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    hook = optional_extra("executor_wait_for_order_terminal")
    if hook is not None:
        return hook(
            order_manager,
            symbol=symbol,
            order_id=order_id,
            order_link_id=order_link_id,
            timeout=timeout,
        )
    return resolve_order_terminal(
        order_manager,
        symbol=symbol.upper(),
        order_id=order_id,
        order_link_id=order_link_id,
        timeout=timeout,
    )


def trace_optional(hook_name: str, **kwargs: Any) -> None:
    hook = execution_runtime_ports().extras.get(hook_name)
    if hook is None:
        return
    try:
        hook(**kwargs)
    except Exception:
        pass


__all__ = [
    "blocked_by_exchange_write_guard",
    "canonical_place_unavailable_detail",
    "is_gtc_limit_entry_body",
    "is_hedge_conditional_body",
    "load_order_manager_for_executor",
    "submit_out_from_central_result",
    "trace_optional",
    "wait_for_order_terminal",
]