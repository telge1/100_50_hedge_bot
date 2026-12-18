"""P1F — phase-aware min-notional (configured vs hypothetical)."""

from __future__ import annotations

import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

os.environ.setdefault("HLM_LIVE_READINESS_MOCK", "1")

from research_charts.hlm_live_notional_phase_v1 import (  # noqa: E402
    opening_notional_blockers,
    start_gated_hedge_actions,
)
from research_charts.hlm_live_preflight_v1 import analyze_planned_q0_hedge_actions  # noqa: E402
from research_charts.hlm_live_readiness_v1 import attach_preflight_summary, compute_preview_blockers  # noqa: E402

DOGE_META = {
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "symbol": "DOGEUSDT",
}


def _cfg(*actions: str) -> set[str]:
    return set(actions)


def test_q0_200_without_re_hedge_passes_despite_hypothetical_fail():
    ref = Decimal("0.05469")
    configured = _cfg("hedge_open_50", "hedge_close_25", "hedge_close_rest")
    out = analyze_planned_q0_hedge_actions(
        "DOGEUSDT",
        Decimal("200"),
        ref_price=ref,
        meta=DOGE_META,
        configured_actions=configured,
    )
    assert out["ok"] is True
    assert out["lifecycle_ok"] is False
    hypo = out.get("re_hedge_hypothetical")
    assert hypo is not None
    assert hypo.get("hypothetical") is True
    rh = next(c for c in out["checks"] if c["action"] == "re_hedge_50")
    assert rh["lifecycle_only"] is True
    assert "below_min_notional" in (rh.get("blockers") or [])


def test_q0_150_initial_hedge_blocked():
    ref = Decimal("0.05")
    configured = _cfg("hedge_open_50")
    out = analyze_planned_q0_hedge_actions(
        "DOGEUSDT",
        Decimal("150"),
        ref_price=ref,
        meta=DOGE_META,
        configured_actions=configured,
    )
    ho = next(c for c in out["checks"] if c["action"] == "hedge_open_50")
    assert ho["exchange_ok"] is False
    assert "below_min_notional" in ho["blockers"]
    assert out["ok"] is False


def test_q0_200_with_re_hedge_specific_blocker_on_preview():
    ref = Decimal("0.05469")
    preview = {
        "symbol": "DOGEUSDT",
        "strategy": {"planned_long_qty": "200"},
        "action_lines": [
            {"hedge_action": "hedge_open_50"},
            {"hedge_action": "hedge_close_25"},
            {"hedge_action": "re_hedge_50"},
        ],
    }
    attach_preflight_summary(preview)
    pre = preview["exchange_preflight"]
    assert pre["re_hedge_below_min_notional"] is True
    blk = compute_preview_blockers(preview)
    assert "RE_HEDGE_BELOW_MIN_NOTIONAL" in blk["exchange_blockers"]
    assert "MIN_NOTIONAL_OR_QTY_RULES" not in blk["exchange_blockers"]


def test_q0_368_re_hedge_passes():
    ref = Decimal("0.05469")
    configured = _cfg("hedge_open_50", "hedge_close_25", "re_hedge_50")
    out = analyze_planned_q0_hedge_actions(
        "DOGEUSDT",
        Decimal("368"),
        ref_price=ref,
        meta=DOGE_META,
        configured_actions=configured,
    )
    rh = next(c for c in out["checks"] if c["action"] == "re_hedge_50")
    assert rh["exchange_ok"] is True
    assert out["ok"] is True


def test_reduce_orders_skip_opening_notional():
    ref = Decimal("0.05")
    configured = _cfg("hedge_close_25", "hedge_close_rest")
    out = analyze_planned_q0_hedge_actions(
        "DOGEUSDT",
        Decimal("200"),
        ref_price=ref,
        meta=DOGE_META,
        configured_actions=configured,
    )
    for action in ("hedge_close_25", "hedge_close_rest"):
        c = next(x for x in out["checks"] if x["action"] == action)
        assert c["exchange_ok"] is True
        assert "below_min_notional" not in (c.get("blockers") or [])


def test_opening_notional_runtime_uses_trigger_price():
    blockers = opening_notional_blockers(
        symbol="DOGEUSDT",
        qty=Decimal("50"),
        ref_price=Decimal("0.052"),
        meta=DOGE_META,
    )
    assert "below_min_notional" in blockers