"""TG28-B2 — BE exit drag session persist via mutate_real_session."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from research_charts.hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
from research_charts.hlm_live_be_exit_operator_persist_v1 import (
    _persist_operator_exit_leg_session,
    project_confirmed_be_exit_leg_to_exit_state,
)
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, mutate_real_session, save_real_session
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_BASE = "hlm-tg28b2"
_LIVE = f"{_BASE}-live"
_TG = 28


@pytest.fixture
def tg28b2_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            long_tp_price=Decimal("0.05031"),
            short_sl_price=Decimal("0.05029"),
            applied_revision="be-rev-1",
            dynamic_exits_armed=True,
            initial_long_tp_price=Decimal("0.05024"),
            setup_completed=False,
            deferred_disabled=False,
        )
    )
    yield


def _be_session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "state_revision": 4886,
        "exit_legs": {
            "long_tp": {
                "confirmed_price": "0.05031",
                "exchange_confirmed_price": "0.05031",
                "confirmation_status": "exchange_confirmed",
            },
            "short_sl": {
                "confirmed_price": "0.05029",
                "exchange_confirmed_price": "0.05029",
                "confirmation_status": "exchange_confirmed",
            },
        },
        "accounting": {"long_qty": "500", "short_qty": "250"},
    }


def _submit_ok(*, price: str) -> dict:
    return {
        "ok": True,
        "exchange_success": True,
        "actual_exchange_writes": 1,
        "confirm": {"ok": True},
        "cancel_replace_plan": {},
    }


@pytest.fixture
def mock_reconcile_price(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_leg_v1.reconcile_trading_stop_price",
        lambda _ex, *, symbol, leg, requested: (requested, "exchange_confirmed", {}),
    )


def test_persist_be_long_tp_survives_worker_revision_bump(tg28b2_env, mock_reconcile_price):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_be_session(), root=root)

    def worker_tick(doc: dict) -> None:
        doc["worker_be_tick"] = True

    mutate_real_session(_SYM, _LIVE, worker_tick, root=root)

    out = _persist_operator_exit_leg_session(
        _SYM,
        _LIVE,
        leg="long_tp",
        leg_row={},
        confirmed_price="0.05033",
        applied_exit_revision=None,
        exec_root=root,
        out_submit=_submit_ok(price="0.05033"),
        executor=MagicMock(),
    )
    assert out.get("ok") is True
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after.get("worker_be_tick") is True
    assert (after.get("manual_exit_overrides") or {}).get("long_tp") == "0.05033"
    short_leg = (after.get("exit_legs") or {}).get("short_sl") or {}
    assert short_leg.get("exchange_confirmed_price") == "0.05029"


def test_persist_be_short_sl_independent_leg(tg28b2_env, mock_reconcile_price):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_be_session(), root=root)
    out = _persist_operator_exit_leg_session(
        _SYM,
        _LIVE,
        leg="short_sl",
        leg_row={},
        confirmed_price="0.05027",
        applied_exit_revision=None,
        exec_root=root,
        out_submit=_submit_ok(price="0.05027"),
        executor=MagicMock(),
    )
    assert out.get("ok") is True
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert (after.get("manual_exit_overrides") or {}).get("short_sl") == "0.05027"
    long_leg = (after.get("exit_legs") or {}).get("long_tp") or {}
    assert long_leg.get("exchange_confirmed_price") == "0.05031"


def test_execute_exit_drag_two_consecutive_long_tp_amends(tg28b2_env, mock_reconcile_price, monkeypatch):
    save_real_session(_be_session())
    writes: list[str] = []

    class _Ex:
        def reconcile_positions(self, *, symbol: str) -> dict:
            return {"ok": True, "positions": []}

        def execute_exit_drag(self, **kwargs) -> dict:
            writes.append(format(kwargs["new_price"], "f"))
            return _submit_ok(price=format(kwargs["new_price"], "f"))

    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_emergency_v1._qtys_from_reconcile",
        lambda _rec, **k: (Decimal("500"), Decimal("250")),
    )
    sess = HlmLiveRealSession(
        symbol=_SYM,
        live_setup_id=_LIVE,
        preview={"symbol": _SYM, "live_setup_id": _LIVE, "hedge_setup_id": _BASE},
        preview_root=None,
        executor=_Ex(),
    )
    sess._audit = lambda *a, **k: None  # type: ignore[method-assign]

    first = sess.execute_exit_drag(leg="long_tp", new_price="0.05032")
    second = sess.execute_exit_drag(leg="long_tp", new_price="0.05034")
    assert first.get("exchange_succeeded") is True
    assert second.get("exchange_succeeded") is True
    assert int(second.get("state_revision") or 0) > int(first.get("state_revision") or 0)
    after = load_real_session(_SYM, _LIVE) or {}
    assert (after.get("manual_exit_overrides") or {}).get("long_tp") == "0.05034"
    assert len(writes) == 2


def test_execute_exit_drag_two_consecutive_short_sl_amends(tg28b2_env, mock_reconcile_price, monkeypatch):
    save_real_session(_be_session())
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_emergency_v1._qtys_from_reconcile",
        lambda _rec, **k: (Decimal("500"), Decimal("250")),
    )

    class _Ex:
        def reconcile_positions(self, *, symbol: str) -> dict:
            return {"ok": True, "positions": []}

        def execute_exit_drag(self, **kwargs) -> dict:
            return _submit_ok(price=format(kwargs["new_price"], "f"))

    sess = HlmLiveRealSession(
        symbol=_SYM,
        live_setup_id=_LIVE,
        preview={"symbol": _SYM, "live_setup_id": _LIVE, "hedge_setup_id": _BASE},
        preview_root=None,
        executor=_Ex(),
    )
    sess._audit = lambda *a, **k: None  # type: ignore[method-assign]
    first = sess.execute_exit_drag(leg="short_sl", new_price="0.05028")
    second = sess.execute_exit_drag(leg="short_sl", new_price="0.05026")
    assert first.get("ok") is True and second.get("ok") is True
    after = load_real_session(_SYM, _LIVE) or {}
    assert (after.get("manual_exit_overrides") or {}).get("short_sl") == "0.05026"
    long_leg = (after.get("exit_legs") or {}).get("long_tp") or {}
    assert long_leg.get("exchange_confirmed_price") == "0.05031"


def test_exit_service_drag_success_follows_real_exit(tg28b2_env, monkeypatch):
    from research_charts.hlm_exit_overlays_v1 import overlay_id
    from research_charts.hlm_exit_service_v1 import handle_exit_chart_event

    save_real_session(_be_session())
    ws = SimpleNamespace(symbol=_SYM)
    st = {"symbol": _SYM, "hedge_setup_id": _BASE, "combined_be": {"price": "0.05030", "calculation_status": "ok"}}
    monkeypatch.setattr("research_charts.hlm_hedge_service_v1.hlm_status", lambda *a, **k: st)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.hlm_dev.sim_mode_enabled", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_exit_service_v1._short_open",
        lambda status: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_exit_service_v1._be_unavailable",
        lambda status: False,
    )
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.exit_orders_enabled", lambda: False)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda *_a, **_k: True,
    )
    ws.snapshot = lambda: {"symbol": _SYM}

    with patch(
        "research_charts.hlm_live_service_v1.live_real_exit_drag",
        return_value={"ok": False, "exchange_succeeded": False, "error": "exchange_rejected"},
    ):
        out = handle_exit_chart_event(
            ws,
            {
                "type": "drag",
                "overlay_id": overlay_id(_BASE, "long_tp"),
                "price": "0.05035",
                "symbol": _SYM,
            },
        )
    assert out.get("success") is False
    assert (out.get("real_exit_drag") or {}).get("ok") is False
    state = load_exit_state(_BASE, symbol=_SYM)
    assert state is not None
    assert format(state.long_tp_price, "f") == "0.05031"


def test_project_confirmed_be_exit_leg_aligns_exit_state(tg28b2_env):
    sess = _be_session()
    out = project_confirmed_be_exit_leg_to_exit_state(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        leg="long_tp",
        confirmed_price="0.05040",
        session_doc=sess,
    )
    assert out.get("ok") is True
    state = load_exit_state(_BASE, symbol=_SYM)
    assert state is not None
    assert format(state.long_tp_price, "f") in ("0.05040", "0.0504")
    assert format(state.short_sl_price, "f") == "0.05029"