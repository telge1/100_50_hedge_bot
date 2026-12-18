"""P3 — Manual / preflight paths without public ticker."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_cr_safety_v1 import run_hedge_line_cancel_replace_safe
from research_charts.hlm_live_partial_tp_amend_preflight_v1 import partial_tp_amend_preflight
from research_charts.hlm_live_preflight_v1 import notional_reference_price_from_preview
from research_charts.hlm_live_preview_drag_v1 import _preview_drag_update_price_unlocked
from research_charts.tests.hlm_p1hc_readiness_fixture_v1 import DOGE_INSTRUMENT_META, stable_doge_exchange_bundle


@pytest.fixture
def ticker_fail(monkeypatch):
    calls = {"n": 0}

    def _boom(*_a, **_k):
        calls["n"] += 1
        raise AssertionError("unexpected public ticker in P3 path")

    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        _boom,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_linear_last_price_public",
        _boom,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetch_live_price_snapshot")),
    )
    return calls


def test_p3_notional_ref_from_preview_trigger():
    preview = {
        "action_lines": [
            {"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04250"},
        ]
    }
    assert notional_reference_price_from_preview(preview) == Decimal("0.04250")


def test_p3_partial_tp_amend_preflight_without_ticker(ticker_fail, monkeypatch):
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    session = {
        "hedge_lifecycle_p1hfg": {
            "tp_state": "TP_ACTIVE",
            "tp_ack": True,
            "tp_order_id": "tp-1",
            "tp_submitted_qty": "100",
        },
        "order_map": {
            "tp-ref": {"order_id": "tp-1", "hedge_action": "hedge_close_25", "partial_tp_qty": "100"},
        },
    }
    line = {"trigger_direction": "up", "trigger_price_exchange": "0.044"}
    out = partial_tp_amend_preflight(
        symbol="DOGEUSDT",
        session=session,
        line=line,
        live_line_ref="tp-ref",
        new_trigger_raw=Decimal("0.045"),
        short_qty=Decimal("200"),
    )
    assert ticker_fail["n"] == 0
    assert out.get("ok") is True


def test_p3_cr_replace_after_cancel_without_ticker(ticker_fail, monkeypatch):
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "revision": 1,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {
                "live_line_ref": "L1",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.095",
            }
        ],
        "prepared_orders": [],
    }
    line = preview["action_lines"][0]
    ex = MagicMock()
    ex._om_or_load.return_value = MagicMock()
    ex.reconcile_positions.return_value = {"ok": True}
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "cancel_ack": True,
        "actual_exchange_writes": 1,
        "terminal_resolution": {"ok": True, "terminal_confirmed": True, "cancelled": True},
    }
    submit = MagicMock(return_value={"ok": True, "actual_exchange_writes": 1, "confirm": {"ok": True}})
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(DOGE_INSTRUMENT_META),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_cr_safety_v1.resolve_order_terminal",
        lambda *a, **k: ex.cancel_setup_order()["terminal_resolution"],
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_cr_safety_v1.prepare_hedge_line_cancel_replace",
        lambda **k: {"ok": True, "requires_cancel": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_cr_safety_v1.rebuild_order_preparation",
        lambda *a, **k: None,
    )
    out = run_hedge_line_cancel_replace_safe(
        preview=preview,
        line=line,
        line_ref="L1",
        old_trigger=Decimal("0.10"),
        new_trigger=Decimal("0.095"),
        body={"exchange_snapshot": {"long_qty": "400", "short_qty": "0", "variant": "B"}},
        order_id="99",
        order_link_id="lnk",
        executor=ex,
        symbol="DOGEUSDT",
        base_setup_id="hlm-doge",
        submit_line_fn=submit,
        session_doc={},
        persist_session=lambda d: None,
    )
    assert ticker_fail["n"] == 0
    submit.assert_called_once()
    assert out.get("ok") is True


def test_p3_preview_drag_without_ticker(ticker_fail, monkeypatch, tmp_path):
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(DOGE_INSTRUMENT_META),
    )
    line = {
        "live_line_ref": "L-hedge",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "trigger_price_exchange": "0.095",
        "sim_drawing_id": "d1",
    }
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "status": "PREVIEW",
        "revision": 1,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [line],
        "prepared_orders": [],
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.resolve_preview_drag_target",
        lambda session, prev, body: {
            "kind": "action_line",
            "hedge_action": "hedge_open_50",
            "sim_drawing_id": "d1",
            "line": line,
            "trigger_direction": "down",
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.rebuild_order_preparation",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.save_preview",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.prepare_hedge_line_cancel_replace",
        lambda **k: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_v2_chart_line_dashboard_integration_v1.legacy_preview_line_writes_suppressed",
        lambda: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_v2_chart_line_dashboard_integration_v1.try_v2_operator_action_line_drag",
        lambda **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_finalize_v1.finalize_preview_from_session",
        lambda *a, **k: None,
    )
    out = _preview_drag_update_price_unlocked(
        session=MagicMock(),
        preview=preview,
        body={"trigger_price": "0.094", "live_line_ref": "L-hedge", "sim_drawing_id": "d1"},
        preview_root=tmp_path,
        presubmit_serialized=False,
    )
    assert ticker_fail["n"] == 0
    assert out.get("ok") is True


def test_p3_preflight_bundle_without_ref_uses_preview(monkeypatch, ticker_fail):
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    bundle = stable_doge_exchange_bundle()
    bundle = dict(bundle, reference_price=None)
    from research_charts.hlm_live_preflight_v1 import build_real_preflight

    preview = {
        "action_lines": [{"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.095"}]
    }
    out = build_real_preflight(
        symbol="DOGEUSDT",
        planned_long_qty="400",
        exchange_bundle=bundle,
        preview=preview,
        configured_hedge_actions={"hedge_open_50", "hedge_close_25"},
    )
    assert ticker_fail["n"] == 0
    assert out.get("reference_price") == "0.095"