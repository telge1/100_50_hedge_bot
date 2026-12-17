"""tg20 — immediate initial LONG TP operator amend (fake transport, focused A–G)."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_entry_amend_timing_v1 import entry_amend_timing_scope
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_initial_long_tp_operator_amend_v1 import execute_initial_long_tp_operator_amend
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    composite_initial_long_tp_revision,
    plan_real_initial_long_tp_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _ledger,
    _preview,
    _session,
    init_env,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TP0 = "0.07000"
_TP1 = "0.07100"


class RejectTpTransportOM(InitialTpTransportOM):
    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop") and data.get("takeProfit"):
            return {"retCode": 10001, "retMsg": "reject", "result": {}}
        return super()._post(path, body, timeout=timeout)


def _persist_session(doc: dict) -> None:
    save_real_session(doc)


def _operator_amend(
    *,
    session: dict,
    preview: dict,
    price: str,
    om: InitialTpTransportOM,
) -> dict:
    _persist_session(session)
    ex = _executor(om)
    fake_sess = SimpleNamespace(
        executor=ex,
        symbol=_SYM,
        live_setup_id=_LIVE,
        base_setup_id=_SETUP,
    )
    with entry_amend_timing_scope(drag_id="tg20-test") as timing:
        timing.mark("backend_receive")
        with patch(
            "research_charts.hlm_live_initial_long_tp_operator_amend_v1.HlmLiveRealSession.open",
            return_value=fake_sess,
        ):
            out = execute_initial_long_tp_operator_amend(
                symbol=_SYM,
                live_setup_id=_LIVE,
                operator_price=Decimal(price),
                preview=preview,
                body={"trade_generation": session.get("trade_generation")},
                timing=timing,
            )
        out["timing"] = timing.to_dict()
        return out


def test_a_operator_amend_immediate_trading_stop_without_worker_tick(init_env):
    ledger = _ledger()
    session = _session(ledger)
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    om = InitialTpTransportOM()
    t0 = time.monotonic()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert out.get("ok")
    assert len(om.trading_stop_posts) == 1
    assert Decimal(str(om.trading_stop_posts[0]["takeProfit"])) == Decimal(_TP1)
    assert out["timing"]["marks_ms"].get("exchange_dispatch_complete") is not None
    assert elapsed_ms < 5000.0
    fresh = load_real_session(_SYM, _LIVE) or {}
    leg = (fresh.get("exit_legs") or {}).get("long_tp") or {}
    assert leg.get("confirmation_status") == "exchange_confirmed"


def test_b_success_updates_canonical_confirmed_tp(init_env):
    ledger = _ledger()
    session = _session(ledger)
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert out.get("ok")
    assert Decimal(str(out.get("confirmed_price"))) == Decimal(_TP1)
    fresh = load_real_session(_SYM, _LIVE) or {}
    assert Decimal(
        str((fresh.get("exit_legs") or {}).get("long_tp", {}).get("exchange_confirmed_price"))
    ) == Decimal(_TP1)
    assert fresh.get("applied_exit_revision")


def test_c_exchange_reject_preserves_previous_confirmed_tp(init_env):
    ledger = _ledger()
    legs = {
        "long_tp": {
            "confirmed_price": _TP0,
            "exchange_confirmed_price": _TP0,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    session = _session(ledger, exit_legs=legs, applied_exit_revision="rev0")
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    om = RejectTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert not out.get("ok")
    assert out.get("chart_rollback") or out.get("reason") == "exchange_rejected"
    fresh = load_real_session(_SYM, _LIVE) or {}
    assert str((fresh.get("exit_legs") or {}).get("long_tp", {}).get("exchange_confirmed_price")) == _TP0


def test_d_stale_periodic_preview_cannot_overwrite_operator_confirm(init_env):
    ledger = _ledger()
    session = _session(ledger)
    preview_op = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview_op, price=_TP1, om=om)
    assert out.get("ok")
    fresh = load_real_session(_SYM, _LIVE) or {}
    legs = dict(fresh.get("exit_legs") or {})
    stale_preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP0, "exit_phase": "initial"}}
    prep_stale = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=fresh,
        preview=stale_preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=legs,
    )
    assert str((prep_stale.get("exit_levels") or {}).get("long_tp_price")) == _TP1
    om2 = InitialTpTransportOM()
    ex2 = _executor(om2)
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs=legs,
        live_setup_id=_LIVE,
        executor=ex2,
        exit_levels=prep_stale["exit_levels"],
        sync_plan=prep_stale["sync_plan"],
        skip_automatic_sync=prep_stale.get("skip_automatic_sync"),
        skip_reason=prep_stale.get("skip_reason"),
        composite_exit_revision=prep_stale.get("composite_exit_revision"),
        session_doc=fresh,
    )
    for post in om2.trading_stop_posts:
        assert Decimal(str(post.get("takeProfit") or "0")) != Decimal(_TP0)


def test_e_duplicate_release_does_not_conflicting_write(init_env):
    ledger = _ledger()
    session = _session(ledger)
    legs = {
        "long_tp": {
            "requested_normalized_price": _TP1,
            "confirmation_status": "api_ack_pending_rest",
            "exit_phase_owner": "initial",
        }
    }
    session["exit_legs"] = legs
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert not out.get("ok")
    assert len(om.trading_stop_posts) == 0


def test_f_b_dynamic_exits_armed_initial_phase_still_allows_operator(init_env):
    ledger = _ledger()
    session = _session(ledger, dynamic_exits_armed=True)
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert out.get("ok")
    assert len(om.trading_stop_posts) == 1


def test_f_dynamic_be_blocks_initial_tp_operator(init_env):
    ledger = _ledger(short="250")
    session = _session(ledger, dynamic_exits_armed=True)
    session["confirmed_position_snapshot"] = {
        "status": STATUS_CONFIRMED,
        "long_qty": "500",
        "short_qty": "250",
        "ledger_revision": ledger.ledger_revision,
        "position_revision": "posrev-init-1",
    }
    session["position_authority"] = {
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_ACTIVE,
        "observed_rest_long_qty": "500",
        "observed_rest_short_qty": "250",
        "snapshot_timestamp": time.time(),
    }
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "dynamic"}}
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert not out.get("ok")
    assert out.get("reason") == "initial_tp_ownership_retired"
    assert len(om.trading_stop_posts) == 0


def test_g_disarmed_real_blocked(init_env, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "0")
    ledger = _ledger()
    session = _session(ledger)
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert not out.get("ok")
    assert out.get("reason") == "real_execution_locked"
    assert len(om.trading_stop_posts) == 0


def test_timing_separates_internal_from_transport(init_env):
    ledger = _ledger()
    session = _session(ledger)
    preview = {**_preview(), "strategy": {"initial_long_tp_price": _TP1, "exit_phase": "initial"}}
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP1))

    class SlowTpOM(InitialTpTransportOM):
        def _post(self, path: str, body: str, timeout: int = 10):
            time.sleep(0.05)
            return super()._post(path, body, timeout)

    om = SlowTpOM()
    out = _operator_amend(session=session, preview=preview, price=_TP1, om=om)
    assert out.get("ok")
    timing = out.get("timing") or {}
    marks = timing.get("marks_ms") or {}
    assert marks.get("exchange_dispatch_complete", 0) >= 40.0
    dispatch_span = (timing.get("spans_ms") or {}).get("span_exchange_dispatch_complete_ms")
    assert dispatch_span is not None and dispatch_span >= 40.0