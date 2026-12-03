"""HLM LIVE REAL execution — canonical Bybit via fixed_cycle / orders_hlm_dev (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden, real_execution_armed
from .hlm_live_entry_submit_v1 import sanitize_exchange_error
from .hlm_order_ownership_v1 import BYBIT_ORDER_LINK_ID_MAX_LEN, order_belongs_to_setup


def _load_order_manager():
    """Manual Long Box credentials from production pools tree (sandbox when HLM_DEV_MODE)."""
    with hlm_dev.manual_box_credentials_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.config import load_settings
        from research.manual_long_box_live_sync_v1.order_settings.credentials import build_order_manager

        settings = load_settings()
        return build_order_manager(settings, require_armed=False)


def _wait_for_order_terminal(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    with hlm_dev.canonical_research_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.reconcile import wait_for_order_rest

        row, reason = wait_for_order_rest(
            order_manager,
            symbol.upper(),
            order_id=order_id,
            order_link_id=order_link_id,
            timeout=timeout,
        )
        if row is None:
            return {"ok": False, "reason": reason or "unknown", "terminal": None}
        return {
            "ok": True,
            "order_status": row.order_status,
            "order_id": row.order_id,
            "order_link_id": row.order_link_id,
            "terminal": row.order_status in ("Filled", "Cancelled", "Rejected", "Deactivated"),
            "confirmed": row,
        }


class HlmLiveRealExecutor:
    """Submit/cancel/reconcile — fails closed unless dual REAL consent env flags set."""

    def __init__(self, *, order_manager: Any | None = None) -> None:
        self._om = order_manager

    def _om_or_load(self) -> Any:
        assert_p6_exchange_writes_forbidden()
        if self._om is not None:
            return self._om
        return _load_order_manager()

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
        om = self._om_or_load()
        body = req["body"]
        side = str(body.get("side") or "Buy")
        qty = float(body.get("qty") or 0)
        position_idx = int(body.get("positionIdx") or body.get("position_idx") or 1)
        trigger = body.get("triggerPrice") or body.get("price")
        order_type = str(body.get("orderType") or "Market").lower()
        placed: Any = None
        trigger_px = body.get("triggerPrice") or body.get("trigger_price")
        trig_dir = body.get("triggerDirection") or body.get("trigger_direction")
        tif = str(body.get("timeInForce") or "GTC")
        if trigger_px is not None and hasattr(om, "place_limit_order"):
            from fixed_cycle_hedge_bot.order_manager import OrderPayload

            placed = om.place_limit_order(
                OrderPayload(
                    category="linear",
                    symbol=symbol.upper(),
                    side=side,
                    order_type=str(body.get("orderType") or "Market"),
                    qty=qty,
                    price=float(body.get("price")) if body.get("price") is not None else None,
                    position_idx=position_idx,
                    order_link_id=req.get("order_link_id"),
                    reduce_only=bool(body.get("reduceOnly")),
                    trigger_price=float(trigger_px),
                    trigger_direction=int(trig_dir) if trig_dir is not None else None,
                    trigger_by=str(body.get("triggerBy") or "LastPrice"),
                    close_on_trigger=bool(body.get("closeOnTrigger")),
                    time_in_force=tif,
                )
            )
        elif order_type == "market" and hasattr(om, "place_market_order"):
            placed = om.place_market_order(
                symbol=symbol.upper(),
                side=side,
                qty=qty,
                position_idx=position_idx,
                category="linear",
                order_link_id=req.get("order_link_id"),
            )
        elif hasattr(om, "place_limit_order"):
            from fixed_cycle_hedge_bot.order_manager import OrderPayload

            placed = om.place_limit_order(
                OrderPayload(
                    category="linear",
                    symbol=symbol.upper(),
                    side=side,
                    order_type=str(body.get("orderType") or "Limit"),
                    qty=qty,
                    price=float(trigger) if trigger is not None else 0.0,
                    position_idx=position_idx,
                    order_link_id=req.get("order_link_id"),
                    reduce_only=bool(body.get("reduceOnly")),
                    time_in_force=tif,
                )
            )
        else:
            return {"ok": False, "error": "canonical_place_unavailable", "actual_exchange_writes": 0}
        exchange_error = sanitize_exchange_error(getattr(om, "last_post_error", None))
        oid = None
        if isinstance(placed, dict):
            rid = placed.get("result") or {}
            if isinstance(rid, dict):
                oid = rid.get("orderId") or rid.get("order_id")
            oid = oid or placed.get("orderId") or placed.get("order_id")
        confirm = _wait_for_order_terminal(
            om,
            symbol=symbol,
            order_id=str(oid) if oid else None,
            order_link_id=req.get("order_link_id"),
        )
        writes = 1 if placed else 0
        ok_submit = bool(placed) and (confirm.get("ok") or writes > 0)
        out: dict[str, Any] = {
            "ok": ok_submit,
            "placed": placed,
            "confirm": confirm,
            "request_body": body,
            "actual_exchange_writes": writes,
        }
        if exchange_error and writes <= 0:
            out["exchange_error"] = exchange_error
        elif not placed:
            out["exchange_error"] = exchange_error or {"message": "exchange_create_failed"}
        return out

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
            ok = bool(om.cancel_order(str(order_id), symbol=symbol.upper(), category="linear"))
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
        confirm = _wait_for_order_terminal(
            om,
            symbol=symbol,
            order_id=order_id,
            order_link_id=order_link_id,
        )
        return {
            "ok": ok,
            "cancel_ack": ok,
            "terminal": confirm,
            "actual_exchange_writes": 1 if ok else 0,
        }

    def reconcile_positions(self, *, symbol: str) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        om = self._om_or_load()
        if hasattr(om, "fetch_positions_direct"):
            raw = om.fetch_positions_direct(symbol=symbol.upper()) or []
            long_rows: list[dict[str, Any]] = []
            short_rows: list[dict[str, Any]] = []
            for row in raw:
                info = row.get("info") if isinstance(row, dict) else row
                if not isinstance(info, dict):
                    info = row if isinstance(row, dict) else {}
                idx = int(info.get("positionIdx") or 0)
                norm = {
                    "symbol": symbol.upper(),
                    "positionIdx": idx,
                    "size": info.get("size"),
                    "avgPrice": info.get("avgPrice"),
                    "side": info.get("side"),
                }
                if idx == 1:
                    long_rows.append(norm)
                elif idx == 2:
                    short_rows.append(norm)
            positions = {"ok": True, "symbol": symbol.upper(), "long": long_rows, "short": short_rows}
        else:
            positions = om.fetch_positions(symbol=symbol.upper(), category="linear") or []
        return {"ok": True, "positions": positions, "actual_exchange_writes": 0}

    def submit_trading_stop_prep(self, prep: dict[str, Any], *, symbol: str, setup_id: str) -> dict[str, Any]:
        """POST /v5/position/trading-stop via canonical OM (Full TP/SL)."""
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
        body = dict(place.get("body") or {})
        om = self._om_or_load()
        idx = int(body.get("positionIdx") or 1)
        tp = body.get("takeProfit")
        sl = body.get("stopLoss")
        placed = None
        if hasattr(om, "set_full_position_trading_stop"):
            placed = om.set_full_position_trading_stop(
                symbol=symbol.upper(),
                position_idx=idx,
                category=str(body.get("category") or "linear"),
                take_profit=float(tp) if tp else None,
                stop_loss=float(sl) if sl else None,
                trigger_by=str(body.get("tpTriggerBy") or body.get("slTriggerBy") or "LastPrice"),
            )
        return {
            "ok": bool(placed),
            "leg": place.get("leg") or prep.get("leg"),
            "placed": placed,
            "confirm": {"order_status": "Submitted" if placed else None},
            "actual_exchange_writes": 1 if placed else 0,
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
        placed = None
        if hasattr(om, "place_market_order"):
            placed = om.place_market_order(
                symbol=symbol.upper(),
                side=side,
                qty=qty,
                position_idx=position_idx,
                category="linear",
                order_link_id=link or None,
                reduce_only=True,
            )
        elif hasattr(om, "place_limit_order"):
            from fixed_cycle_hedge_bot.order_manager import OrderPayload

            placed = om.place_limit_order(
                OrderPayload(
                    category="linear",
                    symbol=symbol.upper(),
                    side=side,
                    order_type="Market",
                    qty=qty,
                    price=0.0,
                    position_idx=position_idx,
                    order_link_id=link or None,
                    reduce_only=True,
                )
            )
        else:
            return {"ok": False, "error": "canonical_place_unavailable", "actual_exchange_writes": 0}
        return {
            "ok": bool(placed),
            "placed": placed,
            "plan": plan,
            "actual_exchange_writes": 1 if placed else 0,
        }