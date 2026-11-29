from decimal import Decimal

from research_charts.orderflow_price_impact_v1 import (
    MIN_ABS_DELTA_USDT,
    MIN_TOTAL_USDT,
    compute_opi_metrics,
)


def test_opi_total_formula():
    m = compute_opi_metrics(
        price_change_pct=Decimal("2"),
        buy_usdt=Decimal("600000"),
        sell_usdt=Decimal("400000"),
        delta_usdt=Decimal("200000"),
        total_usdt=Decimal("1000000"),
    )
    assert m["opi_total"] == "2.0000"
    assert m["price_change_pct"] == "2.0000"
    assert m["quality_total"] == "ok"


def test_low_volume_masks_opi_total():
    m = compute_opi_metrics(
        price_change_pct=Decimal("1"),
        buy_usdt=Decimal("100"),
        sell_usdt=Decimal("100"),
        delta_usdt=Decimal("0"),
        total_usdt=Decimal("200"),
    )
    assert m["opi_total"] is None
    assert m["quality_total"] == "low_volume"


def test_low_delta_masks_opi_delta():
    m = compute_opi_metrics(
        price_change_pct=Decimal("1"),
        buy_usdt=Decimal("60000"),
        sell_usdt=Decimal("59900"),
        delta_usdt=Decimal("100"),
        total_usdt=Decimal("119900"),
    )
    assert m["opi_delta"] is None
    assert m["quality_delta"] == "low_delta"
    assert m["quality_total"] == "ok"
    assert m["opi_total"] is not None


def test_threshold_constants():
    assert MIN_TOTAL_USDT == Decimal("10000")
    assert MIN_ABS_DELTA_USDT == Decimal("1000")