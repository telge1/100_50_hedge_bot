"""Pytest bootstrap for research_charts (TRP on sys.path)."""

import os

import pytest

from research_charts.trp_import import ensure_trp_on_path

ensure_trp_on_path()

_CANONICAL_POOLS = "/home/telgenbuescher/projects/orders_hlm_dev"


@pytest.fixture(autouse=True)
def _hlm_test_state_isolation(monkeypatch, tmp_path):
    """Route HLM REAL/preview/sim/audit stores to tmp_path (fail-closed on prod writes)."""
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path / "hlm_state")
    from research_charts.hlm_test_bybit_network_guard_v1 import install_hlm_test_bybit_network_guard

    install_hlm_test_bybit_network_guard(monkeypatch)
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        "DOGEUSDT",
        {
            "symbol": "DOGEUSDT",
            "tick_size": "0.00001",
            "qty_step": "1",
            "min_order_qty": "1",
            "price_scale": 5,
        },
    )
    yield
    try:
        clear_instrument_cache_for_tests()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _hlm_dev_test_runtime(monkeypatch):
    """Stable HLM dev imports: canonical pools root + isolated sim lab dir hook."""
    import research_charts.hlm_manual_sim_lab_v1 as lab
    from research_charts import hlm_dev_runtime_v1 as hlm_dev

    if os.environ.get("HLM_DEV_MODE", "").strip() == "1":
        monkeypatch.setenv("HLM_DEV_POOLS_ROOT", _CANONICAL_POOLS)
        hlm_dev.warm_canonical_hlm_imports()
    if os.environ.get("HLM_SIM_ENABLED", "").strip() == "1":
        monkeypatch.setenv("HLM_CANONICAL_POOLS_ROOT", _CANONICAL_POOLS)
        try:
            hlm_dev.warm_canonical_hlm_imports()
        except Exception:
            pass
    lab._LAB_DIR_FN = None
    yield
    lab._LAB_DIR_FN = None
