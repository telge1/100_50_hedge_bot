"""P1B — 2s LastPrice max age for REAL Cancel/Replace."""

from __future__ import annotations

import time
from decimal import Decimal

from research_charts.hlm_live_cr_safety_v1 import validate_trigger_for_write
from research_charts.hlm_live_price_snapshot_v1 import (
    REAL_CR_LAST_PRICE_MAX_AGE_SEC,
    LivePriceSnapshot,
    fetch_live_price_for_real_cr,
)


def test_real_cr_max_age_constant():
    assert REAL_CR_LAST_PRICE_MAX_AGE_SEC == 2.0


def test_stale_after_2s_blocks_real_cr():
    prices = LivePriceSnapshot(
        symbol="DOGEUSDT",
        last_price=Decimal("0.11"),
        mark_price=Decimal("0.10"),
        source="test",
        fetched_at=time.time() - 2.5,
        max_age_sec=REAL_CR_LAST_PRICE_MAX_AGE_SEC,
    )
    block = validate_trigger_for_write(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=prices,
    )
    assert block and block.get("error") == "stale_or_missing_last_price"


def test_fresh_within_2s_allows_prepare():
    prices = LivePriceSnapshot(
        symbol="DOGEUSDT",
        last_price=Decimal("0.11"),
        mark_price=None,
        source="test",
        fetched_at=time.time() - 0.5,
        max_age_sec=REAL_CR_LAST_PRICE_MAX_AGE_SEC,
    )
    assert (
        validate_trigger_for_write(
            trigger_price=Decimal("0.09"),
            trigger_direction="down",
            trigger_by="LastPrice",
            prices=prices,
        )
        is None
    )


def test_fetch_real_cr_sets_max_age(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_linear_last_price_public",
        lambda sym: Decimal("0.12"),
    )

    snap = fetch_live_price_for_real_cr("DOGEUSDT")
    assert snap.max_age_sec == 2.0
    assert snap.fresh_last_price() == Decimal("0.12")