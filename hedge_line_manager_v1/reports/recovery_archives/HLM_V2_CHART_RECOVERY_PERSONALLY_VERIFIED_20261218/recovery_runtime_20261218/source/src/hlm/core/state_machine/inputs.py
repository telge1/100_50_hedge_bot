"""Typed inputs for central state derivation (V2 boundaries)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from hlm.core.models.session import TradingSessionView


@dataclass(frozen=True, slots=True)
class PositionAuthorityDerivationInput:
    bundle: dict[str, Any]
    freshness: str | None = None
    trade_generation: int | str | None = None


@dataclass(frozen=True, slots=True)
class ReconciliationDerivationInput:
    rest_complete: bool = True
    blockers: tuple[str, ...] = ()
    trade_generation: int | str | None = None


@dataclass(frozen=True, slots=True)
class AccountingDerivationInput:
    snapshot: dict[str, Any] | None = None
    recovery_ok: bool = True
    recovery_blockers: tuple[str, ...] = ()
    ledger_revision: str | None = None


@dataclass(frozen=True, slots=True)
class StateDerivationRequest:
    """Isolated session view + optional V2 evidence overlays."""

    session: TradingSessionView
    open_orders: list[dict[str, Any]] | None = None
    position_authority: PositionAuthorityDerivationInput | None = None
    reconciliation: ReconciliationDerivationInput | None = None
    accounting: AccountingDerivationInput | None = None
    state_revision: int | None = None
    correlation_id: str | None = None