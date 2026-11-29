"""MC3C extended SOL 5m PD1 pilot lines (DOGE + MC3B lines protected)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.mc3b_sol_pilot_scope_v1 import MC3B_SOL_PILOT_LINE
from research_charts.multicoin_pd1_scope_v1 import DOGE_PROTECTED_5M_PD1_LINE, PD1_CONFIG_HASH_5M

MC3C_CONTINUOUS_LINE = (
    "historical_mixed_frozen_sol_mc3c_ext_continuous_20260501_20260514_v1_5mpd1"
)
MC3C_RESUME_LINE = "historical_mixed_frozen_sol_mc3c_ext_resume_20260501_20260514_v1_5mpd1"

PROTECTED_LINES = frozenset(
    {
        DOGE_PROTECTED_5M_PD1_LINE,
        MC3B_SOL_PILOT_LINE,
    }
)


@dataclass(frozen=True)
class Mc3cSolPilotScope:
    variant: str
    symbol: str
    timeframe: str
    pool_detail: int
    pipeline_line_id: str
    config_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "variant": self.variant,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "pool_detail": self.pool_detail,
            "pipeline_line_id": self.pipeline_line_id,
            "config_hash": self.config_hash,
        }


def resolve_mc3c_scope(variant: str) -> Mc3cSolPilotScope:
    v = str(variant).strip().lower()
    if v == "continuous":
        line = MC3C_CONTINUOUS_LINE
    elif v == "resume":
        line = MC3C_RESUME_LINE
    else:
        raise ValueError(f"unknown MC3C variant {variant!r}; use continuous|resume")
    baseline = resolve_historical_pd_config(1, timeframe="5m")
    if baseline.config_hash != PD1_CONFIG_HASH_5M:
        raise RuntimeError("PD1 config_hash drift")
    return Mc3cSolPilotScope(
        variant=v,
        symbol="SOLUSDT",
        timeframe="5m",
        pool_detail=1,
        pipeline_line_id=line,
        config_hash=baseline.config_hash,
    )


def assert_mc3c_write_target(pipeline_line_id: str) -> None:
    line = str(pipeline_line_id).strip()
    if line in PROTECTED_LINES:
        raise PermissionError(f"refusing write to protected line {line!r}")
    if line not in (MC3C_CONTINUOUS_LINE, MC3C_RESUME_LINE):
        raise PermissionError(f"not an MC3C pilot line: {line!r}")
