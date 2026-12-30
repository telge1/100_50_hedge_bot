"""Read-only Bybit REST snapshot port."""

from __future__ import annotations

from hlm.core.timebase import parse_exchange_ms, earliest_exchange_ms

import time
from dataclasses import replace
from decimal import Decimal
from typing import Any

from hlm.observability import ComponentId, log_decision

from .auth import PrivateReadAuthProbe
from .models import (
    ExchangeReadOutcome,
    ExecutionHistoryReadResult,
    HistoryQueryScope,
    InstrumentReadResult,
    OpenOrdersQueryScope,
    OpenOrdersReadResult,
    OrderHistoryReadResult,
    PaginatedReadStats,
    PositionsReadResult,
    ReadonlyExchangeSnapshot,
    WalletReadResult,
)
from .normalize import (
    classify_execution_rows,
    count_historical_order_id_conflicts,
    count_open_order_id_conflicts,
    merge_open_order_items,
    normalize_execution_row,
    normalize_historical_order_row,
    normalize_instrument_from_public_api_payload,
    normalize_wallet_api_result,
    split_position_rows,
    split_position_rows_with_integrity,
)
from .pagination import (
    DEFAULT_MAX_PAGES,
    CursorPaginationResult,
    open_orders_page_key,
    paginate_cursor_pages,
)
from .transport import FakeBybitRestTransport, ReadonlyBybitRestTransport, TransportEnvelope



def _response_exchange_ms(env):
    return parse_exchange_ms(env.extra.get("exchange_time_ms"))


def _mono() -> float:
    return time.monotonic()


def history_scope_key(scope: HistoryQueryScope) -> str:
    sym = scope.symbol.strip().upper()
    if scope.order_id:
        base = f"{sym}:oid:{scope.order_id}"
    elif scope.order_link_id:
        base = f"{sym}:link:{scope.order_link_id}"
    else:
        base = f"{sym}:all"
    if scope.start_time_ms is not None:
        base = f"{base}:start:{scope.start_time_ms}"
    if scope.end_time_ms is not None:
        base = f"{base}:end:{scope.end_time_ms}"
    if scope.limit:
        base = f"{base}:lim:{scope.limit}"
    if scope.cursor:
        return f"{base}:cur:{scope.cursor}"
    return base


def _open_orders_paged_transport_configured(
    transport: ReadonlyBybitRestTransport,
    scope: OpenOrdersQueryScope,
) -> bool:
    if not isinstance(transport, FakeBybitRestTransport):
        return False
    sym = scope.symbol.strip().upper()
    for filt in scope.order_filters:
        key = open_orders_page_key(sym, filt, None)
        if key in transport.open_orders_paged:
            return True
    return False


def _parse_rows_with_integrity(
    raw_rows: list[dict[str, Any]],
    normalize_fn: Any,
) -> tuple[tuple[Any, ...], int]:
    normalized: list[Any] = []
    invalid = 0
    for row in raw_rows:
        item = normalize_fn(row)
        if item is None:
            invalid += 1
        else:
            normalized.append(item)
    return tuple(normalized), invalid


class BybitRestSnapshotPort:
    """Typed read-only instrument + positions snapshot (transport-injected)."""

    def __init__(self, transport: ReadonlyBybitRestTransport) -> None:
        self._transport = transport

    def read_instrument_meta(self, symbol: str) -> InstrumentReadResult:
        sym = symbol.strip().upper()
        start = _mono()
        env = self._transport.fetch_linear_instruments_info(sym)
        duration_ms = (_mono() - start) * 1000.0
        outcome, meta, ret_code, message = _parse_instrument_envelope(env, symbol=sym)
        log_decision(
            ComponentId.REST_ADAPTER,
            event_name="rest_read_instrument_meta",
            message="instrument metadata read",
            decision="accept" if outcome == ExchangeReadOutcome.SUCCESS else "reject",
            rejection_reason=None if outcome == ExchangeReadOutcome.SUCCESS else outcome.value,
            inputs={"symbol": sym, "request_type": "instruments_info_linear"},
            result={
                "outcome": outcome.value,
                "source": (meta.source if meta else env.source),
                "ret_code": ret_code,
            },
            duration_ms=duration_ms,
        )
        return InstrumentReadResult(
            outcome=outcome,
            meta=meta,
            ret_code=ret_code,
            message=message,
            fetched_at_monotonic=start,
            source=meta.source if meta else env.source,
        )

    def read_reference_price(self, symbol: str) -> tuple[Decimal | None, ExchangeReadOutcome]:
        sym = symbol.strip().upper()
        env = self._transport.fetch_linear_ticker_last_price(sym)
        if not env.ok:
            return None, ExchangeReadOutcome.UNAVAILABLE
        payload = env.payload
        if isinstance(payload, dict) and payload.get("lastPrice") is not None:
            try:
                return Decimal(str(payload["lastPrice"])), ExchangeReadOutcome.SUCCESS
            except Exception:
                return None, ExchangeReadOutcome.INVALID_PAYLOAD
        if isinstance(payload, dict) and payload.get("retCode") == 0:
            lst = (payload.get("result") or {}).get("list") or []
            if lst and lst[0].get("lastPrice") not in (None, ""):
                try:
                    return Decimal(str(lst[0]["lastPrice"])), ExchangeReadOutcome.SUCCESS
                except Exception:
                    return None, ExchangeReadOutcome.INVALID_PAYLOAD
        return None, ExchangeReadOutcome.INVALID_PAYLOAD

    def read_positions(self, symbol: str, auth: PrivateReadAuthProbe) -> PositionsReadResult:
        sym = symbol.strip().upper()
        start = _mono()
        status = auth.probe()
        if not status.allows_private_read:
            log_decision(
                ComponentId.REST_ADAPTER,
                event_name="rest_read_positions",
                message="positions read blocked",
                decision="reject",
                rejection_reason=status.outcome.value,
                inputs={"symbol": sym, "request_type": "position_list"},
                result={"auth_outcome": status.outcome.value},
                duration_ms=(_mono() - start) * 1000.0,
            )
            return PositionsReadResult(
                outcome=ExchangeReadOutcome.AUTH_BLOCKED,
                symbol=sym,
                message=status.reason or status.outcome.value,
                fetched_at_monotonic=start,
                transport_status="auth_blocked",
                data_validity="unknown",
            )

        env = self._transport.fetch_position_list(sym)
        duration_ms = (_mono() - start) * 1000.0
        parsed = _parse_positions_envelope(env, symbol=sym, fetched_at=start)
        log_decision(
            ComponentId.REST_ADAPTER,
            event_name="rest_read_positions",
            message="positions read completed",
            decision="accept" if parsed.ok else "reject",
            rejection_reason=None if parsed.ok else parsed.outcome.value,
            inputs={"symbol": sym, "request_type": "position_list"},
            result={
                "outcome": parsed.outcome.value,
                "long_count": len(parsed.long_legs),
                "short_count": len(parsed.short_legs),
                "confirmed_flat": parsed.confirmed_flat,
            },
            duration_ms=duration_ms,
        )
        return parsed

    def read_open_orders(
        self,
        symbol: str,
        auth: PrivateReadAuthProbe,
        *,
        scope: OpenOrdersQueryScope | None = None,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> OpenOrdersReadResult:
        sym = symbol.strip().upper()
        query_scope = scope or OpenOrdersQueryScope(symbol=sym)
        start = _mono()
        status = auth.probe()
        if not status.allows_private_read:
            log_decision(
                ComponentId.REST_ADAPTER,
                event_name="rest_read_open_orders",
                message="open orders read blocked",
                decision="reject",
                rejection_reason=status.outcome.value,
                inputs={
                    "symbol": sym,
                    "request_type": "open_orders",
                    "order_filters": list(query_scope.order_filters),
                },
                result={"auth_outcome": status.outcome.value},
                duration_ms=(_mono() - start) * 1000.0,
            )
            return OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.AUTH_BLOCKED,
                symbol=sym,
                message=status.reason or status.outcome.value,
                fetched_at_monotonic=start,
                snapshot_complete=False,
                pagination_complete=False,
                scope=query_scope,
            )

        if _open_orders_paged_transport_configured(self._transport, query_scope):
            parsed = _read_open_orders_paginated(
                self._transport,
                scope=query_scope,
                fetched_at=start,
                max_pages=max_pages,
            )
        else:
            env = self._transport.fetch_open_orders(sym)
            parsed = _parse_open_orders_envelope(
                env,
                symbol=sym,
                fetched_at=start,
                requested_filters=query_scope.order_filters,
            )
            if parsed.scope is None:
                parsed = replace(parsed, scope=query_scope)

        duration_ms = (_mono() - start) * 1000.0
        _log_open_orders(query_scope, parsed, duration_ms)
        return parsed

    def read_wallet(self, auth: PrivateReadAuthProbe, *, account_type: str = "UNIFIED") -> WalletReadResult:
        acct = account_type.strip().upper() or "UNIFIED"
        start = _mono()
        status = auth.probe()
        if not status.allows_private_read:
            log_decision(
                ComponentId.REST_ADAPTER,
                event_name="rest_read_wallet",
                message="wallet read blocked",
                decision="reject",
                rejection_reason=status.outcome.value,
                inputs={"request_type": "wallet_balance", "account_type": acct},
                result={"auth_outcome": status.outcome.value},
                duration_ms=(_mono() - start) * 1000.0,
            )
            return WalletReadResult(
                outcome=ExchangeReadOutcome.AUTH_BLOCKED,
                account_type=acct,
                message=status.reason or status.outcome.value,
                fetched_at_monotonic=start,
                snapshot_complete=False,
            )

        env = self._transport.fetch_wallet_balance(acct)
        duration_ms = (_mono() - start) * 1000.0
        parsed = _parse_wallet_envelope(env, account_type=acct, fetched_at=start)
        primary = parsed.primary_account
        log_decision(
            ComponentId.REST_ADAPTER,
            event_name="rest_read_wallet",
            message="wallet read completed",
            decision="accept" if parsed.ok else "reject",
            rejection_reason=None if parsed.ok else parsed.outcome.value,
            inputs={"request_type": "wallet_balance", "account_type": acct},
            result={
                "outcome": parsed.outcome.value,
                "snapshot_complete": parsed.snapshot_complete,
                "account_rows": len(parsed.accounts),
                "has_usdt_coin": bool(
                    primary and any(c.coin == "USDT" for c in primary.coins)
                ),
                "total_available_state": (
                    primary.total_available_balance.state.value if primary else "missing"
                ),
            },
            duration_ms=duration_ms,
        )
        return parsed

    def read_order_history(
        self,
        auth: PrivateReadAuthProbe,
        scope: HistoryQueryScope,
        *,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> OrderHistoryReadResult:
        sym = scope.symbol.strip().upper()
        start = _mono()
        status = auth.probe()
        if not status.allows_private_read:
            log_decision(
                ComponentId.REST_ADAPTER,
                event_name="rest_read_order_history",
                message="order history read blocked",
                decision="reject",
                rejection_reason=status.outcome.value,
                inputs={"symbol": sym, "request_type": "order_history"},
                result={"auth_outcome": status.outcome.value},
                duration_ms=(_mono() - start) * 1000.0,
            )
            return OrderHistoryReadResult(
                outcome=ExchangeReadOutcome.AUTH_BLOCKED,
                symbol=sym,
                scope=scope,
                message=status.reason or status.outcome.value,
                fetched_at_monotonic=start,
                snapshot_complete=False,
            )
        parsed = _read_order_history_paginated(
            self._transport,
            scope=scope,
            fetched_at=start,
            max_pages=max_pages,
        )
        _log_order_history(scope, parsed, (_mono() - start) * 1000.0)
        return parsed

    def read_execution_history(
        self,
        auth: PrivateReadAuthProbe,
        scope: HistoryQueryScope,
        *,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> ExecutionHistoryReadResult:
        sym = scope.symbol.strip().upper()
        start = _mono()
        status = auth.probe()
        if not status.allows_private_read:
            log_decision(
                ComponentId.REST_ADAPTER,
                event_name="rest_read_execution_history",
                message="execution history read blocked",
                decision="reject",
                rejection_reason=status.outcome.value,
                inputs={"symbol": sym, "request_type": "execution_list"},
                result={"auth_outcome": status.outcome.value},
                duration_ms=(_mono() - start) * 1000.0,
            )
            return ExecutionHistoryReadResult(
                outcome=ExchangeReadOutcome.AUTH_BLOCKED,
                symbol=sym,
                scope=scope,
                message=status.reason or status.outcome.value,
                fetched_at_monotonic=start,
                snapshot_complete=False,
            )
        parsed = _read_execution_history_paginated(
            self._transport,
            scope=scope,
            fetched_at=start,
            max_pages=max_pages,
        )
        _log_execution_history(scope, parsed, (_mono() - start) * 1000.0)
        return parsed

    def read_exchange_snapshot(self, symbol: str, auth: PrivateReadAuthProbe) -> ReadonlyExchangeSnapshot:
        fetched = _mono()
        instrument = self.read_instrument_meta(symbol)
        positions = self.read_positions(symbol, auth)
        ref_price, _ = self.read_reference_price(symbol)
        read_error: str | None = None
        if positions.outcome == ExchangeReadOutcome.AUTH_BLOCKED:
            read_error = positions.message
        elif not positions.ok and not instrument.ok:
            read_error = positions.message or instrument.message
        return ReadonlyExchangeSnapshot(
            symbol=symbol.strip().upper(),
            instrument=instrument,
            positions=positions,
            reference_price=ref_price,
            read_error=read_error,
            fetched_at_monotonic=fetched,
        )


def _parse_instrument_envelope(
    env: TransportEnvelope,
    *,
    symbol: str,
) -> tuple[ExchangeReadOutcome, Any, int | None, str | None]:
    if not env.ok:
        if env.ret_code is not None and env.ret_code != 0:
            return ExchangeReadOutcome.EXCHANGE_ERROR, None, env.ret_code, env.message
        return ExchangeReadOutcome.UNAVAILABLE, None, env.ret_code, env.message
    payload = env.payload
    if isinstance(payload, dict) and "tick_size" in payload:
        meta = normalize_instrument_from_public_api_payload(payload, symbol=symbol)
    else:
        meta = normalize_instrument_from_public_api_payload(
            payload if isinstance(payload, dict) else None,
            symbol=symbol,
        )
    if meta is None:
        if isinstance(payload, dict) and payload.get("retCode") not in (None, 0):
            return (
                ExchangeReadOutcome.EXCHANGE_ERROR,
                None,
                int(payload.get("retCode") or -1),
                str(payload.get("retMsg") or ""),
            )
        return ExchangeReadOutcome.INVALID_PAYLOAD, None, env.ret_code, env.message or "invalid_instrument_meta"
    return ExchangeReadOutcome.SUCCESS, meta, env.ret_code, None


def _parse_positions_envelope(
    env: TransportEnvelope,
    *,
    symbol: str,
    fetched_at: float,
) -> PositionsReadResult:
    sym = symbol.strip().upper()
    if not env.ok:
        outcome = ExchangeReadOutcome.EXCHANGE_ERROR if env.ret_code not in (None, 0) else ExchangeReadOutcome.UNAVAILABLE
        return PositionsReadResult(
            outcome=outcome,
            symbol=sym,
            ret_code=env.ret_code,
            message=env.message,
            fetched_at_monotonic=fetched_at,
            source=env.source,
            transport_status="read_failed",
            data_validity="unknown",
        )
    payload = env.payload
    if isinstance(payload, dict) and payload.get("ok") is False:
        return PositionsReadResult(
            outcome=ExchangeReadOutcome.EXCHANGE_ERROR,
            symbol=sym,
            message=str(payload.get("reason") or payload.get("retMsg") or "positions_failed"),
            fetched_at_monotonic=fetched_at,
            source=str(payload.get("source") or env.source),
            transport_status="exchange_error",
            data_validity="unknown",
        )
    rows: list[Any]
    if isinstance(payload, dict) and ("long" in payload or "short" in payload):
        from .normalize import normalize_position_row

        long_legs = tuple(
            normalize_position_row(r) for r in (payload.get("long") or []) if isinstance(r, dict)
        )
        short_legs = tuple(
            normalize_position_row(r) for r in (payload.get("short") or []) if isinstance(r, dict)
        )
        return PositionsReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol=sym,
            long_legs=long_legs,
            short_legs=short_legs,
            fetched_at_monotonic=fetched_at,
            source=str(payload.get("source") or "bybit_position_list"),
            transport_status="success",
            data_validity="valid",
            exchange_time_ms=_response_exchange_ms(env),
        )
    if isinstance(payload, list):
        long_legs, short_legs, invalid = split_position_rows_with_integrity(payload, symbol=sym)
        if invalid > 0:
            outcome = ExchangeReadOutcome.INCOMPLETE_DATA if (long_legs or short_legs) else ExchangeReadOutcome.INVALID_PAYLOAD
            return PositionsReadResult(
                outcome=outcome,
                symbol=sym,
                long_legs=long_legs,
                short_legs=short_legs,
                fetched_at_monotonic=fetched_at,
                source=env.source or "bybit_position_list",
                transport_status="success",
                data_validity="partial_invalid" if long_legs or short_legs else "invalid_shape",
                message="positions_rows_partially_invalid",
            )
        return PositionsReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol=sym,
            long_legs=long_legs,
            short_legs=short_legs,
            fetched_at_monotonic=fetched_at,
            source=env.source or "bybit_position_list",
            transport_status="success",
            data_validity="valid",
            exchange_time_ms=_response_exchange_ms(env),
        )
    return PositionsReadResult(
        outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
        symbol=sym,
        message="positions_payload_invalid",
        fetched_at_monotonic=fetched_at,
        source=env.source,
        transport_status="success",
        data_validity="invalid_shape",
    )


def _log_open_orders(scope: OpenOrdersQueryScope, parsed: OpenOrdersReadResult, duration_ms: float) -> None:
    stats = parsed.stats
    log_decision(
        ComponentId.REST_ADAPTER,
        event_name="rest_read_open_orders",
        message="open orders read completed",
        decision="accept" if parsed.ok else "reject",
        rejection_reason=None if parsed.ok else parsed.outcome.value,
        inputs={
            "symbol": scope.symbol.strip().upper(),
            "request_type": "open_orders",
            "order_filters": list(scope.order_filters),
        },
        result={
            "outcome": parsed.outcome.value,
            "message": parsed.message,
            "ret_code": parsed.ret_code,
            "source": parsed.source,
            "exchange_time_ms": parsed.exchange_time_ms,
            "order_count": len(parsed.orders),
            "confirmed_empty": parsed.confirmed_empty,
            "snapshot_complete": parsed.snapshot_complete,
            "pagination_complete": parsed.pagination_complete,
            "page_count": stats.page_count if stats else None,
            "raw_row_count": stats.raw_row_count if stats else None,
            "invalid_record_count": stats.invalid_record_count if stats else None,
            "termination_reason": stats.termination_reason.value if stats and stats.termination_reason else None,
        },
        duration_ms=duration_ms,
    )


def _log_order_history(scope: HistoryQueryScope, parsed: OrderHistoryReadResult, duration_ms: float) -> None:
    stats = parsed.stats
    log_decision(
        ComponentId.REST_ADAPTER,
        event_name="rest_read_order_history",
        message="order history read completed",
        decision="accept" if parsed.ok else "reject",
        rejection_reason=None if parsed.ok else parsed.outcome.value,
        inputs={"symbol": scope.symbol.strip().upper(), "request_type": "order_history"},
        result={
            "outcome": parsed.outcome.value,
            "record_count": len(parsed.orders),
            "snapshot_complete": parsed.snapshot_complete,
            "page_count": stats.page_count if stats else None,
            "invalid_record_count": parsed.invalid_record_count,
            "termination_reason": stats.termination_reason.value if stats and stats.termination_reason else None,
        },
        duration_ms=duration_ms,
    )


def _log_execution_history(scope: HistoryQueryScope, parsed: ExecutionHistoryReadResult, duration_ms: float) -> None:
    stats = parsed.stats
    log_decision(
        ComponentId.REST_ADAPTER,
        event_name="rest_read_execution_history",
        message="execution history read completed",
        decision="accept" if parsed.ok else "reject",
        rejection_reason=None if parsed.ok else parsed.outcome.value,
        inputs={"symbol": scope.symbol.strip().upper(), "request_type": "execution_list"},
        result={
            "outcome": parsed.outcome.value,
            "record_count": len(parsed.executions),
            "snapshot_complete": parsed.snapshot_complete,
            "duplicate_suppressed": parsed.duplicate_suppressed,
            "execution_conflict_count": parsed.execution_conflict_count,
            "page_count": stats.page_count if stats else None,
            "invalid_record_count": parsed.invalid_record_count,
            "termination_reason": stats.termination_reason.value if stats and stats.termination_reason else None,
        },
        duration_ms=duration_ms,
    )


def _read_open_orders_paginated(
    transport: ReadonlyBybitRestTransport,
    *,
    scope: OpenOrdersQueryScope,
    fetched_at: float,
    max_pages: int,
) -> OpenOrdersReadResult:
    sym = scope.symbol.strip().upper()
    filter_pages: list[tuple[str, list[Any]]] = []
    filters_complete: list[str] = []
    total_pages = 0
    exchange_times: list[int | None] = []
    raw_rows = 0
    pagination_complete = True
    term_reason = None
    for order_filter in scope.order_filters:
        agg = paginate_cursor_pages(
            fetch_page=lambda cur, filt=order_filter: transport.fetch_open_orders_page(
                open_orders_page_key(sym, filt, cur)
            ),
            max_pages=max_pages,
        )
        exchange_times.append(agg.exchange_time_ms)
        total_pages += agg.page_count
        raw_rows += agg.raw_row_count
        if not agg.pagination_complete:
            pagination_complete = False
            term_reason = agg.termination_reason
        elif agg.saw_success_page or agg.page_count == 0:
            filters_complete.append(order_filter)
        filter_pages.append((order_filter, agg.rows))
    completed_at = _mono()
    stats = PaginatedReadStats(
        page_count=total_pages,
        raw_row_count=raw_rows,
        filters_queried=scope.order_filters,
        filters_complete=tuple(filters_complete),
        pagination_complete=pagination_complete,
        termination_reason=term_reason,
        request_started_monotonic=fetched_at,
        request_completed_monotonic=completed_at,
    )
    if not pagination_complete:
        return OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_PAGINATION,
            symbol=sym,
            message="open_orders_pagination_incomplete",
            fetched_at_monotonic=fetched_at,
            source="bybit_open_orders",
            snapshot_complete=False,
            pagination_complete=False,
            scope=scope,
            stats=stats,
        )
    conflicts = count_open_order_id_conflicts(filter_pages)
    if conflicts > 0:
        return OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.DATA_CONFLICT,
            symbol=sym,
            message="open_orders_order_id_conflicting_facts",
            fetched_at_monotonic=fetched_at,
            source="bybit_open_orders",
            snapshot_complete=False,
            pagination_complete=False,
            scope=scope,
            stats=stats,
        )
    orders = merge_open_order_items(symbol=sym, order_filter_pages=filter_pages)
    return OpenOrdersReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol=sym,
        orders=orders,
        fetched_at_monotonic=fetched_at,
        source="bybit_open_orders",
        snapshot_complete=True,
        pagination_complete=True,
        scope=scope,
        stats=replace(stats, normalized_row_count=len(orders)),
        exchange_time_ms=earliest_exchange_ms(exchange_times),
    )


def _read_order_history_paginated(
    transport: ReadonlyBybitRestTransport,
    *,
    scope: HistoryQueryScope,
    fetched_at: float,
    max_pages: int,
) -> OrderHistoryReadResult:
    sym = scope.symbol.strip().upper()
    agg = paginate_cursor_pages(
        fetch_page=lambda cur: transport.fetch_order_history(
            history_scope_key(replace(scope, cursor=cur))
        ),
        initial_cursor=scope.cursor,
        max_pages=max_pages,
    )
    completed_at = _mono()
    stats = PaginatedReadStats(
        page_count=agg.page_count,
        raw_row_count=agg.raw_row_count,
        pagination_complete=agg.pagination_complete,
        termination_reason=agg.termination_reason,
        request_started_monotonic=fetched_at,
        request_completed_monotonic=completed_at,
    )
    if not agg.saw_success_page and agg.last_error:
        outcome = ExchangeReadOutcome.UNAVAILABLE
        if "not_configured" not in (agg.last_error or ""):
            outcome = ExchangeReadOutcome.EXCHANGE_ERROR
        return OrderHistoryReadResult(
            outcome=outcome,
            symbol=sym,
            scope=scope,
            message=agg.last_error,
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            stats=stats,
        )
    if not agg.pagination_complete:
        return OrderHistoryReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_PAGINATION,
            symbol=sym,
            scope=scope,
            message="order_history_pagination_incomplete",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            next_page_cursor=agg.next_page_cursor,
            stats=stats,
        )
    raw_rows = [r for r in agg.rows if isinstance(r, dict)]
    if count_historical_order_id_conflicts(raw_rows) > 0:
        return OrderHistoryReadResult(
            outcome=ExchangeReadOutcome.DATA_CONFLICT,
            symbol=sym,
            scope=scope,
            message="order_history_order_id_conflicting_facts",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            stats=stats,
        )
    orders, invalid = _parse_rows_with_integrity(raw_rows, normalize_historical_order_row)
    stats = replace(stats, normalized_row_count=len(orders), invalid_record_count=invalid)
    if raw_rows and not orders:
        return OrderHistoryReadResult(
            outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
            symbol=sym,
            scope=scope,
            message="order_history_rows_unparseable",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            invalid_record_count=invalid,
            stats=stats,
        )
    if invalid > 0:
        return OrderHistoryReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_DATA,
            symbol=sym,
            scope=scope,
            orders=orders,
            message="order_history_partial_parse",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            invalid_record_count=invalid,
            raw_orders=tuple(raw_rows),
            stats=stats,
        )
    return OrderHistoryReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol=sym,
        scope=scope,
        orders=orders,
        fetched_at_monotonic=fetched_at,
        snapshot_complete=True,
        raw_orders=tuple(raw_rows),
        stats=replace(stats, normalized_row_count=len(orders)),
    )


def _read_execution_history_paginated(
    transport: ReadonlyBybitRestTransport,
    *,
    scope: HistoryQueryScope,
    fetched_at: float,
    max_pages: int,
) -> ExecutionHistoryReadResult:
    sym = scope.symbol.strip().upper()
    agg = paginate_cursor_pages(
        fetch_page=lambda cur: transport.fetch_execution_list(
            history_scope_key(replace(scope, cursor=cur))
        ),
        initial_cursor=scope.cursor,
        max_pages=max_pages,
    )
    completed_at = _mono()
    stats = PaginatedReadStats(
        page_count=agg.page_count,
        raw_row_count=agg.raw_row_count,
        pagination_complete=agg.pagination_complete,
        termination_reason=agg.termination_reason,
        request_started_monotonic=fetched_at,
        request_completed_monotonic=completed_at,
    )
    if not agg.saw_success_page and agg.last_error:
        return ExecutionHistoryReadResult(
            outcome=ExchangeReadOutcome.UNAVAILABLE,
            symbol=sym,
            scope=scope,
            message=agg.last_error,
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            stats=stats,
        )
    if not agg.pagination_complete:
        return ExecutionHistoryReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_PAGINATION,
            symbol=sym,
            scope=scope,
            message="execution_history_pagination_incomplete",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            next_page_cursor=agg.next_page_cursor,
            stats=stats,
            raw_row_count=agg.raw_row_count,
        )
    raw_rows = [r for r in agg.rows if isinstance(r, dict)]
    deduped, dupes, conflicts = classify_execution_rows(raw_rows, symbol=sym, order_id=scope.order_id)
    stats = replace(
        stats,
        duplicate_suppressed=dupes,
        execution_conflict_count=conflicts,
        raw_row_count=len(raw_rows),
    )
    if conflicts > 0:
        return ExecutionHistoryReadResult(
            outcome=ExchangeReadOutcome.DATA_CONFLICT,
            symbol=sym,
            scope=scope,
            message="execution_id_conflicting_facts",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            duplicate_suppressed=dupes,
            execution_conflict_count=conflicts,
            raw_row_count=len(raw_rows),
            stats=stats,
        )
    executions, invalid = _parse_rows_with_integrity(deduped, normalize_execution_row)
    stats = replace(stats, normalized_row_count=len(executions), invalid_record_count=invalid)
    if deduped and not executions:
        return ExecutionHistoryReadResult(
            outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
            symbol=sym,
            scope=scope,
            message="execution_rows_unparseable",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            duplicate_suppressed=dupes,
            raw_row_count=len(raw_rows),
            invalid_record_count=invalid,
            stats=stats,
        )
    if invalid > 0:
        return ExecutionHistoryReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_DATA,
            symbol=sym,
            scope=scope,
            executions=executions,
            message="execution_history_partial_parse",
            fetched_at_monotonic=fetched_at,
            snapshot_complete=False,
            duplicate_suppressed=dupes,
            raw_row_count=len(raw_rows),
            invalid_record_count=invalid,
            stats=stats,
        )
    return ExecutionHistoryReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        symbol=sym,
        scope=scope,
        executions=executions,
        fetched_at_monotonic=fetched_at,
        snapshot_complete=True,
        duplicate_suppressed=dupes,
        raw_row_count=len(raw_rows),
        stats=replace(stats, normalized_row_count=len(executions)),
    )


def _parse_open_orders_envelope(
    env: TransportEnvelope,
    *,
    symbol: str,
    fetched_at: float,
    requested_filters: tuple[str, ...] = ("Order", "StopOrder"),
) -> OpenOrdersReadResult:
    sym = symbol.strip().upper()
    completed_at = _mono()
    if not env.ok:
        outcome = ExchangeReadOutcome.EXCHANGE_ERROR if env.ret_code not in (None, 0) else ExchangeReadOutcome.UNAVAILABLE
        return OpenOrdersReadResult(
            outcome=outcome,
            symbol=sym,
            ret_code=env.ret_code,
            message=env.message,
            fetched_at_monotonic=fetched_at,
            source=env.source,
            snapshot_complete=False,
            pagination_complete=False,
            stats=PaginatedReadStats(
                filters_queried=requested_filters,
                request_started_monotonic=fetched_at,
                request_completed_monotonic=completed_at,
            ),
        )
    payload = env.payload
    if not isinstance(payload, dict):
        return OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
            symbol=sym,
            message="open_orders_payload_invalid",
            fetched_at_monotonic=fetched_at,
            source=env.source,
            snapshot_complete=False,
            pagination_complete=False,
        )
    if payload.get("ok") is False:
        return OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.EXCHANGE_ERROR,
            symbol=sym,
            message=str(payload.get("reason") or payload.get("retMsg") or "open_orders_failed"),
            fetched_at_monotonic=fetched_at,
            source=str(payload.get("source") or env.source),
            snapshot_complete=False,
            pagination_complete=False,
        )
    pages = payload.get("pages")
    if isinstance(pages, list):
        filter_pages: list[tuple[str, list[Any]]] = []
        pagination_complete = True
        present_filters: set[str] = set()
        for page in pages:
            if not isinstance(page, dict):
                continue
            order_filter = str(page.get("order_filter") or "Order")
            present_filters.add(order_filter)
            rows = list(page.get("rows") or [])
            filter_pages.append((order_filter, rows))
            if page.get("pagination_complete") is False:
                pagination_complete = False
        missing = set(requested_filters) - present_filters
        if missing:
            return OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.INCOMPLETE_DATA,
                symbol=sym,
                message="open_orders_filter_missing",
                fetched_at_monotonic=fetched_at,
                source=env.source or "bybit_open_orders",
                snapshot_complete=False,
                pagination_complete=False,
                stats=PaginatedReadStats(
                    filters_queried=requested_filters,
                    filters_complete=tuple(present_filters & set(requested_filters)),
                    request_started_monotonic=fetched_at,
                    request_completed_monotonic=completed_at,
                ),
            )
        filter_pages = [(f, rows) for f, rows in filter_pages if f in requested_filters]
        if not pagination_complete:
            return OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.INCOMPLETE_PAGINATION,
                symbol=sym,
                message="open_orders_pagination_incomplete",
                fetched_at_monotonic=fetched_at,
                source=env.source or "bybit_open_orders",
                snapshot_complete=False,
                pagination_complete=False,
                stats=PaginatedReadStats(
                    filters_queried=requested_filters,
                    filters_complete=tuple(f for f, _ in filter_pages),
                    pagination_complete=False,
                    request_started_monotonic=fetched_at,
                    request_completed_monotonic=completed_at,
                ),
            )
        conflicts = count_open_order_id_conflicts(filter_pages)
        if conflicts > 0:
            return OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.DATA_CONFLICT,
                symbol=sym,
                message="open_orders_order_id_conflicting_facts",
                fetched_at_monotonic=fetched_at,
                source=env.source or "bybit_open_orders",
                snapshot_complete=False,
                pagination_complete=False,
                stats=PaginatedReadStats(
                    filters_queried=requested_filters,
                    request_started_monotonic=fetched_at,
                    request_completed_monotonic=completed_at,
                ),
            )
        orders = merge_open_order_items(symbol=sym, order_filter_pages=filter_pages)
        raw_count = sum(len(rows) for _, rows in filter_pages)
        return OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol=sym,
            orders=orders,
            fetched_at_monotonic=fetched_at,
            source=env.source or "bybit_open_orders",
            snapshot_complete=True,
            pagination_complete=True,
            stats=PaginatedReadStats(
                page_count=len(filter_pages),
                raw_row_count=raw_count,
                normalized_row_count=len(orders),
                filters_queried=requested_filters,
                filters_complete=requested_filters,
                pagination_complete=True,
                request_started_monotonic=fetched_at,
                request_completed_monotonic=completed_at,
            ),
            exchange_time_ms=_response_exchange_ms(env),
        )
    return OpenOrdersReadResult(
        outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
        symbol=sym,
        message="open_orders_pages_missing",
        fetched_at_monotonic=fetched_at,
        source=env.source,
        snapshot_complete=False,
        pagination_complete=False,
    )


def _parse_wallet_envelope(
    env: TransportEnvelope,
    *,
    account_type: str,
    fetched_at: float,
) -> WalletReadResult:
    acct = account_type.strip().upper() or "UNIFIED"
    if not env.ok:
        outcome = ExchangeReadOutcome.EXCHANGE_ERROR if env.ret_code not in (None, 0) else ExchangeReadOutcome.UNAVAILABLE
        return WalletReadResult(
            outcome=outcome,
            account_type=acct,
            ret_code=env.ret_code,
            message=env.message,
            fetched_at_monotonic=fetched_at,
            source=env.source,
            snapshot_complete=False,
        )
    payload = env.payload
    if not isinstance(payload, dict):
        return WalletReadResult(
            outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
            account_type=acct,
            message="wallet_payload_invalid",
            fetched_at_monotonic=fetched_at,
            source=env.source,
            snapshot_complete=False,
        )
    if payload.get("ok") is False:
        return WalletReadResult(
            outcome=ExchangeReadOutcome.EXCHANGE_ERROR,
            account_type=acct,
            ret_code=int(payload.get("retCode") or -1),
            message=str(payload.get("retMsg") or payload.get("reason") or "wallet_failed"),
            fetched_at_monotonic=fetched_at,
            source=env.source,
            snapshot_complete=False,
        )
    result: dict[str, Any] | None = None
    ret_code: int | None = None
    if payload.get("ok") is True and isinstance(payload.get("result"), dict):
        result = payload["result"]
        ret_code = int(payload["retCode"]) if payload.get("retCode") is not None else 0
    elif payload.get("retCode") == 0 and isinstance(payload.get("result"), dict):
        result = payload["result"]
        ret_code = 0
    elif "list" in payload:
        result = payload
        ret_code = 0
    if result is None:
        return WalletReadResult(
            outcome=ExchangeReadOutcome.INVALID_PAYLOAD,
            account_type=acct,
            message="wallet_result_missing",
            fetched_at_monotonic=fetched_at,
            source=env.source,
            snapshot_complete=False,
        )
    accounts = normalize_wallet_api_result(result, account_type=acct)
    if not accounts:
        return WalletReadResult(
            outcome=ExchangeReadOutcome.INCOMPLETE_DATA,
            account_type=acct,
            accounts=(),
            ret_code=ret_code,
            fetched_at_monotonic=fetched_at,
            source=env.source or "bybit_wallet_balance",
            snapshot_complete=False,
            raw_result=result,
        )
    return WalletReadResult(
        outcome=ExchangeReadOutcome.SUCCESS,
        account_type=acct,
        accounts=accounts,
        ret_code=ret_code,
        fetched_at_monotonic=fetched_at,
        source=env.source or "bybit_wallet_balance",
        snapshot_complete=True,
        raw_result=result,
    )