"""Direct Line Commit P1B — authority handoff, RESET epoch, persist guards."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick  # noqa: E402
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_TRIGGER_ALREADY_CROSSED  # noqa: E402
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot  # noqa: E402
from research_charts.hlm_live_setup_reset_state_v1 import record_setup_reset_state  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_prepared_local_drawing_mutation_v1 import (  # noqa: E402
    prepared_local_configured_price_authority_active,
)
from research_charts.tests.test_hlm_direct_line_commit_p1_v1 import (  # noqa: E402
    dlc_env,
    _drag,
    _triple_line_env,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402


_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


def test_configured_price_authority_stays_on_when_real_armed_before_start(dlc_env, monkeypatch):
    ctx = _triple_line_env(dlc_env)
    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.real_session_active", lambda *a, **k: False)
    assert prepared_local_configured_price_authority_active(preview) is True


def test_p1hfg_tick_uses_committed_preview_when_armed_stale_chart(dlc_env, monkeypatch, tmp_path):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.real_session_active", lambda *a, **k: False)

    ws = dlc_env["ws"]
    drawing = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.04700"), created_on_timeframe="5m")
    ws.drawings.add_drawing(drawing)
    ws.persist_drawings()
    ws.drawings.update_drawing(
        ws._trp["dc_replace"](
            ws.drawings.get_drawing(drawing.drawing_id),
            metadata={
                "hedge_action": "hedge_open_50",
                "drawing_id": drawing.drawing_id,
                "hedge_setup_id": "hlm-dogeusdt-baee881d-live",
            },
        )
    )
    ws.persist_drawings()

    sid = "hlm-dogeusdt-armed-live"
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "revision": 3,
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "live_line_ref": "ll-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04863",
                "sim_drawing_id": drawing.drawing_id,
                "exchange_status": "DRAFT",
            }
        ],
    }
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "real_session_active": False,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PREPARED"},
        "entry_submit_status": "ORDER_CONFIRMED",
    }

    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, body: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="TEST",
            variant="B",
            long_qty=Decimal("500"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("500"),
            open_orders=[],
            last_price=Decimal("0.04820"),
            mark_price=Decimal("0.04820"),
        ),
    )
    submit = MagicMock(return_value={"ok": True, "actual_exchange_writes": 1})
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id="hlm-dogeusdt-baee881d",
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("0")),
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0"},
        submit_hedge_fn=submit,
        chart_session=ws,
    )
    assert out["lifecycle"]["hedge_state"] == HEDGE_TRIGGER_ALREADY_CROSSED
    submit.assert_not_called()


def test_drag_rejects_stale_reset_epoch_after_reset(dlc_env, monkeypatch):
    ctx = _triple_line_env(dlc_env)
    epoch = ctx["reset"]["setup_reset_epoch"]
    record_setup_reset_state(
        "DOGEUSDT",
        dlc_env["sid"],
        setup_reset_epoch=epoch,
        reset_complete=True,
    )
    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    body = {
        "symbol": "DOGEUSDT",
        "live_setup_id": dlc_env["sid"],
        "sim_drawing_id": line["sim_drawing_id"],
        "live_line_ref": line.get("live_line_ref"),
        "hedge_action": "re_hedge_50",
        "trigger_price": "0.04735",
        "revision": int(preview["revision"]),
        "setup_reset_epoch": "stale-epoch-value",
    }
    with pytest.raises(HlmHedgeValidationError, match="stale setup_reset_epoch"):
        from research_charts.hlm_live_service_v1 import live_drag

        live_drag(dlc_env["ws"], body)


def test_save_preview_rejects_lost_update(dlc_env):
    ctx = _triple_line_env(dlc_env)
    sid = dlc_env["sid"]
    p = load_preview("DOGEUSDT", sid, root=dlc_env["preview_root"])
    stale = dict(p)
    stale["revision"] = int(p["revision"]) + 1
    save_preview(stale, root=dlc_env["preview_root"], expected_revision=int(p["revision"]))
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision on persist"):
        save_preview(
            {**stale, "revision": int(stale["revision"]) + 1},
            root=dlc_env["preview_root"],
            expected_revision=int(p["revision"]),
        )