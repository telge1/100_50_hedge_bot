#!/usr/bin/env python3
"""Dry-run pool-centric collector universe resolution (no WS, no ClickHouse)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from signal_generator.bybit.live.candle_universe import (  # noqa: E402
    load_universe_document,
    resolve_collector_symbol_sets,
)
from signal_generator.bybit.live.operational_collection import (  # noqa: E402
    DEFAULT_BTC_PUBLIC_TRADE_PATH,
    DEFAULT_POOL_OPERATIONAL_CANDLE_PATH,
)


def main() -> int:
    candle_doc = load_universe_document(DEFAULT_POOL_OPERATIONAL_CANDLE_PATH)
    btc_doc = load_universe_document(DEFAULT_BTC_PUBLIC_TRADE_PATH)
    sets = resolve_collector_symbol_sets(
        universe_symbols=candle_doc.symbols,
        demand_symbols=[],
        enable_public_trades=True,
        public_trade_subscribe_symbols=btc_doc.symbols,
        public_trade_persist_symbols=btc_doc.symbols,
        candle_universe_metadata=candle_doc.metadata,
        candle_universe_path=DEFAULT_POOL_OPERATIONAL_CANDLE_PATH,
        enforce_operational_allowlist=True,
    )
    matrix = {
        "candle_ws_subscriptions": list(sets.candle_symbols),
        "public_trade_ws_subscriptions": list(sets.public_trade_symbols),
        "public_trade_persist_allowlist": list(sets.public_trade_persist_symbols),
        "dedicated_collectors_unchanged": {
            "QNTUSDT": "qnt-1m-collector.service",
            "XAUUSDT": "xau-1m-collector.service",
        },
        "counts": {
            "main_candle_symbols": len(sets.candle_symbols),
            "public_trade_subscribe": len(sets.public_trade_symbols),
            "public_trade_persist": len(sets.public_trade_persist_symbols),
            "operational_candle_universe_total_with_dedicated": 10,
        },
    }
    print(json.dumps(matrix, indent=2))
    ok = (
        len(sets.candle_symbols) == 8
        and sets.public_trade_symbols == ("BTCUSDT",)
        and sets.public_trade_persist_symbols == ("BTCUSDT",)
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())