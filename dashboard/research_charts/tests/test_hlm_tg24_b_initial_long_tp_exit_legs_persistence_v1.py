"""TG24-B — initial LONG TP exit_legs survive same-tick worker session writes."""

from __future__ import annotations

import json
from collections import deque
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_initial_long_tp_operator_amend_v1 import execute_initial_long_tp_operator_amend
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_preview_strategy_editable_v1 import initial_long_tp_exchange_amend_editable
from research_charts.hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _preview,
)

_SYM = "DOGEUSDT"
_BASE = "hlm-tg24b"
_LIVE = f"{_BASE}-live"
_TP = "0.05019"
_TG = 24

_REPO = Path(__file__).resolve().parents[3]
_TG24_PREVIEW = (
    _REPO
    / "dashboard/research_charts/user_data/hlm_live_preview_v1/"
    "DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json"
)


@pytest.fixture
def tg24b_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal(_TP))
    yield


def _ledger() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.04991"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="4f90192623ddf102",
        data_source="TEST",
        accounting_status="ok",
    )


def _tg24_shaped_session() -> dict:
    ledger = _ledger()
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "trade_generation": _TG,
        "ledger_revision": ledger.ledger_revision,
        "position_revision": "b9db347c67bcf11cbd75",
        "long_qty": "500",
        "short_qty": "0",
        "long_avg": "0.04991",
        "short_avg": None,
        "fill_count": 1,
    }
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "dynamic_exits_armed": False,
        "exit_legs": {},
        "entry_submit_status": "ORDER_CONFIRMED",
        "confirmed_position_snapshot": snap,
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_PREPARED,
            "tp_state": None,
        },
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
        },
        "order_map": {
            "live-entry": {
                "order_id": "f6fccc35-0bbe-4c87-8a8b-83e069734f85",
                "trade_generation": _TG,
                "confirmed_limit_price": "0.04991",
            }
        },
    }


def _preview_doc() -> dict:
    if _TG24_PREVIEW.is_file():
        raw = json.loads(_TG24_PREVIEW.read_text(encoding="utf-8"))
        strat = dict(raw.get("strategy") or {})
        strat["initial_long_tp_price"] = _TP
        strat["exit_phase"] = "initial"
        return {
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "hedge_setup_id": _BASE,
            "strategy": strat,
            "chart_line_unified": raw.get("chart_line_unified") or {
                "hedge_action": "initial_long_tp",
                "drawing_id": "d-fbe26598714f",
                "trigger_price_exchange": _TP,
            },
            "action_lines": raw.get("action_lines") or [],
        }
    base = _preview()
    base["live_setup_id"] = _LIVE
    base["hedge_setup_id"] = _BASE
    base["strategy"] = {"initial_long_tp_price": _TP, "exit_phase": "initial"}
    base["chart_line_unified"] = {
        "hedge_action": "initial_long_tp",
        "drawing_id": "d-init-tp-tg24b",
        "trigger_price_exchange": _TP,
    }
    return base


def _persist_preview(preview: dict) -> None:
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    save_preview(preview, root=resolve_live_preview_dir())


def _wire_worker_tick(monkeypatch, *, preview: dict, om: InitialTpTransportOM) -> HlmWorkerEngine:
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _ledger()
    st.mark_startup_authority_established(_TG)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._message_queue",
        lambda: deque(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: engine,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed",
        lambda: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.ensure_worker_accounting_matches_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.maybe_correct_phantom_worker_short",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {
            "ok": True,
            "skipped": True,
            "confirmed": True,
            "actual_exchange_writes": 0,
        },
    )
    import research_charts.hlm_hedge_worker_snapshot_v1 as hwm

    monkeypatch.setattr(hwm, "should_run_p1hfg_worker_tick", lambda **kw: (False, "test_skip_p1hfg"))
    monkeypatch.setattr(
        hwm,
        "fetch_worker_open_orders",
        lambda sym, executor: hwm.WorkerOpenOrdersSnapshot(ok=True, orders=(), source="test"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: preview,
    )
    monkeypatch.setattr(
        "research_charts.hlm_v2_ws_rest_confirmation_bridge_v1.apply_productive_ws_rest_tick",
        lambda **kw: None,
    )
    return engine


def test_worker_tick_tg24_shaped_session_retains_confirmed_long_tp_exit_leg(tg24b_env, monkeypatch):
    """Full process_real_worker_tick: initial TP write + closure tick must not wipe exit_legs."""
    save_real_session(_tg24_shaped_session())
    preview = _preview_doc()
    _persist_preview(preview)
    om = InitialTpTransportOM()
    om._long_qty = "500"
    om._long_tp = ""
    _wire_worker_tick(monkeypatch, preview=preview, om=om)
    ex = _executor(om)

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_BASE,
        executor=ex,
        observe_only=False,
        open_orders=[],
    )
    assert out.get("ok") is not False
    assert len(om.trading_stop_posts) >= 1
    assert Decimal(str(om.trading_stop_posts[0].get("takeProfit"))) == Decimal(_TP)

    loaded = load_real_session(_SYM, _LIVE) or {}
    legs = loaded.get("exit_legs") or {}
    assert leg_is_exchange_confirmed(legs.get("long_tp")), loaded
    assert Decimal(str(legs["long_tp"]["exchange_confirmed_price"])) == Decimal(_TP)
    assert loaded.get("applied_exit_revision")
    assert "long_tp" in str(loaded.get("applied_exit_revision"))


def test_server_editable_flag_and_frontend_drag_routes_operator_amend(tg24b_env, monkeypatch):
    save_real_session(_tg24_shaped_session())
    preview = _preview_doc()
    _persist_preview(preview)
    om = InitialTpTransportOM()
    om._long_qty = "500"
    _wire_worker_tick(monkeypatch, preview=preview, om=om)
    ex = _executor(om)
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_BASE,
        executor=ex,
        observe_only=False,
        open_orders=[],
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    assert initial_long_tp_exchange_amend_editable(loaded, preview) is True
    did = str(preview["chart_line_unified"]["drawing_id"])
    drawing = SimpleNamespace(
        drawing_id=did,
        drawing_type="hline",
        symbol=_SYM,
        price=float(_TP),
        metadata={
            "hedge_action": "initial_long_tp",
            "trigger_direction": "up",
            "hedge_setup_id": _LIVE,
        },
    )
    ws = SimpleNamespace(
        drawings=SimpleNamespace(
            __contains__=lambda _s, _id: _id == did,
            get_drawing=lambda _id: drawing,
            get_drawings=lambda _sym, include_hidden=True: [drawing],
        )
    )
    operator_calls: list[dict] = []

    def _operator_amend(**kwargs):
        operator_calls.append(kwargs)
        return {"ok": True, "actual_exchange_writes": 1, "adapter": "initial_long_tp_operator"}

    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.execute_initial_long_tp_operator_amend",
        _operator_amend,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: {"ok": True},
    )
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir

    preview["revision"] = int(preview.get("revision") or 1)
    out = preview_drag_update_price(
        ws,
        preview=preview,
        body={
            "symbol": _SYM,
            "sim_drawing_id": did,
            "trigger_price": "0.05025",
        },
        preview_root=resolve_live_preview_dir(),
    )
    assert out.get("ok")
    assert operator_calls
    assert operator_calls[0].get("live_setup_id") == _LIVE


def test_operator_amend_trading_stop_after_worker_persisted_leg(tg24b_env, monkeypatch):
    save_real_session(_tg24_shaped_session())
    preview = _preview_doc()
    _persist_preview(preview)
    om = InitialTpTransportOM()
    om._long_qty = "500"
    _wire_worker_tick(monkeypatch, preview=preview, om=om)
    ex = _executor(om)
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_BASE,
        executor=ex,
        observe_only=False,
        open_orders=[],
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    prior = Decimal(str((loaded.get("exit_legs") or {}).get("long_tp", {}).get("exchange_confirmed_price")))
    assert prior == Decimal(_TP)
    om2 = InitialTpTransportOM()
    om2._long_qty = "500"
    om2._long_tp = _TP
    ex2 = _executor(om2)
    fake_sess = SimpleNamespace(
        executor=ex2,
        symbol=_SYM,
        live_setup_id=_LIVE,
        base_setup_id=_BASE,
    )
    new_tp = "0.05025"
    with patch(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
        return_value=fake_sess,
    ):
        amend = execute_initial_long_tp_operator_amend(
            symbol=_SYM,
            live_setup_id=_LIVE,
            operator_price=Decimal(new_tp),
            preview=preview,
            body={"trade_generation": _TG},
        )
    assert amend.get("ok")
    assert not amend.get("blocked")
    if amend.get("skipped"):
        assert amend.get("reason") not in (
            "no_real_session",
            "initial_long_tp_plan_failed",
            "trigger_unchanged",
        )
    else:
        assert len(om2.trading_stop_posts) == 1
        assert Decimal(str(om2.trading_stop_posts[0]["takeProfit"])) == Decimal(new_tp)
        after = load_real_session(_SYM, _LIVE) or {}
        leg_px = (after.get("exit_legs") or {}).get("long_tp", {}).get("exchange_confirmed_price")
        assert Decimal(str(leg_px)) == Decimal(new_tp)


def test_confirmed_leg_not_replaced_by_stale_revision_only_sync(tg24b_env, monkeypatch):
    """Periodic unchanged initial TP sync must not drop an existing confirmed leg."""
    from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync
    from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange

    sess = _tg24_shaped_session()
    sess["exit_legs"] = {
        "long_tp": {
            "confirmed_price": _TP,
            "exchange_confirmed_price": _TP,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    sess["applied_exit_revision"] = f"initial_long_tp:{_TP}:4f90192623ddf102:b9db347c67bcf11cbd75"
    save_real_session(sess)
    preview = _preview_doc()
    ledger = _ledger()
    om = InitialTpTransportOM()
    om._long_qty = "500"
    om._long_tp = _TP
    ex = _executor(om)
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=sess,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=sess["exit_legs"],
    )
    assert prep.get("skip_automatic_sync") or prep.get("ok")
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_BASE,
        accounting=ledger,
        position_snapshot=None,
        existing_legs=dict(sess["exit_legs"]),
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep.get("exit_levels"),
        sync_plan=prep.get("sync_plan"),
        skip_automatic_sync=prep.get("skip_automatic_sync"),
        skip_reason=prep.get("skip_reason"),
        composite_exit_revision=prep.get("composite_exit_revision"),
        session_doc=sess,
    )
    fresh = load_real_session(_SYM, _LIVE) or {}
    assert leg_is_exchange_confirmed((fresh.get("exit_legs") or {}).get("long_tp"))