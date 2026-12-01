"""HLM LIVE REAL execution — canonical Bybit via fixed_cycle / orders_hlm_dev (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden, real_execution_armed
from .hlm_order_ownership_v1 import order_belongs_to_setup


def _load_order_manager():
    """Canonical credentials path (sandbox when HLM_DEV_MODE)."""
    with hlm_dev.canonical_research_import_scope():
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
        if order_type == "market" and hasattr(om, "place_market_order"):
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
                    symbol=symbol.upper(),
                    side=side,
                    qty=qty,
                    price=float(trigger) if trigger is not None else 0.0,
                    position_idx=position_idx,
                    order_link_id=req.get("order_link_id"),
                    category="linear",
                )
            )
        else:
            return {"ok": False, "error": "canonical_place_unavailable", "actual_exchange_writes": 0}
        oid = None
        if isinstance(placed, dict):
            oid = placed.get("orderId") or placed.get("order_id")
        confirm = _wait_for_order_terminal(
            om,
            symbol=symbol,
            order_id=str(oid) if oid else None,
            order_link_id=req.get("order_link_id"),
        )
        return {
            "ok": bool(placed) and confirm.get("ok"),
            "placed": placed,
            "confirm": confirm,
            "actual_exchange_writes": 1 if placed else 0,
        }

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
        rows = om.fetch_positions(symbol=symbol.upper(), category="linear") or []
        return {"ok": True, "positions": rows, "actual_exchange_writes": 0}