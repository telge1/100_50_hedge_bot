"""Trading drag role maps each hedge action to its own trading-box price element."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HLM = ROOT / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"
CHART = ROOT / "static" / "research_trp" / "chart.js"


def test_re_hedge_drag_role_not_aliased_to_hedge_open():
    hlm = HLM.read_text(encoding="utf-8")
    chart = CHART.read_text(encoding="utf-8")
    assert 'if (action === "re_hedge_50") return "re_hedge_50"' in hlm
    assert 'if (action === "re_hedge_50") return "re_hedge_50"' in chart
    assert 'if (action === "hedge_open_50" || action === "re_hedge_50") return "hedge_open_50"' not in hlm
    assert 'if (action === "hedge_open_50" || action === "re_hedge_50") return "hedge_open_50"' not in chart


def test_re_hedge_live_drag_targets_re_hedge_price_element():
    src = HLM.read_text(encoding="utf-8")
    assert 'if (role === "re_hedge_50") return "hlmReHedgePx"' in src
    assert "skipReHedge" in src
    assert '"hlmReHedgePx"' in src