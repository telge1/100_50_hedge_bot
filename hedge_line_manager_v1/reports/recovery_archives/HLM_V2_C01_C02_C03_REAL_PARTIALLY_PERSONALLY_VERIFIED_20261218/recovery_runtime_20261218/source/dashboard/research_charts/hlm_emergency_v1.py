"""Emergency hedge / lock / close-all — prepare-only (no API writes)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Any

from .hlm_hedge_targets_v1 import emergency_hedge_qty, is_hedge_locked_100


class HlmEmergencyMode(str, Enum):
    NORMAL = "normal"
    HEDGE_ARMED = "emergency_hedge_armed"
    LOCKED_100 = "locked_100_100"
    CLOSE_ALL_ARMED = "close_all_armed"
    FAILED_UNKNOWN = "failed_unknown"


@dataclass
class HlmEmergencyPlan:
    mode: HlmEmergencyMode
    symbol: str
    hedge_setup_id: str
    open_short_qty: Decimal
    lock_active: bool
    block_new_entries: bool
    block_normal_be: bool
    notes: list[str]
    long_close_qty: Decimal
    short_close_qty: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "symbol": self.symbol,
            "hedge_setup_id": self.hedge_setup_id,
            "open_short_qty": format(self.open_short_qty, "f"),
            "lock_active": self.lock_active,
            "block_new_entries": self.block_new_entries,
            "block_normal_be": self.block_normal_be,
            "notes": list(self.notes),
            "long_close_qty": format(self.long_close_qty, "f"),
            "short_close_qty": format(self.short_close_qty, "f"),
            "order_execution_disabled": True,
        }


def plan_emergency_hedge(
    *,
    symbol: str,
    hedge_setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    qty_step: Decimal | None = None,
) -> HlmEmergencyPlan:
    gap = emergency_hedge_qty(long_qty, short_qty, step=qty_step)
    notes = [
        "Cancel competing normal hedge entries before emergency open (EXCHANGE_VERIFICATION_PENDING).",
        "No live API call from HLM emergency module.",
    ]
    mode = HlmEmergencyMode.HEDGE_ARMED if gap > 0 else HlmEmergencyMode.NORMAL
    locked = is_hedge_locked_100(long_qty, short_qty)
    if locked:
        mode = HlmEmergencyMode.LOCKED_100
    return HlmEmergencyPlan(
        mode=mode,
        symbol=symbol.upper(),
        hedge_setup_id=hedge_setup_id,
        open_short_qty=gap,
        lock_active=locked,
        block_new_entries=locked or mode == HlmEmergencyMode.CLOSE_ALL_ARMED,
        block_normal_be=locked,
        notes=notes,
        long_close_qty=Decimal("0"),
        short_close_qty=Decimal("0"),
    )


def plan_emergency_close_all(
    *,
    symbol: str,
    hedge_setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    emergency_hedge_failed: bool,
    qty_step: Decimal | None = None,
) -> HlmEmergencyPlan:
    notes: list[str] = []
    if not emergency_hedge_failed:
        notes.append("close_all requires definitively failed emergency hedge — not armed")
        return HlmEmergencyPlan(
            mode=HlmEmergencyMode.NORMAL,
            symbol=symbol.upper(),
            hedge_setup_id=hedge_setup_id,
            open_short_qty=Decimal("0"),
            lock_active=False,
            block_new_entries=False,
            block_normal_be=False,
            notes=notes,
            long_close_qty=Decimal("0"),
            short_close_qty=Decimal("0"),
        )
    lq = long_qty if long_qty > 0 else Decimal("0")
    sq = short_qty if short_qty > 0 else Decimal("0")
    notes.append("Reduce-only market closes prepared only — no submit.")
    notes.append("COMPLETE forbidden while rest positions remain.")
    return HlmEmergencyPlan(
        mode=HlmEmergencyMode.CLOSE_ALL_ARMED,
        symbol=symbol.upper(),
        hedge_setup_id=hedge_setup_id,
        open_short_qty=Decimal("0"),
        lock_active=False,
        block_new_entries=True,
        block_normal_be=True,
        notes=notes,
        long_close_qty=lq,
        short_close_qty=sq,
    )