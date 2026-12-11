"""P2B — wire Position Authority into productive reconcile paths (no extra REST)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_position_authority_v1 import ingest_position_hints, ingest_rest_reconcile
from .hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle


def authority_scope_from_session(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = session_doc or {}
    return {
        "symbol": str(doc.get("symbol") or "").upper(),
        "live_setup_id": str(doc.get("live_setup_id") or ""),
        "trade_generation": doc.get("trade_generation"),
    }


def accounting_hint_from_values(*, long_qty: Any, short_qty: Any) -> dict[str, str]:
    return {
        "long_qty": format(long_qty, "f") if isinstance(long_qty, Decimal) else str(long_qty),
        "short_qty": format(short_qty, "f") if isinstance(short_qty, Decimal) else str(short_qty),
    }


def resolve_trade_generation_for_live_setup(*, symbol: str, live_setup_id: str) -> int | str | None:
    try:
        from .hlm_live_real_store_v1 import load_real_session

        doc = load_real_session(symbol.upper(), live_setup_id) or {}
        return doc.get("trade_generation")
    except Exception:
        return None


def ws_position_leg_hint(
    *,
    leg: str,
    qty: Decimal | None,
    explicit_zero: bool = False,
    source: str | None = None,
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
    avg_entry_price: str | None = None,
    mark_price: str | None = None,
    unrealised_pnl: str | None = None,
    take_profit: str | None = None,
    stop_loss: str | None = None,
    position_status: str | None = None,
    seq: int | None = None,
    updated_time_ms: int | None = None,
    connection_epoch: int | None = None,
) -> dict[str, Any]:
    leg_key = leg.strip().lower()
    hint: dict[str, Any] = {"update_leg": leg_key, "source": source or "ws_position"}
    if observation_timestamp is not None:
        hint["observation_timestamp"] = observation_timestamp
    if received_timestamp is not None:
        hint["received_timestamp"] = received_timestamp
    if explicit_zero:
        hint["long_qty_explicit_zero" if leg_key == "long" else "short_qty_explicit_zero"] = True
        hint[f"{leg_key}_qty"] = "0"
    elif qty is not None:
        hint[f"{leg_key}_qty"] = format(qty, "f")
    if avg_entry_price is not None:
        hint[f"{leg_key}_avg_entry_price"] = avg_entry_price
    if mark_price is not None:
        hint["mark_price"] = mark_price
    if unrealised_pnl is not None:
        hint[f"{leg_key}_unrealised_pnl"] = unrealised_pnl
    if take_profit is not None:
        hint[f"{leg_key}_take_profit"] = take_profit
    if stop_loss is not None:
        hint[f"{leg_key}_stop_loss"] = stop_loss
    if position_status is not None:
        hint[f"{leg_key}_position_status"] = position_status
    if seq is not None:
        hint[f"{leg_key}_seq"] = seq
    if updated_time_ms is not None:
        hint[f"{leg_key}_updated_time_ms"] = updated_time_ms
    if connection_epoch is not None:
        hint["connection_epoch"] = connection_epoch
    return hint


def ws_position_hint_from_normalized_row(
    normalized: dict[str, Any],
    *,
    source: str = "ws_position",
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
    connection_epoch: int | None = None,
) -> dict[str, Any]:
    from .hlm_ws_position_normalize_v1 import normalize_ws_position_row

    if normalized.get("ok") and normalized.get("row"):
        row = normalized["row"]
        leg = normalized["leg"]
    else:
        parsed = normalize_ws_position_row(normalized)
        if not parsed.get("ok"):
            return {}
        row = parsed["row"]
        leg = parsed["leg"]
    from decimal import Decimal

    qty = Decimal(str(row["size"])) if row.get("size_explicit") and row.get("size") is not None else None
    explicit_zero = bool(row.get("size_explicit") and row.get("size") == "0")
    import time as _time

    if received_timestamp is None:
        received_timestamp = _time.time()
    obs_ts = observation_timestamp
    if obs_ts is None:
        ms = int(row.get("updated_time_ms") or 0)
        if ms > 1_000_000_000_000:
            obs_ts = ms / 1000.0
        elif ms > 1_000_000_000:
            obs_ts = float(ms)
        else:
            obs_ts = float(received_timestamp or _time.time())
    return ws_position_leg_hint(
        leg=leg,
        qty=qty if qty is not None and qty > 0 else None,
        explicit_zero=explicit_zero,
        source=source,
        observation_timestamp=obs_ts,
        received_timestamp=received_timestamp,
        avg_entry_price=row.get("avg_entry_price"),
        mark_price=row.get("mark_price"),
        unrealised_pnl=row.get("unrealised_pnl"),
        take_profit=row.get("take_profit"),
        stop_loss=row.get("stop_loss"),
        position_status=row.get("position_status"),
        seq=row.get("seq"),
        updated_time_ms=int(row.get("updated_time_ms") or 0),
        connection_epoch=connection_epoch,
    )


def ws_position_hint_from_probe(
    *,
    long_qty: Decimal | None = None,
    short_qty: Decimal | None = None,
    source: str | None = None,
    timestamp: float | None = None,
) -> dict[str, Any] | None:
    hint: dict[str, Any] = {}
    if long_qty is not None:
        hint["long_qty"] = format(long_qty, "f")
    if short_qty is not None:
        hint["short_qty"] = format(short_qty, "f")
    if source:
        hint["source"] = source
    if timestamp is not None:
        hint["timestamp"] = timestamp
    return hint or None


def update_position_authority_from_reconcile(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    reconcile: dict[str, Any],
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Normalize once, ingest REST reconcile, return (normalized, authority_bundle)."""
    sym = symbol.upper()
    norm = normalize_reconcile_positions_bundle(reconcile, symbol=sym)
    bundle = ingest_rest_reconcile(
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        reconcile=reconcile,
        normalized=norm,
        accounting=accounting,
        ws_position_hint=ws_position_hint,
        ws_execution_hint=ws_execution_hint,
    )
    return norm, bundle


def update_position_authority_from_hints(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return ingest_position_hints(
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        accounting=accounting,
        ws_position_hint=ws_position_hint,
        ws_execution_hint=ws_execution_hint,
    )


def attach_position_authority(target: dict[str, Any], bundle: dict[str, Any] | None) -> None:
    if bundle is not None:
        target["position_authority"] = bundle