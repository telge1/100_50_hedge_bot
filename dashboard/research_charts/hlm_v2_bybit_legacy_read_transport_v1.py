"""Read-only legacy delegate transport for V2 REST cutover (dashboard-owned)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

from hlm.exchange.bybit.rest import TransportEnvelope


def _split_open_orders_to_pages(orders_payload: dict[str, Any]) -> dict[str, Any]:
    if not orders_payload.get("ok"):
        return {
            "ok": False,
            "reason": orders_payload.get("reason") or orders_payload.get("retMsg") or "open_orders_failed",
        }
    regular: list[Any] = []
    stop_rows: list[Any] = []
    for row in orders_payload.get("orders") or []:
        if not isinstance(row, dict):
            continue
        item = {"info": row}
        if str(row.get("stopOrderType") or "") or str(row.get("triggerPrice") or ""):
            stop_rows.append(item)
        else:
            regular.append(item)
    return {
        "pages": [
            {"order_filter": "Order", "rows": regular, "pagination_complete": True},
            {"order_filter": "StopOrder", "rows": stop_rows, "pagination_complete": True},
        ]
    }


@dataclass
class LegacyReadonlyTransportDeps:
    fetch_positions: Callable[[str], dict[str, Any]]
    fetch_open_orders: Callable[[str], dict[str, Any]]
    fetch_wallet_balance: Callable[[], dict[str, Any]]
    get_instrument_meta: Callable[[str], dict[str, Any] | None]
    fetch_linear_last_price_public: Callable[[str], Decimal | None]
    fetch_open_orders_page: Callable[[str], TransportEnvelope] | None = None


class LegacyReadonlyBybitTransport:
    """Maps authoritative readonly helpers to ``ReadonlyBybitRestTransport`` envelopes."""

    def __init__(self, deps: LegacyReadonlyTransportDeps) -> None:
        self._deps = deps

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        meta = self._deps.get_instrument_meta(sym)
        if meta is None:
            return TransportEnvelope(ok=False, message="instrument_meta_unavailable", source="legacy_readonly")
        return TransportEnvelope(ok=True, payload=meta, source="bybit_instruments_info_public")

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        px = self._deps.fetch_linear_last_price_public(sym)
        if px is None:
            return TransportEnvelope(ok=False, message="ticker_unavailable", source="legacy_readonly")
        return TransportEnvelope(ok=True, payload={"lastPrice": format(px, "f")}, source="legacy_readonly")

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        raw = self._deps.fetch_positions(sym)
        if not raw.get("ok"):
            return TransportEnvelope(
                ok=False,
                message=str(raw.get("reason") or "positions_failed"),
                source="legacy_readonly",
            )
        return TransportEnvelope(
            ok=True,
            payload={"long": raw.get("long") or [], "short": raw.get("short") or [], "source": raw.get("source")},
            source=str(raw.get("source") or "bybit_position_list"),
            extra={"exchange_time_ms": raw.get("exchange_time_ms")},
        )

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        raw = self._deps.fetch_open_orders(sym)
        payload = _split_open_orders_to_pages(raw)
        if payload.get("ok") is False:
            return TransportEnvelope(ok=False, message=str(payload.get("reason")), source="legacy_readonly")
        return TransportEnvelope(
            ok=True,
            payload=payload,
            source="bybit_open_orders",
            extra={"exchange_time_ms": raw.get("exchange_time_ms")},
        )

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        if self._deps.fetch_open_orders_page is not None:
            return self._deps.fetch_open_orders_page(scope_key)
        return TransportEnvelope(ok=False, message="open_orders_page_not_configured", source="legacy_readonly")

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        raw = self._deps.fetch_wallet_balance()
        if not raw.get("ok"):
            return TransportEnvelope(
                ok=False,
                message=str(raw.get("retMsg") or "wallet_failed"),
                ret_code=raw.get("retCode"),
                source="legacy_readonly",
            )
        return TransportEnvelope(ok=True, payload=raw, source="legacy_readonly")

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        return TransportEnvelope(ok=False, message="order_history_not_via_bundle", source="legacy_readonly")

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        return TransportEnvelope(ok=False, message="execution_list_not_via_bundle", source="legacy_readonly")


def default_legacy_readonly_deps() -> LegacyReadonlyTransportDeps:
    from . import hlm_bybit_readonly_v1 as ro
    from . import hlm_instrument_precision_v1 as inst

    return LegacyReadonlyTransportDeps(
        fetch_positions=ro.fetch_positions,
        fetch_open_orders=ro.fetch_open_orders,
        fetch_wallet_balance=ro.fetch_wallet_balance,
        get_instrument_meta=lambda sym: inst.get_instrument_meta(sym, allow_fetch=True),
        fetch_linear_last_price_public=inst.fetch_linear_last_price_public,
    )