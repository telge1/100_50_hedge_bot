"""Phase 4a.2 — chart line write integration + Close Rest signed offset binding."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.chart import (
    CentralChartLineManagerFoundation,
    CentralChartLineManagerWriter,
    ChartLineFoundationRequest,
    ChartLineWriteCommand,
    ChartLineWriteKind,
    ChartPricePrecision,
    ChartSessionScope,
    IntegratedChartLineHarness,
    binding_for_line_ref,
    chart_lines_from_preview,
    close_rest_trigger_from_executed_hedge,
    verify_close_rest_pre_rounding,
)
from hlm.chart.constants import HEDGE_ACTION_HEDGE_CLOSE_REST, HEDGE_ACTION_HEDGE_OPEN_50
from hlm.chart.preview_projection import order_map_bindings_from_session
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
_DOGE_PREC = ChartPricePrecision(tick_size=Decimal("0.00001"), price_decimal_places=5)
_HEDGE_EXEC = "0.04950"
_SYM = "DOGEUSDT"
_LIVE = "chart4a2-live"


def _scope(**over) -> ChartSessionScope:
    base = dict(symbol=_SYM, live_setup_id=_LIVE, trade_generation=1, primary_side="long")
    base.update(over)
    return ChartSessionScope(**base)


@pytest.mark.parametrize(
    "profile,offset,expected_pre_round",
    [
        (LONG_PRIMARY_PROFILE, "+0.3", Decimal("0.0496485")),
        (LONG_PRIMARY_PROFILE, "-0.3", Decimal("0.0493515")),
        (SHORT_PRIMARY_PROFILE, "+0.3", Decimal("0.0496485")),
        (SHORT_PRIMARY_PROFILE, "-0.3", Decimal("0.0493515")),
    ],
)
def test_close_rest_signed_offset_identical_long_short_pre_rounding(profile, offset, expected_pre_round):
    _ = profile  # mirrored formula does not branch on primary direction
    got = verify_close_rest_pre_rounding(hedge_executed_price=_HEDGE_EXEC, signed_offset_pct=offset)
    assert got == expected_pre_round
    calc = close_rest_trigger_from_executed_hedge(
        hedge_executed_price=_HEDGE_EXEC,
        signed_offset_pct=offset,
        precision=_DOGE_PREC,
    )
    assert calc["ok"] is True
    assert calc["trigger_price_exchange"] == ("0.04965" if offset.startswith("+") else "0.04935")


def test_close_rest_binding_rejects_missing_explicit_offset():
    out = close_rest_trigger_from_executed_hedge(
        hedge_executed_price=_HEDGE_EXEC,
        signed_offset_pct="",
        precision=_DOGE_PREC,
    )
    assert out["ok"] is False
    assert out["error"] == "close_rest_offset_required"


def test_close_rest_reaches_canonical_line_and_execution_enrichment():
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "primary_side": "long",
        "action_lines": [],
    }
    session: dict = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 1,
        "accounting": {"long_qty": "400", "short_qty": "100"},
        "hedge_lifecycle_p1hfg": {"hedge_fill_price": _HEDGE_EXEC},
    }
    writer = CentralChartLineManagerWriter()
    harness = IntegratedChartLineHarness(line_writer=writer)
    proj = harness.project_close_rest_after_hedge_fill(
        scope=_scope(),
        preview=preview,
        session_doc=session,
        hedge_executed_price=_HEDGE_EXEC,
        signed_offset_pct="+0.3",
        precision=_DOGE_PREC,
        profile=LONG_PRIMARY_PROFILE,
        expected_preview_revision=1,
    )
    assert proj["write"].ok
    line = next(ln for ln in chart_lines_from_preview(preview) if ln.identity.hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST)
    assert line.prices.trigger_price_exchange == "0.04965"
    ref = line.identity.live_line_ref
    writer.apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.BIND_CONFIRMED_ORDER,
            scope=_scope(),
            live_line_ref=ref,
            hedge_action=HEDGE_ACTION_HEDGE_CLOSE_REST,
            order_id="cr-oid-1",
            generation=1,
        ),
        preview=preview,
        session_doc=session,
    )
    from hlm.core.trading_manager.intents import TradingActionIntent
    from hlm.execution.trading_calculator_enrich import enrich_intent

    enrich = enrich_intent(
        TradingActionIntent(
            action="HEDGE_CLOSE_REST",
            action_id="cr-test",
            reason="chart_line_write",
            strategy_family="close_rest",
            operation_key="op-cr",
        ),
        profile=LONG_PRIMARY_PROFILE,
        session_doc={
            "accounting": {"long_qty": "400", "short_qty": "100"},
        },
        preview=preview,
    )
    assert enrich.trigger_price == "0.04965"
    assert enrich.order_link_id == ref


def test_stable_ref_on_operator_price_update():
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 3,
        "primary_side": "long",
        "action_lines": [
            {
                "live_line_ref": "ll-keep",
                "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                "trigger_price_raw": "0.10",
                "trigger_price_exchange": "0.10000",
                "trigger_direction": "down",
            }
        ],
    }
    writer = CentralChartLineManagerWriter()
    out = writer.apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
            scope=_scope(),
            expected_preview_revision=3,
            live_line_ref="ll-keep",
            operator_trigger_raw="0.11",
            precision=_DOGE_PREC,
        ),
        preview=preview,
        session_doc={},
    )
    assert out.ok and out.preview_revision == 4
    row = preview["action_lines"][0]
    assert row["live_line_ref"] == "ll-keep"
    assert row["trigger_price_raw"] == "0.11"
    assert row["trigger_price_exchange"] == "0.11000"


def test_external_mutation_requires_expected_revision():
    preview = {"symbol": _SYM, "live_setup_id": _LIVE, "revision": 1, "action_lines": []}
    out = CentralChartLineManagerWriter().apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.CREATE_LINE,
            scope=_scope(),
            hedge_action=HEDGE_ACTION_HEDGE_OPEN_50,
            operator_trigger_raw="0.1",
            trigger_direction="down",
            precision=_DOGE_PREC,
        ),
        preview=preview,
        session_doc={},
    )
    assert not out.ok
    assert "preview_revision_required_for_external_mutation" in out.blockers


def test_stale_revision_rejected_on_write():
    preview = {"symbol": _SYM, "live_setup_id": _LIVE, "revision": 2, "action_lines": []}
    out = CentralChartLineManagerWriter().apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.CREATE_LINE,
            scope=_scope(),
            expected_preview_revision=5,
            hedge_action=HEDGE_ACTION_HEDGE_OPEN_50,
            operator_trigger_raw="0.1",
            trigger_direction="down",
            precision=_DOGE_PREC,
        ),
        preview=preview,
        session_doc={},
    )
    assert not out.ok
    assert "preview_revision_stale" in out.blockers


def test_order_plan_does_not_override_action_line_prices():
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "action_lines": [
            {
                "live_line_ref": "ll-plan",
                "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                "trigger_price_raw": "0.50",
                "trigger_price_exchange": "0.50000",
            }
        ],
        "order_plan": {
            "pending": [
                {
                    "live_line_ref": "ll-plan",
                    "hedge_action": HEDGE_ACTION_HEDGE_OPEN_50,
                    "trigger_price_exchange": "9.99999",
                }
            ]
        },
    }
    lines = chart_lines_from_preview(preview)
    assert lines[0].prices.trigger_price_exchange == "0.50000"
    foundation = CentralChartLineManagerFoundation().compose(
        ChartLineFoundationRequest(scope=_scope(), preview=preview)
    )
    assert foundation.lines[0].prices.trigger_price_exchange == "0.50000"


def test_bind_order_stable_across_preview_revision_bump():
    session = {"order_map": {}}
    preview = {"symbol": _SYM, "live_setup_id": _LIVE, "revision": 1, "action_lines": []}
    writer = CentralChartLineManagerWriter()
    writer.apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.CREATE_LINE,
            scope=_scope(),
            expected_preview_revision=1,
            live_line_ref="ll-bind",
            hedge_action=HEDGE_ACTION_HEDGE_OPEN_50,
            operator_trigger_raw="0.2",
            trigger_direction="down",
            precision=_DOGE_PREC,
        ),
        preview=preview,
        session_doc=session,
    )
    writer.apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.BIND_CONFIRMED_ORDER,
            scope=_scope(),
            live_line_ref="ll-bind",
            hedge_action=HEDGE_ACTION_HEDGE_OPEN_50,
            order_id="ex-99",
            generation=1,
        ),
        preview=preview,
        session_doc=session,
    )
    writer.apply(
        ChartLineWriteCommand(
            kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
            scope=_scope(),
            expected_preview_revision=2,
            live_line_ref="ll-bind",
            operator_trigger_raw="0.21",
            precision=_DOGE_PREC,
        ),
        preview=preview,
        session_doc=session,
    )
    bind = binding_for_line_ref(order_map_bindings_from_session(session), "ll-bind")
    assert bind and bind.order_id == "ex-99"