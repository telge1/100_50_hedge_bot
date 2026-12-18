"""Chart RESET SETUP routing via Central Chart Line Manager (backend parity)."""

from __future__ import annotations

import pytest

from hlm.chart.reset import CentralChartLineManagerReset, ChartResetGateSnapshot, ChartResetRequest
from hlm.chart.reset_policy import PRESERVED_STRATEGY_KEYS, extract_preserved_preferences
from hlm.chart.models import ChartSessionScope

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"


def _scope(**over) -> ChartSessionScope:
    base = dict(symbol=_SYM, live_setup_id=_LIVE, trade_generation=1, primary_side="long")
    base.update(over)
    return ChartSessionScope(**base)


def _gate_ok() -> ChartResetGateSnapshot:
    return ChartResetGateSnapshot(ok=True, blockers=())


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_reset_preserves_strategy_preferences_not_prices(primary_side: str):
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 43,
        "primary_side": primary_side,
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "close_rest_offset_pct": "0.3",
            "limit_price": "0.099",
        },
        "action_lines": [{"live_line_ref": "ll-1", "hedge_action": "hedge_open_50"}],
    }
    preserved = extract_preserved_preferences(
        preview, {"planned_long_qty": "500", "entry_type": "Limit", "close_rest_offset_pct": "+0.3"}
    )
    assert set(preserved.keys()) <= PRESERVED_STRATEGY_KEYS
    assert "limit_price" not in preserved
    reset = CentralChartLineManagerReset()
    out = reset.assess(
        ChartResetRequest(scope=_scope(primary_side=primary_side), mode="live_safe_setup", confirm=True, gate=_gate_ok(), body=preserved),
        preview=preview,
        session_doc=None,
    )
    assert out.ok and out.preview_discarded


def test_reset_blocked_without_confirm():
    out = CentralChartLineManagerReset().assess(
        ChartResetRequest(scope=_scope(), mode="live_safe_setup", confirm=False, gate=_gate_ok()),
        preview={"symbol": _SYM, "action_lines": []},
        session_doc=None,
    )
    assert not out.ok
    assert "reset_confirm_required" in out.blockers


def test_reset_blocked_in_flight_line():
    preview = {
        "action_lines": [{"exchange_status": "ACTIVE", "live_line_ref": "ll-x"}],
    }
    out = CentralChartLineManagerReset().assess(
        ChartResetRequest(scope=_scope(), mode="live_safe_setup", confirm=True, gate=_gate_ok()),
        preview=preview,
        session_doc=None,
    )
    assert not out.ok
    assert "preview:in_flight_action_line" in out.blockers


def test_reset_blocked_real_session_active():
    out = CentralChartLineManagerReset().assess(
        ChartResetRequest(scope=_scope(), mode="live_safe_setup", confirm=True, gate=_gate_ok()),
        preview={"action_lines": []},
        session_doc={"real_session_active": True},
    )
    assert not out.ok
    assert "session:real_session_active" in out.blockers


def test_reset_idempotent_when_preview_already_missing():
    out = CentralChartLineManagerReset().assess(
        ChartResetRequest(scope=_scope(), mode="live_safe_setup", confirm=True, gate=_gate_ok()),
        preview=None,
        session_doc=None,
    )
    assert out.ok and out.idempotent_noop


def test_reset_does_not_clear_session_order_map_in_assess():
    session = {"order_map": {"ll-1": {"order_id": "ex-1"}}, "accounting": {"long_qty": "100"}}
    out = CentralChartLineManagerReset().assess(
        ChartResetRequest(scope=_scope(), mode="live_safe_setup", confirm=True, gate=_gate_ok()),
        preview={"action_lines": []},
        session_doc=session,
    )
    assert out.ok
    assert session["order_map"]["ll-1"]["order_id"] == "ex-1"
    assert session["accounting"]["long_qty"] == "100"


def test_stale_preview_rehydrate_rejected_after_reset():
    reset = CentralChartLineManagerReset()
    stale = {
        "live_setup_id": _LIVE,
        "revision": 40,
        "action_lines": [{"live_line_ref": "old"}],
    }
    assert reset.reject_stale_preview_rehydrate(scope=_scope(), current_watermark=0, incoming_preview=stale) is not None


def test_fresh_preview_seed_empty_lines():
    reset = CentralChartLineManagerReset()
    seed = reset.build_fresh_preview_seed(
        scope=_scope(),
        preserved_preferences={"planned_long_qty": "500"},
        new_preview_id="hlm-prev-new",
    )
    assert seed["action_lines"] == []
    assert seed["order_plan"]["pending"] == []
    assert seed["strategy"]["planned_long_qty"] == "500"