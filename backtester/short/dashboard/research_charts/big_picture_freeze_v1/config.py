"""Frozen operational defaults (validated scope only)."""

from __future__ import annotations

from dataclasses import dataclass

# Explicitly validated universe — do not claim broader support without new validation.
VALIDATED_SYMBOLS = frozenset({"DOGEUSDT"})
VALIDATED_PD_CONTRACTS = frozenset({10})

IN_SAMPLE_REFERENCE_START = "2026-09-14T18:20:00Z"
IN_SAMPLE_REFERENCE_END = "2026-09-18T14:40:00Z"

# Candle load begins here; EMA200 needs 200 closed 5m bars before first grid point.
DEFAULT_WARMUP_START_UTC = "2026-04-01T00:00:00Z"

RESEARCH_HISTORICAL_KNOWN_AT_NOTE = (
    "Pool member rows expose RESEARCH_HISTORICAL known_at timestamps. "
    "These reflect the research import contract, not independently proven live publication latency."
)

TARGET_ZONE_REPLAY_POLICY = (
    "ZoneTracker state is replayed from empty at the first grid bar of each run. "
    "first_detected_at and zone_lifecycle depend on run window start. "
    "zone_id and per-asof target_zones_* lists depend only on landscape geometry at that asof "
    "and are window-independent when pool publication state matches."
)

ROLLING_REPLAY_POLICY = (
    "Rolling 30/60/120m deltas require prior grid bars within the same run window. "
    "Earlier bars outside the chosen --start-utc are not included in rolling comparisons."
)


@dataclass(frozen=True)
class RunConfig:
    symbol: str
    start_utc: str
    end_utc: str
    pd_contract: int
    warmup_start_utc: str = DEFAULT_WARMUP_START_UTC
    output_dir: str = ""

    def validate(self) -> None:
        if self.symbol not in VALIDATED_SYMBOLS:
            raise ValueError(f"symbol {self.symbol!r} not in validated set {sorted(VALIDATED_SYMBOLS)}")
        if self.pd_contract not in VALIDATED_PD_CONTRACTS:
            raise ValueError(
                f"pd_contract {self.pd_contract} not validated; only {sorted(VALIDATED_PD_CONTRACTS)}"
            )
