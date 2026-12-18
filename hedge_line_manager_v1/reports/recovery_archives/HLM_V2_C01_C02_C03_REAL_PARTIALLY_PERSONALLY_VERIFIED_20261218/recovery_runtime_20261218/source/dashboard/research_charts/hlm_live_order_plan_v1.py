"""Non-executable order plan rows for LIVE preview (P1 matrix)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

OPEN_BLOCKERS = frozenset({"F0F", "F0G", "KI-003", "MASTER_PLAN_PARTIAL_TP_SL"})

_PLAN_TABLE: dict[str, dict[str, Any]] = {
    "hedge_open_50": {
        "exchange_order_kind": "conditional_sell_stop_market",
        "position_idx": 2,
        "qty_rule": "0.5 * Q0",
        "reduce_only": False,
        "placeable_at_start": "CONDITIONAL",
        "start_prerequisite": "confirmed_long_position_on_exchange",
        "endpoint_family": "POST /v5/order/create",
    },
    "hedge_close_25": {
        "exchange_order_kind": "partial_short_tp_or_sl",
        "position_idx": 2,
        "qty_rule": "0.25 * Q0",
        "reduce_only": True,
        "placeable_at_start": "NO",
        "start_prerequisite": "short_qty >= 0.25 * Q0",
        "endpoint_family": "POST /v5/position/trading-stop Partial",
        "safety_blockers": ["F0F"],
    },
    "hedge_close_rest": {
        "exchange_order_kind": "partial_short_sl_rest",
        "position_idx": 2,
        "qty_rule": "remaining_short",
        "reduce_only": True,
        "placeable_at_start": "BLOCKED",
        "start_prerequisite": "KI-003 decision",
        "endpoint_family": "POST /v5/position/trading-stop",
        "safety_blockers": ["KI-003"],
    },
    "re_hedge_50": {
        "exchange_order_kind": "conditional_sell_stop_market",
        "position_idx": 2,
        "qty_rule": "max(0, 0.5*Q0 - short_qty)",
        "reduce_only": False,
        "placeable_at_start": "NO",
        "start_prerequisite": "short_below_target_50pct",
        "endpoint_family": "POST /v5/order/create",
        "safety_blockers": ["F0F"],
    },
    "combined_tp": {
        "exchange_order_kind": "full_long_tp",
        "position_idx": 1,
        "qty_rule": "long_qty",
        "reduce_only": True,
        "placeable_at_start": "CONDITIONAL",
        "start_prerequisite": "long_position",
        "endpoint_family": "POST /v5/position/trading-stop Full",
    },
    "emergency_exit": {
        "exchange_order_kind": "emergency_gap_market",
        "position_idx": 2,
        "qty_rule": "long - short",
        "reduce_only": True,
        "placeable_at_start": "NO",
        "start_prerequisite": "emergency_armed",
        "endpoint_family": "POST /v5/order/create",
        "safety_blockers": ["G-phase"],
    },
}


def build_order_plan_rows(
    *,
    action_lines: list[dict[str, Any]],
    planned_long_qty: Decimal,
) -> list[dict[str, Any]]:
    q0 = format(planned_long_qty, "f")
    out: list[dict[str, Any]] = []
    for line in action_lines:
        action = str(line.get("hedge_action") or "")
        spec = _PLAN_TABLE.get(action)
        if not spec:
            continue
        row = {
            "live_line_ref": line.get("live_line_ref"),
            "sim_drawing_id": line.get("sim_drawing_id"),
            "action": action,
            "trigger_price_exchange": line.get("trigger_price_exchange"),
            "trigger_direction": line.get("trigger_direction"),
            "exchange_order_kind": spec["exchange_order_kind"],
            "position_idx": spec["position_idx"],
            "qty_rule": spec["qty_rule"].replace("Q0", q0),
            "reduce_only": spec["reduce_only"],
            "placeable_at_start": spec["placeable_at_start"],
            "start_prerequisite": spec["start_prerequisite"],
            "endpoint_family": spec["endpoint_family"],
            "executable_in_p2": False,
            "safety_blockers": list(spec.get("safety_blockers") or []),
        }
        out.append(row)
    return out