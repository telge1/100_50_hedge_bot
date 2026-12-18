"""Invoke modular strategy calculators for trading intents (qty only; triggers from preview)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Mapping

from hlm.core.direction.profile import DirectionProfile
from hlm.observability import ComponentId, log_decision
from hlm.strategy.break_even import break_even_input_from_accounting, compute_combined_break_even
from hlm.strategy.close_rest import CloseRestQtyInput, compute_close_rest_order_qty
from hlm.strategy.entry import EntryQtyResolveInput, resolve_main_open_qty
from hlm.strategy.hedge import emergency_hedge_gap_qty, initial_hedge_qty
from hlm.strategy.partial_tp import partial_close_primary_q0_qty
from hlm.strategy.rehedge import RequiredRehedgeQtyInput, compute_required_rehedge_qty

from hlm.core.trading_manager.intents import TradingActionIntent
from hlm.core.trading_manager.operation_keys import preview_line_for_coordinator_action

_QTY_STEP = Decimal("1")


def _strategy_component_for_action(action: str) -> ComponentId:
    if action in ("MAIN_LONG_OPEN", "MAIN_SHORT_OPEN", "ENTRY_LIMIT_AMEND"):
        return ComponentId.STRATEGY_ENTRY
    if action in ("HEDGE_OPEN_50", "RE_HEDGE_50", "DL007_SHORT_REMAINDER"):
        return ComponentId.STRATEGY_HEDGE
    if action == "HEDGE_CLOSE_25":
        return ComponentId.STRATEGY_PARTIAL_TP
    if action in ("HEDGE_CLOSE_REST", "CLOSE_REST_QTY_AMEND"):
        return ComponentId.STRATEGY_CLOSE_REST
    if action in ("REHEDGE_QTY_AMEND",):
        return ComponentId.STRATEGY_REHEDGE
    if action == "DYNAMIC_BE_EXIT_SYNC":
        return ComponentId.STRATEGY_BREAK_EVEN
    return ComponentId.TRADING_MANAGER


def _finish_boundary(
    action: str,
    session_doc: Mapping[str, Any],
    enrichment: CalculatorEnrichment,
) -> CalculatorEnrichment:
    log_decision(
        _strategy_component_for_action(action),
        event_name="strategy_calculator_boundary",
        message="modular calculator enrichment at trading pipeline boundary",
        decision="blocked" if enrichment.execution_blocked else "computed",
        rejection_reason=enrichment.block_reason,
        inputs={
            "action": action,
            "calculator_refs": list(enrichment.calculator_refs),
            "live_setup_id": session_doc.get("live_setup_id"),
            "trade_generation": session_doc.get("trade_generation"),
        },
        result={
            "qty": enrichment.qty,
            "execution_blocked": enrichment.execution_blocked,
            "order_link_id": enrichment.order_link_id,
        },
    )
    return enrichment


@dataclass(frozen=True, slots=True)
class CalculatorEnrichment:
    calculator_refs: tuple[str, ...]
    qty: str | None = None
    trigger_price: str | None = None
    limit_price: str | None = None
    order_link_id: str | None = None
    dynamic_be_price: str | None = None
    execution_blocked: bool = False
    block_reason: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _dec(raw: Any) -> Decimal:
    return Decimal(str(raw or "0"))


def _q0(session_doc: Mapping[str, Any], profile: DirectionProfile) -> Decimal:
    acct = session_doc.get("accounting") or {}
    if profile.is_short_primary():
        return _dec(acct.get("short_qty"))
    return _dec(acct.get("long_qty"))


def _trigger_from_preview(preview: Mapping[str, Any] | None, action: str) -> tuple[str | None, str | None]:
    line = preview_line_for_coordinator_action(preview, action)
    if line is None:
        return None, None
    tp = str(line.get("trigger_price_exchange") or "").strip() or None
    link = str(line.get("live_line_ref") or "").strip() or None
    return tp, link


def enrich_intent(
    intent: TradingActionIntent,
    *,
    profile: DirectionProfile,
    session_doc: Mapping[str, Any],
    preview: Mapping[str, Any] | None,
) -> CalculatorEnrichment:
    acct = dict(session_doc.get("accounting") or {})
    long_q = _dec(acct.get("long_qty"))
    short_q = _dec(acct.get("short_qty"))
    action = intent.action
    refs: list[str] = []
    tp, link = _trigger_from_preview(preview, action)

    if action in ("MAIN_LONG_OPEN", "MAIN_SHORT_OPEN"):
        refs.append("resolve_main_open_qty")
        strat = dict((preview or {}).get("strategy") or {})
        planned_raw = strat.get("planned_long_qty") or strat.get("planned_short_qty") or "0"
        out = resolve_main_open_qty(
            EntryQtyResolveInput(
                primary_side=profile.primary_position_side,
                planned_q0=_dec(planned_raw),
                long_qty=long_q,
                short_qty=short_q,
                variant=str(strat.get("variant") or "A"),
                qty_step=_QTY_STEP,
            )
        )
        qty = format(out.get("qty") or Decimal("0"), "f")
        return _finish_boundary(
            action, session_doc, CalculatorEnrichment(calculator_refs=tuple(refs), qty=qty, order_link_id=link)
        )

    if action == "HEDGE_OPEN_50":
        refs.append("initial_hedge_qty")
        q0 = _q0(session_doc, profile)
        qty = format(initial_hedge_qty(q0, step=_QTY_STEP), "f")
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            qty=qty,
            trigger_price=tp,
            order_link_id=link,
        ))

    if action == "HEDGE_CLOSE_25":
        refs.append("partial_close_primary_q0_qty")
        q0 = _dec(session_doc.get("original_main_position_qty") or _q0(session_doc, profile))
        qty = format(partial_close_primary_q0_qty(q0, step=_QTY_STEP), "f")
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            qty=qty,
            trigger_price=tp,
            order_link_id=link,
        ))

    if action == "RE_HEDGE_50":
        refs.append("initial_hedge_qty")
        q0 = _q0(session_doc, profile)
        qty = format(initial_hedge_qty(q0, step=_QTY_STEP), "f")
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            qty=qty,
            trigger_price=tp,
            order_link_id=link,
        ))

    if action == "HEDGE_CLOSE_REST":
        refs.append("compute_close_rest_order_qty")
        out = compute_close_rest_order_qty(
            CloseRestQtyInput(
                long_qty=long_q,
                short_qty=short_q,
                qty_step=_QTY_STEP,
                short_primary=profile.is_short_primary(),
            )
        )
        if not out.get("ok"):
            return _finish_boundary(action, session_doc, CalculatorEnrichment(
                calculator_refs=tuple(refs),
                execution_blocked=True,
                block_reason=str(out.get("error") or "close_rest_qty_ineligible"),
                details=dict(out),
            ))
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            qty=format(out["qty"], "f"),
            trigger_price=tp,
            order_link_id=link or "close_rest_auto_v1",
        ))

    if action == "CLOSE_REST_QTY_AMEND":
        refs.append("compute_close_rest_order_qty")
        amend_tp, amend_link = _trigger_from_preview(preview, action)
        out = compute_close_rest_order_qty(
            CloseRestQtyInput(
                long_qty=long_q,
                short_qty=short_q,
                qty_step=_QTY_STEP,
                short_primary=profile.is_short_primary(),
            )
        )
        if not out.get("ok"):
            return _finish_boundary(action, session_doc, CalculatorEnrichment(
                calculator_refs=tuple(refs),
                execution_blocked=True,
                block_reason=str(out.get("error") or "close_rest_amend_ineligible"),
            ))
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            qty=format(out["qty"], "f"),
            trigger_price=amend_tp,
            order_link_id=amend_link,
            details=dict(out),
        ))

    if action == "REHEDGE_QTY_AMEND":
        refs.append("compute_required_rehedge_qty")
        amend_tp, amend_link = _trigger_from_preview(preview, action)
        out = compute_required_rehedge_qty(
            RequiredRehedgeQtyInput(
                primary_side=profile.primary_position_side,
                long_qty=long_q,
                short_qty=short_q,
                qty_step=_QTY_STEP,
                pending_other_open=Decimal("0"),
            )
        )
        if not out.get("ok"):
            return _finish_boundary(action, session_doc, CalculatorEnrichment(
                calculator_refs=tuple(refs),
                execution_blocked=True,
                block_reason=str(out.get("error") or "rehedge_amend_ineligible"),
                details={k: str(v) for k, v in out.items() if k != "qty"},
            ))
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            qty=format(out["qty"], "f"),
            trigger_price=amend_tp,
            order_link_id=amend_link,
            details={k: str(v) for k, v in out.items() if k != "qty"},
        ))

    if action == "DL007_SHORT_REMAINDER":
        refs.append("emergency_hedge_gap_qty")
        gap = emergency_hedge_gap_qty(long_q, short_q, step=_QTY_STEP)
        if gap <= 0:
            return _finish_boundary(action, session_doc, CalculatorEnrichment(
                calculator_refs=tuple(refs),
                execution_blocked=True,
                block_reason="emergency_gap_zero",
            ))
        return _finish_boundary(
            action,
            session_doc,
            CalculatorEnrichment(calculator_refs=tuple(refs), qty=format(gap, "f"), details={"family": "G1"}),
        )

    if action == "ORDER_TRIGGER_AMEND":
        amend_tp, amend_link = _trigger_from_preview(preview, action)
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=("preview_trigger_only",),
            trigger_price=amend_tp,
            order_link_id=amend_link,
        ))

    if action == "ENTRY_LIMIT_AMEND":
        line = preview_line_for_coordinator_action(preview, action)
        px = None
        link = None
        if line is not None:
            px = str(line.get("limit_price_exchange") or line.get("trigger_price_exchange") or "").strip() or None
            link = str(line.get("live_line_ref") or "").strip() or None
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=("preview_limit_only",),
            limit_price=px,
            order_link_id=link,
        ))

    if action == "DYNAMIC_BE_EXIT_SYNC":
        refs.extend(["break_even_input_from_accounting", "compute_combined_break_even"])
        exit_levels = dict(session_doc.get("exit_levels") or {})
        long_tp = str(exit_levels.get("long_tp_price") or "").strip() or None
        short_sl = str(exit_levels.get("short_sl_price") or "").strip() or None
        if not long_tp or not short_sl:
            return _finish_boundary(action, session_doc, CalculatorEnrichment(
                calculator_refs=tuple(refs),
                execution_blocked=True,
                block_reason="dynamic_be_exit_levels_required_for_transport",
            ))

        class _Snap:
            accounting_status = str(acct.get("accounting_status") or "OK")
            long_qty = long_q
            long_avg = _dec(acct.get("long_avg")) if acct.get("long_avg") else None
            short_qty = short_q
            short_avg = _dec(acct.get("short_avg")) if acct.get("short_avg") else None
            realized_gross_pnl = _dec(acct.get("realized_gross_pnl"))
            fees_paid = _dec(acct.get("fees_paid"))
            funding_net = _dec(acct.get("funding_net"))
            ledger_revision = str(acct.get("ledger_revision") or "")

        be_in = break_even_input_from_accounting(_Snap())
        be = compute_combined_break_even(be_in, mark_price=None, calculated_at="1970-01-01T00:00:00Z")
        be_px = be.price
        return _finish_boundary(action, session_doc, CalculatorEnrichment(
            calculator_refs=tuple(refs),
            dynamic_be_price=format(be_px, "f") if be_px is not None else None,
            details={
                "fees_paid": str(acct.get("fees_paid") or ""),
                "be_status": be.calculation_status,
                "long_tp_price": long_tp,
                "short_sl_price": short_sl,
            },
        ))

    return _finish_boundary(
        action, session_doc, CalculatorEnrichment(calculator_refs=(), block_reason="no_calculator_mapping")
    )