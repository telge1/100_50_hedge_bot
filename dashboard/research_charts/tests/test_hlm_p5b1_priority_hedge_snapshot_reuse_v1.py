"""P5B.1 — priority hedge submit reuses confirmed snapshot (R1/R2), no duplicate REST."""

from __future__ import annotations

from decimal import Decimal
import time

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_store_v1 import save_preview

from research_charts.tests.test_hlm_p1hfld_real_hedge_dispatch_v1 import (
    _ENTRY_OID,
    _GEN,
    _HEDGE_REF,
    _HedgeDispatchFakeOM,
    _SID,
    _SYM,
    _preview,
    p1hfld_env,
)
from research_charts.tests.test_hlm_verified_hedge_create_path_restored_v1 import _preview_stale_zero_long_ref


def _confirmed_session_doc(*, trade_generation: int = _GEN, long_qty: str = "400", ledger_revision: str = "lr-p5b1-a") -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_generation,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": _ENTRY_OID}},
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": trade_generation,
            "long_qty": long_qty,
            "short_qty": "0",
            "long_avg": "0.05589",
            "short_avg": None,
            "ledger_revision": ledger_revision,
            "position_revision": f"pos-{ledger_revision}",
            "pending_execution_ids": [],
            "reconciliation_blockers": [],
        },
    }


def _priority_body(**extra: object) -> dict:
    body = {
        "priority_hedge_dispatch": True,
        "confirmed_long_qty": "400",
        "readiness_variant": "B",
        "exchange_snapshot_reuse": {"variant": "B", "open_orders": []},
    }
    body.update(extra)
    return body


def _hedge_create_posts(om: _HedgeDispatchFakeOM) -> list[dict]:
    return [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell"]


def _patch_p5b1_exchange(monkeypatch, om: _HedgeDispatchFakeOM) -> HlmLiveRealExecutor:
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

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

    def _live_prices(symbol: str, **kwargs):
        return LivePriceSnapshot(
            symbol=symbol.upper(),
            last_price=Decimal("0.05589"),
            mark_price=Decimal("0.05589"),
            source="p5b1_test",
            fetched_at=time.time(),
            max_age_sec=float(kwargs.get("max_age_sec") or 30),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        _live_prices,
    )
    return ex


def _count_reconcile_positions(ex: HlmLiveRealExecutor) -> int:
    return int(getattr(ex, "_p5b1_reconcile_positions_calls", 0))


def _wrap_reconcile_counter(ex: HlmLiveRealExecutor) -> None:
    _orig = ex.reconcile_positions

    def _counting_reconcile(*args, **kwargs):
        ex._p5b1_reconcile_positions_calls = int(getattr(ex, "_p5b1_reconcile_positions_calls", 0)) + 1
        return _orig(*args, **kwargs)

    ex.reconcile_positions = _counting_reconcile  # type: ignore[method-assign]


def test_confirmed_snapshot_reuse_skips_reconcile_positions(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_p5b1_exchange(monkeypatch, om)
    _wrap_reconcile_counter(ex)
    save_preview(_preview_stale_zero_long_ref(), root=p1hfld_env["preview"])
    save_real_session(_confirmed_session_doc(), root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    out = sess.submit_line_order(live_line_ref=_HEDGE_REF, body=_priority_body())
    assert out.get("ok") is True, out
    assert _count_reconcile_positions(ex) == 0
    timing = out.get("hedge_line_timing") or {}
    assert "position_read_skipped" in (timing.get("perf_marks") or {})
    posts = _hedge_create_posts(om)
    assert len(posts) == 1
    assert Decimal(str(posts[0].get("qty") or "0")) == Decimal("200")


def test_stale_preview_without_confirmed_snapshot_still_reconciles(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_p5b1_exchange(monkeypatch, om)
    _wrap_reconcile_counter(ex)
    save_preview(_preview_stale_zero_long_ref(), root=p1hfld_env["preview"])
    doc = _confirmed_session_doc()
    doc.pop("confirmed_position_snapshot")
    save_real_session(doc, root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    out = sess.submit_line_order(live_line_ref=_HEDGE_REF, body=_priority_body())
    assert out.get("ok") is True, out
    assert _count_reconcile_positions(ex) == 1
    timing = out.get("hedge_line_timing") or {}
    assert "position_read_skipped" not in (timing.get("perf_marks") or {})


def test_trade_generation_mismatch_disables_reuse(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_p5b1_exchange(monkeypatch, om)
    _wrap_reconcile_counter(ex)
    save_preview(_preview(), root=p1hfld_env["preview"])
    doc = _confirmed_session_doc()
    doc["confirmed_position_snapshot"]["trade_generation"] = _GEN + 1
    save_real_session(doc, root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    body = _priority_body()
    sess.submit_line_order(live_line_ref=_HEDGE_REF, body=body)
    assert _count_reconcile_positions(ex) >= 1


def test_incomplete_reuse_payload_disables_reuse(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_p5b1_exchange(monkeypatch, om)
    _wrap_reconcile_counter(ex)
    save_preview(_preview(), root=p1hfld_env["preview"])
    save_real_session(_confirmed_session_doc(), root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    body = _priority_body()
    body.pop("exchange_snapshot_reuse")
    sess.submit_line_order(live_line_ref=_HEDGE_REF, body=body)
    assert _count_reconcile_positions(ex) >= 1


def test_pending_execution_ids_block_reuse(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_p5b1_exchange(monkeypatch, om)
    _wrap_reconcile_counter(ex)
    save_preview(_preview(), root=p1hfld_env["preview"])
    doc = _confirmed_session_doc()
    doc["confirmed_position_snapshot"]["pending_execution_ids"] = ["exec-pending"]
    save_real_session(doc, root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    sess.submit_line_order(live_line_ref=_HEDGE_REF, body=_priority_body())
    assert _count_reconcile_positions(ex) >= 1


def test_confirmed_long_qty_mismatch_blocks_reuse_and_submit(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400")
    ex = _patch_p5b1_exchange(monkeypatch, om)
    _wrap_reconcile_counter(ex)
    save_preview(_preview(), root=p1hfld_env["preview"])
    save_real_session(_confirmed_session_doc(long_qty="400"), root=p1hfld_env["real_exec"])

    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
    sess.executor = ex
    out = sess.submit_line_order(
        live_line_ref=_HEDGE_REF,
        body=_priority_body(confirmed_long_qty="300"),
    )
    assert _count_reconcile_positions(ex) >= 1
    timing = out.get("hedge_line_timing") or {}
    assert "position_read_skipped" not in (timing.get("perf_marks") or {})


def test_identical_hedge_create_between_reuse_and_reconcile_paths(p1hfld_env, monkeypatch):
    """Same exchange long → same hedge create payload whether reuse or REST reconcile."""
    baseline_posts: list[dict] = []
    for use_confirmed in (False, True):
        om = _HedgeDispatchFakeOM(long_qty="400")
        ex = _patch_p5b1_exchange(monkeypatch, om)
        save_preview(_preview(), root=p1hfld_env["preview"])
        if use_confirmed:
            save_real_session(_confirmed_session_doc(), root=p1hfld_env["real_exec"])
        else:
            save_real_session(
                {
                    "symbol": _SYM,
                    "live_setup_id": _SID,
                    "trade_generation": _GEN,
                    "real_session_active": True,
                    "entry_submit_status": "ORDER_CONFIRMED",
                    "order_map": {LIVE_ENTRY_REF: {"order_id": _ENTRY_OID}},
                    "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
                },
                root=p1hfld_env["real_exec"],
            )
        sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=p1hfld_env["preview"])
        sess.executor = ex
        body = _priority_body() if use_confirmed else {
            "priority_hedge_dispatch": True,
            "readiness_variant": "B",
        }
        out = sess.submit_line_order(live_line_ref=_HEDGE_REF, body=body)
        assert out.get("ok") is True, out
        posts = _hedge_create_posts(om)
        assert len(posts) == 1
        if not baseline_posts:
            baseline_posts.append(posts[0])
        else:
            for key in ("side", "qty", "triggerPrice", "positionIdx", "orderType"):
                assert posts[0].get(key) == baseline_posts[0].get(key)