"""P11E — Initial manual long TP vs dynamic BE exit phases (SIM + LIVE preview)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
from .hlm_setup_actions_v1 import HEDGE_OPEN_50, RE_HEDGE_50

_HEDGE_ARM_ACTIONS = frozenset({HEDGE_OPEN_50, "hedge_open_50", RE_HEDGE_50, "re_hedge_50"})


def _profile_from_strategy(strategy: dict[str, Any] | None):
    from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, profile_for_side
    from .hlm_direction_config_v1 import primary_side_from_preview

    side = primary_side_from_preview({"strategy": strategy or {}})
    return profile_for_side(side)


def _decimal_or_none(v: Any) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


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
    prof = _profile_from_strategy(strategy)
    key = prof.initial_tp_strategy_price_key
    init_state = None
    if state:
        init_state = (
            state.initial_long_tp_price
            if key == "initial_long_tp_price"
            else state.initial_short_tp_price
        )
    init = init_state or _decimal_or_none((strategy or {}).get(key))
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
        short_tp_price=state.short_tp_price,
        initial_short_tp_price=state.initial_short_tp_price,
        dynamic_exits_armed=True,
        setup_completed=state.setup_completed,
        deferred_disabled=state.deferred_disabled,
    )


def clear_initial_long_tp_exit_state(*, hedge_setup_id: str, symbol: str) -> bool:
    """Drop SIM exit persistence for initial-TP-only phase (line clear / full reset)."""
    from hlm.core.direction.profile import LONG_PRIMARY_PROFILE

    return clear_initial_tp_exit_state_for_profile(
        hedge_setup_id=hedge_setup_id, symbol=symbol, profile=LONG_PRIMARY_PROFILE
    )


def clear_initial_short_tp_exit_state(*, hedge_setup_id: str, symbol: str) -> bool:
    from hlm.core.direction.profile import SHORT_PRIMARY_PROFILE

    return clear_initial_tp_exit_state_for_profile(
        hedge_setup_id=hedge_setup_id, symbol=symbol, profile=SHORT_PRIMARY_PROFILE
    )


def clear_initial_tp_exit_state_for_profile(*, hedge_setup_id: str, symbol: str, profile) -> bool:
    from .hlm_exit_state_v1 import delete_exit_state, load_exit_state

    sym = symbol.upper()
    state = load_exit_state(hedge_setup_id, symbol=sym)
    if state is None:
        return False
    if state.dynamic_exits_armed or state.setup_completed:
        return False
    key = profile.initial_tp_strategy_price_key
    has_other_initial = False
    if key == "initial_long_tp_price":
        has_other_initial = state.initial_short_tp_price is not None
    else:
        has_other_initial = state.initial_long_tp_price is not None
    if has_other_initial:
        if key == "initial_long_tp_price":
            cleared = HlmExitLevelState(
                hedge_setup_id=state.hedge_setup_id,
                symbol=state.symbol,
                long_tp_price=None,
                short_sl_price=state.short_sl_price,
                applied_revision=state.applied_revision,
                selected_exit=state.selected_exit,
                initial_long_tp_price=None,
                short_tp_price=state.short_tp_price,
                initial_short_tp_price=state.initial_short_tp_price,
                dynamic_exits_armed=state.dynamic_exits_armed,
                setup_completed=state.setup_completed,
                deferred_disabled=state.deferred_disabled,
            )
        else:
            cleared = HlmExitLevelState(
                hedge_setup_id=state.hedge_setup_id,
                symbol=state.symbol,
                long_tp_price=state.long_tp_price,
                short_sl_price=state.short_sl_price,
                applied_revision=state.applied_revision,
                selected_exit=state.selected_exit,
                initial_long_tp_price=state.initial_long_tp_price,
                short_tp_price=None,
                initial_short_tp_price=None,
                dynamic_exits_armed=state.dynamic_exits_armed,
                setup_completed=state.setup_completed,
                deferred_disabled=state.deferred_disabled,
            )
        save_exit_state(cleared)
        return True
    return delete_exit_state(hedge_setup_id, symbol=sym)


def reset_exit_state_for_automatic_clean_start(
    *,
    hedge_setup_id: str,
    symbol: str,
    strategy: dict[str, Any] | None,
) -> bool:
    """Ensure persisted exit levels cannot arm dynamic BE from a prior trade generation.

    When a reset applies, persisted ``HlmExitLevelState`` fields are set to:

    - ``long_tp_price``: chart initial TP (realign path) or preserved initial/long TP (reset path)
    - ``short_sl_price``: ``None``
    - ``applied_revision``: ``None``
    - ``initial_long_tp_price``: chart initial TP (realign) or preserved (reset)
    - ``dynamic_exits_armed``: ``False``
    - ``setup_completed``: ``False``
    - ``deferred_disabled``: ``False`` (realign) or preserved from prior state (reset)

    ``realign_exit_state_for_automatic_clean_start`` runs when ``strategy.exit_phase == initial`` and
    ``initial_long_tp_price`` is positive (full state replace). Otherwise an armed/completed row is
  rewritten or ``delete_exit_state`` clears a stale idle row. Returns ``False`` when nothing required
    changing (missing state or already unarmed); that is not an error.
    """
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
        short_tp_price=state.initial_short_tp_price or state.short_tp_price,
        initial_short_tp_price=state.initial_short_tp_price or state.short_tp_price,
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
    prof = _profile_from_strategy(strat)
    key = prof.initial_tp_strategy_price_key
    init = _decimal_or_none(strat.get(key))
    if init is None or init <= 0:
        return False
    sym = symbol.upper()
    base_id = str(hedge_setup_id or "").replace("-live", "").strip()
    if not base_id:
        return False
    long_tp = init if key == "initial_long_tp_price" else None
    short_tp = init if key == "initial_short_tp_price" else None
    state = HlmExitLevelState(
        hedge_setup_id=base_id,
        symbol=sym,
        long_tp_price=long_tp,
        short_sl_price=None,
        applied_revision=None,
        initial_long_tp_price=long_tp,
        short_tp_price=short_tp,
        initial_short_tp_price=short_tp,
        dynamic_exits_armed=False,
        setup_completed=False,
        deferred_disabled=False,
    )
    save_exit_state(state)
    return True


def persist_initial_tp_for_profile(
    *,
    hedge_setup_id: str,
    symbol: str,
    price: Decimal,
    profile,
) -> HlmExitLevelState:
    sym = symbol.upper()
    key = profile.initial_tp_strategy_price_key
    state = load_exit_state(hedge_setup_id, symbol=sym)
    if state is not None and (state.dynamic_exits_armed or state.setup_completed):
        return state
    long_tp = price if key == "initial_long_tp_price" else (state.long_tp_price if state else None)
    short_tp = price if key == "initial_short_tp_price" else (state.short_tp_price if state else None)
    init_long = price if key == "initial_long_tp_price" else (state.initial_long_tp_price if state else None)
    init_short = price if key == "initial_short_tp_price" else (state.initial_short_tp_price if state else None)
    if state is None:
        state = HlmExitLevelState(
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            long_tp_price=long_tp,
            short_sl_price=None,
            applied_revision=None,
            initial_long_tp_price=init_long,
            short_tp_price=short_tp,
            initial_short_tp_price=init_short,
            dynamic_exits_armed=False,
            setup_completed=False,
            deferred_disabled=False,
        )
    else:
        state = HlmExitLevelState(
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            long_tp_price=long_tp,
            short_sl_price=state.short_sl_price,
            applied_revision=state.applied_revision,
            selected_exit=state.selected_exit,
            initial_long_tp_price=init_long,
            short_tp_price=short_tp,
            initial_short_tp_price=init_short,
            dynamic_exits_armed=state.dynamic_exits_armed,
            setup_completed=state.setup_completed,
            deferred_disabled=state.deferred_disabled,
        )
    return save_exit_state(state)


def persist_initial_long_tp(*, hedge_setup_id: str, symbol: str, price: Decimal) -> HlmExitLevelState:
    from hlm.core.direction.profile import LONG_PRIMARY_PROFILE

    return persist_initial_tp_for_profile(
        hedge_setup_id=hedge_setup_id, symbol=symbol, price=price, profile=LONG_PRIMARY_PROFILE
    )


def persist_initial_short_tp(*, hedge_setup_id: str, symbol: str, price: Decimal) -> HlmExitLevelState:
    from hlm.core.direction.profile import SHORT_PRIMARY_PROFILE

    return persist_initial_tp_for_profile(
        hedge_setup_id=hedge_setup_id, symbol=symbol, price=price, profile=SHORT_PRIMARY_PROFILE
    )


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
        short_tp_price=state.short_tp_price,
        initial_short_tp_price=state.initial_short_tp_price,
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
    if state and not dynamic_armed and overrides.get("long_tp") is None and state.long_tp_price is not None:
        overrides.setdefault("long_tp", format(state.long_tp_price, "f"))
    if initial_phase_active(state, strategy=strategy, dynamic_armed=dynamic_armed):
        profile = _profile_from_strategy(strategy)
        leg_key = profile.initial_tp_exit_leg_key
        strat_key = profile.initial_tp_strategy_price_key
        exit_price_key = "long_tp_price" if leg_key == "long_tp" else "short_tp_price"
        if state:
            init = state.initial_short_tp_price if profile.is_short_primary() else state.initial_long_tp_price
        else:
            init = _decimal_or_none((strategy or {}).get(strat_key))
        tp = overrides.get(leg_key) or (format(init, "f") if init else None)
        payload: dict[str, Any] = {"exit_phase": "initial", "long_tp_price": None, "short_sl_price": None}
        payload[exit_price_key] = tp
        return payload
    if dynamic_armed:
        long_tp = overrides.get("long_tp")
        short_sl = overrides.get("short_sl")
    else:
        long_tp = overrides.get("long_tp") or (format(state.long_tp_price, "f") if state and state.long_tp_price else None)
        short_sl = overrides.get("short_sl") or (format(state.short_sl_price, "f") if state and state.short_sl_price else None)
    return {"exit_phase": "dynamic", "long_tp_price": long_tp, "short_sl_price": short_sl}


def worker_fills_arm_dynamic(fills: list[Any]) -> bool:
    for fill in fills or []:
        action = getattr(fill, "action", None) or (fill.get("action") if isinstance(fill, dict) else None)
        if str(action) in _HEDGE_ARM_ACTIONS:
            return True
    return False