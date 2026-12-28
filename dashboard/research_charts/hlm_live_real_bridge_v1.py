"""HLM LIVE REAL bridge — canonical prepare paths, P6 writes still gated."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from .hlm_live_conditional_prepare_v1 import (
    prepare_line_order,
    prepare_main_long_open,
    prepare_main_short_open,
)
from .hlm_direction_config_v1 import primary_side_from_preview
from .hlm_live_exchange_snapshot_v1 import snapshot_from_dict
from .hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview, rebuild_order_preparation
from .hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden
from .hlm_live_mock_line_lifecycle_v1 import add_action_line
from .hlm_order_ownership_v1 import order_belongs_to_setup

CANONICAL_REF = {
    "order_manager": "fixed_cycle_hedge_bot.order_manager.BybitOrderManager",
    "exchange_adapter": "orders_hlm_dev@f911d2ce …/exchange_adapter.BybitLiveExchangeAdapter",
    "reconcile": "orders_hlm_dev …/reconcile.wait_for_order_rest",
    "trading_stop": "bybit_order_manager + hlm_exit_trading_stop_v1",
}


class HlmLiveRealBridge:
    """Maps preview/mock flows to canonical Bybit submit hooks (prepare-only in P6)."""

    def __init__(self, *, symbol: str, live_setup_id: str, preview: dict[str, Any]) -> None:
        self.symbol = symbol.upper()
        self.live_setup_id = live_setup_id
        self.base_setup_id = live_setup_id.replace("-live", "")
        self.preview = preview

    def _snap(self, body: dict[str, Any] | None = None):
        return exchange_snapshot_for_preview(self.preview, body)

    def plan_start(self, body: dict[str, Any] | None = None) -> dict[str, Any]:
        rebuild = rebuild_order_preparation(self.preview, body=body)
        if not rebuild.get("ok"):
            return {"ok": False, **rebuild, "actual_exchange_writes": 0}
        steps: list[dict[str, Any]] = []
        strat = self.preview.get("strategy") or {}
        q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
        primary_side = primary_side_from_preview(self.preview)
        prepare_primary_open = (
            prepare_main_short_open
            if primary_side == "short"
            else prepare_main_long_open
        )
        if q0 > 0:
            steps.append(
                {
                    "step": "main_short_open" if primary_side == "short" else "main_long_open",
                    "canonical": CANONICAL_REF["order_manager"],
                    "prepare": prepare_primary_open(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        live_line_ref="live-entry",
                        revision=int(self.preview.get("revision") or 0),
                        entry_type=str(strat.get("entry_type") or "Market"),
                        qty=q0,
                        limit_price=None,
                    ),
                }
            )
        for prep in self.preview.get("prepared_orders") or []:
            if prep.get("ok"):
                steps.append(
                    {
                        "step": "conditional_place",
                        "action": prep.get("action"),
                        "order_link_id": prep.get("order_link_id"),
                        "canonical": CANONICAL_REF["order_manager"],
                        "prepare": prep,
                    }
                )
        return {
            "ok": True,
            "plan_only": True,
            "reconcile_before_start": True,
            "steps": steps,
            "start_plan": self.preview.get("start_plan"),
            "canonical_refs": CANONICAL_REF,
            "actual_exchange_writes": 0,
        }

    def plan_line_add(self, *, hedge_action: str, trigger_price: str, trigger_direction: str, snap_body: dict) -> dict[str, Any]:
        snap = self._snap(snap_body)
        out = add_action_line(
            self.preview,
            hedge_action=hedge_action,
            trigger_price=trigger_price,
            trigger_direction=trigger_direction,
            mock_long_qty=snap.long_qty,
            mock_short_qty=snap.short_qty,
            mock_close_25_confirmed=bool(snap_body.get("mock_close_25_confirmed")),
        )
        prep = next(
            (p for p in self.preview.get("prepared_orders") or [] if p.get("live_line_ref") == out["line"]["live_line_ref"]),
            {},
        )
        return {**out, "submit_prepare": prep, "actual_exchange_writes": 0}

    def plan_line_delete(self, *, live_line_ref: str, snap_body: dict) -> dict[str, Any]:
        snap = self._snap(snap_body)
        return {
            "ok": True,
            "plan_only": True,
            "cancel_targeted": True,
            "live_line_ref": live_line_ref,
            "reconcile_after_cancel": True,
            "snapshot": snap.to_dict(),
            "actual_exchange_writes": 0,
        }

    def plan_line_drag(
        self,
        *,
        line: dict[str, Any],
        new_trigger: str,
        snap_body: dict,
        existing_order: dict | None,
    ) -> dict[str, Any]:
        snap = self._snap(snap_body)
        old = Decimal(str(line.get("trigger_price_exchange") or "0"))
        new_px = Decimal(str(new_trigger))
        plan = prepare_hedge_line_cancel_replace(
            preview=self.preview,
            line=line,
            old_trigger=old,
            new_trigger=new_px,
            snap=snap,
            existing_order=existing_order,
        )
        link = str((existing_order or {}).get("orderLinkId") or plan.get("cancel_order_link_id") or "")
        foreign = link and not order_belongs_to_setup(link, self.base_setup_id)
        return {
            "ok": not foreign,
            "blocked": foreign,
            "cancel_replace_plan": plan,
            "terminal_confirm_required": True,
            "actual_exchange_writes": 0,
        }

    def plan_exit_drag(self, *, leg: str, new_price: str, long_qty: Decimal, short_qty: Decimal) -> dict[str, Any]:
        ctx = CancelReplaceContext(
            leg=leg,  # type: ignore[arg-type]
            symbol=self.symbol,
            setup_id=self.base_setup_id,
            target_price=Decimal(str(new_price)),
            long_qty=long_qty,
            short_qty=short_qty,
            existing_order_id=None,
            order_link_id=None,
            order_status=None,
        )
        plan = run_cancel_replace_prepare(ctx)
        return {
            "ok": True,
            "plan_only": True,
            "cancel_replace": plan,
            "trading_stop_terminal_confirm": True,
            "actual_exchange_writes": 0,
        }

    @staticmethod
    def filter_submit_payload(prepare: dict[str, Any]) -> dict[str, Any]:
        assert_p6_exchange_writes_forbidden()
        body = dict(prepare.get("body") or {})
        return {
            "prepare_only": True,
            "order_link_id": prepare.get("order_link_id"),
            "body": body,
            "canonical_submit": CANONICAL_REF["order_manager"],
            "actual_exchange_writes": 0,
        }