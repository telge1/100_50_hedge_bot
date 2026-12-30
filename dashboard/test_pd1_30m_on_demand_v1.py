"""30m PD1 on-demand landscape (read-only CH + engine)."""

from __future__ import annotations

import pytest

from pd1_landscape_viewer_v1.historical_window_v1 import LandscapeWindowError, build_landscape_window
from pd1_landscape_viewer_v1.on_demand_30mpd1_v1 import (
    ON_DEMAND_PIPELINE_LINE_ID,
    build_landscape_window_on_demand_30mpd1_v1,
)
from pd1_landscape_viewer_v1.window_response_cache_v1 import clear_cache_for_tests
from pd1_landscape_viewer_v1.window_service_v1 import get_landscape_window_response


@pytest.fixture(autouse=True)
def _clear_window_cache():
    clear_cache_for_tests()
    yield
    clear_cache_for_tests()


def test_rejects_30m_pd5_via_service():
    with pytest.raises(LandscapeWindowError) as ei:
        get_landscape_window_response(
            from_utc="2026-08-15T00:00:00Z",
            to_utc="2026-08-15T06:00:00Z",
            timeframe="30m",
            pool_detail=5,
            response_mode="exact_origin_v1",
        )
    assert ei.value.code == "INVALID_SCOPE"


def test_frozen_resolve_rejects_30m_publications():
    with pytest.raises(Exception):
        build_landscape_window(
            "2026-08-15T00:00:00Z",
            "2026-08-15T06:00:00Z",
            timeframe="30m",
            pool_detail=1,
        )


@pytest.mark.timeout(120)
def test_on_demand_30m_window_shape_and_ids():
    d = build_landscape_window_on_demand_30mpd1_v1(
        "2026-08-15T06:00:00Z",
        "2026-08-15T18:00:00Z",
        compute_mode="exact_origin_v1",
    )
    prov = d["provenance"]
    assert prov["pipeline_line_id"] == ON_DEMAND_PIPELINE_LINE_ID
    assert prov["timeframe"] == "30m"
    assert prov["pool_detail"] == 1
    assert prov["strict_complete_buckets"] is True
    assert prov["membership_slot_minutes"] == 30
    assert prov["lifetime_builder_version"].endswith("lifetime_v2")
    for pl in d["pools"]:
        assert pl["pool_id"].startswith("lldv2:DOGEUSDT:30m:")
        assert ":5m:" not in pl["pool_id"]
        assert ":1h:" not in pl["pool_id"]


@pytest.mark.timeout(120)
def test_30m_service_cache_hit_parity():
    args = dict(
        from_utc="2026-08-15T06:00:00Z",
        to_utc="2026-08-15T18:00:00Z",
        timeframe="30m",
        pool_detail=1,
        response_mode="exact_origin_v1",
    )
    cold = get_landscape_window_response(**args)
    warm = get_landscape_window_response(**args)
    assert cold.get("response_cache", {}).get("hit") is False
    assert warm.get("response_cache", {}).get("hit") is True
    assert len(cold.get("pools") or []) == len(warm.get("pools") or [])
