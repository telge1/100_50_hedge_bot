from __future__ import annotations

import os
from pathlib import Path

import pytest


def test_dev_mode_requires_pools_root(monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    from importlib import reload

    import research_charts.hlm_dev_runtime_v1 as hlm

    reload(hlm)
    monkeypatch.delenv("HLM_DEV_POOLS_ROOT", raising=False)
    with pytest.raises(RuntimeError, match="HLM_DEV_POOLS_ROOT"):
        hlm.resolve_pools_root()


def test_dev_mode_resolves_orders_worktree(monkeypatch, tmp_path):
    from importlib import reload

    orders = Path("/home/telgenbuescher/projects/orders_hlm_dev")
    if not orders.is_dir():
        pytest.skip("orders_hlm_dev worktree missing")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(orders))
    import research_charts.hlm_dev_runtime_v1 as hlm

    reload(hlm)
    assert hlm.resolve_pools_root() == orders.resolve()


def test_orders_sandbox_blocks_enabled_flag(monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    from importlib import reload

    import research_charts.hlm_dev_runtime_v1 as hlm

    reload(hlm)
    monkeypatch.setenv("HLM_DEV_ORDERS_ENABLED", "1")
    with pytest.raises(RuntimeError, match="forbidden"):
        hlm.assert_orders_sandbox()