"""HLM hedge horizontal line drag — conditional cancel/replace prepare (no amend_limit)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_cancel_replace_v1 import CrPhase
from .hlm_live_conditional_prepare_v1 import prepare_line_order
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_order_link_v1 import hedge_line_order_link_id
from .hlm_order_ownership_v1 import order_belongs_to_setup


def prepare_hedge_line_cancel_replace(
    *,
    preview: dict[str, Any],
    line: dict[str, Any],
    old_trigger: Decimal,
    new_trigger: Decimal,
    snap: LiveExchangeSnapshot,
    existing_order: dict[str, Any] | None = None,
    generation: int = 1,
) -> dict[str, Any]:
    assert_live_execution_locked()
    live_setup_id = str(preview.get("live_setup_id") or "")
    base_setup = live_setup_id.replace("-live", "")
    sym = str(preview.get("symbol") or "").upper()
    live_line_ref = str(line.get("live_line_ref") or "")

    order_link = hedge_line_order_link_id(live_setup_id, live_line_ref, generation=generation)
    if existing_order:
        link = str(existing_order.get("orderLinkId") or "")
        if link and not order_belongs_to_setup(link, base_setup):
            return {
                "ok": False,
                "prepare_only": True,
                "action": "hedge_line_cancel_replace",
                "status": "BLOCKED",
                "blocked_reason": "foreign_order_ownership",
                "phase": CrPhase.RESOLVE_ORDER_ID.value,
            }

    replacement = prepare_line_order(line=line, preview=preview, snap=snap)
    steps = [
        CrPhase.VALIDATE_TARGET.value,
        CrPhase.RESOLVE_ORDER_ID.value,
        CrPhase.CANCEL_TARGETED.value,
        CrPhase.AWAIT_TERMINAL.value,
        CrPhase.RECONCILE_FILLS.value,
        CrPhase.RE_EVAL_NEED.value,
        CrPhase.PREPARE_REPLACE.value,
    ]
    return {
        "ok": replacement.get("ok") is True,
        "prepare_only": True,
        "action": "hedge_line_cancel_replace",
        "pipeline": "conditional_cancel_replace",
        "not_mlb_amend_limit": True,
        "symbol": sym,
        "live_line_ref": live_line_ref,
        "live_setup_id": live_setup_id,
        "old_trigger_price": format(old_trigger, "f"),
        "new_trigger_price": format(new_trigger, "f"),
        "cancel_order_id": (existing_order or {}).get("orderId"),
        "cancel_order_link_id": (existing_order or {}).get("orderLinkId") or order_link,
        "replacement": replacement,
        "steps": steps,
        "exchange_writes": 0,
        "await_cancel_ack": True,
        "fill_race_reconcile": True,
    }