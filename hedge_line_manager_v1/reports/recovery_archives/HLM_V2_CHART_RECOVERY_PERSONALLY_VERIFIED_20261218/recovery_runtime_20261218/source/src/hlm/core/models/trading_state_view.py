"""Read-only central state fields for trading decisions (no reconciliation import)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CentralTradingStateView:
    """Revision-bound state evidence consumed by the trading manager."""

    symbol: str
    live_setup_id: str
    trade_generation: int | str
    primary_side: str
    main_state: str
    state_revision: int
    correlation_id: str
    lifecycle_confirmation_eligible: bool
    evidence_blockers: tuple[str, ...] = ()
    scope_alignment_blockers: tuple[str, ...] = ()

    @property
    def decision_evidence_ready(self) -> bool:
        return (
            self.lifecycle_confirmation_eligible
            and not self.evidence_blockers
            and not self.scope_alignment_blockers
        )