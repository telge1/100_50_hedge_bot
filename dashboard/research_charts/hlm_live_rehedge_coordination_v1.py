"""Re-Hedge ↔ Close Rest coordination — qty amend, cancel stale close rest, long-flat cancel."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_hedge_targets_v1 import initial_hedge_qty
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from .hlm_live_exchange_snapshot_v1 import qty_step
from .hlm_direction_config_v1 import is_short_primary_doc, primary_side_from_preview
from .hlm_live_rehedge_gate_v1 import rehedge_execution_enabled
from .hlm_live_rehedge_qty_amend_v1 import process_rehedge_qty_amend_v1
from .hlm_logical_order_link_v1 import LOGICAL_IDENTITIES_KEY


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def _session_trade_generation(session_doc: dict[str, Any]) -> int | None:
    raw = session_doc.get("trade_generation")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _entry_order_link_generation(session_doc: dict[str, Any]) -> int | None:
    try:
        fallback = _session_trade_generation(session_doc)
        return max(1, int(session_doc.get("entry_order_link_generation") or fallback or 0))
    except (TypeError, ValueError):
        return None


def _filled_rehedge_logical_identity_row(
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> dict[str, Any] | None:
    """Owned re_hedge_50 identity for the filled order (logical_order_identities only)."""
    filled_oid = str(lifecycle.get("rehedge_order_id") or "").strip()
    filled_link = str(lifecycle.get("rehedge_order_link_id") or "").strip()
    if not filled_oid and not filled_link:
        return None
    sess_tg = _session_trade_generation(session_doc)
    identities = session_doc.get(LOGICAL_IDENTITIES_KEY)
    if not isinstance(identities, dict):
        identities = {}

    matched_ref: str | None = None
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    if isinstance(omap, dict):
        for ref, mapped in omap.items():
            if not isinstance(mapped, dict):
                continue
            if str(mapped.get("hedge_action") or "") != "re_hedge_50":
                continue
            oid = str(mapped.get("order_id") or "").strip()
            link = str(mapped.get("order_link_id") or "").strip()
            if filled_oid and oid == filled_oid:
                matched_ref = str(ref)
                break
            if filled_link and link == filled_link:
                matched_ref = str(ref)
                break

    if matched_ref and not filled_link and isinstance(omap, dict):
        mapped = omap.get(matched_ref) or {}
        if isinstance(mapped, dict):
            filled_link = str(mapped.get("order_link_id") or "").strip()

    row: dict[str, Any] | None = None
    if matched_ref and isinstance(identities.get(matched_ref), dict):
        row = identities[matched_ref]
    elif filled_link:
        link_matches = [
            ident_row
            for ident_row in identities.values()
            if isinstance(ident_row, dict)
            and str(ident_row.get("hedge_action") or "") == "re_hedge_50"
            and str(ident_row.get("order_link_id") or "").strip() == filled_link
        ]
        if len(link_matches) == 1:
            row = link_matches[0]
    if not isinstance(row, dict):
        return None
    if str(row.get("hedge_action") or "") != "re_hedge_50":
        return None
    ident_tg = row.get("trade_generation")
    if ident_tg is not None and sess_tg is not None:
        try:
            if int(ident_tg) != int(sess_tg):
                return None
        except (TypeError, ValueError):
            return None
    if filled_link:
        ident_link = str(row.get("order_link_id") or "").strip()
        if ident_link and ident_link != filled_link:
            return None
    if row.get("order_link_generation") is None:
        return None
    try:
        int(row["order_link_generation"])
    except (TypeError, ValueError):
        return None
    return row


def _submit_cycle_index_for_filled_rehedge(
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> int | None:
    row = _filled_rehedge_logical_identity_row(session_doc, lifecycle)
    entry_gen = _entry_order_link_generation(session_doc)
    if not row or entry_gen is None:
        return None
    try:
        link_gen = int(row["order_link_generation"])
    except (TypeError, ValueError):
        return None
    cycle = link_gen - int(entry_gen)
    if cycle < 0:
        return None
    return cycle


def detect_over_hedge(
    *,
    symbol: str,
    long_qty: Decimal,
    short_qty: Decimal,
    lifecycle: dict[str, Any],
    primary_side: str | None = None,
    session_doc: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    _ = lifecycle
    if primary_side is None:
        merged: dict[str, Any] = dict(session_doc or {})
        if isinstance(preview, dict):
            merged.update(preview)
        side = primary_side_from_preview(merged)
    else:
        side = str(primary_side).strip().lower()
    step = qty_step(symbol.upper())
    eps = step or Decimal("1")
    if side == "short":
        if short_qty <= 0:
            return None
        target = initial_hedge_qty(short_qty, step=step)
        if long_qty > target + eps:
            return {
                "code": "OVER_HEDGE",
                "message": "long exceeds 50% short target — block further opens",
                "primary_side": "short",
                "long_qty": format(long_qty, "f"),
                "target_long": format(target, "f"),
            }
        return None
    if long_qty <= 0:
        return None
    target = initial_hedge_qty(long_qty, step=step)
    if short_qty > target + eps:
        return {
            "code": "OVER_HEDGE",
            "message": "short exceeds 50% long target — block further opens",
            "primary_side": "long",
            "short_qty": format(short_qty, "f"),
            "target_short": format(target, "f"),
        }
    return None


def hedge_leg_at_or_above_target(
    *,
    symbol: str,
    long_qty: Decimal,
    short_qty: Decimal,
    primary_side: str,
) -> bool:
    step = qty_step(symbol.upper())
    side = str(primary_side or "long").strip().lower()
    if side == "short":
        if short_qty <= 0:
            return False
        target = initial_hedge_qty(short_qty, step=step)
        return long_qty >= target
    if long_qty <= 0:
        return False
    target = initial_hedge_qty(long_qty, step=step)
    return short_qty >= target


def plan_close_rest_cancel_for_rehedge_fill(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    long_qty: Decimal,
    short_qty: Decimal,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scenario B — exchange-confirmed re-hedge fill restored target hedge; cancel close-rest."""
    from hlm.core.state_machine.snapshot_derive import rehedge_exchange_fill_confirmed

    if str(lifecycle.get("close_rest_state") or "") != CLOSE_REST_ACTIVE:
        return {"ok": True, "pending_cancels": [], "pending_count": 0}
    if not rehedge_exchange_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle):
        return {"ok": True, "pending_cancels": [], "pending_count": 0}
    from .hlm_coordinator_action_evidence_v1 import coordinator_exposure_qtys

    exp_long, exp_short = coordinator_exposure_qtys(
        session_doc, accounting_long=long_qty, accounting_short=short_qty
    )
    step = qty_step(str(session_doc.get("symbol") or "DOGEUSDT"))
    merged = {**(session_doc or {}), **(preview or {})}
    short_primary = is_short_primary_doc(merged)
    primary = "short" if short_primary else "long"
    if not hedge_leg_at_or_above_target(
        symbol=str(session_doc.get("symbol") or "DOGEUSDT").upper(),
        long_qty=exp_long,
        short_qty=exp_short,
        primary_side=primary,
    ):
        return {"ok": True, "pending_cancels": [], "pending_count": 0}
    ref = CLOSE_REST_AUTO_LINE_REF
    mapped = dict((session_doc.get("order_map") or {}).get(ref) or {})
    oid = str(mapped.get("order_id") or lifecycle.get("close_rest_order_id") or "")
    if not oid:
        return {"ok": True, "pending_cancels": [], "pending_count": 0}
    return {
        "ok": True,
        "pending_cancels": [
            {
                "live_line_ref": ref,
                "hedge_action": "hedge_close_rest",
                "order_id": oid,
                "order_link_id": mapped.get("order_link_id"),
            }
        ],
        "pending_count": 1,
        "reason": "rehedge_fill_obsoletes_close_rest",
    }


def execute_close_rest_cancel_for_rehedge(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    executor: Any | None,
    cancel_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    plan: dict[str, Any],
) -> dict[str, Any]:
    if not plan.get("pending_count") or cancel_fn is None:
        return {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    writes = 0
    results: list[dict[str, Any]] = []
    for row in plan.get("pending_cancels") or []:
        out = cancel_fn(row)
        writes += int(out.get("actual_exchange_writes") or 0)
        results.append(out)
    lifecycle = merge_lifecycle(session_doc)
    if all(r.get("ok") and r.get("terminal_confirmed") for r in results):
        lifecycle["close_rest_state"] = CLOSE_REST_CANCELLED
        lifecycle["close_rest_done"] = True
        lifecycle["close_rest_superseded_by_rehedge"] = True
    elif results:
        lifecycle["close_rest_cancel_pending"] = True
    persist_lifecycle(session_doc, lifecycle)
    return {"ok": True, "actual_exchange_writes": writes, "cancel_results": results}


def process_rehedge_coordination_tick_v1(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting: Any | None,
    executor: Any | None,
    open_orders: list[dict[str, Any]] | None,
    submit_qty_amend_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    cancel_close_rest_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0}
    if not rehedge_execution_enabled() or not hedge_execution_writes_allowed():
        out["skipped"] = True
        return out

    lifecycle = merge_lifecycle(session_doc)
    acct_long = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    acct_short = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    from .hlm_coordinator_action_evidence_v1 import coordinator_exposure_qtys

    long_qty, short_qty = coordinator_exposure_qtys(
        session_doc, accounting_long=acct_long, accounting_short=acct_short
    )

    over = detect_over_hedge(
        symbol=symbol,
        long_qty=long_qty,
        short_qty=short_qty,
        lifecycle=lifecycle,
        session_doc=session_doc,
        preview=preview,
    )
    if over:
        lifecycle["critical"] = over
        lifecycle["opening_writes_blocked"] = True
        lifecycle.setdefault("blockers", []).append("OVER_HEDGE")
        persist_lifecycle(session_doc, lifecycle)
        out["over_hedge"] = over
        return out

    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    primary_qty = short_qty if short_primary else long_qty

    if primary_qty <= 0:
        from .hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch, plan_open_hedge_cancels
        from .hlm_hedge_cancel_authorization_v1 import evaluate_opening_hedge_cancel_authorization

        setup_base = live_setup_id.replace("-live", "")
        cancel_plan = plan_open_hedge_cancels(
            session_doc=session_doc,
            open_orders=open_orders,
            setup_id=setup_base,
            preview=preview,
            open_orders_snapshot_ok=open_orders is not None,
        )
        from .hlm_hedge_cancel_authorization_v1 import position_authority_usable_for_cancel
        from .hlm_position_authority_integration_v1 import (
            accounting_hint_from_values,
            update_position_authority_from_reconcile,
        )

        position_authority = (
            session_doc.get("position_authority") if isinstance(session_doc.get("position_authority"), dict) else None
        )
        usable, _ = position_authority_usable_for_cancel(
            position_authority,
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            trade_generation=session_doc.get("trade_generation"),
        )
        if not usable and executor is not None:
            try:
                rec = executor.reconcile_positions(symbol=symbol.upper())
            except Exception:
                rec = None
            if isinstance(rec, dict) and rec.get("ok"):
                _norm, position_authority = update_position_authority_from_reconcile(
                    symbol=symbol.upper(),
                    live_setup_id=live_setup_id,
                    trade_generation=session_doc.get("trade_generation"),
                    reconcile=rec,
                    accounting=accounting_hint_from_values(long_qty=long_qty, short_qty=short_qty),
                )
                session_doc["position_authority"] = position_authority
        auth_eval = evaluate_opening_hedge_cancel_authorization(
            source_path="rehedge_coordination",
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            position_authority=position_authority,
            cancel_plan=cancel_plan,
            executor=executor,
        )
        out["hedge_cancel_authorization"] = auth_eval
        if not auth_eval.get("allowed"):
            out["long_flat_rehedge_cancel"] = {
                "ok": True,
                "skipped_writes": True,
                "blocked": True,
                "reason": auth_eval.get("blocked_reason"),
                **auth_eval,
            }
            return out
        cancel_out = execute_open_hedge_cancel_batch(
            symbol=symbol.upper(),
            setup_id=setup_base,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            preview=preview,
            open_orders=open_orders,
            executor=executor,
            allow_exchange_writes=hedge_execution_writes_allowed(),
            hedge_cancel_authorization=auth_eval.get("authorization"),
        )
        out["long_flat_rehedge_cancel"] = cancel_out
        out["actual_exchange_writes"] += int(cancel_out.get("actual_exchange_writes") or 0)
        return out

    cr_plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=session_doc,
        lifecycle=lifecycle,
        long_qty=long_qty,
        short_qty=short_qty,
        preview=preview,
    )
    if cr_plan.get("pending_count"):
        from .hlm_trade_coordinator_v1 import (
            ACTION_CLOSE_REST_CANCEL,
            finalize_pending_intent_from_submit_out,
            pending_intent_action_id,
            require_coordinator_write_authorization,
        )

        gate = require_coordinator_write_authorization(
            session_doc=session_doc,
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            action=ACTION_CLOSE_REST_CANCEL,
            accounting_long=long_qty,
            accounting_short=short_qty,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders is not None,
            preview=preview,
            source_path="rehedge_coord_close_rest_cancel",
        )
        if not gate.get("authorized"):
            out["close_rest_cancel"] = {
                "ok": True,
                "skipped_writes": True,
                "blocked": True,
                "reason": gate.get("reason"),
                "trade_coordinator_enforcement": gate,
            }
            return out
        cr_cancel = execute_close_rest_cancel_for_rehedge(
            symbol=symbol,
            session_doc=session_doc,
            executor=executor,
            cancel_fn=cancel_close_rest_fn,
            plan=cr_plan,
        )
        out["close_rest_cancel"] = cr_cancel
        out["actual_exchange_writes"] += int(cr_cancel.get("actual_exchange_writes") or 0)
        finalize_pending_intent_from_submit_out(
            session_doc=session_doc,
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            action=ACTION_CLOSE_REST_CANCEL,
            submit_out=cr_cancel if isinstance(cr_cancel, dict) else None,
            action_id=pending_intent_action_id(session_doc, ACTION_CLOSE_REST_CANCEL),
        )
        lifecycle = merge_lifecycle(session_doc)

    from .hlm_live_exit_order_coordination_v1 import close_rest_terminal_allows_rehedge_amend

    hedge_flat = long_qty <= 0 if short_primary else short_qty <= 0
    close_rest_filled = str(lifecycle.get("close_rest_state") or "") == CLOSE_REST_FILLED or (
        close_rest_terminal_allows_rehedge_amend(lifecycle)
        and hedge_flat
        and not lifecycle.get("close_rest_cancel_pending")
    )
    if close_rest_filled and str(lifecycle.get("rehedge_state") or "") == REHEDGE_ACTIVE:
        qty_out = process_rehedge_qty_amend_v1(
            symbol=symbol,
            session_doc=session_doc,
            preview=preview,
            accounting=accounting,
            executor=executor,
            submit_qty_amend_fn=submit_qty_amend_fn,
            open_orders=open_orders,
            force_after_close_rest=False,
        )
        out["rehedge_qty_amend"] = qty_out
        out["actual_exchange_writes"] += int(qty_out.get("actual_exchange_writes") or 0)

    from hlm.core.state_machine.snapshot_derive import rehedge_exchange_fill_confirmed

    primary = "short" if short_primary else "long"
    if (
        lifecycle.get("first_tp_done")
        and rehedge_exchange_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle)
        and hedge_leg_at_or_above_target(
            symbol=symbol.upper(),
            long_qty=long_qty,
            short_qty=short_qty,
            primary_side=primary,
        )
    ):
        lifecycle_changed = False
        submit_cycle = _submit_cycle_index_for_filled_rehedge(session_doc, lifecycle)
        if submit_cycle is not None:
            try:
                current_cycle = int(lifecycle.get("rehedge_cycle_gen") or 0)
            except (TypeError, ValueError):
                current_cycle = 0
            if current_cycle == submit_cycle:
                lifecycle["rehedge_cycle_gen"] = current_cycle + 1
                lifecycle_changed = True
        if str(lifecycle.get("rehedge_state") or "") == REHEDGE_ACTIVE:
            lifecycle["rehedge_state"] = REHEDGE_FILLED
            lifecycle_changed = True
        if lifecycle_changed:
            persist_lifecycle(session_doc, lifecycle)

    try:
        from .hlm_productive_component_obs_v1 import obs_rehedge_coordination

        obs_rehedge_coordination(
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            trade_generation=session_doc.get("trade_generation"),
            decision="coordination",
            reason=out.get("reason"),
            close_rest_cancel=out.get("close_rest_cancel") if isinstance(out.get("close_rest_cancel"), dict) else None,
            rehedge_qty_amend=out.get("rehedge_qty_amend") if isinstance(out.get("rehedge_qty_amend"), dict) else None,
            actual_exchange_writes=int(out.get("actual_exchange_writes") or 0),
        )
    except Exception:
        pass
    return out