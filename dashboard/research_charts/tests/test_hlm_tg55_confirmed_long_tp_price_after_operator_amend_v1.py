"""TG55 — confirmed long_tp price in state after operator BE exit amend (stale REST reconcile)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_be_exit_operator_persist_v1 import _persist_operator_exit_leg_session
from research_charts.hlm_live_real_exit_status_v1 import enrich_real_exit_status_fields
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_BASE = "hlm-tg55"
_LIVE = f"{_BASE}-live"
_TG = 55
_STALE = "0.04972"
_AMENDED = "0.04979"


@pytest.fixture
def tg55_env(tmp_path, monkeypatch):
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
    yield


def _be_session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "state_revision": 14475,
        "confirmed_position_snapshot": {"ledger_revision": "1", "position_revision": "1"},
        "exit_legs": {
            "long_tp": {
                "confirmed_price": _STALE,
                "exchange_confirmed_price": _STALE,
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
            },
            "short_sl": {
                "confirmed_price": _STALE,
                "exchange_confirmed_price": _STALE,
                "confirmation_status": "exchange_confirmed",
                "ws_confirmed": True,
            },
        },
        "accounting": {"long_qty": "500", "short_qty": "250"},
    }


def _submit_ok() -> dict:
    return {
        "ok": True,
        "exchange_success": True,
        "actual_exchange_writes": 1,
        "confirm": {"ok": True},
        "cancel_replace_plan": {},
    }


@pytest.fixture
def stale_reconcile_long_tp(monkeypatch):
    """Simulate immediate post-amend REST still showing prior long TP (TG55 live)."""

    def _reconcile(_ex, *, symbol, leg, requested):
        if leg == "long_tp":
            return _STALE, "exchange_confirmed", {"rest_trading_stop_price": _STALE}
        return requested, "exchange_confirmed", {}

    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_leg_v1.reconcile_trading_stop_price",
        _reconcile,
    )


def test_operator_long_tp_amend_updates_confirmed_despite_stale_rest(tg55_env, stale_reconcile_long_tp):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_be_session(), root=root)

    out = _persist_operator_exit_leg_session(
        _SYM,
        _LIVE,
        leg="long_tp",
        leg_row=dict((load_real_session(_SYM, _LIVE, root=root) or {}).get("exit_legs", {}).get("long_tp") or {}),
        confirmed_price=_AMENDED,
        applied_exit_revision=None,
        exec_root=root,
        out_submit=_submit_ok(),
        executor=MagicMock(),
    )
    assert out.get("ok") is True
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    long_leg = (after.get("exit_legs") or {}).get("long_tp") or {}
    short_leg = (after.get("exit_legs") or {}).get("short_sl") or {}
    assert (after.get("manual_exit_overrides") or {}).get("long_tp") == _AMENDED
    assert long_leg.get("confirmed_price") == _AMENDED
    assert long_leg.get("exchange_confirmed_price") == _AMENDED
    assert short_leg.get("confirmed_price") == _STALE

    status = enrich_real_exit_status_fields(
        {},
        symbol=_SYM,
        setup_id=_LIVE,
        session=after,
    )
    exit_levels = status.get("exit_levels") or {}
    legs_panel = ((status.get("exit_orders") or {}).get("legs") or {}).get("long_tp") or {}
    assert exit_levels.get("long_tp_price") == _AMENDED
    assert legs_panel.get("confirmed_price") == _AMENDED
    assert exit_levels.get("short_sl_price") == _STALE


def test_short_sl_persist_still_sets_confirmed_when_reconcile_fresh(tg55_env, stale_reconcile_long_tp):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    save_real_session(_be_session(), root=root)
    out = _persist_operator_exit_leg_session(
        _SYM,
        _LIVE,
        leg="short_sl",
        leg_row={},
        confirmed_price=_AMENDED,
        applied_exit_revision=None,
        exec_root=root,
        out_submit=_submit_ok(),
        executor=MagicMock(),
    )
    assert out.get("ok") is True
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    short_leg = (after.get("exit_legs") or {}).get("short_sl") or {}
    assert short_leg.get("confirmed_price") == _AMENDED
    long_leg = (after.get("exit_legs") or {}).get("long_tp") or {}
    assert long_leg.get("confirmed_price") == _STALE


def test_rejected_exit_drag_does_not_update_confirmed(tg55_env, stale_reconcile_long_tp, monkeypatch):
    save_real_session(_be_session())
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_emergency_v1._qtys_from_reconcile",
        lambda _rec, **k: (__import__("decimal").Decimal("500"), __import__("decimal").Decimal("250")),
    )

    class _Ex:
        def reconcile_positions(self, *, symbol: str) -> dict:
            return {"ok": True, "positions": []}

        def execute_exit_drag(self, **kwargs) -> dict:
            return {"ok": False, "exchange_success": False, "ret_code": 10001}

    sess = HlmLiveRealSession(
        symbol=_SYM,
        live_setup_id=_LIVE,
        preview={"symbol": _SYM, "live_setup_id": _LIVE, "hedge_setup_id": _BASE},
        preview_root=None,
        executor=_Ex(),
    )
    sess._audit = lambda *a, **k: None  # type: ignore[method-assign]
    out = sess.execute_exit_drag(leg="long_tp", new_price=_AMENDED)
    assert out.get("exchange_succeeded") is False
    after = load_real_session(_SYM, _LIVE) or {}
    long_leg = (after.get("exit_legs") or {}).get("long_tp") or {}
    assert long_leg.get("confirmed_price") == _STALE
    assert not (after.get("manual_exit_overrides") or {}).get("long_tp")