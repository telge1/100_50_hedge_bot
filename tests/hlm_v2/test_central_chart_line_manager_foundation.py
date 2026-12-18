"""Phase 4a.1 — central chart line manager foundation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hlm.chart import (
    CentralChartLineManagerFoundation,
    ChartLineFoundationRequest,
    ChartSessionScope,
    binding_for_line_ref,
    chart_lines_from_preview,
    mirrored_line_contracts,
)
from hlm.chart.constants import ChartLineKind, HEDGE_ACTION_HEDGE_OPEN_50
from hlm.chart.revision import check_preview_revision
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE

_FIX = (
    Path(__file__).resolve().parents[2]
    / "dashboard"
    / "research_charts"
    / "tests"
    / "fixtures"
    / "hlm_canonical_setup_isolation_v1"
    / "preview_deploy_rev216.json"
)


def _scope(**over) -> ChartSessionScope:
    base = dict(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        trade_generation=1,
        primary_side="long",
    )
    base.update(over)
    return ChartSessionScope(**base)


@pytest.mark.parametrize(
    "profile,side",
    [(LONG_PRIMARY_PROFILE, "long"), (SHORT_PRIMARY_PROFILE, "short")],
)
def test_mirrored_line_contracts_cover_all_kinds(profile, side) -> None:
    specs = mirrored_line_contracts(profile)
    kinds = {s.kind for s in specs}
    assert kinds == set(ChartLineKind)
    hedge = next(s for s in specs if s.kind == ChartLineKind.HEDGE_OPEN)
    partial = next(s for s in specs if s.kind == ChartLineKind.PARTIAL_TP)
    close_rest = next(s for s in specs if s.kind == ChartLineKind.CLOSE_REST)
    if side == "long":
        assert hedge.trigger_direction == "down"
        assert close_rest.trigger_direction == "up"
    else:
        assert hedge.trigger_direction == "up"
        assert close_rest.trigger_direction == "down"
    assert not next(s for s in specs if s.kind == ChartLineKind.DYNAMIC_BE).operator_editable


def test_baseline_fixture_action_lines_and_order_map_stable_refs() -> None:
    preview = json.loads(_FIX.read_text(encoding="utf-8"))
    lines = chart_lines_from_preview(preview)
    refs = {ln.identity.live_line_ref for ln in lines}
    assert len(refs) == 3
    hedge = next(ln for ln in lines if ln.identity.hedge_action == HEDGE_ACTION_HEDGE_OPEN_50)
    assert hedge.prices.trigger_price_exchange == hedge.prices.trigger_price_raw
    assert hedge.operator_editable
    session = {
        "order_map": {
            "ll-654743eb16ca": {
                "order_id": "ex-hedge-1",
                "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                "live_line_ref": "ll-654743eb16ca",
            }
        }
    }
    out = CentralChartLineManagerFoundation().compose(
        ChartLineFoundationRequest(scope=_scope(), preview=preview, session_doc=session)
    )
    bind = binding_for_line_ref(out.order_bindings, hedge.identity.live_line_ref)
    assert bind is not None and bind.order_id == "ex-hedge-1"


def test_stale_preview_revision_rejected() -> None:
    ok, _ = check_preview_revision(expected_revision=10, preview={"revision": 9})
    assert not ok
    out = CentralChartLineManagerFoundation().compose(
        ChartLineFoundationRequest(
            scope=_scope(),
            preview={"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-baee881d-live", "revision": 5},
            expected_preview_revision=10,
        )
    )
    assert out.revision_rejected
    assert "preview_revision_stale" in out.blockers


def test_unrelated_session_scope_blocked() -> None:
    out = CentralChartLineManagerFoundation().compose(
        ChartLineFoundationRequest(
            scope=_scope(trade_generation=25),
            preview={"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-baee881d-live", "revision": 1},
            session_doc={"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-baee881d-live", "trade_generation": 1},
        )
    )
    assert "session_trade_generation_mismatch" in out.blockers


def test_tg25_shaped_scope_inspection_no_root_cause_claim() -> None:
    """TG25-shaped scope: record refs/prices from fixture lineage only (inspection, not diagnosis)."""
    preview = json.loads(_FIX.read_text(encoding="utf-8"))
    out = CentralChartLineManagerFoundation().compose(
        ChartLineFoundationRequest(
            scope=_scope(trade_generation=25, live_setup_id="p5-coord-live"),
            preview={**preview, "live_setup_id": "p5-coord-live", "revision": 216},
            session_doc={
                "symbol": "DOGEUSDT",
                "live_setup_id": "p5-coord-live",
                "trade_generation": 25,
                "order_map": {},
            },
        )
    )
    assert out.lines
    assert out.blockers == ()


def test_line_update_preserves_order_binding_ref() -> None:
    preview_v1 = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "revision": 1,
        "action_lines": [
            {
                "live_line_ref": "ll-stable",
                "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                "trigger_price_raw": "0.10",
                "trigger_price_exchange": "0.10",
                "trigger_direction": "down",
            }
        ],
    }
    preview_v2 = {
        **preview_v1,
        "revision": 2,
        "action_lines": [
            {
                **preview_v1["action_lines"][0],
                "trigger_price_raw": "0.11",
                "trigger_price_exchange": "0.11",
            }
        ],
    }
    session = {
        "order_map": {
            "ll-stable": {
                "order_id": "oid-stable",
                "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                "live_line_ref": "ll-stable",
            }
        }
    }
    b1 = binding_for_line_ref(
        CentralChartLineManagerFoundation()
        .compose(ChartLineFoundationRequest(scope=_scope(), preview=preview_v1, session_doc=session))
        .order_bindings,
        "ll-stable",
    )
    line2 = chart_lines_from_preview(preview_v2)[0]
    b2 = binding_for_line_ref(
        CentralChartLineManagerFoundation()
        .compose(ChartLineFoundationRequest(scope=_scope(), preview=preview_v2, session_doc=session))
        .order_bindings,
        "ll-stable",
    )
    assert b1 and b2 and b1.order_id == b2.order_id == "oid-stable"
    assert line2.identity.live_line_ref == "ll-stable"
    assert line2.prices.trigger_price_raw == "0.11"