"""REAL dynamic BE exit lifecycle — confirmed snapshot, manual overrides, revision gating."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import HlmCombinedBeResult, compute_combined_be
from .hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
    accounting_for_order_functions,
    confirmed_snapshot,
    dependent_position_writes_blocked,
)
from .hlm_exit_phase_v1 import exit_levels_payload_for_sync, worker_fills_arm_dynamic
from .hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync, plan_initial_primary_tp_exit_sync
from .hlm_position_model_v1 import HlmPositionSnapshot
from .hlm_setup_ledger_v1 import HlmAccountingState


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str | None = None) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="worker", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def arm_dynamic_exits_on_session(session_doc: dict[str, Any], *, fills: list[Any]) -> bool:
    if session_doc.get("dynamic_exits_armed"):
        return False
    if worker_fills_arm_dynamic(fills):
        session_doc["dynamic_exits_armed"] = True
        base = str(session_doc.get("live_setup_id") or "").replace("-live", "")
        sym = str(session_doc.get("symbol") or "").upper()
        state = load_exit_state(base, symbol=sym)
        if state:
            from .hlm_exit_phase_v1 import arm_dynamic_exits

            save_exit_state(arm_dynamic_exits(state))
        _trace("real_dynamic_exits_armed", {"fills": len(fills)}, symbol=sym)
        return True
    return False


def clear_manual_overrides_on_confirmed_fill(
    session_doc: dict[str, Any],
    *,
    applied_execution_ids: list[str],
) -> bool:
    """New confirmed fills reset BE price overrides (not duplicate-only ticks)."""
    if not applied_execution_ids:
        return False
    had = bool(session_doc.get("manual_exit_overrides"))
    session_doc.pop("manual_exit_overrides", None)
    session_doc.pop("manual_exit_override_meta", None)
    if had:
        _trace(
            "real_manual_override_reset_on_fill",
            {"execution_ids": applied_execution_ids},
            symbol=str(session_doc.get("symbol") or ""),
        )
    return had


def bind_manual_override_meta(
    session_doc: dict[str, Any],
    *,
    leg: str,
    price: str,
) -> None:
    snap = confirmed_snapshot(session_doc) or {}
    meta = dict(session_doc.get("manual_exit_override_meta") or {})
    meta[leg] = {
        "price": price,
        "trade_generation": session_doc.get("trade_generation"),
        "live_setup_id": session_doc.get("live_setup_id"),
        "ledger_revision": snap.get("ledger_revision"),
        "position_revision": snap.get("position_revision"),
        "confirmed_at": time.time(),
    }
    session_doc["manual_exit_override_meta"] = meta
    overrides = dict(session_doc.get("manual_exit_overrides") or {})
    overrides[leg] = price
    session_doc["manual_exit_overrides"] = overrides
    profile = direction_profile_for_real(session_doc, None)
    mirror_legs = (
        ("short_tp", "long_sl") if profile.is_short_primary() else ("long_tp", "short_sl")
    )
    if leg in mirror_legs:
        legs = dict(session_doc.get("exit_legs") or {})
        leg_row = dict(legs.get(leg) or {})
        leg_row["exchange_confirmed_price"] = price
        leg_row["confirmed_price"] = price
        leg_row["confirmation_status"] = "exchange_confirmed"
        leg_row["sync_status"] = "Active"
        leg_row["ws_confirmed"] = True
        legs[leg] = leg_row
        session_doc["exit_legs"] = legs
    _trace(
        "real_manual_override_persisted",
        {"leg": leg, "price": price, "position_revision": snap.get("position_revision")},
        symbol=str(session_doc.get("symbol") or ""),
    )


def direction_profile_for_real(session_doc: dict[str, Any], preview: dict[str, Any] | None):
    from hlm.core.direction.profile import profile_for_side

    from .hlm_direction_config_v1 import established_session_primary_side, primary_side_from_preview

    merged = dict(session_doc or {})
    if preview:
        merged.update(preview)
    side = primary_side_from_preview(merged) or established_session_primary_side(session_doc or {})
    return profile_for_side(side)


def manual_override_map(session_doc: dict[str, Any]) -> dict[str, str]:
    raw = session_doc.get("manual_exit_overrides") or {}
    out: dict[str, str] = {}
    for leg in ("long_tp", "short_sl", "short_tp", "long_sl"):
        v = raw.get(leg)
        if v is not None and str(v).strip():
            out[leg] = str(v)
    return out


def _normalize_dynamic_exit_levels_payload(
    payload: dict[str, Any],
    *,
    state: Any,
    profile: Any,
    overrides: dict[str, str],
    dynamic: bool,
) -> dict[str, Any]:
    if not dynamic or payload.get("exit_phase") == "initial":
        return payload
    tp_leg = profile.dynamic_primary_tp_exit_leg_key
    sl_leg = profile.dynamic_hedge_sl_exit_leg_key
    tp_key = profile.dynamic_exit_price_key_for_leg(tp_leg)
    sl_key = profile.dynamic_exit_price_key_for_leg(sl_leg)
    if profile.is_long_primary():
        long_tp = overrides.get("long_tp") or payload.get("long_tp_price")
        if long_tp is None and state and state.long_tp_price is not None:
            long_tp = format(state.long_tp_price, "f")
        short_sl = overrides.get("short_sl") or payload.get("short_sl_price")
        if short_sl is None and state and state.short_sl_price is not None:
            short_sl = format(state.short_sl_price, "f")
        return {
            **payload,
            "exit_phase": "dynamic",
            tp_key: long_tp,
            sl_key: short_sl,
        }
    short_tp = overrides.get("short_tp") or payload.get("short_tp_price")
    if short_tp is None and state and state.short_tp_price is not None:
        short_tp = format(state.short_tp_price, "f")
    if short_tp is None:
        short_tp = overrides.get(tp_leg) or payload.get("long_tp_price")
    long_sl = overrides.get("long_sl") or payload.get("long_sl_price")
    if long_sl is None and state and getattr(state, "long_sl_price", None) is not None:
        long_sl = format(state.long_sl_price, "f")
    if long_sl is None:
        long_sl = overrides.get(sl_leg) or payload.get("short_sl_price")
    return {
        **payload,
        "exit_phase": "dynamic",
        "long_tp_price": None,
        "short_sl_price": None,
        tp_key: short_tp,
        sl_key: long_sl,
    }


def build_real_exit_levels(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    setup_id: str,
    symbol: str,
) -> dict[str, Any]:
    sym = symbol.upper()
    base = setup_id.replace("-live", "")
    state = load_exit_state(base, symbol=sym)
    strategy = dict((preview or {}).get("strategy") or {})
    if session_doc.get("primary_side") and not strategy.get("primary_side"):
        strategy["primary_side"] = session_doc["primary_side"]
    dynamic = bool(session_doc.get("dynamic_exits_armed"))
    overrides = manual_override_map(session_doc)
    mapped: dict[str, str] = {}
    profile = direction_profile_for_real(session_doc, preview)
    if overrides.get("long_tp"):
        mapped["long_tp"] = overrides["long_tp"]
    if overrides.get("short_sl"):
        mapped["short_sl"] = overrides["short_sl"]
    if overrides.get("short_tp"):
        mapped["short_tp"] = overrides["short_tp"]
    if overrides.get("long_sl"):
        mapped["long_sl"] = overrides["long_sl"]
    payload = exit_levels_payload_for_sync(
        state=state,
        strategy=strategy,
        manual_overrides=mapped,
        dynamic_armed=dynamic,
    )
    return _normalize_dynamic_exit_levels_payload(
        payload,
        state=state,
        profile=profile,
        overrides=mapped,
        dynamic=dynamic,
    )


def composite_exit_revision(
    *,
    be: HlmCombinedBeResult,
    session_doc: dict[str, Any],
) -> str:
    snap = confirmed_snapshot(session_doc) or {}
    pos_rev = str(snap.get("position_revision") or "")
    calc_rev = str(be.calculation_revision or "")
    return f"{calc_rev}:{snap.get('ledger_revision') or ''}:{pos_rev}"


def exit_targets_from_plan(sync_plan: dict[str, Any], exit_levels: dict[str, Any]) -> dict[str, str | None]:
    levels = exit_levels or {}
    plan = sync_plan or {}

    def _pick(leg: str, level_key: str, plan_key: str) -> str | None:
        ov = levels.get(level_key)
        if ov not in (None, ""):
            return str(ov)
        pv = plan.get(plan_key)
        return str(pv) if pv not in (None, "") else None

    return {
        "long_tp": _pick("long_tp", "long_tp_price", "long_tp_price"),
        "short_sl": _pick("short_sl", "short_sl_price", "short_sl_price"),
        "short_tp": _pick("short_tp", "short_tp_price", "short_tp_price"),
        "long_sl": _pick("long_sl", "long_sl_price", "long_sl_price"),
    }


def should_skip_automatic_exit_sync(
    *,
    session_doc: dict[str, Any],
    accounting: HlmAccountingState,
    be: HlmCombinedBeResult,
    exit_levels: dict[str, Any],
    sync_plan: dict[str, Any],
    existing_legs: dict[str, Any],
) -> tuple[bool, str | None]:
    """Skip exchange amend when revision unchanged and legs already at target (preserves manual overrides)."""
    if accounting.long_qty <= 0 and accounting.short_qty <= 0:
        return True, "both_positions_flat"
    if be.calculation_status != "ok" or be.price is None:
        return False, None
    rev = composite_exit_revision(be=be, session_doc=session_doc)
    if str(session_doc.get("applied_exit_revision") or "") != rev:
        return False, None
    profile = direction_profile_for_real(session_doc, None)
    sl_leg = profile.dynamic_hedge_sl_exit_leg_key
    tp_leg = profile.dynamic_primary_tp_exit_leg_key
    targets = exit_targets_from_plan(sync_plan, exit_levels)
    for leg, want in targets.items():
        if want is None:
            if leg == sl_leg and (
                accounting.short_qty <= 0 if sl_leg == "short_sl" else accounting.long_qty <= 0
            ):
                continue
            if leg == tp_leg:
                continue
            if leg in ("short_tp", "long_sl") and leg != tp_leg and leg != sl_leg:
                continue
            return False, None
        prev = existing_legs.get(leg) or {}
        if str(prev.get("confirmed_price") or "") != str(want):
            return False, None
    return True, "exit_revision_current"


def composite_initial_long_tp_revision(
    *,
    session_doc: dict[str, Any],
    exit_levels: dict[str, Any],
    preview: dict[str, Any] | None = None,
) -> str:
    snap = confirmed_snapshot(session_doc) or {}
    profile = direction_profile_for_real(session_doc, preview)
    exit_price_key = "short_tp_price" if profile.is_short_primary() else "long_tp_price"
    tp = str((exit_levels or {}).get(exit_price_key) or "")
    tag = "initial_short_tp" if profile.is_short_primary() else "initial_long_tp"
    return f"{tag}:{tp}:{snap.get('ledger_revision') or ''}:{snap.get('position_revision') or ''}"


def should_skip_initial_long_tp_sync(
    *,
    session_doc: dict[str, Any],
    accounting: HlmAccountingState,
    exit_levels: dict[str, Any],
    existing_legs: dict[str, Any],
    preview: dict[str, Any] | None = None,
) -> tuple[bool, str | None]:
    profile = direction_profile_for_real(session_doc, preview)
    primary_qty = accounting.short_qty if profile.is_short_primary() else accounting.long_qty
    hedge_qty = accounting.long_qty if profile.is_short_primary() else accounting.short_qty
    if primary_qty <= 0:
        return True, "no_short_position" if profile.is_short_primary() else "no_long_position"
    if hedge_qty > 0:
        return True, "hedge_already_filled"
    exit_price_key = "short_tp_price" if profile.is_short_primary() else "long_tp_price"
    leg_key = profile.initial_tp_exit_leg_key
    want = str((exit_levels or {}).get(exit_price_key) or "")
    if not want:
        return True, "no_target_price"
    rev = composite_initial_long_tp_revision(session_doc=session_doc, exit_levels=exit_levels, preview=preview)
    prev = existing_legs.get(leg_key) or {}
    confirmed = _dec(prev.get("exchange_confirmed_price") or prev.get("confirmed_price"))
    requested = _dec(prev.get("requested_normalized_price"))
    wanted = _dec(want)
    valid_wanted = wanted.is_finite() and wanted > 0
    confirmed_matches = valid_wanted and confirmed.is_finite() and confirmed == wanted
    requested_matches = valid_wanted and requested.is_finite() and requested == wanted
    status = str(prev.get("confirmation_status") or "")
    if confirmed_matches and status == "exchange_confirmed":
        if str(session_doc.get("applied_exit_revision") or "") == rev:
            return True, "initial_tp_revision_current"
    if requested_matches and status in ("api_ack_pending_rest", "api_ack_only", "exchange_confirmed"):
        if confirmed_matches or status == "api_ack_pending_rest":
            return True, "initial_tp_submit_in_flight_or_pending_rest"
    return False, None


def plan_real_initial_long_tp_sync(
    *,
    symbol: str,
    setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    ledger: HlmAccountingState,
    position_snapshot: HlmPositionSnapshot | None,
    existing_legs: dict[str, Any] | None,
    operator_target_price: Decimal | None = None,
) -> dict[str, Any]:
    profile = direction_profile_for_real(session_doc, preview)
    accounting = accounting_for_order_functions(session_doc, ledger)
    if accounting is None:
        return {"ok": False, "reason": "no_accounting"}
    if dependent_position_writes_blocked(session_doc):
        return {"ok": False, "blocked": True, "reason": "position_reconciliation_pending"}
    primary_qty = accounting.short_qty if profile.is_short_primary() else accounting.long_qty
    hedge_qty = accounting.long_qty if profile.is_short_primary() else accounting.short_qty
    if confirmed_snapshot(session_doc) is None and primary_qty > 0:
        return {"ok": False, "blocked": True, "reason": "missing_confirmed_position_snapshot"}
    if session_doc.get("dynamic_exits_armed"):
        return {"ok": False, "skipped": True, "reason": "dynamic_exits_armed"}
    if primary_qty <= 0:
        return {
            "ok": True,
            "skipped": True,
            "reason": "no_short_position" if profile.is_short_primary() else "no_long_position",
        }
    if hedge_qty > 0:
        return {"ok": False, "skipped": True, "reason": "hedge_already_filled"}

    exit_levels = build_real_exit_levels(
        session_doc=session_doc,
        preview=preview,
        setup_id=setup_id,
        symbol=symbol,
    )
    manual_drag_leg: str | None = None
    manual_drag_price: Decimal | None = None
    if operator_target_price is not None:
        from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

        sym_u = symbol.upper()
        px = round_trade_price(sym_u, operator_target_price)
        px_s = format_trade_price(sym_u, px)
        exit_price_key = "short_tp_price" if profile.is_short_primary() else "long_tp_price"
        exit_levels = {**exit_levels, exit_price_key: px_s}
        manual_drag_leg = profile.initial_tp_exit_leg_key
        manual_drag_price = px
    if str(exit_levels.get("exit_phase") or "") != "initial":
        return {"ok": False, "reason": "not_initial_phase"}
    sync = plan_initial_primary_tp_exit_sync(
        symbol=symbol,
        setup_id=setup_id.replace("-live", ""),
        accounting=accounting,
        exit_levels=exit_levels,
        existing_legs=existing_legs or {},
        manual_drag_leg=manual_drag_leg,
        manual_drag_price=manual_drag_price,
        profile=profile,
    )
    skip, skip_reason = should_skip_initial_long_tp_sync(
        session_doc=session_doc,
        accounting=accounting,
        exit_levels=exit_levels,
        existing_legs=existing_legs or {},
        preview=preview,
    )
    exit_price_key = "short_tp_price" if profile.is_short_primary() else "long_tp_price"
    _trace(
        "real_initial_long_tp_plan",
        {
            "skip": skip,
            "skip_reason": skip_reason,
            "primary_side": profile.primary_position_side,
            "tp_target": exit_levels.get(exit_price_key),
            "sync_status": sync.get("status"),
        },
        symbol=symbol.upper(),
    )
    return {
        "ok": sync.get("status") == "PREPARED",
        "skip_automatic_sync": skip,
        "skip_reason": skip_reason,
        "sync_plan": sync,
        "exit_levels": exit_levels,
        "accounting": accounting,
        "composite_exit_revision": composite_initial_long_tp_revision(
            session_doc=session_doc, exit_levels=exit_levels, preview=preview
        ),
        "initial_long_tp": True,
    }


def plan_real_dynamic_exit_sync(
    *,
    symbol: str,
    setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    ledger: HlmAccountingState,
    position_snapshot: HlmPositionSnapshot | None,
    existing_legs: dict[str, Any] | None,
) -> dict[str, Any]:
    accounting = accounting_for_order_functions(session_doc, ledger)
    if accounting is None:
        return {"ok": False, "reason": "no_accounting"}
    if dependent_position_writes_blocked(session_doc):
        return {"ok": False, "blocked": True, "reason": "position_reconciliation_pending"}
    snap = confirmed_snapshot(session_doc)
    if snap is None and (accounting.long_qty > 0 or accounting.short_qty > 0):
        return {"ok": False, "blocked": True, "reason": "missing_confirmed_position_snapshot"}
    if accounting.long_qty <= 0 and accounting.short_qty <= 0:
        return {"ok": True, "skipped": True, "reason": "both_positions_flat"}

    be = compute_combined_be(accounting, position_snapshot, calculated_at="real")
    exit_levels = build_real_exit_levels(
        session_doc=session_doc,
        preview=preview,
        setup_id=setup_id,
        symbol=symbol,
    )
    if str(exit_levels.get("exit_phase") or "") == "initial":
        pass
    profile = direction_profile_for_real(session_doc, preview)
    sl_key = profile.dynamic_exit_price_key_for_leg(profile.dynamic_hedge_sl_exit_leg_key)
    if profile.is_long_primary() and accounting.short_qty <= 0:
        exit_levels = {**exit_levels, sl_key: None}
    elif profile.is_short_primary() and accounting.long_qty <= 0:
        exit_levels = {**exit_levels, sl_key: None}

    sync = plan_dynamic_be_exit_sync(
        symbol=symbol,
        setup_id=setup_id.replace("-live", ""),
        accounting=accounting,
        position_snapshot=position_snapshot,
        calculated_at="real",
        exit_levels=exit_levels,
        existing_legs=existing_legs or {},
        profile=profile,
    )
    skip, skip_reason = should_skip_automatic_exit_sync(
        session_doc=session_doc,
        accounting=accounting,
        be=be,
        exit_levels=exit_levels,
        sync_plan=sync,
        existing_legs=existing_legs or {},
    )
    dl007 = (sync.get("approved_decisions") or {}).get("DL-007") if isinstance(sync.get("approved_decisions"), dict) else None
    _trace(
        "real_be_exit_plan",
        {
            "skip": skip,
            "skip_reason": skip_reason,
            "be_center": be.price and format(be.price, "f"),
            "calculation_revision": be.calculation_revision,
            "position_revision": (snap or {}).get("position_revision"),
            "long_tp_target": exit_levels.get("long_tp_price"),
            "short_sl_target": exit_levels.get("short_sl_price"),
            "manual_overrides": manual_override_map(session_doc),
            "sync_status": sync.get("status"),
        },
        symbol=symbol.upper(),
    )
    return {
        "ok": sync.get("status") in ("PREPARED", "PREPARED_DL006_FULL_CLOSE"),
        "skip_automatic_sync": skip,
        "skip_reason": skip_reason,
        "sync_plan": sync,
        "combined_be": be.to_dict(),
        "exit_levels": exit_levels,
        "accounting": accounting,
        "composite_exit_revision": composite_exit_revision(be=be, session_doc=session_doc),
    }


def record_applied_exit_revision(session_doc: dict[str, Any], revision: str) -> None:
    session_doc["applied_exit_revision"] = revision