"""BT-D12 latest_result loader tests."""

from __future__ import annotations

import json
import os

from research_charts.bt_d12_latest_backtester import load_latest_result


def test_load_bt_d9_import_latest():
    os.environ["POOLS_OB_DELTA_BOT_ROOT"] = "/home/telgenbuescher/projects/pools+ob+delta_bot"
    doc, bundle, summary, errs = load_latest_result(symbol="DOGEUSDT")
    assert not errs
    assert doc is not None
    assert len(doc.get("signals") or []) == 3
    assert len(bundle.get("records") or []) == 3
    assert summary.get("filled_trade_count") == 0
    for rec in bundle["records"]:
        assert rec.get("stop_loss_price_planned") is not None
        assert rec.get("take_profit_price_planned") is not None
        assert rec.get("entry_price_planned") is not None
