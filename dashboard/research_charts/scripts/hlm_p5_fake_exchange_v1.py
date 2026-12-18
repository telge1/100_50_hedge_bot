"""Isolated fake Bybit transport for HLM P5 production chart failure reproduction."""

from __future__ import annotations

import json
import os
import time
from decimal import Decimal
from typing import Any

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload


# Incident pool chart: prepared drawing 0.04908, exchange-confirmed partial TP trigger 0.04883.
P5_EXCHANGE_CONFIRMED_TP = "0.04883"


class P5IncidentFakeOM(BybitOrderManager):
    """Market/limit entry, conditionals, partial TP trading-stop rows — no live Bybit."""

    hlm_test_positions_double = True

    def __init__(self) -> None:
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._conditional: list[dict] = []
        self._entry_open: list[dict] = []
        self._long_qty = "0"
        self._short_qty = "0"
        self._nid = 7000
        self.amend_log: list[dict[str, Any]] = []
        self._amend_reject_once: set[str] = set()
        self._amend_delay_ms: int = 0
        self._amend_delay_once: set[str] = set()
        self._override_last_price: Decimal | None = None
        self._execution_rows: list[dict[str, Any]] = []
        self._execution_list_calls: list[dict[str, Any]] = []

    def add_simulated_execution(self, row: dict[str, Any]) -> None:
        """Append one execution/list row for REST fill recovery tests."""
        self._execution_rows.append(dict(row))

    def fetch_execution_list_result(
        self,
        symbol: str | None = None,
        category: str = "linear",
        *,
        order_id: str | None = None,
        order_link_id: str | None = None,
        limit: int = 100,
        start_time_ms: int | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any] | None:
        call = {
            "symbol": symbol,
            "category": category,
            "order_id": order_id,
            "order_link_id": order_link_id,
            "limit": limit,
            "start_time_ms": start_time_ms,
            "cursor": cursor,
        }
        self._execution_list_calls.append(call)
        sym = str(symbol or "DOGEUSDT").upper()
        oid = str(order_id or "").strip()
        link = str(order_link_id or "").strip()
        rows: list[dict[str, Any]] = []
        for row in self._execution_rows:
            if str(row.get("symbol") or sym).upper() != sym:
                continue
            if oid and str(row.get("orderId") or row.get("order_id") or "") != oid:
                continue
            if link and str(row.get("orderLinkId") or row.get("order_link_id") or "") != link:
                continue
            rows.append(dict(row))
        if cursor:
            return {"ok": True, "list": [], "nextPageCursor": None}
        page = rows[: max(1, min(int(limit), 100))]
        return {"ok": True, "list": page, "nextPageCursor": None}

    def configure_amend_control(self, body: dict[str, Any] | None) -> dict[str, Any]:
        """E2E-only: reject or delay the next amend for a given exchange order id."""
        payload = dict(body or {})
        if payload.get("clear"):
            self._amend_reject_once.clear()
            self._amend_delay_once.clear()
            self._amend_delay_ms = 0
            return {"ok": True, "cleared": True}
        oid = str(payload.get("reject_next_order_id") or payload.get("order_id") or "").strip()
        if oid:
            self._amend_reject_once.add(oid)
        delay_oid = str(payload.get("delay_next_order_id") or "").strip()
        delay_ms = int(payload.get("delay_ms") or 0)
        if delay_ms > 0:
            self._amend_delay_ms = delay_ms
            if delay_oid:
                self._amend_delay_once.add(delay_oid)
        return {
            "ok": True,
            "reject_once": sorted(self._amend_reject_once),
            "delay_ms": self._amend_delay_ms,
            "delay_once": sorted(self._amend_delay_once),
        }

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        self.posts.append((path, data))
        if path.endswith("/order/amend"):
            oid = str(data.get("orderId") or data.get("order_id") or "")
            if oid and oid in self._amend_reject_once:
                self._amend_reject_once.discard(oid)
                self.amend_log.append(
                    {"orderId": oid, **data, "e2e_rejected": True, "retCode": 10001}
                )
                return {"retCode": 10001, "retMsg": "e2e_amend_rejected", "result": {}}
            if self._amend_delay_ms > 0 and (not self._amend_delay_once or oid in self._amend_delay_once):
                if oid in self._amend_delay_once:
                    self._amend_delay_once.discard(oid)
                time.sleep(self._amend_delay_ms / 1000.0)
            self.amend_log.append({"orderId": oid, **data})
            for row in self._conditional:
                if str(row.get("orderId")) != oid:
                    continue
                if data.get("triggerPrice") is not None:
                    tp = str(data["triggerPrice"])
                    row["triggerPrice"] = tp
                    row["exchange_confirmed_trigger"] = tp
                    row.pop("tp_created_mono", None)
                if data.get("qty") is not None:
                    row["qty"] = str(data["qty"])
                    row["leavesQty"] = str(data["qty"])
            for row in self._entry_open:
                if str(row.get("orderId")) == oid and data.get("price") is not None:
                    row["price"] = str(data["price"])
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
        if path.endswith("/position/trading-stop"):
            self._nid += 1
            tp_oid = f"p5-tp-{self._nid}"
            submitted = str(data.get("takeProfit") or "")
            if os.environ.get("HLM_E2E_PRICE_INTEGRITY_SUBMIT_ECHO", "").strip() == "1":
                confirmed = submitted or P5_EXCHANGE_CONFIRMED_TP
            else:
                confirmed = P5_EXCHANGE_CONFIRMED_TP
            # Bybit may ACK prepared takeProfit but list open conditional at exchange-rounded trigger.
            # bind_partial_tp_after_create matches open_orders using preview expected_trigger (submitted);
            # subsequent fetches apply exchange-confirmed trigger for sync_bound_partial_tp_trigger_from_exchange.
            self._conditional.append(
                {
                    "symbol": "DOGEUSDT",
                    "orderId": tp_oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "Untriggered",
                    "side": "Buy",
                    "positionIdx": int(data.get("positionIdx") or 2),
                    "triggerPrice": submitted,
                    "submitted_take_profit": submitted,
                    "exchange_confirmed_trigger": confirmed,
                    "qty": str(data.get("tpSize") or ""),
                    "leavesQty": str(data.get("tpSize") or ""),
                    "reduceOnly": True,
                    "closeOnTrigger": True,
                    "orderType": "Market",
                    "stopOrderType": "TakeProfit",
                    "tp_created_mono": time.perf_counter(),
                }
            )
            return {
                "retCode": 0,
                "retMsg": "OK",
                "result": {"orderId": tp_oid, "takeProfit": confirmed},
            }
        self._nid += 1
        oid = f"p5-oid-{self._nid}"
        side = str(data.get("side") or "")
        if path.endswith("/order/create"):
            if data.get("triggerPrice"):
                row = {
                    "symbol": "DOGEUSDT",
                    "orderId": oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "Untriggered",
                    "side": side,
                    "positionIdx": int(data.get("positionIdx") or 2),
                    "triggerPrice": str(data.get("triggerPrice")),
                    "qty": str(data.get("qty")),
                    "leavesQty": str(data.get("qty")),
                    "reduceOnly": bool(data.get("reduceOnly")),
                    "orderType": str(data.get("orderType") or "Market"),
                    "triggerBy": str(data.get("triggerBy") or "LastPrice"),
                }
                self._conditional.append(row)
            elif side == "Buy":
                row = {
                    "orderId": oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "New",
                    "side": "Buy",
                    "orderType": str(data.get("orderType") or "Limit"),
                    "positionIdx": 1,
                    "price": str(data.get("price") or ""),
                    "qty": str(data.get("qty") or ""),
                    "leavesQty": str(data.get("qty") or ""),
                    "cumExecQty": "0",
                    "symbol": "DOGEUSDT",
                }
                if str(row["orderType"]).lower() == "market":
                    row["orderStatus"] = "Filled"
                    row["cumExecQty"] = row["qty"]
                    row["leavesQty"] = "0"
                    row["avgPrice"] = str(data.get("price") or "0.04927")
                    self._long_qty = row["qty"]
                self._entry_open.append(row)
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}

    def place_limit_order(self, payload: OrderPayload):
        return self._post("/v5/order/create", payload.to_json())

    def _apply_partial_tp_exchange_rounding(self) -> None:
        """Keep submitted trigger through bind; after ~0.55s list Bybit-confirmed trigger (REST/WS)."""
        now = time.perf_counter()
        for row in self._conditional:
            confirmed = row.get("exchange_confirmed_trigger")
            created = row.get("tp_created_mono")
            if not confirmed or created is None:
                continue
            if now - float(created) < 0.55:
                continue
            row["triggerPrice"] = str(confirmed)
            row["stopOrderType"] = "PartialTakeProfit"
            row.pop("tp_created_mono", None)
            row.pop("exchange_confirmed_trigger", None)

    def fetch_open_orders(self, symbol, category="linear"):
        self._apply_partial_tp_exchange_rounding()
        sym = str(symbol or "").upper()
        out = [dict(r) for r in self._entry_open if str(r.get("symbol") or sym).upper() == sym and r.get("orderStatus") != "Filled"]
        out.extend({**r} for r in self._conditional if str(r.get("symbol") or sym).upper() == sym)
        return out

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        if str(order_filter) == "StopOrder":
            return [{"info": dict(r), **dict(r)} for r in self._conditional]
        return [{"info": dict(r), **dict(r)} for r in self.fetch_open_orders(symbol)]

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol or "").upper()
        long_row = {"symbol": sym, "positionIdx": 1, "size": self._long_qty, "side": "Buy", "avgPrice": "0.04927"}
        short_row = {"symbol": sym, "positionIdx": 2, "size": self._short_qty, "side": "Sell", "avgPrice": "0.04922"}
        return [{"info": long_row, **long_row}, {"info": short_row, **short_row}]

    def fetch_positions_direct(self, symbol, timeout=5):
        return self.fetch_positions(symbol)

    def set_short_take_profit(self, symbol, tp_price, position_size, position_idx=2, trigger_by="LastPrice"):
        body = {
            "takeProfit": str(tp_price),
            "tpSize": str(position_size),
            "tpOrderType": "Market",
            "symbol": str(symbol or "DOGEUSDT").upper(),
            "side": "Buy",
            "positionIdx": position_idx,
        }
        return self._post("/v5/position/trading-stop", json.dumps(body))

    def amend_order(self, **kwargs):
        payload = dict(kwargs)
        self.posts.append(("/v5/order/amend", payload))
        oid = str(payload.get("orderId") or payload.get("order_id") or "")
        self.amend_log.append(dict(payload))
        if payload.get("triggerPrice") is not None:
            tp = str(payload["triggerPrice"])
            for row in self._conditional:
                if str(row.get("orderId")) == oid:
                    row["triggerPrice"] = tp
                    row["exchange_confirmed_trigger"] = tp
                    row.pop("tp_created_mono", None)
        return {"retCode": 0, "result": {}}

    def cancel_order(self, order_id: str, *, symbol: str | None = None, category: str = "linear") -> bool:
        oid = str(order_id)
        self._conditional = [r for r in self._conditional if str(r.get("orderId")) != oid]
        self._entry_open = [r for r in self._entry_open if str(r.get("orderId")) != oid]
        return True

    def fetch_order_history(
        self,
        symbol,
        category="linear",
        order_id=None,
        order_link_id=None,
        limit=20,
    ):
        oid = str(order_id or "")
        for row in self._entry_open:
            if oid and str(row.get("orderId")) == oid:
                return [{**row, "orderStatus": "Filled", "cumExecQty": row.get("qty") or "500"}]
        if oid or order_link_id:
            return [
                {
                    "orderId": oid or "p5-entry-1",
                    "orderLinkId": order_link_id or "",
                    "orderStatus": "Filled",
                    "cumExecQty": "500",
                    "price": "0.04927",
                    "avgPrice": "0.04927",
                }
            ]
        return []

    def fill_hedge_conditional(self, order_id: str, *, exec_qty: str = "250") -> bool:
        oid = str(order_id)
        for i, row in enumerate(self._conditional):
            if str(row.get("orderId")) != oid:
                continue
            self._short_qty = exec_qty
            self._conditional.pop(i)
            return True
        return False

    def fill_conditional_order(self, order_id: str) -> bool:
        """Remove a conditional row after a confirmed fill (position qty updated separately)."""
        oid = str(order_id)
        for i, row in enumerate(self._conditional):
            if str(row.get("orderId")) != oid:
                continue
            self._conditional.pop(i)
            return True
        return False


def install_p5_fake_exchange(monkeypatch: Any | None = None) -> P5IncidentFakeOM:
    """Patch canonical OM loaders; optional pytest monkeypatch."""
    om = P5IncidentFakeOM()
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_canonical_order_manager_v1 as cam
    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot

    loader = lambda **kwargs: om  # noqa: E731
    if monkeypatch is not None:
        monkeypatch.setattr(cam, "load_canonical_order_manager", loader)
        monkeypatch.setattr(ro, "_load_order_manager", loader)
    else:
        cam.load_canonical_order_manager = loader  # type: ignore[assignment]
        ro._load_order_manager = loader  # type: ignore[assignment]

    def _fresh_quotes(sym, order_manager=None, max_age_sec=2.0):
        last = om._override_last_price or Decimal("0.04935")
        return LimitAmendQuoteSnapshot(
            symbol="DOGEUSDT",
            best_bid=last - Decimal("0.00010"),
            best_ask=last + Decimal("0.00010"),
            last_price=last,
            source="p5_e2e",
            fetched_at=time.time(),
        )

    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    quotes_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]
    amend_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
    import research_charts.hlm_live_price_snapshot_v1 as snap_mod
    import research_charts.hlm_live_hedge_stop_amend_v1 as hedge_amend_mod

    def _live_prices(symbol: str, **kwargs):
        last = om._override_last_price or Decimal("0.04935")
        return LivePriceSnapshot(
            symbol=str(symbol or "DOGEUSDT").upper(),
            last_price=last,
            mark_price=last,
            source="p5_e2e",
            fetched_at=time.time(),
            max_age_sec=30.0,
        )

    snap_mod.fetch_live_price_snapshot = _live_prices  # type: ignore[assignment]
    hedge_amend_mod.fetch_live_price_snapshot = _live_prices  # type: ignore[assignment]
    return om