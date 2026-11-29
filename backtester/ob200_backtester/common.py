"""Run the frozen baseline backtester with OB200 instead of the OB1000 archive.

Imports the baseline modules and replaces only their orderbook readers.
Signal times stay ``decision_ts``. Inside 2026-09-05 17:00Z through
2026-09-19 11:00Z the signal list is the stored baseline universe. Outside
that window the same Phase-A / Phase-B discovery is used, still at
``decision_ts`` (20 minutes after the impulse bar).
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SHORT = ROOT / "backtester" / "short"
_EXTRA = [
    "/home/telgenbuescher/projects/Signal_Generator_Ralf/signal_generator_stoch_waves/src",
    "/home/telgenbuescher/projects/orderbook_analyse/src",
    str(SHORT),
    str(SHORT / "dashboard"),
    str(ROOT),
]
for _p in reversed(_EXTRA):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ob200_backtester.ob200_ratio import ob200_ratio  # noqa: E402


def _ensure_package() -> None:
    pkg = sys.modules.get("ob200_backtester")
    if pkg is None or not hasattr(pkg, "__path__"):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "ob200_backtester",
            Path(__file__).resolve().parent / "__init__.py",
            submodule_search_locations=[str(Path(__file__).resolve().parent)],
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("Cannot load ob200_backtester")
        module = importlib.util.module_from_spec(spec)
        sys.modules["ob200_backtester"] = module
        spec.loader.exec_module(module)


_ensure_package()


def patch_orderbook_to_ob200() -> None:
    """Point baseline flow and failure reads at OB200. Baseline files stay unchanged."""
    import bot.forward_test.ob_live as ob_live
    from ob_microstructure_breakout_bot.exit_backtest import pool_bounce_backtest as short_bt
    from ob_microstructure_breakout_bot.exit_backtest import pool_bounce_long_backtest as long_bt

    long_bt._ob_ratio = ob200_ratio
    short_bt._ob_ratio = ob200_ratio
    ob_live.sample_ob1000_ratio = ob200_ratio


def _parse_utc(value: str) -> datetime:
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def load_universe(symbol: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Baseline stored signals in their window, plus discovered signals outside it."""
    from ob_microstructure_breakout_bot.calibration.discover_fakeouts import run_phase_b
    from ob_microstructure_breakout_bot.calibration.discover_strong_breakouts import run_phase_a
    from ob_microstructure_breakout_bot.exit_backtest.run_full_history_cluster_calibration import (
        SCAN_FROM,
        SCAN_TO,
    )
    from ob_microstructure_breakout_bot.exit_backtest.run_longs import (
        _dedupe_same_timestamp,
        load_full_history_longs,
    )

    events = SHORT / "ob_microstructure_breakout_bot" / "calibration" / "events"
    stored = load_full_history_longs(
        symbol=symbol,
        scanner_path=events / "DOGEUSDT_backtest_legacy_vs_calibrated.json",
        strong_path=events / "DOGEUSDT_strong_breakouts_phase_a.json",
        fakeout_path=events / "DOGEUSDT_fakeouts_phase_b.json",
    )
    rows: list[dict[str, Any]] = []
    for row in stored:
        ts = _parse_utc(str(row["decision_ts"]))
        if start <= ts < end:
            rows.append(row)
    print(f"stored baseline signals in window={len(rows)}", flush=True)

    def _outside(ev: Any) -> bool:
        ts = ev.decision_ts
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts = ts.astimezone(timezone.utc)
        if not (start <= ts < end):
            return False
        return ts < SCAN_FROM or ts > SCAN_TO

    strong = [
        ev
        for ev in run_phase_a(symbol, start, end, fetch_ob=False)
        if ev.direction == "long" and _outside(ev)
    ]
    rows.extend(
        {
            "source": "strong_breakout",
            "decision_ts": ev.decision_ts.isoformat(),
            "tier": "phase_a_strong",
        }
        for ev in strong
    )
    print(f"discovered strong outside baseline window={len(strong)}", flush=True)
    fake = [
        ev
        for ev in run_phase_b(symbol, start, end, fetch_ob=False)
        if ev.direction == "long" and _outside(ev)
    ]
    rows.extend(
        {
            "source": "fakeout",
            "decision_ts": ev.decision_ts.isoformat(),
            "tier": "phase_b_fakeout",
        }
        for ev in fake
    )
    print(f"discovered fakeout outside baseline window={len(fake)}", flush=True)
    return _dedupe_same_timestamp(rows)
