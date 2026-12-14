"""Regression: restore reconcile before hedge prep on priority WS dispatch (production failure 2026-12-05)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED, HEDGE_REJECTED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

from research_charts.tests.test_hlm_p1hfld_real_hedge_dispatch_v1 import (
    _BASE,
    _ENTRY_OID,
    _GEN,
    _HEDGE_REF,
    _HedgeDispatchFakeOM,
    _SID,
    _SYM,
    _pending_doc,
    _preview,
    p1hfld_env,
)


def _patch_verified_exchange(monkeypatch, om: _HedgeDispatchFakeOM):
    """Fake OM + executor wiring without mocking reconcile_exchange_snapshot (verified path)."""
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot

    ex = HlmLiveRealExecutor(order_manager=om)
    monkeypatch.setattr(
        "research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager",
        lambda **k: om,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._load_order_manager",
        lambda: om,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealExecutor",
        lambda *a, **k: ex,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor",
        lambda *a, **k: ex,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda sym, executor: WorkerOpenOrdersSnapshot(ok=True, orders=tuple(), source="test"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": True, "status": "New", "order_id": "hedge-oid-1"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    # Autonomous worker binds flat lifecycle directly (Workstream C).
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    import time

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    def _live_prices(symbol: str, **kwargs):
        return LivePriceSnapshot(
            symbol=symbol.upper(),
            last_price=Decimal("0.05589"),
            mark_price=Decimal("0.05589"),
            source="verified_hedge_restore_test",
            fetched_at=time.time(),
            max_age_sec=kwargs.get("max_age_sec") or 30,
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        _live_prices,
    )
    return ex


def test_reconcile_snapshot_never_injects_strategy_limit_as_last_price(p1hfld_env, monkeypatch):
    """Position reconcile must not put limit_price into exchange_snapshot_ref Last/Mark."""
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_verified_exchange(monkeypatch, om)
    save_preview(_preview_stale_zero_long_ref(), root=p1hfld_env["preview"])
    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    sess.reconcile_exchange_snapshot()
    ref = sess.preview.get("exchange_snapshot_ref") or {}
    assert ref.get("long_qty") == "400"
    assert "limit_price" not in ref
    assert ref.get("last_price") is None
    assert ref.get("mark_price") is None


def test_hedge_prepare_trigger_guard_uses_live_fetch_when_snap_has_no_last(p1hfld_env, monkeypatch):
    """After qty-only reconcile (no Last in ref), trigger guard uses fetch_live_price_snapshot."""
    from research_charts.hlm_live_conditional_prepare_v1 import prepare_line_order
    from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot

    live_last = {"value": None}

    def _fetch(symbol: str, **kwargs):
        from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
        import time

        live_last["value"] = Decimal("0.05650")
        return LivePriceSnapshot(
            symbol=symbol.upper(),
            last_price=live_last["value"],
            mark_price=Decimal("0.05650"),
            source="test_guard",
            fetched_at=time.time(),
            max_age_sec=float(kwargs.get("max_age_sec") or 2),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        _fetch,
    )
    preview = _preview()
    preview["strategy"]["limit_price"] = "0.05589"
    line = next(x for x in preview["action_lines"] if x.get("live_line_ref") == _HEDGE_REF)
    snap = LiveExchangeSnapshot(
        symbol=_SYM,
        data_source="TEST",
        variant="B",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("400"),
        last_price=None,
        mark_price=None,
        open_orders=[],
    )
    prep = prepare_line_order(line=line, preview=preview, snap=snap)
    assert live_last["value"] is not None
    assert prep.get("ok") is True
    assert live_last["value"] == Decimal("0.05650")


def _preview_stale_zero_long_ref() -> dict:
    """Reproduces production preview: exchange_snapshot_ref still flat after limit fill."""
    p = _preview()
    p["exchange_snapshot_ref"] = {
        "data_source": "EXCHANGE_RECONCILE",
        "variant": "A",
        "long_qty": "0",
        "short_qty": "0",
        "open_orders": [],
    }
    rebuild_order_preparation(
        p,
        body={
            "readiness_variant": "A",
            "exchange_snapshot": dict(p["exchange_snapshot_ref"]),
        },
    )
    hedge_rows = [x for x in (p.get("prepared_orders") or []) if x.get("live_line_ref") == _HEDGE_REF]
    assert len(hedge_rows) == 1
    assert hedge_rows[0].get("ok") is False
    assert hedge_rows[0].get("error") == "no_confirmed_long"
    return p


def test_stale_snapshot_ref_priority_submit_reconciles_before_prep(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_verified_exchange(monkeypatch, om)
    save_preview(_preview_stale_zero_long_ref(), root=p1hfld_env["preview"])
    doc = {
        **_pending_doc(),
        "real_session_active": True,
        "pending_entry_session_active": False,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
    }
    save_real_session(doc, root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    out = sess.submit_line_order(
        live_line_ref=_HEDGE_REF,
        body={
            "priority_hedge_dispatch": True,
            "confirmed_long_qty": "400",
            "readiness_variant": "B",
            "exchange_snapshot_reuse": {"variant": "B", "open_orders": []},
        },
    )
    assert out.get("ok") is True, out
    assert int(out.get("actual_exchange_writes") or 0) == 1
    timing = out.get("hedge_line_timing") or {}
    marks = timing.get("perf_marks") or {}
    assert "position_read_end" in marks
    assert "position_read_skipped" not in marks
    preview_after = sess.preview
    ref = preview_after.get("exchange_snapshot_ref") or {}
    assert Decimal(str(ref.get("long_qty") or "0")) > 0
    hedge_prep = next(p for p in preview_after.get("prepared_orders") or [] if p.get("live_line_ref") == _HEDGE_REF)
    assert hedge_prep.get("ok") is True
    hedge_posts = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell"]
    assert len(hedge_posts) == 1


def test_production_regression_ws_priority_full_worker_path(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    _patch_verified_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview_stale_zero_long_ref(), root=p1hfld_env["preview"])

    hint = {
        "exec_id": "829909ce-1331-5add-9278-2508a5737d67",
        "exec_time": "1796467620049",
        "symbol": _SYM,
        "live_setup_id": _SID,
        "confirmed_long_qty": "400",
        "long_qty_probe": "400",
    }
    out = reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    assert out.get("reconcile_deferred") != "setup_lock_busy", out
    assert (out.get("pending_entry_reconcile") or {}).get("promoted_to_real_session") is True
    tick = out.get("worker_tick") or {}
    assert int(out.get("actual_exchange_writes") or 0) == 1
    hedge_posts = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell"]
    assert len(hedge_posts) == 1
    session = load_real_session(_SYM, _SID, root=p1hfld_env["real_exec"]) or {}
    assert (session.get("order_map") or {}).get(_HEDGE_REF, {}).get("order_id")
    lc = session.get("hedge_lifecycle_p1hfg") or {}
    assert lc.get("hedge_state") not in (HEDGE_REJECTED, None)


def test_no_confirmed_long_blocks_priority_hedge_create(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="0")
    _patch_verified_exchange(monkeypatch, om)
    save_preview(_preview(), root=p1hfld_env["preview"])
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": _SID,
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "order_map": {LIVE_ENTRY_REF: {"order_id": _ENTRY_OID}},
            "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
        },
        root=p1hfld_env["real_exec"],
    )
    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    out = sess.submit_line_order(
        live_line_ref=_HEDGE_REF,
        body={"priority_hedge_dispatch": True, "confirmed_long_qty": "400", "readiness_variant": "B"},
    )
    assert out.get("ok") is False
    assert out.get("reason") == "no_confirmed_long" or out.get("error") == "no_prepared_order"
    assert not [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell"]


def test_duplicate_ws_priority_wake_single_hedge_create(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    _patch_verified_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview_stale_zero_long_ref(), root=p1hfld_env["preview"])
    hint = {"exec_id": "exec-a", "symbol": _SYM, "live_setup_id": _SID}
    reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    save_real_session(
        {
            **(load_real_session(_SYM, _SID, root=p1hfld_env["real_exec"]) or {}),
            "real_session_active": True,
            "pending_entry_session_active": False,
            "entry_submit_status": "ORDER_CONFIRMED",
            "order_map": {_HEDGE_REF: {"order_id": "hedge-oid-1", "order_link_id": "lnk1"}},
        },
        root=p1hfld_env["real_exec"],
    )
    reconcile_owned_session(_SYM, _SID, wake_hint={**hint, "exec_id": "exec-b"}, exec_root=p1hfld_env["real_exec"])
    hedge_posts = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell"]
    assert len(hedge_posts) == 1


def test_worker_tick_market_entry_no_long_skips_hedge_writes(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="0")
    ex = _patch_verified_exchange(monkeypatch, om)
    preview = _preview()
    session = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
    }
    acc = MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0"))
    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=session,
        accounting=acc,
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=lambda live_line_ref: HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"]).submit_line_order(
            live_line_ref=live_line_ref,
            body={"priority_hedge_dispatch": True, "confirmed_long_qty": "0"},
        ),
    )
    assert int(out.get("actual_exchange_writes") or 0) == 0
    assert not [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell"]


@pytest.fixture
def restored_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso-r")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1"})
    yield paths