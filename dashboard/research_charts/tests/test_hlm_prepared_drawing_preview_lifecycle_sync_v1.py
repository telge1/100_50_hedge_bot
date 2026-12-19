"""Prepared drawing ↔ preview lifecycle after REAL flat (g26-class regression)."""

from __future__ import annotations

import sys
import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER  # noqa: E402
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_trigger_ladder_v1 import (  # noqa: E402
    INVALID_HEDGE_TRIGGER_LADDER,
    long_hedge_trigger_ladder_blockers,
)
from research_charts.hlm_live_drawing_ownership_release_v1 import (  # noqa: E402
    HLM_REAL_OWNER,
    release_stale_real_hedge_drawings_for_preview,
)
from research_charts.hlm_live_drawing_ref_v1 import resolve_preview_drag_target  # noqa: E402
from research_charts.hlm_live_flat_position_reconcile_v1 import (  # noqa: E402
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price  # noqa: E402
from research_charts.hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare, live_update  # noqa: E402
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir  # noqa: E402
from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol  # noqa: E402
from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


def _flat_snap():
    return {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "setup_open_orders": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }


def _real_meta(action: str, price: str, oid: str) -> dict:
    return {
        "hedge_schema_version": 1,
        "hedge_setup_id": setup_id_for_symbol("DOGEUSDT"),
        "hedge_action": action,
        "trigger_direction": "down" if action != "initial_long_tp" else "up",
        "owner": HLM_REAL_OWNER,
        "execution_status": "ACTIVE",
        "armed": True,
        "hlm_exchange_order_id": oid,
        "hlm_exchange_trigger_price": price,
    }


@pytest.fixture
def lifecycle_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION", "0")
    monkeypatch.setattr(
        "research_charts.hlm_v2_chart_line_dashboard_integration_v1.try_v2_operator_action_line_drag",
        lambda **k: None,
    )
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    def _price_snap(sym: str) -> LivePriceSnapshot:
        return LivePriceSnapshot(
            symbol=sym.upper(),
            last_price=Decimal("0.04678"),
            mark_price=Decimal("0.04678"),
            source="test",
            fetched_at=time.time(),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        _price_snap,
    )
    ws = reset_workspace_for_tests()
    monkeypatch.setattr("research_charts.workspace_session.get_workspace", lambda: ws)
    ids: dict[str, str] = {}

    def _hline(action: str, price: float, direction: str) -> str:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(
            ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction, drawing_lane="live"
        )
        ws.persist_drawings()
        ids[action] = d.drawing_id
        return d.drawing_id

    ids["initial_long_tp"] = _hline("initial_long_tp", 0.04452, "up")
    ids["hedge_open_50"] = _hline("hedge_open_50", 0.04613, "down")
    ids["hedge_close_25"] = _hline("hedge_close_25", 0.04639, "down")
    ids["re_hedge_50"] = _hline("re_hedge_50", 0.04613, "down")
    iso["ids"] = ids
    iso["ws"] = ws
    return iso


def _sim_id_for_action(preview: dict, hedge_action: str) -> str:
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == hedge_action:
            return str(row.get("sim_drawing_id") or "")
    raise AssertionError(f"missing preview action line: {hedge_action}")


def _prepare(ws, *, qty: str = "400", limit: str = "0.04674") -> dict:
    return live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": qty,
            "entry_type": "Limit",
            "limit_price": limit,
            "force_refresh": True,
        },
    )


def _run_prepared_cycle(env, *, cycle: int, executor=None):
    from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry

    ws = env["ws"]
    ids = env["ids"]
    sym = "DOGEUSDT"
    if cycle > 0 and env.get("last_live_setup_id"):
        from research_charts.hlm_live_store_v1 import delete_preview
        from research_charts.hlm_live_real_store_v1 import session_path

        prior_sid = str(env["last_live_setup_id"])
        delete_preview(sym, prior_sid, root=env["preview"])
        prior_sess = session_path(sym, prior_sid, root=env["real_exec"])
        if prior_sess.is_file():
            prior_sess.unlink()
    sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "qty": "400", "order_type": "Limit", "limit_price": "0.04674"},
    )
    prep = _prepare(ws)
    preview = prep["preview"]
    sid = preview["live_setup_id"]
    env["last_live_setup_id"] = sid

    # Stale g26-class REAL metadata on hedge open
    d = ws.drawings.get_drawing(ids["hedge_open_50"])
    meta = dict(d.metadata or {})
    meta.update(_real_meta("hedge_open_50", "0.04613", f"oid-g26-{cycle}"))
    d2 = ws._trp["dc_replace"](d, metadata=meta, price=0.04613)
    ws.drawings.update_drawing(d2)
    ws.persist_drawings()

    from research_charts.hlm_live_real_store_v1 import save_real_session

    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": setup_id_for_symbol(sym),
        "entry_submit_status": "ORDER_CONFIRMED",
        "real_session_active": True,
        "pending_entry_session_active": False,
        "order_map": {"live_entry": {"order_id": f"entry-{cycle}"}},
        "entry_order_link_generation": cycle + 1,
    }
    save_real_session(session, root=env["real_exec"])
    exec_mock = executor if executor is not None else MagicMock()
    flat = reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=sid,
        session=session,
        executor=exec_mock,
        preview=preview,
        preview_root=env["preview"],
        persist_preview=True,
        exec_root=env["real_exec"],
        exchange_snapshot=_flat_snap(),
        workspace=ws,
        operator=f"prepared_cycle_{cycle}",
    )
    assert flat.get("released") or flat.get("drawing_ownership_release")
    from research_charts.hlm_live_real_store_v1 import load_real_session

    session = load_real_session(sym, sid, root=env["real_exec"]) or dict(session)
    session["real_session_active"] = False
    session["pending_entry_session_active"] = False
    save_real_session(session, root=env["real_exec"])
    preview = load_preview(sym, sid, root=env["preview"]) or preview
    release_stale_real_hedge_drawings_for_preview(
        ws,
        symbol=sym,
        live_setup_id=sid,
        session=session,
        preview=preview,
        open_orders=[],
        executor=exec_mock,
    )
    preview = load_preview(sym, sid, root=env["preview"]) or preview
    action_names = {str(ln.get("hedge_action") or "") for ln in preview.get("action_lines") or []}
    assert action_names >= {"hedge_close_25", "re_hedge_50"}, "flat reconcile must retain hedge plan lines"
    rev = int(preview["revision"])

    preview_after_open = preview
    if "hedge_open_50" in action_names:
        drag_open = live_drag(
            ws,
            {
                "symbol": sym,
                "sim_drawing_id": _sim_id_for_action(preview, "hedge_open_50"),
                "trigger_price": "0.04662",
                "revision": rev,
            },
        )
        assert drag_open["ok"] is True
        open_px = next(
            ln["trigger_price_exchange"]
            for ln in drag_open["preview"]["action_lines"]
            if ln["hedge_action"] == "hedge_open_50"
        )
        assert open_px == "0.04662"
        preview_after_open = drag_open["preview"]
        rev = int(preview_after_open["revision"])

    drag_tp = live_drag(
        ws,
        {
            "symbol": sym,
            "sim_drawing_id": _sim_id_for_action(preview_after_open, "hedge_close_25"),
            "trigger_price": "0.04639",
            "revision": rev,
        },
    )
    assert drag_tp["ok"] is True
    rev = int(drag_tp["preview"]["revision"])

    drag_re = live_drag(
        ws,
        {
            "symbol": sym,
            "sim_drawing_id": _sim_id_for_action(drag_tp["preview"], "re_hedge_50"),
            "trigger_price": "0.04613",
            "revision": rev,
        },
    )
    assert drag_re["ok"] is True
    assert INVALID_HEDGE_TRIGGER_LADDER not in long_hedge_trigger_ladder_blockers(drag_re["preview"])

    if "hedge_open_50" in action_names:
        cr = close_rest_offset_status_for_preview(drag_re["preview"], session=ws)
        assert cr.get("trigger_preview") == "0.04648"

    rev = int(drag_re["preview"]["revision"])
    drag_init = live_drag(
        ws,
        {
            "symbol": sym,
            "sim_drawing_id": ids["initial_long_tp"],
            "trigger_price": "0.04720",
            "revision": rev,
        },
    )
    assert drag_init["ok"] is True
    assert Decimal(str(drag_init["preview"]["strategy"]["initial_long_tp_price"])) == Decimal("0.04720")
    d_it = ws.drawings.get_drawing(ids["initial_long_tp"])
    assert abs(float(d_it.price) - 0.04720) < 1e-6

    prep2 = live_update(
        ws,
        {
            "symbol": sym,
            "planned_long_qty": "500",
        },
    )
    assert prep2["preview"]["strategy"]["planned_long_qty"] == "500"
    bundle = ensure_bundle(symbol=sym, hedge_setup_id=setup_id_for_symbol(sym))
    assert bundle.pending_entry["qty"] == "400", "REAL scalar prepare must not sync SIM pending_entry qty"
    doc_end = load_real_session(sym, sid, root=env["real_exec"]) or {}
    doc_end["real_session_active"] = False
    doc_end["pending_entry_session_active"] = False
    save_real_session(doc_end, root=env["real_exec"])
    env["last_live_setup_id"] = sid


def test_initial_long_tp_drag_target_and_reject_rollback(lifecycle_env):
    ws = lifecycle_env["ws"]
    ids = lifecycle_env["ids"]
    prep = _prepare(ws)
    preview = prep["preview"]
    target = resolve_preview_drag_target(ws, preview, {"sim_drawing_id": ids["initial_long_tp"]})
    assert target["kind"] == "initial_long_tp"

    with pytest.raises(HlmHedgeValidationError, match="preview line not found"):
        resolve_preview_drag_target(ws, preview, {"sim_drawing_id": "d-missing"})

    out = preview_drag_update_price(
        ws,
        preview,
        {"sim_drawing_id": ids["initial_long_tp"], "trigger_price": "0.04720", "symbol": "DOGEUSDT"},
        preview_root=resolve_live_preview_dir(),
    )
    assert out["ok"] is True
    assert Decimal(str(out["preview"]["strategy"]["initial_long_tp_price"])) == Decimal("0.04720")


def test_three_prepared_cycles_after_flat(lifecycle_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True},
    )
    # Post-flat prepared drags: chart hlines are suppressed while flat-reconciled; do not rebind action_lines empty.
    monkeypatch.setattr(
        "research_charts.hlm_live_real_start_state_v1.pre_start_configuration_active",
        lambda *a, **k: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.rebind_preview_action_lines_from_chart",
        lambda *a, **k: False,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._archive_obsolete_preview_lines_after_confirmed_flat",
        lambda *a, **k: None,
    )
    for i in range(3):
        _run_prepared_cycle(lifecycle_env, cycle=i)