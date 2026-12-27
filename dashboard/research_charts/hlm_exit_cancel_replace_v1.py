"""E3 — Cancel & Replace state machine (prepare + dry simulate, no amend)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden, gate_blocked_payload
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE

from .hlm_exit_trading_stop_v1 import (
    build_e1_full_long_tp_trading_stop,
    build_e2_full_short_sl_trading_stop,
    build_full_long_sl_trading_stop,
    build_full_primary_tp_trading_stop,
)
from .hlm_order_ownership_v1 import order_belongs_to_setup

LegKind = Literal["long_tp", "short_tp", "short_sl", "long_sl"]


class CrPhase(str, Enum):
    VALIDATE_TARGET = "1_validate_target"
    CHECK_POSITION = "2_check_position"
    RESOLVE_ORDER_ID = "3_resolve_order_id"
    CANCEL_TARGETED = "4_cancel_targeted"
    AWAIT_TERMINAL = "5_await_terminal_status"
    RECONCILE_FILLS = "6_reconcile_fills"
    RE_EVAL_NEED = "7_re_eval_replace_need"
    PREPARE_REPLACE = "8_prepare_replace"
    VERIFY_NEW_ID = "9_verify_new_id"
    PERSIST = "10_persist_state"


@dataclass
class CancelReplaceContext:
    leg: LegKind
    symbol: str
    setup_id: str
    target_price: Decimal
    long_qty: Decimal
    short_qty: Decimal
    existing_order_id: str | None
    order_link_id: str | None
    order_status: str | None
    ws_confirmed: bool = False
    cancel_ack_only: bool = False
    fill_during_cancel: bool = False
    foreign_order: bool = False
    phase: CrPhase = CrPhase.VALIDATE_TARGET
    blocked_reason: str | None = None
    steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "leg": self.leg,
            "symbol": self.symbol,
            "setup_id": self.setup_id,
            "target_price": format(self.target_price, "f"),
            "existing_order_id": self.existing_order_id,
            "order_link_id": self.order_link_id,
            "order_status": self.order_status,
            "ws_confirmed": self.ws_confirmed,
            "cancel_ack_only": self.cancel_ack_only,
            "fill_during_cancel": self.fill_during_cancel,
            "foreign_order": self.foreign_order,
            "phase": self.phase.value,
            "blocked_reason": self.blocked_reason,
            "steps": list(self.steps),
        }


def _finalize_cr(out: dict[str, Any], ctx: CancelReplaceContext) -> dict[str, Any]:
    out["context"] = ctx.to_dict()
    return out


def run_cancel_replace_prepare(ctx: CancelReplaceContext) -> dict[str, Any]:
    """Execute prepare-only pipeline; stops on ambiguity."""
    assert_exit_exchange_writes_forbidden()
    out: dict[str, Any] = {"action": "cancel_and_replace", "prepare_only": True}

    ctx.phase = CrPhase.VALIDATE_TARGET
    ctx.steps.append(ctx.phase.value)
    if ctx.target_price <= 0:
        ctx.blocked_reason = "invalid_target"
        out["status"] = "BLOCKED"
        return _finalize_cr(out, ctx)

    ctx.phase = CrPhase.CHECK_POSITION
    ctx.steps.append(ctx.phase.value)
    if ctx.leg in ("short_sl", "short_tp") and ctx.short_qty <= 0:
        ctx.blocked_reason = "short_size_zero"
        out["status"] = "BLOCKED"
        return _finalize_cr(out, ctx)
    if ctx.leg in ("long_sl", "long_tp") and ctx.long_qty <= 0:
        ctx.blocked_reason = "long_size_zero"
        out["status"] = "BLOCKED"
        return _finalize_cr(out, ctx)

    ctx.phase = CrPhase.RESOLVE_ORDER_ID
    ctx.steps.append(ctx.phase.value)
    if ctx.order_link_id and not order_belongs_to_setup(ctx.order_link_id, ctx.setup_id):
        ctx.foreign_order = True
        ctx.blocked_reason = "foreign_order_ownership"
        out["status"] = "BLOCKED"
        return _finalize_cr(out, ctx)

    ctx.phase = CrPhase.CANCEL_TARGETED
    ctx.steps.append(ctx.phase.value)
    cancel_plan = {
        "endpoint": "POST /v5/order/cancel",
        "orderId": ctx.existing_order_id,
        "note": "setup-scoped cancel only; not cancel-all",
        "alternative_sl_clear": "POST /v5/position/trading-stop stopLoss='' for idx2 only if canonical SL detach",
    }
    out["cancel_plan"] = gate_blocked_payload("cancel", body={"orderId": ctx.existing_order_id or ""})

    ctx.phase = CrPhase.AWAIT_TERMINAL
    ctx.steps.append(ctx.phase.value)
    if ctx.cancel_ack_only and not ctx.ws_confirmed:
        ctx.blocked_reason = "rest_ack_without_ws_terminal"
        out["status"] = "BLOCKED"
        out["safety"] = "REST ACK is not confirmed order removal"
        return _finalize_cr(out, ctx)

    ctx.phase = CrPhase.RECONCILE_FILLS
    ctx.steps.append(ctx.phase.value)
    if ctx.fill_during_cancel:
        out["fill_race"] = "requires_position_reconcile_before_replace"
        ctx.blocked_reason = "cancel_fill_race"
        out["status"] = "BLOCKED"
        return _finalize_cr(out, ctx)

    if ctx.order_status in (None, "", "UNKNOWN", "Created", "New"):
        if not ctx.ws_confirmed:
            ctx.blocked_reason = "ambiguous_order_status"
            out["status"] = "BLOCKED"
            return _finalize_cr(out, ctx)

    ctx.phase = CrPhase.RE_EVAL_NEED
    ctx.steps.append(ctx.phase.value)

    ctx.phase = CrPhase.PREPARE_REPLACE
    ctx.steps.append(ctx.phase.value)
    if ctx.leg == "long_tp":
        place = build_e1_full_long_tp_trading_stop(
            symbol=ctx.symbol, setup_id=ctx.setup_id, take_profit=ctx.target_price
        )
    elif ctx.leg == "short_tp":
        place = build_full_primary_tp_trading_stop(
            symbol=ctx.symbol,
            setup_id=ctx.setup_id,
            take_profit=ctx.target_price,
            profile=SHORT_PRIMARY_PROFILE,
        )
    elif ctx.leg == "long_sl":
        place = build_full_long_sl_trading_stop(
            symbol=ctx.symbol,
            setup_id=ctx.setup_id,
            long_qty=ctx.long_qty,
            stop_loss=ctx.target_price,
        )
    else:
        place = build_e2_full_short_sl_trading_stop(
            symbol=ctx.symbol,
            setup_id=ctx.setup_id,
            short_qty=ctx.short_qty,
            stop_loss=ctx.target_price,
        )
    out["replace_plan"] = place
    if not place.get("ok"):
        from .hlm_exit_decisions_v1 import plan_dl008_cancel_replace_recovery

        out["status"] = "BLOCKED"
        out["dl008"] = plan_dl008_cancel_replace_recovery(
            symbol=ctx.symbol,
            setup_id=ctx.setup_id,
            leg=ctx.leg,
            prior_protection={
                "confirmed_price": format(ctx.target_price, "f"),
                "order_id": ctx.existing_order_id,
            },
            cancel_succeeded=True,
            replace_rejected=True,
            replace_ok=False,
            exchange_status_unknown=False,
            long_qty=ctx.long_qty,
            short_qty=ctx.short_qty,
        )
        return _finalize_cr(out, ctx)

    ctx.phase = CrPhase.VERIFY_NEW_ID
    ctx.steps.append(ctx.phase.value)
    out["verification"] = {
        "requires": ["order.linear WS", "order/realtime REST"],
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }

    ctx.phase = CrPhase.PERSIST
    ctx.steps.append(ctx.phase.value)
    out["status"] = "PREPARED" if place.get("ok") else "BLOCKED"
    out["cancel_plan"] = cancel_plan
    return _finalize_cr(out, ctx)