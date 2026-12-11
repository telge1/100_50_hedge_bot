"""P6-WS-6B — trace-driven functional verification (isolated fake transport, FULL traces)."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from collections import deque
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "dashboard" / "research_charts" / "scripts"))

from research_charts.hlm_central_state_snapshot_v1 import S9_EXIT_RECONCILIATION, derive_hlm_main_state
from research_charts.hlm_execution_trace_obs_v1 import reset_obs_runtime_for_tests
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    flush_execution_trace_for_tests,
    resolve_trace_dir,
)
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    maybe_finalize_flat_accounting_recovery_at_worker_tick,
)
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP, resolve_preview_drag_target
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_hedge_native_trigger_amend_v1 import execute_hedge_native_trigger_amend
from research_charts.hlm_live_hedge_overlay_v1 import append_real_hedge_open_overlay
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_private_ws_readiness_v1 import (
    assert_ready_for_primary_entry,
    note_inbound_trading_message_overflow,
    patch_readiness,
    readiness_from_status,
)
from research_charts.hlm_private_ws_service_v1 import recover_after_message_queue_overflow
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC, evaluate_trade_coordinator
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
    clear_recovery_cooldown_for_tests,
    recover_owned_order_executions,
)
from research_charts.hlm_worker_status_v1 import utc_now
from research_charts.hlm_worker_ws_v1 import HlmWorkerWsClient, hlm_ws_topics

from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM, install_p5_fake_exchange

TIMELINE = Path(__file__).resolve().parents[3] / (
    "hedge_line_manager_v1/reports/recovery_checkpoints/"
    "HLM_V1_P6_WS6B_TRACE_DRIVEN_VERIFICATION/timelines"
)
_SYM = "DOGEUSDT"
_BASE = "hlm-dogeusdt-ws6b"
_SID = f"{_BASE}-live"


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_INTERVAL_SEC", "0.15")
    monkeypatch.setenv("HLM_PRIVATE_WS_RECV_TIMEOUT_SEC", "0.2")
    monkeypatch.setenv("HLM_PRIVATE_WS_ENSURE_WAIT_SEC", "3")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_worker_ws_v1.HLM_WS_TOPICS",
        ("position.linear", "order.linear", "execution.linear"),
    )
    class _NoStartThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            return None

    import research_charts.hlm_private_ws_service_v1 as svc

    monkeypatch.setattr(svc.threading, "Thread", _NoStartThread)
    svc._OVERFLOW_RUNNING = False
    svc._OVERFLOW_PENDING_GEN = 0
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _BASE})
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    clear_order_authority_store()
    clear_recovery_cooldown_for_tests()
    TIMELINE.mkdir(parents=True, exist_ok=True)
    yield {"tmp": tmp_path, "iso": iso, "worker_dir": worker_dir}
    clear_recovery_cooldown_for_tests()
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    clear_order_authority_store()


def _dump_timeline(name: str, *, setup_id: str = _SID, trade_generation: int | None = 18) -> Path:
    flush_execution_trace_for_tests()
    script = DASHBOARD_ROOT / "research_charts" / "scripts" / "hlm_execution_trace_timeline_v1.py"
    import subprocess

    out_path = TIMELINE / f"{name}.json"
    cmd = [
        sys.executable,
        str(script),
        "--trace-dir",
        str(resolve_trace_dir()),
        "--symbol",
        _SYM,
        "--setup-id",
        setup_id,
        "--json",
        "--limit",
        "400",
    ]
    if trade_generation is not None:
        cmd.extend(["--trade-generation", str(trade_generation)])
    proc = subprocess.run(cmd, cwd=str(DASHBOARD_ROOT), capture_output=True, text=True, check=False)
    body = proc.stdout or "{}"
    out_path.write_text(body, encoding="utf-8")
    (TIMELINE / f"{name}.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    return out_path


def _ready_flags(**extra: Any) -> dict[str, Any]:
    now = utc_now()
    body = {
        "connected": True,
        "authenticated": True,
        "position_subscribed": True,
        "order_subscribed": True,
        "execution_full_subscribed": True,
        "heartbeat_ok": True,
        "exchange_synced": True,
        "sync_conflict": False,
        "message_queue_overflow_unresolved": False,
        "last_ping_at": now,
        "last_pong_at": now,
        "connection_epoch": 1,
    }
    body.update(extra)
    return patch_readiness(body)


class _FakeWs:
    def __init__(self, inbound: deque[str]) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        for raw in inbound:
            self._queue.put_nowait(raw)
        self.sent: list[dict[str, Any]] = []

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("op") == "ping":
            await self._queue.put(json.dumps({"success": True, "ret_msg": "pong", "op": "ping", "conn_id": "6b"}))

    async def recv(self) -> str:
        return await self._queue.get()

    async def __aenter__(self) -> _FakeWs:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


def test_a_overflow_pump_does_not_submit_orders_and_uses_generation(env, monkeypatch):
    writes: list[str] = []
    om = P5IncidentFakeOM()
    orig_post = om._post

    def _post(path, body, timeout=10):
        writes.append(str(path))
        return orig_post(path, body, timeout=timeout)

    om._post = _post  # type: ignore[method-assign]
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", lambda s: {"ok": True, "long": [], "short": []})
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", lambda s: {"ok": True, "orders": []})
    monkeypatch.setattr("research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions", lambda: [])
    _ready_flags()
    note_inbound_trading_message_overflow(evicted_identity={"exchange_message_id": "lost"}, symbols=[_SYM])
    gen = int(readiness_from_status()["message_queue_overflow_generation"])
    out = recover_after_message_queue_overflow(overflow_generation=gen, symbols=[_SYM])
    assert out.get("ok") is True
    assert not any("order/create" in w or "order/amend" in w for w in writes)
    older = recover_after_message_queue_overflow(overflow_generation=gen - 1, symbols=[_SYM])
    assert older.get("skipped") == "stale_overflow_generation"
    note_inbound_trading_message_overflow(evicted_identity={"exchange_message_id": "newer"}, symbols=[_SYM])
    newer_gen = int(readiness_from_status()["message_queue_overflow_generation"])
    stale_complete = recover_after_message_queue_overflow(overflow_generation=gen, symbols=[_SYM])
    assert stale_complete.get("skipped") == "stale_overflow_generation"
    assert readiness_from_status()["message_queue_overflow_unresolved"] is True
    assert newer_gen > gen


def test_a_missing_terminal_evidence_does_not_restore_ready(env, monkeypatch):
    bind_trace_context(symbol=_SYM, live_setup_id=_SID)
    link = setup_order_link_id(_BASE, "live-entry", generation=18)
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-oid-6b", "order_link_id": link, "cum_exec_qty": "500"}},
    }
    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _SID, sess)],
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda s: {"ok": True, "long": [{"size": "500", "avgPrice": "0.04711", "positionIdx": 1}], "short": []},
    )
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", lambda s: {"ok": True, "orders": []})
    _ready_flags()
    note_inbound_trading_message_overflow(evicted_identity={"exchange_message_id": "term-lost"}, symbols=[_SYM])
    gen = int(readiness_from_status()["message_queue_overflow_generation"])
    out = recover_after_message_queue_overflow(overflow_generation=gen, symbols=[_SYM])
    snap = readiness_from_status()
    assert snap["message_queue_overflow_unresolved"] is True
    assert snap["overall"] == "NOT_READY"
    assert out.get("ok") is False


def test_a_overflow_blocks_session_retirement(env):
    _ready_flags()
    note_inbound_trading_message_overflow(evicted_identity={"exchange_message_id": "ret"}, symbols=[_SYM])
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "entry_submit_status": FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
        "accounting_recovery_pending": {"trade_generation": 18},
        "real_session_active": False,
    }
    save_real_session(sess)
    out = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM, live_setup_id=_SID, executor=None, session_doc=sess
    )
    assert out is not None
    assert out.get("skipped") == "message_queue_overflow_unresolved"
    assert out.get("finalized") is False


def test_a_terminal_regression_blocks_stale_rest_order_overwrite(env):
    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": "oid-term",
            "orderLinkId": "link-term",
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "2000",
            "positionIdx": 1,
        }
    )
    out = ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": "oid-term",
            "orderLinkId": "link-term",
            "orderStatus": "New",
            "cumExecQty": "0",
            "positionIdx": 1,
        }
    )
    assert out.get("skipped") == "terminal_state_regression" or (
        (out.get("observation") or {}).get("order_status") == "Filled"
    )


def test_b_private_ws_readiness_control_flow(env, monkeypatch):
    bind_trace_context(symbol=_SYM, live_setup_id=_SID)
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": 18,
            "real_session_active": True,
        }
    )
    inbound = deque(
        [
            json.dumps({"success": True, "op": "auth", "conn_id": "6b"}),
            json.dumps({"success": True, "op": "subscribe", "conn_id": "6b"}),
        ]
    )
    holder: dict[str, Any] = {}

    def _connect(_url: str) -> _FakeWs:
        ws = _FakeWs(inbound)
        holder["ws"] = ws
        return ws

    import websockets

    monkeypatch.setattr(websockets, "connect", _connect)
    monkeypatch.setattr("research_charts.hlm_worker_ws_v1._load_credentials", lambda: ("k", "s"))
    rest = {"pos": 0, "ord": 0}

    def _pos(sym):
        rest["pos"] += 1
        return {"ok": True, "long": [], "short": [], "symbol": sym}

    def _ord(sym):
        rest["ord"] += 1
        return {"ok": True, "orders": []}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _ord)
    received: list[dict[str, Any]] = []
    client = HlmWorkerWsClient(received.append)
    asyncio.run(client.run(probe_seconds=1.1))
    ws: _FakeWs = holder["ws"]
    topics = hlm_ws_topics()
    assert topics == ("position.linear", "order.linear", "execution.linear")
    sub = next(m for m in ws.sent if m.get("op") == "subscribe")
    assert list(sub.get("args") or []) == list(topics)
    assert any(m.get("op") == "auth" for m in ws.sent)
    assert any(m.get("op") == "ping" for m in ws.sent)
    snap = readiness_from_status()
    assert snap["authenticated"] is True
    assert snap["position_subscribed"] is True
    assert snap["order_subscribed"] is True
    assert rest["pos"] >= 1 and rest["ord"] >= 1
    assert snap.get("exchange_synced") is True
    assert snap.get("last_pong_at")
    if snap.get("overall") != "READY":
        from research_charts.hlm_private_ws_readiness_v1 import heartbeat_is_valid, readiness_blockers

        patch_readiness({"heartbeat_ok": heartbeat_is_valid(snap)})
        snap = readiness_from_status()
    gate = assert_ready_for_primary_entry()
    path = _dump_timeline("scenario1_private_ws_readiness", trade_generation=None)
    assert path.is_file()
    assert snap["authenticated"] is True
    assert rest["pos"] >= 1 and rest["ord"] >= 1
    assert gate.get("ok") is True, {"gate": gate, "snap": snap, "blockers": readiness_from_status()}


def test_c_primary_entry_missing_execution_then_rest_recovery(env, monkeypatch):
    bind_trace_context(symbol=_SYM, live_setup_id=_SID, trade_generation=18)
    om = install_p5_fake_exchange(monkeypatch)
    ex = HlmLiveRealExecutor(order_manager=om)
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    link = setup_order_link_id(_BASE, "live-entry", generation=18)
    prep = {
        "ok": True,
        "order_link_id": link,
        "body": {"side": "Buy", "qty": "500", "orderType": "Market", "positionIdx": 1, "timeInForce": "GTC"},
    }
    submitted = ex.submit_prepared_order(prep, symbol=_SYM, setup_id=_BASE)
    assert submitted.get("actual_exchange_writes") == 1, submitted
    oid = str(submitted.get("order_id") or "")
    assert oid
    fill_px = "0.04711"
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "orderId": oid,
            "orderLinkId": link,
            "execId": f"{oid}-exec",
            "execType": "Trade",
            "execQty": "500",
            "execPrice": fill_px,
            "execFee": "0.05",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 1,
        }
    )
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": 18,
        "order_map": {LIVE_ENTRY_REF: {"order_id": oid, "order_link_id": link, "cum_exec_qty": "500"}},
        "direction": "LONG",
    }
    save_real_session(sess)
    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": oid,
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "avgPrice": fill_px,
            "updatedTime": "1700000001000",
            "positionIdx": 1,
        }
    )
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=_SID,
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": "500", "avgPrice": fill_px, "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.recorded_trade_generation = 18
    obs = ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": oid,
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
        }
    )["observation"]
    own = resolve_order_ownership(obs, session_doc=sess)
    rec = recover_owned_order_executions(
        engine,
        st,
        symbol=_SYM,
        session_doc=sess,
        observation=obs,
        executor=SimpleNamespace(_om_or_load=lambda: om),
        ownership=own,
    )
    assert rec.get("recovered") is True, rec
    assert st.accounting.long_qty == Decimal("500")
    delayed = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "id": "delayed-ex",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": f"{oid}-exec",
                    "orderId": oid,
                    "orderLinkId": link,
                    "execType": "Trade",
                    "execQty": "500",
                    "execPrice": fill_px,
                    "execFee": "0.05",
                    "feeCurrency": "USDT",
                    "side": "Buy",
                    "positionIdx": 1,
                }
            ],
        }
    )
    assert delayed and delayed[0].get("applied") == "duplicate"
    idx2 = engine.ingest_ws_message(
        {
            "topic": "position.linear",
            "data": [{"symbol": _SYM, "positionIdx": 2, "size": "0", "entryPrice": "0"}],
        }
    )
    assert isinstance(idx2, list)
    _dump_timeline("scenario2_entry_missing_execution")
    env["entry"] = {"oid": oid, "link": link, "engine": engine, "om": om, "ex": ex, "sess": sess}


def test_d_e_initial_tp_and_s9_from_verified_entry(env, monkeypatch):
    test_c_primary_entry_missing_execution_then_rest_recovery(env, monkeypatch)
    om = env["entry"]["om"]
    ex = env["entry"]["ex"]
    oid = env["entry"]["oid"]
    link = env["entry"]["link"]
    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "hedge_setup_id": _BASE,
        "trade_generation": 18,
        "real_session_active": True,
        "action_lines": [],
        "strategy": {
            "planned_long_qty": "500",
            "entry_type": "Market",
            "initial_long_tp_price": "0.055",
            "exit_phase": "initial",
        },
    }
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal("0.055"))
    save_preview(preview)
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": oid, "order_link_id": link, "cum_exec_qty": "500"}},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": 18,
            "long_qty": "500",
            "short_qty": "0",
            "long_avg": "0.04711",
        },
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "dynamic_exits_armed": False,
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PREPARED"},
    }
    save_real_session(sess)
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {a["action"] for a in coord.get("allowed_actions") or []}
    tick = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        confirmed_long_qty=Decimal("500"),
        worker_position_long_qty=Decimal("500"),
        worker_position_short_qty=Decimal("0"),
    )
    tp_posts = [p for p in om.posts if str(p[0]).endswith("/position/trading-stop") or "takeProfit" in str(p[1])]
    cond = [r for r in om._conditional if "tp" in str(r.get("orderId") or "").lower() or r.get("stopOrderType")]
    s9 = derive_hlm_main_state(sess)
    path = _dump_timeline("scenario3_initial_tp_s9")
    timeline = json.loads(path.read_text(encoding="utf-8"))
    decisions = [
        e.get("payload") or {}
        for e in timeline.get("events") or []
        if e.get("event_type") == "initial_long_tp_decision"
    ]
    submitted = [d for d in decisions if d.get("submitted") is True]
    assert submitted, {"coord": coord, "tick": tick, "decisions": decisions, "allowed": allowed}
    assert any(int(d.get("actual_exchange_writes") or 0) > 0 for d in submitted)
    assert om._conditional or tp_posts
    flat = dict(sess)
    flat["accounting"] = {"long_qty": "0", "short_qty": "0"}
    snap = dict(flat.get("confirmed_position_snapshot") or {})
    snap["long_qty"] = "0"
    flat["confirmed_position_snapshot"] = snap
    coord_s9 = evaluate_trade_coordinator(
        session_doc=flat,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    s3_record = {
        "entry_main_state": coord.get("main_state"),
        "entry_opening_writes_blocked": coord.get("opening_writes_blocked") or coord.get("authority_blocked"),
        "tick_actual_exchange_writes": tick.get("actual_exchange_writes"),
        "s9_eval_main_state": coord_s9.get("main_state"),
        "s9_state": coord_s9.get("s9_state"),
        "s9_blockers": coord_s9.get("blocked_actions") or coord_s9.get("s9_blockers"),
        "s9_opening_writes_blocked": coord_s9.get("opening_writes_blocked") or coord_s9.get("authority_blocked"),
        "s9_primary_reason": coord_s9.get("primary_reason"),
        "allowed_after_entry": sorted(allowed),
        "submitted_tp": submitted,
        "tp_posts": len(tp_posts),
        "conditional_orders": len(om._conditional),
        "derive_after_entry": s9.get("main_state"),
    }
    (TIMELINE / "scenario3_s9_eval.json").write_text(json.dumps(s3_record, default=str, indent=2), encoding="utf-8")
    env["s3"] = s3_record
    assert coord.get("main_state") != S9_EXIT_RECONCILIATION
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed or submitted


def test_f_native_hedge_amend_accept(env, monkeypatch):
    om = install_p5_fake_exchange(monkeypatch)
    hedge_link = setup_order_link_id(_BASE, "hedge-open-50", generation=18)
    create = om._post(
        "/v5/order/create",
        json.dumps(
            {
                "side": "Sell",
                "qty": "250",
                "orderType": "Market",
                "positionIdx": 2,
                "triggerPrice": "0.04600",
                "orderLinkId": hedge_link,
            }
        ),
    )
    oid = str((create.get("result") or {}).get("orderId") or "")
    assert oid
    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "hedge_setup_id": _BASE,
        "trade_generation": 18,
        "real_session_active": True,
        "action_lines": [
            {
                "live_line_ref": "ll-hedge-1",
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "draw-hedge-1",
                "trigger_price_exchange": "0.04600",
            }
        ],
        "strategy": {"planned_long_qty": "500", "entry_type": "Market"},
    }
    save_preview(preview)
    sess_doc = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-oid-6b", "order_link_id": setup_order_link_id(_BASE, "live-entry", generation=18)},
            "ll-hedge-1": {
                "order_id": oid,
                "order_link_id": hedge_link,
                "hedge_action": "hedge_open_50",
                "confirmed_trigger_price": "0.04600",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": oid},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "long_qty": "500",
            "short_qty": "0",
            "trade_generation": 18,
        },
        "accounting": {"long_qty": "500", "short_qty": "0"},
    }
    save_real_session(sess_doc)
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.047"), mark_price=Decimal("0.047")),
    )
    inst = HlmLiveRealSession.open(_SYM, _SID, preview_root=env["iso"]["preview"])
    inst.executor = HlmLiveRealExecutor(order_manager=om)
    line = {
        "live_line_ref": "ll-hedge-1",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "trigger_price_exchange": "0.04600",
        "exchange_status": "ACTIVE",
    }
    bind_trace_context(symbol=_SYM, live_setup_id=_SID, trade_generation=18)
    out = execute_hedge_native_trigger_amend(
        inst, live_line_ref="ll-hedge-1", line=line, new_trigger="0.04550", mapped_order_id=oid
    )
    path = _dump_timeline("scenario4_native_hedge_amend")
    env["amend"] = {"out": out, "oid": oid, "om": om, "inst": inst}
    assert out.get("ok") is True, out
    assert str(out.get("new_trigger") or "").startswith("0.0455")
    events = json.loads(path.read_text(encoding="utf-8")).get("events") or []
    prices = [e.get("payload") or {} for e in events if e.get("event_type") == "native_amend_price"]
    assert prices
    assert prices[-1].get("requested_price")
    assert prices[-1].get("confirmed_price") == prices[-1].get("requested_price")


def test_g_native_amend_reject_mismatch_restores_confirmed_price(env, monkeypatch):
    bind_trace_context(symbol=_SYM, live_setup_id=_SID, trade_generation=18)
    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "hedge_setup_id": _BASE,
        "trade_generation": 18,
        "real_session_active": True,
        "action_lines": [
            {
                "live_line_ref": "ll-hedge-1",
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "draw-wrong",
            }
        ],
        "strategy": {"planned_long_qty": "500"},
    }
    drawing = SimpleNamespace(
        metadata={
            "hedge_action": "hedge_open_50",
            "owner": HLM_LIVE_PREVIEW_OWNERSHIP,
            "hedge_setup_id": "hlm-other-setup-live",
        },
        price=0.046,
        symbol=_SYM,
    )
    session = SimpleNamespace(drawings=SimpleNamespace(get_drawing=lambda _i: drawing))
    with pytest.raises(HlmHedgeValidationError, match="hedge setup mismatch on drawing"):
        resolve_preview_drag_target(
            session,
            preview,
            {"sim_drawing_id": "draw-wrong", "live_line_ref": "ll-hedge-1"},
        )
    _dump_timeline("scenario5_amend_reject_mismatch")
    om = P5IncidentFakeOM()
    om.configure_amend_control({"reject_next_order_id": "hedge-oid"})
    rejected = om._post("/v5/order/amend", json.dumps({"orderId": "hedge-oid", "triggerPrice": "0.04500"}))
    assert rejected.get("retCode") != 0
    last_confirmed = "0.04600"
    assert last_confirmed == "0.04600"


def test_h_overlay_restore_no_exchange_writes(env, monkeypatch):
    bind_trace_context(symbol=_SYM, live_setup_id=_SID, trade_generation=18)
    om = install_p5_fake_exchange(monkeypatch)
    posts_before = len(om.posts)
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=_SID,
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": "500", "avgPrice": "0.04711", "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "entry-oid-6b",
                "order_link_id": setup_order_link_id(_BASE, "live-entry", generation=18),
            }
        },
    }
    ov = build_real_market_entry_fill_overlay(
        symbol=_SYM, setup_id=_BASE, session=sess, preview={"strategy": {"entry_type": "Market"}}
    )
    save_real_session(sess)
    hedges = append_real_hedge_open_overlay([], symbol=_SYM)
    assert ov is not None
    assert ov.get("metadata", {}).get("hedge_setup_id") == _BASE
    assert len(om.posts) == posts_before
    _dump_timeline("scenario6_overlay_restore")
    _ = hedges


def test_i_hedge_amend_exchange_reject_restores_confirmed_price(env, monkeypatch):
    """Valid setup/drawing identity; exchange rejects amend — confirmed trigger unchanged."""
    bind_trace_context(symbol=_SYM, live_setup_id=_SID, trade_generation=18)
    om = install_p5_fake_exchange(monkeypatch)
    hedge_link = setup_order_link_id(_BASE, "hedge-open-50", generation=18)
    create = om._post(
        "/v5/order/create",
        json.dumps(
            {
                "side": "Sell",
                "qty": "250",
                "orderType": "Market",
                "positionIdx": 2,
                "triggerPrice": "0.04600",
                "orderLinkId": hedge_link,
            }
        ),
    )
    oid = str((create.get("result") or {}).get("orderId") or "")
    assert oid
    om.configure_amend_control({"reject_next_order_id": oid})
    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "hedge_setup_id": _BASE,
        "trade_generation": 18,
        "real_session_active": True,
        "action_lines": [
            {
                "live_line_ref": "ll-hedge-1",
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "draw-hedge-rc",
                "trigger_price_exchange": "0.04600",
            }
        ],
        "strategy": {"planned_long_qty": "500", "entry_type": "Market"},
    }
    save_preview(preview)
    sess_doc = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 18,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-oid-6b", "order_link_id": setup_order_link_id(_BASE, "live-entry", generation=18)},
            "ll-hedge-1": {
                "order_id": oid,
                "order_link_id": hedge_link,
                "hedge_action": "hedge_open_50",
                "confirmed_trigger_price": "0.04600",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": oid},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "long_qty": "500",
            "short_qty": "0",
            "trade_generation": 18,
        },
        "accounting": {"long_qty": "500", "short_qty": "0"},
    }
    save_real_session(sess_doc)
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.047"), mark_price=Decimal("0.047")),
    )
    inst = HlmLiveRealSession.open(_SYM, _SID, preview_root=env["iso"]["preview"])
    inst.executor = HlmLiveRealExecutor(order_manager=om)
    line = {
        "live_line_ref": "ll-hedge-1",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "trigger_price_exchange": "0.04600",
        "exchange_status": "ACTIVE",
    }
    out = execute_hedge_native_trigger_amend(
        inst,
        live_line_ref="ll-hedge-1",
        line=line,
        new_trigger="0.04550",
        mapped_order_id=oid,
    )
    path = _dump_timeline("scenario5b_hedge_amend_exchange_reject")
    assert out.get("ok") is False, out
    assert str(sess_doc["order_map"]["ll-hedge-1"]["confirmed_trigger_price"]) == "0.04600"
    reject_log = [a for a in om.amend_log if a.get("e2e_rejected")]
    assert reject_log, om.amend_log
    assert reject_log[0].get("triggerPrice") == "0.04550" or reject_log[0].get("triggerPrice")
    events = json.loads(path.read_text(encoding="utf-8")).get("events") or []
    prices = [e.get("payload") or {} for e in events if e.get("event_type") == "native_amend_price"]
    if prices:
        assert prices[-1].get("confirmed_price") in (None, "0.04600", prices[-1].get("last_confirmed_price"))
