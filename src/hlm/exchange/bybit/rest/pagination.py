"""Shared cursor pagination for read-only REST snapshot reads."""

from __future__ import annotations

from hlm.core.timebase import parse_exchange_ms, earliest_exchange_ms

from dataclasses import dataclass, field
from typing import Any, Callable

from .models import PaginationTerminationReason
from .transport import TransportEnvelope

DEFAULT_MAX_PAGES = 8
DEFAULT_EXEC_PAGE_LIMIT = 100


@dataclass
class CursorPaginationResult:
    """Aggregated multi-page cursor walk (not an atomic exchange snapshot)."""

    rows: list[Any] = field(default_factory=list)
    page_count: int = 0
    raw_row_count: int = 0
    pagination_complete: bool = False
    termination_reason: PaginationTerminationReason = PaginationTerminationReason.NO_MORE_PAGES
    next_page_cursor: str | None = None
    last_error: str | None = None
    saw_success_page: bool = False
    exchange_time_ms: int | None = None


def _cursor_token(cursor: str | None) -> str:
    if cursor is None:
        return ""
    token = str(cursor).strip()
    if not token:
        return ""
    return token


def _extract_list_page(payload: dict[str, Any]) -> tuple[list[Any], str | None, bool]:
    rows: list[Any] = []
    if isinstance(payload.get("list"), list):
        rows = list(payload["list"])
    elif isinstance(payload.get("rows"), list):
        rows = list(payload["rows"])
    elif isinstance(payload.get("orders"), list):
        rows = list(payload["orders"])
    else:
        result = payload.get("result")
        if isinstance(result, dict) and isinstance(result.get("list"), list):
            rows = list(result["list"])
    cursor = payload.get("nextPageCursor") or payload.get("cursor")
    if cursor is None and isinstance(payload.get("result"), dict):
        result = payload["result"]
        cursor = result.get("nextPageCursor") or result.get("cursor")
    if cursor is not None:
        cursor = str(cursor).strip() or None
    pagination_complete = payload.get("pagination_complete")
    if pagination_complete is None:
        pagination_complete = not bool(cursor)
    else:
        pagination_complete = bool(pagination_complete)
    return rows, cursor, pagination_complete


def paginate_cursor_pages(
    *,
    fetch_page: Callable[[str | None], TransportEnvelope],
    initial_cursor: str | None = None,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> CursorPaginationResult:
    """
    Walk exchange cursor pages with bounded iteration.

    Reaching ``max_pages`` while a cursor remains does **not** mean all records were fetched.
    """
    if max_pages < 1:
        max_pages = 1
    aggregate = CursorPaginationResult()
    cursor: str | None = initial_cursor
    seen_cursors: set[str] = set()
    exchange_times: list[int | None] = []

    for _ in range(max_pages):
        token = _cursor_token(cursor)
        if token in seen_cursors:
            aggregate.termination_reason = PaginationTerminationReason.REPEATED_CURSOR
            aggregate.pagination_complete = False
            aggregate.next_page_cursor = cursor
            return aggregate
        seen_cursors.add(token)

        env = fetch_page(cursor)
        aggregate.page_count += 1
        if not env.ok:
            aggregate.last_error = env.message or "page_fetch_failed"
            if aggregate.saw_success_page:
                aggregate.termination_reason = PaginationTerminationReason.MID_PAGINATION_EXCHANGE_ERROR
            else:
                aggregate.termination_reason = PaginationTerminationReason.PAGE_FETCH_FAILED
            aggregate.pagination_complete = False
            aggregate.next_page_cursor = cursor
            return aggregate

        payload = env.payload
        if not isinstance(payload, dict):
            aggregate.last_error = "page_payload_invalid"
            aggregate.termination_reason = PaginationTerminationReason.PAGE_INVALID
            aggregate.pagination_complete = False
            return aggregate
        if payload.get("ok") is False:
            aggregate.last_error = str(payload.get("retMsg") or payload.get("reason") or "exchange_error")
            aggregate.termination_reason = (
                PaginationTerminationReason.MID_PAGINATION_EXCHANGE_ERROR
                if aggregate.saw_success_page
                else PaginationTerminationReason.PAGE_FETCH_FAILED
            )
            aggregate.pagination_complete = False
            return aggregate

        exchange_times.append(
            parse_exchange_ms(env.extra.get("exchange_time_ms"))
        )
        aggregate.exchange_time_ms = earliest_exchange_ms(exchange_times)
        aggregate.saw_success_page = True
        page_rows, next_cursor, page_complete = _extract_list_page(payload)
        aggregate.rows.extend(page_rows)
        aggregate.raw_row_count += len(page_rows)

        if next_cursor is not None and not str(next_cursor).strip():
            aggregate.termination_reason = PaginationTerminationReason.MALFORMED_CURSOR
            aggregate.pagination_complete = False
            return aggregate

        if not page_complete:
            aggregate.pagination_complete = False
            aggregate.next_page_cursor = next_cursor
            aggregate.termination_reason = PaginationTerminationReason.NO_MORE_PAGES
            return aggregate

        if not next_cursor:
            aggregate.termination_reason = PaginationTerminationReason.COMPLETE
            aggregate.pagination_complete = True
            aggregate.next_page_cursor = None
            return aggregate

        cursor = next_cursor

    aggregate.termination_reason = PaginationTerminationReason.MAX_PAGES_REACHED
    aggregate.pagination_complete = False
    aggregate.next_page_cursor = cursor
    return aggregate


def open_orders_page_key(symbol: str, order_filter: str, cursor: str | None) -> str:
    sym = symbol.strip().upper()
    filt = str(order_filter or "Order").strip()
    return f"{sym}|{filt}|{_cursor_token(cursor)}"