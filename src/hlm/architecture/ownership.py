"""Authoritative field ownership registry (target enforcement model)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Mapping


@dataclass(frozen=True, slots=True)
class FieldOwnership:
    field: str
    owner_component: str
    writers_legacy_modules: tuple[str, ...]
    readers: tuple[str, ...]
    notes: str = ""


# Phase 1a documents **legacy** writers; migration phases must converge writers to owner.
FIELD_OWNERSHIP: Final[tuple[FieldOwnership, ...]] = (
    FieldOwnership(
        "trade_generation",
        "TradingStateMachine + Persistence",
        (
            "hlm_live_real_clean_start_v1",
            "hlm_historical_session_retirement_v1",
            "hlm_live_flat_position_reconcile_v1",
            "hlm_worker_engine_v1",
        ),
        ("all orchestration", "coordinator", "worker"),
        "Increment only via controlled lifecycle completion paths.",
    ),
    FieldOwnership(
        "hlm_main_state",
        "TradingStateMachine",
        ("hlm_central_state_snapshot_v1", "hlm_live_real_store_v1", "hlm_hedge_execution_v1"),
        ("coordinator", "api", "chart projection"),
        "Derived S0–S10; must not be set ad hoc in execution modules after migration.",
    ),
    FieldOwnership(
        "position_authority",
        "PositionAuthority",
        (
            "hlm_position_authority_integration_v1",
            "hlm_live_flat_position_reconcile_v1",
        ),
        ("coordinator", "state snapshot", "safety gates"),
        "Confirmed exchange exposure; preview/chart read-only.",
    ),
    FieldOwnership(
        "order_map",
        "OrderExecutionOwnership + TradingManager",
        (
            "hlm_live_preview_sync_v1",
            "hlm_hedge_execution_v1",
            "hlm_live_entry_terminal_reconcile_v1",
        ),
        ("coordinator", "execution", "chart"),
        "Violation: preview sync writes session order_map today.",
    ),
    FieldOwnership(
        "hedge_lifecycle_*",
        "TradingStateMachine substates",
        ("hlm_hedge_execution_v1", "hlm_live_preview_sync_v1", "hlm_live_rehedge_execution_v1"),
        ("coordinator", "sync", "panel"),
        "Parallel to merge_lifecycle substates.",
    ),
    FieldOwnership(
        "accounting (worker ledger)",
        "Accounting",
        ("hlm_worker_engine_v1", "hlm_worker_external_position_closure_v1"),
        ("coordinator", "reconciliation", "session projection"),
        "Authoritative fills/fees/PnL in worker ledger files.",
    ),
    FieldOwnership(
        "pending_intent",
        "TradeCoordinator",
        ("hlm_trade_coordinator_v1", "hlm_hedge_execution_v1"),
        ("execution", "session persistence"),
        "Write authorization reservation.",
    ),
    FieldOwnership(
        "real_session_active",
        "TradingStateMachine + Persistence",
        ("hlm_live_real_session_v1", "hlm_historical_session_retirement_v1"),
        ("api", "worker", "coordinator"),
        "",
    ),
)


def ownership_by_field() -> Mapping[str, FieldOwnership]:
    return {row.field: row for row in FIELD_OWNERSHIP}