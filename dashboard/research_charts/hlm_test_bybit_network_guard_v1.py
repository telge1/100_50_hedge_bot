"""Fail-closed: block accidental Bybit mainnet/testnet HTTP during pytest HLM isolation."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse


class HlmTestBybitNetworkLeakBlocked(RuntimeError):
    """Outbound Bybit API call attempted without full fake transport."""


_BYBIT_HOSTS = frozenset({"api.bybit.com", "api-testnet.bybit.com"})


def _url_targets_bybit(url: str) -> bool:
    try:
        host = (urlparse(str(url)).hostname or "").lower()
    except Exception:
        return "bybit.com" in str(url).lower()
    return host in _BYBIT_HOSTS or host.endswith(".bybit.com")


def install_hlm_test_bybit_network_guard(monkeypatch: Any) -> None:
    """Monkeypatch ``requests.Session.request`` to reject Bybit API hosts."""
    if os.environ.get("HLM_TEST_ALLOW_REAL_BYBIT_NETWORK", "").strip() == "1":
        return
    if os.environ.get("HLM_TEST_ISOLATION_ACTIVE", "").strip() != "1":
        return

    import requests

    original = requests.Session.request

    def _guarded_request(self, method, url, *args, **kwargs):  # type: ignore[no-untyped-def]
        if _url_targets_bybit(str(url)):
            raise HlmTestBybitNetworkLeakBlocked(
                f"pytest blocked live Bybit HTTP {method} {url} "
                "(patch fake OM loaders; set HLM_TEST_ALLOW_REAL_BYBIT_NETWORK=1 only for explicit net tests)"
            )
        return original(self, method, url, *args, **kwargs)

    monkeypatch.setattr(requests.Session, "request", _guarded_request)