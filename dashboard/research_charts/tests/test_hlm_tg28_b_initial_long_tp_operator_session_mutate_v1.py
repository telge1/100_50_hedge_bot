"""TG28-B — operator Initial LONG TP session persist via mutate_real_session (4886→4887 race)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_initial_long_tp_operator_amend_v1 import (
    _persist_operator_initial_long_tp_session,
    execute_initial_long_tp_operator_amend,
)
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    composite_initial_long_tp_revision,
    plan_real_initial_long_tp_sync,
)
from research_charts.hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed
from research_charts.hlm_live_real_store_v1 import load_real_session, mutate_real_session, save_real_session
from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _preview,
)

_SYM = "DOGEUSDT"
_BASE = "hlm-tg28b"
_LIVE = f"{_BASE}-live"
_TG = 28
_TP1 = "0.05015"
_TP2 = "0.05020"


@pytest.fixture
def tg28b_env(tmp_path, monkeypatch):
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
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal("0.05024"))
    yield


def _shaped_session() -> dict:
    ledger = HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.05001"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="tg28bledger01",
        data_source="TEST",
        accounting_status="ok",
    )
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "trade_generation": _TG,
        "ledger_revision": ledger.ledger_revision,
        "position_revision": "tg28bpos01",
        "long_qty": "500",
        "short_qty": "0",
        "long_avg": "0.05001",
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
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED, "tp_state": None},
        "accounting": {"long_qty": "500", "short_qty": "0"},
    }


def _preview_doc() -> dict:
    p = _preview()
    p["live_setup_id"] = _LIVE
    p["hedge_setup_id"] = _BASE
    p["trade_generation"] = _TG
    p["revision"] = 8
    p["strategy"] = {"initial_long_tp_price": "0.05024", "exit_phase": "initial"}
    p["chart_line_unified"] = {
        "hedge_action": "initial_long_tp",
        "drawing_id": "d-44c6f371fb40",
        "trigger_price_exchange": "0.05024",
    }
    return p


def test_persist_operator_initial_long_tp_survives_worker_revision_bump(tg28b_env):
    """Reproduce TG28 race: operator patch after worker advanced state_revision 4886→4887."""
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    sess = _shaped_session()
    sess["state_revision"] = 4886
    save_real_session(sess, root=root)

    def worker_tick(doc: dict) -> None:
        doc["worker_tick_marker"] = True

    bumped = mutate_real_session(_SYM, _LIVE, worker_tick, root=root)
    assert int(bumped.get("state_revision") or 0) == 4887

    long_tp = {
        "confirmed_price": _TP1,
        "exchange_confirmed_price": _TP1,
        "confirmation_status": "exchange_confirmed",
        "exit_phase_owner": "initial",
    }
    out = _persist_operator_initial_long_tp_session(
        _SYM,
        _LIVE,
        long_tp_leg=long_tp,
        applied_exit_revision="initial_long_tp:0.05015:tg28bledger01:tg28bpos01",
        confirmed_price=_TP1,
        exec_root=root,
    )
    assert out.get("ok") is True
    assert int(out.get("state_revision") or 0) == 4888

    loaded = load_real_session(_SYM, _LIVE, root=root) or {}
    assert loaded.get("worker_tick_marker") is True
    assert leg_is_exchange_confirmed((loaded.get("exit_legs") or {}).get("long_tp"))
    assert loaded.get("manual_exit_overrides", {}).get("long_tp") == _TP1


def test_operator_target_overrides_stale_exit_state_for_revision_skip(tg28b_env):
    """Operator drag must not false-skip as initial_tp_revision_current when exit state lags preview."""
    _TP_CONFIRMED = "0.05024"
    _TP_NEXT = "0.05029"
    sess = _shaped_session()
    sess["exit_legs"] = {
        "long_tp": {
            "exchange_confirmed_price": _TP_CONFIRMED,
            "confirmed_price": _TP_CONFIRMED,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    sess["applied_exit_revision"] = composite_initial_long_tp_revision(
        session_doc=sess,
        exit_levels={"exit_phase": "initial", "long_tp_price": _TP_CONFIRMED},
    )
    save_real_session(sess)
    preview = _preview_doc()
    preview.setdefault("strategy", {})["initial_long_tp_price"] = _TP_NEXT
    ledger = HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.05001"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="tg28bledger01",
        data_source="TEST",
        accounting_status="ok",
    )
    prep_worker = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=sess,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=sess["exit_legs"],
    )
    assert prep_worker.get("skip_automatic_sync") is True
    assert prep_worker.get("skip_reason") == "initial_tp_revision_current"

    prep_operator = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=sess,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=sess["exit_legs"],
        operator_target_price=Decimal(_TP_NEXT),
    )
    assert not prep_operator.get("skip_automatic_sync")
    assert prep_operator["exit_levels"]["long_tp_price"] == _TP_NEXT
    assert prep_operator["composite_exit_revision"] == composite_initial_long_tp_revision(
        session_doc=sess,
        exit_levels={"exit_phase": "initial", "long_tp_price": _TP_NEXT},
    )


def test_two_consecutive_operator_amends_refresh_session_revision(tg28b_env, monkeypatch):
    save_real_session(_shaped_session())
    preview = _preview_doc()
    om1 = InitialTpTransportOM()
    om1._long_qty = "500"
    fake_sess = SimpleNamespace(
        executor=_executor(om1),
        symbol=_SYM,
        live_setup_id=_LIVE,
        base_setup_id=_BASE,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: {"ok": True},
    )

    drawing = SimpleNamespace(
        drawing_id="d-44c6f371fb40",
        drawing_type="hline",
        symbol=_SYM,
        price=float(_TP1),
        metadata={"hedge_action": "initial_long_tp", "hedge_setup_id": _LIVE},
    )
    ws = SimpleNamespace(
        drawings=SimpleNamespace(
            get_drawing=lambda _id: drawing,
        )
    )
    monkeypatch.setattr("research_charts.workspace_session.get_workspace", lambda: ws)

    with patch(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
        return_value=fake_sess,
    ):
        first = execute_initial_long_tp_operator_amend(
            symbol=_SYM,
            live_setup_id=_LIVE,
            operator_price=Decimal(_TP1),
            preview=preview,
            body={"trade_generation": _TG},
        )
    assert first.get("ok") is True
    assert first.get("exchange_succeeded") is True
    assert not first.get("chart_rollback")
    rev1 = int(first.get("state_revision") or 0)
    assert rev1 > 0
    assert preview.get("strategy", {}).get("initial_long_tp_price") == _TP1

    om2 = InitialTpTransportOM()
    om2._long_qty = "500"
    om2._long_tp = _TP1
    fake_sess.executor = _executor(om2)
    preview["revision"] = int(preview.get("revision") or 0)
    with patch(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
        return_value=fake_sess,
    ):
        second = execute_initial_long_tp_operator_amend(
            symbol=_SYM,
            live_setup_id=_LIVE,
            operator_price=Decimal(_TP2),
            preview=preview,
            body={"trade_generation": _TG},
        )
    assert second.get("ok") is True
    assert second.get("exchange_succeeded") is True
    rev2 = int(second.get("state_revision") or 0)
    assert rev2 > rev1
    assert len(om2.trading_stop_posts) == 1
    after = load_real_session(_SYM, _LIVE) or {}
    override_px = (after.get("manual_exit_overrides") or {}).get("long_tp")
    assert override_px == _TP2


def test_exchange_success_projection_failure_not_marked_rejected(tg28b_env, monkeypatch):
    save_real_session(_shaped_session())
    preview = _preview_doc()
    om = InitialTpTransportOM()
    om._long_qty = "500"
    fake_sess = SimpleNamespace(executor=_executor(om), symbol=_SYM, live_setup_id=_LIVE, base_setup_id=_BASE)

    def _boom(**kwargs):
        raise RuntimeError("projection_broken")

    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.persist_confirmed_initial_long_tp_to_preview_and_chart",
        _boom,
    )
    with patch(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
        return_value=fake_sess,
    ):
        out = execute_initial_long_tp_operator_amend(
            symbol=_SYM,
            live_setup_id=_LIVE,
            operator_price=Decimal(_TP1),
            preview=preview,
            body={"trade_generation": _TG},
        )
    assert out.get("ok") is True
    assert out.get("exchange_succeeded") is True
    assert out.get("projection_ok") is False
    assert out.get("chart_rollback") is False
    assert int(out.get("actual_exchange_writes") or 0) >= 1


def test_be_exit_drag_post_exchange_save_races_worker_revision_bump(tg28b_env, monkeypatch):
    """TG28-B2: operator BE persist uses mutate_real_session (stale full-document save would fail)."""
    from research_charts.hlm_live_be_exit_operator_persist_v1 import _persist_operator_exit_leg_session
    from research_charts.hlm_live_real_store_v1 import HlmSessionRevisionStaleError, resolve_real_exec_dir

    root = resolve_real_exec_dir()
    sess = _shaped_session()
    sess["state_revision"] = 4886
    sess["dynamic_exits_armed"] = True
    save_real_session(sess, root=root)

    stale_doc = load_real_session(_SYM, _LIVE, root=root) or {}

    def worker_tick(doc: dict) -> None:
        doc["worker_be_tick"] = True

    mutate_real_session(_SYM, _LIVE, worker_tick, root=root)

    stale_doc["exit_legs"] = {
        "long_tp": {
            "confirmed_price": "0.05031",
            "exchange_confirmed_price": "0.05031",
            "confirmation_status": "exchange_confirmed",
        }
    }
    with pytest.raises(HlmSessionRevisionStaleError):
        save_real_session(stale_doc, root=root)

    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_leg_v1.reconcile_trading_stop_price",
        lambda _ex, *, symbol, leg, requested: (requested, "exchange_confirmed", {}),
    )
    fixed = _persist_operator_exit_leg_session(
        _SYM,
        _LIVE,
        leg="long_tp",
        leg_row={},
        confirmed_price="0.05033",
        applied_exit_revision=None,
        exec_root=root,
        out_submit={"ok": True, "exchange_success": True, "confirm": {"ok": True}},
        executor=__import__("unittest.mock", fromlist=["MagicMock"]).MagicMock(),
    )
    assert fixed.get("ok") is True
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after.get("worker_be_tick") is True