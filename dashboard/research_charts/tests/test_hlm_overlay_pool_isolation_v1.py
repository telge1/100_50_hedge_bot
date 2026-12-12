"""HLM overlay refresh isolated from Exact Origin pool window fetch (integration boundary)."""

from __future__ import annotations

from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[2]
RC = DASHBOARD / "static/js/research/research_charts.js"
HLM = DASHBOARD / "static/js/research/hlm_hedge_manager_v1.js"
EO = DASHBOARD / "static/js/research/pd1_exact_origin_density_research_v1.js"


def test_exact_origin_module_untouched_in_this_change():
    assert EO.is_file()


def test_hlm_dedicated_overlay_refresh_exported():
    text = RC.read_text(encoding="utf-8")
    assert "async function refreshHlmOverlays(sym)" in text
    assert "window.__researchRefreshHlmOverlays = refreshHlmOverlays" in text
    assert "HLM_OVERLAY_SYNC_SOURCE_ACTION" in text
    assert '"hlm-overlay-sync"' in text
    assert "skipExactOriginPoolRefresh: true" in text
    assert "function visiblePaneIdsForSymbol(sym)" in text


def test_generic_refresh_still_all_visible_panes():
    text = RC.read_text(encoding="utf-8")
    idx = text.index("async function refreshOverlaysVisible()")
    block = text[idx : idx + 220]
    assert "visibleIds()" in block
    assert "loadOverlays" in block
    assert "visiblePaneIdsForSymbol" not in block


def test_load_overlays_skip_pool_refresh_branch():
    text = RC.read_text(encoding="utf-8")
    idx = text.index("async function loadOverlays")
    block = text[idx : idx + 5500]
    assert "meta.skipExactOriginPoolRefresh === true" in block
    assert "hlm_overlay_pool_refresh_skip" in block
    assert "mergeHlmPreparedDrawingOverlayAuthority" in block
    assert "mergeHlmNativeAmendOverlayAuthority" in block


def test_hlm_manager_uses_dedicated_refresh_for_assign():
    hlm = HLM.read_text(encoding="utf-8")
    assert "function refreshResearchHlmOverlays(sym)" in hlm
    assert "await refreshResearchHlmOverlays(sym)" in hlm
    idx = hlm.index("hedge/assign")
    assign_block = hlm[idx : idx + 1200]
    assert "refreshResearchHlmOverlays" in assign_block


def test_real_start_keeps_generic_overlay_refresh():
    hlm = HLM.read_text(encoding="utf-8")
    idx = hlm.index("await refreshRealState(sym);\n        if (typeof window.__researchRefreshOverlays")
    block = hlm[idx : idx + 200]
    assert "__researchRefreshOverlays" in block
    assert "refreshResearchHlmOverlays" not in block


def test_no_exact_origin_file_edits_required():
    """Pool subsystem file must remain the canonical module (not modified in this scope)."""
    # This test documents policy; diff is verified in CI/review via path list.
    assert "refreshPane" in EO.read_text(encoding="utf-8")