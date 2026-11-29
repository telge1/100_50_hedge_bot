"""MC8A — isolated full-history BTCUSDT 5m PD1 line.

Same PD1 contract as MC7A. No alternate density formula.
BTC is a research symbol. This module does not add it to the signal universe.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from research_charts.historical_lmv2_pd_contract_v1 import resolve_historical_pd_config
from research_charts.mc3b_sol_pilot_scope_v1 import MC3B_SOL_PILOT_LINE
from research_charts.mc3c_sol_pilot_scope_v1 import MC3C_CONTINUOUS_LINE, MC3C_RESUME_LINE
from research_charts.mc3d_sol_full_scope_v1 import MC3D_SOL_FULL_LINE
from research_charts.mc3e_bnb_full_scope_v1 import MC3E_BNB_FULL_LINE
from research_charts.mc5b_link_full_scope_v1 import MC5B_LINK_FULL_LINE
from research_charts.mc5c_xau_full_scope_v1 import MC5C_XAU_FULL_LINE
from research_charts.mc6a_lit_hype_scope_v1 import MC6A_HYPE_FULL_LINE, MC6A_LIT_FULL_LINE
from research_charts.mc7a_zec_qnt_scope_v1 import MC7A_QNT_FULL_LINE, MC7A_ZEC_FULL_LINE
from research_charts.multicoin_pd1_scope_v1 import DOGE_PROTECTED_5M_PD1_LINE, PD1_CONFIG_HASH_5M

MC8A_BTC_FULL_LINE = "historical_mixed_frozen_btc_mc8a_full_2026_v1_5mpd1"

# Same legal window as the completed MC6A/MC7A replays. Lookback for the
# rolling 4-month policy at this start is 2026-01-01.
WINDOW_START_UTC = "2026-05-01T00:00:00Z"
WINDOW_END_INCLUSIVE_UTC = "2026-11-19T08:00:00Z"
LOOKBACK_START_UTC = "2026-01-01T00:00:00Z"

_LINES = {
    "BTCUSDT": MC8A_BTC_FULL_LINE,
}

PROTECTED_WRITE_LINES = frozenset(
    {
        DOGE_PROTECTED_5M_PD1_LINE,
        MC3B_SOL_PILOT_LINE,
        MC3C_CONTINUOUS_LINE,
        MC3C_RESUME_LINE,
        MC3D_SOL_FULL_LINE,
        MC3E_BNB_FULL_LINE,
        MC5B_LINK_FULL_LINE,
        MC5C_XAU_FULL_LINE,
        MC6A_LIT_FULL_LINE,
        MC6A_HYPE_FULL_LINE,
        MC7A_ZEC_FULL_LINE,
        MC7A_QNT_FULL_LINE,
        "historical_mixed_frozen_link_jan_nov_2026_v1_5mpd1_v1",
        "historical_mixed_frozen_xau_jan_nov_2026_v1_5mpd1_v1",
        "historical_mixed_frozen_bnb_jan_nov_2026_v1_5mpd1_v1",
    }
)


@dataclass(frozen=True)
class Mc8aFullScope:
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


def resolve_mc8a_scope(symbol: str) -> Mc8aFullScope:
    sym = str(symbol).strip().upper()
    line = _LINES.get(sym)
    if line is None:
        raise ValueError(f"MC8A symbol not enabled: {sym!r}")
    base = resolve_historical_pd_config(1, timeframe="5m")
    if base.config_hash != PD1_CONFIG_HASH_5M:
        raise RuntimeError("PD1 config_hash drift")
    return Mc8aFullScope(
        symbol=sym,
        timeframe="5m",
        pool_detail=1,
        pipeline_line_id=line,
        config_hash=base.config_hash,
    )


def assert_mc8a_write_target(symbol: str, pipeline_line_id: str) -> None:
    sym = str(symbol).strip().upper()
    line = str(pipeline_line_id).strip()
    expected = _LINES.get(sym)
    if line in PROTECTED_WRITE_LINES:
        raise PermissionError(f"refusing write to protected line {line!r}")
    if expected is None or line != expected:
        raise PermissionError(f"not MC8A line for {sym}: {line!r}")
