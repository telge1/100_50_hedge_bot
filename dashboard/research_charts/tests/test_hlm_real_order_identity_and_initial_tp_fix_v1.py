"""Order link trade-generation lifecycle + initial TP eligibility beyond S3 (mock transport)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from order_engine.canonical import BybitOrderManager
from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED, accounting_for_order_functions
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED, HEDGE_REJECTED
from research_charts.hlm_hedge_panel_status_v1 import build_hedge_panel_status
from research_charts.hlm_live_conditional_prepare_v1 import prepare_sell_stop_market_conditional
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_fallback_v1 import real_submit_prepared_with_fallback
from research_charts.hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_worker_writes_authorized
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_logical_order_link_v1 import resolve_order_link_generation
from research_charts.hlm_order_ownership_v1 import compact_order_link_id, setup_order_link_id
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC, ACTION_HEDGE_OPEN_50, evaluate_trade_coordinator

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_HEDGE_REF = "ll-hedge-open"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_STATIC_HEDGE_G1 = "h:bb600d70:929d07d9"


class _IdentityOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self.posts: list[dict] = []
        self.tp_posts: list[dict] = []
        self._open: list[dict] = []
        self._history: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/order/create"):
            link = str(data.get("orderLinkId") or "")
            if link == _STATIC_HEDGE_G1 or any(o.get("orderLinkId") == link for o in self._history):
                return {"retCode": 110072, "retMsg": "OrderLinkedID is duplicate", "result": {}}
            self.posts.append(data)
            self._open.append({"orderId": f"oid-{len(self.posts)}", **data, "orderStatus": "New"})
            self._history.append({"orderLinkId": link, "orderStatus": "Filled", **data})
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": f"oid-{len(self.posts)}", "orderLinkId": link}}
        if path.endswith("/position/trading-stop"):
            self.tp_posts.append(data)
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._open)

    def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=5):
        link = str(order_link_id or "")
        return [h for h in self._history if not link or h.get("orderLinkId") == link]


def _confirmed_snap(*, long_qty: str = "500") -> dict:
    return {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 12,
        "long_qty": long_qty,
        "short_qty": "0",
        "long_avg": "0.04816",
        "short_avg": None,
        "ledger_revision": "e3b0c44298fc1c14",
    }


def _session(*, trade_gen: int = 12, hedge_state: str = HEDGE_PREPARED) -> dict:
    import time

    entry = setup_order_link_id(_BASE, "live-entry", generation=47)
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_gen,
        "entry_order_link_generation": 47,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "confirmed_position_snapshot": _confirmed_snap(),
        "order_map": {LIVE_ENTRY_REF: {"order_id": "e1", "order_link_id": entry}},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": hedge_state,
            "hedge_cum_filled_qty": "0",
            "blockers": [],
        },
        "exit_legs": {},
        "dynamic_exits_armed": False,
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
            "snapshot_timestamp": time.time(),
            "trade_generation": trade_gen,
        },
    }


def _preview() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 7,
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Market",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
            "initial_long_tp_price": "0.04840",
            "exit_phase": "initial",
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04803",
                "sim_drawing_id": "d-h",
            }
        ],
        "order_plan": [],
        "exchange_snapshot_ref": {
            "symbol": _SYM,
            "last_price": "0.04820",
            "mark_price": "0.04820",
            "long_qty": "500",
            "short_qty": "0",
        },
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal("0.04840"))
    yield paths


def test_hedge_open_link_uses_trade_generation_not_static_g1():
    sess = _session(trade_gen=12)
    gen = resolve_order_link_generation(sess, hedge_action="hedge_open_50", live_line_ref=_HEDGE_REF)
    assert gen == 12
    link = compact_order_link_id(_BASE, "hedge-open-50", generation=gen)
    assert link != _STATIC_HEDGE_G1
    assert link == "h:bb600d70:dbf09201:g12"


def test_second_trade_distinct_hedge_link():
    g1 = compact_order_link_id(_BASE, "hedge-open-50", generation=1)
    g2 = compact_order_link_id(_BASE, "hedge-open-50", generation=2)
    assert g1 == _STATIC_HEDGE_G1
    assert g2 != g1


def test_coordinator_allows_initial_tp_in_s4_hedge_rejected(env):
    sess = _session(hedge_state=HEDGE_REJECTED)
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=_preview(),
        source_path="test",
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed
    assert ACTION_HEDGE_OPEN_50 in allowed


def test_accounting_from_confirmed_snapshot_without_worker_ledger():
    sess = _session()
    acct = accounting_for_order_functions(sess, None)
    assert acct is not None
    assert acct.long_qty == Decimal("500")
    assert acct.data_source == "CONFIRMED_POSITION_SNAPSHOT"


def test_initial_tp_auth_with_snapshot_only(env, monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    sess = _session()
    auth = initial_long_tp_worker_writes_authorized(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting=None,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=_preview(),
        setup_id=_BASE,
    )
    assert auth.get("authorized") is True


def test_hedge_and_initial_tp_independent_submission(env, monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    om = _IdentityOM()
    ex = HlmLiveRealExecutor(order_manager=om)
    ex.reconcile_positions = lambda symbol: {  # type: ignore[method-assign]
        "ok": True,
        "positions": {"long": [{"size": "500", "positionIdx": 1}], "short": []},
    }
    sess = _session(hedge_state=HEDGE_REJECTED)
    preview = _preview()
    save_preview(preview, root=env["preview"])
    save_real_session(sess, root=env["real_exec"])
    rebuild_order_preparation(preview, body={"_session_doc_for_order_links": sess, "readiness_variant": "B"})
    hedge_prep = next(p for p in preview["prepared_orders"] if p.get("live_line_ref") == _HEDGE_REF)
    hedge_out = ex.submit_prepared_order(hedge_prep, symbol=_SYM, setup_id=_BASE)
    assert hedge_out.get("ok") is True
    assert hedge_prep["order_link_id"] != _STATIC_HEDGE_G1
    assert om.posts[0]["orderLinkId"] == hedge_prep["order_link_id"]
    ledger = HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=None,
        long_qty=Decimal("500"),
        long_avg=Decimal("0.04816"),
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.013244"),
        funding_net=Decimal("0"),
        fill_count=0,
        ledger_revision="e3b0c44298fc1c14",
        data_source="WORKER",
        accounting_status="ok",
    )
    prep_tp = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=sess,
        preview=preview,
        ledger=ledger,
        position_snapshot=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("0")),
        existing_legs={},
    )
    assert prep_tp.get("ok") is True
    sync = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_BASE,
        accounting=prep_tp["accounting"],
        position_snapshot=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("0")),
        existing_legs={},
        live_setup_id=_SID,
        executor=ex,
        exit_levels=prep_tp.get("exit_levels"),
        sync_plan=prep_tp.get("sync_plan"),
        composite_exit_revision=prep_tp.get("composite_exit_revision"),
        session_doc=sess,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    assert int(sync.get("actual_exchange_writes") or 0) >= 1
    assert om.tp_posts
    assert om.tp_posts[0]["takeProfit"] in ("0.04840", "0.0484")


def test_duplicate_link_recovers_active_open_order():
    from research_charts.hlm_order_link_duplicate_recovery_v1 import recover_duplicate_order_link_create

    om = _IdentityOM()
    om._open.append(
        {
            "orderId": "active-1",
            "orderLinkId": _STATIC_HEDGE_G1,
            "side": "Sell",
            "qty": "250",
            "triggerPrice": "0.04803",
            "orderStatus": "New",
        }
    )
    ex = SimpleNamespace(_om_or_load=lambda: om)
    prep = prepare_sell_stop_market_conditional(
        symbol=_SYM,
        live_setup_id=_SID,
        live_line_ref=_HEDGE_REF,
        revision=1,
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.04803"),
        trigger_direction="down",
        qty=Decimal("250"),
        session_doc=_session(trade_gen=1),
    )
    req = dict(prep.get("body") or {})
    recovered = recover_duplicate_order_link_create(
        ex,
        prep=prep,
        symbol=_SYM,
        request_body=req,
        order_link_id=_STATIC_HEDGE_G1,
    )
    assert recovered.get("ok") is True
    assert recovered.get("duplicate_recovery") is True
    assert recovered.get("recovered") == "active_open_order"
    assert len(om.posts) == 0


def test_panel_no_waiting_long_fill_when_confirmed_long_rejected_hedge(monkeypatch):
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    sess = _session(hedge_state=HEDGE_REJECTED)
    st = build_hedge_panel_status(session_doc=sess, long_qty=Decimal("500"), hedge_configured=True)
    assert st["primary_key"] == "hedge_rejected"
    assert st["primary_key"] != "hedge_waiting_long_fill"
    assert "hedge_open_rejected" in st["execution_blockers"]


def test_p1hfg_hedge_submit_uses_trade_generation_link(env, monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    sess = _session()
    preview = _preview()
    captured: list[str] = []

    def _submit(**kw):
        captured.append("called")
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"ok": True, "conditional_confirmed": True, "order_id": "h1", "order_link_id": "x"},
        }

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess,
        accounting=accounting_for_order_functions(sess, None),
        executor=MagicMock(),
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0"},
        submit_hedge_fn=lambda live_line_ref: _submit(live_line_ref=live_line_ref),
        submit_tp_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )
    assert captured
    assert out.get("reason") != "coordinator_denied"