"""Mock Bybit order book — create/cancel/fill only (actual writes remain 0)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .hlm_live_execution_store_v1 import DATA_SOURCE, new_exec_id, new_order_id
from .hlm_live_gate_v1 import assert_live_execution_locked, require_mock_execution_enabled
from .hlm_order_ownership_v1 import setup_order_link_id

ACTION_WS_TAG: dict[str, str] = {
    "main_long_open": "main-long-open",
    "main_short_open": "main-short-open",
    "hedge_open_50": "hedge-open-50",
    "hedge_close_25": "hedge-close-25",
    "hedge_close_rest": "hedge-close-rest",
    "re_hedge_50": "re-hedge-50",
    "hedge_final_close": "hedge-final-close",
    "main_long_close": "main-long-close",
}


def ws_order_link(base_setup_id: str, hedge_action: str) -> str:
    tag = ACTION_WS_TAG.get(hedge_action)
    if not tag:
        tag = hedge_action.replace("_", "-")
    base = base_setup_id.replace("-live", "")
    return setup_order_link_id(base, tag)


@dataclass
class MockExchangeBook:
    symbol: str
    base_setup_id: str
    mock_write_count: int = 0
    orders: dict[str, dict[str, Any]] = field(default_factory=dict)
    long_qty: Decimal = field(default_factory=lambda: Decimal("0"))
    short_qty: Decimal = field(default_factory=lambda: Decimal("0"))
    long_avg: Decimal | None = None
    short_avg: Decimal | None = None
    trading_stops: dict[str, dict[str, Any]] = field(default_factory=dict)
    reject_next_replacement: bool = False
    hedge_close_25_fill_confirmed: bool = False

    def _assert_gate(self) -> None:
        require_mock_execution_enabled()
        assert_live_execution_locked()

    def place_prepared(self, prepare: dict[str, Any], *, hedge_action: str) -> dict[str, Any]:
        self._assert_gate()
        if not prepare.get("ok"):
            return {"ok": False, "error": prepare.get("error") or "prepare_failed"}
        body = dict(prepare.get("body") or {})
        oid = new_order_id()
        link = str(prepare.get("order_link_id") or "") or ws_order_link(self.base_setup_id, hedge_action)
        side = body.get("side")
        idx = body.get("positionIdx") or body.get("position_idx")
        if hedge_action in ("hedge_close_25", "hedge_close_rest", "hedge_final_close"):
            idx_raw = body.get("positionIdx") or body.get("position_idx")
            if str(idx_raw) == "1" or idx_raw == 1:
                side = "Sell"
                idx = 1
            else:
                side = "Buy"
                idx = 2
        elif hedge_action == "main_long_open":
            side = "Buy"
            idx = 1
        elif hedge_action == "main_short_open":
            side = "Sell"
            idx = 2
        elif hedge_action in ("hedge_open_50", "re_hedge_50"):
            side = side or "Sell"
            idx = idx if idx is not None else 2
        row = {
            "order_id": oid,
            "status": "New",
            "symbol": self.symbol.upper(),
            "hedge_action": hedge_action,
            "prepare_order_link_id": prepare.get("order_link_id"),
            "ws_order_link_id": link,
            "body": body,
            "qty": body.get("qty") or body.get("tpSize") or body.get("slSize"),
            "side": side,
            "position_idx": idx,
            "data_source": DATA_SOURCE,
        }
        self.orders[oid] = row
        self.mock_write_count += 1
        return {"ok": True, "order_id": oid, "order_link_id": link, "mock_write_count": self.mock_write_count}

    def place_trading_stop(self, leg: str, prepare: dict[str, Any]) -> dict[str, Any]:
        """Mock position-level trading stop (separate from conditional order table)."""
        self._assert_gate()
        if self.reject_next_replacement:
            self.reject_next_replacement = False
            return {"ok": False, "error": "replace_rejected", "leg": leg}
        body = dict(prepare.get("body") or {})
        oid = new_order_id()
        link = str(prepare.get("order_link_id") or "")
        price = body.get("takeProfit") or body.get("stopLoss") or "0"
        self.trading_stops[leg] = {
            "leg_id": oid,
            "leg": leg,
            "status": "Active",
            "price": str(price),
            "order_link_id": link,
            "body": body,
            "kind": "trading_stop",
            "data_source": DATA_SOURCE,
        }
        self.mock_write_count += 1
        return {
            "ok": True,
            "leg_id": oid,
            "leg": leg,
            "order_link_id": link,
            "price": str(price),
            "mock_write_count": self.mock_write_count,
        }

    def cancel_trading_stop(self, leg: str) -> dict[str, Any]:
        self._assert_gate()
        row = self.trading_stops.get(leg)
        if not row:
            return {"ok": False, "error": "unknown_leg", "leg": leg}
        if row.get("status") != "Active":
            return {"ok": False, "error": "not_active", "leg": leg, "status": row.get("status")}
        row["status"] = "Cancelled"
        self.mock_write_count += 1
        return {"ok": True, "leg": leg, "leg_id": row.get("leg_id"), "terminal_status": "Cancelled"}

    def active_trading_stop(self, leg: str) -> dict[str, Any] | None:
        row = self.trading_stops.get(leg)
        if row and row.get("status") == "Active":
            return dict(row)
        return None

    def mark_canceling(self, order_id: str) -> dict[str, Any]:
        self._assert_gate()
        row = self.orders.get(order_id)
        if not row:
            return {"ok": False, "error": "unknown_order"}
        if row["status"] in ("Filled", "PartiallyFilled", "Cancelled"):
            return {"ok": False, "error": "terminal", "status": row["status"]}
        row["status"] = "Canceling"
        self.mock_write_count += 1
        return {"ok": True, "order_id": order_id, "status": "Canceling"}

    def cancel(self, order_id: str) -> dict[str, Any]:
        self._assert_gate()
        row = self.orders.get(order_id)
        if not row:
            return {"ok": False, "error": "unknown_order"}
        if row["status"] in ("Filled", "PartiallyFilled"):
            return {"ok": False, "error": "order_already_filled", "status": row["status"]}
        if row["status"] == "Canceling":
            row["status"] = "Cancelled"
        else:
            row["status"] = "Cancelled"
        self.mock_write_count += 1
        return {"ok": True, "order_id": order_id, "terminal_status": row["status"]}

    def fill(
        self,
        order_id: str,
        *,
        qty: Decimal | None = None,
        price: Decimal | None = None,
        fee: Decimal | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return mock fast/full WS payloads for worker merge."""
        self._assert_gate()
        row = self.orders.get(order_id)
        if not row:
            raise ValueError("unknown order")
        if row["status"] == "Cancelled":
            raise ValueError("fill_on_cancelled")
        order_qty = Decimal(str(row.get("qty") or row.get("body", {}).get("qty") or "0"))
        filled = Decimal(str(row.get("cum_exec_qty") or "0"))
        remain = order_qty - filled
        q = qty if qty is not None else remain
        if q <= 0:
            if row["status"] == "Filled":
                link = str(row.get("ws_order_link_id") or "")
                eid = new_exec_id()
                fast = {
                    "topic": "execution.fast.linear",
                    "data": [
                        {
                            "symbol": self.symbol.upper(),
                            "execId": eid,
                            "orderId": order_id,
                            "orderLinkId": link,
                            "side": str(row.get("side") or "Buy"),
                            "execQty": "0",
                            "execPrice": format(price or Decimal("0"), "f") if price else "0",
                            "execType": "Trade",
                            "execTime": "1700000001000",
                        }
                    ],
                }
                full = {"topic": "execution.linear", "data": []}
                return fast, full
            raise ValueError("invalid qty")
        if q > remain:
            q = remain
        px = price or Decimal(str(row.get("body", {}).get("triggerPrice") or row.get("body", {}).get("price") or "0.1"))
        side = str(row.get("side") or "Buy")
        idx = int(row.get("position_idx") or 1)
        if side == "Buy" and idx == 1:
            self._apply_long(q, px)
        elif side == "Sell" and idx == 2:
            self._apply_short(q, px)
        elif side == "Sell" and idx == 1:
            self._reduce_long(q, px)
        elif side == "Buy" and idx == 2:
            self._reduce_short(q, px)
        filled += q
        row["cum_exec_qty"] = format(filled, "f")
        row["status"] = "Filled" if filled >= order_qty else "PartiallyFilled"
        if str(row.get("hedge_action") or "") == "hedge_close_25":
            self.hedge_close_25_fill_confirmed = True
        link = str(row.get("ws_order_link_id") or "")
        eid = new_exec_id()
        fast = {
            "topic": "execution.fast.linear",
            "data": [
                {
                    "symbol": self.symbol.upper(),
                    "execId": eid,
                    "orderId": order_id,
                    "orderLinkId": link,
                    "side": side,
                    "execQty": format(q, "f"),
                    "execPrice": format(px, "f"),
                    "execType": "Trade",
                    "execTime": "1700000001000",
                }
            ],
        }
        full = {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": self.symbol.upper(),
                    "execId": eid,
                    "orderId": order_id,
                    "orderLinkId": link,
                    "side": side,
                    "execQty": format(q, "f"),
                    "execPrice": format(px, "f"),
                    "execType": "Trade",
                    "execTime": "1700000001000",
                    "positionIdx": idx,
                    "execFee": format(fee or Decimal("0.01"), "f"),
                    "feeCurrency": "USDT",
                }
            ],
        }
        return fast, full

    def _apply_long(self, q: Decimal, px: Decimal) -> None:
        if self.long_qty <= 0:
            self.long_avg = px
            self.long_qty = q
        else:
            total = self.long_qty * (self.long_avg or Decimal("0")) + q * px
            self.long_qty += q
            self.long_avg = total / self.long_qty

    def _apply_short(self, q: Decimal, px: Decimal) -> None:
        if self.short_qty <= 0:
            self.short_avg = px
            self.short_qty = q
        else:
            total = self.short_qty * (self.short_avg or Decimal("0")) + q * px
            self.short_qty += q
            self.short_avg = total / self.short_qty

    def _reduce_short(self, q: Decimal, _px: Decimal) -> None:
        self.short_qty = max(Decimal("0"), self.short_qty - q)
        if self.short_qty == 0:
            self.short_avg = None

    def _reduce_long(self, q: Decimal, _px: Decimal) -> None:
        self.long_qty = max(Decimal("0"), self.long_qty - q)
        if self.long_qty == 0:
            self.long_avg = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol.upper(),
            "long_qty": format(self.long_qty, "f"),
            "short_qty": format(self.short_qty, "f"),
            "mock_write_count": self.mock_write_count,
            "orders": len(self.orders),
            "data_source": DATA_SOURCE,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "base_setup_id": self.base_setup_id,
            "mock_write_count": self.mock_write_count,
            "long_qty": format(self.long_qty, "f"),
            "short_qty": format(self.short_qty, "f"),
            "orders": self.orders,
            "trading_stops": self.trading_stops,
            "reject_next_replacement": self.reject_next_replacement,
            "hedge_close_25_fill_confirmed": self.hedge_close_25_fill_confirmed,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "MockExchangeBook":
        book = cls(
            symbol=str(raw.get("symbol") or ""),
            base_setup_id=str(raw.get("base_setup_id") or ""),
            mock_write_count=int(raw.get("mock_write_count") or 0),
            long_qty=Decimal(str(raw.get("long_qty") or "0")),
            short_qty=Decimal(str(raw.get("short_qty") or "0")),
        )
        book.orders = dict(raw.get("orders") or {})
        book.trading_stops = dict(raw.get("trading_stops") or {})
        book.reject_next_replacement = bool(raw.get("reject_next_replacement"))
        book.hedge_close_25_fill_confirmed = bool(raw.get("hedge_close_25_fill_confirmed"))
        return book