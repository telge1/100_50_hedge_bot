"""P11E — Initial manual long TP vs dynamic BE exit phases (SIM + LIVE preview)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
from .hlm_setup_actions_v1 import HEDGE_OPEN_50, RE_HEDGE_50

_HEDGE_ARM_ACTIONS = frozenset({HEDGE_OPEN_50, "hedge_open_50", RE_HEDGE_50, "re_hedge_50"})


def _decimal_or_none(v: Any) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def strategy_explicitly_no_operator_initial_tp(strategy: dict[str, Any] | None) -> bool:
    """REAL preview for this trade generation: dynamic phase and no operator initial LONG TP."""
    strat = dict(strategy or {})
    if _decimal_or_none(strat.get("initial_long_tp_price")) is not None:
        return False
    phase = str(strat.get("exit_phase") or "").strip().lower()
    if phase == "initial":
        return False
    if phase != "dynamic":
        return False
    if "initial_long_tp_price" not in strat:
        return False
    return strat.get("initial_long_tp_price") in (None, "")


def initial_phase_active(
    state: HlmExitLevelState | None,
    *,
    strategy: dict[str, Any] | None = None,
    dynamic_armed: bool = False,
) -> bool:
    if dynamic_armed:
        return False
    if state and state.setup_completed:
        return False
    if state and state.dynamic_exits_armed:
        return False
    if strategy_explicitly_no_operator_initial_tp(strategy):
        return False
    strat_init = _decimal_or_none((strategy or {}).get("initial_long_tp_price"))
    init = strat_init if strat_init is not None else (state.initial_long_tp_price if state else None)
    return init is not None and init > 0


def arm_dynamic_exits(state: HlmExitLevelState) -> HlmExitLevelState:
    return HlmExitLevelState(
        hedge_setup_id=state.hedge_setup_id,
        symbol=state.symbol,
        long_tp_price=state.long_tp_price,
        short_sl_price=state.short_sl_price,
        applied_revision=state.applied_revision,
        selected_exit=state.selected_exit,
        initial_long_tp_price=state.initial_long_tp_price,
        dynamic_exits_armed=True,
        setup_completed=state.setup_completed,
        deferred_disabled=state.deferred_disabled,
    )


def clear_initial_long_tp_exit_state(*, hedge_setup_id: str, symbol: str) -> bool:
    """Drop SIM exit persistence for initial-TP-only phase (line clear / full reset)."""
    from .hlm_exit_state_v1 import delete_exit_state, load_exit_state

    sym = symbol.upper()
    state = load_exit_state(hedge_setup_id, symbol=sym)
    if state is None:
        return False
    if state.dynamic_exits_armed or state.setup_completed:
        return False
    return delete_exit_state(hedge_setup_id, symbol=sym)


def reset_exit_state_for_automatic_clean_start(
    *,
    hedge_setup_id: str,
    symbol: str,
    strategy: dict[str, Any] | None,
) -> bool:
    """Ensure persisted exit levels cannot arm dynamic BE from a prior trade generation."""
    if realign_exit_state_for_automatic_clean_start(
        hedge_setup_id=hedge_setup_id, symbol=symbol, strategy=strategy
    ):
        return True
    sym = symbol.upper()
    base_id = str(hedge_setup_id or "").replace("-live", "").strip()
    if not base_id:
        return False
    state = load_exit_state(base_id, symbol=sym)
    if state is None:
        return False
    if not state.dynamic_exits_armed and not state.setup_completed:
        return False
    reset = HlmExitLevelState(
        hedge_setup_id=base_id,
        symbol=sym,
        long_tp_price=state.initial_long_tp_price or state.long_tp_price,
        short_sl_price=None,
        applied_revision=None,
        initial_long_tp_price=state.initial_long_tp_price or state.long_tp_price,
        dynamic_exits_armed=False,
        setup_completed=False,
        deferred_disabled=state.deferred_disabled,
    )
    save_exit_state(reset)
    return True


def realign_exit_state_for_automatic_clean_start(
    *,
    hedge_setup_id: str,
    symbol: str,
    strategy: dict[str, Any] | None,
) -> bool:
    """Align persisted exit levels with chart initial TP when starting a new REAL trade."""
    strat = dict(strategy or {})
    if str(strat.get("exit_phase") or "") != "initial":
        return False
    init = _decimal_or_none(strat.get("initial_long_tp_price"))
    if init is None or init <= 0:
        return False
    sym = symbol.upper()
    base_id = str(hedge_setup_id or "").replace("-live", "").strip()
    if not base_id:
        return False
    state = HlmExitLevelState(
        hedge_setup_id=base_id,
        symbol=sym,
        long_tp_price=init,
        short_sl_price=None,
        applied_revision=None,
        initial_long_tp_price=init,
        dynamic_exits_armed=False,
        setup_completed=False,
        deferred_disabled=False,
    )
    save_exit_state(state)
    return True


def persist_initial_long_tp(*, hedge_setup_id: str, symbol: str, price: Decimal) -> HlmExitLevelState:
    sym = symbol.upper()
    state = load_exit_state(hedge_setup_id, symbol=sym)
    if state is not None and (state.dynamic_exits_armed or state.setup_completed):
        return state
    if state is None:
        state = HlmExitLevelState(
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            long_tp_price=price,
            short_sl_price=None,
            applied_revision=None,
            initial_long_tp_price=price,
            dynamic_exits_armed=False,
            setup_completed=False,
            deferred_disabled=False,
        )
    else:
        state = HlmExitLevelState(
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            long_tp_price=price,
            short_sl_price=state.short_sl_price,
            applied_revision=state.applied_revision,
            selected_exit=state.selected_exit,
            initial_long_tp_price=price,
            dynamic_exits_armed=state.dynamic_exits_armed,
            setup_completed=state.setup_completed,
            deferred_disabled=state.deferred_disabled,
        )
    return save_exit_state(state)


def mark_setup_completed(*, hedge_setup_id: str, symbol: str) -> HlmExitLevelState | None:
    state = load_exit_state(hedge_setup_id, symbol=symbol.upper())
    if not state:
        return None
    state = HlmExitLevelState(
        hedge_setup_id=state.hedge_setup_id,
        symbol=state.symbol,
        long_tp_price=state.long_tp_price,
        short_sl_price=None,
        applied_revision=state.applied_revision,
        selected_exit=state.selected_exit,
        initial_long_tp_price=state.initial_long_tp_price,
        dynamic_exits_armed=state.dynamic_exits_armed,
        setup_completed=True,
        deferred_disabled=True,
    )
    return save_exit_state(state)


def exit_levels_payload_for_sync(
    *,
    state: HlmExitLevelState | None,
    strategy: dict[str, Any] | None,
    manual_overrides: dict[str, str] | None = None,
    dynamic_armed: bool = False,
) -> dict[str, Any]:
    """Values passed into plan_dynamic_be_exit_sync exit_levels (long_tp_price target)."""
    overrides = dict(manual_overrides or {})
    stale_persisted_blocked = strategy_explicitly_no_operator_initial_tp(strategy)
    if (
        state
        and not dynamic_armed
        and not stale_persisted_blocked
        and overrides.get("long_tp") is None
        and state.long_tp_price is not None
    ):
        overrides.setdefault("long_tp", format(state.long_tp_price, "f"))
    if initial_phase_active(state, strategy=strategy, dynamic_armed=dynamic_armed):
        init = state.initial_long_tp_price if state else _decimal_or_none((strategy or {}).get("initial_long_tp_price"))
        tp = overrides.get("long_tp") or (format(init, "f") if init else None)
        return {"exit_phase": "initial", "long_tp_price": tp, "short_sl_price": None}
    if dynamic_armed:
        long_tp = overrides.get("long_tp")
        short_sl = overrides.get("short_sl")
    else:
        if stale_persisted_blocked:
            long_tp = overrides.get("long_tp")
        else:
            long_tp = overrides.get("long_tp") or (
                format(state.long_tp_price, "f") if state and state.long_tp_price else None
            )
        short_sl = overrides.get("short_sl") or (format(state.short_sl_price, "f") if state and state.short_sl_price else None)
    return {"exit_phase": "dynamic", "long_tp_price": long_tp, "short_sl_price": short_sl}


def worker_fills_arm_dynamic(fills: list[Any]) -> bool:
    for fill in fills or []:
        action = getattr(fill, "action", None) or (fill.get("action") if isinstance(fill, dict) else None)
        if str(action) in _HEDGE_ARM_ACTIONS:
            return True
    return False