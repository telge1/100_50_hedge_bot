"""Full-trade BE exit closure — long TP first, short SL first, both flat (confirmed snapshot)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import accounting_for_order_functions, confirmed_snapshot
from .hlm_exit_decisions_v1 import plan_dl007_remainder_close
from .hlm_setup_ledger_v1 import HlmAccountingState
from .hlm_trade_coordinator_v1 import (
    ACTION_DL007_SHORT_REMAINDER,
    ACTION_TRADE_EXIT_ORDER_CLEANUP,
    evaluate_trade_coordinator,
    require_coordinator_write_authorization,
    trade_coordinator_enforcement_enabled,
)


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


def _profile_for(session_doc: dict[str, Any], preview: dict[str, Any] | None):
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    return direction_profile_for_real(session_doc, preview)


def _leg_evidence_current(session_doc: dict[str, Any], leg: str) -> bool:
    """Existing leg evidence must match current setup/trade generation when present."""
    row = (session_doc.get("exit_legs") or {}).get(leg) or {}
    if not row:
        return False
    trade_generation = session_doc.get("trade_generation")
    row_generation = row.get("trade_generation")
    if trade_generation is not None and row_generation is not None and str(trade_generation) != str(row_generation):
        return False
    live_setup_id = session_doc.get("live_setup_id")
    row_setup_id = row.get("live_setup_id")
    if live_setup_id and row_setup_id and str(live_setup_id) != str(row_setup_id):
        return False
    return True


def _closure_scenario(
    *,
    accounting: HlmAccountingState,
    session_doc: dict[str, Any],
) -> str:
    snap = confirmed_snapshot(session_doc)
    long_q = accounting.long_qty
    short_q = accounting.short_qty
    if snap:
        long_q = _dec(snap.get("long_qty"))
        short_q = _dec(snap.get("short_qty"))
    if long_q <= 0 and short_q <= 0:
        return "both_flat"
    if long_q <= 0 and short_q > 0:
        return "long_exit_short_remainder"
    if short_q <= 0 and long_q > 0:
        return "short_exit_long_remainder"
    return "hedged_active"


def _fill_field(fill: Any, name: str) -> Any:
    if isinstance(fill, dict):
        return fill.get(name)
    return getattr(fill, name, None)


def _worker_ledger_fills(setup_id: str) -> tuple[list[Any], Any]:
    """Existing worker fills ledger (persisted at ingest) — read-only, no new store."""
    try:
        import json

        from .hlm_worker_status_v1 import worker_data_dir

        base = str(setup_id or "").replace("-live", "")
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in base)
        path = worker_data_dir() / f"ledger_{safe}.json"
        if not path.is_file():
            return [], None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return list(payload.get("fills") or []), payload.get("trade_generation")
    except Exception:
        return [], None


def _leg_fill_evidence(
    session_doc: dict[str, Any],
    *,
    leg: str,
    profile: Any,
    accounting: Any,
    applied_fill_orders: Any,
    ledger_fills: Any,
    setup_id: str,
    is_primary: bool,
) -> tuple[bool, str]:
    """Uniquely booked fill evidence for one bound native exit leg (§5.16).

    Requires: native-bound order id for the leg, a this-tick applied
    composite (execId, orderId) pair for that order, generation/setup-current
    leg evidence, expected side/idx on ledger fills, and cumulative matched
    quantity covering the required full-exit quantity when ledger fills are
    available. Flatness alone never satisfies this check.
    """
    row = (session_doc.get("exit_legs") or {}).get(leg) or {}
    if not row:
        return False, "missing_leg_evidence"
    if not _leg_evidence_current(session_doc, leg):
        return False, "stale_leg_evidence"
    bound_oid = str(row.get("order_id") or "").strip()
    if not bound_oid or not row.get("native_order_bound"):
        return False, "leg_not_native_bound"
    pairs = {
        (str(eid), str(oid))
        for eid, oid in (applied_fill_orders or ())
        if str(eid) and str(oid)
    }
    matched_eids = {eid for eid, oid in pairs if oid == bound_oid}
    if not matched_eids:
        return False, "no_applied_fill_for_bound_leg"
    if is_primary:
        exp_idx, exp_side = profile.primary_position_idx, profile.primary_close_side
    else:
        exp_idx, exp_side = profile.hedge_position_idx, profile.hedge_close_side
    fills = list(ledger_fills or [])
    if not fills:
        fills, file_tg = _worker_ledger_fills(setup_id)
        if fills and file_tg is not None and session_doc.get("trade_generation") is not None:
            if str(file_tg) != str(session_doc.get("trade_generation")):
                return False, "ledger_generation_mismatch"
    if not fills:
        return False, "ledger_unavailable"
    session_tg = session_doc.get("trade_generation")
    session_setup = str(session_doc.get("live_setup_id") or "")

    def _fill_current(f: Any) -> bool:
        gen = _fill_field(f, "trade_generation")
        if gen is None:
            gen = _fill_field(f, "generation")
        if gen is not None and session_tg is not None and str(gen) != str(session_tg):
            return False
        fsetup = _fill_field(f, "live_setup_id") or _fill_field(f, "setup_id")
        if fsetup and session_setup and str(fsetup) != session_setup:
            return False
        return True

    fills = [f for f in fills if _fill_current(f)]
    if not fills:
        return False, "ledger_unavailable"

    def _qty(f: Any) -> Decimal:
        return _dec(_fill_field(f, "qty"))

    def _idx(f: Any) -> Any:
        idx = _fill_field(f, "position_idx")
        if idx is None:
            idx = _fill_field(f, "positionIdx")
        return idx

    def _act(f: Any) -> str:
        return str(_fill_field(f, "action") or "")

    leg_fills = [f for f in fills if str(_fill_field(f, "order_id") or "") == bound_oid]
    if not leg_fills:
        return False, "bound_leg_fill_not_in_ledger"
    for f in leg_fills:
        if _idx(f) is not None and int(_idx(f)) != int(exp_idx):
            return False, "leg_fill_position_idx_mismatch"
        side = str(_fill_field(f, "side") or "").strip().capitalize()
        if side and side != exp_side:
            return False, "leg_fill_side_mismatch"
    if not any(str(_fill_field(f, "execution_id") or "") in matched_eids for f in leg_fills):
        return False, "applied_pair_not_in_ledger"
    cum = sum((_qty(f) for f in leg_fills), Decimal("0"))
    if is_primary:
        orig = sum(
            (
                _qty(f)
                for f in fills
                if _act(f) in ("MAIN_LONG_OPEN", "MAIN_SHORT_OPEN")
                and _idx(f) is not None
                and int(_idx(f)) == int(exp_idx)
            ),
            Decimal("0"),
        )
        if orig <= 0:
            return False, "primary_quantity_unproven"
        authorized_reductions: set[str] = set()

        def _binding_current(bound_row: Any) -> bool:
            if not isinstance(bound_row, dict):
                return False
            _gen = bound_row.get("generation", bound_row.get("trade_generation"))
            if _gen is not None and session_tg is not None and str(_gen) != str(session_tg):
                return False
            _setup = bound_row.get("live_setup_id") or bound_row.get("setup_id")
            if _setup and session_setup and str(_setup) not in (session_setup, session_setup.replace("-live", "")):
                return False
            return True

        _lc = (session_doc.get("hedge_lifecycle_p1hfg") or {}) if isinstance(session_doc.get("hedge_lifecycle_p1hfg"), dict) else {}
        if _binding_current(_lc):
            for _k in ("tp_order_id", "close_rest_order_id"):
                if _lc.get(_k):
                    authorized_reductions.add(str(_lc[_k]))
        _omap = session_doc.get("order_map") or {}
        if isinstance(_omap, dict):
            for _mapped in _omap.values():
                if isinstance(_mapped, dict) and _mapped.get("order_id") and _binding_current(_mapped):
                    authorized_reductions.add(str(_mapped["order_id"]))
        _legs = session_doc.get("exit_legs") or {}
        if isinstance(_legs, dict):
            for _leg_row in _legs.values():
                if isinstance(_leg_row, dict) and _leg_row.get("order_id") and _binding_current(_leg_row):
                    authorized_reductions.add(str(_leg_row["order_id"]))
        partials = sum(
            (
                _qty(f)
                for f in fills
                if _act(f) == "HEDGE_CLOSE_25" and _idx(f) is not None and int(_idx(f)) == int(exp_idx)
                and (not str(_fill_field(f, "side") or "").strip() or str(_fill_field(f, "side") or "").strip().capitalize() == exp_side)
                and str(_fill_field(f, "order_id") or "") != bound_oid
                and str(_fill_field(f, "order_id") or "") in authorized_reductions
            ),
            Decimal("0"),
        )
        required = orig - partials
    else:
        opens = sum(
            (
                _qty(f)
                for f in fills
                if _act(f) in ("HEDGE_OPEN_50", "RE_HEDGE_50")
                and _idx(f) is not None
                and int(_idx(f)) == int(exp_idx)
            ),
            Decimal("0"),
        )
        prior_final = sum(
            (
                _qty(f)
                for f in fills
                if _act(f) == "HEDGE_FINAL_CLOSE"
                and _idx(f) is not None
                and int(_idx(f)) == int(exp_idx)
                and str(_fill_field(f, "order_id") or "") != bound_oid
            ),
            Decimal("0"),
        )
        required = opens - prior_final
    if required > 0 and cum < required:
        return False, "partial_leg_fill"
    return True, "booked_leg_fill"


def _both_flat_booked(
    *,
    applied_fill_orders: Any,
    ledger_fills: Any,
    setup_id: str,
) -> bool:
    """Both-flat completion evidence: booked closes cover booked opens per idx.

    Covers the DL007-remainder terminal path (its fill order is not a bound
    exit leg): every applied pair this tick must exist in the fills ledger,
    and cumulative close quantity per position_idx must cover cumulative
    open quantity for that idx.
    """
    fills = list(ledger_fills or [])
    if not fills:
        fills, _tg = _worker_ledger_fills(setup_id)
    if not fills:
        return False
    pairs = {
        (str(eid), str(oid))
        for eid, oid in (applied_fill_orders or ())
        if str(eid) and str(oid)
    }
    if not pairs:
        return False
    ledger_pairs = {
        (str(_fill_field(f, "execution_id") or ""), str(_fill_field(f, "order_id") or ""))
        for f in fills
    }
    if not pairs.issubset(ledger_pairs):
        return False
    for idx, open_side, close_side in ((1, "Buy", "Sell"), (2, "Sell", "Buy")):
        opens = sum(
            (
                _dec(_fill_field(f, "qty"))
                for f in fills
                if _fill_field(f, "position_idx") is not None
                and int(_fill_field(f, "position_idx")) == idx
                and str(_fill_field(f, "side") or "").strip().capitalize() == open_side
            ),
            Decimal("0"),
        )
        closes = sum(
            (
                _dec(_fill_field(f, "qty"))
                for f in fills
                if _fill_field(f, "position_idx") is not None
                and int(_fill_field(f, "position_idx")) == idx
                and str(_fill_field(f, "side") or "").strip().capitalize() == close_side
            ),
            Decimal("0"),
        )
        if closes < opens:
            return False
    return True


def _coordinator_allows(session_doc: dict[str, Any], action: str, *, long_q: Decimal, short_q: Decimal) -> bool:
    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=str(session_doc.get("symbol") or ""),
        live_setup_id=str(session_doc.get("live_setup_id") or ""),
        accounting_long=long_q,
        accounting_short=short_q,
        open_orders_snapshot_ok=True,
        source_path="full_trade_closure",
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    return action in allowed


def process_full_trade_be_closure_tick(
    *,
    symbol: str,
    live_setup_id: str,
    setup_id: str,
    session_doc: dict[str, Any],
    ledger: HlmAccountingState | None,
    executor: Any | None,
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    applied_execution_ids: list[str] | None = None,
    applied_fill_orders: Any = None,
    ledger_fills: Any = None,
) -> dict[str, Any]:
    """Coordinate remainder recovery and terminal cleanup after BE leg fills."""
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    accounting = accounting_for_order_functions(session_doc, ledger) if ledger else None
    if accounting is None:
        out["reason"] = "no_accounting"
        return out

    scenario = _closure_scenario(accounting=accounting, session_doc=session_doc)
    out["closure_scenario"] = scenario
    profile = _profile_for(session_doc, preview)
    primary_tp_leg = profile.dynamic_primary_tp_exit_leg_key
    hedge_sl_leg = profile.dynamic_hedge_sl_exit_leg_key
    primary_tp_scenario = "long_exit_short_remainder" if profile.is_long_primary() else "short_exit_long_remainder"
    hedge_sl_scenario = "short_exit_long_remainder" if profile.is_long_primary() else "long_exit_short_remainder"
    _trace(
        "full_trade_closure_tick",
        {
            "scenario": scenario,
            "primary_side": profile.primary_position_side,
            "primary_tp_leg": primary_tp_leg,
            "hedge_sl_leg": hedge_sl_leg,
            "long_qty": format(accounting.long_qty, "f"),
            "short_qty": format(accounting.short_qty, "f"),
            "applied_execution_ids": applied_execution_ids or [],
        },
        symbol=symbol.upper(),
    )

    if scenario == "hedged_active":
        out["reason"] = "hedged_no_closure"
        return out

    out["skipped"] = False
    sym = symbol.upper()
    base = setup_id.replace("-live", "")
    long_q = accounting.long_qty
    short_q = accounting.short_qty

    tp_evidence_ok, tp_evidence_reason = _leg_fill_evidence(
        session_doc,
        leg=primary_tp_leg,
        profile=profile,
        accounting=accounting,
        applied_fill_orders=applied_fill_orders,
        ledger_fills=ledger_fills,
        setup_id=setup_id,
        is_primary=True,
    )
    out["primary_tp_evidence"] = tp_evidence_reason
    hedge_evidence_ok, hedge_evidence_reason = _leg_fill_evidence(
        session_doc,
        leg=hedge_sl_leg,
        profile=profile,
        accounting=accounting,
        applied_fill_orders=applied_fill_orders,
        ledger_fills=ledger_fills,
        setup_id=setup_id,
        is_primary=False,
    )
    out["hedge_sl_evidence"] = hedge_evidence_reason

    if scenario == primary_tp_scenario:
        session_doc["opening_writes_blocked"] = True
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc["opening_writes_blocked"] = True
        session_doc["hedge_lifecycle_p1hfg"] = lc
        if _coordinator_allows(session_doc, ACTION_DL007_SHORT_REMAINDER, long_q=long_q, short_q=short_q):
            if trade_coordinator_enforcement_enabled():
                gate = require_coordinator_write_authorization(
                    session_doc=session_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    action=ACTION_DL007_SHORT_REMAINDER,
                    accounting_long=long_q,
                    accounting_short=short_q,
                    open_orders=open_orders,
                    open_orders_snapshot_ok=open_orders_snapshot_ok,
                    preview=preview,
                    source_path="dl007_remainder",
                    stage_pending=False,
                )
                if not gate.get("authorized"):
                    out["dl007_blocked"] = gate.get("reason")
                    return out
            hedge_q = short_q if profile.is_long_primary() else long_q
            plan = plan_dl007_remainder_close(
                symbol=sym,
                setup_id=base,
                closed_leg=primary_tp_leg,
                remaining_leg=profile.hedge_position_side,
                remaining_qty=hedge_q,
                last_fill_action=primary_tp_leg,
                ws_confirmed_final=tp_evidence_ok,
            )
            out["dl007_plan"] = plan
            if plan.get("status") == "ARMED" and executor is not None and hasattr(executor, "submit_dl007_remainder_close"):
                sub = executor.submit_dl007_remainder_close(plan, symbol=sym, setup_id=base)
                out["dl007_submit"] = sub
                out["actual_exchange_writes"] += int(sub.get("actual_exchange_writes") or 0)
        from .hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick

        cleanup = process_long_exit_order_cleanup_tick(
            symbol=sym,
            live_setup_id=live_setup_id,
            setup_id=base,
            session_doc=session_doc,
            preview=preview,
            executor=executor,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            long_qty=long_q,
            short_qty=short_q,
            position_authority=session_doc.get("position_authority"),
            allow_exchange_writes=True,
        )
        out["long_exit_cleanup"] = cleanup
        out["actual_exchange_writes"] += int(cleanup.get("actual_exchange_writes") or 0)
        out["setup_completed"] = False
        return out

    if scenario == hedge_sl_scenario:
        if not hedge_evidence_ok:
            out["reason"] = f"hedge_sl_evidence_missing:{hedge_evidence_reason}"
            out["skipped"] = True
            return out
        legs = dict(session_doc.get("exit_legs") or {})
        legs.pop(hedge_sl_leg, None)
        session_doc["exit_legs"] = legs
        session_doc["opening_writes_blocked"] = True
        out[f"{hedge_sl_leg}_cleared"] = True
        if hedge_sl_leg == "short_sl":
            out["short_sl_cleared"] = True
        out["reason"] = f"{hedge_sl_leg}_filled_{primary_tp_leg}_preserved"
        return out

    if scenario == "both_flat":
        if _coordinator_allows(session_doc, ACTION_TRADE_EXIT_ORDER_CLEANUP, long_q=long_q, short_q=short_q):
            from .hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick

            cleanup = process_long_exit_order_cleanup_tick(
                symbol=sym,
                live_setup_id=live_setup_id,
                setup_id=base,
                session_doc=session_doc,
                preview=preview,
                executor=executor,
                open_orders=open_orders,
                open_orders_snapshot_ok=open_orders_snapshot_ok,
                long_qty=long_q,
                short_qty=short_q,
                position_authority=session_doc.get("position_authority"),
                allow_exchange_writes=True,
            )
            out["terminal_cleanup"] = cleanup
            out["actual_exchange_writes"] += int(cleanup.get("actual_exchange_writes") or 0)
        if not (
            tp_evidence_ok
            or hedge_evidence_ok
            or _both_flat_booked(
                applied_fill_orders=applied_fill_orders,
                ledger_fills=ledger_fills,
                setup_id=setup_id,
            )
        ):
            # Both-flat alone never completes the setup: owned cleanup above
            # may run, but bindings/lifecycle completion need booked evidence.
            out["reason"] = "both_flat_without_terminal_fill_evidence"
            return out
        session_doc.pop("exit_legs", None)
        session_doc.pop("manual_exit_overrides", None)
        session_doc.pop("manual_exit_override_meta", None)
        session_doc.pop("applied_exit_revision", None)
        session_doc["opening_writes_blocked"] = True
        out["exit_bindings_cleared"] = True
        if preview is not None:
            from .hlm_live_real_start_state_v1 import complete_pre_start_trade_lifecycle

            if complete_pre_start_trade_lifecycle(preview, session_doc, symbol=sym):
                out["preview_trade_lifecycle_reset"] = True
        return out

    return out