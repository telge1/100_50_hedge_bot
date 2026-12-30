"""30m lower D2 causality: no API D2 before pools_as_of truth."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pd1_landscape_viewer_v1.historical_window_v1 import _causal_decision_close, _parse_utc
from pd1_landscape_viewer_v1.on_demand_30mpd1_v1 import (
    SLOT_MINUTES,
    _active_members_at,
    build_landscape_window_on_demand_30mpd1_v1,
)
from test_pd1_1h_d2_causality_forensic_v1 import (
    api_pool_active_at_iso,
    d2_bands_at_dc,
)

Y_LO, Y_HI = 0.06, 0.12


def _iter_slot_dcs(t0: datetime, t1: datetime, slot_min: int) -> list[datetime]:
    out: list[datetime] = []
    t = _causal_decision_close(t0, slot_min)
    end = _causal_decision_close(t1, slot_min)
    while t <= end:
        out.append(t)
        t += timedelta(minutes=slot_min)
    return out
VIS_FROM = "2026-08-26T00:00:00Z"
VIS_TO = "2026-08-28T00:00:00Z"


@pytest.fixture(scope="module")
def raw_30m_pools():
    vis_from = _parse_utc(VIS_FROM)
    vis_to = _parse_utc(VIS_TO)
    candles_scope = vis_from
    from pd1_landscape_viewer_v1.on_demand_ch1m_pd1_v1 import SCOPE_30M_PD1, _load_engine_candles

    ensure = __import__("research_charts.trp_import", fromlist=["ensure_trp_on_path"]).ensure_trp_on_path
    ensure()
    from indicators.live_micro_lld_v2.engine import run_live_micro_lld_v2
    from research_charts.live_micro_lld_v2_ch_test.identity import build_live_micro_lld_v2_config

    candles, _ = _load_engine_candles(SCOPE_30M_PD1, vis_from, vis_to)
    cfg = build_live_micro_lld_v2_config(1)
    result = run_live_micro_lld_v2(candles, cfg)
    return [p.to_dict() for p in result.pools]


@pytest.mark.timeout(300)
def test_30m_no_api_d2_without_recon(raw_30m_pools):
    payload = build_landscape_window_on_demand_30mpd1_v1(VIS_FROM, VIS_TO)
    api_pools = payload["pools"]
    vis_from = _parse_utc(VIS_FROM)
    vis_to = _parse_utc(VIS_TO)
    lookahead = []
    for dc in _iter_slot_dcs(vis_from - timedelta(hours=48), vis_to, SLOT_MINUTES):
        members = _active_members_at(raw_30m_pools, dc)
        recon_any = any(b["depth"] >= 2 for b in d2_bands_at_dc(members, Y_LO, Y_HI))
        api_active = [
            pl for pl in api_pools if pl.get("side") == "lower" and api_pool_active_at_iso(pl, dc)
        ]
        api_any = any(b["depth"] >= 2 for b in d2_bands_at_dc(api_active, Y_LO, Y_HI))
        if api_any and not recon_any:
            lookahead.append(dc.isoformat())
    assert not lookahead, lookahead[:5]
