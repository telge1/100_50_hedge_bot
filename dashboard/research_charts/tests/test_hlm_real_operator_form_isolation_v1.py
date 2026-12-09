"""REAL operator form isolation — canonical sync must not fall back to SIM fields."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
HLM_JS = REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"


def test_canonical_live_sync_uses_trade_fields_only():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "buildLivePreparePayload(symU, { trade_fields_only: true })" in text
    assert "real_trade_qty_missing" in text


def test_real_operator_mode_defaults_trade_fields_only():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "getOperatorUiMode(sym) !== \"sim\"" in text