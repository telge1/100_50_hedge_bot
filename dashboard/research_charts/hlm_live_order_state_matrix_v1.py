"""Order line placement states for LIVE start planning (descriptive matrix)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import HEDGE_ACTIONS
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from .hlm_live_qty_state_v1 import resolve_action_qty
from .hlm_live_v1_policy_v1 import v1_user_policy_enabled

CONFIGURED = "CONFIGURED"
ELIGIBLE = "ELIGIBLE"
BLOCKED = "BLOCKED"
DEFERRED = "DEFERRED"
PREPARED = "PREPARED"

OPEN_STRATEGY_BLOCKERS = frozenset({"F0F", "F0G", "KI-003", "MASTER_PLAN_PARTIAL_TP_SL"})


def classify_line_state(
    *,
    line: dict[str, Any],
    preview: dict[str, Any],
    snap: LiveExchangeSnapshot,
    prepare_result: dict[str, Any],
) -> dict[str, Any]:
    action = str(line.get("hedge_action") or "")
    blockers = list(preview.get("safety_blockers") or [])
    if action not in HEDGE_ACTIONS:
        return {"state": BLOCKED, "reasons": ["unknown_action"]}

    action_blockers = [b for b in blockers if b.startswith("F0") or b.startswith("KI") or b.startswith("MASTER")]
    if action == "hedge_close_rest" and not v1_user_policy_enabled():
        return {"state": BLOCKED, "reasons": ["KI-003"], "safety_blockers": ["KI-003"]}
    if action == "hedge_close_rest" and "KI-003" in str(prepare_result.get("error") or ""):
        return {"state": BLOCKED, "reasons": ["KI-003"], "safety_blockers": ["KI-003"]}

    if "F0F_REPEAT_PAIR_REQUIRED" in blockers:
        action_blockers = list(set(action_blockers + ["F0F_REPEAT_PAIR_REQUIRED"]))

    qty = resolve_action_qty(
        hedge_action=action,
        trigger_direction=str(line.get("trigger_direction") or "down"),
        snap=snap,
    )

    if prepare_result.get("ok"):
        state = PREPARED
    elif qty.ok and action == "main_long_open" and snap.long_qty <= 0:
        state = ELIGIBLE
    elif qty.ok and action == "hedge_open_50" and snap.long_qty > 0 and snap.short_qty <= 0:
        state = DEFERRED
    elif qty.ok and action not in ("main_long_open",):
        state = DEFERRED
    else:
        state = BLOCKED

    if preview.get("execution_locked") is True and state == ELIGIBLE:
        state = DEFERRED

    reasons: list[str] = []
    if not prepare_result.get("ok"):
        err = prepare_result.get("error")
        if err:
            reasons.append(str(err))
    if not qty.ok and qty.error:
        reasons.append(qty.error)

    exchange_placeable = prepare_result.get("exchange_placeable")
    placeability_error = prepare_result.get("placeability_error")
    if exchange_placeable is None:
        from .hlm_prepared_local_drawing_mutation_v1 import assess_exchange_trigger_placeability_for_line

        place = assess_exchange_trigger_placeability_for_line(line=line, preview=preview, snap=snap)
        exchange_placeable = bool(place.get("exchange_placeable"))
        placeability_error = place.get("placeability_error")
    if exchange_placeable is False and placeability_error:
        if placeability_error not in reasons:
            reasons.append(str(placeability_error))

    placeable_at_start = (state == PREPARED or state == ELIGIBLE) and bool(exchange_placeable)

    return {
        "state": state,
        "action": action,
        "live_line_ref": line.get("live_line_ref"),
        "placeable_at_start": placeable_at_start,
        "exchange_placeable": bool(exchange_placeable),
        "placeability_error": placeability_error,
        "reasons": reasons,
        "safety_blockers": action_blockers,
        "qty_resolution": qty.to_dict(),
    }


def build_start_plan(
    *,
    matrix_rows: list[dict[str, Any]],
    snap: LiveExchangeSnapshot,
) -> dict[str, Any]:
    """Which orders could fire at START — all DEFERRED/BLOCKED in P3."""
    eligible_at_start = [r for r in matrix_rows if r.get("state") in (ELIGIBLE, PREPARED)]
    return {
        "scenario": snap.variant,
        "long_qty": format(snap.long_qty, "f"),
        "short_qty": format(snap.short_qty, "f"),
        "eligible_count": len(eligible_at_start),
        "eligible_lines": [r.get("live_line_ref") for r in eligible_at_start],
        "start_armed": False,
        "note": "P3 prepare-only — no START placement",
    }