"""4h PD1 on-demand landscape (read-only CH + engine)."""

from __future__ import annotations

import pytest

from pd1_landscape_viewer_v1.historical_window_v1 import LandscapeWindowError
from pd1_landscape_viewer_v1.on_demand_4hpd1_v1 import (
    ON_DEMAND_PIPELINE_LINE_ID,
    build_landscape_window_on_demand_4hpd1_v1,
)
from pd1_landscape_viewer_v1.window_response_cache_v1 import clear_cache_for_tests
from pd1_landscape_viewer_v1.window_service_v1 import get_landscape_window_response


@pytest.fixture(autouse=True)
def _clear_window_cache():
    clear_cache_for_tests()
    yield
    clear_cache_for_tests()


def test_rejects_4h_pd5_via_service():
    with pytest.raises(LandscapeWindowError) as ei:
        get_landscape_window_response(
            from_utc="2026-08-15T00:00:00Z",
            to_utc="2026-08-15T12:00:00Z",
            timeframe="4h",
            pool_detail=5,
            response_mode="exact_origin_v1",
        )
    assert ei.value.code == "INVALID_SCOPE"


@pytest.mark.timeout(180)
def test_on_demand_4h_window_shape_and_ids():
    d = build_landscape_window_on_demand_4hpd1_v1(
        "2026-08-15T08:00:00Z",
        "2026-08-16T20:00:00Z",
        compute_mode="exact_origin_v1",
    )
    prov = d["provenance"]
    assert prov["pipeline_line_id"] == ON_DEMAND_PIPELINE_LINE_ID
    assert prov["timeframe"] == "4h"
    assert prov["pool_detail"] == 1
    assert prov["membership_slot_minutes"] == 240
    for pl in d["pools"]:
        assert pl["pool_id"].startswith("lldv2:DOGEUSDT:4h:")
        assert ":5m:" not in pl["pool_id"]


@pytest.mark.timeout(180)
def test_future_vis_to_clamped_for_4h():
    from pd1_landscape_viewer_v1.on_demand_ch1m_pd1_v1 import _ch_symbol_bounds, _iso

    _, hi = _ch_symbol_bounds()
    d = build_landscape_window_on_demand_4hpd1_v1(
        "2026-11-12T00:00:00Z",
        _iso(hi),
        compute_mode="exact_origin_v1",
    )
    assert d["window"]["to_utc"] == _iso(hi)
    assert len(d.get("pools") or []) >= 0
