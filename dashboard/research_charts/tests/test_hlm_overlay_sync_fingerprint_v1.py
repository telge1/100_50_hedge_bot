"""Regression: hedge overlay fields must be part of JS sync fingerprint."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RC = ROOT / "static" / "js" / "research" / "research_charts.js"


def test_overlay_fingerprint_includes_hedge_fields():
    src = RC.read_text(encoding="utf-8")
    anchor = src.find("function overlayFingerprintForSync")
    assert anchor > 0
    block = src[anchor : anchor + 2500]
    assert "meta.hedge_action" in block
    assert "meta.trigger_direction" in block
    assert "hlm_tag_text" in block