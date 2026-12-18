"""P1E — finalize modes and exchange bundle dedup."""

from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("HLM_LIVE_READINESS_MOCK", "1")

from research_charts.hlm_live_finalize_v1 import (  # noqa: E402
    FINALIZE_FULL,
    FINALIZE_LIGHT,
    FINALIZE_SYNC,
    finalize_preview_from_session,
)
from research_charts.hlm_live_exchange_bundle_v1 import fetch_exchange_bundle  # noqa: E402
from research_charts.hlm_live_readiness_v1 import build_readiness, refresh_preview_exchange_state  # noqa: E402


def _minimal_preview(sym: str = "DOGEUSDT") -> dict:
    return {
        "symbol": sym,
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "revision": 1,
        "strategy": {"planned_long_qty": "150"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "d-test",
                "live_line_ref": "L1",
                "trigger_price_exchange": "0.05",
                "trigger_direction": "down",
            }
        ],
        "readiness": build_readiness(symbol=sym, planned_long_qty=Decimal("150")),
    }


def test_finalize_light_no_bybit_calls():
    calls = {"n": 0}

    def _boom(*_a, **_k):
        calls["n"] += 1
        return {}

    preview = _minimal_preview()
    with patch("research_charts.hlm_live_exchange_bundle_v1.fetch_positions", side_effect=_boom):
        out = finalize_preview_from_session(None, preview, {}, FINALIZE_LIGHT)
    assert out["mode"] == FINALIZE_LIGHT
    assert calls["n"] == 0


def test_finalize_sync_reuses_readiness_without_bundle_fetch():
    preview = _minimal_preview()
    with patch("research_charts.hlm_live_exchange_bundle_v1.fetch_exchange_bundle") as fb:
        finalize_preview_from_session(None, preview, {}, FINALIZE_SYNC)
        fb.assert_not_called()
    assert preview.get("order_state_matrix") is not None


def test_build_readiness_reuses_bundle():
    bundle = {
        "symbol": "DOGEUSDT",
        "positions": {"ok": True, "long": [], "short": []},
        "open_orders": {"ok": True, "orders": []},
        "wallet": {"ok": True, "result": {"list": []}},
        "instrument_meta": {"qty_step": "1", "min_order_qty": "1", "min_notional_value": "1"},
        "reference_price": Decimal("0.05"),
        "read_error": None,
    }
    with patch("research_charts.hlm_live_exchange_bundle_v1.fetch_positions") as fp:
        r = build_readiness(symbol="DOGEUSDT", planned_long_qty=Decimal("100"), exchange_bundle=bundle)
        fp.assert_not_called()
    assert r.get("data_source") in ("BYBIT_READONLY", "MOCK")