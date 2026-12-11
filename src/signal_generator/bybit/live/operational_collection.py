"""Operational collection allowlist guards (pool-centric P5A).

Prevents silent re-expansion to the legacy 55-symbol research scope when frozen
universe files are in use. Does not disable legitimate pool onboarding elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import json
from pathlib import Path

from signal_generator.bybit.live.candle_universe import (
    DEFAULT_CANDLE_UNIVERSE_PATH,
    normalize_symbols,
)

# Operator-approved protected pool universe (10). QNT/XAU use dedicated collectors.
POOL_PROTECTED_SYMBOLS: frozenset[str] = frozenset(
    {
        "BNBUSDT",
        "BTCUSDT",
        "DOGEUSDT",
        "HYPEUSDT",
        "LINKUSDT",
        "LITUSDT",
        "QNTUSDT",
        "SOLUSDT",
        "XAUUSDT",
        "ZECUSDT",
    }
)

POOL_MAIN_CANDLE_EIGHT: frozenset[str] = frozenset(
    {
        "BNBUSDT",
        "BTCUSDT",
        "DOGEUSDT",
        "HYPEUSDT",
        "LINKUSDT",
        "LITUSDT",
        "SOLUSDT",
        "ZECUSDT",
    }
)

SCOPE_POOL_MAIN_8 = "pool_main_8"
SCOPE_BTC_PUBLIC_TRADE = "btc_public_trade_research"

_CONFIG_DIR = DEFAULT_CANDLE_UNIVERSE_PATH.parent
DEFAULT_POOL_OPERATIONAL_CANDLE_PATH = _CONFIG_DIR / "universe_pool_operational_8.json"
DEFAULT_BTC_PUBLIC_TRADE_PATH = _CONFIG_DIR / "universe_btc_public_trade_research.json"

# Legacy research file (do not overwrite). Production OA copy may list 55 symbols.
LEGACY_RESEARCH_CANDLE_UNIVERSE_PATH = DEFAULT_CANDLE_UNIVERSE_PATH


@dataclass(frozen=True, slots=True)
class OperationalCollectionPolicy:
    enforce_frozen_universes: bool
    allow_legacy_research_universe: bool


def default_pool_operational_policy(*, enforce: bool = True) -> OperationalCollectionPolicy:
    return OperationalCollectionPolicy(
        enforce_frozen_universes=enforce,
        allow_legacy_research_universe=not enforce,
    )


def assert_frozen_scope_matches(
    *,
    symbols: Sequence[str],
    metadata: dict[str, Any],
    path: Path | None,
    enforce: bool,
) -> None:
    if not enforce or not metadata.get("frozen"):
        return
    scope = str(metadata.get("operational_scope") or "").strip()
    normalized = frozenset(normalize_symbols(symbols))
    label = str(path) if path is not None else scope or "universe"
    if scope == SCOPE_POOL_MAIN_8:
        if normalized != POOL_MAIN_CANDLE_EIGHT:
            raise ValueError(
                f"frozen pool_main_8 candle universe mismatch at {label}: "
                f"expected {sorted(POOL_MAIN_CANDLE_EIGHT)}, got {sorted(normalized)}"
            )
    elif scope == SCOPE_BTC_PUBLIC_TRADE:
        if normalized != frozenset({"BTCUSDT"}):
            raise ValueError(
                f"frozen btc public-trade universe must be BTCUSDT only at {label}, "
                f"got {sorted(normalized)}"
            )


def assert_demand_cannot_expand_frozen_candles(
    *,
    candle_symbols: Sequence[str],
    demand_symbols: Sequence[str],
    metadata: dict[str, Any],
    enforce: bool,
) -> None:
    if not enforce or not metadata.get("frozen"):
        return
    scope = str(metadata.get("operational_scope") or "").strip()
    if scope != SCOPE_POOL_MAIN_8:
        return
    candle_set = set(normalize_symbols(candle_symbols))
    extras = [s for s in normalize_symbols(demand_symbols) if s not in candle_set]
    if extras:
        raise ValueError(
            "operational frozen pool_main_8: demand symbols cannot expand "
            "candle ingest scope (use dedicated collectors for QNT/XAU): "
            + ",".join(extras)
        )


def assert_public_trade_not_legacy_full_universe(
    *,
    subscribe_symbols: Sequence[str],
    legacy_universe_count: int | None,
    enforce: bool,
) -> None:
    """Block accidental WS subscribe set equal to the old 51/55 research universe."""
    if not enforce:
        return
    sub = normalize_symbols(subscribe_symbols)
    if len(sub) <= 1:
        return
    if legacy_universe_count is not None and len(sub) >= legacy_universe_count:
        raise ValueError(
            "public-trade subscribe set looks like legacy full research universe "
            f"({len(sub)} symbols); pool-centric mode requires explicit BTC-only "
            "universe files or legacy --candle-universe without enforce flag"
        )


def load_legacy_research_symbol_count(path: Path | None = None) -> int:
    path = path or LEGACY_RESEARCH_CANDLE_UNIVERSE_PATH
    if not path.is_file():
        return 51
    raw = json.loads(path.read_text(encoding="utf-8"))
    return len(normalize_symbols(raw.get("symbols") or []))