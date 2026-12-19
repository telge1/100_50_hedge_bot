"""Automatic clean execution state before each new REAL trade (three-trade lifecycle)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import (
    archive_trade_execution_state,
    assess_automatic_clean_start_before_real_trade,
    prepare_automatic_clean_start_for_real_trade,
)
from research_charts.hlm_live_conditional_prepare_v1 import prepare_sell_stop_market_conditional
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_HEDGE_REF = "ll-hedge-open"
_INITIAL_TP = "0.04840"
_PLANNED_QTY = "500"


def _preview(*, trade_generation: int = 0) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 3,
        "trade_generation": trade_generation,
        "strategy": {
            "planned_long_qty": _PLANNED_QTY,
            "entry_type": "Market",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
            "initial_long_tp_price": _INITIAL_TP,
            "exit_phase": "initial",
            "confirmed_entry_fill_price": "0.04816",
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04803",
                "sim_drawing_id": "d-h",
                "exchange_order_id": "stale-hedge",
                "exchange_status": "ACTIVE",
            },
            {
                "live_line_ref": "ll-initial-tp",
                "hedge_action": "initial_long_tp",
                "trigger_price_exchange": _INITIAL_TP,
                "sim_drawing_id": "d-tp",
            },
        ],
    }


def _flat_stale_session(*, trade_generation: int, entry_gen: int = 40) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_generation,
        "entry_order_link_generation": entry_gen,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_terminal_outcome": "position_flat_externally",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "dynamic_exits_armed": True,
        "setup_completed": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "old-entry", "order_link_id": "l:old"}},
        "logical_order_identities": {"hedge-open-50": {"generation": trade_generation, "order_link_id": "h:old"}},
        "confirmed_position_snapshot": {"long_qty": _PLANNED_QTY, "short_qty": "0", "trade_generation": trade_generation},
        "exit_legs": {"initial_long_tp": {"order_id": "tp-old"}},
        "manual_exit_overrides": {"foo": "bar"},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_REJECTED",
            "hedge_order_id": "h-rej",
            "hedge_cum_filled_qty": "0",
        },
        "terminal_entry_records": [{"outcome": "position_flat_externally"}],
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "clean")
    yield paths


def test_dedup_allows_flat_reconciled_with_stale_entry_mapping():
    sess = _flat_stale_session(trade_generation=5)
    dedup = assess_entry_start_dedup(sess, setup_id=_SID, open_orders=[], long_qty=0)
    assert dedup.get("blocked") is False
    assert dedup.get("flat_reconciled_new_trade") is True


def test_clean_start_blocks_unresolved_pending_intent():
    sess = _flat_stale_session(trade_generation=3)
    sess["pending_intent"] = {"status": "pending", "action": "hedge_open_50"}
    gate = assess_automatic_clean_start_before_real_trade(
        sess, symbol=_SYM, live_setup_id=_SID, long_qty=Decimal("0"), short_qty=Decimal("0"), open_orders=[]
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "pending_coordinator_intent_unresolved"


def test_clean_start_blocks_exchange_open_orders():
    sess = _flat_stale_session(trade_generation=3)
    open_orders = [{"orderId": "o1", "orderLinkId": f"h:{_BASE}:x", "orderStatus": "New"}]
    gate = assess_automatic_clean_start_before_real_trade(
        sess, symbol=_SYM, live_setup_id=_SID, long_qty=Decimal("0"), short_qty=Decimal("0"), open_orders=open_orders
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "open_orders_remain"


def test_clean_start_realigns_persisted_exit_state_after_dynamic_trade(env, monkeypatch):
    """Persisted exit reset follows productive execute_start (_apply_exit_and_preview), not prepare alone."""
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_exit_phase_v1 import arm_dynamic_exits, persist_initial_long_tp
    from research_charts.hlm_exit_state_v1 import load_exit_state, save_exit_state
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.tests.test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1 import _Tg14OM

    _DOGE_META = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
    _wire_reconciliation_runtime_ports()
    _wire_execution_runtime_ports()
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE_META)
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(_DOGE_META),
    )
    monkeypatch.setattr(
        "fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1.write_guard_symbol",
        lambda **kw: {"ok": True, "symbol": _SYM, "live_armed": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.worker_accounting_safe_to_retire",
        lambda *a, **k: True,
    )
    def _worker_sync_ok(session_doc: dict, **kw: object) -> dict:
        doc = session_doc if isinstance(session_doc, dict) else {}
        return {"ok": True, "trade_generation": int(doc.get("trade_generation") or 3) + 1}

    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.synchronize_worker_trade_generation_for_new_entry",
        _worker_sync_ok,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.registry_snapshot",
        lambda: {"symbol_setups": {_SYM: _BASE}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_setup_registry_v1.registry_snapshot",
        lambda: {"symbol_setups": {_SYM: _BASE}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.private_ws_entry_gate",
        lambda *a, **k: {"ok": True},
    )

    setup = _BASE
    ex = load_exit_state(setup, symbol=_SYM)
    if ex is None:
        persist_initial_long_tp(hedge_setup_id=setup, symbol=_SYM, price=Decimal(_INITIAL_TP))
        ex = load_exit_state(setup, symbol=_SYM)
    assert ex is not None
    save_exit_state(arm_dynamic_exits(ex))
    assert load_exit_state(setup, symbol=_SYM).dynamic_exits_armed is True

    preview = _preview(trade_generation=2)
    preview["execution_locked"] = True
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    preview["exchange_snapshot_ref"] = {
        "variant": "A",
        "long_qty": "0",
        "short_qty": "0",
        "open_orders": [],
        "last_price": "0.04816",
    }
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 3,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "order_map": {},
    }
    save_real_session(sess, root=env["real_exec"])
    save_preview(preview, root=env["preview"])

    om = _Tg14OM()
    executor = HlmLiveRealExecutor(order_manager=om)
    live = HlmLiveRealSession.open(_SYM, _SID, preview_root=env["preview"])
    live.executor = executor
    snap = fixture_snapshot(
        symbol=_SYM,
        variant="A",
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        planned_q0=Decimal(_PLANNED_QTY),
    )
    import research_charts.hlm_live_real_session_v1 as rs_mod

    orig_reconcile = rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot
    rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot = lambda self: snap
    try:
        out = live.execute_start(
            body={"user_confirmed_real_start": True, "correlation_id": "clean-start-exit-reset-test"}
        )
    finally:
        rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot = orig_reconcile
    assert out.get("blocked") is not True, out

    st = load_exit_state(setup, symbol=_SYM)
    assert st is not None
    assert st.dynamic_exits_armed is False
    assert st.setup_completed is False
    assert str(st.initial_long_tp_price) == _INITIAL_TP


def test_clean_start_clears_stale_state_preserves_chart_config(env):
    preview = _preview(trade_generation=2)
    sess = _flat_stale_session(trade_generation=3)
    drawing_ids_before = {line["sim_drawing_id"] for line in preview["action_lines"]}
    out = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert out.get("applied") is True
    assert out.get("archive_path")
    cleaned = out["session"]
    assert cleaned.get("order_map") == {}
    assert cleaned.get("entry_submit_status") is None
    assert cleaned.get("hlm_exit_reconciliation_active") is not True
    assert cleaned.get("opening_writes_blocked") is not True
    assert "hlm_order_substates" not in cleaned
    assert "confirmed_position_snapshot" not in cleaned
    assert "logical_order_identities" not in cleaned
    assert "manual_exit_overrides" not in cleaned
    assert cleaned.get("hedge_lifecycle_p1hfg", {}).get("hedge_state") in (None, "")
    assert preview["strategy"]["planned_long_qty"] == _PLANNED_QTY
    assert preview["strategy"]["initial_long_tp_price"] == _INITIAL_TP
    assert "confirmed_entry_fill_price" not in preview["strategy"]
    assert {line["sim_drawing_id"] for line in preview["action_lines"]} == drawing_ids_before
    for line in preview["action_lines"]:
        assert line.get("exchange_order_id") is None
    assert int(cleaned["trade_generation"]) >= 3


def test_three_consecutive_trades_unique_hedge_links(env):
    preview = _preview(trade_generation=0)
    sess: dict = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 0,
        "entry_order_link_generation": 1,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
    }
    hedge_links: list[str] = []
    for _ in range(3):
        out = prepare_automatic_clean_start_for_real_trade(
            sess,
            preview,
            symbol=_SYM,
            live_setup_id=_SID,
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            open_orders=[],
        )
        assert out.get("blocked") is not True
        sess = dict(out["session"])
        gen = int(sess["trade_generation"])
        prep = prepare_sell_stop_market_conditional(
            symbol=_SYM,
            live_setup_id=_SID,
            live_line_ref=_HEDGE_REF,
            revision=int(preview.get("revision") or 1),
            hedge_action="hedge_open_50",
            trigger_price=Decimal("0.04803"),
            trigger_direction="down",
            qty=Decimal("250"),
            session_doc=sess,
        )
        link = str(prep.get("order_link_id") or "")
        hedge_links.append(link)
        assert link == compact_order_link_id(_BASE, "hedge-open-50", generation=gen)
        assert not sess.get("order_map")
        assert not sess.get("confirmed_position_snapshot")
        sess = _flat_stale_session(trade_generation=gen, entry_gen=int(sess.get("entry_order_link_generation") or 1))

    assert len(hedge_links) == len(set(hedge_links))


def _worker_stale_trade_generation(recorded: int | None, session_trade_gen: int) -> str | None:
    if recorded is not None and recorded != session_trade_gen:
        return "stale_trade_generation"
    return None


def test_stale_trade_generation_fill_rejected_after_clean_start():
    sess = _flat_stale_session(trade_generation=4)
    preview = _preview(trade_generation=3)
    out = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    new_gen = int(out["session"]["trade_generation"])
    assert _worker_stale_trade_generation(3, new_gen) == "stale_trade_generation"
    assert _worker_stale_trade_generation(new_gen, new_gen) is None


def test_archive_preserves_terminal_records(env):
    sess = _flat_stale_session(trade_generation=7)
    path = archive_trade_execution_state(sess, symbol=_SYM, live_setup_id=_SID, preview=_preview())
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["trade_generation"] == 7
    assert payload["session"]["terminal_entry_records"]
    assert payload["session"]["order_map"][LIVE_ENTRY_REF]["order_id"] == "old-entry"