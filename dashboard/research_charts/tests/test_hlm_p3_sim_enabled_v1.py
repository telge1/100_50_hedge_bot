"""HLM-INTEGRATION-P3 — HLM_SIM_ENABLED and MLB isolation guards."""

from __future__ import annotations

import pytest

from research_charts import hlm_dev_runtime_v1 as hlm_dev
from research_charts.hlm_drawing_ownership_v1 import drawing_blocks_mlb_exchange_sync
from research_charts.hlm_sim_gate_v1 import require_sim_mode
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError, build_hedge_metadata


def test_sim_mode_off_by_default(monkeypatch):
    monkeypatch.delenv("HLM_DEV_MODE", raising=False)
    monkeypatch.delenv("HLM_SIM_ENABLED", raising=False)
    assert hlm_dev.sim_mode_enabled() is False
    with pytest.raises(HlmHedgeValidationError):
        require_sim_mode()


def test_sim_mode_prod_flag(monkeypatch):
    monkeypatch.delenv("HLM_DEV_MODE", raising=False)
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    assert hlm_dev.sim_mode_enabled() is True
    require_sim_mode()


def test_invalid_sim_flag_fail_closed(monkeypatch):
    monkeypatch.delenv("HLM_DEV_MODE", raising=False)
    monkeypatch.setenv("HLM_SIM_ENABLED", "yes")
    assert hlm_dev.sim_mode_enabled() is False


def test_hlm_metadata_blocks_mlb_sync():
    body = {
        "type": "drag",
        "mode": "move",
        "metadata": build_hedge_metadata(
            hedge_setup_id="hlm-doge",
            hedge_action="hedge_open_50",
            trigger_direction="down",
        ),
    }
    assert drawing_blocks_mlb_exchange_sync(body) is True


def test_plain_drag_allows_mlb_gate():
    body = {"type": "drag", "mode": "move", "metadata": {"role": "manual_long_box"}}
    assert drawing_blocks_mlb_exchange_sync(body) is False


def test_resolve_pools_root_unchanged_for_prod_sim(monkeypatch, tmp_path):
    monkeypatch.delenv("HLM_DEV_MODE", raising=False)
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    root = hlm_dev.resolve_pools_root()
    assert "pools+ob+delta_bot" in str(root)


def test_hlm_sim_data_subdir(monkeypatch, tmp_path):
    monkeypatch.delenv("HLM_DEV_MODE", raising=False)
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    monkeypatch.setenv("HLM_SIM_USER_DATA_DIR", str(tmp_path / "simstore"))
    p = hlm_dev.resolve_hlm_sim_data_dir(tmp_path / "user_data")
    assert p == (tmp_path / "simstore").resolve()