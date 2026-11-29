"""MC3B — isolated SOLUSDT 5m PD1 pilot line (distinct from MC3A registry line)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.multicoin_pd1_scope_v1 import (
    DOGE_PROTECTED_5M_PD1_LINE,
    PD1_CONFIG_HASH_5M,
)

MC3B_SOL_PILOT_LINE = "historical_mixed_frozen_sol_mc3b_pilot_20260501_20260503_v1_5mpd1"

PILOT_SYMBOL = "SOLUSDT"
PILOT_TIMEFRAME = "5m"
PILOT_POOL_DETAIL = 1


@dataclass(frozen=True)
class Mc3bSolPilotScope:
    symbol: str
    timeframe: str
    pool_detail: int
    pipeline_line_id: str
    config_hash: str
    origin_namespace: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "pool_detail": self.pool_detail,
            "pipeline_line_id": self.pipeline_line_id,
            "config_hash": self.config_hash,
            "origin_namespace": self.origin_namespace,
        }


def resolve_mc3b_sol_pilot_scope() -> Mc3bSolPilotScope:
    baseline = resolve_historical_pd_config(1, timeframe="5m")
    if baseline.config_hash != PD1_CONFIG_HASH_5M:
        raise RuntimeError("PD1 config_hash drift")
    return Mc3bSolPilotScope(
        symbol=PILOT_SYMBOL,
        timeframe=PILOT_TIMEFRAME,
        pool_detail=PILOT_POOL_DETAIL,
        pipeline_line_id=MC3B_SOL_PILOT_LINE,
        config_hash=baseline.config_hash,
        origin_namespace=f"{PILOT_SYMBOL}:{MC3B_SOL_PILOT_LINE}:pd1",
    )


def assert_mc3b_write_target(pipeline_line_id: str, symbol: str = PILOT_SYMBOL) -> None:
    sym = str(symbol).strip().upper()
    line = str(pipeline_line_id).strip()
    if sym != PILOT_SYMBOL:
        raise PermissionError(f"MC3B pilot allows only {PILOT_SYMBOL}, got {sym!r}")
    if line == DOGE_PROTECTED_5M_PD1_LINE:
        raise PermissionError("refusing write to DOGE production 5m PD1 line")
    if line != MC3B_SOL_PILOT_LINE:
        raise PermissionError(f"MC3B pilot line mismatch: {line!r} != {MC3B_SOL_PILOT_LINE!r}")
