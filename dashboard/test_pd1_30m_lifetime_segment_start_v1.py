"""30m on-demand lifetimes: segment start on 30m DC (lifetime_v2)."""

from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from pd1_landscape_viewer_v1.historical_window_v1 import _causal_decision_close, _parse_utc
from pd1_landscape_viewer_v1.on_demand_30mpd1_v1 import build_landscape_window_on_demand_30mpd1_v1
from research_charts.short_pool_oracle_v1 import parse_decision_iso


@pytest.mark.timeout(120)
def test_30m_segment_starts_on_half_hour_dc():
    d = build_landscape_window_on_demand_30mpd1_v1(
        "2026-08-26T12:00:00Z",
        "2026-08-27T12:00:00Z",
        compute_mode="exact_origin_v1",
    )
    violations = []
    for pl in d.get("pools") or []:
        for seg in pl.get("segments") or []:
            s0 = parse_decision_iso(seg[0])
            dc = _causal_decision_close(s0, 30)
            if dc != s0:
                violations.append((pl["pool_id"], "dc_misalign", seg[0]))
    assert not violations, violations[:5]


@pytest.mark.timeout(120)
def test_first_segment_not_before_known_at_for_lowers():
    d = build_landscape_window_on_demand_30mpd1_v1(
        "2026-08-26T00:00:00Z",
        "2026-08-27T00:00:00Z",
        compute_mode="exact_origin_v1",
    )
    for pl in d.get("pools") or []:
        if pl.get("side") != "lower" or not pl.get("known_at"):
            continue
        birth = parse_decision_iso(str(pl["known_at"]))
        for seg in pl.get("segments") or []:
            s0 = parse_decision_iso(seg[0])
            assert s0 >= birth, (pl["pool_id"], seg, pl["known_at"])
