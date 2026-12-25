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


def _validated_rest_short_zero(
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
    obs = (bundle or {}).get("observed_rest_short_qty")
    if obs is None:
        return False, "rest_short_qty_unknown"
    obs_dec = _dec_strict(obs)
    if obs_dec is None:
        return False, "rest_short_qty_invalid"
    if obs_dec != 0:
        return False, "rest_short_not_zero"
    short_state = str((bundle or {}).get("short_state") or "")
    if short_state in (READ_FAILED, STALE, UNKNOWN, CONFLICTING):
        return False, f"rest_short_state_{short_state.lower()}"
    if "accounting_short_mismatch" in ((bundle or {}).get("conflicts") or []):
        return False, "position_authority_conflicting"
    return True, ""


def _long_entry_anchor_in_evidence(evidence: dict[str, Any] | None) -> bool:
    if not evidence:
        return False
    ref = _dec_strict(evidence.get("reference_long_qty"))
    if ref is not None and ref > 0:
        return True
    entry = _dec_strict(evidence.get("entry_qty_total"))
    return entry is not None and entry > 0


def _confirmed_primary_short_exit_for_opening_cancel(
    session_doc: dict[str, Any],
    position_authority: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: Any,
    ws_confirmed_final: bool,
    preview: dict[str, Any] | None,
    decision_time: float | None = None,
) -> tuple[bool, str]:
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real
    from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed

    profile = direction_profile_for_real(session_doc, preview)
    if not profile.is_short_primary():
        return False, "not_short_primary"
    if session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"):
        return False, "initial_phase_retired"
    if not ws_confirmed_final:
        return False, "primary_exit_ws_not_final"
    if trade_generation is not None and session_doc.get("trade_generation") not in (None, trade_generation):
        return False, "trade_generation_mismatch"
    long_ok, long_reason = _validated_rest_long_zero(
        position_authority,
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        decision_time=decision_time,
    )
    if not long_ok:
        return False, long_reason
    obs_short = _dec_strict((position_authority or {}).get("observed_rest_short_qty"))
    if obs_short is not None and obs_short != 0:
        return False, "rest_short_not_zero"
    stp = (session_doc.get("exit_legs") or {}).get("short_tp") or {}
    if not leg_is_exchange_confirmed(stp):
        return False, "short_tp_not_exchange_confirmed"
    snap = session_doc.get("confirmed_position_snapshot") or {}
    sq = _dec_strict(snap.get("short_qty"))
    if sq is not None and sq > 0:
        return False, "confirmed_snapshot_short_open"
    return True, ""


def opening_cleanup_short_primary_unfilled_hedge_path(
    session_doc: dict[str, Any],
    position_authority: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: Any,
    ws_confirmed_final: bool,
    preview: dict[str, Any] | None,
) -> bool:
    """SHORT initial-phase opening cancel when no confirmed long-entry anchor exists."""
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session_doc, preview)
    if not profile.is_short_primary():
        return False
    evidence = get_long_exit_evidence(
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
    )
    if _long_entry_anchor_in_evidence(evidence):
        return False
    ok, _reason = _confirmed_primary_short_exit_for_opening_cancel(
        session_doc,
        position_authority,
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        ws_confirmed_final=ws_confirmed_final,
        preview=preview,
    )
    return ok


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
    preview: dict[str, Any] | None = None,
    ws_confirmed_final: bool = True,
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

    short_primary_path = opening_cleanup_short_primary_unfilled_hedge_path(
        session_doc,
        position_authority,
        symbol=sym,
        live_setup_id=sid,
        trade_generation=trade_generation,
        ws_confirmed_final=ws_confirmed_final,
        preview=preview,
    )

    evidence = exit_evidence or get_long_exit_evidence(
        symbol=sym, live_setup_id=sid, trade_generation=trade_generation
    )
    if not short_primary_path:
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
    if short_primary_path:
        short_ok, short_reason = _confirmed_primary_short_exit_for_opening_cancel(
            session_doc,
            position_authority,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            ws_confirmed_final=ws_confirmed_final,
            preview=preview,
            decision_time=decision_time,
        )
        if not short_ok:
            out["blocked_reason"] = short_reason
            _trace(
                source_path=source_path,
                symbol=sym,
                live_setup_id=sid,
                trade_generation=trade_generation,
                position_authority=position_authority,
                exit_evidence=evidence,
                allowed=False,
                reason=short_reason,
                cancel_plan=cancel_plan,
            )
            return out
        pending = list(cancel_plan.get("pending_cancels") or [])
        stp = (session_doc.get("exit_legs") or {}).get("short_tp") or {}
        auth = {
            "version": AUTH_VERSION,
            "allowed": True,
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": trade_generation,
            "source_path": source_path,
            "issued_at": time.time(),
            "authorization_mode": "short_primary_initial_tp_exit",
            "primary_exit_leg": "short_tp",
            "primary_exit_confirmed_price": stp.get("exchange_confirmed_price")
            or stp.get("confirmed_price"),
            "position_authority_snapshot_timestamp": (position_authority or {}).get("snapshot_timestamp"),
            "position_authority_observed_rest_long_qty": (position_authority or {}).get("observed_rest_long_qty"),
            "position_authority_observed_rest_short_qty": (position_authority or {}).get("observed_rest_short_qty"),
            "authorized_order_ids": [str(p.get("order_id")) for p in pending if p.get("order_id")],
            "authorized_order_link_ids": [str(p.get("order_link_id")) for p in pending if p.get("order_link_id")],
        }
        out["allowed"] = True
        out["authorization"] = auth
        out["primary_short_exit_confirmed"] = True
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
    if authorization.get("authorization_mode") == "short_primary_initial_tp_exit":
        short_ok, short_reason = _confirmed_primary_short_exit_for_opening_cancel(
            session_doc,
            position_authority,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=trade_generation,
            ws_confirmed_final=True,
            preview=None,
            decision_time=decision_time,
        )
        if not short_ok:
            return False, short_reason
        pa_short = authorization.get("position_authority_observed_rest_short_qty")
        cur_short = (position_authority or {}).get("observed_rest_short_qty")
        if pa_short is not None and cur_short is not None and str(pa_short) != str(cur_short):
            return False, "position_authority_short_observation_changed"
        return True, ""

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