"""REAL dynamic exit sync — plan + submit trading stops (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_execution_v1 import HlmLiveRealExecutor
from .hlm_position_model_v1 import HlmPositionSnapshot
from .hlm_setup_ledger_v1 import HlmAccountingState


def sync_dynamic_exits_to_real_exchange(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState,
    position_snapshot: HlmPositionSnapshot | None,
    existing_legs: dict[str, Any] | None,
    live_setup_id: str,
    executor: HlmLiveRealExecutor | None = None,
    manual_drag_leg: str | None = None,
    manual_drag_price: Decimal | None = None,
) -> dict[str, Any]:
    """Mirror mock exit sync — submits Full TP/SL when REAL consent armed."""
    sync = plan_dynamic_be_exit_sync(
        symbol=symbol,
        setup_id=setup_id,
        accounting=accounting,
        position_snapshot=position_snapshot,
        calculated_at="real",
        exit_levels=None,
        existing_legs=existing_legs or {},
        manual_drag_leg=manual_drag_leg,
        manual_drag_price=manual_drag_price,
    )
    out: dict[str, Any] = {
        "ok": sync.get("status") in ("PREPARED", "PREPARED_DL006_FULL_CLOSE"),
        "sync_plan": sync,
        "legs": {},
        "actual_exchange_writes": 0,
        "prepare_only": not real_execution_armed(),
    }
    if not out["ok"]:
        out["reason"] = sync.get("reason") or sync.get("status")
        return out
    be = compute_combined_be(accounting, position_snapshot, calculated_at="real")
    ex = executor or HlmLiveRealExecutor()
    legs_plan = sync.get("legs") or {}
    if accounting.short_qty <= 0 and legs_plan.get("short_sl", {}).get("ok"):
        pass
    for leg, prep in legs_plan.items():
        if not isinstance(prep, dict) or not prep.get("ok"):
            continue
        out["legs"][leg] = {"prepare": prep}
        if real_execution_armed():
            sub = ex.submit_trading_stop_prep(prep, symbol=symbol, setup_id=setup_id)
            out["legs"][leg]["submit"] = sub
            out["actual_exchange_writes"] += int(sub.get("actual_exchange_writes") or 0)
            append_audit_event(
                symbol=symbol,
                live_setup_id=live_setup_id,
                event_type="trading_stop_sync",
                payload={
                    "setup_id": setup_id,
                    "leg": leg,
                    "combined_be": be.to_dict() if be else None,
                    "order_params": prep.get("body"),
                    "exchange_confirm": sub.get("confirm"),
                    "actual_exchange_writes": sub.get("actual_exchange_writes"),
                },
            )
    return out