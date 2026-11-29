"""3-month long bounce backtest. Baseline logic, OB200 order book."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ob200_backtester.common import (  # noqa: E402
    ROOT,
    _parse_utc,
    load_universe,
    patch_orderbook_to_ob200,
)
from ob_microstructure_breakout_bot.exit_backtest.pool_bounce_long_backtest import (  # noqa: E402
    analyze_signal_long_bounce_backtest,
    summarize_backtest,
)
from ob_microstructure_breakout_bot.exit_backtest.run_longs import (  # noqa: E402
    _collapse_duplicate_fills,
    _load_dotenv,
    _parse_ts,
)
from ob_microstructure_breakout_bot.exit_backtest.run_pool_bounce_long_backtest import (  # noqa: E402
    _entry_price,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Baseline long bounce backtest on OB200")
    parser.add_argument("--symbol", default="DOGEUSDT")
    parser.add_argument("--scan-from", default="2026-06-26T00:00:00Z")
    parser.add_argument("--scan-to", default="2026-09-26T00:00:00Z")
    parser.add_argument("--hold-hours", type=int, default=336)
    parser.add_argument("--max-ranks", type=int, default=2)
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT
        / "backtester"
        / "ob200_backtester"
        / "reports"
        / "doge_long_3m.json",
    )
    args = parser.parse_args(argv)

    _load_dotenv()
    patch_orderbook_to_ob200()
    symbol = args.symbol.upper().replace("/", "")
    start = _parse_utc(args.scan_from)
    end = _parse_utc(args.scan_to)
    signals_in = load_universe(symbol, start, end)
    print(
        f"universe=ob200_baseline n={len(signals_in)} side=long "
        f"window={start.isoformat()}..{end.isoformat()} regime=False",
        flush=True,
    )
    if not signals_in:
        raise SystemExit("No long signals in window")

    signals = []
    for i, row in enumerate(signals_in, 1):
        decision_ts = _parse_ts(str(row["decision_ts"]))
        print(
            f"[{i}/{len(signals_in)}] {decision_ts.isoformat()} [{row.get('source')}]",
            flush=True,
        )
        try:
            res = analyze_signal_long_bounce_backtest(
                symbol,
                decision_ts=decision_ts,
                entry_price=_entry_price(symbol, decision_ts),
                tier=str(row.get("tier") or ""),
                source=str(row.get("source") or ""),
                hold_hours=int(args.hold_hours),
                max_ranks=int(args.max_ranks),
            )
        except Exception as exc:  # noqa: BLE001
            res = {
                "decision_ts": decision_ts.isoformat(),
                "source": row.get("source"),
                "error": str(exc),
                "rows": [],
            }
            print(f"  ERROR: {exc}", flush=True)
        signals.append(res)

    _collapse_duplicate_fills(signals)
    summary = summarize_backtest(signals)
    payload = {
        "symbol": symbol,
        "universe": "ob200_baseline",
        "side": "long",
        "baseline_commit": "3a883fb",
        "ob_source": "orderbook_analysis.orderbook_features_1s_v2 ob200_v3 depth 200 bps5",
        "regime_filter": {"enabled": False},
        "scan_from": start.isoformat(),
        "scan_to": end.isoformat(),
        "hold_hours": int(args.hold_hours),
        "max_ranks": int(args.max_ranks),
        "summary": summary,
        "signals": signals,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(summary.get("overall"), indent=2), flush=True)
    print(f"wrote {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
