"""P2A — Central Position Authority (facts only, no write authorization)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle

CONFIRMED_ACTIVE = "CONFIRMED_ACTIVE"
CONFIRMED_FLAT = "CONFIRMED_FLAT"
UNKNOWN = "UNKNOWN"
STALE = "STALE"
READ_FAILED = "READ_FAILED"
CONFLICTING = "CONFLICTING"

SOURCE_REST = "rest_position_snapshot"
SOURCE_WS_POSITION = "ws_position_snapshot"
SOURCE_ACCOUNTING = "accounting_state"
SOURCE_FAST_HINT = "fast_execution_hint"

_CONFIRMED_STORE: dict[str, dict[str, Any]] = {}


def _store_key(*, symbol: str, live_setup_id: str) -> str:
    return f"{symbol.upper()}:{live_setup_id}"


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _avg_from_rows(rows: list[dict[str, Any]]) -> Decimal | None:
    if not rows:
        return None
    total_sz = Decimal("0")
    weighted = Decimal("0")
    for row in rows:
        sz = _dec(row.get("size") or row.get("qty"))
        if sz <= 0:
            continue
        ap = _dec(row.get("avgPrice") or row.get("avg_price"))
        weighted += sz * ap
        total_sz += sz
    if total_sz <= 0:
        return None
    return weighted / total_sz


def _classify_leg(
    *,
    qty: Decimal,
    transport_ok: bool,
    data_valid: bool,
    stale: bool,
    conflicting: bool,
) -> str:
    if conflicting:
        return CONFLICTING
    if not transport_ok or not data_valid:
        return READ_FAILED
    if stale:
        return STALE
    if qty > 0:
        return CONFIRMED_ACTIVE
    return CONFIRMED_FLAT


def _bundle_to_public(
    bundle: dict[str, Any],
) -> dict[str, Any]:
    out = dict(bundle)
    for key in ("long_qty", "short_qty", "long_avg_price", "short_avg_price"):
        val = out.get(key)
        if isinstance(val, Decimal):
            out[key] = format(val, "f")
    return out


def ingest_rest_reconcile(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    reconcile: dict[str, Any] | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    snapshot_timestamp: float | None = None,
    max_ws_age_sec: float = 30.0,
) -> dict[str, Any]:
    """
  Build evidence bundle from REST reconcile payload.

  On READ_FAILED retains last confirmed snapshot with ``freshness=stale`` on quantities.
    """
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    key = _store_key(symbol=sym, live_setup_id=sid)
    prev = _CONFIRMED_STORE.get(key)
    now = time.time()
    recv_ts = snapshot_timestamp or now

    read_meta = (reconcile or {}).get("positions_read") if isinstance(reconcile, dict) else None
    transport_ok = bool((reconcile or {}).get("ok")) and bool(
        (read_meta or {}).get("ok", (reconcile or {}).get("ok"))
    )
    if read_meta and not read_meta.get("ok"):
        transport_ok = False

    norm = normalize_reconcile_positions_bundle(reconcile, symbol=sym)
    data_valid = bool(norm.get("ok"))
    long_qty = _dec(norm.get("long_qty"))
    short_qty = _dec(norm.get("short_qty"))
    long_avg = _avg_from_rows(list(norm.get("long_rows") or []))
    short_avg = _avg_from_rows(list(norm.get("short_rows") or []))

    conflicts: list[str] = []
    evidence: list[str] = []
    if transport_ok and data_valid:
        evidence.append("rest_snapshot")

    acct_long = _dec((accounting or {}).get("long_qty"))
    acct_short = _dec((accounting or {}).get("short_qty"))
    if accounting is not None:
        if data_valid and acct_long != long_qty and (acct_long > 0 or long_qty > 0):
            conflicts.append("accounting_long_mismatch")
        if data_valid and acct_short != short_qty and (acct_short > 0 or short_qty > 0):
            conflicts.append("accounting_short_mismatch")
        evidence.append("accounting_hint")

    ws_stale = False
    if ws_position_hint:
        ws_ts = float(ws_position_hint.get("timestamp") or ws_position_hint.get("ts") or 0)
        if ws_ts and (now - ws_ts) > max_ws_age_sec:
            ws_stale = True
            evidence.append("ws_position_hint_stale")
        else:
            evidence.append("ws_position_hint")
            ws_long = ws_position_hint.get("long_qty")
            if ws_long is not None and data_valid and _dec(ws_long) != long_qty:
                conflicts.append("ws_long_mismatch")

    conflicting = bool(conflicts)
    if not transport_ok or not data_valid:
        if prev and isinstance(prev.get("bundle"), dict):
            base = dict(prev["bundle"])
            prev_long = _dec(base.get("long_qty"))
            prev_short = _dec(base.get("short_qty"))
            base.update(
                {
                    "source": SOURCE_REST,
                    "snapshot_timestamp": recv_ts,
                    "received_timestamp": now,
                    "freshness": "stale",
                    "transport_status": str(
                        (read_meta or {}).get("transport_status")
                        or (reconcile or {}).get("reason")
                        or READ_FAILED
                    ),
                    "data_validity": str((read_meta or {}).get("data_validity") or "unknown"),
                    "evidence": list(set(evidence + ["previous_confirmed_retained"])),
                    "conflicts": conflicts,
                    "reason": str(norm.get("reason") or (reconcile or {}).get("reason") or READ_FAILED),
                    "long_state": STALE if prev_long > 0 else READ_FAILED,
                    "short_state": STALE if prev_short > 0 else READ_FAILED,
                }
            )
            _emit_trace(base, previous=prev.get("bundle"), incoming=reconcile)
            return _bundle_to_public(base)

        bundle = {
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": trade_generation,
            "long_qty": Decimal("0"),
            "short_qty": Decimal("0"),
            "long_avg_price": None,
            "short_avg_price": None,
            "source": SOURCE_REST,
            "snapshot_timestamp": recv_ts,
            "received_timestamp": now,
            "freshness": "unknown",
            "transport_status": str((read_meta or {}).get("transport_status") or READ_FAILED),
            "data_validity": "unknown",
            "evidence": evidence,
            "conflicts": conflicts,
            "reason": str(norm.get("reason") or READ_FAILED),
            "long_state": READ_FAILED,
            "short_state": READ_FAILED,
        }
        _emit_trace(bundle, previous=None, incoming=reconcile)
        return _bundle_to_public(bundle)

    long_state = _classify_leg(
        qty=long_qty,
        transport_ok=True,
        data_valid=True,
        stale=ws_stale,
        conflicting=conflicting and "accounting_long_mismatch" in conflicts,
    )
    short_state = _classify_leg(
        qty=short_qty,
        transport_ok=True,
        data_valid=True,
        stale=ws_stale,
        conflicting=conflicting and "accounting_short_mismatch" in conflicts,
    )
    if conflicting:
        if "ws_long_mismatch" in conflicts:
            long_state = CONFLICTING
        if conflicts:
            short_state = CONFLICTING if short_state != CONFIRMED_ACTIVE else short_state

    bundle = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": trade_generation,
        "long_qty": long_qty,
        "short_qty": short_qty,
        "long_avg_price": long_avg,
        "short_avg_price": short_avg,
        "source": SOURCE_REST,
        "snapshot_timestamp": recv_ts,
        "received_timestamp": now,
        "freshness": "fresh",
        "transport_status": str((read_meta or {}).get("transport_status") or "success"),
        "data_validity": "valid",
        "evidence": evidence,
        "conflicts": conflicts,
        "reason": None,
        "long_state": long_state,
        "short_state": short_state,
    }
    _CONFIRMED_STORE[key] = {"bundle": dict(bundle), "ts": now}
    _emit_trace(bundle, previous=prev.get("bundle") if prev else None, incoming=reconcile)
    return _bundle_to_public(bundle)


def clear_position_authority_store() -> None:
    """Test isolation."""
    _CONFIRMED_STORE.clear()


def _emit_trace(
    bundle: dict[str, Any],
    *,
    previous: dict[str, Any] | None,
    incoming: Any,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_position_authority_decision

        trace_position_authority_decision(
            bundle=bundle,
            previous_confirmed=previous,
            incoming=incoming,
        )
    except Exception:
        pass