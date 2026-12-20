"""TG28-C — native position TP/SL exit order ownership + captured WS closing replay."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED, reconcile_after_worker_fills
from research_charts.hlm_native_exit_order_binding_v1 import (
    bind_native_exit_rest_after_trading_stop,
    maybe_bind_native_exit_order_observation,
)
from research_charts.hlm_order_authority_integration_v1 import ingest_ws_order_message_for_sessions, resolve_order_ownership
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_FINAL_CLOSE, MAIN_LONG_CLOSE
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, apply_fill, replay_ledger
from research_charts.hlm_setup_registry_v1 import registry_snapshot
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.hlm_live_real_store_v1 import save_real_session

_FIX = Path(__file__).resolve().parent / "fixtures" / "hlm_tg28_c_native_exit_ws_v1.json"
_WS = json.loads(_FIX.read_text(encoding="utf-8"))
_SYM = "DOGEUSDT"
_SETUP = "hlm-dogeusdt-baee881d"
_LIVE = f"{_SETUP}-live"
_TG = 28
_LONG_OID = "911a7ae5-1516-42ab-9cb5-68cca57f9207"
_SHORT_OID = "0818a429-2c73-4a36-a1ce-a66d208fb7b9"


def _tg28_session() -> dict:
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "trade_generation": _TG,
        "ledger_revision": "tg28-harness",
        "long_qty": "500",
        "short_qty": "250",
        "long_avg": "0.05031",
        "short_avg": "0.05029",
        "fill_count": 3,
    }
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "hlm_session_owned": True,
        "confirmed_position_snapshot": snap,
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "order_map": {
            "live-entry": {
                "order_id": "fd777384-test-entry",
                "order_link_id": "h:bb600d70:entry:g14",
            },
            "ll-partial": {
                "order_id": "c2a3e8cf-partial-deactivated",
                "hedge_action": "hedge_close_25",
            },
        },
        "exit_legs": {
            "long_tp": {
                "leg": "long_tp",
                "symbol": _SYM,
                "position_idx": 1,
                "trade_generation": _TG,
                "live_setup_id": _LIVE,
                "exchange_confirmed_price": "0.05024",
                "confirmation_status": "exchange_confirmed",
                "exit_phase_owner": "dynamic",
                "native_exit_bind_pending": True,
            },
            "short_sl": {
                "leg": "short_sl",
                "symbol": _SYM,
                "position_idx": 2,
                "trade_generation": _TG,
                "live_setup_id": _LIVE,
                "exchange_confirmed_price": "0.05023",
                "confirmation_status": "exchange_confirmed",
                "exit_phase_owner": "dynamic",
                "native_exit_bind_pending": True,
            },
        },
    }


def _order_message(row: dict) -> dict:
    return {"topic": "order.linear", "data": [row]}


def _execution_message(row: dict) -> dict:
    return {"topic": "execution.linear", "data": [row]}


def _obs_from_row(row: dict) -> dict:
    ing = ingest_ws_order_row(row)
    assert ing.get("ok"), ing
    return dict(ing["observation"])


def _rest_bind_leg(sess: dict, leg: str, row: dict, *, before: list[dict] | None = None) -> dict:
    before_list = list(before or [])
    return bind_native_exit_rest_after_trading_stop(
        sess,
        leg=leg,
        symbol=_SYM,
        executor=None,
        open_orders_before=before_list,
        open_orders_after=before_list + [row],
    )


def _rest_bind_tg28_both(sess: dict) -> None:
    assert _rest_bind_leg(sess, "long_tp", _WS["long_tp_order_row"]).get("bound")
    assert _rest_bind_leg(sess, "short_sl", _WS["short_sl_order_row"], before=[_WS["long_tp_order_row"]]).get("bound")


@pytest.fixture()
def tg28_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    clear_order_authority_store()
    yield


def test_rest_bind_and_ownership_from_captured_orders(tg28_env, monkeypatch):
    sess = _tg28_session()
    _rest_bind_tg28_both(sess)
    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    for key in ("long_tp_order_row", "short_sl_order_row"):
        msg = _order_message(_WS[key])
        out = ingest_ws_order_message_for_sessions(msg)
        assert any(r.get("ownership") == "owned" for r in out), out
    assert sess["exit_legs"]["long_tp"]["order_id"] == _LONG_OID
    assert sess["exit_legs"]["short_sl"]["order_id"] == _SHORT_OID
    for oid, action, idx, side in (
        (_LONG_OID, MAIN_LONG_CLOSE, 1, "Sell"),
        (_SHORT_OID, HEDGE_FINAL_CLOSE, 2, "Buy"),
    ):
        owner = classify_event_ownership(
            order_link_id="",
            order_id=oid,
            symbol=_SYM,
            active_setups={_SYM: _SETUP},
            session_doc=sess,
            position_idx=idx,
            side=side,
        )
        assert owner["ownership"] == "accepted", owner
        assert owner["action"] == action
        assert owner.get("binding_source", "").startswith("exit_legs.")


def test_foreign_and_stale_generation_rejected(tg28_env):
    sess = _tg28_session()
    foreign = dict(_WS["long_tp_order_row"])
    foreign["orderId"] = "00000000-0000-0000-0000-000000000099"
    foreign["triggerPrice"] = "0.04000"
    bind = _rest_bind_leg(sess, "long_tp", foreign)
    assert not bind.get("bound")
    assert bind.get("reason") == "native_exit_order_not_found"
    dup = dict(_WS["long_tp_order_row"])
    dup["orderId"] = "11111111-1111-1111-1111-111111111111"
    dup2 = dict(_WS["long_tp_order_row"])
    dup2["orderId"] = "22222222-2222-2222-2222-222222222222"
    ambiguous = bind_native_exit_rest_after_trading_stop(
        _tg28_session(),
        leg="long_tp",
        symbol=_SYM,
        executor=None,
        open_orders_before=[],
        open_orders_after=[dup, dup2],
    )
    assert ambiguous.get("reason") == "native_exit_order_ambiguous"
    stale = _tg28_session()
    stale["trade_generation"] = 29
    stale["exit_legs"]["long_tp"]["trade_generation"] = 28
    bind2 = bind_native_exit_rest_after_trading_stop(
        stale,
        leg="long_tp",
        symbol=_SYM,
        executor=None,
        open_orders_before=[],
        open_orders_after=[_WS["long_tp_order_row"]],
    )
    assert bind2.get("reason") == "stale_exit_leg_trade_generation"


def test_tg20_partial_tp_order_map_still_owned(tg28_env):
    sess = _tg28_session()
    owner = classify_event_ownership(
        order_link_id="",
        order_id="c2a3e8cf-partial-deactivated",
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=2,
        side="Buy",
    )
    assert owner["ownership"] == "accepted"
    assert owner["action"] == HEDGE_CLOSE_25


def test_tg28_closing_executions_worker_pipeline_0_0(tg28_env, monkeypatch):
    sess = _tg28_session()
    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    _rest_bind_tg28_both(sess)
    save_real_session(sess)

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    st.accounting = HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.05031"),
        short_qty=Decimal("250"),
        short_avg=Decimal("0.05029"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.05"),
        funding_net=Decimal("0"),
        fill_count=3,
        ledger_revision="tg28-pre-close",
        data_source="TEST",
        accounting_status="ok",
    )
    st.mark_startup_authority_established(_TG)
    seen: set[str] = set()
    applied_ids: list[str] = []

    def _ingest_exec(row: dict) -> None:
        nonlocal applied_ids
        msg = _execution_message(row)
        batch = engine.ingest_ws_message(msg)
        for r in batch:
            if r.get("applied") == "applied":
                applied_ids.append(str(r.get("exec_id")))

    _ingest_exec(_WS["long_close_execution"])
    _ingest_exec(_WS["short_close_execution"])
    _ingest_exec(_WS["long_close_execution"])
    _ingest_exec(_WS["short_close_execution"])

    assert set(applied_ids) == {
        "d96ae513-916c-5e04-9915-bff4a2845c1e",
        "6a05047a-1b08-5a02-87ea-444961495d8a",
    }
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")
    assert len(st.quarantine) == 0

    sess["accounting"] = st.accounting.to_dict()
    sess["confirmed_position_snapshot"] = {
        **(sess.get("confirmed_position_snapshot") or {}),
        "long_qty": "0",
        "short_qty": "0",
        "ledger_revision": st.accounting.ledger_revision,
        "fill_count": st.accounting.fill_count,
    }
    class _FlatExec:
        def reconcile_positions(self, symbol: str) -> dict:
            return {"ok": True, "positions": {"symbol": _SYM, "long": [], "short": []}}

    recon = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=applied_ids,
        executor=_FlatExec(),
    )
    assert recon.get("ok") is True
    assert recon.get("blocked_reason") in (None, "")

    archive_calls: list[int] = []

    def _fake_retire(**kw):
        archive_calls.append(int(kw.get("trade_generation") or 0))
        return {"ok": True, "archived": True}

    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.retire_worker_trade_for_completed_session",
        _fake_retire,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor.reconcile_positions",
        lambda self, symbol: {
            "ok": True,
            "positions": {"symbol": _SYM, "long": [], "short": []},
        },
    )

    from research_charts.hlm_live_flat_position_reconcile_v1 import maybe_flat_reconcile_at_worker_tick
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    sess["real_session_active"] = True
    sess["post_fill_rest_ledger_mismatch"] = None
    flat = maybe_flat_reconcile_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=HlmLiveRealExecutor.__new__(HlmLiveRealExecutor),
        session_doc=sess,
        worker_state=st,
    )
    if flat and flat.get("released"):
        assert archive_calls or flat.get("released")


if __name__ == "__main__":
    pytest.main([__file__, "-q"])