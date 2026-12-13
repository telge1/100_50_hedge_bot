"""TG25 targeted execution recovery — stale REST flat + confirmed long, native initial TP ownership."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, apply_merged_to_ledger
from research_charts.hlm_exit_phase_v1 import exit_levels_payload_for_sync, initial_phase_active
from research_charts.hlm_exit_state_v1 import HlmExitLevelState
from research_charts.hlm_fast_execution_v1 import classify_raw_execution
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
from research_charts.hlm_setup_actions_v1 import MAIN_LONG_CLOSE
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership

from research_charts.tests.test_hlm_p1hfld_real_hedge_dispatch_v1 import _HedgeDispatchFakeOM
from research_charts.tests.test_hlm_verified_hedge_create_path_restored_v1 import _patch_verified_exchange

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_GEN = 25
_HEDGE_REF = "ll-5f4ca7b696ac"
_HEDGE_TRIGGER = "0.04786"
_ENTRY_OID = "431ae453-1111-2222-3333-444455556666"
_TP_ORDER = "ec452ca6-5229-4d62-8ebb-908a938894b4"
_TP_EXEC = "28bf771d-0b3d-5967-83c2-ab90c3d7a573"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


def _tg25_preview() -> dict:
    p = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 25,
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04797",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
            "initial_long_tp_price": None,
            "exit_phase": "dynamic",
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": _HEDGE_TRIGGER,
                "sim_drawing_id": "d-5bdbd24cdcde",
            },
        ],
        "order_plan": [],
    }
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
    return p


def _confirmed_snap(*, long_qty: str = "500") -> dict:
    return {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": _GEN,
        "long_qty": long_qty,
        "short_qty": "0",
        "long_avg": "0.04797",
        "short_avg": None,
        "ledger_revision": "rev-tg25",
        "reconciliation_blockers": [],
    }


@pytest.fixture
def tg25_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg25")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    yield paths


def test_tg25_stale_rest_confirmed_snapshot_hedge_prepare_and_submit(tg25_env, monkeypatch):
    import time

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    om = _HedgeDispatchFakeOM(long_qty="0")
    submitted: list[dict] = []

    def _submit_stub(*args, **kwargs):
        submitted.append(dict(kwargs))
        return {
            "ok": True,
            "exchange_success": True,
            "actual_exchange_writes": 1,
            "confirm": {"ok": True},
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_real_fallback_v1.real_submit_prepared_with_fallback",
        _submit_stub,
    )

    def _live_prices(symbol: str, **kwargs):
        return LivePriceSnapshot(
            symbol=symbol.upper(),
            last_price=Decimal("0.04800"),
            mark_price=Decimal("0.04800"),
            source="tg25",
            fetched_at=time.time(),
            max_age_sec=float(kwargs.get("max_age_sec") or 2),
        )

    monkeypatch.setattr("research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot", _live_prices)

    preview = _tg25_preview()
    save_preview(preview, root=tg25_env["preview"])
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": _GEN,
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "confirmed_position_snapshot": _confirmed_snap(),
            "order_map": {LIVE_ENTRY_REF: {"order_id": _ENTRY_OID}},
            "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
        },
        root=tg25_env["real_exec"],
    )

    ex = _patch_verified_exchange(monkeypatch, om)
    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=tg25_env["preview"])
    sess.executor = ex
    out = sess.submit_line_order(
        live_line_ref=_HEDGE_REF,
        body={
            "priority_hedge_dispatch": True,
            "confirmed_long_qty": "500",
            "readiness_variant": "B",
        },
    )
    assert out.get("ok") is True, out
    assert int(out.get("actual_exchange_writes") or 0) == 1
    hedge_prep = next(p for p in sess.preview.get("prepared_orders") or [] if p.get("live_line_ref") == _HEDGE_REF)
    assert hedge_prep.get("ok") is True
    assert len(submitted) == 1
    assert Decimal(str(submitted[0].get("long_qty") or "0")) == Decimal("500")


def test_tg25_hint_mismatch_confirmed_snapshot_blocks_hedge(tg25_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="0")
    _patch_verified_exchange(monkeypatch, om)
    save_preview(_tg25_preview(), root=tg25_env["preview"])
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": _GEN,
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "confirmed_position_snapshot": _confirmed_snap(long_qty="500"),
            "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
        },
        root=tg25_env["real_exec"],
    )
    ex = _patch_verified_exchange(monkeypatch, om)
    sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=tg25_env["preview"])
    sess.executor = ex
    out = sess.submit_line_order(
        live_line_ref=_HEDGE_REF,
        body={"priority_hedge_dispatch": True, "confirmed_long_qty": "400", "readiness_variant": "B"},
    )
    assert out.get("ok") is False
    assert out.get("error") == "no_prepared_order" or out.get("reason") == "no_confirmed_long"
    assert not [b for p, b in om.posts if p.endswith("/order/create")]


def test_tg25_stale_exit_levels_not_used_without_operator_initial_tp():
    state = HlmExitLevelState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        long_tp_price=Decimal("0.04797"),
        short_sl_price=None,
        applied_revision="old",
        initial_long_tp_price=Decimal("0.04797"),
        dynamic_exits_armed=False,
        setup_completed=False,
    )
    strategy = {"initial_long_tp_price": None, "exit_phase": "dynamic"}
    assert not initial_phase_active(state, strategy=strategy, dynamic_armed=False)
    levels = exit_levels_payload_for_sync(state=state, strategy=strategy, dynamic_armed=False)
    assert levels.get("long_tp_price") is None
    assert levels.get("exit_phase") == "dynamic"


def test_tg25_native_initial_long_tp_fill_accounting_by_order_id():
    session = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": _GEN,
        "real_session_active": True,
        "exit_legs": {
            "long_tp": {
                "exit_phase_owner": "initial",
                "trade_generation": _GEN,
                "exchange_confirmed_price": "0.04797",
                "confirmation_status": "exchange_confirmed",
            },
        },
    }
    owner = classify_event_ownership(
        order_link_id="",
        order_id=_TP_ORDER,
        symbol=_SYM,
        active_setups={_SYM: _BASE},
        session_doc=session,
        position_idx=1,
        side="Sell",
    )
    assert owner["ownership"] == "accepted"
    assert owner["action"] == MAIN_LONG_CLOSE

    own_ws = resolve_order_ownership(
        {"order_id": _TP_ORDER, "order_link_id": "", "symbol": _SYM, "position_idx": 1, "side": "Sell"},
        session_doc=session,
    )
    assert own_ws.get("ownership") == "owned"
    assert own_ws.get("action") == MAIN_LONG_CLOSE

    book = ExecutionMergeBook()
    ledger_seen: set[str] = set()
    raw = {
        "execId": _TP_EXEC,
        "orderId": _TP_ORDER,
        "orderLinkId": "",
        "symbol": _SYM,
        "side": "Sell",
        "execQty": "500",
        "execPrice": "0.04797",
        "execFee": "0.01",
        "feeCurrency": "USDT",
        "execTime": "1798000000000",
        "isMaker": False,
        "execType": "Trade",
        "positionIdx": 1,
        "closedSize": "500",
    }
    ev = classify_raw_execution(raw, source="full", seen_exec_ids=set())
    assert ev is not None
    status1, merged1 = book.ingest_raw_execution(ev)
    assert status1 == "applied"
    from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, apply_fill

    state = replay_ledger([], hedge_setup_id=_BASE, symbol=_SYM, data_source="WORKER")
    apply_fill(
        state,
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="entry-exec-tg25",
            order_id=_ENTRY_OID,
            order_link_id=None,
            timestamp="2026-12-13T16:36:26Z",
            side="Buy",
            position_idx=1,
            action="MAIN_LONG_OPEN",
            qty=Decimal("500"),
            fill_price=Decimal("0.04797"),
            fee=Decimal("0.01"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        seen=ledger_seen,
    )
    apply_merged_to_ledger(
        book,
        merged1,
        state=state,
        action=owner["action"],
        seen=ledger_seen,
        primary_side="long",
    )
    assert state.long_qty == Decimal("0")
    _, merged_dup = book.ingest_raw_execution(ev)
    dup = apply_merged_to_ledger(
        book,
        merged_dup,
        state=state,
        action=owner["action"],
        seen=ledger_seen,
        primary_side="long",
    )
    assert dup == "duplicate"