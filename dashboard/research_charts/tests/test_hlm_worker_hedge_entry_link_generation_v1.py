"""Regression: hedge fill must not use entry_order_link_generation (REAL g37 + static hedge link)."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import TP_ACTIVE
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PENDING_TRIGGER, first_hedge_partial_tp_qty
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_ownership_v1 import compact_order_link_id, setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_HEDGE_REF = "ll-fcab5886c6ff"
_HEDGE_OID = "bdea7ecb-hedge-real"
_TRADE_GEN = 2
_ENTRY_GEN = 37
_REAL_HEDGE_LINK = "h:bb600d70:929d07d9"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


def _ws_msgs(exec_id: str, *, link: str, side: str, qty: str, price: str, order_id: str, idx: int) -> list[dict]:
    base = {
        "symbol": _SYM,
        "execId": exec_id,
        "orderId": order_id,
        "orderLinkId": link,
        "side": side,
        "execQty": qty,
        "execPrice": price,
        "execType": "Trade",
        "execTime": "1796715898000",
        "feeCurrency": "USDT",
    }
    fast = dict(base)
    full = {**base, "execFee": "0.0066935", "positionIdx": idx}
    return [
        {"topic": "execution.fast.linear", "data": [fast]},
        {"topic": "execution.linear", "data": [full]},
    ]


def _ingest_pair(engine: HlmWorkerEngine, exec_id: str, *, link: str, side: str, qty: str, price: str, order_id: str, idx: int) -> None:
    for msg in _ws_msgs(exec_id, link=link, side=side, qty=qty, price=price, order_id=order_id, idx=idx):
        engine.ingest_ws_message(msg)


def _preview() -> dict:
    p = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 1,
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Market",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04893",
                "sim_drawing_id": "d-hedge",
            },
            {
                "live_line_ref": "ll-close-partial",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.04920",
                "sim_drawing_id": "d-tp",
            },
            {
                "live_line_ref": "ll-rehedge",
                "hedge_action": "re_hedge_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04880",
                "sim_drawing_id": "d-rh",
            },
        ],
        "order_plan": [],
        "exchange_snapshot_ref": {
            "symbol": _SYM,
            "last_price": "0.04895",
            "mark_price": "0.04895",
            "long_qty": "500",
            "short_qty": "250",
        },
    }
    rebuild_order_preparation(p, body={"readiness_variant": "B"})
    return p


def _session_after_hedge_map(*, accounting_short: str = "0") -> dict:
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=_ENTRY_GEN)
    hedge_link = compact_order_link_id(_BASE, "hedge-open-50", generation=1)
    assert hedge_link == _REAL_HEDGE_LINK
    short_s = str(accounting_short)
    hedge_state = HEDGE_FILLED if Decimal(short_s) >= Decimal("250") else HEDGE_PENDING_TRIGGER
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": _TRADE_GEN,
        "entry_order_link_generation": _ENTRY_GEN,
        "entry_submit_status": "ORDER_CONFIRMED",
        "real_session_active": True,
        "pending_entry_session_active": False,
        "open_orders_snapshot_ok": True,
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE if Decimal(short_s) > 0 else "CONFIRMED_FLAT",
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": short_s,
            "snapshot_timestamp": time.time(),
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": _TRADE_GEN,
        },
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "ade61593-entry",
                "order_link_id": entry_link,
            },
            _HEDGE_REF: {
                "order_id": _HEDGE_OID,
                "order_link_id": _REAL_HEDGE_LINK,
            },
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": hedge_state,
            "hedge_target_qty": "250",
            "hedge_cum_filled_qty": short_s,
            "hedge_order_id": _HEDGE_OID,
            "hedge_order_link_id": _REAL_HEDGE_LINK,
            "first_tp_done": False,
            "blockers": [],
        },
        "accounting": {"long_qty": "500", "short_qty": short_s},
    }


@pytest.fixture
def hedge_gen_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: paths["ud"] / "hlm_symbol_setups.json"
    (paths["ud"] / "hlm_symbol_setups.json").write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    save_preview(_preview(), root=paths["preview"])
    yield paths


def test_hedge_fill_applies_with_high_entry_link_generation(hedge_gen_env):
    iso = hedge_gen_env
    save_real_session(_session_after_hedge_map(), root=iso["real_exec"])
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=_ENTRY_GEN)

    engine = HlmWorkerEngine()
    engine._require_full = True
    _ingest_pair(
        engine,
        "7afb239a-76cf-505b-8a8d-15fb57d4b270",
        link=entry_link,
        side="Buy",
        qty="500",
        price="0.04898",
        order_id="ade61593-entry",
        idx=1,
    )
    _ingest_pair(
        engine,
        "7afb239a-hedge",
        link=_REAL_HEDGE_LINK,
        side="Sell",
        qty="250",
        price="0.04893",
        order_id=_HEDGE_OID,
        idx=2,
    )
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.accounting.long_qty == Decimal("500")
    assert st.accounting.short_qty == Decimal("250")
    assert st.recorded_trade_generation == _TRADE_GEN


def test_real_trade_gen2_market_hedge_partial_tp_rehedge_coordinator_on(hedge_gen_env, monkeypatch):
    iso = hedge_gen_env
    session_doc = _session_after_hedge_map(accounting_short="250")
    save_real_session(session_doc, root=iso["real_exec"])
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=_ENTRY_GEN)

    engine = HlmWorkerEngine()
    engine._require_full = True
    _ingest_pair(
        engine,
        "long-tg2",
        link=entry_link,
        side="Buy",
        qty="500",
        price="0.04898",
        order_id="ade61593-entry",
        idx=1,
    )
    _ingest_pair(
        engine,
        "hedge-tg2",
        link=_REAL_HEDGE_LINK,
        side="Sell",
        qty="250",
        price="0.04893",
        order_id=_HEDGE_OID,
        idx=2,
    )
    acc = engine.ensure_setup(_SYM, _BASE).accounting
    assert acc.short_qty == Decimal("250")

    sess = load_real_session(_SYM, _SID, root=iso["real_exec"])
    authority = sess["position_authority"]
    monkeypatch.setattr(
        "research_charts.hlm_hedge_cancel_position_confirm_v1.resolve_long_position_for_hedge_tick",
        lambda **kw: {
            "state": "CONFIRMED_ACTIVE",
            "long_qty": Decimal("500"),
            "short_qty": Decimal("250"),
            "position_authority": authority,
        },
    )
    tp_qty: str | None = None
    rehedge_qty: str | None = None

    def _submit_tp(**kw) -> dict:
        nonlocal tp_qty
        tp_qty = str(kw["prep"]["body"]["tpSize"])
        return {"ok": True, "actual_exchange_writes": 1, "order_id": "tp-1"}

    def _submit_rehedge(prep: dict) -> dict:
        nonlocal rehedge_qty
        body = prep.get("body") if isinstance(prep.get("body"), dict) else {}
        rehedge_qty = str(body.get("qty") or prep.get("qty") or "")
        return {"ok": True, "actual_exchange_writes": 1, "order_id": "rh-1", "confirm": {"ok": True, "status": "New"}}

    preview = _preview()

    def _snap(preview, body):
        return LiveExchangeSnapshot(
            symbol=_SYM,
            data_source="TEST",
            variant="B",
            long_qty=Decimal("500"),
            short_qty=Decimal("250"),
            long_avg=Decimal("0.04898"),
            short_avg=Decimal("0.04893"),
            planned_q0=Decimal("500"),
            open_orders=[],
            last_price=Decimal("0.04895"),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        _snap,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [],
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.bind_partial_tp_after_create",
        lambda **kw: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: type("P", (), {"last_price": Decimal("0.04890"), "mark_price": Decimal("0.04890")})(),
    )

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess,
        accounting=acc,
        executor=MagicMock(),
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "250"},
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
        submit_tp_fn=_submit_tp,
        submit_rehedge_fn=_submit_rehedge,
    )
    assert first_hedge_partial_tp_qty(Decimal("250"), step=Decimal("1")) == Decimal("125")
    assert tp_qty == "125"
    assert out.get("trade_coordinator_enforcement") is None or out.get("reason") != "coordinator_denied"
    from research_charts.hlm_central_state_snapshot_v1 import S5_HEDGE_CONFIRMED, derive_hlm_main_state

    state = derive_hlm_main_state(sess).get("main_state")
    assert state in (S5_HEDGE_CONFIRMED, "S6_PARTIAL_TP_PENDING", "S8_HEDGE_CYCLE_ACTIVE")

    sess["hedge_lifecycle_p1hfg"]["first_tp_done"] = True
    sess["hedge_lifecycle_p1hfg"]["tp_ack"] = True
    sess["hedge_lifecycle_p1hfg"]["tp_state"] = TP_ACTIVE
    sess["hedge_lifecycle_p1hfg"]["tp_submitted_qty"] = "125"
    sess["hedge_lifecycle_p1hfg"]["tp_order_id"] = "tp-1"
    sess.setdefault("order_map", {})["ll-close-partial"] = {
        "order_id": "tp-1",
        "hedge_action": "hedge_close_25",
    }
    rh_out = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=_SID,
        session_doc=sess,
        preview=preview,
        accounting=acc,
        executor=MagicMock(),
        submit_rehedge_fn=_submit_rehedge,
        last_price=Decimal("0.04890"),
        mark_price=Decimal("0.04890"),
    )
    assert not rh_out.get("skipped"), rh_out
    assert rehedge_qty == "125"