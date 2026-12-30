"""WS / hint position evidence merge (no REST-confirmed flat invention)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT, CONFLICTING, SOURCE_HINTS, UNKNOWN
from .models import EvidenceScope
from .qty import qty_decimal
from .rest_apply import attach_accounting_observation, rest_confirmed_bundle

_WS_PHYSICAL_QTY_SOURCES = frozenset(
    {
        "ws_position",
        "worker_ws_position_event",
        "rest_position_snapshot",
    }
)

def _leg_qty_from_hint(hint: dict[str, Any], leg: str) -> tuple[Decimal | None, bool]:
    """Return (qty, explicit) — unknown qty when not present and not explicit zero."""
    explicit_zero = bool(hint.get(f"{leg}_qty_explicit_zero"))
    if explicit_zero:
        return Decimal("0"), True
    key = f"{leg}_qty"
    if key in hint:
        return qty_decimal(hint.get(key)), True
    if hint.get("update_leg") == leg and "leg_qty" in hint:
        return qty_decimal(hint.get("leg_qty")), True
    return None, False


def build_position_hints_bundle(
    *,
    scope: EvidenceScope,
    prev_bundle: dict[str, Any] | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
    max_ws_age_sec: float = 30.0,
    now: float | None = None,
) -> dict[str, Any]:
    """Build internal hint bundle (Decimals); caller persists and publishes."""
    sym = scope.normalized_symbol()
    sid = str(scope.live_setup_id or "")
    trade_generation = scope.trade_generation
    clock = time.time() if now is None else now
    now = clock
    evidence: list[str] = []
    conflicts: list[str] = []

    prev_current_long = qty_decimal(prev_bundle.get("current_long_qty")) if prev_bundle else None
    prev_current_short = qty_decimal(prev_bundle.get("current_short_qty")) if prev_bundle else None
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
        obs_ts = float(hint.get("observation_timestamp") or hint.get("timestamp") or hint.get("ts") or 0)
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
                            long_ws_obs_ts = obs_ts or long_ws_obs_ts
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
                            short_ws_obs_ts = obs_ts or short_ws_obs_ts
            else:
                evidence.append("ws_position_observation")
                if "long_qty" in hint:
                    qty, _ = _leg_qty_from_hint(hint, "long")
                    current_long = qty
                    long_ws_obs_ts = obs_ts or long_ws_obs_ts
                if "short_qty" in hint:
                    qty, _ = _leg_qty_from_hint(hint, "short")
                    current_short = qty
                    short_ws_obs_ts = obs_ts or short_ws_obs_ts

    if rest_confirmed_bundle(prev_bundle) and not ws_qty_trusted:
        lc_long = qty_decimal(prev_bundle.get("last_confirmed_long_qty"))
        lc_short = qty_decimal(prev_bundle.get("last_confirmed_short_qty"))
        if lc_long is not None:
            current_long = lc_long
        if lc_short is not None:
            current_short = lc_short
        conflicts.append("hint_qty_ignored_rest_confirmed")

    last_conf_long = qty_decimal(prev_bundle.get("last_confirmed_long_qty")) if prev_bundle else None
    last_conf_short = qty_decimal(prev_bundle.get("last_confirmed_short_qty")) if prev_bundle else None
    last_conf_ts = float(prev_bundle.get("last_confirmed_snapshot_timestamp") or 0) if prev_bundle else None

    acct_long = qty_decimal((accounting or {}).get("long_qty"))
    acct_short = qty_decimal((accounting or {}).get("short_qty"))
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
    attach_accounting_observation(bundle, accounting=accounting)
    return bundle


