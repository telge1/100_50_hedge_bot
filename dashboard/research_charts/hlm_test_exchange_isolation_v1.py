"""Block live Bybit REST from pytest; install canonical fake exchange loaders."""

from __future__ import annotations

import os
from typing import Any

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager

_ORIG_BYBIT_GET = BybitOrderManager._get
_ORIG_BYBIT_POST = BybitOrderManager._post


class LiveBybitNetworkForbidden(RuntimeError):
    """Raised when a test would reach an unmocked Bybit HTTP endpoint."""


def install_bybit_network_guard(monkeypatch: Any | None = None) -> None:
    """Fail closed on BybitOrderManager HTTP if HLM_TEST_ISOLATION_ACTIVE=1."""

    def _guarded_get(self, path, params=None, timeout=10, raise_on_retryable=True):
        if os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
            raise LiveBybitNetworkForbidden(f"unmocked Bybit GET {path}")
        return _ORIG_BYBIT_GET(self, path, params, timeout, raise_on_retryable)

    def _guarded_post(self, path, body, timeout=10, raise_on_retryable=True):
        if os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
            raise LiveBybitNetworkForbidden(f"unmocked Bybit POST {path}")
        return _ORIG_BYBIT_POST(self, path, body, timeout, raise_on_retryable)

    if monkeypatch is not None:
        monkeypatch.setattr(BybitOrderManager, "_get", _guarded_get)
        monkeypatch.setattr(BybitOrderManager, "_post", _guarded_post)
    else:
        BybitOrderManager._get = _guarded_get  # type: ignore[method-assign]
        BybitOrderManager._post = _guarded_post  # type: ignore[method-assign]


def install_test_isolated_fake_exchange(monkeypatch: Any):
    """P5 fake OM + canonical loaders + Bybit network guard."""
    from research_charts.scripts.hlm_p5_fake_exchange_v1 import install_p5_fake_exchange
    import research_charts.hlm_live_real_execution_v1 as ex_mod

    om = install_p5_fake_exchange(monkeypatch)
    monkeypatch.setattr(ex_mod, "_load_order_manager", lambda: om)
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    install_bybit_network_guard(monkeypatch)
    for key in list(os.environ):
        ku = key.upper()
        if ku.startswith("BYBIT_") or ku in ("API_KEY", "API_SECRET", "SECRET_KEY"):
            monkeypatch.delenv(key, raising=False)
    return om