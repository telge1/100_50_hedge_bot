"""SHORT P1C — initial SHORT TP operator drag/amend (shared initial-TP path)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_phase_v1 import persist_initial_short_tp
from research_charts.hlm_live_initial_long_tp_operator_amend_v1 import execute_initial_long_tp_operator_amend
from research_charts.hlm_live_preview_sync_v1 import apply_initial_short_tp_drag_to_preview
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC, evaluate_trade_coordinator
from research_charts.tests.test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1 import (
    ShortInitialTpTransportOM,
    _ledger_short,
    _preview_short,
    _session_short,
    init_env,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TP0 = "0.04400"
_TP1 = "0.04350"


@pytest.fixture
def p1c_drag_env(init_env, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")


def test_short_initial_tp_drag_then_operator_amend_exchange_confirmed(p1c_drag_env, monkeypatch):
    from research_charts.hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session
    from research_charts.tests.test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1 import _executor

    ledger = _ledger_short()
    om = ShortInitialTpTransportOM()
    ex = _executor(om)
    sess = _session_short(ledger)
    preview = _preview_short()
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    save_real_session(sess, root=resolve_real_exec_dir())

    drag = apply_initial_short_tp_drag_to_preview(
        preview, price_exchange=Decimal(_TP1), price_raw=Decimal(_TP1)
    )
    assert drag["hedge_action"] == "initial_short_tp"
    assert preview["strategy"]["initial_short_tp_price"] == _TP1

    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
        lambda sym, sid, preview_root=None: MagicMock(executor=ex),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda sym, executor: MagicMock(as_list=lambda: [], ok=True),
    )

    out = execute_initial_long_tp_operator_amend(
        symbol=_SYM,
        live_setup_id=_LIVE,
        operator_price=Decimal(_TP1),
        preview=preview,
    )
    assert out.get("ok"), out
    assert int(out.get("actual_exchange_writes") or 0) >= 1
    assert om.trading_stop_posts
    assert int(om.trading_stop_posts[-1].get("positionIdx") or 0) == 2

    after = load_real_session(_SYM, _LIVE, root=resolve_real_exec_dir()) or {}
    stp = (after.get("exit_legs") or {}).get("short_tp") or {}
    assert stp.get("exchange_confirmed_price") == _TP1 or stp.get("confirmed_price") == _TP1


def test_short_initial_tp_preview_drag_update_price_sim_drawing(p1c_drag_env, monkeypatch):
    """Full user path: preview_drag_update_price → resolve_preview_drag_target → operator amend."""
    from types import SimpleNamespace

    from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
    from research_charts.tests.test_hlm_short_p1b_step2_initial_primary_tp_real_chain_v1 import _executor

    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")

    ledger = _ledger_short()
    om = ShortInitialTpTransportOM()
    ex = _executor(om)
    sess = _session_short(ledger)
    preview = _preview_short()
    preview["revision"] = 1
    preview["real_session_active"] = True
    did = "short-itp-sim-draw"
    preview["action_lines"] = [
        {
            "sim_drawing_id": did,
            "hedge_action": "initial_short_tp",
            "trigger_direction": "down",
        }
    ]
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    save_real_session(sess, root=resolve_real_exec_dir())

    drawing = SimpleNamespace(
        drawing_id=did,
        drawing_type="hline",
        symbol=_SYM,
        price=Decimal(_TP0),
        metadata={
            "hedge_action": "initial_short_tp",
            "trigger_direction": "down",
            "hedge_setup_id": _SETUP,
            "owner": "HLM_SIM",
        },
    )
    ws = SimpleNamespace(
        drawings=SimpleNamespace(
            get_drawing=lambda _id: drawing if _id == did else None,
            get_drawings=lambda _sym, include_hidden=True: [drawing],
        )
    )

    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
        lambda sym, sid, preview_root=None: MagicMock(executor=ex),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda sym, executor: MagicMock(as_list=lambda: [], ok=True),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_offset_v1.close_rest_offset_status_for_preview",
        lambda *a, **k: {},
    )

    out = preview_drag_update_price(
        ws,
        preview,
        {
            "symbol": _SYM,
            "sim_drawing_id": did,
            "trigger_price": _TP1,
            "revision": 1,
        },
        preview_root=resolve_real_exec_dir(),
    )
    assert out.get("ok"), out
    assert Decimal(str(preview["strategy"]["initial_short_tp_price"])) == Decimal(_TP1)
    cr = out.get("cancel_replace_plan") or {}
    assert int(cr.get("actual_exchange_writes") or 0) >= 1
    assert om.trading_stop_posts
    assert int(om.trading_stop_posts[-1].get("positionIdx") or 0) == 2


def test_coordinator_allows_initial_long_tp_sync_short_primary(p1c_drag_env):
    ledger = _ledger_short()
    sess = _session_short(ledger)
    sess["primary_side"] = "short"
    preview = _preview_short()
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("500"),
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed