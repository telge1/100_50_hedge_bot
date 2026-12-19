"""Drawing ownership: persist order, light repair, multi-cycle lifecycle (isolated)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_drawing_ownership_release_v1 import (
    HLM_REAL_OWNER,
    assess_stale_real_hedge_drawing_release,
    build_cached_flat_snapshot_for_drawing_repair,
    maybe_repair_stale_real_hedge_drawings_light,
    release_stale_real_hedge_drawings_for_preview,
    session_real_session_active,
)
from research_charts.hlm_live_drawing_ref_v1 import assert_sim_source_drawing
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_service_v1 import live_drag
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def _terminal_filled():
    return {"ok": True, "terminal_confirmed": True, "status": "Filled"}


def _terminal_unknown():
    return {"ok": False, "terminal_confirmed": False, "status": "Ambiguous"}


def _real_meta(*, action: str, order_id: str, price: str, link: str = "h:bb600d70:cycle"):
    return {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-doge-cycle",
        "hedge_action": action,
        "trigger_direction": "down",
        "owner": HLM_REAL_OWNER,
        "execution_status": "ACTIVE",
        "armed": True,
        "hlm_exchange_order_id": order_id,
        "hlm_exchange_trigger_price": price,
        "hlm_exchange_order_link_id": link,
    }


def _seed_hline(ws, *, action: str, price: float, meta: dict) -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    updated = ws._trp["dc_replace"](d, metadata=dict(meta))
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()
    return str(updated.drawing_id)


@pytest.fixture
def cycle_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    ws = reset_workspace_for_tests()
    sym, sid = "DOGEUSDT", "hlm-doge-cycle-live"
    open_id = _seed_hline(
        ws,
        action="hedge_open_50",
        price=0.04501,
        meta=_real_meta(action="hedge_open_50", order_id="open-oid", price="0.04501"),
    )
    close_id = _seed_hline(
        ws,
        action="hedge_close_25",
        price=0.04327,
        meta=_real_meta(action="hedge_close_25", order_id="tp-oid", price="0.04327", link="h:bb600d70:tp"),
    )
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-cycle",
        "status": "PREVIEW",
        "revision": 1,
        "real_session_active": False,
        "strategy": {"entry_type": "Limit", "planned_long_qty": "400", "limit_price": "0.04447"},
        "exchange_snapshot_ref": {
            "long_qty": "0",
            "short_qty": "0",
            "open_orders_count": 0,
        },
        "action_lines": [
            {
                "live_line_ref": "ll-open",
                "sim_drawing_id": open_id,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04501",
            },
            {
                "live_line_ref": "ll-tp",
                "sim_drawing_id": close_id,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04327",
            },
        ],
    }
    from research_charts.hlm_live_store_v1 import save_preview

    save_preview(preview, root=iso["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        lambda *a, **k: _terminal_filled(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kw: None,
    )
    return {
        "ws": ws,
        "iso": iso,
        "sym": sym,
        "sid": sid,
        "open_id": open_id,
        "close_id": close_id,
        "preview": preview,
    }


def _flat_session(env, *, disk_stale_real_active: bool = False):
    from research_charts.hlm_live_real_store_v1 import save_real_session

    sess = {
        "symbol": env["sym"],
        "live_setup_id": env["sid"],
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-1"}},
        "entry_order_link_generation": 1,
    }
    save_real_session(sess, root=env["iso"]["real_exec"])
    if disk_stale_real_active:
        stale = dict(sess)
        stale["real_session_active"] = True
        save_real_session(stale, root=env["iso"]["real_exec"])
    return sess


def _rebind_real(ws, did: str, *, action: str, order_id: str, price: str):
    d = ws.drawings.get_drawing(did)
    meta = _real_meta(action=action, order_id=order_id, price=price)
    updated = ws._trp["dc_replace"](d, metadata=meta, price=float(price))
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()


def test_session_flag_wins_over_stale_disk(monkeypatch, cycle_env):
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1.real_session_active",
        lambda *a, **k: True,
    )
    sess = {"symbol": "DOGEUSDT", "live_setup_id": "x-live", "real_session_active": False}
    assert session_real_session_active(sess, symbol="DOGEUSDT", live_setup_id="x-live") is False
    elig = assess_stale_real_hedge_drawing_release(
        session=sess,
        drawing_meta=_real_meta(action="hedge_open_50", order_id="o", price="0.04"),
        live_line_ref="ll-open",
        order_map={},
        open_orders=[],
        order_terminal=_terminal_filled(),
    )
    assert elig["ok"] is True


def test_flat_reconcile_persist_before_release_with_stale_disk(monkeypatch, cycle_env):
    env = cycle_env
    ws = env["ws"]
    _flat_session(env, disk_stale_real_active=True)
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1.real_session_active",
        lambda *a, **k: True,
    )
    out = reconcile_flat_position_lifecycle_session(
        symbol=env["sym"],
        live_setup_id=env["sid"],
        session=_flat_session(env),
        executor=MagicMock(),
        preview=dict(env["preview"]),
        preview_root=env["iso"]["preview"],
        persist_preview=True,
        exec_root=env["iso"]["real_exec"],
        exchange_snapshot=_flat_snap(),
        workspace=ws,
        operator="test_persist_order",
    )
    assert out.get("released")
    dr = out.get("drawing_ownership_release") or {}
    assert len(dr.get("released") or []) == 2
    for did in (env["open_id"], env["close_id"]):
        meta = dict(ws.drawings.get_drawing(did).metadata or {})
        assert meta.get("owner") == HLM_SIM_OWNER
        assert_sim_source_drawing(ws, drawing_id=did, symbol="DOGEUSDT")


def test_light_repair_after_interrupt(monkeypatch, cycle_env):
    env = cycle_env
    ws = env["ws"]
    sess = {
        "symbol": env["sym"],
        "live_setup_id": env["sid"],
        "real_session_active": False,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {},
    }
    repair = maybe_repair_stale_real_hedge_drawings_light(
        ws,
        symbol=env["sym"],
        live_setup_id=env["sid"],
        session=sess,
        preview=env["preview"],
        executor=MagicMock(),
    )
    assert repair and len(repair.get("released") or []) == 2


def test_active_real_and_unknown_terminal_block(monkeypatch, cycle_env):
    env = cycle_env
    sess_active = {"symbol": env["sym"], "live_setup_id": env["sid"], "real_session_active": True}
    elig = assess_stale_real_hedge_drawing_release(
        session=sess_active,
        drawing_meta=_real_meta(action="hedge_open_50", order_id="o", price="0.04"),
        live_line_ref="ll-open",
        order_map={},
        open_orders=[],
        order_terminal=_terminal_filled(),
    )
    assert elig["blocked"] and elig["reason"] == "real_session_active"

    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        lambda *a, **k: _terminal_unknown(),
    )
    sess = {"symbol": env["sym"], "live_setup_id": env["sid"], "real_session_active": False}
    out = release_stale_real_hedge_drawings_for_preview(
        env["ws"],
        symbol=env["sym"],
        live_setup_id=env["sid"],
        session=sess,
        preview=env["preview"],
        open_orders=[],
        executor=MagicMock(),
    )
    assert out["blocked"]
    assert any(b.get("reason") == "order_not_terminal_confirmed" for b in out["blocked"])


def test_three_full_cycles_prepared_drag_after_flat(monkeypatch, cycle_env):
    """PREPARED → REAL bind → flat → release → prepared drag × 3 (same drawing IDs)."""
    env = cycle_env
    ws = env["ws"]
    preview = dict(env["preview"])
    prices_open = ["0.04501", "0.04480", "0.04460"]
    prices_tp = ["0.04327", "0.04310", "0.04295"]

    for cycle in range(3):
        _rebind_real(ws, env["open_id"], action="hedge_open_50", order_id=f"open-{cycle}", price=prices_open[cycle])
        _rebind_real(ws, env["close_id"], action="hedge_close_25", order_id=f"tp-{cycle}", price=prices_tp[cycle])
        out = reconcile_flat_position_lifecycle_session(
            symbol=env["sym"],
            live_setup_id=env["sid"],
            session=_flat_session(env),
            executor=MagicMock(),
            preview=preview,
            preview_root=env["iso"]["preview"],
            persist_preview=True,
            exec_root=env["iso"]["real_exec"],
            exchange_snapshot=_flat_snap(),
            workspace=ws,
            operator=f"cycle_{cycle}",
        )
        assert out.get("released"), f"cycle {cycle} flat failed: {out}"
        dr = out.get("drawing_ownership_release") or {}
        assert len(dr.get("released") or []) == 2

        drag_open = live_drag(
            ws,
            {
                "symbol": env["sym"],
                "live_setup_id": env["sid"],
                "sim_drawing_id": env["open_id"],
                "trigger_price": str(Decimal(prices_open[cycle]) - Decimal("0.00010")),
                "revision": preview["revision"],
            },
        )
        assert drag_open.get("ok") is True, drag_open
        from research_charts.hlm_live_store_v1 import load_preview

        fresh = load_preview(env["sym"], env["sid"], root=env["iso"]["preview"]) or {}
        preview.update(fresh)
        drag_tp = live_drag(
            ws,
            {
                "symbol": env["sym"],
                "live_setup_id": env["sid"],
                "sim_drawing_id": env["close_id"],
                "trigger_price": str(Decimal(prices_tp[cycle]) - Decimal("0.00005")),
                "revision": fresh["revision"],
            },
        )
        assert drag_tp.get("ok") is True, drag_tp
        preview.update(load_preview(env["sym"], env["sid"], root=env["iso"]["preview"]) or {})

        for did, drag_out in ((env["open_id"], drag_open), (env["close_id"], drag_tp)):
            expected = (drag_out.get("updated_line") or {}).get("trigger_price_exchange")
            d = ws.drawings.get_drawing(did)
            line_px = format(d.price, "f") if d.price is not None else None
            preview_rows = {r["sim_drawing_id"]: r for r in preview.get("action_lines") or []}
            prev_px = preview_rows[did].get("trigger_price_exchange")
            assert Decimal(str(line_px)) == Decimal(str(prev_px)) == Decimal(str(expected))


def test_cached_flat_snapshot_requires_flat_reconciled(cycle_env):
    snap = build_cached_flat_snapshot_for_drawing_repair(
        {"real_session_active": False, "entry_submit_status": "ORDER_CONFIRMED"},
        cycle_env["preview"],
    )
    assert snap.get("reason") == "not_flat_reconciled"


def test_live_real_state_light_invokes_repair_hook(monkeypatch, cycle_env, tmp_path):
    env = cycle_env
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_service_v1 import live_real_state

    save_real_session(
        {
            "symbol": env["sym"],
            "live_setup_id": env["sid"],
            "real_session_active": False,
            "entry_submit_status": FLAT_RECONCILE_STATUS,
            "order_map": {},
        },
        root=env["iso"]["real_exec"],
    )
    calls: list[str] = []

    def _fake_light(ws, **kw):
        calls.append("repair")
        return {"ok": True, "released": [{"drawing_id": env["open_id"]}]}

    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1._workspace_session_or_none",
        lambda: env["ws"],
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1.maybe_repair_stale_real_hedge_drawings_light",
        _fake_light,
    )
    body = live_real_state({"symbol": env["sym"], "live_setup_id": env["sid"], "ui_poll": True})
    assert body.get("stale_real_drawing_repair")
    assert calls == ["repair"]