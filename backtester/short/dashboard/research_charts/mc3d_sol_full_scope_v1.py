"""MC3D — isolated full-history SOL 5m PD1 line."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.mc3b_sol_pilot_scope_v1 import MC3B_SOL_PILOT_LINE
from research_charts.mc3c_sol_pilot_scope_v1 import MC3C_CONTINUOUS_LINE, MC3C_RESUME_LINE
from research_charts.multicoin_pd1_scope_v1 import DOGE_PROTECTED_5M_PD1_LINE, PD1_CONFIG_HASH_5M

MC3D_SOL_FULL_LINE = "historical_mixed_frozen_sol_mc3d_full_2026_v1_5mpd1"

PROTECTED_WRITE_LINES = frozenset(
    {
        DOGE_PROTECTED_5M_PD1_LINE,
        MC3B_SOL_PILOT_LINE,
        MC3C_CONTINUOUS_LINE,
        MC3C_RESUME_LINE,
    }
)

PILOT_START_UTC = "2026-05-01T00:00:00Z"
TARGET_END_EXCLUSIVE_UTC = "2026-11-11T00:00:00Z"


@dataclass(frozen=True)
class Mc3dSolFullScope:
    symbol: str
    timeframe: str
    pool_detail: int
    pipeline_line_id: str
    config_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "pool_detail": self.pool_detail,
            "pipeline_line_id": self.pipeline_line_id,
            "config_hash": self.config_hash,
        }


def resolve_mc3d_sol_full_scope() -> Mc3dSolFullScope:
    base = resolve_historical_pd_config(1, timeframe="5m")
    if base.config_hash != PD1_CONFIG_HASH_5M:
        raise RuntimeError("PD1 config_hash drift")
    return Mc3dSolFullScope(
        symbol="SOLUSDT",
        timeframe="5m",
        pool_detail=1,
        pipeline_line_id=MC3D_SOL_FULL_LINE,
        config_hash=base.config_hash,
    )


def assert_mc3d_write_target(pipeline_line_id: str) -> None:
    line = str(pipeline_line_id).strip()
    if line in PROTECTED_WRITE_LINES:
        raise PermissionError(f"refusing write to protected line {line!r}")
    if line != MC3D_SOL_FULL_LINE:
        raise PermissionError(f"not MC3D full line: {line!r}")
