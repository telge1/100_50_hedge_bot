"""BT-P16 — EMA59 current backtests catalog + P16 overlay."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture
def pools_root() -> Path:
    root = Path(__file__).resolve().parents[4]
    os.environ["POOLS_OB_DELTA_BOT_ROOT"] = str(root)
    return root


def test_catalog_includes_p16a_standard(pools_root: Path) -> None:
    from research_charts.ema59_6m_current_backtests_v1 import (
        DEFAULT_BACKTEST_ID,
        list_catalog,
    )

    cat = list_catalog()
    ids = [r["backtest_id"] for r in cat]
    assert DEFAULT_BACKTEST_ID == "ema59_6m_juli_p16a_min6"
    assert DEFAULT_BACKTEST_ID in ids
    assert "ema59_6m_juli_watch_p12" in ids
    assert "ema59_6m_juli_p13e_sl_fallback" in ids


def test_p16a_overlay_loads_seven_trades(pools_root: Path) -> None:
    from research_charts.ema59_6m_current_backtests_v1 import (
        DEFAULT_BACKTEST_ID,
        load_overlay_bundle,
    )

    bundle, errors = load_overlay_bundle(DEFAULT_BACKTEST_ID)
    assert not errors, errors
    assert bundle is not None
    assert len(bundle.get("records") or []) == 7
    assert len(bundle.get("position_specs") or []) == 7
    assert bundle.get("source") == "ema59_bt_p16a_6m_min6_origins_v1"
    meta = bundle["position_specs"][0]["metadata"]
    assert meta.get("min_touch_distinct_origins") == 6
    assert meta.get("trade_id")
    assert meta.get("cross_id")
