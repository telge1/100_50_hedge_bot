"""P6-WS-5 — canonical chart/panel projection."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay
from research_charts.hlm_live_real_open_pnl_v1 import enrich_real_open_pnl_status_fields
from research_charts.hlm_live_real_projection_v1 import (
    apply_projection_to_status_position,
    build_canonical_real_projection,
    project_owned_order_display,
)
from research_charts.hlm_live_real_status_v1 import enrich_hlm_status_from_real_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
    reconcile_recovery_exec_state,
    recover_owned_order_executions,
)
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    yield
    clear_recovery_cooldown_for_tests()


def _session(*, direction: str = "LONG", tg: int = 18):
    base = "hlm-doge-test"
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{base}-live",
        "trade_generation": tg,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "direction": direction,
        "order_map": {
            "live-entry": {"order_id": "entry-1"},
            "ll-hedge": {"order_id": "hedge-1", "hedge_qty": "250"},
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "hedge-1", "hedge_cum_filled_qty": "0"},
    }


def _authority_long(qty: str, avg: str):
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": qty, "avgPrice": avg, "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )


def test_confirmed_long_primary_entry_projection(env):
    sess = _session()
    _authority_long("500", "0.04711")
    proj = build_canonical_real_projection(sess, symbol="DOGEUSDT")
    assert proj["primary_entry"]["quantity"] == "500"
    assert proj["primary_entry"]["avg_entry_price"] == "0.04711"
    status = apply_projection_to_status_position({"position": {}}, proj)
    assert status["position"]["primary_entry_avg"] == "0.04711"
    assert status["position"]["long_entry_avg"] == "0.04711"


def test_short_primary_uses_idx2(env):
    sess = _session(direction="SHORT")
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": [{"size": "300", "avgPrice": "0.05", "positionIdx": 2}]},
            "positions_read": {"ok": True},
        },
    )
    proj = build_canonical_real_projection(sess, symbol="DOGEUSDT")
    assert proj["primary_position_idx"] == 2
    assert proj["primary_entry"]["quantity"] == "300"


def test_untriggered_hedge_qty_250(env):
    sess = _session()
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-1",
            "orderStatus": "Untriggered",
            "qty": "250",
            "cumExecQty": "0",
            "updatedTime": "1700000001000",
            "positionIdx": 2,
        }
    )
    row = project_owned_order_display(
        session=sess, symbol="DOGEUSDT", order_id="hedge-1", mapped=sess["order_map"]["ll-hedge"]
    )
    assert row["pending_order_qty"] == "250"
    assert row["cum_exec_qty"] == "0"


def test_hedge_overlay_label_qty(env):
    sess = _session()
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "hedge-1",
            "orderStatus": "Untriggered",
            "qty": "250",
            "cumExecQty": "0",
            "triggerPrice": "0.048",
            "updatedTime": "1700000001000",
            "positionIdx": 2,
        }
    )
    sess["order_map"]["ll-hedge"]["confirmed_trigger_price"] = "0.048"
    ov = build_real_hedge_open_overlay(symbol="DOGEUSDT", setup_id="hlm-doge-test", session=sess, preview={"action_lines": [{"live_line_ref": "ll-hedge", "hedge_action": "hedge_open_50", "exchange_status": "ACTIVE"}]})
    assert ov is not None
    assert "250" in ov["label_text"]


def test_entry_overlay_uses_authority_qty(env):
    sess = _session()
    _authority_long("500", "0.04711")
    ov = build_real_market_entry_fill_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-test",
        session=sess,
        preview={"strategy": {"entry_type": "Market", "planned_long_qty": "10"}},
    )
    assert ov is not None
    assert "500" in ov["label_text"]


def test_enrich_status_from_real_session_projection(env, monkeypatch):
    sess = _session()
    _authority_long("500", "0.04711")
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.setup_id_for_symbol", lambda _s: "hlm-doge-test")
    monkeypatch.setattr("research_charts.hlm_live_store_v1.load_preview", lambda *a, **k: None)
    out = enrich_hlm_status_from_real_session({}, "DOGEUSDT", sess)
    assert out["canonical_projection"]["primary_entry"]["avg_entry_price"] == "0.04711"


def test_dedupe_without_fill_reconcile_allows_apply(env):
    engine = HlmWorkerEngine()
    st = engine.ensure_setup("DOGEUSDT", "hlm-doge-test")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({"DOGEUSDT": "hlm-doge-test"})
    st.dedupe_store().mark("dedupe-exec-1")
    reconcile_recovery_exec_state(st, "dedupe-exec-1")
    assert not st.dedupe_store().seen("dedupe-exec-1")


def test_open_pnl_combined_sum(env):
    sess = _session()
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {
                "long": [{"size": "100", "avgPrice": "0.05", "markPrice": "0.06", "unrealisedPnl": "1", "positionIdx": 1}],
                "short": [{"size": "50", "avgPrice": "0.06", "markPrice": "0.05", "unrealisedPnl": "-0.5", "positionIdx": 2}],
            },
            "positions_read": {"ok": True},
        },
    )
    sess["position_authority"] = __import__(
        "research_charts.hlm_position_authority_v1", fromlist=["read_position_authority_bundle"]
    ).read_position_authority_bundle(
        symbol="DOGEUSDT", live_setup_id=sess["live_setup_id"], trade_generation=18
    )
    out = enrich_real_open_pnl_status_fields({"pnl": {}}, symbol="DOGEUSDT", session=sess)
    assert out["pnl"].get("combined_open_pnl") is not None