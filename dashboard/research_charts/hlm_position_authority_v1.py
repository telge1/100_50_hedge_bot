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
SOURCE_HINTS = "position_evidence_hints"

# Sources allowed to mutate current leg quantities in hint ingest (never ledger/accounting alone).
_WS_PHYSICAL_QTY_SOURCES = frozenset(
    {
        "ws_position",
        "worker_ws_position_event",
        "rest_position_snapshot",
    }
)

_CONFIRMED_STORE: dict[str, dict[str, Any]] = {}


def _store_key(*, symbol: str, live_setup_id: str, trade_generation: int | str | None) -> str:
    gen = trade_generation if trade_generation is not None else "0"
    return f"{symbol.upper()}:{live_setup_id}:{gen}"


def _qty_decimal(val: Any) -> Decimal | None:
    if val is None:
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def _avg_from_rows(rows: list[dict[str, Any]]) -> Decimal | None:
    if not rows:
        return None
    total_sz = Decimal("0")
    weighted = Decimal("0")
    for row in rows:
        sz = _qty_decimal(row.get("size") or row.get("qty"))
        if sz is None or sz <= 0:
            continue
        ap = _qty_decimal(row.get("avgPrice") or row.get("avg_price")) or Decimal("0")
        weighted += sz * ap
        total_sz += sz
    if total_sz <= 0:
        return None
    return weighted / total_sz


def _decimal_from_field(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def _unrealised_from_rows(rows: list[dict[str, Any]]) -> Decimal | None:
    if not rows:
        return None
    total = Decimal("0")
    found = False
    for row in rows:
        up = _decimal_from_field(row.get("unrealisedPnl") or row.get("unrealised_pnl"))
        if up is not None:
            total += up
            found = True
    return total if found else None


def _mark_from_rows(*row_groups: list[dict[str, Any]]) -> Decimal | None:
    for rows in row_groups:
        for row in rows or []:
            mp = _decimal_from_field(row.get("markPrice") or row.get("mark_price"))
            if mp is not None and mp > 0:
                return mp
    return None


def _classify_observed_leg(*, qty: Decimal, conflicting: bool) -> str:
    if conflicting:
        return CONFLICTING
    if qty > 0:
        return CONFIRMED_ACTIVE
    return CONFIRMED_FLAT


def _rest_confirmed_bundle(prev_bundle: dict[str, Any] | None) -> bool:
    if not isinstance(prev_bundle, dict):
        return False
    return (
        str(prev_bundle.get("freshness") or "") == "fresh"
        and str(prev_bundle.get("data_validity") or "") == "valid"
    )


def _attach_accounting_observation(
    bundle: dict[str, Any],
    *,
    accounting: dict[str, Any] | None,
) -> None:
    if not accounting:
        return
    if accounting.get("long_qty") is not None:
        bundle["accounting_observed_long_qty"] = str(accounting.get("long_qty"))
    if accounting.get("short_qty") is not None:
        bundle["accounting_observed_short_qty"] = str(accounting.get("short_qty"))


def _bundle_to_public(bundle: dict[str, Any]) -> dict[str, Any]:
    out = dict(bundle)
    for key in (
        "current_long_qty",
        "current_short_qty",
        "last_confirmed_long_qty",
        "last_confirmed_short_qty",
        "observed_rest_long_qty",
        "observed_rest_short_qty",
        "long_avg_price",
        "short_avg_price",
        "long_unrealised_pnl",
        "short_unrealised_pnl",
        "mark_price",
    ):
        val = out.get(key)
        if isinstance(val, Decimal):
            out[key] = format(val, "f")
    return out


def _timestamps_from_reconcile(
    reconcile: dict[str, Any] | None,
    *,
    observation_timestamp: float | None,
    receive_timestamp: float | None,
    snapshot_timestamp: float | None,
    now: float,
) -> tuple[float, float]:
    read_meta = (reconcile or {}).get("positions_read") if isinstance(reconcile, dict) else None
    recv = receive_timestamp
    if recv is None and isinstance(read_meta, dict):
        recv = read_meta.get("received_timestamp")
    if recv is None and snapshot_timestamp is not None:
        recv = snapshot_timestamp
    recv_ts = float(recv if recv is not None else now)
    obs = observation_timestamp
    if obs is None and isinstance(read_meta, dict):
        obs = read_meta.get("observation_timestamp")
    if obs is None and snapshot_timestamp is not None:
        obs = snapshot_timestamp
    obs_ts = float(obs if obs is not None else recv_ts)
    return obs_ts, recv_ts


def ingest_rest_reconcile(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    reconcile: dict[str, Any] | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
    normalized: dict[str, Any] | None = None,
    snapshot_timestamp: float | None = None,
    observation_timestamp: float | None = None,
    receive_timestamp: float | None = None,
    max_ws_age_sec: float = 30.0,
) -> dict[str, Any]:
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    key = _store_key(symbol=sym, live_setup_id=sid, trade_generation=trade_generation)
    prev = _CONFIRMED_STORE.get(key)
    now = time.time()
    obs_ts, recv_ts = _timestamps_from_reconcile(
        reconcile if isinstance(reconcile, dict) else None,
        observation_timestamp=observation_timestamp,
        receive_timestamp=receive_timestamp,
        snapshot_timestamp=snapshot_timestamp,
        now=now,
    )

    read_meta = (reconcile or {}).get("positions_read") if isinstance(reconcile, dict) else None
    transport_ok = bool((reconcile or {}).get("ok"))
    if read_meta is not None:
        transport_ok = transport_ok and bool(read_meta.get("ok"))

    norm = normalized if normalized is not None else normalize_reconcile_positions_bundle(reconcile, symbol=sym)
    data_valid = bool(norm.get("ok"))

    observed_long: Decimal | None = _qty_decimal(norm.get("long_qty")) if data_valid else None
    observed_short: Decimal | None = _qty_decimal(norm.get("short_qty")) if data_valid else None

    conflicts: list[str] = []
    evidence: list[str] = []

    if transport_ok and data_valid:
        evidence.append("rest_snapshot")

    acct_long = _qty_decimal((accounting or {}).get("long_qty"))
    acct_short = _qty_decimal((accounting or {}).get("short_qty"))
    if accounting is not None:
        evidence.append("accounting_hint")
        if data_valid and observed_long is not None and acct_long is not None:
            if acct_long != observed_long and (acct_long > 0 or observed_long > 0):
                conflicts.append("accounting_long_mismatch")
        if data_valid and observed_short is not None and acct_short is not None:
            if acct_short != observed_short and (acct_short > 0 or observed_short > 0):
                conflicts.append("accounting_short_mismatch")

    long_ws_conflict = False
    short_ws_conflict = False
    if ws_execution_hint:
        evidence.append("ws_execution_hint")

    if ws_position_hint:
        ws_ts = float(ws_position_hint.get("timestamp") or ws_position_hint.get("ts") or 0)
        if ws_ts and (now - ws_ts) > max_ws_age_sec:
            evidence.append("ws_position_hint_stale_ignored")
        else:
            evidence.append("ws_position_observation")
            ws_long = _qty_decimal(ws_position_hint.get("long_qty"))
            if ws_long is not None and data_valid and observed_long is not None and ws_long != observed_long:
                conflicts.append("ws_long_mismatch")
                long_ws_conflict = True
            ws_short = _qty_decimal(ws_position_hint.get("short_qty"))
            if ws_short is not None and data_valid and observed_short is not None and ws_short != observed_short:
                conflicts.append("ws_short_mismatch")
                short_ws_conflict = True

    prev_bundle = prev.get("bundle") if isinstance(prev, dict) else None
    last_conf_long = _qty_decimal(prev_bundle.get("last_confirmed_long_qty")) if prev_bundle else None
    last_conf_short = _qty_decimal(prev_bundle.get("last_confirmed_short_qty")) if prev_bundle else None
    last_conf_ts = float(prev_bundle.get("last_confirmed_snapshot_timestamp") or 0) if prev_bundle else None

    def _failed_bundle(*, retain_prev: bool) -> dict[str, Any]:
        if retain_prev and prev_bundle:
            base = dict(prev_bundle)
            base.update(
                {
                    "current_long_qty": None,
                    "current_short_qty": None,
                    "observed_rest_long_qty": None,
                    "observed_rest_short_qty": None,
                    "freshness": "stale",
                    "transport_status": str(
                        (read_meta or {}).get("transport_status")
                        or (reconcile or {}).get("reason")
                        or READ_FAILED
                    ),
                    "data_validity": str((read_meta or {}).get("data_validity") or "unknown"),
                    "failed_read_timestamp": now,
                    "received_timestamp": now,
                    "snapshot_timestamp": last_conf_ts,
                    "last_confirmed_snapshot_timestamp": last_conf_ts,
                    "evidence": list(set(evidence + ["previous_confirmed_retained"])),
                    "conflicts": list(conflicts),
                    "reason": str(norm.get("reason") or (reconcile or {}).get("reason") or READ_FAILED),
                    "long_state": STALE if (last_conf_long or Decimal("0")) > 0 else READ_FAILED,
                    "short_state": STALE if (last_conf_short or Decimal("0")) > 0 else READ_FAILED,
                    "long_exit_authoritative": False,
                    "short_exit_authoritative": False,
                }
            )
            return base
        return {
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": trade_generation,
            "current_long_qty": None,
            "current_short_qty": None,
            "last_confirmed_long_qty": None,
            "last_confirmed_short_qty": None,
            "observed_rest_long_qty": None,
            "observed_rest_short_qty": None,
            "long_avg_price": None,
            "short_avg_price": None,
            "source": SOURCE_REST,
            "snapshot_timestamp": None,
            "last_confirmed_snapshot_timestamp": None,
            "failed_read_timestamp": now,
            "received_timestamp": now,
            "freshness": "unknown",
            "transport_status": str((read_meta or {}).get("transport_status") or READ_FAILED),
            "data_validity": "unknown",
            "evidence": evidence,
            "conflicts": conflicts,
            "reason": str(norm.get("reason") or READ_FAILED),
            "long_state": READ_FAILED,
            "short_state": READ_FAILED,
            "long_exit_authoritative": False,
            "short_exit_authoritative": False,
        }

    if not transport_ok or not data_valid:
        bundle = _failed_bundle(retain_prev=bool(prev_bundle))
        _emit_trace(bundle, previous=prev_bundle, incoming=reconcile)
        return _bundle_to_public(bundle)

    if last_conf_ts and obs_ts < last_conf_ts:
        conflicts.append("rest_snapshot_timestamp_regression")
        bundle = dict(prev_bundle or {})
        bundle.update(
            {
                "conflicts": list(set(list(bundle.get("conflicts") or []) + conflicts)),
                "reason": "rest_snapshot_timestamp_regression",
                "received_timestamp": recv_ts,
            }
        )
        _emit_trace(bundle, previous=prev_bundle, incoming=reconcile)
        return _bundle_to_public(bundle)

    assert observed_long is not None and observed_short is not None
    long_state = _classify_observed_leg(qty=observed_long, conflicting=long_ws_conflict)
    short_state = _classify_observed_leg(qty=observed_short, conflicting=short_ws_conflict)

    bundle = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": trade_generation,
        "current_long_qty": observed_long,
        "current_short_qty": observed_short,
        "observed_rest_long_qty": observed_long,
        "observed_rest_short_qty": observed_short,
        "last_confirmed_long_qty": observed_long,
        "last_confirmed_short_qty": observed_short,
        "long_avg_price": _avg_from_rows(list(norm.get("long_rows") or [])),
        "short_avg_price": _avg_from_rows(list(norm.get("short_rows") or [])),
        "long_unrealised_pnl": _unrealised_from_rows(list(norm.get("long_rows") or [])),
        "short_unrealised_pnl": _unrealised_from_rows(list(norm.get("short_rows") or [])),
        "mark_price": _mark_from_rows(
            list(norm.get("long_rows") or []),
            list(norm.get("short_rows") or []),
        ),
        "source": SOURCE_REST,
        "snapshot_timestamp": obs_ts,
        "last_confirmed_snapshot_timestamp": obs_ts,
        "failed_read_timestamp": None,
        "received_timestamp": recv_ts,
        "freshness": "fresh",
        "transport_status": str((read_meta or {}).get("transport_status") or "success"),
        "data_validity": "valid",
        "evidence": evidence,
        "conflicts": conflicts,
        "reason": None,
        "long_state": long_state,
        "short_state": short_state,
        "long_rest_observed_flat": observed_long == 0,
        "short_rest_observed_flat": observed_short == 0,
        "long_exit_authoritative": False,
        "short_exit_authoritative": False,
    }
    _attach_accounting_observation(bundle, accounting=accounting)
    _CONFIRMED_STORE[key] = {"bundle": dict(bundle), "ts": now}
    _emit_trace(bundle, previous=prev_bundle, incoming=reconcile)
    return _bundle_to_public(bundle)


def _leg_qty_from_hint(hint: dict[str, Any], leg: str) -> tuple[Decimal | None, bool]:
    """Return (qty, explicit) — unknown qty when not present and not explicit zero."""
    explicit_zero = bool(hint.get(f"{leg}_qty_explicit_zero"))
    if explicit_zero:
        return Decimal("0"), True
    key = f"{leg}_qty"
    if key in hint:
        return _qty_decimal(hint.get(key)), True
    if hint.get("update_leg") == leg and "leg_qty" in hint:
        return _qty_decimal(hint.get("leg_qty")), True
    return None, False


def ingest_position_hints(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
    max_ws_age_sec: float = 30.0,
) -> dict[str, Any]:
    """Merge non-REST evidence into a bundle without inventing confirmed REST flat."""
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    key = _store_key(symbol=sym, live_setup_id=sid, trade_generation=trade_generation)
    prev = _CONFIRMED_STORE.get(key)
    prev_bundle = prev.get("bundle") if isinstance(prev, dict) else None
    now = time.time()
    evidence: list[str] = []
    conflicts: list[str] = []

    prev_current_long = _qty_decimal(prev_bundle.get("current_long_qty")) if prev_bundle else None
    prev_current_short = _qty_decimal(prev_bundle.get("current_short_qty")) if prev_bundle else None
    current_long = prev_current_long
    current_short = prev_current_short
    long_ws_conflict = False
    short_ws_conflict = False
    long_ws_obs_ts = float(prev_bundle.get("long_ws_observation_timestamp") or 0) if prev_bundle else 0.0
    short_ws_obs_ts = float(prev_bundle.get("short_ws_observation_timestamp") or 0) if prev_bundle else 0.0
    recv_ts = now

    if ws_execution_hint:
        evidence.append("ws_execution_hint")

    ws_qty_trusted = False
    if ws_position_hint:
        hint = dict(ws_position_hint)
        hint_src = str(hint.get("source") or "").strip()
        ws_qty_trusted = hint_src in _WS_PHYSICAL_QTY_SOURCES
        recv_ts = float(hint.get("received_timestamp") or hint.get("timestamp") or hint.get("ts") or now)
        obs_ts = float(hint.get("observation_timestamp") or hint.get("timestamp") or hint.get("ts") or recv_ts)
        age_ref = recv_ts if hint.get("received_timestamp") is not None else obs_ts
        if age_ref and (now - age_ref) > max_ws_age_sec:
            evidence.append("ws_position_hint_stale_ignored")
        elif not ws_qty_trusted:
            evidence.append("non_physical_hint_qty_ignored")
        else:
            update_leg = str(hint.get("update_leg") or "").lower()
            if update_leg in ("long", "short"):
                if update_leg == "long":
                    leg_seq = hint.get("long_seq")
                    prev_seq = prev_bundle.get("long_ws_seq") if prev_bundle else None
                    stale = False
                    if leg_seq is not None and prev_seq is not None and int(leg_seq) < int(prev_seq):
                        stale = True
                    elif obs_ts and long_ws_obs_ts and obs_ts < long_ws_obs_ts:
                        stale = True
                    if stale:
                        conflicts.append("ws_long_observation_regression")
                    else:
                        qty, explicit = _leg_qty_from_hint(hint, "long")
                        if explicit:
                            evidence.append("ws_position_observation")
                            current_long = qty
                            long_ws_obs_ts = obs_ts
                elif update_leg == "short":
                    leg_seq = hint.get("short_seq")
                    prev_seq = prev_bundle.get("short_ws_seq") if prev_bundle else None
                    stale = False
                    if leg_seq is not None and prev_seq is not None and int(leg_seq) < int(prev_seq):
                        stale = True
                    elif obs_ts and short_ws_obs_ts and obs_ts < short_ws_obs_ts:
                        stale = True
                    if stale:
                        conflicts.append("ws_short_observation_regression")
                    else:
                        qty, explicit = _leg_qty_from_hint(hint, "short")
                        if explicit:
                            evidence.append("ws_position_observation")
                            current_short = qty
                            short_ws_obs_ts = obs_ts
            else:
                evidence.append("ws_position_observation")
                if "long_qty" in hint:
                    qty, _ = _leg_qty_from_hint(hint, "long")
                    current_long = qty
                    long_ws_obs_ts = obs_ts
                if "short_qty" in hint:
                    qty, _ = _leg_qty_from_hint(hint, "short")
                    current_short = qty
                    short_ws_obs_ts = obs_ts

    if _rest_confirmed_bundle(prev_bundle) and not ws_qty_trusted:
        lc_long = _qty_decimal(prev_bundle.get("last_confirmed_long_qty"))
        lc_short = _qty_decimal(prev_bundle.get("last_confirmed_short_qty"))
        if lc_long is not None:
            current_long = lc_long
        if lc_short is not None:
            current_short = lc_short
        conflicts.append("hint_qty_ignored_rest_confirmed")

    last_conf_long = _qty_decimal(prev_bundle.get("last_confirmed_long_qty")) if prev_bundle else None
    last_conf_short = _qty_decimal(prev_bundle.get("last_confirmed_short_qty")) if prev_bundle else None
    last_conf_ts = float(prev_bundle.get("last_confirmed_snapshot_timestamp") or 0) if prev_bundle else None

    acct_long = _qty_decimal((accounting or {}).get("long_qty"))
    acct_short = _qty_decimal((accounting or {}).get("short_qty"))
    if accounting is not None:
        evidence.append("accounting_hint")
        ref_long = current_long if current_long is not None else last_conf_long
        ref_short = current_short if current_short is not None else last_conf_short
        if ref_long is not None and acct_long is not None and acct_long != ref_long and (acct_long > 0 or ref_long > 0):
            conflicts.append("accounting_long_mismatch")
        if ref_short is not None and acct_short is not None and acct_short != ref_short and (acct_short > 0 or ref_short > 0):
            conflicts.append("accounting_short_mismatch")

    def _leg_state(qty: Decimal | None, conflicting: bool) -> str:
        if conflicting:
            return CONFLICTING
        if qty is None:
            return UNKNOWN
        if qty > 0:
            return CONFIRMED_ACTIVE
        return CONFIRMED_FLAT

    def _merge_leg_field(leg: str, field: str, bundle_field: str) -> Any:
        key = f"{leg}_{field}"
        if key not in (ws_position_hint or {}):
            return prev_bundle.get(bundle_field) if prev_bundle else None
        return (ws_position_hint or {}).get(key)

    bundle = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": trade_generation,
        "current_long_qty": current_long,
        "current_short_qty": current_short,
        "observed_rest_long_qty": prev_bundle.get("observed_rest_long_qty") if prev_bundle else None,
        "observed_rest_short_qty": prev_bundle.get("observed_rest_short_qty") if prev_bundle else None,
        "last_confirmed_long_qty": last_conf_long,
        "last_confirmed_short_qty": last_conf_short,
        "long_avg_price": _merge_leg_field("long", "avg_entry_price", "long_avg_price"),
        "short_avg_price": _merge_leg_field("short", "avg_entry_price", "short_avg_price"),
        "long_unrealised_pnl": _merge_leg_field("long", "unrealised_pnl", "long_unrealised_pnl"),
        "short_unrealised_pnl": _merge_leg_field("short", "unrealised_pnl", "short_unrealised_pnl"),
        "mark_price": (ws_position_hint or {}).get("mark_price")
        if (ws_position_hint or {}).get("mark_price") is not None
        else (prev_bundle.get("mark_price") if prev_bundle else None),
        "long_ws_seq": _merge_leg_field("long", "seq", "long_ws_seq"),
        "short_ws_seq": _merge_leg_field("short", "seq", "short_ws_seq"),
        "long_take_profit": _merge_leg_field("long", "take_profit", "long_take_profit"),
        "short_take_profit": _merge_leg_field("short", "take_profit", "short_take_profit"),
        "long_stop_loss": _merge_leg_field("long", "stop_loss", "long_stop_loss"),
        "short_stop_loss": _merge_leg_field("short", "stop_loss", "short_stop_loss"),
        "source": SOURCE_HINTS,
        "snapshot_timestamp": last_conf_ts,
        "last_confirmed_snapshot_timestamp": last_conf_ts,
        "failed_read_timestamp": prev_bundle.get("failed_read_timestamp") if prev_bundle else None,
        "received_timestamp": recv_ts,
        "long_ws_observation_timestamp": long_ws_obs_ts or None,
        "short_ws_observation_timestamp": short_ws_obs_ts or None,
        "freshness": "hint_only",
        "transport_status": prev_bundle.get("transport_status") if prev_bundle else "not_applicable",
        "data_validity": "hint",
        "evidence": list(dict.fromkeys(evidence)),
        "conflicts": conflicts,
        "reason": None,
        "long_state": _leg_state(current_long, long_ws_conflict),
        "short_state": _leg_state(current_short, short_ws_conflict),
        "long_exit_authoritative": False,
        "short_exit_authoritative": False,
    }
    _attach_accounting_observation(bundle, accounting=accounting)
    _CONFIRMED_STORE[key] = {"bundle": dict(bundle), "ts": now}
    _emit_trace(bundle, previous=prev_bundle, incoming={"hints": True})
    return _bundle_to_public(bundle)


def read_position_authority_bundle(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
) -> dict[str, Any] | None:
    """Latest in-process authority bundle for flat reconciliation (no new store)."""
    key = _store_key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
    entry = _CONFIRMED_STORE.get(key)
    if not entry:
        return None
    bundle = entry.get("bundle")
    if not isinstance(bundle, dict):
        return None
    return _bundle_to_public(dict(bundle))


def clear_position_authority_store() -> None:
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
        from .hlm_execution_trace_obs_v1 import emit_position_authority_legs

        emit_position_authority_legs(bundle=bundle, previous=previous, incoming=incoming)
    except Exception:
        pass