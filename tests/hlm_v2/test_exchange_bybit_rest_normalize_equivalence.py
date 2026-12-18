"""Independent normalization oracle vs legacy parsers (same raw inputs)."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.exchange.bybit.rest.normalize import (
    normalize_instrument_from_list_item,
    normalize_position_row,
    split_position_rows,
)

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_bybit_readonly_v1 import _normalize_position_row as legacy_normalize_position_row  # noqa: E402


@pytest.fixture
def instrument_item() -> dict:
    return json.loads((_FIX / "dogeusdt_instrument_item.json").read_text(encoding="utf-8"))


@pytest.fixture
def position_rows() -> list:
    return json.loads((_FIX / "position_long_short_rows.json").read_text(encoding="utf-8"))


def test_position_row_matches_legacy_oracle(position_rows: list) -> None:
    for raw in position_rows:
        v2 = normalize_position_row(raw)
        leg = legacy_normalize_position_row(raw)
        assert v2.to_legacy_row() == leg


def test_split_positions_matches_legacy_fetch_shape(position_rows: list) -> None:
    long_legs, short_legs = split_position_rows(position_rows, symbol="DOGEUSDT")
    assert len(long_legs) == 1
    assert len(short_legs) == 1
    assert Decimal(long_legs[0].size) == Decimal("400")
    assert Decimal(short_legs[0].size) == Decimal("200")


def test_instrument_meta_precision_fields(instrument_item: dict) -> None:
    meta = normalize_instrument_from_list_item(instrument_item, symbol="DOGEUSDT")
    assert meta is not None
    assert meta.tick_size == "0.00001"
    assert meta.qty_step == "1"
    assert meta.min_notional_value == "5"
    assert meta.price_scale == 5


def test_invalid_instrument_missing_tick(instrument_item: dict) -> None:
    bad = dict(instrument_item)
    bad["priceFilter"] = {}
    assert normalize_instrument_from_list_item(bad, symbol="DOGEUSDT") is None