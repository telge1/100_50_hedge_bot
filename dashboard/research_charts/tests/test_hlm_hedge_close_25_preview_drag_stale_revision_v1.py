"""hedge_close_25 preview drag — stale revision rejection (matches production 200+400 pattern)."""

from __future__ import annotations

import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir  # noqa: E402
from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


@pytest.fixture
def stale_drag_env(monkeypatch, tmp_path):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)

    def _price_snap(sym: str) -> LivePriceSnapshot:
        return LivePriceSnapshot(
            symbol=sym.upper(),
            last_price=Decimal("0.04910"),
            mark_price=Decimal("0.04910"),
            source="test",
            fetched_at=time.time(),
        )

    for mod in (
        "research_charts.hlm_live_price_snapshot_v1",
        "research_charts.hlm_live_preview_drag_v1",
    ):
        monkeypatch.setattr(f"{mod}.fetch_live_price_snapshot", _price_snap)

    ws = reset_workspace_for_tests()
    sym = "DOGEUSDT"
    ids: dict[str, str] = {}

    def _hline(action: str, price: float) -> str:
        d = ws._trp["make_hline"](symbol=sym, price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(
            ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction="down", drawing_lane="live"
        )
        ws.persist_drawings()
        ids[action] = d.drawing_id
        return d.drawing_id

    _hline("hedge_open_50", 0.04863)
    _hline("hedge_close_25", 0.04773)
    _hline("re_hedge_50", 0.04712)
    live_prepare(
        ws,
        {
            "symbol": sym,
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04900",
        },
    )
    live_sid = setup_id_for_symbol(sym) + "-live"
    return {"ws": ws, "sym": sym, "live_sid": live_sid, "ids": ids}


def test_close_25_second_drag_stale_revision_raises(stale_drag_env):
    ws = stale_drag_env["ws"]
    sym = stale_drag_env["sym"]
    ids = stale_drag_env["ids"]
    preview = load_preview(sym, stale_drag_env["live_sid"], root=resolve_live_preview_dir())
    rev = int(preview["revision"])
    ok = live_drag(
        ws,
        {
            "symbol": sym,
            "sim_drawing_id": ids["hedge_close_25"],
            "trigger_price": "0.04758",
            "revision": rev,
        },
    )
    assert ok["ok"] is True
    close_px = next(
        ln["trigger_price_exchange"]
        for ln in ok["preview"]["action_lines"]
        if ln["hedge_action"] == "hedge_close_25"
    )
    assert close_px == "0.04758"
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision"):
        live_drag(
            ws,
            {
                "symbol": sym,
                "sim_drawing_id": ids["hedge_close_25"],
                "trigger_price": "0.04750",
                "revision": rev,
            },
        )