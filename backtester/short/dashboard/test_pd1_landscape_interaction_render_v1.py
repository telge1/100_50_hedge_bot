"""Phase 6XT — landscape interaction & crosshair (contract tests)."""

from __future__ import annotations

from pathlib import Path

REPLAY = (
    Path(__file__).resolve().parent
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import"
    / "phase6xt_7d_context/pd1_landscape_replay_viewer.js"
)


def test_interaction_render_contract():
    t = REPLAY.read_text(encoding="utf-8")
    assert 'REPLAY_GEN = "phase6xt_axis_density_render_v1"' in t
    assert "manualPriceY" in t
    assert "panPriceByDelta" in t
    assert "formatCrosshairUtc" in t
    assert "dragMode === \"pricePan\"" in t and "panPriceByDelta(dy)" in t
    assert 'if (dragMode === "time" && !manualPriceY) autoFitPriceY()' in t
    assert "formatCrosshairUtc(t)" in t
    assert "drawAsofMarkers" in t


def test_px_to_time_sim():
    """Deterministic px→time mapping (same formula as replay.js)."""
    M_left = 58
    plot_w = 800
    t0 = 1_000_000
    t1 = t0 + 8 * 3600 * 1000

    def px_to_t(x):
        return t0 + ((x - M_left) / plot_w) * (t1 - t0)

    assert abs(px_to_t(M_left) - t0) < 1
    assert abs(px_to_t(M_left + plot_w) - t1) < 1
    mid = px_to_t(M_left + plot_w / 2)
    assert t0 < mid < t1
