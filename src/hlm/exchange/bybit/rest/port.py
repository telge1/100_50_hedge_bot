"""Read-only Bybit REST snapshot port."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from hlm.observability import ComponentId, log_decision

from .auth import PrivateReadAuthProbe
from .models import (
    ExchangeReadOutcome,
    InstrumentReadResult,
    OpenOrdersReadResult,
    PositionsReadResult,
    ReadonlyExchangeSnapshot,
    WalletReadResult,
)
from .normalize import (
    merge_open_order_items,
    normalize_instrument_from_public_api_payload,
    normalize_wallet_api_result,
    split_position_rows,
)
from .transport import ReadonlyBybitRestTransport, TransportEnvelope


def _mono() -> float:
    return time.monotonic()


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

    def read_open_orders(self, symbol: str, auth: PrivateReadAuthProbe) -> OpenOrdersReadResult:
        sym = symbol.strip().upper()
        start = _mono()
        status = auth.probe()
        if not status.allows_private_read:
            log_decision(
                ComponentId.REST_ADAPTER,
                event_name="rest_read_open_orders",
                message="open orders read blocked",
                decision="reject",
                rejection_reason=status.outcome.value,
                inputs={"symbol": sym, "request_type": "open_orders"},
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
            )

        env = self._transport.fetch_open_orders(sym)
        duration_ms = (_mono() - start) * 1000.0
        parsed = _parse_open_orders_envelope(env, symbol=sym, fetched_at=start)
        log_decision(
            ComponentId.REST_ADAPTER,
            event_name="rest_read_open_orders",
            message="open orders read completed",
            decision="accept" if parsed.ok else "reject",
            rejection_reason=None if parsed.ok else parsed.outcome.value,
            inputs={"symbol": sym, "request_type": "open_orders"},
            result={
                "outcome": parsed.outcome.value,
                "order_count": len(parsed.orders),
                "confirmed_empty": parsed.confirmed_empty,
                "snapshot_complete": parsed.snapshot_complete,
                "pagination_complete": parsed.pagination_complete,
            },
            duration_ms=duration_ms,
        )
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
        )
    if isinstance(payload, list):
        long_legs, short_legs = split_position_rows(payload, symbol=sym)
        return PositionsReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol=sym,
            long_legs=long_legs,
            short_legs=short_legs,
            fetched_at_monotonic=fetched_at,
            source=env.source or "bybit_position_list",
            transport_status="success",
            data_validity="valid",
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


def _parse_open_orders_envelope(
    env: TransportEnvelope,
    *,
    symbol: str,
    fetched_at: float,
) -> OpenOrdersReadResult:
    sym = symbol.strip().upper()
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
        for page in pages:
            if not isinstance(page, dict):
                continue
            order_filter = str(page.get("order_filter") or "Order")
            rows = list(page.get("rows") or [])
            filter_pages.append((order_filter, rows))
            if page.get("pagination_complete") is False:
                pagination_complete = False
        if not pagination_complete:
            return OpenOrdersReadResult(
                outcome=ExchangeReadOutcome.INCOMPLETE_PAGINATION,
                symbol=sym,
                message="open_orders_pagination_incomplete",
                fetched_at_monotonic=fetched_at,
                source=env.source or "bybit_open_orders",
                snapshot_complete=False,
                pagination_complete=False,
            )
        orders = merge_open_order_items(symbol=sym, order_filter_pages=filter_pages)
        return OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.SUCCESS,
            symbol=sym,
            orders=orders,
            fetched_at_monotonic=fetched_at,
            source=env.source or "bybit_open_orders",
            snapshot_complete=True,
            pagination_complete=True,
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