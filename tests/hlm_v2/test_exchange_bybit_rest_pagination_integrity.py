"""Phase 2a.5 — pagination, filters, integrity, conflicts."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from pathlib import Path

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeReadOutcome,
    FakeBybitRestTransport,
    HistoryQueryScope,
    OpenOrdersQueryScope,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    TransportEnvelope,
    classify_execution_rows,
    history_scope_key,
    open_orders_page_key,
    paginate_cursor_pages,
)

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_live_close_rest_hedge_fill_ref_v1 import (  # noqa: E402
    dedupe_execution_rows as legacy_dedupe,
)


class _Auth:
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
        )


def test_open_orders_order_filter_only_not_full_book() -> None:
    transport = FakeBybitRestTransport(
        open_orders={
            "DOGEUSDT": TransportEnvelope(
                ok=True,
                payload=json.loads((_FIX / "open_order_pages_mixed.json").read_text(encoding="utf-8")),
            )
        }
    )
    scope = OpenOrdersQueryScope(symbol="DOGEUSDT", order_filters=("Order",))
    out = BybitRestSnapshotPort(transport).read_open_orders("DOGEUSDT", _Auth(), scope=scope)
    assert out.ok
    assert len(out.orders) == 1
    assert out.scope is not None
    assert out.scope.order_filters == ("Order",)


def test_open_orders_missing_stop_filter_in_bundle() -> None:
    payload = {
        "pages": [
            {"order_filter": "Order", "rows": [], "pagination_complete": True},
        ]
    }
    transport = FakeBybitRestTransport(
        open_orders={"DOGEUSDT": TransportEnvelope(ok=True, payload=payload)}
    )
    out = BybitRestSnapshotPort(transport).read_open_orders("DOGEUSDT", _Auth())
    assert out.outcome == ExchangeReadOutcome.INCOMPLETE_DATA
    assert not out.ok


def test_open_orders_multi_page_paged_transport() -> None:
    sym = "DOGEUSDT"
    rows_p1 = [{"info": {"orderId": "o1", "symbol": sym, "orderStatus": "New", "qty": "1"}}]
    rows_p2 = [{"info": {"orderId": "o2", "symbol": sym, "orderStatus": "New", "qty": "2"}}]
    paged = {
        open_orders_page_key(sym, "Order", None): TransportEnvelope(
            ok=True,
            payload={"ok": True, "list": rows_p1, "nextPageCursor": "c2", "pagination_complete": True},
        ),
        open_orders_page_key(sym, "Order", "c2"): TransportEnvelope(
            ok=True,
            payload={"ok": True, "list": rows_p2, "pagination_complete": True},
        ),
        open_orders_page_key(sym, "StopOrder", None): TransportEnvelope(
            ok=True,
            payload={"ok": True, "list": [], "pagination_complete": True},
        ),
    }
    transport = FakeBybitRestTransport(open_orders_paged=paged)
    scope = OpenOrdersQueryScope(symbol=sym, order_filters=("Order", "StopOrder"))
    out = BybitRestSnapshotPort(transport).read_open_orders(sym, _Auth(), scope=scope)
    assert out.ok
    assert len(out.orders) == 2
    assert out.stats is not None
    assert out.stats.page_count >= 3


def test_repeated_cursor_stops_pagination() -> None:
    calls: list[str | None] = []

    def fetch(cur: str | None) -> TransportEnvelope:
        calls.append(cur)
        return TransportEnvelope(
            ok=True,
            payload={"ok": True, "list": [{"x": 1}], "nextPageCursor": "loop", "pagination_complete": True},
        )

    agg = paginate_cursor_pages(fetch_page=fetch, max_pages=5)
    assert not agg.pagination_complete
    assert agg.termination_reason.value == "repeated_cursor"


def test_max_pages_does_not_imply_complete() -> None:
    def fetch(cur: str | None) -> TransportEnvelope:
        token = cur or "start"
        nxt = f"page-{token}-next"
        return TransportEnvelope(
            ok=True,
            payload={"ok": True, "list": [token], "nextPageCursor": nxt, "pagination_complete": True},
        )

    agg = paginate_cursor_pages(fetch_page=fetch, max_pages=2)
    assert not agg.pagination_complete
    assert agg.termination_reason.value == "max_pages_reached"
    assert agg.next_page_cursor is not None


def test_execution_history_multi_page() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1", limit=100)
    base = history_scope_key(replace(scope, cursor=None))
    page2_key = history_scope_key(replace(scope, cursor="p2"))
    row1 = json.loads((_FIX / "execution_fills_multi.json").read_text(encoding="utf-8"))["list"][0]
    transport = FakeBybitRestTransport(
        execution_list={
            base: TransportEnvelope(
                ok=True,
                payload={
                    "ok": True,
                    "list": [row1],
                    "nextPageCursor": "p2",
                    "pagination_complete": True,
                },
            ),
            page2_key: TransportEnvelope(
                ok=True,
                payload=json.loads((_FIX / "execution_fills_multi.json").read_text(encoding="utf-8")),
            ),
        }
    )
    out = BybitRestSnapshotPort(transport).read_execution_history(_Auth(), scope)
    assert out.ok
    assert len(out.executions) == 2
    assert out.stats is not None
    assert out.stats.page_count == 2


def test_execution_conflicting_exec_id() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="o1")
    rows = [
        {"execId": "e1", "orderId": "o1", "symbol": "DOGEUSDT", "execPrice": "1", "execQty": "1"},
        {"execId": "e1", "orderId": "o1", "symbol": "DOGEUSDT", "execPrice": "2", "execQty": "1"},
    ]
    key = history_scope_key(scope)
    transport = FakeBybitRestTransport(
        execution_list={
            key: TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": rows, "pagination_complete": True},
            )
        }
    )
    out = BybitRestSnapshotPort(transport).read_execution_history(_Auth(), scope)
    assert out.outcome == ExchangeReadOutcome.DATA_CONFLICT
    assert not out.ok


def test_order_history_mixed_malformed_rows() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="good")
    fixture = json.loads((_FIX / "order_history_partial.json").read_text(encoding="utf-8"))
    good = fixture["result"]["list"][0]
    payload = {"ok": True, "orders": [good, {"symbol": "DOGEUSDT"}], "pagination_complete": True}
    transport = FakeBybitRestTransport(
        order_history={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )
    out = BybitRestSnapshotPort(transport).read_order_history(_Auth(), scope)
    assert out.outcome == ExchangeReadOutcome.INCOMPLETE_DATA
    assert len(out.orders) == 1
    assert out.invalid_record_count == 1
    assert not out.ok


def test_mid_pagination_failure() -> None:
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="x")
    base = history_scope_key(replace(scope, cursor=None))
    page2 = history_scope_key(replace(scope, cursor="n2"))

    def pages(cur: str | None) -> TransportEnvelope:
        if cur is None:
            return TransportEnvelope(
                ok=True,
                payload={"ok": True, "list": [{"orderId": "1", "symbol": "DOGEUSDT"}], "nextPageCursor": "n2", "pagination_complete": True},
            )
        return TransportEnvelope(ok=False, message="exchange_down")

    transport = FakeBybitRestTransport(
        order_history={
            base: pages(None),
            page2: pages("n2"),
        }
    )
    out = BybitRestSnapshotPort(transport).read_order_history(_Auth(), scope)
    assert out.outcome == ExchangeReadOutcome.INCOMPLETE_PAGINATION


def test_classify_execution_rows_matches_legacy_dedupe() -> None:
    rows = json.loads((_FIX / "execution_fills_multi.json").read_text(encoding="utf-8"))["list"]
    dup_rows = rows + [dict(rows[0])]
    v2, sup, conflicts = classify_execution_rows(dup_rows, symbol="DOGEUSDT", order_id="ord-partial-1")
    legacy, legacy_sup = legacy_dedupe(dup_rows, symbol="DOGEUSDT", order_id="ord-partial-1")
    assert conflicts == 0
    assert sup == legacy_sup
    assert [r["execId"] for r in v2] == [r["execId"] for r in legacy]