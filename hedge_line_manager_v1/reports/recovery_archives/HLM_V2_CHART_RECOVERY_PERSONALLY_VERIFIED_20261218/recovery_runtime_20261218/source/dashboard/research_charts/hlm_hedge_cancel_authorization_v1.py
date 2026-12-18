"""P2C — unified authorization for automatic opening-hedge cancel on long exit."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_long_exit_evidence_v1 import (
    attempt_rest_long_exit_recovery,
    get_long_exit_evidence,
)
from .hlm_position_authority_v1 import CONFLICTING, READ_FAILED, SOURCE_REST, STALE, UNKNOWN

AUTH_VERSION = "p2c_fail_closed_v1"
AUTH_MAX_AGE_SEC = 120.0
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


def _trace(
    *,
    source_path: str,
    symbol: str,
    live_setup_id: str,
    trade_generation: Any,
    position_authority: dict[str, Any] | None,
    exit_evidence: dict[str, Any] | None,
    allowed: bool,
    reason: str | None,
    cancel_plan: dict[str, Any] | None,
    actual_exchange_writes: int = 0,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_hedge_cancel_authorization_decision

        trace_hedge_cancel_authorization_decision(
            source_path=source_path,
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=exit_evidence,
            allowed=allowed,
            reason=reason,
            cancel_plan=cancel_plan,
            actual_exchange_writes=actual_exchange_writes,
        )
    except Exception:
        pass


def _validated_rest_long_zero(
    bundle: dict[str, Any] | None,
    *,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    trade_generation: Any = None,
    decision_time: float | None = None,
) -> tuple[bool, str]:
    ok, reason = position_authority_usable_for_cancel(
        bundle,
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        decision_time=decision_time,
    )
    if not ok:
        return False, reason
    obs = (bundle or {}).get("observed_rest_long_qty")
    if obs is None:
        return False, "rest_long_qty_unknown"
    obs_dec = _dec_strict(obs)
    if obs_dec is None:
        return False, "rest_long_qty_invalid"
    if obs_dec != 0:
        return False, "rest_long_not_zero"
    if "rest_snapshot_timestamp_regression" in ((bundle or {}).get("conflicts") or []):
        return False, "rest_snapshot_stale"
    return True, ""


def _ownership_ready(cancel_plan: dict[str, Any] | None) -> tuple[bool, str]:
    if not cancel_plan:
        return False, "cancel_plan_missing"
    if not cancel_plan.get("open_orders_snapshot_ok", True):
        return False, "open_orders_snapshot_unavailable"
    pending = list(cancel_plan.get("pending_cancels") or [])
    if not pending:
        return False, "no_pending_opening_hedge_cancels"
    if not all(p.get("ownership_ok") for p in pending):
        return False, "hedge_order_ownership_failed"
    return True, ""


def evaluate_opening_hedge_cancel_authorization(
    *,
    source_path: str,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    position_authority: dict[str, Any] | None,
    cancel_plan: dict[str, Any] | None,
    executor: Any | None = None,
    exit_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    sid = str(live_setup_id or session_doc.get("live_setup_id") or "")
    trade_generation = session_doc.get("trade_generation")
    out: dict[str, Any] = {
        "allowed": False,
        "blocked_reason": None,
        "authorization": None,
        "exit_evidence": None,
        "position_authority": position_authority,
        "source_path": source_path,
    }
    if not sym or not sid:
        out["blocked_reason"] = "symbol_or_setup_missing"
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=None,
            allowed=False,
            reason=out["blocked_reason"],
            cancel_plan=cancel_plan,
        )
        return out

    own_ok, own_reason = _ownership_ready(cancel_plan)
    if not own_ok:
        out["blocked_reason"] = own_reason
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=exit_evidence,
            allowed=False,
            reason=own_reason,
            cancel_plan=cancel_plan,
        )
        return out

    decision_time = time.time()
    rest_ok, rest_reason = _validated_rest_long_zero(
        position_authority,
        symbol=sym,
        live_setup_id=sid,
        trade_generation=trade_generation,
        decision_time=decision_time,
    )
    if not rest_ok:
        out["blocked_reason"] = rest_reason
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=exit_evidence,
            allowed=False,
            reason=rest_reason,
            cancel_plan=cancel_plan,
        )
        return out

    evidence = exit_evidence or get_long_exit_evidence(
        symbol=sym, live_setup_id=sid, trade_generation=trade_generation
    )
    if not evidence or not evidence.get("full_exit_confirmed"):
        recovered = attempt_rest_long_exit_recovery(
            executor,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            session_doc=session_doc,
        )
        if recovered:
            evidence = recovered
    out["exit_evidence"] = evidence
    if not evidence:
        out["blocked_reason"] = "long_exit_evidence_missing"
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=None,
            allowed=False,
            reason=out["blocked_reason"],
            cancel_plan=cancel_plan,
        )
        return out

    if evidence.get("trade_generation") not in (None, trade_generation):
        out["blocked_reason"] = "exit_evidence_generation_mismatch"
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=evidence,
            allowed=False,
            reason=out["blocked_reason"],
            cancel_plan=cancel_plan,
        )
        return out

    if not evidence.get("full_exit_confirmed"):
        out["blocked_reason"] = "long_exit_not_full"
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=evidence,
            allowed=False,
            reason=out["blocked_reason"],
            cancel_plan=cancel_plan,
        )
        return out

    exit_obs = float(evidence.get("latest_observation_timestamp") or 0)
    rest_obs = float((position_authority or {}).get("snapshot_timestamp") or 0)
    if exit_obs and rest_obs and rest_obs < exit_obs:
        out["blocked_reason"] = "rest_snapshot_before_exit_evidence"
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=evidence,
            allowed=False,
            reason=out["blocked_reason"],
            cancel_plan=cancel_plan,
        )
        return out

    ref_long = _dec_strict(evidence.get("reference_long_qty"))
    if ref_long is None or ref_long <= 0:
        out["blocked_reason"] = "no_prior_confirmed_long_fill"
        _trace(
            source_path=source_path,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            position_authority=position_authority,
            exit_evidence=evidence,
            allowed=False,
            reason=out["blocked_reason"],
            cancel_plan=cancel_plan,
        )
        return out

    pending = list(cancel_plan.get("pending_cancels") or [])
    auth = {
        "version": AUTH_VERSION,
        "allowed": True,
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": trade_generation,
        "source_path": source_path,
        "issued_at": time.time(),
        "exit_evidence_exec_total": evidence.get("exit_qty_total"),
        "exit_evidence_exec_ids": list(evidence.get("exec_ids") or []),
        "exit_evidence_reference_long_qty": evidence.get("reference_long_qty"),
        "position_authority_snapshot_timestamp": (position_authority or {}).get("snapshot_timestamp"),
        "position_authority_observed_rest_long_qty": (position_authority or {}).get("observed_rest_long_qty"),
        "authorized_order_ids": [str(p.get("order_id")) for p in pending if p.get("order_id")],
        "authorized_order_link_ids": [str(p.get("order_link_id")) for p in pending if p.get("order_link_id")],
    }
    out["allowed"] = True
    out["authorization"] = auth
    _trace(
        source_path=source_path,
        symbol=sym,
        live_setup_id=sid,
        trade_generation=trade_generation,
        position_authority=position_authority,
        exit_evidence=evidence,
        allowed=True,
        reason=None,
        cancel_plan=cancel_plan,
    )
    return out


def confirm_hedge_cancel_at_write_boundary(
    authorization: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    cancel_plan: dict[str, Any] | None,
    position_authority: dict[str, Any] | None,
) -> tuple[bool, str]:
    decision_time = time.time()
    if not validate_hedge_cancel_authorization(
        authorization,
        symbol=symbol,
        live_setup_id=live_setup_id,
        session_doc=session_doc,
        cancel_plan=cancel_plan,
    ):
        return False, "hedge_cancel_authorization_missing_or_invalid"
    issued = float(authorization.get("issued_at") or 0)
    if issued <= 0 or (decision_time - issued) > AUTH_MAX_AGE_SEC:
        return False, "authorization_stale"
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    trade_generation = session_doc.get("trade_generation")
    rest_ok, rest_reason = _validated_rest_long_zero(
        position_authority,
        symbol=sym,
        live_setup_id=sid,
        trade_generation=trade_generation,
        decision_time=decision_time,
    )
    if not rest_ok:
        return False, rest_reason
    pa_ts = authorization.get("position_authority_snapshot_timestamp")
    cur_ts = (position_authority or {}).get("snapshot_timestamp")
    if pa_ts is not None and cur_ts is not None and float(pa_ts) != float(cur_ts):
        return False, "position_authority_snapshot_changed"
    pa_obs = authorization.get("position_authority_observed_rest_long_qty")
    cur_obs = (position_authority or {}).get("observed_rest_long_qty")
    if pa_obs is not None and cur_obs is not None and str(pa_obs) != str(cur_obs):
        return False, "position_authority_observation_changed"
    trade_generation = session_doc.get("trade_generation")
    evidence = get_long_exit_evidence(
        symbol=symbol.upper(), live_setup_id=live_setup_id, trade_generation=trade_generation
    )
    if not evidence or not evidence.get("full_exit_confirmed"):
        return False, "exit_evidence_not_current"
    if evidence.get("trade_generation") not in (None, trade_generation):
        return False, "exit_evidence_generation_mismatch"
    auth_exec = sorted(str(x) for x in (authorization.get("exit_evidence_exec_ids") or []) if x)
    cur_exec = sorted(str(x) for x in (evidence.get("exec_ids") or []) if x)
    if auth_exec and cur_exec != auth_exec:
        return False, "exit_evidence_exec_ids_changed"
    ref = _dec_strict(evidence.get("reference_long_qty"))
    if ref is None or ref <= 0:
        return False, "no_prior_confirmed_long_fill"
    exit_obs = float(evidence.get("latest_observation_timestamp") or 0)
    rest_obs = float((position_authority or {}).get("snapshot_timestamp") or 0)
    if exit_obs and rest_obs and rest_obs < exit_obs:
        return False, "rest_snapshot_before_exit_evidence"
    return True, ""


def validate_hedge_cancel_authorization(
    authorization: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    cancel_plan: dict[str, Any] | None = None,
) -> bool:
    if not authorization or not authorization.get("allowed"):
        return False
    if authorization.get("version") != AUTH_VERSION:
        return False
    if str(authorization.get("symbol") or "").upper() != symbol.upper():
        return False
    if str(authorization.get("live_setup_id") or "") != str(live_setup_id or ""):
        return False
    if authorization.get("trade_generation") != session_doc.get("trade_generation"):
        return False
    if cancel_plan:
        pending = list(cancel_plan.get("pending_cancels") or [])
        if pending:
            auth_ids = set(authorization.get("authorized_order_ids") or [])
            auth_links = set(authorization.get("authorized_order_link_ids") or [])
            for row in pending:
                oid = str(row.get("order_id") or "")
                link = str(row.get("order_link_id") or "")
                if oid and oid not in auth_ids:
                    return False
                if link and auth_links and link not in auth_links:
                    return False
    return True