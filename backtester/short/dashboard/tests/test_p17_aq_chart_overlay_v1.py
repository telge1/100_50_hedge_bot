"""BT-P17AQ — P17 executed + August diagnostic chart overlays."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

DASH = Path(__file__).resolve().parents[1]
if str(DASH) not in sys.path:
    sys.path.insert(0, str(DASH))


@pytest.fixture
def pools_root() -> Path:
    root = Path(__file__).resolve().parents[4]
    os.environ["POOLS_OB_DELTA_BOT_ROOT"] = str(root)
    return root


def test_p17aq_executed_trade_count(pools_root: Path) -> None:
    from research_charts.ema59_p17_aq_chart_overlay_v1 import load_executed_trades

    trades = load_executed_trades(pools_root)
    assert len(trades) == 11
    assert sum(1 for t in trades if t.get("month") == "2026-06") == 4
    assert sum(1 for t in trades if t.get("month") == "2026-07") == 3
    assert sum(1 for t in trades if t.get("month") == "2026-08") == 4


def test_p17aq_august_categories_match_p17ap(pools_root: Path) -> None:
    from research_charts.ema59_p17_aq_chart_overlay_v1 import august_category_counts

    counts = august_category_counts(pools_root)
    assert counts["REJECTED_SL"] == 38
    assert counts["REJECTED_UPPER"] == 15
    assert counts["BLOCKED_SINGLE_ENTRY"] == 1
    assert counts["DIAGNOSTIC_PASS"] == 4
    assert sum(counts.values()) == 58


def test_p17aq_duplicate_skip_when_executed_visible(pools_root: Path) -> None:
    from research_charts.ema59_p17_aq_chart_overlay_v1 import build_august_marker_specs

    all_mk = build_august_marker_specs(pools_root, skip_duplicate_with_executed=False)
    skip_mk = build_august_marker_specs(pools_root, skip_duplicate_with_executed=True)
    assert len(all_mk) == 58
    assert len(skip_mk) == 54


def test_p17aq_csv_and_catalog(pools_root: Path) -> None:
    from research_charts.ema59_p17_aq_chart_overlay_v1 import (
        build_signal_catalog,
        write_csv_exports,
    )

    paths = write_csv_exports(pools_root)
    assert (pools_root / paths["executed_csv"]).is_file()
    assert (pools_root / paths["august_csv"]).is_file()
    cat = build_signal_catalog(pools_root)
    assert cat["executed_count"] == 11
    assert cat["august_count"] == 58


def test_p17aq_workspace_layers(pools_root: Path) -> None:
    from research_charts.workspace_session import ResearchWorkspace

    ws = ResearchWorkspace()
    snap = ws.set_p17aq_executed_overlay(True, "DOGEUSDT")
    assert snap["p17aq"]["loaded_executed_positions"] == 11
    assert snap["p17aq"]["loaded_executed_markers"] == 11
    snap2 = ws.set_p17aq_august_diagnostic_overlay(True, "DOGEUSDT")
    assert snap2["p17aq"]["loaded_august_markers"] == 54
    ws.set_p17aq_executed_overlay(False, "DOGEUSDT")
    snap3 = ws.set_p17aq_august_diagnostic_overlay(True, "DOGEUSDT")
    assert snap3["p17aq"]["loaded_august_markers"] == 58
    ws.set_p17aq_august_diagnostic_overlay(False, "DOGEUSDT")
