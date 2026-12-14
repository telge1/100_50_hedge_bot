"""Correlation keys for central reconciliation evidence (no ledger storage)."""

from __future__ import annotations

from dataclasses import dataclass

from hlm.core.direction.profile import DirectionProfile


@dataclass(frozen=True, slots=True)
class ReconciliationScope:
    symbol: str
    live_setup_id: str
    trade_generation: int | str | None
    account_scope: str = "default"

    def normalized_symbol(self) -> str:
        return self.symbol.strip().upper()


@dataclass(frozen=True, slots=True)
class OrderCorrelationKey:
    order_id: str | None = None
    order_link_id: str | None = None
    position_idx: int | None = None

    def has_ref(self) -> bool:
        return bool(str(self.order_id or "").strip() or str(self.order_link_id or "").strip())

    def matches_order(self, *, order_id: str, order_link_id: str, position_idx: int) -> bool:
        oid = str(order_id or "").strip()
        link = str(order_link_id or "").strip()
        if self.order_id and oid and self.order_id == oid:
            return self.position_idx is None or self.position_idx == position_idx
        if self.order_link_id and link and self.order_link_id == link:
            return self.position_idx is None or self.position_idx == position_idx
        return False


@dataclass(frozen=True, slots=True)
class ExecutionCorrelationKey:
    exec_id: str
    order_id: str | None = None
    order_link_id: str | None = None
    position_idx: int | None = None

    def normalized_exec_id(self) -> str:
        return str(self.exec_id or "").strip()


@dataclass(frozen=True, slots=True)
class LegRoleBinding:
    """Physical leg + optional primary/hedge role via DirectionProfile."""

    position_idx: int
    role: str  # primary | hedge | unknown

    @classmethod
    def from_profile(cls, position_idx: int, profile: DirectionProfile) -> LegRoleBinding:
        if position_idx == profile.primary_position_idx:
            return cls(position_idx=position_idx, role="primary")
        if position_idx == profile.hedge_position_idx:
            return cls(position_idx=position_idx, role="hedge")
        return cls(position_idx=position_idx, role="unknown")