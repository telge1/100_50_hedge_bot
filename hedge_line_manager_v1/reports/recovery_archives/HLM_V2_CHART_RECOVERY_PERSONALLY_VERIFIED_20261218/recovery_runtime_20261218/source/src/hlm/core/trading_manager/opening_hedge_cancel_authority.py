"""REST position authority usability for opening-hedge cancel (coordinator S9 path)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from hlm.positions.constants import CONFLICTING, READ_FAILED, SOURCE_REST, STALE, UNKNOWN

SNAPSHOT_MAX_AGE_SEC = 120.0


def _dec_strict(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def _snapshot_timestamp_valid(
    raw_ts: Any,
    *,
    decision_time: float,
) -> tuple[float | None, str | None]:
    if raw_ts is None or raw_ts == "":
        return None, "position_authority_snapshot_timestamp_missing"
    try:
        ts = float(raw_ts)
    except (TypeError, ValueError):
        return None, "position_authority_snapshot_timestamp_invalid"
    if not ts > 0:
        return None, "position_authority_snapshot_timestamp_invalid"
    if ts > decision_time:
        return None, "position_authority_snapshot_timestamp_future"
    if (decision_time - ts) > SNAPSHOT_MAX_AGE_SEC:
        return None, "position_authority_snapshot_too_old"
    return ts, None


def position_authority_usable_for_cancel(
    bundle: dict[str, Any] | None,
    *,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    trade_generation: Any = None,
    decision_time: float | None = None,
) -> tuple[bool, str]:
    if not bundle:
        return False, "position_authority_missing"
    if bundle.get("freshness") == "hint_only":
        return False, "hint_only_not_rest_confirmed"
    if bundle.get("source") != SOURCE_REST:
        return False, "rest_snapshot_required"
    if str(bundle.get("freshness") or "") != "fresh":
        return False, "position_authority_not_fresh"
    if bundle.get("data_validity") != "valid":
        return False, "rest_data_invalid"
    now = float(decision_time if decision_time is not None else time.time())
    if symbol:
        if str(bundle.get("symbol") or "").upper() != symbol.upper():
            return False, "position_authority_symbol_mismatch"
    if live_setup_id:
        if str(bundle.get("live_setup_id") or "") != str(live_setup_id):
            return False, "position_authority_setup_mismatch"
    if trade_generation is not None:
        if bundle.get("trade_generation") not in (None, trade_generation):
            return False, "position_authority_generation_mismatch"
    ts, ts_reason = _snapshot_timestamp_valid(bundle.get("snapshot_timestamp"), decision_time=now)
    if ts_reason:
        return False, ts_reason
    if "rest_snapshot_timestamp_regression" in (bundle.get("conflicts") or []):
        return False, "rest_snapshot_stale"
    long_state = str(bundle.get("long_state") or "")
    if long_state in (READ_FAILED, STALE, UNKNOWN, CONFLICTING):
        return False, f"rest_long_state_{long_state.lower()}"
    conflicts = list(bundle.get("conflicts") or [])
    if CONFLICTING in conflicts or "accounting_long_mismatch" in conflicts:
        return False, "position_authority_conflicting"
    return True, ""