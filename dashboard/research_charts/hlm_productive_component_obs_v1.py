"""Productive-path component logging via hlm.observability (fail-soft, no hot-path bootstrap)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

from hlm.observability import ComponentId, log_decision


def _jsonable(value: Any, *, depth: int = 4) -> Any:
    if depth <= 0:
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v, depth=depth - 1) for k, v in list(value.items())[:48]}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v, depth=depth - 1) for v in list(value)[:32]]
    return str(value)


def _emit(
    component: ComponentId,
    *,
    event_name: str,
    decision: str,
    message: str,
    rejection_reason: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    result: Mapping[str, Any] | None = None,
    duration_ms: float | None = None,
    level: str = "INFO",
) -> None:
    try:
        log_decision(
            component,
            event_name=event_name,
            message=message,
            decision=decision,
            rejection_reason=rejection_reason,
            inputs=_jsonable(dict(inputs or {})) if inputs else None,
            result=_jsonable(dict(result or {})) if result else None,
            duration_ms=duration_ms,
            level=level,
        )
    except Exception:
        pass


def obs_entry_submit_classified(
    *,
    symbol: str,
    live_setup_id: str,
    entry_submit_status: str | None,
    actual_exchange_writes: int,
    order_id: str | None = None,
    order_link_id: str | None = None,
    trade_generation: int | str | None = None,
    source_path: str,
    blocked: bool = False,
    reason: str | None = None,
    action_id: str | None = None,
) -> None:
    _emit(
        ComponentId.STRATEGY_ENTRY,
        event_name="entry_submit_classified",
        decision="blocked" if blocked else ("submitted" if actual_exchange_writes > 0 else "classified"),
        message="Primary entry submit outcome",
        rejection_reason=reason if blocked else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "source_path": source_path,
            "entry_submit_status": entry_submit_status,
            "action_id": action_id,
        },
        result={
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "order_id": order_id,
            "order_link_id": order_link_id,
        },
    )


def obs_initial_long_tp_sync(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    authorized: bool,
    reason: str | None,
    submitted: bool,
    actual_exchange_writes: int,
    skipped: bool | None = None,
    skip_reason: str | None = None,
    initial_long_tp_price: str | None = None,
    source_path: str = "worker_initial_long_tp",
) -> None:
    _emit(
        ComponentId.STRATEGY_ENTRY,
        event_name="initial_long_tp_sync",
        decision="synced" if submitted else ("authorized_skip" if authorized and skipped else ("authorized" if authorized else "blocked")),
        message="Initial long TP worker sync",
        rejection_reason=reason if not authorized else skip_reason,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "source_path": source_path,
            "initial_long_tp_price": initial_long_tp_price,
        },
        result={
            "submitted": bool(submitted),
            "skipped": skipped,
            "actual_exchange_writes": int(actual_exchange_writes or 0),
        },
    )


def obs_dynamic_be_exit_sync(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    authorized: bool,
    reason: str | None,
    actual_exchange_writes: int,
    blocked: bool | None = None,
    skipped: bool | None = None,
    skip_reason: str | None = None,
    combined_be: Mapping[str, Any] | None = None,
    source_path: str = "worker_dynamic_be",
    exit_legs_before: Mapping[str, Any] | None = None,
    exit_legs_after: Mapping[str, Any] | None = None,
) -> None:
    _emit(
        ComponentId.STRATEGY_BREAK_EVEN,
        event_name="dynamic_be_exit_sync",
        decision="blocked" if blocked else ("synced" if actual_exchange_writes > 0 else ("skipped" if skipped else ("authorized" if authorized else "denied"))),
        message="Dynamic break-even / exit leg sync",
        rejection_reason=reason,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "source_path": source_path,
        },
        result={
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "skipped": skipped,
            "skip_reason": skip_reason,
            "combined_be": dict(combined_be or {}),
            **({"exit_legs_before": dict(exit_legs_before),
                "exit_legs_after": dict(exit_legs_after or {})}
               if exit_legs_before is not None else {}),
        },
    )


def obs_hedge_open_decision(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    decision: str,
    reason: str | None,
    live_line_ref: str | None,
    qty: str | None = None,
    hedge_state_before: str | None = None,
    hedge_state_after: str | None = None,
    actual_exchange_writes: int = 0,
    order_id: str | None = None,
    coordinator_denied: bool = False,
    source_path: str = "p1hfg_hedge_open",
) -> None:
    if (
        hedge_state_before == hedge_state_after
        and not coordinator_denied
        and actual_exchange_writes <= 0
        and decision in ("skipped", "unchanged")
    ):
        return
    _emit(
        ComponentId.STRATEGY_HEDGE,
        event_name="hedge_open_decision",
        decision=decision,
        message="Hedge open 50% dispatch",
        rejection_reason=reason if decision in ("denied", "blocked", "skipped") else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "live_line_ref": live_line_ref,
            "source_path": source_path,
            "qty": qty,
        },
        result={
            "hedge_state_before": hedge_state_before,
            "hedge_state_after": hedge_state_after,
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "order_id": order_id,
            "coordinator_denied": coordinator_denied,
        },
    )


def obs_partial_tp_decision(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    decision: str,
    reason: str | None,
    live_line_ref: str | None,
    tp_qty: str | None,
    tp_state_before: str | None,
    tp_state_after: str | None,
    actual_exchange_writes: int = 0,
    order_id: str | None = None,
    source_path: str = "p1hfg_partial_tp_submit",
) -> None:
    _emit(
        ComponentId.STRATEGY_PARTIAL_TP,
        event_name="partial_tp_decision",
        decision=decision,
        message="First partial TP (hedge_close_25)",
        rejection_reason=reason if decision != "submitted" else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "live_line_ref": live_line_ref,
            "tp_qty": tp_qty,
            "source_path": source_path,
        },
        result={
            "tp_state_before": tp_state_before,
            "tp_state_after": tp_state_after,
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "order_id": order_id,
        },
    )


def obs_close_rest_decision(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    decision: str,
    reason: str | None,
    eligibility: Mapping[str, Any] | None = None,
    qty_plan: Mapping[str, Any] | None = None,
    qty: str | None = None,
    close_rest_state_before: str | None = None,
    close_rest_state_after: str | None = None,
    actual_exchange_writes: int = 0,
    order_id: str | None = None,
    source_path: str = "automatic_close_rest_submit",
) -> None:
    _emit(
        ComponentId.STRATEGY_CLOSE_REST,
        event_name="close_rest_decision",
        decision=decision,
        message="Automatic close rest",
        rejection_reason=reason if decision != "submitted" else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "source_path": source_path,
        },
        result={
            "eligibility": dict(eligibility or {}),
            "qty_plan": dict(qty_plan or {}),
            "qty": qty,
            "close_rest_state_before": close_rest_state_before,
            "close_rest_state_after": close_rest_state_after,
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "order_id": order_id,
        },
    )


def obs_rehedge_order_create(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    decision: str,
    reason: str | None,
    live_line_ref: str | None,
    qty_plan: Mapping[str, Any] | None,
    trigger: str | None,
    rehedge_state_before: str | None,
    rehedge_state_after: str | None,
    actual_exchange_writes: int = 0,
    order_id: str | None = None,
    source_path: str = "automatic_rehedge_submit",
) -> None:
    _emit(
        ComponentId.STRATEGY_REHEDGE,
        event_name="rehedge_order_create",
        decision=decision,
        message="Re-hedge initial order create",
        rejection_reason=reason if decision != "submitted" else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "live_line_ref": live_line_ref,
            "trigger": trigger,
            "source_path": source_path,
        },
        result={
            "qty_plan": dict(qty_plan or {}),
            "rehedge_state_before": rehedge_state_before,
            "rehedge_state_after": rehedge_state_after,
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "order_id": order_id,
        },
    )


def obs_rehedge_qty_amend(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    decision: str,
    reason: str | None,
    live_line_ref: str | None,
    qty_plan: Mapping[str, Any] | None,
    prior_qty: str | None,
    wanted_qty: str | None,
    actual_exchange_writes: int = 0,
    order_id: str | None = None,
    source_path: str = "rehedge_qty_amend",
) -> None:
    _emit(
        ComponentId.STRATEGY_REHEDGE,
        event_name="rehedge_qty_amend",
        decision=decision,
        message="Re-hedge quantity amend",
        rejection_reason=reason if decision != "amended" else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "live_line_ref": live_line_ref,
            "source_path": source_path,
        },
        result={
            "qty_plan": dict(qty_plan or {}),
            "prior_qty": prior_qty,
            "wanted_qty": wanted_qty,
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "order_id": order_id,
        },
    )


def obs_rehedge_coordination(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    decision: str,
    reason: str | None,
    close_rest_cancel: Mapping[str, Any] | None = None,
    rehedge_qty_amend: Mapping[str, Any] | None = None,
    actual_exchange_writes: int = 0,
    source_path: str = "rehedge_coordination_tick",
) -> None:
    if int(actual_exchange_writes or 0) <= 0 and not close_rest_cancel and not rehedge_qty_amend:
        return
    _emit(
        ComponentId.STRATEGY_REHEDGE,
        event_name="rehedge_coordination_decision",
        decision=decision,
        message="Re-hedge coordination tick",
        rejection_reason=reason,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "trade_generation": trade_generation,
            "source_path": source_path,
        },
        result={
            "actual_exchange_writes": int(actual_exchange_writes or 0),
            "close_rest_cancel": dict(close_rest_cancel or {}),
            "rehedge_qty_amend": dict(rehedge_qty_amend or {}),
        },
    )


def obs_coordinator_dynamic_be_evaluation(
    *,
    symbol: str,
    live_setup_id: str,
    allowed: bool,
    reason: str | None,
    trade_generation: int | str | None,
    main_state: str | None = None,
) -> None:
    _emit(
        ComponentId.TRADING_MANAGER,
        event_name="coordinator_dynamic_be_evaluation",
        decision="allowed" if allowed else "denied",
        message="Dynamic BE coordinator evaluation",
        rejection_reason=reason if not allowed else None,
        inputs={"symbol": symbol, "live_setup_id": live_setup_id, "trade_generation": trade_generation},
        result={"main_state": main_state},
    )