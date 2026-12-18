"""Evidence binding and position authority snapshot models."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class EvidenceScope:
    """Bind observations to symbol, session, trade generation, and account scope."""

    symbol: str
    live_setup_id: str
    trade_generation: int | str | None
    account_scope: str = "default"

    def normalized_symbol(self) -> str:
        return self.symbol.strip().upper()

    def store_key(self) -> str:
        gen = self.trade_generation if self.trade_generation is not None else "0"
        base = f"{self.normalized_symbol()}:{self.live_setup_id}:{gen}"
        acct = self.account_scope or "default"
        if acct == "default":
            return base
        return f"{base}:{acct}"

    def assert_binding(self, *, symbol: str, trade_generation: int | str | None) -> None:
        if symbol.strip().upper() != self.normalized_symbol():
            raise ValueError("evidence_symbol_mismatch")
        bound_gen = self.trade_generation if self.trade_generation is not None else "0"
        incoming_gen = trade_generation if trade_generation is not None else "0"
        if str(incoming_gen) != str(bound_gen):
            raise ValueError("evidence_trade_generation_mismatch")


@dataclass(slots=True)
class PositionAuthoritySnapshot:
    """In-process confirmed observation view (not a competing ledger)."""

    scope: EvidenceScope
    bundle: dict[str, Any]

    def public_bundle(self) -> dict[str, Any]:
        return dict(self.bundle)


@dataclass(frozen=True, slots=True)
class RoleQuantities:
    primary_qty: Decimal | None
    hedge_qty: Decimal | None
    primary_state: str
    hedge_state: str