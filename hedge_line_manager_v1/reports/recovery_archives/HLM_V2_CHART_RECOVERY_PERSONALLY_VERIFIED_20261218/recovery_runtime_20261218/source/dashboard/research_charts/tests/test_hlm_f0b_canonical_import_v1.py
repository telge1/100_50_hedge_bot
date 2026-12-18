"""HLM-F0B canonical research import path (dashboard/research must not shadow orders_hlm_dev)."""

from __future__ import annotations

import importlib
import sys

import pytest

from research_charts import hlm_dev_runtime_v1 as hlm_dev


@pytest.fixture
def dev_pools(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", "/home/telgenbuescher/projects/orders_hlm_dev")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    yield


def test_price_tick_file_loader_no_full_package(dev_pools):
    mod = hlm_dev.canonical_price_tick_module()
    assert mod.round_price_to_tick(0.057913, 0.00001) == 0.05791


def test_spread_research_shadow_bypassed_by_import_scope(dev_pools):
    root_repo = str(__import__("pathlib").Path(__file__).resolve().parents[3])
    while root_repo in sys.path:
        sys.path.remove(root_repo)
    sys.path.insert(0, root_repo)
    import research  # noqa: F401 — wrong tree

    assert "orders_hlm_dev" not in str(getattr(research, "__file__", ""))
    root = hlm_dev.resolve_pools_root().resolve()
    with hlm_dev.canonical_research_import_scope():
        mod = importlib.import_module(
            "research.manual_long_box_live_sync_v1.order_settings.price_tick"
        )
        assert mod.round_price_to_tick(0.057913, 0.00001) == 0.05791
        r = importlib.import_module("research")
        rf = str(getattr(r, "__file__", "") or "")
        assert rf == "" or str(root) in rf