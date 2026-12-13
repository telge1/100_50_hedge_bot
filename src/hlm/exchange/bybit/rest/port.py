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
    PositionsReadResult,
    ReadonlyExchangeSnapshot,
)
from .normalize import normalize_instrument_from_public_api_payload, split_position_rows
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