"""Operational collection allowlist guards (pool-centric P5A).

Prevents silent re-expansion to the legacy 55-symbol research scope when frozen
universe files are in use. Does not disable legitimate pool onboarding elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Sequence

import json
import os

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

ENV_PUBLIC_TRADE_OPERATIONAL_POLICY = "SG_OPERATIONAL_PUBLIC_TRADE_POLICY"
ENV_RESEARCH_OVERRIDE_PUBLIC_TRADES = "SG_RESEARCH_OVERRIDE_PUBLIC_TRADES"
ENV_PRODUCTION_OPERATIONAL_COLLECTION = "SG_PRODUCTION_OPERATIONAL_COLLECTION"
ENV_LEGACY_RESEARCH_BACKFILL_AUTHORIZED = "SG_LEGACY_RESEARCH_BACKFILL_AUTHORIZED"
PRODUCTION_OPERATIONAL_POLICY_PATH = _CONFIG_DIR / "operational_collection_production.json"


class PublicTradeOperationalPolicy(str, Enum):
    """Canonical public-trade ingest policy for live collector and archive backfill."""

    LEGACY_RESEARCH = "legacy_research"
    POOL_CENTRIC = "pool_centric"


class OperationalPolicyError(ValueError):
    """Fail-closed operational collection / backfill rejection."""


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


def _truthy_env(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def production_operational_host_active() -> bool:
    """True when SG_PRODUCTION_OPERATIONAL_COLLECTION arms pool-centric production defaults."""
    return _truthy_env(os.environ.get(ENV_PRODUCTION_OPERATIONAL_COLLECTION))


def load_frozen_production_policy_metadata() -> dict[str, Any]:
    path = PRODUCTION_OPERATIONAL_POLICY_PATH
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not raw.get("frozen"):
        return {}
    return {k: v for k, v in raw.items() if k != "symbols"}


def resolve_effective_public_trade_policy(
    cli_value: str | None = None,
) -> PublicTradeOperationalPolicy:
    """Production defaults to pool_centric; dev/CI defaults to legacy when unset."""
    if cli_value is not None and str(cli_value).strip():
        return parse_public_trade_operational_policy(cli_value)
    env_explicit = os.environ.get(ENV_PUBLIC_TRADE_OPERATIONAL_POLICY)
    if env_explicit and str(env_explicit).strip():
        return parse_public_trade_operational_policy(env_explicit)
    if production_operational_host_active():
        return PublicTradeOperationalPolicy.POOL_CENTRIC
    return PublicTradeOperationalPolicy.LEGACY_RESEARCH


def resolve_effective_candle_backfill_policy(
    cli_value: str | None = None,
) -> PublicTradeOperationalPolicy:
    if cli_value is not None and str(cli_value).strip():
        return parse_public_trade_operational_policy(cli_value)
    if production_operational_host_active():
        meta = load_frozen_production_policy_metadata()
        pol = str(meta.get("candle_backfill_policy") or "pool_centric").strip()
        return parse_public_trade_operational_policy(pol)
    return PublicTradeOperationalPolicy.LEGACY_RESEARCH


def assert_legacy_research_backfill_explicitly_authorized(
    policy: PublicTradeOperationalPolicy,
    *,
    cli_legacy_ack: bool = False,
) -> None:
    if policy != PublicTradeOperationalPolicy.LEGACY_RESEARCH:
        return
    if not production_operational_host_active():
        return
    if cli_legacy_ack or _truthy_env(os.environ.get(ENV_LEGACY_RESEARCH_BACKFILL_AUTHORIZED)):
        return
    raise OperationalPolicyError(
        "legacy_research backfill is blocked on the production operational host "
        "without explicit authorization; pass --legacy-research-backfill-authorized "
        f"or set {ENV_LEGACY_RESEARCH_BACKFILL_AUTHORIZED}=1"
    )


def parse_public_trade_operational_policy(
    value: str | None,
) -> PublicTradeOperationalPolicy:
    if value is None or not str(value).strip():
        return PublicTradeOperationalPolicy.LEGACY_RESEARCH
    token = str(value).strip().lower()
    if token in {"legacy", "legacy_research", "research"}:
        return PublicTradeOperationalPolicy.LEGACY_RESEARCH
    if token in {"pool", "pool_centric", "pool-centric"}:
        return PublicTradeOperationalPolicy.POOL_CENTRIC
    raise OperationalPolicyError(
        f"unknown public-trade operational policy: {value!r}; "
        "use legacy_research or pool_centric"
    )


def research_override_public_trades_enabled(env_value: str | None = None) -> bool:
    raw = env_value if env_value is not None else os.environ.get(
        ENV_RESEARCH_OVERRIDE_PUBLIC_TRADES, ""
    )
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def public_trade_policy_from_env() -> PublicTradeOperationalPolicy:
    return resolve_effective_public_trade_policy()


def assert_public_trade_backfill_symbol_allowed(
    symbol: str,
    *,
    policy: PublicTradeOperationalPolicy,
    research_override: bool = False,
) -> None:
    """Fail closed on non-BTC canonical backfill under pool-centric policy."""
    if policy == PublicTradeOperationalPolicy.LEGACY_RESEARCH or research_override:
        return
    sym = str(symbol).strip().upper()
    if sym != "BTCUSDT":
        raise OperationalPolicyError(
            f"pool-centric policy blocks canonical public-trade backfill for {sym}; "
            "only BTCUSDT is permitted unless --research-override-public-trades"
        )


def filter_public_trade_backfill_symbols(
    symbols: Sequence[str],
    *,
    policy: PublicTradeOperationalPolicy,
    research_override: bool = False,
) -> tuple[str, ...]:
    normalized = tuple(normalize_symbols(symbols))
    if policy == PublicTradeOperationalPolicy.LEGACY_RESEARCH or research_override:
        return normalized
    blocked = [s for s in normalized if s != "BTCUSDT"]
    if blocked:
        raise OperationalPolicyError(
            "pool-centric policy blocks non-BTC public-trade backfill for: "
            + ",".join(blocked)
        )
    return tuple(s for s in normalized if s == "BTCUSDT")


def assert_candle_history_backfill_symbols_allowed(
    symbols: Sequence[str],
    *,
    policy: PublicTradeOperationalPolicy,
    research_override: bool = False,
) -> None:
    """Prevent silent reactivation of non-pool candle backfill under pool policy."""
    if policy == PublicTradeOperationalPolicy.LEGACY_RESEARCH or research_override:
        return
    extras = [
        s
        for s in normalize_symbols(symbols)
        if s not in POOL_MAIN_CANDLE_EIGHT
    ]
    if extras:
        raise OperationalPolicyError(
            "pool-centric policy blocks candle history backfill outside "
            "pool_main_8: " + ",".join(extras)
        )


def assert_on_demand_collector_symbol_allowed(
    symbol: str,
    *,
    allowed_candle_symbols: frozenset[str],
    enforce: bool,
) -> None:
    if not enforce:
        return
    sym = str(symbol).strip().upper()
    if sym not in allowed_candle_symbols:
        raise OperationalPolicyError(
            "operational policy blocks on-demand collector symbol "
            f"{sym}; allowed={sorted(allowed_candle_symbols)}"
        )