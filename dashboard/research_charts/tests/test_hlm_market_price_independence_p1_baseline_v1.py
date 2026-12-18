"""P1 — Market price independence regression baseline (characterization, no prod changes).

Documents PASS vs MARKET_PRICE_DEPENDENT behavior under ticker scenarios A–D.
Uses mocks only; no live exchange or public ticker network.
"""

from __future__ import annotations

import json
import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_combined_be_v1 import compute_combined_be
from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from research_charts.hlm_hedge_lifecycle_v1 import hedge_trigger_crossed_block
from research_charts.hlm_live_conditional_prepare_v1 import prepare_line_order
from research_charts.hlm_live_cr_safety_v1 import validate_trigger_for_write
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_preflight_v1 import build_real_preflight
from research_charts.hlm_live_price_snapshot_v1 import (
    PREVIEW_LAST_PRICE_MAX_AGE_SEC,
    LivePriceSnapshot,
    fetch_live_price_snapshot,
)
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_model_v1 import DATA_SOURCE_EXCHANGE, HlmPositionSnapshot
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.tests.hlm_p1hc_readiness_fixture_v1 import (
    DOGE_INSTRUMENT_META,
    stable_doge_exchange_bundle,
)


@pytest.fixture
def ticker_spy(monkeypatch):
    """Track public ticker REST calls; inject availability per test."""

    state = {"calls": 0, "last": None}

    def _fetch(sym: str) -> Decimal | None:
        state["calls"] += 1
        return state["last"]

    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        _fetch,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_linear_last_price_public",
        _fetch,
    )
    return state


@pytest.fixture
def worker_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path / "ud"))
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    (tmp_path / "pools").mkdir()
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: tmp_path / "ud" / "hlm_symbol_setups.json"
    (tmp_path / "ud").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ud" / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-doge-test"}), encoding="utf-8"
    )
    return tmp_path


def _ledger_ok() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id="hlm-doge-test",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("400"),
        long_qty=Decimal("400"),
        long_avg=Decimal("0.10"),
        short_qty=Decimal("200"),
        short_avg=Decimal("0.11"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.05"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="p1-rev",
        data_source="WORKER",
        accounting_status="ok",
    )


def _minimal_preview() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "live_setup_id": "hlm-doge-live",
        "revision": 1,
        "strategy": {"planned_long_qty": "400", "entry_type": "Market"},
        "action_lines": [
            {
                "live_line_ref": "L-hedge",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.095",
            }
        ],
    }


def _snap_b() -> LiveExchangeSnapshot:
    return LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="EXCHANGE",
        variant="B",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        long_avg=Decimal("0.10"),
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
    )


# --- 1–3 Worker / REST confirm / BE (event core) ---


def test_p1_worker_entry_fill_pass_without_ticker(worker_env, ticker_spy):
    """Full/partial WS fills apply; no public ticker required."""
    ticker_spy["last"] = None
    engine = HlmWorkerEngine()
    link = setup_order_link_id("hlm-doge-test", "hedge-open-50")
    msg = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "p1-exec-1",
                "orderId": "o1",
                "orderLinkId": link,
                "side": "Sell",
                "execQty": "50",
                "execPrice": "0.095",
                "execType": "Trade",
                "execTime": "1700000000001",
                "positionIdx": 2,
                "execFee": "0.01",
                "feeCurrency": "USDT",
            }
        ],
    }
    engine.ingest_ws_message(msg)
    st = engine.ensure_setup("DOGEUSDT", "hlm-doge-test")
    assert st.accounting is not None
    assert st.accounting.short_qty == Decimal("50")
    assert ticker_spy["calls"] == 0


def test_p1_combined_be_pass_without_mark_price():
    acct = _ledger_ok()
    snap = HlmPositionSnapshot(
        hedge_setup_id="hlm-doge-test",
        symbol="DOGEUSDT",
        data_source=DATA_SOURCE_EXCHANGE,
        bias="NEUTRAL",
        snapshot_timestamp="2026-01-01T00:00:00Z",
        long_position=None,
        short_position=None,
        mark_price=None,
        original_main_position_qty=Decimal("400"),
        snapshot_status="ACTIVE",
    )
    be = compute_combined_be(acct, snap, calculated_at="2026-01-01T00:00:00Z")
    assert be.calculation_status == "ok"
    assert be.price is not None
    assert be.net_pnl_at_mark is None


def test_p1_dynamic_be_prepare_pass_without_mark_price():
    acct = _ledger_ok()
    snap = HlmPositionSnapshot(
        hedge_setup_id="hlm-doge-test",
        symbol="DOGEUSDT",
        data_source=DATA_SOURCE_EXCHANGE,
        bias="NEUTRAL",
        snapshot_timestamp="2026-01-01T00:00:00Z",
        long_position=None,
        short_position=None,
        mark_price=None,
        original_main_position_qty=Decimal("400"),
        snapshot_status="ACTIVE",
    )
    out = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-test",
        accounting=acct,
        position_snapshot=snap,
        calculated_at="2026-01-01T00:00:00Z",
        exit_levels={},
        existing_legs={},
    )
    assert out.get("combined_be", {}).get("calculation_status") == "ok"
    assert out.get("status") != "BLOCKED"
    dl007 = (out.get("approved_decisions") or {}).get("DL-007") or {}
    assert dl007.get("ok") is True


# --- Hedge open prepare / preflight / guards ---


def test_p1_hedge_open_prepare_pass_without_public_ticker(monkeypatch, ticker_spy):
    ticker_spy["last"] = None

    def _ticker_boom(*_a, **_k):
        ticker_spy["calls"] += 1
        raise AssertionError("prepare must not fetch public ticker")

    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        _ticker_boom,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_linear_last_price_public",
        _ticker_boom,
    )
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(DOGE_INSTRUMENT_META),
    )
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: False)
    preview = _minimal_preview()
    line = preview["action_lines"][0]
    out = prepare_line_order(
        line=line,
        preview=preview,
        snap=_snap_b(),
        session_doc={"trade_generation": 1},
    )
    assert ticker_spy["calls"] == 0
    assert out.get("ok") is True


def test_p1_hedge_open_prepare_pass_with_fresh_ticker(monkeypatch, ticker_spy):
    ticker_spy["last"] = Decimal("0.12")
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(DOGE_INSTRUMENT_META),
    )
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: False)
    preview = _minimal_preview()
    line = preview["action_lines"][0]
    out = prepare_line_order(
        line=line,
        preview=preview,
        snap=_snap_b(),
        session_doc={"trade_generation": 1},
    )
    assert out.get("ok") is True
    assert out.get("blocked") is not True


def test_p1_hedge_open_crossed_pass_when_last_missing_on_orchestrator_snap():
    """Orchestrator snap without last_price does not assert crossed (audit M14)."""
    blocked = hedge_trigger_crossed_block(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        last_price=None,
        mark_price=None,
    )
    assert blocked is None


def test_p1_real_start_preflight_uses_preview_trigger_without_ticker(ticker_spy, monkeypatch):
    ticker_spy["last"] = None
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    bundle = stable_doge_exchange_bundle()
    bundle = dict(bundle, reference_price=None)
    preview = _minimal_preview()
    out = build_real_preflight(
        symbol="DOGEUSDT",
        planned_long_qty="400",
        exchange_bundle=bundle,
        preview=preview,
        configured_hedge_actions={"hedge_open_50", "hedge_close_25"},
    )
    assert "instrument:reference_price_missing" not in out.get("blockers", [])
    assert out.get("reference_price") == "0.095"
    assert ticker_spy["calls"] == 0


def test_p1_real_start_preflight_pass_with_bundle_ref(monkeypatch, ticker_spy):
    bundle = stable_doge_exchange_bundle()
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    out = build_real_preflight(symbol="DOGEUSDT", exchange_bundle=bundle)
    assert "instrument:reference_price_missing" not in out.get("blockers", [])
    assert out.get("reference_price") is not None
    assert ticker_spy["calls"] == 0


def test_p1_stale_snapshot_blocks_cr_validate():
    prices = LivePriceSnapshot(
        symbol="DOGEUSDT",
        last_price=Decimal("0.11"),
        mark_price=None,
        source="test",
        fetched_at=time.time() - 60,
        max_age_sec=PREVIEW_LAST_PRICE_MAX_AGE_SEC,
    )
    block = validate_trigger_for_write(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=prices,
    )
    assert block and block.get("error") == "stale_or_missing_last_price"


def test_p1_fetch_live_price_invokes_ticker_when_om_absent(ticker_spy):
    ticker_spy["last"] = Decimal("0.055")
    snap = fetch_live_price_snapshot("DOGEUSDT", order_manager=None)
    assert snap.last_price == Decimal("0.055")
    assert ticker_spy["calls"] == 1


def test_p1_fetch_live_price_unavailable_returns_none_last(ticker_spy):
    ticker_spy["last"] = None
    snap = fetch_live_price_snapshot("DOGEUSDT", order_manager=None)
    assert snap.last_price is None


def test_p1_rehedge_crossed_market_dependent_with_last_price():
    """Rehedge submit path uses Last for crossed check (see test_hlm_dynamic_rehedge_v1)."""
    blocked = hedge_trigger_crossed_block(
        trigger_price=Decimal("0.10"),
        trigger_direction="down",
        last_price=Decimal("0.09"),
        mark_price=None,
    )
    assert blocked is not None
    assert blocked.get("error") == "HEDGE_TRIGGER_ALREADY_CROSSED"


def test_p1_rehedge_crossed_pass_when_last_unavailable():
    """Missing Last does not assert crossed (submit may proceed to other gates)."""
    assert (
        hedge_trigger_crossed_block(
            trigger_price=Decimal("0.10"),
            trigger_direction="down",
            last_price=None,
            mark_price=None,
        )
        is None
    )


# --- Cancel/Replace: replace rejection / stale post-cancel (extends P1A) ---


def test_p1_cr_replace_rejected_after_successful_cancel(monkeypatch):
    """Submit fails after terminal cancel — recovery flags missing active hedge."""
    from research_charts.hlm_live_cr_safety_v1 import run_hedge_line_cancel_replace_safe

    preview = _minimal_preview()
    line = preview["action_lines"][0]
    ex = MagicMock()
    ex._om_or_load.return_value = MagicMock()
    ex.reconcile_positions.return_value = {"ok": True}
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "cancel_ack": True,
        "actual_exchange_writes": 1,
        "terminal_resolution": {
            "ok": True,
            "terminal_confirmed": True,
            "cancelled": True,
            "normalized_status": "cancelled",
        },
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_cr_safety_v1.resolve_order_terminal",
        lambda *a, **k: ex.cancel_setup_order()["terminal_resolution"],
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_cr_safety_v1.prepare_hedge_line_cancel_replace",
        lambda **k: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_cr_safety_v1.rebuild_order_preparation",
        lambda *a, **k: None,
    )
    out = run_hedge_line_cancel_replace_safe(
        preview=preview,
        line=line,
        line_ref="L-hedge",
        old_trigger=Decimal("0.095"),
        new_trigger=Decimal("0.094"),
        body={"exchange_snapshot": {"long_qty": "400", "short_qty": "0", "variant": "B"}},
        order_id="1",
        order_link_id="x",
        executor=ex,
        symbol="DOGEUSDT",
        base_setup_id="hlm-doge",
        submit_line_fn=MagicMock(return_value={"ok": False, "error": "exchange_reject"}),
        session_doc={},
        persist_session=lambda d: None,
    )
    assert out.get("ok") is False
    assert out.get("replacement", {}).get("error") == "exchange_reject" or out.get("reason") == "cancel_ack_failed"