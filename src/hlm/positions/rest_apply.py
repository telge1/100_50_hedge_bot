"""Pure REST reconcile ingest (legacy ``ingest_rest_reconcile`` core path)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .constants import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CONFLICTING,
    READ_FAILED,
    SOURCE_REST,
    STALE,
    UNKNOWN,
)
from .models import EvidenceScope
from .qty import avg_from_rows, mark_from_rows, qty_decimal, unrealised_from_rows
from .reconcile_normalize import normalize_reconcile_positions_bundle


def classify_observed_leg(*, qty: Decimal, conflicting: bool) -> str:
    if conflicting:
        return CONFLICTING
    if qty > 0:
        return CONFIRMED_ACTIVE
    return CONFIRMED_FLAT


def rest_confirmed_bundle(prev_bundle: dict[str, Any] | None) -> bool:
    if not isinstance(prev_bundle, dict):
        return False
    return (
        str(prev_bundle.get("freshness") or "") == "fresh"
        and str(prev_bundle.get("data_validity") or "") == "valid"
    )


def bundle_to_public(bundle: dict[str, Any]) -> dict[str, Any]:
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


def timestamps_from_reconcile(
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
    if obs is None and isinstance(read_meta, dict) and "observation_timestamp" in read_meta:
        return 0.0, recv_ts
    if obs is None and snapshot_timestamp is not None:
        obs = snapshot_timestamp
    obs_ts = float(obs if obs is not None else recv_ts)
    return obs_ts, recv_ts


def attach_accounting_observation(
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


def apply_rest_reconcile_ingest(
    *,
    scope: EvidenceScope,
    prev_bundle: dict[str, Any] | None,
    reconcile: dict[str, Any] | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
    normalized: dict[str, Any] | None = None,
    snapshot_timestamp: float | None = None,
    observation_timestamp: float | None = None,
    receive_timestamp: float | None = None,
    max_ws_age_sec: float = 30.0,
    now: float | None = None,
) -> dict[str, Any]:
    """Return public bundle after REST evidence evaluation (does not mutate external stores)."""
    sym = scope.normalized_symbol()
    sid = str(scope.live_setup_id or "")
    trade_generation = scope.trade_generation
    clock = time.time() if now is None else now
    obs_ts, recv_ts = timestamps_from_reconcile(
        reconcile if isinstance(reconcile, dict) else None,
        observation_timestamp=observation_timestamp,
        receive_timestamp=receive_timestamp,
        snapshot_timestamp=snapshot_timestamp,
        now=clock,
    )

    read_meta = (reconcile or {}).get("positions_read") if isinstance(reconcile, dict) else None
    transport_ok = bool((reconcile or {}).get("ok"))
    if read_meta is not None:
        transport_ok = transport_ok and bool(read_meta.get("ok"))

    norm = normalized if normalized is not None else normalize_reconcile_positions_bundle(reconcile, symbol=sym)
    data_valid = bool(norm.get("ok"))

    observed_long: Decimal | None = qty_decimal(norm.get("long_qty")) if data_valid else None
    observed_short: Decimal | None = qty_decimal(norm.get("short_qty")) if data_valid else None

    conflicts: list[str] = []
    evidence: list[str] = []

    if transport_ok and data_valid:
        evidence.append("rest_snapshot")

    acct_long = qty_decimal((accounting or {}).get("long_qty"))
    acct_short = qty_decimal((accounting or {}).get("short_qty"))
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
        if ws_ts and (clock - ws_ts) > max_ws_age_sec:
            evidence.append("ws_position_hint_stale_ignored")
        else:
            evidence.append("ws_position_observation")
            ws_long = qty_decimal(ws_position_hint.get("long_qty"))
            if ws_long is not None and data_valid and observed_long is not None and ws_long != observed_long:
                conflicts.append("ws_long_mismatch")
                long_ws_conflict = True
            ws_short = qty_decimal(ws_position_hint.get("short_qty"))
            if ws_short is not None and data_valid and observed_short is not None and ws_short != observed_short:
                conflicts.append("ws_short_mismatch")
                short_ws_conflict = True

    prev = prev_bundle
    last_conf_long = qty_decimal(prev.get("last_confirmed_long_qty")) if prev else None
    last_conf_short = qty_decimal(prev.get("last_confirmed_short_qty")) if prev else None
    last_conf_ts = float(prev.get("last_confirmed_snapshot_timestamp") or 0) if prev else None

    def _failed_bundle(*, retain_prev: bool) -> dict[str, Any]:
        if retain_prev and prev:
            base = dict(prev)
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
                    "failed_read_timestamp": clock,
                    "received_timestamp": clock,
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
            "account_scope": scope.account_scope,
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
            "failed_read_timestamp": clock,
            "received_timestamp": clock,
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

    if not transport_ok or not data_valid or obs_ts <= 0:
        return bundle_to_public(_failed_bundle(retain_prev=bool(prev)))

    if last_conf_ts and obs_ts < last_conf_ts:
        conflicts.append("rest_snapshot_timestamp_regression")
        bundle = dict(prev or {})
        bundle.update(
            {
                "conflicts": list(set(list(bundle.get("conflicts") or []) + conflicts)),
                "reason": "rest_snapshot_timestamp_regression",
                "received_timestamp": recv_ts,
            }
        )
        return bundle_to_public(bundle)

    assert observed_long is not None and observed_short is not None
    long_state = classify_observed_leg(qty=observed_long, conflicting=long_ws_conflict)
    short_state = classify_observed_leg(qty=observed_short, conflicting=short_ws_conflict)

    bundle = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": trade_generation,
        "account_scope": scope.account_scope,
        "current_long_qty": observed_long,
        "current_short_qty": observed_short,
        "observed_rest_long_qty": observed_long,
        "observed_rest_short_qty": observed_short,
        "last_confirmed_long_qty": observed_long,
        "last_confirmed_short_qty": observed_short,
        "long_avg_price": avg_from_rows(list(norm.get("long_rows") or [])),
        "short_avg_price": avg_from_rows(list(norm.get("short_rows") or [])),
        "long_unrealised_pnl": unrealised_from_rows(list(norm.get("long_rows") or [])),
        "short_unrealised_pnl": unrealised_from_rows(list(norm.get("short_rows") or [])),
        "mark_price": mark_from_rows(
            list(norm.get("long_rows") or []),
            list(norm.get("short_rows") or []),
        ),
        "source": SOURCE_REST,
        "snapshot_timestamp": obs_ts,
        "last_confirmed_snapshot_timestamp": obs_ts,
        "observation_revision": obs_ts,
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
    attach_accounting_observation(bundle, accounting=accounting)
    return bundle_to_public(bundle)