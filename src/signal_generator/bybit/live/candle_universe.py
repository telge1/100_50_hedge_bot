"""Candle universe vs legacy signal demand.

Candle ingest may include BTCUSDT. The existing (non-Gold) signal worker must not.
``config/live_universe.json`` and demand_symbols keep their BTC blocks.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

SIGNAL_BLOCKED_SYMBOLS = frozenset({"BTCUSDT"})
PUBLIC_TRADE_BLOCKED_SYMBOLS = frozenset({"XAUUSDT"})

DEFAULT_CANDLE_UNIVERSE_PATH = (
    Path(__file__).resolve().parents[4] / "config" / "universe_tradeable_51.json"
)


def default_candle_universe_path() -> Path:
    return DEFAULT_CANDLE_UNIVERSE_PATH


def normalize_symbols(symbols: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in symbols:
        sym = str(item).strip().upper()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        ordered.append(sym)
    return ordered


@dataclass(frozen=True, slots=True)
class UniverseDocument:
    """JSON universe file: symbol list plus optional operational metadata."""

    symbols: tuple[str, ...]
    metadata: dict[str, Any]
    path: Path | None = None


def load_universe_document(path: Path | None = None) -> UniverseDocument:
    """Load a universe JSON file (candles, public trades, or legacy research list)."""
    path = path or default_candle_universe_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    symbols = tuple(normalize_symbols(raw.get("symbols") or []))
    if not symbols:
        raise ValueError(f"candle universe has empty symbols: {path}")
    meta = {k: v for k, v in raw.items() if k != "symbols"}
    return UniverseDocument(symbols=symbols, metadata=meta, path=path)


def load_candle_universe(path: Path | None = None) -> list[str]:
    """Load Gold-51 (or any) candle symbol list. BTCUSDT is allowed here."""
    return list(load_universe_document(path).symbols)


def filter_signal_demand(symbols: Sequence[str]) -> list[str]:
    """Legacy signal worker set: drop BTCUSDT, keep order."""
    return [s for s in normalize_symbols(symbols) if s not in SIGNAL_BLOCKED_SYMBOLS]


def assert_no_signal_btc(symbols: Sequence[str]) -> None:
    blocked = [s for s in normalize_symbols(symbols) if s in SIGNAL_BLOCKED_SYMBOLS]
    if blocked:
        raise ValueError(
            "BTCUSDT must not run in the legacy signal worker; "
            "it is allowed only on the candle universe"
        )


def resolve_universes(
    *,
    candle_symbols: Sequence[str],
    signal_symbols: Sequence[str],
) -> tuple[list[str], list[str]]:
    """Return (candle_universe, signal_demand).

    Candle universe is the union of requested candle symbols and signal demand
    (so chart demand is never dropped from ingest). Signal demand never includes
    SIGNAL_BLOCKED_SYMBOLS.
    """
    candles = normalize_symbols(candle_symbols)
    signals = filter_signal_demand(signal_symbols)
    assert_no_signal_btc(signals)
    extra = [s for s in signals if s not in set(candles)]
    return candles + extra, signals


@dataclass(frozen=True, slots=True)
class CollectorSymbolSets:
    """Separated collector universes.

    ``public_trade_symbols`` = WebSocket publicTrade subscribe set.
    ``public_trade_persist_symbols`` = ClickHouse canonical persistence allowlist.
    Legacy ``universe_symbols`` retains the candle-universe file tuple (research SoT).
    """

    universe_symbols: tuple[str, ...]
    candle_symbols: tuple[str, ...]
    signal_symbols: tuple[str, ...]
    public_trade_symbols: tuple[str, ...]
    public_trade_persist_symbols: tuple[str, ...] = ()


def load_universe_symbols(path: Path | None = None) -> tuple[str, ...]:
    """SoT for Gold-51 / public trades: ``universe_tradeable_51.json`` as a new tuple."""
    return tuple(load_candle_universe(path))


def public_trade_symbols_from_universe(
    universe_symbols: Sequence[str],
) -> tuple[str, ...]:
    """Independent public-trade set from the 51-coin SoT, never from candle union."""
    symbols = tuple(normalize_symbols(universe_symbols))
    blocked = [s for s in symbols if s in PUBLIC_TRADE_BLOCKED_SYMBOLS]
    if blocked:
        raise ValueError(
            "XAUUSDT must not be subscribed for public trades: " + ",".join(blocked)
        )
    return symbols


def _validate_public_trade_sets(
    *,
    subscribe: tuple[str, ...],
    persist: tuple[str, ...],
    candle_symbols: Sequence[str],
) -> None:
    if not subscribe and not persist:
        return
    candle_set = set(normalize_symbols(candle_symbols))
    extra_sub = [s for s in subscribe if s not in candle_set]
    if extra_sub:
        raise ValueError(
            "public_trade subscribe symbols must be a subset of candle universe: "
            + ",".join(extra_sub)
        )
    extra_persist = [s for s in persist if s not in set(subscribe)]
    if extra_persist:
        raise ValueError(
            "public_trade persist symbols must be a subset of subscribe symbols: "
            + ",".join(extra_persist)
        )
    blocked = [s for s in subscribe if s in PUBLIC_TRADE_BLOCKED_SYMBOLS]
    if blocked:
        raise ValueError(
            "XAUUSDT must not be subscribed for public trades: " + ",".join(blocked)
        )


def resolve_collector_symbol_sets(
    *,
    universe_symbols: Sequence[str] | None,
    demand_symbols: Sequence[str],
    enable_public_trades: bool,
    public_trade_subscribe_symbols: Sequence[str] | None = None,
    public_trade_persist_symbols: Sequence[str] | None = None,
    candle_universe_metadata: dict[str, Any] | None = None,
    candle_universe_path: Path | None = None,
    enforce_operational_allowlist: bool = False,
) -> CollectorSymbolSets:
    """CLI/runtime symbol split: candle union vs independent public-trade universes.

    Legacy: ``universe_symbols`` from ``universe_tradeable_51.json`` with
    ``enable_public_trades`` copies the full research tuple for subscribe+persist.

    Pool-centric: pass frozen ``universe_pool_operational_8.json`` as
    ``--candle-universe`` plus explicit BTC-only subscribe/persist JSON paths.
    """
    from signal_generator.bybit.live import operational_collection as op

    meta = dict(candle_universe_metadata or {})
    if universe_symbols is None:
        if enable_public_trades:
            raise ValueError(
                "--enable-public-trades requires --candle-universe "
                "(config/universe_tradeable_51.json); public trades must not "
                "use the candle/demand union"
            )
        signals = tuple(filter_signal_demand(demand_symbols))
        return CollectorSymbolSets(
            universe_symbols=(),
            candle_symbols=signals,
            signal_symbols=signals,
            public_trade_symbols=(),
            public_trade_persist_symbols=(),
        )

    universe = tuple(normalize_symbols(universe_symbols))
    op.assert_frozen_scope_matches(
        symbols=universe,
        metadata=meta,
        path=candle_universe_path,
        enforce=enforce_operational_allowlist,
    )
    candles, signals = resolve_universes(
        candle_symbols=universe,
        signal_symbols=demand_symbols,
    )
    op.assert_demand_cannot_expand_frozen_candles(
        candle_symbols=universe,
        demand_symbols=demand_symbols,
        metadata=meta,
        enforce=enforce_operational_allowlist,
    )
    subscribe: tuple[str, ...] = ()
    persist: tuple[str, ...] = ()
    if enable_public_trades:
        scope = str(meta.get("operational_scope") or "").strip()
        if scope == op.SCOPE_POOL_MAIN_8 and public_trade_subscribe_symbols is None:
            raise ValueError(
                "pool_main_8 candle universe requires explicit "
                "--public-trade-subscribe-universe (BTC-only research file); "
                "public trades must not default to the full candle list"
            )
        if public_trade_subscribe_symbols is not None:
            subscribe = public_trade_symbols_from_universe(public_trade_subscribe_symbols)
            persist_src = (
                public_trade_persist_symbols
                if public_trade_persist_symbols is not None
                else public_trade_subscribe_symbols
            )
            persist = public_trade_symbols_from_universe(persist_src)
        else:
            subscribe = public_trade_symbols_from_universe(universe)
            persist = subscribe
        op.assert_public_trade_not_legacy_full_universe(
            subscribe_symbols=subscribe,
            legacy_universe_count=op.load_legacy_research_symbol_count(),
            enforce=enforce_operational_allowlist
            and str(meta.get("operational_scope") or "") != "",
        )
        _validate_public_trade_sets(
            subscribe=subscribe, persist=persist, candle_symbols=candles
        )
    return CollectorSymbolSets(
        universe_symbols=universe,
        candle_symbols=tuple(candles),
        signal_symbols=tuple(signals),
        public_trade_symbols=subscribe,
        public_trade_persist_symbols=persist,
    )
