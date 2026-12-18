"""Normalization — behavioral parity with legacy ``599d08ef`` read parsers."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

from .models import (
    AccountWalletSnapshot,
    CoinWalletSnapshot,
    ExecutionSnapshot,
    HistoricalOrderSnapshot,
    InstrumentMeta,
    MonetaryAmount,
    MonetaryFieldState,
    OpenOrderSnapshot,
    PositionLegSnapshot,
)


def normalize_position_row(raw: dict[str, Any]) -> PositionLegSnapshot:
    """Mirror ``hlm_bybit_readonly_v1._normalize_position_row``."""
    size = Decimal(str(raw.get("size") or "0"))
    return PositionLegSnapshot(
        symbol=str(raw.get("symbol") or "").upper(),
        position_idx=int(raw.get("positionIdx") or 0),
        side=str(raw.get("side") or ""),
        size=format(size, "f"),
        avg_price=str(raw.get("avgPrice") or ""),
        mark_price=str(raw.get("markPrice") or ""),
        liq_price=str(raw.get("liqPrice") or ""),
        position_status=str(raw.get("positionStatus") or ""),
        is_reduce_only=bool(raw.get("isReduceOnly")),
        leverage=str(raw.get("leverage") or ""),
        seq=raw.get("seq"),
    )


def _position_row_parseable(raw: dict[str, Any]) -> bool:
    try:
        Decimal(str(raw.get("size") or "0"))
    except Exception:
        return False
    sym = str(raw.get("symbol") or "").strip()
    return bool(sym)


def split_position_rows(
    rows: list[Any],
    *,
    symbol: str,
) -> tuple[tuple[PositionLegSnapshot, ...], tuple[PositionLegSnapshot, ...]]:
    """Mirror ``hlm_bybit_readonly_v1.fetch_positions`` leg split."""
    long_rows: list[PositionLegSnapshot] = []
    short_rows: list[PositionLegSnapshot] = []
    for row in rows or []:
        info = row.get("info") if isinstance(row, dict) and row.get("info") else row
        norm = normalize_position_row(info if isinstance(info, dict) else row if isinstance(row, dict) else {})
        idx = norm.position_idx
        if idx == 1:
            long_rows.append(norm)
        elif idx == 2:
            short_rows.append(norm)
    return tuple(long_rows), tuple(short_rows)


def split_position_rows_with_integrity(
    rows: list[Any],
    *,
    symbol: str,
) -> tuple[tuple[PositionLegSnapshot, ...], tuple[PositionLegSnapshot, ...], int]:
    """Return leg tuples and count of rows that could not be parsed (fail-closed)."""
    sym = symbol.strip().upper()
    invalid = 0
    long_rows: list[PositionLegSnapshot] = []
    short_rows: list[PositionLegSnapshot] = []
    for row in rows or []:
        info = row.get("info") if isinstance(row, dict) and row.get("info") else row
        if not isinstance(info, dict):
            invalid += 1
            continue
        if not _position_row_parseable(info):
            invalid += 1
            continue
        norm = normalize_position_row(info if info.get("symbol") else {**info, "symbol": sym})
        idx = norm.position_idx
        if idx == 1:
            long_rows.append(norm)
        elif idx == 2:
            short_rows.append(norm)
    return tuple(long_rows), tuple(short_rows), invalid


def count_historical_order_id_conflicts(rows: list[dict[str, Any]]) -> int:
    fingerprints: dict[str, tuple[str, ...]] = {}
    conflicts = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        oid = str(row.get("orderId") or "").strip()
        if not oid:
            continue
        fp = (
            str(row.get("orderStatus") or ""),
            str(row.get("updatedTime") or ""),
            str(row.get("qty") or ""),
            str(row.get("cumExecQty") or ""),
        )
        prev = fingerprints.get(oid)
        if prev is not None and prev != fp:
            conflicts += 1
        else:
            fingerprints[oid] = fp
    return conflicts


def normalize_instrument_from_list_item(item: dict[str, Any], *, symbol: str) -> InstrumentMeta | None:
    """Mirror ``hlm_instrument_precision_v1.fetch_linear_instrument_public`` row parse."""
    sym = str(symbol or "").strip().upper()
    pf = item.get("priceFilter") or {}
    lot = item.get("lotSizeFilter") or {}
    tick = pf.get("tickSize")
    if tick in (None, ""):
        return None
    min_notional = lot.get("minNotionalValue") or lot.get("minNotional")
    return InstrumentMeta(
        symbol=sym,
        price_scale=int(item.get("priceScale") or 0),
        tick_size=str(tick),
        min_price=str(pf.get("minPrice") or ""),
        max_price=str(pf.get("maxPrice") or ""),
        qty_step=str(lot.get("qtyStep") or ""),
        min_order_qty=str(lot.get("minOrderQty") or ""),
        min_notional_value=str(min_notional or ""),
        source="bybit_instruments_info_public",
    )


def normalize_instrument_from_public_api_payload(
    payload: dict[str, Any] | None,
    *,
    symbol: str,
) -> InstrumentMeta | None:
    if not payload or not isinstance(payload, dict):
        return None
    rc = payload.get("retCode")
    if rc is not None and rc != 0:
        return None
    if "price_scale" in payload and "result" not in payload:
        return InstrumentMeta(
            symbol=str(payload.get("symbol") or symbol).upper(),
            price_scale=int(payload.get("price_scale") or 0),
            tick_size=str(payload.get("tick_size") or ""),
            min_price=str(payload.get("min_price") or ""),
            max_price=str(payload.get("max_price") or ""),
            qty_step=str(payload.get("qty_step") or ""),
            min_order_qty=str(payload.get("min_order_qty") or ""),
            min_notional_value=str(payload.get("min_notional_value") or ""),
            source=str(payload.get("source") or "bybit_instruments_info_public"),
        )
    row = (payload.get("result") or {}).get("list") or []
    if not row:
        return None
    item = row[0]
    if not isinstance(item, dict):
        return None
    return normalize_instrument_from_list_item(item, symbol=symbol)


def normalize_open_order_info(info: dict[str, Any]) -> OpenOrderSnapshot | None:
    """Mirror ``hlm_bybit_readonly_v1.fetch_open_orders`` row normalization."""
    if not isinstance(info, dict):
        return None
    trig_raw = info.get("triggerDirection")
    trigger_direction: int | None
    if trig_raw in (None, ""):
        trigger_direction = None
    else:
        try:
            trigger_direction = int(trig_raw)
        except (TypeError, ValueError):
            trigger_direction = None
    return OpenOrderSnapshot(
        order_id=str(info.get("orderId") or ""),
        order_link_id=str(info.get("orderLinkId") or ""),
        symbol=str(info.get("symbol") or "").upper(),
        side=str(info.get("side") or ""),
        position_idx=int(info.get("positionIdx") or 0),
        order_status=str(info.get("orderStatus") or ""),
        order_type=str(info.get("orderType") or ""),
        price=info.get("price"),
        trigger_price=str(info.get("triggerPrice") or ""),
        qty=str(info.get("qty") or ""),
        cum_exec_qty=str(info.get("cumExecQty") or ""),
        leaves_qty=str(info.get("leavesQty") or ""),
        updated_time=info.get("updatedTime"),
        create_time=info.get("createTime"),
        reduce_only=bool(info.get("reduceOnly")),
        stop_order_type=str(info.get("stopOrderType") or ""),
        trigger_direction=trigger_direction,
    )


def _open_order_row_fingerprint(info: dict[str, Any]) -> tuple[str, ...]:
    return (
        str(info.get("orderStatus") or ""),
        str(info.get("updatedTime") or ""),
        str(info.get("qty") or ""),
        str(info.get("leavesQty") or ""),
    )


def count_open_order_id_conflicts(
    order_filter_pages: list[tuple[str, list[Any]]],
) -> int:
    """Detect duplicate orderId rows with differing exchange facts (no resolution policy)."""
    fingerprints: dict[str, tuple[str, ...]] = {}
    conflicts = 0
    for _filt, part in order_filter_pages:
        for item in part or []:
            info = item.get("info") if isinstance(item, dict) and item.get("info") else item
            if not isinstance(info, dict):
                continue
            oid = str(info.get("orderId") or "").strip()
            if not oid:
                continue
            fp = _open_order_row_fingerprint(info)
            prev = fingerprints.get(oid)
            if prev is not None and prev != fp:
                conflicts += 1
            else:
                fingerprints[oid] = fp
    return conflicts


def merge_open_order_items(
    *,
    symbol: str,
    order_filter_pages: list[tuple[str, list[Any]]],
) -> tuple[OpenOrderSnapshot, ...]:
    """Merge Order + StopOrder pages with legacy orderId de-duplication."""
    sym = symbol.strip().upper()
    rows: list[Any] = []
    seen_ids: set[str] = set()
    for _filter, part in order_filter_pages:
        for item in part or []:
            info = item.get("info") if isinstance(item, dict) and item.get("info") else item
            if not isinstance(info, dict):
                continue
            oid = str(info.get("orderId") or "")
            if oid and oid in seen_ids:
                continue
            if oid:
                seen_ids.add(oid)
            rows.append(item)
    orders: list[OpenOrderSnapshot] = []
    for item in rows:
        info = item.get("info") if isinstance(item, dict) and item.get("info") else item
        if not isinstance(info, dict):
            continue
        norm = normalize_open_order_info(info)
        if norm is None:
            continue
        if not norm.symbol:
            norm = replace(norm, symbol=sym)
        orders.append(norm)
    return tuple(orders)


def _monetary_from_raw(raw: Any) -> MonetaryAmount:
    if raw in (None, ""):
        return MonetaryAmount(None, MonetaryFieldState.MISSING)
    try:
        dec = Decimal(str(raw))
    except Exception:
        return MonetaryAmount(None, MonetaryFieldState.MISSING)
    if dec == 0:
        return MonetaryAmount(dec, MonetaryFieldState.CONFIRMED_ZERO)
    return MonetaryAmount(dec, MonetaryFieldState.PRESENT)


def normalize_coin_wallet_row(row: dict[str, Any]) -> CoinWalletSnapshot:
    return CoinWalletSnapshot(
        coin=str(row.get("coin") or "").upper(),
        equity=_monetary_from_raw(row.get("equity")),
        wallet_balance=_monetary_from_raw(row.get("walletBalance")),
        available_balance=_monetary_from_raw(row.get("availableBalance")),
        available_to_withdraw=_monetary_from_raw(row.get("availableToWithdraw")),
        used_margin=_monetary_from_raw(row.get("usedMargin") or row.get("totalPositionIM")),
    )


def normalize_account_wallet_row(row: dict[str, Any], *, account_type: str) -> AccountWalletSnapshot:
    coins = tuple(
        normalize_coin_wallet_row(c) for c in (row.get("coin") or []) if isinstance(c, dict)
    )
    return AccountWalletSnapshot(
        account_type=str(row.get("accountType") or account_type),
        total_equity=_monetary_from_raw(row.get("totalEquity")),
        total_wallet_balance=_monetary_from_raw(row.get("totalWalletBalance")),
        total_margin_balance=_monetary_from_raw(row.get("totalMarginBalance")),
        total_available_balance=_monetary_from_raw(row.get("totalAvailableBalance")),
        coins=coins,
    )


def normalize_wallet_api_result(
    result: dict[str, Any] | None,
    *,
    account_type: str,
) -> tuple[AccountWalletSnapshot, ...]:
    if not isinstance(result, dict):
        return ()
    rows = result.get("list") or []
    if not isinstance(rows, list):
        return ()
    accounts: list[AccountWalletSnapshot] = []
    for row in rows:
        if isinstance(row, dict):
            accounts.append(normalize_account_wallet_row(row, account_type=account_type))
    return tuple(accounts)


def wallet_available_usdt_from_legacy_wallet(wallet: dict[str, Any] | None) -> str | None:
    """Copy of ``hlm_live_preflight_v1._wallet_available_usdt`` for equivalence tests."""
    if not isinstance(wallet, dict) or not wallet.get("ok"):
        return None
    try:
        payload = wallet.get("result") if wallet.get("result") is not None else wallet
        lst = (payload or {}).get("list") or []
        if not lst:
            return None
        coins = lst[0].get("coin") or []
        for c in coins:
            if str(c.get("coin") or "").upper() == "USDT":
                avail = c.get("availableToWithdraw") or c.get("availableBalance") or c.get("walletBalance")
                if avail not in (None, ""):
                    return str(avail)
        total = lst[0].get("totalAvailableBalance")
        if total not in (None, ""):
            return str(total)
    except Exception:
        return None
    return None


def _optional_decimal(raw: Any) -> Decimal | None:
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except Exception:
        return None


def normalize_historical_order_row(row: dict[str, Any]) -> HistoricalOrderSnapshot | None:
    if not isinstance(row, dict):
        return None
    sym = str(row.get("symbol") or "").upper()
    oid = str(row.get("orderId") or "").strip()
    if not sym or not oid:
        return None
    return HistoricalOrderSnapshot(
        symbol=sym,
        order_id=oid,
        order_link_id=str(row.get("orderLinkId") or ""),
        side=str(row.get("side") or ""),
        position_idx=int(row.get("positionIdx") or 0),
        order_status=str(row.get("orderStatus") or ""),
        order_type=str(row.get("orderType") or ""),
        qty=str(row.get("qty") or ""),
        cum_exec_qty=str(row.get("cumExecQty") or ""),
        leaves_qty=str(row.get("leavesQty") or ""),
        avg_price=str(row.get("avgPrice")) if row.get("avgPrice") not in (None, "") else None,
        created_time_ms=row.get("createdTime"),
        updated_time_ms=row.get("updatedTime"),
        raw=dict(row),
    )


def normalize_execution_row(row: dict[str, Any]) -> ExecutionSnapshot | None:
    if not isinstance(row, dict):
        return None
    sym = str(row.get("symbol") or "").upper()
    oid = str(row.get("orderId") or "").strip()
    eid = str(row.get("execId") or row.get("exec_id") or "").strip()
    if not sym or not eid:
        return None
    pos = row.get("positionIdx")
    position_idx = int(pos) if pos not in (None, "") else None
    is_maker_raw = row.get("isMaker")
    is_maker = bool(is_maker_raw) if is_maker_raw is not None else None
    return ExecutionSnapshot(
        symbol=sym,
        order_id=oid,
        order_link_id=str(row.get("orderLinkId") or ""),
        execution_id=eid,
        side=str(row.get("side") or ""),
        position_idx=position_idx,
        exec_price=_optional_decimal(row.get("execPrice") or row.get("price")),
        exec_qty=_optional_decimal(row.get("execQty") or row.get("qty")),
        exec_value=_optional_decimal(row.get("execValue")),
        exec_fee=_optional_decimal(row.get("execFee") or row.get("fee")),
        fee_currency=str(row.get("feeCurrency") or row.get("fee_currency") or "") or None,
        exec_time_ms=row.get("execTime") or row.get("exec_time"),
        exec_type=str(row.get("execType") or "") or None,
        is_maker=is_maker,
        order_status=str(row.get("orderStatus") or "") or None,
        cum_exec_qty=_optional_decimal(row.get("cumExecQty")),
        raw=dict(row),
    )


def _execution_row_fingerprint(row: dict[str, Any]) -> tuple[str, ...]:
    return (
        str(row.get("execPrice") or row.get("price") or ""),
        str(row.get("execQty") or row.get("qty") or ""),
        str(row.get("execFee") or row.get("fee") or ""),
        str(row.get("feeCurrency") or row.get("fee_currency") or ""),
    )


def dedupe_execution_rows(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    order_id: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Mirror ``hlm_live_close_rest_hedge_fill_ref_v1.dedupe_execution_rows``."""
    deduped, suppressed, _conflicts = classify_execution_rows(
        rows, symbol=symbol, order_id=order_id
    )
    return deduped, suppressed


def classify_execution_rows(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    order_id: str | None = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """
    Filter, dedupe identical execId repeats, and count conflicting execId facts.

    Conflicts are not silently resolved — callers must fail-closed on ``conflicts > 0``.
    """
    sym = symbol.upper()
    oid = str(order_id or "").strip()
    seen: set[str] = set()
    fingerprints: dict[str, tuple[str, ...]] = {}
    out: list[dict[str, Any]] = []
    suppressed = 0
    conflicts = 0
    for row in rows:
        row_sym = str(row.get("symbol") or sym).upper()
        row_oid = str(row.get("orderId") or "")
        if row_sym != sym:
            continue
        if oid and row_oid != oid:
            continue
        eid = str(row.get("execId") or row.get("exec_id") or "").strip()
        fp = _execution_row_fingerprint(row)
        if eid:
            if eid in seen:
                if fingerprints.get(eid) != fp:
                    conflicts += 1
                else:
                    suppressed += 1
                continue
            seen.add(eid)
            fingerprints[eid] = fp
        out.append(row)
    return out, suppressed, conflicts


def wallet_total_available_for_readiness(wallet: dict[str, Any] | None) -> Decimal | None:
    """Copy of ``hlm_live_readiness_v1.build_readiness`` wallet branch."""
    if isinstance(wallet, dict) and wallet.get("ok"):
        lst = (wallet.get("result") or {}).get("list") or []
        if lst:
            try:
                return Decimal(str(lst[0].get("totalAvailableBalance") or "0"))
            except Exception:
                return None
    return None