"""Typed trading action intents (decision-only; no execution)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from hlm.core.direction.profile import DirectionProfile
from hlm.core.models.session import TradingSessionView
from hlm.core.models.trading_state_view import CentralTradingStateView


@dataclass(frozen=True, slots=True)
class TradingActionIntent:
    """Coordinator-originated intent; not exchange authorization."""

    action: str
    action_id: str
    reason: str
    strategy_family: str | None
    operation_key: str
    is_primary: bool = False


@dataclass(frozen=True, slots=True)
class TradingDecisionRequest:
    state_view: CentralTradingStateView
    session: TradingSessionView
    direction_profile: DirectionProfile
    preview: Mapping[str, Any] | None = None
    open_orders: list[dict[str, Any]] | None = None
    open_orders_book_ok: bool = True
    prior_operation_keys: frozenset[str] = frozenset()
    correlation_id: str | None = None
    source_path: str = "central_trading_manager_v1"


@dataclass(frozen=True, slots=True)
class TradingDecisionOutcome:
    primary_action: str
    primary_reason: str
    intents: tuple[TradingActionIntent, ...]
    newly_emitted_operation_keys: tuple[str, ...]
    blocked_actions: tuple[dict[str, Any], ...]
    lifecycle_confirmation_eligible: bool
    execution_authorization_eligible: bool
    decision_revision: int
    correlation_id: str
    coordinator_main_state: str
    unresolved_notes: tuple[str, ...] = ()