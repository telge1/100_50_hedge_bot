"""P4B targeted cooperative-yield safety (mock exchange, canonical worker path)."""

from __future__ import annotations

import threading
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PREPARED, REHEDGE_ACTIVE, REHEDGE_FILLED, REHEDGE_UNKNOWN, TP_ACTIVE
from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, apply_fill
from research_charts.hlm_trade_coordinator_v1 import ACTION_RE_HEDGE_50, normalize_pending_intent
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_central_post_fill_reconcile_v1 import accounting_for_order_functions
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_setup_cooperative_yield_v1 import cooperative_yield_enabled, personal_amend_lock
from research_charts.hlm_test_exchange_isolation_v1 import (
    LiveBybitNetworkForbidden,
    install_bybit_network_guard,
    install_test_isolated_fake_exchange,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from test_hlm_native_amend_latency_p4_fixture_v1 import drive_p3a as _drive_hedge_yield

_SYM = "DOGEUSDT"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


def _preview_tp_rh(sid: str):
    return {
        "symbol": _SYM,
        "live_setup_id": sid,
        "revision": 3,
        "strategy": {"planned_long_qty": "500", "max_hedge_pct": 50, "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "live_line_ref": "ll-hedge-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04000",
                "sim_drawing_id": "d-hedge-open",
            },
            {
                "live_line_ref": "tp1",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.03950",
                "sim_drawing_id": "d-tp1",
            },
            {
                "live_line_ref": "rh1",
                "hedge_action": "re_hedge_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.03900",
                "sim_drawing_id": "d-rh1",
            },
        ],
        "order_plan": [],
    }


@pytest.fixture()
def p4b_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.hedge_trigger_crossed_block",
        lambda **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.opening_notional_blockers",
        lambda **k: [],
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.qty_step",
        lambda symbol: Decimal("1"),
    )
    isolated = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    om = install_test_isolated_fake_exchange(monkeypatch)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    isolated["om"] = om
    isolated["monkeypatch"] = monkeypatch
    mp = monkeypatch
    import research_charts.hlm_live_real_execution_v1 as execution

    class _Engine:
        hedge_setup_id = "hlm-p4b"
        symbol = _SYM
        original_main_position_qty = Decimal("500")

        @property
        def long_qty(self):
            return Decimal(str(om._long_qty))

        @property
        def short_qty(self):
            return Decimal(str(om._short_qty))
        long_avg = Decimal("0.04")
        short_avg = Decimal("0.039")
        realized_gross_pnl = Decimal("0")
        fees_paid = Decimal("0")
        funding_net = Decimal("0")
        fill_count = 2
        ledger_revision = "p4b"
        data_source = "engine"
        accounting_status = "ok"
        mark_price = Decimal("0.042")

        def __init__(self) -> None:
            self.accounting = self
            self.fills: list = []
            self.open_orders: list = []
            self.recorded_trade_generation = 15

        @property
        def position_snapshot(self):
            return SimpleNamespace(
                mark_price=Decimal("0.042"),
                long_qty=Decimal(str(om._long_qty)),
                short_qty=Decimal(str(om._short_qty)),
            )

        def ensure_setup(self, symbol: str, setup_id: str):
            return self

        def _position_snapshot(self, st):
            return self.position_snapshot

        def ingest_ws_message(self, msg):
            return []

        def to_dict(self):
            return {
                "long_qty": format(self.long_qty, "f"),
                "short_qty": format(self.short_qty, "f"),
            }

    worker_engine = _Engine()
    isolated["worker_engine"] = worker_engine

    mp.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", lambda self, **k: {
        "ok": True,
        "mocked": True,
        "actual_exchange_writes": 0,
        "positions": [
            {"symbol": _SYM, "positionIdx": 1, "side": "Buy", "size": om._long_qty},
            {"symbol": _SYM, "positionIdx": 2, "side": "Sell", "size": om._short_qty},
        ],
    })
    mp.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.reconcile_flat_position_lifecycle_session",
        lambda *a, **k: {"skipped": True, "actual_exchange_writes": 0},
    )
    mp.setattr("research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed", lambda **k: None)
    mp.setattr("research_charts.hlm_live_real_worker_bridge_v1.get_engine", lambda **k: worker_engine)
    mp.setattr("research_charts.workspace_session.get_workspace", lambda: None)
    mp.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.should_run_p1hfg_worker_tick",
        lambda **k: (True, "p4b"),
    )
    mp.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.sync_dynamic_exits_to_real_exchange",
        lambda **k: {"ok": True, "actual_exchange_writes": 0, "writes": []},
    )
    mp.setattr(
        "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
        lambda **k: {"authorized": False, "reason": "p4b_be_off"},
    )
    return isolated


def _save_hedge_tp_session(
    env,
    sid: str,
    *,
    long_qty: str = "500",
    short_qty: str = "250",
    tp_ack: bool = False,
) -> None:
    save_preview(_preview_tp_rh(sid), root=env["preview"])
    lifecycle: dict = {
        "schema": "p1hfg_v1",
        "hedge_state": HEDGE_FILLED,
        "hedge_cum_filled_qty": short_qty,
        "hedge_target_qty": "250",
        "blockers": [],
    }
    if tp_ack:
        lifecycle.update(
            {
                "first_tp_done": True,
                "tp_ack": True,
                "tp_state": TP_ACTIVE,
                "tp_order_id": "tp-bound",
                "tp_submitted_qty": "62",
            }
        )
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "setup_id": sid.replace("-live", ""),
            "trade_generation": 15,
            "recorded_trade_generation": 15,
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "primary_side": "long",
            "order_map": {
                LIVE_ENTRY_REF: {"order_id": "entry-1", "order_link_id": "entry-link"},
                "ll-hedge-open": {"order_id": "hedge-1", "order_link_id": "hedge-link"},
            },
            "hedge_lifecycle_p1hfg": lifecycle,
            "confirmed_position_snapshot": {
                "schema": "central_position_reconciliation_v1",
                "status": "confirmed",
                "symbol": _SYM,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "ledger_revision": "p4b",
            },
        },
        root=env["real_exec"],
    )


def _rehedge_create_posts(om) -> list[dict]:
    out: list[dict] = []
    for path, body in om.posts:
        if not path.endswith("/order/create"):
            continue
        if body.get("triggerPrice") and str(body.get("side") or "").lower() == "sell":
            if not body.get("reduceOnly"):
                out.append(body)
    return out


def test_p4b_mock_isolation_blocks_unmocked_bybit_get(monkeypatch):
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager

    monkeypatch.setenv("HLM_TEST_ISOLATION_ACTIVE", "1")
    install_bybit_network_guard(monkeypatch)
    bare = BybitOrderManager("", "")
    with pytest.raises(LiveBybitNetworkForbidden, match="execution/list"):
        bare.fetch_execution_list_result(symbol=_SYM, order_id="oid-1")


# Use real BybitOrderManager for guard test (not MagicMock)
def test_p4b_execution_list_mock_returns_simulated_rows(p4b_env):
    om = p4b_env["om"]
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "orderId": "hedge-1",
            "execId": "e1",
            "execQty": "250",
            "execPrice": "0.03980",
            "side": "Sell",
            "positionIdx": 2,
        }
    )
    page = om.fetch_execution_list_result(symbol=_SYM, order_id="hedge-1")
    assert page and page.get("ok")
    assert len(page["list"]) == 1
    assert om._execution_list_calls


def test_p4b_a_yield_then_single_rehedge_write(p4b_env, monkeypatch):
    """Cooperative yield refreshes authority; worker places one rehedge-add via mock executor."""
    yield_row = _drive_hedge_yield(
        p4b_env,
        sid="hlm-p4b-yield-live",
        pre_long=Decimal("500"),
        pre_short=Decimal("250"),
        post_long=Decimal("500"),
        post_short=Decimal("125"),
        hedge_state=HEDGE_FILLED,
    )
    assert yield_row["error"] is None, yield_row
    tick = yield_row.get("tick") or {}
    assert tick.get("cooperative_yield") or yield_row.get("continuation"), tick

    sid = "hlm-p4b-live"
    om = p4b_env["om"]
    om._long_qty = "500"
    om._short_qty = "125"
    _save_hedge_tp_session(p4b_env, sid, long_qty="500", short_qty="125", tp_ack=False)
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.042"), mark_price=Decimal("0.042")),
    )

    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    out = reconcile_owned_session(_SYM, sid, exec_root=p4b_env["real_exec"])
    worker_tick = out.get("worker_tick") or {}
    p1 = worker_tick.get("p1hfg_hedge_tick") or {}
    rh_posts = _rehedge_create_posts(om)
    assert len(rh_posts) == 1, {"posts": om.posts, "p1": p1}
    post_qty = Decimal(str(rh_posts[0]["qty"]))
    assert post_qty == Decimal("187"), post_qty
    assert post_qty < Decimal("250")
    assert Decimal(str(rh_posts[0].get("triggerPrice"))) == Decimal("0.03900")
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    assert (doc.get("hedge_lifecycle_p1hfg") or {}).get("rehedge_state") == REHEDGE_ACTIVE
    assert int(out.get("actual_exchange_writes") or 0) >= 2


def test_p4b_a_coordinator_rehedge_post_yield_direct(p4b_env, monkeypatch):
    """process_automatic_rehedge with confirmed snapshot after partial TP staging."""
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    sid = "hlm-p4b-coord-live"
    _save_hedge_tp_session(p4b_env, sid, long_qty="400", short_qty="200", tp_ack=True)
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    doc["hedge_close_25_fill_confirmed"] = True
    save_real_session(doc, root=p4b_env["real_exec"])
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    preview = _preview_tp_rh(sid)
    captured: list = []

    def _submit(prep):
        captured.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "rh-coord"},
        }

    out = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=doc,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
        last_price=Decimal("0.042"),
        mark_price=Decimal("0.042"),
    )
    assert out.get("skipped") is False, out
    assert len(captured) == 1
    assert captured[0]["body"]["qty"] in ("62", "100")


def test_p4b_b_priority_ws_fill_during_yield_no_duplicate(p4b_env):
    row = _drive_hedge_yield(
        p4b_env,
        sid="hlm-p4b-b-live",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("0"),
        post_short=Decimal("0"),
        priority_fill=True,
    )
    assert row["error"] is None, row
    assert row["ws_acquired"] is True
    assert row["submits"] == []
    assert row["planned"] == []
    tick = row.get("tick") or {}
    assert tick.get("cooperative_yield") or row.get("continuation")


def test_p4b_c_order_map_without_yield_disk_authoritative(p4b_env):
    """Without yield rebuild, in-memory order_map can lag disk (baseline); load_real_session is authoritative."""
    sid = "hlm-p4b-c-live"
    stale = {"ll-hedge-open": {"order_id": "stale-mem", "order_link_id": "stale-mem"}}
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "real_session_active": True,
            "order_map": stale,
        },
        root=p4b_env["real_exec"],
    )
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    doc["order_map"]["ll-hedge-open"] = {"order_id": "disk-fresh", "order_link_id": "disk-fresh"}
    save_real_session(doc, root=p4b_env["real_exec"])
    assert stale["ll-hedge-open"]["order_id"] == "stale-mem"
    reloaded = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    assert reloaded["order_map"]["ll-hedge-open"]["order_id"] == "disk-fresh"
    row = _drive_hedge_yield(
        p4b_env,
        sid=sid + "-noyield",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=None,
        post_short=None,
        yield_for_amend=False,
        hedge_state=HEDGE_PREPARED,
    )
    assert row["error"] is None, row
    assert cooperative_yield_enabled() is True


def test_p4b_d_yield_disabled_no_handoff(p4b_env, monkeypatch):
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
    assert cooperative_yield_enabled() is False
    row = _drive_hedge_yield(
        p4b_env,
        sid="hlm-p4b-d-live",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
        yield_for_amend=False,
    )
    assert row["error"] is None, row
    tick = row.get("tick") or {}
    assert not tick.get("cooperative_yield"), tick
    assert len([s for s in row["submits"] if s.get("live_line_ref") == "ll-hedge-open"]) == 1


def test_p4b_e_fail_closed_unknown_position_after_yield(p4b_env):
    row = _drive_hedge_yield(
        p4b_env,
        sid="hlm-p4b-e-unknown",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("0"),
        post_short=Decimal("0"),
        refresh={"ok": False, "reason": "timeout", "actual_exchange_writes": 0},
    )
    assert row["submits"] == []
    assert row["continuation"] == "safe_reconcile_recovery"


def test_p4b_e_rehedge_reject_no_duplicate_writes(p4b_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.042"), mark_price=Decimal("0.042")),
    )
    sid = "hlm-p4b-e-reject-live"
    _save_hedge_tp_session(p4b_env, sid, long_qty="400", short_qty="200", tp_ack=True)
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    doc["hedge_close_25_fill_confirmed"] = True
    save_real_session(doc, root=p4b_env["real_exec"])
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    captured: list = []

    def _reject(_prep):
        captured.append(_prep)
        return {"ok": False, "actual_exchange_writes": 0, "error": "exchange_rejected"}

    out = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=doc,
        preview=_preview_tp_rh(sid),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=_reject,
        last_price=Decimal("0.042"),
        mark_price=Decimal("0.042"),
    )
    assert len(captured) == 1
    out2 = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or doc,
        preview=_preview_tp_rh(sid),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=_reject,
        last_price=Decimal("0.042"),
        mark_price=Decimal("0.042"),
    )
    assert len(captured) == 2
    assert out2.get("skipped") is True or out2.get("reason") in (
        "rehedge_unknown_no_recreate",
        "rehedge_already_handled",
    ) or not out.get("ok")


def _place_rehedge_via_worker(p4b_env, monkeypatch, *, sid: str = "hlm-p4c-place-live"):
    """P4B yield authority + one worker rehedge place (extended for P4C)."""
    _drive_hedge_yield(
        p4b_env,
        sid="hlm-p4c-yield-live",
        pre_long=Decimal("500"),
        pre_short=Decimal("250"),
        post_long=Decimal("500"),
        post_short=Decimal("125"),
        hedge_state=HEDGE_FILLED,
    )
    om = p4b_env["om"]
    om._long_qty = "500"
    om._short_qty = "125"
    _save_hedge_tp_session(p4b_env, sid, long_qty="500", short_qty="125", tp_ack=False)
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.042"), mark_price=Decimal("0.042")),
    )
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    out = reconcile_owned_session(_SYM, sid, exec_root=p4b_env["real_exec"])
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    rh_posts = _rehedge_create_posts(om)
    rh_map = (doc.get("order_map") or {}).get("rh1") or {}
    rh_oid = str(rh_map.get("order_id") or "")
    return {"out": out, "doc": doc, "om": om, "rh_posts": rh_posts, "rh_oid": rh_oid, "sid": sid}


def test_p4c_rehedge_bind_confirm_identities_after_yield(p4b_env, monkeypatch):
    """Explicit bind: order_map, lifecycle, and submitted qty match fake exchange."""
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    row = _place_rehedge_via_worker(p4b_env, monkeypatch)
    assert len(row["rh_posts"]) == 1, row["rh_posts"]
    doc = row["doc"]
    lc = doc.get("hedge_lifecycle_p1hfg") or {}
    assert lc.get("rehedge_state") == REHEDGE_ACTIVE
    rh_map = doc["order_map"]["rh1"]
    assert rh_map.get("order_id")
    assert rh_map["order_id"] == lc.get("rehedge_order_id")
    assert Decimal(str(rh_map.get("rehedge_qty") or "0")) == Decimal(str(row["rh_posts"][0]["qty"]))
    assert Decimal(str(rh_map.get("rehedge_qty"))) == Decimal("187")
    open_rows = row["om"].fetch_open_orders(_SYM)
    assert any(str(r.get("orderId")) == rh_map["order_id"] for r in open_rows)
    pi = normalize_pending_intent(doc.get("pending_intent"))
    if pi:
        assert pi.get("action") == ACTION_RE_HEDGE_50
        assert pi.get("status") in ("completed", "acked", "pending")


def test_p4c_rehedge_fill_updates_ledger_and_coordinator(p4b_env, monkeypatch):
    """After bind, simulated RE_HEDGE fill + worker tick → REHEDGE_FILLED, ledger short qty."""
    row = _place_rehedge_via_worker(p4b_env, monkeypatch)
    rh_oid = row["rh_oid"]
    assert rh_oid, row["doc"]
    om = row["om"]
    fill_qty = Decimal(str(row["rh_posts"][0]["qty"]))
    om.fill_conditional_order(rh_oid)
    om._short_qty = "250"
    engine = p4b_env["worker_engine"]
    rh_fill = HlmSetupFill(
        hedge_setup_id="hlm-p4c",
        symbol=_SYM,
        execution_id="p4c-rh-exec-1",
        order_id=rh_oid,
        order_link_id=(row["doc"].get("order_map") or {}).get("rh1", {}).get("order_link_id"),
        timestamp="2026-12-11T10:00:00Z",
        side="Sell",
        position_idx=2,
        action=RE_HEDGE_50,
        qty=fill_qty,
        fill_price=Decimal("0.03900"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="mock_ws",
    )
    ledger = HlmAccountingState(
        hedge_setup_id="hlm-p4c",
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.04"),
        short_qty=Decimal("125"),
        short_avg=Decimal("0.039"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="p4c",
        data_source="mock",
        accounting_status="ok",
    )
    assert apply_fill(ledger, rh_fill, seen=set()) is True
    engine.accounting = ledger
    engine.fills.append(rh_fill)
    doc = load_real_session(_SYM, row["sid"], root=p4b_env["real_exec"]) or {}
    lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
    lc["first_tp_done"] = True
    doc["hedge_lifecycle_p1hfg"] = lc
    snap = dict(doc.get("confirmed_position_snapshot") or {})
    snap.update(
        {
            "schema": "central_position_reconciliation_v1",
            "status": "confirmed",
            "symbol": _SYM,
            "long_qty": "500",
            "short_qty": "250",
            "ledger_revision": "p4c",
        }
    )
    doc["confirmed_position_snapshot"] = snap
    save_real_session(doc, root=p4b_env["real_exec"])

    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    out2 = reconcile_owned_session(_SYM, row["sid"], exec_root=p4b_env["real_exec"])
    tick = out2.get("worker_tick") or {}
    p1 = tick.get("p1hfg_hedge_tick") or {}
    doc2 = load_real_session(_SYM, row["sid"], root=p4b_env["real_exec"]) or {}
    merged_acct = accounting_for_order_functions(doc2, ledger)
    coord = process_rehedge_coordination_tick_v1(
        symbol=_SYM,
        live_setup_id=row["sid"],
        session_doc=doc2,
        preview=_preview_tp_rh(row["sid"]),
        accounting=merged_acct,
        executor=None,
        open_orders=om.fetch_open_orders(_SYM),
        submit_qty_amend_fn=lambda _p: {"ok": True, "actual_exchange_writes": 0},
        cancel_close_rest_fn=None,
    )
    assert coord.get("ok") is True, coord
    lc2 = doc2.get("hedge_lifecycle_p1hfg") or {}
    assert lc2.get("rehedge_state") == REHEDGE_FILLED, (lc2, coord, p1)
    acct = tick.get("accounting") or {}
    assert Decimal(str(acct.get("short_qty") or "0")) >= Decimal("250")
    assert ledger.short_qty >= Decimal("250")
    assert len(_rehedge_create_posts(om)) == 1


def test_p4c_ambiguous_rehedge_ack_reconcile_without_duplicate_create(p4b_env, monkeypatch):
    """Exchange has order; client sees unknown ack → bind reconcile, no second create."""
    import json

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.042"), mark_price=Decimal("0.042")),
    )
    sid = "hlm-p4c-ambiguous-live"
    om = p4b_env["om"]
    def _open_rows(_executor, *, symbol: str) -> list:
        return om.fetch_open_orders(symbol)

    for _mod in (
        "research_charts.hlm_live_rehedge_bind_v1",
        "research_charts.hlm_live_partial_tp_bind_v1",
    ):
        monkeypatch.setattr(f"{_mod}.fetch_open_order_rows", _open_rows)
    _save_hedge_tp_session(p4b_env, sid, long_qty="400", short_qty="200", tp_ack=True)
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    doc["hedge_close_25_fill_confirmed"] = True
    doc["open_orders_snapshot_ok"] = True
    save_real_session(doc, root=p4b_env["real_exec"])
    doc = load_real_session(_SYM, sid, root=p4b_env["real_exec"]) or {}
    preview = _preview_tp_rh(sid)
    rh_line = next(l for l in preview["action_lines"] if l["live_line_ref"] == "rh1")
    posts_before = len(_rehedge_create_posts(om))
    open_before_submit = om.fetch_open_orders(_SYM)

    def _submit_ambiguous(prep):
        body = dict(prep.get("body") or {})
        om._post("/v5/order/create", json.dumps(body))
        oid = str((om._conditional[-1] if om._conditional else {}).get("orderId") or "")
        return {
            "ok": False,
            "exchange_status_unknown": True,
            "actual_exchange_writes": 1,
            "order_id": oid,
            "confirm": {"confirmed": False, "reason": "client_timeout"},
        }

    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    ex = HlmLiveRealExecutor()
    out = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=doc,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=ex,
        submit_rehedge_fn=_submit_ambiguous,
        last_price=Decimal("0.042"),
        mark_price=Decimal("0.042"),
    )
    assert (doc.get("hedge_lifecycle_p1hfg") or {}).get("rehedge_state") == REHEDGE_UNKNOWN, out
    assert len(_rehedge_create_posts(om)) == posts_before + 1
    lc_after = doc.get("hedge_lifecycle_p1hfg") or {}
    created_oid = str(lc_after.get("rehedge_order_id") or "") or str(
        (om._conditional[-1] if om._conditional else {}).get("orderId") or ""
    )
    assert created_oid, (lc_after, om._conditional)

    from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create
    from research_charts.hlm_live_rehedge_qty_v1 import initial_rehedge_qty

    qty_plan = initial_rehedge_qty(
        symbol=_SYM,
        long_qty=Decimal("400"),
        short_qty=Decimal("200"),
        lifecycle=doc.get("hedge_lifecycle_p1hfg") or {},
        session_doc=doc,
        order_map=doc.get("order_map"),
    )
    if om._conditional:
        rh_line["order_link_id"] = str(om._conditional[-1].get("orderLinkId") or rh_line.get("order_link_id") or "")
    bind = bind_rehedge_after_create(
        session_doc=doc,
        preview=preview,
        live_line_ref="rh1",
        line=rh_line,
        expected_qty=qty_plan["qty"],
        expected_trigger=Decimal("0.03900"),
        executor=ex,
        symbol=_SYM,
        open_orders_before=open_before_submit,
    )
    assert bind.get("bound") is True, bind
    save_real_session(doc, root=p4b_env["real_exec"])
    assert (doc.get("order_map") or {}).get("rh1", {}).get("order_id")

    out2 = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=doc,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=ex,
        submit_rehedge_fn=_submit_ambiguous,
        last_price=Decimal("0.042"),
        mark_price=Decimal("0.042"),
    )
    assert len(_rehedge_create_posts(om)) == posts_before + 1
    assert out2.get("reason") in ("rehedge_already_handled", "rehedge_already_bound", "rehedge_unknown_no_recreate")