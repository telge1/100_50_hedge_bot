"""Wallet normalization equivalence vs legacy preflight/readiness parsers."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

from hlm.exchange.bybit.rest.normalize import (
    wallet_available_usdt_from_legacy_wallet,
    wallet_total_available_for_readiness,
)

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_live_preflight_v1 import _wallet_available_usdt  # noqa: E402


def _legacy_wallet_fixture(name: str) -> dict:
    return json.loads((_FIX / name).read_text(encoding="utf-8"))


def test_preflight_available_usdt_matches_legacy() -> None:
    wallet = _legacy_wallet_fixture("wallet_unified_usdt.json")
    legacy = _wallet_available_usdt(wallet)
    v2 = wallet_available_usdt_from_legacy_wallet(wallet)
    assert legacy == v2 == "99000.00"


def test_readiness_total_available_matches_copy() -> None:
    wallet = _legacy_wallet_fixture("wallet_unified_usdt.json")
    assert wallet_total_available_for_readiness(wallet) == Decimal("100000.25")


def test_coin_only_available_balance_fallback() -> None:
    wallet = {
        "ok": True,
        "result": {
            "list": [
                {
                    "coin": [
                        {
                            "coin": "USDT",
                            "availableBalance": "42.5",
                        }
                    ]
                }
            ]
        },
    }
    assert _wallet_available_usdt(wallet) == wallet_available_usdt_from_legacy_wallet(wallet) == "42.5"


def test_confirmed_zero_account_available() -> None:
    wallet = {
        "ok": True,
        "result": {"list": [{"totalAvailableBalance": "0", "coin": []}]},
    }
    assert wallet_total_available_for_readiness(wallet) == Decimal("0")


def test_missing_available_not_zero() -> None:
    wallet = {"ok": True, "result": {"list": [{"coin": [{"coin": "BTC", "walletBalance": "1"}]}]}}
    assert _wallet_available_usdt(wallet) is None