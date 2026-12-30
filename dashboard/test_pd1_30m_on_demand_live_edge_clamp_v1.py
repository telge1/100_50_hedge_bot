"""30m on-demand live edge: vis_to beyond CH 1m hi is clamped, not rejected."""

from __future__ import annotations

from datetime import timedelta

import pytest

from pd1_landscape_viewer_v1.historical_window_v1 import LandscapeWindowError, _iso
from pd1_landscape_viewer_v1.on_demand_30mpd1_v1 import build_landscape_window_on_demand_30mpd1_v1
from pd1_landscape_viewer_v1.on_demand_ch1m_pd1_v1 import _ch_symbol_bounds
from pd1_landscape_viewer_v1.window_response_cache_v1 import clear_cache_for_tests


@pytest.fixture(autouse=True)
def _clear_window_cache():
    clear_cache_for_tests()
    yield
    clear_cache_for_tests()


@pytest.mark.timeout(180)
def test_future_vis_to_clamped_to_ch_hi_not_out_of_scope():
    _, hi = _ch_symbol_bounds()
    vis_from = hi - timedelta(hours=6)
    vis_to = hi + timedelta(hours=48)
    d = build_landscape_window_on_demand_30mpd1_v1(
        _iso(vis_from),
        _iso(vis_to),
        compute_mode="exact_origin_v1",
    )
    assert d["window"]["live_edge_clamped"] is True
    assert d["window"]["to_utc"] == _iso(hi)
    assert d["window"]["requested_to_utc"] == _iso(vis_to)
    assert len(d.get("pools") or []) >= 0


@pytest.mark.timeout(180)
def test_nov12_midnight_tile_shape_after_clamp():
    """72h tile starting at UTC midnight with padded browser to_utc must return 200."""
    _, hi = _ch_symbol_bounds()
    if hi.date().isoformat() < "2026-11-12":
        pytest.skip("CH coverage does not include 2026-11-12")
    d = build_landscape_window_on_demand_30mpd1_v1(
        "2026-11-12T00:00:00.000Z",
        "2026-11-14T23:55:00.000Z",
        compute_mode="exact_origin_v1",
    )
    assert d["provenance"]["pipeline_line_id"] == "on_demand_ch1m_30mpd1_v1"
    ends = []
    for p in d.get("pools") or []:
        for seg in p.get("segments") or []:
            ends.append(seg[1])
    post = [e for e in ends if e >= "2026-11-12T00:00:00Z"]
    assert post, "expected visible segments ending after 2026-11-12T00:00Z"


def test_wholly_future_window_still_rejected():
    _, hi = _ch_symbol_bounds()
    fr = hi + timedelta(hours=2)
    to = hi + timedelta(hours=4)
    with pytest.raises(LandscapeWindowError) as ei:
        build_landscape_window_on_demand_30mpd1_v1(_iso(fr), _iso(to))
    assert ei.value.code == "OUT_OF_SCOPE"
