"""REST completeness gate before recovered accounting is treated as current."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from hlm.accounting import AccountingState


@dataclass(frozen=True, slots=True)
class RecoveredPositionRestEvidence:
    """Minimal REST position evidence for recovery validation (fake transport in CI)."""

    trade_generation: int | str
    rest_complete: bool
    long_qty: str | None = None
    short_qty: str | None = None
    observation_correlation_id: str | None = None


def validate_recovered_accounting_against_rest(
    scope_trade_generation: int | str,
    state: AccountingState,
    evidence: RecoveredPositionRestEvidence | None,
) -> tuple[bool, tuple[str, ...]]:
    blockers: list[str] = []
    if evidence is None:
        blockers.append("rest_evidence_missing")
        return False, tuple(blockers)
    if not evidence.rest_complete:
        blockers.append("rest_evidence_incomplete")
    if str(evidence.trade_generation) != str(scope_trade_generation):
        blockers.append("stale_trade_generation_rest")
    if evidence.long_qty is not None:
        if Decimal(evidence.long_qty) != state.long_qty:
            blockers.append("rest_long_qty_mismatch")
    if evidence.short_qty is not None:
        if Decimal(evidence.short_qty) != state.short_qty:
            blockers.append("rest_short_qty_mismatch")
    return (not blockers, tuple(blockers))