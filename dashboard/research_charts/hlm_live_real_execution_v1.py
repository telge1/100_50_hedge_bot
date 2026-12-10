"""HLM LIVE REAL execution — canonical Bybit via fixed_cycle / orders_hlm_dev (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden, real_execution_armed
from .hlm_live_order_terminal_v1 import resolve_order_terminal
from .hlm_canonical_order_manager_v1 import audit_order_manager_capabilities, load_canonical_order_manager
from .hlm_central_order_ops_bridge_v1 import (
    central_ops_for_order_manager,
    dispatch_prepared_order,
    dispatch_trading_stop_prep,
    exchange_error_from_result,
)
from .hlm_order_ownership_v1 import BYBIT_ORDER_LINK_ID_MAX_LEN, order_belongs_to_setup
from order_engine.result import ExchangeCallResult


def _load_order_manager():
    """Canonical BybitOrderManager (fixed_cycle) + Manual Long Box credentials — Order Lab P6 pattern."""
    return load_canonical_order_manager(require_credentials=True)


def _is_hedge_conditional_body(body: dict[str, Any] | None) -> bool:
    from .hlm_live_hedge_conditional_confirm_v1 import _is_hedge_stop_market_body

    return _is_hedge_stop_market_body(body)


def _is_gtc_limit_entry_body(body: dict[str, Any] | None) -> bool:
    if not body:
        return False
    if bool(body.get("reduceOnly")):
        return False
    if body.get("triggerPrice") is not None or body.get("trigger_price") is not None:
        return False
    return str(body.get("orderType") or "").strip().lower() == "limit"


def _submit_out_from_central_result(
    result: ExchangeCallResult,
    *,
    om: Any,
    symbol: str,
    order_link_id: str | None,
    fallback_request_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .hlm_live_start_timing_v1 import current_start_timing

    oid = result.order_id
    req_body = dict(fallback_request_body or {})
    confirm: dict[str, Any] = {}
    if result.exchange_success:
        timing = current_start_timing()
        if timing:
            timing.mark("create_ack")
            timing.note_rest_write(1)
        if _is_gtc_limit_entry_body(req_body):
            from .hlm_live_entry_create_confirm_v1 import confirm_entry_limit_create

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
        elif _is_hedge_conditional_body(req_body):
            from .hlm_live_hedge_conditional_confirm_v1 import confirm_hedge_stop_market_create

            if timing:
                timing.mark("conditional_confirm_begin")
            confirm = confirm_hedge_stop_market_create(
                om,
                symbol=symbol,
                order_id=str(oid) if oid else None,
                order_link_id=order_link_id,
                expected_trigger=str(req_body.get("triggerPrice") or ""),
                expected_qty=str(req_body.get("qty") or "") or None,
            )
            if timing:
                timing.mark("conditional_confirm_end")
        else:
            if timing:
                timing.mark("terminal_wait_begin")
            confirm = _wait_for_order_terminal(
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
    if result.exchange_success and not ok_submit and writes > 0 and not _is_hedge_conditional_body(req_body):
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


def _canonical_place_unavailable_detail(om: Any) -> dict[str, Any]:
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


def _blocked_by_exchange_write_guard(operation: str) -> dict[str, Any] | None:
    from .hlm_exchange_write_guard_v1 import HlmExchangeWriteForbidden, assert_hlm_exchange_write_allowed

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


def _wait_for_order_terminal(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    return resolve_order_terminal(
        order_manager,
        symbol=symbol.upper(),
        order_id=order_id,
        order_link_id=order_link_id,
        timeout=timeout,
    )


class HlmLiveRealExecutor:
    """Submit/cancel/reconcile — fails closed unless dual REAL consent env flags set."""

    def __init__(self, *, order_manager: Any | None = None) -> None:
        self._om = order_manager

    def _om_or_load(self) -> Any:
        assert_p6_exchange_writes_forbidden()
        if self._om is not None:
            from .hlm_execution_trace_v1 import maybe_wrap_order_manager_for_trace

            return maybe_wrap_order_manager_for_trace(self._om)
        from .hlm_execution_trace_v1 import maybe_wrap_order_manager_for_trace

        return maybe_wrap_order_manager_for_trace(_load_order_manager())

    @staticmethod
    def build_place_request(prep: dict[str, Any], *, setup_id: str) -> dict[str, Any]:
        link = str(prep.get("order_link_id") or "")
        if link and not order_belongs_to_setup(link, setup_id):
            return {"ok": False, "blocked": True, "reason": "foreign_order_link"}
        if link and len(link) > BYBIT_ORDER_LINK_ID_MAX_LEN:
            return {
                "ok": False,
                "blocked": True,
                "reason": "order_link_id_too_long",
                "order_link_id_len": len(link),
                "order_link_id_max": BYBIT_ORDER_LINK_ID_MAX_LEN,
            }
        body = dict(prep.get("body") or {})
        return {
            "ok": bool(prep.get("ok")),
            "order_link_id": link,
            "body": body,
            "endpoint": "POST /v5/order/create",
            "reconcile_after": True,
        }

    def submit_prepared_order(self, prep: dict[str, Any], *, symbol: str, setup_id: str) -> dict[str, Any]:
        """Place conditional/main order via canonical order manager."""
        guard = _blocked_by_exchange_write_guard("submit_prepared_order")
        if guard:
            return guard
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "request": self.build_place_request(prep, setup_id=setup_id),
                "actual_exchange_writes": 0,
            }
        req = self.build_place_request(prep, setup_id=setup_id)
        if not req.get("ok") or req.get("blocked"):
            return {**req, "actual_exchange_writes": 0}
        try:
            from .hlm_execution_trace_v1 import bind_trace_context, trace_order_pipeline_stage

            bind_trace_context(symbol=symbol.upper(), live_setup_id=f"{setup_id}-live")
            trace_order_pipeline_stage(
                stage="order_engine",
                event_type="order_plan",
                payload={
                    "prep": prep,
                    "request": req,
                    "transform_notes": prep.get("transform_notes"),
                },
            )
        except Exception:
            pass
        om = self._om_or_load()
        caps = audit_order_manager_capabilities(om)
        if not caps.get("is_canonical_class"):
            return _canonical_place_unavailable_detail(om)
        ops = central_ops_for_order_manager(om)
        result = dispatch_prepared_order(
            ops,
            prep=prep,
            symbol=symbol,
            order_link_id=str(req.get("order_link_id") or ""),
        )
        return _submit_out_from_central_result(
            result,
            om=om,
            symbol=symbol,
            order_link_id=req.get("order_link_id"),
            fallback_request_body=req["body"],
        )

    def cancel_setup_order(
        self,
        *,
        symbol: str,
        setup_id: str,
        order_id: str | None,
        order_link_id: str | None,
    ) -> dict[str, Any]:
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "actual_exchange_writes": 0,
            }
        link = str(order_link_id or "")
        if link and not order_belongs_to_setup(link, setup_id):
            return {"ok": False, "blocked": True, "reason": "foreign_order", "actual_exchange_writes": 0}
        om = self._om_or_load()
        ok = False
        if order_id:
            ops = central_ops_for_order_manager(om)
            cancel_res = ops.cancel_order(symbol=symbol.upper(), order_id=str(order_id))
            ok = bool(cancel_res.exchange_success)
        elif link:
            ok = bool(
                om.cancel_order_by_link(
                    symbol=symbol.upper(),
                    order_link_id=link,
                    category="linear",
                )
                if hasattr(om, "cancel_order_by_link")
                else False
            )
        terminal = _wait_for_order_terminal(
            om,
            symbol=symbol,
            order_id=order_id,
            order_link_id=order_link_id,
            timeout=12.0,
        )
        out = {
            "ok": ok and bool(terminal.get("terminal_confirmed")),
            "cancel_ack": ok,
            "terminal_confirmed": bool(terminal.get("terminal_confirmed")),
            "terminal_resolution": terminal,
            "terminal": terminal,
            "actual_exchange_writes": 1 if ok else 0,
        }
        try:
            from .hlm_execution_trace_v1 import trace_order_confirmation_result

            trace_order_confirmation_result(
                operation="cancel",
                symbol=symbol,
                result={**terminal, "terminal_confirmed": out["terminal_confirmed"], "ok": out["ok"]},
                order_id=order_id,
                order_link_id=order_link_id,
                live_setup_id=f"{setup_id}-live",
                source="cancel_setup_order",
            )
        except Exception:
            pass
        return out

    def cancel_obsolete_partial_tp(
        self,
        *,
        symbol: str,
        setup_id: str,
        order_id: str | None = None,
        order_link_id: str | None = None,
    ) -> dict[str, Any]:
        """Cancel hedge_close_25 sibling: conditional order id and/or clear short partial TP."""
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "actual_exchange_writes": 0,
            }
        sym = symbol.upper()
        writes = 0
        cancel_out: dict[str, Any] = {"ok": False, "terminal_confirmed": False}
        if order_id:
            cancel_out = self.cancel_setup_order(
                symbol=sym,
                setup_id=setup_id,
                order_id=str(order_id),
                order_link_id=order_link_id,
            )
            if cancel_out.get("terminal_confirmed"):
                return {**cancel_out, "method": "conditional_order_cancel"}
            writes += int(cancel_out.get("actual_exchange_writes") or 0)
        om = self._om_or_load()
        cleared = False
        if hasattr(om, "clear_short_take_profit"):
            try:
                raw = om.clear_short_take_profit(symbol=sym, position_idx=2)
                cleared = bool(raw and (raw.get("retCode") == 0 if isinstance(raw, dict) else raw))
                if cleared:
                    writes = max(writes, 1)
            except Exception:
                cleared = False
        terminal = bool(cancel_out.get("terminal_confirmed") or cleared)
        return {
            "ok": terminal,
            "terminal_confirmed": terminal,
            "actual_exchange_writes": writes,
            "method": "trading_stop_clear" if cleared else "conditional_order_cancel",
            "clear_short_tp": cleared,
        }

    def submit_entry_limit_amend(
        self,
        *,
        symbol: str,
        order_id: str,
        price: str,
        order_link_id: str | None = None,
        expected_qty: str | None = None,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """POST /v5/order/amend — price only (canonical CentralOrderOperations)."""
        guard = _blocked_by_exchange_write_guard("entry_limit_amend")
        if guard:
            return guard
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "actual_exchange_writes": 0,
            }
        oid = str(order_id or "").strip()
        if not oid:
            return {"ok": False, "error": "order_id_required", "actual_exchange_writes": 0}
        om = self._om_or_load()
        caps = audit_order_manager_capabilities(om)
        if not caps.get("is_canonical_class"):
            return _canonical_place_unavailable_detail(om)
        ops = central_ops_for_order_manager(om)
        result = ops.amend_order(symbol=symbol.upper(), order_id=oid, price=str(price))
        writes = 1 if result.exchange_success else 0
        from .hlm_entry_amend_timing_v1 import current_timing

        timing = current_timing()
        if timing and result.exchange_success:
            timing.note_rest_write(writes)
            timing.note_ack()
        out: dict[str, Any] = {
            "ok": bool(result.exchange_success),
            "exchange_success": result.exchange_success,
            "ret_code": result.ret_code,
            "ret_msg": result.ret_msg,
            "request_body": result.request_body,
            "request_json": result.request_json,
            "placed": result.raw,
            "central_ops": result.to_dict(),
            "engine": "order_engine.CentralOrderOperations",
            "canonical_function": result.canonical_function,
            "order_id": oid,
            "actual_exchange_writes": writes,
        }
        err = exchange_error_from_result(result)
        if err and writes <= 0:
            out["exchange_error"] = err
        elif not result.exchange_success:
            out["exchange_error"] = err or {"message": "exchange_amend_failed"}
        if result.exchange_success:
            from .hlm_live_entry_amend_confirm_v1 import confirm_entry_limit_amend

            confirm = confirm_entry_limit_amend(
                om,
                symbol=symbol,
                order_id=oid,
                order_link_id=order_link_id,
                expected_price=str(price),
                expected_qty=expected_qty,
                open_orders=open_orders,
            )
            out["confirm"] = confirm
            out["price_confirmed"] = bool(confirm.get("price_confirmed"))
            if confirm.get("price_confirmed"):
                out["ok"] = True
            elif confirm.get("filled_during_amend"):
                out["ok"] = False
                out["status"] = "ORDER_FILLED_DURING_AMEND"
                out["needs_reconcile"] = True
            elif confirm.get("cancelled_during_amend"):
                out["ok"] = False
                out["status"] = "UNKNOWN_RECONCILIATION_REQUIRED"
                out["needs_reconcile"] = True
            else:
                out["ok"] = False
                out["status"] = confirm.get("status") or "UNKNOWN_RECONCILIATION_REQUIRED"
                out["needs_reconcile"] = True
        return out

    def submit_hedge_conditional_trigger_amend(
        self,
        *,
        symbol: str,
        order_id: str,
        trigger_price: str,
        order_link_id: str | None = None,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """POST /v5/order/amend — triggerPrice only for untriggered conditional (COLS V1)."""
        guard = _blocked_by_exchange_write_guard("hedge_conditional_trigger_amend")
        if guard:
            return guard
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "actual_exchange_writes": 0,
            }
        oid = str(order_id or "").strip()
        if not oid:
            return {"ok": False, "error": "order_id_required", "actual_exchange_writes": 0}
        om = self._om_or_load()
        caps = audit_order_manager_capabilities(om)
        if not caps.get("is_canonical_class"):
            return _canonical_place_unavailable_detail(om)
        ops = central_ops_for_order_manager(om)
        result = ops.amend_order(
            symbol=symbol.upper(),
            order_id=oid,
            trigger_price=str(trigger_price),
        )
        writes = 1 if result.exchange_success else 0
        out: dict[str, Any] = {
            "ok": bool(result.exchange_success),
            "exchange_success": result.exchange_success,
            "ret_code": result.ret_code,
            "ret_msg": result.ret_msg,
            "request_body": result.request_body,
            "central_ops": result.to_dict(),
            "engine": "order_engine.CentralOrderOperations",
            "order_id": oid,
            "actual_exchange_writes": writes,
            "amend_kind": "hedge_trigger_price",
        }
        if not result.exchange_success:
            err = exchange_error_from_result(result)
            out["exchange_error"] = err or {"message": "exchange_trigger_amend_failed"}
            out["needs_reconcile"] = True
            if int(result.ret_code or 0) == 110001:
                out["reason"] = "order_not_exists_or_terminal"
                out["chart_rollback"] = True
            return out
        from .hlm_live_hedge_trigger_amend_confirm_v1 import confirm_hedge_conditional_trigger_amend

        confirm = confirm_hedge_conditional_trigger_amend(
            om,
            symbol=symbol,
            order_id=oid,
            expected_trigger=str(trigger_price),
            open_orders=open_orders,
        )
        out["confirm"] = confirm
        out["ok"] = bool(confirm.get("confirmed"))
        if not confirm.get("confirmed"):
            out["needs_reconcile"] = True
        return out

    def submit_hedge_conditional_qty_amend(
        self,
        *,
        symbol: str,
        order_id: str,
        qty: str,
        order_link_id: str | None = None,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """POST /v5/order/amend — qty only for untriggered conditional (Re-Hedge V1)."""
        guard = _blocked_by_exchange_write_guard("hedge_conditional_qty_amend")
        if guard:
            return guard
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "actual_exchange_writes": 0,
            }
        oid = str(order_id or "").strip()
        if not oid:
            return {"ok": False, "error": "order_id_required", "actual_exchange_writes": 0}
        om = self._om_or_load()
        caps = audit_order_manager_capabilities(om)
        if not caps.get("is_canonical_class"):
            return _canonical_place_unavailable_detail(om)
        ops = central_ops_for_order_manager(om)
        result = ops.amend_order(symbol=symbol.upper(), order_id=oid, qty=str(qty))
        writes = 1 if result.exchange_success else 0
        out: dict[str, Any] = {
            "ok": bool(result.exchange_success),
            "exchange_success": result.exchange_success,
            "ret_code": result.ret_code,
            "ret_msg": result.ret_msg,
            "request_body": result.request_body,
            "central_ops": result.to_dict(),
            "engine": "order_engine.CentralOrderOperations",
            "order_id": oid,
            "actual_exchange_writes": writes,
            "amend_kind": "hedge_qty_only",
        }
        if not result.exchange_success:
            err = exchange_error_from_result(result)
            out["exchange_error"] = err or {"message": "exchange_qty_amend_failed"}
            out["needs_reconcile"] = True
            if str(result.ret_msg or "").lower().find("unknown") >= 0:
                out["exchange_status_unknown"] = True
            return out
        from .hlm_live_rehedge_confirm_v1 import confirm_hedge_conditional_qty_amend

        confirm = confirm_hedge_conditional_qty_amend(
            om,
            symbol=symbol,
            order_id=oid,
            expected_qty=str(qty),
            open_orders=open_orders,
        )
        out["confirm"] = confirm
        out["ok"] = bool(confirm.get("confirmed"))
        if not confirm.get("confirmed"):
            out["needs_reconcile"] = True
            out["exchange_status_unknown"] = confirm.get("reason") == "qty_confirm_timeout"
        return out

    def reconcile_positions(self, *, symbol: str) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        om = self._om_or_load()
        from .hlm_positions_read_v1 import read_positions_for_symbol

        sym = symbol.upper()
        positions_read = read_positions_for_symbol(om, symbol=sym, category="linear")
        if not positions_read.get("ok"):
            out: dict[str, Any] = {
                "ok": False,
                "reason": str(positions_read.get("reason") or positions_read.get("transport_status") or "read_failed"),
                "positions": None,
                "positions_read": positions_read,
                "actual_exchange_writes": 0,
            }
        else:
            raw_payload = positions_read.get("positions")
            if isinstance(raw_payload, dict):
                positions = raw_payload
            else:
                raw_list = list(raw_payload or [])
            from .hlm_positions_read_v1 import _om_overrides

            if isinstance(raw_payload, dict):
                pass
            elif getattr(om, "hlm_test_positions_double", False) and _om_overrides(
                "fetch_positions_direct", om
            ):
                long_rows: list[dict[str, Any]] = []
                short_rows: list[dict[str, Any]] = []
                for row in raw_list:
                    info = row.get("info") if isinstance(row, dict) else row
                    if not isinstance(info, dict):
                        info = row if isinstance(row, dict) else {}
                    try:
                        idx = int(info.get("positionIdx") or 0)
                    except (TypeError, ValueError):
                        continue
                    norm = {
                        "symbol": sym,
                        "positionIdx": idx,
                        "size": info.get("size"),
                        "avgPrice": info.get("avgPrice"),
                        "side": info.get("side"),
                    }
                    if idx == 1:
                        long_rows.append(norm)
                    elif idx == 2:
                        short_rows.append(norm)
                positions = {"ok": True, "symbol": sym, "long": long_rows, "short": short_rows}
            else:
                positions = raw_list
            out = {
                "ok": True,
                "positions": positions,
                "positions_read": positions_read,
                "actual_exchange_writes": 0,
            }
        try:
            from .hlm_execution_trace_v1 import trace_reconcile_positions_outcome

            positions = out.get("positions")
            long_count = 0
            short_count = 0
            if isinstance(positions, dict):
                long_count = len(positions.get("long") or [])
                short_count = len(positions.get("short") or [])
            elif isinstance(positions, list):
                long_count = len(positions)
            trace_reconcile_positions_outcome(
                symbol=symbol,
                outcome={
                    "ok": out.get("ok"),
                    "via_positions_read_v1": True,
                    "transport_status": (positions_read or {}).get("transport_status"),
                    "data_validity": (positions_read or {}).get("data_validity"),
                    "positions_shape": type(positions).__name__ if positions is not None else "none",
                    "long_row_count": long_count,
                    "short_row_count": short_count,
                    "empty_positions": bool(out.get("ok")) and long_count == 0 and short_count == 0,
                    "positions_preview": positions if isinstance(positions, dict) else {"list_len": long_count},
                },
            )
        except Exception:
            pass
        return out

    def recover_long_exit_evidence_for_hlm(
        self,
        *,
        symbol: str,
        live_setup_id: str,
        trade_generation: int | str | None = None,
        session_doc: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """REST execution/order history recovery for missed WS long exit (read-only)."""
        from .hlm_long_exit_rest_recovery_v1 import recover_long_exit_evidence_for_hlm_executor

        return recover_long_exit_evidence_for_hlm_executor(
            self,
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            session_doc=session_doc,
        )

    def clear_obsolete_short_sl(self, *, symbol: str) -> dict[str, Any]:
        """Clear short SL trading-stop when short exposure is flat (BE lifecycle)."""
        if not real_execution_armed():
            return {"ok": True, "prepare_only": True, "actual_exchange_writes": 0}
        guard = _blocked_by_exchange_write_guard("clear_obsolete_short_sl")
        if guard:
            return guard
        sym = symbol.upper()
        om = self._om_or_load()
        cleared = False
        if hasattr(om, "clear_short_stop_loss"):
            try:
                raw = om.clear_short_stop_loss(symbol=sym, position_idx=2)
                cleared = bool(raw and (raw.get("retCode") == 0 if isinstance(raw, dict) else raw))
            except Exception:
                cleared = False
        return {
            "ok": cleared,
            "terminal_confirmed": cleared,
            "actual_exchange_writes": 1 if cleared else 0,
            "method": "clear_short_stop_loss",
        }

    def submit_trading_stop_prep(self, prep: dict[str, Any], *, symbol: str, setup_id: str) -> dict[str, Any]:
        """POST /v5/position/trading-stop via canonical OM (Full TP/SL)."""
        guard = _blocked_by_exchange_write_guard("submit_trading_stop_prep")
        if guard:
            return guard
        if not real_execution_armed():
            return {
                "ok": False,
                "blocked": True,
                "reason": "real_execution_locked",
                "prepare": prep,
                "actual_exchange_writes": 0,
            }
        place = prep
        if isinstance(prep.get("replace_plan"), dict):
            place = prep["replace_plan"]
        if not place.get("ok"):
            return {"ok": False, "error": place.get("error") or "prepare_invalid", "actual_exchange_writes": 0}
        om = self._om_or_load()
        ops = central_ops_for_order_manager(om)
        result = dispatch_trading_stop_prep(ops, prep=place, symbol=symbol)
        out = _submit_out_from_central_result(
            result,
            om=om,
            symbol=symbol,
            order_link_id=None,
            fallback_request_body=dict((place.get("body") or {})),
        )
        return {
            **out,
            "leg": place.get("leg") or prep.get("leg"),
            "confirm": {"order_status": "Submitted" if result.exchange_success else None},
        }

    def execute_exit_drag(
        self,
        *,
        symbol: str,
        setup_id: str,
        leg: str,
        new_price: "Decimal",
        long_qty: Decimal,
        short_qty: Decimal,
    ) -> dict[str, Any]:
        from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop

        if leg == "long_tp":
            place = build_e1_full_long_tp_trading_stop(
                symbol=symbol.upper(), setup_id=setup_id, take_profit=new_price
            )
        elif leg == "short_sl":
            place = build_e2_full_short_sl_trading_stop(
                symbol=symbol.upper(),
                setup_id=setup_id,
                short_qty=short_qty,
                stop_loss=new_price,
            )
        else:
            place = {"ok": False, "error": "unsupported_leg"}
        if place.get("ok"):
            return self.submit_trading_stop_prep(place, symbol=symbol, setup_id=setup_id) | {
                "cancel_replace_plan": {"ok": True, "direct_trading_stop_amend": True, "replace_plan": place}
            }

        from .hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare

        ctx = CancelReplaceContext(
            leg=leg,  # type: ignore[arg-type]
            symbol=symbol.upper(),
            setup_id=setup_id,
            target_price=new_price,
            long_qty=long_qty,
            short_qty=short_qty,
            existing_order_id=None,
            order_link_id=None,
            order_status=None,
        )
        plan = run_cancel_replace_prepare(ctx)
        rep = plan.get("replace_plan") if isinstance(plan.get("replace_plan"), dict) else plan
        return self.submit_trading_stop_prep(rep or plan, symbol=symbol, setup_id=setup_id) | {"cancel_replace_plan": plan}

    def submit_dl007_remainder_close(
        self,
        plan: dict[str, Any],
        *,
        symbol: str,
        setup_id: str,
    ) -> dict[str, Any]:
        """Reduce-only market for DL-007 short/long remainder (REAL gate)."""
        if plan.get("status") != "ARMED":
            return {"ok": False, "plan": plan, "actual_exchange_writes": 0}
        guard = _blocked_by_exchange_write_guard("submit_dl007_remainder_close")
        if guard:
            return guard
        if not real_execution_armed():
            return {
                "ok": True,
                "prepare_only": True,
                "plan": plan,
                "actual_exchange_writes": 0,
            }
        cp = plan.get("close_plan") or {}
        side = str(cp.get("side") or "Buy")
        qty = float(cp.get("qty") or 0)
        position_idx = int(cp.get("positionIdx") or 2)
        link = str(cp.get("order_link_id") or "")
        if link and not order_belongs_to_setup(link, setup_id):
            return {"ok": False, "blocked": True, "reason": "foreign_order_link", "actual_exchange_writes": 0}
        om = self._om_or_load()
        prep = {
            "ok": True,
            "order_link_id": link,
            "body": {
                "side": side,
                "qty": str(qty),
                "orderType": "Market",
                "positionIdx": position_idx,
                "reduceOnly": True,
            },
        }
        ops = central_ops_for_order_manager(om)
        result = dispatch_prepared_order(ops, prep=prep, symbol=symbol, order_link_id=link)
        out = _submit_out_from_central_result(result, om=om, symbol=symbol, order_link_id=link or None)
        return {**out, "plan": plan}