"""COLS V1 — per-client hline persist map and deferred assign hooks."""

from __future__ import annotations

from pathlib import Path

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
RC_JS = DASHBOARD_ROOT / "static/js/research/research_charts.js"
HLM_JS = DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js"


def test_hline_persist_registry_present():
    text = RC_JS.read_text(encoding="utf-8")
    assert "beginHlinePersistForClient" in text
    assert "completeHlinePersistForClient" in text
    assert "_hlinePersistByClientId" in text
    assert "prepareHlmAssign" in text
    assert "flushDeferredHlmAssignForClient" in text
    assert "queueDeferredHlmAssign" in text


def test_deferred_assign_wires_to_hlm_manager():
    rc = RC_JS.read_text(encoding="utf-8")
    hlm = HLM_JS.read_text(encoding="utf-8")
    assert "executeAssignRequest" in hlm
    assert "HlmHedgeManager.executeAssignRequest" in rc or "executeAssignRequest" in rc
    assert "__researchPrepareHlmAssign" in rc


def test_native_hedge_flag_defaults_off(monkeypatch):
    monkeypatch.delenv("HLM_HEDGE_STOP_NATIVE_AMEND", raising=False)
    from research_charts.hlm_cols_v1_feature_flags_v1 import hedge_stop_native_amend_enabled

    assert hedge_stop_native_amend_enabled() is False