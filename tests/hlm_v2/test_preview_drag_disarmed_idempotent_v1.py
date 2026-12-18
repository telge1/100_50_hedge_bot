"""DISARMED preview drag idempotent no-op + epoch guard (non-browser)."""

from __future__ import annotations

import pytest

pytest.skip(
    "HLM_V2_CHART_BASELINE_RESTORE_DEC16_DEACTIVATED: Phase A idempotent DISARMED drag not in Dec 15 baseline",
    allow_module_level=True,
)

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2] / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT))

from hlm.preview import SYNC_SYNCED  # noqa: E402

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_drag_v1 import (  # noqa: E402
    EXCHANGE_FOLLOWUP_LIGHT_REFRESH,
    preview_drag_update_price,
)
from research_charts.hlm_live_store_v1 import save_preview  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture(autouse=True)
def _prime_instrument_meta():
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)


@pytest.fixture
def drag_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_DASHBOARD_CHART_API_INTEGRATION", "1")
    pools = tmp_path / "pools"
    pools.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(pools))
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "preview_root": preview}


def _disarmed_preview(*, drawing_id: str, price: str, revision: int = 3, primary_side: str = "long") -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": "hlm-dogeusdt-test-live",
        "preview_id": "hlm-prev-disarmed",
        "setup_reset_epoch": "epoch-1",
        "revision": revision,
        "primary_side": primary_side,
        "live_armed": False,
        "status": "PREVIEW",
        "sync_state": {"status": SYNC_SYNCED},
        "strategy": {
            "planned_long_qty": "400",
            "entry_type": "Market",
            "close_rest_offset_pct": "0.3",
        },
        "action_lines": [
            {
                "live_line_ref": "ll-test-tp",
                "sim_drawing_id": drawing_id,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": price,
                "trigger_price_raw": price,
                "exchange_status": "DRAFT",
            }
        ],
    }


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_disarmed_drag_idempotent_unchanged_price(drag_env, primary_side, monkeypatch):
    ws = drag_env["ws"]
    root = drag_env["preview_root"]
    saves: list[int] = []

    from research_charts.hlm_live_store_v1 import save_preview as _real_save

    def _count_save(preview, **kwargs):
        saves.append(int(preview.get("revision") or 0))
        return _real_save(preview, **kwargs)

    monkeypatch.setattr("research_charts.hlm_live_preview_drag_v1.save_preview", _count_save)
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.fetch_live_price_snapshot",
        lambda sym: type("P", (), {"last_price": None})(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.assert_live_execution_locked",
        lambda: None,
    )

    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04331"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    preview = _disarmed_preview(drawing_id=d.drawing_id, price="0.04331", primary_side=primary_side)
    save_preview(preview, root=root)
    rev_before = int(preview["revision"])
    out = preview_drag_update_price(
        ws,
        preview,
        {
            "symbol": _SYM,
            "sim_drawing_id": d.drawing_id,
            "trigger_price": "0.04331",
            "revision": rev_before,
            "hedge_action": "hedge_close_25",
            "chart_drag_start_price": "0.04335",
            "setup_reset_epoch": "epoch-1",
        },
        preview_root=root,
    )
    assert out.get("ok") is True
    assert out.get("idempotent") is True
    assert saves == []
    assert int(preview.get("revision") or 0) == rev_before
    assert preview.get("last_drag_at") is None
    assert out.get("exchange_followup") in (
        EXCHANGE_FOLLOWUP_LIGHT_REFRESH,
        "canonical_full",
    )